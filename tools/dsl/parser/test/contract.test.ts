// The parser's side of the stage contracts (ADR-0009 D5): what it prints matches schema/ir.schema.json,
// and the golden documents produce exactly the golden IR the solver is tested on.
// FIZOL_UPDATE_GOLDEN=1 rewrites golden/*.ir.json from the current parser (review the diff).
import { describe, it, expect } from "vitest";
import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { Ajv2020 } from "ajv/dist/2020.js";
import { parse } from "../src/index.js";

const DSL = join(dirname(fileURLToPath(import.meta.url)), "../..");
const GOLDEN = join(DSL, "golden");
const SOURCES = [join(DSL, "spec/examples"), join(DSL, "../../content/motions"), GOLDEN];

const schema = JSON.parse(readFileSync(join(DSL, "schema/ir.schema.json"), "utf8"));
const validate = new Ajv2020({ allErrors: true, strict: true }).compile(schema);

function motions(dir: string): string[] {
  if (!existsSync(dir)) return [];
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return motions(path);
    return /\.(fizol|posecode)$/.test(name) ? [path] : [];
  });
}

const documents = SOURCES.flatMap(motions);
const goldens = readdirSync(GOLDEN).filter((f) => f.endsWith(".fizol"));

describe("IR contract", () => {
  it("finds documents and goldens", () => {
    expect(documents.length).toBeGreaterThan(80);
    expect(goldens.length).toBeGreaterThan(0);
  });

  it.each(documents.map((p) => [p.slice(DSL.length + 1), p]))("%s matches ir.schema.json", (_, path) => {
    const result = parse(readFileSync(path, "utf8"));
    validate(result);
    expect(validate.errors ?? []).toEqual([]);
  });

  it("a failed parse matches it too: no IR, errors present", () => {
    const result = parse('fizol exercise "T"\n  rig humanoid\n  step "x" 1s:\n    knees: bend 10\n');
    expect(result.ir).toBeNull();
    expect(validate(result)).toBe(true);
    expect(validate({ ...result, errors: [] })).toBe(false);
  });

  it.each(goldens)("golden %s gives the golden IR", (file) => {
    const result = parse(readFileSync(join(GOLDEN, file), "utf8"));
    const target = join(GOLDEN, file.replace(/\.fizol$/, ".ir.json"));
    const text = JSON.stringify(result, null, 2) + "\n";
    if (process.env.FIZOL_UPDATE_GOLDEN === "1") writeFileSync(target, text);
    expect(existsSync(target), `${target} is missing: run with FIZOL_UPDATE_GOLDEN=1`).toBe(true);
    expect(JSON.parse(text)).toEqual(JSON.parse(readFileSync(target, "utf8")));
  });
});
