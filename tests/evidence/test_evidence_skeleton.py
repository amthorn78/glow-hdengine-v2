from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
from pathlib import Path

import pytest

from tools.evidence import update_evidence_index


def _set_clock(monkeypatch, *instants: str) -> list[str]:
    """Control the capture clock; the returned list holds each reading taken."""
    readings: list[str] = []

    def now() -> str:
        readings.append(instants[min(len(readings), len(instants) - 1)])
        return readings[-1]

    monkeypatch.setattr(update_evidence_index, "_utc_now", now)
    return readings


def test_refresh_path_proof_supports_staged_missing_artifact(tmp_path, monkeypatch):
    monkeypatch.setattr(update_evidence_index, "ROOT", tmp_path)
    _set_clock(monkeypatch, "2026-08-17T00:00:00Z")
    view = update_evidence_index._StagedView(tmp_path)
    monkeypatch.setattr(update_evidence_index, "_STAGED_VIEW", view)
    artifact = tmp_path / "generated" / "sentinel.sha256"
    artifact_bytes = b"abc  generated/source.json\n"
    view.stage_bytes(artifact, artifact_bytes)

    update_evidence_index._refresh_path_proof(artifact, check=False)

    proof_path = tmp_path / "generated/sentinel.sha256.path_proof.txt"
    assert not artifact.exists()
    assert proof_path in view.changes
    proof = update_evidence_index._load_existing_proof(proof_path)
    assert proof["path"] == "generated/sentinel.sha256"
    assert proof["sha256"] == hashlib.sha256(artifact_bytes).hexdigest()
    assert proof["size_bytes"] == str(len(artifact_bytes))
    assert proof["mtime_utc"] == "2026-08-17T00:00:00Z"


def test_staged_deletion_is_absent_and_unreadable(tmp_path):
    artifact = tmp_path / "removed.txt"
    artifact.write_bytes(b"stale disk bytes\n")
    view = update_evidence_index._StagedView(tmp_path)
    view.stage_deletion(artifact)

    assert not view.exists(artifact)
    with pytest.raises(FileNotFoundError, match="staged deletion has no bytes"):
        view.read_bytes(artifact)


