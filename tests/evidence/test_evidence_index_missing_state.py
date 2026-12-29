from __future__ import annotations

import json
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
IGNORES = shutil.ignore_patterns(
    ".git", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".venv", "__pycache__"
)
ENV = {
    **os.environ,
    "ALLOW_NETWORK": "0",
    "APP_ENV": "dev",
    "LANG": "C",
    "LC_ALL": "C",
    "PYTHONDONTWRITEBYTECODE": "1",
    "SAFE_MODE": "1",
    "TZ": "UTC",
}
CRD_ROOT = "audit/qa/hde-crd-0001"
CRD_KEY = "audit.qa.hde_crd_0001"
CRD_FIXTURE_PROGRAM = '''
import json
import os
import subprocess
import sys
from pathlib import Path
from tools.evidence import update_evidence_index as writer
from tools.qa import qa_harness as qa

assert writer.ROOT == Path.cwd(), "fixture must import its own complete updater"
config = qa.HarnessConfig(crd_id="HDE-CRD-0001", repo_root=writer.ROOT)
timestamp = "2026-01-01T00:00:00Z"  # deterministic fixture timestamp, not live QA

def observed(check_id="current", *, fail=False):
    command = (sys.executable, "-c", "raise SystemExit(1)" if fail else "raise SystemExit(0)")
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    return qa.CheckResult(
        check_id, qa.Status.FAIL_BEHAVIOR if completed.returncode else qa.Status.PASS,
        status_reason="fixture command exited 1" if completed.returncode else "",
        command=command, command_provenance="executed child command in an isolated test repository",
        exit_code=completed.returncode, output=completed.stdout + completed.stderr,
    )

def publish(results=None, **kwargs):
    return writer.publish_crd_check_family(
        config, results if results is not None else (observed(),),
        captured_at_utc=timestamp, **kwargs,
    )
'''
SKELETON = (
    "docs/evidence/INDEX.json",
    "docs/evidence/INDEX.json.path_proof.txt",
    "docs/evidence/INDEX.sha256",
    "docs/evidence/INDEX.sha256.path_proof.txt",
    "artifacts/evidence_index.jsonl",
    "artifacts/evidence_index.jsonl.path_proof.txt",
    "artifacts/evidence_index.jsonl.sha256",
    "artifacts/evidence_index.jsonl.sha256.path_proof.txt",
    "audit/gates/topology/orientation_demo.txt",
    "audit/gates/topology/orientation_demo.txt.path_proof.txt",
)


def _run(repo: Path, relative: str, *args: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, relative, *args]
    if relative.endswith("check_evidence_index_hash.sh"):
        command = [relative, *args]
    return subprocess.run(
        command,
        cwd=repo,
        env=ENV,
        capture_output=True,
        text=True,
        check=False,
    )


def _success(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, result.stdout + result.stderr


def _commit_copy(repo: Path) -> None:
    # HDE-CRD-0004 S09 (IF-4): a manifest write records HEAD of a clean
    # checkout, so the copied tree is committed before the cut.
    for args in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "copy")):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
             "-c", "commit.gpgsign=false", *args],
            cwd=repo, env=ENV, capture_output=True, text=True, check=True,
        )


def _checks(repo: Path) -> None:
    for command, args in (
        ("tools/evidence/update_evidence_index.py", ("--check",)),
        ("tools/evidence/orientation_demo.py", ("--check",)),
        ("ci/checks/check_mirror_schema.sh", ()),
        ("tools/evidence/validate_evidence_paths.py", ()),
        ("ci/checks/check_evidence_index_hash.sh", ()),
        ("tools/evidence/check_lf_endings.py", ()),
    ):
        _success(_run(repo, command, *args))


def _snapshot(repo: Path) -> dict[str, tuple[bytes, int]]:
    return {
        relative: (
            (repo / relative).read_bytes(),
            stat.S_IMODE((repo / relative).stat().st_mode),
        )
        for relative in SKELETON
        if (repo / relative).exists()
    }


def _strip_from_copy(repo: Path, *relatives: str) -> None:
    """Build an absent state in a copy: remove each path, its proof and its rows.

    Each relative path is a file or a directory tree. Its Index rows (the path
    itself or anything under it) leave the seed ledger too, because the updater
    refuses a row whose file is absent. The real owner then regenerates the
    complete coherent skeleton and validates that state.
    """
    for relative in relatives:
        target = repo / relative
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink(missing_ok=True)
            (repo / (relative + ".path_proof.txt")).unlink(missing_ok=True)
    index = repo / "docs/evidence/INDEX.json"
    rows = json.loads(index.read_bytes())
    rows = [
        row for row in rows
        if not any(
            row["discovered_physical_path"] == relative
            or row["discovered_physical_path"].startswith(relative + "/")
            for relative in relatives
        )
    ]
    index.write_text(json.dumps(rows, sort_keys=True, separators=(",", ":")) + "\n")
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))


def test_orientation_compatibility_write_is_idempotent_after_updater(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)

    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    before = _snapshot(repo)
    _success(_run(repo, "tools/evidence/orientation_demo.py"))
    assert _snapshot(repo) == before
    _checks(repo)
    assert _snapshot(repo) == before


def test_updater_recovers_missing_governed_doc_delta_proof_in_one_write(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)

    primary = repo / "audit/docdeltas/hde-epic039_doc_deltas.md"
    proof = repo / "audit/docdeltas/hde-epic039_doc_deltas.md.path_proof.txt"
    primary_before = (
        primary.read_bytes(),
        stat.S_IMODE(primary.stat().st_mode),
        primary.stat().st_mtime_ns,
    )
    proof.unlink()

    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    assert proof.is_file()
    assert (
        primary.read_bytes(),
        stat.S_IMODE(primary.stat().st_mode),
        primary.stat().st_mtime_ns,
    ) == primary_before

    entries = json.loads(
        (repo / "docs/evidence/INDEX.json").read_text(encoding="utf-8")
    )
    primary_entries = [
        entry
        for entry in entries
        if entry["discovered_physical_path"]
        == "audit/docdeltas/hde-epic039_doc_deltas.md"
    ]
    assert [entry["artifact_key"] for entry in primary_entries] == [
        "epic039.pr01.doc_delta"
    ]

    proof_before_checks = (
        proof.read_bytes(),
        stat.S_IMODE(proof.stat().st_mode),
    )
    _checks(repo)
    assert (
        proof.read_bytes(),
        stat.S_IMODE(proof.stat().st_mode),
    ) == proof_before_checks


# HDE-CRD-0005 WU-PR-06 (S16; the Product Owner's Q-05 decision, "retire"): the historical
# path proof beside the root manifest is retired from the live path. Its bytes stay in
# history at blob 4ddc7f699a01163dba7ade30464623c3aa6c036e.
RETIRED_MANIFEST_PATH_PROOF = "catalog/manifest.json.path_proof.txt"


def _changed_paths(repo: Path) -> list[str]:
    status = subprocess.run(
        ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
        cwd=repo, env=ENV, capture_output=True, text=True, check=True,
    )
    return [entry for entry in status.stdout.split("\0") if entry]


def test_manifest_only_release_cut_writes_no_retired_path_proof_and_stays_outside_the_evidence_graph(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)

    manifest = repo / "catalog/manifest.json"
    retired_proof = repo / RETIRED_MANIFEST_PATH_PROOF
    assert not retired_proof.exists()
    manifest_before = manifest.read_bytes()
    skeleton_before = _snapshot(repo)
    _commit_copy(repo)

    _success(
        _run(
            repo,
            "scripts/cut_release_manifest.py",
            "--version",
            "1.0.1",
            "--built-at-utc",
            "2026-08-20T00:00:00Z",
        )
    )
    assert manifest.read_bytes() != manifest_before
    # The cut writes the manifest alone: no path proof beside it, no evidence.
    assert _changed_paths(repo) == [" M catalog/manifest.json"]
    assert not retired_proof.exists()
    assert _snapshot(repo) == skeleton_before

    human_entries = json.loads(
        (repo / "docs/evidence/INDEX.json").read_text(encoding="utf-8")
    )
    mirror_entries = [
        json.loads(line)
        for line in (repo / "artifacts/evidence_index.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line
    ]
    for entries in (human_entries, mirror_entries):
        assert not any(
            entry["discovered_physical_path"] == "catalog/manifest.json"
            for entry in entries
        )

    _checks(repo)
    assert _snapshot(repo) == skeleton_before
    assert not retired_proof.exists()

    # HDE-CRD-0002 S12: no capture owner has rerun, so the updater publishes no
    # new-release label; every capture keeps the release that produced it.
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    assert _snapshot(repo) == skeleton_before
    assert not retired_proof.exists()
    assert "release 1.0.1" not in (repo / "artifacts/evidence_index.jsonl").read_text(encoding="utf-8")
    _checks(repo)


def test_updater_recovers_complete_missing_state_in_one_write(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)

    missing_families = (
        ("docs/evidence/INDEX.sha256",),
        ("docs/evidence/INDEX.sha256.path_proof.txt",),
        (
            "artifacts/evidence_index.jsonl",
            "artifacts/evidence_index.jsonl.path_proof.txt",
            "artifacts/evidence_index.jsonl.sha256",
            "artifacts/evidence_index.jsonl.sha256.path_proof.txt",
        ),
        (
            "audit/gates/topology/orientation_demo.txt",
            "audit/gates/topology/orientation_demo.txt.path_proof.txt",
        ),
    )
    for family in missing_families:
        original_modes = {
            relative: stat.S_IMODE((repo / relative).stat().st_mode)
            for relative in family
        }
        for relative in family:
            (repo / relative).unlink()
        _success(_run(repo, "tools/evidence/update_evidence_index.py"))
        assert all((repo / relative).is_file() for relative in family)
        assert {
            relative: stat.S_IMODE((repo / relative).stat().st_mode)
            for relative in family
        } == original_modes
        before_checks = _snapshot(repo)
        _checks(repo)
        assert _snapshot(repo) == before_checks

    # Check mode must fail without repairing a missing proof or changing any
    # other member of the governed skeleton.
    missing_proof = repo / "docs/evidence/INDEX.sha256.path_proof.txt"
    missing_proof.unlink()
    before_failed_check = _snapshot(repo)
    result = _run(repo, "tools/evidence/update_evidence_index.py", "--check")
    assert result.returncode != 0
    assert "MISSING_PROOF" in result.stdout + result.stderr
    assert _snapshot(repo) == before_failed_check
    assert not missing_proof.exists()
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))

    # Exercise updater-owned membership addition and removal through the real
    # index-rendering path, rather than by calling the publication helper.
    index_path = repo / "docs/evidence/INDEX.json"
    entries = json.loads(index_path.read_text(encoding="utf-8"))
    added_key = (
        "registry.registry_report",
        "artifacts/registry/registry_report.json",
    )
    removed_key = (
        "epic031.pr02.keys_only_sample",
        "artifacts/logs/keys_only.sample.jsonl",
    )
    entries = [
        entry
        for entry in entries
        if (entry["artifact_key"], entry["discovered_physical_path"]) != added_key
    ]
    entries.append(
        {
            "artifact_key": removed_key[0],
            "discovered_physical_path": removed_key[1],
        }
    )
    index_path.write_text(
        json.dumps(entries, separators=(",", ":"), sort_keys=True) + "\n",
        encoding="utf-8",
    )

    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    final_entries = json.loads(index_path.read_text(encoding="utf-8"))
    final_keys = {
        (entry["artifact_key"], entry["discovered_physical_path"])
        for entry in final_entries
    }
    assert added_key in final_keys
    assert removed_key not in final_keys
    before_checks = _snapshot(repo)
    _checks(repo)
    assert _snapshot(repo) == before_checks


@pytest.fixture
def crd_repo(tmp_path: Path) -> Path:
    """Build the tests' coherent pre-first-publication state in a copy.

    The repository retains completed CRD evidence. That history must remain in
    the real checkout, while these tests need every admitted CRD family absent
    before they exercise initial publication or deliberately construct an empty
    root. The roots are the CRDs their evidence registrations admit, so a later
    admitted CRD is covered without editing this fixture. Each root keeps only
    its registration file, which is its admission (HDE-EPIC044 WU-PR-01).
    """
    from tools.evidence import update_evidence_index as writer

    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)
    _strip_from_copy(repo, *(
        relative
        for root, _key in writer.admitted_crd_qa().values()
        for relative in _crd_root_members_but_registration(repo, root)
    ))
    return repo


def _crd_root_members_but_registration(repo: Path, root: str) -> list[str]:
    """Every member of a CRD QA root except its evidence registration file."""
    members = []
    for name in sorted(os.listdir(repo / root)):
        if name != "00_meta":
            members.append(f"{root}/{name}")
            continue
        members.extend(
            f"{root}/00_meta/{inner}"
            for inner in sorted(os.listdir(repo / root / "00_meta"))
            if inner != "evidence_registration.json"
        )
    return members


def _crd_program(repo: Path, program: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", CRD_FIXTURE_PROGRAM + "\n" + program],
        cwd=repo, env=ENV, capture_output=True, text=True, check=False,
    )


def _whole_tree_state(repo: Path, *, metadata: bool = False) -> dict[str, tuple]:
    """Include every fixture file/parent, not just the global skeleton."""
    state = {}
    for path in (repo, *repo.rglob("*")):
        relative = path.relative_to(repo).as_posix()
        info = path.lstat()
        if path.is_symlink():
            content = ("symlink", os.readlink(path))
        elif path.is_file():
            content = ("file", hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            content = ("directory",)
        state[relative] = (*content, stat.S_IMODE(info.st_mode), *((info.st_mtime_ns,) if metadata else ()))
    return state


def test_crd_governed_publication_binds_actual_records_and_is_repeatable(crd_repo):
    before = _whole_tree_state(crd_repo)
    _success(_run(crd_repo, "tools/evidence/update_evidence_index.py", "--check"))
    # Admitted, no family yet: the root holds only its registration (HDE-EPIC044 WU-PR-01).
    assert _crd_root_members_but_registration(crd_repo, CRD_ROOT) == []
    _success(_crd_program(crd_repo, '''
logs, manifest = publish((observed(), observed("retained", fail=True)))
assert logs == tuple(config.qa_root / "checks" / name / "primary.log" for name in ("current", "retained"))
assert manifest == config.qa_root / "qa_step_logs_manifest.json"
assert qa.validate_crd_check_family(config)["retained"]["status"] == "FAIL_BEHAVIOR"
'''))
    after = _whole_tree_state(crd_repo)
    # Historical primaries and unrelated proofs must not be rewritten.
    for path, prior in before.items():
        if prior[0] == "file" and path not in SKELETON:
            assert after[path] == prior, path
    entries = json.loads((crd_repo / "docs/evidence/INDEX.json").read_bytes())
    selected = [entry for entry in entries if entry["artifact_key"].startswith(CRD_KEY + ".")]
    expected_paths = {
        f"{CRD_ROOT}/qa_step_logs_manifest.json",
        f"{CRD_ROOT}/checks/current/primary.log", f"{CRD_ROOT}/checks/retained/primary.log",
    }
    assert {entry["discovered_physical_path"] for entry in selected} == expected_paths
    assert len(selected) == 3
    for entry in selected:
        assert set(entry) == {"artifact_key", "discovered_physical_path", "role"}
    mirror = [json.loads(line) for line in (crd_repo / "artifacts/evidence_index.jsonl").read_bytes().splitlines()]
    for path in expected_paths:
        row, = [row for row in mirror if row["discovered_physical_path"] == path]
        raw = (crd_repo / path).read_bytes()
        assert row["sha256"] == hashlib.sha256(raw).hexdigest()
        assert row["size_bytes"] == len(raw)
        assert row["proof_anchor"] == path + ".path_proof.txt"
        assert not {"tokens", "epic_id", "crd_id", "status"} & set(row)
        proof = dict(line.split(": ", 1) for line in (crd_repo / row["proof_anchor"]).read_text().splitlines())
        assert proof["sha256"] == row["sha256"]
        assert int(proof["size_bytes"]) == len(raw)
    _checks(crd_repo)
    _success(_crd_program(crd_repo, 'publish((observed(), observed("retained", fail=True)))'))
    assert _whole_tree_state(crd_repo) == after
    retained = (crd_repo / f"{CRD_ROOT}/checks/retained/primary.log").read_bytes()
    _success(_crd_program(crd_repo, 'publish((observed(fail=True),))'))
    manifest = json.loads((crd_repo / f"{CRD_ROOT}/qa_step_logs_manifest.json").read_bytes())
    assert manifest["current"]["status"] == "FAIL_BEHAVIOR"
    assert (crd_repo / f"{CRD_ROOT}/checks/retained/primary.log").read_bytes() == retained
    _checks(crd_repo)


def test_crd_current_manifest_reconciles_supersession_without_history_conversion(crd_repo):
    _success(_crd_program(crd_repo, 'publish()'))
    old_log = crd_repo / f"{CRD_ROOT}/checks/current/primary.log"
    old_bytes = old_log.read_bytes()
    _success(_crd_program(crd_repo, '''
qa.record_check(config, observed("replacement"), supersede_check_ids=("current",))
(config.qa_root / "unlisted.log").write_text("not admitted by discovery\\n")
other = writer.ROOT / "audit/qa/hde-crd-9999"
other.mkdir()
(other / "unlisted.log").write_text("no source-owned admission\\n")
writer.main([])
'''))
    assert old_log.read_bytes() == old_bytes
    entries = json.loads((crd_repo / "docs/evidence/INDEX.json").read_bytes())
    paths = {entry["discovered_physical_path"] for entry in entries}
    assert f"{CRD_ROOT}/checks/current/primary.log" not in paths
    assert f"{CRD_ROOT}/checks/replacement/primary.log" in paths
    assert f"{CRD_ROOT}/unlisted.log" not in paths
    assert "audit/qa/hde-crd-9999/unlisted.log" not in paths
    _checks(crd_repo)


@pytest.mark.parametrize("state", ["empty-root", "missing-indexed-root", "missing-primary", "malformed-manifest", "unrelated-broken-proof"])
def test_crd_publication_refuses_incoherent_prior_state_before_writes(crd_repo, state):
    if state in {"missing-indexed-root", "missing-primary", "malformed-manifest"}:
        _success(_crd_program(crd_repo, 'publish()'))
    if state == "empty-root":
        # The admitted root holds its registration, which is no family; a family
        # directory without its manifest is the incomplete prior state.
        (crd_repo / CRD_ROOT / "checks").mkdir()
    elif state == "missing-indexed-root":
        shutil.rmtree(crd_repo / CRD_ROOT)
    elif state == "missing-primary":
        (crd_repo / f"{CRD_ROOT}/checks/current/primary.log").unlink()
    elif state == "malformed-manifest":
        (crd_repo / f"{CRD_ROOT}/qa_step_logs_manifest.json").write_bytes(b"{}\n")
    else:
        (crd_repo / "docs/evidence/INDEX.sha256.path_proof.txt").unlink()
    before = _whole_tree_state(crd_repo, metadata=True)
    result = _crd_program(crd_repo, 'publish((observed("new"),))')
    assert result.returncode != 0
    assert "CRD" in result.stderr or "STALE_PROOF" in result.stderr or "MISSING_PROOF" in result.stderr
    assert _whole_tree_state(crd_repo, metadata=True) == before


@pytest.mark.parametrize("corruption", ["foreign-key", "foreign-path", "aliased-path", "legacy-alias", "tokens", "duplicate", "duplicate-json-key"])
def test_crd_index_admission_rejects_forgery_before_deduplication(crd_repo, corruption):
    _success(_crd_program(crd_repo, 'publish()'))
    index = crd_repo / "docs/evidence/INDEX.json"
    entries = json.loads(index.read_bytes())
    selected = next(entry for entry in entries if entry["artifact_key"].startswith(CRD_KEY + ".checks."))
    if corruption == "foreign-key":
        selected["artifact_key"] = "unrelated.forged"
    elif corruption == "foreign-path":
        selected["discovered_physical_path"] = "audit/qa/hde-crd-0002/checks/current/primary.log"
    elif corruption == "aliased-path":
        selected["artifact_key"] = "unrelated.forged"
        selected["discovered_physical_path"] = selected["discovered_physical_path"].replace("/qa/", "/./qa//")
    elif corruption == "legacy-alias":
        selected["title"] = selected.pop("artifact_key")
        selected["path"] = selected.pop("discovered_physical_path")
    elif corruption == "tokens":
        selected["tokens"] = []
    elif corruption == "duplicate":
        entries.append(dict(selected))
    raw = (json.dumps(entries, sort_keys=True, separators=(",", ":")) + "\n").encode()
    if corruption == "duplicate-json-key":
        needle = json.dumps(selected["artifact_key"]).encode()
        raw = raw.replace(b'"artifact_key":' + needle, b'"artifact_key":' + needle + b',"artifact_key":' + needle)
    index.write_bytes(raw)
    before = _whole_tree_state(crd_repo, metadata=True)
    result = _run(crd_repo, "tools/evidence/update_evidence_index.py")
    assert result.returncode != 0
    assert "CRD" in result.stderr or "duplicate" in result.stderr.lower()
    assert _whole_tree_state(crd_repo, metadata=True) == before


def test_crd_publication_refuses_foreign_scope_and_invalid_inputs(crd_repo):
    before = _whole_tree_state(crd_repo, metadata=True)
    _success(_crd_program(crd_repo, '''
cases = [
    (qa.HarnessConfig(crd_id="HDE-CRD-9999", repo_root=writer.ROOT), (observed(),)),
    (qa.HarnessConfig(crd_id="HDE-CRD-0001", repo_root=writer.ROOT / "tests"), (observed(),)),
    (config, ()), (config, (observed(), observed())), (config, (object(),)),
]
for selected, results in cases:
    try:
        writer.publish_crd_check_family(selected, results)
    except ValueError:
        pass
    else:
        raise AssertionError("unsafe publication was accepted")
'''))
    assert _whole_tree_state(crd_repo, metadata=True) == before


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("failure", ["write", "final-verifier"])
def test_crd_outer_transaction_restores_all_files_and_parents(crd_repo, existing, failure):
    if existing:
        _success(_crd_program(crd_repo, 'publish()'))
        log = crd_repo / f"{CRD_ROOT}/checks/current/primary.log"
        log.chmod(0o640)
    before = _whole_tree_state(crd_repo, metadata=True)
    _success(_crd_program(crd_repo, f'''
failure_kind = {failure!r}
original_publish = writer._publish_staged
def fail_after_earlier_writes(staged):
    assert qa.validate_crd_check_family(config)["current"]["status"] == "FAIL_BEHAVIOR"
    targets = sorted(staged, key=lambda path: path.as_posix())
    assert len(targets) > 3
    original_publish({{path: staged[path] for path in targets[:-1]}})
    assert any(path in writer._ACTIVE_WRITE_TRANSACTION.files for path in targets[:-1])
    raise OSError("injected integrity write failure after actual earlier writes")

def fail_final():
    writer._run_once(check=True)
    rows = json.loads(writer.HUMAN_INDEX.read_bytes())
    assert any(row["discovered_physical_path"].endswith("checks/new/primary.log") for row in rows)
    assert writer._ACTIVE_WRITE_TRANSACTION is not None
    raise RuntimeError("injected final verifier failure after coherent publication")

if failure_kind == "write":
    writer._publish_staged = fail_after_earlier_writes
try:
    publish((observed(fail=True), observed("new")), coherence_verifier=fail_final if failure_kind == "final-verifier" else None)
except (OSError, RuntimeError) as exc:
    assert "injected" in str(exc), str(exc)
else:
    raise AssertionError("injected failure returned publication success")
assert writer._ACTIVE_WRITE_TRANSACTION is None
assert writer._STAGED_VIEW is None
writer._run_once(check=True)
'''))
    assert _whole_tree_state(crd_repo, metadata=True) == before
    _checks(crd_repo)
    assert _whole_tree_state(crd_repo, metadata=True) == before


def test_crd_rollback_failure_retains_original_cause_and_untrustworthy_state(crd_repo):
    _success(_crd_program(crd_repo, '''
original_rollback = writer._WriteTransaction.rollback
def failed_rollback(self):
    original_rollback(self)
    raise OSError("injected rollback diagnostic")
writer._WriteTransaction.rollback = failed_rollback
def reject():
    raise RuntimeError("original final verification failure")
try:
    publish(coherence_verifier=reject)
except RuntimeError as exc:
    assert str(exc) == "EVIDENCE_INDEX_TRANSACTION_ROLLBACK_FAILED"
    assert str(exc.__cause__) == "original final verification failure"
    assert any("injected rollback diagnostic" in note for note in exc.__notes__)
else:
    raise AssertionError("failed rollback was reported as success")
assert writer._ACTIVE_WRITE_TRANSACTION is None
assert writer._STAGED_VIEW is None
'''))



# Configuration publication uses its actual owners and the complete copied
# repository. These are transaction fixtures, not QA records or a CRD client.
CONFIG_LOGS = (
    "artifacts/catalog/catalog_schema_validation.log",
    "artifacts/catalog/domain_closure_report.log",
)
CONFIG_PROGRAM = '''
import json
from pathlib import Path
from tools.config import generate_config_artifacts as coordinator
from tools.evidence import update_evidence_index as writer
assert writer.ROOT == Path.cwd(), "fixture must import its own complete updater"
def publish():
    result = coordinator.main(["--publish-family"])
    assert result in (None, 0), result
'''


def _config_program(repo: Path, program: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", CONFIG_PROGRAM + "\n" + program],
        cwd=repo, env=ENV, capture_output=True, text=True, check=False,
    )


@pytest.fixture
def config_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)
    # The fixture must begin with an actual coherent owner-produced family.
    _success(_config_program(repo, "publish()"))
    return repo


