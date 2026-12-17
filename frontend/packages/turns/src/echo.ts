// A message an agent wrote twice: its words as a message, then the same words through the platform's chat_say, typed
// (knowledge's parts.py: a chat_say call, or one a Codex script makes, is the agent's message). Codex writes the note
// it means to send before the call that sends it, so Chat would show the words twice: once untyped, once with their
// type. The untyped copy is left out -- one message, the type the call gave it.
//
// And the other way round: a message a script or a lighthouse_exec program said (typed, by no call of the agent's own --
// knowledge's events.py puts a program's at its result), then said again by the agent's own chat_say. The first is
// kept, where the program said it; the agent's repeat is not shown again (`repeated`).
import { strip } from "./text.ts";
import type { Obj } from "./types.ts";

/** The reply just before the next one, thinking between them let be (null: none). */
function last(replies: Obj[]): [number, Obj | null] {
  let k = replies.length - 1;
  while (k >= 0 && replies[k].kind === "thinking") k--;
  return [k, k >= 0 ? replies[k] : null];
}

/** Before the typed message `text` is put in a turn's `replies`: the untyped message just before it (thinking between
 * them let be) left out where its words are the same. */
export function dropEcho(replies: Obj[], text: string): void {
  const [k, was] = last(replies);
  if (was && was.kind === "text" && !was.message_type && strip(String(was.text ?? "")) === strip(text))
    replies.splice(k, 1);
}

/** Whether the agent's own typed message `text` (its chat_say call's) repeats the typed message just before it that no
 * call of its own said (`_byCall` false: a script's, a program's), thinking between them let be: then it is not put in
 * `replies` again. */
export function repeated(replies: Obj[], text: string): boolean {
  const [, was] = last(replies);
  return (
    !!was &&
    was.kind === "text" &&
    !!was.message_type &&
    was._byCall === false &&
    strip(String(was.text ?? "")) === strip(text)
  );
}
