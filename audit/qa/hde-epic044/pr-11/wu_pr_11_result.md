# HDE-EPIC044 WU-PR-11 — PR result record: release runbook by digest and the smoke tool's drill checks

- Change: HDE-EPIC044 (EPIC). Work unit: WU-PR-11 (Coagulation; Subtasks HDE-COAG003.10 and HDE-COAG003.4 "advances", as the Plan maps them; status nonclaim). Requirements R-14 (repository part) / AC-14's procedure and verification tool, and R-13 / AC-13's runbook row.
- Plan: `docs/ephemeral/HDE-EPIC044-WU-PR-11-pr-implementation-plan-v1.0.md` in `amthorn78/glow-docs`; the Product Owner gave Proceed on it. Instruction: `docs/ephemeral/HDE-EPIC044-WU-PR-11-pr-instruction-v1.0.md`.
- Base: `adbf0af6f56333a1202b5b2d90f3be52d1bf656e`. Tested head: `c6ccbad5dcaf29e32267c22517e5964590ce6adf`, the implementation with its tests, documentation and the updater's outputs (10 files, +782 −100).
- This record is written in the evidence commit that follows the tested head and carries no hash of its own commit. The PR-30 result in `amthorn78/glow-docs` maps this record's SHA-256 to the tested head and holds the hosted CI results.
- Local interpreter: CPython 3.12.3, installed by `AGENTS.md`'s readiness rule (`INSTALLED_SET_OK:subset:17`; pytest 8.4.2); closed rails `LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0 APP_ENV=dev PYTHONDONTWRITEBYTECODE=1`. `release_id` `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70`, unchanged (INV-2).
- Nonclaims: no drill, deployment, Ops action, platform setting, registry or database operation; no A3, A4 or A7 result and no A7 decision (Q-03); no QA verdict, acceptance token, PF09 status movement or closure. AC-14 is observable only when WU-OPS-02's drills run.

## 1. What the artifacts do now

- **`docs/runbooks/build_verify_release_rollback.md`** (21,990 bytes; SHA-256 `00e8a3396ba4b2c9f9be7ec0f2fbbf59199e3c306c95f6fcd443a0bc7975f181`; base `1c0232b435f59fcf2a384549fc514e50f5dca7688c427262c448379614f64e75`) states the release procedure by image digest (HDE Governance §5.2):
  - build once: `.github/workflows/image-build.yml` builds, verifies and, on `main`, publishes one image per commit with its release metadata record (`release_metadata.json`, artifact `release-metadata-<source commit>`, 90 days);
  - verify the candidate in staging by digest; promote the same digest to production without rebuild; record the artifact identity and the served `release_id` separately;
  - roll back by redeploying the recorded last-known-good image by digest, verifying the restored `release_id`; without the exact image, no rollback is claimed;
  - the platform's own rollback (prior successful image and custom variables within 120 hours, database and volumes not restored, never exercised) is stated as the time-limited fallback for the first promotion only, the baseline's, which has no digest-addressed last-known-good;
  - the pointer-flip pattern, by title: the pointer is the service's image reference, flipped by digest; `release_id` is verified, never used to select (CC-1).
