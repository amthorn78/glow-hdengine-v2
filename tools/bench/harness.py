"""Parent of a bench run: run shapes to processes, supervision and assembly.

HDE-EPIC044 WU-PR-03 (HDE Governance §6.1.1 to §6.1.3; instruction S-1, S-2,
S-5).  One child process per warm replica and per cold start, run one after
another; warm before cold for each unit.  Timeouts are enforced by deadline:
a warm replica's own watchdog, a cold start's parent deadline, and a bound on
every warm replica derived only from Governance's numbers.  A timed-out or
over-bound child's process group is killed and reaped.  An entry stops at its
first failed sample; nothing is retried or replaced.

HDE-EPIC044 WU-PR-04 (HDE Governance §6.1.1 to §6.1.4, §6.2): before the first
entry the parent runs the guarded parity process once (``tools/bench/parity.py``);
after each entry it requires the bytes the Reader and Presenter produced under
load to equal the parity bytes, pair by pair; then, for every entry that passed,
it computes the statistics (``tools/bench/stats.py``) and, for a ``default`` warm
governed entry, the §6.2 budget with its hard conditions from the same run.  It
writes the report, the parity log and the five transport snapshots beside the
caller-named report path.
"""

from __future__ import annotations

import os
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from tools.bench import corpus, expected, governance_table, guard, parity, report, stats, surfaces
from tools.bench.corpus import BenchRefusal
from tools.bench.governance_table import RunShape

ROOT = Path(__file__).resolve().parents[2]
EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_REFUSAL = 5
CHILD_EXIT_TIMEOUT = 3
CORRECTNESS_PREFIXES = (
    "BENCH_CORRECTNESS_FAIL",
    "BENCH_OUTCOME_FAIL",
    "BENCH_MANIFEST_DIGEST_MISMATCH",
    "BENCH_FIXTURE_DIGEST_MISMATCH",
    "BENCH_EXPECTATION_",
    "BENCH_PARITY_FAIL",
)
#: The Core budget's hard condition that the run does not produce (plan reading PR-R7).
GOVERNED_MATH_GOLDENS = {
    "binding": "comparability.source.commit",
    "evidence": "tests/m10_v2/test_family_goldens.py over tests/fixtures/magic10/v2/goldens.json",
    "name": "governed_math_goldens",
    "result": "REFERENCED",
}


@dataclass
class EntryResult:
    """One unit at one profile and temperature.

    The parent alone keeps release samples, outside the v2 report.
    """

    unit: str
    kind: str
    check_name: str
    shape: RunShape
    collected: int = 0
    failed: int = 0
    timeouts: int = 0
    processes: int = 0
    guard_attempts: int = 0
    completed: bool = False
    failure: dict[str, Any] | None = None
    samples_ns: list[int] = field(default_factory=list)
    trace: list[dict] | None = None
    extra_checks: tuple[str, ...] = ()
    observations: dict[str, set[str]] = field(default_factory=dict)
    parity_checks: dict[str, str] = field(default_factory=dict)

    def fail(self, code: str, **detail: Any) -> None:
        if self.failure is None:
            self.failure = {"code": code, **detail}

    @property
    def correctness(self) -> str:
        if self.failure is not None and str(self.failure.get("code", "")).startswith(CORRECTNESS_PREFIXES):
            return "FAIL"
        return "PASS" if self.completed else "INCOMPLETE"

    @property
    def result(self) -> str:
        exact = self.collected == self.shape.measured_total and self.failed == 0 and self.timeouts == 0
        ok = self.correctness == "PASS" and exact and self.guard_attempts == 0 and self.failure is None
        return "PASS" if ok else "FAIL"

    def to_report(self) -> dict[str, Any]:
        shape = self.shape
        return {
            "cache_temperature": shape.temperature,
            "concurrency": shape.concurrency,
            "correctness": {
                "checks": [
                    "fixture_identities", "fixture_manifest_digest", "expectation_binding", self.check_name,
                    *self.extra_checks,
                ],
                "failure": self.failure,
                "result": self.correctness,
            },
            "kind": self.kind,
            "measurement_count": {"per_process": shape.measured_per_process, "total": shape.measured_total},
            "network_guard": {"attempts": self.guard_attempts, "processes": self.processes},
            "process_replica_count": shape.processes,
            "profile": shape.profile,
            "profile_definition": {
                **shape.as_dict(),
                "pair_schedule": report.PAIR_SCHEDULE,
                "sample_span": report.SAMPLE_SPAN[shape.temperature],
            },
            "result": self.result,
            "samples": {
                "collected": self.collected,
                "expected": shape.measured_total,
                "failed": self.failed,
                "missing": shape.measured_total - self.collected,
                "replaced": 0,
                "retries": 0,
                "timeouts": self.timeouts,
            },
            "surface": self.unit,
            "threads": shape.concurrency,
            "timeout_ms": shape.timeout_ms,
            "warmup_count": {"per_process": shape.warmup_per_process, "total": shape.warmup_total},
            "workers": 1,
            **(
                {
                    "parity": {
                        "checks": {name: self.parity_checks.get(name, "FAIL") for name in self.extra_checks},
                        "observed": {key: sorted(values) for key, values in sorted(self.observations.items())},
                    }
                }
                if self.extra_checks
                else {}
            ),
        }


