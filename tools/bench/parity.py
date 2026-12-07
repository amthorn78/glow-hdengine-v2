"""Parity and transport process of a bench run (HDE-EPIC044 WU-PR-04).

HDE Governance §6.1.1 ("Correctness before timing"), §6.1.4 ("Parity and
identity", "A7 spot checks", "Rails posture"), §2.1 (A3), §2.2 (A4), §2.3 (A7)
and Appendix C.3.  The parent (``tools/bench/harness.py``) starts this process
once per ``run``, before the first entry, with the seven-key environment and
the repository root as its working directory.  It is internal; it is not a user
interface.

``main()`` installs the no-network guard as its first act.  At module import
this file loads only the standard library and the standard-library-only bench
modules ``child``, ``corpus``, ``expected`` and ``guard``; the code under test and
the two proof builders are imported inside ``run()``.

It reuses the existing proof builders unchanged and calls only their pure
functions: ``generate_determinism_gate_proofs`` (``cli_bytes``, ``canonical_ok``,
``sha``) and ``generate_a7_transport_proofs`` (``capture``,
``validate_composite``).  Their ``main()`` and their writers are never called,
so a run changes no tracked file.  The CLI process ``cli_bytes()`` starts is
guarded by ``tools/bench/process_guard/sitecustomize.py`` on its ``PYTHONPATH``.

It writes one canonical JSON record line on its standard output: the identity
echo, the guard count, the named checks, the per-pair digests, the five header
snapshots, the run-level counters and the first failure, if any.  It writes no
file in the checkout.  Exit 0 whenever a record was written.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from tools.bench import child, corpus, expected, guard
from tools.bench.corpus import BenchRefusal

BOOTSTRAP_DIR = Path(__file__).resolve().parent / "process_guard"
RECORD_KEY = "HDE_BENCH_GUARD_RECORD"
RUN_CHECKS: tuple[str, ...] = (
    "ab_ba_byte_identity",
    "two_run_byte_identity",
    "reader_cli_byte_identity",
    "canonical_serialization",
    "idempotence_preimage",
    "cli_no_network",
)
TRANSPORT_CHECKS: tuple[str, ...] = ("a7_capture", "error_no_store", "snapshot_headers_admitted")
#: The A7 validator headers (HDE Governance §2.3).  A snapshot holds no other header.
ADMITTED_HEADERS = frozenset({"cache-control", "content-encoding", "content-length", "content-type", "etag", "vary"})
#: The five members of ``transport_headers_<RELEASE_ID>/`` (Audit EC-17).
SNAPSHOTS: tuple[str, ...] = (
    "reader_get_200",
    "reader_head_200",
    "reader_cond_304",
    "writer_no_store",
    "error_no_store",
)
#: ``capture()`` of the A7 builder makes eleven requests.
A7_CAPTURE_REQUESTS = 11
PREIMAGE_KEYS = frozenset({"categories", "eligible", "meta", "reader_version", "release_id"})
_HEX64 = re.compile(r"[0-9a-f]{64}")
_CLI_FAILURE = re.compile(r"cli failed rc=(-?\d+) stderr=(b(?:'.*'|\".*\"))", re.DOTALL)
JSON_CT = "application/json; charset=utf-8"


def pair_key(a: str, b: str) -> str:
    return f"{a}|{b}"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def requests_count(pairs: int) -> int:
    """The process's timed operations: ``capture()``'s, two Reader GETs per pair, the error request."""

    return A7_CAPTURE_REQUESTS + 2 * pairs + 1


# --- predicates (pure; their inputs are the bytes this process produced) -----


def check_ab_ba(by_pair: Mapping[tuple[str, str], bytes]) -> bool:
    """AB↔BA: the bytes for (a, b) equal the bytes for (b, a), for every pair present in both orders."""

    seen = False
    for (a, b), data in by_pair.items():
        other = by_pair.get((b, a))
        if other is None:
            return False
        seen = True
        if data != other:
            return False
    return seen


def check_two_run(first: Mapping[Any, bytes], second: Mapping[Any, bytes]) -> bool:
    return bool(first) and set(first) == set(second) and all(first[key] == second[key] for key in first)


def check_reader_cli(reader: Mapping[Any, bytes], cli: Mapping[Any, bytes]) -> bool:
    return bool(reader) and set(reader) == set(cli) and all(reader[key] == cli[key] for key in reader)


def check_canonical(blobs: Sequence[bytes], canonical_ok: Callable[[bytes], bool]) -> bool:
    return bool(blobs) and all(canonical_ok(blob) for blob in blobs)


def preimage(body: bytes, emit: Callable[[Any], bytes]) -> tuple[bool, str, str]:
    """The builder's recipe (HDE Governance §2.1): pop ``idempotence_hash``; hash the canonical preimage."""

    try:
        envelope = json.loads(body)
    except ValueError:
        return False, "", ""
    if not isinstance(envelope, dict):
        return False, "", ""
    stored = envelope.pop("idempotence_hash", None)
    recomputed = _sha(emit(envelope))
    ok = (
        set(envelope) == PREIMAGE_KEYS
        and isinstance(stored, str)
        and _HEX64.fullmatch(stored) is not None
        and isinstance(envelope.get("release_id"), str)
        and _HEX64.fullmatch(envelope["release_id"]) is not None
        and stored == recomputed
    )
    return ok, stored if isinstance(stored, str) else "", recomputed


