// An app's instances as callers ask for them (application_layer/server/apps/organize.py's open_app, close_app,
// rename_app, sleep_app; api/apps.py's /api/apps/open, close, rename, attach, detach; apps/calls.py's agents.attached,
// attach, detach, instances.list, instances.close, `instance_named`, `instance_of`), and what apps/ asks of them
// (`AppPlaces`: the instance a call is bound to, who is attached, who may use it):
//
//     apps.open {app, group, folder?, args?, channel?, reuse?}   POST /api/apps/open {app, gatherer, ...}: the app's
//                         instance for the group (and folder, for an app with one per folder or checkout): the open
//                         one, or a new one -- `reuse`, for an app with any number, one open at that folder and in no
//                         task, if there is one (`reusable`: an agent's call of a group's app takes the same,
//                         agents/tools.ts) -> the instance; with `channel` (an actor's), only opened: no agent is put
//                         with an app (DESIGN.md step 44). `gatherer` "": the home's own.
//                         `alone` (step 31, provisional): a new one on its own, in a group of one of its own -- no
//                         group's, `gatherer` unread (instances.ts's openAlone)
//     apps.close {group, id}       POST /api/apps/close {gatherer, instance}: closed -- its agents detached, its backend
//                         told -- and out of its task
//     apps.rename {group, id, name}   POST /api/apps/rename: named by the user ("" takes the name back) -> it
//     apps.sleep {group, id}       put to sleep, its task closed: what runs for it let go of, kept open, in its task
//     POST /api/apps/attach, detach {gatherer, instance, channel}   refused (409, DESIGN.md step 44): an app's agents
//                         are the ones it makes, and every agent of the group may use it
//     agents.attached, attach, detach   an instance's own call: its agents (its own). attach {channel} of an agent of the
//                         instance's group: answered, nothing recorded -- the agent may use every instance of its
//                         group already, so no task is formed (an app written before step 44, Slack's panel's toAgent,
//                         attaches before it sends); detach {channel} likewise, but of the app's own agent: refused
//                         (409), its agents going with it; either of another group's agent: refused (403)
//     instances.list, close        the app's open instances, in every group; the instance ended by its own app, closed
//                         as the user closes one
//
// A route answers an AppError {error} with its status (400 for one outside 400-599); a call, with its kind.
import type { Bound, CallContext, Calls, Instances as GateInstances } from "../../interfaces/dispatch.ts";
import { AppError } from "../../interfaces/dispatch.ts";
import type { Req, Routes } from "../../interfaces/http.ts";
import type { Instance } from "../../interfaces/relationships.ts";
import { answer, failure, HttpError, jsonBody } from "../../shared/http_answers.ts";
import { truthy } from "../../shared/arguments.ts";
import { textOf } from "../../shared/text.ts";
import type { Access } from "./access.ts";
import type { Row } from "../agent_calls.ts";
import type { AppPolicy } from "./placing.ts";
import { HOME_GROUP as HOME, instanceDict, type AppInstances as Instances } from "../../interfaces/apps.ts";
import type { TaskLinks } from "./task_links.ts";
import { appItem, type Tasks } from "../tasks.ts";
import type { OwnAgents } from "../apps_seen.ts";
import { MOVABLE } from "../../shared/files_machines.ts";

/** (DESIGN.md step 44) What a refusal to put an agent with an app, or take one from it, says after its app's name. */
export const OWN_ONLY = "every agent of the group may use it, and none is added to it or taken from it";

export const PART = "relationships";

export type Deps = {
  instances: Instances;
  links: TaskLinks;
  access: Access;
  tasks: Tasks;
  policy: AppPolicy;
  now: () => number;
  /** an app's own agents (own_agents): an app's detach of its own refused */
  own: OwnAgents;
  openThere?(body: Row): Promise<Row | null>;
};

/** The keys a body must give, each a string not empty: AppError "<keys>: required" else (organize.py's `_need`). */
function need(body: Row, ...keys: string[]): string[] {
  const missing = keys.filter((k) => typeof body[k] !== "string" || !body[k]);
  if (missing.length) throw new AppError(`${missing.join(", ")}: required`);
  return keys.map((k) => body[k] as string);
}

export class Answers {
  private d: Deps;

  constructor(d: Deps) {
    this.d = d;
  }

