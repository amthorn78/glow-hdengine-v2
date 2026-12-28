"""Is a version slower than production's?  The release check's one speed comparison.

**A surface is slower when, in more than half of the rounds, its typical time is
over the limit above production's in the same round.**

Why it is built this way (HDE-CRD-0006; the design it replaces compared single
percentiles of two runs that lay minutes apart):

* **Same round, not same day.**  Production and candidate alternate, and each
  round is judged on its own, so a machine that slows down slows both.
* **The typical time, not the worst.**  The slowest of 50 starts is one start.  A
  single delayed start cannot move a median.
* **More than half of the rounds.**  One disturbed round decides nothing, and a
  version that really is slower is slower every time.
* **No comparison of a version with itself.**  That measures the machine.  The
  spread between the rounds is in the record for whoever reads it.

A difference in packages or Python does not matter here: the question is only
whether the candidate is slower.  Absolute limits, correctness, parity, transport
and rails are ``python -m tools.bench verify``'s, on the candidate's own
``default`` report.

Every decision is made on integers and exact fractions.  Standard library only.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any, Mapping, Sequence

from tools.bench import governance_table, stats, surfaces

PASS = "PASS"
SLOWER = "SLOWER"


class RoundsInvalid(ValueError):
    """The rounds cannot be judged; the value names what is missing."""


def _medians(report: Mapping[str, Any], label: str) -> dict[tuple[str, str], int]:
    """The median of every governed surface, warm and cold, in one series' report."""

    profile = governance_table.RELEASE_ROUND_PROFILE
    found = {}
    for entry in report.get("entries") or []:
        if entry.get("profile") == profile and entry.get("result") == PASS and entry.get("statistics"):
            found[entry["surface"], entry["cache_temperature"]] = int(entry["statistics"]["percentiles"]["p50"]["ns"])
    wanted = [(cls.name, t) for cls in surfaces.UNIT_CLASSES if cls.kind == "governed_surface"
              for t in governance_table.TEMPERATURES]
    for key in wanted:
        if found.get(key, 0) <= 0:
            raise RoundsInvalid(f"{label}:{'.'.join(key)}")
    return {key: found[key] for key in wanted}


def judge(rounds: Sequence[tuple[Mapping[str, Any], Mapping[str, Any]]]) -> dict[str, Any]:
    """``rounds`` holds (production's report, the candidate's report) of each round, in order."""

    if len(rounds) != governance_table.RELEASE_ROUNDS:
        raise RoundsInvalid(f"rounds:{len(rounds)}")
    medians = [(_medians(p, f"{i}:production"), _medians(c, f"{i}:candidate")) for i, (p, c) in enumerate(rounds, 1)]
    checks = []
    for surface, temperature in medians[0][0]:
        bound = governance_table.RELEASE_SLOWDOWN[temperature]
        key, rows = (surface, temperature), []
        for production, candidate in medians:
            old, new = production[key], candidate[key]
            over = new - old > max(Fraction(bound.percent) / 100 * old, stats.ms_to_ns(bound.floor_ms))
            rows.append({"candidate_ns": new, "change_percent": f"{float(Fraction(new - old, old) * 100):+.1f}",
                         "over_limit": over, "production_ns": old})
        count = sum(row["over_limit"] for row in rows)
        checks.append({
            "limit": f"over {bound.percent}% and {bound.floor_ms} ms", "result": SLOWER if 2 * count > len(rows) else PASS,
            "rounds": rows, "rounds_over_limit": count, "surface": surface, "temperature": temperature,
        })
    slower = [f"{c['surface']}.{c['temperature']}" for c in checks if c["result"] == SLOWER]
    return {"checks": checks, "result": SLOWER if slower else PASS, "slower": slower}
