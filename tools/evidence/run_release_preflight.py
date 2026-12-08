#!/usr/bin/env python3
"""Release pre-flight: every failure class of HDE-COAG003.2, on the exact candidate.

HDE-EPIC044 WU-PR-06 (Specification R-11, AC-11).  One unconditional run, on
the tree this file sits in, of:

* the existing release-sanity pipeline, once, through its own command line,
  with its log written outside the repository; its stage results are read from
  that log, never from its exit status (a failing stage exits with its own
  command's code, which can equal the pipeline's refused-path code);
* the existing tests of each failure class, by name, one process per file,
  only after the pipeline passes, stopping at the first failing file.

It adds orchestration, a closed per-class result and the dry-run log writer.
It decides nothing an existing check decides, and it changes no stage, log
model, exit code, gate or test.  The SDK to Reader gate is not a class here: no
SDK exists (Specification TI-22).

Results.  Stage: OK, FAIL, NOT_ADMITTED, NOT_EXECUTED (the pipeline's).  Test
file: PASS only when pytest exits 0, its JUnit report is readable, at least one
test passed and none failed or errored; a file whose tests all skipped is FAIL.
Class: FAIL over NOT_ADMITTED over NOT_EXECUTED over PASS.  NOT_ADMITTED and
NOT_EXECUTED are never a pass.

Exit status: 0 PASS; 1 FAIL (also a stale tracked log under --check and a
refused --write); 2 a refused --log-path or a usage error; 3 NOT_ADMITTED, as
the pipeline defines it.

Modes: no mode prints the log; --log-path also writes it to a file outside the
repository; --check compares it with the tracked log and writes nothing inside
the repository; --write writes the tracked log, on PASS only.  The tracked log
is indexed only by tools/evidence/update_evidence_index.py.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.runtime.determinism_env import (  # noqa: E402
    DETERMINISM_ENV_PINS,
    DeterminismEnvError,
    ensure_determinism_env,
)
from tools.evidence.run_sanity_pipeline import (  # noqa: E402
    NOT_ADMITTED_STATUS,
    PIPELINE_ID,
    RELEASE_NOT_ADMITTED_EXIT_CODE,
    STAGE_NAMES,
    LogPathRefused as _PipelineLogPathRefused,
    _refuse_symlink_on_path,
)

PREFLIGHT_ID = "hde-release-preflight-v1"
DRYRUN_LOG = ROOT / "audit/gates/ops/release_dryrun.log"

PIPELINE_COMMAND_TEXT = (
    "python -m tools.evidence.run_sanity_pipeline "
    "--log-path <temporary file outside the repository>"
)
TEST_COMMAND_TEXT = (
    "python -m pytest -q -p no:cacheprovider "
    "--junitxml=<temporary file outside the repository> -- <test file>"
)

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_NOT_ADMITTED = RELEASE_NOT_ADMITTED_EXIT_CODE

LOG_PATH_REFUSED_PREFIX = "RELEASE_DRYRUN_LOG_PATH_REFUSED"

PASS = "PASS"
FAIL = "FAIL"
OK = "OK"
NOT_EXECUTED = "NOT_EXECUTED"
NOT_ADMITTED = NOT_ADMITTED_STATUS


@dataclass(frozen=True)
class FailureClass:
    number: int
    key: str
    stages: tuple[str, ...]
    tests: tuple[str, ...]
    entry: bool = False


# R-11's classes in its order (instruction reading R-1).  Stages are the
# two-digit numbers of the pipeline's STAGE_NAMES; stage 06 runs the rails
# jobs, whose rails_open_conformance job runs tests/bodygraph/test_vendor_client.py,
# so it is shared by classes 5 and 7.
CLASSES: tuple[FailureClass, ...] = (
    FailureClass(
        1,
        "cli_reader_parity",
        ("04",),
        (
            "tests/cli/test_showcompat_parity_and_identity.py",
            "tests/adapter/test_compat_http_parity.py",
            "tests/http/test_compat_endpoint_contract.py",
            "tests/cli/test_errors_parity.py",
            "tests/hdctl/test_cli_showcompat_parity.py",
            "tests/qa/test_cli_admin_parity.py",
        ),
    ),
    FailureClass(
        2,
        "canonical_bytes",
        ("03",),
        (
            "tests/cli/test_cli_canonical_bytes.py",
            "tests/infra/test_sercanon_bytes.py",
            "tests/invariance/test_bytes_identity.py",
        ),
    ),
    FailureClass(3, "index_mirror_staleness", ("11", "13"), ()),
    FailureClass(
        4,
        "etag_a7",
        ("05",),
        (
            "tests/http/test_reader_a7_transport.py",
            "tests/transport/test_a7_transport_proofs.py",
            "tests/transport/test_writers_errors_headers.py",
            "tests/compliance/test_reader_etag_and_conditional.py",
            "tests/compliance/test_reader_etag_compression_invariance.py",
        ),
    ),
    FailureClass(5, "rails_posture", ("06",), ()),
    FailureClass(6, "env_pins", ("01",), (), entry=True),
    FailureClass(
        7,
        "rate_limit_429",
        ("06",),
        (
            "tests/bodygraph/test_vendor_client.py",
            "tests/provider/test_hdapi_error_mapping.py",
        ),
    ),
)

STAGE_BY_NUMBER: dict[str, str] = {name[:2]: name for name in STAGE_NAMES}
TEST_FILES: tuple[str, ...] = tuple(path for cls in CLASSES for path in cls.tests)


class LogPathRefused(ValueError):
    """A ``--log-path`` target this tool refuses; ``code`` is a closed token."""

    def __init__(self, code: str) -> None:
        super().__init__(f"{LOG_PATH_REFUSED_PREFIX}:{code}")
        self.code = code


@dataclass
class PreflightResult:
    entry: str = OK
    stages: dict[str, str] = field(default_factory=lambda: {n: NOT_EXECUTED for n in STAGE_BY_NUMBER})
    pipeline: str = NOT_EXECUTED
    tests: dict[str, str] = field(default_factory=lambda: {p: NOT_EXECUTED for p in TEST_FILES})
    first_failure: str = "NONE"
    classes: dict[int, str] = field(default_factory=dict)
    first_failed_class: str = "NONE"
    summary: str = FAIL


def child_env(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment of every child: this tree first on ``PYTHONPATH``."""

    env = dict(os.environ if environ is None else environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(ROOT) if not existing else str(ROOT) + os.pathsep + existing
    return env


def parse_pipeline_log(text: str | None, returncode: int) -> tuple[dict[str, str], str] | None:
    """Stage statuses and summary from the pipeline's own log, or ``None``.

    ``None`` when the log is missing, incomplete or out of order, or when its
    summary disagrees with the pipeline's exit status (0 with PASS, 3 with
    NOT_ADMITTED, any other non-zero with FAIL).
    """

    if text is None or not text.endswith("\n"):
        return None
    statuses: dict[str, str] = {}
    order: list[str] = []
    summary: str | None = None
    identity_seen = False
    for line in text[:-1].split("\n"):
        if line.startswith("check "):
            name, sep, status = line[len("check "):].rpartition(":")
            if not sep or name in statuses or status not in (OK, FAIL, NOT_ADMITTED):
                return None
            statuses[name] = status
            order.append(name)
        elif line.startswith("not_executed "):
            name, sep, rest = line[len("not_executed "):].partition(":")
            if not sep or statuses.get(name) != FAIL or not rest.startswith("earlier_mandatory_failure="):
                return None
            statuses[name] = NOT_EXECUTED
        elif line.startswith("summary:"):
            if summary is not None:
                return None
            summary = line[len("summary:"):]
        elif line == f"pipeline_identity:{PIPELINE_ID}":
            identity_seen = True
    if not identity_seen or tuple(order) != STAGE_NAMES:
        return None
    values = list(statuses.values())
    if summary == PASS:
        consistent = returncode == 0 and all(value == OK for value in values)
    elif summary == NOT_ADMITTED:
        consistent = (
            returncode == RELEASE_NOT_ADMITTED_EXIT_CODE
            and NOT_ADMITTED in values
            and FAIL not in values
            and NOT_EXECUTED not in values
        )
    elif summary == FAIL:
        consistent = returncode not in (0, RELEASE_NOT_ADMITTED_EXIT_CODE) and FAIL in values
    else:
        return None
    if not consistent:
        return None
    return {name[:2]: statuses[name] for name in STAGE_NAMES}, summary


def judge_test_file(returncode: int, report: Path) -> str:
    """PASS only for exit 0 with at least one passed test and none failed or errored."""

    if returncode != 0:
        return FAIL
    try:
        root = ET.parse(report).getroot()
    except (OSError, ET.ParseError):
        return FAIL
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    if not suites:
        return FAIL
    try:
        total = sum(int(suite.get("tests", "0")) for suite in suites)
        failed = sum(int(suite.get("failures", "0")) + int(suite.get("errors", "0")) for suite in suites)
        skipped = sum(int(suite.get("skipped", "0")) for suite in suites)
    except ValueError:
        return FAIL
    return PASS if failed == 0 and total - skipped >= 1 else FAIL


def _run_pipeline(workdir: Path, env: Mapping[str, str]) -> tuple[int, str | None]:
    log = workdir / "sanity_pipeline.log"
    proc = subprocess.run(
        [sys.executable, "-m", "tools.evidence.run_sanity_pipeline", "--log-path", str(log)],
        cwd=ROOT,
        env=dict(env),
        capture_output=True,
        text=True,
    )
    if proc.returncode:
        sys.stderr.write(proc.stderr)
    try:
        text = log.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        text = None
    return proc.returncode, text


def _run_test_file(path: str, workdir: Path, env: Mapping[str, str]) -> str:
    report = workdir / ("junit-" + path.replace("/", "_") + ".xml")
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}", "--", path],
        cwd=ROOT,
        env=dict(env),
        capture_output=True,
        text=True,
    )
    status = judge_test_file(proc.returncode, report)
    if status != PASS:
        sys.stderr.write(f"release pre-flight: {path} exited {proc.returncode}\n")
        sys.stderr.write(proc.stdout[-8000:])
        sys.stderr.write(proc.stderr[-4000:])
    return status


