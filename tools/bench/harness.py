"""Parent of a bench run: run shapes to processes, supervision and assembly.

HDE-EPIC044 WU-PR-03 (HDE Governance §6.1.1 to §6.1.3; instruction S-1, S-2,
S-5).  One child process per warm replica and per cold start, run one after
another; warm before cold for each unit.  Timeouts are enforced by deadline:
a warm replica's own watchdog, a cold start's parent deadline, and a bound on
every warm replica derived only from Governance's numbers.  A timed-out or
over-bound child's process group is killed and reaped.  An entry stops at its
first failed sample; nothing is retried or replaced.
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

from tools.bench import corpus, expected, governance_table, guard, report, surfaces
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
)


@dataclass
class EntryResult:
    """One unit at one profile and temperature.  ``samples_ns`` stays in memory."""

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
                "checks": ["fixture_identities", "fixture_manifest_digest", "expectation_binding", self.check_name],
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
    absorb_record(entry, body[0], process_index=process_index, env=env)
    if int(body[0].get("collected", 0)) == 1 and entry.failure is None:
        entry.collected += 1
        entry.samples_ns.append(outcome.elapsed_ns)


def run_entry(
    unit: str, shape: RunShape, *, root: Path, env: Mapping[str, str], manifest_sha256: str, release_id: str
) -> EntryResult:
    cls = surfaces.unit_class(unit)
    entry = EntryResult(unit=unit, kind=cls.kind, check_name=cls.check_name, shape=shape)
    for index in range(shape.processes):
        argv = child_argv(unit, shape, index, manifest_sha256=manifest_sha256, release_id=release_id)
        if shape.temperature == "warm":
            returncode, stdout, over_bound = run_warm_replica(argv, cwd=root, env=env, bound_ms=replica_bound_ms(shape))
            absorb_warm(entry, returncode, stdout, over_bound, process_index=index, env=env)
        else:
            outcome = supervise_cold(argv, cwd=root, env=env, timeout_ms=shape.timeout_ms)
            absorb_cold(entry, outcome, process_index=index, env=env)
        if entry.failure is not None:
            break
    else:
        entry.completed = entry.failure is None
    return entry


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
    command: Sequence[str] = (),
) -> int:
    """Run the selected rows; write the report; 0 PASS, 1 FAIL, 5 refusal."""

    guard.install()
    try:
        _require_root(root)
        _require_pins()
        report.check_output_path(out, root)
        manifest = corpus.load_manifest(root)
        expectation = expected.load(root)
        from engine.config.registry_loader import load_active_mechanics_bundle

        release_id = load_active_mechanics_bundle().release_id
        expected.bind(expectation, manifest, release_id)
        env = child_environment()
        comparability = report.collect_comparability(
            root, release_id=release_id, manifest_sha256=manifest.sha256, child_environment=env
        )
    except BenchRefusal as refusal:
        print(refusal.code, file=sys.stderr)
        return EXIT_REFUSAL
    results = [
        run_entry(unit, governance_table.run_shape(profile, temperature), root=root, env=env,
                  manifest_sha256=manifest.sha256, release_id=release_id)
        for unit in units
        for temperature in temperatures
    ]
    rep = report.build_report(
        comparability, [result.to_report() for result in results],
        parent_guard_attempts=guard.attempts(), command=list(command),
    )
    try:
        report.write_report(rep, out, root=root)
    except BenchRefusal as refusal:
        print(refusal.code, file=sys.stderr)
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
