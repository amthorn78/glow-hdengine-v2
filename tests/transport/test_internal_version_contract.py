import hashlib
import json
import os
from pathlib import Path

import pytest

from engine.serializer import canon

os.environ.setdefault("DATABASE_URL", "postgresql://example")
os.environ.setdefault("SAFE_MODE", "1")
os.environ.setdefault("ALLOW_NETWORK", "0")
os.environ.setdefault("LC_ALL", "C")
os.environ.setdefault("LANG", "C")
os.environ.setdefault("TZ", "UTC")

from adapter import http_reader
from adapter.http_reader import app
from engine.runtime import identity

pytestmark = pytest.mark.epic020


_REQUIRED_KEYS = [
    "engine_tag",
    "build_commit",
    "invocation_tag",
    "invocation_sha256",
    "emitter_sha256",
    "release_id",
]


def test_internal_version_invariants_and_artifacts(monkeypatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("ENGINE_SERVICE_TOKEN", "must-not-be-required")
    client = app.test_client()
    get_resp1 = client.get("/internal/version")
    head_resp = client.head("/internal/version")
    get_resp2 = client.get("/internal/version")
    cond_resp_inm = client.get("/internal/version", headers={"If-None-Match": "xyz"})
    cond_resp_ims = client.get(
        "/internal/version", headers={"If-Modified-Since": "Wed, 21 Oct 2015 07:28:00 GMT"}
    )

    assert (
        get_resp1.status_code
        == head_resp.status_code
        == get_resp2.status_code
        == cond_resp_inm.status_code
        == cond_resp_ims.status_code
        == 200
    )
    assert "no-store" in get_resp1.headers.get("Cache-Control", "")
    assert "ETag" not in get_resp1.headers
    assert "ETag" not in head_resp.headers
    assert "ETag" not in cond_resp_inm.headers
    assert "ETag" not in cond_resp_ims.headers
    assert head_resp.headers.get("Content-Type") == get_resp1.headers.get("Content-Type") == "application/json; charset=utf-8"
    assert head_resp.headers.get("Content-Length") == str(len(get_resp1.data))
    assert get_resp1.headers.get("Cache-Control") == head_resp.headers.get("Cache-Control")
    assert cond_resp_inm.headers.get("Content-Length") == str(len(get_resp1.data))
    assert cond_resp_ims.headers.get("Content-Length") == str(len(get_resp1.data))
    assert cond_resp_inm.headers.get("Content-Type") == cond_resp_ims.headers.get("Content-Type") == "application/json; charset=utf-8"
    assert cond_resp_inm.headers.get("Cache-Control") == cond_resp_ims.headers.get("Cache-Control") == get_resp1.headers.get("Cache-Control")

    payload1 = json.loads(get_resp1.data.decode("utf-8"))
    payload2 = json.loads(get_resp2.data.decode("utf-8"))
    payload_cond_inm = json.loads(cond_resp_inm.data.decode("utf-8"))
    payload_cond_ims = json.loads(cond_resp_ims.data.decode("utf-8"))
    assert list(payload1.keys()) == _REQUIRED_KEYS
    assert payload1 == payload2 == payload_cond_inm == payload_cond_ims

    invocation = json.loads(Path("artifacts/invocation.json").read_text(encoding="utf-8")).get("invocation", {})
    manifest_bytes = Path("catalog/manifest.json").read_bytes()
    manifest_obj = json.loads(manifest_bytes.decode("utf-8"))
    canonical_manifest_bytes = canon.sercanon(manifest_obj, sort_keys=True)
    expected_release_id = hashlib.sha256(canonical_manifest_bytes).hexdigest()
    # HDE-CRD-0004 S09: the release's own record of its build commit and emitter
    # digest is the packaged manifest; the frozen identity captures are history.
    build_commit = manifest_obj["build_commit"]
    emitter_sha256 = manifest_obj["emitter_sha256"]

    assert payload1["engine_tag"] == identity._STATIC_IDENTITY["engine_tag"]
    assert payload1["build_commit"] == build_commit
    assert payload1["invocation_tag"] == invocation.get("tag")
    assert payload1["invocation_sha256"] == invocation.get("sha256")
    assert payload1["emitter_sha256"] == emitter_sha256
    assert payload1["release_id"] == expected_release_id

    computed_invocation_hash = hashlib.sha256(invocation.get("tag", "").encode("utf-8")).hexdigest()
    assert computed_invocation_hash == payload1["invocation_sha256"]

    digest1 = hashlib.sha256(get_resp1.data).hexdigest()
    digest2 = hashlib.sha256(get_resp2.data).hexdigest()
    assert digest1 == digest2


def test_a_wrong_served_engine_tag_fails(monkeypatch):
    # HDE-CRD-0006 S17: the expected tag comes from the engine's static source, not from a response.
    served = {**identity.identity_admin(), "engine_tag": "wrong@tag"}
    monkeypatch.setattr(http_reader, "_build_internal_version_payload", lambda: served)
    with pytest.raises(AssertionError, match="wrong@tag"):
        test_internal_version_invariants_and_artifacts(monkeypatch)


def test_the_superseded_version_schema_stays_deleted():
    # HDE-CRD-0006 S10: it described a body the route no longer returns; this module pins the real one.
    assert not os.path.lexists("adapter/schemas/version_v1.schema.json")
