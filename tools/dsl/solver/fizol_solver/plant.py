"""Planted limbs (ADR-0009 D4): a foot or a hand that stands on the floor stays where it stands.

The body is placed on its contacts by a rigid fit, and its joint angles come from the author and the
balance passes. Nothing in that keeps two feet in the same place relative to each other from one key
pose to the next, nor in the blended frames between them: a squat with the legs a little apart spread
the feet, a weight shift dragged the rear foot. Here the limbs are made to reach: inverse kinematics of
the leg (hip, knee, ankle) or the arm (shoulder, elbow, wrist) puts each planted surface back on its
points, the body's place in the world (pelvis) is given.

- At a key pose, the planted surfaces it shares with the previous key keep the previous arrangement:
  the arrangement is laid onto the current contacts (best fit on the floor) and every planted limb
  reaches its part of it, so the change is shared between the limbs instead of loaded onto one.
- In a frame between two key poses, the pelvis follows its smooth path and each planted limb reaches
  the world points it stood on.
"""

from __future__ import annotations

import numpy as np

from .kinematics import Fk, Pose, forward
from .rig import Rig

# The chain that carries a contact surface, by the bone the surface sits on: the whole limb from the
# trunk down to that bone. Trunk contacts (back, buttocks, chest, belly) are placed by the body's fit.
CHAINS = {
    "ankle": [("hip", 0), ("hip", 1), ("hip", 2), ("knee", 0), ("ankle", 0), ("ankle", 2)],
    "knee": [("hip", 0), ("hip", 1), ("hip", 2), ("knee", 0)],
    "hip": [("hip", 0), ("hip", 1), ("hip", 2)],
    "wrist": [("shoulder", 0), ("shoulder", 1), ("shoulder", 2), ("elbow", 0), ("wrist", 0), ("wrist", 2)],
    "elbow": [("shoulder", 0), ("shoulder", 1), ("shoulder", 2), ("elbow", 0)],
}
PLANT_TOL = 0.003  # m: a planted surface this close to its points is where it stands
REACH_WEIGHT = 1000.0  # residual per metre of a surface point off its target
STAY = 1e-4  # pull towards the written angles: tiny, it only picks among exact solutions
REACH_NFEV = 2000  # optimiser steps for one limb onto its spot: to the end (a frame stopped halfway carries noise to the next)
REACH_PULL = 0.2  # per degree a limb moves from the pose of its frame (per mm off its spot: 1): strong enough that a limb with several ways to reach takes one, the nearest
BODY_NFEV = 200  # optimiser steps for the whole body
FLOOR_WEIGHT = 10000.0  # residual per metre a point of a limb is under the floor: ten times a spot, so a limb that cannot have both gives up the spot
FLOOR_SLACK = 0.005  # m: a point this little under the floor counts as on it (the tip of a flat foot is at the floor: held exactly there, the last bits of its height would decide)
FLOOR_SOFT = 0.002  # m: the floor's push sets in smoothly over about this much: a limb lifted onto it rests in a smooth minimum, which every machine finds alike (on a sharp edge the optimiser stops wherever its last bits take it)


def under(heights: np.ndarray) -> np.ndarray:
    """How far points are under the floor (negative), with a smooth start: exactly 0 down to
    FLOOR_SLACK under it (so a limb above that is left as written), then a parabola over FLOOR_SOFT,
    then the depth itself. Smooth where the push sets in, so the minimum is smooth too."""
    x = heights + FLOOR_SLACK
    return np.where(x >= 0.0, 0.0, np.where(x > -FLOOR_SOFT, -x * x / (2.0 * FLOOR_SOFT), x + FLOOR_SOFT / 2.0))

# The points of a limb that must stay above the floor, by the bone its chain ends in: the joints below
# its root and its tip (the frame draws the limb through them).
LIMB_POINTS = {"leg": ("knee", "ankle"), "arm": ("elbow", "wrist")}
LIMB_END = {"leg": "ankle", "arm": "wrist"}


