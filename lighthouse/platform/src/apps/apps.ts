// The platform as the apps' host (application_layer/server/app_host.py's AppHost, its jobs that are apps/'; DESIGN.md,
// step 15, section 2): the apps found, their backends run, their events checked, stamped, written, read and followed
// (events.ts, writes.ts, live.ts), their tools called (tools.ts), their notifications, their messages to their agents
// and agents of their own (own_agents.ts), what they ask of the desktop app (native_pages.ts). It names no app: what it
// knows of one is its manifest.
//
// Where an instance is, who is attached and who may use it are relationships/' (AppPlaces, handed it by main.ts); a
// call bound to an instance is given the instance relationships/ holds. What the host does for an instance
// relationships/ asks of it as the instance opens, closes, sleeps, moves and is attached (interfaces/apps.ts's Host).
//
// The apps found are the installer's finding (InstalledApps): an app already running from the same folder, whose
// manifest and installed code are the same, is kept as it is; one no longer found (uninstalled) or changed (updated)
// has its backend stopped (`find`) -- one a platform before this one left running too (hosted.ts's `stopsOf`). A
// backend is a process of its own (`[backend] command`: process.ts) -- the supervisor's, the platform starting none
// itself -- started the first time it is needed; a backend in the platform's process (`[backend] python`) is no longer
// served (choice 10): it fails, with why.
//
// What it keeps, as events of the group an instance is in (HOST_RECORDS; records no policy groups) -- written behind,
// in order (writes.ts) -- and an app's backend told of its agents attached and detached behind too, in order
// (`tellBackend`):
//
//   app_call      {tool, ok}: a tool call it passed to the app, in the caller's channel (none: the user's)
//   app_notified  {id, key, title, text, show, where}: a notification the app sent the user (`notify`; notices.ts),
//                 open until
//   app_notice_settled  {id or key, how, by}: the app cleared it, or the user dismissed it (`settleNotice`)
//   app_access    {...}: what an agent may use changed, told it (relationships/' access: `tellAgent`)
//   (app_opened, app_named, app_regrouped, app_closed, app_attached, app_detached: relationships/', written here in order)
//
// A notification is the user's, never an agent's: what the platform shows of an instance's open ones it reads from
// these records (notices.ts's Kept), the page told as each is written (`told`).
//
// (Step 43, I5b) With several Lighthouse instances of one server (lighthouses.ts), an instance's backend runs on the
// Lighthouse instance that owns it alone: no backend is started here for another's (`backend`, `tellBackend`), and a tool
// call of another's -- an agent's, a panel's, a route's -- is asked of its owner whole (`call`: "app.tool", answered
// there as if made there, its access checked there), refused plainly while it is not running.
import fs from "node:fs";
import path from "node:path";
import { checkedOf, contextStream, mayRead, type Manifest } from "@lighthouse/protocol";
import {
  HOME_GROUP,
  type AppPlaces,
  type Caller,
  type EventType,
  type Host,
  type HostedApp,
  type Instance,
  type ToolResult,
} from "../interfaces/apps.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { DataThere } from "./backends/on_machine.ts";
import { Backend } from "./backends/backend.ts";
import { Contributions } from "./contributions.ts";
import { checkedInsert, hostType, readEvents } from "./events.ts";
import { Live, type Sub } from "./live.ts";
import { DesktopLinks } from "./backends/native_pages.ts";
import { made, settled } from "./notices.ts";
import { Messenger, OwnAgentsTable, worksInFolder } from "./own_agents.ts";
import { NoteFollows, waking } from "./note_follow.ts";
import { backendOf, closedElsewhere, Hosted, stopsOf, type Starts } from "./hosted.ts";
import { LOCAL } from "../interfaces/machines.ts";
import { servedAs, servedFile, servedThere } from "./backends/served_files.ts";
import { RemoteFilesRouting } from "./remote_files.ts";
import { filesMachines, type MachineChoice } from "../shared/files_machines.ts";
import { lastClosed, reopened } from "./background.ts";
import { Settings } from "./settings.ts";
import { servedCall } from "./backends/streamed.ts";
import { Tools } from "./tools.ts";
import { executorsOf, forAgents, isExecutorTool } from "./for_agents.ts";
import { Writer } from "./event_writes.ts";
import { format } from "./words.ts";
import { withClass } from "../shared/message_class.ts";
import type { Lighthouses } from "./lighthouses.ts";
import type { AppsOptions } from "./options.ts";
export type { AppsOptions } from "./options.ts";
export { Connected } from "./connected.ts";
export { waking } from "./note_follow.ts";

