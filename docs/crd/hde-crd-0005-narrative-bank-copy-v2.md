# HDE-CRD-0005 — Magic-10 narrative bank copy, v2

## 1. Status

This copy corrects three S02 fallback paragraphs identified in T04, attempt 1. It retains the 360 identities, all first choices and the accepted examples from v1 (Git blob `b95f842e583c1710f069c99dd1efdd0b0efe0d83`). The v1 approval applies to that blob alone. This file records no approval, release or QA verdict.

The editorial standard in §2 governs the wording. HDE Build Notes §§2.13–2.15 and 2.19 establish the copy and publication route. HDE Narratives Guide §§3.3 and 7 govern the lints and fallback order. The Product Owner publishes approved text in HDE Narrative Deliverables.

## 2. What it contains

* **The standard it is written to:** `docs/crd/hde-crd-0005-narrative-standard-v1.md` at blob `0758a8328c0881bb702ee5f70c9bec2dd31e3248`.
* **The grid:** 360 rows, each of the 360 narrative identities once, with no repeated row. Ten categories, four bands, three perspectives and three ranked slots. Every key is the current key in `catalog/narratives/keys.json`.
* **Slot 1 of Balance, Comfort, Communication, Expansion, Harmony and Heat** is the paragraph of the accepted examples v2 (`docs/crd/hde-crd-0005-narrative-examples-v2.json`, blob `c61a939880d9610a8c56bff39842e9e0a0a71380`) for the same category, band and perspective. Every other paragraph is new.

## 3. How to read a row

* Each row has six fields, in this order: the category, the band, the perspective, the slot, the narrative key and the paragraph.
* The shared view describes the pair. Each directional view, `a_to_b` and `b_to_a`, addresses one member about being with the other.
* Slot 1 is the paragraph a member reads unless it is ineligible. Slots 2 and 3 are distinct, ranked fallback paragraphs, considered only when an earlier slot is ineligible (HDE Narratives Guide §7.1).
* Sections follow the categories in alphabetical order. Within a section, rows run by band (Cool, Open, Warm, Glow), then by perspective (shared, `a_to_b`, `b_to_a`), then by slot.

## Alignment

```text
BEGIN NARRATIVES REQUEST

CATEGORY: alignment
BAND: Cool
PERSPECTIVE: shared
SLOT: 1
ID: nar.alignment.cool.shared.1.face-01
TEXT: The two of you may head in quite different directions. What each of you stands for can sit apart without much overlap.

CATEGORY: alignment
BAND: Cool
PERSPECTIVE: shared
SLOT: 2
ID: nar.alignment.cool.shared.2.face-01
TEXT: Your aims may point different ways when you spend time together. Each of you can hold your own convictions without them meeting.

CATEGORY: alignment
BAND: Cool
PERSPECTIVE: shared
SLOT: 3
ID: nar.alignment.cool.shared.3.face-01
TEXT: There may be little sense of facing the same way between you. Plans and purposes can run on separate lines.

CATEGORY: alignment
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.alignment.cool.a_to_b.1.face-01
TEXT: With this person, you may keep your own sense of direction intact. Where they are heading may hold little pull for you.

CATEGORY: alignment
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.alignment.cool.a_to_b.2.face-01
TEXT: Around this person, your convictions may stay as they were. You can notice what moves them without feeling drawn to it.

CATEGORY: alignment
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.alignment.cool.a_to_b.3.face-01
TEXT: With this person, your aims may stay firmly your own. Their purpose can be clear to you and still feel separate.

CATEGORY: alignment
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.alignment.cool.b_to_a.1.face-01
TEXT: In this person's company, you may stay with your own course. Their direction can sit beside yours without changing it.

CATEGORY: alignment
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.alignment.cool.b_to_a.2.face-01
TEXT: You may notice that what you stand for and what this person stands for rarely meet. That distance can feel simply neutral.

CATEGORY: alignment
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.alignment.cool.b_to_a.3.face-01
TEXT: Around this person, your sense of purpose may hold its shape. You might feel little urge to bend it toward theirs.

CATEGORY: alignment
BAND: Open
PERSPECTIVE: shared
SLOT: 1
ID: nar.alignment.open.shared.1.face-01
TEXT: You may lean the same way on some things and part ways on others. A shared aim can appear here and there while your larger directions stay your own.

CATEGORY: alignment
BAND: Open
PERSPECTIVE: shared
SLOT: 2
ID: nar.alignment.open.shared.2.face-01
TEXT: Between you, purposes may overlap in places. Some convictions can line up while others point elsewhere.

CATEGORY: alignment
BAND: Open
PERSPECTIVE: shared
SLOT: 3
ID: nar.alignment.open.shared.3.face-01
TEXT: Some goals may matter to both of you. You might want the same change for different reasons.

CATEGORY: alignment
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.alignment.open.a_to_b.1.face-01
TEXT: With this person, you may find a few of your aims sitting near theirs. The overlap can feel present without being central.

CATEGORY: alignment
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.alignment.open.a_to_b.2.face-01
TEXT: Around this person, a principle you hold may find an echo now and then. Other parts of your direction can stay distinctly yours.

CATEGORY: alignment
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.alignment.open.a_to_b.3.face-01
TEXT: With this person, you may sometimes feel your plans pointing the way theirs do. That sense of a common direction can come and go.

CATEGORY: alignment
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.alignment.open.b_to_a.1.face-01
TEXT: In this person's company, you may notice some common ground in what you are working toward. Much of your path can still be your own.

CATEGORY: alignment
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.alignment.open.b_to_a.2.face-01
TEXT: You may feel, at times, that this person stands on some of the ground you stand on. Elsewhere your convictions can diverge without fuss.

CATEGORY: alignment
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.alignment.open.b_to_a.3.face-01
TEXT: Around this person, part of your sense of purpose may line up with theirs. It can be a partial fit, real in places.

CATEGORY: alignment
BAND: Warm
PERSPECTIVE: shared
SLOT: 1
ID: nar.alignment.warm.shared.1.face-01
TEXT: The two of you may often lean the same way, toward aims and convictions that sit close together. Moving in a shared direction can feel natural.

CATEGORY: alignment
BAND: Warm
PERSPECTIVE: shared
SLOT: 2
ID: nar.alignment.warm.shared.2.face-01
TEXT: Your purposes may line up often, so that plans take shape around a shared direction. What each of you stands for can feel close.

CATEGORY: alignment
BAND: Warm
PERSPECTIVE: shared
SLOT: 3
ID: nar.alignment.warm.shared.3.face-01
TEXT: Between you, a sense of heading somewhere together may recur. Your principles can sit near each other most of the time.

CATEGORY: alignment
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.alignment.warm.a_to_b.1.face-01
TEXT: With this person, you may often feel your sense of direction confirmed. What you are aiming for and what they are aiming for can line up readily.

CATEGORY: alignment
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.alignment.warm.a_to_b.2.face-01
TEXT: Around this person, your convictions may feel steady and close to theirs. That alignment can show up again and again in ordinary choices.

CATEGORY: alignment
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.alignment.warm.a_to_b.3.face-01
TEXT: With this person, you may often notice that your plans fit alongside theirs. Pointing the same way can feel easy and recurring.

CATEGORY: alignment
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.alignment.warm.b_to_a.1.face-01
TEXT: In this person's company, the ground you stand on may often feel shared. You might find your aims pointing where theirs point.

CATEGORY: alignment
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.alignment.warm.b_to_a.2.face-01
TEXT: You may often sense that this person is heading where you are heading. That shared course can feel clear in everyday decisions.

CATEGORY: alignment
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.alignment.warm.b_to_a.3.face-01
TEXT: Around this person, your principles may frequently find company. Moving toward what you stand for can feel like moving alongside them.

CATEGORY: alignment
BAND: Glow
PERSPECTIVE: shared
SLOT: 1
ID: nar.alignment.glow.shared.1.face-01
TEXT: The two of you may strongly lean the same way. A shared purpose can feel pronounced, and your convictions may seem to stand on the same ground.

CATEGORY: alignment
BAND: Glow
PERSPECTIVE: shared
SLOT: 2
ID: nar.alignment.glow.shared.2.face-01
TEXT: Between you, direction and conviction may line up to a striking degree. Pursuing an aim together can feel powerful and clear.

CATEGORY: alignment
BAND: Glow
PERSPECTIVE: shared
SLOT: 3
ID: nar.alignment.glow.shared.3.face-01
TEXT: Your sense of where you are going may be strongly shared. That firm alignment can feel steadying, and it can make any divergence stand out sharply.

CATEGORY: alignment
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.alignment.glow.a_to_b.1.face-01
TEXT: With this person, you may feel a strong sense of standing for the same things. Your direction and theirs can seem to run as a single line.

CATEGORY: alignment
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.alignment.glow.a_to_b.2.face-01
TEXT: Around this person, your convictions may feel vividly echoed. The pull to move toward a shared aim can be strong.

CATEGORY: alignment
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.alignment.glow.a_to_b.3.face-01
TEXT: With this person, your purpose may feel sharply in focus alongside theirs. That pronounced alignment can be energizing and, at times, intense.

CATEGORY: alignment
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.alignment.glow.b_to_a.1.face-01
TEXT: In this person's company, you may sense your aims and theirs pointing firmly the same way. It can feel striking how closely your directions line up.

CATEGORY: alignment
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.alignment.glow.b_to_a.2.face-01
TEXT: You may feel strongly aligned with this person in what you stand for. Heading toward an aim side by side can feel compelling.

CATEGORY: alignment
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.alignment.glow.b_to_a.3.face-01
TEXT: Around this person, your sense of direction may feel powerfully reinforced. The shared conviction can feel absorbing and hard to step back from.

END
```

## Balance

