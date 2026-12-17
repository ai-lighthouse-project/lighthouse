// (step 28) The apps that connected: processes Lighthouse did not start, each saying who it is in its hello (DESIGN.md,
// "Step 28"; protocols/README.md, "A connected app"). What the host knows of one is what it knows of an installed app
// -- its manifest -- and its backend is the connection it has now (backends/dialed.ts).
//
//   new Connected(store, logs, config)   the apps kept, read once (lighthouse.db's `connected_apps`); `config` the agent
//                                layer's, for `[start] group`
//   .over(installed)             the installed apps with these beside them (an installed app's name its own): what the
//                                host finds its apps by (apps.ts's `installed`), and the gate its principals by
//   .attach(host)                the host it serves them through (apps.ts's Apps, as it is made)
//   .socket(transport)           a socket an app connected on (connections/http/'s `/apps/connect`): `connect` over it
//   .connect(ends, host)         an app connecting on `ends`: its hellos said -- refused, saying why, as `check` says
//                                -- its manifest kept and found; then the connection its backend's (one it had before
//                                closed), and its instance opened as apps.open would: the group's open one where there
//                                is one to be, else a new one (its `open` handler asked) -- filed in the folder its
//                                hello's `place` names, made if new -- or the one its hello names
//   .check(hello, installed)     the app's hello read -> {name, manifest, data}, or why it is refused (a string)
//   .keep(name, data)            its manifest kept, as its hello said it (the last one wins)
//   .manifests()                 every app kept, by name: as its manifest says -- its [panel] too (C4b: its files
//                                asked of it, `panelFile`) -- and no folder (it is installed nowhere)
//   .holds(name), .dialed(name)  whether `name` is one of these (no installed app of its name); its process, else null
//   .listing()                   these, each its manifest and whether it runs: the Apps page's (the installer's catalog)
//   .forget(name, data)          one of these forgotten (the catalog's uninstall): refused while it runs, else its
//                                windows closed, its manifest dropped and its tools with it, its log deleted (`data`:
//                                its data folder too)
//   .process(name)               its DialedProcess, made once: connected or not
//   .panelFile(name, path)       (C4b) a file of its panel (`/` its entry), asked of its process (`panel_file`):
//                                {status, headers, body}; 503 while it isn't running
//   .listen                      (C4b) what opens the port of one with a panel as it connects (main.ts: the front's)
//   .show(group, id, link)       (C3b) its instance shown (apps.show): started by its hello's `launch` through the
//                                supervisor if it isn't running, waited for, then its `show` handler asked -> its
//                                hello's `window` ({pid, bundle, url}) for the page to bring it in front
//
// Kept so an app not running now is still known: its instances stay open, its tools are still listed to agents, a
// call to one answers that it isn't running.
import fs from "node:fs";
import path from "node:path";
import { checkedOf, installRefusal, parseManifest, tooNew, type Manifest } from "@lighthouse/protocol";
import { instanceDict, type AppPlaces } from "../interfaces/apps.ts";
import type { Connection as SocketSide, Transport } from "../interfaces/dispatch.ts";
import type { InstalledApps } from "../interfaces/installer.ts";
import type { SupervisorCalls } from "../interfaces/services.ts";
import type { Clock } from "../shared/clock.ts";
import type { Store } from "../shared/store.ts";
import { Connection, refusal, type MessageEnds, type Serve } from "./backends/connection.ts";
import { DialedProcess, overSocket } from "./backends/dialed.ts";
import { CALL_WAIT, Log, START_WAIT, SUPERVISOR_OWN, VERSION } from "./backends/process.ts";
import { servedCall, type ServeAs } from "./backends/streamed.ts";

export const OWNER = "apps";
export const TABLE = "connected_apps";
export const SCHEMA = `CREATE TABLE IF NOT EXISTS ${TABLE} (
    name     TEXT PRIMARY KEY,
    manifest TEXT NOT NULL,
    seen     REAL NOT NULL
)`;
/** (C3b) how Lighthouse starts each one while it isn't running: its hello's `launch`, the last one said */
export const LAUNCHES = "connected_launches";
export const LAUNCH_SCHEMA = `CREATE TABLE IF NOT EXISTS ${LAUNCHES} (
    name    TEXT PRIMARY KEY,
    launch  TEXT NOT NULL
)`;
/** a connected app started by its `launch`: its process's name, the supervisor's */
export const LAUNCHED = (name: string): string => `connected-${name}`;

