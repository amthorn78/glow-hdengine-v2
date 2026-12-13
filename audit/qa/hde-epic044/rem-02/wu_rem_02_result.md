# HDE-EPIC044 WU-REM-02 — PR result record: release runbook corrections

- Change: HDE-EPIC044 (EPIC). Work unit: WU-REM-02 (Coagulation; Stage C; Subtasks HDE-COAG003.10 and HDE-COAG003.4 "advance", as the Plan maps them; status nonclaim). Requirements R-13 / AC-13 and R-14 / AC-14, remediation part.
- Plan: `docs/ephemeral/HDE-EPIC044-WU-REM-02-pr-implementation-plan-v1.0.md` in `amthorn78/glow-docs`; the Product Owner gave Proceed on it. Instruction: `docs/ephemeral/HDE-EPIC044-WU-REM-02-pr-instruction-v1.0.md`. Canon: "HDE Build Notes" addendum 2.24 R-3.
- Base: `350b8e4b30d77f7931db86fe6f0bf281bde869f5` (the merge of amthorn78/glow-hdengine-v2#915, WU-REM-01). Tested head: `5ea65230c87a860c80191966790fdd4aaed3fb2b`, the runbook commit.
- This record is written in the evidence commit that follows the tested head and carries no hash of its own commit. The PR-30 result in `amthorn78/glow-docs` maps this record's SHA-256 to the tested head.
- Local interpreter: CPython 3.12.3, installed by `AGENTS.md`'s readiness rule (`INSTALLED_SET_OK:subset:17`; pytest 8.4.2). Closed rails `SAFE_MODE=1 ALLOW_NETWORK=0`, with `LC_ALL=C LANG=C TZ=UTC`.
- Nonclaims: no drill has run. No deployment, Railway, staging, production, registry or vendor action. No executed file changed. No image digest: the image is published only on push to `main`, and the lineage review records the merge image's digest as the replacement final candidate. The replacement baseline and final candidate differ only in files the service does not execute (RK-26). No release member, route, public or compat byte changes. No QA verdict, acceptance token, PF09 status movement, Ops, deployment or closure.

## 1. What changed

| File | Change |
| :- | :- |
| `docs/runbooks/build_verify_release_rollback.md` | The seven replacements of the plan's section 6.4, applied by parsing them from the plan on `amthorn78/glow-docs` `main`: staging steps renumbered with a new step 1 (healthcheck) and step 4 (names capture), a health gate on step 2, a rehearsal bullet on step 6, one restating sentence on production step 3, one platform-facts row (section 4) |
| `docs/runbooks/build_verify_release_rollback.md.path_proof.txt`, `artifacts/evidence_index.jsonl`, `artifacts/evidence_index.jsonl.sha256` and their path proofs | Updater run in the same commit; the runbook alone fails `update_evidence_index.py --check` (plan M-4) |

No other file changed in the tested head. Unchanged: every script, the smoke, the drill tool, the guard, the key table, the image definition, every workflow, the classifier and the updater; production step 4's baseline digest (instruction R-2); the Rollback section; `README.md`, `AGENTS.md`, `docs/INDEX.md`, `docs/runbooks/incidents.md`.

## 2. Commands run on the tested head, with exit codes

| Command | Result |
| :- | :- |
| `python -m pytest -q tests/ops/test_runbook_commands.py` | exit 0; 5 passed (5 at the base) |
| `python tools/evidence/update_evidence_index.py --check` | exit 0 (before this record) |
| `python tools/evidence/generate_architecture_snapshot.py --check` | exit 0 |
| `ci/checks/check_mirror_schema.sh` (executed directly; the script is Python) | exit 0 |
| `python tools/evidence/orientation_demo.py --check` | exit 0 |
| `python tools/evidence/validate_evidence_paths.py` | exit 0 |
| `bash ci/checks/check_final_lf.sh` | exit 0 |
| `python -m pytest -q tests/evidence/test_evidence_index_missing_state.py -k "declared_families or checkout_indexes"` | exit 0; 3 passed |
| `python tools/ci/prepush_check.py --base 350b8e4… --head 5ea6523… lanes` | `lanes=PASS`; `evidence`, `release`; 0 changed-test targets. Read-only; not CI's result |
| `python tools/ci/prepush_check.py … membership`, one `--path` per changed path | `PASS`; admitted release 2.0.1, roster 52; all 6 paths `not-member` (INV-1) |

`release_id` stays `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70` (the membership check's admitted release; INV-2).

## 3. Acceptance results

**Item 1, the command-existence test.** `tests/ops/test_runbook_commands.py`: 5 passed on the tested head, 5 passed on the base. CI does not run this test for this change: `ci/checks/classify_ci_changes.py` selects it only for changes to `scripts/m10_cutover_guard.py` and `scripts/ops/post_deploy_smoke.py`, and the run below listed 0 changed-test targets. It is proven locally here and re-run on the current head by PR-35. Paths the new text names, beyond the base's, each existing: `adapter/probes.py`, `artifacts/ops/probes/readyz_not_ready_503.headers.txt`, `audit/ops/hde-epic044/wu-ops-02/v1/deployment.json`, `config/env_key_table_v1.json`, `tests/adapter/test_env_allow_list.py`.

**Item 2, the runbook's Index and Mirror rows and path proof are current.** `update_evidence_index.py --check` exit 0 on the tested head; the `evidence` lane passed in CI. The Human Index row holds the key `runbooks.build_verify_release_rollback_md` and its path only, unchanged. The Mirror row:

| | `sha256` | `size_bytes` |
| :- | :- | -: |
| Before (base) | `00e8a3396ba4b2c9f9be7ec0f2fbbf59199e3c306c95f6fcd443a0bc7975f181` | 21990 |
| After (tested head) | `9b26ad75b1203dc8b34a4591733bd9dee4a7639e0c9830d6c54671a268fd6d59` | 26273 |

**Item 3, pre-merge half: the image job's verification on the pull request.** Passed on the tested head. Workflow `image`, run 49118546304 (`pull_request`, attempt 1, head `5ea65230c87a860c80191966790fdd4aaed3fb2b`), job `verify / image` (151094338511): conclusion `success`, with the release pre-flight `summary:PASS`, `first_failure:NONE`, and `IMAGE_SHUTDOWN_PROOF:PASS`. Job `publish` (151094386941) was skipped, as on every pull request. The post-merge half (the published image's release metadata record, and its digest recorded as the replacement final candidate, distinct from `sha256:d64bdd8dbf9850128f2a3db35cbf27964cdc5aab7ab5422c803b440adbe490ad`) belongs to the lineage review.

**CI on the tested head.** Workflow `ci`, run 49118546225 (`pull_request`, attempt 1): job `test` (151094338047) `success`; `CI_CHANGE_CLASSIFICATION:event=pull_request;reason=selected_lanes;paths=6;lanes=evidence,release`; `CI_APPLICABILITY_AND_EXACT_HEAD_OK`.

## 4. The runbook, before and after

The runbook: before 199 lines, 21,990 bytes, SHA-256 `00e8a3396ba4b2c9f9be7ec0f2fbbf59199e3c306c95f6fcd443a0bc7975f181` (blob `4f805083`); after 207 lines, 26,273 bytes, SHA-256 `9b26ad75b1203dc8b34a4591733bd9dee4a7639e0c9830d6c54671a268fd6d59`, equal to the plan's section 6.4 result; `git diff --numstat` 15 added, 7 removed.

| Passage | Before | After |
| :- | :- | :- |
| Staging step 1 | "Deploy the candidate digest to staging." | New step 1 "Set and read back the healthcheck, before every activation." The old step 1, unchanged, is step 2, with two bullets: the activation is verified only once the platform reports the deployment healthy through `/readyz`; a start the environment guard refuses is named in the deployment's logs, keys only |
| Staging step 2 | "Read the deployment's digest." | Renumbered 3; text unchanged |
| Staging step 3 | "Run the smoke …" with `<digest read in step 2>` | New step 4 "Capture the serving process's environment names, keys only."; the smoke is step 5, with `<digest read in step 3>` |
| Staging step 4 | "A3, A4 and A7 on staging …" | Renumbered 6, text unchanged, with the bullet "A rehearsal uses a representative launch environment, not an empty one." |
| Staging step 5 | "A promotion requires the smoke's exit 0 …" | Renumbered 7; text unchanged |
| Production step 3 | "… the healthcheck path and the draining time, are the Ops Task Record's." | The same, then: "The healthcheck applies to every activation, each promotion and each rollback redeploy, as staging step 1 states it for staging." |
| Platform facts | Ten rows | A new row "The service's start-up environment" after "Deploy the change" |

The exact before and after text of every passage is the plan's section 6.4, to which the after text is byte-identical.

## 5. Each new platform statement and what it rests on

| Statement | Recorded fact and evidence path, or "unknown here" |
| :- | :- |
| The service's settings hold `healthcheckPath`, `healthcheckTimeout`, `drainingSeconds`, all `null` at WU-OPS-02's first staging activation | `settings` in `audit/ops/hde-epic044/wu-ops-02/v1/deployment.json` (blob `46ec8518`) |
| `/readyz` answers 200 only when ready, 503 when a prerequisite is false or the worker is stopping | Repository fact: `adapter/probes.py`; `artifacts/ops/probes/readyz_not_ready_503.headers.txt` |
| A SUCCESS deployment with a RUNNING instance is not a health report | `deployment_status` SUCCESS, `replica_status` RUNNING, `final_platform_status` CRASHED, `healthcheck_path` null, in the V-1 record |
| A refused start is named in the deployment's logs, keys only | `startup_refusal` (`source`: Railway deploymentLogs; names and exception class only; `value_collected` false) in the V-1 record |
| An SSH session's environment is not the start-up environment | `method` and `names` (33, no `container`) in `audit/ops/hde-epic044/wu-ops-01/runtime-keys.json`, against `startup_refusal.unknown_keys` `["container"]` in the V-1 record |
| The started service process holds `container`; neither the image configuration nor the service declares it | `startup_refusal`, `application_declares_container` false, `offline_reproduction.*.registry.container_in_declared_image_env` false, in the V-1 record; the key table admits it in `platform_keys.exact` (`config/env_key_table_v1.json`) |
| The invocation that sets and reads back the healthcheck settings; their timeout and draining values; the form of the platform's health report | Unknown here; the Ops Task Record's |
| The platform method of reading the serving process's names | Unknown here; the Ops Task Record's |
| Which platform layer sets `container`; the names production's start-up environment holds | Unknown here (still-unknown column of the new row) |

## 6. Secret scan

The added lines of the tested head (`git diff -U0 350b8e4 5ea6523`, 23 added lines) were searched case-insensitively for `api[_-]?key`, `secret`, `token`, `passw`, `bearer`, `authorization`, `private[_-]?key`, `BEGIN … KEY`, `ghp_`, `github_pat_`, `sk-…`, `AKIA…` and `://user:password@`. One line matched: the rehearsal bullet, on its words "never a secret", which carry no value. The runbook states names and settings only. This record's added lines carry no secret, header value or payload: the same search over this record matches only its nonclaims ("acceptance token"), this section's heading, its list of patterns, and the quoted words above.

## 7. For the Doc-Delta at the Epic's close

The release runbook's corrections: health-gated staging activation, representative launch environment, and the platform's start-up name (WU-REM-02) (Plan v1.3 §8.1). CF-1's drainage target, Glow Infrastructure's environment inventory, is the Product Owner's.
