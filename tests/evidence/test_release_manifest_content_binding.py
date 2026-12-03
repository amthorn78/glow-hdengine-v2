from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from engine.serializer import canon
from scripts import release_id_recompute
from tools.evidence import generate_epic032_pr01_router_evidence
from tools.evidence import generate_narrative_registry_diff
from tools.evidence import regenerate_identity_closure
from tests.config.helpers import SYNTHETIC_BUILD_COMMIT, SYNTHETIC_EMITTER_SHA256


def _manifest_bytes(path: str, body: bytes) -> bytes:
    return canon.sercanon(
        {
            "build_commit": SYNTHETIC_BUILD_COMMIT,
            "built_at_utc": "2025-12-26T00:00:00Z",
            "emitter_sha256": SYNTHETIC_EMITTER_SHA256,
            "files": [
                {
                    "path": path,
                    "sha256": hashlib.sha256(body).hexdigest(),
                    "size": len(body),
                }
            ],
            "root": "catalog/",
            "version": "1.0.0",
        },
        sort_keys=True,
    )


def test_release_evaluation_rejects_manifest_entries_that_do_not_match_disk(
    tmp_path,
):
    source = tmp_path / "payload.txt"
    source.write_bytes(b"first\n")
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    manifest_path = catalog / "manifest.json"
    manifest_bytes = _manifest_bytes("payload.txt", source.read_bytes())
    manifest_path.write_bytes(manifest_bytes)

    freeze_path = tmp_path / "freeze.json"
    freeze_path.write_bytes(manifest_bytes)
    release_id_path = tmp_path / "release_id.txt"
    release_id_path.write_text(
        hashlib.sha256(manifest_bytes).hexdigest() + "\n",
        encoding="utf-8",
    )

    initial = release_id_recompute._evaluate_state(
        manifest_path=manifest_path,
        freeze_path=freeze_path,
        release_id_path=release_id_path,
    )
    assert initial.problems == []

    source.write_bytes(b"drifted\n")
    drifted = release_id_recompute._evaluate_state(
        manifest_path=manifest_path,
        freeze_path=freeze_path,
        release_id_path=release_id_path,
    )
    assert any(
        problem.startswith("manifest_file_audit:BAD payload.txt")
        for problem in drifted.problems
    )


