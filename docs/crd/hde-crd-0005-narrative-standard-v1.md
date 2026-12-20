# HDE-CRD-0005 — Magic-10 narrative editorial standard, v1

## 1. Status

* **Change:** HDE-CRD-0005, requirement S01 (Candidate CRD item 21.1 to 21.6, 21.8).
* **Phase:** Fermentation.
* **Approval:** the Product Owner's approval of this document is recorded in the WU-PR-08 records pull request in `amthorn78/glow-docs`, not here.
* **Amendments:** §1, §3.2 and §8.1 were amended in work unit WU-PR-10. §8.1 states the evaluation method the Product Owner decided (P-4) and who analyses the examples; §3.2 states the grounding of Balance copy; §1 records these amendments. The Product Owner's approval of each amendment is recorded in the WU-PR-10 records pull request in `amthorn78/glow-docs`, not here.

## 2. Purpose and boundaries

* **What it governs.** How the Magic-10 narrative copy is written: the 360 paragraphs of the narrative bank and the representative examples written before the bank changes. Every candidate paragraph is held to it, including a candidate a governed suppression rule blocks at runtime.
* **What it judges.** Five criteria: readability, category discrimination, band discrimination, perspective distinction and mechanical fidelity (§8).
* **The contract it stays inside.** HDE Narratives Guide §3.3 (the lints) and §7 (the runtime variety boundary), and the current selection inputs: category, band and perspective, with three ranked complete-paragraph slots. This standard proposes no change to any of them. A change is the Product Owner's decision P-5, through an approved Specification delta and an approved ADR.
* **What does not change.** The runtime lints in `engine/narratives/lints.py`, the composer, the loader, the router and the registry structure. The mechanical check of §8.2 is a build-time tool. It never runs in the composer, the loader or a request path.

## 3. Categories: constructs and member-facing descriptions (S01 (a))

Each category's construct is what HDE Math Spec says its two signals and its components measure. The signal constructs are §5.2.4's "Exact construct" text. The components are §5.2.11's:

* the Channel component, the mean of the two signals;
* the center component, from the category's center map;
* the pairwise Type component.

A score is 60 parts Channel, 25 parts center and 15 parts Type. It is `0` when the Channel and center components are both `0`. A band then places the score among the category's governed maxima (§4).

The member-facing description is how copy names the construct in plain words. It is a description for writers, not text for the bank. Copy describes potential experience and never names a signal, a Channel, a center or a Type.

### 3.1 Alignment

* **Construct.** `vector_cohesion`: "Coherence of direction, leadership, authentic presence, and action from conviction". `axis_agreement`: "Coherence of principles, values, purpose, and continuity or ambition". The center component uses the foundation profile, so a center both people define counts most: `g`, weight 3; `ajna`, 1; `ego`, 1. Alignment is one of two categories whose Type component can move away from the midpoint, by a small pairwise amount.
* **Member-facing.** How much the two of you lean the same way: what you head toward, and what you stand on while you go.

### 3.2 Balance

* **Construct.** Balance describes structural distribution across the pair. Under HDE Math Spec §5.2.11:
  * Its Channel component combines bilateral owner mass with mutual-state share:
    * `equilibrium_score`, "Bilateral distribution of selected one-owner Channel mass": how evenly the Channels only one person completes are owned by each of you;
    * `counterweight_ratio`, "Share of selected Channel mass expressed through companionship or electromagnetic completion": the share of the active Channels completed in common or together.
  * The score also uses bilateral center completion: how evenly the centers the pair defines come from each of you.
  * Its Type component is a fixed midpoint.
  * The zero rule applies when the Channel and center components are both `0`.
* **No band of Balance measures fairness, reciprocity, equality of effort, care or relationship quality.** A Cool Balance says the design is unevenly spread or little held in common. It says nothing about how either person treats the other.
* **Member-facing.** How evenly your design is spread between you: how much each of you brings that the other does not, and how much you hold in common or complete together.
* **Human Design grounding of Balance copy.** What one person defines and the other does not is, for the other, a place of conditioning: in each other's company, the other takes it on. The Human Design System reference: "What is defined in us is our foundation. What is not defined, what is receptive is how we connect to the world. It is what changes us." An electromagnetic Channel forms only while the two are together. No admitted source describes how a companionship Channel feels, so Balance copy uses no sameness language (common, matched, same, familiar, alike).
* **What each band supports.** Measured over the governed synthetic reference and observation populations, 20,000 pairs each, scored through the admitted release:
  * Cool: more of the definition comes from one person in about 97% of pairs. Which person is never known.
  * Open: each person brings definition the other lacks in 99%. The split is no worse than one to two in about 60%. Something forms only together in 96%.
  * Warm: the split is no worse than one to two in 96%. Something forms only together in 99%.
  * Glow: the split is no worse than one to two in 100%. Electromagnetic Channels are at least a quarter of the formed Channels in 96%.
