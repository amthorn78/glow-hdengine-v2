"""HDE-EPIC044 WU-PR-03 criteria 2, 3 and 6, the classifier entries, and the
business-case measure (the ``small`` profile for every unit, exact counts,
closed rails).  HDE-EPIC044 WU-PR-04 adds to the full ``small`` run: statistics
for every passing entry, the parity and transport checks, and the three outputs
beside the report.

The blocking invocation, the sleeping process and the defective Core wrapper
below are the means criteria 2 and 3 require for showing that a timeout and a
wrong result fail the profile; the requirement comes from HDE Governance §6.1
and the approved criteria, not from these doubles.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from ci.checks import classify_ci_changes as classifier
from tools.bench import child, expected, governance_table, harness, report, surfaces

ROOT = Path(__file__).resolve().parents[2]
SMALL_WARM = governance_table.run_shape("small", "warm")
SMALL_COLD = governance_table.run_shape("small", "cold")
BANDS = ("Cool", "Open", "Warm", "Glow")


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "1", "ALLOW_NETWORK": "0", "APP_ENV": "dev"})
    return env


def _run(tmp_path: Path, *units: str) -> tuple[int, dict]:
    out = tmp_path / "bench_report.json"
    argv = [sys.executable, "-m", "tools.bench", "run", "--profile", "small", "--out", str(out)]
    for unit in units:
        argv += ["--unit", unit]
    completed = subprocess.run(argv, cwd=ROOT, env=_env(), capture_output=True, text=True)
    assert completed.returncode in (0, 1), completed.stderr
    return completed.returncode, json.loads(out.read_bytes())


def _assert_exact(entry: dict) -> None:
    shape = governance_table.run_shape(entry["profile"], entry["cache_temperature"])
    assert entry["samples"] == {
        "collected": shape.measured_total, "expected": shape.measured_total, "failed": 0,
        "missing": 0, "replaced": 0, "retries": 0, "timeouts": 0,
    }
    assert entry["network_guard"] == {"attempts": 0, "processes": shape.processes}
    assert entry["correctness"]["result"] == "PASS"
    assert entry["result"] == "PASS"


def test_exact_sample_counts_in_real_processes(tmp_path: Path) -> None:
    code, value = _run(tmp_path, "presenter_emission", "narrative_selection_router", "microbench_narrative_key_lookup")
    assert code == 0 and value["overall_result"] == "PASS"
    assert [(e["surface"], e["cache_temperature"]) for e in value["entries"]] == [
        (unit, temperature)
        for unit in ("presenter_emission", "narrative_selection_router", "microbench_narrative_key_lookup")
        for temperature in ("warm", "cold")
    ]
    for entry in value["entries"]:
        _assert_exact(entry)
    warm = value["entries"][0]
    assert warm["warmup_count"] == {"per_process": 50, "total": 100}
    assert warm["measurement_count"] == {"per_process": 500, "total": 1000}
    assert warm["process_replica_count"] == 2 and value["entries"][1]["process_replica_count"] == 20


BLOCKING_REPLICA = """
import threading
from tools.bench import child, surfaces

class Blocking(surfaces.Unit):
    name = "presenter_emission"
    def __init__(self):
        super().__init__()
        self.items = ("only",)
    def invoke(self, item, worker):
        threading.Event().wait()
    def check(self, item, output):
        pass

