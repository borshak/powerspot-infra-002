"""Frames between solved key poses: eased joint channels, contacts that stay where they were planted.

The output (`frames`) is the solver's contract with the renderers (ADR-0009 D5,
tools/dsl/schema/frames.schema.json): world positions of joints, tips, the head, the centre of mass
and the support, per frame.

Props. Between two keys a prop stays in the hand only if both keys hold it in the same hand; the
hold then turns from one to the other (a clean rolls the bell around the back of the hand). Otherwise
it rests on the floor for the whole segment: where it was put down, or — before it is first taken —
where the hand will take it. So taking and putting down never make it jump.
"""

from __future__ import annotations

import numpy as np

from .contract import FRAMES_VERSION
from .diagnostics import Diagnostics
from scipy.spatial.transform import Rotation, Slerp

from .aim import aim_arm, swing

AIM_PATH_TOL = 25.0  # degrees: a weapon further off its way between two keys is reported (`aim.path`)
AIM_LEAP_TOL = 15.0  # degrees: a weapon turning this much further than its arc in one frame leaps
TRACKED = 0.5  # an arm whose aim costs no more than this in every frame carries the weapon along its way
from .kinematics import Fk, Pose, forward, rot
from . import plant
from .props import Carry, Instance, Placed, held, loads, on_floor, outline
from .rig import Rig
from .solve import Placement, SolvedKey, balance_of, flat_on, place

NEVER_TAKEN_AT = (-0.35, 0.0)  # m (x, z): a prop no hand ever takes stands by the figure's right foot

RETURN_SECONDS = 1.0  # when the last pose differs from the start, the loop eases back to it
DRIFT_TOL = 0.02  # m: a body that ends this far from where it started eases back to it
SPREAD_MIN = 0.03  # m: shared contacts narrower than this do not fix the body's turn


def ease(mode: str, t: float) -> float:
    if mode == "linear":
        return t
    if mode == "settle":  # decelerate into a rest
        return 1 - (1 - t) ** 3
    if mode == "drive":  # accelerate out of a rest
        return t**3
    if mode == "snap":  # arrive quickly, stop sharply
        return 1 - (1 - t) ** 5
    return t * t * (3 - 2 * t)  # flow


def blend(a: Pose, b: Pose, s: float) -> Pose:
    out: Pose = {}
    for bone in set(a) | set(b):
        ea, eb = a.get(bone, np.zeros(3)), b.get(bone, np.zeros(3))
        out[bone] = ea + (eb - ea) * s
    return out


def _drift(end: Placement | None, start: Placement | None, a: SolvedKey, b: SolvedKey) -> float:
    """How far (m) the body at the end of the loop is from where it started, when the poses match."""
    if end is None or start is None or a.key.surfaces != b.key.surfaces:
        return 0.0
    d = float(np.linalg.norm(end.fk.p["pelvis"] - start.fk.p["pelvis"]))
    return d if d > DRIFT_TOL else 0.0


def _differs(a: Pose, b: Pose, tol: float = 1.0) -> bool:
    return any(np.abs(a.get(k, np.zeros(3)) - b.get(k, np.zeros(3))).max() > tol for k in set(a) | set(b))


def frame_record(fk: Fk, surfaces: list[str], label: str, props: list[Placed] = ()) -> dict:
    """`surfaces`: the support (contacts plus limbs that reached the floor); `props`: held and on the floor."""
    rig = fk.rig
    centre, radius = fk.head_centre()
    bal = balance_of(fk, surfaces, loads(rig, list(props)))
    joints = {b: fk.p[b].round(4).tolist() for b in rig.order if b.split("_")[0] not in {"thumb", "index", "middle", "ring", "pinky"}}
    return {
        "label": label,
        "palms": palms(fk),
        "joints": joints,
        "tips": {b: fk.tip(b).round(4).tolist() for b in rig.tips},
        "head": {"centre": centre.round(4).tolist(), "radius": round(radius, 4)},
        "com": bal.com.round(4).tolist(),
        "support": bal.hull.round(4).tolist(),
        "margin": _margin(bal.margin),
        "contacts": list(surfaces),
        "props": [outline(p) for p in props],
    }


