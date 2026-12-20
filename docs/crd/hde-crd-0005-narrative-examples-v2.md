# HDE-CRD-0005 — Magic-10 narrative examples, v2

## 1. Status

* **Change:** HDE-CRD-0005, requirement S01, the examples clause. Work unit WU-PR-10, which revised the examples after the Product Owner rejected the evaluation result on v1 (HDE-CRD-0005 Implementation Plan delta 02).
* **Phase:** Fermentation.
* **Release for evaluation:** the Product Owner's release of these examples is recorded in the WU-PR-10 records pull request in `amthorn78/glow-docs`, not here.
* **v1:** `docs/crd/hde-crd-0005-narrative-examples-v1.md` and its JSON are unchanged.

## 2. What these examples are

* **Written to the approved standard:** `docs/crd/hde-crd-0005-narrative-standard-v1.md`, with its §1, §3.2 and §8.1 amendments approved by the Product Owner in WU-PR-10.
* **The grid:** the six categories the research named (Harmony, Heat, Communication, Comfort, Expansion, Balance), each at the four bands (Cool, Open, Warm, Glow) and the three perspectives (shared, `a_to_b`, `b_to_a`), at slot 1. That is 72 paragraphs, one per cell. Slot 1 is the paragraph a member reads (the standard's §7).
* **Copy for evaluation, not bank text.** The narrative bank is unchanged.
* **The keyed source:** `docs/crd/hde-crd-0005-narrative-examples-v2.json`, one key per paragraph, `nar.<category>.<band>.<perspective>.1.example-02`. No owner test reads v2. WU-PR-10's recorded run shows that this document and the JSON carry the same 72 paragraphs, and that the paragraphs pass the standard's mechanical check and the narrative lints.

## 3. How to read an entry

* Each category has a section, each band a subsection, and each band three entries.
* **Shared view:** describes the pair. It reads the same for either member.
* **Directional view, a to b** and **Directional view, b to a:** each addresses one member about being with the other. Which member reads which is set by an ordering that carries no difference between the two people (the standard's §5), so the two directional views differ in wording, not in what they claim.

## 4. Evaluation

The method is the standard's §8.1.

## Harmony

### Harmony, Cool

**Shared view** `nar.harmony.cool.shared.1.example-02`

The two of you may each keep your own pace and mood rather than falling into step. Time together may feel like two separate rhythms side by side, which some find freeing and others find hard to read.

**Directional view, a to b** `nar.harmony.cool.a_to_b.1.example-02`

Your own sense of timing may stay distinct around this person. Even when you notice a shift in their pace, you may feel little pull to match it.

**Directional view, b to a** `nar.harmony.cool.b_to_a.1.example-02`

Around this person, your own pace and mood may stay clear to you, even when theirs is close by. You may notice their timing without any tug to share it.

### Harmony, Open

**Shared view** `nar.harmony.open.shared.1.example-02`

You may fall into step in one way and keep separate rhythms in another. You might share a mood, for instance, while keeping quite different paces.

**Directional view, a to b** `nar.harmony.open.a_to_b.1.example-02`

For a moment, you may feel your pace fall in with theirs. You can still sense your own rhythm when the two begin to differ.

**Directional view, b to a** `nar.harmony.open.b_to_a.1.example-02`

You may notice moments when their timing feels close to yours. Even then, you can still sense where your own pace differs.

### Harmony, Warm

**Shared view** `nar.harmony.warm.shared.1.example-02`

The two of you may fall into step in pace, mood or outlook without having to adjust. That attunement can be noticeable, and it can also make differences between you easy to overlook.

**Directional view, a to b** `nar.harmony.warm.a_to_b.1.example-02`

With this person, you may find your mood and theirs moving in the same direction without either of you steering it. You may notice how little you need to adjust.

**Directional view, b to a** `nar.harmony.warm.b_to_a.1.example-02`

You may feel ready to pause just as the pace between you eases. At moments like that, you can sense how closely your timing fits theirs.

### Harmony, Glow

**Shared view** `nar.harmony.glow.shared.1.example-02`

The two of you may find a strikingly close rhythm together. Even a small change of pace can feel like a turn you take in unison.

**Directional view, a to b** `nar.harmony.glow.a_to_b.1.example-02`

With this person, you may feel strongly in tune, even in silence. That closeness of rhythm can be absorbing, and at times you may want more room for your own pace.

**Directional view, b to a** `nar.harmony.glow.b_to_a.1.example-02`

Around this person, a shared mood may seem to settle over you both before you notice it. It can be compelling, and you may want to step back now and then to hear your own rhythm.

## Heat

### Heat, Cool

**Shared view** `nar.heat.cool.shared.1.example-02`

There is likely to be little charge pushing the two of you toward intensity or action. Time together is more likely to feel unhurried than electric.

**Directional view, a to b** `nar.heat.cool.a_to_b.1.example-02`

With this person, excitement can be present without building into urgency. You may notice little push to speed up, even when something sparks your interest.

**Directional view, b to a** `nar.heat.cool.b_to_a.1.example-02`

Even when you feel a spark of excitement around this person, it may stay gentle. You might feel little urge to hurry.

### Heat, Open

**Shared view** `nar.heat.open.shared.1.example-02`

A little charge may pass between you. Even in a quiet moment, there can be a flicker of excitement, a feeling of being ready to move.

**Directional view, a to b** `nar.heat.open.a_to_b.1.example-02`

You may feel a small rush of readiness around this person. It can feel like leaning forward a little in your seat, eager to get started.

**Directional view, b to a** `nar.heat.open.b_to_a.1.example-02`

Around this person, you may notice a light pull toward action or excitement. It may lift your pace a little without taking over.

### Heat, Warm

**Shared view** `nar.heat.warm.shared.1.example-02`

The charge between you is likely to be clear and lively. Time together can carry excitement, impatience or a restless edge, energizing on some days and tiring on others.

**Directional view, a to b** `nar.heat.warm.a_to_b.1.example-02`

With this person, plans can gather speed, and you may notice a restless edge as the sense of momentum builds. Waiting can feel harder than usual.

**Directional view, b to a** `nar.heat.warm.b_to_a.1.example-02`

Around this person, you may feel stirred up and ready to move. The momentum can be exciting, and it can also make it harder to sit still.

### Heat, Glow

**Shared view** `nar.heat.glow.shared.1.example-02`

The charge between you is likely to be intense. It can feel exhilarating, urgent or at times like too much, whether or not either of you acts on it.

**Directional view, a to b** `nar.heat.glow.a_to_b.1.example-02`

With this person, you may feel lit up and pushed forward, sometimes all at once. Slowing down may take real effort, and the intensity can be thrilling or draining.

**Directional view, b to a** `nar.heat.glow.b_to_a.1.example-02`

Around this person, you may feel a strong inner push toward movement and excitement. It can be hard to stay still, and the pace can outrun what you want.

## Communication

### Communication, Cool

**Shared view** `nar.communication.cool.shared.1.example-02`

A feeling may be easier to sense than to name when you are together. There can be little pull between you to find the words for it.

**Directional view, a to b** `nar.communication.cool.a_to_b.1.example-02`

With this person, a hunch may stay a hunch rather than becoming a sentence. More of your thinking may stay inside, where it can feel private.

**Directional view, b to a** `nar.communication.cool.b_to_a.1.example-02`

You may have a hunch you recognize by feel alone. In this person's company, you might feel little need to explain it, even to yourself.

### Communication, Open

**Shared view** `nar.communication.open.shared.1.example-02`

Between you, a few words may give a rough idea some shape. A feeling can begin to have a name while the details are still hazy.

**Directional view, a to b** `nar.communication.open.a_to_b.1.example-02`

With this person, you may find words with some ease for what you are sensing. Saying something out loud may help you see what you think.

**Directional view, b to a** `nar.communication.open.b_to_a.1.example-02`

In this person's company, you may feel a gentle urge to describe a hunch. Part of it can come into focus as you search for a phrase that fits.

### Communication, Warm

**Shared view** `nar.communication.warm.shared.1.example-02`

Between you, words may come easily, and ideas can take shape as you exchange them. It can be hard to leave a thought unfinished once it starts between you.

**Directional view, a to b** `nar.communication.warm.a_to_b.1.example-02`

A hunch can find words quite readily when you are with this person. You may feel drawn to say it aloud while you are still working out exactly what you mean.

**Directional view, b to a** `nar.communication.warm.b_to_a.1.example-02`

You may notice how easily a phrase comes to mind around this person. There can be a distinct pull to try it aloud, just to hear how it sounds.

### Communication, Glow

**Shared view** `nar.communication.glow.shared.1.example-02`

The pull to put things into words can be strong between you. One thought can bring up a whole string of others, all clamoring for words.

**Directional view, a to b** `nar.communication.glow.a_to_b.1.example-02`

With this person, you may feel a strong pull to put what you sense into words. Thoughts can sharpen in the saying, and even a rough idea may feel urgent to express.

**Directional view, b to a** `nar.communication.glow.b_to_a.1.example-02`

Around this person, words for half-formed thoughts may come close to the surface. The urge to give a hunch words while it is still taking shape can be intense.

## Comfort

### Comfort, Cool

**Shared view** `nar.comfort.cool.shared.1.example-02`

Being together may bring a faint sense of settling in. You might notice very little difference in how you hold your shoulders or how freely you breathe.

**Directional view, a to b** `nar.comfort.cool.a_to_b.1.example-02`

Your body may feel much as it does when you are on your own. You might notice a trace of ease in the way you sit beside them.

**Directional view, b to a** `nar.comfort.cool.b_to_a.1.example-02`

Around this person, any bodily sense of settling may be subtle. Your body may simply carry on as usual, with only a faint easing.

### Comfort, Open

**Shared view** `nar.comfort.open.shared.1.example-02`

Between you, there may be a mild ease, your bodies loosening a little in each other's company. It can feel like undoing a coat you had not noticed was tight.

**Directional view, a to b** `nar.comfort.open.a_to_b.1.example-02`

With this person, your shoulders may drop a little and your breathing slow a touch. There can be a gentle, everyday ease, more background than feature.

**Directional view, b to a** `nar.comfort.open.b_to_a.1.example-02`

Around this person, you may notice a slight easing of tension somewhere in your body. It is the kind of change you might only register once it has happened.

### Comfort, Warm

**Shared view** `nar.comfort.warm.shared.1.example-02`

There may be a clear sense of physical ease between you. You might recognize it in a softer posture or the feeling of a long, easy breath in each other's company.

**Directional view, a to b** `nar.comfort.warm.a_to_b.1.example-02`

With this person, you may feel tension leave your body and stillness come within reach. It can feel like setting down something you had been carrying.

**Directional view, b to a** `nar.comfort.warm.b_to_a.1.example-02`

You may notice a clear release of tension around this person. It can feel like the moment your shoulders settle and you realize how high you were holding them.

### Comfort, Glow

**Shared view** `nar.comfort.glow.shared.1.example-02`

A deep physical ease may settle between you. Time in each other's company can feel like one long exhale, deeply restful at times and a little too still at others.

**Directional view, a to b** `nar.comfort.glow.a_to_b.1.example-02`

You may feel your whole body unwind in this person's company. Even muscles you hardly notice can seem to let go.

**Directional view, b to a** `nar.comfort.glow.b_to_a.1.example-02`

In their presence, the feeling of release can spread through your whole body. You may notice how little effort it seems to take to rest where you are.

## Expansion

### Expansion, Cool

**Shared view** `nar.expansion.cool.shared.1.example-02`

The pull to explore something new together may be slight. A familiar subject can feel interesting just as it is, with little urge to look for another angle.

**Directional view, a to b** `nar.expansion.cool.a_to_b.1.example-02`

With this person, unfamiliar possibilities may stay at the edge of your attention. The known can feel like plenty for now.

**Directional view, b to a** `nar.expansion.cool.b_to_a.1.example-02`

Around this person, a new idea may pass through your mind without catching hold. The unfamiliar may exert only a slight pull on your attention.

### Expansion, Open

**Shared view** `nar.expansion.open.shared.1.example-02`

A familiar subject may spark a little curiosity between you. Even a small shift in the question can bring another possibility into view.

**Directional view, a to b** `nar.expansion.open.a_to_b.1.example-02`

You may find yourself looking twice at an idea you thought you knew. In this person's company, a different way of understanding it can begin to interest you.

**Directional view, b to a** `nar.expansion.open.b_to_a.1.example-02`

Around this person, an unfamiliar question may catch your interest. It can let in a glimpse of something you had not considered.

### Expansion, Warm

**Shared view** `nar.expansion.warm.shared.1.example-02`

Between you, curiosity may be lively, and possibilities you had not considered can come into view. Being together can unsettle familiar assumptions, which can feel exciting or disorienting.

**Directional view, a to b** `nar.expansion.warm.a_to_b.1.example-02`

With this person, you may feel drawn to learn or try something you have not done before. Change can feel within reach, and that pull can unsettle as much as it excites.

**Directional view, b to a** `nar.expansion.warm.b_to_a.1.example-02`

Around this person, you may notice your questions multiplying and a pull toward something new. It can leave you wondering about something you had felt sure of.

### Expansion, Glow

**Shared view** `nar.expansion.glow.shared.1.example-02`

Being together may stir an intense curiosity about what else is possible. Even the way you see yourselves can come into question. That can feel exciting or unsettling.

**Directional view, a to b** `nar.expansion.glow.a_to_b.1.example-02`

With this person, you may feel a strong pull toward the new and untested. Ideas for what to explore can pile up faster than you can follow them.

**Directional view, b to a** `nar.expansion.glow.b_to_a.1.example-02`

Around this person, you may catch yourself picturing a direction you had never imagined for yourself. The pull toward it can feel intense, and at times unsettling.

## Balance

### Balance, Cool

**Shared view** `nar.balance.cool.shared.1.example-02`

In each other's company, what you pick up from one another may run mostly one way. Either of you could be the one who picks up more.

**Directional view, a to b** `nar.balance.cool.a_to_b.1.example-02`

You may feel their ways rubbing off on you, or see your own ways coming through in them. The effect can run mostly one way, with either of you picking up more.

**Directional view, b to a** `nar.balance.cool.b_to_a.1.example-02`

You may sense a trace of their ways in yourself or recognize your own ways in them. The effect may run mostly from them to you, or mostly from you to them.

### Balance, Open

**Shared view** `nar.balance.open.shared.1.example-02`

Each of you may pick up some of the other's ways, sometimes more in one direction than the other. Between you, a quality may also take shape that neither of you has alone.

**Directional view, a to b** `nar.balance.open.a_to_b.1.example-02`

With this person, you may pick up some of their ways, and they some of yours. Either of you may pick up more. Some of what you sense together may fade when you part.

**Directional view, b to a** `nar.balance.open.b_to_a.1.example-02`

You may pick up some of their ways and see traces of yours in them. Either of you may pick up more. You might also sense a difference that fades when you are apart.

### Balance, Warm

**Shared view** `nar.balance.warm.shared.1.example-02`

The way you rub off on each other may be clear in both directions. You may also sense a quality between you that neither of you brings alone.

**Directional view, a to b** `nar.balance.warm.a_to_b.1.example-02`

You may notice a clear trace of their ways in yourself. You may also recognize what comes naturally to you in them.

**Directional view, b to a** `nar.balance.warm.b_to_a.1.example-02`

You may see your own ways in them, and something in yourself that you usually associate with them. Both can feel clear.

### Balance, Glow

**Shared view** `nar.balance.glow.shared.1.example-02`

Beyond what you pick up from each other, a distinct part of the connection may stand out vividly. It can feel like something that takes shape only when you are together.

**Directional view, a to b** `nar.balance.glow.a_to_b.1.example-02`

You may recognize what you pick up from each other. Yet a vivid part of what you feel in their company can be hard to trace to either of you alone.

**Directional view, b to a** `nar.balance.glow.b_to_a.1.example-02`

When you are apart, you may notice a striking difference. Alongside what you pick up from each other, there can be a feeling you sense distinctly only when you are together.
