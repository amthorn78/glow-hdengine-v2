"""HDE-EPIC044 WU-PR-12 acceptance items 2 and 3 (INV-11; C-05): the seven alert
files and the dashboard definition under ``artifacts/ops/alerts/`` hold every
threshold, window and target as HDE Governance §6.2 states it, each in one owning
field, and no other number; each alert class is ``wired`` with a named signal
source or ``not_wired`` with a reason.

GOVERNANCE_MATRIX_ROWS, GOVERNANCE_INSUFFICIENT_DATA, GOVERNANCE_ERROR_BUDGET,
GOVERNANCE_ALERT_BULLETS and GOVERNANCE_DASHBOARD_ITEMS are copied character for
character from PF04-Canon-HDE-Governance v2.8.15 in amthorn78/glow-docs, §6.2
("Initial service SLO target matrix", the sentence after it, "Error budget and
alert policy" and "Required dashboard binding"); trailing Markdown line-break
spaces are not copied. The tests parse that text; they do not compare against a
retyped copy of the numbers. The validator is applied to the committed files and,
for the FAIL cases, to changed copies of them.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from engine.ops import metrics_vocabulary as vocabulary
from tools.bench import governance_table
from tools.bench import report as bench_report
from tools.evidence.update_evidence_index import DECLARED_EVIDENCE_FAMILIES

ROOT = Path(__file__).resolve().parents[2]
ALERTS_DIR = "artifacts/ops/alerts"
BURN_FILE = "reader_availability_burn_rate.json"
DASHBOARD_FILE = "dashboard_hde_production.json"

GOVERNANCE_MATRIX_ROWS = """\
| Valid eligible Reader requests reaching the service | Availability at least `99.5%` | Rolling 28 days | 1,000 eligible requests | Timeout, 5xx, malformed success, wrong or incomplete compatibility result, or missing required response bytes. Client-caused validation and authorization failures are excluded. |
| Reader full success response | p95 `<= 300 ms`; p99 `<= 750 ms` | Rolling 28 days and per-release canary | 1,000 successful responses | Successful response over the applicable latency target. Errors are tracked separately and never used to make latency appear faster. |
| Reader conditional `304` and `HEAD` success | p95 `<= 100 ms`; p99 `<= 250 ms` | Rolling 28 days and per-release canary | 1,000 successful conditional and HEAD responses combined, with a separate method breakdown visible | Successful conditional or HEAD response over target. |
| Internal Compat success surface | p95 `<= 200 ms`; p99 `<= 500 ms` | Rolling 28 days where enabled; otherwise controlled environment | 1,000 successful responses | Successful response over target or any incomplete ten-category internal result. |
| `/internal/version` success | p95 `<= 50 ms`; p99 `<= 100 ms` | Rolling 28 days | 1,000 successful responses | Successful response over target or identity mismatch. |
| Closed-rails refusal at the canonical refusal probe | p95 `<= 50 ms`; p99 `<= 100 ms` | Rolling 28 days where exercised; otherwise controlled evidence run | 1,000 refusals for SLO status | Refusal over target, external-I/O attempt, malformed typed refusal, or nonconforming seven-key log. |
"""
GOVERNANCE_INSUFFICIENT_DATA = "When a production population has fewer than its minimum observations, report `insufficient data`, neither `PASS` nor `FAIL`. Controlled default-profile benchmark evidence governs release decisions until representative production volume exists, but it does not establish production SLO attainment."
GOVERNANCE_ERROR_BUDGET = "The `99.5%` Reader availability objective creates a `0.5%` request error budget over the rolling 28-day window."
GOVERNANCE_ALERT_BULLETS = """\
* Burn rate at least `14.4x` over both a 1-hour window and its 5-minute confirmation window triggers an urgent page or automated canary stop.
* Burn rate at least `6x` over both a 6-hour window and its 30-minute confirmation window triggers an urgent page.
* Burn rate at least `1x` over 3 days creates an investigation ticket.
"""
GOVERNANCE_DASHBOARD_ITEMS = """\
1. the active deployment artifact reference and manifest-derived `release_id` as separate values;
2. Reader eligible-request volume, availability, error-budget remaining, and burn rate;
3. successful and failed request latency separately, with p50, p95, p99, and the §6.1 fixed histogram buckets;
4. Reader full-success, conditional and HEAD, Compat, `/internal/version`, and refusal populations separately;
5. Engine Core, Presenter, Reader, and Narrative Selection Router benchmark budgets and last-known-good comparisons;
6. error classes using bounded enums;
7. saturation signals available from the selected infrastructure, including worker, CPU, memory, database-pool, or queue pressure where available, without fabricating an unavailable signal;
8. the 5-minute, 30-minute, 1-hour, 6-hour, 3-day, and rolling 28-day views used by the burn policy; and
9. annotations for promotions, canary changes, rollbacks, and target-version changes.
"""

# The closed schemas (plan v1.0 §6.7).
ALERT_KEYS = {"schema", "alert_class", "canon", "state", "reason", "signal", "condition", "labels", "preconditions", "nonclaims"}
SIGNAL_KEYS = {"source", "selector", "measure"}
SELECTOR_KEYS = {
    "service_request_line": {"route"},
    "platform_http_metrics": {"path", "method"},
    "ci_result": {"workflow", "event", "commands"},
}
CONDITION_KEYS = {
    "burn_rate": {"kind", "objective", "error_budget_percent", "minimum_data", "rules"},
    "policy_reference": {"kind", "policy_file", "scope"},
    "any_failure": {"kind", "scope"},
}
RULE_KEYS = {"burn_rate", "window", "confirmation_window", "action"}
DASHBOARD_KEYS = {"schema", "dashboard", "canon", "environment", "items", "populations", "panels_not_available", "insufficient_data", "preconditions", "nonclaims"}
ITEM_KEYS = {"item", "governance_text", "state", "sources", "reason"}
ITEM_EXTRA_KEYS = {"2": {"reference"}, "3": {"histogram_edges_ref"}, "5": {"bench_report"}, "8": {"views"}, "9": {"annotations"}}
SOURCE_KEYS = {"source", "selector", "fields"}
ALERT_SOURCES = {"platform_http_metrics", "platform_service_metrics", "service_request_line", "ci_result", "bench_report"}
DASHBOARD_SOURCES = ALERT_SOURCES | {"platform_deployment", "internal_version"}
POPULATION_KEYS = {"population", "state", "selector", "targets", "window", "minimum_data", "failure_counted_as", "reference", "reason"}
BENCH_KEYS = {"path_pattern", "schema", "surfaces", "budgets_ref"}
PANELS = ("server_cache", "circuit_breaker", "a7_header_health", "core_presenter_router_production_timing", "rate_limit_outcomes", "bodygraph_ingest")
WINDOW_TOKENS = ("5m", "30m", "1h", "6h", "3d", "28d")
LINE_LABELS = {"route", "outcome", "rails_state"}

# Item 3 (plan v1.0 §6.8): the state of each class.
EXPECTED_STATES = {
    "reader_availability_burn_rate.json": "wired",
    "http_5xx_spike.json": "wired",
    "evidence_index_failure.json": "wired",
    "vendor_429_spike.json": "not_wired",
    "a7_header_health.json": "not_wired",
    "circuit_breaker_activation.json": "not_wired",
    "cache_budget.json": "not_wired",
}
POPULATION_STATES = ("served", "served", "not_served", "not_served", "served", "served")

# Free text never compared verbatim with Governance carries no digit outside these
# identifier tokens, so no threshold can be written into prose (plan v1.0 T2-5).
_ALLOWED_TOKENS = re.compile(
    "|".join(
        [
            r"§\d+(?:\.\d+)*",
            r"\bPF\d+(?:\.\d+)?",
            r"\bHDE-[A-Z]+\d+(?:\.\d+)*",
            r"\bWU-(?:PR|OPS|DOC)-\d+",
            r"\b[A-Z]{1,3}-\d+\b",
            r"\b[2-5]xx\b",
            r"\b429\b",
            r"\bA[3-7]\b",
            r"[\w./<>-]+\.(?:json|py|sh|yml|md)\b",
            *(re.escape(route) for route in vocabulary.ROUTE_CLASSES),
        ]
    )
)
_FREE_TEXT_KEYS = {"reason", "nonclaims", "preconditions", "scope", "canon"}


def _token(amount: str, unit: str) -> str:
    return f"{amount}{unit[0]}"


def _governance():
    """The Governance values, parsed from the copied text."""

    rows = []
    for line in GOVERNANCE_MATRIX_ROWS.splitlines():
        population, objective, window, minimum, failure = [cell.strip() for cell in line.strip().strip("|").split("|")]
        count, unit = re.fullmatch(r"([\d,]+) (.+)", minimum).groups()
        row = {"population": population, "window": window, "minimum": {"count": count.replace(",", ""), "unit": unit}, "failure": failure}
        latency = re.fullmatch(r"p95 `<= (\d+) ms`; p99 `<= (\d+) ms`", objective)
        if latency:
            row["targets"] = {"p95_ms": latency.group(1), "p99_ms": latency.group(2)}
        else:
            row["availability"] = re.fullmatch(r"Availability at least `([\d.]+)%`", objective).group(1)
            row["window_token"] = _token(*re.fullmatch(r"Rolling (\d+) (day)s", window).groups())
        rows.append(row)
    budget = re.fullmatch(
        r"The `([\d.]+)%` Reader availability objective creates a `([\d.]+)%` request error budget over the rolling (\d+)-(day) window\.",
        GOVERNANCE_ERROR_BUDGET,
    )
    rules = []
    for line in GOVERNANCE_ALERT_BULLETS.splitlines():
        two = re.fullmatch(
            r"\* Burn rate at least `([\d.]+)x` over both a (\d+)-(hour|minute) window and its (\d+)-(hour|minute) confirmation window triggers an? (.+)\.",
            line,
        )
        if two:
            rate, w, wu, c, cu, action = two.groups()
            rules.append({"burn_rate": rate, "window": _token(w, wu), "confirmation_window": _token(c, cu), "action": action})
            continue
        rate, w, action = re.fullmatch(r"\* Burn rate at least `([\d.]+)x` over (\d+) days creates an? (.+)\.", line).groups()
        rules.append({"burn_rate": rate, "window": _token(w, "day"), "confirmation_window": None, "action": action})
    items = [re.fullmatch(r"(\d)\. (.+)", line).groups() for line in GOVERNANCE_DASHBOARD_ITEMS.splitlines()]
    views = [_token(n, u) for n, u in re.findall(r"(\d+)-(minute|hour|day)", items[7][1])]
    return {
        "rows": rows,
        "availability": budget.group(1),
        "error_budget": budget.group(2),
        "budget_window": _token(budget.group(3), budget.group(4)),
        "rules": rules,
        "items": items,
        "views": views,
        "insufficient_data": GOVERNANCE_INSUFFICIENT_DATA.split(". ")[0] + ".",
    }


GOVERNANCE = _governance()


def _family_files() -> list[str]:
    return [path.rsplit("/", 1)[-1] for _key, path in DECLARED_EVIDENCE_FAMILIES["alerts"]]


def _raw(name: str) -> str:
    return (ROOT / ALERTS_DIR / name).read_text(encoding="utf-8")


def _strict_pairs(pairs):
    keys = [key for key, _value in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError(f"duplicate key in {keys}")
    return dict(pairs)


def _load_all() -> dict[str, dict]:
    return {name: json.loads(_raw(name), object_pairs_hook=_strict_pairs) for name in _family_files()}


def _walk(value, path=()):
    yield path, value
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _walk(item, (*path, key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _walk(item, (*path, index))


def _free_text_problems(name: str, obj: dict) -> list[str]:
    problems = []
    for path, value in _walk(obj):
        if not isinstance(value, str):
            continue
        keys = {part for part in path if isinstance(part, str)}
        if not (keys & _FREE_TEXT_KEYS or "measure" in keys):
            continue
        if re.search(r"\d", _ALLOWED_TOKENS.sub("", value)):
            problems.append(f"{name}:free_text_number:{'/'.join(map(str, path))}")
    return problems


def _alert_problems(name: str, obj: dict) -> list[str]:
    problems = []
    if set(obj) != ALERT_KEYS:
        return [f"{name}:keys"]
    if obj["schema"] != "hde_alert_definition.v1" or obj["alert_class"] != name.removesuffix(".json"):
        problems.append(f"{name}:identity")
    if not obj["canon"] or not all(isinstance(entry, str) and entry for entry in obj["canon"]):
        problems.append(f"{name}:canon")
    if obj["state"] != EXPECTED_STATES[name]:
        problems.append(f"{name}:state")
    if obj["state"] == "not_wired":
        if not obj["reason"] or obj["signal"] is not None or obj["condition"] is not None or obj["labels"] or obj["preconditions"]:
            problems.append(f"{name}:not_wired_shape")
        return problems
    if obj["reason"] is not None or not isinstance(obj["signal"], dict) or not isinstance(obj["condition"], dict):
        return [*problems, f"{name}:wired_shape"]
    signal = obj["signal"]
    if set(signal) != SIGNAL_KEYS or signal["source"] not in ALERT_SOURCES:
        return [*problems, f"{name}:signal"]
    if set(signal["selector"]) != SELECTOR_KEYS.get(signal["source"], set()):
        problems.append(f"{name}:selector")
    route = signal["selector"].get("route")
    if signal["source"] == "service_request_line" and route not in vocabulary.ROUTE_CLASSES:
        problems.append(f"{name}:route")
    if not signal["measure"] or not set(signal["measure"]) <= {"eligible", "failure"}:
        problems.append(f"{name}:measure")
    for label in obj["labels"]:
        if label not in vocabulary.LABELS or label in vocabulary.NOT_METRIC_LABELS or label not in LINE_LABELS:
            problems.append(f"{name}:label:{label}")
    if bool(obj["labels"]) != (signal["source"] == "service_request_line"):
        problems.append(f"{name}:labels_source")
    condition = obj["condition"]
    if set(condition) != CONDITION_KEYS.get(condition.get("kind"), set()):
        return [*problems, f"{name}:condition_keys"]
    if condition["kind"] == "policy_reference" and condition["policy_file"] != BURN_FILE:
        problems.append(f"{name}:policy_file")
    if condition["kind"] == "burn_rate":
        if name != BURN_FILE:
            problems.append(f"{name}:burn_owner")
        expected_objective = {"availability_percent": GOVERNANCE["availability"], "window": GOVERNANCE["budget_window"]}
        row = GOVERNANCE["rows"][0]
        if condition["objective"] != expected_objective or row["availability"] != GOVERNANCE["availability"]:
            problems.append(f"{name}:objective")
        if row["window_token"] != GOVERNANCE["budget_window"]:
            problems.append(f"{name}:window")
        if condition["error_budget_percent"] != GOVERNANCE["error_budget"]:
            problems.append(f"{name}:error_budget")
        if condition["minimum_data"] != {**row["minimum"], "below": "insufficient data"}:
            problems.append(f"{name}:minimum_data")
        if any(set(rule) != RULE_KEYS for rule in condition["rules"]) or condition["rules"] != GOVERNANCE["rules"]:
            problems.append(f"{name}:rules")
    return problems


def _dashboard_problems(obj: dict) -> list[str]:
    name = DASHBOARD_FILE
    if set(obj) != DASHBOARD_KEYS:
        return [f"{name}:keys"]
    problems = []
    if (obj["schema"], obj["dashboard"], obj["environment"]) != ("hde_dashboard_definition.v1", "dashboard_hde_production", "production"):
        problems.append(f"{name}:identity")
    if obj["insufficient_data"] != GOVERNANCE["insufficient_data"]:
        problems.append(f"{name}:insufficient_data")
    items = obj["items"]
    if [item.get("item") for item in items] != [number for number, _text in GOVERNANCE["items"]]:
        return [*problems, f"{name}:items_order"]
    for item, (number, text) in zip(items, GOVERNANCE["items"]):
        if set(item) != ITEM_KEYS | ITEM_EXTRA_KEYS.get(number, set()):
            problems.append(f"{name}:item{number}:keys")
            continue
        if item["governance_text"] != text:
            problems.append(f"{name}:item{number}:text")
        if item["state"] not in {"available", "partial", "not_available"}:
            problems.append(f"{name}:item{number}:state")
        if item["state"] != "available" and not item["reason"]:
            problems.append(f"{name}:item{number}:reason")
        if not (item["sources"] or item["reason"]):
            problems.append(f"{name}:item{number}:content")
        for source in item["sources"]:
            if set(source) != SOURCE_KEYS or source["source"] not in DASHBOARD_SOURCES or not source["fields"]:
                problems.append(f"{name}:item{number}:source")
            route = source.get("selector", {}).get("route")
            if route is not None and route not in vocabulary.ROUTE_CLASSES:
                problems.append(f"{name}:item{number}:route")
    if items[1]["reference"] != BURN_FILE:
        problems.append(f"{name}:item2:reference")
    if items[7]["views"] != GOVERNANCE["views"]:
        problems.append(f"{name}:item8:views")
    populations = obj["populations"]
    if [p.get("population") for p in populations] != [row["population"] for row in GOVERNANCE["rows"]]:
        return [*problems, f"{name}:populations_order"]
    for index, (population, row, state) in enumerate(zip(populations, GOVERNANCE["rows"], POPULATION_STATES)):
        label = f"{name}:population{index + 1}"
        if set(population) != POPULATION_KEYS or population["state"] != state:
            problems.append(f"{label}:shape")
            continue
        if state == "not_served":
            if not population["reason"] or any(population[key] is not None for key in ("selector", "targets", "window", "minimum_data", "failure_counted_as", "reference")):
                problems.append(f"{label}:not_served")
            continue
        if population["failure_counted_as"] != row["failure"]:
            problems.append(f"{label}:failure")
        if index == 0:
            if population["reference"] != BURN_FILE or any(population[key] is not None for key in ("selector", "targets", "window", "minimum_data")):
                problems.append(f"{label}:reference")
            continue
        selector = population["selector"]
        if not isinstance(selector, dict) or set(selector) != {"route", "status"} or selector["route"] not in vocabulary.ROUTE_CLASSES or selector["status"] not in {"200", "503"}:
            problems.append(f"{label}:selector")
        if population["targets"] != row["targets"]:
            problems.append(f"{label}:targets")
        if population["window"] != row["window"]:
            problems.append(f"{label}:window")
        if population["minimum_data"] != row["minimum"]:
            problems.append(f"{label}:minimum_data")
    panels = obj["panels_not_available"]
    if [panel.get("panel") for panel in panels] != list(PANELS) or any(set(p) != {"panel", "reason"} or not p["reason"] for p in panels):
        problems.append(f"{name}:panels")
    bench = items[4]["bench_report"]
    if set(bench) != BENCH_KEYS:
        problems.append(f"{name}:item5:bench_keys")
    return problems


def _numbers_by_file(name: str, obj: dict) -> set[str]:
    """Numeric strings anywhere in ``obj``, except an item's identifier ("1" to "9"),
    which ``_dashboard_problems`` pins by order."""

    return {
        value
        for path, value in _walk(obj)
        if isinstance(value, str) and re.fullmatch(r"\d+(?:\.\d+)?", value) and path[-1:] != ("item",)
    }


# Each Governance value has one owning file (plan v1.0 §6.10); the selector statuses
# are the dashboard's closed status values.
OWNED_NUMBERS = {
    BURN_FILE: {GOVERNANCE["availability"], GOVERNANCE["error_budget"], GOVERNANCE["rows"][0]["minimum"]["count"], *(r["burn_rate"] for r in GOVERNANCE["rules"])},
    DASHBOARD_FILE: {
        *(value for row in (GOVERNANCE["rows"][1], GOVERNANCE["rows"][4], GOVERNANCE["rows"][5]) for value in row["targets"].values()),
        GOVERNANCE["rows"][1]["minimum"]["count"],
        "200",
        "503",
    },
}


def validate(definitions: dict[str, dict]) -> list[str]:
    """Every problem the definitions have; an empty list when they hold."""

    problems = []
    for name, obj in definitions.items():
        for path, value in _walk(obj):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                problems.append(f"{name}:json_number:{'/'.join(map(str, path))}")
        problems += _free_text_problems(name, obj)
        problems += _dashboard_problems(obj) if name == DASHBOARD_FILE else _alert_problems(name, obj)
        if _numbers_by_file(name, obj) != OWNED_NUMBERS.get(name, set()):
            problems.append(f"{name}:numbers:{sorted(_numbers_by_file(name, obj) ^ OWNED_NUMBERS.get(name, set()))}")
    for obj in definitions.values():
        for _path, value in _walk(obj):
            if isinstance(value, dict) and set(value) == {"burn_rate", "window", "confirmation_window", "action"}:
                if value["window"] not in WINDOW_TOKENS or value["confirmation_window"] not in (*WINDOW_TOKENS, None):
                    problems.append("window_token")
    return problems


def test_the_eight_files_are_the_declared_family_in_canonical_form():
    """T2-1: exactly the updater's declared alerts family, canonical JSON, no duplicate key."""

    files = _family_files()
    assert sorted(files) == sorted(path.name for path in (ROOT / ALERTS_DIR).glob("*.json"))
    assert len(files) == 8 and DASHBOARD_FILE in files and set(EXPECTED_STATES) == set(files) - {DASHBOARD_FILE}
    for name, obj in _load_all().items():
        assert _raw(name) == json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", name