```text
BEGIN NARRATIVES REQUEST

CATEGORY: balance
BAND: Cool
PERSPECTIVE: shared
SLOT: 1
ID: nar.balance.cool.shared.1.fair-01
TEXT: In each other's company, what you pick up from one another may run mostly one way. Either of you could be the one who picks up more.

CATEGORY: balance
BAND: Cool
PERSPECTIVE: shared
SLOT: 2
ID: nar.balance.cool.shared.2.fair-01
TEXT: In each other's company, the rubbing off may lean heavily to a single side. That side could be either of you.

CATEGORY: balance
BAND: Cool
PERSPECTIVE: shared
SLOT: 3
ID: nar.balance.cool.shared.3.fair-01
TEXT: What you take on from each other may sit lopsided. Either person's ways could be the ones that show through more.

CATEGORY: balance
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.balance.cool.a_to_b.1.fair-01
TEXT: You may feel their ways rubbing off on you, or see your own ways coming through in them. The effect can run mostly one way, with either of you picking up more.

CATEGORY: balance
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.balance.cool.a_to_b.2.fair-01
TEXT: Around this person, you may notice influence running mostly in a single direction. You might pick up their ways, or they might pick up yours.

CATEGORY: balance
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.balance.cool.a_to_b.3.fair-01
TEXT: With this person, the rubbing off may feel uneven. It could lean toward you or toward them.

CATEGORY: balance
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.balance.cool.b_to_a.1.fair-01
TEXT: You may sense a trace of their ways in yourself or recognize your own ways in them. The effect may run mostly from them to you, or mostly from you to them.

CATEGORY: balance
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.balance.cool.b_to_a.2.fair-01
TEXT: In this person's company, you may sense the influence between you leaning to a single side. It might lean toward them or toward you.

CATEGORY: balance
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.balance.cool.b_to_a.3.fair-01
TEXT: You may find that what passes between you flows mostly in a single direction. It could be you or this person who takes on the other's ways.

CATEGORY: balance
BAND: Open
PERSPECTIVE: shared
SLOT: 1
ID: nar.balance.open.shared.1.fair-01
TEXT: Each of you may pick up some of the other's ways, sometimes more in one direction than the other. Between you, a quality may also take shape that neither of you has alone.

CATEGORY: balance
BAND: Open
PERSPECTIVE: shared
SLOT: 2
ID: nar.balance.open.shared.2.fair-01
TEXT: Influence may pass both ways between you, a little unevenly at times. Something can also arise in your time together that is not simply either person's.

CATEGORY: balance
BAND: Open
PERSPECTIVE: shared
SLOT: 3
ID: nar.balance.open.shared.3.fair-01
TEXT: Each of you may bring something the other does not, and some of it may rub off. There can also be a quality that shows up only while you are together.

CATEGORY: balance
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.balance.open.a_to_b.1.fair-01
TEXT: With this person, you may pick up some of their ways, and they some of yours. Either of you may pick up more. Some of what you sense together may fade when you part.

CATEGORY: balance
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.balance.open.a_to_b.2.fair-01
TEXT: You may notice a little of this person's manner in yourself, and yours in them. You might pick up more from them, or they might pick up more from you.

CATEGORY: balance
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.balance.open.a_to_b.3.fair-01
TEXT: With this person, you may sense a quality that is present only when you are together. It can fade once you go your separate ways.

CATEGORY: balance
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.balance.open.b_to_a.1.fair-01
TEXT: You may pick up some of their ways and see traces of yours in them. Either of you may pick up more. You might also sense a difference that fades when you are apart.

CATEGORY: balance
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.balance.open.b_to_a.2.fair-01
TEXT: In this person's company, you may recognize some of your own ways in them and a little of theirs in you. The influence can lean either way.

CATEGORY: balance
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.balance.open.b_to_a.3.fair-01
TEXT: You may notice something in your time with this person that neither of you shows alone. That quality, formed between you, may fade once you are apart.

CATEGORY: balance
BAND: Warm
PERSPECTIVE: shared
SLOT: 1
ID: nar.balance.warm.shared.1.fair-01
TEXT: The way you rub off on each other may be clear in both directions. You may also sense a quality between you that neither of you brings alone.

CATEGORY: balance
BAND: Warm
PERSPECTIVE: shared
SLOT: 2
ID: nar.balance.warm.shared.2.fair-01
TEXT: What you take on from each other may flow both ways in roughly balanced measure. A distinct quality can also form when the two of you are together.

CATEGORY: balance
BAND: Warm
PERSPECTIVE: shared
SLOT: 3
ID: nar.balance.warm.shared.3.fair-01
TEXT: In each other's company, influence may move back and forth readily. Part of what you feel together may belong to neither of you alone.

CATEGORY: balance
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.balance.warm.a_to_b.1.fair-01
TEXT: You may notice a clear trace of their ways in yourself. You may also recognize what comes naturally to you in them.

CATEGORY: balance
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.balance.warm.a_to_b.2.fair-01
TEXT: Around this person, you may often notice a way of reacting in yourself that feels like theirs. You may also see your own manner showing in them.

CATEGORY: balance
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.balance.warm.a_to_b.3.fair-01
TEXT: You may catch yourself reacting in a way you recognize in this person. You might also notice a clear trace of your own manner in them.

CATEGORY: balance
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.balance.warm.b_to_a.1.fair-01
TEXT: You may see your own ways in them, and something in yourself that you usually associate with them. Both can feel clear.

CATEGORY: balance
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.balance.warm.b_to_a.2.fair-01
TEXT: In this person's company, something of their manner may show up in you, and something of yours in them. The influence can feel noticeable in both directions.

CATEGORY: balance
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.balance.warm.b_to_a.3.fair-01
TEXT: You may recognize your own manner in this person quite clearly. In your own reactions, you might also pick up a distinct trace of theirs.

CATEGORY: balance
BAND: Glow
PERSPECTIVE: shared
SLOT: 1
ID: nar.balance.glow.shared.1.fair-01
TEXT: Beyond what you pick up from each other, a distinct part of the connection may stand out vividly. It can feel like something that takes shape only when you are together.

CATEGORY: balance
BAND: Glow
PERSPECTIVE: shared
SLOT: 2
ID: nar.balance.glow.shared.2.fair-01
TEXT: Between you, influence may run in both directions in strong measure. A vivid quality may also arise that exists only in your time together.

CATEGORY: balance
BAND: Glow
PERSPECTIVE: shared
SLOT: 3
ID: nar.balance.glow.shared.3.fair-01
TEXT: Alongside what you pick up from each other, you may be struck by how different it feels to be together. What stands out most can seem to come from neither of you alone.

CATEGORY: balance
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.balance.glow.a_to_b.1.fair-01
TEXT: You may recognize what you pick up from each other. Yet a vivid part of what you feel in their company can be hard to trace to either of you alone.

CATEGORY: balance
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.balance.glow.a_to_b.2.fair-01
TEXT: Around this person, you may feel something take shape that you cannot trace to yourself or to them. It can be vivid while you are together and gone soon after.

CATEGORY: balance
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.balance.glow.a_to_b.3.fair-01
TEXT: With this person, you may take on their ways and see yours in them, both strongly. Alongside that, a feeling may appear that belongs only to your time together.

CATEGORY: balance
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.balance.glow.b_to_a.1.fair-01
TEXT: When you are apart, you may notice a striking difference. Alongside what you pick up from each other, there can be a feeling you sense distinctly only when you are together.

CATEGORY: balance
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.balance.glow.b_to_a.2.fair-01
TEXT: In this person's company, a pronounced feeling may arise that seems to come from neither of you alone. It belongs to your time together and may recede once you part.

CATEGORY: balance
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.balance.glow.b_to_a.3.fair-01
TEXT: You may notice their manner in yourself and yours in them, both clearly. Something further may also appear between you, vivid while it lasts.

END
```

## Comfort

