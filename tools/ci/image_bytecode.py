#!/usr/bin/env python3
"""Refuse an image whose processes must compile source at start (HDE-CRD-0006 WU-PR-11).

The runtime image holds Python's compiled form, bytecode, for every module it
loads, because its service user cannot save any: without it every new process
compiles its source again. Such an image still starts and answers normally, so
no start test shows the fault. This check runs inside the built image, before
publication (``.github/workflows/image-build.yml``):

    docker run --rm --read-only --tmpfs /tmp --network none <image> \\
      /opt/venv/bin/python -m tools.ci.image_bytecode

It starts six processes, each as the image runs it, and records what each one
really loads:

* ``service``: the image definition's own start, Gunicorn with its workers; then
  ``GET /healthz``, ``GET /readyz`` and ``POST /api/reader`` with ``v=1`` and ``v=2``;
* ``command_line``: ``python -m engine.cli showcompat`` on two tracked charts;
* the four governed bench surfaces: the bench harness's own cold start of each,
  with the arguments and the environment the harness gives it.

One thing is replaced, in the service's memory: the connection the real
``PsycopgProvider`` opens holds two tracked charts, as in
``tools/errors/failure_code_proof.py``, because the image has no database here.
The real provider still loads the driver, ``psycopg``, as in production.

How it looks inside: each process runs its module through this file's
``_observe``. That writes down the modules already loaded, then every source file
whose code the interpreter executes (CPython's ``exec`` audit event), in each
forked worker too. So no list of folders decides, and no module is exempt, this
file included. Modules frozen into the interpreter and extension modules have no
bytecode file and are not judged.

Each file's bytecode must be the one the interpreter would use: present, made by
this interpreter, compared with its source at import, and matching that source.
Anything else is one line, ``IMAGE_BYTECODE:<fault>:<source file>``:

* ``MISSING``: no bytecode file;
* ``OTHER_INTERPRETER``: only another interpreter's, or a wrong magic number;
* ``UNCHECKED``: the form that Python never compares with its source;
* ``STALE``: it does not match the source's time and size, or hash;
* ``UNREADABLE``: this user cannot read it.

It measures no time, repairs nothing and writes only to the temporary directory.
Exit status: 0 ``IMAGE_BYTECODE:PASS:<count>``; 1 ``:FAIL:<count>``, with the
lines above; 2 ``:REFUSED:<process>:<reason>``, when a process did not do its
work, so nothing was judged.
"""
from __future__ import annotations

import http.client
import importlib.util
import json
import os
import runpy
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[2]
MODULE = "tools.ci.image_bytecode"
PREFIX = "IMAGE_BYTECODE:"
RAILS = {"ALLOW_NETWORK": "0", "LANG": "C", "LC_ALL": "C", "SAFE_MODE": "1", "TZ": "UTC"}
CHARTS = ("fixtures/charts/alice.json", "fixtures/charts/bob.json")
WAIT_SECONDS = 60.0


class Refused(Exception):
    """A process did not do its work; ``str()`` is ``<process>:<reason>``."""


# --- inside one started process -----------------------------------------------------------


def _loaded_before() -> list[str]:
    specs = (getattr(module, "__spec__", None) for module in list(sys.modules.values()))
    return [spec.origin for spec in specs if spec is not None and spec.has_location and spec.origin]


def _observe(record: str, stored_charts: str, module: str, *argv: str) -> None:
    """Run ``module`` as ``python -m`` does, and write ``<process id> <file>`` for all it loads."""

    out = os.open(record, os.O_WRONLY | os.O_APPEND)
    seen: set[tuple[int, str]] = set()

    def note(path: str) -> None:
        key = (os.getpid(), path)
        if path.endswith(".py") and key not in seen:
            seen.add(key)
            os.write(out, f"{key[0]} {path}\n".encode("utf-8", "surrogateescape"))

    def hook(event: str, args: tuple[Any, ...]) -> None:
        if event == "exec" and hasattr(args[0], "co_filename"):
            note(args[0].co_filename)

    for path in _loaded_before():
        note(path)
    sys.addaudithook(hook)
    if stored_charts == "stored-charts":
        _serve_stored_charts()
    sys.argv = [module, *argv]
    runpy.run_module(module, run_name="__main__", alter_sys=True)


