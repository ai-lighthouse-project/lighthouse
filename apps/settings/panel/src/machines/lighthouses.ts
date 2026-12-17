// SETTINGS' LIGHTHOUSES, as plain rules (DESIGN.md, step 34; LighthousesPage.tsx draws them): the Lighthouses, each a frame
// around one server and its clients (the user's: which Lighthouse a frame is -- the one this window shows, or another --
// is said by the frame alone, never by a machine's, a server's or a client's name). In a frame the server first -- its
// alias (what its clients call it; none known: its machine's name), its machine and its home path -- then its clients,
// each its alias, machine and home path. This window's Lighthouse first, with the clients it uses (machines.list: each one `used`, or one
// that connected itself, or lent); then each server found in a machine's Lighthouse folders (machines.instances, read
// only), with the clients found whose server it is (a full client's join, a node's node.json naming it); then those
// found whose server wasn't. A node from before node.json is a backend-only client whose server isn't known: never
// guessed. A node that is only a server's link there (node.json: no client) is no instance. Each instance said in one
// line -- "on MACHINE · home path: PATH · state"; a split home's (step 42) "· its data: FOLDER" too, its server's
// folder, which is no instance of its own -- and what runs on it (this one's clients: their agents and apps).
import { actorTitle } from "@lighthouse/ui/home/tasks";
import type { Actor } from "@lighthouse/ui/home/types";
import { homeMachine, nameOf, stateOf } from "./model";
import { LOCAL, type Found, type FoundOne, type Machine, type RegisteredClient } from "./types";

/** An instance as a row: its name, its kind, where it is, and what runs on it, in lines -- and what its buttons act on:
 * what it is (this one; a client of this one's; a server, a client or a node found), the machine it was found on, its
 * folder, whether that machine is this one, the port it last ran on, its page here (on this machine alone). */
export interface InstanceRow {
  key: string;
  name: string;
  kind: string;
  where: string;
  running: boolean;
  page?: string | null;
  lines: string[];
  what: "this" | "client-of-this" | "server" | "client" | "node" | "none";
  machine: string;
  path: string | null;
  here: boolean;
  port?: number | null;
  id?: string | null;
  clientAlias?: string;
  noWindow?: boolean;
  canCopyGroups?: boolean;
  registration?: string;
  replica?: RegisteredClient;
  /** (a server's) found only by following a client's join: shown only once a client of it is found */
  followed?: boolean;
  /** (a client's) its server's state as found: running, stopped, or not found in the folders searched -- Open only
   * where it isn't stopped (the user's: a server not running is started first) */
  server?: "running" | "stopped" | "unknown";
}

/** A Lighthouse's frame: its server's row, its clients' rows, and (`note`) what is said below them; `mine`: the Lighthouse
 * this window shows; `here`: the row of it this window is served by (its server's, or a client's). */
export interface ServerCard {
  key: string;
  head: InstanceRow;
  clients: InstanceRow[];
  note: string;
  mine: boolean;
  here?: string;
  replica?: { machine?: string | null; path: string };
}

/** What runs on an instance of this Lighthouse's (its machine's name `local` for this one): the agents whose runs are
 * there, the agents whose commands run there, the user's app instances open there. */
export interface Here {
  runs: string[];
  commands: string[];
  apps: string[];
}

/** What runs on each of this Lighthouse's instances, by machine name: of the home's open agents (each run's `machine`: a
 * client, else this one) and open instances (each its `machine`; an executor's: the agent whose commands run there) --
 * the user's apps only, Lighthouse's own (first-party, or in a slot other than a panel) said nowhere. */
