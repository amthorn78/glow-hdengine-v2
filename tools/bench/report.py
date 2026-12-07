"""Bench report: comparability fields, required-field check and canonical writer.

HDE-EPIC044 WU-PR-03 (HDE Governance §6.1.2 "Required comparability fields";
HDE Build Notes addendum 2.2 R-3).  The writer refuses a report with a missing
field and writes nothing, not even a partial file.  It writes no raw samples and
no latency statistic: percentiles, histograms, counters and comparators are
added to the same report by HDE-EPIC044 WU-PR-04.
"""

from __future__ import annotations

import os
import platform
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from tools.bench import corpus, governance_table, guard
from tools.bench.corpus import BenchRefusal

REPORT_SCHEMA = "hde_bench_report.v1"
STATEMENTS = {
    "corpus": "Produced on the benchmark corpus of HDE Build Notes addendum 2.2: fixtures/charts/alice.json and fixtures/charts/bob.json.",
    "provenance": "Establishes no Human Design provenance under HDE Governance §6.2 and no product correctness on inputs from the sanctioned boundary.",
    "slo": "Controlled bench evidence; establishes no production SLO attainment.",
}
SAMPLE_SPAN = {"warm": "invocation_call_return", "cold": "spawn_to_first_result"}
PAIR_SCHEDULE = "ordered_distinct_pairs_ascii_round_robin"

REQUIRED_RUN_FIELDS: tuple[str, ...] = (
    "schema_version",
    "statements.corpus",
    "statements.provenance",
    "statements.slo",
    "comparability.source.commit",
    "comparability.source.tree",
    "comparability.release_id",
    "comparability.fixture_manifest_sha256",
    "comparability.python.implementation",
    "comparability.python.version",
    "comparability.dependency_lock_sha256",
    "comparability.os.family",
    "comparability.os.version",
    "comparability.os.kernel",
    "comparability.architecture",
    "comparability.cpu_model",
    "comparability.logical_cpu_allocation.affinity",
    "comparability.logical_cpu_allocation.cgroup_cpu_max",
    "comparability.memory_allocation.mem_total_kib",
    "comparability.memory_allocation.cgroup_memory_max",
    "comparability.locale.LC_ALL",
    "comparability.locale.LANG",
    "comparability.locale.TZ",
    "comparability.rails.SAFE_MODE",
    "comparability.rails.ALLOW_NETWORK",
    "comparability.rails.rails_state",
    "comparability.rails.child_environment",
    "comparability.rails.network_guard.kind",
    "comparability.rails.network_guard.refused_events",
    "comparability.database_fixture_posture",
    "comparability.timer.unit",
    "comparability.timer.source",
    "comparability.timer.clock",
    "comparability.histogram_edges_ms",
    "entries",
    "overall_result",
)
REQUIRED_ENTRY_FIELDS: tuple[str, ...] = (
    "surface",
    "kind",
    "profile",
    "cache_temperature",
    "profile_definition",
    "process_replica_count",
    "warmup_count.total",
    "warmup_count.per_process",
    "measurement_count.total",
    "measurement_count.per_process",
    "concurrency",
    "timeout_ms",
    "workers",
    "threads",
    "correctness.result",
    "correctness.checks",
    "samples.expected",
    "samples.collected",
    "samples.timeouts",
    "samples.failed",
    "samples.missing",
    "samples.replaced",
    "samples.retries",
    "network_guard.processes",
    "network_guard.attempts",
    "result",
)
_HEX40 = re.compile(r"[0-9a-f]{40}")


def _unavailable(field: str) -> BenchRefusal:
    return BenchRefusal(f"BENCH_HOST_FACT_UNAVAILABLE:{field}")


def _git(root: Path, *args: str) -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, check=True, timeout=None
        )
    except (OSError, subprocess.CalledProcessError):
        raise _unavailable("source_commit") from None
    return completed.stdout


def source_identity(root: Path) -> dict[str, str]:
    commit = _git(root, "rev-parse", "HEAD").strip()
    if not _HEX40.fullmatch(commit):
        raise _unavailable("source_commit")
    status = _git(root, "status", "--porcelain", "--untracked-files=no")
    return {"commit": commit, "tree": "clean" if not status.strip() else "modified"}


def _os_release() -> str:
    try:
        text = Path("/etc/os-release").read_text(encoding="utf-8")
    except OSError:
        raise _unavailable("os_version") from None
    fields = {}
    for line in text.splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            fields[key.strip()] = value.strip().strip('"')
    if not fields.get("ID") or not fields.get("VERSION_ID"):
        raise _unavailable("os_version")
    return f"{fields['ID']} {fields['VERSION_ID']}"


def _cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition(":")
            if sep and key.strip() == "model name" and value.strip():
                return value.strip()
    except OSError:
        pass
    raise _unavailable("cpu_model")


def _mem_total_kib() -> int:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    raise _unavailable("mem_total_kib")


def _affinity() -> int:
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        raise _unavailable("logical_cpu_allocation") from None


