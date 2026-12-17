// What agents ask of one another, as tools (DESIGN.md, "Step 26", section 3): every AgentAPI call an agent may make
// itself (agent_api.json's ops whose `callers` name "agent" -- actors_list, actors_show, actors_send, actors_new,
// actors_wait, actors_close, ...) a tool of the agent's MCP server (connections/mcp/, beside the apps' tools:
// agents/tools.ts), made from the definition as connections/services/ reads it (its AGENT_CALLS), so that a call added
// there is a tool with no change here:
//
//     its name          the call's
//     its description   what a model is told of it (`for_agents`; else its `doc`)
//     its input         the call's parameters as JSON Schema (`schemaOf`, its types resolved in the definition's), but
//                       `actor`: the gateway fills it with the calling agent's id (its session's), never the model's
//                       to give
//
// A call is asked of the agent service as that agent (the platform's AgentAPI client, `actor=<id>`), which checks what
// it reaches; its answer is the model's to read as compact JSON, nulls left out (`answerText`); a refusal the tool's
// error, in the agent layer's words.
//
// A long call (LONG): actors_wait lasts as long as its `seconds` says (600 by default). One tool call of it waits
// WAIT_MOST at most, whatever it asks -- below how long the agent layer lets each harness wait on a call of this
// server's (harness_kit's MCP_TOOL_SECONDS, 900: Claude Code's `timeout`, Codex's `tool_timeout_sec`, either 60 s
// otherwise) -- and an answer it cut short, with an actor not done, says to call again (told.ts's `waitedMost`).
import type { AgentCall, AgentCallParam, AgentCallsDefined, ListedTool } from "../interfaces/agents.ts";
import { waitedMost } from "./told.ts";

/** the parameter of every agent call that names who asks: the gateway's to fill, never the model's */
export const ACTOR = "actor";
/** the longest one tool call of a long call waits, in seconds (module doc) */
export const WAIT_MOST = 600;
/** The calls that last as long as one of their parameters says (in seconds): each tool call of one waits WAIT_MOST at
 * most. */
export const LONG: Readonly<Record<string, string>> = { actors_wait: "seconds" };

type Schema = Record<string, unknown>;
type Types = AgentCallsDefined["types"];

const PRIMITIVE: Readonly<Record<string, Schema>> = {
  string: { type: "string" },
  integer: { type: "integer" },
  number: { type: "number" },
  boolean: { type: "boolean" },
  null: { type: "null" },
  any: {},
  bytes: { type: "string", contentEncoding: "base64" },
  object: { type: "object" },
};

/** A type expression of the definition's as JSON Schema: a primitive; a named type resolved in `types` (an alias as
 * what it names, an enum its values, a record its fields, a union any of its members); a list, a tuple, a map, either
 * of several. An optional value as what it is when given (the parameter left out, else). {} for what it cannot say. */
export function schemaOf(expr: unknown, types: Types, seen: ReadonlySet<string> = new Set()): Schema {
  if (typeof expr === "string") {
    if (expr in PRIMITIVE) return { ...PRIMITIVE[expr] };
    const named = types[expr];
    if (named === undefined || seen.has(expr)) return {};
    const inner = new Set([...seen, expr]);
    const doc = typeof named.doc === "string" && named.doc ? { description: named.doc } : {};
    if ("alias" in named) return { ...schemaOf(named.alias, types, inner), ...doc };
    if (Array.isArray(named.enum))
      return { type: "string", enum: named.enum.map((v) => (v as { value: unknown }).value), ...doc };
    if (Array.isArray(named.union)) return { anyOf: named.union.map((m) => schemaOf(m, types, inner)), ...doc };
    if (Array.isArray(named.fields)) {
      const fields = named.fields as { name: string; type: unknown; optional?: boolean }[];
      const required = fields.filter((f) => !f.optional).map((f) => f.name);
      return {
        type: "object",
        properties: Object.fromEntries(fields.map((f) => [f.name, schemaOf(f.type, types, inner)])),
        ...(required.length ? { required } : {}),
        ...doc,
      };
    }
    return doc;
  }
  if (expr && typeof expr === "object" && !Array.isArray(expr)) {
    const [kind, of] = Object.entries(expr)[0] ?? [];
    if (kind === "optional") return schemaOf(of, types, seen);
    if (kind === "list") return { type: "array", items: schemaOf(of, types, seen) };
    if (kind === "tuple" && Array.isArray(of))
      return { type: "array", prefixItems: of.map((e) => schemaOf(e, types, seen)), minItems: of.length };
    if (kind === "map") return { type: "object", additionalProperties: schemaOf(of, types, seen) };
    if (kind === "either" && Array.isArray(of)) return { anyOf: of.map((e) => schemaOf(e, types, seen)) };
  }
  return {};
}

/** A parameter's schema, with its default where it has one that says something (not null). */
function paramSchema(p: AgentCallParam, types: Types): Schema {
  const own = schemaOf(p.type, types);
  return p.default !== undefined && p.default !== null ? { ...own, default: p.default } : own;
}

