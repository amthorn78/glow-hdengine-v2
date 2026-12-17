#!/usr/bin/env python3
"""Check narrative copy against the HDE-CRD-0005 editorial standard (build-time only).

HDE-CRD-0005 WU-PR-08 (Specification S01; Plan IF-7). The standard is
``docs/crd/hde-crd-0005-narrative-standard-v1.md``; its section 8.2 holds one JSON
block that declares the rule this tool implements and lists the claim patterns it
enforces. The tool reads that block at every run and refuses to run if a declaration
differs from what the code below implements, so the standard and the check agree.

Usage, exactly one input mode::

    python tools/evidence/check_narrative_standard.py --catalog-root DIR
    python tools/evidence/check_narrative_standard.py --source FILE
    python tools/evidence/check_narrative_standard.py --keyed FILE

``--catalog-root`` reads a narrative pack's ``keys.json`` and ``templates.json``.
``--source`` reads a transcript in the HDE Narrative Deliverables row form
(``CATEGORY``, ``BAND``, ``PERSPECTIVE``, ``SLOT``, ``ID``, ``TEXT``) and requires the
full 360-identity grid. ``--keyed`` reads a non-empty JSON object of narrative key to
paragraph, such as a partial example set, and asserts no coverage.

Rules:

* Shared sentence: within one category and band, no sentence of a ``shared``
  paragraph may appear in an ``a_to_b`` or ``b_to_a`` paragraph, whatever their
  slots. Sentences are split after ``.``, ``!`` or ``?`` followed by whitespace and
  compared case-insensitively without the final full stop.
* Claim: no paragraph may contain a listed claim pattern at the start of a word,
  case-insensitively.

Output is keys and counts only, never a paragraph or a sentence, sorted and
deterministic. Exit status: 0 when both rules hold; 1 when either fails, naming the
keys; 2 for a refusal, when standard output is empty and standard error carries one
``NARRATIVE_STANDARD_REFUSED:<TOKEN>`` line (source refusals add ``:line=<n>``).

Limits: no semantic judgement (synonyms and paraphrase are people's); only
whole-sentence equality counts; a word that starts with a pattern counts; a pack's
grid closure is not re-asserted (``generate_narrative_registry_diff.py
--check-pf17-pack`` and the loader own it); ``suppression_map.json`` is not read,
because every candidate in the bank is held to the standard. The tool writes
nothing, and no runtime module imports it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.compat.categories import CATEGORIES_ORDER_V1  # noqa: E402
from engine.narratives.constants import BANDS, PERSPECTIVES  # noqa: E402
from engine.runtime.determinism_env import ensure_determinism_env  # noqa: E402

STANDARD_PATH = ROOT / "docs" / "crd" / "hde-crd-0005-narrative-standard-v1.md"
STANDARD_BLOCK_OPEN = "```json hde-crd-0005-narrative-standard-check"
STANDARD_BLOCK_CLOSE = "```"
CLAIM_MATCH = "word_start_ignore_case"
SENTENCE_RULE = (
    "split_after_terminal_mark_and_whitespace_compare_ignore_case_without_final_full_stop"
)
SHARED_SENTENCE_SCOPE = "same_category_and_band_any_slot"
STANDARD_KEYS = frozenset(
    {"claim_match", "claim_patterns", "sentence_rule", "shared_sentence_scope"}
)

SLOTS = (1, 2, 3)
SHARED = "shared"
DIRECTIONAL = ("a_to_b", "b_to_a")
EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_REFUSED = 2
REFUSAL_PREFIX = "NARRATIVE_STANDARD_REFUSED"

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_PATTERN_WORD = re.compile(r"[a-z]+")
_DIGITS = re.compile(r"[0-9]+")
_KEY = re.compile(
    r"nar\.(?P<category>[a-z]+)\.(?P<band>[a-z]+)\.(?P<perspective>[a-z_]+)"
    r"\.(?P<slot>[123])\.(?P<family>[a-z0-9][a-z0-9-]*)"
)
_BAND_BY_LOWER = {band.lower(): band for band in BANDS}
_SOURCE_FIELDS = {
    "CATEGORY": "category",
    "BAND": "band",
    "PERSPECTIVE": "perspective",
    "SLOT": "slot",
    "ID": "key",
    "TEXT": "text",
}

Identity = tuple[str, str, str, int]


class Refusal(Exception):
    """An input outside the real set; reported as one stable token."""

    def __init__(self, token: str, line: int | None = None) -> None:
        super().__init__(token)
        self.token = token
        self.line = line

    def render(self) -> str:
        suffix = f":line={self.line}" if self.line is not None else ""
        return f"{REFUSAL_PREFIX}:{self.token}{suffix}"


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # argparse hook; message is not printed
        raise Refusal("USAGE")


def load_standard(path: Path = STANDARD_PATH) -> tuple[str, ...]:
    """Return the standard's claim patterns, sorted, after validating its block."""

    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise Refusal("STANDARD_BLOCK_INVALID") from exc
    starts = [index for index, line in enumerate(lines) if line == STANDARD_BLOCK_OPEN]
    if len(starts) != 1:
        raise Refusal("STANDARD_BLOCK_INVALID")
    body: list[str] = []
    for line in lines[starts[0] + 1 :]:
        if line == STANDARD_BLOCK_CLOSE:
            break
        body.append(line)
    else:
        raise Refusal("STANDARD_BLOCK_INVALID")
    try:
        payload = json.loads("\n".join(body), object_pairs_hook=_unique_pairs)
    except (json.JSONDecodeError, ValueError) as exc:
        raise Refusal("STANDARD_BLOCK_INVALID") from exc
    if not isinstance(payload, dict) or set(payload) != STANDARD_KEYS:
        raise Refusal("STANDARD_BLOCK_INVALID")
    if (
        payload["claim_match"] != CLAIM_MATCH
        or payload["sentence_rule"] != SENTENCE_RULE
        or payload["shared_sentence_scope"] != SHARED_SENTENCE_SCOPE
    ):
        raise Refusal("STANDARD_BLOCK_INVALID")
    patterns = payload["claim_patterns"]
    if (
        not isinstance(patterns, list)
        or not patterns
        or not all(isinstance(word, str) and _PATTERN_WORD.fullmatch(word) for word in patterns)
        or len(set(patterns)) != len(patterns)
    ):
        raise Refusal("STANDARD_BLOCK_INVALID")
    return tuple(sorted(patterns))


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate object key")
    return dict(pairs)