export const READ_MAX = 2000;
/** The access change's stream and author, as the agent reads it (access.py's STREAM, AUTHOR). */
export const ACCESS_STREAM = "Apps";
export const ACCESS_AUTHOR = "ag";
/** records that change what the page shows of the group's apps */
export const TOLD = ["app_notified", "app_notice_settled", "app_closed"];

/** Where no part keeps instances yet (before relationships/' instances): what asks of them is told so. */
export const NO_PLACES: AppPlaces = new Proxy({} as AppPlaces, {
  get(_t, prop) {
    if (prop === "get") return () => null;
    if (prop === "all") return () => [];
    if (prop === "agentsOf") return () => [];
    return () => Promise.reject(new AppError("no app window here: nothing keeps them", 404, "not_found"));
  },
});

export class Apps implements Host {
  readonly o: AppsOptions;
  places: AppPlaces = NO_PLACES;
  /** (I5b) the Lighthouse instances of the server, and whose each app instance is (`useLighthouses`); none: all this one's */
  lighthouses: Lighthouses | null = null;
  readonly hostedApps = new Map<string, Hosted>();
  broken = new Map<string, string>();
  /** one more each time the apps found change (`find`) */
  version = 0;
  readonly live: Live;
  readonly tools: Tools;
  readonly remoteFiles = new RemoteFilesRouting(this);
  readonly contributions: Contributions;
  readonly settings: Settings;
  readonly ownAgents: OwnAgentsTable;
  readonly messenger: Messenger;
  /** (1.6) an executor's notes to its agents -- (1.12) and any app's of a kind that `wakes` -- each the message that
   * wakes one whose turn is over, else followed */
  readonly notes: NoteFollows;
  readonly writer: Writer;
  /** the page told a group's notifications or its instances' word changed, as written (the hub's ring) */
  told: ((group: string) => void) | null = null;
  /** told the apps found changed */
  appsChanged: (() => void) | null = null;
  /** (background.ts) `listed`: told what is listed of an app changed, the apps found the same (the installer's version
   * moved on); `closeAll`: every instance of app `name` this Lighthouse instance owns, closed as the user closes one */
  background: { listed(): void; closeAll(name: string): Promise<void> } | null = null;
  private backendsTold = new Map<string, Promise<void>>();
  private over = false;
  /** the desktop app's link, while it is open: handed to each backend that comes up (native_pages.ts) */
  private readonly desktop = new DesktopLinks({
    manifests: () => [...this.hostedApps].map(([n, h]) => [n, h.manifest]),
    hasBackend: (n) => this.hasBackend(n),
    backend: (n) => this.backend(n),
  });

  constructor(o: AppsOptions) {
    this.o = o;
    this.live = new Live((s) => this.read(s.app, s.instance, s.types, s.after, s.channel));
    this.tools = new Tools(
      {
        need: (name) => this.lighthouses?.apps?.need(name, this.hosted(name)) ?? this.need(name), // (2026-12-15)
        backend: (name, on) => this.backend(name, on),
        openFile: (instance, args) => this.remoteFiles.open(instance, args),
        mayUse: (instance, caller) => this.mayUse(instance, caller),
        record: (instance, kind, payload, channel) => this.record(instance, kind, payload, channel),
        lighthouses: () => this.lighthouses, // (I5b: another Lighthouse instance's, asked of it)
      },
      this.live,
    );
    this.contributions = new Contributions(() => new Map([...this.hostedApps].map(([n, h]) => [n, h.manifest])));
    this.settings = new Settings(o.home.settingsFile);
    this.ownAgents = new OwnAgentsTable(o.store);
    this.messenger = new Messenger(o.agents, this.ownAgents, () => this.places);
    this.notes = new NoteFollows(o.agents, this.messenger);
    this.writer = new Writer(
      {
        db: o.home.logDatabase, // (in the home's data folder: its server's, for an instance)
        log: (op, args) => o.log.call(op, args),
        runsUnder: async (group) => String(await o.agents.call("runs_under", { group })),
        say: (line) => this.say(line),
      },
      (group, events) => this.written(group, events),
    );
    o.installed.connected?.attach(this); // (step 28: the apps that connected served through this host)
    this.find();
  }

