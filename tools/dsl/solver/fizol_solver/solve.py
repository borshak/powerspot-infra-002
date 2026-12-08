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
- `balance: off` skips the check (throws, falls); `dynamic` adds the ZMP check over the frames (timeline).

Props (stage 1). A prop in the hand adds its mass to the centre of mass. `lockout` holds an arm
straight up in the world, whatever the trunk does (the Turkish get-up, the top of a press or a
snatch): the solver sets the shoulder and straightens the elbow. `reach: <prop> floor` moves the arm
that holds the prop until it stands on the floor. A prop is taken from and put down on the floor: at
that key it must stand there.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import least_squares

from . import plant
from .diagnostics import Diagnostics
from .keys import Key
from .aim import PLACE_TOL as AIM_PLACE_TOL, TIP_TOL as AIM_TIP_TOL, aim_arm
from .kinematics import Fk, Pose, forward, rot
from .props import Instance, Placed, grip_point, held, loads
from .rig import AXES, Rig

UP = np.array([0.0, 1.0, 0.0])
CONTACT_TOL = 0.02  # m: a contact point this close to the floor carries load
GAP_WARN = 0.02  # m: a declared contact farther than this from the floor is a diagnostic
PENETRATION = 0.02  # m: a body point this far below the floor is an error
AUTO_MARGIN = 0.03  # m: `balance: auto` keeps the centre of mass this far inside the support
JAC_STEP = 0.05  # degrees: finite-difference step of the optimiser
LOCKOUT_TOL = 5.0  # degrees: a locked-out arm this far from vertical is a diagnostic
LOCKOUT_KEEP = 2.0  # degrees: the previous key's lockout angles are kept if they get this close
LOCKOUT_SEEDS = 6  # grid seeds optimised when looking for a lockout
LEAN_ROUNDS = 4  # lean-then-lock passes when a key also locks an arm out
LEAN_TOL = 0.005  # m: the lean has converged when body and props are this close over the middle of the feet
TOGETHER_TOL = 0.02  # m: two hands on one handle this far from their grips is a diagnostic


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
    props: list[Placed] = field(default_factory=list)  # props in the hands at this key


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


