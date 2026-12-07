"""HDE-EPIC044 WU-PR-03 criterion 5 and Plan review v1.1 C-2: the report holds
every comparability field of HDE Governance §6.1.2 and the corpus statements
of HDE Build Notes addendum 2.2 R-3; a missing field is refused and no file is
written.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from engine.serializer import canon
from tools.bench import corpus, report
from tools.bench.corpus import BenchRefusal

ROOT = Path(__file__).resolve().parents[2]


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "1", "ALLOW_NETWORK": "0", "APP_ENV": "dev"})
    return env


@pytest.fixture(scope="module")
def run_report(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict, bytes]:
    out = tmp_path_factory.mktemp("bench") / "bench_report.json"
    completed = subprocess.run(
        [sys.executable, "-m", "tools.bench", "run", "--profile", "small",
         "--unit", "presenter_emission", "--unit", "narrative_selection_router", "--out", str(out)],
        cwd=ROOT, env=_env(), capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr
    data = out.read_bytes()
    return json.loads(data), data


def test_every_required_field_and_statement_is_present(run_report: tuple[dict, bytes]) -> None:
    value, data = run_report
    assert report.first_missing(value) is None
    assert value["statements"] == report.STATEMENTS
    assert canon.sercanon(value) == data
    assert value["comparability"]["fixture_manifest_sha256"] == corpus.load_manifest(ROOT).sha256
    assert value["comparability"]["dependency_lock_sha256"] == corpus.sha256_file(ROOT / "requirements.lock")
    assert len(value["entries"]) == 4


def test_overall_result_is_the_conjunction_of_the_entries(run_report: tuple[dict, bytes]) -> None:
    value, _ = run_report
    assert value["overall_result"] == "PASS"
    assert all(entry["result"] == "PASS" for entry in value["entries"])
    failing = copy.deepcopy(value["entries"])
    failing[0]["result"] = "FAIL"
    rebuilt = report.build_report(value["comparability"], failing, parent_guard_attempts=0, command=[])
    assert rebuilt["overall_result"] == "FAIL"
    assert report.build_report(value["comparability"], value["entries"], parent_guard_attempts=1, command=[])["overall_result"] == "FAIL"


def test_values_use_the_governance_labels_only(run_report: tuple[dict, bytes]) -> None:
    value, data = run_report
    assert {entry["profile"] for entry in value["entries"]} <= {"small", "default", "long"}
    assert value["comparability"]["rails"]["rails_state"] == "closed"
    assert b"timeout_profile" not in data and b"attempt_idx" not in data
    for entry in value["entries"]:
        assert not {"percentiles", "histogram", "p50", "p95", "p99"} & set(entry)


def _remove(value: dict, path: str) -> dict:
    target = copy.deepcopy(value)
    node = target
    if path.startswith("entries[0]."):
        node = target["entries"][0]
        path = path.removeprefix("entries[0].")
    parts = path.split(".")
    for part in parts[:-1]:
        node = node[part]
    del node[parts[-1]]
    return target


@pytest.mark.parametrize(
    "path",
    list(report.REQUIRED_RUN_FIELDS) + [f"entries[0].{field}" for field in report.REQUIRED_ENTRY_FIELDS],
)
def test_a_missing_field_is_refused_and_nothing_is_written(run_report: tuple[dict, bytes], tmp_path: Path, path: str) -> None:
    value, _ = run_report
    out = tmp_path / "bench_report.json"
    with pytest.raises(BenchRefusal) as refused:
        report.write_report(_remove(value, path), out, root=ROOT)
    assert refused.value.code == f"BENCH_REPORT_FIELD_MISSING:{path}"
    assert list(tmp_path.iterdir()) == []


def test_an_output_directory_that_does_not_exist_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "missing" / "bench_report.json"
    completed = subprocess.run(
        [sys.executable, "-m", "tools.bench", "run", "--profile", "small", "--unit", "presenter_emission", "--out", str(out)],
        cwd=ROOT, env=_env(), capture_output=True, text=True,
    )
    assert completed.returncode == 5
    assert "BENCH_OUTPUT_PATH_INVALID" in completed.stderr
    assert not out.exists()


def test_a_tracked_file_named_as_the_report_is_refused_and_left_unchanged() -> None:
    """Review finding on amthorn78/glow-hdengine-v2#898: ``--out`` naming a
    tracked file must not replace it with the report."""

    pinned = ROOT / "tools" / "bench" / "expected_results.json"
    before = pinned.read_bytes()
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "tools.bench", "run", "--profile", "small", "--unit", "presenter_emission",
             "--temperature", "warm", "--out", "tools/bench/expected_results.json"],
            cwd=ROOT, env=_env(), capture_output=True, text=True,
        )
        after = pinned.read_bytes()
    finally:
        if pinned.read_bytes() != before:
            pinned.write_bytes(before)
    assert completed.returncode == 5
    assert completed.stderr.strip() == "BENCH_OUTPUT_PATH_IN_REPOSITORY"
    assert after == before


def test_only_the_release_report_directory_is_accepted_inside_the_repository(tmp_path: Path) -> None:
    """WU-PR-13 commits its report at ``artifacts/bench/bench_report_<RELEASE_ID>.json``."""

    root = tmp_path / "repository"
    (root / "artifacts" / "bench").mkdir(parents=True)
    (root / "tools").mkdir()
    report.check_output_path(root / "artifacts" / "bench" / "bench_report.json", root)
    report.check_output_path(tmp_path / "bench_report.json", root)
    for inside in (root / "bench_report.json", root / "artifacts" / "bench_report.json", root / "tools" / "bench_report.json"):
        with pytest.raises(BenchRefusal) as refused:
            report.check_output_path(inside, root)
        assert refused.value.code == "BENCH_OUTPUT_PATH_IN_REPOSITORY"
