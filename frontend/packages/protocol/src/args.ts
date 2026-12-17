// A call's arguments and a handler's, as the definition orders them: what is made of a call written in JavaScript
// (`lighthouse.agents.send(channel, text)`, `lighthouse.events.read(types, { after })`), and what a handler is given.
import type { HandlerDef } from "./definition.ts";

/** A call's arguments by name, from those it was given in order: its required parameters, then its optional ones in one
 * object, by name. A TypeError's message, if they are not so (`js`: the call as its caller names it). */
/** A call's parameters as the SDKs name them where the definition (and the wire) names them otherwise: the agent a
 * call is of, `agent` -- its `channel` (DESIGN.md, "Agent, not actor"), an option taken by either name. */
export const SDK_NAMES: Readonly<Record<string, string>> = { channel: "agent" };

const given = (v: unknown): boolean => v !== undefined && v !== null; // (null: not given, as the call leaves it out)

/** The agent `options` name, by `agent` or by `channel`, its name before: `agent` given must be an agent's id (a
 * non-empty string); both given must be the same; `channel` alone is what it was before -- returned as given, each
 * caller doing with it what it did. TypeError, saying which, for anything else: nothing is sent. */
export function pickAgent(
  js: string,
  options: { readonly agent?: unknown; readonly channel?: unknown } | null | undefined,
): unknown {
  const { agent, channel } = options || {};
  if (!given(agent)) return channel;
  if (typeof agent !== "string" || !agent) throw new TypeError(`${js}: agent: an agent's id (a non-empty string)`);
  if (given(channel) && channel !== agent) throw new TypeError(`${js}: agent and channel name different agents`);
  return agent;
}

export function bindArgs(js: string, params: readonly string[], got: readonly unknown[]): Record<string, unknown> {
  const required = params.filter((p) => !p.endsWith("?"));
  const optional = params.filter((p) => p.endsWith("?")).map((p) => p.slice(0, -1));
  if (got.length < required.length) throw new TypeError(`${js}: ${required.slice(got.length).join(", ")} required`);
  if (got.length > required.length + (optional.length ? 1 : 0))
    throw new TypeError(
      `${js}: ${got.length} arguments, it takes ${required.length}${optional.length ? " and its options" : ""}`,
    );
  const args: Record<string, unknown> = {};
  required.forEach((p, i) => {
    args[p] = got[i];
  });
  const opts = got[required.length];
  const named = optional.map((p) => SDK_NAMES[p] ?? p).join(", "); // (its options as the SDKs name them)
  if (opts !== undefined && opts !== null) {
    if (typeof opts !== "object" || Array.isArray(opts))
      throw new TypeError(`${js}: its options as an object {${named}}`);
    let wrong: string | null = null;
    // each option by its name: its SDK name (`agent`), or the definition's (`channel`, its name before) -- own keys
    // alone, so "toString" is no option
    const byName = new Map<string, string>(optional.map((p) => [SDK_NAMES[p] ?? p, p]));
    for (const p of optional) if (SDK_NAMES[p]) byName.set(p, p);
    const o = opts as Record<string, unknown>;
    for (const [k, v] of Object.entries(o)) {
      const p = byName.get(k);
      if (p === undefined) wrong = `${js}: no option ${k}${optional.length ? ` (${named})` : ""}`;
      else if (SDK_NAMES[p] && k === p && given(o[SDK_NAMES[p]]))
        continue; // (both: the SDK name's, checked below)
      else if (SDK_NAMES[p]) {
        const v2 = pickAgent(js, { agent: o[SDK_NAMES[p]], channel: o[p] });
        if (v2 !== undefined) args[p] = v2;
      } else if (v !== undefined) args[p] = v;
    }
    if (wrong) throw new TypeError(wrong);
  }
  return args;
}

/** What a handler's call is for: the value of the parameter it is registered by (a tool's name, an intent's kind);
 * "" for a handler of no such parameter. */
export const handlerKey = (def: HandlerDef, args: Record<string, unknown>): string =>
  def.key ? String(args[def.key]) : "";

/** What a handler is given: its parameters' values in the definition's order, less the one it was registered for. */
export const handlerArgs = (def: HandlerDef, args: Record<string, unknown>): unknown[] =>
  def.params
    .map((p) => p.replace(/\?$/, ""))
    .filter((p) => p !== def.key)
    .map((p) => args[p]);

/** A tool's result, as the protocol carries it: text as one text part; {content, isError} as it is; anything else as
 * its JSON's text. */
export const toolResult = (got: unknown): { content: { type: string; text: string }[]; isError?: boolean } =>
  typeof got === "string"
    ? { content: [{ type: "text", text: got }] }
    : got && Array.isArray((got as { content?: unknown }).content)
      ? (got as { content: { type: string; text: string }[]; isError?: boolean })
      : { content: [{ type: "text", text: JSON.stringify(got) }] };

/** A backend's /api/<path> for an instance, as a panel asks it: `path` (an "api/" before it, or a query of its own,
 * taken), `query`'s values set (null and undefined left out), then the instance -- `gatherer` and `instance`, the
 * platform's keys. */
export function apiPath(
  path: string,
  query: Record<string, unknown> | null | undefined,
  gatherer: string,
  instance: string,
): string {
  const [rest, own] = String(path || "")
    .replace(/^\/+/, "")
    .replace(/^api\//, "")
    .split(/\?(.*)/s);
  const q = new URLSearchParams(own || "");
  for (const [k, v] of Object.entries(query || {})) if (v !== undefined && v !== null) q.set(k, String(v));
  q.set("gatherer", gatherer);
  q.set("instance", instance);
  return `/api/${rest}?${q}`;
}