  say(line: string): void {
    (this.o.say ?? ((l: string) => process.stderr.write(`${l}\n`)))(line);
  }

  // -- the apps

  /** The apps found, read again (module doc) -> the names {added, gone, changed}. */
  find(): { added: string[]; gone: string[]; changed: string[] } {
    const { apps: manifests, broken, codes } = this.o.installed.found();
    const code = (n: string) => codes?.get(n) ?? null;
    const was = new Map(this.hostedApps);
    const same = new Set([...manifests].filter(([n, m]) => was.get(n)?.same(m, code(n))).map(([n]) => n));
    const stopped = [...was].filter(([n]) => !same.has(n));
    const sorted = (xs: string[]) => xs.sort();
    const gone = sorted([...was.keys()].filter((n) => !manifests.has(n)));
    const changed = sorted([...was.keys()].filter((n) => manifests.has(n) && !same.has(n)));
    const added = sorted([...manifests.keys()].filter((n) => !was.has(n)));
    const brokenMoved = broken.size !== this.broken.size || [...broken.keys()].some((k) => !this.broken.has(k));
    const moved = !!(added.length || gone.length || changed.length) || brokenMoved;
    this.hostedApps.clear();
    for (const [n, m] of manifests) this.hostedApps.set(n, same.has(n) ? was.get(n)! : new Hosted(m, code(n)));
    this.broken = new Map(broken);
    if (moved) this.version += 1;
    const stops = stopped.flatMap(([n, h]) => stopsOf(h, !manifests.has(n), code(n), this.o.supervisor ?? null));
    this.desktop.changed([...gone, ...changed], stops); // (the desktop app's link handed to their new backends)
    if (moved) {
      this.contributions.wake(); // (what they add read again by its watchers)
      try {
        this.appsChanged?.();
      } catch {
        // the page told or not, the apps are found
      }
    }
    return { added, gone, changed };
  }

  hosted(name: string): Hosted | null {
    return this.hostedApps.get(name) ?? null;
  }

  apps(): Map<string, HostedApp> {
    return new Map(this.hostedApps);
  }

  /** The manifests of the apps found, by name. */
  private manifests(): Map<string, Manifest> {
    return new Map([...this.hostedApps].map(([name, h]) => [name, h.manifest]));
  }

  /** The apps an agent may be told of (for_agents.ts): every app found but the page's own, Lighthouse's that give agents
   * nothing, and the executors -- by name. */
  forAgents(): Manifest[] {
    return forAgents(this.manifests(), (m) => this.o.installed.firstParty(m), this.lighthouses?.apps); // (2026-12-15)
  }

  /** The apps found with the [executor] role, by name (for_agents.ts). */
  executors(): Manifest[] {
    return executorsOf(this.manifests());
  }

  /** Whether `name` (`<app>_<tool>`) is an executor's tool: an agent's translations', listed to none. */
  isExecutorTool(name: string): boolean {
    return isExecutorTool(name, this.executors());
  }

  /** The app found, or AppError 404. */
  need(name: string): Hosted {
    const h = this.hostedApps.get(name);
    if (!h) throw new AppError(`${name}: no such app`, 404);
    return h;
  }

  hasBackend(app: string): boolean {
    const connected = this.o.installed.connected; // (step 28: one that connected has one while it is)
    if (connected?.holds(app)) return connected.connected(app);
    const m = this.hostedApps.get(app)?.manifest;
    return !!m && !!(m.backend.command.length || m.backend.python);
  }

