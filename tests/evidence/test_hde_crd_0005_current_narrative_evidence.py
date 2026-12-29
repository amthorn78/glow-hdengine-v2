"""HDE-CRD-0005 WU-PR-12 (S02): the current keys-only narrative evidence.

Owner tests of ``tools/evidence/generate_narrative_registry_diff.py``'s current-evidence
mode (``--write-current-evidence`` and ``--check-current-evidence``), which writes
``audit/gates/narratives/hde-crd-0005/registry.diff.json`` and ``pack_identity.txt``
(Q-02 (A); the item 21 ADR, decision 4). HDE Narratives Guide §4.5 and HDE Mechanics
Guide §16: keys-only and no prose; pack identity from the canonical narrative-manifest
bytes with two-run identity; and fail-closed refusal of every invalid state, each applied
to a copy of the governed catalog. Release coupling is claimed only when the root
manifest binds this pack's exact bytes, and then ``release_id`` is recomputed.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from tools.evidence import generate_narrative_registry_diff as generator

ROOT = generator.ROOT
DIFF = generator.CURRENT_REGISTRY_DIFF_REL
IDENTITY = generator.CURRENT_PACK_IDENTITY_REL
NARRATIVE_FILES = ("keys.json", "palettes.json", "suppression_map.json", "templates.json")


def _canonical(payload: object) -> bytes:
    return (json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")


def _copy_repo(tmp_path: Path) -> Path:
    """The narrative catalog and the root manifest, as the repository holds them."""

    catalog = tmp_path / "catalog" / "narratives"
    catalog.mkdir(parents=True)
    for source in sorted((ROOT / "catalog" / "narratives").iterdir()):
        if source.name.endswith((".json", ".sha256")):
            shutil.copyfile(source, catalog / source.name)
    shutil.copyfile(ROOT / "catalog" / "manifest.json", tmp_path / "catalog" / "manifest.json")
    return tmp_path


def _rebind(root: Path) -> None:
    """Bind every member's current bytes into the narrative manifest and the sidecars."""

    catalog = root / "catalog" / "narratives"
    manifest = json.loads((catalog / "manifest.json").read_bytes())
    for entry in manifest["files"]:
        member = root / entry["path"]
        if member.is_file():
            body = member.read_bytes()
            entry["sha256"] = hashlib.sha256(body).hexdigest()
            entry["size_bytes"] = len(body)
            member.with_name(member.name + ".sha256").write_text(entry["sha256"] + "\n", encoding="ascii")
    body = _canonical(manifest)
    (catalog / "manifest.json").write_bytes(body)
    (catalog / "manifest.json.sha256").write_text(hashlib.sha256(body).hexdigest() + "\n", encoding="ascii")


def _edit_json(root: Path, name: str, change) -> None:
    path = root / "catalog" / "narratives" / name
    payload = json.loads(path.read_bytes())
    payload = change(payload) or payload
    path.write_bytes(_canonical(payload))


def _bind_release(root: Path) -> None:
    """A root manifest that binds this pack's exact bytes (the state after a cut)."""

    path = root / "catalog" / "manifest.json"
    release = json.loads(path.read_bytes())
    for entry in release["files"]:
        if entry["path"].startswith("catalog/narratives/"):
            body = (root / entry["path"]).read_bytes()
            entry["sha256"] = hashlib.sha256(body).hexdigest()
            entry["size"] = len(body)
    path.write_bytes(_canonical(release))


def _identity_fields(body: bytes) -> dict[str, str]:
    fields = {}
    for line in body.decode("ascii").splitlines():
        key, sep, value = line.partition("=")
        if sep and " " not in key:
            fields[key] = value
    return fields


# --- the committed files -------------------------------------------------------------------


def test_committed_current_evidence_is_what_the_generator_writes() -> None:
    outputs = generator.build_current_evidence()
    assert set(outputs) == {DIFF, IDENTITY}
    for rel, body in outputs.items():
        assert (ROOT / rel).read_bytes() == body, rel
    generator.write_current_evidence(check=True)


