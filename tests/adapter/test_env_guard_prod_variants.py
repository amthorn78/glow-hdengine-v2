from __future__ import annotations
import pytest
from adapter.env_guard import validate_or_fail, EnvGuardError

def _call(env):
    validate_or_fail(env)

def test_engine_env_prod_accepts_canonical_rails():
    _call({"ENGINE_ENV": "prod", "SAFE_MODE": "0", "ALLOW_NETWORK": "1"})

def test_app_env_overrides_engine_env():
    # APP_ENV non-prod wins over ENGINE_ENV=prod; even with forbidden keys, no raise
    _call({"APP_ENV": "dev", "ENGINE_ENV": "prod", "HD_ADMIN": "1"})

def test_prod_aliases_accept_canonical_rails():
    for alias in ["prod", "production", "live", " production ", " PROD "]:
        _call({"APP_ENV": alias, "SAFE_MODE": "0", "ALLOW_NETWORK": "1"})

def test_prod_aliases_still_reject_forbidden_overrides():
    for alias in ["prod", "production", "live", " production ", " PROD "]:
        with pytest.raises(EnvGuardError):
            _call({"APP_ENV": alias, "ALLOW_NETWORK": "1", "HD_ADMIN": "1"})

def test_empty_app_env_falls_back_to_engine_env():
    with pytest.raises(EnvGuardError):
        _call({"APP_ENV": "", "ENGINE_ENV": "production", "HD_ADMIN": "1"})


# --- HDE-EPIC044 WU-PR-08 (item 8): the same variants on the production factory ----

from adapter.factory import create_app  # noqa: E402
from tests.support.deployed_env import deployed_environ  # noqa: E402


@pytest.mark.parametrize("alias", ["prod", "production", "live", " production ", " PROD "])
def test_production_factory_starts_on_each_alias_and_refuses_forbidden_overrides(alias):
    assert create_app(environ=deployed_environ(alias)) is not None
    with pytest.raises(EnvGuardError):
        create_app(environ=deployed_environ(alias) | {"HD_ADMIN": "1"})


def test_production_factory_ignores_unknown_keys_when_app_env_is_dev():
    # APP_ENV=dev wins over ENGINE_ENV=prod: not a deployed mode, unknown keys ignored.
    assert create_app(environ={"APP_ENV": "dev", "ENGINE_ENV": "prod", "HD_ADMIN": "1"}) is not None