def _margin(value: float) -> float | None:
    """Metres, rounded; None when there is no support to measure against (JSON has no infinity)."""
    return round(float(value), 4) if np.isfinite(value) else None


def palms(fk: Fk) -> dict:
    """The hand as a palm with a thumb, in world space: shows wrist flexion and forearm rotation."""
    rig = fk.rig
    hand = rig.raw["hand"]
    h = rig.height
    out = {}
    for side in ("left", "right"):
        R, wrist = fk.R[f"wrist_{side}"], fk.p[f"wrist_{side}"]
        d = R @ np.asarray(hand["restDirection"], dtype=float)
        w = R @ np.asarray(hand["restThumbSide"][side], dtype=float)
        lp, lf, hw, lt = (hand[k] * h for k in ("palmLength", "fingerLength", "halfWidth", "thumbLength"))
        poly = [
            wrist + w * hw * 0.8,
            wrist + d * lp + w * hw,
            wrist + d * (lp + lf) + w * hw * 0.6,
            wrist + d * (lp + lf) - w * hw * 0.6,
            wrist + d * lp - w * hw,
            wrist - w * hw * 0.8,
        ]
        thumb = [wrist + d * lp * 0.3 + w * hw, wrist + d * lp * 0.75 + w * (hw + lt)]
        out[side] = {"poly": [p.round(4).tolist() for p in poly], "thumb": [p.round(4).tolist() for p in thumb]}
    return out


def _segment_carry(a: Carry | None, b: Carry | None, last: bool) -> tuple[Carry | None, Carry | None]:
    """The hold during a segment a → b: (from, to), or (None, None) when the prop rests on the floor."""
    if last:
        return b, None
    if a is not None and b is not None and a.hands == b.hands:
        return a, b
    return None, None


LIFT_CLEAR = 0.05  # m: a limb this high above the floor has left it; below, it is held on its spot
LET_GO = 0.5  # of a segment: from here on a limb leaving the floor is let go of its spot, wholly by the next key


def _points(fk: Fk, surfaces: list[str]) -> np.ndarray:
    return np.vstack([fk.surface(x) for x in surfaces])


def _shared(rig: Rig, a: list[str], b: list[str]) -> list[tuple[str, np.ndarray]]:
    """Contact points two keys have in common, as (bone, rest point): the same surface, or the same
    point of the body in two surfaces (the ball of the foot is in `toes` and in `feet`)."""
    def pts(surfaces):
        return [(rig.surfaces[x].bone, q) for x in surfaces for q in rig.surfaces[x].points]

    theirs = pts(a)
    out = []
    for bone, q in pts(b):
        if any(bone == ob and np.allclose(q, oq) for ob, oq in theirs) and not any(bone == sb and np.allclose(q, sq) for sb, sq in out):
            out.append((bone, q))
    return out


def _pivot_on_the_balls(rig: Rig, a, b, shared: list[tuple[str, np.ndarray]]) -> list[tuple[str, np.ndarray]]:
    """A body that turns (`turn`) on a planted foot turns on the ball of that foot, as a fighter pivots
    into a kick: of the shared contact points, the balls of the feet stay put and the heels swing."""
    if not shared or a.key.turn == b.key.turn:
        return shared
    balls = [(rig.surfaces[s].bone, q) for s in rig.surfaces if s.startswith("toes_") for q in rig.surfaces[s].points]
    on_balls = [(bone, q) for bone, q in shared if any(bone == bb and np.allclose(q, bq) for bb, bq in balls)]
    return on_balls or shared


def _at(fk: Fk, points: list[tuple[str, np.ndarray]]) -> np.ndarray:
    return np.array([fk.point(bone, q) for bone, q in points])


