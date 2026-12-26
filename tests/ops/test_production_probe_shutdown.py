"""HDE-EPIC044 WU-PR-09 acceptance item 3: SIGTERM on a real server process.

The production factory runs under Gunicorn 23.0.0 as a subprocess on loopback,
with the probe hooks loaded on the test's own command line
(``--config python:adapter.probe_hooks``) and ``--threads 4``, which selects the
image's ``gthread`` worker (``--threads 1`` would run the ``sync`` worker). The
child gets a controlled deployed environment (tests/support/deployed_env.py) with
planted secret values.

A slow client holds a real request in flight: the production Reader is reading a
request body that is not complete, and a ``/readyz`` request is still being
received, when the master receives SIGTERM. Asserted: the in-flight request
completes with the status the same request gets uninterrupted; the probe answers
503 with the stopping body; a new connection opened during the drain is not
served; the process exits 0; exactly one stopping line per worker; no planted
value in any stream. Also: two workers write one line each (RK-12); a refused boot
writes none; the hook module states no start setting (review note N-4); the
server's own error pages keep the empty line that ends their headers, which
Python 3.14 would change (HDE-CRD-0006 WU-PR-05).

Limits: the test's command line and loopback ``--bind``, not the image's start
definition. SIGTERM reaching Gunicorn under the image's start, and the stopping
line on the built image, are WU-PR-10's.
"""

from __future__ import annotations

import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from engine.presenter.emitter import emit_public
from tests.support.deployed_env import deployed_environ

ROOT = Path(__file__).resolve().parents[2]
LISTENING = re.compile(r"Listening at: http://127\.0\.0\.1:(\d+)")
WAIT_SECONDS = 60
READY = {"emitter": True, "manifest": True, "pack": True, "rails": True}
STOPPING_LINE = emit_public({**READY, "status": "stopping"}).decode("utf-8").rstrip("\n")

pytest.importorskip("gunicorn")


def _start(workers: int) -> list[str]:
    return [
        sys.executable, "-m", "gunicorn", "adapter.factory:create_app()",
        "--config", "python:adapter.probe_hooks",
        "--workers", str(workers), "--threads", "4", "--timeout", "30", "--bind", "127.0.0.1:0",
    ]


def _child_environment(**extra: str) -> dict[str, str]:
    platform = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/tmp")}
    return deployed_environ("prod", **platform) | extra


def _planted() -> dict[str, str]:
    return {name: "pl" + secrets.token_hex(12) for name in ("hd_api_key", "geo_api_key", "db_password", "bearer")}


