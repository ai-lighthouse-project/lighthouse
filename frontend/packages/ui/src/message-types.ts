// What an agent says a message of its is: the twin of the agent layer's lighthouse/agents/model/message_types.py, for
// what reads an agent's words not through its parts (which come with the marker taken off and `message_type` beside).
// Every agent begins each message with `[type=persistent_message]` (what the user needs even if they didn't care how
// it did its work: always shown) or `[type=progress_update]` (what they would want only while watching it work). The
// marker counts only at the very start (spaces before it aside), and only as one of the two; else the words are as
// written, and the message has no type.

export const PERSISTENT_MESSAGE = "persistent_message";
export const PROGRESS_UPDATE = "progress_update";

/** A marker at a message's very start, and the blank lines after it (message_types.py's MARKER). */
const MARKER = /^\s*\[\s*type\s*=\s*(persistent_message|progress_update)\s*\][ \t]*(?:\r?\n)*/;

/** A message's words -> [its type (null: it gives none), its words without the marker]. */
export function unmarked(text: string): [string | null, string] {
  const m = MARKER.exec(text);
  return m ? [m[1], text.slice(m[0].length)] : [null, text];
}
