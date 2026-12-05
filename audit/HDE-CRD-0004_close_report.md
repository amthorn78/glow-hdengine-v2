# HDE-CRD-0004 Close Report

This close report is derived only from exact tracked repository inputs.

## QA Rails — Open/Close (Final PR)

- Close mutation set rails: closed (`ALLOW_NETWORK=0`, `APP_ENV=dev`, `LANG=C`, `LC_ALL=C`, `SAFE_MODE=1`, `TZ=UTC`); the writer refuses any other posture.
- Closure decision: SATISFIED
- Decision posture: review-trace-only

## Acceptance and evidence pointers

- `audit/qa/hde-crd-0004/qa_step_logs_manifest.json`
- `audit/docdeltas/hde-crd-0004_doc_deltas.md`
- `audit/docdeltas/hde-crd-0004_drain_targets.md`
- `audit/qa/hde-crd-0004/close/`

## Exact-source acceptance

Requirement source: HDE-CRD-0004 Specification v1.1 (HDE-CRD-0004-SPECIFICATION, approved; SHA-256 69ca20b5ca3ab4e13acf5dda9eed3ffb2b200da4379b41119f92819764b90ce9) with Specification Delta 01 v1.0 (SHA-256 6a52d6ed5fd22a84f5605d9f16c4e93a0dec6b971d6610245b98f4c91d252535) and Delta 02 v1.0 (SHA-256 250abae849ccb0a0c5f05f49ebc5270ed05d286522e5ed85361fa661fcf58d6b), both approved. Each criterion is one of its requirement IDs, as the candidate source records them: `S01`, `S02`, `S03`, `S04`, `S05`, `S06`, `S07`, `S08`, `S09`; criterion text is not copied.

Implementation plan: HDE-CRD-0004 Implementation Plan v1.1 (approved by review v1.1; SHA-256 cb45a49c0f7eb81ef14c41f015ce809177472e3c6568583cc5d98f9cf0b2716c), unchanged, with approved Plan Delta 01 v1.0 (SHA-256 9e4c2b0161621bc57d1486e0968667a7af92fa65d7fbb639bc9142a67a8ca269) and the remediation overlay of review A-09 and A-25 v1.0 (SHA-256 a9c1f328527ad4e311fd8d834b94b2574f17dc2ba8c5d95038b640403f07d87c).

Authorized decision: the QA report HDE-CRD-0004 final QA Report v1.0 (HDE-CRD-0004-QA-120-QA-REPORT, verdict PASS, Live test RAN; SHA-256 88f8b7ea6a8a3fed4e5e658717b1ca0648936c7a3c972b0a86488e4e0be02db4), verdict `PASS`. Each MET criterion binds the primary of a PASS check whose QA plan mapping names it.

- `S01`: MET; evidence `qa_manifest` (`audit/qa/hde-crd-0004/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-crd-0004/checks/qa-03-bound-ci-coverage/primary.log`); limitation: S01-a rests on the bound hosted coverage of the merged units that check 3 confirms applies at the tested tree; no local re-execution of the note's owner cases is claimed.
- `S02`: MET; evidence `qa_manifest` (`audit/qa/hde-crd-0004/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-crd-0004/checks/qa-03-bound-ci-coverage/primary.log`), `qa_check_05` (`audit/qa/hde-crd-0004/checks/qa-05-s02-import-and-absence/primary.log`); limitation: S02 is met against its measure as Specification delta 01 amends it: the import of every tracked module under engine and adapter finds no failure naming either deleted module. The two failures outside S02, adapter.gunicorn.conf and engine.presets.loader, are not judged here and stay with candidate K-1.
- `S03`: MET; evidence `qa_manifest` (`audit/qa/hde-crd-0004/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-crd-0004/checks/qa-03-bound-ci-coverage/primary.log`), `qa_check_11` (`audit/qa/hde-crd-0004/checks/qa-11-deployed-reader-syn/primary.log`), `qa_check_12` (`audit/qa/hde-crd-0004/checks/qa-12-live-compat-cli/primary.log`); limitation: S03-a and S03-b rest on bound hosted coverage; S03-c is live, on the CLI and the deployed service. S03-d, the before and after timing pair, is bound to the WU-PR-08 lineage review section 6 and decided by no check. No production timing and no user-visible effect is claimed.
- `S04`: MET; evidence `qa_manifest` (`audit/qa/hde-crd-0004/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-crd-0004/checks/qa-03-bound-ci-coverage/primary.log`); limitation: Tools 1 to 4 are retired, not migrated, under the Product Owner's Q-02 decision (HDE Build Notes 2.7); their committed outputs stay as frozen history. S04-a rests on bound hosted coverage and the WU-PR-06 lineage review.
- `S05`: MET; evidence `qa_manifest` (`audit/qa/hde-crd-0004/qa_step_logs_manifest.json`), `qa_check_04` (`audit/qa/hde-crd-0004/checks/qa-04-s05-interpreter-venue/primary.log`); limitation: A venue-specific claim: check 4 ran the sweep and leak tests with ruby beside the interpreter, and its listing of the interpreter directory is the venue evidence. The agent container's other contents are not claimed.
- `S06`: MET; evidence `qa_manifest` (`audit/qa/hde-crd-0004/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-crd-0004/checks/qa-03-bound-ci-coverage/primary.log`), `qa_check_08` (`audit/qa/hde-crd-0004/checks/qa-08-s06-live-instance/primary.log`); limitation: Delta 02's bounded exception applied only at WU-PR-07's head and expired at WU-PR-08's head, where S06 held in full. WU-REM-01 extended the record class to the engine-core records (A-09; HDE Build Notes 2.18). Check 8 records the rule on the real admission pull request, #893.
- `S07`: MET; evidence `qa_manifest` (`audit/qa/hde-crd-0004/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-crd-0004/checks/qa-03-bound-ci-coverage/primary.log`), `qa_check_07` (`audit/qa/hde-crd-0004/checks/qa-07-s07-document-citations/primary.log`); limitation: S07-a rests on the bound release lane; S07-b is a static search at the tested tree, every hit classified, with no active citation of the retired full mode.
- `S08`: MET; evidence `qa_manifest` (`audit/qa/hde-crd-0004/qa_step_logs_manifest.json`), `qa_check_06` (`audit/qa/hde-crd-0004/checks/qa-06-s08-close-packs/primary.log`); limitation: Five committed close packs passed their check at their write commit in a clean clone; 935 owner cases passed across two invocations, two of them on a relatime scratch mount after a venue skip (deviation D-2).
- `S09`: MET; evidence `qa_manifest` (`audit/qa/hde-crd-0004/qa_step_logs_manifest.json`), `qa_check_01` (`audit/qa/hde-crd-0004/checks/qa-01-preflight/primary.log`), `qa_check_03` (`audit/qa/hde-crd-0004/checks/qa-03-bound-ci-coverage/primary.log`), `qa_check_09` (`audit/qa/hde-crd-0004/checks/qa-09-deployed-identity/primary.log`); limitation: The 2.0.1 manifest holds a 40-hex build_commit that is an ancestor of the tested tree with member bytes equal. The deployed read matched at 02:22Z on 2026-12-05; whether production still served that commit after #894's merge was not read (QA110-O02).

