"""`svg-anim`: the same figure as a self-contained animated SVG (SMIL), no scripts.

Each stroke is one `<path>` whose `d` is animated through the frames; the head is a circle with
animated centre. The colour is fixed (emerald, far limbs translucent): an SVG shown through `<img>`
cannot inherit the page's CSS, so `currentColor` would not follow the app theme.
"""

from __future__ import annotations

from pathlib import Path

from .common import EMERALD, FAR_ALPHA, H, W, Camera, fit, strokes


def _d(points, closed: bool = False) -> str:
    return "M" + "L".join(f"{round(x)} {round(y)}" for x, y in points) + ("Z" if closed else "")


def _ring(f, ring) -> tuple[int, int, int] | None:
    if ring is None:
        return None
    x, y = f.px((ring[0], ring[1]))
    return round(x), round(y), round(ring[2] * f.scale)


def render_svg(frames_doc: dict, cam: Camera, path: Path) -> int:
    frames = frames_doc["frames"]
    f = fit(frames, cam)
    fps = frames_doc["fps"]
    per_frame = []
    for frame in frames:
        ss, centre, radius = strokes(frame, cam)
        per_frame.append(([(_d((f.px(p) for p in s.points), s.fill or s.closed), s.width, s.far, s.fill, _ring(f, s.ring), s.colour) for s in ss], f.px(centre), radius * f.scale))
    per_frame.append(per_frame[0])  # close the loop smoothly
    dur = f"{len(frames) / fps:.2f}s"
    colour = "#{:02x}{:02x}{:02x}".format(*EMERALD)
    far_opacity = round(FAR_ALPHA / 255, 2)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f'<g fill="none" stroke="{colour}" stroke-linecap="round" stroke-linejoin="round">',
    ]
    if f.ground_visible():
        parts.append(f'<path d="M24 {round(f.dy)}H{W - 24}" stroke="#94a3b8" stroke-opacity=".43" stroke-width="2"/>')
    strokes0 = per_frame[0][0]
    far_paths, near_paths = [], []
    for index, (_, width, far, filled, ring, own) in enumerate(strokes0):
        tint = "" if own is None else ' stroke="#{:02x}{:02x}{:02x}"'.format(*own)  # a weapon: its own colour
        if ring is not None:  # a prop's sphere: a circle with an animated centre, not a polygon
            el = f'<circle cx="{ring[0]}" cy="{ring[1]}" r="{ring[2]}"{tint} stroke-width="{round(f.w(width), 1)}">'
            for attr, k in (("cx", 0), ("cy", 1)):
                track = [str(frame[0][index][4][k]) for frame in per_frame]
                if len(set(track)) > 1:
                    el += f'<animate attributeName="{attr}" dur="{dur}" repeatCount="indefinite" values="{";".join(track)}"/>'
            (far_paths if far else near_paths).append(el + "</circle>")
            continue
        values = ";".join(frame[0][index][0] for frame in per_frame)
        static = len(set(frame[0][index][0] for frame in per_frame)) == 1
        anim = "" if static else f'<animate attributeName="d" dur="{dur}" repeatCount="indefinite" values="{values}"/>'
        paint = f' fill="{colour}" stroke-width="{round(f.w(2), 1)}"' if filled else f' stroke-width="{round(f.w(width), 1)}"'
        el = f'<path d="{strokes0[index][0]}"{tint}{paint}>{anim}</path>'
        (far_paths if far else near_paths).append(el)
    if far_paths:
        parts.append(f'<g opacity="{far_opacity}">' + "".join(far_paths) + "</g>")  # the group fades as a whole
    parts += near_paths
    parts.append("</g>")
    (cx0, cy0), r = per_frame[0][1], per_frame[0][2]
    cxs = ";".join(str(round(fr[1][0])) for fr in per_frame)
    cys = ";".join(str(round(fr[1][1])) for fr in per_frame)
    head = f'<circle cx="{round(cx0)}" cy="{round(cy0)}" r="{round(r)}" fill="{colour}">'
    if len(set(cxs.split(";"))) > 1:
        head += f'<animate attributeName="cx" dur="{dur}" repeatCount="indefinite" values="{cxs}"/>'
    if len(set(cys.split(";"))) > 1:
        head += f'<animate attributeName="cy" dur="{dur}" repeatCount="indefinite" values="{cys}"/>'
    parts.append(head + "</circle></svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(parts))
    return path.stat().st_size
