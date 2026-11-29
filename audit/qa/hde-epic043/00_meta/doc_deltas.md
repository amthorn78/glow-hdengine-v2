# HDE-EPIC043 doc deltas (Step-0B)

## BLOCKERS

- qa-07-deployed-identity and qa-09-deployed-reader-syn: task-specific EI-3 authorization pending.
- qa-08-deployed-commit: EI-3 authorization and Railway identifiers pending.
- qa-10-live-compat-cli and qa-11-live-vendor-functional: EI-2 vendor-client console and EI-3 task-specific authorization pending.

## CAVEATS

- DELTA-001: the evidence writer holds no QA registration for HDE-EPIC043 (`tools/evidence/update_evidence_index.py` holds 0 lines naming `audit/qa/hde-epic043/checks/`). Target: the writer registration of QA Plan v1.1 section 9.1. Owner: the Product Owner (pub-01). CAVEAT; drives decision: No; a non-mandatory drain candidate.
- DELTA-002: Implementation Plan section 5 names `bash ci/checks/check_release_identity.sh` and `bash ci/checks/check_mirror_schema.sh`, while both files start `#!/usr/bin/env python3` (RA-20261127-07; Guide section 17 item 3). Target: the Implementation Plan's command wording. Owner: the Product Owner. CAVEAT; drives decision: No; a non-mandatory drain candidate.
- DELTA-003: `ARCHITECTURE.md` does not name `engine/magic10_v2` (RA-20261127-10). Target: `ARCHITECTURE.md`. Owner: the Product Owner or a later documentation unit. CAVEAT; drives decision: No; a non-mandatory drain candidate.
- DELTA-004: the `GET /api/compat/v1` probe body names `"schema": "v1"` (`engine/http/compat_handler.py` line 144) while POST emits `magic10_compat_result.v2` (RA-20261127-22). Target: the probe label. Owner: the Product Owner. CAVEAT; drives decision: No; a non-mandatory drain candidate.
- DELTA-005: canon describes the state before the cutover (RA-20261127-27; the Reality Audit's section 12.4 lists clause, line and repository evidence). Target: PF01, PF02, PF05, PF07, PF12, PF14, PF19, PF29 and PF09.3 to PF09.7. Owner: the Product Owner, at close. CAVEAT; drives decision: No; a non-mandatory drain candidate.
- DELTA-006: PF10 addendum 2.20's correction is not drained into PF05 section 5.2.3 (RA-20261127-32). Target: PF05 section 5.2.3. Owner: the Product Owner. CAVEAT; drives decision: No; a non-mandatory drain candidate.
- DELTA-007: the Doc-Delta content Implementation Plan section 8.1 assigns to close is owed at close by CL-05: the Audit's EC-02 to EC-13 paths, the v2 configuration path, the `band_edges.v2` tag, the v2 golden path, and the observation population path and pin. Target: HDE Schemas & Artifacts. Owner: CL-05's operator (CCR-E043-01). CAVEAT; drives decision: No; a non-mandatory drain candidate.
- DELTA-008: Glow Infrastructure records the Railway project identifier as TBD and holds no service or environment identifier for the HD Engine, while qa-08's call needs all three (HDE Build Notes addendum 2.23 R-5 carries the observed values to the owner of Glow Infrastructure). Target: Glow Infrastructure sections 3.1 and 9. Owner: the Product Owner. CAVEAT; drives decision: No; a non-mandatory drain candidate.

plan-against-execution drift from qa-01: none
