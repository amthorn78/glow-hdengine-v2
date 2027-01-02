> **Note:** The canonical human Evidence Index lives at `docs/evidence/INDEX.json`.
> Only `tools/evidence/update_evidence_index.py` writes that file. A change names its evidence in its registration file ("Evidence registration" and "Ops evidence registration" below); key pointers are mirrored here for quick navigation. Update the skeleton (`docs/evidence/INDEX.json`, `docs/evidence/INDEX.sha256`, `artifacts/evidence_index.jsonl` + `.path_proof.txt` companions) in the same PR whenever governed bytes change.

## HDE-EPIC039 current Calcination evidence orientation

### Canonical JSON inventory

`tools/evidence/run_canonical_json_gate.py` rejects incomplete, duplicate, or unexpected scope against this exact 34-target `EXPECTED_TARGET_PATHS` inventory:

1. `artifacts/audit/cli/pair.json`
2. `artifacts/audit/cli/pair_ba.json`
3. `artifacts/audit/cli/showcompat_ab.json`
4. `artifacts/audit/cli/showcompat_ba.json`
5. `artifacts/cli/ab.json`
6. `artifacts/cli/abba_sidecar.json`
7. `artifacts/cli/ba.json`
8. `artifacts/cli/out.json`
9. `artifacts/cli/out_ba.json`
10. `artifacts/cli/reader_dump.json`
11. `artifacts/cli/showcompat/args.json`
12. `artifacts/cli/showcompat/stdout.json`
13. `artifacts/cli/summary.json`
14. `catalog/centers_v1.json`
15. `catalog/channels_v1.json`
16. `catalog/gates_v1.json`
17. `catalog/magic10.json`
18. `catalog/magic10_caps.json`
19. `catalog/magic10_seeds.json`
20. `catalog/manifest.json`
21. `catalog/narratives/keys.json`
22. `catalog/narratives/manifest.json`
23. `catalog/narratives/palettes.json`
24. `catalog/narratives/suppression_map.json`
25. `catalog/narratives/templates.json`
26. `catalog/type_pairing_v1.json`
27. `schemas/centers_v1.schema.json`
28. `schemas/channels_v1.schema.json`
29. `schemas/gates_v1.schema.json`
30. `schemas/magic10_compat_result_v2.schema.json`
31. `schemas/magic10_mechanics_v2.schema.json`
32. `schemas/magic10_result_v2.schema.json`
33. `schemas/thresholds_v2.schema.json`
34. `schemas/type_pairing_v1.schema.json`

Only these six `EXPECTED_SET_RULES` entries are normalized as sets; other arrays remain ordered:

| Target | JSON path | Identity |
| --- | --- | --- |
| `catalog/channels_v1.json` | `$.channels` | `id` |
| `catalog/channels_v1.json` | `$.channels[*].centers` | `value` |
| `catalog/channels_v1.json` | `$.channels[*].domains` | `value` |
| `catalog/channels_v1.json` | `$.channels[*].flags` | `value` |
| `catalog/channels_v1.json` | `$.channels[*].gates` | `value` |
| `catalog/manifest.json` | `$.files` | `path` |

The direction-native narrative pack has 360 keys in `catalog/narratives/keys.json` and 360 templates in `catalog/narratives/templates.json`: 120 each for `shared`, `a_to_b`, and `b_to_a`. `catalog/narratives/suppression_map.json` is empty (`{}`): no source paragraph is suppressed. These data changes did not alter Human Design math, scoring, public routes, payloads, or transports.

### Evidence, QA, CI, and closeout capability

- `tools/evidence/update_evidence_index.py` is the sole active writer for `docs/evidence/INDEX.json`, `docs/evidence/INDEX.sha256`, `artifacts/evidence_index.jsonl`, `artifacts/evidence_index.jsonl.sha256`, `audit/gates/topology/orientation_demo.txt`, and proof companions. It publishes them as one convergent transaction and restores the prior state after failure. `tools/evidence/orientation_demo.py` compatibility writes delegate to the updater; updater/orientation `--check` modes and mirror checks are read-only.
- Evidence registration (HDE-EPIC044 WU-PR-01): A change registers the evidence under its own QA root with no updater edit: the tracked file `audit/qa/<change-dir>/00_meta/evidence_registration.json` (strict JSON, `schema_version` `evidence_registration.v1`, the `change_id` the directory gives, and `entries`, each with `artifact_key` and `path` and optionally `role`, `record_type`, `schema_version`, `notes`, `tokens` and `produced_at_utc`) lands in the same pull request as the evidence it registers. `tools/evidence/update_evidence_index.py` admits it by identity (`hde-epicNNN` for `HDE-EPICNNN`, `hde-crd-NNNN` for `HDE-CRD-NNNN`; key prefixes `audit.qa.hde_epicNNN.` or the legacy `epicNNN.`, and `audit.qa.hde_crd_NNNN.`), derives `epic_id` or `crd_id`, adds no acceptance token, lists nothing under a QA root, and refuses anything else with a named `EVIDENCE_REGISTRATION_*` refusal. A CRD is admitted by that file; its check and close-run families are still generated from its validated records (HDE-EPIC044 WU-PR-01; HDE-COAG008).
- Ops evidence registration (HDE-EPIC044 WU-PR-15): A change registers the evidence under its own Ops root with no updater edit, by the rule of its QA root: the tracked file `audit/ops/<change-dir>/00_meta/evidence_registration.json` (the same strict JSON, `schema_version` `evidence_registration.v1`, closed fields and `change_id` the directory gives) lands in the same pull request as the Ops evidence it registers. Every entry names a regular file under `audit/ops/<change-dir>/`, other than that file and a path proof, and carries the key prefix `audit.ops.hde_epicNNN.` or `audit.ops.hde_crd_NNNN.` (no legacy form). `tools/evidence/update_evidence_index.py` admits it by identity, derives `epic_id` or `crd_id`, lists only the top level of `audit/ops/`, refuses anything else with a named `EVIDENCE_REGISTRATION_*` refusal that names the Ops file, and refuses with `EVIDENCE_REGISTRATION_ROW_COLLISION` an entry whose key or path another row source produces. The Index rows with an Ops key prefix are exactly the admitted entries at every run. An Ops registration file admits no CRD to QA publication, and existing Ops roots keep their per-change indexing (HDE-EPIC044 WU-PR-15; HDE-COAG008).
- `tools/qa/qa_harness.py` uses stable epic/check identity and the exact five statuses `PASS`, `FAIL_BEHAVIOR`, `FAIL_TOOLING`, `TOOLING_BLOCKED`, and `PARKED`. Same-interpreter pytest readiness, execution, and collection plus current-state reference and viability checks prevent absent, empty, placeholder, stale, or unevaluated inputs from becoming PASS. See `docs/qa_harness_pattern.md`.
- `.github/workflows/ci.yml` has one `test` job with exact-candidate-head checkout, pull-request-only cancellation of superseded runs, one applicable setup/install sequence, eight change-aware lanes (HDE-EPIC044 WU-PR-05 added the eighth, `bench`; `LANES` in `ci/checks/classify_ci_changes.py`), and final marker `CI_APPLICABILITY_AND_EXACT_HEAD_OK`. The canonical JSON read-only command `python tools/evidence/run_canonical_json_gate.py --check-only` is generic release-sanity stage 03 when the release lane applies; there is no standalone workflow step named “Run canonical JSON gate (closed rails).”
- `tools/evidence/run_sanity_pipeline.py` retains the current generic fifteen-stage release-sanity chain, and `tools/evidence/build_release_attestation.py` retains exact-source external attestation. Frozen epic-specific captures remain historical evidence rather than current release-identity inputs or admission gates.
- Active HDE-EPIC038-specific closeout generation, validation, receipt, private-variable, network, and source-feedback bindings are removed; historical records and nonclaims remain. `schemas/epic_close_candidate_source.v1.json` and `tools/qa/generate_epic_close_pack.py` define a deterministic, feedback-free candidate writer/checker. The command requires exactly one `--source` and exactly one of `--write` or `--check`, publishes `audit/EPIC-<NNN>_close_report.md` before committing `audit/EPIC-<NNN>_MANIFEST.json`, validates stable manifest→report→manifest state, rejects mixed or unstable publication, verifies exact tracked symlink bytes, and permits only the implementation-documented kernel-managed symlink-atime effect.
- `.github/workflows/epic-closeout-validation.yml` is an isolated lane that runs on a pull request that changes a writer close pack or the close tooling, and on `workflow_dispatch`, with read-only contents permission, exact-ref checkout, non-writing checks, clean-tree enforcement, no persisted credentials, and no receipt or source writeback. It complements rather than replaces ordinary `test` CI.
- HDE-EPIC039 delivered reusable capability and companion evidence only. It did not create a real HDE-EPIC039 close candidate, close report, manifest, acceptance map, token matrix, or QA log and did not execute OPS, Live QA, acceptance, PF09 movement, deployment, Product Owner closeout, or epic closeout.

