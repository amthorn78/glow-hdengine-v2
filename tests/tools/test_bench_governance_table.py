"""HDE-EPIC044 WU-PR-03 criterion 1, WU-PR-04 criterion 2 and INV-11: the
bench's run shapes, practical-equivalence bounds, histogram-distance limits and
release budgets equal the HDE Governance text, field for field.

GOVERNANCE_ROWS, GOVERNANCE_WARM_ROWS, GOVERNANCE_COLD_ROWS,
GOVERNANCE_BUDGET_ROWS and GOVERNANCE_BUDGET_PROFILE are copied character for
character from PF04-Canon-HDE-Governance v2.8.15 in amthorn78/glow-docs: the six
data rows of §6.1.3's run-shape table, the rows of §6.1.4's two
practical-equivalence tables, and the four rows of §6.2's "Initial release
benchmark budgets" with the sentence that fixes their profile.  The tests parse
that text; they do not compare against a retyped copy of the numbers.  The
histogram edges moved to the metrics vocabulary with WU-PR-04; their test is
tests/ops/test_metrics_vocabulary.py.

HDE-EPIC044 WU-PR-14, INV-11 as delta 01 overlays it: PF10_RULE_R3 is rule R3,
"HDE Build Notes" addendum 2.8 R-1, copied character for character from
docs/hde/pfcanon/PF10-HDE-Build-Notes-v15.2.3.md in amthorn78/glow-docs (git blob
f2e2292357395e8cce8c847fcb4747e15300111e, lines 1102 to 1104) with the Markdown
escapes the source file carries removed, as the addendum's copy-form clause
allows.  The test parses each temperature's band percentage and floor from that
text and compares them with the p50 row of the practical-equivalence table; it
reads no file outside this repository.
"""

from __future__ import annotations

import re

import pytest

from tools.bench import governance_table
from tools.bench.governance_table import RUN_SHAPES, RunShape

GOVERNANCE_ROWS = """\
| `small` | warm | 2 replicas | 100 total, 50 per replica | 1,000 total, 500 per replica | 1 | 5,000 ms | Pull-request smoke only |
| `default` | warm | 5 replicas | 500 total, 100 per replica | 5,000 total, 1,000 per replica | 4 | 5,000 ms | Required release comparator |
| `long` | warm | 10 replicas | 1,000 total, 100 per replica | 20,000 total, 2,000 per replica | 8 | 5,000 ms | Capacity and pre-release evidence |
| `small` | cold | 20 fresh process starts | 0 | 20, one first invocation per process | 1 | 15,000 ms | Smoke observation |
| `default` | cold | 50 fresh process starts | 0 | 50, one first invocation per process | 1 | 15,000 ms | Required release cold-start comparator |
| `long` | cold | 100 fresh process starts | 0 | 100, one first invocation per process | 1 | 15,000 ms | Capacity and pre-release evidence |
"""
GOVERNANCE_WARM_ROWS = """\
| p50 | `abs(p50_A - p50_B) <= max(5% * min(p50_A, p50_B), 0.25 ms)` |
| p95 | `abs(p95_A - p95_B) <= max(10% * min(p95_A, p95_B), 1 ms)` |
| p99 | `abs(p99_A - p99_B) <= max(15% * min(p99_A, p99_B), 2 ms)` |
| Histogram distance | `D <= 0.05` |
"""
GOVERNANCE_COLD_ROWS = """\
| p50 | `abs(p50_A - p50_B) <= max(10% * min(p50_A, p50_B), 5 ms)` |
| p95 | `abs(p95_A - p95_B) <= max(15% * min(p95_A, p95_B), 10 ms)` |
| p99 | `abs(p99_A - p99_B) <= max(20% * min(p99_A, p99_B), 25 ms)` |
| Histogram distance | `D <= 0.10` |
"""
GOVERNANCE_BUDGET_ROWS = """\
| Compat Engine Core, complete ten-category matrix | `<= 75 ms` | `<= 150 ms` | Every eligible result contains all ten categories and passes governed math goldens. |
| Presenter emission from a completed result | `<= 15 ms` | `<= 30 ms` | Canonical bytes and Reader↔CLI parity pass exactly. |
| Reader dev-harness end to end | `<= 300 ms` | `<= 750 ms` | A3, A4, applicable A7 assertions, and closed-rails no-I/O pass. |
| Narrative Selection Router lookup and selection | `<= 25 ms` | `<= 75 ms` | Observation is keys-only; narrative content, PII, and payload logging are absent. |
"""
GOVERNANCE_BUDGET_PROFILE = "These budgets apply to the §6.1 `default` warm profile in the matching controlled environment. They are release-admission limits, not public promises."


