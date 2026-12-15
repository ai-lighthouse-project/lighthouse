// The MCP server an actor reaches the platform's tools by (application_layer/server/mcp.py, ported by hand: DESIGN.md,
// step 15, choice 3) -- the apps' tools (agents/tools.ts), and the platform's own: MCP's streamable HTTP transport, the least
// of it -- each JSON-RPC request POSTed, answered with JSON, no stream of the server's own -- which Claude Code
// (`"type": "http"` in --mcp-config) and codex (`mcp_servers.<name>.url`) both speak. Only the MCP SDK's types are
// used: its server and transport answer some requests otherwise (the headers they require, the protocol version they
// answer), and harnesses get exactly the answers the Python server gave them.
//
//     initialize                  the protocol version the client asked for (or PROTOCOL), its tools offered, and its
//                                 `instructions` where it has some (what Claude Code adds to its system prompt)
//     notifications/*             taken, nothing answered (202); notifications/cancelled aborts the call it names
//     tools/list                  `tools`: each one's name, description and input schema
//     tools/call                  `call(name, arguments, signal, metadata)`: what it says, as MCP's result ({content, isError})
//     ping                        {}
//
// A call the client no longer waits for -- cancelled (`notifications/cancelled`, its request's id: what Claude Code
// sends on Esc, its POST left open), or its POST hung up on (`Served.gone`) -- has its `signal` aborted (`Calls`, the
// calls under way by endpoint and id), which a call that waits on something passes on: actors_wait's ask of the agent
// service is cancelled there (agents/tools.ts), whose wait then ends.
//
// A harness asks for `tools/list` once it has connected, and a turn it starts before that has none of the server's
// tools: Claude Code and codex both start one without waiting for their MCP servers. So each endpoint's last list is
// kept (`listed`, by `endpoint`), and the agent layer types a session's first message only once its actor's endpoints
// have listed their tools (it is told each listing: agents/tools.ts's `launchKit`, agent_routes.ts's `listed` told).
import type {
  CallToolResult,
  EmptyResult,
  InitializeResult,
  JSONRPCErrorResponse,
  JSONRPCResultResponse,
  ListToolsResult,
  RequestId,
  Result,
} from "@modelcontextprotocol/sdk/types.js";
import { asText, quoted } from "../../shared/text.ts";
import { truthy } from "../../shared/arguments.ts";
import type { ListedTool } from "../../interfaces/agents.ts";

export const PROTOCOL = "2025-06-18"; // the version answered to a client that names none
/** a server's name, where none is given (`handle`): its tools' names, as harnesses show them, carry it -- the apps'
 * gateway is given its own (tools.ts's NAME) */
export const NAME = "ag-platform";
/** (37.3c) the JSON-RPC error of a request not begun, Lighthouse restarting (`refusing`): beside agent_routes.ts's -32001
 * (an actor not run here) and -32002 (a call its run's token does not bear out) */
export const NOT_BEGUN = -32003;

/** An answer to one message: a result, or an error (`id` null where the message gave none to answer by). */
export type Answer =
  | JSONRPCResultResponse
  | (Omit<JSONRPCErrorResponse, "id"> & {
      id: RequestId | null;
    });

/** A tool as the server lists it. */
export type { ListedTool };

/** What one POST asks of the server (`handle`). */
export interface Served {
  /** the tools it lists: [{name, description, inputSchema}] */
  tools: readonly ListedTool[];
  /** a tool's result (`result`: a CallToolResult -- an app's content items as the app gave them, passed on); an error
   * thrown, the model told it as the result's text; `signal` aborted once the client no longer waits for it */
  call(
    name: string,
    args: Record<string, unknown>,
    signal?: AbortSignal,
    metadata?: Record<string, unknown>,
  ): Promise<Result> | Result;
  /** the server's name (NAME) */
  name?: string;
  /** the server's endpoint (`endpoint`): its `tools/list` answered kept (`listed`) */
  at?: string | null;
  /** what `initialize` tells the client of the server's tools */
  instructions?: string;
  /** what a call of a tool not listed (now) is answered, as its result, for the model to read -- none: an error of
   * the protocol's */
  unknown?: ((name: string) => string) | null;
  /** whether a tool not listed is called all the same: an executor's, which its translations call and no list shows */
  unlisted?: ((name: string) => boolean) | null;
  /** aborted once the client hangs up on the POST before it is answered: each call it asks aborted too */
  gone?: AbortSignal;
}