## Coverage versus the QA plan

QA plan: HDE-CRD-0004 QA Plan v1.1 (HDE-CRD-0004-QA-50-QA-PLAN, approved at QA-70 review v1.1; SHA-256 8d47fdbd3af06bf09f5a8fb5d7b106771629ec7212adaadaac8cbddde5fd06c0). Each planned check, in plan order, with the criteria its mapping names, its QA ledger status as a coverage status and its closeout impact.

- 1. `qa-01-preflight` (`S09`): PASS; closeout impact: closure gate met
- 2. `qa-02-doc-delta-capture` (no criteria): PASS; closeout impact: closure gate met
- 3. `qa-03-bound-ci-coverage` (`S01`, `S02`, `S03`, `S04`, `S06`, `S07`, `S09`): PASS; closeout impact: closure gate met
- 4. `qa-04-s05-interpreter-venue` (`S05`): PASS; closeout impact: closure gate met
- 5. `qa-05-s02-import-and-absence` (`S02`): PASS; closeout impact: closure gate met
- 6. `qa-06-s08-close-packs` (`S08`): PASS; closeout impact: closure gate met
- 7. `qa-07-s07-document-citations` (`S07`): PASS; closeout impact: closure gate met
- 8. `qa-08-s06-live-instance` (`S06`): PASS; closeout impact: closure gate met
- 9. `qa-09-deployed-identity` (`S09`): PASS; closeout impact: closure gate met
- 10. `qa-10-deployed-commit` (no criteria): PASS; closeout impact: closure gate met
- 11. `qa-11-deployed-reader-syn` (`S03`): PASS; closeout impact: closure gate met
- 12. `qa-12-live-compat-cli` (`S03`): PASS; closeout impact: closure gate met

## Delivered scope

- S08: check mode verifies a committed close pack against its bound inputs at the commit that wrote it; the pack being written is still checked against the current tree.
- S06: CI selects a governed evidence record's owner test from the record's own bound-input list, and a pull request that changes a bound input re-derives the record with its own writer; extended to the engine-core JSON records.
- S01 and S05: the pre-push documentation_only note derived from the workflow's path filter, and a private interpreter directory first on the child's PATH.
- S07: the release recompute script's full check mode retired, refusing with a message naming --check-manifest-only, and the documents citing it corrected.
- S02: the two retired v1 threshold modules that failed at import deleted, and the cutover guard checks both absent.
- S04: the six failing QA and validation tools retired with their reasons in tests/retired_tests.md, their outputs kept as frozen history.
- S03: compat admission once per process keyed by the release digest, and validation once per calculation, with goldens byte-equal and the timing pair recorded.
- S09: release 2.0.1 cut with a 40-hex build_commit in catalog/manifest.json, and runtime identity derived from the packaged manifest.
- Release 2.0.1 promoted to main by fast-forward and deployed, its identity confirmed on the deployed service.
- Final repository documentation, and the A-25 correction with the four D-7 corrections and the G-1 and G-2 lines.
- CD-1: HDE-CRD-0004 admitted by its own row in ADMITTED_CRD_QA, with the HDE-EPIC043 pr-13 record re-derived in the same pull request.

## PR-to-deliverable allocation

