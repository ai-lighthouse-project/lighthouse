// Agents started from the platform, and one never started forgotten -- each through AgentAPI, answered as the page
// reads it: a session's row as the agent layer's table has it (the Python server's application_layer/server/apps/
// organize.py's `start` and `coordinator`, api/sessions.py's routes, rule by rule):
//
//     agents.create, POST /api/sessions   {group | gatherer, cwd?, permission_mode?, harness?, model?, alone?, machine?,
//                                         folder?, commands_on?}: a new actor (AgentAPI's start; no harness named, the home's
//                                         default) -> its session; one whose harness has a machine part (Started's
//                                         `machine`) with its own executor (step 25), opened -- on `machine` (none:
//                                         this one) at `folder` (none: its folder here; on another machine `~/<its
//                                         last part>`) -- in its task, before it answers; not opened on the machine
//                                         named, the new actor forgotten and the start refused. (32.3d1) `machine` a
//                                         client (machines.list's `client`): its run there too, in that folder there
//                                         (the agent layer asks the client then: its refusal said as it is); a plain
//                                         machine (ssh, container): its executor alone there, its run here. (34b)
//                                         `commands_on`: its executor's instance apart from where it runs
//     agents.coordinator                  {over | gatherer, cwd?, harness?}: the coordinator agent over a node of the
//                                         list, started (with no message yet) if it has none (relationships/' coordinators)
//                                         -> its session
//     POST /api/discard                   {session_id}: one that never started -- no process of it running, no
//                                         conversation of it in its gatherer -- forgotten (AgentAPI's discard) -> {}
//
// A call's mistake (a ValueError's) is invalid (400); the list's refusal (a FolderError's) refused (403); the agent
// layer's refusal by its kind (organize.py's `_call`, calls.py's `serve`). A route's: the agent layer's refusal 400
// {error, ...its details}, a ValueError's 400 {error} (api/common.py's Errors).
import { AppError, type Answer, type CallContext } from "../interfaces/dispatch.ts";
import type { AgentsParts } from "../interfaces/agents.ts";
import type { Req, Routes } from "../interfaces/http.ts";
import { answer, HttpError, jsonBody } from "../shared/http_answers.ts";
import { AGENT_STATUS, agentError } from "./errors.ts";
import { EXECUTOR, fullPath } from "./executors.ts";
import { LOCAL } from "../interfaces/machines.ts";
import { asText } from "../shared/text.ts";
import { ArgumentError, textOrNone, truthy } from "../shared/arguments.ts";
import { lastPartOn } from "../shared/folders_there.ts";
import { PEER_PREFIX } from "../shared/peer_launch.ts";

type Row = Record<string, unknown>;

// The launcher can display the session while its executor opens. Tool assembly and discard need it settled.
const openingExecutors = new Map<string, Promise<void>>();
export function executorOpening(agent: string): Promise<void> | undefined {
  return openingExecutors.get(agent);
}

/** {gatherer, cwd?, permission_mode?, harness?, model?, alone?, machine?, folder?, commands_on?}: a new session (on the harness
 * named; none, the home's default: [start] harness, else Claude Code) -> the session. `alone`: an actor on its own from
 * its start, run under `gatherer`. Its own executor opened first, where its harness has a machine part (step 25): its
 * first message, which launches it, finds it there -- on `machine` (none, or `local`: this one) at `folder` (a full
 * path there; none: its folder here, `~/<its last part>` on another machine). One that can't be on the machine named (a
 * harness with no machine part, the machine unreachable or not listed): the new actor forgotten -- it never started --
 * and the start refused, why said. (32.3d1) A client named (`isClient`: one that joined this home) takes its run too, in that
 * folder there: the StartSpec's `machine`, the agent layer asking the client then (its window, its commit, the folder,
 * made where it is not) and refusing in plain words -- passed on as it is, never a start on this machine instead; its
 * executor opened at the folder the client resolved. A backend-only client (DESIGN.md "Step 32") keeps its run here,
 * its executor there. (Step 34b) `commands_on`, the "+"'s "Its commands on" where it is not where the agent runs: its
 * executor on that instance -- this home's own (`local`) at `cwd` here, another at `~/<cwd's last part>` there (placed
 * first) -- its run where `machine` says (a full client), else here; beside a `machine` that is no full client,
 * refused before anything starts: that `machine` names where its commands run already. (1.28) `commands_folder`: the
 * folder there its commands' executor opens at (a full path there), with `commands_on`; none: as before. */
