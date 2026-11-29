# HDE-EPIC043 drain targets

Drain-targets ledger of HDE-EPIC043's close mutation set (CL-05). Each deferral and tracked issue below is named by its ID with its owner and drain target or route. None is a closure prerequisite, and none is drained by this close. Isis decided the closure (CL-E-10, `CLOSE`); applying a PF09 move, draining canon and updating a board are separate Product Owner actions.

## Build checklist register

- HDE-SEPA008: Task HDE-SEPA008 and Subtasks HDE-SEPA008.1 to .3 in HDE Build Checklist Separation, recorded Not done; the delivered change supports Done (R-10 to R-12). The vendored copy under `tools/pf_tool_inputs/documents/` predates the row (ISSUE-EPIC043-TI-03), so this deferral takes the ADR-status form. Owner: Product Owner.
- HDE-CONJ010: Task HDE-CONJ010 and Subtasks HDE-CONJ010.1 to .6 in HDE Build Checklist Conjunction; the delivered change supports Done, with the DEFERRED lines of .4 and .6 to HDE-COAG003.9 and .8 kept (ISSUE-EPIC043-TI-05). Owner: Product Owner.
- HDE-FERM009: Task HDE-FERM009 in HDE Build Checklist Fermentation, recorded Not done; the delivered change supports Done under HDE Build Notes 2.2 (synthetic population). Owner: Product Owner.
- HDE-DIST008: Task HDE-DIST008 and Subtasks HDE-DIST008.1 to .3 in HDE Build Checklist Distillation, recorded Partial; the delivered change supports Done, with the v2 predicate of Product Owner decision Q-03 for .3. Owner: Product Owner.
- HDE-COAG003: Subtasks HDE-COAG003.1, .5, .6 and .7 in HDE Build Checklist Coagulation, recorded Not done; the delivered change supports Done. Task HDE-COAG003 stays Partial and outside the inventory (HDE Build Notes 2.1 R-1). Owner: Product Owner.
- R-09: HDE-DIST008.3, delivered by the WU-PR-13 lineage (clean build and independent verify on the frozen candidate, bundle outside the repository, C-13). The approved QA Plan v1.1 binds AC-09 outside QA (its section 12), so no QA check maps it. Owner of its PF09 move: Product Owner.

No phase is declared exit-ready (HDE Build Notes 2.1 R-3; Change Process Guide section 6.7).

## Doc-Delta record of the close-owed paths (DELTA-007; CCR-E043-01)

Implementation Plan section 8.1 assigns this Doc-Delta content to the close. The doc-deltas ledger of this close is byte-identical to the Step-0B capture `audit/qa/hde-epic043/00_meta/doc_deltas.md`, which this close does not overwrite (HDE Schemas and Artifacts section 1.2; CCR-E043-01; closure decision section 9), so the resolved values are carried here. Each was re-read at `main` before this close and is unchanged since the tested commit; blobs are short git object names.

- DELTA-007, EC-02: `engine/magic10_v2/__init__.py` (`9c2be55c`, 250 bytes), `kernel.py` (`1ae7d370`, 13,326), `signals.py` (`b997c032`, 9,919), `calculation.py` (`525723d1`, 20,212), `compat.py` (`81a648c6`, 11,002).
- DELTA-007, EC-03: the v2 proof family `tests/m10_v2/` (25 files); the v2 golden path `tests/fixtures/magic10/v2/goldens.json` (`91e23a3c`, 31,071 bytes).
- DELTA-007, EC-04: the `band_edges.v2` tag in `artifacts/thresholds/band_edges.json` (`"schema": "band_edges.v2"`, `"source": "math/thresholds.json"`; `b5b65752`, 638 bytes).
- DELTA-007, EC-05: `tools/score_distribution/score_distribution.py`, `cut` and `observation` modes (`527ebd59`, 35,222 bytes).
- DELTA-007, EC-06: the v2 configuration path `catalog/magic10_mechanics_v2.json` (`9c2bcfce`, 10,149 bytes); the version-2 `math/thresholds.json` (`547aa9b2`, 543 bytes).
- DELTA-007, EC-07: release version 2.0.0, `catalog/manifest.json` (`8161fc68`, 6,803 bytes), 52 members, manifest digest `be9ec30aa100ba80c5ad9517ed3bfd2a42db9621a684769753403e01476046d0`.
- DELTA-007, EC-08: `tools/score_distribution/generate_observation_population.py` (`bbd85939`, 11,037 bytes); the observation population `tools/score_distribution/observation_population_v1.json` (`4989c7d2`, 443,348 bytes), pinned by `OBSERVATION_POPULATION_SHA256 = e7d206a2c5a280992f2da1716236c961bf063b9649037605b8c9c4b55e004a85`.
- DELTA-007, EC-09: `scripts/ops/post_deploy_smoke.py` (`7e9c9240`, 45,265 bytes); its captures under `audit/ops/hde-epic043/wu-ops-01/smoke/`.
- DELTA-007, EC-10: `scripts/m10_cutover_guard.py` (`2e090d86`, 27,062 bytes).
- DELTA-007, EC-11: `docs/runbooks/build_verify_release_rollback.md` (`60ebf614`, 8,236 bytes); `docs/runbooks/incidents.md` (`a5370f6f`, 3,262 bytes).
- DELTA-007, EC-12: unit evidence `audit/qa/hde-epic043/pr-10/` to `pr-14/`, one record and path proof each; Ops evidence `audit/ops/hde-epic043/wu-ops-01/` (64 files).
- DELTA-007, EC-13: `tests/tools/test_magic10_release_attestation_contract.py` (`e9b2b1b6`, 14,661 bytes).
- DELTA-007 drain target: HDE Schemas and Artifacts section 2.9 (the v2 configuration and contract paths) and section 8.14.2 (the `band_edges.v2` tag). Owner: Product Owner, through canon maintenance.
- WU-PR-11-R-2: the frontend bundle `artifacts/config_bundles/fe_bundle.json` carries no `source` pointer that HDE Schemas and Artifacts section 8.15.2 names; unchanged, as R-11 requires, and recorded here for the Doc-Delta owner at close. Drain target: HDE Schemas and Artifacts section 8.15.2. Owner: Product Owner.

