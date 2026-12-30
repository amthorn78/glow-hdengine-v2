import hashlib
import json
import os
from pathlib import Path

from engine.serializer import canon
from scripts.release_id_recompute import recompute


def _set_closed_rails_env(monkeypatch) -> None:
    pins = {
        "SAFE_MODE": "1",
        "ALLOW_NETWORK": "0",
        "LC_ALL": "C",
        "LANG": "C",
        "TZ": "UTC",
    }
    for key, value in pins.items():
        monkeypatch.setenv(key, value)


def _compute_manifest_digest(manifest_path: Path) -> tuple[bytes, str]:
    manifest_obj = json.loads(manifest_path.read_text(encoding="utf-8"))
    canonical_bytes = canon.sercanon(manifest_obj, sort_keys=True)
    return canonical_bytes, hashlib.sha256(canonical_bytes).hexdigest()


def test_recompute_rewrites_and_succeeds_after_fix(tmp_path, monkeypatch):
    _set_closed_rails_env(monkeypatch)
    manifest_path = Path("catalog/manifest.json")

    # Prepare stale artifacts in an isolated temp workspace.
    release_id_path = tmp_path / "release_id.txt"
    freeze_path = tmp_path / "freeze_pack_manifest.json"
    manifest_snapshot_path = tmp_path / "manifest_snapshot.json"
    checksums_path = tmp_path / "checksums_audit.log"
    env_pins_path = tmp_path / "env_pins.txt"
    log_path = tmp_path / "release_id_recompute.log"

    release_id_path.write_text("0" * 64 + "\n", encoding="utf-8")
    freeze_path.write_text("stale-freeze", encoding="utf-8")

    canonical_bytes, expected_release_id = _compute_manifest_digest(manifest_path)

    # --check should fail closed and preserve stale artifacts.
    exit_code_check = recompute(
        manifest_path=manifest_path,
        freeze_path=freeze_path,
        release_id_path=release_id_path,
        manifest_snapshot_path=manifest_snapshot_path,
        checksums_path=checksums_path,
        env_pins_path=env_pins_path,
        log_path=log_path,
        check=True,
    )
    assert exit_code_check == 1
    assert freeze_path.read_text(encoding="utf-8") == "stale-freeze"
    assert release_id_path.read_text(encoding="utf-8").strip() == "0" * 64
    assert not manifest_snapshot_path.exists()
    assert not checksums_path.exists()

    # Non-check run should rewrite artifacts and exit success in the same invocation.
    exit_code_write = recompute(
        manifest_path=manifest_path,
        freeze_path=freeze_path,
        release_id_path=release_id_path,
        manifest_snapshot_path=manifest_snapshot_path,
        checksums_path=checksums_path,
        env_pins_path=env_pins_path,
        log_path=log_path,
        check=False,
    )
    assert exit_code_write == 0
    assert freeze_path.read_bytes() == canonical_bytes
    assert release_id_path.read_text(encoding="utf-8").strip() == expected_release_id
    for required_path in (
        manifest_snapshot_path,
        checksums_path,
        env_pins_path,
        log_path,
    ):
        assert required_path.is_file()
        assert required_path.stat().st_size > 0

    # A follow-up --check run should now be clean.
    exit_code_clean_check = recompute(
        manifest_path=manifest_path,
        freeze_path=freeze_path,
        release_id_path=release_id_path,
        manifest_snapshot_path=manifest_snapshot_path,
        checksums_path=checksums_path,
        env_pins_path=env_pins_path,
        log_path=log_path,
        check=True,
    )
    assert exit_code_clean_check == 0


def test_tracked_env_pins_equals_the_writer_output():
    """HDE-EPIC044 WU-PR-08: the tracked capture is the writer's own bytes.

    The attestation accepts a rewritten capture in its isolated copy without
    comparing it with the tracked file, so this owner test is the check that the
    tracked artifacts/proofs/env_pins.txt is current with _env_pins_bytes().
    """
    from scripts import release_id_recompute as writer

    assert Path("artifacts/proofs/env_pins.txt").read_bytes() == writer._env_pins_bytes()


def test_the_unused_wrapper_stays_deleted():
    # HDE-CRD-0006 S15: it wrote tracked files under artifacts/math/ and nothing called it.
    assert not os.path.lexists("scripts/release_id_tools.py")
