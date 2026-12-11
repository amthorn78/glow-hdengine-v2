"""HDE-EPIC044 WU-PR-12 acceptance item 1: the production factory's request line
carries only the vocabulary's bounded labels and bounded values, and no
closed-rails refusal line carries a key outside HDE Governance §3.2's seven.

The line (``adapter/logging_filter.py``) carries the six keys of WU-PR-08 plus the
labels ``outcome`` and ``rails_state``; ``route`` carries the matched rule's route
class (``engine/ops/metrics_vocabulary.py``). The lines of the rules whose handlers
can answer the governed rails-closed token keep the six keys. The application is
the production factory under the deployed posture, built as the repository's tests
build it (``tests/support/deployed_env.py``), and under its ``dev``, ``test`` and
``local`` postures, where every refusal rule is driven to the token: the
conjunction routes with their ordinary request naming two persons, and the admin
diagnostic writer and the dev writer with a retired transport key present, as
``tests/adapter/test_diagnostic_writer.py`` sets it. Every request below is one the
factory serves (HDE-EPIC044 WU-PR-12 lineage review v1.0, F-1).
"""

from __future__ import annotations

import json

import pytest

import adapter.http_reader as http_reader
from adapter import logging_filter
from adapter.factory import create_app
from engine.ops import metrics_vocabulary as vocabulary
from tests.support.deployed_env import deployed_environ

# HDE Governance §3.2, "Refusal log allow-list (frozen)".
REFUSAL_ALLOW_LIST = frozenset(
    {"at", "route", "status", "duration_ms", "idempotence_hash", "release_id", "correlation_id"}
)
RAILS_CLOSED_TOKEN = "ERR_WRITER_RAILS_CLOSED"
LABELS = ("route", "outcome", "rails_state")
EXTRA_REQUESTS = (
    ("GET", "/no-such-route", None),
    ("TRACE", "/api/reader", None),  # a method no rule names
    ("GET", "/api/compat/v1/anything", None),  # an unmatched compat subpath
)
# The conjunction routes' ordinary request names two persons; without them each
# answers 422 before its refusal branch (HDE-EPIC044 WU-PR-12 lineage review F-1).
PERSONS = "?a_user_id=00000000-0000-4000-8000-000000000001&b_user_id=00000000-0000-4000-8000-000000000002"
CONJUNCTION_RULES = ("/dev/reader/conjunction", "/dev/sampler/conjunction", "/dev/writer/conjunction")
ADMIN_TOKEN = "admin-token"


def _line_problems(record: dict, rule: str | None) -> list[str]:
    """Every way ``record`` departs from the production line's contract."""

    problems = []
    refusal = rule in logging_filter.REFUSAL_RULES
    expected = logging_filter.REQUEST_LINE_KEYS if refusal else logging_filter.LABELLED_LINE_KEYS
    if set(record) != expected:
        problems.append(f"keys:{sorted(set(record) ^ expected)}")
    if refusal and not set(record) <= REFUSAL_ALLOW_LIST:
        problems.append("refusal_keys")
    if record.get("route") not in vocabulary.ROUTE_CLASSES:
        problems.append("route_class")
    try:
        vocabulary.check_labels({name: record[name] for name in LABELS if name in record})
    except ValueError as exc:
        problems.append(str(exc))
    return problems


def _production_app(monkeypatch, **extra: str):
    monkeypatch.setenv("APP_ENV", "prod")
    app = create_app(environ=deployed_environ("prod", **extra))
    app.config["LOG_SINK"] = []
    return app


def _dev_app(monkeypatch, posture: str = "dev"):
    monkeypatch.setenv("APP_ENV", posture)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = create_app()
    app.config["LOG_SINK"] = []
    return app


def _send(app, method: str, path: str, **kwargs):
    sink = app.config["LOG_SINK"]
    before = len(sink)
    response = app.test_client().open(path, method=method, **kwargs)
    return response, [json.loads(line) for line in sink[before:]]