export async function start(parts: AgentsParts, body: Row, fromLauncher = false): Promise<unknown> {
  const { initial_folder, ...launch } = body;
  // (1.28) commands_folder is checked on every branch, before any routing: with commands_on naming another instance
  // only, a full path, and refused where it has no meaning (a peer launch runs everything on the one Lighthouse; a
  // commands_on of This Mac keeps its commands at the agent's own folder)
  const commandsFolderIn = truthy(body.commands_folder) ? asText(body.commands_folder).trim() : null;
  const commandsNamedIn = truthy(body.commands_on) ? asText(body.commands_on).trim() : "";
  if (commandsFolderIn !== null) {
    if (!commandsNamedIn)
      throw new ArgumentError(
        "commands_folder: a folder for the commands' executor, with commands_on naming its machine",
      );
    if (!fullPath(commandsFolderIn))
      throw new ArgumentError(`${commandsFolderIn}: a full path there, please (/... or ~/...)`);
    if (commandsNamedIn === LOCAL)
      throw new ArgumentError(
        "commands_folder: its commands run at the agent's own folder here (commands_on local): name another machine, or drop it",
      );
  }
  // a launch another Lighthouse takes (the shared peer discriminator: `lighthouse:<id>`) runs its commands there: refused
  // here, before the peer callback is ever invoked
  const machineIn = truthy(body.machine) ? asText(body.machine).trim() : "";
  if (commandsFolderIn !== null && machineIn.startsWith(PEER_PREFIX))
    throw new ArgumentError(
      "commands_folder: a launch on another Lighthouse runs its commands there -- drop commands_folder",
    );
  const peer = await parts.launchAgentThere?.(launch);
  if (peer) return peer;
  const named = truthy(body.machine) ? asText(body.machine).trim() : "";
  const machine = named && named !== LOCAL ? named : null;
  const folder = truthy(body.folder) ? asText(body.folder).trim() : null;
  if (folder !== null && !fullPath(folder))
    throw new ArgumentError(`${folder}: a full path there, please (/... or ~/...)`);
  const here = truthy(body.cwd) ? asText(body.cwd) : "";
  const client = machine !== null && !!parts.isClient?.(machine); // (its run there too)
  const commandsNamed = truthy(body.commands_on) ? asText(body.commands_on).trim() : "";
  // (1.28) the folder there its commands' executor opens at, with `commands_on` -- the one a start box's Browse… picked
  const commandsFolder = commandsFolderIn;
  if (commandsNamed && machine !== null && !client)
    throw new ArgumentError(
      `${machine} is a backend-only client: an agent runs on this Lighthouse or a full client, and only its commands ` +
        `run on ${machine} -- name that alone (as where its commands run), or a full client as where it runs`,
    );
  // where its executor opens: the instance named for its commands (null: this home's own), else where it runs -- a
  // plain machine named: that machine, as before 34b
  const commandsOn = commandsNamed ? (commandsNamed === LOCAL ? null : commandsNamed) : machine;
  const spec = {
    group: truthy(body.gatherer) ? asText(body.gatherer) : "",
    cwd: client ? (folder ?? lastPartOn(here)) : here,
    harness: truthy(body.harness) ? asText(body.harness) : "", // (none named: the home's default)
    model: textOrNone(body, "model"),
    name: null,
    permission_mode: truthy(body.permission_mode) ? asText(body.permission_mode) : "auto",
    driver: "terminal",
    message: null,
    role: null,
    alone: truthy(body.alone),
    contributions: null,
    ...(client ? { machine } : {}),
  };
  const started = (await parts.agents.call("start", { spec })) as Row;
  const session = await parts.agents.call("session", { agent: started.agent });
  if (!session || typeof session !== "object") return session;
  const row = session as Row;
  if (commandsOn === null) {
    // (its run here, or (34b) on a client with its commands here: at its folder here, never the client's)
    if (started.machine === true) {
      const opening = openExecutor(parts, row, null, client ? here || null : folder);
      if (fromLauncher && !client) {
        const id = asText(row.session_id);
        openingExecutors.set(id, opening);
        void opening.finally(() => openingExecutors.delete(id));
      } else await opening;
    }
    const initialFiling =
      fromLauncher && machine === null && typeof initial_folder === "string"
        ? parts.initialFiling?.(row, initial_folder)
        : undefined;
    return initialFiling ? { ...row, initial_filing: initialFiling } : session;
  }
  try {
    if (started.machine !== true)
      throw new ArgumentError(`${asText(row.harness) || "its harness"} runs its commands on this machine only`);
    const at =
      commandsFolder !== null
        ? commandsFolder // (1.28: the folder the start box's Browse… picked, there)
        : client && commandsOn === machine
          ? asText(row.cwd) // (where its run is: the folder the client resolved)
          : client
            ? lastPartOn(here || asText(row.cwd)) // (34b: its run on a client, its commands on another instance)
            : (folder ?? lastPartOn(asText(row.cwd)));
    await openThere(parts, row, commandsOn, at);
  } catch (err) {
    await parts.agents.call("discard", { agent: started.agent }).catch(() => {}); // (never started: nothing kept)
    throw err;
  }
  return session;
}