export function hereOf(
  home: {
    instances?: Record<string, { app: string; machine?: string; agent?: string }> | null;
    gatherers?: { name: string; agents: Actor[] }[];
  },
  apps: { name: string; label?: string; executor?: boolean; first_party?: boolean; slot?: string }[],
): Record<string, Here> {
  const out: Record<string, Here> = {};
  const at = (name: string): Here => (out[name] ??= { runs: [], commands: [], apps: [] });
  const named = new Map<string, string>();
  for (const g of home.gatherers || [])
    for (const a of g.agents) {
      named.set(a.channel, actorTitle(a));
      if (a.status !== "closed") at(a.session?.machine || LOCAL).runs.push(actorTitle(a));
    }
  const known = new Map(apps.map((a) => [a.name, a]));
  const counts = new Map<string, Map<string, number>>();
  for (const i of Object.values(home.instances || {})) {
    const app = known.get(i.app);
    const where = i.machine || LOCAL;
    if (app?.executor) {
      if (i.agent) at(where).commands.push(named.get(i.agent) ?? i.agent);
      continue;
    }
    if (app?.first_party || (app?.slot && app.slot !== "panel")) continue;
    const per = counts.get(where) ?? new Map<string, number>();
    counts.set(where, per);
    const label = app?.label || i.app;
    per.set(label, (per.get(label) ?? 0) + 1);
  }
  for (const [where, per] of counts)
    at(where).apps = [...per].sort(([x], [y]) => x.localeCompare(y)).map(([l, n]) => (n > 1 ? `${l} ×${n}` : l));
  return out;
}

/** Names in a line: three, then how many more. */
export const named = (names: string[]): string =>
  names.slice(0, 3).join(", ") + (names.length > 3 ? ` and ${names.length - 3} more` : "");

/** What runs on an instance, in lines -- or that none does. */
export function hereSaid(h: Here | undefined): string[] {
  const out: string[] = [];
  if (h?.runs.length) out.push(`Agents running here: ${named(h.runs)}`);
  const others = (h?.commands ?? []).filter((a) => !h?.runs.includes(a));
  if (others.length) out.push(`Runs the commands of: ${named(others)}`);
  if (h?.apps.length) out.push(`Apps open here: ${named(h.apps)}`);
  return out;
}

const line = (machine: string, path: string | null | undefined, state: string, data?: string | null): string =>
  [`on ${machine}`, path ? `home path: ${path}` : "", data ? `its data: ${data}` : "", state]
    .filter(Boolean)
    .join(" · ");

/** The machine a found instance is on, by name: this one's as the page calls it, another's host (else its name). */
function machineOf(f: Found, all: Machine[]): string {
  if (f.machine === LOCAL) return homeMachine(all);
  return f.host || f.machine;
}

/** The kind of a client of this Lighthouse's, in a few words. */
export function clientKind(m: Machine): string {
  if (m.client) return m.window === false ? "a full client, no window" : "a full client"; // (34c)
  if (m.dialed) return "a backend-only client, lent to this Lighthouse";
  return "a backend-only client";
}

/** The Lighthouses, each its server with its clients (module doc). `found` null: not looked yet -- this one alone. `own`:
 * this window's instance as its server lists it, where it is a client -- its row said by that alias and machine. */
