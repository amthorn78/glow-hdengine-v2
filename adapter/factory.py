import os
from collections.abc import Mapping

from flask import Flask, Response, request as _req
from adapter.env_guard import check_process_environment, load_env_key_table
from adapter.http_reader import api_bp, bp  # dev/internal blueprint and the production Reader blueprint
from adapter.logging_filter import (
    configure_process_logging,
    install as install_request_logging,
    rails_state_of,
)
from adapter.probes import attach as attach_probes, blueprint as probes_blueprint
from engine.compat.errors import error_envelope
from engine.presenter.emitter import emit_public
from engine.http.compat_handler import (
    compat_blueprint,
    compat_error_response,
    is_compat_request_path,
)

# HDE-EPIC044 WU-PR-08 (HDE Governance §2.3 "Writers and errors: no-store; no ETag";
# PF09.7 HDE-COAG001.6): the writer-classified endpoints are those of the two writer
# route IDs in adapter/http_reader.py, ops.writer.diagnostic.v1 (POST, HEAD, OPTIONS on
# /ops/writer/diagnostic) and dev.writer.conjunction.v1 (/dev/writer/conjunction). No
# Reader, compat, aux or /internal/version endpoint is a writer: their 200 and HEAD
# cache headers are fixed by HDE Governance §2.3 and stay outside this step.
WRITER_ENDPOINTS = frozenset(
    {
        "reader_v1.diagnostic_writer",
        "reader_v1.diagnostic_writer_head",
        "reader_v1.diagnostic_writer_options",
        "reader_v1.dev_writer_conjunction",
    }
)


def create_app(environ: Mapping[str, str] | None = None):
    """The production app factory (``adapter.factory:create_app()``).

    HDE-EPIC044 WU-PR-08: its first act is the environment allow-list
    (``adapter.env_guard.check_process_environment``) on the real process
    environment; a refusal raises before anything is configured or served. A
    Python caller may pass ``environ`` to check a controlled mapping instead; no
    process environment can reach that argument. Then process logging with
    boundary redaction, keys-only request logging (no correlation-ID echo), and
    one step that sets ``no-store`` and removes ETag on every response with status
    400 or above and on every writer-classified endpoint, changing no body.

    HDE-EPIC044 WU-PR-09: readiness is initialized here, once per call, so once in
    each Gunicorn worker process, from the mapping the guard checked; the probes
    ``GET /healthz`` and ``GET /readyz`` (``adapter/probes.py``) answer from it.

    HDE-EPIC044 WU-PR-12: the request line carries the vocabulary's bounded labels;
    its rails state is read once, here, from the mapping the guard checked.
    """
    checked = os.environ if environ is None else environ
    check_process_environment(checked)
    configure_process_logging(load_env_key_table().redact_keys)
    app = Flask(__name__)
    # Registration order matters: Flask runs app after_request functions in reverse,
    # so the existing _strip_etag_on_internal (registered last, below) runs first,
    # then the no-store step on the final response, then the request line.
    install_request_logging(app, echo_correlation_id=False, rails_state=rails_state_of(checked))

    @app.after_request
    def _no_store_on_errors_and_writers(resp):
        if resp.status_code >= 400 or _req.endpoint in WRITER_ENDPOINTS:
            if resp.headers.getlist("Cache-Control") != ["no-store"]:
                resp.headers["Cache-Control"] = "no-store"
            if "ETag" in resp.headers:
                del resp.headers["ETag"]
        return resp

    attach_probes(app, checked)
    app.register_blueprint(probes_blueprint)  # GET /healthz, GET /readyz; no prefix
    app.register_blueprint(bp, url_prefix="")  # mount at /
    app.register_blueprint(api_bp, url_prefix="/api")  # production Reader: POST /api/reader (PF05 §5.4)
    app.register_blueprint(compat_blueprint)

    def _not_found_envelope_response(status: int, allow: str | None) -> Response:
        # The canonical ERR_NOT_FOUND error_v1 envelope through the presenter,
        # no-store, no ETag, application/json (PF05 §5.2 item 1; §5.5 for compat).
        payload = emit_public(error_envelope("ERR_NOT_FOUND"))
        resp = Response(payload, status=status, mimetype="application/json; charset=utf-8")
        resp.headers["Cache-Control"] = "no-store"
        if allow:
            resp.headers["Allow"] = allow
        resp.headers.pop("ETag", None)
        resp.headers.pop("Content-Encoding", None)
        resp.headers["Content-Length"] = str(len(payload))
        return resp

    @app.errorhandler(404)
    def _governed_not_found(err):  # type: ignore[override]
        # An unknown path, compat or not, answers the governed envelope.
        return _not_found_envelope_response(404, None)

    @app.errorhandler(405)
    def _governed_method_not_allowed(err):  # type: ignore[override]
        if is_compat_request_path(_req.path):
            # PF05 §5.5: a converted compat 405 keeps Flask's Allow as Flask built it.
            return _not_found_envelope_response(405, err.get_response().headers.get("Allow"))
        # Elsewhere the routing Allow is sorted for deterministic bytes.
        return _not_found_envelope_response(405, ", ".join(sorted(err.valid_methods or ())))

    @app.after_request
    def _strip_etag_on_internal(resp):
        if (
            is_compat_request_path(_req.path)
            and resp.status_code in (404, 405)
            and resp.mimetype == "text/html"
        ):
            return compat_error_response(
                resp.status_code,
                allow=resp.headers.get("Allow") if resp.status_code == 405 else None,
            )
        if resp.headers.get("ETag") and _req.path.startswith("/internal/"):
            resp.headers.pop("ETag", None)
        return resp
    return app
