// Fizol 0.2: props from the registry, `carry`, `release`, `lockout`, `reach: <prop> floor` (ADR-0009 D9, stage 1).
import { describe, it, expect } from "vitest";
import { parse, PROPS } from "../src/index.js";

const doc = (head: string, steps: string) =>
  `fizol exercise "T"\n  rig humanoid\n${head}  pose start = standing\n${steps}  repeat 1\n`;

const errorsOf = (source: string) => parse(source).errors.map((e) => e.message).join("\n");

describe("props from the registry", () => {
  it("the registry has the kettlebell", () => {
    expect(PROPS.map((p) => p.id)).toContain("kettlebell@1");
  });

  it("declares a named instance with a mass, or the registry default", () => {
    const { ir, errors } = parse(
      doc("  prop kb = kettlebell 24kg\n  prop light = kettlebell@1\n", '  step "Stand" 1s flow:\n    ground-lock: feet\n'),
    );
    expect(errors).toEqual([]);
    expect(ir!.version).toBe("0.4.0");
    expect(ir!.propInstances).toEqual([
      { name: "kb", prop: "kettlebell@1", massKg: 24 },
      { name: "light", prop: "kettlebell@1", massKg: 16 },
    ]);
    expect(ir!.props).toEqual([]);
  });

  it("the registry has the weapons, each in a forward and a reverse grip, with a mass in fractions of a kilo", () => {
    for (const id of ["stick@1", "machete@1", "knife@1", "karambit@1"]) {
      const weapon = PROPS.find((p) => p.id === id)!;
      expect(Object.keys(weapon.holds).sort()).toEqual(["forward", "reverse"]);
    }
    const { ir, errors } = parse(
      doc("  prop blade = machete 0.9kg\n  prop s = stick\n", '  step "S" 1s flow:\n    carry: hand_right blade forward\n    carry: hand_left s reverse\n    ground-lock: feet\n'),
    );
    expect(errors).toEqual([]);
    expect(ir!.propInstances).toEqual([
      { name: "blade", prop: "machete@1", massKg: 0.9 },
      { name: "s", prop: "stick@1", massKg: 0.35 },
    ]);
    expect(errorsOf(doc("  prop bolo = machete\n", '  step "S" 1s flow:\n    ground-lock: feet\n'))).toMatch(/is taken/); // an alias is not a name
  });

  it("refuses an unknown prop, a mass out of range and a taken name", () => {
    expect(errorsOf(doc("  prop kb = anvil\n", '  step "S" 1s flow:\n    ground-lock: feet\n'))).toMatch(/unknown prop "anvil"/);
    expect(errorsOf(doc("  prop kb = kettlebell 60kg\n", '  step "S" 1s flow:\n    ground-lock: feet\n'))).toMatch(/4–48 kg/);
    expect(errorsOf(doc("  prop feet = kettlebell\n", '  step "S" 1s flow:\n    ground-lock: feet\n'))).toMatch(/is taken/);
  });

  it("keeps Posecode scene props as they were", () => {
    const { ir } = parse(doc("  prop chair\n", '  step "S" 1s flow:\n    ground-lock: feet\n'));
    expect(ir!.props).toEqual(["chair"]);
    expect(ir!.propInstances).toBeUndefined();
  });
});

describe("carry, release, lockout", () => {
  const head = "  prop kb = kettlebell 16kg\n";

  it("puts carries, releases and lockouts into the phases", () => {
    const steps = [
      '  step "Take" 1s flow:\n    carry: hand_right kb hang\n    reach: kb floor\n    ground-lock: feet\n',
      '  step "Press" 1s drive:\n    carry: hand_right kb rack\n    lockout: arm_right\n    ground-lock: feet\n',
      '  step "Put down" 1s settle:\n    release: kb\n    ground-lock: feet\n',
    ].join("");
    const { ir, errors } = parse(doc(head, steps));
    expect(errors).toEqual([]);
    const [take, press, down] = ir!.phases;
    expect(take!.carries).toEqual([{ prop: "kb", hands: ["hand_right"], hold: "hang" }]);
    expect(take!.reaches).toEqual([{ effector: "kb", target: "floor" }]);
    expect(press!.lockouts).toEqual(["arm_right"]);
    expect(down!.releases).toEqual(["kb"]);
    expect(down!.carries).toBeUndefined();
  });

  it("a carry may sit in the start pose: the prop is in the hand from the start", () => {
    const source = `fizol exercise "T"\n  rig humanoid\n${head}  pose start = standing:\n    carry: hand_left kb rack\n  step "S" 1s flow:\n    ground-lock: feet\n  repeat 1\n`;
    const { ir, errors } = parse(source);
    expect(errors).toEqual([]);
    expect(ir!.startCarries).toEqual([{ prop: "kb", hands: ["hand_left"], hold: "rack" }]);
  });

  it("a hold that takes two hands accepts `hands`", () => {
    const { ir, errors } = parse(doc(head, '  step "Swing" 1s flow:\n    carry: hands kb hang\n    ground-lock: feet\n'));
    expect(errors).toEqual([]);
    expect(ir!.phases[0]!.carries).toEqual([{ prop: "kb", hands: ["hand_left", "hand_right"], hold: "hang" }]);
  });

  it("expands `arms` to both arms", () => {
    const { ir } = parse(doc(head, '  step "Up" 1s flow:\n    lockout: arms\n    ground-lock: feet\n'));
    expect(ir!.phases[0]!.lockouts).toEqual(["arm_left", "arm_right"]);
  });

  it.each([
    ['    carry: hand_right bell rack\n', /"bell" is not a declared prop/],
    ['    carry: hand_right kb overhead\n', /no hold "overhead"; expected one of hang, rack/],
    ['    carry: hands kb rack\n', /takes 1 hand\(s\), not 2/],
    ['    carry: feet kb rack\n', /carry needs hands/],
    ['    carry: hand_right kb\n', /expected `carry: <hands> <prop> <hold>`/],
    ['    release: kb\n', /not in the hands here/],
    ['    lockout: leg_right\n', /unknown lockout limb "leg_right"/],
    ['    reach: kb hand_left\n', /a prop reaches only the floor/],
  ])("refuses %j", (line, message) => {
    expect(errorsOf(doc(head, `  step "S" 1s flow:\n${line}    ground-lock: feet\n`))).toMatch(message);
  });

  it("refuses one hand on two props and a prop carried and released at once", () => {
    const two = "  prop a = kettlebell\n  prop b = kettlebell\n";
    expect(errorsOf(doc(two, '  step "S" 1s flow:\n    carry: hand_right a hang\n    carry: hand_right b hang\n'))).toMatch(
      /cannot hold `b` and `a` at once/,
    );
    expect(errorsOf(doc(head, '  step "S" 1s flow:\n    carry: hand_right kb hang\n    release: kb\n'))).toMatch(
      /both carried and released/,
    );
  });

  it("`carry` outside a step is an error", () => {
    expect(errorsOf(`fizol exercise "T"\n  rig humanoid\n${head}  carry: hand_right kb rack\n  step "S" 1s flow:\n    ground-lock: feet\n`)).toMatch(
      /`carry` outside of a step/,
    );
  });
});
