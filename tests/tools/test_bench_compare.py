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

HDE-EPIC044 WU-PR-14 (rule R3 of HDE Build Notes addendum 2.8 and the release
performance admission result) adds acceptance items 1, 2, 4 and 5 below the
WU-PR-04 tests; item 3 is in test_bench_governance_table.py.

HDE-CRD-0006 WU-PR-03 adds the declared updates at the end: the tracked
declaration, its reader, and what a regression comparison accepts and still
refuses under one.
"""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from tools.bench import compare, declared_updates, governance_table, harness, report, stats, surfaces
from tools.bench.corpus import BenchRefusal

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
@pytest.mark.parametrize("temperature, at_counts, excluded", [
    ("warm", 50, ["1"]),
    ("cold", 2, ["0.25", "0.5", "1", "2", "5"]),
])
def test_histogram_distance_at_inside_and_outside_its_limit(
    base: dict, mode: str, temperature: str, at_counts: int, excluded: list[str]
) -> None:
    """Warm limit 1/20 over 1,000 samples (50 counts); cold limit 1/10 over 20 samples (2 counts).

    HDE-EPIC044 WU-PR-14 (plan P-7): under rule R3 the 1 ms edge lies inside both
    warm bands and the 0.25 to 5 ms edges inside both cold bands, so the moved
    samples go to 15 ms and cross the 2, 5 and 10 ms edges, outside both warm
    bands, and the 10 ms edge, outside both cold bands.
    """

    n = governance_table.run_shape("small", temperature).measured_total
    a = _report(base, _entry("compat_engine_core", "small", temperature, [1_000_000] * n))  # all <= 1 ms
    for moved, expected in ((at_counts, "PASS"), (at_counts - 1, "PASS"), (at_counts + 1, "FAIL")):
        samples = [1_000_000] * (n - moved) + [15_000_000] * moved  # moved samples cross edges outside both bands
        b = _report(base, _entry("compat_engine_core", "small", temperature, sorted(samples)))
        check = _check(_cmp(mode, a, b), "histogram_distance")
        assert check["limit"] == governance_table.HISTOGRAM_DISTANCE_LIMIT[temperature].replace("0.05", "1/20").replace("0.10", "1/10")
        assert check["value"] == stats.fraction_text(Fraction(moved, n))
        assert check["excluded_edges_ms"] == excluded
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
    assert result["comparability"]["failures"] == ["entry_missing:presenter_emission.small.warm"]
    failed_presenter = copy.deepcopy(presenter)
    failed_presenter["result"] = "FAIL"
    result = _cmp("regression", one, _report(base, core, failed_presenter))
    assert result["comparability"]["failures"] == [
        "entry_missing:presenter_emission.small.warm", "entry_correctness:presenter_emission.small.warm"]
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


# ---------------------------------------------------------------------------
# HDE-EPIC044 WU-PR-14: rule R3 (HDE Build Notes addendum 2.8 R-1) and the release
# performance admission result (R-3).  Plan:
# docs/ephemeral/HDE-EPIC044-WU-PR-14-pr-implementation-plan-v1.0.md in
# amthorn78/glow-docs.  The statistics objects below hold only what the distance
# check reads; the constructed reports are the inputs acceptance items 1, 4 and 5
# name, and justify no other requirement.
# ---------------------------------------------------------------------------

EDGE_NS = dict(zip(stats.EDGES_MS, stats.EDGES_NS, strict=True))


def _stat(p50_ns: int, cumulative: list[int] | None = None, n: int = 1) -> dict:
    counts = cumulative if cumulative is not None else [0] * len(stats.EDGES_NS)
    return {"histogram": {"cumulative_counts": counts, "sample_count": n}, "percentiles": {"p50": {"ns": p50_ns}}}


def _excluded(mode: str, temperature: str, p50_a: int, p50_b: int) -> list[str]:
    limit = governance_table.HISTOGRAM_DISTANCE_LIMIT[temperature]
    return compare._distance_check(mode, temperature, _stat(p50_a), _stat(p50_b), limit)["excluded_edges_ms"]


# (temperature, edge, p50 at the band limit or None, p50 one nanosecond inside, p50 one nanosecond outside).
# Floor-governed bands are whole nanoseconds, so an edge sits exactly at the limit; a
# percentage-governed band is fractional, so its two cases are the integer p50s on
# either side of the exact limit.
BAND_CASES = [
    ("warm", "1", 750_000, 750_001, 749_999),            # band 0.25 ms, edge above the p50
    ("warm", "0.5", 750_000, 749_999, 750_001),          # band 0.25 ms, edge below the p50
    ("cold", "10", 5_000_000, 5_000_001, 4_999_999),     # band 5 ms
    ("warm", "100", None, 105_263_157, 105_263_158),     # band 5% of p50; limit at 2e9/19 ns
    ("cold", "300", None, 333_333_333, 333_333_334),     # band 10% of p50; limit at 1e10/3 ns
]
FAR = 5_000_000_000  # a p50 whose band reaches none of the edges above


@pytest.mark.parametrize("mode", compare.MODES)
@pytest.mark.parametrize("temperature, edge, at_limit, inside, outside", BAND_CASES)
def test_r3_band_at_inside_and_outside_its_limit_on_either_report(
    mode: str, temperature: str, edge: str, at_limit: int | None, inside: int, outside: int
) -> None:
    for p50, expected in ((at_limit, True), (inside, True), (outside, False)):
        if p50 is None:
            continue
        assert (edge in _excluded(mode, temperature, p50, FAR)) is expected, (p50, "A")
        assert (edge in _excluded(mode, temperature, FAR, p50)) is expected, (p50, "B")


@pytest.mark.parametrize("mode", compare.MODES)
def test_r3_band_uses_each_reports_own_p50_and_covers_two_edges(mode: str) -> None:
    # Warm: B's own band (5% of 9.6 ms = 0.48 ms) reaches the 10 ms edge; a band from the
    # smaller p50 (0.25 ms floor) would not.
    assert _excluded(mode, "warm", 1_000_000, 9_600_000) == ["1", "10"]
    # Cold: B's own band (10% of 100 ms = 10 ms) reaches the 100 ms edge; the 5 ms floor would not.
    assert "100" in _excluded(mode, "cold", 5_000_000, 100_000_000)
    assert "100" not in _excluded(mode, "cold", 5_000_000, 5_000_000)
    # One band covering two edges: p50 0.75 ms lies 0.25 ms from both 0.5 ms and 1 ms.
    assert _excluded(mode, "warm", 750_000, FAR) == ["0.5", "1", "5000"]


@pytest.mark.parametrize("mode", compare.MODES)
def test_r3_no_remaining_edge_gives_zero(mode: str) -> None:
    """Acceptance item 1's case "with no edge remaining, D = 0".

    No real report pair reaches it: a band reaching the 0.25 ms edge reaches no edge
    above 10.25 ms, and the other band spans a ratio under 1.23 (plan P-2).  The
    clause is reached here only through the reducer the check uses.
    """

    fa = [Fraction(1)] * len(stats.EDGES_NS)
    fb = [Fraction(0)] * len(stats.EDGES_NS)
    assert compare._distance(mode, fa, fb, []) == 0
    assert compare._distance(mode, fa, fb, [0]) == 1


def _upto(counts: list[int], n: int) -> list[int]:
    return counts + [n] * (len(stats.EDGES_NS) - len(counts))


# Run 47847742947 (delta 01 RL-7.1, acceptance item 2): N, cumulative counts at the
# sixteen edges and p50 in nanoseconds, per report.
RECORDED = {
    "router_default_warm": (
        "warm", 5000,
        _upto([2252, 4778, 4786, 4787, 4789, 4953, 4972, 4987, 4993], 5000),
        _upto([1263, 4824, 4855, 4857, 4859, 4964, 4989, 4994, 4997], 5000),
        251_453, 261_056, "7/500", "PASS", ["0.25", "0.5"], "989/5000",
    ),
    "router_default_cold": (
        "cold", 50, _upto([0] * 10 + [49], 50), _upto([0] * 10 + [45], 50),
        268_162_224, 287_830_948, "0/1", "PASS", ["300"], "2/25",
    ),
    "core_long_warm": (
        "warm", 20000, _upto([0] * 6 + [4, 2988, 19254], 20000), _upto([0] * 6 + [6, 4976, 19832], 20000),
        65_761_004, 59_229_661, "497/5000", "FAIL", [], "497/5000",
    ),
}


@pytest.mark.parametrize("case", sorted(RECORDED))
def test_r3_recorded_cases_of_run_47847742947(case: str) -> None:
    temperature, n, a, b, p50_a, p50_b, value, result, excluded, every_edge = RECORDED[case]
    check = compare._distance_check(
        "repeatability", temperature, _stat(p50_a, a, n), _stat(p50_b, b, n),
        governance_table.HISTOGRAM_DISTANCE_LIMIT[temperature],
    )
    assert (check["value"], check["result"], check["excluded_edges_ms"]) == (value, result, excluded)
    assert (check["first_p50_ns"], check["second_p50_ns"]) == (p50_a, p50_b)
    over_every_edge = max(abs(Fraction(x, n) - Fraction(y, n)) for x, y in zip(a, b, strict=True))
    assert stats.fraction_text(over_every_edge) == every_edge
    assert Fraction(check["value"]) <= over_every_edge
    if case == "router_default_cold":
        edge = EDGE_NS["300"]
        assert abs(edge - p50_a) > Fraction(check["first_band_ns"])  # the first report's band keeps it
        assert abs(edge - p50_b) <= Fraction(check["second_band_ns"])  # the second's alone excludes it
        assert (check["first_band_ns"], check["second_band_ns"]) == ("26816222.4", "28783094.8")


@pytest.mark.parametrize("mode, roles", [("repeatability", ("first", "second")), ("regression", ("baseline", "candidate"))])
def test_r3_check_records_both_p50s_band_limits_and_excluded_edges(base: dict, mode: str, roles: tuple[str, str]) -> None:
    a = _report(base, _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 10_000_000)))
    b = _report(base, _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 10_300_000)))
    check = _check(_cmp(mode, a, b), "histogram_distance")
    assert set(check) == {
        f"{roles[0]}_p50_ns", f"{roles[1]}_p50_ns", f"{roles[0]}_band_ns", f"{roles[1]}_band_ns",
        "excluded_edges_ms", "limit", "measure", "result", "value",
    }
    assert (check[f"{roles[0]}_p50_ns"], check[f"{roles[0]}_band_ns"]) == (10_000_000, "500000")
    assert (check[f"{roles[1]}_p50_ns"], check[f"{roles[1]}_band_ns"]) == (10_300_000, "515000")
    assert check["excluded_edges_ms"] == ["10"]
    assert (check["value"], check["result"]) == ("0/1", "PASS")


def test_r3_output_bytes_are_identical_and_hold_no_probabilistic_wording(base: dict, tmp_path: Path) -> None:
    a = _write(tmp_path / "a.json", _report(base, _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 251_453))))
    b = _write(tmp_path / "b.json", _report(base, _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 261_056))))
    outputs = []
    for name in ("one.json", "two.json"):
        out = tmp_path / name
        completed = _run_compare("regression", "--baseline", str(a), "--candidate", str(b), "--out", str(out))
        assert completed.returncode in (0, 1), completed.stderr
        outputs.append(out.read_bytes())
    assert outputs[0] == outputs[1]
    assert FORBIDDEN.search(outputs[0]) is None
    value = json.loads(outputs[0])
    assert value["comparisons"][-1]["entries"][0]["checks"][-1]["excluded_edges_ms"] == ["0.25", "0.5"]
    assert value[compare.ADMISSION_FIELD]["statement"] == compare.ADMISSION_STATEMENT
    assert FORBIDDEN.search(compare.ADMISSION_STATEMENT.encode()) is None
    assert "HDE Build Notes addendum 2.8" in compare.ADMISSION_STATEMENT


# --- Release performance admission (acceptance item 5) -----------------------

GOVERNED = [cls.name for cls in surfaces.UNIT_CLASSES if cls.kind == "governed_surface"]
MICRO = [cls.name for cls in surfaces.UNIT_CLASSES if cls.kind == "microbenchmark"]
KEYS = compare.release_comparator_keys()
WARM_NS, COLD_NS = 1_000_000, 100_000_000
N_WARM = governance_table.run_shape("default", "warm").measured_total
N_COLD = governance_table.run_shape("default", "cold").measured_total
# A histogram-distance failure with every percentile bound passing (plan P-11): the moved
# samples cross an edge outside both p50 bands (2 ms warm, 200 ms cold), D = 1/5.
DISTANCE_PAIR = {
    "warm": ([1_000_000] * 4000 + [1_990_000] * 1000, [1_000_000] * 4000 + [2_010_000] * 1000),
    "cold": ([100_000_000] * 40 + [190_000_000] * 10, [100_000_000] * 40 + [210_000_000] * 10),
}


def _samples(temperature: str, value: int) -> list[int]:
    return [value] * (N_WARM if temperature == "warm" else N_COLD)


@pytest.fixture(scope="module")
def default_entries() -> dict[str, dict]:
    out = {}
    for temperature, value in (("warm", WARM_NS), ("cold", COLD_NS)):
        for unit in GOVERNED + MICRO:
            out[f"{unit}.default.{temperature}"] = _entry(unit, "default", temperature, _samples(temperature, value))
    return out


def _default(base: dict, entries: dict[str, dict], replace: dict[str, dict | None] | None = None, *, commit: str | None = None) -> dict:
    chosen = dict(entries)
    chosen.update(replace or {})
    return _report(base, *[entry for entry in chosen.values() if entry is not None], commit=commit)


def _key_entry(key: str, samples: list[int]) -> dict:
    unit, profile, temperature = key.split(".")
    return _entry(unit, profile, temperature, samples)


def _chain(first: dict, second: dict, baseline: dict | None) -> dict:
    rep = compare.comparison_report("repeatability", first, second, first_sha256="1" * 64, second_sha256="2" * 64)
    if baseline is None:
        return rep
    return compare.comparison_report("regression", baseline, rep, first_sha256="3" * 64, second_sha256="4" * 64)


def _admission(output: dict) -> dict:
    block = output[compare.ADMISSION_FIELD]
    assert block == compare.release_performance_admission(output)
    assert block["entries"] == KEYS and block["statement"] == compare.ADMISSION_STATEMENT
    return block


def test_release_comparator_entries_are_the_governed_surfaces_at_default_warm_and_cold() -> None:
    assert KEYS == [f"{unit}.default.{t}" for t in ("warm", "cold") for unit in GOVERNED]
    assert len(KEYS) == 8 and len(GOVERNED) == 4


def test_admission_passes_on_a_passing_chain_and_reads_no_microbenchmark_latency(base: dict, default_entries: dict) -> None:
    first = _default(base, default_entries)
    output = _chain(first, _default(base, default_entries), _default(base, default_entries, commit="c" * 40))
    assert [c["mode"] for c in output["comparisons"]] == ["repeatability", "regression"]
    assert (_admission(output)["result"], _admission(output)["reasons"], output["overall_result"]) == ("PASS", [], "PASS")
    for micro in MICRO:
        key = f"{micro}.default.warm"
        second = _default(base, default_entries, {key: _key_entry(key, _samples("warm", 2 * WARM_NS))})
        output = _chain(first, second, _default(base, default_entries, commit="c" * 40))
        assert output["comparisons"][0]["result"] == "FAIL" and output["overall_result"] == "FAIL"
        assert _admission(output)["result"] == "PASS", key


def _failing_reports(base: dict, entries: dict, key: str, kind: str, mode: str) -> tuple[dict, dict, dict]:
    temperature = key.split(".")[2]
    shifted = 2 * WARM_NS if temperature == "warm" else 120_000_000
    if kind == "p50":
        bad = _key_entry(key, _samples(temperature, shifted))
        good = entries[key]
    elif kind == "histogram_distance":
        good, bad = (_key_entry(key, samples) for samples in DISTANCE_PAIR[temperature])
    else:  # sample posture: a run-shape field differs between the two reports
        good = entries[key]
        bad = copy.deepcopy(good)
        bad["concurrency"] = good["concurrency"] + 1
    if mode == "repeatability":
        return (_default(base, entries, {key: good}), _default(base, entries, {key: bad}),
                _default(base, entries, {key: good}, commit="c" * 40))
    return (_default(base, entries, {key: bad}), _default(base, entries, {key: bad}),
            _default(base, entries, {key: good}, commit="c" * 40))


@pytest.mark.parametrize("mode", compare.MODES)
@pytest.mark.parametrize("kind", ["p50", "histogram_distance", "sample_posture"])
@pytest.mark.parametrize("key", KEYS)
def test_admission_fails_when_a_release_comparator_entry_fails_in_either_comparison(
    base: dict, default_entries: dict, key: str, kind: str, mode: str
) -> None:
    output = _chain(*_failing_reports(base, default_entries, key, kind, mode))
    block = _admission(output)
    token = f"sample_posture:{mode}:{key}" if kind == "sample_posture" else f"bound:{kind}:{mode}:{key}"
    assert block["result"] == "FAIL" and token in block["reasons"], block["reasons"]
    if kind == "histogram_distance":
        checks = next(e for c in output["comparisons"] if c["mode"] == mode for e in c["entries"]
                      if compare._key_text(compare._entry_key(e)) == key)["checks"]
        assert [c["result"] for c in checks] == ["PASS", "PASS", "PASS", "FAIL"]


@pytest.mark.parametrize("key", [k for k in KEYS if k.endswith(".warm")])
def test_admission_fails_on_a_default_warm_budget(base: dict, default_entries: dict, key: str) -> None:
    unit = key.split(".")[0]
    over = int(stats.ms_to_ns(governance_table.release_budget(unit).p95_ms)) + 5_000_000
    entry = _key_entry(key, _samples("warm", over))
    assert entry["budget"]["result"] == "FAIL"
    reports = [_default(base, default_entries, {key: entry}, commit=c) for c in (None, None, "c" * 40)]
    output = _chain(*reports)
    block = _admission(output)
    assert block["result"] == "FAIL" and block["reasons"] == [f"budget:{key}"]


@pytest.mark.parametrize("micro", MICRO)
def test_admission_fails_on_a_correctness_failure_in_any_entry_microbenchmarks_included(
    base: dict, default_entries: dict, micro: str
) -> None:
    key = f"{micro}.default.cold"
    failed = copy.deepcopy(default_entries[key])
    failed["result"] = "FAIL"
    del failed["statistics"]
    good = _default(base, default_entries)
    baseline = _default(base, default_entries, commit="c" * 40)
    in_compared = _admission(_chain(good, _default(base, default_entries, {key: failed}), baseline))
    assert in_compared["result"] == "FAIL" and in_compared["reasons"] == [f"entry_correctness:repeatability:{key}"]
    in_own = _admission(_chain(_default(base, default_entries, {key: failed}), good, baseline))
    assert in_own["result"] == "FAIL"
    assert {f"entry_correctness:{key}", f"entry_correctness:repeatability:{key}"} <= set(in_own["reasons"])


@pytest.mark.parametrize("micro", MICRO)
def test_admission_fails_on_a_correctness_failure_in_an_entry_only_one_compared_report_holds(
    base: dict, default_entries: dict, micro: str
) -> None:
    # Reports of different --unit selections: the entry is in one report of a comparison only.
    key = f"{micro}.default.cold"
    failed = copy.deepcopy(default_entries[key])
    failed["result"] = "FAIL"
    del failed["statistics"]
    without = _default(base, default_entries, {key: None})
    in_baseline = _chain(without, _default(base, default_entries, {key: None}),
                         _default(base, default_entries, {key: failed}, commit="c" * 40))
    regression = in_baseline["comparisons"][1]
    assert {f"entry_missing:{key}", f"entry_correctness:{key}"} <= set(regression["comparability"]["failures"])
    assert regression["result"] == "FAIL"
    block = _admission(in_baseline)
    assert block["result"] == "FAIL" and block["reasons"] == [f"entry_correctness:regression:{key}"]
    in_second = _admission(_chain(without, _default(base, default_entries, {key: failed}),
                                  _default(base, default_entries, {key: None}, commit="c" * 40)))
    assert in_second["result"] == "FAIL" and in_second["reasons"] == [f"entry_correctness:repeatability:{key}"]
    # A passing one-sided entry fails its comparison (entry_missing) and is no admission condition.
    passing = _chain(without, _default(base, default_entries),
                     _default(base, default_entries, {key: None}, commit="c" * 40))
    assert f"entry_correctness:{key}" not in passing["comparisons"][0]["comparability"]["failures"]
    assert passing["overall_result"] == "FAIL" and _admission(passing)["result"] == "PASS"


def test_admission_fails_on_comparability_parity_transport_and_rails(base: dict, default_entries: dict) -> None:
    good = _default(base, default_entries)
    baseline = _default(base, default_entries, commit="c" * 40)
    mismatched = copy.deepcopy(good)
    mismatched["comparability"]["python"]["version"] = "changed"
    assert "comparability:repeatability" in _admission(_chain(good, mismatched, baseline))["reasons"]
    for block_name in ("parity", "transport"):
        broken = copy.deepcopy(good)
        broken[block_name]["result"] = "FAIL"
        own = _admission(_chain(broken, good, baseline))
        assert own["result"] == "FAIL" and {block_name, "run_correctness:repeatability"} <= set(own["reasons"])
        other = _admission(_chain(good, broken, baseline))
        assert other["result"] == "FAIL" and other["reasons"] == ["run_correctness:repeatability"]
    attempted = copy.deepcopy(good)
    attempted["provenance"]["parent_guard_attempts"] = 1
    rails = _admission(_chain(attempted, good, baseline))
    assert rails["result"] == "FAIL" and rails["reasons"] == ["rails"]


def test_admission_fails_when_a_release_comparator_entry_is_absent(base: dict, default_entries: dict) -> None:
    key = "narrative_selection_router.default.cold"
    good = _default(base, default_entries)
    without = _default(base, default_entries, {key: None})
    baseline = _default(base, default_entries, commit="c" * 40)
    from_compared = _admission(_chain(good, without, baseline))
    assert from_compared["result"] == "FAIL" and f"entry_not_compared:repeatability:{key}" in from_compared["reasons"]
    everywhere = _chain(without, _default(base, default_entries, {key: None}),
                        _default(base, default_entries, {key: None}, commit="c" * 40))
    block = _admission(everywhere)
    assert block["result"] == "FAIL" and f"entry_absent:{key}" in block["reasons"]
    assert everywhere["overall_result"] == "PASS"  # admission is not overall_result


def test_admission_is_not_applicable_without_a_regression_comparison_or_off_the_default_profile(
    base: dict, default_entries: dict
) -> None:
    repeatability_only = _chain(_default(base, default_entries), _default(base, default_entries), None)
    block = _admission(repeatability_only)
    assert (block["result"], block["reasons"]) == ("NOT_APPLICABLE", ["no_regression_comparison"])
    for profile in ("small", "long"):
        entries = {f"{u}.{profile}.cold": _entry(u, profile, "cold", _constant(profile, "cold", COLD_NS)) for u in GOVERNED}
        reports = [_report(base, *entries.values(), commit=c) for c in (None, None, "c" * 40)]
        block = _admission(_chain(*reports))
        assert (block["result"], block["reasons"]) == ("NOT_APPLICABLE", ["profile_not_default"]), profile
    mixed = _default(base, default_entries)
    mixed["entries"].append(_entry("compat_engine_core", "small", "cold", _constant("small", "cold", COLD_NS)))
    block = _admission(_chain(mixed, _default(base, default_entries), _default(base, default_entries, commit="c" * 40)))
    assert (block["result"], block["reasons"]) == ("NOT_APPLICABLE", ["profile_not_default"])


def test_result_words_are_pass_fail_and_not_applicable_for_admission_only(base: dict, default_entries: dict) -> None:
    key = KEYS[0]
    outputs = [
        _chain(_default(base, default_entries), _default(base, default_entries), _default(base, default_entries, commit="c" * 40)),
        _chain(*_failing_reports(base, default_entries, key, "p50", "regression")),
        _chain(_default(base, default_entries), _default(base, default_entries), None),
    ]
    seen = set()
    for output in outputs:
        for comparison in output["comparisons"]:
            words = [comparison["result"]] + [e["result"] for e in comparison["entries"]]
            words += [c["result"] for e in comparison["entries"] for c in e["checks"]]
            assert set(words) <= {"PASS", "FAIL"}
        seen.add(output[compare.ADMISSION_FIELD]["result"])
    assert seen == {"PASS", "FAIL", "NOT_APPLICABLE"}


# --- Declared updates (HDE-CRD-0006 WU-PR-03) ---------------------------------

LOCK, PYTHON = "dependency_lock_sha256", "python.version"
STAGE_1 = declared_updates.load("hde-crd-0006-release-2.0.4-stage-1")
STAGE_2 = declared_updates.load("hde-crd-0006-release-2.0.4-stage-2-cold-starts")
#: Invented values: a later declaration of both fields is data only.
BOTH = declared_updates.Declaration(
    "both-fields", "an invented authority", f"ghcr.io/amthorn78/glow-hdengine-v2@sha256:{'5' * 64}",
    {LOCK: ("1" * 64, "2" * 64), PYTHON: ("3.12.16", "3.14.11")},
)


def _set(value: dict, path: str, new: object) -> None:
    *parents, last = path.split(".")
    for part in parents:
        value = value.setdefault(part, {})
    if new is None:
        value.pop(last, None)
    else:
        value[last] = new


def _held(value: dict, declared: declared_updates.Declaration, side: int, changes: dict[str, object] | None = None) -> dict:
    """A copy of a report that holds the declaration's baseline (0) or candidate (1) values, then ``changes``."""

    held = copy.deepcopy(value)
    image = declared.baseline_image if side == 0 else f"ghcr.io/amthorn78/glow-hdengine-v2@sha256:{'c' * 64}"
    values = {PYTHON: "3.12.16", **{field: pair[side] for field, pair in declared.fields.items()}}
    _set(held, "provenance.code_under_test.image", image)
    for field, new in {**{f"comparability.{field}": new for field, new in values.items()}, **(changes or {})}.items():
        _set(held, field, new)
    return held


