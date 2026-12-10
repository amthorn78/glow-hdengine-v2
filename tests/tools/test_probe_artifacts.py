"""Owner tests of tools/ops/probe_artifacts.py (HDE-EPIC044 WU-PR-09; acceptance item 5).

The tool writes the six probe artifacts under artifacts/ops/probes/ (Audit EC-17)
from the production factory: --check compares and writes nothing; --write writes
all six only when every check passed. The updater indexes them as the declared
family ``probes``, each with its path proof.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from adapter import probes
from engine.presenter.emitter import emit_public
from tools.ops import probe_artifacts as tool

ROOT = Path(__file__).resolve().parents[2]
CLOSED = {"SAFE_MODE": "1", "ALLOW_NETWORK": "0", "LC_ALL": "C", "LANG": "C", "TZ": "UTC"}
READY = {"emitter": True, "manifest": True, "pack": True, "rails": True, "status": "ok"}
BODIES = {
    "healthz_200": ({"status": "ok"}, "healthz_v2", "200 OK"),
    "readyz_200": (READY, "readyz_v2", "200 OK"),
    "readyz_not_ready_503": ({**READY, "rails": False, "status": "not_ready"}, "readyz_v2", "503 SERVICE UNAVAILABLE"),
}


@pytest.fixture(autouse=True)
def closed_rails(monkeypatch):
    for key, value in CLOSED.items():
        monkeypatch.setenv(key, value)


def test_check_passes_on_the_tracked_artifacts():
    assert tool.run("check") == (0, ["PROBE_ARTIFACTS:PASS"])


def test_two_renders_are_byte_identical_and_pass():
    first, failures_1 = tool.render()
    second, failures_2 = tool.render()
    assert first == second
    assert failures_1 == failures_2 == []
    assert tuple(first) == tool.NAMES


def test_the_tracked_files_are_the_served_bodies_and_headers():
    for stem, (expected, schema_name, status_line) in BODIES.items():
        body = (ROOT / tool.ARTIFACT_DIR / f"{stem}.json").read_bytes()
        assert body == emit_public(expected)
        schema = json.loads((ROOT / "adapter/schemas" / f"{schema_name}.schema.json").read_text(encoding="utf-8"))
        jsonschema.Draft7Validator(schema).validate(json.loads(body))
        headers = (ROOT / tool.ARTIFACT_DIR / f"{stem}.headers.txt").read_text(encoding="ascii").splitlines()
        assert headers == [
            f"HTTP/1.1 {status_line}",
            "Cache-Control: no-store",
            f"Content-Length: {len(body)}",
            "Content-Type: application/json; charset=utf-8",
        ]


def test_a_non_canonical_presenter_fails_and_writes_nothing(monkeypatch, tmp_path):
    real = probes.emit_public
    monkeypatch.setattr(probes, "emit_public", lambda envelope, **kw: real(envelope, **kw)[:-1])
    code, lines = tool.run("write", root=tmp_path)
    assert code == 1 and lines[0].startswith("PROBE_ARTIFACTS:FAIL:")
    assert not any(tmp_path.rglob("*"))


def test_open_rails_are_a_tooling_failure(monkeypatch, tmp_path):
    monkeypatch.setenv("SAFE_MODE", "0")
    assert tool.run("write", root=tmp_path) == (2, ["PROBE_ARTIFACTS:FAIL_TOOLING:closed_rails"])
    assert not any(tmp_path.rglob("*"))


def test_a_symlinked_target_is_refused(tmp_path):
    target = tmp_path / tool.ARTIFACT_DIR / tool.NAMES[0]
    target.parent.mkdir(parents=True)
    (tmp_path / "elsewhere.json").write_text("x\n", encoding="utf-8")
    target.symlink_to(tmp_path / "elsewhere.json")
    code, lines = tool.run("write", root=tmp_path)
    assert code == 2 and lines[0].startswith("PROBE_ARTIFACTS:FAIL_TOOLING:symlinked_target:")
    assert (tmp_path / "elsewhere.json").read_text(encoding="utf-8") == "x\n"


def test_write_then_check_round_trips_in_a_copy(tmp_path):
    assert tool.run("write", root=tmp_path) == (0, ["PROBE_ARTIFACTS:WRITTEN"])
    assert tool.run("check", root=tmp_path) == (0, ["PROBE_ARTIFACTS:PASS"])
    for name in tool.NAMES:
        assert (tmp_path / tool.ARTIFACT_DIR / name).read_bytes() == (ROOT / tool.ARTIFACT_DIR / name).read_bytes()


def test_the_six_files_are_indexed_with_their_path_proofs():
    rows = [json.loads(line) for line in (ROOT / "artifacts/evidence_index.jsonl").read_text(encoding="utf-8").splitlines()]
    probe_rows = {row["artifact_key"]: row for row in rows if str(row.get("artifact_key", "")).startswith("ops.probes.")}
    expected = {f"ops.probes.{name.replace('.', '_')}": f"{tool.ARTIFACT_DIR.as_posix()}/{name}" for name in tool.NAMES}
    # HDE-EPIC044 WU-PR-10: the namespace also holds the one file of the declared
    # ``shutdown`` family, the image SIGTERM proof's log; nothing else.
    from tools.evidence.update_evidence_index import DECLARED_EVIDENCE_FAMILIES

    shutdown = dict(DECLARED_EVIDENCE_FAMILIES["shutdown"])
    assert {key: row["discovered_physical_path"] for key, row in probe_rows.items()} == expected | shutdown
    for path in expected.values():
        proof = (ROOT / f"{path}.path_proof.txt").read_text(encoding="utf-8")
        assert proof.splitlines()[0] == f"path: {path}"


def test_cli_requires_exactly_one_mode():
    with pytest.raises(SystemExit):
        tool.main([])
