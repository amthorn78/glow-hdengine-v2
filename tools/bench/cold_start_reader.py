"""``python -m tools.bench cold-starts --run <directory>``: check a named release run's cold-start records
(HDE-CRD-0006 WU-PR-12).

``<directory>`` is the output of one run of ``tools/ci/release_bench.py`` that used a
declared update, for example the hosted run's unpacked artifact.  For each of its six
series the command reconciles ``cold_starts.json`` with ``run_manifest.json`` and with
the report beside it: size and hash, profile, series, image and source; every planned
start once, in the bench's order; and from the record's times alone the counts, p50,
p95, p99 and the histogram of every cold entry.  One line per series::

    COLD_STARTS:<profile>:<series>:VALID:<starts with a time>/<planned starts>
    COLD_STARTS:<profile>:<series>:REFUSED:<reason>

A valid record may hold unavailable readings; each kind has a line with its count.  A
broken record is refused.  Then, for each cold limit that the run's own comparisons
missed, come the starts whose times decide it in each compared series, ties included:
for a percentile the starts at its value, for the histogram distance the starts above
each edge where the two series differ most.

It reads the comparisons' results and never decides one again.  It names no cause and
derives no waiting time.  It writes nothing.

Exit 0: every record is valid; 1: at least one is refused; 5: the directory is not a
named release run (one value-free token on stderr); 2: usage.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Any, Mapping, Sequence

from tools.bench import cold_start_record as record_form
from tools.bench import corpus, stats

EXIT_VALID, EXIT_REFUSED, EXIT_INPUT = 0, 1, 5
RUN_SCHEMA = "hde_release_bench_run.v1"
PROFILES = ("default", "long")
REPORT_NAME = "bench_report.json"
#: A comparison's side -> the series it is.  A regression's candidate is the
#: repeatability output, whose entries are the first candidate run's.
SIDES: Mapping[str, Mapping[str, str]] = {
    "repeatability": {"first": "candidate-1", "second": "candidate-2"},
    "regression": {"baseline": "baseline", "candidate": "candidate-1"},
}
_TOP = {"counters", "image", "profile", "readings", "report_sha256", "schema_version", "series", "source_commit",
        "starts", "statements"}
_OBSERVED = {"outcome", "place", "unit", *record_form.READINGS}
_MISSING = {"outcome", "place", "reason", "unit"}
_FAILURE = re.compile(r"BENCH_[!-~]+")


class Refused(Exception):
    """One record or comparison that cannot be relied on; the text is the stable reason."""


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise Refused(reason)


def _count(value: object) -> bool:
    return type(value) is int and value >= 0


def _reading(value: object) -> bool:
    return _count(value) or (
        isinstance(value, dict) and set(value) == {"unavailable"} and value["unavailable"] in record_form.UNAVAILABLE
    )


def _total(value: Any) -> int | str:
    return value["unavailable"] if isinstance(value, dict) else value


def _start(row: object) -> bool:
    if not isinstance(row, dict) or not isinstance(row.get("unit"), str) or not _count(row.get("place")):
        return False
    if row.get("outcome") == "missing":
        return set(row) == _MISSING and row["reason"] in record_form.MISSING
    if set(row) != _OBSERVED or not isinstance(row["outcome"], str):
        return False
    timed = _count(row["sample_ns"]) if row["outcome"] == record_form.SAMPLE else (
        row["sample_ns"] is None and _FAILURE.fullmatch(row["outcome"]) is not None)
    return timed and all(_reading(row[name]) for name in record_form.READINGS if name != "sample_ns")


def parse(data: bytes) -> dict[str, Any]:
    """A record in its one form: canonical bytes, this schema, no other field, no value outside its kind."""

    try:
        value = json.loads(data)
        canonical = corpus.canonical_bytes(value) == data
    except (ValueError, RecursionError):
        canonical = False
    _require(canonical, "not_canonical")
    counters = value.get("counters") if isinstance(value, dict) else None
    _require(
        isinstance(value, dict) and set(value) == _TOP and value["schema_version"] == record_form.SCHEMA
        and value["readings"] == record_form.READINGS and value["statements"] == list(record_form.STATEMENTS)
        and isinstance(counters, dict) and set(counters) == {*record_form.COUNTERS, "ticks_per_second"}
        and _count(counters["ticks_per_second"]) and counters["ticks_per_second"] > 0
        and all(isinstance(counters[name], dict) and set(counters[name]) == {"begin", "end"}
                and all(map(_reading, counters[name].values())) for name in record_form.COUNTERS)
        and isinstance(value["starts"], list) and all(map(_start, value["starts"])),
        "field",
    )
    for name in record_form.COUNTERS:
        shown = record_form.shown_to_count(*(_total(counters[name][at]) for at in ("begin", "end")))
        values = [row[f"{name}_ticks"] for row in value["starts"] if "reason" not in row]
        wrong = [v for v in values if (v == {"unavailable": "not_shown_to_count"} if shown else _count(v))]
        _require(not wrong, f"counter:{name}")
    return value


def _check_entry(entry: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]) -> None:
    """One cold entry of the report against the record's starts of that unit."""

    failed = [row for row in rows if row["outcome"] not in (record_form.SAMPLE, "missing")]
    ended = len(rows) if not failed else failed[0]["place"] + 1
    _require(not any(row.get("reason") in ("recorder_fault", "run_ended") for row in rows), "start_not_recorded")
    _require(all((row["outcome"] == "missing") == (row["place"] >= ended) for row in rows) and len(failed) <= 1, "outcome")
    if failed:
        failure = entry["correctness"]["failure"] or {}
        ended_at = failure.get("code"), failure.get("process_index")
        _require(ended_at == (failed[0]["outcome"], failed[0]["place"]), "outcome")
    samples = [row["sample_ns"] for row in rows if row["outcome"] == record_form.SAMPLE]
    counts = {"collected": len(samples), "expected": len(rows), "missing": len(rows) - len(samples),
              "timeouts": sum(row["outcome"] == "BENCH_TIMEOUT" for row in failed)}
    _require({name: entry["samples"][name] for name in counts} == counts, "counts")
    held = entry.get("statistics")
    if held is not None:
        _require(held["sample_count"] == len(samples), "counts")
        for name, value in stats.percentiles(samples).items():
            _require(held["percentiles"][name] == value, name)
        _require(held["histogram"] == stats.histogram(samples), "histogram")


