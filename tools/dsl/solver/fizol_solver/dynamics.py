"""Dynamics, level L2 (ADR-0009 D4): the zero moment point for `balance: dynamic`.

A swing or a snatch is not a sequence of balanced poses: the bell and the body accelerate. The zero
moment point (ZMP) is where the floor's reaction acts once those accelerations are counted; the body
stays on its feet while it lies inside the support. For a point-mass model of the whole figure (body
and held props, centre of mass c, acceleration a, gravity g):

    zmp = c_xz - c_y · a_xz / (g + a_y)

The accelerations come from the key poses and the step durations, not from the drawn frames: easing
curves join the keys with velocity jumps that no real movement has, and their second derivative is
an artefact. A smooth looped spline through the centre of mass at the keys is what the timing of the
steps implies. Likewise the support: at a key it is the key's own; between two keys it is either of
theirs (the hull of both). An in-between pose is a blend of angles, not a balanced pose: rising onto
the toes it lifts the heels before the weight has moved forward, which a person would not do. Rotational inertia of the segments is left out (the point-mass model); a physics
simulation is level L3, a seam.
"""

from __future__ import annotations

import numpy as np
from scipy.interpolate import CubicSpline

from .diagnostics import Diagnostics
from .solve import _hull, margin

G = 9.81
ZMP_TOL = 0.02  # m: the ZMP may leave the support by this much (the feet are not points)


def zmp_track(frames_doc: dict) -> tuple[np.ndarray, np.ndarray]:
    """ZMP (n, 2) and its margin to the support (n,) at every frame of a looped animation."""
    frames, keys, fps = frames_doc["frames"], frames_doc["keys"], frames_doc["fps"]
    times = [k["frame"] / fps for k in keys] + [len(frames) / fps]
    coms = [frames[k["frame"]]["com"] for k in keys] + [frames[keys[0]["frame"]]["com"]]
    t = np.arange(len(frames)) / fps
    if len(keys) < 2:
        com, acc = np.array([f["com"] for f in frames], dtype=float), np.zeros((len(frames), 3))
    else:
        spline = CubicSpline(times, np.array(coms, dtype=float), bc_type="periodic")
        com, acc = spline(t), spline(t, 2)
    zmp = com[:, [0, 2]] - com[:, [1]] * acc[:, [0, 2]] / (G + acc[:, [1]])
    margins = np.array([margin(z, _support_at(frames_doc, i)) for i, z in enumerate(zmp)])
    return zmp, margins


def _support_at(frames_doc: dict, i: int) -> np.ndarray:
    """The support polygon the ZMP is checked against at frame i: a key's own, or between two keys
    the hull of both keys' supports."""
    frames = frames_doc["frames"]
    marks = [k["frame"] for k in frames_doc["keys"]]
    if i in marks:
        return np.array(frames[i]["support"])
    before = max(m for m in marks if m < i)
    after = min((m for m in marks if m > i), default=marks[0])  # past the last key: the loop returns
    pts = [p for k in (before, after) for p in frames[k]["support"]]
    return _hull(np.array(pts)) if pts else np.zeros((0, 2))


def check_dynamic(frames_doc: dict, dynamic_keys: list[int], diag: Diagnostics) -> None:
    """For every key whose step is `balance: dynamic`, the ZMP over the step's frames (from the
    previous key to this one) must stay in the support."""
    if not dynamic_keys:
        return
    _, margins = zmp_track(frames_doc)
    keys = frames_doc["keys"]
    fps = frames_doc["fps"]
    for index, key in enumerate(keys):
        if index not in dynamic_keys or index == 0:
            continue
        span = range(keys[index - 1]["frame"] + 1, key["frame"] + 1)
        worst = min(span, key=lambda i: margins[i])
        if margins[worst] < -ZMP_TOL:
            t = (worst - keys[index - 1]["frame"]) / fps
            diag.error(
                key["name"],
                "balance.zmp",
                f"moving, the figure would tip: the zero moment point leaves the support by {-margins[worst] * 100:.1f} cm {t:.2f} s into the step. Fix: slow the step down, lean against the bell, widen the stance, or `balance: off` for a throw",
                outside_m=-float(margins[worst]),
                at_s=t,
            )
        else:
            diag.info(key["name"], "balance.zmp", f"moving: the zero moment point stays in the support (worst {margins[worst] * 100:+.1f} cm)", margin_m=float(margins[worst]))
