"""HDE-EPIC044 WU-PR-03 criterion 1 and INV-11: the bench's run shapes and
histogram edges equal the HDE Governance text, field for field.

GOVERNANCE_ROWS and GOVERNANCE_EDGES are copied character for character from
PF04-Canon-HDE-Governance v2.8.15 in amthorn78/glow-docs: the six data rows of
§6.1.3's run-shape table and the edge line of §6.1.2.  The test parses that text;
it does not compare against a retyped copy of the numbers.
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
GOVERNANCE_EDGES = "`0.25, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 300, 500, 750, 1000, 2000, 5000`"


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


def test_histogram_edges_equal_the_governance_edge_line() -> None:
    edges = tuple(part.strip() for part in GOVERNANCE_EDGES.strip("`").split(","))
    assert edges == governance_table.HISTOGRAM_EDGES_MS
    assert len(edges) == 16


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
