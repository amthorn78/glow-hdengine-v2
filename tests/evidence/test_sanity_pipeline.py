from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tools.evidence import run_sanity_pipeline
from tools.evidence import run_sanity_pipeline_gate
from tools.evidence import generate_v2_mapped_cache_evidence


@pytest.fixture(autouse=True)
def _closed_rails(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in run_sanity_pipeline.DETERMINISM_ENV_PINS.items():
        monkeypatch.setenv(key, value)


class _FakeCompletedProcess(subprocess.CompletedProcess[str]):
    def __init__(self, returncode: int):
        super().__init__(args=[], returncode=returncode)


def _fake_runner(expected_returncodes: list[int]):
    def _runner(_command) -> subprocess.CompletedProcess[str]:
        return _FakeCompletedProcess(expected_returncodes.pop(0))

    return _runner


def test_pipeline_success(tmp_path, monkeypatch):
    log_path = tmp_path / "sanity.log"
    steps = [
        run_sanity_pipeline.SanityStep("step-one", ["echo", "one"]),
        run_sanity_pipeline.SanityStep("step-two", ["echo", "two"]),
    ]
    monkeypatch.setattr(
        run_sanity_pipeline, "_run_command", _fake_runner([0, 0])
    )
    assert run_sanity_pipeline.run_pipeline(log_path=log_path, steps=steps) == 0
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "run:sanity-pipeline"
    assert lines[1] == "pipeline_identity:hde-release-sanity-v1"
    assert "env:ALLOW_NETWORK=0,LANG=C,LC_ALL=C,SAFE_MODE=1,TZ=UTC" in lines
    assert not any(line.startswith("ops_evidence:") for line in lines)
    assert "check step-one:OK" in lines
    assert "check step-two:OK" in lines
    assert lines[-2:] == ["first_failed_stage:NONE", "summary:PASS"]


def test_custom_pipeline_failure_stops_and_records(tmp_path, monkeypatch):
    log_path = tmp_path / "sanity.log"
    steps = [
        run_sanity_pipeline.SanityStep("step-one", ["echo", "one"]),
        run_sanity_pipeline.SanityStep("step-two", ["echo", "two"]),
        run_sanity_pipeline.SanityStep("step-three", ["echo", "three"]),
    ]
    runner = _fake_runner([0, 1])
    monkeypatch.setattr(run_sanity_pipeline, "_run_command", runner)
    assert run_sanity_pipeline.run_pipeline(log_path=log_path, steps=steps) == 1
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert "check step-one:OK" in lines
    assert "check step-two:FAIL" in lines
    assert "check step-three:FAIL" in lines
    assert "not_executed step-three:earlier_mandatory_failure=step-two" in lines
    assert lines[-2:] == ["first_failed_stage:step-two", "summary:FAIL"]


def test_default_pipeline_has_exact_15_stage_dependency_order():
    names = [step.name for step in run_sanity_pipeline.default_steps()]
    assert names == list(run_sanity_pipeline.STAGE_NAMES)
    assert len(names) == 15
    assert names.index("07 Direct DB selection contract") < names.index(
        "08 Direct DB posture artifacts"
    )
    assert names.index("09 BodyGraph policy") < names.index(
        "10 Configured-v2 mapped-cache behavior"
    )
    assert names.index("10 Configured-v2 mapped-cache behavior") < names.index(
        "11 Human Index and Machine Mirror refresh"
    )
    assert names.index("11 Human Index and Machine Mirror refresh") < names.index(
        "14 Topology orientation validation"
    )
    commands = [command for step in run_sanity_pipeline.default_steps() for command in step.commands]
    assert ("__validate_mapped_cache__",) in commands
    assert not any(
        command and command[0] in {
            "__validate_architecture__",
            "__validate_historical_ops01__",
            "__validate_ops02__",
            "__validate_ops03__",
            "__validate_pr05_proofs__",
        }
        for command in commands
    )


def test_the_narrative_evidence_is_generated_and_checked_before_the_index_stage():
    # HDE-CRD-0006 S13; HDE Mechanics Guide, "Registry diff and identity evidence mechanics".
    commands = [command for step in run_sanity_pipeline.default_steps() for command in step.commands]
    generate = commands.index(("__validate_narrative_evidence__",))
    check = commands.index(run_sanity_pipeline._py("tools/evidence/generate_narrative_registry_diff.py", "--check-current-evidence"))
    index = commands.index(run_sanity_pipeline._py("tools/evidence/update_evidence_index.py", "--check"))
    assert generate < check < index


@pytest.mark.parametrize("change", ["stale", "missing", "malformed", "incomplete", "current"])
def test_the_narrative_step_compares_the_tracked_files_and_writes_only_its_own_copy(tmp_path, monkeypatch, change):
    from tools.evidence import generate_narrative_registry_diff as narrative

    root = tmp_path / "checkout"
    for rel in ("catalog/narratives", "audit/gates/narratives/hde-crd-0005"):
        shutil.copytree(run_sanity_pipeline.ROOT / rel, root / rel)
    shutil.copyfile(run_sanity_pipeline.ROOT / "catalog/manifest.json", root / "catalog/manifest.json")
    diff, identity = root / narrative.CURRENT_REGISTRY_DIFF_REL, root / narrative.CURRENT_PACK_IDENTITY_REL
    if change == "stale":
        identity.write_bytes(identity.read_bytes().replace(b"release_version=", b"release_version=9"))
    elif change == "missing":
        identity.unlink()
    elif change == "malformed":
        diff.write_bytes(b"{" + diff.read_bytes())
    elif change == "incomplete":
        identity.write_bytes(identity.read_bytes().split(b"release_coupling=")[0])
    monkeypatch.setattr(run_sanity_pipeline, "ROOT", root)
    before = _tree_state(root)
    log = tmp_path / "sanity.log"
    steps = [
        run_sanity_pipeline.SanityStep(run_sanity_pipeline.STAGE_NAMES[1], ("__validate_narrative_evidence__",)),
        run_sanity_pipeline.SanityStep(run_sanity_pipeline.STAGE_NAMES[2], ()),
    ]
    code = run_sanity_pipeline.run_pipeline(log_path=log, steps=steps)
    lines = log.read_text(encoding="utf-8").splitlines()
    if change == "current":
        assert code == 0 and lines[-1] == "summary:PASS"
    else:
        # A refusal is an ordinary stage failure: the log is written and names the stage.
        assert code == 1 and lines[-2:] == [f"first_failed_stage:{run_sanity_pipeline.STAGE_NAMES[1]}", "summary:FAIL"]
    assert _tree_state(root) == before


def test_mapped_cache_failure_marks_all_finalization_stages_not_executed(
    tmp_path, monkeypatch
):
    log_path = tmp_path / "sanity.log"
    steps = [
        run_sanity_pipeline.SanityStep(name, ["ok"])
        for name in run_sanity_pipeline.STAGE_NAMES[:9]
    ] + [
        run_sanity_pipeline.SanityStep(
            run_sanity_pipeline.STAGE_NAMES[9], ["mapped-cache-failure"]
        )
    ] + [
        run_sanity_pipeline.SanityStep(name, ["must-not-run"])
        for name in run_sanity_pipeline.STAGE_NAMES[10:]
    ]
    monkeypatch.setattr(
        run_sanity_pipeline,
        "_run_command",
        _fake_runner([0] * 9 + [1]),
    )
    assert run_sanity_pipeline.run_pipeline(log_path=log_path, steps=steps) == 1
    lines = log_path.read_text(encoding="utf-8").splitlines()
    for name in run_sanity_pipeline.STAGE_NAMES[10:]:
        assert (
            f"not_executed {name}:earlier_mandatory_failure="
            f"{run_sanity_pipeline.STAGE_NAMES[9]}"
        ) in lines
    assert lines[-2:] == [
        f"first_failed_stage:{run_sanity_pipeline.STAGE_NAMES[9]}",
        "summary:FAIL",
    ]


def test_mapped_cache_validation_is_in_memory_and_requires_all_predicates(monkeypatch):
    manifest_path = generate_v2_mapped_cache_evidence.OUT / "manifest.json"
    predicates = {
        name: True for name in generate_v2_mapped_cache_evidence.PREDICATE_KEYS
    }
    calls = []

    def build():
        calls.append("build")
        return {
            manifest_path: (
                '{"predicates":' + json.dumps(predicates, sort_keys=True)
                + ',"status":"PASS"}'
            ).encode("utf-8")
        }

    monkeypatch.setattr(generate_v2_mapped_cache_evidence, "build", build)
    monkeypatch.setattr(
        generate_v2_mapped_cache_evidence,
        "write_or_check",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("tracked evidence writer called")
        ),
    )
    run_sanity_pipeline.validate_current_mapped_cache()
    assert calls == ["build"]

    predicates[next(iter(predicates))] = False
    with pytest.raises(ValueError, match="current mapped-cache behavior failed"):
        run_sanity_pipeline.validate_current_mapped_cache()


