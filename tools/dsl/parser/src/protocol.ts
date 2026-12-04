// Modified for Fizol (PowerSpot), 2026-12-05: rig names and start poses read from the rig registry.
// Original: posecode-parser 0.6.0 (posecode-dev/posecode@953ab3e), Apache-2.0. See ../../FORK.md.
/** Closed vocabulary for document-level declarations. Rig names and start poses come from the rig registry. */

import { RIG } from "./rig.js";

export const MOVEMENT_KINDS = ["exercise", "stretch", "posture"] as const;
export type MovementKind = (typeof MOVEMENT_KINDS)[number];

/** Rig names a document may declare: the registry id's aliases (`humanoid` → `humanoid@1`). */
export const RIG_NAMES: readonly string[] = RIG.aliases;
export type RigName = string;

/** The registry id a declared rig name resolves to. */
export function rigIdFor(name: string): string | null {
  return RIG.aliases.includes(name) || name === RIG.id ? RIG.id : null;
}

/** Hosted-character choices are appearance, not skeleton topology. */
export const AVATAR_NAMES = ["avatar1", "avatar2", "avatar3"] as const;
export type AvatarName = (typeof AVATAR_NAMES)[number];

/** Start poses from the rig's pose library (Posecode's seven plus Fizol's `kneeling` and `all-fours`). */
export const START_POSE_NAMES: readonly string[] = Object.keys(RIG.poses);
export type StartPoseName = string;

export const PROP_TYPES = ["chair", "wall", "bar", "box", "dip-bars"] as const;
export type PropType = (typeof PROP_TYPES)[number];

/** World-anchor names supplied by each built-in prop. Sided grip aliases are included. */
export const PROP_ANCHORS: Readonly<Record<PropType, readonly string[]>> = {
  chair: ["seat"],
  wall: ["wall"],
  bar: ["bar", "bar_left", "bar_right"],
  box: ["box"],
  "dip-bars": ["bars", "bars_left", "bars_right"],
};

export function isMovementKind(value: string): value is MovementKind {
  return (MOVEMENT_KINDS as readonly string[]).includes(value);
}

export function isRigName(value: string): value is RigName {
  return (RIG_NAMES as readonly string[]).includes(value);
}

export function isAvatarName(value: string): value is AvatarName {
  return (AVATAR_NAMES as readonly string[]).includes(value);
}

export function isStartPoseName(value: string): value is StartPoseName {
  return (START_POSE_NAMES as readonly string[]).includes(value);
}

export function isPropType(value: string): value is PropType {
  return (PROP_TYPES as readonly string[]).includes(value);
}

/** The prop type that owns an anchor, or null when the word is not a prop anchor. */
export function propForAnchor(anchor: string): PropType | null {
  for (const type of PROP_TYPES) {
    if (PROP_ANCHORS[type].includes(anchor)) return type;
  }
  return null;
}

/** All anchor names made available by the props declared in one document. */
export function anchorsForProps(props: readonly string[]): Set<string> {
  const anchors = new Set<string>();
  for (const value of props) {
    if (!isPropType(value)) continue;
    for (const anchor of PROP_ANCHORS[value]) anchors.add(anchor);
  }
  return anchors;
}
