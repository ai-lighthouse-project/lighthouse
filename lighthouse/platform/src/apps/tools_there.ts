// (Step 43, I5b) An app's tool calls with several Lighthouse instances of one server (apps.ts's module doc): a call of an
// instance another Lighthouse instance owns is asked of that one whole ("app.tool": its access checked there, as if made
// there), and answered here as the owner's; refused plainly while it is not running. No backend is started here for
// another's (`runsThere`, apps.ts's `backend`).
//
// (2026-12-15) The owner decides access from its own records alone: the asker's `reachesAll` (its reading of whether
// the caller coordinates its group) is not taken, and the caller's group is the owner's record of it. A caller whose
// session the owner does not know yet (its record not here yet: KNOWN_WAIT seconds waited for it) is refused, saying
// so -- never let in by the asker's word, as a channel no session is would be by the app's access alone. (1.32) An app's
// call (apps.call: a caller naming an `app`) is never carried, and one carried is refused: the owner has no record of
// the app's instance to check it by, and a caller with no agent would otherwise read as the user.
//
//   callThere(g, there, label, asked)   a call of `there`'s instance -> its result, or an error result saying why not
//   serveTools(g, places, tools)        "app.tool", what another instance asks of one this instance owns, answered
//   runsThere(label, there)             why its backend is not started here
//   lighthousesFor(agents, apps, changed, say)   the Lighthouse instances a platform reads, wired
import { callerAgent, callerDict, toolError, type Caller, type Instance, type ToolResult } from "../interfaces/apps.ts";
import type { AppPlaces } from "../interfaces/apps.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { Lighthouses, type Lighthouse } from "./lighthouses.ts";
import { appsHere, type Tools } from "./tools.ts";
import type { AgentCalls, Callbacks } from "../interfaces/services.ts";
import type { Store } from "../shared/store.ts";
import { AppsThere, type Hosted } from "./apps_there.ts";

/** seconds a tool call asked of another Lighthouse instance waits for its answer: what a tool that waits may take
 * (tools.ts's WAITS_CALL_WAIT), and a panel's wait and answer, at most */
export const THERE_WAIT = 700;
/** seconds the owner waits for the session of a caller it does not know yet (module doc): its record on its way from
 * the instance that runs it (an agent launched from another instance has its record here before its first message) */
export const KNOWN_WAIT = 5;
const KNOWN_EVERY = 250; // ms between its reads

/** The group of agent `channel`, as this instance's records have it; KNOWN_WAIT seconds waited for a record not here
 * yet (`wait`: a test's), null: still none. */
async function knownGroup(places: AppPlaces, channel: string, wait = KNOWN_WAIT): Promise<string | null> {
  const end = Date.now() + wait * 1000;
  for (;;) {
    const group = await places.groupOf(channel);
    if (group !== null || Date.now() >= end) return group;
    await new Promise((ok) => setTimeout(ok, KNOWN_EVERY));
  }
}

/** Why a caller this instance does not know is refused, in plain words. */
export function notKnownHere(label: string, channel: string, here: Lighthouse | null): string {
  const where = here ? `the Lighthouse instance ${here.name}` : "the Lighthouse instance that runs it";
  return (
    `you may not use this ${label} yet: it runs on ${where}, which does not know your agent (${channel}) yet -- its ` +
    "record has not reached that instance. Try again in a few seconds."
  );
}

/** A tool call as apps.ts's `call` was given it. */
export interface Asked {
  app: string;
  instance: Instance;
  tool: string;
  args: Record<string, unknown>;
  caller: Caller;
  fromPanel: boolean;
  reachesAll: boolean;
}

/** (module doc) A call of an instance the Lighthouse instance `there` owns, asked of it whole. */
export async function callThere(g: Lighthouses, there: Lighthouse, label: string, a: Asked): Promise<ToolResult> {
  try {
    const got = (await g.ask(
      there.id,
      "app.tool",
      {
        app: a.app,
        group: a.instance.gatherer,
        instance: a.instance.id,
        tool: a.tool,
        args: a.args,
        caller: callerDict(a.caller),
        fromPanel: a.fromPanel,
        reachesAll: a.reachesAll,
      },
      THERE_WAIT,
    )) as ToolResult | null;
    return { content: [...(got?.content ?? [])], isError: !!got?.isError };
  } catch (err) {
    const e = err as AppError;
    return toolError(e.kind === "unavailable" ? Lighthouses.notRunning(label, there) : `${a.tool} failed: ${e.message}`);
  }
}

