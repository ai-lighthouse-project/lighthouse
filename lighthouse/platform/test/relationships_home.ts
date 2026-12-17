// The fixture the relationships/ tests share (relationships.test.ts, own_executor.test.ts, touched.test.ts,
// leads.test.ts): relationships/ built whole on a store of its own, over a fake agent service (its sessions and the
// host's records; `withAgents`: the agents' roles and statuses too) and a fake apps/ (each app's backend titling an
// instance by its folder's name), what each is asked kept.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { Manifest } from "@lighthouse/protocol";
import { Relationships } from "../src/relationships/relationships.ts";
import { Instances } from "../src/apps/instances.ts";
import type { AppsHost, Instance } from "../src/interfaces/relationships.ts";
import { Changes } from "../src/shared/changes.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "gxp-")));
let n = 0;

export type Row = Record<string, unknown>;

/** A fake agent service: the calls relationships/ makes, each answered from `rows` (its sessions) and `events` (the
 * host's
 * records it keeps, by group), every call kept. */
export function agentService(
  o: { rows?: Row[]; events?: Record<string, Row[]>; answer?: (op: string, args: Row) => unknown } = {},
) {
  const asked: [string, Row][] = [];
  const rows = o.rows ?? [];
  return {
    asked,
    call: async (op: string, args: Row = {}) => {
      asked.push([op, args]);
      const given = o.answer?.(op, args); // (a test's own answers first: undefined, none)
      if (given !== undefined) return given;
      if (op === "sessions") return rows;
      if (op === "group_names") return ["g", "h"];
      if (op === "scopes") return {};
      if (op === "has_calls") return true;
      if (op === "app_events") return (o.events ?? {})[String(args.group)] ?? [];
      return null;
    },
    feed: async () => {
      throw new Error("no feed");
    },
  };
}

export const manifest = (name: string, more: Partial<Manifest> = {}) =>
  ({
    name,
    label: name.toUpperCase(),
    instances: "many",
    access: "task",
    on_task: "join",
    replaces: [],
    slot: "panel",
    backend: { python: null, command: ["x"] },
    agent: { offered: false },
    ...more,
  }) as unknown as Manifest;

/** A fake apps/: every app of `apps` found, each with a backend that titles an instance by its folder's name; what it
 * records, tells and is told kept. */
export function appsHost(apps: Manifest[]) {
  const recorded: [string, string, Row, string | null][] = [];
  const owned = new Map<string, [string, string]>();
  const told: [string, string, boolean][] = [];
  const found = new Map(apps.map((m) => [m.name, { manifest: m, failed: null as string | null }]));
  const host: AppsHost = {
    hosted: (app) => found.get(app) ?? null,
    apps: () => found,
    hasBackend: (app) => found.has(app),
    opened: async (i: Instance) => ({ title: path.basename(i.folder ?? "") || i.app, data: { n: 1 } }),
    closed: async () => undefined,
    sleep: async () => undefined,
    folded: async () => undefined,
    takesOver: async () => 0,
    tellBackend: (i, channel, attached) => void told.push([i.id, channel, attached]),
    tell: () => undefined,
    record: (i, kind, payload, channel) => void recorded.push([i.id, kind, payload, channel ?? null]),
    flush: async () => undefined,
    chosen: () => ({}),
    ownAgents: {
      // (an app's own agents, kept as apps/own_agents.ts keeps them: what a task is now the record of)
      every: () => new Map(owned),
      of: (a: string) => owned.get(a) ?? null,
      ofInstance: (i: string) =>
        [...owned]
          .filter(([, [, x]]) => x === i)
          .map(([a]) => a)
          .sort(),
      put: (a: string, app: string, i: string) => void owned.set(a, [app, i]),
      forget: (a: string) => void owned.delete(a),
    },
  };
  return { host, recorded, told };
}

