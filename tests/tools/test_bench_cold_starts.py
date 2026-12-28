"""HDE-CRD-0006 WU-PR-12: the record of every measured cold start and its reader.

* On this machine: real starts go through the bench's own code, the recorder and the
  reader, and the log shows what the machine offers.  It is the recorder's proof on the
  hosted runner, because no automatic bench run records.
* A failed start: real processes that time out, fail, print no marker or hang after
  their first line keep the bench's own failure and get no time.
* On or off: one captured run is replayed with and without the recorder, with two equal
  late starts that miss a limit, and with a record that cannot be written.  Every other
  output is equal.
* The reader: numbers worked out by hand, every kind of damage, and the starts behind a
  missed limit.  The invented runs below test the reader's own decisions and nothing else.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

import pytest

from tools.bench import cold_start_reader as reader
from tools.bench import cold_start_record as recording
from tools.bench import compare, corpus, governance_table, harness, surfaces

ROOT = Path(__file__).resolve().parents[2]
UNIT = "microbench_narrative_key_lookup"
IMAGES = {
    "candidate": {"image": f"ghcr.io/amthorn78/glow-hdengine-v2@sha256:{'c' * 64}", "source_commit": "c" * 40},
    "baseline": {"image": f"ghcr.io/amthorn78/glow-hdengine-v2@sha256:{'b' * 64}", "source_commit": "b" * 40},
}
IDENTITY = {**IMAGES["candidate"], "profile": "small", "series": "candidate-1"}
RAILS = {"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "1", "ALLOW_NETWORK": "0", "APP_ENV": "dev"}
MACHINE = ("iowait_ticks", "steal_ticks")


def _recorder(folder: Path, planned: int, units: tuple[str, ...] = (UNIT,), **identity: str) -> recording.Recorder:
    return recording.Recorder(**{**IDENTITY, **identity}, units=units, planned=planned, out=folder / reader.REPORT_NAME)


def _report(entries: list[dict], identity: dict[str, str] = IDENTITY) -> bytes:
    """What the reader and the comparator use of a report."""

    return corpus.canonical_bytes({
        "comparability": {}, "entries": entries, "overall_result": "PASS", "parity": {"result": "PASS"},
        "provenance": {"code_under_test": {name: identity[name] for name in ("image", "source_commit")}},
        "schema_version": "hde_bench_report.v2", "transport": {"result": "PASS"},
    })


def _finish(recorder: recording.Recorder, data: bytes) -> dict[str, Any]:
    """Write the record beside its report, as a run does, and read it back through the reader."""

    recorder.report_sha256 = corpus.sha256_bytes(data)
    recorder.write(ROOT)
    record = reader.parse(recorder.path.read_bytes())
    reader.reconcile(record, data, recorder.identity)
    return record


def _real_starts(recorder: recording.Recorder, planned: int, timeout_ms: int = 15_000) -> harness.EntryResult:
    from engine.config.registry_loader import load_active_mechanics_bundle

    shape = replace(governance_table.run_shape("small", "cold"), processes=planned, measured_total=planned, timeout_ms=timeout_ms)
    return harness.run_entry(
        UNIT, shape, root=ROOT, env=harness.child_environment(), manifest_sha256=corpus.load_manifest(ROOT).sha256,
        release_id=load_active_mechanics_bundle().release_id, recorder=recorder,
    )


# --- On this machine ----------------------------------------------------------


def test_real_starts_are_recorded_on_this_machine_and_both_counters_are_readable(tmp_path: Path, capsys) -> None:
    recorder = _recorder(tmp_path, 3)
    entry = _real_starts(recorder, 3)
    record = _finish(recorder, _report([harness.entry_report(entry)]))
    counters = record["counters"]
    with capsys.disabled():  # CI swallows a passing test's output, and these are the runner's own facts
        print(f"\nCOLD_STARTS_HOST:ticks_per_second={counters['ticks_per_second']}", *(
            f"{name}_total={counters[name]['begin']}->{counters[name]['end']}" for name in recording.COUNTERS))
    assert [row["outcome"] for row in record["starts"]] == ["sample"] * 3 and entry.result == "PASS"
    assert [row["sample_ns"] for row in record["starts"]] == entry.samples_ns
    assert all(row["cpu_user_us"] + row["cpu_system_us"] > 0 and row["major_faults"] >= 0 for row in record["starts"])
    # A total of zero is no failure: the machine is then not shown to count.  An unreadable one is.
    assert all(isinstance(total, int) for name in recording.COUNTERS for total in counters[name].values())


FIRST_LINE = "print('{\"event\": \"first_invocation_complete\"}', flush=True)"


@pytest.mark.parametrize(("source", "outcome"), [
    ("import time; time.sleep(60)", "BENCH_TIMEOUT"),
    ("raise SystemExit(3)", "BENCH_CHILD_FAILED:3"),
    ("print('{}')", "BENCH_CHILD_FAILED:0"),
    (f"import time; {FIRST_LINE}; time.sleep(60)", "BENCH_REPLICA_BOUND_EXCEEDED"),
], ids=["timeout", "failed-child", "absent-marker", "hangs-after-its-first-line"])
def test_a_failed_start_keeps_the_benchs_own_failure_and_has_no_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str, outcome: str
) -> None:
    argv = harness.child_argv
    monkeypatch.setattr(harness, "child_argv", lambda unit, shape, index, **identity: (
        [sys.executable, "-c", source] if index == 1 else argv(unit, shape, index, **identity)))
    recorder = _recorder(tmp_path, 4)
    entry = _real_starts(recorder, 4, timeout_ms=5_000)
    first, failed, *skipped = _finish(recorder, _report([harness.entry_report(entry)]))["starts"]
    assert (first["outcome"], first["sample_ns"]) == ("sample", entry.samples_ns[0]) and len(entry.samples_ns) == 1
    assert (failed["outcome"], failed["sample_ns"]) == (outcome, None) == (entry.failure["code"], None)
    assert isinstance(failed["cpu_user_us"], int)  # a killed process is accounted for as well
    assert skipped == [{"outcome": "missing", "place": place, "reason": "entry_stopped", "unit": UNIT} for place in (2, 3)]


# --- Readings that do not exist -----------------------------------------------


def _observe(recorder: recording.Recorder, times: list[int], between: Callable[[], object] = lambda: None) -> dict[str, Any]:
    for place, time in enumerate(times):
        recorder.before_start()
        between()
        recorder.after_start()
        recorder.settle(UNIT, place, [time], None)
    return recorder.document()


@pytest.mark.parametrize(("before", "after", "iowait", "steal"), [
    (None, None, "unreadable", "unreadable"),
    ("cpu  9 9 9 9 7", "cpu  9 9 9 9 9", 2, "field_missing"),
    ("cpu  9 9 9 9 7 0 0 5", "cpu  9 9 9 9 6 0 0 8", "counter_fell", 3),
    ("cpu  9 9 9 9 0 0 0 0", "cpu  9 9 9 9 0 0 0 0", "not_shown_to_count", "not_shown_to_count"),
    ("cpu  9 9 9 9 7 0 0 0", "cpu  9 9 9 9 7 0 0 0", 0, "not_shown_to_count"),
    ("intr 9 9 9 9 7 0 0 5", "intr 9 9 9 9 7 0 0 5", "field_missing", "field_missing"),
], ids=["unreadable", "field-missing", "fell", "both-zero-since-the-start", "one-zero-since-the-start", "another-line"])
def test_an_unavailable_counter_says_why_and_is_never_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, before: str | None, after: str | None, iowait: object, steal: object
) -> None:
    stat = tmp_path / "stat"
    monkeypatch.setattr(recording, "STAT_PATH", str(stat))
    if before is not None:
        stat.write_text(before + "\ncpu0 1 1 1 1 1 1 1 1\n")
    document = _observe(_recorder(tmp_path, 1), [5], lambda: stat.write_text(after + "\n") if after else None)
    (row,) = document["starts"]
    assert [row[name] for name in MACHINE] == [
        value if isinstance(value, int) else {"unavailable": value} for value in (iowait, steal)]
    assert row["outcome"] == "sample" and row["sample_ns"] == 5
    assert reader.parse(corpus.canonical_bytes(document)) == document


def test_a_fault_while_reading_or_settling_leaves_an_entry_that_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(recording, "_usage", lambda: 1 / 0)
        (row,) = _observe(_recorder(tmp_path, 1), [5])["starts"]
        assert row["sample_ns"] == 5 and all(row[name] == {"unavailable": "unreadable"} for name in ("cpu_user_us", *MACHINE))
    monkeypatch.setattr(recording, "_between", lambda *_: 1 / 0)
    assert _observe(_recorder(tmp_path, 1), [5])["starts"] == [
        {"outcome": "missing", "place": 0, "reason": "recorder_fault", "unit": UNIT}]


# --- On or off ----------------------------------------------------------------

REPLAY = r"""
import json, os, sys
from dataclasses import replace
from pathlib import Path
from tools.bench import __main__ as bench, cold_start_record as recording, harness, report

