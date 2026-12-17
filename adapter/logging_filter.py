import time, uuid, json
import os
import re
import sys
from datetime import datetime, timezone
import logging
from flask import request, g

from engine.ops import metrics_vocabulary as _vocabulary

# Canonical logger
_LOG = logging.getLogger("engine.app")

# --- HDE-EPIC044 WU-PR-12: the production request line's bounded labels ----------
# HDE Governance §6.1.2 (the label set) and §6.2 ("canonical route class"; the
# dashboard binding). The production factory's line carries the six keys below plus
# the vocabulary labels ``outcome`` and ``rails_state``, and ``route`` carries the
# route class of the matched rule. HDE Governance §3.2 freezes every request-scoped
# closed-rails refusal log at the seven keys {at, route, status, duration_ms,
# idempotence_hash, release_id, correlation_id}: the lines of the six rules whose
# handlers can answer the governed rails-closed token ERR_WRITER_RAILS_CLOSED
# (adapter/http_reader.py: the canonical probe, the forced database-unavailable
# diagnostic, the admin diagnostic writer and the three dev conjunction routes) keep
# the six keys, whatever the method, status, posture or rails state. In a
# production-like posture only the canonical refusal probe /ops/rails/refusal
# reaches its handler; the other five are refused before it.
REQUEST_LINE_KEYS = frozenset({"at", "route", "status", "duration_ms", "idempotence_hash", "release_id"})
LABELLED_LINE_KEYS = REQUEST_LINE_KEYS | {"outcome", "rails_state"}
REFUSAL_RULES = frozenset(
    {
        "/ops/rails/refusal",
        "/ops/db/unavailable",
        "/ops/writer/diagnostic",
        "/dev/writer/conjunction",
        "/dev/sampler/conjunction",
        "/dev/reader/conjunction",
    }
)


def rails_state_of(environ) -> str:
    """HDE Governance §3.2: rails are closed when SAFE_MODE != 0 or ALLOW_NETWORK != 1.

    ``environ`` is the mapping the factory's environment guard checked.
    """
    if environ.get("SAFE_MODE") == "0" and environ.get("ALLOW_NETWORK") == "1":
        return "open"
    return "closed"


def _outcome(resp) -> str:
    """The response's outcome class (HDE Governance §6.1.2's four values).

    Below 400 ``ok``; 4xx ``usage`` (the request as sent cannot be served); 5xx with
    the governed error envelope's media type ``typed``; any other 5xx ``transport``
    (no governed typed body reached the client, such as Flask's default 500 page).
    """
    status = resp.status_code
    if status < 400:
        return "ok"
    if status < 500:
        return "usage"
    return "typed" if resp.mimetype == "application/json" else "transport"
# --- end HDE-EPIC044 WU-PR-12 labels ---

# Allowlisted short route names
_ALLOWED_ROUTES = {"reader","aux_narrative","internal_readyz","startup"}

def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")

def _route_name():
    ep = (request.endpoint or "")
    short = ep.split(".", 1)[0] if "." in ep else ep
    return short if short in _ALLOWED_ROUTES else short or "unknown"

def _emit_line(app, line: str):
    # Append to app-configured sink list if present
    sink = app.config.get("LOG_SINK")
    if isinstance(sink, list):
        sink.append(line)
    _LOG.info(line)

def install(app, *, echo_correlation_id: bool = True, rails_state: str | None = None):
    """Install keys-only request logging on ``app``.

    ``echo_correlation_id`` keeps the alternate factory's behaviour (read
    ``X-Correlation-Id`` and echo it on every response). The production factory
    passes ``False``: no header is read for it and no response header is added
    (HDE-EPIC044 WU-PR-08; HDE Governance §2.3), and the same keys-only line is
    emitted.

    ``rails_state`` (HDE-EPIC044 WU-PR-12) is given by the production factory, from
    ``rails_state_of`` on the mapping its guard checked. With it, ``route`` carries
    the matched rule's route class and every line outside ``REFUSAL_RULES`` gains
    ``outcome`` and ``rails_state``. Without it (the alternate factory) the line is
    unchanged.
    """

    @app.before_request
    def _start_timer_and_cid():
        g._t0 = time.perf_counter()
        if echo_correlation_id:
            g._cid = request.headers.get("X-Correlation-Id") or uuid.uuid4().hex

    @app.after_request
    def _keys_only_after(resp):
        if echo_correlation_id:
            # Echo correlation id (alternate factory only)
            resp.headers["X-Correlation-Id"] = g.get("_cid", "")
        # Keys-only JSON line (no bodies, no headers mirrored)
        duration_ms = int((time.perf_counter() - g.get("_t0", time.perf_counter())) * 1000)
        override = getattr(g, "_log_override", None)
        obj = {
            "at": _now_iso(),
            "route": _route_name(),
            "status": resp.status_code,
            "duration_ms": duration_ms,
            "idempotence_hash": getattr(g, "_idempotence_hash", ""),
            "release_id": app.config.get("RELEASE_ID", ""),
        }
        if override:
            allowed = {"route", "status", "duration_ms", "idempotence_hash", "release_id"}
            for key, value in override.items():
                if key in allowed:
                    obj[key] = value
        if rails_state is not None:
            # HDE-EPIC044 WU-PR-12: the route class of the matched rule, never the raw
            # URL (C-06); refusal-capable rules keep the six keys (HDE Governance §3.2).
            rule = request.url_rule.rule if request.url_rule is not None else None
            obj["route"] = _vocabulary.route_class(rule)
            if rule not in REFUSAL_RULES:
                obj["outcome"] = _outcome(resp)
                obj["rails_state"] = rails_state
        line = json.dumps(obj, separators=(",",":"), sort_keys=True)
        _emit_line(app, line)
        return resp

