#!/usr/bin/env python3
"""Writer of the two production posture proofs (HDE-EPIC044 WU-PR-08; Audit EC-17).

``artifacts/proofs/production_writers_errors_headers.txt``: the header matrix of
``adapter.factory.create_app()`` under the production posture, over every path the
factory's URL map serves and every method the map names plus ``TRACE``, with a
forced unhandled exception and an unknown path. Every response with status 400 or
above, and every writer-classified response, must carry ``Cache-Control: no-store``
and no ETag (HDE Governance §2.3; acceptance item 5).

``artifacts/proofs/production_log_redaction.txt``: a log scan of the same factory
with planted secret values in the environment, in request headers, in an exception
message and in a Reader request body (acceptance item 6). It records the planted
classes, the streams scanned and the result, never a planted value. The process
handler writes request lines, below WARNING, to file descriptor 1 and Flask's
exception record to file descriptor 2 (HDE-CRD-0005 S12); the scan reads both, and
the header matrix's request lines are passed to the tool's standard error. The started
service's streams (Gunicorn's master and worker) are scanned by
``tests/ops/test_production_start_posture.py``.

Usage, under closed rails (LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0):

  python tools/ops/production_posture_proofs.py --check   # compare, write nothing
  python tools/ops/production_posture_proofs.py --write   # write both, only on PASS

Exit status: 0 pass; 1 a failed check (a violation, a found planted value, or
bytes differing from the tracked files under --check); 2 a tooling failure. The
tool writes no path proof; index the files with tools/evidence/update_evidence_index.py.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path
from typing import IO, Iterator

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

HEADERS_PATH = Path("artifacts/proofs/production_writers_errors_headers.txt")
REDACTION_PATH = Path("artifacts/proofs/production_log_redaction.txt")
PREFIX = "PRODUCTION_POSTURE_PROOFS:"
CLOSED_RAILS = {"SAFE_MODE": "1", "ALLOW_NETWORK": "0", "LC_ALL": "C", "LANG": "C", "TZ": "UTC"}
EXTRA_METHOD = "TRACE"  # a method no rule names: every path's governed 405 or 404
UNKNOWN_PATH = "/no-such-route"
FORCED_PATH = "/internal/version"
VARIABLE_FILL = "matrix-probe"
# HDE-EPIC044 WU-PR-12: a request line is a record whose key set is the production
# line's labelled set or, for a refusal-capable rule, the six keys; both are defined
# once, in adapter/logging_filter.py.
from adapter.logging_filter import LABELLED_LINE_KEYS, REQUEST_LINE_KEYS  # noqa: E402


class ToolingFailure(Exception):
    """The tool could not produce a result; nothing is written."""


@contextlib.contextmanager
def _process_environment(values: dict[str, str | None]) -> Iterator[None]:
    saved = {key: os.environ.get(key) for key in values}
    try:
        for key, value in values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _require_closed_rails() -> None:
    if any(os.environ.get(key) != value for key, value in CLOSED_RAILS.items()):
        raise ToolingFailure("closed_rails")


def _production_posture() -> dict[str, str | None]:
    """This process's environment for the run: APP_ENV=prod, no database keys.

    The production mount is decided from os.environ when a blueprint registers and
    the compat namespace reads it per request, so the posture holds for the whole
    run; the guard receives the controlled deployed environment.
    """

    from engine.db.adapter import RETIRED_DB_TRANSPORT_KEYS

    posture: dict[str, str | None] = {"APP_ENV": "prod", "ENGINE_ENV": None, "DATABASE_URL": None}
    posture.update({key: None for key in RETIRED_DB_TRANSPORT_KEYS})
    return posture


def _production_app():
    """The production factory, built under the posture _production_posture() sets."""

    from adapter.factory import create_app

    return create_app(environ={"APP_ENV": "prod", **CLOSED_RAILS})


@contextlib.contextmanager
def _forced_unhandled_exception(message: str) -> Iterator[None]:
    import adapter.http_reader as http_reader

    original = http_reader._build_internal_version_payload

    def _raise():
        raise RuntimeError(message)

    http_reader._build_internal_version_payload = _raise
    try:
        yield
    finally:
        http_reader._build_internal_version_payload = original


def _endpoint(app, path: str, method: str) -> str | None:
    try:
        endpoint, _ = app.url_map.bind("localhost").match(path, method=method)
    except Exception:
        return None
    return endpoint


def render_headers(app) -> tuple[bytes, int]:
    """The header matrix and its number of violations."""

    from adapter.factory import WRITER_ENDPOINTS

    rules = list(app.url_map.iter_rules())
    paths = sorted({rule.rule.replace("<path:filename>", VARIABLE_FILL) for rule in rules})
    methods = sorted({method for rule in rules for method in rule.methods} | {EXTRA_METHOD})
    rows: list[tuple[str, str, int, str, str, str, str]] = []
    client = app.test_client()
    requests = [(path, method, "") for path in paths for method in methods]
    requests.append((UNKNOWN_PATH, "GET", ""))
    for path, method, note in requests:
        response = client.open(path, method=method)
        rows.append(_row(app, WRITER_ENDPOINTS, path, method, response, note))
    with _forced_unhandled_exception("forced unhandled exception"):
        response = client.get(FORCED_PATH)
    rows.append(_row(app, WRITER_ENDPOINTS, FORCED_PATH, "GET", response, "forced_unhandled_exception"))
    if rows[-1][2] != 500:
        raise ToolingFailure("forced_exception_not_500")
    asserted = [row for row in rows if row[3] in ("error", "writer")]
    violations = [row for row in asserted if row[4] != "no-store" or row[5] != "absent"]
    lines = [
        "schema: hde.production_writers_errors_headers.v1",
        "factory: adapter.factory:create_app",
        "posture: APP_ENV=prod; SAFE_MODE=1; ALLOW_NETWORK=0; LC_ALL=C; LANG=C; TZ=UTC",
        f"url_map: rules={len(rules)} paths={len(paths)} methods={','.join(methods)}",
        f"writer_endpoints: {','.join(sorted(WRITER_ENDPOINTS))}",
        "rule: status >= 400 or a writer endpoint -> Cache-Control: no-store and no ETag; other rows are not asserted",
    ]
    for method, path, status, klass, cache_control, etag, note in rows:
        suffix = f" {note}" if note else ""
        lines.append(
            f"row: {method} {path} status={status} class={klass} etag={etag} "
            f"cache_control={json.dumps(cache_control)}{suffix}"
        )
    lines.append(
        f"result: {'PASS' if not violations else 'FAIL'} rows={len(rows)} asserted={len(asserted)} violations={len(violations)}"
    )
    return ("\n".join(lines) + "\n").encode("utf-8"), len(violations)


def _row(app, writers, path, method, response, note):
    endpoint = _endpoint(app, path, method)
    status = response.status_code
    if endpoint in writers:
        klass = "writer"
    elif status >= 400:
        klass = "error"
    else:
        klass = "not-asserted"
    cache = response.headers.getlist("Cache-Control")
    cache_control = ",".join(cache) if cache else "absent"
    etag = "present" if "ETag" in response.headers else "absent"
    return (method, path, status, klass, cache_control, etag, note)


@contextlib.contextmanager
def _captured_process_streams() -> Iterator[dict[int, str]]:
    """Capture file descriptors 1 and 2, the streams the process handler writes,
    each separately; on exit the holder maps each descriptor to its text."""

    holder: dict[int, str] = {}
    saved: dict[int, int] = {}
    sinks: dict[int, IO[bytes]] = {}
    sys.__stdout__.flush()
    sys.__stderr__.flush()
    try:
        for fd in (1, 2):
            sinks[fd] = tempfile.TemporaryFile()
            saved[fd] = os.dup(fd)
            os.dup2(sinks[fd].fileno(), fd)
        yield holder
    finally:
        sys.__stdout__.flush()
        sys.__stderr__.flush()
        for fd, copy in saved.items():
            os.dup2(copy, fd)
            os.close(copy)
        for fd, sink in sinks.items():
            sink.seek(0)
            holder[fd] = sink.read().decode("utf-8", errors="replace")
            sink.close()


def _request_line_count(text: str) -> int:
    count = 0
    for line in text.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and set(record) in (REQUEST_LINE_KEYS, LABELLED_LINE_KEYS):
            count += 1
    return count


PLANTED_CLASSES = (
    "environment HD_API_KEY",
    "environment GEO_API_KEY",
    "environment DATABASE_URL (whole value and password)",
    "environment HD_API_BASE_URL",
    "header Authorization (Bearer)",
    "header Proxy-Authorization (Basic)",
    "header X-Api-Key",
    "header Cookie",
    "exception message (environment secret, bearer token, database URL)",
    "Reader request body values",
)


def render_redaction(app) -> tuple[bytes, int]:
    """The log scan and its number of failed predicates."""

    planted = {name: "pl" + secrets.token_hex(12) for name in (
        "hd_api_key", "geo_api_key", "db_password", "base_host", "bearer", "basic", "x_api_key", "cookie", "body",
    )}
    database_url = f"postgresql://hde:{planted['db_password']}@127.0.0.1:1/hde"
    environment = {
        "HD_API_KEY": planted["hd_api_key"],
        "GEO_API_KEY": planted["geo_api_key"],
        "DATABASE_URL": database_url,
        "HD_API_BASE_URL": f"https://{planted['base_host']}.invalid/v2",
    }
    headers = {
        "Authorization": f"Bearer {planted['bearer']}",
        "Proxy-Authorization": f"Basic {planted['basic']}",
        "X-Api-Key": planted["x_api_key"],
        "Cookie": f"session={planted['cookie']}",
        "X-Correlation-Id": "correlation-probe",
    }
    body = json.dumps(
        {"a": {"birthdate": planted["body"], "birthtime": "12:00", "location": planted["body"]}}
    ).encode("utf-8")
    client = app.test_client()
    with _process_environment(environment), _captured_process_streams() as captured:
        message = (
            "vendor failure "
            + environment["HD_API_KEY"]
            + " Authorization: Bearer "
            + planted["bearer"]
            + " dsn "
            + environment["DATABASE_URL"]
        )
        with _forced_unhandled_exception(message):
            forced = client.get(FORCED_PATH, headers=headers)
        responses = [
            forced,
            client.get(FORCED_PATH, headers=headers),
            client.post("/api/reader?v=1", data=body, headers={**headers, "Content-Type": "application/json"}),
            client.get(UNKNOWN_PATH, headers=headers),
        ]
    stdout, stderr = captured[1], captured[2]
    text = stdout + stderr
    values = list(planted.values()) + [database_url]
    found = sum(text.count(value) for value in values)
    request_lines_stdout = _request_line_count(stdout)
    request_lines_stderr = _request_line_count(stderr)
    exception_records = stderr.count("Exception on /internal/version [GET]")
    echoed = sum(1 for response in responses if "X-Correlation-Id" in response.headers)
    failures = (
        (found != 0)
        + (request_lines_stdout != len(responses))
        + (request_lines_stderr != 0)
        + (exception_records != 1)
        + (forced.status_code != 500)
        + (echoed != 0)
        + ("REDACTED" not in text)
    )
    lines = [
        "schema: hde.production_log_redaction.v2",
        "factory: adapter.factory:create_app",
        "handler: root logger; records below WARNING to the process's standard output (file descriptor 1), "
        "WARNING and above to its standard error (file descriptor 2); "
        "one redaction filter on every handler present at installation",
        *(f"planted_class: {name}" for name in PLANTED_CLASSES),
        "stream: process standard output (file descriptor 1): request lines",
        "stream: process standard error (file descriptor 2): Flask's exception record",
        "scan: planted values over file descriptors 1 and 2",
        f"requests: {len(responses)}",
        f"request_lines_stdout: {request_lines_stdout}",
        f"request_lines_stderr: {request_lines_stderr}",
        f"exception_records: {exception_records}",
        f"correlation_id_echoed: {echoed}",
        "started_service_streams: tests/ops/test_production_start_posture.py",
        f"result: {'PASS' if not failures else 'FAIL'} found={found}",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8"), int(failures)


def _render_headers_logging_to_stderr(app) -> tuple[bytes, int]:
    """The header matrix, with the lines its requests log passed to the tool's own
    standard error, so the tool's standard output carries only its result lines."""

    holder: dict[int, str] = {}
    try:
        with _captured_process_streams() as holder:
            return render_headers(app)
    finally:
        sys.__stderr__.write(holder.get(1, "") + holder.get(2, ""))
        sys.__stderr__.flush()


