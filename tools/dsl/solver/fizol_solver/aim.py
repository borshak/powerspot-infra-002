"""Aiming a held weapon (Fizol 0.4, `aim:`): the author says where the grip is and which way the weapon
points; the solver turns the arm that holds it.

A strike is a place and a direction, not a set of shoulder, forearm and wrist angles: the same angle of
attack is the same `aim` whether the hand holds a stick, a machete or a knife, and only the reach
changes. Ways are words in the figure's stance — its facing (the body's place in the world, not the
trunk's turn), up, its right — so a cut from high right to low left reads the same whatever the hips
and the chest do: the arm takes up the difference.

- `at <way> <reach>`: the grip, from the holding arm's shoulder, that way, at that share of the arm's
  length (shoulder to grip, straight).
- `tip <way>`: the way the weapon points from the hand.
- `edge <way>`: the way its edge (striking face) looks, square to the weapon.

The arm's seven channels (shoulder ×3, elbow flexion and forearm turn, wrist flexion and deviation)
are fitted by least squares within their ranges, from several starts (an arm has more than one way to
put a hand somewhere): of the fits that reach, the one closest to the previous key's arm wins, so the
blade travels instead of the arm flipping between solutions.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .kinematics import Pose, forward
from .props import Carry, Instance, grip_point, held
from .rig import Rig

UP = np.array([0.0, 1.0, 0.0])
ARM = [("shoulder", 0), ("shoulder", 1), ("shoulder", 2), ("elbow", 0), ("elbow", 1), ("wrist", 0), ("wrist", 2)]
PLACE_WEIGHT = 50.0  # per metre the grip is off its place
TIP_WEIGHT = 5.0  # per unit of the weapon's direction off its way (~ per radian)
EDGE_WEIGHT = 2.0
STAY = 0.002  # per degree from the previous arm: picks among fits, never outweighs the aim
PLACE_TOL = 0.03  # m: a grip further than this from its place is reported (`aim.reach`)
TIP_TOL = 15.0  # degrees: a weapon further off its way is reported (`aim.tip`)


@dataclass(frozen=True)
class Stance:
    """The figure's stance in the world: its facing and its right, on the floor."""

    forward: np.ndarray
    right: np.ndarray

    def way(self, words: list[str]) -> np.ndarray:
        axes = {"up": UP, "down": -UP, "forward": self.forward, "back": -self.forward, "right": self.right, "left": -self.right}
        v = sum(axes[w] for w in words)
        return v / np.linalg.norm(v)


def stance_of(R: np.ndarray) -> Stance:
    """The facing of the body's place (pelvis rotation in the world) laid on the floor."""
    f = R @ np.array([0.0, 0.0, 1.0])
    f[1] = 0.0
    f = f / max(float(np.linalg.norm(f)), 1e-9)
    return Stance(f, np.cross(f, UP))


def arm_length(rig: Rig, side: str) -> float:
    """Shoulder to grip with the arm straight, metres."""
    h = rig.head
    grip = np.asarray(rig.raw["hand"]["grip"], dtype=float) * rig.height
    return float(np.linalg.norm(h[f"elbow_{side}"] - h[f"shoulder_{side}"]) + np.linalg.norm(h[f"wrist_{side}"] - h[f"elbow_{side}"]) + np.linalg.norm(grip))


@dataclass
class Aimed:
    pose: Pose
    place_miss: float  # m
    tip_off: float  # degrees
    cost: float = 0.0  # the aim's least-squares cost (how far off, all terms weighted)


@dataclass(frozen=True)
class Target:
    """An aim in the world: the grip's offset from the holding shoulder, the weapon's way, its edge's way."""

    offset: np.ndarray | None = None
    tip: np.ndarray | None = None
    edge: np.ndarray | None = None


def target_of(rig: Rig, R: np.ndarray, side: str, aim: dict) -> Target:
    """The written aim (ways in the figure's stance) as world vectors."""
    stance = stance_of(R)
    at = aim.get("at")
    offset = stance.way(at["toward"]) * at["reach"] * arm_length(rig, side) if at else None
    return Target(offset, stance.way(aim["tip"]) if aim.get("tip") else None, stance.way(aim["edge"]) if aim.get("edge") else None)


def edge_of(weapon) -> np.ndarray:
    """The way a held shaft's edge looks (its +Z)."""
    return np.cross(weapon.side, weapon.up)


