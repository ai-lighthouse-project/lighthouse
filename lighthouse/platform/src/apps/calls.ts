// The calls of the apps' contract apps/ answers (application_layer/server/apps/calls.py's table, its apps/ rows;
// apps/layout.py's apps.watch and apps.handle; apps/notifications.py's notify.settle), each registered with the gate
// (connections/dispatch/owners.ts names apps/ their part), which checks every call first -- the one capability check --
// and hands each the instance it is bound to:
//
//   events.read, events.subscribe, events.insert     the host's read (its writes flushed first), a subscription's
//                                                    events as they are stored, an app's events put in
//   tools.call                                       one of the app's own tools, by the user from its panel or its
//                                                    backend (the caller's panel named, where a panel made it)
//   apps.use, apps.call                              (1.32) another app of the instance's group used as the app --
//                                                    one its capabilities.uses names (the gate checks that), never
//                                                    Lighthouse's own nor an executor (`usable`): an instance of it
//                                                    kept by the app while it is open in the group, else one opened
//                                                    there as an agent's apps_open opens one (relationships/'
//                                                    instanceAnswers.open: `Used`); its tool called with a caller of no
//                                                    agent, `app` and `app_instance` the calling app's. Both from an
//                                                    instance open here, its group the one held now (`calling`); never
//                                                    one another Lighthouse instance runs (tools.ts's `appsHere`)
//   notices.send, notices.clear                      a notification to the user; one of its own cleared
//   panels.tell, panels.count                        a message to the instance's open panels; how many are open
//   data.folder, data.home                           the app's own folder of the home (made); the home's folder
//   settings.get                                     the app's settings, as the user set them (settings.ts)
//   badges.set, status.set                           (1.4) a badge on an agent attached -- or, the app asking `actors`,
//                                                    any of its group's -- a status item's text (contributions.ts)
//   contributions.watch, commands.run                (system tier) what the apps found contribute, as it changes; a
//                                                    command the user picked run by its app's backend, once its target
//                                                    is of its point's shape and its app offers it there
//   apps.start                                       (system tier) an app opened with an agent of its own: a new
//                                                    instance in `cwd` and a new actor there attached to it
//                                                    (own_agents.ts's `startWithAgent`) -> {instance, session};
//                                                    `alone` (step 31, provisional): both on their own, the actor run
//                                                    under `group`, the instance in its group of one
//   apps.show                                        (system tier, step 28) a connected app's instance shown: started by
//                                                    its launch first if it isn't running, its `show` handler asked
//                                                    (connected.ts's `show`) -> {shown, started, window, why?}
//   apps.background                                  (system tier) an app kept running in the background stopped until
//                                                    it is next opened, or started again (apps.ts's setBackground)
//   apps.choose                                      (system tier) the user's choices of an app -- agent, on_task,
//                                                    settings -- each checked before any is kept (routes.ts's
//                                                    `choose`, as POST /api/apps/settings)
//   notify.settle                                    (system tier) a notification dismissed by the user
//   apps.watch                                       (system tier) the instance's word as the host tells its panels --
//                                                    {name, attached} first and as it changes, {closed: by} last as it
//                                                    is closed: told as the host tells it, not after a read of the
//                                                    whole home, and saying who closed it ("group": a merge's)
//   apps.handle                                      (system tier) a handler's call -- intent, link, notice_opened,
//                                                    drop -- handed to one of the instance's panels -> {value}: a
//                                                    drop's, whether the panel took it, else none
//
// Every refusal is an AppError with its status.
//
// And what the agent service calls back of apps/ (agent_api.json's `application` service; application_side.py's), each
// registered with connections/services/ by main.ts (`callbacks`):
//
//   application.start_app_agent                      an app's own agent, as `lighthouse actors new --<app>` asks one:
//                                                    the same as apps.start makes (own_agents.ts's
//                                                    `startWithAgent`, app_agents.py's `start`), named `name` (none:
//                                                    as the app names it) -> AppAgent {agent, instance, directory};
//                                                    what the app refuses a refusal of the agent layer's kind
//                                                    ("refused"), in its words
import { commandOf, offers, targetOf, type LighthouseError } from "@lighthouse/protocol";
import { instanceDict, type Instance } from "../interfaces/apps.ts";
import { AppError, Streamed, type Answer, type Bound, type CallContext } from "../interfaces/dispatch.ts";
import type { AgentCalls, CallbackAnswer } from "../interfaces/services.ts";
import type { Apps } from "./apps.ts";
import type { Panels } from "./panels.ts";
import { truthy } from "../shared/arguments.ts";
import { startWithAgent } from "./own_agents.ts";
import { EMPTY } from "./backends/queue.ts";
import { setBackground } from "./background.ts";
import { choose } from "./routes.ts";