def reconcile(record: Mapping[str, Any], data: bytes, identity: Mapping[str, str]) -> None:
    """The record against its report's bytes and against what the run says this series is."""

    for name, value in identity.items():
        _require(record[name] == value, name)
    _require(record["report_sha256"] != record_form.NO_REPORT, record_form.NO_REPORT)
    _require(record["report_sha256"] == corpus.sha256_bytes(data), "report_sha256")
    value = json.loads(data)
    measured = {name: identity[name] for name in ("image", "source_commit")}
    _require(value["provenance"].get("code_under_test") == measured, "report_image")
    entries = [entry for entry in value["entries"] if entry["cache_temperature"] == "cold"]
    planned = [(entry["surface"], place) for entry in entries for place in range(entry["samples"]["expected"])]
    held = [(row["unit"], row["place"]) for row in record["starts"]]
    _require(len(set(held)) == len(held), "start_duplicate")
    _require(set(planned) <= set(held), "start_absent")
    _require(set(held) <= set(planned), "start_extra")
    _require(held == planned, "start_order")
    for entry in entries:
        _require(entry["profile"] == identity["profile"], "profile")
        _check_entry(entry, [row for row in record["starts"] if row["unit"] == entry["surface"]])


def unavailable(record: Mapping[str, Any]) -> list[str]:
    """``<reading>:<reason>:<starts>`` for every kind of reading that some start lacks."""

    seen = Counter(f"{name}:{row[name]['unavailable']}" for row in record["starts"]
                   for name in record_form.READINGS if isinstance(row.get(name), dict))
    return [f"{kind}:{count}" for kind, count in sorted(seen.items())]


def _describe(row: Mapping[str, Any]) -> str:
    """One start: its place in the unit, its time, and every reading or why it has none."""

    parts = [f"place={row['place']}", f"sample_ns={row['sample_ns']}"]
    for name in sorted(set(record_form.READINGS) - {"sample_ns"}):
        value = row[name]
        parts.append(f"{name}={'unavailable:' + value['unavailable'] if isinstance(value, dict) else value}")
    return " ".join(parts)


Rows = Sequence[Mapping[str, Any]]


def _deciding(mode: str, check: Mapping[str, Any], sides: Mapping[str, Rows]) -> list[tuple[str, str, Rows]]:
    """(where, side, starts) for one missed check: the starts at the percentile, or above each deciding edge."""

    if check["measure"] != "histogram_distance":
        return [("at_the_percentile", side, [row for row in rows if row["sample_ns"] == check[f"{side}_ns"]])
                for side, rows in sides.items()]
    found = []
    for edge_ms, edge in zip(stats.EDGES_MS, stats.EDGES_NS):
        above = {side: [row for row in rows if row["sample_ns"] > edge] for side, rows in sides.items()}
        a, b = (Fraction(len(above[side]), len(rows)) for side, rows in sides.items())
        distance = abs(b - a) if mode == "repeatability" else b - a
        if edge_ms not in check["excluded_edges_ms"] and distance == Fraction(check["value"]):
            found += [(f"above_{edge_ms}_ms", side, rows) for side, rows in above.items()]
    return found


