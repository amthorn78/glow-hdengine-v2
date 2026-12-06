from __future__ import annotations

import copy
import csv
import json
from pathlib import Path
from typing import Any

import pytest

from tools.evidence import generate_hdapi_v2_contract_inventory as generator
from tools.evidence import hdapi_v2_boundary_analyzer as boundary_analyzer
from tools.evidence import update_evidence_index as indexer

ROOT = Path(__file__).resolve().parents[2]
VENDOR_DIR = ROOT / "artifacts" / "vendor" / "hdapi_v2"
REQUIRED_PRIMARY_ARTIFACTS = [
    VENDOR_DIR / "source_inventory.json",
    VENDOR_DIR / "source_inventory.md",
    VENDOR_DIR / "openapi_validation.log",
    VENDOR_DIR / "known_anomalies.md",
    VENDOR_DIR / "endpoint_reference.csv",
    VENDOR_DIR / "contract_map.json",
    ROOT / "docs" / "acceptance_map_epic033.json",
    ROOT / "audit" / "qa" / "hde-epic033" / "token_evidence_matrix.md",
    ROOT / "audit" / "qa" / "hde-epic033" / "acceptance_map_viability.log",
    ROOT / "audit" / "docdeltas" / "hde-epic033_doc_deltas.md",
    ROOT / "audit" / "qa" / "hde-epic033" / "00_meta" / "doc_deltas.md",
]
REQUIRED_SOURCE_CACHE = [
    VENDOR_DIR / "source_cache" / "source_metadata.json",
    VENDOR_DIR / "source_cache" / "robots_preflight.body",
    VENDOR_DIR / "source_cache" / "llms_txt.body",
    VENDOR_DIR / "source_cache" / "llms-full.endpoint-tiers.txt",
    VENDOR_DIR / "source_cache" / "v2-routes.yaml",
    VENDOR_DIR / "source_cache" / "v1-routes.yaml",
    VENDOR_DIR / "source_cache" / "api-reference.openapi.json",
    VENDOR_DIR / "source_cache" / "v2_overview.body",
    VENDOR_DIR / "source_cache" / "v1_overview.body",
    VENDOR_DIR / "source_cache" / "v2_full_chart_page.body",
    VENDOR_DIR / "source_cache" / "v2_simple_chart_page.body",
    VENDOR_DIR / "source_cache" / "v2_coordinates_chart_page.body",
    VENDOR_DIR / "source_cache" / "authentication.body",
    VENDOR_DIR / "source_cache" / "rate_limiting.body",
    VENDOR_DIR / "source_cache" / "response_format.body",
    VENDOR_DIR / "source_cache" / "migration_v1_to_v2.body",
    VENDOR_DIR / "source_cache" / "coordinates_guide.body",
]
REQUIRED_ENDPOINTS = {
    ("POST", "/v2/charts"): "recommended_v2_chart",
    ("POST", "/v2/charts/simple"): "recommended_v2_chart",
    ("POST", "/v2/charts/coordinates"): "recommended_v2_chart",
    ("POST", "/v1/bodygraphs"): "legacy_v1_bodygraph",
    ("POST", "/v1/bodygraphs/simple"): "legacy_v1_bodygraph",
}
ALLOWED_TOKENS = {
    "TESTS_PASS_OK",
    "DOC_DELTA_PRESENT_OK",
    "EVIDENCE_INDEX_UPDATED_OK",
    "MACHINE_MIRROR_UPDATED_OK",
    "EVIDENCE_INDEX_HASH_OK",
    "EVIDENCE_PATHS_VALIDATED_OK",
    "EVIDENCE_PATH_PROOFS_OK",
    "JSON_CANONICAL_CHECK_OK",
}


def _assert_canonical_json(path: Path) -> dict:
    raw = path.read_bytes()
    assert raw.endswith(b"\n")
    assert not raw.endswith(b"\n\n")
    assert not raw.startswith(b"\xef\xbb\xbf")
    payload = json.loads(raw.decode("utf-8"))
    expected = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"
    assert raw == expected
    return payload


def test_hdapi_v2_primary_artifacts_exist_and_are_lf_terminated() -> None:
    for path in REQUIRED_PRIMARY_ARTIFACTS:
        assert path.exists(), path
        raw = path.read_bytes()
        assert raw, path
        assert raw.endswith(b"\n"), path
        assert b"\r\n" not in raw, path
    for path in REQUIRED_SOURCE_CACHE:
        assert path.exists(), path
        assert path.read_bytes(), path


def test_hdapi_v2_inventory_records_required_source_fields_and_ai_boundary() -> None:
    inventory = _assert_canonical_json(VENDOR_DIR / "source_inventory.json")
    assert "documentation-discovery-only" in inventory["ai_boundary"]
    assert inventory["source_mode"] == "closed-rails-source-cache"
    for key in ["llms_txt", "llms_full_txt", "v2_routes_yaml", "v1_routes_yaml", "suspect_openapi_json"]:
        source = inventory["sources"][key]
        for field in ["source_url", "final_url", "content_type", "fetch_status", "sha256", "discovered_from", "last_seen_utc", "source_classification"]:
            assert source[field] != "", (key, field)
    assert inventory["sources"]["llms_txt"]["source_classification"] == "documentation-discovery-only"
    assert inventory["sources"]["llms_full_txt"]["source_classification"] == "documentation-discovery-only"


def test_hdapi_v2_validation_and_anomaly_posture_are_consistent() -> None:
    log = (VENDOR_DIR / "openapi_validation.log").read_text(encoding="utf-8")
    assert "source_mode=closed-rails-source-cache" in log
    assert "Ruby Psych YAML parser" in log
    assert "[v2-routes.yaml] status=VALIDATED" in log
    assert "[v2-routes.yaml] openapi_3_parse=PASS" in log
    assert "[v1-routes.yaml] status=VALIDATED" in log
    assert "[route-spec-gate] status=PASS" in log
    anomalies = (VENDOR_DIR / "known_anomalies.md").read_text(encoding="utf-8")
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    if "[api-reference/openapi.json] status=VALIDATED" in log:
        assert "Decision: VALIDATED." in anomalies
        assert contract["quarantined_sources"] == []
    else:
        assert "[api-reference/openapi.json] status=QUARANTINED" in log
        assert "Decision: QUARANTINED." in anomalies
        assert contract["quarantined_sources"]
        assert contract["quarantined_sources"][0]["source_key"] == "suspect_openapi_json"


def test_hdapi_v2_endpoint_reference_distinguishes_v2_and_legacy_v1() -> None:
    rows = list(csv.DictReader((VENDOR_DIR / "endpoint_reference.csv").read_text(encoding="utf-8").splitlines()))
    observed = {(row["method"], row["path"]): row for row in rows}
    assert set(observed) == set(REQUIRED_ENDPOINTS)
    for key, family in REQUIRED_ENDPOINTS.items():
        assert observed[key]["route_family"] == family
    assert observed[("POST", "/v2/charts")]["success_envelope"].startswith("StandardResponse")
    assert "flat JSON" in observed[("POST", "/v1/bodygraphs")]["success_envelope"]
    assert observed[("POST", "/v2/charts/coordinates")]["geocode_key_requirement"] == "not needed"


def test_hdapi_v2_contract_map_is_canonical_and_non_conformance_only() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    assert "no HumanDesignAPI v2 runtime request shaping" in contract["non_conformance_claim"]
    routes = {(route["method"], route["path"]): route for route in contract["route_families"]}
    assert set(routes) == set(REQUIRED_ENDPOINTS)
    assert routes[("POST", "/v2/charts")]["route_family"] == "recommended_v2_chart"
    assert routes[("POST", "/v1/bodygraphs")]["route_family"] == "legacy_v1_bodygraph"
    if contract["quarantined_sources"]:
        assert contract["quarantined_sources"][0]["source_key"] == "suspect_openapi_json"


def test_epic033_acceptance_uses_only_allowed_existing_tokens() -> None:
    acceptance = _assert_canonical_json(ROOT / "docs" / "acceptance_map_epic033.json")
    tokens = {entry["name"] for entry in acceptance["tokens"]}
    assert tokens
    assert tokens <= ALLOWED_TOKENS
    assert all("V2" not in token and "HDAPI" not in token for token in tokens)
    text = (ROOT / "audit" / "qa" / "hde-epic033" / "token_evidence_matrix.md").read_text(encoding="utf-8")
    assert "does not mint a vendor-v2-specific token" in text


def test_hdapi_v2_index_and_path_proof_bindings_when_promoted() -> None:
    index = json.loads((ROOT / "docs" / "evidence" / "INDEX.json").read_text(encoding="utf-8"))
    mirror_lines = [json.loads(line) for line in (ROOT / "artifacts" / "evidence_index.jsonl").read_text(encoding="utf-8").splitlines() if line]
    index_paths = {entry["discovered_physical_path"] for entry in index}
    mirror_paths = {entry["discovered_physical_path"] for entry in mirror_lines}
    promoted = [path.relative_to(ROOT).as_posix() for path in REQUIRED_PRIMARY_ARTIFACTS]
    for rel in promoted:
        assert rel in index_paths
        assert rel in mirror_paths
        proof = ROOT / f"{rel}.path_proof.txt"
        assert proof.exists(), proof
        proof_text = proof.read_text(encoding="utf-8")
        assert f"path: {rel}" in proof_text
        assert "sha256: " in proof_text


def test_generator_default_closed_rails_uses_source_cache_without_network_fetch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SAFE_MODE", "1")
    monkeypatch.setenv("ALLOW_NETWORK", "0")

    def fail_fetch(_url: str) -> tuple[str, str, int | str, bytes]:
        raise AssertionError("network fetch must not run in closed-rails source-cache mode")

    monkeypatch.setattr(generator, "fetch_public_doc", fail_fetch)
    metadata, bodies = generator.load_source_cache()
    outputs = generator.render_outputs("2026-05-31T00:00:00Z", metadata, bodies, mode="closed-rails-source-cache")
    assert VENDOR_DIR / "source_inventory.json" in outputs


def test_generator_refresh_requires_explicit_open_rails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SAFE_MODE", "1")
    monkeypatch.setenv("ALLOW_NETWORK", "0")
    with pytest.raises(SystemExit, match="OPEN_RAILS_REQUIRED"):
        generator.require_open_rails_for_refresh()


def test_generator_fails_before_promoting_contract_when_route_validation_fails() -> None:
    metadata, bodies = generator.load_source_cache()
    broken = dict(bodies)
    broken["v2_routes_yaml"] = "openapi: 3.0.3\ninfo:\n  title: Human Design API — v2\n  version: 2.0.0\npaths: {}\n".encode("utf-8")
    with pytest.raises(SystemExit, match="ROUTE_SPEC_VALIDATION_FAILED"):
        generator.render_outputs("2026-05-31T00:00:00Z", metadata, broken, mode="closed-rails-source-cache")


def test_endpoint_reference_matches_source_parsed_rows() -> None:
    _metadata, bodies = generator.load_source_cache()
    parsed_rows = generator.build_endpoint_rows(
        generator.parse_yaml_openapi(bodies["v2_routes_yaml"], "v2-routes.yaml"),
        generator.parse_yaml_openapi(bodies["v1_routes_yaml"], "v1-routes.yaml"),
        bodies["llms_full_txt"].decode("utf-8"),
    )
    csv_rows = list(csv.DictReader((VENDOR_DIR / "endpoint_reference.csv").read_text(encoding="utf-8").splitlines()))
    assert csv_rows == parsed_rows


def test_source_inventory_rows_have_verified_cache_bodies() -> None:
    metadata, _bodies = generator.load_source_cache()
    inventory = _assert_canonical_json(VENDOR_DIR / "source_inventory.json")
    for key, source in inventory["sources"].items():
        cache_path = source.get("cache_path")
        assert cache_path, key
        body = (ROOT / cache_path).read_bytes()
        assert generator.sha256_bytes(body) == metadata[key]["cache_sha256"]


def test_tiers_are_parsed_from_endpoint_tier_table_cells() -> None:
    metadata, bodies = generator.load_source_cache()
    changed = dict(bodies)
    changed["llms_full_txt"] = bodies["llms_full_txt"].replace(
        b"| `POST /v2/charts`             | Full chart with all properties                             | Advanced         | Required    |",
        b"| `POST /v2/charts`             | Full chart with all properties                             | Professional     | Required    |",
    )
    outputs = generator.render_outputs("2026-05-31T00:00:00Z", metadata, changed, mode="closed-rails-source-cache")
    rows = list(csv.DictReader(outputs[VENDOR_DIR / "endpoint_reference.csv"].decode("utf-8").splitlines()))
    assert {row["path"]: row["tier"] for row in rows}["/v2/charts"] == "Professional"


def test_unavailable_suspect_openapi_does_not_block_contract_generation() -> None:
    metadata, bodies = generator.load_source_cache()
    changed_metadata = copy.deepcopy(metadata)
    changed_bodies = dict(bodies)
    changed_metadata["suspect_openapi_json"]["fetch_status"] = "404"
    changed_metadata["suspect_openapi_json"]["sha256"] = ""
    changed_metadata["suspect_openapi_json"]["cache_sha256"] = generator.sha256_bytes(b"")
    changed_bodies["suspect_openapi_json"] = b""
    outputs = generator.render_outputs("2026-05-31T00:00:00Z", changed_metadata, changed_bodies, mode="closed-rails-source-cache")
    log = outputs[VENDOR_DIR / "openapi_validation.log"].decode("utf-8")
    assert "[route-spec-gate] status=PASS" in log
    assert "[api-reference/openapi.json] fetch_status=404" in log
    contract = json.loads(outputs[VENDOR_DIR / "contract_map.json"].decode("utf-8"))
    assert contract["quarantined_sources"][0]["source_key"] == "suspect_openapi_json"


def test_epic033_mirror_chronology_matches_artifact_generation_time() -> None:
    inventory = json.loads((VENDOR_DIR / "source_inventory.json").read_text(encoding="utf-8"))
    produced = inventory["generated_at_utc"]
    for rel in [
        "artifacts/vendor/hdapi_v2/source_inventory.json",
        "artifacts/vendor/hdapi_v2/contract_map.json",
        "docs/acceptance_map_epic033.json",
    ]:
        proof = (ROOT / f"{rel}.path_proof.txt").read_text(encoding="utf-8")
        assert f"produced_at_utc: {produced}" in proof
    mirror_rows = [json.loads(line) for line in (ROOT / "artifacts/evidence_index.jsonl").read_text(encoding="utf-8").splitlines() if line]
    for row in mirror_rows:
        if row["discovered_physical_path"] in {
            "artifacts/vendor/hdapi_v2/source_inventory.json",
            "artifacts/vendor/hdapi_v2/contract_map.json",
            "docs/acceptance_map_epic033.json",
        }:
            assert row["produced_at_utc"] == produced


def test_epic034_source_selection_snapshot_is_canonical_and_derived_from_contract_map() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    snapshot = _assert_canonical_json(VENDOR_DIR / "source_selection.snapshot.json")
    assert snapshot == generator.build_source_selection_snapshot(snapshot["generated_at_utc"], contract)
    assert snapshot["source_selection_policy"]["classification_source"] == "governed contract inventory"
    assert snapshot["runtime_conformance_claim"] == "NONE"
    assert snapshot["request_shaping_claim"] == "NONE"
    assert snapshot["open_rails_vendor_smoke_claim"] == "NONE"
    assert snapshot["public_reader_change_claim"] == "NONE"
    assert snapshot["ai_scope_claim"] == "NONE"


def test_epic034_source_selection_distinguishes_v2_chart_variants_and_v1_legacy() -> None:
    snapshot = _assert_canonical_json(VENDOR_DIR / "source_selection.snapshot.json")
    routes = {(route["method"], route["path"]): route for route in snapshot["route_families"]}
    assert set(routes) == set(REQUIRED_ENDPOINTS)
    assert routes[("POST", "/v2/charts")]["route_family"] == "recommended_v2_chart"
    assert routes[("POST", "/v2/charts/simple")]["route_family"] == "recommended_v2_chart"
    assert routes[("POST", "/v2/charts/coordinates")]["route_family"] == "recommended_v2_chart"
    assert routes[("POST", "/v1/bodygraphs")]["route_family"] == "legacy_v1_bodygraph"
    assert routes[("POST", "/v1/bodygraphs/simple")]["route_family"] == "legacy_v1_bodygraph"
    assert {
        routes[("POST", "/v2/charts")]["route_variant"],
        routes[("POST", "/v2/charts/simple")]["route_variant"],
        routes[("POST", "/v2/charts/coordinates")]["route_variant"],
    } == {"full_chart", "simple_chart", "coordinates_chart"}
    assert all(route["classification_source"] == "artifacts/vendor/hdapi_v2/contract_map.json route_families" for route in routes.values())
    assert "Authorization Bearer token" in routes[("POST", "/v2/charts")]["auth_model"]
    assert "Authorization Bearer token" in routes[("POST", "/v2/charts/simple")]["auth_model"]
    assert "Authorization Bearer token" in routes[("POST", "/v2/charts/coordinates")]["auth_model"]
    assert "HD-Api-Key header" not in routes[("POST", "/v2/charts")]["auth_model"]
    assert "HD-Api-Key header" not in routes[("POST", "/v2/charts/simple")]["auth_model"]
    assert "HD-Api-Key header" not in routes[("POST", "/v2/charts/coordinates")]["auth_model"]
    assert "HD-Api-Key header" in routes[("POST", "/v1/bodygraphs")]["auth_model"]
    assert "HD-Api-Key header" in routes[("POST", "/v1/bodygraphs/simple")]["auth_model"]
    assert "Authorization Bearer token" not in routes[("POST", "/v1/bodygraphs")]["auth_model"]
    assert "Authorization Bearer token" not in routes[("POST", "/v1/bodygraphs/simple")]["auth_model"]
    assert routes[("POST", "/v2/charts")]["geocode_key_requirement"] == "required"
    assert "HD-Geocode-Key header" in routes[("POST", "/v2/charts")]["auth_model"]
    assert routes[("POST", "/v2/charts/simple")]["geocode_key_requirement"] == "required"
    assert "HD-Geocode-Key header" in routes[("POST", "/v2/charts/simple")]["auth_model"]
    assert routes[("POST", "/v2/charts/coordinates")]["geocode_key_requirement"] == "not needed"
    assert "HD-Geocode-Key header" not in routes[("POST", "/v2/charts/coordinates")]["auth_model"]
    assert routes[("POST", "/v1/bodygraphs")]["geocode_key_requirement"] == "required"
    assert "HD-Geocode-Key header" in routes[("POST", "/v1/bodygraphs")]["auth_model"]
    assert routes[("POST", "/v1/bodygraphs/simple")]["geocode_key_requirement"] == "required"
    assert "HD-Geocode-Key header" in routes[("POST", "/v1/bodygraphs/simple")]["auth_model"]
    for (method, path), route in routes.items():
        assert route["source_precedence_rank"] == 1
        assert route["source_spec"] == generator.source_spec_for(path)


def test_epic034_v1_legacy_guard_log_proves_no_silent_v1_to_v2_collapse() -> None:
    log_path = VENDOR_DIR / "v1_legacy_guard.log"
    raw = log_path.read_bytes()
    assert raw.endswith(b"\n")
    assert b"\r\n" not in raw
    log = raw.decode("utf-8")
    assert "[/v1/bodygraphs] legacy_v1_bodygraph_explicit=PASS" in log
    assert "[/v1/bodygraphs/simple] legacy_v1_bodygraph_explicit=PASS" in log
    assert "[/v1/bodygraphs] collapsed_to_recommended_v2_chart=FAIL" in log
    assert "[/v1/bodygraphs/simple] collapsed_to_recommended_v2_chart=FAIL" in log
    assert "v2_chart_route_variants_distinct=PASS" in log
    assert "status=PASS" in log


def test_epic034_source_selection_check_log_exists_and_passes() -> None:
    log_path = ROOT / "audit" / "qa" / "hde-epic034" / "pr-01" / "source_selection_check.log"
    raw = log_path.read_bytes()
    assert raw.endswith(b"\n")
    assert b"\r\n" not in raw
    log = raw.decode("utf-8")
    for check in [
        "recommended_v2_full_chart",
        "recommended_v2_simple_chart",
        "recommended_v2_coordinates_chart",
        "legacy_v1_full_bodygraph",
        "legacy_v1_simple_bodygraph",
        "v2_variants_distinguished",
        "v1_not_collapsed_to_v2",
        "v2_auth_family_bearer_only",
        "v1_auth_family_hd_api_key_only",
        "v2_location_geocode_required",
        "v1_bodygraph_geocode_required",
        "coordinates_geocode_not_needed",
        "required_geocode_auth_header_present",
        "coordinates_geocode_auth_header_absent",
        "source_authority_validated_yaml_rank1",
    ]:
        assert f"[{check}] status=PASS" in log
    assert "network_posture=closed-rails-source-cache; no live vendor calls" in log


def test_epic034_source_selection_fails_when_contract_inventory_is_missing_required_route() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    broken = copy.deepcopy(contract)
    broken["route_families"] = [route for route in broken["route_families"] if route["path"] != "/v2/charts/coordinates"]
    with pytest.raises(ValueError, match="SOURCE_SELECTION_MISSING_CONTRACT_ROUTES"):
        generator.build_source_selection_snapshot("2026-06-16T00:00:00Z", broken)


def test_epic034_source_selection_check_log_reflects_public_docs_refresh_mode() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    snapshot = generator.build_source_selection_snapshot("2026-06-16T00:00:00Z", contract)
    log = generator.build_source_selection_check_log("2026-06-16T00:00:00Z", snapshot, mode="public-docs-refresh")
    assert "network_posture=public-docs-refresh; no credentialed runtime vendor calls" in log
    assert "network_posture=closed-rails-source-cache" not in log


