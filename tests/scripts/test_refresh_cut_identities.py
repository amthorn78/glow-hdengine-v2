"""HDE-CRD-0006 S09 (WU-PR-07): the command that refreshes the two recorded values after a release cut.

The measured report and the AB/BA proof are small stand-ins: the corpus is really scored once in CI, by
tests/tools/test_score_distribution.py. One case runs the real command on this tree.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from engine.config.registry_loader import SchemaValidationError, load_active_mechanics_bundle
from engine.serializer.canon import sercanon
from scripts import refresh_cut_identities as command
from tools.evidence.run_sanity_pipeline import ReleaseNotAdmitted

ROOT = Path(__file__).resolve().parents[2]
PROOF = {"outcome": "EVALUATED", "top_level_pass": True}
OLD = {"release_id": "0" * 64, "version": "1.9.9"}


class Tree:
    """The files the command reads or writes, copied, with a baseline and a pin of an earlier release."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.bundle = load_active_mechanics_bundle()
        self.pin, self.baseline = tmp_path / "pin.py", tmp_path / "baseline.json"
        self.record = tmp_path / command.abba.OPEN_ABBA_REL
        self.committed = json.loads(command.scores.BASELINE_PATH.read_bytes())
        self.old = {**self.committed, "release": {**self.committed["release"], **OLD},
                    "source": "measured at release 1.9.9 (SOME WORK-UNIT), counts unchanged"}
        self.record.parent.mkdir(parents=True)
        self.record.write_bytes(sercanon(PROOF))
        self.digest = command.abba.sha(sercanon(PROOF))
        self.pin.write_text(f'A = 1\nFROZEN_OPEN_ABBA_SHA256 = "{"1" * 64}"\nB = 2\n', encoding="utf-8")
        self.baseline.write_bytes(sercanon(self.old))
        self.report = {"release": {**self.committed["release"], "release_id": self.bundle.release_id,
                                   "version": self.bundle.manifest.version},
                       "band_counts": self.committed["band_counts"]}
        self.runs = 0
        monkeypatch.setattr(command, "PIN_PATH", self.pin)
        monkeypatch.setattr(command.scores, "BASELINE_PATH", self.baseline)
        monkeypatch.setattr(command.scores, "run_reference", self.measure)
        monkeypatch.setattr(command.abba, "ROOT", tmp_path)
        monkeypatch.setattr(command.abba, "build_fixture_proof", lambda: dict(PROOF))

    def measure(self, compare: str) -> dict:
        assert compare == "baseline"
        self.runs += 1
        return self.report

    def files(self) -> tuple[bytes, bytes]:
        return self.pin.read_bytes(), self.baseline.read_bytes()


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    for key, value in {"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "1", "ALLOW_NETWORK": "0"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(ROOT)
    return Tree(tmp_path, monkeypatch)


def _refused(tree: Tree, capsys: pytest.CaptureFixture[str], code: str) -> None:
    before = tree.files()
    assert command.main([]) == 1
    assert capsys.readouterr().err == f"REFRESH_CUT_IDENTITIES_REFUSED:{code}\n"
    assert tree.files() == before


def test_a_new_release_refreshes_both_values_and_nothing_else(tree: Tree, capsys) -> None:
    assert command.main([]) == 0
    version = tree.bundle.manifest.version
    assert capsys.readouterr().out == f"REFRESH_CUT_IDENTITIES:REFRESHED:{version}\n"
    assert tree.pin.read_text(encoding="utf-8") == f'A = 1\nFROZEN_OPEN_ABBA_SHA256 = "{tree.digest}"\nB = 2\n'
    assert tree.baseline.read_bytes() == sercanon({
        **tree.old, "release": {**tree.old["release"], "release_id": tree.bundle.release_id, "version": version},
        "source": f"measured at release {version}, counts unchanged"})
    refreshed = tree.files()
    assert command.main([]) == 0
    assert capsys.readouterr().out == "REFRESH_CUT_IDENTITIES:CURRENT\n"
    assert (tree.files(), tree.runs) == (refreshed, 1)


def test_an_interrupted_run_finishes_with_the_same_bytes(tree: Tree, monkeypatch) -> None:
    class Interrupted:
        read_bytes = tree.baseline.read_bytes

        def write_bytes(self, _data: bytes) -> None:
            raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(command.scores, "BASELINE_PATH", Interrupted())
        with pytest.raises(KeyboardInterrupt):
            command.main([])
    half = tree.files()
    assert tree.digest.encode() in half[0] and half[1] == sercanon(tree.old)
    assert command.main([]) == 0
    assert tree.files()[0] == half[0] and json.loads(tree.files()[1])["release"] == tree.report["release"]


@pytest.mark.parametrize("scope", ("overall", "per_category"))
def test_changed_counts_are_refused(tree: Tree, capsys, scope: str) -> None:
    counts = json.loads(json.dumps(tree.committed["band_counts"]))
    row = counts["overall"] if scope == "overall" else counts["per_category"]["harmony"]
    row["Cool"], row["Open"] = row["Cool"] - 1, row["Open"] + 1
    tree.report["band_counts"] = counts
    _refused(tree, capsys, "DISTRIBUTION_CHANGED")


def test_another_corpus_is_refused(tree: Tree, capsys, monkeypatch, tmp_path: Path) -> None:
    other = tmp_path / "corpus.json"
    other.write_bytes(command.scores.CORPUS_PATH.read_bytes() + b"\n")
    monkeypatch.setattr(command.scores, "CORPUS_PATH", other)
    _refused(tree, capsys, "SCORE_DISTRIBUTION_CORPUS_INVALID")


def test_another_configuration_is_refused(tree: Tree, capsys) -> None:
    tree.old["release"]["config_id"] = "another-configuration"
    tree.baseline.write_bytes(sercanon(tree.old))
    _refused(tree, capsys, "CONFIGURATION_CHANGED")


def test_a_changed_proof_without_a_new_release_is_refused(tree: Tree, capsys) -> None:
    tree.baseline.write_bytes(sercanon(tree.committed))
    _refused(tree, capsys, "PROOF_CHANGED_WITHOUT_A_NEW_RELEASE")


@pytest.mark.parametrize(("path", "data", "code"), (
    ("pin", b"RENAMED = 1\n", "PIN_NOT_FOUND"),
    ("baseline", sercanon({"schema": "another"}), "SCORE_DISTRIBUTION_BASELINE_INVALID"),
))
def test_a_file_in_another_form_is_refused(tree: Tree, capsys, path: str, data: bytes, code: str) -> None:
    getattr(tree, path).write_bytes(data)
    _refused(tree, capsys, code)


def test_a_source_that_names_no_release_is_refused(tree: Tree, capsys) -> None:
    tree.baseline.write_bytes(sercanon({**tree.old, "source": "measured once"}))
    _refused(tree, capsys, "SOURCE_NAMES_NO_RELEASE")


def test_a_stale_record_and_a_failed_proof_are_refused(tree: Tree, monkeypatch) -> None:
    before = tree.files()
    tree.record.write_bytes(sercanon({**PROOF, "release": "earlier"}))
    with pytest.raises(SystemExit, match=f"DRIFT:{command.abba.OPEN_ABBA_REL}"):
        command.main([])
    monkeypatch.setattr(command.abba, "build_fixture_proof", lambda: {**PROOF, "top_level_pass": False})
    with pytest.raises(SystemExit, match="OPEN_RAILS_ABBA_PREDICATES_FAILED"):
        command.main([])
    assert tree.files() == before


def test_a_release_that_is_not_admitted_ends_with_exit_3(tree: Tree, monkeypatch, capsys) -> None:
    before = tree.files()
    monkeypatch.setattr(command.abba, "build_fixture_proof",
                        lambda: command.abba._not_admitted_fixture_proof(ReleaseNotAdmitted()))
    monkeypatch.setattr(command.abba, "FROZEN_OPEN_ABBA_SHA256", tree.digest)
    with pytest.raises(SystemExit) as stopped:
        command.main([])
    assert stopped.value.code == 3 and tree.files() == before
    assert capsys.readouterr().out == f"{command.abba.NOT_ADMITTED_LINE}\n"


def test_a_manifest_of_another_version_is_a_plain_refusal(tree: Tree, monkeypatch, capsys) -> None:
    def refuse() -> dict:
        raise SchemaValidationError("RELEASE_VERSION_MISMATCH", "another version")

    monkeypatch.setattr(command.abba, "build_fixture_proof", refuse)
    _refused(tree, capsys, "RELEASE_VERSION_MISMATCH")


def test_open_rails_are_refused(tree: Tree, monkeypatch, capsys) -> None:
    monkeypatch.setenv("ALLOW_NETWORK", "1")
    _refused(tree, capsys, "RAILS_CLOSED_REQUIRED:[('ALLOW_NETWORK', '0')]")


def test_the_real_command_finds_this_tree_current() -> None:
    files = (command.PIN_PATH, command.scores.BASELINE_PATH)
    before = [path.read_bytes() for path in files]
    env = {**os.environ, "LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "1", "ALLOW_NETWORK": "0"}
    completed = subprocess.run([sys.executable, "scripts/refresh_cut_identities.py"], cwd=ROOT, env=env,
                               capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.splitlines()[-1] == "REFRESH_CUT_IDENTITIES:CURRENT"
    assert [path.read_bytes() for path in files] == before