def _final_pass_log() -> bytes:
    return run_sanity_pipeline._render_log(
        [(name, "OK") for name in run_sanity_pipeline.STAGE_NAMES],
        "NONE",
        "PASS",
    )


def test_sanity_gate_accepts_only_exact_generic_final_pass_log(tmp_path, monkeypatch):
    log = tmp_path / "sanity_pipeline.log"
    log.write_bytes(_final_pass_log())
    monkeypatch.setattr(run_sanity_pipeline_gate, "LOG", log)
    assert run_sanity_pipeline_gate.STAGE_NAMES == run_sanity_pipeline.STAGE_NAMES
    assert run_sanity_pipeline_gate._valid_log() is True

    for old, new in (
        ("summary:PASS", "summary:FAIL"),
        ("pipeline_identity:hde-release-sanity-v1", "pipeline_identity:stale"),
        (run_sanity_pipeline.STAGE_NAMES[9], run_sanity_pipeline.STAGE_NAMES[8]),
    ):
        log.write_bytes(_final_pass_log().replace(old.encode(), new.encode(), 1))
        assert run_sanity_pipeline_gate._valid_log() is False

    log.write_bytes(_final_pass_log() + b"unexpected:claim\n")
    assert run_sanity_pipeline_gate._valid_log() is False


