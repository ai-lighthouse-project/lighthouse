// The `lighthouse` object made of the definition's calls (calls.gen.ts, the protocol's TYPED) over a Session: the unbound
// object -- the app's own calls, its registrations -- and the one bound to an instance (`lighthouse.at(instance)`), each
// call a member as the panel's are named (`docs.clearZone`), its required parameters its arguments, its optional ones
// an object after them. And the system tier's (system.ts), bound alike.
import {
  bindCall,
  bindParts,
  camel,
  makeStream,
  pickAgent,
  tell,
  TYPED,
  type CallDef,
  type LighthouseStream,
} from "@lighthouse/protocol";
import { instanceOf, type Instance } from "./answers.ts";
import { UNBOUND } from "./calls.gen.ts";
import { asLighthouseError, Invalid, NotFound } from "./errors.ts";
import { Each, Follower, job, type JobAgents } from "./parts.ts";
import type { Session } from "./session.ts";
import { remember } from "./sessions.ts";
import type { Lighthouse, LighthouseEvent, Here } from "./types.ts";

type Calls = Readonly<
  Record<
    string,
    { where: string; params: Readonly<Record<string, string>>; capability: string | null; stream: boolean }
  >
>;

/** The backend's calls of `calls` (where both or backend), as the protocol's bindCall reads them. */
export function backendCalls(calls: Calls, only?: readonly string[]): Record<string, CallDef> {
  const out: Record<string, CallDef> = {};
  for (const [name, c] of Object.entries(calls))
    if (c.where !== "panel" && (!only || only.includes(name)))
      out[name] = { where: "both", params: Object.keys(c.params), capability: c.capability, stream: c.stream };
  return out;
}

const BOUND = backendCalls(TYPED.calls);
const OWN = backendCalls(TYPED.calls, UNBOUND);

/** A stream whose failure is a LighthouseError of its kind. */
function typed(s: LighthouseStream<unknown>): LighthouseStream<unknown> {
  return makeStream((item, end) => {
    s.on(item);
    void s.done.then((e) => end(e ? asLighthouseError(e) : null));
    return () => s.close();
  });
}

/** `calls` made members of a new object, each asked of `session` with `extra` (the instance) added to its arguments. */
export function bound(
  session: Session,
  calls: Record<string, CallDef>,
  on: string,
  extra: Record<string, unknown>,
): Record<string, Record<string, unknown>> {
  const args = (given: Record<string, unknown>) => {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(given)) if (v !== null && v !== undefined) out[k] = v; // (none given: left out)
    return { ...out, ...extra };
  };
  return bindParts({}, calls, (name, def) => {
    const js = `${on}.${name.split(".")[0]}.${camel(name.split(".")[1])}`;
    return bindCall(
      js,
      def,
      (a) => session.call(name, args(a)),
      (a) => typed(session.stream(name, args(a))),
    );
  }) as Record<string, Record<string, unknown>>;
}

/** The object bound to `instance`. */
export function makeHere(session: Session, instance: Instance): Here {
  const parts = bound(session, BOUND, "here", { instance: { id: instance.id, gatherer: instance.gatherer } });
  const here = parts as unknown as Record<string, unknown>;
  parts.agents.tell = (text: string, options?: Record<string, unknown>) =>
    tell(parts as never, text, options, session.label);
  parts.agents.job = (text: string, options?: Record<string, unknown>) =>
    job(parts.agents as unknown as JobAgents, text, options); // (1.19)
  parts.events.on = (
    types: string[],
    fn: (h: Here, e: LighthouseEvent) => unknown,
    options?: { agent?: string; channel?: string; after?: number },
  ) => {
    if (typeof fn !== "function") throw new Invalid("events.on: a function, please");
    const agent = pickAgent("here.events.on", options) as string | undefined; // (`channel` alone: as before)
    return new Follower(follows(session), instance, [...types], fn, agent, options?.after).start();
  };
  Object.assign(here, { instance, lighthouse: session.lighthouse });
  for (const p of Object.values(parts)) Object.freeze(p);
  return Object.freeze(here) as unknown as Here;
}

/** What a follower needs of the session. */
export function follows(session: Session) {
  return {
    up: () => session.up() || session.redials, // (a connected app's: waiting for its connection made again)
    here: (i: Instance) => session.makeHere(i),
    subscribe: (args: Record<string, unknown>) => session.stream("events.subscribe", args),
    list: async () => (await session.call("instances.list", {})) as unknown[],
    followers: session.followers,
  };
}