def parse_key(key: object) -> Identity:
    """Return ``(category, band, perspective, slot)`` for a well-formed narrative key."""

    if not isinstance(key, str):
        raise Refusal("KEY_MALFORMED")
    match = _KEY.fullmatch(key)
    if match is None:
        raise Refusal("KEY_MALFORMED")
    category = match["category"]
    band = _BAND_BY_LOWER.get(match["band"])
    perspective = match["perspective"]
    if category not in CATEGORIES_ORDER_V1 or band is None or perspective not in PERSPECTIVES:
        raise Refusal("KEY_MALFORMED")
    return category, band, perspective, int(match["slot"])


def _read_text(path: Path) -> str:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise Refusal("INPUT_UNREADABLE") from exc
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Refusal("INPUT_UNREADABLE") from exc


def _read_json(path: Path) -> Any:
    text = _read_text(path)
    try:
        return json.loads(text, object_pairs_hook=_unique_pairs)
    except (json.JSONDecodeError, ValueError) as exc:
        raise Refusal("INPUT_JSON_INVALID") from exc


def _paragraph_map(payload: Any) -> dict[str, str]:
    if not isinstance(payload, dict) or not payload:
        raise Refusal("INPUT_JSON_INVALID")
    if not all(isinstance(value, str) for value in payload.values()):
        raise Refusal("INPUT_JSON_INVALID")
    for key in payload:
        parse_key(key)
    return dict(payload)


def read_keyed(path: Path) -> dict[str, str]:
    """Read a keyed set: a non-empty JSON object of narrative key to paragraph."""

    return _paragraph_map(_read_json(path))