* **Rules for Balance copy.**
  * A claim not hedged with "may" or "can" holds for at least 95% of the band's pairs in both populations.
  * Copy never says or implies which member takes on more. A directional paragraph may say that the taking-on runs mostly one way only when it says it could be either member; both directions then say the same, so §5 holds.
  * Copy does not describe effort, giving or adapting as work, and gives no advice.

### 3.3 Comfort

* **Construct.** `soothe_index`: "Accessible intimacy, emotional openness, recognition of needs, and communal support". `buffer_resilience`: "Embodied support through rhythm, survival awareness, preservation, and instinctive power". Center completion: `spleen`, weight 3; `solar_plexus`, 2; `g`, 1.
* **Member-facing.** How much ease the pairing carries: room for feelings and needs to show, and a steady, bodily sense of settling in.

### 3.4 Communication

* **Construct.** `signal_clarity`: "Capacity to formulate, organize, rationalize, or realize mental content". `exchange_density`: "Capacity to exchange stories, emotional expression, witnessing, intuitive awareness, and transmission". Center completion: `throat`, weight 3; `ajna`, 2; `head`, 1. Communication is the other category whose Type component can move from the midpoint, by a small pairwise amount.
* **Member-facing.** How much the pairing carries putting things into words, and passing stories, feelings and hunches between you.

### 3.5 Consistency

* **Construct.** `pattern_integrity`: "Repeatable rhythm, concentration, skill development, detail, and correction". `variance_stability`: "Continuity through pulse, commitment, adaptation, and complete cycles". Foundation profile: `sacral`, weight 2; `root`, 2; `spleen`, 1.
* **Member-facing.** How much the pairing holds a repeatable rhythm and carries things through to the end of a cycle.

### 3.6 Creativity

* **Construct.** `novelty_factor`: "Activation of contribution, mutation, unique insight, and initiation". `expression_flow`: "Expression through authentic presence, storytelling, emotion, talent, and experience". Center completion: `throat`, weight 2; `head`, 2; `g`, 1.
* **Member-facing.** How much new ideas and self-expression are stirred up between you.

### 3.7 Drive

* **Construct.** `willpower_current`: "Activation of resources, material will, initiative, enterprise, and ambition". `focus_pressure`: "Activation of concentration, improvement pressure, deeds, struggle, and cycle completion". Center completion: `root`, weight 3; `ego`, 2; `sacral`, 1; `motor_throat`, 2.
* **Member-facing.** How much push toward goals and focused effort the pairing sets moving.

### 3.8 Expansion

* **Construct.** `growth_tendency`: "Activation of mutation, improvement, transformation, and maturation". `horizon_reach`: "Activation through curiosity, meaningful risk, discovery, and new experience". Center completion: `head`, weight 2; `root`, 2; `sacral`, 1.
* **Member-facing.** How much curiosity, change and new experience the pairing sets moving.

### 3.9 Harmony

* **Construct.** `rapport_delta`: "Structural support through needs, values, care, communal bargains, and trusted transmission". `resonance_strength`: "Attunement through rhythm, intimacy, mood-sensitive openness, and listening or witnessing". Center completion: `g`, weight 3; `solar_plexus`, 2; `spleen`, 1.
* **Member-facing.** How much the two of you fall into step: matching rhythm and mood, and holding the same needs and values.

### 3.10 Heat

* **Construct.** `spark_intensity`: "Relational charge through intimacy, shock, desire, and provocation or spirit". `momentum_flux`: "Activated movement through mutation, deeds, commitment, and change or experience". Center completion: `sacral`, weight 3; `solar_plexus`, 2; `ego`, 1; `root`, 1; `motor_throat`, 1.
* **Member-facing.** How much charge and quickened movement the pairing carries. Heat is intensity and momentum. It is not attraction, conflict or desirability in itself, and copy names which of charge or movement it describes.

### 3.11 Harmony, Comfort, Communication and Balance: the stated differences

The research found these four overlapping. They share Channels in HDE Math Spec §5.2.4 (for example `12-22` and `19-49`), and the two Balance signals read every Channel. So each difference rests on the construct, never on the Channels.

