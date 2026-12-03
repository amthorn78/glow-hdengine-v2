import json
from pathlib import Path

import pytest

from engine.config.registry_loader import (
    ADMITTED_RELEASE_ROSTER,
    ADMITTED_RELEASE_VERSION,
    AdmittedMechanicsBundle,
    DuplicateIdError,
    SchemaValidationError,
    _parse_manifest,
    load_manifest,
)
from tests.config.helpers import SYNTHETIC_BUILD_COMMIT, SYNTHETIC_EMITTER_SHA256, write_canonical

_IDENTITY = {"build_commit": SYNTHETIC_BUILD_COMMIT, "emitter_sha256": SYNTHETIC_EMITTER_SHA256}


def _write_manifest(tmp_path: Path, payload: dict) -> Path:
    catalog_dir = tmp_path / "catalog"
    catalog_dir.mkdir(exist_ok=True)
    manifest_path = catalog_dir / "manifest.json"
    write_canonical(manifest_path, payload)
    return tmp_path


def test_manifest_requires_closed_keys_and_root(tmp_path: Path) -> None:
    payload = {
        "root": "catalog/",
        "version": "1.0.0",
        "built_at_utc": "2025-01-01T00:00:00Z", **_IDENTITY,
        "files": [],
    }
    root = _write_manifest(tmp_path, payload)
    assert load_manifest(root).root == "catalog/"

    payload_extra = dict(payload, extra="x")
    root_extra = _write_manifest(tmp_path, payload_extra)
    with pytest.raises(SchemaValidationError):
        load_manifest(root_extra)

    payload_bad_root = dict(payload, root="bad/")
    root_bad = _write_manifest(tmp_path, payload_bad_root)
    with pytest.raises(SchemaValidationError):
        load_manifest(root_bad)


def test_manifest_requires_sorted_deduped_files(tmp_path: Path) -> None:
    payload = {
        "root": "catalog/",
        "version": "1.0.0",
        "built_at_utc": "2025-01-01T00:00:00Z", **_IDENTITY,
        "files": [
            {"path": "b.json", "sha256": "0" * 64, "size": 1},
            {"path": "a.json", "sha256": "0" * 64, "size": 1},
        ],
    }
    root = _write_manifest(tmp_path, payload)
    with pytest.raises(SchemaValidationError):
        load_manifest(root)

    payload_dup = dict(payload)
    payload_dup["files"] = [{"path": "a.json", "sha256": "0" * 64, "size": 1}, {"path": "a.json", "sha256": "0" * 64, "size": 1}]
    root_dup = _write_manifest(tmp_path, payload_dup)
    with pytest.raises(DuplicateIdError):
        load_manifest(root_dup)


def test_manifest_forbids_self_listing(tmp_path: Path) -> None:
    payload = {
        "root": "catalog/",
        "version": "1.0.0",
        "built_at_utc": "2025-01-01T00:00:00Z", **_IDENTITY,
        "files": [{"path": "catalog/manifest.json", "sha256": "0" * 64, "size": 1}],
    }
    root = _write_manifest(tmp_path, payload)
    with pytest.raises(SchemaValidationError):
        load_manifest(root)


@pytest.mark.parametrize("size", [True, False, 1.0, "1", -1])
def test_manifest_size_has_exact_integer_domain(tmp_path: Path, size: object) -> None:
    payload = {"root": "catalog/", "version": "1.0.0", "built_at_utc": "2025-01-01T00:00:00Z", **_IDENTITY,
               "files": [{"path": "a.json", "sha256": "0" * 64, "size": size}]}
    with pytest.raises(SchemaValidationError, match="size"):
        load_manifest(_write_manifest(tmp_path, payload))


@pytest.mark.parametrize("path", ["../a.json", "/a.json", "a/../b.json", "a//b.json", "a\\b.json"])
def test_manifest_structure_refuses_unsafe_lexical_paths(tmp_path: Path, path: str) -> None:
    payload = {"root": "catalog/", "version": "1.0.0", "built_at_utc": "2025-01-01T00:00:00Z", **_IDENTITY,
               "files": [{"path": path, "sha256": "0" * 64, "size": 1}]}
    with pytest.raises(SchemaValidationError) as error:
        load_manifest(_write_manifest(tmp_path, payload))
    assert error.value.code == "INVALID_MANIFEST_PATH"


@pytest.mark.parametrize("version", [None, "", 1, True, []])
def test_generic_manifest_version_is_a_nonempty_string(tmp_path: Path, version: object) -> None:
    payload = {"root": "catalog/", "version": version, "built_at_utc": "2025-01-01T00:00:00Z", **_IDENTITY, "files": []}
    with pytest.raises(SchemaValidationError) as caught:
        load_manifest(_write_manifest(tmp_path, payload))
    assert caught.value.code == "INVALID_MANIFEST_VERSION"


