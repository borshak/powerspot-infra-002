import json, sys
sys.path.insert(0, sys.argv[1])
from balance import need_hinge, com, support
d = {}
for f in sys.argv[2:]: d.update(json.load(open(f)))
for name, idx in [("readme-squat.posecode", 0), ("squat.posecode", 0), ("chair-pose.posecode", 0)]:
    ir = d[name]["ir"]
    st = {}
    for ph in ir["phases"][:idx+1]:
        for t in ph["targets"]: st[t["boneId"]] = t["euler"]["x"]
    x, feet = com(st); lo, hi, _ = support(feet, ["feet"])
    print(f"{name:24s} authored hinge {st.get('pelvis',0):>4}°: CoM {100*(x-lo):+.1f} cm from heel (support {100*(hi-lo):.0f} cm); extra trunk lean needed → inside: +{need_hinge(ir, idx).get('inside')}°, centre: +{need_hinge(ir, idx).get('centre')}°")
