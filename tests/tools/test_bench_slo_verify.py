"""HDE-EPIC044 WU-PR-05: the slo_verify job's ``verify`` command (HDE Governance Appendix C.4).

The inputs are reports the harness actually writes and outputs the comparator
actually writes: short real runs of the Narrative Selection Router unit, which
carries a §6.2 budget on the ``default`` warm profile.  A failed report is the
real report with a failure value the writer emits and the overall result the
writer would recompute; an inconsistent one is a hand-edited report an operator
could pass with ``--report``.

HDE-EPIC044 WU-PR-14: ``verify`` prints the comparator's release performance
admission result as a seventh line before its last line; the six items, the last
line and the exit status are unchanged.  Its cases use constructed ``default``
comparator outputs built by the harness's own entry code and the comparator's own
functions (plan P-11), the inputs acceptance item 5 names.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tools.bench import compare, slo_verify, governance_table, harness, report, surfaces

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
    assert list(items) == ["budgets", "parity", "transport", "rails", "comparisons", "overall", "release_performance_admission"]
    assert items["budgets"] == items["comparisons"] == "NOT_APPLICABLE"
    assert items["release_performance_admission"] == "NOT_APPLICABLE"
    assert "SLO_VERIFY:release_performance_admission:NOT_APPLICABLE:no_comparison" in completed.stdout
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


# --- HDE-EPIC044 WU-PR-14: the release performance admission line ------------

ALL_PASS = {name: "PASS" for name in ("ab_ba_byte_identity", "two_run_byte_identity", "reader_cli_byte_identity",
                                      "canonical_serialization", "idempotence_preimage", "cli_no_network")}
SIX = ["budgets", "parity", "transport", "rails", "comparisons", "overall"]


def _entry(unit: str, temperature: str, value: int) -> dict:
    shape = governance_table.run_shape("default", temperature)
    cls = surfaces.unit_class(unit)
    entry = harness.EntryResult(unit, cls.kind, cls.check_name, shape, extra_checks=cls.extra_checks)
    entry.collected = shape.measured_total
    entry.processes = shape.processes
    entry.completed = True
    entry.samples_ns = [value] * shape.measured_total
    entry.parity_checks = {name: "PASS" for name in cls.extra_checks}
    return harness.entry_report(entry, parity_checks=ALL_PASS, transport_ok=True, no_io=True)


@pytest.fixture(scope="module")
def default_chain(reports: dict[str, Path]) -> dict:
    """A passing repeatability-then-regression output on constructed default reports."""

    base = json.loads(reports["small_a"].read_text(encoding="utf-8"))
    entries = [
        _entry(cls.name, temperature, 1_000_000 if temperature == "warm" else 100_000_000)
        for temperature in ("warm", "cold") for cls in surfaces.UNIT_CLASSES
    ]

    def make(commit: str | None = None) -> dict:
        value = copy.deepcopy(base)
        value["entries"] = copy.deepcopy(entries)
        if commit is not None:
            value["comparability"]["source"]["commit"] = commit
        value["overall_result"] = report.overall_result(value)
        return value

    rep = compare.comparison_report("repeatability", make(), make(), first_sha256="1" * 64, second_sha256="2" * 64)
    return compare.comparison_report("regression", make("c" * 40), rep, first_sha256="3" * 64, second_sha256="4" * 64)


def _verify(tmp_path: Path, value: dict) -> subprocess.CompletedProcess[str]:
    path = tmp_path / "output.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    return _bench("verify", "--report", str(path))


def test_the_admission_line_comes_before_the_last_line_on_a_passing_chain(default_chain: dict, tmp_path: Path) -> None:
    assert default_chain[compare.ADMISSION_FIELD]["result"] == "PASS"
    completed = _verify(tmp_path, default_chain)
    lines = completed.stdout.splitlines()
    assert lines[-2] == "SLO_VERIFY:release_performance_admission:PASS"
    assert lines[-1] == "SLO_VERIFY:PASS" and completed.returncode == 0
    assert list(_lines(completed))[:6] == SIX


def test_an_admission_fail_changes_neither_the_last_line_nor_the_exit_status(default_chain: dict, tmp_path: Path) -> None:
    key = "narrative_selection_router.default.cold"
    absent = copy.deepcopy(default_chain)
    absent["entries"] = [e for e in absent["entries"] if compare._key_text(compare._entry_key(e)) != key]
    absent["overall_result"] = report.overall_result(absent)
    absent[compare.ADMISSION_FIELD] = compare.release_performance_admission(absent)
    assert absent["overall_result"] == "PASS" and absent[compare.ADMISSION_FIELD]["result"] == "FAIL"
    completed = _verify(tmp_path, absent)
    items = _lines(completed)
    assert [items[name] for name in SIX] == ["PASS"] * 6
    assert f"SLO_VERIFY:release_performance_admission:FAIL:entry_absent:{key}" in completed.stdout
    assert completed.stdout.splitlines()[-1] == "SLO_VERIFY:PASS" and completed.returncode == 0


def test_an_edited_admission_block_is_inconsistent_without_changing_the_exit_status(default_chain: dict, tmp_path: Path) -> None:
    edited = copy.deepcopy(default_chain)
    edited[compare.ADMISSION_FIELD]["result"] = "FAIL"
    completed = _verify(tmp_path, edited)
    assert "SLO_VERIFY:release_performance_admission:FAIL:release_performance_admission_inconsistent" in completed.stdout
    assert completed.stdout.splitlines()[-1] == "SLO_VERIFY:PASS" and completed.returncode == 0
    failed = copy.deepcopy(default_chain)
    failed["transport"]["result"] = "FAIL"
    failed["overall_result"] = report.overall_result(failed)
    completed = _verify(tmp_path, failed)
    assert "SLO_VERIFY:release_performance_admission:FAIL:release_performance_admission_inconsistent" in completed.stdout
    assert completed.stdout.splitlines()[-1] == "SLO_VERIFY:FAIL" and completed.returncode == 1


def test_the_historical_embedded_declaration_still_checks_both_sides():
    value = json.loads(next((ROOT / "artifacts/bench").glob("bench_report_38745383*.json")).read_bytes())
    assert slo_verify.admission_item(value)[1:] == ("PASS", "declared_update=hde-crd-0006-release-2.0.4-stage-1")
    unnamed = copy.deepcopy(value)
    del unnamed[compare.ADMISSION_FIELD]["declared_updates"]
    assert slo_verify.admission_item(unnamed)[1] == "FAIL"
    fields = value["comparisons"][-1]["declared_update"]["fields"]
    next(iter(fields.values()))["baseline"]["observed"] = "2" * 64
    assert slo_verify.admission_item(value)[1] == "FAIL"


def test_archived_reports_are_bound_to_the_expected_path_even_for_repeated_ids(tmp_path):
    names = subprocess.check_output(["git", "ls-files", "*bench_report*.json"], cwd=ROOT, text=True).splitlines()
    historical = sorted(p for p in names if json.loads((ROOT / p).read_bytes())["schema_version"] == report.REPORT_SCHEMA)
    assert len(historical) >= 9
    copy_path = tmp_path / "bench_report.json"
    for i, name in enumerate(historical):
        original = (ROOT / name).read_bytes()
        copy_path.write_bytes(original)
        opts = ["verify", "--report", str(copy_path), "--stored-as", name]
        result = _bench(*opts)
        direct = _bench("verify", "--report", name)
        assert direct.returncode in (0, 1)
        assert (direct.returncode, direct.stdout, direct.stderr) == (result.returncode, result.stdout, result.stderr)
        for data in (original + b" ", (ROOT / historical[i - 1]).read_bytes()):
            copy_path.write_bytes(data)
            refused = _bench(*opts)
            assert refused.returncode == 5 and not refused.stdout
            assert refused.stderr == "BENCH_VERIFY_INPUT_INVALID\n"
