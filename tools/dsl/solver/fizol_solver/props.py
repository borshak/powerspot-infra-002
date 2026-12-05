"""Props in the hands (ADR-0009 D9, stage 1): where a held prop is, what it weighs, how it is drawn.

The prop registry (`registry/props/*.json`) gives the geometry and the holds. A held prop is rigid in
the hand: its body centre sits at the hold's offset from the hand's grip point (rig `hand.grip`), in
the hand's frame, and its +Y axis points from the body to the grip (the handle is in the hand). A prop
that no hand holds stands upright on the floor, where a hand last put it or will first take it.

Geometry is generic so the solver and the renderers do not know what a kettlebell is: a `sphere`
body (mass centre, floor contact) and a `loop` handle (drawn only). A new shape is a new entry here
and in the frames contract, not a branch on the prop's name.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache

import numpy as np

from .kinematics import Fk
from .rig import REGISTRY, Rig

UP = np.array([0.0, 1.0, 0.0])
LOOP_POINTS = 7  # points along the drawn handle


@dataclass(frozen=True)
class PropSpec:
    id: str
    radius: float  # sphere body, metres
    handle_width: float
    handle_thickness: float
    top: float  # from the body centre to the top of the handle, metres
    holds: dict[str, np.ndarray]  # hold → body centre from the grip point, hand rest frame, metres
    spacing: dict[str, float]  # hold → distance between the two grips when both hands hold it, metres
    raw: dict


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

    @property
    def bottom(self) -> float:
        """Height of the lowest point of the body above the floor."""
        return float(self.centre[1] - self.radius)


@cache
def load_prop(prop_id: str) -> PropSpec:
    for path in sorted((REGISTRY / "props").glob("*.json")):
        raw = json.loads(path.read_text())
        if prop_id == raw["id"] or prop_id in raw.get("aliases", []):
            geometry = raw["geometry"]
            body, handle = geometry["body"], geometry["handle"]
            if body["shape"] != "sphere" or handle["shape"] != "loop":
                raise ValueError(f"{raw['id']}: the solver knows a sphere body with a loop handle, not {body['shape']} / {handle['shape']}")
            holds = {name: np.asarray(h["body"], dtype=float) for name, h in raw["holds"].items()}
            spacing = {name: float(h["handSpacing"]) for name, h in raw["holds"].items() if 2 in h["hands"]}
            top = float(geometry["height"]) - float(body["radius"])
            return PropSpec(raw["id"], float(body["radius"]), float(handle["width"]), float(handle["thickness"]), top, holds, spacing, raw)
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


def held(fk: Fk, instance: Instance, carry: Carry, to_carry: Carry | None = None, s: float = 0.0) -> Placed:
    """A prop in the hand. With `to_carry` (the same hand, another hold) the hold is blended by `s`.

    In both hands the prop hangs from the middle of the two grips, in the hands' mean frame; the
    solver brings the hands together on the handle (solve.py `_together`)."""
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
    """A prop standing on the floor at `where` (x, z), handle up."""
    centre = np.array([where[0], instance.spec.radius, where[1]])
    return Placed(instance.name, centre, UP.copy(), np.array([1.0, 0.0, 0.0]), instance.spec.radius, instance.mass_kg, None, instance.spec)


def loads(rig: Rig, props: list[Placed]) -> list[tuple[float, np.ndarray]]:
    """Held props as point masses for the centre of mass, in fractions of the body's mass."""
    body = rig.body_mass_kg
    return [(p.mass_kg / body, p.centre) for p in props if p.held_by is not None]


def outline(p: Placed) -> dict:
    """The frames contract's drawing of a prop: spheres and polylines in world space (frames.schema.json)."""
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
        bodies = [(p["name"], np.asarray(s["centre"]), s["radius"]) for p in frame.get("props", []) for s in p["spheres"]]
        for i, (a, ca, ra) in enumerate(bodies):
            for b, cb, rb in bodies[i + 1:]:
                if a != b:
                    note(frame["label"], a, b, ra + rb - float(np.linalg.norm(ca - cb)))
            joints = frame["joints"]
            for name, start, end, r0, r1 in capsules:
                if start in joints and end in joints:
                    note(frame["label"], a, name, _into_capsule(ca, ra, np.asarray(joints[start]), np.asarray(joints[end]), r0, r1), BODY_TOL)
    for (label, a, b), depth in worst.items():
        if b in {c[0] for c in capsules}:
            diag.error(label, "prop.body", f"`{a}` passes {depth * 100:.1f} cm into the {b.replace('_', ' ')}: move the hand away from the legs (shoulder `adduct`/`abduct`) or the feet wider (`hips: abduct`)", depth_m=depth)
        else:
            diag.error(label, "prop.overlap", f"`{a}` and `{b}` pass {depth * 100:.1f} cm into each other: move the hands apart (shoulders `abduct`) or the feet wider", depth_m=depth)


__all__ = ["BOTH", "check_overlap", "PropSpec", "Instance", "Carry", "Placed", "load_prop", "instances_from_ir", "grip_point", "held", "on_floor", "loads", "outline"]
