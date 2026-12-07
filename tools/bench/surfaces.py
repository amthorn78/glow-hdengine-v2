"""The six measured units of the bench (HDE-EPIC044 WU-PR-03; instruction S-4).

Four governed surfaces (HDE Governance §6.1.1) and two microbenchmarks
(HDE Build Checklist — Distillation, HDE-DIST004.1).  Each unit has:

* ``prepare``: imports the code under test and builds the inputs, never inside
  a warm invocation's timer;
* ``invoke``: the timed call;
* ``check``: the outcome check against the pinned expectation, after the timer
  stops.  A failure raises ``CheckFailure``.

HDE-EPIC044 WU-PR-04 adds, outside every timer: the Reader and Presenter units
record the SHA-256 of every output that passed its check, per ordered pair
(``observations()``), so the parent can require the bytes produced under load
to equal the parity process's bytes; the Router unit adds a keys-only check.
Each unit's ``extra_checks`` names the checks WU-PR-04 adds to its entry.

No mode skips a step, omits a category, substitutes a cached partial result or
alters weights: the Core surface calls ``evaluate_pair`` with no cache.
"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Any, Sequence

from tools.bench.expected import Expectation, PairExpectation, load_chart, reader_query

DIRECTIONS = ("a_to_b", "b_to_a")
ROUTER_KEYS = frozenset({"personal_key", "shared_key"})


class CheckFailure(Exception):
    """A correctness or outcome failure; ``field`` names what differed."""

    def __init__(self, code: str, field: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.field = field


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_magic10(
    expectation: Expectation,
    pair: PairExpectation,
    release_id: object,
    rows: Sequence[tuple[object, object, object]],
) -> None:
    """HDE Governance §6.1.1 / HDE Build Notes addendum 2.2 R-2 predicate.

    In order: the release, the ten category IDs exactly once in pinned order,
    each score, each band.  ``rows`` is ``(category_id, score, band)``.
    """

    if release_id != expectation.release_id:
        raise CheckFailure("BENCH_CORRECTNESS_FAIL:release_id", "release_id")
    ids = [row[0] for row in rows]
    order = list(expectation.category_order)
    if ids != order:
        if len(ids) == len(order) and len(set(ids)) == len(ids) and set(ids) == set(order):
            raise CheckFailure("BENCH_CORRECTNESS_FAIL:category_order", "category_order")
        raise CheckFailure("BENCH_CORRECTNESS_FAIL:category_id", "category_id")
    for (_, score, _band), expected_row in zip(rows, pair.rows):
        if score != expected_row["score"] or isinstance(score, bool):
            raise CheckFailure("BENCH_CORRECTNESS_FAIL:score", "score")
    for (_, _score, band), expected_row in zip(rows, pair.rows):
        if band != expected_row["band"]:
            raise CheckFailure("BENCH_CORRECTNESS_FAIL:band", "band")


class Unit:
    name = ""
    kind = ""
    check_name = ""
    extra_checks: tuple[str, ...] = ()

    def __init__(self) -> None:
        self.expectation: Expectation | None = None
        self.items: tuple[Any, ...] = ()
        self._observed: dict[str, set[str]] = {}
        self._observed_lock = threading.Lock()

    def observe(self, item: PairExpectation, digest: str) -> None:
        """Record the SHA-256 of an output that passed its check (outside the timer)."""

        with self._observed_lock:
            self._observed.setdefault(f"{item.a}|{item.b}", set()).add(digest)

    def observations(self) -> dict[str, list[str]]:
        with self._observed_lock:
            return {key: sorted(values) for key, values in sorted(self._observed.items())}

    def prepare(self, root: Path, expectation: Expectation, workers: int) -> None:
        self.expectation = expectation
        self.items = expectation.pairs

    def invoke(self, item: Any, worker: int) -> Any:  # pragma: no cover - abstract
        raise NotImplementedError

    def check(self, item: Any, output: Any) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def outcome_failure(self) -> CheckFailure:
        return CheckFailure(f"BENCH_OUTCOME_FAIL:{self.name}", self.name)


def _parties(root: Path, expectation: Expectation) -> dict[str, Any]:
    from engine.bodygraph.resolver import resolve_compat_chart
    from engine.compat.compute import evaluation_party

    paths = sorted({path for pair in expectation.pairs for path in (pair.a, pair.b)})
    return {
        path: evaluation_party(resolve_compat_chart(load_chart(root, path), source_policy="local", env=None))
        for path in paths
    }


class CompatEngineCore(Unit):
    name = "compat_engine_core"
    kind = "governed_surface"
    check_name = "magic10_ten_categories_scores_bands"

    def prepare(self, root: Path, expectation: Expectation, workers: int) -> None:
        super().prepare(root, expectation, workers)
        from engine.compat.compute import evaluate_pair

        self._evaluate = evaluate_pair
        self._parties = _parties(root, expectation)

    def invoke(self, item: PairExpectation, worker: int) -> Any:
        return self._evaluate(self._parties[item.a], self._parties[item.b])

    def check(self, item: PairExpectation, output: Any) -> None:
        try:
            rows = [(row["category_id"], row["score"], row["band"]) for row in output["categories"]]
            release_id = output["release_id"]
        except (KeyError, TypeError):
            raise CheckFailure("BENCH_CORRECTNESS_FAIL:category_id", "category_id") from None
        check_magic10(self.expectation, item, release_id, rows)


class PresenterEmission(Unit):
    name = "presenter_emission"
    kind = "governed_surface"
    check_name = "presenter_bytes_digest"
    extra_checks = ("presenter_canonical_bytes",)

    def prepare(self, root: Path, expectation: Expectation, workers: int) -> None:
        super().prepare(root, expectation, workers)
        from engine.presenter.emitter import emit_public

        self._emit = emit_public

    def invoke(self, item: PairExpectation, worker: int) -> Any:
        return self._emit(item.compat_result)

    def check(self, item: PairExpectation, output: Any) -> None:
        digest = _sha256(output) if isinstance(output, bytes) else ""
        if digest != item.compat_result_sha256:
            raise self.outcome_failure()
        self.observe(item, digest)


class ReaderDevHarness(Unit):
    name = "reader_dev_harness"
    kind = "governed_surface"
    check_name = "reader_v1_status_and_body_digest"
    extra_checks = ("parity_bytes_identity",)

    def prepare(self, root: Path, expectation: Expectation, workers: int) -> None:
        super().prepare(root, expectation, workers)
        from adapter.http_reader import create_app

        app = create_app()
        self._clients = tuple(app.test_client() for _ in range(max(1, workers)))

    def invoke(self, item: PairExpectation, worker: int) -> Any:
        response = self._clients[worker].get("/reader", query_string=reader_query(item.a, item.b))
        return response.status_code, response.get_data()

    def check(self, item: PairExpectation, output: Any) -> None:
        status, body = output
        digest = _sha256(body)
        if status != 200 or digest != item.reader_v1_sha256:
            raise self.outcome_failure()
        self.observe(item, digest)


class NarrativeSelectionRouter(Unit):
    name = "narrative_selection_router"
    kind = "governed_surface"
    check_name = "router_keys"
    extra_checks = ("router_keys_only",)

    def prepare(self, root: Path, expectation: Expectation, workers: int) -> None:
        super().prepare(root, expectation, workers)
        from engine.narratives.router import route_keys

        self._route = route_keys

    def invoke(self, item: PairExpectation, worker: int) -> Any:
        route = self._route
        out = []
        for row in item.rows:
            out.append(route(row["category_id"], row["band"], "a_to_b"))
            out.append(route(row["category_id"], row["band"], "b_to_a"))
        return out

    def check(self, item: PairExpectation, output: Any) -> None:
        if not isinstance(output, list) or len(output) != 2 * len(item.rows):
            raise self.outcome_failure()
        for position, row in enumerate(item.rows):
            lo, hi = output[2 * position], output[2 * position + 1]
            if (
                lo.get("shared_key") != row["shared_key"]
                or hi.get("shared_key") != row["shared_key"]
                or lo.get("personal_key") != row["personal_lo_to_hi_key"]
                or hi.get("personal_key") != row["personal_hi_to_lo_key"]
            ):
                raise self.outcome_failure()
        # HDE Governance §6.2, the Router budget's hard condition: the
        # observation is keys-only (WU-PR-04).
        for keys in output:
            if set(keys) != ROUTER_KEYS:
                raise CheckFailure("BENCH_CORRECTNESS_FAIL:router_keys_only", "router_keys_only")


class MicrobenchCompatCoreComputation(Unit):
    name = "microbench_compat_core_computation"
    kind = "microbenchmark"
    check_name = "core_computation_ten_categories_scores_bands"

    def prepare(self, root: Path, expectation: Expectation, workers: int) -> None:
        super().prepare(root, expectation, workers)
        from engine.compat.compute import orient
        from engine.config.registry_loader import load_active_mechanics_bundle
        from engine.core.core import compute_core

        parties = _parties(root, expectation)
        self._bundle = load_active_mechanics_bundle()
        self._compute = compute_core
        self._oriented = {(p.a, p.b): orient(parties[p.a], parties[p.b]) for p in expectation.pairs}

    def invoke(self, item: PairExpectation, worker: int) -> Any:
        lo, hi = self._oriented[(item.a, item.b)]
        return self._compute(lo.gates, hi.gates, self._bundle, self._bundle.release_id)

    def check(self, item: PairExpectation, output: Any) -> None:
        try:
            rows = [(c.category_id, c.score, c.band) for c in output.categories]
            release_id = output.release_id
        except AttributeError:
            raise CheckFailure("BENCH_CORRECTNESS_FAIL:category_id", "category_id") from None
        check_magic10(self.expectation, item, release_id, rows)


class MicrobenchNarrativeKeyLookup(Unit):
    name = "microbench_narrative_key_lookup"
    kind = "microbenchmark"
    check_name = "narrative_key"

    def prepare(self, root: Path, expectation: Expectation, workers: int) -> None:
        super().prepare(root, expectation, workers)
        from engine.narratives.router import route_keys

        self._route = route_keys
        tuples = []
        for pair in expectation.pairs:
            for row in pair.rows:
                for direction in DIRECTIONS:
                    personal = row["personal_lo_to_hi_key"] if direction == "a_to_b" else row["personal_hi_to_lo_key"]
                    tuples.append((row["category_id"], row["band"], direction, row["shared_key"], personal))
        self.items = tuple(tuples)

    def invoke(self, item: tuple, worker: int) -> Any:
        return self._route(item[0], item[1], item[2])

    def check(self, item: tuple, output: Any) -> None:
        if not isinstance(output, dict) or output.get("shared_key") != item[3] or output.get("personal_key") != item[4]:
            raise self.outcome_failure()


UNIT_CLASSES = (
    CompatEngineCore,
    PresenterEmission,
    ReaderDevHarness,
    NarrativeSelectionRouter,
    MicrobenchCompatCoreComputation,
    MicrobenchNarrativeKeyLookup,
)
UNIT_NAMES = tuple(cls.name for cls in UNIT_CLASSES)


def unit_class(name: str) -> type[Unit]:
    for cls in UNIT_CLASSES:
        if cls.name == name:
            return cls
    raise KeyError(name)


def make_unit(name: str) -> Unit:
    return unit_class(name)()