def test_sanity_gate_rejects_stale_log_when_fresh_run_fails(tmp_path, monkeypatch):
    log = tmp_path / "sanity_pipeline.log"
    log.write_bytes(_final_pass_log())
    monkeypatch.setattr(run_sanity_pipeline_gate, "LOG", log)
    monkeypatch.setattr(
        run_sanity_pipeline_gate.subprocess,
        "run",
        lambda *_args, **_kwargs: _FakeCompletedProcess(1),
    )
    assert run_sanity_pipeline_gate._valid_log() is True
    assert run_sanity_pipeline_gate.main() == 1


# --- PF10 §2.15: the explicit NOT_ADMITTED outcome (HDE-EPIC040-PR04 F01 overlay) -------------

from tools.evidence import build_release_attestation as attestation  # noqa: E402

NOT_ADMITTED = run_sanity_pipeline.NOT_ADMITTED_STATUS
DISTINCT = run_sanity_pipeline.RELEASE_NOT_ADMITTED_EXIT_CODE
_GATED_READER, _GATED_A7, _GATED_RAILS = run_sanity_pipeline.RELEASE_ADMISSION_GATED_STAGES


def _not_admitted_model() -> bytes:
    return run_sanity_pipeline._render_log(
        [
            (name, NOT_ADMITTED if name in run_sanity_pipeline.RELEASE_ADMISSION_GATED_STAGES else "OK")
            for name in run_sanity_pipeline.STAGE_NAMES
        ],
        "NONE",
        NOT_ADMITTED,
    )


def test_distinct_code_and_gated_stages_are_pinned_across_pipeline_gate_and_runner():
    from ci.checks import run_rails_job_definitions as runner

    assert DISTINCT == 3
    assert DISTINCT not in (0, 1, 2)
    assert run_sanity_pipeline_gate.RELEASE_NOT_ADMITTED_EXIT_CODE == DISTINCT
    assert runner.RELEASE_NOT_ADMITTED_EXIT_CODE == DISTINCT
    assert attestation.RELEASE_NOT_ADMITTED_EXIT_CODE == DISTINCT
    assert run_sanity_pipeline.RELEASE_ADMISSION_GATED_STAGES == (
        "04 Reader-to-CLI, AB-to-BA, two-run, and preimage checks",
        "05 A7 Catalog transport",
        "06 CI rails",
    )
    assert run_sanity_pipeline_gate.RELEASE_ADMISSION_GATED_STAGES == run_sanity_pipeline.RELEASE_ADMISSION_GATED_STAGES
    assert run_sanity_pipeline_gate._expected_not_admitted_log() == _not_admitted_model()
    assert run_sanity_pipeline_gate._expected_log() == _final_pass_log()


def test_probe_classifies_exactly_the_incomplete_roster_refusal(monkeypatch):
    from engine.compat import compute
    from engine.config.registry_loader import ADMITTED_RELEASE_ROSTER, SchemaValidationError

    # Real admission owner: the repository root is the admitted complete release.
    admitted = run_sanity_pipeline.probe_release_admission()
    assert admitted is not None and len(admitted.source_identities) == len(ADMITTED_RELEASE_ROSTER)
    assert run_sanity_pipeline.release_not_admitted_observed() is False

    # The non-admitted state stays reachable through the seam and is classified exactly.
    def incomplete():
        raise SchemaValidationError("INCOMPLETE_RELEASE_ROSTER", "patched provider")

    monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", incomplete)
    with pytest.raises(run_sanity_pipeline.ReleaseNotAdmitted) as excinfo:
        run_sanity_pipeline.probe_release_admission()
    assert excinfo.value.code == "INCOMPLETE_RELEASE_ROSTER"
    assert run_sanity_pipeline.release_not_admitted_observed() is True

    def other_refusal():
        raise SchemaValidationError("SCHEMA_INVALID", "unrelated")

    monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", other_refusal)
    with pytest.raises(SchemaValidationError):
        run_sanity_pipeline.probe_release_admission()
    assert run_sanity_pipeline.release_not_admitted_observed() is False

    monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", lambda: object())
    assert run_sanity_pipeline.probe_release_admission() is not None
    assert run_sanity_pipeline.release_not_admitted_observed() is False


def test_subprocess_distinct_code_renders_not_admitted_only_with_the_observed_state(tmp_path, monkeypatch):
    log_path = tmp_path / "sanity.log"
    # The stage that renders NOT_ADMITTED must be one that has such an outcome to
    # express; only the admission-gated stages do.
    gated = run_sanity_pipeline.RELEASE_ADMISSION_GATED_STAGES[0]
    steps = [
        run_sanity_pipeline.SanityStep("step-one", ["echo", "one"]),
        run_sanity_pipeline.SanityStep(gated, ["echo", "two"]),
        run_sanity_pipeline.SanityStep("step-three", ["echo", "three"]),
    ]
    monkeypatch.setattr(run_sanity_pipeline, "_run_command", _fake_runner([0, DISTINCT, 0]))
    monkeypatch.setattr(run_sanity_pipeline, "release_not_admitted_observed", lambda: True)
    assert run_sanity_pipeline.run_pipeline(log_path=log_path, steps=steps) == DISTINCT
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert "check step-one:OK" in lines
    assert f"check {gated}:NOT_ADMITTED" in lines
    assert "check step-three:OK" in lines  # later stages still execute
    assert not any(line.startswith("not_executed") for line in lines)
    assert lines[-2:] == ["first_failed_stage:NONE", "summary:NOT_ADMITTED"]

    # The same distinct code without the non-admitted state is an ordinary failure.
    monkeypatch.setattr(run_sanity_pipeline, "_run_command", _fake_runner([0, DISTINCT, 0]))
    monkeypatch.setattr(run_sanity_pipeline, "release_not_admitted_observed", lambda: False)
    assert run_sanity_pipeline.run_pipeline(log_path=log_path, steps=steps) == 1
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert f"check {gated}:FAIL" in lines
    assert lines[-2:] == [f"first_failed_stage:{gated}", "summary:FAIL"]


