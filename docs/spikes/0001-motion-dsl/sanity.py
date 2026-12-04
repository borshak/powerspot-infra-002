import sys
sys.path.insert(0, sys.argv[1])
from balance import com, support
def st(hip, knee, dorsi, hinge, sh):
    s = {}
    for side in ("left", "right"):
        s[f"hip_{side}"] = -hip; s[f"knee_{side}"] = knee; s[f"ankle_{side}"] = -dorsi; s[f"shoulder_{side}"] = -sh
    s["pelvis"] = hinge; return s
for label, args in [("standing", (0, 0, 0, 0, 0)),
                    ("real parallel squat: thigh 95, knee 125, shin 30, trunk 45, arms 80", (95, 125, 30, 45, 80)),
                    ("same, but shin capped at 15 deg (Posecode ankle ROM)", (95, 110, 15, 45, 80)),
                    ("same cap, trunk 60", (95, 110, 15, 60, 80))]:
    x, feet = com(st(*args)); lo, hi, _ = support(feet, ["feet"])
    print(f"{label:70s} CoM {100*(x-lo):+5.1f} cm from heel, {100*(hi-x):+5.1f} cm to toe")