- `WU-PR-01`: S08: check mode verifies a committed close pack against its bound inputs at the commit that wrote it; the pack being written is still checked against the current tree.
- `WU-PR-02`: S06: CI selects a governed evidence record's owner test from the record's own bound-input list, and a pull request that changes a bound input re-derives the record with its own writer; extended to the engine-core JSON records.
- `WU-REM-01`: S06: CI selects a governed evidence record's owner test from the record's own bound-input list, and a pull request that changes a bound input re-derives the record with its own writer; extended to the engine-core JSON records.
- `WU-PR-03`: S01 and S05: the pre-push documentation_only note derived from the workflow's path filter, and a private interpreter directory first on the child's PATH.
- `WU-PR-04`: S07: the release recompute script's full check mode retired, refusing with a message naming --check-manifest-only, and the documents citing it corrected.
- `WU-PR-05`: S02: the two retired v1 threshold modules that failed at import deleted, and the cutover guard checks both absent.
- `WU-PR-06`: S04: the six failing QA and validation tools retired with their reasons in tests/retired_tests.md, their outputs kept as frozen history.
- `WU-PR-07`: S03: compat admission once per process keyed by the release digest, and validation once per calculation, with goldens byte-equal and the timing pair recorded.
- `WU-PR-08`: S03: compat admission once per process keyed by the release digest, and validation once per calculation, with goldens byte-equal and the timing pair recorded.
- `WU-PR-08`: S09: release 2.0.1 cut with a 40-hex build_commit in catalog/manifest.json, and runtime identity derived from the packaged manifest.
- `WU-OPS-01`: Release 2.0.1 promoted to main by fast-forward and deployed, its identity confirmed on the deployed service.
- `WU-DOC-01`: Final repository documentation, and the A-25 correction with the four D-7 corrections and the G-1 and G-2 lines.
- `WU-REM-02`: Final repository documentation, and the A-25 correction with the four D-7 corrections and the G-1 and G-2 lines.
- `#893`: CD-1: HDE-CRD-0004 admitted by its own row in ADMITTED_CRD_QA, with the HDE-EPIC043 pr-13 record re-derived in the same pull request.

## Reuse boundary

- The v2 close-pack writer, the canonical evidence updater, the QA harness and the CRD close-run family are reused as HDE-CRD-0002 delivered them, with HDE-CRD-0003's amendments and this change's S08 check-mode amendment; this close adds no tool.
- Release 2.0.0 and its 52 members are the inherited baseline that the 2.0.1 cut replaced; 2.0.0's manifest is unchanged in history.
- Check 3 binds the hosted CI coverage of the merged units at their merge on main instead of re-running 4,845 tests, and applies it to the tested tree by classifier replay and scope comparison.

## Deferrals

- `K-1`: ADR status Candidate for the cycle gap scan, normal priority, Product Owner; rationale: Repository hygiene and tooling robustness: scripts/scratch.py (C-08), engine/presets/loader.py (A-15), the rest of the v1 package (C-09), the TMPDIR fragility (A-19), the close-pack DIRTY_TREE refusal on ignored files, the stale expected-failure reasons (DELTA-007) and QA50-F17.
- `K-2`: ADR status Candidate for the cycle gap scan, low priority, Product Owner; rationale: Member-code text and dead code (C-04, A-11, A-12), to ride the next release cut that changes those members.
- `K-3`: ADR status Candidate for the cycle gap scan, low priority, Product Owner; rationale: Cutover-guard coverage (C-05), for the next configuration-changing release with its own business case.
- `K-4`: ADR status Candidate for the cycle gap scan, high priority, Product Owner; rationale: Reproducible deployment: locked hashed dependencies installed at build, build-once and promote-by-digest, one authoritative start command (CC-4; D-5, D-6).
- `CC-1`: ADR status Approved for drainage at closure; Product Owner, through canon maintenance; rationale: HDE Mechanics Guide 13.1 states build_commit as the full 40-hex commit recorded at the cut (D-4).
- `CC-2`: ADR status Approved for drainage at closure; Product Owner, through canon maintenance; rationale: Canon passages naming the six retired S04 tools state their retirement by WU-PR-06 (D-4).
- `CC-3`: ADR status Approved for drainage at closure; Product Owner, through canon maintenance; rationale: Canon passages on the two v1 threshold modules state their deletion by WU-PR-05 (D-4).
- `CCR-C4-01`: ADR status Approved; drainage pending with the Product Owner; rationale: Glow QA Guide 3.5.7 gains a CRD sentence for vendor evidence carried in the check's primary.
- `D-6`: ADR status Deferred to the Product Owner, as Glow Infrastructure owner; rationale: Railway's identifiers and the observed start command drain into Glow Infrastructure 2.2 and 10.1 (DELTA-004, DELTA-005; QA50-F08).
- `HDE-EPIC043-ADR-01`: ADR status Drainage pending with the Product Owner, through the implementing change's doc deltas; rationale: ADR-01's drain targets restricted to this change: HDE Schemas and Artifacts, the PF09 notes of HDE-DIST006.1 and HDE-COAG001.4; the registration route targets stay with HDE-COAG008.
- `QA110-O02`: ADR status Open at the Product Owner's choice; rationale: Production probably redeployed after #894's merge; runtime roots are byte-equal to the tested tree, and no fresh read was authorized.
- `RR-1`: ADR status Deferred to the next release Plan's owner; rationale: A release-member change to an engine-core input before a cut fails CI by design since WU-REM-01.
- `RC-1`: ADR status Deferred to the GCFPE-MGMT-10 maintenance owner; rationale: Part c: the QA harness cannot distinguish a mis-stated predicate from a product failure; a prompt-ecosystem gap, no prompt edited.

## Later-drain PF-canon update statements

