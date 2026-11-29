"""Schematic animated illustrations of exercises (APNG with transparency).

A stick figure is described by absolute segment angles (degrees, 0 = up, clockwise; 90 = right,
180 = down) and drawn with forward kinematics. An animation is a function of t in [0, 1) that returns
a pose; keyframes() builds such functions from poses with eased transitions.

Transparent background + one accent colour → the same file works on the dark and the light theme.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw

W, H = 320, 240
S = 3  # supersampling
GROUND = 212
NEAR = (16, 185, 129, 255)  # emerald-500 (= primary-500)
FAR = (16, 185, 129, 120)
GROUND_COLOR = (148, 163, 184, 110)  # slate-400

L_SPINE, L_NECK, R_HEAD = 62, 12, 12
L_UPPER, L_FORE = 30, 28
L_THIGH, L_SHIN, L_FOOT = 40, 38, 12
HALF_SHOULDERS, HALF_HIPS = 20, 10


@dataclass(frozen=True)
class Pose:
    view: str = "side"  # side | front
    spine: float = 0.0
    neck: float = 0.0
    neck_scale: float = 1.0
    bulge: float = 0.0  # spine curvature, + sags (cow), − rounds (cat)
    arm_r: tuple[float, float] = (180.0, 180.0)
    arm_l: tuple[float, float] = (180.0, 180.0)
    leg_r: tuple[float, float, float] = (180.0, 180.0, 90.0)
    leg_l: tuple[float, float, float] = (180.0, 180.0, 90.0)
    anchor: str = "feet"  # feet | knee
    x: float = 160.0
    shift: tuple[float, float] = (0.0, 0.0)  # front view pelvis shift
    shoulder_lift: float = 0.0
    shoulder_spread: float = 0.0
    legs_straight_to: float | None = None  # front view: feet fixed this far from centre


def d(angle: float) -> tuple[float, float]:
    a = math.radians(angle)
    return math.sin(a), -math.cos(a)


def add(p, v, k=1.0):
    return p[0] + v[0] * k, p[1] + v[1] * k


def lerp(a, b, t):
    if isinstance(a, tuple):
        return tuple(lerp(x, y, t) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a + (b - a) * t
    return a if t < 0.5 else b


def mix(a: Pose, b: Pose, t: float) -> Pose:
    return Pose(**{f: lerp(getattr(a, f), getattr(b, f), t) for f in Pose.__dataclass_fields__})


def ease(t: float) -> float:
    return t * t * (3 - 2 * t)


def keyframes(steps: list[tuple[Pose, float, float]]) -> Callable[[float], Pose]:
    """steps: (pose, hold weight, transition-to-next weight); loops back to the first pose."""
    total = sum(h + tr for _, h, tr in steps)

    def at(t: float) -> Pose:
        x = (t % 1.0) * total
        for i, (pose, hold, tr) in enumerate(steps):
            if x < hold:
                return pose
            x -= hold
            if x < tr:
                return mix(pose, steps[(i + 1) % len(steps)][0], ease(x / tr))
            x -= tr
        return steps[0][0]

    return at


def mirror(a: float) -> float:
    return -a


@dataclass
class Skeleton:
    pelvis: tuple[float, float]
    neck_base: tuple[float, float]
    spine_curve: list[tuple[float, float]]
    head: tuple[float, float]
    neck_top: tuple[float, float]
    arms: dict[str, list[tuple[float, float]]] = field(default_factory=dict)
    legs: dict[str, list[tuple[float, float]]] = field(default_factory=dict)


def leg_points(start, angles):
    thigh, shin, foot = angles
    knee = add(start, d(thigh), L_THIGH)
    ankle = add(knee, d(shin), L_SHIN)
    toe = add(ankle, d(foot), L_FOOT)
    return [start, knee, ankle, toe]


def solve(p: Pose) -> Skeleton:
    front = p.view == "front"
    # pelvis from the anchor
    if front:
        pelvis = (p.x + p.shift[0], GROUND - (L_THIGH + L_SHIN) + p.shift[1])
    elif p.anchor == "knee":
        knee = (p.x, GROUND - 4)
        pelvis = add(knee, d(p.leg_r[0]), -L_THIGH)
    else:
        ankle = (p.x, GROUND - 2)
        pelvis = add(add(ankle, d(p.leg_r[1]), -L_SHIN), d(p.leg_r[0]), -L_THIGH)

    top = add(pelvis, d(p.spine), L_SPINE)
    mid = ((pelvis[0] + top[0]) / 2, (pelvis[1] + top[1]) / 2)
    perp = d(p.spine + 90)
    ctrl = add(mid, perp, -p.bulge * 2)  # quadratic control point: offset of the curve's middle = bulge
    curve = [
        (
            (1 - s) ** 2 * pelvis[0] + 2 * (1 - s) * s * ctrl[0] + s**2 * top[0],
            (1 - s) ** 2 * pelvis[1] + 2 * (1 - s) * s * ctrl[1] + s**2 * top[1],
        )
        for s in (i / 12 for i in range(13))
    ]
    neck_top = add(top, d(p.neck), L_NECK * p.neck_scale)
    head = add(neck_top, d(p.neck), R_HEAD)
    sk = Skeleton(pelvis, top, curve, head, neck_top)

    side_vec = d(p.spine + 90)
    for side, sign in (("r", 1), ("l", -1)):
        arm = p.arm_r if side == "r" else p.arm_l
        if front:
            sh = add(add(top, side_vec, sign * (HALF_SHOULDERS + p.shoulder_spread)), (0, -1), p.shoulder_lift)
            u, f = (arm[0], arm[1]) if side == "r" else (mirror(arm[0]), mirror(arm[1]))
        else:
            sh, (u, f) = top, arm
        elbow = add(sh, d(u), L_UPPER)
        sk.arms[side] = [sh, elbow, add(elbow, d(f), L_FORE)]

        leg = p.leg_r if side == "r" else p.leg_l
        if front:
            hip = add(pelvis, side_vec, sign * HALF_HIPS)
            spread = p.legs_straight_to if p.legs_straight_to is not None else 14
            foot = (p.x + sign * spread, GROUND - 2)
            knee = ((hip[0] + foot[0]) / 2, (hip[1] + foot[1]) / 2)
            sk.legs[side] = [hip, knee, foot, add(foot, (sign, 0), L_FOOT * 0.6)]
        else:
            sk.legs[side] = leg_points(pelvis, leg)
    if front:
        # shoulders line
        sk.arms["girdle"] = [sk.arms["l"][0], sk.arms["r"][0]]
        sk.legs["girdle"] = [sk.legs["l"][0], sk.legs["r"][0]]
    return sk


def render(p: Pose) -> Image.Image:
    sk = solve(p)
    img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    layer_far = Image.new("RGBA", img.size, (0, 0, 0, 0))
    far, near = ImageDraw.Draw(layer_far), ImageDraw.Draw(img)
    sc = lambda pts: [(x * S, y * S) for x, y in pts]

    def poly(draw, pts, width, color):
        pts = sc(pts)
        draw.line(pts, fill=color, width=width * S, joint="curve")
        r = width * S / 2
        for x, y in pts:
            draw.ellipse((x - r, y - r, x + r, y + r), fill=color)

    near.line(sc([(24, GROUND), (W - 24, GROUND)]), fill=GROUND_COLOR, width=2 * S)
    front = p.view == "front"
    far_color = NEAR if front else (255, 255, 255, 255)
    target = near if front else far
    poly(target, sk.arms["l"], 5, far_color)
    poly(target, sk.legs["l"], 6, far_color)
    if not front:
        # far limbs: draw opaque on their own layer, then fade the layer (no overlap artefacts)
        alpha = layer_far.getchannel("A").point(lambda a: a * FAR[3] // 255)
        tinted = Image.new("RGBA", img.size, FAR[:3] + (0,))
        tinted.putalpha(alpha)
        img.alpha_composite(tinted)
    if front:
        poly(near, sk.arms["girdle"], 6, NEAR)
        poly(near, sk.legs["girdle"], 6, NEAR)
    poly(near, sk.spine_curve, 7, NEAR)
    poly(near, [sk.neck_base, sk.neck_top], 6, NEAR)
    hx, hy = sk.head[0] * S, sk.head[1] * S
    r = R_HEAD * S
    near.ellipse((hx - r, hy - r, hx + r, hy + r), fill=NEAR)
    poly(near, sk.arms["r"], 6, NEAR)
    poly(near, sk.legs["r"], 7, NEAR)
    return img.resize((W, H), Image.LANCZOS)


def save_apng(anim: Callable[[float], Pose], path: Path, frames: int = 24, ms: int = 100, colors: int = 8) -> int:
    # One accent colour + antialiasing: an 8-colour palette with alpha is visually clean on both themes
    # and ~4× smaller than RGBA frames (traffic economy is a product requirement). 24 frames ≈ 2.4 s loop.
    imgs = [render(anim(i / frames)).quantize(colors=colors, method=Image.Quantize.FASTOCTREE) for i in range(frames)]
    path.parent.mkdir(parents=True, exist_ok=True)
    imgs[0].save(path, save_all=True, append_images=imgs[1:], duration=ms, loop=0, disposal=1, blend=0, optimize=True)
    return path.stat().st_size


STAND = Pose()
FRONT = Pose(view="front", arm_r=(172.0, 176.0), arm_l=(172.0, 176.0))
__all__ = ["Pose", "STAND", "FRONT", "keyframes", "save_apng", "render", "replace"]