def _class_result(cls: FailureClass, result: PreflightResult) -> str:
    checks: list[str] = []
    if cls.entry:
        checks.append(PASS if result.entry == OK else FAIL)
    checks.extend(PASS if result.stages[number] == OK else result.stages[number] for number in cls.stages)
    checks.extend(result.tests[path] for path in cls.tests)
    for outcome in (FAIL, NOT_ADMITTED, NOT_EXECUTED):
        if outcome in checks:
            return outcome
    return PASS


def run_preflight(
    environ: Mapping[str, str] | None = None,
    *,
    pipeline_runner: Callable[[Path, Mapping[str, str]], tuple[int, str | None]] = _run_pipeline,
    test_runner: Callable[[str, Path, Mapping[str, str]], str] = _run_test_file,
) -> PreflightResult:
    source = dict(os.environ if environ is None else environ)
    result = PreflightResult()
    try:
        ensure_determinism_env(dict(source))
    except DeterminismEnvError as exc:
        print(f"release pre-flight: {exc}", file=sys.stderr)
        result.entry = FAIL
        result.first_failure = "entry_environment"
    if result.entry == OK:
        env = child_env(source)
        with tempfile.TemporaryDirectory(prefix="hde-release-preflight-") as raw:
            workdir = Path(raw).resolve()
            returncode, text = pipeline_runner(workdir, env)
            parsed = parse_pipeline_log(text, returncode)
            if parsed is None:
                result.pipeline = FAIL
                result.first_failure = "sanity_pipeline"
            else:
                result.stages, result.pipeline = parsed
                for wanted in (FAIL, NOT_ADMITTED):
                    first = next((n for n in STAGE_BY_NUMBER if result.stages[n] == wanted), None)
                    if result.pipeline != PASS and first is not None:
                        result.first_failure = f"stage {first}"
                        break
            if result.pipeline == PASS:
                for path in TEST_FILES:
                    status = test_runner(path, workdir, env)
                    result.tests[path] = status
                    if status != PASS:
                        result.first_failure = f"test {path}"
                        break
    result.classes = {cls.number: _class_result(cls, result) for cls in CLASSES}
    for wanted in (FAIL, NOT_ADMITTED):
        cls = next((c for c in CLASSES if result.classes[c.number] == wanted), None)
        if cls is not None:
            result.first_failed_class = f"{cls.number} {cls.key}"
            break
    if result.entry != OK or result.pipeline == FAIL:
        result.summary = FAIL
    elif result.pipeline == NOT_ADMITTED:
        result.summary = NOT_ADMITTED
    else:
        result.summary = PASS if all(status == PASS for status in result.tests.values()) else FAIL
    return result


