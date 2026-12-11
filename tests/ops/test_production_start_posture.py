"""HDE-EPIC044 WU-PR-08 acceptance items 1 and 6 at the real start.

The image starts ``python -m gunicorn "adapter.factory:create_app()" --workers 2
--threads 4 --timeout 30`` with no --bind (ci/image/Containerfile). These tests run
the same factory and server as subprocesses on loopback (``--bind 127.0.0.1:0``; the
start definition and its artifact-level proof are WU-PR-10's), with a controlled
child environment from tests/support/deployed_env.py:

* a deployed process holding an unknown key, or a malformed rails value, does not
  serve: the worker fails to boot, Gunicorn's master stops with exit code 3, and the
  refusal names the key only;
* a clean deployed start with planted secrets in its environment, serving requests
  that carry planted header values and a Reader body, writes none of them to the
  master's or the worker's stdout or stderr, and does write keys-only request lines.

Limits: the image's access log is off and is not exercised; the forced unhandled
exception is covered in-process (tests/compliance/test_production_log_redaction.py).
"""

from __future__ import annotations

import json
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from adapter.logging_filter import LABELLED_LINE_KEYS, REQUEST_LINE_KEYS
from tests.support.deployed_env import deployed_environ

ROOT = Path(__file__).resolve().parents[2]
START = [
    sys.executable, "-m", "gunicorn", "adapter.factory:create_app()",
    "--workers", "1", "--threads", "1", "--timeout", "30", "--bind", "127.0.0.1:0",
]
LISTENING = re.compile(r"Listening at: http://127\.0\.0\.1:(\d+)")
# HDE-EPIC044 WU-PR-12: the production line's two key sets, defined once in
# adapter/logging_filter.py.
LINE_KEY_SETS = (REQUEST_LINE_KEYS, LABELLED_LINE_KEYS)
WAIT_SECONDS = 60

pytest.importorskip("gunicorn")


def _child_environment(**extra: str) -> dict[str, str]:
    platform = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/tmp")}
    return deployed_environ("prod", **platform) | extra


class _Server:
    def __init__(self, env: dict[str, str]) -> None:
        self.lines: list[str] = []
        self.process = subprocess.Popen(
            START, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, start_new_session=True,
        )
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.lines.append(line)

    def output(self) -> str:
        return "".join(self.lines)

    def port(self) -> int:
        deadline = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < deadline:
            match = LISTENING.search(self.output())
            if match and "Booting worker" in self.output():
                return int(match.group(1))
            if self.process.poll() is not None:
                break
            time.sleep(0.05)
        self.stop()
        pytest.fail("gunicorn did not start listening:\n" + self.output())

    def wait(self) -> int:
        try:
            return self.process.wait(timeout=WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            self.stop()
            pytest.fail("gunicorn did not exit:\n" + self.output())

    def stop(self) -> int:
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGTERM)
        try:
            code = self.process.wait(timeout=WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            os.killpg(self.process.pid, signal.SIGKILL)
            code = self.process.wait()
        self._reader.join(timeout=10)
        return code


def _request(port: int, path: str, *, method: str = "GET", headers=None, body: bytes | None = None) -> int:
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=WAIT_SECONDS) as response:
            response.read()
            return response.status
    except urllib.error.HTTPError as exc:
        exc.read()
        return exc.code


@pytest.mark.parametrize(
    "extra,key",
    [
        ({"HDE_TEST_TOKEN_ADMIN": "pl" + secrets.token_hex(12)}, "HDE_TEST_TOKEN_ADMIN"),
        ({"SAFE_MODE": "2"}, "SAFE_MODE"),
    ],
)
def test_a_refused_environment_does_not_serve(extra, key):
    server = _Server(_child_environment(**extra))
    code = server.wait()
    server.stop()
    output = server.output()
    assert code == 3, output
    assert "Reason: Worker failed to boot." in output
    assert "EnvGuardError: environment refused at start (deployed mode)" in output
    assert key in output
    for value in extra.values():
        if len(value) > 2:
            assert value not in output


def test_a_clean_start_logs_keys_only_and_no_planted_value():
    planted = {name: "pl" + secrets.token_hex(12) for name in (
        "hd_api_key", "geo_api_key", "db_password", "base_host", "bearer", "x_api_key", "body",
    )}
    database_url = f"postgresql://hde:{planted['db_password']}@127.0.0.1:1/hde"
    server = _Server(_child_environment(
        HD_API_KEY=planted["hd_api_key"],
        GEO_API_KEY=planted["geo_api_key"],
        DATABASE_URL=database_url,
        HD_API_BASE_URL=f"https://{planted['base_host']}.invalid/v2",
    ))
    try:
        port = server.port()
        headers = {"Authorization": f"Bearer {planted['bearer']}", "X-Api-Key": planted["x_api_key"]}
        statuses = [
            _request(port, "/internal/version", headers=headers),
            _request(
                port, "/api/reader?v=1", method="POST",
                headers={**headers, "Content-Type": "application/json"},
                body=json.dumps({"a": {"birthdate": planted["body"], "location": planted["body"]}}).encode(),
            ),
            _request(port, "/no-such-route", headers=headers),
        ]
    finally:
        code = server.stop()
    output = server.output()
    assert code == 0, output
    assert statuses[0] == 200 and statuses[2] == 404
    for value in [*planted.values(), database_url]:
        assert value not in output
    lines = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    assert sum(1 for line in lines if set(line) in LINE_KEY_SETS) == len(statuses)
