"""Physics and kinematics of the rig and of every motion in the content (ADR-0009 D4).

The body is right first — masses, their centres, the size of the feet — and then a foot that stands on
the floor stays where it stands: between key poses and in every frame in between. With these in
order, motions are a matter of writing angles, not of hunting for them.
"""

from pathlib import Path

import numpy as np
import pytest

from fizol_solver import anchors, plant, solve_document
from fizol_solver.kinematics import forward
from fizol_solver.rig import load_rig
from fizol_solver.solve import balance_of

MOTIONS = Path(__file__).resolve().parents[4] / "content" / "motions"
H = 1.75
SLIDE_TOL = 0.02  # m: a flat planted foot may not jump more than this from one frame to the next (a real slide was 5–30 cm; the numeric solve leaves a centimetre at key boundaries)
GAP_TOL = 0.015  # m: a contact point of a limb this far from the floor does not touch it (soft tissue gives about a centimetre under load; the rig's contact points are outlines)
TRUNK_GAP_TOL = 0.03  # m: the same for the trunk's contacts, rough outlines of a curved body
LIFT = 0.01  # m: an ankle this far from its standing height belongs to a foot that is not flat on the floor
TOES = 0.03  # m: the tip of the toes of a flat foot is at the floor (a leg lying on its calf points them up)
ANKLE = 0.039 * H  # m: the ankle's height over a flat foot (rig: ankle head at 0.039 H)
NOISE = 1e-12  # a change of the figure's height far below anything drawn: a platform's last bits
STEADY = 0.001  # m: frames solved with and without that change may differ by no more than this
UNDER_TOL = 0.02  # m: no joint and no limb tip deeper under the floor in any frame (a contact gives up to GAP_TOL, a limb a few millimetres of FLOOR_SLACK; a knee leaving the floor gives way the last bit)


@pytest.fixture(scope="module")
def rig():
    return load_rig("humanoid@1", H)


def test_segment_masses_are_the_whole_body(rig):
    assert abs(sum(s.mass for s in rig.segments) - 1.0) < 1e-3  # de Leva: fractions of body mass


def test_standing_centre_of_mass_is_at_the_hips(rig):
    fk = forward(rig, {})
    com = fk.com(())
    assert 0.54 * H < com[1] - min(fk.surface("sole_left")[:, 1]) < 0.58 * H  # about 55 % of height


def test_feet_are_the_size_of_feet(rig):
    fk = forward(rig, {})
    sole = fk.surface("sole_left")
    length = np.ptp(sole[:, 2]) / H
    assert 0.14 < length < 0.16  # de Leva: foot length 15 % of height
    ball = fk.surface("toes_left")
    assert 0.05 < np.ptp(ball[:, 0]) / H < 0.06  # across the ball of the foot, about 9–10 cm
    heel = fk.surface("heel_left") if len(fk.surface("heel_left")) > 1 else sole[np.argsort(sole[:, 2])[:2]]
    assert 0.03 < np.ptp(heel[:, 0]) / H < 0.04  # across the heel, about 5–6 cm


def test_standing_the_weight_falls_on_the_rear_half_of_the_feet(rig):
    """Standing quietly, the line of gravity passes just in front of the ankles: a quarter to a half of
    the foot's length from the heel, well inside the support."""
    fk = forward(rig, {})
    b = balance_of(fk, ["sole_left", "sole_right"])
    sole = fk.surface("sole_left")
    heel, toe = sole[:, 2].min(), sole[:, 2].max()
    assert 0.2 < (b.com[2] - heel) / (toe - heel) < 0.55
    assert b.margin > 0.04


BALL = 0.63  # the ball of the foot, as a fraction of the way from the ankle to the tip of the toes


def ball(frame: dict, side: str) -> np.ndarray:
    """The ball of the foot: what stays put on a planted foot, also when the foot pivots on it (`turn`)."""
    ankle, tip = np.array(frame["joints"][f"ankle_{side}"]), np.array(frame["tips"][f"ankle_{side}"])
    return ankle + BALL * (tip - ankle)


def _motions():
    return sorted(MOTIONS.glob("*.fizol"))