def _limb(rig: Rig, surface: str) -> tuple[str, str] | None:
    bone = rig.surfaces[surface].bone if surface in rig.surfaces else ""
    joint, _, side = bone.rpartition("_")
    return (joint, side) if joint in CHAINS and side in ("left", "right") else None


def plantable(rig: Rig, surface: str) -> bool:
    return _limb(rig, surface) is not None


def chain(rig: Rig, surface: str) -> list[tuple[str, int]]:
    joint, side = _limb(rig, surface)
    return [(f"{j}_{side}", axis) for j, axis in CHAINS[joint]]


def reach(rig: Rig, pose: Pose, R: np.ndarray, t: np.ndarray, targets: dict[str, np.ndarray], flat: frozenset = frozenset()) -> Pose:
    """Each surface in `targets` onto its world points (n, 3), the pelvis at (R, t), and every limb above
    the floor: a free limb whose path between two keys dips under it (a leg swept under the body, a
    hand on its way to the floor) is lifted out, the nearest way. The surfaces of one limb (a knee and
    its shin) are solved together, limbs one by one: with the pelvis given they do not depend on each
    other. Of the ways a limb can reach, the one nearest `pose`, and the search starts from `pose`
    itself: a frame depends on nothing but its own pose and place (started from the previous frame's
    answer, a limb that once had to give way stayed in that valley for the rest of the segment).
    `flat`: the contacts that lie flat ahead of themselves (the toes) in this frame. A limb above the
    floor with nothing to reach stays exactly as it is."""
    from scipy.optimize import least_squares

    limbs: dict[tuple[str, str], list[str]] = {(kind, side): [] for side in ("left", "right") for kind in LIMB_POINTS}
    for surface in targets:
        joint, side = _limb(rig, surface)
        limbs[("leg" if joint in ("ankle", "knee", "hip") else "arm", side)].append(surface)
    written = forward(rig, pose, R, t, fingers=False)
    written.flat = flat
    for (kind, side), surfaces in limbs.items():
        end = f"{LIMB_END[kind]}_{side}"
        if not surfaces and min([written.p[f"{j}_{side}"][1] for j in LIMB_POINTS[kind]] + [written.tip(end)[1]]) >= -FLOOR_SLACK:
            continue  # free and above the floor: as written (the test is continuous: at the threshold the lift is 0)
        # the whole limb moves: a knee on the floor still lifts its foot out of it
        channels = list(dict.fromkeys([c for s in surfaces for c in chain(rig, s)] + [(f"{j}_{side}", a) for j, a in CHAINS[LIMB_END[kind]]]))
        joints = [f"{j}_{side}" for j in LIMB_POINTS[kind]]
        # an end that bears on the floor flat ahead of itself (a sole, the toes) has its tip laid there
        tip = not any(rig.surfaces[s].bone == end and s in flat for s in surfaces)
        boxes = [rig.euler_box(bone)["xyz"[axis]] for bone, axis in channels]
        lo = np.array([b[0] for b in boxes]) - 1e-9
        hi = np.array([b[1] for b in boxes]) + 1e-9
        x0 = np.clip([pose.get(bone, np.zeros(3))[axis] for bone, axis in channels], lo + 2e-9, hi - 2e-9)

        def apply(x: np.ndarray, base=pose, channels=channels) -> Pose:
            p = dict(base)
            for (bone, axis), value in zip(channels, x):
                euler = p.get(bone, np.zeros(3)).copy()
                euler[axis] = value
                p[bone] = euler
            return p

        def residual(x: np.ndarray, surfaces=surfaces, apply=apply, x0=x0, joints=joints, end=end, tip=tip) -> np.ndarray:
            fk = forward(rig, apply(x), R, t, fingers=False)
            fk.flat = flat
            off = np.concatenate([gap(fk.surface(s), targets[s]).ravel() for s in surfaces] + [np.zeros(0)])
            heights = np.array([fk.p[j][1] for j in joints] + ([fk.tip(end)[1]] if tip else []))
            return np.concatenate([REACH_WEIGHT * off, FLOOR_WEIGHT * under(heights), REACH_PULL * (x - x0)])

        # every limb is solved, even one already within PLANT_TOL of its spot: a limb left alone just
        # under the tolerance and moved just over it are two answers a last bit apart
        # one-sided differences with an absolute step of a thousandth of a degree (SciPy scales the
        # step by max(1, |x|)): half the kinematics of central differences
        res = least_squares(residual, x0, bounds=(lo, hi), diff_step=1e-5, xtol=1e-7, ftol=1e-9, max_nfev=int(REACH_NFEV))
        pose = apply(res.x)
    return pose


