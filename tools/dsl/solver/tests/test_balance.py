"""Balance semantics (ADR-0009 D4): a falling pose is an error, `auto` fixes it, `hinge` keeps the
pelvis back. Numbers are the spike's check (docs/spikes/0001 §5.2) reproduced by the solver."""

import numpy as np

from fizol_solver import solve_document

README_SQUAT = """  step "Descend" 1.6s settle:
    hips: flex 80
    knees: flex 95
    ankles: dorsiflex 14
    ground-lock: feet
{balance}  step "Drive up" 1.2s drive:
    hips: flex 0
    knees: flex 0
    ankles: dorsiflex 0
    ground-lock: feet
"""


def codes(result, level=None):
    return [d.code for d in result.diagnostics.items if level is None or d.level == level]


def test_standing_is_balanced(doc):
    r = solve_document(doc('  step "Stand" 1s linear:\n    neck: flex 5\n    ground-lock: feet\n'))
    assert r.ok
    assert all(k.balance.margin > 0.04 for k in r.solved)


def test_posecode_readme_squat_falls_backward(doc):
    r = solve_document(doc(README_SQUAT.format(balance="")))
    assert not r.ok
    fall = [d for d in r.diagnostics.errors if d.code == "balance.fall"]
    assert len(fall) == 1 and fall[0].where == "Descend"
    assert fall[0].data["direction"] == "backward"
    assert fall[0].data["outside_m"] > 0.1  # the spike measured 15 cm with a cruder model


def test_balance_auto_keeps_the_squat_standing(doc):
    r = solve_document(doc(README_SQUAT.format(balance="    balance: auto\n")))
    assert r.ok, r.diagnostics.render()
    descend = r.solved[1]
    assert descend.balance.margin >= 0.02
    assert "balance.auto" in codes(r, "info")


def test_balance_off_skips_the_check(doc):
    r = solve_document(doc(README_SQUAT.format(balance="    balance: off\n")))
    assert "balance.fall" not in codes(r)


def test_hinge_moves_the_pelvis_back_and_keeps_the_trunk_angle(doc):
    r = solve_document(doc('  step "Hinge" 1.2s flow:\n    pelvis: hinge 85\n    ground-lock: feet\n'))
    assert r.ok, r.diagnostics.render()
    standing, hinged = r.solved
    facing = np.array([0.0, 0.0, 1.0])
    ankle = hinged.placement.fk.p["ankle_left"]
    assert np.dot(hinged.placement.fk.p["pelvis"] - ankle, facing) < -0.05  # pelvis behind the feet
    assert abs(hinged.balance.com[2] - hinged.balance.centre[1]) < 0.01  # centre of mass over the middle of the feet
    fk = hinged.placement.fk
    trunk = fk.p["neck"] - fk.p["pelvis"]
    lean = np.degrees(np.arctan2(trunk[2], trunk[1]))
    assert 75 < lean < 95  # the trunk keeps the written 85° to the floor
