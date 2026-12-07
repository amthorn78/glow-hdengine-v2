"""Child process of a bench run: one warm replica or one cold start.

HDE-EPIC044 WU-PR-03 (HDE Governance §6.1.1 to §6.1.3).  The parent
(``tools/bench/harness.py``) starts one child per warm replica and per cold
start with ``python -m tools.bench.child`` from the repository root and a
seven-key environment.  This module is internal; it is not a user interface.

``main()`` installs the no-network guard as its first act, before any code
under test is imported (this module and the bench modules it imports load only
the standard library at import, so importing it installs nothing).  A warm replica
verifies the pins, the fixture identities, the manifest digest and the
expectation binding before its first invocation, runs its warm-up and then its
measurement with ``concurrency`` client threads, checks every output after its
timer stops, and writes one record line.  A cold start prepares its inputs,
makes its first invocation, writes the first-result line the moment the
invocation returns (the parent's timer stops there), then runs the same checks
and writes one record line.

The record also carries the unit's observations (HDE-EPIC044 WU-PR-04): the
SHA-256 of every Reader or Presenter output that passed its check, per ordered
pair, taken outside the timer.

Exit 0: a record was written (its result may be a failure).  Exit 3: a warm
invocation exceeded its timeout; the record was written and the process left
at once, so no stuck thread survives.
"""

import argparse
import json
import os
import platform
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Sequence

from tools.bench import corpus, expected, guard, surfaces
from tools.bench.corpus import BenchRefusal

EXIT_TIMEOUT = 3
FIRST_RESULT = {"event": "first_invocation_complete"}