child._RECORD_CONTEXT.update({{"event": "record", "unit": "presenter_emission", "temperature": "warm", "process_index": 0}})
child.run_replica(Blocking(), warmup={warmup}, measured={measured}, concurrency=1, timeout_ns={timeout_ns})
"""


def test_a_warm_timeout_fails_the_profile_and_leaves_no_process() -> None:
    source = BLOCKING_REPLICA.format(
        warmup=SMALL_WARM.warmup_per_process,
        measured=SMALL_WARM.measured_per_process,
        timeout_ns=SMALL_WARM.timeout_ms * 1_000_000,
    )
    proc = subprocess.Popen([sys.executable, "-c", source], cwd=ROOT, env=_env(), stdout=subprocess.PIPE)
    stdout, _ = proc.communicate(timeout=harness.replica_bound_ms(SMALL_WARM) / 1000)
    assert proc.returncode == child.EXIT_TIMEOUT
    record = json.loads(stdout.splitlines()[-1])
    assert record["timeouts"] == 1 and record["collected"] == 0
    assert record["failure"]["code"] == "BENCH_TIMEOUT" and record["failure"]["phase"] == "warmup"
    with pytest.raises(ProcessLookupError):
        os.kill(proc.pid, 0)
    entry = harness.EntryResult("presenter_emission", "governed_surface", "x", SMALL_WARM)
    harness.absorb_warm(entry, proc.returncode, stdout, False, process_index=0, env=harness.child_environment())
    assert entry.timeouts == 1
    assert entry.result == "FAIL"


def test_a_cold_timeout_kills_and_reaps_the_process_and_fails_the_profile() -> None:
    outcome = harness.supervise_cold(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        cwd=ROOT, env=_env(), timeout_ms=SMALL_COLD.timeout_ms,
    )
    assert outcome.timed_out and outcome.elapsed_ns is None
    with pytest.raises(ProcessLookupError):
        os.kill(outcome.pid, 0)
    entry = harness.EntryResult("presenter_emission", "governed_surface", "x", SMALL_COLD)
    harness.absorb_cold(entry, outcome, process_index=0, env=harness.child_environment())
    assert entry.timeouts == 1 and entry.failure["code"] == "BENCH_TIMEOUT"
    assert entry.result == "FAIL"


class _CountingUnit(surfaces.Unit):
    name = "presenter_emission"

    def __init__(self, raise_at: int) -> None:
        super().__init__()
        self.items = ("a", "b")
        self.calls = 0
        self.raise_at = raise_at

    def invoke(self, item, worker):
        self.calls += 1
        if self.calls == self.raise_at:
            raise RuntimeError("injected")
        return item

    def check(self, item, output):
        assert output == item


def test_a_failed_sample_is_neither_retried_nor_replaced() -> None:
    warmup = SMALL_WARM.warmup_per_process
    unit = _CountingUnit(raise_at=warmup + 3)
    counts = child.run_replica(
        unit, warmup=warmup, measured=SMALL_WARM.measured_per_process,
        concurrency=SMALL_WARM.concurrency, timeout_ns=SMALL_WARM.timeout_ms * 1_000_000,
    )
    assert counts["failed"] == 1 and counts["collected"] == 2
    assert counts["failure"]["code"] == "BENCH_INVOCATION_ERROR:RuntimeError"
    assert unit.calls == warmup + 3
    assert len(counts["samples_ns"]) == 2


def _replace_category(result: dict) -> None:
    result["categories"][3]["category_id"] = "not_a_category"


def _swap_categories(result: dict) -> None:
    rows = result["categories"]
    rows[0], rows[1] = rows[1], rows[0]


def _change_score(result: dict) -> None:
    result["categories"][2]["score"] += 1


def _change_band(result: dict) -> None:
    row = result["categories"][4]
    row["band"] = BANDS[(BANDS.index(row["band"]) + 1) % len(BANDS)]


DEFECTS = (
    (_replace_category, "BENCH_CORRECTNESS_FAIL:category_id"),
    (_swap_categories, "BENCH_CORRECTNESS_FAIL:category_order"),
    (_change_score, "BENCH_CORRECTNESS_FAIL:score"),
    (_change_band, "BENCH_CORRECTNESS_FAIL:band"),
)


class _DefectiveCore(surfaces.CompatEngineCore):
    def __init__(self, mutate, after: int) -> None:
        super().__init__()
        self.mutate = mutate
        self.after = after
        self.calls = 0

    def invoke(self, item, worker):
        output = super().invoke(item, worker)
        self.calls += 1
        if self.calls > self.after:
            output = copy.deepcopy(output)
            self.mutate(output)
        return output


def _replica(unit: surfaces.Unit) -> dict:
    return child.run_replica(
        unit, warmup=SMALL_WARM.warmup_per_process, measured=SMALL_WARM.measured_per_process,
        concurrency=SMALL_WARM.concurrency, timeout_ns=SMALL_WARM.timeout_ms * 1_000_000,
    )


@pytest.mark.parametrize(("mutate", "code"), DEFECTS)
def test_a_wrong_result_fails_the_profile_before_any_sample_is_taken(mutate, code) -> None:
    expectation = expected.load(ROOT)
    unit = _DefectiveCore(mutate, after=0)
    unit.prepare(ROOT, expectation, 1)
    counts = _replica(unit)
    assert counts["failure"]["code"] == code and counts["failure"]["phase"] == "warmup"
    assert counts["collected"] == 0 and counts["samples_ns"] == []
    good = surfaces.CompatEngineCore()
    good.prepare(ROOT, expectation, 1)
    pair = expectation.pairs[0]
    output = copy.deepcopy(good.invoke(pair, 0))
    mutate(output)
    with pytest.raises(surfaces.CheckFailure) as failed:
        good.check(pair, output)
    assert failed.value.code == code


def test_a_wrong_result_during_measurement_fails_the_entry_without_latency() -> None:
    unit = _DefectiveCore(_change_score, after=SMALL_WARM.warmup_per_process + 2)
    unit.prepare(ROOT, expected.load(ROOT), 1)
    counts = _replica(unit)
    assert counts["failure"]["phase"] == "measure"
    assert counts["collected"] == 2 and counts["failed"] == 1
    entry = harness.EntryResult("compat_engine_core", "governed_surface", "x", SMALL_WARM)
    record = {**_echo(entry), **counts, "guard_attempts": 0}
    harness.absorb_warm(entry, 0, (json.dumps(record) + "\n").encode(), False, process_index=0, env=harness.child_environment())
    reported = harness.entry_report(entry)
    assert reported["result"] == "FAIL" and reported["correctness"]["result"] == "FAIL"
    assert not {"percentiles", "histogram", "p50", "p95", "p99"} & set(reported)
    assert "statistics" not in reported  # WU-PR-04: statistics only for an entry that passed


def _echo(entry: harness.EntryResult) -> dict:
    import platform

    env = harness.child_environment()
    return {
        "event": "record",
        "locale": {key: env[key] for key in ("LC_ALL", "LANG", "TZ")},
        "process_index": 0,
        "python": {"implementation": platform.python_implementation(), "version": platform.python_version()},
        "rails": {key: env[key] for key in ("SAFE_MODE", "ALLOW_NETWORK", "APP_ENV")},
        "temperature": entry.shape.temperature,
        "unit": entry.unit,
    }


GUARD_PROBE = """
import json, socket
from tools.bench import guard
guard.install()
codes = []
def connect():
    socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect(("127.0.0.1", 9))
