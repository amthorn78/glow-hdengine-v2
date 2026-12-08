#!/usr/bin/env python3
"""Capture, verify and write the ``/internal/version`` evidence bundle.

HDE-EPIC044 WU-PR-07 (HDE-COAG001.4). The tool builds the production factory
``adapter.factory.create_app()`` once, from the tree this file belongs to, and
sends GET, HEAD, the two conditional GETs and a second GET through its
in-process client. It renders the eight governed artifacts under
``artifacts/ops/internal_version/`` in memory, verifies every transport, body
and identity-coupling invariant on those rendered bytes, and only then writes
them (``--write``) or compares them with the tracked files (``--check``).

A run whose checks did not all pass writes nothing and prints no passed check.
The tool emits no acceptance token, sends no authentication header, reads no
secret, and writes no path proof: ``tools/evidence/update_evidence_index.py``
indexes the bundle. The identity closure (``regenerate_identity_closure.py``)
runs this tool as its ``internal_version`` step inside the isolated copy.

Exit codes: 0 ``WRITTEN`` or ``CURRENT``; 1 ``FAIL`` or ``STALE``;
2 ``FAIL_TOOLING``, ``INTERNAL_VERSION_WRITE_REFUSED`` or a usage error.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
if not sys.path or sys.path[0] != str(ROOT):
    # Bind every application import to the tree this file belongs to, ahead
    # of any editable install that points at another checkout.
    sys.path.insert(0, str(ROOT))

ARTIFACT_DIR_REL = "artifacts/ops/internal_version"
TOOL_IDENTITY = "hde-intver-evidence-v1"
TARGET_FACTORY = "adapter.factory:create_app"
TARGET_TRANSPORT = "in-process-wsgi-test-client"
TARGET_PATH = "/internal/version"
TARGET_URL = "http://localhost/internal/version"
RAILS_POSTURE_REF = "closed rails (SAFE_MODE=1, ALLOW_NETWORK=0)"
DETERMINISM_PINS_REF = "audit/gates/determinism/env_pins.log"
STATUS_PREFIX = "INTERNAL_VERSION_EVIDENCE"
WRITE_REFUSED_PREFIX = "INTERNAL_VERSION_WRITE_REFUSED"

FIELDS = (
    "engine_tag",
    "build_commit",
    "invocation_tag",
    "invocation_sha256",
    "emitter_sha256",
    "release_id",
)

BODY_NAME = "body_get.json"
BODY_SHA256_NAME = "body_get.sha256"
LOG_NAME = "two_run_identity.log"
MANIFEST_NAME = "request_chain_manifest.json"
HEADER_NAMES = {
    "get": "headers_get.txt",
    "head": "headers_head.txt",
    "conditional_if_none_match": "headers_cond_if_none_match.txt",
    "conditional_if_modified_since": "headers_cond_if_modified_since.txt",
}
# The order of the identity closure's INTERNAL_VERSION_OUTPUTS.
OUTPUT_NAMES = (
    BODY_NAME,
    BODY_SHA256_NAME,
    HEADER_NAMES["get"],
    HEADER_NAMES["head"],
    HEADER_NAMES["conditional_if_none_match"],
    HEADER_NAMES["conditional_if_modified_since"],
    LOG_NAME,
    MANIFEST_NAME,
)
OUTPUT_PATHS = tuple(f"{ARTIFACT_DIR_REL}/{name}" for name in OUTPUT_NAMES)

# Modules whose files must lie inside the tree under test.
ROOT_BOUND_MODULES = (
    "adapter.factory",
    "adapter.http_reader",
    "engine.runtime.identity",
    "engine.serializer.canon",
    "catalog",
)

COUPLING_SOURCES = {
    "engine_tag": "engine/runtime/identity.py",
    "build_commit": "catalog/manifest.json:build_commit",
    "invocation_tag": "artifacts/invocation.json:invocation.tag,engine/runtime/identity.py",
    "invocation_sha256": (
        "artifacts/invocation.json:invocation.sha256,sha256(invocation.tag),"
        "engine/runtime/identity.py"
    ),
    "emitter_sha256": "catalog/manifest.json:emitter_sha256",
    "release_id": "catalog/manifest.json:sha256(canonical bytes)",
}

CHECK_NAMES = (
    "target_root_bound",
    "target_single",
    "no_redirect",
    "get_status_200",
    "head_status_200",
    "conditional_if_none_match_status_200",
    "conditional_if_modified_since_status_200",
    "get_run2_status_200",
    "cache_control_no_store",
    "content_type_json_utf8",
    "etag_absent",
    "last_modified_absent",
    "get_content_length_equals_body",
    "head_no_body",
    "head_content_length_equals_get_body",
    "head_headers_equal_get",
    "conditional_headers_equal_get",
    "conditional_bodies_equal_get",
    "body_six_keys_frozen_order",
    "body_canonical_json_one_lf",
    "body_sha256_record",
)

_HEX40 = re.compile(r"[0-9a-f]{40}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_CACHE_CONTROL = "no-store"
_CONTENT_TYPE = "application/json; charset=utf-8"
_BOM = b"\xef\xbb\xbf"


@dataclass(frozen=True)
class Step:
    name: str
    method: str
    path: str
    headers: tuple[tuple[str, str], ...] = ()


STEPS = (
    Step("get", "GET", TARGET_PATH),
    Step("head", "HEAD", TARGET_PATH),
    Step("conditional_if_none_match", "GET", TARGET_PATH, (("If-None-Match", "xyz"),)),
    Step(
        "conditional_if_modified_since",
        "GET",
        TARGET_PATH,
        (("If-Modified-Since", "Wed, 21 Oct 2015 07:28:00 GMT"),),
    ),
    Step("get_run2", "GET", TARGET_PATH),
)
STEP_NAMES = tuple(step.name for step in STEPS)


@dataclass(frozen=True)
class Record:
    """One in-process response. ``app`` is kept in memory only, never rendered."""

    step: Step
    status: str
    status_code: int
    protocol: str
    headers: tuple[tuple[str, str], ...]
    body: bytes
    url: str
    redirects: int
    app: Any = field(compare=False, repr=False)


@dataclass(frozen=True)
class Capture:
    records: tuple[Record, ...]

    def record(self, name: str) -> Record:
        for record in self.records:
            if record.step.name == name:
                return record
        raise KeyError(name)


@dataclass(frozen=True)
class Coupling:
    field_name: str
    source: str
    expected: str | None
    observed: str | None
    passed: bool
    reason: str


@dataclass(frozen=True)
class Result:
    """The verdict of one run, computed on the rendered data files."""

    data_files: Mapping[str, bytes]
    checks: Mapping[str, bool]
    check_details: Mapping[str, str]
    two_run_passed: bool
    run_digests: tuple[str, str]
    couplings: tuple[Coupling, ...]
    captured_release_version: str | None

    @property
    def coupling_passed(self) -> bool:
        return all(coupling.passed for coupling in self.couplings)

    @property
    def passed(self) -> bool:
        return all(self.checks.values()) and self.two_run_passed and self.coupling_passed

    def failures(self) -> list[tuple[str, str]]:
        failed: list[tuple[str, str]] = []
        for name in CHECK_NAMES:
            if not self.checks[name]:
                failed.append((f"check {name}", self.check_details.get(name, "")))
        if not self.two_run_passed:
            failed.append(
                (
                    "two_run_identity",
                    f"run1=get run2=get_run2 run1_sha256={self.run_digests[0]} "
                    f"run2_sha256={self.run_digests[1]}",
                )
            )
        for coupling in self.couplings:
            if not coupling.passed:
                failed.append(
                    (
                        f"coupling {coupling.field_name}",
                        f"source={coupling.source} "
                        f"expected={coupling.expected if coupling.expected is not None else 'unavailable'} "
                        f"observed={coupling.observed if coupling.observed is not None else 'unavailable'} "
                        f"reason={coupling.reason}",
                    )
                )
        return failed


class ToolingFailure(Exception):
    """A run that could not establish its evidence: nothing is written."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


