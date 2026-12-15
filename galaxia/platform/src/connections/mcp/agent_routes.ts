// Agents' way to the apps' tools (DESIGN.md "Step 15b", step 4: the tool gateway's routes, moved from
// tool_gateway/tool_gateway.ts; before it application_layer/server/api/apps.py's): it carries an agent's calls to
// agents/' tools (agents/tools.ts: what it is given and told, each call to the instance it may use) and decides
// nothing. No part imports it (it registers its routes with connections/http/ and its calls back with
// connections/services/), so it could become a process of its own. Its routes, on the platform's own origin:
//
//     POST /mcp/<actor>             the apps' MCP server for an actor (mcp.ts): its group's apps' tools and the
//                                   platform's five, their instructions, each call to the instance the actor may use
//     POST /api/apps/agent {actor}  what `lighthouse apps` lists for an actor: its group's apps, their tools and
//                                   instructions, and its instances
//     POST /api/apps/agent/call {actor, tool, args}   a tool called by an actor through `lighthouse apps call` (and
//                                   agapps): MCP's result, as its MCP server would give it
//
// and what the agent service calls back of it (`contributions`, agent_api.json's callbacks): `launch`, what a session's
// agent is given at launch (agents/tools.ts's `launchKit`); `listed`, when its MCP server last listed its tools --
// which the agent service answers itself, from what this part tells it of each listing (its op `listed`, told: the
// agent layer types a session's first message only once its endpoints have listed their tools).
//
// Each route is a call made as an actor, and carries that actor's run token (DESIGN.md, "Step 32", 32.2b: a bearer
// header, else `?run_token=` in its url): one made as another agent than the token's run is refused 403, as is one with
// no token for an actor whose run was given one (`runs`: shared/run_tokens.ts, which asks the agent service).
//
// A refusal of a route is the page's {"error": message} with its status (an AppError's); the agent layer's refusal 400
// {error, ...its details}; an actor the platform does not run, on its MCP server, a JSON-RPC error -32001 (404); a call
// its run's token does not bear out, on its MCP server, a JSON-RPC error -32002 (403).
// (Kept in memory: when each endpoint listed its tools. An agent's asking to install is the installer's.)
import type { Callbacks } from "../../interfaces/services.ts";
import {
  actorOf,
  APPS_SERVER,
  channelsOf,
  coordinatesGroup,
  type AgentToolsOffered,
  type Row,
  type RunCheck,
} from "../../interfaces/agents.ts";
import type { Req, Res, Routes } from "../../interfaces/http.ts";
import { AppError } from "../../interfaces/dispatch.ts";
import { answer, failure, HttpError, jsonBody } from "../../shared/http_answers.ts";
import { asBefore, NAMES_NOW, nowNamed, nowWorded } from "../../shared/names_now.ts";
import { tokenOf } from "../../shared/run_tokens.ts";
import { Calls, endpoint as mcpEndpoint, handle, Listings, refusing, result } from "./mcp.ts";

export const PART = "mcp";

/** The id of an actor's MCP server for the apps, as mcp.ts's `listed` keeps it. */
export function endpoint(actor: string): string {
  return mcpEndpoint("apps", actor);
}

const failed = (err: AppError): Res => failure(err.status >= 400 && err.status < 600 ? err.status : 400, err.message);

/** `keys` of a body, each a non-empty string -> them; AppError "<keys>: required" else. */
function need(body: Record<string, unknown>, ...keys: string[]): string[] {
  const missing = keys.filter((k) => typeof body[k] !== "string" || !body[k]);
  if (missing.length) throw new AppError(`${missing.join(", ")}: required`);
  return keys.map((k) => body[k] as string);
}

/** What a route answers of a failure the Python server's route class (api/common.py's Errors) answered: the agent
 * layer's refusal 400 {error, ...its details}; a ValueError's 400 -- each thrown as an HttpError for connections/http/
 * to answer;
 * any other, thrown on (500). */
