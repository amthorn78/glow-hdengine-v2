"""S21 tests use whole nanoseconds at the two strict boundaries."""
import pytest

from tools.bench import release_speed as speed, stats


@pytest.mark.parametrize("temperature,floor", [("warm", 250_000), ("cold", 5_000_000)])
def test_both_strict_tests(temperature, floor):
    for baseline, difference, slow in (
        (floor * 10, floor, False), (floor * 20, floor * 2, False),
        (floor * 20, floor * 2 + 1, True), (floor * 20, floor + 1, False),
        (floor * 5, floor, False), (floor * 5, floor + 1, True),
        (floor * 10, floor + 1, True), (floor * 10, -1, False),
    ):
        assert speed.slow(baseline + difference, baseline, temperature)["slow"] is slow


def matrix():
    return {(n, role, unit, t): 100_000_000 for n, _, role in speed.ORDER for unit, t in speed.KEYS}


@pytest.mark.parametrize("surface,temp", speed.KEYS)
def test_three_of_five(surface, temp):
    values = matrix()
    for n in range(1, 6):
        values[n, "candidate", surface, temp] = 110_000_001
        result = speed.vote(values)
        assert len(result["comparisons"]) == 40 and len(result["votes"]) == 8
        assert result["failed"] is (n >= 3)


def test_dispersed_and_incomplete():
    values = matrix()
    for i, (unit, temp) in enumerate(speed.KEYS):
        values[i % 5 + 1, "candidate", unit, temp] *= 10
    assert not speed.vote(values)["failed"]
    values.popitem()
    with pytest.raises(ValueError):
        speed.vote(values)
    assert stats.percentiles([3, 3, 4, 5])["p50"]["ns"] == 3
    assert stats.percentiles([1] * 4999 + [10**9])["p99"]["ns"] == 1


@pytest.mark.parametrize("unit,p95,p99", zip(speed.UNITS, [75, 15, 300, 25], [150, 30, 750, 75]))
@pytest.mark.parametrize("name", ["p95", "p99"])
def test_warm_limits(unit, p95, p99, name):
    values = {"p95": {"ns": p95 * 10**6}, "p99": {"ns": p99 * 10**6}}
    assert not speed.limits(unit, values)[name]["failed"]
    values[name]["ns"] += 1
    assert speed.limits(unit, values)[name]["failed"]