# --- capture ----------------------------------------------------------------


def require_closed_rails() -> None:
    from engine.runtime.determinism_env import DeterminismEnvError, ensure_determinism_env

    try:
        ensure_determinism_env()
    except DeterminismEnvError as exc:
        raise ToolingFailure("env_pins", type(exc).__name__) from exc


def build_app() -> Any:
    """Build the production factory's application once."""

    factory = importlib.import_module("adapter.factory")
    return factory.create_app()


def capture_step(app: Any, step: Step, *, client: Any = None) -> Record:
    client = client if client is not None else app.test_client()
    response = client.open(
        step.path,
        method=step.method,
        headers=list(step.headers),
        follow_redirects=False,
    )
    try:
        return Record(
            step=step,
            status=str(response.status),
            status_code=int(response.status_code),
            protocol=str(response.request.environ.get("SERVER_PROTOCOL", "")),
            headers=tuple((str(name), str(value)) for name, value in response.headers.items()),
            body=bytes(response.get_data()),
            url=str(response.request.url),
            redirects=len(getattr(response, "history", ()) or ()),
            app=app,
        )
    finally:
        response.close()


def capture(app: Any) -> Capture:
    """Issue the five requests, in order, through one client of ``app``."""

    client = app.test_client()
    return Capture(records=tuple(capture_step(app, step, client=client) for step in STEPS))