def test_refresh_manifest_entries_rebinds_hash_and_size(tmp_path):
    source = tmp_path / "payload.txt"
    source.write_bytes(b"current\n")
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    manifest_path = catalog / "manifest.json"
    manifest_path.write_bytes(_manifest_bytes("payload.txt", b"stale\n"))

    release_id_recompute._refresh_manifest_entries(manifest_path)

    payload = json.loads(manifest_path.read_bytes())
    entry = payload["files"][0]
    assert entry["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert entry["size"] == len(source.read_bytes())


def test_committed_release_manifest_entries_match_repository_bytes():
    payload = json.loads(Path("catalog/manifest.json").read_bytes())
    for entry in payload["files"]:
        source = Path(entry["path"])
        body = source.read_bytes()
        assert entry["sha256"] == hashlib.sha256(body).hexdigest()
        assert entry["size"] == len(body)


def test_release_check_mode_validates_outputs_without_writing(
    tmp_path,
    monkeypatch,
):
    source = tmp_path / "payload.txt"
    source.write_bytes(b"stable\n")
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    manifest_path = catalog / "manifest.json"
    manifest_path.write_bytes(_manifest_bytes("payload.txt", source.read_bytes()))

    freeze_path = tmp_path / "freeze.json"
    release_id_path = tmp_path / "release_id.txt"
    snapshot_path = tmp_path / "snapshot.json"
    checksums_path = tmp_path / "checksums.log"
    env_pins_path = tmp_path / "env.txt"
    log_path = tmp_path / "release.log"

    monkeypatch.setattr(release_id_recompute, "require_closed_rails", lambda: None)
    kwargs = {
        "manifest_path": manifest_path,
        "freeze_path": freeze_path,
        "release_id_path": release_id_path,
        "manifest_snapshot_path": snapshot_path,
        "checksums_path": checksums_path,
        "env_pins_path": env_pins_path,
        "log_path": log_path,
    }
    assert release_id_recompute.recompute(**kwargs) == 0

    governed_paths = (
        manifest_path,
        freeze_path,
        freeze_path.with_suffix(freeze_path.suffix + ".sha256"),
        release_id_path,
        release_id_path.with_suffix(release_id_path.suffix + ".sha256"),
        snapshot_path,
        checksums_path,
        env_pins_path,
        log_path,
        log_path.with_suffix(log_path.suffix + ".sha256"),
    )
    before = {path: path.read_bytes() for path in governed_paths}

    assert release_id_recompute.recompute(**kwargs, check=True) == 0
    assert {path: path.read_bytes() for path in governed_paths} == before

    log_path.write_bytes(b"stale\n")
    stale_before = {path: path.read_bytes() for path in governed_paths}
    assert release_id_recompute.recompute(**kwargs, check=True) == 1
    assert {path: path.read_bytes() for path in governed_paths} == stale_before


def test_closure_write_regenerates_env_matrix(monkeypatch):
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(
        regenerate_identity_closure,
        "_run",
        lambda *args, **kwargs: calls.append(args),
    )
    monkeypatch.setattr(
        regenerate_identity_closure,
        "_is_current",
        lambda *args, **kwargs: False,
    )

    regenerate_identity_closure._write_closure()

    env_matrix_call = ("tools/evidence/generate_env_matrix_snapshot.py",)
    assert env_matrix_call in calls
    assert calls.index(env_matrix_call) < calls.index(
        ("tools/evidence/update_evidence_index.py",)
    )


def test_closure_roster_covers_release_dependent_local_derivatives():
    writes = {step.write for step in regenerate_identity_closure.CLOSURE_STEPS}
    checks = {step.check for step in regenerate_identity_closure.CLOSURE_STEPS}
    expected_writes = {
        ("tools/config/generate_config_artifacts.py",),
        ("tools/config/generate_bundles.py",),
        ("tools/evidence/generate_determinism_gate_proofs.py",),
        ("tools/evidence/generate_open_rails_abba_proof.py",),
        ("tools/evidence/generate_a7_transport_proofs.py",),
        ("tools/evidence/generate_v2_mapped_cache_evidence.py",),
        ("tools/evidence/update_evidence_index.py",),
        ("tools/evidence/orientation_demo.py",),
    }
    assert expected_writes <= writes
    for write in expected_writes:
        step = next(item for item in regenerate_identity_closure.CLOSURE_STEPS if item.write == write)
        assert step.check in checks
        assert step.check[-1] in {"--check", "--check-only"}


def test_closure_excludes_frozen_epic032_router_producer():
    producer = "tools/evidence/generate_epic032_pr01_router_evidence.py"
    commands = {
        command
        for step in regenerate_identity_closure.CLOSURE_STEPS
        for command in (step.write, step.check)
    }

    assert all(producer not in command for command in commands)
    assert producer not in Path(
        "tools/evidence/build_release_attestation.py"
    ).read_text(encoding="utf-8")
    frozen = {
        *generate_epic032_pr01_router_evidence.FROZEN_OUTPUTS,
        *generate_narrative_registry_diff.FROZEN_EPIC032_EVIDENCE,
    }
    frozen_with_proofs = frozen | {
        f"{path}.path_proof.txt" for path in frozen
    }
    assert frozen_with_proofs.isdisjoint(
        regenerate_identity_closure.ATTESTATION_GENERATED_OUTPUTS
    )


def test_epic032_router_captures_are_frozen_and_write_refused():
    generate_epic032_pr01_router_evidence._verify_frozen_outputs()

    with pytest.raises(
        SystemExit,
        match="HISTORICAL_EPIC032_ROUTER_WRITE_REFUSED",
    ):
        generate_epic032_pr01_router_evidence.main([])


def test_closure_write_skips_current_producers(monkeypatch):
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(regenerate_identity_closure, "_is_current", lambda *args, **kwargs: True)
    monkeypatch.setattr(regenerate_identity_closure, "_run", lambda *args, **kwargs: calls.append(args))

    regenerate_identity_closure._write_closure()

    assert calls == [
        ("scripts/release_id_recompute.py",),
        ("-c", regenerate_identity_closure.RELEASE_RECOMPUTE_CHECK_PROGRAM),
    ]


def test_closure_never_refreshes_manifest_or_rewrites_identity_source(monkeypatch):
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(regenerate_identity_closure, "_is_current", lambda *args, **kwargs: True)
    monkeypatch.setattr(regenerate_identity_closure, "_run", lambda *args, **kwargs: calls.append(args))

    regenerate_identity_closure._write_closure()

    assert all("--refresh-manifest" not in call for call in calls)
    source = Path("tools/evidence/regenerate_identity_closure.py").read_text(
        encoding="utf-8"
    )
    assert "_CUT_TIME_IDENTITY" not in source
    assert "IDENTITY_SOURCE.write_text" not in source


@pytest.mark.parametrize("isolated", [False, True], ids=["source-tree", "isolated-build"])
def test_full_check_cli_is_retired_and_writes_nothing(monkeypatch, capsys, isolated):
    if isolated:
        monkeypatch.setenv("HDE_ISOLATED_RELEASE_BUILD", "1")
    else:
        monkeypatch.delenv("HDE_ISOLATED_RELEASE_BUILD", raising=False)
    governed = {
        path: Path(path).read_bytes()
        for path in regenerate_identity_closure.RELEASE_RECOMPUTE_OUTPUTS
    }

    with pytest.raises(SystemExit) as exc:
        release_id_recompute.main(["--check"])

    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert err.endswith(
        "error: --check is retired; use --check-manifest-only\n"
    )
    assert {path: Path(path).read_bytes() for path in governed} == governed


def test_full_check_is_not_offered_by_the_help(capsys):
    with pytest.raises(SystemExit) as exc:
        release_id_recompute.main(["--help"])

    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "--check-manifest-only" in out
    assert "--check " not in out
    assert "[--check]" not in out
    assert "derived-output" not in out


def _release_recompute_root(tmp_path: Path) -> Path:
    """A copy-shaped root: this module's file, real packages, synthetic release input."""

    repository = Path(__file__).resolve().parents[2]
    root = tmp_path / "copy"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "release_id_recompute.py").write_bytes(
        (repository / "scripts" / "release_id_recompute.py").read_bytes()
    )
    for package in ("engine", "tools"):
        (root / package).symlink_to(repository / package, target_is_directory=True)
    (root / "payload.txt").write_bytes(b"stable\n")
    (root / "catalog").mkdir()
    (root / "catalog" / "manifest.json").write_bytes(
        _manifest_bytes("payload.txt", b"stable\n")
    )
    return root