def _declared_chain(
    first: dict, second: dict, baseline: dict, declared: declared_updates.Declaration, *, name: bool = True,
    old: dict[str, object] | None = None, new: dict[str, object] | None = None,
) -> dict:
    first, second = (_held(value, declared, 1, new) for value in (first, second))
    rep = compare.comparison_report("repeatability", first, second, first_sha256="1" * 64, second_sha256="2" * 64)
    return compare.comparison_report(
        "regression", _held(baseline, declared, 0, old), rep, first_sha256="3" * 64, second_sha256="4" * 64,
        declared=declared if name else None,
    )


def _good(base: dict, entries: dict) -> tuple[dict, dict, dict]:
    return _default(base, entries), _default(base, entries), _default(base, entries, commit="c" * 40)


def test_the_tracked_stage_1_declaration_holds_its_exact_values() -> None:
    assert STAGE_1.authority.startswith('HDE Build Notes, "Release performance admission in HDE-CRD-0006: ')
    assert "Release 2.0.4 replaces 2.0.3 before promotion" in STAGE_1.authority
    assert STAGE_1.baseline_image == (
        "ghcr.io/amthorn78/glow-hdengine-v2@sha256:0b69072c85c086a96ab2fea9978f77e48ffeab5711c0c5e0607ab5989491f4d7")
    assert STAGE_1.fields == {LOCK: (
        "ae7ade4935059428acb244b315e696a66174034a71fa1ff1b2bf6b9855e9ec0b",
        "1dc1da79e67d100a341d35aa0a12e3cf13e206b89037622cb340544d92931a27",
    )}


