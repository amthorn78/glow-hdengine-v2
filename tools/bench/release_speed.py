"""S21. No process, filesystem or timing operations in the vote."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tools.bench import governance_table as table

ROLES = ("baseline", "candidate")
UNITS = tuple(row.unit for row in table.RELEASE_BUDGETS)
KEYS = tuple((unit, temp) for unit in UNITS for temp in table.TEMPERATURES)
ORDER = tuple(
    (number, position, role)
    for number in range(1, table.RELEASE_ROUNDS + 1)
    for position, role in enumerate(ROLES if number % 2 else ROLES[::-1], 1)
)


def slow(candidate: int, baseline: int, temperature: str) -> dict[str, Any]:
    if temperature not in table.TEMPERATURES or any(type(x) is not int or x < 0 for x in (candidate, baseline)):
        raise ValueError("invalid_median")
    numerator, denominator = table.SLOW_RATIO
    floor = table.SLOW_FLOOR_NS[temperature]
    relative = candidate * denominator > baseline * numerator
    absolute = candidate - baseline > floor
    return dict(candidate_ns=candidate, baseline_ns=baseline, delta_ns=candidate - baseline, floor_ns=floor,
                over_ratio=relative, over_floor=absolute, slow=relative and absolute)


def vote(medians: Mapping[tuple[int, str, str, str], int]) -> dict[str, Any]:
    """Require the exact rectangle. Ties are never slow, each pair votes alone."""
    required = {(n, role, unit, temp) for n, _, role in ORDER for unit, temp in KEYS}
    if set(medians) != required or any(type(k[0]) is not int for k in medians):
        raise ValueError("incomplete_series")
    comparisons, votes = [], []
    for unit, temp in KEYS:
        count = 0
        for n in range(1, table.RELEASE_ROUNDS + 1):
            result = slow(medians[n, "candidate", unit, temp], medians[n, "baseline", unit, temp], temp)
            comparisons.append(dict(surface=unit, temperature=temp, round=n, **result))
            count += result["slow"]
        votes.append(dict(surface=unit, temperature=temp, count=count, failed=count >= table.SLOW_ROUNDS))
    return dict(comparisons=comparisons, votes=votes, failed=any(row["failed"] for row in votes))


def limits(unit: str, percentiles: dict) -> dict:
    budget = table.release_budget(unit)
    if budget is None:
        raise ValueError("unknown_surface")
    result = {}
    for name, ms in (("p95", budget.p95_ms), ("p99", budget.p99_ms)):
        ns = percentiles[name]["ns"]
        if type(ns) is not int or ns < 0:
            raise ValueError("invalid_percentile")
        limit = int(ms) * 1_000_000
        result[name] = dict(limit_ns=limit, value_ns=ns, failed=ns > limit)
    return result