  /** {app, gatherer, folder?, args?, channel?, reuse?} (module doc) -> the instance. */
  async open(body: Row): Promise<Row> {
    const peer = await this.d.openThere?.(body);
    if (peer) return peer;
    const [name] = need(body, "app");
    const group = textOf(body.gatherer);
    const folder = (body.folder as string) || null;
    const args = (body.args as Row) && typeof body.args === "object" ? (body.args as Row) : {};
    const machine = typeof body.machine === "string" && body.machine ? body.machine : null; // (step 23: another machine)
    if (truthy(body.alone)) return instanceDict(await this.d.instances.openAlone(name, folder, args, "user", machine));
    let i: Instance | null = body.reuse && folder ? await this.reusable(group, name, folder) : null;
    if (i === null) i = await this.d.instances.open(name, group, folder, args, "user", machine);
    return instanceDict(i); // (DESIGN.md step 44: opened for an actor, it is only opened -- no agent joins an app)
  }

  /** An instance of app `name` -- one with any number (`instances = "many"`) -- open in `group` at `folder` (null: one
   * with none) and in no task: the one a caller that would open one there takes instead -- the page's `reuse`, an
   * agent's call of a group's app (agents/tools.ts's `resolve`; access.py's `reusable`); null: none, or an app whose own
   * `instances` rule finds the one open there (instances.ts's `open`). AppError 404: no such app. */
  async reusable(group: string, name: string, folder: string | null): Promise<Instance | null> {
    const m = this.d.instances.app(name);
    if (!m) throw new AppError(`${name}: no such app`, 404);
    if (m.instances !== "many") return null; // (its own rule finds the one open there, if any)
    const where = this.d.instances.folder(folder);
    for (const i of await this.d.instances.instancesOf(group, name))
      if (i.folder === where && this.d.tasks.taskOf(group, appItem(i.id)) === null) return i;
    return null;
  }

  /** {gatherer, instance}: the instance closed and out of its task; `gatherer` "": the home's own, in no task. */
  async close(body: Row): Promise<void> {
    const [instance] = need(body, "instance");
    const group = textOf(body.gatherer);
    await this.d.instances.closeInstance(group, instance);
    if (group) this.d.links.closed(group, instance);
  }

  /** {gatherer, instance, name} -> the instance, named. */
  async rename(body: Row): Promise<Row> {
    const [group, instance] = need(body, "gatherer", "instance");
    if (typeof (body.name ?? "") !== "string") throw new AppError("name: a string");
    return instanceDict(await this.d.instances.rename(group, instance, body.name || ""));
  }

  async sleep(body: Row): Promise<void> {
    const [group, instance] = need(body, "gatherer", "instance");
    await this.d.instances.sleep(group, instance);
  }

  /** The reader's attaching (POST /api/apps/attach), or an app's (agents.attach): refused (DESIGN.md step 44) -- an
   * app's agents are the ones it makes (its [[agents]], agents.start), and every agent of the group may use it. */
  async attach(group: string, instance: string): Promise<void> {
    const i = await this.d.instances.instance(group, instance);
    throw new AppError(
      `${this.d.instances.app(i.app)?.label ?? i.app}'s agents are the ones it makes: ${OWN_ONLY}`,
      409,
    );
  }

  /** The reader's detaching, or an app's (agents.detach): refused as `attach` is -- an app's own agent goes with it. */
  async detach(group: string, instance: string): Promise<void> {
    const i = await this.d.instances.instance(group, instance);
    throw new AppError(
      `${this.d.instances.app(i.app)?.label ?? i.app}'s agents are the ones it makes: ${OWN_ONLY}`,
      409,
    );
  }

  /** An app's own agents.attach (`detach`: agents.detach) of agent `channel`, for its instance `i` (module doc): of the
   * instance's group, answered and nothing recorded -- detach of the app's own agent refused as the reader's is; of
   * another group, refused. */
  async appAttach(i: Bound, channel: unknown, detach = false): Promise<null> {
    const ch = textOf(channel).trim();
    if (!ch) throw new AppError("channel: required");
    if (i.gatherer === HOME) return null; // (an app every agent uses: nothing to attach, nothing taken)
    const group = await this.d.access.groupOf(ch);
    if (group !== null && group !== i.gatherer)
      throw new AppError(`${ch} is an agent of another group: none of ${i.gatherer}'s apps is its`, 403);
    if (detach && this.d.own.of(ch)?.[1] === i.id) await this.detach(i.gatherer, i.id); // (refused: its own)
    return null;
  }

  // -- what apps/ asks (AppPlaces) and the gate (Instances)

  /** The instance a call of the compositor's names ({id, gatherer}): any app's, as held. */
  named(d: unknown): Instance {
    if (!d || typeof d !== "object" || typeof (d as Row).id !== "string")
      throw new AppError("which instance: {id, gatherer}", 400);
    const got = this.d.instances.get((d as Row).id as string);
    if (!got) throw new AppError(`${(d as Row).id as string}: no such instance open`, 404);
    return got;
  }