- **`scripts/ops/post_deploy_smoke.py`** gains four requests and four checks:
  - H-10 and H-11: `GET` and `HEAD` of `/healthz` and `/readyz`; 200, the canonical v2 body (status `ok`; for readiness the four flags true), `no-store`, the JSON content type, no ETag, HEAD parity; a `not_ready` or `stopping` body fails with fixed words;
  - H-12: the `release_id` of the canonical `/internal/version` body equals the release metadata record's;
  - H-13: the deployed digest equals the digest of the record's `image`;
  - `--release-metadata` and `--deployed-digest`, optional and given together; without them H-12 and H-13 are `NOT_RUN` and the run is `INCOMPLETE`, exit 7;
  - five precondition refusals: `IDENTITY_INPUTS_INCOMPLETE`, `RELEASE_METADATA_UNREADABLE`, `RELEASE_METADATA_NOT_JSON`, `RELEASE_METADATA_FIELDS` and `RELEASE_METADATA_FORM:<field>` (from `tools/ci/release_image.py`'s `_validate_record`, reused), `DEPLOYED_DIGEST_FORM`;
  - capture: 16 files (`probe_healthz.txt`, `probe_readyz.txt`, `release_identity.txt` and `digest_binding.txt` added); retained-path manifest version 2 with 18 deliverables; the three A7 success-route proofs `NOT_CAPTURED`, basis `NO_A7_SUCCESS_ROUTE_IN_DEPLOYED_POSTURE`; the refusal record `CAPTURED` in its own right; an "## A7" provenance section that decides nothing; no C-16 wording;
  - no platform call: only the eleven fixed probes reach the network.

## 2. Acceptance items

| Item | Evidence |
| :- | :- |
| 1 | `tests/ops/test_runbook_commands.py` (unchanged): 5 passed at the tested head. The rewritten runbook names 52 path tokens (29 distinct), every one present in the tree, among them the seven the test pins (`scripts/ops/post_deploy_smoke.py`, `scripts/m10_cutover_guard.py`, `scripts/release_id_recompute.py`, `ci/checks/check_release_identity.sh`, `tools/evidence/build_release_attestation.py`, `tools/evidence/update_evidence_index.py`, `ci/checks/check_mirror_schema.sh`), the image workflow and the WU-OPS-01 evidence files it cites; and the modules `pip` and `pytest` |
| 2 | `tests/ops/test_post_deploy_smoke.py`: each new check's PASS (`test_full_run_passes_against_the_real_app_under_production_posture`, `test_the_probe_captures_record_a_ready_deployment`) and FAIL (`test_each_probe_deviation_fails_its_probe_check` × 4; `test_a_not_ready_deployment_fails_readiness_only_with_the_flags_as_fixed_words`; `test_a_stopping_deployment_fails_both_probe_checks`); a mismatched `release_id` (`test_a_record_of_another_release_fails_the_identity_check_only`, release 2.0.0's) and a mismatched digest (`test_another_image_with_the_same_release_id_fails_the_digest_check_only`, the WU-OPS-01 staging image, same `release_id`) each fail only their check; `test_without_the_drill_inputs_the_run_is_incomplete_never_pass`; `test_each_drill_input_refusal_refuses_before_any_request_or_write` × 10; `test_a_run_makes_no_platform_call` (exactly 11 requests); no header value or secret written (`test_the_drill_inputs_are_never_logged`, `test_a_clean_run_scans_clean_and_logs_keys_only`, `test_a_credential_in_a_served_body_refuses_and_writes_nothing`); `test_the_capture_claims_no_waiver_and_decides_nothing_about_a7`. The tests run the tool against `adapter.factory.create_app()` under production posture on a loopback server the test starts |
| 3 | Index and Mirror row `runbooks.build_verify_release_rollback_md` (`docs/runbooks/build_verify_release_rollback.md`), Mirror `sha256` `00e8a339…f181` and `size_bytes` 21990, equal to the file at the head; path proof `docs/runbooks/build_verify_release_rollback.md.path_proof.txt` refreshed by running `tools/evidence/update_evidence_index.py`; `update_evidence_index.py --check` and `ci/checks/check_mirror_schema.sh` exit 0 |

## 3. Decisions

The plan's decisions D-1 to D-14 were applied as written. In-flight decisions:

- **IF-1** Vehicles. Both branches use this session's designated name `claude/nifty-tesla-651wva`, as WU-PR-09's and WU-PR-10's IF-1 did, not the `docs/<date>-<unit>-records` form.

## 4. Commands and results

At the tested head, each exit 0, under the rails above:

