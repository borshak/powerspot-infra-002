"""What every 2D renderer shares: cameras, the figure's strokes, fitting the figure into the frame.

Renderers are a registry (ADR-0009 D5): each takes the solver's frames and a camera and writes a
file. Camera, framing and style are pipeline configuration, not part of the motion description.

Framing. Without `focus` the whole figure stands on the floor line. With `focus` (a region from the
rig: `head`, `upper-body`, `hands`, `feet`) the camera frames that region close up — neck rolls or
wrist rotations read better near than on a full-height figure. Close-ups of the arms draw the hand
as a palm with a thumb, so forearm rotation and wrist bends are visible.

Props come as spheres and polylines (frames contract): a sphere is drawn as a circle outline, so a
kettlebell reads as a ring with its handle, apart from the filled head. They are drawn last, in a
fixed order, so the SVG renderer can animate them stroke by stroke.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

W, H = 320, 240
GROUND = 212  # px: the floor line of a full-figure frame
MAX_SCALE = 100.0  # px per metre: a 1.75 m figure stands about 175 px tall
MAX_FOCUS_SCALE = 700.0
PAD = 14
FOCUS_FILL = 0.84  # share of the frame a close-up region may take

EMERALD = (16, 185, 129)  # primary-500: one accent colour that reads on dark and light themes
ORANGE = (249, 115, 22)  # orange-500: weapons, told apart from the figure at a glance
# a prop's colour by its registry `role` (frames `props[].role`); the figure's colour for the rest
ROLE_COLOURS = {"weapon": ORANGE}
FAR_ALPHA = 120
GROUND_COLOUR = (148, 163, 184, 110)  # slate-400, translucent
PALM_FOCUS = {"hands", "upper-body"}
SPHERE_POINTS = 20  # a prop's sphere as a polygon


@dataclass(frozen=True)
class Region:
    joints: tuple[str, ...]
    tips: tuple[str, ...]
    head: bool


@dataclass(frozen=True)
class Camera:
    """An orthographic camera turned `yaw` degrees around the figure and raised `pitch` degrees.

    yaw 0 looks at the front; 90 looks from the figure's right side (the figure faces screen right);
    -90 from its left side; 30–45 is a three-quarter view. pitch > 0 looks slightly from above.
    """

    yaw: float = 90.0
    pitch: float = 0.0
    focus: str | None = None
    region: Region | None = None

    def project(self, p) -> tuple[float, float]:
        x, y, z = p
        a, e = math.radians(self.yaw), math.radians(self.pitch)
        sx = x * math.cos(a) + z * math.sin(a)
        depth = -x * math.sin(a) + z * math.cos(a)  # towards the camera
        return sx, y * math.cos(e) - depth * math.sin(e)

    @property
    def view(self) -> str:
        return "front" if abs(self.yaw) < 60 else "side"

    def near_side(self) -> str:
        """The body side closer to the camera (drawn last and opaque)."""
        if abs(self.yaw) < 20:
            return "both"
        return "right" if self.yaw > 0 else "left"

    @property
    def palms(self) -> bool:
        return self.focus in PALM_FOCUS


def camera_from(config: dict | None, rig_raw: dict | None = None) -> Camera:
    config = config or {}
    focus = config.get("focus")
    region = None
    if focus:
        regions = (rig_raw or {}).get("focus", {})
        if focus not in regions:
            raise ValueError(f"unknown focus {focus!r}; the rig defines {', '.join(regions) or 'none'}")
        r = regions[focus]
        region = Region(tuple(r["joints"]), tuple(r.get("tips", [])), bool(r.get("head")))
    view, facing = config.get("camera", "side"), config.get("facing", "right")
    sign = 1 if facing == "right" else -1
    defaults = {"front": (0.0, 0.0), "side": (90.0 * sign, 0.0), "oblique": (35.0 * sign, 12.0)}
    if view not in defaults:
        raise ValueError(f"unknown camera {view!r}; known: {', '.join(defaults)}")
    yaw, pitch = defaults[view]
    return Camera(yaw=float(config.get("yaw", yaw)), pitch=float(config.get("pitch", pitch)), focus=focus, region=region)


@dataclass
class Stroke:
    points: list[tuple[float, float]]  # metres, projected
    width: float  # px at full-figure scale
    far: bool
    fill: bool = False  # a closed, filled shape (the palm)
    closed: bool = False  # a closed outline (a prop's sphere)
    ring: tuple[float, float, float] | None = None  # the sphere as (cx, cy, r), for renderers that draw circles
    colour: tuple[int, int, int] | None = None  # None: the figure's colour

    @property
    def rgb(self) -> tuple[int, int, int]:
        return self.colour or EMERALD


def strokes(frame: dict, cam: Camera) -> tuple[list[Stroke], tuple[float, float], float]:
    j, tips = frame["joints"], frame["tips"]
    pr = cam.project
    near = cam.near_side()

    def is_far(side: str) -> bool:
        return near != "both" and side != near

    def limb(side: str, names: list[str], tip: str, width: float) -> list[Stroke]:
        pts = [pr(j[f"{n}_{side}"]) for n in names]
        palm = cam.palms and tip == "wrist" and "palms" in frame
        if not palm:
            pts.append(pr(tips[f"{tip}_{side}"]))
        out = [Stroke(pts, width, far=is_far(side))]
        if palm:
            hand = frame["palms"][side]
            out.append(Stroke([pr(p) for p in hand["poly"]], 2, far=is_far(side), fill=True))
            out.append(Stroke([pr(p) for p in hand["thumb"]], width * 0.7, far=is_far(side)))
        return out

    out: list[Stroke] = []
    far_side, near_side = ["left", "right"] if near in ("right", "both") else ["right", "left"]  # far side first
    out += limb(far_side, ["hip", "knee", "ankle"], "ankle", 6)
    out += limb(far_side, ["scapula", "shoulder", "elbow", "wrist"], "wrist", 5)
    if cam.view == "front":
        out.append(Stroke([pr(j["hip_left"]), pr(j["hip_right"])], 6, False))
        out.append(Stroke([pr(j["shoulder_left"]), pr(j["scapula_left"]), pr(j["neck"]), pr(j["scapula_right"]), pr(j["shoulder_right"])], 6, False))
    out.append(Stroke([pr(j[b]) for b in ("pelvis", "spine", "chest", "neck")], 7, False))
    out.append(Stroke([pr(j["neck"]), pr(j["head"])], 6, False))
    out += limb(near_side, ["hip", "knee", "ankle"], "ankle", 7)
    out += limb(near_side, ["scapula", "shoulder", "elbow", "wrist"], "wrist", 6)
    for prop in frame.get("props", []):
        held = prop["held"]
        far = held is not None and "_" in held and is_far(held.rsplit("_", 1)[1])  # in both hands (`hands`): near
        colour = ROLE_COLOURS.get(prop.get("role", "apparatus"))
        for sphere in prop["spheres"]:
            cx, cy = pr(sphere["centre"])
            r = sphere["radius"]
            ring = [(cx + r * math.cos(a), cy + r * math.sin(a)) for a in (2 * math.pi * k / SPHERE_POINTS for k in range(SPHERE_POINTS))]
            out.append(Stroke(ring, 3, far, closed=True, ring=(cx, cy, r), colour=colour))
        for line in prop["lines"]:
            out.append(Stroke([pr(q) for q in line], 3, far, colour=colour))
    centre = pr(frame["head"]["centre"])
    return out, centre, frame["head"]["radius"]


@dataclass
class Fit:
    scale: float  # px per metre
    dx: float
    dy: float  # px of the floor (y = 0)
    width: int = W
    height: int = H
    stroke: float = 1.0  # stroke widths grow in close-ups

    def px(self, p: tuple[float, float]) -> tuple[float, float]:
        return (self.dx + p[0] * self.scale, self.dy - p[1] * self.scale)

    def ground_visible(self) -> bool:
        return self.dy <= self.height - 2

    def w(self, width: float) -> float:
        return width * self.stroke


def _region_points(frame: dict, cam: Camera) -> list[tuple[float, float]]:
    pr, r = cam.project, cam.region
    pts = [pr(frame["joints"][b]) for b in r.joints]
    pts += [pr(frame["tips"][b]) for b in r.tips]
    if cam.palms and "palms" in frame:
        for hand in frame["palms"].values():
            pts += [pr(p) for p in hand["poly"] + hand["thumb"]]
    if r.head:
        cx, cy = pr(frame["head"]["centre"])
        rad = frame["head"]["radius"]
        pts += [(cx - rad, cy - rad), (cx + rad, cy + rad)]
    return pts


def fit(frames: list[dict], cam: Camera, width: int = W, height: int = H, ground: int = GROUND) -> Fit:
    if cam.region is not None:
        pts = [p for frame in frames for p in _region_points(frame, cam)]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        scale = min(MAX_FOCUS_SCALE, width * FOCUS_FILL / max(x1 - x0, 1e-6), height * FOCUS_FILL / max(y1 - y0, 1e-6))
        dx = width / 2 - (x0 + x1) / 2 * scale
        dy = height / 2 + (y0 + y1) / 2 * scale
        return Fit(scale, dx, dy, width, height, stroke=min(2.4, max(1.0, (scale / MAX_SCALE) ** 0.5)))
    xs, ys = [], []
    for frame in frames:
        ss, centre, radius = strokes(frame, cam)
        for s in ss:
            for x, y in s.points:
                xs.append(x)
                ys.append(y)
        xs += [centre[0] - radius, centre[0] + radius]
        ys.append(centre[1] + radius)
    x0, x1, y1 = min(xs), max(xs), max(max(ys), 0.01)
    scale = min(MAX_SCALE, (width - 2 * PAD) / max(x1 - x0, 1e-6), (ground - PAD) / y1)
    dx = width / 2 - (x0 + x1) / 2 * scale
    return Fit(scale, dx, ground, width, height)


__all__ = ["Camera", "camera_from", "Region", "Stroke", "strokes", "Fit", "fit", "W", "H", "GROUND", "EMERALD", "FAR_ALPHA", "GROUND_COLOUR"]
