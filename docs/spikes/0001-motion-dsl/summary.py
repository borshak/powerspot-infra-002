import json, sys
sys.path.insert(0, sys.argv[1])
from balance import run
d = {}
for f in sys.argv[2:]: d.update(json.load(open(f)))
AMBIG = {"touch-toes.posecode"}
rows = []
for n, v in sorted(d.items()):
    ir = v["ir"]
    if ir["startPose"] != "standing" or ir.get("props") or n in AMBIG: continue
    out3d = any(t["boneId"].startswith("hip_") and (abs(t["euler"]["y"]) > 20 or abs(t["euler"]["z"]) > 20) for ph in ir["phases"] for t in ph["targets"])
    if out3d: continue
    res = [r for r in run(ir) if r[1]]
    if not res: continue
    big = any((t["boneId"].startswith(("hip_", "knee_")) or t["boneId"] == "pelvis") and abs(t["euler"]["x"]) >= 30 for ph in ir["phases"] for t in ph["targets"])
    m = min(r[1]["margin"] for r in res)
    rows.append((n, big, m))
print("in 2D model:", len(rows))
for grp in (True, False):
    g = [r for r in rows if r[1] == grp]
    print(("with hip/knee/hinge >= 30°" if grp else "near-upright"), len(g), "| clear fall (< -5 cm):", [f"{n.split('.')[0]} {m*100:.0f}" for n, _, m in g if m < -.05], "| edge (-5..+2 cm):", [f"{n.split('.')[0]} {m*100:.1f}" for n, _, m in g if -.05 <= m < .02])