def child_environment() -> dict[str, str]:
    """The seven keys every child receives, built from nothing."""

    from engine.runtime.determinism_env import DETERMINISM_ENV_PINS

    return {**DETERMINISM_ENV_PINS, "APP_ENV": "dev", "PYTHONHASHSEED": "0"}


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait()


def _stderr_tail(handle: Any) -> None:
    try:
        handle.seek(0)
        lines = handle.read().decode("utf-8", "replace").splitlines()[-20:]
    except OSError:
        return
    for line in lines:
        print(f"[child] {line}", file=sys.stderr)


def _records(stdout: bytes) -> list[dict[str, Any]]:
    import json

    out = []
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except ValueError:
            return []
        if isinstance(value, dict):
            out.append(value)
    return out


def child_argv(
    unit: str, shape: RunShape, process_index: int, *, manifest_sha256: str, release_id: str
) -> list[str]:
    argv = [
        sys.executable, "-m", "tools.bench.child",
        "--unit", unit,
        "--temperature", shape.temperature,
        "--process-index", str(process_index),
        "--manifest-sha256", manifest_sha256,
        "--release-id", release_id,
        "--timeout-ms", str(shape.timeout_ms),
    ]
    if shape.temperature == "warm":
        argv += [
            "--warmup", str(shape.warmup_per_process),
            "--measured", str(shape.measured_per_process),
            "--concurrency", str(shape.concurrency),
        ]
    return argv


def replica_bound_ms(shape: RunShape) -> int:
    """Cold timeout + (warm-up + measured per process) × warm timeout (Governance's numbers only)."""

    cold = governance_table.run_shape(shape.profile, "cold").timeout_ms
    return cold + (shape.warmup_per_process + shape.measured_per_process) * shape.timeout_ms


@dataclass
class ColdOutcome:
    elapsed_ns: int | None
    timed_out: bool
    returncode: int | None
    stdout: bytes
    bound_exceeded: bool = False
    pid: int = 0


