"""The one metrics vocabulary (HDE Governance §6.1.2; HDE-EPIC044 WU-PR-04).

Metric names, the bounded label set with its values, and the sixteen fixed
histogram edges, as HDE Governance §6.1.2 states them, and the production
route classes (HDE-EPIC044 WU-PR-12).  The bench (``tools/bench``), the
production factory's request line (``adapter/logging_filter.py``) and the
alert and dashboard definitions' test use it.  One definition: no other
module restates a name, a label, a route class or an edge.

Not a release member.  ``engine/ops/__init__.py`` does not import it; the
production factory imports it for its request line from WU-PR-12 on.
Standard library only; no I/O at import.
"""

from __future__ import annotations

from typing import Mapping

# Latency histograms (HDE Governance §6.1.2, "Latency histograms (bounded)").
ENGINE_LATENCY_MS = "engine.latency_ms"
PRESENTER_LATENCY_MS = "presenter.latency_ms"
READER_LATENCY_MS = "reader.latency_ms"  # dev harness only
HISTOGRAMS: tuple[str, ...] = (ENGINE_LATENCY_MS, PRESENTER_LATENCY_MS, READER_LATENCY_MS)

# Outcome counters (HDE Governance §6.1.2, "Outcome counters (bounded labels)").
READER_ERROR_CLASSES: tuple[str, ...] = ("usage", "typed", "transport")
READER_REQ_TOTAL = "reader.req_total"
READER_REQ_OK = "reader.req_ok"
READER_REQ_ERROR = {cls: f"reader.req_error_{cls}" for cls in READER_ERROR_CLASSES}
CLI_STDOUT_OK = "cli.stdout_ok"
CLI_STDERR_TYPED = "cli.stderr_typed"
TRANSPORT_ETAG_OK = "transport.etag_ok"
TRANSPORT_COND_304 = "transport.cond_304"
TRANSPORT_HEAD_PARITY_OK = "transport.head_parity_ok"
TRANSPORT_NO_STORE_OK = "transport.no_store_ok"
COUNTERS: tuple[str, ...] = (
    READER_REQ_TOTAL,
    READER_REQ_OK,
    *(READER_REQ_ERROR[cls] for cls in READER_ERROR_CLASSES),
    CLI_STDOUT_OK,
    CLI_STDERR_TYPED,
    TRANSPORT_ETAG_OK,
    TRANSPORT_COND_304,
    TRANSPORT_HEAD_PARITY_OK,
    TRANSPORT_NO_STORE_OK,
)

# The bounded label set (HDE Governance §6.1.2, "Label set (bounded)").
LABELS: tuple[str, ...] = ("route", "outcome", "rails_state", "profile", "attempt_idx")
LABEL_VALUES: Mapping[str, tuple[str, ...]] = {
    "outcome": ("ok", "usage", "typed", "transport"),
    "rails_state": ("open", "closed"),
    "profile": ("default", "small", "long"),
}
# ``attempt_idx`` exists only for the separately governed scripted
# vendor-conformance profile, which defines its values.
SCRIPTED_VENDOR_PROFILE_ONLY: tuple[str, ...] = ("attempt_idx",)
# Never metric labels: ``correlation_id`` is a log field (§6.1.2), and the
# Governance set holds no ``timeout_profile`` label.
NOT_METRIC_LABELS: tuple[str, ...] = ("correlation_id", "timeout_profile")

# Production route classes (HDE Governance §6.2, "canonical route class" and
# the dashboard binding's item 4; HDE-EPIC044 WU-PR-12).  The values of the
# ``route`` label on the production request line: one fixed path per §6.2
# population the production factory serves, and one class for every other
# rule and for a request no rule matches.  Each is a ``route`` path that
# ``check_labels`` accepts.
ROUTE_CLASS_OTHER = "/_other"
ROUTE_CLASSES: tuple[str, ...] = (
    "/api/reader",
    "/api/compat/v1",
    "/internal/version",
    "/ops/rails/refusal",
    "/healthz",
    "/readyz",
    ROUTE_CLASS_OTHER,
)


def route_class(rule: str | None) -> str:
    """The route class of a matched URL rule (never of the raw URL).

    ``rule`` is the matched rule's path, or ``None`` when no rule matched.
    """

    if rule in ROUTE_CLASSES and rule != ROUTE_CLASS_OTHER:
        return rule
    return ROUTE_CLASS_OTHER

# HDE Governance §6.1.2: inclusive upper edges in milliseconds, kept as the
# strings Governance writes so no float formatting can alter them.
HISTOGRAM_EDGES_MS: tuple[str, ...] = (
    "0.25", "0.5", "1", "2", "5", "10", "20", "50",
    "100", "200", "300", "500", "750", "1000", "2000", "5000",
)


def _invalid(name: str) -> ValueError:
    return ValueError(f"METRIC_LABEL_INVALID:{name}")


def _route_ok(value: object) -> bool:
    """A route path: starts with ``/``, carries no query string and no whitespace.

    HDE Governance §6.2 bars raw URLs and query strings as metric labels.
    """

    return (
        isinstance(value, str)
        and value.startswith("/")
        and "?" not in value
        and not any(ch.isspace() for ch in value)
    )


def check_labels(labels: Mapping[str, object], *, scripted_vendor_profile: bool = False) -> None:
    """Refuse any label outside the bounded set, or any value outside its set."""

    for name, value in labels.items():
        if name in NOT_METRIC_LABELS or name not in LABELS:
            raise _invalid(name)
        if name in SCRIPTED_VENDOR_PROFILE_ONLY:
            if not scripted_vendor_profile:
                raise _invalid(name)
            continue
        if name == "route":
            if not _route_ok(value):
                raise _invalid(name)
            continue
        if value not in LABEL_VALUES[name]:
            raise _invalid(name)
