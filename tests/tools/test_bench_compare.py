"""HDE-EPIC044 WU-PR-04 criteria 3 and 4 and the business-case measure.

* Criterion 3: each practical-equivalence bound and the histogram distance is
  tested at, inside and outside its limit, for a percentage-governed and a
  floor-governed limit, warm and cold, in both modes; regression ignores
  improvement; a missing or mismatched comparability field is ``FAIL``.
* Criterion 4: the same two reports give the same output bytes; the output
  holds no probabilistic wording.
* The business-case measure (Plan v1.1 §7 WU-PR-04): a constructed report pair
  with a degradation of E-5's size returns ``FAIL``.

The base report is a real ``small`` run of this harness; the constructed
reports copy it and replace its single entry's statistics with ones built from
constructed integer samples.  Those constructed inputs are the means criterion
3 and the measure require (PR instruction reading R-4); they justify no other
requirement.
"""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tools.bench import compare, governance_table, harness, report, surfaces

ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN = re.compile(rb"statistically|significan|likely|probab|confidence|p-value", re.IGNORECASE)
ALL_PASS = {name: "PASS" for name in ("ab_ba_byte_identity", "two_run_byte_identity", "reader_cli_byte_identity",
                                      "canonical_serialization", "idempotence_preimage", "cli_no_network")}


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "1", "ALLOW_NETWORK": "0", "APP_ENV": "dev"})
    return env


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> dict:
    out = tmp_path_factory.mktemp("bench") / "bench_report.json"
    completed = subprocess.run(
        [sys.executable, "-m", "tools.bench", "run", "--profile", "small", "--temperature", "warm",
         "--unit", "presenter_emission", "--out", str(out)],
        cwd=ROOT, env=_env(), capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr
    value = json.loads(out.read_bytes())
    assert value["parity"]["result"] == "PASS" and value["transport"]["result"] == "PASS"
    return value


def _entry(unit: str, profile: str, temperature: str, samples: list[int]) -> dict:
    shape = governance_table.run_shape(profile, temperature)
    assert len(samples) == shape.measured_total
    cls = surfaces.unit_class(unit)
    entry = harness.EntryResult(unit, cls.kind, cls.check_name, shape, extra_checks=cls.extra_checks)
    entry.collected = shape.measured_total
    entry.processes = shape.processes
    entry.completed = True
    entry.samples_ns = list(samples)
    entry.parity_checks = {name: "PASS" for name in cls.extra_checks}
    return harness.entry_report(entry, parity_checks=ALL_PASS, transport_ok=True, no_io=True)


def _report(base: dict, *entries: dict, commit: str | None = None) -> dict:
    value = copy.deepcopy(base)
    value["entries"] = [copy.deepcopy(e) for e in entries]
    if commit is not None:
        value["comparability"]["source"]["commit"] = commit
    value["overall_result"] = report.overall_result(value)
    return value


def _cmp(mode: str, a: dict, b: dict) -> dict:
    return compare.compare(mode, a, b, first_sha256="a" * 64, second_sha256="b" * 64)


def _check(result: dict, measure: str) -> dict:
    (entry,) = result["entries"]
    return next(c for c in entry["checks"] if c["measure"] == measure)


def _constant(profile: str, temperature: str, value: int) -> list[int]:
    return [value] * governance_table.run_shape(profile, temperature).measured_total


# The two base values: 100 ms makes every warm and cold percentage govern except the
# cold p99 floor; 1 ms makes every floor govern.
CASES = [
    (temperature, bound.statistic, base_ns)
    for temperature in ("warm", "cold")
    for bound in governance_table.PRACTICAL_EQUIVALENCE[temperature]
    for base_ns in (100_000_000, 1_000_000)
]


@pytest.mark.parametrize("mode", compare.MODES)
@pytest.mark.parametrize("temperature, statistic, base_ns", CASES)
def test_each_bound_at_inside_and_outside_its_limit(base: dict, mode: str, temperature: str, statistic: str, base_ns: int) -> None:
    bound = next(b for b in governance_table.PRACTICAL_EQUIVALENCE[temperature] if b.statistic == statistic)
    from fractions import Fraction

    limit = max(Fraction(bound.percent) / 100 * base_ns, Fraction(bound.floor_ms) * 1_000_000)
    assert limit.denominator == 1
    a = _report(base, _entry("compat_engine_core", "small", temperature, _constant("small", temperature, base_ns)))
    for offset, expected in ((int(limit), "PASS"), (int(limit) - 1, "PASS"), (int(limit) + 1, "FAIL")):
        b = _report(base, _entry("compat_engine_core", "small", temperature, _constant("small", temperature, base_ns + offset)))
        check = _check(_cmp(mode, a, b), statistic)
        assert check["delta_ns"] == offset
        assert check["limit_ns"] == str(int(limit))
        assert check["result"] == expected, (mode, temperature, statistic, base_ns, offset)


@pytest.mark.parametrize("mode", compare.MODES)
@pytest.mark.parametrize("temperature, at_counts", [("warm", 50), ("cold", 2)])
def test_histogram_distance_at_inside_and_outside_its_limit(base: dict, mode: str, temperature: str, at_counts: int) -> None:
    """Warm limit 1/20 over 1,000 samples (50 counts); cold limit 1/10 over 20 samples (2 counts)."""

    n = governance_table.run_shape("small", temperature).measured_total
    a = _report(base, _entry("compat_engine_core", "small", temperature, [1_000_000] * n))  # all <= 1 ms
    for moved, expected in ((at_counts, "PASS"), (at_counts - 1, "PASS"), (at_counts + 1, "FAIL")):
        samples = [1_000_000] * (n - moved) + [1_500_000] * moved  # moved samples cross the 1 ms edge
        b = _report(base, _entry("compat_engine_core", "small", temperature, sorted(samples)))
        check = _check(_cmp(mode, a, b), "histogram_distance")
        assert check["limit"] == governance_table.HISTOGRAM_DISTANCE_LIMIT[temperature].replace("0.05", "1/20").replace("0.10", "1/10")
        assert check["result"] == expected, (mode, temperature, moved)


def test_regression_ignores_improvement_and_repeatability_does_not(base: dict) -> None:
    baseline = _report(base, _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 20_000_000)))
    faster = _report(base, _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 4_000_000)))
    regression = _cmp("regression", baseline, faster)
    assert regression["result"] == "PASS"
    assert _check(regression, "histogram_distance")["value"] == "0/1"
    assert all(c["delta_ns"] < 0 for c in regression["entries"][0]["checks"] if "delta_ns" in c)
    assert _cmp("repeatability", baseline, faster)["result"] == "FAIL"


