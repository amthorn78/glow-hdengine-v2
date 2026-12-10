#!/usr/bin/env python3
"""SIGTERM on the built image, started by its own start definition (HDE-EPIC044 WU-PR-10).

HDE Build Checklist Subtask HDE-COAG001.8 on the artifact; HDE Mechanics Guide
§32.1 and §32.3: on SIGTERM the service stops accepting traffic, completes
in-flight requests, emits a final "stopping" status and exits 0.

The tool starts the image with ``docker run`` and no command or entrypoint
override, read-only root filesystem, ``/tmp`` tmpfs, ``PORT=8080``, closed rails
and ``APP_ENV=prod``, published on ``127.0.0.1:18081``. Planted ``HD_API_KEY``,
``GEO_API_KEY`` and a ``DATABASE_URL`` password, fresh each run, reach the
container through the docker client's environment, never a command line; a
planted bearer token rides on the Reader requests. No planted value is printed
or written. Then:

* it waits until every worker of the definition has booted and ``GET /readyz``
  answers 200 ready, and settles 3 s so each worker finishes its hooks;
* it sends the Reader request ``POST /api/reader?v=1`` with body ``{}`` once,
  uninterrupted, then holds the same request in flight (one body byte withheld)
  and a ``GET /readyz`` in flight (final blank line withheld);
* it sends SIGTERM to process 1 (``docker kill --signal TERM``: no SIGKILL
  follows), opens a new connection 1.5 s later, completes both held requests and
  waits for the exit.

Asserted: the container's start is the definition's ``CMD``; ``gthread`` with the
definition's worker count; the in-flight request completes with the
uninterrupted status (422); the held probe answers 503 with the stopping body;
the new connection receives no HTTP response ("refused" read as "not served":
through Docker's userland proxy a connection is accepted and reset); exit status
0; exactly one stopping line per booted worker; Gunicorn's own ``Handling signal:
term`` and ``Shutting down: Master``; no planted value in the log.

The rendering, ``artifacts/ops/probes/shutdown_sigterm.log``, holds keys and fixed
words only, no time, PID, port value, digest or commit, so every PASS run of an
image built from this tree renders the same bytes.

Usage:

  python tools/ops/image_shutdown_proof.py --image <ref> --check --log-path <file outside the repository>
  python tools/ops/image_shutdown_proof.py --image <ref> --write     # writes the tracked log on PASS only
  python tools/ops/image_shutdown_proof.py --expected                # prints the PASS rendering; runs nothing

Exit status: 0 PASS (and, under --check, bytes equal to the tracked log); 1 FAIL,
differing bytes or a refused target; 2 a tooling failure or a usage refusal
(``TOOLING_BLOCKED:container_engine_unavailable`` when no container engine
answers; nothing is emulated). The tool writes no path proof; index the log with
tools/evidence/update_evidence_index.py, whose declared family ``shutdown``
admits it. Limits: this proves the process side; a platform's draining time,
proxy and SIGKILL are its own.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LOG = "artifacts/ops/probes/shutdown_sigterm.log"
PREFIX = "IMAGE_SHUTDOWN_PROOF:"
CONTAINER = "hde-sigterm-proof"
HOST_PORT = 18081
WAIT_SECONDS = 60.0
SETTLE_SECONDS = 3.0
SIGNAL_DELAY_SECONDS = 0.3
LATE_CONNECTION_SECONDS = 1.5
READER_STATUS = 422
READY = {"emitter": True, "manifest": True, "pack": True, "rails": True}
POSTURE = {
    "PORT": "8080",
    "LC_ALL": "C",
    "LANG": "C",
    "TZ": "UTC",
    "SAFE_MODE": "1",
    "ALLOW_NETWORK": "0",
    "APP_ENV": "prod",
}


class ToolingFailure(Exception):
    """The proof could not run; ``str()`` is the output line's token."""


def _docker(*args: str, timeout: float = WAIT_SECONDS, env: dict[str, str] | None = None,
            check: bool = True) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["docker", *args], check=check, capture_output=True, text=True,
                              timeout=timeout, env=env)
    except FileNotFoundError as exc:
        raise ToolingFailure("TOOLING_BLOCKED:container_engine_unavailable") from exc
    except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
        raise ToolingFailure(f"FAIL_TOOLING:docker_{args[0]}") from exc


def definition() -> list[str]:
    from tools.ci import release_image

    return release_image.definition_cmd((ROOT / release_image.CONTAINERFILE).read_text(encoding="utf-8"))


def _workers(argv: list[str]) -> int:
    return int(argv[argv.index("--workers") + 1])


def _body(status: str) -> bytes:
    from engine.presenter.emitter import emit_public

    return emit_public({**READY, "status": status})


def stopping_line() -> str:
    return _body("stopping").decode("utf-8").rstrip("\n")