work, argv = Path(sys.argv[1]), sys.argv[2:]
tapes = {"cold": [], "other": []}
starts = {"cold": harness.supervise_cold, "other": harness.run_warm_replica}

def install(**functions):
    harness.supervise_cold, harness.run_warm_replica = functions["cold"], functions["other"]

def taping(kind):
    def call(*args, **kwargs):
        tapes[kind].append(starts[kind](*args, **kwargs))
        return tapes[kind][-1]
    return call

class Clock:
    @staticmethod
    def now(_zone):
        import datetime
        return datetime.datetime(2026, 1, 1)

def run(name, *, cold=None, recorded=True, before=lambda folder: None):
    folder = work / "now"
    folder.mkdir()
    before(folder)
    if cold is not None:
        left = {"cold": iter(cold), "other": iter(tapes["other"])}
        install(**{kind: (lambda *_a, kind=kind, **_k: replay(next(left[kind]))) for kind in left})
    os.environ.pop(recording.SERIES_VARIABLE, None)
    if recorded:
        os.environ[recording.SERIES_VARIABLE] = "candidate-1"
    try:
        code = bench.main([*argv, "--out", str(folder / "bench_report.json")])
    except KeyboardInterrupt:
        code = "interrupted"
    folder.rename(work / name)
    return code