class _Server:
    def __init__(self, env: dict[str, str], workers: int = 1) -> None:
        self.workers = workers
        self.lines: list[str] = []
        self.process = subprocess.Popen(
            _start(workers), cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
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
            output = self.output()
            match = LISTENING.search(output)
            if match and output.count("Booting worker") >= self.workers:
                time.sleep(0.5)  # let each worker finish building the factory
                return int(match.group(1))
            if self.process.poll() is not None:
                break
            time.sleep(0.05)
        self.kill()
        pytest.fail("gunicorn did not start listening:\n" + self.output())

    def terminate(self) -> None:
        os.kill(self.process.pid, signal.SIGTERM)  # the master, as the platform sends it

    def wait(self) -> int:
        try:
            code = self.process.wait(timeout=WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            self.kill()
            pytest.fail("gunicorn did not exit:\n" + self.output())
        self._reader.join(timeout=10)
        return code

    def kill(self) -> None:
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait()
        self._reader.join(timeout=10)


def _open(port: int, data: bytes) -> socket.socket:
    sock = socket.create_connection(("127.0.0.1", port), timeout=WAIT_SECONDS)
    sock.sendall(data)
    return sock


def _read_all(sock: socket.socket) -> bytes:
    chunks = []
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            break
        chunks.append(chunk)
    sock.close()
    return b"".join(chunks)


def _read_response(sock: socket.socket) -> tuple[int, bytes]:
    head, _, body = _read_all(sock).partition(b"\r\n\r\n")
    return int(head.split(b" ", 2)[1]), body


def _get(port: int, path: str) -> tuple[int, bytes]:
    return _read_response(_open(port, f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n".encode()))


def _reader_post_head(bearer: str) -> bytes:
    return (
        "POST /api/reader?v=1 HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n"
        f"Content-Type: application/json\r\nAuthorization: Bearer {bearer}\r\nContent-Length: 2\r\n\r\n"
    ).encode("ascii")


def _late_connection(port: int):
    """Open a connection and send a probe request; it is read only after exit."""

    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        sock.sendall(b"GET /healthz HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        return sock
    except OSError:
        return None  # refused: not served


def _late_response(sock) -> bytes:
    if sock is None:
        return b""
    try:
        sock.settimeout(5)
        data = sock.recv(65536)
    except OSError:
        data = b""
    sock.close()
    return data


def test_sigterm_completes_the_request_in_flight_reports_stopping_and_exits_zero():
    planted = _planted()
    database_url = f"postgresql://hde:{planted['db_password']}@127.0.0.1:1/hde"
    server = _Server(_child_environment(
        HD_API_KEY=planted["hd_api_key"], GEO_API_KEY=planted["geo_api_key"], DATABASE_URL=database_url,
    ))
    try:
        port = server.port()
        assert _get(port, "/readyz") == (200, emit_public({**READY, "status": "ok"}))
        assert _get(port, "/healthz") == (200, emit_public({"status": "ok"}))
        # The status the Reader request gets when nothing interrupts it.
        uninterrupted = _read_response(_open(port, _reader_post_head(planted["bearer"]) + b"{}"))
        # A: the Reader is inside the application, reading a body not yet complete.
        in_flight = _open(port, _reader_post_head(planted["bearer"]) + b"{")
        # B: a probe request still being received.
        probe = _open(port, b"GET /readyz HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n")
        time.sleep(0.3)
        server.terminate()
        time.sleep(1.5)
        late = _late_connection(port)  # opened during the drain
        in_flight.sendall(b"}")
        probe.sendall(b"\r\n")
        completed = _read_response(in_flight)
        stopping = _read_response(probe)
        code = server.wait()
    finally:
        server.kill()
    output = server.output()
    assert completed == uninterrupted and uninterrupted[0] == 422, output
    assert stopping == (503, emit_public({**READY, "status": "stopping"})), output
    assert not _late_response(late).startswith(b"HTTP/")
    assert code == 0, output
    lines = output.splitlines()
    assert lines.count(STOPPING_LINE) == 1, output
    assert sum('"status":"stopping"' in line for line in lines) == 1
    assert "Handling signal: term" in output and "Shutting down: Master" in output
    for value in [*planted.values(), database_url]:
        assert value not in output


def test_two_workers_each_write_one_stopping_line():
    server = _Server(_child_environment(), workers=2)
    try:
        port = server.port()
        assert _get(port, "/readyz")[0] == 200
        server.terminate()
        code = server.wait()
    finally:
        server.kill()
    output = server.output()
    assert code == 0, output
    assert output.splitlines().count(STOPPING_LINE) == 2, output


def test_a_refused_boot_writes_no_stopping_line():
    planted = "pl" + secrets.token_hex(12)
    server = _Server(_child_environment(HDE_TEST_TOKEN_ADMIN=planted))
    code = server.wait()
    output = server.output()
    assert code == 3, output
    assert "Reason: Worker failed to boot." in output
    assert '"status":"stopping"' not in output
    assert planted not in output


def _error_page(status: str, message: str) -> bytes:
    reason = status.split(" ", 1)[1]
    page = (
        f"<html>\n  <head>\n    <title>{reason}</title>\n  </head>\n  <body>\n"
        f"    <h1><p>{reason}</p></h1>\n    {message}\n  </body>\n</html>\n"
    )
    return (
        f"HTTP/1.1 {status}\r\nConnection: close\r\nContent-Type: text/html\r\n"
        f"Content-Length: {len(page)}\r\n\r\n{page}"
    ).encode("latin1")


def test_the_servers_own_error_pages_keep_their_exact_bytes():
    many = "".join(f"X-{i}: v\r\n" for i in range(101))
    server = _Server(_child_environment())
    try:
        port = server.port()
        answers = [_read_all(_open(port, data)) for data in (
            f"GET /healthz HTTP/1.1\r\nHost: h\r\n{many}\r\n".encode(),
            b"GET /healthz HTTP/1.1\r\nHost: h\r\nX<b>: v\r\n\r\n",
        )]
        server.terminate()
        assert server.wait() == 0, server.output()
    finally:
        server.kill()
    assert answers == [
        _error_page("431 Request Header Fields Too Large", "Error parsing headers: &#x27;limit request headers fields&#x27;"),
        _error_page("400 Bad Request", "Invalid HTTP header name: &#x27;X&lt;b&gt;&#x27;"),
    ]


def test_the_hook_module_states_no_start_setting():
    import gunicorn.config

    import adapter.probe_hooks as hooks

    settings = set(gunicorn.config.Config().settings)
    assert settings & set(vars(hooks)) == {"post_worker_init", "worker_exit"}
    probe = (
        "import sys, adapter.probe_hooks; "
        "print(sorted(m for m in sys.modules if m == 'adapter.probes' or m.split('.')[0] in ('flask', 'engine')))"
    )
    loaded = subprocess.run([sys.executable, "-c", probe], cwd=ROOT, capture_output=True, text=True, check=True)
    assert loaded.stdout.strip() == "[]"
    assert not (ROOT / "gunicorn.conf.py").exists()
