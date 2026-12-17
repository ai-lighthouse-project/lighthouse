// A turn's steps as Chat lays them out: the messages it shows whole, and what folds between them -- what the turn keeps
// of its messages (lighthouse/agents/model/message_types.py's `kept`). Every persistent message the agent gave (its
// `message_type`, knowledge's parts.py: persistent_message -- what the user needs even if they didn't care how it did
// its work; a chat_say call's, or a marker's of old) is shown whole where it came, while its turn is, and so is its last
// message where that gave no type: its reply, which is persistent -- and so is every other message that gave no type and
// that an answer of its ended with (`ends_turn`, @lighthouse/turns' heads.ts: its reply then, before a message not the
// user's started it working again in the same turn -- another agent's, a notice, a watch's news). Its progress updates,
// any other message that gave no type (an agent that wrote it plain, or one started before chat_say), thoughts and
// commands fold between them; a turn
// whose last message is a progress update (a chat_say call with no reply after it) folds that too. Only the turn's end
// keeps its latest few steps shown outside the + -- those before its last message shown whole, or those after it (still
// at work, or a progress update last); the steps before any earlier message shown whole all fold, behind a + of their
// own drawn where they came, before that message (Turn.tsx): "+X other messages, m1, +Y other messages, m2, ...". A
// turn folded (by itself, a click, "Collapse all") is folded whole, these with it.
import { PERSISTENT_MESSAGE } from "@lighthouse/ui/message-types";
import type { Step } from "./TurnFiles";

/** The steps a turn keeps shown at its end, outside its +. */
export const LATEST_SHOWN = 2;

/** One message shown whole (`main`), after the steps since the one before it (`minor`: folded behind a + but the
 * latest `shown`); `main` null: a turn with no message shown whole, its steps all folded so. */
export interface Run {
  minor: Step[];
  main: Step | null;
  /** of `minor`, the latest kept shown outside the turn's +: LATEST_SHOWN at the turn's end (nothing after it), else
   * none -- all of them behind this run's +, drawn before its message */
  shown: number;
}

/** A turn's steps laid out: its runs, the steps after the last message shown whole (`after`: the turn's end, its
 * latest LATEST_SHOWN shown outside its +), and whether it gave any persistent message (`kept`) -- else what shows whole
 * is its last message alone, or nothing. */
export interface Laid {
  runs: Run[];
  after: Step[];
  kept: boolean;
}

const isText = (x: Step): boolean => "r" in x && x.r.kind === "text";
/** The type a message gave itself; null: none. */
const typeOf = (x: Step): string | null => ("r" in x ? x.r.message_type || null : null);
/** Whether an answer of the agent's ended with a message: its reply, then (heads.ts's `ends_turn`). */
const endsTurn = (x: Step): boolean => "r" in x && x.r.ends_turn === true;

export function laid(steps: Step[]): Laid {
  const texts = steps.flatMap((x, k) => (isText(x) ? [k] : []));
  const last = texts.length ? texts[texts.length - 1] : -1;
  const mains = texts.filter(
    (k) => typeOf(steps[k]) === PERSISTENT_MESSAGE || (typeOf(steps[k]) === null && (k === last || endsTurn(steps[k]))),
  );
  const kept = mains.some((k) => typeOf(steps[k]) === PERSISTENT_MESSAGE);
  if (!mains.length)
    return { runs: steps.length ? [{ minor: steps, main: null, shown: LATEST_SHOWN }] : [], after: [], kept };
  const runs: Run[] = [];
  let from = 0;
  for (const m of mains) {
    runs.push({ minor: steps.slice(from, m), main: steps[m], shown: 0 });
    from = m + 1;
  }
  const after = steps.slice(from);
  if (!after.length) runs[runs.length - 1].shown = LATEST_SHOWN;
  return { runs, after, kept };
}
