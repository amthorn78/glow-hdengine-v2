"""The record of every measured cold start of a named release run (HDE-CRD-0006 WU-PR-12).

A report keeps percentiles and a histogram, so after a missed cold limit nobody can
see which start decided it.  In a release bench run that uses a declared update, the
driver sets ``HDE_BENCH_COLD_START_SERIES`` in the container of each measured run.
The bench's parent process then writes ``cold_starts.json`` beside that run's report.
Without the variable this module does nothing.

* It only watches.  It reads before the start's timer begins and after the process has
  ended, and writes after the last measurement.  No measured process imports it.
* A fault here never stops a run, changes its exit status or hides its failure: a
  reading becomes ``unavailable`` with a reason, a start ``missing`` with a reason, and
  a file that cannot be written one line on stderr.  An existing file is never replaced.
* A counter whose total since the machine started is still zero at the end is not shown
  to count: it then has no value in the whole series, never a zero.
* The record holds times and counts only: no request, payload, header, person,
  environment or secret.  It feeds no measured value and no decision.

Limits: a bench process that is killed leaves no file.  The bench starts one process at
a time, so the accounting of ended children between two readings is that one process's.
``tools/bench/cold_start_reader.py`` checks a record against its report.
"""

from __future__ import annotations

import os
import resource
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

from tools.bench import corpus, governance_table

SCHEMA = "hde_bench_cold_starts.v1"
FILE_NAME = "cold_starts.json"
#: Set by ``tools/ci/release_bench.py`` alone.  A report keeps its command line, not its
#: environment, so the switch changes no report; no child receives it.
SERIES_VARIABLE = "HDE_BENCH_COLD_START_SERIES"
SERIES = ("candidate-1", "candidate-2", "baseline")
SAMPLE = "sample"
NO_REPORT = "no_report"
#: Why a reading is unavailable, and why a planned start has no observation.
UNAVAILABLE = ("counter_fell", "field_missing", "not_shown_to_count", "unreadable")
MISSING = ("entry_stopped", "recorder_fault", "run_ended")
#: Machine counter -> its field in the first line of ``/proc/stat``.
COUNTERS: Mapping[str, int] = {"iowait": 5, "steal": 8}
STAT_PATH = "/proc/stat"

_PROCESS = {
    "interval": "spawn to the end of the process, a killed one included",
    "scope": "the process and the descendants it waited for",
}
_MACHINE = {
    "interval": "just before the spawn to just after the end of the process",
    "resolution": "1 tick; counters.ticks_per_second ticks are one second",
    "scope": "all processors of the machine",
    "unit": "ticks",
}
#: What each field of a start is.  The user and system parts come from the scheduler's
#: exact run time, which the kernel divides by timer ticks.
READINGS: Mapping[str, Mapping[str, str]] = {
    "cpu_system_us": {**_PROCESS, "resolution": "1 us; the kernel estimates the split into user and system",
                      "source": "getrusage(RUSAGE_CHILDREN).ru_stime in the bench parent", "unit": "us"},
    "cpu_user_us": {**_PROCESS, "resolution": "1 us; the kernel estimates the split into user and system",
                    "source": "getrusage(RUSAGE_CHILDREN).ru_utime in the bench parent", "unit": "us"},
    "iowait_ticks": {**_MACHINE, "source": "/proc/stat, first line, iowait"},
    "major_faults": {**_PROCESS, "resolution": "1", "source": "getrusage(RUSAGE_CHILDREN).ru_majflt in the bench parent",
                     "unit": "count"},
    "sample_ns": {"interval": "spawn to first line", "resolution": "1 ns", "scope": "the process",
                  "source": "the report's own sample, time.perf_counter_ns in the bench parent", "unit": "ns"},
    "steal_ticks": {**_MACHINE, "source": "/proc/stat, first line, steal"},
}
STATEMENTS = (
    "More computing time does not mean more work.",
    "Machine totals do not show what the process waited for.",
)

Total = int | str  # a total, or the reason why there is none


def _usage() -> dict[str, Total]:
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    return {"cpu_system_us": round(used.ru_stime * 1e6), "cpu_user_us": round(used.ru_utime * 1e6),
            "major_faults": used.ru_majflt}


def machine_totals() -> dict[str, Total]:
    """Both machine counters since the machine started, in ticks."""

    try:
        descriptor = os.open(STAT_PATH, os.O_RDONLY)
        try:
            fields = os.read(descriptor, 512).split(b"\n", 1)[0].split()
        finally:
            os.close(descriptor)
    except OSError:
        return dict.fromkeys(COUNTERS, "unreadable")
    if fields[:1] != [b"cpu"]:
        fields = []
    return {name: int(fields[at]) if len(fields) > at and fields[at].isdigit() else "field_missing"
            for name, at in COUNTERS.items()}