def test_the_tracked_stage_2_declaration_starts_from_stage_1_and_holds_its_exact_values() -> None:
    first, second = STAGE_1.authority.split("; and ")
    assert STAGE_2.authority == (  # exactly these three titles of HDE Build Notes, the third being this unit's own entry
        f'{first}; {second}; and "HDE-CRD-0006 Implementation Plan delta 03 approved · WU-PR-12 lets the release bench '
        'record every cold start, and WU-OPS-03 measures its image once"')
    assert STAGE_2.baseline_image == (
        "ghcr.io/amthorn78/glow-hdengine-v2@sha256:18d0b6919bb83ef252556423a2ec8cd4be9ec346b30d97b69132eb4d329fae6c")
    assert STAGE_2.fields == {
        LOCK: (STAGE_1.fields[LOCK][1], "74366c9d9c070007498848c9e5ef2f0be03ad74cf6206a2314259a1e48438a1b"),
        PYTHON: ("3.12.16", "3.14.11"),
    }


@pytest.mark.parametrize("used", [
    "hde-crd-0006-stage-1", "hde-crd-0006-release-2.0.4-stage-2", "hde-crd-0006-release-2.0.4-stage-2-bytecode"])
def test_a_used_declaration_is_refused(used: str) -> None:
    # Release 2.0.3's declaration and those of the first two stage 2 images, which were measured and
    # not admitted, held the same values as their successors, so only their absence keeps them unusable.
    with pytest.raises(declared_updates.BenchRefusal, match="BENCH_DECLARED_UPDATE_UNKNOWN"):
        declared_updates.load(used)


