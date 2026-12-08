"""Stage contracts (ADR-0009 D5): the solver reads the IR, hands on frames and reports, each by its schema.

Golden fixtures (tools/dsl/golden): `<name>.ir.json` is what the parser gives for `<name>.fizol`
(checked on the parser side); `<name>.frames.json` is what the solver makes of that IR. A rewritten
stage — a parser in Rust, a solver on Pinocchio — passes the same files.

FIZOL_UPDATE_GOLDEN=1 rewrites the golden frames from the current solver (review the diff).
"""

import json
import os
import re
from pathlib import Path

import pytest

from fizol_solver import anchors, contract
from fizol_solver.cli import main as build
from fizol_solver.pipeline import solve_ir

GOLDEN = Path(__file__).resolve().parents[2] / "golden"
GOLDEN_FPS = 5.0  # enough frames to cover the easing, small enough to read a diff
ATOL = 2e-3  # metres: an optimiser on another platform may land a little elsewhere
SOURCES = Path(__file__).resolve().parents[1] / "fizol_solver"

goldens = sorted(p.name.removesuffix(".ir.json") for p in GOLDEN.glob("*.ir.json"))


def golden_text(frames: dict) -> str:
    """One frame per line, so a change reads as a diff of the frames it touched."""
    head = json.dumps({k: v for k, v in frames.items() if k != "frames"}, separators=(",", ":"))
    body = ",\n".join(json.dumps(f, separators=(",", ":")) for f in frames["frames"])
    return head[:-1] + ',"frames":[\n' + body + "\n]}\n"


def mismatch(got, want, path: str = "") -> str | None:
    if isinstance(want, dict):
        if not isinstance(got, dict) or set(got) != set(want):
            return f"{path}: keys {sorted(got) if isinstance(got, dict) else got!r} != {sorted(want)}"
        return next((m for k in want if (m := mismatch(got[k], want[k], f"{path}/{k}"))), None)
    if isinstance(want, list):
        if not isinstance(got, list) or len(got) != len(want):
            return f"{path}: length {len(got) if isinstance(got, list) else got!r} != {len(want)}"
        return next((m for i, w in enumerate(want) if (m := mismatch(got[i], w, f"{path}/{i}"))), None)
    numbers = (int, float)
    if isinstance(want, numbers) and not isinstance(want, bool) and isinstance(got, numbers) and not isinstance(got, bool):
        return None if abs(got - want) <= ATOL else f"{path}: {got} != {want} (±{ATOL})"
    return None if got == want else f"{path}: {got!r} != {want!r}"


@pytest.mark.parserless
def test_the_goldens_are_there():
    assert len(goldens) >= 3
    for name in goldens:
        assert (GOLDEN / f"{name}.fizol").exists(), f"{name}.ir.json has no source document"


@pytest.mark.parserless
@pytest.mark.parametrize("name", goldens)
def test_golden_ir_gives_golden_frames(name):
    parsed = json.loads((GOLDEN / f"{name}.ir.json").read_text())
    assert contract.problems("ir", parsed) == []
    # the keys from the golden's anchors: the frames are the contract, the same on every machine
    pinned_at = GOLDEN / f"{name}{anchors.SUFFIX}"
    if os.environ.get("FIZOL_UPDATE_GOLDEN") == "1" and not pinned_at.exists():
        anchors.write(pinned_at, solve_ir(parsed, fps=GOLDEN_FPS).anchors)
    assert pinned_at.exists(), f"{pinned_at} is missing: run with FIZOL_UPDATE_GOLDEN=1"
    result = solve_ir(parsed, fps=GOLDEN_FPS, anchors=anchors.read(pinned_at))
    assert result.ok, result.diagnostics.render()
    assert contract.problems("frames", result.frames) == []
    target = GOLDEN / f"{name}.frames.json"
    text = golden_text(result.frames)
    if os.environ.get("FIZOL_UPDATE_GOLDEN") == "1":
        target.write_text(text)
    assert target.exists(), f"{target} is missing: run with FIZOL_UPDATE_GOLDEN=1"
    assert mismatch(json.loads(text), json.loads(target.read_text())) is None