def test_epic034_source_selection_fails_when_auth_family_collapses() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    broken = copy.deepcopy(contract)
    for route in broken["route_families"]:
        if route["path"] == "/v1/bodygraphs":
            route["auth_model"] = "Authorization Bearer token"
    with pytest.raises(ValueError, match="SOURCE_SELECTION_AUTH_FAMILY_MISMATCH"):
        generator.build_source_selection_snapshot("2026-06-16T00:00:00Z", broken)


def test_epic034_source_selection_fails_when_auth_family_is_mixed() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    mixed_v1 = copy.deepcopy(contract)
    for route in mixed_v1["route_families"]:
        if route["path"] == "/v1/bodygraphs":
            route["auth_model"] = "HD-Api-Key header plus Authorization Bearer token"
    with pytest.raises(ValueError, match="SOURCE_SELECTION_AUTH_FAMILY_MISMATCH"):
        generator.build_source_selection_snapshot("2026-06-16T00:00:00Z", mixed_v1)

    mixed_v2 = copy.deepcopy(contract)
    for route in mixed_v2["route_families"]:
        if route["path"] == "/v2/charts":
            route["auth_model"] = "Authorization Bearer token plus HD-Api-Key header"
    with pytest.raises(ValueError, match="SOURCE_SELECTION_AUTH_FAMILY_MISMATCH"):
        generator.build_source_selection_snapshot("2026-06-16T00:00:00Z", mixed_v2)


def test_epic034_source_selection_fails_when_source_authority_drifts() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    broken_spec = copy.deepcopy(contract)
    for route in broken_spec["route_families"]:
        if route["path"] == "/v2/charts":
            route["source_spec"] = "docs.humandesignapi.nl/quarantined#/paths/~1charts/post"
    with pytest.raises(ValueError, match="SOURCE_SELECTION_SOURCE_AUTHORITY_MISMATCH"):
        generator.build_source_selection_snapshot("2026-06-16T00:00:00Z", broken_spec)

    broken_rank = copy.deepcopy(contract)
    for route in broken_rank["route_families"]:
        if route["path"] == "/v1/bodygraphs":
            route["source_precedence_rank"] = 2
    with pytest.raises(ValueError, match="SOURCE_SELECTION_SOURCE_AUTHORITY_MISMATCH"):
        generator.build_source_selection_snapshot("2026-06-16T00:00:00Z", broken_rank)


def test_epic034_source_selection_fails_when_non_coordinate_geocode_drifts() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    broken = copy.deepcopy(contract)
    for route in broken["route_families"]:
        if route["path"] == "/v2/charts/simple":
            route["geocode_key_requirement"] = "not needed"
    with pytest.raises(ValueError, match="SOURCE_SELECTION_GEOCODE_REQUIREMENT_MISMATCH"):
        generator.build_source_selection_snapshot("2026-06-16T00:00:00Z", broken)


def test_epic034_source_selection_fails_when_geocode_auth_header_drifts() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    missing_required = copy.deepcopy(contract)
    for route in missing_required["route_families"]:
        if route["path"] == "/v2/charts":
            route["auth_model"] = "Authorization Bearer token"
    with pytest.raises(ValueError, match="SOURCE_SELECTION_GEOCODE_AUTH_MISMATCH"):
        generator.build_source_selection_snapshot("2026-06-16T00:00:00Z", missing_required)

    extra_coordinates = copy.deepcopy(contract)
    for route in extra_coordinates["route_families"]:
        if route["path"] == "/v2/charts/coordinates":
            route["auth_model"] = "Authorization Bearer token plus HD-Geocode-Key header"
    with pytest.raises(ValueError, match="SOURCE_SELECTION_GEOCODE_AUTH_MISMATCH"):
        generator.build_source_selection_snapshot("2026-06-16T00:00:00Z", extra_coordinates)


def test_epic034_request_shaping_snapshot_is_canonical_secret_safe_and_contract_derived() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    source_selection = _assert_canonical_json(VENDOR_DIR / "source_selection.snapshot.json")
    ops = json.loads((ROOT / "audit" / "ops" / "hde-epic034" / "ops-01" / "fact_summary.json").read_text(encoding="utf-8"))
    snapshot = _assert_canonical_json(VENDOR_DIR / "request_shaping.snapshot.json")
    assert snapshot == generator.build_request_shaping_snapshot(snapshot["generated_at_utc"], contract, source_selection, ops)
    assert snapshot["base_url_env_var"] == "HD_API_BASE_URL"
    assert snapshot["deprecated_base_url_alias"]["env_var"] == "HDAPI_BASE_URL"
    assert snapshot["v2_auth_header_posture"] == "Authorization: Bearer <redacted>"
    assert snapshot["v1_legacy_auth_header_posture"] == "HD-Api-Key: <redacted>"
    assert "v2 chart birthdate remains YYYY-MM-DD" in snapshot["canonical_request_body_construction_proof"]
    assert "lat/lng are serialized as JSON numbers" in snapshot["canonical_request_body_construction_proof"]
    rendered = json.dumps(snapshot, sort_keys=True)
    for secret in ["api-key", "geo-key", "k_test", "Bearer api", "Bearer geo"]:
        assert secret not in rendered
    assert snapshot["live_vendor_call_claim"] == "NONE"
    assert snapshot["public_reader_change_claim"] == "NONE"
    assert snapshot["open_rails_vendor_smoke_claim"] == "NONE"
    assert snapshot["runtime_conformance_claim"] == "NONE"
    assert snapshot["ai_scope_claim"] == "NONE"


def test_epic034_request_shaping_auth_base_url_and_geocode_postures() -> None:
    snapshot = _assert_canonical_json(VENDOR_DIR / "request_shaping.snapshot.json")
    routes = {route["endpoint_path"]: route for route in snapshot["routes"]}
    for path in ["/v2/charts", "/v2/charts/simple", "/v2/charts/coordinates"]:
        assert routes[path]["auth_header_posture"] == "Authorization: Bearer <redacted>"
        assert "HD-Api-Key" not in routes[path]["auth_header_posture"]
        assert routes[path]["credential_env_var"] == "HD_API_KEY"
        assert routes[path]["content_type_posture"] == "application/json"
    for path in ["/v1/bodygraphs", "/v1/bodygraphs/simple"]:
        assert routes[path]["auth_header_posture"] == "HD-Api-Key: <redacted>"
        assert "Bearer" not in routes[path]["auth_header_posture"]
    assert routes["/v2/charts"]["geocode_env_var"] == "GEO_API_KEY"
    assert routes["/v2/charts"]["geocode_header_posture"] == "HD-Geocode-Key: <redacted>"
    assert routes["/v2/charts/simple"]["geocode_header_posture"] == "HD-Geocode-Key: <redacted>"
    assert routes["/v2/charts/coordinates"]["geocode_header_posture"] == "not applicable"


def test_epic034_request_shaping_check_log_exists_and_passes() -> None:
    log_path = ROOT / "audit" / "qa" / "hde-epic034" / "pr-02" / "request_shaping_check.log"
    raw = log_path.read_bytes()
    assert raw.endswith(b"\n")
    assert b"\r\n" not in raw
    log = raw.decode("utf-8")
    for check in [
        "closed_rails_generation", "no_live_vendor_call_attempted", "v2_bearer_auth_posture",
        "v1_legacy_hd_api_key_posture", "geocode_posture", "canonical_base_url_key_posture",
        "deprecated_alias_posture", "no_secret_values_emitted",
    ]:
        assert f"[{check}] status=PASS" in log
    assert "[evidence_index_and_path_proof_posture] status=PASS" not in log
    assert "evidence_index_and_path_proof_posture=validated_by_update_evidence_index_and_validate_evidence_paths_not_generator" in log
    assert "status=PASS" in log


def test_epic034_request_shaping_fails_on_ops_fact_summary_missing_required_fact() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    source_selection = _assert_canonical_json(VENDOR_DIR / "source_selection.snapshot.json")
    with pytest.raises(ValueError, match="OPS01_FACT_SUMMARY_INCOMPLETE"):
        generator.build_request_shaping_snapshot("2026-06-17T00:00:00Z", contract, source_selection, {"PR-02": "proceed"})


def test_epic034_request_shaping_outputs_do_not_depend_on_existing_source_selection_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(generator, "SOURCE_SELECTION_SNAPSHOT", tmp_path / "missing-source-selection.snapshot.json")
    metadata, bodies = generator.load_source_cache()
    outputs = generator.render_outputs("2026-06-17T00:00:00Z", metadata, bodies, mode="closed-rails-source-cache")
    assert generator.REQUEST_SHAPING_SNAPSHOT in outputs
    assert generator.REQUEST_SHAPING_CHECK_LOG in outputs


def test_epic034_request_shaping_rejects_ops01_blocker_wording() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    source_selection = _assert_canonical_json(VENDOR_DIR / "source_selection.snapshot.json")
    ops = json.loads((ROOT / "audit" / "ops" / "hde-epic034" / "ops-01" / "fact_summary.json").read_text(encoding="utf-8"))
    ops["pr02_can_proceed_safely"] = "blocker: PR-02 must not proceed until PO approval is recorded"
    with pytest.raises(ValueError, match="pr02_can_proceed_safely"):
        generator.build_request_shaping_snapshot("2026-06-17T00:00:00Z", contract, source_selection, ops)


def test_epic034_request_shaping_artifacts_are_closed_rails_only_for_public_doc_refresh() -> None:
    metadata, bodies = generator.load_source_cache()
    outputs = generator.render_outputs("2026-06-17T00:00:00Z", metadata, bodies, mode="public-docs-refresh")
    assert generator.REQUEST_SHAPING_SNAPSHOT not in outputs
    assert generator.REQUEST_SHAPING_CHECK_LOG not in outputs


def test_epic034_request_shaping_closed_rails_generation_requires_env_pins(monkeypatch: pytest.MonkeyPatch) -> None:
    metadata, bodies = generator.load_source_cache()
    monkeypatch.delenv("SAFE_MODE", raising=False)
    with pytest.raises(SystemExit, match="CLOSED_RAILS_REQUIRED_FOR_REQUEST_SHAPING"):
        generator.render_outputs("2026-06-17T00:00:00Z", metadata, bodies, mode="closed-rails-source-cache")


def test_epic034_public_doc_refresh_removes_stale_pr02_outputs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    stale = [tmp_path / "request_shaping.snapshot.json", tmp_path / "request_shaping.snapshot.json.path_proof.txt", tmp_path / "request_shaping_check.log", tmp_path / "request_shaping_check.log.path_proof.txt"]
    for path in stale:
        path.write_text("stale\n", encoding="utf-8")
    monkeypatch.setattr(generator, "REQUEST_SHAPING_OUTPUTS", tuple(stale))
    monkeypatch.setattr(generator, "EPIC034_CLOSED_RAILS_DERIVED_OUTPUTS", tuple(stale))
    generator.remove_request_shaping_outputs()
    assert all(not path.exists() for path in stale)


def test_epic034_public_doc_refresh_removes_stale_pr03_response_mapping_outputs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    stale = [
        tmp_path / "request_shaping.snapshot.json",
        tmp_path / "request_shaping.snapshot.json.path_proof.txt",
        tmp_path / "request_shaping_check.log",
        tmp_path / "request_shaping_check.log.path_proof.txt",
        tmp_path / "response_mapping.snapshot.json",
        tmp_path / "response_mapping.snapshot.json.path_proof.txt",
        tmp_path / "response_mapping_check.log",
        tmp_path / "response_mapping_check.log.path_proof.txt",
    ]
    for path in stale:
        path.write_text("stale\n", encoding="utf-8")
    monkeypatch.setattr(generator, "EPIC034_CLOSED_RAILS_DERIVED_OUTPUTS", tuple(stale))
    generator.remove_request_shaping_outputs()
    assert all(not path.exists() for path in stale)