def log_startup_line(app, status: int = 0):
    """Emit one keys-only line during startup checks (no bodies)."""
    obj = {
        "at": _now_iso(),
        "route": "startup",
        "status": status,
        "duration_ms": 0,
        "idempotence_hash": "",
        "release_id": app.config.get("RELEASE_ID", ""),
    }
    line = json.dumps(obj, separators=(",",":"), sort_keys=True)
    _emit_line(app, line)


# --- HDE-EPIC044 WU-PR-08: process logging and boundary redaction ------------------
# HDE Mechanics Guide §32.4 ("Keys-only logs ... secrets always REDACTED"); HDE
# Governance §5.2.4; PF09.7 HDE-COAG001.2 ("enforce redaction for any key-like header
# or token") and HDE-COAG001.6 ("enforce redaction at the logger boundary"). The
# production factory calls configure_process_logging() once per process: one handler
# on the root logger writes records below WARNING to the process's standard output and
# WARNING and above to its standard error (HDE-CRD-0005 S12: the platform classifies a
# line by its stream), logger engine.app emits the keys-only request line at INFO, and
# one RedactionFilter sits on every handler
# present, so every record is redacted whatever logger wrote it, exception text
# included. Limits: output not written through logging is not redacted; a handler
# added after installation is not filtered; payload text inside an exception message
# is not recognized as PII; a short secret value is redacted wherever it occurs.

REDACTED = "REDACTED"
_SCHEME_CREDENTIAL = re.compile(r"(?i)\b(bearer|basic|digest|token)\s+[A-Za-z0-9._~+/=-]+")
_KEY_LIKE_FIELD = re.compile(
    r"(?i)\b(authorization|proxy-authorization|cookie|set-cookie|x-api-key|x-api-token|x-auth-token"
    r"|api[-_]?key|access[-_]?token|auth[-_]?token|secret|password|passwd|token)\b"
    r"(\"?\s*[:=]\s*)(\"?)[^\s\",;&]+"
)
_URL_USERINFO = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://[^\s/:@]+:)[^\s/@]+@")
_PROCESS_HANDLER_MARK = "_hde_process_stream_handler"


def redact_text(text: str, redact_keys) -> str:
    """Remove secret values and key-like credentials from ``text``.

    In order: the current non-empty value of each key in ``redact_keys`` read from
    the process environment, longest first, every occurrence; scheme credentials
    (Bearer, Basic, Digest, Token); key-like headers and fields; URL userinfo
    passwords. Each match becomes ``REDACTED``; names and separators are kept.
    """
    values = sorted({os.environ.get(key) or "" for key in redact_keys} - {""}, key=len, reverse=True)
    for value in values:
        text = text.replace(value, REDACTED)
    text = _SCHEME_CREDENTIAL.sub(lambda m: f"{m.group(1)} {REDACTED}", text)
    text = _KEY_LIKE_FIELD.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}{REDACTED}", text)
    text = _URL_USERINFO.sub(lambda m: f"{m.group(1)}{REDACTED}@", text)
    return text


class RedactionFilter(logging.Filter):
    """Redact every record a handler emits: message, exception text, stack."""

    def __init__(self, redact_keys) -> None:
        super().__init__()
        self.redact_keys = tuple(redact_keys)

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # a malformed format call still yields a redacted record
            message = str(record.msg)
        record.msg = redact_text(message, self.redact_keys)
        record.args = ()
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact_text(record.exc_text, self.redact_keys)
        if record.stack_info:
            record.stack_info = redact_text(record.stack_info, self.redact_keys)
        return True


class _ProcessStreamHandler(logging.Handler):
    """Writes each record to one of the process's own streams, chosen from the
    record's level at each emission: below ``WARNING`` to standard output (file
    descriptor 1), ``WARNING`` and above to standard error (file descriptor 2).
    Never to a stream another component substituted for ``sys.stdout`` or
    ``sys.stderr``. The choice reads only the record, and ``Handler.handle``
    holds the handler's lock around ``emit``, so concurrent records cannot
    exchange streams."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = self.format(record)
            stream = sys.__stdout__ if record.levelno < logging.WARNING else sys.__stderr__
            stream.write(message + "\n")
            stream.flush()
        except RecursionError:
            raise
        except Exception:
            self.handleError(record)


def configure_process_logging(redact_keys) -> logging.Handler:
    """Idempotent process logging for the production factory; returns its handler."""
    root = logging.getLogger()
    handler = next((h for h in root.handlers if getattr(h, _PROCESS_HANDLER_MARK, False)), None)
    if handler is None:
        handler = _ProcessStreamHandler()
        setattr(handler, _PROCESS_HANDLER_MARK, True)
        handler.setFormatter(logging.Formatter("%(message)s"))
        root.addHandler(handler)
    _LOG.setLevel(logging.INFO)

    redaction = next(
        (f for f in handler.filters if isinstance(f, RedactionFilter)),
        None,
    ) or RedactionFilter(redact_keys)
    handlers = list(root.handlers)
    for logger in list(logging.Logger.manager.loggerDict.values()):
        if isinstance(logger, logging.Logger):
            handlers.extend(logger.handlers)
    from flask.logging import default_handler

    handlers.append(default_handler)
    for each in handlers:
        if not any(isinstance(f, RedactionFilter) for f in each.filters):
            each.addFilter(redaction)
    return handler
# --- end HDE-EPIC044 WU-PR-08 ---
