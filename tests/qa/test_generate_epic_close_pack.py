from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import signal
import shutil
import stat
import struct
import subprocess
import zlib
from collections.abc import Callable
from pathlib import Path, PurePosixPath

import pytest
from jsonschema import Draft202012Validator

from tools.pf_tool_inputs import resolver as pf_inputs
from tools.pf_tool_inputs.refresh import git_blob_id, write_input_set
from tools.qa import generate_epic_close_pack as close_pack


ROOT = Path(__file__).resolve().parents[2]
SOURCE_REL = "close/epic123.json"
REPORT_REL = "audit/EPIC-123_close_report.md"
MANIFEST_REL = "audit/EPIC-123_MANIFEST.json"


@pytest.fixture(autouse=True)
def closed_rails(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in close_pack.CLOSED_RAILS.items():
        monkeypatch.setenv(key, value)


def _git(repo: Path, *args: str, check: bool = True) -> str:
    completed = subprocess.run(
        ("git", *args),
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and completed.returncode != 0:
        raise AssertionError(completed.stderr)
    return completed.stdout.strip()


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
        + "\n",
        encoding="utf-8",
    )


def _valid_source() -> dict[str, object]:
    return {
        "schema_version": "epic_close_candidate_source.v1",
        "epic_id": "HDE-EPIC123",
        "plan_path": "plans/epic123.md",
        "evidence_inputs": [
            {"binding": "determinism", "path": "evidence/determinism.txt"},
            {"binding": "scope", "path": "evidence/scope.json"},
        ],
        "report_sections": [
            {
                "heading": "Delivered scope",
                "body_lines": [
                    "Candidate scope is bounded by the declared tracked inputs.",
                    "Candidate validation compares exact committed bytes.",
                ],
            },
            {
                "heading": "Validation posture",
                "body_lines": ["The report and manifest are accepted only as one committed pair."],
            },
        ],
        "key_outputs": {
            "close_report": REPORT_REL,
            "close_manifest": MANIFEST_REL,
        },
        "nonclaims": [
            "no_epic_closeout_or_pf09_movement",
            "no_hosted_feedback_or_external_attestation",
            "no_ops_live_qa_deployment_or_release",
            "no_public_contract_runtime_or_data_change",
            "no_qa_acceptance_or_token_satisfaction",
        ],
    }


def _init_repo(
    tmp_path: Path,
    *,
    source: dict[str, object] | None = None,
    raw_source: bytes | None = None,
) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    (repo / "schemas").mkdir()
    shutil.copyfile(
        ROOT / close_pack.SCHEMA_REL,
        repo / close_pack.SCHEMA_REL,
    )
    (repo / "plans").mkdir()
    (repo / "plans/epic123.md").write_text("# Plan\n\nTracked plan.\n", encoding="utf-8")
    (repo / "evidence").mkdir()
    (repo / "evidence/determinism.txt").write_text(
        "two-run identity\n", encoding="utf-8"
    )
    _write_json(repo / "evidence/scope.json", {"scope": "bounded"})
    (repo / "audit").mkdir()
    (repo / "audit/README.md").write_text("candidate output home\n", encoding="utf-8")
    source_path = repo / SOURCE_REL
    source_path.parent.mkdir()
    if raw_source is not None:
        source_path.write_bytes(raw_source)
    else:
        _write_json(source_path, source or _valid_source())

    _git(repo, "init")
    _git(repo, "config", "maintenance.auto", "false")
    _git(repo, "config", "gc.auto", "0")
    _git(repo, "config", "user.email", "close-pack@example.invalid")
    _git(repo, "config", "user.name", "Close Pack Test")
    _git(repo, "add", "audit/README.md", SOURCE_REL, "evidence", "plans", "schemas")
    _git(repo, "commit", "-m", "tracked candidate inputs")
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""
    return repo


def _run(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    *args: str,
) -> int:
    monkeypatch.chdir(repo)
    return close_pack.main(list(args))


def _generate_and_commit(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[bytes, bytes]:
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    report = (repo / REPORT_REL).read_bytes()
    manifest = (repo / MANIFEST_REL).read_bytes()
    _git(repo, "add", REPORT_REL, MANIFEST_REL)
    _git(repo, "commit", "-m", "commit complete candidate")
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""
    return report, manifest


def _render_expected_outputs(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, bytes]:
    monkeypatch.chdir(repo)
    root = close_pack._repository_root()
    context = close_pack._establish_git_context(root)
    head = close_pack._head(context)
    model, _ = close_pack._load_model(root, context, head, SOURCE_REL)
    return close_pack._render_twice(model)


def _kill_writer_at_boundary(repo: Path, boundary: str) -> None:
    read_fd, write_fd = os.pipe()
    pid = os.fork()
    if pid == 0:  # pragma: no cover - assertions run in the parent
        try:
            os.close(read_fd)

            def stop_at_boundary(name: str) -> None:
                if name == boundary:
                    os.write(write_fd, b"1")
                    os.close(write_fd)
                    signal.pause()

            close_pack._publication_boundary = stop_at_boundary
            os.chdir(repo)
            result = close_pack.main(["--source", SOURCE_REL, "--write"])
            os._exit(10 + result)
        except BaseException:
            os._exit(99)
    os.close(write_fd)
    observed = os.read(read_fd, 1)
    os.close(read_fd)
    if observed != b"1":
        _, status = os.waitpid(pid, 0)
        raise AssertionError(
            f"writer exited before boundary {boundary}: status={status}"
        )
    os.kill(pid, signal.SIGKILL)
    _, status = os.waitpid(pid, 0)
    assert os.WIFSIGNALED(status)
    assert os.WTERMSIG(status) == signal.SIGKILL


def _metadata(path: Path) -> tuple[int, int, int, int, int, int]:
    value = path.stat()
    return (
        stat.S_IMODE(value.st_mode),
        value.st_size,
        value.st_mtime_ns,
        value.st_ctime_ns,
        value.st_ino,
        value.st_atime_ns,
    )


def _read_noatime(path: Path) -> bytes:
    descriptor = os.open(
        path,
        os.O_RDONLY | os.O_NOFOLLOW | os.O_NOATIME,
    )
    try:
        chunks: list[bytes] = []
        while True:
            chunk = os.read(descriptor, 1024 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(descriptor)


def _replace_index_stat_cache_with_worktree_metadata(repo: Path, rel: str) -> bytes:
    """Make one checksum-valid index stat cache match the current worktree inode."""
    algorithm = _git(repo, "rev-parse", "--show-object-format")
    digest_size = hashlib.new(algorithm).digest_size
    index_path = repo / ".git/index"
    payload = bytearray(_read_noatime(index_path))
    assert payload[:4] == b"DIRC"
    assert len(payload) >= 12 + digest_size
    content_end = len(payload) - digest_size
    version, count = struct.unpack(">II", payload[4:12])
    assert version in {2, 3}

    metadata = (repo / rel).lstat()
    offset = 12
    found = False
    for _ in range(count):
        start = offset
        cached = list(struct.unpack(">10I", payload[offset : offset + 40]))
        offset += 40 + digest_size
        flags = struct.unpack(">H", payload[offset : offset + 2])[0]
        offset += 2
        if flags & 0x4000:
            assert version == 3
            offset += 2
        terminator = payload.find(b"\0", offset, content_end)
        assert terminator >= 0
        path = bytes(payload[offset:terminator]).decode("utf-8")
        offset = terminator + 1
        offset += (8 - ((offset - start) % 8)) % 8
        if path != rel:
            continue

        ctime_seconds, ctime_nanoseconds = divmod(
            metadata.st_ctime_ns, 1_000_000_000
        )
        mtime_seconds, mtime_nanoseconds = divmod(
            metadata.st_mtime_ns, 1_000_000_000
        )
        cached[0:6] = [
            ctime_seconds,
            ctime_nanoseconds,
            mtime_seconds,
            mtime_nanoseconds,
            metadata.st_dev & 0xFFFFFFFF,
            metadata.st_ino & 0xFFFFFFFF,
        ]
        cached[7:10] = [
            metadata.st_uid & 0xFFFFFFFF,
            metadata.st_gid & 0xFFFFFFFF,
            metadata.st_size & 0xFFFFFFFF,
        ]
        payload[start : start + 40] = struct.pack(">10I", *cached)
        found = True

    assert found
    content = bytes(payload[:content_end])
    payload[content_end:] = hashlib.new(algorithm, content).digest()
    index_path.write_bytes(payload)
    poisoned = _read_noatime(index_path)
    assert (
        hashlib.new(algorithm, poisoned[:content_end]).digest()
        == poisoned[content_end:]
    )
    return poisoned


def _append_checksum_valid_index_extension(
    repo: Path, signature: bytes, extension: bytes = b""
) -> bytes:
    assert len(signature) == 4
    algorithm = _git(repo, "rev-parse", "--show-object-format")
    digest_size = hashlib.new(algorithm).digest_size
    index_path = repo / ".git/index"
    original = _read_noatime(index_path)
    content = (
        original[:-digest_size]
        + signature
        + len(extension).to_bytes(4, "big")
        + extension
    )
    updated = content + hashlib.new(algorithm, content).digest()
    index_path.write_bytes(updated)
    assert _read_noatime(index_path) == updated
    return updated


def _assert_only_symlink_atime_may_differ(
    before: dict[str, tuple[int, int, int, int, int, int, int]],
    after: dict[str, tuple[int, int, int, int, int, int, int]],
    rel: str | set[str],
    *,
    require_change: bool,
) -> None:
    allowed = {rel} if isinstance(rel, str) else rel
    assert before.keys() == after.keys()
    for path, prior in before.items():
        current = after[path]
        if path not in allowed:
            assert current == prior, path
            continue
        assert current[:2] == prior[:2]
        assert current[3:] == prior[3:]
        assert current[2] >= prior[2]
        if require_change:
            assert current[2] != prior[2]


def test_schema_is_closed_and_admits_truthful_dependency_nonclaims() -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    valid = _valid_source()
    assert validator.is_valid(valid)

    for field in (
        "run_id",
        "receipt",
        "hosted_result",
        "release_id",
        "current_attestation",
        "later_commit_result",
        "output_root",
    ):
        invalid = copy.deepcopy(valid)
        invalid[field] = "prohibited dependency"
        assert not validator.is_valid(invalid), field

    for container, field in (
        ("evidence_inputs", "unexpected_evidence_key"),
        ("report_sections", "unexpected_section_key"),
    ):
        invalid = copy.deepcopy(valid)
        invalid[container][0][field] = "prohibited"
        assert not validator.is_valid(invalid), f"{container}.{field}"
    invalid = copy.deepcopy(valid)
    invalid["key_outputs"]["unexpected_output"] = "audit/EPIC-123_OTHER.json"
    assert not validator.is_valid(invalid)

    assert validator.is_valid(valid)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"] == close_pack.SCHEMA_REL
    assert schema["additionalProperties"] is False


@pytest.mark.parametrize(
    ("location", "value"),
    (
        ("binding", "run_id"),
        ("binding", "hosted-result"),
        ("binding", "workflow_results"),
        ("evidence_path", "audit/hosted_receipt.json"),
        ("evidence_path", "audit/hosted/result.json"),
        ("evidence_path", "evidence/workflow-results.json"),
        ("evidence_path", "audit/current_attestation.json"),
        ("plan_path", "catalog/manifest.json"),
        ("plan_path", "catalog/manifest.json.path_proof.txt"),
        ("plan_path", "plans/later-commit.md"),
        ("heading", "Run:id result"),
        ("heading", "Later\tcommit outcome"),
        ("heading", "Release ID result"),
        ("heading", "Release/id result"),
        ("body", "Hosted result is current."),
        ("body", "Source commit " + "a" * 40),
        ("body", "Source:commit is not a causal field."),
    ),
)
def test_schema_rejects_feedback_dependencies_in_every_causal_role(
    location: str,
    value: str,
) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    if location == "binding":
        source["evidence_inputs"][0]["binding"] = value
    elif location == "evidence_path":
        source["evidence_inputs"][0]["path"] = value
    elif location == "plan_path":
        source["plan_path"] = value
    elif location == "heading":
        source["report_sections"][0]["heading"] = value
    else:
        source["report_sections"][0]["body_lines"][0] = value
    assert not Draft202012Validator(schema).is_valid(source)


def test_semantic_guard_contract_is_schema_runtime_identical() -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    assert (
        schema["$defs"]["feedback_dependency"]["pattern"]
        == close_pack.FEEDBACK_DEPENDENCY_PATTERN
    )
    assert (
        schema["$defs"]["causal_report_heading"]["allOf"][1]["enum"]
        == list(close_pack.REPORT_SECTION_HEADINGS)
    )
    assert (
        schema["$defs"]["causal_report_body_line"]["allOf"][1]["enum"]
        == list(close_pack.REPORT_BODY_LINES)
    )


@pytest.mark.parametrize(
    "value",
    (
        "Workflow run identifier: 12345",
        "Release identity: abc",
        "Hosted outcome: pass",
        "Workflow run number 42",
        "CI/outcome: green",
        "Workflow run identity value",
        "Workflow run result: green.",
        "CI job outcome: green.",
        "Hosted status: green.",
        "Release number: 12.",
        "Workflow execution identifier: 12.",
        "Hosted check result: pass.",
        "Hosted check status: green.",
        "Workflow attempt number: 2.",
        "Hosted validation result: pass.",
        "Workflow conclusion: success.",
        "CI check conclusion: green.",
        "Build result: pass.",
        "Workflow results: green.",
        "Build conclusions: success.",
        "Continuous integration result: success.",
        "Job identifier: 12345.",
    ),
)
def test_full_form_feedback_identifiers_fail_schema_and_runtime(value: str) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["body_lines"][0] = value
    assert not Draft202012Validator(schema).is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="FEEDBACK_DEPENDENCY_PROHIBITED"):
        close_pack._require_feedback_free_source(source, SOURCE_REL, "a" * 40)


@pytest.mark.parametrize(
    ("location", "value"),
    (
        ("binding", "run_url"),
        ("binding", "run_identity"),
        ("binding", "workflow_run_url"),
        ("binding", "check_run_url"),
        ("binding", "hosted_check_url"),
        ("binding", "job_url"),
        ("binding", "run_attempt"),
        ("binding", "github_run_attempt"),
        ("binding", "run_conclusion"),
        ("binding", "check_run_conclusion"),
        ("binding", "github_sha"),
        ("binding", "head_sha"),
        ("binding", "commit_identifier"),
        ("binding", "commit_sha"),
        ("evidence_path", "evidence/workflow_run_url.json"),
        ("evidence_path", "evidence/run_identity.json"),
        ("evidence_path", "evidence/github_run_attempt.json"),
        ("evidence_path", "evidence/github_run_conclusion.json"),
        ("evidence_path", "evidence/head_sha.txt"),
        ("plan_path", "plans/commit_identifier.md"),
    ),
)
def test_hosted_and_source_identity_aliases_fail_every_filter_layer(
    location: str,
    value: str,
) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    if location == "binding":
        source["evidence_inputs"][0]["binding"] = value
    elif location == "evidence_path":
        source["evidence_inputs"][0]["path"] = value
    else:
        source["plan_path"] = value
    assert not Draft202012Validator(schema).is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="FEEDBACK_DEPENDENCY_PROHIBITED"):
        close_pack._require_feedback_free_source(source, SOURCE_REL, "a" * 40)


@pytest.mark.parametrize(
    "value",
    (
        "artifacts/ops/internal_version/two_run_identity.log",
        "artifacts/parity/two_run_identity.log",
        "artifacts/core/two_run/identity.json",
        "proofs/TWO_RUN_IDENTITY.txt",
    ),
)
def test_tracked_two_run_identity_evidence_is_not_feedback_metadata(
    value: str,
) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["evidence_inputs"][0]["path"] = value
    assert Draft202012Validator(schema).is_valid(source)
    close_pack._require_feedback_free_source(source, SOURCE_REL, "a" * 40)


@pytest.mark.parametrize(
    "value",
    (
        "QA PASS and acceptance tokens are satisfied.",
        "Product Owner closeout is complete.",
        "Product-Owner closeout: completed.",
        "HDE-EPIC123 completion is achieved.",
        "Acceptance approval is granted.",
        "Deployment success is complete.",
        "Release completion succeeded.",
        "PF09/status movement is performed.",
        "Runtime behavior changed.",
        "QA passed.",
        "QA has passed.",
        "QA is complete.",
        "We completed Product Owner closeout.",
        "Product Owner has completed closeout.",
        "Deployment occurred.",
        "OPS ran.",
        "Live QA ran.",
        "Migration applied.",
        "QA was reviewed and passed.",
        "Acceptance was reviewed and granted.",
        "OPS was prepared and performed.",
        "Deployment was prepared and executed.",
        "Product Owner considered and approved closeout.",
        "QA " + "x" * 64 + " passed.",
        "Closeout is complete.",
        "Epic is complete.",
        "QA green.",
        "Acceptance confirmed.",
        "Tokens fulfilled.",
        "Deployed to production.",
        "PF09 moved.",
        "Release shipped.",
        "Acceptance signed off.",
        "Product Owner signed off closeout.",
        "OPS happened.",
        "Production deployment happened.",
        "Deployment took place.",
        "PF09 status progressed.",
        "Release issued.",
        "The public contract was altered.",
        "Runtime behavior differs.",
        "Persistent data was altered.",
        "No deployment was completed.",
        "Deployment is incomplete.",
        "Acceptance was not granted.",
        "QA wasn't passed.",
        "QA hasn't passed.",
        "QA cannot pass.",
        "Acceptance was neither requested nor granted.",
        "QA wasn't reviewed and passed.",
        "Quality assurance passed.",
        "Releases shipped.",
        "Migrations applied.",
        "Public contracts changed.",
        "The Product Owners approved closure.",
        "PF-09 moved.",
        "Operations ran.",
        "Go-live completed.",
        "Q**A** passed.",
        "Q&#65; passed.",
    ),
)
def test_protected_nonclaim_subjects_fail_schema_and_runtime(value: str) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["body_lines"][0] = value
    assert not Draft202012Validator(schema).is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="REPORT_NONCLAIM_CONTRADICTION"):
        close_pack._require_report_nonclaim_posture(source)


@pytest.mark.parametrize("value", close_pack.REPORT_BODY_LINES)
def test_semantic_guards_admit_registered_neutral_report_text(value: str) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["body_lines"][0] = value
    assert Draft202012Validator(schema).is_valid(source)
    close_pack._require_feedback_free_source(source, SOURCE_REL, "a" * 40)
    close_pack._require_report_nonclaim_posture(source)


@pytest.mark.parametrize(
    "lines",
    (
        ["Public", "contract changed."],
        ["Runtime", "behavior changed."],
        ["Persistent", "data changed."],
        ["PF", "09 moved."],
        ["Product", "Owner approved closure."],
        ["Workflow run", "result: green."],
        ["Hosted", "result: success."],
        ["Later", "commit outcome: green."],
    ),
)
def test_closed_report_contract_rejects_split_unregistered_prose(
    lines: list[str],
) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["body_lines"] = lines
    assert not Draft202012Validator(schema).is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="REPORT_NONCLAIM_CONTRADICTION"):
        close_pack._require_report_nonclaim_posture(source)


@pytest.mark.parametrize(
    "value",
    (
        "QA passed; acceptance was not granted.",
        "No deployment was completed, but OPS ran.",
        "Acceptance was not granted; Product Owner closeout is complete.",
        "Deployment is incomplete; Live QA ran.",
        "QA wasn't reviewed but passed.",
        "Acceptance wasn't requested but granted.",
        "Deployment wasn't planned but executed.",
        "OPS wasn't prepared but performed.",
        "QA did not run but passed.",
        "Product Owner didn't deliberate but approved closeout.",
        "Candidate remains pending;QA passed.",
        "Candidate remains pending:Acceptance confirmed.",
    ),
)
def test_nonclaim_guard_rejects_affirmative_claim_in_mixed_clause(
    value: str,
) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["body_lines"][0] = value
    assert not Draft202012Validator(schema).is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="REPORT_NONCLAIM_CONTRADICTION"):
        close_pack._require_report_nonclaim_posture(source)


@pytest.mark.parametrize(
    ("value", "expected"),
    (
        ("Workflow run identifier: 12345", "FEEDBACK_DEPENDENCY_PROHIBITED"),
        ("Product Owner closeout is complete.", "REPORT_NONCLAIM_CONTRADICTION"),
        ("Quality assurance passed.", "REPORT_NONCLAIM_CONTRADICTION"),
    ),
)
def test_runtime_semantic_defenses_fail_before_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    value: str,
    expected: str,
) -> None:
    source = _valid_source()
    source["report_sections"][0]["body_lines"][0] = value
    repo = _init_repo(tmp_path, source=source)
    monkeypatch.setattr(close_pack, "_validate_source", lambda payload, schema: payload)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert f"EPIC_CLOSE_PACK_ERROR:{expected}" in capsys.readouterr().err
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


@pytest.mark.parametrize(
    "lines",
    (
        ["# HDE-EPIC123 Close Candidate"],
        ["## Source bindings"],
        ["## **Source bindings**"],
        ["    ## Output bindings"],
        ["Source bindings", "---"],
        ["Source bindings", "    ---"],
        ["```markdown", "## Source bindings", "```"],
        ["- Source bindings", "    ---"],
        ["1. Scope", "    ## Output bindings"],
        ["> " * 17 + "## Explicit nonclaims"],
        ["[source]: docs/source.md"],
        ["<h2>Source bindings</h2>"],
        ["prefix <h2", "class=canonical>Source bindings"],
        ["See <https://example.invalid/path>."],
    ),
)
def test_schema_and_runtime_reject_structural_report_body_lines(
    lines: list[str],
) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["body_lines"] = lines
    assert not Draft202012Validator(schema).is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="REPORT_SECTION_AMBIGUOUS"):
        close_pack._require_report_structure(source)


@pytest.mark.parametrize(
    "heading",
    (
        "**Source bindings**",
        "[Output bindings](#output-bindings)",
        "[Source bindings]",
        "<em>Explicit nonclaims</em>",
    ),
)
def test_schema_and_runtime_reject_markup_in_dedicated_report_headings(
    heading: str,
) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["heading"] = heading
    assert not Draft202012Validator(schema).is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="REPORT_SECTION_AMBIGUOUS"):
        close_pack._require_report_structure(source)


@pytest.mark.parametrize(
    "heading",
    (
        "API_v2 posture",
        "PR-05 scope",
        "Validation posture (bounded)",
        "Plan/path alignment",
    ),
)
def test_closed_report_heading_contract_rejects_unregistered_values(
    heading: str,
) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["heading"] = heading
    assert not Draft202012Validator(schema).is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="REPORT_SECTION_AMBIGUOUS"):
        close_pack._require_report_structure(source)


@pytest.mark.parametrize("heading", close_pack.REPORT_SECTION_HEADINGS)
def test_closed_report_heading_contract_admits_registered_values(
    heading: str,
) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["heading"] = heading
    source["report_sections"] = [source["report_sections"][0]]
    assert Draft202012Validator(schema).is_valid(source)
    close_pack._require_report_nonclaim_posture(source)
    close_pack._require_report_structure(source)


@pytest.mark.parametrize(
    "line",
    (
        "Source bindings remain deterministic prose.",
        "**Source bindings** remain deterministic prose.",
        "### Source bindings",
        "### **Source bindings**",
        "Use `tracked bytes` deterministically.",
        "A [local plan](docs/plans/candidate.md) remains tracked prose.",
        "    Indented plain text remains nonstructural.",
    ),
)
def test_closed_report_body_contract_rejects_unregistered_lines(line: str) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["body_lines"][0] = line
    assert not Draft202012Validator(schema).is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="REPORT_NONCLAIM_CONTRADICTION"):
        close_pack._require_report_nonclaim_posture(source)


@pytest.mark.parametrize("line", close_pack.REPORT_BODY_LINES)
def test_closed_report_body_contract_admits_registered_lines(line: str) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["body_lines"] = [line]
    assert Draft202012Validator(schema).is_valid(source)
    close_pack._require_report_nonclaim_posture(source)
    close_pack._require_report_structure(source)


@pytest.mark.parametrize(
    "control",
    (
        "\x00",
        "\t",
        "\x1b",
        "\x7f",
        "\x85",
        "\u061c",
        "\u200e",
        "\u2028",
        "\u2029",
        "\u202e",
        "\u2066",
        "\u206f",
        "\ud800",
    ),
)
def test_schema_and_runtime_reject_report_text_controls(control: str) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["body_lines"][0] = f"tracked{control}text"
    assert not Draft202012Validator(schema).is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="REPORT_SECTION_AMBIGUOUS"):
        close_pack._require_report_structure(source)


@pytest.mark.parametrize("field", ("heading", "body"))
def test_schema_and_runtime_reject_final_lf_in_report_text(field: str) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    if field == "heading":
        source["report_sections"][0]["heading"] += "\n"
    else:
        source["report_sections"][0]["body_lines"][0] += "\n"
    assert not Draft202012Validator(schema).is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="REPORT_SECTION_AMBIGUOUS"):
        close_pack._require_report_structure(source)


def test_report_body_remains_unicode_capable() -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["report_sections"][0]["body_lines"][0] = (
        "Tracked résumé evidence remains deterministic."
    )
    assert Draft202012Validator(schema).is_valid(source)
    close_pack._require_report_structure(source)


@pytest.mark.parametrize("control", ("\x00", "\n", "\ud800", "\u202e"))
def test_writer_rejects_report_control_without_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    control: str,
) -> None:
    source = _valid_source()
    source["report_sections"][0]["body_lines"][0] = f"tracked text{control}"
    repo = _init_repo(tmp_path, source=source)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert "EPIC_CLOSE_PACK_ERROR:SOURCE_SCHEMA_INVALID" in capsys.readouterr().err
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


def test_writer_runtime_defense_rejects_reserved_body_heading_without_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = _valid_source()
    source["report_sections"][0]["body_lines"][0] = "## Explicit nonclaims"
    repo = _init_repo(tmp_path, source=source)
    monkeypatch.setattr(close_pack, "_validate_source", lambda payload, schema: payload)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert "EPIC_CLOSE_PACK_ERROR:REPORT_SECTION_AMBIGUOUS" in capsys.readouterr().err
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


def test_writer_schema_rejects_structural_body_before_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = _valid_source()
    source["report_sections"][0]["body_lines"] = [
        "```markdown",
        "## Source bindings",
        "```",
    ]
    repo = _init_repo(tmp_path, source=source)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert "EPIC_CLOSE_PACK_ERROR:SOURCE_SCHEMA_INVALID" in capsys.readouterr().err
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


@pytest.mark.parametrize(
    "mutation",
    ("reserved-heading-closing-hashes", "duplicate-heading-closing-hashes"),
)
def test_report_heading_aliases_fail_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mutation: str,
) -> None:
    source = _valid_source()
    if mutation == "reserved-heading-closing-hashes":
        source["report_sections"][0]["heading"] = "Source bindings ##"
    else:
        source["report_sections"][1]["heading"] = "Delivered scope ##"
    repo = _init_repo(tmp_path, source=source)
    monkeypatch.setattr(close_pack, "_validate_source", lambda payload, schema: payload)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert "EPIC_CLOSE_PACK_ERROR:REPORT_SECTION_AMBIGUOUS" in capsys.readouterr().err
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


def test_shortcut_reference_reserved_heading_fails_runtime_defense(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = _valid_source()
    source["report_sections"][0]["heading"] = "[Source bindings]"
    source["report_sections"][0]["body_lines"] = ["[Source bindings]: /local"]
    repo = _init_repo(tmp_path, source=source)
    monkeypatch.setattr(close_pack, "_validate_source", lambda payload, schema: payload)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert "EPIC_CLOSE_PACK_ERROR:REPORT_SECTION_AMBIGUOUS" in capsys.readouterr().err
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


@pytest.mark.parametrize(
    "path",
    (
        "",
        ".",
        "..",
        "/absolute/path",
        "plans//epic123.md",
        "plans/./epic123.md",
        "plans/../epic123.md",
        "plans\\epic123.md",
    ),
)
def test_schema_rejects_noncanonical_repository_paths(path: str) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_REL).read_text(encoding="utf-8"))
    source = _valid_source()
    source["plan_path"] = path
    assert not Draft202012Validator(schema).is_valid(source)


@pytest.mark.parametrize(
    ("location", "value"),
    (
        ("binding", "receipt"),
        ("binding", "workflow_results"),
        ("evidence_path", "audit/hosted-result.json"),
        ("evidence_path", "evidence/workflow-results.json"),
        ("plan_path", "catalog/manifest.json"),
        ("heading", "Mutable attestation"),
        ("body", "Later commit " + "b" * 40),
    ),
)
def test_writer_rejects_feedback_dependencies_without_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    location: str,
    value: str,
) -> None:
    source = _valid_source()
    if location == "binding":
        source["evidence_inputs"][0]["binding"] = value
    elif location == "evidence_path":
        source["evidence_inputs"][0]["path"] = value
    elif location == "plan_path":
        source["plan_path"] = value
    elif location == "heading":
        source["report_sections"][0]["heading"] = value
    else:
        source["report_sections"][0]["body_lines"][0] = value
    repo = _init_repo(tmp_path, source=source)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


def test_canonical_nonclaims_render_fixed_explicit_statements(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _valid_source()
    repo = _init_repo(tmp_path, source=source)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    report = (repo / REPORT_REL).read_text(encoding="utf-8")
    manifest = json.loads((repo / MANIFEST_REL).read_text(encoding="utf-8"))
    for code, statement in close_pack.NONCLAIM_TEXT.items():
        assert f"- {statement}" in report
        assert {"code": code, "statement": statement} in manifest["nonclaims"]


def test_actual_head_cannot_enter_through_nonclaims(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    source = _valid_source()
    source["nonclaims"][0] = _git(repo, "rev-parse", "HEAD")
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "inject prohibited nonclaim identifier")
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


@pytest.mark.parametrize(
    ("keyword", "reference"),
    (
        ("$ref", "https://example.invalid/schema.json"),
        ("$dynamicRef", "https://example.invalid/dynamic.json"),
        ("$ref", "#/$defs/missing"),
    ),
)
def test_unsafe_schema_reference_is_rejected_without_network_or_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    keyword: str,
    reference: str,
) -> None:
    repo = _init_repo(tmp_path)
    schema_path = repo / close_pack.SCHEMA_REL
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    schema["properties"]["plan_path"][keyword] = reference
    _write_json(schema_path, schema)
    _git(repo, "add", close_pack.SCHEMA_REL)
    _git(repo, "commit", "-m", "add prohibited external schema reference")

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


@pytest.mark.parametrize(
    ("rel", "payload"),
    (
        (
            "plans/epic123.md",
            b"No hosted receipt, run ID, or current attestation is used.\n"
            + b"a" * 64
            + b"\n",
        ),
        (
            "evidence/determinism.txt",
            b"No later commit or hosted result is a candidate input.\n",
        ),
        (
            "evidence/scope.json",
            b'{"nonclaim":"Source commit identity is not embedded."}\n',
        ),
        ("evidence/scope.json", b"\xff\xfe\x00\x01"),
    ),
)
def test_tracked_causal_payloads_are_opaque_byte_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    rel: str,
    payload: bytes,
) -> None:
    repo = _init_repo(tmp_path)
    (repo / rel).write_bytes(payload)
    _git(repo, "add", rel)
    _git(repo, "commit", "-m", "change tracked causal payload")

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    manifest = json.loads((repo / MANIFEST_REL).read_text(encoding="utf-8"))
    bindings = [manifest["inputs"]["plan"], *manifest["inputs"]["evidence"]]
    binding = next(item for item in bindings if item["path"] == rel)
    assert binding["sha256"] == hashlib.sha256(payload).hexdigest()


def test_mismatched_derived_output_binding_fails_without_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _valid_source()
    source["key_outputs"]["close_report"] = "audit/EPIC-999_close_report.md"
    repo = _init_repo(tmp_path, source=source)

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


