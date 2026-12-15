# HDE-EPIC044 Close Report

This close report is derived only from exact tracked repository inputs.

## QA Rails — Open/Close (Final PR)

- Close mutation set rails: closed (`ALLOW_NETWORK=0`, `APP_ENV=dev`, `LANG=C`, `LC_ALL=C`, `SAFE_MODE=1`, `TZ=UTC`); the writer refuses any other posture.
- Closure decision: SATISFIED
- Decision posture: review-trace-only

## Acceptance and evidence pointers

- `audit/qa/hde-epic044/qa_step_logs_manifest.json`
- `audit/docdeltas/hde-epic044_doc_deltas.md`
- `audit/docdeltas/hde-epic044_drain_targets.md`
- `docs/acceptance_map_epic044.json`
- `audit/qa/hde-epic044/acceptance_map_viability.log`
- `audit/qa/hde-epic044/close/`

## Exact-source acceptance

Requirement source: HDE-EPIC044 Epic Specification v1.1 (SHA-256 bf799a0e9274dfeff98482d03e76ddcf001f87f54766f2c02efc6d179640a269) with approved Specification delta 01 v1.0 (SHA-256 baac889eb1fd362fa5fd8e485a49df178e9057fef514f20aac1367aeeef72c0c). Each criterion is one of its requirement IDs, as the candidate source records them: `R-01`, `R-02`, `R-03`, `R-04`, `R-05`, `R-06`, `R-07`, `R-08`, `R-09`, `R-10`, `R-11`, `R-12`, `R-13`, `R-14`, `R-15`; criterion text is not copied.

Implementation plan: HDE-EPIC044 Implementation Plan v1.3 (SHA-256 90b64b15553a0a6d2c19dc2b6c3a69bb85228e361764d24f7ac4aeadf73c1571) with approved Implementation Plan delta 05 v1.0 (SHA-256 4cf184ead324f32d267b06b11eed47c39f62e96988bf67b58418738434c1287c).

Authorized decision: the QA report HDE-EPIC044 QA-120 Report v1.0 PASS (SHA-256 bdfd46d9273748ca92e05337fada9ac0112cb50c02248963636dfb6171dd1b77), verdict `PASS`. Each MET criterion binds the primary of a PASS check whose QA plan mapping names it.

- `R-01`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`), `qa_check_04` (`audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log`); limitation: AC-01, bench harness and its captured profiles. The two reports retain the Router warm p99 comparison failure admitted by CC-11 and CC-13.
- `R-02`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`), `qa_check_04` (`audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log`); limitation: AC-02, governed metrics, comparisons and parity. The reported comparators and scoped admission exceptions retain their original outcomes.
- `R-03`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`); limitation: AC-03, three hosted job definitions. Open-rail vendor smoke uses the pinned response double.
- `R-04`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`), `qa_check_04` (`audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log`); limitation: AC-04, release reports and companions are verified through their governed listings.
- `R-05`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`); limitation: AC-05, the locked image, SBOM and single start definition. The image-level proof is reused from the accepted work-unit record.
- `R-06`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`); limitation: AC-06, the classified environment, refusal and keys-only posture, including the bounded platform startup name and CC-3 production rails reading.
- `R-07`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`), `qa_check_05` (`audit/qa/hde-epic044/checks/qa-05-deployed-identity/primary.log`); limitation: AC-07, the GET, HEAD and conditional response proofs. The approved unit excludes an authentication posture for this endpoint.
- `R-08`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`), `qa_check_07` (`audit/qa/hde-epic044/checks/qa-07-deployed-surfaces/primary.log`); limitation: AC-08, the delivered error and writer no-store clauses. Q-1 leaves the other four clauses open.
- `R-09`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`), `qa_check_04` (`audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log`); limitation: AC-09 covers this Epic’s runtime and A7 artifacts. The task-wide inventory is deferred.
- `R-10`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`), `qa_check_07` (`audit/qa/hde-epic044/checks/qa-07-deployed-surfaces/primary.log`); limitation: AC-10, deployed health and readiness, plus the accepted artifact-level graceful shutdown proof.
- `R-11`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`); limitation: AC-11, release pre-flight and injected-defect proofs. The SDK to Reader gate remains deferred under TI-22.
- `R-12`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_04` (`audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log`); limitation: AC-12 as amended by approved Specification delta 01. The bounded signals, configuration definitions, dashboard and drift record meet best effort. The platform facility has no request-signal automated alerts, reference lines, drill annotations or nonclaim statements.
- `R-13`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`), `qa_check_04` (`audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log`); limitation: AC-13, runbooks, dry run and alert configurations are bound by parity of the governed listings.
- `R-14`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_04` (`audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log`); limitation: AC-14, one exact-artifact promotion and rollback drill from accepted WU-OPS-02 evidence, with the scoped A7 reading under CC-5.
- `R-15`: MET; evidence `qa_manifest` (`audit/qa/hde-epic044/qa_step_logs_manifest.json`), `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`); limitation: AC-15, change evidence registration by identity. The Epic’s own registration and replay demonstrate the rule on this QA family.

