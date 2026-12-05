import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { FIZOL_VERSION, parse } from "../src/index.js";
import { validatePaths } from "../src/cli.js";

const BODY = `  rig humanoid
  pose start = standing
  step "Lower" 1.2s settle:
    hips: flex 60
    knees: flex 70
    ground-lock: feet
  repeat 1
`;

describe("Fizol header and files", () => {
  it("accepts the fizol header", () => {
    const { ir, errors } = parse(`fizol exercise "Squat"\n${BODY}`);
    expect(errors).toEqual([]);
    expect(ir?.name).toBe("Squat");
  });

  it("keeps accepting the posecode header (syntactic compatibility, ADR-0009 D2)", () => {
    const { errors } = parse(`posecode exercise "Squat"\n${BODY}`);
    expect(errors).toEqual([]);
  });

  it("rejects any other header keyword and names the fizol form", () => {
    const { ir, errors } = parse(`motion exercise "Squat"\n${BODY}`);
    expect(ir).toBeNull();
    expect(errors[0]!.message).toMatch(/fizol <kind>/);
  });

  it("validates .fizol and .posecode files side by side", () => {
    const root = mkdtempSync(join(tmpdir(), "fizol-validator-"));
    writeFileSync(join(root, "a.fizol"), `fizol exercise "A"\n${BODY}`);
    writeFileSync(join(root, "b.posecode"), `posecode exercise "B"\n${BODY}`);
    writeFileSync(join(root, "c.txt"), "ignored");
    expect(validatePaths([root])).toMatchObject({ fileCount: 2, errorCount: 0 });
  });

  it("exposes its own version", () => {
    expect(FIZOL_VERSION).toMatch(/^\d+\.\d+\.\d+$/);
  });
});

describe("Fizol registry vocabulary", () => {
  const doc = (body: string, start = "standing") =>
    `fizol exercise "T"\n  rig humanoid\n  pose start = ${start}\n${body}  repeat 1\n`;

  it("resolves the rig alias to its registry id", () => {
    const { ir } = parse(doc('  step "s" 1s flow:\n    knees: flex 10\n'));
    expect(ir?.rig).toBe("humanoid");
    expect(ir?.rigId).toBe("humanoid@1");
  });

  it("accepts the kneeling and all-fours start poses with their base channels and contacts", () => {
    const { ir, errors } = parse(doc('  step "s" 1s flow:\n    spine: flex 10\n', "all-fours"));
    expect(errors).toEqual([]);
    expect(ir?.startContacts).toEqual(["hands", "knees", "shins"]);
    const hip = ir?.startPoseBase?.find((t) => t.boneId === "hip_left");
    expect(hip?.euler.x).toBe(-90);
    expect(parse(doc('  step "s" 1s flow:\n    neck: flex 10\n', "kneeling")).errors).toEqual([]);
  });

  it("keeps Posecode's seated base (hips flexed 90°)", () => {
    const { ir } = parse(doc('  step "s" 1s flow:\n    neck: flex 10\n', "seated"));
    expect(ir?.startPoseBase?.find((t) => t.boneId === "hip_right")?.euler.x).toBe(-90);
  });

  it("moves the scapulae: elevation is -Z on the right and mirrored on the left", () => {
    const { ir, errors } = parse(doc('  step "s" 1s flow:\n    scapulae: elevate 20\n    scapulae: protract 10\n'));
    expect(errors).toEqual([]);
    const right = ir?.phases[0]?.targets.find((t) => t.boneId === "scapula_right");
    const left = ir?.phases[0]?.targets.find((t) => t.boneId === "scapula_left");
    expect(right?.euler).toEqual({ x: 0, y: 10, z: -20 });
    expect(left?.euler).toEqual({ x: 0, y: -10, z: 20 });
  });

  it("allows knees and shins as ground-lock contacts, including the natural forms", () => {
    const { ir, errors } = parse(doc('  step "s" 1s flow:\n    spine: flex 10\n    ground-lock: knees, shins, hands\n', "all-fours"));
    expect(errors).toEqual([]);
    expect(ir?.phases[0]?.groundLock).toEqual(["knees", "shins", "hands"]);
    const natural = parse(doc('  step "s" 1s flow:\n    spine: flex 10\n    ground-lock: left knee, right shin\n', "kneeling"));
    expect(natural.ir?.phases[0]?.groundLock).toEqual(["knee_left", "shin_right"]);
  });

  it("widens ankle dorsiflexion to 35° without a clamp warning", () => {
    const { warnings } = parse(doc('  step "s" 1s flow:\n    ankles: dorsiflex 30\n    ground-lock: feet\n'));
    expect(warnings).toEqual([]);
  });
});

describe("balance directive", () => {
  const doc = (line: string) =>
    `fizol exercise "T"\n  rig humanoid\n  pose start = standing\n  step "s" 1s settle:\n    knees: flex 60\n${line}    ground-lock: feet\n  repeat 1\n`;

  it("carries the balance mode into the phase", () => {
    for (const mode of ["off", "check", "auto", "dynamic"]) {
      const { ir, errors } = parse(doc(`    balance: ${mode}\n`));
      expect(errors).toEqual([]);
      expect(ir?.phases[0]?.balance).toBe(mode);
    }
  });

  it("omits balance when not written (the solver default is check)", () => {
    expect(parse(doc("")).ir?.phases[0]?.balance).toBeUndefined();
  });

  it("rejects an unknown balance mode with the allowed list", () => {
    const { errors } = parse(doc("    balance: maybe\n"));
    expect(errors[0]?.message).toMatch(/unknown balance mode "maybe".*off, check, auto, dynamic/);
  });
});

describe("fizol ir", () => {
  it("prints the IR as JSON and fails on errors", async () => {
    const { irCommand } = await import("../src/cli.js");
    const root = mkdtempSync(join(tmpdir(), "fizol-ir-"));
    const ok = join(root, "ok.fizol");
    writeFileSync(ok, `fizol exercise "A"\n${BODY}`);
    const good = irCommand(ok);
    expect(good.code).toBe(0);
    expect(JSON.parse(good.output).ir.name).toBe("A");
    const bad = join(root, "bad.fizol");
    writeFileSync(bad, `fizol exercise "B"\n${BODY.replace("knees: flex 70", "kneez: flex 70")}`);
    expect(irCommand(bad).code).toBe(1);
  });
});
