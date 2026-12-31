from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from ci.checks import classify_ci_changes as classifier
from ci.checks import run_rails_job_definitions as runner
from tools.ci import prepush_check as prepush
from tools.evidence import build_release_attestation as attestation
from tools.evidence import generate_rails_gate_evidence as producer
from tools.evidence import regenerate_identity_closure as release_closure
from tools.evidence import run_sanity_pipeline as release_sanity

ROOT = Path(__file__).resolve().parents[2]
# HDE-CRD-0003 S16 (Audit EC-20): the scoring configuration and code paths whose change
# selects the score-distribution utility's owner test, expanded to the tracked files.
S16_OWNER_TEST = "tests/tools/test_score_distribution.py"
S16_TRIGGER_FILES = (
    "catalog/magic10_mechanics_v1.json",
    # HDE-EPIC043 WU-PR-10: the governed v2 configuration the cut writes.
    "catalog/magic10_mechanics_v2.json",
    "catalog/magic10_caps.json",
    "catalog/magic10.json",
    "catalog/channels_v1.json",
    "catalog/gates_v1.json",
    "math/thresholds.json",
    "engine/core/__init__.py",
    "engine/core/core.py",
    "engine/compat/compute.py",
    "engine/config/registry_loader.py",
    "engine/categories/registry.py",
    "engine/bodygraph/gates.py",
    "catalog/magic10_seeds.json",
)
# HDE-CRD-0004 WU-PR-02 (S06; ADR-01 D-2): the five governed evidence records carrying
# tested_inputs.count, each with its writer's owner test. A change to a record, or to any
# input its own bound-input list names, selects that owner test.
PR04_RECORD = "audit/qa/hde-epic042/pr-04/v2_contract_evidence.txt"
PR11_RECORD = "audit/qa/hde-epic043/pr-11/v2_bundle_evidence.txt"
PR12_RECORD = "audit/qa/hde-epic043/pr-12/v2_integration_evidence.txt"
PR13_RECORD = "audit/qa/hde-epic043/pr-13/v2_proof_family_record.txt"
PR14_RECORD = "audit/qa/hde-epic043/pr-14/ferm009_observation_report.txt"
PR04_OWNER = "tests/evidence/test_hde_epic042_v2_contract_evidence.py"
PR11_OWNER = "tests/evidence/test_hde_epic043_v2_bundle_evidence.py"
PR12_OWNER = "tests/evidence/test_hde_epic043_v2_integration_evidence.py"
PR13_OWNER = "tests/evidence/test_hde_epic043_v2_proof_family_record.py"
PR14_OWNER = "tests/evidence/test_hde_epic043_ferm009_observation_report.py"
RECORD_WRITERS = {
    PR04_RECORD: "tools/evidence/generate_hde_epic042_v2_contract_evidence.py",
    PR11_RECORD: "tools/evidence/generate_hde_epic043_v2_bundle_evidence.py",
    PR12_RECORD: "tools/evidence/generate_hde_epic043_v2_integration_evidence.py",
    PR13_RECORD: "tools/evidence/generate_hde_epic043_v2_proof_family_record.py",
    PR14_RECORD: "tools/evidence/generate_hde_epic043_ferm009_observation_report.py",
}
RECORD_OWNERS = {
    PR04_RECORD: PR04_OWNER,
    PR11_RECORD: PR11_OWNER,
    PR12_RECORD: PR12_OWNER,
    PR13_RECORD: PR13_OWNER,
    PR14_RECORD: PR14_OWNER,
}
RECORD_BOUND_COUNTS = {PR04_RECORD: 23, PR11_RECORD: 8, PR12_RECORD: 16, PR13_RECORD: 39, PR14_RECORD: 12}
# HDE-CRD-0004 WU-REM-01 (S06; IF-6 as overlaid, PF10 2.18 R-1): the four engine-core
# records bind their inputs in a top-level JSON source_sha256 map, and their writer names
# them in its module-level CORE_ARTIFACTS dict literal.
CORE_RECORDS = (
    "artifacts/core/abba/ab_ba_parity.json",
    "artifacts/core/json_compare/core_result_json_compare.json",
    "artifacts/core/purity/purity_report.json",
    "artifacts/core/two_run/identity.json",
)
CORE_WRITER = "tools/evidence/generate_engine_core_evidence.py"
CORE_OWNER = "tests/evidence/test_engine_core_evidence.py"
CORE_BOUND_INPUTS = (
    "catalog/magic10_mechanics_v2.json",
    "engine/bodygraph/gates.py",
    "engine/config/magic10_v2_loader.py",
    "engine/config/registry_loader.py",
    "engine/core/__init__.py",
    "engine/core/core.py",
    "engine/magic10_v2/__init__.py",
    "engine/magic10_v2/calculation.py",
    "engine/magic10_v2/kernel.py",
    "engine/magic10_v2/signals.py",
    "engine/serializer/canon.py",
    "engine/stable/sercanon.py",
    "math/thresholds.json",
    "schemas/magic10_result_v2.schema.json",
)
# Governed JSON primaries that carry "source_sha256" only nested: not records.
NESTED_SOURCE_SHA256_PRIMARIES = (
    "artifacts/vendor/hdapi_v2/contract_map.json",
    "docs/schemas/core/engine_core_abba_logs.schema.json",
    "docs/schemas/core/engine_core_json_compare_logs.schema.json",
    "docs/schemas/core/engine_core_purity_report.schema.json",
    "docs/schemas/core/engine_core_two_run_logs.schema.json",
)
S06_RECORD_WRITERS = {**RECORD_WRITERS, **{record: CORE_WRITER for record in CORE_RECORDS}}
S06_RECORD_OWNERS = {**RECORD_OWNERS, **{record: CORE_OWNER for record in CORE_RECORDS}}
S06_RECORD_BOUND_COUNTS = {**RECORD_BOUND_COUNTS, **{record: 14 for record in CORE_RECORDS}}
DEFS = [
    ROOT / "ci/jobs/rails_closed_refusal.yml",
    ROOT / "ci/jobs/rails_open_conformance.yml",
    ROOT / "ci/jobs/logs_keys_only_redaction.yml",
]


def _repo_state() -> tuple[str, str]:
    diff = subprocess.run(["git", "diff", "--exit-code"], cwd=ROOT, text=True, capture_output=True)
    status = subprocess.run(["git", "status", "--porcelain=v1", "--untracked-files=all"], cwd=ROOT, text=True, capture_output=True, check=True)
    return (str(diff.returncode), status.stdout)


def _materialize_test_targets(repo: Path, targets: tuple[str, ...]) -> None:
    for target in targets:
        path = repo / target
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("def test_placeholder(): pass\n", encoding="utf-8")


def test_workflow_contains_one_conditional_closed_default_rails_lane() -> None:
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "  rails-policy-gates:" not in text
    assert "  sanity-pipeline:" not in text
    assert "id: rails_lane" in text
    assert "if: ${{ steps.classify.outputs.rails == 'true' }}" in text
    # HDE-EPIC044 WU-PR-05: one invocation per identity group, the rails lane's and the bench lane's.
    assert text.count("python ci/checks/run_rails_job_definitions.py") == 2
    start = text.index("      - name: Run rails policy and secret-safety lane")
    end = text.index("      - name: Run governed evidence integrity lane", start)
    lane = text[start:end]
    for definition in (
        "ci/jobs/rails_closed_refusal.yml",
        "ci/jobs/rails_open_conformance.yml",
        "ci/jobs/logs_keys_only_redaction.yml",
    ):
        assert lane.count(definition) == 1
    for needle in ["LC_ALL: C", "LANG: C", "TZ: UTC", 'SAFE_MODE: "1"', 'ALLOW_NETWORK: "0"']:
        assert needle in text
    assert "secrets:" not in lane
    assert "${{ secrets." not in lane.lower()
    # PF10 §2.15: exactly one accepted non-zero runner outcome, keyed on the distinct
    # code and an independent read-only admission probe in the same step.
    assert 'if [ "$rails_rc" -eq 3 ]; then' in lane
    assert "probe_release_not_admitted" in lane
    assert "INCOMPLETE_RELEASE_ROSTER" in lane
    assert "load_active_mechanics_bundle()" in lane
    assert 'echo "RAILS_LANE:RELEASE_NOT_ADMITTED"' in lane
    assert 'elif [ "$rails_rc" -ne 0 ]; then\n            exit "$rails_rc"' in lane
    assert lane.index("|| rails_rc=$?") < lane.index('if [ "$rails_rc" -eq 3 ]') < lane.index("python -m pytest -q tests/evidence/test_rails_ci_workflow_integration.py")


def test_workflow_release_lane_accepts_only_the_release_not_admitted_receipt_with_probe() -> None:
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    step = text[
        text.index("      - name: Build and verify exact-source release attestation") :
        text.index("      - name: Verify truthful applicability and clean candidate tree")
    ]
    assert step.count("python tools/evidence/build_release_attestation.py") == 2
    assert "--require-clean || release_rc=$?" in step
    assert 'if [ "$release_rc" -ne 0 ]; then' in step
    assert 'if [ ! -f "$attestation_root/failure.json" ]; then\n              exit "$release_rc"' in step
    assert 'if [ "$receipt_code" != "release_not_admitted" ]; then\n              exit "$release_rc"' in step
    assert "probe_release_not_admitted" in step and "INCOMPLETE_RELEASE_ROSTER" in step
    assert 'echo "RELEASE_LANE:RELEASE_NOT_ADMITTED"' in step
    # --verify runs only on the success branch (no bundle exists otherwise).
    verify = step.index('--verify "$attestation_root"')
    assert step.index("else\n") < verify < step.index("# No active release or deployment workflow consumes this bundle.")
    assert step.rstrip().endswith('test -z "$(git status --short --untracked-files=all)"')
    assert "git diff --exit-code" in step[verify:]


def test_workflow_has_one_truthful_exact_head_summary_topology() -> None:
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    exact_head = "${{ github.event.pull_request.head.sha || github.sha }}"

    assert "  pull_request:" in text
    assert "  push:\n    branches:\n      - main" in text
    assert "permissions:\n  contents: read" in text
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in text
    assert "group: ci-${{ github.workflow }}-${{ github.event.pull_request.number || github.run_id }}" in text
    assert text.count("\n    runs-on:") == 1
    assert "\n  test:\n" in text
    assert "needs:" not in text
    assert text.count("actions/checkout@v4") == 1
    assert text.count("persist-credentials: false") == 1
    assert text.count("fetch-depth: 0") == 1
    assert text.count("actions/setup-python@v5") == 1
    # HDE-EPIC044 WU-PR-02: the runtime set from the hashed lock, then the development
    # and editable installs, then the proof that they left the runtime set unchanged.
    assert text.count("python -m pip install") == 2
    assert "python -m pip install --require-hashes --only-binary=:all: -r requirements.lock\n" in text
    assert "python -m pip install 'setuptools>=68' wheel -r requirements-dev.txt -e .\n" in text
    assert "python tools/ci/requirements_lock.py installed --mode subset\n" in text
    assert "-r requirements.txt" not in text
    assert text.count("python -m pytest --version") == 1
    assert f"ref: {exact_head}" in text
    assert "BASE_SHA: ${{ github.event.pull_request.base.sha || github.event.before }}" in text
    assert "HEAD_SHA: ${{ github.event.pull_request.head.sha || github.sha }}" in text
    assert '--event-name "${{ github.event_name }}"' in text
    assert "actions/upload-artifact" not in text
    assert "actions/download-artifact" not in text
    assert "ALLOW_NETWORK=1" not in text
    assert "tools.evidence.epic020_bundle" not in text
    assert "test_epic020_bundle_index_integration.py" not in text
    assert "tools/evidence/update_evidence_index.py --epic-id" not in text
    assert "tools/evidence/update_evidence_index.py --check" in text
    assert (
        'python tools/cli/serializer_grep_guard.py --output '
        '"$RUNNER_TEMP/serializer_grep_guard.log"'
    ) in text
    assert (
        'python tools/cli/emitter_symbol_proof.py --output '
        '"$RUNNER_TEMP/emitter_symbol_proof.txt"'
    ) in text
    assert "generate_hde_" + "epic038_closeout" not in text
    assert "check_hde_epic038_" + "qa_current_state" not in text
    assert "EPIC038_" + "CLOSEOUT" not in text
    assert "tests/evidence/test_architecture_snapshot.py" in text
    assert "tests/ops/test_hde_epic038_ops03.py" not in text
    for step_id in (
        "classify",
        "pytest_readiness",
        "changed_tests",
        "product_lane",
        "compat_lane",
        "db_lane",
        "rails_lane",
        "evidence_lane",
        "qa_lane",
        "release_lane",
        "final_audit",
    ):
        assert f"id: {step_id}" in text
    assert "if: ${{ always() }}" in text
    assert "APPLICABLE_CI_LANE_NOT_SUCCESSFUL" in text
    assert "CI_APPLICABILITY_AND_EXACT_HEAD_OK" in text
    assert '--changed-tests-output "$RUNNER_TEMP/ci-changed-test-targets.txt"' in text
    assert "if: ${{ steps.classify.outputs.changed_tests == 'true' }}" in text
    assert 'changed_test_source="$RUNNER_TEMP/hde-changed-test-source"' in text
    assert (
        'python -m pytest -q -p no:cacheprovider -- "${changed_test_targets[@]}"'
        in text
    )
    changed_test_step = text[
        text.index("      - name: Run affected behavioral tests in isolation") :
        text.index("      - name: Run product mechanics and ordering lane")
    ]
    assert "git diff --exit-code" in changed_test_step
    assert 'git status --short --untracked-files=all' in changed_test_step
    qa_step = text[
        text.index("      - name: Run approved generic QA subsystem lane in isolation") :
        text.index("      - name: Build and verify exact-source release attestation")
    ]
    release_step = text[
        text.index("      - name: Build and verify exact-source release attestation") :
        text.index("      - name: Verify truthful applicability and clean candidate tree")
    ]
    for isolated_step in (qa_step, release_step):
        assert "git diff --exit-code" in isolated_step
        assert 'git status --short --untracked-files=all' in isolated_step
    assert 'require_outcome "$NEEDS_PYTHON" "$PYTEST_READINESS_OUTCOME" pytest-readiness' in text
    assert 'require_outcome "$CHANGED_TESTS" "$CHANGED_TESTS_OUTCOME" changed-tests' in text

    install = text.index("      - name: Install applicable validation dependencies")
    readiness = text.index("      - name: Verify pytest readiness")
    changed_tests = text.index("      - name: Run affected behavioral tests in isolation")
    lanes = text.index("      - name: Run product mechanics and ordering lane")
    assert install < readiness < changed_tests < lanes

    workflow_targets = set(re.findall(r"tests/[A-Za-z0-9_./-]+", text))
    fixed_targets = set(classifier._FIXED_LANE_TEST_DIRECTORIES) | set(
        classifier._FIXED_LANE_TEST_PROVIDERS
    )
    assert workflow_targets == fixed_targets


def test_closeout_validation_is_isolated_read_only_and_exact_head() -> None:
    manual_path = ROOT / ".github/workflows/epic-closeout-validation.yml"
    text = manual_path.read_text(encoding="utf-8")
    ordinary = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")

    # A close never waits on a manual dispatch: the job runs by itself on a
    # pull request that changes a writer close pack (HDE-CRD-0002 CL-05, B-5).
    triggers = text.split("permissions:", 1)[0]
    assert re.findall(r"(?m)^  [a-z_]+:\s*$", triggers) == [
        "  pull_request:",
        "  workflow_dispatch:",
    ]
    # A change to the close tooling re-validates every committed writer close
    # pack (HDE-CRD-0002 CL-05, B-6).
    assert re.findall(r'(?m)^      - "([^"]+)"$', triggers) == [
        ".github/workflows/epic-closeout-validation.yml",
        "tools/qa/generate_epic_close_pack.py",
        "schemas/close_candidate_source.v*.json",
        "schemas/epic_close_candidate_source.v*.json",
        "audit/*_close_candidate_source.json",
        "audit/*_close_report.md",
        "audit/*_MANIFEST.json",
    ]
    for forbidden_trigger in (
        "pull_request_target:",
        "push:",
        "workflow_run:",
        "repository_dispatch:",
        "release:",
        "schedule:",
    ):
        assert forbidden_trigger not in text
    assert text.count("pull_request:") == 1
    assert (
        "  group: epic-closeout-validation-"
        "${{ github.event.pull_request.number || github.run_id }}\n"
        "  cancel-in-progress: ${{ github.event_name == 'pull_request' }}\n"
    ) in text
    assert re.findall(r"(?m)^[ \t]*permissions:[ \t]*$", text) == ["permissions:"]
    assert re.findall(r"(?m)^[ \t]*contents:[ \t]+read[ \t]*$", text) == [
        "  contents: read"
    ]
    assert re.search(r"(?m)^[ \t]*[A-Za-z_-]+:[ \t]+write[ \t]*$", text) is None
    assert re.findall(r"(?m)^  [a-z0-9_-]+:\s*$", text.split("jobs:\n", 1)[1]) == [
        "  validate-closeout-candidate:"
    ]
    assert text.count("timeout-minutes: 15") == 1
    assert text.count('GIT_OPTIONAL_LOCKS: "0"') == 1
    assert text.count('GIT_NO_LAZY_FETCH: "1"') == 1
    assert text.count("actions/checkout@v4") == 1
    assert text.count("persist-credentials: false") == 1
    assert (
        "      SELECTED_REF: ${{ github.event_name == 'pull_request' && "
        "github.event.pull_request.head.sha || inputs.git_ref }}\n"
    ) in text
    assert text.count("ref: ${{ env.SELECTED_REF }}") == 1
    # The evidence checks import the Reader's transport validators, so the job
    # installs the runtime set (HDE-CRD-0002 WU-PR-07 F-1), from the hashed lock
    # (HDE-EPIC044 WU-PR-02).
    assert text.count("python -m pip install") == 1
    assert (
        "        run: |\n"
        "          python -m pip install --require-hashes --only-binary=:all: -r requirements.lock\n"
    ) in text
    assert "requirements.txt" not in text
    assert text.count("^[0-9a-f]{40,64}$") == 2
    assert '[[ "$DISPATCHED_SOURCE" != *$\'\\n\'* ]]' in text
    assert '${#CANDIDATE_SOURCE} <= 512' in text
    assert (
        '[[ "$CANDIDATE_SOURCE" =~ '
        '^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*$ ]]'
    ) in text
    assert '""|/*|*\\\\*|*//*|.|..|./*|*/./*|*/.|../*|*/../*|*/..)' in text
    assert (
        'test "$(git ls-files --error-unmatch -- "$CANDIDATE_SOURCE")" = '
        '"$CANDIDATE_SOURCE"'
    ) in text
    assert 'test -f "$CANDIDATE_SOURCE"' in text
    assert 'test ! -L "$CANDIDATE_SOURCE"' in text
    assert text.count('test "$(git rev-parse --verify HEAD)" = "$SELECTED_REF"') == 2
    assert text.count("git diff --exit-code") == 2
    assert text.count('git status --short --untracked-files=all') == 2
    # Every step that installs or validates runs only where a candidate applies;
    # the clean-checkout verification always runs.
    assert text.count("        if: steps.select.outputs.applies == 'true'\n") == 4
    final_step = text[text.index("      - name: Verify validation left the exact checkout clean") :]
    assert "if:" not in final_step
    validation_step = text[
        text.index("      - name: Validate exact committed closeout candidate without writing") :
        text.index("      - name: Run retained read-only evidence checks")
    ]
    assert validation_step.count("python tools/qa/generate_epic_close_pack.py") == 1
    assert validation_step.count('--source "$CANDIDATE_SOURCE"') == 1
    assert validation_step.count("--check") == 1
    # The pack being written keeps the current-tree check (HDE-CRD-0004 S08).
    assert validation_step.count("--current-tree") == 1
    assert "mode_args=(--current-tree)" in validation_step
    assert text.count('[[ "$CHECK_MODE" == "current-tree" || "$CHECK_MODE" == "committed" ]]') == 1
    assert text.count('[[ "$candidate_line" == "$CHECK_MODE $CANDIDATE_SOURCE" ]]') == 1
    assert "printf 'current-tree %s\\n' \"$DISPATCHED_SOURCE\" > \"$candidates\"" in text
    assert "--write" not in text
    for command in (
        "python tools/evidence/update_evidence_index.py --check",
        "python tools/evidence/orientation_demo.py --check",
        "ci/checks/check_evidence_index_hash.sh",
        "python tools/evidence/validate_evidence_paths.py",
        "ci/checks/check_mirror_schema.sh",
        "ci/checks/check_final_lf.sh",
    ):
        assert text.count(command) == 1
    for forbidden in (
        "actions/upload-artifact",
        "actions/download-artifact",
        "receipt",
        "git push",
        "git commit",
        "gh pr",
        "GITHUB_TOKEN",
        "secrets.",
        "ALLOW_NETWORK=1",
    ):
        assert forbidden not in text
    assert ordinary.count("\n  test:\n") == 1
    assert ordinary.count("actions/checkout@v4") == 1
    assert "epic-closeout-validation" not in ordinary
    assert "workflow_dispatch:" not in ordinary


# HDE-EPIC044 WU-PR-02: the devcontainer, the image definition and the image workflow.
_IMAGE_WORKFLOW = ROOT / ".github/workflows/image.yml"
_IMAGE_BUILD_WORKFLOW = ROOT / ".github/workflows/image-build.yml"
_CONTAINERFILE = ROOT / "ci/image/Containerfile"
_LOCK_INSTALL = "--require-hashes --only-binary=:all: -r requirements.lock"


def _without_comment_lines(text: str) -> str:
    return "".join(line for line in text.splitlines(keepends=True) if not line.lstrip().startswith("#"))


def test_devcontainer_installs_the_runtime_set_from_the_lock() -> None:
    text = (ROOT / ".devcontainer/scripts/post-create.sh").read_text(encoding="utf-8")
    install_lines = [line for line in text.splitlines() if "pip install" in line]
    assert install_lines == [
        f'"${{VENV_PYTHON}}" -m pip install {_LOCK_INSTALL}',
        '"${VENV_PYTHON}" -m pip install -r requirements-dev.txt -e .',
    ]
    assert "requirements.txt" not in text


def test_every_live_python_pin_names_the_images_exact_patch() -> None:
    """HDE-CRD-0006 WU-PR-05: the image, the workflows, the lock tool and the dev container move together."""

    patch = re.search(r"^FROM python:(3\.\d+\.\d+)-", _CONTAINERFILE.read_text(encoding="utf-8"), re.M)[1]
    pins = {
        "tools/ci/requirements_lock.py": re.findall(r'^PYTHON = "([^"]+)"$', (ROOT / "tools/ci/requirements_lock.py").read_text(encoding="utf-8"), re.M),
        ".devcontainer/scripts/post-create.sh": re.findall(r'^REQUIRED_PYTHON="([^"]+)"$', (ROOT / ".devcontainer/scripts/post-create.sh").read_text(encoding="utf-8"), re.M),
    }
    for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        if "actions/setup-python@" in text:
            pins[path.name] = re.findall(r"name: Set up Python (\S+)$", text, re.M) + re.findall(r"python-version: '([^']+)'$", text, re.M)
    assert {name for name in pins if name.endswith(".yml")} == {"ci.yml", "epic-closeout-validation.yml", "image-build.yml", "known-flaws.yml", "release-bench.yml"}
    assert {name: set(found) for name, found in pins.items()} == {name: {patch} for name in pins}
    assert {name: len(found) for name, found in pins.items()} == {name: 4 if name == "known-flaws.yml" else 2 if name.endswith(".yml") else 1 for name in pins}
    # Without a lane, CI refuses every pull request that touches the path, so the pin could not move.
    for path in ("ci/image/Containerfile", ".devcontainer/devcontainer.json", ".devcontainer/scripts/post-create.sh"):
        assert classifier._lanes_for_path(path) == {"rails"}


@pytest.mark.parametrize("other", ["3.14.10", "3.12.16"])
def test_devcontainer_setup_stops_on_another_python_before_it_installs(tmp_path: Path, other: str) -> None:
    calls = tmp_path / "calls"
    python = tmp_path / "python3"
    python.write_text(f'#!/bin/sh\necho "$1" >>"{calls}"\necho {other}\n', encoding="utf-8")
    python.chmod(0o755)
    completed = subprocess.run(
        ["bash", str(ROOT / ".devcontainer/scripts/post-create.sh")], cwd=tmp_path, capture_output=True, text=True,
        env={"PATH": os.environ["PATH"], "PYTHON": str(python), "VENV_DIR": str(tmp_path / "venv")},
    )
    assert completed.returncode == 1 and completed.stdout == ""
    assert f"is Python {other}, and this repository needs exactly 3." in completed.stderr
    assert calls.read_text(encoding="utf-8") == "-c\n" and not (tmp_path / "venv").exists()