  /** The app's backend, started the first time it is needed (module doc) -- for instance `on`, the one on the machine
   * it runs on (step 23). AppError: none, or it failed to start; its machine unreachable, saying so; (I5b) `on`
   * another Lighthouse instance's, whose backend runs there alone. */
  backend(name: string, on: Pick<Instance, "machine"> | null = null): Promise<Backend> {
    let h: Hosted;
    try {
      h = this.need(name);
    } catch (err) {
      return Promise.reject(err);
    }
    return backendOf(h, this.starts, on);
  }

  /** What starting a backend needs of the host (hosted.ts). */
  private get starts(): Starts {
    return {
      serve: (name, machine) => (call, args, incoming, serial) =>
        machine && machine !== LOCAL && call === "data.folder"
          ? this.dataThere.of(name, machine) // (step 27.3: a backend on another machine keeps its data there)
          : this.served(name, call, args, incoming.whenCancelled, serial),
      calls: (name) => this.o.callsServed(name),
      served: (name) => (instance, named) => this.servedFile(name, instance, named),
      appsFolder: this.o.home.appsFolder,
      sdk: this.o.sdk ?? null,
      supervisor: this.o.supervisor ?? null,
      machines: this.o.machines ?? null,
      started: (name, b) => this.desktop.started(name, b),
      dialed: (name) => this.o.installed.connected?.dialed(name) ?? null, // (step 28: a connected app's connection)
      elsewhere: (id) => this.lighthouses?.elsewhere(id) ?? null, // (I5b: another Lighthouse instance's runs there)
      ...(this.o.place ? { place: this.o.place } : {}),
    };
  }

  /** A call the app's backend made, served (backends/streamed.ts's `servedCall`). */
  private served(
    name: string,
    call: string,
    args: Record<string, unknown>,
    cancelled: Promise<void>,
    serial: number,
  ): Promise<unknown> {
    return servedCall(this.o.serve, name, call, args, cancelled, serial);
  }

  /** (step 27.3) An app's data folders on each machine. */
  readonly dataThere = new DataThere(
    () => this.o.machines ?? null,
    (...args) => this.remoteFiles.folder(...args),
  );

  /** App `name`'s data folder, <home>/apps/<name>/data: made (the installer's, where it says). */
  dataFolder(name: string): string {
    if (this.o.installed.dataFolder) return this.o.installed.dataFolder(name);
    const folder = path.join(this.o.home.appsFolder, name, "data");
    fs.mkdirSync(folder, { recursive: true });
    return folder;
  }

  private servedFile(name: string, instance: Instance | null, named: unknown) {
    const m = this.need(name).manifest; // (an answer naming no file: 502, servedFolders' -- both ways below ask it)
    if (instance && instance.app !== name) throw new AppError(`${instance.id}: not an instance of ${name}`, 403);
    if (instance?.machine && instance.machine !== LOCAL) return servedThere(m, instance, named, this.o.machines);
    const real = servedFile(m, named, [this.dataFolder(name), instance ? instance.folder : null, m.folder]);
    return { path: real, ...servedAs(real, named as Record<string, unknown>) };
  }

  /** Every backend stopped, and what is left to write written. Once. */
  async close(): Promise<void> {
    if (this.over) return;
    this.over = true;
    this.live.over = true;
    this.notes.close();
    // (each a supervisor's process, let go of, to be attached again by the next platform -- one still starting let go
    // of once it has started, not waited for: its hello may come up to START_WAIT later. Left out, it was the app's
    // backend for good, retrying its supervisor forever once that was gone: apps.test.ts's file never ended, 2026-12)
    for (const h of this.hostedApps.values())
      void h.starting?.then(
        (b) => b.detach(),
        () => {},
      );
    await Promise.all(
      [...this.hostedApps.values()].flatMap((h) => h.backends().map((b) => b.detach().catch(() => {}))),
    );
    await this.writer.close();
  }

  // -- what relationships/ asks (Host)

  async opened(instance: Instance, args: Record<string, unknown>) {
    reopened(this, instance.app); // (background.ts: stopped from the Dock, its background work runs again)
    const remote = this.remoteFiles.opened(instance);
    if (remote) return remote;
    if (!this.hasBackend(instance.app)) return { title: instance.title, data: instance.data };
    const got = await (await this.backend(instance.app, instance)).open(instance, args);
    return { title: got.title, data: got.data };
  }