def test_distinct_code_outside_an_admission_gated_stage_is_a_failure(tmp_path, monkeypatch):
    """A non-gated stage has no NOT_ADMITTED outcome, so exit 3 there is a failure.

    Those stages run ordinary --check tools, where the code can only be an internal
    error, and the admission probe succeeds throughout pre-admission so it cannot
    separate the two. Returning the distinct code would let the attestation convert
    the whole release_sanity stage into a release_not_admitted receipt and mask it.
    """

    log_path = tmp_path / "sanity.log"
    steps = [
        run_sanity_pipeline.SanityStep("03 Canonical JSON", ["echo", "one"]),
        run_sanity_pipeline.SanityStep("step-two", ["echo", "two"]),
    ]
    monkeypatch.setattr(run_sanity_pipeline, "_run_command", _fake_runner([DISTINCT, 0]))
    # The probe observes non-admission, exactly as it does all through pre-admission.
    monkeypatch.setattr(run_sanity_pipeline, "release_not_admitted_observed", lambda: True)
    rc = run_sanity_pipeline.run_pipeline(log_path=log_path, steps=steps)
    assert rc == 1
    assert rc != DISTINCT
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert "check 03 Canonical JSON:FAIL" in lines
    assert not any(line.endswith(":NOT_ADMITTED") for line in lines)
    assert lines[-2:] == ["first_failed_stage:03 Canonical JSON", "summary:FAIL"]


def test_validator_release_not_admitted_is_the_third_status(tmp_path, monkeypatch):
    log_path = tmp_path / "sanity.log"
    steps = [
        run_sanity_pipeline.SanityStep(_GATED_READER, ["__validate_reader_cli_determinism__"]),
        run_sanity_pipeline.SanityStep(_GATED_A7, ["__validate_a7_transport__"]),
        run_sanity_pipeline.SanityStep("tail", ["echo", "tail"]),
    ]

    def not_admitted():
        raise run_sanity_pipeline.ReleaseNotAdmitted()

    monkeypatch.setitem(
        run_sanity_pipeline._VALIDATORS, ("__validate_reader_cli_determinism__",), (not_admitted, "reader_failed")
    )
    monkeypatch.setitem(run_sanity_pipeline._VALIDATORS, ("__validate_a7_transport__",), (not_admitted, "a7_failed"))
    monkeypatch.setattr(run_sanity_pipeline, "_run_command", _fake_runner([0]))
    assert run_sanity_pipeline.run_pipeline(log_path=log_path, steps=steps) == DISTINCT
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines[4:7] == [f"check {_GATED_READER}:NOT_ADMITTED", f"check {_GATED_A7}:NOT_ADMITTED", "check tail:OK"]
    assert lines[-1] == "summary:NOT_ADMITTED"


def test_not_admitted_mixed_with_a_failure_renders_fail(tmp_path, monkeypatch):
    log_path = tmp_path / "sanity.log"
    steps = [
        run_sanity_pipeline.SanityStep(_GATED_READER, ["echo", "one"]),
        run_sanity_pipeline.SanityStep("step-two", ["echo", "two"]),
        run_sanity_pipeline.SanityStep("step-three", ["echo", "three"]),
    ]
    monkeypatch.setattr(run_sanity_pipeline, "_run_command", _fake_runner([DISTINCT, 1]))
    monkeypatch.setattr(run_sanity_pipeline, "release_not_admitted_observed", lambda: True)
    assert run_sanity_pipeline.run_pipeline(log_path=log_path, steps=steps) == 1
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert f"check {_GATED_READER}:NOT_ADMITTED" in lines
    assert "check step-two:FAIL" in lines
    assert "not_executed step-three:earlier_mandatory_failure=step-two" in lines
    assert lines[-2:] == ["first_failed_stage:step-two", "summary:FAIL"]


def test_all_ok_renders_pass_byte_identically_to_the_current_model(tmp_path, monkeypatch):
    log_path = tmp_path / "sanity.log"
    steps = [run_sanity_pipeline.SanityStep(name, ["ok"]) for name in run_sanity_pipeline.STAGE_NAMES]
    monkeypatch.setattr(run_sanity_pipeline, "_run_command", _fake_runner([0] * 15))
    assert run_sanity_pipeline.run_pipeline(log_path=log_path, steps=steps) == 0
    assert log_path.read_bytes() == _final_pass_log() == run_sanity_pipeline_gate._expected_log()


