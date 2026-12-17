// (1.14, DESIGN.md step 37.2) The system capability `coordinate`: what an app answering agents' own tools -- the lighthouse
// app (apps/lighthouse): apps_list, apps_help, apps_mine, apps_call, platform_ls, and `lighthouse actors`' list operations --
// asks the platform for the agent whose call it answers. That agent is the one whose tool call the gateway handed the
// app with the id `call` (agents/tools.ts's `forCall`), while that call is answered: never one the app names, nor one
// whose call is over. Who may use what, whom an agent reaches and names, and the list's folders stay the platform's
// (relationships/'): the app reads them here and says them in its tools' words.
//
//     agents.told      the apps agents are told of, as listed, and those this agent is given by name (tools.ts's `told`)
//     access.usable    the instances it may use now, why, and who else is in each one's task (`usableOf`)
//     tools.call_as    a tool called as it would call it itself: routed and checked as its own (`callAs`) -- never
//                      lighthouse_exec, nor a tool of the asking app's own
//     tree.ls          one place of the list as it sees it (relationships/commands/ls.ts: platform_ls, `lighthouse ls`)
//     actors.list_op   one of `lighthouse actors`' list operations as it asks it (commands/actors.ts's `answer`)
//     (37.3a) actors.call_as, grants.*, watches.*, subagents.*   coordination's: coordinate.ts
import { paneHref } from "@lighthouse/protocol";
import type { AgentTools } from "./tools.ts";
import { Coordinate } from "./coordinate.ts";
import type { Grants } from "./grants.ts";
import { AG_TOOL_NAMES } from "./told.ts";
import { actorOf, type Row } from "../interfaces/agents.ts";
import { AppError, type Answer, type CallContext } from "../interfaces/dispatch.ts";
import type { AppInstances, Instance } from "../interfaces/apps.ts";
import { textOf } from "../shared/text.ts";

/** The part that answers the `coordinate` calls (connections/dispatch/answered_by.ts). */
export const FOR_APPS = "for_apps";

/** The platform's own tools' names, which no app's tool named as written may have (installer/finding.ts): its own
 * (lighthouse_exec) and the agent calls (`agentCalls`: actors_send, ...). */
export function coreToolNames(agentCalls: readonly string[]): string[] {
  return [...AG_TOOL_NAMES, ...agentCalls];
}

/** The list operations of `lighthouse actors` an app may ask for its agent (commands/actors.ts's OWN and `folders`). */
export const LIST_OPS = ["folders", "folder", "move", "save", "unsave", "alone"];

/** (2026-12-15) Where an app or an instance runs, with several Lighthouse instances (apps/' instances). */
export type Where = Pick<AppInstances, "elsewhere" | "hostedBy" | "newerApps">;

const placed = (w: { name: string; machine?: string }) => ({ name: w.name, machine: w.machine ?? "" });

/** (2026-12-15) What an agent is told of the apps (agents.told) and the instances it may use (access.usable), with
 * where each runs, where some only another Lighthouse instance hosts (apps/apps_there.ts): each such app its `on`
 * (the instances that host it), `newer` those not offered here (asking a newer protocol), and an instance another
 * owns its `on` -- the lighthouse app's apps_list, apps_help and apps_mine say so. One hosted here, and a whole home's
 * every one: as before. */
export function toldWhere(told: Record<string, unknown>, where: Where): Record<string, unknown> {
  const apps = ((told.apps ?? []) as Row[]).map((m) => {
    const on = where.hostedBy?.(String(m.name)) ?? [];
    return on.length ? { ...m, on: on.map(placed) } : m;
  });
  const newer = (where.newerApps?.() ?? []).map((x) => ({
    name: x.app,
    label: x.label,
    on: [placed(x.on)],
    why: x.why,
  }));
  return { ...told, apps, ...(newer.length ? { newer } : {}) };
}

export function usableWhere(usable: Record<string, unknown>, where: Where): Record<string, unknown> {
  const instances = ((usable.instances ?? []) as Row[]).map((i) => {
    const owner = where.elsewhere?.(String(i.id)) ?? null;
    return owner ? { ...i, on: placed(owner) } : i;
  });
  return { ...usable, instances };
}

