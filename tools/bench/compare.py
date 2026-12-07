"""The bench comparator (HDE-EPIC044 WU-PR-04; HDE Governance §6.1.2 to §6.1.4).

``python -m tools.bench compare repeatability --first <report> --second <report> --out <path>``
``python -m tools.bench compare regression --baseline <report> --candidate <report> --out <path>``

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
* Correctness before latency: a report whose parity or transport failed, or an
  entry that failed or carries no statistics, gives ``FAIL`` with no latency
  evaluated.
* Latency: the practical-equivalence bounds of the entry's temperature,
  symmetric in repeatability; in regression only candidate degradation is
  tested, so an improvement passes, and the histogram distance is taken on the
  degradation side.
* Every decision is made on integers and exact fractions.  The output is a pure
  function of the two inputs' bytes: inputs are identified by digest, never by
  path, and no timestamp is written.  The only result words are PASS and FAIL.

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

from tools.bench import corpus, governance_table, report, stats
from tools.bench.corpus import BenchRefusal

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


def check_comparability(mode: str, first: Mapping[str, Any], second: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """Return (fields checked, failure reasons) for the run-level comparability fields."""

    checked = []
    failures = []
    for field in comparability_fields():
        identity = field in IDENTITY_FIELDS
        if identity and mode == "regression":
            continue
        checked.append(field)
        a = _get(first.get("comparability"), field)
        b = _get(second.get("comparability"), field)
        if a is _MISSING or b is _MISSING or report._is_missing(a) or report._is_missing(b):
            failures.append(f"missing:{field}")
        elif a != b:
            failures.append(f"mismatch:{field}")
    return checked, failures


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


def _distance_check(mode: str, a_hist: Mapping[str, Any], b_hist: Mapping[str, Any], limit: str) -> dict[str, Any]:
    fa = stats.cumulative_fractions(a_hist)
    fb = stats.cumulative_fractions(b_hist)
    if mode == "repeatability":
        distance = max(abs(x - y) for x, y in zip(fa, fb, strict=True))
    else:
        # Only candidate degradation: the baseline had more samples at or below an edge.
        distance = max(Fraction(0), max(x - y for x, y in zip(fa, fb, strict=True)))
    bound = Fraction(limit)
    return {
        "limit": stats.fraction_text(bound),
        "measure": "histogram_distance",
        "result": "PASS" if distance <= bound else "FAIL",
        "value": stats.fraction_text(distance),
    }


def _entry_comparison(mode: str, a: Mapping[str, Any], b: Mapping[str, Any]) -> dict[str, Any]:
    key = _entry_key(a)
    out: dict[str, Any] = {"cache_temperature": key[2], "checks": [], "profile": key[1], "surface": key[0]}
    reasons = [f"mismatch:{field}" for field in ENTRY_FIELDS if _get(a, field) != _get(b, field)]
    if reasons:
        out.update({"reasons": reasons, "result": "FAIL"})
        return out
    sa, sb = a.get("statistics"), b.get("statistics")
    if a.get("result") != "PASS" or b.get("result") != "PASS" or not isinstance(sa, dict) or not isinstance(sb, dict):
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
    checks.append(_distance_check(mode, sa["histogram"], sb["histogram"], governance_table.HISTOGRAM_DISTANCE_LIMIT[temperature]))
    out["checks"] = checks
    out["result"] = "PASS" if all(check["result"] == "PASS" for check in checks) else "FAIL"
    return out


def compare(
    mode: str, first: Mapping[str, Any], second: Mapping[str, Any], *, first_sha256: str, second_sha256: str
) -> dict[str, Any]:
    """The comparison of ``second`` against ``first`` (repeatability) or of candidate ``second``
    against baseline ``first`` (regression)."""

    if mode not in MODES:
        raise ValueError(mode)
    roles = ("first", "second") if mode == "repeatability" else ("baseline", "candidate")
    checked, failures = check_comparability(mode, first, second)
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
        "entries": compared,
        "inputs": inputs,
        "mode": mode,
        "result": result,
    }


def comparison_report(
    mode: str, first: Mapping[str, Any], second: Mapping[str, Any], *, first_sha256: str, second_sha256: str
) -> dict[str, Any]:
    """A copy of the first (repeatability) or candidate (regression) report with the comparison appended."""

    base = copy.deepcopy(dict(first if mode == "repeatability" else second))
    comparison = compare(mode, first, second, first_sha256=first_sha256, second_sha256=second_sha256)
    base["comparisons"] = [*(base.get("comparisons") or []), comparison]
    base["overall_result"] = report.overall_result(base)
    return base


def command(mode: str, a: Path, b: Path, out: Path, *, root: Path) -> int:
    """Run one comparison and write its output report."""

    from engine.runtime.determinism_env import DeterminismEnvError, ensure_determinism_env

    try:
        try:
            ensure_determinism_env()
        except DeterminismEnvError:
            raise BenchRefusal("BENCH_ENV_PINS_MISMATCH") from None
        first, first_sha = load(a)
        second, second_sha = load(b)
        output = comparison_report(mode, first, second, first_sha256=first_sha, second_sha256=second_sha)
        report.check_output_path(out, root)
        data = corpus.canonical_bytes(output)
        report._refuse_existing_in_repository(out, root.resolve())
        report._write_atomic(out, data)
    except BenchRefusal as refusal:
        print(refusal.code, file=sys.stderr)
        return EXIT_REFUSAL
    print(f"BENCH_COMPARE:{mode}:{output['comparisons'][-1]['result']}")
    return EXIT_PASS if output["overall_result"] == "PASS" else EXIT_FAIL
