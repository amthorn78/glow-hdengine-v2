import json
import os

from adapter.factory import create_app as create_production_app
from adapter.logging_filter import LABELLED_LINE_KEYS, rails_state_of
from adapter.wsgi import create_app
from tests.support.pr04_fixtures import build_bundle, build_pack, inject_seams

ALLOW_KEYS = {"at","route","status","duration_ms","idempotence_hash","release_id"}
_SENSITIVE_HEADERS = {
    "X-Correlation-Id": "abc123",
    "X-Invocation-Id": "INV-aaaaaaaaaaaaaaaa",
    "Authorization": "Bearer secret",
    "Cookie": "id=1",
    "Proxy-Authorization": "Basic sss",
    "X-Api-Token": "tok",
}
_READER = "/reader?v=1&a=fixtures/charts/alice.json&b=fixtures/charts/bob.json&a_tz=Africa/Cairo&b_tz=Africa/Cairo"


def test_production_factory_keys_only_log_and_no_cid_echo(monkeypatch, tmp_path):
    """HDE-EPIC044 WU-PR-08 (item 8): the production factory installs keys-only
    request logging; its installation echoes no X-Correlation-Id header.
    HDE-EPIC044 WU-PR-12: its line carries the vocabulary labels, and ``route`` the
    matched rule's route class (``GET /reader`` is outside the named classes)."""
    monkeypatch.setenv("APP_ENV", "dev")
    inject_seams(monkeypatch, build_bundle(tmp_path), build_pack(tmp_path))
    app = create_production_app()
    sink = []
    app.config["LOG_SINK"] = sink
    app.config["RELEASE_ID"] = "rel_production_line"
    with app.test_client() as c:
        r = c.get(_READER, headers=_SENSITIVE_HEADERS)
        assert r.status_code == 200
        assert "X-Correlation-Id" not in r.headers
    assert len(sink) >= 1
    rec = json.loads(sink[-1])
    assert set(rec.keys()) == LABELLED_LINE_KEYS
    assert rec["route"] == "/_other"
    assert rec["outcome"] == "ok"
    assert rec["rails_state"] == rails_state_of(os.environ)
    assert isinstance(rec["duration_ms"], int)
    assert rec["release_id"] == "rel_production_line"
    line = sink[-1]
    for value in _SENSITIVE_HEADERS.values():
        assert value not in line


def test_keys_only_log_and_redactions_and_echo_cid(monkeypatch, tmp_path):
    """The alternate factory (adapter.wsgi) keeps its correlation-ID echo."""
    # The fixture reader route serves an eligible pair only against an admitted
    # release; inject the synthetic complete release through the same seam every
    # positive PR04 test uses. The subject here is the keys-only log line and the
    # header redactions, not admission.
    inject_seams(monkeypatch, build_bundle(tmp_path), build_pack(tmp_path))
    app = create_app()
    sink = []
    app.config["LOG_SINK"] = sink
    app.config["ENGINE_TAG"] = "Isis6"
    app.config["RELEASE_ID"] = "rel_abc123"

    with app.test_client() as c:
        # Send sensitive headers (must never appear in log line)
        r = c.get(
            "/reader?v=1&a=fixtures/charts/alice.json&b=fixtures/charts/bob.json&a_tz=Africa/Cairo&b_tz=Africa/Cairo",
            headers={
                "X-Correlation-Id": "abc123",
                "X-Invocation-Id": "INV-aaaaaaaaaaaaaaaa",
                "Authorization": "Bearer secret",
                "Cookie": "id=1",
                "Proxy-Authorization": "Basic sss",
                "X-Api-Token": "tok",
            },
        )
        assert r.status_code in (200, 304, 401, 200)
        # Echo header present:
        assert r.headers.get("X-Correlation-Id") == "abc123"

    # One keys-only line captured
    assert len(sink) >= 1
    rec = json.loads(sink[-1])
    assert set(rec.keys()) == ALLOW_KEYS
    assert rec["route"] in ("adapter.http_reader.reader", "reader", "reader_v1", "unknown")
    assert isinstance(rec["duration_ms"], int)
    assert rec["idempotence_hash"] == ""
    assert rec["release_id"] == "rel_abc123"
    # Sensitive names should not be present as keys
    bad_keys = {"authorization","cookie","proxy-authorization","x-api-token","set-cookie"}
    assert not (set(k.lower() for k in rec.keys()) & bad_keys)