def _sweep(app):
    """Every method of every rule of the URL map, then the extra requests."""

    cases = []
    for rule in sorted(app.url_map.iter_rules(), key=lambda r: (r.rule, r.endpoint)):
        path = rule.rule.replace("<path:filename>", "x.txt")
        cases += [(method, path, rule.rule) for method in sorted(rule.methods)]
    cases += [(method, rule + PERSONS, rule) for rule in CONJUNCTION_RULES for method in ("GET", "HEAD")]
    rows = []
    for method, path, rule in [*cases, *EXTRA_REQUESTS]:
        response, lines = _send(app, method, path)
        rows.append((method, path, rule, response, lines))
    return rows


def _retired_bridge_rows(monkeypatch, posture: str = "dev"):
    """The two retired-bridge refusals: the admin diagnostic writer and the dev
    writer, with a retired transport key present (``tests/adapter/test_diagnostic_writer.py``)."""

    monkeypatch.setenv("HDE_TEST_TOKEN_ADMIN", ADMIN_TOKEN)
    monkeypatch.setenv("DB_BRIDGE_URL", "")
    app = _dev_app(monkeypatch, posture)
    writer_headers = {"Authorization": f"Bearer {ADMIN_TOKEN}", "Content-Type": "application/json; charset=utf-8"}
    requests = (
        ("POST", "/ops/writer/diagnostic", "/ops/writer/diagnostic", {"data": "{}", "headers": writer_headers}),
        ("GET", "/dev/writer/conjunction" + PERSONS, "/dev/writer/conjunction", {}),
    )
    rows = []
    for method, path, rule, kwargs in requests:
        response, lines = _send(app, method, path, **kwargs)
        rows.append((method, path, rule, response, lines))
    return rows


def _code(response) -> str | None:
    body = response.get_json(silent=True)
    return body.get("code") if isinstance(body, dict) else None


@pytest.mark.parametrize("posture", ["prod", "dev"])
def test_every_request_emits_one_line_within_the_contract(monkeypatch, posture):
    """T1-1: one request line per request; its keys are the labelled set, or the six
    keys exactly for a refusal-capable rule; every label value is bounded."""

    app = _production_app(monkeypatch) if posture == "prod" else _dev_app(monkeypatch)
    rows = _sweep(app)
    assert len(rows) > 50
    for method, path, rule, response, lines in rows:
        assert len(lines) == 1, (method, path, len(lines))
        assert _line_problems(lines[0], rule) == [], (method, path, response.status_code, lines[0])
        assert lines[0]["status"] == response.status_code


@pytest.mark.parametrize("posture", ["prod", "dev", "test", "local"])
def test_no_refusal_line_carries_a_key_outside_the_seven(monkeypatch, posture):
    """T1-2: every response answering the governed rails-closed token comes from a
    refusal rule, and its line keeps keys inside HDE Governance §3.2's seven; in the
    development postures every refusal rule is driven to the token, so the set is
    exactly the rules whose handlers answer it."""

    if posture == "prod":
        rows = _sweep(_production_app(monkeypatch))
    else:
        rows = _sweep(_dev_app(monkeypatch, posture)) + _retired_bridge_rows(monkeypatch, posture)
    refusals = [row for row in rows if _code(row[3]) == RAILS_CLOSED_TOKEN]
    for method, path, rule, _response, lines in refusals:
        assert rule in logging_filter.REFUSAL_RULES, (method, path)
        assert set(lines[0]) == logging_filter.REQUEST_LINE_KEYS, (method, path, lines[0])
        assert set(lines[0]) <= REFUSAL_ALLOW_LIST, (method, path, lines[0])
    served = {row[2] for row in refusals}
    if posture == "prod":
        assert served == {"/ops/rails/refusal"}
    else:
        assert served == logging_filter.REFUSAL_RULES


ROUTE_CLASS_CASES = (
    ("POST", "/api/reader", "/api/reader"),
    ("GET", "/api/reader", "/api/reader"),
    ("GET", "/api/compat/v1", "/api/compat/v1"),
    ("GET", "/internal/version", "/internal/version"),
    ("GET", "/ops/rails/refusal", "/ops/rails/refusal"),
    ("GET", "/healthz", "/healthz"),
    ("GET", "/readyz", "/readyz"),
    ("GET", "/reader", "/_other"),
    ("GET", "/aux/narrative", "/_other"),
    ("GET", "/api/aux/narrative", "/_other"),
    ("GET", "/ops/probe/env", "/_other"),
    ("GET", "/no-such-route", "/_other"),
    ("TRACE", "/api/reader", "/_other"),
    ("GET", "/api/compat/v1/anything", "/_other"),
)