- `python tools/evidence/update_evidence_index.py --check`; `python tools/evidence/generate_architecture_snapshot.py --check` (no analysed module changed); `ci/checks/check_mirror_schema.sh` (executed directly); `python tools/evidence/orientation_demo.py --check`; `python tools/evidence/validate_evidence_paths.py`; `python tools/evidence/check_lf_endings.py`; `python scripts/release_id_recompute.py --check-manifest-only`; `python tools/ci/start_command_capture.py --check`; `python tools/ops/probe_artifacts.py --check`; `python tools/ops/production_posture_proofs.py --check`; `python tools/ops/internal_version_artifacts.py --check`; `python3 ci/checks/check_agents_md_citations.py` (`AGENTS_MD_CITATIONS_OK`).
- `python tools/ci/prepush_check.py --base adbf0af6 --head c6ccbad5 lanes build-notes`: `PASS`, lanes `product`, `evidence`, `release`; changed-test targets `tests/ops/test_post_deploy_smoke.py` and `tests/ops/test_runbook_commands.py`. `membership` for the 10 changed paths: all `not-member` of the 52-member `2.0.1` roster.
- Local tests, `python -m pytest -q -p no:cacheprovider`, three processes: the two owner files, 89 passed (63 at the base); `tests/compat`, `tests/transport`, `tests/compliance`, `tests/reader_v1`, `tests/adapter`, `tests/http`, 1,068 passed, 2 xfailed (the two pre-existing `tests/adapter/test_jsonschema.py` marks); `tests/evidence/test_evidence_index_missing_state.py`, 142 passed.
- Hosted runs at the tested head: `ci` run 48604120017, job `test` 149358126241: `CI_CHANGE_CLASSIFICATION` lanes `product`, `evidence`, `release`; changed tests 89 passed; lane runs 85, 221 and 103 passed; `CI_APPLICABILITY_AND_EXACT_HEAD_OK`. `image` run 48604120206, job `verify / image` 149358127552: release pre-flight `summary:PASS`, `RELEASE_DRYRUN_LOG:OK`; built `localhost:5000/glow-hdengine-v2@sha256:3cbc0c2b56d2f95a68c23640511bb4d6dd79d354cc811d75070fb62bfa31181e`; `INSTALLED_SET_OK:exact:17` twice; `IMAGE_SHUTDOWN_PROOF:PASS result=PASS tracked_equal=true`; `COPY_DIGEST_PRESERVED:sha256:3cbc0c2b…181e`; `publish` skipped on a pull request.

## 5. Invariants and secret safety

- INV-1: all 10 changed paths of the tested head `not-member`. INV-2: `release_id` unchanged. INV-3: the transport goldens, parity proofs and Reader regression tests are among the files that passed (`tests/reader_v1`, `tests/compat`, `tests/transport`, `tests/http`). INV-5: Coagulation only. INV-10: no route, flag, token or new top-level root; the only new file is this record. INV-13: no updater edit; the runbook and this record are indexed by running it. INV-14: below.
- Secret scan over the 782 lines the tested head adds (credential shapes `AKIA`, `gh?_`, `sk-`, `xox`, private-key blocks, URL passwords, authorization-header values, platform tokens): no match. The tool's new inputs are a public record and a digest; the new captures hold headers, fixed words, hashes and those public values, and every capture file is scanned before any write. This record: none.

## 6. For the Doc-Delta at the Epic's close

- The release procedure by digest (build once; staging by digest; promotion of the same digest; rollback by the last-known-good digest) and the platform facts it rests on, with their WU-OPS-01 evidence paths.
- The deployment record's fields, the active artifact identity and the served `release_id`, recorded separately; Glow Infrastructure names no home for them.
- The staging environment `staging` and its service glow-hdengine-v2-staging; Glow Infrastructure §3.1 and §4.1's deploy source ("commits landing on `main`") is no longer the posture since WU-OPS-01.
- For WU-OPS-02: the route to staging, a writable evidence directory, the record's placement and the capture's retrieval inside a deployment, which `DATABASE_URL` the spot-check uses (the deployment's own is the runtime role's), the production promotion and redeploy invocations, the healthcheck path and the draining time; each release metadata record stored as Ops evidence before its 90-day expiry.
