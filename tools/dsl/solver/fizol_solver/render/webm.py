"""`webm`: the schematic figure as a WebM video (VP9), transparent like the other renderers.

The media format of the app (owner's decision 2026-12-06): video is what filmed people will arrive
as, so the illustrations take the same path. The figure keeps its alpha channel (VP9 `yuva420p`) and
lies over the theme, as SVG and APNG did. Safari has shown WebM transparency as black (WebKit bug
275908): the owner checks on an iPhone first; if it fails there, `background` puts the figure on the
dark card's colour instead (`DARK_CARD`, the app's dark canvas) — one argument, no other change.

The frames are the stick renderer's, scaled for a phone screen, streamed raw into ffmpeg (libvpx-vp9
keeps the alpha channel; PyAV's muxer drops it). ffmpeg is a build tool here, like node for the
parser: `FIZOL_FFMPEG` or `ffmpeg` on PATH.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from PIL import Image

from .common import H, W, Camera, fit
from .stick import _draw_frame

DARK_CARD = (17, 24, 39)  # gray-900, the app's dark canvas: the opaque fallback (see above)
SCALE = 2  # 640×480: sharp on a phone's column (max-w-xl) without the weight of full HD
CRF = 50  # VP9 constant quality: flat colours and thin strokes stay clean (checked by eye at 50)
KEYFRAMES = 600  # frames between keyframes: a loop rarely needs more than its first


def ffmpeg() -> str:
    found = os.environ.get("FIZOL_FFMPEG") or shutil.which("ffmpeg")
    if not found:
        raise FileNotFoundError("the webm renderer needs ffmpeg (with libvpx): install it or set FIZOL_FFMPEG")
    return found


def render_webm(frames_doc: dict, cam: Camera, path: Path, background: tuple[int, int, int] | None = None) -> int:
    frames = frames_doc["frames"]
    f = fit(frames, cam)
    size = (W * SCALE, H * SCALE)
    path.parent.mkdir(parents=True, exist_ok=True)
    args = [
        ffmpeg(), "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{size[0]}x{size[1]}", "-framerate", str(frames_doc["fps"]), "-i", "-",
        "-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p" if background else "yuva420p",
        "-crf", str(CRF), "-b:v", "0", "-g", str(KEYFRAMES), "-an", str(path),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        for frame in frames:
            figure = _draw_frame(frame, cam, f, size)
            if background:
                card = Image.new("RGBA", size, background + (255,))
                card.alpha_composite(figure)
                figure = card
            proc.stdin.write(figure.tobytes())
        proc.stdin.close()
        error = proc.stderr.read().decode(errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed on {path.name}: {error.strip()}")
    return path.stat().st_size


__all__ = ["DARK_CARD", "ffmpeg", "render_webm"]
