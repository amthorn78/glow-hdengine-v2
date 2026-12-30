import pytest

from engine.bodygraph.gates import normalize_gates
from engine.core import compute_core
from tests.config.helpers import admit_synthetic_v2_candidate

pytestmark = pytest.mark.epic007


def test_injected_bundle_closes_category_and_signal_order(tmp_path):
    # HDE-EPIC043 WU-PR-09: the switched core computes over the admitted v2 candidate bundle.
    bundle = admit_synthetic_v2_candidate(tmp_path)
    a = normalize_gates([1])
    result = compute_core(a, a, bundle, bundle.release_id)
    assert tuple(r.category_id for r in result.categories) == bundle.registry.magic10_order
    assert tuple(r.signal_id for r in result.signals) == tuple(
        s for category in bundle.registry.magic10_order for s in bundle.registry.magic10_caps[category].inputs
    )