def _send(address: tuple[str, int], data: bytes) -> socket.socket:
    sock = socket.create_connection(address, timeout=WAIT_SECONDS)
    sock.sendall(data)
    return sock


def _response(sock: socket.socket) -> tuple[int | None, bytes]:
    chunks = []
    try:
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
    except OSError:
        pass
    finally:
        sock.close()
    head, _, body = b"".join(chunks).partition(b"\r\n\r\n")
    try:
        return int(head.split(b" ", 2)[1]), body
    except (IndexError, ValueError):
        return None, b""


def _reader_head(bearer: str) -> bytes:
    return (
        "POST /api/reader?v=1 HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n"
        f"Content-Type: application/json\r\nAuthorization: Bearer {bearer}\r\nContent-Length: 2\r\n\r\n"
    ).encode("ascii")


def _probe_head() -> bytes:
    return b"GET /readyz HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n"


def _logs() -> list[str]:
    completed = _docker("logs", CONTAINER)
    return completed.stdout.splitlines() + completed.stderr.splitlines()


def _new_connection_served(address: tuple[str, int]) -> bool:
    try:
        late = socket.create_connection(address, timeout=5)
    except OSError:
        return False
    try:
        late.sendall(b"GET /healthz HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        late.settimeout(5)
        return late.recv(65536).startswith(b"HTTP/")
    except OSError:
        return False
    finally:
        late.close()


def _wait_ready(address: tuple[str, int], workers: int) -> bool:
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        if sum("Booting worker" in line for line in _logs()) >= workers:
            try:
                if _response(_send(address, _probe_head() + b"\r\n")) == (200, _body("ok")):
                    return True
            except OSError:
                pass
        time.sleep(0.25)
    return False


def run_proof(image: str) -> dict[str, object]:
    """Run the proof on ``image``; the result fields that ``render`` writes."""

    if _docker("info", check=False).returncode != 0:
        raise ToolingFailure("TOOLING_BLOCKED:container_engine_unavailable")
    argv = definition()
    workers = _workers(argv)
    planted = {name: "pl" + secrets.token_hex(12) for name in ("hd", "geo", "db", "bearer")}
    database_url = f"postgresql://hde:{planted['db']}@127.0.0.1:1/hde"
    secret_env = {"HD_API_KEY": planted["hd"], "GEO_API_KEY": planted["geo"], "DATABASE_URL": database_url}
    arguments = ["run", "-d", "--name", CONTAINER, "--read-only", "--tmpfs", "/tmp",
                 "-p", f"127.0.0.1:{HOST_PORT}:8080"]
    for key, value in POSTURE.items():
        arguments += ["-e", f"{key}={value}"]
    for key in secret_env:
        arguments += ["-e", key]
    _docker("rm", "-f", CONTAINER, check=False)
    _docker(*arguments, image, env={**os.environ, **secret_env})
    address = ("127.0.0.1", HOST_PORT)
    result: dict[str, object] = {}
    try:
        inspected = json.loads(_docker("container", "inspect", CONTAINER).stdout)[0]
        config = inspected.get("Config", {})
        result["start_is_definition"] = (
            [inspected.get("Path"), *inspected.get("Args", [])] == argv
            and config.get("Cmd") == argv
            and not config.get("Entrypoint")
        )
        result["ready_before_signal"] = _wait_ready(address, workers)
        time.sleep(SETTLE_SECONDS)
        try:
            uninterrupted = _response(_send(address, _reader_head(planted["bearer"]) + b"{}"))
            in_flight = _send(address, _reader_head(planted["bearer"]) + b"{")
            probe = _send(address, _probe_head())
        except OSError:
            uninterrupted, in_flight, probe = (None, b""), None, None
        time.sleep(SIGNAL_DELAY_SECONDS)
        _docker("kill", "--signal", "TERM", CONTAINER)
        time.sleep(LATE_CONNECTION_SECONDS)
        served = _new_connection_served(address)
        completed: tuple[int | None, bytes] = (None, b"")
        stopping: tuple[int | None, bytes] = (None, b"")
        if in_flight is not None and probe is not None:
            try:
                in_flight.sendall(b"}")
                probe.sendall(b"\r\n")
            except OSError:
                pass
            completed = _response(in_flight)
            stopping = _response(probe)
        try:
            exit_status = _docker("wait", CONTAINER).stdout.strip()
        except ToolingFailure:
            exit_status = "no_exit"
        lines = _logs()
        output = "\n".join(lines)
        result.update({
            "worker_class": "gthread" if any("Using worker: gthread" in line for line in lines) else "other",
            "workers_booted": sum("Booting worker" in line for line in lines),
            "in_flight_status": uninterrupted[0],
            "in_flight_completed": uninterrupted[0] == READER_STATUS and completed == uninterrupted,
            "probe_in_flight_stopping": stopping == (503, _body("stopping")),
            "new_connection_served": served,
            "exit_status": exit_status,
            "stopping_lines": lines.count(stopping_line()),
            "handling_signal_term": any("Handling signal: term" in line for line in lines),
            "shutting_down_master": any("Shutting down: Master" in line for line in lines),
            "planted_values_in_log": sum(value in output for value in (*planted.values(), database_url)),
        })
    finally:
        _docker("rm", "-f", CONTAINER, check=False)
    return result


def expected_result() -> dict[str, object]:
    """The result of a PASS run on an image built from this tree."""

    workers = _workers(definition())
    return {
        "start_is_definition": True,
        "ready_before_signal": True,
        "worker_class": "gthread",
        "workers_booted": workers,
        "in_flight_status": READER_STATUS,
        "in_flight_completed": True,
        "probe_in_flight_stopping": True,
        "new_connection_served": False,
        "exit_status": "0",
        "stopping_lines": workers,
        "handling_signal_term": True,
        "shutting_down_master": True,
        "planted_values_in_log": 0,
    }


def _word(value: object) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)


