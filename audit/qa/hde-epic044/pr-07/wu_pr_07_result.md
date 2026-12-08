# HDE-EPIC044 WU-PR-07 — PR result record: `/internal/version` proof tool and refreshed bundle

- Change: HDE-EPIC044 (EPIC). Work unit: WU-PR-07 (Coagulation; Subtask HDE-COAG001.4, R-07, satisfies as Plan v1.1 §6.2 maps it; status nonclaim). AC-07; AC-14's identity verification closes at WU-OPS-02.
- Plan: `docs/ephemeral/HDE-EPIC044-WU-PR-07-pr-implementation-plan-v1.0.md` in `amthorn78/glow-docs`; the Product Owner gave Proceed on it. Instruction: `docs/ephemeral/HDE-EPIC044-WU-PR-07-pr-instruction-v1.0.md`.
- Base: `9438d1e5caa9496a960d58f67badf5cda4ca3bc2`. Tested head: `3c8049930520886b5efee978dc7e16f1069878ba` (implementation and the refreshed bundle, indexed). Base to tested head: 28 files, +1,515 −383.
- This record is written in the evidence commit and carries no hash of its own commit. The PR-30 result in `amthorn78/glow-docs` maps this record's SHA-256 to the tested head.
- Local interpreter: CPython 3.12.3, installed by `AGENTS.md`'s readiness rule (`INSTALLED_SET_OK:subset:17`); closed rails `LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0`; four CPUs.
- Nonclaims:
  - no claim about the deployed service: the deployed proof is in the Ops units;
  - no QA verdict, acceptance token, PF09 status movement, Ops, deployment or closure;
  - no authentication posture, which is not canonized;
  - no change to the route, its posture or body, or any release member or identity value.

## 1. The tool

`tools/ops/internal_version_artifacts.py` (SHA-256 `85ad68fcbb13fdd63493e69504668ee161d68ec24878773d542aa73cefcdffb1`) works as follows.

- **Root binding.** It puts the tree's root first on `sys.path` and, at module import, imports nothing outside the standard library.
- **Entry and capture.**
  - It requires the closed pins (`ensure_determinism_env`) and builds `adapter.factory.create_app()` once.
  - Through that application's in-process client it sends, following no redirect: `GET`, `HEAD`, `GET` with `If-None-Match: xyz`, `GET` with `If-Modified-Since: Wed, 21 Oct 2015 07:28:00 GMT`, and a second `GET`.
  - It neither reads nor sets `APP_ENV`, sends no authentication header and reads no secret.
- **Checks.** It renders the eight artifacts in memory and evaluates 21 checks, the two-run identity and six couplings on those rendered bytes before it writes or compares anything:
  - 21 checks: target root binding, single target, no redirect, five status checks, `Cache-Control: no-store`, the exact `Content-Type`, no `ETag` line, no `Last-Modified` line, GET `Content-Length`, no HEAD body, HEAD `Content-Length`, HEAD and conditional header lines equal to GET's, conditional bodies equal, the six keys in frozen order, canonical JSON with one LF, the digest record;
  - the two-run identity;
  - six couplings, each with its governing source:

| Field | Governing source |
| :- | :- |
| `engine_tag` | `engine/runtime/identity.py` (`_STATIC_IDENTITY`) |
| `build_commit` | the packaged `catalog/manifest.json`, `build_commit` |
| `invocation_tag` | `artifacts/invocation.json` `invocation.tag`, equal to the identity module's |
| `invocation_sha256` | `artifacts/invocation.json` `invocation.sha256`, equal to `sha256(invocation.tag)` and to the identity module's |
| `emitter_sha256` | the packaged `catalog/manifest.json`, `emitter_sha256` |
| `release_id` | `sha256` of the packaged `catalog/manifest.json`'s canonical bytes, the raw bytes being canonical |

