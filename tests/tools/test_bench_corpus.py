"""HDE-EPIC044 WU-PR-03 criterion 4 and Plan review v1.1 C-1: the fixture
manifest fixes exactly the corpus of HDE Build Notes addendum 2.2 R-1, its
digest covers the fixtures' bytes, and pairs run in ASCII order, round-robin.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from engine.serializer import canon
from tools.bench import corpus, expected, surfaces
from tools.bench.corpus import BenchRefusal

ROOT = Path(__file__).resolve().parents[2]
ALICE = "fixtures/charts/alice.json"
BOB = "fixtures/charts/bob.json"
# HDE Build Notes addendum 2.2 R-1: the corpus and its SHA-256 values.
CORPUS_R1 = (
    (ALICE, "9e4237b9cc406d2fc21d83789536a3dd892c808f68a18bb1a21ee569fa4a87ed"),
    (BOB, "18b5240c60fd631258c5fb90cd6b0cdcb81342d0e6f3480c280c3dcb424bd4c9"),
)


def _manifest_bytes() -> bytes:
    return (ROOT / corpus.MANIFEST_PATH).read_bytes()


def test_manifest_fixes_exactly_the_addendum_corpus() -> None:
    manifest = corpus.load_manifest(ROOT)
    assert manifest.fixtures == CORPUS_R1
    for path, digest in manifest.fixtures:
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == digest


def test_manifest_bytes_are_canonical_and_its_digest_covers_them() -> None:
    data = _manifest_bytes()
    assert canon.sercanon(json.loads(data)) == data
    assert corpus.load_manifest(ROOT).sha256 == hashlib.sha256(data).hexdigest()
    paths = [row["path"] for row in json.loads(data)["fixtures"]]
    assert paths == sorted(paths)


def test_pairs_are_the_ordered_distinct_pairs_in_ascii_order() -> None:
    assert corpus.pairs(corpus.load_manifest(ROOT)) == ((ALICE, BOB), (BOB, ALICE))


def test_schedule_is_round_robin() -> None:
    pairs = corpus.pairs(corpus.load_manifest(ROOT))
    assert [corpus.schedule(i, pairs) for i in range(6)] == [pairs[i % 2] for i in range(6)]
    unit = surfaces.make_unit("microbench_narrative_key_lookup")
    unit.prepare(ROOT, expected.load(ROOT), 1)
    assert len(unit.items) == 40
    order = expected.load(ROOT).category_order
    assert [item[0] for item in unit.items[:20:2]] == list(order)
    assert [item[2] for item in unit.items[:2]] == ["a_to_b", "b_to_a"]
    assert corpus.schedule(41, unit.items) == unit.items[1]


def _copy_corpus(tmp_path: Path) -> Path:
    for relative in (corpus.MANIFEST_PATH, ALICE, BOB):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    return tmp_path


def test_changing_a_fixture_is_refused_and_changes_the_digest(tmp_path: Path) -> None:
    root = _copy_corpus(tmp_path)
    chart = root / BOB
    chart.write_bytes(chart.read_bytes() + b"\n")
    with pytest.raises(BenchRefusal) as refused:
        corpus.load_manifest(root)
    assert refused.value.code == f"BENCH_FIXTURE_DIGEST_MISMATCH:{BOB}"
    value = json.loads((root / corpus.MANIFEST_PATH).read_bytes())
    value["fixtures"][1]["sha256"] = hashlib.sha256(chart.read_bytes()).hexdigest()
    (root / corpus.MANIFEST_PATH).write_bytes(canon.sercanon(value))
    assert corpus.load_manifest(root).sha256 != corpus.load_manifest(ROOT).sha256


def test_a_hand_formatted_or_reordered_manifest_is_refused(tmp_path: Path) -> None:
    value = json.loads(_manifest_bytes())
    with pytest.raises(BenchRefusal, match="BENCH_MANIFEST_INVALID:not_canonical"):
        corpus.parse_manifest(json.dumps(value, indent=2).encode())
    value["fixtures"].reverse()
    with pytest.raises(BenchRefusal, match="BENCH_MANIFEST_INVALID:order"):
        corpus.parse_manifest(canon.sercanon(value))
