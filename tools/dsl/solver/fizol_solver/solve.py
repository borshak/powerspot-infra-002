"""Solving a key pose: place the body on its contacts, balance it, reach, check (ADR-0009 D4).

Placement. Contacts (soles, knees, shins, palms…) are the body's support. The body is tilted so the
plane through its contact points lies on the floor, then lifted so the lowest contact touches it.
The authored joint angles are never bent to fit: a contact that cannot touch is a diagnostic.

Balance. The centre of mass (segment masses, de Leva) must project inside the support polygon
(convex hull of the contacts on the floor):
- `hinge` moves the pelvis back: the ankles plantarflex until the centre of mass is over the middle of
  the support, so a hip hinge keeps the body over the feet instead of falling forward;
- `balance: auto` lets the solver lean the trunk (pelvis hinge) and adjust the ankles with the least
  change until the centre of mass is inside the support with a margin;
- `balance: check` (default) only checks: a falling key pose is an error;
- `balance: off` skips the check (throws, falls); `dynamic` checks statically for now (ZMP is level L2).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import least_squares

from .diagnostics import Diagnostics
from .keys import Key
from .kinematics import Fk, Pose, forward, rot
from .rig import AXES, Rig

UP = np.array([0.0, 1.0, 0.0])
CONTACT_TOL = 0.02  # m: a contact point this close to the floor carries load
GAP_WARN = 0.02  # m: a declared contact farther than this from the floor is a diagnostic
PENETRATION = 0.02  # m: a body point this far below the floor is an error
AUTO_MARGIN = 0.03  # m: `balance: auto` keeps the centre of mass this far inside the support
JAC_STEP = 0.05  # degrees: finite-difference step of the optimiser


@dataclass
class Placement:
    R: np.ndarray
    t: np.ndarray
    fk: Fk


@dataclass
class Balance:
    com: np.ndarray
    hull: np.ndarray  # (k, 2) x/z, counter-clockwise
    margin: float  # m, positive inside
    centre: np.ndarray  # (2,) x/z: mean of the loaded contact points (smooth, unlike hull vertices)


@dataclass
class SolvedKey:
    key: Key
    pose: Pose
    placement: Placement
    balance: Balance
    support: list[str]  # surfaces carrying load: the contacts plus limbs that reached the floor


def copy_pose(pose: Pose) -> Pose:
    return {bone: euler.copy() for bone, euler in pose.items()}


def _tilt_to_up(n: np.ndarray) -> np.ndarray:
    n = n / np.linalg.norm(n)
    v = np.cross(n, UP)
    s, c = np.linalg.norm(v), float(np.dot(n, UP))
    if s < 1e-9:
        return np.eye(3) if c > 0 else rot("x", 180.0)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx * ((1 - c) / s**2)


def _support_normal(pts: np.ndarray, toward: np.ndarray) -> np.ndarray:
    centred = pts - pts.mean(axis=0)
    n = UP.copy()
    if len(pts) >= 2:
        _, s, vt = np.linalg.svd(centred, full_matrices=False)
        if len(pts) >= 3 and len(s) >= 2 and s[1] > 0.01:
            n = vt[2] if vt.shape[0] > 2 else np.cross(vt[0], vt[1])
        else:  # contacts on a line: keep the body's own up as far as the line allows
            d = vt[0]
            n = UP - np.dot(UP, d) * d
            if np.linalg.norm(n) < 1e-6:
                n = UP.copy()
    n = n / np.linalg.norm(n)
    return -n if np.dot(n, toward) < 0 else n


def place(rig: Rig, pose: Pose, surfaces: list[str], yaw: float = 0.0, anchor_xz: np.ndarray | None = None) -> Placement:
    fk0 = forward(rig, pose)
    pts = np.vstack([fk0.surface(s) for s in surfaces])
    centre = pts.mean(axis=0)
    R = rot("y", yaw) @ _tilt_to_up(_support_normal(pts, fk0.com() - centre))
    target = np.zeros(3) if anchor_xz is None else np.array([anchor_xz[0], 0.0, anchor_xz[1]])
    t = R @ (rig.head["pelvis"] - centre) + target
    fk = forward(rig, pose, R, t)
    lowest = min(float(fk.surface(s)[:, 1].min()) for s in surfaces)
    t = t + np.array([0.0, -lowest, 0.0])
    return Placement(R, t, forward(rig, pose, R, t))


def _hull(points: np.ndarray) -> np.ndarray:
    pts = sorted({(round(float(x), 6), round(float(z), 6)) for x, z in points})
    if len(pts) <= 2:
        return np.array(pts)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return np.array(lower[:-1] + upper[:-1])


def _seg_dist(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    ab = b - a
    k = 0.0 if not ab.any() else float(np.clip(np.dot(p - a, ab) / np.dot(ab, ab), 0, 1))
    return float(np.linalg.norm(p - (a + k * ab)))


def margin(p: np.ndarray, hull: np.ndarray) -> float:
    """Signed distance from p to the support polygon boundary: positive inside, negative outside."""
    if len(hull) == 0:
        return -np.inf
    if len(hull) == 1:
        return -float(np.linalg.norm(p - hull[0]))
    edges = [(hull[i], hull[(i + 1) % len(hull)]) for i in range(len(hull))]
    dist = min(_seg_dist(p, a, b) for a, b in edges)
    if len(hull) < 3:
        return -dist
    inside = all((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) >= 0 for a, b in edges)
    return dist if inside else -dist


def balance_of(fk: Fk, surfaces: list[str]) -> Balance:
    pts = np.vstack([fk.surface(s) for s in surfaces])
    loaded = pts[pts[:, 1] <= CONTACT_TOL]
    hull = _hull(loaded[:, [0, 2]]) if len(loaded) else np.zeros((0, 2))
    com = fk.com()
    centre = loaded[:, [0, 2]].mean(axis=0) if len(loaded) else com[[0, 2]]
    return Balance(com, hull, margin(com[[0, 2]], hull), centre)


@dataclass
class Var:
    """One optimisation variable driving one or more Euler channels with the same value."""

    channels: list[tuple[str, int]]
    weight: float = 1.0
    scale: float = 10.0  # degrees per unit of regularisation
    coupled: list[tuple[str, int, float]] = field(default_factory=list)  # (bone, axis, k): moves by k × the change


def _bounds(rig: Rig, var: Var) -> tuple[float, float]:
    lo, hi = -np.inf, np.inf
    for bone, axis in var.channels:
        blo, bhi = rig.euler_box(bone)[AXES[axis]]
        lo, hi = max(lo, blo), min(hi, bhi)
    return lo, hi


def optimise(rig: Rig, pose: Pose, variables: list[Var], residual) -> Pose:
    bounds = [_bounds(rig, v) for v in variables]
    x0 = np.array([np.clip(pose.get(v.channels[0][0], np.zeros(3))[v.channels[0][1]], lo, hi) for v, (lo, hi) in zip(variables, bounds)])

    def apply(x: np.ndarray) -> Pose:
        p = copy_pose(pose)
        for var, value, start in zip(variables, x, x0):
            for bone, axis in var.channels:
                p.setdefault(bone, np.zeros(3))[axis] = value
            for bone, axis, k in var.coupled:
                p.setdefault(bone, np.zeros(3))[axis] = pose.get(bone, np.zeros(3))[axis] + k * (value - start)
        return p

    def f(x: np.ndarray) -> np.ndarray:
        reg = [np.sqrt(v.weight) * (xi - x0i) / v.scale for v, xi, x0i in zip(variables, x, x0)]
        return np.concatenate([np.atleast_1d(residual(apply(x))), reg])

    lo = np.array([b[0] for b in bounds])
    hi = np.array([b[1] for b in bounds])

    def jac(x: np.ndarray) -> np.ndarray:
        # Central differences with an absolute step in degrees: SciPy's relative step collapses at
        # an angle of exactly 0, where most channels start.
        cols = []
        for i in range(len(x)):
            xp, xm = x.copy(), x.copy()
            xp[i] = min(x[i] + JAC_STEP, hi[i])
            xm[i] = max(x[i] - JAC_STEP, lo[i])
            cols.append((f(xp) - f(xm)) / (xp[i] - xm[i]))
        return np.array(cols).T

    res = least_squares(f, x0, jac=jac, bounds=(lo - 1e-9, hi + 1e-9), xtol=1e-8, ftol=1e-10)
    return apply(res.x)


def _facing(yaw: float) -> np.ndarray:
    return rot("y", yaw) @ np.array([0.0, 0.0, 1.0])


def _soles(surfaces: list[str]) -> bool:
    return any(s.startswith("sole_") for s in surfaces)


def _ankles() -> Var:
    return Var([("ankle_left", 0), ("ankle_right", 0)])


def solve_key(rig: Rig, key: Key, diag: Diagnostics, previous: "SolvedKey | None" = None) -> SolvedKey:
    pose = copy_pose(key.pose)
    where = key.name

    def placed(p: Pose) -> Placement:
        return place(rig, p, key.surfaces, key.turn)

    pose = _settle(rig, key, pose, placed, diag, previous)

    hinge = float(pose.get("pelvis", np.zeros(3))[0])
    if hinge > 0.5 and _soles(key.surfaces):
        facing = _facing(key.turn)

        def over_midfoot(p: Pose) -> float:
            pl = placed(p)
            b = balance_of(pl.fk, key.surfaces)
            return 50.0 * float(np.dot(b.com[[0, 2]] - b.centre, facing[[0, 2]]))

        pelvis_before = placed(pose).fk.p["pelvis"]
        # The legs lean back from the ankles; the hinge grows by as much, so the trunk keeps the
        # angle to the floor the author wrote and only the pelvis travels back.
        legs_back = Var([("ankle_left", 0), ("ankle_right", 0)], coupled=[("pelvis", 0, 1.0)])
        pose = optimise(rig, pose, [legs_back], over_midfoot)
        shift = float(np.dot(placed(pose).fk.p["pelvis"] - pelvis_before, _facing(key.turn)))
        direction = "back" if shift < 0 else "forward"
        diag.info(where, "hinge.centre", f"hinge {hinge:.0f}°: pelvis moved {abs(shift) * 100:.1f} cm {direction} (ankles) to keep the centre of mass over the middle of the feet", shift_m=shift)

    if key.balance == "auto":
        before = balance_of(placed(pose).fk, key.surfaces).margin
        if before < AUTO_MARGIN:

            def keep_inside(p: Pose) -> float:
                b = balance_of(placed(p).fk, key.surfaces)
                return 50.0 * max(0.0, AUTO_MARGIN - b.margin)

            trunk = Var([("pelvis", 0)], weight=1.0)
            adjusted = optimise(rig, pose, [trunk, _ankles()], keep_inside)
            changes = [
                f"{label} {adjusted[b][0] - pose.get(b, np.zeros(3))[0]:+.0f}°"
                for label, b in (("trunk lean (pelvis hinge)", "pelvis"), ("ankles (x)", "ankle_left"))
                if abs(adjusted.get(b, np.zeros(3))[0] - pose.get(b, np.zeros(3))[0]) >= 0.5
            ]
            pose = adjusted
            diag.info(where, "balance.auto", "balance: auto adjusted " + (", ".join(changes) or "nothing"), margin_before_m=before)

    placement = placed(pose)
    support = list(key.surfaces)
    for effector, target in key.reaches:
        pose = _reach(rig, pose, placement, effector, where, diag)
        surface = rig.effector_surface[effector]
        if float(forward(rig, pose, placement.R, placement.t).surface(surface)[:, 1].min()) <= GAP_WARN and surface not in support:
            support.append(surface)  # a hand on the floor carries load
    placement = placed(pose)

    bal = balance_of(placement.fk, support)
    _check(rig, key, placement, bal, diag)
    return SolvedKey(key, pose, placement, bal, support)


# Channels the solver may adjust to keep several contacts on the floor at once (closed chains such
# as hands and knees), unless the phase wrote them itself.
SETTLE_CHANNELS = [("hip", 0), ("shoulder", 0), ("elbow", 0), ("wrist", 0)]


def _contact_heights(fk: Fk, surfaces: list[str]) -> np.ndarray:
    return np.concatenate([fk.surface(s)[:, 1] for s in surfaces])


def _planted(fk: Fk, surfaces: list[str]) -> np.ndarray:
    """Floor positions of the contacts relative to their centroid: what `ground-lock` keeps."""
    xz = np.vstack([fk.surface(s) for s in surfaces])[:, [0, 2]]
    return xz - xz.mean(axis=0)


def _settle(rig: Rig, key: Key, pose: Pose, placed, diag: Diagnostics, previous: "SolvedKey | None" = None) -> Pose:
    """Closed chains: contacts on several limbs must all touch the floor and stay where they were
    planted (`ground-lock` keeps a support in place). The solver adjusts only the joints the phase did
    not write: hips, shoulders, elbows, wrists."""
    regions = {s.rsplit("_", 1)[0] for s in key.surfaces}
    if len(regions) < 2:
        return pose
    held = previous is not None and previous.key.surfaces == key.surfaces
    planted = _planted(previous.placement.fk, key.surfaces) if held else None
    fk = placed(pose).fk
    gap = float(_contact_heights(fk, key.surfaces).max())
    slide = float(np.abs(_planted(fk, key.surfaces) - planted).max()) if held else 0.0
    if gap <= GAP_WARN and slide <= GAP_WARN:
        return pose
    variables = [
        Var([(f"{joint}_left", axis), (f"{joint}_right", axis)])
        for joint, axis in SETTLE_CHANNELS
        if (f"{joint}_left", axis) not in key.authored and (f"{joint}_right", axis) not in key.authored
    ]
    if not variables:
        return pose
    def residual(p: Pose) -> np.ndarray:
        fk = placed(p).fk
        _, body = fk.body_points()
        parts = [200.0 * _contact_heights(fk, key.surfaces), 200.0 * np.minimum(0.0, body[:, 1])]
        if held:
            parts.append(100.0 * (_planted(fk, key.surfaces) - planted).ravel())
        return np.concatenate(parts)

    settled = optimise(rig, pose, variables, residual)
    after = float(_contact_heights(placed(settled).fk, key.surfaces).max())
    changed = [
        f"{bone.removesuffix('_left')}s {settled[bone][axis] - pose.get(bone, np.zeros(3))[axis]:+.0f}°"
        for var in variables
        for bone, axis in var.channels[:1]
        if abs(settled[bone][axis] - pose.get(bone, np.zeros(3))[axis]) >= 0.5
    ]
    fk_after = placed(settled).fk
    slide_after = float(np.abs(_planted(fk_after, key.surfaces) - planted).max()) if held else 0.0
    diag.info(key.name, "contacts.settle", f"kept the contacts planted (gap {gap * 100:.1f} → {after * 100:.1f} cm, slide {slide * 100:.1f} → {slide_after * 100:.1f} cm) by adjusting " + (", ".join(changed) or "nothing"))
    if slide_after > GAP_WARN:
        diag.warning(key.name, "contact.slide", f"planted contacts slide {slide_after * 100:.1f} cm: the written angles move the supports; adjust them or change the contacts", slide_m=slide_after)
    return settled


def _reach(rig: Rig, pose: Pose, placement: Placement, effector: str, where: str, diag: Diagnostics) -> Pose:
    side = "left" if effector.endswith("_left") else "right"
    surface = rig.effector_surface[effector]
    chain = [Var([(f"shoulder_{side}", 0)]), Var([(f"elbow_{side}", 0)], weight=2.0), Var([(f"wrist_{side}", 0)], weight=0.5)] if effector.startswith(("hand_", "fist_")) else []
    if not chain:
        diag.error(where, "unsupported.reach", f"reach with `{effector}`: only hands reach the floor in this solver version")
        return pose

    def to_floor(p: Pose) -> np.ndarray:
        fk = forward(rig, p, placement.R, placement.t)
        _, body = fk.body_points()
        # every point of the palm on the floor (the hand lies flat), nothing of the body below it
        return np.concatenate([200.0 * fk.surface(surface)[:, 1], 200.0 * np.minimum(0.0, body[:, 1])])

    pose = optimise(rig, pose, chain, to_floor)
    miss = float(forward(rig, pose, placement.R, placement.t).surface(surface)[:, 1].min())
    if miss > GAP_WARN:
        diag.warning(where, "reach.miss", f"{effector} stops {miss * 100:.1f} cm above the floor within its range of motion", gap_m=miss)
    return pose


def _check(rig: Rig, key: Key, placement: Placement, bal: Balance, diag: Diagnostics) -> None:
    where = key.name
    fk = placement.fk
    for surface in key.surfaces:
        gap = float(fk.surface(surface)[:, 1].min())
        if gap > GAP_WARN:
            diag.warning(where, "contact.gap", f"contact `{surface}` is {gap * 100:.1f} cm above the floor: the declared contacts do not lie in one plane", gap_m=gap)
    names, pts = fk.body_points()
    below = [(name, float(-y)) for name, y in zip(names, pts[:, 1]) if y < -PENETRATION]
    if below:
        worst = sorted(below, key=lambda item: -item[1])
        listed = ", ".join(f"{name} {depth * 100:.1f} cm" for name, depth in worst[:4])
        diag.error(where, "floor.penetration", f"below the floor: {listed}", points={n: d for n, d in worst})
    if key.balance == "off":
        return
    if bal.margin < 0:
        facing = _facing(key.turn)[[0, 2]]
        ahead = float(np.dot(bal.com[[0, 2]] - bal.centre, facing))
        direction = "forward" if ahead > 0 else "backward"
        hint = "lean the trunk forward (`pelvis: hinge`) or move the knees forward (`ankles: dorsiflex`)" if ahead < 0 else "move the hips back (`pelvis: hinge` keeps them back) or reduce the forward reach"
        diag.error(
            where,
            "balance.fall",
            f"centre of mass is {-bal.margin * 100:.1f} cm outside the support ({direction}): the figure would fall. Fix: {hint}, or write `balance: auto`; `balance: off` only for throws and falls",
            outside_m=-bal.margin,
            direction=direction,
        )
    elif key.balance == "dynamic":
        diag.warning(where, "balance.dynamic", "balance: dynamic is checked statically for now (ZMP is level L2)")