def _read() -> dict[str, Total]:
    try:
        return {**_usage(), **{f"{name}_ticks": total for name, total in machine_totals().items()}}
    except Exception:  # whatever goes wrong here, the run goes on
        return dict.fromkeys(set(READINGS) - {"sample_ns"}, "unreadable")


def _stated(value: Total) -> int | dict[str, str]:
    return {"unavailable": value} if isinstance(value, str) else value


def _between(before: Total, after: Total) -> int | dict[str, str]:
    for total in (before, after):
        if isinstance(total, str):
            return _stated(total)
    return after - before if after >= before else _stated("counter_fell")


def shown_to_count(begin: Total, end: Total) -> bool:
    """Whether a counter's last known total since the machine started is above zero."""

    last = begin if isinstance(end, str) else end
    return not isinstance(last, str) and last > 0


class Recorder:
    """The record of one series.  Every planned start is ``missing`` until it is observed."""

    def __init__(
        self, *, series: str, profile: str, units: Sequence[str], planned: int, image: str, source_commit: str, out: Path
    ) -> None:
        self.identity = {"image": image, "profile": profile, "series": series, "source_commit": source_commit}
        self.path = out.parent / FILE_NAME
        self.report_sha256 = NO_REPORT
        self.starts = {(unit, place): self._missing(unit, place, "run_ended") for unit in units for place in range(planned)}
        self.begin = machine_totals()
        self.before: dict[str, Total] = {}
        self.after: dict[str, Total] = {}

    @staticmethod
    def _missing(unit: str, place: int, reason: str) -> dict[str, Any]:
        return {"outcome": "missing", "place": place, "reason": reason, "unit": unit}

    def before_start(self) -> None:
        self.before = _read()

    def after_start(self) -> None:
        self.after = _read()

    def settle(self, unit: str, place: int, samples: Sequence[int], failure: Mapping[str, Any] | None) -> None:
        """One ended start, after the bench judged it: its sample if the bench took one, else the bench's own failure."""

        try:
            row = {"outcome": SAMPLE if samples else str(failure["code"]), "place": place, "unit": unit,
                   "sample_ns": samples[0] if samples else None}
            row.update({name: _between(self.before[name], self.after[name]) for name in READINGS if name != "sample_ns"})
        except Exception:
            row = self._missing(unit, place, "recorder_fault")
        self.starts[unit, place] = row
        if failure is not None:  # the bench stops an entry at its first failure
            for later in [key for key in self.starts if key[0] == unit and key[1] > place]:
                self.starts[later] = self._missing(*later, "entry_stopped")

    def document(self) -> dict[str, Any]:
        end = machine_totals()
        starts = [dict(row) for row in self.starts.values()]
        for name in COUNTERS:
            if not shown_to_count(self.begin[name], end[name]):
                for row in starts:
                    if isinstance(row.get(f"{name}_ticks"), int):
                        row[f"{name}_ticks"] = _stated("not_shown_to_count")
        return {
            **self.identity,
            "counters": {
                **{name: {"begin": _stated(self.begin[name]), "end": _stated(end[name])} for name in COUNTERS},
                "ticks_per_second": os.sysconf("SC_CLK_TCK"),
            },
            "readings": {name: dict(reading) for name, reading in READINGS.items()},
            "report_sha256": self.report_sha256,
            "schema_version": SCHEMA,
            "starts": starts,
            "statements": list(STATEMENTS),
        }

    def write(self, root: Path) -> None:
        """Write the record once, whole or not at all, by the report's own path rule and atomic writer."""

        try:
            from tools.bench import report

            report.check_output_path(self.path, root)
            if os.path.lexists(self.path):
                raise corpus.BenchRefusal("destination_occupied")
            report._write_atomic(self.path, corpus.canonical_bytes(self.document()))
        except Exception as error:
            _say("NOT_WRITTEN", error)


def _say(what: str, error: Exception) -> None:
    print(f"BENCH_COLD_STARTS:{what}:{getattr(error, 'code', None) or type(error).__name__}", file=sys.stderr)


def from_environment(
    environment: Mapping[str, str], *, profile: str, temperatures: Sequence[str], units: Sequence[str], out: Path,
    image: str | None, source_commit: str | None,
) -> Recorder | None:
    """The recorder the release bench driver asked for, or ``None``."""

    series = environment.get(SERIES_VARIABLE)
    if series is None:
        return None
    try:
        if series not in SERIES or image is None or source_commit is None:
            raise corpus.BenchRefusal("series_or_image_invalid")
        return Recorder(
            series=series, profile=profile, units=units if "cold" in temperatures else (),
            planned=governance_table.run_shape(profile, "cold").processes, image=image, source_commit=source_commit, out=out,
        )
    except Exception as error:
        _say("NOT_RECORDED", error)
        return None