def test_sanity_gate_accepts_exactly_the_two_models(tmp_path, monkeypatch, capsys):
    log = tmp_path / "sanity_pipeline.log"
    monkeypatch.setattr(run_sanity_pipeline_gate, "LOG", log)

    def run_with(code: int, stdout: str = "", stderr: str = ""):
        proc = _FakeCompletedProcess(code)
        proc.stdout, proc.stderr = stdout, stderr
        monkeypatch.setattr(run_sanity_pipeline_gate.subprocess, "run", lambda *_a, **_k: proc)
        return run_sanity_pipeline_gate.main()

    log.write_bytes(_not_admitted_model())
    assert run_sanity_pipeline_gate._valid_not_admitted_log() is True
    assert run_sanity_pipeline_gate._valid_log() is False
    assert run_with(DISTINCT) == DISTINCT
    assert capsys.readouterr().out == "SANITY_PIPELINE_GATE:RELEASE_NOT_ADMITTED\n"
    # PASS exit with a NOT_ADMITTED log, or the distinct code with a PASS log, or noise: failure.
    assert run_with(0) == 1
    log.write_bytes(_final_pass_log())
    assert run_with(DISTINCT) == 1
    assert run_with(0) == 0
    log.write_bytes(_not_admitted_model())
    assert run_with(DISTINCT, stdout="noise\n") == 1
    for old, new in (
        ("summary:NOT_ADMITTED", "summary:PASS"),
        ("summary:NOT_ADMITTED", "summary:FAIL"),
        ("check 07 Direct DB selection contract:OK", "check 07 Direct DB selection contract:NOT_ADMITTED"),
        ("check 06 CI rails:NOT_ADMITTED", "check 06 CI rails:OK"),
    ):
        log.write_bytes(_not_admitted_model().replace(old.encode(), new.encode(), 1))
        assert run_sanity_pipeline_gate._valid_not_admitted_log() is False
        assert run_with(DISTINCT) == 1
    log.write_bytes(_not_admitted_model() + b"unexpected:claim\n")
    assert run_with(DISTINCT) == 1


def test_attestation_maps_the_release_sanity_distinct_code_to_release_not_admitted(tmp_path, monkeypatch):
    def fake_run(argv, **kwargs):
        return subprocess.CompletedProcess(args=list(argv), returncode=DISTINCT, stdout="", stderr="")

    monkeypatch.setattr(attestation.subprocess, "run", fake_run)
    log: list[str] = []
    with pytest.raises(attestation.AttestationBuildError) as excinfo:
        attestation._run_stage(tmp_path, "release_sanity", ("python", "tools/evidence/run_sanity_pipeline_gate.py"), log, attestation_bin=tmp_path)
    assert excinfo.value.code == "release_not_admitted"
    assert excinfo.value.stage == "release_sanity" and excinfo.value.returncode == DISTINCT
    with pytest.raises(attestation.AttestationBuildError) as other:
        attestation._run_stage(tmp_path, "build_package_wheel", ("python", "x.py"), log, attestation_bin=tmp_path)
    assert other.value.code == "isolated_stage_failed"

    receipt_dir = tmp_path / "receipt"
    owned = attestation._claim_output_root(receipt_dir, tmp_path / "source")
    try:
        attestation._fail_owned_output(owned, excinfo.value)
    finally:
        owned.close()
    receipt = json.loads((receipt_dir / "failure.json").read_bytes())
    assert receipt == {
        "schema": "hde.release_attestation.failure.v1",
        "code": "release_not_admitted",
        "stage": "release_sanity",
        "returncode": DISTINCT,
        "secret_values_recorded": False,
    }
    assert {path.name for path in receipt_dir.iterdir()} == {"failure.json"}
    assert attestation.SCHEMA == "hde.release_attestation.v1"


def test_isolated_closure_refuses_with_the_distinct_code_before_any_producer(monkeypatch, capsys):
    from tools.evidence import regenerate_identity_closure as closure

    assert closure.RELEASE_NOT_ADMITTED_EXIT_CODE == DISTINCT
    monkeypatch.setattr(closure, "_write_closure", lambda: pytest.fail("producer ran"))
    monkeypatch.setattr(closure, "_check_closure", lambda: pytest.fail("closure check ran"))
    monkeypatch.setattr(closure.subprocess, "run", lambda *a, **k: pytest.fail("subprocess spawned"))
    # The isolation guards still come first.
    monkeypatch.delenv("HDE_ISOLATED_RELEASE_BUILD", raising=False)
    with pytest.raises(SystemExit, match="SOURCE_TREE_RELEASE_CLOSURE_REFUSED"):
        closure.main(["--in-place-isolated"])
    monkeypatch.setenv("HDE_ISOLATED_RELEASE_BUILD", "1")
    with pytest.raises(SystemExit, match="ISOLATED_RELEASE_BUILD_MODE_REQUIRED"):
        closure.main([])
    # Real admission owner: the repository root is admitted, so the closure would run.
    assert closure.release_not_admitted_observed() is False
    # Not admitted (patched owner): INCOMPLETE_RELEASE_ROSTER → explicit line, distinct code, no producer.
    from engine.config.registry_loader import SchemaValidationError

    def incomplete():
        raise SchemaValidationError("INCOMPLETE_RELEASE_ROSTER", "patched provider")

    monkeypatch.setattr("engine.config.registry_loader.load_active_mechanics_bundle", incomplete)
    assert closure.release_not_admitted_observed() is True
    assert closure.main(["--in-place-isolated"]) == DISTINCT
    assert closure.main(["--in-place-isolated", "--check"]) == DISTINCT
    assert capsys.readouterr().out == "IDENTITY_CLOSURE:RELEASE_NOT_ADMITTED\n" * 2

    # Any other refusal is not classified as non-admitted.
    def other_refusal():
        raise SchemaValidationError("SCHEMA_INVALID", "unrelated")

    monkeypatch.setattr("engine.config.registry_loader.load_active_mechanics_bundle", other_refusal)
    assert closure.release_not_admitted_observed() is False  # fail-closed: never accepted as non-admitted
    monkeypatch.setattr("engine.config.registry_loader.load_active_mechanics_bundle", lambda: object())
    assert closure.release_not_admitted_observed() is False