/** (37.3c) Whether `err` refuses a call before it began -- the platform stopping (the agent service's client's `leave`),
 * or its agent service restarting with no next one in time: rpc's "unavailable", never begun. Such a call is answered
 * in MCP's terms (mcp.ts's `refusing`: a tool's error saying to call again in a few seconds), never an HTTP error. */
function notBegun(err: unknown): boolean {
  const e = err as { name?: string; kind?: unknown } | null;
  return !!e && (e.name === "RpcError" || e.name === "Refused") && e.kind === "unavailable";
}

function asRoute(err: unknown): never {
  const e = err as { name?: string; kind?: unknown; message?: string; details?: unknown };
  if (e && (e.name === "RpcError" || e.name === "Refused") && typeof e.kind === "string")
    throw new HttpError(
      400,
      String(e.message ?? ""),
      (e.details && typeof e.details === "object" ? e.details : {}) as Record<string, unknown>,
    );
  if (e?.name === "ValueError") throw new HttpError(400, String(e.message ?? ""));
  throw err;
}

export class AgentRoutes {
  readonly tools: AgentToolsOffered;
  readonly listings: Listings;
  /** the tool calls under way on the actors' MCP servers: a harness's cancel aborts its call (mcp.ts) */
  readonly calls = new Calls();
  private sessions: () => Promise<Row[]>;
  private runs: RunCheck;

  /** `tools`: agents/' (agents/tools.ts); `sessions`: the sessions the agent layer runs, each its row
   * (connections/services/' AgentAPI's transitional `sessions`); `runs`: whose run a call's token is
   * (shared/run_tokens.ts). */
  constructor(o: { tools: AgentToolsOffered; sessions: () => Promise<Row[]>; now: () => number; runs: RunCheck }) {
    this.tools = o.tools;
    this.sessions = o.sessions;
    this.runs = o.runs;
    this.listings = new Listings(o.now);
  }

  /** Where the platform serves, once it listens (http://127.0.0.1:<port>): the url each agent is given. */
  set origin(url: string) {
    this.tools.origin = url;
  }

  get origin(): string {
    return this.tools.origin;
  }

  /** Its routes, with connections/http/; its calls back, with connections/services/; each listing of an agent's apps'
   * server told the agent
   * service (`tell(url, at)`: its op `listed`) as it happens, the server by the url `contributions` gave it. */
  register(routes: Routes, callbacks: Callbacks, tell: (url: string, at: number) => void): void {
    routes.add("POST", "/mcp/{actor}", (req) => this.mcp(req), PART);
    // no stream of its own, nor a session to end: a GET or a DELETE answered 405, as MCP's streamable HTTP says --
    // a 404 has a client (Claude Code) take the session for gone and drop the connection it just made
    routes.add(["GET", "DELETE"], "/mcp/{actor}", () => postOnly(), PART);
    routes.add("POST", "/api/apps/agent", (req) => this.agent(req), PART);
    routes.add("POST", "/api/apps/agent/call", (req) => this.agentCall(req), PART);
    callbacks.answer("contributions", {
      launch: (a) => this.tools.launchKit((a.session ?? {}) as Row),
      listed: (a) => {
        const server = (a.server ?? {}) as Row;
        return server.name === APPS_SERVER ? this.listings.listed(endpoint(actorOf((a.session ?? {}) as Row))) : null;
      },
    });
    const prefix = endpoint("");
    this.listings.onListed = (at, when) => {
      if (at.startsWith(prefix) && this.origin) tell(`${this.origin}/mcp/${at.slice(prefix.length)}`, when);
    };
  }