def read_guard_records(path: Path) -> list[dict[str, Any]]:
    try:
        text = path.read_text(encoding="ascii")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            return []
        if isinstance(value, dict):
            out.append(value)
    return out


def check_guard_records(records: Sequence[Mapping[str, Any]], captures: int) -> bool:
    """Fail closed: one record per started Python process, at least one per CLI capture, every count zero."""

    return captures > 0 and len(records) >= captures and all(record.get("attempts") == 0 for record in records)


def headers_of(response: Any) -> list[tuple[str, str]]:
    return [(name.lower(), value) for name, value in response.headers.items()]


def snapshot_lines(headers: Sequence[tuple[str, str]]) -> list[str] | None:
    """Header lines only, lower-case names, verbatim values; ``None`` when a name is not admitted."""

    if any(name not in ADMITTED_HEADERS for name, _ in headers):
        return None
    return [f"{name}: {value}" for name, value in headers]


def cli_stderr_typed(error: BaseException) -> bool:
    """A CLI capture the builder refused with a nonzero exit and one LF-terminated stderr line."""

    match = _CLI_FAILURE.fullmatch(str(error))
    if not match or int(match.group(1)) == 0:
        return False
    try:
        stderr = ast.literal_eval(match.group(2))
    except (ValueError, SyntaxError):
        return False
    return isinstance(stderr, bytes) and stderr.endswith(b"\n") and stderr.count(b"\n") == 1 and len(stderr) > 1


# --- the transport recording -------------------------------------------------


def _recording_client_class(seen: list[dict[str, Any]]) -> type:
    from flask.testing import FlaskClient

    class RecordingClient(FlaskClient):
        def open(self, *args: Any, **kwargs: Any) -> Any:  # noqa: A003 - FlaskClient's own name
            response = super().open(*args, **kwargs)
            request = response.request
            seen.append(
                {
                    "app_env": os.environ.get("APP_ENV", ""),
                    "data": response.get_data(),
                    "headers": headers_of(response),
                    "method": request.method,
                    "path": request.path,
                    "status": response.status_code,
                }
            )
            return response

    return RecordingClient


def _first(seen: Sequence[Mapping[str, Any]], predicate: Callable[[Mapping[str, Any]], bool]) -> Mapping[str, Any] | None:
    for item in seen:
        if predicate(item):
            return item
    return None


def transport_counters(
    seen: Sequence[Mapping[str, Any]], error: Mapping[str, Any] | None, profile: str
) -> list[dict[str, Any]]:
    """``transport.*`` counters of HDE Governance §6.1.2 from the recorded responses."""

    from engine.ops import metrics_vocabulary as vocabulary

    def h(item: Mapping[str, Any]) -> dict[str, str]:
        return dict(item["headers"])

    get = _first(seen, lambda r: r["method"] == "GET" and r["path"] == "/reader" and r["status"] == 200 and r["app_env"] == "dev")
    etag_ok = head_ok = cond_ok = 0
    if get is not None:
        validators = h(get)
        strong = '"' + _sha(get["data"]) + '"'
        for item in seen:
            headers = h(item)
            if item["method"] == "GET" and item["status"] == 200 and item["app_env"] == "dev" and headers.get("etag") == strong:
                etag_ok += 1
            if item["method"] == "HEAD" and item["status"] == 200 and item["data"] == b"" and all(
                headers.get(key) == validators.get(key) for key in ("etag", "content-length", "content-type", "cache-control", "vary")
            ):
                head_ok += 1
            if item["status"] == 304 and item["data"] == b"" and "content-type" not in headers and "content-length" not in headers and all(
                headers.get(key) == validators.get(key) for key in ("etag", "cache-control", "vary")
            ):
                cond_ok += 1
    no_store = 0
    for item in [*seen, *([error] if error is not None else [])]:
        headers = h(item)
        if (item["method"] == "POST" or item["status"] >= 400) and headers.get("cache-control") == "no-store" and "etag" not in headers:
            no_store += 1
    rows = []
    for name, value, route in (
        (vocabulary.TRANSPORT_ETAG_OK, etag_ok, "/reader"),
        (vocabulary.TRANSPORT_HEAD_PARITY_OK, head_ok, "/reader"),
        (vocabulary.TRANSPORT_COND_304, cond_ok, "/reader"),
        (vocabulary.TRANSPORT_NO_STORE_OK, no_store, "/api/reader"),
    ):
        labels = {"profile": profile, "rails_state": "closed", "route": route}
        vocabulary.check_labels(labels)
        rows.append({"labels": labels, "name": name, "value": value})
    return rows


