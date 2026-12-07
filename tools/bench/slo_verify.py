"""``python -m tools.bench verify``: SLO verification of one bench report (HDE-EPIC044 WU-PR-05).

The ``slo_verify`` job (HDE-DIST004.3; HDE Governance Appendix C.4).  It reads one
report that ``run`` wrote or one output that ``compare`` wrote and states, item by
item, whether the run passes:

1. ``budgets``: every entry that carries a §6.2 budget block passes it.  An entry
   that the harness's own rule budgets (a ``default`` warm governed surface) and
   that carries none fails.  A report with no budgeted entry states the item as
   not applicable: budgets apply to the ``default`` warm profile only.
2. ``parity``: A3 and A4 in the same runs (``parity.result``).
3. ``transport``: the A7 spot checks (``transport.result``).
4. ``rails``: closed rails and zero network attempts in the parent and in the
   parity process.
5. ``comparisons``: every comparison ``compare`` appended passes; none is not
   applicable.
6. ``overall``: the stored ``overall_result`` equals the conjunction recomputed.

Every limit it reads was computed by the accepted comparator and budget code from
the one Governance table; this command adds no number and writes nothing.

Exit 0: no item failed; 1: an item failed; 5: a refusal (one value-free token on
stderr); 2: usage.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Mapping

from tools.bench import compare, governance_table, guard, report
from tools.bench.corpus import BenchRefusal

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_REFUSAL = 5
ITEMS = ("budgets", "parity", "transport", "rails", "comparisons", "overall")
PASS = "PASS"
FAIL = "FAIL"
NOT_APPLICABLE = "NOT_APPLICABLE"


def _budgets(entries: list[Mapping[str, Any]]) -> tuple[str, str]:
    budgeted = 0
    for entry in entries:
        required = (
            governance_table.release_budget(str(entry.get("surface"))) is not None
            and (entry.get("profile"), entry.get("cache_temperature")) == governance_table.BUDGET_PROFILE
        )
        block = entry.get("budget")
        if block is None:
            if required:
                return FAIL, "budget_missing"
            continue
        budgeted += 1
        if not isinstance(block, Mapping) or block.get("result") != PASS:
            return FAIL, "budget_failed"
    if budgeted == 0:
        return NOT_APPLICABLE, "no_budgeted_entry"
    return PASS, ""


def _rails(value: Mapping[str, Any]) -> tuple[str, str]:
    rails = (value.get("comparability") or {}).get("rails") or {}
    parent = (value.get("provenance") or {}).get("parent_guard_attempts")
    parity_attempts = ((value.get("parity") or {}).get("network_guard") or {}).get("attempts")
    if rails.get("rails_state") != "closed":
        return FAIL, "rails_not_closed"
    if parent != 0 or parity_attempts != 0:
        return FAIL, "network_attempts"
    return PASS, ""


def _comparisons(value: Mapping[str, Any]) -> tuple[str, str]:
    comparisons = value.get("comparisons") or []
    if not comparisons:
        return NOT_APPLICABLE, "no_comparison"
    if all(isinstance(c, Mapping) and c.get("result") == PASS for c in comparisons):
        return PASS, ""
    return FAIL, "comparison_failed"


def _overall(value: Mapping[str, Any]) -> tuple[str, str]:
    stored = value.get("overall_result")
    if stored != report.overall_result(value):
        return FAIL, "overall_result_inconsistent"
    if stored != PASS:
        return FAIL, "overall_result_failed"
    return PASS, ""


def items(value: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """(item, result, reason) for each item, in Appendix C.4's order."""

    entries = [entry for entry in value.get("entries") or [] if isinstance(entry, Mapping)]
    results = {
        "budgets": _budgets(entries),
        "parity": (PASS, "") if (value.get("parity") or {}).get("result") == PASS else (FAIL, "parity_failed"),
        "transport": (PASS, "") if (value.get("transport") or {}).get("result") == PASS else (FAIL, "transport_failed"),
        "rails": _rails(value),
        "comparisons": _comparisons(value),
        "overall": _overall(value),
    }
    return [(name, *results[name]) for name in ITEMS]


def command(path: Path) -> int:
    """Verify one report; print one line per item and the result."""

    from engine.runtime.determinism_env import DeterminismEnvError, ensure_determinism_env

    guard.install()
    try:
        try:
            ensure_determinism_env()
        except DeterminismEnvError:
            raise BenchRefusal("BENCH_ENV_PINS_MISMATCH") from None
        try:
            value, _sha = compare.load(path)
        except BenchRefusal:
            raise BenchRefusal("BENCH_VERIFY_INPUT_INVALID") from None
    except BenchRefusal as refusal:
        print(refusal.code, file=sys.stderr)
        return EXIT_REFUSAL
    failed = False
    for name, result, reason in items(value):
        print(f"SLO_VERIFY:{name}:{result}" + (f":{reason}" if reason else ""))
        failed = failed or result == FAIL
    print(f"SLO_VERIFY:{FAIL if failed else PASS}")
    return EXIT_FAIL if failed else EXIT_PASS
