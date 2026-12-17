"""HDE-CRD-0005 WU-PR-05 (Specification S12; Audit EC-10; Plan IF-8): the production
request line reaches the process's standard output, through the output destination.

A child process starts the production factory, ``adapter.factory:create_app()``, under
closed rails in the deployed ``prod`` mode, with a controlled environment from
tests/support/deployed_env.py, and serves one ordinary request and one failed request
through the factory's test client. The parent captures the child's file descriptors 1
and 2 separately, through pipes, never through pytest's stream substitution.

Limits: the hosting platform's classification of the two streams is a stated
precondition pinned in the PR result and observed by WU-OPS-02; this test does not
emulate it. Gunicorn's own lifecycle lines are not the request line and are not read.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from adapter.logging_filter import LABELLED_LINE_KEYS, REQUEST_LINE_KEYS
from tests.support.deployed_env import deployed_environ

ROOT = Path(__file__).resolve().parents[2]
LINE_KEY_SETS = (REQUEST_LINE_KEYS, LABELLED_LINE_KEYS)
WARNING_TEXT = "hde-crd-0005-wu-pr-05-warning-record"
CHILD = f"""
import logging
from adapter.factory import create_app
client = create_app().test_client()
assert client.get("/internal/version").status_code == 200
assert client.get("/no-such-route").status_code == 404
logging.getLogger("engine.app").warning({WARNING_TEXT!r})
"""


def _request_lines(text: str) -> list[dict]:
    lines = []
    for line in text.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and set(record) in LINE_KEY_SETS:
            lines.append(record)
    return lines


def test_request_lines_reach_descriptor_1_and_a_warning_descriptor_2():
    platform = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/tmp")}
    result = subprocess.run(
        [sys.executable, "-c", CHILD], cwd=ROOT, env=deployed_environ("prod", **platform),
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    out_lines = _request_lines(result.stdout)
    assert [line["status"] for line in out_lines] == [200, 404]
    assert _request_lines(result.stderr) == []
    assert result.stderr.splitlines().count(WARNING_TEXT) == 1
    assert WARNING_TEXT not in result.stdout