- **No stored copy.** No stored copy (`artifacts/identity/`, `artifacts/math/`) is read. The expected values never pass through `identity_admin()`.
- **Modes.** `--write` writes the eight files only when everything passed. Each file goes through a temporary sibling and `os.replace`, with the log written last. `--check` compares byte for byte and writes nothing.
- **Failure.** A failed run writes nothing. Standard output carries one status line, and standard error carries one `failed <name>: <detail>` line per failed item. Neither stream carries a `PASS`. No `*_OK` token is emitted in any mode.
- **Exit codes and refusals.** Exit 0 `WRITTEN` or `CURRENT`; 1 `FAIL` or `STALE`; 2 `FAIL_TOOLING:<env_pins|capture|render>`, `INTERNAL_VERSION_WRITE_REFUSED:<name>` (a symlinked or non-regular target) or a usage error.

## 2. Criterion 1: the posture, as captured and written

The written `two_run_identity.log` records every check `PASS` on the captured bytes. The four header captures are identical: 106 bytes, SHA-256 `05cf80bcc093618e42986216ee41c7993243337e2ae1ebe7b23ffbfeec83569d`.

```text
HTTP/1.1 200 OK
Cache-Control: no-store
Content-Length: 380
Content-Type: application/json; charset=utf-8
```

- There is no `ETag` line, no `Last-Modified` line, no `<absent>` placeholder and no `Body-Length` line.
- HEAD has no body, and its `Content-Length` is the GET body's 380.
- Both conditionals return 200 with the GET's header lines and body.
- The body is the frozen six keys, canonical, with one LF.

Owner test 1 (`test_production_factory_posture_and_header_grammar`) and the integrity test assert the same on the rendered and the tracked bytes.

## 3. Criterion 2: coupling against the governing sources

The written log, line by line, from the tested head's bundle:

```text
coupling engine_tag:PASS source=engine/runtime/identity.py expected=hdengine@prod observed=hdengine@prod
coupling build_commit:PASS source=catalog/manifest.json:build_commit expected=5d15061df05b7079da43e97efd3a07e7ec3f9603 observed=5d15061df05b7079da43e97efd3a07e7ec3f9603
coupling invocation_tag:PASS source=artifacts/invocation.json:invocation.tag,engine/runtime/identity.py expected=INV-f2ac55d77ce9aacc observed=INV-f2ac55d77ce9aacc
coupling invocation_sha256:PASS source=artifacts/invocation.json:invocation.sha256,sha256(invocation.tag),engine/runtime/identity.py expected=3f119e727a2a1f8a5332fe8f159321ea5274988e6a05633103fe0a5ae42c6e69 observed=3f119e727a2a1f8a5332fe8f159321ea5274988e6a05633103fe0a5ae42c6e69
coupling emitter_sha256:PASS source=catalog/manifest.json:emitter_sha256 expected=d6393900961afce43a48617884f153d1d4c7a46e7bb92dbdba35c23d881ca8bb observed=d6393900961afce43a48617884f153d1d4c7a46e7bb92dbdba35c23d881ca8bb
coupling release_id:PASS source=catalog/manifest.json:sha256(canonical bytes) expected=c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70 observed=c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70
```

Two owner tests prove it:
- `test_coupling_sources_are_the_governing_sources` recomputes every expected value independently. It recomputes `release_id` from `json.dumps` of the manifest, which equals the raw bytes.
- `test_the_stale_tracked_body_fails_coupling` fails `build_commit`, `emitter_sha256` and `release_id` on the body the repository tracked until this unit (`9479d28`, `12523fec…`).

## 4. Criterion 3: the fail rules

In every case below the run exits non-zero and nothing is written in the artifact directory. Neither output stream contains `PASS`.

