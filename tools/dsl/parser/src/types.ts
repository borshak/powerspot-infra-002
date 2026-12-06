// Modified for Fizol (PowerSpot), 2026-12-05: Fizol 0.2 — prop instances, carries, releases, lockouts in the IR.
// Modified for Fizol (PowerSpot), 2026-12-05: `balance` on phases; rigId, startPoseBase, startContacts in the IR.
// Modified for Fizol (PowerSpot), 2026-12-05: IR type renamed to `FizolIR`; Fizol version added.
// Modified for Fizol (PowerSpot), 2026-12-05: the IR carries the Fizol version; its contract is ../../schema/ir.schema.json.
// Original: posecode-parser 0.6.0 (posecode-dev/posecode@953ab3e), Apache-2.0. See ../../FORK.md.
/**
 * Shared types for the Posecode protocol.
 *
 * The parser turns `.posecode` source into a `FizolIR`: a renderer-agnostic
 * intermediate representation. Angles in the IR are in DEGREES (human-readable);
 * the renderer converts to radians. Joint rotations follow the coordinate
 * convention documented in `joints.ts` and `spec/SPEC.md`.
 */

/** Version of the parsed Posecode language/IR contract. */
export const POSECODE_VERSION = "0.4";

/**
 * Version of the Fizol language and of its IR (`FizolIR.version`). Fizol 0.1 is a syntactic superset of
 * Posecode 0.4 (ADR-0009 D2). The IR contract is `tools/dsl/schema/ir.schema.json`; its version pattern
 * follows the minor part of this constant.
 */
export const FIZOL_VERSION = "0.4.0";

export type Axis = "x" | "y" | "z";

export type TimingMode = "flow" | "settle" | "drive" | "snap" | "linear";
/** @deprecated use TimingMode. Kept as an alias for one release. */
export type Easing = TimingMode;

/** Euler rotation in degrees, local to a bone's rest orientation. */
export interface EulerDeg {
  x: number;
  y: number;
  z: number;
}

/** A resolved target rotation for a single bone within a phase. */
export interface JointTarget {
  boneId: string;
  euler: EulerDeg;
  /**
   * Euler channels explicitly authored by this target. Renderers merge only
   * these channels into the carried pose; omitted channels retain their prior
   * value. Absent on legacy/manually-built IR, where all channels are applied.
   */
  axes?: Axis[];
}

/**
 * A reach-to-target goal for a phase: drive an effector to a world point solved
 * by inverse kinematics. `target` is a body landmark bone id (e.g. `ankle_left`),
 * the keyword `floor`, or a prop anchor name (e.g. `bar`).
 */
export interface ReachTarget {
  effector: string;
  target: string;
}

/**
 * A contact pin: translate the whole figure so `effector` sits on a fixed
 * world `anchor` (a declared prop anchor or `floor`). Unlike a reach (which
 * moves the limb to a target) a pin moves the BODY, so a body landmark cannot
 * serve as its anchor: that landmark would move with the same root. Pins let the
 * figure hang from a bar, rise onto a box, or keep one floor support fixed.
 */
export interface PinTarget {
  effector: string;
  anchor: string;
}

/**
 * A grip contact: a hand holds a bar/rail. Unlike a pin (which only translates
 * the body to an anchor), a grip also bends the arm via IK so each hand lands on
 * its own two-point anchor (`bar_left`/`bar_right`) and wraps the fingers around
 * the bar. Powers pull-up, dead-hang, hanging knee raise.
 */
export interface GripTarget {
  effector: string;
  anchor: string;
}

/** Fizol: a prop held in one or both hands, the way named by the prop's registry (`rack`, `hang`). */
export interface Carry {
  /** The prop instance (`kb`). */
  prop: string;
  /** Per-side hand effectors, e.g. ["hand_right"]. */
  hands: string[];
  hold: string;
}

/** Fizol: a named instance of a registry prop (`prop kb = kettlebell 16kg`). */
export interface PropInstance {
  name: string;
  /** Registry id, e.g. `kettlebell@1`. */
  prop: string;
  massKg: number;
}