def test_closure_release_recompute_check_fails_closed_on_a_stale_output(
    tmp_path, monkeypatch, capfd
):
    root = _release_recompute_root(tmp_path)
    monkeypatch.setattr(regenerate_identity_closure, "ROOT", root)
    for key, value in regenerate_identity_closure.CLOSED_RAILS.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("HDE_ISOLATED_RELEASE_BUILD", "1")
    monkeypatch.chdir(root)
    assert release_id_recompute.main([]) == 0
    outputs = [
        root / path for path in regenerate_identity_closure.RELEASE_RECOMPUTE_OUTPUTS
    ]
    assert all(path.is_file() for path in outputs)

    regenerate_identity_closure._check_release_recompute()

    stale = root / "artifacts/math/release_id_recompute.log"
    stale.write_bytes(b"stale\n")
    before = {path: path.read_bytes() for path in outputs}
    capfd.readouterr()
    with pytest.raises(SystemExit) as exc:
        regenerate_identity_closure._check_release_recompute()

    assert str(exc.value) == (
        "CLOSURE_STEP_FAILED:release_id_recompute.recompute(check=True):1"
    )
    assert "STALE:artifacts/math/release_id_recompute.log" in capfd.readouterr().err
    assert {path: path.read_bytes() for path in outputs} == before