def _remove_config_catalog_fixture(repo: Path) -> None:
    """Create a coherent pre-first-generation fixture, not production evidence."""
    index = repo / "docs/evidence/INDEX.json"
    rows = json.loads(index.read_bytes())
    rows = [row for row in rows if row["discovered_physical_path"] not in CONFIG_LOGS]
    index.write_text(json.dumps(rows, sort_keys=True, separators=(",", ":")) + "\n")
    for relative in CONFIG_LOGS:
        for path in (repo / relative, repo / (relative + ".path_proof.txt")):
            path.unlink()
    catalog_dir = repo / "artifacts/catalog"
    if not any(catalog_dir.iterdir()):
        catalog_dir.rmdir()
    # The existing generic owner binds this explicitly constructed historical
    # fixture; publication itself never strips records or uses this helper.
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    _checks(repo)


def _prior_config_log_fixture(repo: Path) -> None:
    log = repo / CONFIG_LOGS[0]
    log.write_bytes(b"# Prior transaction test capture\n" + log.read_bytes())
    log.chmod(0o640)
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))


def test_config_family_publication_converges_and_preserves_unrelated_history(config_repo):
    _remove_config_catalog_fixture(config_repo)
    before = _whole_tree_state(config_repo, metadata=True)
    index_before = json.loads((config_repo / "docs/evidence/INDEX.json").read_bytes())
    mirror_before = [json.loads(line) for line in (config_repo / "artifacts/evidence_index.jsonl").read_bytes().splitlines()]
    _success(_config_program(config_repo, "publish()"))
    after = _whole_tree_state(config_repo, metadata=True)
    _success(_config_program(config_repo, '''
import hashlib
rows = json.loads(writer.HUMAN_INDEX.read_bytes())
mirror = [json.loads(line) for line in writer.MIRROR_PATH.read_bytes().splitlines()]
expected = tuple(writer.CATALOG_VALIDATION_ENTRIES)
for entry in expected:
    selected = [row for row in rows if row["artifact_key"] == entry["artifact_key"]]
    assert [writer._strip_current_release_label(row) for row in selected] == [entry]
    assert selected[0]["notes"].startswith("current-release capture: release ")
    selected_mirror, = [row for row in mirror if row["artifact_key"] == entry["artifact_key"]]
    path = writer.ROOT / entry["discovered_physical_path"]
    assert path.is_file() and path.read_bytes()
    assert selected_mirror["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert selected_mirror["size_bytes"] == len(path.read_bytes())
    assert selected_mirror["proof_anchor"] == entry["discovered_physical_path"] + ".path_proof.txt"
    assert not {"tokens", "status", "acceptance_token_satisfied"} & set(selected_mirror)
for relative in writer.CONFIG_PRIMARY_PATHS - {"catalog/manifest.json"}:
    selected = [row for row in mirror if row["discovered_physical_path"] == relative]
    assert selected, relative
    raw = (writer.ROOT / relative).read_bytes()
    for row in selected:
        assert row["sha256"] == hashlib.sha256(raw).hexdigest()
        assert row["size_bytes"] == len(raw)
        assert row["proof_anchor"] == relative + ".path_proof.txt"
'''))
    index_after = json.loads((config_repo / "docs/evidence/INDEX.json").read_bytes())
    mirror_after = [json.loads(line) for line in (config_repo / "artifacts/evidence_index.jsonl").read_bytes().splitlines()]
    assert [row for row in index_after if row["discovered_physical_path"] not in CONFIG_LOGS] == index_before
    # Existing payloads are identical in this first-registration fixture; only
    # the shared skeleton and the new catalog family can change.
    skeleton_primaries = {relative for relative in SKELETON if not relative.endswith(".path_proof.txt")}
    unrelated = lambda rows: [row for row in rows if row["discovered_physical_path"] not in skeleton_primaries | set(CONFIG_LOGS)]
    assert unrelated(mirror_after) == unrelated(mirror_before)
    allowed = set(SKELETON) | set(CONFIG_LOGS) | {relative + ".path_proof.txt" for relative in CONFIG_LOGS}
    for relative, prior in before.items():
        if prior[0] == "file" and relative not in allowed:
            assert after[relative] == prior, relative
    _checks(config_repo)
    _success(_config_program(config_repo, "publish()"))
    assert _whole_tree_state(config_repo, metadata=True) == after


@pytest.mark.parametrize("fault", ["unknown-target", "index-metadata", "mirror-metadata", "duplicate-registration", "unrelated-stale-proof"])
def test_config_family_publication_refuses_changes_outside_declared_closure(config_repo, fault):
    if fault == "duplicate-registration":
        index = config_repo / "docs/evidence/INDEX.json"
        rows = json.loads(index.read_bytes())
        rows.append(next(dict(row) for row in rows if row["discovered_physical_path"] == CONFIG_LOGS[0]))
        index.write_text(json.dumps(rows, sort_keys=True, separators=(",", ":")) + "\n")
    elif fault == "unrelated-stale-proof":
        (config_repo / "audit/docdeltas/hde-epic039_doc_deltas.md.path_proof.txt").unlink()
    before = _whole_tree_state(config_repo, metadata=True)
    result = _config_program(config_repo, f'''
fault = {fault!r}
original_run = writer._run_once
def corrupt_stage(*, check, **kwargs):
    original_run(check=check, **kwargs)
    if not check or writer._STAGED_VIEW is None:
        return
    if fault == "unknown-target":
        writer._STAGED_VIEW.stage_bytes(writer.ROOT / "artifacts/unrelated-config-delta.txt", b"outside closure\\n")
    elif fault in {{"index-metadata", "mirror-metadata"}}:
        path = writer.HUMAN_INDEX if fault == "index-metadata" else writer.MIRROR_PATH
        raw = writer._STAGED_VIEW.read_bytes(path)
        rows = json.loads(raw) if fault == "index-metadata" else [json.loads(line) for line in raw.splitlines()]
        row = next(row for row in rows if row["discovered_physical_path"] == "audit/docdeltas/hde-epic039_doc_deltas.md")
        row["notes"] = "unauthorized historical metadata change"
        body = json.dumps(rows, sort_keys=True, separators=(",", ":")) + "\\n" if fault == "index-metadata" else "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\\n" for row in rows)
        writer._STAGED_VIEW.stage_bytes(path, body.encode())
writer._run_once = corrupt_stage
publish()
''')
    assert result.returncode != 0
    assert "CONFIG_PUBLICATION_" in result.stderr or "CONFIG_CATALOG_" in result.stderr
    assert _whole_tree_state(config_repo, metadata=True) == before


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("failure", ["primary", "companion", "convergence", "final-verifier"])
def test_config_family_outer_transaction_restores_files_and_parents(config_repo, existing, failure):
    if existing:
        _prior_config_log_fixture(config_repo)
    else:
        _remove_config_catalog_fixture(config_repo)
    before = _whole_tree_state(config_repo, metadata=True)
    _success(_config_program(config_repo, f'''
failure = {failure!r}
original_adapter = writer.publish_config_family
original_publish = writer._publish_staged
original_run = writer._run_once
log = writer.ROOT / "artifacts/catalog/catalog_schema_validation.log"
prior_log = log.read_bytes() if log.exists() else None

def failed_adapter(**kwargs):
    original_produce = kwargs["produce"]
    original_verify = kwargs["verify"]
    def produce():
        original_produce()
        assert log.read_bytes() != prior_log, "fault must follow an actual primary write"
        if failure == "primary":
            raise OSError("injected primary failure after actual owner writes")
    def verify():
        original_verify()
        assert writer._ACTIVE_WRITE_TRANSACTION is not None
        if failure == "final-verifier":
            raise RuntimeError("injected final verification failure after coherent publication")
    kwargs.update(produce=produce, verify=verify)
    return original_adapter(**kwargs)

def failed_publish(staged):
    # Primary owners also use the shared atomic replacement helper. Inject
    # this fault only after the updater has prepared its ledger convergence.
    if writer.MIRROR_PATH not in staged:
        return original_publish(staged)
    changed = sorted((path for path, body in staged.items() if not path.exists() or path.read_bytes() != body), key=str)
    assert len(changed) > 2
    original_publish({{path: staged[path] for path in changed[:-1]}})
    assert any(path in writer._ACTIVE_WRITE_TRANSACTION.files for path in changed[:-1])
    raise OSError("injected companion failure after actual earlier replacements")

def failed_convergence(*, check, **kwargs):
    original_run(check=check, **kwargs)
    if check and writer._STAGED_VIEW is not None:
        raise SystemExit("injected convergence failure")

writer.publish_config_family = failed_adapter
if failure == "companion":
    writer._publish_staged = failed_publish
if failure == "convergence":
    writer._run_once = failed_convergence
try:
    publish()
except (OSError, RuntimeError, SystemExit) as exc:
    assert "injected" in str(exc), str(exc)
else:
    raise AssertionError("injected failure returned success")
assert writer._ACTIVE_WRITE_TRANSACTION is None
assert writer._STAGED_VIEW is None
writer._run_once = original_run
writer._run_once(check=True)
'''))
    assert _whole_tree_state(config_repo, metadata=True) == before
    _checks(config_repo)
    assert _whole_tree_state(config_repo, metadata=True) == before


def test_config_family_rollback_failure_retains_original_cause(config_repo):
    _success(_config_program(config_repo, '''
original_rollback = writer._WriteTransaction.rollback
original_adapter = writer.publish_config_family
def failed_rollback(self):
    original_rollback(self)
    raise OSError("injected config rollback diagnostic")
def failed_adapter(**kwargs):
    original_verify = kwargs["verify"]
    def verify():
        original_verify()
        raise RuntimeError("original config final verification failure")
    kwargs["verify"] = verify
    return original_adapter(**kwargs)
writer._WriteTransaction.rollback = failed_rollback
writer.publish_config_family = failed_adapter
try:
    publish()
except RuntimeError as exc:
    assert str(exc) == "EVIDENCE_INDEX_TRANSACTION_ROLLBACK_FAILED"
    assert str(exc.__cause__) == "original config final verification failure"
    assert any("injected config rollback diagnostic" in note for note in exc.__notes__)
else:
    raise AssertionError("failed rollback returned success")
assert writer._ACTIVE_WRITE_TRANSACTION is None
assert writer._STAGED_VIEW is None
'''))


@pytest.mark.parametrize("missing", [False, True])
def test_config_family_check_is_nonwriting_for_valid_and_missing_companion(config_repo, missing):
    if missing:
        (config_repo / (CONFIG_LOGS[0] + ".path_proof.txt")).unlink()
    before = _whole_tree_state(config_repo, metadata=True)
    result = _run(config_repo, "tools/evidence/update_evidence_index.py", "--check")
    if missing:
        assert result.returncode != 0
        assert "MISSING_PROOF" in result.stderr or "STALE_PROOF" in result.stderr
    else:
        _success(result)
        _checks(config_repo)
    assert _whole_tree_state(config_repo, metadata=True) == before


def test_config_family_rollback_preserves_concurrent_external_destination(config_repo):
    _prior_config_log_fixture(config_repo)
    before = _whole_tree_state(config_repo, metadata=True)
    external_relative = "artifacts/config_bundles/fe_bundle.json"
    _success(_config_program(config_repo, '''
original_converge = writer._converge_and_publish
external = writer.ROOT / "artifacts/config_bundles/fe_bundle.json"
external_body = b"concurrent external owner edit must survive refusal\\n"
def intervene(**kwargs):
    # This happens after actual primary owners returned, before ledger writes.
    # It deliberately bypasses the updater to represent an external editor.
    external.write_bytes(external_body)
    raise RuntimeError("injected failure after concurrent external destination edit")
writer._converge_and_publish = intervene
try:
    publish()
except RuntimeError as exc:
    assert str(exc) == "EVIDENCE_INDEX_TRANSACTION_ROLLBACK_FAILED"
    assert "concurrent external" in str(exc.__cause__)
    assert any("CONFIG_PUBLICATION_ROLLBACK_CONFLICT_PRESERVED" in note for note in exc.__notes__)
else:
    raise AssertionError("concurrent destination conflict returned success")
assert external.read_bytes() == external_body
assert writer._ACTIVE_WRITE_TRANSACTION is None
assert writer._STAGED_VIEW is None
'''))
    after = _whole_tree_state(config_repo, metadata=True)
    assert (config_repo / external_relative).read_bytes() == b"concurrent external owner edit must survive refusal\n"
    for path, state in before.items():
        if path != external_relative:
            assert after[path] == state, path
    assert set(after) == set(before)


def test_config_family_preserves_same_byte_external_replacement_after_owner_receipt(config_repo):
    _prior_config_log_fixture(config_repo)
    before = _whole_tree_state(config_repo, metadata=True)
    external_relative = "artifacts/config_bundles/fe_bundle.json"
    _success(_config_program(config_repo, '''
import os
import stat
external = writer.ROOT / "artifacts/config_bundles/fe_bundle.json"
observed = {}
def intervene(**kwargs):
    # Byte, mode and mtime equality cannot attribute this later inode to the
    # earlier owner receipt. Preserve the external replacement on refusal.
    prior = external.stat()
    temporary = external.with_name(external.name + ".external-test")
    temporary.write_bytes(external.read_bytes())
    temporary.chmod(stat.S_IMODE(prior.st_mode))
    os.utime(temporary, ns=(prior.st_atime_ns, prior.st_mtime_ns))
    os.replace(temporary, external)
    observed["inode"] = external.stat().st_ino
    observed["parent_mtime"] = external.parent.stat().st_mtime_ns
    assert observed["inode"] != prior.st_ino
    raise RuntimeError("injected failure after external same-byte replacement")
writer._converge_and_publish = intervene
try:
    publish()
except RuntimeError as exc:
    assert str(exc) == "EVIDENCE_INDEX_TRANSACTION_ROLLBACK_FAILED"
    assert "external same-byte replacement" in str(exc.__cause__)
    assert any("CONFIG_PUBLICATION_ROLLBACK_CONFLICT_PRESERVED" in note for note in exc.__notes__)
else:
    raise AssertionError("external replacement was attributed to the publisher")
assert external.stat().st_ino == observed["inode"]
assert external.parent.stat().st_mtime_ns == observed["parent_mtime"]
assert writer._ACTIVE_WRITE_TRANSACTION is None
assert writer._STAGED_VIEW is None
'''))
    after = _whole_tree_state(config_repo, metadata=True)
    protected_parents = {
        path.relative_to(config_repo).as_posix()
        for path in (config_repo / external_relative).parents
        if path == config_repo or path.is_relative_to(config_repo)
    }
    for path, state in before.items():
        if path not in protected_parents:
            assert after[path] == state, path
    assert set(after) == set(before)


@pytest.mark.parametrize("interference", ["foreign-bytes", "foreign-inode"])
def test_config_family_refuses_external_postimage_before_attribution(config_repo, interference):
    _prior_config_log_fixture(config_repo)
    before = _whole_tree_state(config_repo, metadata=True)
    external_relative = CONFIG_LOGS[0]
    _success(_config_program(config_repo, f'''
import os
import stat
interference = {interference!r}
original_replace = writer.os.replace
external = writer.ROOT / "artifacts/catalog/catalog_schema_validation.log"
observed = {{}}
def interfere(source, destination):
    original_replace(source, destination)
    if Path(destination) != external:
        return
    if interference == "foreign-bytes":
        external.write_bytes(b"concurrent post-replacement owner edit\\n")
    else:
        # Same emitted bytes do not establish ownership of a replaced inode.
        temporary = external.with_name(external.name + ".external-test")
        temporary.write_bytes(external.read_bytes())
        original_replace(temporary, external)
    metadata = external.lstat()
    observed["file"] = (external.read_bytes(), metadata.st_ino, stat.S_IMODE(metadata.st_mode), metadata.st_mtime_ns)
    observed["parent_mtime"] = external.parent.stat().st_mtime_ns
writer.os.replace = interfere
try:
    publish()
except RuntimeError as exc:
    assert str(exc) == "EVIDENCE_INDEX_TRANSACTION_ROLLBACK_FAILED"
    assert "CONFIG_PUBLICATION_POSTIMAGE_" in str(exc.__cause__)
    assert any("CONFIG_PUBLICATION_ROLLBACK_CONFLICT_PRESERVED" in note for note in exc.__notes__)
else:
    raise AssertionError("external postimage was claimed as an owned write")
assert observed, "interference must follow an actual owner replacement"
metadata = external.lstat()
assert (external.read_bytes(), metadata.st_ino, stat.S_IMODE(metadata.st_mode), metadata.st_mtime_ns) == observed["file"]
assert external.parent.stat().st_mtime_ns == observed["parent_mtime"]
assert writer._ACTIVE_WRITE_TRANSACTION is None
assert writer._STAGED_VIEW is None
'''))
    after = _whole_tree_state(config_repo, metadata=True)
    protected_parents = {path.relative_to(config_repo).as_posix() for path in (config_repo / external_relative).parents if path == config_repo or path.is_relative_to(config_repo)}
    for path, state in before.items():
        if path != external_relative and path not in protected_parents:
            assert after[path] == state, path
    assert set(after) == set(before)


def _tracked_crd_registrations(root: Path = ROOT) -> dict[str, tuple[str, str]]:
    """The CRDs whose QA evidence registration the repository tracks (HDE-CRD-0006 S08).

    Read from Git and the files alone, never from the updater under test, so a new CRD's
    registration needs no edit here and a wrong admission still fails.
    """
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", "audit/qa/hde-crd-*/00_meta/evidence_registration.json"],
        cwd=root, env=ENV, capture_output=True, text=True, check=True,
    ).stdout.split("\0")
    registered = {}
    for path in filter(None, listed):
        folder = path.split("/")[2]
        document = json.loads((root / path).read_bytes())
        assert re.fullmatch(r"hde-crd-[0-9]{4,}", folder), path
        assert document["schema_version"] == "evidence_registration.v1", path
        assert document["change_id"] == folder.upper(), path
        registered[document["change_id"]] = (f"audit/qa/{folder}", "audit.qa." + folder.replace("-", "_"))
    assert registered
    return registered


