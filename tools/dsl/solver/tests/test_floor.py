"""No limb under the floor between key poses (plant.reach): a free limb is lifted out, the nearest way;
a limb above the floor is left exactly as written; the floor outweighs a spot the limb cannot keep."""

import numpy as np
import pytest

from fizol_solver import plant
from fizol_solver.kinematics import forward
from fizol_solver.rig import load_rig

pytestmark = pytest.mark.parserless


@pytest.fixture(scope="module")
def rig():
    return load_rig("humanoid")


def _lowest(rig, pose, R, t, side="right") -> float:
    fk = forward(rig, pose, R, t, fingers=False)
    return min(fk.p[f"knee_{side}"][1], fk.p[f"ankle_{side}"][1], fk.tip(f"ankle_{side}")[1])


def _lowered(rig, drop: float):
    """Standing, the arms a little forward, the body lowered by `drop`: both feet go under the floor."""
    pose = {"shoulder_left": np.array([20.0, 0.0, 0.0]), "shoulder_right": np.array([20.0, 0.0, 0.0])}
    fk = forward(rig, pose, np.eye(3), np.zeros(3), fingers=False)
    t = np.array([0.0, -fk.surface("sole_left")[:, 1].min() - drop, 0.0])
    return pose, np.eye(3), t


def test_a_free_limb_under_the_floor_is_lifted_out(rig):
    pose, R, t = _lowered(rig, 0.10)
    assert _lowest(rig, pose, R, t) < -0.08  # written, the feet are well under
    held = plant.reach(rig, pose, R, t, {})
    for side in ("left", "right"):
        assert _lowest(rig, held, R, t, side) >= -plant.FLOOR_SLACK - 0.002
        assert np.array_equal(held[f"shoulder_{side}"], pose[f"shoulder_{side}"])  # the arms are above: as written


def test_a_free_limb_above_the_floor_stays_as_written(rig):
    pose, R, t = _lowered(rig, -0.02)
    assert _lowest(rig, pose, R, t) > 0
    held = plant.reach(rig, pose, R, t, {})
    assert set(held) == set(pose) and all(np.array_equal(held[b], pose[b]) for b in pose)


def test_the_floor_outweighs_a_spot_under_it(rig):
    # a heel held on the spot it is written at, 10 cm under the floor: the leg does not keep it there
    pose, R, t = _lowered(rig, 0.10)
    spot = forward(rig, pose, R, t, fingers=False).surface("heel_right")
    held = plant.reach(rig, pose, R, t, {"heel_right": spot})
    # the two pull against each other; the floor, ten times as firm, takes nine tenths and more of the way
    assert _lowest(rig, held, R, t) >= -0.02
