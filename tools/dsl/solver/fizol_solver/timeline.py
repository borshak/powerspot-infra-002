"""Frames between solved key poses: eased joint channels, contacts that stay where they were planted.

The output (`frames`) is the solver's contract with the renderers (ADR-0009 D5,
tools/dsl/schema/frames.schema.json): world positions of joints, tips, the head, the centre of mass
and the support, per frame.
"""

from __future__ import annotations

import numpy as np

from .contract import FRAMES_VERSION
from .diagnostics import Diagnostics
from .kinematics import Fk, Pose
from .rig import Rig
from .solve import SolvedKey, balance_of, place

RETURN_SECONDS = 1.0  # when the last pose differs from the start, the loop eases back to it


def ease(mode: str, t: float) -> float:
    if mode == "linear":
        return t
    if mode == "settle":  # decelerate into a rest
        return 1 - (1 - t) ** 3
    if mode == "drive":  # accelerate out of a rest
        return t**3
    if mode == "snap":  # arrive quickly, stop sharply
        return 1 - (1 - t) ** 5
    return t * t * (3 - 2 * t)  # flow


def blend(a: Pose, b: Pose, s: float) -> Pose:
    out: Pose = {}
    for bone in set(a) | set(b):
        ea, eb = a.get(bone, np.zeros(3)), b.get(bone, np.zeros(3))
        out[bone] = ea + (eb - ea) * s
    return out


def _differs(a: Pose, b: Pose, tol: float = 1.0) -> bool:
    return any(np.abs(a.get(k, np.zeros(3)) - b.get(k, np.zeros(3))).max() > tol for k in set(a) | set(b))


def frame_record(fk: Fk, surfaces: list[str], label: str) -> dict:
    """`surfaces`: the support (contacts plus limbs that reached the floor)."""
    rig = fk.rig
    centre, radius = fk.head_centre()
    bal = balance_of(fk, surfaces)
    joints = {b: fk.p[b].round(4).tolist() for b in rig.order if b.split("_")[0] not in {"thumb", "index", "middle", "ring", "pinky"}}
    return {
        "label": label,
        "palms": palms(fk),
        "joints": joints,
        "tips": {b: fk.tip(b).round(4).tolist() for b in rig.tips},
        "head": {"centre": centre.round(4).tolist(), "radius": round(radius, 4)},
        "com": bal.com.round(4).tolist(),
        "support": bal.hull.round(4).tolist(),
        "margin": _margin(bal.margin),
        "contacts": list(surfaces),
    }


def _margin(value: float) -> float | None:
    """Metres, rounded; None when there is no support to measure against (JSON has no infinity)."""
    return round(float(value), 4) if np.isfinite(value) else None


def palms(fk: Fk) -> dict:
    """The hand as a palm with a thumb, in world space: shows wrist flexion and forearm rotation."""
    rig = fk.rig
    hand = rig.raw["hand"]
    h = rig.height
    out = {}
    for side in ("left", "right"):
        R, wrist = fk.R[f"wrist_{side}"], fk.p[f"wrist_{side}"]
        d = R @ np.asarray(hand["restDirection"], dtype=float)
        w = R @ np.asarray(hand["restThumbSide"][side], dtype=float)
        lp, lf, hw, lt = (hand[k] * h for k in ("palmLength", "fingerLength", "halfWidth", "thumbLength"))
        poly = [
            wrist + w * hw * 0.8,
            wrist + d * lp + w * hw,
            wrist + d * (lp + lf) + w * hw * 0.6,
            wrist + d * (lp + lf) - w * hw * 0.6,
            wrist + d * lp - w * hw,
            wrist - w * hw * 0.8,
        ]
        thumb = [wrist + d * lp * 0.3 + w * hw, wrist + d * lp * 0.75 + w * (hw + lt)]
        out[side] = {"poly": [p.round(4).tolist() for p in poly], "thumb": [p.round(4).tolist() for p in thumb]}
    return out


def build_frames(rig: Rig, solved: list[SolvedKey], fps: float, diag: Diagnostics) -> dict:
    segments = [(a, b, b.key.duration, b.key.easing) for a, b in zip(solved, solved[1:])]
    if _differs(solved[-1].pose, solved[0].pose):
        segments.append((solved[-1], solved[0], RETURN_SECONDS, "flow"))
        diag.info("loop", "loop.return", f"the last pose differs from the start: the loop eases back to it in {RETURN_SECONDS:.1f} s")

    frames: list[dict] = []
    state: dict = {"anchor": np.zeros(2), "surfaces": None, "fk": None}

    def emit(pose: Pose, surfaces: list[str], support: list[str], yaw: float, label: str) -> None:
        # Contacts stay where they were planted: when the contact set changes, the new set is
        # anchored where its surfaces were in the previous frame, so nothing jumps or slides.
        if state["fk"] is not None and surfaces != state["surfaces"]:
            pts = np.vstack([state["fk"].surface(x) for x in surfaces])
            state["anchor"] = pts.mean(axis=0)[[0, 2]]
        placement = place(rig, pose, surfaces, yaw, state["anchor"])
        state["fk"], state["surfaces"] = placement.fk, surfaces
        frames.append(frame_record(placement.fk, support, label))

    first = solved[0]
    emit(first.pose, first.key.surfaces, first.support, first.key.turn, first.key.name)
    key_frames = [{"name": first.key.name, "frame": 0, "margin": _margin(first.balance.margin)}]
    for a, b, duration, easing in segments:
        n = max(1, int(round(duration * fps)))
        closing = b is first
        for i in range(1, n + 1):
            if closing and i == n:
                break  # the loop's last frame is the first frame
            s_lin = i / n
            s = ease(easing, s_lin)
            src = a if s_lin < 0.5 else b
            yaw = a.key.turn + (b.key.turn - a.key.turn) * s
            emit(blend(a.pose, b.pose, s), src.key.surfaces, src.support, yaw, src.key.name)
        if not closing:
            key_frames.append({"name": b.key.name, "frame": len(frames) - 1, "margin": _margin(b.balance.margin)})
    return {"version": FRAMES_VERSION, "rig": rig.id, "height": rig.height, "fps": fps, "frames": frames, "keys": key_frames}


def key_records(rig: Rig, solved: list[SolvedKey]) -> list[dict]:
    """Key poses on their own (for the contact sheet): placed independently, start at the origin."""
    out = []
    for sk in solved:
        rec = frame_record(sk.placement.fk, sk.support, sk.key.name)
        rec["balance"] = sk.key.balance
        out.append(rec)
    return out


__all__ = ["build_frames", "key_records", "ease", "blend"]