## Coverage versus the QA plan

QA plan: HDE-EPIC044 approved QA Plan v1.1 (SHA-256 aee2241cb64ef3ad179d3a89c36e661a0b3b01c591ea05f6a06efa3cea7aa55e). Each planned check, in plan order, with the criteria its mapping names, its QA ledger status as a coverage status and its closeout impact.

- 1. `qa-01-d0-discovery` (no criteria): PASS; closeout impact: closure gate met
- 2. `qa-02-step-0b-doc-delta-capture` (no criteria): PASS; closeout impact: closure gate met
- 3. `qa-03-ci-selection-at-t` (`R-01`, `R-02`, `R-03`, `R-04`, `R-05`, `R-06`, `R-07`, `R-08`, `R-09`, `R-10`, `R-11`, `R-13`, `R-15`): PASS; closeout impact: closure gate met
- 4. `qa-04-bound-evidence-at-t` (`R-01`, `R-02`, `R-04`, `R-09`, `R-12`, `R-13`, `R-14`): PASS; closeout impact: closure gate met
- 5. `qa-05-deployed-identity` (`R-07`): PASS; closeout impact: closure gate met
- 6. `qa-06-deployed-artifact` (no criteria): PASS; closeout impact: closure gate met
- 7. `qa-07-deployed-surfaces` (`R-08`, `R-10`): PASS; closeout impact: closure gate met
- 8. `qa-08-deployed-reader-syn` (no criteria): PASS; closeout impact: closure gate met
- 9. `qa-09-live-compat-cli` (no criteria): PASS; closeout impact: closure gate met
- 10. `qa-10-live-vendor-functional` (no criteria): PASS; closeout impact: closure gate met

## Delivered scope

- R-01 / AC-01, bench harness and its captured profiles. The two reports retain the Router warm p99 comparison failure admitted by CC-11 and CC-13.
- R-02 / AC-02, governed metrics, comparisons and parity. The reported comparators and scoped admission exceptions retain their original outcomes.
- R-03 / AC-03, three hosted job definitions. Open-rail vendor smoke uses the pinned response double.
- R-04 / AC-04, release reports and companions are verified through their governed listings.
- R-05 / AC-05, the locked image, SBOM and single start definition. The image-level proof is reused from the accepted work-unit record.
- R-06 / AC-06, the classified environment, refusal and keys-only posture, including the bounded platform startup name and CC-3 production rails reading.
- R-07 / AC-07, the GET, HEAD and conditional response proofs. The approved unit excludes an authentication posture for this endpoint.
- R-08 / AC-08, the delivered error and writer no-store clauses. Q-1 leaves the other four clauses open.
- R-09 / AC-09 covers this Epic’s runtime and A7 artifacts. The task-wide inventory is deferred.
- R-10 / AC-10, deployed health and readiness, plus the accepted artifact-level graceful shutdown proof.
- R-11 / AC-11, release pre-flight and injected-defect proofs. The SDK to Reader gate remains deferred under TI-22.
- R-12 / AC-12 as amended by approved Specification delta 01. The bounded signals, configuration definitions, dashboard and drift record meet best effort. The platform facility has no request-signal automated alerts, reference lines, drill annotations or nonclaim statements.
- R-13 / AC-13, runbooks, dry run and alert configurations are bound by parity of the governed listings.
- R-14 / AC-14, one exact-artifact promotion and rollback drill from accepted WU-OPS-02 evidence, with the scoped A7 reading under CC-5.
- R-15 / AC-15, change evidence registration by identity. The Epic’s own registration and replay demonstrate the rule on this QA family.

## PR-to-deliverable allocation

