// (Step 43, I5b) An app's tool calls with several Lighthouse instances of one server (apps.ts's module doc): a call of an
// instance another Lighthouse instance owns is asked of that one whole ("app.tool": its access checked there, as if made
// there), and answered here as the owner's; refused plainly while it is not running. No backend is started here for
// another's (`runsThere`, apps.ts's `backend`).
//
//   callThere(g, there, label, asked)   a call of `there`'s instance -> its result, or an error result saying why not
//   serveTools(g, places, tools)        "app.tool", what another instance asks of one this instance owns, answered
//   runsThere(label, there)             why its backend is not started here
//   galaxiasFor(agents, apps, changed, say)   the Lighthouse instances a platform reads, wired
import { callerAgent, callerDict, toolError, type Caller, type Instance, type ToolResult } from "../interfaces/apps.ts";
import type { AppPlaces } from "../interfaces/apps.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { Galaxias, type Galaxia } from "./galaxias.ts";
import type { Tools } from "./tools.ts";
import type { AgentCalls, Callbacks } from "../interfaces/services.ts";

/** seconds a tool call asked of another Lighthouse instance waits for its answer: what a tool that waits may take
 * (tools.ts's WAITS_CALL_WAIT), and a panel's wait and answer, at most */
export const THERE_WAIT = 700;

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
export async function callThere(g: Galaxias, there: Galaxia, label: string, a: Asked): Promise<ToolResult> {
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
    return toolError(e.kind === "unavailable" ? Galaxias.notRunning(label, there) : `${a.tool} failed: ${e.message}`);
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

/** (module doc) "app.tool" answered: the call made here, of an instance this Lighthouse instance owns. */
export function serveTools(g: Galaxias, tools: Tools, places: () => AppPlaces): void {
  g.serve("app.tool", async (_from, a) => {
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
    return tools.call(inst.app, inst, String(a.tool ?? ""), args, caller, !!a.fromPanel, !!a.reachesAll);
  });
}

/** Why the backend of `there`'s instance is not started here. */
export function runsThere(label: string, there: Galaxia): AppError {
  return new AppError(
    `${label} runs on the Lighthouse instance ${there.name}, which opened it: only that instance runs it` +
      (there.up === false ? ", and it is not running now" : ""),
    409,
    "refused",
  );
}

/** The Lighthouse instances a platform reads (galaxias.ts): what another instance's platform asks of this one answered
 * (the agent service's call back `routed`; "app.tool": `serveTools`), the apps' host told whose each instance is,
 * `changed` told as one comes up or goes. */
export function galaxiasFor(
  agents: AgentCalls & Callbacks,
  apps: { galaxias: Galaxias | null; tools: Tools; places: AppPlaces; tell(i: Instance, m: unknown): void },
  changed: () => void,
  say: (line: string) => void,
): Galaxias {
  const g = new Galaxias(agents, say);
  apps.galaxias = g;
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
