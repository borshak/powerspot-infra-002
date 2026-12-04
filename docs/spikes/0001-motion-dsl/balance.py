"""Rough sagittal static-balance check of Posecode IR key poses (end of each phase).

Model: side view, x forward. Segment lengths (Winter, fraction of height) and mass fractions
(de Leva 1996, male). Hinge tilts the torso; legs keep the hip-flex orientation (spec §3).
Feet assumed flat; support = heel..toe of the feet whose ankles are lowest (within 3 cm).
"""
import json, math, sys

H = 1.75
L = dict(thigh=.245*H, shank=.246*H, foot=.152*H, trunk=.288*H, uarm=.186*H, farm=.146*H, hand=.108*H, head=.09*H)
M = dict(head=6.94, low=11.17, mid=16.33, up=15.96, uarm=2.71, farm=1.62, hand=.61, thigh=14.16, shank=4.33, foot=1.37)
SIGN = {"hip": -1, "knee": 1, "ankle": -1, "pelvis": 1, "spine": 1, "chest": 1, "neck": 1, "head": 1, "shoulder": -1, "elbow": -1}

def anat(state, bone):
    base = bone.rsplit("_", 1)[0] if bone.endswith(("_left", "_right")) else bone
    return SIGN.get(base, 0) * state.get(bone, 0.0)

def down(p, a, l):  # a: degrees forward from straight down
    r = math.radians(a); return (p[0] + l*math.sin(r), p[1] - l*math.cos(r))

def up(p, a, l):    # a: degrees forward from straight up
    r = math.radians(a); return (p[0] + l*math.sin(r), p[1] + l*math.cos(r))

def mid(a, b, k=.5): return (a[0] + (b[0]-a[0])*k, a[1] + (b[1]-a[1])*k)

def com(state, hinge_extra=0.0):
    hip = (0.0, 0.0); parts = []
    pel = anat(state, "pelvis") + hinge_extra
    a1, a2 = pel + anat(state, "spine"), pel + anat(state, "spine") + anat(state, "chest")
    p1 = up(hip, pel, .3*L["trunk"]); p2 = up(p1, a1, .35*L["trunk"]); sh = up(p2, a2, .35*L["trunk"])
    parts += [(M["low"], mid(hip, p1)), (M["mid"], mid(p1, p2)), (M["up"], mid(p2, sh))]
    parts.append((M["head"], up(sh, a2 + anat(state, "neck") + anat(state, "head"), L["head"])))
    feet = []
    for s in ("left", "right"):
        a = a2 + anat(state, f"shoulder_{s}"); el = down(sh, a, L["uarm"])
        b = a + anat(state, f"elbow_{s}"); wr = down(el, b, L["farm"])
        parts += [(M["uarm"], mid(sh, el, .43)), (M["farm"], mid(el, wr, .43)), (M["hand"], down(wr, b, .4*L["hand"]))]
        t = anat(state, f"hip_{s}"); kn = down(hip, t, L["thigh"])
        sa = t - anat(state, f"knee_{s}"); an = down(kn, sa, L["shank"])
        parts += [(M["thigh"], mid(hip, kn, .41)), (M["shank"], mid(kn, an, .44)), (M["foot"], (an[0] + .2*L["foot"], an[1] - .03))]
        feet.append(dict(side=s, ankle=an, shin_tilt=-sa, dorsi=anat(state, f"ankle_{s}")))
    m = sum(w for w, _ in parts)
    return sum(w*p[0] for w, p in parts)/m, feet

def support(feet, locks):
    if locks:
        want = {"feet": {"left", "right"}, "foot_left": {"left"}, "foot_right": {"right"}}
        sides = set().union(*(want.get(l, set()) for l in locks))
        on = [f for f in feet if f["side"] in sides]
    else:
        low = min(f["ankle"][1] for f in feet); on = [f for f in feet if f["ankle"][1] - low < .03]
    return min(f["ankle"][0] - .25*L["foot"] for f in on), max(f["ankle"][0] + .75*L["foot"] for f in on), on

def run(ir):
    state = {}
    for t in ir.get("startPoseOverrides") or []: state[t["boneId"]] = t["euler"]["x"]
    out = []
    for ph in ir["phases"]:
        for t in ph["targets"]:
            if "x" in (t.get("axes") or ["x"]): state[t["boneId"]] = t["euler"]["x"]
        locks = [l for l in ph["groundLock"] if l in ("feet", "foot_left", "foot_right")]
        if ph["groundLock"] and not locks: out.append((ph["name"], None, "non-foot support")); continue
        if ph["pins"] or ph["grips"] or ph["reaches"] and not locks: out.append((ph["name"], None, "pin/grip/reach")); continue
        x, feet = com(dict(state)); lo, hi, on = support(feet, locks)
        margin = min(x - lo, hi - x)
        dy = max(f["ankle"][1] for f in on) - min(f["ankle"][1] for f in on)
        out.append((ph["name"], dict(com=x, lo=lo, hi=hi, margin=margin, behind=x < lo, ahead=x > hi, lock=bool(locks), ankle_dy=dy,
                                     shin=[round(f["shin_tilt"]) for f in on], dorsi=[round(f["dorsi"]) for f in on]), ""))
    return out

def need_hinge(ir, phase_idx):
    state = {}
    for i, ph in enumerate(ir["phases"][:phase_idx+1]):
        for t in ph["targets"]: state[t["boneId"]] = t["euler"]["x"]
    res = {}
    for th in range(0, 91):
        x, feet = com(state, th); lo, hi, _ = support(feet, ["feet"])
        if "inside" not in res and lo <= x <= hi: res["inside"] = th
        if "centre" not in res and x >= (lo + hi)/2: res["centre"] = th
    return res

if __name__ == "__main__":
    data = {}
    for f in sys.argv[1:]: data.update(json.load(open(f)))
    skipped, rows = [], []
    for name, v in sorted(data.items()):
        ir = v["ir"]
        if ir["startPose"] not in ("standing", "first-position", "neutral") or ir.get("props"):
            skipped.append(f'{name}({ir["startPose"]}{",props" if ir.get("props") else ""})'); continue
        res = [r for r in run(ir) if r[1]]
        if not res: skipped.append(name + "(no foot phases)"); continue
        worst = min(res, key=lambda r: r[1]["margin"])
        rows.append((name, worst, len([r for r in res if r[1]["margin"] < 0])))
    print(f"evaluated {len(rows)}; skipped {len(skipped)}: {', '.join(skipped)}\n")
    for name, (ph, r, _), nbad in sorted(rows, key=lambda x: x[1][1]["margin"]):
        tag = "FALL BACK" if r["behind"] else "FALL FWD" if r["ahead"] else "ok" if r["margin"] > .02 else "edge"
        print(f'{name:34s} {ph[:22]:22s} margin {r["margin"]*100:6.1f} cm  {tag:9s} lock={r["lock"]!s:5s} shin={r["shin"]} dorsi={r["dorsi"]} ankle_dy={r["ankle_dy"]*100:.0f}cm')
    bad = [n for n, w, _ in rows if w[1]["margin"] < 0]
    print(f"\nexamples with a key pose outside the support: {len(bad)} of {len(rows)}")