```text
BEGIN NARRATIVES REQUEST

CATEGORY: comfort
BAND: Cool
PERSPECTIVE: shared
SLOT: 1
ID: nar.comfort.cool.shared.1.safe-01
TEXT: Being together may bring a faint sense of settling in. You might notice very little difference in how you hold your shoulders or how freely you breathe.

CATEGORY: comfort
BAND: Cool
PERSPECTIVE: shared
SLOT: 2
ID: nar.comfort.cool.shared.2.safe-01
TEXT: Time together may leave your bodies much as they were. Any ease between you is likely to be light and easy to miss.

CATEGORY: comfort
BAND: Cool
PERSPECTIVE: shared
SLOT: 3
ID: nar.comfort.cool.shared.3.safe-01
TEXT: There may be little noticeable loosening when you share a room. Feelings can stay where they are instead of coming forward.

CATEGORY: comfort
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.comfort.cool.a_to_b.1.safe-01
TEXT: Your body may feel much as it does when you are on your own. You might notice a trace of ease in the way you sit beside them.

CATEGORY: comfort
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.comfort.cool.a_to_b.2.safe-01
TEXT: Around this person, your body may keep its usual tension. You might settle a little over time, but the change can be hard to detect.

CATEGORY: comfort
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.comfort.cool.a_to_b.3.safe-01
TEXT: With this person, your feelings may stay mostly tucked away. Ease can be present without becoming something you notice.

CATEGORY: comfort
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.comfort.cool.b_to_a.1.safe-01
TEXT: Around this person, any bodily sense of settling may be subtle. Your body may simply carry on as usual, with only a faint easing.

CATEGORY: comfort
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.comfort.cool.b_to_a.2.safe-01
TEXT: In this person's company, your posture may stay just as it usually is. Settling in, if it comes, may be quiet and brief.

CATEGORY: comfort
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.comfort.cool.b_to_a.3.safe-01
TEXT: You may find that this person's presence changes little in how relaxed you feel. Your feelings can stay in the background without asking for room.

CATEGORY: comfort
BAND: Open
PERSPECTIVE: shared
SLOT: 1
ID: nar.comfort.open.shared.1.safe-01
TEXT: Between you, there may be a mild ease, your bodies loosening a little in each other's company. It can feel like undoing a coat you had not noticed was tight.

CATEGORY: comfort
BAND: Open
PERSPECTIVE: shared
SLOT: 2
ID: nar.comfort.open.shared.2.safe-01
TEXT: Being together may soften things a little, without much fanfare. Feelings can come to the surface now and then and find some room.

CATEGORY: comfort
BAND: Open
PERSPECTIVE: shared
SLOT: 3
ID: nar.comfort.open.shared.3.safe-01
TEXT: A moderate ease may run through your time together. You might notice it when a pause between you feels unhurried and restful.

CATEGORY: comfort
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.comfort.open.a_to_b.1.safe-01
TEXT: With this person, your shoulders may drop a little and your breathing slow a touch. There can be a gentle, everyday ease, more background than feature.

CATEGORY: comfort
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.comfort.open.a_to_b.2.safe-01
TEXT: Around this person, your jaw or hands may loosen without your noticing at first. Ease can be present in a steady, low-key way.

CATEGORY: comfort
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.comfort.open.a_to_b.3.safe-01
TEXT: With this person, a feeling you would usually hold back may find a little room. The ease can be real without being striking.

CATEGORY: comfort
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.comfort.open.b_to_a.1.safe-01
TEXT: Around this person, you may notice a slight easing of tension somewhere in your body. It is the kind of change you might only register once it has happened.

CATEGORY: comfort
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.comfort.open.b_to_a.2.safe-01
TEXT: In this person's company, your breathing may even out a little. It is a modest ease that sits quietly in the background.

CATEGORY: comfort
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.comfort.open.b_to_a.3.safe-01
TEXT: You may find it a bit easier to let a feeling show around this person. The easing can be gentle and ordinary.

CATEGORY: comfort
BAND: Warm
PERSPECTIVE: shared
SLOT: 1
ID: nar.comfort.warm.shared.1.safe-01
TEXT: There may be a clear sense of physical ease between you. You might recognize it in a softer posture or the feeling of a long, easy breath in each other's company.

CATEGORY: comfort
BAND: Warm
PERSPECTIVE: shared
SLOT: 2
ID: nar.comfort.warm.shared.2.safe-01
TEXT: Ease may come readily and often between you. Feelings and wants can have room to show, and your bodies may relax in each other's company.

CATEGORY: comfort
BAND: Warm
PERSPECTIVE: shared
SLOT: 3
ID: nar.comfort.warm.shared.3.safe-01
TEXT: Time together may often feel physically restful. You might notice how often you sink back into your seat, unhurried and at ease.

CATEGORY: comfort
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.comfort.warm.a_to_b.1.safe-01
TEXT: With this person, you may feel tension leave your body and stillness come within reach. It can feel like setting down something you had been carrying.

CATEGORY: comfort
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.comfort.warm.a_to_b.2.safe-01
TEXT: Around this person, your body may often loosen into a comfortable stillness. You can feel it settle again and again over ordinary days.

CATEGORY: comfort
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.comfort.warm.a_to_b.3.safe-01
TEXT: With this person, what you feel may come forward with little hesitation. There can be a recurring sense of room to be as you are.

CATEGORY: comfort
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.comfort.warm.b_to_a.1.safe-01
TEXT: You may notice a clear release of tension around this person. It can feel like the moment your shoulders settle and you realize how high you were holding them.

CATEGORY: comfort
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.comfort.warm.b_to_a.2.safe-01
TEXT: In this person's company, you may often notice your breath slowing and your limbs growing heavy and relaxed. That ease can return time after time.

CATEGORY: comfort
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.comfort.warm.b_to_a.3.safe-01
TEXT: You may find your feelings come out readily around this person. Being at ease with them can feel like a regular part of your days.

CATEGORY: comfort
BAND: Glow
PERSPECTIVE: shared
SLOT: 1
ID: nar.comfort.glow.shared.1.safe-01
TEXT: A deep physical ease may settle between you. Time in each other's company can feel like one long exhale, deeply restful at times and a little too still at others.

CATEGORY: comfort
BAND: Glow
PERSPECTIVE: shared
SLOT: 2
ID: nar.comfort.glow.shared.2.safe-01
TEXT: A deep ease may settle between you, like a breath you can finally let out in full. Even a strong feeling may seem to have plenty of room.

CATEGORY: comfort
BAND: Glow
PERSPECTIVE: shared
SLOT: 3
ID: nar.comfort.glow.shared.3.safe-01
TEXT: Being together may feel profoundly restful. That strong sense of ease can be soothing, and on some days it can make getting moving harder.

CATEGORY: comfort
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.comfort.glow.a_to_b.1.safe-01
TEXT: You may feel your whole body unwind in this person's company. Even muscles you hardly notice can seem to let go.

CATEGORY: comfort
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.comfort.glow.a_to_b.2.safe-01
TEXT: Around this person, you may sink into a full, unmistakable ease. Your feelings can surface freely, without holding back.

CATEGORY: comfort
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.comfort.glow.a_to_b.3.safe-01
TEXT: With this person, the urge to rest may be strong. You might feel so settled that stirring yourself takes a moment.

CATEGORY: comfort
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.comfort.glow.b_to_a.1.safe-01
TEXT: In their presence, the feeling of release can spread through your whole body. You may notice how little effort it seems to take to rest where you are.

CATEGORY: comfort
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.comfort.glow.b_to_a.2.safe-01
TEXT: In this person's company, a profound ease may wash over you. What you feel can show itself without hesitation.

CATEGORY: comfort
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.comfort.glow.b_to_a.3.safe-01
TEXT: You may feel strongly settled around this person, down to your breath and posture. The ease can be so complete that time seems to slow.

END
```

## Communication

```text
BEGIN NARRATIVES REQUEST

CATEGORY: communication
BAND: Cool
PERSPECTIVE: shared
SLOT: 1
ID: nar.communication.cool.shared.1.voice-01
TEXT: A feeling may be easier to sense than to name when you are together. There can be little pull between you to find the words for it.

CATEGORY: communication
BAND: Cool
PERSPECTIVE: shared
SLOT: 2
ID: nar.communication.cool.shared.2.voice-01
TEXT: A thought may be quite clear to either of you without stirring much urge to say it aloud. Finding a phrase for it might hold little interest.

CATEGORY: communication
BAND: Cool
PERSPECTIVE: shared
SLOT: 3
ID: nar.communication.cool.shared.3.voice-01
TEXT: There may be little pull between you to tell the story behind a feeling. The feeling itself can be much easier to sense than the words for it.

CATEGORY: communication
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.communication.cool.a_to_b.1.voice-01
TEXT: With this person, a hunch may stay a hunch rather than becoming a sentence. More of your thinking may stay inside, where it can feel private.

CATEGORY: communication
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.communication.cool.a_to_b.2.voice-01
TEXT: Around this person, you may feel little urge to talk through what is on your mind. Ideas can stay half-formed and unspoken.

CATEGORY: communication
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.communication.cool.a_to_b.3.voice-01
TEXT: With this person, the words for a feeling may not come readily. You can let a thought go by without voicing it.

CATEGORY: communication
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.communication.cool.b_to_a.1.voice-01
TEXT: You may have a hunch you recognize by feel alone. In this person's company, you might feel little need to explain it, even to yourself.

CATEGORY: communication
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.communication.cool.b_to_a.2.voice-01
TEXT: In this person's company, a story you might tell may stay untold. There can be little draw to share what you are thinking.

CATEGORY: communication
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.communication.cool.b_to_a.3.voice-01
TEXT: You may find that around this person your thoughts stay mostly in your own head. Putting them into words may hold little pull.

CATEGORY: communication
BAND: Open
PERSPECTIVE: shared
SLOT: 1
ID: nar.communication.open.shared.1.voice-01
TEXT: Between you, a few words may give a rough idea some shape. A feeling can begin to have a name while the details are still hazy.

CATEGORY: communication
BAND: Open
PERSPECTIVE: shared
SLOT: 2
ID: nar.communication.open.shared.2.voice-01
TEXT: Some ideas may pass easily between you while others stay unspoken. A story can start to come out and settle partway.

CATEGORY: communication
BAND: Open
PERSPECTIVE: shared
SLOT: 3
ID: nar.communication.open.shared.3.voice-01
TEXT: A few words may start to capture what you are sensing together. The outline of a feeling can be easier to name than its finer details.

CATEGORY: communication
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.communication.open.a_to_b.1.voice-01
TEXT: With this person, you may find words with some ease for what you are sensing. Saying something out loud may help you see what you think.

CATEGORY: communication
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.communication.open.a_to_b.2.voice-01
TEXT: Part of a story may come to mind around this person. You might feel a gentle urge to find words for the moment that stands out.

CATEGORY: communication
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.communication.open.a_to_b.3.voice-01
TEXT: The words for a feeling may come to you in pieces around this person. You might sense the beginning of a sentence before you know how to finish it.

CATEGORY: communication
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.communication.open.b_to_a.1.voice-01
TEXT: In this person's company, you may feel a gentle urge to describe a hunch. Part of it can come into focus as you search for a phrase that fits.

CATEGORY: communication
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.communication.open.b_to_a.2.voice-01
TEXT: In this person's company, you may now and then put a hunch into words. Talking can help a loose idea take on some outline.

CATEGORY: communication
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.communication.open.b_to_a.3.voice-01
TEXT: You may sense the first few words of what you want to tell this person. The rest of the thought can feel a little harder to name.

CATEGORY: communication
BAND: Warm
PERSPECTIVE: shared
SLOT: 1
ID: nar.communication.warm.shared.1.voice-01
TEXT: Between you, words may come easily, and ideas can take shape as you exchange them. It can be hard to leave a thought unfinished once it starts between you.

CATEGORY: communication
BAND: Warm
PERSPECTIVE: shared
SLOT: 2
ID: nar.communication.warm.shared.2.voice-01
TEXT: Stories, hunches and feelings may pass back and forth between you often. A single remark can lead to another until a whole idea is out in the open.

CATEGORY: communication
BAND: Warm
PERSPECTIVE: shared
SLOT: 3
ID: nar.communication.warm.shared.3.voice-01
TEXT: The words for an idea may come readily as you turn it over together. Even a short phrase can often bring the next part of a thought into focus.

CATEGORY: communication
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.communication.warm.a_to_b.1.voice-01
TEXT: A hunch can find words quite readily when you are with this person. You may feel drawn to say it aloud while you are still working out exactly what you mean.

CATEGORY: communication
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.communication.warm.a_to_b.2.voice-01
TEXT: A story may often come to mind around this person with the words already taking shape. You might feel drawn to tell it while the details are still coming into focus.

CATEGORY: communication
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.communication.warm.a_to_b.3.voice-01
TEXT: With this person, feelings may often find their way into words. Saying them can feel like a natural part of being together.

CATEGORY: communication
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.communication.warm.b_to_a.1.voice-01
TEXT: You may notice how easily a phrase comes to mind around this person. There can be a distinct pull to try it aloud, just to hear how it sounds.

CATEGORY: communication
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.communication.warm.b_to_a.2.voice-01
TEXT: You may often want to put an idea into words while it is still taking shape. In this person's company, even the opening phrase can come to mind quite readily.

CATEGORY: communication
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.communication.warm.b_to_a.3.voice-01
TEXT: You may often feel moved to share what you are sensing around this person. A feeling can become a sentence almost as soon as you notice it.

CATEGORY: communication
BAND: Glow
PERSPECTIVE: shared
SLOT: 1
ID: nar.communication.glow.shared.1.voice-01
TEXT: The pull to put things into words can be strong between you. One thought can bring up a whole string of others, all clamoring for words.

CATEGORY: communication
BAND: Glow
PERSPECTIVE: shared
SLOT: 2
ID: nar.communication.glow.shared.2.voice-01
TEXT: The urge to put a thought into words may feel unusually strong between you. Even as one idea takes shape, another can press to be expressed.

CATEGORY: communication
BAND: Glow
PERSPECTIVE: shared
SLOT: 3
ID: nar.communication.glow.shared.3.voice-01
TEXT: Even a passing hunch may feel almost impossible to leave unnamed between you. The pull to put it into words and pass it back and forth can be intense.

CATEGORY: communication
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.communication.glow.a_to_b.1.voice-01
TEXT: With this person, you may feel a strong pull to put what you sense into words. Thoughts can sharpen in the saying, and even a rough idea may feel urgent to express.

CATEGORY: communication
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.communication.glow.a_to_b.2.voice-01
TEXT: You may feel an intense urge to tell this person what you are thinking. The words can seem to crowd in even as you sort out what you mean.

CATEGORY: communication
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.communication.glow.a_to_b.3.voice-01
TEXT: With this person, almost everything you notice may seem worth voicing. The flow of words can feel exciting and, at times, hard to rein in.

CATEGORY: communication
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.communication.glow.b_to_a.1.voice-01
TEXT: Around this person, words for half-formed thoughts may come close to the surface. The urge to give a hunch words while it is still taking shape can be intense.

CATEGORY: communication
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.communication.glow.b_to_a.2.voice-01
TEXT: In this person's company, your thoughts may press to be spoken. Ideas can come out in a rush, sharpening as you say them.

CATEGORY: communication
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.communication.glow.b_to_a.3.voice-01
TEXT: You may feel a powerful pull to share each feeling and hunch around this person. Talking can feel urgent and absorbing.

END
```

