// Modified for Fizol (PowerSpot), 2026-12-05: props from the registry (`prop kb = kettlebell 16kg`), `carry:`, `release:`, `lockout:`.
// Modified for Fizol (PowerSpot), 2026-12-05: `balance:` step directive; `left/right knee|shin` ground-lock forms.
// Modified for Fizol (PowerSpot), 2026-12-05: header accepts `fizol` as well as `posecode`.
// Original: posecode-parser 0.6.0 (posecode-dev/posecode@953ab3e), Apache-2.0. See ../../FORK.md.
/**
 * Recursive-descent parser: tokenized lines → an Abstract Syntax Tree.
 *
 * The AST is intentionally "shallow": it captures what was written without
 * resolving joints, axes, or ROM. That resolution happens in `clamp.ts`,
 * keeping parsing and biomechanics cleanly separated.
 */

import { tokenize, TokenizeError, type Line, type Token } from "./tokenizer.js";

/** Document header keywords: Fizol's own and Posecode 0.4 for syntactic compatibility. */
const HEADER_KEYWORDS: ReadonlySet<string> = new Set(["fizol", "posecode"]);
import { FIZOL_VERSION, type ParseError } from "./types.js";
import { normalizeMode, MODES, BALANCE_MODES } from "./schema.js";
import { GROUND_LOCK_EFFECTOR_NAMES } from "./joints.js";
import {
  MOVEMENT_KINDS,
  AVATAR_NAMES,
  PROP_TYPES,
  RIG_NAMES,
  START_POSE_NAMES,
  isMovementKind,
  isAvatarName,
  isPropType,
  isRigName,
  isStartPoseName,
} from "./protocol.js";

const GROUND_LOCK_EFFECTORS = new Set<string>(GROUND_LOCK_EFFECTOR_NAMES);
const TOP_LEVEL_HEADS = new Set(["version", "rig", "avatar", "prop", "clip", "pose", "repeat", "step"]);

export interface AstJointTarget {
  joint: string;
  action: string;
  degrees: number | null;
  line: number;
}

export interface AstReach {
  effector: string;
  target: string;
  line: number;
}

export interface AstPin {
  effector: string;
  anchor: string;
  line: number;
}

/** Fizol: `carry: <hands> <prop> <hold>` — the prop is in these hands, held this way. */
export interface AstCarry {
  effector: string;
  prop: string;
  hold: string;
  line: number;
}

/** Fizol: a named instance of a registry prop, `prop kb = kettlebell 16kg`. */
export interface AstPropInstance {
  name: string;
  type: string;
  massKg: number | null;
  line: number;
}

/** Fizol 0.4: where a held weapon is — `aim: blade at up-right 0.7 tip up-back edge forward`. */
export interface AstAim {
  prop: string;
  /** The grip: from the shoulder of the holding arm, this way, this share of the arm's reach. */
  at?: { toward: string[]; reach: number };
  /** The way the weapon points from the hand. */
  tip?: string[];
  /** The way its edge (striking face) looks. */
  edge?: string[];
  line: number;
}

/** Fizol: a one-word step directive with its line (`release: kb`, `lockout: arm_right`). */
export interface AstName {
  name: string;
  line: number;
}

export interface AstStep {
  name: string;
  durationSec: number;
  easing: string;
  targets: AstJointTarget[];
  groundLock: string[];
  /** Source line of the active `ground-lock:` declaration. */
  groundLockLine?: number;
  reaches: AstReach[];
  pins: AstPin[];
  grips: AstPin[];
  /** Root facing (yaw about world Y, degrees) at the end of this phase. */
  turn?: number;
  /** Root ground position (world X/Z metres) at the end of this phase. */
  travel?: { x: number; z: number };
  cue?: string;
  /** Fizol: `balance: off|check|auto|dynamic`. */
  balance?: string;
  /** Fizol 0.3: `weight: <contacts>` — the centre of mass stands over these contacts. */
  weight?: string[];
  /** Fizol: props held at the end of this step (carried forward until released). */
  carries: AstCarry[];
  /** Fizol: props put down in this step. */
  releases: AstName[];
  /** Fizol: limbs held straight up in the world this step. */
  lockouts: AstName[];
  /** Fizol 0.4: held weapons placed and pointed this step. */
  aims: AstAim[];
  line: number;
}