@pytest.mark.parametrize("declared", [STAGE_1, STAGE_2, BOTH], ids=lambda d: d.name)
def test_exactly_the_declared_update_passes_and_the_output_shows_its_basis(
    base: dict, default_entries: dict, declared: declared_updates.Declaration
) -> None:
    output = _declared_chain(*_good(base, default_entries), declared)
    repeatability, regression = output["comparisons"]
    assert "declared_update" not in repeatability and regression["result"] == "PASS" == output["overall_result"]
    assert regression["declared_update"] == {
        "authority": declared.authority,
        "baseline_image": {"declared": declared.baseline_image, "observed": declared.baseline_image},
        "fields": {field: {"baseline": {"declared": old, "observed": old}, "candidate": {"declared": new, "observed": new}}
                   for field, (old, new) in declared.fields.items()},
        "name": declared.name,
    }
    block = _admission(output)
    assert (block["result"], block["reasons"]) == ("PASS", [])
    assert block["declared_updates"] == [{"authority": declared.authority, "name": declared.name}]
    strict = _declared_chain(*_good(base, default_entries), declared, name=False)
    assert strict["comparisons"][1]["comparability"]["failures"] == [
        f"mismatch:{field}" for field in compare.comparability_fields() if field in declared.fields]
    assert _admission(strict)["reasons"] == ["comparability:regression"] and set(_admission(strict)) == {
        "entries", "reasons", "result", "statement"}


