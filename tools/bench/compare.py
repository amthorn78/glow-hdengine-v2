"""The bench comparator (HDE-EPIC044 WU-PR-04; HDE Governance §6.1.2 to §6.1.4).

``python -m tools.bench compare repeatability --first <report> --second <report> --out <path>``
``python -m tools.bench compare regression --baseline <report> --candidate <report> --out <path>
[--declared-update <name>]``

Given two report files a caller names, the comparator returns a binary ``PASS``
or ``FAIL`` and records every decisive input, delta, limit and per-check result.
It appends one comparison to a copy of the first (repeatability) or candidate
(regression) report, recomputes that report's ``overall_result`` as the
conjunction of its own decisive checks and every comparison, and writes it to
``--out`` under the bench's location rule.

* Comparability: every comparability field except the identity group
  (``source.commit``, ``source.tree``, ``release_id``) must be present in both
  reports and equal; repeatability also requires the identity group equal;
  regression records it, since it identifies the candidate and the
  last-known-good releases.  A missing or mismatched field is ``FAIL``.
* Declared update (HDE-CRD-0006 WU-PR-03): a regression comparison whose caller
  names a declaration of ``tools/bench/declared_updates.json`` accepts, in the
  fields it declares, exactly the declared baseline and candidate values, and
  only against the declared baseline image.  Any other value there, equal values
  included, is ``mismatch:<field>``.  The comparison then holds a
  ``declared_update`` block and the admission block names the declaration.
  Without a name nothing changes and the file is not read.
* Correctness before latency: a report whose parity or transport failed, or an
  entry that failed or carries no statistics, gives ``FAIL`` with no latency
  evaluated.  An entry only one report holds is an ``entry_missing:<entry>``
  failure and, when that entry failed or carries no statistics, also an
  ``entry_correctness:<entry>`` failure, so the record keeps its correctness.
* Latency: the practical-equivalence bounds of the entry's temperature,
  symmetric in repeatability; in regression only candidate degradation is
  tested, so an improvement passes, and the histogram distance is taken on the
  degradation side.
* Histogram distance (HDE-EPIC044 WU-PR-14): rule R3 of HDE Build Notes addendum
  2.8.  ``D`` is taken over every fixed edge except an edge within the p50
  practical-equivalence band of either report's p50, each report's band set by
  its own p50 from the p50 row of the temperature's table, inclusive; ``D = 0``
  when no edge remains.  Each check records both p50s, both band limits and the
  edges excluded.
* Release performance admission (HDE-EPIC044 WU-PR-14; HDE Build Notes addendum
  2.8 R-3): every output carries ``release_performance_admission``, recomputed
  from the output each time it is written: ``PASS``, ``FAIL`` or
  ``NOT_APPLICABLE`` with its reasons and a fixed statement.  It is not
  ``overall_result`` and changes neither ``overall_result`` nor any comparison's
  result.
* Every decision is made on integers and exact fractions.  The output is a pure
  function of the two inputs' bytes: inputs are identified by digest, never by
  path, and no timestamp is written.  The only result words are PASS and FAIL,
  and, for the admission result only, NOT_APPLICABLE.

Exit 0: written and ``overall_result`` PASS; 1: written and FAIL; 5: a refusal
(one value-free token on stderr, nothing written); 2: usage.
"""

from __future__ import annotations

import copy
import json
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any, Mapping

from tools.bench import corpus, declared_updates, governance_table, report, stats, surfaces
from tools.bench.corpus import BenchRefusal
from tools.bench.declared_updates import Declaration

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_REFUSAL = 5
MODES = ("repeatability", "regression")
IDENTITY_FIELDS: tuple[str, ...] = ("source.commit", "source.tree", "release_id")
ENTRY_FIELDS: tuple[str, ...] = (
    "kind",
    "profile_definition",
    "process_replica_count",
    "warmup_count",
    "measurement_count",
    "concurrency",
    "timeout_ms",
    "workers",
    "threads",
)
_MISSING = object()


def _invalid() -> BenchRefusal:
    return BenchRefusal("BENCH_COMPARE_INPUT_INVALID")


def _strict_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise _invalid()
    return dict(pairs)


