#!/usr/bin/env python3
"""Classify an exact Git change into the smallest safe CI lane set.

The classifier is deliberately repository-owned and fail-safe. Known paths select
only the lanes whose protected inputs they can affect. Unclassified paths and Git
events without a usable comparison base fail explicitly rather than silently
skipping protection.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Iterable, Sequence


ROOT = Path(__file__).resolve().parents[2]
# HDE-EPIC044 WU-PR-05: ``bench`` runs the three bench job definitions (the
# ``small`` profile as pull-request smoke) when a change can move a measured surface.
LANES = ("product", "compat", "db", "rails", "evidence", "qa", "release", "bench")
SHA_RE = re.compile(r"[0-9a-fA-F]{40,64}\Z")

_FULL_VALIDATION_PREFIXES = (
    ".claude/",  # agent hooks execute shell commands every session turn
    ".github/",
    # HDE-CRD-0003 S17: the PF tool inputs (manifest, vendored copies, resolver and
    # refresh tool) feed readers in several lanes, so a change to them selects every lane.
    "tools/pf_tool_inputs/",
)
_FULL_VALIDATION_PATHS = {
    ".gitignore",
    "ci/checks/classify_ci_changes.py",
    "pyproject.toml",
    "pytest.ini",
    "requirements-dev.txt",
    # HDE-EPIC044 WU-PR-02: the hashed runtime lock is what CI installs, as
    # requirements.txt was before it.
    "requirements.lock",
    "requirements.txt",
    "tests/evidence/test_rails_ci_workflow_integration.py",
}
_FULL_VALIDATION_SUPPLEMENTAL_TESTS = (
    "tests/adapter/test_compat_writer_transport.py",
    "tests/adapter/test_env_guard_forbidden_matrix.py",
    "tests/adapter/test_env_guard_import.py",
    "tests/adapter/test_env_guard_import_purity.py",
    "tests/adapter/test_env_guard_prod_variants.py",
    "tests/adapter/test_env_guard_silence_and_idempotence.py",
    "tests/adapter/test_gate_auth.py",
    "tests/adapter/test_headers_and_determinism.py",
    "tests/arch/test_arch_guards.py",
    "tests/bodygraph/test_bg_resolve_route_policy.py",
    "tests/bodygraph/test_gates.py",
    "tests/bodygraph/test_resolver_vendor.py",
    "tests/categories/test_registry_and_purity.py",
    "tests/cli/test_aux_preview.py",
    "tests/cli/test_bg_resolve.py",
    "tests/cli/test_cli_file_inputs.py",
    "tests/cli/test_cli_install_help.py",
    "tests/cli/test_cli_plain_text_on_a_terminal.py",
    "tests/cli/test_dev_sampler_cli.py",
    "tests/cli/test_showcompat_sources.py",
    "tests/compliance/test_cli_admin_gate_sidecar_perms_and_stdout_hash_invariance.py",
    "tests/compliance/test_invocation_tag_accept_reject_and_roundtrip.py",
    "tests/compliance/test_log_shape_snapshot.py",
    "tests/compliance/test_reader_etag_and_conditional.py",
    "tests/compliance/test_reader_etag_compression_invariance.py",
    "tests/compliance/test_release_id_precedence_and_grep_guard.py",
    "tests/config/test_alias_policy_enforcement.py",
    "tests/config/test_config_artifacts.py",
    "tests/config/test_config_loader_unknown_ids_fail_closed.py",
    "tests/config/test_execution_coherence.py",
    "tests/config/test_magic10_v2_contracts.py",
    "tests/config/test_magic10_v2_loader.py",
    "tests/config/test_manifest_schema.py",
    "tests/config/test_production_admission.py",
    "tests/config/test_registry_catalog_contract.py",
    "tests/config/test_registry_report.py",
    "tests/config/test_registry_report_determinism.py",
    "tests/config/test_registry_report_indexing.py",
    "tests/config/test_typed_bundles.py",
    "tests/epic003/test_error_message_map.py",
    "tests/epic003/test_http_home_single_path.py",
    "tests/epic003/test_legacy_imports_denied.py",
    "tests/evidence/test_aux_preview_identity_parity.py",
    "tests/evidence/test_cli_conformance_artifacts.py",
    "tests/evidence/test_db_runtime_posture.py",
    "tests/evidence/test_env_matrix_snapshot_v3.py",
    "tests/evidence/test_epic030_pr01_pr03_fail_closed_evidence.py",
    "tests/evidence/test_epic030_pr04_band_thresholds_evidence.py",
    "tests/evidence/test_evidence_index_env.py",
    "tests/evidence/test_evidence_index_snapshot.py",
    "tests/evidence/test_evidence_index_token_sets.py",
    "tests/evidence/test_evidence_tool_ownership.py",
    "tests/evidence/test_hdapi_v2_contract_inventory.py",
    "tests/evidence/test_identity_provenance.py",
    "tests/evidence/test_internal_version_manifest_captures.py",
    "tests/evidence/test_presenter_evidence_ownership.py",
    "tests/evidence/test_refresh_policy_snapshot.py",
    "tests/evidence/test_release_bindings.py",
    "tests/evidence/test_sanity_evidence_index.py",
    "tests/evidence/test_v2_mapped_cache_evidence.py",
    "tests/hdctl/test_cli_admin_sidecar_invariance.py",
    "tests/hdctl/test_cli_showcompat_parity.py",
    "tests/hdctl/test_cli_streams_and_exits.py",
    "tests/hdctl/test_cli_two_run_identity.py",
    "tests/infra/test_hash_coupling.py",
    "tests/infra/test_sercanon_bytes.py",
    "tests/integration/test_normalized_fixture.py",
    "tests/invariance/test_bytes_identity.py",
    "tests/invariance/test_determinism_env_helper.py",
    "tests/invariance/test_locale_tz.py",
    "tests/loader/test_load_chart_fixture_only.py",
    "tests/loader/test_loader_hdapi_ignores_tz.py",
    "tests/loader/test_loader_logs_keys_only.py",
    "tests/loader/test_pinned_lists_not_empty.py",
    "tests/loader/test_validators_strict.py",
    "tests/m10/test_defs_order.py",
    "tests/m10/test_m10_symmetry_identity.py",
    "tests/mech/test_arrays_as_sets.py",
    "tests/mech/test_constants.py",
    "tests/provider/test_hdapi_error_mapping.py",
    "tests/provider/test_hdapi_json_headers.py",
    "tests/provider/test_provider_interface_contract.py",
    "tests/provider/test_prtest_precedence_and_artifact.py",
    "tests/provider/test_resolve_log_correlation_id.py",
    "tests/provider/test_secrets_dir_invalid.py",
    "tests/provider/test_secrets_unknown_provider_is_misconfigured.py",
    "tests/provider/test_startup_logging.py",
    "tests/provider/test_vendor_and_prod_guard.py",
    "tests/provider/test_vendor_and_prod_guard_min.py",
    "tests/provider/test_vendor_call_rails_and_config.py",
    "tests/provider/test_vendor_guard_min.py",
    "tests/qa/test_cli_admin_dumps.py",
    "tests/qa/test_cli_admin_parity.py",
    "tests/qa/test_epic021_scaffolding.py",
    "tests/qa/test_epic023_acceptance_alignment.py",
    "tests/qa/test_epic024_bootstrap_status.py",
    "tests/qa/test_qa_tool_ownership.py",
    "tests/scripts/test_dev_sampler_healthcheck.py",
    "tests/support/test_change_gates.py",
    "tests/transport/test_a7_transport_proofs.py",
    "tests/transport/test_aux_narrative.py",
    "tests/transport/test_ops_rails_refusal.py",
    "tests/transport/test_writers_errors_headers.py",
    "tests/unit/test_narratives_composer.py",
    "tests/unit/test_no_io_guard.py",
    "tests/unit/test_sampler_core.py",
    "tests/unit/test_viewer_prefs_normalization.py",
)
# Administrative closeout validation is not ordinary required PR CI (Plan Templates, "CI lane
# classification and automated budget-control discipline"), and the close-pack writer runs only
# at the close of a full work-unit cycle (HDE Build Notes). Its test therefore runs only when
# the writer, a close-candidate schema, the closeout workflow or the test itself changes, never
# as full validation.
_CLOSE_STAGE_TESTS = ("tests/qa/test_generate_epic_close_pack.py",)
_CLOSE_STAGE_TEST_OWNERS = {
    ".github/workflows/epic-closeout-validation.yml": _CLOSE_STAGE_TESTS,
}
_FULL_VALIDATION_INACTIVE_TESTS: set[str] = set()
# HDE-CRD-0002 WU-PR-01 resolved the former inactive set: each file is either
# in the supplemental roster above or retired (tests/retired_tests.md). A file
# added here again fails closed on direct edit until it has a disposition.
_HISTORICAL_PREFIXES = (
    ".audit_src/",
    "_archive/",
    "_backup_",
    # HDE-CRD-0003 S12: artifacts/architecture/ is no longer historical. The governed
    # snapshot is regenerated by its generator and its --check runs in CI (IF-12).
    "artifacts/epic020/",
    "audit/history/",
    "audit/historical/",
    "audit/ops/",
)
_HISTORICAL_PATHS = {
    # Exact legacy archives retired by the Product Owner during PR02 recovery.
    ".backup_epic004/changelog_20251024121758.tgz",
    "handoff/epic004_live_evidence_20251022T202304Z.tar.gz",
}
_DOCUMENTATION_PREFIXES = (
    "docs/crd/",
    "docs/ephemeral/",
    "docs/graph/",
    "docs/pfcanon/",
    "docs/plans/",
    "docs/prompt_ecosystem_management/",
    "docs/qa/",
    "docs/run/",
)
_DOCUMENT_SUFFIXES = {".adoc", ".md", ".rst"}
_DOCUMENT_PATHS = {
    # HDE-CRD-0002 WU-PR-08 (S16): the environment template; nothing in the
    # repository reads it.
    ".env.example",
    "LICENSE",
    "AcceptanceMap.md",
    "AGENTS.md",
    "ARCHITECTURE.md",
    "CHANGELOG.md",
    "README.md",
}
_RELEASE_EVIDENCE_PREFIXES = (
    "artifacts/audit/",
    "artifacts/bodygraph/",
    "artifacts/cards/",
    "artifacts/cli/",
    "artifacts/config_bundles/",
    "artifacts/db/",
    "artifacts/identity/",
    "artifacts/math/",
    "artifacts/ops/",
    "artifacts/parity/",
    "artifacts/presenter/",
    "artifacts/proofs/",
    "artifacts/reader/",
    "artifacts/registry/",
    "artifacts/runtime/",
    "artifacts/thresholds/",
    "artifacts/vendor/",
    "audit/gates/",
    "docs/evidence/",
)
_RELEASE_IMPLEMENTATION_PATHS = {
    "ci/checks/check_evidence_index_hash.sh",
    # HDE-EPIC043 WU-PR-11: the typed-bundle consumer schemas, which the
    # release closure's bundle step and the config-family publication execute.
    "docs/schemas/config_bundle_be.json",
    "docs/schemas/config_bundle_fe.json",
    "ci/checks/check_env_pins.sh",
    "ci/checks/check_final_lf.sh",
    "ci/checks/check_mirror_schema.sh",
    "ci/checks/run_rails_job_definitions.py",
    "scripts/release_id_recompute.py",
    "tests/evidence/test_internal_version_manifest_captures.py",
    "tools/cli/generate_cli_conformance_artifacts.py",
    "tools/cli/generate_showcompat_artifacts.py",
    "tools/config/generate_bundles.py",
    "tools/config/generate_config_artifacts.py",
    "tools/config/artifacts.py",
    "tools/generate_registry_report.py",
    "tools/evidence/build_release_attestation.py",
    "tools/evidence/generate_a7_transport_proofs.py",
    "tools/evidence/generate_bodygraph_policy_proofs.py",
    "tools/evidence/generate_db_runtime_posture.py",
    "tools/evidence/generate_determinism_gate_proofs.py",
    "tools/evidence/generate_env_matrix_snapshot.py",
    "tools/evidence/generate_hde_epic038_direct_db_selection.py",
    "tools/evidence/generate_identity_provenance.py",
    "tools/evidence/generate_narrative_registry_diff.py",
    "tools/evidence/generate_open_rails_abba_proof.py",
    "tools/evidence/generate_rails_gate_evidence.py",
    "tools/evidence/generate_release_bindings.py",
    "tools/evidence/generate_v2_mapped_cache_evidence.py",
    "tools/evidence/orientation_demo.py",
    "tools/evidence/regenerate_identity_closure.py",
    "tools/evidence/retained_evidence_safety.py",
    "tools/evidence/run_canonical_json_gate.py",
    "tools/evidence/run_sanity_pipeline.py",
    "tools/evidence/run_sanity_pipeline_gate.py",
    "tools/evidence/update_evidence_index.py",
    "tools/evidence/validate_evidence_paths.py",
}
_RELEASE_IDENTITY_INPUT_PATHS = {"catalog/manifest.json"}
# HDE-CRD-0006 WU-PR-06 (S13): what the current narrative evidence check reads and the code it
# validates with. Each adds the evidence lane, which runs the check, to the path's other lanes.
# The generator, its outputs, the pipeline and the closure select that lane already.
_NARRATIVE_EVIDENCE_INPUT_PATHS = frozenset({
    "catalog/manifest.json",
    *(
        f"catalog/narratives/{name}.json{suffix}"
        for name in ("keys", "manifest", "palettes", "suppression_map", "templates")
        for suffix in ("", ".sha256")
    ),
    "engine/compat/categories.py",
    "engine/narratives/constants.py",
    "engine/narratives/lints.py",
    "engine/runtime/determinism_env.py",
})
_ARCHITECTURE_ANALYSIS_PATHS = {
    "tests/evidence/test_architecture_snapshot.py",
    "tools/evidence/generate_architecture_snapshot.py",
}
_WORKFLOW_CONTROL_PATH_LANES = {
    "ci/checks/check_agents_md_citations.py": {"product"},
    "ci/checks/check_env_pins.sh": set(LANES),
    "ci/checks/check_cli_help.sh": {"compat"},
    "ci/checks/run_rails_job_definitions.py": {"rails", "release"},
    "tools/cli/emitter_symbol_proof.py": {"compat"},
    "tools/cli/serializer_grep_guard.py": {"compat"},
    "tools/order/generate_ordering_artifacts.py": {"product"},
    # HDE-CRD-0002 WU-PR-03 (S09): the operator verification script, which now
    # drives the canonical dev runner, and the retired dev Reader harness.
    "VERIFY.sh": {"product"},
    "dev/reader_harness/__init__.py": {"product"},
    "dev/reader_harness/app.py": {"product"},
    # HDE-CRD-0003 S03: the non-canonical Flask start helper defaults APP_ENV for
    # the compat route's dev/admin gate; its owner test is in the compat lane.
    "run_flask_dev.sh": {"compat"},
    # HDE-EPIC044 WU-PR-02: the image definition and the devcontainer's install
    # script are pinned by the rails lane's workflow integration test.
    "ci/image/Containerfile": {"rails"},
    # HDE-EPIC044 WU-PR-10: two removed start declarations. A change to either path selects
    # the rails lane, whose workflow integration test asserts that the image definition is
    # the only start definition and that its capture is current.
    "Procfile": {"rails"},
    "validation/service_cmd.txt": {"rails"},
    # HDE-CRD-0006 WU-PR-05: the dev container's image, which must give the pinned Python.
    ".devcontainer/devcontainer.json": {"rails"},
    ".devcontainer/scripts/post-create.sh": {"rails"},
    # HDE-CRD-0006 WU-PR-06 (S06): the reach rule, which the rails lane's workflow integration
    # test applies.
    "tools/ci/prepush_check.py": {"product", "rails"},
}
_RAILS_MARKERS = (
    "open_rails",
    "rails_",
    "resolver_vendor",
    "vendor_client",
)
_COMPAT_MARKERS = (
    "/adapter/",
    "/catalog/",
    "/cli/",
    "/compat",
    "/http/",
    "/serializer",
    "/schemas/",
    "/transport/",
    "emitter",
    "http_reader",
    "showcompat",
)
_DB_MARKERS = (
    "/db/",
    "/migrations/",
    "/sql/",
    "cache_keys",
    "db_access",
    "direct_db",
    "ingest",
    "mapped_cache",
    "ops03",
)
_DB_AWARE_PRODUCT_PATHS = {"adapter/http_reader.py"}
_PRODUCT_PREFIXES = (
    "adapter/",
    "catalog/",
    "config/",
    "engine/",
    "math/",
    "migrations/",
    "presenter/",
    "schemas/",
    "scripts/",
    "sql/",
)
_SCHEMA_LANE_PREFIXES = (
    ("schemas/hde_release_attestation", {"release"}),
    ("schemas/architecture_snapshot", {"evidence"}),
    (
        "schemas/hde_epic038_direct_db_selection",
        {"db", "evidence", "release"},
    ),
    ("schemas/hde_epic038_ops03_", {"evidence"}),
)
_HISTORICAL_BACKUP_PATHS = {
    "engine/config/provider_loader.bak2",
    "engine/config/provider_loader.py.bak.1758996879",
    "engine/serializer/canon.py.bak.20251022212047",
    "scripts/card_close.sh.bak",
    "scripts/hdctl.backup.py",
    "scripts/hdctl.py.bak",
}
_NARRATIVE_TEST_OWNERS = (
    "tests/unit/test_narratives_router.py",
    "tests/unit/test_narratives_loader.py",
    "tests/cli/test_aux_preview.py",
)
# HDE-EPIC040-PR06: promoted release members outside the product prefixes and
# the loader-produced narrative pack mount (engine/narratives/loader.py writes
# narratives/<pack_sha>/ on first use; the tracked mount keeps every live
# evaluation residue-free).  The token map is a member of the admitted release
# roster written by its owner in canonical bytes.
_PROMOTED_MEMBER_PATH_LANES = {
    "errors/token_map/token_map.json": frozenset({"compat", "product", "release"}),
    "tools/errors/generate_error_artifacts.py": frozenset({"compat", "release"}),
    # HDE-CRD-0006 WU-PR-10 (S20): the nine-case failure-code proof the captures come from.
    "tools/errors/failure_code_proof.py": frozenset({"compat", "release"}),
}
_PROMOTED_MEMBER_OWNER_PATHS = {
    "errors/token_map/token_map.json": ("tests/cli/test_errors_parity.py",),
    "tools/errors/generate_error_artifacts.py": ("tests/cli/test_errors_parity.py",),
    "tools/errors/failure_code_proof.py": (
        "tests/cli/test_errors_parity.py",
        "tests/tools/test_failure_code_proof.py",
    ),
}
_NARRATIVE_MOUNT_PREFIX = "narratives/"
_NARRATIVE_MOUNT_LANES = frozenset({"compat", "product"})
_HTTP_READER_MODULE = "adapter.http_reader"
_HTTP_READER_TEST_IMPORT_MODULE = "ci.checks.import_http_reader_for_tests"
_HTTP_READER_TEST_IMPORT_SEAM = (
    "ci/checks/import_http_reader_for_tests.py"
)
_HTTP_READER_OWNERSHIP_GUARD = "tests/evidence/test_http_reader_ci_ownership.py"
_HTTP_READER_TEST_OWNERS = (
    "tests/adapter/test_compat_http_dev.py",
    "tests/adapter/test_compat_http_parity.py",
    "tests/adapter/test_diagnostic_writer.py",
    "tests/adapter/test_dev_sampler_http.py",
    "tests/adapter/test_gate_auth.py",
    "tests/cli/test_aux_preview.py",
    "tests/compat/test_abba_parity.py",
    "tests/compliance/test_logging_filter_keys_only_and_redactions.py",
    # HDE-EPIC044 WU-PR-08: both force the 500 through adapter.http_reader's payload seam.
    "tests/compliance/test_production_log_redaction.py",
    # HDE-EPIC044 WU-PR-12: forces the transport-outcome 500 through the same payload seam.
    "tests/compliance/test_production_request_line_labels.py",
    "tests/db/test_conn_env_only.py",
    "tests/db/test_no_import_time_connect.py",
    "tests/evidence/test_hdapi_v2_contract_inventory.py",
    _HTTP_READER_OWNERSHIP_GUARD,
    "tests/http/test_compat_endpoint_contract.py",
    "tests/http/test_dev_conjunction_http.py",
    "tests/http/test_endpoint_catalog.py",
    "tests/http/test_production_no_store_matrix.py",
    "tests/http/test_reader_a7_transport.py",
    "tests/http/test_reader_post_v1.py",
    "tests/http/test_reader_post_v2.py",
    # HDE-EPIC043 WU-PR-09: the switch posts to the Reader route over a candidate root.
    "tests/m10_v2/test_switch.py",
    "tests/runtime/test_emit_public_legacy_helper.py",
    "tests/runtime/test_identity.py",
    "tests/transport/test_aux_narrative.py",
    "tests/transport/test_internal_version_contract.py",
    "tests/transport/test_ops_rails_refusal.py",
    "tests/transport/test_writers_errors_headers.py",
)
_HTTP_READER_INDIRECT_TEST_OWNERS = {
    "tests/adapter/test_dev_sampler_http.py",
    "tests/adapter/test_gate_auth.py",
    "tests/compliance/test_logging_filter_keys_only_and_redactions.py",
    "tests/evidence/test_hdapi_v2_contract_inventory.py",
    "tests/http/test_compat_endpoint_contract.py",
    "tests/transport/test_ops_rails_refusal.py",
}
_HTTP_READER_DYNAMIC_TEST_OWNERS = {
    "tests/db/test_conn_env_only.py",
    "tests/db/test_no_import_time_connect.py",
}
_HTTP_READER_DYNAMIC_TEST_OWNER_SHA256 = {
    "tests/db/test_conn_env_only.py": "f66e19f653f90be9c3cf29fb4a8dad0e4d67930b208df52152677df789c53b2d",
    "tests/db/test_no_import_time_connect.py": "ccf5863a8df173ab2c825fe5f981192dca1b7ccb3b9d1178adf1e1e1ebce526e",
}
_HTTP_READER_LITERAL_REFERENCE_TEST_OWNERS = {
    # This indirect owner validates Reader's public log-route identifier.
    "tests/compliance/test_logging_filter_keys_only_and_redactions.py",
}
# HDE-CRD-0003 S16 (WU-PR-03): the score-distribution utility's owner test. It owns the
# tool's files and joins the owners of every scoring configuration and code path (EC-20).
_SCORE_DISTRIBUTION_OWNER_TEST = "tests/tools/test_score_distribution.py"
# HDE-CRD-0006 WU-PR-07 (S09): the refresh command reuses the scoring tool and the AB/BA tool.
_CUT_REFRESH_TEST = "tests/scripts/test_refresh_cut_identities.py"
# HDE-EPIC043 WU-PR-05 (HDE-DIST008.3): the release-attestation contract test. It calls the
# attestation verifier and reads the thresholds version that labels the active release, so it
# joins the owners of the builder, the attestation schemas and math/thresholds.json. A
# manifest-only change stays with the release lane, which builds the real bundle.
_ATTESTATION_CONTRACT_TEST = "tests/tools/test_magic10_release_attestation_contract.py"
# HDE-EPIC044 WU-PR-07 (HDE-COAG001.4): the owner test of the /internal/version evidence
# tool. It also owns the identity module, whose constants are coupling sources, and the
# identity closure, whose internal_version step runs the tool.
_INTERNAL_VERSION_TOOL_TEST = "tests/tools/test_internal_version_artifacts.py"
_PRODUCT_TEST_OWNER_PATHS = {
    # HDE-EPIC044 WU-PR-04 (HDE-DIST004.2): the one metrics vocabulary. Not a release member.
    # HDE-EPIC044 WU-PR-12: the production request line imports its route classes and label
    # values, and the alert and dashboard definitions' test reads them.
    "engine/ops/metrics_vocabulary.py": (
        "tests/ops/test_metrics_vocabulary.py",
        "tests/tools/test_bench_stats.py",
        "tests/tools/test_bench_report.py",
        "tests/compliance/test_production_request_line_labels.py",
        "tests/ops/test_alert_definitions.py",
    ),
    "engine/core/core.py": (
        "tests/core/test_engine_core_purity.py",
        "tests/core/test_engine_core_abba.py",
        "tests/core/test_engine_core_determinism.py",
        _SCORE_DISTRIBUTION_OWNER_TEST,
        # HDE-EPIC043 WU-PR-09: the switch (HDE-CONJ010.4, HDE-CONJ010.5).
        "tests/m10_v2/test_switch.py",
    ),
    "engine/core/__init__.py": (
        "tests/core/test_engine_core_purity.py",
        _SCORE_DISTRIBUTION_OWNER_TEST,
    ),
    "catalog/gates_v1.json": (_SCORE_DISTRIBUTION_OWNER_TEST,),
    "catalog/magic10.json": ("tests/config/test_magic10_v2_loader.py", "tests/evidence/test_hde_epic042_v2_contract_evidence.py", _SCORE_DISTRIBUTION_OWNER_TEST),
    "catalog/magic10_caps.json": ("tests/config/test_magic10_v2_loader.py", "tests/evidence/test_hde_epic042_v2_contract_evidence.py", _SCORE_DISTRIBUTION_OWNER_TEST),
    "catalog/magic10_seeds.json": (_SCORE_DISTRIBUTION_OWNER_TEST,),
    "math/thresholds.json": (_SCORE_DISTRIBUTION_OWNER_TEST, _ATTESTATION_CONTRACT_TEST),
    "engine/bodygraph/gates.py": (
        "tests/bodygraph/test_gates.py",
        _SCORE_DISTRIBUTION_OWNER_TEST,
    ),
    "catalog/channels_v1.json": (
        "tests/config/test_registry_catalog_contract.py",
        "tests/config/test_typed_bundles.py",
        "tests/compare/test_arrays_as_sets.py",
        "tests/evidence/test_canonical_json_gate_check_outputs.py",
        "tests/config/test_magic10_v2_loader.py",
        "tests/evidence/test_hde_epic042_v2_contract_evidence.py",
        _SCORE_DISTRIBUTION_OWNER_TEST,
    ),
    "schemas/channels_v1.schema.json": (
        "tests/config/test_registry_catalog_contract.py",
        "tests/config/test_typed_bundles.py",
        "tests/compare/test_arrays_as_sets.py",
        "tests/evidence/test_canonical_json_gate_check_outputs.py",
    ),
    # HDE-EPIC043 WU-PR-10: the v1 configuration and v1 result schemas left the release at the
    # cut; the v2 contract module reads them (the v2 configuration's v1-derived content and the
    # result-schema pairs). The v1 mechanics schema has no reader left outside the retired v1
    # validators, so it has no owner and a change to it fails closed until one is registered.
    "catalog/magic10_mechanics_v1.json": (
        "tests/config/test_magic10_v2_contracts.py",
        _SCORE_DISTRIBUTION_OWNER_TEST,
    ),
    "schemas/magic10_result_v1.schema.json": ("tests/config/test_magic10_v2_contracts.py",),
    "schemas/magic10_compat_result_v1.schema.json": ("tests/config/test_magic10_v2_contracts.py",),
    # HDE-EPIC043 WU-PR-10 (HDE-DIST008.2): the governed v2 configuration the cut writes. The
    # config tool's catalog logs validate it, and the S16 owner joins every scoring configuration.
    "catalog/magic10_mechanics_v2.json": (
        "tests/config/test_magic10_v2_contracts.py",
        "tests/config/test_magic10_v2_loader.py",
        "tests/evidence/test_hde_epic042_v2_contract_evidence.py",
        _SCORE_DISTRIBUTION_OWNER_TEST,
        "tests/config/test_config_artifacts.py",
    ),
    "catalog/centers_v1.json": ("tests/config/test_magic10_v2_contracts.py", "tests/config/test_magic10_v2_loader.py", "tests/evidence/test_hde_epic042_v2_contract_evidence.py"),
    "catalog/type_pairing_v1.json": ("tests/config/test_magic10_v2_contracts.py", "tests/config/test_magic10_v2_loader.py", "tests/evidence/test_hde_epic042_v2_contract_evidence.py"),
    "schemas/centers_v1.schema.json": ("tests/config/test_magic10_v2_contracts.py", "tests/config/test_magic10_v2_loader.py", "tests/evidence/test_hde_epic042_v2_contract_evidence.py"),
    "schemas/type_pairing_v1.schema.json": ("tests/config/test_magic10_v2_contracts.py", "tests/config/test_magic10_v2_loader.py", "tests/evidence/test_hde_epic042_v2_contract_evidence.py"),
    "schemas/magic10_mechanics_v2.schema.json": ("tests/config/test_magic10_v2_contracts.py", "tests/config/test_magic10_v2_loader.py", "tests/evidence/test_hde_epic042_v2_contract_evidence.py"),
    "schemas/thresholds_v2.schema.json": ("tests/config/test_magic10_v2_contracts.py", "tests/config/test_magic10_v2_loader.py", "tests/evidence/test_hde_epic042_v2_contract_evidence.py"),
    "schemas/magic10_result_v2.schema.json": ("tests/config/test_magic10_v2_contracts.py", "tests/config/test_magic10_v2_loader.py", "tests/evidence/test_hde_epic042_v2_contract_evidence.py"),
    "schemas/magic10_compat_result_v2.schema.json": ("tests/config/test_magic10_v2_contracts.py", "tests/config/test_magic10_v2_loader.py", "tests/evidence/test_hde_epic042_v2_contract_evidence.py"),
    "engine/config/registry_loader.py": (
        "tests/config/test_registry_catalog_contract.py",
        "tests/config/test_config_loader_unknown_ids_fail_closed.py",
        "tests/config/test_alias_policy_enforcement.py",
        "tests/config/test_manifest_schema.py",
        "tests/config/test_production_admission.py",
        "tests/config/test_execution_coherence.py",
        "tests/config/test_typed_bundles.py",
        "tests/config/test_magic10_v2_loader.py",
        "tests/evidence/test_hde_epic042_v2_contract_evidence.py",
        _SCORE_DISTRIBUTION_OWNER_TEST,
        # HDE-EPIC043 WU-PR-09: the switch (HDE-CONJ010.4, HDE-CONJ010.5).
        "tests/m10_v2/test_switch.py",
    ),
    "engine/config/magic10_v2_loader.py": (
        "tests/config/test_magic10_v2_loader.py",
        "tests/evidence/test_hde_epic042_v2_contract_evidence.py",
        # HDE-EPIC043 WU-PR-04: the v2 proof family (HDE-DIST008.1).
        "tests/m10_v2/test_family_config_rejection.py",
    ),
    "engine/serializer/canon.py": (
        "tests/cli/test_serializer_guards.py",
        "tests/config/test_execution_coherence.py",
    ),
    "engine/stable/sercanon.py": (
        "tests/cli/test_serializer_guards.py",
        "tests/config/test_execution_coherence.py",
        "tests/infra/test_sercanon_bytes.py",
    ),
    "engine/categories/registry.py": (
        "tests/categories/test_registry_and_purity.py",
        "tests/config/test_execution_coherence.py",
        _SCORE_DISTRIBUTION_OWNER_TEST,
    ),
    "engine/config/bundles.py": ("tests/config/test_typed_bundles.py",),
    "catalog/manifest.json": (
        "tests/runtime/test_identity.py",
        "tests/evidence/test_release_manifest_content_binding.py",
    ),
    # HDE-EPIC040-PR06: roster members finalized to canonical bytes and the reader
    # schema's digest sidecar (consumer tests plus real-root admission).
    "adapter/schemas/error_v1.schema.json": (
        "tests/adapter/test_jsonschema.py",
        "tests/config/test_production_admission.py",
    ),
    "schemas/reader.v1.schema.json": (
        "tests/reader_v1/test_schema.py",
        "tests/reader_v1/test_goldens.py",
        "tests/config/test_production_admission.py",
    ),
    "schemas/reader.v1.schema.json.sha256": ("tests/reader_v1/test_schema.py",),
    # HDE-EPIC040-PR06a: Reader v2 schema (45th release member), the goldens writer,
    # the release-pack companions and the app factories that mount the production Reader.
    "schemas/reader.v2.schema.json": (
        "tests/reader_v1/test_schema.py",
        "tests/reader_v1/test_goldens.py",
        "tests/config/test_production_admission.py",
    ),
    "schemas/reader.v2.schema.json.sha256": ("tests/reader_v1/test_schema.py",),
    "scripts/make_reader_v1_goldens.py": ("tests/reader_v1/test_goldens.py",),
    "scripts/make_release_pack.sh": ("tests/reader_v1/test_release_pack.py",),
    "adapter/factory.py": (
        "tests/http/test_reader_post_v1.py",
        "tests/http/test_reader_post_v2.py",
        "tests/http/test_endpoint_catalog.py",
        "tests/evidence/test_hdapi_v2_contract_inventory.py",
        # HDE-EPIC044 WU-PR-08: the allow-list, the central no-store step, process
        # logging and redaction, and the real Gunicorn start of the production factory.
        "tests/adapter/test_env_allow_list.py",
        "tests/http/test_production_no_store_matrix.py",
        "tests/compliance/test_production_log_redaction.py",
        "tests/ops/test_production_start_posture.py",
        # HDE-EPIC044 WU-PR-09: the probes, readiness initialization and the stopping state.
        "tests/http/test_production_probes.py",
        "tests/ops/test_production_probe_shutdown.py",
        # HDE-EPIC044 WU-PR-12: the request line's labels and the rails state it reads.
        "tests/compliance/test_production_request_line_labels.py",
    ),
    # HDE-EPIC044 WU-PR-09: the probe module, its server hooks and the two v2 body schemas.
    "adapter/probes.py": (
        "tests/http/test_production_probes.py",
        "tests/ops/test_production_probe_shutdown.py",
        "tests/tools/test_probe_artifacts.py",
        "tests/http/test_endpoint_catalog.py",
    ),
    "adapter/probe_hooks.py": ("tests/ops/test_production_probe_shutdown.py",),
    "adapter/schemas/healthz_v2.schema.json": (
        "tests/http/test_production_probes.py",
        "tests/tools/test_probe_artifacts.py",
    ),
    "adapter/schemas/readyz_v2.schema.json": (
        "tests/http/test_production_probes.py",
        "tests/tools/test_probe_artifacts.py",
    ),
    # HDE-EPIC044 WU-PR-08: the environment allow-list (adapter/env_guard.py), its
    # tracked key table, and the process logging and boundary redaction.
    "adapter/env_guard.py": (
        "tests/adapter/test_env_guard_forbidden_matrix.py",
        "tests/adapter/test_env_guard_import.py",
        "tests/adapter/test_env_guard_import_purity.py",
        "tests/adapter/test_env_guard_prod_variants.py",
        "tests/adapter/test_env_guard_silence_and_idempotence.py",
        "tests/adapter/test_env_allow_list.py",
        "tests/adapter/test_env_read_scan.py",
    ),
    "config/env_key_table_v1.json": (
        "tests/adapter/test_env_allow_list.py",
        "tests/adapter/test_env_read_scan.py",
    ),
    "adapter/logging_filter.py": (
        "tests/compliance/test_logging_filter_keys_only_and_redactions.py",
        "tests/compliance/test_log_shape_snapshot.py",
        "tests/compliance/test_production_log_redaction.py",
        # HDE-EPIC044 WU-PR-12: the production request line's bounded labels.
        "tests/compliance/test_production_request_line_labels.py",
        # HDE-CRD-0005 WU-PR-05: the process handler's streams, through the output
        # destination, and the probe lines that share the request line's path.
        "tests/compliance/test_production_request_line_stream.py",
        "tests/http/test_production_probes.py",
    ),
    "adapter/wsgi.py": (
        "tests/http/test_reader_post_v1.py",
        "tests/http/test_reader_post_v2.py",
        "tests/http/test_endpoint_catalog.py",
        "tests/adapter/test_compat_writer_transport.py",
        "tests/adapter/test_headers_and_determinism.py",
        "tests/evidence/test_hdapi_v2_contract_inventory.py",
    ),
    "schemas/epic_close_candidate_source.v1.json": (
        "tests/qa/test_generate_epic_close_pack.py",
    ),
    "schemas/close_candidate_source.v2.json": (
        "tests/qa/test_generate_epic_close_pack.py",
    ),
    "adapter/http_reader.py": _HTTP_READER_TEST_OWNERS,
    # HDE-EPIC040-PR04 application, identity and consumer loci.
    "engine/compat/compute.py": (
        "tests/compat/test_evaluate_pair_eligibility.py",
        "tests/compat/test_conjunction_no_user_boundary.py",
        "tests/compat/test_hde_epic037_v2_adapter_to_compat.py",
        _SCORE_DISTRIBUTION_OWNER_TEST,
        # HDE-EPIC043 WU-PR-04: the v2 proof family (HDE-DIST008.1).
        "tests/m10_v2/test_family_surface.py",
        # HDE-EPIC043 WU-PR-09: the switch (HDE-CONJ010.4, HDE-CONJ010.5).
        "tests/m10_v2/test_switch.py",
        # HDE-CRD-0004 WU-PR-07 (S03): admission once per process, validation once per calculation.
        "tests/compat/test_compat_admission_once.py",
    ),
    # HDE-EPIC043 WU-PR-09: the sampler fallback removal (HDE-CONJ010.5).
    "engine/sampler/core.py": (
        "tests/unit/test_sampler_core.py",
        "tests/adapter/test_dev_sampler_http.py",
    ),
    "engine/bodygraph/resolver.py": (
        "tests/bodygraph/test_resolve_compat_chart.py",
        "tests/cli/test_bg_resolve.py",
        "tests/bodygraph/test_bg_resolve_v2_mapped_cache.py",
        "tests/bodygraph/test_resolver_vendor.py",
        "tests/bodygraph/test_bg_resolve_route_policy.py",
        # HDE-CRD-0006 WU-PR-10 (S20): the failure codes shared with the web service.
        "tests/tools/test_failure_code_proof.py",
    ),
    "engine/bodygraph/projection.py": (
        "tests/bodygraph/test_projection_gate_ingress.py",
        "tests/bodygraph/test_resolve_compat_chart.py",
        "tests/bodygraph/test_projection.py",
    ),
    "engine/bodygraph/v2_adapter.py": (
        "tests/compat/test_hde_epic037_v2_adapter_to_compat.py",
        "tests/bodygraph/test_resolve_compat_chart.py",
        "tests/bodygraph/test_v2_adapter.py",
    ),
    "engine/bodygraph/mapped_cache.py": (
        "tests/bodygraph/test_bg_resolve_v2_mapped_cache.py",
        "tests/bodygraph/test_resolve_compat_chart.py",
        "tests/bodygraph/test_v2_mapped_cache.py",
        # HDE-CRD-0006 WU-PR-10 (S20): the failure codes shared with the web service.
        "tests/tools/test_failure_code_proof.py",
    ),
    "engine/bodygraph/ingest.py": (
        "tests/bodygraph/test_ingest.py",
        "tests/compat/test_conjunction_no_user_boundary.py",
    ),
    "engine/runtime/public.py": (
        "tests/runtime/test_identity.py",
        "tests/http/test_reader_post_v1.py",
        "tests/http/test_reader_post_v2.py",
        # HDE-EPIC043 WU-PR-04: the v2 proof family (HDE-DIST008.1).
        "tests/m10_v2/test_family_surface.py",
    ),
    # HDE-CRD-0004 WU-PR-08 (S09): the runtime identity read from the release manifest.
    "engine/runtime/identity.py": (
        "tests/runtime/test_identity.py",
        "tests/transport/test_internal_version_contract.py",
        "tests/evidence/test_identity_provenance.py",
        _INTERNAL_VERSION_TOOL_TEST,
    ),
    "engine/emit_public.py": ("tests/runtime/test_emit_public_legacy_helper.py",),
    "engine/config/__init__.py": (
        "tests/config/test_typed_bundles.py",
        "tests/cli/test_cli_install_help.py",
    ),
    # HDE-CRD-0006 WU-PR-05: keeps the help and usage texts free of colour codes.
    "engine/cli/__init__.py": (
        "tests/cli/test_cli_plain_text_on_a_terminal.py",
        "tests/cli/test_cli_usage_and_errors.py",
        "tests/cli/test_cli_install_help.py",
    ),
    "engine/cli/main.py": (
        "tests/cli/test_showcompat_sources.py",
        "tests/cli/test_showcompat_parity_and_identity.py",
        "tests/cli/test_cli_file_inputs.py",
        "tests/cli/test_cli_usage_and_errors.py",
        "tests/cli/test_cli_canonical_bytes.py",
        "tests/qa/test_cli_admin_dumps.py",
        "tests/qa/test_cli_admin_parity.py",
        # HDE-EPIC043 WU-PR-04: the v2 proof family (HDE-DIST008.1).
        "tests/m10_v2/test_family_surface.py",
        # HDE-EPIC043 WU-PR-09: the switch (HDE-CONJ010.4, HDE-CONJ010.5).
        "tests/m10_v2/test_switch.py",
        # HDE-CRD-0006 WU-PR-10 (S20): the failure codes shared with the web service.
        "tests/cli/test_errors_parity.py",
        "tests/tools/test_failure_code_proof.py",
    ),
    "engine/http/compat_handler.py": (
        "tests/http/test_compat_endpoint_contract.py",
        "tests/adapter/test_compat_http_dev.py",
        "tests/adapter/test_compat_http_parity.py",
        "tests/adapter/test_compat_writer_transport.py",
        # HDE-EPIC043 WU-PR-04: the v2 proof family (HDE-DIST008.1).
        "tests/m10_v2/test_family_surface.py",
        # HDE-EPIC043 WU-PR-09: the switch (HDE-CONJ010.4, HDE-CONJ010.5).
        "tests/m10_v2/test_switch.py",
        # HDE-CRD-0006 WU-PR-10 (S20): the failure codes shared with the web service.
        "tests/tools/test_failure_code_proof.py",
    ),
    "presenter/reader_v1/emitter.py": (
        "tests/reader_v1/test_goldens.py",
        "tests/reader_v1/test_schema.py",
        "tests/reader_v1/test_emitter.py",
        "tests/runtime/test_identity.py",
    ),
    "engine/compat/error_tokens.py": (
        "tests/cli/test_errors_parity.py",
        "tests/http/test_reader_post_v1.py",
        # HDE-EPIC043 WU-PR-04: the v2 proof family (HDE-DIST008.1).
        "tests/m10_v2/test_family_surface.py",
        # HDE-CRD-0006 WU-PR-10 (S20): the failure codes shared with the web service.
        "tests/tools/test_failure_code_proof.py",
    ),
    "engine/__init__.py": ("tests/runtime/test_identity.py",),
    "engine/constants.py": ("tests/mech/test_constants.py",),
    "engine/bodygraph/vendor_client.py": (
        "tests/bodygraph/test_vendor_client.py",
        "tests/bodygraph/test_bg_resolve_route_policy.py",
    ),
    # HDE-CRD-0002 WU-PR-04 (S14): the production vendor-override audit module.
    "engine/bodygraph/vendor_audit.py": ("tests/bodygraph/test_vendor_prod_override.py",),
    # HDE-CRD-0003 WU-PR-06 (S06 X-03): the two exact-value rails readers.
    "engine/providers/vendor_http.py": ("tests/provider/test_vendor_call_rails_and_config.py",),
    # HDE-EPIC044 WU-PR-06 (HDE-COAG003.2): the HDAPI client's 429 mapping test, which
    # the release pre-flight also runs by name on every candidate.
    "engine/providers/vendor_http_hdapi.py": ("tests/provider/test_hdapi_error_mapping.py",),
    "scripts/bodygraph/run_refresh_worker.py": ("tests/provider/test_vendor_call_rails_and_config.py",),
    "scripts/cut_release_manifest.py": ("tests/scripts/test_cut_release_manifest.py",),
    "scripts/dev_start_reader.sh": ("tests/scripts/test_dev_start_reader.py",),
    "scripts/emit_env_guard_artifact.py": (
        "tests/artifacts/test_env_guard_artifact_bytes.py",
    ),
    "scripts/ensure_env.py": ("tests/invariance/test_determinism_env_helper.py",),
    # HDE-CRD-0002 WU-PR-05 (S19-F06): the S9 ingest runner passes its own log paths.
    "scripts/ingest/run_vendor_ingest.py": ("tests/bodygraph/test_ingest.py",),
    # HDE-EPIC043 WU-PR-07: the release runbook names the guard, so a guard
    # change re-checks the runbooks' commands too.
    "scripts/m10_cutover_guard.py": (
        "tests/scripts/test_m10_cutover_guard.py",
        "tests/ops/test_runbook_commands.py",
    ),
    # HDE-EPIC043 WU-PR-06: the release runbook names the harness, so a harness
    # change re-checks the runbooks' commands too.
    "scripts/ops/post_deploy_smoke.py": (
        "tests/ops/test_post_deploy_smoke.py",
        "tests/ops/test_runbook_commands.py",
    ),
    "scripts/probe_internal_version.py": (
        "tests/transport/test_internal_version_contract.py",
    ),
    # HDE-CRD-0006 WU-PR-07: the command that refreshes the two recorded values after a cut (S09), and the
    # recompute tool, whose test the deleted wrapper had registered (S15).
    "scripts/refresh_cut_identities.py": (_CUT_REFRESH_TEST,),
    "scripts/release_id_recompute.py": ("tests/scripts/test_release_id_recompute.py",),
    # HDE-EPIC041 WU-PR-01 (HDE-SEPA006.1): the pure Engine chart interface and
    # its Adapter-owned orchestration entry.
    "engine/charts/pure.py": (
        "tests/charts/test_chart_pure_purity.py",
        "tests/charts/test_chart_pure_interface.py",
        "tests/adapter/test_chart_orchestration.py",
    ),
    "adapter/chart_orchestration.py": ("tests/adapter/test_chart_orchestration.py",),
    # HDE-EPIC041 WU-PR-02 (HDE-SEPA006.2): engine/charts/loader.py is removed;
    # the import guard owns its path, so restoring the module fails that guard.
    "engine/charts/loader.py": ("tests/charts/test_chart_loader_import_guard.py",),
    "scripts/make_compat_determinism_artifacts.py": (
        "tests/scripts/test_make_compat_determinism_artifacts.py",
    ),
    # HDE-EPIC043 WU-PR-01 (HDE-CONJ010.1): the Magic10 v2 kernel package and its owner tests.
    "engine/magic10_v2/__init__.py": (
        "tests/m10_v2/test_kernel_channel_states.py",
        "tests/m10_v2/test_kernel_mechanics.py",
        "tests/m10_v2/test_kernel_refusals.py",
        "tests/m10_v2/test_kernel_static_guards.py",
        "tests/m10_v2/test_v2_unreachable_from_production.py",
        # HDE-EPIC043 WU-PR-04: the v2 proof family (HDE-DIST008.1).
        "tests/m10_v2/test_proof_family_index.py",
    ),
    "engine/magic10_v2/kernel.py": (
        "tests/m10_v2/test_kernel_channel_states.py",
        "tests/m10_v2/test_kernel_mechanics.py",
        "tests/m10_v2/test_kernel_refusals.py",
        "tests/m10_v2/test_kernel_static_guards.py",
        "tests/m10_v2/test_v2_unreachable_from_production.py",
        # HDE-EPIC043 WU-PR-02: the signals and calculation tests consume the kernel.
        "tests/m10_v2/test_signals.py",
        "tests/m10_v2/test_calculation_components.py",
        "tests/m10_v2/test_calculation_bands.py",
        "tests/m10_v2/test_calculation_result.py",
        "tests/m10_v2/test_signals_calculation_refusals.py",
        # HDE-EPIC043 WU-PR-04: the v2 proof family (HDE-DIST008.1).
        "tests/m10_v2/test_family_kernel.py",
    ),
    # HDE-EPIC043 WU-PR-02 (HDE-CONJ010.2): the Magic10 v2 signal producers and their owner tests.
    "engine/magic10_v2/signals.py": (
        "tests/m10_v2/test_signals.py",
        "tests/m10_v2/test_calculation_components.py",
        "tests/m10_v2/test_calculation_bands.py",
        "tests/m10_v2/test_calculation_result.py",
        "tests/m10_v2/test_signals_calculation_refusals.py",
        "tests/m10_v2/test_signals_calculation_static_guards.py",
        "tests/m10_v2/test_kernel_static_guards.py",
        "tests/m10_v2/test_v2_unreachable_from_production.py",
        # HDE-EPIC043 WU-PR-04: the v2 proof family (HDE-DIST008.1).
        "tests/m10_v2/test_family_signals_calculation.py",
    ),
    # HDE-EPIC043 WU-PR-02 (HDE-CONJ010.3): the Magic10 v2 calculation and its owner tests.
    "engine/magic10_v2/calculation.py": (
        "tests/m10_v2/test_calculation_components.py",
        "tests/m10_v2/test_calculation_bands.py",
        "tests/m10_v2/test_calculation_result.py",
        "tests/m10_v2/test_signals_calculation_refusals.py",
        "tests/m10_v2/test_signals_calculation_static_guards.py",
        "tests/m10_v2/test_kernel_static_guards.py",
        "tests/m10_v2/test_v2_unreachable_from_production.py",
        # HDE-EPIC043 WU-PR-03: the dormant integration layer's tests consume the calculation.
        "tests/m10_v2/test_compat_result.py",
        "tests/m10_v2/test_compat_reader_projection.py",
        "tests/m10_v2/test_compat_refusals.py",
        # HDE-EPIC043 WU-PR-04: the v2 proof family (HDE-DIST008.1).
        "tests/m10_v2/test_family_signals_calculation.py",
        "tests/m10_v2/test_family_identity_and_reader.py",
        "tests/m10_v2/test_family_goldens.py",
        # HDE-CRD-0004 WU-PR-07 (S03): admission once per process, validation once per calculation.
        "tests/compat/test_compat_admission_once.py",
    ),
    # HDE-EPIC043 WU-PR-03 (HDE-CONJ010.4): the Magic10 v2 dormant integration layer and its owner tests.
    "engine/magic10_v2/compat.py": (
        "tests/m10_v2/test_compat_result.py",
        "tests/m10_v2/test_compat_reader_projection.py",
        "tests/m10_v2/test_compat_refusals.py",
        "tests/m10_v2/test_compat_static_guards.py",
        "tests/m10_v2/test_no_legacy_scorers.py",
        "tests/m10_v2/test_kernel_static_guards.py",
        "tests/m10_v2/test_v2_unreachable_from_production.py",
        # HDE-EPIC043 WU-PR-04: the v2 proof family (HDE-DIST008.1).
        "tests/m10_v2/test_family_identity_and_reader.py",
        # HDE-CRD-0004 WU-PR-07 (S03): admission once per process, validation once per calculation.
        "tests/compat/test_compat_admission_once.py",
    ),
    # HDE-EPIC043 WU-PR-03 (HDE-CONJ010.5): the removed Type-only scorers and the legacy script that
    # imported one; their absence and the production no-import proof are owned by the no-legacy test.
    "engine/compat/ts_v0.py": ("tests/m10_v2/test_no_legacy_scorers.py",),
    "engine/compat/type_strategy_v0.py": ("tests/m10_v2/test_no_legacy_scorers.py",),
    "scripts/hdctl.clean.py": ("tests/m10_v2/test_no_legacy_scorers.py",),
    # HDE-CRD-0004 WU-PR-05 (S02): the two retired v1 threshold modules, deleted because both failed at
    # import; the cutover guard's owner test asserts them absent.
    "engine/compat/thresholds.py": ("tests/scripts/test_m10_cutover_guard.py",),
    "engine/magic10/thresholds.py": ("tests/scripts/test_m10_cutover_guard.py",),
    # HDE-EPIC044 WU-PR-10 (HDE-COAG001.1): two removed start declarations; the single start
    # definition test asserts them absent.
    "adapter/gunicorn.conf.py": ("tests/tools/test_start_command_capture.py",),
    "scripts/start_web.sh": ("tests/tools/test_start_command_capture.py",),
    # HDE-CRD-0005 WU-PR-03 (S07, S08): Markdown notes saved under a .py name, and the presets loader
    # that failed at import (Product Owner decision P-2: delete). Each owner test asserts its path absent.
    "scripts/scratch.py": ("tests/m10_v2/test_switch.py",),
    "engine/presets/loader.py": ("tests/presets/test_presets_loader_removed.py",),
}
_PRODUCT_TEST_OWNER_PREFIXES = (
    ("catalog/narratives/", _NARRATIVE_TEST_OWNERS),
    ("engine/narratives/", _NARRATIVE_TEST_OWNERS),
    ("engine/db/", ("tests/db",)),
    ("engine/order/", ("tests/order", "tests/mech/test_order_properties.py")),
    ("engine/serializer/", ("tests/cli/test_serializer_guards.py",)),
    ("migrations/", ("tests/db",)),
    ("sql/", ("tests/db",)),
    (
        "schemas/hde_release_attestation",
        (
            "tests/evidence/test_release_attestation.py",
            "tests/evidence/test_release_manifest_content_binding.py",
            _ATTESTATION_CONTRACT_TEST,
        ),
    ),
    ("schemas/architecture", ("tests/evidence/test_architecture_snapshot.py",)),
    (
        "schemas/hde_epic038_direct_db_selection",
        ("tests/evidence/test_hde_epic038_direct_db_selection.py",),
    ),
)
# HDE-CRD-0004 WU-PR-06 (S04): the six failing QA and validation tools, deleted and recorded in
# tests/retired_tests.md (Q-02). Each deleted path selects the pr-12 owner test, which asserts it
# absent and unbound. Tools 3 to 6 keep the lanes their paths had; tools 1 and 2 had none and take
# the evidence lane, whose checks hold their registered outputs as frozen history.
_RETIRED_TOOL_OWNER_TEST = "tests/evidence/test_hde_epic043_v2_integration_evidence.py"
_RETIRED_TOOL_PATH_LANES = {
    "tools/presenter/generate_presenter_artifacts.py": frozenset({"evidence"}),
    "tools/cli/generate_showcompat_parity_artifacts.py": frozenset({"evidence"}),
    "tools/evidence/run_showcompat_artifacts.py": frozenset({"evidence"}),
    "scripts/cli/canonical_harness.py": frozenset({"compat", "product", "release"}),
    "scripts/validate/public_bytes_check.py": frozenset({"product", "release"}),
    "scripts/validate/sidecar_check.py": frozenset({"product", "release"}),
}
_EVIDENCE_GENERATOR_TEST_OWNERS = {
    "tools/evidence/generate_engine_core_evidence.py": (
        "tests/evidence/test_engine_core_evidence.py",
    ),
    # HDE-EPIC043 WU-PR-09: frozen history; the owner test pins the frozen bytes.
    "tools/evidence/generate_epic030_pr04_band_thresholds_evidence.py": (
        "tests/evidence/test_epic030_pr04_band_thresholds_evidence.py",
    ),
    "tools/evidence/generate_arrays_as_sets_report.py": (
        "tests/compare/test_arrays_as_sets.py",
    ),
    "tools/evidence/generate_architecture_snapshot.py": (
        "tests/evidence/test_architecture_snapshot.py",
    ),
    # HDE-CRD-0006 WU-PR-06 (S07).
    "tools/evidence/generate_evidence_index_snapshot.py": (
        "tests/evidence/test_evidence_index_snapshot.py",
    ),
    "tools/evidence/generate_hde_epic037_v2_adapter.py": (
        "tests/evidence/test_hde_epic037_v2_adapter.py",
    ),
    "tools/evidence/generate_narrative_registry_diff.py": (
        *_NARRATIVE_TEST_OWNERS,
        # HDE-CRD-0003 S17: its PF18 pin is checked against the PF tool inputs.
        "tests/tools/test_pf_tool_inputs.py",
        "tests/tools/test_pf_document_reader_guard.py",
        # HDE-CRD-0005 WU-PR-11 (S02): the bank copy's owner test runs this generator's parse and
        # export over the copy, so it is one of the generator's owners and full validation reaches it.
        "tests/evidence/test_hde_crd_0005_narrative_bank_copy.py",
        # HDE-CRD-0005 WU-PR-12 (S02): the owner tests of its current-evidence mode, which
        # writes audit/gates/narratives/hde-crd-0005/; full validation reaches them.
        "tests/evidence/test_hde_crd_0005_current_narrative_evidence.py",
    ),
    # HDE-EPIC040-PR04: generators exercised through pytest and the F01 overlay gates.
    "tools/evidence/generate_open_rails_abba_proof.py": (
        "tests/evidence/test_open_rails_abba_proof.py",
        _CUT_REFRESH_TEST,
    ),
    "tools/evidence/generate_hde_epic037_v2_to_compat.py": (
        "tests/compat/test_hde_epic037_v2_adapter_to_compat.py",
    ),
    "tools/evidence/generate_epic030_pr05_category_framework_evidence.py": (
        "tests/evidence/test_epic030_pr05_category_framework_evidence.py",
    ),
    "tools/evidence/generate_determinism_gate_proofs.py": (
        "tests/evidence/test_determinism_gate_proofs.py",
    ),
    "tools/evidence/generate_bodygraph_policy_proofs.py": (
        "tests/evidence/test_bodygraph_policy_proofs.py",
        "tests/evidence/test_refresh_policy_snapshot.py",
    ),
    "tools/evidence/generate_conjunction_writer_evidence.py": (
        "tests/evidence/test_dev_conjunction_identity.py",
    ),
    "tools/evidence/generate_a7_transport_proofs.py": (
        "tests/transport/test_a7_transport_proofs.py",
    ),
    "tools/evidence/generate_hdapi_v2_contract_inventory.py": (
        "tests/evidence/test_hdapi_v2_contract_inventory.py",
    ),
    # HDE-CRD-0002 WU-PR-04 (ID-8): its production scenario passes the override gate.
    "tools/evidence/generate_v2_mapped_cache_evidence.py": (
        "tests/evidence/test_v2_mapped_cache_evidence.py",
    ),
    # HDE-EPIC042 WU-PR-01: real-path tuning-run identity proof (HDE-DISS005.3).
    "tools/evidence/generate_hde_epic042_tuning_identity_hash.py": (
        "tests/evidence/test_hde_epic042_tuning_identity_hash.py",
    ),
    # HDE-EPIC042 WU-PR-04: Separation v2 contract evidence (HDE-SEPA007.5).
    "tools/evidence/generate_hde_epic042_v2_contract_evidence.py": (
        "tests/evidence/test_hde_epic042_v2_contract_evidence.py",
    ),
    # HDE-CRD-0004 WU-PR-08 (S09): identity provenance against the release manifest.
    "tools/evidence/generate_identity_provenance.py": (
        "tests/evidence/test_identity_provenance.py",
    ),
    # HDE-EPIC043 WU-PR-10: the Magic-10 v2 cut record (HDE-DIST008.2).
    "tools/evidence/generate_hde_epic043_cut_record.py": (
        "tests/evidence/test_hde_epic043_cut_record.py",
    ),
    # HDE-EPIC043 WU-PR-11: the Magic-10 v2 typed-bundle evidence (HDE-SEPA008.3).
    "tools/evidence/generate_hde_epic043_v2_bundle_evidence.py": (
        "tests/evidence/test_hde_epic043_v2_bundle_evidence.py",
    ),
    # HDE-EPIC043 WU-PR-12: the Magic-10 v2 integration goldens and parity evidence (HDE-CONJ010.6).
    "tools/evidence/generate_hde_epic043_v2_integration_evidence.py": (
        "tests/evidence/test_hde_epic043_v2_integration_evidence.py",
    ),
    # HDE-EPIC043 WU-PR-13: the Magic-10 v2 proof family record on the candidate (HDE-DIST008.1).
    "tools/evidence/generate_hde_epic043_v2_proof_family_record.py": (
        "tests/evidence/test_hde_epic043_v2_proof_family_record.py",
    ),
    # HDE-EPIC043 WU-PR-14: the FERM009 observation report (HDE-FERM009).
    "tools/evidence/generate_hde_epic043_ferm009_observation_report.py": (
        "tests/evidence/test_hde_epic043_ferm009_observation_report.py",
    ),
}
# HDE-CRD-0004 WU-PR-02 (S06; ADR-01 D-2; IF-6): a governed evidence record is a
# Human Index primary carrying a "tested_inputs.count:" line. Its bound inputs are
# parsed from its own "input.<path>.sha256:" and "tested_input.N: <path> <sha256>"
# lines, and its writer is the evidence generator whose module-level OUT_REL names it.
_EVIDENCE_RECORD_COUNT_PREFIX = b"tested_inputs.count: "
_EVIDENCE_RECORD_COUNT_LINE = re.compile(r"tested_inputs\.count: (?P<count>0|[1-9][0-9]*)")
_EVIDENCE_RECORD_INPUT_LINE = re.compile(r"input\.(?P<path>.+)\.sha256: [0-9a-f]{64}")
_EVIDENCE_RECORD_TESTED_INPUT_LINE = re.compile(
    r"tested_input\.[1-9][0-9]*: (?P<path>\S+) [0-9a-f]{64}"
)
# HDE-CRD-0004 WU-REM-01 (S06; Plan IF-6 as overlaid, PF10 2.18 R-1): a governed
# evidence record may instead be a JSON primary whose top-level object has a
# "source_sha256" member: a non-empty object mapping repository paths to lowercase
# 64-hex SHA-256, whose keys are the record's bound inputs. A JSON file without a
# top-level member is not a record; a nested member never makes one.
_EVIDENCE_RECORD_JSON_MEMBER = "source_sha256"
_EVIDENCE_RECORD_JSON_TOKEN = b'"source_sha256"'
_EVIDENCE_RECORD_SHA256 = re.compile(r"[0-9a-f]{64}")
_EVIDENCE_WRITER_DIRECTORY = "tools/evidence"
_EVIDENCE_WRITER_GLOB = "generate_*.py"
_EVIDENCE_HELPER_OWNERSHIP_TEST = (
    "tests/evidence/test_evidence_tool_ownership.py"
)
_EVIDENCE_HELPER_TEST_OWNERS = {
    "tools/evidence/build_release_attestation.py": (
        "tests/evidence/test_release_attestation.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
        _ATTESTATION_CONTRACT_TEST,
    ),
    "tools/evidence/check_d23_evidence_index_snapshot_contract.py": (
        "tests/evidence/test_d23_evidence_index_snapshot_contract.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/check_epic024_acceptance_map_viability.py": (
        "tests/evidence/test_epic024_acceptance_map_viability.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/check_epic024_evidence_path_binding_validation.py": (
        "tests/evidence/test_epic024_evidence_path_binding_validation.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/check_lf_endings.py": (
        "tests/evidence/test_evidence_index_missing_state.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    # HDE-CRD-0005 WU-PR-08 (S01; Plan IF-7): the narrative standard's build-time check.
    "tools/evidence/check_narrative_standard.py": (
        "tests/evidence/test_check_narrative_standard.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
        # HDE-CRD-0005 WU-PR-06 (F-1): WU-PR-09's examples test runs the check over the keyed
        # examples, so it is one of the check's owners, and full validation reaches it.
        "tests/evidence/test_hde_crd_0005_narrative_examples.py",
    ),
    "tools/evidence/check_po_006_token_registry_validity.py": (
        "tests/evidence/test_po_006_token_registry_validity.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/epic020_bundle.py": (
        "tests/tools/test_epic020_bundle_tool.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/hdapi_v2_boundary_analyzer.py": (
        "tests/evidence/test_hdapi_v2_contract_inventory.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/hde_epic038_ops03.py": (
        "tests/ops/test_hde_epic038_ops03.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/orientation_demo.py": (
        "tests/evidence/test_orientation_demo.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/refresh_epic024_step_logs_manifest.py": (
        "tests/evidence/test_refresh_epic024_step_logs_manifest.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/refresh_step_logs_manifest.py": (
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/regenerate_identity_closure.py": (
        "tests/evidence/test_release_manifest_content_binding.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
        "tests/evidence/test_internal_version_manifest_captures.py",
        "tests/evidence/test_aux_preview_identity_parity.py",
        _INTERNAL_VERSION_TOOL_TEST,
    ),
    "tools/evidence/retained_evidence_safety.py": (
        "tests/evidence/test_retained_evidence_safety.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/run_canonical_json_gate.py": (
        "tests/evidence/test_canonical_json_gate_check_outputs.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    # HDE-EPIC044 WU-PR-06 (HDE-COAG003.2): the release pre-flight; the second owner
    # runs the real pipeline and class files on injected-defect copies.
    "tools/evidence/run_release_preflight.py": (
        "tests/evidence/test_release_preflight.py",
        "tests/evidence/test_release_preflight_defects.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/run_sanity_pipeline.py": (
        "tests/evidence/test_sanity_pipeline.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/run_sanity_pipeline_gate.py": (
        "tests/evidence/test_sanity_pipeline.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/strict_json_schema.py": (
        "tests/ops/test_hde_epic038_ops03.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
    "tools/evidence/update_evidence_index.py": (
        "tests/evidence/test_evidence_index_missing_state.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
        "tests/config/test_config_artifacts.py",
    ),
    "tools/evidence/validate_evidence_paths.py": (
        "tests/evidence/test_evidence_index_missing_state.py",
        _EVIDENCE_HELPER_OWNERSHIP_TEST,
    ),
}
_EVIDENCE_HELPERS_REQUIRING_OWNER = {
    # These helpers have no safe focused behavioral owner in the ordinary PR
    # environment. Changes fail closed until that ownership is established.
    "tools/evidence/run_cli_guardrail.py",
    "tools/evidence/run_env_pins_gate.py",
    "tools/evidence/run_sampler_evidence.py",
}
_QA_TEST_OWNERS = (
    "tests/qa/test_generic_qa_harness.py",
    "tests/qa/test_qa_harness_followup.py",
    "tests/qa/test_epic021_harness_entrypoint.py",
    "tests/qa/test_epic021_acceptance_alignment.py",
    "tests/qa/test_tooling_bootstrap.py",
    "tests/qa/test_viability_generator_wrappers.py",
    "tests/qa/test_epic029_requalification.py",
)
_QA_TOOL_OWNERSHIP_TEST = "tests/qa/test_qa_tool_ownership.py"
_QA_TOOL_TEST_OWNERS = {
    "tools/qa/__init__.py": (_QA_TOOL_OWNERSHIP_TEST,),
    "tools/qa/epic021_qa.py": (
        "tests/qa/test_epic021_harness_entrypoint.py",
        "tests/qa/test_epic021_acceptance_alignment.py",
        _QA_TOOL_OWNERSHIP_TEST,
    ),
    "tools/qa/examples/__init__.py": (_QA_TOOL_OWNERSHIP_TEST,),
    "tools/qa/examples/d13_refactored_example.py": (_QA_TOOL_OWNERSHIP_TEST,),
    "tools/qa/generate_epic027_close_pack.py": (
        "tests/qa/test_qa_harness_followup.py",
        "tests/qa/test_viability_generator_wrappers.py",
        _QA_TOOL_OWNERSHIP_TEST,
    ),
    "tools/qa/generate_epic028_acceptance_ledger.py": (
        "tests/qa/test_viability_generator_wrappers.py",
        _QA_TOOL_OWNERSHIP_TEST,
    ),
    "tools/qa/generate_epic028_close_pack.py": (
        "tests/qa/test_viability_generator_wrappers.py",
        _QA_TOOL_OWNERSHIP_TEST,
    ),
    "tools/qa/generate_epic029_close_pack.py": (
        "tests/qa/test_viability_generator_wrappers.py",
        "tests/qa/test_epic029_requalification.py",
        _QA_TOOL_OWNERSHIP_TEST,
    ),
    "tools/qa/generate_epic_close_pack.py": (
        "tests/qa/test_generate_epic_close_pack.py",
        _QA_TOOL_OWNERSHIP_TEST,
        "tests/tools/test_pf_document_reader_guard.py",
    ),
    "tools/qa/qa_harness.py": _QA_TEST_OWNERS
    + (_QA_TOOL_OWNERSHIP_TEST, "tests/tools/test_pf_document_reader_guard.py"),
    "tools/qa/refresh_epic024_step_logs_manifest.py": (
        _QA_TOOL_OWNERSHIP_TEST,
    ),
    "tools/qa/run_hde_epic024_harness.py": (
        "tests/qa/test_epic024_bootstrap_status.py",
        _QA_TOOL_OWNERSHIP_TEST,
    ),
    "tools/qa/step_log_header.py": (_QA_TOOL_OWNERSHIP_TEST,),
    "tools/qa/token_roster_validate.py": (
        "tests/qa/test_epic023_acceptance_alignment.py",
        _QA_TOOL_OWNERSHIP_TEST,
    ),
}
_QA_TOOLS_REQUIRING_OWNER = {
    # These source-writing administrative close-pack generators have no
    # continuing executable consumer or focused regression owner.  Changes
    # remain deliberately fail-closed until that ownership is established.
    "tools/qa/generate_epic025_close_pack.py",
    "tools/qa/generate_epic026_close_pack.py",
}
_CONFIG_WRITER_TEST_OWNERS = {
    "tools/generate_registry_report.py": (
        "tests/config/test_registry_report.py",
        "tests/config/test_registry_report_determinism.py",
        "tests/config/test_registry_report_indexing.py",
    ),
    "tools/config/artifacts.py": (
        "tests/config/test_config_artifacts.py",
        "tests/config/test_typed_bundles.py",
    ),
    "tools/config/generate_config_artifacts.py": (
        "tests/config/test_config_artifacts.py",
        "tests/config/test_typed_bundles.py",
    ),
    "tools/config/generate_bundles.py": (
        "tests/config/test_config_artifacts.py",
        "tests/config/test_typed_bundles.py",
    ),
    # HDE-EPIC043 WU-PR-11 (HDE-SEPA008.1): the two consumer schemas.
    "docs/schemas/config_bundle_be.json": (
        "tests/config/test_config_artifacts.py",
        "tests/config/test_typed_bundles.py",
        "tests/evidence/test_hde_epic043_v2_bundle_evidence.py",
    ),
    "docs/schemas/config_bundle_fe.json": (
        "tests/config/test_config_artifacts.py",
        "tests/config/test_typed_bundles.py",
        "tests/evidence/test_hde_epic043_v2_bundle_evidence.py",
    ),
}
# HDE-EPIC040-PR05: repository-owned BodyGraph tools (the PF12 "Gate
# persistence and resolution" class) resolve to exact behavioral owners or
# fail closed; the readiness tool reads through DBAccess and is a promoted
# release input.
_BODYGRAPH_TOOL_PREFIX = "tools/bodygraph/"
_BODYGRAPH_TOOL_LANES = frozenset({"db", "product", "release"})
_BODYGRAPH_TOOL_TEST_OWNERS = {
    "tools/bodygraph/check_magic10_gate_readiness.py": (
        "tests/bodygraph/test_check_magic10_gate_readiness.py",
    ),
}
# HDE-CRD-0002 WU-PR-06 (S20): the read-only pre-push and pre-plan check.  No
# workflow step runs the tool; its owner test is what CI runs on its change.
_CI_TOOL_PREFIX = "tools/ci/"
_CI_TOOL_LANES = frozenset({"product"})
_CI_TOOL_TEST_OWNERS = {
    "tools/ci/prepush_check.py": (
        "tests/tools/test_prepush_check.py",
        "tests/tools/test_pf_document_reader_guard.py",
    ),
    # HDE-EPIC044 WU-PR-02: the dependency lock, the SBOM and the release image tools.
    "tools/ci/release_image.py": ("tests/tools/test_release_image.py",),
    "tools/ci/requirements_lock.py": ("tests/tools/test_requirements_lock.py",),
    "tools/ci/sbom.py": ("tests/tools/test_sbom.py",),
    # HDE-EPIC044 WU-PR-05: the release bench workflow's driver.
    "tools/ci/release_bench.py": ("tests/tools/test_release_bench.py",),
    # HDE-EPIC044 WU-PR-10: the single start definition and its capture.
    "tools/ci/start_command_capture.py": ("tests/tools/test_start_command_capture.py",),
    # HDE-CRD-0006 WU-PR-11: the bytecode check the image workflow runs inside the image.
    "tools/ci/image_bytecode.py": ("tests/tools/test_image_bytecode.py",),
    # HDE-CRD-0006 WU-PR-09 (S05): the check for known flaws, and the file that names what is served.
    "tools/ci/known_flaws.py": ("tests/tools/test_known_flaws.py",),
    "tools/ci/served_releases.json": ("tests/tools/test_known_flaws.py",),
}
# HDE-CRD-0003 S16 (WU-PR-03): the score-distribution utility, its reference corpus and its
# frozen baseline. Not a release member and it writes nothing. Every file under the prefix,
# whatever its suffix, resolves to the owner test or fails closed; the stored-population
# mode reads through DBAccess, so the db lane's direct-DB contract check runs on a change.
_SCORE_DISTRIBUTION_TOOL_PREFIX = "tools/score_distribution/"
_SCORE_DISTRIBUTION_TOOL_LANES = frozenset({"db", "product"})
_SCORE_DISTRIBUTION_TOOL_TEST_OWNERS = {
    "tools/score_distribution/generate_observation_population.py": (_SCORE_DISTRIBUTION_OWNER_TEST,),
    "tools/score_distribution/observation_population_v1.json": (_SCORE_DISTRIBUTION_OWNER_TEST,),
    "tools/score_distribution/reference_baseline_v1.json": (_SCORE_DISTRIBUTION_OWNER_TEST, _CUT_REFRESH_TEST),
    "tools/score_distribution/reference_corpus_v1.json": (_SCORE_DISTRIBUTION_OWNER_TEST,),
    "tools/score_distribution/score_distribution.py": (_SCORE_DISTRIBUTION_OWNER_TEST, _CUT_REFRESH_TEST),
}
# HDE-EPIC044 WU-PR-03 (HDE-DIST004.1): the HDE Governance §6.1 bench harness, its fixture
# manifest and its pinned expected results. Not a release member and not on the production
# path. Every file under the prefix, whatever its suffix, resolves to its owner tests or fails
# closed: the two JSON files are harness inputs whose change must run their owners.
# HDE-EPIC044 WU-PR-04 (HDE-DIST004.2): the statistics, the comparator, the parity process and
# the interpreter-start guard of the CLI process it starts.
_BENCH_TOOL_PREFIX = "tools/bench/"
_BENCH_TOOL_LANES = frozenset({"product"})
_BENCH_HARNESS_TEST = "tests/tools/test_bench_harness.py"
_BENCH_COMPARE_TEST = "tests/tools/test_bench_compare.py"
_BENCH_PARITY_TEST = "tests/tools/test_bench_parity.py"
_RELEASE_RECORD_TEST = "tests/tools/test_release_record.py"
_RELEASE_DRIVER_TEST = "tests/tools/test_release_bench.py"
_RELEASE_SPEED_TEST = "tests/tools/test_release_speed.py"
_BENCH_TOOL_TEST_OWNERS = {
    "tools/bench/__init__.py": (_BENCH_HARNESS_TEST,),
    "tools/bench/__main__.py": (_BENCH_HARNESS_TEST, _BENCH_COMPARE_TEST, _RELEASE_RECORD_TEST, _RELEASE_DRIVER_TEST),
    "tools/bench/child.py": (_BENCH_HARNESS_TEST, _BENCH_PARITY_TEST),
    "tools/bench/release_record.py": (_BENCH_HARNESS_TEST, _RELEASE_RECORD_TEST, _RELEASE_DRIVER_TEST),
    "tools/bench/release_speed.py": (_BENCH_HARNESS_TEST, _RELEASE_SPEED_TEST, _RELEASE_RECORD_TEST),
    "tools/bench/compare.py": (_BENCH_COMPARE_TEST, _BENCH_HARNESS_TEST, _RELEASE_RECORD_TEST, "tests/tools/test_bench_slo_verify.py"),
    "tools/bench/corpus.py": ("tests/tools/test_bench_corpus.py", _BENCH_HARNESS_TEST),
    "tools/bench/expected.py": ("tests/tools/test_bench_expected.py", _BENCH_HARNESS_TEST),
    "tools/bench/expected_results.json": ("tests/tools/test_bench_expected.py", _BENCH_HARNESS_TEST),
    "tools/bench/fixture_manifest.json": ("tests/tools/test_bench_corpus.py", _BENCH_HARNESS_TEST),
    "tools/bench/governance_table.py": ("tests/tools/test_bench_governance_table.py", _BENCH_COMPARE_TEST, _BENCH_HARNESS_TEST, _RELEASE_SPEED_TEST),
    "tools/bench/guard.py": (_BENCH_HARNESS_TEST,),
    "tools/bench/harness.py": (_BENCH_HARNESS_TEST, _BENCH_PARITY_TEST, _RELEASE_RECORD_TEST, _RELEASE_DRIVER_TEST),
    "tools/bench/parity.py": (_BENCH_PARITY_TEST, _BENCH_HARNESS_TEST),
    "tools/bench/process_guard/sitecustomize.py": (_BENCH_PARITY_TEST, _BENCH_HARNESS_TEST),
    "tools/bench/report.py": ("tests/tools/test_bench_report.py", _BENCH_PARITY_TEST, _BENCH_HARNESS_TEST),
    # HDE-EPIC044 WU-PR-05: the slo_verify job's command and the vendor-open profile.
    "tools/bench/slo_verify.py": ("tests/tools/test_bench_slo_verify.py", _BENCH_HARNESS_TEST, _RELEASE_RECORD_TEST),
    "tools/bench/vendor_profile.py": ("tests/tools/test_bench_vendor_profile.py", _BENCH_HARNESS_TEST),
    "tools/bench/stats.py": ("tests/tools/test_bench_stats.py", _BENCH_COMPARE_TEST, _BENCH_HARNESS_TEST),
    "tools/bench/surfaces.py": (_BENCH_HARNESS_TEST, _BENCH_PARITY_TEST),
}
# HDE-CRD-0003 S17: the owner tests of the PF tool inputs. The prefix is a full-validation
# path, so these run with every full validation; registering them keeps them in it.
# HDE-EPIC044 WU-PR-07 (HDE-COAG001.4): the /internal/version evidence tool, the only
# writer of artifacts/ops/internal_version/ and the identity closure's internal_version
# step. Every file under the prefix, whatever its suffix, resolves to its owner tests or
# fails closed. The release lane is selected because the closure runs the tool.
_OPS_TOOL_PREFIX = "tools/ops/"
_OPS_TOOL_LANES = frozenset({"evidence", "release"})
_OPS_TOOL_TEST_OWNERS = {
    "tools/ops/internal_version_artifacts.py": (
        _INTERNAL_VERSION_TOOL_TEST,
        "tests/evidence/test_internal_version_manifest_captures.py",
    ),
    # HDE-EPIC044 WU-PR-08: the writer of the two production posture proofs.
    "tools/ops/production_posture_proofs.py": ("tests/tools/test_production_posture_proofs.py",),
    # HDE-EPIC044 WU-PR-09: the writer of the six probe artifacts.
    "tools/ops/probe_artifacts.py": ("tests/tools/test_probe_artifacts.py",),
    # HDE-EPIC044 WU-PR-10: the SIGTERM proof on the built image and its log.
    "tools/ops/image_shutdown_proof.py": ("tests/tools/test_image_shutdown_proof.py",),
}
_PF_TOOL_INPUT_TEST_OWNERS = {
    "tools/pf_tool_inputs/": (
        "tests/tools/test_pf_tool_inputs.py",
        "tests/tools/test_pf_document_reader_guard.py",
    ),
}
# HDE-CRD-0005 WU-PR-02 (S14): every changed path under docs/runbooks/, whatever its
# name or change status, selects the runbook test, which asserts the directory holds
# exactly the two runbooks and checks their commands. The lane makes CI set up Python.
_RUNBOOK_PREFIX = "docs/runbooks/"
_RUNBOOK_LANES = frozenset({"evidence"})
_RUNBOOK_TEST_OWNERS = ("tests/ops/test_runbook_commands.py",)
# HDE-CRD-0005 WU-PR-06 (S16; Plan IF-10, INV-7): a deleted path that the skips in
# changed_test_targets pass over (a path proof) registers here with the owner test that
# asserts it absent. Like the runbook owners it is resolved before those skips: the owner
# runs in its fixed lane when the path's lanes select that lane, and as a changed-test
# target otherwise; a missing owner fails classification.
# HDE-CRD-0006 WU-PR-07: any deleted path registers here in one row. While it is absent nothing else is
# asked of it; a path that comes back needs a live owner again, and its owner test fails.
_RETIRED_BENCH = {
    "tools/bench/declared_updates.json", "tools/bench/declared_updates.py",
    "tools/bench/cold_start_reader.py", "tools/bench/cold_start_record.py", "tests/tools/test_bench_cold_starts.py",
}
_RETIRED_PATH_TEST_OWNERS = {
    **{path: (_RELEASE_DRIVER_TEST, _RELEASE_RECORD_TEST, _BENCH_COMPARE_TEST) for path in _RETIRED_BENCH},
    "catalog/manifest.json.path_proof.txt": (
        "tests/evidence/test_evidence_index_missing_state.py",
    ),
    # HDE-CRD-0006 WU-PR-07 (S10, S15, S16).
    "adapter/schemas/version_v1.schema.json": ("tests/transport/test_internal_version_contract.py",),
    "scripts/release_id_tools.py": ("tests/scripts/test_release_id_recompute.py",),
    "artifacts/ops/internal_version/body_get.json.sha256": (
        "tests/evidence/test_internal_version_manifest_captures.py",
    ),
    # HDE-CRD-0006 WU-PR-08 (S14, S19).
    "engine/magic10/__init__.py": ("tests/scripts/test_m10_cutover_guard.py",),
    "engine/magic10/calculators.py": ("tests/scripts/test_m10_cutover_guard.py",),
    "engine/magic10/composite.py": ("tests/scripts/test_m10_cutover_guard.py",),
    "engine/magic10/signals.py": ("tests/scripts/test_m10_cutover_guard.py",),
    "engine/presets/validator.py": ("tests/presets/test_presets_loader_removed.py",),
    "tools/evidence/generate_hde_epic037_bg_resolve.py": ("tests/evidence/test_hde_epic037_v2_adapter.py",),
    "tools/evidence/generate_hde_epic037_field_sufficiency.py": ("tests/evidence/test_hde_epic037_v2_adapter.py",),
    "tools/evidence/generate_hde_epic037_parent_binding.py": ("tests/evidence/test_hde_epic037_v2_adapter.py",),
}
# Governed chart fixtures consumed by the dev GET /reader route and its tests.
_FIXTURE_LANE_PREFIXES = (
    ("fixtures/charts/", {"product", "compat", "release"}),
    ("goldens/reader/", {"product", "compat", "release"}),
)
_FIXTURE_TEST_OWNER_PREFIXES = (
    (
        "fixtures/charts/",
        (
            "tests/http/test_reader_a7_transport.py",
            "tests/http/test_reader_post_v1.py",
        ),
    ),
    (
        "goldens/reader/",
        (
            "tests/reader_v1/test_goldens.py",
            "tests/reader_v1/test_release_pack.py",
        ),
    ),
    # HDE-EPIC044 WU-PR-12 (HDE-COAG003.3): the declared alerts family, the seven alert files
    # and the dashboard definition, resolves to the test that validates them against HDE
    # Governance §6.2's text (INV-11). The prefix keeps its own lanes (evidence, release).
    (
        "artifacts/ops/alerts/",
        ("tests/ops/test_alert_definitions.py",),
    ),
)
_TEST_SUPPORT_OWNER_PATHS = {
    # HDE-EPIC044 WU-PR-08: the controlled environment for tests that build the
    # production factory in a deployed mode.
    "tests/support/deployed_env.py": (
        "tests/adapter/test_env_allow_list.py",
        "tests/http/test_production_no_store_matrix.py",
        "tests/compliance/test_production_log_redaction.py",
        "tests/ops/test_production_start_posture.py",
        "tests/ops/test_post_deploy_smoke.py",
        "tests/http/test_endpoint_catalog.py",
        "tests/http/test_compat_endpoint_contract.py",
        "tests/adapter/test_compat_http_dev.py",
        "tests/http/test_reader_post_v1.py",
        "tests/http/test_reader_post_v2.py",
        "tests/adapter/test_dev_sampler_http.py",
        "tests/ops/test_metrics_vocabulary.py",
    ),
    # HDE-EPIC040-PR04 shared support: complete-chart builders and the fixture
    # bundle/pack seams consumed by the converted consumer tests.
    "tests/support/pr04_fixtures.py": (
        "tests/compat/test_evaluate_pair_eligibility.py",
        "tests/compat/test_conjunction_no_user_boundary.py",
        "tests/compat/test_compat_public_ab_ba_identity.py",
        "tests/compat/test_compat_public_lf_bom.py",
        "tests/epic003/test_meta_invocation_ok.py",
        "tests/cli/test_showcompat_sources.py",
        "tests/cli/test_cli_file_inputs.py",
        "tests/cli/test_cli_canonical_bytes.py",
        "tests/cli/test_cli_usage_and_errors.py",
        "tests/qa/test_cli_admin_dumps.py",
        "tests/qa/test_cli_admin_parity.py",
        "tests/http/test_compat_endpoint_contract.py",
        "tests/http/test_reader_post_v1.py",
        "tests/http/test_reader_a7_transport.py",
        "tests/http/test_dev_conjunction_http.py",
        "tests/adapter/test_compat_http_dev.py",
        "tests/adapter/test_compat_http_parity.py",
        "tests/runtime/test_identity.py",
    ),
    "tests/config/helpers.py": (
        "tests/config/test_execution_coherence.py",
        "tests/config/test_registry_catalog_contract.py",
        "tests/config/test_alias_policy_enforcement.py",
        "tests/config/test_config_loader_unknown_ids_fail_closed.py",
        "tests/config/test_manifest_schema.py",
        "tests/config/test_production_admission.py",
        "tests/config/test_registry_report.py",
        "tests/config/test_registry_report_determinism.py",
        "tests/config/test_registry_report_indexing.py",
        "tests/config/test_config_artifacts.py",
        "tests/config/test_typed_bundles.py",
    ),
    # HDE-EPIC040-PR05: the PF01 §9.5 golden collection is consumed only by
    # the comparator tests in the config-tooling owner module.
    "tests/fixtures/magic10/v1/goldens.json": (
        "tests/config/test_config_artifacts.py",
    ),
    # HDE-EPIC043 WU-PR-04: the v2 goldens are consumed by the family's goldens test.
    # HDE-EPIC043 WU-PR-09: they are also the golden comparator's default input.
    # HDE-EPIC043 WU-PR-10: M10-G001 to M10-G008; the engine-core writer's G004 oracle and the
    # Reader v2 self-pair test read them too.
    "tests/fixtures/magic10/v2/goldens.json": (
        "tests/config/test_config_artifacts.py",
        "tests/evidence/test_engine_core_evidence.py",
        "tests/http/test_reader_post_v2.py",
        "tests/m10_v2/test_family_goldens.py",
    ),
    "tests/fixtures/magic10_v2/LABEL.txt": ("tests/config/test_magic10_v2_contracts.py",),
    "tests/fixtures/magic10_v2/magic10_mechanics_v2.fixture.json": ("tests/config/test_magic10_v2_contracts.py", "tests/config/test_magic10_v2_loader.py", "tests/evidence/test_hde_epic042_v2_contract_evidence.py"),
    "tests/fixtures/magic10_v2/thresholds_v2.fixture.json": ("tests/config/test_config_artifacts.py", "tests/config/test_magic10_v2_contracts.py", "tests/config/test_magic10_v2_loader.py", "tests/evidence/test_hde_epic042_v2_contract_evidence.py"),
    # HDE-EPIC043 WU-PR-01: the admitted v2 fixture bundle shared by the kernel tests.
    "tests/m10_v2/conftest.py": (
        "tests/m10_v2/test_kernel_channel_states.py",
        "tests/m10_v2/test_kernel_mechanics.py",
        "tests/m10_v2/test_kernel_refusals.py",
        "tests/m10_v2/test_kernel_static_guards.py",
        # HDE-EPIC043 WU-PR-02: the signals and calculation tests that use its fixtures.
        "tests/m10_v2/test_signals.py",
        "tests/m10_v2/test_calculation_components.py",
        "tests/m10_v2/test_calculation_bands.py",
        "tests/m10_v2/test_calculation_result.py",
        "tests/m10_v2/test_signals_calculation_refusals.py",
        # HDE-EPIC043 WU-PR-03: the dormant integration layer's tests that use its fixtures.
        "tests/m10_v2/test_compat_result.py",
        "tests/m10_v2/test_compat_reader_projection.py",
        "tests/m10_v2/test_compat_refusals.py",
        # HDE-EPIC043 WU-PR-04: the v2 proof family (HDE-DIST008.1).
        "tests/m10_v2/test_family_kernel.py",
        "tests/m10_v2/test_family_signals_calculation.py",
        "tests/m10_v2/test_family_identity_and_reader.py",
        "tests/m10_v2/test_family_goldens.py",
    ),
}
_SAFE_TEST_SUPPORT_PREFIXES = {
    "tests/db/": ("tests/db",),
    "tests/order/": ("tests/order",),
    "tests/qa/": _QA_TEST_OWNERS,
}
_FIXED_LANE_TEST_DIRECTORIES = {
    "tests/db": "db",
    "tests/order": "product",
}
_FIXED_LANE_TEST_PROVIDERS = {
    **{path: "compat" for path in (
        "tests/adapter/test_compat_http_dev.py",
        "tests/adapter/test_compat_http_parity.py",
        "tests/adapter/test_jsonschema.py",
        "tests/cli/test_cli_canonical_bytes.py",
        "tests/cli/test_cli_usage_and_errors.py",
        "tests/cli/test_errors_parity.py",
        "tests/cli/test_serializer_guards.py",
        "tests/cli/test_showcompat_parity_and_identity.py",
        "tests/http/test_compat_endpoint_contract.py",
        "tests/transport/test_internal_version_contract.py",
    )},
    **{path: "db" for path in (
        "tests/bodygraph/test_bg_resolve_v2_mapped_cache.py",
        "tests/bodygraph/test_hde_epic038_mapped_cache_smoke.py",
        "tests/bodygraph/test_ingest.py",
        "tests/ops/test_capture_rails_open_scope.py",
        "tests/ops/test_http_logging.py",
        "tests/unit/test_check_direct_db_contract.py",
    )},
    "tests/evidence/test_architecture_snapshot.py": "product",
    "tests/unit/test_check_agents_md_citations.py": "product",
    "tests/mech/test_order_properties.py": "product",
    "tests/evidence/test_rails_ci_workflow_integration.py": "rails",
    **{path: "evidence" for path in (
        "tests/evidence/test_evidence_index_missing_state.py",
        "tests/evidence/test_evidence_skeleton.py",
        "tests/evidence/test_machine_mirror_self_proof.py",
        "tests/evidence/test_orientation_demo.py",
        "tests/ops/test_evidence_index.py",
        "tests/qa/test_epic020_qa_docs.py",
    )},
    **{path: "qa" for path in _QA_TEST_OWNERS},
    **{path: "release" for path in (
        "tests/evidence/test_release_attestation.py",
        "tests/evidence/test_release_manifest_content_binding.py",
        "tests/evidence/test_sanity_pipeline.py",
        "tests/runtime/test_identity.py",
    )},
}
_UNKNOWN_SOURCE_SUFFIXES = {".py", ".sh", ".sql"}


@dataclass(frozen=True)
class Classification:
    flags: dict[str, bool]
    reason: str
    path_count: int
    test_targets: tuple[str, ...] = ()


def _full(reason: str, path_count: int) -> Classification:
    flags = {lane: True for lane in LANES}
    flags["needs_python"] = True
    return Classification(
        flags=flags,
        reason=reason,
        path_count=path_count,
        test_targets=_full_validation_test_targets(),
    )


def _empty_flags() -> dict[str, bool]:
    flags = {lane: False for lane in LANES}
    flags["needs_python"] = False
    return flags


def _normalized_path(raw: str) -> str:
    if not raw or "\x00" in raw or "\n" in raw or "\r" in raw:
        raise ValueError("changed path is empty or contains a control character")
    path = PurePosixPath(raw)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("changed path is not repository-relative")
    normalized = path.as_posix()
    if normalized in {"", "."}:
        raise ValueError("changed path is empty")
    return normalized


def _load_governed_primary_paths(repo_root: Path) -> frozenset[str]:
    """Load current Human Index paths for change-aware evidence selection.

    A governed primary can live under an otherwise documentation-only prefix.
    Reading the candidate's committed Human Index keeps that boundary durable
    without turning every ordinary document into evidence work.
    """
    index_path = repo_root / "docs/evidence/INDEX.json"
    if not index_path.exists():
        return frozenset()
    if index_path.is_symlink() or not index_path.is_file():
        raise ValueError("CI_GOVERNED_INDEX_INVALID")
    try:
        payload = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("CI_GOVERNED_INDEX_INVALID") from exc
    if not isinstance(payload, list):
        raise ValueError("CI_GOVERNED_INDEX_INVALID")

    paths: set[str] = set()
    for entry in payload:
        if not isinstance(entry, dict):
            raise ValueError("CI_GOVERNED_INDEX_INVALID")
        raw = entry.get("discovered_physical_path")
        if not isinstance(raw, str):
            raise ValueError("CI_GOVERNED_INDEX_INVALID")
        try:
            paths.add(_normalized_path(raw))
        except ValueError as exc:
            raise ValueError("CI_GOVERNED_INDEX_INVALID") from exc
    return frozenset(paths)


def _is_backup_record(path: str) -> bool:
    return path in _HISTORICAL_BACKUP_PATHS


def _fixed_lane_test_provider(target: str) -> str | None:
    provider = _FIXED_LANE_TEST_PROVIDERS.get(target)
    if provider is None:
        provider = next(
            (
                lane
                for directory, lane in _FIXED_LANE_TEST_DIRECTORIES.items()
                if target == directory or target.startswith(f"{directory}/")
            ),
            None,
        )
    return provider


def _fixed_lane_covers_test_target(source_path: str, target: str) -> bool:
    selected_lanes = _lanes_for_path(source_path)
    if selected_lanes is None:
        return False
    provider = _fixed_lane_test_provider(target)
    return provider in selected_lanes if provider is not None else False


def _registered_owner_test_paths() -> set[str]:
    paths = set(_FIXED_LANE_TEST_PROVIDERS) | set(
        _FULL_VALIDATION_SUPPLEMENTAL_TESTS
    )
    for targets in _PRODUCT_TEST_OWNER_PATHS.values():
        paths.update(targets)
    for _prefix, targets in _PRODUCT_TEST_OWNER_PREFIXES:
        paths.update(targets)
    for targets in _EVIDENCE_GENERATOR_TEST_OWNERS.values():
        paths.update(targets)
    for targets in _EVIDENCE_HELPER_TEST_OWNERS.values():
        paths.update(targets)
    for targets in _QA_TOOL_TEST_OWNERS.values():
        paths.update(targets)
    for targets in _CONFIG_WRITER_TEST_OWNERS.values():
        paths.update(targets)
    for targets in _BODYGRAPH_TOOL_TEST_OWNERS.values():
        paths.update(targets)
    for targets in _CI_TOOL_TEST_OWNERS.values():
        paths.update(targets)
    for targets in _SCORE_DISTRIBUTION_TOOL_TEST_OWNERS.values():
        paths.update(targets)
    for targets in _BENCH_TOOL_TEST_OWNERS.values():
        paths.update(targets)
    for targets in _OPS_TOOL_TEST_OWNERS.values():
        paths.update(targets)
    for targets in _PF_TOOL_INPUT_TEST_OWNERS.values():
        paths.update(targets)
    paths.update(_RUNBOOK_TEST_OWNERS)
    for targets in _RETIRED_PATH_TEST_OWNERS.values():
        paths.update(targets)
    for targets in _TEST_SUPPORT_OWNER_PATHS.values():
        paths.update(targets)
    for _prefix, targets in _FIXTURE_TEST_OWNER_PREFIXES:
        paths.update(targets)
    return paths


def _full_validation_test_targets() -> tuple[str, ...]:
    """Return every active registered owner not supplied by a fixed lane.

    The repository's configured pytest roots are intentionally narrower than
    the complete owner registry.  Full-validation inputs therefore run the
    explicit supplement plus every registered owner outside the fixed lanes,
    without rediscovering unsafe legacy tests or duplicating fixed providers.
    """
    return tuple(
        sorted(
            target
            for target in _registered_owner_test_paths()
            if target not in _FULL_VALIDATION_INACTIVE_TESTS
            and target not in _CLOSE_STAGE_TESTS
            and _fixed_lane_test_provider(target) is None
        )
    )


def _validated_owner_targets(
    repo_root: Path,
    source_path: str,
    targets: Iterable[str],
    *,
    error_code: str,
) -> tuple[str, ...]:
    validated: list[str] = []
    for target in targets:
        candidate = repo_root / target
        if not candidate.exists() or candidate.is_symlink():
            raise ValueError(f"{error_code}:{source_path}:{target}")
        if not _fixed_lane_covers_test_target(source_path, target):
            validated.append(target)
    return tuple(validated)


def _is_full_validation_path(path: str) -> bool:
    return path in _FULL_VALIDATION_PATHS or path.startswith(
        _FULL_VALIDATION_PREFIXES
    )


def _full_validation_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    if not _is_full_validation_path(path):
        return ()
    return _validated_owner_targets(
        repo_root,
        path,
        _full_validation_test_targets(),
        error_code="CI_FULL_VALIDATION_TEST_INVALID",
    )


def _close_stage_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    return _validated_owner_targets(
        repo_root,
        path,
        _CLOSE_STAGE_TEST_OWNERS.get(path, ()),
        error_code="CI_CLOSE_STAGE_TEST_INVALID",
    )


def _product_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    """Resolve a bounded behavioral owner or fail until one is registered.

    The repository contains legacy source surfaces whose broad test trees are
    not safe ordinary-PR fallbacks. Their changes intentionally fail with the
    exact unmapped path rather than claiming coverage from an unrelated lane.
    """
    if not path.startswith(_PRODUCT_PREFIXES):
        return ()
    if (
        path.endswith(".path_proof.txt")
        or path.endswith(".REMOVED.md")
        or _is_backup_record(path)
        or path.startswith("schemas/hde_epic038_ops03_")
    ):
        return ()
    targets = _PRODUCT_TEST_OWNER_PATHS.get(path)
    if targets is None:
        targets = next(
            (
                owner_targets
                for prefix, owner_targets in _PRODUCT_TEST_OWNER_PREFIXES
                if path.startswith(prefix)
            ),
            None,
        )
    if targets is None:
        raise ValueError(f"CI_PRODUCT_OWNER_TEST_MISSING:{path}")
    return _validated_owner_targets(
        repo_root,
        path,
        targets,
        error_code="CI_PRODUCT_OWNER_TEST_INVALID",
    )


def _fixture_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    """Resolve governed fixture families to the tests that consume them."""
    targets = next(
        (
            owner_targets
            for prefix, owner_targets in _FIXTURE_TEST_OWNER_PREFIXES
            if path.startswith(prefix)
        ),
        None,
    )
    if targets is None:
        return ()
    return _validated_owner_targets(
        repo_root,
        path,
        targets,
        error_code="CI_FIXTURE_OWNER_TEST_INVALID",
    )


def _evidence_generator_owner_targets(
    repo_root: Path,
    path: str,
    *,
    changed_paths: set[str] | None = None,
) -> tuple[str, ...]:
    rel = PurePosixPath(path)
    if (
        len(rel.parts) < 3
        or rel.parts[:2] != ("tools", "evidence")
        or rel.suffix.lower() != ".py"
        or not rel.name.lower().startswith("generate_")
    ):
        return ()
    targets = _EVIDENCE_GENERATOR_TEST_OWNERS.get(path)
    if targets is not None:
        return _validated_owner_targets(
            repo_root,
            path,
            targets,
            error_code="CI_EVIDENCE_OWNER_TEST_INVALID",
        )
    if not (repo_root / path).exists() and changed_paths is not None:
        conventional_owner = (
            f"tests/evidence/test_{rel.stem.removeprefix('generate_')}.py"
        )
        if (
            conventional_owner in changed_paths
            and not (repo_root / conventional_owner).exists()
        ):
            # A paired generator/owner removal is an explicit subsystem
            # disposition. Generator-only deletion remains fail-closed.
            return ()
    raise ValueError(f"CI_EVIDENCE_OWNER_TEST_MISSING:{path}")


def _evidence_helper_owner_targets(
    repo_root: Path,
    path: str,
    *,
    changed_paths: set[str] | None = None,
) -> tuple[str, ...]:
    """Resolve non-generator evidence helpers to focused behavioral owners."""
    rel = PurePosixPath(path)
    if (
        len(rel.parts) < 3
        or rel.parts[:2] != ("tools", "evidence")
        or rel.suffix.lower() != ".py"
        or rel.name.lower().startswith("generate_")
    ):
        return ()
    targets = _EVIDENCE_HELPER_TEST_OWNERS.get(path)
    if targets is not None:
        return _validated_owner_targets(
            repo_root,
            path,
            targets,
            error_code="CI_EVIDENCE_HELPER_OWNER_INVALID",
        )
    if not (repo_root / path).exists() and changed_paths is not None:
        owner_stems = {rel.stem}
        if rel.stem.startswith("check_"):
            owner_stems.add(rel.stem.removeprefix("check_"))
        conventional_owners = {
            f"tests/evidence/test_{stem}.py" for stem in owner_stems
        }
        if any(
            owner in changed_paths and not (repo_root / owner).exists()
            for owner in conventional_owners
        ):
            # A paired helper/owner removal is an explicit subsystem
            # disposition. Helper-only deletion remains fail-closed.
            return ()
    raise ValueError(f"CI_EVIDENCE_HELPER_OWNER_MISSING:{path}")


def _qa_tool_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    """Resolve exact behavioral owners for repository QA tooling.

    The fixed QA lane protects the approved generic harness subsystem, while
    older bounded adapters and helpers have their own focused tests.  An
    unregistered Python tool fails classification instead of receiving a green
    conclusion from unrelated QA tests.
    """
    rel = PurePosixPath(path)
    if (
        len(rel.parts) < 3
        or rel.parts[:2] != ("tools", "qa")
        or rel.suffix.lower() not in _UNKNOWN_SOURCE_SUFFIXES
    ):
        return ()
    targets = _QA_TOOL_TEST_OWNERS.get(path)
    if targets is None:
        raise ValueError(f"CI_QA_OWNER_TEST_MISSING:{path}")
    return _validated_owner_targets(
        repo_root,
        path,
        targets,
        error_code="CI_QA_OWNER_TEST_INVALID",
    )


def _config_writer_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    targets = _CONFIG_WRITER_TEST_OWNERS.get(path)
    if targets is None:
        return ()
    return _validated_owner_targets(
        repo_root, path, targets, error_code="CI_CONFIG_WRITER_OWNER_INVALID"
    )


def _bodygraph_tool_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    """Resolve exact behavioral owners for repository BodyGraph tools.

    An unregistered source tool under the prefix (any ``_UNKNOWN_SOURCE_SUFFIXES``
    suffix) fails classification instead of receiving a green conclusion from an
    unrelated lane: the prefix's lane mapping would otherwise bypass the
    unknown-source failure.
    """
    rel = PurePosixPath(path)
    if not path.startswith(_BODYGRAPH_TOOL_PREFIX) or rel.suffix.lower() not in _UNKNOWN_SOURCE_SUFFIXES:
        return ()
    targets = _BODYGRAPH_TOOL_TEST_OWNERS.get(path)
    if targets is None:
        raise ValueError(f"CI_BODYGRAPH_TOOL_OWNER_TEST_MISSING:{path}")
    return _validated_owner_targets(
        repo_root,
        path,
        targets,
        error_code="CI_BODYGRAPH_TOOL_OWNER_TEST_INVALID",
    )


def _ci_tool_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    """Resolve exact behavioral owners for repository CI tools (fail closed)."""
    rel = PurePosixPath(path)
    targets = _CI_TOOL_TEST_OWNERS.get(path)
    # A registered data file runs its owner too; other data files under the prefix have none.
    if not path.startswith(_CI_TOOL_PREFIX) or (
        targets is None and rel.suffix.lower() not in _UNKNOWN_SOURCE_SUFFIXES
    ):
        return ()
    if targets is None:
        raise ValueError(f"CI_TOOL_OWNER_TEST_MISSING:{path}")
    return _validated_owner_targets(
        repo_root,
        path,
        targets,
        error_code="CI_TOOL_OWNER_TEST_INVALID",
    )


def _score_distribution_tool_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    """Resolve the owner of every file under the score-distribution tool (fail closed).

    Unlike the source-only tool blocks, every suffix is resolved: the corpus and the
    baseline are governed inputs whose change must run the owner test.
    """
    if not path.startswith(_SCORE_DISTRIBUTION_TOOL_PREFIX):
        return ()
    targets = _SCORE_DISTRIBUTION_TOOL_TEST_OWNERS.get(path)
    if targets is None:
        raise ValueError(f"CI_SCORE_DISTRIBUTION_OWNER_TEST_MISSING:{path}")
    return _validated_owner_targets(
        repo_root,
        path,
        targets,
        error_code="CI_SCORE_DISTRIBUTION_OWNER_TEST_INVALID",
    )


def _bench_tool_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    """Resolve the owners of every file under the bench harness (fail closed).

    Every suffix is resolved: the fixture manifest and the expected results are
    harness inputs whose change must run their owner tests (HDE-EPIC044 WU-PR-03).
    """
    if not path.startswith(_BENCH_TOOL_PREFIX):
        return ()
    targets = _BENCH_TOOL_TEST_OWNERS.get(path)
    if targets is None:
        raise ValueError(f"CI_BENCH_TOOL_OWNER_TEST_MISSING:{path}")
    return _validated_owner_targets(
        repo_root,
        path,
        targets,
        error_code="CI_BENCH_TOOL_OWNER_TEST_INVALID",
    )


def _ops_tool_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    """Resolve the owners of every file under tools/ops/ (fail closed).

    HDE-EPIC044 WU-PR-07: the /internal/version evidence tool's owner tests.
    """
    if not path.startswith(_OPS_TOOL_PREFIX):
        return ()
    targets = _OPS_TOOL_TEST_OWNERS.get(path)
    if targets is None:
        raise ValueError(f"CI_OPS_TOOL_OWNER_TEST_MISSING:{path}")
    return _validated_owner_targets(
        repo_root,
        path,
        targets,
        error_code="CI_OPS_TOOL_OWNER_TEST_INVALID",
    )


def _runbook_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    """HDE-CRD-0005 WU-PR-02 (S14): the runbook test for every path under docs/runbooks/."""
    if not path.startswith(_RUNBOOK_PREFIX):
        return ()
    return _validated_owner_targets(
        repo_root,
        path,
        _RUNBOOK_TEST_OWNERS,
        error_code="CI_RUNBOOK_OWNER_TEST_INVALID",
    )


def _retired_path_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    """HDE-CRD-0005 WU-PR-06 (S16): the owner test of a registered deleted path."""
    return _validated_owner_targets(
        repo_root,
        path,
        _RETIRED_PATH_TEST_OWNERS.get(path, ()),
        error_code="CI_RETIRED_PATH_OWNER_TEST_INVALID",
    )


def _promoted_member_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    """Owners for promoted release members and the tracked narrative pack mount."""
    targets = _PROMOTED_MEMBER_OWNER_PATHS.get(path)
    if targets is None and path.startswith(_NARRATIVE_MOUNT_PREFIX):
        targets = _NARRATIVE_TEST_OWNERS
    if targets is None:
        return ()
    return _validated_owner_targets(
        repo_root,
        path,
        targets,
        error_code="CI_PROMOTED_MEMBER_OWNER_TEST_INVALID",
    )


def _test_support_owner_targets(repo_root: Path, path: str) -> tuple[str, ...]:
    targets = _TEST_SUPPORT_OWNER_PATHS.get(path)
    if targets is None:
        targets = next(
            (
                owner_targets
                for prefix, owner_targets in _SAFE_TEST_SUPPORT_PREFIXES.items()
                if path.startswith(prefix)
            ),
            None,
        )
    if targets is None:
        raise ValueError(f"CI_TEST_SUPPORT_OWNER_MISSING:{path}")
    return _validated_owner_targets(
        repo_root,
        path,
        targets,
        error_code="CI_TEST_SUPPORT_OWNER_INVALID",
    )


def _parse_test_module(candidate: Path) -> ast.Module:
    try:
        return ast.parse(candidate.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, SyntaxError) as exc:
        raise ValueError(
            f"CI_HTTP_READER_OWNER_SCAN_INVALID:{candidate.as_posix()}"
        ) from exc


def _constant_string_expression(
    node: ast.AST,
) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Constant) and isinstance(node.value, bytes):
        try:
            return node.value.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _constant_string_expression(node.left)
        right = _constant_string_expression(node.right)
        if left is not None and right is not None:
            return left + right
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            elif (
                isinstance(value, ast.FormattedValue)
                and value.conversion == -1
                and value.format_spec is None
            ):
                resolved = _constant_string_expression(
                    value.value,
                )
                if resolved is None:
                    return None
                parts.append(resolved)
            else:
                return None
        return "".join(parts)
    return None


def _test_module_imports_http_reader(candidate: Path) -> bool:
    """Return whether a test has an absolute static Reader import.

    Dynamic Reader tests use the repository-owned seam below. Keeping these
    two source shapes separate makes ownership discovery deterministic without
    attempting to interpret arbitrary Python execution.
    """
    tree = _parse_test_module(candidate)
    return any(
        (
            isinstance(node, ast.Import)
            and any(
                alias.name == _HTTP_READER_MODULE
                or alias.name.startswith(f"{_HTTP_READER_MODULE}.")
                for alias in node.names
            )
        )
        or (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and (
                node.module == _HTTP_READER_MODULE
                or (node.module or "").startswith(
                    f"{_HTTP_READER_MODULE}."
                )
                or (
                    node.module == "adapter"
                    and any(alias.name == "http_reader" for alias in node.names)
                )
            )
        )
        for node in ast.walk(tree)
    )


def _test_module_imports_http_reader_seam(candidate: Path) -> bool:
    """Return whether Python source imports the canonical Reader test seam."""
    tree = _parse_test_module(candidate)
    return any(
        (
            isinstance(node, ast.Import)
            and any(
                alias.name == _HTTP_READER_TEST_IMPORT_MODULE
                or alias.name.startswith(
                    f"{_HTTP_READER_TEST_IMPORT_MODULE}."
                )
                for alias in node.names
            )
        )
        or (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and (
                node.module == _HTTP_READER_TEST_IMPORT_MODULE
                or (
                    node.module == "ci.checks"
                    and any(
                        alias.name == "import_http_reader_for_tests"
                        for alias in node.names
                    )
                )
            )
        )
        for node in ast.walk(tree)
    )


def _test_module_references_http_reader(candidate: Path) -> bool:
    """Return whether source contains a statically foldable Reader string.

    This deliberately narrow companion catches ordinary importlib, patch,
    monkeypatch, and exec-style references regardless of the resolver spelling.
    Dynamic ownership must use the canonical seam; a genuinely non-importing
    reference needs an explicit reviewed exception.
    """
    tree = _parse_test_module(candidate)
    for node in ast.walk(tree):
        value = _constant_string_expression(node)
        if value is not None and _HTTP_READER_MODULE in value:
            return True
    return False


def _validate_http_reader_dynamic_owner(candidate: Path, path: str) -> None:
    """Bind the two approved dynamic owners to their reviewed exact bytes."""
    expected = _HTTP_READER_DYNAMIC_TEST_OWNER_SHA256.get(path)
    if expected is None:
        raise ValueError(f"CI_HTTP_READER_DYNAMIC_OWNER_UNREGISTERED:{path}")
    try:
        actual = hashlib.sha256(candidate.read_bytes()).hexdigest()
    except OSError as exc:
        raise ValueError(f"CI_HTTP_READER_DYNAMIC_OWNER_INVALID:{path}") from exc
    if actual != expected:
        raise ValueError(f"CI_HTTP_READER_DYNAMIC_OWNER_REVIEW_REQUIRED:{path}")


def _http_reader_control_owner_targets(
    repo_root: Path, path: str
) -> tuple[str, ...]:
    if path != _HTTP_READER_TEST_IMPORT_SEAM:
        return ()
    return _validated_owner_targets(
        repo_root,
        path,
        (
            *sorted(_HTTP_READER_DYNAMIC_TEST_OWNERS),
            _HTTP_READER_OWNERSHIP_GUARD,
        ),
        error_code="CI_HTTP_READER_SEAM_OWNER_INVALID",
    )


# HDE-CRD-0004 WU-PR-02 (Specification S06; ADR-01 D-2; Plan IF-6).
# ADR-01 D-2 rule 1: "Re-derivation in the same pull request. A pull request that
# changes any input a committed evidence record binds re-derives that record in the
# same pull request, with the record's own writer."
# The rule is enforced by selection (D-2 rule 2): a change to a governed record, or to
# any path its own bound-input list names, selects the record writer's owner test,
# whose real --check refuses an un-re-derived record. Selection is derived from the
# committed records and writers, never from a hand-kept map, and bindings are never
# narrowed here (D-2 rule 3).
def _evidence_record_bound_paths(repo_root: Path, record: str) -> frozenset[str]:
    """Parse one governed record's bound-input paths from its own lines.

    The record's ``tested_inputs.count`` value is compared only with this parse,
    so an unknown line format is refused by name instead of selecting too little.
    The writer's own ``--check`` validates the value against the inputs.
    """
    try:
        text = (repo_root / record).read_bytes().decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"CI_EVIDENCE_RECORD_INVALID:{record}") from exc
    bound: set[str] = set()
    bound_lines = 0
    counts: list[int] = []
    for line in text.splitlines():
        match = _EVIDENCE_RECORD_INPUT_LINE.fullmatch(
            line
        ) or _EVIDENCE_RECORD_TESTED_INPUT_LINE.fullmatch(line)
        if match is not None:
            try:
                bound.add(_normalized_path(match.group("path")))
            except ValueError as exc:
                raise ValueError(f"CI_EVIDENCE_RECORD_INVALID:{record}") from exc
            bound_lines += 1
            continue
        count = _EVIDENCE_RECORD_COUNT_LINE.fullmatch(line)
        if count is not None:
            counts.append(int(count.group("count")))
    if len(counts) != 1 or counts[0] != bound_lines:
        raise ValueError(f"CI_EVIDENCE_RECORD_BINDING_UNPARSED:{record}")
    return frozenset(bound)


def _governed_evidence_records(repo_root: Path) -> dict[str, frozenset[str]]:
    """Return each governed evidence record with its bound-input paths.

    A record is a Human Index primary carrying a ``tested_inputs.count`` line,
    or a JSON primary whose top-level object has a ``source_sha256`` member.
    A symlinked primary is never read; a primary absent from the checkout is
    left to the Index's own check.
    """
    records: dict[str, frozenset[str]] = {}
    for primary in sorted(_load_governed_primary_paths(repo_root)):
        candidate = repo_root / primary
        if candidate.is_symlink() or not candidate.is_file():
            continue
        try:
            body = candidate.read_bytes()
        except OSError as exc:
            raise ValueError(f"CI_EVIDENCE_RECORD_INVALID:{primary}") from exc
        if (
            body.startswith(_EVIDENCE_RECORD_COUNT_PREFIX)
            or b"\n" + _EVIDENCE_RECORD_COUNT_PREFIX in body
        ):
            records[primary] = _evidence_record_bound_paths(repo_root, primary)
        elif primary.endswith(".json") and _EVIDENCE_RECORD_JSON_TOKEN in body:
            bound = _evidence_record_json_bound_paths(primary, body)
            if bound is not None:
                records[primary] = bound
    return records


def _evidence_record_json_bound_paths(record: str, body: bytes) -> frozenset[str] | None:
    """Parse a JSON primary's top-level ``source_sha256`` map, or return None.

    None means the primary has no top-level member and is not a record. A
    present member that is not a non-empty map of repository paths to lowercase
    64-hex SHA-256 is refused by name instead of selecting too little.
    """
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise ValueError(f"CI_EVIDENCE_RECORD_INVALID:{record}") from exc
    if not isinstance(payload, dict) or _EVIDENCE_RECORD_JSON_MEMBER not in payload:
        return None
    member = payload[_EVIDENCE_RECORD_JSON_MEMBER]
    if not isinstance(member, dict) or not member:
        raise ValueError(f"CI_EVIDENCE_RECORD_BINDING_UNPARSED:{record}")
    bound: set[str] = set()
    for path, digest in member.items():
        if not isinstance(digest, str) or _EVIDENCE_RECORD_SHA256.fullmatch(digest) is None:
            raise ValueError(f"CI_EVIDENCE_RECORD_BINDING_UNPARSED:{record}")
        try:
            bound.add(_normalized_path(path))
        except ValueError as exc:
            raise ValueError(f"CI_EVIDENCE_RECORD_BINDING_UNPARSED:{record}") from exc
    return frozenset(bound)


def _evidence_record_writers(
    repo_root: Path, records: Iterable[str] | None = None
) -> dict[str, frozenset[str]]:
    """Map each record path to the evidence generators that name it.

    A generator names a record through its module-level OUT_REL, or (WU-REM-01)
    through a module-level dict literal of string constants with a value equal
    to a governed record path. A dict value claims nothing unless it is such a
    record, so other strings never become claims, and a dict claim never joins a
    record that an OUT_REL already names. Two claims of one kind on one record
    stay ambiguous and are refused by name at selection.
    The read is static: each generator is parsed, never imported.
    """
    governed = frozenset(
        _governed_evidence_records(repo_root) if records is None else records
    )
    markers = tuple(record.encode("utf-8") for record in sorted(governed))
    claims: dict[str, set[str]] = {}
    dict_claims: dict[str, set[str]] = {}
    directory = repo_root / _EVIDENCE_WRITER_DIRECTORY
    for writer in sorted(directory.glob(_EVIDENCE_WRITER_GLOB)):
        rel = writer.relative_to(repo_root).as_posix()
        if writer.is_symlink() or not writer.is_file():
            raise ValueError(f"CI_EVIDENCE_RECORD_WRITER_INVALID:{rel}")
        try:
            body = writer.read_bytes()
            if b"OUT_REL" not in body and not any(m in body for m in markers):
                continue
            module = ast.parse(body.decode("utf-8"))
        except (OSError, UnicodeError, SyntaxError) as exc:
            raise ValueError(f"CI_EVIDENCE_RECORD_WRITER_INVALID:{rel}") from exc
        for node in module.body:
            if isinstance(node, ast.Assign):
                names, value = node.targets, node.value
            elif isinstance(node, ast.AnnAssign):
                names, value = [node.target], node.value
            else:
                continue
            if not any(
                isinstance(name, ast.Name) and name.id == "OUT_REL" for name in names
            ):
                if (
                    isinstance(value, ast.Dict)
                    and value.values
                    and all(key is not None for key in value.keys)
                    and all(
                        isinstance(item, ast.Constant) and isinstance(item.value, str)
                        for item in value.values
                    )
                ):
                    for item in value.values:
                        if item.value in governed:
                            dict_claims.setdefault(item.value, set()).add(rel)
                continue
            if not (
                isinstance(value, ast.Constant) and isinstance(value.value, str)
            ):
                raise ValueError(f"CI_EVIDENCE_RECORD_WRITER_INVALID:{rel}")
            try:
                record = _normalized_path(value.value)
            except ValueError as exc:
                raise ValueError(f"CI_EVIDENCE_RECORD_WRITER_INVALID:{rel}") from exc
            claims.setdefault(record, set()).add(rel)
    for record, writers in dict_claims.items():
        claims.setdefault(record, writers)
    return {record: frozenset(writers) for record, writers in claims.items()}


def _evidence_record_owner_targets(
    repo_root: Path, changed_paths: Iterable[str]
) -> tuple[str, ...]:
    """Select the owner tests of every record that a changed path touches.

    A record is selected when the change touches the record itself or any path
    its own bound-input list names, including a deleted path. Its owner tests
    are those of its one writer in the generator owner mapping.
    """
    changed = set(changed_paths)
    records = _governed_evidence_records(repo_root)
    selected = sorted(
        record
        for record, bound in records.items()
        if record in changed or not bound.isdisjoint(changed)
    )
    if not selected:
        return ()
    claims = _evidence_record_writers(repo_root, records)
    targets: set[str] = set()
    for record in selected:
        writers = claims.get(record, frozenset())
        if not writers:
            raise ValueError(f"CI_EVIDENCE_RECORD_WRITER_MISSING:{record}")
        if len(writers) > 1:
            raise ValueError(f"CI_EVIDENCE_RECORD_WRITER_AMBIGUOUS:{record}")
        (writer,) = writers
        owners = _EVIDENCE_GENERATOR_TEST_OWNERS.get(writer)
        if owners is None:
            raise ValueError(f"CI_EVIDENCE_RECORD_OWNER_MISSING:{record}")
        targets.update(
            _validated_owner_targets(
                repo_root,
                record,
                owners,
                error_code="CI_EVIDENCE_RECORD_OWNER_INVALID",
            )
        )
    return tuple(sorted(targets))


def changed_test_targets(repo_root: Path, paths: Iterable[str]) -> tuple[str, ...]:
    """Return exact changed tests plus repository-owned behavioral owners.

    Product source and evidence-generator changes must execute tests that own
    their behavior, not merely turn on a lane with an unrelated fixed roster.
    Ambiguous test support files use bounded, known-collectable owner suites;
    an unmapped source fails classification rather than reporting false green.
    Removed standalone test modules are not executable at the candidate head.
    A change to a governed evidence record, or to any input its own bound-input
    list names, selects the record's owner test (HDE-CRD-0004 S06).
    """
    targets: set[str] = set()
    normalized_paths = sorted({_normalized_path(raw) for raw in paths})
    changed_paths = set(normalized_paths)
    # Once per change, before the per-path loop: several bound inputs are test
    # modules or documents that the loop below skips early.
    targets.update(_evidence_record_owner_targets(repo_root, changed_paths))
    for path in normalized_paths:
        rel = PurePosixPath(path)
        if (
            rel.parts
            and rel.parts[0] == "tests"
            and (repo_root / path).is_symlink()
        ):
            if path in _registered_owner_test_paths():
                raise ValueError(f"CI_REGISTERED_OWNER_TEST_INVALID:{path}")
            raise ValueError(f"CI_TEST_TARGET_INVALID:{path}")
        if path in _FULL_VALIDATION_INACTIVE_TESTS:
            raise ValueError(f"CI_INACTIVE_TEST_REQUIRES_DISPOSITION:{path}")
        # Before the skips below: path proofs and new or deleted documents count too.
        targets.update(_runbook_owner_targets(repo_root, path))
        targets.update(_retired_path_owner_targets(repo_root, path))
        if path in _RETIRED_PATH_TEST_OWNERS and not os.path.lexists(repo_root / path):
            continue
        if (
            path.endswith(".path_proof.txt")
            or path.endswith(".REMOVED.md")
            or _is_backup_record(path)
        ):
            continue
        if _lanes_for_path(path) == set():
            continue
        if path in _RETIRED_TOOL_PATH_LANES:
            targets.update(
                _validated_owner_targets(
                    repo_root,
                    path,
                    (_RETIRED_TOOL_OWNER_TEST,),
                    error_code="CI_RETIRED_TOOL_OWNER_TEST_INVALID",
                )
            )
            continue
        targets.update(_full_validation_owner_targets(repo_root, path))
        targets.update(_close_stage_owner_targets(repo_root, path))
        if rel.parts and rel.parts[0] == "tests":
            candidate = repo_root / path
            is_test_module = rel.suffix == ".py" and rel.name.startswith("test_")
            is_python = rel.suffix.lower() == ".py"
            candidate_is_file = (
                candidate.exists()
                and candidate.is_file()
            )
            if is_python and candidate.exists() and not candidate_is_file:
                if path in _registered_owner_test_paths():
                    raise ValueError(
                        f"CI_REGISTERED_OWNER_TEST_INVALID:{path}"
                    )
                raise ValueError(f"CI_TEST_PYTHON_TARGET_INVALID:{path}")
            if (
                candidate_is_file
                and is_python
                and (
                    rel.suffix != ".py"
                    or (
                        rel.name.lower().startswith("test_")
                        and not rel.name.startswith("test_")
                    )
                )
            ):
                raise ValueError(f"CI_TEST_PYTHON_NAME_NONCANONICAL:{path}")
            static_owner = False
            seam_importer = False
            reader_reference = False
            if is_python and candidate_is_file:
                static_owner = _test_module_imports_http_reader(candidate)
                seam_importer = _test_module_imports_http_reader_seam(candidate)
                reader_reference = _test_module_references_http_reader(candidate)
                if static_owner and not is_test_module:
                    raise ValueError(
                        f"CI_HTTP_READER_SUPPORT_OWNER_REQUIRED:{path}"
                    )
                if reader_reference and not is_test_module:
                    raise ValueError(
                        f"CI_HTTP_READER_SUPPORT_OWNER_REQUIRED:{path}"
                    )
                if seam_importer and not is_test_module:
                    raise ValueError(
                        f"CI_HTTP_READER_SUPPORT_OWNER_REQUIRED:{path}"
                    )
                if (
                    seam_importer
                    and path not in _HTTP_READER_DYNAMIC_TEST_OWNERS
                    and path != _HTTP_READER_OWNERSHIP_GUARD
                ):
                    raise ValueError(
                        f"CI_HTTP_READER_DYNAMIC_OWNER_UNREGISTERED:{path}"
                    )
                if (
                    reader_reference
                    and not static_owner
                    and path not in _HTTP_READER_DYNAMIC_TEST_OWNERS
                    and path not in _HTTP_READER_LITERAL_REFERENCE_TEST_OWNERS
                    and path != _HTTP_READER_OWNERSHIP_GUARD
                ):
                    raise ValueError(
                        f"CI_HTTP_READER_DYNAMIC_IMPORT_REQUIRES_REVIEW:{path}"
                    )
            if (
                is_test_module
                and candidate_is_file
            ):
                if path in _HTTP_READER_DYNAMIC_TEST_OWNERS:
                    _validate_http_reader_dynamic_owner(candidate, path)
                if (
                    path != _HTTP_READER_OWNERSHIP_GUARD
                    and (
                        path in _HTTP_READER_TEST_OWNERS
                        or static_owner
                        or path in _HTTP_READER_LITERAL_REFERENCE_TEST_OWNERS
                    )
                ):
                    targets.update(
                        _validated_owner_targets(
                            repo_root,
                            path,
                            (_HTTP_READER_OWNERSHIP_GUARD,),
                            error_code="CI_HTTP_READER_OWNER_GUARD_INVALID",
                        )
                    )
                if not _fixed_lane_covers_test_target(path, path):
                    targets.add(path)
                continue
            if is_test_module and not candidate_is_file:
                if path in _registered_owner_test_paths():
                    if candidate.exists():
                        raise ValueError(
                            f"CI_REGISTERED_OWNER_TEST_INVALID:{path}"
                        )
                    raise ValueError(f"CI_REGISTERED_OWNER_TEST_DELETED:{path}")
                if not candidate.exists():
                    continue
            targets.update(_test_support_owner_targets(repo_root, path))
            continue
        targets.update(_http_reader_control_owner_targets(repo_root, path))
        targets.update(_product_owner_targets(repo_root, path))
        targets.update(_fixture_owner_targets(repo_root, path))
        targets.update(_config_writer_owner_targets(repo_root, path))
        targets.update(
            _evidence_generator_owner_targets(
                repo_root,
                path,
                changed_paths=changed_paths,
            )
        )
        targets.update(
            _evidence_helper_owner_targets(
                repo_root,
                path,
                changed_paths=changed_paths,
            )
        )
        targets.update(_qa_tool_owner_targets(repo_root, path))
        targets.update(_bodygraph_tool_owner_targets(repo_root, path))
        targets.update(_ci_tool_owner_targets(repo_root, path))
        targets.update(_score_distribution_tool_owner_targets(repo_root, path))
        targets.update(_bench_tool_owner_targets(repo_root, path))
        targets.update(_ops_tool_owner_targets(repo_root, path))
        targets.update(_promoted_member_owner_targets(repo_root, path))
        if (
            PurePosixPath(path).suffix.lower() in _UNKNOWN_SOURCE_SUFFIXES
            and _lanes_for_path(path) is None
        ):
            raise ValueError(f"CI_SOURCE_OWNER_TEST_MISSING:{path}")
    return tuple(sorted(targets))


def _contains_component(path: str, component: str) -> bool:
    return component in PurePosixPath(path).parts


# HDE-EPIC044 WU-PR-05: what selects the bench lane, added to a path's other lanes.
# These are the code and data the four governed surfaces, the two microbenchmarks
# and the parity process load, the harness itself, the bench job definitions and
# their runner. ``tests/tools/test_bench_harness.py`` records every repository file
# a real invocation of each unit and the parity process opens or imports, and fails
# unless each one selects this lane. Tests, documents and evidence records do not.
_BENCH_LANE_PREFIXES = (
    "adapter/",
    "catalog/",
    "config/",
    "engine/",
    "fixtures/charts/",
    "math/",
    "presenter/",
    "schemas/",
    _BENCH_TOOL_PREFIX,
    _NARRATIVE_MOUNT_PREFIX,
)
_BENCH_LANE_PATHS = frozenset(
    {
        "ci/checks/run_rails_job_definitions.py",
        "ci/jobs/bench_math_transport.yml",
        "ci/jobs/bench_vendor_open.yml",
        "ci/jobs/slo_verify.yml",
        "tools/evidence/generate_a7_transport_proofs.py",
        "tools/evidence/generate_determinism_gate_proofs.py",
        # Imported by both proof builders the parity process reuses.
        "tools/evidence/run_sanity_pipeline.py",
    }
)


def _selects_bench(path: str) -> bool:
    if path.endswith(".path_proof.txt") or _is_backup_record(path):
        return False  # evidence bookkeeping and backups never run in a measured surface
    return path.startswith(_BENCH_LANE_PREFIXES) or path in _BENCH_LANE_PATHS


def _lanes_for_path(path: str) -> set[str] | None:
    """Return known lanes for one path, or ``None`` to fail classification."""
    lanes = _base_lanes_for_path(path)
    if path in _NARRATIVE_EVIDENCE_INPUT_PATHS:
        lanes = set(lanes or ()) | {"evidence"}
    if lanes and _selects_bench(path):
        lanes = set(lanes) | {"bench"}
    return lanes


def _base_lanes_for_path(path: str) -> set[str] | None:
    """Return the lanes other than ``bench`` for one path, or ``None``."""
    if _is_full_validation_path(path):
        return set(LANES)

    retired_tool_lanes = _RETIRED_TOOL_PATH_LANES.get(path)
    if retired_tool_lanes is not None:
        return set(retired_tool_lanes)

    if path.startswith(_RUNBOOK_PREFIX):
        return set(_RUNBOOK_LANES)

    if path.endswith(".REMOVED.md"):
        return set()

    if _is_backup_record(path):
        return {"evidence"}

    if path.endswith(".path_proof.txt"):
        lanes = {"evidence"}
        if (
            path.startswith(_RELEASE_EVIDENCE_PREFIXES)
            or path.startswith("artifacts/evidence_index")
            or path.startswith("docs/ENDPOINTS_CATALOG.json")
        ):
            lanes.add("release")
        return lanes

    if path == _HTTP_READER_TEST_IMPORT_SEAM:
        return {"db"}

    if path.startswith("docs/ENDPOINTS_CATALOG.json"):
        return {"evidence", "release"}

    if path in _RELEASE_IDENTITY_INPUT_PATHS:
        return {"release"}

    schema_lanes = next(
        (lanes for prefix, lanes in _SCHEMA_LANE_PREFIXES if path.startswith(prefix)),
        None,
    )
    if schema_lanes is not None:
        return set(schema_lanes)

    if path.startswith(_DOCUMENTATION_PREFIXES):
        return set()

    fixture_lanes = next(
        (lanes for prefix, lanes in _FIXTURE_LANE_PREFIXES if path.startswith(prefix)),
        None,
    )
    if fixture_lanes is not None:
        return set(fixture_lanes)

    historical_namespace = path.startswith(("audit/", "artifacts/", "docs/", "reports/"))
    if path in _HISTORICAL_PATHS or path.startswith(_HISTORICAL_PREFIXES) or (
        historical_namespace
        and any(
            _contains_component(path, component)
            for component in ("history", "historical", "runs")
        )
    ):
        return {"evidence"}

    workflow_control_lanes = _WORKFLOW_CONTROL_PATH_LANES.get(path)
    if workflow_control_lanes is not None:
        return set(workflow_control_lanes)

    if path in _RELEASE_IMPLEMENTATION_PATHS:
        return {"evidence", "release"}

    if path in _ARCHITECTURE_ANALYSIS_PATHS:
        return {"evidence", "product"}

    if path.startswith("tools/qa/") or path.startswith("tests/qa/"):
        return {"evidence", "qa"}

    if path.startswith(_BODYGRAPH_TOOL_PREFIX):
        return set(_BODYGRAPH_TOOL_LANES)

    if path.startswith(_CI_TOOL_PREFIX):
        return set(_CI_TOOL_LANES)

    if path.startswith(_SCORE_DISTRIBUTION_TOOL_PREFIX):
        return set(_SCORE_DISTRIBUTION_TOOL_LANES)

    if path.startswith(_BENCH_TOOL_PREFIX):
        return set(_BENCH_TOOL_LANES)

    if path.startswith(_OPS_TOOL_PREFIX):
        return set(_OPS_TOOL_LANES)

    if path.startswith("tests/evidence/"):
        lanes = {"evidence"}
        if "release" in path or "sanity_pipeline" in path:
            lanes.add("release")
        if "rails" in path:
            lanes.add("rails")
        return lanes

    if path.startswith("tools/evidence/"):
        lanes = {"evidence"}
        if any(marker in path for marker in _RAILS_MARKERS):
            lanes.add("rails")
        if path in _RELEASE_IMPLEMENTATION_PATHS or "release" in path:
            lanes.add("release")
        return lanes

    if path.startswith("ci/jobs/"):
        return {"rails", "release"}
    if path.startswith("ci/checks/"):
        if "direct_db" in path:
            return {"db", "product", "release"}
        if any(name in path for name in ("evidence", "mirror", "final_lf")):
            return {"evidence"}
        if "cli" in path:
            return {"compat", "product"}
        if "rails" in path:
            return {"rails"}
        return None

    # HDE-EPIC044 WU-PR-02: sbom/ is the canon-named SBOM root (governed evidence).
    if path.startswith(("audit/", "artifacts/", "sbom/")):
        lanes = {"evidence"}
        if path.startswith(_RELEASE_EVIDENCE_PREFIXES) or path.startswith(
            ("artifacts/evidence_index",)
        ):
            lanes.add("release")
        return lanes

    if path.startswith("docs/acceptance_map_") and path.endswith(".json"):
        return {"evidence", "release"}
    if path.startswith("docs/evidence/"):
        return {"evidence", "release"}
    if path.startswith("reports/"):
        return {"evidence"}

    if path in _DOCUMENT_PATHS or (
        PurePosixPath(path).suffix.lower() in _DOCUMENT_SUFFIXES
    ):
        return set()

    if path.startswith("tests/"):
        lanes = {"product"}
        if any(marker in f"/{path}" for marker in _COMPAT_MARKERS):
            lanes.add("compat")
        if any(marker in f"/{path}" for marker in _DB_MARKERS):
            lanes.add("db")
        if any(marker in path for marker in _RAILS_MARKERS):
            lanes.add("rails")
        lanes.add("release")
        return lanes

    if path.startswith(_PRODUCT_PREFIXES):
        lanes = {"product", "release"}
        marked_path = f"/{path}"
        if any(marker in marked_path for marker in _COMPAT_MARKERS):
            lanes.add("compat")
        if path in _DB_AWARE_PRODUCT_PATHS or any(
            marker in marked_path for marker in _DB_MARKERS
        ):
            lanes.add("db")
        if any(marker in path for marker in _RAILS_MARKERS):
            lanes.add("rails")
        return lanes

    promoted_lanes = _PROMOTED_MEMBER_PATH_LANES.get(path)
    if promoted_lanes is not None:
        return set(promoted_lanes)
    if path.startswith(_NARRATIVE_MOUNT_PREFIX):
        return set(_NARRATIVE_MOUNT_LANES)

    return None


def classify_paths(
    paths: Iterable[str],
    *,
    governed_paths: Iterable[str] | None = None,
) -> Classification:
    normalized = sorted({_normalized_path(path) for path in paths})
    if not normalized:
        return _full("empty_change_set_full_validation", 0)

    governed = (
        _load_governed_primary_paths(ROOT)
        if governed_paths is None
        else frozenset(_normalized_path(path) for path in governed_paths)
    )

    selected: set[str] = set()
    for path in normalized:
        lanes = _lanes_for_path(path)
        if path in governed:
            lanes = set(lanes or ())
            lanes.add("evidence")
        if lanes is None:
            raise ValueError(f"CI_CHANGE_SURFACE_UNCLASSIFIED:{path}")
        selected.update(lanes)

    flags = _empty_flags()
    for lane in selected:
        flags[lane] = True
    flags["needs_python"] = bool(selected)
    reason = "selected_lanes" if selected else "documentation_only"
    return Classification(flags=flags, reason=reason, path_count=len(normalized))


def _validate_sha(raw: str, *, allow_zero: bool = False) -> str:
    value = raw.strip()
    if not SHA_RE.fullmatch(value):
        raise ValueError("Git comparison identity is not a full hexadecimal SHA")
    if not allow_zero and set(value) == {"0"}:
        raise ValueError("Git head identity cannot be all zeroes")
    return value.lower()


def _comparison_base(
    repo_root: Path,
    base: str,
    head: str,
    *,
    event_name: str,
) -> str:
    if event_name == "push":
        return base
    if event_name != "pull_request":
        raise ValueError(f"CI_CHANGE_EVENT_UNSUPPORTED:{event_name}")
    result = subprocess.run(
        ["git", "merge-base", base, head],
        cwd=repo_root,
        check=False,
        text=True,
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError("CI_CHANGE_MERGE_BASE_UNAVAILABLE")
    try:
        return _validate_sha(result.stdout.strip())
    except ValueError as exc:
        raise RuntimeError("CI_CHANGE_MERGE_BASE_UNAVAILABLE") from exc


def git_changed_paths(repo_root: Path, base: str, head: str) -> tuple[str, ...]:
    result = subprocess.run(
        [
            "git",
            "diff",
            "--name-status",
            "-z",
            "--diff-filter=ACDMRTUXB",
            base,
            head,
            "--",
        ],
        cwd=repo_root,
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git changed-path discovery failed: {message}")
    tokens = [item for item in result.stdout.split(b"\0") if item]
    paths: list[str] = []
    index = 0
    while index < len(tokens):
        try:
            status = tokens[index].decode("ascii")
        except UnicodeDecodeError as exc:
            raise RuntimeError("git changed-path status is not ASCII") from exc
        index += 1
        path_count = 2 if status.startswith(("R", "C")) else 1
        if not status or status[0] not in "ACDMRTUXB" or index + path_count > len(tokens):
            raise RuntimeError("git changed-path output is malformed")
        for raw in tokens[index : index + path_count]:
            paths.append(raw.decode("utf-8"))
        index += path_count
    return tuple(paths)


def classify_git_change(
    repo_root: Path,
    base: str,
    head: str,
    *,
    event_name: str,
) -> Classification:
    base_sha = _validate_sha(base, allow_zero=True)
    head_sha = _validate_sha(head)
    if set(base_sha) == {"0"}:
        raise RuntimeError("CI_CHANGE_BASE_UNAVAILABLE")
    if base_sha == head_sha:
        return _full("identical_refs_full_validation", 0)
    comparison_base = _comparison_base(
        repo_root,
        base_sha,
        head_sha,
        event_name=event_name,
    )
    paths = git_changed_paths(repo_root, comparison_base, head_sha)
    result = classify_paths(
        paths,
        governed_paths=_load_governed_primary_paths(repo_root),
    )
    return Classification(
        flags=result.flags,
        reason=result.reason,
        path_count=result.path_count,
        test_targets=result.test_targets or changed_test_targets(repo_root, paths),
    )


def write_github_output(path: Path, classification: Classification) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        for name in (*LANES, "needs_python"):
            stream.write(f"{name}={'true' if classification.flags[name] else 'false'}\n")
        stream.write(
            f"changed_tests={'true' if classification.test_targets else 'false'}\n"
        )
        stream.write(f"reason={classification.reason}\n")
        stream.write(f"path_count={classification.path_count}\n")


def write_changed_test_targets(path: Path, targets: Iterable[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(f"{target}\n" for target in targets)
    path.write_text(body, encoding="utf-8", newline="\n")


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--event-name", choices=("pull_request", "push"), required=True)
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    parser.add_argument(
        "--github-output",
        type=Path,
        default=Path(os.environ["GITHUB_OUTPUT"]) if os.environ.get("GITHUB_OUTPUT") else None,
    )
    parser.add_argument(
        "--changed-tests-output",
        type=Path,
        default=(
            Path(os.environ["RUNNER_TEMP"]) / "ci-changed-test-targets.txt"
            if os.environ.get("RUNNER_TEMP")
            else None
        ),
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.github_output is None:
        print("CI_CHANGE_CLASSIFIER_GITHUB_OUTPUT_MISSING", file=sys.stderr)
        return 2
    if args.changed_tests_output is None:
        print("CI_CHANGE_CLASSIFIER_CHANGED_TESTS_OUTPUT_MISSING", file=sys.stderr)
        return 2
    try:
        classification = classify_git_change(
            args.repo_root.resolve(),
            args.base,
            args.head,
            event_name=args.event_name,
        )
        write_github_output(args.github_output, classification)
        write_changed_test_targets(
            args.changed_tests_output,
            classification.test_targets,
        )
    except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
        print(f"CI_CHANGE_CLASSIFIER_ERROR:{exc}", file=sys.stderr)
        return 2
    enabled = ",".join(
        lane for lane in LANES if classification.flags[lane]
    ) or "none"
    print(
        "CI_CHANGE_CLASSIFICATION:"
        f"event={args.event_name};reason={classification.reason};"
        f"paths={classification.path_count};lanes={enabled}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