def read_pack(root: Path) -> dict[str, str]:
    """Read a pack's ``keys.json`` and ``templates.json`` and require them to agree."""

    keys_path = root / "keys.json"
    templates_path = root / "templates.json"
    if not keys_path.is_file() or not templates_path.is_file():
        raise Refusal("PACK_FILE_MISSING")
    records = _read_json(keys_path)
    templates = _paragraph_map(_read_json(templates_path))
    if not isinstance(records, list):
        raise Refusal("PACK_INCONSISTENT")
    seen: set[str] = set()
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("key"), str):
            raise Refusal("PACK_INCONSISTENT")
        key = record["key"]
        identity = parse_key(key)
        fields = (
            record.get("category"),
            record.get("band"),
            record.get("perspective"),
            record.get("slot"),
        )
        if type(record.get("slot")) is not int or fields != identity or key in seen:
            raise Refusal("PACK_INCONSISTENT")
        seen.add(key)
    if seen != set(templates):
        raise Refusal("PACK_INCONSISTENT")
    return templates


def read_source(path: Path) -> dict[str, str]:
    """Read a transcript in the HDE Narrative Deliverables row form, closed over the grid.

    The line grammar and closure refusals are the narrative generator's; its source
    digest and row-count pins are not applied, so a draft transcript can be checked.
    """

    text = _read_text(path)
    pending: dict[str, Any] = {}
    pending_lines: dict[str, int] = {}
    candidates: list[tuple[dict[str, Any], dict[str, int]]] = []
    for number, raw_line in enumerate(text.splitlines(), start=1):
        prefix, separator, raw_value = raw_line.strip().partition(":")
        if not separator or prefix not in _SOURCE_FIELDS:
            continue
        field = _SOURCE_FIELDS[prefix]
        value = raw_value.strip().replace(r"\_", "_")
        if field == "category" and pending:
            raise Refusal("SOURCE_CANDIDATE_INCOMPLETE", number)
        if field in pending:
            raise Refusal("SOURCE_FIELD_REPEATED", number)
        if field == "slot":
            if not _DIGITS.fullmatch(value):
                raise Refusal("SOURCE_SLOT_INVALID", number)
            pending[field] = int(value)
        else:
            pending[field] = value
        pending_lines[field] = number
        if field == "text":
            if set(pending) != set(_SOURCE_FIELDS.values()):
                raise Refusal("SOURCE_CANDIDATE_INCOMPLETE", number)
            candidates.append((pending, pending_lines))
            pending, pending_lines = {}, {}
    if pending:
        raise Refusal("SOURCE_CANDIDATE_INCOMPLETE", min(pending_lines.values()))

    by_identity: dict[Identity, dict[str, Any]] = {}
    for record, lines in candidates:
        identity = (record["category"], record["band"], record["perspective"], record["slot"])
        expected_prefix = ".".join(
            (
                "nar",
                record["category"],
                record["band"].lower(),
                record["perspective"],
                str(record["slot"]),
            )
        ) + "."
        if not record["key"].startswith(expected_prefix):
            raise Refusal("SOURCE_ID_MISMATCH", lines["key"])
        try:
            parse_key(record["key"])
        except Refusal as exc:
            raise Refusal("SOURCE_ID_MISMATCH", lines["key"]) from exc
        previous = by_identity.get(identity)
        if previous is not None:
            if previous != record:
                raise Refusal("SOURCE_CONFLICTING_DUPLICATE", lines["category"])
            continue
        by_identity[identity] = record
    expected = {
        (category, band, perspective, slot)
        for category in CATEGORIES_ORDER_V1
        for band in BANDS
        for perspective in PERSPECTIVES
        for slot in SLOTS
    }
    if set(by_identity) != expected:
        raise Refusal("SOURCE_GRID_MISMATCH")
    return {record["key"]: record["text"] for record in by_identity.values()}


def _sentences(text: str) -> frozenset[str]:
    result: set[str] = set()
    for piece in _SENTENCE_SPLIT.split(text.strip()):
        sentence = piece.strip().lower()
        if sentence.endswith("."):
            sentence = sentence[:-1]
        if sentence:
            result.add(sentence)
    return frozenset(result)


