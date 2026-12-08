# HDE-EPIC044 WU-PR-06 — PR result record: release pre-flight with injected-defect proofs

- Change: HDE-EPIC044 (EPIC). Work unit: WU-PR-06 (Coagulation; Subtask HDE-COAG003.2, R-11, advances; the SDK to Reader gate stays open, TI-22). R-13 / AC-13: the dry-run log's row.
- Plan: `docs/ephemeral/HDE-EPIC044-WU-PR-06-pr-implementation-plan-v1.0.md` in `amthorn78/glow-docs`; the Product Owner gave Proceed on it. Instruction: `docs/ephemeral/HDE-EPIC044-WU-PR-06-pr-instruction-v1.0.md`.
- Base: `366862af5513a627f16ecb63a4be7c4550a21844`. Commits: `f40c70478263ab424a8e808825618eab1d3d2b67` (implementation), `9b75d6a2cba7f46a5957c1533fe34e4929152f50` (the dry-run log, indexed; the tested head). Base to tested head: 22 files, +1,207 −22.
- This record is written in the evidence commit and carries no hash of its own commit. The PR-30 result in `amthorn78/glow-docs` maps this record's SHA-256 to the tested head.
- Local interpreter: CPython 3.12.3, installed by `AGENTS.md`'s readiness rule (`INSTALLED_SET_OK:subset:17`); closed rails `LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0`; four CPUs.
- Nonclaims: HDE-COAG003.2 does not reach Done (no SDK exists, TI-22). No QA verdict, acceptance token, PF09 status movement, Ops, deployment or closure. No live provider call. The pre-flight decides nothing an existing check does not.

## 1. The pre-flight and its class-to-command map

`tools/evidence/run_release_preflight.py` (SHA-256 `deb382a39b851e62916b7b02065e4ae2fe03f0ea4c2f8c56af8091436c4779bd`) runs, on the tree it is given and whatever the change touched:

1. the entry check of the process environment's closed pins (`ensure_determinism_env`, the pipeline's own first call);
2. the release-sanity pipeline (`hde-release-sanity-v1`) once, as `python -m tools.evidence.run_sanity_pipeline --log-path <temporary file outside the repository>`, reading each stage's result from that log and accepting the log only when it is complete and agrees with the exit status;
3. only after the pipeline passes, each class's test files by name, one process per file (`python -m pytest -q -p no:cacheprovider --junitxml=<temporary file> -- <file>`), stopping at the first failing file.

| # | Class | Stages | Test files |
| -: | :- | :- | :- |
| 1 | `cli_reader_parity` | 04 | `tests/cli/test_showcompat_parity_and_identity.py`, `tests/adapter/test_compat_http_parity.py`, `tests/http/test_compat_endpoint_contract.py`, `tests/cli/test_errors_parity.py`, `tests/hdctl/test_cli_showcompat_parity.py`, `tests/qa/test_cli_admin_parity.py` |
| 2 | `canonical_bytes` | 03 | `tests/cli/test_cli_canonical_bytes.py`, `tests/infra/test_sercanon_bytes.py`, `tests/invariance/test_bytes_identity.py` |
| 3 | `index_mirror_staleness` | 11, 13 | none |
| 4 | `etag_a7` | 05 | `tests/http/test_reader_a7_transport.py`, `tests/transport/test_a7_transport_proofs.py`, `tests/transport/test_writers_errors_headers.py`, `tests/compliance/test_reader_etag_and_conditional.py`, `tests/compliance/test_reader_etag_compression_invariance.py` |
| 5 | `rails_posture` | 06 | none |
| 6 | `env_pins` | entry check; 01 | none |
| 7 | `rate_limit_429` | 06 | `tests/bodygraph/test_vendor_client.py`, `tests/provider/test_hdapi_error_mapping.py` |

