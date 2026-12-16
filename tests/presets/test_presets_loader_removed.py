"""engine/presets/loader.py stays deleted (HDE-CRD-0005 WU-PR-03, S08).

The loader failed at import: it imported ``validate_preset``, a name
engine/presets/validator.py does not define. Nothing outside the historical
.audit_src/ tree imported it, and the Product Owner decided P-2 as "delete".
The validator is kept and must still import. The classifier registers the
deleted path with this test as its owner.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_deleted_presets_loader_is_absent() -> None:
    assert not (ROOT / "engine" / "presets" / "loader.py").exists()


def test_the_kept_presets_validator_imports_in_a_fresh_process() -> None:
    result = subprocess.run(
        [sys.executable, "-c", "import engine.presets.validator"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