def run(mode: str, root: Path = ROOT) -> tuple[int, list[str]]:
    out: list[str] = []
    try:
        _require_closed_rails()
        with _process_environment(_production_posture()):
            app = _production_app()
            headers_bytes, violations = _render_headers_logging_to_stderr(app)
            redaction_bytes, redaction_failures = render_redaction(app)
    except ToolingFailure as exc:
        return 2, [f"{PREFIX}FAIL_TOOLING:{exc}"]
    except Exception as exc:  # any other tooling error writes nothing
        return 2, [f"{PREFIX}FAIL_TOOLING:{type(exc).__name__}"]
    outputs = {root / HEADERS_PATH: headers_bytes, root / REDACTION_PATH: redaction_bytes}
    if violations:
        out.append(f"{PREFIX}FAIL:writers_errors_headers:violations={violations}")
    if redaction_failures:
        out.append(f"{PREFIX}FAIL:log_redaction")
    if out:
        return 1, out
    for path in outputs:
        if path.is_symlink():
            return 2, [f"{PREFIX}FAIL_TOOLING:symlinked_target:{path.relative_to(root).as_posix()}"]
    if mode == "check":
        stale = [path.relative_to(root).as_posix() for path, data in outputs.items() if not path.is_file() or path.read_bytes() != data]
        if stale:
            return 1, [f"{PREFIX}STALE:{','.join(stale)}"]
        return 0, [f"{PREFIX}PASS"]
    for path, data in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return 0, [f"{PREFIX}WRITTEN"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    code, lines = run("check" if args.check else "write")
    for line in lines:
        print(line)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