def supervise_cold(argv: Sequence[str], *, cwd: Path, env: Mapping[str, str], timeout_ms: int) -> ColdOutcome:
    """Spawn a fresh process; time spawn to its first stdout line; kill and reap on expiry."""

    timeout_ns = timeout_ms * 1_000_000
    with tempfile.TemporaryFile() as err:
        start = time.perf_counter_ns()
        proc = subprocess.Popen(
            list(argv), cwd=str(cwd), env=dict(env), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=err, start_new_session=True,
        )
        selector = selectors.DefaultSelector()
        try:
            assert proc.stdout is not None
            fd = proc.stdout.fileno()
            selector.register(proc.stdout, selectors.EVENT_READ)
            buffer = b""
            first_ns: int | None = None
            eof = False
            while first_ns is None and not eof:
                remaining = start + timeout_ns - time.perf_counter_ns()
                if remaining <= 0:
                    break
                if not selector.select(remaining / 1e9):
                    continue
                chunk = os.read(fd, 65536)
                if not chunk:
                    eof = True
                    break
                buffer += chunk
                if b"\n" in buffer:
                    first_ns = time.perf_counter_ns()
            if first_ns is None and not eof:
                _kill_group(proc)
                return ColdOutcome(None, True, proc.returncode, buffer, pid=proc.pid)
            deadline = (first_ns if first_ns is not None else time.perf_counter_ns()) + timeout_ns
            while not eof:
                remaining = deadline - time.perf_counter_ns()
                if remaining <= 0:
                    _kill_group(proc)
                    return ColdOutcome(None if first_ns is None else first_ns - start, False, proc.returncode, buffer, True, proc.pid)
                if not selector.select(remaining / 1e9):
                    continue
                chunk = os.read(fd, 65536)
                if not chunk:
                    eof = True
                else:
                    buffer += chunk
            try:
                proc.wait(timeout=max(0.0, (deadline - time.perf_counter_ns()) / 1e9))
            except subprocess.TimeoutExpired:
                _kill_group(proc)
                return ColdOutcome(None if first_ns is None else first_ns - start, False, proc.returncode, buffer, True, proc.pid)
            if proc.returncode != 0:
                _stderr_tail(err)
            elapsed = None if first_ns is None else first_ns - start
            return ColdOutcome(elapsed, elapsed is not None and elapsed > timeout_ns, proc.returncode, buffer, pid=proc.pid)
        finally:
            selector.close()
            if proc.poll() is None:
                _kill_group(proc)
            if proc.stdout is not None:
                proc.stdout.close()


def run_warm_replica(argv: Sequence[str], *, cwd: Path, env: Mapping[str, str], bound_ms: int) -> tuple[int | None, bytes, bool]:
    """Run one warm replica to completion within its derived bound."""

    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(
            list(argv), cwd=str(cwd), env=dict(env), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=err, start_new_session=True,
        )
        try:
            try:
                stdout, _ = proc.communicate(timeout=bound_ms / 1000)
            except subprocess.TimeoutExpired:
                _kill_group(proc)
                proc.communicate()
                return proc.returncode, b"", True
            if proc.returncode not in (0, CHILD_EXIT_TIMEOUT):
                _stderr_tail(err)
            return proc.returncode, stdout, False
        finally:
            if proc.poll() is None:
                _kill_group(proc)


def absorb_record(entry: EntryResult, record: Mapping[str, Any], *, process_index: int, env: Mapping[str, str]) -> None:
    """Fold one child record into its entry and check the child's identity echo."""

    entry.processes += 1
    if entry.trace is not None:
        shape = entry.shape
        row = entry.trace[-1]
        for key in ("warmup_done", "collected", "failed", "timeouts", "guard_attempts", "process_index"):
            if type(record.get(key)) is not int or record[key] < 0:
                entry.fail("BENCH_CHILD_RECORD_INVALID", process_index=process_index)
                return
        if ("failure" not in record or (record["failure"] is not None and not isinstance(record["failure"], Mapping))
                or record["warmup_done"] > shape.warmup_per_process or record["collected"] > shape.measured_per_process):
            entry.fail("BENCH_CHILD_RECORD_INVALID", process_index=process_index)
            return
        row["discarded"] = record["warmup_done"]
        samples = record.get("samples_ns")
        count = record["collected"] if shape.temperature == "warm" else 0
        if (not isinstance(samples, list) or len(samples) != count
                or any(type(value) is not int or value < 0 for value in samples)
                or (not record.get("failure") and (record["warmup_done"] != shape.warmup_per_process
                    or record["collected"] != shape.measured_per_process))):
            entry.fail("BENCH_CHILD_RECORD_INVALID", process_index=process_index)
            return
    attempts = int(record.get("guard_attempts", 0))
    entry.guard_attempts += attempts
    import platform

    identity_ok = (
        record.get("unit") == entry.unit
        and record.get("temperature") == entry.shape.temperature
        and record.get("process_index") == process_index
        and record.get("python") == {"implementation": platform.python_implementation(), "version": platform.python_version()}
        and record.get("locale") == {key: env[key] for key in ("LC_ALL", "LANG", "TZ")}
        and record.get("rails") == {key: env[key] for key in ("SAFE_MODE", "ALLOW_NETWORK", "APP_ENV")}
    )
    failure = record.get("failure")
    if isinstance(failure, Mapping) and failure.get("code"):
        detail = {key: value for key, value in failure.items() if key != "code"}
        entry.fail(str(failure["code"]), **detail, process_index=process_index)
    elif failure:
        entry.fail("BENCH_CHILD_RECORD_INVALID", process_index=process_index)
    if not identity_ok:
        entry.fail("BENCH_CHILD_IDENTITY_MISMATCH", process_index=process_index)
    if attempts > 0:
        entry.fail("BENCH_NETWORK_ATTEMPT", process_index=process_index)
    entry.failed += int(record.get("failed", 0))
    entry.timeouts += int(record.get("timeouts", 0))
    observations = record.get("observations")
    if isinstance(observations, Mapping):
        for key, digests in observations.items():
            if isinstance(digests, list):
                entry.observations.setdefault(str(key), set()).update(str(d) for d in digests)


