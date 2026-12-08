# HDE-EPIC044 WU-PR-15 — PR result record: Ops evidence registration by identity under a change's own Ops root

- Change: HDE-EPIC044 (EPIC). Work unit: WU-PR-15 (Coagulation; Task HDE-COAG008 as HDE Build Notes addendum 2.11 R-1 extends it; Subtask HDE-COAG003.4, advances; status nonclaim). R-13 and AC-13 (route for Ops artifacts); R-15 and AC-15 unchanged.
- Plan: `docs/ephemeral/HDE-EPIC044-WU-PR-15-pr-implementation-plan-v1.0.md` in `amthorn78/glow-docs`; the Product Owner gave Proceed on it, accepting its section 14 O-1. Instruction: `docs/ephemeral/HDE-EPIC044-WU-PR-15-pr-instruction-v1.1.md`.
- Base: `067365ad78ac60146c42fa555970336eb90cff0a`. Tested head: `0533a445495835578fe5e9de9146cbbac186e43d` (the admission, its tests, the documentation, the regenerated bound record, the updater's outputs). Base to tested head: 10 files, +481 −30.
- This record is written in the evidence commit and carries no hash of its own commit. The PR-30 result in `amthorn78/glow-docs` maps this record's SHA-256 to the tested head.
- Local interpreter: CPython 3.12.3, installed by `AGENTS.md`'s readiness rule (`INSTALLED_SET_OK:subset:17`); closed rails `LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0 PYTHONDONTWRITEBYTECODE=1`; four CPUs. `release_id` `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70`, unchanged (INV-2).
- Nonclaims (the unit's): no Ops action, no Ops evidence and no Index row for any Ops evidence; no QA verdict, acceptance token, PF09 status movement, deployment or closure.

## 1. The admission

`tools/evidence/update_evidence_index.py`:

- **Shared loader.** The body of `change_registration` is the private `_admitted_registration(change_dir, area)`, `area` `"qa"` or `"ops"`, giving the root `audit/<area>/<change-dir>`. Every check, its order and its text are as before; the aliased-root text reads "the QA root is aliased" or "the Ops root is aliased". `change_registration`, `EvidenceRegistration`, `registered_changes`, `registered_entries`, `admitted_crd_qa` and `crd_qa_admission` keep their signatures and results.
- **Ops public names.** `OPS_REGISTRATION_KEY_RE` (`audit\.ops\.hde_(?:epic[0-9]{3}|crd_[0-9]{4,})\.`), `OpsEvidenceRegistration` (`change_id`, `ops_root`, `key_prefix`, `rel_path`, `entries`), `ops_change_registration(change_dir)`, `ops_registered_changes()`.
- **File and identity.** `audit/ops/<change-dir>/00_meta/evidence_registration.json`; schema `evidence_registration.v1` with the QA root's closed top and entry fields, strict JSON; `<change-dir>` `hde-epicNNN` or `hde-crd-NNNN`; `change_id` names that change; the identity field (`epic_id` or `crd_id`) is derived, never written.
- **Key prefixes.** `audit.ops.hde_epicNNN.` for an Epic, `audit.ops.hde_crd_NNNN.` for a CRD; no legacy form; keys unique.
- **Discovery.** Only the top level of `audit/ops/` is listed. A non-identity name, a plain file, a root without `00_meta/` or a `00_meta/` without the file registers nothing. Nothing below an Ops root is listed.
- **Collisions and re-runs.** In `_load_human_index`, retained Index rows whose key matches the Ops key form are claimed before the other claimers. Every other row source is assembled as before. An Ops entry whose key or whose path is among those rows is refused with `ROW_COLLISION`; otherwise its rows are appended before dedupe. So the Index rows of the Ops key form are exactly the admitted entries at every run: an unchanged entry re-emits its row, an amended entry replaces it, and a removed entry loses its row and Mirror line. The removed entry's path proof stays on disk until its owner deletes it (plan O-1 and O-2).
- **Isolation.** The Ops path never feeds `registered_changes`, `registered_entries`, `admitted_crd_qa`, `crd_qa_admission`, the CRD QA and close-pack loaders, or `_registered_rows`, so an Ops registration admits no CRD to QA publication.
- **Rows.** Each admitted entry gets one Index row (`artifact_key`, `discovered_physical_path`, the identity field, and the optional fields it carries), one Mirror line and its path proof, written by the existing build. The registration file is never a row. No Mirror or path-proof code changed. No import was added.

## 2. Refusals and key prefixes (item 8)

Each is `ValueError("EVIDENCE_REGISTRATION_<NAME>:audit/ops/<change-dir>/00_meta/evidence_registration.json: <detail>")`, whose detail names a key, an entry label or a field, never a value:

`NOT_REGULAR_FILE`, `NOT_STRICT_JSON`, `INVALID_DOCUMENT`, `SCHEMA_VERSION`, `FOREIGN_CHANGE`, `UNKNOWN_FIELD`, `INVALID_ENTRY`, `ENTRY_OUTSIDE_ROOT`, `ENTRY_NOT_REGULAR_FILE`, `FOREIGN_KEY_PREFIX`, `DUPLICATE_KEY`, and the new `ROW_COLLISION`. `DERIVED_ROW` remains the QA root's.

Key prefixes: `audit.ops.hde_epicNNN.` and `audit.ops.hde_crd_NNNN.`.

## 3. Acceptance items

| Item | Evidence |
| :- | :- |
| 1 | Section 4: at the unit head the Index differs from the base only by this record's row; the Mirror only by that row's line and the five named lines; the snapshot unchanged; no Index key of the Ops form; `ops_registered_changes()` empty; `--check` exit 0 |
| 2 | Owner tests in `tests/evidence/test_evidence_index_missing_state.py`: `test_ops_registration_refusals_are_named_and_leave_the_tree_unchanged` (every name but `ROW_COLLISION`, including an entry under the change's QA root, under another change's Ops root, the QA-root and legacy prefixes, another change's Ops prefix, a symlinked entry and an aliased directory component, the registration file and a path proof as entries, a duplicate key, the file as a directory and as a symlink); `test_an_aliased_ops_root_or_00_meta_is_refused_and_a_plain_file_is_not_a_change`; `test_an_ops_entry_another_row_source_produces_is_refused` (`ROW_COLLISION` on three real rows: `audit/ops/hde-epic037/ops-hde-epic037-001/adapter_mapping_result_summary.json`, `audit/ops/hde-epic043/wu-ops-01/smoke/body_get.json`, `audit/ops/hde-epic038/ops-03/checksums.sha256`, in `--check` and write mode); `test_no_other_row_source_produces_an_ops_key` |
| 3 | `test_a_new_epic_and_a_new_crd_register_ops_evidence_with_no_updater_edit`: `hde-epic998` and `hde-crd-9998` each register one Ops file; exact rows, one Mirror line and a path proof each; the updater's `--check`, `orientation_demo.py --check`, `check_mirror_schema.sh`, `validate_evidence_paths.py`, `check_evidence_index_hash.sh` and `check_lf_endings.py` exit 0 on that tree; a second run changes nothing; the updater's bytes are unchanged |
| 4 | `test_no_listing_infers_an_ops_row`: files under an existing Ops root, an identity-form Ops root without the file, and beside a registration with no entries give no row |
| 5 | WU-PR-01's owner tests pass in the same file. Base to head, `registered_changes()` returns 23 changes at both, 174 entries at the base and 175 at the head; the only difference is HDE-EPIC044's entry `audit.qa.hde_epic044.pr15.wu_pr_15_result`. `admitted_crd_qa()` is identical: HDE-CRD-0001 to HDE-CRD-0004 with their roots and prefixes. `test_an_ops_registration_admits_no_crd_to_qa_publication`: with an Ops file for HDE-CRD-9998, `crd_qa_admission` raises `CRD_QA_NOT_ADMITTED:HDE-CRD-9998: no evidence registration` and `publish_crd_check_family` refuses it |
| 6 | `test_the_epic044_ops_registration_admits_the_ten_wu_ops_01_paths`: in a temporary copy, placeholder files at the ten paths of the WU-OPS-01 Ops Task Record v1.0 §6 under `audit/ops/hde-epic044/wu-ops-01/` (`preflight.json`, `production-before.json`, `production-after.json`, `staging-posture.json`, `staging-identity.json`, `runtime-keys.json`, `platform-facts.json`, `actions.log`, `result.json`, `checksums.sha256`) are admitted, ten rows and ten path proofs; checks exit 0. Nothing from the copy is committed |
| 7 | `audit/qa/hde-epic043/pr-13/v2_proof_family_record.txt` regenerated with `--actor "HDE-EPIC044 WU-PR-15 PR-30 dedicated PR session"` (`APP_ENV=dev`) after the updater's final bytes; its `--check` exit 0; `tests/evidence/test_hde_epic043_v2_proof_family_record.py` 30 passed |
| 8 | The updater: before SHA-256 `aa26da1a1ebef6c0e7c04a2a6cdcd7d3ef7d44a40cc909c74f4f4154d2d81639`, 258,137 bytes; after `186d8be81ccc60bf637e654c3ff5f6e9370eca432fc32d5eaea3b7330d47eb10`, 263,096 bytes. The bound record: before `bcf648f0cb2b65e45bf91170bbad8bdd8ace8c06ac5747c6679fa84e650b8a16`, after `edfa51cd904abba7d889693275b63f00fefad5e997bdcae4b25ac54fb91c5b16` (38,686 bytes both). Refusal names and key prefixes: section 2 |

S-5 behaviour: `test_ops_rows_are_the_admitted_entries_on_every_run` (an unchanged re-run is byte-identical; an amended entry with unsorted `tokens` replaces its row and the next run is byte-identical; an emptied file drops the row and its Mirror line, and the checks pass). `test_the_index_ops_rows_are_exactly_the_admitted_entries` holds on the checkout. Nine of the ten new tests fail against the base updater; the no-inference test passes there by design.

## 4. Item 1 at the unit head

Compared with the base by (`artifact_key`, `discovered_physical_path`), computed on the evidence commit's tree:

- Human Index: 828 rows at the base, 829 at the head. Added exactly `audit.qa.hde_epic044.pr15.wu_pr_15_result` at `audit/qa/hde-epic044/pr-15/wu_pr_15_result.md`; no row removed or changed. The sentinel `docs/evidence/INDEX.sha256` changes as that row requires.
- Machine Mirror: 828 lines at the base, 829 at the head. Added that row's line. Changed exactly five lines, in these fields only:
  - `docs.evidence.INDEX.sha256`: `sha256`;
  - `epic043.pr13.v2_proof_family_record` (the bound record): `sha256` (its size is unchanged at 38,686 bytes);
  - `index.human_index`: `sha256`, `size_bytes`;
  - `index.machine_mirror`: `sha256`, `size_bytes`;
  - `topology.orientation_demo`: `produced_at_utc`, `sha256`.

  Every other Mirror line is unchanged, the architecture snapshot's (`epic038.pr04.architecture_snapshot`) included; the snapshot's SHA-256 is `643c08b4271831e6686cc073a629700a6a22b92275470d91132ada8b1791da90` at the base and the head. "Differs only by" permits a subset (addendum 2.12 R-1).
- No Index key matches `OPS_REGISTRATION_KEY_RE`, `ops_registered_changes()` is empty, and the 86 rows under `audit/ops/` are unchanged: no Ops root in the tree registers a row.
- `python tools/evidence/update_evidence_index.py --check` exit 0.

## 5. Commands and results

At the tested head, each exit 0:

- `python tools/evidence/update_evidence_index.py --check`; `python tools/evidence/orientation_demo.py --check`; `python tools/evidence/refresh_step_logs_manifest.py --check`; `ci/checks/check_evidence_index_hash.sh`; `python tools/evidence/validate_evidence_paths.py`; `ci/checks/check_mirror_schema.sh` (executed directly); `ci/checks/check_final_lf.sh`; `python tools/evidence/generate_architecture_snapshot.py --check` (snapshot SHA-256 `643c08b4271831e6686cc073a629700a6a22b92275470d91132ada8b1791da90`, as at the base).
- `APP_ENV=dev python tools/evidence/generate_hde_epic043_v2_proof_family_record.py --check`.
- `python3 ci/checks/check_agents_md_citations.py`: `AGENTS_MD_CITATIONS_OK`.
- pytest, one file per process, `APP_ENV=dev`: `tests/evidence/test_evidence_index_missing_state.py` 142 passed (848 s); `tests/evidence/test_evidence_tool_ownership.py` 27; `tests/evidence/test_hde_epic043_v2_proof_family_record.py` 30; `tests/config/test_config_artifacts.py` 188; `tests/evidence/test_evidence_skeleton.py` 33; `tests/evidence/test_machine_mirror_self_proof.py` 12; `tests/evidence/test_orientation_demo.py` 3; `tests/ops/test_evidence_index.py` 28; `tests/qa/test_epic020_qa_docs.py` 3.
- `python tools/ci/prepush_check.py --no-run lanes membership build-notes` over the ten changed paths: lanes `evidence` and `release`; changed-test targets `tests/config/test_config_artifacts.py`, `tests/evidence/test_evidence_tool_ownership.py`, `tests/evidence/test_hde_epic043_v2_proof_family_record.py`; all ten paths `not-member` of the 52-member `2.0.1` roster (INV-1); `PASS`.

The hosted `ci` and `image` runs on the tested head and on the evidence commit are recorded in the PR-30 result, `docs/ephemeral/HDE-EPIC044-WU-PR-15-pr-implementation-result-v1.0.md` in `amthorn78/glow-docs`, not here: this record is written before those runs finish.

## 6. Invariants and secret safety

- INV-1: every changed path `not-member`. INV-2: `release_id` unchanged. INV-3: the goldens, parity proofs and Reader regression tests run in the `release` lane. INV-4: the only root file changed is `AGENTS.md`; no file production executes changes. INV-5: Coagulation only. INV-10: no new top-level root, route, flag or token; new directory `audit/qa/hde-epic044/pr-15/` only. INV-13: the Epic's third and last updater edit (WU-PR-01, WU-PR-05, WU-PR-15). INV-14: below.
- Secret scan: credential-shape patterns, header values of secret-bearing headers and payload bodies over the 481 added lines of the tested head and this record: one hit, the string `/etc/passwd` in a test as an absolute path the admission refuses. No value of a secret.
- No file under `audit/ops/` is added or changed; no Ops registration file is on the branch.

## 7. For the Doc-Delta at the Epic's close

- The Ops registration file: path `audit/ops/<change-dir>/00_meta/evidence_registration.json`; schema `evidence_registration.v1`; key prefixes `audit.ops.hde_epicNNN.` and `audit.ops.hde_crd_NNNN.`; refusals of section 2.
- A removed Ops entry leaves its path proof on disk until its owner deletes it (plan O-2).
- The Plan's common acceptance writes `bash ci/checks/check_mirror_schema.sh`; the script is Python and is run executed directly, as CI does (plan O-3).
- Drainage of addendum 2.11 R-1 to Task HDE-COAG008 is the Product Owner's.