OTHER_IMAGE = f"ghcr.io/amthorn78/glow-hdengine-v2@sha256:{'e' * 64}"
OLD_LOCK, NEW_LOCK = STAGE_1.fields[LOCK]


@pytest.mark.parametrize(("declared", "old", "new", "failures"), [
    (STAGE_1, {}, {f"comparability.{LOCK}": OLD_LOCK}, [f"mismatch:{LOCK}"]),
    (STAGE_1, {f"comparability.{LOCK}": NEW_LOCK}, {}, [f"mismatch:{LOCK}"]),
    (STAGE_1, {}, {f"comparability.{LOCK}": "d" * 64}, [f"mismatch:{LOCK}"]),
    (STAGE_1, {f"comparability.{LOCK}": "d" * 64}, {}, [f"mismatch:{LOCK}"]),
    (STAGE_1, {f"comparability.{LOCK}": None}, {}, [f"missing:{LOCK}"]),
    (STAGE_1, {}, {f"comparability.{LOCK}": None}, [f"missing:{LOCK}"]),
    (STAGE_1, {}, {f"comparability.{PYTHON}": "3.14.11"}, [f"mismatch:{PYTHON}"]),
    (STAGE_1, {}, {"comparability.os.version": "debian 14"}, ["mismatch:os.version"]),
    (STAGE_1, {f"comparability.{LOCK}": NEW_LOCK, "provenance.code_under_test.image": OTHER_IMAGE},
     {f"comparability.{LOCK}": OLD_LOCK}, [f"mismatch:{LOCK}", "mismatch:declared_update.baseline_image"]),
    (STAGE_1, {"provenance.code_under_test.image": OTHER_IMAGE}, {}, ["mismatch:declared_update.baseline_image"]),
    (STAGE_1, {"provenance.code_under_test.image": None}, {}, ["mismatch:declared_update.baseline_image"]),
    (BOTH, {}, {f"comparability.{PYTHON}": "3.12.16"}, [f"mismatch:{PYTHON}"]),
    (BOTH, {}, {f"comparability.{PYTHON}": "3.14.12"}, [f"mismatch:{PYTHON}"]),
], ids=["not-different-old", "not-different-new", "other-candidate-lock", "other-baseline-lock", "baseline-missing",
        "candidate-missing", "python-undeclared", "os-too", "reversed", "other-baseline-image", "no-baseline-image",
        "python-not-different", "other-python"])