def replay(outcome):
    if isinstance(outcome, type):
        raise outcome
    return outcome

report.datetime = Clock
install(cold=taping("cold"), other=taping("other"))
codes = {"real": run("real")}
same = tapes["cold"]  # the first twenty are the starts of a governed surface
twice = 2 * max(outcome.elapsed_ns for outcome in same[:20])
late = [replace(outcome, elapsed_ns=twice) if at in (17, 19) else outcome for at, outcome in enumerate(same)]
for name, cold in (("same", same), ("late", late)):
    codes[f"{name}-off"] = run(f"{name}-off", cold=cold, recorded=False)
    codes[f"{name}-on"] = run(f"{name}-on", cold=cold)
codes["occupied"] = run("occupied", cold=same, before=lambda folder: (folder / recording.FILE_NAME).write_text("kept"))
codes["interrupted"] = run("interrupted", cold=[*same[:7], KeyboardInterrupt])
move = os.replace
def full(source, target):
    if Path(target).name == recording.FILE_NAME:
        raise OSError(28, "No space left on device")
    move(source, target)
os.replace = full
codes["disk-full"] = run("disk-full", cold=same)
os.replace = move
def refuse(*_a, **_k):
    raise report.BenchRefusal("BENCH_REPORT_FIELD_MISSING:invented")
