// Modified for Fizol (PowerSpot), 2026-12-05: vocabulary tables moved into the rig registry (registry/rigs/humanoid@1.json).
// Original: posecode-parser 0.6.0 (posecode-dev/posecode@953ab3e), Apache-2.0. See ../../FORK.md.
/**
 * Joint vocabulary and the semantic-action → rotation-axis mapping.
 *
 * Coordinate convention (must match the renderer's rig: see spec/SPEC.md):
 *   Rest pose: standing, arms at sides, facing +Z. Each bone rotates in its
 *   own local frame where
 *     X = sagittal plane  (flexion / extension)
 *     Y = longitudinal    (internal / external rotation)
 *     Z = frontal plane   (abduction / adduction)
 *   The unmirrored sign of each action is the RIGHT side's (the body's right
 *   is -X); left-side bones mirror the Y and Z axes so symmetric cues look
 *   symmetric: `shoulders: abduct 80` lifts both arms away from the midline.
 */

import type { Axis } from "./types.js";
import { RIG } from "./rig.js";

/** Every bone the rig exposes (registry data, ADR-0009 D3). The renderer must provide a Bone for each id. */
export const BONES: readonly string[] = RIG.bones.map((bone) => bone.id);

export type BoneId = string;

const BONE_SET = new Set<string>(BONES);

/** Symmetric DSL group names → the bones they expand to (registry data). */
const GROUPS: Record<string, string[]> = RIG.groups;

/** Symmetric group names usable as joints in the DSL (e.g. "shoulders"). */
export const JOINT_GROUP_NAMES = Object.keys(GROUPS);

/** Every joint name the DSL accepts: symmetric groups + explicit bones. */
export const JOINT_NAMES = [...JOINT_GROUP_NAMES, ...BONES];

/**
 * Resolve a DSL joint name into one or more bone ids.
 * Returns an empty array if the name is unknown (caller emits the error).
 */
export function expandJoint(name: string): string[] {
  const group = GROUPS[name];
  if (group) return [...group];
  if (BONE_SET.has(name)) return [name];
  return [];
}

/** Per-side reach/pin effectors (friendly aliases the solver maps to contact surfaces; registry data). */
const EFFECTOR_SIDES: readonly string[] = RIG.effectors.sides;

/** Symmetric effector groups → the per-side effectors they expand to (registry data). */
const EFFECTOR_GROUPS: Record<string, string[]> = RIG.effectors.groups;

/** Every effector name `reach:` / `pin:` accept: groups + per-side aliases. */
export const EFFECTOR_NAMES = [...Object.keys(EFFECTOR_GROUPS), ...EFFECTOR_SIDES];

/** Capability-specific contact vocabularies exposed to validators/editors. */
export const REACH_EFFECTOR_NAMES = EFFECTOR_NAMES.filter((name) => name !== "pelvis");
export const PIN_EFFECTOR_NAMES = [...EFFECTOR_NAMES];
export const GRIP_EFFECTOR_NAMES = ["hands", "hand_left", "hand_right"] as const;

/**
 * Contacts accepted by `ground-lock:`. Ground locking has historically
 * supported the symmetric hand/forearm/foot groups; per-side aliases let a
 * movement keep one support planted while the opposite limb moves freely.
 * `back` is an axial surface contact for supine floor work. Fizol adds `knees` / `shins` (and their
 * per-side forms) for kneeling and all-fours work. Registry data: `groundLock` in the rig.
 */
export const GROUND_LOCK_EFFECTOR_NAMES: readonly string[] = Object.keys(RIG.groundLock);

const GROUND_LOCK_EFFECTOR_SET = new Set<string>(GROUND_LOCK_EFFECTOR_NAMES);

/** True when an effector is implemented by the ground-lock solver. */
export function isGroundLockEffector(name: string): boolean {
  return GROUND_LOCK_EFFECTOR_SET.has(name);
}
const EFFECTOR_SIDE_SET = new Set<string>(EFFECTOR_SIDES);

/**
 * Resolve a reach/pin effector name into per-side effectors (`hands` →
 * both hands). Returns an empty array if the name is unknown (caller errors).
 */
export function expandEffector(name: string): string[] {
  const group = EFFECTOR_GROUPS[name];
  if (group) return [...group];
  if (EFFECTOR_SIDE_SET.has(name)) return [name];
  return [];
}

export interface ActionAxis {
  axis: Axis;
  /** +1 or -1 in the bone's local frame (before left/right mirroring). */
  sign: number;
}

/**
 * Semantic action → local rotation axis and sign (registry data). The unmirrored sign is the RIGHT
 * side's: with limbs resting along -Y and the body's right at -X, abduction is a -Z rotation; the
 * left side mirrors Y and Z. Dorsiflexion (toes toward the shin) is -X; `hinge` on the pelvis is +X
 * like spine flexion. Fizol adds scapular `elevate` / `depress` (Z) and `protract` / `retract` (Y).
 */
const ACTIONS: Record<string, ActionAxis> = RIG.actions;

/** Every semantic action name the DSL accepts (e.g. "flex", "abduct"). */
export const ACTION_NAMES = Object.keys(ACTIONS);

/** Map a semantic action to its rotation axis and sign, or null if unknown. */
export function actionAxis(action: string): ActionAxis | null {
  return ACTIONS[action] ?? null;
}

/**
 * Sagittal flexion direction differs by joint. Limb bones rest along -Y
 * (their child chain points DOWN), so flexing toward +Z (anatomically
 * forward: hip, shoulder, elbow, wrist, fingers) is a -X rotation. The AXIAL
 * chain (spine, chest, neck, head) points UP, so the same forward bend is +X.
 * The KNEE is the odd limb out: it flexes backward (heel toward the buttock),
 * +X. `extend` is the opposite of `flex`. Used by the resolver to sign
 * flex/extend per joint so a squat folds and a crunch curls forward instead
 * of inverting.
 */
const FLEXION_SIGN: Record<string, number> = RIG.flexionSign;

export function flexionSign(boneType: string): number {
  return FLEXION_SIGN[boneType] ?? FLEXION_SIGN.default ?? -1;
}

/** Reduce a bone id to its joint type (drops `_left` / `_right`). */
export function boneType(boneId: string): string {
  return boneId.replace(/_(left|right)$/, "");
}

/** True for left-side bones, which mirror the Y and Z axes. */
export function isLeft(boneId: string): boolean {
  return boneId.endsWith("_left");
}
