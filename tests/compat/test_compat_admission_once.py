"""HDE-CRD-0004 S03 (WU-PR-07): compat admission once per process, validation once per calculation.

Owner tests on synthetic releases admitted through the unchanged admission path
(``tests/config/helpers.py``), reached through the provider seam
``compute._BUNDLE_PROVIDER``, whose default, the admission owner's entry, is
served by the held-bundle provider. Admissions are counted at the one admission
call the held-bundle provider makes; validations are counted at each check's own
function. Two synthetic releases differ in member bytes (the labelled fixture
maxima, and the governed ones), so they are two release identities.

Stated limit: the narrative router reads its pack relative to the working
directory, so these tests run from the repository root.
"""
from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
import threading
from types import MappingProxyType

import pytest

from engine.compat import compute
from engine.compat.error_tokens import CompatBoundaryError
from engine.config.registry_loader import SchemaValidationError, SourceIdentity
from engine.core import core
from engine.magic10_v2 import calculation
from engine.magic10_v2 import compat as magic10_v2_compat
from engine.presenter.emitter import emit_public
from engine.serializer.canon import sercanon
from tests.config.helpers import synthetic_v2_candidate_root, write_release_manifest, v2_candidate_roster
from tests.support.pr04_fixtures import build_pack, complete_chart, inject_seams

UUID_1 = "11111111-1111-4111-8111-111111111111"
UUID_2 = "22222222-2222-4222-8222-222222222222"
SCHEMA_PATH = "schemas/magic10_compat_result_v2.schema.json"
MASKS = ((0x0F0F0F0F0F0F0F0F, 0x3333333333333333), (0xDD21D71A78F26A4E, 0x2EF2B87542BFFFDC))


class _Counted:
    def __init__(self, target):
        self.target = target
        self.calls = 0
        self._lock = threading.Lock()

    def __call__(self, *args, **kwargs):
        with self._lock:
            self.calls += 1
        return self.target(*args, **kwargs)


@pytest.fixture(scope="module")
def roots(tmp_path_factory):
    """Two synthetic releases with different release identities."""
    fixture = synthetic_v2_candidate_root(tmp_path_factory.mktemp("s03-fixture-maxima"))
    governed = synthetic_v2_candidate_root(tmp_path_factory.mktemp("s03-governed"), fixture_maxima=False)
    return fixture, governed


@pytest.fixture(scope="module")
def pack(tmp_path_factory):
    return build_pack(tmp_path_factory.mktemp("s03-pack"))


@pytest.fixture
def admissions(monkeypatch, pack):
    """Closed rails, the narrative pack, no held release, and the admission call counted."""
    inject_seams(monkeypatch, None, pack)
    monkeypatch.setattr(compute, "_ADMITTED_RELEASE", None)
    counted = _Counted(compute._load_active_mechanics_bundle_from_root)
    monkeypatch.setattr(compute, "_load_active_mechanics_bundle_from_root", counted)
    return counted


def _gates(mask: int) -> list[int]:
    return [gate for gate in range(1, 65) if mask >> (gate - 1) & 1]


def _parties(mask_a: int, mask_b: int):
    resolved_a = compute.ResolvedCompatChart(UUID_1, complete_chart(UUID_1, _gates(mask_a)), "resolved", None, None, None, None)
    resolved_b = compute.ResolvedCompatChart(UUID_2, complete_chart(UUID_2, _gates(mask_b)), "resolved", None, None, None, None)
    return compute.evaluation_party(resolved_a), compute.evaluation_party(resolved_b)


def _release_id(root) -> str:
    return hashlib.sha256((root / "catalog/manifest.json").read_bytes()).hexdigest()


# --- 1. admission once per release identity; a new identity admits again ------------------

def test_admission_runs_once_per_release_identity(monkeypatch, roots, admissions) -> None:
    fixture, governed = roots
    assert _release_id(fixture) != _release_id(governed)
    monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", functools.partial(compute._admitted_release_bundle, fixture))
    first = [compute.evaluate_pair(*_parties(*MASKS[0])) for _ in range(3)]
    assert admissions.calls == 1
    assert {row["release_id"] for row in first} == {_release_id(fixture)}
    assert compute.admitted_bundle() is compute._ADMITTED_RELEASE[1]
    assert admissions.calls == 1

    monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", functools.partial(compute._admitted_release_bundle, governed))
    second = [compute.evaluate_pair(*_parties(*MASKS[1])) for _ in range(3)]
    assert admissions.calls == 2
    assert {row["release_id"] for row in second} == {_release_id(governed)}