def load(path: Path) -> tuple[dict[str, Any], str]:
    """Read one report; refuse anything that is not a bench report of this schema."""

    try:
        data = path.read_bytes()
    except OSError:
        raise _invalid() from None
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_strict_object)
    except BenchRefusal:
        raise
    except (UnicodeDecodeError, ValueError):
        raise _invalid() from None
    if (
        not isinstance(value, dict)
        or value.get("schema_version") != report.REPORT_SCHEMA
        or not isinstance(value.get("comparability"), dict)
        or not isinstance(value.get("entries"), list)
    ):
        raise _invalid()
    return value, corpus.sha256_bytes(data)


def comparability_fields() -> tuple[str, ...]:
    prefix = "comparability."
    return tuple(path[len(prefix):] for path in report.REQUIRED_RUN_FIELDS if path.startswith(prefix))


def _get(value: Any, path: str) -> Any:
    for part in path.split("."):
        if not isinstance(value, Mapping) or part not in value:
            return _MISSING
        value = value[part]
    return value


def _entry_key(entry: Mapping[str, Any]) -> tuple[str, str, str]:
    return (str(entry.get("surface")), str(entry.get("profile")), str(entry.get("cache_temperature")))


def _key_text(key: tuple[str, str, str]) -> str:
    return ".".join(key)


def check_comparability(
    mode: str, first: Mapping[str, Any], second: Mapping[str, Any], declared: Declaration | None = None
) -> tuple[list[str], list[str]]:
    """Return (fields checked, failure reasons) for the run-level comparability fields."""

    checked = []
    failures = []
    for field in comparability_fields():
        identity = field in IDENTITY_FIELDS
        if identity and mode == "regression":
            continue
        checked.append(field)
        pair = None if declared is None else declared.fields.get(field)
        a = _get(first.get("comparability"), field)
        b = _get(second.get("comparability"), field)
        if a is _MISSING or b is _MISSING or report._is_missing(a) or report._is_missing(b):
            failures.append(f"missing:{field}")
        elif (a != b) if pair is None else ((a, b) != pair):
            failures.append(f"mismatch:{field}")
    return checked, failures


def _observed(value: Mapping[str, Any], path: str) -> Any:
    observed = _get(value, path)
    return "" if observed is _MISSING else observed


def _declared_update_block(declared: Declaration, baseline: Mapping[str, Any], candidate: Mapping[str, Any]) -> dict[str, Any]:
    """The basis of a declared comparison: what was declared, by what authority, and what the reports hold."""

    fields = {}
    for field, (old, new) in declared.fields.items():
        fields[field] = {
            "baseline": {"declared": old, "observed": _observed(baseline, f"comparability.{field}")},
            "candidate": {"declared": new, "observed": _observed(candidate, f"comparability.{field}")},
        }
    image = {"declared": declared.baseline_image, "observed": _observed(baseline, "provenance.code_under_test.image")}
    return {"authority": declared.authority, "baseline_image": image, "fields": fields, "name": declared.name}


def _bound_check(mode: str, statistic: str, a_ns: int, b_ns: int, percent: str, floor_ms: str) -> dict[str, Any]:
    if mode == "repeatability":
        delta = abs(a_ns - b_ns)
        roles = ("first_ns", "second_ns")
    else:
        delta = b_ns - a_ns  # candidate − baseline; an improvement is negative
        roles = ("baseline_ns", "candidate_ns")
    limit = stats.bound_limit_ns(percent, floor_ms, a_ns, b_ns)
    return {
        roles[0]: a_ns,
        roles[1]: b_ns,
        "delta_ns": delta,
        "limit_ns": stats.exact_decimal(limit),
        "measure": statistic,
        "result": "PASS" if delta <= limit else "FAIL",
    }


