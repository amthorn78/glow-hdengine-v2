import ast
import hashlib
import json
from pathlib import Path

import pytest

from engine.runtime.identity import (
    _initialize_identity_for_tests,
    _manifest_release_id_from_bytes,
    identity_admin,
    identity_meta,
)
from engine.categories.registry import FROZEN_MAGIC10_ORDER
from engine.serializer import canon
from engine.runtime.public import emit_reader_public_envelope
from engine.cli.main import _engine_identity

FIELDS = ["engine_tag","build_commit","invocation_tag","invocation_sha256","emitter_sha256","release_id"]

def test_identity_shapes_and_reader_cli_shared_identity():
    admin = identity_admin()
    assert list(admin) == FIELDS
    assert set(identity_meta()) == {"engine_tag","invocation_tag","release_id"}
    assert _engine_identity() == (admin["engine_tag"], admin["release_id"], admin["invocation_tag"])
    body, payload = emit_reader_public_envelope(eligible=True, harmony_band="Open")
    assert payload["meta"] == {"engine_tag": admin["engine_tag"], "invocation_tag": admin["invocation_tag"]}
    assert payload["release_id"] == admin["release_id"]
    assert payload["categories"] == [{"id": "harmony", "band": "Open"}]
    assert body.endswith(b"\n")
    ineligible_body, ineligible = emit_reader_public_envelope(eligible=False)
    assert ineligible["categories"] == [] and ineligible["release_id"] == admin["release_id"]
    assert ineligible_body.endswith(b"\n")


def test_reader_v2_public_envelope_carries_the_same_runtime_identity():
    """PF10 §2.23: Reader v2 carries identity_meta()'s identity and the ordered full Magic-10."""
    admin = identity_admin()
    pairs = [(category_id, "Open") for category_id in FROZEN_MAGIC10_ORDER]
    body, payload = emit_reader_public_envelope(eligible=True, reader_version="v2", categories=pairs)
    assert payload["reader_version"] == "v2"
    assert payload["meta"] == {"engine_tag": admin["engine_tag"], "invocation_tag": admin["invocation_tag"]}
    assert payload["release_id"] == admin["release_id"]
    assert [item["id"] for item in payload["categories"]] == list(FROZEN_MAGIC10_ORDER)
    assert len(payload["categories"]) == 10
    assert body.endswith(b"\n")
    ineligible_body, ineligible = emit_reader_public_envelope(eligible=False, reader_version="v2")
    assert ineligible["reader_version"] == "v2" and ineligible["categories"] == []
    assert ineligible["release_id"] == admin["release_id"]
    assert ineligible_body.endswith(b"\n")
    with pytest.raises(ValueError):
        emit_reader_public_envelope(eligible=True, reader_version="v2")
    with pytest.raises(ValueError):
        emit_reader_public_envelope(eligible=True, reader_version="v3", harmony_band="Open")


def test_release_identity_is_derived_from_the_packaged_manifest():
    manifest_path = Path("catalog/manifest.json")
    raw = manifest_path.read_bytes()
    payload = json.loads(raw.decode("utf-8"))
    canonical = canon.sercanon(payload, sort_keys=True)

    assert raw == canonical
    assert identity_admin()["release_id"] == hashlib.sha256(canonical).hexdigest()
    source = Path("engine/runtime/identity.py").read_text(encoding="utf-8")
    assert "_CUT_TIME_IDENTITY" not in source
    assert "artifacts/math/release_id.txt" not in source


def test_runtime_manifest_identity_rejects_canonical_contract_mutations():
    payload = json.loads(Path("catalog/manifest.json").read_bytes())
    payload["unknown"] = True
    with pytest.raises(ValueError, match="release_manifest_contract_invalid"):
        _manifest_release_id_from_bytes(canon.sercanon(payload, sort_keys=True))

    payload.pop("unknown")
    payload["files"][0]["path"] = "catalog/manifest.json"
    with pytest.raises(ValueError, match="release_manifest_contract_invalid"):
        _manifest_release_id_from_bytes(canon.sercanon(payload, sort_keys=True))

    payload = json.loads(Path("catalog/manifest.json").read_bytes())
    payload["version"] = "01.0.0"
    with pytest.raises(ValueError, match="release_manifest_contract_invalid"):
        _manifest_release_id_from_bytes(canon.sercanon(payload, sort_keys=True))

    payload["version"] = "1.0.0"
    payload["built_at_utc"] = "2026-02-30T00:00:00Z"
    with pytest.raises(ValueError, match="release_manifest_contract_invalid"):
        _manifest_release_id_from_bytes(canon.sercanon(payload, sort_keys=True))

    raw = Path("catalog/manifest.json").read_bytes().replace(b'{"', b'{ "', 1)
    with pytest.raises(ValueError, match="release_manifest_not_canonical"):
        _manifest_release_id_from_bytes(raw)

