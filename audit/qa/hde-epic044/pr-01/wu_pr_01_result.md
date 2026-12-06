# HDE-EPIC044 WU-PR-01 — PR result record: evidence registration by identity; Coagulation evidence families declared

- Change: HDE-EPIC044 (EPIC). Work unit: WU-PR-01 (Coagulation; Task HDE-COAG008; the families of Subtasks HDE-COAG001.7 and HDE-COAG003.4).
- Plan: `docs/ephemeral/HDE-EPIC044-WU-PR-01-pr-implementation-plan-v1.0.md` in `amthorn78/glow-docs` (Proceed given by the Product Owner). Instruction: `docs/ephemeral/HDE-EPIC044-WU-PR-01-pr-instruction-v1.0.md`.
- Base: `c28686fd9c2b3bbb6c043bb9c5d32e2818bf840f`. Migration commit: `3c4de507ecd752839b31f150fa9f6062a4c98a31`. This record is written in the second commit and carries no hash of its own commit; the PR-30 result in `amthorn78/glow-docs` maps this record's SHA-256 to the attested head.
- Interpreter: CPython 3.12.3; closed rails `LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0`.
- Nonclaims: no QA verdict, acceptance token, PF09 status movement, Ops, deployment or closure. Rows outside QA roots are not migrated.

## 1. Criterion 1 — byte identity at the migration commit

| File | Base SHA-256 | Migration commit SHA-256 |
| :- | :- | :- |
| `docs/evidence/INDEX.json` | `6fb1c501dc3d780bf0eebb80c461a28d57579bdb27a96797cbfbab7b0ae1bb38` | `6fb1c501dc3d780bf0eebb80c461a28d57579bdb27a96797cbfbab7b0ae1bb38` |
| `docs/evidence/INDEX.sha256` | `9cd5941941e346d97bc44d8418411b4e10e0dc53de3537fffb0ac011d75e6a75` | `9cd5941941e346d97bc44d8418411b4e10e0dc53de3537fffb0ac011d75e6a75` |
| `artifacts/evidence_index.jsonl` | `b8ea3463ee2d237f881a692216b4cc26f98532a7e31c296a5a0af82c5dd20592` | `b8ea3463ee2d237f881a692216b4cc26f98532a7e31c296a5a0af82c5dd20592` |
| `artifacts/evidence_index.jsonl.sha256` | `6cbc18bd46b8a06e291fc10a4563b81e8a3b0bc11ff3b1b4a7ee88914a7f63f6` | `6cbc18bd46b8a06e291fc10a4563b81e8a3b0bc11ff3b1b4a7ee88914a7f63f6` |

Command: `git diff --exit-code c28686fd 3c4de507 -- docs/evidence/INDEX.json docs/evidence/INDEX.sha256 artifacts/evidence_index.jsonl artifacts/evidence_index.jsonl.sha256 audit/gates/topology/orientation_demo.txt` — exit 0. Non-vacuity: the owner test `test_each_registration_reproduces_its_rows` (22 cases, one per change) removes the change's rows from the Index payload and regenerates the committed Index byte for byte; with the registration hidden too, the rows are absent. Release identity: `release_id` `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70`, unchanged (`python scripts/release_id_recompute.py --check-manifest-only`, exit 0); no changed path is a release member (`python tools/ci/prepush_check.py --path <p> membership` for all 50 changed paths: 50 not-member).

The CI evidence step at the migration commit (each command exit code):

```text
exit=0 :: python tools/evidence/update_evidence_index.py --check
exit=0 :: python tools/evidence/orientation_demo.py --check
exit=0 :: python tools/evidence/refresh_step_logs_manifest.py --check
exit=0 :: ci/checks/check_evidence_index_hash.sh
exit=0 :: python tools/evidence/validate_evidence_paths.py
exit=0 :: ci/checks/check_mirror_schema.sh
exit=0 :: ci/checks/check_final_lf.sh
exit=0 :: python tools/evidence/generate_architecture_snapshot.py --check
```

At the migration commit `python tools/evidence/generate_hde_epic043_v2_proof_family_record.py --check` exited 1 with `DRIFT:audit/qa/hde-epic043/pr-13/v2_proof_family_record.txt:input.tools/evidence/update_evidence_index.py.sha256`, by design: the record names the updater's SHA-256, and regenerating it there would have changed the Mirror. It is regenerated in the second commit, after the unit's last updater edit, and its `--check` exits 0 at the unit head.

