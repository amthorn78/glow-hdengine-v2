"""Interpreter-start network guard for Python processes a bench parity process starts.

HDE-EPIC044 WU-PR-04 (HDE Governance §6.1.4: closed-rails benches show no network
I/O).  ``tools/bench/parity.py`` puts this directory on ``PYTHONPATH`` before it
calls the determinism builder's ``cli_bytes()``, whose CLI process copies that
environment.  Python imports ``sitecustomize`` at interpreter start, before the
CLI module runs, so the bench's no-network guard is installed first in that
process: every socket connection, send, bind and name lookup is refused and
counted.  At exit one record line, ``{"attempts": n, "pid": p}``, is appended to
the file ``HDE_BENCH_GUARD_RECORD`` names; the parity process fails closed on a
missing record or a nonzero count.

Limits: an interpreter started with ``-I``, ``-E`` or ``-S`` does not import this
file; a native library's own socket is not visible to an audit hook.  Nothing
else imports this module.  Standard library only.
"""

import atexit
import importlib.util
import json
import os

_GUARD_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "guard.py")
_spec = importlib.util.spec_from_file_location("_hde_bench_process_guard", _GUARD_PATH)
_guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_guard)
_guard.install()


def _record() -> None:
    path = os.environ.get("HDE_BENCH_GUARD_RECORD")
    if not path:
        return
    line = json.dumps({"attempts": _guard.attempts(), "pid": os.getpid()}, separators=(",", ":"), sort_keys=True)
    with open(path, "a", encoding="ascii") as handle:
        handle.write(line + "\n")


atexit.register(_record)