def test_an_injected_bundle_is_observed_and_nothing_is_held(monkeypatch, roots, admissions) -> None:
    """RK-5: a test that injects a bundle observes that bundle, never a held one."""
    fixture, governed = roots
    compute._admitted_release_bundle(fixture)
    held = compute._ADMITTED_RELEASE
    injected = compute._load_active_mechanics_bundle_from_root.target(governed)
    monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", lambda: injected)
    assert compute.evaluate_pair(*_parties(*MASKS[0]))["release_id"] == injected.release_id
    assert compute.admitted_bundle() is injected
    assert compute._ADMITTED_RELEASE is held


def test_a_refusal_propagates_and_is_never_held(tmp_path, roots, admissions) -> None:
    """A member whose bytes differ from its manifest refuses at admission, on every call."""
    root = synthetic_v2_candidate_root(tmp_path)
    member = root / "engine/magic10_v2/compat.py"
    member.write_bytes(member.read_bytes() + b"# a byte the manifest does not bind\n")
    for expected_calls in (1, 2):
        with pytest.raises(SchemaValidationError) as caught:
            compute._admitted_release_bundle(root)
        assert admissions.calls == expected_calls
        assert compute._ADMITTED_RELEASE is None
    assert "MANIFEST" in caught.value.code or "SOURCE" in caught.value.code


def test_concurrent_first_calls_admit_once(roots, admissions) -> None:
    fixture, _ = roots
    start = threading.Barrier(8)
    seen: list[object] = []
    errors: list[BaseException] = []

    def first_call() -> None:
        try:
            start.wait()
            seen.append(compute._admitted_release_bundle(fixture))
        except BaseException as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=first_call) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert admissions.calls == 1
    assert len(seen) == 8 and all(bundle is seen[0] for bundle in seen)


# --- 2. validation once per calculation (IW-1) ----------------------------------------------

def test_validation_runs_once_per_calculation(monkeypatch, roots, admissions) -> None:
    fixture, _ = roots
    bundle = compute._admitted_release_bundle(fixture)
    monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", lambda: bundle)
    counts = {
        "core._validate_bundle": _Counted(core._validate_bundle),
        "calculation._check_bundle": _Counted(calculation._check_bundle),
        "compat.validate_compat_result_v2": _Counted(magic10_v2_compat.validate_compat_result_v2),
        "compat._validator": _Counted(magic10_v2_compat._validator),
        "compute.validate_compat_result": _Counted(compute.validate_compat_result),
    }
    monkeypatch.setattr(core, "_validate_bundle", counts["core._validate_bundle"])
    monkeypatch.setattr(calculation, "_check_bundle", counts["calculation._check_bundle"])
    monkeypatch.setattr(magic10_v2_compat, "validate_compat_result_v2", counts["compat.validate_compat_result_v2"])
    monkeypatch.setattr(magic10_v2_compat, "_validator", counts["compat._validator"])
    monkeypatch.setattr(compute, "validate_compat_result", counts["compute.validate_compat_result"])
    compute.evaluate_pair(*_parties(*MASKS[0]))
    assert {name: counted.calls for name, counted in counts.items()} == {
        "core._validate_bundle": 1,
        "calculation._check_bundle": 1,
        "compat.validate_compat_result_v2": 1,
        "compat._validator": 1,
        "compute.validate_compat_result": 0,
    }


def test_the_public_calculation_entries_still_refuse_an_invalid_bundle(roots, admissions) -> None:
    fixture, _ = roots
    v2_bundle = compute._admitted_release_bundle(fixture).magic10_v2
    release_id = compute._ADMITTED_RELEASE[0]
    kernel = calculation.compute_kernel(*MASKS[0], v2_bundle)
    signals = calculation.compute_signals(kernel, v2_bundle)
    broken = dataclasses.replace(v2_bundle, maxima=MappingProxyType({}))
    for call in (
        lambda: calculation.compute_magic10_v2(*MASKS[0], broken, release_id),
        lambda: calculation.compute_category_components(kernel, signals, broken),
    ):
        with pytest.raises(SchemaValidationError) as caught:
            call()
        assert caught.value.code == calculation.MAXIMA_INVALID


# --- 3. the dormant-layer validator is bound to the release's schema identity ----------------

