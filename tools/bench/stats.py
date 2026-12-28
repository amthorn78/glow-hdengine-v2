"""Bench statistics and exact numbers (HDE-EPIC044 WU-PR-04; HDE Governance §6.1.2).

* Nearest-rank percentiles on raw integer-nanosecond samples:
  ``Q(p) = sorted_samples[ceil(p * N) - 1]``, with the rank computed exactly in
  integers.  No interpolation and no reconstruction from buckets.
* Three-decimal millisecond display, rounded half up from the integer; every
  comparison uses the unrounded integer.
* The cumulative histogram over the sixteen fixed edges of the metrics
  vocabulary: inclusive upper edges, the first bucket ``0 <= value <= 0.25 ms``
  and one overflow bucket ``value > 5000 ms``.
* Exact helpers for the comparator and the budgets: every decision at a limit is
  made on integers and ``fractions.Fraction`` values parsed from Governance's own
  strings, so a value exactly at its limit is decided the same way on every host.

Statistics are computed only for an entry that passed (the harness decides
that); raw samples never enter a report (a named release run keeps its cold ones beside
it: ``tools/bench/cold_start_record.py``).  Standard library and the vocabulary only.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any, Sequence

from engine.ops import metrics_vocabulary as vocabulary

NS_PER_MS = 1_000_000

#: The p of HDE Governance §6.1.2's p50, p95 and p99.
QUANTILES: tuple[tuple[str, Fraction], ...] = (
    ("p50", Fraction(1, 2)),
    ("p95", Fraction(19, 20)),
    ("p99", Fraction(99, 100)),
)

#: The bench units HDE Governance §6.1.2 names a latency histogram for.  The
#: Router surface and the two microbenchmarks have none (no name is minted).
HISTOGRAM_METRIC_BY_UNIT: dict[str, str] = {
    "compat_engine_core": vocabulary.ENGINE_LATENCY_MS,
    "presenter_emission": vocabulary.PRESENTER_LATENCY_MS,
    "reader_dev_harness": vocabulary.READER_LATENCY_MS,
}

#: The catalog path of the dev Reader route the Reader unit requests.
READER_ROUTE = "/reader"


def ms_to_ns(value_ms: str) -> Fraction:
    """A millisecond string of Governance's, as an exact number of nanoseconds."""

    return Fraction(value_ms) * NS_PER_MS


def _edges_ns() -> tuple[int, ...]:
    edges = []
    for edge in vocabulary.HISTOGRAM_EDGES_MS:
        value = ms_to_ns(edge)
        if value.denominator != 1:
            raise ValueError(f"edge not a whole number of nanoseconds: {edge}")
        edges.append(int(value))
    return tuple(edges)


EDGES_NS: tuple[int, ...] = _edges_ns()

#: The same sixteen edges as the vocabulary writes them, in milliseconds, aligned
#: with ``EDGES_NS`` (HDE-EPIC044 WU-PR-14: the excluded edges a check records).
EDGES_MS: tuple[str, ...] = tuple(vocabulary.HISTOGRAM_EDGES_MS)


def _check_samples(samples: Sequence[int]) -> None:
    if not samples:
        raise ValueError("no samples")
    for value in samples:
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError("samples must be non-negative integer nanoseconds")


