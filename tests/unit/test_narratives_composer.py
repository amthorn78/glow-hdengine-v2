from pathlib import Path

import pytest

from engine.narratives import compose_text, get_pack
from engine.narratives import state as narrative_state
from engine.narratives.loader import load_pack


@pytest.fixture(autouse=True)
def _isolated_current_pack(tmp_path, monkeypatch):
    pack = load_pack(Path("catalog/narratives"), tmp_path / "mounted")
    monkeypatch.setattr(narrative_state, "_PACK", pack)
    return pack


def test_compose_shared_success():
    pack = get_pack()
    result = compose_text(
        category="harmony",
        band="Cool",
        perspective="shared",
        viewer_top=None,
        flags=None,
        families_fired=["compat_harmony"],
        release_id="0" * 64,
        pack_sha=pack.pack_sha,
    )
    assert result.ok
    # HDE-CRD-0005 WU-PR-12: the shared paragraph is the selected candidate's complete
    # template, whatever the approved copy says.
    assert result.text is not None and result.text == pack.templates[result.key]
    assert result.key.startswith("nar.harmony.cool.shared")


def test_compose_suppressed_unsorted_families():
    pack = get_pack()
    result = compose_text(
        category="harmony",
        band="Cool",
        perspective="shared",
        viewer_top=None,
        flags=None,
        families_fired=["z", "a"],
        release_id="0" * 64,
        pack_sha=pack.pack_sha,
    )
    assert not result.ok
    assert result.policy_reason == "conflict"


def test_compose_pack_mismatch():
    result = compose_text(
        category="harmony",
        band="Cool",
        perspective="shared",
        viewer_top=None,
        flags=None,
        families_fired=["compat_harmony"],
        release_id="0" * 64,
        pack_sha="f" * 64,
    )
    assert not result.ok
    assert result.policy_reason == "conflict"