/** where a connected app's log is kept: <home>/apps/<name>/log, as a hosted app's (a folder with no app.toml, which
 * the installer passes over) */
export const LOG = "log";
/** the command a connected app's manifest is read with where it names none: it is its own backend (its connection),
 * which nothing runs -- so its tools may be its backend's, as an installed app's with a [backend] are */
export const CONNECTED = "(connected: its own process)";
/** the group a connected app's instance goes in when its hello names none and [start] names none: the one `lighthouse
 * claude` starts in then (lighthouse/cli/config.py's DEFAULT_GROUP) */
export const DEFAULT_GROUP = "default";

/** A connected app's manifest's data, as Lighthouse reads it: its [backend] the connection where it says none. */
export function asConnected(data: object): object {
  return "backend" in data ? data : { ...data, backend: { command: [CONNECTED] } };
}

/** (C3b) How Lighthouse starts a connected app (its hello's `launch`): its command, its folder, what its environment adds. */
export interface Launch {
  command: string[];
  cwd?: string;
  env?: Record<string, string>;
}

/** A connected app's hello, read: its name, its manifest as Lighthouse holds it, and the data it was read from. */
export interface Said {
  name: string;
  manifest: Manifest;
  data: Record<string, unknown>;
}

/** What connecting an app needs of the host. */
export interface ConnectHost {
  /** what the app's backend asks, served as its app's */
  serve(name: string): Serve;
  /** the calls the platform serves it: its hello lists them */
  calls(name: string): string[];
  /** whether an installed app has that name */
  installed(name: string): boolean;
  /** the apps found again (the one just kept among them) */
  found(): void;
  now(): number;
  places(): AppPlaces;
  /** (C3b) the supervisor a connected app is started through, by its `launch` (none: started by none) */
  supervisor(): SupervisorCalls | null;
  /** Lighthouse's home: where an app it starts finds it (LIGHTHOUSE_HOME) */
  home: string;
  /** `[start] group`, else DEFAULT_GROUP: where `lighthouse claude` starts */
  defaultGroup(): Promise<string>;
  say(line: string): void;
}

/** The host as `attach` takes it: apps.ts's Apps. */
export interface AppsHost {
  readonly o: {
    serve: ServeAs;
    callsServed(app: string): string[];
    clock: Clock;
    home: { folder: string };
    supervisor?: SupervisorCalls | null;
  };
  places: AppPlaces;
  find(): unknown;
  say(line: string): void;
}

/** The installed apps' list, as the host reads it (apps.ts's AppsOptions' `installed`). */
export type Listed = InstalledApps & { dataFolder?(name: string): string };
/** `over`'s: the installed apps' list with these beside it, and the Connected that keeps them. */
export type ListedWith = Listed & { connected: Connected };

export class Connected {
  private store: Store;
  private appsFolder: string;
  private config: () => Promise<Record<string, unknown>>;
  private kept: Map<string, Record<string, unknown>> | null = null;
  private parsed = new Map<string, Manifest>();
  private processes = new Map<string, DialedProcess>();
  private installed: Listed | null = null;
  private host: ConnectHost | null = null;
  /** (C3b) the platform's address, once it listens (main.ts): what an app it starts connects to (LIGHTHOUSE_URL) */
  url: string | null = null;
  /** (C3b) each one's window, as its connection's hello said it: {pid, bundle, url} */
  private windows = new Map<string, Record<string, unknown>>();
  /** (C4b) its panel's origin opened, as one with a panel connects (main.ts: the front's listenApps) */
  listen: ((name: string) => void) | null = null;

  constructor(store: Store, appsFolder: string, config: () => Promise<Record<string, unknown>>) {
    this.store = store;
    this.appsFolder = appsFolder;
    this.config = config;
    store.declare({ name: TABLE, owner: OWNER, statements: [SCHEMA] });
    store.declare({ name: LAUNCHES, owner: OWNER, statements: [LAUNCH_SCHEMA] });
  }

  /** The installed apps with these beside them (module doc): an installed app's name its own; one of these never first
   * party. */
  over(installed: Listed): ListedWith {
    this.installed = installed;
    const view: ListedWith = {
      connected: this,
      found: () => {
        const got = installed.found();
        const apps = new Map(got.apps);
        for (const [n, m] of this.manifests()) if (!apps.has(n)) apps.set(n, m);
        return { ...got, apps };
      },
      firstParty: (m) => !this.holds(m.name) && installed.firstParty(m),
      origin: (folder) => installed.origin(folder),
    };
    if (installed.dataFolder) view.dataFolder = (name) => (installed.dataFolder as (n: string) => string)(name);
    return view;
  }

