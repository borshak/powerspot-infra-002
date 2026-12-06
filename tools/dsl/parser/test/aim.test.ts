// Fizol 0.4: `aim:` — a held weapon placed and pointed in the figure's stance; the solver turns the arm.
import { describe, it, expect } from "vitest";
import { parse } from "../src/index.js";

const doc = (start: string, steps: string) =>
  `fizol exercise "T"\n  rig humanoid\n  prop blade = machete\n  pose start = standing:\n    carry: hand_right blade forward\n${start}${steps}  repeat 1\n`;

const errorsOf = (source: string) => parse(source).errors.map((e) => e.message).join("\n");

describe("aim", () => {
  it("puts the grip place, the tip and the edge into the phase, and a start aim into the document", () => {
    const { ir, errors } = parse(
      doc(
        "    aim: blade at forward-right 0.6 tip up\n",
        '  step "Cut" 0.3s snap:\n    aim: blade at forward-down-left 0.8 tip down-left edge down\n    ground-lock: feet\n',
      ),
    );
    expect(errors).toEqual([]);
    expect(ir!.version).toBe("0.4.0");
    expect(ir!.startAims).toEqual([{ prop: "blade", at: { toward: ["forward", "right"], reach: 0.6 }, tip: ["up"] }]);
    expect(ir!.phases[0]!.aims).toEqual([{ prop: "blade", at: { toward: ["forward", "down", "left"], reach: 0.8 }, tip: ["down", "left"], edge: ["down"] }]);
  });

  it("takes the clauses in any order and any of them alone", () => {
    const { ir, errors } = parse(doc("", '  step "S" 1s flow:\n    aim: blade edge up tip back\n    ground-lock: feet\n'));
    expect(errors).toEqual([]);
    expect(ir!.phases[0]!.aims).toEqual([{ prop: "blade", tip: ["back"], edge: ["up"] }]);
  });

  it("refuses an unknown way, opposite ways, a reach out of 0–1, an empty aim and an undeclared prop", () => {
    const step = (line: string) => doc("", `  step "S" 1s flow:\n    ${line}\n    ground-lock: feet\n`);
    expect(errorsOf(step("aim: blade tip sideways"))).toMatch(/is not a way/);
    expect(errorsOf(step("aim: blade tip up-down"))).toMatch(/opposite/);
    expect(errorsOf(step("aim: blade at forward 1.5"))).toMatch(/at most 1/);
    expect(errorsOf(step("aim: blade"))).toMatch(/expected `aim:/);
    expect(errorsOf(step("aim: sword tip up"))).toMatch(/not a declared prop/);
    expect(errorsOf(step("aim: blade tip up\n    aim: blade edge down"))).toMatch(/aimed twice/);
  });
});