## HDE-CRD-0006 evidence (Ops evidence, not QA)

The registration file `audit/ops/hde-crd-0006/00_meta/evidence_registration.json` and `tools/evidence/update_evidence_index.py`, not this section, are the index. This section names the family roots only. The file holds 205 entries at the HDE-CRD-0006 WU-DOC-01 base.

- HDE-CRD-0006 WU-OPS-01, `audit/ops/hde-crd-0006/wu-ops-01/`: the release bench run of release 2.0.3's image, and in `task-v1.1/` the one of release 2.0.4's first image, with its nine failure cases. Both were admitted. Only the second was promoted.
- HDE-CRD-0006 WU-OPS-02, `audit/ops/hde-crd-0006/wu-ops-02/`: the promotion of release 2.0.4's first image to staging and production on 2026-12-26, with the same checks on release 2.0.2 before it.
- HDE-CRD-0006 WU-OPS-03, `audit/ops/hde-crd-0006/wu-ops-03/`: the two refused images on CPython 3.14.11. `bench/` holds one folder for each image, named by its digest. The result of both is `FAIL`, and it stays.
- HDE-CRD-0006 WU-OPS-05, `audit/ops/hde-crd-0006/wu-ops-05/`: the alerts for known flaws on the real GitHub, with their drills, and GitHub's refusal to switch off its graph job. That job works again since HDE-CRD-0006 WU-PR-14.
- Bench family: release 2.0.4's report, parity log and transport snapshots under `artifacts/bench/`, at the paths of the release that `catalog/manifest.json` names. The updater declares the family of that release. The report is its first image's, `sha256:18d0b6919bb83ef252556423a2ec8cd4be9ec346b30d97b69132eb4d329fae6c`: `PASS` with one declared update and no exception, and `a7_capture` `PASS`. Release 2.0.3's family stays indexed as history.
- Receipts, which say what each unit established, are in `amthorn78/glow-docs`: `docs/ephemeral/HDE-CRD-0006-WU-OPS-01-ops-task-receipt-v1.0.md` (release 2.0.3) and `docs/ephemeral/HDE-CRD-0006-WU-OPS-01-ops-task-receipt-v1.1.md` (release 2.0.4); `docs/ephemeral/HDE-CRD-0006-WU-OPS-02-ops-task-receipt-v1.1.md`; `docs/ephemeral/HDE-CRD-0006-WU-OPS-03-ops-task-receipt-v1.0.md`, `docs/ephemeral/HDE-CRD-0006-WU-OPS-03-ops-task-receipt-v1.1.md` and `docs/ephemeral/HDE-CRD-0006-WU-OPS-03-ops-task-receipt-v1.2.md`, the last one for the task that was not finished; and `docs/ephemeral/HDE-CRD-0006-WU-OPS-05-ops-task-receipt-v1.0.md`.
- Nonclaims: Ops evidence, not QA evidence; no release check result, QA verdict, acceptance, SLO attainment or closure.

## HDE-CRD-0005 evidence (PR evidence and Ops evidence, not QA)

The registration file and `tools/evidence/update_evidence_index.py`, not this section, are the index. This section names the family roots only.

- Ops evidence: `audit/ops/hde-crd-0005/wu-ops-01/` (the release bench run that measured release 2.0.2 against release 2.0.1, and its admission result) and `audit/ops/hde-crd-0005/wu-ops-02/` (the promotion of release 2.0.2 to staging and production, with the same checks on release 2.0.1 before it), registered through `audit/ops/hde-crd-0005/00_meta/evidence_registration.json` (107 entries at the HDE-CRD-0005 WU-DOC-01 base).
- Release bench report (WU-OPS-01): release 2.0.2's report, parity log and transport snapshots under `artifacts/bench/`, at the `release_id`-derived paths, indexed as history since release 2.0.3 replaced it on `main`. The report's release performance admission is `FAIL` on one check; the Product Owner's scoped exception admits that one image for that one check. The report's three other failing checks are on the core-computation microbenchmark, which is not an admission condition.
- Current narrative evidence: `audit/gates/narratives/hde-crd-0005/registry.diff.json` and `audit/gates/narratives/hde-crd-0005/pack_identity.txt`, keys and digests only, written by `python tools/evidence/generate_narrative_registry_diff.py --write-current-evidence` and checked by `--check-current-evidence`, which CI's evidence lane and the sanity pipeline run before the Index check. The registry diff compares the pack, by file and digest, with the last released pack whose bytes differ, and names that release. The HDE-EPIC032 captures `audit/gates/narratives/registry.diff.json` and `audit/gates/narratives/pack_identity.txt` stay frozen.
- Narrative documents, not indexed evidence: the standard `docs/crd/hde-crd-0005-narrative-standard-v1.md`; the examples `docs/crd/hde-crd-0005-narrative-examples-v1.md` and `docs/crd/hde-crd-0005-narrative-examples-v2.md`, each with its `.json`; the evaluation `docs/crd/hde-crd-0005-narrative-evaluation-v1.md`; and the approved copies as written, `docs/crd/hde-crd-0005-narrative-bank-copy-v1.md` (release 2.0.2's text) and `docs/crd/hde-crd-0005-narrative-bank-copy-v2.md` (the text that ships since release 2.0.3's cut).
- Historical captures: `artifacts/cli/narrative/stdout.txt` and `tests/transport/headers/aux_text_200.snap` (HDE-EPIC010) hold the copy from before release 2.0.2 and are not current narrative evidence.
- Nonclaims: PR evidence and Ops evidence, not QA evidence; no QA verdict, acceptance, SLO attainment, performance pass or closure.

## HDE-EPIC044 evidence (registration by file; PR evidence and Ops evidence, not QA)

The two registration files and `tools/evidence/update_evidence_index.py`, not this section, are the index: the updater admits each entry by identity and writes the Index and Mirror rows. This section names the family roots only.

- PR evidence: `audit/qa/hde-epic044/pr-01/` to `audit/qa/hde-epic044/pr-15/` (one result record per PR unit; WU-PR-12 has two) and the remediation units `audit/qa/hde-epic044/rem-01/`, `audit/qa/hde-epic044/rem-02/` and `audit/qa/hde-epic044/rem-03/`, registered through `audit/qa/hde-epic044/00_meta/evidence_registration.json` (26 entries at the HDE-EPIC044 WU-DOC-01 base).
- Ops evidence: `audit/ops/hde-epic044/wu-ops-01/` (staging mechanism and the production hold), `audit/ops/hde-epic044/wu-ops-02/` (the baseline promotion, the promotion drill and the rollback drill, with every attempt preserved) and `audit/ops/hde-epic044/wu-ops-03/` (the production dashboard update and its drift record), registered through `audit/ops/hde-epic044/00_meta/evidence_registration.json` (212 entries at the HDE-EPIC044 WU-DOC-01 base).
- Alert and dashboard definitions (WU-PR-12): `artifacts/ops/alerts/*.json`, the updater's declared `alerts` family, all eight or none.
- Release bench reports: WU-PR-13's report, parity log and transport snapshots for the first final candidate (release 2.0.1) under `artifacts/bench/`, indexed as history since release 2.0.2; the updater declares only the family of the release that `catalog/manifest.json` names ("HDE-CRD-0006 evidence" above); WU-REM-03's for the replacement final candidate under `audit/qa/hde-epic044/rem-03/`, registered by the QA file. The replacement candidate's report records `FAIL` on one check and is admitted for that image and check by the Product Owner's scoped exception.
- Nonclaims: PR evidence and Ops evidence, not QA evidence; no QA verdict, acceptance, SLO attainment, PF09 movement or closure.

## HDE-EPIC042 Separation v2 contract evidence (WU-PR-04; PR evidence, not QA)

- `audit/qa/hde-epic042/pr-04/v2_contract_evidence.txt`, with its `.path_proof.txt` sibling, is written only by `python tools/evidence/generate_hde_epic042_v2_contract_evidence.py --actor <actor>` and indexed by the updater; `--check` validates it read-only. It records the Magic-10 v2 schema mutation matrix, the catalog, caps and thresholds closure checks, the identity rows and the canonical-byte checks, run on actual bundles through `engine/config/magic10_v2_loader.py`, with the tested commit, actor, time, limitations and the AC-08 checks (HDE-SEPA007.1 to HDE-SEPA007.4). The configuration and thresholds it exercises are the labelled non-canon fixtures of `tests/fixtures/magic10_v2/`; its identity values are procedure proofs, not the cutover identity.

## HDE-EPIC043 Magic-10 v2 cut record (WU-PR-10; PR evidence, not QA)