export interface AstDoc {
  kind: string;
  name: string;
  rig: string;
  /** Optional hosted-character appearance, independent of the skeleton rig. */
  avatar?: string;
  startPose?: string;
  /** Sparse joint targets layered over the selected built-in start pose. */
  startPoseOverrides: AstJointTarget[];
  props: string[];
  /** Fizol: named instances of registry props. */
  propInstances: AstPropInstance[];
  /** Fizol: props already held in the start pose (`carry:` in the `pose start` block). */
  startCarries: AstCarry[];
  /** Fizol 0.4: weapons placed and pointed in the start pose (`aim:` in the `pose start` block). */
  startAims: AstAim[];
  /** Fizol: the language version the document declares (`version 0.2`); absent = the parser's own. */
  version?: string;
  /** Fizol: the start pose's floor contacts (`ground-lock:` in the `pose start` block); absent = the pose's own. */
  startGroundLock?: string[];
  /** Optional mocap clip name (`clip "<name>"`), resolved to an asset by hosts. */
  clip?: string;
  repeat: number;
  steps: AstStep[];
}

export interface ParseAstResult {
  ast: AstDoc | null;
  errors: ParseError[];
}

function word(tok: Token | undefined): string | null {
  return tok && tok.type === "word" ? tok.value : null;
}