report.write_run_outputs = refuse
codes["no-report"] = run("no-report", cold=same)
(work / "codes.json").write_text(json.dumps(codes))
"""


@pytest.fixture(scope="module")
def replayed(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, object], str]:
    work = tmp_path_factory.mktemp("replay")
    argv = ["run", "--profile", "small", "--temperature", "cold", "--unit", "narrative_selection_router", "--unit", UNIT,
            "--code-image", IDENTITY["image"], "--code-commit", IDENTITY["source_commit"]]
    completed = subprocess.run([sys.executable, "-c", REPLAY, str(work), *argv], cwd=ROOT, env={**os.environ, **RAILS},
                               capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    return work, json.loads((work / "codes.json").read_bytes()), completed.stderr


def _outputs(folder: Path) -> dict[str, bytes]:
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


@pytest.mark.parametrize("case", ["same", "late"])
def test_recording_changes_no_output_no_decision_and_no_exit_status(replayed, tmp_path: Path, case: str) -> None:
    work, codes, _ = replayed
    off, on = (_outputs(work / f"{case}-{state}") for state in ("off", "on"))
    record = reader.parse(on.pop(recording.FILE_NAME))
    assert on == off and len(off) == 7  # the report, the parity log and the five snapshots
    assert codes[f"{case}-on"] == codes[f"{case}-off"] == 0
    reader.reconcile(record, on[reader.REPORT_NAME], IDENTITY)
    decided = []
    for state in ("off", "on"):
        first, second = (compare.load(work / f"{name}-{state}" / reader.REPORT_NAME) for name in ("same", case))
        decided.append(corpus.canonical_bytes(
            compare.comparison_report("repeatability", first[0], second[0], first_sha256=first[1], second_sha256=second[1])))
    assert decided[0] == decided[1]
    missed = [(entry["surface"], check["measure"]) for entry in json.loads(decided[1])["comparisons"][0]["entries"]
              for check in entry["checks"] if check["result"] == "FAIL"]
    assert missed[:2] == ([("narrative_selection_router", "p95"), ("narrative_selection_router", "p99")] if case == "late" else [])


@pytest.mark.parametrize(("case", "token"), [("occupied", "destination_occupied"), ("disk-full", "OSError")])
def test_a_record_that_cannot_be_written_changes_nothing_else(replayed, case: str, token: str) -> None:
    work, codes, printed = replayed
    outputs = _outputs(work / case)
    assert outputs.pop(recording.FILE_NAME, None) == (b"kept" if case == "occupied" else None)
    assert outputs == _outputs(work / "same-off") and codes[case] == codes["same-off"]
    assert f"BENCH_COLD_STARTS:NOT_WRITTEN:{token}\n" in printed


def test_a_run_without_a_report_still_leaves_its_record(replayed) -> None:
    work, codes, _ = replayed
    assert codes["no-report"] == harness.EXIT_REFUSAL and codes["interrupted"] == "interrupted"
    whole, part = (json.loads((work / case / recording.FILE_NAME).read_bytes()) for case in ("no-report", "interrupted"))
    assert whole["report_sha256"] == part["report_sha256"] == "no_report"
    assert [row["outcome"] for row in whole["starts"]] == ["sample"] * 40
    assert [row.get("reason", "sample") for row in part["starts"]] == ["sample"] * 7 + ["run_ended"] * 33


def test_only_a_known_series_of_an_identified_image_is_recorded(tmp_path: Path, capsys) -> None:
    def ask(environment: dict[str, str], image: str | None = IDENTITY["image"]) -> recording.Recorder | None:
        return recording.from_environment(environment, profile="default", temperatures=("warm", "cold"), units=surfaces.UNIT_NAMES,
                                          out=tmp_path / "r.json", image=image, source_commit=IDENTITY["source_commit"])

    assert ask({}) is None and capsys.readouterr().err == ""
    asked = ask({recording.SERIES_VARIABLE: "baseline"})
    assert asked is not None and len(asked.starts) == 300 and asked.identity["series"] == "baseline"
    assert ask({recording.SERIES_VARIABLE: "candidate-3"}) is None
    assert ask({recording.SERIES_VARIABLE: "baseline"}, image=None) is None
    assert capsys.readouterr().err == "BENCH_COLD_STARTS:NOT_RECORDED:series_or_image_invalid\n" * 2
    assert recording.SERIES_VARIABLE not in harness.child_environment()


# --- The reader ---------------------------------------------------------------


def _entry(unit: str, profile: str, times: list[int]) -> dict:
    cls, shape = surfaces.unit_class(unit), governance_table.run_shape(profile, "cold")
    assert len(times) == shape.measured_total
    entry = harness.EntryResult(unit, cls.kind, cls.check_name, shape, collected=len(times), completed=True, samples_ns=list(times))
    return harness.entry_report(entry)


def _times(profile: str, start_ms: int, late: dict[int, int] | None = None) -> list[int]:
    """Starts a few microseconds apart, and the late ones, in milliseconds, by their place."""

    times = [start_ms * 1_000_000 + 1_000 * place for place in range(governance_table.run_shape(profile, "cold").processes)]
    for place, value in (late or {}).items():
        times[place] = value * 1_000_000
    return times


STARTS_MS = dict(zip(surfaces.UNIT_NAMES, (600, 45, 490, 60, 400, 55)))
#: What the first candidate run of ``default`` did, against the other two series: one late
#: start, two equal late starts, and a tenth and a half of the starts above an edge.
LATE = {"compat_engine_core": {41: 799}, "reader_dev_harness": {3: 2_000, 17: 2_000},
        "narrative_selection_router": {place: 150 for place in range(0, 50, 5)}}


@pytest.fixture(scope="module")
def named_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The output of an invented complete named run, with the comparator's own comparisons."""

    folder = tmp_path_factory.mktemp("named") / "run"
    for profile in reader.PROFILES:
        reports = {}
        for series in recording.SERIES:
            here = folder / profile / series
            here.mkdir(parents=True)
            identity = {**IMAGES[series.split("-")[0]], "profile": profile, "series": series}
            late = LATE if (profile, series) == ("default", "candidate-1") else {}
            times = {unit: _times(profile, start, late.get(unit)) for unit, start in STARTS_MS.items()}
            data = _report([_entry(unit, profile, values) for unit, values in times.items()], identity)
            recorder = _recorder(here, len(times[UNIT]), surfaces.UNIT_NAMES, **identity)
            for unit, values in times.items():
                for place, value in enumerate(values):
                    recorder.before_start()
                    recorder.after_start()
                    recorder.settle(unit, place, [value], None)
            (here / reader.REPORT_NAME).write_bytes(data)
            _finish(recorder, data)
            reports[series] = json.loads(data), corpus.sha256_bytes(data)
        output, name = None, "repeatability"
        for mode, first in (("repeatability", "candidate-1"), ("regression", "baseline")):
            second = reports["candidate-2"] if output is None else (output, corpus.sha256_bytes(corpus.canonical_bytes(output)))
            output = compare.comparison_report(mode, reports[first][0], second[0], first_sha256=reports[first][1], second_sha256=second[1])
            (folder / profile / f"{mode}.json").write_bytes(corpus.canonical_bytes(output))
    _seal(folder)
    return folder