  async closed(instance: Instance, by: string): Promise<void> {
    lastClosed(this, instance); // (background.ts: an app that stops when closed, its process ended once none is open)
    await this.movedFrom(instance);
    this.tell(instance, { ag: "instance", attached: [], name: instance.name, closed: by }); // its panels: by whom
    this.contributions.closed(instance.id); // its badges taken off
  }

  /** (1.23) The machines a Files instance shown on `current` can show (shared/files_machines.ts). */
  filesMachines(current: string, view: string): MachineChoice[] {
    return filesMachines(this.o.machines ?? null, current, view);
  }

  /** Its backend told it closed, where it ran (`closed`'s, and 1.23's move away). */
  async movedFrom(instance: Instance): Promise<void> {
    if (this.hasInstanceBackend(instance))
      await this.backend(instance.app, instance).then(
        (b) => b.close(instance),
        (err: unknown) => closedElsewhere(instance, err, (line) => this.say(line)), // (its machine gone: step 25.3)
      );
  }

  async sleep(instance: Instance): Promise<void> {
    if (this.hasInstanceBackend(instance)) await (await this.backend(instance.app, instance)).sleep(instance);
  }

  async folded(instance: Instance, was: string, title: string): Promise<void> {
    if (!this.hasInstanceBackend(instance)) return;
    try {
      await (await this.backend(instance.app, instance)).folded(instance, was, title);
    } catch (err) {
      this.say(`platform: ${instance.app} kept nothing of ${was} for ${instance.gatherer}: ${(err as Error).message}`);
    }
  }

  async takesOver(app: string, instance: Instance): Promise<number> {
    if (this.remoteFiles.applies(app, instance)) return 0;
    try {
      return await (await this.backend(app, instance)).takesOver({ ...instance, app });
    } catch {
      return 0;
    }
  }

  /** Its backend told agent `channel` attached (its backend started for it) or detached: after, on the app's own
   * queue, in the order they came -- so whoever attached it is answered at once, whatever the backend's handler does.
   * One closed meanwhile is told nothing more. */
  tellBackend(instance: Instance, channel: string, attached: boolean): void {
    if (!this.hasInstanceBackend(instance) || this.lighthouses?.elsewhere(instance.id)) return; // (I5b: its owner's backend)
    const name = instance.app;
    const next = (this.backendsTold.get(name) ?? Promise.resolve()).then(async () => {
      const i = this.places.get(instance.id);
      const h = this.hostedApps.get(name);
      if (!i || !h || i.app !== name || this.over) return; // closed, its app gone, or the host
      try {
        if (attached) await (await this.backend(name, i)).attached(i, channel);
        else if (h.app) await h.app.detached(i, channel);
      } catch (err) {
        if (!this.over)
          this.say(
            `platform: ${name} not told ${channel} was ${attached ? "attached to" : "detached from"} ${instance.id}: ` +
              `${(err as Error).name}: ${(err as Error).message}`,
          );
      }
    });
    this.backendsTold.set(name, next);
  }

  /** Each backend told of every attachment and detachment made so far, waited for: for tests. */
  async toldBackends(): Promise<void> {
    await Promise.all([...this.backendsTold.values()]);
  }

  record(instance: Instance, kind: string, payload: Record<string, unknown>, channel: string | null = null): void {
    if (instance.gatherer === HOME_GROUP) return; // the home's own: relationships/ keeps it, no record of it
    const props: Record<string, unknown> = {
      app: instance.app,
      instance: instance.id,
      ...(channel ? { channel } : {}),
    };
    const event = { type: kind, payload: { ...payload, at: this.o.clock.now() } };
    this.write(instance.gatherer, props, [event], [hostType(kind)]);
  }

  write(
    group: string,
    properties: Record<string, unknown>,
    events: Record<string, unknown>[],
    types: EventType[],
  ): void {
    this.writer.put({ group, properties, events, types });
  }

  flush(): Promise<void> {
    return this.writer.flush();
  }

  chosen(key: string): Record<string, unknown> {
    return this.settings.chosen(key);
  }

  keep(name: string, key: string, value: unknown): void {
    this.settings.keep(name, key, value);
  }