def _remaining_edges(temperature: str, p50_a: int, p50_b: int) -> tuple[list[int], Fraction, Fraction]:
    """Rule R3's remaining edge indices and each report's band limit.

    An edge is excluded when it lies within the p50 practical-equivalence band of
    either report's own p50, inclusive: ``abs(edge - p50_X) <= band_X``.
    """

    row = governance_table.p50_equivalence(temperature)
    band_a = stats.band_limit_ns(row.percent, row.floor_ms, p50_a)
    band_b = stats.band_limit_ns(row.percent, row.floor_ms, p50_b)
    remaining = [
        index
        for index, edge in enumerate(stats.EDGES_NS)
        if not (abs(edge - p50_a) <= band_a or abs(edge - p50_b) <= band_b)
    ]
    return remaining, band_a, band_b


def _distance(mode: str, fa: list[Fraction], fb: list[Fraction], remaining: list[int]) -> Fraction:
    """``D`` over the remaining edges, and ``D = 0`` when no edge remains (rule R3)."""

    if mode == "repeatability":
        return max((abs(fa[i] - fb[i]) for i in remaining), default=Fraction(0))
    # Only candidate degradation: the baseline had more samples at or below an edge.
    return max(Fraction(0), max((fa[i] - fb[i] for i in remaining), default=Fraction(0)))


def _distance_check(
    mode: str, temperature: str, a_stats: Mapping[str, Any], b_stats: Mapping[str, Any], limit: str
) -> dict[str, Any]:
    fa = stats.cumulative_fractions(a_stats["histogram"])
    fb = stats.cumulative_fractions(b_stats["histogram"])
    p50_a = int(a_stats["percentiles"]["p50"]["ns"])
    p50_b = int(b_stats["percentiles"]["p50"]["ns"])
    remaining, band_a, band_b = _remaining_edges(temperature, p50_a, p50_b)
    distance = _distance(mode, fa, fb, remaining)
    bound = Fraction(limit)
    roles = ("first", "second") if mode == "repeatability" else ("baseline", "candidate")
    kept = set(remaining)
    return {
        f"{roles[0]}_band_ns": stats.exact_decimal(band_a),
        f"{roles[0]}_p50_ns": p50_a,
        f"{roles[1]}_band_ns": stats.exact_decimal(band_b),
        f"{roles[1]}_p50_ns": p50_b,
        "excluded_edges_ms": [edge for index, edge in enumerate(stats.EDGES_MS) if index not in kept],
        "limit": stats.fraction_text(bound),
        "measure": "histogram_distance",
        "result": "PASS" if distance <= bound else "FAIL",
        "value": stats.fraction_text(distance),
    }


def _entry_correct(entry: Mapping[str, Any]) -> bool:
    """An entry's correctness: it passed and carries statistics."""

    return entry.get("result") == "PASS" and isinstance(entry.get("statistics"), dict)


def _entry_comparison(mode: str, a: Mapping[str, Any], b: Mapping[str, Any]) -> dict[str, Any]:
    key = _entry_key(a)
    out: dict[str, Any] = {"cache_temperature": key[2], "checks": [], "profile": key[1], "surface": key[0]}
    reasons = [f"mismatch:{field}" for field in ENTRY_FIELDS if _get(a, field) != _get(b, field)]
    if reasons:
        out.update({"reasons": reasons, "result": "FAIL"})
        return out
    sa, sb = a.get("statistics"), b.get("statistics")
    if not (_entry_correct(a) and _entry_correct(b)):
        out.update({"reasons": ["correctness"], "result": "FAIL"})
        return out
    temperature = key[2]
    checks = []
    for bound in governance_table.PRACTICAL_EQUIVALENCE[temperature]:
        checks.append(
            _bound_check(
                mode, bound.statistic,
                int(sa["percentiles"][bound.statistic]["ns"]), int(sb["percentiles"][bound.statistic]["ns"]),
                bound.percent, bound.floor_ms,
            )
        )
    checks.append(_distance_check(mode, temperature, sa, sb, governance_table.HISTOGRAM_DISTANCE_LIMIT[temperature]))
    out["checks"] = checks
    out["result"] = "PASS" if all(check["result"] == "PASS" for check in checks) else "FAIL"
    return out


