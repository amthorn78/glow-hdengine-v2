import time, uuid, json
import os
import re
import sys
from datetime import datetime, timezone
import logging
from flask import request, g

# Canonical logger
_LOG = logging.getLogger("engine.app")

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

def install(app, *, echo_correlation_id: bool = True):
    """Install keys-only request logging on ``app``.

    ``echo_correlation_id`` keeps the alternate factory's behaviour (read
    ``X-Correlation-Id`` and echo it on every response). The production factory
    passes ``False``: no header is read for it and no response header is added
    (HDE-EPIC044 WU-PR-08; HDE Governance §2.3), and the same keys-only line is
    emitted.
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
# on the root logger writes to the process's standard error, logger engine.app emits
# the keys-only request line at INFO, and one RedactionFilter sits on every handler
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
_PROCESS_HANDLER_MARK = "_hde_process_stderr_handler"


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


class _ProcessStderrHandler(logging.StreamHandler):
    """Writes to the process's standard error (file descriptor 2), resolved at each
    emission, never to a stream another component substituted for ``sys.stderr``."""

    def __init__(self) -> None:
        super().__init__(stream=sys.__stderr__)

    @property
    def stream(self):  # type: ignore[override]
        return sys.__stderr__

    @stream.setter
    def stream(self, value) -> None:  # the stream is always the process's own
        pass


def configure_process_logging(redact_keys) -> logging.Handler:
    """Idempotent process logging for the production factory; returns its handler."""
    root = logging.getLogger()
    handler = next((h for h in root.handlers if getattr(h, _PROCESS_HANDLER_MARK, False)), None)
    if handler is None:
        handler = _ProcessStderrHandler()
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
