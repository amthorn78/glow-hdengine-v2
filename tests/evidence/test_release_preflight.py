"""Owner tests of the release pre-flight (HDE-EPIC044 WU-PR-06; HDE-COAG003.2).

These run no pipeline and no class file: the pipeline's log is rendered by the
pipeline's own renderer and the runners are injected.  The real-process proofs,
one injected defect per class and one clean tree, are in
``tests/evidence/test_release_preflight_defects.py``.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from ci.checks import classify_ci_changes as classifier
from tools.evidence import run_release_preflight as preflight
from tools.evidence import run_sanity_pipeline as pipeline

ROOT = Path(__file__).resolve().parents[2]
CLOSED = dict(pipeline.DETERMINISM_ENV_PINS)


@pytest.fixture(autouse=True)
def _closed_rails(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in CLOSED.items():
        monkeypatch.setenv(key, value)


def _pipeline_log(statuses: dict[str, str], summary: str) -> str:
    """A log rendered by the pipeline's own renderer for the given stage results."""

    results = []
    first = "NONE"
    for name in pipeline.STAGE_NAMES:
        status = statuses.get(name[:2], "OK")
        if status == "NOT_EXECUTED":
            status = f"NOT_EXECUTED_EARLIER_FAILURE:{first}"
        elif status == "FAIL" and first == "NONE":
            first = name
        results.append((name, status))
    return pipeline._render_log(results, first, summary).decode("utf-8")


def _failing_at(number: str) -> dict[str, str]:
    statuses = {}
    failed = False
    for name in pipeline.STAGE_NAMES:
        key = name[:2]
        if failed:
            statuses[key] = "NOT_EXECUTED"
        elif key == number:
            statuses[key] = "FAIL"
            failed = True
    return statuses


def _pipeline_runner(returncode: int, text: str | None, calls: list | None = None):
    def _runner(workdir: Path, env):
        if calls is not None:
            calls.append((workdir, dict(env)))
        return returncode, text

    return _runner


def _test_runner(failing: str | None = None, calls: list | None = None):
    def _runner(path: str, workdir: Path, env) -> str:
        if calls is not None:
            calls.append(path)
        return "FAIL" if path == failing else "PASS"

    return _runner


def _no_tests(path: str, workdir: Path, env) -> str:  # pragma: no cover - asserts it is not called
    raise AssertionError(f"class file run after a pipeline that did not pass: {path}")


def _vector(result: preflight.PreflightResult) -> str:
    letter = {"PASS": "P", "FAIL": "F", "NOT_EXECUTED": "N", "NOT_ADMITTED": "A"}
    return " ".join(letter[result.classes[cls.number]] for cls in preflight.CLASSES)


def _passing_result() -> preflight.PreflightResult:
    return preflight.run_preflight(
        CLOSED,
        pipeline_runner=_pipeline_runner(0, _pipeline_log({}, "PASS")),
        test_runner=_test_runner(),
    )


def test_class_map_is_r11s_seven_classes_with_existing_checks() -> None:
    assert [(cls.number, cls.key) for cls in preflight.CLASSES] == [
        (1, "cli_reader_parity"),
        (2, "canonical_bytes"),
        (3, "index_mirror_staleness"),
        (4, "etag_a7"),
        (5, "rails_posture"),
        (6, "env_pins"),
        (7, "rate_limit_429"),
    ]
    assert [cls.number for cls in preflight.CLASSES if cls.entry] == [6]
    assert {cls.number: cls.stages for cls in preflight.CLASSES} == {
        1: ("04",), 2: ("03",), 3: ("11", "13"), 4: ("05",), 5: ("06",), 6: ("01",), 7: ("06",),
    }
    for cls in preflight.CLASSES:
        assert all(number in preflight.STAGE_BY_NUMBER for number in cls.stages)
    assert len(preflight.TEST_FILES) == len(set(preflight.TEST_FILES)) == 16
    registered = classifier._registered_owner_test_paths()
    for path in preflight.TEST_FILES:
        assert (ROOT / path).is_file(), path
        assert path in registered, path
    # The carried test-order defect: the rails integration file is in no class.
    assert "tests/evidence/test_rails_ci_workflow_integration.py" not in preflight.TEST_FILES