def render(result: dict[str, object]) -> bytes:
    """The log: keys and fixed words only; ``result:PASS`` only for the expected result."""

    expected = expected_result()
    lines = [
        "run:image-sigterm-proof",
        "proof_identity:hde-image-sigterm-v1",
        "start:image definition CMD; no command override; no entrypoint",
        "posture:read-only root filesystem; tmpfs /tmp; APP_ENV=prod; SAFE_MODE=1; ALLOW_NETWORK=0; "
        "LC_ALL=C; LANG=C; TZ=UTC; PORT set",
        f"start_is_definition:{_word(result.get('start_is_definition'))}",
        f"worker_class:{_word(result.get('worker_class'))}",
        f"workers_booted:{_word(result.get('workers_booted'))}",
        f"ready_before_signal:{_word(result.get('ready_before_signal'))}",
        "signal:SIGTERM to process 1",
        f"in_flight_request:POST /api/reader?v=1 status={_word(result.get('in_flight_status'))} "
        f"completed={_word(result.get('in_flight_completed'))}",
        f"in_flight_probe:GET /readyz stopping={_word(result.get('probe_in_flight_stopping'))}",
        f"new_connection_served:{_word(result.get('new_connection_served'))}",
        f"exit_status:{_word(result.get('exit_status'))}",
        f"stopping_lines:{_word(result.get('stopping_lines'))} expected={expected['stopping_lines']}",
        f"stopping_line:{stopping_line()}",
        f"gunicorn_signal_handled:{_word(result.get('handling_signal_term'))}",
        f"gunicorn_master_shut_down:{_word(result.get('shutting_down_master'))}",
        f"planted_values_in_log:{_word(result.get('planted_values_in_log'))}",
        f"result:{'PASS' if result == expected else 'FAIL'}",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _log_path_refusal(log_path: Path) -> str | None:
    if log_path.is_symlink():
        return "log_path_symlink"
    resolved = log_path.resolve()
    if resolved == ROOT or ROOT in resolved.parents:
        return "log_path_in_repository"
    if not resolved.parent.is_dir():
        return "log_path_parent_missing"
    return None


def run(mode: str, image: str | None = None, log_path: Path | None = None, root: Path = ROOT,
        proof: Callable[[str], dict[str, object]] = run_proof) -> tuple[int, list[str]]:
    if mode == "expected":
        return 0, [render(expected_result()).decode("utf-8").rstrip("\n")]
    if not image or image.startswith("-"):
        return 2, [f"{PREFIX}FAIL_TOOLING:image_argument"]
    if log_path is not None and (refusal := _log_path_refusal(log_path)):
        return 2, [f"{PREFIX}FAIL_TOOLING:{refusal}"]
    target = root / LOG
    if target.is_symlink() or (target.exists() and not target.is_file()):
        return 1, [f"{PREFIX}FAIL:non_regular_target:{LOG}"]
    try:
        result = proof(image)
    except ToolingFailure as exc:
        return 2, [str(exc) if str(exc).startswith("TOOLING_BLOCKED") else f"{PREFIX}{exc}"]
    payload = render(result)
    passed = payload.endswith(b"result:PASS\n")
    if log_path is not None:
        log_path.write_bytes(payload)
    if mode == "check":
        equal = target.is_file() and target.read_bytes() == payload
        status = "PASS" if passed and equal else "FAIL"
        return (0 if status == "PASS" else 1), [
            f"{PREFIX}{status} result={'PASS' if passed else 'FAIL'} tracked_equal={_word(equal)}"
        ]
    if not passed:
        return 1, [f"{PREFIX}FAIL result=FAIL write_refused"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    return 0, [f"{PREFIX}WRITTEN"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--expected", action="store_true")
    parser.add_argument("--image")
    parser.add_argument("--log-path", type=Path)
    args = parser.parse_args(argv)
    selected = "check" if args.check else "write" if args.write else "expected"
    code, lines = run(selected, args.image, args.log_path)
    for line in lines:
        print(line)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