## Consistency

```text
BEGIN NARRATIVES REQUEST

CATEGORY: consistency
BAND: Cool
PERSPECTIVE: shared
SLOT: 1
ID: nar.consistency.cool.shared.1.rhythm-01
TEXT: Time together may have a loose rhythm. Even when something feels right in the moment, there may be little pull to repeat it the same way next time.

CATEGORY: consistency
BAND: Cool
PERSPECTIVE: shared
SLOT: 2
ID: nar.consistency.cool.shared.2.rhythm-01
TEXT: A regular pattern may barely register between you. Each new stretch of time together can feel quite independent of the last.

CATEGORY: consistency
BAND: Cool
PERSPECTIVE: shared
SLOT: 3
ID: nar.consistency.cool.shared.3.rhythm-01
TEXT: Between you, the pull to see things through in a set rhythm may be light. Each day together can take its own shape.

CATEGORY: consistency
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.consistency.cool.a_to_b.1.rhythm-01
TEXT: With this person, your usual routines may loosen. Finishing what you started can feel unhurried and open.

CATEGORY: consistency
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.consistency.cool.a_to_b.2.rhythm-01
TEXT: Around this person, you may feel little pull toward a fixed rhythm. Days together can be shaped as they come.

CATEGORY: consistency
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.consistency.cool.a_to_b.3.rhythm-01
TEXT: The idea of repeating a task at a set time may hold little appeal around this person. Even an unfinished detail can feel easy to leave for another moment.

CATEGORY: consistency
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.consistency.cool.b_to_a.1.rhythm-01
TEXT: In this person's company, your habits may loosen and vary. Sticking to a pattern can feel beside the point.

CATEGORY: consistency
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.consistency.cool.b_to_a.2.rhythm-01
TEXT: You may feel little attachment to doing things in a set order around this person. A break in the sequence might barely register.

CATEGORY: consistency
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.consistency.cool.b_to_a.3.rhythm-01
TEXT: Around this person, the urge to keep a regular rhythm may stay faint. Carrying something through to its end can feel unpressured.

CATEGORY: consistency
BAND: Open
PERSPECTIVE: shared
SLOT: 1
ID: nar.consistency.open.shared.1.rhythm-01
TEXT: A bit of a rhythm may take shape between you. There can be some pull to pick up where you left off, even if the timing still feels loose.

CATEGORY: consistency
BAND: Open
PERSPECTIVE: shared
SLOT: 2
ID: nar.consistency.open.shared.2.rhythm-01
TEXT: You may sense the beginnings of a routine in some parts of your time together. A change in the pattern can still feel easy to imagine.

CATEGORY: consistency
BAND: Open
PERSPECTIVE: shared
SLOT: 3
ID: nar.consistency.open.shared.3.rhythm-01
TEXT: A pause in something you begin together may leave a gentle sense of unfinished business. The pull to come back to it can be there without setting the pace.

CATEGORY: consistency
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.consistency.open.a_to_b.1.rhythm-01
TEXT: An unfinished task may draw your attention again when you are with this person. Just picturing the next step can bring a little of the rhythm back.

CATEGORY: consistency
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.consistency.open.a_to_b.2.rhythm-01
TEXT: Around this person, a routine may start to form and hold for a time. Seeing something through can feel within reach without being pressing.

CATEGORY: consistency
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.consistency.open.a_to_b.3.rhythm-01
TEXT: With this person, you might give attention to the details of a task now and then. Keeping at it can come easily on some days.

CATEGORY: consistency
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.consistency.open.b_to_a.1.rhythm-01
TEXT: Around this person, an unfinished detail may come back to mind. You might feel a gentle tug to take another look, then a little of the old rhythm returning.

CATEGORY: consistency
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.consistency.open.b_to_a.2.rhythm-01
TEXT: You may find that a few regular patterns settle in around this person. They can sit lightly alongside days that vary.

CATEGORY: consistency
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.consistency.open.b_to_a.3.rhythm-01
TEXT: Around this person, practicing something or checking its details may hold some appeal. The pull is present without being strong.

CATEGORY: consistency
BAND: Warm
PERSPECTIVE: shared
SLOT: 1
ID: nar.consistency.warm.shared.1.rhythm-01
TEXT: A familiar rhythm may come readily to the two of you. Even after a break, the next step can often feel like a natural continuation of the last.

CATEGORY: consistency
BAND: Warm
PERSPECTIVE: shared
SLOT: 2
ID: nar.consistency.warm.shared.2.rhythm-01
TEXT: Coming back to a shared routine may often feel easy. Even a small unfinished detail can leave a clear pull to follow it through.

CATEGORY: consistency
BAND: Warm
PERSPECTIVE: shared
SLOT: 3
ID: nar.consistency.warm.shared.3.rhythm-01
TEXT: A steady, repeatable pattern may run through your time together. Attention to detail and finishing touches can come up again and again.

CATEGORY: consistency
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.consistency.warm.a_to_b.1.rhythm-01
TEXT: With this person, you may often feel drawn to keep a regular rhythm. Bringing a task to completion can feel like the natural next step.

CATEGORY: consistency
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.consistency.warm.a_to_b.2.rhythm-01
TEXT: You may often feel the pull of a familiar routine around this person. The rhythm of doing something again can feel as inviting as starting it.

CATEGORY: consistency
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.consistency.warm.a_to_b.3.rhythm-01
TEXT: With this person, attention to detail may come readily. Refining something until it feels complete can be a recurring pull.

CATEGORY: consistency
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.consistency.warm.b_to_a.1.rhythm-01
TEXT: In this person's company, you may often find a steady routine easy to keep. Following through on a plan can feel expected and ordinary.

CATEGORY: consistency
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.consistency.warm.b_to_a.2.rhythm-01
TEXT: You may notice a frequent pull to see things to their end around this person. Loose threads can seem to ask to be tied off.

CATEGORY: consistency
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.consistency.warm.b_to_a.3.rhythm-01
TEXT: Around this person, practice and repetition may feel inviting. Going over something again until it feels finished can recur often.

CATEGORY: consistency
BAND: Glow
PERSPECTIVE: shared
SLOT: 1
ID: nar.consistency.glow.shared.1.rhythm-01
TEXT: A strong rhythm may take hold between you. Even a short pause can leave a powerful sense that something is unfinished and still calling you back.

CATEGORY: consistency
BAND: Glow
PERSPECTIVE: shared
SLOT: 2
ID: nar.consistency.glow.shared.2.rhythm-01
TEXT: Commitment to a shared pattern may be pronounced and hard to miss. Routines can feel solid, and stepping out of them can feel jarring.

CATEGORY: consistency
BAND: Glow
PERSPECTIVE: shared
SLOT: 3
ID: nar.consistency.glow.shared.3.rhythm-01
TEXT: Seeing things through may be a strong current in your time together. Detail, correction and completion can absorb you both.

CATEGORY: consistency
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.consistency.glow.a_to_b.1.rhythm-01
TEXT: With this person, you may feel a powerful pull to keep a steady rhythm. Leaving something unfinished can feel uncomfortable.

CATEGORY: consistency
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.consistency.glow.a_to_b.2.rhythm-01
TEXT: A routine can feel unusually compelling around this person. You may feel its pull most sharply when you picture breaking the pattern.

CATEGORY: consistency
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.consistency.glow.a_to_b.3.rhythm-01
TEXT: With this person, your attention to detail may sharpen intensely. Working something through to the end can feel absorbing and hard to set aside.

CATEGORY: consistency
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.consistency.glow.b_to_a.1.rhythm-01
TEXT: In this person's company, the urge to complete each cycle may be strong. A plan can feel incomplete until every step is done.

CATEGORY: consistency
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.consistency.glow.b_to_a.2.rhythm-01
TEXT: You may feel strongly drawn to steady repetition around this person. The rhythm of a shared routine can feel grounding, and at times confining.

CATEGORY: consistency
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.consistency.glow.b_to_a.3.rhythm-01
TEXT: Around this person, follow-through may feel pronounced and insistent. Small corrections can seem to call for attention until the work feels complete.

END
```