  /** The host its apps are served through, as it is made (apps.ts's Apps). */
  attach(apps: AppsHost): void {
    this.host = {
      serve: (name) => (call, args, incoming, serial) =>
        servedCall(apps.o.serve, name, call, args, incoming.whenCancelled, serial),
      calls: (name) => apps.o.callsServed(name),
      installed: (name) => !!this.installed?.found().apps.has(name),
      found: () => void apps.find(),
      now: () => apps.o.clock.now(),
      places: () => apps.places,
      supervisor: () => apps.o.supervisor ?? null,
      home: apps.o.home.folder,
      defaultGroup: async () => {
        const cli = (await this.config()).cli as Record<string, unknown> | undefined;
        return (typeof cli?.gatherer === "string" ? cli.gatherer.trim() : "") || DEFAULT_GROUP;
      },
      say: (line) => apps.say(line),
    };
  }

  /** A socket an app connected on (module doc) -> the side the socket hands its messages and its end. */
  socket(t: Transport): SocketSide {
    const { ends, side } = overSocket(t);
    if (this.host) this.connect(ends, this.host);
    else ends.close(); // (no host yet: none to serve it)
    return side;
  }

  /** Whether `name` is one of these: kept, and no installed app has its name. */
  holds(name: string): boolean {
    return this.rows().has(name) && !this.installed?.found().apps.has(name);
  }

  /** App `name`'s process if it is one of these (`holds`), else null. */
  dialed(name: string): DialedProcess | null {
    return this.holds(name) ? this.process(name) : null;
  }

  private rows(): Map<string, Record<string, unknown>> {
    if (this.kept) return this.kept;
    const got = new Map<string, Record<string, unknown>>();
    const db = this.store.read();
    if (db) {
      try {
        const has = db.prepare("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?").get(TABLE);
        if (has)
          for (const r of db.prepare(`SELECT name, manifest FROM ${TABLE}`).all() as {
            name: string;
            manifest: string;
          }[]) {
            try {
              const data = JSON.parse(r.manifest) as unknown;
              if (data && typeof data === "object" && !Array.isArray(data))
                got.set(r.name, data as Record<string, unknown>);
            } catch {
              // (a row that no longer reads: the app says it again when it connects)
            }
          }
      } finally {
        db.close();
      }
    }
    this.kept = got;
    return got;
  }

  /** Whether `name` is an app that connected (now or before). */
  has(name: string): boolean {
    return this.rows().has(name);
  }

  /** An app connecting on `ends` (module doc). */
  connect(ends: MessageEnds, host: ConnectHost): void {
    let name = "";
    const conn = new Connection(ends, "a connected app", (call, args, incoming, serial) =>
      host.serve(name)(call, args, incoming, serial),
    );
    void conn
      .exchange(
        () => ({ protocol: VERSION, calls: host.calls(name), pid: process.pid }),
        (theirs) => {
          const said = this.check(theirs, (n) => host.installed(n));
          if (typeof said === "string") return said;
          name = said.name;
          this.keep(said.name, said.data, host.now());
          host.found(); // (found now, its calls known for Lighthouse's hello)
          return null;
        },
      )
      .then(
        async (theirs) => {
          this.process(name).take(conn, typeof theirs.pid === "number" ? theirs.pid : null);
          this.heard(name, theirs, conn);
          try {
            await this.open(name, theirs, host);
          } catch (err) {
            host.say(`platform: ${name} connected, its instance not opened: ${(err as Error).message}`);
          }
        },
        (err: Error) => host.say(`platform: an app that connected was refused: ${err.message}`),
      );
  }

  /** A connected app's instance, as its hello says where (`connect`). */
  private async open(name: string, hello: Record<string, unknown>, host: ConnectHost): Promise<void> {
    const text = (k: string) => (typeof hello[k] === "string" ? (hello[k] as string).trim() : "");
    const group = text("group") || (await host.defaultGroup());
    const log = this.process(name).log;
    if (!group) {
      log.say("no group to open its instance in: its hello names none");
      return;
    }
    const was = text("instance");
    if (was) {
      try {
        await host.places().find(group, was, name);
        log.say(`its instance ${was} in ${group}, as before`);
        return;
      } catch {
        // (closed since: the one apps.open gives)
      }
    }
    const places = host.places();
    await places.load([group]); // (what is open there known: an instance opened before is no new one)
    const had = new Set(places.all().filter((x) => x.app === name && x.gatherer === group).map((x) => x.id));
    const i = await places.open(name, group, text("folder") || null, {}, "user");
    const where = text("place");
    if (where && !had.has(i.id) && places.file) {
      places.file(group, i.id, where); // (filed where it asks as it first opens: after that, where the user puts it)
      log.say(`its instance ${i.id} in ${group}, filed in ${where}`);
    } else log.say(`its instance ${i.id} in ${group}`);
  }