def lookup():
    socket.getaddrinfo("localhost", 80)
def send():
    socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("127.0.0.1", 9))
for attempt in (connect, lookup, send):
    try:
        attempt()
        codes.append("NOT_REFUSED")
    except PermissionError as exc:
        codes.append(str(exc))
print(json.dumps({"attempts": guard.attempts(), "codes": codes}))
"""


def test_the_guard_refuses_and_counts_every_network_attempt() -> None:
    completed = subprocess.run([sys.executable, "-c", GUARD_PROBE], cwd=ROOT, env=_env(), capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result == {
        "attempts": 3,
        "codes": [
            "BENCH_NETWORK_REFUSED:socket.connect",
            "BENCH_NETWORK_REFUSED:socket.getaddrinfo",
            "BENCH_NETWORK_REFUSED:socket.sendto",
        ],
    }


IMPORT_PROBE = """
import importlib
for name in ("tools.bench", "tools.bench.__main__", "tools.bench.child", "tools.bench.corpus", "tools.bench.expected",
             "tools.bench.governance_table", "tools.bench.harness", "tools.bench.report", "tools.bench.surfaces",
             "tools.bench.stats", "tools.bench.compare", "tools.bench.parity"):
    importlib.import_module(name)
from tools.bench import guard
print(guard.installed())
"""


def test_importing_the_harness_installs_no_guard() -> None:
    completed = subprocess.run([sys.executable, "-c", IMPORT_PROBE], cwd=ROOT, env=_env(), capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "False"


def test_a_network_attempt_fails_the_entry() -> None:
    entry = harness.EntryResult("presenter_emission", "governed_surface", "x", SMALL_WARM)
    counts = {**child.new_counts(), "collected": SMALL_WARM.measured_per_process, "warmup_done": SMALL_WARM.warmup_per_process}
    record = {**_echo(entry), **counts, "guard_attempts": 1}
    harness.absorb_warm(entry, 0, (json.dumps(record) + "\n").encode(), False, process_index=0, env=harness.child_environment())
    assert entry.guard_attempts == 1 and entry.failure["code"] == "BENCH_NETWORK_ATTEMPT"
    assert entry.result == "FAIL"


GUARD_FIRST_PROBE = """
import sys
from tools.bench import child, parity
print(sorted(m for m in sys.modules if m.split(".")[0] in ("engine", "adapter", "flask")))
"""


def test_child_and_parity_import_no_code_under_test() -> None:
    """Their guard is installed first in main(): at import they load no engine, adapter or Flask module."""

    completed = subprocess.run([sys.executable, "-c", GUARD_FIRST_PROBE], cwd=ROOT, env=_env(), capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "[]"


def test_every_bench_file_is_classified_with_its_owner_tests() -> None:
    files = sorted(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "tools/bench").rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    )
    assert "tools/bench/process_guard/sitecustomize.py" in files
    assert files == sorted(classifier._BENCH_TOOL_TEST_OWNERS)
    for path in files:
        assert classifier._lanes_for_path(path) == {"product", "bench"}, path
        owners = classifier._bench_tool_owner_targets(ROOT, path)
        assert "tests/tools/test_bench_harness.py" in owners
        assert owners == tuple(classifier._BENCH_TOOL_TEST_OWNERS[path])
    with pytest.raises(ValueError, match="CI_BENCH_TOOL_OWNER_TEST_MISSING:tools/bench/notes.txt"):
        classifier._bench_tool_owner_targets(ROOT, "tools/bench/notes.txt")
    vocabulary = "engine/ops/metrics_vocabulary.py"
    assert classifier._lanes_for_path(vocabulary) == {"product", "release", "bench"}
    assert classifier._product_owner_targets(ROOT, vocabulary) == (
        "tests/ops/test_metrics_vocabulary.py", "tests/tools/test_bench_stats.py", "tests/tools/test_bench_report.py",
        # HDE-EPIC044 WU-PR-12: the request line's test and the alert definitions' test.
        "tests/compliance/test_production_request_line_labels.py", "tests/ops/test_alert_definitions.py",
    )


CLOSURE_PROBE = r"""
import atexit, json, os, sys
root = os.path.realpath(os.getcwd())
seen = set()
def note(raw):
    try:
        path = os.path.realpath(os.fsdecode(raw))
    except (TypeError, ValueError):
        return
    if path.startswith(root + os.sep):
        seen.add(os.path.relpath(path, root))