# --- rendering of the data files ---------------------------------------------


def render_header_capture(record: Record) -> bytes:
    """``<SERVER_PROTOCOL> <status>`` then the served headers by lower-cased name."""

    lines = [f"{record.protocol} {record.status}"]
    lines.extend(
        f"{name}: {value}"
        for name, value in sorted(record.headers, key=lambda pair: pair[0].lower())
    )
    if any("\n" in line or "\r" in line for line in lines):
        raise ToolingFailure("render", "line break in a status or header line")
    try:
        return ("\n".join(lines) + "\n").encode("ascii")
    except UnicodeEncodeError as exc:
        raise ToolingFailure("render", "non-ASCII status or header line") from exc


def render_data_files(capture_: Capture) -> dict[str, bytes]:
    body = capture_.record("get").body
    files = {
        BODY_NAME: body,
        BODY_SHA256_NAME: (hashlib.sha256(body).hexdigest() + "\n").encode("ascii"),
    }
    for step_name, file_name in HEADER_NAMES.items():
        files[file_name] = render_header_capture(capture_.record(step_name))
    return files


def parse_header_capture(data: bytes) -> tuple[str, tuple[tuple[str, str], ...]] | None:
    """Return the status line and header pairs of a rendered capture, or None."""

    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return None
    if not text.endswith("\n") or text.endswith("\n\n") or "\r" in text:
        return None
    lines = text[:-1].split("\n")
    if not lines[0] or any(not line for line in lines):
        return None
    headers: list[tuple[str, str]] = []
    for line in lines[1:]:
        name, separator, value = line.partition(": ")
        if not separator or not _HEADER_NAME.fullmatch(name):
            return None
        headers.append((name, value))
    return lines[0], tuple(headers)


def _status_code(status_line: str) -> int | None:
    parts = status_line.split(" ", 2)
    if len(parts) < 2 or not parts[1].isdigit():
        return None
    return int(parts[1])


def _values(headers: Sequence[tuple[str, str]], name: str) -> list[str]:
    return [value for header, value in headers if header.lower() == name.lower()]


# --- verification ------------------------------------------------------------


def _module_files(names: Sequence[str]) -> dict[str, str | None]:
    files: dict[str, str | None] = {}
    for name in names:
        try:
            module = importlib.import_module(name)
        except Exception:  # noqa: BLE001 - an unimportable module is not root-bound
            files[name] = None
            continue
        files[name] = getattr(module, "__file__", None)
    return files


def _under(path: str | None, root: Path) -> bool:
    if not path:
        return False
    try:
        Path(path).resolve().relative_to(root)
    except ValueError:
        return False
    return True


def _check_target_root_bound(root: Path) -> tuple[bool, str]:
    outside = [name for name, path in _module_files(ROOT_BOUND_MODULES).items() if not _under(path, root)]
    return (not outside, f"modules outside the tree: {','.join(outside)}" if outside else "")