Closed results. Stage `OK`, `FAIL`, `NOT_ADMITTED`, `NOT_EXECUTED`. Test file `PASS` only when pytest exits 0, the JUnit report is readable, at least one test passed and none failed or errored (a skipped-only file is `FAIL`; the showcompat file's three closed-rails skips count for nothing). Class `FAIL` over `NOT_ADMITTED` over `NOT_EXECUTED` over `PASS`. Exit 0 `PASS`, 1 `FAIL` (and `RELEASE_DRYRUN_LOG:STALE`, a refused `--write`), 2 a refused `--log-path` or usage error, 3 `NOT_ADMITTED`.

## 2. Criteria 1 and 2: one injected defect per class, and the clean tree

`tests/evidence/test_release_preflight_defects.py` (SHA-256 `cac194cfaf8ed3d1f12e461a1bcef8ca650c86a16ad2b4be95138be28a8aec41`) copies the tracked tree with the release attestation builder's own helpers (`_tracked_paths`, `_snapshot`, `_copy_tracked_source`, `_require_exact_source_copy`), applies one defect, commits the copy into a scratch repository (`_initialize_scratch_git`), runs the copy's pre-flight on it and asserts every class result, `first_failure` and `first_failed_class`, that the copy is clean afterwards and that the source checkout's tracked snapshot is unchanged. Every edited file is a non-member.

Local run on the tested tree: `python -m pytest -q -p no:cacheprovider --durations=0 tests/evidence/test_release_preflight_defects.py`, 8 passed in 368.78 s, exit 0.

| Test | File touched in the copy | Defect | Observed classes 1 to 7 | `first_failure` | Exit | Duration |
| :- | :- | :- | :- | :- | -: | -: |
| clean (with `--check`) | none | none | P P P P P P P; `RELEASE_DRYRUN_LOG:OK`; log equals the tracked log | `NONE` | 0 | 77.53 s |
| d1-class-1 | `adapter/factory.py` | Successful compat JSON bodies re-serialized with `json.dumps` default separators: served bytes drift from the CLI's | F N P N P P N | `test tests/adapter/test_compat_http_parity.py` | 1 | 48.35 s |
| d2-class-2 | `artifacts/cli/out.json` | Rewritten with `indent=1`: non-canonical bytes | N F N N N P N | `stage 03` | 1 | 9.66 s |
| d3-class-3 | `docs/evidence/INDEX.json` | First character of its first 64-hex digest changed; Mirror unchanged | N N F N P P N | `stage 11` | 1 | 44.53 s |
| d4-class-4 | `adapter/wsgi.py` | Common-headers hook drops `ETag`: missing `ETag` on Reader 200 and 304 | P P P F P P N | `test tests/compliance/test_reader_etag_and_conditional.py` | 1 | 78.11 s |
| d5-class-5 | `ci/jobs/rails_closed_refusal.yml` | `SAFE_MODE: "1"` → `"0"` | N N N N F P F | `stage 06` | 1 | 16.92 s |
| d6-class-6 | `engine/runtime/determinism_env.py` | `"TZ": "UTC"` removed from the pin set | N N N N N F N | `stage 01` | 1 | 6.65 s |
| d7-class-7 | `engine/providers/vendor_http_hdapi.py` | The 429 branch removed (falls to `PROVIDER_ERROR`) | P P P P P P F | `test tests/provider/test_hdapi_error_mapping.py` | 1 | 82.25 s |

P `PASS`, F `FAIL`, N `NOT_EXECUTED`. In each defect test `first_failed_class` is the intended class. D5 also marks class 7 `FAIL` through the shared stage 06, as planned.

## 3. Criterion 3: the artifact workflow runs the pre-flight before publication

`.github/workflows/image-build.yml`, job `image`: "Install the release pre-flight environment", "Run the release pre-flight" (`--check --log-path "$RUNNER_TEMP/release-dryrun/release_dryrun.log"`, no condition) and "Upload the release pre-flight result" (`release-dryrun-<SOURCE_COMMIT>-<run_attempt>`, 90 days), after "Check the SBOM regenerates byte for byte" and before "Install crane", "Log in to the registry", the build and "Publish the verified image". No existing step, order or condition changed.

`image` run 47964771100 (event `pull_request`, attempt 1) on `9b75d6a`, job `verify / image` 147135801381: success.
- Step 10 "Install the release pre-flight environment": success, 01:42:38Z to 01:42:47Z.
- Step 11 "Run the release pre-flight": success, 01:42:47Z to 01:43:53Z (66 s on the hosted runner).
- Step 12 "Upload the release pre-flight result": success; artifact `release-dryrun-9b75d6a2cba7f46a5957c1533fe34e4929152f50-1` (id 16125645881, expires 2027-03-08T01:42:13Z). Downloaded: `release_dryrun.log`, SHA-256 `9d3537886cf71d8af1e09af51e86d57c3d9d92833e04f3367a23e57f63313faa`, byte-identical to the tracked log.
- Steps 14 and 15 (registry login, published-state check) and 25, 26, 28 (publication and its record) skipped, as on every pull request; the build and its four verifications succeeded.

Pins (`tests/evidence/test_rails_ci_workflow_integration.py::test_image_build_workflow_builds_once_verifies_then_publishes`): the two pre-flight steps are in `verification_steps` (each once, before publication, no `inputs.publish`); "Run the release pre-flight" precedes the login, the published-state check and the build; it has no condition and no step continues on error; "Publish the verified image" keeps exactly `${{ inputs.publish && steps.published.outputs.state != 'published' }}`; the install step's three exact lines; the job's own runtime install unchanged; the upload's name, path, retention and condition. `test_image_workflow_triggers_permissions_and_concurrency` unchanged and passing (no `workflow_dispatch`).

## 4. Criterion 4: the log, its check and its row

- `audit/gates/ops/release_dryrun.log`: written by `python tools/evidence/run_release_preflight.py --write` (exit 0, `RELEASE_DRYRUN_LOG:WRITTEN`); 49 lines, 2,952 bytes, SHA-256 `9d3537886cf71d8af1e09af51e86d57c3d9d92833e04f3367a23e57f63313faa`; equal to the plan's section 6.5 instance.
- `python tools/evidence/run_release_preflight.py --check` on the tested tree: exit 0, `RELEASE_DRYRUN_LOG:OK`, 70 s. In CI: step 11 above, and the clean defect test.
- Indexed by `python tools/evidence/update_evidence_index.py` through the declared `release_dryrun` family, with no updater edit: Index row `ops.gates.release_dryrun_log` at `audit/gates/ops/release_dryrun.log`; Mirror 825 → 826 rows; path proof `audit/gates/ops/release_dryrun.log.path_proof.txt` binding the same SHA-256 and 2,952 bytes.

## 5. The 429 test's lane and owner

`ci/checks/classify_ci_changes.py`: `_PRODUCT_TEST_OWNER_PATHS["engine/providers/vendor_http_hdapi.py"] = ("tests/provider/test_hdapi_error_mapping.py",)`. Before it, `changed_test_targets` raised `CI_PRODUCT_OWNER_TEST_MISSING:engine/providers/vendor_http_hdapi.py`; now it selects the test, with lanes product, release and bench (`test_the_hdapi_client_selects_its_429_mapping_owner`). The test stays in `_FULL_VALIDATION_SUPPLEMENTAL_TESTS`; `test_product_source_owner_policy_is_explicit_and_fail_closed` asserts the path handled; `test_full_validation_roster_is_exhaustive_nonoverlapping_and_owned` passes. The test's own assertions are unchanged (2 passed).

## 6. Classifier, pins and lanes

- Classifier: the entry above; `_EVIDENCE_HELPER_TEST_OWNERS["tools/evidence/run_release_preflight.py"]` = `tests/evidence/test_release_preflight.py`, `tests/evidence/test_release_preflight_defects.py`, `tests/evidence/test_evidence_tool_ownership.py` (`test_evidence_helper_owner_registry_is_exhaustive_and_exact` passes).
- Pins moved: `test_image_build_workflow_builds_once_verifies_then_publishes` (extended as section 3 states); `test_product_source_owner_policy_is_explicit_and_fail_closed` (one assertion added); one new test. No other pin moved.
- Lanes this pull request selects: `paths=22;lanes=product,compat,db,rails,evidence,qa,release,bench` (`.github/`, the classifier and the integration test file each select every lane; expected).

## 7. Commands run locally on the tested tree

| Command | Result |
| :- | :- |
| `python tools/evidence/update_evidence_index.py --check` | exit 0 |
| `python tools/evidence/generate_architecture_snapshot.py --check` | exit 0 (snapshot regenerated for the new analysed module) |
| `ci/checks/check_mirror_schema.sh` (executed directly) | exit 0 |
| `python tools/evidence/orientation_demo.py --check`; `refresh_step_logs_manifest.py --check`; `ci/checks/check_evidence_index_hash.sh`; `validate_evidence_paths.py`; `ci/checks/check_final_lf.sh` | exit 0 each |
| The evidence lane's six test files | 211 passed |
| `tests/evidence/test_release_preflight.py` | 27 passed |
| `tests/evidence/test_release_preflight_defects.py` | 8 passed, 368.78 s |
| `tests/evidence/test_rails_ci_workflow_integration.py` (own process) | 309 passed |
| `tests/evidence/test_evidence_tool_ownership.py` | 27 passed |
| `tests/provider/test_hdapi_error_mapping.py` | 2 passed |
| `python3 ci/checks/check_agents_md_citations.py` | `AGENTS_MD_CITATIONS_OK` |
| `python tools/ci/prepush_check.py --path <each of 22> membership` | all `not-member`, `PASS` |
| `python tools/ci/prepush_check.py lanes build-notes` | `PASS`; all eight lanes |
| `python tools/evidence/run_release_preflight.py --write`, then `--check` | exit 0 each |

## 8. CI at the tested head

- `ci` run 47964771174 (event `pull_request`, attempt 1), job `test` 147135802128, on `9b75d6a`: success, 01:42:13Z to 02:40:13Z.
  - Classification: `CI_CHANGE_CLASSIFICATION:event=pull_request;reason=selected_lanes;paths=22;lanes=product,compat,db,rails,evidence,qa,release,bench`. The classifier's affected-test targets for these refs are 225 files, both new modules and `tests/provider/test_hdapi_error_mapping.py` among them (recomputed locally with `classify_git_change`).
  - "Run affected behavioral tests in isolation": 7,170 passed in 2,137.48 s, in a clean worktree (the defect module included).
  - Every lane step succeeded: product (85 passed); compat (199 passed, 3 skipped, 2 xfailed); db (270 passed); rails (the three jobs 120, 113 and 155 passed, `RAILS_JOB_DEFINITIONS_OK`; the integration file 309 passed); evidence (211 passed); bench (`SLO_VERIFY:PASS`, `BENCH_VENDOR_OPEN:PASS`, `BENCH_JOB_DEFINITIONS_OK`); qa (488 passed); release (the exact-source attestation built and verified; 103 passed).
  - `AGENTS_MD_CITATIONS_OK`; final `CI_APPLICABILITY_AND_EXACT_HEAD_OK`.
- `image` run 47964771100, job `verify / image` 147135801381: success (section 3).
- No other workflow was triggered. No `[skip ci]`; no waiver.

## 9. Secret scan

No repository-wide secret-scan tool exists. Over the 1,198 lines the two commits add outside the single-line generated Index, Mirror, snapshot and orientation files, the pattern `(api[_-]?key|authorization|bearer|password|secret|token|DATABASE_URL|HD_API_KEY|GEO_API_KEY|HDAPI_BASE_URL|GITHUB_TOKEN)` matched one line, the docstring word "token" ("`code` is a closed token"); the credential-shape pattern (`ghp_`, `github_pat_`, `AKIA`, private-key blocks, `xox`) matched nothing there, in the generated files' added lines or in the dry-run log, which also matched nothing for the name pattern. The workflow steps reference no `secrets.` and no token; the registry login stays after them. Over this record itself, the only matches are the pattern names in this section and the word "token" in prose.

## 10. Invariants

INV-1: all 22 changed paths `not-member` (release 2.0.1, roster 52). INV-2: `release_id` `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70`. INV-3: the goldens, parity proofs and Reader tests pass in CI's lanes (section 8). INV-4: root files changed `README.md` and `AGENTS.md` only; nothing production executes changed; the defect files were edited only in temporary copies. INV-5: Coagulation only. INV-10: no new top-level root (`audit/gates/ops/` under `audit/`). INV-13: no updater source edit. INV-14: section 9.

## 11. Business-case measure

AC-11's four criteria hold at the tested head (sections 2 to 4). From the merge, each `main` image is published only after the pre-flight passes on its commit.

## 12. For the Epic's Doc-Delta (written at close, not by this pull request)

- The pre-flight's command (`python tools/evidence/run_release_preflight.py --check`), its seven classes and checks, its results and exit codes.
- Where a source commit's result is kept: the image run's artifact `release-dryrun-<commit>-<attempt>` (90 days), and the tracked log at that commit, which a published commit's run proved equal.
- Plan observation O-3: no class 4 check exercises `adapter/factory.py`'s after-request `ETag` hook.