| Pair | The difference copy must keep |
| :- | :- |
| Harmony and Comfort | Harmony is being in step: rhythm, mood and values that match. Comfort is ease: feelings and needs having room, and a settled body. Harmony copy describes the two of you moving alike; Comfort copy describes how at ease you are, whether or not you move alike |
| Harmony and Communication | Harmony is attunement without words. Communication is what gets said and passed on: wording, stories, feelings expressed. Harmony copy never relies on talk; Communication copy is about exchange |
| Harmony and Balance | Harmony is matching. Balance is distribution: how evenly the design sits between you. Two people can match closely and still carry the design unevenly |
| Comfort and Communication | Comfort is ease. Communication is exchange. Easy silence is Comfort, not Communication |
| Comfort and Balance | Comfort is how at ease the pairing is. Balance is how evenly it is spread. An even spread is not ease, and ease is not evenness |
| Communication and Balance | Communication is exchange. Balance is distribution. Balance copy never describes talking things out or evening things up between you |

## 4. Bands: relative strength without virtue (S01 (b))

* **What a band is.** Bands are relative and per category (HDE Math Spec §5.3.7). Each category has its own maxima, cut from a governed synthetic reference population to a target mix of 30, 35, 25 and 10 percent for Cool, Open, Warm and Glow. A band says how strongly this pair shows this category's mechanics compared with other pairs. It does not compare categories with each other.
* **What a band is not.** "Bands describe composite Human Design mechanics as Glow synthesizes them. They make no claim about relationship quality or outcomes" (HDE Math Spec, "No outcome claim"). The order Glow, Warm, Open, Cool "is not a statement that a higher band is better for a member" (HDE Build Notes 2.1, R-5).
* **How copy conveys each band.** By degree and texture, never by worth:
  * **Cool:** the category's mechanics are light or quiet for this pair. Copy describes what that lightness is like, such as space, a slower or looser quality, or little of it showing. It never describes a lack, a problem or something to fix.
  * **Open:** present in a moderate way. Copy describes it as there, without emphasis.
  * **Warm:** marked. Copy describes it as noticeable and recurring.
  * **Glow:** strong. Copy describes it as pronounced and hard to miss, including its intensity where the construct carries intensity, as Heat and Drive do. It never praises.
* **Rules.**
  * No band reads as a goal, an achievement or a shortfall.
  * Cool copy is as specific as Glow copy.
  * Within one category the four bands differ in degree, so a reader can tell Cool from Glow.
  * Copy states no number, percentage or rank.

## 5. Perspectives: shared and directional (S01 (c))

* **The inputs.** The shared paragraph and both directional paragraphs of a category are selected by the same category and band. Magic10 is AB↔BA symmetric (HDE Math Spec §5.2.11). Which member reads `a_to_b` and which reads `b_to_a` is set by an ordering that "never enters intrinsic mathematics" (HDE Narratives Guide §3.8). The two directions therefore carry no mechanical difference between the two people.
* **The shared view** describes the pair: what this category's mechanics, at this band, are like for the two of you together. It reads the same for either member (shared symmetry, §3.4).
* **The directional views** each address one member about being with the other: what you may notice in yourself around this person. A directional paragraph adds that personal vantage. It does not restate the shared paragraph, because a member can read the shared paragraph and a directional paragraph of the same category and band together (§3.8). No sentence of a shared paragraph appears in a directional paragraph of the same category and band (§8.2).
* **How `a_to_b` and `b_to_a` differ.** In wording and in whom they address, not in what they claim. Directional swap covariance holds (§3.4). Because the inputs give no difference between the two people, neither direction may say or imply that one member feels more, gives more or leads. HDE Copy Tonality Guide's "Personal views can hold difference" is read under this rule: the difference is one of address and phrasing.

## 6. Language rules (S01 (d))

Every paragraph still passes HDE Narratives Guide §3.3's lints, unchanged:

* at most 300 characters;
* two to four sentences;
* one paragraph;
* no numbers and no em dash;
* LF only;
* inclusive, present-tense, felt-only wording, with no advice, destiny language, blame or Human Design jargon;
* and the repository's character set in `engine/narratives/lints.py`.

These rules add to them:

