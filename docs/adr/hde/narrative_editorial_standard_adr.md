# Narrative editorial standard: style-canon effect, narrative copy source and current narrative evidence home (HDE-CRD-0005, item 21)

Status: proposed in HDE-CRD-0005 work unit WU-PR-10. The Product Owner's approval of this record is recorded in the WU-PR-10 records pull request in `amthorn78/glow-docs`, not here. Its HDE Build Notes record is the Product Owner's act after merge. Drainage is unperformed.

## Problem

The approved narrative editorial standard, `docs/crd/hde-crd-0005-narrative-standard-v1.md` (its §1, §3.2 and §8.1 amended and approved in HDE-CRD-0005 work unit WU-PR-10), governs how the Magic-10 narrative copy is written: the bank's 360 paragraphs and the representative examples. The examples v2 written to it were evaluated in WU-PR-10, and the Product Owner accepted the result (`docs/crd/hde-crd-0005-narrative-evaluation-v1.md`). HDE Copy Tonality Guide (Reference) is the canon home of editorial rules (HDE Narratives Guide §0.3, §6.1). It prescribes language and techniques the standard removes or narrows: category voices and seeds that state safety, fairness or trust; a Balance voice built on giving and receiving; a closed list of felt words that excludes body words; shared views that must stay calm; and generic rotation sentences meant to sit in any category. The standard's §9 names four of these departures; this record lists every passage it affects.

The rewritten bank (Specification S02) also needs two things canon does not provide:

* a governed copy source it reproduces from;
* a home for current registry-diff and pack-identity evidence. HDE Narratives Guide §4.5 and HDE Schemas and Artifacts name only the historical HDE-EPIC032 captures.

Plan Templates ("ADR discipline") requires an ADR to state the conflict it resolves, the decision taken and its drain targets.

## Decision

1. **Canon resolution.** For Magic-10 narrative copy, the approved narrative standard governs wherever HDE Copy Tonality Guide, HDE Narratives Guide or HDE Narrative Deliverables prescribe otherwise. This holds from the HDE Build Notes record of this ADR until drainage.
2. **Home of the standard's rules after drainage.** The standard's rules drain into HDE Copy Tonality Guide, which HDE Narratives Guide names as the single home for editorial rules (§0.3; §6.1, "single home for editorial thresholds"; §8.2). HDE Narratives Guide's routing to it stays, with its title corrected (drain targets N-01 and N-02).
3. **Q-01, the copy source for S02.** Answer (A), given by the Product Owner on 2026-12-18.
   * The Product Owner publishes the approved bank copy in HDE Narrative Deliverables, a canon action he alone takes.
   * The bank unit (WU-PR-11) re-vendors the tool inputs, moves the source pin and exports the pack with the existing generator, so the bank reproduces from that source.
   * Publishing the copy there is also the drainage of HDE Narrative Deliverables' rows (D-01).
4. **Q-02, the home of current registry-diff and pack-identity evidence.** Answer (A), given by the Product Owner on 2026-12-18.
   * This record authorizes the change-scoped paths `audit/gates/narratives/hde-crd-0005/registry.diff.json` and `audit/gates/narratives/hde-crd-0005/pack_identity.txt`. They are written by the repository's narrative registry-diff generator and indexed only through the Evidence Index updater.
   * The HDE-EPIC032 captures stay historical and byte-unchanged.
   * The catalog entries in HDE Schemas and Artifacts and HDE Narratives Guide are drain targets (Q2-1, Q2-2).
5. **The bank's source posture (CC-07, "integrated mode").** Not integrated, as the Product Owner holds it (2026-12-18). The bank stays exported from the governed transcript in HDE Narrative Deliverables; no narrative content is authored in an application database. HDE Narratives Guide §3.14's "integrated mode" requirement does not apply to this change.

## Alternatives considered

* **Q-01 (B), an engine-resident governed corpus.** It needs a new export binding and a canon decision on the source, through an approved delta. Not chosen: the existing tooling already supports (A) at no extra scope.
* **Q-01 (C), authoring in the application database.** The Specification excludes it; it would need a delta.
* **Q-02 (B), the Product Owner adds the catalog entry before the bank unit.** It needs a canon edit before WU-PR-12. Not chosen: (A) needs none, and the entry drains after closure.
* **No ADR.** Refused: Specification S04 requires this record, and Plan Templates requires an ADR with drain targets for a canon resolution.
* **Editing canon directly.** Refused: canon is the Product Owner's to change.

## Stated limits

