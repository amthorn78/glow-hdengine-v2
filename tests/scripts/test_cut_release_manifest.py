from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path

import pytest

from engine.config.registry_loader import (
    ADMITTED_RELEASE_BUILT_AT_UTC,
    ADMITTED_RELEASE_ROSTER,
    ADMITTED_RELEASE_VERSION,
    _load_active_mechanics_bundle_from_root,
)
from engine.runtime.identity import _manifest_release_id_from_bytes
from engine.serializer import canon
from scripts import cut_release_manifest as cutter
from scripts import m10_cutover_guard
from tests.config.helpers import (
    release_identity,
    synthetic_complete_release_root,
    synthetic_v2_candidate_root,
    v2_candidate_roster,
    v2_candidate_roster_admission,
    write_canonical,
)

# The fifteen members of the pre-PR06 release manifest (version 1.0.0), used
# as the existing-row baseline that a roster cut must complete to the admitted roster.
_PRE_PR06_MEMBERS = (
    "adapter/http_reader.py",
    "catalog/channels_v1.json",
    "catalog/gates_v1.json",
    "catalog/magic10.json",
    "catalog/magic10_caps.json",
    "catalog/magic10_seeds.json",
    "catalog/narratives/keys.json",
    "catalog/narratives/manifest.json",
    "catalog/narratives/palettes.json",
    "catalog/narratives/suppression_map.json",
    "catalog/narratives/templates.json",
    "engine/presenter/emitter.py",
    "engine/serializer/canon.py",
    "math/thresholds.json",
    "migrations/005_identity.sql",
)
# The two identity fields a cut records (S09; INV-9; EC-10): fixture values of the right form.
_IDENTITY = release_identity()
_BUILD_COMMIT = _IDENTITY["build_commit"]
_EMITTER_SHA256 = _IDENTITY["emitter_sha256"]
_CUT = {"version": ADMITTED_RELEASE_VERSION, "built_at_utc": ADMITTED_RELEASE_BUILT_AT_UTC, **_IDENTITY}


@pytest.fixture
def cli_identity(monkeypatch):
    """The CLI's git and EC-10 reads, stubbed for a fixture root that is not a checkout."""

    monkeypatch.setattr(cutter, "clean_head_commit", lambda _root: _BUILD_COMMIT)
    monkeypatch.setattr(cutter, "emitter_sha256_from_sources", lambda _root: _EMITTER_SHA256)


def _closed(monkeypatch) -> None:
    for name, value in {
        "SAFE_MODE": "1",
        "ALLOW_NETWORK": "0",
        "LC_ALL": "C",
        "LANG": "C",
        "TZ": "UTC",
    }.items():
        monkeypatch.setenv(name, value)


def _baseline_manifest(root: Path, members: tuple[str, ...] = _PRE_PR06_MEMBERS) -> Path:
    """Write a pre-PR06-shaped manifest with stale rows into a fixture root."""
    manifest = root / "catalog/manifest.json"
    write_canonical(
        manifest,
        {
            "root": "catalog/",
            "version": "1.0.0",
            "built_at_utc": "2025-12-26T00:00:00Z",
            "files": [
                {"path": name, "sha256": "0" * 64, "size": 0} for name in sorted(members)
            ],
        },
    )
    return manifest


@pytest.fixture
def complete_root(tmp_path, monkeypatch) -> Path:
    _closed(monkeypatch)
    return synthetic_complete_release_root(tmp_path)


def test_release_cut_updates_only_manifest_and_reaches_read_only_fixed_point(
    tmp_path,
    monkeypatch,
):
    _closed(monkeypatch)
    source = tmp_path / "payload.sql"
    source.write_bytes(b"new release bytes\n")
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    manifest = catalog / "manifest.json"
    manifest.write_bytes(
        canon.sercanon(
            {
                "root": "catalog/",
                "version": "1.0.0",
                "built_at_utc": "2025-12-26T00:00:00Z",
                "files": [
                    {
                        "path": "payload.sql",
                        "sha256": "0" * 64,
                        "size": 0,
                    }
                ],
            },
            sort_keys=True,
        )
    )

    assert cutter.cut_manifest(
        manifest,
        version="1.1.0",
        built_at_utc="2026-07-23T00:00:00Z", **_IDENTITY,
    ) == 0
    payload = json.loads(manifest.read_bytes())
    assert set(payload) == {"root", "version", "built_at_utc", "files", "build_commit", "emitter_sha256"}
    assert payload["version"] == "1.1.0"
    assert payload["built_at_utc"] == "2026-07-23T00:00:00Z"
    assert payload["files"] == [
        {
            "path": "payload.sql",
            "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "size": len(source.read_bytes()),
        }
    ]
    before = {path.name for path in tmp_path.rglob("*") if path.is_file()}
    assert cutter.cut_manifest(
        manifest,
        version="1.1.0",
        built_at_utc="2026-07-23T00:00:00Z", **_IDENTITY,
        check=True,
    ) == 0
    assert {path.name for path in tmp_path.rglob("*") if path.is_file()} == before