ROOT_STAY = 0.02  # the body's place moves as freely as a limb: per radian and per metre, small
ROOT_FREE = 0.3  # m, rad: how far the body may move from where its fit put it


TRUNK_WEIGHT = 1000.0  # per metre a trunk contact (back, buttocks…) is off the floor: as firm as a limb


COM_WEIGHT = 50.0  # per metre the centre of mass is off the middle of the `weight:` contacts


LOCKOUT_WEIGHT = 50.0  # per unit of a locked-out arm's horizontal lean (sine of its angle off vertical)


def solve_body(rig: Rig, pose: Pose, R: np.ndarray, t: np.ndarray, targets: dict[str, np.ndarray], resting: list[str] = (), over: list[str] = (), loads_of=None, lockouts: list[str] = ()) -> tuple[Pose, np.ndarray, np.ndarray]:
    """Whole-body inverse kinematics: the body's place (pelvis rotation and position) and the chains of
    the planted limbs move together until every target is reached, staying as close as they can to the
    written angles. `resting`: trunk contacts (the back, the buttocks) that keep lying on the floor —
    softly, the trunk is curved and its outlines rough. `over`: contacts the centre of mass stands over
    (`weight:`), counted once each; `loads_of(fk)` adds held props; `lockouts`: arms held straight up in
    the world (`lockout: arm_right`), whatever the body's place does. Returns (pose, R, t)."""
    from scipy.optimize import least_squares
    from scipy.spatial.transform import Rotation

    arms = [limb.rsplit("_", 1)[1] for limb in lockouts]
    channels = list(dict.fromkeys([c for s in targets for c in chain(rig, s)] + [(f"{j}_{side}", a) for side in arms for j, a in (("shoulder", 0), ("shoulder", 2), ("elbow", 0))]))
    boxes = [rig.euler_box(bone)["xyz"[axis]] for bone, axis in channels]
    x0 = np.concatenate([np.zeros(6), [pose.get(bone, np.zeros(3))[axis] for bone, axis in channels]])
    lo = np.concatenate([-ROOT_FREE * np.ones(6), [b[0] for b in boxes]])
    hi = np.concatenate([ROOT_FREE * np.ones(6), [b[1] for b in boxes]])
    x0 = np.clip(x0, lo + 1e-9, hi - 1e-9)
    start = x0.copy()

    def unpack(x: np.ndarray) -> tuple[Pose, np.ndarray, np.ndarray]:
        p = {bone: euler.copy() for bone, euler in pose.items()}
        for (bone, axis), value in zip(channels, x[6:]):
            p.setdefault(bone, np.zeros(3))[axis] = value
        return p, Rotation.from_rotvec(x[:3]).as_matrix() @ R, t + x[3:6]

    standing_on = frozenset(s for s in list(targets) + list(resting) if rig.surfaces[s].spread)
    # the targets once, as filled points and per-coordinate weights (0 where a coordinate is free)
    aims = [(s, np.nan_to_num(p), np.where(np.isnan(p), 0.0, 1.0) * np.array([1.0, FLOOR_FIRST, 1.0])) for s, p in targets.items()]

    def residual(x: np.ndarray) -> np.ndarray:
        p, Rx, tx = unpack(x)
        fk = forward(rig, p, Rx, tx, fingers=False)
        fk.flat = standing_on  # on the balls of the feet the toes lie flat ahead (no toe joint in the rig)
        reach_ = np.concatenate([((fk.surface(s) - aim) * w).ravel() for s, aim, w in aims] + [FLOOR_FIRST * TRUNK_WEIGHT / REACH_WEIGHT * fk.surface(s)[:, 1] for s in resting]) * REACH_WEIGHT
        stay = np.concatenate([(x[:6] - start[:6]) * ROOT_STAY, (x[6:] - start[6:]) / 10.0 * np.sqrt(STAY)])
        _, body = fk.body_points()
        floor = REACH_WEIGHT * np.minimum(0.0, body[:, 1])  # nothing of the body below the floor
        upright = []
        for side in arms:
            arm = fk.p[f"wrist_{side}"] - fk.p[f"shoulder_{side}"]
            upright.append(LOCKOUT_WEIGHT * arm[[0, 2]] / max(np.linalg.norm(arm), 1e-9))
        reach_ = np.concatenate([reach_, floor, *upright])
        if not over:
            return np.concatenate([reach_, stay])
        centre = np.mean([fk.surface(s)[:, [0, 2]].mean(axis=0) if s not in targets or np.isnan(targets[s]).any() else targets[s][:, [0, 2]].mean(axis=0) for s in over], axis=0)
        com = fk.com(loads_of(fk) if loads_of else ())[[0, 2]]
        return np.concatenate([reach_, COM_WEIGHT * (com - centre), stay])

    res = least_squares(residual, x0, bounds=(lo, hi), diff_step=1e-4, xtol=1e-8, ftol=1e-10, max_nfev=int(BODY_NFEV))
    return unpack(res.x)