def render(result: PreflightResult) -> bytes:
    lines = [
        "run:release-preflight",
        f"preflight_identity:{PREFLIGHT_ID}",
        f"pipeline_identity:{PIPELINE_ID}",
        "env:" + ",".join(f"{key}={DETERMINISM_ENV_PINS[key]}" for key in sorted(DETERMINISM_ENV_PINS)),
        f"pipeline_command:{PIPELINE_COMMAND_TEXT}",
        f"test_command:{TEST_COMMAND_TEXT}",
        f"entry_environment:{result.entry}",
    ]
    lines.extend(f"stage {name}:{result.stages[name[:2]]}" for name in STAGE_NAMES)
    lines.append(f"sanity_pipeline:{result.pipeline}")
    lines.extend(f"test {path}:{result.tests[path]}" for path in TEST_FILES)
    for cls in CLASSES:
        entry = " entry=environment" if cls.entry else ""
        tests = ",".join(cls.tests) or "none"
        lines.append(
            f"class {cls.number} {cls.key}:{result.classes[cls.number]}{entry} "
            f"stages={','.join(cls.stages)} tests={tests}"
        )
    lines.extend(
        (
            f"first_failure:{result.first_failure}",
            f"first_failed_class:{result.first_failed_class}",
            f"summary:{result.summary}",
        )
    )
    return ("\n".join(lines) + "\n").encode("ascii")