/** The new agent of `session` given its own executor on `machine` (another than this one) at `folder` there: the
 * executor placed on that machine first where it is not yet (hosted.ts's 409), as agents.executor does
 * (executors.ts's moveExecutor). Thrown: why it could not be. */
async function openThere(parts: AgentsParts, session: Row, machine: string, folder: string): Promise<void> {
  if (!parts.ownExecutor) throw new AppError("this platform opens no executor for an agent", 404);
  const where = { machine, folder };
  let window: unknown;
  try {
    window = await parts.ownExecutor(session, where);
  } catch (err) {
    if (!(err instanceof AppError && err.status === 409 && parts.place)) throw err;
    await parts.place(EXECUTOR, machine);
    window = await parts.ownExecutor(session, where);
  }
  if (window === null || window === undefined)
    throw new AppError(`${asText(session.session_id) || "the agent"}: no executor to open for it here`, 404);
}

/** (step 25) The new agent of `session` ({gatherer, session_id, cwd}: its row) given its own executor -- for one whose
 * harness has a machine part (AgentAPI's Started `machine`, the caller's to know): the Local executor's window on
 * `machine` (none: This Mac) at `folder` (none: the agent's folder), for it alone, in its task (relationships/'
 * `ownExecutor`). Awaited before the agent's first message, which launches it with its executor. One that does not
 * open is said; the agent runs its own tools then. */
export async function openExecutor(
  parts: AgentsParts,
  session: Row,
  machine: string | null = null,
  folder: string | null = null,
): Promise<void> {
  if (!parts.ownExecutor) return;
  try {
    await parts.ownExecutor(session, { machine, folder });
  } catch (err) {
    parts.say(`${String(session.session_id)}: its executor did not open: ${(err as Error)?.message ?? String(err)}`);
  }
}

/** {over | gatherer, cwd?, harness?}: the coordinator agent over the node `over` ("all", "groups:<id>",
 * "group:<name>", "folder:<id>"; `gatherer`, a group's name: that group), started (with no message yet) if it has none
 * -> the session. */
export function coordinator(parts: AgentsParts, body: Row): Promise<Row> {
  const over = truthy(body.over) ? body.over : truthy(body.gatherer) ? body.gatherer : "";
  return parts.coordinator(asText(over), textOrNone(body, "cwd"), textOrNone(body, "harness"));
}

/** A route's body from a call's arguments: each given, under its route's name where it has another (`_set`). */
function renamed(a: Row, names: Record<string, string>): Row {
  const out: Row = {};
  for (const [k, v] of Object.entries(a)) if (v !== null && v !== undefined) out[names[k] ?? k] = v;
  return out;
}

/** A call of the system tier (organize.py's `_call`): a caller's mistake (a ValueError's) invalid, 400; the agent
 * layer's refusal -- and the list's, relationships/' coordinators' (a Refused of the agent layer's kind) -- by its
 * kind. */
function call(fn: (a: Row, c: CallContext) => unknown): Answer {
  return async (c, a) => {
    try {
      return await fn(a, c);
    } catch (err) {
      if (err instanceof AppError) throw err;
      const e = agentError(err);
      if (e) throw new AppError(e.message, AGENT_STATUS[e.kind] ?? 502);
      if ((err as Error)?.name === "ValueError") throw new AppError((err as Error).message, 400);
      throw err;
    }
  };
}

/** A route of the platform's own origin (api/common.py's Errors): its body a JSON object, its answer JSON; the agent
 * layer's refusal 400 {error, ...its details}; a caller's mistake (a ValueError's) 400 {error}; any other failure 500.
 * */
function route(fn: (body: Row) => unknown) {
  return async (req: Req) => {
    const body = jsonBody(req.body);
    try {
      return answer(await fn(body));
    } catch (err) {
      const e = agentError(err);
      if (e) throw new HttpError(400, e.message, e.details);
      if ((err as Error)?.name === "ValueError") throw new HttpError(400, (err as Error).message);
      throw err;
    }
  };
}

export function answers(parts: AgentsParts): Record<string, Answer> {
  return {
    "agents.create": call((a, c) =>
      start(parts, renamed(a, { group: "gatherer" }), c.who.firstParty && c.who.name === "launcher"),
    ),
    "agents.coordinator": call((a) => coordinator(parts, a)),
  };
}

export function addRoutes(parts: AgentsParts, routes: Routes, owner: string): void {
  routes.add(
    "POST",
    "/api/sessions",
    route((body) => start(parts, body)),
    owner,
  );
  routes.add(
    "POST",
    "/api/discard",
    route(async (body) => {
      await parts.agents.call("discard", { agent: truthy(body.session_id) ? asText(body.session_id) : "" });
      return {};
    }),
    owner,
  );
}