def absorb_warm(
    entry: EntryResult, returncode: int | None, stdout: bytes, over_bound: bool, *, process_index: int, env: Mapping[str, str]
) -> None:
    """Fold one warm replica's outcome into its entry."""

    if over_bound:
        entry.processes += 1
        entry.fail("BENCH_REPLICA_BOUND_EXCEEDED", process_index=process_index)
        return
    records = [r for r in _records(stdout) if r.get("event") == "record"]
    if returncode not in (0, CHILD_EXIT_TIMEOUT) or len(records) != 1:
        entry.processes += 1
        entry.fail(f"BENCH_CHILD_FAILED:{returncode}", process_index=process_index)
        return
    record = records[0]
    absorb_record(entry, record, process_index=process_index, env=env)
    if entry.trace is not None and entry.failure and entry.failure["code"] == "BENCH_CHILD_RECORD_INVALID":
        return
    entry.samples_ns.extend(int(value) for value in record.get("samples_ns") or [])
    entry.collected += int(record.get("collected", 0))


def absorb_cold(entry: EntryResult, outcome: ColdOutcome, *, process_index: int, env: Mapping[str, str]) -> None:
    """Fold one cold start's outcome into its entry; the sample is the parent's span."""

    if outcome.timed_out:
        entry.processes += 1
        entry.timeouts += 1
        entry.fail("BENCH_TIMEOUT", process_index=process_index, phase="measure")
        return
    if outcome.bound_exceeded:
        entry.processes += 1
        entry.fail("BENCH_REPLICA_BOUND_EXCEEDED", process_index=process_index)
        return
    records = _records(outcome.stdout)
    body = [r for r in records if r.get("event") == "record"]
    first_ok = bool(records) and records[0] == {"event": "first_invocation_complete"}
    if outcome.returncode != 0 or not first_ok or len(body) != 1 or outcome.elapsed_ns is None:
        entry.processes += 1
        entry.fail(f"BENCH_CHILD_FAILED:{outcome.returncode}", process_index=process_index)
        return
    if entry.trace is not None and (type(outcome.elapsed_ns) is not int or outcome.elapsed_ns < 0):
        entry.fail("BENCH_CHILD_RECORD_INVALID", process_index=process_index)
        return
    absorb_record(entry, body[0], process_index=process_index, env=env)
    if entry.failure is None and int(body[0].get("collected", 0)) == 1:
        entry.collected += 1
        entry.samples_ns.append(outcome.elapsed_ns)