- `audit/qa/hde-epic043/pr-10/v2_cut_record.txt`, with its `.path_proof.txt` sibling, is written only by `python tools/evidence/generate_hde_epic043_cut_record.py` and indexed by the updater; `--check` writes nothing; since release `2.0.0` was replaced it checks the record as history, against its inputs at the commit that wrote it. Computed in process at the head, it records the per-category maxima of the v2 cut with the counts behind each cut, the proof that the cut's canonical thresholds equal `math/thresholds.json`, the realized mix per category against the target mix, the pass-1-equals-pass-2 proof over a provisional root holding the labelled fixtures, the corpus digest, the new and the prior `release_id`, and the Q-02 version and timestamp (HDE-DIST008.2).

## HDE-EPIC043 Magic-10 v2 typed-bundle evidence (WU-PR-11; PR evidence, not QA)

- `audit/qa/hde-epic043/pr-11/v2_bundle_evidence.txt`, with its `.path_proof.txt` sibling, is written only by `python tools/evidence/generate_hde_epic043_v2_bundle_evidence.py --actor <actor>` and indexed by the updater; `--check` re-renders it and compares the bytes, writing nothing, and checks the actor, time and interpreter lines for shape. Computed in process at the head, it records each tested input's SHA-256 and size with one digest over them, the admitted release, both bundles validated through the executed consumer schemas, each category's backend and frontend maxima against `math/thresholds.json`, the bundles' band-edges binding, and the regeneration and `--check` commands with their exit codes (HDE-SEPA008.1 to HDE-SEPA008.3).

## HDE-EPIC043 Magic-10 v2 integration goldens and parity (WU-PR-12; PR evidence, not QA)

- `audit/qa/hde-epic043/pr-12/v2_integration_evidence.txt`, with its `.path_proof.txt` sibling, is written only by `python tools/evidence/generate_hde_epic043_v2_integration_evidence.py --actor <actor>` and indexed by the updater; `--check` compares the tested inputs, re-derives every class and compares the bytes, writing nothing, and checks the actor, time and interpreter lines for shape. Computed in process at the head on the admitted v2 release, it records each tested input's SHA-256 and size with one digest over them, and eight proof classes: the full matrix over the pinned reference corpus against the frozen baseline, AB/BA and two-run identity, pair and cache identity, UID-independence, the result schemas, the Reader v1 and v2 projections against their schemas and goldens, the failure tokens of `hdctl showcompat`, `POST /api/compat/v1` and `evaluate_pair`, and their byte parity. Seven of the classes pass, and the failure-token class discloses five of its eight rows (FT-3 to FT-7) as baseline failures. The six tools whose closed-rails failures the record once disclosed were retired by HDE-CRD-0004 S04 (`tests/retired_tests.md`); none is bound, run or asserted by it. It names the live parts, HDE-COAG003.8 and .9, as deferred (HDE-CONJ010.6).

## HDE-EPIC043 Magic-10 v2 proof family on the candidate (WU-PR-13; PR evidence, not QA)

- `audit/qa/hde-epic043/pr-13/v2_proof_family_record.txt`, with its `.path_proof.txt` sibling, is written only by `python tools/evidence/generate_hde_epic043_v2_proof_family_record.py --actor <actor>` and indexed by the updater; `--check` compares the tested inputs, re-runs the family, re-derives every line and compares the bytes, writing nothing, and checks the actor, time and interpreter lines for shape. Run at the head on the admitted v2 release, it records each tested input's SHA-256 and size with one digest over them, every item of the v2 proof family's pinned index (`tests/m10_v2/test_proof_family_index.py`) with its passing cases and refused mutations, its basis on the candidate and the release it ran against, the v2 goldens `M10-G001` to `M10-G008` in both pair orders, the fixture-configuration equality the fixture-bundle items stand on, and the non-vacuity basis (no module that holds a mutation case has a broad exception handler) (HDE-DIST008.1). The validation and the exact-source attestation of the attested head are recorded in the unit's records artifact in `amthorn78/glow-docs`, not in this repository.

## HDE-EPIC043 FERM009 observation report (WU-PR-14; PR evidence, not QA)

- `audit/qa/hde-epic043/pr-14/ferm009_observation_report.txt`, with its `.path_proof.txt` sibling, is written only by `python tools/evidence/generate_hde_epic043_ferm009_observation_report.py --actor <actor>` and indexed by the updater; `--check` compares the tested inputs, re-runs the observation and the independence basis, re-derives every line and compares the bytes, writing nothing, and checks the actor, time and interpreter lines for shape. It runs `python tools/score_distribution/score_distribution.py observation` as a subprocess from the repository root and records the command provenance (the command, its environment pins, its exit code and the SHA-256 of its stdout), each tested input's SHA-256 and size with one digest over them, the admitted release, the governed synthetic observation population with its hash and count, its independence from the reference corpus (the two seeds, no shared identity, and WU-PR-08's three owner-test nodes run at the head), the realized band mix per category, the distinct bands per pair, each category's tolerance result against 30 / 35 / 25 / 10 within 5 points, and the limit, in words, that a synthetic population cannot show how real people fall (HDE-FERM009). Aggregates only. A category beyond tolerance is a recalibration case for the Product Owner's release decision, not a failure of the record.

## HDE-CRD-0002 evidence orientation (CRD admission, Mirror labels, close-run family)