- `WU-PR-03`: R-01 / AC-01, bench harness and its captured profiles. The two reports retain the Router warm p99 comparison failure admitted by CC-11 and CC-13.
- `WU-PR-13`: R-01 / AC-01, bench harness and its captured profiles. The two reports retain the Router warm p99 comparison failure admitted by CC-11 and CC-13.
- `WU-REM-03`: R-01 / AC-01, bench harness and its captured profiles. The two reports retain the Router warm p99 comparison failure admitted by CC-11 and CC-13.
- `WU-PR-04`: R-02 / AC-02, governed metrics, comparisons and parity. The reported comparators and scoped admission exceptions retain their original outcomes.
- `WU-PR-14`: R-02 / AC-02, governed metrics, comparisons and parity. The reported comparators and scoped admission exceptions retain their original outcomes.
- `WU-PR-05`: R-03 / AC-03, three hosted job definitions. Open-rail vendor smoke uses the pinned response double.
- `WU-PR-13`: R-04 / AC-04, release reports and companions are verified through their governed listings.
- `WU-REM-03`: R-04 / AC-04, release reports and companions are verified through their governed listings.
- `WU-PR-02`: R-05 / AC-05, the locked image, SBOM and single start definition. The image-level proof is reused from the accepted work-unit record.
- `WU-PR-10`: R-05 / AC-05, the locked image, SBOM and single start definition. The image-level proof is reused from the accepted work-unit record.
- `WU-PR-08`: R-06 / AC-06, the classified environment, refusal and keys-only posture, including the bounded platform startup name and CC-3 production rails reading.
- `WU-REM-01`: R-06 / AC-06, the classified environment, refusal and keys-only posture, including the bounded platform startup name and CC-3 production rails reading.
- `WU-PR-07`: R-07 / AC-07, the GET, HEAD and conditional response proofs. The approved unit excludes an authentication posture for this endpoint.
- `WU-PR-08`: R-08 / AC-08, the delivered error and writer no-store clauses. Q-1 leaves the other four clauses open.
- `WU-PR-01`: R-09 / AC-09 covers this Epic’s runtime and A7 artifacts. The task-wide inventory is deferred.
- `WU-PR-10`: R-09 / AC-09 covers this Epic’s runtime and A7 artifacts. The task-wide inventory is deferred.
- `WU-PR-09`: R-10 / AC-10, deployed health and readiness, plus the accepted artifact-level graceful shutdown proof.
- `WU-PR-10`: R-10 / AC-10, deployed health and readiness, plus the accepted artifact-level graceful shutdown proof.
- `WU-PR-06`: R-11 / AC-11, release pre-flight and injected-defect proofs. The SDK to Reader gate remains deferred under TI-22.
- `WU-PR-12`: R-12 / AC-12 as amended by approved Specification delta 01. The bounded signals, configuration definitions, dashboard and drift record meet best effort. The platform facility has no request-signal automated alerts, reference lines, drill annotations or nonclaim statements.
- `WU-OPS-03`: R-12 / AC-12 as amended by approved Specification delta 01. The bounded signals, configuration definitions, dashboard and drift record meet best effort. The platform facility has no request-signal automated alerts, reference lines, drill annotations or nonclaim statements.
- `WU-PR-11`: R-13 / AC-13, runbooks, dry run and alert configurations are bound by parity of the governed listings.
- `WU-PR-12`: R-13 / AC-13, runbooks, dry run and alert configurations are bound by parity of the governed listings.
- `WU-REM-02`: R-13 / AC-13, runbooks, dry run and alert configurations are bound by parity of the governed listings.
- `WU-OPS-01`: R-14 / AC-14, one exact-artifact promotion and rollback drill from accepted WU-OPS-02 evidence, with the scoped A7 reading under CC-5.
- `WU-OPS-02`: R-14 / AC-14, one exact-artifact promotion and rollback drill from accepted WU-OPS-02 evidence, with the scoped A7 reading under CC-5.
- `WU-REM-02`: R-14 / AC-14, one exact-artifact promotion and rollback drill from accepted WU-OPS-02 evidence, with the scoped A7 reading under CC-5.
- `WU-DOC-01`: R-14 / AC-14, one exact-artifact promotion and rollback drill from accepted WU-OPS-02 evidence, with the scoped A7 reading under CC-5.
- `WU-PR-01`: R-15 / AC-15, change evidence registration by identity. The Epic’s own registration and replay demonstrate the rule on this QA family.
- `WU-PR-15`: R-15 / AC-15, change evidence registration by identity. The Epic’s own registration and replay demonstrate the rule on this QA family.

## Reuse boundary