/** Python's AttributeError, as an object not a dict answers `.get` -- a route answers it 500, in Python's words. */
class PyAttributeError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "AttributeError";
  }
}

/** The id of an app's actor's MCP server, the one at /<app>/w/<key>/mcp, as `handle` and `listed` take it. */
export function endpoint(app: string, key: string): string {
  return `${app}/${key}`;
}

/** A tool's result, as MCP has it. */
export function result(text: string, error = false): CallToolResult {
  return { content: [{ type: "text", text }], ...(error ? { isError: true } : {}) };
}

/** When each endpoint last answered `tools/list` (epoch seconds, the platform's clock), and who is told each listing.
 * */
export class Listings {
  private at = new Map<string, number>();
  /** told each listing: its endpoint, when */
  onListed: ((at: string, when: number) => void) | null = null;
  private now: () => number;

  constructor(now: () => number) {
    this.now = now;
  }

  /** When the endpoint `at` last answered `tools/list` (epoch seconds), else null. */
  listed(at: string): number | null {
    return this.at.get(at) ?? null;
  }

  /** The endpoint `at` answered `tools/list` now. */
  note(at: string): void {
    const when = this.now();
    this.at.set(at, when);
    const told = this.onListed;
    if (told !== null) told(at, when);
  }
}

/** The tool calls under way, by their endpoint (`Served.at`) and request id: each its AbortController, aborted when the
 * client cancels it (`notifications/cancelled`) or hangs up (`Served.gone`). */
export class Calls {
  private under = new Map<string, AbortController>();

  private static key(at: string | null | undefined, id: unknown): string {
    return `${at ?? ""}\u0000${JSON.stringify(id ?? null)}`;
  }

  /** A call of the endpoint `at`, by its request's id, begun: its controller -- aborted with `gone`, where given. */
  begin(at: string | null | undefined, id: unknown, gone?: AbortSignal): AbortController {
    const control = new AbortController();
    this.under.set(Calls.key(at, id), control);
    if (gone) {
      if (gone.aborted) control.abort(gone.reason);
      else gone.addEventListener("abort", () => control.abort(gone.reason), { once: true });
    }
    return control;
  }

  /** The call answered: forgotten (unless another of the same id has begun since). */
  end(at: string | null | undefined, id: unknown, control: AbortController): void {
    const key = Calls.key(at, id);
    if (this.under.get(key) === control) this.under.delete(key);
  }

  /** The client cancelled its request `id` to the endpoint `at`: its call aborted, if under way. Whether one was. */
  cancel(at: string | null | undefined, id: unknown, why: unknown = "cancelled"): boolean {
    const control = this.under.get(Calls.key(at, id));
    if (!control) return false;
    control.abort(why);
    return true;
  }

  /** How many are under way. */
  get size(): number {
    return this.under.size;
  }
}

/** A JSON value's type as Python names it (an AttributeError's words). */
function pyType(v: unknown): string {
  if (v === null || v === undefined) return "NoneType";
  if (typeof v === "boolean") return "bool";
  if (typeof v === "number") return Number.isInteger(v) ? "int" : "float";
  if (typeof v === "string") return "str";
  return Array.isArray(v) ? "list" : "dict";
}

const isDict = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** `d.get(key)` as Python reads it of `params` (`message.get("params") or {}`): AttributeError of a value not a dict.
 * */
function get(d: unknown, key: string): unknown {
  if (!isDict(d)) throw new PyAttributeError(`'${pyType(d)}' object has no attribute 'get'`);
  return d[key];
}

/** One POST to the server: [status, JSON to answer with, or null for none]. A batch -- a list of messages -- is
 * answered with the list of their answers. A message's own failure (its params not an object) thrown, as Python's.
 * `calls`: the calls under way, which a cancel names (by default a set of this POST's alone). */
export async function handle(
  body: Buffer,
  served: Served,
  listings: Listings,
  calls: Calls = new Calls(),
): Promise<[number, Answer | Answer[] | null]> {
  let message: unknown;
  try {
    message = JSON.parse(body.length ? body.toString("utf8") : "null");
  } catch {
    return [400, error(null, -32700, "not JSON")];
  }
  if (Array.isArray(message)) {
    const answers: Answer[] = [];
    for (const m of message) {
      const a = await one(m, served, listings, calls);
      if (a !== null) answers.push(a);
    }
    return answers.length ? [200, answers] : [202, null];
  }
  const answer = await one(message, served, listings, calls);
  return answer !== null ? [200, answer] : [202, null];
}

