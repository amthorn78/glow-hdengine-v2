from __future__ import annotations
import pytest
from adapter.env_guard import validate_or_fail, EnvGuardError

def _prod_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {"APP_ENV": "prod"}
    if extra:
        env.update(extra)
    return env

def test_success_is_silent_and_idempotent(caplog):
    caplog.clear()
    validate_or_fail({"APP_ENV": "dev"})   # success once
    validate_or_fail({"APP_ENV": "dev"})   # success twice (idempotent)
    # module must not emit logs in either case
    assert len(caplog.records) == 0

def test_failure_is_idempotent_and_keys_sorted():
    env = _prod_env({"ENGINE_PROVIDER": "0", "HD_ADMIN": "false"})
    with pytest.raises(EnvGuardError) as e1:
        validate_or_fail(env)
    with pytest.raises(EnvGuardError) as e2:
        validate_or_fail(env)

    # details.forbidden_keys must be stable and lexicographically sorted
    k1 = e1.value.details["forbidden_keys"]
    k2 = e2.value.details["forbidden_keys"]
    assert k1 == sorted(k1) and k2 == sorted(k2)
    assert k1 == k2


# --- HDE-EPIC044 WU-PR-08 (item 8): the allow-list is silent and repeatable --------

from adapter.env_guard import check_process_environment  # noqa: E402
from tests.support.deployed_env import deployed_environ  # noqa: E402


def test_allow_list_success_is_silent(caplog):
    caplog.clear()
    check_process_environment(deployed_environ())
    check_process_environment({"APP_ENV": "dev", "CI": "true"})
    assert len(caplog.records) == 0


def test_allow_list_refusal_is_repeatable_with_sorted_keys():
    env = deployed_environ() | {"HD_ADMIN": "1", "CI": "true", "LANG": "x"}
    details = []
    for _ in range(2):
        with pytest.raises(EnvGuardError) as e:
            check_process_environment(env)
        details.append(e.value.details)
    assert details[0] == details[1]
    assert details[0]["unknown_keys"] == ["CI", "HD_ADMIN"] and details[0]["malformed_keys"] == ["LANG"]