def test_complete_candidate_lifecycle_is_committable_exact_and_idempotent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert {path.as_posix() for path in (repo / "audit").glob("EPIC-123*")} == {
        (repo / REPORT_REL).as_posix(),
        (repo / MANIFEST_REL).as_posix(),
    }
    first_report = (repo / REPORT_REL).read_bytes()
    first_manifest = (repo / MANIFEST_REL).read_bytes()
    assert first_report.endswith(b"\n") and b"\r" not in first_report
    assert first_manifest.endswith(b"\n") and not first_manifest.startswith(b"\xef\xbb\xbf")
    parsed = json.loads(first_manifest)
    assert first_manifest == (
        json.dumps(parsed, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
        + "\n"
    ).encode("utf-8")
    assert parsed["outputs"]["close_report"]["path"] == REPORT_REL
    assert parsed["outputs"]["close_manifest"]["path"] == MANIFEST_REL
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all").splitlines() == [
        f"?? {MANIFEST_REL}",
        f"?? {REPORT_REL}",
    ]

    _git(repo, "add", REPORT_REL, MANIFEST_REL)
    _git(repo, "commit", "-m", "commit complete candidate")
    exact_head = _git(repo, "rev-parse", "HEAD")
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 0
    assert _git(repo, "rev-parse", "HEAD") == exact_head

    before = {
        REPORT_REL: _metadata(repo / REPORT_REL),
        MANIFEST_REL: _metadata(repo / MANIFEST_REL),
    }
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert before == {
        REPORT_REL: _metadata(repo / REPORT_REL),
        MANIFEST_REL: _metadata(repo / MANIFEST_REL),
    }
    assert (repo / REPORT_REL).read_bytes() == first_report
    assert (repo / MANIFEST_REL).read_bytes() == first_manifest
    assert _git(repo, "diff", "--exit-code") == ""
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_check_mode_is_nonwriting_for_bytes_mode_and_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    paths = [
        repo / SOURCE_REL,
        repo / close_pack.SCHEMA_REL,
        repo / "plans/epic123.md",
        repo / "evidence/determinism.txt",
        repo / "evidence/scope.json",
        repo / REPORT_REL,
        repo / MANIFEST_REL,
    ]
    before = {path: (_read_noatime(path), _metadata(path)) for path in paths}
    repository_before = close_pack._repository_metadata(repo)
    git_control_paths = close_pack._git_control_paths(
        close_pack._establish_git_context(repo)
    )
    git_control_before = close_pack._git_control_state(git_control_paths)

    def forbidden_publish(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("check mode attempted publication")

    monkeypatch.setattr(close_pack, "_publish_pair", forbidden_publish)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 0
    assert repository_before == close_pack._repository_metadata(repo)
    assert git_control_before == close_pack._git_control_state(git_control_paths)
    assert before == {path: (_read_noatime(path), _metadata(path)) for path in paths}
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_check_mode_preserves_stale_atimes_on_all_candidate_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    paths = [
        repo / SOURCE_REL,
        repo / close_pack.SCHEMA_REL,
        repo / "plans/epic123.md",
        repo / "evidence/determinism.txt",
        repo / "evidence/scope.json",
        repo / REPORT_REL,
        repo / MANIFEST_REL,
    ]
    stale_atime_ns = 946_684_800_000_000_000
    for path in paths:
        metadata = path.stat()
        os.utime(
            path,
            ns=(stale_atime_ns, metadata.st_mtime_ns),
            follow_symlinks=False,
        )
    before = {path: path.stat().st_atime_ns for path in paths}

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 0
    assert before == {path: path.stat().st_atime_ns for path in paths}
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


@pytest.mark.parametrize("mode", ("check", "write"))
def test_modes_preserve_stale_git_control_atime_without_mutating_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    head_path = repo / ".git/HEAD"
    metadata = head_path.stat()
    stale_atime_ns = 946_684_800_000_000_000
    os.utime(
        head_path,
        ns=(stale_atime_ns, metadata.st_mtime_ns),
        follow_symlinks=False,
    )

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, f"--{mode}") == 0
    assert head_path.stat().st_atime_ns == stale_atime_ns


@pytest.mark.parametrize("mode", ("check", "write"))
def test_modes_preserve_stale_loose_object_atime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    source_object = _git(repo, "rev-parse", f"HEAD:{SOURCE_REL}")
    object_path = repo / ".git/objects" / source_object[:2] / source_object[2:]
    metadata = object_path.stat()
    stale_atime_ns = 946_684_800_000_000_000
    os.utime(
        object_path,
        ns=(stale_atime_ns, metadata.st_mtime_ns),
        follow_symlinks=False,
    )

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, f"--{mode}") == 0
    assert object_path.stat().st_atime_ns == stale_atime_ns
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


@pytest.mark.parametrize("mode", ("check", "write"))
@pytest.mark.parametrize("control", ("config", "head_ref"))
def test_modes_preserve_stale_config_and_ref_atime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    control: str,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    if control == "config":
        path = repo / ".git/config"
    else:
        head = _read_noatime(repo / ".git/HEAD").decode("ascii").strip()
        assert head.startswith("ref: ")
        path = repo / ".git" / head.removeprefix("ref: ")
    metadata = path.stat()
    stale_atime_ns = 946_684_800_000_000_000
    os.utime(
        path,
        ns=(stale_atime_ns, metadata.st_mtime_ns),
        follow_symlinks=False,
    )
    before = (_read_noatime(path), _metadata(path))

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, f"--{mode}") == 0
    assert before == (_read_noatime(path), _metadata(path))


def test_noncanonical_loose_object_header_at_canonical_path_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    evidence_path = repo / "evidence/determinism.txt"
    evidence_path.write_bytes(b"x")
    _git(repo, "add", "evidence/determinism.txt")
    _git(repo, "commit", "-m", "use one-byte evidence blob")
    _generate_and_commit(repo, monkeypatch)

    algorithm = _git(repo, "rev-parse", "--show-object-format")
    object_id = _git(repo, "rev-parse", "HEAD:evidence/determinism.txt")
    assert object_id == close_pack._git_blob_id(b"x", algorithm)
    object_path = repo / ".git/objects" / object_id[:2] / object_id[2:]
    assert object_path.is_file()
    original_mode = stat.S_IMODE(object_path.stat().st_mode)
    object_path.chmod(original_mode | stat.S_IWUSR)
    try:
        object_path.write_bytes(zlib.compress(b"blob 01\0x"))
    finally:
        object_path.chmod(original_mode)
    index_path = repo / ".git/index"
    index_before = _read_noatime(index_path)

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    captured = capsys.readouterr()
    assert "EPIC_CLOSE_PACK_ERROR:GIT_OBJECT_INVALID" in captured.err
    assert _read_noatime(index_path) == index_before


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX byte-path semantics")
def test_unrelated_clean_non_utf8_tracked_path_keeps_lifecycle_reachable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    name = b"unrelated-\xff.txt"
    byte_path = os.path.join(os.fsencode(repo), name)
    descriptor = os.open(byte_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        os.write(descriptor, b"unrelated tracked bytes\n")
    finally:
        os.close(descriptor)
    _git(repo, "add", "--all")
    _git(repo, "commit", "-m", "add non-UTF8 tracked path")
    listed = subprocess.run(
        ("git", "ls-files", "-z"),
        cwd=repo,
        capture_output=True,
        check=True,
    ).stdout
    assert name + b"\0" in listed

    _generate_and_commit(repo, monkeypatch)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 0
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_packed_object_lifecycle_reaches_clean_exact_head(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    _git(repo, "gc", "--prune=now")
    assert not any((repo / ".git/objects").glob("[0-9a-f][0-9a-f]/*"))

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    _git(repo, "add", REPORT_REL, MANIFEST_REL)
    _git(repo, "commit", "-m", "commit packed candidate")
    _git(repo, "gc", "--prune=now")
    exact_head = _git(repo, "rev-parse", "HEAD")

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 0
    assert _git(repo, "rev-parse", "HEAD") == exact_head
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_delta_backed_causal_object_preserves_stale_pack_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    evidence_path = repo / "evidence/determinism.txt"
    evidence_path.write_bytes(b"A" * 60_000 + b"base\n")
    _git(repo, "add", "evidence/determinism.txt")
    _git(repo, "commit", "-m", "add delta base evidence")
    evidence_path.write_bytes(b"A" * 50_000 + b"candidate\n")
    _git(repo, "add", "evidence/determinism.txt")
    _git(repo, "commit", "-m", "select delta target evidence")
    _generate_and_commit(repo, monkeypatch)
    causal_oid = _git(repo, "rev-parse", "HEAD:evidence/determinism.txt")

    _git(repo, "repack", "-adf", "--depth=50", "--window=50")
    pack_directory = repo / ".git/objects/pack"
    pack_paths = sorted(pack_directory.glob("*.pack"))
    index_paths = sorted(pack_directory.glob("*.idx"))
    assert len(pack_paths) == len(index_paths) == 1
    assert not (repo / ".git/objects" / causal_oid[:2] / causal_oid[2:]).exists()
    verified = subprocess.run(
        ("git", "verify-pack", "-v", str(index_paths[0])),
        cwd=repo,
        capture_output=True,
        check=True,
        text=True,
    ).stdout.splitlines()
    causal_fields = next(line.split() for line in verified if line.startswith(causal_oid))
    assert causal_fields[1] == "blob"
    assert len(causal_fields) >= 7
    assert int(causal_fields[5]) >= 1

    stale_atime_ns = 946_684_800_000_000_000
    protected_paths = [*pack_paths, *index_paths]
    for path in protected_paths:
        metadata = path.stat()
        os.utime(
            path,
            ns=(stale_atime_ns, metadata.st_mtime_ns),
            follow_symlinks=False,
        )
    protected_before = {path: _metadata(path) for path in protected_paths}

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 0
    assert protected_before == {path: _metadata(path) for path in protected_paths}
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_unrelated_clean_tracked_symlink_preserves_terminal_reachability(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    link = repo / "tracked-link"
    link.symlink_to("target-one")
    _git(repo, "add", "tracked-link")
    _git(repo, "commit", "-m", "add unrelated tracked symlink")
    # Reading the link's target is the writer's one metadata exemption: `readlink` has no
    # no-atime flag, so the link's atime may advance (always under strictatime).
    link_before_write = {"tracked-link": close_pack._repository_metadata(repo)["tracked-link"]}

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    _assert_only_symlink_atime_may_differ(
        link_before_write,
        {"tracked-link": close_pack._repository_metadata(repo)["tracked-link"]},
        "tracked-link",
        require_change=False,
    )
    _git(repo, "add", REPORT_REL, MANIFEST_REL)
    _git(repo, "commit", "-m", "commit complete candidate")
    index_path = repo / ".git/index"
    index_before_check = _read_noatime(index_path)
    index_metadata_before_check = _metadata(index_path)
    repository_before_check = close_pack._repository_metadata(repo)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 0
    _assert_only_symlink_atime_may_differ(
        repository_before_check,
        close_pack._repository_metadata(repo),
        "tracked-link",
        require_change=False,
    )
    assert _read_noatime(index_path) == index_before_check
    assert _metadata(index_path) == index_metadata_before_check

    link.unlink()
    link.symlink_to("target-two")
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1


@pytest.mark.parametrize("mode", ("check", "write"))
def test_checksum_valid_poisoned_symlink_stat_cache_cannot_hide_target_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
) -> None:
    repo = _init_repo(tmp_path)
    rel = "tracked-link"
    link = repo / rel
    link.symlink_to("target-one")
    _git(repo, "add", rel)
    _git(repo, "commit", "-m", "add unrelated tracked symlink")
    _generate_and_commit(repo, monkeypatch)

    tree_mode, object_type, object_id, path = _git(
        repo, "ls-tree", "HEAD", "--", rel
    ).split()
    algorithm = _git(repo, "rev-parse", "--show-object-format")
    assert (tree_mode, object_type, path) == ("120000", "blob", rel)
    assert close_pack._git_blob_id(b"target-one", algorithm) == object_id
    assert close_pack._git_blob_id(b"target-two", algorithm) != object_id

    original_blob_id = close_pack._git_blob_id

    def poisoned_blob_id(payload: bytes, selected_algorithm: str) -> str:
        if payload == b"target-two":
            return object_id
        return original_blob_id(payload, selected_algorithm)

    monkeypatch.setattr(close_pack, "_git_blob_id", poisoned_blob_id)

    link.unlink()
    link.symlink_to("target-two")
    index_path = repo / ".git/index"
    poisoned_index = _replace_index_stat_cache_with_worktree_metadata(repo, rel)
    index_metadata_before = _metadata(index_path)
    repository_before = close_pack._repository_metadata(repo)
    outputs_before = {
        REPORT_REL: _read_noatime(repo / REPORT_REL),
        MANIFEST_REL: _read_noatime(repo / MANIFEST_REL),
    }

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, f"--{mode}") == 1
    captured = capsys.readouterr()
    assert "EPIC_CLOSE_PACK_ERROR:DIRTY_TREE" in captured.err
    _assert_only_symlink_atime_may_differ(
        repository_before,
        close_pack._repository_metadata(repo),
        rel,
        require_change=False,
    )
    assert _read_noatime(index_path) == poisoned_index
    assert _metadata(index_path) == index_metadata_before
    assert outputs_before == {
        REPORT_REL: _read_noatime(repo / REPORT_REL),
        MANIFEST_REL: _read_noatime(repo / MANIFEST_REL),
    }
    assert link.readlink() == Path("target-two")


def test_check_allows_only_relatime_symlink_atime_update(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mount_flags = os.statvfs(tmp_path).f_flag
    relatime = getattr(os, "ST_RELATIME", 0)
    noatime = getattr(os, "ST_NOATIME", 0)
    if not relatime or not mount_flags & relatime or mount_flags & noatime:
        pytest.skip("test requires a relatime mount without noatime")

    repo = _init_repo(tmp_path)
    rel = "tracked-link"
    link = repo / rel
    link.symlink_to("target-one")
    _git(repo, "add", rel)
    _git(repo, "commit", "-m", "add unrelated tracked symlink")
    _generate_and_commit(repo, monkeypatch)

    stale_atime_ns = 946_684_800_000_000_000
    metadata = link.lstat()
    os.utime(
        link,
        ns=(stale_atime_ns, metadata.st_mtime_ns),
        follow_symlinks=False,
    )
    index_path = repo / ".git/index"
    index_before = _replace_index_stat_cache_with_worktree_metadata(repo, rel)
    index_metadata_before = _metadata(index_path)
    repository_before = close_pack._repository_metadata(repo)
    assert repository_before[rel][2] == stale_atime_ns

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 0
    repository_after = close_pack._repository_metadata(repo)
    _assert_only_symlink_atime_may_differ(
        repository_before,
        repository_after,
        rel,
        require_change=True,
    )
    assert repository_after[rel][2] > repository_before[rel][2]
    assert _read_noatime(index_path) == index_before
    assert _metadata(index_path) == index_metadata_before
    assert link.readlink() == Path("target-one")


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX symlink atime semantics")
def test_write_allows_only_inspected_relatime_symlink_atime_updates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mount_flags = os.statvfs(tmp_path).f_flag
    relatime = getattr(os, "ST_RELATIME", 0)
    noatime = getattr(os, "ST_NOATIME", 0)
    if not relatime or not mount_flags & relatime or mount_flags & noatime:
        pytest.skip("test requires a relatime mount without noatime")

    repo = _init_repo(tmp_path)
    links = {
        "tracked-link-a": "target-one",
        "tracked-link-b": "target-two",
    }
    for rel, target in links.items():
        (repo / rel).symlink_to(target)
    _git(repo, "add", *links)
    _git(repo, "commit", "-m", "add unrelated tracked symlinks")
    _generate_and_commit(repo, monkeypatch)

    stale_atime_ns = 946_684_800_000_000_000
    for rel in links:
        link = repo / rel
        metadata = link.lstat()
        os.utime(
            link,
            ns=(stale_atime_ns, metadata.st_mtime_ns),
            follow_symlinks=False,
        )
    index_path = repo / ".git/index"
    index_before = (_read_noatime(index_path), _metadata(index_path))
    head_before = _git(repo, "rev-parse", "HEAD")
    outputs_before = {
        rel: (_read_noatime(repo / rel), _metadata(repo / rel))
        for rel in (REPORT_REL, MANIFEST_REL)
    }
    repository_before = close_pack._repository_metadata(repo)
    assert all(repository_before[rel][2] == stale_atime_ns for rel in links)

    timestamp_api_called = False

    def reject_timestamp_write(*_args: object, **_kwargs: object) -> None:
        nonlocal timestamp_api_called
        timestamp_api_called = True
        raise AssertionError("write mode attempted explicit timestamp mutation")

    monkeypatch.setattr(close_pack.os, "utime", reject_timestamp_write)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0

    repository_after = close_pack._repository_metadata(repo)
    _assert_only_symlink_atime_may_differ(
        repository_before,
        repository_after,
        set(links),
        require_change=True,
    )
    assert all(
        repository_after[rel][2] > repository_before[rel][2] for rel in links
    )
    assert not timestamp_api_called
    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert index_before == (_read_noatime(index_path), _metadata(index_path))
    assert outputs_before == {
        rel: (_read_noatime(repo / rel), _metadata(repo / rel))
        for rel in (REPORT_REL, MANIFEST_REL)
    }
    assert {
        rel: os.readlink(repo / rel).encode("utf-8") for rel in links
    } == {rel: target.encode("utf-8") for rel, target in links.items()}


@pytest.mark.skipif(os.name != "posix", reason="requires byte-preserving POSIX symlinks")
def test_write_compares_non_utf8_symlink_target_to_exact_head_blob(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    rel = "tracked-byte-link"
    target = b"target-\xff-byte"
    os.symlink(target, os.fsencode(repo / rel))
    _git(repo, "add", rel)
    _git(repo, "commit", "-m", "add byte-preserving tracked symlink")

    context = close_pack._establish_git_context(repo)
    store = close_pack._GitObjectStore(context)
    entry = close_pack._tree_entries(context, store)[rel]
    assert entry.mode == "120000"
    assert close_pack._git_blob_payload(context, entry.object_id, store) == target
    assert os.readlink(os.fsencode(repo / rel)) == target

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert os.readlink(os.fsencode(repo / rel)) == target
    assert close_pack._git_blob_payload(context, entry.object_id, store) == target


def test_all_candidate_bytes_are_rendered_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    original = close_pack._publish_pair
    observed: dict[str, bytes] = {}

    def inspect_pair(
        root: Path,
        outputs: dict[str, bytes],
        report_rel: str,
        manifest_rel: str,
        expected_preimages,
        verifier,
    ) -> None:
        observed.update(outputs)
        assert set(outputs) == {REPORT_REL, MANIFEST_REL}
        assert (report_rel, manifest_rel) == (REPORT_REL, MANIFEST_REL)
        assert all(payload.endswith(b"\n") for payload in outputs.values())
        original(
            root,
            outputs,
            report_rel,
            manifest_rel,
            expected_preimages,
            verifier,
        )

    monkeypatch.setattr(close_pack, "_publish_pair", inspect_pair)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert observed[REPORT_REL] == (repo / REPORT_REL).read_bytes()
    assert observed[MANIFEST_REL] == (repo / MANIFEST_REL).read_bytes()


def test_publication_uses_report_first_manifest_commit_point_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    boundaries: list[str] = []
    monkeypatch.setattr(close_pack, "_publication_boundary", boundaries.append)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert boundaries == [
        "report_staged",
        "manifest_staged",
        "staged_pair_verified",
        "report_installed",
        "report_directory_synced",
        "manifest_installed",
        "manifest_directory_synced",
        "pair_verified",
        "report_residue_removed",
        "manifest_residue_removed",
        "cleanup_directory_synced",
    ]


def test_both_staged_outputs_are_verified_before_any_canonical_install(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    # After the test's own git steps, which may re-read racy outputs and so move their atime.
    old_metadata = {
        REPORT_REL: _metadata(repo / REPORT_REL),
        MANIFEST_REL: _metadata(repo / MANIFEST_REL),
    }

    installed: list[str] = []
    original_install = close_pack._install_staged_output

    def observe_install(
        anchor: close_pack.OutputAnchor,
        staged_name: str,
        expected: bytes,
        installed_outputs: list[close_pack.InstalledOutput],
        install_attempts: set[str],
    ) -> None:
        installed.append(anchor.rel)
        original_install(
            anchor, staged_name, expected, installed_outputs, install_attempts
        )

    def corrupt_staged_manifest(boundary: str) -> None:
        if boundary != "manifest_staged":
            return
        matches = list(
            (repo / "audit").glob(
                f".{Path(MANIFEST_REL).name}.epic-close-pack.*"
            )
        )
        assert len(matches) == 1
        corrupted = bytearray(_read_noatime(matches[0]))
        corrupted[0] ^= 1
        matches[0].write_bytes(corrupted)

    monkeypatch.setattr(close_pack, "_install_staged_output", observe_install)
    monkeypatch.setattr(
        close_pack, "_publication_boundary", corrupt_staged_manifest
    )
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert installed == []
    assert _read_noatime(repo / REPORT_REL) == old_report
    assert _read_noatime(repo / MANIFEST_REL) == old_manifest
    assert old_metadata == {
        REPORT_REL: _metadata(repo / REPORT_REL),
        MANIFEST_REL: _metadata(repo / MANIFEST_REL),
    }
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_readers_at_every_publication_boundary_accept_only_complete_generations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
    old_outputs = {REPORT_REL: old_report, MANIFEST_REL: old_manifest}
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)
    observations: list[tuple[str, tuple[str, str], str]] = []

    def generation(rel: str) -> str:
        payload = _read_noatime(repo / rel)
        if payload == old_outputs[rel]:
            return "old"
        if payload == new_outputs[rel]:
            return "new"
        return "unknown"

    def reader_result(expected: dict[str, bytes]) -> bool:
        try:
            close_pack._read_manifest_committed_pair(
                repo, expected, REPORT_REL, MANIFEST_REL
            )
        except close_pack.ClosePackError:
            return False
        return True

    def inspect_boundary(boundary: str) -> None:
        pair_state = (generation(REPORT_REL), generation(MANIFEST_REL))
        accepts_old = reader_result(old_outputs)
        accepts_new = reader_result(new_outputs)
        assert not (accepts_old and accepts_new)
        accepted = "old" if accepts_old else "new" if accepts_new else "fail"
        observations.append((boundary, pair_state, accepted))

    monkeypatch.setattr(close_pack, "_publication_boundary", inspect_boundary)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert observations == [
        ("report_staged", ("old", "old"), "old"),
        ("manifest_staged", ("old", "old"), "old"),
        ("staged_pair_verified", ("old", "old"), "old"),
        ("report_installed", ("new", "old"), "fail"),
        ("report_directory_synced", ("new", "old"), "fail"),
        ("manifest_installed", ("new", "new"), "new"),
        ("manifest_directory_synced", ("new", "new"), "new"),
        ("pair_verified", ("new", "new"), "new"),
        ("report_residue_removed", ("new", "new"), "new"),
        ("manifest_residue_removed", ("new", "new"), "new"),
        ("cleanup_directory_synced", ("new", "new"), "new"),
    ]


@pytest.mark.parametrize("mutated_rel", (REPORT_REL, MANIFEST_REL))
def test_target_mutation_between_write_posture_and_publication_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mutated_rel: str,
) -> None:
    repo = _init_repo(tmp_path)
    concurrent = b"concurrent bytes after write-posture validation\n"
    original = close_pack._prepare_write_posture

    def mutate_after_posture(*args, **kwargs):
        posture = original(*args, **kwargs)
        (repo / mutated_rel).write_bytes(concurrent)
        return posture

    monkeypatch.setattr(close_pack, "_prepare_write_posture", mutate_after_posture)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert "EPIC_CLOSE_PACK_ERROR:OUTPUT_TARGET_CHANGED" in capsys.readouterr().err
    assert _read_noatime(repo / mutated_rel) == concurrent
    untouched_rel = MANIFEST_REL if mutated_rel == REPORT_REL else REPORT_REL
    assert not (repo / untouched_rel).exists()
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


def test_duplicate_temp_shaped_residue_is_ambiguous_and_remains_untouched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    outputs = _render_expected_outputs(repo, monkeypatch)
    residues = [
        repo
        / "audit"
        / f".{Path(REPORT_REL).name}.epic-close-pack.{token:032x}"
        for token in (1, 2)
    ]
    for residue in residues:
        residue.write_bytes(outputs[REPORT_REL])
        os.chmod(residue, close_pack.OUTPUT_MODE)
    before = {residue: _read_noatime(residue) for residue in residues}

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert "EPIC_CLOSE_PACK_ERROR:RECOVERY_RESIDUE_AMBIGUOUS" in capsys.readouterr().err
    assert before == {residue: _read_noatime(residue) for residue in residues}
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


def test_index_staged_temp_shaped_residue_fails_before_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    outputs = _render_expected_outputs(repo, monkeypatch)
    residue_rel = (
        "audit/"
        f".{Path(REPORT_REL).name}.epic-close-pack.{'c' * 32}"
    )
    residue = repo / residue_rel
    residue.write_bytes(outputs[REPORT_REL])
    os.chmod(residue, close_pack.OUTPUT_MODE)
    _git(repo, "add", residue_rel)
    index_path = repo / ".git/index"
    protected_before = {
        residue: (_read_noatime(residue), _metadata(residue)),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert protected_before == {
        residue: (_read_noatime(residue), _metadata(residue)),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


@pytest.mark.parametrize("drift_rel", (REPORT_REL, MANIFEST_REL))
def test_index_only_output_drift_fails_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    drift_rel: str,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    hashed = subprocess.run(
        ("git", "hash-object", "-w", "--stdin"),
        cwd=repo,
        input=b"index-only staged output drift\n",
        capture_output=True,
        check=False,
    )
    assert hashed.returncode == 0, hashed.stderr.decode("utf-8", errors="replace")
    object_id = hashed.stdout.decode("ascii").strip()
    _git(repo, "update-index", "--cacheinfo", "100644", object_id, drift_rel)
    index_path = repo / ".git/index"
    protected_before = {
        repo / REPORT_REL: (
            _read_noatime(repo / REPORT_REL),
            _metadata(repo / REPORT_REL),
        ),
        repo / MANIFEST_REL: (
            _read_noatime(repo / MANIFEST_REL),
            _metadata(repo / MANIFEST_REL),
        ),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert protected_before == {
        repo / REPORT_REL: (
            _read_noatime(repo / REPORT_REL),
            _metadata(repo / REPORT_REL),
        ),
        repo / MANIFEST_REL: (
            _read_noatime(repo / MANIFEST_REL),
            _metadata(repo / MANIFEST_REL),
        ),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


def test_state_inconsistent_residue_is_ambiguous_and_remains_untouched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")

    residue = (
        repo
        / "audit"
        / f".{Path(REPORT_REL).name}.epic-close-pack.{'3' * 32}"
    )
    # With both canonical files still old, an exclusive writer can have staged
    # only new report bytes.  An old-report residue is therefore ambiguous.
    residue.write_bytes(old_report)
    os.chmod(residue, close_pack.OUTPUT_MODE)

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert "EPIC_CLOSE_PACK_ERROR:RECOVERY_RESIDUE_AMBIGUOUS" in capsys.readouterr().err
    assert _read_noatime(repo / REPORT_REL) == old_report
    assert _read_noatime(repo / MANIFEST_REL) == old_manifest
    assert _read_noatime(residue) == old_report


@pytest.mark.skipif(not hasattr(os, "fork"), reason="POSIX process termination required")
@pytest.mark.parametrize("target_posture", ("existing", "absent"))
@pytest.mark.parametrize(
    "boundary",
    (
        "report_staged",
        "manifest_staged",
        "staged_pair_verified",
        "report_installed",
        "report_directory_synced",
        "manifest_installed",
        "manifest_directory_synced",
        "pair_verified",
        "report_residue_removed",
        "manifest_residue_removed",
        "cleanup_directory_synced",
    ),
)
def test_process_termination_is_fail_closed_and_fresh_write_recovers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    target_posture: str,
    boundary: str,
) -> None:
    repo = _init_repo(tmp_path)
    old_outputs: dict[str, bytes] | None = None
    if target_posture == "existing":
        old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
        old_outputs = {REPORT_REL: old_report, MANIFEST_REL: old_manifest}
        source = _valid_source()
        source["report_sections"][0]["body_lines"].append(
            "Recovery requires a fresh derivation from tracked inputs."
        )
        _write_json(repo / SOURCE_REL, source)
        _git(repo, "add", SOURCE_REL)
        _git(repo, "commit", "-m", "advance candidate source")

    new_outputs = _render_expected_outputs(repo, monkeypatch)
    head_before = _git(repo, "rev-parse", "HEAD")
    index_path = repo / ".git/index"
    index_before = _read_noatime(index_path)
    index_metadata_before = _metadata(index_path)

    _kill_writer_at_boundary(repo, boundary)

    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert _read_noatime(index_path) == index_before
    assert _metadata(index_path) == index_metadata_before

    def state(rel: str) -> str:
        path = repo / rel
        if not path.exists():
            return "absent"
        payload = _read_noatime(path)
        if payload == new_outputs[rel]:
            return "new"
        if old_outputs is not None and payload == old_outputs[rel]:
            return "old"
        return "unknown"

    observed = (state(REPORT_REL), state(MANIFEST_REL))
    allowed = (
        {("old", "old"), ("new", "old"), ("new", "new")}
        if old_outputs is not None
        else {("absent", "absent"), ("new", "absent"), ("new", "new")}
    )
    assert observed in allowed
    assert observed != ("old", "new")

    if observed == ("new", "new"):
        assert close_pack._read_manifest_committed_pair(
            repo, new_outputs, REPORT_REL, MANIFEST_REL
        ) == {MANIFEST_REL: new_outputs[MANIFEST_REL], REPORT_REL: new_outputs[REPORT_REL]}
    elif observed == ("old", "old"):
        assert old_outputs is not None
        assert close_pack._read_manifest_committed_pair(
            repo, old_outputs, REPORT_REL, MANIFEST_REL
        ) == {MANIFEST_REL: old_outputs[MANIFEST_REL], REPORT_REL: old_outputs[REPORT_REL]}
    else:
        with pytest.raises(close_pack.ClosePackError):
            close_pack._read_manifest_committed_pair(
                repo, new_outputs, REPORT_REL, MANIFEST_REL
            )

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))
    assert _read_noatime(index_path) == index_before
    assert _metadata(index_path) == index_metadata_before
    assert _git(repo, "rev-parse", "HEAD") == head_before
    _git(repo, "add", REPORT_REL, MANIFEST_REL)
    _git(repo, "commit", "-m", "commit recovered candidate")
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 0


@pytest.mark.skipif(not hasattr(os, "fork"), reason="POSIX process termination required")
@pytest.mark.parametrize(
    "boundary",
    (
        "recovery_residue_quarantined",
        "recovery_residue_removed",
        "recovery_directory_synced",
    ),
)
def test_process_termination_during_recovery_cleanup_is_safely_recoverable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    boundary: str,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)
    head_before = _git(repo, "rev-parse", "HEAD")
    index_path = repo / ".git/index"
    index_before = (_read_noatime(index_path), _metadata(index_path))

    _kill_writer_at_boundary(repo, "report_installed")
    assert list((repo / "audit").glob(".*.epic-close-pack.*"))
    _kill_writer_at_boundary(repo, boundary)

    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert index_before == (_read_noatime(index_path), _metadata(index_path))
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert index_before == (_read_noatime(index_path), _metadata(index_path))
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))
    assert close_pack._read_manifest_committed_pair(
        repo, new_outputs, REPORT_REL, MANIFEST_REL
    ) == {
        MANIFEST_REL: new_outputs[MANIFEST_REL],
        REPORT_REL: new_outputs[REPORT_REL],
    }


@pytest.mark.parametrize("drift", ("same_tree_head", "index_bytes"))
def test_recovery_cleanup_refuses_git_identity_drift_before_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    drift: str,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)

    _kill_writer_at_boundary(repo, "report_installed")
    residue_paths = sorted((repo / "audit").glob(".*.epic-close-pack.*"))
    assert residue_paths
    residue_before = {
        path.name: (_read_noatime(path), _metadata(path))
        for path in residue_paths
    }
    canonical_before = {
        rel: (_read_noatime(repo / rel), _metadata(repo / rel))
        for rel in (REPORT_REL, MANIFEST_REL)
    }
    original_cleanup = close_pack._cleanup_recovery_residue
    injected_head = ""
    injected_index: tuple[bytes, tuple[int, int, int, int, int, int]] | None = None

    def drift_before_cleanup(
        root: Path,
        residues: tuple[close_pack.RecoveryResidue, ...],
        verifier: Callable[[], None],
    ) -> None:
        nonlocal injected_head, injected_index
        assert root == repo
        assert residues
        if drift == "same_tree_head":
            # Plumbing: unlike `git commit`, it refreshes no index entry, so it reads no
            # worktree file and leaves the protected outputs' atime alone.
            head = _git(repo, "rev-parse", "HEAD")
            drifted = _git(
                repo, "commit-tree", f"{head}^{{tree}}", "-p", head, "-m", "inject same-tree head drift"
            )
            _git(repo, "update-ref", "HEAD", drifted)
        else:
            _append_checksum_valid_index_extension(repo, b"DRFT")
        injected_head = _git(repo, "rev-parse", "HEAD")
        index_path = repo / ".git/index"
        injected_index = (_read_noatime(index_path), _metadata(index_path))
        original_cleanup(root, residues, verifier)

    monkeypatch.setattr(
        close_pack, "_cleanup_recovery_residue", drift_before_cleanup
    )
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    error = capsys.readouterr().err
    expected_error = (
        "GIT_CONTEXT_CHANGED"
        if drift == "same_tree_head"
        else "GIT_CONTROL_STATE_CHANGED"
    )
    assert f"EPIC_CLOSE_PACK_ERROR:{expected_error}" in error
    assert _git(repo, "rev-parse", "HEAD") == injected_head
    assert injected_index is not None
    assert injected_index == (
        _read_noatime(repo / ".git/index"),
        _metadata(repo / ".git/index"),
    )
    assert canonical_before == {
        rel: (_read_noatime(repo / rel), _metadata(repo / rel))
        for rel in (REPORT_REL, MANIFEST_REL)
    }
    assert residue_before == {
        path.name: (_read_noatime(path), _metadata(path))
        for path in sorted((repo / "audit").glob(".*.epic-close-pack.*"))
    }

    monkeypatch.setattr(close_pack, "_cleanup_recovery_residue", original_cleanup)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert _git(repo, "rev-parse", "HEAD") == injected_head
    assert injected_index == (
        _read_noatime(repo / ".git/index"),
        _metadata(repo / ".git/index"),
    )
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