export function parseToAst(source: string): ParseAstResult {
  const errors: ParseError[] = [];
  let lines: Line[];
  try {
    lines = tokenize(source);
  } catch (e) {
    if (e instanceof TokenizeError) {
      return { ast: null, errors: [{ line: e.line, message: e.message }] };
    }
    throw e;
  }

  if (lines.length === 0) {
    return { ast: null, errors: [{ line: 1, message: "empty document" }] };
  }

  // Header: `fizol <kind> "<name>"` (Fizol) or `posecode <kind> "<name>"` (Posecode 0.4 compatibility)
  const header = lines[0]!;
  const ht = header.tokens;
  if (
    header.indent !== 0 ||
    ht.length !== 3 ||
    !HEADER_KEYWORDS.has(word(ht[0]) ?? "") ||
    ht[1]?.type !== "word" ||
    ht[2]?.type !== "str"
  ) {
    return {
      ast: null,
      errors: [
        {
          line: header.line,
          message: 'document must start with a `fizol <kind> "<name>"` header (`posecode` is accepted too)',
        },
      ],
    };
  }

  if (!isMovementKind(ht[1].value)) {
    return {
      ast: null,
      errors: [{
        line: header.line,
        message: `unknown movement kind "${ht[1].value}"; expected one of ${MOVEMENT_KINDS.join(", ")}`,
      }],
    };
  }

  const doc: AstDoc = {
    kind: ht[1].value,
    name: ht[2].value,
    rig: "humanoid",
    startPoseOverrides: [],
    props: [],
    propInstances: [],
    startCarries: [],
    startAims: [],
    repeat: 1,
    steps: [],
  };

  let current: AstStep | null = null;
  let invalidBlockIndent: number | null = null;
  let topLevelIndent: number | null = null;
  let currentStepIndent: number | null = null;
  let currentChildIndent: number | null = null;
  let startPoseBlockIndent: number | null = null;
  let startPoseChildIndent: number | null = null;

  for (let i = 1; i < lines.length; i++) {
    const ln = lines[i]!;
    // A malformed scoped header already explains why its children cannot be
    // parsed. Ignore them so authors get one actionable diagnostic instead of
    // a cascade of misleading "outside of a step" errors.
    if (invalidBlockIndent !== null) {
      if (ln.indent > invalidBlockIndent) continue;
      invalidBlockIndent = null;
    }
    const head = word(ln.tokens[0]);
    const t = ln.tokens;

    // Indentation is syntax, not presentation. All document declarations share
    // one indentation level beneath the header, and all children of a step
    // share one deeper level. Without this gate an unindented joint silently
    // attached to the preceding step, while an indented `repeat` or `rig`
    // mutated the whole document from inside that step.
    if (head && TOP_LEVEL_HEADS.has(head)) {
      if (ln.indent <= header.indent) {
        errors.push({ line: ln.line, message: `top-level \`${head}\` must be indented beneath the posecode header` });
        current = null;
        currentStepIndent = null;
        currentChildIndent = null;
        startPoseBlockIndent = null;
        startPoseChildIndent = null;
        if (head === "step") invalidBlockIndent = ln.indent;
        continue;
      }
      if (topLevelIndent === null) topLevelIndent = ln.indent;
      if (ln.indent !== topLevelIndent) {
        errors.push({ line: ln.line, message: `top-level \`${head}\` must use the document indentation level (${topLevelIndent} spaces)` });
        current = null;
        currentStepIndent = null;
        currentChildIndent = null;
        startPoseBlockIndent = null;
        startPoseChildIndent = null;
        if (head === "step") invalidBlockIndent = ln.indent;
        continue;
      }
      // Any recognized document directive closes the preceding scoped start-
      // pose block. A `pose ...:` case below opens a fresh block explicitly.
      startPoseBlockIndent = null;
      startPoseChildIndent = null;
      if (head !== "step") {
        current = null;
        currentStepIndent = null;
        currentChildIndent = null;
      }
    } else {
      if (current && currentStepIndent !== null) {
        if (ln.indent <= currentStepIndent) {
          errors.push({ line: ln.line, message: "step children must be indented beneath their `step` header" });
          continue;
        }
        if (currentChildIndent === null) currentChildIndent = ln.indent;
        if (ln.indent !== currentChildIndent) {
          errors.push({ line: ln.line, message: `step children must use one indentation level (${currentChildIndent} spaces)` });
          continue;
        }
      } else if (startPoseBlockIndent !== null) {
        if (ln.indent <= startPoseBlockIndent) {
          errors.push({ line: ln.line, message: "start-pose overrides must be indented beneath their `pose start` header" });
          continue;
        }
        if (startPoseChildIndent === null) startPoseChildIndent = ln.indent;
        if (ln.indent !== startPoseChildIndent) {
          errors.push({ line: ln.line, message: `start-pose overrides must use one indentation level (${startPoseChildIndent} spaces)` });
          continue;
        }
      } else {
        const err = parseStepChild(ln, null);
        if (err) errors.push(err);
        continue;
      }
    }

    switch (head) {
      case "version": {
        // Fizol: the language version the document is written for, `version <major>.<minor>`.
        const err = parseVersion(ln, doc);
        if (err) errors.push(err);
        break;
      }
      case "rig": {
        const r = word(t[1]);
        if (t.length !== 2 || !r) {
          errors.push({ line: ln.line, message: "expected `rig humanoid`" });
        } else if (!isRigName(r)) {
          errors.push({
            line: ln.line,
            message: `unknown rig "${r}"; expected one of ${RIG_NAMES.join(", ")}`,
          });
        }
        else doc.rig = r;
        break;
      }
      case "avatar": {
        const avatar = word(t[1]);
        if (t.length !== 2 || !avatar) {
          errors.push({ line: ln.line, message: "expected `avatar <name>`" });
        } else if (!isAvatarName(avatar)) {
          errors.push({
            line: ln.line,
            message: `unknown avatar "${avatar}"; expected one of ${AVATAR_NAMES.join(", ")}`,
          });
        } else {
          doc.avatar = avatar;
        }
        break;
      }
      case "prop": {
        // Fizol: `prop <name> = <type> [<mass> kg]` — a named instance of a registry prop.
        if (t[2]?.type === "eq") {
          const err = parsePropInstance(ln, doc);
          if (err) errors.push(err);
          break;
        }
        // `prop <type>`: a built-in scene object, repeatable.
        const p = word(t[1]);
        if (t.length !== 2 || !p) {
          errors.push({ line: ln.line, message: "expected `prop <type>`" });
        } else if (!isPropType(p)) {
          errors.push({
            line: ln.line,
            message: `unknown prop "${p}"; expected one of ${PROP_TYPES.join(", ")}`,
          });
        }
        else doc.props.push(p);
        break;
      }
      case "clip": {
        // `clip "<name>"`: an optional mocap clip the renderer may play
        // (retargeted) instead of / blended with the procedural phases.
        if (t.length === 2 && t[1]?.type === "str") doc.clip = t[1].value;
        else errors.push({ line: ln.line, message: 'expected `clip "<name>"`' });
        break;
      }
      case "pose": {
        // `pose start = <name>` keeps the compact legacy form. A trailing
        // colon opens a scoped list of sparse joint overrides:
        // `pose start = standing:` followed by `<joint>: <action> <degrees>`.
        const name = word(t[3]);
        const block = t.length === 5 && t[4]?.type === "colon";
        if ((t.length === 4 || block) && word(t[1]) === "start" && t[2]?.type === "eq" && name) {
          if (!isStartPoseName(name)) {
            errors.push({
              line: ln.line,
              message: `unknown start pose "${name}"; expected one of ${START_POSE_NAMES.join(", ")}`,
            });
            if (block) invalidBlockIndent = ln.indent;
            break;
          }
          if (doc.startPose !== undefined) {
            errors.push({
              line: ln.line,
              message: "duplicate `pose start` declaration; a document may define exactly one start pose",
            });
            if (block) invalidBlockIndent = ln.indent;
            break;
          }
          doc.startPose = name;
          if (block) {
            startPoseBlockIndent = ln.indent;
            startPoseChildIndent = null;
          }
        } else {
          errors.push({ line: ln.line, message: "expected `pose start = <name>` or `pose start = <name>:`" });
          if (t.at(-1)?.type === "colon") invalidBlockIndent = ln.indent;
        }
        break;
      }
      case "repeat": {
        const count = t[1]?.type === "num" ? Number(t[1].value) : NaN;
        if (t.length === 2 && Number.isInteger(count) && count >= 1) doc.repeat = count;
        else errors.push({ line: ln.line, message: "repeat requires a positive integer count" });
        break;
      }
      case "step": {
        const name = t[1];
        const dur = t[2];
        const easingTok = word(t[3]);
        const resolved = easingTok
          ? normalizeMode(easingTok)
          : { mode: null, legacy: false };
        const colon = t[4];
        if (
          name?.type !== "str" ||
          dur?.type !== "dur" ||
          !easingTok ||
          resolved.mode === null ||
          colon?.type !== "colon" ||
          t.length !== 5
        ) {
          errors.push({
            line: ln.line,
            message:
              resolved.mode === null && easingTok
                ? `unknown timing mode "${easingTok}"; expected one of ${MODES.join(", ")}`
                : 'expected `step "<name>" <duration> <mode>:`',
          });
          current = null;
          currentStepIndent = null;
          currentChildIndent = null;
          invalidBlockIndent = ln.indent;
          break;
        }
        current = {
          name: name.value,
          durationSec: parseDuration(dur.value),
          easing: resolved.mode,
          targets: [],
          groundLock: [],
          reaches: [],
          pins: [],
          grips: [],
          carries: [],
          releases: [],
          lockouts: [],
          aims: [],
          line: ln.line,
        };
        doc.steps.push(current);
        currentStepIndent = ln.indent;
        currentChildIndent = null;
        break;
      }
      default: {
        // A scoped start-pose override is deliberately limited to joint
        // targets, so it cannot be mistaken for motion or a phase constraint.
        const err = startPoseBlockIndent !== null
          ? parseStartPoseOverride(ln, doc)
          : parseStepChild(ln, current);
        if (err) errors.push(err);
      }
    }
  }

  return { ast: doc, errors };
}