def test_image_definition_is_pinned_locked_non_root_and_exec_form() -> None:
    text = _CONTAINERFILE.read_text(encoding="utf-8")
    instructions = [line for line in text.splitlines() if line and not line.startswith(("#", " "))]
    froms = [line for line in instructions if line.startswith("FROM ")]
    assert len(froms) == 1
    assert re.fullmatch(r"FROM python:3\.14\.\d+-slim-trixie@sha256:[0-9a-f]{64}", froms[0])
    assert "python -m venv --without-pip /opt/venv" in text
    assert f"install --no-cache-dir {_LOCK_INSTALL.replace('requirements.lock', '/app/requirements.lock')}" in text
    assert "requirements.txt" not in text
    assert "USER 10001:10001" in instructions
    assert not any(line.startswith("ENTRYPOINT") for line in instructions)
    cmds = [line for line in instructions if line.startswith("CMD ")]
    assert len(cmds) == 1
    assert json.loads(cmds[0][len("CMD "):]) == [
        "/opt/venv/bin/python", "-m", "gunicorn", "adapter.factory:create_app()",
        # HDE-EPIC044 WU-PR-10: the start loads the probe hooks (server hooks only).
        "--config", "python:adapter.probe_hooks",
        "--workers", "2", "--threads", "4", "--timeout", "30",
    ]
    assert "# syntax=" not in text
    # HDE-CRD-0006 WU-PR-11: the bytecode is written once the packages are there and while the
    # build may still write; the form Python never compares with its source is not used.
    compiling = [line for line in instructions if "compileall" in line]
    assert len(compiling) == 1 and compiling[0].startswith("RUN /opt/venv/bin/python -m compileall -q ")
    assert "||" not in compiling[0] and "unchecked" not in text
    order = [text.index("/app/requirements.lock\n"), text.index(compiling[0]), text.index("\nUSER 10001:10001\n")]
    assert order == sorted(order)
    assert "ENV LC_ALL=C LANG=C TZ=UTC PYTHONDONTWRITEBYTECODE=1" in instructions


def test_image_workflow_triggers_permissions_and_concurrency() -> None:
    text = _without_comment_lines(_IMAGE_WORKFLOW.read_text(encoding="utf-8"))
    ordinary = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    triggers = text.split("\npermissions:", 1)[0]
    assert re.findall(r"(?m)^  [a-z_]+:\s*$", triggers) == ["  pull_request:", "  push:"]
    pull_request_paths = re.findall(r"(?m)^      - '([^']+)'$", triggers)
    ordinary_triggers = ordinary.split("\npermissions:", 1)[0]
    ordinary_pull_request = ordinary_triggers.split("  push:", 1)[0]
    assert pull_request_paths == re.findall(r"(?m)^      - '([^']+)'$", ordinary_pull_request)
    push = triggers.split("  push:", 1)[1]
    assert push == "\n    branches:\n      - main\n"
    for forbidden in ("pull_request_target", "workflow_dispatch", "schedule", "workflow_run", "repository_dispatch"):
        assert forbidden not in text
    assert "\npermissions:\n  contents: read\n" in text
    assert text.count("packages: write") == 1
    assert re.search(r"(?m)^\s*[A-Za-z_-]+:\s+write\s*$", text.replace("packages: write", "")) is None
    jobs = text.split("\njobs:\n", 1)[1]
    verify, publish = jobs.split("\n  publish:\n", 1)
    assert "if: ${{ github.event_name == 'pull_request' }}" in verify
    assert "packages:" not in verify
    assert "uses: ./.github/workflows/image-build.yml" in verify
    assert "publish: false" in verify
    assert "if: ${{ github.event_name == 'push' && github.ref == 'refs/heads/main' }}" in publish
    assert "packages: write" in publish
    assert "uses: ./.github/workflows/image-build.yml" in publish
    assert "publish: true" in publish
    assert "group: image-${{ github.event.pull_request.number || github.sha }}" in text
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in text


def test_image_build_workflow_builds_once_verifies_then_publishes() -> None:
    text = _without_comment_lines(_IMAGE_BUILD_WORKFLOW.read_text(encoding="utf-8"))
    triggers = text.split("\njobs:", 1)[0]
    assert re.findall(r"(?m)^  [a-z_]+:\s*$", triggers) == ["  workflow_call:"]
    assert "permissions:" not in text
    assert re.search(r"image: registry:3@sha256:[0-9a-f]{64}\n", text)
    assert re.search(r"CRANE_VERSION: v\d+\.\d+\.\d+\n", text)
    assert re.search(r"CRANE_SHA256: [0-9a-f]{64}\n", text)
    assert 'sha256sum -c -' in text
    assert text.count("docker build ") == 1
    assert "--provenance=false --sbom=false" in text
    assert text.count("docker push ") == 1
    assert 'docker push "$LOCAL_REPOSITORY:$SOURCE_COMMIT"' in text
    assert "LOCAL_REPOSITORY: localhost:5000/glow-hdengine-v2" in text
    assert "PUBLISHED_REPOSITORY: ghcr.io/amthorn78/glow-hdengine-v2" in text
    assert "--insecure" not in text
    assert "TOOLING_BLOCKED:container_engine_unavailable" in text
    assert "IMAGE_ALREADY_PUBLISHED" in text
    assert "PUBLISHED_DIGEST_MISMATCH" in text
    assert "COPY_DIGEST_MISMATCH" in text
    assert "[skip ci]" not in text
    assert re.findall(r"\$\{\{\s*(?:secrets\.[A-Za-z_]+|github\.token)\s*\}\}", text) == ["${{ github.token }}"]
    names = re.findall(r"(?m)^      - name: (.+)$", text)
    publish_steps = (
        "Log in to the registry",
        "Check whether the commit is already published",
        "Publish the verified image",
        "Write the published release metadata record",
        "Upload the release metadata record",
    )
    verification_steps = (
        "Check the lock",
        "Check the SBOM regenerates byte for byte",
        # HDE-EPIC044 WU-PR-06: the release pre-flight precedes publication.
        "Install the release pre-flight environment",
        "Run the release pre-flight",
        "Build the image once",
        "Verify a clean install from the lock alone with hashes required",
        "Verify the installed distribution set equals the lock",
        "Verify the start definition contains no install step",
        "Verify the process is not root and the image starts with a read-only root filesystem and a temporary directory",
        # HDE-EPIC044 WU-PR-10: the SIGTERM proof on the image precedes publication.
        "Verify SIGTERM on the image started by its own definition",
        # HDE-CRD-0006 WU-PR-11: the bytecode check on the image precedes publication.
        "Verify every module the image's processes load has valid bytecode",
        "Rehearse the digest-preserving copy",
        "Write the release metadata record",
    )
    for name in (*publish_steps, *verification_steps):
        assert names.count(name) == 1, name
    publication = names.index("Publish the verified image")
    assert all(names.index(name) < publication for name in verification_steps)
    steps = text.split("\n      - name: ")[1:]
    by_name = {step.split("\n", 1)[0]: step for step in steps}
    def condition(step: str) -> str:
        return next((line for line in step.splitlines() if line.startswith("        if: ")), "")

    for name in publish_steps:
        assert "inputs.publish" in condition(by_name[name]), name
    for name in verification_steps:
        assert "inputs.publish" not in condition(by_name[name]), name

    # HDE-EPIC044 WU-PR-06 (HDE-COAG003.2; plan criterion 3): the pre-flight runs on
    # every call before the registry login and the build, and publication requires its
    # success: the step has no condition, no step may continue on error, and the publish
    # step keeps a condition that holds the implicit success().
    preflight = by_name["Run the release pre-flight"]
    for later in ("Log in to the registry", "Check whether the commit is already published", "Build the image once"):
        assert names.index("Run the release pre-flight") < names.index(later), later
    assert names.index("Install the release pre-flight environment") < names.index("Run the release pre-flight")
    assert condition(preflight) == ""
    assert "continue-on-error" not in text
    publish_condition = condition(by_name["Publish the verified image"])
    assert publish_condition == "        if: ${{ inputs.publish && steps.published.outputs.state != 'published' }}"
    for override in ("always()", "failure()", "cancelled()"):
        assert override not in publish_condition
    assert 'export PATH="$RUNNER_TEMP/preflight/bin:$PATH"' in preflight
    assert 'python tools/evidence/run_release_preflight.py --check --log-path "$log"' in preflight
    assert 'log="$RUNNER_TEMP/release-dryrun/release_dryrun.log"' in preflight
    install = by_name["Install the release pre-flight environment"]
    assert 'python -m venv "$RUNNER_TEMP/preflight"' in install
    assert f'"$RUNNER_TEMP/preflight/bin/python" -m pip install {_LOCK_INSTALL}' in install
    assert "\"$RUNNER_TEMP/preflight/bin/python\" -m pip install 'setuptools>=68' wheel -r requirements-dev.txt -e ." in install
    assert '"$RUNNER_TEMP/preflight/bin/python" tools/ci/requirements_lock.py installed --mode subset' in install
    runtime_install = by_name["Install the runtime set from the lock with hashes required"]
    assert runtime_install.splitlines()[1:] == ["        run: |", f"          python -m pip install {_LOCK_INSTALL}"]
    upload = by_name["Upload the release pre-flight result"]
    assert names.count("Upload the release pre-flight result") == 1
    assert condition(upload) == "        if: ${{ always() && steps.preflight.outcome != 'skipped' }}"
    assert "name: release-dryrun-${{ env.SOURCE_COMMIT }}-${{ github.run_attempt }}" in upload
    assert "path: ${{ runner.temp }}/release-dryrun/release_dryrun.log" in upload
    assert "retention-days: 90" in upload and "if-no-files-found: error" in upload


# HDE-EPIC044 WU-PR-10 (HDE-COAG001.1, HDE-COAG001.8): the image proof, the single start
# definition and the installers.
def test_image_build_workflow_proves_sigterm_on_the_image_before_publication() -> None:
    text = _without_comment_lines(_IMAGE_BUILD_WORKFLOW.read_text(encoding="utf-8"))
    names = re.findall(r"(?m)^      - name: (.+)$", text)
    steps = {step.split("\n", 1)[0]: step for step in text.split("\n      - name: ")[1:]}
    proof = steps["Verify SIGTERM on the image started by its own definition"]
    upload = steps["Upload the image SIGTERM proof"]
    assert names.count("Upload the image SIGTERM proof") == 1
    order = [
        "Verify the process is not root and the image starts with a read-only root filesystem and a temporary directory",
        "Verify SIGTERM on the image started by its own definition",
        "Upload the image SIGTERM proof",
        "Rehearse the digest-preserving copy",
        "Publish the verified image",
    ]
    assert [names.index(name) for name in order] == sorted(names.index(name) for name in order)
    assert "        id: shutdown\n" in proof
    assert "        if: ${{ steps.published.outputs.state != 'published' }}\n" in proof
    assert 'log="$RUNNER_TEMP/shutdown-sigterm/shutdown_sigterm.log"' in proof
    assert 'python tools/ops/image_shutdown_proof.py --image "$IMAGE" --check --log-path "$log"' in proof
    assert "        if: ${{ always() && steps.shutdown.outcome != 'skipped' }}\n" in upload
    assert "name: shutdown-sigterm-${{ env.SOURCE_COMMIT }}-${{ github.run_attempt }}" in upload
    assert "path: ${{ runner.temp }}/shutdown-sigterm/shutdown_sigterm.log" in upload
    assert "retention-days: 90" in upload and "if-no-files-found: error" in upload
    for step in (proof, upload):
        assert "inputs.publish" not in step and "continue-on-error" not in step


def test_image_build_workflow_checks_the_bytecode_inside_the_image_before_publication() -> None:
    text = _without_comment_lines(_IMAGE_BUILD_WORKFLOW.read_text(encoding="utf-8"))
    names = re.findall(r"(?m)^      - name: (.+)$", text)
    step = {step.split("\n", 1)[0]: step for step in text.split("\n      - name: ")[1:]}[
        "Verify every module the image's processes load has valid bytecode"]
    order = ["Build the image once", "Verify every module the image's processes load has valid bytecode",
             "Rehearse the digest-preserving copy", "Publish the verified image"]
    assert [names.index(name) for name in order] == sorted(names.index(name) for name in order)
    assert "        if: ${{ steps.published.outputs.state != 'published' }}\n" in step
    # As the image's own user, unable to write and without a network; tee may not hide a refusal.
    assert 'docker run --rm --read-only --tmpfs /tmp --network none "$IMAGE" \\\n' in step
    assert "/opt/venv/bin/python -m tools.ci.image_bytecode \\\n" in step
    assert "          set -euo pipefail\n" in step
    for forbidden in ("--user", "inputs.publish", "continue-on-error", "|| "):
        assert forbidden not in step


def test_the_image_definition_is_the_only_start_definition_and_its_capture_is_current() -> None:
    completed = subprocess.run(
        [sys.executable, "tools/ci/start_command_capture.py", "--check"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "START_COMMAND_CAPTURE:PASS\n"


_REQUIREMENTS_TXT_INSTALL = re.compile(r"\bpip3?\s+install\b[^\n]*?(?:-r|--requirement)[ =]\s*\S*requirements\.txt\b")


def test_nothing_installs_from_requirements_txt() -> None:
    from tools.ci import start_command_capture as start

    tracked = start.tracked_paths(ROOT)
    image_definitions = [
        path for path in tracked
        if start.start_form(path, (ROOT / path).read_text(encoding="utf-8", errors="replace")) == "image_definition"
    ]
    surfaces = [
        *(path for path in tracked if path.startswith((".github/workflows/", ".devcontainer/"))),
        *image_definitions,
        *(path for path in tracked if path.endswith(".md") and (path.count("/") == 0 or (path.startswith("docs/") and path.count("/") == 1))),
    ]
    assert ".github/workflows/image-build.yml" in surfaces and "ci/image/Containerfile" in surfaces
    assert "FLASK_AUTO_RUN_GUIDE.md" in surfaces and "docs/ADAPTER_009.md" in surfaces
    installers = [
        path for path in surfaces
        if _REQUIREMENTS_TXT_INSTALL.search((ROOT / path).read_text(encoding="utf-8", errors="replace"))
    ]
    assert installers == []
    assert _REQUIREMENTS_TXT_INSTALL.search("pip install -r requirements.txt")
    assert _REQUIREMENTS_TXT_INSTALL.search("python -m pip install --no-cache-dir --requirement=requirements.txt")


def _closeout_selection_script() -> str:
    text = (ROOT / ".github/workflows/epic-closeout-validation.yml").read_text(encoding="utf-8")
    body = text.split("<<'SELECT_CLOSEOUT_CANDIDATES'\n", 1)[1]
    body = body.split("\n          SELECT_CLOSEOUT_CANDIDATES\n", 1)[0]
    return textwrap.dedent(body) + "\n"


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.mark.parametrize(
    ("files", "deleted", "expected"),
    [
        (
            {
                "audit/HDE-CRD-0003_close_candidate_source.json": "{}\n",
                "audit/HDE-CRD-0003_close_report.md": "# close\n",
                "audit/HDE-CRD-0003_MANIFEST.json": (
                    '{"inputs":{"candidate_source":{"path":'
                    '"audit/HDE-CRD-0003_close_candidate_source.json"}},'
                    '"schema_version":"close_candidate_manifest.v2"}\n'
                ),
            },
            (),
            "current-tree audit/HDE-CRD-0003_close_candidate_source.json\n",
        ),
        (
            {
                "audit/EPIC-041_MANIFEST.json": (
                    '{"inputs":{"candidate_source":{"path":"audit/sources/epic041.json"}},'
                    '"schema_version":"epic_close_candidate_manifest.v1"}\n'
                ),
                "audit/sources/epic041.json": "{}\n",
            },
            (),
            "current-tree audit/sources/epic041.json\n",
        ),
        ({"audit/EPIC-027_MANIFEST.json": '{"epic":"EPIC-027","rev":2}\n'}, (), ""),
        ({"README.md": "changed\n"}, (), ""),
        ({}, ("audit/EPIC-027_MANIFEST.json", "audit/EPIC-027_close_report.md"), ""),
        (
            {"audit/HDE-CRD-0004_MANIFEST.json": '{"schema_version":"close_candidate_manifest.v2"}\n'},
            (),
            "CLOSEOUT_CANDIDATE_SOURCE_UNBOUND:audit/HDE-CRD-0004_MANIFEST.json",
        ),
        (
            {
                "audit/HDE-CRD-0004_MANIFEST.json": (
                    '{"inputs":{"candidate_source":{"path":"audit/../x.json"}},'
                    '"schema_version":"close_candidate_manifest.v2"}\n'
                )
            },
            (),
            "CLOSEOUT_CANDIDATE_SOURCE_UNBOUND:audit/HDE-CRD-0004_MANIFEST.json",
        ),
        (
            {"audit/HDE-CRD-0005_close_report.md": "# close\n"},
            (),
            "CLOSEOUT_MANIFEST_ABSENT:audit/HDE-CRD-0005_MANIFEST.json",
        ),
        (
            {"audit/HDE-CRD-0006_MANIFEST.json": "{not json\n"},
            (),
            "CLOSEOUT_MANIFEST_INVALID:audit/HDE-CRD-0006_MANIFEST.json",
        ),
    ],
    ids=[
        "v2-pack",
        "v1-pack-source-elsewhere",
        "earlier-generator-manifest",
        "unrelated-change",
        "deleted-pack",
        "unbound-source",
        "dot-segment-source",
        "manifest-absent",
        "manifest-invalid",
    ],
)
def test_closeout_validation_selects_each_changed_writer_close_pack(
    tmp_path: Path, files: dict[str, str], deleted: tuple[str, ...], expected: str
) -> None:
    repo = tmp_path / "repo"
    (repo / "audit").mkdir(parents=True)
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    (repo / "audit/EPIC-027_MANIFEST.json").write_text('{"epic":"EPIC-027"}\n', encoding="utf-8")
    (repo / "audit/EPIC-027_close_report.md").write_text("# EPIC-027\n", encoding="utf-8")
    _git(repo, "init", "-q")
    base = _commit_all(repo, "base")
    for relative, content in files.items():
        (repo / relative).parent.mkdir(parents=True, exist_ok=True)
        (repo / relative).write_text(content, encoding="utf-8")
    for relative in deleted:
        (repo / relative).unlink()
    _commit_all(repo, "change")

    result = subprocess.run(
        [sys.executable, "-I", "-", base],
        cwd=repo,
        input=_closeout_selection_script(),
        text=True,
        capture_output=True,
    )

    if expected.startswith("CLOSEOUT_"):
        assert result.returncode != 0
        assert result.stdout == ""
        assert result.stderr.strip() == expected
    else:
        assert result.returncode == 0, result.stderr
        assert result.stdout == expected


_COMMITTED_WRITER_PACKS = {
    "audit/HDE-CRD-0003_close_candidate_source.json": "{}\n",
    "audit/HDE-CRD-0003_close_report.md": "# close\n",
    "audit/HDE-CRD-0003_MANIFEST.json": (
        '{"inputs":{"candidate_source":{"path":'
        '"audit/HDE-CRD-0003_close_candidate_source.json"}},'
        '"schema_version":"close_candidate_manifest.v2"}\n'
    ),
    "audit/EPIC-041_MANIFEST.json": (
        '{"inputs":{"candidate_source":{"path":"audit/sources/epic041.json"}},'
        '"schema_version":"epic_close_candidate_manifest.v1"}\n'
    ),
    "audit/sources/epic041.json": "{}\n",
    "audit/history/EPIC-009_MANIFEST.json": "{not json\n",
}
# A committed pack selected only by the tooling rule is checked at the commit that wrote it
# (HDE-CRD-0004 S08).
_EVERY_COMMITTED_SOURCE = (
    "committed audit/HDE-CRD-0003_close_candidate_source.json\ncommitted audit/sources/epic041.json\n"
)


@pytest.mark.parametrize(
    ("committed", "changed", "expected"),
    [
        (_COMMITTED_WRITER_PACKS, ".github/workflows/epic-closeout-validation.yml", _EVERY_COMMITTED_SOURCE),
        (_COMMITTED_WRITER_PACKS, "tools/qa/generate_epic_close_pack.py", _EVERY_COMMITTED_SOURCE),
        (_COMMITTED_WRITER_PACKS, "schemas/close_candidate_source.v2.json", _EVERY_COMMITTED_SOURCE),
        (_COMMITTED_WRITER_PACKS, "schemas/epic_close_candidate_source.v1.json", _EVERY_COMMITTED_SOURCE),
        (_COMMITTED_WRITER_PACKS, "schemas/close_candidate_source.v3.json", _EVERY_COMMITTED_SOURCE),
        (_COMMITTED_WRITER_PACKS, "tests/qa/test_generate_epic_close_pack.py", ""),
        (_COMMITTED_WRITER_PACKS, "tools/qa/qa_harness.py", ""),
        (_COMMITTED_WRITER_PACKS, "schemas/hde_release_attestation.v1.json", ""),
        ({}, "tools/qa/generate_epic_close_pack.py", ""),
        (
            {"audit/HDE-CRD-0004_MANIFEST.json": '{"schema_version":"close_candidate_manifest.v2"}\n'},
            ".github/workflows/epic-closeout-validation.yml",
            "CLOSEOUT_CANDIDATE_SOURCE_UNBOUND:audit/HDE-CRD-0004_MANIFEST.json",
        ),
        (
            {"audit/HDE-CRD-0006_MANIFEST.json": "{not json\n"},
            "tools/qa/generate_epic_close_pack.py",
            "CLOSEOUT_MANIFEST_INVALID:audit/HDE-CRD-0006_MANIFEST.json",
        ),
    ],
    ids=[
        "workflow-change",
        "writer-change",
        "v2-schema-change",
        "v1-schema-change",
        "new-schema-version",
        "writer-test-change",
        "other-tool-change",
        "other-schema-change",
        "no-writer-pack-committed",
        "committed-unbound-source",
        "committed-manifest-invalid",
    ],
)
def test_closeout_validation_revalidates_every_committed_writer_close_pack_on_a_tooling_change(
    tmp_path: Path, committed: dict[str, str], changed: str, expected: str
) -> None:
    # A merged close pack keeps a hosted check: a pull request that changes the
    # close tooling selects every committed writer close pack, unchanged or not
    # (HDE-CRD-0002 CL-05, B-6).
    repo = tmp_path / "repo"
    files = {
        "README.md": "base\n",
        "audit/EPIC-027_MANIFEST.json": '{"epic":"EPIC-027"}\n',
        "audit/EPIC-027_close_report.md": "# EPIC-027\n",
        "audit/EPIC-012_close_report.md": "# EPIC-012, no manifest\n",
        changed: "before\n",
        **committed,
    }
    for relative, content in files.items():
        (repo / relative).parent.mkdir(parents=True, exist_ok=True)
        (repo / relative).write_text(content, encoding="utf-8")
    _git(repo, "init", "-q")
    base = _commit_all(repo, "base")
    (repo / changed).write_text("after\n", encoding="utf-8")
    _commit_all(repo, "change")

    result = subprocess.run(
        [sys.executable, "-I", "-", base],
        cwd=repo,
        input=_closeout_selection_script(),
        text=True,
        capture_output=True,
    )

    if expected.startswith("CLOSEOUT_"):
        assert result.returncode != 0
        assert result.stdout == ""
        assert result.stderr.strip() == expected
    else:
        assert result.returncode == 0, result.stderr
        assert result.stdout == expected


@pytest.mark.parametrize(
    ("changed_pack", "expected"),
    [
        (
            "audit/HDE-CRD-0003_close_report.md",
            "current-tree audit/HDE-CRD-0003_close_candidate_source.json\ncommitted audit/sources/epic041.json\n",
        ),
        (
            "audit/HDE-CRD-0003_close_candidate_source.json",
            "current-tree audit/HDE-CRD-0003_close_candidate_source.json\ncommitted audit/sources/epic041.json\n",
        ),
        (
            "audit/EPIC-041_MANIFEST.json",
            "committed audit/HDE-CRD-0003_close_candidate_source.json\ncurrent-tree audit/sources/epic041.json\n",
        ),
    ],
    ids=["changed-report", "changed-source", "changed-manifest"],
)
def test_closeout_validation_checks_a_changed_pack_against_the_current_tree_beside_a_tooling_change(
    tmp_path: Path, changed_pack: str, expected: str
) -> None:
    # The pack a pull request adds or changes is the pack being written and keeps the
    # current-tree check; every other committed pack the tooling rule selects is checked at
    # the commit that wrote it (HDE-CRD-0004 S08).
    repo = tmp_path / "repo"
    files = {"README.md": "base\n", "tools/qa/generate_epic_close_pack.py": "before\n", **_COMMITTED_WRITER_PACKS}
    for relative, content in files.items():
        (repo / relative).parent.mkdir(parents=True, exist_ok=True)
        (repo / relative).write_text(content, encoding="utf-8")
    _git(repo, "init", "-q")
    base = _commit_all(repo, "base")
    (repo / "tools/qa/generate_epic_close_pack.py").write_text("after\n", encoding="utf-8")
    path = repo / changed_pack
    path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + " \n", encoding="utf-8")
    _commit_all(repo, "change the writer and one pack")

    result = subprocess.run(
        [sys.executable, "-I", "-", base],
        cwd=repo,
        input=_closeout_selection_script(),
        text=True,
        capture_output=True,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == expected


def _closeout_validation_step_script() -> str:
    text = (ROOT / ".github/workflows/epic-closeout-validation.yml").read_text(encoding="utf-8")
    step = text.split("      - name: Validate exact committed closeout candidate without writing\n", 1)[1]
    step = step.split("      - name: Run retained read-only evidence checks\n", 1)[0]
    body = step.split("        run: |\n", 1)[1]
    return textwrap.dedent(body)


def test_closeout_validation_passes_current_tree_exactly_for_the_pack_being_written(tmp_path: Path) -> None:
    # The validation step runs the writer's plain --check for a committed pack and
    # --check --current-tree for a pack being written (HDE-CRD-0004 S08). A stub records the
    # arguments the step gives the writer.
    runner_temp = tmp_path / "runner"
    runner_temp.mkdir()
    (runner_temp / "closeout_candidates.txt").write_text(
        "current-tree audit/HDE-CRD-0004_close_candidate_source.json\n"
        "committed audit/EPIC-042_close_candidate_source.json\n",
        encoding="utf-8",
    )
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    calls = tmp_path / "calls.txt"
    stub = stub_dir / "python"
    stub.write_text(
        f'#!/bin/sh\nprintf \'%s|\' "$@" >> "{calls}"\nprintf \'\\n\' >> "{calls}"\n', encoding="utf-8"
    )
    stub.chmod(0o755)

    result = subprocess.run(
        ["bash", "-c", _closeout_validation_step_script()],
        cwd=tmp_path,
        env={"PATH": f"{stub_dir}{os.pathsep}{os.environ['PATH']}", "RUNNER_TEMP": str(runner_temp)},
        text=True,
        capture_output=True,
    )

    assert result.returncode == 0, result.stderr
    assert calls.read_text(encoding="utf-8").splitlines() == [
        "tools/qa/generate_epic_close_pack.py|--source|audit/HDE-CRD-0004_close_candidate_source.json|--check|--current-tree|",
        "tools/qa/generate_epic_close_pack.py|--source|audit/EPIC-042_close_candidate_source.json|--check|",
    ]


def test_closeout_validation_path_filter_admits_exactly_the_paths_its_selection_reads() -> None:
    text = (ROOT / ".github/workflows/epic-closeout-validation.yml").read_text(encoding="utf-8")
    patterns = re.findall(r'(?m)^      - "([^"]+)"$', text.split("permissions:", 1)[0])
    tracked = [
        path
        for path in subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True, text=True
        ).stdout.split("\0")
        if path
    ]
    tooling = re.compile(
        r"\.github/workflows/epic-closeout-validation\.yml"
        r"|tools/qa/generate_epic_close_pack\.py"
        r"|schemas/(?:epic_)?close_candidate_source\.v[^/]*\.json"
    )
    close_pack = re.compile(
        r"audit/[A-Za-z0-9_.-]+_(?:close_candidate_source\.json|close_report\.md|MANIFEST\.json)"
    )
    selected = {path for path in tracked if _github_path_filter_selects(patterns, path)}
    assert selected == {path for path in tracked if tooling.fullmatch(path) or close_pack.fullmatch(path)}
    assert {
        ".github/workflows/epic-closeout-validation.yml",
        "tools/qa/generate_epic_close_pack.py",
        "schemas/close_candidate_source.v2.json",
        "schemas/epic_close_candidate_source.v1.json",
        "audit/HDE-CRD-0002_close_candidate_source.json",
        "audit/HDE-CRD-0002_MANIFEST.json",
    } <= selected
    # The selection script reads the same tooling paths as this test.
    assert (
        '          TOOLING_RE = re.compile(\n'
        '              r"\\.github/workflows/epic-closeout-validation\\.yml"\n'
        '              r"|tools/qa/generate_epic_close_pack\\.py"\n'
        '              r"|schemas/(?:epic_)?close_candidate_source\\.v[^/]*\\.json"\n'
        '          )\n'
    ) in text


@pytest.mark.parametrize(
    ("paths", "expected_lanes", "expected_reason"),
    [
        (["README.md"], set(), "documentation_only"),
        (["docs/plans/hde-epic038.md"], set(), "documentation_only"),
        (["docs/adr/hde/body_graphs_adr.md"], {"evidence"}, "selected_lanes"),
        (["docs/run/EPIC011_TEST_IDENTITIES.md"], {"evidence"}, "selected_lanes"),
        (["docs/run/PROD_ENDPOINTS.json"], {"evidence"}, "selected_lanes"),
        (["notes/d6_vendor_live_qa_discovery.md"], {"evidence"}, "selected_lanes"),
        (["audit/history/closed-run.json"], {"evidence"}, "selected_lanes"),
        (["audit/ops/hde-epic038/ops-03/result.json"], {"evidence"}, "selected_lanes"),
        (["artifacts/architecture/architecture_snapshot.keys_only.json"], {"evidence"}, "selected_lanes"),
        (["artifacts/epic020/bundles/capture.json"], {"evidence"}, "selected_lanes"),
        (["artifacts/runs/closed-run.json"], {"evidence"}, "selected_lanes"),
        (["artifacts/db_bridge/health.json"], {"evidence"}, "selected_lanes"),
        (["audit/qa/hde-epic039/00_meta/doc_deltas.md"], {"evidence"}, "selected_lanes"),
        (["catalog/manifest.json"], {"evidence", "release", "bench"}, "selected_lanes"),
        (["engine/narratives/router.py"], {"product", "release", "bench"}, "selected_lanes"),
        (["engine/db/adapter.py"], {"product", "db", "release", "bench"}, "selected_lanes"),
        (["adapter/http_reader.py"], {"product", "compat", "db", "release", "bench"}, "selected_lanes"),
        (["engine/bodygraph/vendor_client.py"], {"product", "rails", "release", "bench"}, "selected_lanes"),
        (["tools/qa/qa_harness.py"], {"evidence", "qa"}, "selected_lanes"),
        (["tools/qa/run_hde_epic024_harness.py"], {"evidence", "qa"}, "selected_lanes"),
        (["tools/qa/generate_epic_close_pack.py"], {"evidence", "qa"}, "selected_lanes"),
        (["tools/evidence/run_sanity_pipeline.py"], {"evidence", "release", "bench"}, "selected_lanes"),
        (["tools/evidence/update_evidence_index.py"], {"evidence", "release"}, "selected_lanes"),
        (["tools/evidence/generate_architecture_snapshot.py"], {"evidence", "product"}, "selected_lanes"),
        (["tests/evidence/test_architecture_snapshot.py"], {"evidence", "product"}, "selected_lanes"),
        (["ci/checks/run_rails_job_definitions.py"], {"rails", "release", "bench"}, "selected_lanes"),
        (["tests/adapter/test_env_guard_prod_variants.py"], {"product", "compat", "release"}, "selected_lanes"),
        (["engine/canon/__init__.py.REMOVED.md"], set(), "documentation_only"),
        (["engine/config/provider_loader.bak2"], {"evidence"}, "selected_lanes"),
        (["engine/serializer/canon.py.bak.20251022212047"], {"evidence"}, "selected_lanes"),
        (["scripts/card_close.sh.bak"], {"evidence"}, "selected_lanes"),
        (["scripts/hdctl.backup.py"], {"evidence"}, "selected_lanes"),
        (["catalog/manifest.json.path_proof.txt"], {"evidence"}, "selected_lanes"),
        (["schemas/hde_release_attestation.v1.json"], {"release", "bench"}, "selected_lanes"),
        (["schemas/architecture_snapshot.keys_only.v1.json"], {"evidence", "bench"}, "selected_lanes"),
        (["schemas/hde_epic038_direct_db_selection.v1.json"], {"db", "evidence", "release", "bench"}, "selected_lanes"),
        (["schemas/hde_epic038_ops03_result_summary.v1.json"], {"evidence", "bench"}, "selected_lanes"),
        (["schemas/epic_close_candidate_source.v1.json"], {"product", "compat", "release", "bench"}, "selected_lanes"),
        (["audit/gates/sanity_pipeline/sanity_pipeline.log.path_proof.txt"], {"evidence", "release"}, "selected_lanes"),
        (["tests/transport/headers/aux_text_200.snap.path_proof.txt"], {"evidence"}, "selected_lanes"),
        (["tests/README.md"], set(), "documentation_only"),
        ([".claude/settings.json"], set(classifier.LANES), "selected_lanes"),
        (["ci/checks/check_agents_md_citations.py"], {"product"}, "selected_lanes"),
        ([".github/workflows/ci.yml"], set(classifier.LANES), "selected_lanes"),
        ([".github/workflows/epic-closeout-validation.yml"], set(classifier.LANES), "selected_lanes"),
        (["ci/checks/classify_ci_changes.py"], set(classifier.LANES), "selected_lanes"),
    ],
)
def test_change_classifier_selects_expected_execution_scenarios(
    paths: list[str], expected_lanes: set[str], expected_reason: str
) -> None:
    result = classifier.classify_paths(paths)
    enabled = {lane for lane in classifier.LANES if result.flags[lane]}
    assert enabled == expected_lanes
    assert result.flags["needs_python"] is bool(expected_lanes)
    assert result.reason == expected_reason
    assert result.path_count == len(paths)


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        text=True,
        capture_output=True,
    )
    return result.stdout.strip()


