"""Owner test for the HDE-CRD-0005 narrative examples (WU-PR-09, Specification S01).

Reads the real files at the repository head and writes nothing:

* ``docs/crd/hde-crd-0005-narrative-examples-v1.json``, the keyed examples: one JSON
  object of narrative key to paragraph;
* ``docs/crd/hde-crd-0005-narrative-examples-v1.md``, their presentation for evaluators.

The four tests assert:

1. coverage: the keys are exactly the 72 cells of the grid (the six categories the
   research named, four bands, three perspectives, slot 1), one paragraph per cell;
2. the approved standard's mechanical check, ``--keyed`` on the JSON, exits 0 with
   ``result=PASS`` and prints no paragraph or sentence;
3. the narrative lints (``engine.narratives.lints.run_all``) yield no token for any
   paragraph;
4. agreement: the Markdown presents exactly the JSON's paragraphs, each under its own
   category, band and perspective, in grid order.

Limits: no semantic judgement (the evaluation's); after merge, a change to an input
alone does not select this test in CI (WU-PR-09 plan, D-4).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from engine.narratives.constants import BANDS, PERSPECTIVES
from engine.narratives.lints import run_all

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "evidence" / "check_narrative_standard.py"
EXAMPLES_JSON = ROOT / "docs" / "crd" / "hde-crd-0005-narrative-examples-v1.json"
EXAMPLES_MD = ROOT / "docs" / "crd" / "hde-crd-0005-narrative-examples-v1.md"

# Specification S01: "every category the research named (Harmony, Heat, Communication,
# Comfort, Expansion, Balance)"; slot 1, one paragraph per cell (instruction F-1).
CATEGORIES = ("harmony", "heat", "communication", "comfort", "expansion", "balance")
SLOT = 1
FAMILY = "example-01"
GRID = tuple(
    f"nar.{category}.{band.lower()}.{perspective}.{SLOT}.{FAMILY}"
    for category in CATEGORIES
    for band in BANDS
    for perspective in PERSPECTIVES
)
LABELS = {
    "shared": "Shared view",
    "a_to_b": "Directional view, a to b",
    "b_to_a": "Directional view, b to a",
}
_ENTRY = re.compile(r"\*\*(?P<label>[^*]+)\*\* `(?P<key>nar\.[a-z0-9._-]+)`")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = [key for key, _ in pairs]
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    assert not duplicates, f"duplicate keys in {EXAMPLES_JSON.name}: {duplicates}"
    return dict(pairs)


def _examples() -> dict[str, str]:
    payload = json.loads(EXAMPLES_JSON.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)
    assert isinstance(payload, dict), "the examples JSON is not an object"
    assert all(isinstance(value, str) for value in payload.values()), "a value is not a string"
    return payload


def _presented() -> list[tuple[str | None, str | None, str, str, str]]:
    """Return ``(category heading, band heading, label, key, paragraph)`` per entry, in order.

    An entry is a line ``**<label>** `<key>```, a blank line, the paragraph on one line,
    then a blank line or the end of the file. Its category and band are the nearest
    preceding ``## `` and ``### `` headings.
    """

    lines = EXAMPLES_MD.read_text(encoding="utf-8").split("\n")
    entries = []
    category = band = None
    index = 0
    while index < len(lines):
        line = lines[index]
        match = _ENTRY.fullmatch(line)
        if line.startswith("## "):
            category, band = line[3:], None
        elif line.startswith("### "):
            band = line[4:]
        elif match:
            number = index + 1
            assert index + 2 < len(lines), f"entry at line {number} has no paragraph"
            assert lines[index + 1] == "", f"line {number + 1} must be blank"
            text = lines[index + 2]
            assert text, f"entry at line {number} has an empty paragraph"
            assert index + 3 == len(lines) or lines[index + 3] == "", (
                f"line {number + 3} must be blank"
            )
            entries.append((category, band, match["label"], match["key"], text))
            index += 3
            continue
        index += 1
    return entries


def test_coverage_is_exactly_the_grid() -> None:
    keys = list(_examples())
    assert len(GRID) == 72
    assert len(keys) == len(GRID)
    assert sorted(set(keys) - set(GRID)) == [], "keys outside the grid"
    assert sorted(set(GRID) - set(keys)) == [], "grid cells missing"


def test_the_check_passes_and_prints_no_prose() -> None:
    examples = _examples()
    result = subprocess.run(
        [sys.executable, str(TOOL), "--keyed", str(EXAMPLES_JSON)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr == ""
    lines = result.stdout.splitlines()
    assert lines[:2] == ["input=keyed", "paragraphs=72 groups=24"]
    assert lines[-1] == "result=PASS"
    printed = result.stdout.lower()
    for text in examples.values():
        assert text.lower() not in printed
        for sentence in _SENTENCE_SPLIT.split(text.strip()):
            assert sentence.lower().rstrip(".") not in printed


def test_every_paragraph_passes_the_lints() -> None:
    failures = {key: list(run_all(text)) for key, text in _examples().items()}
    assert {key: tokens for key, tokens in failures.items() if tokens} == {}


def test_the_presentation_agrees_with_the_keyed_examples() -> None:
    examples = _examples()
    entries = _presented()
    assert [key for _, _, _, key, _ in entries] == list(GRID)
    for category_heading, band_heading, label, key, text in entries:
        _, category, band, perspective, _, _ = key.split(".")
        assert category_heading == category.capitalize(), key
        assert band_heading == f"{category.capitalize()}, {band.capitalize()}", key
        assert label == LABELS[perspective], key
        assert text == examples[key], key