def _int(text: str) -> int:
    return int(text.replace(",", ""))


def _parse_row(line: str) -> RunShape:
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    assert len(cells) == 8, line
    profile = cells[0].strip("`")
    temperature = cells[1]
    processes = re.fullmatch(r"([\d,]+) (?:replicas|fresh process starts)", cells[2])
    assert processes, cells[2]
    if cells[3] == "0":
        warmup_total = warmup_per = 0
    else:
        warmup = re.fullmatch(r"([\d,]+) total, ([\d,]+) per replica", cells[3])
        assert warmup, cells[3]
        warmup_total, warmup_per = _int(warmup.group(1)), _int(warmup.group(2))
    measured = re.fullmatch(r"([\d,]+) total, ([\d,]+) per replica", cells[4])
    if measured:
        measured_total, measured_per = _int(measured.group(1)), _int(measured.group(2))
    else:
        first = re.fullmatch(r"([\d,]+), one first invocation per process", cells[4])
        assert first, cells[4]
        measured_total, measured_per = _int(first.group(1)), 1
    timeout = re.fullmatch(r"([\d,]+) ms", cells[6])
    assert timeout, cells[6]
    return RunShape(
        profile=profile,
        temperature=temperature,
        processes=_int(processes.group(1)),
        warmup_total=warmup_total,
        warmup_per_process=warmup_per,
        measured_total=measured_total,
        measured_per_process=measured_per,
        concurrency=_int(cells[5]),
        timeout_ms=_int(timeout.group(1)),
        release_use=cells[7],
    )


def test_run_shapes_equal_the_governance_table_field_for_field() -> None:
    parsed = tuple(_parse_row(line) for line in GOVERNANCE_ROWS.splitlines())
    assert len(parsed) == 6
    for governance, table in zip(parsed, RUN_SHAPES, strict=True):
        assert governance.as_dict() == table.as_dict()


def test_run_shape_arithmetic_and_timer_unit() -> None:
    for shape in RUN_SHAPES:
        assert shape.warmup_total == shape.warmup_per_process * shape.processes
        assert shape.measured_total == shape.measured_per_process * shape.processes
        if shape.temperature == "cold":
            assert (shape.warmup_total, shape.measured_per_process, shape.concurrency) == (0, 1, 1)
    assert {(s.profile, s.temperature) for s in RUN_SHAPES} == {
        (p, t) for p in governance_table.PROFILES for t in governance_table.TEMPERATURES
    }
    assert governance_table.TIMER_UNIT == "ns"


def test_run_shape_lookup_refuses_an_unknown_row() -> None:
    assert governance_table.run_shape("default", "warm").concurrency == 4
    with pytest.raises(KeyError):
        governance_table.run_shape("huge", "warm")


_BOUND = re.compile(
    r"\| (p50|p95|p99) \| `abs\(\1_A - \1_B\) <= max\(([\d.]+)% \* min\(\1_A, \1_B\), ([\d.]+) ms\)` \|"
)
_DISTANCE = re.compile(r"\| Histogram distance \| `D <= ([\d.]+)` \|")
_BUDGET = re.compile(r"\| ([^|]+) \| `<= ([\d,]+) ms` \| `<= ([\d,]+) ms` \| ([^|]+) \|")


def _bounds(rows: str) -> tuple[tuple[tuple[str, str, str], ...], str]:
    lines = rows.splitlines()
    bounds = []
    for line in lines[:3]:
        match = _BOUND.fullmatch(line)
        assert match, line
        bounds.append((match.group(1), match.group(2), match.group(3)))
    distance = _DISTANCE.fullmatch(lines[3])
    assert distance, lines[3]
    return tuple(bounds), distance.group(1)