- This pack binds the accepted QA family on engine e14f382712a601b752bfae9b4268f20a21572cd1 and the final QA against c68f6b7d1106e632681dc541e27e81da2f543389. The existing bench, deployment, image and runtime proofs are reused through their accepted records.

## Deferrals

- `RK-24`: ADR status Deferred to Product Owner; Q-06; rationale: The admitted warm Router p99 repeatability failure stays observable in both reports. Dedicated runner work remains deferred.
- `MONITORING`: ADR status Deferred to Product Owner; rationale: External request-signal alerting remains for a later change under the narrowed AC-12. SLO populations are below 1,000.
- `ACCESS-POSTURE`: ADR status Deferred to Product Owner; rationale: The current access posture of the version endpoint remains a canon question. HDE-COAG001.4 stays Partial.
- `DEFAULT-500`: ADR status Deferred to Product Owner; rationale: The default Flask 500 HTML response remains outside the Epic.
- `OB-1`: ADR status Deferred to Product Owner; rationale: Non-drill A7 remains open. The two drills use the exact CC-5 proof.
- `HDE-COAG001`: ADR status Deferred to Product Owner; rationale: Task stays Partial. HDE-COAG001.6 has four unfinished clauses, and HDE-COAG001.7 retains its task-wide inventory.
- `HDE-COAG003`: ADR status Deferred to Product Owner; rationale: Task stays Partial. HDE-COAG003.3 advances to Partial and HDE-COAG003.2 retains the SDK to Reader gate.
- `CL-40-REMAINDER`: ADR status Deferred to CL-40 with the Product Owner; rationale: Carry DELTA-006, RA-20261215-03, RA-20261214-05 and -06, RA-20261214-08 to -12, the two umask-sensitive tests, and the other residual items in the closure decision section 8.
- `CANON-DRAIN`: ADR status Deferred to Product Owner; rationale: Carry DELTA-001 to DELTA-004, DELTA-007 and DELTA-008, DELTA-005 item 9, CCR-E044-01 and CCR-E044-02, CC-1 to CC-5, CC-7, CC-9, CC-12 and the rerun wording in the QA RCA. The PF10 version-label issue was resolved in v15.3.7.

## Later-drain PF-canon update statements

- Affected PF canon homes: HDE Build Checklist Distillation. Locators: HDE-DIST004; HDE-DIST004.1; HDE-DIST004.2; HDE-DIST004.3; HDE-DIST004.4. Current canon posture: The closure decision identifies the task and its four subtasks for later drainage.. Supported later-drain action: `change to Done`. Drain readiness: `Supportable from repo evidence`. Evidence basis: `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`), `qa_check_04` (`audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log`). Close expectation: after a separate canon-only drain step
- Affected PF canon homes: HDE Build Checklist Coagulation. Locators: HDE-COAG001.1; HDE-COAG001.2; HDE-COAG001.8; HDE-COAG003.4; HDE-COAG003.10; HDE-COAG008. Current canon posture: The closure decision identifies these six completed rows for later drainage.. Supported later-drain action: `change to Done`. Drain readiness: `Supportable from repo evidence`. Evidence basis: `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`), `qa_check_04` (`audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log`), `qa_check_06` (`audit/qa/hde-epic044/checks/qa-06-deployed-artifact/primary.log`), `qa_check_07` (`audit/qa/hde-epic044/checks/qa-07-deployed-surfaces/primary.log`). Close expectation: after a separate canon-only drain step
- Affected PF canon homes: HDE Build Checklist Coagulation. Locators: HDE-COAG003.3. Current canon posture: Approved delta 01 delivers dashboard observations and definitions while facility alerting stays open.. Supported later-drain action: `change to Partial`. Drain readiness: `Supportable from repo evidence`. Evidence basis: `qa_check_04` (`audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log`). Close expectation: after a separate canon-only drain step
- Affected PF canon homes: HDE Build Checklist Coagulation. Locators: HDE-COAG001; HDE-COAG001.4; HDE-COAG001.6; HDE-COAG001.7; HDE-COAG003; HDE-COAG003.2. Current canon posture: The closure decision retains Partial on each listed row and accounts for the remaining clauses.. Supported later-drain action: `No status change recommended`. Drain readiness: `Supportable from repo evidence`. Evidence basis: `qa_check_03` (`audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log`), `qa_check_04` (`audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log`), `qa_check_05` (`audit/qa/hde-epic044/checks/qa-05-deployed-identity/primary.log`), `qa_check_07` (`audit/qa/hde-epic044/checks/qa-07-deployed-surfaces/primary.log`). Close expectation: after a separate canon-only drain step
- Later-drain statements are support records for future canon maintenance; they are not prerequisites, required checks, acceptance conditions or blockers of this close.