def run_entry(
    unit: str, shape: RunShape, *, root: Path, env: Mapping[str, str], manifest_sha256: str, release_id: str,
    trace: bool = False,
) -> EntryResult:
    cls = surfaces.unit_class(unit)
    entry = EntryResult(unit=unit, kind=cls.kind, check_name=cls.check_name, shape=shape, extra_checks=cls.extra_checks)
    if trace:
        entry.trace = []
    for index in range(shape.processes):
        taken = len(entry.samples_ns)
        if entry.trace is not None:
            entry.trace.append({"index": index, "discarded": None})
        argv = child_argv(unit, shape, index, manifest_sha256=manifest_sha256, release_id=release_id)
        if shape.temperature == "warm":
            returncode, stdout, over_bound = run_warm_replica(argv, cwd=root, env=env, bound_ms=replica_bound_ms(shape))
            absorb_warm(entry, returncode, stdout, over_bound, process_index=index, env=env)
        else:
            outcome = supervise_cold(argv, cwd=root, env=env, timeout_ms=shape.timeout_ms)
            absorb_cold(entry, outcome, process_index=index, env=env)
        if entry.trace is not None:
            times = entry.samples_ns[taken:]
            entry.trace[-1].update(samples_ns=times, collected=len(times),
                                   outcome=entry.failure["code"] if entry.failure else "PASS")
        if entry.failure is not None:
            break
    else:
        entry.completed = entry.failure is None
    return entry


def parity_argv(profile: str, *, manifest_sha256: str, release_id: str) -> list[str]:
    return [
        sys.executable, "-m", "tools.bench.parity",
        "--manifest-sha256", manifest_sha256,
        "--release-id", release_id,
        "--profile", profile,
    ]


def parity_bound_ms(profile: str, pairs: int) -> int:
    """(1 + CLI captures) × cold timeout + timed requests × warm timeout (Governance's numbers only)."""

    cold = governance_table.run_shape(profile, "cold").timeout_ms
    warm = governance_table.run_shape(profile, "warm").timeout_ms
    return (1 + pairs) * cold + parity.requests_count(pairs) * warm


def run_parity(
    *, root: Path, env: Mapping[str, str], profile: str, manifest_sha256: str, release_id: str, pairs: int
) -> dict[str, Any]:
    """Start the parity process once, within its derived bound; return its record or a failure record."""

    argv = parity_argv(profile, manifest_sha256=manifest_sha256, release_id=release_id)
    returncode, stdout, over_bound = run_warm_replica(argv, cwd=root, env=env, bound_ms=parity_bound_ms(profile, pairs))
    if over_bound:
        return {"failure": {"code": "BENCH_PARITY_BOUND_EXCEEDED"}}
    records = [r for r in _records(stdout) if r.get("event") == "parity"]
    if returncode != 0 or len(records) != 1:
        return {"failure": {"code": f"BENCH_PARITY_FAILED:{returncode}"}}
    record = records[0]
    import platform

    identity_ok = (
        record.get("python") == {"implementation": platform.python_implementation(), "version": platform.python_version()}
        and record.get("locale") == {key: env[key] for key in ("LC_ALL", "LANG", "TZ")}
        and record.get("rails") == {key: env[key] for key in ("SAFE_MODE", "ALLOW_NETWORK", "APP_ENV")}
    )
    if not identity_ok and not record.get("failure"):
        record["failure"] = {"code": "BENCH_PARITY_IDENTITY_MISMATCH"}
    return record


def parity_block(record: Mapping[str, Any]) -> dict[str, Any]:
    """The report's run-level ``parity`` block (A3 and A4 on the run's bytes; the CLI guard)."""

    failure = record.get("failure") or None
    reported = record.get("checks") or {}
    checks = {name: ("FAIL" if failure else reported.get(name, "FAIL")) for name in parity.RUN_CHECKS}
    bootstrap = record.get("bootstrap") or {}
    reported_attempts = "guard_attempts" in record
    process_attempts = int(record.get("guard_attempts", 0))
    bootstrap_records = int(bootstrap.get("records", 0))
    bootstrap_attempts = int(bootstrap.get("attempts", 0))
    attempts: Any = process_attempts + bootstrap_attempts if reported_attempts else "not_reported"
    return {
        "checks": checks,
        "cli_environment_keys": list(record.get("cli_environment_keys") or []),
        "digests": dict(record.get("digests") or {}),
        "failure": failure,
        "guard": {
            "bootstrap_attempts": bootstrap_attempts,
            "bootstrap_records": bootstrap_records,
            "parity_process_attempts": process_attempts if reported_attempts else "not_reported",
        },
        "network_guard": {"attempts": attempts, "processes": 1 + bootstrap_records},
        "reasons": dict(record.get("reasons") or {}),
        "result": "PASS" if failure is None and attempts == 0 and all(v == "PASS" for v in checks.values()) else "FAIL",
    }