  opensWithAgent(m: Manifest): boolean {
    return this.settings.opensWithAgent(m);
  }

  /** An agent told of a change of the instances it may use (relationships/' access's `settle`): `text`, a message in
   * its
   * conversation from the stream "Apps", and `record` kept beside it (`app_access`), both in its channel. */
  tellAgent(group: string, channel: string, text: string, record: Record<string, unknown>): void {
    const own = { app: String(record.app || "apps"), instance: String(record.instance || "") };
    const said = contextStream(ACCESS_STREAM, ACCESS_AUTHOR, text, this.o.clock.now());
    const kept = { type: "app_access", payload: { ...record, at: this.o.clock.now() }, properties: own };
    this.write(group, { channel }, [{ ...said, properties: own }, kept], [hostType("app_access")]);
  }

  // -- notifications to the user, an app's own messages to its agents

  /** A notification of app `name`'s to the user, for one whose manifest asks `notify`: recorded in the instance's
   * group (`app_notified`), the page told once it is written -> its id. */
  notify(name: string, instance: Instance, title: unknown, text: unknown, key: unknown, show: unknown, where: unknown) {
    const m = this.need(name).manifest;
    if (instance.app !== name) throw new AppError(`${instance.id}: not an instance of ${name}`, 403);
    if (!m.capabilities.notify)
      throw new AppError(`${m.label} does not ask to send notifications (capabilities.notify)`, 403);
    const got = made(title, text ?? "", key, show, where);
    this.record(instance, "app_notified", got);
    return got.id as string;
  }

  /** The instance's open notification `which` (its id, or every one of that key) settled: dismissed by the user, or
   * cleared by its app (`name`, by "app"). */
  async settleNotice(gatherer: string, id: string, which: unknown, by = "user", name: string | null = null) {
    const i = await this.places.find(gatherer, id, name ?? undefined);
    this.record(i, "app_notice_settled", { ...settled(which, by === "app" ? "cleared" : "dismissed"), by });
  }

  /** A message of app `name`'s to an agent attached to `instance`, as the user (`message_agents`); `said` (1.11):
   * what it is, of its [[messages]] (agents/said.ts's `appSaid`); none: the user's words, as before. */
  async sendAgent(name: string, instance: Instance, channel: unknown, text: unknown, said?: object): Promise<void> {
    this.mayMessage(name, instance);
    if (!this.places.agentsOf(instance.id).includes(channel as string))
      throw new AppError(`${String(channel)}: not an agent attached to this ${this.need(name).manifest.label}`, 403);
    if (typeof text !== "string" || !text.trim()) throw new AppError("send_agent: what to say?");
    await this.messenger.send(instance.gatherer, String(channel), text, name, said ?? null);
  }

  /** The working directory for an app's agents when they have no directory of their own. */
  agentWorkspace(app: string): string {
    return path.join(this.o.home.appsFolder, app, "agent");
  }

  declareAgents(instance: Instance, manifest: Manifest): Promise<string[]> {
    return this.messenger.declared(instance, manifest, this.agentWorkspace(instance.app));
  }

  /** A new agent of app `name`'s own, attached to `instance`, started with `text` -> its channel: in the folder the
   * app names, else the instance's (an app that works in its folder: `worksInFolder`), else the app's agent
   * workspace. */
  async startAgent(name: string, instance: Instance, text: unknown, o: Record<string, unknown> = {}): Promise<string> {
    const m = this.mayMessage(name, instance);
    if (typeof text !== "string" || !text.trim()) throw new AppError("start_agent: its first message?");
    const where = (o.folder as string) || (worksInFolder(m) ? instance.folder : null) || this.agentWorkspace(name);
    fs.mkdirSync(where, { recursive: true });
    const folder = path.basename(where.replace(/\/+$/, ""));
    const said = (o.name as string) || format(m.agent.name, { app: m.label, folder });
    const harness = (o.harness as string) || null;
    const kind = o.said && typeof o.said === "object" ? (o.said as Record<string, unknown>) : null; // (1.16) agents.start's kind
    return this.messenger.start(instance, text, said, harness, (o.model as string) || null, where, kind);
  }