def _seal(folder: Path, **changes: object) -> None:
    """Write the manifest for the files as they are now."""

    outputs = [{"path": path.relative_to(folder).as_posix(), "sha256": corpus.sha256_file(path), "size_bytes": path.stat().st_size}
               for path in sorted(folder.rglob("*")) if path.is_file() and path.name != "run_manifest.json"]
    images = [{"role": role, "reference": image["image"], "source_commit": image["source_commit"]} for role, image in IMAGES.items()]
    manifest = {"declared_update": "an-update", "images": images, "outputs": outputs, "schema_version": reader.RUN_SCHEMA, **changes}
    (folder / "run_manifest.json").write_bytes(corpus.canonical_bytes(manifest))


@pytest.fixture()
def run(named_run: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(named_run, tmp_path / "run"))


def _read(folder: Path, capsys) -> tuple[int, list[str]]:
    code = reader.command(folder)
    return code, capsys.readouterr().out.splitlines()


def test_percentiles_histogram_and_counts_follow_from_the_record_alone(tmp_path: Path) -> None:
    """Fifty starts of 1 to 50 ms out of order; every expected value below is worked out by hand."""

    order = [(7 * place) % 50 + 1 for place in range(50)]
    buckets = [0, 0, 1, 1, 3, 5, 10, 30] + [0] * 9  # up to 0.25, 0.5, 1, 2, 5, 10, 20, 50 ms and above
    entry = {
        "cache_temperature": "cold", "correctness": {"failure": None}, "profile": "small", "surface": UNIT,
        "samples": {"collected": 50, "expected": 50, "failed": 0, "missing": 0, "replaced": 0, "retries": 0, "timeouts": 0},
        "statistics": {
            "histogram": {"bucket_counts": buckets, "cumulative_counts": [0, 0, 1, 2, 5, 10, 20] + [50] * 9,
                          "overflow_count": 0, "sample_count": 50},
            # The 25th, the 48th and the 50th of fifty.
            "percentiles": {"p50": {"ms": "25.000", "ns": 25_000_000}, "p95": {"ms": "48.000", "ns": 48_000_000},
                            "p99": {"ms": "50.000", "ns": 50_000_000}},
            "sample_count": 50,
        },
    }
    recorder = _recorder(tmp_path, 50)
    _observe(recorder, [value * 1_000_000 for value in order])
    record = _finish(recorder, _report([entry]))
    assert [row["sample_ns"] for row in record["starts"]] == [value * 1_000_000 for value in order]
    for path, value in (("percentiles", {"ms": "47.000", "ns": 47_000_000}), ("histogram", [9])):
        wrong = copy.deepcopy(entry)
        if path == "percentiles":
            wrong["statistics"][path]["p95"] = value
        else:
            wrong["statistics"][path]["bucket_counts"] = value
        data = _report([wrong])
        with pytest.raises(reader.Refused, match="p95" if path == "percentiles" else "histogram"):
            reader.reconcile({**record, "report_sha256": corpus.sha256_bytes(data)}, data, IDENTITY)


