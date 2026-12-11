# HDE-EPIC044 WU-PR-12 — correction record (plan cycle 2): closed-rails refusal rules cover every rails-closed emitter

- Change: HDE-EPIC044 (EPIC). Work unit: WU-PR-12 (Coagulation; Subtasks HDE-COAG003.3 and HDE-COAG003.4 "advances", as the Plan maps them; status nonclaim). Requirement R-12 (repository part) / AC-12's labels.
- Plan: `docs/ephemeral/HDE-EPIC044-WU-PR-12-pr-implementation-plan-v2.0.md` in `amthorn78/glow-docs` (the re-plan); the Product Owner gave Proceed on it. Instruction: `docs/ephemeral/HDE-EPIC044-WU-PR-12-pr-instruction-v1.0.md`. Cause: `docs/ephemeral/HDE-EPIC044-WU-PR-12-pr-work-unit-lineage-review-v1.0.md`, finding F-1.
- Base: `b799ff0516027496929048a8ec9dab84a9919b44` (the merge of amthorn78/glow-hdengine-v2#910, cycle 1). Tested head: `1e112f908229b26c66bc7f3c17dc95edc2d59f4e`, the correction with its test and the README lines (3 files, +59 −21).
- This record is written in the evidence commit that follows the tested head and carries no hash of its own commit. The PR-30 result in `amthorn78/glow-docs` maps this record's SHA-256 to the tested head and holds the hosted CI results.
- Supersedes one statement of the cycle-1 record `audit/qa/hde-epic044/pr-12/wu_pr_12_result.md`: its list of the five refusal rules. Every other statement of that record stands; it is not edited, because it is the evidence attributed to #910 and describes `c61291cd8ac9f7fbba3afdb77b4aeb20c68d4f09`.
- Local interpreter: CPython 3.12.3, installed by `AGENTS.md`'s readiness rule (`INSTALLED_SET_OK:subset:17`; pytest 8.4.2); closed rails `LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0 PYTHONDONTWRITEBYTECODE=1`. `release_id` `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70`, unchanged (INV-2).
- Nonclaims: no response body, status, header, route or release member changed; no dashboard, panel or alert exists on any facility; no platform, registry, vendor or database call; no QA verdict, acceptance token, PF09 status movement or closure.

## 1. What changed

- **`REFUSAL_RULES`** (`adapter/logging_filter.py`) is now exactly the six rules whose handlers can answer the governed rails-closed token `ERR_WRITER_RAILS_CLOSED` (alias `rails_closed`). Their lines keep the six keys (`REQUEST_LINE_KEYS`) on every method and status, in every posture, inside HDE Governance §3.2's frozen seven `{at, route, status, duration_ms, idempotence_hash, release_id, correlation_id}`:

| Rule | Writer of the token in `adapter/http_reader.py` | Reached in |
| :- | :- | :- |
| `/ops/rails/refusal` | `_rails_refusal_response` | every posture (the canonical refusal probe) |
| `/ops/db/unavailable` | `ops_db_unavailable`, all three branches | `dev`, `test`, `local`; 404 in production |
| `/ops/writer/diagnostic` | `_retired_db_writer_error` | `dev`, `test`, `local` with the admin bearer and a retired transport key; 404 in production |
| `/dev/writer/conjunction` | `_retired_db_writer_error`; `_emit_conjunction_response`'s `VendorError` branch | `dev`, `test`, `local`; 403 in production |
| `/dev/sampler/conjunction` (added) | `_emit_conjunction_response`'s `VendorError` branch | `dev`, `test`, `local` with two person identifiers; 403 in production |
| `/dev/reader/conjunction` (added) | the same | the same |

- **`/internal/dev/sampler` is removed.** Its handler writes no rails-closed token (403, writer validation errors, 422 or 200). Its lines now carry the labelled line like every other rule; its class stays `/_other`.
- **The defect corrected (F-1).** Before this change, in the `dev`, `test` and `local` postures under closed rails, `GET /dev/sampler/conjunction` and `GET /dev/reader/conjunction` with person identifiers answered 503 `ERR_WRITER_RAILS_CLOSED` with lines carrying `outcome` and `rails_state`, two keys outside the seven. The production posture was not affected: those routes answer 403 there before their handlers.
- **The emission test** (`tests/compliance/test_production_request_line_labels.py`) now:
  - sends `GET` and `HEAD` of each conjunction rule with two person identifiers in its sweep;
  - in the development postures, also sends `POST /ops/writer/diagnostic` with `Authorization: Bearer admin-token` (the fixture value `tests/adapter/test_diagnostic_writer.py` uses) and `GET /dev/writer/conjunction` with persons, with `DB_BRIDGE_URL` present;
  - runs T1-2 in the `prod`, `dev`, `test` and `local` postures; every token-answering line has its rule in `REFUSAL_RULES` and exactly the six keys; the rules observed answering the token equal `{"/ops/rails/refusal"}` in `prod` and `REFUSAL_RULES` in each development posture.
- **README**: the WU-PR-12 section's request-line sentence names the six rules; its owner-tests line names the four postures.
- **Unchanged**: `adapter/factory.py`, the vocabulary, the eight definitions under `artifacts/ops/alerts/` and their test, the posture-proof tool and its proof, the architecture snapshot, the classifier, `AGENTS.md`, every release member including `adapter/http_reader.py`.

## 2. Acceptance items

| Item | Evidence |
| :- | :- |
| 1. Each emitted event carries only vocabulary labels and bounded values; a test fails on any other key or value. Read with the instruction §8.1: no closed-rails refusal line has a key outside Governance's seven | `tests/compliance/test_production_request_line_labels.py`, 29 passed at the tested head. Against the previous rule set (`b799ff0`'s `adapter/logging_filter.py`, the new test unchanged): `test_no_refusal_line_carries_a_key_outside_the_seven[dev]`, `[test]` and `[local]` failed (first failure: `GET /dev/reader/conjunction?a_user_id=…&b_user_id=…`, rule not in `REFUSAL_RULES`); 26 passed |
| 2. Every threshold, window and target equals the Governance value, by test | Unchanged; `tests/ops/test_alert_definitions.py` 16 passed at the tested head |
| 3. Each of the seven classes has a file `wired` or `not_wired` | Unchanged (the cycle-1 record, section 1) |
| 4. The definitions are indexed with path proofs | Unchanged: the eight `ops.alerts.*_json` rows are present; `update_evidence_index.py --check` exit 0. This record adds one row (862 → 863) |