/**
 * `version <major>.<minor>`: the Fizol version a document is written for (spec/FIZOL.md §0). A parser
 * reads documents of its own major version up to its own minor; a newer or another major is refused
 * by name instead of failing on whatever syntax it does not know yet.
 */
function parseVersion(ln: Line, doc: AstDoc): ParseError | null {
  const t = ln.tokens;
  const value = t.length === 2 && t[1]?.type === "num" ? t[1].value : "";
  const m = /^(\d+)\.(\d+)$/.exec(value);
  if (!m) return { line: ln.line, message: "expected `version <major>.<minor>`, e.g. `version 0.2`" };
  if (doc.version !== undefined) return { line: ln.line, message: "`version` is declared twice" };
  const [major, minor] = [Number(m[1]), Number(m[2])];
  const [ownMajor, ownMinor] = FIZOL_VERSION.split(".").map(Number) as [number, number];
  if (major !== ownMajor || minor > ownMinor) {
    return {
      line: ln.line,
      message: `the document is written for Fizol ${value}; this parser reads Fizol ${ownMajor}.0–${ownMajor}.${ownMinor} (${FIZOL_VERSION})`,
    };
  }
  doc.version = value;
  return null;
}

/** `ground-lock: <effectors>`: in a step, and (Fizol) in the start pose for its own contacts. */
function parseGroundLock(ln: Line): { effectors?: string[]; error?: ParseError } {
  const t = ln.tokens;
  if (t[1]?.type !== "colon") {
    return { error: { line: ln.line, message: "expected `ground-lock: <contacts>`" } };
  }
  if (t.slice(2).some((tok) => tok.type !== "word" && tok.type !== "comma")) {
    return { error: { line: ln.line, message: "expected `ground-lock: <effectors>`" } };
  }
  const words = t.slice(2).filter((tok) => tok.type === "word").map((tok) => tok.value);
  const effectors: string[] = [];
  for (let i = 0; i < words.length; i++) {
    const value = words[i]!;
    if (value === "and") continue;
    const next = words[i + 1];
    if (value === "left" || value === "right") {
      const base = next === "hand" ? "hand" : next === "foot" ? "foot" :
        next === "forearm" || next === "elbow" ? "elbow" :
        next === "knee" ? "knee" : next === "shin" ? "shin" : null;
      if (base) {
        effectors.push(`${base}_${value}`);
        i++;
        continue;
      }
      return { error: { line: ln.line, message: `unknown ground-lock effector: "${value}${next ? ` ${next}` : ""}"` } };
    }
    if (!GROUND_LOCK_EFFECTORS.has(value)) {
      return { error: { line: ln.line, message: `unknown ground-lock effector: "${value}"` } };
    }
    effectors.push(value);
  }
  if (effectors.length === 0) {
    return { error: { line: ln.line, message: "`ground-lock` requires at least one contact" } };
  }
  return { effectors };
}

