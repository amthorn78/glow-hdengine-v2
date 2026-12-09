"""HDE-EPIC044 WU-PR-08 acceptance item 5: the production factory's central step.

HDE Governance §2.3 ("Writers and errors: no-store; no ETag"); Specification R-08 /
AC-08; Audit EC-08; RK-11. The matrix covers every path the production factory's
URL map serves, under the production posture, with every method the map names plus
TRACE, an unknown path and a forced unhandled exception (a real 500: the app is not
in testing mode, so the exception is not propagated). A second app from the same
factory, with the step removed, shows that the step changes no body and no header
other than Cache-Control and ETag.
"""

from __future__ import annotations

import pytest

import adapter.http_reader as http_reader
from adapter.factory import WRITER_ENDPOINTS, create_app
from engine.db.adapter import RETIRED_DB_TRANSPORT_KEYS
from tests.support.deployed_env import deployed_environ

EXTRA_METHOD = "TRACE"
UNKNOWN_PATH = "/no-such-route"
FORCED_PATH = "/internal/version"
STEP_NAME = "_no_store_on_errors_and_writers"


@pytest.fixture
def production_posture(monkeypatch):
    for key, value in {"APP_ENV": "prod", "SAFE_MODE": "1", "ALLOW_NETWORK": "0"}.items():
        monkeypatch.setenv(key, value)
    for key in ("ENGINE_ENV", "DATABASE_URL", *RETIRED_DB_TRANSPORT_KEYS):
        monkeypatch.delenv(key, raising=False)


def _apps():
    with_step = create_app(environ=deployed_environ("prod"))
    without_step = create_app(environ=deployed_environ("prod"))
    funcs = without_step.after_request_funcs[None]
    assert [f.__name__ for f in funcs].count(STEP_NAME) == 1
    without_step.after_request_funcs[None] = [f for f in funcs if f.__name__ != STEP_NAME]
    return with_step, without_step


def _requests(app):
    rules = list(app.url_map.iter_rules())
    paths = sorted({rule.rule.replace("<path:filename>", "matrix-probe") for rule in rules})
    methods = sorted({m for rule in rules for m in rule.methods} | {EXTRA_METHOD})
    return [(path, method) for path in paths for method in methods] + [(UNKNOWN_PATH, "GET")]


def _endpoint(app, path, method):
    try:
        return app.url_map.bind("localhost").match(path, method=method)[0]
    except Exception:
        return None


def _headers_without(response, *names):
    lowered = {name.lower() for name in names}
    return sorted((k, v) for k, v in response.headers.items() if k.lower() not in lowered)


def _assert_no_store(response, label):
    assert response.headers.getlist("Cache-Control") == ["no-store"], label
    assert "ETag" not in response.headers, label


def test_writer_endpoints_exist_and_none_is_a_reader_compat_aux_or_version_endpoint(production_posture):
    app = create_app(environ=deployed_environ("prod"))
    endpoints = {rule.endpoint for rule in app.url_map.iter_rules()}
    assert WRITER_ENDPOINTS <= endpoints
    for endpoint in WRITER_ENDPOINTS:
        assert "writer" in endpoint
    forbidden = {"reader_api.reader_post", "reader_v1.reader_v1", "reader_v1.aux_narrative", "reader_v1.internal_version"}
    assert not WRITER_ENDPOINTS & forbidden
    assert not any(endpoint.startswith("compat.") for endpoint in WRITER_ENDPOINTS)


def test_every_error_and_writer_response_is_no_store_without_etag(production_posture):
    app, bare = _apps()
    client, bare_client = app.test_client(), bare.test_client()
    asserted = 0
    requests = _requests(app)
    assert len(requests) >= 100
    for path, method in requests:
        response = client.open(path, method=method)
        bare_response = bare_client.open(path, method=method)
        label = f"{method} {path} {response.status_code}"
        # The step changes no body and no header other than Cache-Control and ETag.
        assert response.status_code == bare_response.status_code, label
        assert response.get_data() == bare_response.get_data(), label
        assert _headers_without(response, "Cache-Control", "ETag") == _headers_without(
            bare_response, "Cache-Control", "ETag"
        ), label
        if response.status_code >= 400 or _endpoint(app, path, method) in WRITER_ENDPOINTS:
            _assert_no_store(response, label)
            asserted += 1
    assert asserted >= 100


def test_forced_unhandled_exception_yields_a_no_store_500_with_flasks_body(production_posture, monkeypatch):
    app, bare = _apps()
    assert app.testing is False

    def _raise():
        raise RuntimeError("forced unhandled exception")

    monkeypatch.setattr(http_reader, "_build_internal_version_payload", _raise)
    response = app.test_client().get(FORCED_PATH)
    bare_response = bare.test_client().get(FORCED_PATH)
    assert response.status_code == bare_response.status_code == 500
    _assert_no_store(response, "forced 500")
    assert bare_response.headers.get("Cache-Control") is None  # F-04: the gap this step closes
    assert response.get_data() == bare_response.get_data()  # Flask's default body, unchanged
    assert response.mimetype == "text/html"


def test_writer_route_automatic_options_is_no_store(production_posture):
    response = create_app(environ=deployed_environ("prod")).test_client().open(
        "/dev/writer/conjunction", method="OPTIONS"
    )
    assert response.status_code == 200
    _assert_no_store(response, "OPTIONS /dev/writer/conjunction")


def test_success_reader_aux_and_version_responses_keep_their_headers(production_posture):
    """No success response outside the writer set is touched by the step."""
    app, bare = _apps()
    for path, method in (("/internal/version", "GET"), ("/internal/version", "HEAD"), ("/aux/narrative", "GET")):
        response = app.test_client().open(path, method=method)
        bare_response = bare.test_client().open(path, method=method)
        assert response.status_code < 400
        assert sorted(response.headers.items()) == sorted(bare_response.headers.items())