* **HDE Narrative Deliverables (D-01)** receives copy this record cannot carry: the 360 approved bank paragraphs that WU-PR-11 writes in `docs/crd/hde-crd-0005-narrative-bank-copy-v1.md`. The text it receives is that document at the blob the Product Owner approves in WU-PR-11.
* **The standard's §6** lists "the repository's character set in `engine/narratives/lints.py`" among HDE Narratives Guide §3.3's lints, whereas §3.3 says the checked-in restricted-character lint "is repository behavior, not an additional PF17 requirement". This is editorial only: copy must pass the repository's lints either way. It changes no canon, and the standard is not edited for it.
* **This record changes no canon and drains nothing.** Each drain target below states what a later drain changes. None is a prerequisite or blocker of any unit.
* **Examples and the bank.** Passages are identified by section and quoted phrase. An approved example in HDE Copy Tonality Guide is identified by its section and its claim phrase only.

## Affected canon and drainage targets

Each row gives the canon home, the passage (by section and the phrase that identifies it), the current text, the text it receives at drainage, and the standard's basis.

| ID | Canon home | Passage | Current text | Text it receives | Basis in the standard |
| :- | :- | :- | :- | :- | :- |
| T-01, T-02 | HDE Copy Tonality Guide | "What we write", the line after "Three views per pair" | "Personal views can hold difference. Shared stays calm and even." | "The two personal views differ only in address and phrasing; neither says or implies that one member feels more, gives more or leads. The shared view describes the pair, and where the mechanics show intensity or contrast it says so, neutrally." | §5; §6 rule 3; §9 (departure) |
| T-17 | HDE Copy Tonality Guide | "North star", the "Felt-only" line | "Felt-only. Name climate and pace. Avoid actions, rooms, and body words." | "Felt-only. Name what may be felt or noticed, in concrete words a member could recognize, including bodily sensation where the category carries it. Never describe what either person does." | §6 rules 1 and 2; §3.3 (Comfort: "a steady, bodily sense of settling in") |
| T-18 | HDE Copy Tonality Guide | "Style rules (must)", the "Felt words only" bullet | "Felt words only: *pace, timing, rhythm, ease, focus, warmth, clarity, steadiness*." | "Plain words for what may be felt or noticed, chosen for the category's construct. Prefer the specific over the general; no word list limits them." | §6 rule 1; §3 (each category's construct) |
| T-14 | HDE Copy Tonality Guide | "Style rules (must)", the "Variation" bullet | "Variation: rotate phrasings so two matches do not feel copy-pasted." | "Variation: each paragraph is written for its own category, band and perspective. No sentence is reused across categories, and nothing varies at runtime." | §6 rule 6; §7; HDE Narratives Guide §7.3 |
| T-03 | HDE Copy Tonality Guide | "Category micro-voices (Magic-10)", Harmony | Voice "calm, steady, kind pace."; seeds "The pace feels kind and even." "What matters stays clear without heaviness." | Voice: "Harmony — being in step: rhythm, mood and values that match." Seed: "Your rhythm and mood tend to fall into step." | §3.9; §3.11 (Harmony and Comfort); §4 (degree, not worth) |
| T-04 | HDE Copy Tonality Guide | "Category micro-voices (Magic-10)", Heat | Voice "bright, close, vivid without pressure."; seeds "Warm and close without push." "Attention meets at the same point." | Voice: "Heat — charge and quickened movement, from light to intense; copy names which of the two it describes." Seed: "Things between you tend to get moving." | §3.10; §6 rule 3 |
| T-05 | HDE Copy Tonality Guide | "Category micro-voices (Magic-10)", Alignment | Voice "fair, grounded, facing the same way." | Voice: "Alignment — leaning the same way: what you head toward, and what you stand on while you go." | §3.1; §6 rule 7; §9 (departure) |
| T-06, T-07 | HDE Copy Tonality Guide | "Category micro-voices (Magic-10)", Comfort | Voice "safe, easy, unforced."; seed "It feels safe and welcome." | Voice: "Comfort — ease: room for feelings and needs to show, and a settled body." Seed: "Ease comes readily, and feelings have room to show." | §3.3; §6 rule 7; §9 (departure) |
| T-08 | HDE Copy Tonality Guide | "Category micro-voices (Magic-10)", Drive | Seed "Momentum builds in a way they can trust." | Seed: "A push toward goals tends to build between you." | §3.7; §6 rule 7 |
| T-09, T-10 | HDE Copy Tonality Guide | "Category micro-voices (Magic-10)", Balance | Voice "give and receive feel even."; seed "Give and receive feel fair." | Voice: "Balance — distribution: how evenly the design sits between you, what each of you takes on of the other's ways in each other's company, and what forms only when you are together. Never fairness, reciprocity, effort or care; no sameness words (common, matched, same, familiar, alike); never which of you takes on more." Seed: "The way you rub off on each other may be clear in both directions." | §3.2 (Human Design grounding; rules for Balance copy); §3.11 (Communication and Balance); §6 rule 7; §9 (departure) |
| T-11 | HDE Copy Tonality Guide | "Rotation banks" (closing rotation, neutral openers, soft middles) | Sentences such as "They part feeling spacious and steady." and "Together they feel easy and steady." | "Rotation banks are retired for Magic-10 narratives. A sentence that could sit in any category's paragraph is not used; each paragraph is written for its category, band and perspective." | §6 rule 6 |
| T-20 | HDE Copy Tonality Guide | "Language patterns", "Do" | "It feels calm and steady." "Readiness arrives without pressure." "They part feeling spacious and steady." "What matters stays clear without heaviness." | "Do: name a concrete experience of this category at this band, in the second person, for example 'Your shoulders can drop a little around this person.' (Comfort)." | §6 rules 1 and 6; §5 |
| T-11b | HDE Copy Tonality Guide | "Process alignment" | "Keep endings from the approved bank." | "Write each ending for its category, band and perspective." | §6 rule 6 |
| T-12 | HDE Copy Tonality Guide | "Templates" and the seeds' third person | "With [Name], …"; "Together they feel [quality]. …" | "Directional: 'With this person, you may [notice or feel a concrete experience of this category at this band].' Shared: 'Between you, [what this category at this band is like for the two of you].' No name and no third person in member copy." | §5; §7 (no implied personalization) |
| T-13 | HDE Copy Tonality Guide | "Approved examples" (three shared paragraphs) | Claim phrases "easy to trust" (twice), "steady enough to trust", "more honest" (twice); directional content inside shared paragraphs | "Approved Magic-10 examples are the bank copy published in HDE Narrative Deliverables." (the three examples are removed) | §6 rule 7; §5 |
| N-01 | HDE Narratives Guide | §7.3 Editorial diversity boundary, last sentence | "Editorial copy subjects route to **Glow Tonality Guide v1.1: Writing for Human Connection**." | "Editorial copy subjects route to **HDE Copy Tonality Guide**." | Decision 2 |
| N-02 | HDE Narratives Guide | Appendix C, first route | "**Glow Tonality Guide v1.1: Writing for Human Connection** owns editorial guidance and copy templates." | "**HDE Copy Tonality Guide** owns editorial guidance and copy templates." | Decision 2 |
| D-01 | HDE Narrative Deliverables | The narrative transcript rows | Today's copy | The approved bank copy, `docs/crd/hde-crd-0005-narrative-bank-copy-v1.md` at the blob the Product Owner approves in WU-PR-11 (Stated limits) | Decision 3 (Q-01 (A)) |
| Q2-1 | HDE Schemas and Artifacts | §8.6.3.4, beside the HDE-EPIC032 PR-02 narrative registry-diff entry | No entry for current narrative evidence | "HDE-CRD-0005 current narrative registry diff and pack identity: `audit/gates/narratives/hde-crd-0005/registry.diff.json` and `audit/gates/narratives/hde-crd-0005/pack_identity.txt`, written by the narrative registry-diff generator's current mode and indexed by the Evidence Index updater. The HDE-EPIC032 captures stay historical." | Decision 4 (Q-02 (A)) |
| Q2-2 | HDE Narratives Guide | §4.5, where the two historical paths are named | The HDE-EPIC032 paths only, as historical | The same, plus the two current paths of Q2-1 as the current home | Decision 4 (Q-02 (A)) |

## Passages considered and not drain targets

| ID | Canon home | Passage | Why it is not a drain target |
| :- | :- | :- | :- |
| T-15 | HDE Copy Tonality Guide | "North star": "Warm, plain, honest." and "Safe by design."; the heading "Safety and suppression" | They describe the writer's register and the copy's design rules (no fate talk, labels or diagnosis), not a claim that the pairing is safe or honest. The standard's §6 rule 7 concerns statements about the pairing |
| T-16 | HDE Copy Tonality Guide | "Process alignment": "Waiting is care." | Guidance on keeping timing language visible, not category copy; it states nothing about the pairing |
| T-19 | HDE Copy Tonality Guide | "Safety and suppression" bullets ("say less", "choose the gentler variant", "Copy softens or stays quiet") | They govern suppression under flags, which the standard leaves unchanged (its §2, "What does not change") |
| N-03 | HDE Narratives Guide | §0.3, §3.3 routing, §6.1, §8.2: HDE Copy Tonality Guide named as the editorial home | Unchanged under decision 2; only the title in N-01 and N-02 is stale |
| N-04 | HDE Narratives Guide | §3.3, the lints | The standard proposes no change to them (its §7: "P-5 is not proposed") |
| D-02 | HDE Narrative Deliverables | "Notes on style and voice" | Second person everywhere, felt-only, present tense, no fate talk: consistent with the standard |

## Nonclaims

This record changes no canon and drains nothing. It approves no copy, makes no evaluation and changes no bank, pack, release member or evidence. It changes no selection input, registry structure or HDE Narratives Guide §3.3 limit: decision P-5 was not used, and Balance keeps a narrative for every band and perspective, as the Product Owner decided on 2026-12-18.

## Rollback

Revert the change that carries this record. No canon, Index row, evidence or release member is rewritten by it.
