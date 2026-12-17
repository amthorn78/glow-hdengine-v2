# HDE-CRD-0005 — Magic-10 narrative examples, v1

## 1. Status

* **Change:** HDE-CRD-0005, requirement S01, the examples clause. Work unit WU-PR-09.
* **Phase:** Fermentation.
* **Release for evaluation:** the Product Owner's release of these examples is recorded in the WU-PR-09 records pull request in `amthorn78/glow-docs`, not here.

## 2. What these examples are

* **Written to the approved standard:** `docs/crd/hde-crd-0005-narrative-standard-v1.md`, approved by the Product Owner at blob `ca1aeefc53b8147c1d70eaefc5c7697b3b96b6ce`.
* **The grid:** the six categories the research named (Harmony, Heat, Communication, Comfort, Expansion, Balance), each at the four bands (Cool, Open, Warm, Glow) and the three perspectives (shared, `a_to_b`, `b_to_a`), at slot 1. That is 72 paragraphs, one per cell. Slot 1 is the paragraph a member reads (the standard's §7).
* **Copy for evaluation, not bank text.** The narrative bank is unchanged.
* **The keyed source:** `docs/crd/hde-crd-0005-narrative-examples-v1.json`, one key per paragraph, `nar.<category>.<band>.<perspective>.1.example-01`. The owner test `tests/evidence/test_hde_crd_0005_narrative_examples.py` confirms that this document and the JSON carry the same 72 paragraphs, and that the paragraphs pass the standard's mechanical check and the narrative lints.

## 3. How to read an entry

* Each category has a section, each band a subsection, and each band three entries.
* **Shared view:** describes the pair. It reads the same for either member.
* **Directional view, a to b** and **Directional view, b to a:** each addresses one member about being with the other. Which member reads which is set by an ordering that carries no difference between the two people (the standard's §5), so the two directional views differ in wording, not in what they claim.

## 4. Evaluation

The evaluation's method, meaning who takes part, by what instrument and how many responses, is the Product Owner's decision P-4. This document chooses none, and a method may present the examples differently.

## Harmony

### Harmony, Cool

**Shared view** `nar.harmony.cool.shared.1.example-01`

Your rhythms and moods tend to run on separate tracks. Falling into step can take a while, and each of you may keep your own timing. There is room for both ways of moving side by side.

**Directional view, a to b** `nar.harmony.cool.a_to_b.1.example-01`

Around this person, you may notice your rhythm staying distinct from theirs. Your mood and theirs seldom line up on their own, and the difference can feel plain and unforced.

**Directional view, b to a** `nar.harmony.cool.b_to_a.1.example-01`

You may find that your timing and this person's rarely coincide. Your moods can drift in separate directions, with little pull to sync up.

### Harmony, Open

**Shared view** `nar.harmony.open.shared.1.example-01`

Now and then you fall into the same rhythm or mood without trying. At other times you move to your own timing. Shared values show up in places, without standing out.

**Directional view, a to b** `nar.harmony.open.a_to_b.1.example-01`

With this person, you might sometimes catch your mood matching theirs. Those moments come and go, and much of the time you keep your own beat.

**Directional view, b to a** `nar.harmony.open.b_to_a.1.example-01`

In this person's company, your rhythm may line up with theirs on some days and not on others. A sense of being in step is there, though it stays quiet.

### Harmony, Warm

**Shared view** `nar.harmony.warm.shared.1.example-01`

You often fall into step, matching each other in rhythm and mood. Many of the things that matter to you seem to line up. Moments of moving in unison tend to come back again and again.

**Directional view, a to b** `nar.harmony.warm.a_to_b.1.example-01`

Being with this person, you may often find your mood and theirs moving together. What you each value seems to sit close by.

**Directional view, b to a** `nar.harmony.warm.b_to_a.1.example-01`

You may notice a recurring sense of being in step with this person. Your timing tends to match, and what matters to each of you often lines up.

### Harmony, Glow

**Shared view** `nar.harmony.glow.shared.1.example-01`

You fall into step strongly, matching rhythm and mood in a way that is hard to miss. Much of what each of you values lines up. Moving in unison can feel almost automatic.

**Directional view, a to b** `nar.harmony.glow.a_to_b.1.example-01`

Next to this person, you may feel your rhythm lock in with theirs, often without a word. What matters to you and to them lines up in a pronounced way.

**Directional view, b to a** `nar.harmony.glow.b_to_a.1.example-01`

You may notice how closely your mood tracks this person's, sometimes before anything is said. Your values and theirs seem closely matched.

## Heat

### Heat, Cool

**Shared view** `nar.heat.cool.shared.1.example-01`

Between you, charge and quick movement run low. Time together can feel unhurried, with room to take things slowly. A spark may show now and then, but little pushes either of you to speed up.

**Directional view, a to b** `nar.heat.cool.a_to_b.1.example-01`

With this person, you may notice your energy settling rather than rising. There is little pull to rush or to stir things up, and taking your time can feel natural.

**Directional view, b to a** `nar.heat.cool.b_to_a.1.example-01`

Your energy may stay even around this person. Little in the pairing quickens you or sets you moving, and moments of excitement tend to pass softly.

### Heat, Open

**Shared view** `nar.heat.open.shared.1.example-01`

There is some charge between you and some quickened movement, present without taking over. Now and then a plan picks up speed or a moment feels lively. Much of the time things move at a steady speed.

**Directional view, a to b** `nar.heat.open.a_to_b.1.example-01`

In this person's company, you might feel a moderate stir of energy. Some days it nudges you to start something, and other days it stays in the background.

**Directional view, b to a** `nar.heat.open.b_to_a.1.example-01`

You may notice a light lift in your energy around this person at times. It is there when you look for it, without pressing on you.

### Heat, Warm

**Shared view** `nar.heat.warm.shared.1.example-01`

Charge and movement show up often between you. Things tend to get going, and moments of excitement or impatience recur. You may notice the tempo picking up when you spend time together.

**Directional view, a to b** `nar.heat.warm.a_to_b.1.example-01`

With this person, you may often feel stirred up and ready to move. Plans can gather speed quickly, and a restless edge may come with it.

**Directional view, b to a** `nar.heat.warm.b_to_a.1.example-01`

Around this person, you may notice your energy rising again and again. Ideas can turn into action sooner, and waiting can feel harder than usual.

### Heat, Glow

**Shared view** `nar.heat.glow.shared.1.example-01`

The charge between you is strong and hard to miss. Things move fast, and the intensity can feel exciting or, at times, like too much. Moments together rarely stay still for long.

**Directional view, a to b** `nar.heat.glow.a_to_b.1.example-01`

Being with this person, you may feel quickened and lit up, sometimes in a rush. The intensity can carry you forward fast, and slowing down may take effort.

**Directional view, b to a** `nar.heat.glow.b_to_a.1.example-01`

You may feel a strong current pulling you into motion around this person. Feelings and plans can surge quickly, and the momentum can feel intense.

## Communication

### Communication, Cool

**Shared view** `nar.communication.cool.shared.1.example-01`

Not much passes between you in words. Thoughts and feelings can stay unspoken for a while, and quiet stretches may go unfilled. When a story does get shared, it tends to arrive slowly.

**Directional view, a to b** `nar.communication.cool.a_to_b.1.example-01`

With this person, you may find that putting things into words takes its time. Hunches and feelings can stay with you rather than passing across.

**Directional view, b to a** `nar.communication.cool.b_to_a.1.example-01`

You may notice that little gets said in this person's company. Stories and ideas can sit unshared for a while, and the words come sparingly.

### Communication, Open

**Shared view** `nar.communication.open.shared.1.example-01`

Words, stories and feelings pass between you at a moderate rate. Some thoughts find words between you, and others go unsaid. The exchange is present without standing out.

**Directional view, a to b** `nar.communication.open.a_to_b.1.example-01`

Around this person, you may sometimes find words readily and at other times keep a thought to yourself. Ideas and hunches pass across now and then.

**Directional view, b to a** `nar.communication.open.b_to_a.1.example-01`

You may notice a moderate flow of conversation with this person. A story or a feeling may get shared here and there, without much push either way.

### Communication, Warm

**Shared view** `nar.communication.warm.shared.1.example-01`

Much gets put into words between you, and it keeps happening. Stories, opinions and feelings pass back and forth often. You may notice ideas taking shape as you exchange them.

**Directional view, a to b** `nar.communication.warm.a_to_b.1.example-01`

Alongside this person, you may often feel prompted to say what is on your mind. A thought can turn into a sentence quickly, and hunches tend to get voiced.

**Directional view, b to a** `nar.communication.warm.b_to_a.1.example-01`

In this person's company, you may notice words coming to you more readily. Stories and feelings get passed across again and again, and a quiet spell seldom lasts.

### Communication, Glow

**Shared view** `nar.communication.glow.shared.1.example-01`

Words flow strongly between you, and the exchange is hard to miss. Stories, feelings and hunches pass back and forth at a quick clip. Thinking out loud together can feel constant.

**Directional view, a to b** `nar.communication.glow.a_to_b.1.example-01`

With this person, you may find yourself putting almost everything into words. Ideas can tumble out fast, and much of what you feel gets voiced.

**Directional view, b to a** `nar.communication.glow.b_to_a.1.example-01`

You may notice how much gets said whenever you are with this person. Thoughts turn into conversation quickly, and the stream of stories and feelings can feel intense.

## Comfort

### Comfort, Cool

**Shared view** `nar.comfort.cool.shared.1.example-01`

Ease comes lightly between you. Feelings and needs may take time to surface, and settling in can feel slow. There is plenty of space, with little in the pairing that soothes or steadies.

**Directional view, a to b** `nar.comfort.cool.a_to_b.1.example-01`

With this person, you may notice that relaxing takes a while. Your feelings may stay tucked away early on, and your body can take its time to settle.

**Directional view, b to a** `nar.comfort.cool.b_to_a.1.example-01`

A sense of ease may come slowly around this person. You might keep your needs to yourself for a stretch, and feeling at home can take time.

### Comfort, Open

**Shared view** `nar.comfort.open.shared.1.example-01`

There is a moderate sense of ease between you. Feelings and needs can show some of the time, and settling in tends to happen at an ordinary speed.

**Directional view, a to b** `nar.comfort.open.a_to_b.1.example-01`

In this person's company, you may feel somewhat at ease. Some of what you feel comes out readily, and some stays put.

**Directional view, b to a** `nar.comfort.open.b_to_a.1.example-01`

Around this person, you may notice a quiet, moderate comfort. Your shoulders can drop a little, and your needs can find some room.

### Comfort, Warm

**Shared view** `nar.comfort.warm.shared.1.example-01`

Ease shows up often between you. Feelings and needs tend to have room, and a settled feeling keeps returning. You may notice how readily your bodies relax together.

**Directional view, a to b** `nar.comfort.warm.a_to_b.1.example-01`

With this person, you may often feel your guard lower and your breathing slow. What you feel has room to show, and that ease tends to come back.

**Directional view, b to a** `nar.comfort.warm.b_to_a.1.example-01`

Around this person, you may notice yourself settling in again and again. Your needs seem to have space, and a steady calm can recur.

### Comfort, Glow

**Shared view** `nar.comfort.glow.shared.1.example-01`

Ease is strong between you and hard to miss. Feelings and needs have plenty of room, and a deep, bodily sense of settling comes quickly. The comfort here can feel pronounced.

**Directional view, a to b** `nar.comfort.glow.a_to_b.1.example-01`

Being with this person, you may feel at ease very soon. Whatever you are feeling has room to surface, and your body tends to unwind.

**Directional view, b to a** `nar.comfort.glow.b_to_a.1.example-01`

You may notice a pronounced ease around this person, felt in your body as much as in your mood. Your needs and feelings seem to have all the room they want.

## Expansion

### Expansion, Cool

**Shared view** `nar.expansion.cool.shared.1.example-01`

Curiosity and change stay in the background between you. New experiences are possible, though little in the pairing sets them moving. Familiar routines may hold for long stretches.

**Directional view, a to b** `nar.expansion.cool.a_to_b.1.example-01`

With this person, you may notice little pull toward the unfamiliar. Your urge to try something new tends to stay quiet.

**Directional view, b to a** `nar.expansion.cool.b_to_a.1.example-01`

Around this person, the wish to explore may stay mild. Plans for something new can wait, and the known may feel like plenty for now.

### Expansion, Open

**Shared view** `nar.expansion.open.shared.1.example-01`

Some curiosity and change move between you. Now and then a new idea, place or interest comes up, and at other times things stay as they are.

**Directional view, a to b** `nar.expansion.open.a_to_b.1.example-01`

Alongside this person, you might sometimes feel drawn to try something different. The pull toward new experience is moderate and comes in waves.

**Directional view, b to a** `nar.expansion.open.b_to_a.1.example-01`

You may feel curious about something new around this person from time to time. A question or an unfamiliar plan surfaces here and there, without pressing.

### Expansion, Warm

**Shared view** `nar.expansion.warm.shared.1.example-01`

Curiosity and change come up often between you. New interests, places or questions keep appearing, and plans can shift toward the untried.

**Directional view, a to b** `nar.expansion.warm.a_to_b.1.example-01`

With this person, you may often feel the urge to learn or do something you have not done before. Change can look inviting rather than distant.

**Directional view, b to a** `nar.expansion.warm.b_to_a.1.example-01`

In this person's company, you may notice your questions multiplying. Unfamiliar ideas keep catching your interest, and routines may loosen.

### Expansion, Glow

**Shared view** `nar.expansion.glow.shared.1.example-01`

Curiosity and change run strong between you, and it is hard to miss. New experiences, questions and turns of plan keep arriving, sometimes faster than they can settle. Staying the same can feel unlikely.

**Directional view, a to b** `nar.expansion.glow.a_to_b.1.example-01`

Being with this person, you may feel a pronounced pull toward the new and the untested. Ideas for what to explore next can pile up quickly.

**Directional view, b to a** `nar.expansion.glow.b_to_a.1.example-01`

Around this person, you may notice a strong urge to explore and to change. New interests and fresh questions can arrive in quick succession.

## Balance

### Balance, Cool

**Shared view** `nar.balance.cool.shared.1.example-01`

What each of you brings tends to sit on separate sides. Little is held in common, so the pairing can feel uneven in places. You may notice more difference than overlap between you.

**Directional view, a to b** `nar.balance.cool.a_to_b.1.example-01`

With this person, you may notice how much of what you bring is yours alone. Your strengths and theirs seldom sit in the same place.

**Directional view, b to a** `nar.balance.cool.b_to_a.1.example-01`

Around this person, you may find that you each carry different pieces. Where you are full, they may be light, and the reverse.

### Balance, Open

**Shared view** `nar.balance.open.shared.1.example-01`

What you each bring is spread between you in a moderate way. Some of it sits with each of you alone, and some you hold together. Neither side stands out much.

**Directional view, a to b** `nar.balance.open.a_to_b.1.example-01`

You may sense a mix of what is yours and what you share with this person. Some pieces fit together, while others stay with you or with them.

**Directional view, b to a** `nar.balance.open.b_to_a.1.example-01`

In this person's company, you may notice some overlap and some difference in what you each bring. The mix tends to feel moderate and unremarkable.

### Balance, Warm

**Shared view** `nar.balance.warm.shared.1.example-01`

Much of what you each bring is spread evenly between you. A noticeable share is held in common or completed together, and this keeps showing up.

**Directional view, a to b** `nar.balance.warm.a_to_b.1.example-01`

Alongside this person, you may often notice that what you bring and what they bring sit side by side. Many pieces seem to be carried by both of you.

**Directional view, b to a** `nar.balance.warm.b_to_a.1.example-01`

Around this person, you may find that much of what matters is carried on both sides. Little of it seems to rest with either of you alone.

### Balance, Glow

**Shared view** `nar.balance.glow.shared.1.example-01`

What you each bring is spread strongly and evenly between you. Much of it is held in common or completed together, in a way that is hard to miss. Almost nothing sits on a side of its own.

**Directional view, a to b** `nar.balance.glow.a_to_b.1.example-01`

Being with this person, you may notice how much of what you have is matched or completed by them. Very little seems to stand apart on your side only.

**Directional view, b to a** `nar.balance.glow.b_to_a.1.example-01`

You may find that most of what you bring has a counterpart in this person. That sense of an even spread between you is pronounced.