function parseStartPoseOverride(ln: Line, doc: AstDoc): ParseError | null {
  // Fizol: what the hands hold at the start is state, not motion, so it may sit in the start pose.
  // Fizol: so are the start pose's contacts (a fighting stance stands on the ball of the rear foot).
  if (word(ln.tokens[0]) === "ground-lock") {
    const parsed = parseGroundLock(ln);
    if (parsed.error) return parsed.error;
    doc.startGroundLock = parsed.effectors!;
    return null;
  }
  if (word(ln.tokens[0]) === "carry") {
    const parsed = parseCarry(ln);
    if (parsed.error) return parsed.error;
    doc.startCarries.push(parsed.carry!);
    return null;
  }
  if (word(ln.tokens[0]) === "aim") {
    const parsed = parseAim(ln);
    if (parsed.error) return parsed.error;
    doc.startAims.push(parsed.aim!);
    return null;
  }
  const parsed = parseJointTarget(ln);
  if (parsed.error) return parsed.error;
  doc.startPoseOverrides.push(parsed.target!);
  return null;
}

/** `prop <name> = <type> [<mass> kg]`; the mass may be written `16kg` or `16 kg`. */
function parsePropInstance(ln: Line, doc: AstDoc): ParseError | null {
  const t = ln.tokens;
  const name = word(t[1]);
  const type = word(t[3]);
  const hasMass = t.length === 6 && t[4]?.type === "num" && word(t[5]) === "kg";
  if (!name || !type || (t.length !== 4 && !hasMass)) {
    return { line: ln.line, message: "expected `prop <name> = <type>` or `prop <name> = <type> <mass>kg`" };
  }
  doc.propInstances.push({ name, type, massKg: hasMass ? Number(t[4]!.value) : null, line: ln.line });
  return null;
}