def misses(profile: str, output: Mapping[str, Any], records: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """The starts behind every cold limit that the run's own comparisons missed."""

    lines = []
    for comparison in output["comparisons"]:
        mode, series = comparison["mode"], SIDES[comparison["mode"]]
        for entry in comparison["entries"]:
            for check in entry["checks"] if entry["cache_temperature"] == "cold" else ():
                if check["result"] == "PASS":
                    continue
                name = f"{profile}:{mode}:{entry['surface']}:{check['measure']}"
                shown = ("value", "limit") if check["measure"] == "histogram_distance" else ("delta_ns", "limit_ns")
                lines.append(" ".join([f"COLD_STARTS_MISSED:{name}", *(f"{field}={check[field]}" for field in shown)]))
                absent = [held for held in series.values() if held not in records]
                if absent:
                    lines.append(f"COLD_STARTS_DECIDING:{name} NOT_SHOWN:{','.join(absent)}")
                    continue
                sides = {side: [row for row in records[held]["starts"] if row["unit"] == entry["surface"]]
                         for side, held in series.items()}
                for where, side, rows in _deciding(mode, check, sides):
                    lines.append(f"COLD_STARTS_DECIDING:{name}:{series[side]} {where}={len(rows)} of={len(sides[side])}")
                    lines += [f"COLD_STARTS_DECIDING:{name}:{series[side]} {_describe(row)}" for row in rows]
    return lines


class Run:
    """One run directory.  Every file is read once and must be the one the run's manifest lists."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        try:
            manifest = json.loads((directory / "run_manifest.json").read_bytes())
            named = manifest["schema_version"] == RUN_SCHEMA and manifest["declared_update"] is not None
            self.images = {image["role"]: image for image in manifest["images"]}
            self.outputs = {output["path"]: (output["size_bytes"], output["sha256"]) for output in manifest["outputs"]}
        except (OSError, ValueError, KeyError, TypeError):
            named = False
        if not named:
            raise corpus.BenchRefusal("BENCH_COLD_STARTS_RUN_INVALID")

    def read(self, path: str, absent: str) -> bytes:
        try:
            data = (self.directory / path).read_bytes()
        except OSError:
            raise Refused(absent) from None
        _require(self.outputs.get(path) == (len(data), corpus.sha256_bytes(data)), f"manifest:{path.rsplit('/', 1)[1]}")
        return data

    def series(self, profile: str, name: str) -> dict[str, Any]:
        data = self.read(f"{profile}/{name}/{record_form.FILE_NAME}", "record_absent")
        record = parse(data)
        image = self.images.get(name.split("-")[0], {})
        identity = {"image": image.get("reference", ""), "profile": profile, "series": name,
                    "source_commit": image.get("source_commit", "")}
        reconcile(record, self.read(f"{profile}/{name}/{REPORT_NAME}", record_form.NO_REPORT), identity)
        return record

    def comparison(self, profile: str) -> dict[str, Any]:
        """The last comparison output, which holds both comparisons, of exactly these reports."""

        output = json.loads(self.read(f"{profile}/regression.json", "comparison_absent"))
        inputs = {comparison["mode"]: comparison["inputs"] for comparison in output["comparisons"]}
        compared = {(mode, side): f"{name}/{REPORT_NAME}" for mode, series in SIDES.items() for side, name in series.items()}
        compared["regression", "candidate"] = "repeatability.json"
        for (mode, side), path in compared.items():
            _require(inputs[mode][side]["report_sha256"] == self.outputs[f"{profile}/{path}"][1], "comparison_inputs")
        return output


def command(directory: Path) -> int:
    try:
        run = Run(directory)
    except corpus.BenchRefusal as refusal:
        print(refusal.code, file=sys.stderr)
        return EXIT_INPUT
    lines, refused = [], False
    for profile in PROFILES:
        records = {}
        for name in record_form.SERIES:
            line = f"COLD_STARTS:{profile}:{name}"
            try:
                record = records[name] = run.series(profile, name)
            except Refused as reason:
                refused = True
                print(f"{line}:REFUSED:{reason}")
                continue
            timed = sum(row["outcome"] == record_form.SAMPLE for row in record["starts"])
            print(f"{line}:VALID:{timed}/{len(record['starts'])}")
            for kind in unavailable(record):
                print(f"{line}:UNAVAILABLE:{kind}")
        try:
            lines += misses(profile, run.comparison(profile), records)
        except Refused as reason:
            refused = True
            print(f"COLD_STARTS:{profile}:comparison:REFUSED:{reason}")
    for line in (*lines, *(f"COLD_STARTS_NOTE:{text}" for text in record_form.STATEMENTS)):
        print(line)
    print(f"COLD_STARTS:{'REFUSED' if refused else 'VALID'}")
    return EXIT_REFUSED if refused else EXIT_VALID