def test_publication_refuses_byte_only_index_drift_and_preserves_residue(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)
    head_before = _git(repo, "rev-parse", "HEAD")
    original_boundary = close_pack._publication_boundary
    injected_index: tuple[bytes, tuple[int, int, int, int, int, int]] | None = None

    def mutate_index_after_pair_verification(boundary: str) -> None:
        nonlocal injected_index
        if boundary != "pair_verified" or injected_index is not None:
            return
        updated = _append_checksum_valid_index_extension(repo, b"DRFT")
        injected_index = (updated, _metadata(repo / ".git/index"))

    monkeypatch.setattr(
        close_pack,
        "_publication_boundary",
        mutate_index_after_pair_verification,
    )
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert (
        "EPIC_CLOSE_PACK_ERROR:GIT_CONTROL_STATE_CHANGED"
        in capsys.readouterr().err
    )
    assert injected_index is not None
    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert injected_index == (
        _read_noatime(repo / ".git/index"),
        _metadata(repo / ".git/index"),
    )
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]
    assert list((repo / "audit").glob(".*.epic-close-pack.*"))

    monkeypatch.setattr(close_pack, "_publication_boundary", original_boundary)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert injected_index == (
        _read_noatime(repo / ".git/index"),
        _metadata(repo / ".git/index"),
    )
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


def test_write_pins_exact_index_before_model_rendering(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    old_outputs = {
        rel: _read_noatime(repo / rel) for rel in (REPORT_REL, MANIFEST_REL)
    }
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    head_before = _git(repo, "rev-parse", "HEAD")
    original_render = close_pack._render_twice
    injected_index: tuple[bytes, tuple[int, int, int, int, int, int]] | None = None

    def render_then_drift(
        model: close_pack.CandidateModel,
    ) -> dict[str, bytes]:
        nonlocal injected_index
        outputs = original_render(model)
        updated = _append_checksum_valid_index_extension(repo, b"DRFT")
        injected_index = (updated, _metadata(repo / ".git/index"))
        return outputs

    monkeypatch.setattr(close_pack, "_render_twice", render_then_drift)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert (
        "EPIC_CLOSE_PACK_ERROR:GIT_CONTROL_STATE_CHANGED"
        in capsys.readouterr().err
    )
    assert injected_index is not None
    assert injected_index == (
        _read_noatime(repo / ".git/index"),
        _metadata(repo / ".git/index"),
    )
    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert old_outputs == {
        rel: _read_noatime(repo / rel) for rel in (REPORT_REL, MANIFEST_REL)
    }
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


@pytest.mark.parametrize(
    "boundary",
    (
        "report_staged",
        "report_directory_synced",
        "manifest_installed",
        "cleanup_directory_synced",
    ),
)
def test_publication_checks_exact_index_at_material_boundaries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    boundary: str,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    old_outputs = {
        rel: _read_noatime(repo / rel) for rel in (REPORT_REL, MANIFEST_REL)
    }
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)
    head_before = _git(repo, "rev-parse", "HEAD")
    original_boundary = close_pack._publication_boundary
    injected_index: tuple[bytes, tuple[int, int, int, int, int, int]] | None = None

    def drift_at_boundary(observed: str) -> None:
        nonlocal injected_index
        if observed == boundary and injected_index is None:
            updated = _append_checksum_valid_index_extension(repo, b"DRFT")
            injected_index = (updated, _metadata(repo / ".git/index"))
        original_boundary(observed)

    monkeypatch.setattr(close_pack, "_publication_boundary", drift_at_boundary)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert (
        "EPIC_CLOSE_PACK_ERROR:GIT_CONTROL_STATE_CHANGED"
        in capsys.readouterr().err
    )
    assert injected_index is not None
    assert injected_index == (
        _read_noatime(repo / ".git/index"),
        _metadata(repo / ".git/index"),
    )
    assert _git(repo, "rev-parse", "HEAD") == head_before

    valid_generations = 0
    for expected in (old_outputs, new_outputs):
        try:
            close_pack._read_manifest_committed_pair(
                repo,
                expected,
                REPORT_REL,
                MANIFEST_REL,
            )
        except close_pack.ClosePackError:
            continue
        valid_generations += 1
    assert valid_generations <= 1

    monkeypatch.setattr(close_pack, "_publication_boundary", original_boundary)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert injected_index == (
        _read_noatime(repo / ".git/index"),
        _metadata(repo / ".git/index"),
    )
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


@pytest.mark.parametrize("injection_read", (2, 3))
def test_write_rechecks_exact_index_after_final_pair_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    injection_read: int,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)
    head_before = _git(repo, "rev-parse", "HEAD")
    original_reader = close_pack._read_manifest_committed_pair
    read_count = 0
    injected_index: tuple[bytes, tuple[int, int, int, int, int, int]] | None = None

    def read_then_drift(*args: object, **kwargs: object) -> dict[str, bytes]:
        nonlocal read_count, injected_index
        accepted = original_reader(*args, **kwargs)
        read_count += 1
        if read_count == injection_read:
            updated = _append_checksum_valid_index_extension(repo, b"DRFT")
            injected_index = (updated, _metadata(repo / ".git/index"))
        return accepted

    monkeypatch.setattr(close_pack, "_read_manifest_committed_pair", read_then_drift)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert read_count == injection_read
    assert (
        "EPIC_CLOSE_PACK_ERROR:GIT_CONTROL_STATE_CHANGED"
        in capsys.readouterr().err
    )
    assert injected_index is not None
    assert injected_index == (
        _read_noatime(repo / ".git/index"),
        _metadata(repo / ".git/index"),
    )

    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]

    monkeypatch.setattr(close_pack, "_read_manifest_committed_pair", original_reader)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert injected_index == (
        _read_noatime(repo / ".git/index"),
        _metadata(repo / ".git/index"),
    )


@pytest.mark.parametrize("mutation", ("symlink", "untracked"))
def test_write_rechecks_worktree_after_final_pair_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mutation: str,
) -> None:
    repo = _init_repo(tmp_path)
    link = repo / "tracked-link"
    link.symlink_to("target-one")
    _git(repo, "add", "tracked-link")
    _git(repo, "commit", "-m", "add tracked symlink")
    _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    original_reader = close_pack._read_manifest_committed_pair
    read_count = 0

    def read_then_mutate(*args: object, **kwargs: object) -> dict[str, bytes]:
        nonlocal read_count
        accepted = original_reader(*args, **kwargs)
        read_count += 1
        if read_count == 3:
            if mutation == "symlink":
                link.unlink()
                link.symlink_to("target-two")
            else:
                (repo / "late-untracked.txt").write_text(
                    "late mutation\n", encoding="utf-8"
                )
        return accepted

    monkeypatch.setattr(close_pack, "_read_manifest_committed_pair", read_then_mutate)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert read_count == 3
    assert "EPIC_CLOSE_PACK_ERROR:UNEXPECTED_WRITE_RESIDUE" in capsys.readouterr().err
    if mutation == "symlink":
        assert os.fsencode(os.readlink(link)) == b"target-two"
    else:
        assert (repo / "late-untracked.txt").read_bytes() == b"late mutation\n"


def test_write_rechecks_pair_after_final_metadata_scan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)
    head_before = _git(repo, "rev-parse", "HEAD")
    index_before = (
        _read_noatime(repo / ".git/index"),
        _metadata(repo / ".git/index"),
    )
    original_boundary = close_pack._publication_boundary
    original_metadata = close_pack._repository_metadata
    publication_complete = False
    mutated = False

    def observe_boundary(boundary: str) -> None:
        nonlocal publication_complete
        original_boundary(boundary)
        if boundary == "cleanup_directory_synced":
            publication_complete = True

    def scan_then_mutate(
        root: Path,
    ) -> dict[str, tuple[int, int, int, int, int, int, int]]:
        nonlocal mutated
        metadata = original_metadata(root)
        if publication_complete and not mutated:
            report = repo / REPORT_REL
            payload = _read_noatime(report)
            report.write_bytes(bytes([payload[0] ^ 1]) + payload[1:])
            mutated = True
        return metadata

    monkeypatch.setattr(close_pack, "_publication_boundary", observe_boundary)
    monkeypatch.setattr(close_pack, "_repository_metadata", scan_then_mutate)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert mutated
    assert "EPIC_CLOSE_PACK_ERROR:REPORT_HASH_MISMATCH" in capsys.readouterr().err
    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert index_before == (
        _read_noatime(repo / ".git/index"),
        _metadata(repo / ".git/index"),
    )
    assert len(_read_noatime(repo / REPORT_REL)) == len(new_outputs[REPORT_REL])
    assert _read_noatime(repo / REPORT_REL) != new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]


def test_write_rechecks_symlink_target_after_final_metadata_scan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    rel = "tracked-link"
    link = repo / rel
    link.symlink_to("target-one")
    _git(repo, "add", rel)
    _git(repo, "commit", "-m", "add tracked symlink")
    _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    original_boundary = close_pack._publication_boundary
    original_metadata = close_pack._repository_metadata
    publication_complete = False
    mutated = False

    def observe_boundary(boundary: str) -> None:
        nonlocal publication_complete
        original_boundary(boundary)
        if boundary == "cleanup_directory_synced":
            publication_complete = True

    def scan_then_mutate(
        root: Path,
    ) -> dict[str, tuple[int, int, int, int, int, int, int]]:
        nonlocal mutated
        metadata = original_metadata(root)
        if publication_complete and not mutated:
            link.unlink()
            link.symlink_to("target-two")
            mutated = True
        return metadata

    monkeypatch.setattr(close_pack, "_publication_boundary", observe_boundary)
    monkeypatch.setattr(close_pack, "_repository_metadata", scan_then_mutate)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert mutated
    assert "EPIC_CLOSE_PACK_ERROR:UNEXPECTED_WRITE_RESIDUE" in capsys.readouterr().err
    assert os.fsencode(os.readlink(link)) == b"target-two"


def test_write_does_not_exempt_output_parent_atime_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    original_boundary = close_pack._publication_boundary
    original_metadata = close_pack._repository_metadata
    publication_complete = False
    mutated = False

    def observe_boundary(boundary: str) -> None:
        nonlocal publication_complete
        original_boundary(boundary)
        if boundary == "cleanup_directory_synced":
            publication_complete = True

    def mutate_then_scan(
        root: Path,
    ) -> dict[str, tuple[int, int, int, int, int, int, int]]:
        nonlocal mutated
        if publication_complete and not mutated:
            audit = repo / "audit"
            metadata = audit.stat()
            os.utime(
                audit,
                ns=(946_684_800_000_000_000, metadata.st_mtime_ns),
                follow_symlinks=False,
            )
            mutated = True
        return original_metadata(root)

    monkeypatch.setattr(close_pack, "_publication_boundary", observe_boundary)
    monkeypatch.setattr(close_pack, "_repository_metadata", mutate_then_scan)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert mutated
    assert "EPIC_CLOSE_PACK_ERROR:WRITE_MODE_MUTATION" in capsys.readouterr().err


@pytest.mark.skipif(not hasattr(os, "fork"), reason="POSIX process termination required")
@pytest.mark.parametrize(
    "boundary",
    (
        "report_staged",
        "manifest_staged",
        "staged_pair_verified",
        "report_installed",
        "report_directory_synced",
        "manifest_installed",
        "manifest_directory_synced",
        "pair_verified",
        "report_residue_removed",
        "manifest_residue_removed",
        "cleanup_directory_synced",
    ),
)
def test_interrupted_republish_recovers_when_report_is_already_expected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    boundary: str,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)

    # Commit the authorized mixed state: the report is already the expected
    # generation while the manifest still binds the prior report.
    (repo / REPORT_REL).write_bytes(new_outputs[REPORT_REL])
    _git(repo, "add", REPORT_REL)
    _git(repo, "commit", "-m", "commit mixed candidate for recovery")
    head_before = _git(repo, "rev-parse", "HEAD")
    index_path = repo / ".git/index"
    index_before = (_read_noatime(index_path), _metadata(index_path))

    # The exchanged report residue has bytes equal to both the exact-HEAD blob
    # and the newly rendered report; it is still an unambiguous tool residue.
    _kill_writer_at_boundary(repo, boundary)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert index_before == (_read_noatime(index_path), _metadata(index_path))
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


def test_manifest_rename_effect_then_catchable_interrupt_remains_recoverable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)
    original_rename = close_pack._rename_with_flags
    interrupted = False

    def rename_then_interrupt(
        source_name: str,
        destination_name: str,
        parent_fd: int,
        flags: int,
    ) -> None:
        nonlocal interrupted
        original_rename(source_name, destination_name, parent_fd, flags)
        if destination_name == Path(MANIFEST_REL).name and not interrupted:
            interrupted = True
            raise KeyboardInterrupt("injected immediately after manifest rename")

    monkeypatch.setattr(close_pack, "_rename_with_flags", rename_then_interrupt)
    with pytest.raises(KeyboardInterrupt, match="after manifest rename"):
        _run(repo, monkeypatch, "--source", SOURCE_REL, "--write")
    monkeypatch.setattr(close_pack, "_rename_with_flags", original_rename)

    assert interrupted
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]
    assert _read_noatime(repo / REPORT_REL) != old_report
    assert _read_noatime(repo / MANIFEST_REL) != old_manifest
    assert list((repo / "audit").glob(".*.epic-close-pack.*"))
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


def test_temp_shaped_hardlink_residue_is_rejected_and_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)
    residue = (
        repo
        / "audit"
        / f".{Path(REPORT_REL).name}.epic-close-pack.{'a' * 32}"
    )
    hardlink_source = tmp_path / "hardlink-source"
    hardlink_source.write_bytes(new_outputs[REPORT_REL])
    os.chmod(hardlink_source, close_pack.OUTPUT_MODE)
    os.link(hardlink_source, residue)
    source_before = hardlink_source.lstat()
    residue_before = residue.lstat()
    assert source_before.st_ino == residue_before.st_ino
    assert source_before.st_nlink == residue_before.st_nlink == 2

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert (
        "EPIC_CLOSE_PACK_ERROR:RECOVERY_RESIDUE_AMBIGUOUS"
        in capsys.readouterr().err
    )
    assert residue.exists()
    assert hardlink_source.exists()
    assert _read_noatime(residue) == new_outputs[REPORT_REL]
    assert _read_noatime(hardlink_source) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / REPORT_REL) == old_report
    assert _read_noatime(repo / MANIFEST_REL) == old_manifest
    source_after = hardlink_source.lstat()
    residue_after = residue.lstat()
    assert source_after.st_ino == residue_after.st_ino == source_before.st_ino
    assert source_after.st_nlink == residue_after.st_nlink == 2


def test_residue_hardlinked_after_classification_is_rejected_and_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append(
        "Recovery requires a fresh derivation from tracked inputs."
    )
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)
    residue = (
        repo
        / "audit"
        / f".{Path(REPORT_REL).name}.epic-close-pack.{'b' * 32}"
    )
    residue.write_bytes(new_outputs[REPORT_REL])
    os.chmod(residue, close_pack.OUTPUT_MODE)
    outside_link = tmp_path / "late-hardlink"
    original_cleanup = close_pack._cleanup_recovery_residue

    def hardlink_before_cleanup(
        root: Path,
        residues: tuple[close_pack.RecoveryResidue, ...],
        verifier: Callable[[], None],
    ) -> None:
        assert root == repo
        assert [item.rel for item in residues] == [
            residue.relative_to(repo).as_posix()
        ]
        os.link(residue, outside_link)
        original_cleanup(root, residues, verifier)

    monkeypatch.setattr(
        close_pack, "_cleanup_recovery_residue", hardlink_before_cleanup
    )
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert "EPIC_CLOSE_PACK_ERROR:RECOVERY_RESIDUE_AMBIGUOUS" in capsys.readouterr().err
    assert residue.exists()
    assert outside_link.exists()
    assert residue.lstat().st_ino == outside_link.lstat().st_ino
    assert residue.lstat().st_nlink == outside_link.lstat().st_nlink == 2
    assert _read_noatime(residue) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / REPORT_REL) == old_report
    assert _read_noatime(repo / MANIFEST_REL) == old_manifest


def test_manifest_reader_rejects_new_report_with_old_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append("Existing candidate outputs are not causal inputs.")
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "advance source")
    outputs = _render_expected_outputs(repo, monkeypatch)
    (repo / REPORT_REL).write_bytes(outputs[REPORT_REL])
    with pytest.raises(close_pack.ClosePackError):
        close_pack._read_manifest_committed_pair(
            repo, outputs, REPORT_REL, MANIFEST_REL
        )
    _git(repo, "add", REPORT_REL)
    _git(repo, "commit", "-m", "commit intentionally mixed generation")
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    _git(repo, "add", REPORT_REL, MANIFEST_REL)
    _git(repo, "commit", "-m", "recover complete candidate")
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 0


def test_manifest_mutation_between_reads_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    outputs = _render_expected_outputs(repo, monkeypatch)
    original = close_pack._stable_anchored_read
    manifest_reads = 0

    def mutate_before_second_manifest_read(parent_fd: int, name: str, **kwargs):
        nonlocal manifest_reads
        if name == Path(MANIFEST_REL).name:
            manifest_reads += 1
            if manifest_reads == 2:
                mutated = bytearray(outputs[MANIFEST_REL])
                index = mutated.index(b"candidate_only")
                mutated[index] = ord("C")
                (repo / MANIFEST_REL).write_bytes(mutated)
        return original(parent_fd, name, **kwargs)

    monkeypatch.setattr(
        close_pack, "_stable_anchored_read", mutate_before_second_manifest_read
    )
    with pytest.raises(close_pack.ClosePackError, match="MANIFEST_UNSTABLE"):
        close_pack._read_manifest_committed_pair(
            repo, outputs, REPORT_REL, MANIFEST_REL
        )


def test_same_length_same_mode_report_substitution_fails_exact_hash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    outputs = _render_expected_outputs(repo, monkeypatch)
    substituted = bytearray(outputs[REPORT_REL])
    substituted[0] = ord("!")
    (repo / REPORT_REL).write_bytes(substituted)
    os.chmod(repo / REPORT_REL, close_pack.OUTPUT_MODE)
    assert len(substituted) == len(outputs[REPORT_REL])
    with pytest.raises(close_pack.ClosePackError, match="REPORT_HASH_MISMATCH"):
        close_pack._read_manifest_committed_pair(
            repo, outputs, REPORT_REL, MANIFEST_REL
        )


def test_publication_failure_restores_previous_pair_and_leaves_no_temp_residue(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append("Candidate publication uses the manifest as its commit point.")
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "change tracked candidate source")
    # After the test's own git steps, which may re-read racy outputs and so move their atime.
    old_metadata = {
        REPORT_REL: _metadata(repo / REPORT_REL),
        MANIFEST_REL: _metadata(repo / MANIFEST_REL),
    }

    original = close_pack._install_staged_output
    calls = 0

    def fail_second_install(
        anchor: close_pack.OutputAnchor,
        staged_name: str,
        expected: bytes,
        installed: list[close_pack.InstalledOutput],
        install_attempts: set[str],
    ) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("injected second installation failure")
        original(anchor, staged_name, expected, installed, install_attempts)

    monkeypatch.setattr(close_pack, "_install_staged_output", fail_second_install)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert _read_noatime(repo / REPORT_REL) == old_report
    assert _read_noatime(repo / MANIFEST_REL) == old_manifest
    report_after = _metadata(repo / REPORT_REL)
    assert report_after[:3] == old_metadata[REPORT_REL][:3]
    assert report_after[4:] == old_metadata[REPORT_REL][4:]
    assert _metadata(repo / MANIFEST_REL)[:3] == old_metadata[MANIFEST_REL][:3]
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_install_effect_followed_by_exception_is_rolled_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append("The checker does not repair candidate outputs.")
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "change tracked candidate source")
    original_install = close_pack._install_staged_output
    calls = 0

    def install_then_fail(
        anchor: close_pack.OutputAnchor,
        staged_name: str,
        expected: bytes,
        installed: list[close_pack.InstalledOutput],
        install_attempts: set[str],
    ) -> None:
        nonlocal calls
        calls += 1
        original_install(
            anchor, staged_name, expected, installed, install_attempts
        )
        if calls == 1:
            raise OSError("injected exception after installation")

    monkeypatch.setattr(close_pack, "_install_staged_output", install_then_fail)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert _read_noatime(repo / REPORT_REL) == old_report
    assert _read_noatime(repo / MANIFEST_REL) == old_manifest
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_mutated_rollback_backup_is_never_installed_or_deleted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append("The checker does not repair candidate outputs.")
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "change tracked candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)
    mutation = b"x" * len(old_report)
    mutated_residue: Path | None = None

    def mutate_backup_then_fail(boundary: str) -> None:
        nonlocal mutated_residue
        if boundary != "report_directory_synced":
            return
        candidates = list(
            (repo / "audit").glob(
                f".{Path(REPORT_REL).name}.epic-close-pack.*"
            )
        )
        assert len(candidates) == 1
        mutated_residue = candidates[0]
        mutated_residue.write_bytes(mutation)
        os.chmod(mutated_residue, close_pack.OUTPUT_MODE)
        raise OSError("injected failure after backup mutation")

    monkeypatch.setattr(close_pack, "_publication_boundary", mutate_backup_then_fail)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert (
        "EPIC_CLOSE_PACK_ERROR:PUBLICATION_ROLLBACK_INCOMPLETE"
        in capsys.readouterr().err
    )
    assert mutated_residue is not None and mutated_residue.exists()
    assert _read_noatime(mutated_residue) == mutation
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / REPORT_REL) != mutation
    assert _read_noatime(repo / MANIFEST_REL) == old_manifest

    monkeypatch.setattr(close_pack, "_publication_boundary", lambda _name: None)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert "EPIC_CLOSE_PACK_ERROR:RECOVERY_RESIDUE_AMBIGUOUS" in capsys.readouterr().err
    assert mutated_residue.exists()
    assert _read_noatime(mutated_residue) == mutation
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == old_manifest


def test_rollback_exchange_failure_preserves_recoverable_residue(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append("The checker does not repair candidate outputs.")
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "change tracked candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)
    original_rename = close_pack._rename_with_flags
    report_exchanges = 0

    def fail_rollback_exchange(
        source_name: str,
        target_name: str,
        parent_fd: int,
        flags: int,
    ) -> None:
        nonlocal report_exchanges
        if flags == close_pack.RENAME_EXCHANGE and target_name == Path(REPORT_REL).name:
            report_exchanges += 1
            if report_exchanges == 2:
                raise OSError("injected rollback exchange failure")
        original_rename(source_name, target_name, parent_fd, flags)

    def fail_after_report_sync(boundary: str) -> None:
        if boundary == "report_directory_synced":
            raise OSError("injected precommit publication failure")

    monkeypatch.setattr(close_pack, "_rename_with_flags", fail_rollback_exchange)
    monkeypatch.setattr(close_pack, "_publication_boundary", fail_after_report_sync)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert (
        "EPIC_CLOSE_PACK_ERROR:PUBLICATION_ROLLBACK_INCOMPLETE"
        in capsys.readouterr().err
    )
    assert report_exchanges == 2
    assert len(list((repo / "audit").glob(".*.epic-close-pack.*"))) == 2

    monkeypatch.setattr(close_pack, "_rename_with_flags", original_rename)
    monkeypatch.setattr(close_pack, "_publication_boundary", lambda _name: None)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


def test_partial_preinstall_cleanup_leaves_recoverable_report_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append("The checker does not repair candidate outputs.")
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "change tracked candidate source")
    new_outputs = _render_expected_outputs(repo, monkeypatch)
    original_install = close_pack._install_staged_output
    original_unlink = close_pack._unlink_anchored
    report_cleanup_failed = False

    def fail_first_install(
        _anchor: close_pack.OutputAnchor,
        _staged_name: str,
        _expected: bytes,
        _installed: list[close_pack.InstalledOutput],
        _install_attempts: set[str],
    ) -> None:
        raise OSError("injected first installation failure")

    def fail_report_stage_cleanup(
        anchor: close_pack.OutputAnchor,
        name: str,
    ) -> None:
        nonlocal report_cleanup_failed
        if anchor.rel == REPORT_REL and not report_cleanup_failed:
            report_cleanup_failed = True
            raise OSError("injected report stage cleanup failure")
        original_unlink(anchor, name)

    monkeypatch.setattr(close_pack, "_install_staged_output", fail_first_install)
    monkeypatch.setattr(close_pack, "_unlink_anchored", fail_report_stage_cleanup)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert (
        "EPIC_CLOSE_PACK_ERROR:PUBLICATION_ROLLBACK_INCOMPLETE"
        in capsys.readouterr().err
    )
    residues = list((repo / "audit").glob(".*.epic-close-pack.*"))
    assert report_cleanup_failed
    assert len(residues) == 1
    assert residues[0].name.startswith(f".{Path(REPORT_REL).name}.")
    assert _read_noatime(residues[0]) == new_outputs[REPORT_REL]

    monkeypatch.setattr(close_pack, "_install_staged_output", original_install)
    monkeypatch.setattr(close_pack, "_unlink_anchored", original_unlink)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert _read_noatime(repo / REPORT_REL) == new_outputs[REPORT_REL]
    assert _read_noatime(repo / MANIFEST_REL) == new_outputs[MANIFEST_REL]
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


@pytest.mark.parametrize("failure_point", ("staging", "first_install"))
def test_failure_before_any_install_preserves_all_target_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_point: str,
) -> None:
    repo = _init_repo(tmp_path)
    old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append("The checker does not repair candidate outputs.")
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "change tracked candidate source")
    before = {
        REPORT_REL: _metadata(repo / REPORT_REL),
        MANIFEST_REL: _metadata(repo / MANIFEST_REL),
    }

    if failure_point == "staging":
        original_write = close_pack._write_temp
        calls = 0

        def fail_second_stage(
            anchor: close_pack.OutputAnchor, payload: bytes, mode: int
        ) -> str:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected staging failure")
            return original_write(anchor, payload, mode)

        monkeypatch.setattr(close_pack, "_write_temp", fail_second_stage)
    else:
        def fail_first_install(
            _anchor: close_pack.OutputAnchor,
            _staged_name: str,
            _expected: bytes,
            _installed: list[close_pack.InstalledOutput],
            _install_attempts: set[str],
        ) -> None:
            raise OSError("injected first installation failure")

        monkeypatch.setattr(close_pack, "_install_staged_output", fail_first_install)

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert _read_noatime(repo / REPORT_REL) == old_report
    assert _read_noatime(repo / MANIFEST_REL) == old_manifest
    assert before == {
        REPORT_REL: _metadata(repo / REPORT_REL),
        MANIFEST_REL: _metadata(repo / MANIFEST_REL),
    }
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


@pytest.mark.parametrize("target_posture", ("existing", "absent"))
def test_target_mutation_after_staging_fails_without_clobbering_concurrent_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    target_posture: str,
) -> None:
    repo = _init_repo(tmp_path)
    old_report: bytes | None = None
    old_manifest: bytes | None = None
    if target_posture == "existing":
        old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
        source = _valid_source()
        source["report_sections"][0]["body_lines"].append(
            "Concurrent readers fail closed while publication is unstable."
        )
        _write_json(repo / SOURCE_REL, source)
        _git(repo, "add", SOURCE_REL)
        _git(repo, "commit", "-m", "change tracked candidate source")

    concurrent = b"concurrent target bytes\n"
    original_preimage_check = close_pack._require_anchor_preimage
    mutated = False

    def mutate_after_preimage_check(anchor: close_pack.OutputAnchor) -> None:
        nonlocal mutated
        original_preimage_check(anchor)
        if anchor.rel == MANIFEST_REL and not mutated:
            mutated = True
            (repo / MANIFEST_REL).write_bytes(concurrent)

    monkeypatch.setattr(
        close_pack,
        "_require_anchor_preimage",
        mutate_after_preimage_check,
    )
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert (repo / MANIFEST_REL).read_bytes() == concurrent
    if target_posture == "existing":
        assert old_report is not None and old_manifest is not None
        assert (repo / REPORT_REL).read_bytes() == old_report
        assert old_manifest != concurrent
    else:
        assert not (repo / REPORT_REL).exists()
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


@pytest.mark.parametrize("target_posture", ("existing", "absent"))
def test_post_atomic_install_mutation_is_not_clobbered(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    target_posture: str,
) -> None:
    repo = _init_repo(tmp_path)
    old_report: bytes | None = None
    if target_posture == "existing":
        old_report, _ = _generate_and_commit(repo, monkeypatch)
        source = _valid_source()
        source["report_sections"][0]["body_lines"].append(
            "Publication residue is not a candidate input."
        )
        _write_json(repo / SOURCE_REL, source)
        _git(repo, "add", SOURCE_REL)
        _git(repo, "commit", "-m", "change tracked candidate source")

    concurrent = b"concurrent post-atomic-install bytes\n"
    original_rename = close_pack._rename_with_flags
    mutated = False

    def mutate_after_atomic_install(
        source_name: str,
        target_name: str,
        parent_fd: int,
        flags: int,
    ) -> None:
        nonlocal mutated
        original_rename(source_name, target_name, parent_fd, flags)
        if not mutated and target_name == Path(MANIFEST_REL).name:
            mutated = True
            (repo / MANIFEST_REL).write_bytes(concurrent)

    monkeypatch.setattr(close_pack, "_rename_with_flags", mutate_after_atomic_install)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert mutated
    assert (repo / MANIFEST_REL).read_bytes() == concurrent
    if target_posture == "existing":
        assert old_report is not None
        assert (repo / REPORT_REL).read_bytes() != old_report
        assert list((repo / "audit").glob(".*.epic-close-pack.*"))
    else:
        assert (repo / REPORT_REL).exists()
        assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


def test_post_commit_concurrent_output_is_not_clobbered_or_rolled_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    old_report, old_manifest = _generate_and_commit(repo, monkeypatch)
    source = _valid_source()
    source["report_sections"][0]["body_lines"].append("The checker does not repair candidate outputs.")
    _write_json(repo / SOURCE_REL, source)
    _git(repo, "add", SOURCE_REL)
    _git(repo, "commit", "-m", "change tracked candidate source")
    concurrent = b"concurrent post-install bytes\n"
    original_boundary = close_pack._publication_boundary

    def mutate_after_commit(boundary: str) -> None:
        original_boundary(boundary)
        if boundary == "manifest_directory_synced":
            (repo / MANIFEST_REL).write_bytes(concurrent)
            raise OSError("injected verifier failure after concurrent mutation")

    monkeypatch.setattr(close_pack, "_publication_boundary", mutate_after_commit)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert (repo / MANIFEST_REL).read_bytes() == concurrent
    assert old_manifest != concurrent
    assert (repo / REPORT_REL).read_bytes() != old_report
    assert list((repo / "audit").glob(".*.epic-close-pack.*"))


@pytest.mark.parametrize(
    ("raw_source", "expected"),
    (
        (b"", "INPUT_EMPTY"),
        (b"{not-json}\n", "SOURCE_JSON_INVALID"),
        (b'{"schema_version":"epic_close_candidate_source.v1"}\n', "SOURCE_SCHEMA_INVALID"),
        (
            b'{"schema_version":"epic_close_candidate_source.v1",'
            b'"schema_version":"duplicate"}\n',
            "SOURCE_JSON_INVALID",
        ),
    ),
)
def test_empty_malformed_partial_or_duplicate_source_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    raw_source: bytes,
    expected: str,
) -> None:
    repo = _init_repo(tmp_path, raw_source=raw_source)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert expected in capsys.readouterr().err
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


def test_missing_untracked_empty_symlinked_and_case_ambiguous_inputs_fail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cases = ("missing", "untracked", "empty", "symlink", "ambiguous")
    for case in cases:
        case_root = tmp_path / case
        case_root.mkdir()
        source = _valid_source()
        repo = _init_repo(case_root, source=source)
        if case == "missing":
            source["evidence_inputs"][0]["path"] = "evidence/missing.txt"
            _write_json(repo / SOURCE_REL, source)
            _git(repo, "add", SOURCE_REL)
            _git(repo, "commit", "-m", "reference missing input")
        elif case == "untracked":
            source["evidence_inputs"][0]["path"] = "evidence/untracked.txt"
            _write_json(repo / SOURCE_REL, source)
            _git(repo, "add", SOURCE_REL)
            _git(repo, "commit", "-m", "reference untracked input")
            (repo / "evidence/untracked.txt").write_text("untracked\n", encoding="utf-8")
        elif case == "empty":
            (repo / "evidence/determinism.txt").write_bytes(b"")
            _git(repo, "add", "evidence/determinism.txt")
            _git(repo, "commit", "-m", "empty tracked input")
        elif case == "symlink":
            (repo / "evidence/determinism.txt").unlink()
            (repo / "evidence/determinism.txt").symlink_to("scope.json")
            _git(repo, "add", "evidence/determinism.txt")
            _git(repo, "commit", "-m", "symlink tracked input")
        else:
            (repo / "evidence/Determinism.txt").write_text(
                "ambiguous case\n", encoding="utf-8"
            )
            _git(repo, "add", "evidence/Determinism.txt")
            _git(repo, "commit", "-m", "ambiguous tracked input case")
        assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
        assert not (repo / REPORT_REL).exists()
        assert not (repo / MANIFEST_REL).exists()


@pytest.mark.parametrize(
    "source_arg",
    (
        "/absolute/source.json",
        "close//epic123.json",
        "close/./epic123.json",
        "close/../epic123.json",
        "close\\epic123.json",
    ),
)
def test_unsafe_or_aliased_source_arguments_fail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source_arg: str,
) -> None:
    repo = _init_repo(tmp_path)
    assert _run(repo, monkeypatch, "--source", source_arg, "--write") == 1
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


