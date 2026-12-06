"""The solver stage end to end: `.fizol` → IR → key poses → solved keys → frames."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pathlib import Path

from .contract import IR_VERSIONS, problems
from .diagnostics import Diagnostics
from .dynamics import check_dynamic
from .ir import parse_file
from .keys import keys_from_ir
from .props import check_overlap, instances_from_ir
from .rig import DEFAULT_HEIGHT_M, DEFAULT_RIG, Rig, load_rig
from .solve import SolvedKey, solve_key, weight_channels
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

    @property
    def ok(self) -> bool:
        return not self.diagnostics.errors


IR_PROBLEMS_SHOWN = 5


def solve_ir(parsed: dict, height: float = DEFAULT_HEIGHT_M, fps: float = 10.0) -> Result:
    """`parsed` is the parser's output (`{ir, warnings, errors}`, schema/ir.schema.json)."""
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
    for key in keys:  # in order: planted contacts stay where the previous pose put them
        if not key.weight or (solved and solved[-1].key.surfaces != key.surfaces):
            carried.clear()  # a step without `weight:`, or on other contacts, starts from the angles it writes
        for (bone, axis), value in list(carried.items()):
            if (bone, axis) in key.authored:
                del carried[(bone, axis)]
            else:
                key.pose.setdefault(bone, np.zeros(3))[axis] = value
        sk = solve_key(rig, key, diag, solved[-1] if solved else None, instances, history=solved)
        if key.weight:
            carried.update({(bone, axis): float(sk.pose.get(bone, np.zeros(3))[axis]) for bone, axis in weight_channels(key)})
        solved.append(sk)
    frames = build_frames(rig, solved, fps, diag, instances)
    dynamic = [i for i, sk in enumerate(solved) if sk.key.balance == "dynamic"]  # frames["keys"] follow `solved`
    check_dynamic(frames, dynamic, diag)  # L2
    check_overlap(frames, diag, rig)
    return Result(ir["name"], rig, diag, solved, frames, key_records(rig, solved, frames), ir["version"])


def solve_document(path: Path, height: float = DEFAULT_HEIGHT_M, fps: float = 10.0) -> Result:
    return solve_ir(parse_file(Path(path)), height, fps)
