"""Fizol 0.2 (stage 1, kettlebells): props in the hands, lockout, the toes, dynamics (L2)."""

import numpy as np

from fizol_solver import solve_document
from fizol_solver.dynamics import zmp_track

KB = "  prop kb = kettlebell 16kg\n"
HANG = "    shoulder_right: abduct 12\n    carry: hand_right kb hang\n"  # the bell hangs clear of the thigh
RACK = "    shoulder_right: flex 20\n    elbow_right: flex 140\n    carry: hand_right kb rack\n"


def doc_with(doc, head: str, body: str, start: str = "standing", start_block: str = ""):
    """`doc` puts the start pose itself; this variant adds declarations and a start block."""
    path = doc(body)
    text = path.read_text()
    text = text.replace("  rig humanoid\n", "  rig humanoid\n" + head)
    if start_block:
        text = text.replace(f"  pose start = {start}\n", f"  pose start = {start}:\n{start_block}")
    path.write_text(text)
    return path


def test_a_bell_in_the_rack_moves_the_centre_of_mass_forward(doc):
    rack = "    shoulder_right: flex 20\n    elbow_right: flex 140\n"
    empty = solve_document(doc_with(doc, "", f'  step "Rack" 1s flow:\n{rack}    ground-lock: feet\n'))
    loaded = solve_document(doc_with(doc, KB, f'  step "Rack" 1s flow:\n{rack}    carry: hand_right kb rack\n    ground-lock: feet\n', start_block=HANG))
    assert empty.ok and loaded.ok, loaded.diagnostics.render()
    forward = loaded.solved[1].balance.com[2] - empty.solved[1].balance.com[2]
    assert 0.01 < forward < 0.06  # 16 kg at ~0.2 m in front of a 75 kg body
    bell = loaded.frames["frames"][-1]["props"][0]
    assert bell["held"] == "hand_right" and bell["prop"] == "kettlebell@1"


def test_lockout_holds_the_arm_straight_up_standing_and_lying(doc):
    standing = solve_document(doc_with(doc, KB, '  step "Press" 1s drive:\n    lockout: arm_right\n    ground-lock: feet\n', start_block=RACK))
    lying = solve_document(doc_with(doc, KB, '  step "Press" 1s drive:\n    lockout: arm_right\n    ground-lock: back, buttocks, legs\n', start="supine", start_block=RACK))
    for result in (standing, lying):
        assert result.ok, result.diagnostics.render()
        fk = result.solved[1].placement.fk
        arm = fk.p["wrist_right"] - fk.p["shoulder_right"]
        assert np.degrees(np.arccos(arm[1] / np.linalg.norm(arm))) < 3
        assert "lockout.miss" not in [d.code for d in result.diagnostics.items]


def test_a_bell_is_taken_only_where_it_stands_on_the_floor(doc):
    shallow = '  step "Take" 1s flow:\n    pelvis: hinge 30\n    carry: hand_right kb hang\n    reach: kb floor\n    ground-lock: feet\n'
    r = solve_document(doc_with(doc, KB, shallow))
    assert "prop.float" in [d.code for d in r.diagnostics.errors]


def test_a_bell_on_the_floor_stays_where_it_was_taken_and_put_down(doc):
    take = "    pelvis: hinge 120\n    knees: flex 80\n    ankles: dorsiflex 35\n    shoulder_right: flex 50\n"
    stand = "    pelvis: hinge 0\n    knees: flex 0\n    ankles: dorsiflex 0\n    shoulder_right: flex 0\n"
    body = (
        f'  step "Take" 1s flow:\n{take}    carry: hand_right kb hang\n    reach: kb floor\n    ground-lock: feet\n'
        f'  step "Stand" 1s flow:\n{stand}    ground-lock: feet\n'
        f'  step "Down" 1s flow:\n{take}    reach: kb floor\n    ground-lock: feet\n'
        f'  step "Let go" 1s flow:\n{stand}    release: kb\n    ground-lock: feet\n'
    )
    r = solve_document(doc_with(doc, KB, body, start_block="    shoulder_right: abduct 12\n"))
    assert r.ok, r.diagnostics.render()
    frames = r.frames["frames"]
    centres = np.array([f["props"][0]["spheres"][0]["centre"] for f in frames])
    free = [i for i, f in enumerate(frames) if f["props"][0]["held"] is None]
    assert free and free[0] == 0  # it starts on the floor
    assert np.allclose(centres[free, 1], 0.105, atol=1e-3)  # standing on the floor
    assert np.abs(np.diff(centres, axis=0)).max() < 0.3  # never jumps from one frame to the next
    taken = frames.index(next(f for f in frames if f["props"][0]["held"]))
    assert np.linalg.norm(centres[0] - centres[taken]) < 0.02  # it was where the hand took it


def test_on_the_toes_the_body_leans_in_over_them(doc):
    r = solve_document(doc('  step "Rise" 1s flow:\n    ankles: plantarflex 25\n    ground-lock: toes\n'))
    assert r.ok, r.diagnostics.render()
    on_toes = r.solved[1]
    up = on_toes.placement.R @ np.array([0.0, 1.0, 0.0])
    assert 2 < np.degrees(np.arccos(up[1])) < 10  # leans in a little, as a person on tiptoe does
    assert up[2] > 0  # forward, over the balls of the feet
    assert min(on_toes.placement.fk.surface("heel_left")[:, 1]) > 0.03  # the heels are up
    assert min(on_toes.placement.fk.tip("ankle_left")[1], on_toes.placement.fk.tip("ankle_right")[1]) > -0.005  # toes flat, not through the floor
    assert on_toes.balance.margin > 0