- Affected PF canon homes: HDE Mechanics Guide. Locators: 13.1. Current canon posture: States build_commit as a short value and optional (CC-1). Supported later-drain action: `No status change recommended`. Drain readiness: `Supportable from repo evidence`. Evidence basis: `qa_check_01` (`audit/qa/hde-crd-0004/checks/qa-01-preflight/primary.log`), `qa_check_09` (`audit/qa/hde-crd-0004/checks/qa-09-deployed-identity/primary.log`). Close expectation: after a separate canon-only drain step
- Affected PF canon homes: HDE Governance; Change Process Guide; HDE Schemas and Artifacts; HDE Mechanics Guide; HDE Build Checklist Separation; Reality Audits. Locators: The passages naming the six retired S04 tools, as DELTA-002 lists them. Current canon posture: Names the six S04 tools as current tools (CC-2). Supported later-drain action: `No status change recommended`. Drain readiness: `Supportable from repo evidence`. Evidence basis: `qa_check_02` (`audit/qa/hde-crd-0004/checks/qa-02-doc-delta-capture/primary.log`), `qa_check_03` (`audit/qa/hde-crd-0004/checks/qa-03-bound-ci-coverage/primary.log`). Close expectation: after a separate canon-only drain step
- Affected PF canon homes: HDE Architecture; HDE Mechanics Guide; HDE Build Checklist Dissolution. Locators: The passages stating that the two v1 threshold modules remain tracked or fail at import. Current canon posture: States the two v1 threshold modules as tracked (CC-3). Supported later-drain action: `No status change recommended`. Drain readiness: `Supportable from repo evidence`. Evidence basis: `qa_check_05` (`audit/qa/hde-crd-0004/checks/qa-05-s02-import-and-absence/primary.log`). Close expectation: after a separate canon-only drain step
- Affected PF canon homes: Glow Infrastructure. Locators: 2.2; 10.1. Current canon posture: Records the production service identifiers as TBD and its live start setting as not verified (D-6). Supported later-drain action: `No status change recommended`. Drain readiness: `Supportable from repo evidence`. Evidence basis: `qa_check_10` (`audit/qa/hde-crd-0004/checks/qa-10-deployed-commit/primary.log`), record HDE-CRD-0004 WU-OPS-01 Ops Task Record and its OPS-30 review v1.0, section 6. Close expectation: after a separate canon-only drain step
- Affected PF canon homes: Glow QA Guide. Locators: 3.5.7. Current canon posture: Names the vendor evidence files for an Epic QA root only (CCR-C4-01). Supported later-drain action: `No status change recommended`. Drain readiness: `Supportable from repo evidence`. Evidence basis: `qa_check_12` (`audit/qa/hde-crd-0004/checks/qa-12-live-compat-cli/primary.log`). Close expectation: after a separate canon-only drain step
- Affected PF canon homes: HDE Schemas and Artifacts. Locators: Close-pack artifacts (deterministic path-of-record; baseline artifacts); The manifest field set of catalog/manifest.json. Current canon posture: Does not state the write-commit check of a committed close pack or build_commit as a cut-time manifest field. Supported later-drain action: `No status change recommended`. Drain readiness: `Supportable from repo evidence`. Evidence basis: `qa_check_01` (`audit/qa/hde-crd-0004/checks/qa-01-preflight/primary.log`), `qa_check_06` (`audit/qa/hde-crd-0004/checks/qa-06-s08-close-packs/primary.log`). Close expectation: after a separate canon-only drain step
- Affected PF canon homes: HDE Build Checklist Distillation; HDE Build Checklist Coagulation. Locators: HDE-DIST006.1; HDE-COAG001.4. Current canon posture: Records build_commit without the cut recording it. Supported later-drain action: `No status change recommended`. Drain readiness: `Supportable from repo evidence`. Evidence basis: `qa_check_01` (`audit/qa/hde-crd-0004/checks/qa-01-preflight/primary.log`), `qa_check_09` (`audit/qa/hde-crd-0004/checks/qa-09-deployed-identity/primary.log`). Close expectation: after a separate canon-only drain step
- Affected PF canon homes: Change Process Guide; Plan Templates; Glow QA Guide. Locators: 0.7; 3.5.2.8; The VCS mutation boundary clause; PF09 task accountability for task-like items; 3.4.9. Current canon posture: ADR-01 names these for the identity-admitted registration route, which this change excludes. Supported later-drain action: `No status change recommended`. Drain readiness: `Not yet supportable from repo evidence`. Evidence basis: record HDE-EPIC043-ADR-01 section 6; HDE-CRD-0004 Specification v1.1, Exclusions and CD-1. Close expectation: after an additional PR or OPS slice
- Later-drain statements are support records for future canon maintenance; they are not prerequisites, required checks, acceptance conditions or blockers of this close.

## Tracked-issue closeout mapping

- No TI item is cited by this change.

## ADR block

- ADR — Closed close packs verified at their write commit: Plain check mode reads a committed pack's bound inputs at the commit that wrote it, from the object store; the pack being written is checked against the current tree.
  - Decision point: HDE-EPIC042's committed pack failed its check after HDE-EPIC043's cut legitimately re-derived evidence it binds (T-1), blocking every later close-tooling pull request.
  - Bounding PF canon: HDE Schemas and Artifacts; Change Process Guide
  - Final decision: Adopted by HDE-EPIC043-ADR-01 D-4, delivered as S08 by WU-PR-01, with the close-pack ADR amended on 2026-12-01.
  - Future work: canonical
  - Doc Delta targets: HDE Schemas and Artifacts
