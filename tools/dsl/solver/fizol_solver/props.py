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
    held_by: str | None  # the hand, or None on the floor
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
            top = float(geometry["height"]) - float(body["radius"])
            return PropSpec(raw["id"], float(body["radius"]), float(handle["width"]), float(handle["thickness"]), top, holds, raw)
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


def held(fk: Fk, instance: Instance, carry: Carry, to_carry: Carry | None = None, s: float = 0.0) -> Placed:
    """A prop in the hand. With `to_carry` (the same hand, another hold) the hold is blended by `s`."""
    if len(carry.hands) != 1:
        raise ValueError("two-hand holds are a seam: the solver places a prop in one hand")
    hand = carry.hands[0]
    side = hand.rsplit("_", 1)[1]
    R = fk.R[f"wrist_{side}"]
    offset = instance.spec.holds[carry.hold]
    if to_carry is not None and to_carry.hold != carry.hold:
        offset = _slerp(offset, instance.spec.holds[to_carry.hold], s)
    grip = grip_point(fk, hand)
    centre = grip + R @ offset
    up = _unit(grip - centre, UP)
    thumb = R @ np.asarray(fk.rig.raw["hand"]["restThumbSide"][side], dtype=float)
    across = _unit(thumb - np.dot(thumb, up) * up, np.array([1.0, 0.0, 0.0]))
    return Placed(instance.name, centre, up, across, instance.spec.radius, instance.mass_kg, hand, instance.spec)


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


__all__ = ["PropSpec", "Instance", "Carry", "Placed", "load_prop", "instances_from_ir", "grip_point", "held", "on_floor", "loads", "outline"]