@pytest.mark.parametrize(("method", "path", "route"), ROUTE_CLASS_CASES)
def test_route_class_of_each_request(monkeypatch, method, path, route):
    """T1-3: the class comes from the matched rule; ``/internal/version`` and the
    dev ``/reader`` no longer share a value."""

    _response, lines = _send(_production_app(monkeypatch), method, path)
    assert lines[0]["route"] == route


def test_the_four_outcomes_on_real_requests(monkeypatch):
    """T1-4: ok, usage, typed (a Reader request whose database is unreachable) and
    transport (an unhandled exception's default page)."""

    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = _production_app(monkeypatch)
    _r, ok = _send(app, "GET", "/healthz")
    _r, usage = _send(app, "GET", "/no-such-route")
    body = json.dumps(
        {"a_id": "00000000-0000-4000-8000-000000000001", "b_id": "00000000-0000-4000-8000-000000000002"}
    )
    typed_response, typed = _send(
        app, "POST", "/api/reader?v=1", data=body, headers={"Content-Type": "application/json; charset=utf-8"}
    )

    def _raise():
        raise RuntimeError("forced")

    with monkeypatch.context() as patch:
        patch.setattr(http_reader, "_build_internal_version_payload", _raise)
        transport_response, transport = _send(app, "GET", "/internal/version")
    assert (ok[0]["status"], ok[0]["outcome"]) == (200, "ok")
    assert (usage[0]["status"], usage[0]["outcome"]) == (404, "usage")
    assert (typed_response.status_code, typed_response.mimetype) == (503, "application/json")
    assert typed[0]["outcome"] == "typed"
    assert (transport_response.status_code, transport_response.mimetype) == (500, "text/html")
    assert transport[0]["outcome"] == "transport"
    for lines, rule in ((ok, "/healthz"), (usage, None), (typed, "/api/reader"), (transport, "/internal/version")):
        assert _line_problems(lines[0], rule) == []


def test_rails_state_comes_from_the_checked_mapping(monkeypatch):
    """T1-5: closed rails read ``closed``; SAFE_MODE=0 with ALLOW_NETWORK=1 reads ``open``."""

    _r, closed = _send(_production_app(monkeypatch), "GET", "/healthz")
    _r, opened = _send(_production_app(monkeypatch, SAFE_MODE="0", ALLOW_NETWORK="1"), "GET", "/healthz")
    assert closed[0]["rails_state"] == "closed"
    assert opened[0]["rails_state"] == "open"
    assert logging_filter.rails_state_of({}) == "closed"
    assert logging_filter.rails_state_of({"SAFE_MODE": "0", "ALLOW_NETWORK": "0"}) == "closed"


GOOD_LINE = {
    "at": "2026-12-10T00:00:00Z",
    "duration_ms": 1,
    "idempotence_hash": "",
    "outcome": "ok",
    "rails_state": "closed",
    "release_id": "",
    "route": "/api/reader",
    "status": 200,
}
GOOD_REFUSAL = {key: GOOD_LINE[key] for key in logging_filter.REQUEST_LINE_KEYS} | {
    "route": "/ops/rails/refusal",
    "status": 503,
}


@pytest.mark.parametrize(
    ("record", "rule"),
    [
        (GOOD_LINE | {"correlation_id": "c0ffee"}, "/api/reader"),
        (GOOD_LINE | {"user": "x"}, "/api/reader"),
        (GOOD_LINE | {"outcome": "error"}, "/api/reader"),
        (GOOD_LINE | {"rails_state": "half"}, "/api/reader"),
        (GOOD_LINE | {"route": "/api/reader?v=1"}, "/api/reader"),
        (GOOD_LINE | {"route": "reader_api"}, "/api/reader"),
        (GOOD_REFUSAL | {"outcome": "typed"}, "/ops/rails/refusal"),
    ],
)
def test_the_line_check_refuses_each_deviation(record, rule):
    """T1-6: a line with any other key or a value outside its enumeration fails."""

    assert _line_problems(GOOD_LINE, "/api/reader") == []
    assert _line_problems(GOOD_REFUSAL, "/ops/rails/refusal") == []
    assert _line_problems(record, rule) != []