## The Step-0B capture as recorded

- The capture's three BLOCKERS lines (the EI-2 and EI-3 live prerequisites of checks 7 to 11) were cleared when the Product Owner gave the authorizations and those checks passed (QA RCA section 4). The capture stays as recorded.
- DELTA-001: the writer held no HDE-EPIC043 QA registration; resolved by the QA registration landed in amthorn78/glow-hdengine-v2#878. Nothing drains.

## Canon and repository drainage

- DELTA-002: Implementation Plan section 5 names `bash` for two Python checks. Owner: Product Owner. Non-mandatory.
- DELTA-003: `ARCHITECTURE.md` does not name `engine/magic10_v2`. Owner: Product Owner or a documentation unit. Non-mandatory.
- DELTA-004: the `GET /api/compat/v1` probe body names `"schema": "v1"` while POST emits the v2 compat result. Owner: Product Owner. Non-mandatory.
- DELTA-005: canon describes the state before the cutover (RA-20261127-27, -28): PF01, PF02, PF05, PF07, PF12, PF14, PF19, PF29 and PF09.3 to PF09.7, as the Reality Audit section 12.4 lists. Owner: Product Owner, canon drainage after closure (Glow QA Guide section 3.1.3).
- DELTA-006: HDE Build Notes 2.20 R-1 is not drained into HDE CLI API Vendor Ref section 5.2.3, and 2.20's timestamp is blank. Owner: Product Owner.
- DELTA-008: Glow Infrastructure sections 3.1 and 9 lack the Railway project, service and environment identifiers that check 8 used (HDE Build Notes 2.23 R-5). Owner: Product Owner. Non-mandatory.
- CCR-E043-01: who writes the Step-0B capture; disposition (A), APPROVED; the reading of Implementation Plan section 8.1 was recorded at closure by Isis. Owner of any wording: Product Owner.
- CCR-E043-02: planned publication steps against the VCS boundary; disposition (A), APPROVED; the canon wording (Plan Templates, Glow QA Guide section 3.4.9, Change Process Guide section 0.7) and the PF09 row for per-Epic QA evidence registration. Owner: Product Owner.
- HDE Build Notes 2.1 to 2.27 for this change: retire or keep 2.1; drain 2.2 into HDE Math Spec section 5.3.7 and the HDE-FERM009 row; drain the Q-03 value into HDE Schemas and Artifacts section 6.2.1 and the HDE-DIST008.3 note (CC-5); drain the HDE-COAG003.5 wording (CC-6, CC-7); each addendum's own drain targets. Owner: Product Owner.

## Tracked issues

