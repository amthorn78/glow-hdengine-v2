"""The tests that import the Reader afresh leave the ``adapter`` package as they found it (HDE-CRD-0006 WU-PR-05)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROBE = """
import sys
import adapter.factory
import pytest

package, factory = sys.modules["adapter"], sys.modules["adapter.factory"]
code = pytest.main(["-q", "-p", "no:cacheprovider", "tests/db/test_conn_env_only.py", "tests/db/test_no_import_time_connect.py"])
assert code == 0
assert sys.modules["adapter"] is package and package.factory is factory, "the adapter package was not put back"
"""


def test_a_fresh_reader_import_does_not_reach_later_tests():
    completed = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, capture_output=True, text=True)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "3 passed" in completed.stdout
