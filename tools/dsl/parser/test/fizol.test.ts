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
