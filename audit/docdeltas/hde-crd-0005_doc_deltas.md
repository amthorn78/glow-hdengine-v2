# HDE-CRD-0005 doc deltas

Doc-delta ledger of HDE-CRD-0005's close mutation set. Each item names its canon home by title, its source record and its owner. This close drains none of them, and none is a closure prerequisite.

## Canon deltas

- CCR-01 (S05): sixteen passages on member discovery ranking, with their replacement texts in HDE Build Notes 2.1 R-8: HDE Math Spec (six), HDE Mechanics Guide (seven), HDE Architecture (viewer-preference normalization), HDE CLI API Vendor Ref (viewer-preference handoff) and a status note on HDE Build Checklist Dissolution, Task HDE-DISS003, whose status does not change. Outstanding. Owner: Product Owner.
- CCR-05 (S04), HDE Copy Tonality Guide: rows T-01 to T-14, T-17, T-18 and T-20 of `docs/adr/hde/narrative_editorial_standard_adr.md`. Outstanding. Owner: Product Owner.
- CCR-05 (S04), HDE Narratives Guide: rows N-01 (7.3), N-02 (Appendix C) and Q2-2 (4.5) of the same ADR. Outstanding. Owner: Product Owner.
- CCR-05 (S04), HDE Schemas and Artifacts: row Q2-1 (8.6.3.4) of the same ADR. Outstanding. Owner: Product Owner.
- CCR-05 (S04), HDE Narrative Deliverables: row D-01 of the same ADR. Already drained: v0.9 holds the published copy, now release 2.0.3's text.
- QA70-CC-11: HDE Governance 9.8.2 and 9.8.3, and Plan Templates "Template-safe placeholders and omission syntax", stop prohibiting fenced code blocks (HDE Build Notes 2.32). Outstanding. Owner: Product Owner.
- CCR-03: HDE Governance 5.2.5, with 5.2.2 steps 3 and 6, provides for a deployed posture that serves no A7-eligible route (HDE Build Notes 2.20). Outstanding. Owner: Product Owner.
- CCR-04: HDE Build Checklist Coagulation, HDE-COAG003.11, gains a candidate note on the diagnosed cause of the Router's slow tail; its status does not change (HDE Build Notes 2.25). Outstanding. Owner: Product Owner.
- FND-006 (QA10-CC-10, proposed): HDE Mechanics Guide 10.6.1 and HDE CLI API Vendor Ref 5.12 disagree on the rails for the deterministic conjunction capture. Owner: Product Owner.
- FND-007: HDE Narratives Guide 4.4 says the checked-in suppression map holds two conflict suppressions; it is empty. Owner: Product Owner.
- FND-015: Glow Infrastructure 4.1 "Deployed image" names an earlier image, and the staging service's vendor configuration names are not recorded (HDE Build Notes 2.26). Owner: Product Owner, as Glow Infrastructure owner.
- OBS-M: Change Process Guide 0.2 says the Product Owner merges by squash; practice uses merge commits (HDE Build Notes 2.2). No target text is established. Owner: Product Owner.
- CCR-02 and CCR-06 (proposed): text maintenance only. Owner: Product Owner.
- HDE Schemas and Artifacts, "Generic close-pack writer (normative)": a met acceptance row may name the accepted delivery records it rests on when the QA plan maps no check to its requirement (the close-pack ADR's amendment of 2026-12-24). Owner: Product Owner.

## Repository documentation outside canon

- FND-008: one line of `docs/adr/hde/narrative_editorial_standard_adr.md` names WU-PR-11 where WU-PR-12 re-vendored the tool inputs. Owner: whoever drains that ADR.
- FND-018: `docs/EVIDENCE_INDEX.md` does not say that an owner tool's explicit production time is honoured, or name the four older tools that pass a constant. Owner: Product Owner, normal intake.
- FND-019: `docs/EVIDENCE_INDEX.md` does not state the accepted line form of a checksum list. Owner: Product Owner, normal intake.
- Release 2.0.3 has no entry in `CHANGELOG.md`. Owner: the change that promotes it (ITEM-30).

## Differences between this change's own QA documents

- DD-001 to DD-006, from the Step-0B capture in check 2: small slips in the QA Audit, the Live QA Guide and the QA Plan's status line. Each was corrected by the approved QA Plan or is recorded there, and none drove a decision. No canon change.
- FND-014, from the same capture: the Mirror schema check is run directly, not through a shell. Nothing remains to do.
- QA Plan v1.3 has no "Surface / D-goal mapping" line in any check block, which Plan Templates puts in each. The close-pack ADR's amendment of 2026-12-24 states how the mapping was taken. Owner of the prompt lesson: the GCFPE-MGMT-10 maintenance owner (RC-5).