  /** The app's hello read (module doc): {name, manifest, data}, or why Lighthouse refuses it. `installed`: whether an
   * installed app has that name. */
  check(hello: Record<string, unknown>, installed: (name: string) => boolean): Said | string {
    const versions = refusal(
      VERSION,
      hello.protocol,
      `${String(hello.app || "the app")} (its lighthouse_app)`,
      "this Lighthouse",
    );
    if (versions) return versions;
    const data = hello.manifest;
    if (!data || typeof data !== "object" || Array.isArray(data))
      return (
        "its hello carries no manifest: an app Lighthouse did not start says who it is -- its app.toml's data, as " +
        "`manifest` (DESIGN.md, step 28)"
      );
    let m: Manifest;
    try {
      m = parseManifest(asConnected(data), null, { where: "its hello's manifest" });
    } catch (err) {
      return (err as Error).message;
    }
    const why = tooNew(m) || installRefusal(checkedOf(m), false);
    if (why) return why;
    if (installed(m.name))
      return (
        `an app named ${m.name} is installed here: a connected app may not take its name (uninstall it, or name ` +
        "this one otherwise)"
      );
    return { name: m.name, manifest: this.held(m), data: data as Record<string, unknown> };
  }

  /** App `name`'s manifest kept as `data` says it (its hello's): the last one wins. */
  keep(name: string, data: Record<string, unknown>, now: number): void {
    const text = JSON.stringify(data);
    const db = this.store.write(OWNER, TABLE);
    try {
      db.prepare(
        `INSERT INTO ${TABLE} (name, manifest, seen) VALUES (?, ?, ?) ` +
          "ON CONFLICT (name) DO UPDATE SET manifest = excluded.manifest, seen = excluded.seen",
      ).run(name, text, now);
    } finally {
      db.close();
    }
    this.rows().set(name, data);
    this.parsed.delete(name);
    const p = this.processes.get(name);
    if (p) p.label = this.manifests().get(name)?.label ?? name;
    if (this.manifests().get(name)?.panel) this.listen?.(name); // (C4b: its panel's origin)
  }

  /** Every app kept, by name, as Lighthouse holds it (module doc). One whose kept manifest no longer parses (an older
   * Lighthouse's) is left out until it connects again. */
  manifests(): Map<string, Manifest> {
    const out = new Map<string, Manifest>();
    for (const [name, data] of this.rows()) {
      let m = this.parsed.get(name);
      if (!m) {
        try {
          m = this.held(parseManifest(asConnected(data), null, { where: `${name}'s manifest, as it connected` }));
        } catch {
          continue;
        }
        this.parsed.set(name, m);
      }
      out.set(name, m);
    }
    return out;
  }

  /** App `name`'s backend process, made once (connected or not). */
  process(name: string): DialedProcess {
    let p = this.processes.get(name);
    if (!p) {
      p = new DialedProcess(name, new Log(path.join(this.appsFolder, name, LOG)), this.manifests().get(name)?.label);
      this.processes.set(name, p);
    }
    return p;
  }

  /** These, each its manifest and whether it runs now (`listing`, module doc). */
  listing(): { manifest: Manifest; running: boolean }[] {
    return [...this.manifests()]
      .filter(([name]) => this.holds(name))
      .map(([name, manifest]) => ({ manifest, running: this.connected(name) }));
  }