def _serve_stored_charts() -> None:
    import engine.db.adapter as db_adapter
    from tools.errors.failure_code_proof import _InjectedConnection

    real_provider = db_adapter.PsycopgProvider

    def provider(dsn: str) -> Any:
        real_provider(dsn)  # as in production, the constructor loads the driver; it opens no connection
        return real_provider(dsn, connection_factory=lambda _dsn: _InjectedConnection("stored_charts", {"queries": []}))

    db_adapter.PsycopgProvider = provider


# --- the six processes --------------------------------------------------------------------


def _command(record: Path, module: str, argv: Iterable[str], *, stored_charts: bool = False) -> list[str]:
    record.touch()
    # -B: a process that may write into the image must not save the bytecode this check looks for.
    mode = "stored-charts" if stored_charts else "as-is"
    return [sys.executable, "-B", "-m", MODULE, "_observe", str(record), mode, module, *argv]


def _finished(name: str, command: list[str], env: dict[str, str]) -> bytes:
    done = subprocess.run(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=WAIT_SECONDS)
    if done.returncode != 0:
        sys.stderr.write(done.stderr.decode("utf-8", "replace")[-2000:])
        raise Refused(f"{name}:exit_{done.returncode}")
    return done.stdout


def _ask(port: int, method: str, path: str, body: str | None = None) -> int:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=WAIT_SECONDS)
    try:
        connection.request(method, path, body, {"Content-Type": "application/json"} if body else {})
        answer = connection.getresponse()
        answer.read()
        return answer.status
    finally:
        connection.close()