def test_caller_selected_output_root_is_not_a_cli_surface() -> None:
    with pytest.raises(SystemExit) as exc_info:
        close_pack._parse_args(
            ["--source", SOURCE_REL, "--write", "--output-root", "elsewhere"]
        )
    assert exc_info.value.code == 2


@pytest.mark.parametrize(
    "arguments",
    (
        ["--source", SOURCE_REL, "--source", SOURCE_REL, "--write"],
        ["--source", SOURCE_REL, "--write", "--write"],
        ["--source", SOURCE_REL, "--check", "--check"],
        ["--source", SOURCE_REL, "--write", "--check"],
    ),
)
def test_cli_accepts_exactly_one_source_and_one_mode(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        close_pack._parse_args(arguments)
    assert exc_info.value.code == 2


def test_output_collision_with_a_causal_input_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _valid_source()
    source["plan_path"] = REPORT_REL
    repo = _init_repo(tmp_path, source=source)
    (repo / REPORT_REL).write_text("tracked colliding plan\n", encoding="utf-8")
    _git(repo, "add", REPORT_REL)
    _git(repo, "commit", "-m", "tracked collision")
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert (repo / REPORT_REL).read_text(encoding="utf-8") == "tracked colliding plan\n"
    assert not (repo / MANIFEST_REL).exists()


@pytest.mark.parametrize("posture", ("tracked_alias", "exact_and_alias", "ignored_alias"))
def test_case_ambiguous_output_aliases_fail_without_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    posture: str,
) -> None:
    repo = _init_repo(tmp_path)
    alias_rel = "audit/EPIC-123_Close_Report.md"
    alias = repo / alias_rel
    alias.write_text("case alias\n", encoding="utf-8")
    tracked = [alias_rel]
    if posture == "exact_and_alias":
        (repo / REPORT_REL).write_text("exact prior target\n", encoding="utf-8")
        tracked.append(REPORT_REL)
    elif posture == "ignored_alias":
        (repo / ".gitignore").write_text(f"/{alias_rel}\n", encoding="utf-8")
        tracked = [".gitignore"]
    _git(repo, "add", *tracked)
    _git(repo, "commit", "-m", "add output case posture")
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""
    paths = [alias]
    if posture == "exact_and_alias":
        paths.append(repo / REPORT_REL)
    before = {path: (_read_noatime(path), _metadata(path)) for path in paths}

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert before == {path: (_read_noatime(path), _metadata(path)) for path in paths}
    assert not (repo / MANIFEST_REL).exists()
    assert not list((repo / "audit").glob(".*.epic-close-pack.*"))


def test_dirty_tree_write_and_check_attempts_fail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write_repo = _init_repo(tmp_path / "write")
    (write_repo / "plans/epic123.md").write_text("dirty\n", encoding="utf-8")
    assert _run(write_repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert not (write_repo / REPORT_REL).exists()

    check_repo = _init_repo(tmp_path / "check")
    _generate_and_commit(check_repo, monkeypatch)
    (check_repo / "untracked.txt").write_text("residue\n", encoding="utf-8")
    assert _run(check_repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1

    empty_directory_repo = _init_repo(tmp_path / "empty-directory")
    (empty_directory_repo / "ignored-empty-residue").mkdir()
    assert _run(
        empty_directory_repo,
        monkeypatch,
        "--source",
        SOURCE_REL,
        "--write",
    ) == 1
    assert not (empty_directory_repo / REPORT_REL).exists()


def test_ignored_case_aliases_fail_for_causal_inputs_and_check_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    input_repo = _init_repo(tmp_path / "input")
    input_alias = "evidence/Determinism.txt"
    (input_repo / ".gitignore").write_text(f"/{input_alias}\n", encoding="utf-8")
    _git(input_repo, "add", ".gitignore")
    _git(input_repo, "commit", "-m", "ignore input alias")
    (input_repo / input_alias).write_text("ignored alias\n", encoding="utf-8")
    assert _git(input_repo, "status", "--porcelain=v1", "--untracked-files=all") == ""
    assert _run(input_repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1

    output_repo = _init_repo(tmp_path / "output")
    _generate_and_commit(output_repo, monkeypatch)
    output_alias = "audit/EPIC-123_Close_Report.md"
    (output_repo / ".gitignore").write_text(f"/{output_alias}\n", encoding="utf-8")
    _git(output_repo, "add", ".gitignore")
    _git(output_repo, "commit", "-m", "ignore output alias")
    (output_repo / output_alias).write_text("ignored alias\n", encoding="utf-8")
    assert _git(output_repo, "status", "--porcelain=v1", "--untracked-files=all") == ""
    assert _run(output_repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1


def test_missing_partial_and_malformed_committed_outputs_fail_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing = _init_repo(tmp_path / "missing")
    assert _run(missing, monkeypatch, "--source", SOURCE_REL, "--check") == 1

    partial = _init_repo(tmp_path / "partial")
    assert _run(partial, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    (partial / REPORT_REL).unlink()
    _git(partial, "add", MANIFEST_REL)
    _git(partial, "commit", "-m", "commit partial candidate")
    assert _run(partial, monkeypatch, "--source", SOURCE_REL, "--check") == 1

    malformed = _init_repo(tmp_path / "malformed")
    _generate_and_commit(malformed, monkeypatch)
    (malformed / MANIFEST_REL).write_text("{}\n", encoding="utf-8")
    _git(malformed, "add", MANIFEST_REL)
    _git(malformed, "commit", "-m", "commit malformed candidate")
    assert _run(malformed, monkeypatch, "--source", SOURCE_REL, "--check") == 1


def test_input_change_during_evaluation_fails_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    original = close_pack._render_candidate
    calls = 0

    def mutate_after_first_render(model: close_pack.CandidateModel) -> dict[str, bytes]:
        nonlocal calls
        calls += 1
        rendered = original(model)
        if calls == 1:
            (repo / "plans/epic123.md").write_text("changed during render\n", encoding="utf-8")
        return rendered

    monkeypatch.setattr(close_pack, "_render_candidate", mutate_after_first_render)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


def test_nondeterministic_rendering_fails_without_writes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    original = close_pack._render_candidate
    calls = 0

    def alternate(model: close_pack.CandidateModel) -> dict[str, bytes]:
        nonlocal calls
        calls += 1
        rendered = original(model)
        if calls == 2:
            rendered[REPORT_REL] = rendered[REPORT_REL][:-1] + b"changed\n"
        return rendered

    monkeypatch.setattr(close_pack, "_render_candidate", alternate)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


def test_source_commit_hash_and_feedback_dependencies_do_not_enter_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    head = _git(repo, "rev-parse", "HEAD").encode("ascii")
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    combined = (repo / REPORT_REL).read_bytes() + (repo / MANIFEST_REL).read_bytes()
    assert head not in combined
    source_text = (ROOT / "tools/qa/generate_epic_close_pack.py").read_text(
        encoding="utf-8"
    )
    # S21 reverses HDE-EPIC039's neutral writer only inside the v2 block: v2
    # names updater outputs and the close-run family to refuse them as causal
    # inputs, and derives the canonical QA-manifest pointer. Everything else
    # stays forbidden in both models.
    v1_text, v2_text = source_text.split("# --- close_candidate_source.v2", 1)
    # HDE-EPIC042 CL-05 close-tooling repair B-1 narrows this rule for v2 only: the v2 block
    # renders the epic acceptance map and its viability log that a source names, from the
    # source and its bound tracked inputs, never from the Index. v1 stays neutral.
    for v2_only in ("orientation_demo", "path_proof", "audit/qa/", "acceptance_map"):
        assert v2_only in v2_text
    for forbidden in (
        "HDE-EPIC" + "038",
        "update_evidence_index",
        "release_id",
        "build_release_attestation",
        "token_evidence_matrix",
        "requests.",
        "urllib.",
        "os.utime",
        ".touch(",
    ):
        assert forbidden not in v2_text
    source_text = v1_text
    for forbidden in (
        "HDE-EPIC" + "038",
        "_HDE_EPIC" + "038_PRIVATE_CI",
        "update_evidence_index",
        "orientation_demo",
        "path_proof",
        "release_id",
        "build_release_attestation",
        "acceptance_map",
        "token_evidence_matrix",
        "audit/qa/",
        "requests.",
        "urllib.",
        "os.utime",
        "os.utimes",
        ".touch(",
        "futimens",
        "futimes",
        "utimensat",
        "'touch'",
        '"touch"',
    ):
        assert forbidden not in source_text


def test_nonregular_or_symlinked_output_targets_fail_without_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    (repo / REPORT_REL).symlink_to("README.md")
    _git(repo, "add", REPORT_REL)
    _git(repo, "commit", "-m", "tracked symlink output")
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert (repo / REPORT_REL).is_symlink()
    assert not (repo / MANIFEST_REL).exists()


def test_closed_rails_are_required_without_becoming_candidate_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    monkeypatch.setenv("ALLOW_NETWORK", "1")
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert not (repo / REPORT_REL).exists()


def test_check_rejects_unsupported_repository_format_without_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    _git(repo, "config", "core.repositoryformatversion", "2")
    config_path = repo / ".git/config"
    index_path = repo / ".git/index"
    protected_before = {
        config_path: (_read_noatime(config_path), _metadata(config_path)),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }
    repository_before = close_pack._repository_metadata(repo)

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    captured = capsys.readouterr()
    assert "EPIC_CLOSE_PACK_ERROR:GIT_CONFIG_UNSUPPORTED" in captured.err
    assert repository_before == close_pack._repository_metadata(repo)
    assert protected_before == {
        config_path: (_read_noatime(config_path), _metadata(config_path)),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }


@pytest.mark.parametrize(
    "malformed_value",
    (
        b'"unterminated',
        b"trailing\\",
        b"embedded\0nul",
        b"embedded\x01control",
    ),
    ids=("unterminated-quote", "trailing-backslash", "nul", "control"),
)
def test_check_rejects_malformed_ignored_config_value_without_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    malformed_value: bytes,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    config_path = repo / ".git/config"
    index_path = repo / ".git/index"
    config_path.write_bytes(
        _read_noatime(config_path)
        + b"\n[ignored]\nmalformed = "
        + malformed_value
        + b"\n"
    )
    protected_before = {
        config_path: (_read_noatime(config_path), _metadata(config_path)),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }
    repository_before = close_pack._repository_metadata(repo)
    capsys.readouterr()

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    first_error = capsys.readouterr().err
    assert first_error.startswith("EPIC_CLOSE_PACK_ERROR:GIT_CONFIG_")
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    assert capsys.readouterr().err == first_error
    assert repository_before == close_pack._repository_metadata(repo)
    assert protected_before == {
        config_path: (_read_noatime(config_path), _metadata(config_path)),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }


def test_extensions_subsection_cannot_impersonate_repository_extension(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    config_path = repo / ".git/config"
    index_path = repo / ".git/index"
    config = _read_noatime(config_path).replace(
        b"repositoryformatversion = 0", b"repositoryformatversion = 1"
    )
    config_path.write_bytes(
        config + b'\n[extensions "foo"]\nobjectformat = sha1\n'
    )
    git_probe = subprocess.run(
        ("git", "rev-parse", "--verify", "HEAD"),
        cwd=repo,
        capture_output=True,
        check=False,
    )
    assert git_probe.returncode != 0
    protected_before = {
        config_path: (_read_noatime(config_path), _metadata(config_path)),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }
    repository_before = close_pack._repository_metadata(repo)

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    assert "EPIC_CLOSE_PACK_ERROR:GIT_CONFIG_UNSUPPORTED" in capsys.readouterr().err
    assert repository_before == close_pack._repository_metadata(repo)
    assert protected_before == {
        config_path: (_read_noatime(config_path), _metadata(config_path)),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }


def test_oversized_unrelated_tracked_file_fails_before_candidate_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    oversized = repo / "unrelated-large.bin"
    oversized.write_bytes(b"x" * 2048)
    _git(repo, "add", "unrelated-large.bin")
    _git(repo, "commit", "-m", "add boundedness fixture")
    monkeypatch.setattr(close_pack, "MAX_WORKTREE_FILE_BYTES", 1024)

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert "EPIC_CLOSE_PACK_ERROR:INPUT_TOO_LARGE" in capsys.readouterr().err
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


@pytest.mark.parametrize("mode", ("check", "write"))
def test_modes_use_no_git_subprocess(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    repository_before = close_pack._repository_metadata(repo)
    index_path = repo / ".git/index"
    index_before = (_read_noatime(index_path), _metadata(index_path))

    def reject_git_subprocess(*_args: object, **_kwargs: object) -> bytes:
        raise AssertionError(f"{mode} mode attempted a subprocess")

    monkeypatch.setattr(subprocess, "run", reject_git_subprocess)
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, f"--{mode}") == 0
    assert repository_before == close_pack._repository_metadata(repo)
    assert index_before == (_read_noatime(index_path), _metadata(index_path))


def test_git_control_environment_is_sanitized_and_fsmonitor_is_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path / "target")
    decoy = _init_repo(tmp_path / "decoy")
    sentinel = tmp_path / "fsmonitor-invoked"
    fsmonitor = tmp_path / "fsmonitor.sh"
    fsmonitor.write_text(
        f"#!/bin/sh\ntouch \"{sentinel}\"\nexit 1\n",
        encoding="utf-8",
    )
    fsmonitor.chmod(0o755)
    _git(repo, "config", "core.fsmonitor", str(fsmonitor))

    poisoned = {
        "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(decoy / ".git/objects"),
        "GIT_COMMON_DIR": str(decoy / ".git"),
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "core.worktree",
        "GIT_CONFIG_VALUE_0": str(decoy),
        "GIT_DIR": str(decoy / ".git"),
        "GIT_INDEX_FILE": str(decoy / ".git/index"),
        "GIT_OBJECT_DIRECTORY": str(decoy / ".git/objects"),
        "GIT_WORK_TREE": str(decoy),
    }
    for key, value in poisoned.items():
        monkeypatch.setenv(key, value)

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert (repo / REPORT_REL).is_file()
    assert (repo / MANIFEST_REL).is_file()
    assert not (decoy / REPORT_REL).exists()
    assert not (decoy / MANIFEST_REL).exists()
    assert not sentinel.exists()


def test_writer_does_not_invoke_path_shadowed_git(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path / "target")
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    sentinel = tmp_path / "fake-git-invoked"
    fake_git = fake_bin / "git"
    fake_git.write_text(
        f'#!/bin/sh\ntouch "{sentinel}"\nexit 97\n',
        encoding="utf-8",
    )
    fake_git.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ['PATH']}")

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    assert not sentinel.exists()


def test_replace_refs_cannot_substitute_a_different_head_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    original_head = _git(repo, "rev-parse", "HEAD")
    (repo / "plans/epic123.md").write_text(
        "# Plan\n\nReplacement-ref bytes.\n", encoding="utf-8"
    )
    _git(repo, "add", "plans/epic123.md")
    _git(repo, "commit", "-m", "create replacement commit")
    replacement_head = _git(repo, "rev-parse", "HEAD")
    _git(repo, "update-ref", "HEAD", original_head)
    _git(repo, "replace", original_head, replacement_head)

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert _git(repo, "rev-parse", "HEAD") == original_head
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


@pytest.mark.parametrize(
    "malformation",
    ("bad-oid", "bad-ref", "peeled-placement", "sorted-order"),
)
def test_malformed_unselected_packed_ref_entry_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    malformation: str,
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    selected_ref = _git(repo, "symbolic-ref", "HEAD")
    selected_oid = _git(repo, "rev-parse", "HEAD")
    _git(repo, "pack-refs", "--all", "--prune")
    assert not (repo / ".git" / selected_ref).exists()
    packed_refs = repo / ".git/packed-refs"
    original = _read_noatime(packed_refs)
    lines = original.splitlines(keepends=True)
    assert lines and lines[0].startswith(b"# pack-refs with:")
    assert any(selected_ref.encode() in line for line in lines)

    if malformation == "bad-oid":
        tampered = original + b"g" * len(selected_oid) + b" refs/heads/zzz\n"
    elif malformation == "bad-ref":
        tampered = original + selected_oid.encode() + b" refs/heads/bad..ref\n"
    elif malformation == "peeled-placement":
        tampered = lines[0] + b"^" + selected_oid.encode() + b"\n" + b"".join(
            lines[1:]
        )
    else:
        assert b" sorted" in lines[0]
        tampered = original + selected_oid.encode() + b" refs/heads/aaa\n"
    packed_refs.write_bytes(tampered)
    index_path = repo / ".git/index"
    protected_before = {
        packed_refs: (_read_noatime(packed_refs), _metadata(packed_refs)),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }
    repository_before = close_pack._repository_metadata(repo)
    capsys.readouterr()

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    assert (
        capsys.readouterr().err
        == "EPIC_CLOSE_PACK_ERROR:GIT_CONTROL_STATE_UNAVAILABLE\n"
    )
    assert repository_before == close_pack._repository_metadata(repo)
    assert protected_before == {
        packed_refs: (_read_noatime(packed_refs), _metadata(packed_refs)),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }


def test_annotated_tag_target_with_wrong_object_id_width_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    algorithm = _git(repo, "rev-parse", "--show-object-format")
    assert algorithm == "sha1"
    tag_payload = (
        b"object "
        + b"0" * 64
        + b"\ntype commit\ntag wrong-width\n"
        + b"tagger Close Pack Test <close-pack@example.invalid> 0 +0000\n\n"
        + b"wrong object-id width\n"
    )
    tag_oid = close_pack._hash_git_object("tag", tag_payload, algorithm)
    raw_tag = f"tag {len(tag_payload)}\0".encode("ascii") + tag_payload
    object_path = repo / ".git/objects" / tag_oid[:2] / tag_oid[2:]
    object_path.parent.mkdir(parents=True, exist_ok=True)
    object_path.write_bytes(zlib.compress(raw_tag))
    head_path = repo / ".git/HEAD"
    head_path.write_text(f"{tag_oid}\n", encoding="ascii")
    index_path = repo / ".git/index"
    protected_before = {
        head_path: (_read_noatime(head_path), _metadata(head_path)),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }
    capsys.readouterr()

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    assert (
        capsys.readouterr().err
        == "EPIC_CLOSE_PACK_ERROR:GIT_OBJECT_FORMAT_MISMATCH\n"
    )
    assert protected_before == {
        head_path: (_read_noatime(head_path), _metadata(head_path)),
        index_path: (_read_noatime(index_path), _metadata(index_path)),
    }


def test_intent_to_add_index_residue_fails_clean_tree_posture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _init_repo(tmp_path)
    ghost = repo / "ghost"
    ghost.write_text("intent to add\n", encoding="utf-8")
    _git(repo, "add", "-N", "ghost")
    ghost.unlink()

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert not (repo / REPORT_REL).exists()
    assert not (repo / MANIFEST_REL).exists()


def test_checksum_valid_mandatory_index_extension_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    _generate_and_commit(repo, monkeypatch)
    index_path = repo / ".git/index"
    index_before = _append_checksum_valid_index_extension(repo, b"abcd")
    index_metadata_before = _metadata(index_path)

    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    captured = capsys.readouterr()
    assert "EPIC_CLOSE_PACK_ERROR:GIT_CLEAN_STATE_UNAVAILABLE" in captured.err
    assert _read_noatime(index_path) == index_before
    assert _metadata(index_path) == index_metadata_before


def test_linked_worktree_lifecycle_reaches_clean_exact_head(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary = _init_repo(tmp_path / "primary")
    linked = tmp_path / "linked"
    _git(primary, "worktree", "add", "--detach", str(linked), "HEAD")

    assert _run(linked, monkeypatch, "--source", SOURCE_REL, "--write") == 0
    _git(linked, "add", REPORT_REL, MANIFEST_REL)
    _git(linked, "commit", "-m", "commit linked-worktree candidate")
    exact_head = _git(linked, "rev-parse", "HEAD")
    assert _run(linked, monkeypatch, "--source", SOURCE_REL, "--check") == 0
    assert _git(linked, "rev-parse", "HEAD") == exact_head
    assert _git(linked, "status", "--porcelain=v1", "--untracked-files=all") == ""


@pytest.mark.skipif(
    os.name != "posix" or not getattr(os, "O_PATH", 0),
    reason="requires POSIX O_PATH traversal",
)
def test_linked_marker_traversal_uses_o_path_through_execute_only_ancestor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ancestor = tmp_path / "execute-only-ancestor"
    ancestor.mkdir()
    primary = _init_repo(ancestor / "primary")
    linked = ancestor / "linked"
    _git(primary, "worktree", "add", "--detach", str(linked), "HEAD")
    _generate_and_commit(linked, monkeypatch)
    git_dir = Path(_git(linked, "rev-parse", "--absolute-git-dir"))
    git_dir_metadata = git_dir.lstat()
    original_open = os.open
    observed_flags: list[int] = []
    required_flags = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW
    if getattr(os, "O_CLOEXEC", 0):
        required_flags |= os.O_CLOEXEC

    def observe_open(
        path: str | bytes | int,
        flags: int,
        mode: int = 0o777,
        *,
        dir_fd: int | None = None,
    ) -> int:
        if (
            not isinstance(path, int)
            and os.fsdecode(path) == ancestor.name
            and flags & os.O_PATH
        ):
            observed_flags.append(flags)
        return original_open(path, flags, mode, dir_fd=dir_fd)

    ancestor.chmod(0o111)
    monkeypatch.setattr(close_pack.os, "open", observe_open)
    try:
        resolved, identity = close_pack._path_without_symlink_components(
            git_dir,
            final_directory=True,
            code="GIT_CONTEXT_INVALID",
        )
    finally:
        ancestor.chmod(0o755)
    assert resolved == git_dir
    assert identity == (git_dir_metadata.st_dev, git_dir_metadata.st_ino)
    assert observed_flags
    assert all(flags & required_flags == required_flags for flags in observed_flags)
    monkeypatch.setattr(close_pack.os, "open", original_open)
    assert _run(linked, monkeypatch, "--source", SOURCE_REL, "--check") == 0


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX symlink atime semantics")
@pytest.mark.parametrize("marker_kind", ("gitdir", "commondir"))
def test_linked_worktree_marker_intermediate_symlink_fails_without_atime_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    marker_kind: str,
) -> None:
    primary = _init_repo(tmp_path / "primary")
    linked = tmp_path / "linked"
    _git(primary, "worktree", "add", "--detach", str(linked), "HEAD")
    _generate_and_commit(linked, monkeypatch)
    git_dir = Path(_git(linked, "rev-parse", "--absolute-git-dir"))

    if marker_kind == "gitdir":
        alias = tmp_path / "gitdir-alias"
        alias.symlink_to(git_dir.parent, target_is_directory=True)
        marker = linked / ".git"
        tampered_marker = f"gitdir: {alias / git_dir.name}\n".encode()
    else:
        alias = git_dir / "common-alias"
        alias.symlink_to(primary, target_is_directory=True)
        marker = git_dir / "commondir"
        tampered_marker = b"common-alias/.git\n"

    original_marker = _read_noatime(marker)
    marker.write_bytes(tampered_marker)
    stale_atime_ns = 946_684_800_000_000_000
    alias_metadata = alias.lstat()
    os.utime(
        alias,
        ns=(stale_atime_ns, alias_metadata.st_mtime_ns),
        follow_symlinks=False,
    )
    index_path = git_dir / "index"
    index_before = (_read_noatime(index_path), _metadata(index_path))
    marker_before = (_read_noatime(marker), _metadata(marker))
    outputs_before = {
        REPORT_REL: _read_noatime(linked / REPORT_REL),
        MANIFEST_REL: _read_noatime(linked / MANIFEST_REL),
    }
    capsys.readouterr()

    try:
        assert _run(linked, monkeypatch, "--source", SOURCE_REL, "--check") == 1
        assert capsys.readouterr().err.startswith(
            "EPIC_CLOSE_PACK_ERROR:GIT_CONTEXT_"
        )
        assert alias.lstat().st_atime_ns == stale_atime_ns
        assert marker_before == (_read_noatime(marker), _metadata(marker))
        assert index_before == (_read_noatime(index_path), _metadata(index_path))
        assert outputs_before == {
            REPORT_REL: _read_noatime(linked / REPORT_REL),
            MANIFEST_REL: _read_noatime(linked / MANIFEST_REL),
        }
    finally:
        marker.write_bytes(original_marker)
    assert _git(linked, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_linked_worktree_git_marker_redirection_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary = _init_repo(tmp_path / "primary")
    linked = tmp_path / "linked"
    decoy = tmp_path / "decoy"
    _git(primary, "worktree", "add", "--detach", str(linked), "HEAD")
    _git(primary, "worktree", "add", "--detach", str(decoy), "HEAD")
    marker = linked / ".git"
    original_marker = marker.read_bytes()
    decoy_marker = (decoy / ".git").read_bytes()
    original_render = close_pack._render_candidate
    calls = 0

    def redirect_after_first_render(
        model: close_pack.CandidateModel,
    ) -> dict[str, bytes]:
        nonlocal calls
        calls += 1
        rendered = original_render(model)
        if calls == 1:
            marker.write_bytes(decoy_marker)
        return rendered

    monkeypatch.setattr(close_pack, "_render_candidate", redirect_after_first_render)
    try:
        assert _run(linked, monkeypatch, "--source", SOURCE_REL, "--write") == 1
        assert not (linked / REPORT_REL).exists()
        assert not (linked / MANIFEST_REL).exists()
        assert not list((linked / "audit").glob(".*.epic-close-pack.*"))
    finally:
        marker.write_bytes(original_marker)
    assert _git(linked, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_linked_worktree_gitdir_backlink_retargeting_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    primary = _init_repo(tmp_path / "primary")
    linked = tmp_path / "linked"
    _git(primary, "worktree", "add", "--detach", str(linked), "HEAD")
    _generate_and_commit(linked, monkeypatch)
    git_dir = Path(_git(linked, "rev-parse", "--absolute-git-dir"))
    backlink = git_dir / "gitdir"
    original_backlink = backlink.read_bytes()
    index_path = git_dir / "index"
    index_before = _read_noatime(index_path)
    outputs_before = {
        REPORT_REL: _read_noatime(linked / REPORT_REL),
        MANIFEST_REL: _read_noatime(linked / MANIFEST_REL),
    }
    original_render = close_pack._render_candidate
    calls = 0

    def retarget_after_first_render(
        model: close_pack.CandidateModel,
    ) -> dict[str, bytes]:
        nonlocal calls
        calls += 1
        rendered = original_render(model)
        if calls == 1:
            backlink.write_text(f"{primary / '.git'}\n", encoding="utf-8")
        return rendered

    monkeypatch.setattr(close_pack, "_render_candidate", retarget_after_first_render)
    try:
        assert _run(linked, monkeypatch, "--source", SOURCE_REL, "--check") == 1
        captured = capsys.readouterr()
        assert "EPIC_CLOSE_PACK_ERROR:GIT_CONTEXT_CHANGED" in captured.err
        assert outputs_before == {
            REPORT_REL: _read_noatime(linked / REPORT_REL),
            MANIFEST_REL: _read_noatime(linked / MANIFEST_REL),
        }
        assert _read_noatime(index_path) == index_before
        assert not list((linked / "audit").glob(".*.epic-close-pack.*"))
    finally:
        backlink.write_bytes(original_backlink)
    assert _git(linked, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_linked_worktree_common_dir_retargeting_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary = _init_repo(tmp_path / "primary")
    decoy = _init_repo(tmp_path / "decoy-primary")
    linked = tmp_path / "linked"
    _git(primary, "worktree", "add", "--detach", str(linked), "HEAD")
    git_dir = Path(_git(linked, "rev-parse", "--absolute-git-dir"))
    commondir = git_dir / "commondir"
    original_commondir = commondir.read_bytes()
    original_render = close_pack._render_candidate
    calls = 0

    def retarget_after_first_render(
        model: close_pack.CandidateModel,
    ) -> dict[str, bytes]:
        nonlocal calls
        calls += 1
        rendered = original_render(model)
        if calls == 1:
            commondir.write_text(f"{decoy / '.git'}\n", encoding="utf-8")
        return rendered

    monkeypatch.setattr(close_pack, "_render_candidate", retarget_after_first_render)
    try:
        assert _run(linked, monkeypatch, "--source", SOURCE_REL, "--write") == 1
        assert not (linked / REPORT_REL).exists()
        assert not (linked / MANIFEST_REL).exists()
        assert not list((linked / "audit").glob(".*.epic-close-pack.*"))
    finally:
        commondir.write_bytes(original_commondir)
    assert _git(linked, "status", "--porcelain=v1", "--untracked-files=all") == ""


# --- close_candidate_source.v2 (HDE-CRD-0002 S21; IF-3) ---------------------
#
# Every v2 fixture is built here in the test's own repository. No test reads a planning document
# under docs/ephemeral/ or a PF tool input of this checkout: planning documents exist only while
# a change is planned, and PF-Canon versions change at any time (HDE Build Notes; HDE-CRD-0003
# S17).

# HDE-CRD-0002 Specification v1.1 requirement rows (ID, scope, acceptance intent), held as
# fixture text: their wording exercises the feedback-dependency refusal.
CRD_0002_REQUIREMENTS: tuple[tuple[str, str, str], ...] = (
    ('S01', 'Package every release member with the distribution', 'A regular wheel install admits the complete release outside a source checkout'),
    ('S02', 'Unknown non-compat paths on the production app return the governed not-found envelope', 'Every 404 from the production app is the governed `ERR_NOT_FOUND` envelope with `no-store`, never Flask HTML'),
    ('S03', 'Bring every test file into a CI lane or retire it with a recorded reason', 'No test file runs in no CI lane; each retirement has a recorded reason; recorded failures and collection errors are fixed or retired with their files'),
    ('S04', 'Unregistered `tools/qa/` sources get the same fail-closed treatment as `tools/bodygraph/`', 'An unregistered `tools/qa/` source, `.sh` and `.sql` included, cannot pass classification without an owner test'),
    ('S05', "Align the CI workflow's documentation skip list with the classifier's documentation prefixes", 'A PR touching only classifier documentation prefixes starts no CI run'),
    ('S06', "Make the attestation builder's wheel stage work under Debian-patched setuptools", 'The release attestation builds under Debian-patched setuptools'),
    ('S07', 'Correct the showcompat help summary', "`hdctl --help` describes showcompat's actual `magic10_compat_result.v1` output"),
    ('S08', 'Apply `aux-preview --band` when the band comes from the pair file', 'The band flag takes effect for pair-file input'),
    ('S09', 'Repair or retire the dev Reader harness and the references to it', 'The harness imports and runs, or it is retired and `VERIFY.sh` and `docs/acceptance/reader_a7_crib.md` no longer reference it'),
    ('S10', 'Gate dev `GET /reader` on an explicit environment', 'The dev route is served only when `APP_ENV` is explicitly `dev`, `test` or `local`; unset or any other value refuses'),
    ('S11', 'Make the engine-core evidence currency test check release identity', 'The test fails when `release_id` drifts'),
    ('S12', 'Correct provenance labels on current-release captures in the Machine Mirror', 'Current-release captures carry current-release labels'),
    ('S13', "Remove the closure admission probe's dependence on the ambient installed package", "The probe's result depends only on the isolated closure's own sources"),
    ('S14', 'Implement the production vendor override as CLI/API/Vendor Ref §7.1.11a to §7.1.11f state it', '`--allow-prod-vendor` behaves as §7.1.11 specifies, including environment classification, rails, evaluation order, error carrier, authorized initiator and audit; closed rails still refuse first, and public Reader or Aux traffic never reaches the vendor'),
    ('S15', 'Reconcile the endpoint catalog with the routes the service registers', 'Every registered route has a catalog entry, or the route is removed; the audit mirror is produced by its owner'),
    ('S16', 'Add `GEO_API_KEY` to the environment template', '`.env.example` has a `GEO_API_KEY` entry'),
    ('S17', 'Correct the readiness and port statements in `docs/ADAPTER_009.md`', 'The readiness rules describe what `/internal/readyz` does, and the port statements are current'),
    ('S18', "Correct `docs/ADAPTER_009.md`'s GET-with-body code and `ARCHITECTURE.md`'s stale statements", 'The documents say `invalid_json` for a compat GET with a body (observed by the Lead Developer in `engine/http/compat_handler.py` at `2aed56f1`) and state the current emitter return type and route mounts'),
    ('S19', 'One code security review of what #467, #492, #501 and #508 merged, read on `main`', 'The review is recorded; each confirmed finding is fixed within this CRD or routed to an owner with a reason'),
    ('S20', 'One read-only pre-push and pre-plan check with its own test', 'One read-only command reports CI lanes and release membership for given paths, the current Build Notes path and hash, the uncovered-test sweep run in a throwaway copy, and a `ci.yml` replay in a throwaway worktree, writing nothing to the repository'),
    ('S21', 'A governed, feedback-free close-pack writer for Epic and CRD identities, and an admitted home for close-workflow run evidence', "The writer produces a canon-conforming close report and manifest from tracked inputs for an Epic or a CRD; close-workflow run evidence has a home, inside an existing evidence family or in one S21's ADR admits, that does not reopen an approved QA manifest; the accompanying ADR is approved"),
    ('S22', "Extend the canonical evidence-index updater's CRD admission to HDE-CRD-0002's QA root", 'Before HDE-CRD-0002 enters QA, the canonical updater publishes and validates Index and Mirror entries for artifacts under `audit/qa/hde-crd-0002/`, and existing Epic and HDE-CRD-0001 inputs still publish and validate'),
)
CRD_SOURCE_REL = "audit/HDE-CRD-0002_close_candidate_source.json"
CRD_REPORT_REL = "audit/HDE-CRD-0002_close_report.md"
CRD_MANIFEST_REL = "audit/HDE-CRD-0002_MANIFEST.json"
V2_NONCLAIMS = sorted(close_pack.NONCLAIM_TEXT_V2)

# PF-Canon file names in every naming convention the canon has used, as fixtures; the two
# registers carry the headings a drain target names, every other file a placeholder line.
PF_FIXTURE_NAMES: tuple[str, ...] = (
    "PF-Invocation.md",
    "PF-Reference-Glow Story.md",
    "PF01-Canon-HDE-Math-Spec-v1.3.8.md",
    "PF02-Canon-HDE-Architecture-v2.4.7.md",
    "PF03-Reference-Technical-Writing-Best-Practices-v1.8.8.md",
    "PF04-Canon-HDE-Governance-v2.8.8.md",
    "PF05-Canon-HDE-CLI-API-Vendor-Ref-v2.5.4.md",
    "PF06-Canon-Change-Process-Guide-v2.5.5.md",
    "PF07-Canon-Glow-Infrastructure-v2.3.4.md",
    "PF08-Reference-Human Design System.md",
    "PF09.1-Canon-HDE-Build-Checklist-Calcination-v1.1.7.md",
    "PF09.5-Canon-HDE-Build-Checklist-Fermentation-v1.6.1.md",
    "PF10-HDE-Build-Notes-v13.9.md",
    "PF11-Reference-The Rave I Ching.md",
    "PF12-Canon-HDE-Schemas-and-Artifacts-v2.9.7.md",
    "PF13- Reference-Glow-Development-Philosophy v1.md",
    "PF14-Canon-HDE-Mechanics-Guide-v3.5.9.md",
    "PF15 HDE Copy Tonality Guide v1.2.0.md",
    "PF16-Canon-HD Engine Epics Map v2.3.8.md",
    "PF17-Canon-HDE-Narratives-Guide-v1.5.4.md",
    "PF18-Reference-HDE-Narrative Deliverables v0.7.md",
    "PF19-Canon-Glow-QA-Guide-v3.0.7.md",
    "PF20-Reference-HDE-Phased-Epicsv1.9.6.md",
    "PF21-Reference-7 Phases of Alchemical Engineering.md",
    "PF27-Canon-Plan-Templates-v2.0.6.md",
    "PF30.1-Canon-HDE-CRD-Records-v0.9.2.md",
)
CRD_REGISTER_TITLE = "HDE CRD Records"
CRD_REGISTER_NAME = "PF30.1-Canon-HDE-CRD-Records-v0.9.2.md"
CRD_REGISTER_REL = "tools/pf_tool_inputs/documents/PF30.1.md"
CRD_REGISTER_HEADING = "**4.2 Material update**"
EPIC_REGISTER_TITLE = "HDE Build Checklist Fermentation"
EPIC_REGISTER_NAME = "PF09.5-Canon-HDE-Build-Checklist-Fermentation-v1.6.1.md"
EPIC_REGISTER_REL = "tools/pf_tool_inputs/documents/PF09.5.md"
EPIC_REGISTER_HEADING = "**Subtask HDE-FERM001.3 — Observability & log posture (SAFE rails)**"


def _ledger_paths(change_id: str) -> dict[str, str]:
    directory = change_id.lower()
    return {
        "doc_deltas": f"audit/docdeltas/{directory}_doc_deltas.md",
        "drain_targets": f"audit/docdeltas/{directory}_drain_targets.md",
        "qa_step_logs_manifest": f"audit/qa/{directory}/qa_step_logs_manifest.json",
    }


def _rca_rel(change_id: str) -> str:
    return close_pack._derived_paths_v2(change_id)[0].removesuffix("_close_report.md") + "_QA_RCA.md"


def _register(change_id: str) -> tuple[str, str]:
    return (CRD_REGISTER_TITLE, CRD_REGISTER_HEADING) if "CRD" in change_id else (EPIC_REGISTER_TITLE, EPIC_REGISTER_HEADING)


def _requirement_rows(change_id: str) -> list[tuple[str, str, str]]:
    """HDE-CRD-0002's real rows; an Epic gets the same texts under its own K-REQ IDs."""
    if "CRD" in change_id:
        return list(CRD_0002_REQUIREMENTS)
    number = change_id[-3:]
    return [
        (f"K{number}-REQ-{index:03d}", scope, intent)
        for index, (_, scope, intent) in enumerate(CRD_0002_REQUIREMENTS, start=1)
    ]


def _planning_records(change_id: str) -> dict[str, str]:
    return {
        "specification": f"{change_id} Specification v1.1, approved",
        "implementation_plan": f"{change_id} Implementation Plan v1.1",
        "qa_plan": f"{change_id} QA Plan v1.0",
        "qa_report": f"{change_id} final QA Report v1.0",
    }


def _write_pf_fixtures(repo: Path, *, renamed: dict[str, str] | None = None) -> None:
    # The fixture names as a PF tool-input manifest, with the two registers vendored (HDE-CRD-0003 S17).
    registers = {
        CRD_REGISTER_NAME: f"# {CRD_REGISTER_TITLE}\n\n### 0.1 Header\n\n#### {CRD_REGISTER_HEADING}\n",
        EPIC_REGISTER_NAME: f"# {EPIC_REGISTER_TITLE}\n\n### 0.1 Header\n\n#### {EPIC_REGISTER_HEADING}\n",
    }
    documents = []
    for name in PF_FIXTURE_NAMES:
        data = registers.get(name, "PF title placeholder.\n").encode("utf-8")
        documents.append(((renamed or {}).get(name, name), data, git_blob_id(data)))
    write_input_set(repo, "0" * 40, documents, vendored_ids={"PF30.1", "PF09.5"})


def _primary_rel(change_id: str, check: str = "qa-01-setup") -> str:
    return f"audit/qa/{change_id.lower()}/checks/{check}/primary.log"


def _primary_header(
    status: str, check: str = "qa-01-setup", change_id: str = "HDE-CRD-0002"
) -> dict[str, object]:
    # A complete PF27 v2 header, as the canonical QA harness writes it.
    return {
        "captured_env": {"ALLOW_NETWORK": "0", "LANG": "C", "LC_ALL": "C", "SAFE_MODE": "1", "TZ": "UTC"},
        "check_id": check,
        "check_name": check,
        "claimed_tokens": [],
        "command": [["python", "-m", "pytest", "-q", "tests/qa"]],
        "command_provenance": "Executed by the canonical QA harness",
        "evidence_artifacts": [_primary_rel(change_id, check)],
        "exit_code": 0 if status == "PASS" else 1,
        "intended_tokens": [],
        "pf_refs": ["PF19-Canon-Glow-QA-Guide", "PF27-Canon-Plan-Templates"],
        "schema_version": "pf27.step_log_header.v2",
        "status": status,
        "status_reason": "" if status == "PASS" else "The check's command exited 1.",
        "timestamp_utc": "2026-10-21T00:00:00Z",
    }


def _primary_text(
    status: str,
    check: str = "qa-01-setup",
    schema: str = "pf27.step_log_header.v2",
    change_id: str = "HDE-CRD-0002",
) -> str:
    header = {**_primary_header(status, check, change_id), "schema_version": schema}
    return json.dumps(header, sort_keys=True, separators=(",", ":")) + "\n# Actual operator result\n"


def _qa_ledger_text(change_id: str, status: str) -> str:
    directory = change_id.lower()
    check = "qa-01-setup"
    entry = {"check_id": check, "log_path": f"audit/qa/{directory}/checks/{check}/primary.log", "status": status}
    return json.dumps({check: entry}, sort_keys=True, separators=(",", ":")) + "\n"


def _v2_source(change_id: str = "HDE-CRD-0002") -> dict[str, object]:
    ledgers = _ledger_paths(change_id)
    report, manifest = close_pack._derived_paths_v2(change_id)
    pointers = sorted(ledgers.values())
    if "CRD" in change_id:
        pointers.append(f"audit/qa/{change_id.lower()}/close/")
    requirement_ids = [requirement_id for requirement_id, _, _ in _requirement_rows(change_id)]
    return {
        "schema_version": "close_candidate_source.v2",
        "change_id": change_id,
        "planning_records": _planning_records(change_id),
        # The plan's one check maps every requirement (PO-35-21).
        "requirement_ids": list(requirement_ids),
        "qa_checks": [{"check_id": "qa-01-setup", "criteria": list(requirement_ids)}],
        "qa_verdict": "PASS",
        "evidence_inputs": [
            {"binding": "doc_deltas", "path": ledgers["doc_deltas"]},
            {"binding": "drain_targets", "path": ledgers["drain_targets"]},
            {"binding": "qa_manifest", "path": ledgers["qa_step_logs_manifest"]},
            {"binding": "qa_report", "path": "evidence/qa_report.md"},
            {"binding": "qa_primary", "path": _primary_rel(change_id)},
            {"binding": "qa_rca", "path": _rca_rel(change_id)},
        ],
        "acceptance": [
            {
                "criterion_id": requirement_id,
                "evidence_bindings": ["qa_manifest", "qa_primary"],
                "result": "MET",
                "limitation": "None",
            }
            for requirement_id in requirement_ids
        ],
        "deliverables": ["The close-pack writer accepts Epic and CRD identities."],
        "allocation": [{"slice": "WU-PR-07", "deliverable": "The close-pack writer accepts Epic and CRD identities."}],
        "reuse_boundary": [],
        "deferrals": [
            {"id": "DEF-1", "adr_status": "Deferred", "rationale": "Drains with the close-pack ADR."},
            {"id": "DEF-2", "drain_target": {"register": _register(change_id)[0], "heading": _register(change_id)[1]}},
        ],
        "later_drain_statements": [
            {
                "canon_homes": ["Change Process Guide"],
                "locators": ["3.5.2.1 Close-pack files"],
                "current_posture": "Names the Epic filename prefix only.",
                "action": "No status change recommended",
                "readiness": "Supportable from repo evidence",
                "evidence_bindings": ["qa_report"],
                "evidence_records": [],
                "close_expectation": "after a separate canon-only drain step",
            }
        ],
        "tracked_issues": [{"id": "TI-002", "adr_status": "Deferred with drain targets"}],
        "adr_block": {
            "decisions": [
                {
                    "label": "Close-pack writer for Epic and CRD identities",
                    "statement": "One writer serves both change kinds through a second source schema.",
                    "decision_point": "How a CRD close report is written from tracked inputs.",
                    "options_considered": ["Extend the generic writer.", "Add a separate writer."],
                    "bounding_canon": ["Change Process Guide", "HDE Schemas & Artifacts"],
                    "final_decision": "Extend the generic writer.",
                    "scope": "canonical",
                    "doc_delta_targets": ["Change Process Guide"],
                }
            ]
        },
        "closure_decision": {"decision": "SATISFIED", "posture": "review_trace_only"},
        "follow_ups": [],
        "superseded": [],
        "pointers": pointers,
        "qa_rca": {"binding": "qa_rca"},
        "key_outputs": {"close_report": report, "close_manifest": manifest, **ledgers},
        "nonclaims": list(V2_NONCLAIMS),
    }


def _init_v2_repo(tmp_path: Path, source: dict[str, object] | None = None) -> tuple[Path, str]:
    source = source or _v2_source()
    change_id = str(source["change_id"])
    repo = tmp_path / "repo"
    # The decision record and the v2 schema are the governance documents a v2 pack binds
    # at its governance commit (HDE-CRD-0003 S15).
    for rel in (close_pack.SCHEMA_REL, close_pack.SCHEMA_V2_REL, close_pack.GOVERNANCE_DECISION_RECORD_REL):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, repo / rel)
    # PF titles and register headings resolve against these fixtures at write time (PO-35-16, -17).
    _write_pf_fixtures(repo)
    files = {
        _rca_rel(change_id): "# QA RCA\n\nRoot causes recorded.\n",
        "evidence/qa_report.md": "# QA report\n\nFinal verdict recorded.\n",
        **{rel: "Doc Deltas: None\n" for key, rel in _ledger_paths(change_id).items() if key == "doc_deltas"},
        _ledger_paths(change_id)["drain_targets"]: "# Drain targets\n\n- DEF-1: close-pack canon\n- DEF-2: close-pack canon\n- TI-002: close-pack canon\n",
        _ledger_paths(change_id)["qa_step_logs_manifest"]: _qa_ledger_text(change_id, "PASS"),
        _primary_rel(change_id): _primary_text("PASS", change_id=change_id),
    }
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    source_rel = f"audit/{close_pack._derived_paths_v2(change_id)[0].split('/')[1].split('_close')[0]}_close_candidate_source.json"
    _write_json(repo / source_rel, source)
    _git(repo, "init")
    _git(repo, "config", "maintenance.auto", "false")
    _git(repo, "config", "gc.auto", "0")
    _git(repo, "config", "user.email", "close-pack@example.invalid")
    _git(repo, "config", "user.name", "Close Pack Test")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "tracked v2 candidate inputs")
    return repo, source_rel


def _run_v2_write(repo: Path, monkeypatch: pytest.MonkeyPatch, source_rel: str) -> int:
    """A v2 write binds its governance documents at the fixture's input commit (HDE-CRD-0003 S15)."""
    head = _git(repo, "rev-parse", "HEAD")
    return _run(repo, monkeypatch, "--source", source_rel, "--write", "--governance-commit", head)


def _commit_all(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", message)
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def _error(capsys: pytest.CaptureFixture[str]) -> str:
    return capsys.readouterr().err.strip()


def test_v2_schema_is_closed_and_shares_the_v1_feedback_refusal() -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_V2_REL).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    assert schema["$id"] == close_pack.SCHEMA_V2_REL
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])
    assert schema["$defs"]["feedback_dependency"]["pattern"] == close_pack.FEEDBACK_DEPENDENCY_PATTERN
    assert schema["properties"]["nonclaims"]["items"]["enum"] == V2_NONCLAIMS
    assert Draft202012Validator(schema).is_valid(_v2_source())
    assert Draft202012Validator(schema).is_valid(_v2_source("HDE-EPIC041"))


def test_v2_crd_dry_run_writes_complete_close_pack_and_check_is_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, source_rel = _init_v2_repo(tmp_path)
    input_commit = _git(repo, "rev-parse", "HEAD")
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    report = (repo / CRD_REPORT_REL).read_text(encoding="utf-8")
    manifest = json.loads((repo / CRD_MANIFEST_REL).read_text(encoding="utf-8"))
    governance_bytes = {
        rel: (repo / rel).read_bytes()
        for rel in (close_pack.GOVERNANCE_DECISION_RECORD_REL, close_pack.SCHEMA_V2_REL)
    }
    assert manifest["governance"] == {
        "commit": input_commit,
        "decision_record": {
            "path": close_pack.GOVERNANCE_DECISION_RECORD_REL,
            "sha256": hashlib.sha256(governance_bytes[close_pack.GOVERNANCE_DECISION_RECORD_REL]).hexdigest(),
            "size_bytes": len(governance_bytes[close_pack.GOVERNANCE_DECISION_RECORD_REL]),
        },
        "source_schema": {
            "path": close_pack.SCHEMA_V2_REL,
            "sha256": hashlib.sha256(governance_bytes[close_pack.SCHEMA_V2_REL]).hexdigest(),
            "size_bytes": len(governance_bytes[close_pack.SCHEMA_V2_REL]),
        },
    }
    assert manifest["inputs"]["schema"] == manifest["governance"]["source_schema"]
    headings = [line[3:] for line in report.splitlines() if line.startswith("## ")]
    assert headings == [
        "QA Rails — Open/Close (Final PR)",
        "Acceptance and evidence pointers",
        "Exact-source acceptance",
        "Coverage versus the QA plan",
        "Delivered scope",
        "PR-to-deliverable allocation",
        "Reuse boundary",
        "Deferrals",
        "Later-drain PF-canon update statements",
        "Tracked-issue closeout mapping",
        "ADR block",
        "Follow-ups",
        "Superseded artifacts",
        "QA RCA and Doc Delta summary",
        "Key outputs",
        "Close-pack verification",
        "Source bindings",
        "Explicit nonclaims",
    ]
    for pointer in _v2_source()["pointers"]:
        assert f"- `{pointer}`" in report
    assert "- Closure decision: SATISFIED" in report
    assert "- Decision posture: review-trace-only" in report
    for requirement_id, _, _ in CRD_0002_REQUIREMENTS:
        assert f"- `{requirement_id}`: MET; evidence" in report
    assert "- `DEF-1`: ADR status Deferred; rationale:" in report
    assert "Supported later-drain action: `No status change recommended`" in report
    # The planning facts are recorded in the close pack itself; no input is a planning document
    # or a PF-Canon file (HDE Build Notes).
    assert "Requirement source: HDE-CRD-0002 Specification v1.1, approved. Each criterion is one of" in report
    assert "Implementation plan: HDE-CRD-0002 Implementation Plan v1.1." in report
    assert "- `DEF-2`: drain target register HDE CRD Records, section **4.2 Material update**" in report
    assert set(manifest["inputs"]) == {"candidate_source", "evidence", "qa_primaries", "schema"}
    inputs = [
        manifest["inputs"]["candidate_source"]["path"],
        manifest["inputs"]["schema"]["path"],
        *(item["path"] for item in manifest["inputs"]["evidence"]),
        *(item["path"] for item in manifest["inputs"]["qa_primaries"]),
    ]
    assert [path for path in inputs if path.startswith(("docs/ephemeral/", "docs/pfcanon/", "tools/pf_tool_inputs/"))] == []
    assert "docs/ephemeral" not in report and "docs/pfcanon" not in report and "tools/pf_tool_inputs" not in report
    assert manifest["schema_version"] == "close_candidate_manifest.v2"
    assert manifest["change_id"] == "HDE-CRD-0002"
    assert isinstance(manifest["key_outputs"], dict)
    assert all(isinstance(value, str) for value in manifest["key_outputs"].values())
    assert manifest["key_outputs"]["close_report"] == CRD_REPORT_REL
    assert manifest["outputs"]["close_report"]["sha256"] == hashlib.sha256(
        (repo / CRD_REPORT_REL).read_bytes()
    ).hexdigest()
    _commit_all(repo, "commit v2 close pack")
    before = {rel: (repo / rel).read_bytes() for rel in (CRD_REPORT_REL, CRD_MANIFEST_REL)}
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0
    assert {rel: (repo / rel).read_bytes() for rel in before} == before
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all", "--ignored") == ""


def test_v2_epic_dry_run_uses_the_epic_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, source_rel = _init_v2_repo(tmp_path, _v2_source("HDE-EPIC041"))
    assert source_rel == "audit/EPIC-041_close_candidate_source.json"
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    report = (repo / "audit/EPIC-041_close_report.md").read_text(encoding="utf-8")
    assert report.startswith("# HDE-EPIC041 Close Report\n")
    assert "## QA Rails — Open/Close (Final PR)" in report
    assert "- `audit/qa/hde-epic041/qa_step_logs_manifest.json`" in report
    _commit_all(repo, "commit epic v2 close pack")
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0


def test_real_requirement_text_trips_the_refusal_so_v2_binds_it_by_reference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tripped = {
        requirement_id
        for requirement_id, scope, intent in CRD_0002_REQUIREMENTS
        if close_pack.FEEDBACK_DEPENDENCY_RE.search(scope)
        or close_pack.FEEDBACK_DEPENDENCY_RE.search(intent)
    }
    assert tripped == {"S06", "S11"}
    source = _v2_source()
    source["acceptance"][5]["limitation"] = CRD_0002_REQUIREMENTS[5][2]  # S06 intent copied
    repo, source_rel = _init_v2_repo(tmp_path, source)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert "SOURCE_SCHEMA_INVALID" in _error(capsys)
    assert not (repo / CRD_REPORT_REL).exists()


@pytest.mark.parametrize(
    "value",
    (
        "run ID 39345008218",
        "the hosted run result",
        "receipt from the workflow",
        "release attestation",
        "commit SHA of the close",
        "later commits absorb it",
    ),
)
@pytest.mark.parametrize("field", ("deliverable", "limitation", "follow_up", "rca", "posture_text"))
def test_v2_refuses_feedback_identities_in_every_free_text_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str, value: str
) -> None:
    source = _v2_source()
    if field == "deliverable":
        source["deliverables"].append(value)
    elif field == "limitation":
        source["acceptance"][0]["limitation"] = value
    elif field == "follow_up":
        source["closure_decision"]["decision"] = "NOT SATISFIED"
        source["follow_ups"] = [value]
    elif field == "rca":
        source["qa_rca"] = {"summary_lines": [value]}
    else:
        source["later_drain_statements"][0]["current_posture"] = value
    schema = json.loads((ROOT / close_pack.SCHEMA_V2_REL).read_text(encoding="utf-8"))
    assert not Draft202012Validator(schema).is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="FEEDBACK_DEPENDENCY_PROHIBITED"):
        close_pack._require_feedback_free_values_v2(
            close_pack._causal_strings_v2(source), CRD_SOURCE_REL, "0" * 40
        )


def test_v2_refuses_the_head_identity_like_v1() -> None:
    head = "1" * 40
    with pytest.raises(close_pack.ClosePackError, match="FEEDBACK_DEPENDENCY_PROHIBITED"):
        close_pack._require_feedback_free_values_v2([f"Built on {head}."], CRD_SOURCE_REL, head)
    close_pack._require_feedback_free_values_v2(["Built on the tracked plan."], CRD_SOURCE_REL, head)


@pytest.mark.parametrize(
    "path",
    (
        "docs/evidence/INDEX.json",
        "docs/evidence/INDEX.sha256",
        "artifacts/evidence_index.jsonl",
        "artifacts/evidence_index.jsonl.sha256",
        "audit/gates/topology/orientation_demo.txt",
        "evidence/qa_report.md.path_proof.txt",
        "audit/qa/hde-crd-0002/close/close-pack-check/primary.log",
    ),
)
def test_v2_refuses_updater_outputs_and_the_close_run_family_as_causal_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], path: str
) -> None:
    source = _v2_source()
    source["evidence_inputs"].append({"binding": "prohibited", "path": path})
    repo, source_rel = _init_v2_repo(tmp_path, source)
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text("tracked\n", encoding="utf-8")
    _commit_all(repo, "track a prohibited input")
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:CAUSAL_INPUT_PROHIBITED"
    assert not (repo / CRD_REPORT_REL).exists()