def nearest_rank(sorted_samples: Sequence[int], p: Fraction) -> int:
    """``sorted_samples[ceil(p * N) - 1]``, with ``ceil`` computed exactly."""

    n = len(sorted_samples)
    if n < 1:
        raise ValueError("no samples")
    rank = -((-p.numerator * n) // p.denominator)
    return sorted_samples[rank - 1]


def ms_display(ns: int) -> str:
    """Milliseconds with three decimals, rounded half up from the integer (display only)."""

    if ns < 0:
        raise ValueError("negative duration")
    us = (ns + 500) // 1000
    return f"{us // 1000}.{us % 1000:03d}"


def histogram(samples: Sequence[int]) -> dict[str, Any]:
    """Seventeen bucket counts, sixteen cumulative counts and the overflow count."""

    _check_samples(samples)
    buckets = [0] * (len(EDGES_NS) + 1)
    for value in samples:
        index = len(EDGES_NS)
        for position, edge in enumerate(EDGES_NS):
            if value <= edge:
                index = position
                break
        buckets[index] += 1
    cumulative = []
    running = 0
    for count in buckets[:-1]:
        running += count
        cumulative.append(running)
    return {
        "bucket_counts": buckets,
        "cumulative_counts": cumulative,
        "overflow_count": buckets[-1],
        "sample_count": len(samples),
    }


def percentiles(samples: Sequence[int]) -> dict[str, dict[str, Any]]:
    _check_samples(samples)
    ordered = sorted(samples)
    out = {}
    for name, p in QUANTILES:
        value = nearest_rank(ordered, p)
        out[name] = {"ms": ms_display(value), "ns": value}
    return out


def reader_counters(profile: str, n: int) -> list[dict[str, Any]]:
    """The Reader outcome counters of a passing entry: every measured invocation at ``ok``.

    An entry passes only when every measured output passed its gate, so the
    error classes are zero; an entry with any other outcome fails and carries
    no statistics (plan reading PR-R2).
    """

    base = {"rails_state": "closed", "profile": profile, "route": READER_ROUTE}
    rows = [
        {"labels": dict(base), "name": vocabulary.READER_REQ_TOTAL, "value": n},
        {"labels": {**base, "outcome": "ok"}, "name": vocabulary.READER_REQ_OK, "value": n},
    ]
    for cls in vocabulary.READER_ERROR_CLASSES:
        rows.append({"labels": {**base, "outcome": cls}, "name": vocabulary.READER_REQ_ERROR[cls], "value": 0})
    for row in rows:
        vocabulary.check_labels(row["labels"])
    return rows


def statistics_block(unit: str, profile: str, samples: Sequence[int]) -> dict[str, Any]:
    """The ``statistics`` object of a passing entry."""

    block: dict[str, Any] = {
        "histogram": histogram(samples),
        "percentiles": percentiles(samples),
        "sample_count": len(samples),
    }
    metric = HISTOGRAM_METRIC_BY_UNIT.get(unit)
    if metric is not None:
        block["histogram_metric"] = metric
    if unit == "reader_dev_harness":
        block["counters"] = reader_counters(profile, len(samples))
    return block


def exact_decimal(value: Fraction) -> str:
    """An exact decimal string for a value whose denominator divides a power of ten."""

    if value < 0:
        return "-" + exact_decimal(-value)
    denominator = value.denominator
    digits = 0
    scale = 1
    while (scale % denominator) != 0:
        digits += 1
        scale *= 10
        if digits > 18:
            raise ValueError("not a terminating decimal")
    scaled = value.numerator * (scale // denominator)
    whole, fraction = divmod(scaled, scale)
    if digits == 0:
        return str(whole)
    return f"{whole}.{fraction:0{digits}d}"


def fraction_text(value: Fraction) -> str:
    """``n/d`` in lowest terms."""

    return f"{value.numerator}/{value.denominator}"


def bound_limit_ns(percent: str, floor_ms: str, a_ns: int, b_ns: int) -> Fraction:
    """``max(percent% * min(a, b), floor)`` in exact nanoseconds."""

    return max(Fraction(percent) / 100 * min(a_ns, b_ns), ms_to_ns(floor_ms))


def band_limit_ns(percent: str, floor_ms: str, p50_ns: int) -> Fraction:
    """``max(percent% * p50, floor)`` in exact nanoseconds, from one report's own p50.

    HDE-EPIC044 WU-PR-14: the p50 practical-equivalence band of rule R3 (HDE Build
    Notes addendum 2.8), which each report sets with its own p50.  It is not the
    percentile bound, which ``bound_limit_ns`` takes from the smaller of two p50s.
    """

    return max(Fraction(percent) / 100 * p50_ns, ms_to_ns(floor_ms))


def cumulative_fractions(hist: dict[str, Any]) -> list[Fraction]:
    n = hist["sample_count"]
    return [Fraction(count, n) for count in hist["cumulative_counts"]]