  /** POST /mcp/<actor> (module doc). */
  async mcp(req: Req): Promise<Res> {
    const actor = req.params.actor;
    let rows: Row[];
    try {
      rows = await this.sessions();
      await this.runs.check(actor, req, endedOf(rows, actor)); // (a run ended since a check: asked again)
    } catch (err) {
      if (err instanceof HttpError && err.status === 403)
        return answer({ jsonrpc: "2.0", id: null, error: { code: -32002, message: err.message } }, 403);
      if (notBegun(err)) return this.refused(req.body); // (37.3c: Lighthouse restarting -- in MCP's terms)
      throw err;
    }
    try {
      let row: Row;
      try {
        row = this.tools.rowOf(rows, actor);
      } catch (err) {
        if (err instanceof AppError)
          return answer({ jsonrpc: "2.0", id: null, error: { code: -32001, message: err.message } }, 404);
        throw err;
      }
      const g = String(row.gatherer);
      const channels = channelsOf(row);
      const head = coordinatesGroup(row); // a coordinator agent the user started: every app's (its row marked)
      const directMachine = row.harness === "codex" && req.query.app_tools === "machine";
      const direct = directMachine || (row.harness === "codex" && req.query.app_tools === "direct");
      const skillNames = direct ? [] : (req.query.app_skills ?? "").split(",").filter(Boolean);
      // its launch kept its harness's own machine tools (`[agents] machine_tools = "native"`, its executor on its own
      // machine: the agent layer's launch.py NATIVE_QUERY): galaxia_exec told and run with no galaxia.machine
      const native = req.query.machine_tools === "native";
      this.tools.native.set(String(row.session_id), { native, at: Date.now() / 1000 });
      const listed = await this.tools.tools(g, channels, head, skillNames, direct, native);
      // each run is listed the tools by the names its launch gave its harness, till the run ends -- those its harness
      // was let call unasked (Claude Code's --allowedTools, Codex's approval_mode) and its model was told: a launch of
      // now (`tool_names=lighthouse`, the agent layer's launch.py NAMES_QUERY) their names now (shared/names_now.ts:
      // lighthouse_exec ...); one between "Agent, not actor" (DESIGN.md) and the rename to Lighthouse
      // (`tool_names=agents`), agents_* and galaxia_exec ...; one before both (none), actors_* and galaxia_exec ...
      const names = req.query.tool_names;
      if (names === NAMES_NOW) this.tools.namedBefore.delete(String(row.session_id));
      else this.tools.namedBefore.add(String(row.session_id));
      const tools =
        names === NAMES_NOW ? listed.map(nowNamed) : names === "agents" ? listed : listed.map(namedAsBefore);
      const told = this.tools.instructions(false, head, skillNames, direct);
      const instructions = names === NAMES_NOW ? nowWorded(told) : told;
      if (directMachine) {
        for (const { name, description, inputSchema } of await this.tools.machineTools(row, true)) {
          tools.push({ name, description, inputSchema });
        }
      }
      const [status, got] = await handle(
        req.body,
        {
          tools,
          call: async (name, args, signal, metadata) => {
            try {
              return {
                ...(await this.tools.callOf(
                  await this.sessions(),
                  actor,
                  name,
                  args,
                  signal,
                  tokenOf(req),
                  metadata,
                  directMachine,
                  native,
                )),
              };
            } catch (err) {
              if (notBegun(err)) return result(this.tools.restarting(name), true); // (37.3c: its words, not rpc's)
              throw err;
            }
          },
          name: APPS_SERVER,
          at: endpoint(actor),
          instructions,
          unknown: (name) => this.tools.gone(name),
          unlisted: (name) =>
            // (a tool listed by one of its names called by another -- agents_* or actors_*: DESIGN.md, "Agent, not
            // actor"; lighthouse_exec or galaxia_exec ...: shared/names_now.ts -- tools.ts's `call` takes each as the
            // one inside)
            tools.some((t) => t.name !== name && inside(t.name) === inside(name)) ||
            (this.tools.isMachine(name) ? !directMachine : this.tools.isAppTool(name)),
          ...(req.gone ? { gone: req.gone } : {}),
        },
        this.listings,
        this.calls,
      );
      return got !== null ? answer(got, status) : { status, headers: {}, body: Buffer.alloc(0) };
    } catch (err) {
      if (notBegun(err)) return this.refused(req.body);
      return asRoute(err);
    }
  }