def test_a_complete_named_run_is_valid_and_shows_the_starts_behind_each_missed_cold_limit(run: Path, capsys) -> None:
    code, lines = _read(run, capsys)
    assert code == 0 and lines[-1] == "COLD_STARTS:VALID"
    valid = [f"COLD_STARTS:{profile}:{series}:VALID:{count}/{count}"
             for profile, count in (("default", 300), ("long", 600)) for series in recording.SERIES]
    assert [line for line in lines if ":VALID:" in line] == valid
    missed = [line.split()[0].removeprefix("COLD_STARTS_MISSED:") for line in lines if line.startswith("COLD_STARTS_MISSED:")]
    both = [f"{unit}:{measure}" for unit, measure in (
        ("compat_engine_core", "p99"), ("reader_dev_harness", "p99"),
        ("narrative_selection_router", "p95"), ("narrative_selection_router", "p99"), ("narrative_selection_router", "histogram_distance"))]
    assert missed == [f"default:{mode}:{name}" for mode in compare.MODES for name in both]

    def deciding(name: str) -> list[str]:
        return [line.removeprefix(f"COLD_STARTS_DECIDING:{name}:") for line in lines if line.startswith(f"COLD_STARTS_DECIDING:{name}:")]

    one = deciding("default:repeatability:compat_engine_core:p99")
    assert one[0] == "candidate-1 at_the_percentile=1 of=50" and one[1].startswith("candidate-1 place=41 sample_ns=799000000 cpu_system_us=")
    assert one[2] == "candidate-2 at_the_percentile=1 of=50" and one[3].startswith("candidate-2 place=49 sample_ns=600049000 ")
    ties = deciding("default:regression:reader_dev_harness:p99")
    assert [line.split()[:3] for line in ties] == [
        ["baseline", "at_the_percentile=1", "of=50"], ["baseline", "place=49", "sample_ns=490049000"],
        ["candidate-1", "at_the_percentile=2", "of=50"],
        ["candidate-1", "place=3", "sample_ns=2000000000"], ["candidate-1", "place=17", "sample_ns=2000000000"]]
    edges = deciding("default:repeatability:narrative_selection_router:histogram_distance")
    assert edges[0] == "candidate-1 above_100_ms=10 of=50" and edges[-1] == "candidate-2 above_100_ms=0 of=50"
    assert [line.split()[1] for line in edges[1:-1]] == [f"place={place}" for place in range(0, 50, 5)]
    worse = deciding("default:regression:narrative_selection_router:histogram_distance")
    assert worse[:2] == ["baseline above_100_ms=0 of=50", "candidate-1 above_100_ms=10 of=50"] and len(worse) == 12
    assert [line for line in lines if line.startswith("COLD_STARTS_NOTE:")] == [f"COLD_STARTS_NOTE:{text}" for text in recording.STATEMENTS]


