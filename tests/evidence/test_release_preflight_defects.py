"""Injected-defect proofs of the release pre-flight (HDE-EPIC044 WU-PR-06; AC-11).

Each test copies the tracked tree with the release attestation builder's own
exact-source helpers, applies one realistic defect to one tracked non-member
file of the kind its class exists to catch, commits the copy into a scratch
repository, runs the copy's pre-flight on it, and asserts every class result,
the first failure and the first failed class.  The clean-tree test runs the
check mode.  The real checkout is never modified.

These run the real pipeline and class files: about six minutes on four CPUs.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

import pytest

from engine.runtime.determinism_env import DETERMINISM_ENV_PINS
from tools.evidence import build_release_attestation as attestation

ROOT = Path(__file__).resolve().parents[2]
TOOL = "tools/evidence/run_release_preflight.py"
DRYRUN_LOG = "audit/gates/ops/release_dryrun.log"


def _replace_once(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_bytes().decode("utf-8")
    if text.count(old) != 1:
        raise AssertionError(f"DEFECT_ANCHOR_NOT_UNIQUE:{rel}")
    path.write_bytes(text.replace(old, new).encode("utf-8"))


def _d1_compat_body_drift(root: Path) -> None:
    # The production app factory re-serializes every successful compat JSON body
    # with json.dumps' default separators: the served bytes drift from the CLI's.
    _replace_once(root, "adapter/factory.py",
                  "from flask import Flask, Response, request as _req\n",
                  "import json\nfrom flask import Flask, Response, request as _req\n")
    _replace_once(root, "adapter/factory.py",
                  '        if resp.headers.get("ETag") and _req.path.startswith("/internal/"):',
                  '        if is_compat_request_path(_req.path) and resp.status_code == 200 and resp.mimetype == "application/json":\n'
                  '            resp.set_data(json.dumps(json.loads(resp.get_data())).encode("utf-8") + b"\\n")\n'
                  '        if resp.headers.get("ETag") and _req.path.startswith("/internal/"):')


def _d2_noncanonical_artifact(root: Path) -> None:
    path = root / "artifacts/cli/out.json"
    original = path.read_bytes()
    rewritten = (json.dumps(json.loads(original), sort_keys=True, indent=1) + "\n").encode("utf-8")
    assert rewritten != original
    path.write_bytes(rewritten)


def _d3_index_without_mirror(root: Path) -> None:
    path = root / "docs/evidence/INDEX.json"
    text = path.read_bytes().decode("utf-8")
    match = re.search(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text)
    assert match is not None
    digest = match.group(0)
    changed = ("1" if digest[0] == "0" else "0") + digest[1:]
    path.write_bytes((text[: match.start()] + changed + text[match.end():]).encode("utf-8"))


def _d4_wsgi_drops_etag(root: Path) -> None:
    _replace_once(root, "adapter/wsgi.py",
                  '        resp.headers.setdefault("X-Content-Type-Options", "nosniff")\n',
                  '        resp.headers.setdefault("X-Content-Type-Options", "nosniff")\n'
                  '        resp.headers.pop("ETag", None)\n')


def _d5_rails_value(root: Path) -> None:
    _replace_once(root, "ci/jobs/rails_closed_refusal.yml", '  SAFE_MODE: "1"\n', '  SAFE_MODE: "0"\n')


def _d6_env_pin_removed(root: Path) -> None:
    _replace_once(root, "engine/runtime/determinism_env.py", '    "TZ": "UTC",\n', "")


def _d7_429_unmapped(root: Path) -> None:
    _replace_once(root, "engine/providers/vendor_http_hdapi.py",
                  '    elif status == 429:\n        code, msg = "PROVIDER_RATE_LIMITED", "rate limited"\n', "")


# (id, defect, exit, classes 1 to 7, first_failure, first_failed_class); P PASS, F FAIL, N NOT_EXECUTED.
CASES: list[tuple[str, Callable[[Path], None] | None, int, str, str, str]] = [
    ("clean", None, 0, "P P P P P P P", "NONE", "NONE"),
    ("d1-class-1", _d1_compat_body_drift, 1, "F N P N P P N",
     "test tests/adapter/test_compat_http_parity.py", "1 cli_reader_parity"),
    ("d2-class-2", _d2_noncanonical_artifact, 1, "N F N N N P N", "stage 03", "2 canonical_bytes"),
    ("d3-class-3", _d3_index_without_mirror, 1, "N N F N P P N", "stage 11", "3 index_mirror_staleness"),
    ("d4-class-4", _d4_wsgi_drops_etag, 1, "P P P F P P N",
     "test tests/compliance/test_reader_etag_and_conditional.py", "4 etag_a7"),
    ("d5-class-5", _d5_rails_value, 1, "N N N N F P F", "stage 06", "5 rails_posture"),
    ("d6-class-6", _d6_env_pin_removed, 1, "N N N N N F N", "stage 01", "6 env_pins"),
    ("d7-class-7", _d7_429_unmapped, 1, "P P P P P P F",
     "test tests/provider/test_hdapi_error_mapping.py", "7 rate_limit_429"),
]


def _git_status(root: Path) -> str:
    return subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=root, check=True, capture_output=True, text=True,
    ).stdout


@pytest.mark.parametrize(
    ("defect", "expected_exit", "vector", "first_failure", "first_failed_class"),
    [case[1:] for case in CASES],
    ids=[case[0] for case in CASES],
)
def test_the_preflight_names_the_injected_defects_class(
    tmp_path: Path,
    defect: Callable[[Path], None] | None,
    expected_exit: int,
    vector: str,
    first_failure: str,
    first_failed_class: str,
) -> None:
    paths = attestation._tracked_paths(ROOT)
    source_snapshot = attestation._snapshot(ROOT, paths)
    copy = tmp_path / "tree"
    copy.mkdir()
    attestation._copy_tracked_source(ROOT, copy, paths)
    attestation._require_exact_source_copy(copy, paths, source_snapshot)
    if defect is not None:
        defect(copy)
    attestation._initialize_scratch_git(copy)

    env = dict(os.environ)
    env.update(DETERMINISM_ENV_PINS)
    env["PYTHONPATH"] = str(copy)
    out = tmp_path / "release_dryrun.log"
    args = [sys.executable, str(copy / TOOL), "--log-path", str(out)]
    if defect is None:
        args.append("--check")
    proc = subprocess.run(args, cwd=copy, env=env, capture_output=True, text=True)

    lines = out.read_text(encoding="ascii").splitlines()
    classes = {}
    for line in lines:
        match = re.fullmatch(r"class (\d) [a-z0-9_]+:([A-Z_]+)( entry=environment)? stages=\S+ tests=\S+", line)
        if match:
            classes[int(match.group(1))] = match.group(2)
    letters = {"PASS": "P", "FAIL": "F", "NOT_EXECUTED": "N", "NOT_ADMITTED": "A"}
    observed = " ".join(letters[classes[number]] for number in range(1, 8))
    assert (proc.returncode, observed) == (expected_exit, vector), proc.stderr[-4000:]
    assert f"first_failure:{first_failure}" in lines
    assert f"first_failed_class:{first_failed_class}" in lines
    if defect is None:
        assert "RELEASE_DRYRUN_LOG:OK" in proc.stdout
        assert out.read_bytes() == (copy / DRYRUN_LOG).read_bytes() == (ROOT / DRYRUN_LOG).read_bytes()
    # The tool wrote nothing in the copy, and the real checkout is unchanged.
    assert _git_status(copy) == ""
    assert attestation._snapshot(ROOT, paths) == source_snapshot