# HDE-CRD-0002's approved QA plan maps S06 only to check qa-03-attestation-debian, whose primary
# path holds a word the feedback-dependency refusal rejects (close-tooling defect B-4).
B4_CHECK = "qa-03-attestation-debian"


@pytest.mark.parametrize(
    ("case", "code"),
    (
        ("recorded_primary", None),
        ("unrecorded_primary", "FEEDBACK_DEPENDENCY_PROHIBITED"),
        ("another_changes_primary", "FEEDBACK_DEPENDENCY_PROHIBITED"),
    ),
)
def test_v2_admits_a_recorded_qa_primary_whose_check_id_the_refusal_rejects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: str,
    code: str | None,
) -> None:
    # HDE Build Notes 2.31, B-4: the primary of a check the bound QA ledger records is governed
    # evidence of record, so its path is not read as feedback; any other path keeps the refusal.
    change_id = "HDE-CRD-0002"
    primary_rel = _primary_rel(change_id, B4_CHECK)
    source = _v2_source()
    for item in source["evidence_inputs"]:
        if item["binding"] == "qa_primary":
            item["path"] = primary_rel
    source["qa_checks"][0]["check_id"] = B4_CHECK
    if case == "unrecorded_primary":
        stray = _primary_rel(change_id, "qa-09-attestation-extra")
        source["evidence_inputs"].append({"binding": "stray_primary", "path": stray})
    elif case == "another_changes_primary":
        stray = _primary_rel("HDE-CRD-0001", B4_CHECK)
        source["evidence_inputs"].append({"binding": "stray_primary", "path": stray})
    schema = json.loads((ROOT / close_pack.SCHEMA_V2_REL).read_text(encoding="utf-8"))
    assert Draft202012Validator(schema).is_valid(source)
    repo, source_rel = _init_v2_repo(tmp_path, source)
    entry = {"check_id": B4_CHECK, "log_path": primary_rel, "status": "PASS"}
    files = {
        _ledger_paths(change_id)["qa_step_logs_manifest"]: (
            json.dumps({B4_CHECK: entry}, sort_keys=True, separators=(",", ":")) + "\n"
        ),
        primary_rel: _primary_text("PASS", check=B4_CHECK),
    }
    if case != "recorded_primary":
        files[stray] = _primary_text("PASS", check=B4_CHECK)
    _write_and_commit(repo, files, "bind the QA primary of a check whose ID the refusal rejects")
    if code is not None:
        assert _run_v2_write(repo, monkeypatch, source_rel) == 1
        assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
        assert not (repo / CRD_REPORT_REL).exists()
        return
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    report = (repo / CRD_REPORT_REL).read_text(encoding="utf-8")
    assert f"`qa_primary` (`{primary_rel}`)" in report
    assert "- Closure decision: SATISFIED" in report
    _commit_all(repo, "commit the close pack")
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0


def test_v2_qa_primary_exemption_reaches_only_the_named_path_values() -> None:
    # B-4: only the given QA primary paths leave the refusal; the head identity, the release
    # manifest and every other value keep it, as in v1.
    head = "2" * 40
    primary = _primary_rel("HDE-CRD-0002", B4_CHECK)
    with pytest.raises(close_pack.ClosePackError, match="FEEDBACK_DEPENDENCY_PROHIBITED"):
        close_pack._require_feedback_free_values_v2([primary], CRD_SOURCE_REL, head)
    close_pack._require_feedback_free_values_v2([primary], CRD_SOURCE_REL, head, frozenset({primary}))
    for value in ("release attestation", f"{primary} {head}", "catalog/manifest.json"):
        with pytest.raises(close_pack.ClosePackError, match="FEEDBACK_DEPENDENCY_PROHIBITED"):
            close_pack._require_feedback_free_values_v2(
                [value], CRD_SOURCE_REL, head, frozenset({primary, value})
            )
    # A value that is exactly one of the recorded QA plan's check IDs is an identifier of the plan,
    # not a hosted result (HDE Build Notes); a check ID the plan does not record, or a value
    # that is not a check ID, keeps the refusal.
    close_pack._require_feedback_free_values_v2([B4_CHECK], CRD_SOURCE_REL, head, plan_checks=frozenset({B4_CHECK}))
    for value, plan_checks in ((B4_CHECK, frozenset()), ("release attestation", frozenset({"release attestation"}))):
        with pytest.raises(close_pack.ClosePackError, match="FEEDBACK_DEPENDENCY_PROHIBITED"):
            close_pack._require_feedback_free_values_v2([value], CRD_SOURCE_REL, head, plan_checks=plan_checks)
    source = _v2_source()
    source["evidence_inputs"].extend(
        (
            {"binding": "own_primary", "path": primary},
            {"binding": "other_primary", "path": _primary_rel("HDE-CRD-0001", B4_CHECK)},
            {"binding": "not_a_primary", "path": f"audit/qa/hde-crd-0002/checks/{B4_CHECK}/notes.log"},
        )
    )
    assert close_pack._qa_primary_inputs_v2(source) == frozenset(
        {primary, _primary_rel("HDE-CRD-0002")}
    )


@pytest.mark.parametrize(
    ("identifier", "payload", "expected"),
    (
        ("S1", b"| S1.2 |", False),
        ("S1.2", b"| S1.2.3 |", False),
        ("S1.2", b"| S1.2 |", True),
        ("HDE-FERM008", b"HDE-FERM008.7 to HDE-FERM008.12", False),
        ("HDE-FERM008", b"Parent HDE-FERM008.", True),
        ("2", b"| S1.2 |", False),
        ("S01", b"| S01 | text |", True),
        ("S01", b"| S010 |", False),
    ),
)
def test_v2_requirement_ids_match_only_complete_dotted_identifiers(
    identifier: str, payload: bytes, expected: bool
) -> None:
    assert close_pack._token_occurs(identifier, payload) is expected


def test_v2_epic_close_covers_every_recorded_requirement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _v2_source("HDE-EPIC040")
    repo, source_rel = _init_v2_repo(tmp_path, source)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    report = (repo / "audit/EPIC-040_close_report.md").read_text(encoding="utf-8")
    assert "- `K040-REQ-001`: MET; evidence" in report
    assert "- `K040-REQ-022`: MET; evidence" in report

    source = _v2_source("HDE-EPIC040")
    source["acceptance"].pop()
    repo, source_rel = _init_v2_repo(tmp_path / "omitted", source)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:REQUIREMENT_COVERAGE_INCOMPLETE"


def test_v2_not_satisfied_may_cover_part_of_the_requirements(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _v2_source()
    source["acceptance"].pop()
    source["closure_decision"]["decision"] = "NOT SATISFIED"
    source["follow_ups"] = ["Bind S22 before closure."]
    repo, source_rel = _init_v2_repo(tmp_path, source)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0


@pytest.mark.parametrize("change_id", ("HDE-EPIC041", "HDE-CRD-0002"))
def test_v2_tracked_issue_maps_only_through_an_adr_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    change_id: str,
) -> None:
    # PO-35-11: no register cites a TI ID, so a register pointer cannot show a TI's closure;
    # a TI item maps only through an ADR status whose ID the drain-targets ledger names.
    repo, source_rel = _init_v2_repo(tmp_path / "adr", _v2_source(change_id))
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    report_rel = close_pack._derived_paths_v2(change_id)[0]
    assert "- TI-002 ADR status line: Deferred with drain targets" in (repo / report_rel).read_text(encoding="utf-8")

    # CX7-15: a pointer to the register's "0.1 Header" heading is refused.
    source = _v2_source(change_id)
    source["tracked_issues"] = [{"id": "TI-002", "pointer": {"register": _register(change_id)[0], "heading": "0.1 Header"}}]
    repo, source_rel = _init_v2_repo(tmp_path / "pointer", source)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:SOURCE_SCHEMA_INVALID"
    assert not (repo / close_pack._derived_paths_v2(change_id)[0]).exists()


@pytest.mark.parametrize(
    "path",
    (
        "docs/ephemeral/HDE-CRD-0002-specification-v1.1-approved.md",
        "docs/ephemeral/HDE-CRD-0002-implementation-plan-v1.1.md",
        "docs/pfcanon/PF30.1-Canon-HDE-CRD-Records-v0.9.2.md",
        "DOCS/Ephemeral/HDE-CRD-0002-QA50-qa-plan-v1.0.md",
        "docs/PFCanon/PF10-HDE-Build-Notes-v13.9.md",
    ),
)
def test_v2_planning_documents_and_canon_are_never_causal_inputs_or_pointers(path: str) -> None:
    # HDE Build Notes: a planning document under docs/ephemeral/ exists only while a change is
    # planned, and PF-Canon changes version at any time, so neither is an input or a pointer.
    schema = json.loads((ROOT / close_pack.SCHEMA_V2_REL).read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    source = _v2_source()
    source["evidence_inputs"].append({"binding": "planning", "path": path})
    assert not validator.is_valid(source)
    source = _v2_source()
    source["pointers"].append(path)
    assert not validator.is_valid(source)
    with pytest.raises(close_pack.ClosePackError, match="PLANNING_OR_CANON_INPUT_PROHIBITED"):
        close_pack._require_admitted_causal_input(path)
    close_pack._require_admitted_causal_input("docs/evidence/README.md")


def test_v2_schema_has_no_plan_or_planning_document_binding() -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_V2_REL).read_text(encoding="utf-8"))
    for field in ("plan_path", "requirements_binding", "qa_plan_binding", "qa_report_binding"):
        assert field not in schema["properties"]
        source = _v2_source()
        source[field] = "specification"
        assert not Draft202012Validator(schema).is_valid(source)


def test_v1_refuses_a_planning_or_canon_plan_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name, plan in (("ephemeral", "docs/ephemeral/HDE-EPIC123-implementation-plan-v1.0.md"), ("canon", "docs/pfcanon/PF06-Canon-Change-Process-Guide-v2.5.5.md")):
        source = _valid_source()
        source["plan_path"] = plan
        repo = _init_repo(tmp_path / name, source=source)
        assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
        assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:PLANNING_OR_CANON_INPUT_PROHIBITED"
        assert not (repo / REPORT_REL).exists()


def test_v2_check_reads_no_canon_and_write_resolves_registers_by_title(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # HDE Build Notes: PF-Canon versions change at any time. A committed close pack keeps
    # checking after the canon changes version, and a later write resolves each register by its
    # title to the version then current.
    repo, source_rel = _init_v2_repo(tmp_path)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    _commit_all(repo, "commit v2 close pack")
    _write_pf_fixtures(repo, renamed={CRD_REGISTER_NAME: "PF30.1-Canon-HDE-CRD-Records-v1.0.md"})
    _commit_all(repo, "the CRD register changes version")
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0
    _git(repo, "rm", "-r", "-q", pf_inputs.INPUT_SET_REL)
    _commit_all(repo, "every PF tool input is gone")
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all", "--ignored") == ""
    # A fresh write still validates the source's PF titles against the canon at HEAD.
    (repo / CRD_REPORT_REL).unlink()
    (repo / CRD_MANIFEST_REL).unlink()
    _commit_all(repo, "drop the close pack")
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:PF_TITLE_UNKNOWN"


@pytest.mark.parametrize(
    "item",
    (
        {"id": "TI-009", "pointer": "Closed"},
        {"id": "TI-009", "pointer": {"binding": "qa_report", "heading": "QA report"}},
        {"id": "TI-009", "pointer": {"binding": "qa_report", "heading": "QA report"}, "adr_status": "Deferred"},
        {"id": "TI-009"},
    ),
)
def test_v2_schema_admits_only_the_adr_status_form_of_a_tracked_issue(item: dict[str, object]) -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_V2_REL).read_text(encoding="utf-8"))
    source = _v2_source()
    source["tracked_issues"] = [item]
    assert not Draft202012Validator(schema).is_valid(source)


