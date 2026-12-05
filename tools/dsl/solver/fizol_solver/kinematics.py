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


def euler_matrix(e: np.ndarray) -> np.ndarray:
    return rot("x", e[0]) @ rot("z", e[2]) @ rot("y", e[1])


def channel(pose: Pose, bone: str) -> np.ndarray:
    return pose.get(bone, np.zeros(3))


@dataclass
class Fk:
    rig: Rig
    R: dict[str, np.ndarray]
    p: dict[str, np.ndarray]
    flat: frozenset[str] = field(default_factory=frozenset)  # surfaces with `spread` that bear on the floor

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
        body = sum(seg.mass for seg in self.rig.segments)
        acc = sum(seg.mass * self.point(seg.bone, seg.com) for seg in self.rig.segments)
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
        names = [b for b in self.rig.order if not _is_finger(b)]
        pts = [self.p[b] for b in names]
        for bone in self.rig.tips:
            names.append(f"{bone.split('_')[0] == 'wrist' and 'fingertips' or 'toes'}_{bone.split('_')[1]}")
            pts.append(self.tip(bone))
        centre, radius = self.head_centre()
        names.append("head")
        pts.append(centre - np.array([0.0, radius, 0.0]))
        return names, np.array(pts)


def _is_finger(bone: str) -> bool:
    return bone.split("_")[0] in {"thumb", "index", "middle", "ring", "pinky"}


def forward(rig: Rig, pose: Pose, root_R: np.ndarray | None = None, root_t: np.ndarray | None = None) -> Fk:
    root_R = np.eye(3) if root_R is None else root_R
    root_t = rig.head["pelvis"].copy() if root_t is None else root_t
    pelvis = euler_matrix(channel(pose, "pelvis"))
    turned = bool(np.any(channel(pose, "pelvis")))
    R: dict[str, np.ndarray] = {}
    p: dict[str, np.ndarray] = {}
    for bone in rig.order:
        local = euler_matrix(channel(pose, bone))
        parent = rig.parent[bone]
        if parent is None:
            R[bone] = root_R @ local
            p[bone] = root_t
            continue
        if parent == "pelvis" and bone.startswith("hip_") and turned:
            local = pelvis.T @ local
        elif parent.startswith("scapula_"):
            # The arm hangs from the shoulder: the glenohumeral joint undoes the scapula's turn, so
            # a shrug or a protraction moves the shoulder, not the arm's direction.
            local = euler_matrix(channel(pose, parent)).T @ local
        R[bone] = R[parent] @ local
        p[bone] = p[parent] + R[parent] @ (rig.head[bone] - rig.head[parent])
    return Fk(rig, R, p)
