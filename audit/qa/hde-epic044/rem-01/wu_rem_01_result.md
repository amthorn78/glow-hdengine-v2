# HDE-EPIC044 WU-REM-01 — PR result record: the platform-supplied start-up name `container`

- Change: HDE-EPIC044 (EPIC). Work unit: WU-REM-01 (Coagulation; Stage C; Subtask HDE-COAG001.2 "advances", as the Plan maps it; status nonclaim). Requirement R-06 / AC-06, unit part.
- Plan: `docs/ephemeral/HDE-EPIC044-WU-REM-01-pr-implementation-plan-v1.0.md` in `amthorn78/glow-docs`; the Product Owner gave Proceed on it. Instruction: `docs/ephemeral/HDE-EPIC044-WU-REM-01-pr-instruction-v1.0.md`. Canon: "HDE Build Notes" addendum 2.24 R-2.
- Base: `9d7410566ab065e7efae9d75173a48ae61a88413` (the merge of amthorn78/glow-hdengine-v2#914). Tested head: `653bb565e791ae34b3549577e41cf25e797d9cdc`, the implementation commit.
- This record is written in the evidence commit that follows the tested head and carries no hash of its own commit. The PR-30 result in `amthorn78/glow-docs` maps this record's SHA-256 to the tested head.
- Local interpreter: CPython 3.12.3, installed by `AGENTS.md`'s readiness rule (`INSTALLED_SET_OK:subset:17`; pytest 8.4.2). Closed rails `SAFE_MODE=1 ALLOW_NETWORK=0`; one test file per process.
- Nonclaims: no deployed claim; AC-06's deployed capture stays WU-OPS-02's. WU-PR-08 is accepted-final and is not rerun. No image digest: the image is published only on push to `main`, and the lineage review records the merge image's digest as the replacement baseline. No release member, route, public or compat byte changes. No QA verdict, acceptance token, PF09 status movement, Ops, deployment or closure.

## 1. What changed

| File | Change |
| :- | :- |
| `config/env_key_table_v1.json` | `container` appended as the last entry of `platform_keys.exact`; canonical JSON with one trailing LF; no other field changes |
| `adapter/env_guard.py` | `_PLATFORM_LOWERCASE_NAMES = frozenset({"container"})` after `_KEY_NAME`, with its provenance comment (`audit/ops/hde-epic044/wu-ops-02/v1/deployment.json`, engine git blob `46ec851854cc952f335b5708be5e45a5de3f0b49`, `startup_refusal.unknown_keys`). In `parse_env_key_table`, an `exact` name passes the uppercase rule or that set; a `server_set` name passes the uppercase rule only; the rejection field stays `platform_keys.names` |
| `tests/adapter/test_env_allow_list.py` | 92 to 103 tests: the platform-set test changed (section 3, item 3); probes (1) to (9) and (2b), and the factory test, added |
| `README.md` | Sentence 3 of the "Key table" bullet (section 5) |

Unchanged: `server_set`, `server_set_source`, `prefixes`, `refused_code_read_keys`, runtime keys, `non_deployed_modes`, `expected_posture`, `capture`, `schema_version`, `platform_keys.source`; every value check; `check_process_environment`, `is_admitted`, `is_deployed_mode`, `_compute_env_mode`, `EnvGuardError`, both `validate_or_fail`; `tests/support/deployed_env.py`; `tests/adapter/test_env_read_scan.py`.

## 2. Commands run on the tested head, with exit codes

| Command | Result |
| :- | :- |
| `python -m pytest -q <file>` for each of the 13 files of item 3, one process each | exit 0 each; 175 passed (164 at the base) |
| `python -m pytest -q tests/adapter` / `tests/http` / `tests/compliance` / `tests/ops` | exit 0; 287 passed and 2 xfailed / 549 passed / 47 passed / 353 passed (353 at the base) |
| `python tools/evidence/update_evidence_index.py --check` | exit 0 (before this record) |
| `python tools/evidence/generate_architecture_snapshot.py --check` | exit 0 |
| `ci/checks/check_mirror_schema.sh` (executed directly) | exit 0 |
| `python tools/evidence/orientation_demo.py --check` | exit 0 |
| `python tools/ops/production_posture_proofs.py --check` | exit 0, `PRODUCTION_POSTURE_PROOFS:PASS` |
| `python tools/ci/prepush_check.py --base 9d74105… --head 653bb56… lanes` | `PASS`; `lanes=product,compat,release,bench`, 4 paths; changed-test targets the seven owner files of item 3's guard and read-scan groups. Read-only; not CI's result |
| `python tools/ci/prepush_check.py --path … membership`, one `--path` per changed path | `PASS`; admitted release 2.0.1, roster 52; every changed path `not-member` (INV-1) |
| `python tools/ci/prepush_check.py … build-notes` | `PASS` (the vendored HDE Build Notes copy; selects no lane) |

`release_id` stays `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70` (the membership check's admitted release; INV-2).

## 3. Acceptance results

**Item 1, the nine probes of check T-2** (remediation proposal v1.1 §3.5). Probes (1) to (6) run against `check_process_environment` in a deployed mode; (7) to (9) against `parse_env_key_table` on a sorted mutation of the tracked table. All passed.

| Probe | Test (case id) | Result |
| :- | :- | :- |
| (1) closed pins | `test_probe_1_closed_pins_are_admitted` | admitted |
| (2) pins + `container` | `test_probe_2_closed_pins_with_container_are_admitted` | admitted |
| (2b) representative deployed environment: WU-OPS-01's 33 names with the record's non-null pins and port `8080`, `DATABASE_URL` placeholder, `SERVER_SOFTWARE`, `container` (35 names) | `test_probe_2b_representative_deployed_environment_is_admitted` | admitted |
| (3) `foo` | `test_probes_3_to_5_other_unknown_names_are_refused[probe_3_foo]` | refused, `{"deployed": true, "unknown_keys": ["foo"], "malformed_keys": []}` |
| (4) `CONTAINER` | `…[probe_4_CONTAINER]` | refused, `unknown_keys: ["CONTAINER"]` |
| (5) `container_extra` | `…[probe_5_container_extra]` | refused, `unknown_keys: ["container_extra"]` |
| (6) `SAFE_MODE` `2` with `container` | `test_probe_6_malformed_value_with_container_is_refused_as_malformed` | refused, `{"deployed": true, "unknown_keys": [], "malformed_keys": ["SAFE_MODE"]}` |
| (7) `foo` in `platform_keys.exact` | `test_probes_7_to_9_lowercase_name_outside_the_closed_set_or_list_rejects_the_table[probe_7_foo_in_exact]` | `ENV_KEY_TABLE_INVALID`, `{"field": "platform_keys.names"}` |
| (8) `foo` in `server_set` | `…[probe_8_foo_in_server_set]` | `ENV_KEY_TABLE_INVALID`, `{"field": "platform_keys.names"}` |
| (9) `container` in `server_set` | `…[probe_9_container_in_server_set]` | `ENV_KEY_TABLE_INVALID`, `{"field": "platform_keys.names"}` |

Observation, not a test against old code: on the base guard and table (`9d74105`), the environments of probes (2) and (2b) are refused with `ENV_ALLOW_LIST_REFUSED`, `{"deployed": true, "malformed_keys": [], "unknown_keys": ["container"]}`. Run by importing the base checkout's `adapter.env_guard` and `tests.support.deployed_env` before the change, closed rails.

**Item 2, the factory test** (`test_factory_starts_under_the_representative_environment_and_refuses_one_more_lowercase_name`): passed. `create_app(environ=<(2b)>)` returns an application; `create_app(environ=<(2b)> | {"foo": …})` raises `ENV_ALLOW_LIST_REFUSED` with `{"deployed": true, "unknown_keys": ["foo"], "malformed_keys": []}`.

**Item 3, the existing guard, logging, header-matrix and read-scan tests**, one process per file, base `9d74105` against the tested head:

| File | Base | Head |
| :- | -: | -: |
| `tests/adapter/test_env_guard_forbidden_matrix.py` | 9 | 9 |
| `tests/adapter/test_env_guard_import.py` | 2 | 2 |
| `tests/adapter/test_env_guard_import_purity.py` | 3 | 3 |
| `tests/adapter/test_env_guard_prod_variants.py` | 11 | 11 |
| `tests/adapter/test_env_guard_silence_and_idempotence.py` | 4 | 4 |
| `tests/adapter/test_env_allow_list.py` | 92 | 103 |
| `tests/adapter/test_env_read_scan.py` | 10 | 10 |
| `tests/http/test_production_probes.py` | 17 | 17 |
| `tests/compliance/test_logging_filter_keys_only_and_redactions.py` | 2 | 2 |
| `tests/compliance/test_log_shape_snapshot.py` | 1 | 1 |
| `tests/compliance/test_production_log_redaction.py` | 5 | 5 |
| `tests/http/test_production_no_store_matrix.py` | 5 | 5 |
| `tests/ops/test_production_start_posture.py` | 3 | 3 |
| **Total** | **164** | **175** |

The one changed test: `test_platform_class_equals_the_recorded_names_outside_the_runtime_class` became `test_platform_class_equals_the_recorded_names_outside_the_runtime_class_plus_container`. It still asserts 33 recorded names, the `("RAILWAY_",)` prefix and no `OTEL_` name. `table.platform_exact == frozenset(record["names"]) - EC07_RUNTIME_KEYS` became `… == (frozenset(record["names"]) - EC07_RUNTIME_KEYS) | {"container"}`, and `len(table.platform_exact) == 25` became `== 26`. No other existing test was edited. The read scan passes unchanged: `container` is admitted and never read.

**Item 4, pre-merge half: the image job's verification on the pull request.** Passed on the tested head. Workflow `image`, run 49094156098 (`pull_request`, head `653bb565e791ae34b3549577e41cf25e797d9cdc`), job `verify / image` (151017169297): conclusion `success`. Its steps include the container-engine check, the lock check, the SBOM regenerating byte for byte, the release pre-flight (`summary:PASS`, `first_failure:NONE`, all fifteen sanity stages `OK` and all seven classes `PASS`), building the image once, a clean install from the lock with hashes required, the installed set equal to the lock, no install step in the start definition, a non-root process with a read-only root filesystem, SIGTERM on the image started by its own definition, the digest-preserving copy rehearsal, and the release metadata record written. Publication steps were skipped, as on every pull request; job `publish` was skipped.

Workflow `ci`, run 49094156174, job `test` (151017169315): conclusion `success`. Classification `event=pull_request;reason=selected_lanes;paths=4;lanes=product,compat,release,bench`. The changed-test targets (the seven owner files) passed in one process: 142 passed (9 + 2 + 3 + 11 + 4 + 103 + 10). The product, compatibility and bench smoke lanes and the exact-source release attestation step each succeeded.

The post-merge half (the published image's release metadata record, and its digest recorded as the replacement baseline) belongs to the lineage review.

## 4. The table and the guard, before and after

| File | Before (SHA-256; bytes) | After (SHA-256; bytes) |
| :- | :- | :- |
| `config/env_key_table_v1.json` | `8d5ca35dd2ff77530b81b36952bc6691176dcdba607a538f425d2e3ecfe1d9b0`; 7,121 | `08615d2295316ebfcf5df26ee77bd6b183d073f0c773186f7ba4dfb993f58d55`; 7,140 |
| `adapter/env_guard.py` | `ad40c6545f6227c3969535aef7e20db042459c9f9a813b71bce8ac7010d94702`; 14,839 | `06ab18b2eac41bbf091c4bfbd21d0b327ad5ab2872b0ce0b629870f97ad310d2`; 15,305 |

The admitted exact platform set, 26 names: `GPG_KEY`, `HOME`, `HOSTNAME`, `PATH`, `PWD`, `PYTHONDONTWRITEBYTECODE`, `PYTHON_SHA256`, `PYTHON_VERSION`, `RAILWAY_DEPLOYMENT_ID`, `RAILWAY_DURABLE_SESSION_NAME`, `RAILWAY_ENVIRONMENT`, `RAILWAY_ENVIRONMENT_ID`, `RAILWAY_ENVIRONMENT_NAME`, `RAILWAY_GIT_REPO_OWNER`, `RAILWAY_PRIVATE_DOMAIN`, `RAILWAY_PROJECT_ID`, `RAILWAY_PROJECT_NAME`, `RAILWAY_REPLICA_ID`, `RAILWAY_REPLICA_INCARNATION`, `RAILWAY_REPLICA_REGION`, `RAILWAY_SERVICE_ID`, `RAILWAY_SERVICE_NAME`, `RAILWAY_SNAPSHOT_ID`, `SHLVL`, `_`, `container`. `server_set` stays `SERVER_SOFTWARE`; `prefixes` stays `RAILWAY_`.

## 5. The README sentence, before and after

- Before: "Platform keys are admitted and never read: the 25 names HDE-EPIC044 WU-OPS-01 recorded on staging, every `RAILWAY_` name, and `SERVER_SOFTWARE`, which Gunicorn sets in its own process."
- After: "Platform keys are admitted and never read: the 25 names HDE-EPIC044 WU-OPS-01 recorded on staging; the lowercase name `container`, which the platform supplies to the started process and an SSH session does not show (HDE-EPIC044 WU-REM-01, from WU-OPS-02's first staging start; admitted in the exact list only); every `RAILWAY_` name; and `SERVER_SOFTWARE`, which Gunicorn sets in its own process."

## 6. Secret scan

The added lines of the tested head (`git diff -U0 9d74105 653bb56`, 102 added lines) were searched case-insensitively for `api[_-]?key`, `secret`, `token`, `passw`, `bearer`, `authorization`, `private[_-]?key`, `BEGIN … KEY`, `ghp_`, `github_pat_`, `sk-…`, `AKIA…` and `://user:password@`. One line matched: the README bullet, on the key name `HD_API_KEY` in its list of runtime key names, which is existing text and carries no value. Every value in the new tests is synthetic (`placeholder`, `postgresql://placeholder@localhost/placeholder`, `gunicorn/21.2.0`, `2`, and the recorded non-secret pins and port). This record's added lines carry no secret, header value or payload: the same search over this record matches only the words of its nonclaims ("acceptance token"), this section's heading, and this paragraph's list of patterns and of the key name.

## 7. For the Doc-Delta at the Epic's close

The admitted platform key set, including the start-up name `container`, with its provenance: `audit/ops/hde-epic044/wu-ops-02/v1/deployment.json` (engine git blob `46ec851854cc952f335b5708be5e45a5de3f0b49`), `startup_refusal.unknown_keys`, admitted in `platform_keys.exact` only and never read (CC-7; CF-1's drainage target, Glow Infrastructure's environment inventory, is the Product Owner's).