def _yaw_onto(moving: np.ndarray, fixed: np.ndarray) -> float | None:
    """The turn about the vertical (degrees, as `rot('y')`) that lays the floor points `moving` onto
    `fixed` (both (n, 3), same order), or None when they have no extent to turn by."""
    a = moving[:, [0, 2]] - moving[:, [0, 2]].mean(axis=0)
    b = fixed[:, [0, 2]] - fixed[:, [0, 2]].mean(axis=0)
    if np.linalg.norm(a) < SPREAD_MIN:
        return None
    best = None
    for sign in (1.0, -1.0):
        angle = sign * float(np.degrees(np.arctan2(np.sum(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]), np.sum(a * b))))
        turned = (np.c_[a[:, 0], np.zeros(len(a)), a[:, 1]] @ rot("y", angle).T)[:, [0, 2]]
        err = float(np.abs(turned - b).sum())
        if best is None or err < best[0]:
            best = (err, angle)
    return best[1]


def build_frames(rig: Rig, solved: list[SolvedKey], fps: float, diag: Diagnostics, instances: dict[str, Instance] | None = None) -> dict:
    """Two kinds of segment between keys:

    - the same contacts at both ends (a stretch, a squat): every frame is placed on those contacts;
    - the contacts change (lying → on the elbow → kneeling): the body's place in the world is blended
      from one key to the next — placing an in-between pose on either key's contacts would tip it
      over. The contacts both keys share stay where they are (the planted foot of a get-up); the next
      key is turned and moved so they do.
    """
    instances = instances or {}

    # First pass: the body, and for each frame how each prop is held (or that it is on the floor).
    raw: list[tuple[Fk, list[str], str, dict]] = []
    state: dict = {"anchor": np.zeros(2), "surfaces": None, "fk": None, "placement": None, "turn": 0.0}

    def loads_for(holds: dict):
        def frame_loads(fk: Fk) -> list:
            return loads(rig, [held(fk, instances[n], frm, to, s) for n, (frm, to, s) in holds.items() if frm is not None])

        return frame_loads

    def record(placement: Placement, surfaces: list[str], support: list[str], label: str, holds: dict) -> None:
        state["fk"], state["surfaces"], state["placement"] = placement.fk, surfaces, placement
        raw.append((placement.fk, support, label, holds))

    def keep_planted(pose: Pose, placement: Placement, surfaces: list[str], moving: dict | None = None, s_lin: float = 0.0) -> Placement:
        """In a frame between two keys, each limb planted at both stays on the world points it stood on.
        A limb leaving the floor (or landing) stays on its spot while it is still down and follows its own
        path as it clears the floor: a foot lifts off, it does not slide away. A limb whose own path does
        not rise (a palm that gives way to the forearm) is let go of its spot in the second half of the
        segment (`LET_GO`): by the next key it is where that key has it. No limb goes under the floor."""
        targets = dict(state.get("planted") or {})
        if moving:
            free = placement.fk
            for s, (spot, landing) in moving.items():
                pts = free.surface(s)
                if landing:
                    # a foot comes down onto its spot from above: away from it, it clears the floor (an arc
                    # up to LIFT_CLEAR high), over it, it lowers
                    across = float(np.linalg.norm((pts - spot)[:, [0, 2]], axis=1).mean())
                    low = float(pts[:, 1].min())
                    pts = pts + np.array([0.0, max(0.0, min(across, LIFT_CLEAR) - low), 0.0])
                    # judged on what was measured, not on the raised height: raised to the clearance, it
                    # sits on the threshold, and the last bit of a sum would decide whether it is held
                    clear = np.full(len(pts), 1.0 if max(low, across) >= LIFT_CLEAR else float(np.clip(max(low, across) / LIFT_CLEAR, 0.0, 1.0)))
                else:  # leaving: each point by its own height (the heel rises, the ball stays down)
                    let_go = float(np.clip((s_lin - LET_GO) / (1.0 - LET_GO), 0.0, 1.0))
                    clear = np.maximum(np.clip(pts[:, 1] / LIFT_CLEAR, 0.0, 1.0), let_go)
                if clear.min() < 1.0:
                    targets[s] = spot + (pts - spot) * clear[:, None]
        # toes still held on their spot lie flat ahead of the ball, as on the key they leave
        bearing = list(dict.fromkeys(list(surfaces) + list(targets)))
        held_pose = plant.reach(rig, pose, placement.R, placement.t, targets, flat=flat_on(forward(rig, pose, placement.R, placement.t), bearing).flat)
        return Placement(placement.R, placement.t, flat_on(forward(rig, held_pose, placement.R, placement.t), bearing))

    def emit(pose: Pose, surfaces: list[str], support: list[str], yaw: float, label: str, holds: dict) -> None:
        # Contacts stay where they were planted: when the contact set changes, the new set is
        # anchored where its surfaces were in the previous frame, so nothing jumps or slides.
        if state["fk"] is not None and surfaces != state["surfaces"]:
            state["anchor"] = _points(state["fk"], surfaces).mean(axis=0)[[0, 2]]
        placement = place(rig, pose, surfaces, yaw + state["turn"], state["anchor"], loads_of=loads_for(holds))
        record(keep_planted(pose, placement, surfaces), surfaces, support, label, holds)

    def holds_at(a: SolvedKey | None, b: SolvedKey, s: float, last: bool) -> dict:
        out = {}
        for name in instances:
            ca = a.key.carries.get(name) if a is not None else None
            frm, to = _segment_carry(ca, b.key.carries.get(name), last or a is None)
            out[name] = (frm, to, s)
        return out

    def key_placement(a: SolvedKey, b: SolvedKey) -> Placement:
        """Where key b lands after key a when the contacts change: the shared contacts stay put."""
        fa = state["fk"]
        shared = _pivot_on_the_balls(rig, a, b, _shared(rig, a.key.surfaces, b.key.surfaces))
        loads_b = loads_for(holds_at(None, b, 1.0, True))
        yaw = b.key.turn + state["turn"]
        trial = place(rig, b.pose, b.key.surfaces, yaw, np.zeros(2), loads_of=loads_b)
        if shared and b.key.turn == a.key.turn:
            turn = _yaw_onto(_at(trial.fk, shared), _at(fa, shared))
            if turn is not None and abs(turn) > 0.5:
                state["turn"] += turn
                yaw += turn
                trial = place(rig, b.pose, b.key.surfaces, yaw, np.zeros(2), loads_of=loads_b)
        ref = shared or [(rig.surfaces[x].bone, q) for x in b.key.surfaces for q in rig.surfaces[x].points]
        state["anchor"] = _at(fa, ref).mean(axis=0)[[0, 2]] - _at(trial.fk, ref).mean(axis=0)[[0, 2]]
        return place(rig, b.pose, b.key.surfaces, yaw, state["anchor"], loads_of=loads_b)

    def blended(a: SolvedKey, b: SolvedKey, wa: Placement, wb: Placement, n: int, easing: str, closing: bool) -> None:
        shared = _pivot_on_the_balls(rig, a, b, _shared(rig, a.key.surfaces, b.key.surfaces))
        slerp = Slerp([0.0, 1.0], Rotation.from_matrix(np.stack([wa.R, wb.R])))
        # limbs that leave the floor (start spots) and that land (end spots) in this segment
        moving = {}
        if a.key.turn == b.key.turn:
            moving.update({s: (wa.fk.surface(s), False) for s in a.key.surfaces if s not in b.key.surfaces and plant.plantable(rig, s)})
            moving.update({s: (wb.fk.surface(s), True) for s in b.key.surfaces if s not in a.key.surfaces and plant.plantable(rig, s)})
        # the loop's way back moves the whole body to where it started: the limbs lying on the floor go
        # along with it (held on the spots they left, they would be dragged under the body)
        left_from = dict(state.get("planted") or {}) if closing else {}
        for i in range(1, n + 1):
            if closing and i == n:
                break
            s_lin = i / n
            s = ease(easing, s_lin)
            src = a if s_lin < 0.5 else b
            if left_from:
                state["planted"] = {x: p + (wb.fk.surface(x) - p) * s for x, p in left_from.items()}
            holds = holds_at(a, b, s, i == n)
            if i == n:  # the key itself, its planted limbs where the frames before had them
                record(keep_planted(b.pose, wb, b.key.surfaces, moving, 1.0), b.key.surfaces, b.support, b.key.name, holds)
                break
            pose = blend(a.pose, b.pose, s)
            R, t = slerp(s).as_matrix(), wa.t + (wb.t - wa.t) * s
            ref = shared or [(rig.surfaces[x].bone, q) for x in src.key.surfaces for q in rig.surfaces[x].points]
            # keep the reference contacts where the two keys have them, and on the floor
            target = _at(wa.fk, ref).mean(axis=0)[[0, 2]] * (1 - s) + _at(wb.fk, ref).mean(axis=0)[[0, 2]] * s
            pts = _at(forward(rig, pose, R, t), ref)
            t = t + np.array([target[0] - pts[:, 0].mean(), -pts[:, 1].min(), target[1] - pts[:, 2].mean()])
            placement = Placement(R, t, flat_on(forward(rig, pose, R, t), src.key.surfaces))
            record(keep_planted(pose, placement, src.key.surfaces, moving, s_lin), src.key.surfaces, src.support, src.key.name, holds)

    first = solved[0]
    emit(first.pose, first.key.surfaces, first.support, first.key.turn, first.key.name, holds_at(None, first, 1.0, True))
    start_placement = state["placement"]
    key_frames = [{"name": first.key.name, "frame": 0, "margin": _margin(first.balance.margin)}]

    def run(a: SolvedKey, b: SolvedKey, duration: float, easing: str, closing: bool) -> None:
        n = max(1, int(round(duration * fps)))
        # limbs planted at both ends (and no turn on them) stay where they stand at the start: the last frame's world points
        shared = [s for s in a.key.surfaces if s in b.key.surfaces and plant.plantable(rig, s)] if a.key.turn == b.key.turn else []
        state["planted"] = {s: state["fk"].surface(s) for s in shared} if state["fk"] is not None else {}
        if closing and (a.key.surfaces != b.key.surfaces or _drift(state["placement"], start_placement, a, b)):
            blended(a, b, state["placement"], start_placement, n, easing, closing)
            return
        if a.key.surfaces != b.key.surfaces or a.key.turn != b.key.turn:  # a turn pivots on the balls
            wa = state["placement"]
            common = _shared(rig, a.key.surfaces, b.key.surfaces)
            if a.key.turn == b.key.turn and len(common) >= 2:
                # the place the whole-body solve gave key b, laid onto the points both keys stand on
                Rl, shift = plant.lay_onto(_at(b.placement.fk, common), _at(state["fk"], common))
                Rb, tb = Rl @ b.placement.R, Rl @ b.placement.t + shift
                wb = Placement(Rb, tb, flat_on(forward(rig, b.pose, Rb, tb), b.key.surfaces))
            else:
                wb = key_placement(a, b)
            blended(a, b, wa, wb, n, easing, closing)
            return
        if shared and not closing:
            # planted limbs on both ends: the body travels between the places the whole-body solve gave
            # the two keys (b laid onto a's planted points), the limbs stay on theirs
            wa = state["placement"]
            pts_b = np.vstack([b.placement.fk.surface(x) for x in shared])
            pts_a = np.vstack([state["fk"].surface(x) for x in shared])
            Rl, shift = plant.lay_onto(pts_b, pts_a)
            Rb, tb = Rl @ b.placement.R, Rl @ b.placement.t + shift
            slerp = Slerp([0.0, 1.0], Rotation.from_matrix(np.stack([wa.R, Rb])))
            for i in range(1, n + 1):
                s = ease(easing, i / n)
                src = a if i / n < 0.5 else b
                pose = b.pose if i == n else blend(a.pose, b.pose, s)
                R, t = slerp(s).as_matrix(), wa.t + (tb - wa.t) * s
                placement = Placement(R, t, flat_on(forward(rig, pose, R, t), src.key.surfaces))
                record(keep_planted(pose, placement, src.key.surfaces), src.key.surfaces, src.support, src.key.name, holds_at(a, b, s, i == n))
            return
        for i in range(1, n + 1):
            if closing and i == n:
                break  # the loop's last frame is the first frame
            s_lin = i / n
            s = ease(easing, s_lin)
            src = a if s_lin < 0.5 else b
            yaw = a.key.turn + (b.key.turn - a.key.turn) * s
            emit(blend(a.pose, b.pose, s), src.key.surfaces, src.support, yaw, src.key.name, holds_at(a, b, s, i == n))

    for a, b in zip(solved, solved[1:]):
        run(a, b, b.key.duration, b.key.easing, False)
        key_frames.append({"name": b.key.name, "frame": len(raw) - 1, "margin": _margin(b.balance.margin)})
    last = solved[-1]
    drift = _drift(state["placement"], start_placement, last, first)
    if _differs(last.pose, first.pose) or last.key.carries != first.key.carries or drift:
        reason = f"the body ends {drift * 100:.0f} cm from where it started" if drift else "the last pose differs from the start"
        diag.info("loop", "loop.return", f"{reason}: the loop eases back to it in {RETURN_SECONDS:.1f} s")
        run(last, first, RETURN_SECONDS, "flow", True)

    # Weapons between keys (`aim:`): the weapon travels — the grip on an arc round the shoulder, the
    # blade turning — and the holding arm follows it frame by frame. Blending the arm's angles instead
    # would let the blade flip between the arm's solutions in mid-cut.
    segments = [(solved[k], solved[k + 1], key_frames[k]["frame"], key_frames[k + 1]["frame"], solved[k + 1].key.easing) for k in range(len(solved) - 1)]
    if len(raw) - 1 > key_frames[-1]["frame"]:  # the loop's way back to the start
        segments.append((solved[-1], solved[0], key_frames[-1]["frame"], len(raw), "flow"))
    for a, b, fa, fb, easing in segments:
        for name in dict.fromkeys(list(a.key.aims) + list(b.key.aims)):
            carry = a.key.carries.get(name)
            instance = instances.get(name)
            if carry is None or carry != b.key.carries.get(name) or len(carry.hands) != 1 or instance is None or instance.spec.shape != "shaft":
                continue
            start_fk, end_fk = raw[fa][0], raw[fb % len(raw)][0]
            inner = list(range(fa + 1, min(fb, len(raw))))
            if not inner:
                continue
            closes = fb >= len(raw)  # the loop's way back: its end is the first frame, it stays as it is
            targets = {i: swing(rig, start_fk, end_fk, instance, carry, ease(easing, (i - fa) / (fb - fa))) for i in inner + ([] if closes else [fb])}

            def chain(order: list[int], first) -> dict:
                out, previous = {}, first
                for i in order:
                    fk = raw[i][0]
                    R, t = fk.root
                    out[i] = aim_arm(rig, fk.pose, R, t, instance, carry, targets[i], previous, search=False)
                    previous = out[i].pose
                return out

            side = carry.hands[0].rsplit("_", 1)[1]
            ahead = chain(inner + ([] if closes else [fb]), start_fk.pose)
            if not closes and max(f.cost for f in ahead.values()) <= TRACKED:
                # the arm carries the weapon all the way from the last key: the next key takes that arm
                # (the weapon is where the key has it, the arm does not leap to another solution)
                chosen = {i: ahead[i].pose for i in inner + [fb]}
            else:
                # followed from each end, the two chains meet: change over where the weapon goes on most
                # smoothly (an arm may have to pass from one of its solutions to another)
                back = chain(inner[::-1], end_fk.pose)

                def up_of(arm, i):
                    R, t = raw[i][0].root
                    return held(forward(rig, arm, R, t, fingers=False), instance, carry).up

                ups_a = {i: up_of(ahead[i].pose, i) for i in inner}
                ups_b = {i: up_of(back[i].pose, i) for i in inner}
                first_up, last_up = held(start_fk, instance, carry).up, held(end_fk, instance, carry).up
                best = None
                for k in range(len(inner) + 1):
                    ups = [first_up] + [ups_a[i] for i in inner[:k]] + [ups_b[i] for i in inner[k:]] + [last_up]
                    turn = max(float(np.degrees(np.arccos(np.clip(np.dot(x, y), -1.0, 1.0)))) for x, y in zip(ups, ups[1:]))
                    miss = sum(ahead[i].cost for i in inner[:k]) + sum(back[i].cost for i in inner[k:])
                    if best is None or turn + 10.0 * miss < best[0]:
                        best = (turn + 10.0 * miss, k)
                k = best[1]
                chosen = {i: (ahead if n_ < k else back)[i].pose for n_, i in enumerate(inner)}
            worst = 0.0
            for i, arm in chosen.items():
                fk, support, label, holds = raw[i]
                R, t = fk.root
                moved = forward(rig, arm, R, t)
                moved.flat = fk.flat
                raw[i] = (moved, support, label, holds)
                if i in inner:
                    up = held(moved, instance, carry).up
                    worst = max(worst, float(np.degrees(np.arccos(np.clip(np.dot(up, targets[i].tip), -1.0, 1.0)))))
            # a leap: in one frame the weapon turns much further than its arc does
            path = [fa] + inner + [fb % len(raw)]
            ups = [held(raw[i][0], instance, carry).up for i in path]
            arc = [held(start_fk, instance, carry).up] + [targets[i].tip for i in inner] + [held(end_fk, instance, carry).up]

            def angle(x, y):
                return float(np.degrees(np.arccos(np.clip(np.dot(x, y), -1.0, 1.0))))

            leap = max(angle(x, y) - angle(p, q) for x, y, p, q in zip(ups, ups[1:], arc, arc[1:]))
            worst = max(worst, leap * AIM_PATH_TOL / AIM_LEAP_TOL)  # in the units of the way's tolerance
            if worst > AIM_PATH_TOL:
                where = b.key.name if fb < len(raw) else "loop"
                diag.warning(where, "aim.path", f"`{name}` leaves its way or leaps on the way here: the hand cannot carry the weapon smoothly along that turn; add a key in between", off_deg=worst)

    # Second pass: props in the hands are placed from the hand; props on the floor stand where they
    # were put down, or where they will first be taken.
    placed: list[dict[str, Placed]] = [{} for _ in raw]
    for name, instance in instances.items():
        in_hand = [None] * len(raw)
        for index, (fk, _, _, holds) in enumerate(raw):
            frm, to, s = holds[name]
            if frm is not None:
                in_hand[index] = held(fk, instance, frm, to, s)
        taken = [i for i, p in enumerate(in_hand) if p is not None]
        if not taken:
            diag.warning("loop", "prop.unused", f"`{name}` is declared but no hand ever takes it")
        for index, p in enumerate(in_hand):
            if p is None:
                before = [i for i in taken if i < index]
                source = in_hand[before[-1]] if before else (in_hand[taken[0]] if taken else None)
                where = source.centre[[0, 2]] if source is not None else np.array(NEVER_TAKEN_AT)
                p = on_floor(instance, where)
            placed[index][name] = p

    frames = [frame_record(fk, support, label, list(placed[i].values())) for i, (fk, support, label, _) in enumerate(raw)]
    return {"version": FRAMES_VERSION, "rig": rig.id, "height": rig.height, "fps": fps, "frames": frames, "keys": key_frames}