def test_the_definitions_hold_every_governance_value_and_no_other_number():
    """T2-2 to T2-5, T2-7 to T2-9: the committed files pass the validator."""

    assert validate(_load_all()) == []


def test_the_governance_text_parses_to_the_expected_shape():
    assert len(GOVERNANCE["rows"]) == 6 and len(GOVERNANCE["rules"]) == 3 and len(GOVERNANCE["items"]) == 9
    assert GOVERNANCE["views"] == list(WINDOW_TOKENS)


def _changed(change):
    definitions = copy.deepcopy(_load_all())
    change(definitions)
    return validate(definitions)


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda d: d[BURN_FILE]["condition"]["rules"][0].update(burn_rate="14"), id="changed_threshold"),
        pytest.param(lambda d: d[BURN_FILE]["condition"]["rules"][1].update(window="12h"), id="changed_window"),
        pytest.param(lambda d: d[BURN_FILE]["condition"]["objective"].update(availability_percent="99.9"), id="changed_objective"),
        pytest.param(lambda d: d[DASHBOARD_FILE]["populations"][1]["targets"].update(p95_ms="350"), id="changed_target"),
        pytest.param(lambda d: d[DASHBOARD_FILE]["items"][7]["views"].pop(), id="dropped_view"),
        pytest.param(lambda d: d["http_5xx_spike.json"]["condition"].update(threshold="10"), id="added_numeric_field"),
        pytest.param(lambda d: d["http_5xx_spike.json"].update(reason=None, nonclaims=["page above 10 per minute"]), id="free_text_number"),
        pytest.param(lambda d: d["cache_budget.json"].update(state="wired"), id="changed_state"),
        pytest.param(lambda d: d[BURN_FILE]["condition"]["minimum_data"].update(count=1000), id="json_number"),
        pytest.param(lambda d: d[DASHBOARD_FILE]["populations"][4].update(window="Rolling 7 days"), id="changed_population_window"),
    ],
)
def test_each_change_from_governance_fails(change):
    """T2-6: a changed value, an added number or a number in free text fails."""

    assert _changed(change) != []