- ADR — Records bound to tool bytes re-derived in the changing pull request: A pull request that changes any input a committed evidence record binds re-derives the record with its own writer, and CI selects the record's owner test from the record's bound-input list.
  - Decision point: The HDE-EPIC043 pr-13 record drifted twice after updater edits, and the classifier selected its owner test only when its writer changed.
  - Bounding PF canon: HDE Build Notes; Change Process Guide
  - Final decision: Adopted by HDE-EPIC043-ADR-01 D-2, delivered as S06 by WU-PR-02 and extended to the engine-core records by WU-REM-01 under HDE Build Notes 2.18.
  - Future work: canonical
  - Doc Delta targets: None
- ADR — build_commit recorded at the cut: The release cut records the full 40-hex commit of the clean tree it cuts from as build_commit in catalog/manifest.json, and runtime identity derives it from the packaged manifest.
  - Decision point: The deployed version endpoint reported a static short value from a literal that identified no commit (CC-1 against HDE Mechanics Guide 13.1).
  - Bounding PF canon: HDE CLI API Vendor Ref; HDE Mechanics Guide
  - Final decision: Adopted by HDE-EPIC043-ADR-01 D-3, delivered as S09 by WU-PR-08 in release 2.0.1, promoted by WU-OPS-01; CC-1 approved for drainage (D-4).
  - Future work: canonical
  - Doc Delta targets: HDE Mechanics Guide; HDE Schemas and Artifacts; HDE Build Checklist Distillation; HDE Build Checklist Coagulation
- ADR — Full release recompute check retired: The script's --check-manifest-only mode is the only source check; its full --check mode refuses with a message naming it.
  - Decision point: The full mode failed on main with a STALE result that carried no information while the manifest-only form passed.
  - Bounding PF canon: HDE Build Notes
  - Final decision: Adopted by HDE-EPIC043-ADR-01 D-5, delivered as S07 by WU-PR-04, with the release decision record under docs/adr/hde amended in the repository.
  - Future work: canonical
  - Doc Delta targets: None
- ADR — S02 measure bounded to S02's own modules: S02's measure imports every tracked module under engine and adapter in a fresh process and requires that no failure names either deleted module.
  - Decision point: The base measure asked that no tracked module anywhere fail, which could not hold within S02's scope (Q-01).
  - Options considered: A: factual correction to the two paths plus no importer; B: bounded roots with recorded exclusions; C: a delta bringing engine/presets/loader.py into scope
  - Bounding PF canon: HDE Governance; HDE Build Notes
  - Final decision: Specification delta 01, a factual correction approved by Thoth (HDE Build Notes 2.4).
  - Future work: change-specific only
  - Doc Delta targets: None
- ADR — Scoped CI direction and S06 exception at WU-PR-07's head: At WU-PR-07's head on the release candidate branch, two named record families were re-derived at the release cut, and the admission-dependent failures were directed and recorded.
  - Decision point: Writers of the engine-core records and the architecture snapshot entry could not run before the cut (Q-03, Q-04).
  - Options considered: A: a scoped CI direction expiring at WU-PR-08's head; B: a Specification correction letting one Coagulation unit carry S03 with the cut
  - Bounding PF canon: HDE Build Notes; Change Process Guide
  - Final decision: Q-03 and Q-03a (HDE Build Notes 2.8, 2.10) and Specification delta 02 (2.11); both expired at WU-PR-08's head, which was fully green.
  - Future work: change-specific only
  - Doc Delta targets: None
- ADR — S04 tools retired, not migrated: Tools 1 to 4 of S04, whose outputs are governed, are retired with their reasons and their outputs kept as frozen history.
  - Decision point: All six failing tools were historical; whether to retire or migrate tools 1 to 4 was the Product Owner's (Q-02).
  - Options considered: A: retire; B: migrate
  - Bounding PF canon: HDE Governance; HDE Schemas and Artifacts
  - Final decision: The Product Owner retired them (Q-02; HDE Build Notes 2.7); CC-2 is approved for drainage (D-4).
  - Future work: change-specific only
  - Doc Delta targets: HDE Governance; Change Process Guide; HDE Schemas and Artifacts; HDE Mechanics Guide; HDE Build Checklist Separation; Reality Audits
- ADR — Same-configuration release preflight: WU-PR-08 and WU-OPS-01 ran the same-configuration preflight checks instead of the cutover guard, which applies only to a release that changes the active configuration.
  - Decision point: The cutover guard's scope did not fit a same-configuration release (Q-05).
  - Bounding PF canon: Plan Templates; HDE Build Notes
  - Final decision: Implementation Plan delta 01, approved at IA-30 (HDE Build Notes 2.13).
  - Future work: change-specific only
  - Doc Delta targets: None
- ADR — Conditional parts retired: Conditional parts C-01 to C-09 are retired, each with its recorded reason; none entered this change.
  - Decision point: None of the nine carried an observed incident, and a member part would need a new cut and deployment (P-1).
  - Bounding PF canon: HDE Governance; Plan Templates
  - Final decision: Decided under the Product Owner's delegation as D-1 (HDE Build Notes 2.17); C-04, C-05, C-08 and C-09 are carried as candidates K-1 to K-3.
  - Future work: change-specific only
  - Doc Delta targets: None