def transport_block(record: Mapping[str, Any]) -> dict[str, Any]:
    """The report's run-level ``transport`` block (A7 spot checks in the dev harness; the snapshots)."""

    failure = record.get("failure") or None
    reported = record.get("transport_checks") or {}
    checks = {name: ("FAIL" if failure else reported.get(name, "FAIL")) for name in parity.TRANSPORT_CHECKS}
    written = record.get("snapshots") or {}
    return {
        "checks": checks,
        "result": "PASS" if failure is None and all(v == "PASS" for v in checks.values()) else "FAIL",
        "snapshots": {
            f"{name}.headers.txt": ("written" if name in written and failure is None else "not_written")
            for name in parity.SNAPSHOTS
        },
    }


def run_counters(record: Mapping[str, Any], profile: str) -> list[dict[str, Any]]:
    """The run-level ``cli.*`` and ``transport.*`` counters; zero successes when the parity process failed."""

    from engine.ops import metrics_vocabulary as vocabulary

    if not record.get("failure") and record.get("counters"):
        return [dict(row) for row in record["counters"]]
    rows = []
    for name in (vocabulary.CLI_STDOUT_OK, vocabulary.CLI_STDERR_TYPED):
        rows.append({"labels": {"profile": profile, "rails_state": "closed"}, "name": name, "value": 0})
    for name, route in (
        (vocabulary.TRANSPORT_ETAG_OK, "/reader"),
        (vocabulary.TRANSPORT_HEAD_PARITY_OK, "/reader"),
        (vocabulary.TRANSPORT_COND_304, "/reader"),
        (vocabulary.TRANSPORT_NO_STORE_OK, "/api/reader"),
    ):
        rows.append({"labels": {"profile": profile, "rails_state": "closed", "route": route}, "name": name, "value": 0})
    return rows


def apply_entry_checks(entry: EntryResult, record: Mapping[str, Any]) -> None:
    """Bind the bytes produced under load to the parity bytes (plan §6.7), or record the router's check."""

    digests = record.get("digests") or {}
    failed_parity = bool(record.get("failure"))
    if "parity_bytes_identity" in entry.extra_checks:
        expected_digests = {key: {value.get("reader_v1_sha256", "")} for key, value in digests.items()}
        ok = not failed_parity and bool(expected_digests) and entry.observations == expected_digests and all(
            "" not in values for values in expected_digests.values()
        )
        entry.parity_checks["parity_bytes_identity"] = "PASS" if ok else "FAIL"
        if not ok:
            entry.fail("BENCH_PARITY_FAIL:parity_bytes_identity")
    if "presenter_canonical_bytes" in entry.extra_checks:
        canonical = record.get("presenter_canonical") or {}
        expected_digests = {key: {value.get("presenter_sha256", "")} for key, value in digests.items()}
        ok = (
            not failed_parity
            and bool(expected_digests)
            and entry.observations == expected_digests
            and all(canonical.get(key) is True for key in expected_digests)
        )
        entry.parity_checks["presenter_canonical_bytes"] = "PASS" if ok else "FAIL"
        if not ok:
            entry.fail("BENCH_PARITY_FAIL:presenter_canonical_bytes")
    if "router_keys_only" in entry.extra_checks:
        entry.parity_checks["router_keys_only"] = "PASS" if entry.correctness == "PASS" else "FAIL"