  /** The instance an app names ({id, gatherer}): one of its own -- found by its id wherever its group is now (it may
   * have moved), else (its group not read yet) 404 as the group would answer it. */
  of(app: string, d: unknown): Instance {
    if (!d || typeof d !== "object" || typeof (d as Row).id !== "string")
      throw new AppError("which instance: {id, gatherer}", 400);
    const id = (d as Row).id as string;
    const got = this.d.instances.get(id);
    if (!got) throw new AppError(`${id}: no such instance of ${app} in ${textOf((d as Row).gatherer)}`, 404);
    if (got.app !== app) throw new AppError(`${got.id}: not an instance of ${app}`, 403);
    return got;
  }

  /** The gate's: an instance found by what a call names. */
  gateInstances(): GateInstances {
    return {
      named: (d) => this.named(d),
      of: (app, d) => this.of(app, d),
      found: async (app, d) => {
        const named = d && typeof d === "object" ? (d as Row) : {};
        if (typeof named.id === "string" && !this.d.instances.get(named.id) && typeof named.gatherer === "string")
          await this.d.instances.load(named.gatherer); // (app_host.py's `instance`: its group read first)
        return this.of(app, d);
      },
      agentsOf: (inst: Bound) => this.d.instances.agentsOf(inst.id),
      groupOf: (channel: string) => this.d.access.groupOf(channel),
    };
  }

  /** apps/' (AppPlaces): where instances are and who may use them. */
  appPlaces() {
    const ins = this.d.instances;
    return {
      get: (id: string) => ins.get(id),
      moves: (id: string) => ins.moves.get(id) ?? 0,
      find: (group: string, id: string, app?: string) => ins.find(group, id, app),
      all: () => ins.all(),
      agentsOf: (id: string) => ins.agentsOf(id),
      groupOf: (channel: string) => this.d.access.groupOf(channel),
      mayUse: (instance: Instance, caller: { channel: string | null; gatherer: string | null }) =>
        this.d.access.mayUse(instance, { gatherer: caller.gatherer ?? "", channel: caller.channel }),
      attachedTo: (group: string, channel: string) => ins.attachedTo(group, channel),
      load: (groups: readonly string[]) => ins.loadGroups(groups),
      listed: async (group: string) => {
        await ins.load(group);
        const insts = ins
          .all()
          .filter((i) => group && i.gatherer === group)
          .map((i) => {
            const owner = ins.elsewhere?.(i.id);
            return owner ? { ...i, elsewhere: { name: owner.name, up: owner.up } } : i;
          });
        return {
          instances: insts,
          attached: Object.fromEntries(insts.map((i) => [i.id, ins.agentsOf(i.id)])),
          tasks: this.d.tasks.of(group),
        };
      },
      link: (group: string, instance: string, agent: string, move = false, file = false) =>
        this.d.links.link(group, instance, agent, move, file),
      unlink: (group: string, instance: string, agent: string) => this.d.links.unlink(group, instance, agent),
      untask: (group: string, items: string[]) => this.d.links.untask(group, items),
      attach: (group: string, instance: string, channel: string, by: string) =>
        ins.attach(group, instance, channel, by),
      detach: (group: string, instance: string, channel: string, by: string) =>
        ins.detach(group, instance, channel, by),
      adopt: (app: string, group: string, id: string, folder: string | null, channel: string) =>
        ins.adopt(app, group, id, folder, channel),
      moved: (group: string, id: string) => ins.moved(group, id),
      open: (
        app: string,
        group: string,
        folder: string | null,
        args: Record<string, unknown>,
        by: string,
        agent: string | null = null,
        machine: string | null = null,
      ) => ins.open(app, group, folder, args, by, machine, agent),
      close: (group: string, id: string, by: string) => ins.closeInstance(group, id, by),
    };
  }