def _support_normal(pts: np.ndarray, toward: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
    """The floor's normal in the body frame, and the line's direction when the contacts lie on one."""
    centred = pts - pts.mean(axis=0)
    n, line = UP.copy(), None
    if len(pts) >= 2:
        _, s, vt = np.linalg.svd(centred, full_matrices=False)
        if len(pts) >= 3 and len(s) >= 2 and s[1] > max(0.01, LINE_RATIO * s[0]):
            n = vt[2] if vt.shape[0] > 2 else np.cross(vt[0], vt[1])
        else:  # contacts on a line: the body may still turn about it
            line = vt[0]
            n = UP - np.dot(UP, line) * line
            if np.linalg.norm(n) < 1e-6:
                n, line = UP.copy(), None
    n = n / np.linalg.norm(n)
    return (-n if np.dot(n, toward) < 0 else n), line


def _axis_angle(axis: np.ndarray, deg: float) -> np.ndarray:
    a = axis / np.linalg.norm(axis)
    k = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    t = np.radians(deg)
    return np.eye(3) + np.sin(t) * k + (1 - np.cos(t)) * k @ k


LINE_RATIO = 0.08  # contacts this much narrower than long lie on a line (the balls of both feet, turned out)
PIVOT_MAX = 60.0  # degrees: a body on a line of contacts turns about it at most this far


def _pivot(R: np.ndarray, line: np.ndarray, offset: np.ndarray, target: np.ndarray | None = None) -> np.ndarray:
    """On a line of contacts (the balls of the feet, the heels) nothing holds the body upright: it
    turns about the line until the centre of mass is right above it, as a person rising onto the toes
    leans in. `offset` is the centre of mass from the line's centre, in the body frame; `target`, in
    the world, a floor point the centre of mass should stand over instead (the middle of the toes)."""
    axis = R @ line
    axis[1] = 0.0
    if np.linalg.norm(axis) < 1e-6:
        return R
    axis /= np.linalg.norm(axis)
    across = np.cross(axis, UP)
    v = R @ offset
    if target is not None:
        v = v - np.dot(target, across) * across  # measured from the target, not from the line
    v = v - np.dot(v, axis) * axis
    angle = float(np.degrees(np.arctan2(np.dot(v, across), np.dot(v, UP))))
    for sign in (1.0, -1.0):
        turned = _axis_angle(axis, sign * angle)
        if abs(float(np.dot(turned @ v, across))) < 1e-6:
            return _axis_angle(axis, float(np.clip(sign * angle, -PIVOT_MAX, PIVOT_MAX))) @ R
    return R


def place(rig: Rig, pose: Pose, surfaces: list[str], yaw: float = 0.0, anchor_xz: np.ndarray | None = None, loads_of=None) -> Placement:
    """`loads_of(fk)`: held props as (fraction of body mass, point) — they count when the body turns
    about a line of contacts."""
    fk0 = forward(rig, pose)
    pts = np.vstack([fk0.surface(s) for s in surfaces])
    centre = pts.mean(axis=0)
    com0 = fk0.com(loads_of(fk0) if loads_of else ())
    normal, line = _support_normal(pts, com0 - centre)
    R = rot("y", yaw) @ _tilt_to_up(normal)
    if line is not None:
        R = _pivot(R, line, com0 - centre)
        if any(rig.surfaces[s].spread for s in surfaces):
            # the toes lie flat ahead of the line: stand over the middle of the whole footprint
            fk1 = forward(rig, pose, R, R @ (rig.head["pelvis"] - centre))
            foot = np.vstack([fk1.footprint(s) for s in surfaces])
            R = _pivot(R, line, com0 - centre, foot.mean(axis=0) * np.array([1.0, 0.0, 1.0]))
    target = np.zeros(3) if anchor_xz is None else np.array([anchor_xz[0], 0.0, anchor_xz[1]])
    t = R @ (rig.head["pelvis"] - centre) + target
    fk = forward(rig, pose, R, t)
    lowest = min(float(fk.surface(s)[:, 1].min()) for s in surfaces)
    t = t + np.array([0.0, -lowest, 0.0])
    return Placement(R, t, flat_on(forward(rig, pose, R, t), surfaces))


def flat_on(fk: Fk, surfaces: list[str]) -> Fk:
    """Marks the contacts that lie flat ahead of themselves (the toes) as bearing on the floor."""
    fk.flat = frozenset(s for s in surfaces if fk.rig.surfaces[s].spread)
    return fk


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


def balance_of(fk: Fk, surfaces: list[str], extra: list[tuple[float, np.ndarray]] = ()) -> Balance:
    """`extra`: held props as (fraction of body mass, point) — they move the centre of mass."""
    pts = np.vstack([fk.footprint(s) for s in surfaces])
    loaded = pts[pts[:, 1] <= CONTACT_TOL]
    hull = _hull(loaded[:, [0, 2]]) if len(loaded) else np.zeros((0, 2))
    com = fk.com(extra)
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


def optimise(rig: Rig, pose: Pose, variables: list[Var], residual, max_nfev: int | None = None) -> Pose:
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

    res = least_squares(f, x0, jac=jac, bounds=(lo - 1e-9, hi + 1e-9), xtol=1e-8, ftol=1e-10, max_nfev=max_nfev)
    return apply(res.x)


def _facing(yaw: float) -> np.ndarray:
    return rot("y", yaw) @ np.array([0.0, 0.0, 1.0])


def _soles(surfaces: list[str]) -> bool:
    return any(s.startswith("sole_") for s in surfaces)


def _ankles(*coupled: tuple[str, int, float]) -> Var:
    """Both ankles move by the same amount, each from its own angle: in a split stance they differ."""
    return Var([("ankle_left", 0)], coupled=[("ankle_right", 0, 1.0), *coupled])


def held_props(fk: Fk, key: Key, instances: dict[str, Instance]) -> list[Placed]:
    return [held(fk, instances[name], carry) for name, carry in key.carries.items() if name in instances]


def solve_key(rig: Rig, key: Key, diag: Diagnostics, previous: "SolvedKey | None" = None, instances: dict[str, Instance] | None = None, history: "list[SolvedKey] | None" = None) -> SolvedKey:
    pose = copy_pose(key.pose)
    where = key.name
    instances = instances or {}

    def key_loads(fk: Fk) -> list[tuple[float, np.ndarray]]:
        return loads(rig, held_props(fk, key, instances))

    def placed(p: Pose) -> Placement:
        return place(rig, p, key.surfaces, key.turn, loads_of=key_loads)

    def bal(fk: Fk, surfaces: list[str] | None = None) -> Balance:
        return balance_of(fk, surfaces or key.surfaces, loads(rig, held_props(fk, key, instances)))

    def lock(p: Pose) -> Pose:
        for limb in key.lockouts:
            carried = previous.pose if previous is not None and limb in previous.key.lockouts else None
            p = _lockout(rig, p, placed, limb, carried)
        return p

    def aimed(p: Pose, report: bool = False) -> Pose:
        """Weapons placed and pointed (`aim:`): the holding arm turns, the body's place is the key's."""
        for name, aim in key.aims.items():
            if name not in instances or name not in key.carries or instances[name].spec.shape != "shaft":
                continue
            pl = placed(p)
            before = previous.pose if previous is not None else None
            result = aim_arm(rig, p, pl.R, pl.t, instances[name], key.carries[name], aim, before)
            p = result.pose
            if report and result.place_miss > AIM_PLACE_TOL:
                diag.warning(where, "aim.reach", f"`{name}`: the grip stays {result.place_miss * 100:.1f} cm from where it is aimed: the arm cannot get there (a shorter reach, or another way)", miss_m=result.place_miss)
            if report and result.tip_off > AIM_TIP_TOL:
                diag.warning(where, "aim.tip", f"`{name}` points {result.tip_off:.0f}° off its way: the wrist and the forearm cannot turn it further (another `at`, or turn the trunk)", off_deg=result.tip_off)
        return p

    pose = aimed(pose)
    pose = _settle(rig, key, pose, placed, diag, previous)
    if key.weight:
        pose = _weight_over(rig, key, pose, placed, diag, previous)
    for name, carry in key.carries.items():
        if len(carry.hands) == 2 and name in instances:
            pose = _together(rig, pose, placed, instances[name], carry)
    pose = lock(pose)
    # contacts first (planted limbs where they stood, all of them flat on the floor), then balance
    # within them; a last pass below takes up what balance moved
    history_ = history if history is not None else ([previous] if previous else [])
    pose, _ = _plant_key(rig, key, pose, placed, history_, Diagnostics(), key_loads)

    hinge = float(pose.get("pelvis", np.zeros(3))[0])
    lean = key.balance == "dynamic" and hinge <= 0.5 and not key.weight  # `weight:` has placed it already
    if (hinge > 0.5 or lean) and _soles(key.surfaces):
        facing = _facing(key.turn)

        def over_midfoot(p: Pose) -> float:
            pl = placed(p)
            b = bal(pl.fk)
            return 50.0 * float(np.dot(b.com[[0, 2]] - b.centre, facing[[0, 2]]))

        pelvis_before = placed(pose).fk.p["pelvis"]
        # The legs lean back from the ankles; the hinge grows by as much, so the trunk keeps the
        # angle to the floor the author wrote and only the pelvis travels back.
        # In a swing or a snatch (`dynamic`) the body leans against the bell the same way: the whole
        # figure tilts at the ankles until body and bell together are over the middle of the feet.
        legs_back = _ankles(*([] if lean else [("pelvis", 0, 1.0)]))
        # A lockout turns the arm back to the vertical after the body tilts, which moves the centre of
        # mass again: lean and lock until they agree.
        for _ in range(LEAN_ROUNDS if key.lockouts else 1):
            pose = lock(optimise(rig, pose, [legs_back], over_midfoot))
            if abs(over_midfoot(pose)) < 50.0 * LEAN_TOL:
                break
        shift = float(np.dot(placed(pose).fk.p["pelvis"] - pelvis_before, _facing(key.turn)))
        direction = "back" if shift < 0 else "forward"
        if lean:
            diag.info(where, "balance.lean", f"balance: dynamic leaned the body {abs(shift) * 100:.1f} cm {direction} (ankles) to keep body and props over the middle of the feet", shift_m=shift)
        else:
            diag.info(where, "hinge.centre", f"hinge {hinge:.0f}°: pelvis moved {abs(shift) * 100:.1f} cm {direction} (ankles) to keep the centre of mass over the middle of the feet", shift_m=shift)

    if key.balance == "auto":
        before = bal(placed(pose).fk).margin
        if before < AUTO_MARGIN:

            def keep_inside(p: Pose) -> float:
                b = bal(placed(p).fk)
                return 50.0 * max(0.0, AUTO_MARGIN - b.margin)

            trunk = Var([("pelvis", 0)], weight=1.0)
            adjusted = optimise(rig, pose, [trunk, _ankles()], keep_inside)
            changes = [
                f"{label} {adjusted[b][0] - pose.get(b, np.zeros(3))[0]:+.0f}°"
                for label, b in (("trunk lean (pelvis hinge)", "pelvis"), ("ankles (x)", "ankle_left"))
                if abs(adjusted.get(b, np.zeros(3))[0] - pose.get(b, np.zeros(3))[0]) >= 0.5
            ]
            pose = lock(adjusted)
            diag.info(where, "balance.auto", "balance: auto adjusted " + (", ".join(changes) or "nothing"), margin_before_m=before)

    if key.aims:
        pose = aimed(pose, report=True)  # the trunk may have moved under balance: aim again
    placement = placed(pose)
    support = list(key.surfaces)
    for name in key.prop_reaches:
        pose = _reach_prop(rig, pose, placement, key, instances[name], where, diag)
    for effector, target in key.reaches:
        pose = _reach(rig, pose, placement, effector, where, diag)
        surface = rig.effector_surface[effector]
        if float(forward(rig, pose, placement.R, placement.t).surface(surface)[:, 1].min()) <= GAP_WARN and surface not in support:
            support.append(surface)  # a hand on the floor carries load
    pose, planted_at = _plant_key(rig, key, pose, placed, history_, diag, key_loads)
    placement = planted_at or placed(pose)

    props = held_props(placement.fk, key, instances)
    balance = balance_of(placement.fk, support, loads(rig, props))
    _check(rig, key, placement, balance, diag)
    _check_props(rig, key, placement, props, previous, diag)
    return SolvedKey(key, pose, placement, balance, support, props)


def anchored_key(rig: Rig, key: Key, pose: Pose, R: np.ndarray, t: np.ndarray, support: list[str], instances: dict[str, Instance] | None = None) -> SolvedKey:
    """A key solved before (anchors.py), taken as it was: its pose and the body's place, not solved again."""
    placement = Placement(R, t, flat_on(forward(rig, pose, R, t), key.surfaces))
    props = held_props(placement.fk, key, instances or {})
    return SolvedKey(key, pose, placement, balance_of(placement.fk, support, loads(rig, props)), list(support), props)


def _on_a_line(fk: Fk, surfaces: list[str]) -> bool:
    pts = np.vstack([fk.surface(s) for s in surfaces])
    return len(pts) >= 2 and _support_normal(pts, UP)[1] is not None


LAND_SNAP = 0.15  # m: a limb that comes down this close to where it stood before lands there


def _plant_key(rig: Rig, key: Key, pose: Pose, placed, history: "list[SolvedKey]", diag: Diagnostics, loads_of=None) -> "tuple[Pose, Placement | None]":
    """Feet and hands that stood on the floor at the previous key and still do keep their arrangement
    (plant.py): the previous arrangement is laid onto the current contacts and each limb reaches it.
    A limb that comes back down near where it stood, while the others have not moved, lands there: a
    foot put back beside the other stands where it stood before the step."""
    previous = history[-1] if history else None
    limbs = [s for s in key.surfaces if plant.plantable(rig, s)]
    if not limbs:
        return pose, None
    same_turn = previous is not None and previous.key.turn == key.turn
    pl = placed(pose)

    def points_of(surfaces: list[str]) -> list[tuple[str, tuple]]:
        return [(rig.surfaces[x].bone, tuple(np.round(q, 6))) for x in surfaces for q in rig.surfaces[x].points]

    # points that stood on the floor at the previous key and still do (the ball of the foot is in the
    # sole and in the toes: the heel may rise, the ball stays)
    kept_points = [pt for pt in dict.fromkeys(points_of(limbs)) if same_turn and pt in set(points_of([x for x in previous.key.surfaces if plant.plantable(rig, x)]))]
    targets: dict[str, np.ndarray] = {}
    shared: list[str] = []
    if len(kept_points) >= 2:
        before = np.array([previous.placement.fk.point(bone, np.array(q)) for bone, q in kept_points])
        now = np.array([pl.fk.point(bone, np.array(q)) for bone, q in kept_points])
        R, shift = plant.lay_onto(before, now)
        spot = {pt: plant.on_floor((p @ R.T)[None] + shift)[0] for pt, p in zip(kept_points, before)}
        for x in limbs:
            pts = points_of([x])
            if any(pt in spot for pt in pts):
                current = pl.fk.surface(x)
                targets[x] = np.array([spot[pt] if pt in spot else plant.down_anywhere(current[i : i + 1])[0] for i, pt in enumerate(pts)])
                shared.append(x)
    # a foot put back down (a sole, the toes) may land where it stood before the step
    landing = [x for x in limbs if x not in shared and same_turn and rig.surfaces[x].bone.startswith("ankle_") and x.startswith(("sole_", "toes_"))]
    now = np.vstack([pl.fk.surface(x) for x in shared]) if shared else np.zeros((0, 3))
    for s in landing if shared else []:
        # the latest key where it stood, with the shared limbs planted all the way from there to here
        for past in reversed(history[:-1]):
            if past.key.turn != key.turn or not all(r in past.key.surfaces for r in shared):
                break
            if s in past.key.surfaces:
                R, shift = plant.lay_onto(np.vstack([past.placement.fk.surface(r) for r in shared]), now)
                spot_s = plant.on_floor((past.placement.fk.surface(s) @ R.T) + shift)
                if float(np.linalg.norm((pl.fk.surface(s) - spot_s)[:, [0, 2]], axis=1).max()) <= LAND_SNAP:
                    targets[s] = spot_s
                break
    # every limb on the floor lies flat on it where it is, unless it has a place to keep
    targets.update({s: plant.down_anywhere(pl.fk.surface(s)) for s in limbs if s not in targets})
    off = plant.off_target(pl.fk, targets)
    if off <= plant.PLANT_TOL and not key.weight and not _on_a_line(pl.fk, key.surfaces):
        return pose, None
    # the limbs and the body's place together (whole-body inverse kinematics): the limbs alone may
    # not be long enough from where the written angles put the pelvis
    resting = [s for s in key.surfaces if not plant.plantable(rig, s)]
    over = [s for s in key.weight if s in key.surfaces]
    if not over and _on_a_line(pl.fk, key.surfaces):
        over = list(key.surfaces)  # on a line of contacts (the balls of the feet) the body leans in over it
    planted, R, t = plant.solve_body(rig, pose, pl.R, pl.t, targets, resting, over=over, loads_of=loads_of, lockouts=key.lockouts)
    fk = forward(rig, planted, R, t)
    after = plant.off_target(fk, targets)
    diag.info(key.name, "contacts.plant", f"laid {', '.join(targets)} flat on the floor where they stand ({off * 100:.1f} → {after * 100:.1f} cm off) by moving the limbs and the body", before_m=off, after_m=after)
    if after > GAP_WARN:
        diag.warning(key.name, "contact.slide", f"planted contacts stay {after * 100:.1f} cm from where they stood: the limbs cannot reach; change the angles or the contacts", slide_m=after)
    over = [s for s in key.weight if s in key.surfaces]  # judged only where the author asked for it
    if over:
        miss = float(np.linalg.norm(fk.com(loads_of(fk) if loads_of else ())[[0, 2]] - _weight_centre(fk, over)))
        if miss > WEIGHT_TOL:
            diag.warning(key.name, "weight.miss", f"the centre of mass stays {miss * 100:.1f} cm from the middle of {', '.join(over)}: the body cannot carry it further on these contacts", miss_m=miss)
    return planted, Placement(R, t, flat_on(fk, key.surfaces))


# Channels the solver may adjust to keep several contacts on the floor at once (closed chains such
# as hands and knees), unless the phase wrote them itself.
SETTLE_CHANNELS = [("hip", 0), ("shoulder", 0), ("elbow", 0), ("wrist", 0)]
# A pelvis turned over planted feet moves one hip forward and the other back: each leg follows on its
# own (hip, knee, ankle; the hip and ankle also sideways), and even a small slide is taken up.
TWIST_LEGS = [("hip", 0), ("hip", 2), ("knee", 0), ("ankle", 0), ("ankle", 2)]
TWIST_MIN = 0.5  # degrees of pelvis twist that make the legs settle one by one
SLIDE_TWIST = 0.003  # m: with a twisted pelvis, planted feet are kept to this
TWIST_NFEV = 12  # optimiser steps for the legs under a twisted pelvis: millimetres, not microns


def _contact_heights(fk: Fk, surfaces: list[str]) -> np.ndarray:
    return np.concatenate([fk.surface(s)[:, 1] for s in surfaces])


def _planted(fk: Fk, surfaces: list[str]) -> np.ndarray:
    """Floor positions of the contacts relative to their centroid: what `ground-lock` keeps."""
    xz = np.vstack([fk.surface(s) for s in surfaces])[:, [0, 2]]
    return xz - xz.mean(axis=0)


WEIGHT_LEGS = [("hip", 0), ("hip", 1), ("hip", 2), ("knee", 0), ("ankle", 0), ("ankle", 2)]
WEIGHT_ANKLE = [("ankle", 0), ("ankle", 2)]
WEIGHT_STIFF = 4.0  # the legs move as little as they can: the weight shifts, the figure does not fold
WEIGHT_TOL = 0.02  # m: the centre of mass this far from the middle of the `weight:` contacts is a diagnostic


def _weight_centre(fk: Fk, weight: list[str]) -> np.ndarray:
    """Floor point the weight goes over: the middle of the named contacts, each counted once (a sole
    and the ball of the other foot: halfway between them, not pulled to the one with more points)."""
    return np.mean([fk.surface(s)[:, [0, 2]].mean(axis=0) for s in weight], axis=0)


def weight_channels(key: Key) -> list[tuple[str, int]]:
    """The leg channels `weight:` may move at this key, of those the step did not write. Standing on
    the weight's contacts alone (one foot), the body leans over them at the ankle, as a person
    balancing on one leg does; with other contacts too, the legs carry the pelvis over them."""
    alone = set(key.surfaces) <= set(key.weight)
    sides = {s.rsplit("_", 1)[1] for s in key.weight} if alone else {"left", "right"}
    channels = WEIGHT_ANKLE if alone else WEIGHT_LEGS
    return [(f"{joint}_{side}", axis) for joint, axis in channels for side in ("left", "right") if side in sides and (f"{joint}_{side}", axis) not in key.authored]


def _weight_over(rig: Rig, key: Key, pose: Pose, placed, diag: Diagnostics, previous: "SolvedKey | None" = None) -> Pose:
    """`weight: foot_left` (0.3): the legs move until the centre of mass stands over the middle of the
    named contacts — the pelvis travels over the lead foot before a kick — while every contact stays on
    the floor and, if it was planted at the previous key, where it was. Only leg channels the step did
    not write move, each leg on its own."""
    if not set(key.weight) <= set(key.surfaces):
        diag.error(key.name, "weight.contact", "`weight:` names contacts the step does not stand on: add them to `ground-lock`")
        return pose
    # Points of the body on the floor at the previous key and at this one (the ball of the foot is in
    # `feet` and in `toes`): they stay where they were, relative to the contacts the weight goes over.
    keep: list[tuple[str, np.ndarray]] = []
    if previous is not None:
        before = [(rig.surfaces[x].bone, q) for x in previous.key.surfaces for q in rig.surfaces[x].points]
        keep = [(rig.surfaces[x].bone, q) for x in key.surfaces for q in rig.surfaces[x].points if any(rig.surfaces[x].bone == bb and np.allclose(q, bq) for bb, bq in before)]

    def kept(fk: Fk) -> np.ndarray:
        over = _weight_centre(fk, key.weight)
        return np.array([fk.point(bone, q)[[0, 2]] for bone, q in keep]) - over

    target_before = kept(previous.placement.fk) if keep else None
    variables = [Var([channel], weight=WEIGHT_STIFF) for channel in weight_channels(key)]
    if not variables:
        diag.warning(key.name, "weight.miss", "`weight:` has no leg joint left to move: the step writes them all")
        return pose

    def residual(p: Pose) -> np.ndarray:
        fk = placed(p).fk
        over = _weight_centre(fk, key.weight)
        com = fk.com(())[[0, 2]]
        _, body = fk.body_points()
        parts = [100.0 * (com - over), 200.0 * _contact_heights(fk, key.surfaces), 200.0 * np.minimum(0.0, body[:, 1])]
        if target_before is not None:
            parts.append(100.0 * (kept(fk) - target_before).ravel())
        return np.concatenate(parts)

    moved = optimise(rig, pose, variables, residual)
    fk = placed(moved).fk
    return moved  # the miss is judged after the whole-body solve (_plant_key)


def _settle(rig: Rig, key: Key, pose: Pose, placed, diag: Diagnostics, previous: "SolvedKey | None" = None) -> Pose:
    """Closed chains: contacts on several limbs must all touch the floor and stay where they were
    planted (`ground-lock` keeps a support in place). The solver adjusts only the joints the phase did
    not write: hips, shoulders, elbows, wrists."""
    regions = {s.rsplit("_", 1)[0] for s in key.surfaces}
    twisted = abs(float(pose.get("pelvis", np.zeros(3))[1])) >= TWIST_MIN
    if len(regions) < 2 and not (twisted and len(key.surfaces) >= 2):
        return pose
    held = previous is not None and previous.key.surfaces == key.surfaces
    planted = _planted(previous.placement.fk, key.surfaces) if held else None
    fk = placed(pose).fk
    gap = float(_contact_heights(fk, key.surfaces).max())
    slide = float(np.abs(_planted(fk, key.surfaces) - planted).max()) if held else 0.0
    if gap <= GAP_WARN and slide <= (SLIDE_TWIST if twisted else GAP_WARN):
        return pose
    legs = {joint for joint, _ in TWIST_LEGS} if twisted else set()
    variables = [
        Var([(f"{joint}_left", axis), (f"{joint}_right", axis)])
        for joint, axis in SETTLE_CHANNELS
        if joint not in legs and (f"{joint}_left", axis) not in key.authored and (f"{joint}_right", axis) not in key.authored
    ] + [
        Var([(f"{joint}_{side}", axis)])
        for joint, axis in (TWIST_LEGS if twisted else [])
        for side in ("left", "right")
        if (f"{joint}_{side}", axis) not in key.authored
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

    settled = optimise(rig, pose, variables, residual, max_nfev=TWIST_NFEV if twisted else None)
    after = float(_contact_heights(placed(settled).fk, key.surfaces).max())
    changed = [
        f"{bone.removesuffix('_left') + 's' if len(var.channels) > 1 else bone} {settled[bone][axis] - pose.get(bone, np.zeros(3))[axis]:+.0f}°"
        for var in variables
        for bone, axis in var.channels[:1]
        if abs(settled[bone][axis] - pose.get(bone, np.zeros(3))[axis]) >= 0.5
    ]
    fk_after = placed(settled).fk
    slide_after = float(np.abs(_planted(fk_after, key.surfaces) - planted).max()) if held else 0.0
    diag.info(key.name, "contacts.settle", f"kept the contacts planted (gap {gap * 100:.1f} → {after * 100:.1f} cm, slide {slide * 100:.1f} → {slide_after * 100:.1f} cm) by adjusting " + (", ".join(changed) or "nothing"))
    return settled  # a slide left here is taken up by planting (_plant_key), which reports what it cannot


def _reach(rig: Rig, pose: Pose, placement: Placement, effector: str, where: str, diag: Diagnostics) -> Pose:
    side = "left" if effector.endswith("_left") else "right"
    surface = rig.effector_surface[effector]
    chain = [Var([(f"shoulder_{side}", 0)]), Var([(f"elbow_{side}", 0)], weight=2.0), Var([(f"wrist_{side}", 0)], weight=0.5)] if effector.startswith(("hand_", "fist_")) else []
    if not chain:
        diag.error(where, "unsupported.reach", f"reach with `{effector}`: only hands reach the floor in this solver version")
        return pose

    def to_floor(p: Pose) -> np.ndarray:
        fk = flat_on(forward(rig, p, placement.R, placement.t, fingers=False), list(placement.fk.flat))
        _, body = fk.body_points()
        # every point of the palm on the floor (the hand lies flat), nothing of the body below it
        return np.concatenate([200.0 * fk.surface(surface)[:, 1], 200.0 * np.minimum(0.0, body[:, 1])])

    pose = optimise(rig, pose, chain, to_floor)
    miss = float(forward(rig, pose, placement.R, placement.t).surface(surface)[:, 1].min())
    if miss > GAP_WARN:
        diag.warning(where, "reach.miss", f"{effector} stops {miss * 100:.1f} cm above the floor within its range of motion", gap_m=miss)
    return pose


def _lockout(rig: Rig, pose: Pose, placed, limb: str, carried: Pose | None = None) -> Pose:
    """The arm straight up in the world: the elbow straightens, the shoulder turns (flexion and
    abduction) until the wrist is right above the shoulder.

    Several shoulder angles do that (up in front, up through the side). When the previous key locked
    the same arm, its angles are tried first, so the arm stays up between the keys instead of swinging
    from one solution to another. Otherwise the search starts from the best seeds of a coarse grid
    (an arm hanging straight down gives the optimiser no gradient), and of the solutions that get
    vertical the one closest to where the arm comes from wins: a press from the rack goes up in front."""
    shoulder, elbow, wrist = rig.limbs[limb]
    pose = copy_pose(pose)
    pose.setdefault(elbow, np.zeros(3))[0] = 0.0

    def off_vertical(p: Pose) -> np.ndarray:
        fk = placed(p).fk
        d = fk.p[wrist] - fk.p[shoulder]
        return 100.0 * (d / np.linalg.norm(d) - UP)

    variables = [Var([(shoulder, 0)], weight=0.01), Var([(shoulder, 2)], weight=0.01)]
    if carried is not None and shoulder in carried:
        start = copy_pose(pose)
        start[shoulder] = carried[shoulder].copy()
        kept = optimise(rig, start, variables, off_vertical)
        if lockout_error(placed(kept).fk, rig, limb) < LOCKOUT_KEEP:
            return kept

    box = rig.euler_box(shoulder)
    grid = [(x, z) for x in np.linspace(*box["x"], 7) for z in np.linspace(*box["z"], 7)]

    def seeded(x: float, z: float) -> Pose:
        p = copy_pose(pose)
        p.setdefault(shoulder, np.zeros(3))[[0, 2]] = (x, z)
        return p

    origin = pose.get(shoulder, np.zeros(3))[[0, 2]]
    seeds = sorted((seeded(x, z) for x, z in grid), key=lambda p: float(np.sum(off_vertical(p) ** 2)))[:LOCKOUT_SEEDS]
    solutions = [optimise(rig, seed, variables, off_vertical) for seed in seeds]
    vertical = [p for p in solutions if lockout_error(placed(p).fk, rig, limb) < LOCKOUT_KEEP] or solutions[:1]
    return min(vertical, key=lambda p: float(np.abs(p[shoulder][[0, 2]] - origin).sum()))


def lockout_error(fk: Fk, rig: Rig, limb: str) -> float:
    """Degrees between the limb (shoulder → wrist) and the vertical."""
    shoulder, _, wrist = rig.limbs[limb]
    d = fk.p[wrist] - fk.p[shoulder]
    return float(np.degrees(np.arccos(np.clip(np.dot(d / np.linalg.norm(d), UP), -1.0, 1.0))))


def _arms(sides: tuple[str, ...]) -> list[Var]:
    """The arm channels that move a held prop: shoulder flexion and adduction, elbow, wrist."""
    out = []
    for side in sides:
        out += [Var([(f"shoulder_{side}", 0)]), Var([(f"shoulder_{side}", 2)], weight=0.5), Var([(f"elbow_{side}", 0)], weight=2.0), Var([(f"wrist_{side}", 0)], weight=0.5)]
    return out


def _apart(fk: Fk, spec, carry) -> np.ndarray:
    """Two hands on one handle: how far the grips are from side by side, `handSpacing` apart (metres)."""
    left, right = grip_point(fk, "hand_left"), grip_point(fk, "hand_right")
    lateral = fk.R["pelvis"] @ np.array([1.0, 0.0, 0.0])  # the body's left
    return (left - right) - spec.spacing[carry.hold] * lateral


def _together(rig: Rig, pose: Pose, placed, instance: Instance, carry) -> Pose:
    """Both hands on one handle: the arms close in until the grips sit side by side; the point between
    them stays where the written angles put it. Channels the author wrote are kept only as a start."""
    start = placed(pose).fk
    middle = (grip_point(start, "hand_left") + grip_point(start, "hand_right")) / 2

    def residual(p: Pose) -> np.ndarray:
        fk = placed(p).fk
        mid = (grip_point(fk, "hand_left") + grip_point(fk, "hand_right")) / 2
        return np.concatenate([300.0 * _apart(fk, instance.spec, carry), 30.0 * (mid - middle)])

    return optimise(rig, pose, _arms(("left", "right")), residual)


def _reach_prop(rig: Rig, pose: Pose, placement: Placement, key: Key, instance: Instance, where: str, diag: Diagnostics) -> Pose:
    """`reach: <prop> floor`: the arm (or both arms) holding the prop lowers it until it stands on the floor."""
    carry = key.carries[instance.name]
    sides = tuple(hand.rsplit("_", 1)[1] for hand in carry.hands)
    chain = _arms(sides) if len(sides) == 2 else [Var([(f"shoulder_{sides[0]}", 0)]), Var([(f"elbow_{sides[0]}", 0)], weight=2.0), Var([(f"wrist_{sides[0]}", 0)], weight=0.5)]

    def to_floor(p: Pose) -> np.ndarray:
        fk = flat_on(forward(rig, p, placement.R, placement.t, fingers=False), list(placement.fk.flat))
        _, body = fk.body_points()
        parts = [[200.0 * held(fk, instance, carry).bottom], 200.0 * np.minimum(0.0, body[:, 1])]
        if len(sides) == 2:
            parts.append(300.0 * _apart(fk, instance.spec, carry))
        return np.concatenate(parts)

    pose = optimise(rig, pose, chain, to_floor)
    miss = held(forward(rig, pose, placement.R, placement.t), instance, carry).bottom
    if miss > GAP_WARN:
        diag.warning(where, "reach.miss", f"`{instance.name}` stops {miss * 100:.1f} cm above the floor within the arm's range of motion", gap_m=miss)
    return pose


def _check_props(rig: Rig, key: Key, placement: Placement, props: list[Placed], previous: "SolvedKey | None", diag: Diagnostics) -> None:
    where = key.name
    for limb in key.lockouts:
        off = lockout_error(placement.fk, rig, limb)
        if off > LOCKOUT_TOL:
            diag.warning(where, "lockout.miss", f"`lockout: {limb}` stays {off:.0f}° off vertical within the shoulder's range of motion", off_deg=off)
    for p in props:
        carry = key.carries.get(p.name)
        if carry is not None and len(carry.hands) == 2:
            off = float(np.linalg.norm(_apart(placement.fk, p.spec, carry)))
            if off > TOGETHER_TOL:
                diag.warning(where, "prop.hands-apart", f"both hands hold `{p.name}` but the grips are {off * 100:.1f} cm from side by side on the handle within the arms' range of motion", off_m=off)
    for p in props:
        if p.bottom < -PENETRATION:
            diag.error(where, "floor.penetration", f"below the floor: {p.name} {-p.bottom * 100:.1f} cm", points={p.name: -p.bottom})
    if previous is None:
        return
    # A prop changes hands with the floor only where it stands on it: taken where it lies, put down
    # where it is. Anything else would leave it hanging in the air.
    now = {p.name: p for p in props}
    before = {p.name: p for p in previous.props}
    for name, p in now.items():
        if name not in before and p.bottom > GAP_WARN:
            diag.error(where, "prop.float", f"`{name}` is taken from the floor but is {p.bottom * 100:.1f} cm above it here: add `reach: {name} floor`", gap_m=p.bottom)
    for name, p in before.items():
        if name not in now and p.bottom > GAP_WARN:
            diag.error(where, "prop.float", f"`{name}` is put down {p.bottom * 100:.1f} cm above the floor: lower it with `reach: {name} floor` in the step before", gap_m=p.bottom)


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
    if key.balance in ("off", "dynamic"):
        return  # `dynamic`: the zero moment point over the step's frames is checked instead (dynamics.py)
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

