# Writing Fizol — guide for LLM authors (addendum)

Fizol is a fork of Posecode 0.4. Read the base guide first —
[`upstream/posecode-0.4/llm-authoring.md`](upstream/posecode-0.4/llm-authoring.md) — for the syntax,
joints, actions and contacts. This addendum lists **what Fizol does differently** and how to work
in the authoring loop. Where it disagrees with the base guide, this addendum wins.

## 1. Document

- Header: `fizol <kind> "<name>"`, then `version 0.3` on the first line beneath it: the language
  version the document is written for. Files: `.fizol`.
- Write every angle as an anatomical action from the neutral standing pose; the solver turns them
  into a figure. Never compensate for drawing by hand: the solver places the body on its contacts.

## 2. Physics is checked

- Every key pose (the end of each `step`) is checked for **static balance**: the centre of mass must
  project inside the support (the contacts on the floor). A falling pose is an **error**.
- `balance: auto` (per step) lets the solver lean the trunk and adjust the ankles with the least
  change until the pose stands. Use it for squats and lunges when you are not sure of the exact lean.
- `balance: off` only for throws, falls and jumps.
- `balance: dynamic` for swings, cleans, snatches, drops: the solver leans the whole body at the
  ankles against the bell (body and bell over the middle of the feet) and checks the **zero moment
  point** over the whole step. A step that is too fast for its change of pose is an error
  (`balance.zmp`). Slow, controlled steps (a press, a get-up) stay on `check`.
- **`pelvis: hinge` keeps the pelvis back**: the solver moves the hips back over the feet and keeps
  the trunk at the angle you wrote. Use `hinge` for every hip-dominant forward bend (deadlift, half
  fold, forward fold, row); do not try to place the hips yourself.
- A squat with an upright trunk falls backwards. Either lean the trunk (`pelvis: hinge 20–40`), bring
  the knees forward (`ankles: dorsiflex 25–35`), or write `balance: auto`.

## 3. Contacts and closed chains

- Ground-lock contacts in Fizol: `feet`, `hands`, `forearms`, `back`, **`knees`, `shins`, `toes`,
  `heels`, `legs`** (calves and heels lying down), **`buttocks`** and their one-side forms
  (`knee_left`, `left knee`, `foot_right`, `leg_left`…). On `toes` (or `heels`) alone the body tilts
  about that line until it balances over it.
- Asymmetric floor work (a get-up) mixes sides freely: `ground-lock: elbow_left, buttocks, foot_right,
  leg_left`. The solver keeps the contacts that two keys share where they are.
- When contacts are on several limbs (hands and knees, hands and feet), the solver keeps them **planted**
  and adjusts the joints you did **not** write in that step: hips, shoulders, elbows, wrists. So in
  closed chains write only the joints that define the movement. Cat-cow writes the spine, chest and
  neck — not the hips: the pelvic tilt follows.
- `reach: hands floor` lays the hands flat on the floor (shoulder, elbow, wrist) without moving the
  body; a hand that reaches the floor carries load.

## 4. Vocabulary added by Fizol

| What | Form |
| --- | --- |
| Start poses | `kneeling` (shins on the floor, feet flat behind), `all-fours` (hands, knees, shins) |
| Scapulae | `scapulae: elevate|depress|protract|retract <deg>` — moves the shoulder, the arm keeps hanging |
| Ankle, frontal plane | `ankles: invert|evert <deg>` — keeps the feet flat while the legs sway sideways. Legs apart (`hips: abduct 10`) need `ankles: invert 10`; a leg drawn in (`adduct`) needs `evert` |
| Wider ranges | ankle dorsiflexion 35°, plantarflexion 70°, wrist extension 85° |
| Start poses on the floor | `supine` (back, buttocks, legs), `seated` (buttocks, legs) |
| Shoulder blades (0.3.2) | `upper_back`: the line of the shoulder blades — a bridge stands on it and the feet; bend the neck (`neck: flex 45`) so the head rests on the floor |
| Front contacts (0.3.1) | `chest`, `belly`, `thighs`, `insteps` (top of the foot) and one-side forms: lying face down |
| Start poses (0.3.1) | `prone` (chest, belly, thighs, shins, insteps), `plank` (hands and toes, arms straight) |
| Start contacts (0.2.1) | `ground-lock:` inside `pose start = ...:` — the start pose's own contacts; without it, the rig pose's |