def hook(event, args):
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        note(args[0])
sys.addaudithook(hook)
def dump():
    for module in list(sys.modules.values()):
        if getattr(module, "__file__", None):
            note(module.__file__)
    with open(os.environ["HDE_CLOSURE_OUT"], "w", encoding="utf-8") as handle:
        json.dump(sorted(seen), handle)
atexit.register(dump)
if sys.argv[1] == "parity":
    from tools.bench import parity
    parity.main(sys.argv[2:])
else:
    from tools.bench import child
    child.main(sys.argv[2:])
"""


def test_the_bench_lane_covers_every_file_the_bench_loads(tmp_path: Path) -> None:
    """HDE-EPIC044 WU-PR-05: a change that can move a measured surface selects the bench lane.

    One real invocation of every unit and one real parity process each record every
    repository file they open or import; each tracked one must select ``bench``.
    The CLI processes the parity process starts are not observed; they run
    ``engine.cli``, whose files lie under ``engine/``.
    """

    from engine.config.registry_loader import load_active_mechanics_bundle
    from tools.bench import corpus

    manifest = corpus.load_manifest(ROOT).sha256
    release_id = load_active_mechanics_bundle().release_id
    identity = ["--manifest-sha256", manifest, "--release-id", release_id]
    runs = [["parity", *identity, "--profile", "small"]] + [
        ["child", "--unit", unit, "--temperature", "warm", "--process-index", "0", *identity,
         "--timeout-ms", "5000", "--warmup", "0", "--measured", "1", "--concurrency", "1"]
        for unit in surfaces.UNIT_NAMES
    ]
    tracked = set(subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split())
    loaded: set[str] = set()
    for index, argv in enumerate(runs):
        out = tmp_path / f"closure_{index}.json"
        completed = subprocess.run(
            [sys.executable, "-c", CLOSURE_PROBE, *argv], cwd=ROOT, env={**_env(), "HDE_CLOSURE_OUT": str(out)},
            capture_output=True, text=True,
        )
        assert completed.returncode == 0, completed.stderr
        loaded.update(json.loads(out.read_text(encoding="utf-8")))
    loaded &= tracked
    assert any(path.startswith("engine/") for path in loaded) and "tools/bench/child.py" in loaded
    assert any(path.startswith("tools/evidence/") for path in loaded)
    # A path the classifier refuses outright (``None``, today ``tools/__init__.py``) fails
    # classification, so no change to it passes without a classifier edit, which selects
    # every lane; every other loaded file must select the bench lane itself.
    missing = sorted(
        path for path in loaded
        if classifier._lanes_for_path(path) is not None and "bench" not in classifier._lanes_for_path(path)
    )
    assert missing == []
    for path in ("README.md", "tests/tools/test_bench_harness.py", "audit/qa/hde-epic044/pr-04/wu_pr_04_result.md"):
        assert "bench" not in (classifier._lanes_for_path(path) or set()), path


def test_business_case_measure_small_profile_for_every_unit(tmp_path: Path) -> None:
    code, value = _run(tmp_path)
    assert code == 0 and value["overall_result"] == "PASS"
    assert [(e["surface"], e["cache_temperature"]) for e in value["entries"]] == [
        (unit, temperature) for unit in surfaces.UNIT_NAMES for temperature in ("warm", "cold")
    ]
    for entry in value["entries"]:
        _assert_exact(entry)
        statistics = entry["statistics"]
        p50, p95, p99 = (statistics["percentiles"][name]["ns"] for name in ("p50", "p95", "p99"))
        assert 0 <= p50 <= p95 <= p99
        assert sum(statistics["histogram"]["bucket_counts"]) == statistics["sample_count"] == entry["samples"]["collected"]
        assert "budget" not in entry  # budgets apply to the default warm profile only
    assert report.first_missing(value) is None
    assert value["provenance"]["parent_guard_attempts"] == 0
    assert value["parity"]["result"] == "PASS" and value["transport"]["result"] == "PASS"
    assert value["parity"]["network_guard"]["attempts"] == 0
    for name in value["outputs"].values():
        assert (tmp_path / name.rstrip("/")).exists()


def test_release_trace_rejects_coercion_and_uses_parent_span():
    import platform

    env = harness.child_environment()
    base = dict(event="record", unit="compat_engine_core", warmup_done=100, collected=1000, process_index=0,
                samples_ns=[1] * 1000, failed=0, timeouts=0, failure=None, guard_attempts=0, temperature="warm",
                python=dict(implementation=platform.python_implementation(), version=platform.python_version()),
                locale={k: env[k] for k in ("LANG", "LC_ALL", "TZ")},
                rails={k: env[k] for k in ("SAFE_MODE", "ALLOW_NETWORK", "APP_ENV")})

    def traced(temp):
        return harness.EntryResult(unit=base["unit"], kind="governed_surface", check_name="test",
                                   shape=governance_table.run_shape("default", temp), trace=[{"index": 0}])

    for value in (True, 1.5, -1, "1"):
        for fields in (dict(samples_ns=[value] + [1] * 999), dict(process_index=value), dict(failed=value),
                       dict(warmup_done=value), dict(timeouts=value), dict(collected=value), dict(guard_attempts=value)):
            entry = traced("warm")
            harness.absorb_warm(entry, 0, json.dumps(dict(base, **fields)).encode(), False, process_index=0, env=env)
            assert entry.failure["code"] == "BENCH_CHILD_RECORD_INVALID"
            assert entry.samples_ns == []
    cold = dict(base, temperature="cold", collected=1, warmup_done=0, samples_ns=[])
    body = b'{"event":"first_invocation_complete"}\n' + json.dumps(cold).encode() + b"\n"
    entry = traced("cold")
    harness.absorb_cold(entry, harness.ColdOutcome(12_345, False, 0, body), process_index=0, env=env)
    assert entry.samples_ns == [12_345] and entry.trace[0]["discarded"] == 0
    for invalid in (True, -1, 10.25):
        entry = traced("cold")
        harness.absorb_cold(entry, harness.ColdOutcome(invalid, False, 0, body), process_index=0, env=env)
        assert not entry.samples_ns and entry.failure["code"] == "BENCH_CHILD_RECORD_INVALID"