1. **Natural, concrete and recognizable.** Name a felt experience a member could recognize in their own life, in plain words. Prefer the specific over the general.
2. **Potential experience, not asserted behaviour.** Describe what may be felt or noticed ("you may notice", "it can feel"), never what either person does or will do.
3. **Intensity, contrast or possible friction, neutrally, where the mechanics support it.** A Glow Heat may be described as intense. A Cool Balance may be described as uneven. A shared paragraph need not stay calm when the mechanics show intensity or contrast. No problem or diagnosis is invented, and nothing is described as needing repair.
4. **No duplicated sentences across perspectives.** No sentence of a shared paragraph appears in a directional paragraph of the same category and band, in any slot. The check enforces this (§8.2).
5. **No vague imagery.** For example, "The horizon feels near." conveys no recognizable experience.
6. **No generic reassurance and no stock positive phrasing.** No sentence could sit in any category's paragraph unchanged.
7. **No statement of actual safety, fairness, trust or repair.** Copy never says the pairing is safe, fair, trustworthy or mending, in any form. Examples from today's bank: "Trust gathers.", "Repair is easy.", "The trade is honest.". The check enforces the claim patterns of §8.2. Claim language the patterns do not catch, such as "honest", is judged under mechanical fidelity (§8.1).

## 7. Specificity the inputs can support (S01 (e)): the recorded assessment

* **The governed selection inputs** are category, band and perspective: 120 category-band-perspective groups.
* **The authored variants** are three ranked complete-paragraph slots per group. Slot 1 is selected unless it is ineligible, so a member reads one authored paragraph per group (HDE Narratives Guide §7.1). The slots are fallbacks, not a rotation. Nothing else varies the paragraph: §7.2 prohibits every runtime source of variety.
* **The two directional groups of a category and band share their inputs** (§5).
* **What the inputs can support:**
  * a paragraph distinct to each category, at each band, for the shared view and for each direction;
  * a shared paragraph distinct from its directional paragraphs;
  * the two directional paragraphs distinct in wording.
* **What they cannot support:**
  * anything about either person beyond the pair's band in that category;
  * any difference in experience between the two directions;
  * anything about the people's lives, history, choices or behaviour;
  * any score finer than the band.
* **Rule.** No copy implies more personalization than that, for example by addressing a member's circumstances or by suggesting the text was written about them in particular.
* **Assessment.** The current inputs can support distinct copy for every category, band and perspective, so this standard needs no change to the selection inputs, the lints or the registry structure. P-5 is not proposed.

## 8. Criteria, judges and the mechanical check (S01 (f))

### 8.1 The five criteria

The method is the Product Owner's decision P-4, decided on 2026-12-18 (HDE-CRD-0005 Specification delta 01), as arranged by HDE-CRD-0005 Implementation Plan delta 02. The examples are evaluated in a Claude session: the dedicated session of work unit WU-PR-10. That session wrote the revised examples and this standard's §3.2, so the analysis of each criterion is produced within it by fresh workers that wrote neither this standard nor any example set. Each worker starts with no inherited context and receives only this standard, the examples released for evaluation, and the results of the check (§8.2) and of HDE Narratives Guide §3.3's lints on them. The Product Owner is the only human judge, and there is no participant research. For each criterion, the workers analyse the examples and record their evidence, and the Product Owner gives the judgement. For perspective distinction and mechanical fidelity, the check (§8.2) also judges the mechanical part.

| Criterion | How it is judged | By whom |
| :- | :- | :- |
| Readability | Whether a member reads the paragraph easily and recognizes what it describes, under §6 rules 1 and 2. §3.3's lints are a floor, not this judgement | The workers' analysis and the Product Owner's judgement |
| Category discrimination | Whether a reader can tell which category a paragraph describes, especially among Harmony, Comfort, Communication and Balance (§3.11) | The workers' analysis and the Product Owner's judgement |
| Band discrimination | Whether the four bands of one category read as different degrees, Cool most clearly apart from Glow, with none reading as better (§4) | The workers' analysis and the Product Owner's judgement |
| Perspective distinction | Whether the shared view and the directional views say different things, and the directional views claim no mechanical difference (§5). The check's shared-sentence rule is a mechanical part of it, necessary and not sufficient | The workers' analysis and the Product Owner's judgement; the check (§8.2) |
| Mechanical fidelity | Whether each paragraph says only what its category's construct (§3) and band (§4) support, with no claim of safety, fairness, trust, repair or outcome. The check's claim patterns are a mechanical part of it | The workers' analysis and the Product Owner's judgement, against §3 and §4; the check (§8.2) |

### 8.2 The mechanical check

* **Tool.** `tools/evidence/check_narrative_standard.py`, a build-time tool in `amthorn78/glow-hdengine-v2`. It reads exactly one input:
  * `--catalog-root DIR`, a narrative pack;
  * `--source FILE`, a complete transcript in the HDE Narrative Deliverables row form;
  * `--keyed FILE`, a JSON object of narrative key to paragraph, such as the examples.