def service(record: Path) -> int:
    """Start the image definition's own command, ask it, stop it; return its number of processes."""

    from tools.ci import release_image

    start = release_image.definition_cmd((ROOT / release_image.CONTAINERFILE).read_text(encoding="utf-8"))
    if start[1:3] != ["-m", "gunicorn"]:
        raise Refused("service:start_definition")
    people = [json.loads((ROOT / path).read_text(encoding="utf-8"))["person_uid"] for path in CHARTS]
    pair = json.dumps({"a_id": people[0], "b_id": people[1]})
    requests = (("GET", "/healthz", None), ("GET", "/readyz", None),
                ("POST", "/api/reader?v=1", pair), ("POST", "/api/reader?v=2", pair))
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    env = {**RAILS, "APP_ENV": "prod", "PORT": str(port), "DATABASE_URL": "postgresql://replaced.invalid/none"}
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(_command(record, "gunicorn", start[3:], stored_charts=True),
                                   cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + WAIT_SECONDS
            workers = int(start[start.index("--workers") + 1])
            factory = str(ROOT / "adapter/factory.py")
            # Every worker loads the application by itself, after the fork.
            while sum(factory in files for files in _read(record).values()) < workers:
                if process.poll() is not None or time.monotonic() > deadline:
                    raise Refused("service:not_started")
                time.sleep(0.05)
            for method, path, body in requests:
                status = _ask(port, method, path, body)
                if status != 200:
                    raise Refused(f"service:{path}:{status}")
            process.terminate()
            if process.wait(WAIT_SECONDS) != 0:
                raise Refused(f"service:exit_{process.returncode}")
        except (OSError, http.client.HTTPException, subprocess.TimeoutExpired) as exc:
            raise Refused(f"service:{type(exc).__name__}") from exc
        finally:
            if process.returncode != 0:
                process.kill()
                process.wait()
                log.seek(0)
                sys.stderr.write(log.read().decode("utf-8", "replace")[-2000:])
    return workers + 1


def command_line(record: Path) -> int:
    argv = ["showcompat", "--a-file", CHARTS[0], "--b-file", CHARTS[1]]
    if not _finished("command_line", _command(record, "engine.cli", argv), {**RAILS, "APP_ENV": "prod"}):
        raise Refused("command_line:no_output")
    return 1


def bench_surface(record: Path, unit: str) -> int:
    """One cold start with the harness's own arguments and environment, both built by the harness."""

    from tools.bench import corpus, governance_table, harness

    argv = harness.child_argv(
        unit, governance_table.run_shape("default", "cold"), 0,
        manifest_sha256=corpus.sha256_file(ROOT / "tools/bench/fixture_manifest.json"),
        release_id=corpus.sha256_file(ROOT / "catalog/manifest.json"),
    )
    if argv[1] != "-m":
        raise Refused(f"{unit}:start")
    out = _finished(unit, _command(record, argv[2], argv[3:]), harness.child_environment())
    last = json.loads(out.splitlines()[-1])
    if last.get("collected") != 1 or last.get("failure"):
        raise Refused(f"{unit}:{(last.get('failure') or {}).get('code')}")
    return 1


# --- judge --------------------------------------------------------------------------------


def _read(record: Path) -> dict[int, set[str]]:
    """The loaded source files by process; a line still being written is left for the next read."""

    found: dict[int, set[str]] = {}
    for line in record.read_bytes().split(b"\n")[:-1]:
        pid, _, path = line.decode("utf-8", "surrogateescape").partition(" ")
        found.setdefault(int(pid), set()).add(path)
    return found


def fault(source: str) -> str | None:
    """What is wrong with the bytecode this interpreter would use for ``source``; ``None`` if nothing."""

    cached = Path(importlib.util.cache_from_source(source))
    try:
        data = cached.read_bytes()
        text = Path(source).read_bytes()
        stat = os.stat(source)
    except FileNotFoundError:
        others = cached.parent.glob(f"{Path(source).stem}.*.pyc")
        return "OTHER_INTERPRETER" if any(others) else "MISSING"
    except OSError:
        return "UNREADABLE"
    if data[:4] != importlib.util.MAGIC_NUMBER:
        return "OTHER_INTERPRETER"
    flags = int.from_bytes(data[4:8], "little")
    if flags == 0b01:
        return "UNCHECKED"
    if flags == 0b11:
        expected = importlib.util.source_hash(text)
    else:
        expected = b"".join((int(value) & 0xFFFFFFFF).to_bytes(4, "little") for value in (stat.st_mtime, stat.st_size))
    return None if data[8:16] == expected else "STALE"


def check() -> tuple[list[str], int]:
    """Start all six, judge all they loaded; return the output lines and the exit status."""

    from tools.bench import surfaces

    units = [cls.name for cls in surfaces.UNIT_CLASSES if cls.kind == "governed_surface"]
    lines: list[str] = []
    loaded: set[str] = set()
    with tempfile.TemporaryDirectory() as scratch:
        for name in ("service", "command_line", *units):
            record = Path(scratch, name)
            if name in units:
                count = bench_surface(record, name)
            else:
                count = service(record) if name == "service" else command_line(record)
            by_process = _read(record)
            if len(by_process) != count:
                raise Refused(f"{name}:processes_{len(by_process)}_of_{count}")
            files = set().union(*by_process.values())
            loaded |= files
            lines.append(f"{PREFIX}LOADED:{name}:processes={count}:modules={len(files)}")
    faults = [f"{PREFIX}{found}:{source}" for source in sorted(loaded) if (found := fault(source))]
    lines += [*faults, f"{PREFIX}FAIL:{len(faults)}" if faults else f"{PREFIX}PASS:{len(loaded)}"]
    return lines, 1 if faults else 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["_observe"]:
        _observe(*argv[1:])
        return 0
    if argv:
        print(f"{PREFIX}REFUSED:usage:no_arguments", file=sys.stderr)
        return 2
    try:
        lines, status = check()
    except (Refused, subprocess.TimeoutExpired) as exc:
        print(f"{PREFIX}REFUSED:{exc if isinstance(exc, Refused) else 'timeout'}")
        return 2
    print("\n".join(lines))
    return status


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