def test_the_reader_changes_no_file_and_the_command_reaches_it(run: Path) -> None:
    before = _outputs(run)
    completed = subprocess.run([sys.executable, "-m", "tools.bench", "cold-starts", "--run", str(run)], cwd=ROOT,
                               env={**os.environ, **RAILS}, capture_output=True, text=True)
    assert completed.returncode == 0 and completed.stdout.endswith("COLD_STARTS:VALID\n"), completed.stderr
    assert _outputs(run) == before


def test_an_unavailable_reading_is_valid_and_listed(run: Path, capsys) -> None:
    path = run / "default/baseline" / recording.FILE_NAME
    record = json.loads(path.read_bytes())
    for row in record["starts"][:3]:
        row["iowait_ticks"] = {"unavailable": "counter_fell"}
    record["counters"]["steal"] = {"begin": 0, "end": 0}
    for row in record["starts"]:
        row["steal_ticks"] = {"unavailable": "not_shown_to_count"}
    path.write_bytes(corpus.canonical_bytes(record))
    _seal(run)
    code, lines = _read(run, capsys)
    assert code == 0 and "COLD_STARTS:default:baseline:VALID:300/300" in lines
    assert "COLD_STARTS:default:baseline:UNAVAILABLE:iowait_ticks:counter_fell:3" in lines
    assert "COLD_STARTS:default:baseline:UNAVAILABLE:steal_ticks:not_shown_to_count:300" in lines


def _change(**values: object) -> Callable[[dict], None]:
    return lambda record: record.update(values)


def _row(place: int, **values: object) -> Callable[[dict], None]:
    return lambda record: record["starts"][place].update(values)


def _starts(change: Callable[[list], object]) -> Callable[[dict], object]:
    return lambda record: change(record["starts"])


def _shown_zero(record: dict) -> None:
    record["counters"]["steal"] = {"begin": 0, "end": 0}
    for row in record["starts"]:
        row["steal_ticks"] = 0


@pytest.mark.parametrize(("damage", "reason"), [
    (_change(series="candidate-2"), "series"),
    (_change(profile="long"), "profile"),
    (_change(image=IMAGES["baseline"]["image"]), "image"),
    (_change(source_commit="d" * 40), "source_commit"),
    (_change(report_sha256="0" * 64), "report_sha256"),
    (_change(report_sha256="no_report"), "no_report"),
    (_change(schema_version="hde_bench_cold_starts.v2"), "field"),
    (_change(environment={}), "field"),
    (_change(statements=[]), "field"),
    (_row(4, header="x"), "field"),
    (_row(4, steal_ticks={"unavailable": "unknown"}), "field"),
    (_row(4, steal_ticks=None), "field"),
    (_row(4, sample_ns=1.5), "field"),
    (_row(4, sample_ns=None), "field"),
    (_shown_zero, "counter:steal"),
    (_starts(lambda rows: rows.insert(5, copy.deepcopy(rows[4]))), "start_duplicate"),
    (_starts(lambda rows: rows.pop(4)), "start_absent"),
    (_starts(lambda rows: rows.append({**rows[-1], "place": 50})), "start_extra"),
    (_starts(lambda rows: rows.append({**rows[-1], "unit": "another"})), "start_extra"),
    (_starts(lambda rows: rows.insert(4, rows.pop(5))), "start_order"),
    (_row(24, sample_ns=600_000_001), "p50"),
    (_row(41, sample_ns=798_000_000), "p99"),
    (_row(0, sample_ns=1), "histogram"),
    (_row(4, sample_ns=None, outcome="BENCH_TIMEOUT"), "outcome"),
    (_starts(lambda rows: rows.__setitem__(4, recording.Recorder._missing(rows[4]["unit"], 4, "entry_stopped"))), "outcome"),
    (_starts(lambda rows: rows.__setitem__(4, recording.Recorder._missing(rows[4]["unit"], 4, "recorder_fault"))), "start_not_recorded"),
], ids=lambda value: value if isinstance(value, str) else "")
def test_a_damaged_record_is_refused_even_when_the_manifest_agrees(
    run: Path, capsys, damage: Callable[[dict], None], reason: str
) -> None:
    path = run / "default/candidate-1" / recording.FILE_NAME
    record = json.loads(path.read_bytes())
    damage(record)
    path.write_bytes(corpus.canonical_bytes(record))
    _seal(run)
    code, lines = _read(run, capsys)
    assert code == 1 and lines[-1] == "COLD_STARTS:REFUSED"
    assert [line for line in lines if ":REFUSED:" in line] == [f"COLD_STARTS:default:candidate-1:REFUSED:{reason}"]
    assert "COLD_STARTS_DECIDING:default:repeatability:compat_engine_core:p99 NOT_SHOWN:candidate-1" in lines