def compare(
    mode: str, first: Mapping[str, Any], second: Mapping[str, Any], *, first_sha256: str, second_sha256: str,
    declared: Declaration | None = None,
) -> dict[str, Any]:
    """The comparison of ``second`` against ``first`` (repeatability) or of candidate ``second``
    against baseline ``first`` (regression, the only mode a declaration applies to)."""

    if mode not in MODES or (declared is not None and mode != "regression"):
        raise ValueError(mode)
    roles = ("first", "second") if mode == "repeatability" else ("baseline", "candidate")
    checked, failures = check_comparability(mode, first, second, declared)
    basis = {}
    if declared is not None:
        basis["declared_update"] = _declared_update_block(declared, first, second)
        if basis["declared_update"]["baseline_image"]["observed"] != declared.baseline_image:
            failures.append("mismatch:declared_update.baseline_image")
    inputs = {}
    for role, value, digest in ((roles[0], first, first_sha256), (roles[1], second, second_sha256)):
        comparability = value.get("comparability") or {}
        inputs[role] = {
            "release_id": comparability.get("release_id", ""),
            "report_sha256": digest,
            "source_commit": (comparability.get("source") or {}).get("commit", ""),
        }
    entries_a = {_entry_key(e): e for e in first.get("entries") or [] if isinstance(e, dict)}
    entries_b = {_entry_key(e): e for e in second.get("entries") or [] if isinstance(e, dict)}
    for key in sorted(set(entries_a) ^ set(entries_b)):
        failures.append(f"entry_missing:{_key_text(key)}")
        # The one-sided entry is not compared, so its correctness is recorded here (admission part (d)).
        if not _entry_correct(entries_a[key] if key in entries_a else entries_b[key]):
            failures.append(f"entry_correctness:{_key_text(key)}")
    run_correct = all(
        (value.get(block) or {}).get("result") == "PASS" for value in (first, second) for block in ("parity", "transport")
    )
    if not run_correct:
        failures.append("correctness")
    base = first if mode == "repeatability" else second
    order = [_entry_key(e) for e in (base.get("entries") or []) if isinstance(e, dict)]
    compared = []
    if run_correct:
        for key in order:
            if key in entries_a and key in entries_b:  # a one-sided key is already an entry_missing failure
                compared.append(_entry_comparison(mode, entries_a[key], entries_b[key]))
    result = "PASS" if not failures and compared and all(e["result"] == "PASS" for e in compared) else "FAIL"
    return {
        "comparability": {"checked": checked, "failures": failures},
        **basis,
        "entries": compared,
        "inputs": inputs,
        "mode": mode,
        "result": result,
    }


#: The output's statement of rule R3 and of what the admission result covers
#: (HDE Build Notes addendum 2.8 R-1 and R-3).
ADMISSION_STATEMENT = (
    "Histogram distance follows rule R3 of HDE Build Notes addendum 2.8: D is taken over every fixed edge except an "
    "edge within the p50 practical-equivalence band of either report's p50, and D = 0 when no edge remains; each "
    "histogram-distance check records both reports' p50 and band limit and the edges excluded. The release performance "
    "admission result covers the release comparator only: the four governed surfaces at default warm and default cold, "
    "each present in every compared report with exact sample posture and every percentile bound and histogram-distance "
    "check passing in each comparison; the §6.2 budget of each default warm governed entry; comparability, parity, "
    "transport and the rails posture; and every correctness predicate in any entry, microbenchmarks included. It is "
    "PASS only when a repeatability and a regression comparison are both present and every part passes, FAIL when a "
    "present part fails, and otherwise NOT_APPLICABLE, which is never admission. Budgets, parity, transport and rails "
    "are read from this report; the other compared reports enter through each comparison's record. Results of the long "
    "profile and of the microbenchmarks are recorded and are not admission conditions. overall_result and each "
    "comparison's result keep their definitions and are not the admission reading."
)
ADMISSION_FIELD = "release_performance_admission"
ADMISSION_PROFILE = "default"


def rails_posture(value: Mapping[str, Any]) -> tuple[str, str]:
    """Closed rails and zero network attempts in the parent and in the parity process."""

    rails = (value.get("comparability") or {}).get("rails") or {}
    parent = (value.get("provenance") or {}).get("parent_guard_attempts")
    parity_attempts = ((value.get("parity") or {}).get("network_guard") or {}).get("attempts")
    if rails.get("rails_state") != "closed":
        return "FAIL", "rails_not_closed"
    if parent != 0 or parity_attempts != 0:
        return "FAIL", "network_attempts"
    return "PASS", ""