export function platform(
  o: {
    rows?: Row[];
    events?: Record<string, Row[]>;
    apps?: Manifest[];
    before?: (file: string) => void;
    answer?: (op: string, args: Row) => unknown;
    home?: string;
  } = {},
) {
  const home = o.home ?? path.join(tmp, `home${++n}`);
  fs.mkdirSync(home, { recursive: true });
  o.before?.(path.join(home, "lighthouse.db"));
  const store = new Store(path.join(home, "lighthouse.db"), open);
  const changes = new Changes();
  const agents = agentService(o);
  const installed = {
    found: () => ({ apps: new Map(), broken: new Map() }),
    firstParty: () => false,
    origin: () => "home",
  };
  const apps = appsHost(
    o.apps ?? [manifest("pad", { instances: "per-folder" }), manifest("board", { access: "group" })],
  );
  const places = new Relationships({
    store,
    changes,
    agents,
    installed,
    settingsFile: path.join(home, "app_settings.json"),
    now: () => 1000,
    apps: apps.host,
    instances: (hooks, calls) => new Instances(store, calls, apps.host, hooks),
  });
  return { home, store, changes, agents, reader: places.marks, places, apps };
}

/** An agent layer's NotFound, as connections/services/ throws one (RpcError's shape). */
export const notFound = (what: string) =>
  Object.assign(new Error(what), { name: "RpcError", kind: "not_found", details: {} });

/** (step 26) relationships/ over an agent service of `rows` (sessions: session_id, gatherer, name?, role?), which keeps each
 * one's role (`set_role`) and status (`agent_now`; `stop`: closed), and answers `actors_reach` as the asker. */
export function withAgents(rows: Row[], o: { apps?: Manifest[]; home?: string; status?: Record<string, string> } = {}) {
  const status: Record<string, string> = o.status ?? {};
  const byId = (id: string) => rows.find((r) => r.session_id === id);
  const p = platform({
    rows,
    apps: o.apps,
    home: o.home,
    answer: (op, a) => {
      if (op === "actors_reach") {
        const me = byId(String(a.actor)) as Row;
        return {
          gatherer: me.gatherer,
          you: me.session_id,
          coordinator: me.role === "coordinator",
          agents: rows
            .filter((r) => r.gatherer === me.gatherer)
            .map((r) => ({ channel: r.session_id, id: r.session_id, name: r.name ?? null, group: r.gatherer })),
        };
      }
      if (op === "set_role") {
        const r = byId(String(a.agent));
        if (!r) throw notFound(`no agent ${String(a.agent)} started here`);
        r.role = a.role ?? null;
        return 1;
      }
      if (op === "agent_now") {
        if (!byId(String(a.agent))) throw notFound("the home lists no such agent");
        return { agent: a.agent, status: status[String(a.agent)] ?? "idle" };
      }
      if (op === "stop") {
        status[String(a.agent)] = "closed";
        return 1;
      }
      if (op === "actors_find") {
        const r = byId(String(a.ref));
        if (!r) throw notFound(`no agent ${String(a.ref)}`);
        return { channel: r.session_id, id: r.session_id, group: r.gatherer };
      }
      if (op === "session") return byId(String(a.agent)) ?? null;
      if (op === "set_scope") return 1;
      if (op === "home_agents") {
        // every group's agents, as the home lists them: role, status, and the session a close looks at
        const groups = [...new Set(rows.map((r) => String(r.gatherer)))];
        return {
          gatherers: groups.map((g) => ({
            name: g,
            agents: rows
              .filter((r) => r.gatherer === g)
              .map((r) => ({
                channel: r.session_id,
                role: r.role ?? null,
                status: status[String(r.session_id)] ?? "idle",
                session: { session_id: r.session_id, turns: 1 },
              })),
          })),
        };
      }
      return undefined;
    },
  });
  const asked = (op: string) => p.agents.asked.filter(([o2]) => o2 === op).map(([, a]) => a);
  return { ...p, status, asked };
}