# Rules every header capture must meet, applied to the parsed rendered bytes.
# Absence is literal: a capture holds no line named ETag or Last-Modified at all.
HEADER_RULES: dict[str, Callable[[Sequence[tuple[str, str]]], bool]] = {
    "cache_control_no_store": lambda headers: _values(headers, "Cache-Control") == [_CACHE_CONTROL],
    "content_type_json_utf8": lambda headers: _values(headers, "Content-Type") == [_CONTENT_TYPE],
    "etag_absent": lambda headers: not _values(headers, "ETag"),
    "last_modified_absent": lambda headers: not _values(headers, "Last-Modified"),
}


def _check_header_rule(
    parsed: Mapping[str, tuple[str, tuple[tuple[str, str], ...]] | None],
    predicate: Callable[[Sequence[tuple[str, str]]], bool],
) -> tuple[bool, str]:
    failing = [name for name, value in parsed.items() if value is None or not predicate(value[1])]
    return (not failing, f"captures: {','.join(failing)}" if failing else "")


def _body_pairs(body: bytes) -> list[tuple[str, Any]] | None:
    if body.startswith(_BOM):
        return None
    try:
        decoded = json.loads(body.decode("utf-8"), object_pairs_hook=list)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(decoded, list):
        return None
    return decoded


def _governing_values(root: Path) -> dict[str, tuple[str | None, str]]:
    """Expected value and reason per field, read from the governing sources."""

    from engine.serializer import canon

    expected: dict[str, tuple[str | None, str]] = {}

    # The packaged manifest: importlib.resources of the root-bound catalog package.
    manifest: dict[str, Any] | None = None
    canonical_ok = False
    try:
        from importlib.resources import files

        resource = files("catalog").joinpath("manifest.json")
        if Path(str(resource)).resolve() != (root / "catalog/manifest.json").resolve():
            raise ValueError("catalog not root-bound")
        raw = resource.read_bytes()
        loaded = json.loads(raw.decode("utf-8"))
        if isinstance(loaded, dict):
            manifest = loaded
            canonical_ok = raw == canon.sercanon(loaded, sort_keys=True)
    except Exception:  # noqa: BLE001 - an unreadable source fails its couplings
        manifest = None
    if manifest is None:
        for name in ("build_commit", "emitter_sha256", "release_id"):
            expected[name] = (None, "source_invalid")
    else:
        build_commit = manifest.get("build_commit")
        expected["build_commit"] = (
            (build_commit, "")
            if isinstance(build_commit, str) and _HEX40.fullmatch(build_commit)
            else (None, "source_invalid")
        )
        emitter = manifest.get("emitter_sha256")
        expected["emitter_sha256"] = (
            (emitter, "")
            if isinstance(emitter, str) and _HEX64.fullmatch(emitter)
            else (None, "source_invalid")
        )
        expected["release_id"] = (
            (hashlib.sha256(canon.sercanon(manifest, sort_keys=True)).hexdigest(), "")
            if canonical_ok
            else (None, "source_invalid")
        )

    # The identity module's constants (root-bound) and artifacts/invocation.json.
    static: Mapping[str, Any] = {}
    try:
        identity = importlib.import_module("engine.runtime.identity")
        if _under(getattr(identity, "__file__", None), root):
            candidate = getattr(identity, "_STATIC_IDENTITY", {})
            static = candidate if isinstance(candidate, Mapping) else {}
    except Exception:  # noqa: BLE001
        static = {}
    engine_tag = static.get("engine_tag")
    expected["engine_tag"] = (
        (engine_tag, "") if isinstance(engine_tag, str) and engine_tag else (None, "source_invalid")
    )

    invocation: Mapping[str, Any] = {}
    try:
        loaded = json.loads((root / "artifacts/invocation.json").read_bytes().decode("utf-8"))
        candidate = loaded.get("invocation") if isinstance(loaded, dict) else None
        invocation = candidate if isinstance(candidate, Mapping) else {}
    except Exception:  # noqa: BLE001
        invocation = {}
    tag = invocation.get("tag")
    tag_sha = invocation.get("sha256")
    tag_ok = isinstance(tag, str) and bool(tag) and tag == static.get("invocation_tag")
    expected["invocation_tag"] = (tag, "") if tag_ok else (None, "source_invalid")
    sha_ok = (
        tag_ok
        and isinstance(tag_sha, str)
        and bool(_HEX64.fullmatch(tag_sha))
        and tag_sha == hashlib.sha256(tag.encode("utf-8")).hexdigest()
        and tag_sha == static.get("invocation_sha256")
    )
    expected["invocation_sha256"] = (tag_sha, "") if sha_ok else (None, "source_invalid")
    return expected