## Tracked-issue closeout mapping

- ISSUE-EPIC044-TI-01 ADR status line: Resolved by the immutable artifact publication and digest deployment records.
- ISSUE-EPIC044-TI-02 ADR status line: Decided by Q-02 for the staging database, credentials and rails posture.
- ISSUE-EPIC044-TI-03 ADR status line: Decided by Q-03 and CC-5 for the two drills. The general production A7 question remains with the Product Owner.
- ISSUE-EPIC044-TI-04 ADR status line: Resolved by WU-PR-09 under the approved root probe paths.
- ISSUE-EPIC044-TI-05 ADR status line: Decided by CC-3 and the approved deployed environment contract.
- ISSUE-EPIC044-TI-06 ADR status line: Decided by CC-4. The governed metric vocabulary uses profile. Wording drainage remains with the Product Owner.
- ISSUE-EPIC044-TI-07 ADR status line: Decided through Q-05 and approved Specification delta 01. A future automated alert provider is deferred.
- ISSUE-EPIC044-TI-08 ADR status line: Bound measurement adopted through the bench units and reviewed comparators.
- ISSUE-EPIC044-TI-09 ADR status line: Resolved in the scoped dashboard record. The service has no cache.
- ISSUE-EPIC044-TI-10 ADR status line: The approved bench smoke runs the open-rail path with pinned mock responses. The governed Live QA is a separate proof.
- ISSUE-EPIC044-TI-11 ADR status line: Dedicated runner deferred under Q-06, with scoped admission decisions for the two reports.
- ISSUE-EPIC044-TI-12 ADR status line: Resolved by the lock and the accepted candidate and baseline report bindings.
- ISSUE-EPIC044-TI-13 ADR status line: Scoped release and promotion posture delivered through the accepted release and Ops units.
- ISSUE-EPIC044-TI-14 ADR status line: Resolved by WU-REM-01, which admits the platform startup name.
- ISSUE-EPIC044-TI-15 ADR status line: Decided by Thoth at Specification review.
- ISSUE-EPIC044-TI-16 ADR status line: Deferred to the Product Owner for canon. This close uses the existing tokenless map writer.
- ISSUE-EPIC044-TI-17 ADR status line: Resolved for this Epic by the authoritative Step-0B capture.
- ISSUE-EPIC044-TI-18 ADR status line: Deferred to the Product Owner for Glow Infrastructure maintenance.
- ISSUE-EPIC044-TI-19 ADR status line: Deferred to the Product Owner for the documented canon maintenance.
- ISSUE-EPIC044-TI-20 ADR status line: Deferred to CL-20, CL-E-20 and CL-40 after closure.
- ISSUE-EPIC044-TI-21 ADR status line: Deferred to the Product Owner for the SDK to Reader gate. HDE-COAG003.2 stays Partial.

## ADR block

- ADR — Phase mixing: One Epic spans Distillation and Coagulation. Work units keep their assigned phase.
  - Decision point: Phase mixing
  - Options considered: Inventory each phase in a separate Epic; Combine the bounded Distillation and Coagulation inventory in one Epic
  - Bounding PF canon: Change Process Guide
  - Final decision: The Product Owner approved a change-specific exception in HDE Build Notes 2.1.
  - Future work: change-specific only
  - Doc Delta targets: HDE Build Notes
- ADR — CC-11 and CC-13: Both release performance reports retain the failed warm Router p99 repeatability check.
  - Decision point: CC-11 and CC-13
  - Options considered: Hold the candidates on the repeatability failure; Admit each exact candidate by a scoped Product Owner exception
  - Bounding PF canon: HDE Governance
  - Final decision: The Product Owner admitted each exact candidate by its own exception. Dedicated runner work remains deferred.
  - Future work: change-specific only
  - Doc Delta targets: None
- ADR — CC-5 drill scope: A7 for the two drills uses controlled checks and the deployed refusal proof.
  - Decision point: CC-5 drill scope
  - Bounding PF canon: HDE Governance
  - Final decision: The accepted WU-OPS-02 records apply the exact digest-scoped proof and preserve the wider open issue.
  - Future work: change-specific only
  - Doc Delta targets: HDE Governance; HDE Build Checklist Coagulation
