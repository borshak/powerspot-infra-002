"""Generates schematic APNG illustrations for the demo exercises into content/media/.

    tools/content/.venv/bin/python tools/illustrations/generate.py [--out content/media] [--only slug]

Then `psc lock` / `psc validate`: media keys are content hashes, so regenerated files change keys.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from figure import FRONT, STAND, Pose, keyframes, replace, save_apng  # noqa: E402

TAU = 2 * math.pi


def neck_rolls(t: float) -> Pose:
    a = TAU * t
    return replace(FRONT, neck=38 * math.sin(a), neck_scale=0.65 + 0.35 * math.cos(a))


def shoulder_circles(t: float) -> Pose:
    a = TAU * t
    return replace(FRONT, shoulder_lift=10 * math.sin(a), shoulder_spread=4 * math.cos(a))


def hip_circles(t: float) -> Pose:
    a = TAU * t
    hands_on_hips = (150.0, 230.0)
    return replace(
        FRONT,
        arm_r=hands_on_hips,
        arm_l=hands_on_hips,
        shift=(10 * math.sin(a), 2 * math.cos(a)),
        spine=-6 * math.sin(a),
    )


HALF = replace(STAND, spine=90, neck=95, arm_r=(180, 180), arm_l=(178, 178))
half_forward_fold = keyframes([(STAND, 6, 10), (HALF, 14, 10)])

# Palms reach the floor by the feet instead of going through it.
FOLD = replace(STAND, spine=135, neck=150, arm_r=(190, 255), arm_l=(188, 250), leg_r=(172, 180, 90), leg_l=(172, 180, 90))
forward_fold = keyframes([(STAND, 6, 12), (FOLD, 14, 12)])

ALL_FOURS = Pose(
    anchor="knee",
    x=196,
    spine=-74,  # pelvis at the knees (right), shoulders forward to the left and slightly up
    leg_r=(180, 90, 90),
    leg_l=(180, 90, 90),
    arm_r=(180, 180),
    arm_l=(181, 181),
)
# The figure faces left here, so a positive bulge sags the back (cow), a negative one rounds it (cat).
COW = replace(ALL_FOURS, bulge=8, neck=-40)
CAT = replace(ALL_FOURS, bulge=-12, neck=-140)
cat_cow = keyframes([(COW, 6, 12), (CAT, 6, 12)])

SQUAT = replace(STAND, x=176, spine=40, neck=20, arm_r=(80, 85), arm_l=(78, 83), leg_r=(75, 195, 90), leg_l=(75, 195, 90))
deep_squat_hold = keyframes([(STAND, 5, 12), (SQUAT, 20, 12)])

KNEEL = Pose(anchor="knee", x=180, leg_r=(180, 270, 270), leg_l=(180, 270, 270))
# Chest rests on the thighs, the back rounds up (positive bulge here), forehead touches the floor.
CHILD = replace(KNEEL, leg_r=(100, 270, 270), leg_l=(100, 270, 270), spine=92, neck=90, bulge=12, arm_r=(90, 90), arm_l=(91, 91))
CHILD_IN = replace(CHILD, spine=90, neck=88, bulge=16)
childs_pose = keyframes([(KNEEL, 5, 12), (CHILD, 6, 8), (CHILD_IN, 6, 8), (CHILD, 6, 12)])

ANIMATIONS = {
    "neck-rolls": neck_rolls,
    "shoulder-circles": shoulder_circles,
    "hip-circles": hip_circles,
    "half-forward-fold": half_forward_fold,
    "forward-fold": forward_fold,
    "cat-cow": cat_cow,
    "deep-squat-hold": deep_squat_hold,
    "childs-pose": childs_pose,
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("content/media"))
    ap.add_argument("--only")
    args = ap.parse_args()
    for slug, anim in ANIMATIONS.items():
        if args.only and slug != args.only:
            continue
        size = save_apng(anim, args.out / f"{slug}.png")
        print(f"{slug}.png {size // 1024} KiB")


if __name__ == "__main__":
    main()
