"""Renderers and the CLI over our own motions: every one builds without errors; SVG stays small."""

from pathlib import Path

from fizol_solver.cli import main

from conftest import MOTIONS


def test_our_motions_build_without_errors(tmp_path):
    code = main([str(MOTIONS), "--out", str(tmp_path), "--config", str(MOTIONS / "render.yaml"), "--styles", "stick-2d,svg-anim,sheet"])
    assert code == 0
    slugs = sorted(p.stem for p in MOTIONS.glob("*.fizol"))
    assert slugs
    for slug in slugs:
        png, svg = tmp_path / f"{slug}.png", tmp_path / f"{slug}.svg"
        assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
        text = svg.read_text()
        assert text.startswith("<svg") and "<script" not in text
        assert svg.stat().st_size <= 15 * 1024, f"{slug}.svg is {svg.stat().st_size} bytes"
        assert (tmp_path / f"{slug}.sheet.png").exists()


def test_failing_document_exits_with_1(tmp_path, doc):
    bad = doc('  step "Descend" 1s settle:\n    hips: flex 80\n    knees: flex 95\n    ground-lock: feet\n')
    assert main([str(bad), "--out", str(tmp_path), "--styles", "sheet"]) == 1