  private mayMessage(name: string, instance: Instance): Manifest {
    const m = this.need(name).manifest;
    if (instance.app !== name) throw new AppError(`${instance.id}: not an instance of ${name}`, 403);
    if (!m.capabilities.message_agents)
      throw new AppError(`${m.label} does not ask to message its agents (capabilities.message_agents)`, 403);
    return m;
  }

  async mayUse(instance: Instance, caller: Caller): Promise<boolean> {
    return !!(await this.places.mayUse(instance, caller));
  }

  /** Whether an app may put events in, or read them from, the channel of agent `channel`: one attached to the instance,
   * or one that may use it (a group's app, used by an agent of the group attached to none). */
  async reaches(instance: Instance, channel: string): Promise<boolean> {
    if (this.places.agentsOf(instance.id).includes(channel)) return true;
    return this.mayUse(instance, { channel, gatherer: instance.gatherer });
  }

  /** Why agent `channel` of `gatherer` must not change `path` with its harness's own edit tools: the first refusal of
   * an app whose manifest asks `edit_guard` with an instance in its group -- each asked, its backend deciding by its
   * open files and folders -- whatever task the agent is in (2026-12-10: every agent of the group may use the editor
   * it is sent to); null: it may (an app that fails to say lets it be).
   *
   * TO MOVE: the guard belongs in the executor app, the one place agents' file writes go through (step 23): it would
   * ask the editor apps itself before each write, rather than the platform forwarding the question for the harness's
   * hook and the executor (edits.check). Kept here as it is until then. */
  async guard(gatherer: string, channel: string, filePath: string): Promise<string | null> {
    for (const i of (await this.places.listed(gatherer)).instances) {
      if (!this.hostedApps.get(i.app)?.manifest.capabilities.edit_guard) continue;
      const said = await this.backend(i.app, i)
        .then((b) => b.guard(i, filePath, { channel, gatherer }))
        .catch(() => null);
      if (said) return String(said);
    }
    return null;
  }

  // -- events

  /** An app's `events` put into its instance's group, after the host's checks (events.ts's `checkedInsert`); with
   * `channel`, one of the instance's agents'. (1.6) An executor's note to an agent whose turn is over is the message
   * that starts its next turn instead (note_follow.ts's NoteFollows `woken`); (1.12) so is any app's note of a kind its
   * [[messages]] say `wakes` (`waking`), its other notes written as they are. */
  async insert(name: string, instance: Instance, events: unknown, channel: string | null = null): Promise<void> {
    const m = this.need(name).manifest;
    if (instance.app !== name) throw new AppError(`${instance.id}: not an instance of ${name}`, 403);
    if (instance.gatherer === HOME_GROUP)
      throw new AppError(`${instance.id}: the home's own -- in no group, it keeps no events`, 409);
    if (channel !== null && channel !== undefined && !(await this.reaches(instance, channel)))
      throw new AppError(`${channel}: not an agent that may use this ${m.label}`, 403);
    const named = { ...instance, name: (this.places.get(instance.id) ?? instance).name };
    const merged = async () => this.writer.log.oneLog();
    const [checked, types] = await checkedInsert(m, named, events, channel ?? null, merged, () => this.o.clock.now());
    const out = checked.map((e) => withClass(m, e));
    const wakes = m.executor ? out : out.filter((e) => waking(m, e));
    const woke = channel && wakes.length ? await this.notes.woken(name, instance.gatherer, channel, wakes) : wakes;
    const left = wakes === out ? woke : [...out.filter((e) => !wakes.includes(e)), ...woke];
    if (left.length) this.write(instance.gatherer, channel ? { channel } : {}, left, types);
  }

  /** The events of `types` the app may read (its manifest's `may_read`), oldest first: its own types and the host's
   * records of it, this instance's only; the context types, those it inserted for this instance; any other its
   * capabilities name, its agents' only. */
  async read(name: string, instance: Instance, types: string[], after = 0, channel: string | null = null, limit = 500) {
    const m = this.need(name).manifest;
    if (instance.app !== name) throw new AppError(`${instance.id}: not an instance of ${name}`, 403);
    const refused = types.filter((t) => !mayRead(checkedOf(m), t));
    if (refused.length) throw new AppError(`${refused.join(", ")}: not event types ${name} may read`, 403);
    const attached = this.places.agentsOf(instance.id);
    if (channel !== null && channel !== undefined && !(await this.reaches(instance, channel)))
      throw new AppError(`${channel}: not an agent that may use this ${m.label}`, 403);
    const appEvents = async (args: Record<string, unknown>) =>
      (await this.o.agents.call("app_events", args)) as Record<string, unknown>[];
    const most = Math.min(Math.max(1, limit), READ_MAX);
    return readEvents(appEvents, instance, types, after, channel ?? null, attached, most);
  }