- ADR — Live compat test for this CRD: HDE-CRD-0004's QA ran the live compat test: the deployed identity, commit and Reader checks and the live vendor compat CLI.
  - Decision point: Canon scopes the live compat test to Epics; whether this CRD runs it was the Product Owner's (P-2).
  - Bounding PF canon: Glow QA Guide; HDE Governance
  - Final decision: The Product Owner decided to run it on 2026-12-04; it ran in checks 9 to 12 and Live test is RAN.
  - Future work: change-specific only
  - Doc Delta targets: None
- ADR — Production dependency posture: HDE Governance 5.2's build-once, promote-by-digest standard stands, and 2.0.1's fast-forward promotion is accepted as executed.
  - Decision point: Production installs dependencies from range pins at every start (CC-4).
  - Bounding PF canon: HDE Governance
  - Final decision: Decided as D-5 under the Product Owner's delegation (HDE Build Notes 2.17); reproducible deployment is candidate K-4, priority high.
  - Future work: change-specific only
  - Doc Delta targets: None
- ADR — Vendor evidence carried in the CRD primary: The vendor request description, outputs, digests and diffs are carried inside the vendor check's indexed primary.log under a CRD QA root.
  - Decision point: Canon names no CRD form for Glow QA Guide 3.5.7's vendor files, and the CRD index admits only the manifest and primaries (CCR-C4-01).
  - Bounding PF canon: Glow QA Guide
  - Final decision: Approved by Isis at QA-70 review v1.0 as alternative A; check 12 used it.
  - Future work: canonical
  - Doc Delta targets: Glow QA Guide
- ADR — Remediation of A-09 and A-25: S06's record class covers the engine-core records, and the stale documentation lines about the retired tools and this change's own outcomes are corrected.
  - Decision point: QA-10 found two objective shortfalls, A-09 and A-25, and the Product Owner's decisions added four documentation corrections (D-7).
  - Bounding PF canon: HDE Build Notes; HDE Governance
  - Final decision: ESC-40 approved the remediation as changed (HDE Build Notes 2.18); WU-REM-01 and WU-REM-02 delivered it.
  - Future work: change-specific only
  - Doc Delta targets: None
- ADR — QA evidence admitted by an explicit table row: HDE-CRD-0004's QA root and close run are admitted by its own row in ADMITTED_CRD_QA, landed as a planned QA publication step.
  - Decision point: The identity-admitted registration route, Task HDE-COAG008, is excluded from this change (CD-1).
  - Bounding PF canon: HDE Schemas and Artifacts; Change Process Guide
  - Final decision: The QA Plan's pub-01 step landed the row in #893, with the pr-13 record re-derived in the same pull request.
  - Future work: change-specific only
  - Doc Delta targets: None

## Follow-ups

- None; the decision is SATISFIED.

## Superseded artifacts

- HDE-CRD-0004 QA Readiness v1.0 (NOT_READY; SHA-256 df05478c5ba95a8cd34d94fde05beb3ff48e35a1ba725d80198c906df4b585b7): Superseded by QA Readiness v1.1, READY_FOR_QA, after WU-REM-01 and WU-REM-02 closed A-09, A-25 and the D-7 corrections (HDE Build Notes 2.18).
- HDE-CRD-0004 WU-REM-02 Documentation Completion v1.0 (INCOMPLETE; SHA-256 eae4f65798013bcd171fc127efd3e723e019aadcdd3d415889d0274feffdb7c3): Superseded by v1.1, COMPLETE, after #892 corrected the G-1 and G-2 lines.
- HDE-CRD-0004 check 1, first published status FAIL_BEHAVIOR at f635af29: Superseded inside attempt 1 by the corrected PASS over the 52 members alone, after a Product Owner-directed bounded Moon Loop; the original signature is kept in the primary.

## QA RCA and Doc Delta summary

- QA RCA of record: HDE-CRD-0004 QA RCA v1.0 (HDE-CRD-0004-QA-120-QA-RCA, verdict analyzed PASS; SHA-256 1ee4b00a5bf6a82e2121aa5c401a3bf1513c955e698c555e735d3406643d9e36), summarized here with the final QA Report v1.0.
- What ran: the twelve checks of approved QA Plan v1.1 and four publication steps, sixteen tasks T01 to T16, each at attempt 1, at the tested tree f1abd78d, with the evidence landed by #894.
- Outcome meaning: all twelve current statuses are PASS; no FAIL_BEHAVIOR, FAIL_TOOLING or TOOLING_BLOCKED status stands; QA-110 accepted all sixteen tasks.
- Live test: RAN, in checks 9 to 12: deployed identity matched, the deployed commit equalled the tested tree, the deployed Reader answered both synthetic people in both orders, and the live vendor compat CLI was schema-valid and order-independent.
- Coverage in plan order: checks 1 to 12 are each PASS and fully evidenced by their own primary under the QA root; S03-d and the documentation units are bound to named records, not run.
- Original and accepted evidence for check 1: its first published status was FAIL_BEHAVIOR because the plan's comparison included the generated manifest; the corrected status PASS, over the 52 members alone at the same tree, is the accepted basis, and the original signature is kept in the primary.
- Deviation D-1 (T01): a setup restart after a umask 077 failure and one assertion line corrected through #893 after hosted CI failed, by the Product Owner's direction; no criterion changed.
- Deviation D-2 (check 6): two venue-skipped owner cases ran on a relatime scratch mount, accepted under Glow QA Guide 3.4.8; the first skip is kept; S08-b's target is unchanged.
- Deviation D-3 (check 7): the QA-created classifier was corrected to the plan's own placement list, a PASS-only Moon Loop under Plan Templates; the same 18 hits were classified.
- Deviation D-4 (check 8): owner-file selection came from the classifier replay that the plan's step 4 prescribes, because the hosted log prints no target names.
- Deviations D-5 to D-7: one re-render before the evidence commit, a bounded Moon Loop for check 1 directed by the Product Owner, and collection normalizations; none changes an acceptance target or a check's closeout impact (QA-110).
- RC-1: a planning defect, not a product failure; the path set was written by hand and included the file the cut writes. RC-2: the local test selection omitted a second reader of the admitted table. RC-3: an executor umask. RC-4: venue and harness corrections.
- No product defect was found; the residual risks are S03's unestablished user-visible effect, production dependency installation at start (K-4), Reader v1 proving only the harmony band, and the deployed commit after #894's merge.
- Doc deltas: the Step-0B capture in check 2 recorded no blockers and seven caveats, DELTA-001 to DELTA-007, carried in the doc-deltas ledger; later drift since the capture is accepted and changes no delta row.
- Source-of-truth posture: the QA Report and RCA v1.0 are the primary execution sources; HDE Build Notes 2.1 to 2.24 record the change's decisions; Glow QA Guide, Change Process Guide and HDE Governance govern interpretation; the QA Plan v1.1 frames intended QA only.
- Proof-class separation: implementation support, QA result, close-pack packaging, canon drainage, formal closeout and deferred work are distinct; this summary is limited to repo-supported completion.
- Canon drainage, formal close-pack completion, merge provenance and board state are not claimed; Isis's closure decision of CLOSE is the closure authority, recorded outside this pack.
- Closeout-readiness recommendation: Ready, distinct from the close report's SATISFIED decision.

