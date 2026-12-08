"""Anchors (anchors.py): a solved motion is reproduced from its snapshot; an edited key is solved again."""

import json

import numpy as np

from fizol_solver import anchors, solve_document
from fizol_solver.cli import main

SQUAT = '  step "Down" 1s flow:\n    hips: flex 80\n    knees: flex 90\n    ankles: dorsiflex 20\n    ground-lock: feet\n    balance: auto\n  step "Up" 1s flow:\n    hips: flex 0\n    knees: flex 0\n    ankles: dorsiflex 0\n    ground-lock: feet\n'


def _frames_apart(a, b) -> float:
    return max(abs(x - y) for fa, fb in zip(a.frames["frames"], b.frames["frames"]) for j in fa["joints"] for x, y in zip(fa["joints"][j], fb["joints"][j]))


def test_an_anchored_solve_gives_the_solution_back_with_what_was_said(doc):
    path = doc(SQUAT)
    fresh = solve_document(path)
    again = solve_document(path, anchors=json.loads(json.dumps(fresh.anchors)))  # through the file's JSON
    assert _frames_apart(fresh, again) <= 1.5e-4  # the frames' own rounding (a last digit)
    for a, b in zip(fresh.solved, again.solved):
        assert np.allclose(a.placement.t, b.placement.t, atol=1e-9)
    assert [(d.level, d.code) for d in again.diagnostics.items] == [(d.level, d.code) for d in fresh.diagnostics.items]


def test_an_edited_step_is_solved_again_and_the_others_keep_their_anchors(doc):
    pinned = solve_document(doc(SQUAT)).anchors
    edited = solve_document(doc(SQUAT.replace("knees: flex 90", "knees: flex 95")), anchors=pinned)
    fresh = [d for d in edited.diagnostics.items if d.code == "anchors.fresh"]
    assert len(fresh) == 1 and fresh[0].data["keys"] == ["Down"]
    assert edited.anchors["keys"][0] == pinned["keys"][0]  # the start pose is kept as it was
    assert edited.anchors["keys"][1]["fingerprint"] != pinned["keys"][1]["fingerprint"]


def test_anchors_are_for_one_height(doc):
    path = doc(SQUAT)
    pinned = solve_document(path).anchors
    taller = solve_document(path, height=1.90, anchors=pinned)
    assert [d.data["keys"] for d in taller.diagnostics.items if d.code == "anchors.fresh"] == [["start", "Down", "Up"]]


def test_the_build_writes_anchors_on_request_and_reads_them_after(doc, tmp_path):
    path = doc(SQUAT, name="squat.fizol")
    pinned = anchors.path_for(path)
    assert main([str(path), "--out", str(tmp_path / "a"), "--styles", "sheet"]) == 0
    assert not pinned.exists()  # only on request
    assert main([str(path), "--out", str(tmp_path / "b"), "--styles", "sheet", "--anchor"]) == 0
    written = json.loads(pinned.read_text())
    assert written["version"] == anchors.ANCHORS_VERSION and [k["name"] for k in written["keys"]] == ["start", "Down", "Up"]
    path.write_text(path.read_text().replace("knees: flex 90", "knees: flex 95"))
    assert main([str(path), "--out", str(tmp_path / "c"), "--styles", "sheet", "--json"]) == 0
    assert main([str(path), "--out", str(tmp_path / "d"), "--styles", "sheet", "--fresh"]) == 0