def test_repeatability_is_symmetric(base: dict) -> None:
    for x, y in ((10_000_000, 10_400_000), (10_000_000, 10_600_000), (3_000_000, 3_900_000)):
        a = _report(base, _entry("compat_engine_core", "small", "warm", _constant("small", "warm", x)))
        b = _report(base, _entry("compat_engine_core", "small", "warm", _constant("small", "warm", y)))
        forward = [c["result"] for c in _cmp("repeatability", a, b)["entries"][0]["checks"]]
        backward = [c["result"] for c in _cmp("repeatability", b, a)["entries"][0]["checks"]]
        assert forward == backward


@pytest.mark.parametrize("field", compare.comparability_fields())
def test_a_missing_or_mismatched_comparability_field_is_fail(base: dict, field: str) -> None:
    entry = _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 10_000_000))
    a = _report(base, entry)
    missing = copy.deepcopy(a)
    node = missing["comparability"]
    parts = field.split(".")
    for part in parts[:-1]:
        node = node[part]
    original = node.pop(parts[-1])
    for mode in compare.MODES:
        result = _cmp(mode, a, missing)
        if field in compare.IDENTITY_FIELDS and mode == "regression":
            assert f"missing:{field}" not in result["comparability"]["failures"]
            continue
        assert result["result"] == "FAIL"
        assert f"missing:{field}" in result["comparability"]["failures"]
    changed = copy.deepcopy(a)
    node = changed["comparability"]
    for part in parts[:-1]:
        node = node[part]
    node[parts[-1]] = ["changed"] if isinstance(original, list) else "changed"
    repeatability = _cmp("repeatability", a, changed)
    assert repeatability["result"] == "FAIL" and f"mismatch:{field}" in repeatability["comparability"]["failures"]
    regression = _cmp("regression", a, changed)
    if field in compare.IDENTITY_FIELDS:
        assert regression["result"] == "PASS"  # recorded, not compared: it identifies the two releases
    else:
        assert regression["result"] == "FAIL" and f"mismatch:{field}" in regression["comparability"]["failures"]


def test_entry_missing_run_shape_mismatch_and_correctness_fail(base: dict) -> None:
    core = _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 10_000_000))
    presenter = _entry("presenter_emission", "small", "warm", _constant("small", "warm", 80_000))
    both = _report(base, core, presenter)
    one = _report(base, core)
    result = _cmp("repeatability", both, one)
    assert result["result"] == "FAIL"
    assert "entry_missing:presenter_emission.small.warm" in result["comparability"]["failures"]
    shifted = copy.deepcopy(one)
    shifted["entries"][0]["concurrency"] = 99
    entry = _cmp("repeatability", one, shifted)["entries"][0]
    assert entry["result"] == "FAIL" and "mismatch:concurrency" in entry["reasons"] and entry["checks"] == []
    failed = copy.deepcopy(one)
    failed["entries"][0]["result"] = "FAIL"
    del failed["entries"][0]["statistics"]
    entry = _cmp("regression", one, failed)["entries"][0]
    assert entry["result"] == "FAIL" and entry["reasons"] == ["correctness"] and entry["checks"] == []
    broken = copy.deepcopy(one)
    broken["parity"]["result"] = "FAIL"
    result = _cmp("repeatability", one, broken)
    assert result["result"] == "FAIL" and "correctness" in result["comparability"]["failures"] and result["entries"] == []


