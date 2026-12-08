"""Renderers and the CLI over our own motions: every one builds without errors; SVG stays small."""

import json
from pathlib import Path


from fizol_solver.cli import main

from conftest import MOTIONS

SVG_BUDGET = 15 * 1024  # bytes: any illustration may take this much
# bytes per second of animation: a long motion (a get-up) may take more; a weapon drill moves the whole
# figure and the weapon in every frame (about 3 KiB/s)
SVG_PER_SECOND = 3.8 * 1024


def test_our_motions_build_without_errors_into_a_gallery(tmp_path):
    """Every style, the frames and the gallery in one build: solving our motions is the slow part."""
    code = main([str(MOTIONS), "--out", str(tmp_path), "--config", str(MOTIONS / "render.yaml"), "--styles", "stick-2d,svg-anim,sheet", "--frames", "--gallery"])
    assert code == 0
    slugs = sorted(p.stem for p in MOTIONS.glob("*.fizol"))
    assert slugs
    for slug in slugs:
        png, svg = tmp_path / f"{slug}.png", tmp_path / f"{slug}.svg"
        assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
        text = svg.read_text()
        assert text.startswith("<svg") and "<script" not in text
        frames = json.loads((tmp_path / f"{slug}.frames.json").read_text())
        seconds = len(frames["frames"]) / frames["fps"]
        budget = max(SVG_BUDGET, SVG_PER_SECOND * seconds)
        assert svg.stat().st_size <= budget, f"{slug}.svg is {svg.stat().st_size} bytes for {seconds:.1f} s (budget {budget:.0f})"
        assert (tmp_path / f"{slug}.sheet.png").exists()
    # the gallery: every motion with its steps
    page = (tmp_path / "index.html").read_text()
    for path in MOTIONS.glob("*.fizol"):
        assert f'id="{path.stem}"' in page
        assert f'src="{path.stem}.sheet.png"' in page
        assert f'href="#{path.stem}"' in page  # in the contents, a link to its card
    assert page.count("<svg") == len(list(MOTIONS.glob("*.fizol")))  # inlined: the page works as one file
    assert page.count('class="scrub"') == page.count("<svg")


def test_failing_document_exits_with_1(tmp_path, doc):
    bad = doc('  step "Descend" 1s settle:\n    hips: flex 80\n    knees: flex 95\n    ground-lock: feet\n')
    assert main([str(bad), "--out", str(tmp_path), "--styles", "sheet"]) == 1


def test_media_follows_the_render_config_and_apng_stays_available(tmp_path, doc):
    motion = doc('  step "Nod" 1s flow:\n    neck: flex 20\n    ground-lock: feet\n', name="nod.fizol")
    svg_cfg = tmp_path / "svg.yaml"
    svg_cfg.write_text("defaults: {media: svg}\n")
    apng_cfg = tmp_path / "apng.yaml"
    apng_cfg.write_text("defaults: {camera: front}\nmotions: {nod: {media: apng, focus: head}}\n")
    assert main([str(motion), "--out", str(tmp_path / "a"), "--config", str(svg_cfg), "--styles", "media"]) == 0
    assert [p.name for p in (tmp_path / "a").iterdir()] == ["nod.svg"]
    assert main([str(motion), "--out", str(tmp_path / "b"), "--config", str(apng_cfg), "--styles", "media"]) == 0
    assert [p.name for p in (tmp_path / "b").iterdir()] == ["nod.png"]


def test_media_is_a_webm_on_the_dark_card_by_default(tmp_path, doc):
    """The app's media format: VP9 WebM, opaque on the dark card (iPhone Safari drops WebM alpha), small."""
    import json as json_
    import subprocess

    from fizol_solver.render.webm import ffmpeg

    motion = doc('  step "Nod" 1s flow:\n    neck: flex 20\n    ground-lock: feet\n', name="nod.fizol")
    out = tmp_path / "out"
    assert main([str(motion), "--out", str(out), "--styles", "media"]) == 0
    video = out / "nod.webm"
    assert [p.name for p in out.iterdir()] == ["nod.webm"]
    assert video.read_bytes()[:4] == b"\x1a\x45\xdf\xa3"  # EBML: a Matroska/WebM file
    probe = subprocess.run([ffmpeg().replace("ffmpeg", "ffprobe"), "-v", "error", "-print_format", "json", "-show_streams", str(video)], capture_output=True, text=True, check=True)
    stream = json_.loads(probe.stdout)["streams"][0]
    assert stream["codec_name"] == "vp9" and (stream["width"], stream["height"]) == (640, 480)
    assert "alpha_mode" not in stream.get("tags", {})  # opaque: the same on every browser
    assert video.stat().st_size < 30 * 1024


def test_close_up_frames_the_region_larger_than_the_full_figure(doc):
    from fizol_solver import solve_document
    from fizol_solver.render.common import camera_from, fit

    r = solve_document(doc('  step "Tilt" 1s flow:\n    neck: abduct 30\n    ground-lock: feet\n'))
    frames = r.frames["frames"]
    full = fit(frames, camera_from({"camera": "front"}, r.rig.raw))
    close = fit(frames, camera_from({"camera": "front", "focus": "head"}, r.rig.raw))
    assert close.scale > 2.5 * full.scale
    assert not close.ground_visible() and full.ground_visible()


def test_close_up_of_the_hands_draws_palms(doc):
    from fizol_solver import solve_document
    from fizol_solver.render.common import camera_from, strokes

    r = solve_document(doc('  step "Turn" 1s flow:\n    shoulders: flex 70\n    forearms: pronate 80\n    ground-lock: feet\n'))
    frame = r.frames["frames"][-1]
    ss, _, _ = strokes(frame, camera_from({"camera": "oblique", "focus": "hands"}, r.rig.raw))
    assert sum(s.fill for s in ss) == 2  # a palm per hand


def test_webm_is_the_same_bytes_for_the_same_frames(tmp_path, doc):
    """psc locks media by hash: a rebuild of an unchanged motion may not look like a new file."""
    from fizol_solver import solve_document
    from fizol_solver.render.common import camera_from
    from fizol_solver.render.webm import render_webm

    r = solve_document(doc('  step "Nod" 1s flow:\n    neck: flex 20\n    ground-lock: feet\n'))
    a, b = tmp_path / "a.webm", tmp_path / "b.webm"
    render_webm(r.frames, camera_from({}), a)
    render_webm(r.frames, camera_from({}), b)
    assert a.read_bytes() == b.read_bytes()


def test_webm_keeps_the_alpha_channel_without_a_background(tmp_path, doc):
    import json as json_
    import subprocess

    from fizol_solver import solve_document
    from fizol_solver.render.common import camera_from
    from fizol_solver.render.webm import ffmpeg, render_webm

    r = solve_document(doc('  step "Nod" 1s flow:\n    neck: flex 20\n    ground-lock: feet\n'))
    video = tmp_path / "nod.webm"
    render_webm(r.frames, camera_from({}), video, background=None)
    probe = subprocess.run([ffmpeg().replace("ffmpeg", "ffprobe"), "-v", "error", "-print_format", "json", "-show_streams", str(video)], capture_output=True, text=True, check=True)
    assert json_.loads(probe.stdout)["streams"][0].get("tags", {}).get("alpha_mode") == "1"
