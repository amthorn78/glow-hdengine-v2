"""HDE-EPIC044 WU-PR-03 criterion 5 and Plan review v1.1 C-2: the report holds
every comparability field of HDE Governance §6.1.2 and the corpus statements
of HDE Build Notes addendum 2.2 R-3; a missing field is refused and no file is
written.  HDE-EPIC044 WU-PR-04 extends the report (schema v2): the statistics
of passing entries, budgets, the parity, transport and counters blocks, and the
names of the run's other two outputs; the extended fields are refused when
missing in the same way, and ``overall_result`` stays the conjunction of every
decisive check.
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
from engine.ops import metrics_vocabulary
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
    assert value["schema_version"] == "hde_bench_report.v2"
    assert value["budget_statement"] == report.BUDGET_STATEMENT
    assert value["outputs"] == report.output_names(value["comparability"]["release_id"])


def _rebuild(value: dict, **changes: object) -> dict:
    kwargs = {
        "parent_guard_attempts": 0, "command": [], "parity": value["parity"],
        "transport": value["transport"], "counters": value["counters"],
    }
    kwargs.update(changes)
    entries = kwargs.pop("entries", value["entries"])
    return report.build_report(value["comparability"], entries, **kwargs)


def test_overall_result_is_the_conjunction_of_every_decisive_check(run_report: tuple[dict, bytes]) -> None:
    value, _ = run_report
    assert value["overall_result"] == "PASS"
    assert all(entry["result"] == "PASS" for entry in value["entries"])
    assert _rebuild(value)["overall_result"] == "PASS"
    failing = copy.deepcopy(value["entries"])
    failing[0]["result"] = "FAIL"
    assert _rebuild(value, entries=failing)["overall_result"] == "FAIL"
    assert _rebuild(value, parent_guard_attempts=1)["overall_result"] == "FAIL"
    assert _rebuild(value, parity={**value["parity"], "result": "FAIL"})["overall_result"] == "FAIL"
    assert _rebuild(value, transport={**value["transport"], "result": "FAIL"})["overall_result"] == "FAIL"
    budgeted = copy.deepcopy(value["entries"])
    budgeted[0]["budget"] = {"result": "FAIL"}
    assert _rebuild(value, entries=budgeted)["overall_result"] == "FAIL"
    compared = _rebuild(value)
    compared["comparisons"] = [{"result": "FAIL"}]
    assert report.overall_result(compared) == "FAIL"


def test_values_use_the_governance_labels_only(run_report: tuple[dict, bytes]) -> None:
    value, data = run_report
    assert {entry["profile"] for entry in value["entries"]} <= {"small", "default", "long"}
    assert value["comparability"]["rails"]["rails_state"] == "closed"
    assert b"timeout_profile" not in data and b"attempt_idx" not in data
    for entry in value["entries"]:
        assert not {"percentiles", "histogram", "p50", "p95", "p99"} & set(entry)
    rows = [*value["counters"], *(row for e in value["entries"] for row in (e.get("statistics") or {}).get("counters", []))]
    assert rows
    for row in rows:
        assert row["name"] in metrics_vocabulary.COUNTERS
        metrics_vocabulary.check_labels(row["labels"])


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


@pytest.mark.parametrize("path", list(report.conditional_entry_fields({"result": "PASS", "surface": "presenter_emission"})))
def test_a_missing_statistics_field_of_a_passing_entry_is_refused(run_report: tuple[dict, bytes], tmp_path: Path, path: str) -> None:
    value, _ = run_report
    assert value["entries"][0]["surface"] == "presenter_emission" and value["entries"][0]["result"] == "PASS"
    out = tmp_path / "bench_report.json"
    with pytest.raises(BenchRefusal) as refused:
        report.write_report(_remove(value, f"entries[0].{path}"), out, root=ROOT)
    assert refused.value.code == f"BENCH_REPORT_FIELD_MISSING:entries[0].{path}"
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


def test_inside_the_repository_an_existing_destination_is_refused(tmp_path: Path) -> None:
    """WU-PR-04 (PF10 2.5 O-1): a run never replaces a path under ``artifacts/bench/``."""

    root = tmp_path / "repository"
    bench = root / "artifacts" / "bench"
    bench.mkdir(parents=True)
    release_id = "c" * 64
    out = bench / f"bench_report_{release_id}.json"
    report.check_run_outputs(out, root, release_id)
    log_path, transport_dir = report.run_output_paths(out, release_id)
    for existing in (out, log_path):
        existing.write_bytes(b"tracked\n")
        with pytest.raises(BenchRefusal) as refused:
            report.check_run_outputs(out, root, release_id)
        assert refused.value.code == "BENCH_OUTPUT_PATH_EXISTS"
        existing.unlink()
    transport_dir.mkdir()
    with pytest.raises(BenchRefusal) as refused:
        report.check_run_outputs(out, root, release_id)
    assert refused.value.code == "BENCH_OUTPUT_PATH_EXISTS"
    transport_dir.rmdir()
    os.symlink(tmp_path, transport_dir)
    with pytest.raises(BenchRefusal) as refused:
        report.check_run_outputs(out, root, release_id)
    assert refused.value.code == "BENCH_OUTPUT_PATH_EXISTS"
    transport_dir.unlink()
    transport_dir.write_bytes(b"x")
    with pytest.raises(BenchRefusal) as refused:
        report.check_run_outputs(out, root, release_id)
    assert refused.value.code in {"BENCH_OUTPUT_PATH_EXISTS", "BENCH_OUTPUT_PATH_INVALID"}


def test_outside_the_repository_an_existing_report_is_replaced(run_report: tuple[dict, bytes], tmp_path: Path) -> None:
    value, data = run_report
    out = tmp_path / "bench_report.json"
    out.write_bytes(b"old\n")
    report.check_run_outputs(out, ROOT, value["comparability"]["release_id"])
    assert report.write_report(value, out, root=ROOT) == data
    assert out.read_bytes() == data


# HDE-EPIC044 WU-PR-05: the release bench workflow runs the harness inside a published
# image, whose tree has no ``.git``; ``--code-image``/``--code-commit`` give its identity.
IMAGE = "ghcr.io/amthorn78/glow-hdengine-v2@sha256:d20ef1e6e9ab287b40750c7d04de11c800a920bd0a517cb3a98d02aa90754ef6"
COMMIT = "06f1e671ac31caa6a7a39515cb19153b7e025b2a"


def test_an_image_run_takes_its_source_identity_from_the_options_and_never_from_git(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_git(*_args: object) -> str:
        raise AssertionError("git was called for an image run")

    monkeypatch.setattr(report, "_git", no_git)
    code_under_test = report.code_under_test(IMAGE, COMMIT)
    assert code_under_test == {"image": IMAGE, "source_commit": COMMIT}
    from engine.runtime.determinism_env import DETERMINISM_ENV_PINS

    env = {**DETERMINISM_ENV_PINS, "APP_ENV": "dev", "PYTHONHASHSEED": "0"}
    comparability = report.collect_comparability(
        ROOT, release_id="0" * 64, manifest_sha256="1" * 64, child_environment=env, code_under_test=code_under_test,
    )
    assert comparability["source"] == {"commit": COMMIT, "tree": "image"}


@pytest.mark.parametrize(
    ("image", "commit"),
    [
        ("ghcr.io/amthorn78/glow-hdengine-v2:latest", COMMIT),
        (IMAGE, COMMIT[:12]),
        (IMAGE, None),
        (None, COMMIT),
    ],
)
def test_a_malformed_or_partial_identity_is_refused(image: str | None, commit: str | None) -> None:
    with pytest.raises(BenchRefusal, match="BENCH_CODE_IMAGE_INVALID"):
        report.code_under_test(image, commit)
    assert report.code_under_test(None, None) is None


def _bench_run(tmp_path: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ.get("PATH", ""), "LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "1", "ALLOW_NETWORK": "0"}
    return subprocess.run(
        [sys.executable, "-m", "tools.bench", "run", "--profile", "small", "--temperature", "warm",
         "--unit", "narrative_selection_router", "--out", str(tmp_path / "bench_report.json"), *extra],
        cwd=ROOT, env=env, capture_output=True, text=True,
    )


def test_the_options_reach_the_report_and_a_checkout_run_is_unchanged(tmp_path: Path) -> None:
    (tmp_path / "image").mkdir()
    (tmp_path / "checkout").mkdir()
    image_run = _bench_run(tmp_path / "image", "--code-image", IMAGE, "--code-commit", COMMIT)
    checkout_run = _bench_run(tmp_path / "checkout")
    assert image_run.returncode in (0, 1) and checkout_run.returncode in (0, 1), image_run.stderr + checkout_run.stderr
    image_report = json.loads((tmp_path / "image" / "bench_report.json").read_text(encoding="utf-8"))
    checkout_report = json.loads((tmp_path / "checkout" / "bench_report.json").read_text(encoding="utf-8"))
    assert image_report["comparability"]["source"] == {"commit": COMMIT, "tree": "image"}
    assert image_report["provenance"]["code_under_test"] == {"image": IMAGE, "source_commit": COMMIT}
    assert "code_under_test" not in checkout_report["provenance"]
    assert set(checkout_report["provenance"]) == {"command", "generated_at_utc", "parent_guard_attempts"}
    assert checkout_report["comparability"]["source"]["tree"] in ("clean", "modified")
    assert set(image_report) == set(checkout_report)


def test_a_malformed_option_is_refused_before_measuring_and_one_alone_is_a_usage_error(tmp_path: Path) -> None:
    refused = _bench_run(tmp_path, "--code-image", "not-a-reference", "--code-commit", COMMIT)
    assert refused.returncode == 5 and refused.stderr.strip() == "BENCH_CODE_IMAGE_INVALID"
    assert not (tmp_path / "bench_report.json").exists()
    usage = _bench_run(tmp_path, "--code-commit", COMMIT)
    assert usage.returncode == 2 and "given together or not at all" in usage.stderr