/** (37.3c) A POST's messages each answered in MCP's own terms, none of them begun -- the platform stopping, its agent
 * service restarting under it (agent_routes.ts): a tool's call its tool's error, `said(its name)`, for the model to
 * read; any other request a JSON-RPC error, `said(its method)`; a notification nothing -> [status, answer]: never an
 * HTTP error, which a harness shows as its own failure ("Error POSTing to endpoint"), not as the words. */
export function refusing(body: Buffer, said: (name: string) => string): [number, Answer | Answer[] | null] {
  let message: unknown;
  try {
    message = JSON.parse(body.length ? body.toString("utf8") : "null");
  } catch {
    return [400, error(null, -32700, "not JSON")];
  }
  const each = (m: unknown): Answer | null => {
    if (!isDict(m) || m.jsonrpc !== "2.0") return error(null, -32600, "not a JSON-RPC 2.0 message");
    if (!("id" in m)) return null;
    const mid = m.id as RequestId;
    if (m.method === "tools/call") {
      const name = isDict(m.params) ? m.params.name : undefined;
      return ok(mid, result(said(typeof name === "string" ? name : "the call"), true));
    }
    return error(mid, NOT_BEGUN, said(typeof m.method === "string" ? m.method : "the request"));
  };
  if (Array.isArray(message)) {
    const answers = message.map(each).filter((a): a is Answer => a !== null);
    return answers.length ? [200, answers] : [202, null];
  }
  const answer = each(message);
  return answer !== null ? [200, answer] : [202, null];
}

async function one(message: unknown, served: Served, listings: Listings, calls: Calls): Promise<Answer | null> {
  if (!isDict(message) || message.jsonrpc !== "2.0") return error(null, -32600, "not a JSON-RPC 2.0 message");
  if (!("id" in message)) {
    // a notification, or a client's answer: nothing to say -- a cancel aborting the call it names
    if (message.method === "notifications/cancelled" && isDict(message.params))
      calls.cancel(served.at, message.params.requestId, message.params.reason ?? "cancelled");
    return null;
  }
  const mid = message.id as RequestId;
  const method = message.method;
  const params = truthy(message.params) ? message.params : {};
  if (method === "initialize") {
    const asked = get(params, "protocolVersion");
    const init: InitializeResult = {
      protocolVersion: truthy(asked) ? (asked as string) : PROTOCOL,
      capabilities: { tools: { listChanged: false } },
      serverInfo: { name: served.name ?? NAME, version: "1" },
      ...(served.instructions ? { instructions: served.instructions } : {}),
    };
    return ok(mid, init);
  }
  if (method === "ping") return ok(mid, {} satisfies EmptyResult);
  if (method === "tools/list") {
    if (served.at !== undefined && served.at !== null) listings.note(served.at);
    return ok(mid, { tools: [...served.tools] } satisfies ListToolsResult);
  }
  if (method === "tools/call") {
    const name = get(params, "name");
    const given = get(params, "arguments");
    const args = truthy(given) ? given : {};
    if (!served.tools.some((t) => t.name === name) && !(typeof name === "string" && served.unlisted?.(name))) {
      if (served.unknown) return ok(mid, result(served.unknown(asText(name)), true));
      return error(mid, -32602, `no tool ${quoted(name)}`);
    }
    if (!isDict(args)) return error(mid, -32602, "arguments: an object, please");
    const control = calls.begin(served.at, mid, served.gone);
    try {
      const metadata = get(params, "_meta");
      return ok(mid, await served.call(name as string, args, control.signal, isDict(metadata) ? metadata : undefined));
    } catch (err) {
      // the model is told, and goes on
      return ok(mid, result(`${(err as Error)?.name || "Error"}: ${(err as Error)?.message ?? String(err)}`, true));
    } finally {
      calls.end(served.at, mid, control);
    }
  }
  return error(mid, -32601, `no method ${quoted(method)}`);
}

function ok(mid: RequestId, value: Result): Answer {
  return { jsonrpc: "2.0", id: mid, result: value };
}

function error(mid: RequestId | null, code: number, text: string): Answer {
  return { jsonrpc: "2.0", id: mid, error: { code, message: text } };
}