def test_tracked_log_is_the_rendered_pass_model_and_carries_no_run_specific_value() -> None:
    result = _passing_result()
    assert result.summary == "PASS"
    data = preflight.render(result)
    assert preflight.DRYRUN_LOG.read_bytes() == data
    text = data.decode("ascii")
    assert text.endswith("\n") and not text.endswith("\n\n")
    assert len(text.splitlines()) == 49
    assert f"pipeline_identity:{pipeline.PIPELINE_ID}\n" in text
    assert re.search(r"[0-9a-f]{40}", text) is None
    assert re.search(r"(^|[\s=:,])/", text, re.MULTILINE) is None
    assert re.search(r"\d{4}-\d{2}-\d{2}|\d{1,2}:\d{2}", text) is None
    assert str(ROOT) not in text


def test_a_pipeline_failure_runs_no_class_file_and_marks_both_classes_of_stage_06() -> None:
    result = preflight.run_preflight(
        CLOSED,
        pipeline_runner=_pipeline_runner(2, _pipeline_log(_failing_at("06"), "FAIL")),
        test_runner=_no_tests,
    )
    assert result.stages["06"] == "FAIL"
    assert result.stages["07"] == "NOT_EXECUTED"
    assert _vector(result) == "N N N N F P F"
    assert result.first_failure == "stage 06"
    assert result.first_failed_class == "5 rails_posture"
    assert result.summary == "FAIL"
    assert preflight.exit_code(result.summary) == 1


def test_not_admitted_is_never_a_pass_and_keeps_exit_3() -> None:
    statuses = {"04": "NOT_ADMITTED", "05": "NOT_ADMITTED", "06": "NOT_ADMITTED"}
    result = preflight.run_preflight(
        CLOSED,
        pipeline_runner=_pipeline_runner(3, _pipeline_log(statuses, "NOT_ADMITTED")),
        test_runner=_no_tests,
    )
    assert result.pipeline == "NOT_ADMITTED"
    assert _vector(result) == "A N P A A P A"
    assert result.first_failure == "stage 04"
    assert result.first_failed_class == "1 cli_reader_parity"
    assert result.summary == "NOT_ADMITTED"
    assert preflight.exit_code(result.summary) == 3


def test_the_first_failing_class_file_stops_the_run() -> None:
    calls: list[str] = []
    failing = "tests/compliance/test_reader_etag_and_conditional.py"
    result = preflight.run_preflight(
        CLOSED,
        pipeline_runner=_pipeline_runner(0, _pipeline_log({}, "PASS")),
        test_runner=_test_runner(failing, calls),
    )
    assert calls == list(preflight.TEST_FILES[: preflight.TEST_FILES.index(failing) + 1])
    assert result.tests["tests/compliance/test_reader_etag_compression_invariance.py"] == "NOT_EXECUTED"
    assert _vector(result) == "P P P F P P N"
    assert result.first_failure == f"test {failing}"
    assert result.first_failed_class == "4 etag_a7"
    assert result.summary == "FAIL"


def test_every_class_file_runs_once_in_class_order_on_a_pass() -> None:
    calls: list[str] = []
    result = preflight.run_preflight(
        CLOSED,
        pipeline_runner=_pipeline_runner(0, _pipeline_log({}, "PASS")),
        test_runner=_test_runner(None, calls),
    )
    assert calls == list(preflight.TEST_FILES)
    assert _vector(result) == "P P P P P P P"
    assert (result.first_failure, result.first_failed_class, result.summary) == ("NONE", "NONE", "PASS")