export const TELL_WAIT = 1; // seconds a wait on the instance's word lasts, its cancel looked at between

/** The instance a call is bound to, as relationships/ holds it (all of it: its name, title and data). */
export function full(host: Apps, b: Bound | null): Instance {
  if (!b) throw new AppError("which instance: {id, gatherer}", 400);
  return (
    host.places.get(b.id) ?? {
      id: b.id,
      app: b.app,
      gatherer: b.gatherer,
      folder: b.folder ?? null,
      title: "",
      data: {},
      name: "",
    }
  );
}

/** The group's agents' channels as the home lists them (calls.py's `_summaries`): the agent layer's home's. */
async function groupChannels(agents: AgentCalls, group: string): Promise<Set<string>> {
  try {
    const home = (await agents.call("home_agents", {})) as {
      gatherers?: { name?: string; agents?: { channel?: string }[] }[];
    };
    const g = (home.gatherers ?? []).find((x) => x.name === group);
    return new Set((g?.agents ?? []).map((a) => a.channel).filter((c): c is string => !!c));
  } catch {
    return new Set();
  }
}

export async function startApp(host: Apps, agents: AgentCalls, a: Record<string, unknown>) {
  const str = String;
  const got = await startWithAgent(
    {
      agents,
      own: host.ownAgents,
      places: host.places,
      manifest: (name) => host.need(name).manifest,
      agentWorkspace: (name) => host.agentWorkspace(name),
    },
    str(a.app),
    str(a.group),
    a.cwd ? str(a.cwd) : "",
    a.harness ? str(a.harness) : "",
    a.model ? str(a.model) : null,
    null,
    { machine: a.machine ? str(a.machine) : null, alone: truthy(a.alone) },
  );
  return { instance: instanceDict(got.instance), session: got.session };
}

/** (1.32) What apps.use and apps.call reach of relationships/: an instance opened as an agent's apps_open opens one, and
 * which apps are Lighthouse's own (main.ts's `places`). */
export interface Used {
  instanceAnswers: { open(body: Record<string, unknown>): Promise<Record<string, unknown>> };
  instances: { firstPartyOf(name: string): boolean };
}

/** (1.32) The instance a call of apps.use or apps.call is bound to, as the platform holds it now -- its group the one it
 * is in now (moved: its new one); closed, or not held here, refused: an app uses another only from an instance open. */
function calling(host: Apps, c: CallContext): Instance {
  const held = c.instance ? host.places.get(c.instance.id) : null;
  if (!held) throw new AppError(`${c.instance?.id ?? "?"}: not open here, so it can't use another app`, 404);
  return held;
}

/** (1.32) App `name` as another app may use it: one found, neither Lighthouse's own (agents use those: Lighthouse's own
 * app's tools start agents and move groups) nor an executor; AppError else. */
function usable(host: Apps, used: Used | undefined, name: string): void {
  const m = host.need(name).manifest;
  if (!used) throw new AppError(`apps.use: ${name} can't be opened here`, 503);
  if (used.instances.firstPartyOf(name) || m.executor)
    throw new AppError(`${m.label} is Lighthouse's own: agents use it, other apps don't`, 403);
}