def test_identity_rejects_missing_extra_and_conflicting_reinit():
    admin = identity_admin()
    assert _initialize_identity_for_tests(admin) == _initialize_identity_for_tests(dict(admin))
    missing = dict(admin); missing.pop("release_id")
    with pytest.raises(ValueError): _initialize_identity_for_tests(missing)
    extra = dict(admin); extra["extra"] = "x"
    with pytest.raises(ValueError): _initialize_identity_for_tests(extra)
    changed = dict(admin); changed["release_id"] = "a"*64
    with pytest.raises(RuntimeError): _initialize_identity_for_tests(changed)

def test_runtime_identity_paths_do_not_read_artifacts_or_identity_env():
    files = [Path("adapter/http_reader.py"), Path("engine/cli/main.py"), Path("engine/http/compat_handler.py")]
    banned_paths = ["service_identity.json", "artifacts/invocation.json", "artifacts/math/release_id.txt", "emitter_sha256.txt"]
    banned_env = ["ENGINE_TAG", "BUILD_COMMIT", "PRODUCT_INVOCATION_TAG", "EMITTER_SHA256"]
    for path in files:
        text = path.read_text(encoding="utf-8")
        for token in banned_paths:
            assert token not in text
        for token in banned_env:
            assert token not in text


def test_reader_injected_emitter_receives_identity_kwargs(tmp_path, monkeypatch):
    from flask import Flask
    import adapter.http_reader as http_reader
    from adapter.http_reader import get_reader_bp
    from tests.support.pr04_fixtures import GATES_A, GATES_B, UUID_A, UUID_B, build_bundle, build_pack, complete_chart, inject_seams

    bundle = build_bundle(tmp_path / "bundle")
    inject_seams(monkeypatch, bundle, build_pack(tmp_path / "pack"))
    a_path = tmp_path / "a.json"
    b_path = tmp_path / "b.json"
    a_path.write_text(json.dumps(complete_chart(UUID_A, GATES_A)), encoding="utf-8")
    b_path.write_text(json.dumps(complete_chart(UUID_B, GATES_B)), encoding="utf-8")
    seen = {}

    def injected(a, b, *, engine_tag, invocation_tag, release_id, eligible, harmony_band):
        seen.update({"engine_tag": engine_tag, "invocation_tag": invocation_tag, "release_id": release_id, "eligible": eligible, "harmony_band": harmony_band})
        return b'{"ok":true}\n'

    monkeypatch.setattr(http_reader, "ALLOWED_ROOT", tmp_path.resolve())
    app = Flask(__name__)
    app.register_blueprint(get_reader_bp(emit_fn=injected))
    monkeypatch.setenv("APP_ENV", "dev")
    resp = app.test_client().get(f"/reader?v=1&a={a_path}&b={b_path}&a_tz=UTC&b_tz=UTC")
    assert resp.status_code == 200
    meta = identity_meta()
    assert (seen["engine_tag"], seen["invocation_tag"]) == (meta["engine_tag"], meta["invocation_tag"])
    # An eligible pair carries the admitted bundle's release identity, which the
    # runtime identity equals under real admission and differs from only for the
    # isolated synthetic fixture release.
    assert seen["release_id"] == bundle.release_id
    assert seen["eligible"] is True and seen["harmony_band"] in {"Cool", "Open", "Warm", "Glow"}


def test_build_commit_and_emitter_digest_are_the_packaged_manifests_and_malformed_values_refuse():
    # HDE-CRD-0004 S09 (IF-2): both fields come from the packaged manifest, once at import.
    raw = Path("catalog/manifest.json").read_bytes()
    payload = json.loads(raw)
    admin = identity_admin()
    assert admin["build_commit"] == payload["build_commit"]
    assert admin["emitter_sha256"] == payload["emitter_sha256"]
    assert list(admin) == FIELDS
    source = Path("engine/runtime/identity.py").read_text(encoding="utf-8")
    assert "9479d28" not in source
    assert "c828effe" not in source

    for value in ("9479d28", "A" * 40, "g" * 40, "0" * 41, 7):
        mutated = dict(payload, build_commit=value)
        with pytest.raises(ValueError, match="release_manifest_build_commit_invalid"):
            _manifest_release_id_from_bytes(canon.sercanon(mutated, sort_keys=True))
    for value in ("c" * 63, "C" * 64, None):
        mutated = dict(payload, emitter_sha256=value)
        with pytest.raises(ValueError, match="release_manifest_emitter_sha256_invalid"):
            _manifest_release_id_from_bytes(canon.sercanon(mutated, sort_keys=True))
    for field in ("build_commit", "emitter_sha256"):
        missing = {key: value for key, value in payload.items() if key != field}
        with pytest.raises(ValueError, match="release_manifest_contract_invalid"):
            _manifest_release_id_from_bytes(canon.sercanon(missing, sort_keys=True))

    with pytest.raises(ValueError, match="identity_invalid_build_commit"):
        _initialize_identity_for_tests(dict(admin, build_commit="9479d28"))