- ADR — Specification delta 01: The chosen facility supports the best-effort dashboard, with unsupported monitoring clauses identified.
  - Decision point: Specification delta 01
  - Options considered: Keep the original monitoring obligations on a facility that can express them; Use the chosen facility with the approved best-effort obligations and recorded drift
  - Bounding PF canon: Plan Templates
  - Final decision: AC-12 is met as amended. HDE-COAG003.3 advances to Partial after drainage.
  - Future work: change-specific only
  - Doc Delta targets: None
- ADR — CCR-E044-01 and CCR-E044-02: QA owns the authoritative Step-0B capture and separately authorized evidence publication.
  - Decision point: CCR-E044-01 and CCR-E044-02
  - Bounding PF canon: Glow QA Guide
  - Final decision: The close binds a byte-equal staging ledger and retains the existing QA originals.
  - Future work: change-specific only
  - Doc Delta targets: Plan Templates; Glow QA Guide
- ADR — TI-17 tokenless map: Specification section 10 calls for the map and viability log on a tokenless Epic.
  - Decision point: TI-17 tokenless map
  - Bounding PF canon: Plan Templates
  - Final decision: Use the existing tokenless writer. Canon disposition stays with the Product Owner.
  - Future work: change-specific only
  - Doc Delta targets: Plan Templates; HDE Governance
- ADR — ADR-01 staging seed: The private maintenance worker seeded the two staging test identities under the approved successor Ops task.
  - Decision point: The serving application's production write guard refused the original S-2 seed procedure.
  - Options considered: Seed through the existing serving staging process; Seed through a temporary non-serving worker in staging
  - Bounding PF canon: Glow Infrastructure; Plan Templates
  - Final decision: WU-OPS-02 task v1.2 incorporated ADR-01. The accepted Ops evidence records both seeds and the temporary worker cleanup.
  - Future work: change-specific only
  - Doc Delta targets: None
- ADR — ADR-02 staging baseline recovery: The approved remediation preserved the staged seed and rebuilt the two drill images after the baseline startup refusal.
  - Decision point: Choose a bounded route after the original staged baseline failed its startup environment check.
  - Options considered: Admit the observed platform startup name and rebuild the drill images; Preserve the old image digests through a provider-side workaround
  - Bounding PF canon: HDE Governance; HDE Build Notes
  - Final decision: The Product Owner chose the three remediation units. The resumed drill used the separately admitted replacement candidate and the approved exact-artifact comparison.
  - Future work: change-specific only
  - Doc Delta targets: None

## Follow-ups

- None; the decision is SATISFIED.

## Superseded artifacts

- T03 attempt 1 tooling failure: The corrected disposable checkout and test process used umask 0022. Both original failures passed and the two mount-sensitive cases passed separately on a relatime filesystem. All eight selected lanes passed in attempt 2, recorded by the landed QA family.

## QA RCA and Doc Delta summary

- HDE-EPIC044 QA-120 RCA v1.0 (SHA-256 978b1912d63934b7d0143fe6700f1df850899c23215e5af0d2113a3e15aaec41)
- Ten checks passed and the three publication steps completed. Live test RAN, with deployed checks 5 through 8, vendor compatibility check 9 and bounded functional vendor check 10.
- V-1 and V-2: the Product Owner directed the corrected check 3 retry. The two original permission-sensitive cases passed and the two mount-sensitive skips passed in an isolated relatime run. QA-110 accepted the separately supported readbacks and the evidence of both attempts.
- V-3: corrected private collection display following six matches from tracked fixture labels. V-4: the seventeen SBOM matches were adjudicated as package URLs by QA-110 and the Product Owner.
- V-5: check 8 replaced a task-local cache rule with the production POST success rule and used the first saved answer. V-6: the recorded Railway CLI differed from smoke and the two reads bound the same deployment and image. V-7: an offline quoting correction reused the same bytes and the remaining presentation details had no predicate effect.
- AC-16 is the combined AC-01 through AC-04 proof. AC-17 binds check 3 for goldens and parity, check 4 for evidence inspection, check 5 for the deployed digest and checks 8 and 9 for the two-version Reader and CLI band agreement.
- Scope limits: a single deployed window and synthetic cases. The dashboard reports insufficient data for SLO attainment. The two warm Router p99 findings and the lack of alerting remain visible.
- The authoritative Step-0B capture lists no blockers and eight deltas. The close uses its byte-equivalent staging ledger. Future changes are listed in the drain ledger.