## 2. Rows moved, rows left static, registration files (criterion 7)

253 rows under 22 changes' QA roots move: 167 from per-change lists and loaders into 18 Epic registration files, and the 86 CRD rows, whose admission moves into four CRD registration files while the rows stay generated from each CRD's validated check and close-run families.

| Change dir | Rows | Source in the registration | Registration file SHA-256 |
| :- | -: | :- | :- |
| `hde-crd-0001` | 11 | CRD family rows (admission only; the file lists no entries) | `d35627c64ab8e4b477a4e077fa8c3eccbfa0dd58163b6e465477b4249f84a68d` |
| `hde-crd-0002` | 31 | CRD family rows (admission only; the file lists no entries) | `562d866ce81718aafefd382ef071cab1fe9cb3fbabc696e4831908b1ce2c0c87` |
| `hde-crd-0003` | 21 | CRD family rows (admission only; the file lists no entries) | `2b55192f661c59db883699a69e1aff6327b9caf6504ef24e9e78db060bd38350` |
| `hde-crd-0004` | 23 | CRD family rows (admission only; the file lists no entries) | `e84987846be6314cad60c682147e899a9cb489111e80dfeb36c217667fd39752` |
| `hde-epic021` | 12 | entries | `d5a212c90e540daf89d520df17c420f5b993d42e564a7e56cd36631f63271bc7` |
| `hde-epic022` | 1 | entries | `ca5dc917b79d9d4c07e786a0409e95351916557b30031ce5d7ea1e4e052c7c54` |
| `hde-epic024` | 4 | entries | `8febd0e0a27080b0bd915763ee923f420530d443eeea13f159b243ab5a1ffcb6` |
| `hde-epic027` | 11 | entries | `72c2153d151775b2232d20750a6f1f81b9dc5d2c0ab8d39739aecf97e3baea85` |
| `hde-epic028` | 4 | entries | `952e003df468ddbac87803c099766a4109d997aa2915fd157f70176b8991d704` |
| `hde-epic029` | 7 | entries | `2c296da938e52ee3d91eb898550ce4bb7bb5a1a3000b12d95894b4586053c785` |
| `hde-epic030` | 13 | entries | `edd8980b57c887fec69017cceab2dd187e6a2b78cea195bc895e5d1537bed6ea` |
| `hde-epic031` | 11 | entries | `8c0b34ea0aec72ee3298feaee115457046c550bc666c884a28e29fe607f63ced` |
| `hde-epic033` | 3 | entries | `6922388a672540e22c13673718a81692fddb7a7469a23d88d110cb00da89367d` |
| `hde-epic034` | 10 | entries | `782ab9768f78731bf44da47293675c5cb38f3753aa131a3e4b9d679c21306e7c` |
| `hde-epic035` | 4 | entries | `0dddaeca7eaca5d31117db72f0e49e3957e1b296e489c25778d9eb6252aacf84` |
| `hde-epic036` | 4 | entries | `84d79421ec63d4825646d495dc20d1ab03ae3ea8b247e9992c46678f356241ae` |
| `hde-epic037` | 6 | entries | `355f745263ce58aff442ec332cf54ad29caab0906bb44f188d373e419b3754be` |
| `hde-epic039` | 3 | entries | `af299b7393a6e663c91b37a174bf8c264ba46efb635b9d6e26dbf6da58d3bf33` |
| `hde-epic040` | 13 | entries | `9b3f5aa3f49342e1bdda7d8d9753641441bd0f9514c4b4fb954a19cd9ad11221` |
| `hde-epic041` | 13 | entries | `9a6db52f395142dd4193b698347ce142db528ad713637c027342af627da03031` |
| `hde-epic042` | 13 | entries | `8a53d8cbd8f9e88b5db663473a0fff04ab233c43293390ab3105d79ea9f18891` |
| `hde-epic043` | 35 | entries | `7f95a82a71487c59a6c9f8ad6a013b72d33fb66d8768a1a9d694a4a2675023c1` |

Rows left static in the updater: 218 rows of the same lists whose path lies outside any QA root (`audit` 114, `artifacts` 76, `schemas` 15, `docs` 13). Reason: outside a QA root, so not a registration entry under R-15. The 266 carried-forward rows (44 under `audit/qa/`), the CRD close-pack pairs (6), the Epic close family (39), the HDE-EPIC043 smoke family (12) and the catalog rows (2) are untouched. `epic034.pr03.qa_meta_doc_deltas` stays in its list: its loader produces no row for it, so it is not moved.