/** A caller as its JSON said it (callerDict's). */
function callerOf(c: Record<string, unknown>): Caller {
  return {
    channel: callerAgent(c),
    gatherer: (c.gatherer as string | null) ?? null,
    harness: (c.harness as string | null) ?? null,
    folder: (c.folder as string | null) ?? null,
    ...(c.panel ? { panel: String(c.panel) } : {}),
    ...(c.call ? { call: String(c.call) } : {}),
  };
}

/** (module doc) "app.tool" answered: the call made here, of an instance this Lighthouse instance owns, its caller's
 * access decided by this instance's own records. `knownWait`: seconds a caller not known yet is waited for (a test's). */
export function serveTools(g: Lighthouses, tools: Tools, places: () => AppPlaces, knownWait = KNOWN_WAIT): void {
  g.serve("app.tool", async (_from, a) => {
    const said = (a.caller ?? {}) as Record<string, unknown>;
    if (said.app || said.app_instance)
      return toolError(appsHere(tools.labelOf(String(a.app ?? "")), g.own ? (g.lighthouse(g.own)?.name ?? "") : ""));
    const id = String(a.instance ?? "");
    let inst: Instance;
    try {
      inst = await places().find(String(a.group ?? ""), id, String(a.app ?? ""));
    } catch (err) {
      const held = places().get(id); // (moved to another group, its record not read here yet)
      if (!held) throw err;
      inst = held;
    }
    if (g.elsewhere(inst.id)) throw new AppError(`${inst.id}: not this Lighthouse instance's`, 409);
    const args = (a.args ?? {}) as Record<string, unknown>;
    const caller = callerOf((a.caller ?? {}) as Record<string, unknown>);
    if (caller.channel) {
      const group = await knownGroup(places(), caller.channel, knownWait);
      if (group === null)
        return toolError(notKnownHere(tools.labelOf(inst.app), caller.channel, g.own ? g.lighthouse(g.own) : null));
      caller.gatherer = group; // (its group as recorded here, not as the asker said)
    }
    // (`reachesAll`, the asker's word, not taken: whether it coordinates the instance's group is this one's to read)
    try {
      return await tools.call(inst.app, inst, String(a.tool ?? ""), args, caller, !!a.fromPanel, false);
    } catch (err) {
      // (2026-12-15) its refusal as the asker's result, in its words -- an app no longer hosted here among them
      if (err instanceof AppError) return toolError(err.message);
      throw err;
    }
  });
}

/** Why the backend of `there`'s instance is not started here. */
export function runsThere(label: string, there: Lighthouse): AppError {
  return new AppError(
    `${label} runs on the Lighthouse instance ${there.name}, which opened it: only that instance runs it` +
      (there.up === false ? ", and it is not running now" : ""),
    409,
    "refused",
  );
}

/** The Lighthouse instances a platform reads (lighthouses.ts): what another instance's platform asks of this one answered
 * (the agent service's call back `routed`; "app.tool": `serveTools`), the apps' host told whose each instance is,
 * `changed` told as one comes up or goes. */
export function lighthousesFor(
  agents: AgentCalls & Callbacks,
  apps: {
    lighthouses: Lighthouses | null;
    tools: Tools;
    places: AppPlaces;
    tell(i: Instance, m: unknown): void;
    o: { store: Store };
    hostedApps: ReturnType<Hosted>;
  },
  changed: () => void,
  say: (line: string) => void,
): Lighthouses {
  const g = new Lighthouses(agents, say);
  apps.lighthouses = g;
  g.apps = new AppsThere(apps.o.store, g, () => apps.hostedApps, say); // (2026-12-15: the apps each one hosts)
  serveTools(g, apps.tools, () => apps.places); // (the places main.ts gives the host, once it has)
  agents.answer("application", {
    routed: (a) => g.routed(String(a.frm ?? ""), String(a.op ?? ""), (a.args ?? {}) as Record<string, unknown>),
    instances_changed: () => void g.read(), // (one joined, stopped, went down or came back: read again)
  });
  g.changed = () => {
    changed();
    for (const i of apps.places.all()) // (I5b-2: each open panel of another's told whether its owner runs)
      if (g.elsewhere(i.id)) apps.tell(i, { ag: "instance", name: i.name, attached: apps.places.agentsOf(i.id) });
  };
  return g;
}
