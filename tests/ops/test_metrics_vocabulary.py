"""HDE-EPIC044 WU-PR-04 criteria 2 and 5, INV-12 and INV-4: the one metrics
vocabulary equals the HDE Governance text, and nothing on the production path
imports it.

GOVERNANCE_METRIC_LINES, GOVERNANCE_LABEL_LINE and GOVERNANCE_EDGE_LINE are
copied character for character from PF04-Canon-HDE-Governance v2.8.15 in
amthorn78/glow-docs, §6.1.2 ("Report set (bounded, non-PII)" and "Timer,
histogram, and percentile contract"); trailing Markdown line-break spaces are
not copied.  The tests parse that text; they do not compare against a retyped
copy of the names.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from engine.ops import metrics_vocabulary as vocabulary

ROOT = Path(__file__).resolve().parents[2]

GOVERNANCE_METRIC_LINES = """\
* `engine.latency_ms` and `presenter.latency_ms`: bucketed histograms with the fixed edges below, plus p50, p95, and p99 derived in the harness and not logged per request.
* `reader.latency_ms` (dev harness only) with the same buckets.
* `reader.req_total`, `reader.req_ok`, `reader.req_error_{class}` where class ∈ {`usage`,`typed`,`transport`}.
* `cli.stdout_ok`, `cli.stderr_typed`.
* `transport.etag_ok`, `transport.cond_304`, `transport.head_parity_ok`, `transport.no_store_ok`.
"""
GOVERNANCE_LABEL_LINE = "* **Label set (bounded).** `route`, `outcome ∈ {ok,usage,typed,transport}`, `rails_state ∈ {open,closed}`, `profile ∈ {default,small,long}`, and `attempt_idx` only for a separately governed scripted vendor-conformance profile. `correlation_id` is a log field and MUST NOT be a metric label."
GOVERNANCE_EDGE_LINE = "`0.25, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 300, 500, 750, 1000, 2000, 5000`"


def _backticked(text: str) -> list[str]:
    return re.findall(r"`([^`]+)`", text)


def test_metric_names_equal_the_governance_report_set() -> None:
    lines = GOVERNANCE_METRIC_LINES.splitlines()
    histograms = [name for line in lines[:2] for name in _backticked(line)]
    assert tuple(histograms) == vocabulary.HISTOGRAMS
    counters: list[str] = []
    for line in lines[2:]:
        names = _backticked(line)
        if "{class}" in line:
            classes = [name for name in names if "." not in name]
            assert tuple(classes) == vocabulary.READER_ERROR_CLASSES
            for name in names:
                if "{class}" in name:
                    counters += [name.replace("{class}", cls) for cls in classes]
                elif "." in name:
                    counters.append(name)
        else:
            counters += names
    assert tuple(counters) == vocabulary.COUNTERS


def test_label_set_is_exactly_the_governance_set() -> None:
    """Criterion 5: ``route``, ``outcome``, ``rails_state``, ``profile`` and
    ``attempt_idx`` for the scripted vendor profile only."""

    names = []
    values = {}
    for token in _backticked(GOVERNANCE_LABEL_LINE):
        match = re.fullmatch(r"(\w+)(?: ∈ \{([^}]*)\})?", token)
        assert match, token
        if match.group(1) == "correlation_id":
            continue
        names.append(match.group(1))
        if match.group(2):
            values[match.group(1)] = tuple(match.group(2).split(","))
    assert tuple(names) == vocabulary.LABELS
    assert values == dict(vocabulary.LABEL_VALUES)
    assert "attempt_idx" in GOVERNANCE_LABEL_LINE and "scripted vendor-conformance profile" in GOVERNANCE_LABEL_LINE
    assert vocabulary.SCRIPTED_VENDOR_PROFILE_ONLY == ("attempt_idx",)
    assert "correlation_id" in vocabulary.NOT_METRIC_LABELS and "timeout_profile" in vocabulary.NOT_METRIC_LABELS
    assert "timeout_profile" not in vocabulary.LABELS


def test_check_labels_admits_the_set_and_refuses_everything_else() -> None:
    vocabulary.check_labels({"route": "/reader", "outcome": "ok", "rails_state": "closed", "profile": "default"})
    vocabulary.check_labels({"attempt_idx": 1}, scripted_vendor_profile=True)
    refused = [
        ({"attempt_idx": 1}, "attempt_idx"),
        ({"timeout_profile": "default"}, "timeout_profile"),
        ({"correlation_id": "x"}, "correlation_id"),
        ({"user": "x"}, "user"),
        ({"outcome": "4xx"}, "outcome"),
        ({"rails_state": "half"}, "rails_state"),
        ({"profile": "huge"}, "profile"),
        ({"route": "/reader?v=1"}, "route"),
        ({"route": "reader"}, "route"),
    ]
    for labels, name in refused:
        with pytest.raises(ValueError, match=f"^METRIC_LABEL_INVALID:{name}$"):
            vocabulary.check_labels(labels)


def test_the_bench_routes_are_endpoint_catalog_paths() -> None:
    catalog = json.loads((ROOT / "docs" / "ENDPOINTS_CATALOG.json").read_text(encoding="utf-8"))
    paths = {(entry["method"], entry["path"]) for entry in catalog["endpoints"]}
    assert ("GET", "/reader") in paths and ("POST", "/api/reader") in paths
    for route in ("/reader", "/api/reader"):
        vocabulary.check_labels({"route": route})


def test_histogram_edges_equal_the_governance_edge_line() -> None:
    """Criterion 2 (moved here from the bench's table test with the edges; INV-12)."""

    edges = tuple(part.strip() for part in GOVERNANCE_EDGE_LINE.strip("`").split(","))
    assert edges == vocabulary.HISTOGRAM_EDGES_MS
    assert len(edges) == 16
    for edge in edges:
        assert (Fraction(edge) * 1_000_000).denominator == 1


def test_one_definition_of_the_edges() -> None:
    from tools.bench import governance_table

    assert not hasattr(governance_table, "HISTOGRAM_EDGES_MS")
    holders = []
    for base in ("engine", "tools/bench"):
        for path in sorted((ROOT / base).rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Tuple) and node.elts and all(isinstance(e, ast.Constant) for e in node.elts):
                    if tuple(e.value for e in node.elts) == vocabulary.HISTOGRAM_EDGES_MS:
                        holders.append(path.relative_to(ROOT).as_posix())
    assert holders == ["engine/ops/metrics_vocabulary.py"]


def test_the_module_imports_only_the_standard_library() -> None:
    tree = ast.parse((ROOT / "engine" / "ops" / "metrics_vocabulary.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported <= set(sys.stdlib_module_names) | {"__future__"}


PRODUCTION_PROBE = (
    "import sys\n"
    "from adapter.factory import create_app\n"
    "create_app()\n"
    "print('engine.ops.metrics_vocabulary' in sys.modules)\n"
)


def test_nothing_on_the_production_path_imports_the_vocabulary() -> None:
    """INV-4: the production factory under APP_ENV=prod loads no vocabulary module."""

    # HDE-EPIC044 WU-PR-08: a deployed child process holds only admitted keys.
    from tests.support.deployed_env import deployed_environ

    env = deployed_environ("prod", PATH=os.environ.get("PATH", "/usr/bin:/bin"), HOME=os.environ.get("HOME", "/tmp"))
    completed = subprocess.run([sys.executable, "-c", PRODUCTION_PROBE], cwd=ROOT, env=env, capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip().splitlines()[-1] == "False"
    assert "metrics_vocabulary" not in (ROOT / "engine" / "ops" / "__init__.py").read_text(encoding="utf-8")