/** One concurrent phase of a movement (e.g. "Lower" in a push-up). */
export interface Phase {
  name: string;
  durationSec: number;
  easing: Easing;
  targets: JointTarget[];
  /** Grouped, per-side, or axial floor contacts held this phase, e.g. ["foot_right"] or ["back"]. */
  groundLock: string[];
  /** Reach-IK goals active during this phase. */
  reaches: ReachTarget[];
  /** Contact pins active during this phase (translate the body to the anchor). */
  pins: PinTarget[];
  /** Grip contacts active this phase (arm IK to a two-point bar anchor + finger wrap). */
  grips: GripTarget[];
  /**
   * Root facing (yaw about world Y, degrees) at the end of this phase, an
   * absolute target carried forward across phases. Powers turns / pirouettes.
   */
  turnDeg?: number;
  /**
   * Root ground position (world X/Z metres, offset from the load spot) at the
   * end of this phase, absolute, carried forward. Powers travel / locomotion.
   */
  travel?: { x: number; z: number };
  /** Display-only coaching text; never changes validation or motion solving. */
  cue?: string;
  /** Fizol: balance handling for this phase (ADR-0009 D4); omitted = `check`. */
  balance?: BalanceMode;
  /** Fizol 0.3: the contacts the centre of mass stands over at the end of this phase (`weight:`). */
  weightOver?: string[];
  /** Fizol: props taken or re-gripped this phase; the others keep their state. */
  carries?: Carry[];
  /** Fizol: props put down this phase: they stay where they are. */
  releases?: string[];
  /** Fizol: per-side limbs held straight up in the world (`arm_right`). */
  lockouts?: string[];
  /** Fizol 0.4: held weapons placed and pointed at the end of this phase; kept until aimed again. */
  aims?: Aim[];
}

/** Fizol 0.4: a held weapon's grip place and pointing, as ways in the figure's stance. */
export interface Aim {
  prop: string;
  at?: { toward: string[]; reach: number };
  tip?: string[];
  edge?: string[];
}

/** Fizol: `off` skips the check, `check` fails on a falling pose, `auto` lets the solver correct it, `dynamic` adds the ZMP check. */
export type BalanceMode = "off" | "check" | "auto" | "dynamic";

/** The full validated, ROM-clamped movement. */
export interface FizolIR {
  version: string;
  /** Movement kind keyword: exercise | stretch | posture. */
  kind: string;
  name: string;
  rig: string;
  /** Fizol: the registry id the rig name resolves to, e.g. `humanoid@1`. */
  rigId?: string;
  /** Optional character appearance, independent of the skeleton topology. */
  avatar?: string;
  startPose?: string;
  /** Fizol: the start pose's own joint channels from the rig's pose library, resolved like phase targets. */
  startPoseBase?: JointTarget[];
  /** Fizol: the start pose's floor contacts (ground-lock names): its own `ground-lock`, else the rig pose library's. */
  startContacts?: string[];
  /** Sparse, ROM-clamped joint channels layered over the built-in start pose. */
  startPoseOverrides?: JointTarget[];
  /** Scene props declared with `prop <type>`, e.g. ["chair", "bar"]. */
  props: string[];
  /** Fizol: named instances of registry props. */
  propInstances?: PropInstance[];
  /** Fizol: props already held in the start pose. Declared props not listed here start on the floor. */
  startCarries?: Carry[];
  /** Fizol 0.4: weapons placed and pointed in the start pose. */
  startAims?: Aim[];
  /**
   * Optional mocap clip name declared with `clip "<name>"`. A renderer MAY
   * play a retargeted animation clip of this name (resolved by the host to an
   * asset URL) instead of, or blended with, the procedural phase keyframes.
   * Renderers without a matching clip ignore it: phases always fully describe
   * the movement, so the procedural path remains the source of truth.
   */
  clip?: string;
  repeat: number;
  phases: Phase[];
}

/** Emitted when a requested angle was outside the safe Range of Motion. */
export interface Warning {
  /** Source line of the offending joint target (1-based), for editor diagnostics. */
  line: number;
  phase: string;
  joint: string;
  action: string;
  requested: number;
  clamped: number;
  limit: { min: number; max: number };
}

/** A structured parse/validation error. Never thrown silently. */
export interface ParseError {
  line: number;
  message: string;
}

/** Result of `parse()`. `ir` is null only when there are fatal errors. */
export interface ParseResult {
  ir: FizolIR | null;
  warnings: Warning[];
  errors: ParseError[];
}
