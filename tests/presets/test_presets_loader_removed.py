"""engine/presets/ stays deleted: its loader (HDE-CRD-0005 S08) and its validator (HDE-CRD-0006 S14).

The loader failed at import, and without it nothing called the validator. The
classifier registers both deleted paths with this test as their owner.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_repository_tracks_no_presets_file() -> None:
    listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "engine/presets"], capture_output=True, text=True, check=True)
    assert listed.stdout == ""