def test_the_expected_crds_follow_the_tracked_registrations(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    for change_dir in ("hde-crd-0001", "hde-crd-0002"):
        _write_registration(repo, change_dir, _registration(change_dir.upper(), []))
    _commit_copy(repo)
    first = ("audit/qa/hde-crd-0001", "audit.qa.hde_crd_0001")
    second = ("audit/qa/hde-crd-0002", "audit.qa.hde_crd_0002")
    assert _tracked_crd_registrations(repo) == {"HDE-CRD-0001": first, "HDE-CRD-0002": second}

    def git_add() -> None:
        subprocess.run(["git", "add", "-A"], cwd=repo, env=ENV, check=True)

    _write_registration(repo, NEW_CRD_DIR, _registration("HDE-CRD-9998", []))
    assert "HDE-CRD-9998" not in _tracked_crd_registrations(repo), "a file that Git does not track is not expected"
    git_add()
    assert _tracked_crd_registrations(repo)["HDE-CRD-9998"] == ("audit/qa/hde-crd-9998", "audit.qa.hde_crd_9998")
    shutil.rmtree(repo / "audit/qa/hde-crd-0002")
    git_add()
    assert set(_tracked_crd_registrations(repo)) == {"HDE-CRD-0001", "HDE-CRD-9998"}
    _write_registration(repo, NEW_CRD_DIR, _registration("HDE-CRD-0001", []))
    with pytest.raises(AssertionError):
        _tracked_crd_registrations(repo)


def _admits_only_the_tracked_crds(refused: str) -> str:
    return f"admits only {', '.join(sorted(_tracked_crd_registrations()))}; refused {refused}"


def test_admitted_crds_are_their_registrations_and_match_the_harness_roots():
    from tools.evidence import update_evidence_index as writer
    from tools.qa import qa_harness as qa

    admitted = writer.admitted_crd_qa()
    assert admitted == _tracked_crd_registrations()
    for crd_id, (root_rel, key) in admitted.items():
        assert qa.HarnessConfig(crd_id=crd_id, repo_root=writer.ROOT).qa_root == writer.ROOT / root_rel
        assert writer.crd_qa_admission(crd_id) == (root_rel, key)
        assert (writer.ROOT / root_rel / "00_meta/evidence_registration.json").is_file()
    assert not hasattr(writer, "ADMITTED_CRD_QA")


def test_absent_admitted_crd_root_publishes_nothing(tmp_path: Path) -> None:
    # Built in a copy, so it holds whether or not the real checkout holds the
    # HDE-CRD-0002 root. Only that root leaves; other admitted families stay.
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)
    # Admitted by its registration, with every family member absent (HDE-EPIC044 WU-PR-01).
    _strip_from_copy(repo, *_crd_root_members_but_registration(repo, "audit/qa/hde-crd-0002"))
    assert _crd_root_members_but_registration(repo, "audit/qa/hde-crd-0002") == []
    # The copy's own updater: an in-process import would read the real checkout.
    _success(_crd_program(repo, '''
_unrelated, current = writer._load_crd_qa_entries([])
assert not [row for row in current if "hde-crd-0002" in row["discovered_physical_path"]], current
'''))
    index = json.loads((repo / "docs/evidence/INDEX.json").read_bytes())
    assert not [row for row in index if row["discovered_physical_path"].startswith("audit/qa/hde-crd-0002")]


SECOND_CRD = 'second = qa.HarnessConfig(crd_id="HDE-CRD-0002", repo_root=writer.ROOT)\n'


def test_crd_0002_fixture_root_publishes_beside_crd_0001(crd_repo):
    _success(_crd_program(crd_repo, SECOND_CRD + (
        "logs, manifest = writer.publish_crd_check_family(second, (observed(),), captured_at_utc=timestamp)\n"
        "assert manifest == writer.ROOT / 'audit/qa/hde-crd-0002/qa_step_logs_manifest.json'\n"
        "publish()\n"
        "qa.validate_crd_check_family(second)\n"
        "qa.validate_crd_check_family(config)\n"
    )))
    entries = json.loads((crd_repo / "docs/evidence/INDEX.json").read_bytes())
    for root, key in (("audit/qa/hde-crd-0001", "audit.qa.hde_crd_0001"), ("audit/qa/hde-crd-0002", "audit.qa.hde_crd_0002")):
        selected = [entry for entry in entries if entry["artifact_key"].startswith(key + ".")]
        assert {entry["discovered_physical_path"] for entry in selected} == {
            f"{root}/qa_step_logs_manifest.json", f"{root}/checks/current/primary.log",
        }
        assert all(set(entry) == {"artifact_key", "discovered_physical_path", "role"} for entry in selected)
    mirror = [json.loads(line) for line in (crd_repo / "artifacts/evidence_index.jsonl").read_bytes().splitlines()]
    for row in mirror:
        if row["discovered_physical_path"].startswith("audit/qa/hde-crd-"):
            assert not {"tokens", "epic_id", "crd_id"} & set(row)
    _checks(crd_repo)
    after = _whole_tree_state(crd_repo)
    _success(_crd_program(crd_repo, SECOND_CRD + (
        "writer.publish_crd_check_family(second, (observed(),), captured_at_utc=timestamp)\n"
    )))
    assert _whole_tree_state(crd_repo) == after


def test_crd_publication_refuses_an_unadmitted_id_by_name(crd_repo):
    before = _whole_tree_state(crd_repo, metadata=True)
    result = _crd_program(crd_repo, (
        "writer.publish_crd_check_family(qa.HarnessConfig(crd_id='HDE-CRD-9999', repo_root=writer.ROOT), (observed(),))\n"
    ))
    assert result.returncode != 0
    assert _admits_only_the_tracked_crds("HDE-CRD-9999") in result.stderr
    assert _whole_tree_state(crd_repo, metadata=True) == before


@pytest.mark.parametrize("corruption", ["key-0002-path-0001", "key-0001-path-0002"])
def test_crd_index_admission_rejects_cross_crd_rows(crd_repo, corruption):
    _success(_crd_program(crd_repo, "publish()"))
    index = crd_repo / "docs/evidence/INDEX.json"
    entries = json.loads(index.read_bytes())
    selected = next(entry for entry in entries if entry["artifact_key"] == CRD_KEY + ".qa_step_logs_manifest")
    if corruption == "key-0002-path-0001":
        selected["artifact_key"] = "audit.qa.hde_crd_0002.qa_step_logs_manifest"
    else:
        selected["discovered_physical_path"] = "audit/qa/hde-crd-0002/qa_step_logs_manifest.json"
    index.write_bytes((json.dumps(entries, sort_keys=True, separators=(",", ":")) + "\n").encode())
    before = _whole_tree_state(crd_repo, metadata=True)
    result = _run(crd_repo, "tools/evidence/update_evidence_index.py")
    assert result.returncode != 0
    assert "CRD" in result.stderr
    assert _whole_tree_state(crd_repo, metadata=True) == before


def _write_minimal_mirror(root: Path, metadata: dict[str, object]) -> None:
    stamp = "2026-01-01T00:00:00Z"

    def proof(path: str, body: bytes, extra: str = "") -> None:
        (root / f"{path}.path_proof.txt").write_text(
            f"path: {path}\nsize_bytes: {len(body)}\nsha256: {hashlib.sha256(body).hexdigest()}\n"
            f"mtime_utc: {stamp}\nproduced_at_utc: {stamp}\n{extra}"
        )

    (root / "artifacts").mkdir()
    (root / "artifacts/fixture.txt").write_bytes(b"fixture\n")
    proof("artifacts/fixture.txt", b"fixture\n")
    record = {
        "artifact_key": "fixture.crd_record", "discovered_physical_path": "artifacts/fixture.txt",
        "produced_at_utc": stamp, "proof_anchor": "artifacts/fixture.txt.path_proof.txt", "role": "log",
        "sha256": hashlib.sha256(b"fixture\n").hexdigest(), "size_bytes": 8, **metadata,
    }
    body = json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
    self_record = {
        "artifact_key": "index.machine_mirror", "discovered_physical_path": "artifacts/evidence_index.jsonl",
        "produced_at_utc": stamp, "proof_anchor": "artifacts/evidence_index.jsonl.path_proof.txt",
        "role": "self_record", "sha256": hashlib.sha256(body.encode()).hexdigest(), "size_bytes": 0,
    }
    while True:
        lines = sorted([body, json.dumps(self_record, sort_keys=True, separators=(",", ":")) + "\n"])
        size = len("".join(lines).encode())
        if self_record["size_bytes"] == size:
            break
        self_record["size_bytes"] = size
    mirror = "".join(lines).encode()
    (root / "artifacts/evidence_index.jsonl").write_bytes(mirror)
    proof("artifacts/evidence_index.jsonl", mirror, f"mirror_body_sha256: {self_record['sha256']}\n")


@pytest.mark.parametrize(
    "metadata,expected",
    [({"crd_id": "HDE-CRD-0002"}, 0), ({"epic_id": "HDE-EPIC040"}, 0), ({"epic_id": "HDE-EPIC040", "crd_id": "HDE-CRD-0002"}, 1)],
    ids=["crd_id", "epic_id", "both"],
)
def test_mirror_schema_accepts_crd_id_and_refuses_epic_and_crd_together(tmp_path, metadata, expected):
    _write_minimal_mirror(tmp_path, metadata)
    result = subprocess.run(
        [sys.executable, str(ROOT / "ci/checks/check_mirror_schema.sh")],
        cwd=tmp_path, env=ENV, capture_output=True, text=True, check=False,
    )
    assert result.returncode == expected, result.stderr
    assert ("EPIC_CRD_EXCLUSIVE" in result.stderr) is bool(expected)


def _release_label() -> str:
    raw = (ROOT / "catalog/manifest.json").read_bytes()
    version = json.loads(raw)["version"]
    return f"current-release capture: release {version}, release_id {hashlib.sha256(raw).hexdigest()}"


def test_current_release_capture_rows_are_labeled_and_frozen_rows_are_not():
    from tools.evidence import update_evidence_index as writer

    label = _release_label()
    mirror = [json.loads(line) for line in (ROOT / "artifacts/evidence_index.jsonl").read_bytes().splitlines()]
    index = {
        (row["artifact_key"], row["discovered_physical_path"]): row
        for row in json.loads((ROOT / "docs/evidence/INDEX.json").read_bytes())
    }
    labeled_paths = set()
    for row in mirror:
        notes = row.get("notes", "")
        if row["discovered_physical_path"] in writer.CURRENT_RELEASE_CAPTURE_PATHS:
            assert notes.endswith(label), row
            labeled_paths.add(row["discovered_physical_path"])
        else:
            assert "current-release capture:" not in notes, row
        if row["role"] != "self_record":
            assert index[(row["artifact_key"], row["discovered_physical_path"])].get("notes") == row.get("notes")
    assert labeled_paths == writer.CURRENT_RELEASE_CAPTURE_PATHS
    frozen = [row for row in mirror if row["discovered_physical_path"].startswith(
        ("artifacts/identity/", "artifacts/math/", "artifacts/cli/showcompat/", "artifacts/vendor/", "audit/ops/")
    )]
    assert frozen and all("current-release capture:" not in row.get("notes", "") for row in frozen)


def test_release_label_strip_preserves_origin_notes():
    from tools.evidence import update_evidence_index as writer

    label = "current-release capture: release 1.3.0, release_id " + "a" * 64
    assert writer._strip_current_release_label({"notes": "origin; " + label}) == {"notes": "origin"}
    assert writer._strip_current_release_label({"notes": label, "role": "log"}) == {"role": "log"}
    assert writer._strip_current_release_label({"notes": "origin"}) == {"notes": "origin"}


NEXT_RELEASE_LABEL = "current-release capture: release 9.9.9, release_id " + "b" * 64
NEXT_RELEASE_UPDATER = (
    "from tools.evidence import update_evidence_index as writer\n"
    f"writer._current_release_label = lambda: {NEXT_RELEASE_LABEL!r}\n"
    "writer.main([])\n"
)


def test_release_labels_follow_regenerated_captures_through_the_updater_alone(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)
    index = repo / "docs/evidence/INDEX.json"
    original, skeleton = index.read_bytes(), _snapshot(repo)
    label = _release_label()

    def updater_for_next_release() -> None:
        _success(subprocess.run(
            [sys.executable, "-c", NEXT_RELEASE_UPDATER], cwd=repo, env=ENV, capture_output=True, text=True, check=False,
        ))

    # A release change alone relabels nothing: no capture has been regenerated.
    updater_for_next_release()
    assert _snapshot(repo) == skeleton

    # The owner regenerates one capture (two rows): only its rows move, once.
    capture = "artifacts/proofs/success_get.txt"
    capture_bytes = (repo / capture).read_bytes()
    (repo / capture).write_bytes(capture_bytes + b"regenerated=true\n")
    updater_for_next_release()
    rows = [row for row in json.loads(index.read_bytes()) if "current-release capture:" in row.get("notes", "")]
    moved = [row for row in rows if row["discovered_physical_path"] == capture]
    assert len(moved) == 2 and all(row["notes"].endswith(NEXT_RELEASE_LABEL) for row in moved)
    assert all(row["notes"].endswith(label) for row in rows if row["discovered_physical_path"] != capture)
    assert all(row["notes"].count("current-release capture:") == 1 for row in rows)
    mirror = [json.loads(line) for line in (repo / "artifacts/evidence_index.jsonl").read_bytes().splitlines()]
    assert {row["sha256"] for row in mirror if row["discovered_physical_path"] == capture} == {
        hashlib.sha256((repo / capture).read_bytes()).hexdigest()
    }

    # Regenerated again under the admitted release, it takes that release back.
    (repo / capture).write_bytes(capture_bytes)
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    assert index.read_bytes() == original
    _checks(repo)


def test_unlabeled_capture_rows_take_the_admitted_release_on_adoption(tmp_path):
    from tools.evidence import update_evidence_index as writer

    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)
    index = repo / "docs/evidence/INDEX.json"
    original = index.read_bytes()
    unlabeled = [writer._strip_current_release_label(row) for row in json.loads(original)]
    index.write_bytes((json.dumps(unlabeled, separators=(",", ":"), sort_keys=True) + "\n").encode())
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    assert index.read_bytes() == original
    _checks(repo)


def test_incoherent_capture_labels_are_refused_before_any_write(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)
    index = repo / "docs/evidence/INDEX.json"
    rows = json.loads(index.read_bytes())
    row = next(row for row in rows if row["artifact_key"] == "a7.success_get")
    row["notes"] = NEXT_RELEASE_LABEL
    index.write_bytes((json.dumps(rows, separators=(",", ":"), sort_keys=True) + "\n").encode())
    before = _whole_tree_state(repo, metadata=True)
    result = _run(repo, "tools/evidence/update_evidence_index.py")
    assert result.returncode != 0
    assert "CURRENT_RELEASE_LABEL_INCOHERENT:artifacts/proofs/success_get.txt" in result.stderr
    assert _whole_tree_state(repo, metadata=True) == before


def test_release_label_refuses_a_manifest_that_fails_full_validation(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)
    member = repo / "migrations/005_identity.sql"
    member.write_bytes(member.read_bytes() + b"-- member changed without a re-cut\n")
    before = _whole_tree_state(repo, metadata=True)
    for args in ((), ("--check",)):
        result = _run(repo, "tools/evidence/update_evidence_index.py", *args)
        assert result.returncode != 0
        assert "CURRENT_RELEASE_LABEL_MANIFEST_INVALID" in result.stderr
    assert _whole_tree_state(repo, metadata=True) == before


def test_config_publication_lets_only_a_regenerated_capture_label_move():
    from tools.evidence import update_evidence_index as writer

    identity = ("catalog.catalog_schema_validation", "artifacts/catalog/catalog_schema_validation.log")
    row = {"artifact_key": identity[0], "discovered_physical_path": identity[1], "record_type": "catalog_validation"}
    before = {identity: {**row, "notes": _release_label()}}
    after = {identity: {**row, "notes": NEXT_RELEASE_LABEL}}
    writer._config_logical_delta(before, after, changed_primaries=frozenset({identity[1]}), mirror=False)
    with pytest.raises(ValueError, match="CONFIG_PUBLICATION_UNRELATED_RECORD_DRIFT"):
        writer._config_logical_delta(before, after, changed_primaries=frozenset(), mirror=False)
    drifted = {identity: {**row, "record_type": "other", "notes": NEXT_RELEASE_LABEL}}
    with pytest.raises(ValueError, match="CONFIG_PUBLICATION_UNRELATED_RECORD_DRIFT"):
        writer._config_logical_delta(before, drifted, changed_primaries=frozenset({identity[1]}), mirror=False)


def test_index_normalizer_keeps_crd_id_and_refuses_epic_and_crd_together():
    from tools.evidence import update_evidence_index as writer

    row = {"artifact_key": "fixture.crd", "discovered_physical_path": "audit/qa/hde-crd-0002/x.log"}
    assert writer._normalize_index_entry({**row, "crd_id": "HDE-CRD-0002"})["crd_id"] == "HDE-CRD-0002"
    assert writer._normalize_index_entry({**row, "epic_id": "HDE-EPIC040"})["epic_id"] == "HDE-EPIC040"
    with pytest.raises(ValueError, match="both epic_id and crd_id"):
        writer._normalize_index_entry({**row, "epic_id": "HDE-EPIC040", "crd_id": "HDE-CRD-0002"})


# --- HDE-CRD-0002 S21: close-run family (IF-4) and CRD close-pack rows (M1) ---
CLOSE_CRD = "HDE-CRD-0002"
CLOSE_ROOT = "audit/qa/hde-crd-0002"
CLOSE_PACK = ("audit/HDE-CRD-0002_close_report.md", "audit/HDE-CRD-0002_MANIFEST.json")
CLOSE_SOURCE = "audit/HDE-CRD-0002_close_candidate_source.json"
CLOSE_FIXTURE_PROGRAM = CRD_FIXTURE_PROGRAM.replace(
    'crd_id="HDE-CRD-0001"', 'crd_id="HDE-CRD-0002"'
) + '''
def publish_close(check_ids=("close-pack-check", "evidence-index-check"), **kwargs):
    return writer.publish_crd_close_run_family(
        config, tuple(observed(check_id) for check_id in check_ids),
        captured_at_utc=timestamp, **kwargs,
    )
'''


def _close_program(repo: Path, program: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", CLOSE_FIXTURE_PROGRAM + "\n" + program],
        cwd=repo, env=ENV, capture_output=True, text=True, check=False,
    )


@pytest.fixture
def close_repo(tmp_path: Path) -> Path:
    """Build HDE-CRD-0002's pre-close state in a copy, whatever the checkout holds.

    The QA root's members (with its close-run family), the close pack and the
    close candidate source leave the copy with their proofs and rows. The root
    keeps its evidence registration, which admits the CRD (HDE-EPIC044 WU-PR-01).
    """
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)
    _strip_from_copy(repo, *_crd_root_members_but_registration(repo, CLOSE_ROOT), *CLOSE_PACK, CLOSE_SOURCE)
    assert _crd_root_members_but_registration(repo, CLOSE_ROOT) == []
    return repo


def _index_rows(repo: Path) -> dict[str, dict[str, object]]:
    return {
        str(row["discovered_physical_path"]): row
        for row in json.loads((repo / "docs/evidence/INDEX.json").read_bytes())
    }


def test_crd_close_pack_rows_are_absent_tolerant(close_repo: Path) -> None:
    before = _snapshot(close_repo)
    _success(_run(close_repo, "tools/evidence/update_evidence_index.py", "--check"))
    _success(_run(close_repo, "tools/evidence/update_evidence_index.py"))
    assert _snapshot(close_repo) == before
    assert not set(CLOSE_PACK) & set(_index_rows(close_repo))

    report, manifest = (close_repo / rel for rel in CLOSE_PACK)
    report.write_text("# HDE-CRD-0002 Close Report\n", encoding="utf-8")
    one = _run(close_repo, "tools/evidence/update_evidence_index.py")
    assert one.returncode != 0 and "CRD_CLOSE_PACK_INCOMPLETE:HDE-CRD-0002" in one.stderr
    assert _snapshot(close_repo) == before

    manifest.write_text("{}\n", encoding="utf-8")
    _success(_run(close_repo, "tools/evidence/update_evidence_index.py"))
    rows = _index_rows(close_repo)
    assert rows[CLOSE_PACK[0]] == {
        "artifact_key": "hde_crd_0002.close_report",
        "crd_id": CLOSE_CRD,
        "discovered_physical_path": CLOSE_PACK[0],
    }
    assert rows[CLOSE_PACK[1]]["artifact_key"] == "hde_crd_0002.manifest"
    for rel in CLOSE_PACK:
        assert (close_repo / f"{rel}.path_proof.txt").is_file()
    _checks(close_repo)

    report.unlink()
    manifest.unlink()
    gone = _run(close_repo, "tools/evidence/update_evidence_index.py", "--check")
    assert gone.returncode != 0 and "CRD_CLOSE_PACK_INDEXED_BUT_ABSENT:HDE-CRD-0002" in gone.stderr


def test_close_run_family_publishes_without_touching_the_qa_family(close_repo: Path) -> None:
    _success(_close_program(close_repo, "publish()"))
    qa_family = {
        rel: ((close_repo / rel).read_bytes(), (close_repo / rel).stat().st_mtime_ns)
        for rel in (f"{CLOSE_ROOT}/qa_step_logs_manifest.json", f"{CLOSE_ROOT}/checks/current/primary.log")
    }
    _success(_close_program(close_repo, "print(len(publish_close()))"))
    rows = _index_rows(close_repo)
    for check_id in ("close-pack-check", "evidence-index-check"):
        rel = f"{CLOSE_ROOT}/close/{check_id}/primary.log"
        assert rows[rel] == {
            "artifact_key": f"audit.qa.hde_crd_0002.close.{check_id}.primary.log",
            "discovered_physical_path": rel,
            "role": "log",
        }
        header = json.loads((close_repo / rel).read_text(encoding="utf-8").splitlines()[0])
        assert header["status"] == "PASS" and header["exit_code"] == 0 and header["command"]
        assert (close_repo / f"{rel}.path_proof.txt").is_file()
    assert {
        rel: ((close_repo / rel).read_bytes(), (close_repo / rel).stat().st_mtime_ns)
        for rel in qa_family
    } == qa_family
    manifest = json.loads((close_repo / f"{CLOSE_ROOT}/qa_step_logs_manifest.json").read_bytes())
    assert set(manifest) == {"current"}
    _checks(close_repo)

    # The given results replace the whole family; a stale member leaves with its rows.
    _success(_close_program(close_repo, 'publish_close(("close-pack-check",))'))
    assert not (close_repo / f"{CLOSE_ROOT}/close/evidence-index-check").exists()
    assert f"{CLOSE_ROOT}/close/evidence-index-check/primary.log" not in _index_rows(close_repo)
    _checks(close_repo)