* **Sentences.** A paragraph is split after `.`, `!` or `?` followed by whitespace. Sentences are compared case-insensitively, without the final full stop.
* **Shared-sentence rule and its scope.** Within one category and band, no sentence of a shared paragraph may appear in an `a_to_b` or `b_to_a` paragraph, **whatever their slots**. The check also reports, per slot, the groups in which the shared and a directional paragraph of the same slot share a sentence, the figure the Specification measured. In a partial set, only the paragraphs present are compared, and no coverage is asserted. The Product Owner confirms this scope, any slot, when approving this standard.
* **Claim patterns.** A paragraph fails when it contains a listed pattern at the start of a word, case-insensitively. So `safe` also catches "safety" and "Safe", and `fair` also catches "fairly" and "fairness". The check enforces exactly the patterns in the block below, no more and no fewer. The Specification's four words are the minimum.
* **Result.** Keys and counts only, never a paragraph or a sentence. Exit 0 when both rules hold. Exit 1 when either fails, naming the keys. Exit 2 when the check refuses an input it cannot read as one of the three forms.
* **The block.** The check reads this block at every run. It refuses to run unless `claim_match`, `sentence_rule` and `shared_sentence_scope` equal what it implements. A change to the rule or its scope therefore changes this block and the check together.

```json hde-crd-0005-narrative-standard-check
{
  "claim_match": "word_start_ignore_case",
  "claim_patterns": ["safe", "trust", "fair", "repair"],
  "sentence_rule": "split_after_terminal_mark_and_whitespace_compare_ignore_case_without_final_full_stop",
  "shared_sentence_scope": "same_category_and_band_any_slot"
}
```

## 9. Departures from reference canon

HDE Copy Tonality Guide (status Reference) prescribes language this standard removes or narrows:

* the Comfort seed "It feels safe and welcome";
* the Balance seed "Give and receive feel fair";
* the Alignment voice "fair, grounded, facing the same way";
* "Shared stays calm and even", where the mechanics show intensity or contrast (§6 rule 3).

The departure is carried by the item 21 ADR (WU-PR-10) and the Product Owner's HDE Build Notes record (Specification S04). Canon is unchanged by this document.

## 10. Coverage map

| Element | Specification S01 clause | Section |
| :- | :- | :- |
| (a) | "for each of the ten categories, a distinct construct grounded in what HDE Math Spec says the category's signals and components measure, and a plain member-facing description; Balance describes structural distribution across the pair. Under HDE Math Spec §5.2.11 its Channel component combines bilateral owner mass with mutual-state share. The score also uses bilateral center completion and a fixed midpoint Type component, with the zero rule when the Channel and center components are both zero. No band measures fairness, reciprocity, equality of effort, care or relationship quality; the categories the research found overlapping (Harmony, Comfort, Communication, Balance) each get a stated difference" | §3.1 to §3.10; Balance §3.2; differences §3.11 |
| (b) | "for each band, how copy conveys the category's relative strength without virtue, desirability or 'higher is better' (HDE Math Spec: bands 'make no claim about relationship quality or outcomes'; HDE Build Notes, member discovery ranking: the harness's band order is 'not a statement that a higher band is better for a member')" | §4 |
| (c) | "what the shared view says that the directional views do not, and how the two directional views differ" | §5 |
| (d) | "language rules: natural, concrete and recognizable; potential experience, not asserted behaviour; intensity, contrast or possible friction described neutrally where the mechanics support it, with no invented problem or diagnosis; no duplicated sentences across perspectives, vague imagery, generic reassurance, stock positive phrasing, or statement of actual safety, fairness, trust or repair" | §6 |
| (e) | "a recorded assessment of what specificity the governed selection inputs (category, band, perspective) and the available authored variants can support, and no copy implying more personalization than they support" | §7 |
| (f) | "for each of the five criteria (readability, category discrimination, band discrimination, perspective distinction, mechanical fidelity), how it is judged and by whom, including the mechanical check S02 uses for the claim language of (d)" | §8.1; the check §8.2 |

## 11. Sources

Read from `docs/hde/pfcanon/` in `amthorn78/glow-docs`:

* HDE Math Spec v1.3.13: §5.2.4, §5.2.11, §5.3.7, and the "No outcome claim" bullet.
* HDE Narratives Guide v1.5.4: §3.3, §3.4, §3.8, §7.1 to §7.3.
* HDE Copy Tonality Guide v1.2.0 (Reference): North star, "What we write", category micro-voices.
* HDE Build Notes v15.4.8: addendum 2.1, R-5.
* HDE-CRD-0005 Specification v1.1: S01, S02, P-4, P-5 (`docs/ephemeral/HDE-CRD-0005-specification-v1.1.md`).
