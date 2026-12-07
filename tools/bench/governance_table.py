"""The HDE Governance numbers the bench uses, and the only place they live.

HDE-EPIC044 WU-PR-03, INV-11: every run shape, per-invocation timeout and
histogram edge the bench uses is in this module, and
``tests/tools/test_bench_governance_table.py`` compares each one with the
Governance text (§6.1.3's run-shape table and §6.1.2's edge line).  No other
module restates a number.  WU-PR-04 moves ``HISTOGRAM_EDGES_MS`` into its
metrics vocabulary module when it creates it.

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

# HDE Governance §6.1.2: inclusive upper edges in milliseconds, kept as the
# strings Governance writes so no float formatting can alter them.
HISTOGRAM_EDGES_MS: tuple[str, ...] = (
    "0.25", "0.5", "1", "2", "5", "10", "20", "50",
    "100", "200", "300", "500", "750", "1000", "2000", "5000",
)

TIMER_UNIT = "ns"


def run_shape(profile: str, temperature: str) -> RunShape:
    """Return the row for ``profile`` and ``temperature``; ``KeyError`` otherwise."""

    for shape in RUN_SHAPES:
        if shape.profile == profile and shape.temperature == temperature:
            return shape
    raise KeyError(f"{profile}:{temperature}")