@pytest.mark.parametrize(
    "timestamp",
    ["", "2025-01-01", "2025-01-01T00:00:00+00:00", "2025-02-29T00:00:00Z", 1],
)
def test_manifest_timestamp_is_an_exact_valid_utc_value(tmp_path: Path, timestamp: object) -> None:
    payload = {"root": "catalog/", "version": "1.0.0", "built_at_utc": timestamp, **_IDENTITY, "files": []}
    with pytest.raises(SchemaValidationError) as caught:
        load_manifest(_write_manifest(tmp_path, payload))
    assert caught.value.code == "INVALID_MANIFEST_TIMESTAMP"


@pytest.mark.parametrize("sha", ["0" * 63, "0" * 65, "A" * 64, "g" * 64, 0, None])
def test_manifest_digest_is_exact_lowercase_sha256(tmp_path: Path, sha: object) -> None:
    payload = {
        "root": "catalog/",
        "version": "1.0.0",
        "built_at_utc": "2025-01-01T00:00:00Z", **_IDENTITY,
        "files": [{"path": "a.json", "sha256": sha, "size": 1}],
    }
    with pytest.raises(SchemaValidationError) as caught:
        load_manifest(_write_manifest(tmp_path, payload))
    assert caught.value.code == "INVALID_MANIFEST"


def test_manifest_entry_keys_are_closed(tmp_path: Path) -> None:
    payload = {
        "root": "catalog/",
        "version": "1.0.0",
        "built_at_utc": "2025-01-01T00:00:00Z", **_IDENTITY,
        "files": [{"path": "a.json", "sha256": "0" * 64, "size": 1, "extra": True}],
    }
    with pytest.raises(SchemaValidationError) as caught:
        load_manifest(_write_manifest(tmp_path, payload))
    assert caught.value.code == "INVALID_MANIFEST"


def test_generic_manifest_shape_does_not_claim_full_release_admission() -> None:
    root = Path(__file__).resolve().parents[2]
    manifest = load_manifest(root)
    assert manifest.version == ADMITTED_RELEASE_VERSION
    assert len(manifest.files) == len(ADMITTED_RELEASE_ROSTER)
    assert all(row.path != "catalog/manifest.json" for row in manifest.files)
    # The generic loader returns the manifest shape only; admission authority
    # stays with load_active_mechanics_bundle.
    assert not isinstance(manifest, AdmittedMechanicsBundle)
    assert not hasattr(manifest, "release_id")


# --- HDE-CRD-0002 WU-PR-05 (S19-F08): a member path with a control character (NUL, CR, LF, TAB, DEL) is
# refused before any message names it (HDE Math Spec §5.4.3 forbids NUL; a refused path must not reach a
# log line) -----------------------------------------------------------------------------------------

_S19_CONTROL_PATHS = ["a\x00b.json", "a\nb.json", "a\rb.json", "a\tb.json", "a\x7fb.json", "catalog/x\n.json"]


def _s19_manifest(path: str) -> dict:
    return {
        "root": "catalog/",
        "version": "1.3.0",
        "built_at_utc": "2026-08-24T18:04:49Z", **_IDENTITY,
        "files": [{"path": path, "sha256": "zz", "size": 0}],
    }


@pytest.mark.parametrize("path", _S19_CONTROL_PATHS, ids=repr)
def test_s19_loader_refuses_a_member_path_with_a_control_character(path):
    with pytest.raises(SchemaValidationError) as caught:
        _parse_manifest(_s19_manifest(path))
    assert caught.value.code == "INVALID_MANIFEST_PATH"
    assert "\n" not in str(caught.value) and "\r" not in str(caught.value)


def test_s19_loader_still_names_a_printable_path_in_its_message():
    with pytest.raises(SchemaValidationError) as caught:
        _parse_manifest(_s19_manifest("catalog/a b.json"))
    assert caught.value.code == "INVALID_MANIFEST"
    assert "catalog/a b.json" in str(caught.value)


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("build_commit", "9479d28", "INVALID_MANIFEST_BUILD_COMMIT"),
        ("build_commit", "A" * 40, "INVALID_MANIFEST_BUILD_COMMIT"),
        ("build_commit", 7, "INVALID_MANIFEST_BUILD_COMMIT"),
        ("emitter_sha256", "c" * 63, "INVALID_MANIFEST_EMITTER_SHA256"),
        ("emitter_sha256", "C" * 64, "INVALID_MANIFEST_EMITTER_SHA256"),
    ],
)
def test_manifest_refuses_a_malformed_build_commit_or_emitter_digest(
    tmp_path: Path, field: str, value: object, code: str
) -> None:
    # HDE-CRD-0004 S09 (IF-3): admission accepts the two identity fields only in their exact form.
    payload = {
        "root": "catalog/",
        "version": "1.0.0",
        "built_at_utc": "2025-01-01T00:00:00Z", **_IDENTITY,
        "files": [],
    }
    with pytest.raises(SchemaValidationError) as refused:
        load_manifest(_write_manifest(tmp_path, dict(payload, **{field: value})))
    assert refused.value.code == code
    for missing in ("build_commit", "emitter_sha256"):
        partial = {key: item for key, item in payload.items() if key != missing}
        with pytest.raises(SchemaValidationError) as refused:
            load_manifest(_write_manifest(tmp_path, partial))
        assert refused.value.code == "INVALID_MANIFEST_KEYS"
