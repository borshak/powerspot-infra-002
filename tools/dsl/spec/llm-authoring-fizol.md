# Writing Fizol — guide for LLM authors (addendum)

Fizol is a fork of Posecode 0.4. Read the base guide first —
[`upstream/posecode-0.4/llm-authoring.md`](upstream/posecode-0.4/llm-authoring.md) — for the syntax,
joints, actions and contacts. This addendum lists **what Fizol does differently** and how to work
in the authoring loop. Where it disagrees with the base guide, this addendum wins.

## 1. Document

- Header: `fizol <kind> "<name>"`, then `version 0.2` on the first line beneath it: the language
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
| Ankle, frontal plane | `ankles: invert|evert <deg>` — keeps the feet flat while the legs sway sideways |
| Wider ranges | ankle dorsiflexion 35°, plantarflexion 70°, wrist extension 85° |
| Start poses on the floor | `supine` (back, buttocks, legs), `seated` (buttocks, legs) |
| Start contacts (0.2.1) | `ground-lock:` inside `pose start = ...:` — the start pose's own contacts; without it, the rig pose's |

## 4b. Standing on one leg (kicks, knees)

- **Move the weight first.** The support foot is ~9 cm to the side of the centre of mass. Before the
  other foot leaves the floor, sway the pelvis over the support foot in a step on both feet:
  `hip_left: adduct 6`, `ankle_left: evert 6`, `hip_right: abduct 6`, `ankle_right: invert 6`, both
  feet flat, `balance: dynamic`, about 0.6 s. Then lift the leg with `ground-lock: foot_left`.
- **Put the foot down before the weight comes back**: a "foot down" step on both feet with the sway
  kept, then a step that takes the sway away. On one foot the body cannot decelerate sideways.
- **Square stance for single-leg work.** From a long fighting stance the rear leg cannot reach back
  far enough once the weight is over the front foot (hip extension stops at 20°); turning the pelvis
  and pivoting the support foot is a seam of the rig.
- **A flat rear foot in a split stance**: the shank angle sets the ankle. Front leg `hip flex 25`,
  `knee flex 25`, ankle 0; rear leg `hip extend 15`, `knee flex 5`, `ankle dorsiflex 20`. With a
  mismatch the solver tilts the body to lay both soles flat, and the balance check fails.
- `balance: auto` on several contacts may rearrange the legs: prefer consistent angles and `check`.

## 4a. Props in the hands

```fizol
  prop kb = kettlebell 16kg          # a named instance; the registry gives the default mass and range

  pose start = standing:
    carry: hand_right kb hang        # in the hand from the start (otherwise it starts on the floor)

  step "Rack" 0.4s settle:
    carry: hand_right kb rack        # re-grip: the bell rolls over the back of the hand
    ...
  step "Press" 1s drive:
    lockout: arm_right               # the arm straight up in the world; do not write its angles
  step "Put it down" 1s flow:
    reach: kb floor                  # the arm lowers the bell until it stands on the floor
  step "Let go" 0.5s settle:
    release: kb                      # it stays where it stands
```

- Holds of `kettlebell@1`: `hang` (hangs under the hand: backswing, swing, the start of a clean or a
  snatch, taking it from the floor), `rack` (on the back of the forearm: rack, overhead lockout,
  get-up). `hang` also takes both hands: `carry: hands kb hang` for a two-hand swing; the solver puts
  the hands side by side on the handle.
- A bell swung back between the legs passes between the knees: with the feet narrow it goes through
  a thigh (`prop.body`). Widen the stance (`hips: abduct` with `ankles: evert` as much) and bring the
  hand to the middle (`shoulder_right: adduct` 15–17). Two bells must not overlap (`prop.overlap`).
- `carry` is state: it stays until another `carry` or `release`. A bell is taken from the floor and
  put down only where it stands on the floor: write `reach: kb floor` in that step (or the step
  before `release`), otherwise `prop.float`.
- `lockout` is per step: write it in every step where the arm stays up. The arm's angles outside
  lockout are the last ones you wrote — restate them when the arm comes down.
- The bell's mass moves the centre of mass: a bell held forward needs the body to lean back
  (`balance: dynamic` does it), a bell overhead needs the arm vertical (`lockout`).

## 5. The loop

1. Write the document.
2. Run `fizol-build <file> --out <dir> --styles sheet --json`. The report is described by
   [`schema/report.schema.json`](../schema/report.schema.json): read `code` and `data`, not the message.
3. Fix every error, then the warnings:

| Code | Meaning | Usual fix |
| --- | --- | --- |
| `parse` | syntax or vocabulary error, with the line | follow the message |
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
  version 0.2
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
