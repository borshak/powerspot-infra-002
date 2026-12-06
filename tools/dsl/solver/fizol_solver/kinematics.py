"""Forward kinematics and centre of mass.

Euler angles are degrees in each bone's local frame, intrinsic order X→Z→Y (rig convention
`eulerOrder: XZY`): flexion first, then ab/adduction, then axial rotation.

`hinge` (pelvis X) tips the torso forward and `twist` (pelvis Y) turns it over the legs; the hips
counter-rotate the whole pelvis rotation, so the legs keep their orientation relative to the
world-upright, unturned pelvis. Likewise the shoulders counter-rotate the
scapulae: moving a scapula carries the shoulder joint, the arm keeps its direction. Where the pelvis then goes is decided by the
contacts and the balance pass (ADR-0009 D4): the hinge moves the pelvis back, not the body forward.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .rig import Rig

Pose = dict[str, np.ndarray]  # bone → Euler (x, y, z) degrees


def rot(axis: str, deg: float) -> np.ndarray:
    a = np.radians(deg)
    c, s = np.cos(a), np.sin(a)
    if axis == "x":
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if axis == "y":
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


_IDENTITY = np.eye(3)
_IDENTITY.setflags(write=False)
_ZERO = np.zeros(3)
_ZERO.setflags(write=False)


def euler_matrix(e: np.ndarray) -> np.ndarray:
    """rot('x', e[0]) @ rot('z', e[2]) @ rot('y', e[1]) in closed form: the hot path of every solve."""
    x, y, z = float(e[0]), float(e[1]), float(e[2])
    if x == 0.0 and y == 0.0 and z == 0.0:
        return _IDENTITY
    x, y, z = math.radians(x), math.radians(y), math.radians(z)
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    return np.array(
        [
            [cz * cy, -sz, cz * sy],
            [cx * sz * cy + sx * sy, cx * cz, cx * sz * sy - sx * cy],
            [sx * sz * cy - cx * sy, sx * cz, sx * sz * sy + cx * cy],
        ]
    )


def channel(pose: Pose, bone: str) -> np.ndarray:
    return pose.get(bone, np.zeros(3))


@dataclass
class Fk:
    rig: Rig
    R: dict[str, np.ndarray]
    p: dict[str, np.ndarray]
    flat: frozenset[str] = field(default_factory=frozenset)  # surfaces with `spread` that bear on the floor
    pose: Pose | None = None  # the joint angles this was computed from
    root: tuple[np.ndarray, np.ndarray] | None = None  # the body's place (R, t) it was computed at

    def point(self, bone: str, rest: np.ndarray) -> np.ndarray:
        """World position of a point given in the rest pose and carried by `bone`."""
        return self.p[bone] + self.R[bone] @ (rest - self.rig.head[bone])

    def points(self, bone: str, rest: np.ndarray) -> np.ndarray:
        return self.p[bone] + (rest - self.rig.head[bone]) @ self.R[bone].T

    def surface(self, name: str) -> np.ndarray:
        s = self.rig.surfaces[name]
        return self.points(s.bone, s.points)

    def footprint(self, name: str) -> np.ndarray:
        """The surface as it bears on the floor: with `spread`, also the points that far ahead of it
        along the floor (the toes lie flat while the foot rises onto its ball)."""
        s = self.rig.surfaces[name]
        pts = self.surface(name)
        if not s.spread:
            return pts
        ahead = self.R[s.bone] @ np.array([0.0, 0.0, 1.0])
        ahead[1] = 0.0
        n = float(np.linalg.norm(ahead))
        if n < 1e-9:
            return pts
        return np.vstack([pts, pts + ahead / n * s.spread])

    def com(self, loads: list[tuple[float, np.ndarray]] = ()) -> np.ndarray:
        """Centre of mass of the body and of `loads`: held props as (fraction of body mass, point)."""
        body, segments = _mass_plan(self.rig)
        R, p = self.R, self.p
        acc = sum(mass * (p[bone] + R[bone] @ local) for bone, mass, local in segments)
        total = body
        for fraction, point in loads:
            acc = acc + fraction * body * point
            total += fraction * body
        return acc / total

    def head_centre(self) -> tuple[np.ndarray, float]:
        bone, point, radius = self.rig.head_centre
        return self.point(bone, point), radius

    def tip(self, bone: str) -> np.ndarray:
        """The end of a limb. A foot standing on its ball (`toes` in `flat`) has no toe joint in the rig:
        its toes lie flat on the floor ahead of the ball instead of going through it."""
        rigid = self.point(bone, self.rig.tips[bone])
        for name in self.flat:
            surface = self.rig.surfaces[name]
            if surface.bone == bone:
                pts = self.footprint(name)
                ahead = pts[len(surface.points):]
                return ahead.mean(axis=0) if len(ahead) else rigid
        return rigid

    def body_points(self) -> tuple[list[str], np.ndarray]:
        """Every point that must stay above the floor, with names: joints, limb tips, the head."""
        joints, tips = _point_names(self.rig)
        names = joints + [name for _, name in tips]
        pts = [self.p[b] for b in joints] + [self.tip(bone) for bone, _ in tips]
        centre, radius = self.head_centre()
        names.append("head")
        pts.append(centre - np.array([0.0, radius, 0.0]))
        return names, np.array(pts)


def _point_names(rig: Rig) -> tuple[list[str], list[tuple[str, str]]]:
    """The joints that must stay above the floor and the limb tips with their names: cached on the rig."""
    names = getattr(rig, "_point_names", None)
    if names is None:
        joints = [b for b in rig.order if not _is_finger(b)]
        tips = [(bone, f"{bone.split('_')[0] == 'wrist' and 'fingertips' or 'toes'}_{bone.split('_')[1]}") for bone in rig.tips]
        names = (joints, tips)
        object.__setattr__(rig, "_point_names", names)
    return names


def _is_finger(bone: str) -> bool:
    return bone.split("_")[0] in {"thumb", "index", "middle", "ring", "pinky"}


def _plan(rig: Rig, fingers: bool = True) -> list[tuple[str, str | None, int, np.ndarray]]:
    """Per bone, in order: (bone, parent, how its local turn is taken (0 plain, 1 hip under a turned
    pelvis, 2 arm under a scapula), offset from the parent's head). Cached on the rig: the hot path.
    Without `fingers`: the bones that carry no mass and no contact are left out."""
    key = "_fk_plan" if fingers else "_fk_plan_body"
    plan = getattr(rig, key, None)
    if plan is None:
        plan = []
        for bone in rig.order:
            if not fingers and _is_finger(bone):
                continue
            parent = rig.parent[bone]
            kind = 0 if parent is None else 1 if (parent == "pelvis" and bone.startswith("hip_")) else 2 if parent.startswith("scapula_") else 0
            offset = None if parent is None else rig.head[bone] - rig.head[parent]
            plan.append((bone, parent, kind, offset))
        object.__setattr__(rig, key, plan)
    return plan


def _mass_plan(rig: Rig) -> tuple[float, list[tuple[str, float, np.ndarray]]]:
    """(body mass, per segment (bone, mass, its centre from the bone's head)): cached on the rig."""
    plan = getattr(rig, "_com_plan", None)
    if plan is None:
        plan = (float(sum(seg.mass for seg in rig.segments)), [(seg.bone, float(seg.mass), np.asarray(seg.com) - rig.head[seg.bone]) for seg in rig.segments])
        object.__setattr__(rig, "_com_plan", plan)
    return plan


def forward(rig: Rig, pose: Pose, root_R: np.ndarray | None = None, root_t: np.ndarray | None = None, fingers: bool = True) -> Fk:
    """The world turn and place of every bone. `fingers=False` leaves the fingers out (inverse
    kinematics and balance: they bear no mass and no contact)."""
    root_R = np.eye(3) if root_R is None else root_R
    root_t = rig.head["pelvis"].copy() if root_t is None else root_t
    zero = _ZERO
    pelvis_e = pose.get("pelvis", zero)
    pelvis = euler_matrix(pelvis_e)
    turned = bool(np.any(pelvis_e))
    R: dict[str, np.ndarray] = {}
    p: dict[str, np.ndarray] = {}
    for bone, parent, kind, offset in _plan(rig, fingers):
        local = euler_matrix(pose.get(bone, zero))
        if parent is None:
            R[bone] = root_R @ local
            p[bone] = root_t
            continue
        if kind == 1 and turned:
            local = pelvis.T @ local
        elif kind == 2:
            # The arm hangs from the shoulder: the glenohumeral joint undoes the scapula's turn, so
            # a shrug or a protraction moves the shoulder, not the arm's direction.
            scap = pose.get(parent, zero)
            if scap[0] or scap[1] or scap[2]:
                local = euler_matrix(scap).T @ local
        Rp = R[parent]
        R[bone] = Rp @ local
        p[bone] = p[parent] + Rp @ offset
    return Fk(rig, R, p, pose=pose, root=(root_R, root_t))