def test_the_dormant_validator_refuses_schema_bytes_other_than_the_release_binds(tmp_path, monkeypatch, pack) -> None:
    """A release that binds other compat v2 schema bytes than the process runs with is refused."""
    inject_seams(monkeypatch, None, pack)
    root = synthetic_v2_candidate_root(tmp_path)
    schema = json.loads((root / SCHEMA_PATH).read_bytes())
    schema["description"] = "a release whose compat v2 schema bytes differ"
    (root / SCHEMA_PATH).write_bytes(sercanon(schema, sort_keys=True))
    write_release_manifest(root, v2_candidate_roster())
    bundle = compute._load_active_mechanics_bundle_from_root(root)
    bound = next(row for row in bundle.source_identities if row.path == SCHEMA_PATH)
    on_disk = (magic10_v2_compat._ROOT / SCHEMA_PATH).read_bytes()
    assert bound.sha256 != hashlib.sha256(on_disk).hexdigest()

    pure = core.compute_core(*(p.gates for p in _parties(*MASKS[0])), bundle, bundle.release_id)
    with pytest.raises(SchemaValidationError) as caught:
        magic10_v2_compat.compat_result_v2(pure, bundle.magic10_v2, schema_identity=bound)
    assert (caught.value.code, caught.value.details["check"]) == (magic10_v2_compat.RESULT_INVALID, "schema_bytes")

    monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", lambda: bundle)
    with pytest.raises(CompatBoundaryError) as refused:
        compute.evaluate_pair(*_parties(*MASKS[0]))
    assert (refused.value.reason, refused.value.detail) == ("result_schema", "schema_bytes")
    assert refused.value.token == CompatBoundaryError("result_schema").token

    matching = SourceIdentity(SCHEMA_PATH, hashlib.sha256(on_disk).hexdigest(), len(on_disk))
    assert magic10_v2_compat.compat_result_v2(pure, bundle.magic10_v2, schema_identity=matching)["release_id"] == bundle.release_id


# --- 4. the held bundle cannot be mutated ----------------------------------------------------

def test_the_held_bundle_cannot_be_mutated(roots, admissions) -> None:
    fixture, _ = roots
    bundle = compute._admitted_release_bundle(fixture)
    held = compute._ADMITTED_RELEASE
    assert type(held) is tuple and held[1] is bundle
    core._plain(bundle)  # every reachable value is an immutable type, or this refuses
    with pytest.raises(dataclasses.FrozenInstanceError):
        bundle.release_id = "0" * 64
    with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
        bundle.magic10_v2.maxima = {}
    for mapping in (bundle.mechanics, bundle.registry.gates, bundle.magic10_v2.maxima,
                    bundle.magic10_v2.configuration, bundle.magic10_v2.centers):
        assert type(mapping) is MappingProxyType
        with pytest.raises(TypeError):
            mapping["injected"] = None
    assert type(bundle.source_identities) is tuple
    with pytest.raises(TypeError):
        held[0] = "0" * 64


# --- 5. output bytes on a synthetic release -------------------------------------------------

def test_the_held_provider_and_the_dormant_producer_give_equal_bytes(monkeypatch, roots, admissions) -> None:
    _, governed = roots
    bundle = compute._load_active_mechanics_bundle_from_root.target(governed)
    for mask_a, mask_b in MASKS:
        monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", functools.partial(compute._admitted_release_bundle, governed))
        held = emit_public(compute.evaluate_pair(*_parties(mask_a, mask_b)))
        reversed_ = emit_public(compute.evaluate_pair(*reversed(_parties(mask_a, mask_b))))
        monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", lambda: bundle)
        injected = emit_public(compute.evaluate_pair(*_parties(mask_a, mask_b)))
        dormant = magic10_v2_compat.evaluate_magic10_v2(mask_a, mask_b, bundle.magic10_v2, bundle.release_id).compat_bytes
        assert held == reversed_ == injected == dormant


# --- 10. the default seam is the admission owner's entry, served by the holder ---------------

def test_the_default_seam_is_the_admission_entry_served_once(monkeypatch, roots, admissions) -> None:
    fixture, _ = roots
    monkeypatch.setattr(compute, "_BUNDLE_PROVIDER", compute.load_active_mechanics_bundle)
    monkeypatch.setattr(compute, "_admission_execution_provenance", lambda: (fixture, ()))
    first = compute.admitted_bundle()
    rows = [compute.evaluate_pair(*_parties(*MASKS[0])) for _ in range(2)]
    assert admissions.calls == 1
    assert compute.admitted_bundle() is first is compute._ADMITTED_RELEASE[1]
    assert {row["release_id"] for row in rows} == {_release_id(fixture)}