def test_dynamic_steps_lean_against_the_bell_and_pass_the_zmp(doc):
    swing = (
        '  step "Back" 1s flow:\n    pelvis: hinge 60\n    knees: flex 30\n    ankles: dorsiflex 10\n    shoulder_right: flex 5\n    ground-lock: feet\n    balance: dynamic\n'
        '  step "Up" 1s flow:\n    pelvis: hinge 0\n    knees: flex 0\n    ankles: dorsiflex 0\n    shoulder_right: flex 90\n    ground-lock: feet\n    balance: dynamic\n'
    )
    r = solve_document(doc_with(doc, KB, swing, start_block=HANG))
    assert r.ok, r.diagnostics.render()
    up = r.solved[2]
    assert [d for d in r.diagnostics.items if d.code == "balance.lean" and d.where == "Up"][0].data["shift_m"] < 0  # back, against the bell
    assert abs(float(np.dot(up.balance.com[[0, 2]] - up.balance.centre, [0, 1]))) < 0.01  # over the middle of the feet
    _, margins = zmp_track(r.frames)
    assert margins.min() > -0.02


def test_rising_onto_the_toes_too_fast_tips_the_figure(doc):
    # back down to the start pose exactly (`check`, not leaned), so the loop does not drift
    rise = '  step "Rise" {t}s snap:\n    ankles: plantarflex 25\n    ground-lock: toes\n    balance: dynamic\n  step "Down" {t}s settle:\n    ankles: plantarflex 0\n    ground-lock: feet\n'
    fast = solve_document(doc(rise.format(t=0.2)))
    assert "balance.zmp" in [d.code for d in fast.diagnostics.errors]
    slow = solve_document(doc(rise.format(t=1.5)))
    assert slow.ok, slow.diagnostics.render()


def test_both_hands_on_one_bell_grip_it_side_by_side(doc):
    swing = (
        '  step "Up" 0.6s flow:\n    pelvis: hinge 0\n    knees: flex 0\n    ankles: dorsiflex 0\n    shoulders: flex 90\n    ground-lock: feet\n    balance: dynamic\n'
        '  step "Back" 0.6s flow:\n    pelvis: hinge 60\n    knees: flex 30\n    ankles: dorsiflex 10\n    shoulders: flex 5\n    ground-lock: feet\n    balance: dynamic\n'
    )
    start = "    pelvis: hinge 60\n    knees: flex 30\n    ankles: dorsiflex 10\n    shoulders: flex 5\n    carry: hands kb hang\n"
    r = solve_document(doc_with(doc, KB, swing, start_block=start))
    assert r.ok, r.diagnostics.render()
    from fizol_solver.props import grip_point

    for sk in r.solved:
        fk = sk.placement.fk
        apart = grip_point(fk, "hand_left") - grip_point(fk, "hand_right")
        assert abs(np.linalg.norm(apart) - 0.075) < 0.01  # the registry's handSpacing
        assert abs(apart[1]) < 0.01  # side by side, not one above the other
    assert {p["held"] for f in r.frames["frames"] for p in f["props"]} == {"hands"}
    assert "prop.hands-apart" not in [d.code for d in r.diagnostics.items]


def test_both_hands_put_the_bell_down_on_the_floor(doc):
    # feet apart and the arms a little forward: the bell hangs in front of the legs, not through them
    take = "    pelvis: hinge 120\n    knees: flex 80\n    ankles: dorsiflex 35\n    shoulders: flex 50\n"
    stand = "    pelvis: hinge 0\n    knees: flex 0\n    ankles: dorsiflex 0\n    shoulders: flex 15\n"
    body = (
        f'  step "Take" 1s flow:\n{take}    carry: hands kb hang\n    reach: kb floor\n    ground-lock: feet\n'
        f'  step "Stand" 1s flow:\n{stand}    ground-lock: feet\n'
        f'  step "Down" 1s flow:\n{take}    reach: kb floor\n    ground-lock: feet\n'
        f'  step "Let go" 1s flow:\n{stand}    release: kb\n    ground-lock: feet\n'
    )
    r = solve_document(doc_with(doc, KB, body, start_block="    hips: abduct 10\n    ankles: invert 10\n"))
    assert r.ok, r.diagnostics.render()
    assert abs(r.solved[1].props[0].bottom) < 0.02


def test_two_bells_and_a_bell_and_a_thigh_do_not_pass_through_each_other(doc):
    two = "  prop a = kettlebell 16kg\n  prop b = kettlebell 16kg\n"
    start = "    shoulders: abduct 12\n    carry: hand_left a hang\n    carry: hand_right b hang\n"
    together = '  step "Hands in" 1s flow:\n    shoulders: adduct 25\n    ground-lock: feet\n'
    r = solve_document(doc_with(doc, two, together, start_block=start))
    assert "prop.overlap" in [d.code for d in r.diagnostics.errors]
    apart = '  step "Hands out" 1s flow:\n    shoulders: abduct 20\n    ground-lock: feet\n'
    r = solve_document(doc_with(doc, two, apart, start_block=start))
    assert r.ok, r.diagnostics.render()
    # one bell swung back through the right thigh: the hand is out to the side of the leg
    through = (
        '  step "Back" 1s flow:\n    pelvis: hinge 60\n    knees: flex 30\n    ankles: dorsiflex 10\n'
        '    shoulder_right: extend 20\n    shoulder_right: abduct 3\n    ground-lock: feet\n    balance: off\n'
    )
    r = solve_document(doc_with(doc, KB, through, start_block="    carry: hand_right kb hang\n"))
    assert "prop.body" in [d.code for d in r.diagnostics.errors], r.diagnostics.render()
