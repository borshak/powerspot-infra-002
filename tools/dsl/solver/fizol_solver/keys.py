"""Key poses from the IR: the start pose and the end of every phase, with contacts carried forward."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .diagnostics import Diagnostics
from .kinematics import Pose
from .rig import AXES, Rig

DEFAULT_BALANCE = "check"


@dataclass
class Key:
    name: str
    pose: Pose
    contacts: list[str]  # ground-lock / pin names as written (`feet`, `knee_left`)
    surfaces: list[str]  # contact surfaces they expand to
    reaches: list[tuple[str, str]] = field(default_factory=list)
    authored: set[tuple[str, int]] = field(default_factory=set)  # channels written in this phase
    balance: str = DEFAULT_BALANCE
    duration: float = 0.0
    easing: str = "linear"
    turn: float = 0.0
    travel: tuple[float, float] = (0.0, 0.0)


def apply_targets(pose: Pose, targets: list[dict]) -> None:
    for target in targets:
        euler = pose.setdefault(target["boneId"], np.zeros(3)).copy()
        for axis in target.get("axes") or list(AXES):
            euler[AXES.index(axis)] = target["euler"][axis]
        pose[target["boneId"]] = euler


def expand(rig: Rig, contacts: list[str]) -> list[str]:
    surfaces: list[str] = []
    for contact in contacts:
        for surface in rig.surfaces_for(contact):
            if surface not in surfaces:
                surfaces.append(surface)
    return surfaces


def keys_from_ir(ir: dict, rig: Rig, diag: Diagnostics) -> list[Key]:
    pose: Pose = {}
    apply_targets(pose, ir.get("startPoseBase") or [])
    apply_targets(pose, ir.get("startPoseOverrides") or [])
    start = ir.get("startPose") or "standing"
    contacts = list(ir.get("startContacts") or rig.poses.get(start, {}).get("contacts") or [])
    if not contacts:
        diag.error("start", "unsupported.start-pose", f"start pose `{start}` has no default contacts in {rig.id}: the solver cannot place it yet")
        contacts = ["feet"]
    for prop in ir.get("props") or []:
        diag.error("start", "unsupported.prop", f"prop `{prop}` is not supported by the solver yet")

    keys = [Key("start", {b: e.copy() for b, e in pose.items()}, contacts, expand(rig, contacts))]
    turn = 0.0
    travel = (0.0, 0.0)
    for phase in ir["phases"]:
        name = phase["name"]
        apply_targets(pose, phase["targets"])
        phase_contacts = list(phase.get("groundLock") or [])
        for pin in phase.get("pins") or []:
            if pin["anchor"] != "floor":
                diag.error(name, "unsupported.pin", f"pin to `{pin['anchor']}`: only `floor` is supported by the solver yet")
                continue
            phase_contacts.append(pin["effector"])
        for grip in phase.get("grips") or []:
            diag.error(name, "unsupported.grip", f"grip `{grip['effector']}` → `{grip['anchor']}` is not supported by the solver yet")
        if phase_contacts:
            contacts = phase_contacts
        reaches = []
        for reach in phase.get("reaches") or []:
            if reach["target"] != "floor":
                diag.error(name, "unsupported.reach", f"reach to `{reach['target']}`: only `floor` is supported by the solver yet")
                continue
            reaches.append((reach["effector"], reach["target"]))
        turn = float(phase.get("turnDeg", turn))
        if "travel" in phase:
            travel = (float(phase["travel"]["x"]), float(phase["travel"]["z"]))
            diag.warning(name, "unsupported.travel", "travel is parsed but not rendered by this solver version")
        keys.append(
            Key(
                name=name,
                pose={b: e.copy() for b, e in pose.items()},
                contacts=list(contacts),
                surfaces=expand(rig, contacts),
                reaches=reaches,
                authored={(t["boneId"], AXES.index(a)) for t in phase["targets"] for a in (t.get("axes") or list(AXES))},
                balance=phase.get("balance", DEFAULT_BALANCE),
                duration=float(phase["durationSec"]),
                easing=phase["easing"],
                turn=turn,
                travel=travel,
            )
        )
    return keys