def _hard_conditions(
    entry: EntryResult, parity_checks: Mapping[str, str], transport_ok: bool, no_io: bool
) -> list[dict[str, Any]]:
    def result(ok: bool) -> str:
        return "PASS" if ok else "FAIL"

    run = {name: parity_checks.get(name) == "PASS" for name in parity.RUN_CHECKS}
    mine = {name: entry.parity_checks.get(name) == "PASS" for name in entry.extra_checks}
    if entry.unit == "compat_engine_core":
        return [
            {"name": "ten_categories_every_result", "result": result(entry.correctness == "PASS")},
            dict(GOVERNED_MATH_GOLDENS),
        ]
    if entry.unit == "presenter_emission":
        return [
            {"name": "canonical_bytes", "result": result(mine.get("presenter_canonical_bytes", False) and run["canonical_serialization"])},
            {"name": "reader_cli_parity", "result": result(run["reader_cli_byte_identity"])},
        ]
    if entry.unit == "reader_dev_harness":
        a3 = (
            run["ab_ba_byte_identity"] and run["two_run_byte_identity"] and run["idempotence_preimage"]
            and run["canonical_serialization"] and mine.get("parity_bytes_identity", False)
        )
        return [
            {"name": "a3", "result": result(a3)},
            {"name": "a4", "result": result(run["reader_cli_byte_identity"])},
            {"name": "a7", "result": result(transport_ok)},
            {"name": "closed_rails_no_io", "result": result(no_io and entry.guard_attempts == 0 and run["cli_no_network"])},
        ]
    if entry.unit == "narrative_selection_router":
        return [{"name": "keys_only", "result": result(mine.get("router_keys_only", False))}]
    return []


def budget_block(
    entry: EntryResult, statistics: Mapping[str, Any] | None, *, parity_checks: Mapping[str, str], transport_ok: bool, no_io: bool
) -> dict[str, Any] | None:
    """HDE Governance §6.2's release budget for a ``default`` warm governed entry; ``None`` otherwise."""

    budget = governance_table.release_budget(entry.unit)
    if budget is None or (entry.shape.profile, entry.shape.temperature) != governance_table.BUDGET_PROFILE:
        return None
    block: dict[str, Any] = {"governance_surface": budget.governance_surface}
    if statistics is None:
        block.update({"reason": "no_statistics", "result": "FAIL"})
        return block
    limits_ok = True
    for name, limit_ms in (("p95", budget.p95_ms), ("p99", budget.p99_ms)):
        value = statistics["percentiles"][name]["ns"]
        ok = value <= stats.ms_to_ns(limit_ms)
        limits_ok = limits_ok and ok
        block[name] = {"limit_ms": limit_ms, "result": "PASS" if ok else "FAIL", "value_ms": stats.ms_display(value), "value_ns": value}
    conditions = _hard_conditions(entry, parity_checks, transport_ok, no_io)
    block["hard_conditions"] = conditions
    evaluated_ok = all(c["result"] == "PASS" for c in conditions if c["result"] != "REFERENCED")
    block["result"] = "PASS" if limits_ok and evaluated_ok else "FAIL"
    return block


def entry_report(
    entry: EntryResult,
    *,
    parity_checks: Mapping[str, str] | None = None,
    transport_ok: bool = False,
    no_io: bool = False,
) -> dict[str, Any]:
    """The entry's report object: WU-PR-03's fields, its statistics when it passed, its budget when one applies."""

    out = entry.to_report()
    statistics = None
    if entry.result == "PASS":
        statistics = stats.statistics_block(entry.unit, entry.shape.profile, entry.samples_ns)
        out["statistics"] = statistics
    budget = budget_block(
        entry, statistics, parity_checks=parity_checks or {}, transport_ok=transport_ok, no_io=no_io
    )
    if budget is not None:
        out["budget"] = budget
    return out


def _require_root(root: Path) -> None:
    if Path.cwd().resolve() != root.resolve():
        raise BenchRefusal("BENCH_WORKING_DIRECTORY_INVALID")


def _require_pins() -> None:
    from engine.runtime.determinism_env import DeterminismEnvError, ensure_determinism_env

    try:
        ensure_determinism_env()
    except DeterminismEnvError:
        raise BenchRefusal("BENCH_ENV_PINS_MISMATCH") from None