def test_close_run_publication_refuses_scope_and_restores_on_failure(close_repo: Path) -> None:
    before = _whole_tree_state(close_repo, metadata=True)
    refused = _close_program(close_repo, "publish_close()")
    assert refused.returncode != 0 and "CRD record is missing" in refused.stderr
    assert _whole_tree_state(close_repo, metadata=True) == before
    _success(_close_program(close_repo, "publish()"))
    before = _whole_tree_state(close_repo, metadata=True)
    _success(_close_program(close_repo, '''
for selected in (qa.HarnessConfig(crd_id="HDE-CRD-9999", repo_root=writer.ROOT),):
    try:
        writer.publish_crd_close_run_family(selected, (observed(),))
    except ValueError:
        pass
    else:
        raise AssertionError("unadmitted close-run publication was accepted")
def broken():
    raise RuntimeError("fixture verifier failure")
try:
    publish_close(coherence_verifier=broken)
except RuntimeError as exc:
    assert "fixture verifier failure" in str(exc)
else:
    raise AssertionError("verifier failure was not raised")
'''))
    assert _whole_tree_state(close_repo, metadata=True) == before


def test_close_run_family_refuses_an_unexpected_member(close_repo: Path) -> None:
    _success(_close_program(close_repo, "publish(); publish_close()"))
    stray = close_repo / f"{CLOSE_ROOT}/close/close-pack-check/notes.txt"
    stray.write_text("not a primary\n", encoding="utf-8")
    result = _run(close_repo, "tools/evidence/update_evidence_index.py", "--check")
    assert result.returncode != 0
    assert "unexpected member" in result.stderr


# --- HDE-EPIC041 CL-05 close-tooling repair: B-3 (Epic close-pack rows) and B-4 (Epic close-run family) ---
EPIC_CLOSE = "HDE-EPIC041"
EPIC_CLOSE_ROOT = "audit/qa/hde-epic041"
EPIC_CLOSE_PACK = ("audit/EPIC-041_close_report.md", "audit/EPIC-041_MANIFEST.json")
EPIC_CLOSE_FIXTURE_PROGRAM = CRD_FIXTURE_PROGRAM.replace(
    'config = qa.HarnessConfig(crd_id="HDE-CRD-0001", repo_root=writer.ROOT)',
    'config = qa.HarnessConfig("HDE-EPIC041", repo_root=writer.ROOT)',
) + '''
def publish_epic_close(check_ids=("close-pack-check", "evidence-index-check"), **kwargs):
    return writer.publish_epic_close_run_family(
        config, tuple(observed(check_id) for check_id in check_ids),
        captured_at_utc=timestamp, **kwargs,
    )
'''
assert 'config = qa.HarnessConfig("HDE-EPIC041", repo_root=writer.ROOT)' in EPIC_CLOSE_FIXTURE_PROGRAM


def _epic_close_program(repo: Path, program: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", EPIC_CLOSE_FIXTURE_PROGRAM + "\n" + program],
        cwd=repo, env=ENV, capture_output=True, text=True, check=False,
    )


@pytest.fixture
def epic_close_repo(tmp_path: Path) -> Path:
    """HDE-EPIC041's pre-close state in a copy: its QA family stays, its close outputs leave."""
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)
    _strip_from_copy(repo, f"{EPIC_CLOSE_ROOT}/close", *EPIC_CLOSE_PACK)
    assert (repo / f"{EPIC_CLOSE_ROOT}/qa_step_logs_manifest.json").is_file()
    return repo


def _epic_qa_family(repo: Path) -> dict[str, tuple[bytes, int]]:
    root = repo / EPIC_CLOSE_ROOT
    paths = [root / "qa_step_logs_manifest.json", *sorted((root / "checks").rglob("*"))]
    return {
        path.relative_to(repo).as_posix(): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in paths
        if path.is_file()
    }


def test_epic_close_pack_rows_are_absent_tolerant(epic_close_repo: Path) -> None:
    repo = epic_close_repo
    before = _snapshot(repo)
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    assert _snapshot(repo) == before
    assert not set(EPIC_CLOSE_PACK) & set(_index_rows(repo))

    report, manifest = (repo / rel for rel in EPIC_CLOSE_PACK)
    report.write_text("# HDE-EPIC041 Close Report\n", encoding="utf-8")
    one = _run(repo, "tools/evidence/update_evidence_index.py")
    assert one.returncode != 0 and "EPIC_CLOSE_PACK_INCOMPLETE:HDE-EPIC041" in one.stderr
    assert _snapshot(repo) == before

    manifest.write_text("{}\n", encoding="utf-8")
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    rows = _index_rows(repo)
    assert rows[EPIC_CLOSE_PACK[0]] == {
        "artifact_key": "epic041.close_report",
        "discovered_physical_path": EPIC_CLOSE_PACK[0],
        "epic_id": EPIC_CLOSE,
    }
    assert rows[EPIC_CLOSE_PACK[1]] == {
        "artifact_key": "epic041.manifest",
        "discovered_physical_path": EPIC_CLOSE_PACK[1],
        "epic_id": EPIC_CLOSE,
    }
    for rel in EPIC_CLOSE_PACK:
        assert (repo / f"{rel}.path_proof.txt").is_file()
    _checks(repo)

    report.unlink()
    manifest.unlink()
    gone = _run(repo, "tools/evidence/update_evidence_index.py", "--check")
    assert gone.returncode != 0 and "EPIC_CLOSE_PACK_INDEXED_BUT_ABSENT:HDE-EPIC041" in gone.stderr


def test_epic_close_pack_row_of_another_shape_is_refused(epic_close_repo: Path) -> None:
    repo = epic_close_repo
    for rel in EPIC_CLOSE_PACK:
        (repo / rel).write_text("{}\n", encoding="utf-8")
    index = repo / "docs/evidence/INDEX.json"
    rows = json.loads(index.read_bytes())
    rows.append({"artifact_key": "epic041.close_report", "discovered_physical_path": EPIC_CLOSE_PACK[0]})
    index.write_text(json.dumps(rows, sort_keys=True, separators=(",", ":")) + "\n")
    before = _whole_tree_state(repo, metadata=True)
    result = _run(repo, "tools/evidence/update_evidence_index.py")
    assert result.returncode != 0 and "EPIC_CLOSE_PACK_REGISTRATION_COLLISION" in result.stderr
    assert _whole_tree_state(repo, metadata=True) == before


# HDE-EPIC042 CL-05 close-tooling repair B-1: the writer's epic acceptance map and its
# viability log are a second absent-tolerant pair of an admitted Epic.
EPIC_ACCEPTANCE_MAP_PAIR = (
    "docs/acceptance_map_epic041.json",
    "audit/qa/hde-epic041/acceptance_map_viability.log",
)


def test_epic_acceptance_map_rows_are_absent_tolerant(epic_close_repo: Path) -> None:
    repo = epic_close_repo
    before = _snapshot(repo)
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    assert _snapshot(repo) == before
    assert not set(EPIC_ACCEPTANCE_MAP_PAIR) & set(_index_rows(repo))

    acceptance_map, viability = (repo / rel for rel in EPIC_ACCEPTANCE_MAP_PAIR)
    acceptance_map.write_text('{"epic_id":"HDE-EPIC041","tokens":[]}\n', encoding="utf-8")
    one = _run(repo, "tools/evidence/update_evidence_index.py")
    assert one.returncode != 0 and "EPIC_CLOSE_ACCEPTANCE_MAP_INCOMPLETE:HDE-EPIC041" in one.stderr
    assert _snapshot(repo) == before

    viability.write_text("HDE-EPIC041 acceptance-map viability\nsummary:PASS\n", encoding="utf-8")
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    rows = _index_rows(repo)
    for rel, suffix in zip(EPIC_ACCEPTANCE_MAP_PAIR, ("acceptance_map", "acceptance_map_viability")):
        assert rows[rel] == {
            "artifact_key": f"epic041.{suffix}",
            "discovered_physical_path": rel,
            "epic_id": EPIC_CLOSE,
        }
        assert (repo / f"{rel}.path_proof.txt").is_file()
    # The close pack pair stays absent and unregistered; the pairs are independent.
    assert not set(EPIC_CLOSE_PACK) & set(rows)
    _checks(repo)

    acceptance_map.unlink()
    viability.unlink()
    gone = _run(repo, "tools/evidence/update_evidence_index.py", "--check")
    assert gone.returncode != 0 and "EPIC_CLOSE_ACCEPTANCE_MAP_INDEXED_BUT_ABSENT:HDE-EPIC041" in gone.stderr


def test_epic_acceptance_map_row_of_another_shape_is_refused(epic_close_repo: Path) -> None:
    repo = epic_close_repo
    for rel in EPIC_ACCEPTANCE_MAP_PAIR:
        (repo / rel).write_text("{}\n", encoding="utf-8")
    index = repo / "docs/evidence/INDEX.json"
    rows = json.loads(index.read_bytes())
    rows.append({"artifact_key": "epic041.acceptance_map", "discovered_physical_path": EPIC_ACCEPTANCE_MAP_PAIR[0]})
    index.write_text(json.dumps(rows, sort_keys=True, separators=(",", ":")) + "\n")
    before = _whole_tree_state(repo, metadata=True)
    result = _run(repo, "tools/evidence/update_evidence_index.py")
    assert result.returncode != 0 and "EPIC_CLOSE_PACK_REGISTRATION_COLLISION" in result.stderr
    assert _whole_tree_state(repo, metadata=True) == before


def test_epic_close_run_family_publishes_without_touching_the_qa_family(epic_close_repo: Path) -> None:
    repo = epic_close_repo
    qa_family = _epic_qa_family(repo)
    _success(_epic_close_program(repo, "print(len(publish_epic_close()))"))
    rows = _index_rows(repo)
    for check_id in ("close-pack-check", "evidence-index-check"):
        rel = f"{EPIC_CLOSE_ROOT}/close/{check_id}/primary.log"
        assert rows[rel] == {
            "artifact_key": f"audit.qa.hde_epic041.close.{check_id}.primary.log",
            "discovered_physical_path": rel,
            "epic_id": EPIC_CLOSE,
            "role": "log",
        }
        text = (repo / rel).read_text(encoding="utf-8")
        header = json.loads(text.splitlines()[0])
        assert header["status"] == "PASS" and header["exit_code"] == 0 and header["command"]
        assert header["evidence_artifacts"] == [rel]
        assert header["schema_version"] == "pf27.step_log_header.v2"
        assert (repo / f"{rel}.path_proof.txt").is_file()
    assert _epic_qa_family(repo) == qa_family
    _checks(repo)

    # The given results replace the whole family; a stale member leaves with its rows.
    _success(_epic_close_program(repo, 'publish_epic_close(("close-pack-check",))'))
    assert not (repo / f"{EPIC_CLOSE_ROOT}/close/evidence-index-check").exists()
    assert f"{EPIC_CLOSE_ROOT}/close/evidence-index-check/primary.log" not in _index_rows(repo)
    assert _epic_qa_family(repo) == qa_family
    _checks(repo)


def test_epic_close_run_publication_refuses_scope_and_restores_on_failure(epic_close_repo: Path) -> None:
    repo = epic_close_repo
    before = _whole_tree_state(repo, metadata=True)
    _success(_epic_close_program(repo, '''
for selected, reason in (
    (qa.HarnessConfig("HDE-EPIC040", repo_root=writer.ROOT), "refused HDE-EPIC040: no v2 close candidate source"),
    (qa.HarnessConfig(crd_id="HDE-CRD-0002", repo_root=writer.ROOT), "refused None: not an Epic configuration"),
):
    try:
        writer.publish_epic_close_run_family(selected, (observed(),))
    except ValueError as exc:
        assert reason in str(exc), str(exc)
    else:
        raise AssertionError("unadmitted close-run publication was accepted")
try:
    writer.publish_crd_close_run_family(config, (observed(),))
except ValueError as exc:
    assert "admits only HDE-CRD" in str(exc)
else:
    raise AssertionError("the CRD entrypoint accepted an Epic")
try:
    publish_epic_close(("close-pack-check", "close-pack-check"))
except ValueError as exc:
    assert "duplicate" in str(exc)
else:
    raise AssertionError("duplicate check IDs were accepted")
cited = qa.CheckResult(
    "close-pack-check", qa.Status.PASS, command=("true",), exit_code=0, output="ok",
    command_provenance="fixture", evidence_artifacts=("audit/qa/hde-epic041/checks/close-pack-check/primary.log",),
)
try:
    writer.publish_epic_close_run_family(config, (cited,), captured_at_utc=timestamp)
except ValueError as exc:
    assert "must not name its own checks/ or close/ primary" in str(exc)
else:
    raise AssertionError("a close-run result citing its own checks/ primary was accepted")
def broken():
    raise RuntimeError("fixture verifier failure")
try:
    publish_epic_close(coherence_verifier=broken)
except RuntimeError as exc:
    assert "fixture verifier failure" in str(exc)
else:
    raise AssertionError("verifier failure was not raised")
'''))
    assert _whole_tree_state(repo, metadata=True) == before


def test_epic_close_run_publication_requires_the_recorded_qa_family(epic_close_repo: Path) -> None:
    repo = epic_close_repo
    (repo / f"{EPIC_CLOSE_ROOT}/qa_step_logs_manifest.json").unlink()
    before = _whole_tree_state(repo, metadata=True)
    refused = _epic_close_program(repo, "publish_epic_close()")
    assert refused.returncode != 0
    assert "requires a recorded QA step-logs manifest" in refused.stderr
    assert _whole_tree_state(repo, metadata=True) == before


def test_epic_close_run_family_refuses_an_unexpected_member(epic_close_repo: Path) -> None:
    repo = epic_close_repo
    _success(_epic_close_program(repo, "publish_epic_close()"))
    stray = repo / f"{EPIC_CLOSE_ROOT}/close/close-pack-check/notes.txt"
    stray.write_text("not a primary\n", encoding="utf-8")
    result = _run(repo, "tools/evidence/update_evidence_index.py", "--check")
    assert result.returncode != 0
    assert "Epic close-run family has an unexpected member" in result.stderr
    stray.unlink()
    primary = repo / f"{EPIC_CLOSE_ROOT}/close/close-pack-check/primary.log"
    primary.write_text(primary.read_text(encoding="utf-8").replace('"status":"PASS"', '"status":"PASS" '), encoding="utf-8")
    result = _run(repo, "tools/evidence/update_evidence_index.py", "--check")
    assert result.returncode != 0


# --- HDE-CRD-0003 S14 (explicit HDE-CRD-0003 row) and S13 (Epic close admission by identity) ---


def _copy_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)
    return repo


def _write_epic_source(repo: Path, number: str, change_id: str, schema_version: str = "close_candidate_source.v2") -> None:
    source = json.loads((repo / "audit/EPIC-041_close_candidate_source.json").read_text(encoding="utf-8"))
    source["change_id"] = change_id
    source["schema_version"] = schema_version
    (repo / f"audit/EPIC-{number}_close_candidate_source.json").write_text(
        json.dumps(source, ensure_ascii=True, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8"
    )


def test_s14_the_updater_publishes_and_validates_hde_crd_0003_qa_evidence(tmp_path: Path) -> None:
    repo = _copy_repo(tmp_path)
    _strip_from_copy(repo, *_crd_root_members_but_registration(repo, "audit/qa/hde-crd-0003"))
    assert _crd_root_members_but_registration(repo, "audit/qa/hde-crd-0003") == []
    program = CRD_FIXTURE_PROGRAM.replace(
        'config = qa.HarnessConfig(crd_id="HDE-CRD-0001", repo_root=writer.ROOT)',
        'config = qa.HarnessConfig(crd_id="HDE-CRD-0003", repo_root=writer.ROOT)',
    )
    assert 'crd_id="HDE-CRD-0003"' in program
    _success(subprocess.run(
        [sys.executable, "-c", program + '\npublish((observed("qa-01-admission"),))\n'],
        cwd=repo, env=ENV, capture_output=True, text=True, check=False,
    ))
    rows = _index_rows(repo)
    manifest_rel = "audit/qa/hde-crd-0003/qa_step_logs_manifest.json"
    primary_rel = "audit/qa/hde-crd-0003/checks/qa-01-admission/primary.log"
    assert rows[manifest_rel] == {
        "artifact_key": "audit.qa.hde_crd_0003.qa_step_logs_manifest",
        "discovered_physical_path": manifest_rel,
        "role": "snapshot",
    }
    assert rows[primary_rel] == {
        "artifact_key": "audit.qa.hde_crd_0003.checks.qa-01-admission.primary.log",
        "discovered_physical_path": primary_rel,
        "role": "log",
    }
    _checks(repo)


def test_s13_a_new_epic_with_a_v2_source_is_admitted_without_a_table_edit(tmp_path: Path) -> None:
    from tools.evidence import update_evidence_index as writer

    assert not hasattr(writer, "ADMITTED_EPIC_CLOSE")
    repo = _copy_repo(tmp_path)
    # The Epics already admitted by their committed sources (HDE-EPIC041, and every Epic
    # closed since); the new source adds exactly one (HDE-EPIC042 CL-05, B-2).
    baseline = _epic_close_program(repo, "print(sorted(writer.admitted_epic_close()))")
    _success(baseline)
    admitted_before = json.loads(baseline.stdout.strip().replace("'", '"'))
    assert "HDE-EPIC041" in admitted_before and "HDE-EPIC999" not in admitted_before
    _write_epic_source(repo, "999", "HDE-EPIC999")
    report, manifest = "audit/EPIC-999_close_report.md", "audit/EPIC-999_MANIFEST.json"
    (repo / report).write_text("# HDE-EPIC999 Close Report\n", encoding="utf-8")
    (repo / manifest).write_text("{}\n", encoding="utf-8")
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    rows = _index_rows(repo)
    for suffix, rel in (("close_report", report), ("manifest", manifest)):
        assert rows[rel] == {"artifact_key": f"epic999.{suffix}", "discovered_physical_path": rel, "epic_id": "HDE-EPIC999"}

    program = EPIC_CLOSE_FIXTURE_PROGRAM.replace(
        'qa.HarnessConfig("HDE-EPIC041", repo_root=writer.ROOT)',
        'qa.HarnessConfig("HDE-EPIC999", repo_root=writer.ROOT)',
    ) + '''
print(sorted(writer.admitted_epic_close()))
qa.record_check_family(config, (observed("qa-01-probe"),), captured_at_utc=timestamp)
publish_epic_close(("close-pack-check",))
'''
    assert 'qa.HarnessConfig("HDE-EPIC999", repo_root=writer.ROOT)' in program
    result = subprocess.run(
        [sys.executable, "-c", program], cwd=repo, env=ENV, capture_output=True, text=True, check=False
    )
    _success(result)
    assert f"{sorted([*admitted_before, 'HDE-EPIC999'])}" in result.stdout
    close_rel = "audit/qa/hde-epic999/close/close-pack-check/primary.log"
    assert _index_rows(repo)[close_rel] == {
        "artifact_key": "audit.qa.hde_epic999.close.close-pack-check.primary.log",
        "discovered_physical_path": close_rel,
        "epic_id": "HDE-EPIC999",
        "role": "log",
    }
    _checks(repo)


def test_s13_unadmitted_epic_identities_are_refused(tmp_path: Path) -> None:
    repo = _copy_repo(tmp_path)
    _write_epic_source(repo, "998", "HDE-EPIC997")
    _write_epic_source(repo, "996", "HDE-EPIC996", schema_version="epic_close_candidate_source.v1")
    (repo / "audit/EPIC-995_close_candidate_source.json").symlink_to("EPIC-041_close_candidate_source.json")
    before = _whole_tree_state(repo, metadata=True)
    _success(_epic_close_program(repo, '''
cases = (
    ("HDE-EPIC040", "no v2 close candidate source"),
    ("HDE-EPIC41", "malformed Epic ID"),
    ("HDE-EPIC0410", "malformed Epic ID"),
    ("HDE-CRD-0002", "malformed Epic ID"),
    ("HDE-EPIC998", "close candidate source names another change"),
    ("HDE-EPIC996", "no v2 close candidate source"),
    ("HDE-EPIC995", "close candidate source is not a regular file"),
)
for epic_id, reason in cases:
    assert writer._epic_close_refusal(epic_id) == reason, (epic_id, writer._epic_close_refusal(epic_id))
    try:
        writer.epic_close_admission(epic_id)
    except ValueError as exc:
        assert str(exc) == f"EPIC_CLOSE_NOT_ADMITTED:{epic_id}: {reason}"
    else:
        raise AssertionError(f"{epic_id} was admitted")
admitted = writer.admitted_epic_close()
assert admitted["HDE-EPIC041"] == ("audit/qa/hde-epic041", "audit.qa.hde_epic041")
assert not {epic_id for epic_id, _ in cases} & set(admitted)
for epic_id, (root_rel, key_prefix) in admitted.items():
    number = epic_id.removeprefix("HDE-EPIC")
    assert (root_rel, key_prefix) == (f"audit/qa/hde-epic{number}", f"audit.qa.hde_epic{number}")
for epic_id, reason in cases:
    if epic_id in ("HDE-EPIC41", "HDE-EPIC0410", "HDE-CRD-0002"):
        continue
    try:
        writer.publish_epic_close_run_family(qa.HarnessConfig(epic_id, repo_root=writer.ROOT), (observed(),))
    except ValueError as exc:
        assert str(exc) == f"governed Epic close-run publication refused {epic_id}: {reason}"
    else:
        raise AssertionError(f"{epic_id} close-run publication was accepted")
'''))
    assert _whole_tree_state(repo, metadata=True) == before
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))
    assert not [rel for rel in _index_rows(repo) if rel.startswith(("audit/EPIC-99", "audit/qa/hde-epic99"))]


