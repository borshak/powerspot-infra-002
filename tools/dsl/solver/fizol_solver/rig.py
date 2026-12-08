"""The rig registry as the solver sees it: geometry, masses, contact surfaces, ROM boxes.

The same JSON file feeds the parser's vocabulary (ADR-0009 D3). Positions in the file are fractions
of body height in the rest pose (standing, arms at the sides, facing +Z, Y up, body's right at -X);
here they become metres.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

REGISTRY = Path(__file__).resolve().parents[2] / "registry"
DEFAULT_RIG = "humanoid@1"
DEFAULT_HEIGHT_M = 1.75

AXES = "xyz"


@dataclass(frozen=True)
class Surface:
    bone: str
    points: np.ndarray  # (n, 3) rest positions, metres
    spread: float = 0.0  # metres: the contact also lies flat this far ahead along the floor (toes)


@dataclass(frozen=True)
class Segment:
    bone: str
    name: str
    mass: float  # fraction of body mass
    com: np.ndarray  # rest position, metres


@dataclass
class Rig:
    id: str
    height: float
    order: list[str]
    parent: dict[str, str | None]
    head: dict[str, np.ndarray]
    segments: list[Segment]
    surfaces: dict[str, Surface]
    ground_lock: dict[str, list[str]]
    effector_surface: dict[str, str]
    effector_groups: dict[str, list[str]]
    poses: dict[str, dict]
    tips: dict[str, np.ndarray]
    head_centre: tuple[str, np.ndarray, float]
    body_mass_kg: float
    limbs: dict[str, list[str]]  # `arm_right` → its joints, shoulder to wrist
    capsules: list[tuple[str, str, str, float, float]]  # body volumes props stay out of: (name, from, to, radius at each end m)
    raw: dict = field(repr=False)

    def euler_box(self, bone: str) -> dict[str, tuple[float, float]]:
        """Signed per-axis range in the bone's local Euler frame, mirroring the parser's resolution."""
        btype = bone.removesuffix("_left").removesuffix("_right")
        limits = self.raw["rom"].get(btype, {})
        box = {axis: [0.0, 0.0] for axis in AXES}
        flex_sign = self.raw["flexionSign"]
        for action, rng in limits.items():
            act = self.raw["actions"].get(action)
            if not act:
                continue
            flip = flex_sign.get(btype, flex_sign.get("default", -1)) if action in ("flex", "extend") else 1
            mirror = -1 if bone.endswith("_left") and act["axis"] != "x" else 1
            sign = act["sign"] * flip * mirror
            lo, hi = sorted((sign * rng["min"], sign * rng["max"]))
            axis = act["axis"]
            box[axis][0] = min(box[axis][0], lo)
            box[axis][1] = max(box[axis][1], hi)
        return {axis: (lo, hi) for axis, (lo, hi) in box.items()}

    def surfaces_for(self, contact: str) -> list[str]:
        """Ground-lock name (`feet`, `knee_left`) or effector (`hand_left`) → contact surfaces."""
        if contact in self.ground_lock:
            return list(self.ground_lock[contact])
        if contact in self.effector_surface:
            return [self.effector_surface[contact]]
        raise KeyError(contact)


def rig_path(rig_id: str) -> Path:
    path = REGISTRY / "rigs" / f"{rig_id}.json"
    if path.exists():
        return path
    for candidate in sorted((REGISTRY / "rigs").glob("*.json")):
        data = json.loads(candidate.read_text())
        if rig_id in data.get("aliases", []):
            return candidate
    raise FileNotFoundError(f"rig {rig_id!r} is not in {REGISTRY / 'rigs'}")


def load_rig(rig_id: str = DEFAULT_RIG, height: float = DEFAULT_HEIGHT_M) -> Rig:
    raw = json.loads(rig_path(rig_id).read_text())
    h = float(height)
    vec = lambda p: np.asarray(p, dtype=float) * h  # noqa: E731

    parent = {b["id"]: b["parent"] for b in raw["bones"]}
    head = {b["id"]: vec(b["head"]) for b in raw["bones"]}
    order: list[str] = []
    pending = [b["id"] for b in raw["bones"]]
    while pending:  # topological order: parents before children
        progressed = False
        for bone in list(pending):
            if parent[bone] is None or parent[bone] in order:
                order.append(bone)
                pending.remove(bone)
                progressed = True
        if not progressed:
            raise ValueError(f"rig {raw['id']}: cycle or missing parent among {pending}")

    figure = raw["figure"]
    hc = figure["headCentre"]
    return Rig(
        id=raw["id"],
        height=h,
        order=order,
        parent=parent,
        head=head,
        segments=[Segment(s["bone"], s["name"], float(s["mass"]), vec(s["com"])) for s in raw["segments"]],
        surfaces={name: Surface(s["bone"], vec(s["points"]), float(s.get("spread", 0.0)) * h) for name, s in raw["surfaces"].items()},
        ground_lock=raw["groundLock"],
        effector_surface={name: e["surface"] for name, e in raw["effectors"]["points"].items()},
        effector_groups=raw["effectors"]["groups"],
        poses=raw["poses"],
        tips={bone: vec(p) for bone, p in figure["tips"].items()},
        head_centre=(hc["bone"], vec(hc["point"]), float(hc["radius"]) * h),
        body_mass_kg=float(raw["bodyMass"]["defaultKg"]),
        limbs=dict(raw["limbs"]["sides"]),
        capsules=[
            (f"{c['name']}_{side}", f"{c['from']}_{side}", f"{c['to']}_{side}", float(c["radius"][0]) * h, float(c["radius"][1]) * h)
            for c in raw.get("volumes", {}).get("capsules", [])
            for side in ("left", "right")
        ],
        raw=raw,
    )
