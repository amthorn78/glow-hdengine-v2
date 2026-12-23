"""Owner test for the HDE-CRD-0005 rewritten narrative bank copy (WU-PR-11; Specification S02).

The copy is ``docs/crd/hde-crd-0005-narrative-bank-copy-v1.md``: 360 rows, each of the 360
narrative identities once, in the row form of HDE Narrative Deliverables. It is copy for the
Product Owner's approval, not bank text: nothing on ``main`` reads it, and this test writes
nothing outside its temporary directory.

What it asserts, on the real files at the repository head:

1. The narrative generator's own parse and export functions
   (``tools/evidence/generate_narrative_registry_diff.py``: ``_pf18_source_records`` through
   ``write_pf17_directional_pack(catalog_root=<temporary directory>, source_path=<the copy>)``)
   export the copy without a refusal. The exported ``keys.json`` passes the generator's grid
   closure and is byte-equal to ``catalog/narratives/keys.json``, so the copy carries exactly the
   current 360 keys; ``templates.json`` has exactly those keys.
2. The standard's check (``tools/evidence/check_narrative_standard.py``) exits 0 with
   ``result=PASS`` on the copy (``--source``) and on the exported pack (``--catalog-root``), the
   two outputs agree, and neither prints a paragraph or a sentence.
3. HDE Narratives Guide section 3.3's lints (``engine.narratives.lints.run_all``) return nothing
   for any of the 360 exported paragraphs, including the two the generator suppresses today.
4. The export writes only into its temporary directory: ``catalog/narratives/`` and
   ``narratives/`` are byte-unchanged and ``git status`` is unchanged.

Pin overrides (stated, as WU-PR-11's instruction F-1 requires). The generator pins its governed
source: ``PF18_SOURCE_SHA256`` (the vendored transcript's digest), ``PF18_SOURCE_OCCURRENCES``
(384) and ``PF18_DUPLICATE_OCCURRENCES`` (24). A draft copy fails the digest pin by design. For
this test's own process only, and restored when each test ends, the test sets
``PF18_SOURCE_SHA256`` to the copy's digest, ``PF18_SOURCE_OCCURRENCES`` to 360 and
``PF18_DUPLICATE_OCCURRENCES`` to 0, the copy's form. ``PF18_UNIQUE_CANDIDATES`` (360) is not
overridden. The generator file is not edited, and the fixture asserts that the pins are restored.

Limits: no judgement of the wording or of the standard's non-mechanical rules (the author's and
the Product Owner's); the committed bank, ``--check-pf17-pack`` and the canonical-JSON gate are
not exercised (they bind the committed bank, which this unit does not change).
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.narratives.lints import run_all  # noqa: E402
from tools.evidence.check_narrative_standard import read_pack, read_source  # noqa: E402
from tools.evidence import generate_narrative_registry_diff as generator  # noqa: E402

COPY = ROOT / "docs" / "crd" / "hde-crd-0005-narrative-bank-copy-v1.md"
CATALOG_KEYS = ROOT / "catalog" / "narratives" / "keys.json"
CHECK = ROOT / "tools" / "evidence" / "check_narrative_standard.py"
COPY_ROWS = 360
COPY_REPEATS = 0
GRID = 360
EXPORTED = (
    "keys.json",
    "keys.json.sha256",
    "manifest.json",
    "manifest.json.sha256",
    "palettes.json",
    "palettes.json.sha256",
    "suppression_map.json",
    "suppression_map.json.sha256",
    "templates.json",
    "templates.json.sha256",
)
SUPPRESSED_TODAY = ("nar.balance.glow.a_to_b.2.fair-01", "nar.balance.glow.shared.2.fair-01")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _digests(*roots: Path) -> dict[str, str]:
    return {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for root in roots
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _status() -> str:
    return subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


@pytest.fixture()
def exported(tmp_path: Path) -> Path:
    pins = (
        generator.PF18_SOURCE_SHA256,
        generator.PF18_SOURCE_OCCURRENCES,
        generator.PF18_DUPLICATE_OCCURRENCES,
        generator.PF18_UNIQUE_CANDIDATES,
    )
    governed_before = _digests(ROOT / "catalog" / "narratives", ROOT / "narratives")
    status_before = _status()
    pack = tmp_path / "narratives"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            generator, "PF18_SOURCE_SHA256", hashlib.sha256(COPY.read_bytes()).hexdigest()
        )
        patch.setattr(generator, "PF18_SOURCE_OCCURRENCES", COPY_ROWS)
        patch.setattr(generator, "PF18_DUPLICATE_OCCURRENCES", COPY_REPEATS)
        generator.write_pf17_directional_pack(catalog_root=pack, source_path=COPY)
    assert (
        generator.PF18_SOURCE_SHA256,
        generator.PF18_SOURCE_OCCURRENCES,
        generator.PF18_DUPLICATE_OCCURRENCES,
        generator.PF18_UNIQUE_CANDIDATES,
    ) == pins
    assert sorted(p.name for p in pack.iterdir()) == sorted(EXPORTED)
    assert _digests(ROOT / "catalog" / "narratives", ROOT / "narratives") == governed_before
    assert _status() == status_before
    return pack


def test_export_yields_exactly_the_current_key_set(exported: Path) -> None:
    keys_bytes = (exported / "keys.json").read_bytes()
    records, summary = generator._identity_table(json.loads(keys_bytes))
    assert summary["key_count"] == GRID
    assert keys_bytes == CATALOG_KEYS.read_bytes()
    templates = json.loads((exported / "templates.json").read_text(encoding="utf-8"))
    assert set(templates) == {record["key"] for record in records}


def _run_check(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CHECK), *args],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def test_the_check_passes_on_the_copy_and_on_the_export(exported: Path) -> None:
    source = _run_check("--source", str(COPY))
    pack = _run_check("--catalog-root", str(exported))
    templates = json.loads((exported / "templates.json").read_text(encoding="utf-8"))
    for run, mode in ((source, "source"), (pack, "catalog_root")):
        assert run.returncode == 0, run.stdout + run.stderr
        assert run.stderr == ""
        lines = run.stdout.splitlines()
        assert lines[0] == f"input={mode}"
        assert lines[1] == f"paragraphs={GRID} groups=40"
        assert lines[-1] == "result=PASS"
        lowered = run.stdout.lower()
        for text in templates.values():
            assert text.lower() not in lowered
            for sentence in _SENTENCE_SPLIT.split(text.strip()):
                assert sentence.strip().rstrip(".").lower() not in lowered
    assert source.stdout.splitlines()[1:] == pack.stdout.splitlines()[1:]


def test_every_exported_paragraph_passes_the_lints(exported: Path) -> None:
    templates = json.loads((exported / "templates.json").read_text(encoding="utf-8"))
    assert len(templates) == GRID
    assert set(SUPPRESSED_TODAY) <= set(templates)
    failures = {key: tuple(run_all(text)) for key, text in templates.items()}
    assert {key: tokens for key, tokens in failures.items() if tokens} == {}


def test_t04_exactly_three_fallbacks_changed_in_the_approved_copy_and_pack() -> None:
    previous = read_source(COPY)
    approved = read_source(COPY.with_name("hde-crd-0005-narrative-bank-copy-v2.md"))
    current = read_pack(CATALOG_KEYS.parent)
    assert list(previous) == list(approved)
    assert current.keys() == approved.keys()
    assert [key for key in approved if approved[key] != current[key]] == []
    assert {key for key in previous if previous[key] != current[key]} == {
        "nar.alignment.open.shared.3.face-01",
        "nar.creativity.cool.shared.2.make-01",
        "nar.creativity.warm.b_to_a.2.make-01",
    }
    assert [key for key in current if tuple(run_all(current[key]))] == []
