"""Bench corpus: the fixture manifest, its digest, the pairs and the schedule.

HDE-EPIC044 WU-PR-03 (HDE Governance §6.1.1 "Fixture corpus and order"; HDE
Build Notes addendum 2.2 R-1).  The manifest fixes the corpus's identities; its
digest is the SHA-256 of the file's exact bytes, which are the repository's
canonical JSON serialization.  The harness forms every ordered pair of distinct
fixtures in ASCII order and schedules them round-robin.

Standard library only at import; the canonical-bytes check imports the
repository serializer when it runs.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Sequence, TypeVar

MANIFEST_PATH = "tools/bench/fixture_manifest.json"
MANIFEST_SCHEMA = "hde_bench_fixture_manifest.v1"
_MANIFEST_KEYS = frozenset({"corpus_rule", "fixtures", "schema_version"})
_FIXTURE_KEYS = frozenset({"path", "sha256"})
_HEX64 = re.compile(r"[0-9a-f]{64}")

T = TypeVar("T")


class BenchRefusal(Exception):
    """A named refusal: the harness stops and writes no report."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Manifest:
    sha256: str
    fixtures: tuple[tuple[str, str], ...]
    corpus_rule: str

    def paths(self) -> tuple[str, ...]:
        return tuple(path for path, _ in self.fixtures)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def _strict_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise BenchRefusal("BENCH_MANIFEST_INVALID:duplicate_key")
    return dict(pairs)


def _invalid(reason: str) -> BenchRefusal:
    return BenchRefusal(f"BENCH_MANIFEST_INVALID:{reason}")


def canonical_bytes(value: object) -> bytes:
    """The repository's canonical JSON bytes (``engine.serializer.canon``)."""

    from engine.serializer import canon

    return canon.sercanon(value)


def parse_manifest(data: bytes, *, check_canonical: bool = True) -> Manifest:
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_strict_object)
    except BenchRefusal:
        raise
    except (UnicodeDecodeError, ValueError):
        raise _invalid("json") from None
    if not isinstance(value, dict) or set(value) != _MANIFEST_KEYS:
        raise _invalid("keys")
    if value["schema_version"] != MANIFEST_SCHEMA:
        raise _invalid("schema_version")
    if not isinstance(value["corpus_rule"], str) or not value["corpus_rule"]:
        raise _invalid("corpus_rule")
    fixtures = value["fixtures"]
    if not isinstance(fixtures, list) or len(fixtures) < 2:
        raise _invalid("fixtures")
    rows: list[tuple[str, str]] = []
    for row in fixtures:
        if not isinstance(row, dict) or set(row) != _FIXTURE_KEYS:
            raise _invalid("fixture_keys")
        path, digest = row["path"], row["sha256"]
        if not isinstance(path, str) or not isinstance(digest, str) or not _HEX64.fullmatch(digest):
            raise _invalid("fixture_fields")
        pure = PurePosixPath(path)
        if pure.is_absolute() or ".." in pure.parts or "\\" in path or str(pure) != path:
            raise _invalid("fixture_path")
        rows.append((path, digest))
    ordered = [path for path, _ in rows]
    if ordered != sorted(ordered, key=lambda item: item.encode("ascii", "strict")) or len(set(ordered)) != len(ordered):
        raise _invalid("order")
    if check_canonical and canonical_bytes(value) != data:
        raise _invalid("not_canonical")
    return Manifest(sha256=sha256_bytes(data), fixtures=tuple(rows), corpus_rule=value["corpus_rule"])


def load_manifest(root: Path, *, check_canonical: bool = True) -> Manifest:
    """Read, validate and digest the manifest, then verify every fixture's bytes."""

    try:
        data = (root / MANIFEST_PATH).read_bytes()
    except OSError:
        raise _invalid("unreadable") from None
    try:
        manifest = parse_manifest(data, check_canonical=check_canonical)
    except UnicodeEncodeError:
        raise _invalid("order") from None
    for path, digest in manifest.fixtures:
        target = root / path
        try:
            actual = sha256_file(target) if target.is_file() and not target.is_symlink() else ""
        except OSError:
            actual = ""
        if actual != digest:
            raise BenchRefusal(f"BENCH_FIXTURE_DIGEST_MISMATCH:{path}")
    return manifest


def pairs(manifest: Manifest) -> tuple[tuple[str, str], ...]:
    """Every ordered pair of distinct fixtures, in ASCII order of ``(a, b)``.

    Self-pairs are ineligible (HDE Governance §6.1.1, "every eligible pair").
    """

    paths = manifest.paths()
    return tuple(sorted(((a, b) for a in paths for b in paths if a != b), key=lambda pair: (pair[0].encode(), pair[1].encode())))


def schedule(index: int, units: Sequence[T]) -> T:
    """Round-robin: invocation ``index`` uses ``units[index mod len(units)]``."""

    if index < 0 or not units:
        raise ValueError("schedule")
    return units[index % len(units)]
