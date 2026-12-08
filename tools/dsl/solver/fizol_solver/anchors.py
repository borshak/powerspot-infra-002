"""Anchors: a snapshot of a solved motion that later builds start from.

A body has more joints than a motion has conditions: for many poses (hands and feet on the floor, a
weight over the contacts) a whole family of solutions fits equally well, and which one the optimiser
settles on is decided by noise — the last bits of a sine on another platform, the order of a sum. Left
alone, the solution drifts between machines and between builds, and an edit in one step can change
the steps after it.

An anchor file keeps the solution of every key — its pose, the body's place (pelvis rotation and
position), the surfaces that carry it, what the solver said about it — with a fingerprint of what was
written for it. When the key is written the same, the solution is taken as it was, on any machine; it
is not solved again (the solver's stages are not idempotent: a lean is added to a leaned pose). A key
whose step was edited has no anchor and is solved from what is written; the keys around it keep
theirs. Anchors are written on request (`fizol-build --anchor`), when a motion goes to the owner for review:
the solution the owner sees and approves is the one that is reproduced.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, is_dataclass
from pathlib import Path

import numpy as np

from .keys import Key
from .kinematics import Pose

ANCHORS_VERSION = "1"
SUFFIX = ".anchors.json"
HEIGHT_TOL = 1e-6  # relative: anchors are angles for one figure; another height is solved afresh
DIGITS = 9  # decimals of an angle in the file and in a fingerprint (degrees): far below what is drawn


def _plain(value):
    if isinstance(value, np.ndarray):
        return [round(float(v), DIGITS) for v in value]
    if isinstance(value, float):
        return round(value, DIGITS)
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, set):
        return sorted((_plain(v) for v in value), key=json.dumps)
    if is_dataclass(value):
        return _plain(asdict(value))
    return value


def fingerprint(key: Key) -> str:
    """What was written for a key (its angles, contacts, holds, aims, timing), as a short hash."""
    data = {name: _plain(getattr(key, name)) for name in key.__dataclass_fields__}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def path_for(motion: Path) -> Path:
    return motion.with_name(motion.name.removesuffix(".fizol") + SUFFIX)


def snapshot(prints: list[str], solved: list, said: list[list[dict]], height: float) -> dict:
    """`prints`: the fingerprints of the keys as written (taken before solving), `solved` their
    solutions, `said` the diagnostics each key's solve gave (report.schema.json `diagnostic`)."""
    return {
        "version": ANCHORS_VERSION,
        "height": height,
        "keys": [
            {
                "name": sk.key.name,
                "fingerprint": fp,
                "pose": {bone: _plain(np.asarray(e, dtype=float)) for bone, e in sorted(sk.pose.items())},
                "R": _plain(np.asarray(sk.placement.R, dtype=float).ravel()),
                "t": _plain(np.asarray(sk.placement.t, dtype=float)),
                "support": list(sk.support),
                "diagnostics": d,
            }
            for fp, sk, d in zip(prints, solved, said)
        ],
    }


def read(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def write(path: Path, anchors: dict) -> None:
    path.write_text(json.dumps(anchors, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


@dataclass
class Anchor:
    pose: Pose
    R: np.ndarray
    t: np.ndarray
    support: list[str]
    diagnostics: list[dict]


def anchored(anchors: dict | None, keys: list[Key], height: float) -> list[Anchor | None]:
    """For each key, its anchor when the snapshot has one for it as written; otherwise None. Keys
    match by place and fingerprint: an inserted step leaves the keys after it to be solved again."""
    if not anchors or anchors.get("version") != ANCHORS_VERSION or abs(anchors.get("height", 0.0) - height) > HEIGHT_TOL * height:
        return [None] * len(keys)
    out: list[Anchor | None] = []
    for i, key in enumerate(keys):
        e = anchors["keys"][i] if i < len(anchors["keys"]) else None
        if e and e["name"] == key.name and e["fingerprint"] == fingerprint(key):
            pose = {bone: np.array(v, dtype=float) for bone, v in e["pose"].items()}
            out.append(Anchor(pose, np.array(e["R"], dtype=float).reshape(3, 3), np.array(e["t"], dtype=float), list(e["support"]), list(e["diagnostics"])))
        else:
            out.append(None)
    return out


__all__ = ["ANCHORS_VERSION", "SUFFIX", "Anchor", "anchored", "fingerprint", "path_for", "read", "snapshot", "write"]