def aim_arm(rig: Rig, pose: Pose, R: np.ndarray, t: np.ndarray, instance: Instance, carry: Carry, aim: "dict | Target", previous: Pose | None = None, search: bool = True) -> Aimed:
    """Turns the holding arm to the aim. `search`: from several starts (a key); otherwise only from
    `previous` (a frame between keys, warm from its neighbour)."""
    from scipy.optimize import least_squares

    hand = carry.hands[0]
    side = hand.rsplit("_", 1)[1]
    channels = [(f"{joint}_{side}", axis) for joint, axis in ARM]
    boxes = [rig.euler_box(bone)["xyz"[axis]] for bone, axis in channels]
    lo = np.array([b[0] for b in boxes])
    hi = np.array([b[1] for b in boxes])
    target = aim if isinstance(aim, Target) else target_of(rig, R, side, aim)
    at = target.offset is not None
    tip, edge = target.tip, target.edge
    anchor = previous if previous is not None else pose
    x_anchor = np.clip([anchor.get(bone, np.zeros(3))[axis] for bone, axis in channels], lo, hi)

    def apply(x: np.ndarray) -> Pose:
        p = {bone: euler.copy() for bone, euler in pose.items()}
        for (bone, axis), value in zip(channels, x):
            p.setdefault(bone, np.zeros(3))[axis] = value
        return p

    def parts(x: np.ndarray):
        fk = forward(rig, apply(x), R, t, fingers=False)
        return fk, held(fk, instance, carry)

    def residual(x: np.ndarray) -> np.ndarray:
        fk, weapon = parts(x)
        out = []
        if at:
            out.append(PLACE_WEIGHT * (grip_point(fk, hand) - (fk.p[f"shoulder_{side}"] + target.offset)))
        if tip is not None:
            out.append(TIP_WEIGHT * (weapon.up - tip))
        if edge is not None:
            square = edge - np.dot(edge, weapon.up) * weapon.up
            n = float(np.linalg.norm(square))
            # an edge written along the weapon has no square part: nothing to turn (a fixed length)
            out.append(EDGE_WEIGHT * (edge_of(weapon) - square / n) if n > 1e-6 else np.zeros(3))
        out.append(STAY * (x - x_anchor))
        return np.concatenate(out)

    # starts: the previous arm, the written arm, and the shoulder turned towards the place or the tip
    written = np.clip([pose.get(bone, np.zeros(3))[axis] for bone, axis in channels], lo, hi)
    if not search:
        res = least_squares(residual, np.clip(x_anchor, lo + 1e-9, hi - 1e-9), bounds=(lo, hi), diff_step=1e-4, max_nfev=40)
        return Aimed(apply(res.x), 0.0, 0.0, float(np.sum(res.fun[:-len(channels)] ** 2)))
    starts = [x_anchor, written]
    for sx in np.linspace(lo[0], hi[0], 4):
        for sz in np.linspace(lo[2], hi[2], 3):
            for pron in (lo[4], 0.0, hi[4]):
                s = written.copy()
                s[0], s[2], s[4] = sx, sz, pron
                starts.append(s)
    starts = sorted(starts, key=lambda s: float(np.sum(residual(s)[:-len(channels)] ** 2)))[:6]
    fits = []
    for s in starts:
        res = least_squares(residual, np.clip(s, lo + 1e-9, hi - 1e-9), bounds=(lo, hi), diff_step=1e-4, max_nfev=150)
        aim_cost = float(np.sum(res.fun[:-len(channels)] ** 2))
        fits.append((aim_cost, float(np.abs(res.x - x_anchor).sum()), res.x))
    best_cost = min(f[0] for f in fits)
    # of the fits that aim as well as the best (within a little), the nearest to where the arm comes from
    good = [f for f in fits if f[0] <= best_cost + 0.05]
    _, _, x = min(good, key=lambda f: f[1])
    fk, weapon = parts(x)
    miss = float(np.linalg.norm(grip_point(fk, hand) - (fk.p[f"shoulder_{side}"] + target.offset))) if at else 0.0
    off = float(np.degrees(np.arccos(np.clip(np.dot(weapon.up, tip), -1.0, 1.0)))) if tip is not None else 0.0
    return Aimed(apply(x), miss, off)


def arm_gap(a: Pose, b: Pose, side: str) -> float:
    """How far apart two arms are: the largest change of any of the arm's channels, degrees."""
    return max(abs(float(a.get(f"{j}_{side}", np.zeros(3))[k] - b.get(f"{j}_{side}", np.zeros(3))[k])) for j, k in ARM)


def _turn(a: np.ndarray, b: np.ndarray, s: float) -> np.ndarray:
    """Between two directions on the great circle (unit in, unit out)."""
    angle = float(np.arccos(np.clip(np.dot(a, b), -1.0, 1.0)))
    if angle < 1e-6:
        return a
    return (np.sin((1 - s) * angle) * a + np.sin(s * angle) * b) / np.sin(angle)


def swing(rig: Rig, fa, fb, instance: Instance, carry: Carry, s: float) -> Target:
    """The weapon between two solved poses (their Fk): the grip on an arc round the shoulder (its way
    turns, its distance blends), the weapon turning as one rigid body on the shortest way (its point
    and its edge together: turned apart, the edge could pass along the blade and flip). A cut, a
    swing from a chamber, travels; the arm follows it."""
    from scipy.spatial.transform import Rotation, Slerp

    side = carry.hands[0].rsplit("_", 1)[1]
    ends = []
    for fk in (fa, fb):
        w = held(fk, instance, carry)
        ends.append((grip_point(fk, carry.hands[0]) - fk.p[f"shoulder_{side}"], np.column_stack([w.side, w.up, edge_of(w)])))
    (oa, Ra), (ob, Rb) = ends
    la, lb = float(np.linalg.norm(oa)), float(np.linalg.norm(ob))
    offset = _turn(oa / la, ob / lb, s) * (la + (lb - la) * s)
    turned = Slerp([0.0, 1.0], Rotation.from_matrix(np.stack([Ra, Rb])))([s]).as_matrix()[0]
    return Target(offset, turned[:, 1], turned[:, 2])


__all__ = ["arm_gap", "Aimed", "Stance", "Target", "aim_arm", "arm_length", "edge_of", "stance_of", "swing", "target_of", "PLACE_TOL", "TIP_TOL"]