def test_release_cut_rejects_implicit_or_malformed_identity_inputs(
    tmp_path,
    monkeypatch,
):
    _closed(monkeypatch)
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}\n", encoding="utf-8")

    assert cutter.main(
        [
            "--manifest",
            str(manifest),
            "--version",
            "latest",
            "--built-at-utc",
            "now",
        ]
    ) == 1


def test_release_cut_accepts_full_semver_and_rejects_leading_zero(
    tmp_path,
    monkeypatch,
):
    _closed(monkeypatch)
    source = tmp_path / "payload.sql"
    source.write_bytes(b"payload\n")
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    manifest = catalog / "manifest.json"
    payload = {
        "root": "catalog/",
        "version": "1.0.0",
        "built_at_utc": "2025-12-26T00:00:00Z",
        "files": [{"path": "payload.sql", "sha256": "0" * 64, "size": 0}],
    }
    manifest.write_bytes(canon.sercanon(payload, sort_keys=True))

    assert cutter.cut_manifest(
        manifest,
        version="1.2.3-rc.1+build.5",
        built_at_utc="2026-07-23T00:00:00Z", **_IDENTITY,
    ) == 0
    with pytest.raises(ValueError, match="release_version_invalid"):
        cutter.cut_manifest(
            manifest,
            version="01.2.3",
            built_at_utc="2026-07-23T00:00:00Z", **_IDENTITY,
        )


@pytest.mark.parametrize(
    ("mutation", "message"),
    (
        ("root", "release_manifest_root_invalid"),
        ("empty", "release_manifest_files_invalid"),
        ("extra", "release_manifest_entry_invalid"),
        ("duplicate", "release_manifest_entry_path_unsafe"),
        ("self", "release_manifest_entry_path_unsafe"),
        ("traversal", "release_manifest_entry_path_unsafe"),
        ("backslash", "release_manifest_entry_path_unsafe"),
    ),
)
def test_release_cut_rejects_manifest_roster_mutations(
    tmp_path,
    monkeypatch,
    mutation,
    message,
):
    _closed(monkeypatch)
    source = tmp_path / "payload.sql"
    source.write_bytes(b"payload\n")
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    manifest = catalog / "manifest.json"
    entry = {"path": "payload.sql", "sha256": "0" * 64, "size": 0}
    payload = {
        "root": "catalog/",
        "version": "1.0.0",
        "built_at_utc": "2025-12-26T00:00:00Z",
        "files": [entry],
    }
    if mutation == "root":
        payload["root"] = "alternate/"
    elif mutation == "empty":
        payload["files"] = []
    elif mutation == "extra":
        entry["unknown"] = True
    elif mutation == "duplicate":
        payload["files"].append(dict(entry))
    elif mutation == "self":
        entry["path"] = "catalog/manifest.json"
    elif mutation == "backslash":
        entry["path"] = "catalog\\payload.sql"
    else:
        entry["path"] = "../outside"
    manifest.write_bytes(canon.sercanon(payload, sort_keys=True))

    with pytest.raises(ValueError, match=message):
        cutter.cut_manifest(
            manifest,
            version="1.0.1",
            built_at_utc="2026-07-23T00:00:00Z", **_IDENTITY,
        )


def test_release_cut_rejects_noncanonical_input(tmp_path, monkeypatch):
    _closed(monkeypatch)
    source = tmp_path / "payload.sql"
    source.write_bytes(b"payload\n")
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    manifest = catalog / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "root": "catalog/",
                "version": "1.0.0",
                "built_at_utc": "2025-12-26T00:00:00Z",
                "files": [
                    {"path": "payload.sql", "sha256": "0" * 64, "size": 0}
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="release_manifest_not_canonical"):
        cutter.cut_manifest(
            manifest,
            version="1.0.1",
            built_at_utc="2026-07-23T00:00:00Z", **_IDENTITY,
        )


def test_release_cut_rejects_symlinked_source(tmp_path, monkeypatch):
    _closed(monkeypatch)
    source = tmp_path / "payload.sql"
    source.write_bytes(b"payload\n")
    linked = tmp_path / "linked.sql"
    linked.symlink_to(source.name)
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    manifest = catalog / "manifest.json"
    manifest.write_bytes(
        canon.sercanon(
            {
                "root": "catalog/",
                "version": "1.0.0",
                "built_at_utc": "2025-12-26T00:00:00Z",
                "files": [
                    {"path": "linked.sql", "sha256": "0" * 64, "size": 0}
                ],
            },
            sort_keys=True,
        )
    )

    with pytest.raises(ValueError, match="release_manifest_source_symlink"):
        cutter.cut_manifest(
            manifest,
            version="1.0.1",
            built_at_utc="2026-07-23T00:00:00Z", **_IDENTITY,
        )