## 4b. Fighting stance, kicks, standing on one leg (0.3)

- **The pelvis turns over the legs**: `pelvis: twist-left|twist-right <deg>` (up to 45°). Punches and
  elbows turn the pelvis and the trunk together (`pelvis: twist-left 25` + `spine: twist-left 15`);
  planted feet stay where they are, the solver lets each leg follow.
- **Move the weight with `weight:`**, do not hunt for leg angles: `weight: foot_left` with
  `ground-lock: foot_left, toes_right` takes the pelvis over the lead foot and lifts the rear heel.
  Keep `weight: foot_left` on every step on that foot: on one foot the body leans over it at the ankle.
- **A step** (a lunge): sway onto the standing foot, move the other leg through the air on that foot
  (`ground-lock: foot_left`, `weight: foot_left`), land it with `ground-lock: foot_left, toes_right`
  and `weight: foot_left, toes_right` (halfway between them); come back the same way. Example:
  `content/motions/general-fitness-reverse-lunge.fizol`.
- **A wide stance** (warrior II): enter it with a side step; `weight:` on both feet turns the hips so
  the feet lie flat. A knee that bends out over a turned-out foot needs the pelvis half-open towards
  it (`pelvis: twist-left 40`) and the chest turned back (`spine: twist-right 30`): the hip alone
  turns out only 45°. Example: `content/motions/yoga-warrior-2.fizol`.
- **Feet stay put by themselves** (0.3.3): the solver keeps every planted foot and hand where it
  stood, so write the angles of the movement and let it reach. `contact.slide` means the written
  angles cannot keep the contacts (a leg too short for where you put the pelvis): change the angles.
  A step that moves a foot is written as a step (weight over the other foot, the leg through the air);
  never let a foot travel along the floor between two keys — e.g. half-kneeling → standing needs the
  back foot stepped forward (`content/motions/kettlebell-turkish-get-up.fizol`).
- **Balance on few contacts**: when a pose has to stand over its contacts, say so with `weight:`; for a
  rising movement that is balanced only in motion, `balance: dynamic` (the ZMP is checked instead).
- **A pivot is `turn`**: on the support foot the body turns on the ball of that foot (`turn: 60`
  for a rear-leg roundhouse); `turn: 0` turns back.
- **Order of a kick**: weight onto the lead leg (both feet, ~0.8 s) → the kick on one foot → the leg
  back into place *still on the lead foot* → weight back into the stance on both feet → a short hold
  in the stance (`ground-lock: feet`, ~0.6 s) so the loop starts from rest. On one foot the body
  cannot stop sideways or forwards: never take the weight back before the other foot is down.
- **A flat rear foot in a split stance**: front `hip flex 25`, `knee flex 25`, ankle 0; rear
  `hip extend 15`, `knee flex 5`, `ankle dorsiflex 20`. With a mismatch the solver tilts the body.
- Examples: `content/motions/kickboxing-front-kick.fizol`, `kickboxing-roundhouse-kick.fizol`;
  a clinch knee from a square stance: `muay-thai-knee-strike.fizol`.

## 4c. Weapons (0.4)

- **Declare and hold**: `prop baton = stick` (`machete`, `knife`, `karambit`; the name must not be a
  registry alias, so not `bolo`), `carry: hand_right baton forward` (or `reverse`: the blade out of the
  little-finger side) in the `pose start` block.
- **Aim, do not write arm angles**: `aim: baton at up-right 0.5 tip back-up edge up` — the grip from the
  holding shoulder (a way and a share of the arm's length), where the weapon points, where its edge
  looks. Ways are in the figure's stance (its facing, not the trunk's turn), so write the trunk's turn
  (`pelvis: twist-…`, `spine: twist-…`) separately: the arm takes up the difference.
