"""Pinned expected results for the bench's correctness gate (HDE-EPIC044 WU-PR-03).

``tools/bench/expected_results.json`` holds, for each ordered fixture pair, the
complete ``magic10_compat_result.v2`` value the release returns, the SHA-256 of
its canonical emission and the SHA-256 of the dev Reader's v1 body.  It is
written and checked only through the product's own path (``build``); a bench
run reads it and never computes its own expectation (HDE Governance §6.1.1
"Correctness before timing"; HDE Build Notes addendum 2.2 R-2).

Standard library only at import; ``build`` imports the code under test.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from tools.bench import corpus
from tools.bench.corpus import BenchRefusal

EXPECTED_PATH = "tools/bench/expected_results.json"
SCHEMA = "hde_bench_expected_results.v1"
_KEYS = frozenset({"category_order", "fixture_manifest_sha256", "pairs", "release_id", "schema_version"})
_PAIR_KEYS = frozenset({"a", "b", "compat_result", "compat_result_sha256", "reader_v1_sha256"})
_ROW_KEYS = frozenset({"band", "category_id", "personal_hi_to_lo_key", "personal_lo_to_hi_key", "score", "shared_key"})
_HEX64 = re.compile(r"[0-9a-f]{64}")
READER_TZ = "UTC"


@dataclass(frozen=True)
class PairExpectation:
    a: str
    b: str
    compat_result: dict
    compat_result_sha256: str
    reader_v1_sha256: str

    @property
    def rows(self) -> list[dict]:
        return self.compat_result["categories"]


@dataclass(frozen=True)
class Expectation:
    release_id: str
    fixture_manifest_sha256: str
    category_order: tuple[str, ...]
    pairs: tuple[PairExpectation, ...]
    sha256: str


def _invalid(reason: str) -> BenchRefusal:
    return BenchRefusal(f"BENCH_EXPECTATION_INVALID:{reason}")


def _strict_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise _invalid("duplicate_key")
    return dict(pairs)


def parse(data: bytes) -> Expectation:
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_strict_object)
    except BenchRefusal:
        raise
    except (UnicodeDecodeError, ValueError):
        raise _invalid("json") from None
    if not isinstance(value, dict) or set(value) != _KEYS:
        raise _invalid("keys")
    if value["schema_version"] != SCHEMA:
        raise _invalid("schema_version")
    for key in ("release_id", "fixture_manifest_sha256"):
        if not isinstance(value[key], str) or not _HEX64.fullmatch(value[key]):
            raise _invalid(key)
    order = value["category_order"]
    if not isinstance(order, list) or len(order) != 10 or len(set(order)) != 10 or not all(isinstance(c, str) and c for c in order):
        raise _invalid("category_order")
    raw_pairs = value["pairs"]
    if not isinstance(raw_pairs, list) or not raw_pairs:
        raise _invalid("pairs")
    pairs: list[PairExpectation] = []
    for raw in raw_pairs:
        if not isinstance(raw, dict) or set(raw) != _PAIR_KEYS:
            raise _invalid("pair_keys")
        for key in ("compat_result_sha256", "reader_v1_sha256"):
            if not isinstance(raw[key], str) or not _HEX64.fullmatch(raw[key]):
                raise _invalid(key)
        result = raw["compat_result"]
        if not isinstance(result, dict) or result.get("release_id") != value["release_id"]:
            raise _invalid("compat_result")
        rows = result.get("categories")
        if not isinstance(rows, list) or [row.get("category_id") if isinstance(row, dict) else None for row in rows] != order:
            raise _invalid("compat_result_categories")
        for row in rows:
            if set(row) != _ROW_KEYS or not isinstance(row["score"], int) or isinstance(row["score"], bool) or not isinstance(row["band"], str):
                raise _invalid("compat_result_row")
        if not isinstance(raw["a"], str) or not isinstance(raw["b"], str):
            raise _invalid("pair_paths")
        pairs.append(PairExpectation(raw["a"], raw["b"], result, raw["compat_result_sha256"], raw["reader_v1_sha256"]))
    return Expectation(
        release_id=value["release_id"],
        fixture_manifest_sha256=value["fixture_manifest_sha256"],
        category_order=tuple(order),
        pairs=tuple(pairs),
        sha256=corpus.sha256_bytes(data),
    )


def load(root: Path, path: Path | None = None) -> Expectation:
    target = path if path is not None else root / EXPECTED_PATH
    try:
        data = target.read_bytes()
    except OSError:
        raise _invalid("unreadable") from None
    return parse(data)


def bind(expectation: Expectation, manifest: corpus.Manifest, release_id: str) -> None:
    """Refuse an expectation file that does not belong to this release and corpus."""

    if expectation.release_id != release_id:
        raise BenchRefusal("BENCH_EXPECTATION_RELEASE_MISMATCH")
    if expectation.fixture_manifest_sha256 != manifest.sha256 or tuple((p.a, p.b) for p in expectation.pairs) != corpus.pairs(manifest):
        raise BenchRefusal("BENCH_EXPECTATION_CORPUS_MISMATCH")


def load_chart(root: Path, path: str) -> dict:
    """A corpus chart as the Reader route uses it: parsed, with ``tz`` removed."""

    chart = json.loads((root / path).read_text(encoding="utf-8"))
    chart.pop("tz", None)
    return chart


def reader_query(a: str, b: str) -> dict[str, str]:
    return {"v": "1", "a": a, "b": b, "a_tz": READER_TZ, "b_tz": READER_TZ}


def build(root: Path) -> dict[str, object]:
    """Build the expectation value through the product's own path."""

    if os.environ.get("APP_ENV") != "dev":
        raise BenchRefusal("BENCH_APP_ENV_NOT_DEV")
    from adapter.http_reader import create_app
    from engine.bodygraph.resolver import resolve_compat_chart
    from engine.compat.compute import evaluate_pair, evaluation_party
    from engine.config.registry_loader import load_active_mechanics_bundle
    from engine.presenter.emitter import emit_public

    manifest = corpus.load_manifest(root)
    release_id = load_active_mechanics_bundle().release_id
    client = create_app().test_client()
    parties = {
        path: evaluation_party(resolve_compat_chart(load_chart(root, path), source_policy="local", env=None))
        for path in manifest.paths()
    }
    built_pairs = []
    for a, b in corpus.pairs(manifest):
        result = evaluate_pair(parties[a], parties[b])
        response = client.get("/reader", query_string=reader_query(a, b))
        if response.status_code != 200:
            raise BenchRefusal(f"BENCH_EXPECTATION_BUILD_FAILED:reader_status_{response.status_code}")
        built_pairs.append(
            {
                "a": a,
                "b": b,
                "compat_result": result,
                "compat_result_sha256": corpus.sha256_bytes(emit_public(result)),
                "reader_v1_sha256": corpus.sha256_bytes(response.get_data()),
            }
        )
    return {
        "category_order": [row["category_id"] for row in built_pairs[0]["compat_result"]["categories"]],
        "fixture_manifest_sha256": manifest.sha256,
        "pairs": built_pairs,
        "release_id": release_id,
        "schema_version": SCHEMA,
    }


def build_bytes(root: Path) -> bytes:
    data = corpus.canonical_bytes(build(root))
    parse(data)
    return data


def write(root: Path) -> None:
    (root / EXPECTED_PATH).write_bytes(build_bytes(root))


def check(root: Path) -> bool:
    try:
        current = (root / EXPECTED_PATH).read_bytes()
    except OSError:
        raise _invalid("unreadable") from None
    return current == build_bytes(root)