@pytest.mark.parametrize(
    ("returncode", "text"),
    [
        (1, None),
        (0, _pipeline_log({}, "PASS")[:-1]),
        (0, _pipeline_log({}, "PASS").replace("check 15 Final-LF validation:OK\n", "")),
        (0, _pipeline_log({}, "PASS").replace(f"pipeline_identity:{pipeline.PIPELINE_ID}\n", "")),
        (1, _pipeline_log({}, "PASS")),
        (0, _pipeline_log(_failing_at("03"), "FAIL")),
        (3, _pipeline_log(_failing_at("03"), "FAIL")),
        (2, _pipeline_log({}, "NOT_ADMITTED")),
    ],
    ids=["missing", "no-final-lf", "stage-missing", "identity-missing", "pass-exit-1",
         "fail-exit-0", "fail-exit-3", "not-admitted-without-stage"],
)
def test_an_unreadable_or_inconsistent_pipeline_log_is_a_failure(returncode: int, text: str | None) -> None:
    result = preflight.run_preflight(
        CLOSED, pipeline_runner=_pipeline_runner(returncode, text), test_runner=_no_tests
    )
    assert result.pipeline == "FAIL"
    assert set(result.stages.values()) == {"NOT_EXECUTED"}
    assert result.first_failure == "sanity_pipeline"
    assert _vector(result) == "N N N N N N N"
    assert result.summary == "FAIL"


def test_a_missing_env_pin_fails_class_6_at_entry_and_runs_nothing() -> None:
    environ = {key: value for key, value in CLOSED.items() if key != "TZ"}
    calls: list = []
    result = preflight.run_preflight(
        environ, pipeline_runner=_pipeline_runner(0, _pipeline_log({}, "PASS"), calls), test_runner=_no_tests
    )
    assert calls == []
    assert result.entry == "FAIL"
    assert _vector(result) == "N N N N N F N"
    assert result.first_failure == "entry_environment"
    assert result.first_failed_class == "6 env_pins"
    assert preflight.render(result).decode("ascii").splitlines()[6] == "entry_environment:FAIL"


def test_children_resolve_this_tree_first_and_write_outside_it(monkeypatch: pytest.MonkeyPatch) -> None:
    env = preflight.child_env({"PYTHONPATH": "/elsewhere", **CLOSED})
    assert env["PYTHONPATH"] == str(preflight.ROOT) + os.pathsep + "/elsewhere"
    assert preflight.child_env(CLOSED)["PYTHONPATH"] == str(preflight.ROOT)

    seen: list = []

    def _fake_run(args, **kwargs):
        seen.append((list(args), kwargs))
        return subprocess.CompletedProcess(args=args, returncode=5, stdout="", stderr="")

    monkeypatch.setattr(preflight.subprocess, "run", _fake_run)
    calls: list = []
    preflight.run_preflight(CLOSED, pipeline_runner=_pipeline_runner(0, _pipeline_log({}, "PASS"), calls))
    workdir = calls[0][0]
    assert not workdir.is_relative_to(preflight.ROOT)
    args, kwargs = seen[0]
    assert args[:6] == [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    assert args[6].startswith(f"--junitxml={workdir}/") and args[7:] == ["--", preflight.TEST_FILES[0]]
    assert kwargs["cwd"] == preflight.ROOT
    assert kwargs["env"]["PYTHONPATH"].split(os.pathsep)[0] == str(preflight.ROOT)
    assert len(seen) == 1  # the failing (exit 5) first file stops the run


def _pytest_report(tmp_path: Path, body: str) -> tuple[int, Path]:
    module = tmp_path / "test_probe.py"
    module.write_text(body, encoding="utf-8")
    report = tmp_path / "report.xml"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}", "--", str(module)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    return proc.returncode, report


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("def test_a():\n    pass\n", "PASS"),
        ("import pytest\n\ndef test_a():\n    pass\n\n@pytest.mark.skip\ndef test_b():\n    pass\n", "PASS"),
        ("import pytest\n\n@pytest.mark.skip\ndef test_a():\n    pass\n", "FAIL"),
        ("def test_a():\n    assert False\n", "FAIL"),
        ("x = 1\n", "FAIL"),
    ],
    ids=["passed", "passed-with-skip", "skipped-only", "failed", "none-collected"],
)
def test_a_class_file_passes_only_on_a_passed_test(tmp_path: Path, body: str, expected: str) -> None:
    returncode, report = _pytest_report(tmp_path, body)
    assert preflight.judge_test_file(returncode, report) == expected