def test_wired_classes_name_a_signal_source_and_not_wired_classes_a_reason():
    """T2-7 and T2-11 (item 3): the states of plan v1.0 §6.8; no file claims an A7
    result or a 429 signal."""

    definitions = _load_all()
    for name, state in EXPECTED_STATES.items():
        obj = definitions[name]
        assert obj["state"] == state, name
        if state == "wired":
            assert obj["signal"]["source"] in ALERT_SOURCES and obj["reason"] is None
        else:
            assert obj["reason"] and obj["signal"] is None and obj["condition"] is None
    for name in ("a7_header_health.json", "vendor_429_spike.json"):
        assert definitions[name]["state"] == "not_wired" and definitions[name]["signal"] is None


def test_labels_and_routes_come_from_the_vocabulary():
    """T2-8."""

    definitions = _load_all()
    burn = definitions[BURN_FILE]
    assert set(burn["labels"]) <= LINE_LABELS <= set(vocabulary.LABELS)
    assert burn["signal"]["selector"]["route"] in vocabulary.ROUTE_CLASSES
    for _path, value in _walk(definitions):
        if isinstance(value, dict) and "route" in value and isinstance(value["route"], str):
            assert value["route"] in vocabulary.ROUTE_CLASSES


def test_the_bench_report_item_names_fields_the_report_defines():
    """T2-10: item 5 reads fields tools/bench/report.py and compare.py write, under
    the report schema; item 3's edge reference and item 5's budget reference resolve."""

    item5 = _load_all()[DASHBOARD_FILE]["items"][4]
    bench = item5["bench_report"]
    assert bench["schema"] == bench_report.REPORT_SCHEMA
    assert bench["surfaces"] == [budget.unit for budget in governance_table.RELEASE_BUDGETS]
    assert bench["budgets_ref"] == "tools/bench/governance_table.py RELEASE_BUDGETS"
    report_source = (ROOT / "tools" / "bench" / "report.py").read_text(encoding="utf-8")
    compare_source = (ROOT / "tools" / "bench" / "compare.py").read_text(encoding="utf-8")
    entry_fields = set(bench_report.REQUIRED_ENTRY_FIELDS) | set(bench_report._STATISTICS_FIELDS)
    for field in item5["sources"][0]["fields"]:
        if field.startswith("entries[]."):
            name = field.removeprefix("entries[].")
            assert name in entry_fields or f'"{name}"' in report_source, field
        elif field.startswith("comparisons[]."):
            assert '"comparisons"' in compare_source and '"result"' in compare_source, field
        else:
            assert field in bench_report.REQUIRED_RUN_FIELDS, field
    item3 = _load_all()[DASHBOARD_FILE]["items"][2]
    module, attribute = item3["histogram_edges_ref"].split(" ")
    assert module == "engine/ops/metrics_vocabulary.py" and getattr(vocabulary, attribute) == vocabulary.HISTOGRAM_EDGES_MS
