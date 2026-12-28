"""The release check's speed rule (``tools/bench/release_speed.py``)."""

from __future__ import annotations

import pytest

from tools.bench import governance_table, release_speed, surfaces

N = governance_table.RELEASE_ROUNDS
GOVERNED = [cls.name for cls in surfaces.UNIT_CLASSES if cls.kind == "governed_surface"]
TYPICAL = {"warm": 30_000_000, "cold": 900_000_000}


def _report(scale: float = 1.0, **changed: float) -> dict:
    """One series: every governed surface at its typical time times ``scale``, or its own factor."""

    return {"entries": [
        {"cache_temperature": t, "profile": "small", "result": "PASS", "surface": s,
         "statistics": {"percentiles": {"p50": {"ns": int(TYPICAL[t] * changed.get(f"{s}_{t}", scale))}}}}
        for s in GOVERNED for t in ("warm", "cold")]}


def test_an_unchanged_version_passes_and_every_surface_is_judged() -> None:
    result = release_speed.judge([(_report(), _report())] * N)
    assert (result["result"], result["slower"], len(result["checks"])) == ("PASS", [], 8)


def test_a_version_that_is_slower_every_time_is_caught_and_named() -> None:
    result = release_speed.judge([(_report(), _report(reader_dev_harness_cold=1.2))] * N)
    assert (result["result"], result["slower"]) == ("SLOWER", ["reader_dev_harness.cold"])


@pytest.mark.parametrize(("bad_rounds", "expected"), [(N // 2, "PASS"), (N // 2 + 1, "SLOWER")])
def test_only_more_than_half_of_the_rounds_decide(bad_rounds: int, expected: str) -> None:
    rounds = [(_report(), _report(5.0))] * bad_rounds + [(_report(), _report())] * (N - bad_rounds)
    assert release_speed.judge(rounds)["result"] == expected


def test_a_machine_that_slows_down_slows_both_and_decides_nothing() -> None:
    assert release_speed.judge([(_report(1 + i), _report(1 + i)) for i in range(N)])["result"] == "PASS"


def test_a_faster_version_passes() -> None:
    assert release_speed.judge([(_report(), _report(0.4))] * N)["result"] == "PASS"


@pytest.mark.parametrize(("temperature", "old_ns", "new_ns", "expected"), [
    ("cold", 100_000_000, 110_000_000, "PASS"),        # exactly 10%
    ("cold", 100_000_000, 110_000_001, "SLOWER"),
    ("cold", 10_000_000, 15_000_000, "PASS"),          # 50%, but only 5 ms
    ("warm", 20_000, 40_000, "PASS"),                  # twice as long, but 0.02 ms
    ("warm", 10_000_000, 11_000_001, "SLOWER"),
])
def test_both_limits_have_to_be_passed(temperature: str, old_ns: int, new_ns: int, expected: str) -> None:
    def one(ns: int) -> dict:
        report = _report()
        for entry in report["entries"]:
            if (entry["surface"], entry["cache_temperature"]) == (GOVERNED[0], temperature):
                entry["statistics"]["percentiles"]["p50"]["ns"] = ns
        return report
    assert release_speed.judge([(one(old_ns), one(new_ns))] * N)["result"] == expected


def test_a_missing_or_failed_surface_or_round_is_never_a_verdict() -> None:
    broken = _report()
    broken["entries"][0]["result"] = "FAIL"
    short = {"entries": _report()["entries"][1:]}
    for rounds in ([(_report(), broken)] * N, [(short, _report())] * N, [(_report(), _report())] * (N - 1), []):
        with pytest.raises(release_speed.RoundsInvalid):
            release_speed.judge(rounds)


def test_the_number_of_rounds_is_odd() -> None:
    assert N % 2 == 1