  /** A panel following the instance (live.ts): each new event of `types` (`channel`: in that agent's channel alone),
   * and -- with `messages` -- what its backend sends its panels; and how to stop. */
  async subscribe(
    name: string,
    instance: Instance,
    types: string[],
    after = 0,
    messages = true,
    channel: string | null = null,
  ): Promise<[Sub, () => void]> {
    const m = this.need(name).manifest;
    const refused = types.filter((t) => !mayRead(checkedOf(m), t));
    if (refused.length) throw new AppError(`${refused.join(", ")}: not event types ${name} may read`, 403);
    if (channel !== null && channel !== undefined && !(await this.reaches(instance, channel)))
      throw new AppError(`${channel}: not an agent that may use this ${m.label}`, 403);
    return this.live.follow(name, instance, types, after, messages, channel ?? null);
  }

  follow(name: string, instance: Instance, types: string[], after: number, messages: boolean, channel: string | null) {
    return this.live.follow(name, instance, types, after, messages, channel);
  }

  tell(instance: Pick<Instance, "id">, message: unknown): void {
    this.live.tell(instance, message);
  }

  panelsOf(instance: Pick<Instance, "id">): number {
    return this.live.panelsOf(instance);
  }

  /** The word that `group` changed (null: any): its subscriptions read again. */
  rung(group: string | null): void {
    this.live.rung(group);
  }

  /** The instance's word -- its name, its agents -- told its panels at once, and the home read again (`told`). */
  ring(instance: Instance): void {
    const now = this.places.get(instance.id) ?? instance;
    this.tell(instance, { ag: "instance", attached: this.places.agentsOf(instance.id), name: now.name });
    try {
      this.told?.(now.gatherer);
    } catch {
      // the home has it with its record's write all the same
    }
  }

  /** Written: the group's subscriptions read again, and the page told, for a record that changes what it shows. */
  private written(group: string, events: Record<string, unknown>[]): void {
    this.rung(group);
    if (!this.told || !events.some((e) => TOLD.includes(String(e.type)))) return;
    try {
      this.told(group);
    } catch {
      // the page reads it next time all the same
    }
  }

  // -- tools, requests, panels, schedules, the desktop app

  call(
    name: string,
    instance: Instance,
    tool: string,
    args: Record<string, unknown>,
    caller: Caller,
    fromPanel = false,
    reachesAll = false,
    pageWait?: number,
    signal?: AbortSignal,
  ): Promise<ToolResult> {
    return this.tools.call(name, instance, tool, args, caller, fromPanel, reachesAll, pageWait, signal);
  }

  answerPanel(instance: Pick<Instance, "id">, cid: string, result: unknown): void {
    this.tools.answerPanel(instance, cid, result);
  }

  request: RemoteFilesRouting["request"] = (...args) => this.remoteFiles.request(...args);

  hasInstanceBackend(instance: Instance): boolean {
    return this.hasBackend(instance.app) && !this.remoteFiles.applies(instance.app, instance);
  }

  /** App `name`'s settings changed by the user: its backend told, if it runs. */
  settingsChanged(name: string, settings: Record<string, unknown>): void {
    this.hostedApps.get(name)?.app?.settingsChanged({ ...settings });
  }

  /** The desktop app connected: its link handed to the apps that ask `native_view`, and to each backend of theirs that
   * comes up while it is open (native_pages.ts) -> what takes each message from the desktop app (null: the link gone).
   * */
  nativeLink(send: (text: string) => void): Promise<(text: string | null) => void> {
    return Promise.resolve(this.desktop.open(send));
  }
}

export { type Sub };