def test_registry_diff_is_canonical_keys_only_and_direction_aware() -> None:
    raw = (ROOT / DIFF).read_bytes()
    payload = json.loads(raw)
    assert raw == _canonical(payload) and raw.endswith(b"}\n") and b"\r" not in raw
    summary = payload["registry_summary"]
    assert summary["by_perspective"] == {"a_to_b": 120, "b_to_a": 120, "shared": 120}
    assert summary["by_slot"] == {"1": 120, "2": 120, "3": 120}
    assert len(summary["by_category"]) == 10 and set(summary["by_category"].values()) == {36}
    assert len(summary["by_band"]) == 4 and set(summary["by_band"].values()) == {90}
    assert summary["key_count"] == 360 and summary["group_count"] == 120
    assert b"personal" not in raw
    assert payload["identity"]["pack_sha"] == hashlib.sha256((ROOT / "catalog/narratives/manifest.json").read_bytes()).hexdigest()


def test_current_evidence_holds_no_narrative_prose() -> None:
    templates = json.loads((ROOT / "catalog/narratives/templates.json").read_bytes())
    assert len(templates) == 360
    evidence = b"".join((ROOT / rel).read_bytes() for rel in (DIFF, IDENTITY)).decode("utf-8").lower()
    for key, paragraph in templates.items():
        for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
            words = sentence.split()
            for start in range(max(len(words) - 3, 1)):
                fragment = " ".join(words[start : start + 4]).lower()
                assert fragment not in evidence, key


def test_pack_identity_binds_the_canonical_manifest_bytes_in_two_runs() -> None:
    manifest = (ROOT / "catalog/narratives/manifest.json").read_bytes()
    fields = _identity_fields((ROOT / IDENTITY).read_bytes())
    digest = hashlib.sha256(manifest).hexdigest()
    assert manifest == _canonical(json.loads(manifest))
    assert fields["pack_sha"] == fields["manifest_canonical_sha256"] == digest
    assert fields["manifest_canonical_size"] == str(len(manifest))
    assert fields["two_run_first"] == fields["two_run_second"] == digest
    assert fields["two_run_match"] == "true"
    assert generator.build_current_evidence() == generator.build_current_evidence()


# --- the comparison with the prior pack (HDE-CRD-0006 F-02) ---------------------------------


def test_the_diff_names_the_prior_pack_and_what_changed() -> None:
    diff = json.loads((ROOT / DIFF).read_bytes())["diff"]
    assert diff == {
        "added": [],
        "baseline": {
            "pack_sha": "fde21b0ebd8b709c59be549f4a8dd8532890183caa5ceea95b95b6ac4e13f40c",
            "release_version": "2.0.2",
        },
        "changed": ["catalog/narratives/templates.json"],
        "removed": [],
        "status": "prior_baseline_compared_current_manifest_verified",
    }


def test_added_and_removed_files_are_named_and_the_current_pack_is_no_baseline(tmp_path, monkeypatch) -> None:
    root = _copy_repo(tmp_path)
    prior = dict(generator.PRIOR_PACK_FILES)
    prior["catalog/narratives/retired.json"] = prior.pop("catalog/narratives/palettes.json")
    monkeypatch.setattr(generator, "PRIOR_PACK_FILES", prior)
    diff = json.loads(generator.build_current_evidence(repo_root=root)[DIFF])["diff"]
    assert (diff["added"], diff["changed"], diff["removed"]) == (
        ["catalog/narratives/palettes.json"], ["catalog/narratives/templates.json"], ["catalog/narratives/retired.json"])
    monkeypatch.setattr(generator, "PRIOR_PACK_SHA256", hashlib.sha256(
        (root / "catalog/narratives/manifest.json").read_bytes()).hexdigest())
    with pytest.raises(generator.RegistryDiffError, match="the prior pack is the current pack"):
        generator.write_current_evidence(repo_root=root)


# --- release coupling ----------------------------------------------------------------------


def test_a_root_manifest_that_binds_other_bytes_is_refused(tmp_path) -> None:
    # HDE-CRD-0006 S13: not_proven is no valid evidence (HDE Narratives Guide §4.5).
    root = _copy_repo(tmp_path)
    path = root / "catalog/manifest.json"
    release = json.loads(path.read_bytes())
    for entry in release["files"]:
        if entry["path"] == "catalog/narratives/templates.json":
            entry["sha256"] = hashlib.sha256(b"another release's templates").hexdigest()
    path.write_bytes(_canonical(release))
    for check in (False, True):
        with pytest.raises(generator.RegistryDiffError, match="release_coupling=not_proven.*catalog/narratives/templates.json"):
            generator.write_current_evidence(check=check, repo_root=root)
    assert not (root / IDENTITY).exists()


