"""Contacts: kneeling and all-fours rest on their supports; planted contacts do not slide."""

import numpy as np

from fizol_solver import solve_document


def test_kneeling_rests_on_knees_and_shins(doc):
    r = solve_document(doc('  step "Look down" 1s flow:\n    neck: flex 20\n    ground-lock: knees, shins\n', start="kneeling"))
    assert r.ok, r.diagnostics.render()
    fk = r.solved[1].placement.fk
    for surface in ("knee_left", "shin_right"):
        assert abs(fk.surface(surface)[:, 1]).max() < 0.02


def test_closed_chain_keeps_hands_and_knees_planted(doc):
    body = """  step "Cat" 1.2s flow:
    spine: flex 30
    chest: flex 10
    ground-lock: hands, knees, shins
"""
    r = solve_document(doc(body, start="all-fours"))
    assert r.ok, r.diagnostics.render()
    start, cat = r.solved
    rel = lambda fk: np.vstack([fk.surface(s) for s in cat.key.surfaces])[:, [0, 2]]  # noqa: E731
    a, b = rel(start.placement.fk), rel(cat.placement.fk)
    assert np.abs((a - a.mean(axis=0)) - (b - b.mean(axis=0))).max() < 0.02
    assert "contacts.settle" in [d.code for d in r.diagnostics.items]


def test_floor_penetration_names_the_point(doc):
    r = solve_document(doc('  step "Fold" 1s flow:\n    hips: flex 130\n    spine: flex 60\n    neck: flex 50\n    ground-lock: knees, shins\n    balance: off\n', start="kneeling"))
    errors = [d for d in r.diagnostics.errors if d.code == "floor.penetration"]
    assert errors and "head" in errors[0].message


def test_scapula_moves_the_shoulder_not_the_arm(doc):
    r = solve_document(doc('  step "Shrug" 1s flow:\n    scapulae: elevate 30\n    ground-lock: feet\n'))
    stand, shrug = (k.placement.fk for k in r.solved)
    assert shrug.p["shoulder_left"][1] - stand.p["shoulder_left"][1] > 0.05
    arm = shrug.p["elbow_left"] - shrug.p["shoulder_left"]
    assert abs(arm[0]) < 1e-6 and arm[1] < 0  # still hanging straight down