The registration files were generated at the base by a scratch script from the unmodified updater's own producers (each moved row with `discovered_physical_path` renamed `path` and `epic_id` dropped), then written with sorted keys, two-space indentation and one final LF. The script is not committed.

## 3. Fields a loader computed, moved as literals

18 rows carry a `produced_at_utc` that a loader computed from another tracked file (HDE-EPIC033 3, HDE-EPIC034 8, HDE-EPIC036 1, HDE-EPIC037 6). The owner test `test_moved_computed_produced_at_still_equals_its_source` (18 cases) re-reads each source and asserts equality.

## 4. Registration refusals

All are `ValueError("<NAME>:<registration path>: <detail>")`; the detail names a key, an entry or a field, never a value.

| Name | Raised when |
| :- | :- |
| `EVIDENCE_REGISTRATION_NOT_REGULAR_FILE` | the file is not a regular file, or the QA root or `00_meta` is aliased |
| `EVIDENCE_REGISTRATION_NOT_STRICT_JSON` | not UTF-8, not JSON, or a repeated key |
| `EVIDENCE_REGISTRATION_INVALID_DOCUMENT` | the top level is not an object, a required field is missing, or `entries` is not a list |
| `EVIDENCE_REGISTRATION_SCHEMA_VERSION` | `schema_version` is not `evidence_registration.v1` |
| `EVIDENCE_REGISTRATION_FOREIGN_CHANGE` | `change_id` is not the directory's identity |
| `EVIDENCE_REGISTRATION_UNKNOWN_FIELD` | an unknown key at the top level or in an entry |
| `EVIDENCE_REGISTRATION_INVALID_ENTRY` | an entry is not an object, a required field is not a non-empty string, an optional field is not a string, `tokens` is not a list of non-empty strings, or the entry names the registration file or a path proof |
| `EVIDENCE_REGISTRATION_ENTRY_OUTSIDE_ROOT` | the path is absolute, contains `..`, is not normal, or is not under the change's QA root |
| `EVIDENCE_REGISTRATION_ENTRY_NOT_REGULAR_FILE` | the path is missing, aliased on its way, or not a regular file |
| `EVIDENCE_REGISTRATION_FOREIGN_KEY_PREFIX` | the key lacks the change's prefix (`audit.qa.hde_epicNNN.` or legacy `epicNNN.`; `audit.qa.hde_crd_NNNN.`) |
| `EVIDENCE_REGISTRATION_DUPLICATE_KEY` | a key repeats within the file |
| `EVIDENCE_REGISTRATION_DERIVED_ROW` | an entry names a row the updater derives for the same change (a CRD family row, a close-run primary, an Epic's acceptance-map viability log) |
| `CRD_QA_NOT_ADMITTED:<crd-id>: <reason>` | `crd_qa_admission` for a CRD with no registration or a malformed ID |

Declared families: `DECLARED_FAMILY_INCOMPLETE:<family>`, `DECLARED_FAMILY_COLLISION:<family>`, `DECLARED_FAMILY_INDEXED_BUT_ABSENT:<family>`, `DECLARED_FAMILY_ALIASED:<family>`.

## 5. Declared Coagulation families (the key table; criterion 5)

| Family | Member path | Key | At this unit's head |
| :- | :- | :- | :- |
| `dependency_lock` | `requirements.lock` | `build.requirements_lock` | absent |
| `sbom` | `sbom/cyclonedx.json` | `build.sbom.cyclonedx_json` | absent |
| `sbom` | `sbom/cyclonedx.json.sha256` | `build.sbom.cyclonedx_json_sha256` | absent |
| `start_command_capture` | `artifacts/proofs/start_command_capture.txt` | `runtime.start_command_capture_txt` | absent |
| `env_pins` | `artifacts/proofs/env_pins.txt` | `runtime.env_pins_txt` | present; row added |
| `internal_version` | `artifacts/ops/internal_version/body_get.json` | `INTVER_BODY_GET_V1` | present; carried row unchanged |
| `internal_version` | `artifacts/ops/internal_version/body_get.sha256` | `INTVER_BODY_GET_SHA256_V1` | present; carried row unchanged |
| `internal_version` | `artifacts/ops/internal_version/headers_get.txt` | `INTVER_HEADERS_GET_V1` | present; carried row unchanged |
| `internal_version` | `artifacts/ops/internal_version/headers_head.txt` | `INTVER_HEADERS_HEAD_V1` | present; carried row unchanged |
| `internal_version` | `artifacts/ops/internal_version/headers_cond_if_none_match.txt` | `INTVER_HEADERS_COND_IF_NONE_MATCH_V1` | present; carried row unchanged |
| `internal_version` | `artifacts/ops/internal_version/headers_cond_if_modified_since.txt` | `INTVER_HEADERS_COND_IF_MODIFIED_SINCE_V1` | present; carried row unchanged |
| `internal_version` | `artifacts/ops/internal_version/two_run_identity.log` | `INTVER_TWO_RUN_IDENTITY_V1` | present; carried row unchanged |
| `internal_version` | `artifacts/ops/internal_version/request_chain_manifest.json` | `INTVER_REQUEST_CHAIN_MANIFEST_V1` | present; carried row unchanged |
| `probes` | `artifacts/ops/probes/healthz_200.json` | `ops.probes.healthz_200_json` | absent |
| `probes` | `artifacts/ops/probes/healthz_200.headers.txt` | `ops.probes.healthz_200_headers_txt` | absent |
| `probes` | `artifacts/ops/probes/readyz_200.json` | `ops.probes.readyz_200_json` | absent |
| `probes` | `artifacts/ops/probes/readyz_200.headers.txt` | `ops.probes.readyz_200_headers_txt` | absent |
| `probes` | `artifacts/ops/probes/readyz_not_ready_503.json` | `ops.probes.readyz_not_ready_503_json` | absent |
| `probes` | `artifacts/ops/probes/readyz_not_ready_503.headers.txt` | `ops.probes.readyz_not_ready_503_headers_txt` | absent |
| `shutdown` | `artifacts/ops/probes/shutdown_sigterm.log` | `ops.probes.shutdown_sigterm_log` | absent |
| `writer_proofs` | `artifacts/proofs/production_writers_errors_headers.txt` | `proofs.production_writers_errors_headers_txt` | absent |
| `writer_proofs` | `artifacts/proofs/production_log_redaction.txt` | `proofs.production_log_redaction_txt` | absent |
| `release_dryrun` | `audit/gates/ops/release_dryrun.log` | `ops.gates.release_dryrun_log` | absent |
| `alerts` | `artifacts/ops/alerts/reader_availability_burn_rate.json` | `ops.alerts.reader_availability_burn_rate_json` | absent |
| `alerts` | `artifacts/ops/alerts/http_5xx_spike.json` | `ops.alerts.http_5xx_spike_json` | absent |
| `alerts` | `artifacts/ops/alerts/vendor_429_spike.json` | `ops.alerts.vendor_429_spike_json` | absent |
| `alerts` | `artifacts/ops/alerts/a7_header_health.json` | `ops.alerts.a7_header_health_json` | absent |
| `alerts` | `artifacts/ops/alerts/evidence_index_failure.json` | `ops.alerts.evidence_index_failure_json` | absent |
| `alerts` | `artifacts/ops/alerts/circuit_breaker_activation.json` | `ops.alerts.circuit_breaker_activation_json` | absent |
| `alerts` | `artifacts/ops/alerts/cache_budget.json` | `ops.alerts.cache_budget_json` | absent |
| `alerts` | `artifacts/ops/alerts/dashboard_hde_production.json` | `ops.alerts.dashboard_hde_production_json` | absent |
| `runbooks` | `docs/runbooks/build_verify_release_rollback.md` | `runbooks.build_verify_release_rollback_md` | present; row added |
| `runbooks` | `docs/runbooks/incidents.md` | `runbooks.incidents_md` | present; row added |

At the unit head the Index differs from the migration commit only by four added rows (none removed or changed): `runtime.env_pins_txt`, `runbooks.build_verify_release_rollback_md`, `runbooks.incidents_md`, and `audit.qa.hde_epic044.pr01.wu_pr_01_result` (this record). The `INTVER_*` rows are unchanged. Every row carries only its key and path; no key is an acceptance token.

## 6. Criterion 6 — validators of the migrated changes (unit-head content)

```text
exit=0 close-pack --check audit/EPIC-041_close_candidate_source.json :: EPIC_CLOSE_PACK_CHECK_OK:audit/EPIC-041_close_report.md:audit/EPIC-041_MANIFEST.json
exit=0 close-pack --check audit/EPIC-042_close_candidate_source.json :: EPIC_CLOSE_PACK_CHECK_OK:audit/EPIC-042_close_report.md:audit/EPIC-042_MANIFEST.json
exit=0 close-pack --check audit/EPIC-043_close_candidate_source.json :: EPIC_CLOSE_PACK_CHECK_OK:audit/EPIC-043_close_report.md:audit/EPIC-043_MANIFEST.json
exit=0 close-pack --check audit/HDE-CRD-0002_close_candidate_source.json :: EPIC_CLOSE_PACK_CHECK_OK:audit/HDE-CRD-0002_close_report.md:audit/HDE-CRD-0002_MANIFEST.json
exit=0 close-pack --check audit/HDE-CRD-0003_close_candidate_source.json :: EPIC_CLOSE_PACK_CHECK_OK:audit/HDE-CRD-0003_close_report.md:audit/HDE-CRD-0003_MANIFEST.json
exit=0 close-pack --check audit/HDE-CRD-0004_close_candidate_source.json :: EPIC_CLOSE_PACK_CHECK_OK:audit/HDE-CRD-0004_close_report.md:audit/HDE-CRD-0004_MANIFEST.json
HDE-CRD-0001 check family 10 close-run 0
HDE-CRD-0002 check family 21 close-run 9
HDE-CRD-0003 check family 11 close-run 9
HDE-CRD-0004 check family 12 close-run 10
HDE-EPIC041 epic close-run 9
HDE-EPIC042 epic close-run 10
HDE-EPIC043 epic close-run 10
```

The close-pack `--check` ran in committed mode. The legacy close packs of HDE-EPIC021, 022, 024, 027, 028, 029 and 030 have no writer `--check`; the CI qa-lane tests and `tests/qa/test_generate_epic_close_pack.py` are their checks. HDE-EPIC031, 033 to 037, 039 and 040 have no close pack and no family validator. The second Index writer (`tools/evidence/generate_epic030_pr01_normalization_evidence.py`) run in a scratch copy of the unit head left `docs/evidence/INDEX.json` byte-identical.

## 7. The CI evidence step at the unit head

```text
exit=0 :: python tools/evidence/update_evidence_index.py --check
exit=0 :: python tools/evidence/orientation_demo.py --check
exit=0 :: python tools/evidence/refresh_step_logs_manifest.py --check
exit=0 :: ci/checks/check_evidence_index_hash.sh
exit=0 :: python tools/evidence/validate_evidence_paths.py
exit=0 :: ci/checks/check_mirror_schema.sh
exit=0 :: ci/checks/check_final_lf.sh
exit=0 :: python tools/evidence/generate_architecture_snapshot.py --check
```

## 8. Doc-Delta items (for the Epic's close; not a canon edit)

- The registration schema (`evidence_registration.v1`), the two Epic key-prefix forms and the CRD form, and the migration boundary (rows under a QA root move; rows outside stay static; carried rows untouched).
- The family keys of section 5.
- Canon passages this unit makes stale: HDE Mechanics Guide's CRD admission and test-coverage passages, HDE Schemas and Artifacts' close-run family passage, HDE Build Checklist — Calcination's close-run passage and HDE Build Checklist — Coagulation's HDE-COAG008 inspection note describe `ADMITTED_CRD_QA`, which no longer exists. This is documentation-state drift that Task HDE-COAG008 directs, for the Product Owner's drainage.

## 9. Secret scan

No repository-wide secret-scan tool exists. Command, over the lines this unit adds: `git diff -U0 c28686fd | grep '^+' | grep -i -E '(api[_-]?key|authorization|bearer|password|secret|DATABASE_URL|HD_API_KEY|GEO_API_KEY|HDAPI_BASE_URL)'`. Hits: 5, all key names or prose moved verbatim from existing rows (`epic031.pr02.secret_redaction_scan` and its notes; two EPIC034 notes naming "Bearer" and "secret safety"). No value of a secret, header or payload. The same scan over the second commit's added lines hits only this section's own text and `docs/evidence/INDEX.json`, a single-line file whose existing rows name those words; the four rows this unit adds carry a key and a path only.
