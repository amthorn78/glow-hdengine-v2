"""HDE-EPIC044 WU-PR-08 acceptance item 6, in-process: a log scan of the production
factory with planted secret values in the environment, in request headers, in an
exception message and in a Reader request body finds none of them.

HDE Mechanics Guide §32.4; HDE Governance §5.2.4; PF09.7 HDE-COAG001.2 and .6. The
streams scanned are file descriptors 1 and 2: the process handler writes the request
lines, below WARNING, to descriptor 1 and Flask's logged exception to descriptor 2
(HDE-CRD-0005 S12). The started service's streams are scanned by
tests/ops/test_production_start_posture.py.
"""

from __future__ import annotations

import json
import logging
import secrets

import pytest

import adapter.http_reader as http_reader
from adapter import logging_filter
from adapter.factory import create_app
from engine.db.adapter import RETIRED_DB_TRANSPORT_KEYS
from tests.support.deployed_env import deployed_environ

# HDE-EPIC044 WU-PR-12: the production line's two key sets, defined once.
LINE_KEY_SETS = (logging_filter.REQUEST_LINE_KEYS, logging_filter.LABELLED_LINE_KEYS)


@pytest.fixture
def planted(monkeypatch):
    values = {name: "pl" + secrets.token_hex(12) for name in (
        "hd_api_key", "geo_api_key", "db_password", "base_host", "bearer", "basic", "x_api_key", "cookie", "body",
    )}
    environment = {
        "HD_API_KEY": values["hd_api_key"],
        "GEO_API_KEY": values["geo_api_key"],
        "DATABASE_URL": f"postgresql://hde:{values['db_password']}@127.0.0.1:1/hde",
        "HD_API_BASE_URL": f"https://{values['base_host']}.invalid/v2",
    }
    for key, value in {"APP_ENV": "prod", "SAFE_MODE": "1", "ALLOW_NETWORK": "0", **environment}.items():
        monkeypatch.setenv(key, value)
    for key in ("ENGINE_ENV", *RETIRED_DB_TRANSPORT_KEYS):
        monkeypatch.delenv(key, raising=False)
    values["database_url"] = environment["DATABASE_URL"]
    values["environment"] = environment
    return values


def _scan(text: str, values: dict) -> list[str]:
    return [name for name, value in values.items() if isinstance(value, str) and value in text]


def test_planted_values_never_reach_the_process_stream(planted, monkeypatch, capfd):
    app = create_app(environ=deployed_environ("prod", **planted["environment"]))
    headers = {
        "Authorization": f"Bearer {planted['bearer']}",
        "Proxy-Authorization": f"Basic {planted['basic']}",
        "X-Api-Key": planted["x_api_key"],
        "Cookie": f"session={planted['cookie']}",
        "X-Correlation-Id": "correlation-probe",
    }
    message = (
        "vendor failure " + planted["hd_api_key"] + " Authorization: Bearer " + planted["bearer"]
        + " dsn " + planted["database_url"]
    )

    def _raise():
        raise RuntimeError(message)  # built at run time: the source line names only the variable

    client = app.test_client()
    capfd.readouterr()
    with monkeypatch.context() as patch:
        patch.setattr(http_reader, "_build_internal_version_payload", _raise)
        forced = client.get("/internal/version", headers=headers)
    body = json.dumps({"a": {"birthdate": planted["body"], "location": planted["body"]}})
    responses = [
        forced,
        client.get("/internal/version", headers=headers),
        client.post("/api/reader?v=1", data=body, headers={**headers, "Content-Type": "application/json"}),
        client.get("/no-such-route", headers=headers),
    ]
    out, err = capfd.readouterr()
    assert forced.status_code == 500
    assert _scan(out + err, planted) == []
    lines = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    assert sum(1 for line in lines if set(line) in LINE_KEY_SETS) == len(responses)
    assert err.count("Exception on /internal/version [GET]") == 1
    assert "REDACTED" in err
    assert all("X-Correlation-Id" not in response.headers for response in responses)


def test_redact_text_classes():
    keys = ("HD_API_KEY",)
    assert logging_filter.redact_text("Authorization: Bearer abc.def-123", ()) == "Authorization: REDACTED REDACTED"
    assert logging_filter.redact_text("x-api-key=k1; Cookie: a=b", ()) == "x-api-key=REDACTED; Cookie: REDACTED"
    assert logging_filter.redact_text("postgresql://u:pw@h:5432/db", ()) == "postgresql://u:REDACTED@h:5432/db"
    assert logging_filter.redact_text('{"password": "p1"}', ()) == '{"password": "REDACTED"}'
    assert logging_filter.redact_text("no secret here", keys) == "no secret here"


def test_redaction_reads_current_values_and_is_idempotent(monkeypatch):
    value = "pl" + secrets.token_hex(8)
    monkeypatch.setenv("GEO_API_KEY", value)
    once = logging_filter.redact_text(f"value {value} and Bearer t1", ("GEO_API_KEY",))
    assert once == "value REDACTED and Bearer REDACTED"
    assert logging_filter.redact_text(once, ("GEO_API_KEY",)) == once


def test_filter_redacts_message_args_exception_and_stack(monkeypatch):
    value = "pl" + secrets.token_hex(8)
    monkeypatch.setenv("HD_API_KEY", value)
    redaction = logging_filter.RedactionFilter(("HD_API_KEY",))
    try:
        raise ValueError("boom " + value)
    except ValueError:
        import sys

        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "key %s", (value,), sys.exc_info())
    record.stack_info = "stack " + value
    assert redaction.filter(record) is True
    formatted = logging.Formatter("%(message)s").format(record)
    assert value not in formatted and value not in record.stack_info
    assert record.args == ()


def test_process_logging_is_idempotent_and_filters_every_handler(capfd):
    root = logging.getLogger()
    first = logging_filter.configure_process_logging(("HD_API_KEY",))
    second = logging_filter.configure_process_logging(("HD_API_KEY",))
    assert first is second
    assert sum(1 for h in root.handlers if getattr(h, "_hde_process_stream_handler", False)) == 1
    # HDE-CRD-0005 S12: below WARNING to descriptor 1, WARNING and above to descriptor 2.
    capfd.readouterr()
    logging.getLogger("engine.app").info("record-below-warning")
    logging.getLogger("engine.app").warning("record-at-warning")
    out, err = capfd.readouterr()
    assert out.splitlines().count("record-below-warning") == 1 and "record-below-warning" not in err
    assert err.splitlines().count("record-at-warning") == 1 and "record-at-warning" not in out
    from flask.logging import default_handler

    for handler in [*root.handlers, default_handler]:
        assert sum(isinstance(f, logging_filter.RedactionFilter) for f in handler.filters) == 1
    assert logging.getLogger("engine.app").level == logging.INFO