def run(
    *, profile: str, temperatures: Sequence[str], units: Sequence[str], out: Path, root: Path = ROOT,
    command: Sequence[str] = (), code_image: str | None = None, code_commit: str | None = None,
    release: dict | None = None,
) -> int:
    """Run the selected rows; write the report; 0 PASS, 1 FAIL, 5 refusal.

    ``code_image`` and ``code_commit`` (HDE-EPIC044 WU-PR-05) identify the image
    whose tree is ``root`` when the release bench workflow runs the harness inside
    it; the image holds no ``.git``, so its source identity comes from them.

    Release series keep their raw times beside the completed report.
    """

    guard.install()
    try:
        _require_root(root)
        _require_pins()
        code_under_test = report.code_under_test(code_image, code_commit)
        report.check_output_path(out, root)
        manifest = corpus.load_manifest(root)
        expectation = expected.load(root)
        from engine.config.registry_loader import load_active_mechanics_bundle

        release_id = load_active_mechanics_bundle().release_id
        expected.bind(expectation, manifest, release_id)
        report.check_run_outputs(out, root, release_id)
        env = child_environment()
        comparability = report.collect_comparability(
            root, release_id=release_id, manifest_sha256=manifest.sha256, child_environment=env,
            code_under_test=code_under_test,
        )
    except BenchRefusal as refusal:
        print(refusal.code, file=sys.stderr)
        return EXIT_REFUSAL
    record = run_parity(
        root=root, env=env, profile=profile, manifest_sha256=manifest.sha256, release_id=release_id,
        pairs=len(corpus.pairs(manifest)),
    )
    parity_report = parity_block(record)
    transport_report = transport_block(record)
    results = []
    for unit in units:
        for temperature in temperatures:
            entry = run_entry(unit, governance_table.run_shape(profile, temperature), root=root, env=env,
                              manifest_sha256=manifest.sha256, release_id=release_id, trace=release is not None)
            apply_entry_checks(entry, record)
            results.append(entry)
    parent_attempts = guard.attempts()
    no_io = parent_attempts == 0 and parity_report["network_guard"]["attempts"] == 0
    entries = [
        entry_report(result, parity_checks=parity_report["checks"], transport_ok=transport_report["result"] == "PASS", no_io=no_io)
        for result in results
    ]
    rep = report.build_report(
        comparability, entries,
        parent_guard_attempts=parent_attempts, command=list(command),
        parity=parity_report, transport=transport_report, counters=run_counters(record, profile),
        code_under_test=code_under_test,
    )
    snapshots = {} if record.get("failure") else dict(record.get("snapshots") or {})
    return write_outputs(rep, out, root, snapshots, release, results)


def write_outputs(rep, out, root, snapshots, release, results):
    """Preserve measured failures independently of both release file writes."""
    if release is not None:
        from tools.bench import release_record

        for code in release_record.failure_codes(rep):
            print(code, file=sys.stderr, flush=True)
    written = None
    try:
        try:
            written = report.write_run_outputs(rep, out, root=root, snapshots=snapshots)
        finally:
            if release is not None:
                release_record.write_times(out.parent, release, rep["provenance"]["code_under_test"],
                                           rep["comparability"]["release_id"], written, results)
    except BenchRefusal as refusal:
        print(refusal.code, file=sys.stderr)
        return EXIT_REFUSAL
    except OSError:
        if release is None:
            raise
        print("BENCH_OUTPUT_WRITE_FAILED", file=sys.stderr)
        return EXIT_REFUSAL
    return EXIT_PASS if rep["overall_result"] == "PASS" else EXIT_FAIL


def expected_command(*, write: bool, root: Path = ROOT) -> int:
    """``expected --write`` or ``--check``: 0 written or equal, 1 stale, 5 refusal."""

    guard.install()
    try:
        _require_root(root)
        _require_pins()
        if write:
            expected.write(root)
            return EXIT_PASS
        if expected.check(root):
            return EXIT_PASS
    except BenchRefusal as refusal:
        print(refusal.code, file=sys.stderr)
        return EXIT_REFUSAL
    print("BENCH_EXPECTATION_STALE", file=sys.stderr)
    return EXIT_FAIL