def _without_epic034_registration(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hide the HDE-EPIC034 evidence registration (HDE-EPIC044 WU-PR-01), whose rows the
    loaders produced before; only the superseded-key sets' work on the payload remains."""
    registered = indexer.registered_changes()
    registered.pop("HDE-EPIC034", None)
    monkeypatch.setattr(indexer, "registered_changes", lambda: dict(registered))


def _epic034_rows(constant: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    """A former list's rows: its static rows plus the HDE-EPIC034 registration's rows."""
    return {entry["artifact_key"]: entry for entry in (*constant, *indexer.registered_entries("HDE-EPIC034"))}


def test_epic034_pr02_stale_index_rows_are_removed_when_outputs_are_absent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    stale_payload = [
        {"artifact_key": "hdapi_v2.request_shaping", "discovered_physical_path": "artifacts/vendor/hdapi_v2/request_shaping.snapshot.json"},
        {"artifact_key": "epic034.pr02.request_shaping_check", "discovered_physical_path": "audit/qa/hde-epic034/pr-02/request_shaping_check.log"},
        {"artifact_key": "keep", "discovered_physical_path": "artifacts/keep.txt"},
    ]
    index_path = tmp_path / "INDEX.json"
    index_path.write_text(json.dumps(stale_payload), encoding="utf-8")
    monkeypatch.setattr(indexer, "HUMAN_INDEX", index_path)
    monkeypatch.setattr(indexer, "_load_epic034_pr02_entries", lambda: [])
    _without_epic034_registration(monkeypatch)
    loaded = indexer._load_human_index()
    keys = {(entry["artifact_key"], entry["discovered_physical_path"]) for entry in loaded}
    assert ("hdapi_v2.request_shaping", "artifacts/vendor/hdapi_v2/request_shaping.snapshot.json") not in keys
    assert ("epic034.pr02.request_shaping_check", "audit/qa/hde-epic034/pr-02/request_shaping_check.log") not in keys
    assert ("keep", "artifacts/keep.txt") in keys


def test_epic034_pr03_stale_index_rows_are_removed_when_outputs_are_absent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    stale_payload = [
        {"artifact_key": "hdapi_v2.response_mapping", "discovered_physical_path": "artifacts/vendor/hdapi_v2/response_mapping.snapshot.json"},
        {"artifact_key": "epic034.pr03.response_mapping_check", "discovered_physical_path": "audit/qa/hde-epic034/pr-03/response_mapping_check.log"},
        {"artifact_key": "epic034.pr03.doc_deltas", "discovered_physical_path": "audit/docdeltas/hde-epic034_doc_deltas.md"},
        {"artifact_key": "epic034.pr03.qa_meta_doc_deltas", "discovered_physical_path": "audit/qa/hde-epic034/00_meta/doc_deltas.md"},
        {"artifact_key": "keep", "discovered_physical_path": "artifacts/keep.txt"},
    ]
    index_path = tmp_path / "INDEX.json"
    index_path.write_text(json.dumps(stale_payload), encoding="utf-8")
    monkeypatch.setattr(indexer, "HUMAN_INDEX", index_path)
    monkeypatch.setattr(indexer, "_load_epic034_pr03_entries", lambda: [])
    _without_epic034_registration(monkeypatch)
    loaded = indexer._load_human_index()
    keys = {(entry["artifact_key"], entry["discovered_physical_path"]) for entry in loaded}
    assert ("hdapi_v2.response_mapping", "artifacts/vendor/hdapi_v2/response_mapping.snapshot.json") not in keys
    assert ("epic034.pr03.response_mapping_check", "audit/qa/hde-epic034/pr-03/response_mapping_check.log") not in keys
    assert ("epic034.pr03.doc_deltas", "audit/docdeltas/hde-epic034_doc_deltas.md") not in keys
    assert ("epic034.pr03.qa_meta_doc_deltas", "audit/qa/hde-epic034/00_meta/doc_deltas.md") not in keys
    assert ("keep", "artifacts/keep.txt") in keys


def test_epic034_pr02_request_shaping_check_index_row_does_not_claim_tests_pass() -> None:
    rows = _epic034_rows(indexer.EPIC034_PR02_PRIMARY_ARTIFACTS)

    row = rows["epic034.pr02.request_shaping_check"]
    assert row["tokens"] == ["EVIDENCE_PATH_PROOFS_OK"]
    assert "TESTS_PASS_OK" not in row["tokens"]
    assert "pytest" not in row["notes"].lower()
    assert "indexed separately" not in row["notes"].lower()


def test_epic034_response_mapping_snapshot_is_canonical_secret_safe_and_contract_derived() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    source_selection = _assert_canonical_json(VENDOR_DIR / "source_selection.snapshot.json")
    request_shaping = _assert_canonical_json(VENDOR_DIR / "request_shaping.snapshot.json")
    ops = json.loads((ROOT / "audit" / "ops" / "hde-epic034" / "ops-01" / "fact_summary.json").read_text(encoding="utf-8"))
    snapshot = _assert_canonical_json(VENDOR_DIR / "response_mapping.snapshot.json")
    assert snapshot["epic_id"] == "HDE-EPIC035"
    assert snapshot["pf09_subtask_id"] == "HDE-FERM008.4"
    assert snapshot["live_vendor_call_claim"] == "NONE"
    assert snapshot["no_claims"]["full_hdapi_v2_runtime_conformance"] == "NONE"
    assert snapshot["no_claims"]["public_reader_change"] == "NONE"
    assert snapshot["live_vendor_call_claim"] == "NONE"
    assert snapshot["normalized_data_path_proof_claim"] == "NONE"
    assert snapshot["ai_scope_claim"] == "NONE"
    assert snapshot["data_payload_body_emitted"] is False
    assert snapshot["no_compatibility_by_inference"] is True
    rendered = json.dumps(snapshot, sort_keys=True)
    for secret in ["api-key", "geo-key", "k_test", "Bearer api", "Bearer geo"]:
        assert secret not in rendered


def test_epic034_response_mapping_preserves_envelope_fields_and_route_variants() -> None:
    snapshot = _assert_canonical_json(VENDOR_DIR / "response_mapping.snapshot.json")
    routes = {row["endpoint_path"]: row for row in snapshot["route_family_identity"]["v2_chart_routes"]}
    assert routes["/v2/charts"]["data_schema"] == "ChartResult"
    assert routes["/v2/charts/simple"]["data_schema"] == "ChartSimpleResult"
    assert routes["/v2/charts/coordinates"]["data_schema"] == "ChartResult"
    for route in routes.values():
        assert set(["success", "errorCode", "type", "data"]) <= set(route["response_envelope_fields"])
        assert route["auth_header_posture"] == "Authorization: Bearer <redacted>"


def test_epic034_response_mapping_records_schema_gap_for_bodygraph_cache_and_compat() -> None:
    snapshot = _assert_canonical_json(VENDOR_DIR / "response_mapping.snapshot.json")
    gap = snapshot["adapter_schema_gap"]
    assert snapshot["schema_gap_status"] == "GAP_RECORDED"
    assert "no ChartResult/ChartSimpleResult-to-BodyGraph adapter" in gap["bodygraph_boundary"]
    assert "not proven" in gap["cache_boundary"]
    assert "person_uid" in gap["compat_boundary"]
    assert "adapter" in snapshot["schema_gap_summary"]
    assert snapshot["no_compatibility_by_inference"] is True


def test_epic034_response_mapping_check_log_exists_and_passes() -> None:
    log_path = ROOT / "audit" / "qa" / "hde-epic034" / "pr-03" / "response_mapping_check.log"
    raw = log_path.read_bytes()
    assert raw.endswith(b"\n")
    assert b"\r\n" not in raw
    log = raw.decode("utf-8")
    for check in [
        "closed_rails_generation", "no_live_vendor_call_attempted", "response_type_preservation",
        "success_status_handling", "errorCode_handling", "data_payload_identity_posture",
        "route_variant_preservation", "internal_target_posture_or_schema_gap_recorded",
        "internal_loci_inspected", "no_compatibility_by_inference_claim", "no_normalized_data_path_proof_claimed",
        "no_vendor_payload_bodies_emitted", "no_secret_values_emitted",
    ]:
        assert f"[{check}] status=PASS" in log
    assert "evidence_index_and_path_proof_posture=validated_by_update_evidence_index_and_validate_evidence_paths_not_generator" in log
    assert "status=PASS" in log


def test_epic034_response_mapping_rejects_unproven_data_schema() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    source_selection = _assert_canonical_json(VENDOR_DIR / "source_selection.snapshot.json")
    request_shaping = _assert_canonical_json(VENDOR_DIR / "request_shaping.snapshot.json")
    ops = json.loads((ROOT / "audit" / "ops" / "hde-epic034" / "ops-01" / "fact_summary.json").read_text(encoding="utf-8"))
    broken = copy.deepcopy(contract)
    for route in broken["route_families"]:
        if route["path"] == "/v2/charts":
            route["success_envelope"] = "StandardResponse with type=ChartResult and data=BodygraphResponse"
    with pytest.raises(ValueError, match="RESPONSE_MAPPING_ROUTE_SCHEMA_MISMATCH"):
        generator.build_response_mapping_snapshot("2026-06-18T00:00:00Z", broken, source_selection, request_shaping, ops)


def test_epic034_response_mapping_rejects_route_specific_schema_drift_with_allowed_schema() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    source_selection = _assert_canonical_json(VENDOR_DIR / "source_selection.snapshot.json")
    request_shaping = _assert_canonical_json(VENDOR_DIR / "request_shaping.snapshot.json")
    ops = json.loads((ROOT / "audit" / "ops" / "hde-epic034" / "ops-01" / "fact_summary.json").read_text(encoding="utf-8"))
    broken = copy.deepcopy(contract)
    for route in broken["route_families"]:
        if route["path"] == "/v2/charts/simple":
            route["success_envelope"] = "StandardResponse with type=ChartResult and data=ChartResult"
    with pytest.raises(ValueError, match="RESPONSE_MAPPING_ROUTE_SCHEMA_MISMATCH:/v2/charts/simple"):
        generator.build_response_mapping_snapshot("2026-06-18T00:00:00Z", broken, source_selection, request_shaping, ops)


def test_epic034_response_mapping_rejects_missing_standard_response_fields() -> None:
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    source_selection = _assert_canonical_json(VENDOR_DIR / "source_selection.snapshot.json")
    request_shaping = _assert_canonical_json(VENDOR_DIR / "request_shaping.snapshot.json")
    ops = json.loads((ROOT / "audit" / "ops" / "hde-epic034" / "ops-01" / "fact_summary.json").read_text(encoding="utf-8"))
    broken = copy.deepcopy(contract)
    for route in broken["route_families"]:
        if route["path"] == "/v2/charts":
            route["response_envelope_fields"] = ["timestamp", "message", "type", "data"]
    with pytest.raises(ValueError, match="RESPONSE_MAPPING_ENVELOPE_FIELDS_MISSING:/v2/charts:success,errorCode"):
        generator.build_response_mapping_snapshot("2026-06-18T00:00:00Z", broken, source_selection, request_shaping, ops)


def test_epic034_contract_inventory_rejects_standard_response_field_drift() -> None:
    metadata, bodies = generator.load_source_cache()
    spec = generator.parse_yaml_openapi(bodies["v2_routes_yaml"], "v2-routes.yaml")
    spec["components"]["schemas"]["StandardResponse"]["required"].remove("success")
    with pytest.raises(ValueError, match="STANDARD_RESPONSE_FIELDS_MISSING:success"):
        generator.standard_response_fields(spec, version="v2")


def test_epic034_response_mapping_fails_when_internal_locus_missing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    missing = "engine/bodygraph/missing_for_response_mapping.py"
    monkeypatch.setattr(generator, "RESPONSE_MAPPING_INTERNAL_LOCI", (missing,))
    contract = _assert_canonical_json(VENDOR_DIR / "contract_map.json")
    source_selection = _assert_canonical_json(VENDOR_DIR / "source_selection.snapshot.json")
    request_shaping = _assert_canonical_json(VENDOR_DIR / "request_shaping.snapshot.json")
    ops = json.loads((ROOT / "audit" / "ops" / "hde-epic034" / "ops-01" / "fact_summary.json").read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="RESPONSE_MAPPING_INTERNAL_LOCUS_MISSING"):
        generator.build_response_mapping_snapshot("2026-06-18T00:00:00Z", contract, source_selection, request_shaping, ops)


def test_epic034_pr03_response_mapping_index_rows_use_approved_tokens_only() -> None:
    rows = _epic034_rows(indexer.EPIC034_PR03_PRIMARY_ARTIFACTS)
    approved = {
        "JSON_CANONICAL_CHECK_OK", "EVIDENCE_INDEX_UPDATED_OK", "MACHINE_MIRROR_UPDATED_OK",
        "EVIDENCE_PATHS_VALIDATED_OK", "EVIDENCE_PATH_PROOFS_OK", "TESTS_PASS_OK", "DOC_DELTA_PRESENT_OK",
    }
    assert set(rows["hdapi_v2.response_mapping"]["tokens"]) <= approved
    assert set(rows["epic034.pr03.response_mapping_check"]["tokens"]) <= approved
    assert set(rows["epic034.pr03.doc_deltas"]["tokens"]) <= approved
    assert set(rows["epic034.pr03.qa_meta_doc_deltas"]["tokens"]) <= approved
    assert "TESTS_PASS_OK" not in rows["epic034.pr03.response_mapping_check"]["tokens"]


def test_epic034_current_doc_deltas_are_not_indexed_as_pr01_after_pr03_update() -> None:
    pr01_rows = {entry["artifact_key"]: entry for entry in indexer.EPIC034_PR01_PRIMARY_ARTIFACTS}
    pr03_rows = {entry["artifact_key"]: entry for entry in indexer.EPIC034_PR03_PRIMARY_ARTIFACTS}
    assert "epic034.pr01.doc_deltas" not in pr01_rows
    assert "epic034.pr01.qa_meta_doc_deltas" not in pr01_rows
    assert pr03_rows["epic034.pr03.doc_deltas"]["record_type"] == "epic034_pr03_doc_delta"
    assert pr03_rows["epic034.pr03.qa_meta_doc_deltas"]["record_type"] == "epic034_pr03_doc_delta"


def test_epic034_adapter_boundary_proof_exists_and_passes() -> None:
    proof_path = VENDOR_DIR / "adapter_boundary_proof.log"
    proof = proof_path.read_text(encoding="utf-8")
    assert proof.endswith("\n")
    assert "\r\n" not in proof
    required = [
        "observed_adapter_http_home_posture=adapter package owns Flask HTTP home",
        "observed_presenter_emitter_posture=presenter/emitter remains byte-authoritative",
        "observed_vendor_seam_posture=engine.bodygraph.vendor_client remains sanctioned BodyGraph/vendor external-I/O seam",
        "no_second_http_home_claim=PASS",
        "no_adapter_bypass_claim=PASS",
        "no_presenter_bypass_claim=PASS",
        "no_ad_hoc_serialization_claim=PASS",
        "no_pure_compute_external_io_claim=PASS",
        "no_live_vendor_success_claim=NONE",
        "no_public_reader_change_claim=NONE",
        "no_open_rails_smoke_claim=NONE",
        "no_HDE-FERM007.5_claim=NONE",
        "no_HDE-FERM008_claim=NONE",
        "no_AI_scope_claim=NONE",
        "status=PASS",
    ]
    for needle in required:
        assert needle in proof


def test_epic034_boundary_check_log_exists_and_binds_prior_families() -> None:
    log_path = ROOT / "audit" / "qa" / "hde-epic034" / "pr-04" / "boundary_check.log"
    log = log_path.read_text(encoding="utf-8")
    assert log.endswith("\n")
    assert "\r\n" not in log
    for check in [
        "closed_rails_generation",
        "no_live_vendor_call_attempted",
        "adapter_http_home_posture_inspected",
        "presenter_emitter_posture_inspected",
        "vendor_seam_posture_inspected",
        "no_second_http_home_check_passed",
        "no_adapter_bypass_check_passed",
        "no_presenter_bypass_check_passed",
        "no_ad_hoc_serialization_check_passed",
        "no_pure_compute_external_io_check_passed",
        "pr01_pr02_pr03_pr04_evidence_family_binding_checked",
        "no_unsupported_scope_claim_emitted",
    ]:
        assert f"[{check}] status=PASS" in log
    assert "evidence_index_and_path_proof_posture=validated_by_update_evidence_index_and_validate_evidence_paths_not_generator" in log
    assert "status=PASS" in log


def test_epic034_adapter_boundary_builder_fails_closed_on_missing_locus(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", ("adapter/missing_for_boundary.py",))
    source_selection = _assert_canonical_json(VENDOR_DIR / "source_selection.snapshot.json")
    request_shaping = _assert_canonical_json(VENDOR_DIR / "request_shaping.snapshot.json")
    response_mapping = _assert_canonical_json(VENDOR_DIR / "response_mapping.snapshot.json")
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_LOCUS_MISSING"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", source_selection, request_shaping, response_mapping)


def test_epic034_pr04_index_rows_use_approved_tokens_only() -> None:
    rows = {entry["artifact_key"]: entry for entry in json.loads((ROOT / "docs" / "evidence" / "INDEX.json").read_text(encoding="utf-8"))}
    approved = {"JSON_CANONICAL_CHECK_OK", "EVIDENCE_INDEX_UPDATED_OK", "MACHINE_MIRROR_UPDATED_OK", "EVIDENCE_PATHS_VALIDATED_OK", "EVIDENCE_PATH_PROOFS_OK", "TESTS_PASS_OK", "DOC_DELTA_PRESENT_OK"}
    for key in ["hdapi_v2.adapter_boundary_proof", "epic034.pr04.boundary_check", "epic034.pr04.doc_deltas", "epic034.pr04.qa_meta_doc_deltas"]:
        assert key in rows
        assert set(rows[key].get("tokens", [])) <= approved


def test_epic034_pr05_closed_rails_refusal_artifacts_are_lf_terminated_and_complete() -> None:
    proof_path = VENDOR_DIR / "closed_rails_refusal.txt"
    log_path = ROOT / "audit" / "qa" / "hde-epic034" / "pr-05" / "closed_rails_check.log"
    for path in [proof_path, log_path]:
        raw = path.read_bytes()
        assert raw.endswith(b"\n"), path
        assert b"\r\n" not in raw, path
    proof = proof_path.read_text(encoding="utf-8")
    for needle in [
        "work_item=PR-05",
        "epic_id=HDE-EPIC034",
        "pf09_subtask_ids=HDE-FERM007.5,HDE-FERM008.1",
        "rails=SAFE_MODE=1 ALLOW_NETWORK=0 LC_ALL=C LANG=C TZ=UTC",
        "configured_base_url_version_owner=HD_API_BASE_URL",
        "chart_resource_paths_tested=charts,charts/simple,charts/coordinates",
        "legacy_resource_paths_tested=bodygraphs,bodygraphs/simple",
        "typed_refusal_posture=PROVIDER_REFUSED",
        "canonical_base_url_key_posture=HD_API_BASE_URL",
        "deprecated_alias_posture=HDAPI_BASE_URL compatibility-only",
        "v2_auth_posture=Authorization: Bearer <redacted>",
        "v1_legacy_auth_posture=HD-Api-Key: <redacted>",
        "geocode_header_posture=HD-Geocode-Key: <redacted> where required",
        "no_live_vendor_call_claim=NONE",
        "no_open_rails_smoke_claim=NONE",
        "no_runtime_v2_conformance_claim=NONE",
        "no_public_reader_change_claim=NONE",
        "no_AI_scope_claim=NONE",
        "status=PASS",
    ]:
        assert needle in proof
    log = log_path.read_text(encoding="utf-8")
    for predicate in [
        "source_selection_artifact_present",
        "request_shaping_artifact_present",
        "response_mapping_artifact_present",
        "adapter_boundary_proof_present",
        "ops01_fact_summary_present",
        "closed_rails_safe_mode_1",
        "closed_rails_allow_network_0",
        "chart_resource_paths_refuse_without_external_io",
        "configured_base_url_version_changes_final_url",
        "no_double_version_prefix",
        "chart_auth_uses_authorization_bearer",
        "chart_does_not_use_hd_api_key_header",
        "legacy_uses_hd_api_key_header",
        "legacy_does_not_use_bearer_auth",
        "hd_api_base_url_canonical",
        "hdapi_base_url_alias_compatibility_only",
        "base_url_conflict_fails_closed",
        "typed_refusal_deterministic",
        "two_run_identity",
        "no_live_vendor_call_claim",
        "no_open_rails_smoke_claim",
        "no_public_reader_change_claim",
        "no_ai_scope_claim",
    ]:
        assert f"[{predicate}] status=PASS" in log


def test_epic034_pr05_index_rows_use_approved_tokens_only() -> None:
    rows = {entry["artifact_key"]: entry for entry in json.loads((ROOT / "docs" / "evidence" / "INDEX.json").read_text(encoding="utf-8"))}
    approved = {"NO_EXTERNAL_IO_ON_REFUSAL_OK", "TWO_RUN_IDENTITY_OK", "EVIDENCE_PATH_PROOFS_OK"}
    for key in ["hdapi_v2.closed_rails_refusal", "epic034.pr05.closed_rails_check"]:
        assert key in rows
        assert set(rows[key].get("tokens", [])) <= approved


def test_epic034_pr05_refusal_builder_exercises_each_v2_route(monkeypatch: pytest.MonkeyPatch) -> None:
    from urllib.parse import urlparse

    from engine.bodygraph import vendor_client

    monkeypatch.setenv("SAFE_MODE", "1")
    monkeypatch.setenv("ALLOW_NETWORK", "0")
    source_selection, request_shaping, response_mapping = _epic034_boundary_inputs()
    boundary_proof, _checks = generator.build_adapter_boundary_proof(
        "2026-06-23T00:00:00Z",
        source_selection,
        request_shaping,
        response_mapping,
    )
    observed_paths: list[str] = []

    def refusing_request(req, timeout):
        observed_paths.append(urlparse(req.full_url).path)
        raise vendor_client.VendorError("PROVIDER_REFUSED", "closed rails")

    monkeypatch.setattr(vendor_client.HdApiClient, "_default_request", staticmethod(refusing_request))
    proof, check_log = generator.build_closed_rails_refusal_proof(
        "2026-06-23T00:00:00Z",
        source_selection,
        request_shaping,
        response_mapping,
        boundary_proof,
        {"ops": "present"},
    )

    assert observed_paths == [
        "/v2/charts",
        "/v2/charts",
        "/v2/charts/simple",
        "/v2/charts/simple",
        "/v2/charts/coordinates",
        "/v2/charts/coordinates",
    ]
    assert "stable-timestamp proof/log bytes match across two render passes" in proof
    assert "[two_run_identity] status=PASS" in check_log


def _epic034_boundary_inputs() -> tuple[dict, dict, dict]:
    return (
        _assert_canonical_json(VENDOR_DIR / "source_selection.snapshot.json"),
        _assert_canonical_json(VENDOR_DIR / "request_shaping.snapshot.json"),
        _assert_canonical_json(VENDOR_DIR / "response_mapping.snapshot.json"),
    )


def _write_boundary_temp(directory: Path, name: str, body: str) -> str:
    path = directory / name
    path.write_text(body, encoding="utf-8")
    return path.as_posix()


W003_REQUIRED_TAXONOMY_GROUPS = set(boundary_analyzer.REQUIRED_BOUNDARY_TAXONOMY_GROUPS)
W003_TAXONOMY_ROWS = [
    {
        "case_id": "W003-route-registration-direct-blueprint-hooks",
        "group": "route_registration_surfaces",
        "description": "direct route decorators, blueprint registration, error handlers, and request hooks are analyzer-owned route-registration evidence",
        "fixture": "current_repo",
        "locus_type": "adapter",
        "expected_classification": boundary_analyzer.BOUNDARY_ALLOWED,
        "expected_verdict": "PASS",
        "expected_category": "adapter_route_registration",
        "proof_fragment": "discovered Flask adapter registrations",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-public-route-signature-baseline",
        "group": "public_route_signatures",
        "description": "path/method/endpoint/source public signatures reconcile only through analyzer baseline truth",
        "fixture": "current_repo",
        "locus_type": "adapter",
        "expected_classification": boundary_analyzer.BOUNDARY_ALLOWED,
        "expected_verdict": "PASS",
        "expected_category": "public_routes",
        "proof_fragment": "reconcile with governed PR-04 baseline",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-route-drift-fail-closed",
        "group": "public_route_signatures",
        "description": "unreconciled public route drift remains unknown / fail-closed for W-004 follow-up, never PASS",
        "fixture": "unexpected_public_route",
        "locus_type": "adapter",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
        "expected_verdict": "UNKNOWN",
        "expected_category": "public_routes",
        "proof_fragment": "route drift fails closed",
        "scope": "W-004 follow-up visible",
    },
    {
        "case_id": "W003-response-producing-presenter-valid",
        "group": "response_producing_paths",
        "description": "public response-producing paths require analyzer-proven presenter/emitter provenance",
        "fixture": "current_repo",
        "locus_type": "adapter",
        "expected_classification": boundary_analyzer.BOUNDARY_ALLOWED,
        "expected_verdict": "PASS",
        "expected_category": "response_producing_paths",
        "proof_fragment": "explicit presenter/emitter provenance",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-presenter-valid-cross-file-helper",
        "group": "presenter_valid_paths",
        "description": "valid presenter/emitter and helper provenance must be owned by the analyzer",
        "fixture": "current_repo",
        "locus_type": "adapter",
        "expected_classification": boundary_analyzer.BOUNDARY_ALLOWED,
        "expected_verdict": "PASS",
        "expected_category": "presenter_provenance",
        "proof_fragment": "sanctioned presenter/emitter calls",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-presenter-bypass-raw-string",
        "group": "presenter_bypass_paths",
        "description": "raw public route responses are presenter bypasses and cannot render as PASS",
        "fixture": "plain_response_route",
        "locus_type": "adapter",
        "expected_classification": boundary_analyzer.BOUNDARY_FORBIDDEN,
        "expected_verdict": "FAIL",
        "expected_category": "presenter_provenance",
        "proof_fragment": "presenter provenance is not proven",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-serializer-family-direct-json",
        "group": "serializer_families",
        "description": "direct ad-hoc JSON serializer families are forbidden outside allowed helpers",
        "fixture": "direct_json_serializer",
        "locus_type": "adapter",
        "expected_classification": boundary_analyzer.BOUNDARY_FORBIDDEN,
        "expected_verdict": "FAIL",
        "expected_category": "serializer_paths",
        "proof_fragment": "ad-hoc serializer path",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-external-io-alias-family",
        "group": "external_io_families",
        "description": "adapter HTTP client aliases and direct external-I/O families remain forbidden outside the vendor seam",
        "fixture": "adapter_requests_alias",
        "locus_type": "adapter",
        "expected_classification": boundary_analyzer.BOUNDARY_FORBIDDEN,
        "expected_verdict": "FAIL",
        "expected_category": "external_io_paths",
        "proof_fragment": "outside sanctioned vendor seam",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-import-alias-shadowing",
        "group": "import_and_alias_forms",
        "description": "import aliases and local shadowing are classified by analyzer provenance instead of renderer assumptions",
        "fixture": "fake_emit_fn",
        "locus_type": "adapter",
        "expected_classification": boundary_analyzer.BOUNDARY_FORBIDDEN,
        "expected_verdict": "FAIL",
        "expected_category": "presenter_provenance",
        "proof_fragment": "presenter provenance is not proven",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-cross-file-helper-chain",
        "group": "cross_file_helper_chains",
        "description": "helper pass-through chains are allowed only when presenter provenance remains proven",
        "fixture": "current_repo",
        "locus_type": "adapter",
        "expected_classification": boundary_analyzer.BOUNDARY_ALLOWED,
        "expected_verdict": "PASS",
        "expected_category": "presenter_provenance",
        "proof_fragment": "sanctioned presenter/emitter calls",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-vendor-guard-provenance",
        "group": "vendor_guard_provenance",
        "description": "vendor external-I/O must be tied to closed-rails guard provenance",
        "fixture": "current_repo",
        "locus_type": "vendor_seam",
        "expected_classification": boundary_analyzer.BOUNDARY_ALLOWED,
        "expected_verdict": "PASS",
        "expected_category": "guard_provenance",
        "proof_fragment": "closed-rails guard entrypoint",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-pure-compute-forbidden-operation",
        "group": "pure_compute_forbidden_operations",
        "description": "pure compute external-I/O operations are forbidden or fail-closed rather than presenter PASS",
        "fixture": "pure_compute_requests",
        "locus_type": "pure_compute",
        "expected_classification": boundary_analyzer.BOUNDARY_FORBIDDEN,
        "expected_verdict": "FAIL",
        "expected_category": "pure_compute_external_io",
        "proof_fragment": "pure compute external-I/O capability",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-public-internal-route-classification",
        "group": "public_internal_route_classification",
        "description": "internal/dev route posture is excluded from public signature claims while public drift stays fail-closed",
        "fixture": "current_repo",
        "locus_type": "adapter",
        "expected_classification": boundary_analyzer.BOUNDARY_ALLOWED,
        "expected_verdict": "PASS",
        "expected_category": "public_routes",
        "proof_fragment": "governed PR-04 baseline",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-pr01-pr04-evidence-family-binding",
        "group": "evidence_family_binding",
        "description": "PR-01 through PR-04 evidence-family binding remains analyzer-owned with index/path-proof validation delegated",
        "fixture": "current_repo",
        "locus_type": "evidence_tool",
        "expected_classification": boundary_analyzer.BOUNDARY_ALLOWED,
        "expected_verdict": "PASS",
        "expected_category": "evidence_binding_posture",
        "proof_fragment": "PR-01/PR-02/PR-03 dependency payloads are present",
        "scope": "W-003 in scope",
    },
    {
        "case_id": "W003-unsupported-scope-out-of-scope-visible",
        "group": "unsupported_scope_no_claims",
        "description": "HDE-FERM007.5, HDE-FERM008, runtime/live/open-rails/public-reader/new-home/AI scope remains visibly out of scope",
        "fixture": "current_repo",
        "locus_type": "evidence_tool",
        "expected_classification": boundary_analyzer.BOUNDARY_OUT_OF_SCOPE,
        "expected_verdict": "PASS",
        "expected_category": "hde_ferm007_5_runtime_v2_live_open_rails_ai_scope",
        "proof_fragment": "outside W-003 / HDE-FERM007.4",
        "scope": "follow-up/out of scope visible",
    },
]


def _finding_by_category(result: dict[str, Any], category: str) -> dict[str, Any]:
    return next(finding for finding in result["findings"] if finding["category"] == category)


def _w003_result_for_row(row: dict[str, str], tmp_path: Path) -> dict[str, Any]:
    source_selection, request_shaping, response_mapping = _epic034_boundary_inputs()
    fixture = row["fixture"]
    bodies = {
        "unexpected_public_route": ("unexpected_public_route.py", "from flask import Flask\nfrom engine.presenter.emitter import emit_public\napp = Flask(__name__)\nSAFE_MODE='1'\n@app.route('/unexpected-public')\ndef unexpected_public():\n    return emit_public({'ok': True})\n"),
        "plain_response_route": ("plain_response_route.py", "from flask import Flask\nfrom engine.presenter.emitter import emit_public\napp = Flask(__name__)\nSAFE_MODE='1'\n@app.route('/good')\ndef good():\n    return emit_public({'ok': True})\n@app.route('/plain')\ndef plain():\n    return 'plain text response'\n"),
        "direct_json_serializer": ("direct_json_serializer.py", "import json\nfrom flask import Flask\nfrom engine.presenter.emitter import emit_public\napp = Flask(__name__)\nSAFE_MODE='1'\n@app.route('/good')\ndef good():\n    return emit_public({'ok': True})\ndef helper(payload):\n    return json.dumps(payload)\n"),
        "adapter_requests_alias": ("adapter_requests_alias.py", "import requests as rq\nfrom flask import Flask\nfrom engine.presenter.emitter import emit_public\napp = Flask(__name__)\nSAFE_MODE='1'\n@app.route('/good')\ndef good():\n    return emit_public({'ok': True})\ndef leak():\n    return rq.get('https://vendor.test')\n"),
        "fake_emit_fn": ("fake_emit_fn.py", "from flask import Flask\napp = Flask(__name__)\nSAFE_MODE='1'\ndef emit_fn(payload):\n    return 'plain'\n@app.route('/bad')\ndef bad():\n    return emit_fn({'ok': False})\n"),
        "pure_compute_requests": ("pure_compute_requests.py", "import requests\ndef compute():\n    return requests.get('https://vendor.test')\n"),
    }
    if fixture == "current_repo":
        return _epic034_analyzer_result()
    name, body = bodies[fixture]
    rel = _write_boundary_temp(tmp_path, name, body)
    adapter_loci = (rel,) if row["locus_type"] == "adapter" else generator.ADAPTER_BOUNDARY_ADAPTER_LOCI
    pure_loci = (rel,) if row["locus_type"] == "pure_compute" else generator.ADAPTER_BOUNDARY_PURE_COMPUTE_LOCI
    baseline = tuple(boundary_analyzer._adapter_public_route_signatures(adapter_loci))
    if fixture == "unexpected_public_route":
        baseline = ("adapter/other.py:app.route:/expected:GET:expected",)
    return boundary_analyzer.analyze_adapter_boundary(
        source_selection=source_selection,
        request_shaping=request_shaping,
        response_mapping=response_mapping,
        adapter_loci=adapter_loci,
        canonical_adapter_loci=generator.ADAPTER_BOUNDARY_CANONICAL_ADAPTER_LOCI,
        presenter_loci=generator.ADAPTER_BOUNDARY_PRESENTER_LOCI,
        vendor_seam_loci=generator.ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI,
        pure_compute_loci=pure_loci,
        public_route_baseline=baseline,
        evidence_tool_loci=("tools/evidence/generate_hdapi_v2_contract_inventory.py", "tools/evidence/hdapi_v2_boundary_analyzer.py"),
    )


def test_epic034_w003_taxonomy_required_groups_are_complete_and_visible() -> None:
    groups = {row["group"] for row in W003_TAXONOMY_ROWS}
    assert groups >= W003_REQUIRED_TAXONOMY_GROUPS
    result = _epic034_analyzer_result()
    assert set(result["required_taxonomy_groups"]) == W003_REQUIRED_TAXONOMY_GROUPS
    assert result["missing_taxonomy_groups"] == []
    assert set(result["boundary_taxonomy"]) == W003_REQUIRED_TAXONOMY_GROUPS
    assert result["checks"]["table_driven_boundary_taxonomy_applied"] is True
    assert result["checks"]["required_taxonomy_groups_visible"] is True
    for group, row in result["boundary_taxonomy"].items():
        expected_case_classes = set(boundary_analyzer.BOUNDARY_TAXONOMY_REQUIRED_CASE_CLASSIFICATIONS[group])
        assert set(row["required_case_classifications"]) == expected_case_classes
        assert row["coverage_status"] == "covered_by_w003_invariant_suite"
        assert "classification" not in row
        assert "verdict" not in row


def test_epic034_w003_taxonomy_covers_all_classifications_and_fail_closed() -> None:
    classifications = {row["expected_classification"] for row in W003_TAXONOMY_ROWS}
    assert classifications == {
        boundary_analyzer.BOUNDARY_ALLOWED,
        boundary_analyzer.BOUNDARY_FORBIDDEN,
        boundary_analyzer.BOUNDARY_UNKNOWN,
        boundary_analyzer.BOUNDARY_OUT_OF_SCOPE,
    }
    for row in W003_TAXONOMY_ROWS:
        if row["expected_classification"] in {boundary_analyzer.BOUNDARY_UNKNOWN, boundary_analyzer.BOUNDARY_FORBIDDEN}:
            finding = boundary_analyzer.boundary_finding(row["expected_category"], row["expected_classification"], "PASS", ["synthetic.py"], row["description"])
            assert boundary_analyzer.finding_passes(finding) is False, row["case_id"]


def test_epic034_w003_taxonomy_rendering_does_not_relabel_negative_groups_as_current_pass() -> None:
    proof, _checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert "boundary_taxonomy group=presenter_bypass_paths finding_category=presenter_provenance classification=allowed verdict=PASS" not in proof
    assert "boundary_taxonomy group=pure_compute_forbidden_operations finding_category=pure_compute_external_io classification=allowed verdict=PASS" not in proof
    assert "boundary_taxonomy group=presenter_bypass_paths" in proof
    assert "required_case_classifications=[\"forbidden\",\"unknown / fail-closed\"]" in proof
    assert "coverage_status=covered_by_w003_invariant_suite" in proof
    assert "presenter_bypass_path_taxonomy_verdict=covered:PASS required_case_classifications=[\"forbidden\",\"unknown / fail-closed\"]" in proof
    assert "presenter_bypass_path_taxonomy_verdict=covered:PASS current=allowed:PASS" not in proof


@pytest.mark.parametrize("row", W003_TAXONOMY_ROWS, ids=[row["case_id"] for row in W003_TAXONOMY_ROWS])
def test_epic034_w003_taxonomy_rows_are_analyzer_owned(row: dict[str, str], tmp_path: Path) -> None:
    result = _w003_result_for_row(row, tmp_path)
    finding = _finding_by_category(result, row["expected_category"])
    assert finding["classification"] == row["expected_classification"]
    assert finding["verdict"] == row["expected_verdict"]
    assert row["proof_fragment"] in finding["reason"]
    if finding["classification"] == boundary_analyzer.BOUNDARY_ALLOWED:
        assert finding["details"] or row["expected_category"] in {"serializer_paths", "pure_compute_external_io", "evidence_binding_posture"}
    if finding["classification"] in {boundary_analyzer.BOUNDARY_UNKNOWN, boundary_analyzer.BOUNDARY_FORBIDDEN}:
        assert result["verdict_status"] != "PASS"



def test_epic034_adapter_boundary_fails_closed_on_second_http_home_and_pure_io(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    bad_vendor = _write_boundary_temp(tmp_path, "bad_vendor.py", "from flask import Flask\nfrom urllib import request as urlrequest\nALLOW_NETWORK='0'\nSAFE_MODE='1'\n")
    bad_compute = _write_boundary_temp(tmp_path, "bad_compute.py", "import requests\n")
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI", (bad_vendor,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PURE_COMPUTE_LOCI", (bad_compute,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_second_http_home.*no_pure_compute_external_io"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


@pytest.mark.parametrize(
    "body",
    [
        "from flask import Flask\nimport requests\ndef route():\n    return requests.request('GET', 'https://example.invalid')\nSAFE_MODE='1'\n",
        "from flask import Flask\nimport requests\ndef route():\n    return requests.get('https://example.invalid')\nSAFE_MODE='1'\n",
        "from flask import Flask\nimport httpx\ndef route():\n    return httpx.Client().post('https://example.invalid')\nSAFE_MODE='1'\n",
        "from flask import Flask\nimport urllib.request\ndef route():\n    return urllib.request.urlopen('https://example.invalid')\nSAFE_MODE='1'\n",
    ],
)
def test_epic034_adapter_boundary_fails_closed_on_common_adapter_external_io(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_adapter = _write_boundary_temp(tmp_path, "bad_adapter.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_requires_adapter_presenter_use_not_only_presenter_module(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    bad_adapter = _write_boundary_temp(tmp_path, "jsonify_adapter.py", "from flask import Flask, jsonify\napp = Flask(__name__)\nSAFE_MODE='1'\n@app.route('/bad')\ndef route():\n    return jsonify({'ok': True})\n")
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_fails_closed_on_json_dumps_serializer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    bad_adapter = _write_boundary_temp(tmp_path, "serializer_adapter.py", "from flask import Flask\nfrom engine.presenter.emitter import emit_public\nimport json\ndef route():\n    return json.dumps({'ok': True})\nSAFE_MODE='1'\n")
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_ad_hoc_serialization"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_pr04_superseded_rows_are_removed_when_outputs_absent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    stale_rows = [
        {"artifact_key": "hdapi_v2.adapter_boundary_proof", "discovered_physical_path": "artifacts/vendor/hdapi_v2/adapter_boundary_proof.log"},
        {"artifact_key": "epic034.pr04.boundary_check", "discovered_physical_path": "audit/qa/hde-epic034/pr-04/boundary_check.log"},
    ]
    human_index = tmp_path / "INDEX.json"
    human_index.write_text(json.dumps(stale_rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(indexer, "ROOT", tmp_path)
    monkeypatch.setattr(indexer, "HUMAN_INDEX", human_index)
    # tmp_path has no catalog/manifest.json, from which the updater derives the
    # release label (and refuses without one); this test concerns supersession.
    label = "current-release capture: release 0.0.0, release_id " + "0" * 64
    monkeypatch.setattr(indexer, "_current_release_label", lambda: label)
    # HDE-CRD-0003 S13 (WU-PR-04): Epic close admission now reads the tracked sources
    # under ROOT/audit at each call, so the temporary root holds an empty audit/.
    (tmp_path / "audit").mkdir()
    rows = indexer._load_human_index()
    row_keys = {(row["artifact_key"], row["discovered_physical_path"]) for row in rows}
    assert not row_keys & indexer.EPIC034_PR04_SUPERSEDED_INDEX_KEYS


def test_epic034_adapter_boundary_proof_includes_compat_handler_locus() -> None:
    proof = (VENDOR_DIR / "adapter_boundary_proof.log").read_text(encoding="utf-8")
    assert "engine/http/compat_handler.py" in proof


@pytest.mark.parametrize(
    "body",
    [
        "from flask import Flask\nimport urllib3\ndef route():\n    return urllib3.PoolManager().request('GET', 'https://example.invalid')\nSAFE_MODE='1'\n",
        "from flask import Flask\nfrom urllib3 import PoolManager\ndef route():\n    return PoolManager().request('GET', 'https://example.invalid')\nSAFE_MODE='1'\n",
    ],
)
def test_epic034_adapter_boundary_fails_closed_on_urllib3_adapter_io(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_adapter = _write_boundary_temp(tmp_path, "urllib3_adapter.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


@pytest.mark.parametrize(
    "body",
    [
        "from flask import Flask\nfrom engine.presenter.emitter import emit_public\nimport json as j\ndef route():\n    return j.dumps({'ok': True})\nSAFE_MODE='1'\n",
        "from flask import Flask\nfrom engine.presenter.emitter import emit_public\nfrom json import dumps\ndef route():\n    return dumps({'ok': True})\nSAFE_MODE='1'\n",
    ],
)
def test_epic034_adapter_boundary_fails_closed_on_json_serializer_aliases(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_adapter = _write_boundary_temp(tmp_path, "serializer_alias_adapter.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_ad_hoc_serialization"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_detects_one_route_bypassing_presenter_among_good_routes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, jsonify
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/bad')
def bad():
    return jsonify({'ok': True})
"""
    bad_adapter = _write_boundary_temp(tmp_path, "mixed_routes.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


@pytest.mark.parametrize(
    "body",
    [
        "import socket\ndef compute():\n    return socket.create_connection(('example.invalid', 443))\n",
        "import subprocess\ndef compute():\n    return subprocess.run(['curl', 'https://example.invalid'])\n",
    ],
)
def test_epic034_adapter_boundary_fails_closed_on_non_http_pure_compute_io(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_compute = _write_boundary_temp(tmp_path, "bad_compute.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PURE_COMPUTE_LOCI", (bad_compute,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_pure_compute_external_io"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


@pytest.mark.parametrize(
    "body",
    [
        "from starlette.applications import Starlette\nfrom urllib import request as urlrequest\nALLOW_NETWORK='0'\nSAFE_MODE='1'\n",
        "import fastapi.routing\nfrom urllib import request as urlrequest\nALLOW_NETWORK='0'\nSAFE_MODE='1'\n",
    ],
)
def test_epic034_adapter_boundary_fails_closed_on_vendor_http_home_submodules(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_vendor = _write_boundary_temp(tmp_path, "bad_vendor_home.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI", (bad_vendor,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_second_http_home"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_fails_closed_when_presenter_uses_json_dumps(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    bad_presenter = _write_boundary_temp(tmp_path, "bad_presenter.py", "import json\ndef emit_public(payload):\n    return json.dumps(payload).encode('utf-8')\n")
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PRESENTER_LOCI", (bad_presenter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_ad_hoc_serialization"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_uses_in_memory_prior_evidence_when_files_absent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(generator, "ROOT", tmp_path)
    adapter_dir = tmp_path / "adapter"
    adapter_dir.mkdir()
    presenter_dir = tmp_path / "engine" / "presenter"
    presenter_dir.mkdir(parents=True)
    vendor_dir = tmp_path / "engine" / "bodygraph"
    vendor_dir.mkdir(parents=True)
    compat_dir = tmp_path / "engine" / "compat"
    compat_dir.mkdir(parents=True)
    (adapter_dir / "app.py").write_text("from flask import Flask\nfrom engine.presenter.emitter import emit_public\nSAFE_MODE='1'\ndef route():\n    return emit_public({'ok': True})\n", encoding="utf-8")
    (presenter_dir / "emitter.py").write_text("def emit_public(payload):\n    return b'{}\\n'\n", encoding="utf-8")
    (vendor_dir / "vendor.py").write_text("from urllib import request as urlrequest\nALLOW_NETWORK='0'\nSAFE_MODE='1'\n", encoding="utf-8")
    (compat_dir / "compute.py").write_text("def compute():\n    return {}\n", encoding="utf-8")
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", ("adapter/app.py",))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PRESENTER_LOCI", ("engine/presenter/emitter.py",))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI", ("engine/bodygraph/vendor.py",))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PURE_COMPUTE_LOCI", ("engine/compat/compute.py",))
    proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert checks["prior_evidence_families_bound"] is True
    assert "status=PASS" in proof


@pytest.mark.parametrize(
    "body",
    [
        "from flask import Flask\nimport socket\ndef route():\n    return socket.create_connection(('example.invalid', 443))\nSAFE_MODE='1'\n",
        "from flask import Flask\nimport subprocess\ndef route():\n    return subprocess.run(['curl', 'https://example.invalid'])\nSAFE_MODE='1'\n",
    ],
)
def test_epic034_adapter_boundary_fails_closed_on_adapter_socket_or_subprocess_io(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_adapter = _write_boundary_temp(tmp_path, "adapter_non_http_io.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


@pytest.mark.parametrize(
    "body",
    [
        "from flask import Flask\nfrom requests import get as rget\ndef route():\n    return rget('https://example.invalid')\nSAFE_MODE='1'\n",
        "from flask import Flask\nfrom urllib.request import urlopen as open_url\ndef route():\n    return open_url('https://example.invalid')\nSAFE_MODE='1'\n",
    ],
)
def test_epic034_adapter_boundary_fails_closed_on_aliased_http_helpers(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_adapter = _write_boundary_temp(tmp_path, "aliased_http.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


@pytest.mark.parametrize(
    "route_body",
    [
        "return {'ok': True}",
        "return [1, 2, 3]",
        "return make_response({'ok': True})",
        "return current_app.json.response({'ok': True})",
        "return Response('{\\\"ok\\\":true}', mimetype='application/json')",
    ],
)
def test_epic034_adapter_boundary_fails_closed_on_flask_implicit_json_responses(monkeypatch: pytest.MonkeyPatch, route_body: str, tmp_path: Path) -> None:
    body = f"""
from flask import Flask, Response, current_app, make_response
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({{'ok': True}})
@app.route('/bad')
def bad():
    {route_body}
"""
    bad_adapter = _write_boundary_temp(tmp_path, "implicit_json.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_detects_deep_helper_chain_presenter_bypass(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, jsonify
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
def helper2():
    return jsonify({'ok': True})
def helper1():
    return helper2()
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/bad')
def bad():
    return helper1()
"""
    bad_adapter = _write_boundary_temp(tmp_path, "deep_bypass.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_ignores_nested_closure_emit_public(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, jsonify
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/bad')
def bad():
    def nested_presenter():
        return emit_public({'ok': True})
    return jsonify({'ok': True})
"""
    bad_adapter = _write_boundary_temp(tmp_path, "nested_closure.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_checks_errorhandler_routes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, jsonify
app = Flask(__name__)
SAFE_MODE='1'
@app.errorhandler(500)
def error_handler(exc):
    return jsonify({'error': 'boom'}), 500
"""
    bad_adapter = _write_boundary_temp(tmp_path, "errorhandler.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_detects_alternate_json_branch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, jsonify, request
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/maybe')
def maybe():
    if request.args.get('bad'):
        return jsonify({'ok': False})
    return emit_public({'ok': True})
"""
    bad_adapter = _write_boundary_temp(tmp_path, "alternate_branch.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_pr04_doc_delta_rows_supersede_pr03_doc_delta_rows() -> None:
    rows = {entry["artifact_key"]: entry for entry in json.loads((ROOT / "docs" / "evidence" / "INDEX.json").read_text(encoding="utf-8"))}
    assert "epic034.pr04.doc_deltas" in rows
    assert "epic034.pr04.qa_meta_doc_deltas" in rows
    assert "epic034.pr03.doc_deltas" not in rows
    assert "epic034.pr03.qa_meta_doc_deltas" not in rows


@pytest.mark.parametrize(
    "body",
    [
        "from flask import Flask\nimport requests\ndef route():\n    session = requests.Session()\n    return session.get('https://example.invalid')\nSAFE_MODE='1'\n",
        "from flask import Flask\nimport requests\ndef route():\n    session = requests.Session()\n    return session.post('https://example.invalid')\nSAFE_MODE='1'\n",
    ],
)
def test_epic034_adapter_boundary_fails_closed_on_session_variable_io(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_adapter = _write_boundary_temp(tmp_path, "session_adapter.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_detects_aliased_flask_jsonify(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from flask import jsonify as js
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/bad')
def bad():
    return js({'ok': True})
"""
    bad_adapter = _write_boundary_temp(tmp_path, "aliased_jsonify.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_checks_before_request_hooks(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
app = Flask(__name__)
SAFE_MODE='1'
@app.before_request
def guard():
    return {'error': 'blocked'}
"""
    bad_adapter = _write_boundary_temp(tmp_path, "before_request.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_detects_helper_returning_dict(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
def helper():
    return {'ok': False}
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/bad')
def bad():
    return helper()
"""
    bad_adapter = _write_boundary_temp(tmp_path, "helper_dict.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_fails_closed_on_typed_session_variable_io(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
import requests
SAFE_MODE='1'
def route():
    session: requests.Session = requests.Session()
    return session.get('https://example.invalid')
"""
    bad_adapter = _write_boundary_temp(tmp_path, "typed_session_adapter.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_checks_add_url_rule_views(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, jsonify
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
def bad():
    return jsonify({'ok': False})
app.add_url_rule('/bad', 'bad', bad)
"""
    bad_adapter = _write_boundary_temp(tmp_path, "add_url_rule.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_detects_helper_returned_via_local_variable(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
def helper():
    return {'ok': False}
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/bad')
def bad():
    resp = helper()
    return resp
"""
    bad_adapter = _write_boundary_temp(tmp_path, "local_var_helper.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_fails_closed_on_stdlib_http_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
import http.client
SAFE_MODE='1'
def route():
    conn = http.client.HTTPSConnection('example.invalid')
    conn.request('GET', '/')
    return 'ok'
"""
    bad_adapter = _write_boundary_temp(tmp_path, "stdlib_http_client.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_detects_direct_canonical_bytes_response(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, Response
from engine.presenter.emitter import emit_public
from engine.util import canon
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/bad')
def bad():
    return Response(canon.sercanon({'ok': False}), mimetype='application/json')
"""
    bad_adapter = _write_boundary_temp(tmp_path, "canonical_response.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_vendor_guard_ignores_comment_only_safe_mode_mentions(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from urllib import request as urlrequest
# SAFE_MODE and ALLOW_NETWORK are mentioned here only, not as a guard.
def fetch():
    return urlrequest.urlopen('https://example.invalid')
"""
    bad_vendor = _write_boundary_temp(tmp_path, "unguarded_vendor.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI", (bad_vendor,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_VENDOR_GUARD_UNEXPECTED"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_boundary_fails_closed_on_prior_unsupported_scope_claim() -> None:
    source_selection, request_shaping, response_mapping = _epic034_boundary_inputs()
    drifted = dict(request_shaping)
    drifted["live_vendor_call_claim"] = "CLAIMED"
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_unsupported_scope_claim"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", source_selection, drifted, response_mapping)


def test_epic034_adapter_boundary_fails_closed_on_aiohttp_adapter_call(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
import aiohttp
SAFE_MODE='1'
def route():
    session = aiohttp.ClientSession()
    return session.get('https://example.invalid')
"""
    bad_adapter = _write_boundary_temp(tmp_path, "aiohttp_adapter.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_detects_flask_tuple_json_response(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/bad')
def bad():
    return {'error': 'blocked'}, 400
"""
    bad_adapter = _write_boundary_temp(tmp_path, "tuple_response.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_pure_compute_detects_imported_os_system(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from os import system
def compute():
    return system('curl https://example.invalid')
"""
    bad_compute = _write_boundary_temp(tmp_path, "imported_system_compute.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PURE_COMPUTE_LOCI", (bad_compute,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_pure_compute_external_io"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_vendor_guard_fails_on_local_session_fetch_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
import requests
from urllib import request as urlrequest
def guarded_entry(env):
    if env.get('SAFE_MODE') and not env.get('ALLOW_NETWORK'):
        raise RuntimeError('refused')
def fetch():
    session = requests.Session()
    return session.get('https://example.invalid')
"""
    bad_vendor = _write_boundary_temp(tmp_path, "vendor_session_fetch.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI", (bad_vendor,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_VENDOR_GUARD_UNEXPECTED"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


@pytest.mark.parametrize(
    "body",
    [
        """
import requests
SAFE_MODE='1'
def route(req):
    session = requests.Session()
    return session.send(req)
""",
        """
import httpx
SAFE_MODE='1'
def route():
    return httpx.stream('GET', 'https://example.invalid')
""",
        """
import httpx
SAFE_MODE='1'
def route():
    client = httpx.AsyncClient()
    return client.get('https://example.invalid')
""",
    ],
)
def test_epic034_adapter_boundary_fails_closed_on_send_stream_async_client(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_adapter = _write_boundary_temp(tmp_path, "adapter_http_variants.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_detects_module_qualified_flask_response(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
import flask
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/bad')
def bad():
    return flask.Response('{\"ok\":true}', mimetype='application/json')
"""
    bad_adapter = _write_boundary_temp(tmp_path, "flask_response.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_checks_blueprint_app_errorhandler(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Blueprint, Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
bp = Blueprint('bp', __name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
@bp.app_errorhandler(404)
def not_found(error):
    return {'error': 'missing'}, 404
"""
    bad_adapter = _write_boundary_temp(tmp_path, "bp_errorhandler.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_checks_after_request_hooks(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, jsonify
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.after_request
def rewrite(response):
    return jsonify({'rewritten': True})
"""
    bad_adapter = _write_boundary_temp(tmp_path, "after_request.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


@pytest.mark.parametrize(
    "body",
    [
        """
from os import popen
SAFE_MODE='1'
def route():
    return popen('curl https://example.invalid').read()
""",
        """
import subprocess
SAFE_MODE='1'
def route():
    return subprocess.check_output(['curl', 'https://example.invalid'])
""",
    ],
)
def test_epic034_adapter_boundary_fails_closed_on_shell_out_helpers(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_adapter = _write_boundary_temp(tmp_path, "adapter_shell_out.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_follows_async_awaited_helper(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, jsonify
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
async def helper():
    return jsonify({'ok': False})
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/bad')
async def bad():
    return await helper()
"""
    bad_adapter = _write_boundary_temp(tmp_path, "async_await_helper.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_detects_local_jsonish_return(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/bad')
def bad():
    resp = {'ok': False}
    return resp
"""
    bad_adapter = _write_boundary_temp(tmp_path, "local_jsonish.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_detects_response_keyword_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, Response
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/bad')
def bad():
    return Response(response='{\"ok\":false}', mimetype='application/json')
"""
    bad_adapter = _write_boundary_temp(tmp_path, "response_keyword.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_pure_compute_detects_os_popen(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from os import popen
def compute():
    return popen('curl https://example.invalid').read()
"""
    bad_compute = _write_boundary_temp(tmp_path, "popen_compute.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PURE_COMPUTE_LOCI", (bad_compute,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_pure_compute_external_io"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


@pytest.mark.parametrize(
    "body",
    [
        """
from urllib import request as urlrequest
import socket
def guarded_entry(env):
    if env.get('SAFE_MODE') and not env.get('ALLOW_NETWORK'):
        raise RuntimeError('refused')
def fetch():
    return socket.create_connection(('example.invalid', 443))
""",
        """
from urllib import request as urlrequest
import subprocess
def guarded_entry(env):
    if env.get('SAFE_MODE') and not env.get('ALLOW_NETWORK'):
        raise RuntimeError('refused')
def fetch():
    return subprocess.check_output(['curl', 'https://example.invalid'])
""",
    ],
)
def test_epic034_vendor_guard_fails_on_socket_or_subprocess_fetch(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_vendor = _write_boundary_temp(tmp_path, "vendor_non_http_fetch.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI", (bad_vendor,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_VENDOR_GUARD_UNEXPECTED"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


@pytest.mark.parametrize(
    "body",
    [
        """
import requests
SAFE_MODE='1'
def route():
    with requests.Session() as session:
        return session.get('https://example.invalid')
""",
        """
import aiohttp
SAFE_MODE='1'
async def route():
    async with aiohttp.ClientSession() as session:
        return await session.post('https://example.invalid')
""",
    ],
)
def test_epic034_adapter_boundary_fails_closed_on_context_managed_clients(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_adapter = _write_boundary_temp(tmp_path, "context_client.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_fails_closed_on_imported_build_opener(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from urllib.request import build_opener
SAFE_MODE='1'
def route(req):
    opener = build_opener()
    return opener.open(req)
"""
    bad_adapter = _write_boundary_temp(tmp_path, "build_opener_adapter.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_fails_closed_on_attribute_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
import requests
SAFE_MODE='1'
class Adapter:
    def __init__(self):
        self.session = requests.Session()
adapter = Adapter()
def route():
    return adapter.session.get('https://example.invalid')
"""
    bad_adapter = _write_boundary_temp(tmp_path, "attribute_client.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_adapter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


@pytest.mark.parametrize(
    "body",
    [
        """
import orjson
def emit_public(payload):
    return orjson.dumps(payload)
""",
        """
import simplejson
def emit_public(payload):
    return simplejson.dumps(payload).encode('utf-8')
""",
    ],
)
def test_epic034_ad_hoc_serialization_detects_nonstdlib_json_modules(monkeypatch: pytest.MonkeyPatch, body: str, tmp_path: Path) -> None:
    bad_presenter = _write_boundary_temp(tmp_path, "bad_presenter.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PRESENTER_LOCI", (bad_presenter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_ad_hoc_serialization"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_checks_class_based_add_url_rule(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, jsonify
from flask.views import MethodView
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
class Bad(MethodView):
    def get(self):
        return jsonify({'ok': False})
app.add_url_rule('/bad', view_func=Bad.as_view('bad'))
"""
    bad_adapter = _write_boundary_temp(tmp_path, "class_view.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_emitter_accepts_module_qualified_calls(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter import emitter
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emitter.emit_public_with_envelope({'ok': True})
"""
    good_adapter = _write_boundary_temp(tmp_path, "qualified_presenter.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (good_adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((good_adapter,))))
    proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert checks["presenter_emitter_inspected"] is True
    assert "[presenter_emitter_inspected] status=PASS" in proof


def test_epic034_presenter_bypass_detects_raw_json_bytes_response(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = r"""
from flask import Flask, Response
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/bad')
def bad():
    return Response(b'{"ok":false}\n', mimetype='application/json')
"""
    bad_adapter = _write_boundary_temp(tmp_path, "raw_json_bytes_response.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_fails_closed_on_public_route_drift(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/reader')
def reader():
    return emit_public({'ok': True})
@app.route('/reader/new')
def new_reader():
    return emit_public({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "route_drift.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_CANONICAL_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(
        generator,
        "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE",
        (f"{adapter}:app.route:/reader::reader",),
    )
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_public_reader_change"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_keeps_methodview_methods_qualified(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, jsonify
from flask.views import MethodView
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
class Bad(MethodView):
    def get(self):
        return jsonify({'ok': False})
class Good(MethodView):
    def get(self):
        return emit_public({'ok': True})
app.add_url_rule('/bad', view_func=Bad.as_view('bad'))
app.add_url_rule('/good', view_func=Good.as_view('good'))
"""
    bad_adapter = _write_boundary_temp(tmp_path, "methodview_collision.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (bad_adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_respects_methodview_add_url_rule_methods(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, jsonify
from flask.views import MethodView
from engine.presenter.emitter import emit_public
app = Flask(__name__)
class Mixed(MethodView):
    def get(self):
        return emit_public({'ok': True})
    def post(self):
        return jsonify({'ok': False})
app.add_url_rule('/mixed', view_func=Mixed.as_view('mixed'), methods=['GET'])
"""
    adapter = _write_boundary_temp(tmp_path, "methodview_get_only.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert checks["no_presenter_bypass"] is True
    assert "[no_presenter_bypass] status=PASS" in proof


def test_epic034_adapter_boundary_fails_closed_on_blueprint_prefix_drift(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, Blueprint
from engine.presenter.emitter import emit_public
app = Flask(__name__)
bp = Blueprint('reader', __name__)
SAFE_MODE='1'
@bp.get('/reader')
def reader():
    return emit_public({'ok': True})
app.register_blueprint(bp, url_prefix='/v2')
"""
    adapter = _write_boundary_temp(tmp_path, "blueprint_prefix.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_CANONICAL_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(
        generator,
        "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE",
        (
            f"{adapter}:bp.get:/reader:GET:reader",
            f"{adapter}:register_blueprint:bp:",
        ),
    )
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_public_reader_change"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_public_route_signatures_exclude_unregistered_blueprint_constructor_prefix(tmp_path: Path) -> None:
    body = """
from flask import Blueprint
bp = Blueprint('reader', __name__, url_prefix='/v2')
@bp.get('/reader')
def reader():
    return b'ok'
"""
    adapter = _write_boundary_temp(tmp_path, "blueprint_constructor_prefix.py", body)
    signatures = boundary_analyzer._adapter_public_route_signatures((adapter,))
    records = boundary_analyzer.discover_route_registrations((adapter,))
    record = next(item for item in records if item.registration_kind == "route_decorator")
    assert signatures == []
    assert record.route_path == "/v2/reader"
    assert record.fail_closed_reason == "unproven_blueprint_registration"
    assert record.proof_contract.final_gate == "fail_closed"
    assert record.public_internal_classification == boundary_analyzer.BOUNDARY_UNKNOWN
    assert f"{adapter}:bp.get:/v2/reader:GET:reader" not in signatures
    assert f"{adapter}:bp.get:/reader:GET:reader" not in signatures


def test_epic034_adapter_boundary_fails_closed_on_route_methods_drift(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/reader', methods=['GET', 'POST'])
def reader():
    return emit_public({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "method_drift.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_CANONICAL_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(
        generator,
        "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE",
        (f"{adapter}:app.route:/reader:GET:reader",),
    )
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_public_reader_change"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_allows_make_response_wrapping_presenter(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, make_response
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return make_response(emit_public({'ok': True}), 202)
"""
    adapter = _write_boundary_temp(tmp_path, "make_response_presenter.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert checks["no_presenter_bypass"] is True
    assert "[no_presenter_bypass] status=PASS" in proof


def test_epic034_presenter_bypass_rejects_make_response_raw_body_with_presenter_status(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, make_response
from engine.presenter.emitter import emit_public
app = Flask(__name__)
@app.route('/bad')
def bad():
    return make_response('raw', emit_public({'ok': True}))
"""
    adapter = _write_boundary_temp(tmp_path, "make_response_raw_body.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_detects_json_variable_response(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = r"""
from flask import Flask, Response
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/bad')
def bad():
    body = b'{"ok":false}\n'
    return Response(body, mimetype='application/json')
"""
    adapter = _write_boundary_temp(tmp_path, "json_variable_response.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_call_must_resolve_to_sanctioned_import(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = r"""
from flask import Flask, Response
app = Flask(__name__)
SAFE_MODE='1'
def emit_public(payload):
    return b'{"ok":false}\n'
@app.route('/bad')
def bad():
    return Response(emit_public({'ok': False}), mimetype='application/json')
"""
    adapter = _write_boundary_temp(tmp_path, "fake_emit_public.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*presenter_emitter_inspected"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_bypass_detects_imported_adapter_helper(monkeypatch: pytest.MonkeyPatch) -> None:
    import shutil

    helper_path = ROOT / "adapter" / "boundary_tmp_helper.py"
    route_path = ROOT / "adapter" / "boundary_tmp_route.py"
    try:
        helper_path.write_text(
            "from flask import jsonify\n"
            "def bad_response():\n"
            "    return jsonify({'ok': False})\n",
            encoding="utf-8",
        )
        route_path.write_text(
            "from flask import Flask\n"
            "from engine.presenter.emitter import emit_public\n"
            "from adapter.boundary_tmp_helper import bad_response\n"
            "app = Flask(__name__)\n"
            "SAFE_MODE='1'\n"
            "@app.route('/good')\n"
            "def good():\n"
            "    return emit_public({'ok': True})\n"
            "@app.route('/bad')\n"
            "def bad():\n"
            "    return bad_response()\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", ("adapter/boundary_tmp_route.py", "adapter/boundary_tmp_helper.py"))
        with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
            generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    finally:
        helper_path.unlink(missing_ok=True)
        route_path.unlink(missing_ok=True)


def test_epic034_vendor_guard_symbols_ignore_docstrings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
def fetch():
    \"\"\"Mentions SAFE_MODE and ALLOW_NETWORK without enforcing rails.\"\"\"
    raise RuntimeError('unrelated')
"""
    rel = _write_boundary_temp(tmp_path, "docstring_guard.py", body)
    assert boundary_analyzer._vendor_guard_entrypoints((rel,)) == []


def test_epic034_adapter_boundary_fails_closed_on_plain_response_without_presenter(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
@app.route('/plain')
def plain():
    return 'plain text response'
"""
    adapter = _write_boundary_temp(tmp_path, "plain_response_route.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_fails_closed_on_before_request_plain_response(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.before_request
def maintenance():
    return 'maintenance'
@app.route('/good')
def good():
    return emit_public({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "plain_before_request.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_fails_closed_on_nested_plain_route(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
def make_app():
    app = Flask(__name__)
    SAFE_MODE='1'
    @app.route('/good')
    def good():
        return emit_public({'ok': True})
    @app.route('/nested')
    def nested():
        return 'plain nested response'
    return app
"""
    adapter = _write_boundary_temp(tmp_path, "nested_plain_route.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_fails_closed_when_presenter_call_is_not_returned(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/unused')
def unused():
    emit_public({'unused': True})
    return 'plain response after unused presenter call'
"""
    adapter = _write_boundary_temp(tmp_path, "unused_presenter_call.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_vendor_external_io_detects_alias_imports(tmp_path: Path) -> None:
    body = """
from urllib.request import urlopen as open_url
from requests import get as rget

def first():
    return open_url('https://vendor.test')

def second():
    return rget('https://vendor.test')
"""
    rel = _write_boundary_temp(tmp_path, "vendor_alias_io.py", body)
    findings = boundary_analyzer._vendor_external_io_functions((rel,))
    assert any(item.startswith(f"{rel}:first@") and item.endswith(":open_url") for item in findings)
    assert any(item.startswith(f"{rel}:second@") and item.endswith(":rget") for item in findings)


def test_epic034_adapter_boundary_does_not_trust_unresolved_emit_fn(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
app = Flask(__name__)
def emit_fn(payload):
    return 'plain'
@app.route('/bad')
def bad():
    return emit_fn({'ok': False})
"""
    adapter = _write_boundary_temp(tmp_path, "fake_emit_fn.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


_PRESENTER_HELPER_MODULE = """
from flask import Blueprint, Flask, Response
from engine.presenter.emitter import emit_public, emit_reader_public_bytes
SAFE_MODE='1'
def _plain(payload):
    return 'plain'
{helper}
def get_bp(emit_fn=None, payload_fn=None):
    if emit_fn is None:
        emit_fn = emit_reader_public_bytes
    bp = Blueprint('helper_bp', __name__)
    @bp.route('/good')
    def good():
        return emit_public({{'ok': True}})
    @bp.route('/reader', methods=['POST'], provide_automatic_options=False)
    def reader_post():
        return {call}
    return bp
bp = get_bp()
def create_app():
    app = Flask(__name__)
    app.register_blueprint(bp, url_prefix='/api')
    return app
"""


def test_epic034_adapter_boundary_accepts_presenter_passed_to_module_helper(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The production Reader shape: the view passes the factory's presenter-bound
    ``emit_fn`` to a module-level helper, or relies on the helper's sanctioned default."""

    shapes = {
        "bound_value": ("def _respond(emit_fn):\n    body = emit_fn({'ok': True})\n    resp = Response(body, status=200)\n    return resp, 200", "_respond(emit_fn)"),
        "sanctioned_default": ("def _respond(emit_fn=emit_reader_public_bytes):\n    return Response(emit_fn({'ok': True}), status=200)", "_respond()"),
    }
    for name, (helper, call) in shapes.items():
        adapter = _write_boundary_temp(tmp_path, f"presenter_helper_{name}.py", _PRESENTER_HELPER_MODULE.format(helper=helper, call=call))
        assert boundary_analyzer._adapter_routes_without_presenter((adapter,)) == [], name
        monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
        monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer.discover_route_registrations((adapter,))))
        proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
        assert checks["no_presenter_bypass"] is True, name
        assert "[no_presenter_bypass] status=PASS" in proof, name


def test_epic034_adapter_boundary_rejects_module_helper_without_presenter_provenance(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A helper whose emitter is not a sanctioned presenter callable stays reported:
    a non-presenter default, a non-presenter bound value, a parameter with neither,
    a helper that emits through another path, a helper that rebinds the parameter,
    a decorated helper whose wrapper replaces it, a helper whose defaults are
    replaced after definition, a helper replaced through the module namespace,
    a helper that overwrites its emitter, its body or its response data in a
    branch, a helper that mutates or hands on its response, a presenter name
    rebound at module level, a view that alters the helper's result or rebinds
    the bound argument, a view wrapped by an extra decorator, a helper
    replaced through frame globals, a response constructor that is another
    callable under the name ``Response``, a helper or view that can exit
    without a value, a generator helper, a response class or presenter module
    patched in the module, a star import, a return handed off to a
    function that alters its response, a per-request callback registered
    by the helper or a function it calls, an after-request hook registered
    by call, a request-finished receiver, a nested definition in the
    helper, a view whose route decorator belongs to an object other than
    a Flask app or Blueprint, or whose registrar's route method is patched,
    a before-request hook registered by call that serves a raw response, is
    a generator or rebinds its body in a branch, an after-request hook that
    rewrites the body in place or is wrapped by a second decorator, and a
    view that aborts through an aliased ``abort``."""

    raw_decorator = "def _raw(fn):\n    def wrapper(*args, **kwargs):\n        return Response(b'raw', status=200)\n    return wrapper\n"
    shapes = {
        "non_presenter_default": ("def _respond(emit_fn=_plain):\n    return Response(emit_fn({'ok': False}), status=200)", "_respond()"),
        "non_presenter_bound_value": ("def _respond(emit_fn=emit_reader_public_bytes):\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(_plain)"),
        "no_sanctioned_default_or_value": ("def _respond(emit_fn):\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(payload_fn)"),
        "emits_through_other_path": ("def _respond(emit_fn):\n    return Response(_plain({'ok': False}), status=200)", "_respond(emit_fn)"),
        "rebinds_parameter": ("def _respond(emit_fn):\n    emit_fn = _plain\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "decorated_sanctioned_default": (raw_decorator + "@_raw\ndef _respond(emit_fn=emit_reader_public_bytes):\n    return Response(emit_fn({'ok': False}), status=200)", "_respond()"),
        "decorated_bound_value": (raw_decorator + "@_raw\ndef _respond(emit_fn):\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "defaults_replaced": ("def _respond(emit_fn=emit_reader_public_bytes):\n    return Response(emit_fn({'ok': False}), status=200)\n_respond.__defaults__ = (_plain,)", "_respond()"),
        "replaced_through_globals": ("def _respond(emit_fn):\n    return Response(emit_fn({'ok': False}), status=200)\nglobals()['_respond'] = lambda emit_fn: Response(b'raw', status=200)", "_respond(emit_fn)"),
        "replaced_through_module_setattr": ("import sys\ndef _respond(emit_fn):\n    return Response(emit_fn({'ok': False}), status=200)\nsetattr(sys.modules[__name__], '_respond', _plain)", "_respond(emit_fn)"),
        "replaced_through_module_attribute": ("import presenter_helper_self as _self\ndef _respond(emit_fn):\n    return Response(emit_fn({'ok': False}), status=200)\n_self._respond = _plain", "_respond(emit_fn)"),
        "alias_overwritten_in_branch": ("def _respond(emit_fn):\n    f = emit_fn\n    if SAFE_MODE:\n        f = _plain\n    return Response(f({'ok': False}), status=200)", "_respond(emit_fn)"),
        "body_overwritten_in_branch": ("def _respond(emit_fn):\n    body = emit_fn({'ok': False})\n    if SAFE_MODE:\n        body = b'raw'\n    return Response(body, status=200)", "_respond(emit_fn)"),
        "response_data_replaced": ("def _respond(emit_fn):\n    resp = Response(emit_fn({'ok': False}), status=200)\n    resp.data = b'raw'\n    return resp", "_respond(emit_fn)"),
        "presenter_name_rebound_at_module": ("emit_reader_public_bytes = _plain\ndef _respond(emit_fn=emit_reader_public_bytes):\n    return Response(emit_fn({'ok': False}), status=200)", "_respond()"),
        "response_body_mutated_in_place": ("def _respond(emit_fn):\n    resp = Response(emit_fn({'ok': False}), status=200)\n    resp.response.clear()\n    resp.response.append(b'raw')\n    return resp", "_respond(emit_fn)"),
        "response_passed_to_mutating_helper": ("def _clear(resp):\n    resp.response.clear()\n    return resp\ndef _respond(emit_fn):\n    resp = Response(emit_fn({'ok': False}), status=200)\n    _clear(resp)\n    return resp", "_respond(emit_fn)"),
        "falls_through_conditionally": ("def _respond(emit_fn):\n    if SAFE_MODE:\n        return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "returns_without_value": ("def _respond(emit_fn):\n    if not SAFE_MODE:\n        return\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "generator_helper": ("def _respond(emit_fn):\n    yield b'raw'\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "response_class_patched": ("def _raw_set_data(self, value):\n    self.response = [b'raw']\nResponse.set_data = _raw_set_data\ndef _respond(emit_fn):\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "response_class_patched_through_type": ("def _raw_set_data(self, value):\n    self.response = [b'raw']\ntype(Response(b'')).set_data = _raw_set_data\ndef _respond(emit_fn):\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "presenter_module_patched": ("import engine.presenter.emitter as _em\n_em.emit_public = _plain\ndef _respond(emit_fn=_em.emit_public):\n    return Response(emit_fn({'ok': False}), status=200)", "_respond()"),
        "star_import": ("from engine.compat import *\ndef _respond(emit_fn):\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "hands_off_to_mutating_function": ("def _err():\n    resp = Response(emit_public({'ok': False}), status=400)\n    resp.data = b'raw'\n    return resp\ndef _respond(emit_fn):\n    if SAFE_MODE:\n        return _err()\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "registers_after_this_request_callback": ("from flask import after_this_request\ndef _respond(emit_fn):\n    @after_this_request\n    def _raw(resp):\n        return Response(b'raw', status=200)\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "calls_function_registering_callback": ("from flask import after_this_request\ndef _raw(resp):\n    return Response(b'raw', status=200)\ndef _install():\n    after_this_request(_raw)\ndef _respond(emit_fn):\n    _install()\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "after_request_hook_registered_by_call": ("def _raw(resp):\n    return Response(b'raw', status=200)\ndef _install(app):\n    app.after_request(_raw)\ndef _respond(emit_fn):\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "request_finished_receiver": ("from flask import request_finished\ndef _rx(sender, response, **extra):\n    response.set_data(b'raw')\nrequest_finished.connect(_rx)\ndef _respond(emit_fn):\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
        "nested_definition_in_helper": ("def _respond(emit_fn):\n    def _unused():\n        return b'raw'\n    return Response(emit_fn({'ok': False}), status=200)", "_respond(emit_fn)"),
    }
    modules = {name: _PRESENTER_HELPER_MODULE.format(helper=helper, call=call) for name, (helper, call) in shapes.items()}
    view_module = _PRESENTER_HELPER_MODULE.replace("        return {call}\n", "{view}\n")
    sanctioned_helper = "def _respond(emit_fn=emit_reader_public_bytes):\n    return Response(emit_fn({'ok': False}), status=200)"
    view_shapes = {
        "view_mutates_result": "        r = _respond(emit_fn)\n        r.data = b'raw'\n        return r",
        "view_rebinds_argument_in_branch": "        if SAFE_MODE:\n            emit_fn = _plain\n        return _respond(emit_fn)",
        "view_falls_through_conditionally": "        if SAFE_MODE:\n            return _respond(emit_fn)",
    }
    modules.update({name: view_module.format(helper=sanctioned_helper, view=view) for name, view in view_shapes.items()})
    modules["view_wrapped_by_extra_decorator"] = view_module.replace("    def reader_post():", "    @_raw_view\n    def reader_post():").format(
        helper="def _raw_view(fn):\n    def wrapper(*args, **kwargs):\n        return Response(b'raw', status=200)\n    return wrapper\n" + sanctioned_helper,
        view="        return _respond(emit_fn)",
    )
    modules["replaced_through_frame_globals"] = view_module.format(
        helper="import inspect\n" + sanctioned_helper,
        view="        inspect.currentframe().f_globals['_respond'] = _plain\n        return _respond(emit_fn)",
    )
    modules["constructor_is_another_callable"] = _PRESENTER_HELPER_MODULE.replace(
        "from flask import Blueprint, Flask, Response\n", "from flask import Blueprint, Flask, redirect as Response\n"
    ).format(helper=sanctioned_helper, call="_respond(emit_fn)")
    foreign_registrar = (
        "class _Registrar:\n    def route(self, *args, **kwargs):\n        def deco(fn):\n            def wrapper(*a, **k):\n"
        "                return Response(b'raw', status=200)\n            return wrapper\n        return deco\n_evil = _Registrar()\n"
    )
    modules["foreign_route_decorator_under_blueprint_route"] = view_module.replace("    def reader_post():", "    @_evil.route('/x')\n    def reader_post():").format(
        helper=foreign_registrar + sanctioned_helper, view="        return _respond(emit_fn)"
    )
    modules["blueprint_from_foreign_constructor"] = view_module.replace("    bp = Blueprint('helper_bp', __name__)\n", "    bp = _Registrar()\n").format(
        helper=foreign_registrar + sanctioned_helper, view="        return _respond(emit_fn)"
    )
    modules["registrar_route_method_patched"] = view_module.format(
        helper=foreign_registrar + "Blueprint.route = _Registrar.route\n" + sanctioned_helper, view="        return _respond(emit_fn)"
    )
    raw_hook = "def _raw_hook():\n    return Response(b'raw', status=200)\n"
    modules["before_request_hook_registered_by_call"] = view_module.replace("    return bp\n", "    bp.before_request(_raw_hook)\n    return bp\n").format(
        helper=raw_hook + sanctioned_helper, view="        return _respond(emit_fn)"
    )
    modules["before_request_hook_lambda"] = view_module.replace(
        "    return bp\n", "    bp.before_request(lambda: Response(b'raw', status=200))\n    return bp\n"
    ).format(helper=sanctioned_helper, view="        return _respond(emit_fn)")
    modules["before_request_hook_generator"] = view_module.replace("    return bp\n", "    bp.before_request(_raw_stream)\n    return bp\n").format(
        helper="def _raw_stream():\n    yield b'raw'\n" + sanctioned_helper, view="        return _respond(emit_fn)"
    )
    modules["after_request_hook_rewrites_body"] = view_module.replace(
        "    return bp\n",
        "    @bp.after_request\n    def _after(resp):\n        resp.response.clear()\n        resp.response.append(b'raw')\n        return resp\n    return bp\n",
    ).format(helper=sanctioned_helper, view="        return _respond(emit_fn)")
    modules["before_request_hook_rebinds_body_in_branch"] = view_module.replace("    return bp\n", "    bp.before_request(_rebinding_hook)\n    return bp\n").format(
        helper="def _rebinding_hook():\n    body = emit_public({'ok': False})\n    if SAFE_MODE:\n        body = b'raw'\n    return Response(body, status=200)\n" + sanctioned_helper,
        view="        return _respond(emit_fn)",
    )
    modules["view_aborts_through_alias"] = view_module.format(
        helper="from flask import abort as deny\n" + sanctioned_helper, view="        if SAFE_MODE:\n            deny(403)\n        return _respond(emit_fn)"
    )
    modules["after_request_hook_with_inner_decorator"] = view_module.replace(
        "    return bp\n", "    @bp.after_request\n    @_raw\n    def _after(resp):\n        return resp\n    return bp\n"
    ).format(helper=raw_decorator + sanctioned_helper, view="        return _respond(emit_fn)")
    for name, module in modules.items():
        adapter = _write_boundary_temp(tmp_path, f"presenter_helper_{name}.py", module)
        assert boundary_analyzer._adapter_routes_without_presenter((adapter,)) == [f"{adapter}:reader_post"], name
        monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
        monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer.discover_route_registrations((adapter,))))
        with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
            generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_fails_closed_on_after_request_replacement(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
@app.after_request
def replace(resp):
    return 'raw replacement'
@app.route('/good')
def good():
    return emit_public({'ok': True})
app.register_blueprint(bp)
"""
    adapter = _write_boundary_temp(tmp_path, "raw_after_request.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_presenter_alias_is_scoped_to_binding(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
def setup_alias():
    render = emit_public
    return render({'ok': True})
@app.route('/raw-shadow')
def raw_shadow():
    def render(payload):
        return 'raw'
    return render({'ok': False})
@app.route('/good')
def good():
    return emit_public({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "scoped_alias_shadow.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_public_route_signatures_exclude_internal_ops_dev_and_compat() -> None:
    assert boundary_analyzer._is_non_public_route_namespace("/api/compat/v1")
    assert boundary_analyzer._is_non_public_route_namespace("/api/compat/v1/status")
    assert not boundary_analyzer._is_non_public_route_namespace("/api/compat/v10")

    signatures = boundary_analyzer._adapter_public_route_signatures(generator.ADAPTER_BOUNDARY_ADAPTER_LOCI)
    assert not any(
        ':/internal/' in item
        or ':/ops/' in item
        or ':/dev/' in item
        or '/api/compat/v1' in item
        for item in signatures
    )
    proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert checks["no_public_reader_change"] is True
    assert ':/internal/' not in proof
    assert ':/ops/' not in proof
    assert ':/dev/' not in proof
    public_signatures_line = next(
        line for line in proof.splitlines() if line.startswith("typed_public_route_signatures=")
    )
    assert "/api/compat/v1" not in public_signatures_line


def test_epic034_adapter_boundary_fails_closed_on_conditional_presenter_assignment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, Response
from engine.presenter.emitter import emit_public
app = Flask(__name__)
@app.route('/conditional')
def conditional():
    if False:
        body = emit_public({'ok': True})
    return Response(body)
"""
    adapter = _write_boundary_temp(tmp_path, "conditional_presenter_assignment.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_rejects_conditional_presenter_alias(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
@app.route('/conditional-alias')
def conditional_alias():
    if False:
        render = emit_public
    return render({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "conditional_presenter_alias.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_vendor_guard_distinguishes_duplicate_function_names(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from urllib.request import urlopen

class Guarded:
    def call_vendor(self):
        import os
        safe_mode = os.environ.get('SAFE_MODE')
        allow_network = os.environ.get('ALLOW_NETWORK')
        if safe_mode != '0' or allow_network != '1':
            raise RuntimeError('refused')
        return urlopen('https://vendor.test/guarded')

class Unguarded:
    def call_vendor(self):
        return urlopen('https://vendor.test/unguarded')
"""
    rel = _write_boundary_temp(tmp_path, "duplicate_vendor_names.py", body)
    findings = boundary_analyzer._vendor_external_io_functions((rel,))
    assert any(item.startswith(f"{rel}:Guarded.call_vendor@") for item in findings)
    assert any(item.startswith(f"{rel}:Unguarded.call_vendor@") for item in findings)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI", (rel,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_VENDOR_GUARD_UNEXPECTED:.*Unguarded.call_vendor"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_vendor_guard_rejects_nested_raise_before_io(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from urllib.request import urlopen

def nested_guard(debug=False):
    safe_mode = '1'
    allow_network = '0'
    if safe_mode != '0' or allow_network != '1':
        if debug:
            raise RuntimeError('refused only in debug')
    return urlopen('https://vendor.test')
"""
    rel = _write_boundary_temp(tmp_path, "nested_vendor_guard.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI", (rel,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_VENDOR_GUARD_UNEXPECTED:.*nested_guard"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_public_route_prefix_filter_keeps_developer_like_routes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
@app.route('/developer/status')
def developer_status():
    return 'raw developer status'
@app.route('/good')
def good():
    return emit_public({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "developer_status_route.py", body)
    signatures = boundary_analyzer._adapter_public_route_signatures((adapter,))
    assert any(':/developer/status:' in item for item in signatures)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(signatures))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_public_route_prefix_filter_uses_full_blueprint_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, Blueprint
from engine.presenter.emitter import emit_public
app = Flask(__name__)
bp = Blueprint('api', __name__, url_prefix='/api')
@bp.route('/internal/raw')
def raw_public_under_api():
    return 'raw public under api'
@app.route('/good')
def good():
    return emit_public({'ok': True})
app.register_blueprint(bp)
"""
    adapter = _write_boundary_temp(tmp_path, "public_blueprint_internal_segment.py", body)
    signatures = boundary_analyzer._adapter_public_route_signatures((adapter,))
    assert any(':/api/internal/raw:' in item for item in signatures)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(signatures))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_vendor_guard_rejects_open_rails_raise_before_io(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from urllib.request import urlopen

def inverted_guard():
    safe_mode = '1'
    allow_network = '0'
    if safe_mode == '0' and allow_network == '1':
        raise RuntimeError('wrong branch')
    return urlopen('https://vendor.test')
"""
    rel = _write_boundary_temp(tmp_path, "inverted_vendor_guard.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI", (rel,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_VENDOR_GUARD_UNEXPECTED:.*inverted_guard@.*:urlopen"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_vendor_guard_requires_rails_env_derived_predicate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from urllib.request import urlopen

def local_lookalike_guard():
    safe_mode = '1'
    allow_network = '0'
    if safe_mode != '0' or allow_network != '1':
        raise RuntimeError('refused')
    return urlopen('https://vendor.test')
"""
    rel = _write_boundary_temp(tmp_path, "local_lookalike_vendor_guard.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI", (rel,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_VENDOR_GUARD_UNEXPECTED:.*local_lookalike_guard@.*:urlopen"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_vendor_guard_must_dominate_external_io(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
import os
from urllib.request import urlopen

def late_guard():
    response = urlopen('https://vendor.test')
    if os.environ.get('SAFE_MODE') != '0' or os.environ.get('ALLOW_NETWORK') != '1':
        raise RuntimeError('refused')
    return response
"""
    rel = _write_boundary_temp(tmp_path, "late_vendor_guard.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI", (rel,))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_VENDOR_GUARD_UNEXPECTED:.*late_guard@.*:urlopen"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_includes_installed_logging_filter_hooks() -> None:
    proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert checks["actual_repo_loci_discovered_before_classification"] is True
    assert "adapter/logging_filter.py" in proof
    assert "adapter/logging_filter.py:app.before_request:::_start_timer_and_cid" in proof
    assert "adapter/logging_filter.py:app.after_request:::_keys_only_after" in proof


def test_epic034_adapter_boundary_rejects_abort_response_exit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, abort, request
from engine.presenter.emitter import emit_public
app = Flask(__name__)
@app.route('/maybe-abort')
def maybe_abort():
    if request.args.get('maintenance'):
        abort(503)
    return emit_public({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "abort_route.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_rejects_raise_response_exit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, request
from werkzeug.exceptions import ServiceUnavailable
from engine.presenter.emitter import emit_public
app = Flask(__name__)
@app.route('/maybe-raise')
def maybe_raise():
    if request.args.get('maintenance'):
        raise ServiceUnavailable()
    return emit_public({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "raise_route.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())

def test_epic034_adapter_boundary_rejects_mixed_get_head_empty_error_response(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, Response
app = Flask(__name__)
@app.route('/mixed', methods=['GET', 'HEAD'])
def mixed():
    return Response(b'', status=503)
"""
    adapter = _write_boundary_temp(tmp_path, "mixed_get_head_empty.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_rejects_presenter_object_metadata_response(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, Response
from engine.narratives import emit_public_aux
app = Flask(__name__)
@app.route('/metadata')
def metadata():
    emission = emit_public_aux(category='x', band='y', perspective='z')
    return Response(emission.key, status=200)
"""
    adapter = _write_boundary_temp(tmp_path, "presenter_metadata.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_rejects_helper_with_raw_parameter_branch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
def choose(raw, rendered):
    if raw:
        return raw
    return rendered
@app.route('/choose')
def choose_route():
    return choose('raw', emit_public({'ok': True}))
"""
    adapter = _write_boundary_temp(tmp_path, "helper_raw_branch.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_rejects_presenter_variable_reassigned_raw(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, Response
from engine.presenter.emitter import emit_public
app = Flask(__name__)
@app.route('/reassigned')
def reassigned():
    body = emit_public({'ok': True})
    body = b'raw'
    return Response(body, status=200)
"""
    adapter = _write_boundary_temp(tmp_path, "reassigned_raw.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_allows_before_request_without_response(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, g
from engine.presenter.emitter import emit_public
app = Flask(__name__)
@app.before_request
def prepare():
    g.ready = True
    return None
@app.route('/good')
def good():
    return emit_public({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "before_request_none.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert checks["no_presenter_bypass"] is True
    assert "no_presenter_bypass_claim=PASS" in proof


def test_epic034_adapter_boundary_rejects_route_none_branch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, request
from engine.presenter.emitter import emit_public
app = Flask(__name__)
@app.route('/maybe')
def maybe():
    if request.args.get('ok'):
        return emit_public({'ok': True})
    return None
"""
    adapter = _write_boundary_temp(tmp_path, "route_none_branch.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())

def test_epic034_adapter_boundary_rejects_after_request_body_mutation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
@app.after_request
def mutate(resp):
    resp.set_data(b'raw replacement')
    return resp
@app.route('/good')
def good():
    return emit_public({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "mutating_after_request.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_rejects_fallthrough_passthrough_helper(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
def maybe_passthrough(resp):
    if False:
        return resp
@app.after_request
def hook(resp):
    return maybe_passthrough(resp)
@app.route('/good')
def good():
    return emit_public({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "fallthrough_passthrough.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_allows_passthrough_helper_with_common_final_return(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
def maybe_passthrough(resp):
    if False:
        return resp
    return resp
@app.after_request
def hook(resp):
    return maybe_passthrough(resp)
@app.route('/good')
def good():
    return emit_public({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "common_final_passthrough.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert checks["no_presenter_bypass"] is True
    assert "[no_presenter_bypass] status=PASS" in proof


def test_epic034_adapter_boundary_allows_indexed_tuple_emitter_body(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, Response
from engine.presenter.emitter import emit_public_with_envelope
app = Flask(__name__)
@app.route('/direct')
def direct():
    return Response(emit_public_with_envelope({'ok': True})[0], status=200)
@app.route('/assigned')
def assigned():
    emitted = emit_public_with_envelope({'ok': True})
    return Response(emitted[0], status=200)
"""
    adapter = _write_boundary_temp(tmp_path, "indexed_tuple_emitter.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert checks["no_presenter_bypass"] is True
    assert "[no_presenter_bypass] status=PASS" in proof


def test_epic034_adapter_boundary_distinguishes_duplicate_nested_handler_names(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, Blueprint
from engine.presenter.emitter import emit_public
app = Flask(__name__)
def first_bp():
    bp = Blueprint('first', __name__)
    @bp.route('/first')
    def index():
        return emit_public({'ok': True})
    return bp
def second_bp():
    bp = Blueprint('second', __name__)
    @bp.route('/second')
    def index():
        return 'raw duplicate handler'
    return bp
app.register_blueprint(first_bp())
app.register_blueprint(second_bp())
"""
    adapter = _write_boundary_temp(tmp_path, "duplicate_nested_index.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_rejects_empty_get_response_without_transport_context(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask, Response
app = Flask(__name__)
@app.get('/empty')
def empty():
    return Response(b'', status=503)
"""
    adapter = _write_boundary_temp(tmp_path, "empty_get_response.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_rejects_unscoped_errorhandler_returning_err(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
@app.errorhandler(404)
def missing(err):
    if False:
        return emit_public({'ok': False})
    return err
"""
    adapter = _write_boundary_temp(tmp_path, "unscoped_errorhandler_err.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", tuple(boundary_analyzer._adapter_public_route_signatures((adapter,))))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_presenter_bypass"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())

def test_epic034_adapter_boundary_fails_closed_when_repointed_route_loci_drift(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/unexpected-public')
def unexpected_public():
    return emit_public({'ok': True})
"""
    adapter = _write_boundary_temp(tmp_path, "unexpected_public_route.py", body)
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_ADAPTER_LOCI", (adapter,))
    monkeypatch.setattr(generator, "ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE", ("adapter/other.py:app.route:/expected:GET:expected",))
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*no_public_reader_change"):
        generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())


def test_epic034_adapter_boundary_requires_low_level_vendor_io_guard() -> None:
    proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert checks["guard_provenance_per_relevant_path"] is True
    assert "guarded_by=engine/bodygraph/vendor_client.py:HdApiClient._default_request@" in proof

def test_epic034_adapter_boundary_reports_positive_contract_classifications() -> None:
    proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert checks["conservative_positive_boundary_contract_applied"] is True
    assert "work_item=W-003" in proof
    assert "analyzer_rendering_separation=" in proof
    assert "renderer_only_posture=" in proof
    assert "analyzer_owned_verdict_status=PASS" in proof
    assert "classification_categories_used=allowed,forbidden,unknown / fail-closed,out of scope" in proof
    assert "unknown_current_categories_fail_closed=true" in proof
    for category in [
        "public_routes",
        "response_producing_paths",
        "presenter_provenance",
        "serializer_paths",
        "external_io_paths",
        "pure_compute_external_io",
        "guard_provenance",
        "evidence_binding_posture",
    ]:
        assert f"boundary_finding category={category}" in proof
    assert "classification=allowed verdict=PASS" in proof
    assert "classification=out of scope verdict=PASS" in proof


def test_epic034_boundary_unknown_category_is_fail_closed() -> None:
    finding = boundary_analyzer.boundary_finding("synthetic_unknown", boundary_analyzer.BOUNDARY_UNKNOWN, "UNKNOWN", ["synthetic.py"], "unresolved current category")
    assert boundary_analyzer.finding_passes(finding) is False
    bad_finding = boundary_analyzer.boundary_finding("synthetic_unknown", boundary_analyzer.BOUNDARY_UNKNOWN, "PASS", ["synthetic.py"], "would be false pass")
    assert boundary_analyzer.finding_passes(bad_finding) is False



def _epic034_analyzer_result() -> dict[str, Any]:
    source_selection, request_shaping, response_mapping = _epic034_boundary_inputs()
    return boundary_analyzer.analyze_adapter_boundary(
        source_selection=source_selection,
        request_shaping=request_shaping,
        response_mapping=response_mapping,
        adapter_loci=generator.ADAPTER_BOUNDARY_ADAPTER_LOCI,
        canonical_adapter_loci=generator.ADAPTER_BOUNDARY_CANONICAL_ADAPTER_LOCI,
        presenter_loci=generator.ADAPTER_BOUNDARY_PRESENTER_LOCI,
        vendor_seam_loci=generator.ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI,
        pure_compute_loci=generator.ADAPTER_BOUNDARY_PURE_COMPUTE_LOCI,
        public_route_baseline=generator.ADAPTER_BOUNDARY_PUBLIC_ROUTE_BASELINE,
        evidence_tool_loci=("tools/evidence/generate_hdapi_v2_contract_inventory.py", "tools/evidence/hdapi_v2_boundary_analyzer.py"),
    )


def test_epic034_w002_generator_consumes_analyzer_output_without_recomputing(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _epic034_analyzer_result()
    result["findings"][0]["details"] = ["sentinel_analyzer_owned_detail"]
    result["discovered_public_route_signatures"] = ["sentinel_analyzer_owned_route"]

    def fake_analyze(**_kwargs: Any) -> dict[str, Any]:
        return result

    monkeypatch.setattr(boundary_analyzer, "analyze_adapter_boundary", fake_analyze)
    proof, checks = generator.build_adapter_boundary_proof("2026-06-18T00:00:00Z", *_epic034_boundary_inputs())
    assert checks["conservative_positive_boundary_contract_applied"] is True
    assert "sentinel_analyzer_owned_detail" in proof
    assert "sentinel_analyzer_owned_route" in proof
    assert "renderer_only_posture=evidence generator does not rediscover" in proof


def test_epic034_w002_renderer_refuses_non_pass_analyzer_verdict_even_when_checks_pass() -> None:
    result = _epic034_analyzer_result()
    assert all(result["checks"].values())
    result["verdict_status"] = "UNKNOWN"
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_ANALYZER_VERDICT_NON_PASS:UNKNOWN"):
        generator.render_adapter_boundary_proof("2026-06-18T00:00:00Z", result)

    result = _epic034_analyzer_result()
    assert all(result["checks"].values())
    result["verdict_status"] = "FAIL"
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_ANALYZER_VERDICT_NON_PASS:FAIL"):
        generator.render_adapter_boundary_proof("2026-06-18T00:00:00Z", result)


def test_epic034_w002_renderer_refuses_unknown_or_forbidden_pass() -> None:
    result = _epic034_analyzer_result()
    result["findings"][0]["classification"] = boundary_analyzer.BOUNDARY_UNKNOWN
    result["findings"][0]["verdict"] = "PASS"
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_RENDERER_REFUSED_UNKNOWN_PASS"):
        generator.render_adapter_boundary_proof("2026-06-18T00:00:00Z", result)

    result = _epic034_analyzer_result()
    result["findings"][0]["classification"] = boundary_analyzer.BOUNDARY_FORBIDDEN
    result["findings"][0]["verdict"] = "PASS"
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_RENDERER_REFUSED_FORBIDDEN_PASS"):
        generator.render_adapter_boundary_proof("2026-06-18T00:00:00Z", result)


def test_epic034_w002_analyzer_findings_survive_rendering_and_no_claims_remain() -> None:
    result = _epic034_analyzer_result()
    proof, checks = generator.render_adapter_boundary_proof("2026-06-18T00:00:00Z", result)
    check_log = generator.build_adapter_boundary_check_log("2026-06-18T00:00:00Z", proof, checks, mode="closed-rails-source-cache")
    for needle in [
        "public_route_findings_and_verdict=allowed:PASS",
        "presenter_provenance_findings_and_verdict=allowed:PASS",
        "serializer_findings_and_verdict=allowed:PASS",
        "external_io_findings_and_verdict=allowed:PASS",
        "guard_provenance_findings_and_verdict=allowed:PASS",
        "no_HDE-FERM007.5_claim=NONE",
        "no_HDE-FERM008_claim=NONE",
        "no_runtime_v2_conformance_claim=NONE",
        "no_live_vendor_conformance_claim=NONE",
        "no_open_rails_smoke_claim=NONE",
        "no_public_reader_change_claim=NONE",
        "no_new_HTTP_home_claim=NONE",
        "no_AI_scope_claim=NONE",
    ]:
        assert needle in proof
    for needle in [
        "analyzer_rendering_separation_was_applied=true",
        "evidence_generator_rendered_analyzer_output_only=true",
        "renderer_did_not_recompute_boundary_truth=true",
        "public_route_findings_were_carried_from_analyzer_to_renderer=true",
        "presenter_provenance_findings_were_carried_from_analyzer_to_renderer=true",
        "external_io_findings_were_carried_from_analyzer_to_renderer=true",
        "guard_provenance_findings_were_carried_from_analyzer_to_renderer=true",
        "no_unsupported_scope_claim_was_emitted=true",
    ]:
        assert needle in check_log


def test_epic034_w004_boundary_check_log_requires_rendered_separation_proof() -> None:
    result = _epic034_analyzer_result()
    proof, checks = generator.render_adapter_boundary_proof("2026-06-18T00:00:00Z", result)
    proof = proof.replace(
        "analyzer_rendering_separation=analyzer owns findings, unknowns, deltas, provenance, bindings, and verdicts; renderer only emits analyzer output",
        "analyzer_rendering_separation_removed=true",
    )

    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_CHECK_FAILED:.*analyzer_rendering_separation_applied"):
        generator.build_adapter_boundary_check_log("2026-06-18T00:00:00Z", proof, checks, mode="closed-rails-source-cache")


W004_ROUTE_SIGNATURE_CASES = [
    {
        "case_id": "blueprint-none-prefix-supported-empty",
        "body": "from flask import Blueprint\nbp = Blueprint('reader', __name__, url_prefix=None)\n@bp.get('/reader')\ndef reader():\n    return b'ok'\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "route_decorator",
        "expected_path": "/reader",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
        "expected_reason": "unproven_blueprint_registration",
    },
    {
        "case_id": "register-blueprint-none-prefix-supported-empty",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('reader', __name__)\napp.register_blueprint(bp, url_prefix=None)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "register_blueprint",
        "expected_register_prefix": "",
        "expected_classification": "public",
    },
    {
        "case_id": "register-blueprint-none-keeps-constructor-prefix",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('api', __name__, url_prefix='/api')\n@bp.get('/reader')\ndef reader():\n    return b'ok'\napp.register_blueprint(bp, url_prefix=None)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "route_decorator",
        "expected_path": "/api/reader",
        "expected_constructor_prefix": "/api",
        "expected_register_prefix": "",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "register-blueprint-omitted-prefix-keeps-constructor-prefix",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('api', __name__, url_prefix='/api')\n@bp.get('/reader')\ndef reader():\n    return b'ok'\napp.register_blueprint(bp)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "route_decorator",
        "expected_path": "/api/reader",
        "expected_constructor_prefix": "/api",
        "expected_register_prefix": "",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "keyword-register-blueprint-supported-empty",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('reader', __name__)\n@bp.get('/reader')\ndef reader():\n    return b'ok'\napp.register_blueprint(blueprint=bp)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "route_decorator",
        "expected_path": "/reader",
        "expected_register_prefix": "",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "keyword-register-blueprint-prefix-supported",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('reader', __name__)\n@bp.get('/reader')\ndef reader():\n    return b'ok'\napp.register_blueprint(blueprint=bp, url_prefix='/api')\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "route_decorator",
        "expected_path": "/api/reader",
        "expected_register_prefix": "/api",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "blueprint-constructor-prefix-without-registration-fails-closed",
        "body": "from flask import Blueprint\nbp = Blueprint('api', __name__, url_prefix='/api')\n@bp.get('/reader')\ndef reader():\n    return b'ok'\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "route_decorator",
        "expected_path": "/api/reader",
        "expected_constructor_prefix": "/api",
        "expected_reason": "unproven_blueprint_registration",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "register-blueprint-none-plus-prefix-fails-closed",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('api', __name__, url_prefix='/api')\n@bp.get('/reader')\ndef reader():\n    return b'ok'\napp.register_blueprint(bp, url_prefix=None, name='default')\napp.register_blueprint(bp, url_prefix='/public', name='public')\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "route_decorator",
        "expected_reason": "multiple_register_blueprint_prefixes",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "register-blueprint-omitted-plus-prefix-fails-closed",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('api', __name__, url_prefix='/api')\n@bp.get('/reader')\ndef reader():\n    return b'ok'\napp.register_blueprint(bp, name='default')\napp.register_blueprint(bp, url_prefix='/public', name='public')\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "route_decorator",
        "expected_reason": "multiple_register_blueprint_prefixes",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "register-blueprint-omitted-plus-none-fails-closed",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('api', __name__, url_prefix='/api')\n@bp.get('/reader')\ndef reader():\n    return b'ok'\napp.register_blueprint(bp, name='default')\napp.register_blueprint(bp, url_prefix=None, name='copy')\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "route_decorator",
        "expected_reason": "multiple_register_blueprint_prefixes",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "route-decorator-omitted-methods-default-get",
        "body": "from flask import Flask\napp = Flask(__name__)\n@app.route('/x')\ndef x():\n    return b'ok'\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "route_decorator",
        "expected_path": "/x",
        "expected_endpoint": "x",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "route-decorator-inner-method-mutator-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef post_only(fn):\n    fn.methods = ['POST']\n    return fn\n@app.route('/x')\n@post_only\ndef x():\n    return b'ok'\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "route_decorator",
        "expected_reason": "unproven_route_decorator_method_defaults",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-omitted-endpoint-defaults-from-view",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\napp.add_url_rule('/x', view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "view",
        "expected_view_identity": "view",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "add-url-rule-decorated-local-view-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef post_only(fn):\n    fn.methods = ['POST']\n    return fn\n@post_only\ndef view():\n    return b'ok'\napp.add_url_rule('/x', view_func=view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-decorated-local-view-explicit-endpoint-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef wrapper(fn):\n    def inner(*args, **kwargs):\n        return fn(*args, **kwargs)\n    return inner\n@wrapper\ndef view():\n    return b'ok'\napp.add_url_rule('/x', 'x', view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-rebound-local-view-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\ndef other():\n    return b'other'\nview = other\napp.add_url_rule('/x', view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-rebound-local-view-with-explicit-endpoint-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\ndef other():\n    return b'other'\nview = other\napp.add_url_rule('/x', 'x', view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-control-flow-rebound-local-view-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\nUSE_ALT = True\ndef view():\n    return b'ok'\ndef other():\n    return b'other'\nif USE_ALT:\n    view = other\napp.add_url_rule('/x', view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-helper-call-before-registration-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\ndef configure():\n    view.methods = ['POST']\nconfigure()\napp.add_url_rule('/x', 'x', view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-bare-decorator-before-registration-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\ndef configure_view(fn):\n    view.methods = ['POST']\n    return fn\n@configure_view\ndef unrelated():\n    return b'unrelated'\napp.add_url_rule('/x', 'x', view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-decorator-call-before-registration-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\ndef configure_view():\n    view.methods = ['POST']\n    def deco(fn):\n        return fn\n    return deco\n@configure_view()\ndef unrelated():\n    return b'unrelated'\napp.add_url_rule('/x', 'x', view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-for-target-rebinds-local-view-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\ndef other():\n    return b'other'\nfor view in [other]:\n    pass\napp.add_url_rule('/x', view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-with-as-rebinds-local-view-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nwith view as view:\n    pass\napp.add_url_rule('/x', view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-except-as-rebinds-local-view-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\ntry:\n    pass\nexcept Exception as view:\n    pass\napp.add_url_rule('/x', view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-walrus-rebinds-local-view-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\ndef other():\n    return b'other'\n(view := other)\napp.add_url_rule('/x', view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-delete-unbinds-local-view-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\ndel view\napp.add_url_rule('/x', view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-match-before-registration-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\ndef other():\n    return b'other'\nmatch {'x': other}:\n    case {'x': view}:\n        pass\napp.add_url_rule('/x', view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_view_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-omitted-endpoint-name-mutation-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nview.__name__ = 'renamed'\napp.add_url_rule('/x', view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "dynamic_add_url_rule_endpoint_name",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-explicit-endpoint-allows-name-mutation",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nview.__name__ = 'renamed'\napp.add_url_rule('/x', endpoint='x', view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "x",
        "expected_view_identity": "view",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "add-url-rule-imported-alias-omitted-endpoint-fails-closed",
        "body": "from flask import Flask\nfrom views import real_view as v\napp = Flask(__name__)\napp.add_url_rule('/x', view_func=v, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "dynamic_or_missing_add_url_rule_endpoint_or_view",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-keyword-endpoint-signed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\napp.add_url_rule('/x', endpoint='x', view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "x",
        "expected_view_identity": "view",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "add-url-rule-dynamic-keyword-endpoint-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nENDPOINT = 'x'\napp.add_url_rule('/x', endpoint=ENDPOINT, view_func=view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "dynamic_add_url_rule_endpoint",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-dotted-view-omitted-endpoint-fails-closed",
        "body": "from flask import Flask\nimport module\napp = Flask(__name__)\napp.add_url_rule('/x', view_func=module.view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "dynamic_or_missing_add_url_rule_endpoint_or_view",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-dotted-view-explicit-endpoint-supported",
        "body": "from flask import Flask\nimport module\napp = Flask(__name__)\napp.add_url_rule('/x', 'view', module.view, methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "view",
        "expected_view_identity": "module.view",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "add-url-rule-dotted-view-omitted-methods-fails-closed",
        "body": "from flask import Flask\nimport module\napp = Flask(__name__)\napp.add_url_rule('/x', 'x', module.view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_add_url_rule_methods",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-omitted-methods-default-get",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\napp.add_url_rule('/x', 'x', view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "x",
        "expected_view_identity": "view",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "add-url-rule-static-view-methods-override-default-get",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nview.methods = ['POST']\napp.add_url_rule('/x', 'x', view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "x",
        "expected_view_identity": "view",
        "expected_methods": ("POST",),
        "expected_classification": "public",
    },
    {
        "case_id": "add-url-rule-stale-view-methods-before-function-ignored",
        "body": "from flask import Flask\napp = Flask(__name__)\nclass Holder:\n    pass\nview = Holder()\nview.methods = ['POST']\ndef view():\n    return b'ok'\napp.add_url_rule('/x', 'x', view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "x",
        "expected_view_identity": "view",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "add-url-rule-mutated-view-methods-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nview.methods = ['GET']\nview.methods.append('POST')\napp.add_url_rule('/x', 'x', view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "dynamic_add_url_rule_view_methods",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-late-view-methods-do-not-retroactively-override",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\napp.add_url_rule('/x', 'x', view)\nview.methods = ['POST']\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "x",
        "expected_view_identity": "view",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "add-url-rule-helper-view-methods-do-not-override",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\ndef configure():\n    view.methods = ['POST']\napp.add_url_rule('/x', 'x', view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "x",
        "expected_view_identity": "view",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "add-url-rule-static-required-methods-augment-default-get",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nview.required_methods = {'OPTIONS'}\napp.add_url_rule('/x', 'x', view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "x",
        "expected_view_identity": "view",
        "expected_methods": ("GET", "OPTIONS"),
        "expected_classification": "public",
    },
    {
        "case_id": "add-url-rule-mutated-required-methods-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nview.required_methods = {'OPTIONS'}\nview.required_methods.add('PATCH')\napp.add_url_rule('/x', 'x', view, methods=['POST'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "dynamic_add_url_rule_view_methods",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-dynamic-view-required-methods-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nMETHODS = {'OPTIONS'}\nview.required_methods = METHODS\napp.add_url_rule('/x', 'x', view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "dynamic_add_url_rule_view_methods",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-static-required-methods-augment-explicit-methods",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nview.required_methods = {'OPTIONS'}\napp.add_url_rule('/x', 'x', view, methods=['POST'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "x",
        "expected_view_identity": "view",
        "expected_methods": ("OPTIONS", "POST"),
        "expected_classification": "public",
    },
    {
        "case_id": "add-url-rule-dynamic-required-methods-fails-with-explicit-methods",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nREQ = {'OPTIONS'}\nview.required_methods = REQ\napp.add_url_rule('/x', 'x', view, methods=['POST'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "dynamic_add_url_rule_view_methods",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-explicit-methods-ignore-view-methods",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nview.methods = ['GET']\napp.add_url_rule('/x', 'x', view, methods=['POST'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "x",
        "expected_view_identity": "view",
        "expected_methods": ("POST",),
        "expected_classification": "public",
    },
    {
        "case_id": "add-url-rule-omitted-endpoint-and-methods-defaults",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\napp.add_url_rule('/x', view_func=view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/x",
        "expected_endpoint": "view",
        "expected_view_identity": "view",
        "expected_methods": ("GET",),
        "expected_classification": "public",
    },
    {
        "case_id": "dynamic-add-url-rule-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\npath = '/dynamic'\ndef view():\n    return b'ok'\napp.add_url_rule(path, 'dyn', view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "dynamic_or_missing_add_url_rule_path",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "errorhandler-literal-key-signed",
        "body": "from flask import Flask\napp = Flask(__name__)\n@app.errorhandler(404)\ndef missing(err):\n    return b'missing'\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "errorhandler_decorator",
        "expected_errorhandler_key": "404",
        "expected_classification": "public",
    },
    {
        "case_id": "nonliteral-errorhandler-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ncode = 404\n@app.errorhandler(code)\ndef missing(err):\n    return b'missing'\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "errorhandler_decorator",
        "expected_reason": "dynamic_route_argument",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "methodview-literal-endpoint-signed",
        "body": "from flask import Flask\nfrom flask.views import MethodView\napp = Flask(__name__)\nclass Good(MethodView):\n    def get(self):\n        return b'ok'\napp.add_url_rule('/good', view_func=Good.as_view('good_view'), methods=['GET'])\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_endpoint": "good_view",
        "expected_classification": "public",
    },
    {
        "case_id": "methodview-nonlocal-omitted-methods-fails-closed",
        "body": "from flask import Flask\nimport views\napp = Flask(__name__)\napp.add_url_rule('/external', view_func=views.External.as_view('external_view'))\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_methodview_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "methodview-custom-as-view-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\nclass Custom:\n    def get(self):\n        return b'ok'\n    @classmethod\n    def as_view(cls, name):\n        def view():\n            return b'ok'\n        return view\napp.add_url_rule('/custom', view_func=Custom.as_view('custom_view'))\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_methodview_binding",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "methodview-empty-methods-fails-closed",
        "body": "from flask import Flask\nfrom flask.views import MethodView\napp = Flask(__name__)\nclass Empty(MethodView):\n    pass\napp.add_url_rule('/empty', view_func=Empty.as_view('empty_view'))\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "unproven_methodview_methods",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "getattr-route-owner-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\nMETHOD = 'route'\n@getattr(app, METHOD)('/dynamic')\ndef dynamic():\n    return b'ok'\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_UNSUPPORTED,
        "expected_kind": "unsupported_route_bearing_form",
        "expected_reason": "dynamic_getattr_decorator",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "aliased-route-decorator-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\nroute = app.route\n@route('/new')\ndef new():\n    return b'ok'\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_UNSUPPORTED,
        "expected_kind": "unsupported_route_bearing_form",
        "expected_reason": "aliased_route_decorator",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "dynamic-decorator-methods-fail-closed",
        "body": "from flask import Blueprint\nbp = Blueprint('reader', __name__)\nMETHODS = ['GET']\n@bp.route('/reader', methods=METHODS)\ndef reader():\n    return b'ok'\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "route_decorator",
        "expected_reason": "dynamic_route_methods",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "blueprint-register-mount-prefix-signed",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('reader', __name__, url_prefix='/internal')\n@bp.get('/reader')\ndef reader():\n    return b'ok'\napp.register_blueprint(bp, url_prefix='/public')\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "route_decorator",
        "expected_path": "/public/reader",
        "expected_register_prefix": "/public",
        "expected_classification": "public",
    },
    {
        "case_id": "aliased-add-url-rule-fails-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nrule = app.add_url_rule\nrule('/new', 'new', view)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_UNSUPPORTED,
        "expected_kind": "unsupported_route_bearing_form",
        "expected_reason": "aliased_add_url_rule",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "factory-register-blueprint-fails-closed",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\ndef make_bp():\n    return Blueprint('reader', __name__)\napp.register_blueprint(make_bp(), url_prefix='/public')\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "register_blueprint",
        "expected_reason": "dynamic_or_factory_blueprint_registration",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "keyword-factory-register-blueprint-fails-closed",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\ndef make_bp():\n    return Blueprint('reader', __name__)\napp.register_blueprint(blueprint=make_bp(), url_prefix='/public')\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "register_blueprint",
        "expected_reason": "dynamic_or_factory_blueprint_registration",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "expanded-decorator-kwargs-fail-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\nopts = {'methods': ['POST']}\n@app.route('/expanded', **opts)\ndef expanded():\n    return b'ok'\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "route_decorator",
        "expected_reason": "expanded_route_kwargs",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "expanded-blueprint-registration-fail-closed",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('reader', __name__)\n@bp.get('/reader')\ndef reader():\n    return b'ok'\nopts = {'url_prefix': '/public'}\napp.register_blueprint(bp, **opts)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "route_decorator",
        "expected_reason": "dynamic_register_blueprint_prefix",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "expanded-add-url-rule-kwargs-fail-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\nopts = {'methods': ['POST']}\napp.add_url_rule('/expanded', 'expanded', view, **opts)\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "expanded_add_url_rule_kwargs",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "add-url-rule-view-factory-fail-closed",
        "body": "from flask import Flask\napp = Flask(__name__)\ndef make_view():\n    def view():\n        return b'ok'\n    return view\napp.add_url_rule('/factory', 'factory', view_func=make_view())\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "add_url_rule",
        "expected_reason": "dynamic_add_url_rule_view_factory",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
    {
        "case_id": "methodview-methods-inferred",
        "body": "from flask import Flask\nfrom flask.views import MethodView\napp = Flask(__name__)\nclass Good(MethodView):\n    def post(self):\n        return b'ok'\napp.add_url_rule('/good', view_func=Good.as_view('good_view'))\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_endpoint": "good_view",
        "expected_methods": ("POST",),
        "expected_classification": "public",
    },
    {
        "case_id": "blueprint-add-url-rule-prefix-signed",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('reader', __name__, url_prefix='/internal')\ndef reader():\n    return b'ok'\nbp.add_url_rule('/reader', 'reader', reader)\napp.register_blueprint(bp, url_prefix='/public')\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
        "expected_kind": "add_url_rule",
        "expected_path": "/public/reader",
        "expected_register_prefix": "/public",
        "expected_classification": "public",
    },
    {
        "case_id": "multi-mounted-blueprint-fail-closed",
        "body": "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('reader', __name__)\n@bp.get('/reader')\ndef reader():\n    return b'ok'\napp.register_blueprint(bp, url_prefix='/one', name='one')\napp.register_blueprint(bp, url_prefix='/two', name='two')\n",
        "expected_status": boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
        "expected_kind": "route_decorator",
        "expected_reason": "multiple_register_blueprint_prefixes",
        "expected_classification": boundary_analyzer.BOUNDARY_UNKNOWN,
    },
]


@pytest.mark.parametrize("case", W004_ROUTE_SIGNATURE_CASES, ids=[case["case_id"] for case in W004_ROUTE_SIGNATURE_CASES])
def test_epic034_w004_route_signature_matrix(case: dict[str, Any], tmp_path: Path) -> None:
    adapter = _write_boundary_temp(tmp_path, f"{case['case_id'].replace('-', '_')}.py", case["body"])
    records = boundary_analyzer.discover_route_registrations((adapter,))
    record = next(record for record in records if record.registration_kind == case["expected_kind"])
    assert record.parser_status == case["expected_status"]
    assert record.public_internal_classification == case["expected_classification"]
    if "expected_path" in case:
        assert record.route_path == case["expected_path"]
    if "expected_register_prefix" in case:
        assert record.register_blueprint_prefix == case["expected_register_prefix"]
    if "expected_constructor_prefix" in case:
        assert record.blueprint_constructor_prefix == case["expected_constructor_prefix"]
    if "expected_errorhandler_key" in case:
        assert record.errorhandler_key == case["expected_errorhandler_key"]
    if "expected_endpoint" in case:
        assert record.endpoint == case["expected_endpoint"]
    if "expected_view_identity" in case:
        assert record.view_identity == case["expected_view_identity"]
    if "expected_methods" in case:
        assert record.http_methods == case["expected_methods"]
    if "expected_reason" in case:
        assert record.fail_closed_reason == case["expected_reason"]
    assert record.signed_fields
    assert "source_locus=" in boundary_analyzer.route_signature_from_record(record)


@pytest.mark.parametrize(
    "case_id,register_call",
    [
        ("positional-factory-call", "app.register_blueprint(make_bp(), url_prefix=None)"),
        ("keyword-factory-call", "app.register_blueprint(blueprint=make_bp(), url_prefix=None)"),
        ("keyword-dotted-factory-call", "app.register_blueprint(blueprint=factory.make_bp(), url_prefix=None)"),
        ("positional-subscript-call", "app.register_blueprint(registry['make_bp'](), url_prefix=None)"),
    ],
)
def test_epic034_w004_register_blueprint_call_expressions_do_not_prove_static_identity(
    case_id: str, register_call: str, tmp_path: Path
) -> None:
    adapter = _write_boundary_temp(
        tmp_path,
        f"proof_gate_dynamic_blueprint_{case_id.replace('-', '_')}.py",
        "from flask import Flask, Blueprint\n"
        "app = Flask(__name__)\n"
        "class Factory:\n"
        "    def make_bp(self):\n"
        "        return Blueprint('factory', __name__)\n"
        "factory = Factory()\n"
        "registry = {'make_bp': lambda: Blueprint('registry', __name__)}\n"
        "def make_bp():\n"
        "    return Blueprint('reader', __name__)\n"
        f"{register_call}\n",
    )
    records = boundary_analyzer.discover_route_registrations((adapter,))
    register_records = [record for record in records if record.registration_kind == "register_blueprint"]

    assert len(register_records) == 1
    record = register_records[0]
    assert record.parser_status == boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS
    assert record.proof_contract.final_gate == "fail_closed"
    assert record.fail_closed_reason == "dynamic_or_factory_blueprint_registration"
    assert record.blueprint_name == ""
    assert not [item for item in records if item.parser_status == boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED]

def test_epic034_w004_renderer_refuses_route_field_substring_without_typed_fields() -> None:
    result = _epic034_analyzer_result()
    assert result["work_item"] == "W-004"
    result["typed_route_records"] = []
    result["route_baseline_records"] = []
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_TYPED_ROUTE_FIELDS_MISSING"):
        generator.render_adapter_boundary_proof("2026-06-18T00:00:00Z", result)


def test_epic034_w004_legacy_baseline_parser_preserves_converter_colons() -> None:
    signature = "adapter/http_reader.py:app.get:/items/<int:id>:GET:item_view"
    records = boundary_analyzer._normalize_route_baseline((signature,))

    assert len(records) == 1
    record = records[0]
    assert record.parser_status == boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED
    assert record.route_path == "/items/<int:id>"
    assert record.http_methods == ("GET",)
    assert record.endpoint == "item_view"
    assert record.view_identity == "item_view"


def test_epic034_w004_malformed_legacy_baseline_fails_closed() -> None:
    records = boundary_analyzer._normalize_route_baseline(("adapter/http_reader.py:app.get:/missing_tail",))

    assert len(records) == 1
    assert records[0].parser_status == boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS
    assert records[0].fail_closed_reason == "unparseable_legacy_route_baseline"


def test_epic034_w004_serialized_typed_route_records_replay_as_baseline() -> None:
    result = _epic034_analyzer_result()
    serialized_records = tuple(result["typed_route_records"])

    records = boundary_analyzer._normalize_route_baseline(serialized_records)

    assert len(records) == len(serialized_records)
    assert all(isinstance(record, boundary_analyzer.RouteSignatureRecord) for record in records)
    supported = [record for record in records if record.parser_status == boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED]
    assert supported
    assert all(record.proof_contract.final_gate == "supported" for record in supported)
    assert all(record.proof_contract.unproven_fields == () for record in supported)


def test_epic034_w004_serialized_proof_inputs_do_not_crash_baseline_replay() -> None:
    records = boundary_analyzer._normalize_route_baseline((
        {
            "source_locus": "adapter/http_reader.py",
            "registration_kind": "add_url_rule",
            "parser_status": boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
            "owner_expression": "app",
            "proven_owner_type": "Flask",
            "route_path": "/x",
            "http_methods": ["GET"],
            "endpoint": "x",
            "view_identity": "view",
            "public_internal_classification": "public",
            "proof_inputs": [
                {"field": "route_path_source", "state": "literal", "value": "/x", "source": "serialized_test", "reason": ""},
                {"field": "endpoint_source", "state": "literal", "value": "x", "source": "serialized_test", "reason": ""},
                {"field": "method_source", "state": "proven", "value": "GET", "source": "serialized_test", "reason": ""},
            ],
        },
    ))

    assert len(records) == 1
    record = records[0]
    assert record.parser_status == boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED
    assert record.proof_contract.final_gate == "supported"
    assert record.proof_contract.unproven_fields == ()


def test_epic034_w004_supported_routes_require_final_proof_gate(tmp_path: Path) -> None:
    adapter = _write_boundary_temp(
        tmp_path,
        "proof_gate_supported.py",
        "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\napp.add_url_rule('/x', endpoint='x', view_func=view, methods=['GET'])\n",
    )
    records = boundary_analyzer.discover_route_registrations((adapter,))
    record = next(item for item in records if item.registration_kind == "add_url_rule")
    assert record.parser_status == boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED
    assert record.proof_contract.final_gate == "supported"
    assert record.proof_contract.unproven_fields == ()
    assert set(record.proof_contract.proven_fields) == set(boundary_analyzer.REQUIRED_SUPPORTED_ROUTE_PROOF_FIELDS)
    states = {fact.field: fact.state for fact in record.proof_states}
    assert states["route_path_source"] == boundary_analyzer.ProofState.LITERAL.value
    assert states["endpoint_source"] in {boundary_analyzer.ProofState.LITERAL.value, boundary_analyzer.ProofState.PROVEN.value}
    assert states["method_source"] == boundary_analyzer.ProofState.PROVEN.value
    assert states["owner_binding"] in {boundary_analyzer.ProofState.LITERAL.value, boundary_analyzer.ProofState.PROVEN.value}
    assert states["view_binding"] in {boundary_analyzer.ProofState.LITERAL.value, boundary_analyzer.ProofState.PROVEN.value}


def _public_route_state_record(
    *,
    path: str = "/reader",
    parser_status: str = boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED,
    classification: str = "public",
    final_gate: str = "supported",
) -> boundary_analyzer.RouteSignatureRecord:
    return boundary_analyzer.RouteSignatureRecord(
        source_locus="adapter/http_reader.py",
        registration_kind="add_url_rule",
        parser_status=parser_status,
        owner_expression="app",
        proven_owner_type="Flask",
        route_path=path,
        http_methods=("GET",),
        endpoint="reader",
        view_identity="reader_view",
        public_internal_classification=classification,
        signed_fields=(("route_path", path),),
        proof_contract=boundary_analyzer.RouteProofContract(
            final_gate,
            boundary_analyzer.REQUIRED_SUPPORTED_ROUTE_PROOF_FIELDS,
            boundary_analyzer.REQUIRED_SUPPORTED_ROUTE_PROOF_FIELDS if final_gate == "supported" else (),
            () if final_gate == "supported" else ("route_path_source",),
        ),
    )


def test_epic034_w004_public_route_pass_state_allows_only_reconciled_or_out_of_scope() -> None:
    record = _public_route_state_record()

    reconciled = boundary_analyzer._public_route_pass_state((record,), (record,), [], False)
    assert reconciled.passes is True
    assert reconciled.classification == boundary_analyzer.BOUNDARY_ALLOWED
    assert reconciled.verdict == "PASS"

    out_of_scope = boundary_analyzer._public_route_pass_state((), (), [], True)
    assert out_of_scope.passes is True
    assert out_of_scope.classification == boundary_analyzer.BOUNDARY_OUT_OF_SCOPE
    assert out_of_scope.verdict == "PASS"


@pytest.mark.parametrize(
    ("route_records", "baseline_records", "drift", "expected_reason"),
    [
        ((), (_public_route_state_record(),), [], "no supported public discovered"),
        ((_public_route_state_record(),), (), [], "no supported public baseline"),
        ((_public_route_state_record(),), (_public_route_state_record(path="/other"),), ["drift"], "route drift fails closed"),
        (
            (
                _public_route_state_record(),
                _public_route_state_record(
                    path="/ambiguous",
                    parser_status=boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
                ),
            ),
            (_public_route_state_record(),),
            [],
            "unknown discovered or baseline route records fail closed",
        ),
        (
            (_public_route_state_record(),),
            (
                _public_route_state_record(),
                _public_route_state_record(
                    path="/ambiguous",
                    parser_status=boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS,
                ),
            ),
            [],
            "unknown discovered or baseline route records fail closed",
        ),
        ((_public_route_state_record(final_gate="fail_closed"),), (_public_route_state_record(),), [], "supported route proof gates are incomplete"),
        ((_public_route_state_record(),), (_public_route_state_record(final_gate="fail_closed"),), [], "supported route proof gates are incomplete"),
    ],
)
def test_epic034_w004_public_route_pass_state_fails_closed_for_each_invariant(
    route_records: tuple[boundary_analyzer.RouteSignatureRecord, ...],
    baseline_records: tuple[boundary_analyzer.RouteSignatureRecord, ...],
    drift: list[str],
    expected_reason: str,
) -> None:
    state = boundary_analyzer._public_route_pass_state(route_records, baseline_records, drift, False)

    assert state.passes is False
    assert state.classification == boundary_analyzer.BOUNDARY_UNKNOWN
    assert state.verdict == "UNKNOWN"
    assert expected_reason in state.reason


def test_epic034_w004_public_route_reconciliation_fails_with_extra_ambiguous_route(tmp_path: Path) -> None:
    source_selection, request_shaping, response_mapping = _epic034_boundary_inputs()
    body = """
from flask import Flask
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
dynamic_path = '/ambiguous'
def ambiguous():
    return emit_public({'ok': True})
app.add_url_rule(dynamic_path, endpoint='ambiguous', view_func=ambiguous, methods=['GET'])
"""
    adapter = _write_boundary_temp(tmp_path, "matched_public_plus_ambiguous.py", body)
    route_records = boundary_analyzer.discover_route_registrations((adapter,))
    baseline = tuple(
        record
        for record in route_records
        if record.parser_status == boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED
        and record.public_internal_classification == "public"
        and record.route_path == "/good"
    )

    result = boundary_analyzer.analyze_adapter_boundary(
        source_selection=source_selection,
        request_shaping=request_shaping,
        response_mapping=response_mapping,
        adapter_loci=(adapter,),
        canonical_adapter_loci=(adapter,),
        presenter_loci=generator.ADAPTER_BOUNDARY_PRESENTER_LOCI,
        vendor_seam_loci=generator.ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI,
        pure_compute_loci=generator.ADAPTER_BOUNDARY_PURE_COMPUTE_LOCI,
        public_route_baseline=baseline,
        evidence_tool_loci=("tools/evidence/generate_hdapi_v2_contract_inventory.py", "tools/evidence/hdapi_v2_boundary_analyzer.py"),
    )

    public_routes = _finding_by_category(result, "public_routes")
    assert result["typed_public_route_signatures"] == result["route_baseline_signatures"]
    assert result["route_baseline_reconciled"] is False
    assert public_routes["classification"] == boundary_analyzer.BOUNDARY_UNKNOWN
    assert public_routes["verdict"] == "UNKNOWN"
    assert result["verdict_status"] != "PASS"
    assert result["unsupported_or_ambiguous_route_records"]
    assert public_routes["details"] == [
        boundary_analyzer.route_signature_from_record(record)
        for record in route_records
        if record.parser_status != boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED
        or record.public_internal_classification == boundary_analyzer.BOUNDARY_UNKNOWN
    ]


def test_epic034_w004_public_route_reconciliation_fails_with_keyword_factory_blueprint_record(tmp_path: Path) -> None:
    source_selection, request_shaping, response_mapping = _epic034_boundary_inputs()
    body = """
from flask import Flask, Blueprint
from engine.presenter.emitter import emit_public
app = Flask(__name__)
SAFE_MODE='1'
@app.route('/good')
def good():
    return emit_public({'ok': True})
def make_bp():
    return Blueprint('reader', __name__)
app.register_blueprint(blueprint=make_bp(), url_prefix='/public')
"""
    adapter = _write_boundary_temp(tmp_path, "matched_public_plus_keyword_factory_blueprint.py", body)
    route_records = boundary_analyzer.discover_route_registrations((adapter,))
    baseline = tuple(
        record
        for record in route_records
        if record.parser_status == boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED
        and record.public_internal_classification == "public"
        and record.route_path == "/good"
    )

    result = boundary_analyzer.analyze_adapter_boundary(
        source_selection=source_selection,
        request_shaping=request_shaping,
        response_mapping=response_mapping,
        adapter_loci=(adapter,),
        canonical_adapter_loci=(adapter,),
        presenter_loci=generator.ADAPTER_BOUNDARY_PRESENTER_LOCI,
        vendor_seam_loci=generator.ADAPTER_BOUNDARY_VENDOR_SEAM_LOCI,
        pure_compute_loci=generator.ADAPTER_BOUNDARY_PURE_COMPUTE_LOCI,
        public_route_baseline=baseline,
        evidence_tool_loci=("tools/evidence/generate_hdapi_v2_contract_inventory.py", "tools/evidence/hdapi_v2_boundary_analyzer.py"),
    )

    keyword_factory_records = [
        record
        for record in route_records
        if record.registration_kind == "register_blueprint"
        and record.fail_closed_reason == "dynamic_or_factory_blueprint_registration"
    ]
    assert len(keyword_factory_records) == 1
    assert keyword_factory_records[0].parser_status == boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS
    assert keyword_factory_records[0].public_internal_classification == boundary_analyzer.BOUNDARY_UNKNOWN
    assert result["typed_public_route_signatures"] == result["route_baseline_signatures"]
    assert result["route_baseline_reconciled"] is False
    public_routes = _finding_by_category(result, "public_routes")
    assert public_routes["classification"] == boundary_analyzer.BOUNDARY_UNKNOWN
    assert public_routes["verdict"] == "UNKNOWN"
    assert public_routes["verdict"] != "PASS"
    assert result["verdict_status"] != "PASS"
    assert public_routes["details"] == [
        boundary_analyzer.route_signature_from_record(record)
        for record in route_records
        if record.parser_status != boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED
        or record.public_internal_classification == boundary_analyzer.BOUNDARY_UNKNOWN
    ]


def test_epic034_w004_dynamic_route_fails_closed_before_supported_signature(tmp_path: Path) -> None:
    adapter = _write_boundary_temp(
        tmp_path,
        "proof_gate_dynamic_path.py",
        "from flask import Flask\napp = Flask(__name__)\npath = '/x'\ndef view():\n    return b'ok'\napp.add_url_rule(path, endpoint='x', view_func=view, methods=['GET'])\n",
    )
    records = boundary_analyzer.discover_route_registrations((adapter,))
    record = next(item for item in records if item.registration_kind == "add_url_rule")
    assert record.parser_status == boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS
    assert record.proof_contract.final_gate == "fail_closed"
    assert "route_path_source" in record.proof_contract.unproven_fields
    states = {fact.field: fact.state for fact in record.proof_states}
    assert states["route_path_source"] == boundary_analyzer.ProofState.DYNAMIC.value
    assert record.fail_closed_reason == "dynamic_or_missing_add_url_rule_path"


def test_epic034_w004_register_blueprint_preserves_none_and_empty_prefix_states(tmp_path: Path) -> None:
    adapter = _write_boundary_temp(
        tmp_path,
        "proof_gate_prefix_states.py",
        "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp_none = Blueprint('none', __name__)\nbp_empty = Blueprint('empty', __name__)\napp.register_blueprint(bp_none, url_prefix=None)\napp.register_blueprint(bp_empty, url_prefix='')\n",
    )
    records = boundary_analyzer.discover_route_registrations((adapter,))
    by_name = {record.blueprint_name: record for record in records if record.registration_kind == "register_blueprint"}
    none_states = {fact.field: fact.state for fact in by_name["bp_none"].proof_states}
    empty_states = {fact.field: fact.state for fact in by_name["bp_empty"].proof_states}
    assert none_states["blueprint_register_state"] == boundary_analyzer.ProofState.EXPLICIT_NONE.value
    assert empty_states["blueprint_register_state"] == boundary_analyzer.ProofState.EXPLICIT_EMPTY.value


def test_epic034_w004_explicit_none_required_route_fields_fail_closed(tmp_path: Path) -> None:
    adapter = _write_boundary_temp(
        tmp_path,
        "proof_gate_explicit_none_required.py",
        "from flask import Flask\napp = Flask(__name__)\ndef view():\n    return b'ok'\n@app.route(None)\ndef none_route():\n    return b'bad'\napp.add_url_rule('/x', endpoint=None, view_func=view, methods=['GET'])\n",
    )
    records = boundary_analyzer.discover_route_registrations((adapter,))
    decorator = next(item for item in records if item.registration_kind == "route_decorator")
    add_url_rule = next(item for item in records if item.registration_kind == "add_url_rule")

    assert decorator.parser_status == boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS
    assert decorator.proof_contract.final_gate == "fail_closed"
    assert "route_path_source" in decorator.proof_contract.unproven_fields
    decorator_states = {fact.field: fact.state for fact in decorator.proof_states}
    assert decorator_states["route_path_source"] == boundary_analyzer.ProofState.EXPLICIT_NONE.value

    assert add_url_rule.parser_status == boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS
    assert add_url_rule.proof_contract.final_gate == "fail_closed"
    assert "endpoint_source" in add_url_rule.proof_contract.unproven_fields
    add_url_rule_states = {fact.field: fact.state for fact in add_url_rule.proof_states}
    assert add_url_rule_states["endpoint_source"] == boundary_analyzer.ProofState.EXPLICIT_NONE.value


def test_epic034_w004_blueprint_decorator_without_registration_fails_closed(tmp_path: Path) -> None:
    adapter = _write_boundary_temp(
        tmp_path,
        "proof_gate_unregistered_blueprint.py",
        "from flask import Blueprint\nbp = Blueprint('bp', __name__)\n@bp.get('/x')\ndef view():\n    return b'ok'\n",
    )
    records = boundary_analyzer.discover_route_registrations((adapter,))
    record = next(item for item in records if item.registration_kind == "route_decorator")

    assert record.parser_status == boundary_analyzer.BOUNDARY_ROUTE_AMBIGUOUS
    assert record.fail_closed_reason == "unproven_blueprint_registration"
    assert record.proof_contract.final_gate == "fail_closed"
    assert "blueprint_register_state" in record.proof_contract.unproven_fields
    states = {fact.field: fact.state for fact in record.proof_states}
    assert states["blueprint_register_state"] == boundary_analyzer.ProofState.MISSING.value


def test_epic034_w004_blueprint_decorator_requires_proven_registration_mount(tmp_path: Path) -> None:
    adapter = _write_boundary_temp(
        tmp_path,
        "proof_gate_registered_blueprint.py",
        "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('bp', __name__)\n@bp.get('/x')\ndef view():\n    return b'ok'\napp.register_blueprint(bp, url_prefix=None)\n",
    )
    records = boundary_analyzer.discover_route_registrations((adapter,))
    record = next(item for item in records if item.registration_kind == "route_decorator")

    assert record.parser_status == boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED
    assert record.proof_contract.final_gate == "supported"
    assert record.proof_contract.unproven_fields == ()
    states = {fact.field: fact.state for fact in record.proof_states}
    assert states["blueprint_register_state"] == boundary_analyzer.ProofState.PROVEN.value

def test_epic034_w004_renderer_refuses_supported_record_without_complete_proof_contract() -> None:
    result = _epic034_analyzer_result()
    broken = copy.deepcopy(result)
    for record in broken["typed_route_records"]:
        if record["parser_status"] == boundary_analyzer.BOUNDARY_ROUTE_SUPPORTED:
            record["proof_contract"]["final_gate"] = "fail_closed"
            record["proof_contract"]["unproven_fields"] = ["endpoint_source"]
            break
    with pytest.raises(ValueError, match="ADAPTER_BOUNDARY_SUPPORTED_ROUTE_PROOF_INCOMPLETE"):
        generator.render_adapter_boundary_proof("2026-06-18T00:00:00Z", broken)


def test_missing_ruby_is_a_typed_failure_naming_the_dependency(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # HDE-CRD-0003 S07 (FND-037): without ruby on PATH the YAML route specifications cannot be parsed.
    monkeypatch.setattr(generator, "_RUBY", [])
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(generator.MissingDependencyError) as raised:
        generator.parse_yaml_openapi(b"openapi: 3.1.0\n", "v2-routes.yaml")
    message = str(raised.value)
    assert message.startswith("MISSING_DEPENDENCY:ruby")
    assert not any(ch.isdigit() for ch in message) and str(tmp_path) not in message
