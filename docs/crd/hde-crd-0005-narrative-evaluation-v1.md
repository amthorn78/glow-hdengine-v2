# HDE-CRD-0005 — Magic-10 narrative evaluation record, v1

## 1. Status

* **Change:** HDE-CRD-0005, requirements S01 (the evaluation step) and S03, in Fermentation; work unit WU-PR-10.
* **Method:** the Product Owner's decision P-4 (Specification delta 01), as arranged for this unit by HDE-CRD-0005 Implementation Plan delta 02 (HDE Build Notes addendum 2.12).
* **Product Owner acts:** recorded here as given, and with their full source in the WU-PR-10 records pull request in `amthorn78/glow-docs`.

## 2. What was judged

* **The standard:** `docs/crd/hde-crd-0005-narrative-standard-v1.md` at blob `0758a8328c0881bb702ee5f70c9bec2dd31e3248`. Its §1, §3.2 and §8.1 were amended in this unit, and the Product Owner approved that text on 2026-12-18. Its approved predecessor is blob `ca1aeefc53b8147c1d70eaefc5c7697b3b96b6ce`; the standard's other sections are unchanged.
* **The examples judged: v2, round 3e,** released for evaluation by the Product Owner on 2026-12-18:
  * `docs/crd/hde-crd-0005-narrative-examples-v2.json` at blob `c61a939880d9610a8c56bff39842e9e0a0a71380` (SHA-256 `d5b9f225d7051d0de60390cb09200ee9e3943aaca581f3c78ddf5a4de111873f`);
  * `docs/crd/hde-crd-0005-narrative-examples-v2.md` at blob `4a7ceca297a6c7b2ff230b51862256dd2b6781eb`.

  They hold 72 slot-1 paragraphs: six categories, four bands, three perspectives. They are cited by key, `nar.<category>.<band>.<perspective>.1.example-02`, shortened here to `<category>.<band>.<perspective>`.
* **The examples not judged again: v1.**
  * `docs/crd/hde-crd-0005-narrative-examples-v1.json` (blob `140dc2052482c12bd189c9ae949abf28354c352c`) and `docs/crd/hde-crd-0005-narrative-examples-v1.md` (blob `adbe20c130238a6b8525d2e003adef57d0e3c7f3`) are unchanged.
  * The Product Owner rejected the evaluation result on v1 on 2026-12-18 at 10:15:49 UTC ("Reject the result"). That analysis is preserved in the WU-PR-10 records pull request (PR-30 checkpoints v1.1 and v1.2).
  * By his direction, a revised set (v2) was then written in this unit, in wording rounds he directed (checkpoints v1.3 to v1.20), and released for evaluation.
* **Who analysed.**
  * This unit's session wrote v2 and the standard's §3.2 text, so it did not analyse the released set.
  * The analysis of each criterion was produced within the session by fresh workers that wrote neither the standard nor any example set. Each worker started with no inherited context and received only the standard at blob `0758a832…`, the released JSON, and the results of the check and the lints on it.
  * One worker analysed each criterion. Two further workers sorted the paragraphs with their keys hidden, by category and by band; those sorts are separate evidence.
  * The workers' prompts, input digests and raw outputs are in the records pull request (checkpoint v1.20).
  * No author's reading is given. The Product Owner is the only human judge. There is no participant research, and no new participant response was sought or used.
* **The scale** of the Product Owner's judgement and of each result:

  | Value | Meaning |
  | :- | :- |
  | `MET` | The set meets the criterion as the standard defines it |
  | `MET_WITH_EXCEPTIONS` | The set meets it, except the paragraphs and points named |
  | `NOT_MET` | The set does not meet it |

  The workers reported on their own three-step scale (meets, partly meets, does not meet), quoted as given. A criterion's result is the Product Owner's judgement.

## 3. Results

| Criterion | Session's analysis (the workers) | The Product Owner's judgement | Result |
| :- | :- | :- | :- |
| Readability | partly meets | `MET_WITH_EXCEPTIONS` | `MET_WITH_EXCEPTIONS` |
| Category discrimination | meets | `MET` | `MET` |
| Band discrimination | partly meets | `MET_WITH_EXCEPTIONS` | `MET_WITH_EXCEPTIONS` |
| Perspective distinction | partly meets | `MET_WITH_EXCEPTIONS` | `MET_WITH_EXCEPTIONS` |
| Mechanical fidelity | meets | `MET` | `MET` |