| Test | Input | Result |
| :- | :- | :- |
| `test_a_mutated_served_field_fails_and_writes_nothing` (six cases) | The served value changed through `engine.runtime.identity._IDENTITY`: `build_commit` to E-11's `9479d284b6096836f3387beaeb10d5c4245bf63a`; `emitter_sha256` and `release_id` to the stale bundle's values; `engine_tag`, `invocation_tag`, `invocation_sha256` to shape-valid different values | exit 1, `INTERNAL_VERSION_EVIDENCE:FAIL:coupling <field>` |
| `test_a_second_target_fails_target_single` | `get_run2` from a second `create_app()` instance | exit 1, `FAIL:check target_single` |
| `test_a_redirected_capture_fails` | `get_run2` from `/internal//version` (the factory's `308` to `/internal/version`) | `target_single`, `no_redirect`, `get_run2_status_200` fail; exit 1 |
| `test_modules_outside_the_tree_fail_root_binding` | verification against a root the modules are not under | `check target_root_bound` fails first |
| `test_missing_closed_rails_is_a_tooling_failure` | `TZ` unset | exit 2, `FAIL_TOOLING:env_pins` |
| `test_a_factory_failure_is_a_tooling_failure` | `create_app` raising | exit 2, `FAIL_TOOLING:capture` |
| `test_differing_runs_fail_two_run_identity` | the second GET after the identity changed | exit 1, `FAIL:two_run_identity` |

## 5. Criterion 4: two consecutive captures

The written log reads:

```text
two_run_identity:PASS run1=get run2=get_run2 run1_sha256=7dbedb143797d2a08856783418c08182919a7a82e42d446ababbae4c0477b735 run2_sha256=7dbedb143797d2a08856783418c08182919a7a82e42d446ababbae4c0477b735
```

`test_two_runs_render_byte_identical_bundles` renders two runs from two application instances byte-identically.

## 6. Criterion 5: the refreshed bundle and the identity closure

The bundle carries `release_id` `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70` and `build_commit` `5d15061df05b7079da43e97efd3a07e7ec3f9603`, which `catalog/manifest.json` records for release `2.0.1`. Its log names `captured_release_version:2.0.1`.

The eight files before (tracked at the base) and after (the tested head):

| File | Before: bytes, SHA-256 | After: bytes, SHA-256 |
| :- | :- | :- |
| `body_get.json` | 347, `2a111007468ad957b8457ba97338b0dc37ae340f1a4fb1b4ae2d3084ce346543` | 380, `7dbedb143797d2a08856783418c08182919a7a82e42d446ababbae4c0477b735` |
| `body_get.sha256` | 65, `0494da6383cd6d69ca10cdd1074ba47665a54af86896a7df63a02df96961a48a` | 65, `7a556adeb5fcdf9e00f706962ff987e5ec0a011516f2c5eef4131919f17620db` |
| `headers_get.txt` | 144, `902c2e17138d4bb4d0c67469d1fcc63dbdb25bbd5390abe513163cdd65d95e59` | 106, `05cf80bcc093618e42986216ee41c7993243337e2ae1ebe7b23ffbfeec83569d` |
| `headers_head.txt` | 142, `4449eb33f9f23c3f5b9a8fcedb35a06498d7c9f2567c81816e6135ed4e68b62e` | 106, `05cf80bcc093618e42986216ee41c7993243337e2ae1ebe7b23ffbfeec83569d` |
| `headers_cond_if_none_match.txt` | 144, `902c2e17138d4bb4d0c67469d1fcc63dbdb25bbd5390abe513163cdd65d95e59` | 106, `05cf80bcc093618e42986216ee41c7993243337e2ae1ebe7b23ffbfeec83569d` |
| `headers_cond_if_modified_since.txt` | 144, `902c2e17138d4bb4d0c67469d1fcc63dbdb25bbd5390abe513163cdd65d95e59` | 106, `05cf80bcc093618e42986216ee41c7993243337e2ae1ebe7b23ffbfeec83569d` |
| `two_run_identity.log` | 1,857, `bfb6dfe18e3c706572d9b15da28321438bf80bb62718f961afd6f5411336e025` | 2,617, `06e9e797e643d07fa6446ebd01b704707d9e4c6ec3735619d2e88baa07716781` |
| `request_chain_manifest.json` | 814, `0444384cae7c71de96d98d3a13957876a3fa3735bc85b0d2bb123e01c3faae38` | 1,277, `cf8ac3b7c80c49534bdc7042d78c414f15aad1ae188520dad2da541078bc1e13` |

- **Writing and checking.** `--write` printed `INTERNAL_VERSION_EVIDENCE:WRITTEN` and `--check` printed `INTERNAL_VERSION_EVIDENCE:CURRENT`; both exited 0. The eight files equal the plan's section 6.6 instance byte for byte.
- **Indexing.** `python tools/evidence/update_evidence_index.py` indexed the bundle through the declared `internal_version` family, with no updater edit.
  - The Mirror changed 9 lines: the eight `INTVER_*` rows and the self-record `index.machine_mirror`. It stays at 827 rows.
  - The eight path proofs bind the new sizes and digests.
  - `docs/evidence/INDEX.json` and `docs/evidence/INDEX.sha256` are byte-identical: the Index rows for these keys carry only key and path (plan PR-R5).
  - The path proofs keep the updater's retained `mtime_utc` and `produced_at_utc` (plan O-4).
- **The closure.** `tools/evidence/regenerate_identity_closure.py`'s `internal_version` step now writes with `tools/ops/internal_version_artifacts.py --write` and checks with `--check`. Its outputs, the step order, the source-tree refusal and `ATTESTATION_GENERATED_OUTPUTS` (185 paths) are unchanged.
- **The local attestation.** `python tools/evidence/build_release_attestation.py --output <external empty directory> --require-clean` ran on the committed tested head. It exited 0 in 118 s with `validation_result` `PASS` and `release_admission` `PR06R_B_FINAL_PASS`, for `source_commit` `3c8049930520886b5efee978dc7e16f1069878ba` (exact) and `release_id` `c66d7e84…8c70`.
  - The attestation's `attestation.json` SHA-256 is `9cb8843917446612fb5787a1fb644025c884f7cf1e31ba49117986ef4e3430ae`.
  - The eight attested `artifacts/ops/internal_version/*` files are byte-identical to the tracked ones. The closure's `--check` therefore found the bundle current, and no file was regenerated in the copy.
  - Its 14 retained-text omissions are the ones present at the base. None of the eight is among them.
- **The symlink.** `body_get.json.sha256 -> body_get.sha256` is unchanged and resolves to the refreshed digest record.

## 7. The writer handover, the classifier and the pins

- **The capture test.** `tests/transport/test_internal_version_contract.py` no longer writes. Removed: `_write_headers_artifact`, `_write_two_run_log`, the `HDE_ISOLATED_RELEASE_BUILD` branch and the tool import. Its behaviour assertions, its `adapter.http_reader` application, its node name (named by `audit/EPIC020_MANIFEST.json`, the acceptance maps, `ci.yml`'s compat lane and the classifier) and its marker are unchanged. It has 1 test, which passes.
- **The integrity test.** `tests/evidence/test_internal_version_manifest_captures.py` (SHA-256 `d39dbe55e8794b76c24e07c3699b3cb8cbf680efb350e637e37b4df4ba1025d0`) is now `test_tracked_internal_version_bundle_is_internally_consistent`. It checks the tracked files against one another (the manifest, the header grammar, the body, the digest record, the 41-line log, the eight path proofs) and never against the current manifest.
- **The owner tests.** `tests/tools/test_internal_version_artifacts.py` (SHA-256 `60e926d9ff6e15c27f26f15e74993f2d313f88e4c3e48b4503841ca140932d32`) holds 23 tests. They pass in about 1 s.
- **The classifier** (`ci/checks/classify_ci_changes.py`):
  - The `tools/ops/` block: `_OPS_TOOL_PREFIX`, `_OPS_TOOL_LANES` (evidence and release), `_OPS_TOOL_TEST_OWNERS` (the owner test and the integrity test), `_ops_tool_owner_targets` (fail-closed `CI_OPS_TOOL_OWNER_TEST_MISSING`, `CI_OPS_TOOL_OWNER_TEST_INVALID`), the lane rule, the call in `changed_test_targets` and the loop in `_registered_owner_test_paths`.
  - `_INTERNAL_VERSION_TOOL_TEST` joins the owners of `engine/runtime/identity.py` and of `tools/evidence/regenerate_identity_closure.py`.
  - Before this change the tool path raised `CI_CHANGE_SURFACE_UNCLASSIFIED` and `CI_SOURCE_OWNER_TEST_MISSING`. It now selects evidence and release and both owners (owner test 14).
- **Pins moved: none** beyond the files this record names. `test_change_classifier_covers_release_chain_sources_and_outputs` and `test_full_validation_roster_is_exhaustive_nonoverlapping_and_owned` pass unchanged with the new registrations.
- **Lanes this pull request selects:** `paths=28;lanes=product,compat,db,rails,evidence,qa,release,bench`. The classifier change selects every lane, which is expected. The 226 changed-test targets include both owner tests.

## 8. Commands run locally on the tested tree

| Command | Result |
| :- | :- |
| `python tools/ops/internal_version_artifacts.py --write`, then `--check` | exit 0, `WRITTEN`; exit 0, `CURRENT` |
| `python tools/evidence/update_evidence_index.py` then `--check` | exit 0 each |
| `python tools/evidence/generate_architecture_snapshot.py --check` | exit 0 (no analysed module's imports changed) |
| `ci/checks/check_mirror_schema.sh`, `ci/checks/check_evidence_index_hash.sh`, `ci/checks/check_final_lf.sh`, `ci/checks/check_env_pins.sh` (executed directly) | exit 0 each |
| `python tools/evidence/orientation_demo.py --check`; `validate_evidence_paths.py`; `check_lf_endings.py`; `python scripts/release_id_recompute.py --check-manifest-only` | exit 0 each |
| CI's evidence-lane step as written (its eight commands and six test files) | exit 0; 211 passed in 1,115.86 s |
| `tests/tools/test_internal_version_artifacts.py` | 23 passed |
| `tests/evidence/test_internal_version_manifest_captures.py` | 1 passed |
| `tests/transport/test_internal_version_contract.py` | 1 passed |
| `tests/http/test_endpoint_catalog.py` | 247 passed |
| `tests/runtime/test_identity.py` | 8 passed |
| `tests/evidence/test_release_manifest_content_binding.py` | 14 passed |
| `tests/evidence/test_release_attestation.py` | 47 passed |
| `tests/evidence/test_evidence_tool_ownership.py` | 27 passed |
| `tests/evidence/test_http_reader_ci_ownership.py` | 4 passed |
| `tests/tools/test_magic10_release_attestation_contract.py` | 23 passed |
| `tests/ops/test_post_deploy_smoke.py` | 58 passed |
| `tests/qa/test_epic020_qa_docs.py` | 3 passed |
| `tests/evidence/test_identity_provenance.py` | 3 passed |
| `tests/evidence/test_aux_preview_identity_parity.py` | 5 passed |
| `tests/evidence/test_rails_ci_workflow_integration.py` (own process) | 309 passed |
| `python tools/evidence/build_release_attestation.py --output <external> --require-clean` | exit 0, `PASS`, 118 s (section 6) |
| `python tools/ci/prepush_check.py lanes build-notes`; `--path <each of 28> membership` | `PASS`; all eight lanes; 28 of 28 `not-member` |
| `python3 ci/checks/check_agents_md_citations.py` | `AGENTS_MD_CITATIONS_OK` |

## 9. CI at the tested head

- **`ci`** run 48013549603 (event `pull_request`, attempt 1), job `test` 147297006192, on `3c80499`: success, 07:46:35Z to 08:29:49Z.
  - Classification: `CI_CHANGE_CLASSIFICATION:event=pull_request;reason=selected_lanes;paths=28;lanes=product,compat,db,rails,evidence,qa,release,bench`.
  - "Run affected behavioral tests in isolation": 7,193 passed in 1,622.41 s. Both owner tests are among the targets.
  - Every lane step succeeded:

| Lane | Result |
| :- | :- |
| product | 85 passed |
| compat | 199 passed, 3 skipped, 2 xfailed (the capture test included) |
| db | 270 passed |
| rails | the three jobs: 120, 113 and 155 passed, `RAILS_JOB_DEFINITIONS_OK`; the integration file: 309 passed |
| evidence | 211 passed |
| bench | `SLO_VERIFY:PASS`, `BENCH_VENDOR_OPEN:PASS`, `BENCH_JOB_DEFINITIONS_OK` |
| qa | 488 passed |
| release | 103 passed; the exact-source attestation built, then verified with `--verify --require-clean`, and the tree clean afterwards |

  - The run also printed `AGENTS_MD_CITATIONS_OK` and, last, `CI_APPLICABILITY_AND_EXACT_HEAD_OK`.
- **`image`** run 48013549624, job `verify / image` 147297006139, on `3c80499`: success, 07:46:38Z to 07:49:07Z.
  - Step 11 "Run the release pre-flight" succeeded (07:47:29Z to 07:48:31Z) before the build.
  - Its artifact `release-dryrun-3c8049930520886b5efee978dc7e16f1069878ba-1` (id 16145843971) holds `release_dryrun.log`, SHA-256 `9d3537886cf71d8af1e09af51e86d57c3d9d92833e04f3367a23e57f63313faa`, ending `summary:PASS`. It is byte-identical to the tracked `audit/gates/ops/release_dryrun.log`.
  - The build and its four verifications succeeded. The registry login, the published-state check and publication were skipped, as on every pull request.
- No other workflow was triggered. No `[skip ci]` was used, and no waiver applies.

## 10. Secret scan

No repository-wide secret-scan tool exists. The scan covered the 1,506 lines that the tested head adds outside the single-line generated Index and Mirror files.
- **Name pattern** `(api[_-]?key|authorization|bearer|password|secret|token|DATABASE_URL|HD_API_KEY|GEO_API_KEY|HDAPI_BASE_URL|GITHUB_TOKEN)`: it matched only prose ("acceptance token", "reads no secret") in `AGENTS.md`, `README.md` and the tool's docstring, and the owner test's names (`test_no_secret_reaches_the_bundle`, its sentinel, `ENGINE_SERVICE_TOKEN`, `b"Authorization"`).
- **Credential-shape pattern** (`ghp_`, `github_pat_`, `AKIA`, private-key blocks, `xox`): it matched nothing in those lines, in the generated files' added lines or in the bundle. The bundle matched nothing for the name pattern either.
- **Behaviour.** The tool sends no authentication header and reads no secret. Owner test 11 shows that an operator's `ENGINE_SERVICE_TOKEN` reaches neither an artifact nor an output stream.
- **The attestation.** Its retained-text screen kept all eight files.
- **This record.** The only matches are the pattern names in this section and prose.

## 11. Invariants

| Invariant | Holds because |
| :- | :- |
| INV-1 | All 28 changed paths are `not-member` (release 2.0.1, roster 52) |
| INV-2 | `release_id` is `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70` |
| INV-3 | The goldens, parity proofs and Reader tests pass in CI's lanes (section 9) |
| INV-4 | The root files changed are `README.md` and `AGENTS.md` only; nothing production executes changed |
| INV-5 | Coagulation only |
| INV-10 | No new top-level root |
| INV-13 | No updater source edit |
| INV-14 | Section 10 |

## 12. Business-case measure

AC-07's criteria hold at the tested head (sections 2 to 6). At delivery, a mutated served field fails coupling and yields no `OK` or `PASS` line (section 4).

From the merge, the release lane's attestation runs this tool's capture and coupling on every candidate that selects it. A served identity that differs from its governing source then fails the proof, and a stale bundle is regenerated inside the isolated copy rather than attested as current. AC-14's identity verification of the deployed service closes at WU-OPS-02.

## 13. For the Epic's Doc-Delta (written at close, not by this pull request)

- D07's drift (TI-18): the HDE-COAG001.4 row's `cond_if_*_headers.txt` spellings and its `provenance_note.json`. The canonical names bind, and no alias copy is written.
- `artifacts/ops/internal_version/body_get.json.sha256`: a tracked symlink to `body_get.sha256`, with no Index row.
- The HDE-EPIC020 bundle manifests (`artifacts/epic020/bundles/*`) still bind the bytes this unit replaced. They are another Epic's accepted records, and no gate checks them.
- `artifacts/identity/service_identity.json`: a stale stored copy (`9479d28`). The capture test still compares `engine_tag` with it, and that value is unchanged.
- `docs/adr/hde/release_attestation_scaling_adr.md` Decision 8 reads as freezing this bundle. `AGENTS.md` now states the delivered rule; the ADR text is for WU-DOC-01 and the Product Owner (plan O-3).
- The updater keeps a rewritten path proof's earlier `mtime_utc` and `produced_at_utc`. The capture's identity is its log (plan O-4).
- Other tracked internal-version captures outside the bundle carry old identity values: `artifacts/audit/http/internal_version_*.json`, `artifacts/audit/internal_version_probe.json` and `artifacts/audit/ops/intver_*.json` (plan O-7).
- The tool's command and modes, its checks and coupling map, and its place in the identity closure.