@pytest.mark.parametrize("temperature, rows", [("warm", GOVERNANCE_WARM_ROWS), ("cold", GOVERNANCE_COLD_ROWS)])
def test_practical_equivalence_bounds_equal_the_governance_tables(temperature: str, rows: str) -> None:
    bounds, distance = _bounds(rows)
    table = governance_table.PRACTICAL_EQUIVALENCE[temperature]
    assert tuple((b.statistic, b.percent, b.floor_ms) for b in table) == bounds
    assert governance_table.HISTOGRAM_DISTANCE_LIMIT[temperature] == distance
    assert set(governance_table.PRACTICAL_EQUIVALENCE) == set(governance_table.TEMPERATURES)


def test_release_budgets_equal_the_governance_table() -> None:
    from tools.bench import surfaces

    parsed = []
    for line in GOVERNANCE_BUDGET_ROWS.splitlines():
        match = _BUDGET.fullmatch(line)
        assert match, line
        parsed.append((match.group(1).strip(), match.group(2).replace(",", ""), match.group(3).replace(",", ""), match.group(4).strip()))
    table = [(b.governance_surface, b.p95_ms, b.p99_ms, b.hard_condition) for b in governance_table.RELEASE_BUDGETS]
    assert table == parsed
    governed = [cls.name for cls in surfaces.UNIT_CLASSES if cls.kind == "governed_surface"]
    assert [b.unit for b in governance_table.RELEASE_BUDGETS] == governed
    assert governance_table.release_budget("microbench_compat_core_computation") is None
    assert "`default` warm profile" in GOVERNANCE_BUDGET_PROFILE
    assert governance_table.BUDGET_PROFILE == ("default", "warm")


PF10_RULE_R3 = """\
For reports A and B, compute cumulative histogram distance over every fixed edge except an edge that lies within the p50 practical-equivalence band of either report's p50. For warm profiles that band is abs(edge - p50_X) <= max(5% * p50_X, 0.25 ms); for cold profiles it is abs(edge - p50_X) <= max(10% * p50_X, 5 ms), for X in {A, B}:
D = max(abs(cumulative_A / N_A - cumulative_B / N_B)) over the remaining edges, and D = 0 when no edge remains.
Near the median, the cumulative difference at an edge measures the shift of the median, which the p50 bound governs.
"""
_R3_BANDS = re.compile(
    r"For warm profiles that band is abs\(edge - p50_X\) <= max\(([\d.]+)% \* p50_X, ([\d.]+) ms\); "
    r"for cold profiles it is abs\(edge - p50_X\) <= max\(([\d.]+)% \* p50_X, ([\d.]+) ms\), for X in \{A, B\}:"
)


def test_rule_r3_band_parameters_equal_the_p50_practical_equivalence_rows() -> None:
    match = _R3_BANDS.search(PF10_RULE_R3)
    assert match, PF10_RULE_R3
    parsed = {"warm": (match.group(1), match.group(2)), "cold": (match.group(3), match.group(4))}
    for temperature in governance_table.TEMPERATURES:
        row = governance_table.p50_equivalence(temperature)
        assert (row.percent, row.floor_ms) == parsed[temperature]
    assert "over the remaining edges, and D = 0 when no edge remains." in PF10_RULE_R3
    assert "except an edge that lies within the p50 practical-equivalence band of either report's p50" in PF10_RULE_R3
    with pytest.raises(KeyError):
        governance_table.p50_equivalence("tepid")


def test_release_comparator_rows_are_default_warm_and_cold() -> None:
    parsed = tuple(_parse_row(line) for line in GOVERNANCE_ROWS.splitlines())
    rows = governance_table.release_comparator_shapes(parsed)
    assert [(row.profile, row.temperature) for row in rows] == [("default", "warm"), ("default", "cold")]
    assert governance_table.release_comparator_shapes() == tuple(
        governance_table.run_shape(row.profile, row.temperature) for row in rows
    )


def test_release_check_alternates_default_rounds():
    from tools.bench import release_speed

    assert [role for _, _, role in release_speed.ORDER] == ["baseline", "candidate", "candidate", "baseline"] * 2 + [
        "baseline", "candidate"]
    assert governance_table.SLOW_FLOOR_NS == {"warm": 250_000, "cold": 5_000_000}
    assert governance_table.SLOW_RATIO == (11, 10)
    assert governance_table.SLOW_ROUNDS == 3