## Creativity

```text
BEGIN NARRATIVES REQUEST

CATEGORY: creativity
BAND: Cool
PERSPECTIVE: shared
SLOT: 1
ID: nar.creativity.cool.shared.1.make-01
TEXT: Between you, the creative stir may be light and quiet. Time together can pass without much urge to make or express anything.

CATEGORY: creativity
BAND: Cool
PERSPECTIVE: shared
SLOT: 2
ID: nar.creativity.cool.shared.2.make-01
TEXT: When you're together, either of you might imagine a new ending to a story. The urge to tell it that way can be faint.

CATEGORY: creativity
BAND: Cool
PERSPECTIVE: shared
SLOT: 3
ID: nar.creativity.cool.shared.3.make-01
TEXT: There may be little creative stirring between you. Ideas you each have can stay in the drawer.

CATEGORY: creativity
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.creativity.cool.a_to_b.1.make-01
TEXT: With this person, your inventive side may stay quiet. You might feel little pull to make something or show a talent.

CATEGORY: creativity
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.creativity.cool.a_to_b.2.make-01
TEXT: Around this person, original ideas may arrive at an easy, unhurried pace. Self-expression can stay low-key and close to your usual.

CATEGORY: creativity
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.creativity.cool.a_to_b.3.make-01
TEXT: With this person, the urge to create may stay in the background. A new idea can pass through without asking to be acted on.

CATEGORY: creativity
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.creativity.cool.b_to_a.1.make-01
TEXT: In this person's company, your creative impulses may stay muted. Making or expressing something can hold little draw.

CATEGORY: creativity
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.creativity.cool.b_to_a.2.make-01
TEXT: You may find that imaginative ideas come slowly around this person. There can be little push to share a talent or a fresh take.

CATEGORY: creativity
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.creativity.cool.b_to_a.3.make-01
TEXT: Around this person, inspiration may stay low. Your expressive side can rest without being called on.

CATEGORY: creativity
BAND: Open
PERSPECTIVE: shared
SLOT: 1
ID: nar.creativity.open.shared.1.make-01
TEXT: Now and then, a fresh idea may spark between you. Self-expression can come forward in small ways.

CATEGORY: creativity
BAND: Open
PERSPECTIVE: shared
SLOT: 2
ID: nar.creativity.open.shared.2.make-01
TEXT: Between you, creativity may stir in moderate measure. An idea here and a playful flourish there can come out of your time together.

CATEGORY: creativity
BAND: Open
PERSPECTIVE: shared
SLOT: 3
ID: nar.creativity.open.shared.3.make-01
TEXT: A little inventiveness may show up when you are together. Making something or trying a new way of expressing yourselves can appeal now and then.

CATEGORY: creativity
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.creativity.open.a_to_b.1.make-01
TEXT: With this person, you may feel a mild urge to make or express something. An original thought can come to you and find a small outlet.

CATEGORY: creativity
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.creativity.open.a_to_b.2.make-01
TEXT: You may begin to picture a different way of making something around this person. Giving it your own twist can have a little appeal.

CATEGORY: creativity
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.creativity.open.a_to_b.3.make-01
TEXT: With this person, a creative impulse may arrive now and then. It can be enough to start a sketch, a tune or a small project.

CATEGORY: creativity
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.creativity.open.b_to_a.1.make-01
TEXT: In this person's company, an inventive idea may occur to you from time to time. Expressing it can feel easy enough.

CATEGORY: creativity
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.creativity.open.b_to_a.2.make-01
TEXT: You may notice a moderate spark of imagination around this person. A talent you have can feel worth showing a little.

CATEGORY: creativity
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.creativity.open.b_to_a.3.make-01
TEXT: Around this person, fresh ideas may trickle in. Some of them can find their way into something you make.

CATEGORY: creativity
BAND: Warm
PERSPECTIVE: shared
SLOT: 1
ID: nar.creativity.warm.shared.1.make-01
TEXT: Between you, new ideas may come often and build on each other. Making, imagining and expressing yourselves can feel lively and frequent.

CATEGORY: creativity
BAND: Warm
PERSPECTIVE: shared
SLOT: 2
ID: nar.creativity.warm.shared.2.make-01
TEXT: Creative liveliness may run readily when you are together. Original takes on ordinary things can keep turning up.

CATEGORY: creativity
BAND: Warm
PERSPECTIVE: shared
SLOT: 3
ID: nar.creativity.warm.shared.3.make-01
TEXT: Time together may often stir self-expression in both of you. A playful or inventive streak can show up again and again.

CATEGORY: creativity
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.creativity.warm.a_to_b.1.make-01
TEXT: With this person, ideas may come to you often and with some flair. You might feel drawn to start making something on the spot.

CATEGORY: creativity
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.creativity.warm.a_to_b.2.make-01
TEXT: Around this person, your expressive side may come forward readily. Showing a talent or trying an inventive approach can feel natural.

CATEGORY: creativity
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.creativity.warm.a_to_b.3.make-01
TEXT: With this person, inspiration may arrive frequently. A small idea can turn into something you want to create.

CATEGORY: creativity
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.creativity.warm.b_to_a.1.make-01
TEXT: In this person's company, you may often feel inventive and expressive. Fresh ideas can keep arriving, each with its own pull.

CATEGORY: creativity
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.creativity.warm.b_to_a.2.make-01
TEXT: You may often find your imagination especially active around this person. A creative project can come to mind and feel worth beginning.

CATEGORY: creativity
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.creativity.warm.b_to_a.3.make-01
TEXT: Around this person, your talents may feel close to the surface. Expressing yourself in a new way can come readily.

CATEGORY: creativity
BAND: Glow
PERSPECTIVE: shared
SLOT: 1
ID: nar.creativity.glow.shared.1.make-01
TEXT: Between you, creativity may surge with striking intensity. New ideas and bold self-expression can pour out faster than either of you can capture them.

CATEGORY: creativity
BAND: Glow
PERSPECTIVE: shared
SLOT: 2
ID: nar.creativity.glow.shared.2.make-01
TEXT: Time together may unleash a pronounced burst of inventiveness. Original ideas can feel vivid, urgent and hard to hold back.

CATEGORY: creativity
BAND: Glow
PERSPECTIVE: shared
SLOT: 3
ID: nar.creativity.glow.shared.3.make-01
TEXT: Self-expression may run at full strength between you. Making, imagining and showing what you can do can feel exhilarating, and at times overwhelming.

CATEGORY: creativity
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.creativity.glow.a_to_b.1.make-01
TEXT: With this person, ideas may come in a vivid rush. The urge to create or express something can feel powerful.

CATEGORY: creativity
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.creativity.glow.a_to_b.2.make-01
TEXT: Several versions of an idea may come to mind at once around this person. You might feel a powerful urge to give each of them a form of its own.

CATEGORY: creativity
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.creativity.glow.a_to_b.3.make-01
TEXT: With this person, original thoughts may flood in. Holding back from expressing them can feel hard.

CATEGORY: creativity
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.creativity.glow.b_to_a.1.make-01
TEXT: In this person's company, inspiration may strike intensely and often. A new idea can grab you and refuse to let go.

CATEGORY: creativity
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.creativity.glow.b_to_a.2.make-01
TEXT: You may feel a powerful creative stir around this person. Expressing yourself can feel urgent and absorbing.

CATEGORY: creativity
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.creativity.glow.b_to_a.3.make-01
TEXT: Around this person, your imagination may race. Bold ideas can arrive in quick succession, each demanding attention.

END
```

## Drive

