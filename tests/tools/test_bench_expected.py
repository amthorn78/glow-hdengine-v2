"""HDE-EPIC044 WU-PR-03 instruction S-3: the pinned expected results equal the
release's own result, and are anchored to tracked sources the harness does not
produce (the catalog's category order and the determinism gate proof).
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from engine.config.registry_loader import load_active_mechanics_bundle
from engine.serializer import canon
from tools.bench import corpus, expected
from tools.bench.corpus import BenchRefusal

ROOT = Path(__file__).resolve().parents[2]
# HDE-CRD-0006 S09: the release's own identity, hashed here from the manifest it ships.
RELEASE_ID = hashlib.sha256(
    canon.sercanon(json.loads((ROOT / "catalog/manifest.json").read_bytes()), sort_keys=True)
).hexdigest()
GATE_PROOF = ROOT / "audit/gates/parity/reader_cli"


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "1", "ALLOW_NETWORK": "0", "APP_ENV": "dev"})
    return env


def test_expected_check_regenerates_the_file_through_the_product_path() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "tools.bench", "expected", "--check"],
        cwd=ROOT, env=_env(), capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr


def test_expectation_belongs_to_this_release_and_corpus() -> None:
    expectation = expected.load(ROOT)
    manifest = corpus.load_manifest(ROOT)
    assert expectation.release_id == load_active_mechanics_bundle().release_id == RELEASE_ID
    assert expectation.fixture_manifest_sha256 == manifest.sha256
    assert tuple((p.a, p.b) for p in expectation.pairs) == corpus.pairs(manifest)
    for pair in expectation.pairs:
        assert [row["category_id"] for row in pair.rows] == list(expectation.category_order)
        assert len(pair.rows) == 10
    data = (ROOT / expected.EXPECTED_PATH).read_bytes()
    assert canon.sercanon(json.loads(data)) == data


def test_category_order_is_the_catalog_center_map_order() -> None:
    catalog = json.loads((ROOT / "catalog/magic10_mechanics_v2.json").read_text(encoding="utf-8"))
    assert [row["category_id"] for row in catalog["center_map"]] == list(expected.load(ROOT).category_order)


def test_reader_digests_and_harmony_band_match_the_tracked_gate_proof() -> None:
    expectation = expected.load(ROOT)
    summary = json.loads((GATE_PROOF / "summary.json").read_text(encoding="utf-8"))
    ab = json.loads((GATE_PROOF / "ab.json").read_text(encoding="utf-8"))
    assert ab["release_id"] == expectation.release_id
    by_pair = {(p.a, p.b): p for p in expectation.pairs}
    left, right = summary["fixtures"]["left"], summary["fixtures"]["right"]
    assert by_pair[(left, right)].reader_v1_sha256 == summary["hashes"]["ab_sha256"]
    assert by_pair[(right, left)].reader_v1_sha256 == summary["hashes"]["ba_sha256"]
    harmony = [row for row in by_pair[(left, right)].rows if row["category_id"] == "harmony"]
    assert [row["band"] for row in harmony] == [band["band"] for band in ab["categories"] if band["id"] == "harmony"]


def test_an_expectation_for_another_release_is_refused(tmp_path: Path) -> None:
    value = json.loads((ROOT / expected.EXPECTED_PATH).read_bytes())
    other = "0" * 64
    value["release_id"] = other
    for pair in value["pairs"]:
        pair["compat_result"]["release_id"] = other
    target = tmp_path / "expected_results.json"
    target.write_bytes(canon.sercanon(value))
    loaded = expected.load(ROOT, target)
    with pytest.raises(BenchRefusal) as refused:
        expected.bind(loaded, corpus.load_manifest(ROOT), load_active_mechanics_bundle().release_id)
    assert refused.value.code == "BENCH_EXPECTATION_RELEASE_MISMATCH"