def evaluate(paragraphs: dict[str, str], patterns: tuple[str, ...]) -> tuple[list[str], bool]:
    """Return the report lines after the input line, and whether both rules hold."""

    groups: dict[tuple[str, str], list[tuple[str, int, str]]] = defaultdict(list)
    slot_of: dict[str, int] = {}
    slot_totals = {slot: 0 for slot in SLOTS}
    for key in paragraphs:
        category, band, perspective, slot = parse_key(key)
        groups[(category, band)].append((perspective, slot, key))
        slot_of[key] = slot
        slot_totals[slot] += 1
    sentences = {key: _sentences(text) for key, text in paragraphs.items()}

    same_slot = {slot: [0, 0] for slot in SLOTS}
    any_slot = [0, 0]
    pairs: list[tuple[str, str]] = []
    matches = 0
    for members in groups.values():
        shared = [(slot, key) for perspective, slot, key in members if perspective == SHARED]
        directional = [
            (slot, key) for perspective, slot, key in members if perspective in DIRECTIONAL
        ]
        for slot in SLOTS:
            shared_keys = [key for member_slot, key in shared if member_slot == slot]
            directional_keys = [key for member_slot, key in directional if member_slot == slot]
            if shared_keys and directional_keys:
                same_slot[slot][1] += 1
                if any(
                    sentences[a] & sentences[b] for a in shared_keys for b in directional_keys
                ):
                    same_slot[slot][0] += 1
        if shared and directional:
            any_slot[1] += 1
        group_hit = False
        for _, shared_key in shared:
            for _, directional_key in directional:
                common = len(sentences[shared_key] & sentences[directional_key])
                if common:
                    pairs.append((shared_key, directional_key))
                    matches += common
                    group_hit = True
        if group_hit:
            any_slot[0] += 1

    claims: list[tuple[str, str]] = []
    claim_lines: list[str] = []
    for pattern in patterns:
        matcher = re.compile(r"\b" + re.escape(pattern), re.IGNORECASE | re.ASCII)
        hit_keys = sorted(key for key, text in paragraphs.items() if matcher.search(text))
        claims.extend((pattern, key) for key in hit_keys)
        for slot in SLOTS:
            count = sum(1 for key in hit_keys if slot_of[key] == slot)
            claim_lines.append(
                f"claim pattern={pattern} slot={slot} paragraphs={count} of={slot_totals[slot]}"
            )

    lines = [
        f"paragraphs={len(paragraphs)} groups={len(groups)}",
        "patterns=" + ",".join(patterns),
    ]
    for slot in SLOTS:
        hit, total = same_slot[slot]
        lines.append(f"shared_sentence slot={slot} groups={hit} of={total}")
    lines.append(
        f"shared_sentence any_slot groups={any_slot[0]} of={any_slot[1]} "
        f"pairs={len(pairs)} matches={matches}"
    )
    lines.extend(claim_lines)
    lines.extend(f"violation shared_sentence {a} {b}" for a, b in sorted(pairs))
    lines.extend(f"violation claim {pattern} {key}" for pattern, key in sorted(claims))
    passed = not pairs and not claims
    lines.append("result=" + ("PASS" if passed else "FAIL"))
    return lines, passed


def main(argv: list[str] | None = None) -> int:
    try:
        ensure_determinism_env(apply=True)
        parser = _Parser(prog="check_narrative_standard.py", add_help=False)
        modes = parser.add_mutually_exclusive_group(required=True)
        modes.add_argument("--catalog-root", type=Path)
        modes.add_argument("--source", type=Path)
        modes.add_argument("--keyed", type=Path)
        args = parser.parse_args(argv)
        patterns = load_standard()
        if args.catalog_root is not None:
            mode, paragraphs = "catalog_root", read_pack(args.catalog_root)
        elif args.source is not None:
            mode, paragraphs = "source", read_source(args.source)
        else:
            mode, paragraphs = "keyed", read_keyed(args.keyed)
    except Refusal as refusal:
        print(refusal.render(), file=sys.stderr)
        return EXIT_REFUSED
    lines, passed = evaluate(paragraphs, patterns)
    print(f"input={mode}")
    print("\n".join(lines))
    return EXIT_PASS if passed else EXIT_FAIL


if __name__ == "__main__":  # pragma: no cover - CLI entrypoint
    raise SystemExit(main())