def test_any_other_difference_still_fails_under_a_declaration(
    base: dict, default_entries: dict, declared: declared_updates.Declaration, old: dict, new: dict, failures: list[str]
) -> None:
    output = _declared_chain(*_good(base, default_entries), declared, old=old, new=new)
    regression = output["comparisons"][1]
    assert sorted(regression["comparability"]["failures"]) == sorted(failures)
    assert regression["result"] == "FAIL" == output["overall_result"]
    block = _admission(output)
    assert block["result"] == "FAIL" and "comparability:regression" in block["reasons"]
    assert [declared["name"] for declared in block["declared_updates"]] == [regression["declared_update"]["name"]]


def _limit_failures(base: dict, entries: dict) -> dict[str, tuple[dict, dict, dict]]:
    warm, cold = "narrative_selection_router.default.warm", "narrative_selection_router.default.cold"
    cases = {f"{kind}-{mode}": _failing_reports(base, entries, key, kind, mode)
             for mode in compare.MODES for kind, key in (("p50", warm), ("histogram_distance", cold), ("sample_posture", warm))}
    slow = _samples("warm", WARM_NS)[:-100] + [10 * WARM_NS] * 100  # the slowest 2 percent: p99 only
    cases["p99-regression"] = (*(_default(base, entries, {warm: _key_entry(warm, slow)}) for _ in range(2)),
                               _default(base, entries, commit="c" * 40))
    over = int(stats.ms_to_ns(governance_table.release_budget("narrative_selection_router").p95_ms)) + 5_000_000
    entry = _key_entry(warm, _samples("warm", over))
    cases["budget"] = tuple(_default(base, entries, {warm: entry}, commit=c) for c in (None, None, "c" * 40))
    failed = copy.deepcopy(entries[cold])
    failed["result"] = "FAIL"
    del failed["statistics"]
    cases["correctness"] = (_default(base, entries), _default(base, entries), _default(base, entries, {cold: failed}))
    cases["absent"] = tuple(_default(base, entries, {cold: None}) for _ in range(3))
    for name, path, value in (("parity", "parity.result", "FAIL"), ("transport", "transport.result", "FAIL"),
                              ("rails", "provenance.parent_guard_attempts", 1)):
        cases[name] = _good(base, entries)
        _set(cases[name][0], path, value)
    return cases