def verify(capture_: Capture, root: Path = ROOT) -> Result:
    """Evaluate every check, the two-run identity and the six couplings.

    Header and body checks run on the rendered data files, the bytes that a
    passing run writes.
    """

    from engine.serializer import canon

    root = Path(root).resolve()
    data = render_data_files(capture_)
    body = data[BODY_NAME]
    records = {name: capture_.record(name) for name in STEP_NAMES}
    parsed = {step: parse_header_capture(data[name]) for step, name in HEADER_NAMES.items()}
    checks: dict[str, bool] = {}
    details: dict[str, str] = {}

    def put(name: str, outcome: tuple[bool, str]) -> None:
        checks[name], details[name] = outcome

    put("target_root_bound", _check_target_root_bound(root))
    first_app = records["get"].app
    single = all(record.app is first_app for record in records.values()) and all(
        record.url == TARGET_URL for record in records.values()
    )
    put("target_single", (single, "" if single else "captures from more than one target or URL"))
    redirected = [
        name for name, record in records.items() if 300 <= record.status_code < 400 or record.redirects
    ]
    put("no_redirect", (not redirected, f"redirected: {','.join(redirected)}" if redirected else ""))
    for step_name in HEADER_NAMES:
        value = parsed[step_name]
        code = _status_code(value[0]) if value is not None else None
        put(f"{step_name}_status_200", (code == 200, f"status {code}"))
    run2_code = records["get_run2"].status_code
    put("get_run2_status_200", (run2_code == 200, f"status {run2_code}"))
    for rule_name, rule in HEADER_RULES.items():
        put(rule_name, _check_header_rule(parsed, rule))
    body_length = str(len(body))
    get_parsed = parsed["get"]
    get_length_ok = get_parsed is not None and _values(get_parsed[1], "Content-Length") == [body_length]
    put("get_content_length_equals_body", (get_length_ok, "" if get_length_ok else "GET Content-Length"))
    head_body = records["head"].body
    put("head_no_body", (head_body == b"", f"{len(head_body)} body bytes"))
    head_parsed = parsed["head"]
    head_length_ok = head_parsed is not None and _values(head_parsed[1], "Content-Length") == [body_length]
    put(
        "head_content_length_equals_get_body",
        (head_length_ok, "" if head_length_ok else "HEAD Content-Length"),
    )
    get_headers = get_parsed[1] if get_parsed is not None else None
    head_equal = get_headers is not None and head_parsed is not None and head_parsed[1] == get_headers
    put("head_headers_equal_get", (head_equal, "" if head_equal else "HEAD header lines differ"))
    conditional_steps = ("conditional_if_none_match", "conditional_if_modified_since")
    conditional_equal = get_headers is not None and all(
        parsed[name] is not None and parsed[name][1] == get_headers for name in conditional_steps
    )
    put(
        "conditional_headers_equal_get",
        (conditional_equal, "" if conditional_equal else "conditional header lines differ"),
    )
    bodies_equal = all(records[name].body == body for name in conditional_steps)
    put(
        "conditional_bodies_equal_get",
        (bodies_equal, "" if bodies_equal else "conditional bodies differ"),
    )
    pairs = _body_pairs(body)
    six_keys = (
        pairs is not None
        and [key for key, _ in pairs] == list(FIELDS)
        and all(isinstance(value, str) and value for _, value in pairs)
    )
    put("body_six_keys_frozen_order", (six_keys, "" if six_keys else "keys, order or values"))
    canonical = (
        pairs is not None
        and body.endswith(b"\n")
        and not body.endswith(b"\n\n")
        and canon.sercanon(dict(pairs), sort_keys=False) == body
    )
    put("body_canonical_json_one_lf", (canonical, "" if canonical else "not canonical"))
    sha_ok = data[BODY_SHA256_NAME] == (hashlib.sha256(body).hexdigest() + "\n").encode("ascii")
    put("body_sha256_record", (sha_ok, "" if sha_ok else "digest record"))

    digests = (
        hashlib.sha256(body).hexdigest(),
        hashlib.sha256(records["get_run2"].body).hexdigest(),
    )
    observed = dict(pairs) if pairs is not None else {}
    governing = _governing_values(root)
    couplings = []
    for name in FIELDS:
        expected_value, reason = governing[name]
        observed_value = observed.get(name)
        observed_text = observed_value if isinstance(observed_value, str) else None
        if expected_value is None:
            couplings.append(Coupling(name, COUPLING_SOURCES[name], None, observed_text, False, reason))
        elif observed_text is None:
            couplings.append(
                Coupling(name, COUPLING_SOURCES[name], expected_value, None, False, "body_invalid")
            )
        else:
            matched = observed_text == expected_value
            couplings.append(
                Coupling(
                    name,
                    COUPLING_SOURCES[name],
                    expected_value,
                    observed_text,
                    matched,
                    "" if matched else "mismatch",
                )
            )
    version = None
    try:
        manifest = json.loads((root / "catalog/manifest.json").read_bytes().decode("utf-8"))
        candidate = manifest.get("version") if isinstance(manifest, dict) else None
        version = candidate if isinstance(candidate, str) and candidate else None
    except Exception:  # noqa: BLE001
        version = None
    return Result(
        data_files=data,
        checks={name: checks[name] for name in CHECK_NAMES},
        check_details=details,
        two_run_passed=digests[0] == digests[1],
        run_digests=digests,
        couplings=tuple(couplings),
        captured_release_version=version,
    )


