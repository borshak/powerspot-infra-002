"""`stick-2d`: the schematic figure as an APNG with transparency (the style of tools/illustrations).

One accent colour, far limbs translucent, transparent background: the same file works on the dark
and the light theme. An 8-colour palette keeps the file small; identical consecutive frames merge.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from .common import EMERALD, FAR_ALPHA, GROUND_COLOUR, H, W, Camera, fit, strokes

S = 3  # supersampling


def _draw_frame(frame: dict, cam: Camera, f) -> Image.Image:
    img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    far_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    near, far = ImageDraw.Draw(img), ImageDraw.Draw(far_layer)
    if f.ground_visible():
        near.line([(24 * S, f.dy * S), ((W - 24) * S, f.dy * S)], fill=GROUND_COLOUR, width=2 * S)

    def poly(draw, pts, width, fill=False, closed=False):
        pts = [(x * S, y * S) for x, y in (f.px(p) for p in pts)]
        if fill:
            draw.polygon(pts, fill=EMERALD + (255,))
            return
        if closed:
            pts = pts + pts[:1]
        draw.line(pts, fill=EMERALD + (255,), width=int(f.w(width) * S), joint="curve")
        r = f.w(width) * S / 2
        for x, y in pts:
            draw.ellipse((x - r, y - r, x + r, y + r), fill=EMERALD + (255,))

    ss, centre, radius = strokes(frame, cam)
    for s in ss:
        if s.far:
            poly(far, s.points, s.width, s.fill, s.closed)
    if any(s.far for s in ss):
        # far limbs: drawn opaque on their own layer, then faded as a whole (no overlap artefacts)
        alpha = far_layer.getchannel("A").point(lambda a: a * FAR_ALPHA // 255)
        tinted = Image.new("RGBA", img.size, EMERALD + (0,))
        tinted.putalpha(alpha)
        img.alpha_composite(tinted)
        near = ImageDraw.Draw(img)
    for s in ss:
        if not s.far:
            poly(near, s.points, s.width, s.fill, s.closed)
    cx, cy = f.px(centre)
    r = radius * f.scale * S
    near.ellipse((cx * S - r, cy * S - r, cx * S + r, cy * S + r), fill=EMERALD + (255,))
    return img.resize((W, H), Image.LANCZOS)


def render_apng(frames_doc: dict, cam: Camera, path: Path, colours: int = 8) -> int:
    frames = frames_doc["frames"]
    f = fit(frames, cam)
    ms = round(1000 / frames_doc["fps"])
    images: list[Image.Image] = []
    durations: list[int] = []
    for frame in frames:
        img = _draw_frame(frame, cam, f).quantize(colors=colours, method=Image.Quantize.FASTOCTREE)
        if images and img.tobytes() == images[-1].tobytes() and img.getpalette() == images[-1].getpalette():
            durations[-1] += ms
            continue
        images.append(img)
        durations.append(ms)
    path.parent.mkdir(parents=True, exist_ok=True)
    images[0].save(path, save_all=True, append_images=images[1:], duration=durations, loop=0, disposal=1, blend=0, optimize=True)
    return path.stat().st_size
