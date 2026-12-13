// Where an answer of the agent's ended (heads.ts's `ends_turn`, knowledge's drawn.py `answer_ends`: the same rule): a
// model ends its turn with an answer that calls no tool, whatever its harness, so a message of the agent's is its reply
// then where what came after it is no call of that answer. Chat keeps such a message open (laid.ts) though a message
// not the user's started the agent working again in the same turn.
import { strip } from "./text.ts";
import type { Obj, Part } from "./types.ts";

/** Whether a part, of an event of type `type`, is a message an answer of the agent's may end with: its own words,
 * written as a message (an agent_message event's text) -- not a call's (chat_say's: a call of the answer, which goes on),
 * nor one a script or a program said (in their call's events). */
export const endsAnswer = (type: string, p: Part): boolean =>
  type === "agent_message" && p.kind === "text" && p.role === "assistant" && !p.id && !!strip(p.text || "");

/** What a part that comes after a message of the agent's (`endsAnswer`) says of the answer it was in: true, the answer
 * went on (a call of its -- chat_say's, said as a text of the call's id -- or a call's result); false, it ended there
 * (anything else: a message to the agent, a notice, a note, its next message); null, nothing (a thought, a message
 * with no words). */
export function answerGoesOn(p: Part): boolean | null {
  if (p.kind === "thinking" || (p.kind === "text" && p.role === "assistant" && !p.id && !strip(p.text || "")))
    return null;
  if (p.kind === "call" || p.kind === "result" || p.kind === "progress") return true;
  return p.kind === "text" && p.role === "assistant" && !!p.id;
}

/** A pass's latest message of the agent's that an answer of its may have ended with (`endsAnswer`), marked `ends_turn`
 * once a part after it says its answer ended there (`answerGoesOn`) -- within its turn: the user's next turn starting
 * marks none (`drop`), a turn's last message drawn whole as its last, and a turn read before the next one came (a pass
 * read on, its earlier turns carried) the same as one read fresh. */
export class Ending {
  #said: Obj | null = null;
  /** The next part, `p`, of the pass: the message before it marked where it says its answer ended. */
  next(p: Part): void {
    if (!this.#said) return;
    const on = answerGoesOn(p);
    if (on === null) return;
    if (!on) this.#said.ends_turn = true;
    this.#said = null;
  }
  /** A turn of the user's starts: the message before it is its turn's last, marked by none. */
  drop(): void {
    this.#said = null;
  }
  /** The reply `said` made of part `p` of an event of type `type`, kept to mark where it may end its answer. */
  said(type: string, p: Part, said: Obj): Obj {
    if (p.preview) said.preview = p.preview;
    if (endsAnswer(type, p)) this.#said = said;
    return said;
  }
}