# --- rendering of the log and the manifest -----------------------------------


def _render_log(result: Result) -> bytes:
    from engine.runtime.determinism_env import DETERMINISM_ENV_PINS

    if not result.passed or result.captured_release_version is None:
        raise ToolingFailure("render", "the log is rendered only for a passing run")
    lines = [
        "run:internal-version-evidence",
        f"tool_identity:{TOOL_IDENTITY}",
        f"target_factory:{TARGET_FACTORY}",
        "target_instances:1",
        f"target_transport:{TARGET_TRANSPORT}",
        f"target_url:{TARGET_URL}",
        f"requests:{','.join(STEP_NAMES)}",
        "env:" + ",".join(f"{key}={value}" for key, value in sorted(DETERMINISM_ENV_PINS.items())),
        f"rails_posture_ref:{RAILS_POSTURE_REF}",
        f"determinism_pins_ref:{DETERMINISM_PINS_REF}",
        f"captured_release_version:{result.captured_release_version}",
    ]
    lines.extend(f"check {name}:PASS" for name in CHECK_NAMES)
    lines.append(
        "two_run_identity:PASS run1=get run2=get_run2 "
        f"run1_sha256={result.run_digests[0]} run2_sha256={result.run_digests[1]}"
    )
    lines.extend(
        f"coupling {coupling.field_name}:PASS source={coupling.source} "
        f"expected={coupling.expected} observed={coupling.observed}"
        for coupling in result.couplings
    )
    lines.extend(("coupling:PASS", "summary:PASS"))
    try:
        return ("\n".join(lines) + "\n").encode("ascii")
    except UnicodeEncodeError as exc:
        raise ToolingFailure("render", "non-ASCII log line") from exc


def _render_manifest(capture_: Capture) -> bytes:
    from engine.serializer import canon

    artifacts: dict[str, dict[str, str]] = {
        "get": {"body": BODY_NAME, "body_sha256": BODY_SHA256_NAME, "headers": HEADER_NAMES["get"]},
        "head": {"headers": HEADER_NAMES["head"]},
        "conditional_if_none_match": {"headers": HEADER_NAMES["conditional_if_none_match"]},
        "conditional_if_modified_since": {"headers": HEADER_NAMES["conditional_if_modified_since"]},
        "get_run2": {},
    }
    steps = []
    for step in STEPS:
        record = capture_.record(step.name)
        request: dict[str, Any] = {"method": step.method, "path": step.path}
        if step.headers:
            request["headers"] = dict(step.headers)
        steps.append(
            {
                "artifacts": artifacts[step.name],
                "name": step.name,
                "request": request,
                "response": {"redirects": record.redirects, "status": record.status_code},
            }
        )
    payload = {
        "artifact_root": ARTIFACT_DIR_REL,
        "manifest_version": 2,
        "steps": steps,
        "target": {
            "factory": TARGET_FACTORY,
            "instances": 1,
            "transport": TARGET_TRANSPORT,
            "url": TARGET_URL,
        },
        "two_run_identity": {"log": LOG_NAME, "runs": ["get", "get_run2"]},
    }
    return canon.sercanon(payload, sort_keys=True)


