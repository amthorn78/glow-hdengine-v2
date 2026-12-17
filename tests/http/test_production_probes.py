"""HDE-EPIC044 WU-PR-09 acceptance items 1 and 2: the production factory's probes.

``GET /healthz`` and ``GET /readyz`` on ``adapter.factory.create_app`` (HDE Mechanics
Guide §32.3; PF09.7 HDE-COAG001.8; Implementation Audit EC-09).

* Item 1: both probes answer 200 with canonical, numeric-free bodies from the
  shared presenter when ready (UTF-8, no BOM, sorted keys, compact, one LF).
* Item 2: with each readiness prerequisite forced missing in turn, ``/readyz``
  answers 503 and names it, and ``/healthz`` stays 200. Each prerequisite is forced
  through its own holder: the probe module's presenter reference (emitter);
  admission's documented provider seam (manifest; an admission refusal); a working
  directory without the tracked narratives pack (pack, a real input); a
  non-deployed environment without rails (rails, a real input).

Also: the v2 schemas are closed; readiness is held per application (RK-12); the
views recompute nothing at request time (HDE Architecture §3.4); the stopping state
and its one line, in process. The real-server shutdown is
``tests/ops/test_production_probe_shutdown.py``.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import jsonschema
import pytest
from flask import Flask

from adapter import factory, probes
from engine.compat import compute
from engine.config.registry_loader import SchemaValidationError
from engine.narratives import state as narratives_state
from engine.presenter.emitter import emit_public
from tests.support.deployed_env import deployed_environ

ROOT = Path(__file__).resolve().parents[2]
HEALTHZ_SCHEMA = json.loads((ROOT / "adapter/schemas/healthz_v2.schema.json").read_text(encoding="utf-8"))
READYZ_SCHEMA = json.loads((ROOT / "adapter/schemas/readyz_v2.schema.json").read_text(encoding="utf-8"))
FLAGS = ("emitter", "manifest", "pack", "rails")
PINS = {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"}
READY = {"emitter": True, "manifest": True, "pack": True, "rails": True, "status": "ok"}


def _no_numbers(text: str):
    def refuse(token):
        raise AssertionError(f"a JSON number in a probe body: {token}")

    return json.loads(text, parse_int=refuse, parse_float=refuse, parse_constant=refuse)


def _validate(schema, instance) -> None:
    jsonschema.Draft7Validator(schema).validate(instance)


def _ready_app(monkeypatch):
    monkeypatch.setenv("APP_ENV", "prod")
    return factory.create_app(environ=deployed_environ("prod"))


def _assert_probe_headers(response, body: bytes) -> None:
    assert response.headers["Content-Type"] == "application/json; charset=utf-8"
    assert response.headers.getlist("Cache-Control") == ["no-store"]
    assert "ETag" not in response.headers
    assert response.headers["Content-Length"] == str(len(body))


# --- Item 1 ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "schema", "expected"),
    [("/healthz", HEALTHZ_SCHEMA, {"status": "ok"}), ("/readyz", READYZ_SCHEMA, READY)],
)
def test_both_probes_answer_200_with_canonical_numeric_free_bodies(monkeypatch, path, schema, expected):
    client = _ready_app(monkeypatch).test_client()
    response = client.get(path)
    body = response.get_data()
    assert response.status_code == 200
    assert body == emit_public(expected)  # the shared presenter's bytes
    assert not body.startswith(b"\xef\xbb\xbf")
    assert body.endswith(b"\n") and not body.endswith(b"\n\n")
    parsed = _no_numbers(body.decode("utf-8"))
    assert parsed == expected
    assert list(parsed) == sorted(parsed)
    assert body == json.dumps(parsed, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8") + b"\n"
    _validate(schema, parsed)
    _assert_probe_headers(response, body)
    head = client.head(path)
    assert head.status_code == 200 and head.get_data() == b""
    _assert_probe_headers(head, body)


def test_the_v2_schemas_are_closed():
    _validate(HEALTHZ_SCHEMA, {"status": "stopping"})
    _validate(READYZ_SCHEMA, {**READY, "status": "not_ready"})
    for schema, instance in [
        (HEALTHZ_SCHEMA, {"status": "not_ready"}),
        (HEALTHZ_SCHEMA, {"status": "ok", "schema": "v2"}),
        (READYZ_SCHEMA, {**READY, "status": "ready"}),
        (READYZ_SCHEMA, {**READY, "emitter": 1}),
        (READYZ_SCHEMA, {key: value for key, value in READY.items() if key != "rails"}),
    ]:
        with pytest.raises(jsonschema.ValidationError):
            _validate(schema, instance)


# --- Item 2 ------------------------------------------------------------------------


def _assert_not_ready(app, false_flags: set[str], *, canonical: bool = True) -> None:
    client = app.test_client()
    response = client.get("/readyz")
    body = response.get_data()
    parsed = json.loads(body)
    expected = {**{flag: flag not in false_flags for flag in FLAGS}, "status": "not_ready"}
    assert response.status_code == 503
    assert parsed == expected  # the same body shape; the false flag names the prerequisite
    _validate(READYZ_SCHEMA, parsed)
    assert response.headers["Content-Type"] == "application/json; charset=utf-8"
    assert response.headers.getlist("Cache-Control") == ["no-store"]
    assert "ETag" not in response.headers
    if canonical:
        assert body == emit_public(expected)
    health = client.get("/healthz")
    assert health.status_code == 200 and json.loads(health.get_data()) == {"status": "ok"}


def test_a_presenter_that_does_not_emit_canonical_bytes_makes_emitter_false(monkeypatch):
    real = probes.emit_public
    monkeypatch.setattr(probes, "emit_public", lambda envelope, **kw: real(envelope, **kw)[:-1])
    _assert_not_ready(_ready_app(monkeypatch), {"emitter"}, canonical=False)


def test_an_admitted_release_with_another_release_id_makes_manifest_false(monkeypatch):
    admitted = compute.admitted_bundle()
    monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", lambda: dataclasses.replace(admitted, release_id="0" * 64))
    _assert_not_ready(_ready_app(monkeypatch), {"manifest"})


def test_a_working_directory_without_the_narratives_pack_makes_pack_false(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(narratives_state, "_PACK", None)
    _assert_not_ready(_ready_app(monkeypatch), {"pack"})


def test_the_rails_keys_are_the_key_tables_rail_domain():
    from adapter.env_guard import load_env_key_table

    table = load_env_key_table()
    assert set(probes.RAIL_KEYS) == {name for name, key in table.runtime.items() if key.domain == "rail"}


@pytest.mark.parametrize("rails", [{}, {"SAFE_MODE": "1"}, {"ALLOW_NETWORK": "0"}])
def test_unset_rails_outside_a_deployed_mode_make_rails_false(monkeypatch, rails):
    monkeypatch.setenv("APP_ENV", "dev")
    _assert_not_ready(factory.create_app(environ={"APP_ENV": "dev", **PINS, **rails}), {"rails"})


def test_an_admission_refusal_makes_pack_and_manifest_false(monkeypatch):
    def refuse():
        raise SchemaValidationError("INCOMPLETE_RELEASE_ROSTER", "refused provider")

    monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", refuse)
    _assert_not_ready(_ready_app(monkeypatch), {"pack", "manifest"})


# --- Initialization, per-application state, request time -----------------------------


def test_a_not_ready_build_writes_one_keys_only_line_and_a_ready_build_none(monkeypatch, capfd):
    monkeypatch.setenv("APP_ENV", "dev")
    capfd.readouterr()
    factory.create_app(environ={"APP_ENV": "dev", **PINS})
    not_ready = capfd.readouterr().out.splitlines()
    line = emit_public({**READY, "rails": False, "status": "not_ready"}).decode("utf-8").rstrip("\n")
    assert not_ready.count(line) == 1
    _ready_app(monkeypatch)
    out, err = capfd.readouterr()
    assert '"status":"not_ready"' not in out + err


def test_readiness_is_held_per_application(monkeypatch):
    ready = _ready_app(monkeypatch)
    monkeypatch.setenv("APP_ENV", "dev")
    not_ready = factory.create_app(environ={"APP_ENV": "dev", **PINS})
    assert ready.extensions[probes.EXTENSION] is not not_ready.extensions[probes.EXTENSION]
    assert not_ready.test_client().get("/readyz").status_code == 503
    assert ready.test_client().get("/readyz").status_code == 200


def test_the_probes_recompute_nothing_at_request_time(monkeypatch):
    app = _ready_app(monkeypatch)
    client = app.test_client()
    before = {path: client.get(path).get_data() for path in ("/healthz", "/readyz")}

    def boom(*args, **kwargs):
        raise AssertionError("called at request time")

    for owner, name in [
        (compute, "admitted_bundle"),
        (narratives_state, "get_pack"),
        (probes, "emit_public"),
        (probes, "identity_meta"),
    ]:
        monkeypatch.setattr(owner, name, boom)
    for path, body in before.items():
        response = client.get(path)
        assert (response.status_code, response.get_data()) == (200, body)


# --- The stopping state, in process ------------------------------------------------


def test_a_bound_server_stopping_predicate_makes_both_probes_report_stopping(monkeypatch):
    app = _ready_app(monkeypatch)
    probes.bind_server_stopping(app, lambda: True)
    client = app.test_client()
    health, ready = client.get("/healthz"), client.get("/readyz")
    assert (health.status_code, health.get_data()) == (200, emit_public({"status": "stopping"}))
    assert (ready.status_code, ready.get_data()) == (503, emit_public({**READY, "status": "stopping"}))
    _validate(HEALTHZ_SCHEMA, json.loads(health.get_data()))
    _validate(READYZ_SCHEMA, json.loads(ready.get_data()))


def test_record_stopping_writes_the_final_snapshot_once(monkeypatch, capfd):
    app = _ready_app(monkeypatch)
    line = emit_public({**READY, "status": "stopping"}).decode("utf-8").rstrip("\n")
    capfd.readouterr()
    assert probes.record_stopping(app) == line
    assert probes.record_stopping(app) is None
    assert capfd.readouterr().out.splitlines().count(line) == 1
    assert app.test_client().get("/readyz").status_code == 503


def test_the_stopping_functions_do_nothing_for_an_application_without_probe_state():
    other = Flask("not_the_production_factory")
    probes.bind_server_stopping(other, lambda: True)
    assert probes.record_stopping(other) is None
    assert probes.record_stopping(None) is None
    assert probes.EXTENSION not in other.extensions
