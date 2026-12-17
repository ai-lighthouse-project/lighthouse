// MACHINES (DESIGN.md, step 23, 5 and 6): the machines as the platform sees them -- the home itself (`local`), and
// those the machines service (lighthouse/core/machines) lists and keeps a link up to -- each reachable or not, as the
// service's `watch` says; a machine's supervisor (its socket on the home, run/machines/<name>/supervisor.sock, the
// platform its client there with its own token, as on the home); a port of a machine reached from the home. No other
// part imports it: main.ts hands apps/ what it offers (interfaces/machines.ts) and registers its answers with the gate.
//
//     machines.list                   every machine, the home first: {name, reach, home, state, since, why}; (step
//                                     32.1) `dialed` on a client that dialed in (the machines service's 1.5)
//     machines.add {name, reach, home?}   one listed (the service's `add`), its link kept up from then on -> it
//     machines.remove {name}          one no longer listed: its link closed, what runs there running on
//     machines.port {port, machine?}  a port of a machine (none named: the one the calling instance runs on) reached
//                                     from the home -> {machine, port, address}: the home's own port itself; another
//                                     machine's through a forward listening on the home (connections/forwards/'s,
//                                     handed in: the network is connections/' alone), each connection to it a
//                                     supervisor `connect` there
//
// And the system tier's (step 25: Settings' Machines, `manage_apps`), passed through to the service, whose work they
// are (lighthouse/core/machines/jobs.py):
//
//     machines.create {name, kind, fields?, folder?, to?, home?}   a machine added by kind -> its job
//     machines.delete {name}          one added by kind removed, and what adding it made -> its job
//     machines.jobs                   each job, as it goes: its steps, what it asks
//     machines.answer {job, choice, folder?}   what a job asks, answered
//     machines.details                what is known of each machine: its kind, Python, the folder copied in, whether
//                                     Lighthouse made it -- and ("Step 25", 1, "Trouble") its link's trouble as the
//                                     service last told it (trouble()): what its reach wrote, its cause in plain words,
//                                     when it is tried next, its tries; kept out of machines.list, which the home read
//                                     carries, as each try changes them
//     machines.retry {name}           its link tried again now, where it is down -> its state as the service had it
//     machines.serve {name, home?, port?, to?}   a Lighthouse home started on a machine (step 27: servers.py) -> its job
//     machines.unserve {name}         that home stopped -> its job (its window here closed first)
//     machines.servers                each home started so, and whether it answers now
//     machines.connect {name}         a window onto that home opened (windows.ts) -> {machine, url, folder}
//     machines.disconnect {name}      that window closed
//     machines.lend {name, named?}    (27.3) this machine lent to that home: it reaches this machine back over the
//                                     link, and runs apps (and commands) here -> its job
//     machines.unlend {name}          taken back: what it runs here ended at once -> its job
//     machines.instances              (step 34) the Lighthouse instances found in each machine's Lighthouse folders,
//                                     reading only -> each machine's Found
//     machines.use / unuse {name}     (step 34) a machine used as a client of this home from now on, or no longer
//     machines.folders {name, folders?}  (step 34) a machine's Lighthouse folders said (`local`: this one's)
//     machines.starting / start {what, machine, path?, folder?, port?}  (step 34) what a start would run, said for
//                                     the user's confirmation; it run, as a job
//
// What it keeps: the last state the service told of each machine (`watch`, followed again with backoff while the
// service can't be reached: no machine but the home is reachable then), and the list, read again as a machine comes
// or goes (a job's add or remove is told as any). A machine removed has its forwards closed; the rest are closed with
// it.
import fs from "node:fs";
import os from "node:os";
import type { Answer, Bound } from "../interfaces/dispatch.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { LOCAL, notClient, type MachineSeen, type MachinesOffered } from "../interfaces/machines.ts";
import type { MachinesCalls, PortForwarding, SupervisorCalls } from "../interfaces/services.ts";
import { Home } from "../shared/home_folder.ts";
import { PEER_PREFIX as PEER } from "../shared/peer_launch.ts";
import { connect, disconnect, type WindowsParts } from "./windows.ts";