## Key outputs

The close-pack manifest `audit/EPIC-044_MANIFEST.json` `key_outputs` map is the binding authority for primary artifacts and their canonical paths-of-record.

- `acceptance_map`: `docs/acceptance_map_epic044.json`
- `acceptance_map_viability`: `audit/qa/hde-epic044/acceptance_map_viability.log`
- `close_manifest`: `audit/EPIC-044_MANIFEST.json`
- `close_report`: `audit/EPIC-044_close_report.md`
- `doc_deltas`: `audit/docdeltas/hde-epic044_doc_deltas.md`
- `drain_targets`: `audit/docdeltas/hde-epic044_drain_targets.md`
- `qa_step_logs_manifest`: `audit/qa/hde-epic044/qa_step_logs_manifest.json`

## Close-pack verification

- The close report `audit/EPIC-044_close_report.md` and close manifest `audit/EPIC-044_MANIFEST.json` are written at their canonical filenames; check mode accepts them only as one committed pair equal to a fresh derivation from the bound inputs.

## Source bindings

- Candidate source: `audit/EPIC-044_close_candidate_source.json` (`sha256=7126036450db88acdb78cc462ea81f787c4003efb7489537f845ba1f4d3ace53`, `size_bytes=33674`)
- Candidate-source schema: `schemas/close_candidate_source.v2.json` (`sha256=45d71575918238829e56d99d79709ea43dce3834425bb511d267b95503f9bce0`, `size_bytes=22925`)
- Evidence `acceptance_map`: `docs/acceptance_map_epic044.json` (`sha256=95b911d47d99e9ab9a41a45375c171ed7a8d0e87a72958bf68447ce300e30f09`, `size_bytes=16274`)
- Evidence `acceptance_map_viability`: `audit/qa/hde-epic044/acceptance_map_viability.log` (`sha256=8c89a805a965580bc3e24632b3d0cf85206e11906ac94a605f153cd2356d2cb4`, `size_bytes=2808`)
- Evidence `doc_deltas`: `audit/docdeltas/hde-epic044_doc_deltas.md` (`sha256=991c2b4ff27b87f5e24b5cfa6e714ffffbe675fd5863cb8f22df7f455c7fbfbf`, `size_bytes=9044`)
- Evidence `drain_targets`: `audit/docdeltas/hde-epic044_drain_targets.md` (`sha256=5c653f12a3f1355c0f7d040d198d0651addd2028f658c711169159a012051508`, `size_bytes=3748`)
- Evidence `qa_check_01`: `audit/qa/hde-epic044/checks/qa-01-d0-discovery/primary.log` (`sha256=ce58c17624cf9104bc2ad2a6699e26aabb9c1f5ad5a3dfdb19cb5fd0a71e77f3`, `size_bytes=87377`)
- Evidence `qa_check_02`: `audit/qa/hde-epic044/checks/qa-02-step-0b-doc-delta-capture/primary.log` (`sha256=c3a1da3e4b591c5910c1fde214a7e1a6c3a15986e30938bbb531c9a9b495d955`, `size_bytes=44805`)
- Evidence `qa_check_03`: `audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log` (`sha256=eb674d38b46a1925279a98c1e545cad7e75fcd491a235845213a80b597e9d24e`, `size_bytes=81728`)
- Evidence `qa_check_04`: `audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log` (`sha256=96fe72bb18ecfd70c7b304f99c2849395e8e08162cfaf2a43c4df08d4df077a5`, `size_bytes=53638`)
- Evidence `qa_check_05`: `audit/qa/hde-epic044/checks/qa-05-deployed-identity/primary.log` (`sha256=2dbd9aac22832528b0d329bc7437eec9f1ca1b806104f2852e6938feb021c7c7`, `size_bytes=32763`)
- Evidence `qa_check_06`: `audit/qa/hde-epic044/checks/qa-06-deployed-artifact/primary.log` (`sha256=b1ba2ff379f049b82766cd19c76b01d8686e2149ff86ebb3de6aa0d4f64eb80a`, `size_bytes=24394`)
- Evidence `qa_check_07`: `audit/qa/hde-epic044/checks/qa-07-deployed-surfaces/primary.log` (`sha256=c9391764a533705b7c2e6d4e7547e1998e1c2b9ba31742e7d93fb2abd6696a7d`, `size_bytes=43115`)
- Evidence `qa_check_08`: `audit/qa/hde-epic044/checks/qa-08-deployed-reader-syn/primary.log` (`sha256=51ccc1e9bdac01ac5033375432489ceee9c1874e62cfa69d2f983e01ded06c83`, `size_bytes=58332`)
- Evidence `qa_check_09`: `audit/qa/hde-epic044/checks/qa-09-live-compat-cli/primary.log` (`sha256=8d4d31c9c093f14ff75c4c68d19bfac697ad9cd7925d0ea5a7d3640321bc9a7b`, `size_bytes=91483`)
- Evidence `qa_check_10`: `audit/qa/hde-epic044/checks/qa-10-live-vendor-functional/primary.log` (`sha256=f5d58d97d7288f7bb07b5b2b75e5e140242c7327859a7e7f0b7a8abb0611348e`, `size_bytes=38446`)
- Evidence `qa_manifest`: `audit/qa/hde-epic044/qa_step_logs_manifest.json` (`sha256=b83c9600a1d73cfcf3254c0e0c0483e10f13f9142670d02514a10b28acfd4180`, `size_bytes=1612`)
- Evidence `step_0b_capture`: `audit/qa/hde-epic044/00_meta/doc_deltas.md` (`sha256=991c2b4ff27b87f5e24b5cfa6e714ffffbe675fd5863cb8f22df7f455c7fbfbf`, `size_bytes=9044`)
- QA primary: `audit/qa/hde-epic044/checks/qa-01-d0-discovery/primary.log` (`sha256=ce58c17624cf9104bc2ad2a6699e26aabb9c1f5ad5a3dfdb19cb5fd0a71e77f3`, `size_bytes=87377`)
- QA primary: `audit/qa/hde-epic044/checks/qa-02-step-0b-doc-delta-capture/primary.log` (`sha256=c3a1da3e4b591c5910c1fde214a7e1a6c3a15986e30938bbb531c9a9b495d955`, `size_bytes=44805`)
- QA primary: `audit/qa/hde-epic044/checks/qa-03-ci-selection-at-t/primary.log` (`sha256=eb674d38b46a1925279a98c1e545cad7e75fcd491a235845213a80b597e9d24e`, `size_bytes=81728`)
- QA primary: `audit/qa/hde-epic044/checks/qa-04-bound-evidence-at-t/primary.log` (`sha256=96fe72bb18ecfd70c7b304f99c2849395e8e08162cfaf2a43c4df08d4df077a5`, `size_bytes=53638`)
- QA primary: `audit/qa/hde-epic044/checks/qa-05-deployed-identity/primary.log` (`sha256=2dbd9aac22832528b0d329bc7437eec9f1ca1b806104f2852e6938feb021c7c7`, `size_bytes=32763`)
- QA primary: `audit/qa/hde-epic044/checks/qa-06-deployed-artifact/primary.log` (`sha256=b1ba2ff379f049b82766cd19c76b01d8686e2149ff86ebb3de6aa0d4f64eb80a`, `size_bytes=24394`)
- QA primary: `audit/qa/hde-epic044/checks/qa-07-deployed-surfaces/primary.log` (`sha256=c9391764a533705b7c2e6d4e7547e1998e1c2b9ba31742e7d93fb2abd6696a7d`, `size_bytes=43115`)
- QA primary: `audit/qa/hde-epic044/checks/qa-08-deployed-reader-syn/primary.log` (`sha256=51ccc1e9bdac01ac5033375432489ceee9c1874e62cfa69d2f983e01ded06c83`, `size_bytes=58332`)
- QA primary: `audit/qa/hde-epic044/checks/qa-09-live-compat-cli/primary.log` (`sha256=8d4d31c9c093f14ff75c4c68d19bfac697ad9cd7925d0ea5a7d3640321bc9a7b`, `size_bytes=91483`)
- QA primary: `audit/qa/hde-epic044/checks/qa-10-live-vendor-functional/primary.log` (`sha256=f5d58d97d7288f7bb07b5b2b75e5e140242c7327859a7e7f0b7a8abb0611348e`, `size_bytes=38446`)

## Explicit nonclaims

- No PF-Canon drainage and no PF09 or PF30 status movement is performed by this close pack.
- The writer executes no check, QA step, deployment or merge; it derives this pack from tracked inputs only.
- No hosted result, receipt, later-commit result or external attestation is a causal input of this close pack.
- This report claims nothing that its bound tracked inputs do not record.
- This close pack establishes no formal close-pack completion, merge provenance, board state, PO closeout, Isis terminal closure decision or formal Ops action.
