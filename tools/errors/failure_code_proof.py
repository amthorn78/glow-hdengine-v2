#!/usr/bin/env python3
"""Prove nine failure cases of the command line and the web service.

HDE CLI/API/Vendor Ref §4.1.4: the command line's stderr code equals the
``error_v1`` code of the same failure.  Cases 1 to 8 are one failure on two
carriers, so the two codes are compared.  Case 9 is two different refusals, so
each is proved by itself and the two are never compared.

    python -m tools.errors.failure_code_proof run [--image REF] > record.json
    python -m tools.errors.failure_code_proof verify record.json [--image REF]

``run`` starts one process per capture: twice for every case, and in both person
orders where a stored row is read.  The command line runs through
``python -m engine.cli``; the web side is ``adapter.factory:create_app()``.  The
one replacement is the connection that the real ``PsycopgProvider`` opens, so
every line above it is the package's own.  A capture holds raw facts, and is
right only if it equals the literal expected one; runs and orders are therefore
identical too.  ``run`` prints the record on stdout and the verdict on stderr.

It writes no file, needs no network, and takes everything as arguments, because
the service refuses to start in production posture with an unknown environment
variable.  Exit 0: proved.  Exit 1: a difference.  Exit 2: nothing was judged.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import runpy
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "failure_code_proof.v1"
MODULE = "tools.errors.failure_code_proof"
RUNS = (1, 2)
SIDES = ("http", "cli")
_ENV = {
    "ALLOW_NETWORK": "0",
    "DATABASE_URL": "postgresql://injected.invalid/none",  # never opened; without one no lookup starts
    "LANG": "C",
    "LC_ALL": "C",
    "SAFE_MODE": "1",
    "TZ": "UTC",
}
_CHART_FILES = {"a": "fixtures/charts/alice.json", "b": "fixtures/charts/bob.json"}
_BAD_JSON = "{bad"
_BAD_PREFS = {"top_category": "not_a_category"}
_BIRTH_ARGS = [
    "--birthdate-a", "2000-01-01", "--birthtime-a", "00:00", "--location-a", "Moon",
    "--birthdate-b", "2000-02-02", "--birthtime-b", "01:01", "--location-b", "Sun",
]


@dataclass(frozen=True)
class Case:
    number: int
    name: str  # also the injected condition
    status: int
    http_code: str
    message: str
    cli_code: str
    app_env: str = "prod"
    orders: tuple[str, ...] = ("ab", "ba")


_INCOMPLETE = (503, "ERR_M10_BODYGRAPH_INCOMPLETE", "BodyGraph is incomplete", "ERR_M10_BODYGRAPH_INCOMPLETE")
_UNAVAILABLE = (503, "ERR_M10_RESOLVER_UNAVAILABLE", "BodyGraph resolver unavailable", "ERR_M10_RESOLVER_UNAVAILABLE")
CASES = (
    Case(1, "person_missing", 404, "ERR_M10_PERSON_UNRESOLVED", "BodyGraph not found", "ERR_M10_PERSON_UNRESOLVED"),
    Case(2, "gates_empty", *_INCOMPLETE),
    Case(3, "gates_duplicate", *_INCOMPLETE),
    Case(4, "payload_unreadable", *_INCOMPLETE),
    Case(5, "db_connect_failure", *_UNAVAILABLE),
    Case(
        6, "invalid_json", 400, "ERR_COMPAT_INVALID_JSON",
        "malformed or mixed id/payload: supply either a_id/b_id or a/b objects",
        "ERR_COMPAT_INVALID_JSON", "dev", ("none",),
    ),
    Case(
        7, "invalid_viewer_prefs", 400, "ERR_INVALID_VIEWER_PREFS",
        "viewer_prefs.weights must include all 10 categories as integers 0..100",
        "ERR_INVALID_VIEWER_PREFS", "dev", ("none",),
    ),
    Case(8, "db_unavailable", *_UNAVAILABLE),
    Case(
        9, "vendor_attempt_closed_rails", 503, "ERR_WRITER_RAILS_CLOSED",
        "rails are closed", "PROVIDER_REFUSED", "prod", ("none",),
    ),
)
SEPARATE_REFUSALS = 9


class ProofRefused(Exception):
    """The proof could not be judged at all."""


def _charts() -> dict[str, dict[str, Any]]:
    return {side: json.loads((ROOT / path).read_text(encoding="utf-8")) for side, path in _CHART_FILES.items()}


def _people() -> dict[str, str]:
    return {side: chart["person_uid"] for side, chart in _charts().items()}


def _stored_payload(condition: str, side: str) -> Any:
    """What the current view holds for one person: A is always good, B carries the condition."""

    chart = _charts()[side]
    if side == "b" and condition == "person_missing":
        return None
    if side == "b" and condition == "payload_unreadable":
        return [1]
    if side == "b" and condition in ("gates_empty", "gates_duplicate"):
        chart["bodygraph"]["gates"] = [] if condition == "gates_empty" else ["10", "10"]
    return chart


def _digest(payload: Any) -> str | None:
    return None if payload is None else hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


# --- the expected capture, written out in full --------------------------------------------


def _request(case: Case, side: str, order: str) -> dict[str, Any]:
    people = _people()
    first, second = (people[key] for key in (order if len(order) == 2 else "ab"))
    if case.name == "invalid_json":
        if side == "cli":
            return {"argv": ["showcompat"], "stdin": _BAD_JSON}
        return {"path": "/api/compat/v1", "body": _BAD_JSON}
    if case.name == "invalid_viewer_prefs":
        if side == "cli":
            files = ["--a-file", _CHART_FILES["a"], "--b-file", _CHART_FILES["b"]]
            return {"argv": ["showcompat", *files, "--viewer-prefs-file", "/dev/stdin"], "stdin": json.dumps(_BAD_PREFS)}
        return {"path": "/api/compat/v1", "body": json.dumps({**_charts(), "viewer_prefs": _BAD_PREFS})}
    if case.number == SEPARATE_REFUSALS:
        if side == "cli":
            return {"argv": ["showcompat", "--source", "vendor", *_BIRTH_ARGS], "stdin": ""}
        return {"path": "/ops/rails/refusal", "body": ""}
    if side == "cli":
        return {"argv": ["showcompat", "--source", "db", "--user-a", first, "--user-b", second], "stdin": ""}
    return {"path": "/api/reader?v=1", "body": json.dumps({"a_id": first, "b_id": second})}


def _expected_observations(case: Case, order: str) -> dict[str, Any]:
    queries: list[list[str | None]] = []
    if case.name == "db_unavailable":
        queries = [[_people()[order[0]], None]]
    elif len(case.orders) == 2 and case.name != "db_connect_failure":
        for key in order:
            queries.append([_people()[key], _digest(_stored_payload(case.name, key))])
            if key == "b":  # the bad row ends the lookup
                break
    return {
        "failure_injected": case.name in ("db_connect_failure", "db_unavailable"),
        "network_attempts": 0,
        "queries": queries,
    }


def expected(case: Case, side: str, run: int, order: str) -> dict[str, Any]:
    capture = {
        "case": case.number,
        "name": case.name,
        "side": side,
        "run": run,
        "order": order,
        "app_env": case.app_env,
        "request": _request(case, side, order),
        "observed": _expected_observations(case, order),
    }
    if side == "cli":
        return {**capture, "exit": 1, "stdout": "", "stderr": f"{case.cli_code}\n"}
    envelope = {"schema": "v1", "ok": False, "code": case.http_code, "error": case.message}
    # The refusal probe keeps this key order; every other error body is key-sorted.
    body = json.dumps(envelope, separators=(",", ":"), sort_keys=case.number != SEPARATE_REFUSALS) + "\n"
    headers = {
        "Cache-Control": "no-store",
        "Content-Length": str(len(body)),
        "Content-Type": "application/json; charset=utf-8",
    }
    return {**capture, "status": case.status, "headers": [list(item) for item in sorted(headers.items())], "body": body}


# --- inside one captured process ----------------------------------------------------------


def count_network_attempts(observed: dict[str, Any]) -> None:
    """Count and stop every socket use, and any load of the real database client.

    An audit hook sees sockets however they are reached.  It cannot see the
    PostgreSQL library's own, so loading ``psycopg`` counts as an attempt.
    """

    def hook(event: str, args: tuple[Any, ...]) -> None:
        if event == "import":
            attempt = str(args[0]).partition(".")[0] in ("psycopg", "psycopg_binary")
        else:
            attempt = event.startswith("socket.") and event not in ("socket.__new__", "socket.gethostname")
        if attempt:
            observed["network_attempts"] += 1
            raise OSError("network attempt stopped by the failure-code proof")

    sys.addaudithook(hook)


class _InjectedConnection:
    """What ``PsycopgProvider`` opens: fixed current-view rows, or one failure."""

    def __init__(self, condition: str, observed: dict[str, Any]) -> None:
        self._condition, self._observed, self._rows = condition, observed, []
        if condition == "db_connect_failure":
            self._fail()

    def _fail(self) -> None:
        self._observed["failure_injected"] = True
        raise ConnectionError("injected")

    def cursor(self) -> "_InjectedConnection":
        return self

    def __enter__(self) -> "_InjectedConnection":
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def execute(self, sql: str, params: Any = None) -> None:
        if params is None:  # the provider's own health check
            return
        if "public.hde_body_graphs_current" not in sql:
            raise AssertionError("not the current-row lookup")
        person = params[0]
        if self._condition == "db_unavailable":
            self._observed["queries"].append([person, None])
            self._fail()
        side = next(key for key, value in _people().items() if value == person)
        payload = _stored_payload(self._condition, side)
        self._observed["queries"].append([person, _digest(payload)])
        # The driver returns uuid and jsonb columns as Python objects.
        self._rows = [] if payload is None else [(uuid.UUID(person), "hdapi", 2, "a" * 64, payload)]

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def commit(self) -> None:
        return None

    def close(self) -> None:
        return None


def _child(condition: str, request: Mapping[str, Any], report_fd: int) -> None:
    """Serve one request inside this process and report what only this process can see."""

    observed: dict[str, Any] = {"failure_injected": False, "network_attempts": 0, "queries": []}
    report: dict[str, Any] = {"observed": observed}
    count_network_attempts(observed)
    import engine.db.adapter as db_adapter

    real_provider = db_adapter.PsycopgProvider
    db_adapter.PsycopgProvider = lambda dsn: real_provider(
        dsn, connection_factory=lambda _dsn: _InjectedConnection(condition, observed)
    )
    try:
        if "argv" in request:
            sys.argv = ["hdctl", *request["argv"]]
            runpy.run_module("engine.cli", run_name="__main__", alter_sys=True)
        else:
            from adapter.factory import create_app

            response = create_app().test_client().post(
                request["path"], data=request["body"], headers={"Content-Type": "application/json; charset=utf-8"}
            )
            report["status"] = response.status_code
            report["headers"] = sorted([key, value] for key, value in response.headers)
            report["body"] = response.get_data().decode("latin-1")
    finally:
        os.write(report_fd, json.dumps(report).encode())
        os.close(report_fd)


# --- capture and judge --------------------------------------------------------------------


def capture(case: Case, side: str, run: int = 1, order: str | None = None) -> dict[str, Any]:
    """Run one side of one case in its own process and return the raw facts."""

    order = order or case.orders[0]
    request = _request(case, side, order)
    read_fd, write_fd = os.pipe()
    command = [sys.executable, "-B", "-m", MODULE, "_child", case.name, json.dumps(request), str(write_fd)]
    with os.fdopen(read_fd, "rb") as report_pipe:
        try:
            process = subprocess.run(
                command,
                cwd=ROOT,
                env={**_ENV, "APP_ENV": case.app_env},
                pass_fds=(write_fd,),
                input=request.get("stdin", "").encode(),
                capture_output=True,
                timeout=120,
            )
        finally:
            os.close(write_fd)
        raw_report = report_pipe.read()  # one short line, held by the pipe
    if not raw_report or (side == "http" and process.returncode != 0):
        raise ProofRefused(f"case-{case.number}:{side}:{process.stderr.decode('latin-1')[-500:]}")
    report = json.loads(raw_report)
    facts = {
        "case": case.number,
        "name": case.name,
        "side": side,
        "run": run,
        "order": order,
        "app_env": case.app_env,
        "request": request,
        **report,
    }
    if side == "cli":
        # latin-1 maps every byte to one character, so nothing is lost or changed.
        facts.update(
            exit=process.returncode, stdout=process.stdout.decode("latin-1"), stderr=process.stderr.decode("latin-1")
        )
    return facts


def _slots() -> Iterator[tuple[Case, str, int, str]]:
    return ((case, side, run, order) for case in CASES for run in RUNS for order in case.orders for side in SIDES)


def subject(image: str | None) -> dict[str, Any]:
    """This package and interpreter.  A package whose files differ from its manifest is refused."""

    raw = (ROOT / "catalog/manifest.json").read_bytes()
    manifest = json.loads(raw)
    for member in manifest["files"]:
        if hashlib.sha256((ROOT / member["path"]).read_bytes()).hexdigest() != member["sha256"]:
            raise ProofRefused(f"PACKAGE_STALE:{member['path']}")
    return {
        "executable": sys.executable,
        "image": image,
        "python": platform.python_version(),
        "release_id": hashlib.sha256(raw).hexdigest(),
        "version": manifest["version"],
    }


def _differences(label: str, facts: Mapping[str, Any], wanted: Mapping[str, Any]) -> Iterator[str]:
    """Keep absent fields distinct from null and JSON booleans distinct from numbers, even in observations."""
    for key in sorted(set(wanted) | set(facts)):
        if (
            key not in facts
            or key not in wanted
            or json.dumps(facts[key], sort_keys=True) != json.dumps(wanted[key], sort_keys=True)
        ):
            yield f"{label}:{key}"


def judge(record: Mapping[str, Any], *, image: str | None) -> tuple[list[str], list[str]]:
    """Return ``(outcome per case, differences)`` for one record against this package."""

    problems: list[str] = []
    if record.get("schema") != SCHEMA:
        problems.append("record:schema")
    recorded = record.get("subject")
    if not isinstance(recorded, dict):
        raise ProofRefused("INVALID_SUBJECT")
    problems.extend(_differences("subject", recorded, subject(image)))
    captures: dict[tuple[Any, ...], Mapping[str, Any]] = {}
    for facts in record.get("captures") or []:
        slot = tuple(facts.get(key) for key in ("case", "side", "run", "order"))
        if slot in captures:
            problems.append(f"repeated:{slot}")
        captures[slot] = facts
    outcomes: list[str] = []
    for case, side, run, order in _slots():
        label = f"case-{case.number}:{case.name}:{side}:run-{run}:{order}"
        facts = captures.pop((case.number, side, run, order), None)
        if facts is None:
            problems.append(f"{label}:missing")
            continue
        wanted = expected(case, side, run, order)
        problems.extend(_differences(label, facts, wanted))
        if side == "cli":
            continue
        partner = captures.get((case.number, "cli", run, order), {})
        codes = (_http_code(facts), str(partner.get("stderr", "")).removesuffix("\n"))
        if case.number == SEPARATE_REFUSALS:
            kind = "SEPARATE"
        else:
            kind = "EQUAL" if codes[0] == codes[1] else "DIFFERENT"
            if kind == "DIFFERENT":
                problems.append(f"case-{case.number}:{case.name}:codes:run-{run}:{order}")
        outcomes.append(f"case-{case.number}:{case.name}:run-{run}:{order}:{kind}:http={codes[0]}:cli={codes[1]}")
    problems += [f"unexpected:{slot}" for slot in captures]
    return outcomes, problems


def _http_code(facts: Mapping[str, Any]) -> str:
    try:
        return str(json.loads(facts["body"])["code"])
    except (KeyError, TypeError, ValueError):
        return ""


def make_record(image: str | None) -> dict[str, Any]:
    described = subject(image)
    with ThreadPoolExecutor(max_workers=os.cpu_count()) as pool:
        captures = list(pool.map(lambda slot: capture(*slot), _slots()))
    return {"schema": SCHEMA, "subject": described, "captures": captures}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["_child"]:
        _child(argv[1], json.loads(argv[2]), int(argv[3]))
        return 0
    parser = argparse.ArgumentParser(prog=f"python -m {MODULE}", description=__doc__.splitlines()[0], allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "verify"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("--image", help="the image this package runs in, by digest")
        if name == "verify":
            command.add_argument("record", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            record = make_record(args.image)
            print(json.dumps(record, separators=(",", ":"), sort_keys=True))
        else:
            record = json.loads(args.record.read_text(encoding="utf-8"))
        outcomes, problems = judge(record, image=args.image)
    except (ProofRefused, OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError, RecursionError) as exc:
        print(f"FAILURE_CODE_PROOF:REFUSED:{exc}", file=sys.stderr)
        return 2
    verdict = "FAIL" if problems else "PASS"
    subject_line = record["subject"]
    lines = [*outcomes, *(f"DIFFERENCE:{problem}" for problem in problems)]
    lines.append(f"FAILURE_CODE_PROOF:{verdict}:{subject_line.get('version')}:{subject_line.get('release_id')}")
    print("\n".join(lines), file=sys.stderr if args.command == "run" else sys.stdout)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