* **The Product Owner's judgements and acceptance.** Given on 2026-12-20T07:15:57Z, in this unit's PR-30 session, verbatim "Adopt and accept", in answer to the question whether he adopts the five judgements an editorial review he supplied recommends and accepts the result. Each judgement equals the review's recommendation for that criterion.
* **The mechanical part,** at the unit head:
  * `tools/evidence/check_narrative_standard.py --keyed docs/crd/hde-crd-0005-narrative-examples-v2.json` gives `result=PASS`: no shared sentence in a directional paragraph in 0 of 24 groups, and the claim patterns `fair`, `repair`, `safe` and `trust` in 0 of 72 paragraphs.
  * HDE Narratives Guide §3.3's lints (`engine/narratives/lints.py` `run_all`) return nothing for any paragraph.
* **Masked sorts** (separate evidence):
  * the category sort placed 72 of 72 paragraphs correctly (confidence: high 59, medium 13, low 0);
  * the band sort placed 72 of 72 correctly within their categories (high 56, medium 16, low 0).

  The sorters had the standard and knew the counts per category and per band, so these results show relative distinctions across the set. They do not measure how well a member reading one paragraph understands it.

## 4. Readability

### 4.1 Session's analysis

**Worker's result:** partly meets. **Findings:** 31 in total: 2 blocking, 8 weak, 21 minor.

**Worker's summary,** as given:

> Partly meets. All 72 paragraphs clear the §3.3 floor. Most of Comfort, Communication, Heat and Harmony read easily and name experiences a member could recognize, often concretely: shoulders dropping, waiting feeling harder, saying something aloud to see what you think. Balance is the weak category. Its paragraphs rest on an unspecified 'what you pick up' and 'ways', and on vague nouns such as 'a quality', 'a distinct part of the connection', 'a difference' and 'a feeling'. Its required 'either of you' hedges give the reader nothing to recognize. Two Balance Glow paragraphs name no recognizable experience at all. Expansion leans on abstractions such as 'the known', 'the unfamiliar' and 'what else is possible'. Harmony's 'pace' and 'rhythm' are seldom concrete.

**Blocking and weak findings:**

| Key | Severity | Words | Finding | Standard |
| :- | :- | :- | :- | :- |
| `balance.glow.b_to_a` | blocking | When you are apart, you may notice a striking difference. Alongside what you pick up from each other, there can be a feeling you sense distinctly only when you are together. | The opening sentence never says what differs. A member could read it as the two of you being very different, or the relationship changing. The rest names only 'a feeling', so the paragraph gives no recognizable felt experience. | §8.1 Readability; §6 rule 1; §6 rule 5 |
| `balance.glow.shared` | blocking | Beyond what you pick up from each other, a distinct part of the connection may stand out vividly. It can feel like something that takes shape only when you are together. | No experience is named. 'what you pick up' has no object, 'a distinct part of the connection' and 'something' are placeholders, and 'stand out vividly' adds emphasis without content. A member cannot tell what they are meant to recognize. | §8.1 Readability; §6 rule 1; §6 rule 5 |
| `balance.glow.a_to_b` | weak | Yet a vivid part of what you feel in their company can be hard to trace to either of you alone. | 'a vivid part of what you feel' names no feeling. The sentence is abstract and hard to map to lived experience, and 'what you pick up from each other' in the first sentence is also left unspecified. | §6 rule 1; §6 rule 5 |
| `balance.cool.shared` | weak | In each other's company, what you pick up from one another may run mostly one way. Either of you could be the one who picks up more. | What is 'picked up' is never said: habits, moods or something else. 'pick up' without an object is ambiguous. The second sentence is a hedge that gives the reader nothing to recognize, so the paragraph describes a mechanism rather than a felt experience. | §6 rule 1; §8.1 Readability |
| `balance.cool.b_to_a` | weak | The effect may run mostly from them to you, or mostly from you to them. | Addressed to one member, the sentence offers both directions and so reads as circular. It is clumsy and gives nothing recognizable. 'their ways' and 'your own ways' stay generic. | §6 rule 1; §8.1 Readability |
| `balance.open.shared` | weak | Between you, a quality may also take shape that neither of you has alone. | 'a quality' is a placeholder. The member is not told what kind of quality, so the second half of the paragraph is not recognizable. | §6 rule 1; §6 rule 5 |
| `balance.open.a_to_b` | weak | Either of you may pick up more. Some of what you sense together may fade when you part. | 'Either of you may pick up more' is an abrupt, uninformative hedge sentence. 'Some of what you sense together' names nothing a member could recognize. | §6 rule 1; §8.1 Readability |
| `balance.open.b_to_a` | weak | You might also sense a difference that fades when you are apart. | 'a difference' has no stated object: different from what, in what? It can be misread as a disagreement or contrast between the two people. 'Either of you may pick up more.' repeats the uninformative hedge. | §6 rule 1; §6 rule 5 |
| `balance.warm.shared` | weak | You may also sense a quality between you that neither of you brings alone. | As in Open, 'a quality' is unspecified, so half the paragraph names no recognizable experience. 'rub off on each other' is readable. | §6 rule 1; §6 rule 5 |
| `expansion.cool.a_to_b` | weak | With this person, unfamiliar possibilities may stay at the edge of your attention. The known can feel like plenty for now. | Both sentences are abstract nominals ('unfamiliar possibilities', 'The known') with no concrete moment a member could recognize. They are general rather than specific. | §6 rule 1 |

