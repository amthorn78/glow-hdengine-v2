"""Liveness and readiness probes of the production factory (HDE-EPIC044 WU-PR-09).

HDE Mechanics Guide §32.3: ``/healthz`` is liveness ("process up, core
initialized"), ``/readyz`` is readiness ("emitter wired, pack loaded, manifest
hashed, rails posture read"), each with a minimal, numeric-free canonical body,
and a graceful stop emits a final health with ``status`` ``"stopping"``. PF09.7
HDE-COAG001.8; Implementation Audit EC-09 and EC-10. HDE Architecture §3.4: the
probes touch no Engine Core, vendor or database at request time.

Readiness is the state of startup initialization. ``attach`` runs once per
``adapter.factory.create_app`` call, which Gunicorn makes once in each worker
process, and holds the result on that application. The four bodies are rendered
once by the shared presenter; at request time the views read only the held state
and the server's stopping predicate.

The stopping state comes from the web server's own lifecycle: the two hooks in
``adapter.probe_hooks`` bind the worker's ``alive`` flag, which Gunicorn's own
SIGTERM handler clears, and write the worker's final readiness snapshot once
when the worker exits. Nothing here handles a signal.

Bodies (schemas ``adapter/schemas/healthz_v2.schema.json`` and
``adapter/schemas/readyz_v2.schema.json``):

* ``/healthz``: ``{"status": "ok" | "stopping"}``, always 200 while the worker serves;
* ``/readyz``: the four flags ``emitter``, ``manifest``, ``pack``, ``rails`` and
  ``status`` ``"ok"`` (200), ``"not_ready"`` (503, a false flag names the missing
  prerequisite) or ``"stopping"`` (503).

Stated limits: in a deployed mode the guard refuses absent or malformed rails
before this runs, so ``rails`` is true in every started deployed service; a start
that does not load ``adapter.probe_hooks`` has no stopping state and writes no
stopping line; a worker killed after Gunicorn's graceful timeout writes no line.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, Optional

from flask import Blueprint, Response, current_app

from adapter.env_guard import _RAIL_VALUES
from adapter.logging_filter import _emit_line
from engine.compat import compute as _compute
from engine.narratives import state as _narratives
from engine.presenter.emitter import emit_public
from engine.runtime.identity import identity_meta

EXTENSION = "hde_probes"
FLAGS = ("emitter", "manifest", "pack", "rails")
STATUS_OK = "ok"
STATUS_NOT_READY = "not_ready"
STATUS_STOPPING = "stopping"
CONTENT_TYPE = "application/json; charset=utf-8"
# The keys config/env_key_table_v1.json gives the "rail" domain (WU-PR-08's table);
# tests/http/test_production_probes.py pins this tuple to the table. A module-level
# tuple keeps the read resolvable by tests/adapter/test_env_read_scan.py.
RAIL_KEYS = ("ALLOW_NETWORK", "SAFE_MODE")

# The presenter's canonical bytes for one fixed object: sorted keys, compact,
# UTF-8 without BOM, exactly one LF (HDE Mechanics Guide §32.3 "Probe bytes").
_EMITTER_KNOWN_ANSWER = ({"status": STATUS_OK, "emitter": True}, b'{"emitter":true,"status":"ok"}\n')


def _emitter_wired() -> bool:
    obj, expected = _EMITTER_KNOWN_ANSWER
    try:
        return emit_public(dict(obj)) == expected
    except Exception:  # a failed prerequisite is recorded false, never raised (EC-09)
        return False


def _admitted_bundle():
    try:
        return _compute.admitted_bundle()
    except Exception:  # admission refused: no bundle is held
        return None


def _pack_loaded() -> bool:
    try:
        _narratives.get_pack()
    except Exception:
        return False
    return True


def _rails_read(environ: Mapping[str, str]) -> bool:
    """Both rails keys are set to a value the guard admits, in the mapping the
    guard checked. No value is derived or assumed (CC-3)."""

    return all(environ.get(name) in _RAIL_VALUES for name in RAIL_KEYS)


@dataclass
class ProbeState:
    """One worker's readiness, fixed at factory build, and its stopping state."""

    flags: Mapping[str, bool]
    bodies: Mapping[str, bytes]
    server_stopping: Optional[Callable[[], bool]] = None
    stopped: bool = False
    stopping_line: Optional[str] = None

    @property
    def ready(self) -> bool:
        return all(self.flags.values())

    def stopping(self) -> bool:
        if self.stopped:
            return True
        predicate = self.server_stopping
        return bool(predicate()) if predicate is not None else False