  /** App `name` forgotten (module doc), every group's records read first (the caller's) -> "connected". Error: it is
   * none of these (an installed app's name is the installed app's: never touched here), or it runs now -- forgotten,
   * it would connect again as it is. */
  async forget(name: string, data: boolean): Promise<string> {
    if (!this.holds(name)) throw new Error(`${name} isn't an app that connected here`);
    const label = this.manifests().get(name)?.label ?? name;
    if (this.connected(name))
      throw new Error(`${label} is running: stop it first, or it connects again as soon as it is forgotten`);
    const host = this.host;
    if (!host) throw new Error(`${label}: nothing serves the apps yet`);
    const places = host.places();
    for (const i of places.all().filter((x) => x.app === name)) await places.close(i.gatherer, i.id, "user");
    const db = this.store.write(OWNER, TABLE);
    try {
      db.prepare(`DELETE FROM ${TABLE} WHERE name = ?`).run(name);
    } finally {
      db.close();
    }
    const dl = this.store.write(OWNER, LAUNCHES);
    try {
      dl.prepare(`DELETE FROM ${LAUNCHES} WHERE name = ?`).run(name);
    } finally {
      dl.close();
    }
    this.windows.delete(name);
    this.rows().delete(name);
    this.parsed.delete(name);
    this.processes.delete(name);
    const folder = path.join(this.appsFolder, name);
    for (const f of fs.existsSync(folder) ? fs.readdirSync(folder) : [])
      if (f === LOG || f.startsWith(`${LOG}.`) || (data && f === "data"))
        fs.rmSync(path.join(folder, f), { recursive: true, force: true });
    try {
      fs.rmdirSync(folder); // (empty now: nothing of it left)
    } catch {
      // (not there, or its data kept)
    }
    host.found(); // (its tools gone from what agents are given)
    return "connected";
  }

  /** (C3b) What its hello says of its window and its launch: the window its connection's (gone with it), the launch
   * kept (the last said; none said: none kept). */
  private heard(name: string, hello: Record<string, unknown>, conn: { onEnd(fn: (why: string) => void): void }): void {
    const w = hello.window;
    if (w && typeof w === "object" && !Array.isArray(w)) {
      const got: Record<string, unknown> = {};
      const o = w as Record<string, unknown>;
      if (typeof o.pid === "number" && Number.isInteger(o.pid) && o.pid > 0) got.pid = o.pid;
      for (const k of ["bundle", "url"]) if (typeof o[k] === "string" && o[k]) got[k] = o[k];
      this.windows.set(name, got);
      conn.onEnd(() => {
        if (!this.connected(name)) this.windows.delete(name);
      });
    }
    const l = hello.launch as Record<string, unknown> | undefined;
    const command = l && typeof l === "object" && Array.isArray(l.command) ? l.command : null;
    if (command && command.length && command.every((x) => typeof x === "string" && x)) {
      const env = l?.env && typeof l.env === "object" && !Array.isArray(l.env) ? (l.env as Record<string, unknown>) : {};
      const launch = {
        command,
        ...(typeof l?.cwd === "string" && l.cwd ? { cwd: l.cwd } : {}),
        env: Object.fromEntries(Object.entries(env).filter((kv): kv is [string, string] => typeof kv[1] === "string")),
      };
      const db = this.store.write(OWNER, LAUNCHES);
      try {
        db.prepare(
          `INSERT INTO ${LAUNCHES} (name, launch) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET launch = excluded.launch`,
        ).run(name, JSON.stringify(launch));
      } finally {
        db.close();
      }
    }
  }

  /** (C3b) How Lighthouse starts app `name`: {command, cwd?}; null: it said none. */
  launchOf(name: string): Launch | null {
    const db = this.store.read();
    if (!db) return null;
    try {
      const has = db.prepare("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?").get(LAUNCHES);
      const row = has
        ? (db.prepare(`SELECT launch FROM ${LAUNCHES} WHERE name = ?`).get(name) as { launch: string } | undefined)
        : undefined;
      return row ? (JSON.parse(row.launch) as Launch) : null;
    } catch {
      return null;
    } finally {
      db.close();
    }
  }

  /** (C4b) A file of app `name`'s panel, `urlPath` as its origin was asked it (`/` its entry): its process's answer to
   * `panel_file` -- {status, headers, body}. Not running: 503, saying so; an answer that isn't one: 502. */
  async panelFile(name: string, urlPath: string): Promise<{ status: number; headers: Record<string, string>; body: Buffer }> {
    const label = this.manifests().get(name)?.label ?? name;
    const said = (status: number, text: string) => ({
      status,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
      body: Buffer.from(text, "utf8"),
    });
    let got;
    try {
      got = await this.process(name).request("panel_file", { path: urlPath }, CALL_WAIT);
    } catch (err) {
      if ((err as { kind?: unknown }).kind === "gone")
        return said(503, `${label} isn't running: its panel shows here once it connects`);
      return said(502, `${label}: ${(err as Error).message}`);
    }
    if ("stream" in got) {
      got.stream.close();
      return said(502, `${label}: its panel's file came as a stream`);
    }
    const d = got.value as Record<string, unknown> | null;
    if (!d || typeof d !== "object" || !(d.body instanceof Uint8Array))
      return said(502, `${label}: its panel's file came as no {status, headers, body}`);
    const headers: Record<string, string> = {};
    if (d.headers && typeof d.headers === "object")
      for (const [k, v] of Object.entries(d.headers)) if (typeof v === "string") headers[k] = v;
    return { status: Number(d.status) || 200, headers, body: Buffer.from(d.body.buffer, d.body.byteOffset, d.body.length) };
  }