def exit_code(summary: str) -> int:
    return {PASS: EXIT_PASS, NOT_ADMITTED: EXIT_NOT_ADMITTED}.get(summary, EXIT_FAIL)


def validate_log_path(log_path: Path) -> Path:
    """Accept only a regular or absent file outside the repository, reached without symlinks."""

    candidate = log_path if log_path.is_absolute() else Path.cwd() / log_path
    try:
        _refuse_symlink_on_path(candidate)
        target = Path(os.path.normpath(candidate))
        _refuse_symlink_on_path(target)
    except _PipelineLogPathRefused as exc:
        raise LogPathRefused(exc.code) from exc
    if target == ROOT or target.is_relative_to(ROOT):
        raise LogPathRefused("IN_REPOSITORY")
    if not target.parent.is_dir():
        raise LogPathRefused("PARENT_MISSING")
    if target.exists() and not target.is_file():
        raise LogPathRefused("NOT_REGULAR_FILE")
    return target


def _write_external(path: Path, data: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
    with os.fdopen(os.open(path, flags, 0o644), "wb") as handle:
        handle.write(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="compare with the tracked log; write nothing in the repository")
    mode.add_argument("--write", action="store_true", help="write the tracked log, on PASS only")
    parser.add_argument("--log-path", type=Path, help="also write the log to this file outside the repository")
    args = parser.parse_args(argv)
    if args.write and args.log_path is not None:
        parser.error("--log-path is not used with --write")
    target = None
    if args.log_path is not None:
        try:
            target = validate_log_path(args.log_path)
        except LogPathRefused as exc:
            print(str(exc), file=sys.stderr)
            return EXIT_USAGE

    result = run_preflight()
    data = render(result)
    sys.stdout.buffer.write(data)
    sys.stdout.flush()
    if target is not None:
        _write_external(target, data)
    code = exit_code(result.summary)
    if result.summary != PASS:
        print(f"RELEASE_PREFLIGHT:{result.summary}:{result.first_failure}", file=sys.stderr)

    if args.check:
        if code != EXIT_PASS:
            return code
        try:
            tracked = DRYRUN_LOG.read_bytes()
        except OSError:
            tracked = None
        if tracked != data:
            print("RELEASE_DRYRUN_LOG:STALE", file=sys.stderr)
            return EXIT_FAIL
        print("RELEASE_DRYRUN_LOG:OK")
        return EXIT_PASS
    if args.write:
        if code != EXIT_PASS:
            print(f"RELEASE_DRYRUN_WRITE_REFUSED:{result.summary}", file=sys.stderr)
            return code
        DRYRUN_LOG.parent.mkdir(parents=True, exist_ok=True)
        DRYRUN_LOG.write_bytes(data)
        print("RELEASE_DRYRUN_LOG:WRITTEN")
        return EXIT_PASS
    return code


if __name__ == "__main__":
    raise SystemExit(main())