/** `carry: <hands> <prop> <hold>`, e.g. `carry: hand_right kb rack`. */
function parseCarry(ln: Line): { carry: AstCarry | null; error: ParseError | null } {
  const t = ln.tokens;
  const [effector, prop, hold] = [word(t[2]), word(t[3]), word(t[4])];
  if (t.length !== 5 || t[1]?.type !== "colon" || !effector || !prop || !hold) {
    return { carry: null, error: { line: ln.line, message: "expected `carry: <hands> <prop> <hold>`, e.g. `carry: hand_right kb rack`" } };
  }
  return { carry: { effector, prop, hold, line: ln.line }, error: null };
}

/** Fizol 0.4: the words a way is written in, in the figure's stance (its facing, not its trunk's turn). */
export const AIM_WORDS = ["up", "down", "forward", "back", "left", "right"] as const;
const OPPOSITE: Record<string, string> = { up: "down", down: "up", forward: "back", back: "forward", left: "right", right: "left" };

/** `up-right` → ["up", "right"]; null with a reason when it is not a way. */
function parseWay(value: string | null): { way: string[] | null; error: string | null } {
  if (!value) return { way: null, error: "expected a way, e.g. `up-right`" };
  const parts = value.split("-");
  for (const part of parts) {
    if (!(AIM_WORDS as readonly string[]).includes(part)) {
      return { way: null, error: `"${value}" is not a way: join ${AIM_WORDS.join(", ")} with "-", e.g. \`down-left\`` };
    }
  }
  if (new Set(parts).size !== parts.length || parts.some((p) => parts.includes(OPPOSITE[p] ?? ""))) {
    return { way: null, error: `"${value}" names a way twice or two opposite ways` };
  }
  return { way: parts, error: null };
}

const AIM_USAGE = "expected `aim: <prop> [at <way> <reach 0–1>] [tip <way>] [edge <way>]`, e.g. `aim: blade at up-right 0.7 tip up-back`";

function parseAim(ln: Line): { aim: AstAim | null; error: ParseError | null } {
  const t = ln.tokens;
  const prop = word(t[2]);
  if (t[1]?.type !== "colon" || !prop) return { aim: null, error: { line: ln.line, message: AIM_USAGE } };
  const aim: AstAim = { prop, line: ln.line };
  let i = 3;
  while (i < t.length) {
    const clause = word(t[i]);
    if (clause === "at") {
      const { way, error } = parseWay(word(t[i + 1]));
      if (error) return { aim: null, error: { line: ln.line, message: error } };
      const num = t[i + 2];
      const reach = num?.type === "num" ? parseFloat(num.value) : NaN;
      if (!(reach > 0 && reach <= 1)) {
        return { aim: null, error: { line: ln.line, message: "`at <way> <reach>`: the reach is a share of the arm's length, above 0 and at most 1" } };
      }
      aim.at = { toward: way!, reach };
      i += 3;
    } else if (clause === "tip" || clause === "edge") {
      const { way, error } = parseWay(word(t[i + 1]));
      if (error) return { aim: null, error: { line: ln.line, message: error } };
      aim[clause] = way!;
      i += 2;
    } else {
      return { aim: null, error: { line: ln.line, message: AIM_USAGE } };
    }
  }
  if (!aim.at && !aim.tip && !aim.edge) return { aim: null, error: { line: ln.line, message: AIM_USAGE } };
  return { aim, error: null };
}

