from __future__ import annotations

def test_env_guard_import_and_stub_callable():
    # Import must succeed without side effects
    import adapter.env_guard as eg  # noqa: F401
    assert hasattr(eg, "validate_or_fail")
    assert callable(eg.validate_or_fail)
    # Stub does nothing and returns None
    assert eg.validate_or_fail({}) is None


def test_allow_list_functions_exist_and_accept_an_empty_environment():
    # HDE-EPIC044 WU-PR-08 (item 8): an empty environment is dev mode; nothing required.
    import adapter.env_guard as eg

    assert callable(eg.check_process_environment) and callable(eg.load_env_key_table)
    assert eg.check_process_environment({}) is None