def _line(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")


def emit(value: object) -> None:
    sys.stdout.buffer.write(_line(value))
    sys.stdout.buffer.flush()


def describe_item(item: Any, index: int, units: Sequence[Any]) -> dict[str, object]:
    detail: dict[str, object] = {"item_index": index % len(units)}
    if isinstance(item, expected.PairExpectation):
        detail["pair"] = [item.a, item.b]
    return detail


def new_counts() -> dict[str, Any]:
    return {
        "warmup_done": 0, "collected": 0, "failed": 0, "timeouts": 0, "failure": None, "samples_ns": [],
        "observations": {},
    }


def _default_on_timeout(counts: dict[str, Any]) -> None:  # pragma: no cover - exercised in a subprocess
    emit(_record_body(counts))
    os._exit(EXIT_TIMEOUT)


_RECORD_CONTEXT: dict[str, object] = {}


def _record_body(counts: dict[str, Any]) -> dict[str, object]:
    body = dict(_RECORD_CONTEXT)
    body.update(
        {
            "collected": counts["collected"],
            "failed": counts["failed"],
            "failure": counts["failure"],
            "guard_attempts": guard.attempts(),
            "observations": dict(counts.get("observations") or {}),
            "samples_ns": list(counts["samples_ns"]),
            "timeouts": counts["timeouts"],
            "warmup_done": counts["warmup_done"],
        }
    )
    return body


def run_replica(
    unit: surfaces.Unit,
    *,
    warmup: int,
    measured: int,
    concurrency: int,
    timeout_ns: int,
    on_timeout: Callable[[dict[str, Any]], None] = _default_on_timeout,
) -> dict[str, Any]:
    """Run one warm replica's warm-up then measurement; return its counts.

    Workers take invocation indices in order from one counter, so dispatch is
    round-robin over ``unit.items``.  The main thread waits on a condition until
    the earliest in-flight deadline; an invocation still running after its
    timeout calls ``on_timeout`` (by default: write the record, ``os._exit(3)``).
    The first failed sample stops the replica: nothing is retried or replaced.
    """

    counts = new_counts()
    samples: dict[int, int] = {}
    cond = threading.Condition()
    items = unit.items

    def phase(start: int, count: int, measuring: bool) -> bool:
        cursor = [start]
        end = start + count
        inflight: dict[int, list[int]] = {}
        active = [concurrency]

        def fail(code: str, index: int, item: Any, field: str = "") -> None:
            if counts["failure"] is None:
                counts["failure"] = {
                    "code": code,
                    "field": field,
                    "index": index,
                    "phase": "measure" if measuring else "warmup",
                    **describe_item(item, index, items),
                }

        def worker(slot: int) -> None:
            try:
                while True:
                    with cond:
                        if counts["failure"] is not None or cursor[0] >= end:
                            return
                        index = cursor[0]
                        cursor[0] += 1
                        mark = [index, time.perf_counter_ns()]
                        inflight[slot] = mark
                        cond.notify_all()
                    item = corpus.schedule(index, items)
                    error: BaseException | None = None
                    output: Any = None
                    started = time.perf_counter_ns()
                    mark[1] = started
                    try:
                        output = unit.invoke(item, slot)
                    except Exception as exc:  # a failed sample, never retried
                        error = exc
                    finished = time.perf_counter_ns()
                    with cond:
                        inflight.pop(slot, None)
                        cond.notify_all()
                    elapsed = finished - started
                    with cond:
                        if counts["failure"] is not None:
                            return
                        if elapsed > timeout_ns:
                            counts["timeouts"] += 1
                            fail("BENCH_TIMEOUT", index, item)
                            return
                        if error is not None:
                            counts["failed"] += 1
                            fail(f"BENCH_INVOCATION_ERROR:{type(error).__name__}", index, item)
                            return
                    try:
                        unit.check(item, output)
                    except surfaces.CheckFailure as failure:
                        with cond:
                            counts["failed"] += 1
                            fail(failure.code, index, item, failure.field)
                        return
                    except Exception as exc:  # an output the check cannot read fails it
                        with cond:
                            counts["failed"] += 1
                            fail(f"BENCH_OUTCOME_FAIL:{unit.name}", index, item, type(exc).__name__)
                        return
                    with cond:
                        if measuring:
                            samples[index] = elapsed
                            counts["collected"] += 1
                        else:
                            counts["warmup_done"] += 1
            finally:
                with cond:
                    active[0] -= 1
                    cond.notify_all()

        threads = [threading.Thread(target=worker, args=(slot,), daemon=True) for slot in range(concurrency)]
        for thread in threads:
            thread.start()
        with cond:
            while active[0] > 0:
                now = time.perf_counter_ns()
                earliest: int | None = None
                for index, started in list(inflight.values()):
                    if now - started > timeout_ns:
                        counts["timeouts"] += 1
                        if counts["failure"] is None:
                            counts["failure"] = {
                                "code": "BENCH_TIMEOUT",
                                "field": "",
                                "index": index,
                                "phase": "measure" if measuring else "warmup",
                                **describe_item(corpus.schedule(index, items), index, items),
                            }
                        counts["samples_ns"] = [samples[key] for key in sorted(samples)]
                        on_timeout(counts)
                        return False
                    deadline = started + timeout_ns
                    earliest = deadline if earliest is None or deadline < earliest else earliest
                cond.wait(None if earliest is None else max(0.0, (earliest - now) / 1e9))
        for thread in threads:
            thread.join()
        return counts["failure"] is None

    if phase(0, warmup, False):
        phase(warmup, measured, True)
    counts["samples_ns"] = [samples[key] for key in sorted(samples)]
    return counts


def verify_identity(root: Path, manifest_sha256: str, release_id: str) -> expected.Expectation:
    """Pins, fixture identities, manifest digest and expectation binding."""

    from engine.runtime.determinism_env import DeterminismEnvError, ensure_determinism_env

    try:
        ensure_determinism_env()
    except DeterminismEnvError:
        raise BenchRefusal("BENCH_ENV_PINS_MISMATCH") from None
    manifest = corpus.load_manifest(root, check_canonical=False)
    if manifest.sha256 != manifest_sha256:
        raise BenchRefusal("BENCH_MANIFEST_DIGEST_MISMATCH")
    expectation = expected.load(root)
    expected.bind(expectation, manifest, release_id)
    return expectation


def _context(args: argparse.Namespace) -> dict[str, object]:
    return {
        "event": "record",
        "locale": {key: os.environ.get(key, "") for key in ("LC_ALL", "LANG", "TZ")},
        "process_index": args.process_index,
        "python": {"implementation": platform.python_implementation(), "version": platform.python_version()},
        "rails": {key: os.environ.get(key, "") for key in ("SAFE_MODE", "ALLOW_NETWORK", "APP_ENV")},
        "temperature": args.temperature,
        "unit": args.unit,
    }


def _identity_failure(counts: dict[str, Any], code: str) -> None:
    counts["failed"] += 1
    counts["failure"] = {"code": code, "field": "", "index": -1, "phase": "identity"}


def warm(args: argparse.Namespace, root: Path) -> int:
    counts = new_counts()
    unit = surfaces.make_unit(args.unit)
    try:
        expectation = verify_identity(root, args.manifest_sha256, args.release_id)
        unit.prepare(root, expectation, args.concurrency)
    except BenchRefusal as refusal:
        _identity_failure(counts, refusal.code)
        emit(_record_body(counts))
        return 0
    except Exception as exc:
        _identity_failure(counts, f"BENCH_PREPARE_ERROR:{type(exc).__name__}")
        emit(_record_body(counts))
        return 0
    counts = run_replica(
        unit,
        warmup=args.warmup,
        measured=args.measured,
        concurrency=args.concurrency,
        timeout_ns=args.timeout_ms * 1_000_000,
    )
    counts["observations"] = unit.observations()
    emit(_record_body(counts))
    return 0


def cold(args: argparse.Namespace, root: Path) -> int:
    counts = new_counts()
    unit = surfaces.make_unit(args.unit)
    error: BaseException | None = None
    output: Any = None
    item: Any = None
    try:
        expectation = expected.load(root)
        unit.prepare(root, expectation, 1)
        item = corpus.schedule(args.process_index, unit.items)
        output = unit.invoke(item, 0)
    except Exception as exc:
        error = exc
    emit(FIRST_RESULT)
    try:
        verify_identity(root, args.manifest_sha256, args.release_id)
    except BenchRefusal as refusal:
        _identity_failure(counts, refusal.code)
        emit(_record_body(counts))
        return 0
    if error is not None:
        counts["failed"] += 1
        code = error.code if isinstance(error, BenchRefusal) else f"BENCH_INVOCATION_ERROR:{type(error).__name__}"
        counts["failure"] = {"code": code, "field": "", "index": args.process_index, "phase": "measure"}
    else:
        try:
            unit.check(item, output)
            counts["collected"] = 1
        except surfaces.CheckFailure as failure:
            counts["failed"] += 1
            counts["failure"] = {
                "code": failure.code,
                "field": failure.field,
                "index": args.process_index,
                "phase": "measure",
                **describe_item(item, args.process_index, unit.items),
            }
        except Exception as exc:  # an output the check cannot read fails it
            counts["failed"] += 1
            counts["failure"] = {
                "code": f"BENCH_OUTCOME_FAIL:{unit.name}",
                "field": type(exc).__name__,
                "index": args.process_index,
                "phase": "measure",
            }
    counts["observations"] = unit.observations()
    emit(_record_body(counts))
    return 0


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m tools.bench.child")
    parser.add_argument("--unit", required=True, choices=surfaces.UNIT_NAMES)
    parser.add_argument("--temperature", required=True, choices=("warm", "cold"))
    parser.add_argument("--process-index", required=True, type=int)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--release-id", required=True)
    parser.add_argument("--timeout-ms", required=True, type=int)
    parser.add_argument("--warmup", type=int, default=0)
    parser.add_argument("--measured", type=int, default=1)
    parser.add_argument("--concurrency", type=int, default=1)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    guard.install()
    args = parse_args(argv)
    _RECORD_CONTEXT.clear()
    _RECORD_CONTEXT.update(_context(args))
    root = Path.cwd()
    if args.temperature == "warm":
        return warm(args, root)
    return cold(args, root)


if __name__ == "__main__":
    sys.exit(main())
