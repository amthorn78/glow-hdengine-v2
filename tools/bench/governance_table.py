"""The HDE Governance numbers the bench uses, and the only place they live.

HDE-EPIC044 WU-PR-03 and WU-PR-04, INV-11: every run shape, per-invocation
timeout, practical-equivalence bound, histogram-distance limit and release
budget the bench uses is in this module, and
``tests/tools/test_bench_governance_table.py`` compares each one with the
Governance text (§6.1.3's run-shape table, §6.1.4's two bound tables and §6.2's
release benchmark budgets).  No other module restates a number.  The sixteen
histogram edges live in the one metrics vocabulary,
``engine/ops/metrics_vocabulary.py`` (WU-PR-04; INV-12).

Values are kept as the strings Governance writes, so no float formatting can
alter them; ``tools/bench/stats.py`` reads them as exact fractions.

Standard library only.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

PROFILES = ("small", "default", "long")
TEMPERATURES = ("warm", "cold")


@dataclass(frozen=True)
class RunShape:
    """One row of HDE Governance §6.1.3's run-shape table."""

    profile: str
    temperature: str
    processes: int
    warmup_total: int
    warmup_per_process: int
    measured_total: int
    measured_per_process: int
    concurrency: int
    timeout_ms: int
    release_use: str

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


RUN_SHAPES: tuple[RunShape, ...] = (
    RunShape("small", "warm", 2, 100, 50, 1000, 500, 1, 5000, "Pull-request smoke only"),
    RunShape("default", "warm", 5, 500, 100, 5000, 1000, 4, 5000, "Required release comparator"),
    RunShape("long", "warm", 10, 1000, 100, 20000, 2000, 8, 5000, "Capacity and pre-release evidence"),
    RunShape("small", "cold", 20, 0, 0, 20, 1, 1, 15000, "Smoke observation"),
    RunShape("default", "cold", 50, 0, 0, 50, 1, 1, 15000, "Required release cold-start comparator"),
    RunShape("long", "cold", 100, 0, 0, 100, 1, 1, 15000, "Capacity and pre-release evidence"),
)

TIMER_UNIT = "ns"

# The release-use cells of the required release comparators begin with these
# words of Governance's own column (HDE-EPIC044 WU-PR-14; Q-06 DD-2).
_RELEASE_COMPARATOR_USE = "Required release "


def run_shape(profile: str, temperature: str) -> RunShape:
    """Return the row for ``profile`` and ``temperature``; ``KeyError`` otherwise."""

    for shape in RUN_SHAPES:
        if shape.profile == profile and shape.temperature == temperature:
            return shape
    raise KeyError(f"{profile}:{temperature}")


def release_comparator_shapes(shapes: tuple[RunShape, ...] = RUN_SHAPES) -> tuple[RunShape, ...]:
    """The rows whose release use is a required release comparator, in table order.

    HDE-EPIC044 WU-PR-14: release performance admission is read on these rows
    (HDE Build Notes addendum 2.8 R-3), read from the release-use column and not
    restated.
    """

    return tuple(shape for shape in shapes if shape.release_use.startswith(_RELEASE_COMPARATOR_USE))


@dataclass(frozen=True)
class EquivalenceBound:
    """One row of a §6.1.4 practical-equivalence table:
    ``abs(pX_A - pX_B) <= max(percent% * min(pX_A, pX_B), floor_ms ms)``."""

    statistic: str
    percent: str
    floor_ms: str


# HDE Governance §6.1.4, "Warm-profile practical equivalence" and
# "Cold-profile practical equivalence".
PRACTICAL_EQUIVALENCE: dict[str, tuple[EquivalenceBound, ...]] = {
    "warm": (
        EquivalenceBound("p50", "5", "0.25"),
        EquivalenceBound("p95", "10", "1"),
        EquivalenceBound("p99", "15", "2"),
    ),
    "cold": (
        EquivalenceBound("p50", "10", "5"),
        EquivalenceBound("p95", "15", "10"),
        EquivalenceBound("p99", "20", "25"),
    ),
}

# HDE Governance §6.1.4: ``D <= limit`` for each temperature.
HISTOGRAM_DISTANCE_LIMIT: dict[str, str] = {"warm": "0.05", "cold": "0.10"}


def p50_equivalence(temperature: str) -> EquivalenceBound:
    """The p50 row of the temperature's practical-equivalence table.

    HDE-EPIC044 WU-PR-14: rule R3 of HDE Build Notes addendum 2.8 takes its band's
    percentage and floor from this row, so no module states them again.
    """

    for bound in PRACTICAL_EQUIVALENCE[temperature]:
        if bound.statistic == "p50":
            return bound
    raise KeyError(f"p50:{temperature}")


@dataclass(frozen=True)
class ReleaseBudget:
    """One row of HDE Governance §6.2's "Initial release benchmark budgets".

    ``governance_surface`` and ``hard_condition`` are Governance's cell text;
    ``unit`` is the bench's unit name for that surface (WU-PR-03).
    """

    governance_surface: str
    unit: str
    p95_ms: str
    p99_ms: str
    hard_condition: str


RELEASE_BUDGETS: tuple[ReleaseBudget, ...] = (
    ReleaseBudget(
        "Compat Engine Core, complete ten-category matrix", "compat_engine_core", "75", "150",
        "Every eligible result contains all ten categories and passes governed math goldens.",
    ),
    ReleaseBudget(
        "Presenter emission from a completed result", "presenter_emission", "15", "30",
        "Canonical bytes and Reader↔CLI parity pass exactly.",
    ),
    ReleaseBudget(
        "Reader dev-harness end to end", "reader_dev_harness", "300", "750",
        "A3, A4, applicable A7 assertions, and closed-rails no-I/O pass.",
    ),
    ReleaseBudget(
        "Narrative Selection Router lookup and selection", "narrative_selection_router", "25", "75",
        "Observation is keys-only; narrative content, PII, and payload logging are absent.",
    ),
)

# HDE Governance §6.2: "These budgets apply to the §6.1 ``default`` warm profile".
BUDGET_PROFILE = ("default", "warm")


def release_budget(unit: str) -> ReleaseBudget | None:
    """The budget row for a bench unit, or ``None`` when §6.2 budgets no such surface."""

    for budget in RELEASE_BUDGETS:
        if budget.unit == unit:
            return budget
    return None


@dataclass(frozen=True)
class SlowdownBound:
    """What counts as slower in one round: over ``percent`` **and** over ``floor_ms``, both on the median."""

    percent: str
    floor_ms: str


#: The release check's comparison with production (HDE Build Notes, "One release check per change").
#: Odd, so "more than half" is never a tie.  One round is one ``small`` series of each image.
RELEASE_ROUNDS = 5
RELEASE_ROUND_PROFILE = "small"
RELEASE_SLOWDOWN: dict[str, SlowdownBound] = {
    "warm": SlowdownBound("10", "0.25"),
    "cold": SlowdownBound("10", "5"),
}