def test_release_cut_private_publisher_receives_validated_bytes_and_check_never_calls_it(tmp_path, monkeypatch):
    _closed(monkeypatch)
    source = tmp_path / "payload.sql"
    source.write_bytes(b"actual callback source\n")
    manifest = tmp_path / "catalog/manifest.json"
    manifest.parent.mkdir()
    original = canon.sercanon({
        "root": "catalog/", "version": "1.0.0", "built_at_utc": "2025-12-26T00:00:00Z",
        "files": [{"path": "payload.sql", "sha256": "0" * 64, "size": 0}],
    }, sort_keys=True)
    manifest.write_bytes(original)
    before = manifest.read_bytes(), manifest.stat().st_mtime_ns
    publications = []

    def publisher(path, content):
        publications.append((path, content))

    inputs = {"version": "1.0.1", "built_at_utc": "2026-07-23T00:00:00Z", **_IDENTITY, "_publish": publisher}
    assert cutter.cut_manifest(manifest, check=True, **inputs) == 1
    assert not publications
    assert (manifest.read_bytes(), manifest.stat().st_mtime_ns) == before
    assert cutter.cut_manifest(manifest, **inputs) == 0
    assert len(publications) == 1
    path, content = publications[0]
    assert path == manifest
    rendered = json.loads(content)
    assert rendered["version"] == inputs["version"]
    assert rendered["built_at_utc"] == inputs["built_at_utc"]
    assert rendered["files"] == [{"path": "payload.sql", "sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "size": len(source.read_bytes())}]
    assert content == canon.sercanon(rendered, sort_keys=True)
    assert (manifest.read_bytes(), manifest.stat().st_mtime_ns) == before
    # Only the injected publisher performs publication; the cutter must neither
    # bypass it nor invoke it when verifying an already current manifest.
    manifest.write_bytes(content)
    before = manifest.read_bytes(), manifest.stat().st_mtime_ns
    assert cutter.cut_manifest(manifest, check=True, **inputs) == 0
    assert len(publications) == 1
    assert (manifest.read_bytes(), manifest.stat().st_mtime_ns) == before


def test_refresh_cut_validates_member_format_without_a_roster(tmp_path, monkeypatch):
    """Format validation precedes hashing in both modes; an unsupported member refuses."""
    _closed(monkeypatch)
    source = tmp_path / "payload.txt"
    source.write_bytes(b"payload\n")
    manifest = tmp_path / "catalog/manifest.json"
    manifest.parent.mkdir()
    original = canon.sercanon({
        "root": "catalog/", "version": "1.0.0", "built_at_utc": "2025-12-26T00:00:00Z",
        "files": [{"path": "payload.txt", "sha256": "0" * 64, "size": 0}],
    }, sort_keys=True)
    manifest.write_bytes(original)

    with pytest.raises(
        ValueError,
        match="release_manifest_member_format_invalid:payload.txt:UNSUPPORTED_MEMBER_FORMAT",
    ):
        cutter.cut_manifest(manifest, version="1.0.1", built_at_utc="2026-07-23T00:00:00Z", **_IDENTITY)
    assert manifest.read_bytes() == original


def test_roster_cut_constructs_exactly_the_admitted_roster(tmp_path, monkeypatch) -> None:
    # HDE-EPIC043 WU-PR-09: the switched admission admits only the v2 candidate
    # release (through the test-only roster route of tests/config/helpers.py).  The
    # cut is roster-parametric; since the v2 cut (WU-PR-10) the candidate roster is
    # the admitted roster, so the pin reads its length rather than a literal.
    _closed(monkeypatch)
    complete_root = synthetic_v2_candidate_root(tmp_path)
    roster = v2_candidate_roster()
    helper_manifest = (complete_root / "catalog/manifest.json").read_bytes()
    manifest = _baseline_manifest(complete_root)
    assert cutter.cut_manifest(manifest, roster=roster, check=True, **_CUT) == 1
    assert cutter.cut_manifest(manifest, roster=roster, **_CUT) == 0

    raw = manifest.read_bytes()
    payload = json.loads(raw)
    assert set(payload) == {"root", "version", "built_at_utc", "files", "build_commit", "emitter_sha256"}
    assert payload["root"] == "catalog/"
    assert payload["version"] == ADMITTED_RELEASE_VERSION
    assert payload["built_at_utc"] == ADMITTED_RELEASE_BUILT_AT_UTC
    assert len(payload["files"]) == len(roster)
    assert tuple(row["path"] for row in payload["files"]) == roster
    assert "catalog/manifest.json" not in {row["path"] for row in payload["files"]}
    for row in payload["files"]:
        body = (complete_root / row["path"]).read_bytes()
        assert set(row) == {"path", "sha256", "size"}
        assert row["sha256"] == hashlib.sha256(body).hexdigest()
        assert row["size"] == len(body)
    assert raw == canon.sercanon(payload, sort_keys=True)
    assert raw == helper_manifest
    release_id = hashlib.sha256(raw).hexdigest()
    assert _manifest_release_id_from_bytes(raw) == release_id
    # Fixed point in both modes; a later member change breaks it.
    assert cutter.cut_manifest(manifest, roster=roster, check=True, **_CUT) == 0
    assert cutter.cut_manifest(manifest, check=True, **_CUT) == 0
    assert manifest.read_bytes() == raw
    with v2_candidate_roster_admission():
        assert _load_active_mechanics_bundle_from_root(complete_root).release_id == release_id
    member = complete_root / "migrations/005_identity.sql"
    member.write_bytes(member.read_bytes() + b"-- changed\n")
    assert cutter.cut_manifest(manifest, roster=roster, check=True, **_CUT) == 1


def test_roster_cut_refuses_each_missing_member_in_turn(complete_root: Path) -> None:
    manifest = _baseline_manifest(complete_root)
    before = manifest.read_bytes()
    for name in ADMITTED_RELEASE_ROSTER:
        member = complete_root / name
        body = member.read_bytes()
        member.unlink()
        with pytest.raises(ValueError, match="release_manifest_source_missing"):
            cutter.cut_manifest(manifest, roster=ADMITTED_RELEASE_ROSTER, **_CUT)
        assert manifest.read_bytes() == before
        member.write_bytes(body)
    assert cutter.cut_manifest(manifest, roster=ADMITTED_RELEASE_ROSTER, **_CUT) == 0


def test_roster_cut_refuses_a_non_input_extra_row(complete_root: Path) -> None:
    extra = complete_root / "extra/member.sql"
    extra.parent.mkdir()
    extra.write_bytes(b"select 1;\n")
    manifest = _baseline_manifest(complete_root, (*_PRE_PR06_MEMBERS, "extra/member.sql"))
    before = manifest.read_bytes()
    with pytest.raises(ValueError, match="release_manifest_extra_member:extra/member.sql"):
        cutter.cut_manifest(manifest, roster=ADMITTED_RELEASE_ROSTER, **_CUT)
    assert manifest.read_bytes() == before
    # Without a roster the existing rows are refreshed exactly as before.
    assert cutter.cut_manifest(manifest, **_CUT) == 0
    assert "extra/member.sql" in {row["path"] for row in json.loads(manifest.read_bytes())["files"]}


@pytest.mark.parametrize(
    "roster",
    (
        (),
        tuple(sorted((*ADMITTED_RELEASE_ROSTER, ADMITTED_RELEASE_ROSTER[0]))),
        tuple(reversed(ADMITTED_RELEASE_ROSTER)),
        ("/" + ADMITTED_RELEASE_ROSTER[0], *ADMITTED_RELEASE_ROSTER[1:]),
        tuple(sorted((*ADMITTED_RELEASE_ROSTER, "../outside.json"))),
        tuple(sorted((*ADMITTED_RELEASE_ROSTER, "catalog/manifest.json"))),
        tuple(sorted((*ADMITTED_RELEASE_ROSTER, "engine\\core\\core.py"))),
        tuple(sorted((*ADMITTED_RELEASE_ROSTER, ""))),
        tuple(sorted((*ADMITTED_RELEASE_ROSTER, "schemas/ü.json"))),
        (*ADMITTED_RELEASE_ROSTER[:-1], 42),
    ),
    ids=(
        "empty",
        "duplicate",
        "unsorted",
        "absolute",
        "traversal",
        "self_listing",
        "backslash",
        "empty_path",
        "non_ascii",
        "non_string",
    ),
)
def test_roster_cut_refuses_invalid_rosters(complete_root: Path, roster) -> None:
    manifest = _baseline_manifest(complete_root)
    before = manifest.read_bytes()
    with pytest.raises(ValueError, match="release_manifest_roster_invalid"):
        cutter.cut_manifest(manifest, roster=roster, **_CUT)
    assert manifest.read_bytes() == before


@pytest.mark.parametrize(
    ("path", "mutate", "code"),
    (
        (
            "schemas/gates_v1.schema.json",
            lambda raw: json.dumps(json.loads(raw), indent=2).encode("utf-8") + b"\n",
            "NONCANONICAL_JSON",
        ),
        ("math/thresholds.json", lambda raw: b"\xef\xbb\xbf" + raw, "INVALID_UTF8"),
        ("catalog/magic10.json", lambda raw: raw[:-1] + b"\xff\n", "INVALID_JSON"),
        ("engine/core/core.py", lambda raw: raw.rstrip(b"\n"), "INVALID_MEMBER_FINAL_LF"),
        ("engine/core/core.py", lambda raw: raw.rstrip(b"\n") + b"\n\n", "INVALID_MEMBER_FINAL_LF"),
        ("migrations/005_identity.sql", lambda raw: raw.replace(b"\n", b"\r\n"), "INVALID_MEMBER_FINAL_LF"),
        ("engine/cli/main.py", lambda raw: b"\xef\xbb\xbf" + raw, "INVALID_UTF8"),
        ("engine/cli/main.py", lambda raw: raw[:-1] + b"\xff\n", "INVALID_UTF8"),
        ("engine/bodygraph/gates.py", lambda raw: b"def broken(:\n", "INVALID_PYTHON_MEMBER"),
        ("migrations/005_identity.sql", lambda raw: b"\n", "EMPTY_MEMBER"),
    ),
    ids=(
        "noncanonical_json",
        "json_bom",
        "json_invalid_utf8",
        "py_missing_final_lf",
        "py_double_final_lf",
        "sql_crlf",
        "py_bom",
        "py_invalid_utf8",
        "py_syntax",
        "sql_empty",
    ),
)
def test_cut_refuses_members_that_fail_their_owning_format_before_hashing(
    complete_root: Path, path: str, mutate, code: str
) -> None:
    manifest = _baseline_manifest(complete_root)
    before = manifest.read_bytes()
    member = complete_root / path
    member.write_bytes(mutate(member.read_bytes()))
    with pytest.raises(
        ValueError,
        match=f"release_manifest_member_format_invalid:{re.escape(path)}:{code}",
    ):
        cutter.cut_manifest(manifest, roster=ADMITTED_RELEASE_ROSTER, **_CUT)
    assert manifest.read_bytes() == before


def test_roster_cut_refuses_a_symlinked_member(complete_root: Path) -> None:
    manifest = _baseline_manifest(complete_root)
    member = complete_root / "math/thresholds.json"
    real = complete_root / "math/thresholds.real.json"
    member.rename(real)
    member.symlink_to(real.name)
    with pytest.raises(ValueError, match="release_manifest_source_symlink"):
        cutter.cut_manifest(manifest, roster=ADMITTED_RELEASE_ROSTER, **_CUT)


def test_roster_check_mode_never_writes_and_publisher_receives_the_constructed_membership(
    complete_root: Path,
) -> None:
    manifest = _baseline_manifest(complete_root)
    before = manifest.read_bytes(), manifest.stat().st_mtime_ns
    publications = []

    def publisher(path, content):
        publications.append((path, content))

    assert cutter.cut_manifest(
        manifest, roster=ADMITTED_RELEASE_ROSTER, check=True, _publish=publisher, **_CUT
    ) == 1
    assert not publications
    assert (manifest.read_bytes(), manifest.stat().st_mtime_ns) == before
    assert cutter.cut_manifest(
        manifest, roster=ADMITTED_RELEASE_ROSTER, _publish=publisher, **_CUT
    ) == 0
    assert len(publications) == 1
    path, content = publications[0]
    assert path == manifest
    rendered = json.loads(content)
    assert tuple(row["path"] for row in rendered["files"]) == ADMITTED_RELEASE_ROSTER
    assert content == canon.sercanon(rendered, sort_keys=True)
    assert (manifest.read_bytes(), manifest.stat().st_mtime_ns) == before


def test_cli_roster_flag_cuts_the_admission_roster_and_reports_failures_on_stderr(
    complete_root: Path, capsys, cli_identity
) -> None:
    manifest = _baseline_manifest(complete_root)
    argv = [
        "--manifest", str(manifest),
        "--version", ADMITTED_RELEASE_VERSION,
        "--built-at-utc", ADMITTED_RELEASE_BUILT_AT_UTC,
    ]
    assert cutter.main([*argv, "--check", "--roster-from-admission"]) == 1
    assert cutter.main([*argv, "--roster-from-admission"]) == 0
    payload = json.loads(manifest.read_bytes())
    assert tuple(row["path"] for row in payload["files"]) == ADMITTED_RELEASE_ROSTER
    assert cutter.main([*argv, "--check", "--roster-from-admission"]) == 0
    assert cutter.main([*argv, "--check"]) == 0
    (complete_root / "math/thresholds.json").unlink()
    assert cutter.main([*argv, "--check", "--roster-from-admission"]) == 1
    assert "RELEASE_MANIFEST_CUT_FAILED:release_manifest_source_missing" in capsys.readouterr().err


# --- HDE-CRD-0002 WU-PR-05 (S19-F08): the cutter refuses a row whose path has a control character,
# without echoing it ---------------------------------------------------------------------------------

_S19_CONTROL_PATHS = ["a\x00b.json", "a\nb.json", "a\rb.json", "a\tb.json", "a\x7fb.json", "catalog/x\n.json"]


def _s19_manifest(path: str) -> dict:
    return {
        "root": "catalog/",
        "version": "1.3.0",
        "built_at_utc": "2026-08-24T18:04:49Z",
        "files": [{"path": path, "sha256": "zz", "size": 0}],
    }


@pytest.mark.parametrize("path", _S19_CONTROL_PATHS, ids=repr)
def test_s19_cutter_refuses_a_row_with_a_control_character_without_echoing_it(path, tmp_path, monkeypatch):
    _closed(monkeypatch)
    manifest = tmp_path / "catalog" / "manifest.json"
    manifest.parent.mkdir()
    manifest.write_bytes(canon.sercanon(_s19_manifest(path), sort_keys=True))
    assert cutter._path_unsafe(path, "catalog/manifest.json") is True
    with pytest.raises(ValueError) as caught:
        cutter.cut_manifest(manifest, version="1.3.0", built_at_utc="2026-08-24T18:04:49Z", **_IDENTITY, check=True, roster=["catalog/b.json"])
    assert str(caught.value) == "release_manifest_entry_path_unsafe"


# --- HDE-EPIC043 WU-PR-10 (HDE-DIST008.2): the roster mode drops only a declared retired row -------
# The cutter's closed RETIRED_RELEASE_MEMBERS list is applied only with a roster; a retired path
# absent from the existing manifest is a no-op, and a retired row's bytes are never read.

_RETIRED = "retired/old_member.json"


def _retired_root(complete_root: Path) -> Path:
    retired = complete_root / _RETIRED
    retired.parent.mkdir(parents=True, exist_ok=True)
    retired.write_bytes(b"{}\n")
    return _baseline_manifest(complete_root, (*_PRE_PR06_MEMBERS, _RETIRED))


def _rows(manifest: Path) -> tuple[str, ...]:
    return tuple(row["path"] for row in json.loads(manifest.read_bytes())["files"])


def test_roster_cut_drops_a_declared_retired_row_and_reaches_a_fixed_point(complete_root: Path) -> None:
    manifest = _retired_root(complete_root)
    assert cutter.cut_manifest(manifest, roster=ADMITTED_RELEASE_ROSTER, retired={_RETIRED}, check=True, **_CUT) == 1
    assert cutter.cut_manifest(manifest, roster=ADMITTED_RELEASE_ROSTER, retired={_RETIRED}, **_CUT) == 0
    raw = manifest.read_bytes()
    assert _rows(manifest) == ADMITTED_RELEASE_ROSTER and _RETIRED not in _rows(manifest)
    assert raw == canon.sercanon(json.loads(raw), sort_keys=True)
    # The retired row's bytes are never read: the drop and its fixed point survive the file's deletion.
    (complete_root / _RETIRED).unlink()
    assert cutter.cut_manifest(manifest, roster=ADMITTED_RELEASE_ROSTER, retired={_RETIRED}, check=True, **_CUT) == 0
    assert cutter.cut_manifest(manifest, roster=ADMITTED_RELEASE_ROSTER, retired={_RETIRED}, **_CUT) == 0
    assert cutter.cut_manifest(manifest, roster=ADMITTED_RELEASE_ROSTER, check=True, **_CUT) == 0
    assert cutter.cut_manifest(manifest, check=True, **_CUT) == 0
    assert manifest.read_bytes() == raw


def test_roster_cut_with_a_retirement_still_refuses_an_undeclared_extra_row(complete_root: Path) -> None:
    extra = complete_root / "extra/member.sql"
    extra.parent.mkdir()
    extra.write_bytes(b"select 1;\n")
    (complete_root / _RETIRED).parent.mkdir(parents=True, exist_ok=True)
    (complete_root / _RETIRED).write_bytes(b"{}\n")
    manifest = _baseline_manifest(complete_root, (*_PRE_PR06_MEMBERS, _RETIRED, "extra/member.sql"))
    before = manifest.read_bytes()
    for check in (False, True):
        with pytest.raises(ValueError) as caught:
            cutter.cut_manifest(manifest, roster=ADMITTED_RELEASE_ROSTER, retired={_RETIRED}, check=check, **_CUT)
        assert str(caught.value) == "release_manifest_extra_member:extra/member.sql"
    assert manifest.read_bytes() == before


def test_roster_cut_refuses_a_retired_path_the_roster_still_lists(complete_root: Path) -> None:
    manifest = _baseline_manifest(complete_root)
    before = manifest.read_bytes()
    listed = ADMITTED_RELEASE_ROSTER[0]
    with pytest.raises(ValueError) as caught:
        cutter.cut_manifest(manifest, roster=ADMITTED_RELEASE_ROSTER, retired={listed}, **_CUT)
    assert str(caught.value) == f"release_manifest_retired_member_in_roster:{listed}"
    assert manifest.read_bytes() == before


def test_refresh_cut_never_drops_a_row(complete_root: Path) -> None:
    manifest = _retired_root(complete_root)
    before = manifest.read_bytes()
    for check in (False, True):
        with pytest.raises(ValueError) as caught:
            cutter.cut_manifest(manifest, retired={_RETIRED}, check=check, **_CUT)
        assert str(caught.value) == "release_manifest_retired_requires_roster"
    assert manifest.read_bytes() == before
    assert cutter.cut_manifest(manifest, **_CUT) == 0
    assert _RETIRED in _rows(manifest)


@pytest.mark.parametrize(
    "retired",
    (
        ("/abs.json",),
        ("../outside.json",),
        ("catalog/manifest.json",),
        ("a\\b.json",),
        ("",),
        ("schemas/\u00fc.json",),
        (42,),
        ("a.json", "a.json"),
    ),
    ids=("absolute", "traversal", "self_listing", "backslash", "empty_path", "non_ascii", "non_string", "duplicate"),
)
def test_roster_cut_refuses_an_invalid_retirement_list(complete_root: Path, retired) -> None:
    manifest = _baseline_manifest(complete_root)
    before = manifest.read_bytes()
    for roster in (ADMITTED_RELEASE_ROSTER, None):
        with pytest.raises(ValueError) as caught:
            cutter.cut_manifest(manifest, roster=roster, retired=retired, **_CUT)
        assert str(caught.value) == "release_manifest_retired_invalid"
    assert manifest.read_bytes() == before


def test_cutter_retirement_list_is_closed_and_disjoint_from_the_admitted_roster() -> None:
    assert cutter.RETIRED_RELEASE_MEMBERS == (
        "catalog/magic10_mechanics_v1.json",
        "engine/magic10/calculators.py",
        "engine/magic10/composite.py",
        "engine/magic10/signals.py",
        "schemas/magic10_compat_result_v1.schema.json",
        "schemas/magic10_mechanics_v1.schema.json",
        "schemas/magic10_result_v1.schema.json",
    )
    assert list(cutter.RETIRED_RELEASE_MEMBERS) == sorted(set(cutter.RETIRED_RELEASE_MEMBERS))
    assert not set(cutter.RETIRED_RELEASE_MEMBERS) & set(ADMITTED_RELEASE_ROSTER)
    # The cut manifest carries none of them (the real cut applied the list).
    admitted = json.loads((Path(cutter.ROOT) / "catalog/manifest.json").read_bytes())
    assert not set(cutter.RETIRED_RELEASE_MEMBERS) & {row["path"] for row in admitted["files"]}
    # The cutter is in the production import closure; its list is a set display, so the cutover
    # guard's P2 does not read it as naming the v1 configuration.
    assert not m10_cutover_guard._names_v1_configuration(ast.parse(Path(cutter.__file__).read_text(encoding="utf-8")))


def test_cli_applies_the_retirement_list_only_with_the_roster_flag(complete_root: Path, cli_identity) -> None:
    # The real closed list, over synthetic bytes in its seven paths of the prior release.
    for name in cutter.RETIRED_RELEASE_MEMBERS:
        member = complete_root / name
        member.parent.mkdir(parents=True, exist_ok=True)
        member.write_bytes(b"{}\n" if name.endswith(".json") else b"# retired release member\n")
    manifest = _baseline_manifest(complete_root, (*_PRE_PR06_MEMBERS, *cutter.RETIRED_RELEASE_MEMBERS))
    argv = ["--manifest", str(manifest), "--version", ADMITTED_RELEASE_VERSION,
            "--built-at-utc", ADMITTED_RELEASE_BUILT_AT_UTC]
    assert cutter.main(argv) == 0
    assert set(cutter.RETIRED_RELEASE_MEMBERS) <= set(_rows(manifest))
    assert cutter.main([*argv, "--check", "--roster-from-admission"]) == 1
    assert cutter.main([*argv, "--roster-from-admission"]) == 0
    assert _rows(manifest) == ADMITTED_RELEASE_ROSTER
    for name in cutter.RETIRED_RELEASE_MEMBERS:
        (complete_root / name).unlink()
    assert cutter.main([*argv, "--check", "--roster-from-admission"]) == 0
    assert cutter.main([*argv, "--check"]) == 0


def _git(root: Path, *args: str) -> str:
    import subprocess

    return subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        capture_output=True,
        check=True,
        text=True,
    ).stdout.strip()


def _single_member_manifest(root: Path) -> Path:
    (root / "payload.sql").write_bytes(b"new release bytes\n")
    manifest = root / "catalog/manifest.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_bytes(
        canon.sercanon(
            {
                "root": "catalog/",
                "version": "1.0.0",
                "built_at_utc": "2025-12-26T00:00:00Z",
                "files": [{"path": "payload.sql", "sha256": "0" * 64, "size": 0}],
            },
            sort_keys=True,
        )
    )
    return manifest


