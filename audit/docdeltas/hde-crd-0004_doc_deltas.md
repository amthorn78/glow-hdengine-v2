# HDE-CRD-0004 doc deltas

Doc-delta ledger of HDE-CRD-0004's close mutation set. Each item names its canon home by title, its source record and its owner. None is drained by this close, and none is a closure prerequisite.

## Doc deltas

- DELTA-001 (CC-1): HDE Mechanics Guide 13.1 states `build_commit` as the full 40-hex lowercase commit, recorded at the cut and required, as HDE CLI API Vendor Ref 4.9.9.5 already states and S09 delivered (closure decision section 10; delegated decision D-4). Owner: Product Owner.
- DELTA-002 (CC-2): the passages naming the six retired S04 tools, in HDE Governance, Change Process Guide, HDE Schemas and Artifacts, HDE Mechanics Guide, HDE Build Checklist Separation and Reality Audits, state that HDE-CRD-0004 WU-PR-06 retired them, with their outputs kept as frozen history (D-4; HDE Build Notes 2.7). Owner: Product Owner.
- DELTA-003 (CC-3): HDE Architecture, HDE Mechanics Guide and HDE Build Checklist Dissolution state that HDE-CRD-0004 WU-PR-05 deleted the two v1 threshold modules (D-4). Owner: Product Owner.
- DELTA-004 (D-6): Glow Infrastructure 2.2 records Railway's project, environment and service identifiers for the production service (QA50-F08). Owner: Product Owner, as Glow Infrastructure owner.
- DELTA-005 (D-6): Glow Infrastructure 10.1 records the observed start command; the two start-command sources are reconciled under candidate K-4. Owner: Product Owner, as Glow Infrastructure owner.
- DELTA-006 (CCR-C4-01): Glow QA Guide 3.5.7 gains a CRD sentence: vendor evidence is carried inside the vendor check's indexed primary log under a CRD QA root. Owner: Product Owner.
- HDE Schemas and Artifacts: `build_commit` as a cut-time field of `catalog/manifest.json` (S09), and the close-pack check reading a committed pack at its write commit (S08) (HDE-EPIC043-ADR-01 section 6). Owner: Product Owner.
- HDE Build Checklist Distillation HDE-DIST006.1 and HDE Build Checklist Coagulation HDE-COAG001.4: `build_commit` is now recorded by the cut, under documentation and status drainage only (Implementation Plan v1.1 section 6). Owner: Product Owner.
- HDE Build Notes 2.1 to 2.24 for this change: each addendum's own drain targets, as each states them. Owner: Product Owner, through canon maintenance.

## Repository documentation outside canon

- DELTA-007 (K-1): two stale expected-failure reasons in `tests/adapter/test_jsonschema.py`, lines 76 and 83, carried into candidate K-1. Owner: Product Owner, as a later change.

## Not drained by this change

- Change Process Guide 0.7 and 3.5.2.8, Plan Templates ("VCS mutation and exact-source identity boundary"; "PF09 task accountability for task-like items") and Glow QA Guide 3.4.9: ADR-01 names them for the identity-admitted registration route, Task HDE-COAG008, which this change excludes (Specification v1.1, Exclusions and CD-1). Owner: the change that delivers HDE-COAG008.