def select_snapshots(seen: Sequence[Mapping[str, Any]], error: Mapping[str, Any] | None) -> dict[str, Mapping[str, Any] | None]:
    def dev(r: Mapping[str, Any]) -> bool:
        return r["app_env"] == "dev"

    return {
        "reader_get_200": _first(seen, lambda r: dev(r) and r["method"] == "GET" and r["path"] == "/reader" and r["status"] == 200),
        "reader_head_200": _first(seen, lambda r: dev(r) and r["method"] == "HEAD" and r["path"] == "/reader" and r["status"] == 200),
        "reader_cond_304": _first(seen, lambda r: dev(r) and r["status"] == 304),
        "writer_no_store": _first(seen, lambda r: dev(r) and r["method"] == "POST" and r["path"] == "/api/reader"),
        "error_no_store": error,
    }


def error_ok(error: Mapping[str, Any] | None) -> bool:
    """``GET /reader`` without ``v``: 400, ``no-store``, no ETag, JSON content type (HDE Governance §2.3 gate 4)."""

    if error is None:
        return False
    headers = dict(error["headers"])
    return (
        error["status"] == 400
        and headers.get("cache-control") == "no-store"
        and "etag" not in headers
        and headers.get("content-type") == JSON_CT
    )


# --- the run -----------------------------------------------------------------


