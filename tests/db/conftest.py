"""Keep one test's fresh Reader import from reaching later tests (HDE-CRD-0006 WU-PR-05).

``ci/checks/import_http_reader_for_tests.py`` drops the ``adapter`` package from the
loaded modules and imports it again. The submodules stay loaded, but the new package
object lacks them as attributes, so a later test in the same process that reaches
``adapter.factory`` through the package fails.
"""
from __future__ import annotations

import sys

import pytest


def _loaded() -> dict[str, object]:
    return {name: module for name, module in sys.modules.items() if name.partition(".")[0] == "adapter"}


@pytest.fixture(autouse=True)
def _keep_the_adapter_package():
    """Put the loaded ``adapter`` modules back, only when the test replaced the package itself."""
    before = _loaded()
    yield
    if "adapter" in before and sys.modules.get("adapter") is not before["adapter"]:
        for name in _loaded():
            del sys.modules[name]
        sys.modules.update(before)
