"""HDE-EPIC044 WU-PR-08: the environment allow-list on the production factory.

HDE Mechanics Guide §32.2 and §32.6; Specification R-06 / AC-06; Implementation
Audit EC-07. Acceptance items 1 (refusal in a deployed mode), 2 (the admitted
platform set equals WU-OPS-01's recorded names), 4 (outside a deployed mode) and 7
(the capture equals the expected posture table), and the table's own shape.
HDE-EPIC044 WU-REM-01: the platform-supplied start-up name `container` (the
platform-set test, the nine probes and the factory test).
"""

from __future__ import annotations

import json
import secrets
from pathlib import Path

import pytest

from adapter import env_guard
from adapter.env_guard import (
    ENV_ALLOW_LIST_REFUSED,
    ENV_KEY_TABLE_INVALID,
    EnvGuardError,
    check_process_environment,
    is_deployed_mode,
    load_env_key_table,
    parse_env_key_table,
)
from adapter.factory import create_app
from tests.support.deployed_env import deployed_environ

ROOT = Path(__file__).resolve().parents[2]
RUNTIME_KEYS_RECORD = ROOT / "audit/ops/hde-epic044/wu-ops-01/runtime-keys.json"
TABLE_PATH = ROOT / "config/env_key_table_v1.json"

# EC-07's twelve runtime keys: HDE Mechanics Guide §32.2's list and the documented
# keys production holds (Glow Infrastructure §2.4). Moving any other key into the
# runtime class is a boundary finding, so the set is pinned here.
EC07_RUNTIME_KEYS = {
    "SAFE_MODE",
    "ALLOW_NETWORK",
    "HD_API_BASE_URL",
    "HDAPI_BASE_URL",
    "HD_API_KEY",
    "GEO_API_KEY",
    "PORT",
    "APP_ENV",
    "DATABASE_URL",
    "LC_ALL",
    "LANG",
    "TZ",
}
DENY_LIST_KEYS = (
    "ENGINE_SECRETS_DIR",
    "ENGINE_PROVIDER",
    "KEEP_REAL_SECRETS",
    "FEATURE_TOGGLES",
    "PRESET_OVERRIDE",
    "COPY_OVERRIDE",
    "HD_ADMIN",
)
# Audit RD-5: the provider's documented names that the staging read did not show.
RD5_UNOBSERVED = (
    "RAILWAY_PUBLIC_DOMAIN",
    "RAILWAY_TCP_PROXY_DOMAIN",
    "RAILWAY_TCP_PROXY_PORT",
    "RAILWAY_TCP_APPLICATION_PORT",
    "RAILWAY_VOLUME_NAME",
    "RAILWAY_VOLUME_MOUNT_PATH",
)


def _refusal(environ):
    with pytest.raises(EnvGuardError) as caught:
        create_app(environ=environ)
    error = caught.value
    assert error.code == ENV_ALLOW_LIST_REFUSED
    return error


def _assert_no_value(error: EnvGuardError, *values: str) -> None:
    text = str(error) + json.dumps(error.details, sort_keys=True)
    for value in values:
        assert value not in text


# --- the table ------------------------------------------------------------------


