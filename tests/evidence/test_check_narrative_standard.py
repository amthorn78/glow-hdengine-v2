"""Owner tests for tools/evidence/check_narrative_standard.py (HDE-CRD-0005 WU-PR-08, S01).

Fixtures are inline. Each stands for a real input, named in its test: the release
2.0.1 bank and transcript (read from history by blob, which INV-14 keeps retrievable),
the live bank, WU-PR-09's keyed examples, WU-PR-11's transcript copy, WU-PR-12's
rewritten pack, and editing errors in those hand-authored inputs.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tools.evidence import check_narrative_standard as check
from tools.evidence import generate_narrative_registry_diff as generator

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "evidence" / "check_narrative_standard.py"
VENDORED_SOURCE = ROOT / "tools" / "pf_tool_inputs" / "documents" / "PF18.md"
SPECIFICATION_WORDS = ("safe", "trust", "fair", "repair")

# Release 2.0.1's narrative bank and its source transcript, as committed at
# glow-hdengine-v2 f21a5a4e (catalog/narratives/keys.json, templates.json;
# tools/pf_tool_inputs/documents/PF18.md).
RELEASE_201_KEYS_BLOB = "78edbda0ecc3bddd10a0453038f1a6c93ada65a1"
RELEASE_201_TEMPLATES_BLOB = "75428904c52361e8a83944a2472ac03269597c09"
RELEASE_201_SOURCE_BLOB = "94e1ebf06aa50245ad7800f404ba610964b6781f"

# Audit M-9 on the release 2.0.1 bank, as the check reports it.
RELEASE_201_REPORT = (
    "paragraphs=360 groups=40",
    "shared_sentence slot=1 groups=31 of=40",
    "shared_sentence slot=2 groups=34 of=40",
    "shared_sentence slot=3 groups=34 of=40",
    "shared_sentence any_slot groups=40 of=40 pairs=101 matches=140",
    "claim pattern=fair slot=1 paragraphs=3 of=120",
    "claim pattern=fair slot=2 paragraphs=2 of=120",
    "claim pattern=fair slot=3 paragraphs=7 of=120",
    "claim pattern=repair slot=1 paragraphs=2 of=120",
    "claim pattern=repair slot=2 paragraphs=0 of=120",
    "claim pattern=repair slot=3 paragraphs=0 of=120",
    "claim pattern=safe slot=1 paragraphs=9 of=120",
    "claim pattern=safe slot=2 paragraphs=3 of=120",
    "claim pattern=safe slot=3 paragraphs=3 of=120",
    "claim pattern=trust slot=1 paragraphs=9 of=120",
    "claim pattern=trust slot=2 paragraphs=2 of=120",
    "claim pattern=trust slot=3 paragraphs=3 of=120",
    "result=FAIL",
)
# The bank's only shared-sentence repeats across slots (comparison scope, F-2).
RELEASE_201_CROSS_SLOT = (
    "violation shared_sentence nar.comfort.cool.shared.2.safe-01 nar.comfort.cool.b_to_a.1.safe-01",
    "violation shared_sentence nar.expansion.open.shared.2.wide-01 nar.expansion.open.b_to_a.1.wide-01",
)
SLOT_WORDS = {1: "first", 2: "second", 3: "third"}


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _blob(sha: str) -> bytes:
    return subprocess.run(
        ["git", "cat-file", "blob", sha], cwd=ROOT, capture_output=True, check=True
    ).stdout


def _assert_no_prose(result: subprocess.CompletedProcess[str], paragraphs) -> None:
    printed = (result.stdout + result.stderr).lower()
    for paragraph in paragraphs:
        assert paragraph.lower() not in printed
        for sentence in re.split(r"(?<=[.!?])\s+", paragraph.strip()):
            normalized = sentence.strip().lower()
            if normalized.endswith("."):
                normalized = normalized[:-1]
            assert normalized not in printed


def _write_keyed(tmp_path: Path, paragraphs: dict[str, str]) -> Path:
    path = tmp_path / "keyed.json"
    path.write_text(json.dumps(paragraphs), encoding="utf-8")
    return path


def _paragraph(category: str, band: str, perspective: str, slot: int) -> str:
    view = perspective.replace("_", " ")
    rank = SLOT_WORDS[slot]
    return (
        f"Here {category} reads {band.lower()} in the {view} view at the {rank} rank. "
        f"The {view} line holds {category} {band.lower()} {rank}."
    )


def _grid() -> dict[str, str]:
    return {
        f"nar.{category}.{band.lower()}.{perspective}.{slot}.ex-01": _paragraph(
            category, band, perspective, slot
        )
        for category in check.CATEGORIES_ORDER_V1
        for band in check.BANDS
        for perspective in check.PERSPECTIVES
        for slot in check.SLOTS
    }


@pytest.fixture(scope="module")
def release_201(tmp_path_factory: pytest.TempPathFactory):
    root = tmp_path_factory.mktemp("release_201")
    (root / "keys.json").write_bytes(_blob(RELEASE_201_KEYS_BLOB))
    (root / "templates.json").write_bytes(_blob(RELEASE_201_TEMPLATES_BLOB))
    (root / "PF18.md").write_bytes(_blob(RELEASE_201_SOURCE_BLOB))
    return root, _run("--catalog-root", str(root))


# T-1: the real standard's block loads, and its patterns include the Specification's four.
def test_standard_block_declares_the_rule_and_lists_the_specification_words() -> None:
    patterns = check.load_standard()
    assert set(SPECIFICATION_WORDS) <= set(patterns)
    assert list(patterns) == sorted(patterns)


# T-2: release 2.0.1's bank fails with Audit M-9's counts, through the pack and transcript modes.
def test_release_201_bank_fails_with_the_m9_counts(release_201) -> None:
    root, pack = release_201
    assert pack.returncode == 1, pack.stderr
    assert pack.stderr == ""
    lines = pack.stdout.splitlines()
    assert lines[0] == "input=catalog_root"
    for expected in RELEASE_201_REPORT:
        assert expected in lines
    _assert_no_prose(pack, json.loads((root / "templates.json").read_text("utf-8")).values())

    source = _run("--source", str(root / "PF18.md"))
    assert source.returncode == 1, source.stderr
    assert source.stdout.splitlines()[0] == "input=source"
    assert source.stdout.splitlines()[1:] == lines[1:]


# T-3: the any-slot scope finds the bank's two cross-slot repeats.
def test_release_201_cross_slot_repeats_are_violations(release_201) -> None:
    _, pack = release_201
    lines = pack.stdout.splitlines()
    for expected in RELEASE_201_CROSS_SLOT:
        assert expected in lines
    assert sum(line.startswith("violation shared_sentence ") for line in lines) == 101


# T-4 and T-11: the live bank reads alike through both modes; the reader equals the
# generator's parser on the vendored transcript; the check writes nothing.
def test_live_bank_modes_agree_and_reader_matches_the_generator() -> None:
    status = ["git", "status", "--porcelain", "--untracked-files=all"]
    before = subprocess.run(status, cwd=ROOT, capture_output=True, text=True, check=True).stdout
    pack = _run("--catalog-root", "catalog/narratives")
    source = _run("--source", str(VENDORED_SOURCE.relative_to(ROOT)))
    after = subprocess.run(status, cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert before == after
    assert pack.returncode in (0, 1), pack.stderr
    assert source.returncode == pack.returncode
    assert source.stdout.splitlines()[1:] == pack.stdout.splitlines()[1:]
    generated = {record["key"]: record["text"] for record in generator._pf18_source_records()}
    assert check.read_source(VENDORED_SOURCE) == generated


# T-5(a): a conforming partial keyed set, as WU-PR-09's examples are.
def test_conforming_keyed_examples_pass(tmp_path: Path) -> None:
    paragraphs = {
        key: text
        for key, text in _grid().items()
        if key.split(".")[1] in {"balance", "harmony"} and key.split(".")[4] == "1"
    }
    assert len(paragraphs) == 24
    result = _run("--keyed", str(_write_keyed(tmp_path, paragraphs)))
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines()[-1] == "result=PASS"
    _assert_no_prose(result, paragraphs.values())


# T-5(b): a conforming full pack, as WU-PR-12's rewritten bank is.
def test_conforming_full_pack_passes(tmp_path: Path) -> None:
    paragraphs = _grid()
    records = []
    for key in sorted(paragraphs):
        category, band, perspective, slot = check.parse_key(key)
        records.append(
            {
                "band": band,
                "category": category,
                "category_slug": category,
                "key": key,
                "perspective": perspective,
                "slot": slot,
            }
        )
    (tmp_path / "keys.json").write_text(json.dumps(records), encoding="utf-8")
    (tmp_path / "templates.json").write_text(json.dumps(paragraphs), encoding="utf-8")
    result = _run("--catalog-root", str(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "shared_sentence any_slot groups=0 of=40 pairs=0 matches=0" in result.stdout.splitlines()
    _assert_no_prose(result, paragraphs.values())


# T-5(c): a conforming full transcript, as WU-PR-11's copy is, in the vendored row form.
def test_conforming_full_transcript_passes(tmp_path: Path) -> None:
    paragraphs = _grid()
    rows = []
    for key in sorted(paragraphs):
        category, band, perspective, slot = check.parse_key(key)
        rows += [
            f" CATEGORY: {category}  ",
            f" BAND: {band}  ",
            f" PERSPECTIVE: {perspective.replace('_', chr(92) + '_')}  ",
            f" SLOT: {slot}  ",
            f" ID: {key.replace('_', chr(92) + '_')}  ",
            f" TEXT: {paragraphs[key]}",
            "",
        ]
    path = tmp_path / "copy.md"
    path.write_text("\n".join(rows), encoding="utf-8")
    assert check.read_source(path) == paragraphs
    result = _run("--source", str(path))
    assert result.returncode == 0, result.stdout + result.stderr
    _assert_no_prose(result, paragraphs.values())


# T-6: a shared sentence repeated in a directional paragraph of the same slot, in each slot,
# as the release 2.0.1 bank repeats them (31, 34 and 34 groups).
@pytest.mark.parametrize("slot", (1, 2, 3))
def test_shared_sentence_in_each_slot_fails(tmp_path: Path, slot: int) -> None:
    shared = f"nar.balance.cool.shared.{slot}.ex-01"
    directional = f"nar.balance.cool.a_to_b.{slot}.ex-01"
    paragraphs = {
        shared: "Together you meet the pace in the middle. The day sits level.",
        directional: "With this person, you notice the weight shift. The day sits level.",
    }
    result = _run("--keyed", str(_write_keyed(tmp_path, paragraphs)))
    assert result.returncode == 1
    lines = result.stdout.splitlines()
    assert f"violation shared_sentence {shared} {directional}" in lines
    assert f"shared_sentence slot={slot} groups=1 of=1" in lines
    assert lines[-1] == "result=FAIL"
    _assert_no_prose(result, paragraphs.values())


# T-7: a shared sentence repeated across slots, as in the bank's two cross-slot pairs.
# Under the declared any-slot scope this fails; no same-slot group is involved.
def test_shared_sentence_across_slots_fails_under_the_any_slot_scope(tmp_path: Path) -> None:
    shared = "nar.expansion.open.shared.2.ex-01"
    directional = "nar.expansion.open.b_to_a.1.ex-01"
    paragraphs = {
        shared: "Together you leave the door ajar. The view keeps widening.",
        directional: "Around this person, you look further out. The view keeps widening.",
    }
    result = _run("--keyed", str(_write_keyed(tmp_path, paragraphs)))
    assert result.returncode == 1
    lines = result.stdout.splitlines()
    assert f"violation shared_sentence {shared} {directional}" in lines
    for slot in check.SLOTS:
        assert f"shared_sentence slot={slot} groups=0 of=0" in lines
    _assert_no_prose(result, paragraphs.values())


# T-8: each pattern the standard lists, sentence-initial and capitalized, as in the bank's
# "Trust gathers." and "Repair is easy.".
@pytest.mark.parametrize("pattern", check.load_standard())
def test_each_claim_pattern_fails(tmp_path: Path, pattern: str) -> None:
    key = "nar.comfort.warm.shared.1.ex-01"
    paragraphs = {key: f"Together you settle into an easy evening. {pattern.capitalize()} comes up here."}
    result = _run("--keyed", str(_write_keyed(tmp_path, paragraphs)))
    assert result.returncode == 1
    lines = result.stdout.splitlines()
    assert f"violation claim {pattern} {key}" in lines
    assert f"claim pattern={pattern} slot=1 paragraphs=1 of=1" in lines
    _assert_no_prose(result, paragraphs.values())


# T-9: every refusal token, each for an editing error in a hand-authored real input.
@pytest.mark.parametrize(
    ("args", "token"),
    (
        ((), "USAGE"),
        (("--keyed", "a.json", "--source", "b.md"), "USAGE"),
        (("--keyed", "does-not-exist.json"), "INPUT_UNREADABLE"),
    ),
)
def test_command_line_refusals(args: tuple[str, ...], token: str) -> None:
    result = _run(*args)
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == f"NARRATIVE_STANDARD_REFUSED:{token}\n"


@pytest.mark.parametrize(
    ("content", "token"),
    (
        ('{"nar.balance.cool.shared.1.ex-01": "Together you rest. The day is slow."', "INPUT_JSON_INVALID"),
        (
            '{"nar.balance.cool.shared.1.ex-01": "Together you rest. The day is slow.", '
            '"nar.balance.cool.shared.1.ex-01": "Together you wait. The day is long."}',
            "INPUT_JSON_INVALID",
        ),
        ('{"nar.balance.cool.shared.4.ex-01": "Together you rest. The day is slow."}', "KEY_MALFORMED"),
    ),
)
def test_keyed_refusals(tmp_path: Path, content: str, token: str) -> None:
    path = tmp_path / "keyed.json"
    path.write_text(content, encoding="utf-8")
    result = _run("--keyed", str(path))
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == f"NARRATIVE_STANDARD_REFUSED:{token}\n"


def test_pack_refusals(tmp_path: Path) -> None:
    missing = _run("--catalog-root", str(tmp_path))
    assert (missing.returncode, missing.stdout) == (2, "")
    assert missing.stderr == "NARRATIVE_STANDARD_REFUSED:PACK_FILE_MISSING\n"
    (tmp_path / "keys.json").write_text("[]", encoding="utf-8")
    (tmp_path / "templates.json").write_text(
        '{"nar.balance.cool.shared.1.ex-01": "Together you rest. The day is slow."}',
        encoding="utf-8",
    )
    inconsistent = _run("--catalog-root", str(tmp_path))
    assert (inconsistent.returncode, inconsistent.stdout) == (2, "")
    assert inconsistent.stderr == "NARRATIVE_STANDARD_REFUSED:PACK_INCONSISTENT\n"


_ROW = (
    "CATEGORY: balance\nBAND: Cool\nPERSPECTIVE: shared\nSLOT: 1\n"
    "ID: nar.balance.cool.shared.1.ex-01\nTEXT: Together you rest. The day is slow.\n"
)


@pytest.mark.parametrize(
    ("text", "refusal"),
    (
        ("CATEGORY: balance\nBAND: Cool\nCATEGORY: balance\n", "SOURCE_CANDIDATE_INCOMPLETE:line=3"),
        ("CATEGORY: balance\nBAND: Cool\nBAND: Cool\n", "SOURCE_FIELD_REPEATED:line=3"),
        ("CATEGORY: balance\nBAND: Cool\nPERSPECTIVE: shared\nSLOT: one\n", "SOURCE_SLOT_INVALID:line=4"),
        (_ROW.replace("nar.balance.cool.", "nar.balance.warm."), "SOURCE_ID_MISMATCH:line=5"),
        (_ROW + _ROW.replace("The day is slow.", "The day is long."), "SOURCE_CONFLICTING_DUPLICATE:line=7"),
        (_ROW, "SOURCE_GRID_MISMATCH"),
    ),
)
def test_source_refusals(tmp_path: Path, text: str, refusal: str) -> None:
    path = tmp_path / "copy.md"
    path.write_text(text, encoding="utf-8")
    result = _run("--source", str(path))
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == f"NARRATIVE_STANDARD_REFUSED:{refusal}\n"


def test_standard_block_refusal(tmp_path: Path) -> None:
    standard = check.STANDARD_PATH.read_text(encoding="utf-8")
    edited = tmp_path / "standard.md"
    edited.write_text(standard.replace('"claim_match"', '"claim_mode"'), encoding="utf-8")
    with pytest.raises(check.Refusal) as refusal:
        check.load_standard(edited)
    assert refusal.value.render() == "NARRATIVE_STANDARD_REFUSED:STANDARD_BLOCK_INVALID"


# T-10: build-time only; no runtime module refers to the check.
def test_no_runtime_module_refers_to_the_check() -> None:
    referrers = [
        path.relative_to(ROOT).as_posix()
        for root in ("engine", "adapter", "presenter")
        for path in sorted((ROOT / root).rglob("*.py"))
        if "check_narrative_standard" in path.read_text(encoding="utf-8")
    ]
    assert referrers == []