@pytest.mark.parametrize(
    "rel",
    (
        "audit/qa/hde-crd-0001/qa_step_logs_manifest.json",
        "audit/qa/hde-epic021/qa_step_logs_manifest.json",
        "audit/qa/hde-epic039/qa_step_logs_manifest.json",
        "audit/qa/hde-epic040/qa_step_logs_manifest.json",
    ),
)
def test_v2_qa_ledger_pin_reads_the_real_ledgers(rel: str) -> None:
    directory = rel.split("/")[2]
    statuses = close_pack._qa_ledger_statuses((ROOT / rel).read_bytes(), directory)
    assert statuses and set(statuses) == {"PASS"}


@pytest.mark.parametrize(
    ("ledger", "decision", "code"),
    (
        ("{}\n", "SATISFIED", "QA_LEDGER_INVALID"),
        ("[]\n", "SATISFIED", "QA_LEDGER_INVALID"),
        ("not json\n", "SATISFIED", "QA_LEDGER_INVALID"),
        ('{"qa-01-setup":{"check_id":"qa-01-setup","log_path":"evidence/qa_report.md","status":"PASS"}}\n', "SATISFIED", "QA_LEDGER_INVALID"),
        ('{"qa-01-setup":{"check_id":"qa-02","log_path":"audit/qa/hde-crd-0002/checks/qa-01-setup/primary.log","status":"PASS"}}\n', "SATISFIED", "QA_LEDGER_INVALID"),
        # CX7-13: a duplicate check ID whose first entry records the failure.
        (
            '{"qa-01-setup":{"check_id":"qa-01-setup","log_path":"audit/qa/hde-crd-0002/checks/qa-01-setup/primary.log","status":"FAIL_BEHAVIOR"},'
            '"qa-01-setup":{"check_id":"qa-01-setup","log_path":"audit/qa/hde-crd-0002/checks/qa-01-setup/primary.log","status":"PASS"}}\n',
            "SATISFIED",
            "QA_LEDGER_INVALID",
        ),
        ('{"qa-01-setup": {"check_id": "qa-01-setup", "log_path": "audit/qa/hde-crd-0002/checks/qa-01-setup/primary.log", "status": "PASS"}}\n', "SATISFIED", "QA_LEDGER_INVALID"),
        (None, "SATISFIED", "DECISION_CONTRADICTION"),
        (None, "NOT SATISFIED", None),
    ),
)
def test_v2_qa_ledger_is_read_before_any_decision(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ledger: str | None,
    decision: str,
    code: str | None,
) -> None:
    source = _v2_source()
    source["closure_decision"]["decision"] = decision
    if decision == "NOT SATISFIED":
        source["follow_ups"] = ["Rerun qa-01-setup to PASS before closure."]
        # A failed check supports no MET criterion (PO-35-21).
        for item in source["acceptance"]:
            item["result"] = "NOT_MET"
    repo, source_rel = _init_v2_repo(tmp_path, source)
    rel = _ledger_paths("HDE-CRD-0002")["qa_step_logs_manifest"]
    (repo / rel).write_text(ledger or _qa_ledger_text("HDE-CRD-0002", "FAIL_BEHAVIOR"), encoding="utf-8")
    if ledger is None:
        (repo / _primary_rel("HDE-CRD-0002")).write_text(_primary_text("FAIL_BEHAVIOR"), encoding="utf-8")
    _commit_all(repo, "bind the QA ledger under test")
    if code is None:
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        return
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
    assert not (repo / CRD_REPORT_REL).exists()


def test_v2_report_renders_the_adr_block_and_literal_tracked_issue_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _bind_proof_check(_v2_source())
    source["adr_block"]["closure_override"] = {
        "label": "Accepted QA proof gap",
        "accepted_gaps": [
            {
                "check_id": "qa-01-setup",
                "gap": "One manual check ran outside the QA root.",
                "evidence_bindings": ["qa_report"],
                "drain_targets": ["Glow QA Guide"],
            }
        ],
    }
    repo, source_rel = _init_v2_repo(tmp_path, source)
    _write_proof_check(repo, source, "TOOLING_BLOCKED")
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    report = (repo / CRD_REPORT_REL).read_text(encoding="utf-8")
    block = report.split("## ADR block\n\n", 1)[1].split("\n\n## ", 1)[0].splitlines()
    assert block == [
        "- ADR — Close-pack writer for Epic and CRD identities: One writer serves both change kinds through a second source schema.",
        "  - Decision point: How a CRD close report is written from tracked inputs.",
        "  - Options considered: Extend the generic writer.; Add a separate writer.",
        "  - Bounding PF canon: Change Process Guide; HDE Schemas & Artifacts",
        "  - Final decision: Extend the generic writer.",
        "  - Future work: canonical",
        "  - Doc Delta targets: Change Process Guide",
        "- ADR — Closure override: Accepted QA proof gap",
        "  - Accepted gap `qa-01-setup`: One manual check ran outside the QA root.; evidence basis "
        "`qa_report` (`evidence/qa_report.md`); drain targets Glow QA Guide",
    ]
    assert "- TI-002 ADR status line: Deferred with drain targets" in report


@pytest.mark.parametrize(
    "case",
    (
        "missing_block",
        "empty_decisions",
        "single_option",
        "section_in_title",
        "feedback_in_statement",
        "unknown_scope",
    ),
)
def test_v2_adr_block_is_required_and_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    source = _v2_source()
    decision = source["adr_block"]["decisions"][0]
    if case == "missing_block":
        del source["adr_block"]
    elif case == "empty_decisions":
        source["adr_block"]["decisions"] = []
    elif case == "single_option":
        decision["options_considered"] = ["Extend the generic writer."]
    elif case == "section_in_title":
        decision["bounding_canon"] = ["Change Process Guide 3.5.4"]
    elif case == "feedback_in_statement":
        decision["statement"] = "Chosen after the hosted run result."
    else:
        decision["scope"] = "epic_only"
    repo, source_rel = _init_v2_repo(tmp_path, source)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert "SOURCE_SCHEMA_INVALID" in _error(capsys)
    assert not (repo / CRD_REPORT_REL).exists()


def test_v2_closure_override_evidence_must_be_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _v2_source()
    source["adr_block"]["closure_override"] = {
        "label": "Accepted QA proof gap",
        "accepted_gaps": [
            {
                "check_id": "qa-01-setup",
                "gap": "One manual check.",
                "evidence_bindings": ["absent"],
                "drain_targets": ["Glow QA Guide"],
            }
        ],
    }
    repo, source_rel = _init_v2_repo(tmp_path, source)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:BINDING_UNRESOLVED"


@pytest.mark.parametrize(
    "rel",
    (
        "audit/qa/hde-crd-0001/qa_step_logs_manifest.json",
        "audit/qa/hde-epic021/qa_step_logs_manifest.json",
        "audit/qa/hde-epic039/qa_step_logs_manifest.json",
        "audit/qa/hde-epic040/qa_step_logs_manifest.json",
    ),
)
def test_v2_real_primaries_agree_with_their_real_ledgers(rel: str) -> None:
    directory = rel.split("/")[2]
    ledger = json.loads((ROOT / rel).read_text(encoding="utf-8"))
    for check_id, entry in ledger.items():
        payload = (ROOT / entry["log_path"]).read_bytes()
        identity = close_pack._primary_identity(payload, entry["log_path"], crd=directory.startswith("hde-crd-"))
        assert identity == (check_id, entry["status"])


def test_v2_report_and_manifest_bind_each_qa_primary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, source_rel = _init_v2_repo(tmp_path)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    primary = (repo / _primary_rel("HDE-CRD-0002")).read_bytes()
    digest = hashlib.sha256(primary).hexdigest()
    report = (repo / CRD_REPORT_REL).read_text(encoding="utf-8")
    assert f"- QA primary: `{_primary_rel('HDE-CRD-0002')}` (`sha256={digest}`, `size_bytes={len(primary)}`)" in report
    manifest = json.loads((repo / CRD_MANIFEST_REL).read_text(encoding="utf-8"))
    assert manifest["inputs"]["qa_primaries"] == [
        {"path": _primary_rel("HDE-CRD-0002"), "sha256": digest, "size_bytes": len(primary)}
    ]


@pytest.mark.parametrize(
    "case",
    (
        "primary_untracked",
        "primary_status_disagrees",
        "primary_not_pf27_v2",
        "primary_check_id_disagrees",
        "primary_identity_only_header",
        "primary_pass_with_failed_command",
    ),
)
def test_v2_qa_ledger_entries_must_agree_with_their_tracked_primaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    if case == "primary_untracked":
        # The MET rows rest on a second check, so the source does not bind the untracked primary.
        source = _bind_proof_check(_v2_source())
        repo, source_rel = _init_v2_repo(tmp_path, source)
        _write_proof_check(repo, source, "PASS")
    else:
        repo, source_rel = _init_v2_repo(tmp_path)
    primary = repo / _primary_rel("HDE-CRD-0002")
    if case == "primary_untracked":
        _git(repo, "rm", "-q", "--cached", _primary_rel("HDE-CRD-0002"))
        primary.unlink()
        primary.parent.rmdir()
    elif case == "primary_status_disagrees":
        primary.write_text(_primary_text("FAIL_BEHAVIOR"), encoding="utf-8")
    elif case == "primary_not_pf27_v2":
        primary.write_text(_primary_text("PASS", schema="pf27.step_log_header.v1"), encoding="utf-8")
    elif case == "primary_identity_only_header":
        # CX7-12: an identity-only header whose body records a failed command.
        header = {"check_id": "qa-01-setup", "schema_version": "pf27.step_log_header.v2", "status": "PASS"}
        text = json.dumps(header, sort_keys=True, separators=(",", ":")) + "\nexit_code=1\n"
        primary.write_text(text, encoding="utf-8")
    elif case == "primary_pass_with_failed_command":
        header = {**_primary_header("PASS"), "exit_code": 1}
        primary.write_text(json.dumps(header, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    else:
        primary.write_text(_primary_text("PASS", check="qa-02"), encoding="utf-8")
    _commit_all(repo, "change the QA primary")
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:QA_LEDGER_INVALID"
    assert not (repo / CRD_REPORT_REL).exists()


_PRIMARY_HEADER_CASES: dict[str, Callable[[dict[str, object]], object]] = {
    "complete_pass": lambda header: header,
    "complete_fail_tooling": lambda header: {
        **header, "status": "FAIL_TOOLING", "exit_code": 2, "status_reason": "The runner was lost."
    },
    "identity_only": lambda header: {key: header[key] for key in ("check_id", "schema_version", "status")},
    "extra_field": lambda header: {**header, "note": "extra"},
    "pass_with_failed_exit_code": lambda header: {**header, "exit_code": 1},
    "pass_with_reason": lambda header: {**header, "status_reason": "Partly ran."},
    "pass_not_executed": lambda header: {
        **header, "command": [], "exit_code": None, "command_provenance": "Not executed"
    },
    "exit_code_bool": lambda header: {**header, "exit_code": False},
    "status_unknown": lambda header: {**header, "status": "SKIPPED"},
    "check_id_uppercase": lambda header: {**header, "check_id": "QA-01-SETUP"},
    "check_name_empty": lambda header: {**header, "check_name": ""},
    "command_mixed": lambda header: {**header, "command": ["python", ["-m", "pytest"]]},
    "command_empty_part": lambda header: {**header, "command": [["python", ""]]},
    "provenance_not_executed_with_command": lambda header: {**header, "command_provenance": "Not executed"},
    "evidence_empty": lambda header: {**header, "evidence_artifacts": []},
    "evidence_omits_own_primary": lambda header: {**header, "evidence_artifacts": ["evidence/qa_report.md"]},
    "pf_ref_not_a_title": lambda header: {**header, "pf_refs": ["PF27"]},
    "env_key_not_admitted": lambda header: {**header, "captured_env": {"HOME": "/root"}},
    "timestamp_not_a_date": lambda header: {**header, "timestamp_utc": "2026-13-01T00:00:00Z"},
    "claimed_tokens": lambda header: {**header, "claimed_tokens": ["QA_OK"]},
    "intended_tokens_without_nonclaim": lambda header: {**header, "intended_tokens": ["QA_OK"]},
    "fail_behavior_without_reason": lambda header: {
        **header, "status": "FAIL_BEHAVIOR", "exit_code": 1, "status_reason": ""
    },
    "fail_behavior_not_executed": lambda header: {
        **header,
        "status": "FAIL_BEHAVIOR",
        "status_reason": "Refused.",
        "command": [],
        "exit_code": None,
        "command_provenance": "Not executed",
    },
    "parked_with_command": lambda header: {
        **header, "status": "PARKED", "exit_code": 0, "status_reason": "Parked by the owner."
    },
}
_PRIMARY_PAYLOAD_CASES: dict[str, Callable[[str], str]] = {
    "compact": lambda line: line + "\n# Actual operator result\n",
    "not_compact": lambda line: json.dumps(json.loads(line), sort_keys=True) + "\n",
    "crlf": lambda line: line + "\r\n",
    "no_final_lf": lambda line: line,
    "duplicate_key": lambda line: line[:-1] + ',"status":"PASS"}\n',
    "intended_tokens_with_nonclaim": lambda line: line + "\n" + close_pack.PRIMARY_NONCLAIM + "\n",
}


@pytest.mark.parametrize("change_id", ("HDE-CRD-0002", "HDE-EPIC041"))
@pytest.mark.parametrize("payload_case", sorted(_PRIMARY_PAYLOAD_CASES))
@pytest.mark.parametrize("header_case", sorted(_PRIMARY_HEADER_CASES))
def test_v2_primary_check_agrees_with_the_shared_pf27_parser(
    change_id: str, payload_case: str, header_case: str
) -> None:
    # CX7-12: the writer restates the harness's PF27 v2 contract (ID-10); the two must agree.
    from tools.qa import qa_harness

    rel = _primary_rel(change_id)
    header = _PRIMARY_HEADER_CASES[header_case](_primary_header("PASS", change_id=change_id))
    if payload_case == "intended_tokens_with_nonclaim":
        header = {**header, "intended_tokens": ["QA_OK"]}
    line = json.dumps(header, sort_keys=True, separators=(",", ":"))
    payload = _PRIMARY_PAYLOAD_CASES[payload_case](line).encode("utf-8")
    crd = change_id.startswith("HDE-CRD-")
    try:
        if crd:
            config = qa_harness.HarnessConfig(crd_id=change_id, repo_root=ROOT)
            parsed = qa_harness._parse_crd_primary(config, "qa-01-setup", payload)
        else:
            config = qa_harness.HarnessConfig(change_id, repo_root=ROOT)
            parsed = qa_harness._parse_primary_header(payload.decode("utf-8"), allow_legacy_check_id=False)
            qa_harness._require_v2_primary_self_binding(config, "qa-01-setup", parsed)
        shared = (parsed["check_id"], parsed["status"])
    except (ValueError, KeyError, TypeError):
        shared = None
    assert close_pack._primary_identity(payload, rel, crd=crd) == shared
    if header_case == "complete_pass" and payload_case == "compact":
        assert shared == ("qa-01-setup", "PASS")


@pytest.mark.parametrize(
    ("close_expectation", "code"),
    (
        ("at epic close", None),
        ("after an additional PR or OPS slice", None),
        ("after a separate canon-only drain step", None),
        # CX7-14: free text outside HDE Governance's three epic-close expectations.
        ("Drained after closure by its owner.", "SOURCE_SCHEMA_INVALID"),
        ("drain at epic close", "SOURCE_SCHEMA_INVALID"),
    ),
)
def test_v2_close_expectation_uses_the_canonical_vocabulary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    close_expectation: str,
    code: str | None,
) -> None:
    source = _v2_source()
    source["later_drain_statements"][0]["close_expectation"] = close_expectation
    repo, source_rel = _init_v2_repo(tmp_path, source)
    if code is None:
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        assert f"Close expectation: {close_expectation}" in (repo / CRD_REPORT_REL).read_text(encoding="utf-8")
        return
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
    assert not (repo / CRD_REPORT_REL).exists()


def _write_and_commit(repo: Path, files: dict[str, str], message: str) -> None:
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    _commit_all(repo, message)


PROOF_CHECK = "qa-02-proof"


def _bind_proof_check(source: dict[str, object]) -> dict[str, object]:
    # The MET rows bind a second check's primary instead of qa-01-setup's; the QA plan's
    # qa-01-setup maps no criterion and qa-02-proof maps every one.
    change_id = str(source["change_id"])
    source["evidence_inputs"] = [
        *(item for item in source["evidence_inputs"] if item["binding"] != "qa_primary"),
        {"binding": "qa_proof", "path": _primary_rel(change_id, PROOF_CHECK)},
    ]
    for item in source["acceptance"]:
        item["evidence_bindings"] = ["qa_manifest", "qa_proof"]
    source["qa_checks"] = [
        {"check_id": "qa-01-setup", "criteria": []},
        {"check_id": PROOF_CHECK, "criteria": [str(item["criterion_id"]) for item in source["acceptance"]]},
    ]
    return source


def _write_proof_check(repo: Path, source: dict[str, object], first_status: str) -> None:
    # qa-01-setup in the given status, and a PASS qa-02-proof.
    change_id = str(source["change_id"])
    directory = change_id.lower()
    ledger = {
        check: {"check_id": check, "log_path": _primary_rel(change_id, check), "status": status}
        for check, status in (("qa-01-setup", first_status), (PROOF_CHECK, "PASS"))
    }
    _write_and_commit(
        repo,
        {
            f"audit/qa/{directory}/qa_step_logs_manifest.json": (
                json.dumps(ledger, sort_keys=True, separators=(",", ":")) + "\n"
            ),
            _primary_rel(change_id): _primary_text(first_status, change_id=change_id),
            _primary_rel(change_id, PROOF_CHECK): _primary_text("PASS", check=PROOF_CHECK, change_id=change_id),
        },
        "a second, passing check proves the criteria",
    )


def _gap(check_id: str) -> dict[str, object]:
    return {
        "check_id": check_id,
        "gap": "The check ran under a tooling block.",
        "evidence_bindings": ["qa_report"],
        "drain_targets": ["Glow QA Guide"],
    }


@pytest.mark.parametrize(
    ("status", "gaps", "code"),
    (
        # CX7-17: the governed path, a TOOLING_BLOCKED check under an override that names it.
        ("TOOLING_BLOCKED", ["qa-01-setup"], None),
        ("TOOLING_BLOCKED", [], "DECISION_CONTRADICTION"),
        ("FAIL_BEHAVIOR", ["qa-01-setup"], "CLOSURE_OVERRIDE_INVALID"),
        ("PASS", ["qa-01-setup"], "CLOSURE_OVERRIDE_INVALID"),
        ("TOOLING_BLOCKED", ["qa-99-unknown"], "CLOSURE_OVERRIDE_INVALID"),
        ("TOOLING_BLOCKED", ["qa-01-setup", "qa-01-setup"], "CLOSURE_OVERRIDE_INVALID"),
    ),
)
def test_v2_closure_override_exempts_only_the_tooling_blocked_check_it_names(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    status: str,
    gaps: list[str],
    code: str | None,
) -> None:
    # PO-35-13 (Change Process Guide 3.5.4, "Closure override" and "No posture-only PASS").
    source = _bind_proof_check(_v2_source())
    if gaps:
        source["adr_block"]["closure_override"] = {"label": "Accepted QA proof gap", "accepted_gaps": [_gap(g) for g in gaps]}
    repo, source_rel = _init_v2_repo(tmp_path, source)
    # qa-01-setup is the check under test; a second, PASS check proves the criteria, because an
    # accepted gap is not PASS evidence (PO-35-21).
    _write_proof_check(repo, source, status)
    if code is None:
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        report = (repo / CRD_REPORT_REL).read_text(encoding="utf-8")
        assert _coverage_line(1, "qa-01-setup", [], "BLOCKED", "accepted gap under the closure override") in report
        return
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
    assert not (repo / CRD_REPORT_REL).exists()


def test_v2_writer_never_claims_a_po_closeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # CX7-18, PO-35-14: PO closeout is the Product Owner's own action (Change Process Guide).
    source = _v2_source()
    source["closure_decision"]["posture"] = "po_closeout"
    repo, source_rel = _init_v2_repo(tmp_path, source)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:SOURCE_SCHEMA_INVALID"
    assert not (repo / CRD_REPORT_REL).exists()
    assert "po_closeout" not in close_pack.DECISION_POSTURE_TEXT


def _coverage_line(number: int, check: str, criteria: list[str], status: str, impact: str) -> str:
    named = ", ".join(f"`{criterion}`" for criterion in criteria) or "no criteria"
    return f"- {number}. `{check}` ({named}): {status}; closeout impact: {impact}"


@pytest.mark.parametrize(
    ("case", "code"),
    (
        ("covered", None),
        ("planned_not_run_satisfied", "DECISION_CONTRADICTION"),
        ("planned_not_run_not_satisfied", None),
        ("unplanned_ledger_check", "QA_COVERAGE_INVALID"),
        ("plan_without_checks", "SOURCE_SCHEMA_INVALID"),
        ("plan_repeats_a_check", "QA_PLAN_STEPS_ABSENT"),
    ),
)
def test_v2_coverage_ledger_follows_the_recorded_qa_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: str,
    code: str | None,
) -> None:
    # PO-35-18: HDE Governance's step-by-step coverage ledger against the change's QA plan, whose
    # checks and mappings the source records (HDE Build Notes).
    source = _v2_source()
    criteria = [str(item["criterion_id"]) for item in source["acceptance"]]
    if case == "planned_not_run_not_satisfied":
        source["closure_decision"]["decision"] = "NOT SATISFIED"
        source["follow_ups"] = ["Run qa-02-writer to PASS before closure."]
    if case.startswith("planned_not_run"):
        source["qa_checks"].append({"check_id": "qa-02-writer", "criteria": []})
    elif case == "unplanned_ledger_check":
        source["qa_checks"] = [{"check_id": "qa-02-writer", "criteria": criteria}]
    elif case == "plan_without_checks":
        source["qa_checks"] = []
    elif case == "plan_repeats_a_check":
        source["qa_checks"].append({"check_id": "qa-01-setup", "criteria": []})
    repo, source_rel = _init_v2_repo(tmp_path, source)
    if code is None:
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        report = (repo / CRD_REPORT_REL).read_text(encoding="utf-8")
        assert "QA plan: HDE-CRD-0002 QA Plan v1.0." in report
        assert _coverage_line(1, "qa-01-setup", criteria, "PASS", "closure gate met") in report
        if case == "planned_not_run_not_satisfied":
            assert _coverage_line(2, "qa-02-writer", [], "NOT_RUN", "blocks a SATISFIED decision") in report
        return
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
    assert not (repo / CRD_REPORT_REL).exists()


def test_v2_pf_titles_derive_from_every_canon_filename_convention() -> None:
    names = list(PF_FIXTURE_NAMES)
    # CX7-19: every PF-Canon file name gives one title, whatever its filename convention, and
    # the schema's title pattern accepts each of them.
    assert [name for name in names if close_pack.PF_DOCUMENT_RE.fullmatch(name) is None] == []
    titles = close_pack._pf_titles(names)
    assert len(titles) == len(names)
    schema = json.loads((ROOT / close_pack.SCHEMA_V2_REL).read_text(encoding="utf-8"))
    pattern = schema["$defs"]["pf_title"]["allOf"][1]["pattern"]
    assert [title for title in titles if re.search(pattern, title) is None] == []
    for title in (
        "HD Engine Epics Map",
        "Human Design System",
        "The Rave I Ching",
        "Glow Development Philosophy",
        "HDE Copy Tonality Guide",
        "HDE Narrative Deliverables",
        "7 Phases of Alchemical Engineering",
        "Glow Story",
        "Invocation",
        "HDE Governance",
        "Change Process Guide",
        "HDE Schemas & Artifacts",
        "HDE-Schemas & Artifacts",
        "Glow QA Guide",
        "HDE Build Notes",
        "HDE Mechanics Guide",
        "Plan Templates",
        "HDE CRD Records",
        "HDE Build Checklist Fermentation",
        "HDE Phased Epics",
        "HDE-CLI-API-Vendor-Ref",
    ):
        assert close_pack._pf_title_key(title) in titles, title
    assert close_pack._pf_title_key("Imaginary Guide") not in titles
    # A title names the document whatever its version: another version gives the same title.
    assert close_pack._pf_titles(["PF30.1-Canon-HDE-CRD-Records-v7.md"]) == {"HDE CRD Records"}


def test_v2_pf_titles_agree_with_the_pf_tool_input_resolver() -> None:
    # HDE-CRD-0003 S17: the writer reads the PF tool-input manifest as data (its imports stay the
    # standard library and jsonschema); its paths and titles agree with the resolver's.
    assert close_pack.PF_TOOL_INPUTS_MANIFEST_REL == pf_inputs.MANIFEST_REL
    assert close_pack.PF_TOOL_INPUTS_DOCUMENTS_REL == pf_inputs.DOCUMENTS_REL
    names = pf_inputs.pf_file_names()
    assert close_pack._pf_titles(names) == {close_pack._pf_title_key(title) for title in pf_inputs.pf_titles()}
    # Each physical part of PF10 resolves to the same versionless title.
    assert all(close_pack._pf_titles([entry.file_name]) == {close_pack._pf_title_key(entry.title)}
               for entry in pf_inputs.pf_entries())


def test_v2_register_copy_must_match_its_manifest_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # HDE-CRD-0003 S17: a vendored register whose bytes differ from the manifest is not read.
    repo, source_rel = _init_v2_repo(tmp_path)
    register = repo / CRD_REGISTER_REL
    register.write_text(register.read_text(encoding="utf-8") + "changed\n", encoding="utf-8")
    _commit_all(repo, "the CRD register copy no longer matches the manifest")
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:DEFERRAL_POINTER_UNBOUND"


@pytest.mark.parametrize("path", ("tools/pf_tool_inputs/manifest.json", "tools/pf_tool_inputs/documents/PF30.1.md"))
def test_v2_pf_tool_inputs_are_never_causal_inputs_or_pointers(path: str) -> None:
    # HDE-CRD-0003 S17: no close pack binds a PF tool input.
    with pytest.raises(close_pack.ClosePackError, match="PLANNING_OR_CANON_INPUT_PROHIBITED"):
        close_pack._require_admitted_causal_input(path)


@pytest.mark.parametrize(
    "field",
    (
        "bounding_canon",
        "doc_delta_targets",
        "canon_homes",
        "override_drain_targets",
        "accepted_alias",
        "accepted_spaced_filename",
    ),
)
def test_v2_pf_titles_must_name_tracked_canon_documents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], field: str
) -> None:
    # PO-35-16 (Change Process Guide 3.5.4: PF documents by title).
    source = _v2_source()
    decision = source["adr_block"]["decisions"][0]
    if field == "bounding_canon":
        decision["bounding_canon"] = ["Change Process Guide", "Imaginary Guide"]
    elif field == "doc_delta_targets":
        decision["doc_delta_targets"] = ["Imaginary Guide"]
    elif field == "canon_homes":
        source["later_drain_statements"][0]["canon_homes"] = ["Imaginary Guide"]
    elif field == "override_drain_targets":
        # An otherwise valid override: qa-01-setup is TOOLING_BLOCKED and a second check proves
        # the criteria; PF titles are read at write time after the source's own semantics.
        source = _bind_proof_check(source)
        source["adr_block"]["closure_override"] = {
            "label": "Accepted QA proof gap",
            "accepted_gaps": [{**_gap("qa-01-setup"), "drain_targets": ["Imaginary Guide"]}],
        }
    elif field == "accepted_alias":
        decision["bounding_canon"] = ["HDE Schemas and Artifacts", "HDE-CLI-API-Vendor-Ref"]
    else:
        # CX7-19: titles of tracked files named with spaces, and one that begins with a digit.
        decision["bounding_canon"] = ["HD Engine Epics Map", "7 Phases of Alchemical Engineering"]
    repo, source_rel = _init_v2_repo(tmp_path, source)
    if field == "override_drain_targets":
        _write_proof_check(repo, source, "TOOLING_BLOCKED")
    if field.startswith("accepted_"):
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        return
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:PF_TITLE_UNKNOWN"
    assert not (repo / CRD_REPORT_REL).exists()


@pytest.mark.parametrize(
    ("change_id", "case", "code"),
    (
        ("HDE-CRD-0002", "register_heading", None),
        ("HDE-EPIC041", "register_heading", None),
        ("HDE-CRD-0002", "register_new_version", None),
        ("HDE-CRD-0002", "heading_absent", "DEFERRAL_POINTER_UNBOUND"),
        ("HDE-CRD-0002", "not_a_register", "DEFERRAL_POINTER_UNBOUND"),
        ("HDE-CRD-0002", "other_kinds_register", "DEFERRAL_POINTER_UNBOUND"),
        ("HDE-EPIC041", "other_kinds_register", "DEFERRAL_POINTER_UNBOUND"),
        ("HDE-CRD-0002", "register_untracked", "DEFERRAL_POINTER_UNBOUND"),
        ("HDE-CRD-0002", "two_register_versions", "DEFERRAL_POINTER_UNBOUND"),
        ("HDE-CRD-0002", "binding_form", "SOURCE_SCHEMA_INVALID"),
        ("HDE-CRD-0002", "free_text", "SOURCE_SCHEMA_INVALID"),
    ),
)
def test_v2_deferral_drain_target_names_a_register_heading(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    change_id: str,
    case: str,
    code: str | None,
) -> None:
    # PO-35-17 (HDE Schemas & Artifacts 1.2: "its drain target pointer (PF09 pointer)"; PF30 for a
    # CRD), with the register named by its PF title, never its versioned file (HDE Build Notes).
    source = _v2_source(change_id)
    pointer = source["deferrals"][1]["drain_target"]
    if case == "heading_absent":
        pointer["heading"] = "**Subtask 9**"
    elif case == "not_a_register":
        pointer["register"] = "Glow QA Guide"
    elif case == "other_kinds_register":
        other = "HDE-EPIC041" if "CRD" in change_id else "HDE-CRD-0002"
        pointer["register"], pointer["heading"] = _register(other)
    elif case == "binding_form":
        source["deferrals"][1]["drain_target"] = {"binding": "qa_report", "heading": pointer["heading"]}
    elif case == "free_text":
        source["deferrals"][1]["drain_target"] = "HDE Schemas and Artifacts 1.2 Close-pack artifacts"
    repo, source_rel = _init_v2_repo(tmp_path, source)
    if case == "register_new_version":
        _write_pf_fixtures(repo, renamed={CRD_REGISTER_NAME: "PF30.1-Canon-HDE-CRD-Records-v1.0.md"})
        _commit_all(repo, "the register changes version")
    elif case == "register_untracked":
        _git(repo, "rm", "-q", CRD_REGISTER_REL)
        _commit_all(repo, "the register is gone")
    elif case == "two_register_versions":
        manifest_path = repo / pf_inputs.MANIFEST_REL
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        (register,) = [d for d in manifest["documents"] if d["file_name"] == CRD_REGISTER_NAME]
        manifest["documents"].append({**register, "file_name": "PF30.1-Canon-HDE-CRD-Records-v1.0.md"})
        manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
        _commit_all(repo, "two versions of one register")
    report_rel = close_pack._derived_paths_v2(change_id)[0]
    if code is None:
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        register, heading = _register(change_id)
        assert f"- `DEF-2`: drain target register {register}, section {heading}" in (repo / report_rel).read_text(
            encoding="utf-8"
        )
        _commit_all(repo, "commit the close pack")
        assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0
        return
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
    assert not (repo / report_rel).exists()


@pytest.mark.parametrize(
    ("case", "code"),
    (
        ("allocated", None),
        ("pr_slice_and_reuse", None),
        ("epic_plan_slices", None),
        ("deliverable_not_allocated", "ALLOCATION_INCOMPLETE"),
        ("allocation_names_an_unlisted_deliverable", "ALLOCATION_INCOMPLETE"),
        ("slice_not_a_work_unit_or_pr", "SOURCE_SCHEMA_INVALID"),
        ("empty_allocation", "SOURCE_SCHEMA_INVALID"),
    ),
)
def test_v2_every_deliverable_is_allocated_to_its_slice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: str,
    code: str | None,
) -> None:
    # PO-35-19 (HDE Governance, close report minimal content).
    source = _v2_source()
    second = "The close-run family is published by the canonical updater."
    if case == "pr_slice_and_reuse":
        source["deliverables"].append(second)
        source["allocation"].append({"slice": "#668", "deliverable": second})
        source["reuse_boundary"] = ["The QA harness's PF27 v2 step-log format is inherited, not newly closed."]
    elif case == "epic_plan_slices":
        # HDE-EPIC040's plan names its slices PR01 to PR07, and PR06a and PR06b.
        source["deliverables"].append(second)
        source["allocation"] = [
            {"slice": "PR01", "deliverable": source["deliverables"][0]},
            {"slice": "PR06a", "deliverable": second},
        ]
    elif case == "deliverable_not_allocated":
        source["deliverables"].append(second)
    elif case == "allocation_names_an_unlisted_deliverable":
        source["allocation"].append({"slice": "#668", "deliverable": second})
    elif case == "slice_not_a_work_unit_or_pr":
        source["allocation"][0]["slice"] = "PR-7"
    elif case == "empty_allocation":
        source["allocation"] = []
    repo, source_rel = _init_v2_repo(tmp_path, source)
    if code is None:
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        report = (repo / CRD_REPORT_REL).read_text(encoding="utf-8")
        if case == "epic_plan_slices":
            assert "- `PR01`: The close-pack writer accepts Epic and CRD identities." in report
            assert f"- `PR06a`: {second}" in report
            return
        assert "- `WU-PR-07`: The close-pack writer accepts Epic and CRD identities." in report
        if case == "pr_slice_and_reuse":
            assert f"- `#668`: {second}" in report
            assert "## Reuse boundary\n\n- The QA harness's PF27 v2 step-log format is inherited" in report
        else:
            assert "## Reuse boundary\n\n- None recorded." in report
        return
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
    assert not (repo / CRD_REPORT_REL).exists()