/** The unbound object: the app's own calls, its registrations, `at`, `has`, `run`. */
export function makeLighthouse(session: Session): Lighthouse {
  const parts = bound(session, OWN, "lighthouse", {});
  const part = (name: string) => (parts[name] ||= {});
  // an instance's call asked of the unbound object: Invalid, saying so
  for (const name of Object.keys(BOUND)) {
    if (OWN[name]) continue;
    const [p, what] = name.split(".");
    part(p)[camel(what)] = () =>
      Promise.reject(new Invalid(`${name} is one instance's: lighthouse.at(instance).${p}.${camel(what)}(...)`));
  }
  const on = (handler: string, key?: string) => (k: unknown, f?: unknown) => {
    const [name, fn] = key === undefined ? [undefined, k] : [String(k), f];
    session.register(handler, fn, key === undefined ? undefined : name);
    return fn;
  };
  const one = (handler: string) => (fn: unknown) => on(handler)(fn);
  Object.assign(part("tools"), { handle: on("tool", "") });
  Object.assign(part("agents"), { onAttached: one("attached"), onDetached: one("detached") });
  Object.assign(part("instances"), {
    onOpen: one("open"),
    onClose: one("close"),
    onSleep: one("sleep"),
    onFolded: one("folded"),
    onShow: one("show"), // (1.8: the user asked to see the app -- a connected one with a window of its own)
  });
  Object.assign(part("panels"), { onOpen: one("panel_opened"), onClose: one("panel_closed") });
  Object.assign(part("settings"), { onChange: one("settings_changed") });
  Object.assign(part("edits"), { guard: one("guard") });
  Object.assign(part("native"), { onLink: one("native") });
  Object.assign(part("schedules"), { on: on("scheduled", "") });
  Object.assign(part("commands"), { handle: on("command", "") });
  Object.assign(part("requests"), {
    route: (method: string, path: string, fn: unknown, options?: { raw?: boolean }) => (
      session.route(method, path, fn, !!options?.raw),
      fn
    ),
    get: (path: string, fn: unknown) => (session.route("GET", path, fn), fn),
    post: (path: string, fn: unknown, options?: { raw?: boolean }) => (
      session.route("POST", path, fn, !!options?.raw),
      fn
    ),
    handle: one("request"),
  });
  part("events").on = (
    types: string[],
    fn: (h: Here, e: LighthouseEvent) => unknown,
    options?: { agent?: string; channel?: string; after?: number },
  ) => {
    if (typeof fn !== "function") throw new Invalid("events.on: a function, please");
    const agent = pickAgent("lighthouse.events.on", options) as string | undefined; // (`channel` alone: as before)
    const each = new Each(follows(session), [...types], fn, agent, options?.after || 0);
    session.each.add(each);
    void each.start(instanceOf);
    return {
      get position() {
        return each.position;
      },
      close() {
        each.close();
        session.each.delete(each);
      },
    };
  };
  const lighthouse = Object.assign(parts as unknown as Record<string, unknown>, {
    app: session.name,
    at(instance: unknown): Here | Promise<Here> {
      if (typeof instance !== "string") return session.makeHere(instanceOf(instance));
      return (async () => {
        const all = (await session.call("instances.list", {})) as { id?: unknown }[];
        const got = (all || []).find((i) => i && i.id === instance);
        if (!got) throw new NotFound(`${instance}: no open instance of ${session.name}`);
        return session.makeHere(instanceOf(got));
      })();
    },
    has: (call: string) => session.has(call),
    takesOver: one("takes_over"),
    async run(): Promise<void> {
      session.start();
      if (session.redials) {
        session.clock?.start(); // (its handlers registered: its schedules run from now)
        await session.stopped; // (step 28: through lost connections, until close())
      } else await session.pipe.closed;
      for (const f of [...session.each, ...session.followers]) f.close();
    },
    close: () => session.stop(),
  });
  // its label and protocol as the platform's hello says them now (a reattach's hello may say others)
  Object.defineProperties(lighthouse, {
    label: { get: () => session.label, enumerable: true },
    connected: { get: () => session.up(), enumerable: true },
    protocol: { get: () => session.protocol, enumerable: true },
  });
  for (const p of Object.values(parts)) Object.freeze(p);
  remember(lighthouse, session);
  return Object.freeze(lighthouse) as unknown as Lighthouse;
}
