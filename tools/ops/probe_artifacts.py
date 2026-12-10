#!/usr/bin/env python3
"""Writer of the six probe artifacts (HDE-EPIC044 WU-PR-09; Audit EC-17).

``artifacts/ops/probes/``: ``healthz_200.json`` and ``.headers.txt``,
``readyz_200.json`` and ``.headers.txt``, ``readyz_not_ready_503.json`` and
``.headers.txt``. Each ``.json`` is a probe body exactly as the production factory
(``adapter.factory.create_app``) serves it; each ``.headers.txt`` is the status line
and the response headers sorted by name, one ``Name: value`` per line, LF.

The ready pair is captured under the production posture (``APP_ENV=prod``, closed
rails and the three pins). The 503 pair forces the ``rails`` prerequisite missing
with a real input: a non-deployed process (``APP_ENV=dev``) whose environment sets
the pins and neither rails key, so no rails posture is read.

Every check runs before anything is written: the statuses (200, 200, 503); each
body equals the shared presenter's bytes for its object, holds no JSON number and
validates against its v2 schema; the headers are exactly ``Cache-Control:
no-store``, ``Content-Length`` and ``Content-Type: application/json;
charset=utf-8``, with no ETag.

Usage, under closed rails (LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0):

  python tools/ops/probe_artifacts.py --check   # compare, write nothing
  python tools/ops/probe_artifacts.py --write   # write all six, only on PASS

Exit status: 0 pass; 1 a failed check or bytes differing from the tracked files
under --check; 2 a tooling failure. The tool writes no path proof; index the files
with tools/evidence/update_evidence_index.py, whose declared family ``probes``
admits the six together.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ARTIFACT_DIR = Path("artifacts/ops/probes")
NAMES = (
    "healthz_200.json",
    "healthz_200.headers.txt",
    "readyz_200.json",
    "readyz_200.headers.txt",
    "readyz_not_ready_503.json",
    "readyz_not_ready_503.headers.txt",
)
PREFIX = "PROBE_ARTIFACTS:"
PINS = {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"}
CLOSED_RAILS = {"SAFE_MODE": "1", "ALLOW_NETWORK": "0", **PINS}
CONTENT_TYPE = "application/json; charset=utf-8"
HEADER_NAMES = ["Cache-Control", "Content-Length", "Content-Type"]
READY = {"emitter": True, "manifest": True, "pack": True, "rails": True, "status": "ok"}
SCHEMAS = {"healthz": "adapter/schemas/healthz_v2.schema.json", "readyz": "adapter/schemas/readyz_v2.schema.json"}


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


def _capture(app_env: str, environ: dict[str, str]) -> dict:
    """Both probes of the production factory, built with ``environ`` while this
    process's own ``APP_ENV`` is ``app_env`` (the production mount follows it)."""

    from adapter.factory import create_app

    with _process_environment({"APP_ENV": app_env, "ENGINE_ENV": None}):
        client = create_app(environ=environ).test_client()
        return {path: client.get(path) for path in ("/healthz", "/readyz")}


def _headers_text(response) -> bytes:
    lines = [f"HTTP/1.1 {response.status}"]
    lines.extend(f"{name}: {value}" for name, value in sorted(response.headers.items()))
    return ("\n".join(lines) + "\n").encode("ascii")


def _refuse_number(token: str):
    raise ValueError(f"number:{token}")


def _check(stem: str, response, status: int, expected: dict, schema) -> list[str]:
    import jsonschema

    from engine.presenter.emitter import emit_public

    failures: list[str] = []
    body = response.get_data()
    if response.status_code != status:
        failures.append(f"{stem}:status")
    if body != emit_public(expected):
        failures.append(f"{stem}:body")
    try:
        parsed = json.loads(body, parse_int=_refuse_number, parse_float=_refuse_number, parse_constant=_refuse_number)
        jsonschema.Draft7Validator(schema).validate(parsed)
    except (ValueError, jsonschema.ValidationError):
        failures.append(f"{stem}:schema_or_number")
    names = [name for name, _ in response.headers.items()]
    if (
        sorted(names) != HEADER_NAMES
        or response.headers.get("Cache-Control") != "no-store"
        or response.headers.get("Content-Type") != CONTENT_TYPE
        or response.headers.get("Content-Length") != str(len(body))
    ):
        failures.append(f"{stem}:headers")
    return failures


def render() -> tuple[dict[str, bytes], list[str]]:
    """The six files, in NAMES order, and the failed checks."""

    schemas = {name: json.loads((ROOT / rel).read_text(encoding="utf-8")) for name, rel in SCHEMAS.items()}
    ready = _capture("prod", {"APP_ENV": "prod", **CLOSED_RAILS})
    not_ready = _capture("dev", {"APP_ENV": "dev", **PINS})
    cases = {
        "healthz_200": (ready["/healthz"], 200, {"status": "ok"}, schemas["healthz"]),
        "readyz_200": (ready["/readyz"], 200, READY, schemas["readyz"]),
        "readyz_not_ready_503": (
            not_ready["/readyz"], 503, {**READY, "rails": False, "status": "not_ready"}, schemas["readyz"],
        ),
    }
    outputs: dict[str, bytes] = {}
    failures: list[str] = []
    for stem, (response, status, expected, schema) in cases.items():
        failures.extend(_check(stem, response, status, expected, schema))
        outputs[f"{stem}.json"] = response.get_data()
        outputs[f"{stem}.headers.txt"] = _headers_text(response)
    return {name: outputs[name] for name in NAMES}, failures


def run(mode: str, root: Path = ROOT) -> tuple[int, list[str]]:
    try:
        _require_closed_rails()
        outputs, failures = render()
    except ToolingFailure as exc:
        return 2, [f"{PREFIX}FAIL_TOOLING:{exc}"]
    except Exception as exc:  # any other tooling error writes nothing
        return 2, [f"{PREFIX}FAIL_TOOLING:{type(exc).__name__}"]
    if failures:
        return 1, [f"{PREFIX}FAIL:{','.join(failures)}"]
    directory = root / ARTIFACT_DIR
    targets = {directory / name: data for name, data in outputs.items()}
    for path in (directory, *targets):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            return 2, [f"{PREFIX}FAIL_TOOLING:symlinked_target:{rel}"]
        if path.exists() and not (path.is_dir() if path == directory else path.is_file()):
            return 2, [f"{PREFIX}FAIL_TOOLING:non_regular_target:{rel}"]
    if mode == "check":
        stale = [path.relative_to(root).as_posix() for path, data in targets.items() if not path.is_file() or path.read_bytes() != data]
        if stale:
            return 1, [f"{PREFIX}STALE:{','.join(stale)}"]
        return 0, [f"{PREFIX}PASS"]
    directory.mkdir(parents=True, exist_ok=True)
    for path, data in targets.items():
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
