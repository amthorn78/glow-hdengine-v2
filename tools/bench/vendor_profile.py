"""``python -m tools.bench vendor-open``: the scripted vendor-conformance profile (HDE-EPIC044 WU-PR-05).

HDE Governance §6.1.1 and §6.1.3 step 1 allow "a separate scripted
vendor-conformance profile" that uses "a fixed-response test double with a fixed
attempt sequence and fixed no-jitter backoff values".  This is that profile for the
``bench_vendor_open`` job (HDE-DIST004.3).  It is the only bench command that runs
under open rails, and it starts no harness child and no parity process; every
other bench command still refuses anything but the closed pins.

It drives the engine's own vendor client, ``engine.bodygraph.vendor_client``,
through its open-rails path with the client's injectable seams:

* ``request`` is a scripted double that replays the next pinned response of the
  current scenario and never touches a socket;
* ``sleep`` records each requested delay and advances a scripted clock;
* ``monotonic_ms`` is that clock, so the total-time deadline is evaluated exactly
  and no real time is read;
* ``wall_time`` is a constant.

The base URL's host is under the reserved ``.invalid`` name and the two keys are
fixed non-secret placeholders.  The no-network guard is installed first and must
count zero attempts.  The output holds keys, classes, counts and the pinned
values only: no payload, no header value and no timing.  It makes no claim about
the provider.

Exit 0: written and PASS; 1: written and FAIL; 5: a refusal (one value-free token
on stderr, nothing written); 2: usage.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib import error as urlerror

from tools.bench import corpus, guard, report
from tools.bench.corpus import BenchRefusal

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_REFUSAL = 5
SCHEMA = "hde_bench_vendor_open.v1"
PROFILE = "vendor_open_scripted"
#: The open rails the runner pins for ``bench_vendor_open``.
OPEN_RAILS: Mapping[str, str] = {"ALLOW_NETWORK": "1", "LANG": "C", "LC_ALL": "C", "SAFE_MODE": "0", "TZ": "UTC"}
BASE_URL = "https://vendor.invalid/v1"
BASE_HOST = "vendor.invalid"
#: Fixed non-secret placeholders; a test proves neither appears in any output.
API_KEY_PLACEHOLDER = "hde-bench-vendor-open-placeholder-api-key"
GEO_KEY_PLACEHOLDER = "hde-bench-vendor-open-placeholder-geo-key"
#: One synthetic birth record of the shape the client's own tests accept.
REQUEST_INPUT: Mapping[str, str] = {"birthdate": "1990-01-01", "birthtime": "12:00", "location": "X"}
METRIC_ROUTE = "/bodygraphs"

# The one pinned policy selection: the client's own ``HdApiClient.from_env``
# defaults, which production uses.  Each value lies in the client's pinned set and
# in HDE Governance §11.2's closed domain (both checked by test).
POLICY: Mapping[str, Any] = {
    "backoff": {"exp_base_ms": 500, "exp_ceiling_ms": 2000, "exp_factor": 2, "profile": "exponential"},
    "jitter": "none",
    "max_attempts": 3,
    "retry_on_429": False,
    "selection_source": "engine.bodygraph.vendor_client.HdApiClient.from_env defaults",
    "timeouts_ms": {"connect": 2000, "read": 5000, "total": 10000},
}
# HDE Governance §11.2.2 and §11.2.3 closed domains ([Speculative]); compared with
# the Governance text by test.
GOVERNANCE_DOMAINS: Mapping[str, tuple[Any, ...]] = {
    "connect_timeout_ms": (1000, 2000, 5000),
    "read_timeout_ms": (2000, 5000, 10000),
    "total_timeout_ms": (5000, 10000, 15000, 30000),
    "max_attempts": (1, 2, 3),
    "backoff": ("none", "fixed", "exponential"),
    "fixed_delay_ms": (250, 500, 1000),
    "exp_base_ms": (250, 500),
    "exp_ceiling_ms": (1000, 2000, 4000),
}
STATEMENTS = (
    "No live provider call was made; the vendor transport was a scripted fixed-response double.",
    "No claim about the provider is made.",
    "The profile measures no latency; no time is read, and no value here is a provider measurement.",
)

NETWORK_ERROR = "network_error"


@dataclass(frozen=True)
class Response:
    """One pinned response: an HTTP status with headers and a body, or a transport exception."""

    status: int | None
    headers: Mapping[str, str]
    body: bytes

    @property
    def label(self) -> str:
        return NETWORK_ERROR if self.status is None else str(self.status)


def _http(status: int, body: bytes = b"{}", headers: Mapping[str, str] | None = None) -> Response:
    return Response(status, dict(headers or {}), body)


_NETWORK = Response(None, {}, b"")
_OK = _http(200, b'{"bodygraph":"scripted"}', {"content-type": "application/json"})


@dataclass(frozen=True)
class Scenario:
    name: str
    responses: tuple[Response, ...]
    outcome: str  # "ok" or the typed error code
    attempts: int
    backoff_ms: tuple[int, ...]
    retry_after_ms: int | None = None


#: The pinned responses and expectations: the client's typed contract and §11.2.3's
#: schedule ``min(exp_base_ms × 2^(n−2), exp_ceiling_ms)`` before attempt ``n``.
SCENARIOS: tuple[Scenario, ...] = (
    Scenario("success_first_attempt", (_OK,), "ok", 1, ()),
    Scenario("server_error_then_success", (_http(503), _OK), "ok", 2, (500,)),
    Scenario("server_errors_exhausted", (_http(500), _http(502), _http(503)), "PROVIDER_UNAVAILABLE", 3, (500, 1000)),
    Scenario("network_error_then_success", (_NETWORK, _OK), "ok", 2, (500,)),
    Scenario("network_errors_exhausted", (_NETWORK, _NETWORK, _NETWORK), "PROVIDER_NETWORK_ERROR", 3, (500, 1000)),
    Scenario("rate_limited_not_retried", (_http(429, headers={"retry-after": "4"}),), "PROVIDER_RATE_LIMITED", 1, (), 4000),
    Scenario("unauthorized_not_retried", (_http(401),), "PROVIDER_UNAUTHORIZED", 1, ()),
    Scenario("forbidden_not_retried", (_http(403),), "PROVIDER_FORBIDDEN", 1, ()),
    Scenario("not_found_not_retried", (_http(404),), "PROVIDER_NOT_FOUND", 1, ()),
    Scenario("client_error_not_retried", (_http(400),), "PROVIDER_ERROR", 1, ()),
    Scenario("redirect_not_followed", (_http(302),), "PROVIDER_ERROR", 1, ()),
    Scenario("malformed_success_body", (_http(200, b"not json"),), "PROVIDER_BAD_RESPONSE", 1, ()),
)


class _ScriptedTransport:
    """The fixed-response double and the scripted clock for one scenario."""

    def __init__(self, responses: Sequence[Response]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.sleeps_ms: list[int] = []
        self._now_ms = 0.0

    def request(self, req: Any, timeout: float) -> tuple[int, bytes, Mapping[str, str]]:
        from urllib.parse import urlparse

        self.calls.append(
            {
                "header_names": sorted(name.lower() for name, _value in req.header_items()),
                "host": urlparse(req.full_url).hostname,
                "path": urlparse(req.full_url).path,
            }
        )
        if not self._responses:
            raise AssertionError("BENCH_VENDOR_SCRIPT_EXHAUSTED")
        response = self._responses.pop(0)
        if response.status is None:
            raise urlerror.URLError("scripted transport failure")
        return response.status, response.body, response.headers

    def sleep(self, seconds: float) -> None:
        delay_ms = int(round(seconds * 1000))
        self.sleeps_ms.append(delay_ms)
        self._now_ms += delay_ms

    def monotonic_ms(self) -> float:
        return self._now_ms


def _require_open_rails() -> None:
    if {key: os.environ.get(key) for key in OPEN_RAILS} != dict(OPEN_RAILS):
        raise BenchRefusal("BENCH_VENDOR_RAILS_MISMATCH")


def _check_out(out: Path, root: Path) -> None:
    if not out.parent.is_dir() or out.is_dir():
        raise BenchRefusal("BENCH_OUTPUT_PATH_INVALID")
    destination = out.parent.resolve() / out.name
    if destination.is_relative_to(root.resolve()):
        raise BenchRefusal("BENCH_OUTPUT_PATH_IN_REPOSITORY")
    if os.path.lexists(destination):
        raise BenchRefusal("BENCH_OUTPUT_PATH_EXISTS")


def _outcome_label(response: Response, *, last: bool, final_outcome: str) -> str:
    if response.status is None:
        return "transport"
    if last and final_outcome == "ok":
        return "ok"
    return "typed"


def run_scenario(scenario: Scenario, *, release_id: str, log_dir: Path) -> dict[str, Any]:
    """Run one scenario through the real client; return its observed record."""

    from engine.bodygraph import vendor_client as vc
    from engine.ops import metrics_vocabulary as vocabulary

    transport = _ScriptedTransport(scenario.responses)
    log_path = log_dir / f"{scenario.name}.log"
    client = vc.HdApiClient(
        base_url=BASE_URL,
        api_key=API_KEY_PLACEHOLDER,
        geo_key=GEO_KEY_PLACEHOLDER,
        release_id=release_id,
        retry=vc.VendorRetryConfig(
            max_attempts=POLICY["max_attempts"],
            profile=POLICY["backoff"]["profile"],
            exp_base_ms=POLICY["backoff"]["exp_base_ms"],
            exp_ceiling_ms=POLICY["backoff"]["exp_ceiling_ms"],
        ),
        timeouts=vc.VendorTimeouts(
            connect_timeout_ms=POLICY["timeouts_ms"]["connect"],
            read_timeout_ms=POLICY["timeouts_ms"]["read"],
            total_timeout_ms=POLICY["timeouts_ms"]["total"],
        ),
        log_path=log_path,
        rails_state=vc._rails_state_from_env(),
        request=transport.request,
        sleep=transport.sleep,
        monotonic_ms=transport.monotonic_ms,
        wall_time=lambda: 0.0,
    )
    request = client.build_request(**REQUEST_INPUT)
    error_code = None
    try:
        result = client.fetch(request)
        outcome = "ok"
        attempts = result.attempts
    except vc.VendorError as exc:
        outcome = exc.code
        error_code = exc.code
        attempts = len(transport.calls)
    except AssertionError:
        # The client asked for more responses than the scenario pins: a FAIL, never a crash.
        outcome = "BENCH_VENDOR_SCRIPT_EXHAUSTED"
        attempts = len(transport.calls)
    log_records = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()] if log_path.exists() else []
    attempt_records = []
    for index, call in enumerate(transport.calls, start=1):
        response = scenario.responses[index - 1]
        labels = {
            "attempt_idx": str(index),
            "outcome": _outcome_label(response, last=index == len(transport.calls), final_outcome=outcome),
            "rails_state": "open",
            "route": METRIC_ROUTE,
        }
        vocabulary.check_labels(labels, scripted_vendor_profile=True)
        log_record = log_records[index - 1] if index - 1 < len(log_records) else {}
        attempt_records.append(
            {
                "error_class": log_record.get("error_class", ""),
                "header_names": call["header_names"],
                "host": call["host"],
                "labels": labels,
                "response": response.label,
            }
        )
    retry_after_ms = next((r["retry_after_ms"] for r in log_records if "retry_after_ms" in r), None)
    observed = {
        "attempts": attempts,
        "backoff_ms": list(transport.sleeps_ms),
        "error_code": error_code or "",
        "outcome": outcome,
        "retry_after_ms": retry_after_ms,
    }
    expected = {
        "attempts": scenario.attempts,
        "backoff_ms": list(scenario.backoff_ms),
        "error_code": "" if scenario.outcome == "ok" else scenario.outcome,
        "outcome": scenario.outcome,
        "retry_after_ms": scenario.retry_after_ms,
    }
    calls_ok = len(transport.calls) == scenario.attempts and all(
        call["host"] == BASE_HOST and call["path"].endswith(METRIC_ROUTE) for call in transport.calls
    )
    return {
        "attempt_records": attempt_records,
        "expected": expected,
        "log_records": log_records,
        "name": scenario.name,
        "observed": observed,
        "responses": [response.label for response in scenario.responses],
        "result": "PASS" if observed == expected and calls_ok else "FAIL",
    }


def _log_summary(records: Sequence[Mapping[str, Any]], log_bytes: bytes) -> dict[str, Any]:
    from engine.bodygraph import vendor_client as vc

    keys = sorted({key for record in records for key in record})
    keys_only = set(keys) <= set(vc._VENDOR_LOG_KEYS) and all(
        record.get("rails_state") == "open_exception" for record in records
    )
    absent = all(value.encode("utf-8") not in log_bytes for value in (API_KEY_PLACEHOLDER, GEO_KEY_PLACEHOLDER))
    return {"keys": keys, "keys_only": keys_only, "placeholders_absent": absent, "records": len(records)}


def build(*, release_id: str) -> dict[str, Any]:
    """Run every scenario; return the profile's output object (before the guard is read)."""

    with tempfile.TemporaryDirectory(prefix="hde-bench-vendor-open-") as tmp:
        log_dir = Path(tmp)
        scenarios = [run_scenario(scenario, release_id=release_id, log_dir=log_dir) for scenario in SCENARIOS]
        log_bytes = b"".join(path.read_bytes() for path in sorted(log_dir.glob("*.log")))
    records = [record for scenario in scenarios for record in scenario.pop("log_records")]
    header_names = sorted({name for s in scenarios for a in s["attempt_records"] for name in a["header_names"]})
    return {
        "client_log": _log_summary(records, log_bytes),
        "policy": dict(POLICY),
        "profile": PROFILE,
        "rails": dict(sorted(OPEN_RAILS.items())),
        "rails_state": "open",
        "request": {"base_host": BASE_HOST, "header_names": header_names, "route": METRIC_ROUTE},
        "scenarios": scenarios,
        "schema_version": SCHEMA,
        "statements": list(STATEMENTS),
    }