def test_path_proof_validation_is_independent_of_clone_mtime(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(update_evidence_index, "ROOT", tmp_path)
    artifact = tmp_path / "artifact.log"
    artifact.write_bytes(b"bound bytes\n")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    kwargs = {
        "rel": "artifact.log",
        "sha256": digest,
        "size_bytes": artifact.stat().st_size,
        "mtime_utc": "2026-07-23T00:00:00Z",
        "produced_at": "2026-07-23T00:00:01Z",
        "default_produced_at": "2026-07-23T00:00:01Z",
        "stat_mtime": artifact.stat().st_mtime,
    }
    update_evidence_index._write_path_proof(check=False, **kwargs)
    proof = tmp_path / "artifact.log.path_proof.txt"
    original = proof.read_bytes()

    os.utime(artifact, (1, 1))
    clone_kwargs = {**kwargs, "stat_mtime": artifact.stat().st_mtime}
    update_evidence_index._write_path_proof(check=True, **clone_kwargs)
    update_evidence_index._write_path_proof(check=False, **clone_kwargs)
    assert proof.read_bytes() == original


def test_unchanged_legacy_proof_is_not_retimestamped(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(update_evidence_index, "ROOT", tmp_path)
    rel = "artifacts/proofs/success_get.txt"
    artifact = tmp_path / rel
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b"bound bytes\n")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    kwargs = {
        "rel": rel,
        "sha256": digest,
        "size_bytes": artifact.stat().st_size,
        "mtime_utc": "2026-07-23T00:00:00Z",
        "produced_at": "2026-07-23T00:00:01Z",
        "default_produced_at": "2026-07-23T00:00:01Z",
        "stat_mtime": artifact.stat().st_mtime,
    }
    update_evidence_index._write_path_proof(check=False, **kwargs)
    proof = tmp_path / f"{rel}.path_proof.txt"
    original = proof.read_bytes()

    update_evidence_index._write_path_proof(
        check=False,
        **{
            **kwargs,
            "default_produced_at": "2099-01-01T00:00:00Z",
            "stat_mtime": 4_070_908_800.0,
        },
    )
    assert proof.read_bytes() == original


def test_explicit_produced_at_change_rewrites_unchanged_proof(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(update_evidence_index, "ROOT", tmp_path)
    artifact = tmp_path / "current-live-proof.json"
    artifact.write_bytes(b"bound bytes\n")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    common = {
        "rel": "current-live-proof.json",
        "sha256": digest,
        "size_bytes": artifact.stat().st_size,
        "default_produced_at": "2026-07-14T00:00:00Z",
        "stat_mtime": artifact.stat().st_mtime,
    }
    update_evidence_index._write_path_proof(
        check=False,
        mtime_utc="2026-07-14T00:00:01Z",
        produced_at="2026-07-14T00:00:00Z",
        **common,
    )

    update_evidence_index._write_path_proof(
        check=False,
        mtime_utc="2026-07-27T23:38:13Z",
        produced_at="2026-07-27T23:38:12Z",
        **common,
    )

    proof = update_evidence_index._load_existing_proof(
        tmp_path / "current-live-proof.json.path_proof.txt"
    )
    assert proof["sha256"] == digest
    assert proof["produced_at_utc"] == "2026-07-27T23:38:12Z"
    assert proof["mtime_utc"] == "2026-07-27T23:38:13Z"


@pytest.mark.parametrize(
    "rel",
    sorted(update_evidence_index.EPIC021_CURRENT_ARTIFACT_RELS),
)
def test_epic021_byte_changes_refresh_proof_chronology(
    tmp_path,
    monkeypatch,
    rel,
):
    monkeypatch.setattr(update_evidence_index, "ROOT", tmp_path)
    old_bytes = b"historical bytes\n"
    new_bytes = b"fresh current-state bytes\n"
    artifact = tmp_path / rel
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(new_bytes)
    proof_path = tmp_path / f"{rel}.path_proof.txt"
    proof_path.write_text(
        "\n".join(
            (
                f"path: {rel}",
                f"size_bytes: {len(old_bytes)}",
                f"sha256: {hashlib.sha256(old_bytes).hexdigest()}",
                "mtime_utc: 2026-08-17T00:00:00Z",
                "produced_at_utc: 2026-08-17T00:00:00Z",
                "",
            )
        ),
        encoding="utf-8",
    )
    kwargs = {
        "rel": rel,
        "sha256": hashlib.sha256(new_bytes).hexdigest(),
        "size_bytes": len(new_bytes),
        "mtime_utc": None,
        "produced_at": None,
        "default_produced_at": "2026-08-17T00:00:00Z",
        "stat_mtime": _dt.datetime(
            2026, 8, 18, tzinfo=_dt.timezone.utc
        ).timestamp(),
    }
    # The capture clock is the source of a new binding's time, never the default.
    _set_clock(monkeypatch, "2026-08-18T00:00:00Z")

    _, produced_at = update_evidence_index._write_path_proof(
        check=False,
        **kwargs,
    )
    proof = update_evidence_index._load_existing_proof(proof_path)
    assert produced_at == "2026-08-18T00:00:00Z"
    assert proof["sha256"] == hashlib.sha256(new_bytes).hexdigest()
    assert proof["produced_at_utc"] == proof["mtime_utc"]

    corrected = proof_path.read_bytes()
    update_evidence_index._write_path_proof(check=True, **kwargs)
    update_evidence_index._write_path_proof(
        check=False,
        **{
            **kwargs,
            "default_produced_at": "2099-01-01T00:00:00Z",
            "stat_mtime": _dt.datetime(
                2099, 1, 1, tzinfo=_dt.timezone.utc
            ).timestamp(),
        },
    )
    assert proof_path.read_bytes() == corrected


@pytest.mark.parametrize(
    ("rel", "old_bytes", "new_bytes"),
    [
        (rel, old_bytes, new_bytes)
        for rel in (
            "audit/docdeltas/hde-epic039_doc_deltas.md",
            "audit/qa/hde-epic039/00_meta/doc_deltas.md",
        )
        for old_bytes, new_bytes in (
            (b"old bytes\n", b"new bytes\n"),
            (b"old bytes\n", b"new bytes with a different size\n"),
        )
    ],
)
def test_epic039_doc_delta_byte_changes_refresh_chronology(
    tmp_path,
    monkeypatch,
    rel,
    old_bytes,
    new_bytes,
):
    monkeypatch.setattr(update_evidence_index, "ROOT", tmp_path)
    artifact = tmp_path / rel
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(new_bytes)
    digest = hashlib.sha256(new_bytes).hexdigest()
    proof_path = tmp_path / f"{rel}.path_proof.txt"
    proof_path.write_text(
        "\n".join(
            (
                f"path: {rel}",
                f"size_bytes: {len(old_bytes)}",
                f"sha256: {hashlib.sha256(old_bytes).hexdigest()}",
                "mtime_utc: 2026-08-17T00:00:00Z",
                "produced_at_utc: 2026-08-17T00:00:00Z",
                "",
            )
        ),
        encoding="utf-8",
    )
    original = proof_path.read_bytes()
    kwargs = {
        "rel": rel,
        "sha256": digest,
        "size_bytes": len(new_bytes),
        "mtime_utc": None,
        "produced_at": None,
        "default_produced_at": "2026-08-17T00:00:00Z",
        "stat_mtime": _dt.datetime(
            2026, 8, 18, tzinfo=_dt.timezone.utc
        ).timestamp(),
    }
    # The capture clock is the source of a new binding's time, never the default.
    _set_clock(monkeypatch, "2026-08-18T00:00:00Z")

    with pytest.raises(SystemExit, match="PROOF_(SHA|SIZE)"):
        update_evidence_index._write_path_proof(check=True, **kwargs)
    assert proof_path.read_bytes() == original

    _, produced_at = update_evidence_index._write_path_proof(check=False, **kwargs)
    proof = update_evidence_index._load_existing_proof(proof_path)
    assert produced_at == "2026-08-18T00:00:00Z"
    assert proof["sha256"] == digest
    assert proof["size_bytes"] == str(len(new_bytes))
    assert proof["produced_at_utc"] == proof["mtime_utc"]
    corrected = proof_path.read_bytes()

    update_evidence_index._write_path_proof(check=True, **kwargs)
    update_evidence_index._write_path_proof(check=False, **kwargs)
    assert proof_path.read_bytes() == corrected

    # Clone-local mtimes never re-timestamp unchanged protected bytes.
    update_evidence_index._write_path_proof(
        check=False,
        **{
            **kwargs,
            "default_produced_at": "2099-01-01T00:00:00Z",
            "stat_mtime": _dt.datetime(
                2099, 1, 1, tzinfo=_dt.timezone.utc
            ).timestamp(),
        },
    )
    assert proof_path.read_bytes() == corrected


def test_render_mirror_refreshes_changed_epic039_chronology_without_explicit_timestamp(
    tmp_path,
    monkeypatch,
):
    rel = "audit/docdeltas/hde-epic039_doc_deltas.md"
    monkeypatch.setattr(update_evidence_index, "ROOT", tmp_path)
    monkeypatch.setattr(
        update_evidence_index,
        "MIRROR_PATH",
        tmp_path / update_evidence_index.MIRROR_REL,
    )
    monkeypatch.setattr(update_evidence_index, "_load_mirror_roles", lambda: {})
    capture = "2026-08-18T00:00:00Z"
    capture_timestamp = _dt.datetime(
        2026, 8, 18, tzinfo=_dt.timezone.utc
    ).timestamp()
    _set_clock(monkeypatch, capture)
    monkeypatch.setattr(update_evidence_index, "_proof_mtime", lambda path: capture_timestamp)
    artifact = tmp_path / rel
    artifact.parent.mkdir(parents=True)
    old_bytes = b"old bytes\n"
    new_bytes = b"new bytes\n"
    artifact.write_bytes(new_bytes)
    proof_path = tmp_path / f"{rel}.path_proof.txt"
    proof_path.write_text(
        "\n".join(
            (
                f"path: {rel}",
                f"size_bytes: {len(old_bytes)}",
                f"sha256: {hashlib.sha256(old_bytes).hexdigest()}",
                "mtime_utc: 2026-08-17T00:00:00Z",
                "produced_at_utc: 2026-08-17T00:00:00Z",
                "",
            )
        ),
        encoding="utf-8",
    )
    entries = [
        {"artifact_key": "epic039.pr01.doc_delta", "discovered_physical_path": rel},
        {
            "artifact_key": "index.machine_mirror",
            "discovered_physical_path": update_evidence_index.MIRROR_REL,
        },
    ]

    rendered, _ = update_evidence_index._render_mirror(entries, check=False)
    record = next(
        json.loads(line)
        for line in rendered.decode("utf-8").splitlines()
        if json.loads(line)["artifact_key"] == "epic039.pr01.doc_delta"
    )
    proof = update_evidence_index._load_existing_proof(proof_path)
    assert record["produced_at_utc"] == capture
    assert proof["produced_at_utc"] == proof["mtime_utc"] == capture
    assert (
        record["sha256"]
        == proof["sha256"]
        == hashlib.sha256(new_bytes).hexdigest()
    )
    assert record["size_bytes"] == int(proof["size_bytes"]) == len(new_bytes)
    corrected = proof_path.read_bytes()

    checked, _ = update_evidence_index._render_mirror(entries, check=True)
    assert checked == rendered
    assert proof_path.read_bytes() == corrected


def test_epic039_qa_closeout_evidence_remains_registered():
    expected = [
        {
            "artifact_key": "epic039.qa_step_logs_manifest",
            "discovered_physical_path": "audit/qa/hde-epic039/qa_step_logs_manifest.json",
            "epic_id": "HDE-EPIC039",
        },
        {
            "artifact_key": "epic039.qa_rca",
            "discovered_physical_path": "audit/qa/hde-epic039/00_meta/qa_rca_doc_delta_summary.md",
            "epic_id": "HDE-EPIC039",
        },
    ]
    # The two rows are entries of the HDE-EPIC039 evidence registration (HDE-EPIC044 WU-PR-01).
    registered = update_evidence_index.registered_entries("HDE-EPIC039")
    assert [entry for entry in registered if entry in expected] == sorted(
        expected, key=lambda entry: entry["artifact_key"]
    )

    human_entries = json.loads(
        Path("docs/evidence/INDEX.json").read_text(encoding="utf-8")
    )
    mirror_entries = [
        json.loads(line)
        for line in Path("artifacts/evidence_index.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line
    ]

    for selected in expected:
        rel = selected["discovered_physical_path"]
        matching_human = [
            entry
            for entry in human_entries
            if entry["discovered_physical_path"] == rel
        ]
        assert matching_human == [selected]

        matching_mirror = [
            entry
            for entry in mirror_entries
            if entry["discovered_physical_path"] == rel
        ]
        assert len(matching_mirror) == 1
        mirror = matching_mirror[0]
        assert mirror["artifact_key"] == selected["artifact_key"]
        assert mirror["epic_id"] == selected["epic_id"]
        assert mirror["role"] == "snapshot"
        assert "tokens" not in mirror

        artifact = Path(rel)
        proof_path = Path(f"{rel}.path_proof.txt")
        proof = update_evidence_index._load_existing_proof(proof_path)
        artifact_sha = hashlib.sha256(artifact.read_bytes()).hexdigest()
        assert mirror["proof_anchor"] == proof_path.as_posix()
        assert mirror["sha256"] == proof["sha256"] == artifact_sha
        assert mirror["size_bytes"] == int(proof["size_bytes"]) == artifact.stat().st_size
        assert mirror["produced_at_utc"] == proof["produced_at_utc"]


def test_isolated_path_proof_uses_immutable_manifest_timestamp(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(update_evidence_index, "ROOT", tmp_path)
    monkeypatch.setenv("HDE_ISOLATED_RELEASE_BUILD", "1")
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    (catalog / "manifest.json").write_text(
        json.dumps({"built_at_utc": "2026-07-23T00:00:00Z"}) + "\n",
        encoding="utf-8",
    )
    artifact = tmp_path / "artifact.log"
    artifact.write_bytes(b"bound bytes\n")

    update_evidence_index._write_path_proof(
        "artifact.log",
        sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),
        size_bytes=artifact.stat().st_size,
        mtime_utc="2099-01-01T00:00:00Z",
        produced_at="2099-01-01T00:00:00Z",
        default_produced_at="2099-01-01T00:00:00Z",
        check=False,
        stat_mtime=artifact.stat().st_mtime,
    )

    proof = update_evidence_index._load_existing_proof(
        tmp_path / "artifact.log.path_proof.txt"
    )
    assert proof["mtime_utc"] == "2026-07-23T00:00:00Z"
    assert proof["produced_at_utc"] == "2026-07-23T00:00:00Z"


def test_isolated_build_preserves_unchanged_retained_proof_provenance(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(update_evidence_index, "ROOT", tmp_path)
    artifact = tmp_path / "retained-live-proof.json"
    artifact.write_bytes(b"bound bytes\n")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    kwargs = {
        "rel": "retained-live-proof.json",
        "sha256": digest,
        "size_bytes": artifact.stat().st_size,
        "mtime_utc": "2026-07-27T23:38:13Z",
        "produced_at": "2026-07-27T23:38:12Z",
        "default_produced_at": "2026-07-27T23:38:12Z",
        "stat_mtime": artifact.stat().st_mtime,
    }
    update_evidence_index._write_path_proof(check=False, **kwargs)
    proof = tmp_path / "retained-live-proof.json.path_proof.txt"
    original = proof.read_bytes()

    monkeypatch.setenv("HDE_ISOLATED_RELEASE_BUILD", "1")
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    (catalog / "manifest.json").write_text(
        json.dumps({"built_at_utc": "2026-07-23T00:00:00Z"}) + "\n",
        encoding="utf-8",
    )

    update_evidence_index._write_path_proof(check=False, **kwargs)

    assert proof.read_bytes() == original


def test_index_canonical_and_hash_matches(tmp_path):
    entries = update_evidence_index._load_human_index()
    rendered = update_evidence_index._render_human_index(entries)
    assert rendered.endswith(b"\n")

    expected_hash = hashlib.sha256(rendered).hexdigest()
    sentinel_line = Path("docs/evidence/INDEX.sha256").read_text(encoding="utf-8").strip()
    assert sentinel_line == f"{expected_hash}  docs/evidence/INDEX.json"

    on_disk = Path("docs/evidence/INDEX.json").read_bytes()
    assert on_disk == rendered


def test_mirror_schema_and_parity():
    entries = update_evidence_index._load_human_index()
    mirror = Path("artifacts/evidence_index.jsonl").read_text(encoding="utf-8").splitlines(True)

    seen = set()
    prev = None
    required_fields = {
        "artifact_key",
        "discovered_physical_path",
        "produced_at_utc",
        "proof_anchor",
        "role",
        "sha256",
        "size_bytes",
    }
    optional_fields = {
        "crd_id",
        "epic_id",
        "notes",
        "record_type",
        "schema_version",
        "tokens",
    }
    acceptance_tokens = set(json.loads(Path("docs/acceptance_map_epic020.json").read_text()).get("token_status", {}))
    for line in mirror:
        assert line.endswith("\n")
        rec = json.loads(line)
        key_set = set(rec.keys())
        assert required_fields.issubset(key_set)
        assert key_set - (required_fields | optional_fields) == set()
        if "tokens" in rec:
            assert rec["tokens"], f"tokens missing for {rec['artifact_key']}"
            if rec.get("epic_id") == "HDE-EPIC020":
                assert acceptance_tokens, "EPIC020 acceptance token roster is required"
                assert set(rec["tokens"]).issubset(acceptance_tokens)
        key = (rec["artifact_key"], rec["discovered_physical_path"])
        assert key not in seen
        seen.add(key)
        if prev:
            assert key >= prev
        prev = key

        proof_path = Path(rec["proof_anchor"])
        assert proof_path.exists()
        proof = update_evidence_index._load_existing_proof(proof_path)
        assert proof.get("path") == rec["discovered_physical_path"]
        if rec["artifact_key"] == "index.machine_mirror":
            # Self-record: mirror sha256 is the canonical body digest; proof sha256 is the file digest.
            mirror_file_sha = hashlib.sha256(Path(rec["discovered_physical_path"]).read_bytes()).hexdigest()
            assert proof.get("sha256") == mirror_file_sha, f"file sha mismatch for {rec['artifact_key']}"
            assert proof.get("mirror_body_sha256") == rec["sha256"], f"body sha mismatch for {rec['artifact_key']}"
        else:
            assert proof.get("sha256") == rec["sha256"], f"sha mismatch for {rec['artifact_key']}"
        assert int(proof.get("size_bytes")) == rec["size_bytes"], f"size mismatch for {rec['artifact_key']}"
        assert "mtime_utc" in proof
        assert "produced_at_utc" in proof
        parsed_mtime = _dt.datetime.fromisoformat(proof["mtime_utc"].replace("Z", "+00:00"))
        assert parsed_mtime.tzinfo == _dt.timezone.utc
        assert parsed_mtime.microsecond == 0
        parsed_produced = _dt.datetime.fromisoformat(
            proof["produced_at_utc"].replace("Z", "+00:00")
        )
        assert parsed_produced.tzinfo == _dt.timezone.utc
        assert parsed_produced.microsecond == 0

    mirror_path = Path("artifacts/evidence_index.jsonl")
    lines = mirror_path.read_text(encoding="utf-8").splitlines(True)
    self_records = [
        (idx, json.loads(line))
        for idx, line in enumerate(lines, 1)
        if json.loads(line)["artifact_key"] == "index.machine_mirror"
    ]
    assert len(self_records) == 1
    self_idx, self_rec = self_records[0]
    assert self_rec["role"] == "self_record"
    body_lines = [line for idx, line in enumerate(lines, 1) if idx != self_idx]
    canonical_sha = hashlib.sha256("".join(body_lines).encode("utf-8")).hexdigest()
    assert self_rec["sha256"] == canonical_sha

    expected_keys = {
        (entry["artifact_key"], entry["discovered_physical_path"]) for entry in entries
    }
    assert expected_keys == seen


def test_index_entries_have_mirrors_and_path_proofs():
    entries = update_evidence_index._load_human_index()
    mirror = Path("artifacts/evidence_index.jsonl").read_text(encoding="utf-8").splitlines()

    mirror_by_key = {}
    for raw in mirror:
        rec = json.loads(raw)
        mirror_by_key[(rec["artifact_key"], rec["discovered_physical_path"])] = rec

    for entry in entries:
        key = (entry["artifact_key"], entry["discovered_physical_path"])
        assert key in mirror_by_key, f"missing mirror record for {key}"
        rec = mirror_by_key[key]
        proof_path = Path(rec["proof_anchor"])
        assert proof_path.exists(), f"missing path proof for {key}"
        proof = update_evidence_index._load_existing_proof(proof_path)
        assert proof.get("path") == entry["discovered_physical_path"]
        if rec["artifact_key"] == "index.machine_mirror":
            mirror_file_sha = hashlib.sha256(Path(rec["discovered_physical_path"]).read_bytes()).hexdigest()
            assert proof.get("sha256") == mirror_file_sha, f"file sha mismatch for {key}"
            assert proof.get("mirror_body_sha256") == rec["sha256"], f"body sha mismatch for {key}"
        else:
            assert proof.get("sha256") == rec["sha256"], f"sha mismatch for {key}"
        assert int(proof.get("size_bytes", "0")) == rec["size_bytes"], f"size mismatch for {key}"
        assert proof.get("mtime_utc")
        assert proof.get("produced_at_utc")


def test_runtime_env_connectivity_is_historical_only_in_current_indexes():
    target = ("runtime.env_connectivity", "artifacts/runtime/env_connectivity.snapshot.json")
    retired = {
        ("epic038.pr04.env_connectivity", "artifacts/runtime/env_connectivity.snapshot.json"),
        ("epic032.pr03.env_connectivity", "artifacts/runtime/env_connectivity.snapshot.json"),
    }
    entries = update_evidence_index._load_human_index()
    matching_entries = [
        entry for entry in entries
        if entry["discovered_physical_path"] == target[1]
        or (entry["artifact_key"], entry["discovered_physical_path"]) in retired
    ]
    assert [(entry["artifact_key"], entry["discovered_physical_path"]) for entry in matching_entries] == [target]
    assert matching_entries[0]["record_type"] == "historical_bridge_evidence"
    assert "tokens" not in matching_entries[0]
    assert "does not prove current service availability" in matching_entries[0]["notes"]

    # The frozen primary retains its capture-time label, while current index
    # metadata prevents that historical label from satisfying a current token.
    artifact = json.loads(Path(target[1]).read_text(encoding="utf-8"))
    proof_labels = artifact.get("proof_labels", [])
    assert {label.get("name") for label in proof_labels} == {"DEV_DB_BRIDGE_FALLBACK_OK"}
    assert {label.get("type") for label in proof_labels} == {"acceptance_token"}

    mirror_records = [json.loads(raw) for raw in Path("artifacts/evidence_index.jsonl").read_text(encoding="utf-8").splitlines() if raw]
    matching_mirror = [
        rec for rec in mirror_records
        if rec["discovered_physical_path"] == target[1]
        or (rec["artifact_key"], rec["discovered_physical_path"]) in retired
    ]
    assert [(rec["artifact_key"], rec["discovered_physical_path"]) for rec in matching_mirror] == [target]
    assert matching_mirror[0]["record_type"] == "historical_bridge_evidence"
    assert "tokens" not in matching_mirror[0]
    assert "does not prove current service availability" in matching_mirror[0]["notes"]


# --- HDE-CRD-0005 WU-PR-16: production times follow the bytes they describe ------------------

OLD_TIME = "2025-11-30T03:58:47Z"
GENERATED = "2026-12-21T16:43:22Z"
CAPTURE = "2026-12-23T06:00:00Z"
CORE_KEY = "engine_core_purity_report"
CORE_REL = "artifacts/core/purity/purity_report.json"


def _core_payload(generated: str = GENERATED) -> bytes:
    payload = {"generated_at_utc": generated, "result": "pass", "schema": f"{CORE_KEY}.v1"}
    return (json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n").encode()


def _write_file(root: Path, rel: str, data: bytes) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _write_stored_proof(root: Path, rel: str, data: bytes, produced: str) -> Path:
    return _write_file(root, f"{rel}.path_proof.txt", (
        f"path: {rel}\nsize_bytes: {len(data)}\nsha256: {hashlib.sha256(data).hexdigest()}\n"
        f"mtime_utc: {produced}\nproduced_at_utc: {produced}\n"
    ).encode())


def _bind(rel: str, data: bytes, **overrides: object) -> dict[str, str]:
    """Bind the bytes through the real writer and return the resulting proof."""
    kwargs = {
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
        "mtime_utc": None,
        "produced_at": None,
        "check": False,
        "stat_mtime": 0.0,
        **overrides,
    }
    update_evidence_index._write_path_proof(rel, **kwargs)
    return update_evidence_index._load_existing_proof(update_evidence_index.ROOT / f"{rel}.path_proof.txt")


@pytest.fixture
def evidence_root(tmp_path, monkeypatch):
    monkeypatch.setattr(update_evidence_index, "ROOT", tmp_path)
    monkeypatch.setattr(update_evidence_index, "MIRROR_PATH", tmp_path / update_evidence_index.MIRROR_REL)
    _set_clock(monkeypatch, CAPTURE)
    return tmp_path


@pytest.mark.parametrize("prior", ["replaced", "added", "early"])
def test_a_new_or_invalid_binding_takes_the_capture_time_and_nothing_from_the_old_proof(evidence_root, prior):
    data = _core_payload()
    _write_file(evidence_root, CORE_REL, data)
    if prior == "replaced":
        _write_stored_proof(evidence_root, CORE_REL, _core_payload("2025-11-30T03:58:47Z"), OLD_TIME)
    elif prior == "early":
        _write_stored_proof(evidence_root, CORE_REL, data, OLD_TIME)

    proof = _bind(CORE_REL, data, artifact_keys=(CORE_KEY,), default_produced_at=OLD_TIME)

    assert proof["produced_at_utc"] == CAPTURE
    assert proof["mtime_utc"] == "1970-01-01T00:00:00Z"  # the observed file time, not the old proof's
    assert proof["sha256"] == hashlib.sha256(data).hexdigest()


def test_changed_bytes_with_no_generation_time_still_lose_the_old_time(evidence_root):
    rel = "audit/gates/parity/reader_cli/ab.json"
    _write_file(evidence_root, rel, b'{"pair":"new"}\n')
    _write_stored_proof(evidence_root, rel, b'{"pair":"old"}\n', OLD_TIME)
    assert _bind(rel, b'{"pair":"new"}\n')["produced_at_utc"] == CAPTURE


@pytest.mark.parametrize("produced", [GENERATED, "2026-12-22T00:00:00Z"], ids=["equal", "later"])
def test_a_valid_binding_is_kept_byte_for_byte_without_reading_the_clock(evidence_root, monkeypatch, produced):
    data = _core_payload()
    artifact = _write_file(evidence_root, CORE_REL, data)
    proof = _write_stored_proof(evidence_root, CORE_REL, data, produced)
    original = proof.read_bytes()
    readings = _set_clock(monkeypatch, CAPTURE)

    os.utime(artifact, (4_070_908_800, 4_070_908_800))  # a later checkout
    for check in (False, True):
        _bind(CORE_REL, data, artifact_keys=(CORE_KEY,), check=check, stat_mtime=artifact.stat().st_mtime)

    assert proof.read_bytes() == original
    assert readings == []


def test_a_new_binding_is_refused_when_the_clock_is_early_or_unavailable(evidence_root, monkeypatch):
    data = _core_payload()
    _write_file(evidence_root, CORE_REL, data)
    proof = _write_stored_proof(evidence_root, CORE_REL, b"old\n", OLD_TIME)
    original = proof.read_bytes()

    _set_clock(monkeypatch, "2026-12-21T16:43:21Z")
    with pytest.raises(SystemExit) as refusal:
        _bind(CORE_REL, data, artifact_keys=(CORE_KEY,))
    assert str(refusal.value) == (
        f"PRODUCTION_TIME_EARLIER_THAN_RECORDED:{CORE_KEY}:{CORE_REL}:$.generated_at_utc"
    )

    def unavailable() -> str:
        raise OSError("no clock")

    monkeypatch.setattr(update_evidence_index, "_utc_now", unavailable)
    with pytest.raises(OSError, match="no clock"):
        _bind(CORE_REL, data, artifact_keys=(CORE_KEY,))
    assert proof.read_bytes() == original


def test_a_supplied_time_is_a_constraint_and_never_describes_other_bytes(evidence_root):
    data = _core_payload()
    _write_file(evidence_root, CORE_REL, data)
    proof = _write_stored_proof(evidence_root, CORE_REL, b"old\n", "2026-12-22T00:00:00Z")
    original = proof.read_bytes()

    # Earlier than the payload's own generation: refused, although a fresh time would pass.
    with pytest.raises(SystemExit, match="PRODUCTION_TIME_EARLIER_THAN_RECORDED"):
        _bind(CORE_REL, data, produced_at=OLD_TIME)
    with pytest.raises(SystemExit, match="PRODUCTION_TIME_INVALID_TIME"):
        _bind(CORE_REL, data, produced_at="2026-12-22")
    assert proof.read_bytes() == original
    # An owner's constant that the replaced bytes already carried is not theirs.
    assert _bind(CORE_REL, data, produced_at="2026-12-22T00:00:00Z")["produced_at_utc"] == CAPTURE


def test_the_writer_reads_the_bytes_it_binds(evidence_root):
    rel = "artifacts/record.log"
    with pytest.raises(SystemExit, match=f"^PROOF_PAYLOAD_MISSING:{rel}$"):
        _bind(rel, b"absent\n")
    _write_file(evidence_root, rel, b"actual\n")
    with pytest.raises(SystemExit, match=f"^PROOF_PAYLOAD_MISMATCH:{rel}$"):
        _bind(rel, b"claimed\n")
    assert not (evidence_root / f"{rel}.path_proof.txt").exists()


def test_a_staged_replacement_never_uses_the_replaced_inode_time(evidence_root, monkeypatch):
    rel = "audit/gates/topology/orientation_demo.txt"
    artifact = _write_file(evidence_root, rel, b"old\n")
    os.utime(artifact, (1, 1))
    view = update_evidence_index._StagedView(evidence_root)
    monkeypatch.setattr(update_evidence_index, "_STAGED_VIEW", view)
    assert update_evidence_index._isoformat_from_timestamp(view.proof_mtime(artifact)) == "1970-01-01T00:00:01Z"
    view.stage_bytes(artifact, b"new\n")
    update_evidence_index._refresh_path_proof(artifact, check=False)
    proof = update_evidence_index._load_existing_proof(evidence_root / f"{rel}.path_proof.txt")
    assert (proof["mtime_utc"], proof["produced_at_utc"]) == (CAPTURE, CAPTURE)


def test_one_capture_serves_every_alias_path_and_pass(evidence_root, monkeypatch):
    readings = _set_clock(monkeypatch, CAPTURE, "2026-12-23T06:00:09Z")
    first, second = "artifacts/first.log", "artifacts/second.log"
    for rel in (first, second):
        _write_file(evidence_root, rel, rel.encode())
    entries = [
        {"artifact_key": "alias.a", "discovered_physical_path": first},
        {"artifact_key": "alias.b", "discovered_physical_path": first},
        {"artifact_key": "index.machine_mirror", "discovered_physical_path": update_evidence_index.MIRROR_REL},
        {"artifact_key": "other", "discovered_physical_path": second},
    ]
    with update_evidence_index._CaptureScope():
        rendered = [update_evidence_index._render_mirror(entries, check=False)[0] for _ in range(2)]
    assert rendered[0] == rendered[1]
    assert {json.loads(line)["produced_at_utc"] for line in rendered[0].splitlines()} == {CAPTURE}
    assert readings == [CAPTURE]


def test_a_fixed_row_time_stays_with_its_bytes_only(evidence_root):
    row = next(
        entry for entry in update_evidence_index.EPIC038_PR03_PRIMARY_ARTIFACTS
        if entry["artifact_key"] == "rails_gate.keys_only_logs"
    )
    rel, fixed = str(row["discovered_physical_path"]), str(row["produced_at_utc"])
    _write_file(evidence_root, rel, b"captured bytes\n")
    proof = _write_stored_proof(evidence_root, rel, b"captured bytes\n", fixed)
    original = proof.read_bytes()
    entries = [
        dict(row),
        {"artifact_key": "index.machine_mirror", "discovered_physical_path": update_evidence_index.MIRROR_REL},
    ]

    def run() -> tuple[dict[str, object], dict[str, object]]:
        human = update_evidence_index._drop_superseded_row_times(entries)
        mirror = update_evidence_index._render_mirror(human, check=False)[0].splitlines()
        return human[0], next(r for r in map(json.loads, mirror) if r["artifact_key"] == row["artifact_key"])

    human, mirror = run()
    assert human["produced_at_utc"] == mirror["produced_at_utc"] == fixed
    assert proof.read_bytes() == original

    _write_file(evidence_root, rel, b"recaptured bytes\n")
    for _ in range(2):  # and the fixed time does not return on a later pass
        human, mirror = run()
        assert "produced_at_utc" not in human
        assert mirror["produced_at_utc"] == CAPTURE


STEP_LOG = "audit/qa/hde-crd-9998/checks/qa-01/primary.log"
ACTIONS = "audit/ops/hde-crd-9998/wu-ops-01/actions.log"
RUN_RECORD = "audit/qa/hde-epic998/pr-01/record.txt"
EVENT = "2026-12-22T03:59:45Z"
HEADER = '{"schema_version":"pf27.step_log_header.v2","timestamp_utc":"%s"}\nstart: 2099-01-01T00:00:00Z\n'
RECORDED = {
    "step-log-header": (STEP_LOG, HEADER % EVENT, "header.timestamp_utc"),
    "ops-action-line": (
        ACTIONS, f"2026-12-22T02:53:44Z S-1 preflight PASS\n{EVENT} S-5 stage, read 2099-01-01T00:00:00Z\n", "line 2",
    ),
    "ops-action-offset": (
        ACTIONS, "2026-12-22T04:59:45+01:00 | S-5 stage\n2026-12-22T02:53:44Z | late entry\n", "line 1",
    ),
    "epic-run-record": (
        RUN_RECORD, f"schema: hde_epic998_record.v1\nrun.time_utc: {EVENT}\nrun.actor: a\n", "run.time_utc",
    ),
    "doc-delta": ("audit/docdeltas/hde-epic998_doc_deltas.md", f"# D\ncaptured_at_utc: {EVENT}\n", "captured_at_utc"),
    "json-own-field": (
        "audit/ops/hde-crd-9998/wu-ops-01/preflight.json",
        json.dumps({"checked_at_utc": EVENT, "history": {"checked_at_utc": "2099-01-01T00:00:00Z"}}),
        "$.checked_at_utc",
    ),
}


@pytest.mark.parametrize("case", RECORDED)
def test_a_registered_event_earlier_than_the_records_own_time_is_refused(evidence_root, case):
    rel, text, field = RECORDED[case]
    data = text.encode()
    _write_file(evidence_root, rel, data)
    for supplied in ({"event_at": "2026-12-22T03:59:37Z"}, {"produced_at": "2026-12-22T03:59:37Z"}):
        with pytest.raises(SystemExit) as refusal:
            _bind(rel, data, artifact_keys=("fixture.record",), **supplied)
        assert str(refusal.value) == f"PRODUCTION_TIME_EARLIER_THAN_RECORDED:fixture.record:{rel}:{field}"
        assert not (evidence_root / f"{rel}.path_proof.txt").exists()
    assert _bind(rel, data, event_at=EVENT)["produced_at_utc"] == EVENT

    # An intact older binding with the same fault passes through a write run unchanged.
    proof = _write_stored_proof(evidence_root, rel, data, OLD_TIME)
    original = proof.read_bytes()
    _bind(rel, data)
    _bind(rel, data, event_at=OLD_TIME)
    assert proof.read_bytes() == original


def test_an_action_line_keeps_its_fractional_precision(evidence_root):
    data = b"2026-12-22T03:59:45.373460+00:00 | capture\n"
    _write_file(evidence_root, ACTIONS, data)
    with pytest.raises(SystemExit, match="EARLIER_THAN_RECORDED"):
        _bind(ACTIONS, data, event_at=EVENT)
    assert _bind(ACTIONS, data, event_at="2026-12-22T03:59:46Z")["produced_at_utc"] == "2026-12-22T03:59:46Z"


@pytest.mark.parametrize(("rel", "text", "reason"), [
    (STEP_LOG, '{"schema_version":"pf27.step_log_header.v2","timestamp_utc":', "INVALID_RECORD"),
    (STEP_LOG, '{"schema_version":"pf27.step_log_header.v2"}\n', "INVALID_TIME"),
    (ACTIONS, "S-1 preflight PASS\n", "INVALID_TIME"),
    (RUN_RECORD, "schema: hde_epic998_record.v1\nrun.actor: a\n", "MISSING_FIELD"),
    (RUN_RECORD, f"schema: r.v1\nrun.time_utc: {EVENT}\nrun.time_utc: {EVENT}\n", "DUPLICATE_FIELD"),
])
def test_a_required_event_source_that_cannot_be_read_is_refused(evidence_root, rel, text, reason):
    _write_file(evidence_root, rel, text.encode())
    with pytest.raises(SystemExit, match=f"^PRODUCTION_TIME_{reason}:"):
        _bind(rel, text.encode())
    assert not (evidence_root / f"{rel}.path_proof.txt").exists()


def _checksums(root: Path, base: str, *names: str) -> bytes:
    return "".join(
        f"{hashlib.sha256((root / base / name).read_bytes()).hexdigest()}  {name}\n" for name in names
    ).encode()


def test_a_checksum_list_is_never_timed_before_a_file_it_lists(evidence_root):
    base = "audit/ops/hde-crd-9998/wu-ops-01"
    _write_file(evidence_root, ACTIONS, f"{EVENT} S-5 stage\n".encode())
    _write_file(evidence_root, f"{base}/s1/verify.json", b'{"verified_at_utc":"2026-12-22T03:00:00Z"}\n')
    _write_file(evidence_root, f"{base}/s1/stdout.txt", b"plain\n")
    rel = f"{base}/checksums.sha256"
    data = _checksums(evidence_root, base, "actions.log", "s1/stdout.txt", "s1/verify.json")
    _write_file(evidence_root, rel, data)
    with pytest.raises(SystemExit) as refusal:
        _bind(rel, data, event_at="2026-12-22T03:59:37Z")
    assert str(refusal.value) == f"PRODUCTION_TIME_EARLIER_THAN_RECORDED:-:{rel}:line 1:{ACTIONS}:line 1"
    assert _bind(rel, data, event_at=EVENT)["produced_at_utc"] == EVENT

    # Other lists and sentinels name repository-relative paths.
    sentinel = "docs/ENDPOINTS_CATALOG.json.sha256"
    _write_file(evidence_root, "docs/ENDPOINTS_CATALOG.json", _core_payload())
    listed = _checksums(evidence_root, "", "docs/ENDPOINTS_CATALOG.json")
    _write_file(evidence_root, sentinel, listed)
    with pytest.raises(SystemExit, match="EARLIER_THAN_RECORDED"):
        _bind(sentinel, listed, produced_at=OLD_TIME)

    # A bare digest is not a list.
    _write_file(evidence_root, f"{base}/body_get.sha256", b"0" * 64 + b"\n")
    assert _bind(f"{base}/body_get.sha256", b"0" * 64 + b"\n", event_at=OLD_TIME)["produced_at_utc"] == OLD_TIME


@pytest.mark.parametrize("fault", ["missing", "digest", "traversal", "duplicate", "self", "format"])
def test_a_checksum_list_that_does_not_resolve_is_refused(evidence_root, fault):
    base = "audit/ops/hde-crd-9998/wu-ops-01"
    rel = f"{base}/checksums.sha256"
    _write_file(evidence_root, ACTIONS, f"{EVENT} S-5 stage\n".encode())
    _write_file(evidence_root, "audit/ops/hde-crd-9998/outside.txt", b"outside\n")
    good = _checksums(evidence_root, base, "actions.log")
    data = {
        "missing": good + b"0" * 64 + b"  absent.txt\n",
        "digest": b"0" * 64 + b"  actions.log\n",
        "traversal": _checksums(evidence_root, base, "../outside.txt"),
        "duplicate": good + good,
        "self": good + b"0" * 64 + b"  checksums.sha256\n",
        "format": good + b"not a checksum line\n",
    }[fault]
    _write_file(evidence_root, rel, data)
    with pytest.raises(SystemExit, match="^PRODUCTION_TIME_INVALID_LIST_ENTRY:"):
        _bind(rel, data)
    assert not (evidence_root / f"{rel}.path_proof.txt").exists()


def _isolate(root: Path, monkeypatch, built_at: str) -> None:
    monkeypatch.setenv("HDE_ISOLATED_RELEASE_BUILD", "1")
    _write_file(root, "catalog/manifest.json", json.dumps({"built_at_utc": built_at}).encode())


def test_an_isolated_build_keeps_a_later_valid_report_proof_and_never_backdates_a_new_one(evidence_root, monkeypatch):
    rel = f"artifacts/bench/bench_report_{'d1' * 32}.json"
    data = json.dumps({
        "provenance": {"generated_at_utc": "2026-12-22T03:00:15Z"}, "schema_version": "hde_bench_report.v2",
    }).encode()
    _write_file(evidence_root, rel, data)
    proof = _write_stored_proof(evidence_root, rel, data, CAPTURE)
    original = proof.read_bytes()
    _isolate(evidence_root, monkeypatch, "2026-12-21T16:41:42Z")

    assert _bind(rel, data)["produced_at_utc"] == CAPTURE
    assert proof.read_bytes() == original

    # Without a valid proof the cut time cannot support this report.
    for state in ("missing", "early"):
        proof.unlink()
        if state == "early":
            _write_stored_proof(evidence_root, rel, data, OLD_TIME)
        before = proof.read_bytes() if proof.exists() else None
        with pytest.raises(SystemExit, match=r"EARLIER_THAN_RECORDED:-:.*:\$\.provenance\.generated_at_utc$"):
            _bind(rel, data)
        assert (proof.read_bytes() if proof.exists() else None) == before
        _write_stored_proof(evidence_root, rel, data, OLD_TIME)

    # A lawful new isolated output takes the cut time; a later event is refused.
    _write_file(evidence_root, "artifacts/new.log", b"isolated output\n")
    with pytest.raises(SystemExit, match="EVENT_AFTER_ISOLATED_CUT"):
        _bind("artifacts/new.log", b"isolated output\n", event_at=EVENT)
    assert _bind("artifacts/new.log", b"isolated output\n")["produced_at_utc"] == "2026-12-21T16:41:42Z"