  /** (C3b) Instance `id` of `group` shown (apps.show): its app started by its `launch` if it isn't running, and waited
   * for, then its `show` handler asked -> {shown, started, window, why?}. Error: no such instance, or not a connected
   * app's (a hosted app's opens in its panel). */
  async show(group: string, id: string, link: string | null): Promise<Record<string, unknown>> {
    const host = this.host;
    if (!host) throw new Error("nothing serves the apps yet");
    const i = await host.places().find(group, id);
    if (!this.holds(i.app)) throw new Error(`${i.app} is no app that connected here: it opens in its panel`);
    const label = this.manifests().get(i.app)?.label ?? i.app;
    let started = false;
    if (!this.connected(i.app)) {
      const launch = this.launchOf(i.app);
      const sup = host.supervisor();
      if (!launch || !sup)
        return { shown: false, started, window: null, why: `${label} isn't running, and Lighthouse has no way to start it` };
      await this.launch(i.app, launch, sup, host.home);
      started = true;
      const end = Date.now() + START_WAIT * 1000;
      while (!this.connected(i.app) && Date.now() < end) await new Promise((ok) => setTimeout(ok, 100));
      if (!this.connected(i.app))
        return { shown: false, started, window: null, why: `${label} was started but didn't connect within ${START_WAIT} s` };
    }
    let why: string | undefined;
    try {
      await this.process(i.app).request("show", { instance: instanceDict(i), ...(link ? { link } : {}) }, CALL_WAIT);
    } catch (err) {
      why = (err as Error).message; // (one that takes no `show`: its window may still be brought forward)
    }
    return { shown: true, started, window: this.windows.get(i.app) ?? null, ...(why ? { why } : {}) };
  }

  /** App `name` started through the supervisor as its `launch` says: in its folder, finding this home, its output in
   * its log, never restarted -- a process of its own once it runs, as the user would have started it. */
  private async launch(name: string, launch: Launch, sup: SupervisorCalls, home: string) {
    const proc = LAUNCHED(name);
    const was = (await sup.list()).find((x) => x.name === proc);
    if (was && was.state !== "exited") return; // (started already, connecting)
    if (was) await sup.collect(proc).catch(() => null);
    const env: Record<string, string> = {};
    for (const [k, v] of Object.entries(process.env))
      if (v !== undefined && !SUPERVISOR_OWN.includes(k) && !k.startsWith("LIGHTHOUSE_APP")) env[k] = v;
    Object.assign(env, launch.env ?? {}); // (as it was started: its PYTHONPATH, its PATH)
    env.LIGHTHOUSE_HOME = home;
    if (this.url) env.LIGHTHOUSE_URL = this.url;
    fs.mkdirSync(path.join(this.appsFolder, name), { recursive: true });
    this.process(name).log.say(`started by its launch: ${launch.command.join(" ")}`);
    await sup.start({
      name: proc,
      argv: launch.command,
      env,
      cwd: launch.cwd || home,
      stdin: "null",
      output: "log",
      log: path.join(this.appsFolder, name, LOG),
      restart: "never",
      labels: { kind: "connected", app: name },
    });
  }

  /** Whether app `name` is connected now. */
  connected(name: string): boolean {
    return this.processes.get(name)?.connected ?? false;
  }

  /** Every process, the platform ending: each connection closed. */
  async close(): Promise<void> {
    await Promise.all([...this.processes.values()].map((p) => p.stop()));
  }

  /** A connected app's manifest as Lighthouse holds it: installed in no folder -- its [panel]'s files its own, asked of it
   * (`panelFile`), never read from a disk here. */
  private held(m: Manifest): Manifest {
    return { ...m, folder: null };
  }
}