def render(capture_: Capture, result: Result) -> dict[str, bytes]:
    """The eight artifacts of a passing run, in OUTPUT_NAMES order."""

    files = dict(result.data_files)
    files[LOG_NAME] = _render_log(result)
    files[MANIFEST_NAME] = _render_manifest(capture_)
    return {name: files[name] for name in OUTPUT_NAMES}


# --- write and check ---------------------------------------------------------


def _refusal(target_dir: Path) -> str | None:
    if target_dir.is_symlink() or not target_dir.is_dir():
        return "artifact_dir"
    for name in OUTPUT_NAMES:
        path = target_dir / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            return name
    return None


def write_files(target_dir: Path, files: Mapping[str, bytes]) -> None:
    """Write each file through a temporary sibling; the log goes last."""

    order = [name for name in OUTPUT_NAMES if name != LOG_NAME] + [LOG_NAME]
    for name in order:
        handle = tempfile.NamedTemporaryFile(dir=target_dir, prefix=f".{name}.", delete=False)
        try:
            with handle:
                handle.write(files[name])
            os.replace(handle.name, target_dir / name)
        except BaseException:
            Path(handle.name).unlink(missing_ok=True)
            raise


def stale_names(target_dir: Path, files: Mapping[str, bytes]) -> list[str]:
    stale = []
    for name in OUTPUT_NAMES:
        path = target_dir / name
        if path.is_symlink() or not path.is_file() or path.read_bytes() != files[name]:
            stale.append(name)
    return stale


def run(mode: str, *, root: Path = ROOT, artifact_dir: Path | None = None) -> int:
    root = Path(root).resolve()
    target_dir = Path(artifact_dir) if artifact_dir is not None else root / ARTIFACT_DIR_REL
    try:
        require_closed_rails()
        try:
            captured = capture(build_app())
        except Exception as exc:  # noqa: BLE001 - names only; no message is printed
            raise ToolingFailure("capture", type(exc).__name__) from exc
        try:
            result = verify(captured, root)
            files = render(captured, result) if result.passed else None
        except ToolingFailure:
            raise
        except Exception as exc:  # noqa: BLE001 - names only; no message is printed
            raise ToolingFailure("render", type(exc).__name__) from exc
    except ToolingFailure as exc:
        print(f"{STATUS_PREFIX}:FAIL_TOOLING:{exc.code}")
        if exc.detail:
            print(f"tooling {exc.code}: {exc.detail}", file=sys.stderr)
        return 2
    if files is None:
        failures = result.failures()
        print(f"{STATUS_PREFIX}:FAIL:{failures[0][0]}")
        for name, detail in failures:
            print(f"failed {name}: {detail}" if detail else f"failed {name}", file=sys.stderr)
        return 1
    if mode == "write":
        refused = _refusal(target_dir)
        if refused is not None:
            print(f"{WRITE_REFUSED_PREFIX}:{refused}")
            return 2
        write_files(target_dir, files)
        print(f"{STATUS_PREFIX}:WRITTEN")
        return 0
    stale = stale_names(target_dir, files)
    if stale:
        print(f"{STATUS_PREFIX}:STALE:{','.join(stale)}")
        return 1
    print(f"{STATUS_PREFIX}:CURRENT")
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    artifact_dir: Path | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="tools/ops/internal_version_artifacts.py",
        description=(
            "Capture /internal/version from the production factory, verify it on the "
            "rendered bytes, and write (--write) or compare (--check) the eight-file bundle."
        ),
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="write the bundle when every check passed")
    mode.add_argument("--check", action="store_true", help="compare the bundle byte for byte; write nothing")
    args = parser.parse_args(argv)
    return run("write" if args.write else "check", root=root, artifact_dir=artifact_dir)


if __name__ == "__main__":
    raise SystemExit(main())