export function cards(
  all: Machine[],
  found: Found[] | null,
  here: Record<string, Here>,
  own: { name: string; machine: string } | null = null,
): ServerCard[] {
  const local = all.find((m) => m.local);
  const me = found?.flatMap((f) => f.found).find((x) => x.kind === "server" && x.this);
  const myId = me?.id ?? null;
  const replica = me?.replica_of ? { machine: me.replica_machine, path: me.replica_of } : undefined;
  const clients = all.filter((m) => !m.local && m.listed && (m.used !== false || m.dialed));
  const registered = me?.registered_clients ?? [];
  const seen = new Set<string>();
  const mine: ServerCard = {
    key: "this",
    mine: true,
    replica,
    head: {
      key: LOCAL,
      id: me?.id,
      canCopyGroups: !!me?.data && me.data !== me.path && !replica,
      // (its alias: what a client found calls it, set below; till then its machine's name)
      name: replica ? replica.machine || "Data server" : nameOf(local ?? { name: LOCAL }),
      kind: me ? "the data server" : "",
      where: replica
        ? line(replica.machine || "another machine", replica.path, "")
        : line(homeMachine(all), local?.there ?? local?.home, "running"),
      running: true,
      lines: replica ? [] : hereSaid(here[LOCAL]),
      what: "this",
      machine: LOCAL,
      path: local?.there ?? null,
      here: true,
    },
    clients: clients.map<InstanceRow>((m) => ({
      key: m.name,
      name: m.name,
      kind: clientKind(m),
      where: line(m.hostname || (m.dialed ? "its own machine" : m.name), m.there ?? m.home, stateOf(m)),
      running: m.state === "reachable",
      lines: hereSaid(here[m.name]),
      what: m.dialed ? ("none" as const) : ("client-of-this" as const),
      registration: m.dialed ? m.home : undefined,
      machine: m.name,
      path: m.there ?? m.home,
      here: false,
    })),
    note: "",
  };
  mine.here = mine.head.key;
  if (replica) {
    mine.clients.unshift({
      ...mine.head,
      key: "local-replica",
      name: own?.name || nameOf(local ?? { name: LOCAL }),
      kind: "Local replica",
      where: line(own?.machine || homeMachine(all), local?.there ?? local?.home, "running"),
      lines: hereSaid(here[LOCAL]),
      what: "none",
    });
    mine.here = "local-replica";
  }
  // a server's alias: what the first client found of it calls it (its join's `server`)
  const aliased = new Set<ServerCard>();
  const alias = (card: ServerCard, name: string | null | undefined): void => {
    if (!name || aliased.has(card)) return;
    aliased.add(card);
    card.head = { ...card.head, name };
  };
  const out: ServerCard[] = [mine];
  if (!found) return out;
  const servers = new Map<string, ServerCard>(); // by id (else its machine and path)
  const unfound = new Map<string, ServerCard>(); // by what its clients call it
  const card = (map: Map<string, ServerCard>, key: string, head: InstanceRow, note: string): ServerCard => {
    let got = map.get(key);
    if (!got) map.set(key, (got = { key, head, clients: [], note, mine: false }));
    return got;
  };
  for (const f of found)
    for (const s of f.found)
      if (s.kind === "server" && !s.this) {
        if (
          (replica?.machine === f.machine && (s.replica_of || s.data) === replica.path) ||
          (mine.head.canCopyGroups && s.replica_of === me?.data)
        ) {
          const key = `${f.machine}:${s.path}`;
          const replica = registered.find((c) => c.machine === f.machine && (c.path === s.path || c.data === s.data));
          if (replica) seen.add(replica.id);
          mine.clients.push({
            key,
            name: s.path.split("/").pop() || f.machine,
            kind: "Full client",
            replica,
            where: line(machineOf(f, all), s.path, s.running ? "running" : "stopped"),
            running: s.running,
            lines: [],
            what: "none",
            machine: f.machine,
            path: s.path,
            here: false,
          });
          continue;
        }
        card(
          servers,
          s.id || `${f.machine}:${s.path}`,
          {
            key: `${f.machine}:${s.path}`,
            id: s.id,
            name: f.machine === LOCAL ? nameOf(local ?? { name: LOCAL }) : f.machine,
            kind: s.replica_of ? "uses a local replica" : "a server",
            where: line(machineOf(f, all), s.path, s.running ? "running" : "stopped", s.data),
            running: s.running,
            page: s.running && f.machine === LOCAL ? s.address : null, // (an address there: reached only there)
            lines: s.replica_of ? ["Data server: " + s.replica_of] : [],
            what: "server",
            machine: f.machine,
            path: s.path,
            here: f.machine === LOCAL,
            port: s.port ?? null,
            ...(s.followed ? { followed: true } : {}),
          },
          "",
        );
      }
  for (const client of registered) {
    if (seen.has(client.id) || client.standby) continue;
    mine.clients.push({
      key: `${client.machine}:${client.path}`,
      name: client.name,
      kind: "Full client",
      replica: client,
      where: line(client.machine, client.path, "status unknown"),
      running: false,
      lines: [],
      what: "none",
      machine: client.machine,
      path: client.path,
      here: false,
    });
  }
  const clientRow = (f: Found, c: FoundOne, kind: string, server: InstanceRow["server"]): InstanceRow => ({
    key: `${f.machine}:${c.path}`,
    name: c.as || c.mark?.as || c.path.split("/").pop() || c.path,
    kind,
    where: line(machineOf(f, all), c.path, c.running ? "running" : "stopped"),
    running: c.running,
    page: f.machine === LOCAL ? (c.page ?? null) : null,
    lines: [],
    what: c.kind === "client" ? "client" : "node",
    machine: f.machine,
    path: c.client_folder ?? c.path,
    here: f.machine === LOCAL,
    server,
    clientAlias: c.server ?? undefined,
    noWindow: c.window === false,
  });
  /** The card of a server its client names but no folder searched holds: what its client's join says of it. */
  const unfoundHead = (key: string, name: string, f: Found, home: string | null | undefined): InstanceRow => ({
    key,
    name,
    kind: "not found in the folders searched",
    where: home ? `home path: ${home}, as its client joined it` : "",
    running: false,
    lines: [],
    what: "none",
    machine: f.machine,
    path: null,
    here: false,
  });
  const unfoundNote = "Add its folder to the folders searched to see its state and its other clients";
  for (const f of found)
    for (const c of f.found) {
      if (c.kind === "client") {
        if (myId && c.server_id === myId) {
          const existing = mine.clients.findIndex((r) => r.registration && r.name === c.as);
          const row = clientRow(f, c, c.window === false ? "a full client, no window" : "a full client", "running");
          if (!replica) alias(mine, c.server);
          if (existing === -1) mine.clients.push(row);
          else if (f.machine === LOCAL || all.some((m) => m.name === f.machine && m.listed && !m.dialed)) {
            mine.clients[existing] = { ...row, lines: mine.clients[existing].lines };
          }
          continue;
        }
        // its server by id; a server with none (before step 34): the one its join names -- its home folder there, and
        // its machine by the name this one reaches it by, or the port it joined it on (a machine this one names
        // otherwise: This Mac's "local")
        const at =
          (c.server_id ? servers.get(c.server_id) : undefined) ??
          [...servers.values()].find(
            (x) =>
              !!c.server_home &&
              x.head.path === c.server_home &&
              (x.head.machine === c.server || (!!c.server_port && x.head.port === c.server_port)),
          );
        const row = clientRow(
          f,
          c,
          c.window === false ? "a full client, no window" : "a full client",
          at ? (at.head.running ? "running" : "stopped") : "unknown",
        );
        if (at) {
          alias(at, c.server);
          at.clients.push(row);
        } else
          card(
            unfound,
            `client:${c.server}`,
            unfoundHead(`unfound:${c.server}`, c.server ?? "Unnamed", f, c.server_home),
            unfoundNote,
          ).clients.push(row);
      } else if (c.kind === "node") {
        if (c.mine || (myId && c.mark?.server?.id === myId)) continue; // (this one's: listed above)
        if (c.mark && c.mark.client !== true) continue; // (only a server's link there: no instance)
        const id = c.mark?.server?.id;
        const at = id ? servers.get(id) : undefined;
        const row = clientRow(
          f,
          c,
          c.mark ? "a backend-only client" : "a backend-only client whose server isn't known",
          at ? (at.head.running ? "running" : "stopped") : "unknown",
        );
        if (at) at.clients.push(row);
        else if (id)
          card(
            unfound,
            `node:${id}`,
            unfoundHead(`unfound:${id}`, "Unnamed", f, c.mark?.server?.home),
            unfoundNote,
          ).clients.push(row);
        else
          card(
            unfound,
            "unknown",
            {
              key: "unknown",
              name: "Not known",
              kind: "from before Lighthouse marked its folders",
              where: "",
              running: false,
              lines: [],
              what: "none",
              machine: f.machine,
              path: null,
              here: false,
            },
            "",
          ).clients.push(row);
      }
    }
  // (a server found only by following a join that turned out another's: not shown)
  const shown = [...servers.values()].filter((c) => !c.head.followed || c.clients.length);
  return [...out, ...shown, ...unfound.values()];
}

/** What a look couldn't do, in lines: a machine it couldn't look at, and why; a folder it couldn't read. */
export function unread(found: Found[] | null, all: Machine[]): string[] {
  const out: string[] = [];
  for (const f of found || []) {
    const name = f.machine === LOCAL ? nameOf(all.find((m) => m.local) ?? { name: LOCAL }) : f.machine;
    if (f.error) out.push(`${name}: ${f.error}`);
    for (const s of f.said) if (s.why.startsWith("couldn't")) out.push(`${name}: ${s.folder}: ${s.why}`);
  }
  return out;
}
