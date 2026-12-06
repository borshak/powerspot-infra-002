"""Weapons (a stick, a machete, a knife, a karambit): rigid shafts in the hand, turned by the grip.

The same arm motion carries any of them: the registry gives the length, the mass and how the weapon
sits in the fist; the solver puts it in the world and counts its mass; the renderers draw it in its
own colour (`role: weapon`)."""

import numpy as np
import pytest

from fizol_solver import solve_document
from fizol_solver.props import grip_point, hand_parts, load_prop
from fizol_solver.render.common import ORANGE

WEAPONS = ["stick@1", "machete@1", "knife@1", "karambit@1"]


def armed(doc, weapon: str, hold: str, arm: str = "", hand: str = "hand_right", start: str = ""):
    path = doc(f'  step "Hold" 1s flow:\n{arm}    ground-lock: feet\n')
    text = path.read_text().replace("  rig humanoid\n", f"  rig humanoid\n  prop w = {weapon}\n")
    text = text.replace("  pose start = standing\n", f"  pose start = standing:\n{start}    carry: {hand} w {hold}\n")
    path.write_text(text)
    return solve_document(path)


@pytest.mark.parametrize("weapon", WEAPONS)
def test_the_registry_gives_a_shaft_with_its_mass_centre_on_it(weapon):
    spec = load_prop(weapon)
    assert spec.shape == "shaft" and spec.role == "weapon"
    ys = np.concatenate([line[:, 1] for line in spec.lines])
    assert ys.min() < 0.0 < ys.max()  # the grip is on the weapon, between its butt and its tip
    assert ys.min() <= spec.com <= ys.max()
    assert abs((ys.max() - ys.min()) - spec.raw["geometry"]["length"]) < 0.02
    assert set(spec.turns) == {"forward", "reverse"}


@pytest.mark.parametrize("hold,sign", [("forward", 1.0), ("reverse", -1.0)])
@pytest.mark.parametrize("side", ["right", "left"])
def test_forward_grip_points_out_of_the_thumb_side_reverse_out_of_the_little_finger(doc, hold, sign, side):
    arm = "    shoulders: flex 60\n    forearms: pronate 60\n"
    r = armed(doc, "machete", hold, arm, hand=f"hand_{side}", start=arm)
    assert r.ok, r.diagnostics.render()
    sk = r.solved[-1]
    fk = sk.placement.fk
    blade = sk.props[0]
    R = fk.R[f"wrist_{side}"]
    parts = {k: R @ v for k, v in hand_parts(fk.rig, side).items()}
    assert sign * float(np.dot(blade.up, parts["thumb"])) > 0.9
    # the edge towards the knuckles
    edge = blade.lines[1].mean(axis=0) - (grip_point(fk, f"hand_{side}") + blade.up * float(np.dot(blade.lines[1].mean(axis=0) - grip_point(fk, f"hand_{side}"), blade.up)))
    assert float(np.dot(edge, parts["fingers"])) > 0.0


def test_the_weapon_is_rigid_in_the_hand_and_its_mass_counts(doc):
    empty = solve_document(doc('  step "Hold" 1s flow:\n    shoulder_right: flex 90\n    ground-lock: feet\n'))
    r = armed(doc, "machete 1.5kg", "forward", "    shoulder_right: flex 90\n    elbow_right: pronate 80\n")
    assert r.ok and empty.ok, r.diagnostics.render()
    first, last = r.frames["frames"][0]["props"][0], r.frames["frames"][-1]["props"][0]
    for frame in (first, last):
        pts = np.concatenate([np.asarray(line) for line in frame["lines"]])
        assert abs(np.ptp(pts, axis=0).max() - 0.58) < 0.06  # the blade keeps its length whatever the arm does
    forward = r.solved[-1].balance.com[2] - empty.solved[-1].balance.com[2]
    assert 0.002 < forward < 0.03  # 1.5 kg at arm's length in front of a 75 kg body


def test_a_weapon_is_drawn_in_its_own_colour(doc, tmp_path):
    from fizol_solver.render.common import camera_from
    from fizol_solver.render.svg import render_svg

    r = armed(doc, "stick", "forward", "    shoulder_right: flex 90\n    elbow_right: pronate 80\n")
    prop = r.frames["frames"][0]["props"][0]
    assert prop["role"] == "weapon" and prop["spheres"] == []
    render_svg(r.frames, camera_from({}, r.rig.raw), tmp_path / "w.svg")
    assert 'stroke="#{:02x}{:02x}{:02x}"'.format(*ORANGE) in (tmp_path / "w.svg").read_text()


def test_a_blade_through_the_thigh_is_an_error(doc):
    # hanging at the side in a reverse grip, the arm drawn in: the blade points into the right thigh
    r = armed(doc, "machete", "reverse", "    shoulder_right: adduct 0\n    elbow_right: pronate 80\n")
    assert any(d["code"] == "prop.body" for d in r.diagnostics.as_json()), r.diagnostics.render()
    clear = armed(doc, "machete", "forward", "    shoulder_right: flex 90\n    elbow_right: pronate 80\n")
    assert not any(d["code"] == "prop.body" for d in clear.diagnostics.as_json()), clear.diagnostics.render()


# Fizol 0.4, `aim:` — the place of the grip and the way of the weapon; the solver turns the arm.

def aimed(doc, weapon: str, aims: list[str], start_aim: str = "at forward-right-down 0.5 tip forward-up", hold: str = "forward"):
    steps = "".join(f'  step "K{i}" 0.4s flow:\n    aim: w {a}\n    ground-lock: feet\n' for i, a in enumerate(aims))
    path = doc(steps)
    text = path.read_text().replace("  rig humanoid\n", f"  rig humanoid\n  prop w = {weapon}\n")
    text = text.replace("  pose start = standing\n", f"  pose start = standing:\n    carry: hand_right w {hold}\n    aim: w {start_aim}\n")
    path.write_text(text)
    return solve_document(path, fps=20)