# --- HDE-EPIC043 WU-PR-06: the WU-OPS-01 smoke capture family, registered absent-tolerant ---
SMOKE_ROOT = "audit/ops/hde-epic043/wu-ops-01/smoke"
SMOKE_FILES = (
    "body_get.json",
    "body_get.sha256",
    "cond_if_modified_since_headers.txt",
    "cond_if_none_match_headers.txt",
    "db_posture_spot_check.json",
    "env_pins.txt",
    "headers_get.txt",
    "headers_head.txt",
    "provenance_note.md",
    "reader_refusal_get.txt",
    "retained_path_manifest.json",
    "success_writers_errors.txt",
)


@pytest.fixture
def smoke_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, copy_function=shutil.copy2, ignore=IGNORES)
    # Start from the absent state whether or not the real WU-OPS-01 capture is in the tree.
    _strip_from_copy(repo, "audit/ops/hde-epic043")
    assert not (repo / "audit/ops/hde-epic043").exists()
    return repo


def _write_smoke(repo: Path, names=SMOKE_FILES) -> None:
    """Updater inputs with fixed placeholder bytes; not smoke evidence."""
    root = repo / SMOKE_ROOT
    root.mkdir(parents=True, exist_ok=True)
    for name in names:
        (root / name).write_bytes(b"{}\n" if name.endswith(".json") else b"fixture\n")


def _smoke_row(name: str) -> dict[str, object]:
    return {
        "artifact_key": "hde_epic043.wu_ops_01.smoke." + name.replace(".", "_"),
        "discovered_physical_path": f"{SMOKE_ROOT}/{name}",
        "epic_id": "HDE-EPIC043",
        "notes": (
            "WU-OPS-01 post-deploy smoke capture (HDE-COAG003.5), indexed read-only; the three A7 "
            "success-route proofs are not captured under C-16; no QA, acceptance-token, PF09, "
            "deployment or closeout claim"
        ),
        "record_type": "hde_epic043_post_deploy_smoke_capture",
        "schema_version": "1.0",
    }


def _refused(repo: Path, token: str, *args: str) -> None:
    result = _run(repo, "tools/evidence/update_evidence_index.py", *args)
    assert result.returncode != 0 and token in result.stderr, result.stdout + result.stderr


def test_hde_epic043_smoke_rows_are_absent_tolerant(smoke_repo: Path) -> None:
    repo = smoke_repo
    before = _snapshot(repo)
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    assert _snapshot(repo) == before
    assert not [rel for rel in _index_rows(repo) if rel.startswith(SMOKE_ROOT)]

    _write_smoke(repo, SMOKE_FILES[:1])
    _refused(repo, "HDE_EPIC043_SMOKE_INCOMPLETE")
    assert _snapshot(repo) == before

    _write_smoke(repo)
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    rows = _index_rows(repo)
    for name in SMOKE_FILES:
        assert rows[f"{SMOKE_ROOT}/{name}"] == _smoke_row(name)
        assert (repo / SMOKE_ROOT / f"{name}.path_proof.txt").is_file()
    assert len([rel for rel in rows if rel.startswith(SMOKE_ROOT)]) == len(SMOKE_FILES)
    _checks(repo)

    (repo / SMOKE_ROOT / "env_pins.txt").unlink()
    _refused(repo, "HDE_EPIC043_SMOKE_INCOMPLETE", "--check")
    for name in SMOKE_FILES:
        (repo / SMOKE_ROOT / name).unlink(missing_ok=True)
    _refused(repo, "HDE_EPIC043_SMOKE_INDEXED_BUT_ABSENT", "--check")


def test_hde_epic043_smoke_family_refuses_members_aliases_and_collisions(smoke_repo: Path) -> None:
    repo = smoke_repo
    before = _snapshot(repo)
    root = repo / SMOKE_ROOT

    _write_smoke(repo)
    (root / "success_get.txt").write_bytes(b"fixture\n")
    _refused(repo, "HDE_EPIC043_SMOKE_UNEXPECTED_MEMBER:success_get.txt")
    assert _snapshot(repo) == before
    (root / "success_get.txt").unlink()

    (root / "env_pins.txt").unlink()
    (root / "env_pins.txt").symlink_to(repo / "artifacts/proofs/env_pins.txt")
    _refused(repo, "HDE_EPIC043_SMOKE_ALIASED")
    assert _snapshot(repo) == before
    (root / "env_pins.txt").unlink()
    (root / "env_pins.txt").write_bytes(b"fixture\n")

    moved = repo / "audit/ops/hde-epic043/wu-ops-01/smoke-real"
    root.rename(moved)
    root.symlink_to(moved, target_is_directory=True)
    _refused(repo, "HDE_EPIC043_SMOKE_ALIASED")
    assert _snapshot(repo) == before
    root.unlink()
    shutil.rmtree(moved)

    index = repo / "docs/evidence/INDEX.json"
    rows = json.loads(index.read_bytes())
    rows.append({**_smoke_row("env_pins.txt"), "discovered_physical_path": "artifacts/proofs/env_pins.txt"})
    index.write_bytes((json.dumps(rows, separators=(",", ":"), sort_keys=True) + "\n").encode())
    _refused(repo, "HDE_EPIC043_SMOKE_REGISTRATION_COLLISION", "--check")


# --- evidence registration by identity (HDE-EPIC044 WU-PR-01; HDE-COAG008; R-15) -------------

NEW_EPIC_DIR = "hde-epic998"
NEW_CRD_DIR = "hde-crd-9998"
REGISTRATION_REL = "00_meta/evidence_registration.json"


def _write_registration(repo: Path, change_dir: str, document: object) -> Path:
    path = repo / "audit/qa" / change_dir / REGISTRATION_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    text = document if isinstance(document, str) else json.dumps(document, indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8")
    return path


def _write_record(repo: Path, relative: str, text: str = "fixture record\n") -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _registration(change_id: str, entries: list[object]) -> dict[str, object]:
    return {"change_id": change_id, "entries": entries, "schema_version": "evidence_registration.v1"}


def _index_by_key(repo: Path) -> dict[str, dict[str, object]]:
    return {row["artifact_key"]: row for row in json.loads((repo / "docs/evidence/INDEX.json").read_bytes())}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def registration_repo(tmp_path: Path) -> Path:
    repo = _copy_repo(tmp_path)
    for change_dir in (NEW_EPIC_DIR, NEW_CRD_DIR, "hde-epic997"):
        assert not (repo / "audit/qa" / change_dir).exists(), change_dir
    return repo


def test_a_new_epic_and_a_new_crd_register_evidence_with_no_updater_edit(registration_repo: Path) -> None:
    repo = registration_repo
    updater_sha = _sha256(repo / "tools/evidence/update_evidence_index.py")
    epic_record = f"audit/qa/{NEW_EPIC_DIR}/pr-01/record.txt"
    crd_record = f"audit/qa/{NEW_CRD_DIR}/pr-01/record.txt"
    _write_record(repo, epic_record)
    _write_record(repo, crd_record)
    _write_registration(repo, NEW_EPIC_DIR, _registration("HDE-EPIC998", [{
        "artifact_key": "audit.qa.hde_epic998.pr01.record",
        "path": epic_record,
        "record_type": "fixture_record",
        "schema_version": "1.0",
    }]))
    _write_registration(repo, NEW_CRD_DIR, _registration("HDE-CRD-9998", [{
        "artifact_key": "audit.qa.hde_crd_9998.pr01.record",
        "path": crd_record,
    }]))

    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    # A second run reads its own output: the CRD's registered row passes CRD reconciliation.
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))
    rows = _index_by_key(repo)
    assert rows["audit.qa.hde_epic998.pr01.record"] == {
        "artifact_key": "audit.qa.hde_epic998.pr01.record",
        "discovered_physical_path": epic_record,
        "epic_id": "HDE-EPIC998",
        "record_type": "fixture_record",
        "schema_version": "1.0",
    }
    assert rows["audit.qa.hde_crd_9998.pr01.record"] == {
        "artifact_key": "audit.qa.hde_crd_9998.pr01.record",
        "crd_id": "HDE-CRD-9998",
        "discovered_physical_path": crd_record,
    }
    for record in (epic_record, crd_record):
        assert (repo / f"{record}.path_proof.txt").is_file()
        assert f'"discovered_physical_path":"{record}"' in (repo / "artifacts/evidence_index.jsonl").read_text()
    assert _sha256(repo / "tools/evidence/update_evidence_index.py") == updater_sha
    _checks(repo)

    # The new CRD's registration admits it to governed publication, also with no updater edit.
    _success(_crd_program(repo, '''
second = qa.HarnessConfig(crd_id="HDE-CRD-9998", repo_root=writer.ROOT)
assert "HDE-CRD-9998" in writer.admitted_crd_qa()
writer.publish_crd_check_family(second, (observed(),), captured_at_utc=timestamp)
'''))
    rows = _index_by_key(repo)
    assert "audit.qa.hde_crd_9998.qa_step_logs_manifest" in rows
    assert "audit.qa.hde_crd_9998.checks.current.primary.log" in rows
    assert "audit.qa.hde_crd_9998.pr01.record" in rows
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))
    assert _sha256(repo / "tools/evidence/update_evidence_index.py") == updater_sha


def test_no_listing_infers_a_row_from_an_unregistered_file(registration_repo: Path) -> None:
    repo = registration_repo
    before = _snapshot(repo)
    for relative in (
        "audit/qa/hde-epic043/pr-99/unregistered.txt",  # under a registered root
        "audit/qa/hde-epic997/pr-01/unregistered.txt",  # an identity-form root with no registration
        "audit/qa/compat/unregistered.txt",  # a root of no identity form
    ):
        _write_record(repo, relative)
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    assert _snapshot(repo) == before
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))


