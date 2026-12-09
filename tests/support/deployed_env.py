"""A controlled environment for tests that build the production factory in a
deployed mode (HDE-EPIC044 WU-PR-08).

``adapter.factory.create_app()`` refuses, in a deployed mode, every environment key
outside the runtime and platform classes of ``config/env_key_table_v1.json``. A test
process always holds such keys (``PYTEST_CURRENT_TEST`` under pytest; ``CI`` and the
runner's names on CI), so a test supplies the guard a controlled mapping through the
factory's ``environ`` argument, or a child process a controlled environment. Neither
route is reachable from a process environment, and neither weakens the started
service's check of its real environment.
"""

from __future__ import annotations

import os
from typing import Any

from adapter.env_guard import is_deployed_mode, load_env_key_table


def deployed_environ(app_env: str = "prod", **extra: str) -> dict[str, str]:
    """``APP_ENV``, closed rails and the three pins from the table, plus ``extra``.

    ``extra`` may name only runtime or platform keys; any other name raises, so a
    helper call can never stand in for an unknown key.
    """

    table = load_env_key_table()
    env = {"APP_ENV": app_env, "SAFE_MODE": "1", "ALLOW_NETWORK": "0"}
    env.update({name: key.value for name, key in table.runtime.items() if key.domain == "pin"})
    for name, value in extra.items():
        if not table.is_admitted(name):
            raise ValueError(f"DEPLOYED_ENVIRON_KEY_NOT_ADMITTED:{name}")
        env[name] = value
    return env


def create_production_app() -> Any:
    """Build the production factory under the process's own posture.

    When the process environment names a deployed mode, the guard receives a
    controlled deployed environment for that mode; the application still reads
    ``os.environ`` for its posture (the production mount is decided from it).
    Otherwise the factory checks the real environment, as it does at start.
    """

    from adapter import factory

    if is_deployed_mode(os.environ):
        app_env = (os.environ.get("APP_ENV") or "").strip() or "prod"
        return factory.create_app(environ=deployed_environ(app_env))
    return factory.create_app()