def test_attestation_maps_every_admission_gated_isolated_stage(tmp_path, monkeypatch):
    def fake_run(argv, **kwargs):
        return subprocess.CompletedProcess(args=list(argv), returncode=DISTINCT, stdout="", stderr="")

    monkeypatch.setattr(attestation.subprocess, "run", fake_run)
    assert attestation._RELEASE_ADMISSION_GATED_STAGES == {"closure_write_and_check", "closure_fixed_point_check", "release_sanity"}
    for stage in sorted(attestation._RELEASE_ADMISSION_GATED_STAGES):
        with pytest.raises(attestation.AttestationBuildError) as excinfo:
            attestation._run_stage(tmp_path, stage, ("python", "x.py"), [], attestation_bin=tmp_path)
        assert (excinfo.value.code, excinfo.value.stage, excinfo.value.returncode) == ("release_not_admitted", stage, DISTINCT)
    with pytest.raises(attestation.AttestationBuildError) as other:
        attestation._run_stage(tmp_path, "build_package_wheel", ("python", "x.py"), [], attestation_bin=tmp_path)
    assert other.value.code == "isolated_stage_failed"


# --- HDE-CRD-0003 S04: the --log-path bound (HDE Governance §4.1.8) -------------------------


def _log_path_case(tmp_path: Path, case: str) -> Path:
    real = tmp_path / "real"
    real.mkdir()
    (real / "existing.log").write_bytes(b"keep\n")
    if case == "SYMLINK":
        (tmp_path / "link.log").symlink_to(real / "existing.log")
        return tmp_path / "link.log"
    if case in ("SYMLINK_COMPONENT", "SYMLINK_COMPONENT_AFTER_DOTDOT"):
        (tmp_path / "linkdir").symlink_to(real, target_is_directory=True)
        if case == "SYMLINK_COMPONENT":
            return tmp_path / "linkdir" / "sanity.log"
        # Lexically the target is linkdir/sanity.log; the walk of the path as
        # given stops at the missing component, so the normalized path is walked too.
        return tmp_path / "missing" / ".." / "linkdir" / "sanity.log"
    if case == "IN_REPOSITORY_NOT_CANONICAL":
        return run_sanity_pipeline.SANITY_LOG.parent / "not-the-canonical.log"
    if case == "PARENT_MISSING":
        return tmp_path / "missing" / "sanity.log"
    if case == "NOT_REGULAR_FILE":
        return real
    if case == "SYMLINK_TO_CANONICAL":
        (tmp_path / "canonical.log").symlink_to(run_sanity_pipeline.SANITY_LOG)
        return tmp_path / "canonical.log"
    raise AssertionError(case)