## 3. In-flight decisions

NONE beyond the plan's D-1 to D-5. The records branch used is the session-assigned branch, recorded in the PR-30 result.

## 4. Commands and results

| Command (closed rails) | Result |
| :- | :- |
| `python -m pip install --require-hashes --only-binary=:all: -r requirements.lock`; `python -m pip install 'setuptools>=68' wheel -r requirements-dev.txt -e .`; `python tools/ci/requirements_lock.py installed --mode subset` | `INSTALLED_SET_OK:subset:17`; pytest 8.4.2 |
| The new test against the previous rule set (before the correction) | 3 failed (`[dev]`, `[test]`, `[local]` of T1-2), 26 passed |
| `python -m pytest -q -p no:cacheprovider tests/compliance/test_production_request_line_labels.py` at the tested head | 29 passed |
| `python tools/ci/prepush_check.py --base b799ff0 --head 1e112f9 lanes` | `CI_CHANGE_CLASSIFICATION:event=pull_request;reason=selected_lanes;paths=3;lanes=product,compat,release,bench`; 5 changed-test targets |
| The 5 changed-test targets | 41 passed |
| `tests/compliance`, `tests/ops/test_production_start_posture.py`, `tests/transport/test_ops_rails_refusal.py`, `tests/http/test_dev_conjunction_http.py`, `tests/adapter/test_diagnostic_writer.py`, `tests/tools/test_production_posture_proofs.py`, `tests/ops/test_metrics_vocabulary.py`, `tests/adapter/test_env_read_scan.py`, `tests/http/test_production_probes.py`, `tests/ops/test_post_deploy_smoke.py`, `tests/arch/test_arch_guards.py`, `tests/evidence/test_hdapi_v2_contract_inventory.py`, `tests/ops/test_alert_definitions.py`, `tests/evidence/test_http_reader_ci_ownership.py` | 608 passed |
| INV-3: `tests/compat tests/transport tests/reader_v1 tests/adapter tests/http` | 1,050 passed, 2 xfailed (pre-existing) |
| `tests/m10_v2/test_family_goldens.py tests/ops/test_post_deploy_smoke.py` | 95 passed |
| `python tools/evidence/update_evidence_index.py --check`; `python tools/evidence/generate_architecture_snapshot.py --check`; `ci/checks/check_mirror_schema.sh` (executed directly); `python tools/evidence/orientation_demo.py --check` | exit 0 each at the tested head; no generated output changed with the correction |
| `python tools/ci/start_command_capture.py --check`; `python tools/ops/probe_artifacts.py --check`; `python tools/ops/production_posture_proofs.py --check`; `python tools/ops/internal_version_artifacts.py --check` | `START_COMMAND_CAPTURE:PASS`; `PROBE_ARTIFACTS:PASS`; `PRODUCTION_POSTURE_PROOFS:PASS`; `INTERNAL_VERSION_EVIDENCE:CURRENT` |
| `python scripts/release_id_recompute.py --check-manifest-only` | exit 0 |
| `python tools/ci/prepush_check.py --path <each changed path> membership` | 3 of 3 not-member at the tested head; status PASS |
| Secret scan over the tested head's 59 added lines | 0 credential shapes. Token-like literals: the fixture value `admin-token` and the word "token" in prose only |

The evidence commit's own checks (this record, its registration entry and the updater's outputs) are recorded in the PR-30 result.

## 5. Invariants and secret safety

- INV-1: every changed path is not a release member (admitted release 2.0.1, roster 52). INV-2: `release_id` unchanged. INV-3: no response body, status or header changed; the goldens, parity and Reader suites pass.
- INV-10: no route, flag, token or top-level root. INV-13: no updater edit.
- INV-14: the line stays keys-only through the redaction filter; the change removes keys from refusal lines and adds none.

## 6. For the Doc-Delta at the Epic's close

- The refusal-rule set is the six rules above; its basis is the code's writers of `ERR_WRITER_RAILS_CLOSED`.