function parseDuration(value: string): number {
  return parseFloat(value.replace(/s$/, ""));
}

function parseStepChild(ln: Line, current: AstStep | null): ParseError | null {
  const t = ln.tokens;
  const head = word(t[0]);

  if (head === "cue") {
    if (!current) return { line: ln.line, message: "`cue` outside of a step" };
    if (t.length !== 2 || t[1]?.type !== "str") {
      return { line: ln.line, message: "`cue` requires exactly one quoted string" };
    }
    current.cue = t[1].value;
    return null;
  }

  if (head === "ground-lock") {
    if (!current) return { line: ln.line, message: "`ground-lock` outside of a step" };
    const parsed = parseGroundLock(ln);
    if (parsed.error) return parsed.error;
    current.groundLock = parsed.effectors!;
    current.groundLockLine = ln.line;
    return null;
  }

  if (head === "reach") {
    // `reach: <effector> <target>`: drive an effector to a world target via IK.
    if (!current) return { line: ln.line, message: "`reach` outside of a step" };
    const effector = t[2]?.type === "word" ? t[2].value : null;
    const target = t[3]?.type === "word" ? t[3].value : null;
    if (t.length !== 4 || t[1]?.type !== "colon" || !effector || !target) {
      return { line: ln.line, message: "expected `reach: <effector> <target>`" };
    }
    current.reaches.push({ effector, target, line: ln.line });
    return null;
  }

  if (head === "pin") {
    // `pin: <effector> <anchor>`: translate the body so the effector sits there.
    if (!current) return { line: ln.line, message: "`pin` outside of a step" };
    const effector = t[2]?.type === "word" ? t[2].value : null;
    const anchor = t[3]?.type === "word" ? t[3].value : null;
    if (t.length !== 4 || t[1]?.type !== "colon" || !effector || !anchor) {
      return { line: ln.line, message: "expected `pin: <effector> <anchor>`" };
    }
    current.pins.push({ effector, anchor, line: ln.line });
    return null;
  }

  if (head === "grip") {
    // `grip: <effector> <anchor>`: hold a bar/rail — arm IK to a two-point
    // anchor + finger wrap. Parsed exactly like `pin`; the side-anchor rewrite
    // happens in resolution.
    if (!current) return { line: ln.line, message: "`grip` outside of a step" };
    const effector = t[2]?.type === "word" ? t[2].value : null;
    const anchor = t[3]?.type === "word" ? t[3].value : null;
    if (t.length !== 4 || t[1]?.type !== "colon" || !effector || !anchor) {
      return { line: ln.line, message: "expected `grip: <effector> <anchor>`" };
    }
    current.grips.push({ effector, anchor, line: ln.line });
    return null;
  }

  if (head === "weight") {
    // Fizol 0.3: `weight: foot_left` — the solver moves the legs (not the planted feet) until the
    // centre of mass stands over these contacts: the weight goes onto the lead leg before a kick.
    if (!current) return { line: ln.line, message: "`weight` outside of a step" };
    const parsed = parseGroundLock(ln);
    if (parsed.error) return { line: ln.line, message: parsed.error.message.replaceAll("ground-lock", "weight") };
    current.weight = parsed.effectors!;
    return null;
  }

  if (head === "balance") {
    // Fizol: `balance: off|check|auto|dynamic` — how the solver treats this phase's balance.
    if (!current) return { line: ln.line, message: "`balance` outside of a step" };
    const mode = word(t[2]);
    if (t.length !== 3 || t[1]?.type !== "colon" || !mode) {
      return { line: ln.line, message: `expected \`balance: ${BALANCE_MODES.join("|")}\`` };
    }
    if (!(BALANCE_MODES as readonly string[]).includes(mode)) {
      return {
        line: ln.line,
        message: `unknown balance mode "${mode}"; expected one of ${BALANCE_MODES.join(", ")}`,
      };
    }
    current.balance = mode;
    return null;
  }

  if (head === "carry") {
    // Fizol: the prop is in these hands at the end of the step, held this way; carried forward.
    if (!current) return { line: ln.line, message: "`carry` outside of a step" };
    const parsed = parseCarry(ln);
    if (parsed.error) return parsed.error;
    current.carries.push(parsed.carry!);
    return null;
  }

  if (head === "aim") {
    // Fizol 0.4: a held weapon placed and pointed; the solver turns the arm that holds it.
    if (!current) return { line: ln.line, message: "`aim` outside of a step" };
    const parsed = parseAim(ln);
    if (parsed.error) return parsed.error;
    current.aims.push(parsed.aim!);
    return null;
  }

  if (head === "release" || head === "lockout") {
    // Fizol: `release: <prop>` puts the prop down where it is; `lockout: <limb>` holds the limb
    // straight up in the world (the solver sets its joints).
    if (!current) return { line: ln.line, message: `\`${head}\` outside of a step` };
    const name = word(t[2]);
    if (t.length !== 3 || t[1]?.type !== "colon" || !name) {
      return { line: ln.line, message: head === "release" ? "expected `release: <prop>`" : "expected `lockout: <limb>`, e.g. `lockout: arm_right`" };
    }
    (head === "release" ? current.releases : current.lockouts).push({ name, line: ln.line });
    return null;
  }

  if (head === "turn") {
    // `turn: <degrees>`: the figure's facing (root yaw about world Y) at the
    // end of this phase. Absolute, accumulated forward like a joint target.
    if (!current) return { line: ln.line, message: "`turn` outside of a step" };
    if (t.length !== 3 || t[1]?.type !== "colon" || t[2]?.type !== "num") {
      return { line: ln.line, message: "expected `turn: <degrees>`" };
    }
    current.turn = Number(t[2].value);
    return null;
  }

  if (head === "travel") {
    // `travel: <x> <z>`: the figure's ground position (world X/Z metres) at the
    // end of this phase. Absolute offset from the load spot, accumulated forward.
    if (!current) return { line: ln.line, message: "`travel` outside of a step" };
    if (
      t.length !== 4 ||
      t[1]?.type !== "colon" ||
      t[2]?.type !== "num" ||
      t[3]?.type !== "num"
    ) {
      return { line: ln.line, message: "expected `travel: <x> <z>`" };
    }
    current.travel = { x: Number(t[2].value), z: Number(t[3].value) };
    return null;
  }

  // Joint target: `<joint>: <action> <degrees>` or `<joint>: hold neutral`.
  if (!current) {
    return { line: ln.line, message: "joint target outside of a step" };
  }
  const parsed = parseJointTarget(ln);
  if (parsed.error) return parsed.error;
  current.targets.push(parsed.target!);
  return null;
}

function parseJointTarget(
  ln: Line,
): { target: AstJointTarget | null; error: ParseError | null } {
  const t = ln.tokens;
  const head = word(t[0]);
  if (head === null || t[1]?.type !== "colon" || t[2]?.type !== "word") {
    return {
      target: null,
      error: { line: ln.line, message: "expected `<joint>: <action> <degrees>`" },
    };
  }
  const action = t[2].value;
  if (action === "hold") {
    if (t.length !== 4 || word(t[3]) !== "neutral") {
      return {
        target: null,
        error: {
          line: ln.line,
          message: "expected `<joint>: hold neutral` (no trailing angle)",
        },
      };
    }
    return {
      target: { joint: head, action, degrees: null, line: ln.line },
      error: null,
    };
  }
  const degTok = t[3];
  if (t.length !== 4 || degTok?.type !== "num") {
    return {
      target: null,
      error: { line: ln.line, message: "expected `<joint>: <action> <degrees>`" },
    };
  }
  return {
    target: {
      joint: head,
      action,
      degrees: Number(degTok.value),
      line: ln.line,
    },
    error: null,
  };
}