def release_comparator_keys() -> list[str]:
    """The eight release-comparator entries: the governed surfaces at each required release comparator row."""

    governed = [cls.name for cls in surfaces.UNIT_CLASSES if cls.kind == "governed_surface"]
    return [
        _key_text((unit, shape.profile, shape.temperature))
        for shape in governance_table.release_comparator_shapes()
        for unit in governed
    ]


def _entries(value: Any) -> list[Mapping[str, Any]]:
    return [entry for entry in (value or []) if isinstance(entry, Mapping)]


def _declared_update_holds(output: Mapping[str, Any], comparison: Mapping[str, Any]) -> bool:
    """Whether a comparison's ``declared_update`` block supports itself, read from the output alone.

    The declaration file is not read again: a committed report must still verify
    after the file has changed.
    """

    fields = _get(comparison, "declared_update.fields")
    if comparison.get("mode") != "regression" or not isinstance(fields, Mapping) or not fields:
        return False
    pairs = [_get(comparison, "declared_update.baseline_image")]
    for field, sides in fields.items():
        old, new = _get(sides, "baseline"), _get(sides, "candidate")
        if (
            field not in declared_updates.DECLARABLE_FIELDS
            or _get(old, "declared") == _get(new, "declared")
            or _get(new, "observed") != _get(output.get("comparability"), field)
        ):
            return False
        pairs += [old, new]
    declared = [_get(pair, "declared") for pair in pairs]
    return all(isinstance(value, str) and value for value in declared) and declared == [
        _get(pair, "observed") for pair in pairs
    ]


def release_performance_admission(output: Mapping[str, Any]) -> dict[str, Any]:
    """The release admission result of a comparator output (HDE Build Notes addendum 2.8 R-3).

    Read only from what the output holds: its own entries, budgets, parity,
    transport and rails, and each comparison's record of the other report.  When a
    comparison used a declared update, the result names it.
    """

    keys = release_comparator_keys()
    comparisons = _entries(output.get("comparisons"))
    used = [comparison["declared_update"] for comparison in comparisons if "declared_update" in comparison]
    named = {"declared_updates": [{key: _observed(basis, key) for key in ("authority", "name")} for basis in used]}

    def block(result: str, reasons: list[str]) -> dict[str, Any]:
        return {
            **(named if used else {}),
            "entries": keys, "reasons": sorted(set(reasons)), "result": result, "statement": ADMISSION_STATEMENT,
        }

    if not comparisons:
        return block("NOT_APPLICABLE", ["no_comparison"])
    own = {_key_text(_entry_key(entry)): entry for entry in _entries(output.get("entries"))}
    profiles = {str(entry.get("profile")) for entry in own.values()}
    for comparison in comparisons:
        profiles |= {str(entry.get("profile")) for entry in _entries(comparison.get("entries"))}
        for failure in (comparison.get("comparability") or {}).get("failures") or []:
            if str(failure).startswith("entry_missing:"):
                parts = str(failure)[len("entry_missing:"):].split(".")
                profiles.add(parts[1] if len(parts) == 3 else "")
    if profiles != {ADMISSION_PROFILE}:
        return block("NOT_APPLICABLE", ["profile_not_default"])

    failures: list[str] = []
    # (a) the eight entries, present, with exact sample posture and every check passing in each comparison.
    for key in keys:
        if key not in own:
            failures.append(f"entry_absent:{key}")
    for comparison in comparisons:
        mode = str(comparison.get("mode"))
        comparability_failures = [str(f) for f in (comparison.get("comparability") or {}).get("failures") or []]
        # (c) comparability; parity or transport failed in a compared report.
        if any(f.startswith(("missing:", "mismatch:")) for f in comparability_failures):
            failures.append(f"comparability:{mode}")
        if "declared_update" in comparison and not _declared_update_holds(output, comparison):
            failures.append(f"declared_update:{mode}")
        compared = {_key_text(_entry_key(entry)): entry for entry in _entries(comparison.get("entries"))}
        if "correctness" in comparability_failures:
            failures.append(f"run_correctness:{mode}")
        else:
            for key in keys:
                entry = compared.get(key)
                if entry is None:
                    failures.append(f"entry_not_compared:{mode}:{key}")
                    continue
                reasons = [str(r) for r in entry.get("reasons") or []]
                if any(r.startswith("mismatch:") for r in reasons):
                    failures.append(f"sample_posture:{mode}:{key}")
                for check in entry.get("checks") or []:
                    if isinstance(check, Mapping) and check.get("result") != "PASS":
                        failures.append(f"bound:{check.get('measure')}:{mode}:{key}")
        # (d) correctness in any compared entry, microbenchmarks included, and in an entry
        # only one of the comparison's two reports holds.
        for key, entry in compared.items():
            if "correctness" in (entry.get("reasons") or []):
                failures.append(f"entry_correctness:{mode}:{key}")
        for failure in comparability_failures:
            if failure.startswith("entry_correctness:"):
                failures.append(f"entry_correctness:{mode}:{failure[len('entry_correctness:'):]}")
    # (b) the §6.2 budget of each default warm governed entry.
    for key in keys:
        entry = own.get(key)
        if entry is None or (entry.get("profile"), entry.get("cache_temperature")) != governance_table.BUDGET_PROFILE:
            continue
        budget = entry.get("budget")
        if not isinstance(budget, Mapping) or budget.get("result") != "PASS":
            failures.append(f"budget:{key}")
    # (c) parity, transport and the rails posture of this report.
    if (output.get("parity") or {}).get("result") != "PASS":
        failures.append("parity")
    if (output.get("transport") or {}).get("result") != "PASS":
        failures.append("transport")
    if rails_posture(output)[0] != "PASS":
        failures.append("rails")
    # (d) correctness in any entry of this report, microbenchmarks included.
    for key, entry in own.items():
        if entry.get("result") != "PASS":
            failures.append(f"entry_correctness:{key}")
    if failures:
        return block("FAIL", failures)
    modes = {str(comparison.get("mode")) for comparison in comparisons}
    missing = [f"no_{mode}_comparison" for mode in MODES if mode not in modes]
    if missing:
        return block("NOT_APPLICABLE", missing)
    return block("PASS", [])


