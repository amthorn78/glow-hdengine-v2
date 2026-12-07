"""HDE-EPIC044 WU-PR-04 criterion 1: percentiles equal
``sorted_samples[ceil(p × N) − 1]``, the display has three decimals and every
comparison uses the unrounded value; the cumulative histogram follows HDE
Governance §6.1.2's edges; the outcome counters use the vocabulary's labels;
statistics exist only for an entry that passed.

GOVERNANCE_PERCENTILE_LINE is copied character for character from
PF04-Canon-HDE-Governance v2.8.15 in amthorn78/glow-docs, §6.1.2.
"""

from __future__ import annotations

import math
import re
from fractions import Fraction

import pytest

from engine.ops import metrics_vocabulary as vocabulary
from tools.bench import governance_table, harness, stats

GOVERNANCE_PERCENTILE_LINE = "`Q(p) = sorted_samples[ceil(p * N) - 1]`"
SMALL_WARM = governance_table.run_shape("small", "warm")


def _reference(ordered: list[int], p: Fraction) -> int:
    return ordered[math.ceil(p * len(ordered)) - 1]  # Fraction product: exact


def test_the_quantiles_are_p50_p95_and_p99() -> None:
    assert re.fullmatch(r"`Q\(p\) = sorted_samples\[ceil\(p \* N\) - 1\]`", GOVERNANCE_PERCENTILE_LINE)
    assert stats.QUANTILES == (("p50", Fraction(50, 100)), ("p95", Fraction(95, 100)), ("p99", Fraction(99, 100)))


@pytest.mark.parametrize("n", [*range(1, 2001), 5000, 20000])
def test_nearest_rank_equals_the_governance_formula(n: int) -> None:
    ordered = list(range(10, 10 * n + 1, 10))
    for _name, p in stats.QUANTILES:
        assert stats.nearest_rank(ordered, p) == _reference(ordered, p)


def test_no_interpolation_and_no_reconstruction_from_buckets() -> None:
    ordered = [1_000_000, 9_000_000]
    # Interpolating p50 would give 5,000,000 ns; nearest rank selects the first sample.
    assert stats.nearest_rank(ordered, Fraction(1, 2)) == 1_000_000
    with pytest.raises(ValueError):
        stats.nearest_rank([], Fraction(1, 2))


def test_display_has_three_decimals_rounded_half_up() -> None:
    assert stats.ms_display(1_234_499) == "1.234"
    assert stats.ms_display(1_234_500) == "1.235"
    assert stats.ms_display(0) == "0.000"
    assert stats.ms_display(75_000_000) == "75.000"


def test_comparison_uses_the_unrounded_value() -> None:
    # Two values with the same display decide a budget of 75 ms differently.
    at, over = 75_000_000, 75_000_400
    assert stats.ms_display(at) == stats.ms_display(over) == "75.000"
    limit = stats.ms_to_ns("75")
    assert at <= limit and not over <= limit


def test_histogram_edges_are_inclusive_upper_edges_with_one_overflow_bucket() -> None:
    assert stats.EDGES_NS == tuple(int(Fraction(e) * 1_000_000) for e in vocabulary.HISTOGRAM_EDGES_MS)
    hist = stats.histogram([0, 250_000, 250_001, 5_000_000_000, 5_000_000_001])
    assert hist["bucket_counts"][0] == 2  # 0 <= value <= 0.25 ms
    assert hist["bucket_counts"][1] == 1  # 0.25 ms < value <= 0.5 ms
    assert hist["bucket_counts"][15] == 1  # 2000 ms < value <= 5000 ms
    assert hist["overflow_count"] == hist["bucket_counts"][16] == 1  # value > 5000 ms
    assert len(hist["bucket_counts"]) == 17 and len(hist["cumulative_counts"]) == 16
    assert sum(hist["bucket_counts"]) == hist["sample_count"] == 5
    assert hist["cumulative_counts"] == sorted(hist["cumulative_counts"])
    assert hist["cumulative_counts"][-1] == 5 - hist["overflow_count"]


def test_samples_must_be_non_negative_integers() -> None:
    for bad in ([], [-1], [1.5], [True]):
        with pytest.raises(ValueError):
            stats.histogram(bad)


def test_reader_counters_use_vocabulary_labels() -> None:
    rows = stats.reader_counters("small", 1000)
    assert [row["name"] for row in rows] == [name for name in vocabulary.COUNTERS if name.startswith("reader.")]
    assert {row["name"]: row["value"] for row in rows} == {
        "reader.req_total": 1000, "reader.req_ok": 1000,
        "reader.req_error_usage": 0, "reader.req_error_typed": 0, "reader.req_error_transport": 0,
    }
    for row in rows:
        vocabulary.check_labels(row["labels"])
        assert row["labels"]["route"] == "/reader"


def test_statistics_block_names_only_governance_metrics() -> None:
    samples = list(range(1_000_000, 1_000_000 + 1000))
    assert stats.statistics_block("compat_engine_core", "small", samples)["histogram_metric"] == "engine.latency_ms"
    assert stats.statistics_block("presenter_emission", "small", samples)["histogram_metric"] == "presenter.latency_ms"
    reader = stats.statistics_block("reader_dev_harness", "small", samples)
    assert reader["histogram_metric"] == "reader.latency_ms" and len(reader["counters"]) == 5
    for unit in ("narrative_selection_router", "microbench_compat_core_computation", "microbench_narrative_key_lookup"):
        block = stats.statistics_block(unit, "small", samples)
        assert "histogram_metric" not in block and "counters" not in block


def test_exact_helpers() -> None:
    assert stats.exact_decimal(Fraction(617285, 100)) == "6172.85"
    assert stats.exact_decimal(Fraction(500000)) == "500000"
    assert stats.fraction_text(Fraction(2, 40)) == "1/20"
    assert stats.bound_limit_ns("5", "0.25", 10_000_000, 10_500_000) == 500_000
    assert stats.bound_limit_ns("10", "1", 3_000_000, 3_300_000) == 1_000_000  # the floor governs


def _entry(failure: dict | None) -> harness.EntryResult:
    entry = harness.EntryResult("presenter_emission", "governed_surface", "presenter_bytes_digest", SMALL_WARM)
    entry.collected = SMALL_WARM.measured_total
    entry.processes = SMALL_WARM.processes
    entry.samples_ns = list(range(1_000, 1_000 + SMALL_WARM.measured_total))
    entry.completed = failure is None
    entry.failure = failure
    return entry


def test_statistics_only_for_a_passing_entry() -> None:
    passing = harness.entry_report(_entry(None))
    assert passing["statistics"]["sample_count"] == SMALL_WARM.measured_total
    failing = harness.entry_report(_entry({"code": "BENCH_OUTCOME_FAIL:presenter_emission"}))
    assert failing["result"] == "FAIL"
    assert "statistics" not in failing