def test_an_unreadable_report_is_a_failure(tmp_path: Path) -> None:
    assert preflight.judge_test_file(0, tmp_path / "absent.xml") == "FAIL"
    (tmp_path / "bad.xml").write_text("<testsuites", encoding="utf-8")
    assert preflight.judge_test_file(0, tmp_path / "bad.xml") == "FAIL"


def _refuse_run(*args, **kwargs):  # pragma: no cover - asserts it is not called
    raise AssertionError("pre-flight ran after a refused --log-path")


@pytest.mark.parametrize("case", ["in-repository", "symlink-component", "missing-parent", "directory"])
def test_a_refused_log_path_exits_2_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    monkeypatch.setattr(preflight, "run_preflight", _refuse_run)
    if case == "in-repository":
        target, code = preflight.ROOT / "release_dryrun.log", "IN_REPOSITORY"
    elif case == "symlink-component":
        (tmp_path / "real").mkdir()
        (tmp_path / "link").symlink_to(tmp_path / "real", target_is_directory=True)
        target, code = tmp_path / "link" / "out.log", "SYMLINK_COMPONENT"
    elif case == "missing-parent":
        target, code = tmp_path / "absent" / "out.log", "PARENT_MISSING"
    else:
        (tmp_path / "dir").mkdir()
        target, code = tmp_path / "dir", "NOT_REGULAR_FILE"
    assert preflight.main(["--log-path", str(target)]) == 2
    assert capsys.readouterr().err.strip() == f"RELEASE_DRYRUN_LOG_PATH_REFUSED:{code}"
    assert not (preflight.ROOT / "release_dryrun.log").exists()
    assert not (tmp_path / "real" / "out.log").exists()


def _fixed(result: preflight.PreflightResult):
    def _run(*args, **kwargs):
        return result

    return _run


def _failing_result() -> preflight.PreflightResult:
    return preflight.run_preflight(
        CLOSED,
        pipeline_runner=_pipeline_runner(1, _pipeline_log(_failing_at("11"), "FAIL")),
        test_runner=_no_tests,
    )


def test_modes_check_write_and_log_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tracked = tmp_path / "tracked" / "release_dryrun.log"
    monkeypatch.setattr(preflight, "DRYRUN_LOG", tracked)
    passing = _passing_result()
    failing = _failing_result()
    data = preflight.render(passing)

    # --write refuses a run that did not pass and writes nothing.
    monkeypatch.setattr(preflight, "run_preflight", _fixed(failing))
    assert preflight.main(["--write"]) == 1
    assert "RELEASE_DRYRUN_WRITE_REFUSED:FAIL" in capsys.readouterr().err
    assert not tracked.exists()

    # --write on PASS writes exactly the rendered bytes.
    monkeypatch.setattr(preflight, "run_preflight", _fixed(passing))
    assert preflight.main(["--write"]) == 0
    assert tracked.read_bytes() == data

    # --check with equal bytes, and the external copy.
    out = tmp_path / "out.log"
    assert preflight.main(["--check", "--log-path", str(out)]) == 0
    assert "RELEASE_DRYRUN_LOG:OK" in capsys.readouterr().out
    assert out.read_bytes() == data

    # --check with different bytes is stale and leaves the tracked file alone.
    tracked.write_bytes(data.replace(b"summary:PASS", b"summary:PASS ", 1))
    before = tracked.read_bytes()
    assert preflight.main(["--check"]) == 1
    assert "RELEASE_DRYRUN_LOG:STALE" in capsys.readouterr().err
    assert tracked.read_bytes() == before

    # A failing run under --check exits with its own code and names its first failure.
    monkeypatch.setattr(preflight, "run_preflight", _fixed(failing))
    assert preflight.main(["--check"]) == 1
    assert "RELEASE_PREFLIGHT:FAIL:stage 11" in capsys.readouterr().err
    assert tracked.read_bytes() == before