The minor findings are in the raw output (records pull request, checkpoint v1.20).

### 4.2 The Product Owner's judgement

`MET_WITH_EXCEPTIONS`. Given on 2026-12-20T07:15:57Z, in this unit's PR-30 session, verbatim "Adopt and accept", in answer to the question whether he adopts the five judgements an editorial review he supplied recommends and accepts the result.

### 4.3 Result

`MET_WITH_EXCEPTIONS`, the Product Owner's judgement. The analysis above is the workers'.

## 5. Category discrimination

### 5.1 Session's analysis

**Worker's result:** meets. **Findings:** 25 in total: 0 blocking, 4 weak, 21 minor.

**Worker's summary,** as given:

> Meets, with weak points. Each of six categories has its own vocabulary that follows its construct: Harmony is pace, rhythm and mood falling into step; Comfort is bodily ease; Communication is finding words for hunches; Expansion is curiosity and the unfamiliar; Heat is charge and momentum; Balance is picking up each other's ways and what forms only together. The §3.11 differences hold in nearly every paragraph: no Harmony paragraph relies on talk, no Comfort paragraph describes moving alike, and no Balance paragraph describes talking things out or evening things up. The weak points are Balance Warm directionals, which read close to Harmony-like mirroring; vague 'fades when apart' sentences in Balance; and Heat sentences that lean toward Drive's goals and push.

**Blocking and weak findings:**

| Key | Severity | Words | Finding | Standard |
| :- | :- | :- | :- | :- |
| `balance.warm.a_to_b` | weak | You may notice a clear trace of their ways in yourself. You may also recognize what comes naturally to you in them. | Describes each person seeing their own ways in the other, with no cue of how evenly the influence is spread. A reader can take it as the two becoming alike, which is Harmony's matching, not Balance's distribution. It also comes near the sameness language §3.2 keeps out of Balance copy. | §3.11 (Harmony and Balance); §3.2 |
| `balance.warm.b_to_a` | weak | You may see your own ways in them, and something in yourself that you usually associate with them. Both can feel clear. | The same mirroring reading as a_to_b: it reads as likeness rather than distribution, so it sits close to Harmony. 'Both can feel clear.' names nothing category-specific and could sit in any category's paragraph. | §3.11 (Harmony and Balance); §6 rule 6 |
| `balance.glow.b_to_a` | weak | When you are apart, you may notice a striking difference. | The opening sentence names no category and could open a Comfort, Harmony or Heat paragraph. Only the second sentence's 'what you pick up from each other' identifies Balance. | §6 rule 6; §3.2 |
| `heat.warm.a_to_b` | weak | With this person, plans can gather speed | Plans gathering speed reads as push toward goals, which is Drive's member-facing description, rather than Heat's charge or quickened movement. 'restless edge' and 'momentum' keep it within reach of Heat. | §3.10; §3.7 |