def test_cut_records_the_clean_head_and_refuses_a_dirty_or_missing_checkout(tmp_path, monkeypatch):
    # HDE-CRD-0004 S09 (IF-4): a write records `git rev-parse HEAD` of a clean tree.
    _closed(monkeypatch)
    with pytest.raises(ValueError, match="release_cut_head_unavailable"):
        cutter.clean_head_commit(tmp_path)
    _single_member_manifest(tmp_path)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "c_b")
    head = _git(tmp_path, "rev-parse", "HEAD")
    assert re.fullmatch(r"[0-9a-f]{40}", head)
    assert cutter.clean_head_commit(tmp_path) == head

    (tmp_path / "payload.sql").write_bytes(b"changed\n")
    with pytest.raises(ValueError, match="release_cut_tree_dirty"):
        cutter.clean_head_commit(tmp_path)
    _git(tmp_path, "checkout", "-q", "--", "payload.sql")
    (tmp_path / "untracked.txt").write_bytes(b"x\n")
    with pytest.raises(ValueError, match="release_cut_tree_dirty"):
        cutter.clean_head_commit(tmp_path)


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("build_commit", "9479d28", "release_manifest_build_commit_invalid"),
        ("build_commit", "A" * 40, "release_manifest_build_commit_invalid"),
        ("build_commit", "0" * 41, "release_manifest_build_commit_invalid"),
        ("emitter_sha256", "c" * 63, "release_manifest_emitter_sha256_invalid"),
        ("emitter_sha256", "C" * 64, "release_manifest_emitter_sha256_invalid"),
    ],
)
def test_cut_refuses_a_malformed_build_commit_or_emitter_digest(tmp_path, monkeypatch, field, value, code):
    _closed(monkeypatch)
    manifest = _single_member_manifest(tmp_path)
    before = manifest.read_bytes()
    with pytest.raises(ValueError, match=code):
        cutter.cut_manifest(manifest, version="1.1.0", built_at_utc="2026-07-23T00:00:00Z", **dict(_IDENTITY, **{field: value}))
    assert manifest.read_bytes() == before