/** Each call's answer (module doc), registered with the gate by main.ts. */
export function answers(
  host: Apps,
  panels: Panels,
  agents: AgentCalls,
  homeFolder: string,
  startThere?: (body: Record<string, unknown>) => Promise<Record<string, unknown> | null>,
  used?: Used,
): Record<string, Answer> {
  const app = (c: CallContext) => c.who.name;
  const config = async () => (await agents.call("config", {})) as Record<string, unknown>;
  const str = (v: unknown) => String(v);
  return {
    "events.read": async (c, a) => {
      await host.flush(); // what it inserted, readable
      return host.read(
        app(c),
        full(host, c.instance),
        (a.types as unknown[]).map(str),
        Number(a.after || 0),
        (a.channel as string | undefined) ?? null,
        Number(a.limit || 500),
      );
    },
    "events.subscribe": async (c, a) => {
      const [sub, leave] = await host.subscribe(
        app(c),
        full(host, c.instance),
        (a.types as unknown[]).map(str),
        Number(a.after || 0),
        false,
        (a.channel as string | undefined) ?? null,
      );
      async function* items() {
        try {
          while (!c.signal.aborted) {
            const got = await sub.queue.take(1000);
            if (got === EMPTY) continue;
            if (got === null || got[0] === "end") return;
            if (got[0] === "event") yield got[1];
          }
        } finally {
          leave();
        }
      }
      return new Streamed(items(), () => sub.queue.put(["end", null]));
    },
    "events.insert": async (c, a) => {
      await host.insert(app(c), full(host, c.instance), a.events, (a.channel as string | undefined) ?? null);
      return null;
    },
    "tools.call": async (c, a) => {
      const inst = full(host, c.instance);
      const args =
        a.args && typeof a.args === "object" && !Array.isArray(a.args) ? (a.args as Record<string, unknown>) : {};
      return host.call(app(c), inst, str(a.tool), args, { channel: null, gatherer: inst.gatherer, panel: c.panel });
    },
    "apps.use": async (c, a) => {
      const inst = calling(host, c);
      const name = str(a.app);
      usable(host, used, name);
      const kept = typeof a.kept === "string" && a.kept ? host.places.get(a.kept) : null;
      if (kept && kept.app === name && kept.gatherer === inst.gatherer && !host.lighthouses?.elsewhere(kept.id))
        return { instance: instanceDict(kept), link: `ag://${name}?instance=${kept.id}` };
      const got = await (used as Used).instanceAnswers.open({ app: name, gatherer: inst.gatherer, folder: inst.folder });
      return { instance: got, link: `ag://${name}?instance=${String(got.id)}` };
    },
    "apps.call": async (c, a) => {
      const inst = calling(host, c);
      const name = str(a.app);
      usable(host, used, name);
      const target = await host.places.find(inst.gatherer, str(a.target), name); // (404: none of its group's)
      const args =
        a.args && typeof a.args === "object" && !Array.isArray(a.args) ? (a.args as Record<string, unknown>) : {};
      return host.call(name, target, str(a.tool), args, {
        channel: null,
        gatherer: inst.gatherer,
        app: app(c),
        app_instance: inst.id,
      });
    },
    "notices.send": (c, a) =>
      host.notify(
        app(c),
        full(host, c.instance),
        a.title,
        a.text || "",
        a.key ?? null,
        a.show === undefined || a.show === null ? ["ag"] : a.show,
        a.where ?? null,
      ),
    "notices.clear": async (c, a) => {
      const inst = full(host, c.instance);
      await host.settleNotice(inst.gatherer, inst.id, a.which, "app", app(c));
      return null;
    },
    "panels.tell": (c, a) => {
      host.tell(full(host, c.instance), a.message);
      return null;
    },
    "panels.count": (c) => host.panelsOf(full(host, c.instance)),
    "data.folder": (c) => host.dataFolder(app(c)),
    "data.home": () => homeFolder,
    "settings.get": (c) =>
      host.settings.valuesOf(
        host.need(app(c)).manifest,
        async () => (await agents.call("config", {})) as Record<string, unknown>,
      ),
    "badges.set": async (c, a) => {
      const inst = full(host, c.instance);
      const channel = str(a.channel);
      if (
        !host.places.agentsOf(inst.id).includes(channel) &&
        !(await groupChannels(agents, inst.gatherer)).has(channel)
      )
        throw new AppError(`${channel}: no agent of ${inst.gatherer}`, 404);
      host.contributions.setBadge(
        app(c),
        inst,
        str(a.badge),
        channel,
        a.value ? str(a.value) : "",
        a.tip ? str(a.tip) : "",
      );
      return null;
    },
    "status.set": (c, a) => {
      host.contributions.setStatus(app(c), str(a.item), a.text ? str(a.text) : "", a.tip ? str(a.tip) : "");
      return null;
    },
    "contributions.watch": (c) => new Streamed(host.contributions.watch(c.signal), () => host.contributions.wake()),
    "commands.run": async (_c, a) => {
      const name = str(a.command);
      const target = a.target as Record<string, unknown>;
      const m = host.need(str(a.app)).manifest; // (404: no such app)
      const point = str((target && target.point) || "");
      let given: Record<string, unknown>;
      try {
        given = targetOf(point, target);
      } catch (err) {
        throw new AppError((err as LighthouseError).message, 400);
      }
      if (!offers(m, name, point))
        throw new AppError(`${name}: not a command ${m.label} offers at ${point}`, commandOf(m, name) ? 403 : 404);
      if (point === "status" && !m.status.some((x) => x.name === given.item && x.command === name))
        throw new AppError(`${String(given.item)}: not a status item of ${m.label}'s running ${name}`, 403);
      return (await host.backend(m.name)).command(name, given);
    },
    "apps.start": async (_c, a) => {
      const peer = await startThere?.(a);
      if (peer) return peer;
      return startApp(host, agents, a);
    },
    "apps.show": async (_c, a) => {
      // (step 28) a connected app shown: started by its launch first if it must be (connected.ts's `show`)
      const connected = host.o.installed.connected;
      if (!connected) throw new AppError("no app connects to this platform", 404);
      try {
        return await connected.show(str(a.group), str(a.id), a.link ? str(a.link) : null);
      } catch (err) {
        if (err instanceof AppError) throw err;
        throw new AppError((err as Error).message, 409);
      }
    },
    "apps.choose": (_c, a) =>
      choose(host, panels, config, str(a.app), Object.fromEntries(Object.entries(a).filter(([k]) => k !== "app"))),
    "apps.background": (_c, a) => {
      if (typeof a.run !== "boolean") throw new AppError("run: true or false");
      return setBackground(host, str(a.app), a.run);
    },
    "notify.settle": async (_c, a) => {
      await host.settleNotice(str(a.group), str(a.id), a.which, "user");
      return null;
    },
    "apps.watch": async (c, a) => {
      const inst = await host.places.find(str(a.group), str(a.id));
      const [sub, leave] = await host.subscribe(inst.app, inst, [], 0, true);
      const on = () => {
        const t = host.lighthouses?.elsewhere(inst.id); // (I5b-2: another Lighthouse instance's, and whether it runs)
        return t ? { elsewhere: { name: t.name, up: t.up } } : {};
      };
      async function* items() {
        try {
          yield { name: inst.name, attached: host.places.agentsOf(inst.id), ...on() };
          while (!c.signal.aborted) {
            const got = await sub.queue.take(TELL_WAIT * 1000);
            if (got === EMPTY) continue;
            if (got === null) return;
            const [name, value] = got;
            const v = value as Record<string, unknown>;
            if (name !== "message" || !v || typeof v !== "object" || v.ag !== "instance") continue;
            const word = Object.fromEntries(Object.entries(v).filter(([k]) => k !== "ag"));
            if (word.closed) {
              yield { closed: word.closed };
              return;
            }
            yield { name: word.name || "", attached: Array.isArray(word.attached) ? [...word.attached] : [], ...on() };
          }
        } finally {
          leave();
        }
      }
      return new Streamed(items(), () => sub.queue.put(null));
    },
    "apps.handle": async (_c, a) => {
      const inst = await host.places.find(str(a.group), str(a.id));
      const args =
        a.args && typeof a.args === "object" && !Array.isArray(a.args) ? (a.args as Record<string, unknown>) : {};
      const got = await panels.deliver(str(a.panel), inst.app, inst.id, str(a.handler), args);
      return str(a.handler) === "drop" ? { value: got } : {};
    },
  };
}

/** What the agent service calls back of apps/ (module doc), registered with connections/services/ by main.ts. */
export function callbacks(host: Apps, agents: AgentCalls): Record<string, CallbackAnswer> {
  const str = (v: unknown) => String(v);
  return {
    start_app_agent: async (a) => {
      let got: Awaited<ReturnType<typeof startWithAgent>>;
      try {
        got = await startWithAgent(
          {
            agents,
            own: host.ownAgents,
            places: host.places,
            manifest: (name) => host.need(name).manifest,
            agentWorkspace: (name) => host.agentWorkspace(name),
          },
          str(a.app),
          str(a.group),
          a.cwd ? str(a.cwd) : "",
          a.harness ? str(a.harness) : "",
          a.model ? str(a.model) : null,
          a.name ? str(a.name) : null,
        );
      } catch (err) {
        // (application_side.py: the app's refusal -- an AppError -- the agent layer's Refused, in its words)
        if (err instanceof AppError) throw new AppError(err.message, err.status, "refused");
        throw err;
      }
      return {
        agent: str(got.session.session_id),
        instance: got.instance.id,
        directory: got.instance.folder,
      };
    },
  };
}