export const PART = "machines";
/** the home's own machine's label on a Mac, where its home names it nothing (ownLabel) */
export const THIS_MAC = "This Mac";
/** seconds before the service's `watch` is followed again, after the first; doubling to the second */
export const AGAIN = [1, 30];
/** the `why` of a machine's last state, the service's `watch` says, once it is no longer listed */
export const REMOVED = "removed";
/** a refusal of the service's, by its kind -> the status the call is answered with (anything else: 503, gone) */
const STATUS: Readonly<Record<string, number>> = { refused: 403, invalid: 400, not_found: 404 };

type Row = Record<string, unknown>;

/** What the home's own machine is called, as the page names it (its `label`): the name its home's machine.json gives it
 * -- `lighthouse machines serve` writes there the name the machine is listed by where the home was started from (step
 * 27), so a window onto it names it so --, else "This Mac" on a Mac, else its host's name. */
export function ownLabel(file: string, platform: string = process.platform, host: string = os.hostname()): string {
  try {
    const got = JSON.parse(fs.readFileSync(file, "utf8")) as unknown;
    const name = got && typeof got === "object" ? (got as Row).name : null;
    if (typeof name === "string" && name.trim()) return name.trim();
  } catch {
    // (none, or not its JSON: as if none)
  }
  return platform === "darwin" ? THIS_MAC : host;
}

export interface MachinesParts {
  /** the machines service */
  service: MachinesCalls;
  /** the home's own supervisor, the platform's (null: it runs under none) */
  home: SupervisorCalls | null;
  /** another machine's supervisor, reached at its socket on the home (connections/services/supervisor.ts's) */
  supervisorAt(name: string): SupervisorCalls;
  /** the forwards to other machines' ports (connections/forwards/forwards.ts's) */
  forwards: PortForwarding;
  /** the home's folder (`local`'s) */
  folder: string;
  /** the machine an instance runs on (apps/: its `machine`; none, the home) */
  machineOf(bound: Bound): string;
  /** told each time a machine's state changes: the home's pages and apps/ */
  changed(name: string): void;
  say(line: string): void;
}

export class Machines implements MachinesOffered {
  private p: MachinesParts;
  private listed = new Map<string, Row>();
  private states = new Map<string, Row>();
  /** each listed machine's host name as it said it when added (the service's details), by its name */
  private hosts = new Map<string, string>();
  private clients = new Map<string, SupervisorCalls>();
  private told: ((name: string) => void)[] = [];
  private closed = false;
  private following: { cancel(): void } | null = null;
  /** the home's own machine's label (ownLabel's), read as the platform starts */
  private label: string;

  /** (2026-12-16) machines.listing of another Lighthouse of this server's (`name` its `lighthouse:<id>`): asked of it, for a
   * start in `group` (main.ts's: PeerLaunch's, which the server's router checks as a launch) -- none set: refused. */
  peerListing: (args: Row) => Promise<unknown> = () =>
    Promise.reject(new AppError("Another Lighthouse's folders can't be listed here.", 503));

  /** (router 1.4) A start box's Browse… of another Lighthouse of this server's folders, asked of it through `launch`
   * (PeerLaunch: the server's router checking it as a launch in the start's group); and this one's own, asked by
   * another, listed here -- folders only, nothing placed or kept. */
  listsWith(launch: {
    ask(op: "machines.listing", input: Row): Promise<Row | null>;
    serve(op: "machines.listing", start: (input: Row) => Promise<unknown>): void;
  }): void {
    this.peerListing = ({ name, ...args }) => launch.ask("machines.listing", { ...args, machine: name });
    const here = this.answers()["machines.listing"];
    launch.serve("machines.listing", async (body) =>
      here(null as never, { name: LOCAL, ...(typeof body.dir === "string" ? { dir: body.dir } : {}) }),
    );
  }

  constructor(parts: MachinesParts) {
    this.p = parts;
    this.label = ownLabel(new Home(parts.folder).machineFile);
  }

  /** The service's machines and their states followed from now on (again, with backoff, while it can't be). */
  start(): void {
    void this.follow();
  }

