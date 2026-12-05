# Writing Fizol — guide for LLM authors (addendum)

Fizol is a fork of Posecode 0.4. Read the base guide first —
[`upstream/posecode-0.4/llm-authoring.md`](upstream/posecode-0.4/llm-authoring.md) — for the syntax,
joints, actions and contacts. This addendum lists **what Fizol does differently** and how to work
in the authoring loop. Where it disagrees with the base guide, this addendum wins.

## 1. Document

- Header: `fizol <kind> "<name>"`. Files: `.fizol`.
- Write every angle as an anatomical action from the neutral standing pose; the solver turns them
  into a figure. Never compensate for drawing by hand: the solver places the body on its contacts.

## 2. Physics is checked

- Every key pose (the end of each `step`) is checked for **static balance**: the centre of mass must
  project inside the support (the contacts on the floor). A falling pose is an **error**.
- `balance: auto` (per step) lets the solver lean the trunk and adjust the ankles with the least
  change until the pose stands. Use it for squats and lunges when you are not sure of the exact lean.
- `balance: off` only for throws, falls and jumps. `balance: dynamic` is accepted (checked statically
  for now).
- **`pelvis: hinge` keeps the pelvis back**: the solver moves the hips back over the feet and keeps
  the trunk at the angle you wrote. Use `hinge` for every hip-dominant forward bend (deadlift, half
  fold, forward fold, row); do not try to place the hips yourself.
- A squat with an upright trunk falls backwards. Either lean the trunk (`pelvis: hinge 20–40`), bring
  the knees forward (`ankles: dorsiflex 25–35`), or write `balance: auto`.

## 3. Contacts and closed chains

- Ground-lock contacts in Fizol: `feet`, `hands`, `forearms`, `back`, **`knees`, `shins`** and their
  one-side forms (`knee_left`, `left knee`…).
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

## 5. The loop

1. Write the document.
2. Run `fizol-build <file> --out <dir> --styles sheet --json`. The report is described by
   [`schema/report.schema.json`](../schema/report.schema.json): read `code` and `data`, not the message.
3. Fix every error, then the warnings:

| Code | Meaning | Usual fix |
| --- | --- | --- |
| `parse` | syntax or vocabulary error, with the line | follow the message |
| `rom.clamp` | an angle was over the joint's range | use a smaller angle |
| `balance.fall` | the figure would fall; direction given | §2: hinge, dorsiflex, `balance: auto` |
| `floor.penetration` | named body points are below the floor | reduce the bend that drives them down |
| `contact.gap` | a declared contact does not reach the floor | change the angles or drop that contact |
| `contact.slide` | planted contacts would move | write fewer joints; let the solver settle them |
| `reach.miss` | the hand cannot reach the floor in range | bend the trunk more or drop the reach |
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