def test_table_is_canonical_json_with_one_trailing_lf() -> None:
    raw = TABLE_PATH.read_bytes()
    payload = json.loads(raw)
    assert raw == (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def test_runtime_class_is_exactly_ec07_twelve() -> None:
    table = load_env_key_table()
    assert set(table.runtime) == EC07_RUNTIME_KEYS
    assert {n for n, k in table.runtime.items() if k.domain == "rail"} == {"SAFE_MODE", "ALLOW_NETWORK"}
    assert {n: k.value for n, k in table.runtime.items() if k.domain == "pin"} == {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"}
    assert set(table.redact_keys) == {"HD_API_KEY", "GEO_API_KEY", "DATABASE_URL", "HD_API_BASE_URL", "HDAPI_BASE_URL"}


def test_platform_class_equals_the_recorded_names_outside_the_runtime_class_plus_container() -> None:
    """WU-OPS-01's recorded names minus the runtime keys, plus the start-up name the
    platform supplies (HDE-EPIC044 WU-REM-01; the WU-OPS-02 V-1 refusal record,
    audit/ops/hde-epic044/wu-ops-02/v1/deployment.json)."""
    record = json.loads(RUNTIME_KEYS_RECORD.read_text(encoding="utf-8"))
    table = load_env_key_table()
    assert len(record["names"]) == 33
    assert table.platform_exact == (frozenset(record["names"]) - EC07_RUNTIME_KEYS) | {"container"}
    assert len(table.platform_exact) == 26
    assert table.platform_prefixes == ("RAILWAY_",)
    assert not any(name.startswith("OTEL_") for name in table.platform_exact)


def test_unreadable_table_refuses_the_factory(monkeypatch) -> None:
    monkeypatch.setattr(env_guard, "_LOADED_TABLE", None)
    monkeypatch.setattr(env_guard, "ENV_KEY_TABLE_PATH", ROOT / "config" / "no_such_table.json")
    with pytest.raises(EnvGuardError) as caught:
        load_env_key_table()
    assert caught.value.code == ENV_KEY_TABLE_INVALID
    # A refusal of the table refuses the factory: it does not start partly.
    with pytest.raises(EnvGuardError):
        create_app(environ=deployed_environ())


@pytest.mark.parametrize(
    "mutate,field",
    [
        (lambda t: t.pop("capture"), "top_level_fields"),
        (lambda t: t.__setitem__("schema_version", "env_key_table.v0"), "schema_version"),
        (lambda t: t["runtime_keys"]["SAFE_MODE"].__setitem__("domain", "flag"), "runtime_keys.SAFE_MODE"),
        (lambda t: t["platform_keys"]["exact"].append("ALLOW_NETWORK"), "platform_keys.exact"),
        (lambda t: t["platform_keys"]["exact"].insert(0, "ZZZ"), "platform_keys.exact"),
        (lambda t: t["platform_keys"]["server_set"].append("APP_ENV"), "platform_keys.server_set"),
        (lambda t: t["platform_keys"].__setitem__("server_set", ["APP_ENV"]), "classes_overlap"),
        (
            lambda t: t["refused_code_read_keys"].insert(0, {"name": "APP_ENV", "reason": "x"}),
            "classes_overlap",
        ),
        (
            lambda t: t["refused_code_read_keys"].insert(0, {"name": "RAILWAY_X", "reason": "x"}),
            "refused_code_read_keys.order",
        ),
        (lambda t: t.__setitem__("non_deployed_modes", ["Dev"]), "non_deployed_modes"),
        (lambda t: t["capture"].__setitem__("compared_environment", "staging"), "capture"),
    ],
)
def test_table_shape_is_closed(mutate, field) -> None:
    payload = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
    mutate(payload)
    with pytest.raises(EnvGuardError) as caught:
        parse_env_key_table(payload)
    assert caught.value.code == ENV_KEY_TABLE_INVALID
    assert caught.value.details == {"field": field}


# --- deployed mode --------------------------------------------------------------


@pytest.mark.parametrize(
    "environ,deployed",
    [
        ({"APP_ENV": "prod"}, True),
        ({"APP_ENV": " Production "}, True),
        ({"APP_ENV": "live"}, True),
        ({"APP_ENV": "staging"}, True),
        ({"APP_ENV": "stage"}, True),
        ({"APP_ENV": "development"}, True),
        ({"APP_ENV": "prdo"}, True),
        ({"APP_ENV": "dev"}, False),
        ({"APP_ENV": " Dev "}, False),
        ({"APP_ENV": "test"}, False),
        ({"APP_ENV": "local"}, False),
        ({}, False),
        ({"APP_ENV": "", "ENGINE_ENV": "prod"}, True),
        ({"APP_ENV": "dev", "ENGINE_ENV": "prod"}, False),
    ],
)
def test_deployed_mode_rule(environ, deployed) -> None:
    assert is_deployed_mode(environ) is deployed


# --- item 1: refusal at start in a deployed mode ---------------------------------


@pytest.mark.parametrize("key", [*DENY_LIST_KEYS, "PYTEST_CURRENT_TEST", "CI", "OTEL_SERVICE_NAME", "ENGINE_ENV",
                                 "ENGINE_PRESETS_DIRS"])
def test_unknown_key_is_refused_by_name_whatever_its_value(key) -> None:
    planted = "planted-" + secrets.token_hex(8)
    for value in (planted, "", "   "):
        error = _refusal(deployed_environ(**{}) | {key: value})
        assert error.details == {"deployed": True, "unknown_keys": [key], "malformed_keys": []}
        assert key in str(error)
        if value.strip():
            _assert_no_value(error, value)


@pytest.mark.parametrize(
    "key,value",
    [
        ("SAFE_MODE", None),
        ("ALLOW_NETWORK", None),
        ("SAFE_MODE", "2"),
        ("ALLOW_NETWORK", "true"),
        ("SAFE_MODE", " 1"),
        ("ALLOW_NETWORK", ""),
        ("LC_ALL", None),
        ("LANG", "C.UTF-8"),
        ("TZ", "Etc/UTC"),
        ("PORT", "abc"),
        ("PORT", "0"),
        ("PORT", "65536"),
        ("PORT", "-1"),
        ("PORT", "8080 "),
    ],
)
def test_malformed_runtime_value_is_refused(key, value) -> None:
    environ = deployed_environ()
    if value is None:
        environ.pop(key)
    else:
        environ[key] = value
    error = _refusal(environ)
    assert error.details["malformed_keys"] == [key]
    assert error.details["unknown_keys"] == []


def test_disagreeing_base_urls_are_refused_and_agreeing_ones_admitted() -> None:
    one = "https://" + secrets.token_hex(6) + ".invalid/v2"
    two = "https://" + secrets.token_hex(6) + ".invalid/v2"
    error = _refusal(deployed_environ(HD_API_BASE_URL=one, HDAPI_BASE_URL=two))
    assert error.details["malformed_keys"] == ["HDAPI_BASE_URL", "HD_API_BASE_URL"]
    _assert_no_value(error, one, two)
    check_process_environment(deployed_environ(HD_API_BASE_URL=one, HDAPI_BASE_URL=one))


def test_refusal_lists_are_sorted_and_repeatable() -> None:
    environ = deployed_environ() | {"HD_ADMIN": "1", "CI": "true", "SAFE_MODE": "x"}
    first = _refusal(environ)
    second = _refusal(environ)
    assert first.details == second.details == {
        "deployed": True,
        "unknown_keys": ["CI", "HD_ADMIN"],
        "malformed_keys": ["SAFE_MODE"],
    }
    assert str(first) == (
        "environment refused at start (deployed mode): unknown keys: CI, HD_ADMIN; malformed keys: SAFE_MODE"
    )


@pytest.mark.parametrize("alias", ["prod", "production", "live", " PROD ", "staging"])
def test_complete_deployed_environment_starts(alias) -> None:
    secret = secrets.token_hex(16)
    environ = deployed_environ(alias, PORT="8080", HD_API_KEY=secret, GEO_API_KEY=secret, DATABASE_URL="postgresql://u:p@h/db")
    assert create_app(environ=environ) is not None


# --- item 2: the admitted platform set ------------------------------------------


def test_the_33_recorded_names_are_admitted_with_their_recorded_pins() -> None:
    record = json.loads(RUNTIME_KEYS_RECORD.read_text(encoding="utf-8"))
    pins = {key: value for key, value in record["pins"].items() if value is not None}
    environ = {name: "placeholder" for name in record["names"]}
    environ.update(pins)
    environ["PORT"] = record["port"]
    environ["DATABASE_URL"] = "postgresql://placeholder@localhost/placeholder"  # recorded as SET
    assert set(environ) == set(record["names"])
    check_process_environment(environ)
    assert create_app(environ=environ) is not None


def test_server_set_names_are_the_ones_the_locked_gunicorn_sets() -> None:
    """Gunicorn sets SERVER_SOFTWARE in its own process before a worker loads the
    factory, so the started service always holds it; a shell read of the platform
    (WU-OPS-01's method) cannot observe it. The table admits exactly that name, and
    the installed Gunicorn's arbiter is checked to set it."""
    import inspect

    import gunicorn.arbiter

    table = load_env_key_table()
    assert table.platform_server_set == frozenset({"SERVER_SOFTWARE"})
    assert 'os.environ["SERVER_SOFTWARE"] = SERVER_SOFTWARE' in inspect.getsource(gunicorn.arbiter.Arbiter.__init__)
    assert "gunicorn==23.0.0" in (ROOT / "requirements.lock").read_text(encoding="utf-8")
    check_process_environment(deployed_environ() | {"SERVER_SOFTWARE": "gunicorn/23.0.0"})


@pytest.mark.parametrize("name", RD5_UNOBSERVED)
def test_provider_prefix_admits_documented_names_staging_did_not_show(name) -> None:
    check_process_environment(deployed_environ(**{name: "placeholder"}))


def test_helper_refuses_to_plant_an_unknown_key() -> None:
    with pytest.raises(ValueError, match="DEPLOYED_ENVIRON_KEY_NOT_ADMITTED:HD_ADMIN"):
        deployed_environ(HD_ADMIN="1")


# --- item 4: outside a deployed mode ---------------------------------------------


@pytest.mark.parametrize("mode", ["dev", "test", "local"])
def test_unknown_keys_are_ignored_outside_a_deployed_mode(mode) -> None:
    environ = {"APP_ENV": mode, **{key: "1" for key in DENY_LIST_KEYS}, "PYTEST_CURRENT_TEST": "x", "CI": "true"}
    check_process_environment(environ)
    check_process_environment({})


@pytest.mark.parametrize(
    "key,value",
    [("SAFE_MODE", "true"), ("ALLOW_NETWORK", "2"), ("LANG", "en_US.UTF-8"), ("TZ", "Europe/Paris"), ("PORT", "eighty")],
)
@pytest.mark.parametrize("mode", ["dev", "test", "local"])
def test_malformed_runtime_values_still_fail_outside_a_deployed_mode(mode, key, value) -> None:
    with pytest.raises(EnvGuardError) as caught:
        check_process_environment({"APP_ENV": mode, key: value})
    assert caught.value.details == {"deployed": False, "unknown_keys": [], "malformed_keys": [key]}


def test_nothing_is_required_outside_a_deployed_mode() -> None:
    check_process_environment({"APP_ENV": "dev"})


# --- item 7: the capture and the expected posture table ---------------------------


def _capture_lines() -> dict[str, str]:
    lines = (ROOT / "artifacts/proofs/env_pins.txt").read_text(encoding="utf-8").splitlines()
    pairs = [line.split("=", 1) for line in lines]
    assert all(len(pair) == 2 for pair in pairs)
    return dict(pairs)


def test_capture_records_pins_rails_and_port_binding_and_equals_its_row() -> None:
    table = load_env_key_table()
    capture = _capture_lines()
    row = table.expected_posture[table.capture["compared_environment"]]
    assert table.capture["compared_environment"] == "development"
    assert table.capture["path"] == "artifacts/proofs/env_pins.txt"
    assert set(capture) == {"ALLOW_NETWORK", "SAFE_MODE", "LC_ALL", "LANG", "TZ", "PORT_BINDING"}
    for key in ("ALLOW_NETWORK", "SAFE_MODE", "LC_ALL", "LANG", "TZ"):
        assert capture[key] == row[key]
    assert capture["PORT_BINDING"] == table.capture["port_binding"] == "0.0.0.0:$PORT"


def test_expected_posture_rows_equal_the_inventory_and_invent_none() -> None:
    table = load_env_key_table()
    assert set(table.expected_posture) == {"production", "development", "qa"}
    assert table.expected_posture["production"] == {
        "ALLOW_NETWORK": "1", "APP_ENV": "prod", "LANG": "C", "LC_ALL": "C", "SAFE_MODE": "0", "TZ": "UTC",
    }
    assert table.expected_posture["development"] == {
        "ALLOW_NETWORK": "0", "APP_ENV": "dev", "LANG": "C", "LC_ALL": "C", "PORT": "8000", "SAFE_MODE": "1", "TZ": "UTC",
    }
    assert table.expected_posture["qa"]["SAFE_MODE"] is None


def test_table_and_env_matrix_snapshot_agree_where_both_record_an_environment() -> None:
    """The snapshot's CI and stage rows come from its own generator and have no
    inventory row; they are not compared. Its prod and dev rows and its pins are."""
    snapshot = json.loads((ROOT / "artifacts/runtime/env_matrix.snapshot.json").read_text(encoding="utf-8"))
    table = load_env_key_table()
    for snapshot_name, table_name in (("prod", "production"), ("dev", "development")):
        row = table.expected_posture[table_name]
        assert snapshot["default_rails"][snapshot_name] == {"ALLOW_NETWORK": row["ALLOW_NETWORK"], "SAFE_MODE": row["SAFE_MODE"]}
    assert snapshot["determinism_pins"] == {n: k.value for n, k in table.runtime.items() if k.domain == "pin"}


# --- HDE-EPIC044 WU-REM-01: the platform-supplied start-up name ``container`` ---
# Remediation proposal v1.1 §3.5 check T-2, probes (1) to (9) with (2b); Plan v1.3
# WU-REM-01. Synthetic values only.


def _representative_deployed_environ() -> dict[str, str]:
    """Probe (2b): WU-OPS-01's 33 recorded names with the record's non-null pins and
    port, DATABASE_URL as a placeholder, SERVER_SOFTWARE and container."""
    record = json.loads(RUNTIME_KEYS_RECORD.read_text(encoding="utf-8"))
    environ = {name: "placeholder" for name in record["names"]}
    environ.update({key: value for key, value in record["pins"].items() if value is not None})
    environ["PORT"] = record["port"]
    environ["DATABASE_URL"] = "postgresql://placeholder@localhost/placeholder"
    environ["SERVER_SOFTWARE"] = "gunicorn/23.0.0"
    environ["container"] = "placeholder"
    return environ


def _table_with(mutate):
    payload = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
    mutate(payload)
    return payload


def test_probe_1_closed_pins_are_admitted() -> None:
    check_process_environment(deployed_environ())


def test_probe_2_closed_pins_with_container_are_admitted() -> None:
    check_process_environment(deployed_environ(container="placeholder"))


def test_probe_2b_representative_deployed_environment_is_admitted() -> None:
    environ = _representative_deployed_environ()
    assert len(environ) == 35
    check_process_environment(environ)


@pytest.mark.parametrize(
    "name",
    ["foo", "CONTAINER", "container_extra"],
    ids=["probe_3_foo", "probe_4_CONTAINER", "probe_5_container_extra"],
)
def test_probes_3_to_5_other_unknown_names_are_refused(name) -> None:
    with pytest.raises(EnvGuardError) as caught:
        check_process_environment(deployed_environ(container="placeholder") | {name: "placeholder"})
    assert caught.value.code == ENV_ALLOW_LIST_REFUSED
    assert caught.value.details == {"deployed": True, "unknown_keys": [name], "malformed_keys": []}


def test_probe_6_malformed_value_with_container_is_refused_as_malformed() -> None:
    environ = deployed_environ(container="placeholder")
    environ["SAFE_MODE"] = "2"
    with pytest.raises(EnvGuardError) as caught:
        check_process_environment(environ)
    assert caught.value.code == ENV_ALLOW_LIST_REFUSED
    assert caught.value.details == {"deployed": True, "unknown_keys": [], "malformed_keys": ["SAFE_MODE"]}


@pytest.mark.parametrize(
    "mutate",
    [
        lambda t: t["platform_keys"].__setitem__("exact", sorted(t["platform_keys"]["exact"] + ["foo"])),
        lambda t: t["platform_keys"].__setitem__("server_set", sorted(t["platform_keys"]["server_set"] + ["foo"])),
        lambda t: t["platform_keys"].__setitem__("server_set", sorted(t["platform_keys"]["server_set"] + ["container"])),
    ],
    ids=["probe_7_foo_in_exact", "probe_8_foo_in_server_set", "probe_9_container_in_server_set"],
)
def test_probes_7_to_9_lowercase_name_outside_the_closed_set_or_list_rejects_the_table(mutate) -> None:
    with pytest.raises(EnvGuardError) as caught:
        parse_env_key_table(_table_with(mutate))
    assert caught.value.code == ENV_KEY_TABLE_INVALID
    assert caught.value.details == {"field": "platform_keys.names"}


def test_factory_starts_under_the_representative_environment_and_refuses_one_more_lowercase_name() -> None:
    environ = _representative_deployed_environ()
    assert create_app(environ=environ) is not None
    error = _refusal(environ | {"foo": "placeholder"})
    assert error.details == {"deployed": True, "unknown_keys": ["foo"], "malformed_keys": []}