/** What the coordinate calls ask of the rest of the platform. */
export interface ForAppsParts {
  tools: AgentTools;
  /** (2026-12-15) where apps and instances run (`toldWhere`); none: all here */
  where?: Where;
  openApp(app: string, group: string, folder: string | null, by: string): Promise<Instance>;
  /** one place of the list, as the actor sees it (platform_ls) */
  treeText(actor: string, at: string): Promise<string>;
  /** one of `lighthouse actors`' list operations, as the actor asks it */
  listOp(actor: string, op: string, body: Row): Promise<Row>;
  /** (37.3a) the grants to act once a call is over (grants.ts) */
  grants: Grants;
  /** (37.3a) whether the user touched the agent `channel` */
  touched(channel: string): boolean;
}

const isDict = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** The list's refusal (a ValueError's or a FolderError's) or the agent layer's, as the asking app's: its words. */
function said<T>(work: () => Promise<T>): Promise<T> {
  return work().catch((err: unknown) => {
    const e = err as { name?: string; message?: string };
    if (err instanceof AppError) throw err;
    if (["ValueError", "FolderError", "RpcError", "Refused", "AgentAPIError"].includes(String(e?.name)))
      throw new AppError(String(e.message ?? ""));
    throw err;
  });
}

/** The `coordinate` calls, answered for the gate: `actors` the list's own `lighthouse actors` (relationships/'). */
export function forApps(
  tools: AgentTools,
  actors: {
    treeText(actor: string, at: string): Promise<string>;
    answer(actor: string, op: string, body: Row): Promise<Row>;
  },
  grants: Grants,
  touched: (channel: string) => boolean,
  instances: Pick<AppInstances, "open"> & Where,
): Record<string, Answer> {
  return new ForApps({
    tools,
    where: instances,
    openApp: (app, group, folder, by) => instances.open(app, group, folder, {}, by),
    treeText: (actor, at) => actors.treeText(actor, at),
    listOp: (actor, op, body) => actors.answer(actor, op, body),
    grants,
    touched,
  }).answers();
}

export class ForApps {
  private p: ForAppsParts;

  constructor(parts: ForAppsParts) {
    this.p = parts;
  }

  /** The agent whose call `args.call` names, of the calling app's own tools, being answered now. */
  private row(c: CallContext, args: Record<string, unknown>): Row {
    return this.p.tools.forCall(textOf(args.call), c.who.name);
  }

  private async openApp(row: Row, name: string): Promise<Row> {
    const app = this.p.tools.on().find((m) => m.name === name);
    if (!app || !app.panel || app.slot !== "panel")
      throw new AppError(`${name || "(none)"}: no app panel to open`, 404);
    const group = textOf(row.gatherer);
    if (!group) throw new AppError("No group to open this app in");
    const instance = await this.p.openApp(name, group, textOf(row.cwd) || null, textOf(row.session_id));
    return { id: instance.id, app: name, folder: instance.folder, link: paneHref(name, instance.id) };
  }

  answers(): Record<string, Answer> {
    const coordinate = new Coordinate({
      forCall: (call, app) => this.p.tools.forCall(call, app),
      asAgent: (row, op, args, signal) => this.p.tools.asAgent(row, op, args, signal),
      began: (call, app, what) => this.p.tools.began(call, app, what),
      askService: (op, args) => this.p.tools.askService(op, args),
      grants: this.p.grants,
      touched: (channel) => this.p.touched(channel),
    });
    return {
      ...Object.fromEntries(
        Object.entries(coordinate.answers()).map(([name, fn]) => [
          name,
          (c: CallContext, a: Record<string, unknown>) => said(() => Promise.resolve(fn(c, a))),
        ]),
      ),
      "agents.told": async (c, a) => toldWhere(await this.p.tools.told(this.row(c, a)), this.p.where ?? {}),
      "access.usable": async (c, a) => usableWhere(await this.p.tools.usableOf(this.row(c, a)), this.p.where ?? {}),
      "apps.open_as": (c, a) => {
        const row = this.row(c, a);
        return said(() => this.openApp(row, textOf(a.app).trim()));
      },
      "tools.call_as": (c, a) => {
        const row = this.row(c, a);
        const given = isDict(a.args) ? a.args : {};
        return this.p.tools.callAs(row, c.who.name, textOf(a.tool).trim(), given, c.signal);
      },
      "tree.ls": (c, a) => {
        const row = this.row(c, a);
        return said(() => this.p.treeText(actorOf(row), textOf(a.path)));
      },
      "actors.list_op": (c, a) => {
        const row = this.row(c, a);
        const op = textOf(a.op);
        if (!LIST_OPS.includes(op))
          throw new AppError(`${op || "(none)"}: not one of the list's operations (${LIST_OPS.join(", ")})`);
        return said(() => this.p.listOp(actorOf(row), op, isDict(a.args) ? a.args : {}));
      },
    };
  }
}
