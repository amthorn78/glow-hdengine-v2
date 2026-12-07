"""HDE-EPIC044 WU-PR-05 criterion 3 (vendor part): the scripted vendor-conformance profile.

The profile drives the engine's own vendor client through its open-rails path with
a scripted fixed-response double, a scripted clock and no outbound connection
(HDE Governance §6.1.1, §6.1.3 step 1, §6.1.4; Mechanics Guide §1.2's CI rails
rule).  GOVERNANCE_11_2_LINES are copied character for character from
PF04-Canon-HDE-Governance v2.8.15 §11.2.2 and §11.2.3 in amthorn78/glow-docs; the
tests parse that text and also find it in the vendored copy the repository holds.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from engine.bodygraph import vendor_client as vc
from engine.ops import metrics_vocabulary as vocabulary
from tools.bench import vendor_profile as vp

ROOT = Path(__file__).resolve().parents[2]
OPEN = {"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "0", "ALLOW_NETWORK": "1"}
CLOSED = {"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "1", "ALLOW_NETWORK": "0"}
GOVERNANCE_11_2_LINES = (
    "  * `connect_timeout_ms ∈ {1000, 2000, 5000}`  ",
    "  * `read_timeout_ms ∈ {2000, 5000, 10000}`  ",
    "  * `total_timeout_ms ∈ {5000, 10000, 15000, 30000}`  ",
    "* **Total-attempt domain:** `max_attempts ∈ {1,2,3}` is the total outbound-call budget, including the initial call.",
    "* **Backoff enum:** `backoff ∈ {none, fixed, exponential}`.  ",
    "  * `fixed_delay_ms ∈ {250, 500, 1000}`  ",
    "  * `exp_base_ms ∈ {250, 500}`, `exp_factor = 2`, `exp_ceiling_ms ∈ {1000, 2000, 4000}`  ",
)


def _governance_domains() -> dict[str, tuple[object, ...]]:
    domains: dict[str, tuple[object, ...]] = {}
    for line in GOVERNANCE_11_2_LINES:
        for name, values in re.findall(r"`(\w+) ∈ \{([^}]*)\}`", line):
            items = [item.strip() for item in values.split(",")]
            domains[name] = tuple(int(item) if item.isdigit() else item for item in items)
    return domains


def _run(out: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "tools.bench", "vendor-open", "--out", str(out)],
        cwd=ROOT, env={**{"PATH": os.environ.get("PATH", "")}, **env}, text=True, capture_output=True,
    )


@pytest.fixture(scope="module")
def outputs(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    base = tmp_path_factory.mktemp("vendor-open")
    first, second = base / "a.json", base / "b.json"
    for out in (first, second):
        completed = _run(out, OPEN)
        assert completed.returncode == 0, completed.stderr
        assert completed.stdout.strip() == "BENCH_VENDOR_OPEN:PASS"
    return first, second


def test_the_governance_lines_are_the_vendored_text() -> None:
    vendored = (ROOT / "tools/pf_tool_inputs/documents/PF04.md").read_text(encoding="utf-8")
    for line in GOVERNANCE_11_2_LINES:
        assert line in vendored, line


def test_the_pinned_selection_lies_in_the_client_sets_and_the_governance_domains() -> None:
    domains = _governance_domains()
    assert {key: tuple(values) for key, values in vp.GOVERNANCE_DOMAINS.items()} == domains
    policy = vp.POLICY
    timeouts = policy["timeouts_ms"]
    backoff = policy["backoff"]
    assert (timeouts["connect"], timeouts["read"], timeouts["total"]) in vc.PINNED_TIMEOUT_PROFILES
    assert policy["max_attempts"] in vc.PINNED_MAX_ATTEMPTS
    assert (backoff["profile"], backoff["exp_base_ms"], backoff["exp_ceiling_ms"]) in vc.PINNED_BACKOFF_PROFILES
    assert timeouts["connect"] in domains["connect_timeout_ms"]
    assert timeouts["read"] in domains["read_timeout_ms"]
    assert timeouts["total"] in domains["total_timeout_ms"]
    assert policy["max_attempts"] in domains["max_attempts"]
    assert backoff["profile"] in domains["backoff"]
    assert backoff["exp_base_ms"] in domains["exp_base_ms"]
    assert backoff["exp_ceiling_ms"] in domains["exp_ceiling_ms"]
    assert backoff["exp_factor"] == 2 and policy["jitter"] == "none" and policy["retry_on_429"] is False
    # The selection is the client's own from_env default, the one production uses.
    client = vc.HdApiClient.from_env(env={"HD_API_BASE_URL": vp.BASE_URL, "HD_API_KEY": "k"})
    assert client._retry == vc.VendorRetryConfig(3, "exponential", 500, 2000)
    assert client._timeouts == vc.VendorTimeouts(2000, 5000, 10000)


def test_each_expected_backoff_is_the_governance_schedule() -> None:
    base, ceiling = vp.POLICY["backoff"]["exp_base_ms"], vp.POLICY["backoff"]["exp_ceiling_ms"]
    for scenario in vp.SCENARIOS:
        # §11.2.3: before attempt n >= 2 the delay is min(exp_base_ms * 2^(n - 2), exp_ceiling_ms).
        assert scenario.backoff_ms == tuple(min(base * 2 ** (n - 2), ceiling) for n in range(2, scenario.attempts + 1))
        assert sum(scenario.backoff_ms) < vp.POLICY["timeouts_ms"]["total"]
    assert {s.attempts for s in vp.SCENARIOS} == {1, 2, 3}


def test_every_scenario_passes_with_one_based_attempts_and_admitted_labels(outputs: tuple[Path, Path]) -> None:
    value = json.loads(outputs[0].read_text(encoding="utf-8"))
    assert value["schema_version"] == vp.SCHEMA and value["result"] == "PASS"
    assert [s["name"] for s in value["scenarios"]] == [s.name for s in vp.SCENARIOS]
    for scenario in value["scenarios"]:
        assert scenario["result"] == "PASS", scenario["name"]
        assert scenario["observed"] == scenario["expected"], scenario["name"]
        indices = [record["labels"]["attempt_idx"] for record in scenario["attempt_records"]]
        assert indices == [str(n) for n in range(1, len(indices) + 1)]
        assert len(indices) <= vp.POLICY["max_attempts"]
        for record in scenario["attempt_records"]:
            vocabulary.check_labels(record["labels"], scripted_vendor_profile=True)
            with pytest.raises(ValueError, match="METRIC_LABEL_INVALID:attempt_idx"):
                vocabulary.check_labels(record["labels"])
            assert record["host"] == vp.BASE_HOST
            assert record["labels"]["rails_state"] == "open"


def test_the_guard_counts_no_attempt_and_the_log_is_keys_only(outputs: tuple[Path, Path]) -> None:
    value = json.loads(outputs[0].read_text(encoding="utf-8"))
    assert value["guard"]["attempts"] == 0 and value["guard"]["kind"] == "audit_hook_refuse"
    log = value["client_log"]
    assert log["keys_only"] is True and log["placeholders_absent"] is True and log["records"] > 0
    assert set(log["keys"]) <= set(vc._VENDOR_LOG_KEYS)
    assert value["rails"] == dict(sorted(OPEN.items()))
    assert value["statements"] == list(vp.STATEMENTS)


def test_no_placeholder_or_payload_reaches_the_output_and_two_runs_are_identical(outputs: tuple[Path, Path]) -> None:
    first, second = (path.read_bytes() for path in outputs)
    assert first == second
    for secret_like in (vp.API_KEY_PLACEHOLDER, vp.GEO_KEY_PLACEHOLDER, '"bodygraph":"scripted"', "not json"):
        assert secret_like.encode("utf-8") not in first
    assert first.endswith(b"\n") and not first.endswith(b"\n\n")


def test_closed_rails_are_refused_and_nothing_is_written(tmp_path: Path) -> None:
    out = tmp_path / "out.json"
    completed = _run(out, CLOSED)
    assert completed.returncode == 5 and completed.stderr.strip() == "BENCH_VENDOR_RAILS_MISMATCH"
    assert not out.exists()


@pytest.mark.parametrize("where", ["repository", "existing"])
def test_an_in_repository_or_existing_destination_is_refused(tmp_path: Path, where: str) -> None:
    if where == "repository":
        out, token = ROOT / "tools/bench/vendor_open_output.json", "BENCH_OUTPUT_PATH_IN_REPOSITORY"
    else:
        out, token = tmp_path / "existing.json", "BENCH_OUTPUT_PATH_EXISTS"
        out.write_text("kept\n", encoding="utf-8")
    completed = _run(out, OPEN)
    assert completed.returncode == 5 and completed.stderr.strip() == token
    if where == "repository":
        assert not out.exists()
    else:
        assert out.read_text(encoding="utf-8") == "kept\n"
