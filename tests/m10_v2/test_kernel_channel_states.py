"""HDE-EPIC043 WU-PR-01 acceptance 1: the exhaustive channel-state table (HDE-CONJ010.1).

``CONFORMANCE`` is HDE Math Spec §6.1, "Complete endpoint conformance table",
CS-01 to CS-16, copied by hand. It is this file's only source of expected states
and owners: nothing here is computed by, or copied from, scoring code. A change
to a row is reviewed against the Math Spec, because nothing else can check it.

For each of the 36 Channels every row is scored, in both orders and with three
pairs of pad Gates, and the complete result of all 36 Channels is compared. A pad
keeps each mask a nonempty Gate set (HDE Math Spec §5.2.1). It shares no Channel
with the endpoints or with the other pad, so it changes no state; but it decides
which mask is lower, so both owners, ``member_lo`` and ``member_hi``, are shown.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine.magic10_v2.kernel import CHANNEL_STATES, MEMBERS, compute_kernel

ROOT = Path(__file__).resolve().parents[2]
TOPOLOGY = {
    row["id"]: tuple(row["gates"])
    for row in json.loads((ROOT / "catalog/channels_v1.json").read_bytes())["channels"]
}
CHANNEL_IDS = tuple(TOPOLOGY)
# Case, A endpoints, B endpoints (lower Gate, then higher Gate), state, full owner.
CONFORMANCE = (
    ("CS-01", "00", "00", "none", None),
    ("CS-02", "00", "10", "none", None),
    ("CS-03", "00", "01", "none", None),
    ("CS-04", "00", "11", "dominance", "B"),
    ("CS-05", "10", "00", "none", None),
    ("CS-06", "10", "10", "none", None),
    ("CS-07", "10", "01", "electromagnetic", None),
    ("CS-08", "10", "11", "compromise", "B"),
    ("CS-09", "01", "00", "none", None),
    ("CS-10", "01", "10", "electromagnetic", None),
    ("CS-11", "01", "01", "none", None),
    ("CS-12", "01", "11", "compromise", "B"),
    ("CS-13", "11", "00", "dominance", "A"),
    ("CS-14", "11", "10", "compromise", "A"),
    ("CS-15", "11", "01", "compromise", "A"),
    ("CS-16", "11", "11", "companionship", None),
)
BY_ENDPOINTS = {(a, b): (state, owner) for _, a, b, state, owner in CONFORMANCE}


def _mask(gates: set[int]) -> int:
    return sum(1 << (gate - 1) for gate in gates)


def _expected(gates_a: set[int], gates_b: set[int]) -> tuple[tuple[str, str, str | None], ...]:
    """All 36 rows for two Gate sets, from the table and the Channel catalog alone."""
    a_is_lower = _mask(gates_a) < _mask(gates_b)
    rows = []
    for channel_id, (low, high) in TOPOLOGY.items():
        a, b = (f"{int(low in gates)}{int(high in gates)}" for gates in (gates_a, gates_b))
        state, owner = BY_ENDPOINTS[a, b]
        if owner is not None:
            owner = "member_lo" if (owner == "A") == a_is_lower else "member_hi"
        rows.append((channel_id, state, owner))
    return tuple(rows)


def _joined(*gates: int) -> set[int]:
    """The Gates and every Gate that shares a Channel with one of them."""
    return set(gates) | {gate for pair in TOPOLOGY.values() if set(gates) & set(pair) for gate in pair}


def _pads(low: int, high: int) -> tuple[int, int]:
    """The lowest and the highest Gate that share no Channel with the endpoints or with each other."""
    free = [gate for gate in range(1, 65) if gate not in _joined(low, high)]
    return free[0], max(gate for gate in free if gate not in _joined(free[0]))


def test_the_table_is_complete_and_symmetric() -> None:
    patterns = ("00", "10", "01", "11")
    assert [case for case, *_ in CONFORMANCE] == [f"CS-{number:02d}" for number in range(1, 17)]
    assert [(a, b) for _, a, b, _, _ in CONFORMANCE] == [(a, b) for a in patterns for b in patterns]
    for (a, b), (state, owner) in BY_ENDPOINTS.items():
        assert BY_ENDPOINTS[b, a] == (state, {"A": "B", "B": "A", None: None}[owner])
    assert {state for state, _ in BY_ENDPOINTS.values()} == set(CHANNEL_STATES)


def test_channel_roster_matches_the_bundle(v2_bundle) -> None:
    assert [(key, tuple(row.gates)) for key, row in v2_bundle.registry.channels.items()] == list(TOPOLOGY.items())
    assert len(CHANNEL_IDS) == 36 and all(low < high for low, high in TOPOLOGY.values())


@pytest.mark.parametrize("channel_id", CHANNEL_IDS)
def test_exhaustive_channel_state_table(v2_bundle, channel_id: str) -> None:
    low, high = TOPOLOGY[channel_id]
    pad_low, pad_high = _pads(low, high)
    seen = set()
    for pad_a, pad_b in ((pad_low, pad_low), (pad_low, pad_high), (pad_high, pad_low)):
        for case, a, b, _, _ in CONFORMANCE:
            gates_a = {pad_a} | {gate for gate, held in zip((low, high), a) if held == "1"}
            gates_b = {pad_b} | {gate for gate, held in zip((low, high), b) if held == "1"}
            result = compute_kernel(_mask(gates_a), _mask(gates_b), v2_bundle)
            assert result == compute_kernel(_mask(gates_b), _mask(gates_a), v2_bundle), case
            rows = tuple((row.channel_id, row.state, row.owner) for row in result.channels)
            assert rows == _expected(gates_a, gates_b), (case, pad_a, pad_b)
            seen.update(row[1:] for row in rows if row[0] == channel_id)
    expected = {("none", None), ("companionship", None), ("electromagnetic", None)} | {
        (state, member) for state in ("dominance", "compromise") for member in MEMBERS
    }
    if high == 64:
        # Channel 47-64 only: Gate 64 is the highest bit, so in a dominance its holder's mask is never the lower one.
        expected.remove(("dominance", "member_lo"))
    assert seen == expected


def test_channel_states_shape(v2_bundle, mask_of) -> None:
    result = compute_kernel(mask_of(1, 8, 20), mask_of(8, 34, 57), v2_bundle)
    assert tuple(entry.channel_id for entry in result.channels) == CHANNEL_IDS
    assert all(entry.state in CHANNEL_STATES for entry in result.channels)
    assert all(entry.owner is None or entry.owner in MEMBERS for entry in result.channels)