The minor findings are in the raw output (records pull request, checkpoint v1.20).

### 5.2 The Product Owner's judgement

`MET`. Given on 2026-12-20T07:15:57Z, in this unit's PR-30 session, verbatim "Adopt and accept", in answer to the question whether he adopts the five judgements an editorial review he supplied recommends and accepts the result.

### 5.3 Result

`MET`, the Product Owner's judgement. The analysis above is the workers'.

## 6. Band discrimination

### 6.1 Session's analysis

**Worker's result:** partly meets. **Findings:** 18 in total: 0 blocking, 6 weak, 12 minor.

**Worker's summary,** as given:

> Cool and Glow are clearly apart in all six categories, and most gradations are carried by degree words (little/faint, a little/some, clear/lively, strong/intense/vivid) with Glow intensity framed neutrally (Heat, Expansion, Harmony and Communication Glow all name a cost or ambivalence). No finding is blocking. The shortfall is concentrated in Comfort: its Cool and Open directionals are near-indistinguishable in degree, Cool is written as a dimmer amount of ease rather than its own texture, and the Warm and Glow directionals are unqualified relief, so higher bands read as more desirable. Balance's Warm wording ('clear in both directions') can read as reciprocity, and its Cool/Open directionals share the 'either of you picking up more' framing. Remaining points are minor.

**Blocking and weak findings:**

| Key | Severity | Words | Finding | Standard |
| :- | :- | :- | :- | :- |
| `comfort.cool.b_to_a` | weak | Your body may simply carry on as usual, with only a faint easing. | Degree is almost the same as Open b_to_a 'a slight easing of tension'; 'faint' vs 'slight' does not let a reader tell Cool from Open in the b_to_a direction. | §4 Rules (bands differ in degree); §8.1 |
| `comfort.open.b_to_a` | weak | Around this person, you may notice a slight easing of tension somewhere in your body. It is the kind of change you might only register once it has happened. | Reads at Cool's level ('slight', registered only afterwards) rather than as moderate ease that is 'there, without emphasis'; overlaps Cool b_to_a 'only a faint easing' and Cool a_to_b 'a trace of ease'. | §4 Open; §4 Rules |
| `comfort.cool.a_to_b` | weak | You might notice a trace of ease in the way you sit beside them. | Comfort Cool is described throughout as a small quantity of the Glow quality ('trace of ease', 'faint sense of settling in', 'very little difference') rather than what lightness is like in its own right, so the scale reads as less-to-more of a good thing; other categories give Cool its own texture (Expansion 'interesting just as it is', Communication 'private'). | §4 Cool; §4 Rules (no band reads as a shortfall) |
| `comfort.glow.a_to_b` | weak | You may feel your whole body unwind in this person's company. Even muscles you hardly notice can seem to let go. | Unqualified relief with no neutral texture or contrast (unlike Glow shared's 'a little too still at others'); next to Cool's 'much as it does when you are on your own', Glow reads as the more desirable band. | §4 (none reads as better; Glow never praises) |
| `comfort.glow.b_to_a` | weak | You may notice how little effort it seems to take to rest where you are. | Effortless rest is framed as a merit, with no counter-texture; Glow reads as better rather than only stronger. | §4 (none reads as better) |
| `balance.warm.shared` | weak | The way you rub off on each other may be clear in both directions. | Two-way 'clear' rubbing-off can read as mutuality or reciprocity, against which Cool's 'mostly one way' reads as the lesser state; the band ladder can thus read as better evenness rather than degree of distribution. | §4 (none reads as better); §3.2 (no band measures reciprocity) |

The minor findings are in the raw output (records pull request, checkpoint v1.20).

### 6.2 The Product Owner's judgement

`MET_WITH_EXCEPTIONS`. Given on 2026-12-20T07:15:57Z, in this unit's PR-30 session, verbatim "Adopt and accept", in answer to the question whether he adopts the five judgements an editorial review he supplied recommends and accepts the result.

### 6.3 Result

`MET_WITH_EXCEPTIONS`, the Product Owner's judgement. The analysis above is the workers'.

## 7. Perspective distinction

### 7.1 Session's analysis

