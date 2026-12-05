// Fizol versioning (spec/FIZOL.md §0): a document declares the language version it is written for.
import { describe, it, expect } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { parse, FIZOL_VERSION } from "../src/index.js";

const DSL = join(dirname(fileURLToPath(import.meta.url)), "../..");
const [MAJOR, MINOR] = FIZOL_VERSION.split(".").map(Number) as [number, number];
const doc = (version: string | null) =>
  [
    'fizol exercise "V"',
    ...(version === null ? [] : [`  version ${version}`]),
    "  rig humanoid",
    '  step "Hold" 1s linear:',
    "    ground-lock: feet",
  ].join("\n");

describe("language version", () => {
  it("reads documents of its own major up to its own minor", () => {
    for (let minor = 0; minor <= MINOR; minor++) expect(parse(doc(`${MAJOR}.${minor}`)).errors).toEqual([]);
  });

  it("refuses a newer minor or another major by name", () => {
    for (const v of [`${MAJOR}.${MINOR + 1}`, `${MAJOR + 1}.0`]) {
      expect(parse(doc(v)).errors).toEqual([
        expect.objectContaining({ line: 2, message: expect.stringContaining(`written for Fizol ${v}`) }),
      ]);
    }
  });

  it("rejects a malformed or repeated declaration", () => {
    expect(parse(doc("two")).errors[0]?.message).toMatch(/version <major>\.<minor>/);
    const twice = doc("0.2").replace("  rig humanoid", "  version 0.2\n  rig humanoid");
    expect(parse(twice).errors[0]?.message).toMatch(/declared twice/);
  });

  it("an undeclared version reads as the parser's own (Posecode documents have none)", () => {
    expect(parse(doc(null)).errors).toEqual([]);
  });

  it.each(["../../content/motions", "golden"])("every document in %s declares its version", (dir) => {
    const files = readdirSync(join(DSL, dir)).filter((f) => f.endsWith(".fizol"));
    expect(files.length).toBeGreaterThan(0);
    for (const f of files) expect(readFileSync(join(DSL, dir, f), "utf8"), f).toMatch(/^fizol [^\n]+\n {2}version \d+\.\d+\n/);
  });
});

describe("weight (Fizol 0.3)", () => {
  const step = (line: string) =>
    parse(['fizol exercise "W"', "  version 0.3", "  rig humanoid", '  step "Shift" 1s flow:', "    ground-lock: left foot, toes_right", line].join("\n"));

  it("names the contacts the centre of mass stands over", () => {
    expect(step("    weight: left foot").ir?.phases[0]?.weightOver).toEqual(["foot_left"]);
  });

  it("knows only contacts", () => {
    expect(step("    weight: tail").errors[0]?.message).toMatch(/unknown weight effector: "tail"/);
  });

  it("is new in 0.3: a 0.2 parser would refuse the document by its version", () => {
    expect(parse(doc("0.3")).errors).toEqual([]);
  });
});
