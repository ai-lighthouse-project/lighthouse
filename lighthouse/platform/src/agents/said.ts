// (1.11) What an app's message is, by agents.send's `kind` and `fields` (DESIGN.md, step 30, part 2): one of the
// [[messages]] its manifest declares, kept by the agent layer as who the message is from; (1.16) with what the context
// policy makes of it (shared/message_class.ts), stamped here, never the caller's to say.
import type { CheckedManifest } from "@lighthouse/protocol";
import { AppError } from "../interfaces/dispatch.ts";
import { messageClass } from "../shared/message_class.ts";

/** (1.11) What an app's message is, by agents.send's `kind` -- one of its [[messages]] -- and `fields`: {kind, fields,
 * by_user}, `by_user` as its manifest says (never the caller's to say), which the agent layer keeps as who the message
 * is from (a Sender of from "app"); (1.16) and its kind's `shared` and `kept`, with their line (`messageClass`; `words`,
 * the message's, for a kind whose line is the words' first). Refused: a kind it declares none of; fields not an object. */
export function appSaid(
  m: Pick<CheckedManifest, "label" | "messages">,
  kind: unknown,
  fields: unknown,
  words: unknown = "",
): Record<string, unknown> {
  const declared = (m.messages ?? []).find((x) => x.kind === kind);
  if (typeof kind !== "string" || !declared)
    throw new AppError(`agents.send: ${String(kind)} isn't a kind of message ${m.label} declares ([[messages]])`, 400);
  if (fields !== undefined && fields !== null && (typeof fields !== "object" || Array.isArray(fields)))
    throw new AppError("agents.send: its fields, an object of the message's data", 400);
  return { kind, fields: fields ?? {}, by_user: declared.by_user === true, ...messageClass(m, kind, fields, words) };
}
