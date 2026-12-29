import hashlib
import json
from pathlib import Path

import pytest

from tools.evidence import generate_evidence_index_snapshot as snapshot


def _set_closed_rails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("LANG", "C")
    monkeypatch.setenv("TZ", "UTC")
    monkeypatch.setenv("SAFE_MODE", "1")
    monkeypatch.setenv("ALLOW_NETWORK", "0")


def _write_human_index(path: Path, artifact_key: str) -> None:
    payload = [{"artifact_key": artifact_key, "discovered_physical_path": "artifacts/demo.txt"}]
    path.write_text(json.dumps(payload), encoding="utf-8")


def _write_mirror(path: Path, lines: list[str]) -> None:
    path.write_text("".join(lines), encoding="utf-8")


def _sha256_path(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_snapshot(path: Path, *, human_sha: str, mirror_sha: str, generated_at: str, parity: bool) -> None:
    payload = {
        "generated_at_utc": generated_at,
        "inputs": {
            "human_index_path": snapshot.HUMAN_INDEX_REL,
            "human_index_sha256": human_sha,
            "machine_mirror_path": snapshot.MIRROR_REL,
            "machine_mirror_sha256": mirror_sha,
        },
        "parity": {"artifact_keys_match": parity},
        "schema_version": "1",
    }
    path.write_bytes(snapshot._render_snapshot(payload))


@pytest.fixture
def repo_tmp_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # Root both the snapshot tool and the updater's path-proof writer at
    # tmp_path so no file is created inside the repository tree.
    monkeypatch.setattr(snapshot, "ROOT", tmp_path)
    monkeypatch.setattr(snapshot.update_evidence_index, "ROOT", tmp_path)
    return tmp_path


def test_snapshot_pass(repo_tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _set_closed_rails(monkeypatch)
    human_path = repo_tmp_path / "INDEX.json"
    mirror_path = repo_tmp_path / "evidence_index.jsonl"
    snapshot_path = repo_tmp_path / "snapshot.json"

    _write_human_index(human_path, "alpha")
    _write_mirror(mirror_path, [json.dumps({"artifact_key": "alpha"}) + "\n"])

    inputs = snapshot.Inputs(human_path=human_path, mirror_path=mirror_path, snapshot_path=snapshot_path)
    status, exit_code = snapshot.run_snapshot(inputs, check_only=False)
    output = capsys.readouterr().out

    assert "STATUS: PASS" in output
    assert status == "STATUS: PASS"
    assert exit_code == 0


def test_snapshot_non_object_mirror_line(
    repo_tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _set_closed_rails(monkeypatch)
    human_path = repo_tmp_path / "INDEX.json"
    mirror_path = repo_tmp_path / "evidence_index.jsonl"
    snapshot_path = repo_tmp_path / "snapshot.json"

    _write_human_index(human_path, "alpha")
    _write_mirror(mirror_path, ["[]\n"])

    _write_snapshot(
        snapshot_path,
        human_sha=_sha256_path(human_path),
        mirror_sha=_sha256_path(mirror_path),
        generated_at="2026-01-16T00:00:00Z",
        parity=False,
    )
    snapshot._write_path_proof(snapshot_path, produced_at="2026-01-16T00:00:00Z")

    inputs = snapshot.Inputs(human_path=human_path, mirror_path=mirror_path, snapshot_path=snapshot_path)
    status, exit_code = snapshot.run_snapshot(inputs, check_only=True)
    output = capsys.readouterr().out

    assert "STATUS: FAIL_BEHAVIOR" in output
    assert "Traceback" not in output
    assert status.startswith("STATUS: FAIL_BEHAVIOR")
    assert exit_code != 0


def test_snapshot_invalid_generated_at(
    repo_tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _set_closed_rails(monkeypatch)
    human_path = repo_tmp_path / "INDEX.json"
    mirror_path = repo_tmp_path / "evidence_index.jsonl"
    snapshot_path = repo_tmp_path / "snapshot.json"

    _write_human_index(human_path, "alpha")
    _write_mirror(mirror_path, [json.dumps({"artifact_key": "alpha"}) + "\n"])

    _write_snapshot(
        snapshot_path,
        human_sha=_sha256_path(human_path),
        mirror_sha=_sha256_path(mirror_path),
        generated_at="2026-99-99",
        parity=True,
    )
    # The proof writer does not certify a snapshot whose generation time is not one.
    with pytest.raises(SystemExit, match="PRODUCTION_TIME_INVALID_TIME"):
        snapshot._write_path_proof(snapshot_path, produced_at="2026-01-16T00:00:00Z")
    data = snapshot_path.read_bytes()
    Path(f"{snapshot_path}.path_proof.txt").write_text(
        f"path: snapshot.json\nsize_bytes: {len(data)}\nsha256: {hashlib.sha256(data).hexdigest()}\n"
        "mtime_utc: 2026-01-16T00:00:00Z\nproduced_at_utc: 2026-01-16T00:00:00Z\n",
        encoding="utf-8",
    )

    inputs = snapshot.Inputs(human_path=human_path, mirror_path=mirror_path, snapshot_path=snapshot_path)
    status, exit_code = snapshot.run_snapshot(inputs, check_only=True)
    output = capsys.readouterr().out

    assert "STATUS: FAIL_BEHAVIOR" in output
    assert "GENERATED_AT_FORMAT" in output
    assert "Traceback" not in output
    assert status.startswith("STATUS: FAIL_BEHAVIOR")
    assert exit_code != 0


@pytest.mark.parametrize(("change", "issue"), [
    ("key", "INPUT_SHA_HUMAN"), ("hash", "INPUT_SHA_MIRROR"), ("no_snapshot", "missing_snapshot"),
    ("no_proof", "MISSING_PROOF"), ("wrong_proof", "PATH_PROOF"),
])
def test_a_snapshot_that_is_not_current_is_refused_until_it_is_regenerated(
    repo_tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str, issue: str
) -> None:
    # HDE-CRD-0006 S07.
    _set_closed_rails(monkeypatch)
    human_path, mirror_path = repo_tmp_path / "INDEX.json", repo_tmp_path / "evidence_index.jsonl"
    snapshot_path = repo_tmp_path / "snapshot.json"
    proof_path = Path(f"{snapshot_path}.path_proof.txt")
    inputs = snapshot.Inputs(human_path=human_path, mirror_path=mirror_path, snapshot_path=snapshot_path)
    _write_human_index(human_path, "alpha")
    _write_mirror(mirror_path, [json.dumps({"artifact_key": "alpha", "sha256": "1"}) + "\n"])
    assert snapshot.run_snapshot(inputs, check_only=False)[1] == 0
    if change == "key":
        _write_human_index(human_path, "beta")
        _write_mirror(mirror_path, [json.dumps({"artifact_key": "beta", "sha256": "1"}) + "\n"])
    elif change == "hash":
        _write_mirror(mirror_path, [json.dumps({"artifact_key": "alpha", "sha256": "2"}) + "\n"])
    elif change == "no_snapshot":
        snapshot_path.unlink()
    elif change == "no_proof":
        proof_path.unlink()
    else:
        proof_path.write_text(proof_path.read_text(encoding="utf-8").replace("sha256: ", "sha256: 0"), encoding="utf-8")
    status, exit_code = snapshot.run_snapshot(inputs, check_only=True)
    assert exit_code != 0 and issue in status
    assert snapshot.run_snapshot(inputs, check_only=False)[1] == 0
    assert snapshot.run_snapshot(inputs, check_only=True) == ("STATUS: PASS", 0)