@pytest.mark.parserless
def test_a_broken_ir_is_refused_before_solving():
    parsed = json.loads((GOLDEN / f"{goldens[0]}.ir.json").read_text())
    parsed["ir"]["phases"][0]["durationSec"] = 0
    parsed["ir"]["phases"][0]["balance"] = "sometimes"
    result = solve_ir(parsed)
    assert not result.ok and result.frames is None
    assert {d.code for d in result.diagnostics.items} == {"ir.schema"}
    assert any("balance" in d.message for d in result.diagnostics.items)


@pytest.mark.parserless
def test_a_pose_without_support_has_no_margin_rather_than_infinity():
    parsed = json.loads((GOLDEN / f"{goldens[0]}.ir.json").read_text())
    frames = solve_ir(parsed, fps=GOLDEN_FPS).frames
    frames["frames"][0]["margin"] = None
    frames["keys"][0]["margin"] = None
    assert contract.problems("frames", frames) == []
    json.dumps(frames, allow_nan=False)


def test_the_report_matches_its_schema(tmp_path, capsys, doc):
    falling = doc('  step "Upright squat" 1s settle:\n    hips: flex 80\n    knees: flex 95\n    ground-lock: feet\n', name="falling.fizol")
    code = build([str(GOLDEN), str(falling), "--out", str(tmp_path), "--styles", "svg-anim", "--frames", "--json"])
    report = json.loads(capsys.readouterr().out)
    assert code == 1  # the falling document fails the build
    assert contract.problems("report", report) == []
    assert report["version"] == contract.REPORT_VERSION
    documents = report["documents"]
    assert {r["slug"]: r["ok"] for r in documents} == {**{n: True for n in goldens}, "falling": False}
    assert {r["fizol"] for r in documents} == {json.loads((GOLDEN / f"{goldens[0]}.ir.json").read_text())["ir"]["version"]}
    for name in goldens:
        assert contract.problems("frames", json.loads((tmp_path / f"{name}.frames.json").read_text())) == []


@pytest.mark.parserless
def test_an_ir_of_another_language_version_is_refused_by_name():
    """The solver names the versions it reads; a newer IR is not reported as a parser bug."""
    parsed = json.loads((GOLDEN / f"{goldens[0]}.ir.json").read_text())
    major, minor = (int(x) for x in contract.IR_VERSIONS[-1].split("."))
    for newer in (f"{major}.{minor + 1}.0", f"{major + 1}.0.0"):
        parsed["ir"]["version"] = newer
        result = solve_ir(parsed)
        assert [d.code for d in result.diagnostics.errors] == ["ir.version"]
        assert result.fizol == newer and result.frames is None


@pytest.mark.parserless
def test_every_diagnostic_code_is_in_the_report_contract():
    """A new code is a change of the contract and of the authoring guide, not a silent addition."""
    emitted = set()
    for source in SOURCES.rglob("*.py"):
        text = source.read_text()
        emitted |= set(re.findall(r'\.(?:error|warning|info|add)\(\s*[^,()]+(?:\([^()]*\))?[^,()]*,\s*"([a-z][a-z.-]*)"', text))
    known = {c["const"] for c in contract.validator("report").schema["$defs"]["code"]["anyOf"]}
    assert emitted, "no codes found: the pattern above no longer matches the sources"
    assert emitted <= known, f"codes missing from report.schema.json: {sorted(emitted - known)}"
    guide = (SOURCES.parents[1] / "spec" / "llm-authoring-fizol.md").read_text()
    authoring = {"parse", "rom.clamp", "balance.fall", "floor.penetration", "contact.gap", "contact.slide", "reach.miss"}
    assert all(f"`{c}`" in guide for c in authoring)