  private async follow(): Promise<void> {
    let wait = AGAIN[0];
    while (!this.closed) {
      try {
        await this.readList();
        const feed = await this.p.service.feed("watch", {});
        this.following = feed;
        wait = AGAIN[0];
        for await (const state of feed) {
          if (this.closed) break;
          const s = state as Row;
          const name = String(s.name ?? "");
          if (!name) continue;
          // one not listed yet (added), or listed no more (its last state says so: removed, by a job too), or (1.7) its
          // entry changed (used as a client, or no longer): read again
          if (!this.listed.has(name) || s.why === REMOVED || s.relisted === true) await this.readList();
          if (this.listed.has(name)) this.states.set(name, s);
          this.tell(name);
        }
      } catch {
        // (the service not there, or gone: the machines but the home unreachable until it is back)
      }
      this.following = null;
      if (this.closed) return;
      for (const name of [...this.states.keys()]) {
        this.states.set(name, { name, state: "unreachable", since: Date.now() / 1000, why: "no machines service" });
        this.tell(name);
      }
      await new Promise((ok) => setTimeout(ok, wait * 1000).unref()); // (nothing kept running for it)
      wait = Math.min(wait * 2, AGAIN[1]);
    }
  }

  private async readList(): Promise<void> {
    const got = (await this.p.service.call("list", {})) as Row[];
    this.listed = new Map(
      (Array.isArray(got) ? got : [])
        .map((m) => [String(m.name), m] as [string, Row])
        .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)),
    );
    for (const name of new Set([...this.states.keys(), ...this.clients.keys()]))
      if (!this.listed.has(name)) this.forget(name);
    try {
      const known = (await this.p.service.call("details", {})) as Row[];
      this.hosts = new Map(
        (Array.isArray(known) ? known : [])
          .filter((d) => this.listed.has(String(d.name)) && typeof d.hostname === "string" && d.hostname)
          .map((d) => [String(d.name), String(d.hostname)] as [string, string]),
      );
    } catch {
      // (not told: the host names known before stand)
    }
  }

  /** The machine whose host says its name is `host`, as the page names machines (list's `label`): the home's own
   * ("This Mac"), else the one listed whose host said that name -- when it was added, or over its link now. Null: no
   * machine listed here says so, or more than one does (one host added under two names: neither is said for it). */
  named(host: string, own: string = os.hostname()): string | null {
    if (!host) return null;
    if (host === own) return this.label;
    const said = [...this.listed.keys()].filter(
      (name) => this.hosts.get(name) === host || this.states.get(name)?.machine === host,
    );
    return said.length === 1 ? said[0] : null;
  }

  /** Machine `name`, listed no more: its state, its supervisor's client and its forwards gone. */
  private forget(name: string): void {
    this.states.delete(name);
    this.clients.delete(name);
    this.p.forwards.closeMachine(name);
  }

  private tell(name: string): void {
    for (const fn of [...this.told]) {
      try {
        fn(name);
      } catch {
        // (its own)
      }
    }
    try {
      this.p.changed(name);
    } catch {
      // (the pages read it next time all the same)
    }
  }

  // -- what it offers (interfaces/machines.ts)

  list(): MachineSeen[] {
    const home: MachineSeen = {
      name: LOCAL,
      label: this.label,
      reach: [],
      home: this.p.folder,
      state: "reachable",
      since: null,
      why: null,
      there: this.p.folder,
    };
    return [
      home,
      ...[...this.listed.values()].map((m) => {
        const s = this.states.get(String(m.name));
        return {
          name: String(m.name),
          label: String(m.name),
          reach: Array.isArray(m.reach) ? m.reach.map(String) : [],
          home: String(m.home ?? ""),
          state: s ? String(s.state) : "connecting",
          since: s && typeof s.since === "number" ? s.since : null,
          why: s && typeof s.why === "string" ? s.why : null,
          there: s && typeof s.there === "string" ? s.there : null,
          ...(m.dialed === true ? { dialed: true as const } : {}),
          ...(m.client === true ? { client: true as const } : {}), // (1.6: one that joined this home -- 32.3d1)
          ...(m.used === false ? { used: false as const } : {}), // (1.7: one added, no client of this home yet)
          ...(Array.isArray(m.folders) ? { folders: m.folders.map(String) } : {}), // (1.7: its Lighthouse folders said)
          ...(m.window === false ? { window: false as const } : {}), // (1.8: a client with no window here)
        };
      }),
    ];
  }

  unreachable(name: string): string | null {
    if (name === LOCAL) return null;
    if (!this.listed.has(name)) return `machine ${name} is not one this home reaches (lighthouse machines lists them)`;
    const s = this.states.get(name);
    if (s && s.state === "reachable") return null;
    const since = s && typeof s.since === "number" ? ` since ${new Date(s.since * 1000).toISOString()}` : "";
    const why = s && typeof s.why === "string" && s.why ? `: ${s.why}` : "";
    return `machine ${name} is unreachable${since}${why}`;
  }

  supervisor(name: string): SupervisorCalls | null {
    if (name === LOCAL) return this.p.home;
    if (!this.listed.has(name)) return null;
    let got = this.clients.get(name);
    if (got === undefined) this.clients.set(name, (got = this.p.supervisorAt(name)));
    return got;
  }

  onChange(fn: (name: string) => void): void {
    this.told.push(fn);
  }

  /** (step 23) Where an app is placed on machine `name` (the installer's `machine` part): its supervisor and its
   * Lighthouse folder there, and (32.4a) whether it is a full client of this home (`client`: where an app with a panel may
   * run); or why not now. */
  placeAt(name: string): { sup: SupervisorCalls; there: string; client: boolean } | { why: string } {
    const why = this.unreachable(name);
    const seen = this.list().find((x) => x.name === name);
    if (seen?.used === false) return { why: notClient(name) };
    const sup = this.supervisor(name);
    if (why === null && seen?.there && sup) return { sup, there: seen.there, client: seen.client === true };
    return { why: why ?? `machine ${name} has said no folder yet` };
  }

  /** ("Step 25", 1, "Trouble") Machine `name`'s link's trouble, as the service last told it: what its reach wrote
   * during its last failed try (`said`), its cause in plain words (`hint`), when it is tried next (`next`; null while
   * a try is on, or it is reachable), the links tried (`tries`) -- each null where it told none (an older service). */
  trouble(name: string): { said: string | null; hint: string | null; next: number | null; tries: number | null } {
    const s = this.states.get(name);
    const text = (k: string) => (s && typeof s[k] === "string" && s[k] ? (s[k] as string) : null);
    const num = (k: string) => (s && typeof s[k] === "number" ? (s[k] as number) : null);
    return { said: text("said"), hint: text("hint"), next: num("next"), tries: num("tries") };
  }

  // -- a port

  /** A port of machine `name` reached from the home -> its address there: the home's own port; another machine's,
   * a forward through its supervisor (one per machine and port, kept while the platform runs: the forwards').
   * AppError: unreachable, or no supervisor. */
  async port(name: string, port: number): Promise<{ machine: string; port: number; address: string }> {
    if (!Number.isInteger(port) || port < 1 || port > 65535) throw new AppError(`port: no port ${port}`, 400);
    if (name === LOCAL) return { machine: name, port, address: `127.0.0.1:${port}` };
    const why = this.unreachable(name);
    if (why !== null) throw new AppError(why, 503, "gone");
    const address = await this.p.forwards.open(name, port, this.supervisor(name) as SupervisorCalls);
    return { machine: name, port, address };
  }

  /** Its answers (module doc), registered with the gate by main.ts. */
  answers(): Record<string, Answer> {
    const service = (op: string, args: Row) =>
      this.p.service.call(op, args).catch((err: unknown) => {
        const e = err as { kind?: unknown; message?: unknown };
        throw new AppError(String(e?.message ?? err), STATUS[String(e?.kind)] ?? 503);
      });
    const given = (a: Row, ...keys: string[]): Row =>
      Object.fromEntries(keys.filter((k) => a[k] !== undefined && a[k] !== null).map((k) => [k, a[k]]));
    return {
      "machines.list": async () => {
        await this.readList().catch(() => undefined);
        return this.list();
      },
      "machines.add": async (_c, a) => {
        const got = (await service("add", {
          name: a.name,
          reach: a.reach,
          ...(typeof a.home === "string" && a.home ? { home: a.home } : {}),
        })) as Row;
        await this.readList().catch(() => undefined);
        return this.list().find((m) => m.name === String(got.name)) ?? got;
      },
      "machines.remove": async (_c, a) => {
        await service("remove", { name: a.name });
        this.forget(String(a.name));
        await this.readList().catch(() => undefined);
        return null;
      },
      "machines.port": (c, a) => {
        const named = typeof a.machine === "string" && a.machine ? a.machine : null;
        return this.port(named ?? (c.instance ? this.p.machineOf(c.instance) : LOCAL), Number(a.port));
      },
      // the system tier's: the service's own work, passed through (its answers as it says them)
      "machines.create": (_c, a) =>
        service("create", { name: a.name, kind: a.kind, ...given(a, "fields", "folder", "to", "home", "folders") }),
      "machines.delete": (_c, a) => service("delete", { name: a.name }),
      "machines.jobs": () => service("jobs", {}),
      "machines.answer": (_c, a) => service("answer", { job: a.job, choice: a.choice, ...given(a, "folder") }),
      "machines.details": async () => {
        const got = await service("details", {});
        const told = (d: Row) => (this.states.has(String(d.name)) ? this.trouble(String(d.name)) : {});
        return Array.isArray(got) ? got.map((d: Row) => ({ ...d, ...told(d) })) : got;
      },
      "machines.retry": (_c, a) => service("retry", { name: a.name }),
      "machines.serve": (_c, a) => service("serve", { name: a.name, ...given(a, "home", "port", "to") }),
      "machines.unserve": async (_c, a) => {
        await disconnect(this.windows(service), String(a.name)); // (its window closes with it)
        return service("unserve", { name: a.name });
      },
      "machines.servers": () => service("servers", {}),
      "machines.connect": (_c, a) => connect(this.windows(service), String(a.name)),
      "machines.disconnect": async (_c, a) => ({ closed: await disconnect(this.windows(service), String(a.name)) }),
      "machines.lend": (_c, a) => service("lend", { name: a.name, ...given(a, "named") }),
      "machines.unlend": (_c, a) => service("unlend", { name: a.name }),
      "machines.instances": () => service("instances", {}),
      "machines.use": async (_c, a) => this.relisted(String(a.name), await service("use", { name: a.name })),
      "machines.unuse": async (_c, a) => this.relisted(String(a.name), await service("unuse", { name: a.name })),
      "machines.folders": (_c, a) => service("folders", { name: a.name, ...given(a, "folders") }),
      // (2026-12-16) another Lighthouse of this server's (`lighthouse:<id>`): its own folders, asked of it (peerListing)
      "machines.listing": (_c, a) =>
        String(a.name).startsWith(PEER)
          ? this.peerListing(given(a, "name", "dir", "group", "alone"))
          : service("listing", { name: a.name, ...given(a, "dir") }),
      "machines.starting": (_c, a) =>
        service("starting", { what: a.what, machine: a.machine, ...given(a, "path", "folder", "port", "client") }),
      "machines.start": (_c, a) =>
        service("start", { what: a.what, machine: a.machine, ...given(a, "path", "folder", "port", "client") }),
    };
  }

  /** (step 34) The list read again once machine `name`'s entry changed (used as a client, or no longer), and told --
   * the home read's machines, the "+" -- before `got` is answered. */
  private async relisted(name: string, got: unknown): Promise<unknown> {
    await this.readList().catch(() => undefined);
    this.tell(name);
    return got;
  }

  /** What a window onto a main needs of it (windows.ts). */
  private windows(service: (op: string, args: Row) => Promise<unknown>): WindowsParts {
    return {
      home: this.p.home,
      folder: this.p.folder,
      unreachable: (name) => this.unreachable(name),
      servers: async () => (await service("servers", {})) as Row[],
    };
  }

  /** Its forwards closed, the service no longer followed. */
  close(): void {
    this.closed = true;
    this.following?.cancel();
    this.p.forwards.close();
  }
}