- **A strike is three keys**: the chamber (`flow`, ~0.5 s), the cut (`snap`, ~0.25 s, the weapon in
  front at ~0.85 reach), the follow-through (`settle`); the follow-through flows into the next chamber.
  The same aims serve a stick and a machete; a knife takes a shorter reach (×0.85).
- **What a fist can hold**: the blade comes out of the fist across the forearm, so it cannot point
  straight along a straight arm — thrust from in front of the shoulder (`at forward-right 0.85 tip
  forward`). In reverse grip the same hand path points the blade the other way. `aim.tip`/`aim.reach`
  say a key cannot be held; `aim.path` says the way between two keys cannot be carried smoothly — add
  a key in between. Reference: `content/motions/weapons-*.fizol`.

## 5. The loop

1. Write the document.
2. Run `fizol-build <file> --out <dir> --styles sheet --json`. The report is described by
   [`schema/report.schema.json`](../schema/report.schema.json): read `code` and `data`, not the message.
3. Fix every error, then the warnings:

| Code | Meaning | Usual fix |
| --- | --- | --- |
| `parse` | syntax or vocabulary error, with the line | follow the message |
| `weight.miss` | the legs cannot bring the centre of mass over the `weight:` contacts | a smaller reach, a wider base, or the other leg's angles |
| `weight.contact` | `weight:` names a contact the step does not stand on | add it to `ground-lock` |
| `ir.version` | the parser and the solver speak different Fizol versions | use a matching toolchain; `version` in the document is not the fix |
| `rom.clamp` | an angle was over the joint's range | use a smaller angle |
| `balance.fall` | the figure would fall; direction given | §2: hinge, dorsiflex, `balance: auto` |
| `floor.penetration` | named body points are below the floor | reduce the bend that drives them down |
| `contact.gap` | a declared contact does not reach the floor | change the angles or drop that contact |
| `contact.slide` | planted contacts would move | write fewer joints; let the solver settle them |
| `reach.miss` | the hand (or the held prop) cannot reach the floor in range | bend the trunk more or drop the reach |
| `prop.float` | a prop is taken or put down above the floor | `reach: <prop> floor` in that step |
| `prop.body` | a prop passes through a thigh or a shank in some frame | stance wider, the hand to the middle or out to the side |
| `prop.overlap` | two props pass through each other | move the hands apart |
| `prop.hands-apart` | both hands on one prop cannot come together on the handle | bring the arms forward (`shoulders: flex`) |
| `lockout.miss` | a locked-out arm cannot get vertical | change the trunk; the shoulder has run out of range |
| `balance.zmp` | moving, the figure would tip (zero moment point outside the support) | lengthen the step, centre the poses, widen the stance; `balance: off` only for a jump or a throw |
| `unsupported.*` | a feature the solver does not do yet | rephrase without it |

4. Look at the sheet (`<slug>.sheet.png`): every key pose, the centre of mass (red) and the support
   (blue). Check it against the intent: are the heels down, is the back round or flat as described.
5. Repeat until there are no errors and the sheet matches the intent; then hand it to a person for
   approval.

## 6. Presentation is not the motion

Camera, close-ups and the file format live in `render.yaml` next to the motions, not in the document:
`camera: side|front|oblique`, `focus: head|upper-body|hands|feet` for close-ups (neck rolls, wrist
rotations), `media: svg|apng`. Do not bend the motion to make a picture readable — change the camera.

## 7. Example

```fizol
fizol exercise "Deep squat hold"
  version 0.3
  rig humanoid
  pose start = standing

  step "Lower" 1.6s settle:
    hips: flex 115
    knees: flex 135
    ankles: dorsiflex 30
    shoulders: flex 80
    ground-lock: feet
    balance: auto

  step "Hold, heels down" 2s linear:
    ground-lock: feet
    balance: auto

  step "Rise" 1.4s drive:
    hips: flex 0
    knees: flex 0
    ankles: dorsiflex 0
    shoulders: flex 0
    ground-lock: feet

  repeat 2
```

More: `content/motions/*.fizol` in this repository.
