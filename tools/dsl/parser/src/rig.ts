/**
 * The rig registry: Fizol's vocabulary lives in data, not in parser code (ADR-0009 D3).
 *
 * `tools/dsl/registry/rigs/humanoid@1.json` is shared with the solver: the parser reads the
 * vocabulary (bones, groups, actions, ROM, effectors, ground-lock contacts, start poses), the
 * solver additionally reads geometry, masses and contact surfaces.
 *
 * Seam: one default rig today. Selecting a rig per document (`rig humanoid@1`, other rigs)
 * means passing a loaded `Rig` through `parse()` instead of this module-level default.
 */

import { readdirSync, readFileSync } from "node:fs";

export interface RigAction {
  axis: "x" | "y" | "z";
  sign: number;
}

export interface RigLimit {
  min: number;
  max: number;
}

export interface RigPoseTarget {
  joint: string;
  action: string;
  degrees: number;
}

export interface RigPose {
  targets: RigPoseTarget[];
  /** Default floor contacts of the pose (ground-lock names); empty = not supported by the solver yet. */
  contacts: string[];
}

export interface Rig {
  id: string;
  aliases: string[];
  actions: Record<string, RigAction>;
  flexionSign: Record<string, number>;
  axialTypes: string[];
  bones: { id: string; parent: string | null }[];
  groups: Record<string, string[]>;
  rom: Record<string, Record<string, RigLimit>>;
  effectors: { sides: string[]; groups: Record<string, string[]> };
  groundLock: Record<string, string[]>;
  poses: Record<string, RigPose>;
  /** Fizol 0.2: whole limbs for `lockout` (`arm_right` → its joints; `arms` → both). */
  limbs: { sides: Record<string, string[]>; groups: Record<string, string[]> };
}

/** Resolved from both `src/` (tests) and `dist/` (built CLI): each sits one level below `parser/`. */
const DEFAULT_RIG_URL = new URL("../../registry/rigs/humanoid@1.json", import.meta.url);

export function loadRig(url: URL = DEFAULT_RIG_URL): Rig {
  return JSON.parse(readFileSync(url, "utf8")) as Rig;
}

/** The rig every document is parsed against (see the seam above). */
export const RIG: Rig = loadRig();

/** A hold of a prop: how many hands may hold it this way (the geometry is the solver's). */
export interface PropHold {
  hands: number[];
}

/** A prop from `registry/props/` (ADR-0009 D3): the parser needs its names, mass range and holds. */
export interface PropSpec {
  id: string;
  aliases: string[];
  mass: { defaultKg: number; minKg: number; maxKg: number };
  holds: Record<string, PropHold>;
}

const PROPS_DIR = new URL("../../registry/props/", import.meta.url);

export function loadProps(dir: URL = PROPS_DIR): PropSpec[] {
  return readdirSync(dir)
    .filter((name) => name.endsWith(".json"))
    .sort()
    .map((name) => JSON.parse(readFileSync(new URL(name, dir), "utf8")) as PropSpec);
}

/** Every prop a document may declare with `prop <name> = <type>`: a new apparatus is a new file. */
export const PROPS: readonly PropSpec[] = loadProps();

/** The prop a written type resolves to: its id (`kettlebell@1`) or an alias (`kettlebell`). */
export function propTypeFor(name: string): PropSpec | null {
  return PROPS.find((prop) => prop.id === name || prop.aliases.includes(name)) ?? null;
}
