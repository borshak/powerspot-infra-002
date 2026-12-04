// Modified for Fizol (PowerSpot), 2026-12-05: ROM table moved into the rig registry; ankle and wrist ranges widened.
// Original: posecode-parser 0.6.0 (posecode-dev/posecode@953ab3e), Apache-2.0. See ../../FORK.md.
/**
 * Configured Range-of-Motion (ROM) limits per joint type and action, in degrees.
 *
 * Values are implementation bounds informed by the project's cited references;
 * they are not a clinical assessment or a guarantee that a complete motion is
 * safe for a particular person. The clamp pass treats
 * `max` as a HARD ceiling: e.g. a requested knee flexion of 200° is clamped to
 * 144°, preventing that authored channel from exceeding its configured bound.
 *
 * `min` is the floor of the achievable angle for that action direction (0 for
 * most; small positive ceilings on extension capture hyperextension limits).
 */

export interface RomLimit {
  min: number;
  max: number;
}

type ActionLimits = Record<string, RomLimit>;

/**
 * Keyed by joint type (see joints.boneType). Registry data: `rom` in the rig. Fizol widens ankle
 * dorsiflexion to 35° (weight-bearing deep squat) and wrist extension to 85° (hands flat on the
 * floor) and adds the scapula.
 */
const ROM: Record<string, ActionLimits> = RIG.rom;

import {
  ACTION_NAMES,
  actionAxis,
  boneType,
  expandJoint,
  flexionSign,
  isLeft,
} from "./joints.js";
import type { Axis } from "./types.js";
import { RIG } from "./rig.js";

/** Look up the ROM limit for a bone + action, or null if undefined. */
export function romFor(boneId: string, action: string): RomLimit | null {
  const limits = ROM[boneType(boneId)];
  if (!limits) return null;
  return limits[action] ?? null;
}

/** True when an anatomical action is defined for this concrete bone. */
export function isActionAllowed(boneId: string, action: string): boolean {
  return romFor(boneId, action) !== null;
}

/**
 * Actions valid for every bone represented by a DSL joint/group name. The
 * intersection makes completions for heterogeneous groups such as `fingers`
 * safe: thumb-only abduction is not offered for all fingers at once.
 */
export function actionsForJoint(joint: string): string[] {
  const bones = expandJoint(joint);
  if (bones.length === 0) return [];
  const axial = bones.every((bone) => AXIAL_TYPES.has(boneType(bone)));
  return ACTION_NAMES.filter(
    (action) =>
      (!axial || (action !== "rotate-in" && action !== "rotate-out")) &&
      bones.every((bone) => isActionAllowed(bone, action)),
  );
}

const AXIAL_TYPES = new Set(RIG.axialTypes);

/** True for the accepted-but-deprecated ambiguous axial rotation spelling. */
export function isLegacyAxialAction(boneId: string, action: string): boolean {
  return AXIAL_TYPES.has(boneType(boneId)) &&
    (action === "rotate-in" || action === "rotate-out");
}

/** Signed per-axis rotation range, degrees, in a bone's LOCAL Euler frame. */
export type EulerRom = Record<Axis, RomLimit>;

/**
 * The full ROM of a bone expressed as a signed Euler box in the renderer's
 * local frame: the same frame `clamp.ts` resolves authored actions into
 * (flexion-sign per joint, Y/Z mirrored on left-side bones). Each axis range is
 * the union of every action that rotates it; axes with no ROM entry stay
 * `{min: 0, max: 0}`, locking them (a knee is a pure hinge). This is what lets
 * the IK solver honour the same configured limits as authored angles: any
 * solved joint rotation clamped into this box is inside that ROM box.
 *
 * Returns null for bones without ROM data (e.g. `head`).
 */
export function eulerRomFor(boneId: string): EulerRom | null {
  const limits = ROM[boneType(boneId)];
  if (!limits) return null;

  const box: EulerRom = {
    x: { min: 0, max: 0 },
    y: { min: 0, max: 0 },
    z: { min: 0, max: 0 },
  };
  for (const [action, rom] of Object.entries(limits)) {
    const aa = actionAxis(action);
    if (!aa) continue;
    // Mirrors the sign resolution in clamp.ts exactly.
    const flexFlip =
      action === "flex" || action === "extend" ? flexionSign(boneType(boneId)) : 1;
    const mirror = isLeft(boneId) && aa.axis !== "x" ? -1 : 1;
    const sign = aa.sign * flexFlip * mirror;
    const range = box[aa.axis];
    range.min = Math.min(range.min, sign * rom.min, sign * rom.max);
    range.max = Math.max(range.max, sign * rom.min, sign * rom.max);
  }
  return box;
}

/**
 * Clamp a requested angle (degrees) into its ROM. Returns the clamped value;
 * if there is no ROM entry, returns the request unchanged.
 */
export function clampAngle(boneId: string, action: string, degrees: number): number {
  const rom = romFor(boneId, action);
  if (!rom) return degrees;
  return Math.min(rom.max, Math.max(rom.min, degrees));
}