def test_change_classifier_builds_safe_direct_test_targets(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    adapter = repo / "tests/adapter"
    unit = repo / "tests/unit"
    adapter.mkdir(parents=True)
    unit.mkdir(parents=True)
    (adapter / "test_env_guard_prod_variants.py").write_text(
        "def test_guard(): pass\n",
        encoding="utf-8",
    )
    (unit / "conftest.py").write_text("VALUE = 1\n", encoding="utf-8")
    (unit / "test_unit.py").write_text(
        "def test_unit(): pass\n",
        encoding="utf-8",
    )

    direct_targets = classifier.changed_test_targets(
        repo,
        (
            "tests/adapter/test_env_guard_prod_variants.py",
            "tests/unit/test_unit.py",
        ),
    )

    assert direct_targets == (
        "tests/adapter/test_env_guard_prod_variants.py",
        "tests/unit/test_unit.py",
    )

    fixture = adapter / "fixtures/input.json"
    fixture.parent.mkdir()
    fixture.write_text("{}\n", encoding="utf-8")
    symlink = adapter / "test_link.py"
    symlink.symlink_to(adapter / "test_env_guard_prod_variants.py")
    support_symlink = adapter / "fixtures_link"
    support_symlink.symlink_to(fixture.parent, target_is_directory=True)
    noncanonical_test = adapter / "test_reader.PY"
    noncanonical_test.write_text(
        f"import {classifier._HTTP_READER_MODULE}\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="CI_TEST_SUPPORT_OWNER_MISSING"):
        classifier.changed_test_targets(
            repo,
            ("tests/adapter/fixtures/input.json",),
        )
    with pytest.raises(ValueError, match="CI_TEST_TARGET_INVALID"):
        classifier.changed_test_targets(repo, ("tests/adapter/test_link.py",))
    with pytest.raises(ValueError, match="CI_TEST_TARGET_INVALID"):
        classifier.changed_test_targets(repo, ("tests/adapter/fixtures_link",))
    with pytest.raises(ValueError, match="CI_TEST_PYTHON_NAME_NONCANONICAL"):
        classifier.changed_test_targets(repo, ("tests/adapter/test_reader.PY",))
    with pytest.raises(ValueError, match="CI_TEST_SUPPORT_OWNER_MISSING"):
        classifier.changed_test_targets(ROOT, ("tests/unit/helpers.py",))
    with pytest.raises(ValueError, match="CI_TEST_SUPPORT_OWNER_MISSING"):
        classifier.changed_test_targets(repo, ("tests/deleted/helpers.py",))
    assert classifier.changed_test_targets(
        repo,
        ("tests/deleted/test_removed.py",),
    ) == ()
    with pytest.raises(ValueError, match="CI_REGISTERED_OWNER_TEST_DELETED"):
        classifier.changed_test_targets(
            repo,
            ("tests/unit/test_narratives_router.py",),
        )
    registered_link = unit / "test_narratives_router.py"
    registered_link.symlink_to(unit / "test_unit.py")
    with pytest.raises(ValueError, match="CI_REGISTERED_OWNER_TEST_INVALID"):
        classifier.changed_test_targets(
            repo,
            ("tests/unit/test_narratives_router.py",),
        )


def test_product_source_owner_policy_is_explicit_and_fail_closed() -> None:
    active_suffixes = {".json", ".py", ".sh", ".sql"}
    blocked: set[str] = set()
    handled: set[str] = set()
    for prefix in classifier._PRODUCT_PREFIXES:
        root = ROOT / prefix
        if not root.exists():
            continue
        for candidate in root.rglob("*"):
            if (
                not candidate.is_file()
                or candidate.is_symlink()
                or candidate.suffix.lower() not in active_suffixes
            ):
                continue
            rel = candidate.relative_to(ROOT).as_posix()
            try:
                classifier._product_owner_targets(ROOT, rel)
            except ValueError as exc:
                assert str(exc).startswith("CI_PRODUCT_OWNER_TEST_MISSING:"), rel
                blocked.add(rel)
            else:
                handled.add(rel)
    assert handled
    assert blocked
    assert "adapter/http_reader.py" in handled
    assert "engine/bodygraph/vendor_client.py" in handled
    # HDE-EPIC044 WU-PR-06: the HDAPI client has its 429 owner test.
    assert "engine/providers/vendor_http_hdapi.py" in handled
    assert "engine/serializer/canon.py" in handled
    assert "schemas/epic_close_candidate_source.v1.json" in handled
    assert "engine/errors/__init__.py" in blocked
    assert "adapter/cache_keys.py" in blocked

    assert classifier._EVIDENCE_GENERATOR_TEST_OWNERS
    for rel in sorted(classifier._EVIDENCE_GENERATOR_TEST_OWNERS):
        assert (ROOT / rel).is_file()
        classifier._evidence_generator_owner_targets(ROOT, rel)


def test_the_hdapi_client_selects_its_429_mapping_owner() -> None:
    # HDE-EPIC044 WU-PR-06 (HDE-COAG003.2): a change to the HDAPI client runs the 429
    # mapping test, which stays in the full-validation supplement as well.
    source = "engine/providers/vendor_http_hdapi.py"
    owner = "tests/provider/test_hdapi_error_mapping.py"
    assert classifier.changed_test_targets(ROOT, (source,)) == (owner,)
    flags = classifier.classify_paths((source,)).flags
    assert {lane for lane in classifier.LANES if flags[lane]} == {"product", "release", "bench"}
    assert owner in classifier._FULL_VALIDATION_SUPPLEMENTAL_TESTS
    assert owner in classifier._full_validation_test_targets()


@pytest.mark.parametrize("source", [
    "catalog/channels_v1.json", "schemas/channels_v1.schema.json",
])
def test_pr01_channel_sources_select_complete_catalog_and_gate_owners(source: str) -> None:
    owners = (
        "tests/compare/test_arrays_as_sets.py",
        "tests/config/test_registry_catalog_contract.py",
        "tests/config/test_typed_bundles.py",
        "tests/evidence/test_canonical_json_gate_check_outputs.py",
    )
    if source == "catalog/channels_v1.json":
        # HDE-EPIC042 WU-PR-04 (O-1): the v2 fixture configuration binds it by hash.
        owners += (
            "tests/config/test_magic10_v2_loader.py",
            "tests/evidence/test_hde_epic042_v2_contract_evidence.py",
        )
    if source == "schemas/channels_v1.schema.json":
        # HDE-CRD-0004 WU-PR-02 (S06): the HDE-EPIC042 pr-04 record binds it.
        owners += (PR04_OWNER,)
    if source in S16_TRIGGER_FILES:
        owners += (S16_OWNER_TEST,)
    assert classifier.changed_test_targets(ROOT, (source,)) == tuple(sorted(owners))
    assert classifier._lanes_for_path(source) == {"product", "compat", "release", "bench"}


# HDE-EPIC043 WU-PR-10: the v1 contract module retired with its subject at the v2 cut. The v1
# configuration and the v1 result schemas are read by the v2 contract module; the v1 mechanics
# schema has no reader left, so its change fails closed until an owner is registered.
@pytest.mark.parametrize("source", [
    "catalog/magic10_mechanics_v1.json",
    "schemas/magic10_result_v1.schema.json",
    "schemas/magic10_compat_result_v1.schema.json",
])
def test_pr01_mechanics_sources_have_the_real_contract_owner(source: str) -> None:
    owners = ("tests/config/test_magic10_v2_contracts.py",)
    if source in S16_TRIGGER_FILES:
        owners += (S16_OWNER_TEST,)
    assert classifier.changed_test_targets(ROOT, (source,)) == owners
    assert classifier._lanes_for_path(source) == {"product", "compat", "release", "bench"}


def test_pr01_retired_v1_mechanics_schema_has_no_owner_and_fails_closed() -> None:
    source = "schemas/magic10_mechanics_v1.schema.json"
    assert source not in classifier._PRODUCT_TEST_OWNER_PATHS
    with pytest.raises(ValueError) as caught:
        classifier.changed_test_targets(ROOT, (source,))
    assert str(caught.value) == f"CI_PRODUCT_OWNER_TEST_MISSING:{source}"


def test_v2_configuration_has_its_contract_loader_evidence_config_and_s16_owners() -> None:
    source = "catalog/magic10_mechanics_v2.json"
    assert classifier.changed_test_targets(ROOT, (source,)) == (
        "tests/config/test_config_artifacts.py",
        "tests/config/test_magic10_v2_contracts.py",
        "tests/config/test_magic10_v2_loader.py",
        CORE_OWNER,
        "tests/evidence/test_hde_epic042_v2_contract_evidence.py",
        S16_OWNER_TEST,
    )
    assert classifier._lanes_for_path(source) == {"product", "compat", "release", "bench"}


# HDE-EPIC043 WU-PR-11: the typed-bundle consumer schemas and the v2 bundle-evidence writer.
@pytest.mark.parametrize("source", [
    "docs/schemas/config_bundle_be.json",
    "docs/schemas/config_bundle_fe.json",
])
def test_bundle_consumer_schemas_select_their_bundle_config_and_evidence_owners(source: str) -> None:
    owners = (
        "tests/config/test_config_artifacts.py",
        "tests/config/test_typed_bundles.py",
        "tests/evidence/test_hde_epic043_v2_bundle_evidence.py",
    )
    if source in S16_TRIGGER_FILES:
        owners += (S16_OWNER_TEST,)
    assert classifier.changed_test_targets(ROOT, (source,)) == tuple(sorted(owners))
    assert classifier._lanes_for_path(source) == {"evidence", "release"}


def test_v2_bundle_evidence_writer_selects_its_owner_test() -> None:
    source = "tools/evidence/generate_hde_epic043_v2_bundle_evidence.py"
    assert classifier.changed_test_targets(ROOT, (source,)) == (
        "tests/evidence/test_hde_epic043_v2_bundle_evidence.py",
    )


# HDE-EPIC043 WU-PR-12: the v2 integration-evidence writer (HDE-CONJ010.6).
def test_v2_integration_evidence_writer_selects_its_owner_test() -> None:
    source = "tools/evidence/generate_hde_epic043_v2_integration_evidence.py"
    assert classifier.changed_test_targets(ROOT, (source,)) == (
        "tests/evidence/test_hde_epic043_v2_integration_evidence.py",
    )


# HDE-EPIC043 WU-PR-13: the v2 proof family record writer (HDE-DIST008.1).
def test_v2_proof_family_record_writer_selects_its_owner_test() -> None:
    source = "tools/evidence/generate_hde_epic043_v2_proof_family_record.py"
    assert classifier.changed_test_targets(ROOT, (source,)) == (
        "tests/evidence/test_hde_epic043_v2_proof_family_record.py",
    )


# HDE-EPIC043 WU-PR-14: the FERM009 observation report writer (HDE-FERM009).
def test_ferm009_observation_report_writer_selects_its_owner_test() -> None:
    source = "tools/evidence/generate_hde_epic043_ferm009_observation_report.py"
    assert classifier.changed_test_targets(ROOT, (source,)) == (
        "tests/evidence/test_hde_epic043_ferm009_observation_report.py",
    )


# --- HDE-CRD-0004 WU-PR-02 (S06; ADR-01 D-2; IF-6): record owners selected from bound inputs ---

# Bound inputs whose single-path change already fails classification by its own refusal;
# the record selection keeps each refusal.
BOUND_INPUTS_WITH_EXISTING_REFUSALS = {
    "engine/runtime/determinism_env.py": "CI_PRODUCT_OWNER_TEST_MISSING",
    "schemas/gates_v1.schema.json": "CI_PRODUCT_OWNER_TEST_MISSING",
    "scripts/hdctl.py": "CI_PRODUCT_OWNER_TEST_MISSING",
    "tests/conftest.py": "CI_TEST_SUPPORT_OWNER_MISSING",
}


def _record_copy(tmp_path: Path, files: tuple[str, ...], commit: str | None = None) -> tuple[Path, str]:
    """Commit the real bytes of ``files``, at ``commit`` when given, and their real Index entries in a new repository."""
    repo = tmp_path / "repo"
    for rel in files:
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if commit is None:
            target.write_bytes((ROOT / rel).read_bytes())
        else:
            target.write_bytes(subprocess.run(["git", "cat-file", "blob", f"{commit}:{rel}"], cwd=ROOT,
                                              check=True, capture_output=True).stdout)
    entries = [
        entry
        for entry in json.loads((ROOT / "docs/evidence/INDEX.json").read_text(encoding="utf-8"))
        if entry["discovered_physical_path"] in files
    ]
    index = repo / "docs/evidence/INDEX.json"
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_text(json.dumps(entries) + "\n", encoding="utf-8")
    _git(repo, "init")
    _git(repo, "config", "user.email", "ci-classifier@example.invalid")
    _git(repo, "config", "user.name", "CI classifier test")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    return repo, _git(repo, "rev-parse", "HEAD")


def _commit_head(repo: Path) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "head")
    return _git(repo, "rev-parse", "HEAD")


def test_s06_discovery_finds_exactly_the_nine_records_and_their_writers() -> None:
    records = classifier._governed_evidence_records(ROOT)
    assert {record: len(bound) for record, bound in records.items()} == S06_RECORD_BOUND_COUNTS
    writers = classifier._evidence_record_writers(ROOT)
    assert {record: writers[record] for record in records} == {
        record: frozenset({writer}) for record, writer in S06_RECORD_WRITERS.items()
    }
    for record, writer in S06_RECORD_WRITERS.items():
        assert classifier._EVIDENCE_GENERATOR_TEST_OWNERS[writer] == (S06_RECORD_OWNERS[record],)


def test_s06_every_bound_input_selects_its_record_owner_and_keeps_existing_refusals() -> None:
    records = classifier._governed_evidence_records(ROOT)
    bound_paths = {path for bound in records.values() for path in bound}
    assert set(BOUND_INPUTS_WITH_EXISTING_REFUSALS) <= bound_paths
    for record, bound in records.items():
        for path in sorted(bound):
            if path in BOUND_INPUTS_WITH_EXISTING_REFUSALS:
                code = BOUND_INPUTS_WITH_EXISTING_REFUSALS[path]
                with pytest.raises(ValueError, match=f"^{code}:{re.escape(path)}$"):
                    classifier.changed_test_targets(ROOT, (path,))
                assert S06_RECORD_OWNERS[record] in classifier._evidence_record_owner_targets(ROOT, (path,))
            else:
                assert S06_RECORD_OWNERS[record] in classifier.changed_test_targets(ROOT, (path,)), path


def test_s06_a_bound_input_change_selects_the_pr13_owner_in_a_copy(tmp_path: Path) -> None:
    # Criterion 1. Real input: the updater changes of WU-PR-14 and QA step T12 (RA-20261127-35).
    updater = "tools/evidence/update_evidence_index.py"
    repo, base = _record_copy(tmp_path, (
        PR13_RECORD, RECORD_WRITERS[PR13_RECORD], PR13_OWNER, updater,
        *classifier._EVIDENCE_HELPER_TEST_OWNERS[updater],
    ))
    (repo / updater).write_bytes((repo / updater).read_bytes() + b"# changed\n")
    head = _commit_head(repo)
    result = classifier.classify_git_change(repo, base, head, event_name="push")
    assert PR13_OWNER in result.test_targets


@pytest.mark.parametrize("source", [
    "tests/m10_v2/test_switch.py",  # WU-PR-05
    "tools/evidence/update_evidence_index.py",  # CD-1's QA registration
])
def test_s06_planned_pr13_input_changes_select_its_owner(source: str) -> None:
    # Criterion 1. Real inputs: the planned changes of WU-PR-05 and CD-1.
    assert PR13_OWNER in classifier.changed_test_targets(ROOT, (source,))


def test_s06_a_tested_input_record_owner_is_selected_by_the_manifest_in_a_copy(tmp_path: Path) -> None:
    # Criterion 2. Real input: catalog/manifest.json, which WU-PR-08's cut changes.
    manifest = "catalog/manifest.json"
    repo, base = _record_copy(tmp_path, (
        PR04_RECORD, RECORD_WRITERS[PR04_RECORD], PR04_OWNER, manifest,
        *classifier._PRODUCT_TEST_OWNER_PATHS[manifest],
    ))
    body = (repo / manifest).read_bytes()
    stamp = re.search(rb'"built_at_utc":"([^"]+)"', body).group(1)
    later = b"2099-01-01T00:00:00Z" if stamp != b"2099-01-01T00:00:00Z" else b"2098-01-01T00:00:00Z"
    (repo / manifest).write_bytes(body.replace(b'"built_at_utc":"' + stamp + b'"', b'"built_at_utc":"' + later + b'"'))
    head = _commit_head(repo)
    result = classifier.classify_git_change(repo, base, head, event_name="push")
    assert result.test_targets == (PR04_OWNER,)
    assert classifier.changed_test_targets(ROOT, (manifest,)) == tuple(sorted(RECORD_OWNERS.values()))


@pytest.mark.parametrize("record", sorted(RECORD_OWNERS))
def test_s06_a_record_change_selects_its_owner(record: str) -> None:
    # Criterion 3. Real input: the re-derivations WU-PR-05, WU-PR-06 and WU-PR-08 commit.
    assert classifier.changed_test_targets(ROOT, (record,)) == (RECORD_OWNERS[record],)


def test_s06_a_record_change_selects_its_owner_in_a_copy(tmp_path: Path) -> None:
    # Criterion 3, through the Git path.
    repo, base = _record_copy(tmp_path, (PR13_RECORD, RECORD_WRITERS[PR13_RECORD], PR13_OWNER))
    record = repo / PR13_RECORD
    record.write_bytes(record.read_bytes().replace(b"run.actor: ", b"run.actor: re-derived "))
    head = _commit_head(repo)
    result = classifier.classify_git_change(repo, base, head, event_name="push")
    assert result.test_targets == (PR13_OWNER,)


def test_s06_a_record_whose_writer_has_no_owner_mapping_fails_closed_by_name(tmp_path: Path) -> None:
    # Criterion 4. Real input: a new writer added without an owner test.
    manifest = "catalog/manifest.json"
    repo, base = _record_copy(tmp_path, (manifest,))
    writer = "tools/evidence/generate_hde_crd0004_new_record.py"
    record = "audit/qa/hde-crd-0004/new/new_record.txt"
    (repo / writer).parent.mkdir(parents=True)
    (repo / writer).write_text(f'OUT_REL = "{record}"\n', encoding="utf-8")
    digest = hashlib.sha256((repo / manifest).read_bytes()).hexdigest()
    (repo / record).parent.mkdir(parents=True)
    (repo / record).write_text(
        f"tested_inputs.count: 1\ninput.{manifest}.sha256: {digest}\n", encoding="utf-8"
    )
    index = repo / "docs/evidence/INDEX.json"
    index.write_text(json.dumps([{"discovered_physical_path": record}]) + "\n", encoding="utf-8")
    head = _commit_head(repo)
    with pytest.raises(ValueError, match=f"^CI_EVIDENCE_RECORD_OWNER_MISSING:{re.escape(record)}$"):
        classifier.classify_git_change(repo, base, head, event_name="push")


# WU-PR-05's merge on main: the last commit whose pr-12 record binds the six S04 tools that WU-PR-06 deletes.
S04_TOOLS_BOUND_COMMIT = "0c0e1283e8992b0d4b69bf39a74deb7e2b8dd35f"


def test_s06_a_deleted_bound_input_selects_its_record_owner(tmp_path: Path) -> None:
    # Real input: WU-PR-06's deletion of the six S04 tools, reproduced from the last commit whose pr-12
    # record binds them. The deleted path selects the record's owner, which also owns its retirement.
    tool = "scripts/validate/sidecar_check.py"
    repo, base = _record_copy(tmp_path, (PR12_RECORD, RECORD_WRITERS[PR12_RECORD], PR12_OWNER, tool),
                              commit=S04_TOOLS_BOUND_COMMIT)
    (repo / tool).unlink()
    head = _commit_head(repo)
    paths = classifier.git_changed_paths(repo, base, head)
    assert paths == (tool,)
    assert classifier._evidence_record_owner_targets(repo, paths) == (PR12_OWNER,)
    assert classifier.changed_test_targets(repo, paths) == (PR12_OWNER,)


# --- HDE-CRD-0004 WU-REM-01 (S06; IF-6 as overlaid, PF10 2.18 R-1): JSON source_sha256 records ---


def test_s06_json_records_are_exactly_the_four_engine_core_records() -> None:
    # Criteria 2 and 4. Real inputs: every governed primary on the checkout.
    records = classifier._governed_evidence_records(ROOT)
    for record in CORE_RECORDS:
        payload = json.loads((ROOT / record).read_text(encoding="utf-8"))
        assert records[record] == frozenset(payload["source_sha256"]) == frozenset(CORE_BOUND_INPUTS)
    governed = classifier._load_governed_primary_paths(ROOT)
    for primary in NESTED_SOURCE_SHA256_PRIMARIES:
        assert primary in governed
        assert b'"source_sha256"' in (ROOT / primary).read_bytes()
        assert primary not in records


@pytest.mark.parametrize("source", CORE_BOUND_INPUTS)
def test_s06_each_engine_core_bound_input_selects_its_owner_in_a_copy(tmp_path: Path, source: str) -> None:
    # Criterion 1 (selection). Real inputs: each of the 14 paths the four records bind.
    repo, base = _record_copy(tmp_path, (
        *CORE_RECORDS, CORE_WRITER, CORE_OWNER, source,
        *classifier.changed_test_targets(ROOT, (source,)),
        *classifier._PRODUCT_TEST_OWNER_PATHS.get(source, ()),
    ))
    (repo / source).write_bytes((repo / source).read_bytes() + b"\n")
    head = _commit_head(repo)
    result = classifier.classify_git_change(repo, base, head, event_name="push")
    assert CORE_OWNER in result.test_targets


@pytest.mark.parametrize("record", CORE_RECORDS)
def test_s06_an_engine_core_record_change_selects_its_owner(record: str) -> None:
    # Criterion 1. Real input: the writer's re-derivation of a record.
    assert classifier.changed_test_targets(ROOT, (record,)) == (CORE_OWNER,)


@pytest.fixture(scope="module")
def core_owner_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A temporary copy of the tracked files the engine-core owner test reads."""
    copy = tmp_path_factory.mktemp("core_owner_copy")
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", "engine", "tools", "tests", "artifacts/core", "catalog",
         "math", "schemas", "docs/schemas", "errors", "pytest.ini"],
        cwd=ROOT, check=True, capture_output=True,
    ).stdout.split(b"\0")
    for raw in filter(None, listed):
        rel = raw.decode("utf-8")
        source = ROOT / rel
        if source.is_symlink() or not source.is_file():
            continue
        target = copy / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
    return copy


CORE_OWNER_DIGEST_TEST = f"{CORE_OWNER}::test_current_proofs_bind_actual_sources_and_behavior"


def _run_core_owner(copy: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", CORE_OWNER_DIGEST_TEST],
        cwd=copy, env={**os.environ, "PYTHONPATH": str(copy)}, capture_output=True, text=True, check=False,
    )


# The review's T-10 pair: a release member and a non-member.
@pytest.mark.parametrize("source", ["engine/magic10_v2/calculation.py", "engine/core/__init__.py"])
def test_s06_un_rederived_engine_core_records_fail_their_owner_in_a_copy(core_owner_copy: Path, source: str) -> None:
    # Criterion 1 (failure). The owner test passes on the copy, fails after a one-byte change
    # to a bound input without re-derivation, and passes again once the byte is restored.
    target = core_owner_copy / source
    original = target.read_bytes()
    assert _run_core_owner(core_owner_copy).returncode == 0
    target.write_bytes(original + b"\n")
    try:
        failed = _run_core_owner(core_owner_copy)
    finally:
        target.write_bytes(original)
    assert failed.returncode == 1, failed.stdout
    assert "1 failed" in failed.stdout
    assert _run_core_owner(core_owner_copy).returncode == 0


def _json_record_copy(tmp_path: Path, member: object) -> tuple[Path, str]:
    record = CORE_RECORDS[2]
    repo, _ = _record_copy(tmp_path, (record,))
    payload = json.loads((repo / record).read_text(encoding="utf-8"))
    payload["source_sha256"] = member
    (repo / record).write_text(json.dumps(payload) + "\n", encoding="utf-8")
    return repo, record


_DIGEST = "0" * 64


@pytest.mark.parametrize("member", [
    {},
    [["engine/core/core.py", _DIGEST]],
    "engine/core/core.py",
    {"engine/core/core.py": _DIGEST.upper().replace("0", "A")},
    {"engine/core/core.py": _DIGEST[:63]},
    {"engine/core/core.py": 0},
    {"/engine/core/core.py": _DIGEST},
    {"../engine/core/core.py": _DIGEST},
], ids=["empty", "list", "string", "uppercase", "short", "number", "absolute", "parent"])
def test_s06_a_malformed_top_level_source_sha256_fails_closed_by_name(tmp_path: Path, member: object) -> None:
    # Criterion 2.
    repo, record = _json_record_copy(tmp_path, member)
    with pytest.raises(ValueError, match=f"^CI_EVIDENCE_RECORD_BINDING_UNPARSED:{re.escape(record)}$"):
        classifier._governed_evidence_records(repo)


def test_s06_an_unparseable_json_record_fails_closed_by_name(tmp_path: Path) -> None:
    # Criterion 2. Real input: a record truncated by an interrupted write.
    record = CORE_RECORDS[2]
    repo, _ = _record_copy(tmp_path, (record,))
    body = (repo / record).read_bytes()
    (repo / record).write_bytes(body[: len(body) // 2])
    with pytest.raises(ValueError, match=f"^CI_EVIDENCE_RECORD_INVALID:{re.escape(record)}$"):
        classifier._governed_evidence_records(repo)


def test_s06_dict_literal_values_claim_only_governed_records() -> None:
    # RR-2. Real inputs: the 26 module-level dict literals of string constants under
    # tools/evidence/generate_*.py, among them the sampler writer's, whose values are governed
    # primaries but not records, and strings such as "UTC".
    records = classifier._governed_evidence_records(ROOT)
    writers = classifier._evidence_record_writers(ROOT)
    for record in CORE_RECORDS:
        assert writers[record] == frozenset({CORE_WRITER})
    assert not any("tools/evidence/generate_sampler_evidence.py" in claim for claim in writers.values())
    dict_only = {
        record for record, claim in writers.items() if CORE_WRITER in claim
    }
    assert dict_only == set(CORE_RECORDS) <= set(records)
    assert not {"C", "UTC", "0", "1"} & set(writers)


def _second_writer_copy(tmp_path: Path, record: str, *files: str) -> Path:
    repo, _ = _record_copy(tmp_path, (record, *files))
    second = repo / "tools/evidence/generate_hde_crd0004_second_writer.py"
    second.parent.mkdir(parents=True, exist_ok=True)
    second.write_text(f'RECORDS = {{"record": "{record}"}}\n', encoding="utf-8")
    return repo


def test_s06_a_second_dict_literal_writer_of_a_json_record_fails_closed_by_name(tmp_path: Path) -> None:
    record = CORE_RECORDS[2]
    repo = _second_writer_copy(tmp_path, record, CORE_WRITER, CORE_OWNER)
    with pytest.raises(ValueError, match=f"^CI_EVIDENCE_RECORD_WRITER_AMBIGUOUS:{re.escape(record)}$"):
        classifier._evidence_record_owner_targets(repo, (record,))


def test_s06_a_dict_literal_never_joins_an_out_rel_claim(tmp_path: Path) -> None:
    # RR-2: another writer's dict naming an OUT_REL record leaves that record's one writer.
    repo = _second_writer_copy(tmp_path, PR13_RECORD, RECORD_WRITERS[PR13_RECORD], PR13_OWNER)
    assert classifier._evidence_record_writers(repo)[PR13_RECORD] == frozenset({RECORD_WRITERS[PR13_RECORD]})
    assert classifier._evidence_record_owner_targets(repo, (PR13_RECORD,)) == (PR13_OWNER,)


def test_s06_a_json_record_without_a_writer_fails_closed_by_name(tmp_path: Path) -> None:
    record = CORE_RECORDS[2]
    repo, _ = _record_copy(tmp_path, (record,))
    with pytest.raises(ValueError, match=f"^CI_EVIDENCE_RECORD_WRITER_MISSING:{re.escape(record)}$"):
        classifier._evidence_record_owner_targets(repo, (record,))


def test_s06_a_dict_literal_writer_without_an_owner_mapping_fails_closed_by_name(tmp_path: Path) -> None:
    record = CORE_RECORDS[2]
    repo = _second_writer_copy(tmp_path, record)
    with pytest.raises(ValueError, match=f"^CI_EVIDENCE_RECORD_OWNER_MISSING:{re.escape(record)}$"):
        classifier._evidence_record_owner_targets(repo, (record,))


def test_pr02_loader_gate_and_bundle_have_exact_behavioral_owners() -> None:
    assert classifier.changed_test_targets(ROOT, ("engine/bodygraph/gates.py",)) == (
        "tests/bodygraph/test_gates.py",
        CORE_OWNER,
        S16_OWNER_TEST,
    )
    assert classifier.changed_test_targets(ROOT, ("engine/config/registry_loader.py",)) == (
        "tests/config/test_alias_policy_enforcement.py",
        "tests/config/test_config_loader_unknown_ids_fail_closed.py",
        "tests/config/test_execution_coherence.py",
        "tests/config/test_magic10_v2_loader.py",
        "tests/config/test_manifest_schema.py",
        "tests/config/test_production_admission.py",
        "tests/config/test_registry_catalog_contract.py",
        "tests/config/test_typed_bundles.py",
        CORE_OWNER,
        "tests/evidence/test_hde_epic042_v2_contract_evidence.py",
        "tests/m10_v2/test_switch.py",
        S16_OWNER_TEST,
    )
    # HDE-CRD-0004 WU-PR-02 (S06): the HDE-EPIC043 pr-11 record binds it.
    assert classifier.changed_test_targets(ROOT, ("engine/config/bundles.py",)) == (
        "tests/config/test_typed_bundles.py",
        PR11_OWNER,
    )


@pytest.mark.parametrize("source", [
    "engine/serializer/canon.py",
    "engine/stable/sercanon.py",
    "engine/categories/registry.py",
])
def test_pr02_executing_module_changes_select_coherence_proof(source: str) -> None:
    assert "tests/config/test_execution_coherence.py" in classifier.changed_test_targets(ROOT, (source,))


@pytest.mark.parametrize("path", [
    ".backup_epic004/changelog_20251024121758.tgz",
    "_backup_1761350008.tgz",
    "_backup_corrupted_1761349750.tgz",
    "_backup_corrupted_1761349780.tgz",
    "handoff/epic004_live_evidence_20251022T202304Z.tar.gz",
])
def test_retired_archive_paths_keep_evidence_validation(path: str) -> None:
    assert classifier._lanes_for_path(path) == {"evidence"}


def test_archive_retirement_does_not_open_a_new_unclassified_namespace() -> None:
    assert classifier._lanes_for_path("handoff/new_runtime.py") is None
    assert classifier._lanes_for_path(".backup_epic004/new_runtime.py") is None


@pytest.mark.parametrize("source", [
    "tools/config/artifacts.py", "tools/config/generate_config_artifacts.py",
    "tools/config/generate_bundles.py",
])
def test_pr01_config_writers_select_publication_owners_and_lanes(source: str) -> None:
    # HDE-CRD-0004 WU-PR-02 (S06): the HDE-EPIC043 records that bind each writer.
    record_owners = {
        "tools/config/artifacts.py": (PR12_OWNER, PR13_OWNER),
        "tools/config/generate_config_artifacts.py": (PR13_OWNER,),
        "tools/config/generate_bundles.py": (),
    }
    assert classifier.changed_test_targets(ROOT, (source,)) == tuple(sorted((
        "tests/config/test_config_artifacts.py", "tests/config/test_typed_bundles.py",
        *record_owners[source],
    )))
    assert classifier._lanes_for_path(source) == {"evidence", "release"}


def test_pr01_report_arrays_and_updater_keep_their_real_owners() -> None:
    source = "tools/generate_registry_report.py"
    assert classifier.changed_test_targets(ROOT, (source,)) == (
        "tests/config/test_registry_report.py",
        "tests/config/test_registry_report_determinism.py",
        "tests/config/test_registry_report_indexing.py",
    )
    assert classifier._lanes_for_path(source) == {"evidence", "release"}
    assert classifier.changed_test_targets(ROOT, ("tools/evidence/generate_arrays_as_sets_report.py",)) == (
        "tests/compare/test_arrays_as_sets.py",
    )
    updater = "tools/evidence/update_evidence_index.py"
    assert classifier._EVIDENCE_HELPER_TEST_OWNERS[updater] == (
        "tests/evidence/test_evidence_index_missing_state.py",
        "tests/evidence/test_evidence_tool_ownership.py",
        "tests/config/test_config_artifacts.py",
    )
    # HDE-CRD-0004 WU-PR-02 (S06): the HDE-EPIC043 pr-13 record binds it.
    assert classifier.changed_test_targets(ROOT, (updater,)) == (
        "tests/config/test_config_artifacts.py", "tests/evidence/test_evidence_tool_ownership.py",
        PR13_OWNER,
    )


@pytest.mark.parametrize("source,owner,error", [
    ("catalog/channels_v1.json", "tests/config/test_registry_catalog_contract.py", "CI_PRODUCT_OWNER_TEST_INVALID"),
    ("catalog/magic10_mechanics_v2.json", "tests/config/test_magic10_v2_contracts.py", "CI_PRODUCT_OWNER_TEST_INVALID"),
    ("tools/config/artifacts.py", "tests/config/test_config_artifacts.py", "CI_CONFIG_WRITER_OWNER_INVALID"),
    ("tools/evidence/generate_arrays_as_sets_report.py", "tests/compare/test_arrays_as_sets.py", "CI_EVIDENCE_OWNER_TEST_INVALID"),
    ("tests/config/helpers.py", "tests/config/test_registry_catalog_contract.py", "CI_TEST_SUPPORT_OWNER_INVALID"),
])
def test_pr01_missing_or_symlinked_behavioral_owner_refuses(
    tmp_path: Path, source: str, owner: str, error: str
) -> None:
    repo = tmp_path / "repo"
    _materialize_test_targets(repo, tuple(sorted(
        classifier._registered_owner_test_paths() - set(classifier._FIXED_LANE_TEST_DIRECTORIES)
    )))
    candidate = repo / source
    candidate.parent.mkdir(parents=True, exist_ok=True)
    candidate.write_text("# source fixture\n", encoding="utf-8")
    missing = repo / owner
    missing.unlink()
    with pytest.raises(ValueError, match=error):
        classifier.changed_test_targets(repo, (source,))
    target = tmp_path / "external_test.py"
    target.write_text("def test_external(): pass\n", encoding="utf-8")
    missing.symlink_to(target)
    with pytest.raises(ValueError, match=error):
        classifier.changed_test_targets(repo, (source,))


def test_pr01_support_mapping_is_exact_and_new_modules_join_full_validation(tmp_path: Path) -> None:
    owners = classifier.changed_test_targets(ROOT, ("tests/config/helpers.py",))
    assert set(owners) == {
        "tests/config/test_registry_catalog_contract.py",
        "tests/config/test_alias_policy_enforcement.py", "tests/config/test_config_loader_unknown_ids_fail_closed.py",
        "tests/config/test_manifest_schema.py", "tests/config/test_production_admission.py", "tests/config/test_registry_report.py",
        "tests/config/test_registry_report_determinism.py", "tests/config/test_registry_report_indexing.py",
        "tests/config/test_config_artifacts.py", "tests/config/test_typed_bundles.py",
        "tests/config/test_execution_coherence.py",
        # HDE-CRD-0004 WU-PR-02 (S06): the HDE-EPIC043 pr-13 record binds it.
        PR13_OWNER,
    }
    for unknown in ("tests/config/unowned_helper.py", "tools/config/unowned_writer.py", "catalog/unowned.json"):
        p = tmp_path / unknown
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# unowned\n", encoding="utf-8")
        with pytest.raises(ValueError, match="CI_(TEST_SUPPORT_OWNER|SOURCE_OWNER_TEST|PRODUCT_OWNER_TEST)_MISSING"):
            classifier.changed_test_targets(tmp_path, (unknown,))
    for new_test in (
        "tests/bodygraph/test_gates.py",
        "tests/config/test_registry_catalog_contract.py",
        "tests/config/test_production_admission.py",
        "tests/config/test_execution_coherence.py",
    ):
        assert new_test in classifier._FULL_VALIDATION_SUPPLEMENTAL_TESTS
        assert new_test in classifier._full_validation_test_targets()
    assert classifier._lanes_for_path("ci/checks/classify_ci_changes.py") == set(classifier.LANES)


def test_pr02_changed_paths_keep_all_lanes_and_exact_new_test_targets() -> None:
    changed = (
        "engine/bodygraph/gates.py",
        "engine/config/registry_loader.py",
        "tests/config/helpers.py",
        "tests/bodygraph/test_gates.py",
        "tests/config/test_production_admission.py",
        "tests/config/test_manifest_schema.py",
        "ci/checks/classify_ci_changes.py",
        "tests/evidence/test_rails_ci_workflow_integration.py",
    )
    lanes = set().union(*(classifier._lanes_for_path(path) for path in changed))
    assert lanes == set(classifier.LANES)
    assert classifier.changed_test_targets(ROOT, changed[:2]) == (
        "tests/bodygraph/test_gates.py",
        "tests/config/test_alias_policy_enforcement.py",
        "tests/config/test_config_loader_unknown_ids_fail_closed.py",
        "tests/config/test_execution_coherence.py",
        "tests/config/test_magic10_v2_loader.py",
        "tests/config/test_manifest_schema.py",
        "tests/config/test_production_admission.py",
        "tests/config/test_registry_catalog_contract.py",
        "tests/config/test_typed_bundles.py",
        CORE_OWNER,
        "tests/evidence/test_hde_epic042_v2_contract_evidence.py",
        "tests/m10_v2/test_switch.py",
        S16_OWNER_TEST,
    )


def test_http_reader_owner_guard_is_selected_without_fixed_lane_duplication(
    tmp_path: Path,
) -> None:
    guard = classifier._HTTP_READER_OWNERSHIP_GUARD
    assert {
        target
        for target in classifier._HTTP_READER_TEST_OWNERS
        if classifier._fixed_lane_covers_test_target(
            "adapter/http_reader.py", target
        )
    } == {
        "tests/adapter/test_compat_http_dev.py",
        "tests/adapter/test_compat_http_parity.py",
        "tests/db/test_conn_env_only.py",
        "tests/db/test_no_import_time_connect.py",
        "tests/http/test_compat_endpoint_contract.py",
        "tests/runtime/test_identity.py",
        "tests/transport/test_internal_version_contract.py",
    }
    assert classifier.changed_test_targets(
        ROOT,
        ("adapter/http_reader.py",),
    ) == (
        "tests/adapter/test_dev_sampler_http.py",
        "tests/adapter/test_diagnostic_writer.py",
        "tests/adapter/test_gate_auth.py",
        "tests/cli/test_aux_preview.py",
        "tests/compat/test_abba_parity.py",
        "tests/compliance/test_logging_filter_keys_only_and_redactions.py",
        "tests/compliance/test_production_log_redaction.py",
        # HDE-EPIC044 WU-PR-12: forces its 500 through adapter.http_reader's payload seam.
        "tests/compliance/test_production_request_line_labels.py",
        "tests/evidence/test_hdapi_v2_contract_inventory.py",
        guard,
        "tests/http/test_dev_conjunction_http.py",
        "tests/http/test_endpoint_catalog.py",
        "tests/http/test_production_no_store_matrix.py",
        "tests/http/test_reader_a7_transport.py",
        "tests/http/test_reader_post_v1.py",
        "tests/http/test_reader_post_v2.py",
        "tests/m10_v2/test_switch.py",
        "tests/runtime/test_emit_public_legacy_helper.py",
        "tests/transport/test_aux_narrative.py",
        "tests/transport/test_ops_rails_refusal.py",
        "tests/transport/test_writers_errors_headers.py",
    )

    repo = tmp_path / "repo"
    new_consumer = "tests/http/test_new_reader_case.py"
    registered_consumer = "tests/http/test_reader_a7_transport.py"
    seam_consumer = "tests/http/test_dynamic_reader_case.py"
    raw_consumer = "tests/http/test_raw_dynamic_reader_case.py"
    concatenated_consumer = "tests/http/test_concatenated_reader_case.py"
    support_consumer = "tests/qa/reader_helper.py"
    static_support_consumer = "tests/qa/static_reader_helper.py"
    innocent_literal = "tests/http/test_reader_name_constant.py"
    dynamic_owners = sorted(classifier._HTTP_READER_DYNAMIC_TEST_OWNERS)
    module = classifier._HTTP_READER_MODULE
    for path, body in (
        (guard, "def test_registry(): pass\n"),
        (new_consumer, f"import {module}\n\ndef test_reader(): pass\n"),
        (registered_consumer, "def test_reader_no_longer_imports(): pass\n"),
        (
            seam_consumer,
            f"from {classifier._HTTP_READER_TEST_IMPORT_MODULE} "
            "import import_http_reader_for_test\n\n"
            "def test_reader(): return import_http_reader_for_test()\n",
        ),
        (
            raw_consumer,
            "import importlib\n\n"
            f"importlib.import_module(name={module!r})\n",
        ),
        (
            concatenated_consumer,
            "import importlib\n\n"
            "importlib.import_module('adapter.' + 'http_reader')\n",
        ),
        (
            support_consumer,
            "import importlib\n"
            "importlib.import_module('adapter.' + 'http_reader')\n",
        ),
        (
            static_support_consumer,
            f"from {module} import create_app\n",
        ),
        (innocent_literal, f"EXPECTED = {module!r}\n\ndef test_name(): pass\n"),
    ):
        candidate = repo / path
        candidate.parent.mkdir(parents=True, exist_ok=True)
        candidate.write_text(body, encoding="utf-8")
    for owner in dynamic_owners:
        candidate = repo / owner
        candidate.parent.mkdir(parents=True, exist_ok=True)
        candidate.write_text(
            (ROOT / owner).read_text(encoding="utf-8"),
            encoding="utf-8",
        )

    assert classifier.changed_test_targets(repo, (new_consumer,)) == (
        guard,
        new_consumer,
    )
    assert classifier.changed_test_targets(repo, (registered_consumer,)) == (
        guard,
        registered_consumer,
    )
    with pytest.raises(
        ValueError,
        match="CI_HTTP_READER_DYNAMIC_OWNER_UNREGISTERED",
    ):
        classifier.changed_test_targets(repo, (seam_consumer,))
    assert classifier.changed_test_targets(repo, (dynamic_owners[0],)) == (
        guard,
    )
    reviewed_owner = repo / dynamic_owners[0]
    reviewed_bytes = reviewed_owner.read_bytes()
    reviewed_owner.write_bytes(reviewed_bytes + b"\n# changed owner shape\n")
    with pytest.raises(
        ValueError,
        match="CI_HTTP_READER_DYNAMIC_OWNER_REVIEW_REQUIRED",
    ):
        classifier.changed_test_targets(repo, (dynamic_owners[0],))
    reviewed_owner.write_bytes(reviewed_bytes)
    with pytest.raises(
        ValueError,
        match="CI_HTTP_READER_DYNAMIC_IMPORT_REQUIRES_REVIEW",
    ):
        classifier.changed_test_targets(repo, (raw_consumer,))
    with pytest.raises(
        ValueError,
        match="CI_HTTP_READER_DYNAMIC_IMPORT_REQUIRES_REVIEW",
    ):
        classifier.changed_test_targets(repo, (concatenated_consumer,))
    with pytest.raises(
        ValueError,
        match="CI_HTTP_READER_SUPPORT_OWNER_REQUIRED",
    ):
        classifier.changed_test_targets(repo, (support_consumer,))
    with pytest.raises(
        ValueError,
        match="CI_HTTP_READER_SUPPORT_OWNER_REQUIRED",
    ):
        classifier.changed_test_targets(repo, (static_support_consumer,))
    with pytest.raises(
        ValueError,
        match="CI_HTTP_READER_DYNAMIC_IMPORT_REQUIRES_REVIEW",
    ):
        classifier.changed_test_targets(repo, (innocent_literal,))

    seam_path = classifier._HTTP_READER_TEST_IMPORT_SEAM
    seam = repo / seam_path
    seam.parent.mkdir(parents=True, exist_ok=True)
    seam.write_text("def import_http_reader_for_test(): pass\n", encoding="utf-8")
    assert classifier.changed_test_targets(repo, (seam_path,)) == (guard,)
    seam_classification = classifier.classify_paths((seam_path,))
    assert {
        lane
        for lane in classifier.LANES
        if seam_classification.flags[lane]
    } == {"db"}
    assert not classifier.classify_paths((new_consumer,)).flags["rails"]


def test_qa_tool_owner_policy_is_exhaustive_and_deduplicated(
    tmp_path: Path,
) -> None:
    tracked = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "tools/qa").rglob("*")
        if path.is_file()
        and not path.is_symlink()
        and path.suffix.lower() in classifier._UNKNOWN_SOURCE_SUFFIXES
    }
    assert (
        set(classifier._QA_TOOL_TEST_OWNERS)
        | classifier._QA_TOOLS_REQUIRING_OWNER
    ) == tracked
    assert not (
        set(classifier._QA_TOOL_TEST_OWNERS)
        & classifier._QA_TOOLS_REQUIRING_OWNER
    )
    assert all(
        classifier._QA_TOOL_OWNERSHIP_TEST in owners
        for owners in classifier._QA_TOOL_TEST_OWNERS.values()
    )

    for source, owners in sorted(classifier._QA_TOOL_TEST_OWNERS.items()):
        assert owners, source
        for owner in owners:
            assert (ROOT / owner).is_file(), (source, owner)
            assert not (ROOT / owner).is_symlink(), (source, owner)
        expected = tuple(
            owner
            for owner in owners
            if not classifier._fixed_lane_covers_test_target(source, owner)
        )
        assert classifier._qa_tool_owner_targets(ROOT, source) == expected

    assert classifier.changed_test_targets(
        ROOT, ("tools/qa/run_hde_epic024_harness.py",)
    ) == (
        "tests/qa/test_epic024_bootstrap_status.py",
        classifier._QA_TOOL_OWNERSHIP_TEST,
    )
    assert classifier.changed_test_targets(
        ROOT, ("tools/qa/token_roster_validate.py",)
    ) == (
        "tests/qa/test_epic023_acceptance_alignment.py",
        classifier._QA_TOOL_OWNERSHIP_TEST,
    )
    for source in sorted(classifier._QA_TOOLS_REQUIRING_OWNER):
        with pytest.raises(ValueError, match="CI_QA_OWNER_TEST_MISSING"):
            classifier.changed_test_targets(ROOT, (source,))
    assert classifier.changed_test_targets(
        ROOT, ("tools/qa/qa_harness.py",)
    ) == (classifier._QA_TOOL_OWNERSHIP_TEST, _PF_DOCUMENT_READER_GUARD)
    assert classifier.changed_test_targets(
        ROOT, ("tools/qa/generate_epic_close_pack.py",)
    ) == (
        "tests/qa/test_generate_epic_close_pack.py",
        classifier._QA_TOOL_OWNERSHIP_TEST,
        _PF_DOCUMENT_READER_GUARD,
    )
    assert classifier.changed_test_targets(
        ROOT, ("schemas/epic_close_candidate_source.v1.json",)
    ) == ("tests/qa/test_generate_epic_close_pack.py",)

    unowned = tmp_path / "repo/tools/qa/new_harness.py"
    unowned.parent.mkdir(parents=True)
    unowned.write_text("VALUE = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="CI_QA_OWNER_TEST_MISSING"):
        classifier.changed_test_targets(
            tmp_path / "repo", ("tools/qa/new_harness.py",)
        )
    unowned_upper = unowned.with_suffix(".PY")
    unowned_upper.write_text("VALUE = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="CI_QA_OWNER_TEST_MISSING"):
        classifier.changed_test_targets(
            tmp_path / "repo", ("tools/qa/new_harness.PY",)
        )
    for suffix in (".sh", ".sql", ".SH", ".SQL"):
        unowned_source = unowned.with_suffix(suffix)
        unowned_source.write_text("true\n", encoding="utf-8")
        relative = unowned_source.relative_to(tmp_path / "repo").as_posix()
        assert classifier.classify_paths((relative,)).flags["qa"]
        with pytest.raises(ValueError, match="CI_QA_OWNER_TEST_MISSING"):
            classifier.changed_test_targets(tmp_path / "repo", (relative,))
    assert classifier._qa_tool_owner_targets(
        ROOT, "tools/qa/fixtures/notes.md"
    ) == ()

    with pytest.raises(ValueError, match="CI_REGISTERED_OWNER_TEST_DELETED"):
        classifier.changed_test_targets(
            tmp_path / "repo", ("tests/qa/test_epic024_bootstrap_status.py",)
        )


def test_qa_tool_git_change_selects_its_exact_behavioral_owner(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    source = repo / "tools/qa/run_hde_epic024_harness.py"
    owner = repo / "tests/qa/test_epic024_bootstrap_status.py"
    ownership_guard = repo / classifier._QA_TOOL_OWNERSHIP_TEST
    source.parent.mkdir(parents=True)
    owner.parent.mkdir(parents=True)
    source.write_text("VALUE = 1\n", encoding="utf-8")
    owner.write_text("def test_owner(): pass\n", encoding="utf-8")
    ownership_guard.write_text("def test_registry(): pass\n", encoding="utf-8")
    _git(repo, "init")
    _git(repo, "config", "user.email", "ci-classifier@example.invalid")
    _git(repo, "config", "user.name", "CI classifier test")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")

    source.write_text("VALUE = 2\n", encoding="utf-8")
    _git(repo, "add", source.relative_to(repo).as_posix())
    _git(repo, "commit", "-m", "change EPIC024 harness")
    head = _git(repo, "rev-parse", "HEAD")

    result = classifier.classify_git_change(
        repo, base, head, event_name="push"
    )
    assert {lane for lane in classifier.LANES if result.flags[lane]} == {
        "evidence",
        "qa",
    }
    assert result.test_targets == (
        "tests/qa/test_epic024_bootstrap_status.py",
        classifier._QA_TOOL_OWNERSHIP_TEST,
    )


def test_behavioral_owner_examples_cover_router_and_epic037_generator(
    tmp_path: Path,
) -> None:
    assert classifier.changed_test_targets(
        ROOT, ("engine/narratives/router.py",)
    ) == tuple(sorted(classifier._NARRATIVE_TEST_OWNERS))
    assert classifier.changed_test_targets(
        ROOT, ("tools/evidence/generate_hde_epic037_v2_adapter.py",)
    ) == ("tests/evidence/test_hde_epic037_v2_adapter.py",)
    with pytest.raises(ValueError, match="CI_PRODUCT_OWNER_TEST_MISSING"):
        classifier.changed_test_targets(ROOT, ("engine/new_surface/module.py",))

    repo = tmp_path / "repo"
    generator = repo / "tools/evidence/generate_unowned_surface.py"
    generator.parent.mkdir(parents=True)
    generator.write_text("VALUE = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="CI_EVIDENCE_OWNER_TEST_MISSING"):
        classifier.changed_test_targets(
            repo, ("tools/evidence/generate_unowned_surface.py",)
        )
    generator.unlink()
    with pytest.raises(ValueError, match="CI_EVIDENCE_OWNER_TEST_MISSING"):
        classifier.changed_test_targets(
            repo, ("tools/evidence/generate_unowned_surface.py",)
        )
    removed_generator = "tools/evidence/generate_retired_subsystem.py"
    removed_owner = "tests/evidence/test_retired_subsystem.py"
    assert classifier.changed_test_targets(
        repo, (removed_generator, removed_owner)
    ) == ()
    with pytest.raises(ValueError, match="CI_EVIDENCE_OWNER_TEST_MISSING"):
        classifier.changed_test_targets(repo, (removed_generator,))
    with pytest.raises(ValueError, match="CI_EVIDENCE_OWNER_TEST_MISSING"):
        classifier.changed_test_targets(
            repo, ("tools/evidence/nested/generate_unowned_surface.py",)
        )
    with pytest.raises(ValueError, match="CI_EVIDENCE_OWNER_TEST_MISSING"):
        classifier.changed_test_targets(
            ROOT, ("tools/evidence/generate_epic023_orientation_artifacts.py",)
        )
    with pytest.raises(ValueError, match="CI_SOURCE_OWNER_TEST_MISSING"):
        classifier.changed_test_targets(ROOT, ("server/new_runtime.py",))
    with pytest.raises(ValueError, match="CI_PRODUCT_OWNER_TEST_MISSING"):
        classifier.changed_test_targets(ROOT, ("engine/errors/runtime.py",))
    assert classifier.changed_test_targets(
        ROOT, ("scripts/probe_internal_version.py",)
    ) == ("tests/transport/test_internal_version_contract.py",)
    assert classifier.changed_test_targets(
        ROOT, ("tests/ops/test_http_logging.py",)
    ) == ("tests/ops/test_http_logging.py",)
    assert classifier.changed_test_targets(
        ROOT, ("engine/serializer/canon.py",)
    ) == ("tests/config/test_execution_coherence.py", CORE_OWNER)
    # HDE-CRD-0004 WU-PR-02 (S06): all five governed records bind the manifest.
    assert classifier.changed_test_targets(
        ROOT, ("catalog/manifest.json",)
    ) == tuple(sorted(RECORD_OWNERS.values()))
    assert all(
        classifier._FIXED_LANE_TEST_PROVIDERS[target] == "release"
        for target in classifier._PRODUCT_TEST_OWNER_PATHS["catalog/manifest.json"]
    )
    with pytest.raises(ValueError, match="CI_PRODUCT_OWNER_TEST_MISSING"):
        classifier.changed_test_targets(
            ROOT, ("scripts/db/verify_backup_restore.py",)
        )
    with pytest.raises(ValueError, match="CI_PRODUCT_OWNER_TEST_MISSING"):
        classifier.changed_test_targets(
            ROOT, ("engine/runtime/worker.backup.py",)
        )
    assert classifier.changed_test_targets(
        ROOT,
        (
            "engine/canon/__init__.py.REMOVED.md",
            "engine/config/provider_loader.bak2",
            "scripts/hdctl.backup.py",
            "catalog/manifest.json.path_proof.txt",
            "tests/transport/headers/aux_text_200.snap.path_proof.txt",
            "tests/README.md",
        ),
    ) == ()
    with pytest.raises(ValueError, match="CI_CHANGE_SURFACE_UNCLASSIFIED"):
        classifier.classify_paths(("new-surface.bin",))


# HDE-CRD-0006 WU-PR-07 (S10, S15, S16) and WU-PR-08 (S14, S19): each deleted path, its owner test, its
# lanes, and what the classifier says when the path comes back.
WU_PR_07_RETIRED = {
    "adapter/schemas/version_v1.schema.json": (
        "tests/transport/test_internal_version_contract.py", {"bench", "compat", "product", "release"},
        "CI_PRODUCT_OWNER_TEST_MISSING"),
    "scripts/release_id_tools.py": (
        "tests/scripts/test_release_id_recompute.py", {"product", "release"}, "CI_PRODUCT_OWNER_TEST_MISSING"),
    "artifacts/ops/internal_version/body_get.json.sha256": (
        "tests/evidence/test_internal_version_manifest_captures.py", {"evidence", "release"}, None),
}
WU_PR_08_RETIRED = {
    **{path: ("tests/scripts/test_m10_cutover_guard.py", {"bench", "product", "release"}, "CI_PRODUCT_OWNER_TEST_MISSING")
       for path in ("engine/magic10/__init__.py", "engine/magic10/calculators.py", "engine/magic10/composite.py",
                    "engine/magic10/signals.py")},
    "engine/presets/validator.py": (
        "tests/presets/test_presets_loader_removed.py", {"bench", "product", "release"}, "CI_PRODUCT_OWNER_TEST_MISSING"),
    **{path: ("tests/evidence/test_hde_epic037_v2_adapter.py", {"evidence"}, "CI_EVIDENCE_OWNER_TEST_MISSING")
       for path in ("tools/evidence/generate_hde_epic037_bg_resolve.py",
                    "tools/evidence/generate_hde_epic037_field_sufficiency.py",
                    "tools/evidence/generate_hde_epic037_parent_binding.py")},
}
RETIRED_IN_HDE_CRD_0006 = {**WU_PR_07_RETIRED, **WU_PR_08_RETIRED}


@pytest.mark.parametrize("path", sorted(RETIRED_IN_HDE_CRD_0006))
def test_a_deleted_path_selects_the_test_that_asserts_it_absent(tmp_path: Path, path: str) -> None:
    owner, lanes, refusal = RETIRED_IN_HDE_CRD_0006[path]
    assert not os.path.lexists(ROOT / path)
    assert classifier._lanes_for_path(path) == lanes
    assert classifier._RETIRED_PATH_TEST_OWNERS[path] == (owner,)
    selected = () if classifier._fixed_lane_covers_test_target(path, owner) else (owner,)
    assert classifier.changed_test_targets(ROOT, (path,)) == selected
    with pytest.raises(ValueError, match="CI_RETIRED_PATH_OWNER_TEST_INVALID"):
        classifier.changed_test_targets(tmp_path, (path,))
    for name in (path, owner):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("back\n", encoding="utf-8")
    if refusal is None:
        assert classifier.changed_test_targets(tmp_path, (path,)) == selected
    else:
        with pytest.raises(ValueError, match=refusal):
            classifier.changed_test_targets(tmp_path, (path,))


def test_an_edit_to_the_recompute_tool_selects_its_owner_test() -> None:
    # HDE-CRD-0006 WU-PR-07 (S15): its release-implementation lanes used to skip the owner lookup.
    assert classifier.changed_test_targets(ROOT, ("scripts/release_id_recompute.py",)) == (
        "tests/scripts/test_release_id_recompute.py",)


def test_the_retired_manifest_path_proof_registers_the_owner_that_asserts_it_absent(
    tmp_path: Path,
) -> None:
    # HDE-CRD-0005 WU-PR-06 (S16; Plan IF-10, INV-7): the deleted path proof registers with
    # the owner test that asserts it absent. Its suffix selects the evidence lane, whose
    # fixed roster runs that owner, so the owner is no separate target; a missing owner
    # fails classification.
    retired = "catalog/manifest.json.path_proof.txt"
    owner = "tests/evidence/test_evidence_index_missing_state.py"
    assert not (ROOT / retired).exists()
    assert classifier._RETIRED_PATH_TEST_OWNERS[retired] == (owner,)
    assert set(classifier._RETIRED_PATH_TEST_OWNERS) == {
        retired, *classifier._RETIRED_BENCH, *RETIRED_IN_HDE_CRD_0006}
    assert owner in classifier._registered_owner_test_paths()
    assert classifier._fixed_lane_covers_test_target(retired, owner)
    assert owner in prepush.compute_coverage(ROOT)["pytest_command_tokens"]
    assert classifier.changed_test_targets(ROOT, (retired,)) == ()
    with pytest.raises(ValueError, match="CI_RETIRED_PATH_OWNER_TEST_INVALID"):
        classifier.changed_test_targets(tmp_path, (retired,))


def test_non_generator_evidence_helpers_have_exact_fail_closed_owners(
    tmp_path: Path,
) -> None:
    assert classifier.changed_test_targets(
        ROOT, ("tools/evidence/strict_json_schema.py",)
    ) == (
        classifier._EVIDENCE_HELPER_OWNERSHIP_TEST,
        "tests/ops/test_hde_epic038_ops03.py",
    )
    assert classifier.changed_test_targets(
        ROOT, ("tools/evidence/run_sanity_pipeline.py",)
    ) == (classifier._EVIDENCE_HELPER_OWNERSHIP_TEST,)

    for source in sorted(classifier._EVIDENCE_HELPERS_REQUIRING_OWNER):
        with pytest.raises(
            ValueError, match="CI_EVIDENCE_HELPER_OWNER_MISSING"
        ):
            classifier.changed_test_targets(ROOT, (source,))

    repo = tmp_path / "repo"
    helper = repo / "tools/evidence/new_helper.py"
    helper.parent.mkdir(parents=True)
    helper.write_text("VALUE = 1\n", encoding="utf-8")
    for path in (
        "tools/evidence/new_helper.py",
        "tools/evidence/new_helper.PY",
        "tools/evidence/Generate_unowned.py",
    ):
        with pytest.raises(
            ValueError,
            match="CI_EVIDENCE_(?:OWNER_TEST|HELPER_OWNER)_MISSING",
        ):
            classifier.changed_test_targets(repo, (path,))

    removed_helper = "tools/evidence/check_retired_surface.py"
    removed_owner = "tests/evidence/test_check_retired_surface.py"
    assert classifier.changed_test_targets(
        repo, (removed_helper, removed_owner)
    ) == ()
    with pytest.raises(ValueError, match="CI_EVIDENCE_HELPER_OWNER_MISSING"):
        classifier.changed_test_targets(repo, (removed_helper,))

    with pytest.raises(ValueError, match="CI_EVIDENCE_HELPER_OWNER_INVALID"):
        classifier.changed_test_targets(
            repo, ("tools/evidence/strict_json_schema.py",)
        )


def test_fail_safe_full_validation_runs_the_supplemental_behavioral_gap() -> None:
    expected = classifier._full_validation_test_targets()
    empty = classifier.classify_paths(())
    assert all(empty.flags[lane] for lane in classifier.LANES)
    assert empty.test_targets == expected

    known_full = classifier.classify_paths((".github/workflows/ci.yml",))
    assert all(known_full.flags[lane] for lane in classifier.LANES)
    assert known_full.test_targets == ()
    assert classifier.changed_test_targets(
        ROOT, (".github/workflows/ci.yml",)
    ) == expected


def test_full_validation_roster_is_exhaustive_nonoverlapping_and_owned() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=True,
        timeout=120,
    )
    configured = {
        line.split("::", 1)[0]
        for line in result.stdout.splitlines()
        if line.startswith("tests/") and "::" in line
    }
    fixed = {
        path
        for path in configured
        if path in classifier._FIXED_LANE_TEST_PROVIDERS
        or any(
            path == directory or path.startswith(f"{directory}/")
            for directory in classifier._FIXED_LANE_TEST_DIRECTORIES
        )
    }
    supplemental = set(classifier._FULL_VALIDATION_SUPPLEMENTAL_TESTS)
    inactive = classifier._FULL_VALIDATION_INACTIVE_TESTS
    close_stage = set(classifier._CLOSE_STAGE_TESTS)
    registered = classifier._registered_owner_test_paths()
    full_targets = set(classifier._full_validation_test_targets())
    fixed_registered = {
        target
        for target in registered
        if classifier._fixed_lane_test_provider(target) is not None
    }
    non_file_registered = {
        target for target in registered if not (ROOT / target).is_file()
    }

    assert configured
    assert not fixed & supplemental
    assert not fixed & inactive
    assert not supplemental & inactive
    assert not close_stage & (fixed | supplemental | inactive | full_targets)
    assert close_stage <= registered
    assert configured == fixed | supplemental | inactive | close_stage
    assert not fixed_registered & full_targets
    assert registered == fixed_registered | full_targets | close_stage
    assert non_file_registered == set(classifier._FIXED_LANE_TEST_DIRECTORIES)
    assert "tests/scripts/test_release_id_recompute.py" in full_targets
    assert classifier._HTTP_READER_OWNERSHIP_GUARD in full_targets
    for path in full_targets | inactive:
        candidate = ROOT / path
        assert candidate.is_file(), path
        assert not candidate.is_symlink(), path


def test_full_validation_inputs_run_the_supplemental_behavioral_gap() -> None:
    expected = classifier._full_validation_test_targets()
    full_paths = set(classifier._FULL_VALIDATION_PATHS) | {
        ".github/workflows/ci.yml"
    }
    for path in sorted(full_paths):
        result = classifier.classify_paths((path,))
        assert all(result.flags[lane] for lane in classifier.LANES), path
        assert classifier.changed_test_targets(ROOT, (path,)) == expected

    direct_test = "tests/adapter/test_env_guard_prod_variants.py"
    assert classifier.changed_test_targets(
        ROOT, ("requirements.txt", direct_test)
    ) == tuple(sorted(set(expected) | {direct_test}))

    for path in sorted(classifier._FULL_VALIDATION_INACTIVE_TESTS):
        with pytest.raises(
            ValueError, match="CI_INACTIVE_TEST_REQUIRES_DISPOSITION"
        ):
            classifier.changed_test_targets(ROOT, (path,))


def test_close_pack_test_runs_only_at_the_close_stage() -> None:
    # Administrative closeout validation is not ordinary required PR CI (Plan Templates, "CI lane
    # classification and automated budget-control discipline"): full validation never selects the
    # close-pack test; a change to the writer, a close-candidate schema, the closeout workflow or
    # the test itself does.
    close_pack_test = "tests/qa/test_generate_epic_close_pack.py"
    assert classifier._CLOSE_STAGE_TESTS == (close_pack_test,)
    assert close_pack_test not in classifier._FULL_VALIDATION_SUPPLEMENTAL_TESTS
    assert close_pack_test not in classifier._full_validation_test_targets()
    for path in ("requirements.txt", "pytest.ini", ".github/workflows/ci.yml", "ci/checks/classify_ci_changes.py"):
        assert close_pack_test not in classifier.changed_test_targets(ROOT, (path,)), path
    for path in (
        ".github/workflows/epic-closeout-validation.yml",
        "tools/qa/generate_epic_close_pack.py",
        "schemas/close_candidate_source.v2.json",
        "schemas/epic_close_candidate_source.v1.json",
        close_pack_test,
    ):
        assert close_pack_test in classifier.changed_test_targets(ROOT, (path,)), path
    assert classifier.changed_test_targets(
        ROOT, (".github/workflows/epic-closeout-validation.yml",)
    ) == tuple(sorted({*classifier._full_validation_test_targets(), close_pack_test}))


def test_inactive_test_refusal_rejects_a_synthetic_inactive_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The inactive set is empty, so the loop above asserts nothing. A
    synthetic member proves that a direct change to an inactive test still
    fails closed, alone and beside a full-validation input."""

    synthetic = "tests/synthetic/test_inactive_disposition_probe.py"
    assert not (ROOT / synthetic).exists()
    assert synthetic not in classifier._FULL_VALIDATION_INACTIVE_TESTS
    monkeypatch.setattr(
        classifier, "_FULL_VALIDATION_INACTIVE_TESTS", {synthetic}
    )
    expected = f"^CI_INACTIVE_TEST_REQUIRES_DISPOSITION:{re.escape(synthetic)}$"
    for paths in ((synthetic,), ("requirements.txt", synthetic)):
        with pytest.raises(ValueError, match=expected):
            classifier.changed_test_targets(ROOT, paths)


def test_every_current_governed_primary_selects_evidence() -> None:
    governed = classifier._load_governed_primary_paths(ROOT)
    assert {
        "docs/adr/hde/body_graphs_adr.md",
        "docs/run/EPIC011_TEST_IDENTITIES.md",
        "docs/run/PROD_ENDPOINTS.json",
        "notes/d6_vendor_live_qa_discovery.md",
    } <= governed
    for path in governed:
        result = classifier.classify_paths((path,), governed_paths=governed)
        assert result.flags["evidence"], path

    ordinary_doc = classifier.classify_paths(
        ("docs/run/RUN_PROD_QA.md",),
        governed_paths=governed,
    )
    assert not any(ordinary_doc.flags[lane] for lane in classifier.LANES)
    assert ordinary_doc.reason == "documentation_only"


def test_governed_document_git_change_selects_evidence(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    primary = repo / "docs/run/PROD_ENDPOINTS.json"
    index = repo / "docs/evidence/INDEX.json"
    index.parent.mkdir(parents=True)
    primary.parent.mkdir(parents=True, exist_ok=True)
    primary.write_text("{}\n", encoding="utf-8")
    index.write_text(
        '[{"artifact_key":"run.prod_endpoints",'
        '"discovered_physical_path":"docs/run/PROD_ENDPOINTS.json"}]\n',
        encoding="utf-8",
    )
    _git(repo, "init")
    _git(repo, "config", "user.email", "ci-classifier@example.invalid")
    _git(repo, "config", "user.name", "CI classifier test")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")

    primary.write_text('{"updated":true}\n', encoding="utf-8")
    _git(repo, "add", "docs/run/PROD_ENDPOINTS.json")
    _git(repo, "commit", "-m", "update governed run input")
    head = _git(repo, "rev-parse", "HEAD")

    result = classifier.classify_git_change(
        repo, base, head, event_name="push"
    )
    assert {lane for lane in classifier.LANES if result.flags[lane]} == {
        "evidence"
    }
    assert result.test_targets == ()


def test_manifest_only_git_change_selects_release_owners(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "ci-classifier@example.invalid")
    _git(repo, "config", "user.name", "CI classifier test")
    for relative in classifier._PRODUCT_TEST_OWNER_PATHS["catalog/manifest.json"]:
        owner = repo / relative
        owner.parent.mkdir(parents=True, exist_ok=True)
        owner.write_text("def test_owner(): pass\n", encoding="utf-8")
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")

    manifest = repo / "catalog/manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("{}\n", encoding="utf-8")
    _git(repo, "add", "catalog/manifest.json")
    _git(repo, "commit", "-m", "release cut")
    head = _git(repo, "rev-parse", "HEAD")

    result = classifier.classify_git_change(
        repo, base, head, event_name="push"
    )
    assert {lane for lane in classifier.LANES if result.flags[lane]} == {"evidence", "release", "bench"}
    assert result.test_targets == ()
    assert {
        lane
        for lane in classifier.LANES
        if classifier.classify_paths(
            ("catalog/manifest.json", "catalog/manifest.json.path_proof.txt")
        ).flags[lane]
    } == {"evidence", "release", "bench"}


def test_change_classifier_writes_changed_test_execution_contract(
    tmp_path: Path,
) -> None:
    github_output = tmp_path / "github-output"
    changed_tests = tmp_path / "changed-tests"
    result = classifier.Classification(
        flags=classifier._empty_flags(),
        reason="selected_lanes",
        path_count=1,
        test_targets=("tests/adapter/test_env_guard_prod_variants.py",),
    )

    classifier.write_github_output(github_output, result)
    classifier.write_changed_test_targets(changed_tests, result.test_targets)

    assert "changed_tests=true\n" in github_output.read_text(encoding="utf-8")
    assert changed_tests.read_text(encoding="utf-8") == (
        "tests/adapter/test_env_guard_prod_variants.py\n"
    )


def test_change_classifier_executes_against_exact_git_refs(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "ci-classifier@example.invalid")
    _git(repo, "config", "user.name", "CI classifier test")
    (repo / "README.md").write_text("first\n", encoding="utf-8")
    _materialize_test_targets(repo, classifier._full_validation_test_targets())
    _git(repo, "add", "README.md")
    _git(repo, "add", "tests")
    _git(repo, "commit", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")

    (repo / "README.md").write_text("second\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "docs")
    docs_head = _git(repo, "rev-parse", "HEAD")
    docs = classifier.classify_git_change(
        repo, base, docs_head, event_name="push"
    )
    assert not any(docs.flags[lane] for lane in classifier.LANES)
    assert docs.reason == "documentation_only"
    with pytest.raises(RuntimeError, match="CI_CHANGE_BASE_UNAVAILABLE"):
        classifier.classify_git_change(
            repo, "0" * 40, docs_head, event_name="push"
        )
    identical = classifier.classify_git_change(
        repo, docs_head, docs_head, event_name="push"
    )
    assert all(identical.flags[lane] for lane in classifier.LANES)
    assert identical.reason == "identical_refs_full_validation"
    assert identical.test_targets == classifier._full_validation_test_targets()

    workflow = repo / ".github/workflows/ci.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("name: ci\n", encoding="utf-8")
    _git(repo, "add", workflow.relative_to(repo).as_posix())
    _git(repo, "commit", "-m", "change CI topology")
    workflow_head = _git(repo, "rev-parse", "HEAD")
    workflow_change = classifier.classify_git_change(
        repo, docs_head, workflow_head, event_name="push"
    )
    assert all(workflow_change.flags[lane] for lane in classifier.LANES)
    assert workflow_change.reason == "selected_lanes"
    assert workflow_change.test_targets == classifier._full_validation_test_targets()

    source = repo / "engine/db/adapter.py"
    source.parent.mkdir(parents=True)
    (repo / "tests/db").mkdir(parents=True)
    (repo / "tests/db/test_adapter.py").write_text(
        "def test_adapter(): pass\n", encoding="utf-8"
    )
    source.write_text("VALUE = 1\n", encoding="utf-8")
    _git(repo, "add", source.relative_to(repo).as_posix(), "tests/db/test_adapter.py")
    _git(repo, "commit", "-m", "database")
    product_head = _git(repo, "rev-parse", "HEAD")
    product = classifier.classify_git_change(
        repo, workflow_head, product_head, event_name="push"
    )
    assert {lane for lane in classifier.LANES if product.flags[lane]} == {
        "product",
        "db",
        "release",
        "bench",
    }
    assert product.test_targets == ()

    changed_test = repo / "tests/adapter/test_unlisted_adapter_regression.py"
    changed_test.parent.mkdir(parents=True, exist_ok=True)
    changed_test.write_text("def test_guard(): pass\n", encoding="utf-8")
    _git(repo, "add", changed_test.relative_to(repo).as_posix())
    _git(repo, "commit", "-m", "add unlisted adapter regression")
    test_head = _git(repo, "rev-parse", "HEAD")
    changed_test_result = classifier.classify_git_change(
        repo,
        product_head,
        test_head,
        event_name="push",
    )
    assert {
        lane for lane in classifier.LANES if changed_test_result.flags[lane]
    } == {"product", "compat", "release"}
    assert changed_test_result.test_targets == (
        "tests/adapter/test_unlisted_adapter_regression.py",
    )

    reader_consumer = repo / "tests/http/test_new_reader_case.py"
    reader_consumer.parent.mkdir(parents=True, exist_ok=True)
    reader_consumer.write_text(
        f"import {classifier._HTTP_READER_MODULE}\n\ndef test_reader(): pass\n",
        encoding="utf-8",
    )
    _git(repo, "add", reader_consumer.relative_to(repo).as_posix())
    _git(repo, "commit", "-m", "add Reader regression")
    reader_head = _git(repo, "rev-parse", "HEAD")
    reader_result = classifier.classify_git_change(
        repo,
        test_head,
        reader_head,
        event_name="push",
    )
    assert reader_result.test_targets == (
        classifier._HTTP_READER_OWNERSHIP_GUARD,
        reader_consumer.relative_to(repo).as_posix(),
    )

    changed_test.unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "remove standalone adapter regression")
    deleted_test_head = _git(repo, "rev-parse", "HEAD")
    deleted_test_result = classifier.classify_git_change(
        repo,
        reader_head,
        deleted_test_head,
        event_name="push",
    )
    assert {
        lane for lane in classifier.LANES if deleted_test_result.flags[lane]
    } == {"product", "compat", "release"}
    assert deleted_test_result.test_targets == ()

    renamed = repo / "docs/adapter.md"
    renamed.parent.mkdir(exist_ok=True)
    _git(repo, "mv", source.relative_to(repo).as_posix(), renamed.relative_to(repo).as_posix())
    _git(repo, "commit", "-m", "rename source into docs")
    rename_head = _git(repo, "rev-parse", "HEAD")
    rename = classifier.classify_git_change(
        repo, deleted_test_head, rename_head, event_name="push"
    )
    assert {lane for lane in classifier.LANES if rename.flags[lane]} == {
        "product",
        "db",
        "release",
        "bench",
    }
    assert rename.test_targets == ()


def test_pull_request_classification_uses_merge_base_not_base_tip(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "ci-classifier@example.invalid")
    _git(repo, "config", "user.name", "CI classifier test")
    (repo / "README.md").write_text("root\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "root")
    root = _git(repo, "rev-parse", "HEAD")

    _git(repo, "checkout", "-b", "feature")
    feature_doc = repo / "docs/run/feature.md"
    feature_doc.parent.mkdir(parents=True)
    feature_doc.write_text("feature\n", encoding="utf-8")
    _git(repo, "add", "docs/run/feature.md")
    _git(repo, "commit", "-m", "feature docs")
    feature_head = _git(repo, "rev-parse", "HEAD")

    _git(repo, "checkout", "-b", "advanced-main", root)
    base_only = repo / "engine/new_on_main.py"
    base_only.parent.mkdir(parents=True)
    base_only.write_text("VALUE = 1\n", encoding="utf-8")
    _git(repo, "add", "engine/new_on_main.py")
    _git(repo, "commit", "-m", "advance main")
    base_tip = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "feature")

    pull_request = classifier.classify_git_change(
        repo,
        base_tip,
        feature_head,
        event_name="pull_request",
    )
    assert pull_request.reason == "documentation_only"
    assert not any(pull_request.flags[lane] for lane in classifier.LANES)
    assert pull_request.test_targets == ()

    with pytest.raises(ValueError, match="CI_PRODUCT_OWNER_TEST_MISSING"):
        classifier.classify_git_change(
            repo,
            base_tip,
            feature_head,
            event_name="push",
        )
    with pytest.raises(ValueError, match="CI_CHANGE_EVENT_UNSUPPORTED"):
        classifier.classify_git_change(
            repo,
            root,
            feature_head,
            event_name="workflow_dispatch",
        )


def test_classifier_main_forwards_event_name(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    observed: dict[str, str] = {}

    def fake_classify(repo_root, base, head, *, event_name):
        observed.update(
            repo_root=str(repo_root),
            base=base,
            head=head,
            event_name=event_name,
        )
        return classifier.Classification(
            flags=classifier._empty_flags(),
            reason="documentation_only",
            path_count=1,
        )

    monkeypatch.setattr(classifier, "classify_git_change", fake_classify)
    github_output = tmp_path / "github-output"
    changed_tests = tmp_path / "changed-tests"
    assert classifier.main(
        [
            "--base",
            "1" * 40,
            "--head",
            "2" * 40,
            "--event-name",
            "pull_request",
            "--repo-root",
            str(tmp_path),
            "--github-output",
            str(github_output),
            "--changed-tests-output",
            str(changed_tests),
        ]
    ) == 0
    assert observed == {
        "repo_root": str(tmp_path.resolve()),
        "base": "1" * 40,
        "head": "2" * 40,
        "event_name": "pull_request",
    }


def test_pull_request_classification_fails_without_a_merge_base(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "ci-classifier@example.invalid")
    _git(repo, "config", "user.name", "CI classifier test")
    (repo / "README.md").write_text("first root\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "first root")
    first = _git(repo, "rev-parse", "HEAD")

    _git(repo, "switch", "--orphan", "unrelated")
    (repo / "README.md").unlink(missing_ok=True)
    (repo / "OTHER.md").write_text("second root\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "second root")
    second = _git(repo, "rev-parse", "HEAD")

    with pytest.raises(RuntimeError, match="CI_CHANGE_MERGE_BASE_UNAVAILABLE"):
        classifier.classify_git_change(
            repo,
            first,
            second,
            event_name="pull_request",
        )


def test_change_classifier_covers_release_chain_sources_and_outputs() -> None:
    for path in sorted(classifier._RELEASE_IMPLEMENTATION_PATHS):
        assert classifier.classify_paths([path]).flags["release"], path

    commands = [
        command
        for step in release_closure.CLOSURE_STEPS
        for command in (step.write, step.check)
    ] + [
        command
        for step in release_sanity.default_steps()
        for command in step.commands
    ]
    command_paths = {
        argument
        for command in commands
        for argument in command
        if not Path(argument).is_absolute()
        and (ROOT / argument).is_file()
    }
    assert command_paths
    for path in sorted(command_paths):
        assert classifier.classify_paths([path]).flags["release"], path

    consumed = set(attestation.REQUIRED_EVIDENCE) | set(
        release_closure.ATTESTATION_GENERATED_OUTPUTS
    )
    assert consumed
    for path in sorted(consumed):
        assert classifier.classify_paths([path]).flags["release"], path


def test_architecture_snapshot_check_runs_whenever_its_inputs_change() -> None:
    # HDE-CRD-0003 S12 (IF-12): --check runs in the product and evidence lanes, and a
    # change to any input of the snapshot selects at least one of them.
    from tools.evidence import generate_architecture_snapshot as architecture

    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    command = "python tools/evidence/generate_architecture_snapshot.py --check"
    assert workflow.count(command) == 2
    product_step = workflow[
        workflow.index("      - name: Run product mechanics and ordering lane") :
        workflow.index("      - name: Run CLI and compatibility lane")
    ]
    evidence_step = workflow[
        workflow.index("      - name: Run governed evidence integrity lane") :
        workflow.index("      - name: Run approved generic QA subsystem lane in isolation")
    ]
    assert "if: ${{ steps.classify.outputs.product == 'true' }}" in product_step
    assert "if: ${{ steps.classify.outputs.evidence == 'true' }}" in evidence_step
    assert command in product_step and command in evidence_step
    artifact = "artifacts/architecture/architecture_snapshot.keys_only.json"
    assert not artifact.startswith(classifier._HISTORICAL_PREFIXES)
    inputs = {
        *architecture.tracked(),
        "tools/evidence/generate_architecture_snapshot.py",
        "schemas/architecture_snapshot.keys_only.v1.json",
        artifact,
        f"{artifact}.path_proof.txt",
        # A new module under each analysed root.
        "engine/s12_new_module.py",
        "adapter/s12_new_module.py",
        "tools/evidence/s12_new_module.py",
        "scripts/bodygraph/s12_new_module.py",
        "scripts/db/s12_new_module.py",
    }
    for path in sorted(inputs):
        flags = classifier.classify_paths((path,)).flags
        assert flags["product"] or flags["evidence"], path


def test_every_active_workflow_command_input_has_an_applicable_lane() -> None:
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    command_paths = {
        match
        for match in re.findall(
            r"(?:ci|scripts|tools)/[A-Za-z0-9_./-]+\.(?:py|sh|yml)",
            workflow,
        )
        if (ROOT / match).is_file()
    }
    assert command_paths
    for path in sorted(command_paths):
        result = classifier.classify_paths((path,))
        assert any(result.flags[lane] for lane in classifier.LANES), path


def test_job_definitions_are_reusable_secret_free_and_live_forbidden() -> None:
    expected = ["rails_closed_refusal", "rails_open_conformance", "logs_keys_only_redaction"]
    for path, name in zip(DEFS, expected):
        assert path.exists()
        job = runner.validate(path)
        assert job["name"] == name
        assert "hde-epic031" not in job["scope"].lower()
        assert job["live_vendor_calls"] == "forbidden"
        text = path.read_text(encoding="utf-8").lower()
        assert "${{ secrets." not in text
    open_job = runner.validate(DEFS[1])
    assert "fixture-backed" in open_job["scope"] and "non-live" in open_job["scope"]
    # PF10 §2.15: only the --check-current step declares the distinct non-admitted exit code.
    declared = {
        step["command"]: step.get(runner.ACCEPTED_RELEASE_NOT_ADMITTED_KEY)
        for job in (runner.validate(path) for path in DEFS)
        for step in job["steps"]
    }
    assert declared == {
        "python -m pytest tests/bodygraph/test_resolver_vendor.py -q": None,
        "python -m pytest tests/bodygraph/test_vendor_client.py tests/evidence/test_open_rails_abba_proof.py -q": None,
        "python tools/evidence/generate_open_rails_abba_proof.py --check-current": runner.RELEASE_NOT_ADMITTED_EXIT_CODE,
        "python tools/evidence/generate_rails_gate_evidence.py --check": None,
        "python -m pytest tests/bodygraph/test_vendor_client.py tests/bodygraph/test_resolver_vendor.py -q": None,
    }
    assert runner.RELEASE_NOT_ADMITTED_EXIT_CODE == release_sanity.RELEASE_NOT_ADMITTED_EXIT_CODE == 3
    check_step = [step for step in open_job["steps"] if step["command"].endswith("--check-current")][0]
    assert any("RELEASE_NOT_ADMITTED" in line for line in check_step["proves"])


def _write_def_with_accepted_outcome(path: Path, command: str, declared: str, second_command: str | None = None) -> None:
    steps = f"  - command: {command}\n    {runner.ACCEPTED_RELEASE_NOT_ADMITTED_KEY}: {declared}\n    proves:\n      - local proof\n"
    if second_command is not None:
        steps += f"  - command: {second_command}\n    proves:\n      - later step\n"
    path.write_text(
        f'name: rails_open_conformance\nrails:\n  SAFE_MODE: "0"\n  ALLOW_NETWORK: "1"\n  LC_ALL: C\n  LANG: C\n  TZ: UTC\nscope: reusable-fixture-backed-mocked-non-live\nlive_vendor_calls: forbidden\nsteps:\n{steps}',
        encoding="utf-8",
    )


def test_runner_accepts_declared_non_admitted_exit_only_with_the_observed_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    probe = tmp_path / "probe.py"
    out = tmp_path / "out.txt"
    probe.write_text("import sys,pathlib\npathlib.Path(sys.argv[1]).open('a').write(sys.argv[2]+'\\n')\nraise SystemExit(int(sys.argv[3]))\n", encoding="utf-8")
    definition = tmp_path / "open.yml"
    _write_def_with_accepted_outcome(definition, f"{sys.executable} {probe} {out} first 3", "3", f"{sys.executable} {probe} {out} second 0")
    old = runner.ALLOWED_ARGV
    try:
        runner.ALLOWED_ARGV = {
            "rails_open_conformance": (
                ("python", str(probe), str(out), "first", "3"),
                ("python", str(probe), str(out), "second", "0"),
            ),
        }
        job = runner.validate(definition)
        assert job["steps"][0][runner.ACCEPTED_RELEASE_NOT_ADMITTED_KEY] == 3
        assert runner.ACCEPTED_RELEASE_NOT_ADMITTED_KEY not in job["steps"][1]

        monkeypatch.setattr(runner, "release_not_admitted_observed", lambda: True)
        outcomes: list[str] = []
        assert runner.run_job(job, outcomes=outcomes) == 0
        assert outcomes == ["RELEASE_NOT_ADMITTED"]
        assert out.read_text(encoding="utf-8").splitlines() == ["first", "second"]  # later steps still run
        captured = capsys.readouterr().out
        assert "ACCEPTED rails_open_conformance: RELEASE_NOT_ADMITTED (exit 3; INCOMPLETE_RELEASE_ROSTER observed)" in captured

        # Without the observed non-admitted state the same exit is an ordinary failure,
        # and must not be returned as the distinct accepted code: the caller accepts that
        # code on the number plus its own probe, which succeeds all through pre-admission.
        out.write_text("", encoding="utf-8")
        monkeypatch.setattr(runner, "release_not_admitted_observed", lambda: False)
        outcomes = []
        rc = runner.run_job(job, outcomes=outcomes)
        assert rc == runner.UNDECLARED_RELEASE_NOT_ADMITTED_EXIT_CODE
        assert rc != runner.RELEASE_NOT_ADMITTED_EXIT_CODE
        assert outcomes == []
        assert out.read_text(encoding="utf-8").splitlines() == ["first"]

        # An undeclared step exiting 3 is never accepted, even with the observed state,
        # and is likewise remapped off the distinct code.
        undeclared = tmp_path / "undeclared.yml"
        _write_def(undeclared, "rails_open_conformance", "0", "1", f"{sys.executable} {probe} {out} first 3")
        monkeypatch.setattr(runner, "release_not_admitted_observed", lambda: True)
        rc = runner.run_job(runner.validate(undeclared))
        assert rc == runner.UNDECLARED_RELEASE_NOT_ADMITTED_EXIT_CODE
        assert rc != runner.RELEASE_NOT_ADMITTED_EXIT_CODE
    finally:
        runner.ALLOWED_ARGV = old


def test_runner_main_ends_with_the_distinct_code_and_marker_after_running_every_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    probe = tmp_path / "probe.py"
    out = tmp_path / "out.txt"
    probe.write_text("import sys,pathlib\npathlib.Path(sys.argv[1]).open('a').write(sys.argv[2]+'\\n')\nraise SystemExit(int(sys.argv[3]))\n", encoding="utf-8")
    a, b, c = tmp_path / "a.yml", tmp_path / "b.yml", tmp_path / "c.yml"
    _write_def(a, "rails_closed_refusal", "1", "0", f"{sys.executable} {probe} {out} closed 0", "reusable-closed")
    _write_def_with_accepted_outcome(b, f"{sys.executable} {probe} {out} open 3", "3")
    _write_def(c, "logs_keys_only_redaction", "1", "0", f"{sys.executable} {probe} {out} logs 0", "reusable-logs")
    old = runner.ALLOWED_ARGV
    try:
        runner.ALLOWED_ARGV = {
            "rails_closed_refusal": (("python", str(probe), str(out), "closed", "0"),),
            "rails_open_conformance": (("python", str(probe), str(out), "open", "3"),),
            "logs_keys_only_redaction": (("python", str(probe), str(out), "logs", "0"),),
        }
        monkeypatch.setattr(runner, "release_not_admitted_observed", lambda: True)
        assert runner.main([str(a), str(b), str(c)]) == runner.RELEASE_NOT_ADMITTED_EXIT_CODE
        lines = capsys.readouterr().out.splitlines()
        assert lines[-1] == "RAILS_JOB_DEFINITIONS:RELEASE_NOT_ADMITTED"
        assert "RAILS_JOB_DEFINITIONS_OK" not in lines
        assert out.read_text(encoding="utf-8").splitlines() == ["closed", "open", "logs"]
    finally:
        runner.ALLOWED_ARGV = old


def test_runner_main_never_reports_an_undeclared_internal_failure_as_release_not_admitted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An undeclared step exiting 3 must not reach the caller as the accepted outcome.

    pytest uses exit 3 for an internal error, and the CI rails lane accepts exit 3
    after its own admission probe -- a probe that succeeds for the whole
    pre-admission period. So an internal failure in a rails pytest command must not
    be able to exit 3 or print the marker, or the lane would read it as
    non-admission and report success.
    """

    probe = tmp_path / "probe.py"
    out = tmp_path / "out.txt"
    probe.write_text(
        "import sys,pathlib\npathlib.Path(sys.argv[1]).open('a').write(sys.argv[2]+'\\n')\nraise SystemExit(int(sys.argv[3]))\n",
        encoding="utf-8",
    )
    a, b, c = tmp_path / "a.yml", tmp_path / "b.yml", tmp_path / "c.yml"
    _write_def(a, "rails_closed_refusal", "1", "0", f"{sys.executable} {probe} {out} closed 0", "reusable-closed")
    # Undeclared: no accepted_release_not_admitted_exit_code, yet it exits 3.
    _write_def(b, "rails_open_conformance", "0", "1", f"{sys.executable} {probe} {out} open 3")
    _write_def(c, "logs_keys_only_redaction", "1", "0", f"{sys.executable} {probe} {out} logs 0", "reusable-logs")
    old = runner.ALLOWED_ARGV
    try:
        runner.ALLOWED_ARGV = {
            "rails_closed_refusal": (("python", str(probe), str(out), "closed", "0"),),
            "rails_open_conformance": (("python", str(probe), str(out), "open", "3"),),
            "logs_keys_only_redaction": (("python", str(probe), str(out), "logs", "0"),),
        }
        # The admission probe observes the non-admitted state, exactly as it does
        # throughout pre-admission -- so only the exit code separates the two cases.
        monkeypatch.setattr(runner, "release_not_admitted_observed", lambda: True)
        rc = runner.main([str(a), str(b), str(c)])
        assert rc == runner.UNDECLARED_RELEASE_NOT_ADMITTED_EXIT_CODE
        assert rc != runner.RELEASE_NOT_ADMITTED_EXIT_CODE
        assert rc != 0
        captured = capsys.readouterr()
        assert runner.RELEASE_NOT_ADMITTED_MARKER not in captured.out
        assert "RAILS_JOB_DEFINITIONS_OK" not in captured.out
        assert "UNACCEPTED_EXIT_3 rails_open_conformance" in captured.err
    finally:
        runner.ALLOWED_ARGV = old


@pytest.mark.parametrize(
    "declared, expected",
    [("4", "must equal 3"), ("0", "must equal 3"), ("three", "must equal 3"), ("true", "must equal 3")],
)
def test_runner_rejects_any_other_declared_accepted_outcome(tmp_path: Path, declared: str, expected: str) -> None:
    path = tmp_path / "bad.yml"
    _write_def_with_accepted_outcome(path, "python -m pytest tests/bodygraph/test_vendor_client.py tests/evidence/test_open_rails_abba_proof.py -q", declared)
    with pytest.raises(Exception) as excinfo:
        runner.validate(path)
    assert expected in str(excinfo.value)


def test_runner_rejects_unknown_step_keys_and_duplicate_declarations(tmp_path: Path) -> None:
    path = tmp_path / "bad.yml"
    _write_def_with_accepted_outcome(path, "python -m pytest tests/bodygraph/test_vendor_client.py tests/evidence/test_open_rails_abba_proof.py -q", "3")
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("    proves:", "    retries: 2\n    proves:"), encoding="utf-8")
    with pytest.raises(Exception) as excinfo:
        runner.validate(path)
    assert "unsupported step key" in str(excinfo.value)
    path.write_text(text.replace("    proves:", f"    {runner.ACCEPTED_RELEASE_NOT_ADMITTED_KEY}: 3\n    proves:"), encoding="utf-8")
    with pytest.raises(Exception) as excinfo:
        runner.validate(path)
    assert "duplicate accepted outcome" in str(excinfo.value)


def _write_def(path: Path, name: str, safe: str, allow: str, command: str, scope: str = "reusable-fixture-backed-mocked-non-live") -> None:
    path.write_text(
        f'''name: {name}\nrails:\n  SAFE_MODE: "{safe}"\n  ALLOW_NETWORK: "{allow}"\n  LC_ALL: C\n  LANG: C\n  TZ: UTC\nscope: {scope}\nlive_vendor_calls: forbidden\nsteps:\n  - command: {command}\n    proves:\n      - local proof\n''',
        encoding="utf-8",
    )


def test_runner_orders_steps_and_isolates_open_environment(tmp_path: Path) -> None:
    probe = tmp_path / "probe.py"
    out = tmp_path / "out.txt"
    probe.write_text(
        "import os,sys,pathlib\npathlib.Path(sys.argv[1]).open('a').write(sys.argv[2]+':' + os.environ['SAFE_MODE'] + ':' + os.environ['ALLOW_NETWORK'] + '\\n')\n",
        encoding="utf-8",
    )
    a, b, c = tmp_path / "a.yml", tmp_path / "b.yml", tmp_path / "c.yml"
    _write_def(a, "rails_closed_refusal", "1", "0", f"{sys.executable} {probe} {out} closed", "reusable-closed")
    _write_def(b, "rails_open_conformance", "0", "1", f"{sys.executable} {probe} {out} open")
    _write_def(c, "logs_keys_only_redaction", "1", "0", f"{sys.executable} {probe} {out} logs", "reusable-logs")
    old = runner.ALLOWED_ARGV
    try:
        runner.ALLOWED_ARGV = {
            "rails_closed_refusal": (("python", str(probe), str(out), "closed"),),
            "rails_open_conformance": (("python", str(probe), str(out), "open"),),
            "logs_keys_only_redaction": (("python", str(probe), str(out), "logs"),),
        }
        assert runner.main([str(a), str(b), str(c)]) == 0
    finally:
        runner.ALLOWED_ARGV = old
    assert out.read_text(encoding="utf-8").splitlines() == ["closed:1:0", "open:0:1", "logs:1:0"]
    assert os.environ.get("SAFE_MODE") != "0" or os.environ.get("ALLOW_NETWORK") != "1"


def test_runner_scrubs_ambient_vendor_credentials_from_child_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for key in runner.CREDENTIAL_ENV_NAMES:
        monkeypatch.setenv(key, f"ambient-{key.lower()}")
    probe = tmp_path / "probe.py"
    out = tmp_path / "out.txt"
    probe.write_text(
        "import os,sys,pathlib\nkeys=sys.argv[2:]\npathlib.Path(sys.argv[1]).write_text('\\n'.join(k for k in keys if os.environ.get(k))+'\\n', encoding='utf-8')\n",
        encoding="utf-8",
    )
    job = {
        "name": "rails_open_conformance",
        "rails": {"SAFE_MODE": "0", "ALLOW_NETWORK": "1", "LC_ALL": "C", "LANG": "C", "TZ": "UTC"},
        "steps": [{"command": f"{sys.executable} {probe} {out} " + " ".join(sorted(runner.CREDENTIAL_ENV_NAMES))}],
    }

    old = runner.ALLOWED_ARGV
    try:
        runner.ALLOWED_ARGV = {"rails_open_conformance": (("python", str(probe), str(out), *sorted(runner.CREDENTIAL_ENV_NAMES)),)}
        assert runner.run_job(job) == 0
    finally:
        runner.ALLOWED_ARGV = old
    assert out.read_text(encoding="utf-8") == "\n"
    for key in runner.CREDENTIAL_ENV_NAMES:
        assert os.environ[key] == f"ambient-{key.lower()}"


@pytest.mark.parametrize(
    "mutate, expected",
    [
        (lambda s: s.replace("rails_closed_refusal", "unknown_identity"), "unknown"),
        (lambda s: s.replace("reusable-closed", "hde-epic031-pr-01"), "EPIC031"),
        (lambda s: s.replace("live_vendor_calls: forbidden", "live_vendor_calls: allowed"), "live_vendor_calls"),
        (lambda s: s + "secrets:\n  HD_API_KEY: value\n", "credential"),
        (lambda s: s.replace("local proof", "${{ secrets.HD_API_KEY }}"), "secrets"),
        (lambda s: s.replace("steps:\n  - command:", "steps:\n  - nope:"), "step"),
    ],
)
def test_runner_rejects_invalid_definitions(tmp_path: Path, mutate, expected: str) -> None:
    good = '''name: rails_closed_refusal\nrails:\n  SAFE_MODE: "1"\n  ALLOW_NETWORK: "0"\n  LC_ALL: C\n  LANG: C\n  TZ: UTC\nscope: reusable-closed\nlive_vendor_calls: forbidden\nsteps:\n  - command: python -c 'print("ok")'\n    proves:\n      - local proof\n'''
    bad = tmp_path / "bad.yml"
    bad.write_text(mutate(good), encoding="utf-8")
    with pytest.raises(Exception) as excinfo:
        runner.validate(bad)
    assert expected.lower() in str(excinfo.value).lower()


def test_runner_rejects_duplicate_and_stops_on_failure(tmp_path: Path) -> None:
    # An ordinary failure code, deliberately not RELEASE_NOT_ADMITTED_EXIT_CODE: this
    # test is about duplicate identity and stopping on failure, while the reserved
    # code's semantics are covered by the accepted-outcome tests above.
    a, b = tmp_path / "a.yml", tmp_path / "b.yml"
    _write_def(a, "rails_closed_refusal", "1", "0", f"{sys.executable} -c 'raise SystemExit(4)'", "reusable-closed")
    _write_def(b, "rails_closed_refusal", "1", "0", f"{sys.executable} -c 'print(1)'", "reusable-closed")
    old = runner.ALLOWED_ARGV
    try:
        runner.ALLOWED_ARGV = {"rails_closed_refusal": (("python", "-c", "raise SystemExit(4)"), ("python", "-c", "print(1)"))}
        assert runner.main([str(a), str(b)]) == 2
        c, d = tmp_path / "c.yml", tmp_path / "d.yml"
        _write_def(c, "rails_closed_refusal", "1", "0", f"{sys.executable} -c 'raise SystemExit(4)'", "reusable-closed")
        _write_def(d, "rails_open_conformance", "0", "1", f"{sys.executable} -c 'print(1)'")
        assert runner.run_job(runner.validate(c)) == 4
    finally:
        runner.ALLOWED_ARGV = old


def test_producer_check_mode_does_not_modify_files_or_repo_paths() -> None:
    paths = [ROOT / producer.OPS_REFUSAL_REL, ROOT / producer.RETRY_AFTER_REL, ROOT / producer.KEYS_ONLY_REL]
    before = {p: p.read_bytes() for p in paths if p.exists()}
    state_before = _repo_state()
    producer.generate(check=True)
    after = {p: p.read_bytes() for p in paths if p.exists()}
    state_after = _repo_state()
    assert before == after
    assert state_before == state_after
    assert not (ROOT / ".rails_gate_keys_only.tmp").exists()


def test_producer_validation_failure_leaves_existing_output_unchanged(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    target = tmp_path / "sample.txt"
    target.write_text("original\n", encoding="utf-8")
    monkeypatch.setattr(producer, "KEYS_ONLY_REL", str(target.relative_to(ROOT)) if target.is_relative_to(ROOT) else producer.KEYS_ONLY_REL)
    monkeypatch.setattr(producer, "expected_outputs", lambda: (_ for _ in ()).throw(SystemExit("boom")))
    with pytest.raises(SystemExit):
        producer.generate(check=False)
    assert target.read_text(encoding="utf-8") == "original\n"


def test_refusal_proof_forces_closed_env_without_leaking(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SAFE_MODE", "0")
    monkeypatch.setenv("ALLOW_NETWORK", "1")
    text = producer.build_ops_refusal()
    assert "x-rails-mode: closed" in text
    assert "rails remain closed" in text
    assert os.environ["SAFE_MODE"] == "0"
    assert os.environ["ALLOW_NETWORK"] == "1"


def test_rails_keys_only_uses_dedicated_vendor_artifact_path() -> None:
    assert producer.KEYS_ONLY_REL == "artifacts/vendor/rails_gate_keys_only.logs.sample"
    assert producer.KEYS_ONLY_REL != "artifacts/bodygraph/keys_only.logs.sample"
    assert (ROOT / "scripts/bodygraph/run_refresh_worker.py").read_text(encoding="utf-8").find("artifacts/bodygraph/keys_only.logs.sample") > -1


def test_fixture_backed_open_rails_tests_do_not_reach_real_network() -> None:
    child_env = os.environ.copy()
    for key in runner.CREDENTIAL_ENV_NAMES:
        child_env.pop(key, None)
    child_env.update(
        {
            "SAFE_MODE": "0",
            "ALLOW_NETWORK": "1",
            "LC_ALL": "C",
            "LANG": "C",
            "TZ": "UTC",
        }
    )
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/bodygraph/test_vendor_client.py", "-q"],
        cwd=ROOT,
        env=child_env,
        text=True,
        capture_output=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_runner_rejects_credential_bearing_command_forms(tmp_path: Path) -> None:
    bad_forms = [
        "HD_API_KEY=value python -m pytest tests/bodygraph/test_vendor_client.py -q",
        "env HD_API_KEY=value python -m pytest tests/bodygraph/test_vendor_client.py -q",
        "python -m pytest tests/bodygraph/test_vendor_client.py -q --hd-api-key value",
        "python -m pytest tests/bodygraph/test_vendor_client.py -q --HD_API_BASE_URL=https://example.invalid",
        "python -m pytest tests/bodygraph/test_vendor_client.py -q TOKEN=value",
    ]
    for idx, command in enumerate(bad_forms):
        path = tmp_path / f"bad{idx}.yml"
        _write_def(path, "rails_open_conformance", "0", "1", command)
        with pytest.raises(Exception) as excinfo:
            runner.validate(path)
        assert "credential" in str(excinfo.value).lower() or "env wrapper" in str(excinfo.value).lower()


def test_runner_rejects_non_allowlisted_command_vectors(tmp_path: Path) -> None:
    path = tmp_path / "bad.yml"
    _write_def(path, "rails_open_conformance", "0", "1", "python -c 'print(1)'")
    with pytest.raises(Exception) as excinfo:
        runner.validate(path)
    assert "allowlisted" in str(excinfo.value).lower()


def test_runner_accepts_exact_current_allowlist() -> None:
    for path in DEFS:
        job = runner.validate(path)
        for step in job["steps"]:
            argv = runner.shlex.split(step["command"])
            runner._validate_allowed_argv(job["name"], argv)


def test_feature_producers_do_not_reference_path_proof_writer() -> None:
    rails_text = (ROOT / "tools/evidence/generate_rails_gate_evidence.py").read_text(encoding="utf-8")
    open_text = (ROOT / "tools/evidence/generate_open_rails_abba_proof.py").read_text(encoding="utf-8")
    for text in (rails_text, open_text):
        assert "_write_path_proof" not in text
        assert "INDEX.sha256" not in text
        assert "evidence_index.jsonl" not in text


def test_open_rails_producer_check_mode_has_no_repo_residue(capsys: pytest.CaptureFixture[str]) -> None:
    """Under the real admission owner the repository root is admitted: the check
    validates the fixture proof live, prints its status line and leaves no residue
    (the loader finds the tracked narrative mount and writes nothing)."""

    from tools.evidence import generate_open_rails_abba_proof as open_proof

    assert release_sanity.release_not_admitted_observed() is False
    state_before = _repo_state()
    assert open_proof.main(["--check-current"]) == 0
    state_after = _repo_state()
    assert state_before == state_after
    assert capsys.readouterr().out == (
        '{"path": "audit/gates/determinism/open_rails_abba.json", "result": "pass", '
        '"status": "OK", "top_level_pass": true}\n'
    )


@pytest.mark.parametrize('source,expected', [
    ('engine/core/core.py', {'tests/core/test_engine_core_purity.py', 'tests/core/test_engine_core_abba.py', 'tests/core/test_engine_core_determinism.py', S16_OWNER_TEST, 'tests/m10_v2/test_switch.py', CORE_OWNER}),
    ('engine/core/__init__.py', {'tests/core/test_engine_core_purity.py', S16_OWNER_TEST, CORE_OWNER}),
    ('tools/evidence/generate_engine_core_evidence.py', {'tests/evidence/test_engine_core_evidence.py'}),
])
def test_pr03_pure_sources_have_exact_behavioral_owners(source, expected):
    assert set(classifier.changed_test_targets(ROOT, (source,))) == expected


def test_s16_trigger_files_select_the_score_distribution_owner() -> None:
    """HDE-CRD-0003 S16: CI selects the utility's owner test for each scoring configuration
    and code path, and the scoring directory holds no file outside the trigger set."""
    for path in S16_TRIGGER_FILES:
        assert S16_OWNER_TEST in classifier.changed_test_targets(ROOT, (path,)), path
    under_directories = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "engine/core").glob("*.py")
    }
    assert under_directories == {
        path for path in S16_TRIGGER_FILES if path.startswith("engine/core/")
    }


# HDE-CRD-0004 WU-PR-05 (S02): the two deleted retired threshold modules select the cutover guard's
# owner test, which asserts them absent.
@pytest.mark.parametrize("source", ["engine/compat/thresholds.py", "engine/magic10/thresholds.py"])
def test_s02_deleted_threshold_modules_select_the_guard_owner(source: str) -> None:
    assert not (ROOT / source).exists()
    assert classifier.changed_test_targets(ROOT, (source,)) == ("tests/scripts/test_m10_cutover_guard.py",)


# HDE-CRD-0004 WU-PR-06 (S04): the six deleted retired tools select the pr-12 owner test, which asserts
# them absent and unbound. Tools 1 and 2, under tools/presenter/ and tools/cli/, had no lanes.
S04_RETIRED_TOOL_LANES = {
    "scripts/cli/canonical_harness.py": {"compat", "product", "release"},
    "scripts/validate/public_bytes_check.py": {"product", "release"},
    "scripts/validate/sidecar_check.py": {"product", "release"},
    "tools/cli/generate_showcompat_parity_artifacts.py": {"evidence"},
    "tools/evidence/run_showcompat_artifacts.py": {"evidence"},
    "tools/presenter/generate_presenter_artifacts.py": {"evidence"},
}


@pytest.mark.parametrize(("source", "lanes"), sorted(S04_RETIRED_TOOL_LANES.items()))
def test_s04_deleted_retired_tools_select_the_pr12_owner(source: str, lanes: set[str]) -> None:
    assert not (ROOT / source).exists()
    assert classifier._lanes_for_path(source) == lanes
    assert classifier.changed_test_targets(ROOT, (source,)) == (PR12_OWNER,)


# HDE-CRD-0005 WU-PR-02 (S14): every changed path under docs/runbooks/ selects the runbook test, with
# a lane, so CI sets up Python and runs it. Real inputs: the four tracked files, and real git commits
# of a runbook edit, a path-proof edit, a new file, a deletion and renames (HDE-EPIC044 O-4).
RUNBOOK_TEST = "tests/ops/test_runbook_commands.py"
RUNBOOK_FILES = (
    "docs/runbooks/build_verify_release_rollback.md",
    "docs/runbooks/build_verify_release_rollback.md.path_proof.txt",
    "docs/runbooks/incidents.md",
    "docs/runbooks/incidents.md.path_proof.txt",
)


def _append_line(repo: Path, rel: str) -> None:
    target = repo / rel
    target.write_bytes(target.read_bytes() + b"One more line.\n")


S14_RUNBOOK_COMMITS = {
    "runbook_release": lambda repo: _append_line(repo, RUNBOOK_FILES[0]),
    "runbook_incidents": lambda repo: _append_line(repo, RUNBOOK_FILES[2]),
    "path_proof_alone": lambda repo: _append_line(repo, RUNBOOK_FILES[3]),
    "new_markdown": lambda repo: (repo / "docs/runbooks/new.md").write_text("# New\n", encoding="utf-8"),
    "new_other_name": lambda repo: (repo / "docs/runbooks/notes.txt").write_text("notes\n", encoding="utf-8"),
    "deleted": lambda repo: _git(repo, "rm", "-q", RUNBOOK_FILES[2]),
    "renamed_within": lambda repo: _git(repo, "mv", RUNBOOK_FILES[2], "docs/runbooks/incident_response.md"),
    "renamed_out": lambda repo: (
        (repo / "docs/archive").mkdir(),
        _git(repo, "mv", RUNBOOK_FILES[2], "docs/archive/incidents.md"),
    ),
    "renamed_in": lambda repo: _git(repo, "mv", "README.md", "docs/runbooks/README.md"),
}


@pytest.mark.parametrize("path", RUNBOOK_FILES)
def test_s14_each_tracked_runbook_file_selects_the_runbook_test(path: str) -> None:
    assert (ROOT / path).is_file()
    result = classifier.classify_paths((path,))
    assert {lane for lane in classifier.LANES if result.flags[lane]} == {"evidence"}
    assert result.flags["needs_python"] is True
    assert classifier.changed_test_targets(ROOT, (path,)) == (RUNBOOK_TEST,)


@pytest.mark.parametrize("change", sorted(S14_RUNBOOK_COMMITS))
def test_s14_a_runbook_directory_commit_selects_the_runbook_test(tmp_path: Path, change: str) -> None:
    repo, base = _record_copy(tmp_path, (*RUNBOOK_FILES, RUNBOOK_TEST, "README.md"))
    S14_RUNBOOK_COMMITS[change](repo)
    head = _commit_head(repo)
    result = classifier.classify_git_change(repo, base, head, event_name="push")
    assert {lane for lane in classifier.LANES if result.flags[lane]} == {"evidence"}
    assert result.flags["needs_python"] is True
    assert result.test_targets == (RUNBOOK_TEST,)


def test_s14_the_command_line_writes_the_runbook_test_for_a_one_line_runbook_change(tmp_path: Path) -> None:
    # Plan v1.1 WU-PR-02 criterion 1, on a real git commit through the command line CI runs.
    repo, base = _record_copy(tmp_path, (*RUNBOOK_FILES, RUNBOOK_TEST))
    _append_line(repo, RUNBOOK_FILES[0])
    head = _commit_head(repo)
    github_output = tmp_path / "github_output"
    changed_tests = tmp_path / "changed_tests.txt"
    assert classifier.main([
        "--base", base, "--head", head, "--event-name", "push", "--repo-root", str(repo),
        "--github-output", str(github_output), "--changed-tests-output", str(changed_tests),
    ]) == 0
    assert changed_tests.read_text(encoding="utf-8") == f"{RUNBOOK_TEST}\n"
    output = github_output.read_text(encoding="utf-8").splitlines()
    assert {"evidence=true", "needs_python=true", "changed_tests=true"} <= set(output)


def test_s14_the_guard_and_harness_mappings_are_unchanged() -> None:
    # Plan v1.1 WU-PR-02 criterion 2.
    assert classifier._PRODUCT_TEST_OWNER_PATHS["scripts/m10_cutover_guard.py"] == (
        "tests/scripts/test_m10_cutover_guard.py",
        RUNBOOK_TEST,
    )
    assert classifier._PRODUCT_TEST_OWNER_PATHS["scripts/ops/post_deploy_smoke.py"] == (
        "tests/ops/test_post_deploy_smoke.py",
        RUNBOOK_TEST,
    )


def test_s14_a_missing_or_symlinked_runbook_test_refuses(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "tests/ops").mkdir(parents=True)
    with pytest.raises(ValueError, match=f"^CI_RUNBOOK_OWNER_TEST_INVALID:{RUNBOOK_FILES[2]}:{RUNBOOK_TEST}$"):
        classifier.changed_test_targets(repo, (RUNBOOK_FILES[2],))
    external = tmp_path / "external_test.py"
    external.write_text("def test_external(): pass\n", encoding="utf-8")
    (repo / RUNBOOK_TEST).symlink_to(external)
    with pytest.raises(ValueError, match=f"^CI_RUNBOOK_OWNER_TEST_INVALID:{RUNBOOK_FILES[2]}:{RUNBOOK_TEST}$"):
        classifier.changed_test_targets(repo, (RUNBOOK_FILES[2],))


def test_pr03_classifier_change_requires_all_seven_lanes():
    result = classifier.classify_paths(('ci/checks/classify_ci_changes.py', 'engine/core/core.py',
                                        'tools/evidence/generate_engine_core_evidence.py'))
    assert {lane for lane in classifier.LANES if result.flags[lane]} == set(classifier.LANES)


@pytest.mark.parametrize('source,owner,error', [
    ('engine/core/core.py', 'tests/core/test_engine_core_determinism.py', 'CI_PRODUCT_OWNER_TEST_INVALID'),
    ('tools/evidence/generate_engine_core_evidence.py', 'tests/evidence/test_engine_core_evidence.py', 'CI_EVIDENCE_OWNER_TEST_INVALID'),
])
def test_pr03_missing_owner_still_fails_closed(tmp_path, source, owner, error):
    _materialize_test_targets(tmp_path, tuple(sorted(
        classifier._registered_owner_test_paths() - set(classifier._FIXED_LANE_TEST_DIRECTORIES)
    )))
    (tmp_path / owner).unlink()
    with pytest.raises(ValueError, match=error):
        classifier.changed_test_targets(tmp_path, (source,))


def _workflow_path_filters(text: str) -> dict[str, list[str]]:
    filters: dict[str, list[str]] = {}
    for event in ("pull_request", "push"):
        event_start = text.index(f"\n  {event}:\n")
        block_start = text.index("\n    paths:\n", event_start) + len("\n    paths:\n")
        patterns: list[str] = []
        for line in text[block_start:].splitlines():
            if not line.startswith("      - "):
                break
            value = line[len("      - "):].strip()
            assert value.startswith("'") and value.endswith("'"), line
            patterns.append(value[1:-1])
        filters[event] = patterns
    return filters


def _github_path_filter_selects(patterns: list[str], path: str) -> bool:
    """Model GitHub's ordered path filter: the last matching pattern decides."""
    selected = False
    for raw in patterns:
        negated = raw.startswith("!")
        pattern = raw[1:] if negated else raw
        assert not set(pattern) & set("?[]+"), pattern
        regex = "".join(
            ".*" if token == "**" else "[^/]*" if token == "*" else re.escape(token)
            for token in re.split(r"(\*\*|\*)", pattern)
            if token
        )
        if re.fullmatch(regex, path):
            selected = not negated
    return selected


def test_workflow_path_filter_skips_exactly_the_classifier_no_lane_documentation_paths() -> None:
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "paths-ignore:" not in text
    governed = classifier._load_governed_primary_paths(ROOT)
    governed_under_prefixes = sorted(
        path for path in governed if path.startswith(classifier._DOCUMENTATION_PREFIXES)
    )
    assert governed_under_prefixes
    expected = [
        "**",
        *(f"!{prefix}**" for prefix in classifier._DOCUMENTATION_PREFIXES),
        "**.path_proof.txt",
        *governed_under_prefixes,
    ]
    filters = _workflow_path_filters(text)
    assert filters == {"pull_request": expected, "push": expected}

    tracked = [
        path
        for path in subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True, text=True
        ).stdout.split("\0")
        if path
    ]
    no_lane: list[str] = []
    for path in tracked:
        selected = _github_path_filter_selects(expected, path)
        if not path.startswith(classifier._DOCUMENTATION_PREFIXES):
            assert selected, path
            continue
        result = classifier.classify_paths((path,), governed_paths=governed)
        lanes = {lane for lane in classifier.LANES if result.flags[lane]}
        assert selected is bool(lanes), (path, sorted(lanes))
        if not lanes:
            no_lane.append(path)
    assert no_lane
    dry_run = classifier.classify_paths(no_lane, governed_paths=governed)
    assert dry_run.reason == "documentation_only"
    assert not any(dry_run.flags[lane] for lane in classifier.LANES)
    assert dry_run.flags["needs_python"] is False


def test_every_tracked_test_module_is_reached_by_a_lane_or_full_validation_target() -> None:
    # One inventory (HDE-CRD-0006 S06): the rule that ci.yml applies to every change.
    coverage = prepush.compute_coverage(ROOT)
    assert coverage["tracked"] and coverage["uncovered"] == [] and coverage["no_credit"] == []


NARRATIVE_INPUTS = (
    "catalog/manifest.json",
    *(f"catalog/narratives/{name}.json{suffix}"
      for name in ("manifest", "keys", "palettes", "suppression_map", "templates") for suffix in ("", ".sha256")),
    "engine/compat/categories.py", "engine/narratives/constants.py", "engine/narratives/lints.py",
    "engine/runtime/determinism_env.py",
    "tools/evidence/generate_narrative_registry_diff.py",
    "tools/pf_tool_inputs/documents/PF18.md", "tools/pf_tool_inputs/resolver.py",
    *(f"audit/gates/narratives/hde-crd-0005/{name}{suffix}"
      for name in ("registry.diff.json", "pack_identity.txt") for suffix in ("", ".path_proof.txt")),
    "tools/evidence/run_sanity_pipeline.py", "tools/evidence/regenerate_identity_closure.py", ".github/workflows/ci.yml",
)
SNAPSHOT_INPUTS = (
    "docs/evidence/INDEX.json", "artifacts/evidence_index.jsonl", "tools/evidence/generate_evidence_index_snapshot.py",
    "audit/gates/evidence_index_snapshot/evidence_index_snapshot.json",
    "audit/gates/evidence_index_snapshot/evidence_index_snapshot.json.path_proof.txt", ".github/workflows/ci.yml",
)


@pytest.mark.parametrize("path", sorted({*NARRATIVE_INPUTS, *SNAPSHOT_INPUTS}))
def test_each_input_of_the_two_evidence_checks_selects_the_lane_that_runs_them(path: str) -> None:
    # HDE-CRD-0006 S07, S13. No governed path is given: the lane must not depend on the Human Index.
    assert (ROOT / path).is_file()
    assert classifier.classify_paths((path,), governed_paths=()).flags["evidence"]


def test_an_edit_to_the_snapshot_generator_selects_its_owner_test() -> None:
    generator = "tools/evidence/generate_evidence_index_snapshot.py"
    assert classifier.changed_test_targets(ROOT, (generator,)) == ("tests/evidence/test_evidence_index_snapshot.py",)


def test_a_path_outside_the_two_evidence_checks_selects_no_evidence_lane() -> None:
    for path in ("engine/narratives/router.py", "README.md"):
        assert not classifier.classify_paths((path,), governed_paths=()).flags["evidence"]


def test_the_evidence_lane_checks_narratives_then_the_index_then_the_snapshot_and_repairs_nothing() -> None:
    steps = {step.get("id"): step for step in prepush.parse_jobs(
        (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["test"].steps}
    lane = [line.strip() for line in steps["evidence_lane"]["run"].splitlines()]
    order = [lane.index(f"python tools/evidence/{command}") for command in (
        "generate_narrative_registry_diff.py --check-current-evidence", "update_evidence_index.py --check",
        "generate_evidence_index_snapshot.py --check")]
    assert order == sorted(order)
    assert not [line for line in lane if "--write" in line]


def test_the_reach_rule_runs_for_every_change() -> None:
    steps = prepush.parse_jobs((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["test"].steps
    rule = [step for step in steps if "prepush_check.py sweep" in str(step.get("run", ""))]
    assert len(rule) == 1 and "if" not in rule[0] and rule[0]["run"] == "python3 tools/ci/prepush_check.py sweep --no-run"


def test_a_change_to_the_reach_rule_runs_the_guard_that_applies_it() -> None:
    # HDE-CRD-0006 S06: this file calls the tool, so an edit to the tool must not merge without this file's run.
    flags = classifier.classify_paths(("tools/ci/prepush_check.py",), governed_paths=()).flags
    assert {lane for lane in classifier.LANES if flags[lane]} == {"product", "rails"}


_PF_TOOL_INPUT_OWNER_TEST = "tests/tools/test_pf_tool_inputs.py"
_PF_DOCUMENT_READER_GUARD = "tests/tools/test_pf_document_reader_guard.py"


@pytest.mark.parametrize(
    "path",
    (
        "tools/pf_tool_inputs/manifest.json",
        "tools/pf_tool_inputs/documents/PF18.md",
        "tools/pf_tool_inputs/resolver.py",
        "tools/pf_tool_inputs/refresh.py",
    ),
)
def test_a_pf_tool_input_change_selects_full_validation(path: str) -> None:
    # HDE-CRD-0003 S17: a change that removes or alters the PF tool inputs selects every lane
    # that runs a reader of them, and the full-validation targets, which include their owners.
    result = classifier.classify_paths((path,))
    assert all(result.flags[lane] for lane in classifier.LANES), path
    expected = classifier._full_validation_test_targets()
    assert {_PF_TOOL_INPUT_OWNER_TEST, _PF_DOCUMENT_READER_GUARD} <= set(expected)
    assert classifier.changed_test_targets(ROOT, (path,)) == expected


def test_a_pf_document_reader_change_runs_the_guard() -> None:
    # HDE-CRD-0003 S17 (RK-12): a change to a reader of PF documents runs the reader guard.
    for reader in (
        "tools/evidence/generate_narrative_registry_diff.py",
        "tools/qa/qa_harness.py",
        "tools/qa/generate_epic_close_pack.py",
        "tools/ci/prepush_check.py",
    ):
        assert _PF_DOCUMENT_READER_GUARD in classifier.changed_test_targets(ROOT, (reader,)), reader
    assert _PF_TOOL_INPUT_OWNER_TEST in classifier.changed_test_targets(
        ROOT, ("tools/evidence/generate_narrative_registry_diff.py",)
    )


# HDE-EPIC044 WU-PR-05 criterion 1 and its CI consequences: the runner admits six
# identities in two closed groups with exact rails and exact argument lists; the
# bench lane and the release bench workflow.
BENCH_DEFS = {
    "bench_math_transport": ROOT / "ci/jobs/bench_math_transport.yml",
    "slo_verify": ROOT / "ci/jobs/slo_verify.yml",
    "bench_vendor_open": ROOT / "ci/jobs/bench_vendor_open.yml",
}
ALL_DEFS = {path.stem: path for path in [*DEFS, *BENCH_DEFS.values()]}


def test_the_runner_admits_exactly_six_identities_in_two_closed_groups() -> None:
    assert runner.RAILS_IDENTITIES == {"rails_closed_refusal", "rails_open_conformance", "logs_keys_only_redaction"}
    assert runner.BENCH_IDENTITIES == set(BENCH_DEFS)
    assert runner.IDENTITY_GROUPS == (runner.RAILS_IDENTITIES, runner.BENCH_IDENTITIES)
    assert runner.ADMITTED_IDENTITIES == set(ALL_DEFS) and len(runner.ADMITTED_IDENTITIES) == 6
    assert set(runner.EXPECTED_RAILS) == set(runner.ALLOWED_ARGV) == runner.ADMITTED_IDENTITIES
    assert runner.EXPECTED_RAILS["bench_math_transport"] == runner.EXPECTED_RAILS["slo_verify"] == {
        "SAFE_MODE": "1", "ALLOW_NETWORK": "0", "LC_ALL": "C", "LANG": "C", "TZ": "UTC"}
    assert runner.EXPECTED_RAILS["bench_vendor_open"] == {
        "SAFE_MODE": "0", "ALLOW_NETWORK": "1", "LC_ALL": "C", "LANG": "C", "TZ": "UTC"}
    assert runner.ALLOWED_ARGV["bench_math_transport"] == (
        ("mkdir", "/tmp/hde-bench-math-transport"),
        ("python", "-m", "tools.bench", "run", "--profile", "small", "--out", "/tmp/hde-bench-math-transport/bench_report.json"),
    )
    assert runner.ALLOWED_ARGV["slo_verify"] == (
        ("python", "-m", "tools.bench", "verify", "--report", "/tmp/hde-bench-math-transport/bench_report.json"),
    )
    assert runner.ALLOWED_ARGV["bench_vendor_open"] == (
        ("mkdir", "/tmp/hde-bench-vendor-open"),
        ("python", "-m", "tools.bench", "vendor-open", "--out", "/tmp/hde-bench-vendor-open/bench_vendor_open.json"),
    )


def test_each_bench_definition_is_reusable_secret_free_and_exact() -> None:
    for name, path in BENCH_DEFS.items():
        job = runner.validate(path)
        assert job["name"] == name and job["live_vendor_calls"] == "forbidden"
        assert job["rails"] == runner.EXPECTED_RAILS[name]
        assert [tuple(step["command"].split()) for step in job["steps"]] == list(runner.ALLOWED_ARGV[name])
        assert all(step.get("proves") for step in job["steps"])
        text = path.read_text(encoding="utf-8").lower()
        assert "${{ secrets." not in text and "hde-epic" not in job["scope"].lower()
    assert "mocked" in runner.validate(BENCH_DEFS["bench_vendor_open"])["scope"]
    assert "non-live" in runner.validate(BENCH_DEFS["bench_vendor_open"])["scope"]


def _variant(tmp_path: Path, name: str, old: str, new: str) -> Path:
    text = ALL_DEFS[name].read_text(encoding="utf-8")
    assert text.count(old) >= 1, (name, old)
    path = tmp_path / f"{name}.yml"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return path


@pytest.mark.parametrize("name", sorted(ALL_DEFS))
@pytest.mark.parametrize("key", ["SAFE_MODE", "ALLOW_NETWORK", "LC_ALL", "LANG", "TZ"])
def test_any_changed_rails_value_is_refused(tmp_path: Path, name: str, key: str) -> None:
    value = runner.EXPECTED_RAILS[name][key]
    changed = {"0": "1", "1": "0", "C": "C.UTF-8", "UTC": "Etc/UTC"}[value]
    quote = '"' if value in ("0", "1") else ""
    line = f"  {key}: {quote}{value}{quote}"
    with pytest.raises(runner.DefinitionError, match=f"rails values invalid for {name}"):
        runner.validate(_variant(tmp_path, name, line, f"  {key}: {quote}{changed}{quote}"))


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("bench_math_transport", "--profile small", "--profile default"),
        ("bench_math_transport", "/tmp/hde-bench-math-transport/bench_report.json", "/tmp/other/bench_report.json"),
        ("bench_math_transport", "mkdir /tmp/hde-bench-math-transport", "mkdir -p /tmp/hde-bench-math-transport"),
        ("bench_math_transport", "--out /tmp", "--unit compat_engine_core --out /tmp"),
        ("slo_verify", "verify --report", "verify --strict --report"),
        ("slo_verify", "/tmp/hde-bench-math-transport/bench_report.json", "/tmp/hde-bench-vendor-open/bench_vendor_open.json"),
        ("bench_vendor_open", "vendor-open --out", "run --profile small --out"),
        ("bench_vendor_open", "mkdir /tmp/hde-bench-vendor-open", "env mkdir /tmp/hde-bench-vendor-open"),
    ],
)
def test_any_changed_argument_list_is_refused(tmp_path: Path, name: str, old: str, new: str) -> None:
    with pytest.raises(runner.DefinitionError):
        runner.validate(_variant(tmp_path, name, old, new))


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("name: bench_math_transport", "name: bench_default_profile", "unknown job identity"),
        ("live_vendor_calls: forbidden", "live_vendor_calls: allowed", "live_vendor_calls must equal forbidden"),
        ("live_vendor_calls: forbidden", "live_vendor_calls: forbidden\ntimeout: 10", "unsupported nested key|unknown top-level"),
        ("live_vendor_calls: forbidden", "live_vendor_calls: forbidden\nsecrets:", "credential declaration is forbidden"),
    ],
)
def test_other_identities_keys_and_credentials_are_refused(tmp_path: Path, old: str, new: str, message: str) -> None:
    with pytest.raises(runner.DefinitionError, match=message):
        runner.validate(_variant(tmp_path, "bench_math_transport", old, new))


def test_the_open_scope_rule_applies_to_every_open_identity(tmp_path: Path) -> None:
    path = _variant(tmp_path, "bench_vendor_open", "-mocked-non-live", "-scripted")
    with pytest.raises(runner.DefinitionError, match="open scope must state"):
        runner.validate(path)


@pytest.mark.parametrize(
    "names",
    [
        ["bench_math_transport", "slo_verify"],
        ["bench_math_transport", "slo_verify", "bench_vendor_open", "rails_closed_refusal"],
        ["rails_closed_refusal", "rails_open_conformance", "bench_vendor_open"],
        ["bench_math_transport", "slo_verify", "bench_vendor_open", "bench_vendor_open"],
    ],
)
def test_an_invocation_must_name_exactly_one_complete_group(names: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    code = runner.main([str(ALL_DEFS[name].relative_to(ROOT)) for name in names])
    assert code == 2
    assert capsys.readouterr().err.startswith("RAILS_JOB_DEFINITION_INVALID:")


def test_an_undeclared_exit_3_from_a_bench_step_is_remapped(monkeypatch: pytest.MonkeyPatch) -> None:
    job = runner.validate(BENCH_DEFS["slo_verify"])
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 3))
    assert runner.run_job(job) == runner.UNDECLARED_RELEASE_NOT_ADMITTED_EXIT_CODE


def test_ci_runs_the_bench_group_in_its_own_gated_lane() -> None:
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    start = text.index("      - name: Run bench smoke lane")
    end = text.index("      - name: Run approved generic QA subsystem lane in isolation")
    assert text.index("      - name: Run governed evidence integrity lane") < start < end
    lane = text[start:end]
    assert "id: bench_lane" in lane and "if: ${{ steps.classify.outputs.bench == 'true' }}" in lane
    assert lane.count("python ci/checks/run_rails_job_definitions.py") == 1
    order = [lane.index(f"ci/jobs/{name}.yml") for name in ("bench_math_transport", "slo_verify", "bench_vendor_open")]
    assert order == sorted(order)
    assert "find /tmp/hde-bench-math-transport /tmp/hde-bench-vendor-open -type f -print0 | sort -z | xargs -0 sha256sum" in lane
    assert "secrets." not in lane and "ALLOW_NETWORK=1" not in text
    assert "BENCH: ${{ steps.classify.outputs.bench }}" in text
    assert "BENCH_OUTCOME: ${{ steps.bench_lane.outcome }}" in text
    assert 'require_outcome "$BENCH" "$BENCH_OUTCOME" bench' in text
    assert classifier.LANES == ("product", "compat", "db", "rails", "evidence", "qa", "release", "bench")


def test_the_release_bench_workflow_is_one_isolated_job() -> None:
    text = (ROOT / ".github/workflows/release-bench.yml").read_text(encoding="utf-8")
    from tools.bench.release_record import CHECK_PATHS
    paths = text.split("    paths:\n")[1].split("  workflow_dispatch:")[0]
    assert paths.splitlines() == [f"      - '{p}'" for p in (*CHECK_PATHS[:2], "tools/bench/**", "fixtures/charts/**", *CHECK_PATHS[4:])]
    assert "      candidate:\n" in text and "      baseline:\n" in text
    assert text.count("inputs.") == text.count("required: true") == text.count("type: string") == 2
    assert "declared_update" not in text and "timeout-minutes: 120" in text
    assert "github.event_name == 'pull_request'" in text and "github.run_id" in text
    assert "always()" in text and "retention-days: 90" in text and "if-no-files-found: error" in text
    assert "permissions:\n  contents: read\n\n" in text and "packages:" not in text
    assert text.count("\n    runs-on: ubuntu-latest") == 1 and "needs:" not in text
    assert "matrix" not in text and "services:" not in text and "uses: ./" not in text
    assert "ref: ${{ github.event.pull_request.head.sha || github.sha }}" in text
    assert "persist-credentials: false" in text
    assert 'run: python tools/ci/release_bench.py --output "$RUNNER_TEMP/release-bench-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"' in text
    assert "steps.check.outputs.record" in text
    assert "secrets." not in text and "auth login" not in text and "docker login" not in text
    assert "actions/upload-artifact@v4" in text
    for unchanged in ("image.yml", "image-build.yml", "epic-closeout-validation.yml"):
        assert "release_bench" not in (ROOT / ".github/workflows" / unchanged).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("path", "selects"),
    [
        ("engine/compat/compute.py", True),
        ("adapter/http_reader.py", True),
        ("catalog/manifest.json", True),
        ("fixtures/charts/alice.json", True),
        ("narratives/example.json", True),
        ("tools/bench/harness.py", True),
        ("ci/jobs/bench_vendor_open.yml", True),
        ("ci/checks/run_rails_job_definitions.py", True),
        ("tools/evidence/generate_a7_transport_proofs.py", True),
        (".github/workflows/release-bench.yml", True),
        ("requirements.lock", True),
        ("ci/jobs/rails_closed_refusal.yml", False),
        ("tests/tools/test_bench_harness.py", False),
        ("tools/ci/release_bench.py", False),
        ("README.md", False),
        ("audit/qa/hde-epic044/pr-05/wu_pr_05_result.md", False),
        ("migrations/0001_example.sql", False),
    ],
)
def test_the_bench_lane_is_selected_by_what_can_move_a_measured_surface(path: str, selects: bool) -> None:
    assert ("bench" in (classifier._lanes_for_path(path) or set())) is selects


def test_release_check_selection_for_current_and_retired_inputs(tmp_path):
    from fnmatch import fnmatchcase
    workflow = (ROOT / ".github/workflows/release-bench.yml").read_text()
    paths = workflow.split("    paths:\n")[1].split("  workflow_dispatch:")[0].splitlines()
    patterns = [path.split("'")[1] for path in paths]

    def triggered(*files):
        return any(fnmatchcase(path, pattern) for path in files for pattern in patterns)

    selected = (".github/workflows/release-bench.yml", "tools/ci/release_bench.py", "tools/bench/release_record.py",
                "tools/bench/process_guard/sitecustomize.py", "fixtures/charts/alice.json", "ci/jobs/slo_verify.yml",
                "ci/jobs/bench_math_transport.yml", "ci/checks/run_rails_job_definitions.py")
    others = ("tests/tools/test_release_record.py", "README.md", "ci/checks/classify_ci_changes.py",
              "docs/evidence/INDEX.json", "ci/jobs/bench_vendor_open.yml")
    assert not triggered(*others)
    for path in selected:
        assert triggered(path) and triggered(*others, path)
    assert classifier._RETIRED_BENCH == {
        "tools/bench/declared_updates.py", "tools/bench/declared_updates.json", "tools/bench/cold_start_record.py",
        "tools/bench/cold_start_reader.py", "tests/tools/test_bench_cold_starts.py",
    }
    for path in classifier._RETIRED_BENCH:
        assert triggered(path) == path.startswith("tools/")
        assert set(classifier.changed_test_targets(ROOT, [path])) == {
            "tests/tools/test_release_bench.py", "tests/tools/test_release_record.py", "tests/tools/test_bench_compare.py",
        }
        with pytest.raises(ValueError, match="CI_RETIRED_PATH_OWNER_TEST_INVALID"):
            classifier.changed_test_targets(tmp_path, (path,))
    for name in ("release_speed", "release_record"):
        path = f"tools/bench/{name}.py"
        assert f"tests/tools/test_{name}.py" in classifier.changed_test_targets(ROOT, [path])
        with pytest.raises(ValueError, match="CI_BENCH_TOOL_OWNER_TEST_INVALID"):
            classifier.changed_test_targets(tmp_path, [path])