def comparison_report(
    mode: str, first: Mapping[str, Any], second: Mapping[str, Any], *, first_sha256: str, second_sha256: str,
    declared: Declaration | None = None,
) -> dict[str, Any]:
    """A copy of the first (repeatability) or candidate (regression) report with the comparison appended."""

    base = copy.deepcopy(dict(first if mode == "repeatability" else second))
    comparison = compare(
        mode, first, second, first_sha256=first_sha256, second_sha256=second_sha256, declared=declared
    )
    base["comparisons"] = [*(base.get("comparisons") or []), comparison]
    base["overall_result"] = report.overall_result(base)
    base[ADMISSION_FIELD] = release_performance_admission(base)
    return base


def command(mode: str, a: Path, b: Path, out: Path, *, root: Path, declared_update: str | None = None) -> int:
    """Run one comparison, under the named declared update when one is given, and write its output report."""

    from engine.runtime.determinism_env import DeterminismEnvError, ensure_determinism_env

    try:
        try:
            ensure_determinism_env()
        except DeterminismEnvError:
            raise BenchRefusal("BENCH_ENV_PINS_MISMATCH") from None
        declared = None if declared_update is None else declared_updates.load(declared_update)
        first, first_sha = load(a)
        second, second_sha = load(b)
        output = comparison_report(
            mode, first, second, first_sha256=first_sha, second_sha256=second_sha, declared=declared
        )
        report.check_output_path(out, root)
        data = corpus.canonical_bytes(output)
        report._refuse_existing_in_repository(out, root.resolve())
        report._write_atomic(out, data)
    except BenchRefusal as refusal:
        print(refusal.code, file=sys.stderr)
        return EXIT_REFUSAL
    print(f"BENCH_COMPARE:{mode}:{output['comparisons'][-1]['result']}")
    return EXIT_PASS if output["overall_result"] == "PASS" else EXIT_FAIL