def _grip_and_tip(sk):
    from fizol_solver.aim import arm_length  # noqa: F401  (the reach is a share of it)

    fk = sk.placement.fk
    return grip_point(fk, "hand_right") - fk.p["shoulder_right"], sk.props[0].up


def test_aim_puts_the_grip_where_it_is_written_and_points_the_weapon(doc):
    from fizol_solver.aim import arm_length

    r = aimed(doc, "machete", ["at up-right 0.5 tip back-up", "at forward-down-left 0.8 tip down-left"])
    assert r.ok, r.diagnostics.render()
    length = arm_length(r.rig, "right")
    fk0 = r.solved[0].placement.fk
    right = fk0.p["shoulder_right"] - fk0.p["shoulder_left"]
    right = right / np.linalg.norm(right)  # the figure's own right, from its body
    up, forward = np.array([0.0, 1.0, 0.0]), np.cross(np.array([0.0, 1.0, 0.0]), right)
    ways = {"up": up, "down": -up, "right": right, "left": -right, "forward": forward, "back": -forward}

    def way(words):
        v = sum(ways[w] for w in words)
        return v / np.linalg.norm(v)

    for sk, (place, reach, tip) in zip(r.solved[1:], [(["up", "right"], 0.5, ["back", "up"]), (["forward", "down", "left"], 0.8, ["down", "left"])]):
        offset, pointing = _grip_and_tip(sk)
        assert np.linalg.norm(offset - way(place) * reach * length) < 0.02
        assert np.degrees(np.arccos(np.clip(np.dot(pointing, way(tip)), -1, 1))) < 10


def test_the_same_aim_puts_a_stick_a_machete_and_a_knife_in_the_same_place(doc):
    places = []
    for weapon in ("stick", "machete", "knife"):
        r = aimed(doc, weapon, ["at forward 0.85 tip forward-up-left edge down"])
        assert r.ok, r.diagnostics.render()
        places.append(_grip_and_tip(r.solved[-1]))
    for offset, up in places[1:]:
        assert np.linalg.norm(offset - places[0][0]) < 0.02
        assert float(np.dot(up, places[0][1])) > np.cos(np.radians(10))


CUTS = {
    "a diagonal cut": ["at up-right 0.5 tip back-up edge up", "at forward 0.85 tip forward-up-left edge down", "at forward-down-left 0.8 tip down-left"],
    # from the low left back to the guard the arm has to pass from one of its solutions to another
    "back to the guard": ["at forward-down-left 0.8 tip down-left", "at forward-down 0.7 tip forward-left", "at forward-right-down 0.5 tip forward-up"],
}


@pytest.mark.parametrize("aims", list(CUTS.values()), ids=list(CUTS))
def test_between_keys_the_weapon_travels_without_jumping(doc, aims):
    """Frame by frame the grip and the blade move on along their arc; they do not flip between the arm's
    solutions."""
    r = aimed(doc, "machete", aims)
    assert r.ok, r.diagnostics.render()
    # where the hand cannot carry the weapon smoothly the solver says so (`aim.path`); elsewhere no leaps
    reported = {d["where"] for d in r.diagnostics.as_json() if d["code"] == "aim.path"}
    frames = r.frames["frames"]
    turns, steps = [], []
    for a, b in zip(frames, frames[1:]):
        la, lb = (np.asarray(f["props"][0]["lines"][1], dtype=float) for f in (a, b))
        ga, gb = (np.asarray(f["props"][0]["lines"][0][-1], dtype=float) for f in (a, b))  # the guard end of the handle
        ua, ub = (line.mean(axis=0) - g for line, g in ((la, ga), (lb, gb)))
        turn = np.degrees(np.arccos(np.clip(np.dot(ua, ub) / np.linalg.norm(ua) / np.linalg.norm(ub), -1, 1)))
        turns.append(float(turn))
        steps.append(float(np.linalg.norm(gb - ga)))
    # between two keys the grip and the blade speed up and slow down (the easing) but never leap: no
    # frame's step is far above the steps around it
    keys = r.frames["keys"]
    for ka, kb in zip(keys, keys[1:]):
        if kb["name"] in reported:
            continue
        a, b = ka["frame"], kb["frame"]
        for seg, unit, slack in ((steps[a:b], "cm", 0.005), (turns[a:b], "°", 2.0)):
            assert max(seg) <= 2.5 * (sum(seg) / len(seg)) + slack, f"a leap between frames {a} and {b}: {[round(x * (100 if unit == 'cm' else 1)) for x in seg]} {unit}"


def test_an_aim_the_hand_cannot_hold_is_reported(doc):
    # a hammer grip cannot line the blade up with a straight arm: the thrust points off
    r = aimed(doc, "machete", ["at forward 0.95 tip forward"])
    codes = [d["code"] for d in r.diagnostics.as_json()]
    assert "aim.tip" in codes, r.diagnostics.render()


def test_aiming_a_weapon_no_hand_holds_is_an_error(doc):
    path = doc('  step "S" 1s flow:\n    aim: w tip up\n    ground-lock: feet\n')
    path.write_text(path.read_text().replace("  rig humanoid\n", "  rig humanoid\n  prop w = knife\n"))
    r = solve_document(path)
    assert any(d["code"] == "aim.free" for d in r.diagnostics.as_json()), r.diagnostics.render()