**Worker's result:** partly meets. **Findings:** 22 in total: 0 blocking, 7 weak, 15 minor.

**Worker's summary,** as given:

> Partly meets. The mechanical part holds: the check finds no shared sentence in any of the 24 groups (§8.2). The directional pairs claim no mechanical difference between the two people. Neither direction says one member feels more, gives more or leads. Balance puts the 'either of you' wording in both directions, as §3.2 requires. Two Harmony traces of who follows whom are minor. The weakness is shared versus directional. In a third of groups a directional sentence restates a shared claim in second person, against §5's 'does not restate the shared paragraph'. The clearest cases are Communication Glow, Balance Glow, Balance Open and Cool, Comfort Cool and Expansion Cool. Harmony Glow, Heat Glow and Communication Cool separate the views well.

**Blocking and weak findings:**

| Key | Severity | Words | Finding | Standard |
| :- | :- | :- | :- | :- |
| `communication.glow.a_to_b` | weak | With this person, you may feel a strong pull to put what you sense into words. | This is a near-verbatim second-person restatement of the shared sentence 'The pull to put things into words can be strong between you.' It passes the check only because the wording differs. Half the paragraph repeats the shared view instead of adding a personal vantage. | §5 (directional views do not restate the shared paragraph); §6 rule 4; §8.1 |
| `balance.glow.b_to_a` | weak | Alongside what you pick up from each other, there can be a feeling you sense distinctly only when you are together. | This restates both shared sentences: 'Beyond what you pick up from each other' and 'something that takes shape only when you are together'. 'Alongside' replaces 'Beyond' and the claim is the same. | §5; §8.1 |
| `balance.glow.a_to_b` | weak | You may recognize what you pick up from each other. Yet a vivid part of what you feel in their company can be hard to trace to either of you alone. | This repeats the shared claim ('Beyond what you pick up from each other, a distinct part of the connection may stand out vividly') with little of what the reader notices in themselves. The vantage it adds is thin. | §5; §8.1 |
| `balance.open.a_to_b` | weak | Either of you may pick up more. Some of what you sense together may fade when you part. | These sentences restate both shared claims, 'sometimes more in one direction than the other' and 'a quality may also take shape that neither of you has alone'. Only the first sentence adds a personal vantage. | §5; §8.1 |
| `balance.cool.a_to_b` | weak | The effect can run mostly one way, with either of you picking up more. | This restates the shared view's whole claim ('may run mostly one way. Either of you could be the one who picks up more.'). §3.2 requires this content in the directions, but repeating it leaves the first sentence as the only shared-distinct content. | §5; §3.2; §8.1 |
| `comfort.cool.a_to_b` | weak | Your body may feel much as it does when you are on your own. | This says what the shared view already says in individual-body terms: 'You might notice very little difference in how you hold your shoulders or how freely you breathe.' The shared view uses a personal vantage, so the two say the same thing. | §5 (the shared view describes the pair; directional views do not restate it) |
| `expansion.cool.b_to_a` | weak | The unfamiliar may exert only a slight pull on your attention. | This restates the shared view's 'The pull to explore something new together may be slight.' | §5 |

The minor findings are in the raw output (records pull request, checkpoint v1.20).

### 7.2 The Product Owner's judgement

`MET_WITH_EXCEPTIONS`. Given on 2026-12-20T07:15:57Z, in this unit's PR-30 session, verbatim "Adopt and accept", in answer to the question whether he adopts the five judgements an editorial review he supplied recommends and accepts the result.

### 7.3 Result

`MET_WITH_EXCEPTIONS`, the Product Owner's judgement. The analysis above is the workers'.

## 8. Mechanical fidelity

### 8.1 Session's analysis

**Worker's result:** meets. **Findings:** 8 in total: 0 blocking, 0 weak, 8 minor.

**Worker's summary,** as given:

> Meets. The check passes, with no safe, trust, fair or repair patterns in 72 of 72, and the lints report no findings. Read in full, no paragraph claims safety, fairness, trust, repair or an outcome. Each one stays inside its category's construct and band, and every experiential claim is hedged ('may', 'can', 'likely'). Balance keeps to §3.2. It grounds its copy in taking on each other's ways and in what forms only together, uses no sameness words, never says which member takes on more, and in the Cool directionals says both members could be the one. Heat names charge or movement and avoids attraction. The findings are all minor: a few phrases assume circumstances or invent a mild consequence, and two Balance phrases are ambiguous.

