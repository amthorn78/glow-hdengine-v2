"""Declared updates: what one named regression comparison may differ in (HDE-CRD-0006 WU-PR-03).

HDE Governance §6.1.2 to §6.1.4 make any mismatched comparability field ``FAIL``.
A Product Owner decision in HDE Build Notes may allow a planned release to differ
from its baseline in the dependency lock and the Python version, with the exact
old and new values declared before the run.  ``tools/bench/declared_updates.json``
holds those declarations, and this module is its only reader.

* A comparison uses a declaration only when its caller names it.  No name means
  the strict comparison, and this file is then not read at all.
* Only ``DECLARABLE_FIELDS`` can be declared.  Any other field, key or value form
  makes the whole file invalid.
* A declaration admits nothing by itself.

Standard library only: the release bench driver reads it on a runner with nothing
installed.  Refusals: ``BENCH_DECLARED_UPDATE_INVALID`` (the file) and
``BENCH_DECLARED_UPDATE_UNKNOWN`` (the name).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from tools.bench.corpus import BenchRefusal

PATH = Path(__file__).with_name("declared_updates.json")
SCHEMA = "hde_bench_declared_updates.v1"
#: The only comparability fields a declaration can name, with the form of their values.
DECLARABLE_FIELDS: Mapping[str, re.Pattern[str]] = {
    "dependency_lock_sha256": re.compile(r"[0-9a-f]{64}"),
    "python.version": re.compile(r"[0-9]+\.[0-9]+\.[0-9]+"),
}
NAME = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")
_IMAGE = re.compile(r"ghcr\.io/amthorn78/glow-hdengine-v2@sha256:[0-9a-f]{64}")


@dataclass(frozen=True)
class Declaration:
    name: str
    authority: str
    baseline_image: str
    fields: Mapping[str, tuple[str, str]]  # field -> (baseline value, candidate value)


def _invalid() -> BenchRefusal:
    return BenchRefusal("BENCH_DECLARED_UPDATE_INVALID")


def _object(value: object, keys: set[str]) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != keys:
        raise _invalid()
    return value


def _text(value: object, form: re.Pattern[str]) -> str:
    if not isinstance(value, str) or not form.fullmatch(value):
        raise _invalid()
    return value


def _strict_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise _invalid()
    return dict(pairs)


def _declaration(value: object) -> Declaration:
    entry = _object(value, {"authority", "baseline_image", "fields", "name"})
    fields = entry["fields"]
    if not isinstance(fields, dict) or not fields or not set(fields) <= set(DECLARABLE_FIELDS):
        raise _invalid()
    pairs = {}
    for field, sides in fields.items():
        sides = _object(sides, {"baseline", "candidate"})
        pair = tuple(_text(sides[side], DECLARABLE_FIELDS[field]) for side in ("baseline", "candidate"))
        if pair[0] == pair[1]:
            raise _invalid()
        pairs[field] = pair
    return Declaration(
        name=_text(entry["name"], NAME),
        authority=_text(entry["authority"], re.compile(r"\S(.*\S)?")),
        baseline_image=_text(entry["baseline_image"], _IMAGE),
        fields=pairs,
    )


def load(name: str, path: Path = PATH) -> Declaration:
    """The declaration ``name``, after every declaration of the file was checked."""

    try:
        value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_strict_object)
    except (OSError, ValueError):
        raise _invalid() from None
    document = _object(value, {"declarations", "schema_version"})
    if document["schema_version"] != SCHEMA or not isinstance(document["declarations"], list):
        raise _invalid()
    declarations = [_declaration(entry) for entry in document["declarations"]]
    by_name = {declaration.name: declaration for declaration in declarations}
    if len(by_name) != len(declarations):
        raise _invalid()
    if name not in by_name:
        raise BenchRefusal("BENCH_DECLARED_UPDATE_UNKNOWN")
    return by_name[name]