/** The tools agents call say "agent" (DESIGN.md, "Agent, not actor"): an agent call's tool is agents_<its op> for
 * the call actors_<op> (the agent layer's name, kept), and a tool called by its name of before, actors_*, is the same
 * tool -- an agent started before the rename knows those. */
export const agentToolName = (op: string): string => op.replace(/^actors_/, "agents_");
/** The agent call a tool's name names: agents_<op> and actors_<op> both actors_<op>. */
export const agentOpOf = (tool: string): string => tool.replace(/^agents_/, "actors_");
/** A tool's name as it is now: one of before (actors_*) its agents_* name, any other as it is. */
export const agentToolNow = (tool: string): string => tool.replace(/^actors_/, "agents_");
/** The tools' parameters named for agents where their agent calls' say "actor": the tool's -> the call's. */
export const AGENT_PARAMS: Readonly<Record<string, string>> = { with_agents: "with_actors" };
const paramName = (call: string): string => Object.keys(AGENT_PARAMS).find((t) => AGENT_PARAMS[t] === call) ?? call;

/** An agent call as the tool a model calls (module doc). */
export function toolOf(call: AgentCall, types: Types): ListedTool {
  const params = call.params.filter((p) => p.name !== ACTOR);
  const required = params.filter((p) => !("default" in p)).map((p) => paramName(p.name));
  return {
    name: agentToolName(call.name),
    description: call.about,
    inputSchema: {
      type: "object",
      properties: Object.fromEntries(params.map((p) => [paramName(p.name), paramSchema(p, types)])),
      ...(required.length ? { required } : {}),
    },
  };
}

/** (37.3c) The tools agents always called by these names that the lighthouse app answers alone (no agent call behind
 * them since AgentAPI 11.0: its watches) -- listed where they always were, after actors_apps (`inOrder`). */
export const APP_OWN = ["agents_when", "agents_watches", "agents_unwatch"];

/** (37.3c) The agent calls' tools `agents` and the app's own of APP_OWN among `own`, in the order agents always had
 * them -> [those, `own` less the ones placed]. */
export function inOrder(agents: ListedTool[], own: ListedTool[]): [ListedTool[], ListedTool[]] {
  const mine = new Map(own.filter((t) => APP_OWN.includes(t.name)).map((t) => [t.name, t]));
  const out: ListedTool[] = [];
  for (const t of agents) {
    out.push(t);
    if (t.name === "agents_apps")
      for (const name of APP_OWN) if (mine.has(name)) out.push(mine.get(name) as ListedTool);
  }
  const placed = new Set(out.map((t) => t.name));
  return [out, own.filter((t) => !placed.has(t.name))];
}

/** (37.3b) The tool names apps name as written (exact_tool_names: the lighthouse app's actors_*): theirs, not the
 * platform's agent calls. */
export const ownedBy = (
  apps: readonly { exact_tool_names?: boolean; tools: readonly { name: string }[] }[],
): Set<string> => new Set(apps.flatMap((m) => (m.exact_tool_names ? m.tools.map((t) => t.name) : [])));

/** Every agent call as its tool. */
export function toolsOf(defined: AgentCallsDefined): ListedTool[] {
  return defined.calls.map((c) => toolOf(c, defined.types));
}

/** An answer as the model reads it: compact JSON, nulls left out. */
export function answerText(value: unknown): string {
  return JSON.stringify(value, (_k, v: unknown) => (v === null ? undefined : v)) ?? "null";
}

/** The arguments the call `call` is asked with, of a model's (`given`): its own, the asker's id as `actor` (whatever
 * it gave); a long call's bound at WAIT_MOST (its default where it gave none) -> [them, whether that cut what it would
 * have waited]. */
export function argumentsOf(
  call: AgentCall,
  given: Record<string, unknown>,
  asker: string,
): [Record<string, unknown>, boolean] {
  const args: Record<string, unknown> = { ...given, [ACTOR]: asker };
  for (const [tool, own] of Object.entries(AGENT_PARAMS))
    if (tool in args) {
      args[own] = args[tool];
      delete args[tool];
    }
  const bound = LONG[call.name];
  const param = bound === undefined ? undefined : call.params.find((p) => p.name === bound);
  if (bound === undefined || param === undefined) return [args, false];
  const asked = typeof args[bound] === "number" ? (args[bound] as number) : Number(param.default ?? WAIT_MOST);
  if (!(asked > WAIT_MOST)) return [args, false];
  return [{ ...args, [bound]: WAIT_MOST }, true];
}

/** Whether a long call's answer has an actor not done (ActorsWaited's `actors`). */
export function leftWaiting(answer: unknown): boolean {
  const actors = (answer as { actors?: unknown } | null)?.actors;
  return Array.isArray(actors) && actors.some((a) => (a as { done?: unknown } | null)?.done === false);
}

/** The text a model reads of a call's answer: a long call's cut short at WAIT_MOST, with an actor not done, saying to
 * call again. */
export function said(call: AgentCall, answer: unknown, cut: boolean): string {
  const text = answerText(answer);
  return cut && leftWaiting(answer) ? `${text}\n${waitedMost(call.name, WAIT_MOST)}` : text;
}