No finding was blocking or weak. The minor findings are in the raw output (records pull request, checkpoint v1.20).

### 8.2 The Product Owner's judgement

`MET`. Given on 2026-12-20T07:15:57Z, in this unit's PR-30 session, verbatim "Adopt and accept", in answer to the question whether he adopts the five judgements an editorial review he supplied recommends and accepts the result.

### 8.3 Result

`MET`, the Product Owner's judgement. The analysis above is the workers'.

## 9. The Product Owner's acceptance or rejection of the result

* **Accepted.** Verbatim: "Adopt and accept".
* **When and where:** 2026-12-20T07:15:57Z, in this unit's PR-30 session, together with the judgements in §4 to §8. His full source is in the WU-PR-10 records pull request in `amthorn78/glow-docs`.
* **Consequence** (Implementation Plan WU-PR-10, Gate, as overlaid by Plan delta 02): this unit may merge once the Product Owner also approves its ADR. After merge, the landed v2 files are accepted-final, and the bank rewrite (WU-PR-11) may start.

## 10. Feedback responses the change relies on (S03)

The three Glow Connection Research responses that item 21's entry records are rows 2, 3 and 4 of Form Responses 1 in the Glow Connection Research feedback-responses sheet, as read on 2026-12-13.

| Response | Report identity | Text version | Basis |
| :- | :- | :- | :- |
| Row 2 | Aggregate only | Aggregate only | The Product Owner's direction, 2026-12-18 |
| Row 3 | Aggregate only | Aggregate only | The Product Owner's direction, 2026-12-18 |
| Row 4 | Aggregate only | Aggregate only | The Product Owner's direction, 2026-12-18. Its report field is not a verified report identity |

The responses are used only for their themes:
* the copy felt generic;
* Cool and Glow were hard to tell apart;
* Heat was ambiguous;
* Harmony, Comfort, Communication and Balance overlapped.

**The evaluation relies on no new participant response.**

## 11. Exceptions recorded with the acceptance

The Product Owner adopted the review's recommendations, including what it asks the record to keep:

* **Balance, experiential specificity.** Two readability findings are blocking: `balance.glow.shared` and `balance.glow.b_to_a`. Both describe something that arises only together, but give a member little information about what it might feel like. The selection inputs (category, band, perspective) do not identify which feeling a pair would notice, and the standard (§3.2, §7) does not let copy name one. Every Balance paragraph drew at least one weak or blocking observation.
* **Balance, category overlap.** On 2026-12-18 the Product Owner kept a Balance narrative for every band and perspective and accepted its overlap with other categories. The selection inputs are unchanged, and decision P-5 was not used.
* **Comfort, adjacent bands.** "faint" and "slight" give a reader little help separating Cool from Open.
* **Shared and personal views.** Some personal views add only a little to the shared view, especially in Balance Open and Glow.
* **Untested.** How well the copy helps a member decide whether to connect is not tested by this evaluation.

The review's suggested note for the record, as given:

> The reviewer recommends accepting the released Round 3e set without further wording changes. The two Cool Balance personal views now convey the same predominantly one-way possibility without identifying which member picks up more. Record the two blocking readability findings on `nar.balance.glow.shared.1.example-02` and `nar.balance.glow.b_to_a.1.example-02` as limitations of experiential specificity. Both describe something arising together but give a member limited information about what it might feel like. Retain the additional exceptions for adjacent Comfort bands and shared versus personal repetition. The masked sorts support category and band recognition within the tested set. How well the copy helps members decide whether to connect remains untested.

## 12. Sources

* The narrative standard (blobs above), §3 to §8.
* The released examples v2 (blobs above), and the v1 examples by blob.
* `tools/evidence/check_narrative_standard.py` and `engine/narratives/lints.py`, run on v2.
* HDE-CRD-0005 Specification v1.1 with Specification delta 01: S01, S03 and P-4.
* HDE-CRD-0005 Implementation Plan v1.1 with Plan deltas 01 and 02: WU-PR-10 (HDE Build Notes addenda 2.11 and 2.12).