  /** (37.3c) A POST to an agent's MCP server Lighthouse refused before it began (`notBegun`): each message answered in
   * MCP's terms (mcp.ts's `refusing`), the tool's words saying to call it again in a few seconds. */
  private refused(body: Buffer): Res {
    const [status, got] = refusing(body, (name) => this.tools.restarting(name));
    return got !== null ? answer(got, status) : { status, headers: {}, body: Buffer.alloc(0) };
  }

  /** POST /api/apps/agent {actor}: what `lighthouse apps` lists for an actor. */
  async agent(req: Req): Promise<Res> {
    const body = jsonBody(req.body);
    try {
      const [actor] = need(body, "actor");
      const rows = await this.sessions();
      await this.runs.check(actor, req, endedOf(rows, actor));
      const got = await this.tools.listed(rows, actor);
      // (worded by the names its launch gave it, as its MCP server lists them: those now, unless its MCP server's last
      // request named them as before the rename to Lighthouse -- a run with no MCP server is launched now)
      const row = rows.find((r) => r.session_id === actor || r.started_as === actor);
      const before = row !== undefined && this.tools.namedBefore.has(String(row.session_id));
      if (before) return answer(got);
      const worded = (v: unknown) => (typeof v === "string" ? nowWorded(v) : v);
      return answer({ ...got, instructions: worded(got.instructions), installed: worded(got.installed) });
    } catch (err) {
      if (err instanceof AppError) return failed(err);
      return asRoute(err);
    }
  }

  /** POST /api/apps/agent/call {actor, tool, args}: a tool called by an actor through `lighthouse apps call`. */
  async agentCall(req: Req): Promise<Res> {
    const body = jsonBody(req.body);
    try {
      const [actor, tool] = need(body, "actor", "tool");
      const rows = await this.sessions();
      await this.runs.check(actor, req, endedOf(rows, actor));
      const given = body.args;
      const args =
        given && typeof given === "object" && !Array.isArray(given) ? (given as Record<string, unknown>) : {};
      return answer(await this.tools.callOf(rows, actor, tool, args, undefined, tokenOf(req)));
    } catch (err) {
      if (err instanceof AppError) return failed(err);
      if (notBegun(err)) return answer(result(this.tools.restarting(String(body.tool ?? "the call")), true)); // (37.3c)
      return asRoute(err);
    }
  }
}

/** When the run of the agent `actor` last ended, as its row says (ms): what a check kept from before is not used
 * (RunTokens' `check`); null for none, or no row. */
function endedOf(rows: readonly Row[], actor: string): number | null {
  const row = rows.find((r) => r.session_id === actor || r.started_as === actor);
  const ended = Number(row?.ended ?? 0);
  return Number.isFinite(ended) && ended > 0 ? ended * 1000 : null;
}

/** MCP's answer to a GET or a DELETE of a server that takes JSON-RPC by POST alone (no stream, no session to end). */
function postOnly(): Res {
  const res = failure(405, "POST JSON-RPC messages");
  res.headers["Allow"] = "POST";
  return res;
}

/** A tool's name as the platform has it inside, whichever of its names it was called by (`unlisted`): an actors_* one
 * agents_* (agents/actor_tools.ts's agentToolNow), a program tool's name now its name inside (`asBefore`). */
const inside = (name: string): string => asBefore(name.replace(/^actors_/, "agents_"));

/** A tool as a run launched before "Agent, not actor" (DESIGN.md) is listed it: an agents_* tool by its name then,
 * actors_* (no app may be named `agents` or `actors`: manifest.schema.json); any other as it is. */
export function namedAsBefore<T extends { name: string }>(t: T): T {
  return t.name.startsWith("agents_") ? { ...t, name: "actors_" + t.name.slice("agents_".length) } : t;
}
