"""The solver stage end to end: `.fizol` → IR → key poses → solved keys → frames."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pathlib import Path

from .contract import IR_VERSIONS, problems
from .diagnostics import Diagnostics
from .dynamics import check_dynamic
from .ir import parse_file
from .anchors import anchored, fingerprint, snapshot
from .keys import keys_from_ir
from .props import check_overlap, instances_from_ir
from .rig import DEFAULT_HEIGHT_M, DEFAULT_RIG, Rig, load_rig
from .solve import SolvedKey, anchored_key, solve_key, weight_channels
from .timeline import build_frames, key_records


@dataclass
class Result:
    name: str
    rig: Rig
    diagnostics: Diagnostics
    solved: list[SolvedKey]
    frames: dict | None
    keys: list[dict]
    fizol: str | None = None  # the language version of the IR (FIZOL_VERSION of the parser)
    anchors: dict | None = None  # this solution as a snapshot to anchor later builds (anchors.py)

    @property
    def ok(self) -> bool:
        return not self.diagnostics.errors


IR_PROBLEMS_SHOWN = 5


def solve_ir(parsed: dict, height: float = DEFAULT_HEIGHT_M, fps: float = 10.0, anchors: dict | None = None) -> Result:
    """`parsed` is the parser's output (`{ir, warnings, errors}`, schema/ir.schema.json). `anchors`: a
    snapshot of an earlier solution (anchors.py): keys written as they were start from where it put them."""
    diag = Diagnostics()
    version = str((parsed.get("ir") or {}).get("version", ""))
    if parsed.get("ir") is not None and ".".join(version.split(".")[:2]) not in IR_VERSIONS:
        # A newer (or older) language than this solver knows: say so, rather than a schema mismatch.
        diag.error("ir", "ir.version", f"the IR is Fizol {version}; this solver reads Fizol {', '.join(f'{v}.x' for v in IR_VERSIONS)}", version=version)
        return Result("?", load_rig(DEFAULT_RIG, height), diag, [], None, [], version)
    mismatches = problems("ir", parsed)
    if mismatches:  # the parser broke its contract: nothing downstream can be trusted
        for line in mismatches[:IR_PROBLEMS_SHOWN]:
            diag.error("ir", "ir.schema", line)
        return Result("?", load_rig(DEFAULT_RIG, height), diag, [], None, [])
    for error in parsed.get("errors") or []:
        diag.error(f"line {error['line']}", "parse", error["message"])
    for warning in parsed.get("warnings") or []:
        diag.warning(f"line {warning['line']}", "rom.clamp", f"{warning['joint']} {warning['action']} {warning['requested']}° clamped to {warning['clamped']}°")
    ir = parsed.get("ir")
    if ir is None:
        return Result("?", load_rig(DEFAULT_RIG, height), diag, [], None, [])
    rig = load_rig(ir.get("rigId") or ir.get("rig") or DEFAULT_RIG, height)
    keys = keys_from_ir(ir, rig, diag)
    instances = instances_from_ir(ir)
    solved: list[SolvedKey] = []
    carried: dict[tuple[str, int], float] = {}  # leg angles a `weight:` key chose: the next `weight:` key on the same contacts starts from them
    prints = [fingerprint(key) for key in keys]  # as written, before the loop sets anything
    held = anchored(anchors, keys, height)
    if anchors and any(a is None for a in held):
        fresh = [key.name for key, a in zip(keys, held) if a is None]
        diag.info("anchors", "anchors.fresh", f"solved afresh, written differently since the anchors were taken: {', '.join(fresh)}", keys=fresh)
    said: list[list[dict]] = []  # each key's diagnostics, for the snapshot
    for i, key in enumerate(keys):  # in order: planted contacts stay where the previous pose put them
        if held[i] is not None:  # solved before and written the same: taken as it was
            a = held[i]
            sk = anchored_key(rig, key, a.pose, a.R, a.t, a.support, instances)
            for d in a.diagnostics:
                diag.add(d["level"], d["where"], d["code"], d["message"], **d.get("data", {}))
            said.append(a.diagnostics)
            if not key.weight or (solved and solved[-1].key.surfaces != key.surfaces):
                carried.clear()
            if key.weight:
                carried.update({(bone, axis): float(sk.pose.get(bone, np.zeros(3))[axis]) for bone, axis in weight_channels(key)})
            solved.append(sk)
            continue
        if not key.weight or (solved and solved[-1].key.surfaces != key.surfaces):
            carried.clear()  # a step without `weight:`, or on other contacts, starts from the angles it writes
        for (bone, axis), value in list(carried.items()):
            if (bone, axis) in key.authored:
                del carried[(bone, axis)]
            else:
                key.pose.setdefault(bone, np.zeros(3))[axis] = value
        before = len(diag.items)
        sk = solve_key(rig, key, diag, solved[-1] if solved else None, instances, history=solved)
        said.append(diag.as_json()[before:])
        if key.weight:
            carried.update({(bone, axis): float(sk.pose.get(bone, np.zeros(3))[axis]) for bone, axis in weight_channels(key)})
        solved.append(sk)
    frames = build_frames(rig, solved, fps, diag, instances)
    dynamic = [i for i, sk in enumerate(solved) if sk.key.balance == "dynamic"]  # frames["keys"] follow `solved`
    check_dynamic(frames, dynamic, diag)  # L2
    check_overlap(frames, diag, rig)
    return Result(ir["name"], rig, diag, solved, frames, key_records(rig, solved, frames), ir["version"], snapshot(prints, solved, said, height))


def solve_document(path: Path, height: float = DEFAULT_HEIGHT_M, fps: float = 10.0, anchors: dict | None = None) -> Result:
    return solve_ir(parse_file(Path(path)), height, fps, anchors)