- ISSUE-EPIC043-TI-01: proved (release candidate branch; v1 retired by WU-PR-09); residual RA-20261127-17.
- ISSUE-EPIC043-TI-02: proved (Product Owner decision Q-02: version 2.0.0, build time 2026-11-19T05:48:28Z).
- ISSUE-EPIC043-TI-03: carried forward; the vendored PF copies under `tools/pf_tool_inputs/documents/` lag (PF10.md is v14.1.2; PF09.3 predates HDE-SEPA008) and lag further once PF09 moves. Owner: the owner of `tools/pf_tool_inputs/`, through the Product Owner.
- ISSUE-EPIC043-TI-04: proved (WU-PR-08 generator, pinned file, independence proof).
- ISSUE-EPIC043-TI-05: proved (Thoth's ruling applied; the DEFERRED lines stay).
- ISSUE-EPIC043-TI-06: closed by the Thoth Specification review v1.0, RL-1 to RL-3.
- ISSUE-EPIC043-TI-07: proved (admitted release; WU-PR-14 after OPS-30 accepted WU-OPS-01).
- ISSUE-EPIC043-TI-08: proved (G001 by WU-PR-04; G002 to G008 by WU-PR-10; the family by WU-PR-13).
- ISSUE-EPIC043-TI-09: carried forward for confirmation (RA-20261127-36). Owner: Product Owner.
- ISSUE-EPIC043-TI-10: carried forward; the acceptance-map canon question for a tokenless Epic. This close writes the acceptance map and viability log through the close-pack writer. Owner: Product Owner.
- ISSUE-EPIC043-TI-11: carried forward; drainage of HDE Build Notes 2.1 and 2.2. Owner: Product Owner.
- ISSUE-EPIC043-TI-12: carried forward, informational; the lineage of the design measurement. Owners: Product Owner and Thoth.
- ISSUE-EPIC043-TI-13: carried forward; records after closure (retire or keep 2.1, drainage, PF09 updates in five documents, Board Card). Owner: Product Owner.
- ISSUE-EPIC043-TI-14: proved for the Epic by Product Owner decision Q-03; drainage (CC-5). Owner: Product Owner.
- ISSUE-EPIC043-TI-15: carried forward; the HDE-COAG003.5 canon wording after Q-04. Owner: Product Owner.

## Deferred and accepted limits

- C-09: HDE-COAG003.8 and .9 (live current-row Gate readiness and user-bound Reader success) stay outside the Epic, DEFERRED with the App user model. Owner: a future Epic.
- C-16: production A7 success-route behaviour on a public route is not observed; the Product Owner's waiver covers the production smoke only. Owner: Product Owner (accepted risk).

## Routed items, follow-ups and Product Owner questions

- T-1: the HDE-EPIC042 close pack fails its own check with `ACCEPTANCE_MAP_STALE` since the v2 cut, by design. Owner: Product Owner, to name the re-record or drainage owner.
- S-4: the validation pair's `bash` form. Owner: Product Owner (canon and Plan wording).
- RA-20261127-35: any later edit of `tools/evidence/update_evidence_index.py` drifts the WU-PR-13 record (HDE Build Notes 2.24 R-5). This close edits no updater. Owner: each later unit; IA-30 or the Product Owner for an Epic-wide rule.
- RA-20261127-17: retired v1 modules stay tracked; `engine/magic10/thresholds.py` raises on import against version-2 thresholds. Owner: Product Owner, if removal is wanted.
- RA-20261127-18: v1 validators and stale docstrings in release members, unused helpers, a missing semantic bundle-schema test (C-3 to C-6). Changing a release member is a new cut. Owner: whole-change IA or Product Owner, to assign.
- RA-20261127-21: double validation per request. Owner: Product Owner, to assign.
- RA-20261127-24: the guard's entry-point set omits `adapter/wsgi.py`. Owner: the guard's owner.
- RA-20261127-25: classifier staleness. Owner: the classifier's owner.
- RA-20261127-29: the PF01 calibration label. Owner: Product Owner.
- RA-20261127-33: restore WU-PR-05 result v1.2 from its unreferenced commit, soon, before collection. Owner: Product Owner.
- RA-20261127-36: confirm TI-09. Owner: Product Owner.
- RA-20261127-05, RA-20261127-09, RA-20261127-10, RA-20261127-22: later-work questions (path-proof timestamps, JSON gate targets, the compat probe label, `ARCHITECTURE.md`). Owner: Product Owner.
- LR-1, LR-2: the WU-PR-12 integration writer's test-coverage observations. Owner: a later unit that touches that writer.
- LR-3: the WU-PR-13 writer's test-coverage observation. Owner: a later unit that touches that writer.
- WU-PR-11-O-1, WU-PR-11-O-2, WU-PR-11-O-3, WU-PR-11-O-4, WU-PR-11-O-5: the WU-PR-11 lineage review's observations, as recorded there. Owners: as recorded.
- WU-PR-12-F-2: carried from the WU-PR-12 lineage review. Owner: the EPIC024 QA tooling owner.
- WU-PR-13-O-1: a family-module change drifts the WU-PR-13 record, and the classifier selects its owner test only when the writer changes. Owner: the classifier's owner.
- WU-PR-07-M5-M8: guard branches M5 to M8 are not isolated by an owner test. Owner: Product Owner, if hardening is wanted.
- WU-PR-09-P-11: dead `REQUIRES_ADMITTED_RELEASE` paths of the P-11 generators and `scripts/scratch.py`. Owner: the generators' owner and the repository owner.
- WU-PR-01-SWEEP: the WU-PR-01 sweep-test candidate. Owner: Product Owner, to assign to the owner of `tools/ci/prepush_check.py`.
- WU-PR-15-O-1: the merge to `main` was expected to auto-deploy the unchanged release; not observed. Owner: Product Owner (Glow Infrastructure).
- WU-OPS-01-O-1: the rollback runbook's production no-A7-breakage and cache-inspection methods are unproven; moot while production has no A7 route and no cache. Owners: the Ops Task Record owner and the Product Owner.
- WU-OPS-01-TD-1: the creator IA's lesson for later Ops tasks. Owner: later Ops task authors.
- MB-097: CL-05 has no handoff from CL-E-10. Owner: GCFPE-MGMT-10.
- MB-100: close-time doc deltas meet a ledger that must stay byte-equal to the capture. Owner: GCFPE-MGMT-10.