def _write(path: Path, value: dict) -> Path:
    from engine.serializer import canon

    path.write_bytes(canon.sercanon(value))
    return path


def _run_compare(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "tools.bench", "compare", *args], cwd=ROOT, env=_env(), capture_output=True)


def test_the_same_two_reports_give_the_same_output_bytes_and_no_probabilistic_wording(base: dict, tmp_path: Path) -> None:
    a = _write(tmp_path / "a.json", _report(base, _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 10_000_000))))
    b = _write(tmp_path / "b.json", _report(base, _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 10_300_000))))
    outputs = []
    for directory in ("one", "two"):
        where = tmp_path / directory
        where.mkdir()
        a2, b2 = where / "first.json", where / "second.json"
        a2.write_bytes(a.read_bytes())
        b2.write_bytes(b.read_bytes())
        out = where / "out.json"
        completed = _run_compare("repeatability", "--first", str(a2), "--second", str(b2), "--out", str(out))
        assert completed.returncode in (0, 1), completed.stderr
        outputs.append(out.read_bytes())
    assert outputs[0] == outputs[1]
    assert FORBIDDEN.search(outputs[0]) is None
    value = json.loads(outputs[0])
    assert value["comparisons"][-1]["inputs"]["first"]["report_sha256"] != value["comparisons"][-1]["inputs"]["second"]["report_sha256"]
    assert str(tmp_path).encode() not in outputs[0]


def test_inputs_that_are_not_reports_are_refused(base: dict, tmp_path: Path) -> None:
    good = _write(tmp_path / "good.json", _report(base, _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 10_000_000))))
    old = copy.deepcopy(json.loads(good.read_bytes()))
    old["schema_version"] = "hde_bench_report.v1"
    cases = {
        "text.json": b"not json\n",
        "array.json": b"[1]\n",
        "duplicate.json": b'{"schema_version":"hde_bench_report.v2","schema_version":"x"}\n',
        "v1.json": json.dumps(old).encode(),
    }
    for name, data in cases.items():
        bad = tmp_path / name
        bad.write_bytes(data)
        out = tmp_path / f"out_{name}"
        completed = _run_compare("regression", "--baseline", str(bad), "--candidate", str(good), "--out", str(out))
        assert completed.returncode == 5, name
        assert completed.stderr.strip() == b"BENCH_COMPARE_INPUT_INVALID"
        assert not out.exists()
    completed = _run_compare("regression", "--baseline", str(good), "--candidate", str(good), "--out", "tools/bench/compare_out.json")
    assert completed.returncode == 5 and completed.stderr.strip() == b"BENCH_OUTPUT_PATH_IN_REPOSITORY"
    assert not (ROOT / "tools" / "bench" / "compare_out.json").exists()


def e5_pair(directory: Path, base: dict, added_ns: int) -> tuple[Path, Path]:
    """Baseline about 7 ms per call (E-5's pre-regression cost); candidate degraded by ``added_ns``."""

    samples = [7_000_000 + (i % 1000) * 1_000 for i in range(governance_table.run_shape("default", "warm").measured_total)]
    baseline = _report(base, _entry("compat_engine_core", "default", "warm", samples))
    candidate = _report(base, _entry("compat_engine_core", "default", "warm", [s + added_ns for s in samples]), commit="c" * 40)
    return _write(directory / "baseline.json", baseline), _write(directory / "candidate.json", candidate)


@pytest.mark.parametrize("added_ns", [110_000_000, 160_000_000])  # E-5: about 110 to 160 ms per call
def test_business_case_e5_degradation_fails_regression(base: dict, tmp_path: Path, added_ns: int) -> None:
    baseline, candidate = e5_pair(tmp_path, base, added_ns)
    out = tmp_path / "comparison.json"
    completed = _run_compare("regression", "--baseline", str(baseline), "--candidate", str(candidate), "--out", str(out))
    assert completed.returncode == 1, completed.stderr
    assert completed.stdout.strip() == b"BENCH_COMPARE:regression:FAIL"
    value = json.loads(out.read_bytes())
    comparison = value["comparisons"][-1]
    assert comparison["result"] == "FAIL" and comparison["comparability"]["failures"] == []
    (entry,) = comparison["entries"]
    checks = {c["measure"]: c for c in entry["checks"]}
    for name in ("p50", "p95", "p99"):
        assert checks[name]["result"] == "FAIL" and checks[name]["delta_ns"] == added_ns
    assert checks["histogram_distance"]["value"] == "1/1" and checks["histogram_distance"]["result"] == "FAIL"
    budget = json.loads(candidate.read_bytes())["entries"][0]["budget"]
    assert budget["p95"]["result"] == "FAIL" and budget["result"] == "FAIL"
    assert value["overall_result"] == "FAIL"
