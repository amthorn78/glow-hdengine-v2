"""HDE-EPIC044 WU-PR-05: the slo_verify job's ``verify`` command (HDE Governance Appendix C.4).

The inputs are reports the harness actually writes and outputs the comparator
actually writes: short real runs of the Narrative Selection Router unit, which
carries a §6.2 budget on the ``default`` warm profile.  A failed report is the
real report with a failure value the writer emits and the overall result the
writer would recompute; an inconsistent one is a hand-edited report an operator
could pass with ``--report``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tools.bench import report

ROOT = Path(__file__).resolve().parents[2]
CLOSED = {"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "1", "ALLOW_NETWORK": "0"}
UNIT = "narrative_selection_router"


def _bench(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "tools.bench", *args],
        cwd=ROOT, env={"PATH": os.environ.get("PATH", ""), **(env or CLOSED)}, text=True, capture_output=True,
    )


def _lines(completed: subprocess.CompletedProcess[str]) -> dict[str, str]:
    out = {}
    for line in completed.stdout.splitlines():
        parts = line.split(":")
        if len(parts) >= 3:
            out[parts[1]] = parts[2]
    return out


@pytest.fixture(scope="module")
def reports(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    base = tmp_path_factory.mktemp("slo-verify")
    paths = {}
    for name, profile in (("small_a", "small"), ("small_b", "small"), ("default", "default")):
        (base / name).mkdir()
        paths[name] = base / name / "bench_report.json"
        completed = _bench("run", "--profile", profile, "--temperature", "warm", "--unit", UNIT, "--out", str(paths[name]))
        assert completed.returncode in (0, 1), completed.stderr
    paths["compared"] = base / "compared.json"
    completed = _bench("compare", "repeatability", "--first", str(paths["small_a"]), "--second", str(paths["small_b"]),
                       "--out", str(paths["compared"]))
    assert completed.returncode in (0, 1), completed.stderr
    return paths


def test_a_small_report_passes_with_budgets_and_comparisons_not_applicable(reports: dict[str, Path]) -> None:
    before = sorted(p.name for p in reports["small_a"].parent.iterdir())
    completed = _bench("verify", "--report", str(reports["small_a"]))
    assert completed.returncode == 0, completed.stdout
    items = _lines(completed)
    assert list(items) == ["budgets", "parity", "transport", "rails", "comparisons", "overall"]
    assert items["budgets"] == items["comparisons"] == "NOT_APPLICABLE"
    assert items["parity"] == items["transport"] == items["rails"] == items["overall"] == "PASS"
    assert completed.stdout.splitlines()[-1] == "SLO_VERIFY:PASS"
    assert sorted(p.name for p in reports["small_a"].parent.iterdir()) == before


def test_a_default_warm_report_has_its_budget_verified(reports: dict[str, Path]) -> None:
    value = json.loads(reports["default"].read_text(encoding="utf-8"))
    budget = value["entries"][0]["budget"]["result"]
    completed = _bench("verify", "--report", str(reports["default"]))
    assert _lines(completed)["budgets"] == budget
    assert completed.returncode == (0 if value["overall_result"] == "PASS" else 1)


def test_a_comparison_output_has_its_comparison_verified(reports: dict[str, Path]) -> None:
    value = json.loads(reports["compared"].read_text(encoding="utf-8"))
    completed = _bench("verify", "--report", str(reports["compared"]))
    assert _lines(completed)["comparisons"] == value["comparisons"][-1]["result"]
    assert completed.returncode == (0 if value["overall_result"] == "PASS" else 1)


def test_a_failed_transport_fails_and_an_edited_overall_result_is_inconsistent(reports: dict[str, Path], tmp_path: Path) -> None:
    value = json.loads(reports["small_a"].read_text(encoding="utf-8"))
    value["transport"]["result"] = "FAIL"
    edited = dict(value)
    value["overall_result"] = report.overall_result(value)
    failed = tmp_path / "failed.json"
    failed.write_text(json.dumps(value), encoding="utf-8")
    completed = _bench("verify", "--report", str(failed))
    items = _lines(completed)
    assert completed.returncode == 1 and items["transport"] == "FAIL" and items["overall"] == "FAIL"
    assert completed.stdout.splitlines()[-1] == "SLO_VERIFY:FAIL"
    edited["overall_result"] = "PASS"
    inconsistent = tmp_path / "inconsistent.json"
    inconsistent.write_text(json.dumps(edited), encoding="utf-8")
    completed = _bench("verify", "--report", str(inconsistent))
    assert completed.returncode == 1 and "SLO_VERIFY:overall:FAIL:overall_result_inconsistent" in completed.stdout


def test_anything_but_a_bench_report_is_refused(tmp_path: Path) -> None:
    for name, body in (("empty.json", "{}"), ("text.json", "not json"), ("missing.json", None)):
        path = tmp_path / name
        if body is not None:
            path.write_text(body, encoding="utf-8")
        completed = _bench("verify", "--report", str(path))
        assert completed.returncode == 5 and completed.stderr.strip() == "BENCH_VERIFY_INPUT_INVALID", name
        assert completed.stdout == ""


def test_open_rails_are_refused(reports: dict[str, Path]) -> None:
    completed = _bench("verify", "--report", str(reports["small_a"]), env={**CLOSED, "SAFE_MODE": "0", "ALLOW_NETWORK": "1"})
    assert completed.returncode == 5 and completed.stderr.strip() == "BENCH_ENV_PINS_MISMATCH"
