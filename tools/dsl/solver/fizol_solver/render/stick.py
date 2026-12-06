"""`stick-2d`: the schematic figure as an APNG with transparency (the style of tools/illustrations).

One accent colour, far limbs translucent, transparent background: the same file works on the dark
and the light theme. An 8-colour palette keeps the file small; identical consecutive frames merge.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from .common import EMERALD, FAR_ALPHA, GROUND_COLOUR, ROLE_COLOURS, H, W, Camera, fit, strokes

S = 3  # supersampling


def _draw_frame(frame: dict, cam: Camera, f, size: tuple[int, int] = (W, H)) -> Image.Image:
    """One frame, transparent, at `size` (drawn supersampled at the base size, then scaled)."""
    img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    near = ImageDraw.Draw(img)
    if f.ground_visible():
        near.line([(24 * S, f.dy * S), ((W - 24) * S, f.dy * S)], fill=GROUND_COLOUR, width=2 * S)

    def poly(draw, pts, width, fill=False, closed=False, colour=EMERALD):
        pts = [(x * S, y * S) for x, y in (f.px(p) for p in pts)]
        if fill:
            draw.polygon(pts, fill=colour + (255,))
            return
        if closed:
            pts = pts + pts[:1]
        draw.line(pts, fill=colour + (255,), width=int(f.w(width) * S), joint="curve")
        r = f.w(width) * S / 2
        for x, y in pts:
            draw.ellipse((x - r, y - r, x + r, y + r), fill=colour + (255,))

    ss, centre, radius = strokes(frame, cam)
    # far strokes: drawn opaque on a layer per colour, then faded as a whole (no overlap artefacts)
    for colour in dict.fromkeys(s.rgb for s in ss if s.far):
        far_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        far = ImageDraw.Draw(far_layer)
        for s in ss:
            if s.far and s.rgb == colour:
                poly(far, s.points, s.width, s.fill, s.closed)
        alpha = far_layer.getchannel("A").point(lambda a: a * FAR_ALPHA // 255)
        tinted = Image.new("RGBA", img.size, colour + (0,))
        tinted.putalpha(alpha)
        img.alpha_composite(tinted)
        near = ImageDraw.Draw(img)
    for s in ss:
        if not s.far:
            poly(near, s.points, s.width, s.fill, s.closed, s.rgb)
    cx, cy = f.px(centre)
    r = radius * f.scale * S
    near.ellipse((cx * S - r, cy * S - r, cx * S + r, cy * S + r), fill=EMERALD + (255,))
    return img.resize(size, Image.LANCZOS)


COLOURS_PER_HUE = 8  # palette entries one accent colour needs (its edge shades, the far limbs, the floor)


def render_apng(frames_doc: dict, cam: Camera, path: Path, colours: int | None = None) -> int:
    frames = frames_doc["frames"]
    if colours is None:  # a weapon drawn in its own colour needs its own shades in the palette
        hues = 1 + len({p.get("role") for f in frames[:1] for p in f.get("props", []) if p.get("role") in ROLE_COLOURS})
        colours = COLOURS_PER_HUE * hues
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