- CRD admission: a CRD is admitted by its evidence registration, `audit/qa/<crd-dir>/00_meta/evidence_registration.json`; the updater derives its QA root and key prefix from its ID, and holds no per-CRD table (HDE-EPIC044 WU-PR-01). `HDE-CRD-0001`, for example, has QA root `audit/qa/hde-crd-0001` and key prefix `audit.qa.hde_crd_0001`. The admitted CRDs are those whose registration file is present. The governed CRD publishers `publish_crd_check_family` and `publish_crd_close_run_family` refuse any CRD that no registration admits. Another CRD is admitted by adding its own registration file, with no updater edit and no test edit. Add the file to Git before running the tests: they expect the CRDs that Git tracks.
- Mirror release labels: the Machine Mirror row of a current-release capture (a path listed in the updater's `CURRENT_RELEASE_CAPTURE_PATHS`) carries `current-release capture: release <version>, release_id <sha256>` in `notes`. A capture takes the label of the release in `catalog/manifest.json` only when its owner has regenerated it, so that its bytes differ from those the Mirror last recorded. A release change alone never relabels a capture, and frozen capture-time families are not listed and keep their labels. The label is not proof that an owner ran.
- Close-run family: an admitted CRD's post-verdict close-run family is `audit/qa/<crd-dir>/close/<check_id>/primary.log` with its `primary.log.path_proof.txt` sibling, where `<crd-dir>` is the lower-case CRD ID (for example `hde-crd-0002`). Its members are exactly those validated primaries and path proofs; anything else under `close/` is refused. Each primary is rendered from one close-run check's captured command, exit code and output. Only the updater writes the family, through the Python API `publish_crd_close_run_family(config, results, *, captured_at_utc=None, coherence_verifier=None)`, inside one recoverable transaction: the given results replace the whole family, the CRD's recorded QA family must already exist, and the family never enters `qa_step_logs_manifest.json`. Index keys are `<key prefix>.close.<check_id>.primary.log`. An Epic is admitted for close by identity (HDE-CRD-0003 S13): an `HDE-EPIC<NNN>` ID whose tracked close candidate source `audit/EPIC-<NNN>_close_candidate_source.json` has `schema_version` `close_candidate_source.v2` and that `change_id`, with no table edit; its family is `audit/qa/hde-epic<NNN>/close/`, published through `publish_epic_close_run_family`. HDE-CRD-0002's close-run family, `audit/qa/hde-crd-0002/close/` (nine checks), is the first.

## HDE-EPIC037 evidence navigation

- PR-01 field sufficiency: `artifacts/vendor/hdapi_v2/hde_epic037_field_sufficiency_proof.json`, `artifacts/vendor/hdapi_v2/hde_epic037_adapter_contract.snapshot.json`, `artifacts/vendor/hdapi_v2/hde_epic037_adapter_contract_nonclaims.json`, `audit/docdeltas/hde-epic037_doc_deltas.md`, and `audit/qa/hde-epic037/00_meta/doc_deltas.md`.
- PR-02 deterministic v2 ChartResult adapter mapping: `artifacts/vendor/hdapi_v2/hde_epic037_adapter_mapping.snapshot.json`, `artifacts/vendor/hdapi_v2/hde_epic037_adapter_negative_fixtures.json`, `artifacts/vendor/hdapi_v2/hde_epic037_no_raw_payload_persistence.json`, and `artifacts/vendor/hdapi_v2/hde_epic037_public_reader_no_change.json`.
- PR-03 configured-v2 bg:resolve dry-run route/request/closed-rails/legacy-fallback evidence: `artifacts/vendor/hdapi_v2/hde_epic037_bg_resolve_v2_route_policy.snapshot.json`, `artifacts/vendor/hdapi_v2/hde_epic037_bg_resolve_request_shape.snapshot.json`, `artifacts/vendor/hdapi_v2/hde_epic037_bg_resolve_closed_rails_no_io.json`, and `artifacts/vendor/hdapi_v2/hde_epic037_bg_resolve_legacy_fallback.snapshot.json`.
- PR-04 mapped v2-to-compat evidence: `artifacts/vendor/hdapi_v2/hde_epic037_v2_to_compat_proof.json`, `artifacts/vendor/hdapi_v2/hde_epic037_v2_to_compat_two_run.json`, `artifacts/vendor/hdapi_v2/hde_epic037_v2_to_compat_pair_order.json`, and `artifacts/vendor/hdapi_v2/hde_epic037_admin_public_boundary.json`.
- OPS-01 PO-produced bounded open-rails smoke evidence: `audit/ops/hde-epic037/ops-hde-epic037-001/commands.txt`, `stdout.log`, `stderr.log`, `exit_codes.txt`, `env_presence_redacted.json`, `request_summary.json`, `result_summary.json`, `adapter_mapping_result_summary.json`, `compat_path_result_summary.json`, `failure_classification.json`, `files_sha256.txt`, and QA pointer `audit/qa/hde-epic037/ops-hde-epic037-001/ops_evidence_pointer.md`.
- PR-05 parent binding: `docs/acceptance_map_epic037.json`, `audit/qa/hde-epic037/token_evidence_matrix.md`, `audit/qa/hde-epic037/acceptance_map_viability.log`, `audit/qa/hde-epic037/parent_evidence_binding.log`, `audit/docdeltas/hde-epic037_pr05_parent_binding_doc_deltas.md`, and `audit/qa/hde-epic037/00_meta/pr05_parent_binding_doc_deltas.md`.
- Nonclaim boundary: `parent_posture=supportable_to_done` is a later-drain support statement only; EPIC037 evidence does not claim QA PASS, OPS completion by PR work, PF09 status movement/drainage, PO closeout, board update, production deployment, epic closeout, broad HumanDesignAPI v2 platform conformance, public Reader or public route/flag/payload/transport change, new HTTP home, app-side HumanDesignAPI ownership, raw secret/request/response/vendor payload persistence, or AI scope.

## Historical HDE-EPIC036 evidence navigation

- PR-01 route-policy classification: `audit/qa/hde-epic036/route_policy_decision.log`, `artifacts/vendor/hdapi_v2/bg_resolve_route_policy.snapshot.json`, `artifacts/vendor/hdapi_v2/bg_resolve_bodygraph_detail_proof.json`, `artifacts/vendor/hdapi_v2/bg_resolve_runtime_nonclaims.json`, `artifacts/vendor/hdapi_v2/bg_resolve_request_shape.snapshot.json`, and `artifacts/vendor/hdapi_v2/bg_resolve_policy_binding.snapshot.json`.
- PR-02 evidence-loop binding: `docs/acceptance_map_epic036.json`, `audit/qa/hde-epic036/token_evidence_matrix.md`, `audit/qa/hde-epic036/acceptance_map_viability.log`, `audit/docdeltas/hde-epic036_doc_deltas.md`, and `audit/qa/hde-epic036/00_meta/doc_deltas.md`.
- Route-policy posture: configured v2 bases select `unsupported_runtime_nonclaim` for `hdctl bg:resolve --source vendor` before any legacy `bodygraphs` request is constructed; non-v2 configured bases preserve explicit legacy BodyGraph fallback. Closed-rails refusal remains earlier than route-policy logic.
- Scope guardrails: this evidence supports HDE-FERM008.6 for later PF09.5 HDE Build Checklist Fermentation drainage only. It does not claim QA PASS, OPS completion, OPS execution, live vendor observation, PF09.5 status movement, HDE-FERM008 parent Done, epic closeout, full HumanDesignAPI v2 runtime conformance, public Reader change, public route/flag/payload/transport change, new HTTP home, app-side credential ownership, raw payload persistence, or AI scope.

## HDE-EPIC034 evidence navigation

- Source selection / v1 legacy isolation: `audit/qa/hde-epic034/pr-01/source_selection_check.log`, `artifacts/vendor/hdapi_v2/source_selection.snapshot.json`, and `artifacts/vendor/hdapi_v2/v1_legacy_guard.log`.
- Request shaping and auth/base-url posture: `audit/qa/hde-epic034/pr-02/request_shaping_check.log` and `artifacts/vendor/hdapi_v2/request_shaping.snapshot.json`; `HD_API_BASE_URL` owns the versioned base URL while route resources remain version-neutral.
- Response-envelope mapping and adapter boundary proof: `audit/qa/hde-epic034/pr-03/response_mapping_check.log`, `artifacts/vendor/hdapi_v2/response_mapping.snapshot.json`, `audit/qa/hde-epic034/pr-04/boundary_check.log`, and `artifacts/vendor/hdapi_v2/adapter_boundary_proof.log`.
- Closed-rails deterministic shaping/refusal and PR-06 OPS-02 binding: `audit/qa/hde-epic034/pr-05/closed_rails_check.log`, `artifacts/vendor/hdapi_v2/closed_rails_refusal.txt`, `audit/qa/hde-epic034/pr-06/ops_smoke_evidence_binding.log`, and retained OPS-02 evidence under `audit/ops/hde-epic034/ops-02/`.
- Acceptance/doc-delta anchors: `docs/acceptance_map_epic034.json`, `audit/docdeltas/hde-epic034_doc_deltas.md`, and `audit/qa/hde-epic034/00_meta/doc_deltas.md`. OPS-02 / PR-06 supports HDE-FERM008.2 only; it does not claim HDE-FERM008 parent completion, later HDE-FERM008 subtasks, full HumanDesignAPI v2 runtime conformance, public Reader changes, new HTTP homes, OPS execution by docs agents, or AI scope.

> Publication and validation order: publish once with `python tools/evidence/update_evidence_index.py`, regenerate the snapshot with `python tools/evidence/generate_evidence_index_snapshot.py`, then validate read-only with the `--check` of both, `python tools/evidence/orientation_demo.py --check`, and `ci/checks/check_mirror_schema.sh`. Compatibility orientation writes delegate to the updater. Mirror path proofs include both `sha256` and `mirror_body_sha256` for the self-record entry in `artifacts/evidence_index.jsonl`.

# Appendix-D — Evidence Index (HDE-EPIC039 current + historical pointers)

## EPIC033 contract-inventory evidence family (PR-01, not runtime conformance)
* Contract inventory artifacts: `artifacts/vendor/hdapi_v2/source_inventory.json`, `artifacts/vendor/hdapi_v2/source_inventory.md`, `artifacts/vendor/hdapi_v2/openapi_validation.log`, `artifacts/vendor/hdapi_v2/known_anomalies.md`, `artifacts/vendor/hdapi_v2/endpoint_reference.csv`, and `artifacts/vendor/hdapi_v2/contract_map.json`. Each governed artifact has a sibling `.path_proof.txt`.
* Source-cache inputs: `artifacts/vendor/hdapi_v2/source_cache/` contains the cached public documentation inputs used by the default closed-rails replay, including `v2-routes.yaml`, `v1-routes.yaml`, `api-reference.openapi.json`, `llms_txt.body`, and `llms-full.endpoint-tiers.txt`.
* Acceptance and QA pointers: `docs/acceptance_map_epic033.json`, `audit/qa/hde-epic033/token_evidence_matrix.md`, `audit/qa/hde-epic033/acceptance_map_viability.log`, `audit/docdeltas/hde-epic033_doc_deltas.md`, and `audit/qa/hde-epic033/00_meta/doc_deltas.md`.
* Generator posture: `python tools/evidence/generate_hdapi_v2_contract_inventory.py` is the governed generator; default generation is closed-rails source-cache replay. It requires `ruby` on `PATH` (it parses the OpenAPI YAML sources). Public documentation refresh uses `python tools/evidence/generate_hdapi_v2_contract_inventory.py --refresh-public-docs` with `SAFE_MODE=0` and `ALLOW_NETWORK=1`; this is not credentialed runtime vendor smoke.
* Scope guardrails: inventory only for HDE-FERM006.1 through HDE-FERM006.4; no runtime v2 request shaping, source selection, live conformance, public Reader change, open-rails vendor smoke, new HTTP home, vendor-v2-specific acceptance token, or AI scope is claimed. HDE-FERM007 and HDE-FERM008 remain follow-up/out of scope. The current inventory quarantines suspect `api-reference/openapi.json` and treats `llms.txt` / `llms-full.txt` as documentation-discovery-only context.

## EPIC031 SAFE rails evidence families (implementation slice, not close-pack)
* PR-01 provider-gate policy: `audit/qa/hde-epic031/pr-01/open_rails_policy_proof.json`, `audit/qa/hde-epic031/pr-01/retry_backoff_429_proof.json`, `audit/qa/hde-epic031/pr-01/closed_default_open_exception_rails.json`, plus supporting policy artifacts `artifacts/vendor/policies_pinned.md` and `artifacts/vendor/retry_after_parse.log`.
* PR-02 keys-only vendor log posture: `audit/qa/hde-epic031/pr-02/vendor_keys_only.sample.jsonl`, `audit/qa/hde-epic031/pr-02/vendor_rails_scope.txt`, `audit/qa/hde-epic031/pr-02/keys_only_log_redaction.json`, `audit/qa/hde-epic031/pr-02/bounded_label_observability.json`, and `audit/qa/hde-epic031/pr-02/secret_redaction_scan.log`. These are vendor-specific evidence files and are separate from historical DB-bridge artifacts under `artifacts/logs/` and `artifacts/ops/`.
* PR-03 evidence/index coherence: `audit/qa/hde-epic031/pr-03/evidence_family_map.json`, `audit/qa/hde-epic031/pr-03/safe_rails_evidence_coherence.json`, and `audit/qa/hde-epic031/pr-03/evidence_refresh.log`.
* Scope guardrails: the PR-03 coherence artifact records no new acceptance tokens, no follow-up HDAPI v2 scope implementation, no live vendor call, and no public Reader contract change.
* Path-proof discipline: each EPIC031 artifact above has a sibling `.path_proof.txt`; Index/Mirror entries are in `docs/evidence/INDEX.json` and `artifacts/evidence_index.jsonl`.
* Repo-supported validation references include `ci/jobs/rails_closed_refusal.yml`, `ci/jobs/rails_open_conformance.yml`, `ci/jobs/logs_keys_only_redaction.yml`, `python tools/evidence/generate_epic031_pr02_log_posture.py --check`, `python tools/evidence/generate_epic031_pr03_evidence_coherence.py --check`, `python tools/evidence/update_evidence_index.py --check`, `python tools/evidence/orientation_demo.py --check`, `python tools/evidence/validate_evidence_paths.py`, `ci/checks/check_mirror_schema.sh`, `ci/checks/check_evidence_index_hash.sh`, and `python tools/evidence/check_lf_endings.py`.

## EPIC030 PR-slice evidence families (implementation closure, not close-pack)
* PR-01 normalization: `audit/qa/hde-epic030/pr-01/zero_weight_handoff.json`, `audit/qa/hde-epic030/pr-01/invalid_viewer_prefs.log`, `audit/qa/hde-epic030/pr-01/normalization_canonical_compare.log`
* PR-02 dev sampler harness: `audit/qa/hde-epic030/pr-02/dev_sampler_http_headers.txt`, `audit/qa/hde-epic030/pr-02/dev_sampler_http_body.json`, `audit/qa/hde-epic030/pr-02/dev_sampler_seed_only.json`, `audit/qa/hde-epic030/pr-02/dev_sampler_two_run_identity.json`
* PR-03 compat bindings: `audit/qa/hde-epic030/pr-03/category_order_binding.log`, `audit/qa/hde-epic030/pr-03/compat_identity_binding.log`, `audit/qa/hde-epic030/pr-03/compat_parity_binding.log`
* PR-04 band-threshold/tuning bindings: `audit/qa/hde-epic030/pr-04/band_edges_binding.log`, `audit/qa/hde-epic030/pr-04/band_thresholds_diff.json`, `audit/qa/hde-epic030/pr-04/band_thresholds_identity_hash.txt`. The identity-hash file hashes placeholder-era captures and is kept as written, as history; the real-path tuning-run identity is `audit/qa/hde-epic042/pr-01/tuning_identity_hash.txt` (HDE-EPIC042 WU-PR-01), written by `tools/evidence/generate_hde_epic042_tuning_identity_hash.py`.
* PR-05 category-framework closure: `audit/qa/hde-epic030/pr-05/per_channel_mechanics.json`, `audit/qa/hde-epic030/pr-05/category_canonical_compare.log`, `audit/qa/hde-epic030/pr-05/category_framework_binding.log`
* Path-proof discipline: each EPIC030 PR-slice artifact above has a sibling `.path_proof.txt`; index/mirror entries are in `docs/evidence/INDEX.json` and `artifacts/evidence_index.jsonl`.

## Historical EPIC027 QA ledger and close-pack (not EPIC030 outputs)
* Acceptance map: `docs/acceptance_map_epic027.json`
* Token matrix: `audit/qa/hde-epic027/token_evidence_matrix.md`
* Acceptance-map viability: `audit/qa/hde-epic027/acceptance_map_viability.log`
* Per-check logs: `audit/qa/hde-epic027/checks/<check_id>/primary.log`
* Close-pack artifacts: `audit/EPIC-027_MANIFEST.json`, `audit/EPIC-027_close_report.md`

## Endpoint catalog + A7 proofs (/reader)
* Endpoint catalog: `docs/ENDPOINTS_CATALOG.json`, `docs/ENDPOINTS_CATALOG.json.sha256`
* Env-gate proof: `artifacts/proofs/endpoints_env_gate_proof.log`
* Success headers: `artifacts/proofs/success_get.txt`, `artifacts/proofs/success_head.txt`
* 304 posture: `artifacts/proofs/success_304.txt`
* Writer/error posture: `artifacts/proofs/success_writers_errors.txt`
* Encoding invariance: `artifacts/proofs/success_encoding_invariance.txt`
* Proof generator: `tools/evidence/generate_a7_transport_proofs.py`, which writes the proofs and the Endpoint Catalog only when `HDE_WRITE_A7_PROOFS=1` is set; `--check` compares them without writing. `tests/http/test_reader_a7_transport.py` tests the transport and writes nothing.

## Conjunction CLI artifacts (EPIC026)
* Pair fixtures and captures: `artifacts/audit/cli/pair.json`, `artifacts/audit/cli/pair_ba.json`, `artifacts/audit/cli/showcompat_ab.json`, `artifacts/audit/cli/showcompat_ba.json`
* Determinism/parity logs: `artifacts/audit/cli/ab_ba_compare.log`, `artifacts/audit/cli/two_run_identity.log`, `artifacts/audit/cli/det1_compare.log`
* Sidecar artifact: `artifacts/cli/abba_sidecar.json` (plus `.sha256` + `.path_proof.txt`)

## Compat identity-hash + writer/readback artifacts (EPIC027)
* Compat identity hash: `artifacts/compat/identity_hash.txt`, a placeholder-era capture kept as history, not current proof. The real-path compat-body identity per tuning run is `audit/qa/hde-epic042/pr-01/tuning_identity_hash.txt`.
* Writer readback log: `artifacts/writer/conjunction_write_readback.log`
* Writer summary: `artifacts/writer/conjunction_writer_summary.json`
* Generator posture: `python tools/evidence/generate_conjunction_writer_evidence.py` requires explicit open rails from the caller (`SAFE_MODE=0` and `ALLOW_NETWORK=1`) when resolver/provider acquisition is needed.

## CLI installability/help/version artifacts (EPIC027)
* Installability summary: `artifacts/cli/install/installability_summary.json`
* Entrypoints proof: `artifacts/cli/install/entrypoints.txt`
* Help captures: `artifacts/cli/help/hdctl_help.txt`, `artifacts/cli/help/showcompat_help.txt`
* Generator: `python tools/cli/generate_cli_conformance_artifacts.py`

## CLI showcompat capture + guards
* Showcompat stdout bytes: `artifacts/cli/showcompat/stdout.json`
* Showcompat stdout sha256: `artifacts/cli/showcompat/stdout.json.sha256`
* Showcompat args/env record: `artifacts/cli/showcompat/args.json`
* Serializer guard log: `artifacts/cli/guards/serializer_grep_guard.log`

## Production times and the bounded proof refresh (HDE-CRD-0005 WU-PR-16)

`produced_at_utc` in a path proof and in every Mirror row of its path is one identical `YYYY-MM-DDThh:mm:ssZ` string: when the evidence for the current bytes was produced. `mtime_utc` is separate capture provenance and is never compared with a checkout's file times.

**What both checks refuse.** `python tools/evidence/update_evidence_index.py --check` and `ci/checks/check_mirror_schema.sh` apply the rule with separate code. Each exits nonzero, naming the artifact key, path and field and no payload value, when:

* a payload's own generation time is later than its production time (equal is valid);
* a family that must state its generation time omits it, repeats it, or states something that is not a UTC time;
* a Mirror row and the path proof carry different production strings.

A payload's own generation time is `$.generated_at_utc`, or `$.provenance.generated_at_utc` in a bench report. A schema that declares the field, and a time quoted from another artifact below the root, are not generation times. A record that states none is judged on its other checks. Limit: neither check compares the times inside step logs, `actions.log` files, run records or checksum lists; the updater does that only when it writes a binding, so older records with that fault stay as they are and are not certified by a passing check.

**How a write chooses the time.** An intact, valid binding is kept byte for byte. For a new, changed or invalid one the updater uses the recorded event time where the evidence is an event record (an evidence registration's `produced_at_utc`, or the live vendor ABBA proof) and otherwise reads the clock once for the whole run. It takes no time from the proof it replaces, from Git, from a file time or from a constant. It refuses, writing nothing, a time earlier than one the record states about itself: a PF27 step-log header's `timestamp_utc`, any `actions.log` line, `run.time_utc`, a doc delta's `captured_at_utc`, a JSON record's own time fields at its root, or, for a checksum list, such a time in a file it lists. A fixed time in an updater row describes the bytes it was recorded with; the row loses it when those bytes change. In an isolated release build a valid later proof is kept, and a new binding takes the cut time or is refused.

**Refreshing a proof proven stale.** When the bytes and digests are right but a proof's time is proven wrong, no ordinary run replaces it. Name it in a JSON request kept outside the repository and run, under closed rails:

```bash
python tools/evidence/update_evidence_index.py --refresh-proofs /tmp/refresh-request.json
```

```json
{"entries":[{"artifact_keys":["epic038.pr02.reader_cli_ab"],"path":"audit/gates/parity/reader_cli/ab.json","primary_sha256":"<sha256sum of the file>","prior_proof_sha256":"<sha256sum of its .path_proof.txt>"}]}
```

* `artifact_keys` is the sorted list of every key the Human Index has for the path. An optional `orientation` member holds one entry of the same shape for `audit/gates/topology/orientation_demo.txt`; no other skeleton file is accepted.
* The updater refuses the whole set, writing nothing, when any path, key set, digest or stored binding differs, or when the record's time is a registered event: correct that in its registration file. It takes no time from the request.
* It is one ordinary write run, so it also applies every other pending change; it restores the tree if anything fails. Regenerate the snapshot after it.
* The same request does not run twice, because the proof it names is gone. To confirm a completed refresh, give each entry the digest of the proof the run wrote and `"already_corrected":true`; the run then writes nothing.

## Canonical JSON gate (closed rails)
* Gate runner: `python tools/evidence/run_canonical_json_gate.py` (`--check-only` available for read-only validation)
* Check log: `audit/gates/json_gate/canonical/json_gate_check_log.ndjson`
* Compare log: `audit/gates/json_gate/canonical/json_gate_compare_log.ndjson`
* Structured record: `audit/gates/json_gate/canonical/json_gate_structured_record.json`
* The records' and logs' content time is fixed (`GATE_CAPTURED_AT_UTC`), so identical inputs give identical bytes. It is not their proofs' production time: a write run binds a changed file at the real UTC time and keeps a valid proof.
* All gate artifacts have co-located `.path_proof.txt` siblings. `--check-only` compares the output bytes, not the path proofs, which the updater's `--check` and the Mirror check validate. Read-only validation uses `python tools/evidence/run_canonical_json_gate.py --check-only` as stage 03 of the generic release-sanity pipeline when the change-aware release lane applies; `.github/workflows/ci.yml` has no standalone step named “Run canonical JSON gate (closed rails).” The legacy catalog check report remains at `audit/gates/canonical_json/json_canonical_check.log`.

## Evidence index snapshot gate (closed rails)
* Gate runner: `python tools/evidence/generate_evidence_index_snapshot.py` (use `--check` for read-only validation)
* Snapshot artifact: `audit/gates/evidence_index_snapshot/evidence_index_snapshot.json`
* Path proof: `audit/gates/evidence_index_snapshot/evidence_index_snapshot.json.path_proof.txt`
* Order: it binds the Human Index and Mirror digests and is not indexed itself, so run it last, after the updater. CI's evidence lane runs its `--check`, which fails after any later Index or Mirror change until the generator runs again.
* Validation behavior: RFC3339 UTC validation for `generated_at_utc`, and non-object JSONL lines in the mirror fail validation (see `python -m pytest tests/evidence/test_evidence_index_snapshot.py`).

## Evidence-paths + LF endings gates
* Path validation runner: `python tools/evidence/validate_evidence_paths.py`
* LF endings runner: `python tools/evidence/check_lf_endings.py`
* QA logs: `audit/qa/hde-epic027/checks/gate_evidence_paths_validation/primary.log`, `audit/qa/hde-epic027/checks/gate_lf_endings/primary.log`

## Arrays-as-sets evidence
* Report artifact: `artifacts/canonical/arrays_as_sets_report.log`
* Generator: `python tools/evidence/generate_arrays_as_sets_report.py`
* Proof test: `python -m pytest tests/compare/test_arrays_as_sets.py`

# Appendix-D — Evidence Index (EPIC-022)

## Close-pack and acceptance bindings
* Close-pack artifacts are complete: `audit/EPIC-022_MANIFEST.json`, `audit/EPIC-022_close_report.md`, `audit/qa/hde-epic022/token_evidence_matrix.md`, `docs/acceptance_map_epic022.json`.
* Env pins and current sanity pipeline authority: `audit/gates/determinism/env_pins.log` (+ `.path_proof.txt`), `audit/gates/sanity_pipeline/sanity_pipeline.log` (+ `.path_proof.txt`). `artifacts/sanity/sanity.log` remains only as historical, unbound close-pack material and is not refreshed.

## CLI stream discipline and showcompat capture (D2)
* Deterministic capture generator: `tools/cli/generate_showcompat_artifacts.py`
* Stdout bytes: `artifacts/cli/showcompat/stdout.json`
* Stdout sha256 sidecar: `artifacts/cli/showcompat/stdout.json.sha256`
* Args/env record: `artifacts/cli/showcompat/args.json`
* Evidence Index + sentinel: `docs/evidence/INDEX.json`, `docs/evidence/INDEX.sha256`
* Machine mirror: `artifacts/evidence_index.jsonl`

## Error-envelope parity and env pins (D1)
* Env pins gate: `ci/checks/check_env_pins.sh`; log and proof under `audit/gates/determinism/env_pins.log` and `.path_proof.txt`
* Failure captures: `parity/errors_reader_cli.<scenario>.{cli.txt,http.json}` for `invalid_json`, `invalid_viewer_prefs`, `db_unavailable` and `vendor_attempt_closed_rails` (all with `.path_proof.txt` siblings). The first three pairs have equal codes; the last is two different refusals
* CLI/Reader error parity harness: `tests/cli/test_errors_parity.py::test_http_and_cli_parity` validates all four scenarios
* Acceptance scaffolding: `docs/acceptance_map_epic022.json`, `audit/qa/hde-epic022/token_evidence_matrix.md`, `audit/EPIC-022_MANIFEST.json`, `audit/EPIC-022_close_report.md`

## /internal/version identity bundle (D3)
* Body and sha sidecar: `artifacts/ops/internal_version/body_get.json`, `artifacts/ops/internal_version/body_get.sha256`
* Headers: `artifacts/ops/internal_version/headers_get.txt`, `artifacts/ops/internal_version/headers_head.txt`, `artifacts/ops/internal_version/headers_cond_if_none_match.txt`, `artifacts/ops/internal_version/headers_cond_if_modified_since.txt`
* Two-run identity log: `artifacts/ops/internal_version/two_run_identity.log`
* Freeze-Pack SoT and schema: `catalog/manifest.json` (top-level keys exactly `root`, `version`, `built_at_utc`, `files`, `build_commit`, `emitter_sha256`; no self-listing) with canonical bytes (UTF-8, ASCII-sorted keys, compact separators, one trailing `\n`); `release_id = sha256(canonical_bytes(catalog/manifest.json))`.
* Historical evidence-only copies, not identity inputs: `artifacts/math/freeze_pack_manifest.json`, a copy of release `1.0.0`'s manifest that no longer equals the SoT, and `artifacts/math/manifest_snapshot.json`, a snapshot that wraps a manifest with its `release_id` and time. Alternate manifest-like artifacts must be quarantined under different names/paths.
* Supporting identity artifacts (must exist and be non-empty): `artifacts/math/release_id.txt`, `artifacts/math/release_id_recompute.log`, `artifacts/math/checksums_audit.log`, `artifacts/math/manifest_snapshot.json`, `artifacts/proofs/env_pins.txt`.
* Validation entrypoints (closed rails; Python entrypoints in CI): `python scripts/release_id_recompute.py --check-manifest-only` is the only source check; it validates the canonical manifest's schema and bytes and every declared input's bytes and size, and writes nothing. `python ci/checks/check_release_identity.sh` runs the same manifest-only check, and `python tools/evidence/run_sanity_pipeline.py` runs it alongside other deterministic checks. Derived release evidence is built and verified only in the external attestation: `python tools/evidence/build_release_attestation.py --output <external-empty-directory> --require-clean`, then `--verify` on that directory. The recompute script's full derived-output mode is retired (HDE-CRD-0004, S07) and refuses with a message naming `--check-manifest-only`.
* The seven `artifacts/ops/internal_version/` files above and `artifacts/proofs/env_pins.txt` have `.path_proof.txt` siblings and are indexed in `docs/evidence/INDEX.json` / `artifacts/evidence_index.jsonl`. `catalog/manifest.json` and the `artifacts/math/` files above have neither.
* Known canon mismatch: PF20 references a provenance note for D3, while implementation follows the PF10 posture via the governed two-run/coupling log as the provenance proof.

# Appendix-D — Evidence Index (EPIC-021)

## Registry report and sanity pipeline
* `artifacts/registry/registry_report.json` (generated by `tools/generate_registry_report.py`)
* `artifacts/registry/registry_report.json.path_proof.txt`
* `audit/gates/sanity_pipeline/sanity_pipeline.log`
* `audit/gates/sanity_pipeline/sanity_pipeline.log.path_proof.txt`
* Historical material only: `artifacts/sanity/sanity.log` (+ `.path_proof.txt`) is not refreshed and is not indexed as `sanity.pipeline.log`.
* Evidence Index + sentinel: `docs/evidence/INDEX.json`, `docs/evidence/INDEX.sha256`
* Machine mirror: `artifacts/evidence_index.jsonl`

## QA harness (EPIC021)
* QA_ROOT bootstrap: `audit/qa/hde-epic021/test_tooling_bootstrap.log`
* Per-run bootstrap log: `audit/qa/hde-epic021/<run-id>/D0_bootstrap.log`
* QA step manifest: `audit/qa/hde-epic021/qa_step_logs_manifest.json`
* Acceptance-map viability: `audit/qa/hde-epic021/acceptance_map_viability.log`
* Token evidence matrix: `audit/qa/hde-epic021/token_evidence_matrix.md`

# Appendix-D — Evidence Index (EPIC-020)

## Error envelopes and parity
* `errors/` canonical error envelopes (typed tokens, `error_v1` schema)
* `parity/` error parity harness outputs and schema checks

## Presenter identity
* `artifacts/presenter/showcompat_ab.bytes` (AB)
* `artifacts/presenter/showcompat_ba.bytes` (BA)
* `artifacts/presenter/reader_cli_parity.bytes`
* `artifacts/presenter/showcompat_identity_summary.json`
* `artifacts/presenter/preimage_recompute.log`

## Internal identity (`/internal/version`)
* `artifacts/ops/internal_version/body_get.json`
* `artifacts/ops/internal_version/body_get.sha256`
* `artifacts/ops/internal_version/headers_get.txt`
* `artifacts/ops/internal_version/headers_head.txt`
* `artifacts/ops/internal_version/two_run_identity.log`
* `artifacts/math/release_id.txt`

## Rails and env pins
* `audit/gates/determinism/env_pins.log`
* EPIC020 QA checklist: `docs/QA_CHECKLIST_EPIC020.md`

# Appendix-D — Evidence Index (EPIC-017)

## Close-out artifacts
* Manifest: `audit/EPIC017_MANIFEST.json` (token→artifact map)
* Close report: `audit/EPIC017_close_report.md`
* Acceptance map: `docs/acceptance_map_epic017.json`
* PF doc-deltas: `audit/docdeltas/` (PF09, PF10, PF12, PF14, PF19, PF20, PF04)

## Canonical compatibility & ordering
* `artifacts/cli/summary.json`, `artifacts/cli/ab.json`, `artifacts/cli/ba.json`
* `artifacts/cli/reader_cli_parity.bytes` (parity harness)
* `artifacts/cli/preimage_recompute.log`
* `artifacts/engine/order/props_total_order.log` (deterministic ordering)
* `artifacts/engine/order/abba_identity.bytes`

## Registry and evidence ledger
* `artifacts/registry/registry_report.json`
* `artifacts/evidence_index.jsonl` (machine mirror self-record)
* `topology.orientation_demo` at `audit/gates/topology/orientation_demo.txt` (path-proof exemplar; proof companion `audit/gates/topology/orientation_demo.txt.path_proof.txt`)

---

# Appendix-D — Evidence Index (EPIC-011)

## Historical bridge adapter evidence
* `artifacts/db_bridge/adapter_selection.snapshot.json` — historical; does not prove current runtime support.
* `artifacts/db_bridge/health.json` — historical; does not prove current runtime support.
* `artifacts/db_bridge/root.json` — historical; does not prove current runtime support.
* `artifacts/db_bridge/query_select_1.json` — historical; does not prove current runtime support.

## Historical bridge-era DB posture & rails-open scope
* `artifacts/db/introspect.search_path.json` — historical; not current direct posture.
* `artifacts/db/introspect.grants.json` — historical; not current direct posture.
* `artifacts/db/introspect.fingerprint.json` — historical; not current direct posture.
* `artifacts/engine/db_adapter.version.json` — historical bridge-era adapter capture.
* `artifacts/engine/db_adapter.search_path.json` — historical bridge-era adapter capture.
* `artifacts/engine/db_adapter.fingerprint.json` — historical bridge-era adapter capture.
* `artifacts/logs/keys_only.sample.jsonl` — historical bridge HTTP log sample.
* `artifacts/ops/rails_open_scope.txt` — historical bridge-era scope summary.

These labels describe the currently checked-in bytes and their capture-time meaning. The current source paths `scripts/db_adapter/capture_adapter_introspection.py` and `scripts/ops/capture_rails_open_scope.py` have been converted to direct psycopg only, but that source conversion does not relabel or refresh the historical bytes listed above. PR-06R-A validates the converted tooling with fixtures and does not execute an open-rails database capture.

The historical HDE-EPIC038 contract is recorded by direct-only tooling under
`tools/evidence/generate_hde_epic038_direct_db_selection.py` and
`schemas/hde_epic038_direct_db_selection.v1.json`, with the tracked primary at
`artifacts/runtime/direct_db_selection.snapshot.json`. The historical OPS-03 packet
lives under `audit/ops/hde-epic038/ops-03/` and remains interpretable through
`tools/evidence/hde_epic038_ops03.py`; it records bounded read-only direct
PostgreSQL posture but is not a current release-admission input. These records do not establish QA PASS, PF09 movement,
supportability by themselves, production deployment, or epic closeout.


## Historical HDE-EPIC038 Distillation evidence orientation
* `artifacts/runtime/direct_db_selection.snapshot.json` — direct-only `DATABASE_URL`/`psycopg` selection and retired-key pre-I/O refusal evidence.
* `artifacts/audit/env/env_snapshot.json` — environment snapshot `schema: v3`; deterministic rails and config-key presence only, no secret values.
* `artifacts/architecture/architecture_snapshot.keys_only.json` — governed HDE-EPIC038 keys-only architecture snapshot, written only by `tools/evidence/generate_architecture_snapshot.py`; it is current for a commit only when that tool's `--check` exits 0 on the commit, which CI checks whenever the product or evidence lane is selected, and DDL identity claims stay limited to `hde.ddl_identity_projection.v1`.
* `artifacts/bodygraph/v2_mapped_cache/` — bounded configured-v2 mapped-cache local evidence for explicit upsert, mapped-payload-only write/read-back, idempotence, closed-rails zero I/O, legacy fallback, and production-like refusal.
* `audit/ops/hde-epic038/ops-02/` — retained historical bounded mapped-cache OPS packet; not a current release-admission input.
* `audit/ops/hde-epic038/ops-03/` — retained historical bounded read-only direct PostgreSQL OPS packet; not a current release-admission input.
* `audit/gates/sanity_pipeline/sanity_pipeline.log` — current fifteen-stage generic release-sanity log; final attestation admission uses PF12's canon-owned v1 compatibility value `PR06R_B_FINAL_PASS` only when exact-source verification and all stages pass. That wire value is not a QA, acceptance, PF09, OPS, deployment, or closeout claim.

## Env-matrix (selection-only)
* `artifacts/runtime/env_matrix.snapshot.json`
* `artifacts/runtime/env_matrix.diff.json`
* `artifacts/runtime/env_matrix.prev.json`

## Indices & proofs (PF12)
* `docs/evidence/INDEX.json`
* `docs/evidence/INDEX.sha256`
* `artifacts/evidence_index.jsonl`
* `*.path_proof.txt` siblings for every governed artifact

## Ops rails refusal (historical)
* `artifacts/ops/rails_refusal_proof.txt`
* `artifacts/ops/no_io_guard.txt`

## Aux Narrative (EPIC-010)
* `audit/gates/narratives/keys_10x4.table.json`
* `tests/transport/headers/aux_text_200.snap`
* `tests/transport/headers/aux_suppression_200.snap`

## QA Runs (EPIC-009)
* `artifacts/qa/epic009_precommit_report.json`

---

# Appendix-D — Evidence Index (EPIC-007)
## Step6
* `artifacts/epic007/ACCEPTANCE_NOTE.txt` — bytes: 79, sha256: 29567dac1cba71373a9eaa3125e4bce8118b4e62f8e94469317fecc229c6d2a0, added_in: EPIC007/Step6
* `artifacts/epic007/CLOSE_NOTE.txt` — bytes: 295, sha256: 911e6bfe3618a427f9602f34f75c9539b2aa15fc17d02642be7a41b3725d18a3, added_in: EPIC007/Step6

## Admin-QA
* `artifacts/admin/qa/M10_AB.json` — bytes: 1672, sha256: 2a6d96226a71c600b1d7eb38f4830d114fc6580f36cd41724576bcd2b7b84f09, added_in: EPIC007/Admin-QA
* `artifacts/admin/qa/M10_BA.json` — bytes: 1672, sha256: d5f9955ad726086e469d9c5bc4fb086edf11e0016ad568c0054a5e8f68a0ca02, added_in: EPIC007/Admin-QA
* `artifacts/admin/qa/Composite_AB.json` — bytes: 1348, sha256: 361211e377e35e5d1257b99fc3692dbe9aa0186226839b356fd32dfa82266695, added_in: EPIC007/Admin-QA
* `artifacts/admin/qa/M10_scores.csv` — bytes: 662, sha256: cbe5f03db6a914ecf2d6cd597a530fb4ffc7eb330826019ea3e207f705ea5c5e, added_in: EPIC007/Admin-QA
* `artifacts/admin/qa/public_reader_AB.json` — bytes: 314, sha256: cd9c054901e6dec7b8d92ad9a03ab8f4c9ee8f0220c4b4d191eca6ca50b2864e, added_in: EPIC007/Admin-QA
* `artifacts/admin/qa/public_reader_BA.json` — bytes: 314, sha256: cd9c054901e6dec7b8d92ad9a03ab8f4c9ee8f0220c4b4d191eca6ca50b2864e, added_in: EPIC007/Admin-QA
* `artifacts/admin/qa/public_cli_AB.json` — bytes: 314, sha256: cd9c054901e6dec7b8d92ad9a03ab8f4c9ee8f0220c4b4d191eca6ca50b2864e, added_in: EPIC007/Admin-QA
* `artifacts/admin/qa/public_cli_BA.json` — bytes: 314, sha256: cd9c054901e6dec7b8d92ad9a03ab8f4c9ee8f0220c4b4d191eca6ca50b2864e, added_in: EPIC007/Admin-QA
* `artifacts/admin/qa/M10_AB.idempotence.sha256` — bytes: 65, sha256: f3c76a76460bcea5145fe3bf09b224a5c9257912cdb5e0f8bae97e13845cc1ef, added_in: EPIC007/Admin-QA
* `artifacts/admin/qa/M10_BA.idempotence.sha256` — bytes: 65, sha256: f3c76a76460bcea5145fe3bf09b224a5c9257912cdb5e0f8bae97e13845cc1ef, added_in: EPIC007/Admin-QA

## Step5
* `proofs/AB_BA_PARITY.txt` — bytes: 16, sha256: 7a7771ab8f5279a3bcde8b103d6ecaddd01a342b1c7dc870f5479aee894a00dd, added_in: EPIC007/Step5
* `proofs/TWO_RUN_IDENTITY.txt` — bytes: 20, sha256: b171a2d116394deebe5518f5f22c56b9073e681ae02dea22d3962f0873d408de, added_in: EPIC007/Step5

## Step3
* `artifacts/m10/thresholds_edge_cases.txt` — bytes: 471, sha256: 4279a194ff980dd90a95aff371fff26b0ce518e28bb53292972fc7d6b16a3fe2, added_in: EPIC007/Step3

## Step4
* `proofs/HELP_OK.txt` — bytes: 37, sha256: 644df560f3493b7f39888a6736f1b2a4592c55242c90da98d2be8b9a726adbd7, added_in: EPIC007/Step4
* `proofs/SERIALIZER_GUARD.txt` — bytes: 18, sha256: eaaa46f94c37817dc93a7d6e831c0a9bb32227053b6d67fd69344e5bf7a2a636, added_in: EPIC007/Step4
* `proofs/SUCCESS_SHAPE.txt` — bytes: 28, sha256: 1f3e4ca57e3515506702dfdad8610a406f7a33d39abbacb3c1067fe659056676, added_in: EPIC007/Step4
* `proofs/READER_CLI_PARITY.txt` — bytes: 28, sha256: de5004f9eaceae9f195410efbc3dcb70f5a4711a702afda7876adc649c4b231a, added_in: EPIC007/Step4

## Step2B
* `catalog/magic10_caps.json` — bytes: 900, sha256: ecd1f536717fc8ff32cd30cde7a2e6164a58effdd1c63ba67429985cba61b05b, added_in: EPIC007/Step2B
* `catalog/magic10_seeds.json` — bytes: 357, sha256: 446ca6dcbe3d25286e40f9acbac6f492d36eb7416280f0c29a3ff43cacac5b45, added_in: EPIC007/Step2B
* `catalog/manifest.json` — bytes: 1000, sha256: 47f42d29fb4e1196691f3dae28cfc0fa04ce5504e2511cd27eca9e325fe88921, added_in: EPIC007/Step2B
* `artifacts/math/release_id.txt` — bytes: 65, sha256: 7810de3f2201a8f30874af3dc2ac226a1ef13f2a75b64c3a1a2c7c97a72c867e, added_in: EPIC007/Step2B

## Step2A
* `catalog/magic10.json` — bytes: 124, sha256: ef4ec8dd591294f15ca870f038678116b7932782023301fd8885b1a870b07e64, added_in: EPIC007/Step2A
* `math/thresholds.json` — bytes: 82, sha256: 2148630897b32d037ce244a8602a5d8c811441d21c0ad47be9ebb1379d1d9185, added_in: EPIC007/Step2A

# Appendix-D — Evidence Index (EPIC-006)
**Transport — `/internal/version` (headers-only proofs)**
* `artifacts/proofs/internal_version_headers.json`
* `artifacts/proofs/internal_version_headers.txt`
**CLI proofs**
* `artifacts/proofs/cli_install.txt`
* `artifacts/proofs/cli_implemented_set.txt`
* `artifacts/proofs/cli_grep_guard.txt`
* `artifacts/proofs/cli_reader_parity.txt`
**QA artifacts**
* `artifacts/qa/cli/pair.reader.json`
* `artifacts/qa/cli/pair.reader.json.sha256`
* `artifacts/admin/qa/pair.left.bodygraph.json`
* `artifacts/admin/qa/pair.left.bodygraph.json.sha256`
* `artifacts/admin/qa/pair.right.bodygraph.json`
* `artifacts/admin/qa/pair.right.bodygraph.json.sha256`
* `artifacts/admin/qa/pair.composite.bodygraph.json`
* `artifacts/admin/qa/pair.composite.bodygraph.json.sha256`
* `artifacts/admin/qa/pair.compat.proof.json`
* `artifacts/admin/qa/pair.compat.proof.json.sha256`
**Mechanics**
* `artifacts/mech/constants_snapshot.json`
* `artifacts/mech/ordering_examples.jsonl`
* `artifacts/mech/identity_hash.txt`
**Identity & Math**
* `artifacts/identity/service_identity.json`
* `artifacts/math/release_id.txt`
* `artifacts/math/release_id_recompute.log`
* `artifacts/identity/emitter_sha256.txt`
**Database (present but out of scope)**
* `artifacts/db/conn_env.txt`
* `artifacts/db/attempts.json`
* `artifacts/db/check_schema.txt`
* `artifacts/db/grants.txt`
* `artifacts/db/rw_smoke.txt`
* `artifacts/db/read_guards.txt`
* `artifacts/db/check_constraints.txt`
* `artifacts/db/partition_plan.txt`
* `artifacts/db/ddl_applied.sql`
* `artifacts/ddl/DDL_BASELINE.sql`
**Ops pins**
* `artifacts/validation/service_cmd.txt`
* `artifacts/prod/exposure_note.md`

---

# Appendix-D — Evidence Index (EPIC-005, historical)

**Transport — `/internal/version`**

* `artifacts/headers/internal_version_200.txt`
* `artifacts/headers/internal_version_head.txt`
* `artifacts/headers/internal_version_if_none_match.txt`
* `artifacts/headers/internal_version_override_denied.txt`

**Identity & Math**

* `artifacts/identity/service_identity.json`
* `artifacts/math/release_id.txt`
* `artifacts/math/release_id_recompute.log`
* `artifacts/identity/emitter_sha256.txt`

**Database**

* `artifacts/db/ddl_applied.sql`
* `artifacts/db/check_schema.txt`
* `artifacts/db/check_constraints.txt`
* `artifacts/db/partition_plan.txt`
* `artifacts/db/grants.txt`

**Ops pins**

* `artifacts/validation/service_cmd.txt`
* `artifacts/prod/exposure_note.md`