def finish(value: dict[str, Any]) -> dict[str, Any]:
    """Add the guard and the result; the output never contains a placeholder."""

    value["guard"] = {"attempts": guard.attempts(), "kind": guard.GUARD_KIND, "refused_events": sorted(guard.REFUSED_EVENTS)}
    passed = (
        all(s["result"] == "PASS" for s in value["scenarios"])
        and value["client_log"]["keys_only"]
        and value["client_log"]["placeholders_absent"]
        and value["guard"]["attempts"] == 0
    )
    value["result"] = "PASS" if passed else "FAIL"
    return value


def command(out: Path, *, root: Path) -> int:
    """Run the profile and write its output to ``out``."""

    guard.install()
    try:
        _require_open_rails()
        _check_out(out, root)
        from engine.config.registry_loader import load_active_mechanics_bundle

        release_id = load_active_mechanics_bundle().release_id
        value = finish(build(release_id=release_id))
        data = corpus.canonical_bytes(value)
        if any(placeholder.encode("utf-8") in data for placeholder in (API_KEY_PLACEHOLDER, GEO_KEY_PLACEHOLDER)):
            raise BenchRefusal("BENCH_VENDOR_PLACEHOLDER_IN_OUTPUT")
        _check_out(out, root)
        report._write_atomic(out, data)
    except BenchRefusal as refusal:
        import sys

        print(refusal.code, file=sys.stderr)
        return EXIT_REFUSAL
    print(f"BENCH_VENDOR_OPEN:{value['result']}")
    return EXIT_PASS if value["result"] == "PASS" else EXIT_FAIL