def test_v2_allocation_slice_pattern_admits_work_unit_and_pr_slice_ids() -> None:
    # The slice IDs plans use: a CRD's work units and an Epic's PR slices.
    schema = json.loads((ROOT / close_pack.SCHEMA_V2_REL).read_text(encoding="utf-8"))
    pattern = schema["properties"]["allocation"]["items"]["properties"]["slice"]["pattern"]
    for admitted in ("WU-PR-07", "WU-DOC-01", "PR01", "PR07", "PR06a", "PR06b", "#668"):
        assert re.search(pattern, admitted) is not None, admitted
    for refused in ("PR-7", "PR7", "pr01", "WU-pr-07"):
        assert re.search(pattern, refused) is None, refused


@pytest.mark.parametrize(("binding", "code"), (("qa_rca", None), ("qa_report", "QA_RCA_UNBOUND"), ("summary", None)))
def test_v2_an_external_qa_rca_is_the_canonical_rca_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    binding: str,
    code: str | None,
) -> None:
    # Change Process Guide 0.4.1.2: a separate QA RCA uses audit/<prefix>_QA_RCA.md.
    source = _v2_source()
    source["qa_rca"] = {"summary_lines": ["Root causes: none beyond the recorded findings."]} if binding == "summary" else {"binding": binding}
    repo, source_rel = _init_v2_repo(tmp_path, source)
    if code is None:
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        report = (repo / CRD_REPORT_REL).read_text(encoding="utf-8")
        assert f"- {close_pack.NONCLAIM_FIXED_V2}" in report
        return
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"


@pytest.mark.parametrize(
    ("case", "code"),
    (
        ("verdict_pass", None),
        ("verdict_fail_not_satisfied", None),
        ("verdict_fail_satisfied", "DECISION_CONTRADICTION"),
        ("formal_posture", "SOURCE_SCHEMA_INVALID"),
        ("verdict_not_a_verdict", "SOURCE_SCHEMA_INVALID"),
    ),
)
def test_v2_satisfied_needs_a_pass_qa_verdict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: str,
    code: str | None,
) -> None:
    # CX7-20, PO-35-20 (Change Process Guide 3.5.2.1, "authorized decision"): the QA report's
    # verdict, as the source records it.
    source = _v2_source()
    if case.startswith("verdict_fail"):
        source["qa_verdict"] = "FAIL"
    if case == "verdict_fail_not_satisfied":
        source["closure_decision"]["decision"] = "NOT SATISFIED"
        source["follow_ups"] = ["Rerun QA to a PASS verdict before closure."]
    elif case == "formal_posture":
        source["closure_decision"]["posture"] = "formal_close_pack_completion"
    elif case == "verdict_not_a_verdict":
        source["qa_verdict"] = "pass, see the report"
    repo, source_rel = _init_v2_repo(tmp_path, source)
    if code is None:
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        report = (repo / CRD_REPORT_REL).read_text(encoding="utf-8")
        verdict = "FAIL" if case == "verdict_fail_not_satisfied" else "PASS"
        assert f"Authorized decision: the QA report HDE-CRD-0002 final QA Report v1.0, verdict `{verdict}`." in report
        assert "- Decision posture: review-trace-only" in report
        assert "formal close-pack completion" not in close_pack.DECISION_POSTURE_TEXT.values()
        return
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
    assert not (repo / CRD_REPORT_REL).exists()


@pytest.mark.parametrize(
    ("case", "code"),
    (
        ("mapped_pass_check", None),
        ("not_met_needs_no_check", None),
        ("non_primary_only", "ACCEPTANCE_EVIDENCE_UNBOUND"),
        ("unrelated_input", "ACCEPTANCE_EVIDENCE_UNBOUND"),
        ("check_does_not_map_the_criterion", "ACCEPTANCE_EVIDENCE_UNBOUND"),
        ("mapped_check_not_pass", "ACCEPTANCE_EVIDENCE_UNBOUND"),
        ("mapping_names_an_unrecorded_requirement", "REQUIREMENT_ID_UNBOUND"),
    ),
)
def test_v2_met_criteria_bind_a_mapped_passing_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: str,
    code: str | None,
) -> None:
    # CX7-21, PO-35-21 (Change Process Guide 3.5.2.1, "relied-upon checks or governed evidence";
    # Plan Templates, "Surface / D-goal mapping:").
    source = _v2_source()
    criteria = [str(item["criterion_id"]) for item in source["acceptance"]]
    if case in ("non_primary_only", "not_met_needs_no_check"):
        source["acceptance"][0]["evidence_bindings"] = ["qa_report"]
    elif case == "unrelated_input":
        source["acceptance"][0]["evidence_bindings"] = ["qa_manifest", "qa_report"]
    elif case == "check_does_not_map_the_criterion":
        source["qa_checks"][0]["criteria"] = criteria[1:]
    elif case == "mapping_names_an_unrecorded_requirement":
        source["qa_checks"][0]["criteria"] = [*criteria, "S99"]
    if case in ("not_met_needs_no_check", "mapped_check_not_pass"):
        source["closure_decision"]["decision"] = "NOT SATISFIED"
        source["follow_ups"] = ["Bind a passing check before closure."]
    if case == "not_met_needs_no_check":
        source["acceptance"][0]["result"] = "NOT_MET"
    repo, source_rel = _init_v2_repo(tmp_path, source)
    if case == "mapped_check_not_pass":
        _write_and_commit(
            repo,
            {
                _ledger_paths("HDE-CRD-0002")["qa_step_logs_manifest"]: _qa_ledger_text("HDE-CRD-0002", "FAIL_BEHAVIOR"),
                _primary_rel("HDE-CRD-0002"): _primary_text("FAIL_BEHAVIOR"),
            },
            "the mapped check failed",
        )
    if code is None:
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        return
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
    assert not (repo / CRD_REPORT_REL).exists()


_DRAINS = "# Drain targets\n\n- DEF-1: close-pack canon\n- DEF-2: close-pack canon\n- TI-002: close-pack canon\n"


@pytest.mark.parametrize(
    ("case", "code"),
    (
        ("doc_deltas_none", None),
        ("doc_deltas_enumerated", None),
        # CX7-16: arbitrary text is not a doc-deltas ledger.
        ("doc_deltas_arbitrary", "DOC_DELTAS_INVALID"),
        ("doc_deltas_none_and_entries", "DOC_DELTAS_INVALID"),
        ("doc_deltas_qa_copy_identical", None),
        ("doc_deltas_qa_copy_differs", "DOC_DELTAS_INVALID"),
        ("drain_targets_none_when_nothing_drains", None),
        ("drain_targets_arbitrary_when_nothing_drains", "DRAIN_TARGETS_INVALID"),
        ("drain_targets_none_beside_deferrals", "DRAIN_TARGETS_INVALID"),
    ),
)
def test_v2_supporting_ledgers_meet_their_minimum_content(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: str,
    code: str | None,
) -> None:
    # PO-35-12: HDE Mechanics Guide's doc-deltas minimum and HDE Schemas & Artifacts 1.2's
    # explicit-empty and QA-root byte-identity rules.
    source = _v2_source()
    if case.startswith("drain_targets_") and case.endswith("_when_nothing_drains"):
        source["deferrals"] = []
        source["tracked_issues"] = []
    repo, source_rel = _init_v2_repo(tmp_path, source)
    ledgers = _ledger_paths("HDE-CRD-0002")
    qa_copy = repo / "audit/qa/hde-crd-0002/00_meta/doc_deltas.md"
    texts = {
        "doc_deltas_none": ("doc_deltas", "# Doc deltas\n\nDoc Deltas: None\n"),
        "doc_deltas_enumerated": ("doc_deltas", "# Doc deltas\n\n- HDE Schemas & Artifacts 1.2: name the CRD prefix.\n"),
        "doc_deltas_arbitrary": ("doc_deltas", "this is not a doc-delta ledger\n"),
        "doc_deltas_none_and_entries": ("doc_deltas", "Doc Deltas: None\n\n- HDE Governance: name the CRD prefix.\n"),
        "drain_targets_none_when_nothing_drains": ("drain_targets", "# Drain targets\n\nDrain Targets: None\n"),
        "drain_targets_arbitrary_when_nothing_drains": ("drain_targets", "this is not a drain-targets ledger\n"),
        "drain_targets_none_beside_deferrals": ("drain_targets", _DRAINS + "\nDrain Targets: None\n"),
    }
    if case in texts:
        key, text = texts[case]
        (repo / ledgers[key]).write_text(text, encoding="utf-8")
    else:
        qa_copy.parent.mkdir(parents=True, exist_ok=True)
        copied = (repo / ledgers["doc_deltas"]).read_text(encoding="utf-8")
        qa_copy.write_text(copied if case.endswith("identical") else copied + "Drifted.\n", encoding="utf-8")
    _commit_all(repo, "ledger under test")
    if code is None:
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        return
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
    assert not (repo / CRD_REPORT_REL).exists()


_LEDGER_ENTRY = '"qa-01-setup":{"check_id":"qa-01-setup","log_path":"audit/qa/hde-crd-0002/checks/qa-01-setup/primary.log","status":"%s"}'
_LEDGER_CASES: dict[str, bytes] = {
    "canonical": ("{" + _LEDGER_ENTRY % "PASS" + "}\n").encode(),
    "duplicate_fail_then_pass": ("{" + _LEDGER_ENTRY % "FAIL_BEHAVIOR" + "," + _LEDGER_ENTRY % "PASS" + "}\n").encode(),
    "duplicate_pass_twice": ("{" + _LEDGER_ENTRY % "PASS" + "," + _LEDGER_ENTRY % "PASS" + "}\n").encode(),
    "indented": (json.dumps(json.loads("{" + _LEDGER_ENTRY % "PASS" + "}"), indent=2, sort_keys=True) + "\n").encode(),
    "unsorted_entry": b'{"qa-01-setup":{"status":"PASS","check_id":"qa-01-setup","log_path":"audit/qa/hde-crd-0002/checks/qa-01-setup/primary.log"}}\n',
    "no_final_lf": ("{" + _LEDGER_ENTRY % "PASS" + "}").encode(),
    "two_final_lf": ("{" + _LEDGER_ENTRY % "PASS" + "}\n\n").encode(),
    "crlf": ("{" + _LEDGER_ENTRY % "PASS" + "}\r\n").encode(),
    "bom": b"\xef\xbb\xbf" + ("{" + _LEDGER_ENTRY % "PASS" + "}\n").encode(),
    "empty": b"{}\n",
    "uppercase_check_id": b'{"QA-01":{"check_id":"QA-01","log_path":"audit/qa/hde-crd-0002/checks/QA-01/primary.log","status":"PASS"}}\n',
    "extra_entry_field": b'{"qa-01-setup":{"check_id":"qa-01-setup","log_path":"audit/qa/hde-crd-0002/checks/qa-01-setup/primary.log","note":"x","status":"PASS"}}\n',
}


@pytest.mark.parametrize("case", sorted(_LEDGER_CASES))
def test_v2_qa_ledger_read_agrees_with_the_harness_crd_family_check(tmp_path: Path, case: str) -> None:
    # PO-35-10: the writer accepts a QA ledger only in the harness's own bytes; the harness's
    # CRD family validator, over the same ledger and a valid primary, must agree.
    from tools.qa import qa_harness

    payload = _LEDGER_CASES[case]
    qa_root = tmp_path / "audit/qa/hde-crd-0002"
    (qa_root / "checks/qa-01-setup").mkdir(parents=True)
    (qa_root / "checks/qa-01-setup/primary.log").write_text(_primary_text("PASS"), encoding="utf-8")
    (qa_root / "qa_step_logs_manifest.json").write_bytes(payload)
    try:
        qa_harness.validate_crd_check_family(qa_harness.HarnessConfig(crd_id="HDE-CRD-0002", repo_root=tmp_path))
        shared = True
    except ValueError:
        shared = False
    try:
        close_pack._qa_ledger(payload, "hde-crd-0002")
        writer = True
    except close_pack.ClosePackError as exc:
        assert str(exc) == "QA_LEDGER_INVALID"
        writer = False
    assert writer == shared
    assert writer == (case == "canonical")


def _mutate(source: dict[str, object], case: str) -> None:
    if case == "unresolved_binding":
        source["acceptance"][0]["evidence_bindings"] = ["absent"]
    elif case == "requirement_not_recorded":
        source["acceptance"][0]["criterion_id"] = "S99"
    elif case == "duplicate_criterion":
        source["acceptance"][1]["criterion_id"] = "S01"
        source["acceptance"][1]["limitation"] = "A second entry for the same criterion."
    elif case == "satisfied_with_unmet":
        source["acceptance"][0]["result"] = "NOT_MET"
    elif case == "not_satisfied_without_follow_ups":
        source["closure_decision"]["decision"] = "NOT SATISFIED"
    elif case == "missing_close_run_pointer":
        source["pointers"].remove("audit/qa/hde-crd-0002/close/")
    elif case == "wrong_report_output":
        source["key_outputs"]["close_report"] = "audit/CRD-0002_close_report.md"
    elif case == "unbound_key_output":
        source["key_outputs"]["qa_rca"] = "evidence/not_bound.md"
    elif case == "adr_deferral_not_in_drain_targets":
        source["deferrals"][0]["id"] = "DEF-9"
    elif case == "adr_tracked_issue_not_in_drain_targets":
        source["tracked_issues"] = [{"id": "TI-009", "adr_status": "Closed without any drain mapping"}]
    elif case == "satisfied_omits_a_requirement":
        source["acceptance"].pop()
    elif case == "drain_target_deferral_not_in_drain_targets":
        source["deferrals"][1]["id"] = "DEF-8"
    elif case == "pointer_file_unresolved":
        source["pointers"].append("evidence/absent.md")
    elif case == "pointer_directory_unresolved":
        source["pointers"].append("evidence/absent/")
    elif case == "ledger_not_bound":
        source["evidence_inputs"] = [
            item for item in source["evidence_inputs"] if item["binding"] != "doc_deltas"
        ]


@pytest.mark.parametrize(
    ("case", "code"),
    (
        ("unresolved_binding", "BINDING_UNRESOLVED"),
        ("requirement_not_recorded", "REQUIREMENT_ID_UNBOUND"),
        ("duplicate_criterion", "ACCEPTANCE_AMBIGUOUS"),
        ("satisfied_with_unmet", "DECISION_CONTRADICTION"),
        ("not_satisfied_without_follow_ups", "DECISION_CONTRADICTION"),
        ("missing_close_run_pointer", "POINTER_MISSING"),
        ("wrong_report_output", "OUTPUT_BINDING_MISMATCH"),
        ("unbound_key_output", "OUTPUT_BINDING_MISMATCH"),
        ("adr_deferral_not_in_drain_targets", "DEFERRAL_UNBOUND"),
        ("adr_tracked_issue_not_in_drain_targets", "TRACKED_ISSUE_UNBOUND"),
        ("satisfied_omits_a_requirement", "REQUIREMENT_COVERAGE_INCOMPLETE"),
        ("drain_target_deferral_not_in_drain_targets", "DEFERRAL_UNBOUND"),
        ("pointer_file_unresolved", "POINTER_UNRESOLVED"),
        ("pointer_directory_unresolved", "POINTER_UNRESOLVED"),
        ("ledger_not_bound", "OUTPUT_BINDING_MISMATCH"),
    ),
)
def test_v2_semantic_refusals_write_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: str,
    code: str,
) -> None:
    source = _v2_source()
    _mutate(source, case)
    repo, source_rel = _init_v2_repo(tmp_path, source)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_v2_check_rejects_committed_bytes_that_differ_from_a_fresh_derivation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, source_rel = _init_v2_repo(tmp_path)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    _commit_all(repo, "commit v2 close pack")
    report = repo / CRD_REPORT_REL
    report.write_bytes(report.read_bytes().replace(b"SATISFIED", b"SATISFIED.", 1))
    _commit_all(repo, "commit an edited report")
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:REPORT_HASH_MISMATCH"
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_unknown_source_schema_version_keeps_the_v1_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _v2_source()
    source["schema_version"] = "close_candidate_source.v3"
    repo, source_rel = _init_v2_repo(tmp_path, source)
    assert _run(repo, monkeypatch, "--source", source_rel, "--write") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:SOURCE_SCHEMA_INVALID"


# --- HDE-EPIC041 CL-05 close-tooling repair: B-1 (Epic tracked-issue IDs) and B-2 (Epic close-run pointer) ---
EPIC041_TI = "ISSUE-EPIC041-TI-01"


def _epic041_with_ledger_ids(tmp_path: Path, source: dict[str, object], *ids: str) -> tuple[Path, str]:
    repo, source_rel = _init_v2_repo(tmp_path, source)
    drains = repo / _ledger_paths("HDE-EPIC041")["drain_targets"]
    drains.write_text(drains.read_text(encoding="utf-8") + "".join(f"- {i}: tracked issue\n" for i in ids), encoding="utf-8")
    _commit_all(repo, "name the tracked issues in the drain-targets ledger")
    return repo, source_rel


def test_b1_schema_admits_epic_scoped_tracked_issue_ids_and_keeps_the_ti_form() -> None:
    schema = json.loads((ROOT / close_pack.SCHEMA_V2_REL).read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    for identifier, valid in (
        ("TI-002", True),
        (EPIC041_TI, True),
        ("ISSUE-EPIC041-TI-07", True),
        ("TI-01", False),
        ("ISSUE-CRD-0002-TI-01", False),
        ("ISSUE-EPIC41-TI-01", False),
        ("ISSUE-EPIC041-TI-1", False),
        ("ISSUE-EPIC041-TI-01-X", False),
    ):
        source = _v2_source("HDE-EPIC041")
        source["tracked_issues"] = [{"id": identifier, "adr_status": "Completed under this epic"}]
        assert validator.is_valid(source) is valid, identifier


def test_b1_epic_scoped_tracked_issue_renders_as_an_adr_status_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _v2_source("HDE-EPIC041")
    source["tracked_issues"] = [{"id": EPIC041_TI, "adr_status": "Completed under this epic"}]
    repo, source_rel = _epic041_with_ledger_ids(tmp_path, source, EPIC041_TI)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    report = (repo / "audit/EPIC-041_close_report.md").read_text(encoding="utf-8")
    assert f"- {EPIC041_TI} ADR status line: Completed under this epic" in report
    _commit_all(repo, "commit epic v2 close pack")
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0


@pytest.mark.parametrize("identifier", ("ISSUE-EPIC040-TI-01", "ISSUE-EPIC042-TI-01"))
def test_b1_epic_scoped_tracked_issue_of_another_epic_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], identifier: str
) -> None:
    source = _v2_source("HDE-EPIC041")
    source["tracked_issues"] = [{"id": identifier, "adr_status": "Completed under this epic"}]
    repo, source_rel = _epic041_with_ledger_ids(tmp_path, source, identifier)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:TRACKED_ISSUE_UNBOUND"
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_b2_epic_may_point_to_its_own_close_run_directory_before_it_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _v2_source("HDE-EPIC041")
    source["pointers"].append("audit/qa/hde-epic041/close/")
    repo, source_rel = _init_v2_repo(tmp_path, source)
    assert not (repo / "audit/qa/hde-epic041/close").exists()
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    report = (repo / "audit/EPIC-041_close_report.md").read_text(encoding="utf-8")
    assert "- `audit/qa/hde-epic041/close/`" in report
    _commit_all(repo, "commit epic v2 close pack")
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0


@pytest.mark.parametrize(
    "pointer", ("audit/qa/hde-epic040/close/", "audit/qa/hde-crd-0002/close/", "audit/qa/hde-epic041/closed/")
)
def test_b2_an_absent_close_run_directory_of_another_change_stays_unresolved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], pointer: str
) -> None:
    source = _v2_source("HDE-EPIC041")
    source["pointers"].append(pointer)
    repo, source_rel = _init_v2_repo(tmp_path, source)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:POINTER_UNRESOLVED"
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_b2_an_epic_close_run_pointer_stays_optional(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _v2_source("HDE-EPIC041")
    assert "audit/qa/hde-epic041/close/" not in source["pointers"]
    repo, source_rel = _init_v2_repo(tmp_path, source)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0


# --- HDE-CRD-0003 S15 (HDE Build Notes 2.9): governance documents bound at the written commit ---


def _governance_rewrite(repo: Path, manifest_rel: str, mutate: object) -> None:
    """Rewrite a committed manifest's governance block in canonical bytes, then commit."""
    path = repo / manifest_rel
    manifest = json.loads(path.read_text(encoding="utf-8"))
    mutate(manifest["governance"])  # type: ignore[operator]
    _write_json(path, manifest)
    _commit_all(repo, "rewrite the committed governance block")


def _exact_governance(repo: Path, commit: str) -> dict[str, object]:
    block: dict[str, object] = {"commit": commit}
    for key, rel in (
        ("decision_record", close_pack.GOVERNANCE_DECISION_RECORD_REL),
        ("source_schema", close_pack.SCHEMA_V2_REL),
    ):
        payload = subprocess.run(
            ("git", "cat-file", "blob", f"{commit}:{rel}"), cwd=repo, capture_output=True, check=True
        ).stdout
        block[key] = {"path": rel, "sha256": hashlib.sha256(payload).hexdigest(), "size_bytes": len(payload)}
    return block


def _amend_governance_copies(repo: Path) -> None:
    record = repo / close_pack.GOVERNANCE_DECISION_RECORD_REL
    record.write_text(record.read_text(encoding="utf-8") + "\nA later amendment of this record.\n", encoding="utf-8")
    schema_path = repo / close_pack.SCHEMA_V2_REL
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    schema["description"] = f"{schema.get('description', '')} (later amendment)"
    schema_path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    _commit_all(repo, "amend the decision record and the v2 schema")


@pytest.mark.parametrize("change_id", ["HDE-CRD-0002", "HDE-EPIC041"])
def test_s15_amending_the_governance_documents_keeps_both_packs_checkable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], change_id: str
) -> None:
    repo, source_rel = _init_v2_repo(tmp_path, _v2_source(change_id))
    report_rel, manifest_rel = close_pack._derived_paths_v2(change_id)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    _commit_all(repo, "commit the close pack")
    _amend_governance_copies(repo)
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0
    capsys.readouterr()

    # Each pack still detects any change to its own artifacts.
    pack_head = _git(repo, "rev-parse", "HEAD")
    report = repo / report_rel
    report.write_bytes(report.read_bytes().replace(b"## Key outputs\n", b"## Key outputs \n", 1))
    _commit_all(repo, "change the close report")
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:REPORT_HASH_MISMATCH"

    _git(repo, "reset", "--hard", pack_head)
    manifest = json.loads((repo / manifest_rel).read_text(encoding="utf-8"))
    manifest["nonclaims"] = manifest["nonclaims"][::-1]
    _write_json(repo / manifest_rel, manifest)
    _commit_all(repo, "change the close manifest")
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:MANIFEST_BINDING_MISMATCH"


def test_s15_a_shallow_checkout_fails_closed_in_both_modes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, source_rel = _init_v2_repo(tmp_path)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    _commit_all(repo, "commit the close pack")
    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "--quiet", "--depth", "1", "--no-local", repo.as_uri(), str(shallow))
    _git(shallow, "remote", "remove", "origin")
    _git(shallow, "config", "maintenance.auto", "false")
    _git(shallow, "config", "gc.auto", "0")
    assert (shallow / ".git/shallow").is_file()
    before = {rel: (shallow / rel).read_bytes() for rel in (CRD_REPORT_REL, CRD_MANIFEST_REL)}
    assert _run(shallow, monkeypatch, "--source", source_rel, "--check") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:GOVERNANCE_HISTORY_SHALLOW"
    # Both check modes refuse it: the write-commit read and the current-tree read (HDE-CRD-0004 S08).
    assert _run(shallow, monkeypatch, "--source", source_rel, "--check", "--current-tree") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:GOVERNANCE_HISTORY_SHALLOW"
    head = _git(shallow, "rev-parse", "HEAD")
    assert _run(shallow, monkeypatch, "--source", source_rel, "--write", "--governance-commit", head) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:GOVERNANCE_HISTORY_SHALLOW"
    assert {rel: (shallow / rel).read_bytes() for rel in before} == before


@pytest.mark.parametrize("case", ["absent", "not_ancestor", "bytes_mismatch", "block_absent"])
def test_s15_check_refuses_an_unverifiable_governance_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    repo, source_rel = _init_v2_repo(tmp_path)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    _commit_all(repo, "commit the close pack")
    if case == "absent":
        _governance_rewrite(repo, CRD_MANIFEST_REL, lambda block: block.update(commit="1" * 40))
        expected = "GOVERNANCE_COMMIT_ABSENT"
    elif case == "not_ancestor":
        pack_head = _git(repo, "rev-parse", "HEAD")
        _git(repo, "checkout", "--quiet", "-b", "side", "HEAD~1")
        (repo / "side.txt").write_text("side\n", encoding="utf-8")
        _commit_all(repo, "a commit that is not an ancestor")
        side = _git(repo, "rev-parse", "HEAD")
        _git(repo, "checkout", "--quiet", "--detach", pack_head)
        _governance_rewrite(repo, CRD_MANIFEST_REL, lambda block: block.update(_exact_governance(repo, side)))
        expected = "GOVERNANCE_COMMIT_NOT_ANCESTOR"
    elif case == "bytes_mismatch":
        _governance_rewrite(
            repo, CRD_MANIFEST_REL, lambda block: block["decision_record"].update(sha256="0" * 64)
        )
        expected = "GOVERNANCE_BINDING_MISMATCH"
    else:
        path = repo / CRD_MANIFEST_REL
        manifest = json.loads(path.read_text(encoding="utf-8"))
        del manifest["governance"]
        _write_json(path, manifest)
        _commit_all(repo, "drop the governance block")
        expected = "GOVERNANCE_BINDING_ABSENT"
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{expected}"
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all", "--ignored") == ""


@pytest.mark.parametrize("mode", ["write", "check"])
def test_s15_the_source_must_validate_against_the_schema_at_the_bound_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], mode: str
) -> None:
    repo, source_rel = _init_v2_repo(tmp_path)
    schema_path = repo / close_pack.SCHEMA_V2_REL
    original = schema_path.read_bytes()
    schema = json.loads(original)
    schema["properties"]["change_id"]["pattern"] = "^HDE-NEVER$"
    schema_path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    _commit_all(repo, "a schema that rejects the source")
    rejecting = _git(repo, "rev-parse", "HEAD")
    schema_path.write_bytes(original)
    _commit_all(repo, "restore the schema")
    if mode == "write":
        assert _run(repo, monkeypatch, "--source", source_rel, "--write", "--governance-commit", rejecting) == 1
        assert not (repo / CRD_MANIFEST_REL).exists()
    else:
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        _commit_all(repo, "commit the close pack")
        _governance_rewrite(repo, CRD_MANIFEST_REL, lambda block: block.update(_exact_governance(repo, rejecting)))
        assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:SOURCE_SCHEMA_INVALID"


def test_s15_write_option_is_required_validated_and_v2_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, source_rel = _init_v2_repo(tmp_path / "v2")
    head = _git(repo, "rev-parse", "HEAD")
    assert _run(repo, monkeypatch, "--source", source_rel, "--write") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:GOVERNANCE_COMMIT_REQUIRED"
    tree = _git(repo, "rev-parse", "HEAD^{tree}")
    blob = _git(repo, "rev-parse", f"HEAD:{close_pack.SCHEMA_V2_REL}")
    for value in (head[:12], head.upper(), "z" * 40, tree, blob):
        assert _run(repo, monkeypatch, "--source", source_rel, "--write", "--governance-commit", value) == 1
        assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:GOVERNANCE_COMMIT_INVALID"
    assert _run(repo, monkeypatch, "--source", source_rel, "--write", "--governance-commit", "2" * 40) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:GOVERNANCE_COMMIT_ABSENT"
    (repo / close_pack.GOVERNANCE_DECISION_RECORD_REL).unlink()
    _commit_all(repo, "a commit without the decision record")
    without_record = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "--quiet", head, "--", close_pack.GOVERNANCE_DECISION_RECORD_REL)
    _commit_all(repo, "restore the decision record")
    assert _run(repo, monkeypatch, "--source", source_rel, "--write", "--governance-commit", without_record) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:GOVERNANCE_DOCUMENT_MISSING"
    assert not (repo / CRD_MANIFEST_REL).exists() and not (repo / CRD_REPORT_REL).exists()
    for arguments in (
        ["--source", source_rel, "--check", "--governance-commit", head],
        ["--source", source_rel, "--write", "--governance-commit", head, "--governance-commit", head],
    ):
        with pytest.raises(SystemExit) as raised:
            _run(repo, monkeypatch, *arguments)
        assert raised.value.code == 2
        assert "--governance-commit" in capsys.readouterr().err

    v1_repo = _init_repo(tmp_path / "v1")
    v1_head = _git(v1_repo, "rev-parse", "HEAD")
    assert _run(v1_repo, monkeypatch, "--source", SOURCE_REL, "--write", "--governance-commit", v1_head) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:GOVERNANCE_COMMIT_UNEXPECTED"
    assert not (v1_repo / REPORT_REL).exists()


@pytest.mark.parametrize("mode", ["write", "check"])
def test_s15_v2_modes_read_the_governance_commit_without_a_git_subprocess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    repo, source_rel = _init_v2_repo(tmp_path)
    head = _git(repo, "rev-parse", "HEAD")
    arguments = ["--source", source_rel, "--write", "--governance-commit", head]
    if mode == "check":
        assert _run(repo, monkeypatch, *arguments) == 0
        _commit_all(repo, "commit the close pack")
        arguments = ["--source", source_rel, "--check"]

    def reject_git_subprocess(*_args: object, **_kwargs: object) -> bytes:
        raise AssertionError(f"{mode} mode attempted a subprocess")

    monkeypatch.setattr(subprocess, "run", reject_git_subprocess)
    assert _run(repo, monkeypatch, *arguments) == 0


def test_s15_an_evidence_input_naming_the_decision_record_binds_it_at_the_governance_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _v2_source()
    source["evidence_inputs"].append(  # type: ignore[union-attr]
        {"binding": "close_pack_adr", "path": close_pack.GOVERNANCE_DECISION_RECORD_REL}
    )
    source["later_drain_statements"][0]["evidence_bindings"].append("close_pack_adr")  # type: ignore[index]
    repo, source_rel = _init_v2_repo(tmp_path, source)
    bound = (repo / close_pack.GOVERNANCE_DECISION_RECORD_REL).read_bytes()
    _amend_governance_copies(repo)
    bound_commit = _git(repo, "rev-parse", "HEAD~1")
    assert _run(repo, monkeypatch, "--source", source_rel, "--write", "--governance-commit", bound_commit) == 0
    manifest = json.loads((repo / CRD_MANIFEST_REL).read_text(encoding="utf-8"))
    record = {
        "path": close_pack.GOVERNANCE_DECISION_RECORD_REL,
        "sha256": hashlib.sha256(bound).hexdigest(),
        "size_bytes": len(bound),
    }
    assert manifest["governance"]["commit"] == bound_commit
    assert manifest["governance"]["decision_record"] == record
    assert {"binding": "close_pack_adr", **record} in manifest["inputs"]["evidence"]
    assert (repo / close_pack.GOVERNANCE_DECISION_RECORD_REL).read_bytes() != bound
    _commit_all(repo, "commit the close pack")
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0


# --- HDE-EPIC042 CL-05 close-tooling repair: B-1 (the epic acceptance map and its viability log) ---
# The approved Specification lists the epic acceptance map and its viability log among the
# close-pack artifacts (Plan Templates, Specification Preflight B); before this repair no
# canonical writer produced them, so a source naming them could only fail (INPUT_UNTRACKED).
EPIC_MAP_REL = "docs/acceptance_map_epic041.json"
EPIC_VIABILITY_REL = "audit/qa/hde-epic041/acceptance_map_viability.log"


def _epic_source_with_acceptance_map() -> dict[str, object]:
    source = _v2_source("HDE-EPIC041")
    source["evidence_inputs"] += [  # type: ignore[operator]
        {"binding": "acceptance_map", "path": EPIC_MAP_REL},
        {"binding": "acceptance_map_viability", "path": EPIC_VIABILITY_REL},
    ]
    source["key_outputs"]["acceptance_map"] = EPIC_MAP_REL  # type: ignore[index]
    source["key_outputs"]["acceptance_map_viability"] = EPIC_VIABILITY_REL  # type: ignore[index]
    source["pointers"] += [EPIC_MAP_REL, EPIC_VIABILITY_REL]  # type: ignore[operator]
    return source