```text
BEGIN NARRATIVES REQUEST

CATEGORY: drive
BAND: Cool
PERSPECTIVE: shared
SLOT: 1
ID: nar.drive.cool.shared.1.move-01
TEXT: Between you, the push toward goals may stay light. Time together can feel unhurried by ambition.

CATEGORY: drive
BAND: Cool
PERSPECTIVE: shared
SLOT: 2
ID: nar.drive.cool.shared.2.move-01
TEXT: A goal may be clear to both of you without creating much pressure to pursue it. The thought of making progress can stay in the background.

CATEGORY: drive
BAND: Cool
PERSPECTIVE: shared
SLOT: 3
ID: nar.drive.cool.shared.3.move-01
TEXT: Ambition may sit quietly in the background when you are together. Getting things done can feel unforced.

CATEGORY: drive
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.drive.cool.a_to_b.1.move-01
TEXT: With this person, the urge to chase a goal may stay mild. You might feel content to let a task sit for now.

CATEGORY: drive
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.drive.cool.a_to_b.2.move-01
TEXT: Around this person, your ambition may ease off. Focus on getting things done can stay loose.

CATEGORY: drive
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.drive.cool.a_to_b.3.move-01
TEXT: With this person, pressure to achieve may feel slight. Goals can stay in view without pulling at you.

CATEGORY: drive
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.drive.cool.b_to_a.1.move-01
TEXT: In this person's company, your drive toward goals may soften. There can be little pull to push forward.

CATEGORY: drive
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.drive.cool.b_to_a.2.move-01
TEXT: You may notice little pressure to perform around this person. A goal can wait until you feel like it.

CATEGORY: drive
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.drive.cool.b_to_a.3.move-01
TEXT: Around this person, focused effort may feel low-key. Striving can take a back seat.

CATEGORY: drive
BAND: Open
PERSPECTIVE: shared
SLOT: 1
ID: nar.drive.open.shared.1.move-01
TEXT: A goal may draw some of your attention when you are together. You can feel a little push to make headway without the task taking over.

CATEGORY: drive
BAND: Open
PERSPECTIVE: shared
SLOT: 2
ID: nar.drive.open.shared.2.move-01
TEXT: A measure of ambition may run between you. Getting something done can feel satisfying without becoming the focus.

CATEGORY: drive
BAND: Open
PERSPECTIVE: shared
SLOT: 3
ID: nar.drive.open.shared.3.move-01
TEXT: There may be a mild sense of momentum toward shared aims. Effort can gather when a task calls for it.

CATEGORY: drive
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.drive.open.a_to_b.1.move-01
TEXT: With this person, you may feel a modest push to get things done. Your focus can sharpen when a goal is in sight.

CATEGORY: drive
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.drive.open.a_to_b.2.move-01
TEXT: A goal you have in mind may begin to pull at your attention around this person. You might feel a modest urge to work out how to get closer to it.

CATEGORY: drive
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.drive.open.a_to_b.3.move-01
TEXT: With this person, a task may hold your focus for a while. The pressure to finish can be present but light.

CATEGORY: drive
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.drive.open.b_to_a.1.move-01
TEXT: You might notice your focus sharpening a little around this person. A goal that was in the back of your mind may begin to feel worth some effort.

CATEGORY: drive
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.drive.open.b_to_a.2.move-01
TEXT: You may find a goal easier to commit to around this person. The urge to work toward it can be real without being pressing.

CATEGORY: drive
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.drive.open.b_to_a.3.move-01
TEXT: A particular aim may hold your attention for a while around this person. You might feel a little push to put your effort there.

CATEGORY: drive
BAND: Warm
PERSPECTIVE: shared
SLOT: 1
ID: nar.drive.warm.shared.1.move-01
TEXT: A goal can bring a noticeable push to make progress when you are together. You may often feel your attention turning to where your effort would count most.

CATEGORY: drive
BAND: Warm
PERSPECTIVE: shared
SLOT: 2
ID: nar.drive.warm.shared.2.move-01
TEXT: The urge to make progress may come up often between you. Even a small opportunity to improve something can draw a noticeable amount of focus.

CATEGORY: drive
BAND: Warm
PERSPECTIVE: shared
SLOT: 3
ID: nar.drive.warm.shared.3.move-01
TEXT: Focus and determination may show up often when you are together. Finishing what you set out to do can feel within reach.

CATEGORY: drive
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.drive.warm.a_to_b.1.move-01
TEXT: With this person, you may often feel motivated to make progress. Your attention can settle readily on what you want to achieve.

CATEGORY: drive
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.drive.warm.a_to_b.2.move-01
TEXT: You may often feel a push to act on a goal around this person. One way to move it forward can stand out sharply in your mind.

CATEGORY: drive
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.drive.warm.a_to_b.3.move-01
TEXT: With this person, pressure to improve and finish may be a frequent companion. It can feel energizing on some days and demanding on others.

CATEGORY: drive
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.drive.warm.b_to_a.1.move-01
TEXT: In this person's company, your drive toward a goal may often switch on. Effort can feel purposeful and easy to sustain.

CATEGORY: drive
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.drive.warm.b_to_a.2.move-01
TEXT: You may notice a recurring push to get things done around this person. Ambition can feel close at hand.

CATEGORY: drive
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.drive.warm.b_to_a.3.move-01
TEXT: Around this person, focus may come readily and stay. Working toward an aim can feel like a regular part of your time together.

CATEGORY: drive
BAND: Glow
PERSPECTIVE: shared
SLOT: 1
ID: nar.drive.glow.shared.1.move-01
TEXT: Between you, the push toward goals can run strong and hard to miss. A shared aim may pull both of you forward with real force. Focus can sharpen quickly when the two of you are together.

CATEGORY: drive
BAND: Glow
PERSPECTIVE: shared
SLOT: 2
ID: nar.drive.glow.shared.2.move-01
TEXT: Even the thought of a goal can bring a powerful push to get started when you are together. The pressure to make headway may feel hard to ignore.

CATEGORY: drive
BAND: Glow
PERSPECTIVE: shared
SLOT: 3
ID: nar.drive.glow.shared.3.move-01
TEXT: Together you may feel a strong pull to get things moving and to see them through. The pressure to finish can feel vivid instead of faint.

CATEGORY: drive
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.drive.glow.a_to_b.1.move-01
TEXT: With this person, you may notice your own push toward goals running hot. Your attention can lock onto what you want to get done.

CATEGORY: drive
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.drive.glow.a_to_b.2.move-01
TEXT: Around this person, you may feel a strong urge to start and to keep going. The wish to finish what you begin can feel sharp.

CATEGORY: drive
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.drive.glow.a_to_b.3.move-01
TEXT: With this person, your focus may tighten fast and stay tight. Getting things done can feel urgent in a way you clearly notice.

CATEGORY: drive
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.drive.glow.b_to_a.1.move-01
TEXT: With this person, you may feel your drive toward a goal grow strong. Effort can come with a clear sense of pressure to get somewhere.

CATEGORY: drive
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.drive.glow.b_to_a.2.move-01
TEXT: Around this person, the urge to act on what you want may feel pronounced. You can find your focus narrowing quickly onto the next step.

CATEGORY: drive
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.drive.glow.b_to_a.3.move-01
TEXT: With this person, the pull toward a goal can feel hard to ignore. Your wish to push a task to its end may rise quickly.

END
```

## Expansion

```text
BEGIN NARRATIVES REQUEST

CATEGORY: expansion
BAND: Cool
PERSPECTIVE: shared
SLOT: 1
ID: nar.expansion.cool.shared.1.wide-01
TEXT: The pull to explore something new together may be slight. A familiar subject can feel interesting just as it is, with little urge to look for another angle.

CATEGORY: expansion
BAND: Cool
PERSPECTIVE: shared
SLOT: 2
ID: nar.expansion.cool.shared.2.wide-01
TEXT: Between you, what you already know may feel like enough. Plans can follow known paths with little pull toward the untried.

CATEGORY: expansion
BAND: Cool
PERSPECTIVE: shared
SLOT: 3
ID: nar.expansion.cool.shared.3.wide-01
TEXT: Curiosity between you may stay mild. A change of routine can feel unnecessary instead of inviting.

CATEGORY: expansion
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.expansion.cool.a_to_b.1.wide-01
TEXT: With this person, unfamiliar possibilities may stay at the edge of your attention. The known can feel like plenty for now.

CATEGORY: expansion
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.expansion.cool.a_to_b.2.wide-01
TEXT: Around this person, the urge to try something new may stay quiet. Your usual habits can feel like plenty.

CATEGORY: expansion
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.expansion.cool.a_to_b.3.wide-01
TEXT: With this person, an unfamiliar topic may hold your attention only briefly. You may feel little pull to dig further.

CATEGORY: expansion
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.expansion.cool.b_to_a.1.wide-01
TEXT: Around this person, a new idea may pass through your mind without catching hold. The unfamiliar may exert only a slight pull on your attention.

CATEGORY: expansion
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.expansion.cool.b_to_a.2.wide-01
TEXT: In this person's company, new experiences may hold little draw. You can be content with what you already know.

CATEGORY: expansion
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.expansion.cool.b_to_a.3.wide-01
TEXT: You may notice that curiosity stays low around this person. Questions about what else is out there can pass without taking root.

CATEGORY: expansion
BAND: Open
PERSPECTIVE: shared
SLOT: 1
ID: nar.expansion.open.shared.1.wide-01
TEXT: A familiar subject may spark a little curiosity between you. Even a small shift in the question can bring another possibility into view.

CATEGORY: expansion
BAND: Open
PERSPECTIVE: shared
SLOT: 2
ID: nar.expansion.open.shared.2.wide-01
TEXT: Now and then, something new may tempt the two of you. An unfamiliar place or idea can hold your interest for a while.

CATEGORY: expansion
BAND: Open
PERSPECTIVE: shared
SLOT: 3
ID: nar.expansion.open.shared.3.wide-01
TEXT: Curiosity may stir between you in moderate doses. A small change to how you usually do things can feel worth a look.

CATEGORY: expansion
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.expansion.open.a_to_b.1.wide-01
TEXT: You may find yourself looking twice at an idea you thought you knew. In this person's company, a different way of understanding it can begin to interest you.

CATEGORY: expansion
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.expansion.open.a_to_b.2.wide-01
TEXT: A small change of scene might appeal to you around this person. You may find yourself wondering what it would be like to take a different route.

CATEGORY: expansion
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.expansion.open.a_to_b.3.wide-01
TEXT: With this person, a new question may linger in your mind for a while. You might follow it a little further, out of curiosity.

CATEGORY: expansion
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.expansion.open.b_to_a.1.wide-01
TEXT: Around this person, an unfamiliar question may catch your interest. It can let in a glimpse of something you had not considered.

CATEGORY: expansion
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.expansion.open.b_to_a.2.wide-01
TEXT: In this person's company, you may notice a moderate pull toward the unfamiliar. Trying a new route or a new food can start to appeal.

CATEGORY: expansion
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.expansion.open.b_to_a.3.wide-01
TEXT: You may find your curiosity widening a little around this person. A possibility you had dismissed can seem worth considering.

CATEGORY: expansion
BAND: Warm
PERSPECTIVE: shared
SLOT: 1
ID: nar.expansion.warm.shared.1.wide-01
TEXT: Between you, curiosity may be lively, and possibilities you had not considered can come into view. Being together can unsettle familiar assumptions, which can feel exciting or disorienting.

CATEGORY: expansion
BAND: Warm
PERSPECTIVE: shared
SLOT: 2
ID: nar.expansion.warm.shared.2.wide-01
TEXT: Unfamiliar possibilities may often catch your interest together. The thought of trying something different can feel inviting and a little unsettling at once.

CATEGORY: expansion
BAND: Warm
PERSPECTIVE: shared
SLOT: 3
ID: nar.expansion.warm.shared.3.wide-01
TEXT: Curiosity may run high when you are together. You may find yourselves often turning toward something untried.

CATEGORY: expansion
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.expansion.warm.a_to_b.1.wide-01
TEXT: With this person, you may feel drawn to learn or try something you have not done before. Change can feel within reach, and that pull can unsettle as much as it excites.

CATEGORY: expansion
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.expansion.warm.a_to_b.2.wide-01
TEXT: Around this person, you may often want to explore a place or idea you have not met before. Trying the untried can feel ordinary instead of daring.

CATEGORY: expansion
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.expansion.warm.a_to_b.3.wide-01
TEXT: With this person, your questions may keep opening onto new ones. The pull to learn something unfamiliar can recur often.

CATEGORY: expansion
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.expansion.warm.b_to_a.1.wide-01
TEXT: Around this person, you may notice your questions multiplying and a pull toward something new. It can leave you wondering about something you had felt sure of.

CATEGORY: expansion
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.expansion.warm.b_to_a.2.wide-01
TEXT: You may often feel drawn to find out what an unfamiliar experience would be like. Even a possibility you once gave little thought to can begin to intrigue you.

CATEGORY: expansion
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.expansion.warm.b_to_a.3.wide-01
TEXT: You may often feel your view of something shifting around this person. Each shift can open another thing to wonder about.

CATEGORY: expansion
BAND: Glow
PERSPECTIVE: shared
SLOT: 1
ID: nar.expansion.glow.shared.1.wide-01
TEXT: Being together may stir an intense curiosity about what else is possible. Even the way you see yourselves can come into question. That can feel exciting or unsettling.

CATEGORY: expansion
BAND: Glow
PERSPECTIVE: shared
SLOT: 2
ID: nar.expansion.glow.shared.2.wide-01
TEXT: The pull to explore the unfamiliar may feel almost impossible to ignore between you. Even a question that once seemed settled can open up a startling range of possibilities.

CATEGORY: expansion
BAND: Glow
PERSPECTIVE: shared
SLOT: 3
ID: nar.expansion.glow.shared.3.wide-01
TEXT: Exploring together may feel thrilling and hard to resist. Known ground can lose its hold, which can feel exciting or disorienting.

CATEGORY: expansion
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.expansion.glow.a_to_b.1.wide-01
TEXT: With this person, you may feel a strong pull toward the new and untested. Ideas for what to explore can pile up faster than you can follow them.

CATEGORY: expansion
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.expansion.glow.a_to_b.2.wide-01
TEXT: Around this person, your curiosity may run at full strength. You might feel ready to rethink plans you had considered settled.

CATEGORY: expansion
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.expansion.glow.a_to_b.3.wide-01
TEXT: With this person, the draw of the unknown may be powerful. Questions about how you live can feel urgent and alive.

CATEGORY: expansion
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.expansion.glow.b_to_a.1.wide-01
TEXT: Around this person, you may catch yourself picturing a direction you had never imagined for yourself. The pull toward it can feel intense, and at times unsettling.

CATEGORY: expansion
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.expansion.glow.b_to_a.2.wide-01
TEXT: In this person's company, an intense hunger for new experience may take hold. You may find yourself wanting to change course in ways that surprise you.

CATEGORY: expansion
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.expansion.glow.b_to_a.3.wide-01
TEXT: You may feel strongly pulled toward discovery around this person. Each new idea can spark several others, and keeping up can feel dizzying.

END
```