def test_a_valid_declaration_softens_no_limit(base: dict, default_entries: dict) -> None:
    """Each failure gives the reasons it gives in a strict comparison of the same measurements."""

    same = declared_updates.Declaration("same", "none", STAGE_1.baseline_image, {})
    for name, reports in _limit_failures(base, default_entries).items():
        strict = _admission(_declared_chain(*reports, same, name=False))
        declared = _admission(_declared_chain(*reports, STAGE_1))
        assert strict["result"] == declared["result"] == "FAIL", name
        assert strict["reasons"] == declared["reasons"] != [], name


@pytest.mark.parametrize(("path", "value"), [
    (f"fields.{LOCK}.candidate.observed", "d" * 64),
    (f"fields.{LOCK}.candidate.declared", "d" * 64),
    (f"fields.{LOCK}.baseline.observed", NEW_LOCK),
    (f"fields.{LOCK}.baseline", {"declared": NEW_LOCK, "observed": NEW_LOCK}),
    (f"fields.{LOCK}.candidate", {"declared": "d" * 64, "observed": "d" * 64}),
    (f"fields.{LOCK}.baseline", None),
    ("fields", {}),
    ("fields", None),
    # A field that cannot be declared, although its candidate value is the report's own.
    ("fields.database_fixture_posture", {"baseline": {"declared": "other", "observed": "other"},
                                         "candidate": {"declared": "none", "observed": "none"}}),
    ("baseline_image.observed", OTHER_IMAGE),
    ("baseline_image", None),
])
def test_a_declared_block_that_contradicts_itself_is_not_admitted(
    base: dict, default_entries: dict, path: str, value: object
) -> None:
    output = _declared_chain(*_good(base, default_entries), STAGE_1)
    _set(output["comparisons"][1]["declared_update"], path, value)
    block = compare.release_performance_admission(output)
    assert (block["result"], block["reasons"]) == ("FAIL", ["declared_update:regression"])