  /** The calls it answers, registered with the gate; its routes, with connections/http/. */
  register(gate: Calls, routes: Routes): void {
    const body = (a: Row): Row => {
      const out: Row = {};
      for (const [k, v] of Object.entries(a))
        if (v !== null && v !== undefined) out[k === "group" ? "gatherer" : k === "id" ? "instance" : k] = v;
      return out;
    };
    // (1.23) The calling Files instance, as it is now: instances.machines and instances.move are Files's alone, and only
    // ever of the instance the call is bound to.
    const files = (c: CallContext): Instance => {
      const i = c.instance ? (this.d.instances.get(c.instance.id) ?? (c.instance as Instance)) : null;
      if (!i) throw new AppError("which instance?", 400);
      if (c.who.name !== MOVABLE || i.app !== MOVABLE)
        throw new AppError(`${c.who.name}: only Files shows its instance on another machine`, 403);
      return i;
    };
    const bound = (c: CallContext): Instance => {
      if (!c.instance) throw new AppError("which instance?", 400);
      if (!c.instance.gatherer)
        throw new AppError(`${c.instance.id}: the home's own, in no group -- no agent is attached to it`, 409);
      return this.d.instances.get(c.instance.id) ?? (c.instance as Instance);
    };
    gate.answer(PART, {
      "apps.open": (_c, a) => this.open(body(a)),
      "apps.close": async (_c, a) => {
        await this.close(body(a));
        return null;
      },
      "apps.rename": (_c, a) => this.rename(body(a)),
      "apps.sleep": async (_c, a) => {
        await this.sleep(body(a));
        return null;
      },
      "agents.attached": (c) => this.d.instances.agentsOf((c.instance as Bound).id),
      "agents.attach": (c, a) => this.appAttach(bound(c), (a as Row | undefined)?.channel),
      "agents.detach": (c, a) => this.appAttach(bound(c), (a as Row | undefined)?.channel, true),
      "instances.list": (c) =>
        this.d.instances
          .all()
          .filter((i) => i.app === c.who.name)
          .map(instanceDict),
      "instances.close": async (c) => {
        const i = c.instance as Bound;
        await this.d.instances.closeInstance(i.gatherer, i.id, "app");
        if (i.gatherer !== HOME) this.d.links.closed(i.gatherer, i.id);
        return null;
      },
      "instances.machines": (c) => this.d.instances.machinesOf(files(c)),
      // (1.29) what the calling instance shows now, its app's word: of an instance held here (one another Lighthouse
      // instance opened is said there, where its backend runs)
      "instances.retitle": (c, a) => {
        const i = c.instance as Bound | undefined;
        if (!i) throw new AppError("which instance?", 400);
        const { title, detail } = (a ?? {}) as Row;
        if (typeof title !== "string") throw new AppError("instances.retitle: say its title, a string", 400);
        if (detail != null && typeof detail !== "string")
          throw new AppError("instances.retitle: its detail, a string (or none)", 400);
        if (!this.d.instances.retitle(i.id, title, detail)) throw new AppError(`${i.id}: not open here`, 404);
        return null;
      },
      "instances.move": async (c, a) => {
        const i = files(c);
        const row = (a ?? {}) as Row;
        const machine = typeof row.machine === "string" ? row.machine.trim() : "";
        if (!machine) throw new AppError("Files: name the machine to show", 400);
        const to = this.d.instances.machinesOf(i).find((x) => x.name === machine);
        if (!to) throw new AppError(`Files: ${machine} is not a machine Files can show here`, 404);
        if (to.why !== null && !to.current) throw new AppError(`Files: ${to.why}`, 503, "gone");
        const folder = typeof row.folder === "string" && row.folder.trim() ? row.folder.trim() : null;
        const view = typeof row.view === "string" ? row.view : undefined; // (the placement its panel shows)
        return instanceDict(await this.d.instances.toMachine(i.gatherer, i.id, machine, "user", folder, view));
      },
    });
    routes.add(
      "POST",
      "/api/apps/open",
      route((b) => this.open(b)),
      PART,
    );
    routes.add(
      "POST",
      "/api/apps/close",
      route(async (b) => {
        await this.close(b);
        return {};
      }),
      PART,
    );
    routes.add(
      "POST",
      "/api/apps/rename",
      route((b) => this.rename(b)),
      PART,
    );
    routes.add(
      "POST",
      "/api/apps/attach",
      route(async (b) => {
        const [group, instance] = need(b, "gatherer", "instance", "channel");
        await this.attach(group, instance);
        return {};
      }),
      PART,
    );
    routes.add(
      "POST",
      "/api/apps/detach",
      route(async (b) => {
        const [group, instance] = need(b, "gatherer", "instance", "channel");
        await this.detach(group, instance);
        return {};
      }),
      PART,
    );
  }
}

/** An instance's route (api/apps.py's): its body a JSON object; an AppError {error} with its status (one outside
 * 400-599: 400); a caller's mistake 400; any other failure 500. */
function route(fn: (body: Row, req: Req) => unknown) {
  return async (req: Req) => {
    const b = jsonBody(req.body);
    try {
      return answer(await fn(b, req));
    } catch (err) {
      if (err instanceof AppError)
        return failure(err.status >= 400 && err.status < 600 ? err.status : 400, err.message);
      if ((err as Error)?.name === "ValueError") throw new HttpError(400, (err as Error).message);
      throw err;
    }
  };
}
