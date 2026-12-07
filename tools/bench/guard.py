"""No-network guard for closed-rails bench runs (HDE-EPIC044 WU-PR-03; criterion 6).

``install()`` adds one audit hook (``sys.addaudithook``).  The hook cannot be
removed for the life of the process and fires on every thread.  For each
refused event it counts the attempt and raises
``PermissionError("BENCH_NETWORK_REFUSED:<event>")``, whatever the address
family, loopback and Unix sockets included.  A name lookup is refused because
it is network I/O.  Creating a socket object is neither refused nor counted.

Limit: an audit hook sees CPython's socket layer only.  A native library that
opens its own socket (libpq inside psycopg) is not visible to it; no process of
a bench run carries a database or vendor key.

Standard library only.  Only the entry points install it: ``child.main()`` as
its first act, and ``harness.run()`` and ``harness.expected_command()`` in the
parent.  Importing a bench module installs nothing, so the hook never reaches a
process that merely imports the harness, such as a test run.
"""

from __future__ import annotations

import sys
import threading

REFUSED_EVENTS = frozenset(
    {
        "socket.bind",
        "socket.connect",
        "socket.getaddrinfo",
        "socket.gethostbyaddr",
        "socket.gethostbyname",
        "socket.getnameinfo",
        "socket.sendmsg",
        "socket.sendto",
    }
)
GUARD_KIND = "audit_hook_refuse"

_lock = threading.Lock()
_state = {"installed": False, "attempts": 0}


def _hook(event: str, _args: tuple) -> None:
    if event in REFUSED_EVENTS:
        with _lock:
            _state["attempts"] += 1
        raise PermissionError(f"BENCH_NETWORK_REFUSED:{event}")


def install() -> None:
    """Install the hook once per process."""

    with _lock:
        if _state["installed"]:
            return
        _state["installed"] = True
    sys.addaudithook(_hook)


def installed() -> bool:
    return bool(_state["installed"])


def attempts() -> int:
    """Return the number of refused attempts in this process."""

    with _lock:
        return int(_state["attempts"])