## Key outputs

The close-pack manifest `audit/HDE-CRD-0004_MANIFEST.json` `key_outputs` map is the binding authority for primary artifacts and their canonical paths-of-record.

- `close_manifest`: `audit/HDE-CRD-0004_MANIFEST.json`
- `close_report`: `audit/HDE-CRD-0004_close_report.md`
- `doc_deltas`: `audit/docdeltas/hde-crd-0004_doc_deltas.md`
- `drain_targets`: `audit/docdeltas/hde-crd-0004_drain_targets.md`
- `qa_step_logs_manifest`: `audit/qa/hde-crd-0004/qa_step_logs_manifest.json`

## Close-pack verification

- The close report `audit/HDE-CRD-0004_close_report.md` and close manifest `audit/HDE-CRD-0004_MANIFEST.json` are written at their canonical filenames; check mode accepts them only as one committed pair equal to a fresh derivation from the bound inputs.

## Source bindings

- Candidate source: `audit/HDE-CRD-0004_close_candidate_source.json` (`sha256=50d8bb6eb972dd4682b03bdd97408d70a40a4d7e4cbcf25096d14fa8c6a06272`, `size_bytes=38722`)
- Candidate-source schema: `schemas/close_candidate_source.v2.json` (`sha256=45d71575918238829e56d99d79709ea43dce3834425bb511d267b95503f9bce0`, `size_bytes=22925`)
- Evidence `doc_deltas`: `audit/docdeltas/hde-crd-0004_doc_deltas.md` (`sha256=2ef0afe995cf1bf10f8cefc81945c20312669c52cd34a5018b8b1e4014568b2e`, `size_bytes=2898`)
- Evidence `drain_targets`: `audit/docdeltas/hde-crd-0004_drain_targets.md` (`sha256=c43ab2c17cc7e98b7bf65bce769b47acd9b9f7e0b162fb9de71f73f3ac9d4e59`, `size_bytes=2744`)
- Evidence `qa_check_01`: `audit/qa/hde-crd-0004/checks/qa-01-preflight/primary.log` (`sha256=e5c9ec1b5bec86f7a6256cc2e758e46159cb43feea7b0b55d9eea68ff2abdd29`, `size_bytes=35576`)
- Evidence `qa_check_02`: `audit/qa/hde-crd-0004/checks/qa-02-doc-delta-capture/primary.log` (`sha256=17a9fa8932d67ced2c23e407da6cfe5541375268f01dd89a5ffb4b34814dc36f`, `size_bytes=21068`)
- Evidence `qa_check_03`: `audit/qa/hde-crd-0004/checks/qa-03-bound-ci-coverage/primary.log` (`sha256=174138e59fec74f4fb5e695d94fcfa62ae16f7ef130704bf8243855765baae0a`, `size_bytes=46480`)
- Evidence `qa_check_04`: `audit/qa/hde-crd-0004/checks/qa-04-s05-interpreter-venue/primary.log` (`sha256=723b303ab53280123170a5465d5d5864ba22cabb98de261259aee6f64adbbcc7`, `size_bytes=8402`)
- Evidence `qa_check_05`: `audit/qa/hde-crd-0004/checks/qa-05-s02-import-and-absence/primary.log` (`sha256=4be3ab9b45bd77263e7155e1beceb32d4025cc3fc34bf223f9980adb056a52c6`, `size_bytes=5612`)
- Evidence `qa_check_06`: `audit/qa/hde-crd-0004/checks/qa-06-s08-close-packs/primary.log` (`sha256=88104f86c9e0c5ece84c39032460e47b035760a36c22b5adb148fad369daf174`, `size_bytes=11648`)
- Evidence `qa_check_07`: `audit/qa/hde-crd-0004/checks/qa-07-s07-document-citations/primary.log` (`sha256=4c90498296f6685de6665054eddfcee7e0e6a5f95c1c7bcb834923cd634ba066`, `size_bytes=20708`)
- Evidence `qa_check_08`: `audit/qa/hde-crd-0004/checks/qa-08-s06-live-instance/primary.log` (`sha256=54bc871b09906dfa0a8ef53bdf43e9de0a45fb83b0cf771b8611e82a9a448e0f`, `size_bytes=25377`)
- Evidence `qa_check_09`: `audit/qa/hde-crd-0004/checks/qa-09-deployed-identity/primary.log` (`sha256=e08233cf2e5c81c156af75d2feaf7e729bc995b37c4e8fc8fa595beb1463f2b5`, `size_bytes=12111`)
- Evidence `qa_check_10`: `audit/qa/hde-crd-0004/checks/qa-10-deployed-commit/primary.log` (`sha256=d18be1c5b17335f27e19aa1fb374b641a84f942285d2e78c1e7b2b31f8f06423`, `size_bytes=5849`)
- Evidence `qa_check_11`: `audit/qa/hde-crd-0004/checks/qa-11-deployed-reader-syn/primary.log` (`sha256=6b63f94985b4836e71ecc389750549040ea84ad27661bd1e6717d468b72e1508`, `size_bytes=15976`)
- Evidence `qa_check_12`: `audit/qa/hde-crd-0004/checks/qa-12-live-compat-cli/primary.log` (`sha256=3ac16a106ef848c756a53f66434f348f3c721e91f0ee6057fa8515ea8214e7cb`, `size_bytes=40926`)
- Evidence `qa_manifest`: `audit/qa/hde-crd-0004/qa_step_logs_manifest.json` (`sha256=cb750e2cc05188f29b2de7c15780ce4d6ed51c23cab6bd5d0e6ff7c9c5b2ca57`, `size_bytes=1916`)
- QA primary: `audit/qa/hde-crd-0004/checks/qa-01-preflight/primary.log` (`sha256=e5c9ec1b5bec86f7a6256cc2e758e46159cb43feea7b0b55d9eea68ff2abdd29`, `size_bytes=35576`)
- QA primary: `audit/qa/hde-crd-0004/checks/qa-02-doc-delta-capture/primary.log` (`sha256=17a9fa8932d67ced2c23e407da6cfe5541375268f01dd89a5ffb4b34814dc36f`, `size_bytes=21068`)
- QA primary: `audit/qa/hde-crd-0004/checks/qa-03-bound-ci-coverage/primary.log` (`sha256=174138e59fec74f4fb5e695d94fcfa62ae16f7ef130704bf8243855765baae0a`, `size_bytes=46480`)
- QA primary: `audit/qa/hde-crd-0004/checks/qa-04-s05-interpreter-venue/primary.log` (`sha256=723b303ab53280123170a5465d5d5864ba22cabb98de261259aee6f64adbbcc7`, `size_bytes=8402`)
- QA primary: `audit/qa/hde-crd-0004/checks/qa-05-s02-import-and-absence/primary.log` (`sha256=4be3ab9b45bd77263e7155e1beceb32d4025cc3fc34bf223f9980adb056a52c6`, `size_bytes=5612`)
- QA primary: `audit/qa/hde-crd-0004/checks/qa-06-s08-close-packs/primary.log` (`sha256=88104f86c9e0c5ece84c39032460e47b035760a36c22b5adb148fad369daf174`, `size_bytes=11648`)
- QA primary: `audit/qa/hde-crd-0004/checks/qa-07-s07-document-citations/primary.log` (`sha256=4c90498296f6685de6665054eddfcee7e0e6a5f95c1c7bcb834923cd634ba066`, `size_bytes=20708`)
- QA primary: `audit/qa/hde-crd-0004/checks/qa-08-s06-live-instance/primary.log` (`sha256=54bc871b09906dfa0a8ef53bdf43e9de0a45fb83b0cf771b8611e82a9a448e0f`, `size_bytes=25377`)
- QA primary: `audit/qa/hde-crd-0004/checks/qa-09-deployed-identity/primary.log` (`sha256=e08233cf2e5c81c156af75d2feaf7e729bc995b37c4e8fc8fa595beb1463f2b5`, `size_bytes=12111`)
- QA primary: `audit/qa/hde-crd-0004/checks/qa-10-deployed-commit/primary.log` (`sha256=d18be1c5b17335f27e19aa1fb374b641a84f942285d2e78c1e7b2b31f8f06423`, `size_bytes=5849`)
- QA primary: `audit/qa/hde-crd-0004/checks/qa-11-deployed-reader-syn/primary.log` (`sha256=6b63f94985b4836e71ecc389750549040ea84ad27661bd1e6717d468b72e1508`, `size_bytes=15976`)
- QA primary: `audit/qa/hde-crd-0004/checks/qa-12-live-compat-cli/primary.log` (`sha256=3ac16a106ef848c756a53f66434f348f3c721e91f0ee6057fa8515ea8214e7cb`, `size_bytes=40926`)

## Explicit nonclaims

- No PF-Canon drainage and no PF09 or PF30 status movement is performed by this close pack.
- The writer executes no check, QA step, deployment or merge; it derives this pack from tracked inputs only.
- No hosted result, receipt, later-commit result or external attestation is a causal input of this close pack.
- This report claims nothing that its bound tracked inputs do not record.
- This close pack establishes no formal close-pack completion, merge provenance, board state, PO closeout, Isis terminal closure decision or formal Ops action.