def _cgroup(name: str) -> str:
    path = Path("/sys/fs/cgroup") / name
    try:
        return path.read_text(encoding="utf-8").strip() or "absent"
    except OSError:
        return "absent"


def collect_comparability(
    root: Path, *, release_id: str, manifest_sha256: str, child_environment: Mapping[str, str]
) -> dict[str, Any]:
    """Every run-level comparability field of HDE Governance §6.1.2."""

    try:
        lock_sha256 = corpus.sha256_file(root / "requirements.lock")
    except OSError:
        lock_sha256 = ""
    family = platform.system()
    if family != "Linux":
        raise _unavailable("os_family")
    return {
        "architecture": platform.machine(),
        "cpu_model": _cpu_model(),
        "database_fixture_posture": "none",
        "dependency_lock_sha256": lock_sha256,
        "fixture_manifest_sha256": manifest_sha256,
        "histogram_edges_ms": list(governance_table.HISTOGRAM_EDGES_MS),
        "locale": {key: child_environment[key] for key in ("LC_ALL", "LANG", "TZ")},
        "logical_cpu_allocation": {"affinity": _affinity(), "cgroup_cpu_max": _cgroup("cpu.max")},
        "memory_allocation": {"cgroup_memory_max": _cgroup("memory.max"), "mem_total_kib": _mem_total_kib()},
        "os": {"family": family, "kernel": platform.release(), "version": _os_release()},
        "python": {"implementation": platform.python_implementation(), "version": platform.python_version()},
        "rails": {
            "ALLOW_NETWORK": child_environment["ALLOW_NETWORK"],
            "SAFE_MODE": child_environment["SAFE_MODE"],
            "child_environment": dict(sorted(child_environment.items())),
            "network_guard": {"kind": guard.GUARD_KIND, "refused_events": sorted(guard.REFUSED_EVENTS)},
            "rails_state": "closed",
        },
        "release_id": release_id,
        "source": source_identity(root),
        "timer": {
            "clock": time.get_clock_info("perf_counter").implementation,
            "source": "time.perf_counter_ns",
            "unit": governance_table.TIMER_UNIT,
        },
    }


def _lookup(value: Any, path: str) -> Any:
    for part in path.split("."):
        if not isinstance(value, Mapping) or part not in value:
            return None
        value = value[part]
    return value


def _is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, (str, list, tuple, dict)) and len(value) == 0)


def first_missing(report: Mapping[str, Any]) -> str | None:
    """The first required field that is absent, null or empty, in list order."""

    for path in REQUIRED_RUN_FIELDS:
        if _is_missing(_lookup(report, path)):
            return path
    for position, entry in enumerate(report.get("entries") or ()):
        for path in REQUIRED_ENTRY_FIELDS:
            if _is_missing(_lookup(entry, path)):
                return f"entries[{position}].{path}"
    return None


#: The one directory inside the repository a caller may name: the release
#: report's (WU-PR-13 commits ``artifacts/bench/bench_report_<RELEASE_ID>.json``).
RELEASE_REPORT_DIRECTORY = ("artifacts", "bench")


def check_output_path(out: Path, root: Path) -> None:
    """Refuse a destination that is not a file in an existing directory, or that
    lies inside the repository ``root`` other than under ``artifacts/bench/``.

    The report's bytes land in ``out``'s directory (a temporary file there, then
    ``os.replace``), so that directory is resolved, symlinked ancestors
    included, before the comparison.
    """

    if not out.parent.is_dir() or out.is_dir():
        raise BenchRefusal("BENCH_OUTPUT_PATH_INVALID")
    repository = root.resolve()
    destination = out.parent.resolve() / out.name
    if destination.is_relative_to(repository) and not destination.is_relative_to(
        repository.joinpath(*RELEASE_REPORT_DIRECTORY)
    ):
        raise BenchRefusal("BENCH_OUTPUT_PATH_IN_REPOSITORY")


def build_report(
    comparability: Mapping[str, Any],
    entries: Sequence[Mapping[str, Any]],
    *,
    parent_guard_attempts: int,
    command: Sequence[str],
) -> dict[str, Any]:
    overall = "PASS" if entries and all(e.get("result") == "PASS" for e in entries) and parent_guard_attempts == 0 else "FAIL"
    return {
        "comparability": dict(comparability),
        "entries": [dict(entry) for entry in entries],
        "overall_result": overall,
        "provenance": {
            "command": list(command),
            "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "parent_guard_attempts": parent_guard_attempts,
        },
        "schema_version": REPORT_SCHEMA,
        "statements": dict(STATEMENTS),
    }


def write_report(report: Mapping[str, Any], out: Path, *, root: Path) -> bytes:
    """Refuse a missing field or a refused destination; otherwise write canonical bytes atomically."""

    missing = first_missing(report)
    if missing is not None:
        raise BenchRefusal(f"BENCH_REPORT_FIELD_MISSING:{missing}")
    check_output_path(out, root)
    data = corpus.canonical_bytes(report)
    temporary = out.with_name(f".{out.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, out)
    finally:
        if temporary.exists():
            temporary.unlink()
    return data