def _tree_bytes(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


def _assert_refused_before_any_step_or_write(monkeypatch, capsys, tmp_path, target, code):
    canonical_before = run_sanity_pipeline.SANITY_LOG.read_bytes()
    tmp_before = _tree_bytes(tmp_path)
    calls: list[object] = []
    monkeypatch.setattr(run_sanity_pipeline, "_run_stage", lambda step: calls.append(step) or 0)
    monkeypatch.setattr(run_sanity_pipeline, "_rebind_failure_log", lambda: calls.append("rebind") or 0)

    with pytest.raises(run_sanity_pipeline.LogPathRefused) as refused:
        run_sanity_pipeline.run_pipeline(log_path=target)
    assert refused.value.code == code
    assert run_sanity_pipeline.main(["--log-path", str(target)]) == run_sanity_pipeline.LOG_PATH_REFUSED_EXIT_CODE == 2
    stderr = capsys.readouterr().err
    assert stderr == f"SANITY_LOG_PATH_REFUSED:{code}\n"
    assert not any(char.isdigit() for char in stderr)
    assert calls == []
    assert run_sanity_pipeline.SANITY_LOG.read_bytes() == canonical_before
    assert _tree_bytes(tmp_path) == tmp_before
    assert not (run_sanity_pipeline.SANITY_LOG.parent / "not-the-canonical.log").exists()


@pytest.mark.parametrize(
    ("case", "code"),
    (
        ("SYMLINK", "SYMLINK"),
        ("SYMLINK_COMPONENT", "SYMLINK_COMPONENT"),
        ("SYMLINK_COMPONENT_AFTER_DOTDOT", "SYMLINK_COMPONENT"),
        ("IN_REPOSITORY_NOT_CANONICAL", "IN_REPOSITORY_NOT_CANONICAL"),
        ("PARENT_MISSING", "PARENT_MISSING"),
        ("NOT_REGULAR_FILE", "NOT_REGULAR_FILE"),
        ("SYMLINK_TO_CANONICAL", "SYMLINK"),
    ),
)
def test_log_path_bound_refuses_before_any_step_or_write(tmp_path, monkeypatch, capsys, case, code):
    target = _log_path_case(tmp_path, case)
    _assert_refused_before_any_step_or_write(monkeypatch, capsys, tmp_path, target, code)


def test_log_path_bound_refuses_a_component_it_cannot_examine(tmp_path, monkeypatch, capsys):
    # A directory without search permission makes lstat of its entries fail.  The
    # test process runs as root in some environments, so the OS answer is simulated.
    guarded = tmp_path / "guarded"
    guarded.mkdir()
    real_lstat = os.lstat

    def lstat(path, *args, **kwargs):
        if Path(path) == guarded / "sanity.log":
            raise PermissionError(13, "Permission denied", str(path))
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(run_sanity_pipeline.os, "lstat", lstat)
    _assert_refused_before_any_step_or_write(
        monkeypatch, capsys, tmp_path, guarded / "sanity.log", "UNREADABLE_COMPONENT"
    )


def test_log_path_bound_accepts_an_existing_regular_file_outside_the_repository(tmp_path, monkeypatch):
    log_path = tmp_path / "sanity.log"
    log_path.write_bytes(b"older\n")
    steps = [run_sanity_pipeline.SanityStep("step-one", ["echo", "one"])]
    monkeypatch.setattr(run_sanity_pipeline, "_run_command", _fake_runner([0]))
    assert run_sanity_pipeline.run_pipeline(log_path=log_path, steps=steps) == 0
    assert log_path.read_bytes().endswith(b"summary:PASS\n")


# --- HDE-CRD-0003 S19-R04: asking an owner tool for usage changes nothing ------------------

_FIXED_TIME_NS = 1_000_000_000_000_000_000


def _tracked_copy(destination: Path) -> Path:
    """Copy every tracked file, with one fixed old mtime, so any rewrite is visible."""

    listed = subprocess.run(
        ["git", "-C", str(run_sanity_pipeline.ROOT), "ls-files", "-z"],
        check=True,
        capture_output=True,
    ).stdout
    for raw in listed.split(b"\0"):
        if not raw:
            continue
        rel = raw.decode("utf-8")
        source, target = run_sanity_pipeline.ROOT / rel, destination / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            target.symlink_to(os.readlink(source))
        elif source.is_file():
            shutil.copy2(source, target)
            os.utime(target, ns=(_FIXED_TIME_NS, _FIXED_TIME_NS))
    return destination


def _tree_state(root: Path) -> dict[str, tuple[object, ...]]:
    state: dict[str, tuple[object, ...]] = {}
    for directory, names, files in os.walk(root):
        for name in names + files:
            path = Path(directory) / name
            info = path.lstat()
            body = (
                hashlib.sha256(path.read_bytes()).hexdigest()
                if path.is_file() and not path.is_symlink()
                else None
            )
            state[path.relative_to(root).as_posix()] = (
                info.st_mode, info.st_size, info.st_mtime_ns, info.st_ino, body,
            )
    return state


def _run_in_copy(copy: Path, tool: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, **run_sanity_pipeline_gate.PINS, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        [sys.executable, tool, *args], cwd=copy, env=env, capture_output=True, text=True, timeout=600
    )


def test_sanity_gate_help_changes_no_file(tmp_path):
    copy = _tracked_copy(tmp_path / "tree")
    before = _tree_state(copy)
    result = _run_in_copy(copy, "tools/evidence/run_sanity_pipeline_gate.py", "--help")
    assert result.returncode == 0
    assert result.stdout.startswith("usage:") and result.stderr == ""
    assert _tree_state(copy) == before


def test_sanity_gate_main_parses_an_empty_argument_list(monkeypatch):
    runs: list[object] = []
    monkeypatch.setattr(
        run_sanity_pipeline_gate.subprocess, "run",
        lambda *args, **kwargs: runs.append(args) or _FakeCompletedProcess(1),
    )
    monkeypatch.setattr(sys, "argv", ["pytest", "--unknown-pytest-option"])
    assert run_sanity_pipeline_gate.main() == 1
    assert run_sanity_pipeline_gate.main([]) == 1
    assert len(runs) == 2
    with pytest.raises(SystemExit) as usage:
        run_sanity_pipeline_gate.main(["--help"])
    assert usage.value.code == 0 and len(runs) == 2


# --- HDE-EPIC043 WU-PR-11: PASS after a committed canonical FAIL record (HDE-SEPA008.3) --------
#
# Canonical-mode cases point SANITY_LOG at a temporary log (passed as ``log_path``, whose default
# is bound at import) and replace the two rebind seams and
# every stage outcome, so no case runs the real updater or writes the repository.

_SEALING_STAGE = run_sanity_pipeline.STAGE_NAMES[10]


def _fail_log() -> bytes:
    failing = run_sanity_pipeline.STAGE_NAMES[1]
    results = [(run_sanity_pipeline.STAGE_NAMES[0], "OK"), (failing, "FAIL")]
    results += [(name, f"NOT_EXECUTED_EARLIER_FAILURE:{failing}") for name in run_sanity_pipeline.STAGE_NAMES[2:]]
    return run_sanity_pipeline._render_log(results, failing, "FAIL")


def _bind(log: Path) -> None:
    """Write the path proof the updater would write for the log's current bytes."""
    data = log.read_bytes()
    log.with_name(log.name + ".path_proof.txt").write_text(
        f"path: {log.name}\nsize_bytes: {len(data)}\nsha256: {hashlib.sha256(data).hexdigest()}\n",
        encoding="utf-8",
    )


def _canonical_fixture(tmp_path, monkeypatch, content: bytes, *, stage_codes=None):
    log = tmp_path / "canonical" / "sanity_pipeline.log"
    log.parent.mkdir()
    log.write_bytes(content)
    _bind(log)
    monkeypatch.setattr(run_sanity_pipeline, "SANITY_LOG", log)
    codes = dict(stage_codes or {})
    stages: list[str] = []
    monkeypatch.setattr(run_sanity_pipeline, "_run_stage", lambda step: stages.append(step.name) or codes.get(step.name, 0))
    calls: list[str] = []

    def sealed() -> int:
        calls.append("sealed")
        _bind(log)  # the updater's PASS-model rebind binds the prospective bytes
        return 0

    def failure() -> int:
        calls.append("failure")
        _bind(log)
        return 0

    monkeypatch.setattr(run_sanity_pipeline, "_rebind_sealed_pass_log", sealed)
    monkeypatch.setattr(run_sanity_pipeline, "_rebind_failure_log", failure)
    monkeypatch.delenv("HDE_ISOLATED_RELEASE_BUILD", raising=False)
    return log, calls, stages


def test_canonical_run_after_a_committed_fail_record_binds_the_pass_model_once(tmp_path, monkeypatch):
    log, calls, _ = _canonical_fixture(tmp_path, monkeypatch, _fail_log())
    assert run_sanity_pipeline.run_pipeline(log_path=log) == 0
    assert log.read_bytes() == run_sanity_pipeline_gate._expected_log() == _final_pass_log()
    assert calls == ["sealed"]
    assert run_sanity_pipeline._bound_sanity_sha256() == hashlib.sha256(log.read_bytes()).hexdigest()
    before = _tree_bytes(log.parent)
    assert run_sanity_pipeline.run_pipeline(log_path=log) == 0
    assert calls == ["sealed"]
    assert _tree_bytes(log.parent) == before


def test_steady_state_pass_run_never_rebinds(tmp_path, monkeypatch):
    log, calls, _ = _canonical_fixture(tmp_path, monkeypatch, _final_pass_log())
    before = _tree_bytes(log.parent)
    assert run_sanity_pipeline.run_pipeline(log_path=log) == 0
    assert calls == []
    assert _tree_bytes(log.parent) == before


def test_isolated_release_build_never_takes_the_sealing_rebind(tmp_path, monkeypatch):
    # Stage 11's read-only updater check refuses bytes its proof does not bind.
    log, calls, _ = _canonical_fixture(tmp_path, monkeypatch, _fail_log(), stage_codes={_SEALING_STAGE: 1})
    monkeypatch.setenv("HDE_ISOLATED_RELEASE_BUILD", "1")
    assert run_sanity_pipeline.run_pipeline(log_path=log) == 1
    assert calls == ["failure"]
    lines = log.read_text(encoding="utf-8").splitlines()
    assert lines[-2:] == [f"first_failed_stage:{_SEALING_STAGE}", "summary:FAIL"]


def test_not_admitted_and_external_log_runs_never_take_the_sealing_rebind(tmp_path, monkeypatch):
    log, calls, _ = _canonical_fixture(
        tmp_path, monkeypatch, _fail_log(),
        stage_codes={
            gated: run_sanity_pipeline.RELEASE_NOT_ADMITTED_EXIT_CODE
            for gated in run_sanity_pipeline.RELEASE_ADMISSION_GATED_STAGES
        },
    )
    assert run_sanity_pipeline.run_pipeline(log_path=log) == run_sanity_pipeline.RELEASE_NOT_ADMITTED_EXIT_CODE
    assert calls == []
    # The canonical NOT_ADMITTED run writes the NOT_ADMITTED model, as before this unit.
    assert log.read_bytes() == run_sanity_pipeline_gate._expected_not_admitted_log()
    canonical = log.read_bytes()
    external = tmp_path / "external.log"
    assert run_sanity_pipeline.run_pipeline(log_path=external) == run_sanity_pipeline.RELEASE_NOT_ADMITTED_EXIT_CODE
    assert calls == []
    monkeypatch.setattr(run_sanity_pipeline, "_run_stage", lambda step: 0)
    assert run_sanity_pipeline.run_pipeline(log_path=external) == 0
    assert external.read_bytes() == _final_pass_log()
    assert calls == []
    assert log.read_bytes() == canonical


def test_a_refused_sealing_rebind_leaves_stage_11_to_record_fail(tmp_path, monkeypatch, capsys):
    log, calls, _ = _canonical_fixture(tmp_path, monkeypatch, _fail_log(), stage_codes={_SEALING_STAGE: 1})
    monkeypatch.setattr(run_sanity_pipeline, "_rebind_sealed_pass_log", lambda: calls.append("refused") or 1)
    assert run_sanity_pipeline.run_pipeline(log_path=log) == 1
    assert calls == ["refused", "failure"]
    assert "canonical PASS rebind refused before evidence sealing" in capsys.readouterr().err
    lines = log.read_text(encoding="utf-8").splitlines()
    assert lines[-2:] == [f"first_failed_stage:{_SEALING_STAGE}", "summary:FAIL"]
