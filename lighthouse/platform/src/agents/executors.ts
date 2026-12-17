// An agent's own executor moved (DESIGN.md, step 25.3: the hover card's picker, Chat's agent section): the system
// tier's
//
//     agents.executor {group, channel, machine, folder}   agent `channel` given its own executor on `machine` (`local`:
//                                         this one, the home's) at `folder` -- placed on that machine first where it
//                                         is not yet (installer/'s `place`: apps.place's, which its caller is not asked
//                                         `manage_apps` for), opened there for the agent alone, in its task, its own
//                                         before closed (relationships/' `moveOwn`) -> the new one's instance
//
// The agent goes on: its machine tools are routed by the executor rule at each call (relationships/access/serving.ts),
// and its stand-ins learn the new folder at their next call (the executor's `at`: DESIGN.md, step 23's follow-ups).
// A refusal by its kind: no such agent of `group` not_found (404), a folder that is not a full path invalid (400), the
// machine unreachable or not listed gone (503: hosted.ts's), the agent layer's by its kind.
import { AppError, type Answer } from "../interfaces/dispatch.ts";
import { toolName, type Manifest } from "@lighthouse/protocol";
import { APPS_SERVER, type AgentsParts, type AgentToolsParts, type LaunchKit, type Row } from "../interfaces/agents.ts";
import { instanceDict, type Instance } from "../interfaces/apps.ts";
import { LOCAL, type MachinesOffered } from "../interfaces/machines.ts";
import { textOf } from "../shared/text.ts";
import { AGENT_STATUS, agentError } from "./errors.ts";

/** The executor that comes with Lighthouse: the app an agent's own executor is a window of (serving.ts's LOCAL_EXECUTOR). */
export const EXECUTOR = "executor";

/** Whether `folder` is a full path: `/...`, or `~`/`~/...` (its user's home on the machine it is on). */
export const fullPath = (folder: string): boolean =>
  folder.startsWith("/") || folder === "~" || folder.startsWith("~/");

/** {group, channel, machine, folder} (module doc) -> the new executor's instance. */
export async function moveExecutor(parts: AgentsParts, a: Row): Promise<Row> {
  const group = textOf(a.group),
    channel = textOf(a.channel),
    machine = textOf(a.machine) || LOCAL,
    folder = textOf(a.folder).trim();
  if (!channel) throw new AppError("channel: which agent?", 400);
  if (!fullPath(folder)) throw new AppError(`${folder || "folder"}: a full path there, please (/... or ~/...)`, 400);
  if (!parts.moveExecutor) throw new AppError("this platform opens no executor for an agent", 404);
  const session = (await parts.agents.call("session", { agent: channel })) as Row | null;
  if (!session || typeof session !== "object" || textOf(session.gatherer) !== group)
    throw new AppError(`${channel}: no such agent in ${group || "the home"}`, 404);
  const where = { machine: machine === LOCAL ? null : machine, folder };
  const cutoff = Date.now() / 1000; // (before the move is asked: what its run did until now alone is "unused")
  let moved: Row;
  try {
    moved = await parts.moveExecutor(session, where);
  } catch (err) {
    // the executor not placed on that machine yet (hosted.ts's 409): placed there, then opened
    if (!(err instanceof AppError && err.status === 409 && where.machine && parts.place)) throw err;
    await parts.place(EXECUTOR, where.machine);
    moved = await parts.moveExecutor(session, where);
  }
  if (mayKeepOwnTools(parts, session) && runs(session) && onAnother(session, moved))
    void putAwayOnceIdle(parts, session, cutoff);
  return moved;
}

/** How often, and how many times, an agent that keeps its harness's own machine tools is asked to end once idle after
 * its executor moved to another machine (`putAwayOnceIdle`): every 5 s, for an hour. */
export const NATIVE_RETRY = { ms: 5000, times: 720 };

const machineOf = (machine: unknown): string =>
  typeof machine === "string" && machine && machine !== LOCAL ? machine : LOCAL;

/** Where the machine tools of the session `s` go (its launch kit's `executor`, agents/tools.ts's): the apps' server,
 * the tools' prefix of its assigned executor's app (relationships/access/serving.ts), and (AgentAPI 11.10)
 * `same_machine` where that executor's window is on the machine its run is on: the home's own for both, or the one
 * client for both (its row's `machine`, step 32.3c2) -- never one another Lighthouse instance runs. Its harness's own
 * tools would then act on the same files and processes (`[agents] machine_tools = "native"`, the agent layer's to
 * read: DESIGN.md, "Step 33", 33.6). Parts that name no window say nothing of its machine. */
export async function executorGiven(
  p: Pick<AgentToolsParts, "executorApp" | "executorWindow" | "elsewhere">,
  executors: readonly Manifest[],
  s: Row,
): Promise<LaunchKit["executor"] | null> {
  const window = await p.executorWindow?.(executors, s);
  const app = window === undefined ? await p.executorApp(executors, s) : (window?.app ?? null);
  if (app === null) return null;
  const same = !!window && machineOf(window.machine) === machineOf(s.machine) && !p.elsewhere?.(window.id);
  return { server: APPS_SERVER, prefix: toolName(app, ""), ...(same ? { same_machine: true } : {}) };
}

