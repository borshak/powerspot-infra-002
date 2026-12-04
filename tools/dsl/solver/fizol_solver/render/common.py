"""What every 2D renderer shares: cameras, the figure's strokes, fitting the figure into the frame.

Renderers are a registry (ADR-0009 D5): each takes the solver's frames and a camera and writes a
file. Camera and style are pipeline configuration, not part of the motion description.
"""

from __future__ import annotations

from dataclasses import dataclass

W, H = 320, 240
GROUND = 212  # px: the floor line
MAX_SCALE = 100.0  # px per metre: a 1.75 m figure stands about 175 px tall
PAD = 14

EMERALD = (16, 185, 129)  # primary-500: one accent colour that reads on dark and light themes
FAR_ALPHA = 120
GROUND_COLOUR = (148, 163, 184, 110)  # slate-400, translucent


@dataclass(frozen=True)
class Camera:
    view: str = "side"  # side | front
    facing: str = "right"  # side view: which way the figure faces on screen

    def project(self, p) -> tuple[float, float]:
        x, y, z = p
        if self.view == "front":
            return x, y
        return (z, y) if self.facing == "right" else (-z, y)

    def near_side(self) -> str:
        """The body side closer to the camera (drawn last and opaque)."""
        if self.view == "front":
            return "both"
        return "right" if self.facing == "right" else "left"


def camera_from(config: dict | None) -> Camera:
    config = config or {}
    return Camera(view=config.get("camera", "side"), facing=config.get("facing", "right"))


@dataclass
class Stroke:
    points: list[tuple[float, float]]  # metres, projected
    width: float  # px
    far: bool


def strokes(frame: dict, cam: Camera) -> tuple[list[Stroke], tuple[float, float], float]:
    j, tips = frame["joints"], frame["tips"]
    pr = cam.project
    near = cam.near_side()

    def limb(side: str, names: list[str], tip: str | None, width: float) -> Stroke:
        pts = [pr(j[f"{n}_{side}"]) for n in names]
        if tip:
            pts.append(pr(tips[f"{tip}_{side}"]))
        return Stroke(pts, width, far=near != "both" and side != near)

    out: list[Stroke] = []
    sides = ["left", "right"] if near in ("right", "both") else ["right", "left"]  # far side first
    far_side, near_side = sides
    out.append(limb(far_side, ["hip", "knee", "ankle"], "ankle", 6))
    out.append(limb(far_side, ["scapula", "shoulder", "elbow", "wrist"], "wrist", 5))
    if cam.view == "front":
        out.append(Stroke([pr(j["hip_left"]), pr(j["hip_right"])], 6, False))
        out.append(Stroke([pr(j["shoulder_left"]), pr(j["scapula_left"]), pr(j["neck"]), pr(j["scapula_right"]), pr(j["shoulder_right"])], 6, False))
    out.append(Stroke([pr(j[b]) for b in ("pelvis", "spine", "chest", "neck")], 7, False))
    out.append(Stroke([pr(j["neck"]), pr(j["head"])], 6, False))
    out.append(limb(near_side, ["hip", "knee", "ankle"], "ankle", 7))
    out.append(limb(near_side, ["scapula", "shoulder", "elbow", "wrist"], "wrist", 6))
    centre = pr(frame["head"]["centre"])
    return out, centre, frame["head"]["radius"]


@dataclass
class Fit:
    scale: float
    dx: float
    ground: float = GROUND

    def px(self, p: tuple[float, float]) -> tuple[float, float]:
        return (self.dx + p[0] * self.scale, self.ground - p[1] * self.scale)


def fit(frames: list[dict], cam: Camera, width: int = W, ground: int = GROUND) -> Fit:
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
    return Fit(scale, dx, ground)


def to_px(points, f: Fit) -> list[tuple[float, float]]:
    return [f.px(p) for p in points]


__all__ = ["Camera", "camera_from", "Stroke", "strokes", "Fit", "fit", "to_px", "W", "H", "GROUND", "EMERALD", "FAR_ALPHA", "GROUND_COLOUR"]