def test_registration_refusals_are_named_and_leave_the_tree_unchanged(registration_repo: Path) -> None:
    repo = registration_repo
    before = _snapshot(repo)
    record = f"audit/qa/{NEW_EPIC_DIR}/pr-01/record.txt"
    _write_record(repo, record)
    good = {"artifact_key": "audit.qa.hde_epic998.pr01.record", "path": record}
    rel = f"audit/qa/{NEW_EPIC_DIR}/{REGISTRATION_REL}"

    def refused(name: str, document: object, *, write: bool = False) -> None:
        _write_registration(repo, NEW_EPIC_DIR, document)
        args = () if write else ("--check",)
        _refused(repo, f"EVIDENCE_REGISTRATION_{name}:{rel}: ", *args)
        assert _snapshot(repo) == before

    refused("NOT_STRICT_JSON", "{not json")
    refused("NOT_STRICT_JSON", '{"change_id": "HDE-EPIC998", "change_id": "HDE-EPIC998"}')
    refused("INVALID_DOCUMENT", [good])
    refused("INVALID_DOCUMENT", {"change_id": "HDE-EPIC998", "schema_version": "evidence_registration.v1"})
    refused("INVALID_DOCUMENT", {**_registration("HDE-EPIC998", []), "entries": {}})
    refused("SCHEMA_VERSION", {**_registration("HDE-EPIC998", [good]), "schema_version": "evidence_registration.v2"})
    refused("FOREIGN_CHANGE", _registration("HDE-EPIC043", [good]))
    refused("UNKNOWN_FIELD", {**_registration("HDE-EPIC998", [good]), "note": "x"})
    for field in ("epic_id", "crd_id", "sha256", "size_bytes", "discovered_physical_path"):
        refused("UNKNOWN_FIELD", _registration("HDE-EPIC998", [{**good, field: "x"}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", ["not an object"]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{"artifact_key": "audit.qa.hde_epic998.x"}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{**good, "artifact_key": ""}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{**good, "notes": True}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{**good, "tokens": "EVIDENCE_PATH_PROOFS_OK"}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{**good, "tokens": [""]}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{**good, "path": rel}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{**good, "path": f"{record}.path_proof.txt"}]))
    for path in ("/etc/passwd", f"audit/qa/{NEW_EPIC_DIR}/../hde-epic043/README.md",
                 f"audit/qa/{NEW_EPIC_DIR}/./pr-01/record.txt", "audit/qa/hde-epic043/qa_step_logs_manifest.json"):
        refused("ENTRY_OUTSIDE_ROOT", _registration("HDE-EPIC998", [{**good, "path": path}]))
    refused("ENTRY_NOT_REGULAR_FILE", _registration("HDE-EPIC998", [{**good, "path": f"audit/qa/{NEW_EPIC_DIR}/pr-01/absent.txt"}]))
    refused("ENTRY_NOT_REGULAR_FILE", _registration("HDE-EPIC998", [{**good, "path": f"audit/qa/{NEW_EPIC_DIR}/pr-01"}]))
    (repo / f"audit/qa/{NEW_EPIC_DIR}/pr-01/link.txt").symlink_to(repo / record)
    refused("ENTRY_NOT_REGULAR_FILE", _registration("HDE-EPIC998", [{**good, "path": f"audit/qa/{NEW_EPIC_DIR}/pr-01/link.txt"}]))
    (repo / f"audit/qa/{NEW_EPIC_DIR}/pr-01/link.txt").unlink()
    for key in ("audit.qa.hde_epic043.pr01.record", "epic998", "audit.qa.hde_epic998.", "hde_epic998.pr01.record"):
        refused("FOREIGN_KEY_PREFIX", _registration("HDE-EPIC998", [{**good, "artifact_key": key}]))
    refused("DUPLICATE_KEY", _registration("HDE-EPIC998", [good, {**good}]), write=True)
    registration = _write_registration(repo, NEW_EPIC_DIR, _registration("HDE-EPIC998", [good]))
    registration.unlink()
    registration.mkdir()
    _refused(repo, f"EVIDENCE_REGISTRATION_NOT_REGULAR_FILE:{rel}: ", "--check")
    registration.rmdir()
    registration.symlink_to(repo / "audit/qa/hde-epic043" / REGISTRATION_REL)
    _refused(repo, f"EVIDENCE_REGISTRATION_NOT_REGULAR_FILE:{rel}: ", "--check")
    registration.unlink()
    assert _snapshot(repo) == before


def test_an_entry_naming_a_derived_row_is_refused(registration_repo: Path) -> None:
    repo = registration_repo
    before = _snapshot(repo)
    for change_dir, change_id, entry in (
        ("hde-crd-0002", "HDE-CRD-0002", {
            "artifact_key": "audit.qa.hde_crd_0002.qa_step_logs_manifest",
            "path": "audit/qa/hde-crd-0002/qa_step_logs_manifest.json",
        }),
        ("hde-epic043", "HDE-EPIC043", {
            "artifact_key": "audit.qa.hde_epic043.close.copy",
            "path": "audit/qa/hde-epic043/acceptance_map_viability.log",
        }),
    ):
        path = repo / "audit/qa" / change_dir / REGISTRATION_REL
        original = path.read_bytes()
        document = json.loads(original)
        document["entries"].append(entry)
        path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        assert change_id == document["change_id"]
        _refused(repo, f"EVIDENCE_REGISTRATION_DERIVED_ROW:audit/qa/{change_dir}/{REGISTRATION_REL}: ", "--check")
        path.write_bytes(original)
    assert _snapshot(repo) == before


def test_an_aliased_qa_root_or_00_meta_is_refused_and_a_plain_file_is_not_a_change(registration_repo: Path) -> None:
    repo = registration_repo
    before = _snapshot(repo)
    (repo / "audit/qa" / NEW_EPIC_DIR).write_text("not a change\n", encoding="utf-8")
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))
    (repo / "audit/qa" / NEW_EPIC_DIR).unlink()
    (repo / "audit/qa" / NEW_EPIC_DIR).symlink_to(repo / "audit/qa/hde-epic043", target_is_directory=True)
    _refused(repo, f"EVIDENCE_REGISTRATION_NOT_REGULAR_FILE:audit/qa/{NEW_EPIC_DIR}/{REGISTRATION_REL}: the QA root is aliased", "--check")
    (repo / "audit/qa" / NEW_EPIC_DIR).unlink()
    (repo / "audit/qa" / NEW_EPIC_DIR).mkdir()
    (repo / "audit/qa" / NEW_EPIC_DIR / "00_meta").symlink_to(repo / "audit/qa/hde-epic043/00_meta", target_is_directory=True)
    _refused(repo, f"EVIDENCE_REGISTRATION_NOT_REGULAR_FILE:audit/qa/{NEW_EPIC_DIR}/{REGISTRATION_REL}: 00_meta", "--check")
    (repo / "audit/qa" / NEW_EPIC_DIR / "00_meta").unlink()
    assert _snapshot(repo) == before


def test_an_unregistered_crd_is_not_admitted_to_publication(registration_repo: Path) -> None:
    from tools.evidence import update_evidence_index as writer

    with pytest.raises(ValueError, match="^CRD_QA_NOT_ADMITTED:HDE-CRD-9998: no evidence registration$"):
        writer.crd_qa_admission("HDE-CRD-9998")
    with pytest.raises(ValueError, match="^CRD_QA_NOT_ADMITTED:HDE-CRD-12: malformed CRD ID$"):
        writer.crd_qa_admission("HDE-CRD-12")
    repo = registration_repo
    (repo / "audit/qa" / NEW_CRD_DIR).mkdir()
    result = _crd_program(repo, '''
second = qa.HarnessConfig(crd_id="HDE-CRD-9998", repo_root=writer.ROOT)
writer.publish_crd_check_family(second, (observed(),), captured_at_utc=timestamp)
''')
    assert result.returncode != 0
    assert "governed CRD publication " + _admits_only_the_tracked_crds("HDE-CRD-9998") in result.stderr


def _registered_changes_in_checkout() -> list[str]:
    from tools.evidence import update_evidence_index as writer

    return sorted(writer.registered_changes())


@pytest.mark.parametrize("change_id", _registered_changes_in_checkout())
def test_each_registration_reproduces_its_rows(change_id: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Non-vacuity (instruction S-1): byte identity alone does not show a registration
    produces its rows, because the existing Index is read first. With the change's rows
    removed from the payload, its registration regenerates the committed Index byte for
    byte; with the registration hidden as well, its rows are absent and nothing else moves."""
    from tools.evidence import update_evidence_index as writer

    committed = writer.HUMAN_INDEX.read_bytes()
    registrations = writer.registered_changes()
    registration = registrations[change_id]
    if change_id.startswith("HDE-CRD-"):
        prefix = registration.key_prefixes[0] + "."
        owned = {
            (row["artifact_key"], row["discovered_physical_path"])
            for row in json.loads(committed)
            if row["artifact_key"].startswith(prefix)
        }
    else:
        owned = {(row["artifact_key"], row["discovered_physical_path"]) for row in registration.entries}
    assert owned
    payload = [row for row in json.loads(committed) if (row["artifact_key"], row["discovered_physical_path"]) not in owned]
    seed = tmp_path / "INDEX.json"
    seed.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(writer, "HUMAN_INDEX", seed)
    assert writer._render_human_index(writer._load_human_index()) == committed

    hidden = {key: value for key, value in registrations.items() if key != change_id}
    monkeypatch.setattr(writer, "registered_changes", lambda: dict(hidden))
    rows = writer._load_human_index()
    assert writer._render_human_index(rows) == writer._render_human_index(
        [row for row in json.loads(committed) if (row["artifact_key"], row["discovered_physical_path"]) not in owned]
    )


# The 18 moved rows whose produced_at_utc a loader computed from another tracked file
# (Audit EC-15: moved as a literal, with a test that it still equals its source).
COMPUTED_PRODUCED_AT = (
    ("HDE-EPIC033", "epic033.acceptance_map_viability", "json", "artifacts/vendor/hdapi_v2/source_inventory.json"),
    ("HDE-EPIC033", "epic033.qa_meta_doc_deltas", "json", "artifacts/vendor/hdapi_v2/source_inventory.json"),
    ("HDE-EPIC033", "epic033.token_matrix", "json", "artifacts/vendor/hdapi_v2/source_inventory.json"),
    ("HDE-EPIC034", "epic034.pr01.source_selection_check", "json", "artifacts/vendor/hdapi_v2/source_selection.snapshot.json"),
    ("HDE-EPIC034", "epic034.pr02.request_shaping_check", "json", "artifacts/vendor/hdapi_v2/request_shaping.snapshot.json"),
    ("HDE-EPIC034", "epic034.pr03.response_mapping_check", "json", "artifacts/vendor/hdapi_v2/response_mapping.snapshot.json"),
    ("HDE-EPIC034", "epic034.pr04.boundary_check", "line:generated_at_utc=", "artifacts/vendor/hdapi_v2/adapter_boundary_proof.log"),
    ("HDE-EPIC034", "epic034.pr04.w005_final_validation_log", "line:produced_at_utc=", "audit/qa/hde-epic034/pr-04/w-005_final_validation.log"),
    ("HDE-EPIC034", "epic034.pr04.w005_final_validation_report", "line:produced_at_utc=", "audit/qa/hde-epic034/pr-04/w-005_final_validation_report.md"),
    ("HDE-EPIC034", "epic034.pr05.closed_rails_check", "line:generated_at_utc=", "artifacts/vendor/hdapi_v2/closed_rails_refusal.txt"),
    ("HDE-EPIC034", "epic034.pr06.ops_smoke_evidence_binding", "binding", "audit/qa/hde-epic034/pr-06/ops_smoke_evidence_binding.log"),
    ("HDE-EPIC036", "epic036.pr01.route_policy_decision", "json", "artifacts/vendor/hdapi_v2/bg_resolve_route_policy.snapshot.json"),
    ("HDE-EPIC037", "epic037.ops01.ops_evidence_pointer", "ops01", ""),
    ("HDE-EPIC037", "epic037.pr01.qa_meta_doc_deltas", "json", "artifacts/vendor/hdapi_v2/hde_epic037_field_sufficiency_proof.json"),
    ("HDE-EPIC037", "epic037.pr05.acceptance_map_viability", "json", "docs/acceptance_map_epic037.json"),
    ("HDE-EPIC037", "epic037.pr05.parent_evidence_binding", "json", "docs/acceptance_map_epic037.json"),
    ("HDE-EPIC037", "epic037.pr05.qa_meta_doc_deltas", "json", "docs/acceptance_map_epic037.json"),
    ("HDE-EPIC037", "epic037.pr05.token_matrix", "json", "docs/acceptance_map_epic037.json"),
)


@pytest.mark.parametrize(("change_id", "key", "kind", "source"), COMPUTED_PRODUCED_AT)
def test_moved_computed_produced_at_still_equals_its_source(change_id: str, key: str, kind: str, source: str) -> None:
    from tools.evidence import update_evidence_index as writer

    literal = {row["artifact_key"]: row for row in writer.registered_entries(change_id)}[key]["produced_at_utc"]
    if kind == "json":
        expected = json.loads((ROOT / source).read_text(encoding="utf-8"))["generated_at_utc"]
    elif kind.startswith("line:"):
        marker = kind.removeprefix("line:")
        expected = next(
            line.split("=", 1)[1]
            for line in (ROOT / source).read_text(encoding="utf-8").splitlines()
            if line.startswith(marker)
        )
    elif kind == "binding":
        assert any(
            line.startswith("ops02_result_hde_ferm008_2_evidence_ready=true")
            for line in (ROOT / source).read_text(encoding="utf-8").splitlines()
        )
        expected = "2026-06-24T06:28:13Z"
    else:
        expected = {row["produced_at_utc"] for row in writer._load_epic037_ops01_entries()}
        assert len(expected) == 1
        expected = expected.pop()
    assert literal == expected


# --- declared Coagulation evidence families (HDE-EPIC044 WU-PR-01; Audit EC-16; R-09, R-13) ---

DECLARED_FAMILY_TABLE = {
    "dependency_lock": (("build.requirements_lock", "requirements.lock"),),
    "sbom": (
        ("build.sbom.cyclonedx_json", "sbom/cyclonedx.json"),
        ("build.sbom.cyclonedx_json_sha256", "sbom/cyclonedx.json.sha256"),
    ),
    "start_command_capture": (("runtime.start_command_capture_txt", "artifacts/proofs/start_command_capture.txt"),),
    "env_pins": (("runtime.env_pins_txt", "artifacts/proofs/env_pins.txt"),),
    "internal_version": tuple(
        (key, f"artifacts/ops/internal_version/{name}")
        for key, name in (
            ("INTVER_BODY_GET_V1", "body_get.json"),
            ("INTVER_BODY_GET_SHA256_V1", "body_get.sha256"),
            ("INTVER_HEADERS_GET_V1", "headers_get.txt"),
            ("INTVER_HEADERS_HEAD_V1", "headers_head.txt"),
            ("INTVER_HEADERS_COND_IF_NONE_MATCH_V1", "headers_cond_if_none_match.txt"),
            ("INTVER_HEADERS_COND_IF_MODIFIED_SINCE_V1", "headers_cond_if_modified_since.txt"),
            ("INTVER_TWO_RUN_IDENTITY_V1", "two_run_identity.log"),
            ("INTVER_REQUEST_CHAIN_MANIFEST_V1", "request_chain_manifest.json"),
        )
    ),
    "probes": tuple(
        (f"ops.probes.{name.replace('.', '_')}", f"artifacts/ops/probes/{name}")
        for name in (
            "healthz_200.json", "healthz_200.headers.txt", "readyz_200.json", "readyz_200.headers.txt",
            "readyz_not_ready_503.json", "readyz_not_ready_503.headers.txt",
        )
    ),
    "shutdown": (("ops.probes.shutdown_sigterm_log", "artifacts/ops/probes/shutdown_sigterm.log"),),
    "writer_proofs": (
        ("proofs.production_writers_errors_headers_txt", "artifacts/proofs/production_writers_errors_headers.txt"),
        ("proofs.production_log_redaction_txt", "artifacts/proofs/production_log_redaction.txt"),
    ),
    "release_dryrun": (("ops.gates.release_dryrun_log", "audit/gates/ops/release_dryrun.log"),),
    "alerts": tuple(
        (f"ops.alerts.{name.replace('.', '_')}", f"artifacts/ops/alerts/{name}")
        for name in (
            "reader_availability_burn_rate.json", "http_5xx_spike.json", "vendor_429_spike.json",
            "a7_header_health.json", "evidence_index_failure.json", "circuit_breaker_activation.json",
            "cache_budget.json", "dashboard_hde_production.json",
        )
    ),
    "runbooks": (
        ("runbooks.build_verify_release_rollback_md", "docs/runbooks/build_verify_release_rollback.md"),
        ("runbooks.incidents_md", "docs/runbooks/incidents.md"),
    ),
}


def test_the_declared_families_are_exactly_the_plan_table():
    from tools.evidence import update_evidence_index as writer

    assert {family: tuple(members) for family, members in writer.DECLARED_EVIDENCE_FAMILIES.items()} == DECLARED_FAMILY_TABLE
    keys = [key for members in DECLARED_FAMILY_TABLE.values() for key, _path in members]
    assert len(keys) == len(set(keys))


def test_the_checkout_indexes_exactly_its_present_families():
    from tools.evidence import update_evidence_index as writer

    rows = {(row["artifact_key"], row["discovered_physical_path"]): row for row in writer._load_human_index()}
    for family, members in DECLARED_FAMILY_TABLE.items():
        present = [(key, path) for key, path in members if (ROOT / path).is_file()]
        assert present in ([], list(members)), family
        for key, path in members:
            if present:
                assert rows[(key, path)] == {"artifact_key": key, "discovered_physical_path": path}, family
            else:
                assert (key, path) not in rows, family
    for family in ("env_pins", "internal_version", "runbooks"):
        assert all((ROOT / path).is_file() for _key, path in DECLARED_FAMILY_TABLE[family]), family


def test_declared_families_are_complete_or_absent_and_refuse_partial_collision_and_alias(tmp_path: Path) -> None:
    repo = _copy_repo(tmp_path)
    before = _snapshot(repo)
    probes = [path for _key, path in DECLARED_FAMILY_TABLE["probes"]]

    # Absent: no rows. Complete: one row each, written by the updater with path proofs.
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))
    for path in probes:
        _write_record(repo, path, "{}\n")
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))
    rows = _index_rows(repo)
    for key, path in DECLARED_FAMILY_TABLE["probes"]:
        assert rows[path] == {"artifact_key": key, "discovered_physical_path": path}
        assert (repo / f"{path}.path_proof.txt").is_file()
    complete = _snapshot(repo)

    # Partial: refused, and a failed write leaves every file as it was.
    (repo / probes[0]).unlink()
    _refused(repo, "DECLARED_FAMILY_INCOMPLETE:probes")
    assert _snapshot(repo) == complete
    # Absent while indexed: refused.
    for path in probes[1:]:
        (repo / path).unlink()
    _refused(repo, "DECLARED_FAMILY_INDEXED_BUT_ABSENT:probes", "--check")
    for path in probes:
        _write_record(repo, path, "{}\n")
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))

    # A present family member that is a symlink, or a directory on its way: refused.
    runbook = repo / "docs/runbooks/incidents.md"
    original = runbook.read_bytes()
    runbook.unlink()
    runbook.symlink_to(repo / "docs/runbooks/build_verify_release_rollback.md")
    _refused(repo, "DECLARED_FAMILY_ALIASED:runbooks", "--check")
    runbook.unlink()
    runbook.write_bytes(original)
    (repo / "artifacts/ops/probes").rename(repo / "artifacts/ops/probes-real")
    (repo / "artifacts/ops/probes").symlink_to(repo / "artifacts/ops/probes-real", target_is_directory=True)
    _refused(repo, "DECLARED_FAMILY_ALIASED:probes", "--check")
    (repo / "artifacts/ops/probes").unlink()
    (repo / "artifacts/ops/probes-real").rename(repo / "artifacts/ops/probes")
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))

    # A retained row that differs from its declaration: refused.
    index = repo / "docs/evidence/INDEX.json"
    original_index = index.read_bytes()
    entries = json.loads(original_index)
    entries.append({"artifact_key": "runtime.env_pins_txt", "discovered_physical_path": "artifacts/proofs/env_pins.copy.txt"})
    index.write_bytes((json.dumps(entries, separators=(",", ":"), sort_keys=True) + "\n").encode())
    _refused(repo, "DECLARED_FAMILY_COLLISION:env_pins", "--check")
    index.write_bytes(original_index)
    assert before != complete


# --- the bench evidence family (HDE-EPIC044 WU-PR-05 criterion 5; Audit EC-16; R-04) ---

SNAPSHOT_NAMES = ("reader_get_200", "reader_head_200", "reader_cond_304", "writer_no_store", "error_no_store")


def _bench_members(release_id: str) -> list[tuple[str, str]]:
    root = "artifacts/bench"
    transport = f"{root}/transport_headers_{release_id}"
    return [
        (f"bench.bench_report_{release_id}_json", f"{root}/bench_report_{release_id}.json"),
        (f"bench.parity_identity_{release_id}_log", f"{root}/parity_identity_{release_id}.log"),
        *(
            (f"bench.transport_headers_{release_id}.{name}_headers_txt", f"{transport}/{name}.headers.txt")
            for name in SNAPSHOT_NAMES
        ),
    ]


_BENCH_FAMILY_PATH = re.compile(
    r"artifacts/bench/(?:bench_report_(?P<report>[0-9a-f]{64})\.json"
    r"|parity_identity_(?P<log>[0-9a-f]{64})\.log"
    r"|transport_headers_(?P<snapshots>[0-9a-f]{64})/[a-z0-9_]+\.headers\.txt)"
)


def _assert_bench_rows(rows: dict[str, dict[str, object]], release_id: str, current_present: bool) -> None:
    """The Index rows under artifacts/bench/, grouped by the release_id each path names.

    The current release's family is complete or absent. A prior release's family stays
    indexed as history after a cut (HDE-CRD-0005 WU-PR-14, D-1 (b); HDE Governance
    Appendix C.5 names the paths by release_id): it is complete, each row exactly as
    declared for its release, each member present with its path proof. A row under
    artifacts/bench/ that names no release family is refused.
    """
    grouped: dict[str, dict[str, dict[str, object]]] = {}
    for path, row in rows.items():
        if path.startswith("artifacts/bench/"):
            match = _BENCH_FAMILY_PATH.fullmatch(path)
            assert match is not None, f"bench row outside a release family: {path}"
            grouped.setdefault(next(v for v in match.groupdict().values() if v), {})[path] = row
    current = {path for _key, path in _bench_members(release_id)}
    assert set(grouped.pop(release_id, {})) == (current if current_present else set())
    for prior, prior_rows in grouped.items():
        members = _bench_members(prior)
        assert set(prior_rows) == {path for _key, path in members}, f"partial bench family for release {prior}"
        for key, path in members:
            assert prior_rows[path] == {"artifact_key": key, "discovered_physical_path": path}
            assert (ROOT / path).is_file() and (ROOT / f"{path}.path_proof.txt").is_file()


def test_the_bench_family_is_the_r01_and_r02_outputs_at_release_derived_paths():
    from engine.config.registry_loader import load_active_mechanics_bundle
    from tools.bench import parity, report as bench_report
    from tools.evidence import update_evidence_index as writer

    release_id = writer._bench_release_id()
    assert release_id == hashlib.sha256((ROOT / "catalog/manifest.json").read_bytes()).hexdigest()
    assert release_id == load_active_mechanics_bundle().release_id
    families = writer.declared_evidence_families()
    assert {family: tuple(members) for family, members in families.items() if family != "bench"} == DECLARED_FAMILY_TABLE
    assert list(families["bench"]) == _bench_members(release_id)
    # One source of the names: the bench writer's own.
    names = bench_report.output_names(release_id)
    paths = [path for _key, path in families["bench"]]
    assert paths[0] == f"artifacts/bench/bench_report_{release_id}.json"
    assert paths[1] == f"artifacts/bench/{names['parity_log']}"
    assert {path.rsplit("/", 1)[0] + "/" for path in paths[2:]} == {f"artifacts/bench/{names['transport_headers']}"}
    assert tuple(writer._BENCH_SNAPSHOTS) == tuple(parity.SNAPSHOTS) == SNAPSHOT_NAMES
    # Complete or absent on the real tree: WU-PR-13 commits the family, so both states are lawful.
    present = [(ROOT / path).is_file() for path in paths]
    assert all(present) or not any(present)
    rows = {row["discovered_physical_path"]: row for row in writer._load_human_index()}
    _assert_bench_rows(rows, release_id, all(present))
    assert [(ROOT / f"{path}.path_proof.txt").is_file() for path in paths] == present


def test_a_prior_release_bench_family_is_kept_complete_and_a_partial_one_is_refused() -> None:
    """HDE-CRD-0005 WU-PR-14, D-1 (b): the real tree after the 2.0.2 cut keeps release 2.0.1's
    family (HDE-EPIC044 WU-PR-13's report) beside the current release's absent family. The rule
    accepts it; "exactly the current family" would refuse it; with one member's row gone it refuses."""
    from tools.evidence import update_evidence_index as writer

    release_id = writer._bench_release_id()
    rows = {row["discovered_physical_path"]: row for row in writer._load_human_index()}
    current = [path for _key, path in _bench_members(release_id)]
    present = all((ROOT / path).is_file() for path in current)
    bench = {path for path in rows if path.startswith("artifacts/bench/")}
    assert bench != (set(current) if present else set())  # a prior family is present
    _assert_bench_rows(rows, release_id, present)
    prior = sorted(bench - set(current))
    partial = {path: row for path, row in rows.items() if path != prior[0]}
    with pytest.raises(AssertionError, match="partial bench family"):
        _assert_bench_rows(partial, release_id, present)


def test_the_bench_family_is_complete_or_absent_and_refuses_partial_alias_and_collision(tmp_path: Path) -> None:
    from tools.evidence import update_evidence_index as writer

    repo = _copy_repo(tmp_path)
    members = _bench_members(writer._bench_release_id())
    paths = [path for _key, path in members]
    # Start from an absent family in the copy, whether or not the real tree holds it.
    _strip_from_copy(repo, paths[0], paths[1], paths[2].rsplit("/", 1)[0])

    # Absent: no rows, and a file beside the members is neither inspected nor indexed.
    _write_record(repo, "artifacts/bench/notes.txt", "beside\n")
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))
    (repo / "artifacts/bench/notes.txt").unlink()

    # Partial: the report alone, then four of five snapshots, are refused.
    report = {"provenance": {"generated_at_utc": "2026-12-11T09:18:38Z"}, "schema_version": "hde_bench_report.v2"}
    _write_record(repo, paths[0], json.dumps(report) + "\n")
    _refused(repo, "DECLARED_FAMILY_INCOMPLETE:bench")
    for path in paths[1:-1]:
        _write_record(repo, path, "x\n")
    _refused(repo, "DECLARED_FAMILY_INCOMPLETE:bench")

    # Complete: seven rows of exactly key and path, with path proofs, written by the updater.
    _write_record(repo, paths[-1], "x\n")
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))
    rows = _index_rows(repo)
    for key, path in members:
        assert rows[path] == {"artifact_key": key, "discovered_physical_path": path}
        assert (repo / f"{path}.path_proof.txt").is_file()

    # One member gone from an indexed family: partial; every member gone: indexed but absent.
    (repo / paths[1]).unlink()
    _refused(repo, "DECLARED_FAMILY_INCOMPLETE:bench", "--check")
    for path in paths:
        if (repo / path).exists():
            (repo / path).unlink()
    _refused(repo, "DECLARED_FAMILY_INDEXED_BUT_ABSENT:bench", "--check")
    for path in paths:
        _write_record(repo, path, json.dumps(report) + "\n" if path == paths[0] else "x\n")
    _success(_run(repo, "tools/evidence/update_evidence_index.py", "--check"))

    # An aliased snapshot directory: refused.
    transport = repo / paths[2].rsplit("/", 1)[0]
    transport.rename(transport.with_name(transport.name + "-real"))
    transport.symlink_to(transport.with_name(transport.name + "-real"), target_is_directory=True)
    _refused(repo, "DECLARED_FAMILY_ALIASED:bench", "--check")
    transport.unlink()
    transport.with_name(transport.name + "-real").rename(transport)

    # A retained row that differs from its declaration: refused.
    index = repo / "docs/evidence/INDEX.json"
    entries = json.loads(index.read_bytes())
    entries.append({"artifact_key": members[0][0], "discovered_physical_path": "artifacts/bench/other.json"})
    index.write_bytes((json.dumps(entries, separators=(",", ":"), sort_keys=True) + "\n").encode())
    _refused(repo, "DECLARED_FAMILY_COLLISION:bench", "--check")


@pytest.mark.parametrize("epic_id", ("HDE-EPIC042", "HDE-EPIC044"))
def test_epic_qa_root_files_have_canonical_registration(epic_id: str) -> None:
    from tools.evidence import update_evidence_index as writer

    root_rel = f"audit/qa/hde-epic{epic_id.removeprefix('HDE-EPIC')}"
    registration = writer.registered_changes()[epic_id]
    assert all("tokens" not in row for row in registration.entries)
    registered = {str(row["discovered_physical_path"]) for row in registration.entries}
    files = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / root_rel).rglob("*")
        if path.is_file()
        and not path.name.endswith(".path_proof.txt")
        and path.relative_to(ROOT).as_posix() != registration.rel_path
    }
    # The admitted close pack owns the close-run primaries and viability log.
    _, close_entries = writer._epic_close_entries(())
    close_paths = {
        str(row["discovered_physical_path"])
        for row in close_entries
        if row.get("epic_id") == epic_id
        and str(row["discovered_physical_path"]).startswith(f"{root_rel}/")
    }
    assert registered
    assert registered.isdisjoint(close_paths)
    assert files == registered | close_paths


# --- Ops evidence registration by identity (HDE-EPIC044 WU-PR-15; HDE-COAG008 as extended) ---
#
# The Ops registration file, audit/ops/<change-dir>/00_meta/evidence_registration.json,
# follows the QA-root rule above with the Ops root and the Ops key prefix
# audit.ops.hde_epicNNN. / audit.ops.hde_crd_NNNN.; ROW_COLLISION refuses an entry whose
# key or path another row source produces.

UPDATER = "tools/evidence/update_evidence_index.py"
OPS_EPIC_KEY = "audit.ops.hde_epic998.wu_ops_01.result"
# Three real rows another source produces under an existing Ops root: a per-change
# loader row, an HDE-EPIC043 smoke row and a static per-change row.
OPS_COLLISION_ROWS = (
    ("hde-epic037", "HDE-EPIC037", "audit/ops/hde-epic037/ops-hde-epic037-001/adapter_mapping_result_summary.json"),
    ("hde-epic043", "HDE-EPIC043", "audit/ops/hde-epic043/wu-ops-01/smoke/body_get.json"),
    ("hde-epic038", "HDE-EPIC038", "audit/ops/hde-epic038/ops-03/checksums.sha256"),
)
# The ten primaries of the WU-OPS-01 Ops Task Record v1.0, section 6 (placeholders only).
WU_OPS_01_NAMES = (
    "preflight.json",
    "production-before.json",
    "production-after.json",
    "staging-posture.json",
    "staging-identity.json",
    "runtime-keys.json",
    "platform-facts.json",
    "actions.log",
    "result.json",
    "checksums.sha256",
)