## Harmony

```text
BEGIN NARRATIVES REQUEST

CATEGORY: harmony
BAND: Cool
PERSPECTIVE: shared
SLOT: 1
ID: nar.harmony.cool.shared.1.sage-01
TEXT: The two of you may each keep your own pace and mood rather than falling into step. Time together may feel like two separate rhythms side by side, which some find freeing and others find hard to read.

CATEGORY: harmony
BAND: Cool
PERSPECTIVE: shared
SLOT: 2
ID: nar.harmony.cool.shared.2.sage-01
TEXT: Your moods and paces may stay quite separate when you spend time together. Either of you can be winding down while the other is still picking up speed.

CATEGORY: harmony
BAND: Cool
PERSPECTIVE: shared
SLOT: 3
ID: nar.harmony.cool.shared.3.sage-01
TEXT: There may be little sense of moving in step between you. What each of you values and how each of you feels can sit side by side without blending.

CATEGORY: harmony
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.harmony.cool.a_to_b.1.sage-01
TEXT: Your own sense of timing may stay distinct around this person. Even when you notice a shift in their pace, you may feel little pull to match it.

CATEGORY: harmony
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.harmony.cool.a_to_b.2.sage-01
TEXT: Around this person, your rhythm may carry on much as it does when you are alone. Their mood can pass near you without changing yours.

CATEGORY: harmony
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.harmony.cool.a_to_b.3.sage-01
TEXT: With this person, you may keep to your own way of pacing things. What stirs their mood can leave your own largely as it was.

CATEGORY: harmony
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.harmony.cool.b_to_a.1.sage-01
TEXT: Around this person, your own pace and mood may stay clear to you, even when theirs is close by. You may notice their timing without any tug to share it.

CATEGORY: harmony
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.harmony.cool.b_to_a.2.sage-01
TEXT: In this person's company, your mood may hold its own course. You can register their pace while staying with yours.

CATEGORY: harmony
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.harmony.cool.b_to_a.3.sage-01
TEXT: You may find that being near this person leaves your rhythm untouched. What lifts their mood may not lift yours in the same moment.

CATEGORY: harmony
BAND: Open
PERSPECTIVE: shared
SLOT: 1
ID: nar.harmony.open.shared.1.sage-01
TEXT: You may fall into step in one way and keep separate rhythms in another. You might share a mood, for instance, while keeping quite different paces.

CATEGORY: harmony
BAND: Open
PERSPECTIVE: shared
SLOT: 2
ID: nar.harmony.open.shared.2.sage-01
TEXT: Now and then the two of you may slip into a shared pace, then drift apart again. Some of what you each care about may line up while the rest stays your own.

CATEGORY: harmony
BAND: Open
PERSPECTIVE: shared
SLOT: 3
ID: nar.harmony.open.shared.3.sage-01
TEXT: Moments of being in step may come and go between you. A shared mood can arrive for a while without lasting the whole time.

CATEGORY: harmony
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.harmony.open.a_to_b.1.sage-01
TEXT: For a moment, you may feel your pace fall in with theirs. You can still sense your own rhythm when the two begin to differ.

CATEGORY: harmony
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.harmony.open.a_to_b.2.sage-01
TEXT: With this person, you may sometimes catch your mood lifting or settling along with theirs. Then your own rhythm can return without much notice.

CATEGORY: harmony
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.harmony.open.a_to_b.3.sage-01
TEXT: You may sense that some of what you value sits close to what they value. The closeness can feel partial, present in places and absent in others.

CATEGORY: harmony
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.harmony.open.b_to_a.1.sage-01
TEXT: You may notice moments when their timing feels close to yours. Even then, you can still sense where your own pace differs.

CATEGORY: harmony
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.harmony.open.b_to_a.2.sage-01
TEXT: Around this person, your pace may line up with theirs for a stretch. It can loosen again just as easily, leaving you with your own rhythm.

CATEGORY: harmony
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.harmony.open.b_to_a.3.sage-01
TEXT: In this person's company, a few of the things you care about may feel shared. Others can stay distinctly yours, and that mix can feel easy to carry.

CATEGORY: harmony
BAND: Warm
PERSPECTIVE: shared
SLOT: 1
ID: nar.harmony.warm.shared.1.sage-01
TEXT: The two of you may fall into step in pace, mood or outlook without having to adjust. That attunement can be noticeable, and it can also make differences between you easy to overlook.

CATEGORY: harmony
BAND: Warm
PERSPECTIVE: shared
SLOT: 2
ID: nar.harmony.warm.shared.2.sage-01
TEXT: Your moods may often rise and settle at much the same time. Even the moment to slow down can feel right to both of you at once.

CATEGORY: harmony
BAND: Warm
PERSPECTIVE: shared
SLOT: 3
ID: nar.harmony.warm.shared.3.sage-01
TEXT: A shared outlook may show up again and again between you. You may find you feel alike about many things without needing to compare notes.

CATEGORY: harmony
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.harmony.warm.a_to_b.1.sage-01
TEXT: With this person, you may find your mood and theirs moving in the same direction without either of you steering it. You may notice how little you need to adjust.

CATEGORY: harmony
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.harmony.warm.a_to_b.2.sage-01
TEXT: Around this person, your pace may settle into theirs on most days. You can feel it in how easily a walk or a meal finds its own shared timing.

CATEGORY: harmony
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.harmony.warm.a_to_b.3.sage-01
TEXT: With this person, you may often find that what you care about and what they care about sit close together. That sense of being in step can recur through ordinary days.

CATEGORY: harmony
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.harmony.warm.b_to_a.1.sage-01
TEXT: You may feel ready to pause just as the pace between you eases. At moments like that, you can sense how closely your timing fits theirs.

CATEGORY: harmony
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.harmony.warm.b_to_a.2.sage-01
TEXT: In this person's company, your mood may often rise and dip in time with theirs. You may notice it in small shifts, like both of you growing quiet at once.

CATEGORY: harmony
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.harmony.warm.b_to_a.3.sage-01
TEXT: You may often sense that this person cares about much of what you care about. Falling into step with them can feel like a recurring, ordinary thing.

CATEGORY: harmony
BAND: Glow
PERSPECTIVE: shared
SLOT: 1
ID: nar.harmony.glow.shared.1.sage-01
TEXT: The two of you may find a strikingly close rhythm together. Even a small change of pace can feel like a turn you take in unison.

CATEGORY: harmony
BAND: Glow
PERSPECTIVE: shared
SLOT: 2
ID: nar.harmony.glow.shared.2.sage-01
TEXT: Between you, rhythm and mood may move so closely together that they are hard to tell apart. Shared silences can feel full, and a change in feeling can pass through you both at once.

CATEGORY: harmony
BAND: Glow
PERSPECTIVE: shared
SLOT: 3
ID: nar.harmony.glow.shared.3.sage-01
TEXT: Your sense of what matters and how fast to go may line up strongly. That pronounced attunement can feel absorbing, and it can make small differences stand out.

CATEGORY: harmony
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.harmony.glow.a_to_b.1.sage-01
TEXT: With this person, you may feel strongly in tune, even in silence. That closeness of rhythm can be absorbing, and at times you may want more room for your own pace.

CATEGORY: harmony
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.harmony.glow.a_to_b.2.sage-01
TEXT: Around this person, you may feel your rhythm locked closely to theirs. It can be striking how quickly your mood takes on the color of the moment between you.

CATEGORY: harmony
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.harmony.glow.a_to_b.3.sage-01
TEXT: With this person, the sense of being in step may be strong and hard to miss. What you value and what they value can feel unusually close.

CATEGORY: harmony
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.harmony.glow.b_to_a.1.sage-01
TEXT: Around this person, a shared mood may seem to settle over you both before you notice it. It can be compelling, and you may want to step back now and then to hear your own rhythm.

CATEGORY: harmony
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.harmony.glow.b_to_a.2.sage-01
TEXT: In this person's company, your timing may fall in with theirs so readily that you hardly register it. Moods can shift for both of you in the same breath.

CATEGORY: harmony
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.harmony.glow.b_to_a.3.sage-01
TEXT: You may feel a pronounced closeness between what you care about and what this person cares about. That attunement can be absorbing, and now and then a lot to hold.

END
```