@pytest.mark.parametrize("damage", [
    lambda data: data[:-40], lambda data: data[:-1], lambda data: data + b"\n", lambda data: data.replace(b"\n", b"\r\n"),
    lambda data: json.dumps(json.loads(data)).encode(), lambda data: b"",
    lambda data: data.replace(b'"place":4,', b'"place":4,"place":4,', 1),
], ids=["cut-off", "no-line-feed", "two-line-feeds", "crlf", "spaces", "empty", "doubled-key"])
def test_a_file_that_is_cut_off_or_not_canonical_is_refused(run: Path, capsys, damage: Callable[[bytes], bytes]) -> None:
    path = run / "long/baseline" / recording.FILE_NAME
    path.write_bytes(damage(path.read_bytes()))
    _seal(run)
    code, lines = _read(run, capsys)
    assert code == 1 and "COLD_STARTS:long:baseline:REFUSED:not_canonical" in lines


def test_a_missing_or_altered_file_of_a_named_run_is_refused(run: Path, capsys) -> None:
    changed = run / "default/candidate-2" / recording.FILE_NAME
    changed.write_bytes(changed.read_bytes().replace(b'"cpu_user_us":', b'"cpu_user_us":1', 1))
    (run / "long/candidate-1" / recording.FILE_NAME).unlink()
    (run / "long/candidate-2" / reader.REPORT_NAME).unlink()
    comparison = json.loads((run / "long/regression.json").read_bytes())
    comparison["comparisons"][1]["inputs"]["baseline"]["report_sha256"] = "0" * 64
    (run / "long/regression.json").write_bytes(corpus.canonical_bytes(comparison))
    manifest = json.loads((run / "run_manifest.json").read_bytes())
    for output in manifest["outputs"]:
        if output["path"] == "long/regression.json":
            output["sha256"], output["size_bytes"] = corpus.sha256_file(run / output["path"]), (run / output["path"]).stat().st_size
    (run / "run_manifest.json").write_bytes(corpus.canonical_bytes(manifest))
    code, lines = _read(run, capsys)
    assert code == 1 and [line for line in lines if ":REFUSED:" in line] == [
        "COLD_STARTS:default:candidate-2:REFUSED:manifest:cold_starts.json", "COLD_STARTS:long:candidate-1:REFUSED:record_absent",
        "COLD_STARTS:long:candidate-2:REFUSED:no_report", "COLD_STARTS:long:comparison:REFUSED:comparison_inputs"]


def test_a_directory_that_is_no_named_release_run_is_an_input_refusal(run: Path, capsys) -> None:
    _seal(run, declared_update=None)
    for folder in (run, run / "default", run / "nowhere"):
        assert reader.command(folder) == 5
        printed = capsys.readouterr()
        assert (printed.out, printed.err) == ("", "BENCH_COLD_STARTS_RUN_INVALID\n")
