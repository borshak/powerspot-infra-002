"""Fizol 0.3: the pelvis turns over the legs, a turn pivots on the ball of the foot, `weight:` moves the
centre of mass over a support (a fighting stance, a kick)."""

from pathlib import Path

import numpy as np

from fizol_solver import solve_document

STANCE = (
    "  pose start = standing:\n"
    "    hip_left: flex 25\n    knee_left: flex 25\n"
    "    hip_right: extend 15\n    knee_right: flex 5\n    ankle_right: dorsiflex 20\n"
    "    ground-lock: feet\n"
)


def fighting(tmp_path, body: str, name: str = "s.fizol"):
    path = tmp_path / name
    path.write_text(f'fizol exercise "S"\n  version 0.3\n  rig humanoid\n{STANCE}{body}  repeat 1\n')
    return solve_document(path)


def feet(sk) -> tuple[np.ndarray, np.ndarray]:
    fk = sk.placement.fk
    return fk.surface("sole_left").mean(axis=0), fk.surface("toes_right").mean(axis=0)


def test_the_pelvis_turns_over_planted_feet(tmp_path):
    r = fighting(tmp_path, '  step "Cross" 0.5s flow:\n    pelvis: twist-left 25\n    ground-lock: feet\n')
    assert r.ok, r.diagnostics.render()
    start, cross = r.solved
    (l0, r0), (l1, r1) = feet(start), feet(cross)
    assert np.linalg.norm((l1 - r1) - (l0 - r0)) < 0.01  # the feet stay where they stood
    hips = lambda sk: sk.placement.fk.p["hip_left"] - sk.placement.fk.p["hip_right"]  # noqa: E731
    turned = np.degrees(np.arctan2(*hips(cross)[[2, 0]]) - np.arctan2(*hips(start)[[2, 0]]))
    assert 15 < abs(turned) < 35  # the pelvis has turned, the legs took it up


def test_a_turn_on_one_foot_pivots_on_its_ball(doc):
    body = (
        '  step "Lift" 0.6s flow:\n    hip_right: flex 60\n    knee_right: flex 90\n    ground-lock: foot_left\n    balance: off\n'
        '  step "Turn" 0.6s flow:\n    turn: 60\n    ground-lock: foot_left\n    balance: off\n'
    )
    r = solve_document(doc(body))
    frames = r.frames["frames"]
    keys = {k["name"]: k["frame"] for k in r.frames["keys"]}
    turning = [frames[i] for i in range(keys["Lift"], keys["Turn"] + 1)]

    def swing(point: str) -> float:
        xz = np.array([f["tips" if point == "toes" else "joints"]["ankle_left"] for f in turning])[:, [0, 2]]
        return float(np.linalg.norm(xz[-1] - xz[0]))

    # the ankle (over the heel) swings round farther than the toes: the foot turns on its ball, ahead
    # of the middle of the foot (turning about the middle, the toes would swing the farthest)
    assert swing("ankle") > 0.1
    assert swing("toes") < 0.7 * swing("ankle")


def test_weight_goes_over_the_lead_foot_and_the_feet_stay(tmp_path):
    r = fighting(
        tmp_path,
        '  step "Weight forward" 0.8s flow:\n    pelvis: twist-left 25\n    ground-lock: foot_left, toes_right\n    weight: foot_left\n',
    )
    start, forward_ = r.solved
    fk = forward_.placement.fk
    over = fk.surface("sole_left").mean(axis=0)[[0, 2]]
    assert np.linalg.norm(forward_.balance.com[[0, 2]] - over) < 0.025  # over the lead foot
    assert forward_.balance.margin > 0.02
    def spread(sk) -> np.ndarray:
        fk = sk.placement.fk  # every key has its own frame: compare distances, not positions
        pts = np.vstack([fk.surface("sole_left"), fk.surface("toes_right")])[:, [0, 2]]
        return np.linalg.norm(pts[:, None] - pts[None], axis=2)

    assert np.abs(spread(forward_) - spread(start)).max() < 0.01  # the ball of the rear foot did not move


def test_weight_on_one_foot_leans_at_the_ankle_not_the_hip(doc):
    body = '  step "Knee up" 0.8s flow:\n    hip_right: flex 80\n    knee_right: flex 90\n    ground-lock: foot_left\n    weight: foot_left\n    balance: off\n'
    r = solve_document(doc(body))
    up = r.solved[1]
    assert abs(up.pose.get("hip_left", np.zeros(3))[0]) < 2.0  # the support hip stays about as written
    assert abs(up.pose.get("ankle_left", np.zeros(3))[2]) > 1  # the ankle carries the body over the foot
    assert up.balance.margin > 0


def test_a_lean_keeps_a_split_stance(tmp_path):
    r = fighting(tmp_path, '  step "Hold" 0.8s flow:\n    shoulders: flex 30\n    ground-lock: feet\n    balance: dynamic\n')
    hold = r.solved[1]
    def split(sk) -> float:
        return float(sk.pose.get("ankle_right", np.zeros(3))[0] - sk.pose.get("ankle_left", np.zeros(3))[0])

    assert abs(split(hold) - split(r.solved[0])) < 1e-6 and abs(split(hold)) > 10


def test_weight_must_be_on_a_contact_of_the_step(doc):
    r = solve_document(doc('  step "W" 1s flow:\n    ground-lock: foot_left\n    weight: foot_right\n    balance: off\n'))
    assert "weight.contact" in [d.code for d in r.diagnostics.errors]


def test_weight_on_two_contacts_goes_between_them(tmp_path):
    lunge = (Path(__file__).resolve().parents[4] / "content/motions/general-fitness-reverse-lunge.fizol").read_text()
    path = tmp_path / "lunge.fizol"
    path.write_text(lunge)
    r = solve_document(path)
    assert r.ok, r.diagnostics.render()
    down = next(sk for sk in r.solved if sk.key.weight == ["sole_left", "toes_right"])
    fk = down.placement.fk
    front = fk.surface("sole_left")[:, [0, 2]].mean(axis=0)
    back = fk.surface("toes_right")[:, [0, 2]].mean(axis=0)
    # halfway between the front foot and the ball of the back foot, not pulled to the sole's points
    assert np.linalg.norm(down.balance.com[[0, 2]] - (front + back) / 2) < 0.03