def test_coupling_is_proven_and_release_id_recomputed_when_the_root_manifest_binds_the_pack(tmp_path) -> None:
    root = _copy_repo(tmp_path)
    _bind_release(root)
    fields = _identity_fields(generator.build_current_evidence(repo_root=root)[IDENTITY])
    raw = (root / "catalog/manifest.json").read_bytes()
    assert fields["release_coupling"] == "proven"
    assert fields["release_id"] == hashlib.sha256(raw).hexdigest()
    assert fields["release_version"] == json.loads(raw)["version"]
    assert "release_coupling_unbound" not in fields


# --- fail closed (HDE Narratives Guide §4.5), each state applied to a copy ------------------


def _drop_manifest_path(root: Path) -> None:
    path = root / "catalog/narratives/manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["files"] = [e for e in manifest["files"] if e["path"] != "catalog/narratives/palettes.json"]
    path.write_bytes(_canonical(manifest))
    (path.parent / "manifest.json.sha256").write_text(hashlib.sha256(path.read_bytes()).hexdigest() + "\n")


def _extra_manifest_path(root: Path) -> None:
    (root / "catalog/narratives/extra.json").write_bytes(b"{}\n")
    path = root / "catalog/narratives/manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["files"].append({"path": "catalog/narratives/extra.json", "sha256": "0" * 64, "size_bytes": 3})
    path.write_bytes(_canonical(manifest))
    _rebind(root)


def _key_field(field: str, value: object):
    def change(root: Path) -> None:
        def edit(records):
            records[0] = {**records[0], field: value}
            if field == "category":
                records[0]["category_slug"] = value

        _edit_json(root, "keys.json", edit)
        _rebind(root)

    return change


def _duplicate_row(root: Path) -> None:
    _edit_json(root, "keys.json", lambda records: records.insert(1, dict(records[0])))
    _rebind(root)


def _drop_rows(predicate):
    def change(root: Path) -> None:
        keys = json.loads((root / "catalog/narratives/keys.json").read_bytes())
        dropped = {r["key"] for r in keys if predicate(r)}
        _edit_json(root, "keys.json", lambda records: [r for r in records if r["key"] not in dropped])
        _edit_json(root, "templates.json", lambda t: {k: v for k, v in t.items() if k not in dropped})
        _rebind(root)

    return change


def _template(change_one):
    def change(root: Path) -> None:
        _edit_json(root, "templates.json", change_one)
        _rebind(root)

    return change


def _first_key(templates: dict) -> str:
    return sorted(templates)[0]


def _member_bytes_unbound(root: Path) -> None:
    _edit_json(root, "palettes.json", lambda p: {"palettes": {"default": {"style": "bold"}}})


def _manifest_sidecar(root: Path) -> None:
    (root / "catalog/narratives/manifest.json.sha256").write_text("0" * 64 + "\n")


def _release(change_files):
    def change(root: Path) -> None:
        path = root / "catalog/manifest.json"
        release = json.loads(path.read_bytes())
        release["files"] = change_files(release["files"])
        path.write_bytes(_canonical(release))

    return change


def _release_not_canonical(root: Path) -> None:
    path = root / "catalog/manifest.json"
    path.write_bytes(json.dumps(json.loads(path.read_bytes()), indent=1).encode("utf-8") + b"\n")


