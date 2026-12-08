"""Props in the hands (ADR-0009 D9, stage 1): where a held prop is, what it weighs, how it is drawn.

The prop registry (`registry/props/*.json`) gives the geometry and the holds. A held prop is rigid in
the hand: its body centre sits at the hold's offset from the hand's grip point (rig `hand.grip`), in
the hand's frame, and its +Y axis points from the body to the grip (the handle is in the hand). A prop
that no hand holds stands upright on the floor, where a hand last put it or will first take it.

Geometry is generic so the solver and the renderers do not know what a kettlebell is: a `sphere`
body (mass centre, floor contact) and a `loop` handle (drawn only); or a `shaft` (a stick, a blade):
rigid lines from the grip along the weapon, its mass centre on the line, turned in the hand by the
hold (`axis` and `edge` named by the parts of the hand: `thumb`, `fingers`, `palm`). A new shape is a
new entry here and in the frames contract, not a branch on the prop's name. `role` (`apparatus`,
`weapon`) goes to the frames: renderers colour by it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import cache

import numpy as np

from .kinematics import Fk
from .rig import REGISTRY, Rig

UP = np.array([0.0, 1.0, 0.0])
LOOP_POINTS = 7  # points along the drawn handle


@dataclass(frozen=True)
class PropSpec:
    id: str
    radius: float  # sphere body, metres (0 for a shaft)
    handle_width: float
    handle_thickness: float
    top: float  # from the body centre to the top of the handle, metres
    holds: dict[str, np.ndarray]  # hold → body centre from the grip point, hand rest frame, metres (a bell)
    spacing: dict[str, float]  # hold → distance between the two grips when both hands hold it, metres
    raw: dict
    shape: str = "bell"  # `bell` (sphere and loop) or `shaft`
    role: str = "apparatus"
    lines: tuple[np.ndarray, ...] = ()  # a shaft: drawn polylines in the prop's frame, (n, 3)
    com: float = 0.0  # a shaft: its mass centre along +Y from the grip, metres
    turns: dict[str, dict[str, dict[str, float]]] = field(default_factory=dict)  # a shaft: hold → `axis`, `edge` in parts of the hand


@dataclass(frozen=True)
class Instance:
    name: str
    spec: PropSpec
    mass_kg: float


@dataclass(frozen=True)
class Carry:
    hands: tuple[str, ...]  # per-side hand effectors, `hand_right`
    hold: str


@dataclass
class Placed:
    """A prop in the world for one pose: what the balance, the floor check and the renderers need."""

    name: str
    centre: np.ndarray
    up: np.ndarray  # unit: from the body to the handle
    side: np.ndarray  # unit, across the handle
    radius: float
    mass_kg: float
    held_by: str | None  # the hand, `hands` for both, or None on the floor
    spec: PropSpec
    lines: list[np.ndarray] | None = None  # a shaft: its drawn lines in the world

    @property
    def bottom(self) -> float:
        """Height of the lowest point of the body (of a shaft: of any of its lines) above the floor."""
        if self.lines is not None:
            return float(min(line[:, 1].min() for line in self.lines))
        return float(self.centre[1] - self.radius)


@cache
def load_prop(prop_id: str) -> PropSpec:
    for path in sorted((REGISTRY / "props").glob("*.json")):
        raw = json.loads(path.read_text())
        if prop_id == raw["id"] or prop_id in raw.get("aliases", []):
            geometry = raw["geometry"]
            role = raw.get("role", "apparatus")
            if geometry.get("shape") == "shaft":
                lines = tuple(np.array([[0.0, y, z] for y, z in line], dtype=float) for line in geometry["lines"])
                turns = {name: {"axis": h["axis"], "edge": h["edge"]} for name, h in raw["holds"].items()}
                return PropSpec(raw["id"], 0.0, 0.0, float(geometry["thickness"]), 0.0, {}, {}, raw, "shaft", role, lines, float(geometry["com"]), turns)
            body, handle = geometry["body"], geometry["handle"]
            if body["shape"] != "sphere" or handle["shape"] != "loop":
                raise ValueError(f"{raw['id']}: the solver knows a sphere body with a loop handle, not {body['shape']} / {handle['shape']}")
            holds = {name: np.asarray(h["body"], dtype=float) for name, h in raw["holds"].items()}
            spacing = {name: float(h["handSpacing"]) for name, h in raw["holds"].items() if 2 in h["hands"]}
            top = float(geometry["height"]) - float(body["radius"])
            return PropSpec(raw["id"], float(body["radius"]), float(handle["width"]), float(handle["thickness"]), top, holds, spacing, raw, role=role)
    raise FileNotFoundError(f"prop {prop_id!r} is not in {REGISTRY / 'props'}")


def instances_from_ir(ir: dict) -> dict[str, Instance]:
    return {p["name"]: Instance(p["name"], load_prop(p["prop"]), float(p["massKg"])) for p in ir.get("propInstances") or []}


def grip_point(fk: Fk, hand: str) -> np.ndarray:
    side = hand.rsplit("_", 1)[1]
    wrist = f"wrist_{side}"
    grip = np.asarray(fk.rig.raw["hand"]["grip"], dtype=float) * fk.rig.height
    return fk.p[wrist] + fk.R[wrist] @ grip


def _unit(v: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else fallback


def _slerp(a: np.ndarray, b: np.ndarray, s: float) -> np.ndarray:
    """Between two hold offsets: the direction turns on the great circle, the length is blended.

    A clean (hang → rack) then rolls the body around the back of the hand instead of through it."""
    la, lb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    ua, ub = a / la, b / lb
    angle = float(np.arccos(np.clip(np.dot(ua, ub), -1.0, 1.0)))
    if angle < 1e-6:
        u = ua
    else:
        u = (np.sin((1 - s) * angle) * ua + np.sin(s * angle) * ub) / np.sin(angle)
    return u * (la + (lb - la) * s)


BOTH = "hands"  # `held` of a prop in both hands: the rig's effector group, as the document writes it


def hand_parts(rig: Rig, side: str) -> dict[str, np.ndarray]:
    """The parts of the hand a shaft's hold is written in, as directions of the hand's rest frame."""
    hand = rig.raw["hand"]
    return {"thumb": np.asarray(hand["restThumbSide"][side], dtype=float), "fingers": np.asarray(hand["restDirection"], dtype=float), "palm": np.array([0.0, 0.0, 1.0])}


def turn_in_hand(rig: Rig, spec: PropSpec, hold: str, side: str) -> np.ndarray:
    """The shaft's frame in the hand's rest frame (columns: the prop's x, y, z) for a hold and a side."""
    parts = hand_parts(rig, side)
    turn = spec.turns[hold]
    y = _unit(sum(w * parts[k] for k, w in turn["axis"].items()), UP)
    z = sum(w * parts[k] for k, w in turn["edge"].items())
    z = _unit(z - np.dot(z, y) * y, np.array([0.0, 0.0, 1.0]))
    return np.column_stack([np.cross(y, z), y, z])


def _held_shaft(fk: Fk, instance: Instance, carry: Carry, to_carry: Carry | None, s: float) -> Placed:
    """A stick or a blade in one hand: rigid in the grip, turned by the hold; between two holds (a grip
    change) it turns on the shortest way."""
    hand = carry.hands[0]
    side = hand.rsplit("_", 1)[1]
    spec = instance.spec
    turn = turn_in_hand(fk.rig, spec, carry.hold, side)
    if to_carry is not None and to_carry.hold != carry.hold:
        from scipy.spatial.transform import Rotation, Slerp

        ends = Rotation.from_matrix([turn, turn_in_hand(fk.rig, spec, to_carry.hold, side)])
        turn = Slerp([0.0, 1.0], ends)([s]).as_matrix()[0]
    R = fk.R[f"wrist_{side}"] @ turn
    grip = grip_point(fk, hand)
    lines = [grip + line @ R.T for line in spec.lines]
    centre = grip + R[:, 1] * spec.com
    return Placed(instance.name, centre, R[:, 1].copy(), R[:, 0].copy(), 0.0, instance.mass_kg, hand, spec, lines)


def held(fk: Fk, instance: Instance, carry: Carry, to_carry: Carry | None = None, s: float = 0.0) -> Placed:
    """A prop in the hand. With `to_carry` (the same hand, another hold) the hold is blended by `s`.

    In both hands the prop hangs from the middle of the two grips, in the hands' mean frame; the
    solver brings the hands together on the handle (solve.py `_together`)."""
    if instance.spec.shape == "shaft":
        return _held_shaft(fk, instance, carry, to_carry, s)
    offsets, grips, thumbs = [], [], []
    for hand in carry.hands:
        side = hand.rsplit("_", 1)[1]
        R = fk.R[f"wrist_{side}"]
        offset = instance.spec.holds[carry.hold]
        if to_carry is not None and to_carry.hold != carry.hold:
            offset = _slerp(offset, instance.spec.holds[to_carry.hold], s)
        offsets.append(R @ offset)
        grips.append(grip_point(fk, hand))
        thumbs.append(R @ np.asarray(fk.rig.raw["hand"]["restThumbSide"][side], dtype=float))
    grip = np.mean(grips, axis=0)
    centre = grip + np.mean(offsets, axis=0)
    up = _unit(grip - centre, UP)
    across = grips[0] - grips[1] if len(grips) == 2 else thumbs[0]
    across = _unit(across - np.dot(across, up) * up, np.array([1.0, 0.0, 0.0]))
    by = carry.hands[0] if len(carry.hands) == 1 else BOTH
    return Placed(instance.name, centre, up, across, instance.spec.radius, instance.mass_kg, by, instance.spec)


def on_floor(instance: Instance, where: np.ndarray) -> Placed:
    """A prop standing on the floor at `where` (x, z), handle up; a shaft lies flat, along +X."""
    if instance.spec.shape == "shaft":
        R = np.array([[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])  # +Y of the prop along the floor
        grip = np.array([where[0], instance.spec.handle_thickness / 2, where[1]])
        lines = [grip + line @ R.T for line in instance.spec.lines]
        return Placed(instance.name, grip + R[:, 1] * instance.spec.com, R[:, 1].copy(), R[:, 0].copy(), 0.0, instance.mass_kg, None, instance.spec, lines)
    centre = np.array([where[0], instance.spec.radius, where[1]])
    return Placed(instance.name, centre, UP.copy(), np.array([1.0, 0.0, 0.0]), instance.spec.radius, instance.mass_kg, None, instance.spec)


def loads(rig: Rig, props: list[Placed]) -> list[tuple[float, np.ndarray]]:
    """Held props as point masses for the centre of mass, in fractions of the body's mass."""
    body = rig.body_mass_kg
    return [(p.mass_kg / body, p.centre) for p in props if p.held_by is not None]


def outline(p: Placed) -> dict:
    """The frames contract's drawing of a prop: spheres and polylines in world space (frames.schema.json)."""
    if p.lines is not None:
        return {"name": p.name, "prop": p.spec.id, "held": p.held_by, "role": p.spec.role, "spheres": [], "lines": [[q.round(4).tolist() for q in line] for line in p.lines]}
    half = p.spec.handle_width / 2
    top = p.centre + p.up * p.spec.top
    # the handle: from the body's shoulder up to the top of the grip and down to the other shoulder
    base = p.centre + p.up * p.radius * 0.75
    loop = []
    for i in range(LOOP_POINTS):
        a = np.pi * i / (LOOP_POINTS - 1)  # 0 → π: one side of the handle over the top to the other
        across = -np.cos(a) * half
        rise = np.sin(a)
        loop.append(base + p.side * across + (top - base) * rise)
    return {
        "name": p.name,
        "prop": p.spec.id,
        "held": p.held_by,
        "role": p.spec.role,
        "spheres": [{"centre": p.centre.round(4).tolist(), "radius": round(p.radius, 4)}],
        "lines": [[q.round(4).tolist() for q in loop]],
    }


OVERLAP_TOL = 0.01  # m: two props' bodies this deep into each other is an error
BODY_TOL = 0.02  # m: a prop this deep into a body volume is an error (soft tissue gives, the capsule is an average)


def _into_capsule(p: np.ndarray, r: float, a: np.ndarray, b: np.ndarray, ra: float, rb: float) -> float:
    """How deep a sphere (centre `p`, radius `r`) is in a tapered capsule a→b: positive inside."""
    ab = b - a
    t = float(np.clip(np.dot(p - a, ab) / max(float(np.dot(ab, ab)), 1e-12), 0.0, 1.0))
    return r + ra + (rb - ra) * t - float(np.linalg.norm(p - (a + t * ab)))


LINE_STEP = 0.03  # m: a weapon's lines are checked against the body at points this far apart


def _along(line: np.ndarray) -> np.ndarray:
    """Points along a polyline, no further apart than LINE_STEP."""
    out = [line[0]]
    for a, b in zip(line, line[1:]):
        n = max(1, int(np.ceil(np.linalg.norm(b - a) / LINE_STEP)))
        out += [a + (b - a) * k / n for k in range(1, n + 1)]
    return np.array(out)


def check_overlap(frames_doc: dict, diag, rig: Rig | None = None) -> None:
    """Props never pass through each other (two bells swung between the legs side by side) or through
    the body's volumes (rig `volumes`: a bell swung back through a thigh). Every frame; one error per
    step and pair, at its deepest frame."""
    worst: dict[tuple[str, str, str], float] = {}

    def note(label: str, a: str, b: str, depth: float, tol: float = OVERLAP_TOL) -> None:
        if depth > tol and depth > worst.get((label, a, b), 0.0):
            worst[(label, a, b)] = depth

    capsules = rig.capsules if rig is not None else []
    for frame in frames_doc["frames"]:
        joints = frame["joints"]
        for p in frame.get("props", []):  # a stick or a blade: no point of it inside a leg
            if p["spheres"]:
                continue
            pts = np.concatenate([_along(np.asarray(line, dtype=float)) for line in p["lines"]])
            for name, start, end, r0, r1 in capsules:
                if start in joints and end in joints:
                    a, b = np.asarray(joints[start]), np.asarray(joints[end])
                    note(frame["label"], p["name"], name, max(_into_capsule(q, 0.0, a, b, r0, r1) for q in pts), BODY_TOL)
        bodies = [(p["name"], np.asarray(s["centre"]), s["radius"]) for p in frame.get("props", []) for s in p["spheres"]]
        for i, (a, ca, ra) in enumerate(bodies):
            for b, cb, rb in bodies[i + 1:]:
                if a != b:
                    note(frame["label"], a, b, ra + rb - float(np.linalg.norm(ca - cb)))
            for name, start, end, r0, r1 in capsules:
                if start in joints and end in joints:
                    note(frame["label"], a, name, _into_capsule(ca, ra, np.asarray(joints[start]), np.asarray(joints[end]), r0, r1), BODY_TOL)
    for (label, a, b), depth in worst.items():
        if b in {c[0] for c in capsules}:
            diag.error(label, "prop.body", f"`{a}` passes {depth * 100:.1f} cm into the {b.replace('_', ' ')}: move the hand away from the legs (shoulder `adduct`/`abduct`, a weapon: the wrist or the forearm turned) or the feet wider (`hips: abduct`)", depth_m=depth)
        else:
            diag.error(label, "prop.overlap", f"`{a}` and `{b}` pass {depth * 100:.1f} cm into each other: move the hands apart (shoulders `abduct`) or the feet wider", depth_m=depth)


__all__ = ["hand_parts", "turn_in_hand", "BOTH", "check_overlap", "PropSpec", "Instance", "Carry", "Placed", "load_prop", "instances_from_ir", "grip_point", "held", "on_floor", "loads", "outline"]