def test_check_verifies_the_recorded_identity_without_git(tmp_path, monkeypatch):
    # The canonical-JSON gate calls check mode in a copied root with no repository.
    _closed(monkeypatch)
    manifest = _single_member_manifest(tmp_path)
    assert cutter.cut_manifest(manifest, version="1.1.0", built_at_utc="2026-07-23T00:00:00Z", **_IDENTITY) == 0
    written = manifest.read_bytes()
    assert not (tmp_path / ".git").exists()
    assert cutter.cut_manifest(
        manifest, version="1.1.0", built_at_utc="2026-07-23T00:00:00Z",
        emitter_sha256=_EMITTER_SHA256, check=True,
    ) == 0
    assert cutter.cut_manifest(
        manifest, version="1.1.0", built_at_utc="2026-07-23T00:00:00Z",
        emitter_sha256="f" * 64, check=True,
    ) == 1
    assert manifest.read_bytes() == written


def test_emitter_digest_is_the_ec10_derivation_of_the_emitter_members(tmp_path):
    root = Path(__file__).resolve().parents[2]
    lines = "".join(
        f"{name} {hashlib.sha256((root / name).read_bytes()).hexdigest()}\n"
        for name in sorted(("engine/presenter/emitter.py", "engine/runtime/public.py"))
    )
    expected = hashlib.sha256(lines.encode("ascii")).hexdigest()
    assert cutter.emitter_sha256_from_sources(root) == expected == _EMITTER_SHA256
    with pytest.raises(ValueError, match="release_manifest_emitter_source_missing"):
        cutter.emitter_sha256_from_sources(tmp_path)