/** Whether the agent of `session` may run with its harness's own machine tools (`[agents] machine_tools = "native"`,
 * the default): what its MCP server's last request said (agent_routes.ts), where that request was made by the process
 * its row shows now (heard since it started: `since`) -- else none is known, and it is taken as one that does (its
 * tools must not go on acting on the machine its executor left): no request of it yet, none since this platform
 * restarted, one of a run before (a stale word, never this run's), or a row that says no start. False only where this
 * run's own request said it reaches its machine through its executor. */
function mayKeepOwnTools(parts: AgentsParts, session: Row): boolean {
  const said = parts.keepsOwnTools?.(textOf(session.session_id));
  const since = Number(session.since ?? 0);
  return said === undefined || !since || said.at < since || said.native;
}

/** The process a session's row shows (AgentAPI's SessionRow `pid`, `since`): "" where it says none. */
const processOf = (session: Row): string =>
  session.pid || session.since ? `${String(session.pid ?? "")}:${String(session.since ?? "")}` : "";

/** Whether a process of the agent of `session` runs now, as its row says (AgentAPI's SessionRow): one that does not
 * is launched with what its launch kit says then -- nothing to end. */
const runs = (session: Row | null): session is Row =>
  !!session && !Number(session.ended ?? 0) && !["stopped", "failed"].includes(textOf(session.status));

/** Whether the executor window `window` is on another machine than the run of `session` (its row's `machine`: a
 * client's; none, the home's). */
function onAnother(session: Row, window: Row | { machine?: string }): boolean {
  return machineOf(window.machine) !== machineOf(session.machine);
}

/** (DESIGN.md, "Step 33", 33.6) An agent that may keep its harness's own machine tools, its executor moved to another
 * machine while it runs: its own tools would go on acting on the machine it left, so its process is ended, kept
 * (AgentAPI's `put_away`: shown Idle), and its next message or terminal launches it without them -- its machine
 * reached through its executor from then on. `session`: its row as read before the move; `cutoff`: a moment before the
 * move was asked (seconds), the one `unused_since` of every asking -- so the agent layer, under its own lock, ends
 * only a process started before the move that nothing was typed into since (runner.py's `put_away`), never one
 * launched after it or one its user has taken up again. Mid-turn it is not ended either (`put_away` answers false):
 * asked again every NATIVE_RETRY.ms, NATIVE_RETRY.times at most. Before each asking it is looked at anew, and left
 * alone for good where its row shows another process than at the move or none (ended, stopped, failed: whatever runs
 * after was launched with its executor where it is), where this run's own requests say it reaches its machine through
 * its executor, or where its executor is back on its machine (moved back). */
export async function putAwayOnceIdle(
  parts: AgentsParts,
  session: Row,
  cutoff: number,
  wait: (ms: number) => Promise<void> = (ms) => new Promise((done) => setTimeout(done, ms).unref()),
): Promise<boolean> {
  const agent = textOf(session.session_id);
  const process = processOf(session);
  for (let tries = 0; tries < NATIVE_RETRY.times; tries++) {
    try {
      const now = (await parts.agents.call("session", { agent })) as Row | null;
      if (!runs(now) || processOf(now) !== process || !mayKeepOwnTools(parts, now)) return false;
      const window = await parts.executorFor?.(now);
      if (window && !onAnother(now, window)) return false; // (moved back since)
      if (await parts.agents.call("put_away", { agent, unused_since: cutoff })) {
        parts.say(`agent ${agent}: its executor moved to another machine -- ended, to start without its own tools`);
        return true;
      }
    } catch {
      // (the agent service away a moment: asked again)
    }
    await wait(NATIVE_RETRY.ms);
  }
  return false;
}

type Where = { machine?: string | null; folder?: string | null };

/** What agents/ is handed for an agent's own executor (main.ts, in one line): relationships/' opening one as an agent
 * starts and moving one (`places`), the installer's placing an app on a machine, and (32.3d1) which machines are
 * clients, where a new agent's run goes with its executor (`machines`: machines/' list, its `client`). */
export function executorParts(
  places: {
    ownExecutor(row: Row, where?: Where): Promise<unknown>;
    moveOwn(row: Row, where: Where & { folder: string }): Promise<Instance>;
  },
  installer: { place(app: string, machine: string): Promise<unknown> },
  machines?: Pick<MachinesOffered, "list"> | null,
): Pick<AgentsParts, "ownExecutor" | "moveExecutor" | "place" | "isClient"> {
  return {
    ownExecutor: (session, where) => places.ownExecutor(session, where),
    moveExecutor: async (session, where) => instanceDict(await places.moveOwn(session, where)),
    place: (app, machine) => installer.place(app, machine),
    isClient: (name) => !!machines && machines.list().some((m) => m.name === name && m.client === true),
  };
}

/** Its answer, registered with the gate as agents/' (agents.ts): the agent layer's refusal by its kind. */
export function answers(parts: AgentsParts): Record<string, Answer> {
  return {
    "agents.executor": async (_c, a) => {
      try {
        return await moveExecutor(parts, a);
      } catch (err) {
        if (err instanceof AppError) throw err;
        const e = agentError(err);
        if (e) throw new AppError(e.message, AGENT_STATUS[e.kind] ?? 502);
        throw err;
      }
    },
  };
}