def _init_epic_map_repo(tmp_path: Path, source: dict[str, object] | None = None) -> tuple[Path, str]:
    repo, source_rel = _init_v2_repo(tmp_path, source or _epic_source_with_acceptance_map())
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs/README.md").write_text("Docs home.\n", encoding="utf-8")
    _commit_all(repo, "the docs home the acceptance map is written into")
    return repo, source_rel


def _run_map_write(repo: Path, monkeypatch: pytest.MonkeyPatch, source_rel: str) -> int:
    head = _git(repo, "rev-parse", "HEAD")
    return _run(
        repo, monkeypatch, "--source", source_rel, "--write", "--acceptance-map", "--governance-commit", head
    )


def test_b1_042_reproduces_the_missing_writer_and_writes_a_viable_tokenless_map(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, source_rel = _init_epic_map_repo(tmp_path)
    # The defect: the close pack cannot be written while nothing writes the pair it names.
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:INPUT_UNTRACKED"
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""
    # The fix: the writer's --acceptance-map write produces exactly the two files.
    assert _run_map_write(repo, monkeypatch, source_rel) == 0
    assert capsys.readouterr().out.strip() == (
        f"EPIC_CLOSE_PACK_ACCEPTANCE_MAP_WRITE_OK:{EPIC_MAP_REL}:{EPIC_VIABILITY_REL}"
    )
    status = _git(repo, "status", "--porcelain=v1", "--untracked-files=all").splitlines()
    assert sorted(status) == sorted([f"?? {EPIC_MAP_REL}", f"?? {EPIC_VIABILITY_REL}"])
    map_bytes = (repo / EPIC_MAP_REL).read_bytes()
    document = json.loads(map_bytes)
    assert map_bytes == (json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
    assert document["epic_id"] == "HDE-EPIC041"
    assert document["tokens"] == []
    assert document["acceptance_claims_mode"] == "exact_source_requirement_rows_no_token_roster"
    assert set(document["nonclaims"].values()) == {False}
    requirement_ids = [row[0] for row in _requirement_rows("HDE-EPIC041")]
    assert [row["criterion_id"] for row in document["criteria"]] == requirement_ids
    for row in document["criteria"]:
        assert row["passing_checks"] == ["qa-01-setup"]
        primary = next(item for item in row["evidence"] if item["binding"] == "qa_primary")
        assert primary["status"] == "PASS"
        assert primary["sha256"] == hashlib.sha256((repo / primary["path"]).read_bytes()).hexdigest()
    log = (repo / EPIC_VIABILITY_REL).read_text(encoding="utf-8")
    assert f"acceptance_map_sha256={hashlib.sha256(map_bytes).hexdigest()}\n" in log
    assert "token_roster=none\n" in log
    assert f"requirement_coverage={len(requirement_ids)}/{len(requirement_ids)}\n" in log
    assert log.endswith("nonclaim:runtime_conformance_claimed=false\n")
    assert "\nsummary:PASS\n" in log
    for rel in (EPIC_MAP_REL, EPIC_VIABILITY_REL):
        assert stat.S_IMODE((repo / rel).stat().st_mode) == close_pack.OUTPUT_MODE
    # The pair is then a tracked input of the close pack, bound as key outputs.
    _commit_all(repo, "commit the acceptance map and viability log")
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    manifest = json.loads((repo / "audit/EPIC-041_MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["key_outputs"]["acceptance_map"] == EPIC_MAP_REL
    assert manifest["key_outputs"]["acceptance_map_viability"] == EPIC_VIABILITY_REL
    report = (repo / "audit/EPIC-041_close_report.md").read_text(encoding="utf-8")
    assert f"- `{EPIC_MAP_REL}`" in report and f"- `{EPIC_VIABILITY_REL}`" in report
    _commit_all(repo, "commit the close pack")
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0


def test_b1_042_write_is_deterministic_across_fresh_repositories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outputs = []
    for name in ("first", "second"):
        repo, source_rel = _init_epic_map_repo(tmp_path / name)
        assert _run_map_write(repo, monkeypatch, source_rel) == 0
        outputs.append(((repo / EPIC_MAP_REL).read_bytes(), (repo / EPIC_VIABILITY_REL).read_bytes()))
    assert outputs[0] == outputs[1]


def test_b1_042_a_stale_pair_is_refused_by_write_and_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, source_rel = _init_epic_map_repo(tmp_path)
    assert _run_map_write(repo, monkeypatch, source_rel) == 0
    _commit_all(repo, "commit the pair")
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    _commit_all(repo, "commit the close pack")
    log = repo / EPIC_VIABILITY_REL
    log.write_text(log.read_text(encoding="utf-8").replace("summary:PASS", "summary:FAIL"), encoding="utf-8")
    _commit_all(repo, "tamper with the viability log")
    capsys.readouterr()
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:ACCEPTANCE_MAP_STALE"
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:ACCEPTANCE_MAP_STALE"


def test_b1_042_the_pair_is_never_rewritten_once_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, source_rel = _init_epic_map_repo(tmp_path)
    assert _run_map_write(repo, monkeypatch, source_rel) == 0
    # Untracked output left in the tree: a dirty tree.
    assert _run_map_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:DIRTY_TREE"
    _commit_all(repo, "commit the pair")
    assert _run_map_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:ACCEPTANCE_MAP_PRESENT"
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def _mutated(mutation: str) -> dict[str, object]:
    source = _epic_source_with_acceptance_map()
    if mutation == "one_key":
        del source["key_outputs"]["acceptance_map_viability"]  # type: ignore[attr-defined]
    elif mutation == "wrong_path":
        source["key_outputs"]["acceptance_map"] = "docs/acceptance_map_epic041_v2.json"  # type: ignore[index]
    elif mutation == "unbound":
        source["evidence_inputs"] = [  # type: ignore[assignment]
            item for item in source["evidence_inputs"] if item["binding"] != "acceptance_map"  # type: ignore[attr-defined]
        ]
    elif mutation == "self_binding":
        source["acceptance"][0]["evidence_bindings"].append("acceptance_map")  # type: ignore[index]
    return source


@pytest.mark.parametrize(
    ("mutation", "code"),
    (
        ("one_key", "ACCEPTANCE_MAP_INCOMPLETE"),
        ("wrong_path", "ACCEPTANCE_MAP_PATH_INVALID"),
        ("unbound", "OUTPUT_BINDING_MISMATCH"),
        ("self_binding", "ACCEPTANCE_MAP_SELF_BINDING"),
    ),
)
def test_b1_042_malformed_requests_are_refused_without_outputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], mutation: str, code: str
) -> None:
    repo, source_rel = _init_epic_map_repo(tmp_path, _mutated(mutation))
    assert _run_map_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_b1_042_a_crd_cannot_name_an_epic_acceptance_map(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _v2_source()
    source["key_outputs"]["acceptance_map"] = "docs/acceptance_map_crd0002.json"  # type: ignore[index]
    source["key_outputs"]["acceptance_map_viability"] = "audit/qa/hde-crd-0002/acceptance_map_viability.log"  # type: ignore[index]
    repo, source_rel = _init_v2_repo(tmp_path, source)
    assert _run_map_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:ACCEPTANCE_MAP_EPIC_ONLY"


def test_b1_042_a_source_without_the_pair_keeps_the_close_pack_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, source_rel = _init_v2_repo(tmp_path, _v2_source("HDE-EPIC041"))
    assert _run_map_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:ACCEPTANCE_MAP_NOT_REQUESTED"
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    assert not (repo / EPIC_MAP_REL).exists() and not (repo / EPIC_VIABILITY_REL).exists()


def test_b1_042_acceptance_map_applies_to_write_only() -> None:
    with pytest.raises(SystemExit) as raised:
        close_pack._parse_args(["--source", "audit/x.json", "--check", "--acceptance-map"])
    assert raised.value.code == 2


# HDE-CRD-0004 S08: a committed close pack is checked against its bound inputs at the commit
# at which it was written; the pack being written keeps the current-tree check (--current-tree).


def _s08_committed_pack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> tuple[Path, str, str, str]:
    """A committed v2 pack: a CRD pack, or an Epic pack that names the acceptance-map pair."""
    if kind == "epic_with_map":
        repo, source_rel = _init_epic_map_repo(tmp_path)
        assert _run_map_write(repo, monkeypatch, source_rel) == 0
        _commit_all(repo, "commit the acceptance-map pair")
        change_id = "HDE-EPIC041"
    else:
        repo, source_rel = _init_v2_repo(tmp_path)
        change_id = "HDE-CRD-0002"
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0
    _commit_all(repo, "commit the close pack")
    report_rel, manifest_rel = close_pack._derived_paths_v2(change_id)
    return repo, source_rel, report_rel, manifest_rel


def _s08_rederive_bound_evidence(repo: Path) -> None:
    # The observed case: a later change re-derives an evidence record a closed pack binds
    # (HDE-EPIC043's cut re-derived HDE-EPIC042 evidence; HDE-EPIC043-ADR-01 section 2 item 5).
    report = repo / "evidence/qa_report.md"
    report.write_text(report.read_text(encoding="utf-8") + "Re-derived by a later change.\n", encoding="utf-8")
    _commit_all(repo, "a later change re-derives bound evidence")


@pytest.mark.parametrize("kind", ["crd", "epic_with_map"])
def test_s08_a_bound_input_rederived_after_the_write_commit_keeps_the_pack_checkable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    repo, source_rel, report_rel, manifest_rel = _s08_committed_pack(tmp_path, monkeypatch, kind)
    _s08_rederive_bound_evidence(repo)
    capsys.readouterr()
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all", "--ignored") == ""
    capsys.readouterr()
    drifted_head = _git(repo, "rev-parse", "HEAD")

    # A change to one of the pack's own artifacts is still refused.
    own_artifacts = {
        report_rel: (b"## Key outputs\n", b"## Key outputs \n", "REPORT_HASH_MISMATCH"),
        manifest_rel: (None, None, "MANIFEST_BINDING_MISMATCH"),
    }
    if kind == "epic_with_map":
        own_artifacts[EPIC_VIABILITY_REL] = (b"summary:PASS", b"summary:FAIL", "ACCEPTANCE_MAP_STALE")
    for rel, (old, new, expected) in own_artifacts.items():
        _git(repo, "reset", "--quiet", "--hard", drifted_head)
        # git writes the files it restores under the process umask; the tool requires OUTPUT_MODE.
        for own_rel in own_artifacts:
            os.chmod(repo / own_rel, close_pack.OUTPUT_MODE)
        path = repo / rel
        if old is None:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            manifest["nonclaims"] = manifest["nonclaims"][::-1]
            _write_json(path, manifest)
        else:
            payload = path.read_bytes()
            assert old in payload
            path.write_bytes(payload.replace(old, new, 1))
        _commit_all(repo, f"change {rel}")
        assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 1
        assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{expected}"
        assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all", "--ignored") == ""


@pytest.mark.parametrize("kind", ["crd", "epic_with_map"])
def test_s08_current_tree_keeps_verifying_the_pack_being_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    repo, source_rel, _, _ = _s08_committed_pack(tmp_path, monkeypatch, kind)
    capsys.readouterr()
    assert _run(repo, monkeypatch, "--source", source_rel, "--check", "--current-tree") == 0
    capsys.readouterr()
    # The close pull request's input changes after its pack was written: the current-tree
    # check refuses it, as the check did before HDE-CRD-0004.
    _s08_rederive_bound_evidence(repo)
    assert _run(repo, monkeypatch, "--source", source_rel, "--check", "--current-tree") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:MANIFEST_BINDING_MISMATCH"
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all", "--ignored") == ""


def test_s08_the_governance_commit_may_precede_the_write_commits_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # main moved while the close was open: the governance commit is the close pull request's
    # base, and another merge lands before the pack's squash commit.
    repo, source_rel = _init_v2_repo(tmp_path)
    governance_commit = _git(repo, "rev-parse", "HEAD")
    (repo / "another_merge.txt").write_text("Another pull request merged meanwhile.\n", encoding="utf-8")
    _commit_all(repo, "another merge on main")
    assert _run(repo, monkeypatch, "--source", source_rel, "--write", "--governance-commit", governance_commit) == 0
    _commit_all(repo, "commit the close pack")
    assert _git(repo, "rev-parse", "HEAD^") != governance_commit
    capsys.readouterr()
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0


def test_s08_current_tree_applies_to_check_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, source_rel = _init_v2_repo(tmp_path / "v2")
    head = _git(repo, "rev-parse", "HEAD")
    for arguments in (
        ["--source", source_rel, "--write", "--governance-commit", head, "--current-tree"],
        ["--source", source_rel, "--check", "--current-tree", "--current-tree"],
    ):
        with pytest.raises(SystemExit) as raised:
            _run(repo, monkeypatch, *arguments)
        assert raised.value.code == 2
        assert "--current-tree" in capsys.readouterr().err
    assert not (repo / CRD_MANIFEST_REL).exists() and not (repo / CRD_REPORT_REL).exists()

    # A v1 source keeps its current-tree check, with or without the option.
    v1_repo = _init_repo(tmp_path / "v1")
    _generate_and_commit(v1_repo, monkeypatch)
    capsys.readouterr()
    assert _run(v1_repo, monkeypatch, "--source", SOURCE_REL, "--check", "--current-tree") == 0
    assert _run(v1_repo, monkeypatch, "--source", SOURCE_REL, "--check") == 0


# HDE-CRD-0005 S10: an untracked path that the `.gitignore` files tracked at the checked commit
# ignore is not a change, so the check and the writer run in a checkout where `pip install -e .`
# ran. Every fixture commits the repository's own two ignore files.

S10_IGNORE_FILES = (".gitignore", ".audit_src/.gitignore")
# What `pip install -e .`, pytest and a virtual environment leave in a checkout.
S10_INSTALLED_ARTIFACTS = (
    "__pycache__/x.cpython-312.pyc",
    "evidence/__pycache__/y.cpython-312.pyc",
    "glow_hdengine.egg-info/PKG-INFO",
    ".pytest_cache/v/cache/nodeids",
    ".venv/bin/python",
    "build/lib/x.py",
)


def _s10_commit_ignore_files(repo: Path, extra: bytes = b"") -> None:
    for rel in S10_IGNORE_FILES:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes((ROOT / rel).read_bytes() + (extra if rel == ".gitignore" else b""))
    _git(repo, "add", *S10_IGNORE_FILES)
    _git(repo, "commit", "-m", "the repository's ignore files")


def _s10_seed(repo: Path, paths: tuple[str, ...]) -> dict[str, bytes]:
    seeded = {}
    for rel in paths:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes(f"seeded {rel}\n".encode("ascii"))
        seeded[rel] = (repo / rel).read_bytes()
    return seeded


def _s10_isolated_git(repo: Path, tmp_path: Path, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    """git with no system, global or local excludes: only the fixture's own ignore files apply."""
    empty = tmp_path / "s10-empty"
    empty.write_text("", encoding="utf-8")
    (repo / ".git/info").mkdir(exist_ok=True)
    (repo / ".git/info/exclude").write_text("", encoding="utf-8")
    environment = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(empty)}
    return subprocess.run(
        ("git", "-c", f"core.excludesFile={empty}", "-c", "core.ignoreCase=false", *args),
        cwd=repo, input=stdin, capture_output=True, text=True, check=False, env=environment,
    )


def _s10_git_ignored(repo: Path, tmp_path: Path, paths: list[str]) -> set[str]:
    completed = _s10_isolated_git(
        repo, tmp_path, "check-ignore", "--no-index", "--stdin", "-z", stdin="\0".join(paths) + "\0"
    )
    assert completed.returncode in {0, 1}, completed.stderr
    return set(filter(None, completed.stdout.split("\0")))


def _s10_candidates(base: str, line: str) -> list[tuple[str, str, bool]]:
    """(path, kind, positive) candidates for one rule line: a path it ignores, and near-misses."""
    directory_only = line.endswith("/")
    body = line[:-1] if directory_only else line
    anchored = body.startswith("/") or "/" in body.lstrip("/")
    body = body.lstrip("/")
    prefix = f"{base}/" if base else ""
    literals = [body.replace("*", "x")]
    if body.startswith("*"):
        literals.append("." + body.replace("*", "x", 1).replace("*", "x"))  # `*` matches a leading dot
    kind = "directory" if directory_only else "file"
    candidates = []
    for literal in literals:
        candidates.append((prefix + literal, kind, True))
        # Unanchored: matched at any depth. Anchored: a near-miss under another directory.
        candidates.append((prefix + "nested/" + literal, kind, not anchored))
        if directory_only:
            candidates.append((prefix + "nested_file/" + literal, "file", False))
    return candidates


def test_s10_detector_matches_git_check_ignore_on_the_repository_ignore_files(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _s10_commit_ignore_files(repo)
    candidates: dict[str, str] = {}
    positives: set[str] = set()
    for rel in S10_IGNORE_FILES:
        base = "" if "/" not in rel else rel.rsplit("/", 1)[0]
        for line in (ROOT / rel).read_text(encoding="ascii").split("\n"):
            if not line or line.startswith("#"):
                continue
            for path, kind, positive in _s10_candidates(base, line):
                if any(path.startswith(other + "/") or other.startswith(path + "/") for other in candidates):
                    continue
                if candidates.setdefault(path, kind) == kind and positive:
                    positives.add(path)
    # Near-misses no single line produces: the nested file's base, and a symlink named like a
    # directory-only rule, which git never treats as a directory.
    candidates.update({"audit/keep.txt": "file", ".audit_src/sub/audit/r": "file", "plain.txt": "file"})
    positives.add(".audit_src/sub/audit/r")
    for path, kind in candidates.items():
        target = repo / path
        if kind == "directory":
            (target / "f").parent.mkdir(parents=True, exist_ok=True)
            (target / "f").write_text("artifact\n", encoding="utf-8")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("artifact\n", encoding="utf-8")
    (repo / "nested_link").mkdir()
    (repo / "nested_link/build").symlink_to("../plain.txt")

    tracked = set(_git(repo, "ls-files").splitlines())
    tracked_directories = {str(PurePosixPath(rel).parents[i]) for rel in tracked for i in range(len(PurePosixPath(rel).parents) - 1)}
    untracked = sorted(
        rel
        for rel in (Path(directory, name).relative_to(repo).as_posix() for directory, directories, files in os.walk(repo) for name in directories + files)
        if rel != ".git" and not rel.startswith(".git/") and rel not in tracked and rel not in tracked_directories
    )
    ignored = _s10_git_ignored(repo, tmp_path, untracked)
    assert positives <= ignored  # every line of both files is exercised by a path git ignores
    assert "nested_link/build" not in ignored and "audit/keep.txt" not in ignored

    changes = close_pack._worktree_changes(repo, close_pack._establish_git_context(repo))
    assert changes == set(untracked) - ignored
    assert changes  # the near-misses are reported


@pytest.mark.parametrize("kind", ["v1", "epic_with_map"])
def test_s10_installed_checkout_artifacts_dirty_neither_the_writer_nor_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    if kind == "v1":
        repo, source_rel = _init_repo(tmp_path), SOURCE_REL
        _s10_commit_ignore_files(repo)
        seeded = _s10_seed(repo, S10_INSTALLED_ARTIFACTS)
        assert _run(repo, monkeypatch, "--source", source_rel, "--write") == 0
        assert set(_git(repo, "status", "--porcelain=v1", "--untracked-files=all").splitlines()) == {
            f"?? {REPORT_REL}", f"?? {MANIFEST_REL}"
        }
        _commit_all(repo, "commit the close pack")
    else:
        repo, source_rel = _init_epic_map_repo(tmp_path)
        _s10_commit_ignore_files(repo)
        seeded = _s10_seed(repo, S10_INSTALLED_ARTIFACTS)
        assert _run_map_write(repo, monkeypatch, source_rel) == 0
        _commit_all(repo, "commit the acceptance-map pair")
        assert _run_v2_write(repo, monkeypatch, source_rel) == 0
        _commit_all(repo, "commit the close pack")
    capsys.readouterr()
    assert _run(repo, monkeypatch, "--source", source_rel, "--check") == 0
    assert "EPIC_CLOSE_PACK_CHECK_OK:" in capsys.readouterr().out
    assert {rel: (repo / rel).read_bytes() for rel in seeded} == seeded


@pytest.mark.parametrize("change", ["tracked_edit", "untracked_file", "untracked_empty_directory"])
def test_s10_real_changes_still_refuse_beside_ignored_artifacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], change: str
) -> None:
    def seed_change(repo: Path) -> None:
        if change == "tracked_edit":
            (repo / "audit/README.md").write_text("changed\n", encoding="utf-8")
        elif change == "untracked_file":
            (repo / "seeded_untracked.txt").write_text("residue\n", encoding="utf-8")
        else:
            (repo / "seeded_directory").mkdir()

    check_repo = _init_repo(tmp_path / "check")
    _s10_commit_ignore_files(check_repo)
    _generate_and_commit(check_repo, monkeypatch)
    _s10_seed(check_repo, S10_INSTALLED_ARTIFACTS)
    seed_change(check_repo)
    capsys.readouterr()
    assert _run(check_repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:DIRTY_TREE"

    write_repo = _init_repo(tmp_path / "write")
    _s10_commit_ignore_files(write_repo)
    _s10_seed(write_repo, S10_INSTALLED_ARTIFACTS)
    seed_change(write_repo)
    assert _run(write_repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:DIRTY_TREE"
    assert not (write_repo / REPORT_REL).exists()


@pytest.mark.parametrize("hidden_by", ["info_exclude", "repository_config", "global_config"])
def test_s10_local_and_global_excludes_are_never_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], hidden_by: str
) -> None:
    repo = _init_repo(tmp_path)
    _s10_commit_ignore_files(repo)
    _generate_and_commit(repo, monkeypatch)
    (repo / "seeded.txt").write_text("hidden from git status only\n", encoding="utf-8")
    excludes = tmp_path / "excludes"
    excludes.write_text("seeded.txt\n", encoding="utf-8")
    if hidden_by == "info_exclude":
        with (repo / ".git/info/exclude").open("a", encoding="utf-8") as handle:
            handle.write("seeded.txt\n")
    elif hidden_by == "repository_config":
        _git(repo, "config", "core.excludesFile", str(excludes))
    else:
        global_config = tmp_path / "global.gitconfig"
        global_config.write_text(f"[core]\n\texcludesFile = {excludes}\n", encoding="utf-8")
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(global_config))
    assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == ""
    capsys.readouterr()
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:DIRTY_TREE"


@pytest.mark.parametrize("ignore_file", ["edited_tracked_root", "untracked_nested"])
def test_s10_working_tree_ignore_files_cannot_widen_the_exclusion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], ignore_file: str
) -> None:
    repo = _init_repo(tmp_path)
    _s10_commit_ignore_files(repo)
    _generate_and_commit(repo, monkeypatch)
    if ignore_file == "edited_tracked_root":
        with (repo / ".gitignore").open("a", encoding="utf-8") as handle:
            handle.write("seeded.txt\n")
        (repo / "seeded.txt").write_text("residue\n", encoding="utf-8")
        assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == "M .gitignore"
    else:
        (repo / "evidence/.gitignore").write_text("seeded.txt\n", encoding="utf-8")
        (repo / "evidence/seeded.txt").write_text("residue\n", encoding="utf-8")
        assert _git(repo, "status", "--porcelain=v1", "--untracked-files=all") == "?? evidence/.gitignore"
    capsys.readouterr()
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:DIRTY_TREE"


@pytest.mark.parametrize(
    "form",
    [b"!keep.pyc\n", b"docs/**/tmp\n", b"h?.txt\n", b"h[0-9].txt\n", b"x\\#y\n", b"trailing \n", b"*.pyc\r\n", b"caf\xc3\xa9.txt\n", "symlinked_ignore_file"],
)
def test_s10_an_unsupported_pattern_form_turns_every_exclusion_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], form: bytes | str
) -> None:
    repo = _init_repo(tmp_path)
    if isinstance(form, bytes):
        _s10_commit_ignore_files(repo, extra=form)
    else:
        _s10_commit_ignore_files(repo)
        # git does not follow a symlinked ignore file; the matcher refuses to read one.
        (repo / "evidence/.gitignore").symlink_to("../.gitignore")
        _git(repo, "add", "evidence/.gitignore")
        _git(repo, "commit", "-m", "a symlinked ignore file")
    _generate_and_commit(repo, monkeypatch)
    artifact = "evidence/__pycache__/y.cpython-312.pyc"
    _s10_seed(repo, (artifact,))
    assert _s10_git_ignored(repo, tmp_path, [artifact]) == {artifact}
    capsys.readouterr()
    assert _run(repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:DIRTY_TREE"


@pytest.mark.parametrize(
    ("rule", "alias"),
    [(b"/evidence/Determinism.txt\n", "evidence/Determinism.txt"), (b"Plans/\n", "Plans/epic123.md")],
)
def test_s10_an_ignored_case_alias_of_a_tracked_path_still_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], rule: bytes, alias: str
) -> None:
    check_repo = _init_repo(tmp_path / "check")
    _s10_commit_ignore_files(check_repo, extra=rule)
    _generate_and_commit(check_repo, monkeypatch)
    _s10_seed(check_repo, (alias,))
    assert _git(check_repo, "status", "--porcelain=v1", "--untracked-files=all") == ""
    capsys.readouterr()
    assert _run(check_repo, monkeypatch, "--source", SOURCE_REL, "--check") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:DIRTY_TREE"

    write_repo = _init_repo(tmp_path / "write")
    _s10_commit_ignore_files(write_repo, extra=rule)
    _s10_seed(write_repo, (alias,))
    assert _run(write_repo, monkeypatch, "--source", SOURCE_REL, "--write") == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:DIRTY_TREE"


# HDE-CRD-0005 CL-05, close-tooling repair B-1: the approved QA plan binds ten of the change's
# requirements to accepted delivery records and maps no check to them, and the PASS QA report
# accepts them on those records. The writer refused the change's own evidence of record.
DELIVERY_EVIDENCE_REL = "tests/owner/test_delivered.py"
DELIVERY_RECORD = f"HDE-CRD-0002 WU-PR-07 lineage review v1.0, ACCEPT (SHA-256 {'a' * 64})"


def _unmapped_source(change_id: str = "HDE-CRD-0002") -> dict[str, object]:
    """The QA plan maps no check to the first requirement; its row binds delivery evidence."""
    source = _v2_source(change_id)
    source["qa_checks"][0]["criteria"] = source["requirement_ids"][1:]  # type: ignore[index]
    source["evidence_inputs"].append({"binding": "owner_test", "path": DELIVERY_EVIDENCE_REL})  # type: ignore[attr-defined]
    row = source["acceptance"][0]  # type: ignore[index]
    row["evidence_bindings"] = ["qa_manifest", "owner_test"]
    row["delivery_records"] = [DELIVERY_RECORD]
    row["limitation"] = "Not tested by QA."
    return source


def _init_delivery_repo(tmp_path: Path, source: dict[str, object]) -> tuple[Path, str]:
    repo, source_rel = _init_v2_repo(tmp_path, source)
    _write_and_commit(repo, {DELIVERY_EVIDENCE_REL: "def test_delivered():\n    pass\n"}, "the owner test")
    return repo, source_rel


@pytest.mark.parametrize("change_id", ("HDE-CRD-0002", "HDE-EPIC041"))
def test_crd0005_b1_an_unmapped_criterion_rests_on_its_accepted_delivery_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], change_id: str
) -> None:
    source = _unmapped_source(change_id)
    first, second = source["requirement_ids"][:2]  # type: ignore[index]
    repo, source_rel = _init_delivery_repo(tmp_path, source)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0, _error(capsys)
    report = (repo / close_pack._derived_paths_v2(change_id)[0]).read_text(encoding="utf-8")
    # The report says which criterion QA did not test and what it rests on instead.
    assert (
        "Each MET criterion binds the primary of a PASS check whose QA plan mapping names it; one that "
        "the QA plan maps to no check was not tested by QA and rests on the accepted delivery records its "
        "line names.\n" in report
    )
    assert (
        f"- `{first}`: MET; evidence `qa_manifest` (`{_ledger_paths(change_id)['qa_step_logs_manifest']}`), "
        f"`owner_test` (`{DELIVERY_EVIDENCE_REL}`); accepted delivery records: {DELIVERY_RECORD}; "
        "limitation: Not tested by QA.\n" in report
    )
    (tested,) = [line for line in report.splitlines() if line.startswith(f"- `{second}`: ")]
    assert "delivery records" not in tested
    # The coverage ledger credits no check with the criterion.
    (coverage,) = [line for line in report.splitlines() if line.startswith("- 1. `qa-01-setup`")]
    assert f"`{second}`" in coverage and f"`{first}`" not in coverage
    _commit_all(repo, "commit the pair")
    for mode in ((), ("--current-tree",)):
        assert _run(repo, monkeypatch, "--source", source_rel, "--check", *mode) == 0, _error(capsys)


@pytest.mark.parametrize(
    ("case", "code"),
    (
        # The defect: without a record, the same evidence is refused as before.
        ("no_record", "ACCEPTANCE_EVIDENCE_UNBOUND"),
        # A mapped check is never stepped around: not one that did not pass, nor one left unbound.
        ("mapped_check_not_pass", "ACCEPTANCE_EVIDENCE_UNBOUND"),
        ("mapped_check_left_unbound", "ACCEPTANCE_EVIDENCE_UNBOUND"),
        # The change's own QA evidence, ledgers and RCA are not delivery evidence.
        ("only_qa_evidence", "ACCEPTANCE_EVIDENCE_UNBOUND"),
        ("only_a_supporting_ledger", "ACCEPTANCE_EVIDENCE_UNBOUND"),
        ("only_the_qa_rca", "ACCEPTANCE_EVIDENCE_UNBOUND"),
        # The record is accepted by a PASS QA report or not at all.
        ("verdict_not_pass", "ACCEPTANCE_EVIDENCE_UNBOUND"),
        # A record is named by its identity and digest, and stays under every text refusal.
        ("record_without_digest", "SOURCE_SCHEMA_INVALID"),
        ("empty_records", "SOURCE_SCHEMA_INVALID"),
        ("hosted_result_as_record", "SOURCE_SCHEMA_INVALID"),
    ),
)
def test_crd0005_b1_every_other_met_row_is_still_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], case: str, code: str
) -> None:
    source = _unmapped_source()
    row = source["acceptance"][0]  # type: ignore[index]
    if case == "no_record":
        del row["delivery_records"]
    elif case in ("mapped_check_not_pass", "mapped_check_left_unbound"):
        source["qa_checks"][0]["criteria"] = list(source["requirement_ids"])  # type: ignore[index, call-overload]
    elif case == "only_qa_evidence":
        row["evidence_bindings"] = ["qa_manifest", "qa_primary"]
    elif case == "only_a_supporting_ledger":
        row["evidence_bindings"] = ["doc_deltas", "drain_targets"]
    elif case == "only_the_qa_rca":
        row["evidence_bindings"] = ["qa_rca"]
    elif case == "verdict_not_pass":
        source["qa_verdict"] = "FAIL"
    elif case == "record_without_digest":
        row["delivery_records"] = ["HDE-CRD-0002 WU-PR-07 lineage review v1.0, ACCEPT"]
    elif case == "empty_records":
        row["delivery_records"] = []
    elif case == "hosted_result_as_record":
        row["delivery_records"] = [f"Hosted check result, success (SHA-256 {'a' * 64})"]
    if case in ("mapped_check_not_pass", "verdict_not_pass"):
        source["closure_decision"]["decision"] = "NOT SATISFIED"  # type: ignore[index]
        source["follow_ups"] = ["Prove the requirement before closure."]
    if case == "mapped_check_not_pass":
        source["acceptance"] = [row]
    repo, source_rel = _init_delivery_repo(tmp_path, source)
    if case == "mapped_check_not_pass":
        _write_and_commit(
            repo,
            {
                _ledger_paths("HDE-CRD-0002")["qa_step_logs_manifest"]: _qa_ledger_text("HDE-CRD-0002", "FAIL_BEHAVIOR"),
                _primary_rel("HDE-CRD-0002"): _primary_text("FAIL_BEHAVIOR"),
            },
            "the mapped check failed",
        )
    assert _run_v2_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == f"EPIC_CLOSE_PACK_ERROR:{code}"
    assert not (repo / CRD_REPORT_REL).exists()


def test_crd0005_b1_a_pack_without_delivery_records_keeps_its_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The committed packs are compared byte for byte, so the new wording may not reach them.
    repo, source_rel = _init_v2_repo(tmp_path)
    assert _run_v2_write(repo, monkeypatch, source_rel) == 0, _error(capsys)
    report = (repo / CRD_REPORT_REL).read_text(encoding="utf-8")
    assert "Each MET criterion binds the primary of a PASS check whose QA plan mapping names it.\n" in report
    assert "delivery record" not in report


def test_crd0005_b1_an_epic_acceptance_map_still_needs_a_passing_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _epic_source_with_acceptance_map()
    unmapped = _unmapped_source(str(source["change_id"]))
    for key in ("acceptance", "qa_checks"):
        source[key] = unmapped[key]
    source["evidence_inputs"].append({"binding": "owner_test", "path": DELIVERY_EVIDENCE_REL})  # type: ignore[attr-defined]
    repo, source_rel = _init_epic_map_repo(tmp_path, source)
    _write_and_commit(repo, {DELIVERY_EVIDENCE_REL: "def test_delivered():\n    pass\n"}, "the owner test")
    assert _run_map_write(repo, monkeypatch, source_rel) == 1
    assert _error(capsys) == "EPIC_CLOSE_PACK_ERROR:ACCEPTANCE_MAP_NOT_VIABLE"