def run(root: Path, expectation: expected.Expectation, profile: str) -> dict[str, Any]:
    manifest = corpus.load_manifest(root, check_canonical=False)
    pairs = corpus.pairs(manifest)

    from adapter.http_reader import create_app
    from engine.ops import metrics_vocabulary as vocabulary
    from engine.presenter.emitter import emit_public
    from tools.evidence import generate_a7_transport_proofs as a7
    from tools.evidence import generate_determinism_gate_proofs as det

    workdir = Path(tempfile.mkdtemp(prefix="hde-bench-parity-"))
    record_file = workdir / "guard_records.jsonl"
    os.environ["PYTHONPATH"] = str(BOOTSTRAP_DIR)
    os.environ[RECORD_KEY] = str(record_file)
    reasons: dict[str, str] = {}
    try:
        raw = {path: json.loads((root / path).read_text(encoding="utf-8")) for path in manifest.paths()}
        client = create_app().test_client()
        reader1: dict[tuple[str, str], bytes] = {}
        reader2: dict[tuple[str, str], bytes] = {}
        cli: dict[tuple[str, str], bytes] = {}
        stdout_ok = stderr_typed = 0
        for a, b in pairs:
            query = expected.reader_query(a, b)
            first = client.get("/reader", query_string=query)
            second = client.get("/reader", query_string=query)
            if first.status_code == 200 and second.status_code == 200:
                reader1[(a, b)] = first.get_data()
                reader2[(a, b)] = second.get_data()
            else:
                reasons.setdefault("reader_cli_byte_identity", "reader_status")
            try:
                cli[(a, b)] = det.cli_bytes(raw[a], raw[b])
                stdout_ok += 1
            except Exception as exc:  # the builder raises on any nonzero exit or stderr
                if cli_stderr_typed(exc):
                    stderr_typed += 1
                reasons.setdefault("reader_cli_byte_identity", "cli_capture")
        presenter = {(p.a, p.b): emit_public(p.compat_result) for p in expectation.pairs}
        records = read_guard_records(record_file)
        idempotence = {key: preimage(body, emit_public) for key, body in reader1.items()}
        checks = {
            "ab_ba_byte_identity": len(reader1) == len(pairs) and check_ab_ba(reader1) and check_ab_ba(cli),
            "two_run_byte_identity": len(reader1) == len(pairs) and check_two_run(reader1, reader2),
            "reader_cli_byte_identity": len(reader1) == len(pairs) and check_reader_cli(reader1, cli),
            "canonical_serialization": check_canonical(
                [*reader1.values(), *reader2.values(), *cli.values(), *presenter.values()], det.canonical_ok
            ),
            "idempotence_preimage": len(idempotence) == len(pairs) and all(ok for ok, _, _ in idempotence.values()),
            "cli_no_network": check_guard_records(records, len(pairs)),
        }
        cli_environment_keys = sorted(det.env())

        seen: list[dict[str, Any]] = []
        recording = _recording_client_class(seen)

        def factory() -> Any:
            app = create_app()
            app.test_client_class = recording
            return app

        try:
            _catalog, _body, composite = a7.capture(client_factory=factory)
            a7.validate_composite(composite)
            a7_ok = True
        except Exception as exc:  # the builder's gates raise AssertionError or ValueError
            a7_ok = False
            reasons["a7_capture"] = type(exc).__name__
        errors: list[dict[str, Any]] = []
        error_app = create_app()
        error_app.test_client_class = _recording_client_class(errors)
        bad_query = expected.reader_query(*pairs[0])
        bad_query.pop("v")
        error_app.test_client().get("/reader", query_string=bad_query)
        error = errors[0] if errors else None
        selected = select_snapshots(seen, error)
        snapshots: dict[str, list[str]] = {}
        admitted = True
        for name in SNAPSHOTS:
            item = selected[name]
            if item is None:
                admitted = False
                reasons.setdefault("snapshot_headers_admitted", f"missing:{name}")
                continue
            lines = snapshot_lines(item["headers"])
            if lines is None:
                admitted = False
                reasons.setdefault("snapshot_headers_admitted", f"not_admitted:{name}")
                continue
            snapshots[name] = lines
        transport_checks = {"a7_capture": a7_ok, "error_no_store": error_ok(error), "snapshot_headers_admitted": admitted}
        cli_labels = {"profile": profile, "rails_state": "closed"}
        vocabulary.check_labels(cli_labels)
        counters = [
            {"labels": dict(cli_labels), "name": vocabulary.CLI_STDOUT_OK, "value": stdout_ok},
            {"labels": dict(cli_labels), "name": vocabulary.CLI_STDERR_TYPED, "value": stderr_typed},
            *transport_counters(seen, error, profile),
        ]
        digests = {}
        for a, b in pairs:
            ok_tuple = idempotence.get((a, b), (False, "", ""))
            digests[pair_key(a, b)] = {
                "cli_reader_v1_sha256": _sha(cli[(a, b)]) if (a, b) in cli else "",
                "idempotence_hash_recomputed": ok_tuple[2],
                "idempotence_hash_stored": ok_tuple[1],
                "presenter_sha256": _sha(presenter[(a, b)]) if (a, b) in presenter else "",
                "reader_v1_second_run_sha256": _sha(reader2[(a, b)]) if (a, b) in reader2 else "",
                "reader_v1_sha256": _sha(reader1[(a, b)]) if (a, b) in reader1 else "",
            }
        presenter_canonical = {
            pair_key(*key): det.canonical_ok(blob) for key, blob in presenter.items()
        }
        return {
            "bootstrap": {"attempts": sum(int(r.get("attempts", 0)) for r in records), "records": len(records)},
            "checks": {name: "PASS" if checks[name] else "FAIL" for name in RUN_CHECKS},
            "cli_environment_keys": cli_environment_keys,
            "counters": counters,
            "digests": digests,
            "presenter_canonical": presenter_canonical,
            "reasons": {key: reasons[key] for key in sorted(reasons)},
            "snapshots": snapshots,
            "transport_checks": {name: "PASS" if transport_checks[name] else "FAIL" for name in TRANSPORT_CHECKS},
        }
    finally:
        os.environ.pop(RECORD_KEY, None)
        os.environ.pop("PYTHONPATH", None)
        shutil.rmtree(workdir, ignore_errors=True)


def _context() -> dict[str, Any]:
    return {
        "event": "parity",
        "locale": {key: os.environ.get(key, "") for key in ("LC_ALL", "LANG", "TZ")},
        "python": {"implementation": platform.python_implementation(), "version": platform.python_version()},
        "rails": {key: os.environ.get(key, "") for key in ("SAFE_MODE", "ALLOW_NETWORK", "APP_ENV")},
    }


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m tools.bench.parity")
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--release-id", required=True)
    parser.add_argument("--profile", required=True, choices=("small", "default", "long"))
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    guard.install()
    args = parse_args(argv)
    record: dict[str, Any] = {**_context(), "failure": None}
    root = Path.cwd()
    try:
        expectation = child.verify_identity(root, args.manifest_sha256, args.release_id)
        record.update(run(root, expectation, args.profile))
    except BenchRefusal as refusal:
        record["failure"] = {"code": refusal.code}
    except Exception as exc:
        name = type(exc).__name__
        code = "BENCH_PARITY_FAIL:release_not_admitted" if name == "ReleaseNotAdmitted" else f"BENCH_PARITY_ERROR:{name}"
        record["failure"] = {"code": code}
    record["guard_attempts"] = guard.attempts()
    child.emit(record)
    return 0


if __name__ == "__main__":
    sys.exit(main())