def key_records(rig: Rig, solved: list[SolvedKey], frames: dict | None = None) -> list[dict]:
    """Key poses on their own (for the contact sheet): placed independently, start at the origin.

    Props come from the key's frame in the timeline (a prop on the floor is where the timeline put it),
    moved with the body from the timeline's spot to the key's own."""
    out = []
    for index, sk in enumerate(solved):
        rec = frame_record(sk.placement.fk, sk.support, sk.key.name, sk.props)  # held props move the centre of mass
        if frames is not None and index < len(frames["keys"]):
            frame = frames["frames"][frames["keys"][index]["frame"]]
            shift = sk.placement.fk.p["pelvis"] - np.asarray(frame["joints"]["pelvis"])
            rec["props"] = [_shifted(p, shift) for p in frame["props"]]
        rec["balance"] = sk.key.balance
        out.append(rec)
    return out


def _shifted(prop: dict, shift: np.ndarray) -> dict:
    move = lambda q: (np.asarray(q) + shift).round(4).tolist()  # noqa: E731
    return {
        **prop,
        "spheres": [{**sp, "centre": move(sp["centre"])} for sp in prop["spheres"]],
        "lines": [[move(q) for q in line] for line in prop["lines"]],
    }


__all__ = ["build_frames", "key_records", "ease", "blend"]
