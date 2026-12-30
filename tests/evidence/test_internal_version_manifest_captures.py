"""The tracked /internal/version bundle is internally consistent (HDE-EPIC044 WU-PR-07).

The bundle under artifacts/ops/internal_version/ is written only by
tools/ops/internal_version_artifacts.py --write. It is the capture-time record of
the release its log names, so this test checks its files against one another and
never against the current manifest: it stays true after a later release cut.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from tools.evidence import update_evidence_index

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT_DIR = ROOT / "artifacts/ops/internal_version"
NAMES = (
    "body_get.json",
    "body_get.sha256",
    "headers_get.txt",
    "headers_head.txt",
    "headers_cond_if_none_match.txt",
    "headers_cond_if_modified_since.txt",
    "two_run_identity.log",
    "request_chain_manifest.json",
)
HEADER_FILES = NAMES[2:6]
STEPS = (
    "get",
    "head",
    "conditional_if_none_match",
    "conditional_if_modified_since",
    "get_run2",
)
FIELDS = (
    "engine_tag",
    "build_commit",
    "invocation_tag",
    "invocation_sha256",
    "emitter_sha256",
    "release_id",
)
GOVERNING_SOURCES = {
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
LOG_HEADER = (
    "run:internal-version-evidence",
    "tool_identity:hde-intver-evidence-v1",
    "target_factory:adapter.factory:create_app",
    "target_instances:1",
    "target_transport:in-process-wsgi-test-client",
    "target_url:http://localhost/internal/version",
    "requests:get,head,conditional_if_none_match,conditional_if_modified_since,get_run2",
    "env:ALLOW_NETWORK=0,LANG=C,LC_ALL=C,SAFE_MODE=1,TZ=UTC",
    "rails_posture_ref:closed rails (SAFE_MODE=1, ALLOW_NETWORK=0)",
    "determinism_pins_ref:audit/gates/determinism/env_pins.log",
)
CHECKS = (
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
HEADER_LINE = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+: [\x20-\x7e]*")


def _canonical(value: object, *, sort_keys: bool) -> bytes:
    text = json.dumps(value, sort_keys=sort_keys, separators=(",", ":"), ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def test_tracked_internal_version_bundle_is_internally_consistent() -> None:
    files = {name: ARTIFACT_DIR / name for name in NAMES}
    for name, path in files.items():
        assert path.is_file() and not path.is_symlink(), name
    data = {name: path.read_bytes() for name, path in files.items()}

    # 1. The request-chain manifest: canonical, one target, the five steps in order.
    manifest = json.loads(data["request_chain_manifest.json"])
    assert data["request_chain_manifest.json"] == _canonical(manifest, sort_keys=True)
    assert manifest["artifact_root"] == "artifacts/ops/internal_version"
    assert manifest["manifest_version"] == 2
    assert manifest["target"] == {
        "factory": "adapter.factory:create_app",
        "instances": 1,
        "transport": "in-process-wsgi-test-client",
        "url": "http://localhost/internal/version",
    }
    assert [step["name"] for step in manifest["steps"]] == list(STEPS)
    for step in manifest["steps"]:
        assert step["request"]["path"] == "/internal/version"
        assert step["response"] == {"redirects": 0, "status": 200}
        for artifact in step["artifacts"].values():
            assert (ARTIFACT_DIR / artifact).is_file(), artifact
    assert manifest["two_run_identity"] == {"log": "two_run_identity.log", "runs": ["get", "get_run2"]}

    # 2. The header captures: status line, served headers only, literal absence.
    body = data["body_get.json"]
    get_lines = None
    for name in HEADER_FILES:
        text = data[name].decode("ascii")
        assert text.endswith("\n") and not text.endswith("\n\n") and "\r" not in text, name
        lines = text[:-1].split("\n")
        assert lines[0] == "HTTP/1.1 200 OK", name
        assert all(HEADER_LINE.fullmatch(line) for line in lines[1:]), name
        assert "Cache-Control: no-store" in lines[1:], name
        assert "Content-Type: application/json; charset=utf-8" in lines[1:], name
        assert f"Content-Length: {len(body)}" in lines[1:], name
        names = [line.split(": ", 1)[0].lower() for line in lines[1:]]
        assert "etag" not in names and "last-modified" not in names, name
        assert "<absent>" not in text and "Body-Length" not in text, name
        if get_lines is None:
            get_lines = lines
        assert lines == get_lines, name

    # 3. The body and its digest record.
    pairs = json.loads(body.decode("utf-8"), object_pairs_hook=list)
    assert [key for key, _ in pairs] == list(FIELDS)
    assert body == _canonical(dict(pairs), sort_keys=False)
    assert data["body_get.sha256"] == (hashlib.sha256(body).hexdigest() + "\n").encode("ascii")

    # 4. The two-run identity and coupling log, line by line.
    digest = hashlib.sha256(body).hexdigest()
    log = data["two_run_identity.log"].decode("ascii")
    assert log.endswith("\n") and not log.endswith("\n\n")
    lines = log[:-1].split("\n")
    assert len(lines) == 41
    assert tuple(lines[:10]) == LOG_HEADER
    assert re.fullmatch(r"captured_release_version:\d+\.\d+\.\d+", lines[10])
    assert lines[11:32] == [f"check {name}:PASS" for name in CHECKS]
    assert lines[32] == (
        f"two_run_identity:PASS run1=get run2=get_run2 run1_sha256={digest} run2_sha256={digest}"
    )
    observed = dict(pairs)
    for line, name in zip(lines[33:39], FIELDS):
        assert line == (
            f"coupling {name}:PASS source={GOVERNING_SOURCES[name]} "
            f"expected={observed[name]} observed={observed[name]}"
        )
        assert "artifacts/identity/" not in line and "artifacts/math/" not in line
    assert lines[39:] == ["coupling:PASS", "summary:PASS"]

    # 5. Each file's path proof binds its path, size and digest.
    for name, path in files.items():
        proof = update_evidence_index._load_existing_proof(Path(f"{path}.path_proof.txt"))
        assert proof["path"] == f"artifacts/ops/internal_version/{name}"
        assert int(proof["size_bytes"]) == len(data[name])
        assert proof["sha256"] == hashlib.sha256(data[name]).hexdigest()


def test_the_duplicate_checksum_link_stays_deleted() -> None:
    # HDE-CRD-0006 S16: it only pointed at body_get.sha256. A dangling link counts too.
    assert not os.path.lexists(ARTIFACT_DIR / "body_get.json.sha256")