## Heat

```text
BEGIN NARRATIVES REQUEST

CATEGORY: heat
BAND: Cool
PERSPECTIVE: shared
SLOT: 1
ID: nar.heat.cool.shared.1.spark-01
TEXT: There is likely to be little charge pushing the two of you toward intensity or action. Time together is more likely to feel unhurried than electric.

CATEGORY: heat
BAND: Cool
PERSPECTIVE: shared
SLOT: 2
ID: nar.heat.cool.shared.2.spark-01
TEXT: Things between you may move at an easy, unpressured pace. A plan can sit for a while without anyone feeling the urge to rush it.

CATEGORY: heat
BAND: Cool
PERSPECTIVE: shared
SLOT: 3
ID: nar.heat.cool.shared.3.spark-01
TEXT: Charge between you may stay low and steady. Excitement can come up without turning into restlessness.

CATEGORY: heat
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.heat.cool.a_to_b.1.spark-01
TEXT: With this person, excitement can be present without building into urgency. You may notice little push to speed up, even when something sparks your interest.

CATEGORY: heat
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.heat.cool.a_to_b.2.spark-01
TEXT: You might feel a spark of excitement around this person without much of a rush. Your own pace can still feel unhurried.

CATEGORY: heat
BAND: Cool
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.heat.cool.a_to_b.3.spark-01
TEXT: With this person, a burst of excitement may settle quickly. Your movements can keep to a calm, unforced speed.

CATEGORY: heat
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.heat.cool.b_to_a.1.spark-01
TEXT: Even when you feel a spark of excitement around this person, it may stay gentle. You might feel little urge to hurry.

CATEGORY: heat
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.heat.cool.b_to_a.2.spark-01
TEXT: In this person's company, any spark of excitement may cool before it gathers speed. You can stay at an unhurried pace.

CATEGORY: heat
BAND: Cool
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.heat.cool.b_to_a.3.spark-01
TEXT: You may feel only a light charge around this person. The urge to act on it may stay quiet.

CATEGORY: heat
BAND: Open
PERSPECTIVE: shared
SLOT: 1
ID: nar.heat.open.shared.1.spark-01
TEXT: A little charge may pass between you. Even in a quiet moment, there can be a flicker of excitement, a feeling of being ready to move.

CATEGORY: heat
BAND: Open
PERSPECTIVE: shared
SLOT: 2
ID: nar.heat.open.shared.2.spark-01
TEXT: Some liveliness may run between you, lifting the pace now and then. It tends to come and go without building.

CATEGORY: heat
BAND: Open
PERSPECTIVE: shared
SLOT: 3
ID: nar.heat.open.shared.3.spark-01
TEXT: A little excitement may run between you in a quiet moment. You might feel the pace begin to lift, like the instant before you start moving.

CATEGORY: heat
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.heat.open.a_to_b.1.spark-01
TEXT: You may feel a small rush of readiness around this person. It can feel like leaning forward a little in your seat, eager to get started.

CATEGORY: heat
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.heat.open.a_to_b.2.spark-01
TEXT: With this person, you may feel your pace pick up a notch. A small spark can give you a reason to get going.

CATEGORY: heat
BAND: Open
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.heat.open.a_to_b.3.spark-01
TEXT: Around this person, a mild buzz of charge may come and go. It can quicken you for a moment and then fade.

CATEGORY: heat
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.heat.open.b_to_a.1.spark-01
TEXT: Around this person, you may notice a light pull toward action or excitement. It may lift your pace a little without taking over.

CATEGORY: heat
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.heat.open.b_to_a.2.spark-01
TEXT: In this person's company, you may notice a small surge of momentum. It can nudge you into motion without rushing you.

CATEGORY: heat
BAND: Open
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.heat.open.b_to_a.3.spark-01
TEXT: You may feel a faint crackle of excitement near this person. It can speed you up briefly before your usual pace returns.

CATEGORY: heat
BAND: Warm
PERSPECTIVE: shared
SLOT: 1
ID: nar.heat.warm.shared.1.spark-01
TEXT: The charge between you is likely to be clear and lively. Time together can carry excitement, impatience or a restless edge, energizing on some days and tiring on others.

CATEGORY: heat
BAND: Warm
PERSPECTIVE: shared
SLOT: 2
ID: nar.heat.warm.shared.2.spark-01
TEXT: A noticeable rush of excitement may often build between you. Even a short wait can feel charged, as if the pace inside you has already picked up.

CATEGORY: heat
BAND: Warm
PERSPECTIVE: shared
SLOT: 3
ID: nar.heat.warm.shared.3.spark-01
TEXT: A noticeable charge may run through your time together. Excitement can recur often, and stillness may be harder to find.

CATEGORY: heat
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.heat.warm.a_to_b.1.spark-01
TEXT: With this person, plans can gather speed, and you may notice a restless edge as the sense of momentum builds. Waiting can feel harder than usual.

CATEGORY: heat
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.heat.warm.a_to_b.2.spark-01
TEXT: Around this person, you may feel charged up and quick to act. That restless liveliness can show up often in ordinary moments.

CATEGORY: heat
BAND: Warm
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.heat.warm.a_to_b.3.spark-01
TEXT: With this person, your pace may often speed up without your choosing it. The pull toward motion can be lively and hard to ignore.

CATEGORY: heat
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.heat.warm.b_to_a.1.spark-01
TEXT: Around this person, you may feel stirred up and ready to move. The momentum can be exciting, and it can also make it harder to sit still.

CATEGORY: heat
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.heat.warm.b_to_a.2.spark-01
TEXT: In this person's company, a lively charge may stir in you again and again. You might find yourself moving faster and wanting to get on with things.

CATEGORY: heat
BAND: Warm
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.heat.warm.b_to_a.3.spark-01
TEXT: Excitement may often gather speed in this person's company. You might feel a restless urge to move even when you would like to stay still.

CATEGORY: heat
BAND: Glow
PERSPECTIVE: shared
SLOT: 1
ID: nar.heat.glow.shared.1.spark-01
TEXT: The charge between you is likely to be intense. It can feel exhilarating, urgent or at times like too much, whether or not either of you acts on it.

CATEGORY: heat
BAND: Glow
PERSPECTIVE: shared
SLOT: 2
ID: nar.heat.glow.shared.2.spark-01
TEXT: Between you, movement may surge and change direction fast. The pace can feel exhilarating, and it can also leave little room to pause.

CATEGORY: heat
BAND: Glow
PERSPECTIVE: shared
SLOT: 3
ID: nar.heat.glow.shared.3.spark-01
TEXT: A powerful charge can run between you. Whether it feels like excitement or restlessness, the intensity may be hard to set aside.

CATEGORY: heat
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 1
ID: nar.heat.glow.a_to_b.1.spark-01
TEXT: With this person, you may feel lit up and pushed forward, sometimes all at once. Slowing down may take real effort, and the intensity can be thrilling or draining.

CATEGORY: heat
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 2
ID: nar.heat.glow.a_to_b.2.spark-01
TEXT: Around this person, the charge you feel may be strong and immediate. You might feel swept into motion before you have decided to move.

CATEGORY: heat
BAND: Glow
PERSPECTIVE: a_to_b
SLOT: 3
ID: nar.heat.glow.a_to_b.3.spark-01
TEXT: With this person, excitement may surge through you and keep building. It can feel electric, and at times overwhelming.

CATEGORY: heat
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 1
ID: nar.heat.glow.b_to_a.1.spark-01
TEXT: Around this person, you may feel a strong inner push toward movement and excitement. It can be hard to stay still, and the pace can outrun what you want.

CATEGORY: heat
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 2
ID: nar.heat.glow.b_to_a.2.spark-01
TEXT: In this person's company, you may feel a powerful rush toward action. Holding still can feel hard, and the momentum can carry you along.

CATEGORY: heat
BAND: Glow
PERSPECTIVE: b_to_a
SLOT: 3
ID: nar.heat.glow.b_to_a.3.spark-01
TEXT: You may feel intensely stirred around this person. The charge can feel thrilling, and now and then it can wear you out.

END
```
