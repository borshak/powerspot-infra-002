"""Contact sheet: every key pose in one PNG with its centre of mass and support — for review.

Made for the authoring loop (ADR-0009 D7): an LLM with vision or a person checks the poses against
the intent at a glance. The vertical line drops from the centre of mass to the floor; the blue bar
is the support; the label gives the balance margin (red when the figure would fall).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .common import EMERALD, Camera, fit, strokes

CELL_W, CELL_H, GROUND_IN_CELL, LABEL_H = 300, 280, 250, 34
FAR_COLOUR = (16, 185, 129, 110)
COM_COLOUR = (220, 38, 38, 255)
SUPPORT_COLOUR = (37, 99, 235, 255)


def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow without FreeType
        return ImageFont.load_default()


def render_sheet(keys: list[dict], cam: Camera, path: Path, title: str = "") -> None:
    cols = min(4, len(keys))
    rows = (len(keys) + cols - 1) // cols
    sheet = Image.new("RGBA", (CELL_W * cols, CELL_H * rows + LABEL_H), (255, 255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    draw.text((10, 8), title, fill=(17, 24, 39, 255), font=_font(18))
    f = fit(keys, cam, width=CELL_W, height=CELL_H, ground=GROUND_IN_CELL)
    for index, key in enumerate(keys):
        ox, oy = (index % cols) * CELL_W, (index // cols) * CELL_H + LABEL_H
        cell = Image.new("RGBA", (CELL_W, CELL_H), (255, 255, 255, 0))
        d = ImageDraw.Draw(cell)

        px = f.px

        floor = f.dy
        if f.ground_visible():
            d.line([(10, floor), (CELL_W - 10, floor)], fill=(148, 163, 184, 255), width=2)
        support = key.get("support") or []
        if support and f.ground_visible():
            pts = [px(cam.project((x, 0.0, z))) for x, z in support]
            if len(pts) >= 3:
                d.polygon(pts, outline=SUPPORT_COLOUR, width=3)
            else:
                d.line(pts, fill=SUPPORT_COLOUR, width=6)
        ss, centre, radius = strokes(key, cam)
        for s in ss:
            colour = (FAR_COLOUR if s.colour is None else s.colour + (FAR_COLOUR[3],)) if s.far else s.rgb + (255,)
            pts = [px(p) for p in s.points]
            if s.closed:
                pts = pts + pts[:1]
            if s.fill:
                d.polygon(pts, fill=colour)
            else:
                d.line(pts, fill=colour, width=int(f.w(s.width)), joint="curve")
        cx, cy = px(centre)
        r = radius * f.scale
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=EMERALD + (255,))
        mx, my = px(cam.project(key["com"]))
        gx, gy = px(cam.project((key["com"][0], 0.0, key["com"][2])))
        d.line([(mx, my), (gx, min(gy, CELL_H))], fill=COM_COLOUR, width=2)
        d.ellipse((mx - 5, my - 5, mx + 5, my + 5), outline=COM_COLOUR, width=3)
        margin = key.get("margin")
        bad = margin is not None and margin < 0 and key.get("balance") != "off"
        label = f"{key['label']}  ·  {'—' if margin is None else f'{margin * 100:+.1f} cm'}  ·  {key.get('balance', 'check')}"
        d.text((10, 6), label, fill=COM_COLOUR if bad else (17, 24, 39, 255), font=_font(14))
        sheet.alpha_composite(cell, (ox, oy))
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.convert("RGB").save(path)