def initialize(environ: Mapping[str, str]) -> ProbeState:
    """Compute the four prerequisites once and render the four bodies once."""

    bundle = _admitted_bundle()
    flags = {
        "emitter": _emitter_wired(),
        "manifest": bundle is not None and getattr(bundle, "release_id", None) == identity_meta()["release_id"],
        "pack": bundle is not None and _pack_loaded(),
        "rails": _rails_read(environ),
    }
    ready = all(flags.values())
    bodies = {
        "healthz": emit_public({"status": STATUS_OK}),
        "healthz_stopping": emit_public({"status": STATUS_STOPPING}),
        "readyz": emit_public({**flags, "status": STATUS_OK if ready else STATUS_NOT_READY}),
        "readyz_stopping": emit_public({**flags, "status": STATUS_STOPPING}),
    }
    return ProbeState(flags=flags, bodies=bodies)


def _line(body: bytes) -> str:
    return body.decode("utf-8").rstrip("\n")


def attach(app, environ: Mapping[str, str]) -> ProbeState:
    """Initialize readiness for ``app`` from the mapping the guard checked.

    Success is silent. A not-ready initialization writes one keys-only line, the
    ``/readyz`` body it will serve, through the process logging (logger
    ``engine.app``, file descriptor 2, the redaction filter).
    """

    state = initialize(environ)
    app.extensions[EXTENSION] = state
    if not state.ready:
        _emit_line(app, _line(state.bodies["readyz"]))
    return state


def _state_of(app) -> Optional[ProbeState]:
    extensions = getattr(app, "extensions", None)
    state = extensions.get(EXTENSION) if isinstance(extensions, dict) else None
    return state if isinstance(state, ProbeState) else None


def bind_server_stopping(app, is_stopping: Callable[[], bool]) -> None:
    """Let the probes of ``app`` report ``stopping`` once ``is_stopping()`` is true."""

    state = _state_of(app)
    if state is not None:
        state.server_stopping = is_stopping


def record_stopping(app) -> Optional[str]:
    """Set the stopping state of ``app`` and write its final readiness snapshot once.

    Returns the line the first time, ``None`` afterwards and for an application
    that holds no probe state.
    """

    state = _state_of(app)
    if state is None:
        return None
    state.stopped = True
    if state.stopping_line is not None:
        return None
    state.stopping_line = _line(state.bodies["readyz_stopping"])
    _emit_line(app, state.stopping_line)
    return state.stopping_line


def _respond(body: bytes, status: int) -> Response:
    response = Response(body, status=status, content_type=CONTENT_TYPE)
    response.headers["Cache-Control"] = "no-store"
    return response


blueprint = Blueprint("probes", __name__)


@blueprint.get("/healthz")
def healthz():
    """Liveness: the worker serves and its factory finished building."""

    state: ProbeState = current_app.extensions[EXTENSION]
    return _respond(state.bodies["healthz_stopping" if state.stopping() else "healthz"], 200)


@blueprint.get("/readyz")
def readyz():
    """Readiness: 200 when the four prerequisites hold and the worker is not stopping."""

    state: ProbeState = current_app.extensions[EXTENSION]
    if state.stopping():
        return _respond(state.bodies["readyz_stopping"], 503)
    return _respond(state.bodies["readyz"], 200 if state.ready else 503)
