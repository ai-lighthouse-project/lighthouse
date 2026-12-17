// The events an app inserts for agents to see: ag's two outside types, in the payload shapes ag's policies read
// (lighthouse.agents.context.policies.proactive_context_manager.events; lighthouse.agents.context.interface.Poller's doc:
// "Return environment_update or context_stream events when they fit, so that existing policies already know how to
// show them") -- lighthouse_interface's events.py, in TypeScript (the interface's README, "What agents are told: the
// context types").
//
//   contextStream(stream, author, text)        a message from a stream: the policy shows it at its place in the
//                                              conversation of the agent whose channel it is in (every agent's: none)
//   environmentUpdate(subject, what, source)   something the agent may have opened changed: the policy tells it only if
//                                              a tool call of its own named the subject since
//   checkedEvent(event)                        an inserted event of either type in that shape, its timestamp and text
//                                              filled in as ag's builders fill them; throws if it is not
//
// Each returns an event in ag's insert shape ({type, payload, id?, text}), for events.insert.
import { CONTEXT_TYPES } from "./capabilities.ts";

export const CONTEXT_STREAM = "context_stream";
export const ENVIRONMENT_UPDATE = "environment_update";
const FIELDS: Readonly<Record<string, readonly string[]>> = {
  [CONTEXT_STREAM]: ["stream", "author", "text"],
  [ENVIRONMENT_UPDATE]: ["subject", "what"],
};

/** An event in ag's insert shape. */
export interface ContextEvent {
  type: string;
  payload: Record<string, unknown>;
  id?: string;
  text?: string;
  [key: string]: unknown;
}

/** A message in `stream` from `author` -- "In Notes, the user pinned ..." -- as ag's `context_stream` makes one. */
export function contextStream(
  stream: string,
  author: string,
  text: string,
  timestamp: number | null = null,
  id: string | null = null,
): ContextEvent {
  return checkedEvent({ type: CONTEXT_STREAM, payload: { stream, author, text, timestamp }, ...(id ? { id } : {}) });
}

/** `subject` (as the agent would name it: a path, a URL) changed: `what` says how. As ag's `environment_update`. */
export function environmentUpdate(
  subject: string,
  what: string,
  source = "",
  timestamp: number | null = null,
  id: string | null = null,
): ContextEvent {
  return checkedEvent({
    type: ENVIRONMENT_UPDATE,
    payload: { subject, what, source, timestamp },
    ...(id ? { id } : {}),
  });
}

/** `event`, one of the two context types, in ag's shape: its payload's fields strings, its `timestamp` now where none,
 * its `text` (what the read log and the platform show of it) as ag's builders word it where none. Throws an Error
 * saying what is wrong. */
export function checkedEvent(event: unknown): ContextEvent {
  const e = event as Record<string, unknown> | null;
  if (!e || typeof e !== "object" || Array.isArray(e) || !(CONTEXT_TYPES as readonly unknown[]).includes(e.type))
    throw new Error(`not one of ${CONTEXT_TYPES.join(", ")}`);
  const t = e.type as string;
  let payload = e.payload as Record<string, unknown>;
  if (!payload || typeof payload !== "object" || Array.isArray(payload))
    throw new Error(`${t}: its payload is an object with ${FIELDS[t].join(", ")}`);
  const bad = FIELDS[t].filter((f) => typeof payload[f] !== "string" || (f !== "what" && !payload[f]));
  if (bad.length) throw new Error(`${t}: its payload's ${bad.join(", ")} must be text, as ag's policies read them`);
  const stamp = payload.timestamp;
  if (typeof stamp !== "number" && typeof stamp !== "bigint") payload = { ...payload, timestamp: Date.now() / 1000 };
  let text: string;
  if (t === ENVIRONMENT_UPDATE) {
    payload = { source: "", ...payload };
    text = payload.what ? `${String(payload.subject)}: ${String(payload.what)}` : String(payload.subject);
  } else text = `${String(payload.author)} in ${String(payload.stream)}: ${String(payload.text)}`;
  const out: ContextEvent = { ...e, type: t, payload };
  if (typeof e.text !== "string") out.text = text;
  return out;
}