INVALID_STATES = {
    "missing_manifest_path": (_drop_manifest_path, "missing required manifest paths"),
    "unexpected_manifest_path": (_extra_manifest_path, "unexpected manifest paths"),
    "unsupported_category": (_key_field("category", "romance"), "unknown category_slug"),
    "unsupported_band": (_key_field("band", "Hot"), "unknown band"),
    "collapsed_personal_perspective": (_key_field("perspective", "personal"), "unknown perspective: personal"),
    "unsupported_slot": (_key_field("slot", 4), "unknown slot"),
    # A key names its own tuple, so a repeated key is also a repeated tuple.
    "duplicate_tuple_and_key": (_duplicate_row, "duplicate category/band/perspective/slot tuple"),
    "missing_group": (
        _drop_rows(lambda r: (r["category_slug"], r["band"], r["perspective"]) == ("heat", "Cool", "shared")),
        "missing required registry identities",
    ),
    "partial_slot_set": (
        _drop_rows(lambda r: (r["category_slug"], r["band"], r["perspective"], r["slot"]) == ("heat", "Cool", "a_to_b", 3)),
        "missing required registry identities",
    ),
    "missing_template_binding": (
        _template(lambda t: {k: v for k, v in t.items() if k != _first_key(t)}),
        "templates.json keys must exactly match keys.json",
    ),
    "empty_template_binding": (_template(lambda t: {**t, _first_key(t): ""}), "template values must be nonempty strings"),
    "template_not_the_source_paragraph": (
        _template(lambda t: {**t, _first_key(t): "A paragraph the source does not hold."}),
        "templates.json must exactly preserve PF18 source copy",
    ),
    "member_bytes_not_bound": (_member_bytes_unbound, "manifest sha mismatch"),
    "pack_identity_sidecar": (_manifest_sidecar, "manifest sidecar mismatch"),
    "release_manifest_omits_a_member": (
        _release(lambda files: [f for f in files if f["path"] != "catalog/narratives/templates.json"]),
        "release manifest omits narrative paths",
    ),
    "release_manifest_lists_a_member_twice": (
        _release(lambda files: [*files, next(f for f in files if f["path"] == "catalog/narratives/keys.json")]),
        "release manifest lists a narrative path twice",
    ),
    "release_manifest_not_canonical": (_release_not_canonical, "release manifest is not canonical"),
}


@pytest.mark.parametrize("state", sorted(INVALID_STATES))
def test_every_invalid_state_is_refused_and_nothing_is_written(tmp_path, state) -> None:
    root = _copy_repo(tmp_path)
    generator.build_current_evidence(repo_root=root)  # the unaltered copy is valid
    apply, message = INVALID_STATES[state]
    apply(root)
    with pytest.raises(generator.RegistryDiffError, match=re.escape(message)):
        generator.build_current_evidence(repo_root=root)
    with pytest.raises(generator.RegistryDiffError, match=re.escape(message)):
        generator.write_current_evidence(repo_root=root)
    assert not (root / DIFF).exists() and not (root / IDENTITY).exists()


# --- modes ---------------------------------------------------------------------------------


def test_check_mode_reports_stale_or_missing_files_and_writes_nothing(tmp_path) -> None:
    root = _copy_repo(tmp_path)
    with pytest.raises(SystemExit, match=re.escape(f"STALE:{DIFF},{IDENTITY}")):
        generator.write_current_evidence(check=True, repo_root=root)
    assert not (root / DIFF).exists()
    generator.write_current_evidence(repo_root=root)
    generator.write_current_evidence(check=True, repo_root=root)
    (root / IDENTITY).write_bytes((root / IDENTITY).read_bytes() + b"\n")
    with pytest.raises(SystemExit, match=re.escape(f"STALE:{IDENTITY}")):
        generator.write_current_evidence(check=True, repo_root=root)


def test_the_cli_runs_one_mode_and_names_a_refusal(tmp_path, monkeypatch) -> None:
    with pytest.raises(SystemExit) as raised:
        generator.main(["--write-current-evidence", "--check"])
    assert raised.value.code == 2
    root = _copy_repo(tmp_path)
    _manifest_sidecar(root)
    monkeypatch.setattr(generator, "ROOT", root)
    with pytest.raises(SystemExit, match="CURRENT_NARRATIVE_EVIDENCE_REFUSED:manifest sidecar mismatch"):
        generator.main(["--check-current-evidence"])


# --- the tracked mount (scope step 4) ------------------------------------------------------


def test_the_tracked_mount_is_exactly_the_active_pack() -> None:
    # The loader reads only narratives/<pack_sha>/ for the active pack, and the image
    # ships the tracked tree, so the repository tracks that mount and no other.
    import subprocess

    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--", "narratives"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8").split("\0")
    tracked = sorted(path for path in tracked if path)
    pack_sha = hashlib.sha256((ROOT / "catalog/narratives/manifest.json").read_bytes()).hexdigest()
    members = sorted(
        source.name
        for source in (ROOT / "catalog" / "narratives").iterdir()
        if source.name.endswith((".json", ".json.sha256"))
    )
    assert len(members) == 10
    assert tracked == [f"narratives/{pack_sha}/{name}" for name in members]
    for name in members:
        assert (ROOT / "narratives" / pack_sha / name).read_bytes() == (ROOT / "catalog/narratives" / name).read_bytes()