def _slide(r) -> tuple[float, str]:
    """In every frame where a sole stays on the floor, the ball of the foot stays where it is (the heel may
    swing round it in a pivot, nothing else moves it). (A frame between two keys lists the contacts of
    the nearer key: a foot that is leaving the floor is told apart by its height.)"""
    frames = r.frames["frames"]
    worst, where = 0.0, ""
    for a, b in zip(frames, frames[1:]):
        for side in ("left", "right"):
            # flat on the floor in both frames: the ankle at its standing height (not lifting, rolling
            # over the toes or rising onto them)
            flat = all(abs(f["joints"][f"ankle_{side}"][1] - ANKLE) < LIFT and f["tips"][f"ankle_{side}"][1] < TOES for f in (a, b))
            if f"sole_{side}" in a["contacts"] and f"sole_{side}" in b["contacts"] and flat:
                d = float(np.linalg.norm((ball(a, side) - ball(b, side))[[0, 2]]))
                if d > worst:
                    worst, where = d, f"{b['label']} ({side})"
    return worst, where


def _under_the_floor(r) -> tuple[float, str]:
    """The deepest any joint, limb tip or the head goes under the floor in any frame, between the keys
    too: a free limb swept under the body, a hand on its way down."""
    worst, where = 0.0, ""
    for i, f in enumerate(r.frames["frames"]):
        c, radius = f["head"]["centre"], f["head"]["radius"]
        points = [*f["joints"].items(), *((f"{b} tip", p) for b, p in f["tips"].items()), ("head", [c[0], c[1] - radius, c[2]])]
        for name, p in points:
            if -p[1] > worst:
                worst, where = -p[1], f"frame {i}, {f['label']} ({name})"
    return worst, where


def _off_the_floor(r) -> tuple[float, str]:
    """Every point of every declared contact touches the floor at every key pose (a palm flat, a sole
    flat; the toes and heels are lines and points). In units of GAP_TOL."""
    worst, where = 0.0, ""
    for sk in r.solved:
        for s in sk.key.surfaces:
            # the trunk is not flat: its contacts (back, buttocks, chest, belly) are rough outlines
            tol = GAP_TOL if plant.plantable(r.rig, s) else TRUNK_GAP_TOL
            h = float(np.abs(sk.placement.fk.surface(s)[:, 1]).max()) / tol
            if h > worst:
                worst, where = h, f"{sk.key.name} ({s})"
    return worst, where


# One test per motion, the checks on one solve: solving is the slow part of the suite (the motions run
# in parallel under pytest-xdist). The motion is solved as it ships, from its anchors.
@pytest.mark.parametrize("path", _motions(), ids=lambda p: p.stem)
def test_planted_contacts_stay_and_lie_on_the_floor_and_the_solution_holds(path):
    pinned = anchors.read(anchors.path_for(path))
    assert pinned is not None, f"{path.stem}: no anchors — build it with `fizol-build --anchor` once the motion is approved"
    r = solve_document(path, anchors=pinned)
    stale = [d.data["keys"] for d in r.diagnostics.items if d.code == "anchors.fresh"]
    assert not stale, f"{path.stem}: written differently since the anchors were taken: {stale[0]} — rebuild them with `fizol-build --anchor`"
    # the same motion on another machine: the last bits differ, the frames may not
    noisy = solve_document(path, H * (1 + NOISE), anchors=pinned)
    drift = max(abs(x - y) for fa, fb in zip(r.frames["frames"], noisy.frames["frames"]) for j in fa["joints"] for x, y in zip(fa["joints"][j], fb["joints"][j]))
    assert drift <= STEADY, f"{path.stem}: a change of {NOISE} in the height moves the frames by {drift * 100:.1f} cm: the solution is not determined"
    slide, at = _slide(r)
    gap, gap_at = _off_the_floor(r)
    under, under_at = _under_the_floor(r)
    problems = []
    if slide >= SLIDE_TOL:
        problems.append(f"a planted foot moves {slide * 100:.1f} cm between frames at {at}")
    if gap >= 1.0:
        problems.append(f"a contact is off the floor at {gap_at} ({gap:.1f}× its tolerance)")
    if under > UNDER_TOL:
        problems.append(f"the body goes {under * 100:.1f} cm under the floor at {under_at}")
    assert not problems, f"{path.stem}: " + "; ".join(problems)
