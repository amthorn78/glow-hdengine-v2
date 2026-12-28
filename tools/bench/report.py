"""Bench report: comparability fields, required-field check and canonical writers.

HDE-EPIC044 WU-PR-03 (HDE Governance §6.1.2 "Required comparability fields";
HDE Build Notes addendum 2.2 R-3) and WU-PR-04 (§6.1.2 to §6.1.4, §6.2,
Appendix C.5).  The writer refuses a report with a missing field and writes
nothing, not even a partial file.  The report holds no raw sample; in a named release
run ``tools/bench/cold_start_record.py`` writes the cold ones into a file beside it.

WU-PR-04 extends the report, schema ``hde_bench_report.v2``: per passing entry
the percentiles, cumulative histogram and counters; per ``default`` warm
governed entry the §6.2 budget; the run's parity, transport and counters
blocks; the names of the run's two other outputs; and, in a comparator's
output, its comparisons.  ``overall_result`` stays the conjunction of every
decisive check.

A run writes three outputs into the directory of the report path the caller
names: the report, ``parity_identity_<release_id>.log`` and
``transport_headers_<release_id>/`` with its five header snapshots.  Inside the
repository only ``artifacts/bench/`` is admitted, and there only a destination
that does not already exist, so no tracked file is ever replaced.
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

from engine.ops import metrics_vocabulary
from tools.bench import corpus, governance_table, guard
from tools.bench.corpus import BenchRefusal
from tools.bench.parity import RUN_CHECKS, SNAPSHOTS, TRANSPORT_CHECKS

REPORT_SCHEMA = "hde_bench_report.v2"
PARITY_LOG_SCHEMA = "hde_bench_parity_log.v1"
BUDGET_STATEMENT = (
    "A budget result covers the §6.2 limits and the hard conditions the run evaluates; "
    "a condition marked REFERENCED is established by its named evidence at the same source commit, not by this run."
)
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
    # HDE-EPIC044 WU-PR-04: extended, not replaced.
    "budget_statement",
    "parity.result",
    *(f"parity.checks.{name}" for name in RUN_CHECKS),
    "parity.network_guard.processes",
    "parity.network_guard.attempts",
    "transport.result",
    *(f"transport.checks.{name}" for name in TRANSPORT_CHECKS),
    "transport.snapshots",
    "counters",
    "outputs.parity_log",
    "outputs.transport_headers",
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


_IMAGE_REFERENCE = re.compile(r"[a-z0-9][a-z0-9.-]*(?::[0-9]+)?/[a-z0-9._/-]+@sha256:[0-9a-f]{64}")
_COMMIT = re.compile(r"[0-9a-f]{40}")


def code_under_test(image: str | None, commit: str | None) -> dict[str, str] | None:
    """The identity of the image whose tree is the code root, or ``None`` for a checkout run.

    HDE-EPIC044 WU-PR-05: the release bench workflow mounts this checkout's
    harness and corpus into a published image and runs there; the image's tree
    holds no ``.git``, so its source identity is given, never read from ``git``.
    """

    if image is None and commit is None:
        return None
    if (
        not isinstance(image, str) or not isinstance(commit, str)
        or not _IMAGE_REFERENCE.fullmatch(image) or not _COMMIT.fullmatch(commit)
    ):
        raise BenchRefusal("BENCH_CODE_IMAGE_INVALID")
    return {"image": image, "source_commit": commit}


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
    root: Path, *, release_id: str, manifest_sha256: str, child_environment: Mapping[str, str],
    code_under_test: Mapping[str, str] | None = None,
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
        "histogram_edges_ms": list(metrics_vocabulary.HISTOGRAM_EDGES_MS),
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
        "source": (
            source_identity(root) if code_under_test is None
            else {"commit": code_under_test["source_commit"], "tree": "image"}
        ),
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


_STATISTICS_FIELDS: tuple[str, ...] = (
    "statistics.sample_count",
    "statistics.percentiles.p50.ns",
    "statistics.percentiles.p50.ms",
    "statistics.percentiles.p95.ns",
    "statistics.percentiles.p95.ms",
    "statistics.percentiles.p99.ns",
    "statistics.percentiles.p99.ms",
    "statistics.histogram.bucket_counts",
    "statistics.histogram.cumulative_counts",
    "statistics.histogram.overflow_count",
)


def conditional_entry_fields(entry: Mapping[str, Any]) -> tuple[str, ...]:
    """The fields an entry requires because of what it is (HDE-EPIC044 WU-PR-04).

    A passing entry carries its statistics (with the Governance metric name for
    the three surfaces §6.1.2 names one for, and the Reader's counters); a
    ``default`` warm entry of a budgeted surface carries its budget result, and
    the p95 and p99 results when it has statistics.
    """

    from tools.bench import stats

    surface = entry.get("surface")
    fields: list[str] = []
    passed = entry.get("result") == "PASS"
    if passed:
        fields += _STATISTICS_FIELDS
        if surface in stats.HISTOGRAM_METRIC_BY_UNIT:
            fields.append("statistics.histogram_metric")
        if surface == "reader_dev_harness":
            fields.append("statistics.counters")
    budgeted = (entry.get("profile"), entry.get("cache_temperature")) == governance_table.BUDGET_PROFILE
    if budgeted and governance_table.release_budget(str(surface)) is not None:
        fields.append("budget.result")
        if passed:
            fields += ["budget.p95.result", "budget.p99.result"]
    return tuple(fields)


def first_missing(report: Mapping[str, Any]) -> str | None:
    """The first required field that is absent, null or empty, in list order."""

    for path in REQUIRED_RUN_FIELDS:
        if _is_missing(_lookup(report, path)):
            return path
    for position, entry in enumerate(report.get("entries") or ()):
        for path in REQUIRED_ENTRY_FIELDS:
            if _is_missing(_lookup(entry, path)):
                return f"entries[{position}].{path}"
    for position, entry in enumerate(report.get("entries") or ()):
        for path in conditional_entry_fields(entry):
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


def overall_result(report: Mapping[str, Any]) -> str:
    """The conjunction of every decisive check the report holds; no averaging, no majority vote."""

    entries = report.get("entries") or []
    checks = [
        bool(entries) and all(entry.get("result") == "PASS" for entry in entries),
        (report.get("provenance") or {}).get("parent_guard_attempts") == 0,
        (report.get("parity") or {}).get("result") == "PASS",
        (report.get("transport") or {}).get("result") == "PASS",
        all((entry.get("budget") or {}).get("result", "PASS") == "PASS" for entry in entries),
        all(comparison.get("result") == "PASS" for comparison in report.get("comparisons") or []),
    ]
    return "PASS" if all(checks) else "FAIL"


def output_names(release_id: str) -> dict[str, str]:
    """The run's other two outputs, named as HDE Governance Appendix C.5 names them."""

    return {
        "parity_log": f"parity_identity_{release_id}.log",
        "transport_headers": f"transport_headers_{release_id}/",
    }


def run_output_paths(out: Path, release_id: str) -> tuple[Path, Path]:
    names = output_names(release_id)
    return out.parent / names["parity_log"], out.parent / names["transport_headers"].rstrip("/")


def _refuse_existing_in_repository(path: Path, repository: Path) -> None:
    destination = path.parent.resolve() / path.name
    if destination.is_relative_to(repository) and os.path.lexists(destination):
        raise BenchRefusal("BENCH_OUTPUT_PATH_EXISTS")


def check_run_outputs(out: Path, root: Path, release_id: str) -> None:
    """Refuse, before measuring, any run output that would replace an existing path in the repository.

    ``check_output_path`` has already admitted ``out``'s directory.  The log and
    the snapshot directory sit in the same directory.
    """

    repository = root.resolve()
    log_path, transport_dir = run_output_paths(out, release_id)
    for path in (out, log_path, transport_dir):
        _refuse_existing_in_repository(path, repository)
    if os.path.lexists(transport_dir):
        if not transport_dir.is_dir():
            raise BenchRefusal("BENCH_OUTPUT_PATH_INVALID")
        if transport_dir.resolve().is_relative_to(repository):
            raise BenchRefusal("BENCH_OUTPUT_PATH_EXISTS")


def build_report(
    comparability: Mapping[str, Any],
    entries: Sequence[Mapping[str, Any]],
    *,
    parent_guard_attempts: int,
    command: Sequence[str],
    parity: Mapping[str, Any],
    transport: Mapping[str, Any],
    counters: Sequence[Mapping[str, Any]],
    code_under_test: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "budget_statement": BUDGET_STATEMENT,
        "comparability": dict(comparability),
        "counters": [dict(row) for row in counters],
        "entries": [dict(entry) for entry in entries],
        "outputs": output_names(str(comparability.get("release_id", ""))),
        "parity": dict(parity),
        "provenance": {
            "command": list(command),
            "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "parent_guard_attempts": parent_guard_attempts,
        },
        "schema_version": REPORT_SCHEMA,
        "statements": dict(STATEMENTS),
        "transport": dict(transport),
    }
    if code_under_test is not None:
        report["provenance"]["code_under_test"] = dict(code_under_test)
    report["overall_result"] = overall_result(report)
    return report


def _write_atomic(path: Path, data: bytes) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def write_report(report: Mapping[str, Any], out: Path, *, root: Path) -> bytes:
    """Refuse a missing field or a refused destination; otherwise write canonical bytes atomically."""

    missing = first_missing(report)
    if missing is not None:
        raise BenchRefusal(f"BENCH_REPORT_FIELD_MISSING:{missing}")
    check_output_path(out, root)
    _refuse_existing_in_repository(out, root.resolve())
    data = corpus.canonical_bytes(report)
    _write_atomic(out, data)
    return data


def snapshot_bytes(lines: Sequence[str]) -> bytes:
    """Header lines only, one per line, each LF-terminated (HDE Schemas and Artifacts)."""

    return "".join(f"{line}\n" for line in lines).encode("utf-8")


def render_parity_log(report: Mapping[str, Any]) -> bytes:
    """Keys and digests only, in a fixed order; no payload byte, header value or timestamp."""

    comparability = report["comparability"]
    parity = report["parity"]
    transport = report["transport"]
    lines = [
        f"schema={PARITY_LOG_SCHEMA}",
        f"release_id={comparability['release_id']}",
        f"source_commit={comparability['source']['commit']}",
        f"fixture_manifest_sha256={comparability['fixture_manifest_sha256']}",
    ]
    for pair in sorted(parity.get("digests") or {}):
        lines.append(f"pair={pair}")
        digests = parity["digests"][pair]
        for key in (
            "reader_v1_sha256",
            "reader_v1_second_run_sha256",
            "cli_reader_v1_sha256",
            "presenter_sha256",
            "idempotence_hash_stored",
            "idempotence_hash_recomputed",
        ):
            lines.append(f"{key}={digests.get(key, '')}")
    for name in RUN_CHECKS:
        lines.append(f"check.{name}={parity['checks'].get(name, 'FAIL')}")
    for entry in report["entries"]:
        prefix = f"entry.{entry['surface']}.{entry['profile']}.{entry['cache_temperature']}"
        entry_parity = entry.get("parity") or {}
        for name, result in (entry_parity.get("checks") or {}).items():
            lines.append(f"{prefix}.{name}={result}")
        for pair, digests in sorted((entry_parity.get("observed") or {}).items()):
            for digest in digests:
                lines.append(f"{prefix}.observed.{pair}={digest}")
    for name in TRANSPORT_CHECKS:
        lines.append(f"transport.{name}={transport['checks'].get(name, 'FAIL')}")
    guard_block = parity.get("guard") or {}
    lines += [
        f"guard.parity_process_attempts={guard_block.get('parity_process_attempts', '')}",
        f"guard.bootstrap_records={guard_block.get('bootstrap_records', '')}",
        f"guard.bootstrap_attempts={guard_block.get('bootstrap_attempts', '')}",
    ]
    entry_checks_ok = all(
        result == "PASS"
        for entry in report["entries"]
        for result in ((entry.get("parity") or {}).get("checks") or {}).values()
    )
    ok = parity.get("result") == "PASS" and transport.get("result") == "PASS" and entry_checks_ok
    lines.append(f"result={'PASS' if ok else 'FAIL'}")
    return "".join(f"{line}\n" for line in lines).encode("ascii")


def write_run_outputs(
    report: Mapping[str, Any], out: Path, *, root: Path, snapshots: Mapping[str, Sequence[str]]
) -> bytes:
    """Write the snapshots, then the parity log, then the report; each file atomically.

    A missing report field or a refused destination is refused before anything
    is written.  A snapshot not in ``snapshots`` (one whose headers were not
    admitted) is not written.
    """

    missing = first_missing(report)
    if missing is not None:
        raise BenchRefusal(f"BENCH_REPORT_FIELD_MISSING:{missing}")
    release_id = str(report["comparability"]["release_id"])
    check_output_path(out, root)
    check_run_outputs(out, root, release_id)
    log_path, transport_dir = run_output_paths(out, release_id)
    parity_log = render_parity_log(report)
    data = corpus.canonical_bytes(report)
    transport_dir.mkdir(exist_ok=True)
    for name in SNAPSHOTS:
        if name in snapshots:
            _write_atomic(transport_dir / f"{name}.headers.txt", snapshot_bytes(snapshots[name]))
    _write_atomic(log_path, parity_log)
    _write_atomic(out, data)
    return data
