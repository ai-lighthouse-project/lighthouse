/**
 * What a plugin (pi's, opencode's: a harness whose hook runs in its own process) records of its model calls, as
 * hook.py's ProxyHook does for a proxied harness (the records' shapes: lighthouse/agents/execution/harnesses/records.py): the call
 * (`called`), the answer's parts and its end (`answered_ag`), each through the context service's `insert`, in the
 * session's lane for records.
 */

import { randomUUID } from "node:crypto";
import type { Inserted } from "../../protocols/context_client.ts";
import { type Adaptor, CHANNEL } from "./adaptor.ts";
import type { Requester, Where } from "./call.ts";
import type { Event } from "./protocol.ts";

/**
 * Records of a session besides its conversation, as hook.py's ProxyHook records them (records.py): `events`, each
 * {type, id, payload, properties?}, inserted by the service (its `insert`) into the session's channel, in its lane for
 * records -- no read depends on them, so none waits behind a read. A note; it never throws.
 */
export async function record(server: Requester, where: Where, events: Record<string, unknown>[]): Promise<string> {
	if (!events.length) return "nothing recorded";
	const body = { group: where.group, properties: { [CHANNEL]: where.properties[CHANNEL] ?? null }, events, lane: "records" };
	const kept: Inserted = await server.insert(body).catch((err: Error) => ({ error: err.message }));
	if (kept.error) return `server: ${kept.error}; nothing recorded`;
	return `${events.length} recorded`;
}

/** A model call the plugin saw, as records.py's `model_call`: its kind, and the harness (`harness`: pi, opencode). */
export async function called(server: Requester, where: Where, harness: string, readId?: number): Promise<string> {
	return record(server, where, [{ type: "model_call", id: `call:${randomUUID().replace(/-/g, "")}`,
		payload: { kind: "turn", harness }, properties: readId === undefined ? {} : { read_id: readId } }]);
}

/**
 * What the model answered -- `answer`, the harness's messages it makes, once it ended -- through the adaptor's
 * `toEvents`, recorded as records.py records an answer: each event a `reply_part` (the conversation event it will be,
 * stored once by its answer, `answerId`, and its place in it) and the answer's `reply_end` -- seen by a reader of the
 * gatherer (the platform) until a call stores it as conversation, the turn's last reply among them, which no call
 * carries until the user writes again. A note; it never throws. hook.py's ProxyHook does the same in Python.
 */
export async function answered_ag<M>(server: Requester, where: Where, answer: M[], adaptor: Adaptor<M>,
	answerId?: string | null): Promise<string> {
	let events: Event[];
	try {
		events = adaptor.toEvents(answer);
	} catch (err) {
		return `could not make events: ${(err as Error).message}; nothing recorded`;
	}
	if (!events.length) return "no events; nothing recorded";
	const id = answerId || `answer:${randomUUID().replace(/-/g, "")}`;
	const parts = events.map((e, i) => ({
		type: "reply_part", id: `${id}:${i}`, properties: { answer_id: id },
		payload: { type: e.type, payload: e.payload, ...(e.text === undefined ? {} : { text: e.text }) },
	}));
	const note = await record(server, where, [...parts, { type: "reply_end", id: `${id}:end`, payload: {}, properties: { answer_id: id } }]);
	return note.startsWith("server:") ? note : `${events.length} reply parts recorded`;
}