def off_target(fk: Fk, targets: dict[str, np.ndarray]) -> float:
    """The largest distance of a planted point from its target, metres."""
    return max((float(np.linalg.norm(gap(fk.surface(s), p), axis=1).max()) for s, p in targets.items()), default=0.0)


def on_floor(points: np.ndarray, spread: float = 0.0) -> np.ndarray:
    """A planted surface lies on the floor: every point at height 0."""
    out = points.copy()
    out[:, 1] = 0.0
    return out


def down_anywhere(points: np.ndarray) -> np.ndarray:
    """A contact that has just come down: on the floor, wherever on it (x and z left free: NaN)."""
    out = np.full_like(points, np.nan)
    out[:, 1] = 0.0
    return out


FLOOR_FIRST = 5.0  # height counts this much more than place: a foot that cannot keep its spot slides, it does not hover


def gap(points: np.ndarray, target: np.ndarray) -> np.ndarray:
    """Distance of points from a target in the coordinates it fixes (NaN = free)."""
    return np.where(np.isnan(target), 0.0, points - np.nan_to_num(target))


def weighted_gap(points: np.ndarray, target: np.ndarray) -> np.ndarray:
    return gap(points, target) * np.array([1.0, FLOOR_FIRST, 1.0])


def lay_onto(previous: np.ndarray, current: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The turn about the vertical and the shift on the floor that lay `previous` points onto `current`
    best (least squares, both (n, 3)): returns (R, shift) for p ↦ R p + shift."""
    a = previous[:, [0, 2]] - previous[:, [0, 2]].mean(axis=0)
    b = current[:, [0, 2]] - current[:, [0, 2]].mean(axis=0)
    angle = float(np.arctan2(np.sum(a[:, 1] * b[:, 0] - a[:, 0] * b[:, 1]), np.sum(a * b)))
    c, s = np.cos(angle), np.sin(angle)
    R = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])
    shift = current.mean(axis=0) - R @ previous.mean(axis=0)
    shift[1] = 0.0
    return R, shift


__all__ = ["solve_body", "CHAINS", "PLANT_TOL", "chain", "lay_onto", "off_target", "on_floor", "plantable", "reach"]