def test_a_declaration_applies_to_regression_only(base: dict, default_entries: dict) -> None:
    first = _default(base, default_entries)
    with pytest.raises(ValueError, match="repeatability"):
        compare.compare("repeatability", first, first, first_sha256="", second_sha256="", declared=STAGE_1)
    output = _declared_chain(*_good(base, default_entries), STAGE_1)
    output["comparisons"][0]["declared_update"] = output["comparisons"][1].pop("declared_update")
    assert compare.release_performance_admission(output)["reasons"] == ["declared_update:repeatability"]
    refused = _run_compare("repeatability", "--first", "a", "--second", "b", "--out", "c", "--declared-update", STAGE_1.name)
    assert refused.returncode == 2 and b"unrecognized arguments: --declared-update" in refused.stderr


def _document(**changes: object) -> dict:
    entry = {"authority": "an authority", "baseline_image": OTHER_IMAGE, "name": "one",
             "fields": {LOCK: {"baseline": "1" * 64, "candidate": "2" * 64}}}
    entry.update(changes)
    return {"declarations": [entry], "schema_version": declared_updates.SCHEMA}


@pytest.mark.parametrize("document", [
    _document(fields={"os.version": {"baseline": "debian 13", "candidate": "debian 14"}}),
    _document(fields={}),
    _document(fields={LOCK: {"baseline": "1" * 64, "candidate": "1" * 64}}),
    _document(fields={LOCK: {"baseline": "1" * 64}}),
    _document(fields={LOCK: {"baseline": "1" * 64, "candidate": "*"}}),
    _document(fields={PYTHON: {"baseline": "3.12.16", "candidate": "3.14"}}),
    _document(baseline_image="ghcr.io/amthorn78/glow-hdengine-v2:latest"),
    _document(authority=""),
    _document(name="Not A Name"),
    _document(expires="never"),
    {**_document(), "schema_version": "other"},
    {**_document(), "declarations": _document()["declarations"] * 2},
    ["not", "an", "object"],
])
def test_a_broken_declaration_file_is_refused_whole(tmp_path: Path, document: object) -> None:
    path = tmp_path / "declared_updates.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(BenchRefusal, match="^BENCH_DECLARED_UPDATE_INVALID$"):
        declared_updates.load("one", path)


def test_a_declaration_is_found_by_its_exact_name_only(tmp_path: Path) -> None:
    path = tmp_path / "declared_updates.json"
    path.write_text(json.dumps(_document()), encoding="utf-8")
    assert declared_updates.load("one", path).fields == {LOCK: ("1" * 64, "2" * 64)}
    with pytest.raises(BenchRefusal, match="^BENCH_DECLARED_UPDATE_UNKNOWN$"):
        declared_updates.load("on", path)
    path.write_text('{"declarations":[],"declarations":[],"schema_version":"x"}', encoding="utf-8")
    for broken in (path, tmp_path / "absent.json"):
        with pytest.raises(BenchRefusal, match="^BENCH_DECLARED_UPDATE_INVALID$"):
            declared_updates.load("one", broken)


def test_the_command_uses_a_declaration_only_when_it_is_named(base: dict, tmp_path: Path) -> None:
    entry = _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 10_000_000))
    old = _write(tmp_path / "old.json", _held(_report(base, entry, commit="c" * 40), STAGE_1, 0))
    new = _write(tmp_path / "new.json", _held(_report(base, entry), STAGE_1, 1))
    arguments = ["regression", "--baseline", str(old), "--candidate", str(new), "--out"]
    strict, named, unknown = (tmp_path / f"{name}.json" for name in ("strict", "named", "unknown"))
    assert _run_compare(*arguments, str(strict)).returncode == 1
    assert b"declared_update" not in strict.read_bytes()
    assert _run_compare(*arguments, str(named), "--declared-update", STAGE_1.name).returncode == 0
    assert json.loads(named.read_bytes())["comparisons"][0]["declared_update"]["name"] == STAGE_1.name
    refused = _run_compare(*arguments, str(unknown), "--declared-update", "no-such-update")
    assert (refused.returncode, refused.stderr) == (5, b"BENCH_DECLARED_UPDATE_UNKNOWN\n") and not unknown.exists()


def test_a_strict_comparison_does_not_read_the_declaration_file(
    base: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(declared_updates, "load", lambda *a, **k: pytest.fail("the file was read"))
    for key, value in _env().items():
        monkeypatch.setenv(key, value)
    entry = _entry("compat_engine_core", "small", "warm", _constant("small", "warm", 10_000_000))
    path = _write(tmp_path / "a.json", _report(base, entry))
    assert compare.command("regression", path, path, tmp_path / "out.json", root=ROOT) == 0