def _write_ops_registration(repo: Path, change_dir: str, document: object) -> Path:
    path = repo / "audit/ops" / change_dir / REGISTRATION_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    text = document if isinstance(document, str) else json.dumps(document, indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8")
    return path


def _index_pairs(repo: Path) -> set[tuple[str, str]]:
    return {
        (row["artifact_key"], row["discovered_physical_path"])
        for row in json.loads((repo / "docs/evidence/INDEX.json").read_bytes())
    }


@pytest.fixture
def ops_repo(tmp_path: Path) -> Path:
    repo = _copy_repo(tmp_path)
    for change_dir in (NEW_EPIC_DIR, NEW_CRD_DIR, "hde-epic997", "hde-epic996"):
        assert not (repo / "audit/ops" / change_dir).exists(), change_dir
    return repo


def test_a_new_epic_and_a_new_crd_register_ops_evidence_with_no_updater_edit(ops_repo: Path) -> None:
    repo = ops_repo
    updater_sha = _sha256(repo / UPDATER)
    epic_file = f"audit/ops/{NEW_EPIC_DIR}/wu-ops-01/result.json"
    crd_file = f"audit/ops/{NEW_CRD_DIR}/wu-ops-01/actions.log"
    _write_record(repo, epic_file, '{"state": "fixture"}\n')
    _write_record(repo, crd_file, "2026-12-08T23:57:52Z S-0 fixture action\n")
    _write_ops_registration(repo, NEW_EPIC_DIR, _registration("HDE-EPIC998", [{
        "artifact_key": OPS_EPIC_KEY,
        "path": epic_file,
        "record_type": "fixture_ops_record",
        "schema_version": "1.0",
    }]))
    _write_ops_registration(repo, NEW_CRD_DIR, _registration("HDE-CRD-9998", [{
        "artifact_key": "audit.ops.hde_crd_9998.wu_ops_01.actions_log",
        "path": crd_file,
    }]))

    _success(_run(repo, UPDATER))
    rows = _index_by_key(repo)
    assert rows[OPS_EPIC_KEY] == {
        "artifact_key": OPS_EPIC_KEY,
        "discovered_physical_path": epic_file,
        "epic_id": "HDE-EPIC998",
        "record_type": "fixture_ops_record",
        "schema_version": "1.0",
    }
    assert rows["audit.ops.hde_crd_9998.wu_ops_01.actions_log"] == {
        "artifact_key": "audit.ops.hde_crd_9998.wu_ops_01.actions_log",
        "crd_id": "HDE-CRD-9998",
        "discovered_physical_path": crd_file,
    }
    mirror = (repo / "artifacts/evidence_index.jsonl").read_text(encoding="utf-8")
    for path in (epic_file, crd_file):
        assert mirror.count(f'"discovered_physical_path":"{path}"') == 1
        assert (repo / f"{path}.path_proof.txt").is_file()
    # The registration file is an input, never a row.
    assert not [pair for pair in _index_pairs(repo) if pair[1].endswith(REGISTRATION_REL) and "/ops/" in pair[1]]
    _checks(repo)
    before = _snapshot(repo)
    _success(_run(repo, UPDATER))
    assert _snapshot(repo) == before
    assert _sha256(repo / UPDATER) == updater_sha


def test_no_listing_infers_an_ops_row(ops_repo: Path) -> None:
    repo = ops_repo
    before = _snapshot(repo)
    for relative in (
        "audit/ops/hde-epic043/wu-ops-99/unregistered.txt",  # an existing Ops root without the file
        "audit/ops/hde-epic997/wu-ops-01/unregistered.txt",  # an identity-form Ops root without the file
        f"audit/ops/{NEW_EPIC_DIR}/wu-ops-01/unregistered.txt",  # beside a registration with no entries
    ):
        _write_record(repo, relative)
    _write_ops_registration(repo, NEW_EPIC_DIR, _registration("HDE-EPIC998", []))
    _success(_run(repo, UPDATER))
    assert _snapshot(repo) == before
    _success(_run(repo, UPDATER, "--check"))


def test_ops_registration_refusals_are_named_and_leave_the_tree_unchanged(ops_repo: Path) -> None:
    repo = ops_repo
    before = _snapshot(repo)
    record = f"audit/ops/{NEW_EPIC_DIR}/wu-ops-01/result.json"
    qa_record = f"audit/qa/{NEW_EPIC_DIR}/pr-01/record.txt"
    _write_record(repo, record)
    _write_record(repo, qa_record)
    good = {"artifact_key": OPS_EPIC_KEY, "path": record}
    rel = f"audit/ops/{NEW_EPIC_DIR}/{REGISTRATION_REL}"

    def refused(name: str, document: object, *, write: bool = False) -> None:
        _write_ops_registration(repo, NEW_EPIC_DIR, document)
        args = () if write else ("--check",)
        _refused(repo, f"EVIDENCE_REGISTRATION_{name}:{rel}: ", *args)
        assert _snapshot(repo) == before

    refused("NOT_STRICT_JSON", "{not json")
    refused("NOT_STRICT_JSON", '{"change_id": "HDE-EPIC998", "change_id": "HDE-EPIC998"}')
    refused("INVALID_DOCUMENT", [good])
    refused("INVALID_DOCUMENT", {"change_id": "HDE-EPIC998", "schema_version": "evidence_registration.v1"})
    refused("INVALID_DOCUMENT", {**_registration("HDE-EPIC998", []), "entries": {}})
    refused("SCHEMA_VERSION", {**_registration("HDE-EPIC998", [good]), "schema_version": "evidence_registration.v2"})
    refused("FOREIGN_CHANGE", _registration("HDE-EPIC044", [good]))
    refused("UNKNOWN_FIELD", {**_registration("HDE-EPIC998", [good]), "note": "x"})
    for field in ("epic_id", "crd_id", "sha256", "size_bytes", "discovered_physical_path"):
        refused("UNKNOWN_FIELD", _registration("HDE-EPIC998", [{**good, field: "x"}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", ["not an object"]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{"artifact_key": OPS_EPIC_KEY}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{**good, "artifact_key": ""}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{**good, "notes": True}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{**good, "tokens": [""]}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{**good, "path": rel}]))
    refused("INVALID_ENTRY", _registration("HDE-EPIC998", [{**good, "path": f"{record}.path_proof.txt"}]))
    for path in (
        "/etc/passwd",
        f"audit/ops/{NEW_EPIC_DIR}/../hde-epic043/README.md",
        f"audit/ops/{NEW_EPIC_DIR}/./wu-ops-01/result.json",
        qa_record,  # under the change's own QA root
        "audit/ops/hde-epic043/wu-ops-01/smoke/body_get.json",  # under another change's Ops root
    ):
        refused("ENTRY_OUTSIDE_ROOT", _registration("HDE-EPIC998", [{**good, "path": path}]))
    refused("ENTRY_NOT_REGULAR_FILE", _registration("HDE-EPIC998", [{**good, "path": f"audit/ops/{NEW_EPIC_DIR}/wu-ops-01/absent.json"}]))
    refused("ENTRY_NOT_REGULAR_FILE", _registration("HDE-EPIC998", [{**good, "path": f"audit/ops/{NEW_EPIC_DIR}/wu-ops-01"}]))
    link = repo / f"audit/ops/{NEW_EPIC_DIR}/wu-ops-01/link.json"
    link.symlink_to(repo / record)
    refused("ENTRY_NOT_REGULAR_FILE", _registration("HDE-EPIC998", [{**good, "path": f"audit/ops/{NEW_EPIC_DIR}/wu-ops-01/link.json"}]))
    link.unlink()
    aliased_dir = repo / f"audit/ops/{NEW_EPIC_DIR}/aliased"
    aliased_dir.symlink_to(repo / f"audit/ops/{NEW_EPIC_DIR}/wu-ops-01", target_is_directory=True)
    refused("ENTRY_NOT_REGULAR_FILE", _registration("HDE-EPIC998", [{**good, "path": f"audit/ops/{NEW_EPIC_DIR}/aliased/result.json"}]))
    aliased_dir.unlink()
    for key in (
        "audit.qa.hde_epic998.wu_ops_01.result",  # the QA-root prefix
        "epic998.wu_ops_01.result",  # the QA root's legacy form
        "audit.ops.hde_epic043.wu_ops_01.result",  # another change's Ops prefix
        "audit.ops.hde_epic998.",
        "audit.ops.hde_epic998",
        "hde_epic998.wu_ops_01.result",
    ):
        refused("FOREIGN_KEY_PREFIX", _registration("HDE-EPIC998", [{**good, "artifact_key": key}]))
    refused("DUPLICATE_KEY", _registration("HDE-EPIC998", [good, {**good}]), write=True)
    registration = _write_ops_registration(repo, NEW_EPIC_DIR, _registration("HDE-EPIC998", [good]))
    registration.unlink()
    registration.mkdir()
    _refused(repo, f"EVIDENCE_REGISTRATION_NOT_REGULAR_FILE:{rel}: ", "--check")
    registration.rmdir()
    registration.symlink_to(repo / "audit/qa/hde-epic044" / REGISTRATION_REL)
    _refused(repo, f"EVIDENCE_REGISTRATION_NOT_REGULAR_FILE:{rel}: ", "--check")
    registration.unlink()
    assert _snapshot(repo) == before


def test_an_aliased_ops_root_or_00_meta_is_refused_and_a_plain_file_is_not_a_change(ops_repo: Path) -> None:
    repo = ops_repo
    before = _snapshot(repo)
    root = repo / "audit/ops" / NEW_EPIC_DIR
    rel = f"audit/ops/{NEW_EPIC_DIR}/{REGISTRATION_REL}"
    root.write_text("not a change\n", encoding="utf-8")
    _success(_run(repo, UPDATER, "--check"))
    root.unlink()
    root.symlink_to(repo / "audit/ops/hde-epic043", target_is_directory=True)
    _refused(repo, f"EVIDENCE_REGISTRATION_NOT_REGULAR_FILE:{rel}: the Ops root is aliased", "--check")
    root.unlink()
    root.mkdir()
    (root / "00_meta").symlink_to(repo / "audit/qa/hde-epic044/00_meta", target_is_directory=True)
    _refused(repo, f"EVIDENCE_REGISTRATION_NOT_REGULAR_FILE:{rel}: 00_meta", "--check")
    (root / "00_meta").unlink()
    assert _snapshot(repo) == before


def test_an_ops_entry_another_row_source_produces_is_refused(ops_repo: Path) -> None:
    repo = ops_repo
    before = _snapshot(repo)
    indexed = {path for _key, path in _index_pairs(repo)}
    for change_dir, change_id, path in OPS_COLLISION_ROWS:
        assert path in indexed and (repo / path).is_file(), path
        key = "audit.ops." + change_dir.replace("-", "_") + ".collision"
        registration = _write_ops_registration(repo, change_dir, _registration(change_id, [{"artifact_key": key, "path": path}]))
        for args in (("--check",), ()):
            _refused(repo, f"EVIDENCE_REGISTRATION_ROW_COLLISION:audit/ops/{change_dir}/{REGISTRATION_REL}: {key}", *args)
            assert _snapshot(repo) == before
        shutil.rmtree(registration.parent)
    _success(_run(repo, UPDATER, "--check"))


def test_an_ops_registration_admits_no_crd_to_qa_publication(ops_repo: Path) -> None:
    repo = ops_repo
    actions = f"audit/ops/{NEW_CRD_DIR}/wu-ops-01/actions.log"
    _write_record(repo, actions)
    _write_ops_registration(repo, NEW_CRD_DIR, _registration("HDE-CRD-9998", [{
        "artifact_key": "audit.ops.hde_crd_9998.wu_ops_01.actions_log",
        "path": actions,
    }]))
    _success(_crd_program(repo, '''
assert "HDE-CRD-9998" in writer.ops_registered_changes()
assert "HDE-CRD-9998" not in writer.registered_changes()
assert "HDE-CRD-9998" not in writer.admitted_crd_qa()
try:
    writer.crd_qa_admission("HDE-CRD-9998")
except ValueError as exc:
    assert str(exc) == "CRD_QA_NOT_ADMITTED:HDE-CRD-9998: no evidence registration", exc
else:
    raise AssertionError("an Ops registration admitted a CRD to QA publication")
'''))
    (repo / "audit/qa" / NEW_CRD_DIR).mkdir()
    result = _crd_program(repo, '''
second = qa.HarnessConfig(crd_id="HDE-CRD-9998", repo_root=writer.ROOT)
writer.publish_crd_check_family(second, (observed(),), captured_at_utc=timestamp)
''')
    assert result.returncode != 0
    assert "governed CRD publication " + _admits_only_the_tracked_crds("HDE-CRD-9998") in result.stderr


def test_the_epic044_ops_registration_admits_the_ten_wu_ops_01_paths(ops_repo: Path) -> None:
    repo = ops_repo
    entries = []
    for name in WU_OPS_01_NAMES:
        path = f"audit/ops/hde-epic044/wu-ops-01/{name}"
        if name == "actions.log":
            _write_record(repo, path, "2026-12-08T23:57:52.942123+00:00 | fixture action\n")
        elif name != "checksums.sha256":
            _write_record(repo, path, "placeholder\n")
        entries.append({
            "artifact_key": "audit.ops.hde_epic044.wu_ops_01." + name.replace(".", "_").replace("-", "_"),
            "path": path,
        })
    base = "audit/ops/hde-epic044/wu-ops-01"
    listed = [name for name in WU_OPS_01_NAMES if name != "checksums.sha256"]
    _write_record(repo, f"{base}/checksums.sha256", "".join(f"{_sha256(repo / base / name)}  {name}\n" for name in listed))
    _write_ops_registration(repo, "hde-epic044", _registration("HDE-EPIC044", entries))
    _success(_run(repo, UPDATER))
    pairs = _index_pairs(repo)
    for entry in entries:
        assert (entry["artifact_key"], entry["path"]) in pairs
        assert (repo / f"{entry['path']}.path_proof.txt").is_file()
    assert len([pair for pair in pairs if pair[0].startswith("audit.ops.hde_epic044.")]) == len(WU_OPS_01_NAMES)
    _checks(repo)


def test_ops_rows_are_the_admitted_entries_on_every_run(ops_repo: Path) -> None:
    repo = ops_repo
    record = f"audit/ops/{NEW_EPIC_DIR}/wu-ops-01/result.json"
    _write_record(repo, record)
    _write_ops_registration(repo, NEW_EPIC_DIR, _registration("HDE-EPIC998", [{"artifact_key": OPS_EPIC_KEY, "path": record}]))
    _success(_run(repo, UPDATER))
    first = _snapshot(repo)
    _success(_run(repo, UPDATER))  # the earlier run's row is this registration's own, not a collision
    assert _snapshot(repo) == first
    _success(_run(repo, UPDATER, "--check"))

    _write_ops_registration(repo, NEW_EPIC_DIR, _registration("HDE-EPIC998", [{
        "artifact_key": OPS_EPIC_KEY, "path": record, "notes": "amended", "tokens": ["B_TOKEN", "A_TOKEN"],
    }]))
    _success(_run(repo, UPDATER))  # an amended entry replaces its row
    assert _index_by_key(repo)[OPS_EPIC_KEY]["notes"] == "amended"
    amended = _snapshot(repo)
    _success(_run(repo, UPDATER))
    assert _snapshot(repo) == amended
    _success(_run(repo, UPDATER, "--check"))

    _write_ops_registration(repo, NEW_EPIC_DIR, _registration("HDE-EPIC998", []))
    _success(_run(repo, UPDATER))  # a removed entry loses its row and Mirror line
    assert not [pair for pair in _index_pairs(repo) if pair[0].startswith("audit.ops.hde_epic998.")]
    assert f'"discovered_physical_path":"{record}"' not in (repo / "artifacts/evidence_index.jsonl").read_text(encoding="utf-8")
    _checks(repo)


def test_no_other_row_source_produces_an_ops_key():
    from tools.evidence import update_evidence_index as writer

    form = writer.OPS_REGISTRATION_KEY_RE
    ops_pairs = {
        (str(row["artifact_key"]), str(row["discovered_physical_path"]))
        for registration in writer.ops_registered_changes().values()
        for row in registration.entries
    }
    others = [
        row for row in writer._load_human_index()
        if (row["artifact_key"], row["discovered_physical_path"]) not in ops_pairs
    ]
    assert others
    assert not [row["artifact_key"] for row in others if form.match(str(row["artifact_key"]))]
    static = [
        row
        for name in dir(writer)
        if name.endswith("_ARTIFACTS") or name in ("BASELINE_ENTRIES", "CATALOG_VALIDATION_ENTRIES")
        if isinstance(getattr(writer, name), (list, tuple))
        for row in getattr(writer, name)
        if isinstance(row, dict)
    ]
    assert static
    assert not [row["artifact_key"] for row in static if form.match(str(row.get("artifact_key")))]
    members = [member for family in writer.declared_evidence_families().values() for member in family]
    assert members
    assert not [key for key, _path in members if form.match(key)]
    assert not [path for _key, path in members if path.startswith("audit/ops/")]
    tokens = json.loads((ROOT / "docs/acceptance_map_epic020.json").read_text(encoding="utf-8"))["token_status"]
    assert tokens
    assert not [token for token in tokens if form.match(token)]


def test_the_index_ops_rows_are_exactly_the_admitted_entries():
    from tools.evidence import update_evidence_index as writer

    indexed = {
        (row["artifact_key"], row["discovered_physical_path"])
        for row in json.loads(writer.HUMAN_INDEX.read_bytes())
        if writer.OPS_REGISTRATION_KEY_RE.match(row["artifact_key"])
    }
    admitted = {
        (str(row["artifact_key"]), str(row["discovered_physical_path"]))
        for registration in writer.ops_registered_changes().values()
        for row in registration.entries
    }
    assert indexed == admitted


# --- HDE-CRD-0005 WU-PR-16: production times (IF-12) and the bounded refresh (IF-13) ---------
#
# The updater's --check and the Mirror check run as the two separate programs
# they are, on one disposable copy whose altered records are rebound here so
# that every digest, size and sentinel is right and only a time is wrong.

MIRROR_CHECK = "ci/checks/check_mirror_schema.sh"
MIRROR_FILE = "artifacts/evidence_index.jsonl"
CORE_REPORT = "artifacts/core/purity/purity_report.json"
READER_SUMMARY = "audit/gates/parity/reader_cli/summary.json"
RELEASE_BINDING = "artifacts/vendor/hdapi_v2/release_binding.snapshot.json"
SCHEMA_DECLARATION = "docs/schemas/core/engine_core_purity_report.schema.json"
GENERATION_FREE = "audit/gates/parity/reader_cli/ab.json"
A7_BENCH_REPORT = "audit/ops/hde-epic044/wu-ops-02/a7-baseline/bench_report.json"
FUTURE = "2099-01-01T00:00:00Z"


def _mirror_rows(repo: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in (repo / MIRROR_FILE).read_bytes().splitlines()]


def _proof_fields(repo: Path, relative: str) -> dict[str, str]:
    text = (repo / f"{relative}.path_proof.txt").read_text(encoding="utf-8")
    return dict(line.split(": ", 1) for line in text.splitlines())


def _write_proof(repo: Path, relative: str, produced: str, **extra: str) -> None:
    data = (repo / relative).read_bytes()
    fields = {
        "path": relative, "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), **extra,
        "mtime_utc": produced, "produced_at_utc": produced,
    }
    (repo / f"{relative}.path_proof.txt").write_text("".join(f"{key}: {value}\n" for key, value in fields.items()))


def _bind_time(repo: Path, relative: str, produced: str, *, row_times: dict[str, str] | None = None) -> None:
    """Rebind one record in the copy at a given time, with every byte binding valid."""
    data = (repo / relative).read_bytes()
    rows = _mirror_rows(repo)
    for row in rows:
        if row["discovered_physical_path"] == relative:
            time = (row_times or {}).get(str(row["artifact_key"]), produced)
            row.update(sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data), produced_at_utc=time)
    _write_proof(repo, relative, produced)
    line = lambda row: json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n"
    own, = [row for row in rows if row["artifact_key"] == "index.machine_mirror"]
    own["sha256"] = body = hashlib.sha256("".join(line(row) for row in rows if row is not own).encode()).hexdigest()
    while own["size_bytes"] != len("".join(map(line, rows)).encode()):
        own["size_bytes"] = len("".join(map(line, rows)).encode())
    (repo / MIRROR_FILE).write_text("".join(map(line, rows)))
    _write_proof(repo, MIRROR_FILE, str(own["produced_at_utc"]), mirror_body_sha256=body)
    (repo / f"{MIRROR_FILE}.sha256").write_text(f"{_sha256(repo / MIRROR_FILE)}  {MIRROR_FILE}\n")
    _write_proof(repo, f"{MIRROR_FILE}.sha256", str(own["produced_at_utc"]))


@pytest.fixture(scope="module")
def _chronology_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _copy_repo(tmp_path_factory.mktemp("chronology"))


@pytest.fixture
def chronology_repo(_chronology_copy: Path):
    """The module's one copy, restored after each case."""
    before = {path: path.read_bytes() for path in _chronology_copy.rglob("*") if path.is_file() and not path.is_symlink()}
    yield _chronology_copy
    for path in _chronology_copy.rglob("*"):
        if path.is_file() and not path.is_symlink() and path not in before:
            path.unlink()
    for path, content in before.items():
        if not path.exists() or path.read_bytes() != content:
            path.write_bytes(content)


def _altered(repo: Path, relative: str, alter) -> str:
    """Apply one text change to a real payload and return its generation time."""
    path = repo / relative
    text = path.read_text(encoding="utf-8")
    match = re.search(r'"generated_at_utc": ?"([^"]+)"', text)
    changed = alter(text, match)
    assert changed != text
    path.write_text(changed, encoding="utf-8")
    return match.group(1)


def _replace_time(value: str):
    return lambda text, match: text[:match.start(1)] + value + text[match.end(1):]


def _repeat_field(text: str, match) -> str:
    return text[:match.start()] + match.group(0) + "," + text[match.start():]


def _drop_field(text: str, match) -> str:
    end = match.end()
    return text[:match.start()] + text[end + 1:] if text[end] == "," else text[:match.start() - 1] + text[end:]


def _repeat_provenance(text: str, match) -> str:
    return text.replace('"provenance":', '"provenance":{},"provenance":', 1)


GENERATION_REFUSALS = {
    # case: (payload, change, field, updater reason, Mirror check reason)
    "root-missing": (CORE_REPORT, _drop_field, "$.generated_at_utc", "MISSING_FIELD", "MISSING"),
    "root-duplicate": (CORE_REPORT, _repeat_field, "$.generated_at_utc", "DUPLICATE_FIELD", "DUPLICATE"),
    "root-malformed": (CORE_REPORT, _replace_time("2026-99-99T00:00:00Z"), "$.generated_at_utc", "INVALID_TIME", "INVALID"),
    "root-not-utc": (
        CORE_REPORT, _replace_time("2025-01-01T00:00:00+02:00"), "$.generated_at_utc", "INVALID_TIME", "INVALID",
    ),
    "root-future": (READER_SUMMARY, _replace_time(FUTURE), "$.generated_at_utc", "EARLIER_THAN_RECORDED", "AFTER_PRODUCTION"),
    "bench-missing": (
        A7_BENCH_REPORT, _drop_field, "$.provenance.generated_at_utc", "MISSING_FIELD", "MISSING",
    ),
    "bench-later": (
        A7_BENCH_REPORT, _replace_time(FUTURE), "$.provenance.generated_at_utc", "EARLIER_THAN_RECORDED", "AFTER_PRODUCTION",
    ),
    "bench-duplicate-provenance": (A7_BENCH_REPORT, _repeat_provenance, "$.provenance", "DUPLICATE_FIELD", "DUPLICATE"),
}


def _assert_both_refuse(repo: Path, relative: str, field: str, updater_reason: str, mirror_reason: str, secret: str = "") -> None:
    keys = ",".join(sorted(str(row["artifact_key"]) for row in _mirror_rows(repo) if row["discovered_physical_path"] == relative))
    before = _whole_tree_state(repo)
    updater = _run(repo, "tools/evidence/update_evidence_index.py", "--check")
    mirror = _run(repo, MIRROR_CHECK)
    assert _whole_tree_state(repo) == before
    assert updater.returncode != 0 and mirror.returncode != 0
    assert updater.stderr.splitlines()[-1] == f"PRODUCTION_TIME_{updater_reason}:{keys}:{relative}:{field}"
    lines = mirror.stderr.splitlines()
    assert [re.sub(r":\d+:", ":", line, count=1) for line in lines] == [f"{mirror_reason}:{keys}:{relative}:{field}"]
    assert mirror.stdout == "" and "Traceback" not in updater.stderr + mirror.stderr
    assert not secret or secret not in updater.stdout + updater.stderr + mirror.stderr


@pytest.mark.parametrize("case", GENERATION_REFUSALS)
def test_both_programs_refuse_a_generation_time_that_breaks_the_rule(chronology_repo: Path, case: str) -> None:
    relative, alter, field, updater_reason, mirror_reason = GENERATION_REFUSALS[case]
    _altered(chronology_repo, relative, alter)
    _bind_time(chronology_repo, relative, _proof_fields(chronology_repo, relative)["produced_at_utc"])
    _assert_both_refuse(
        chronology_repo, relative, field, updater_reason, f"GENERATION_{mirror_reason}",
        secret=FUTURE if "EARLIER" in updater_reason else "",
    )


@pytest.mark.parametrize("relative", [CORE_REPORT, READER_SUMMARY, A7_BENCH_REPORT])
def test_both_programs_accept_production_at_generation_and_refuse_one_second_before(chronology_repo: Path, relative: str) -> None:
    text = (chronology_repo / relative).read_text(encoding="utf-8")
    generated = re.search(r'"generated_at_utc": ?"([^"]+)"', text).group(1)
    _bind_time(chronology_repo, relative, generated)
    if relative != A7_BENCH_REPORT:  # that row's time is a registered event, compared separately
        _success(_run(chronology_repo, "tools/evidence/update_evidence_index.py", "--check"))
    _success(_run(chronology_repo, MIRROR_CHECK))

    earlier = f"{generated[:17]}{int(generated[17:19]) - 1:02d}Z"
    _bind_time(chronology_repo, relative, earlier)
    field = "$.provenance.generated_at_utc" if relative == A7_BENCH_REPORT else "$.generated_at_utc"
    _assert_both_refuse(chronology_repo, relative, field, "EARLIER_THAN_RECORDED", "GENERATION_AFTER_PRODUCTION")


def test_declarations_quoted_times_and_records_without_one_are_not_generation(chronology_repo: Path) -> None:
    old = "2025-01-01T00:00:00Z"
    declared = json.loads((chronology_repo / SCHEMA_DECLARATION).read_bytes())
    assert isinstance(declared["properties"]["generated_at_utc"], dict)
    assert b"generated_at_utc" not in (chronology_repo / GENERATION_FREE).read_bytes()
    for relative in (SCHEMA_DECLARATION, GENERATION_FREE):
        _bind_time(chronology_repo, relative, old)
    binding = json.loads((chronology_repo / RELEASE_BINDING).read_bytes())
    quoted = binding["pr_evidence_bindings"]["pr01_hde_ferm008_3_provider_outcome"]
    quoted["generated_at_utc"] = FUTURE
    (chronology_repo / RELEASE_BINDING).write_text(json.dumps(binding, sort_keys=True, separators=(",", ":")) + "\n")
    _bind_time(chronology_repo, RELEASE_BINDING, binding["generated_at_utc"])
    _success(_run(chronology_repo, "tools/evidence/update_evidence_index.py", "--check"))
    _success(_run(chronology_repo, MIRROR_CHECK))

    # The same record's own root time still counts.
    _bind_time(chronology_repo, RELEASE_BINDING, old)
    _assert_both_refuse(
        chronology_repo, RELEASE_BINDING, "$.generated_at_utc", "EARLIER_THAN_RECORDED", "GENERATION_AFTER_PRODUCTION"
    )


@pytest.mark.parametrize("relative", ["docs/ENDPOINTS_CATALOG.json", MIRROR_FILE], ids=["alias", "self-record"])
def test_both_programs_refuse_a_row_whose_time_differs_from_the_proof(chronology_repo: Path, relative: str) -> None:
    keys = sorted(str(row["artifact_key"]) for row in _mirror_rows(chronology_repo) if row["discovered_physical_path"] == relative)
    proof = chronology_repo / f"{relative}.path_proof.txt"
    produced = _proof_fields(chronology_repo, relative)["produced_at_utc"]
    if relative == MIRROR_FILE:
        proof.write_text(proof.read_text().replace(f"produced_at_utc: {produced}", "produced_at_utc: 2098-01-01T00:00:00Z"))
    else:
        assert len(keys) == 2
        _bind_time(chronology_repo, relative, produced, row_times={keys[1]: "2098-01-01T00:00:00Z"})
    updater = _run(chronology_repo, "tools/evidence/update_evidence_index.py", "--check")
    mirror = _run(chronology_repo, MIRROR_CHECK)
    assert updater.returncode != 0 and mirror.returncode != 0
    assert updater.stderr.splitlines()[-1] == f"PRODUCTION_TIME_ALIAS_MISMATCH:{keys[-1]}:{relative}:produced_at_utc"
    mismatch, = mirror.stderr.splitlines()
    assert re.sub(r":\d+:", ":", mismatch, count=1) == f"PRODUCED_MISMATCH:{keys[-1]}:{relative}:produced_at_utc"


def test_the_mirror_check_is_its_own_program() -> None:
    source = (ROOT / MIRROR_CHECK).read_text(encoding="utf-8")
    imports = re.findall(r"^(?:import|from) (\S+)", source, re.MULTILINE)
    assert set(imports) <= {"datetime", "hashlib", "json", "re", "sys", "pathlib"}
    assert "update_evidence_index" not in source


def test_a_replaced_payload_and_an_added_one_are_bound_at_the_run_time(registration_repo: Path) -> None:
    """The two ways the 2.0.2 records took an old time: replaced bytes and a new file."""
    repo = registration_repo
    # Replaced: the owner writes a later generation into a payload the ledger already binds.
    prior = _proof_fields(repo, CORE_REPORT)["produced_at_utc"]
    start = subprocess.run(["date", "-u", "+%Y-%m-%dT%H:%M:%SZ"], capture_output=True, text=True, check=True).stdout.strip()
    _altered(repo, CORE_REPORT, _replace_time(start))
    # Added: a report no earlier ledger holds, registered with no production time.
    added = f"audit/ops/{NEW_CRD_DIR}/wu-ops-01/bench_report.json"
    _write_record(repo, added, json.dumps({
        "provenance": {"generated_at_utc": start}, "schema_version": "hde_bench_report.v2",
    }) + "\n")
    path = repo / "audit/ops" / NEW_CRD_DIR / REGISTRATION_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_registration("HDE-CRD-9998", [{
        "artifact_key": "audit.ops.hde_crd_9998.wu_ops_01.bench_report", "path": added,
    }])))
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    times = {_proof_fields(repo, relative)["produced_at_utc"] for relative in (CORE_REPORT, added, MIRROR_FILE)}
    assert len(times) == 1 and min(times) >= start > prior
    _checks(repo)
    state = _whole_tree_state(repo, metadata=True)
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    assert _whole_tree_state(repo, metadata=True) == state


def test_an_early_registration_is_refused_before_any_write_and_an_old_record_is_kept(registration_repo: Path) -> None:
    repo = registration_repo
    base = f"audit/ops/{NEW_CRD_DIR}/wu-ops-01"
    header = {"check_id": "qa-01", "schema_version": "pf27.step_log_header.v2", "timestamp_utc": "2026-12-22T03:59:45Z"}
    _write_record(repo, f"{base}/actions.log", "2026-12-22T02:53:44Z S-1 preflight\n2026-12-22T03:59:45Z S-5 stage\n")
    _write_record(repo, f"{base}/run.txt", "schema: fixture_record.v1\nrun.time_utc: 2026-12-22T03:59:45Z\n")
    _write_record(repo, f"{base}/primary.log", json.dumps(header, sort_keys=True) + "\nbody\n")
    listed = "".join(f"{_sha256(repo / base / name)}  {name}\n" for name in ("actions.log", "primary.log", "run.txt"))
    _write_record(repo, f"{base}/checksums.sha256", listed)
    registration = repo / "audit/ops" / NEW_CRD_DIR / REGISTRATION_REL
    registration.parent.mkdir(parents=True, exist_ok=True)
    # The known older records keep their own faults: a write run visits them and changes none.
    old = "audit/qa/hde-crd-0001/checks/qa-01-setup/primary.log"
    timestamp = json.loads((repo / old).read_text(encoding="utf-8").splitlines()[0])["timestamp_utc"]
    assert _proof_fields(repo, old)["produced_at_utc"] < timestamp

    def register(name: str, produced: str) -> None:
        registration.write_text(json.dumps(_registration("HDE-CRD-9998", [{
            "artifact_key": f"audit.ops.hde_crd_9998.wu_ops_01.{name}", "path": f"{base}/{name}", "produced_at_utc": produced,
        }])))

    for name, field in (
        ("actions.log", "line 2"), ("run.txt", "run.time_utc"), ("primary.log", "header.timestamp_utc"),
        ("checksums.sha256", f"line 1:{base}/actions.log:line 2"),
    ):
        register(name, "2026-12-22T03:59:37Z")
        before = _whole_tree_state(repo, metadata=True)
        result = _run(repo, "tools/evidence/update_evidence_index.py")
        assert result.returncode != 0
        assert result.stderr.splitlines()[-1] == (
            f"PRODUCTION_TIME_EARLIER_THAN_RECORDED:audit.ops.hde_crd_9998.wu_ops_01.{name}:{base}/{name}:{field}"
        )
        assert "proofs refreshed" not in result.stdout
        assert _whole_tree_state(repo, metadata=True) == before
    unchanged = (repo / f"{old}.path_proof.txt").read_bytes()
    register("checksums.sha256", "2026-12-22T03:59:45Z")
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    assert _proof_fields(repo, f"{base}/checksums.sha256")["produced_at_utc"] == "2026-12-22T03:59:45Z"
    # The same bytes with a corrected event time are rebound to it.
    register("checksums.sha256", "2026-12-22T03:59:52Z")
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    assert _proof_fields(repo, f"{base}/checksums.sha256")["produced_at_utc"] == "2026-12-22T03:59:52Z"
    assert (repo / f"{old}.path_proof.txt").read_bytes() == unchanged
    _checks(repo)


REFRESH_ALIASED = "docs/ENDPOINTS_CATALOG.json"
REFRESH_PATHS = (GENERATION_FREE, REFRESH_ALIASED)
ORIENTATION = "audit/gates/topology/orientation_demo.txt"


def _refresh_entry(repo: Path, relative: str) -> dict[str, object]:
    return {
        "artifact_keys": sorted(
            str(row["artifact_key"]) for row in _mirror_rows(repo) if row["discovered_physical_path"] == relative
        ),
        "path": relative,
        "primary_sha256": _sha256(repo / relative),
        "prior_proof_sha256": _sha256(repo / f"{relative}.path_proof.txt"),
    }


def _refresh_request(repo: Path, *paths: str) -> dict[str, object]:
    return {"entries": [_refresh_entry(repo, path) for path in paths], "orientation": _refresh_entry(repo, ORIENTATION)}


def _refresh(repo: Path, tmp_path: Path, request: object) -> subprocess.CompletedProcess[str]:
    path = tmp_path / "refresh-request.json"
    path.write_text(request if isinstance(request, str) else json.dumps(request))
    return _run(repo, "tools/evidence/update_evidence_index.py", "--refresh-proofs", str(path))


def test_the_bounded_refresh_rebinds_only_the_named_proofs_and_replays_as_a_no_op(registration_repo: Path, tmp_path: Path) -> None:
    repo = registration_repo
    before = _whole_tree_state(repo)
    request = _refresh_request(repo, *REFRESH_PATHS)
    _success(_refresh(repo, tmp_path, request))
    after = _whole_tree_state(repo)
    changed = {path for path in after if after[path] != before.get(path)}
    refreshed = {f"{path}.path_proof.txt" for path in (*REFRESH_PATHS, ORIENTATION)}
    assert changed == refreshed | {
        MIRROR_FILE, f"{MIRROR_FILE}.path_proof.txt", f"{MIRROR_FILE}.sha256", f"{MIRROR_FILE}.sha256.path_proof.txt",
    }
    times = {_proof_fields(repo, path)["produced_at_utc"] for path in (*REFRESH_PATHS, ORIENTATION, MIRROR_FILE)}
    assert len(times) == 1
    _checks(repo)

    # The consumed request describes a proof that no longer exists: drift, not completion.
    state = _whole_tree_state(repo, metadata=True)
    stale = _refresh(repo, tmp_path, request)
    assert stale.returncode != 0 and "PROOF_REFRESH_PROOF_MISMATCH:" in stale.stderr
    # The replay names the proofs the operation wrote, and writes nothing.
    replay = _refresh_request(repo, *REFRESH_PATHS)
    for entry in (*replay["entries"], replay["orientation"]):
        entry["already_corrected"] = True
    result = _refresh(repo, tmp_path, replay)
    _success(result)
    assert "proofs refreshed: 0; already corrected: 3" in result.stdout
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    assert _whole_tree_state(repo, metadata=True) == state
    # A replayed entry beside a new one is left alone.
    replay["entries"][1].pop("already_corrected")
    _success(_refresh(repo, tmp_path, replay))
    kept = _whole_tree_state(repo)
    assert kept[f"{GENERATION_FREE}.path_proof.txt"] == after[f"{GENERATION_FREE}.path_proof.txt"]
    _checks(repo)


def _refresh_fault(repo: Path, request: dict[str, object], fault: str) -> object:
    entry = request["entries"][1]
    if fault == "missing-alias":
        entry["artifact_keys"] = entry["artifact_keys"][:1]
    elif fault == "foreign-key":
        entry["artifact_keys"] = sorted([*entry["artifact_keys"], "foreign.key"])
    elif fault in ("primary", "proof"):
        entry["primary_sha256" if fault == "primary" else "prior_proof_sha256"] = "0" * 64
    elif fault == "wrong-path":
        entry["path"] = "README.md"
    elif fault == "traversal":
        entry["path"] = f"docs/../{REFRESH_ALIASED}"
    elif fault == "skeleton":
        request["entries"].append(_refresh_entry(repo, "docs/evidence/INDEX.json"))
    elif fault == "event":
        request["entries"].append(_refresh_entry(repo, A7_BENCH_REPORT))
    elif fault == "duplicate-path":
        request["entries"].append(dict(entry))
    elif fault == "unknown-field":
        entry["produced_at_utc"] = FUTURE
    elif fault == "duplicate-field":
        return json.dumps(request).replace('"path":', '"path": "x", "path":', 1)
    elif fault == "empty":
        request["entries"] = []
    return request


@pytest.mark.parametrize(("fault", "refusal"), [
    ("missing-alias", "KEYS_MISMATCH"), ("foreign-key", "KEYS_MISMATCH"), ("primary", "PRIMARY_MISMATCH"),
    ("proof", "PROOF_MISMATCH"), ("wrong-path", "PROOF_MISSING"), ("traversal", "INVALID_ENTRY"),
    ("skeleton", "SKELETON_PATH"), ("event", "EVENT_RECORD"), ("duplicate-path", "DUPLICATE_PATH"),
    ("unknown-field", "INVALID_ENTRY"), ("duplicate-field", "INVALID_REQUEST"), ("empty", "INVALID_REQUEST"),
])
def test_the_bounded_refresh_refuses_the_whole_set_on_one_failed_precondition(
    chronology_repo: Path, tmp_path: Path, fault: str, refusal: str
) -> None:
    request = _refresh_fault(chronology_repo, _refresh_request(chronology_repo, *REFRESH_PATHS), fault)
    if fault == "wrong-path":  # that file exists and is not evidence
        request["entries"][1]["primary_sha256"] = _sha256(chronology_repo / "README.md")
    before = _whole_tree_state(chronology_repo, metadata=True)
    result = _refresh(chronology_repo, tmp_path, request)
    assert result.returncode != 0
    assert result.stderr.splitlines()[-1].startswith(f"PROOF_REFRESH_{refusal}:")
    assert "proofs refreshed" not in result.stdout
    assert _whole_tree_state(chronology_repo, metadata=True) == before


@pytest.mark.parametrize("failure", ["changed-preimage", "write", "post-check"])
def test_an_interrupted_bounded_refresh_restores_the_whole_tree(chronology_repo: Path, tmp_path: Path, failure: str) -> None:
    path = tmp_path / "refresh-request.json"
    path.write_text(json.dumps(_refresh_request(chronology_repo, *REFRESH_PATHS)))
    before = _whole_tree_state(chronology_repo, metadata=True)
    result = subprocess.run([sys.executable, "-c", f"""
from tools.evidence import update_evidence_index as writer
failure = {failure!r}
publish, run = writer._publish_staged, writer._run_once
published = []
def failing_publish(staged):
    if failure == "write":
        targets = sorted(staged)
        publish({{path: staged[path] for path in targets[:-1]}})
        raise OSError("injected failure after earlier writes")
    publish(staged)
    published.append(True)
def failing_run(*, check, **kwargs):
    if published and check:
        raise RuntimeError("injected failure of the final check")
    run(check=check, **kwargs)
def changed_preimage(entries):
    if writer._ACTIVE_WRITE_TRANSACTION is not None:
        raise writer._refresh_refusal("PROOF_MISMATCH", "injected concurrent change")
    original_bytes(entries)
writer._publish_staged = failing_publish
if failure == "post-check":
    writer._run_once = failing_run
if failure == "changed-preimage":
    original_bytes, writer._assert_refresh_bytes = writer._assert_refresh_bytes, changed_preimage
try:
    writer.main(["--refresh-proofs", {str(path)!r}])
except (OSError, RuntimeError, SystemExit) as exc:
    assert "injected" in str(exc), exc
else:
    raise AssertionError("an injected failure returned success")
assert writer._ACTIVE_REFRESH == {{}} and writer._ACTIVE_CAPTURE is None
assert writer._ACTIVE_WRITE_TRANSACTION is None and writer._STAGED_VIEW is None
"""], cwd=chronology_repo, env=ENV, capture_output=True, text=True, check=False)
    _success(result)
    assert "proofs refreshed" not in result.stdout
    assert _whole_tree_state(chronology_repo, metadata=True) == before


def test_config_publication_rebinds_regenerated_gate_logs_and_no_unchanged_primary(config_repo: Path) -> None:
    """The gate's content time is not its proofs' time, for both families and both aliases."""
    repo = config_repo
    logs = (
        "audit/gates/canonical_json/json_canon_compare.log",
        "audit/gates/canonical_json/json_canonical_check.log",
        "audit/gates/json_gate/canonical/json_gate_check_log.ndjson",
        "audit/gates/json_gate/canonical/json_gate_compare_log.ndjson",
    )
    records = (
        "audit/gates/canonical_json/canonical_json.gate.json",
        "audit/gates/json_gate/canonical/json_gate_structured_record.json",
    )
    current = {log: (repo / log).read_bytes() for log in logs}
    for log in logs:
        (repo / log).write_bytes(b"{}\n" + current[log])
    _success(_run(repo, "tools/evidence/update_evidence_index.py"))
    unchanged = {path: (repo / f"{path}.path_proof.txt").read_bytes() for path in (*records, *CONFIG_LOGS)}
    rows = {(row["artifact_key"], row["discovered_physical_path"]): row for row in _mirror_rows(repo)}
    _success(_config_program(repo, "publish()"))
    content_time = json.loads((repo / records[0]).read_bytes())["generated_at_utc"]
    for log in logs:
        assert (repo / log).read_bytes() == current[log]
        assert _proof_fields(repo, log)["produced_at_utc"] > content_time
    assert unchanged == {path: (repo / f"{path}.path_proof.txt").read_bytes() for path in unchanged}
    moved = {row["discovered_physical_path"] for row in _mirror_rows(repo)
             if rows[(row["artifact_key"], row["discovered_physical_path"])] != row}
    assert moved == {*logs, MIRROR_FILE}
    assert sum(row["discovered_physical_path"] in logs for row in _mirror_rows(repo)) == 6  # two logs have two keys
    _checks(repo)
    state = _whole_tree_state(repo, metadata=True)
    _success(_config_program(repo, "publish()"))
    assert _whole_tree_state(repo, metadata=True) == state


def test_config_publication_moves_a_production_time_only_with_new_bytes():
    from tools.evidence import update_evidence_index as writer

    identity = ("catalog.catalog_schema_validation", CONFIG_LOGS[0])
    row = {"artifact_key": identity[0], "discovered_physical_path": identity[1], "sha256": "a", "produced_at_utc": "t1"}
    before = {identity: row}

    def refused(after: dict[str, object], changed: frozenset[str], mirror: bool = True) -> bool:
        try:
            writer._config_logical_delta(before, {identity: after}, changed_primaries=changed, mirror=mirror)
        except ValueError as exc:
            assert str(exc).startswith("CONFIG_PUBLICATION_UNRELATED_RECORD_DRIFT:")
            return True
        return False

    changed = frozenset({identity[1]})
    assert not refused({**row, "sha256": "b", "produced_at_utc": "t2"}, changed)
    assert refused({**row, "produced_at_utc": "t2"}, changed)  # selected, but its bytes did not change
    assert refused({**row, "sha256": "b", "produced_at_utc": "t2"}, frozenset())  # not in the changed set
    assert refused({**row, "sha256": "b", "produced_at_utc": "t2"}, changed, mirror=False)
    assert refused({**row, "sha256": "b", "produced_at_utc": "t2", "role": "other"}, changed)
