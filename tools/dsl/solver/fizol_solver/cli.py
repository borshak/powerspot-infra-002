"""`fizol-build`: motion descriptions → illustrations, with diagnostics for the authoring loop.

    fizol-build content/motions --out build/fizol [--config content/motions/render.yaml]
                [--styles stick-2d,svg-anim,sheet] [--fps 10] [--json] [--gallery]
    fizol-build content/motions --out content/media --config content/motions/render.yaml --styles media

Exit code 1 when any document has errors (a falling pose, a parse error, an unsupported feature).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from .contract import REPORT_VERSION, check
from .pipeline import Result, solve_document
from .render.common import Camera, camera_from
from .render.gallery import entry_from, render_gallery
from .render.sheet import render_sheet
from .render.stick import render_apng
from .render.svg import render_svg


def _stick(result: Result, cam: Camera, out: Path, slug: str) -> Path:
    path = out / f"{slug}.png"
    render_apng(result.frames, cam, path)
    return path


def _svg(result: Result, cam: Camera, out: Path, slug: str) -> Path:
    path = out / f"{slug}.svg"
    render_svg(result.frames, cam, path)
    return path


def _sheet(result: Result, cam: Camera, out: Path, slug: str) -> Path:
    path = out / f"{slug}.sheet.png"
    render_sheet(result.keys, cam, path, title=f"{slug} - {result.name}")
    return path


# Renderer registry (ADR-0009 D5): a new style is a new entry; external renderers (Blender…) are a seam.
RENDERERS = {"stick-2d": _stick, "svg-anim": _svg, "sheet": _sheet}

# The illustration a motion ships as (`media` in the render config): SVG by default; animated PNG
# stays a first-class format — it is also what processed photos will arrive as (a seam).
MEDIA_STYLES = {"svg": "svg-anim", "apng": "stick-2d"}
DEFAULT_MEDIA = "svg"


def _media(result: Result, cam: Camera, out: Path, slug: str, config: dict) -> Path:
    kind = config.get("media", DEFAULT_MEDIA)
    if kind not in MEDIA_STYLES:
        raise ValueError(f"{slug}: unknown media {kind!r}; known: {', '.join(MEDIA_STYLES)}")
    return RENDERERS[MEDIA_STYLES[kind]](result, cam, out, slug)


def collect(inputs: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in inputs:
        path = Path(raw)
        if path.is_dir():
            files += sorted(p for p in path.rglob("*") if p.suffix in (".fizol", ".posecode"))
        else:
            files.append(path)
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fizol-build", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--config", type=Path, help="render config: defaults and per-slug camera")
    ap.add_argument("--styles", default="stick-2d,svg-anim,sheet", help="renderers, or `media`: the format each motion ships as (render config `media`)")
    ap.add_argument("--fps", type=float, default=10.0, help="frames per second; a motion's `fps` in the render config wins")
    ap.add_argument("--json", action="store_true", help="print the report as JSON (schema/report.schema.json)")
    ap.add_argument("--frames", action="store_true", help="also write <slug>.frames.json (schema/frames.schema.json)")
    ap.add_argument("--gallery", action="store_true", help="also write <out>/index.html: every motion on one page, with playback controls")
    args = ap.parse_args(argv)

    config = yaml.safe_load(args.config.read_text()) if args.config else {}
    defaults = (config or {}).get("defaults", {})
    per_slug = (config or {}).get("motions", {}) or {}
    styles = [s.strip() for s in args.styles.split(",") if s.strip()]
    unknown = [s for s in styles if s not in RENDERERS and s != "media"]
    if unknown:
        print(f"unknown style(s): {', '.join(unknown)}; known: {', '.join(RENDERERS)}", file=sys.stderr)
        return 2

    report, failed, entries = [], 0, []
    for path in collect(args.inputs):
        slug = path.stem
        motion_config = {**defaults, **per_slug.get(slug, {})}
        result = solve_document(path, fps=float(motion_config.get("fps", args.fps)))
        cam = camera_from(motion_config, result.rig.raw)
        written, files = [], {}
        if result.frames is not None:
            for style in styles:
                out = _media(result, cam, args.out, slug, motion_config) if style == "media" else RENDERERS[style](result, cam, args.out, slug)
                written.append({"style": style, "file": str(out), "bytes": out.stat().st_size})
                files[MEDIA_STYLES[motion_config.get("media", DEFAULT_MEDIA)] if style == "media" else style] = out
            if args.frames:
                check("frames", result.frames)  # the contract with any renderer, ours or external
                (args.out / f"{slug}.frames.json").write_text(json.dumps(result.frames))
        failed += not result.ok
        report.append({"slug": slug, "ok": result.ok, **({"fizol": result.fizol} if result.fizol else {}), "diagnostics": result.diagnostics.as_json(), "files": written})
        if args.gallery:
            entries.append(entry_from(slug, result.name, result.ok, result.diagnostics.as_json(), result.frames, files))
        if not args.json:
            status = "ok" if result.ok else "FAILED"
            sizes = ", ".join(f"{w['style']} {w['bytes'] // 1024} KiB" for w in written)
            print(f"{slug}: {status}  ({sizes})")
            for line in result.diagnostics.render().splitlines():
                print(f"  {line}")
    if args.gallery:
        page = args.out / "index.html"
        size = render_gallery(entries, page)
        if not args.json:
            print(f"gallery: {page} ({size // 1024} KiB)")
    if args.json:
        print(json.dumps({"version": REPORT_VERSION, "documents": report}, indent=2, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
