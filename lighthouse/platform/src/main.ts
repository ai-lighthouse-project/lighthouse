// THE PLATFORM IN TYPESCRIPT (DESIGN.md, "Step 15"): `node lighthouse/platform/dist/platform.mjs --home H ...`, with the
// Python server's flags (application_layer/server/__main__.py), as the home's web service runs it -- the supervisor's
// (lighthouse/cli/supervised.py: `--agents supervised`), or a test's (the harness's LIGHTHOUSE_TEST_SERVER). The only module
// that imports the parts (DESIGN.md, section 2, rule 1): it builds them in order and hands each the interfaces it
// needs.
//
// The parts (DESIGN.md, Step 15b): connections/ (http: HTTP and WebSockets, the page's files, each app's origin, the
// desktop link; dispatch: every call checked once and handed to its part; services: the agent service, the log
// service, the machines service, the supervisors and the jobs run by the home's; forwards: a port of another machine
// listened for on the home -- the network is connections/' alone, and a program runs as a supervisor's job alone),
// relationships/ (titles, the list's tree and its tasks, coordinators' scopes, marks, access, which window serves a
// call), apps/ (the apps' backends and windows, their events, notices, schedules, settings, contributions, own agents,
// native views, the control routes), overview/ (the home assembled, its shared read, patches by topic), agents/ (an
// agent's pane, the public agents.* calls, starts, `config`, avatars, idle agents put away), files/ (a folder's files
// read for an app's panel, what the actors changed of them, the edit guard), connections/mcp/ (agents' way to agents/'
// tools for the apps), installer/ (which apps are installed, the catalog, the first run, the agents' requests to
// install), machines/ (the machines the home reaches, each one's supervisor), updates/ (Lighthouse's own update, the
// `lighthouse update` command's work run as jobs).
//
//   --home DIR            Lighthouse's home (LIGHTHOUSE_HOME, else ~/.lighthouse)
//   --host H, --port N    where its page listens (127.0.0.1:4200; port 0: any free one)
//   --ready-file FILE     once it listens, its address (http://HOST:PORT) written there, whole or not at all
//   --agents supervised   its agent service the supervisor's: waited for, never started here; its lifeline watched
//                         (socket: the same, the agent service waited for; in-process, loopback: refused -- the
//                         platform reaches its agents over the socket alone, DESIGN.md section 5)
//   --clock-behind S      its clock, and its apps', held S seconds behind the computer's (a test's)
//   --live-updates        (default) its address told the agent service (`serve_at`) and kept in run/address.json
//   --watch-stdin         stopped once its standard input closes (a test's server)
//   --test-control        the harness's control routes (/_test/...)
//   --build, --no-build   in a checkout, the page built first where it is missing or older than its source: a job of
//                         the supervisor it runs under (under none -- a platform started on its own -- not checked,
//                         said so)
//   --routes              its routes listed, and stop
//   --first-run           (default) the home's first run: the apps of Lighthouse's index it never had installed, in the
//                         background (installer/first_run.ts; --no-first-run: none, as the harness's platforms)
//   --out FILE            the page written to FILE with its data inside it (the home's snapshot, the avatars as kept),
//                         and stop: the agent service asked as a client, nothing else written
//   --open                not done here: said and let be
import fs from "node:fs";
import path from "node:path";
import { checkedOf } from "@lighthouse/protocol";
import { Agents, executorParts } from "./agents/agents.ts";
import { Avatars } from "./agents/avatars.ts";
import { stopCommandsOf } from "./agents/closed_commands.ts";
import { answers as appAnswers, startApp, callbacks as appCallbacks, full } from "./apps/calls.ts";
import { addControlRoutes } from "./apps/test_control.ts";
import { Apps, Connected } from "./apps/apps.ts";
import { opensOf } from "./apps/background.ts";
import { closeAllOf } from "./apps/instances_there.ts";
import { Panels } from "./apps/panels.ts";
import { Kept, logsRead } from "./apps/notices.ts";
import { addRoutes as addAppRoutes, appApi, listedApps } from "./apps/routes.ts";
import { startLiveApps } from "./apps/live_start.ts";
import { lighthousesFor } from "./apps/tools_there.ts";
import { PanelsThere } from "./apps/panels_carried.ts";
import { homeInstances } from "./apps/instances_there.ts";
import { PEER_PREFIX, PeerLaunch } from "./shared/peer_launch.ts";
import { executorOpening, start as startAgent } from "./agents/starts.ts";
import { storeDraftImages } from "./agents/draft_images.ts";
import { linksDefault, listedWithOnTask, shownSettings } from "./apps/settings.ts";
import { Files, HeadlessFilesPanel } from "./files/files.ts";
import { docsHere } from "./files/there.ts";
import { writeOut } from "./connections/http/page_files.ts";
import { Http } from "./connections/http/http.ts";
import { windowMain } from "./connections/http/window.ts";
import { backendCalls, Dispatch, systemOf } from "./connections/dispatch/dispatch.ts";
import { pageConnection, panelConnection } from "./connections/dispatch/protocol_connection.ts";
import { AgentRoutes } from "./connections/mcp/agent_routes.ts";
import { AgentTools, programRecords } from "./agents/tools.ts";
import { coreToolNames, FOR_APPS, forApps } from "./agents/for_apps.ts";
import { Grants } from "./agents/grants.ts";
import { pendingNotifications } from "./agents/notifications.ts";
import { Overview } from "./overview/overview.ts";
import { Installer } from "./installer/installer.ts";
import { AGENT_CALLS, AgentService } from "./connections/services/agent_service.ts";
import { LogService } from "./connections/services/log_service.ts";
import { Supervisor, supervisorFrom } from "./connections/services/supervisor.ts";
import { jobsOf } from "./connections/services/jobs.ts";
import { MachinesService } from "./connections/services/machines_service.ts";
import { PortForwards } from "./connections/forwards/forwards.ts";
import { Machines, PART as MACHINES } from "./machines/machines.ts";
import { PART as UPDATES, Updates } from "./updates/updates.ts";
import { LOCAL } from "./interfaces/machines.ts";
import { Instances } from "./apps/instances.ts";
import { Relationships } from "./relationships/relationships.ts";
import { AppError, type Bound, type Principal, type Sockets, type Transport } from "./interfaces/dispatch.ts";
import type { Notices } from "./interfaces/overview.ts";
import { built, ensureBuilt, rootFrom } from "./shared/build_paths.ts";
import { Changes } from "./shared/changes.ts";
import { Clock, CLOCK_ENV } from "./shared/clock.ts";
import { dataFolder, Home, homeFolder, isInstance, LOG_DB, UPLOADS, whyNotServed } from "./shared/home_folder.ts";
import { lifeline } from "./shared/lifeline.ts";
import { Store } from "./shared/store.ts";
import { startFollowing, stopper } from "./shared/stopping.ts";
import { serviceOpener } from "./connections/services/db_client.ts";
import { agentsRefused, startArgs } from "./shared/start_args.ts";
import { isWriter, laterTouches, serveWrites } from "./relationships/marks/touch_writer.ts";
import { InitialFiling } from "./relationships/tree/initial_filing.ts";
import { filingClient } from "./connections/services/filing_client.ts";

const say = (line: string): void => void process.stderr.write(`${line}\n`);

/** The parts, built and wired: what `main` serves, and what a test builds alone. */
export async function build(o: {
  home: string;
  host: string;
  port: number;
  clockBehind?: number;
  liveUpdates?: boolean;
  testControl?: boolean;
  root?: string;
  say?: (line: string) => void;
}) {
  const home = new Home(o.home);
  const at = built(o.root ?? rootFrom(import.meta.dirname));
  const clock = new Clock(o.clockBehind ?? 0);
  const changes = new Changes();
  const store = new Store(home.database, serviceOpener); // (step 38.3: its sessions the database service's)
  const gate = new Dispatch();
  const agents = new AgentService({ home, say: o.say });
  const log = new LogService(home);
  // connections/services/: the supervisor the platform runs under, if one -- each app's backend its process, and each
  // program the platform runs its job (git, the SDK's command, tar, the page's build); under none, none of them
  const supervised = supervisorFrom(process.env);
  const homeSupervisor = supervised === null ? null : new Supervisor(supervised);
  const jobs = jobsOf(homeSupervisor);
  let apps: Apps | null = null; // (built below, on what the installer found)
  const installer = new Installer({
    home: home.folder,
    built: at,
    coreTools: () => coreToolNames([]), // (1.14: no app's tool as written is one; 37.3b: the agent calls the app's)
    clock,
    changes,
    agents,
    jobs,
    parts: {
      onTask: (m): string => places.policy.of(m), // relationships/' rule
      onTaskAllowed: (m, value): boolean => places.policy.allowed(m, value),
      open: (): Promise<Record<string, Record<string, number>>> => places.windows(),
      failed: (name) => apps?.hosted(name)?.failed ?? null, // apps/': its backend's failure, the reader's choices
      opens: (m) => (apps ? opensOf(apps, m) : { agent: false, links: linksDefault(m) }),
      settingsOf: async (m) => shownSettings(m, apps ? await apps.settings.valuesOf(m, config) : {}),
      connected: () => listed.connected.listing(), // (step 28) the apps that connected, and forgetting one
      forget: async (name, data) => (await places.windows(), listed.connected.forget(name, data)),
      tellAgent: async (group, channel, text, record) => apps?.tellAgent(group, channel, text, record),
      machine: (name) => machines.placeAt(name), // (step 23: an app placed on a machine)
    },
  });
  const config = async () => (await agents.call("config", {})) as Record<string, unknown>;
  gate.answer("installer", installer.answers());
  const avatars = new Avatars(store, path.join(at.static, "avatars")); // agents/': each actor's avatar
  // apps/: the apps' backends and what they keep -- each backend's calls served by the gate as its app's
  let front: Http | null = null;
  // machines/: the machines the home reaches (step 23), each one's supervisor reached through its link with the
  // platform's own token, as the home's is; followed from the serve (`main`), not by a build alone
  const machinesService = new MachinesService(home.machinesSocket);
  const machines = new Machines({
    service: machinesService,
    home: homeSupervisor,
    supervisorAt: (name) => new Supervisor({ socket: home.machineSocket(name), token: supervised?.token ?? "" }),
    forwards: new PortForwards(), // connections/forwards/: a port of another machine listened for on the home
    folder: home.folder,
    machineOf: (bound) => apps?.places.get(bound.id)?.machine ?? LOCAL,
    changed: () => changes.ring(null, "list"),
    say: o.say ?? say,
  });
  gate.answer(MACHINES, machines.answers());
  // updates/: Lighthouse's own update (Settings' Update), the `lighthouse update` command's work run as jobs
  gate.answer(UPDATES, new Updates({ home: home.folder, jobs, catalog: installer.catalog, agents }).answers());
  // (step 28) the installed apps, and those that connected beside them: what the host, relationships/ and the
  // gate's principals read
  const listed = new Connected(store, home.appsFolder, config).over(installer);
  apps = new Apps({
    remoteFiles: new HeadlessFilesPanel(machines, () => clock.now()),
    home,
    clock,
    installed: listed,
    agents,
    log,
    store,
    serve: (app, call, args, seat, signal) => {
      const who = principal(app, true);
      if (!who) return Promise.reject(new AppError(`${app}: no such app`, 404));
      return gate.serve(who, call, args, { side: "backend", backendSeat: seat, signal });
    },
    callsServed: (app) => {
      const who = principal(app, true);
      return backendCalls(who ? systemOf(who.manifest, who.firstParty) : []);
    },
    origin: (app) => (front ? front.origin(app) : null),
    sdk: at.sdk ?? null,
    say: o.say,
    supervisor: homeSupervisor,
    machines,
    place: (name: string, machine: string): Promise<unknown> => installer.place(name, machine), // (27.3: placed there)
  });
  // (step 43, I5b) the Lighthouse instances of the server, and whose each app instance is: what another asks answered
  const lighthouses = lighthousesFor(agents, apps, () => void changes.ring(null, "list"), o.say ?? say);
  const launch = new PeerLaunch(lighthouses, agents, (host) => machines.named(host));
  machines.listsWith(launch); // (router 1.4: Browse… of another Lighthouse's folders, and this one's for another)
  const refreshApps = (): Promise<void> | undefined => places.instances.follow?.();
  const places: Relationships = new Relationships({
    store,
    changes,
    agents,
    installed: listed,
    settingsFile: home.settingsFile,
    platformLog: path.join(home.logsFolder, "platform.log"), // (the home's own: not lighthouse.db's folder, an instance's)
    now: () => clock.now(),
    apps, // what runs for an instance, its records, its own agents: apps/'
    instances: (hooks, calls) => new Instances(store, calls, apps as Apps, hooks), // apps/' instances
    openThere: (body) => launch.ask("apps.open", body, refreshApps),
  });
  places.application.executorOpening = executorOpening;
  // The reader's touch after a call the agent layer already took (a message, an answer, a rename) is kept on a
  // thread of its own: the platform's never waits on lighthouse.db's write for it (relationships/marks/touch_writer.ts).
  places.marks.touchedMarks.later = laterTouches(import.meta.filename, home.database, o.say ?? say);
  gate.instances = places.instanceAnswers.gateInstances(); // the instance a call names: relationships/'s
  places.followMachines(machines, o.say ?? say); // (step 25.3: one removed, its agents' own executors there closed)
  apps.places = {
    ...places.instanceAnswers.appPlaces(), // where instances are, who may use them: relationships/'
    ownExecutor: (row, where) => places.serving.openOwn(row, where), // (and a new agent's own executor)
    file: (group, id, where) => places.fileWindow(group, id, where), // (step 28: a connected app's, where it asks)
  };
  const principal = (app: string, instanced: boolean): Principal | null => {
    const m = listed.found().apps.get(app);
    return m ? { name: app, manifest: checkedOf(m), firstParty: listed.firstParty(m), instanced, serves: null } : null;
  };
  const panels = new Panels(apps);
  const startThere = (body: Record<string, unknown>) => launch.ask("apps.start", body, refreshApps);
  gate.answer("apps", appAnswers(apps, panels, agents, home.folder, startThere, places)); // (places: 1.32's apps.use)
  launch.serve(
    "apps.open",
    (body) => places.instanceAnswers.open(body),
    () => apps.flush(),
  );
  launch.serve(
    "apps.start",
    (body) => startApp(apps, agents, body),
    () => apps.flush(),
  );
  agents.answer("application", appCallbacks(apps, agents)); // (start_app_agent: an app's own agent, apps/')
  apps.told = (group) => void changes.ring(group, "list"); // the home read again: an app's notifications, its word
  apps.appsChanged = () => (lighthouses.apps?.publish(), void changes.ring(null, "list")); // (2026-12-15: kept, then)
  apps.background = { listed: () => installer.listedChanged(), closeAll: (n) => closeAllOf(places.instances, n) };
  changes.listen((c) => apps.rung(c.group)); // its subscriptions read again, on every change rung (the hub's listener)
  const local = (app: string, instance: Bound | null, t: Transport, origin: string, here?: boolean) => {
    const who = principal(app, instance !== null);
    if (!who) return null;
    const system = systemOf(who.manifest, who.firstParty);
    return panelConnection(gate, t, { app, who, instance, origin, system, side: panels, here });
  };
  const ownApi = appApi(apps, panels);
  const there = new PanelsThere(lighthouses, local, () => ownApi); // (I5b-2: another Lighthouse instance's, carried to it)
  const sockets: Sockets = {
    page: (t) => pageConnection(gate, t),
    panel: (app, instance, t, origin, here) =>
      there.panel(app, instance, t, origin, here) ?? local(app, instance, t, origin, here),
    app: (t) => listed.connected.socket(t), // (step 28) an app Lighthouse did not start, connecting (/apps/connect)
  };
  front = new Http({
    host: o.host,
    port: o.port,
    machines, // (32.4b: a file on a full client served by its window)
    home,
    built: at,
    installed: installer,
    sockets,
    instances: gate.instances,
    testControl: o.testControl,
    appApi: there.appApi(ownApi),
    connected: listed.connected, // (step 28, C4b) their panels' origins, their files asked of them
    moved: () => void changes.ring(null, "list"), // (relay_tunnel.ts: an app's port moved, its origin another)
    native: (send) => {
      // the desktop app's link handed to the apps that ask `native_view`, once their backends are up
      let take: ((text: string | null) => void) | null = null;
      const held: (string | null)[] = [];
      void apps.nativeLink(send).then((t) => {
        take = t;
        for (const m of held.splice(0)) t(m);
      });
      return (text) => (take ? take(text) : void held.push(text));
    },
  });

  // overview/: the home now, derived -- the agent layer's with every part's records folded in, read once for the
  // streams a change woke, sent as patches by topic
  const kept = new Kept(); // the apps' open notifications, kept between reads of the home (apps/' rules)
  const logDb = (folder: string) => path.join(dataFolder(folder), LOG_DB); // (an instance's: its server's folder)
  const notices: Notices = {
    read: (agentHome) =>
      kept.read(
        async (group, types, after) =>
          (await agents.call("app_events", { group, types, after })) as Awaited<
            ReturnType<Parameters<Kept["read"]>[0]>
          >,
        agentHome,
        logDb,
      ),
    logsRead: (agentHome) => logsRead(agentHome, logDb),
    of: (group) => kept.of(group),
  };
  const theHome = new Overview(
    {
      agents,
      rings: (since) => places.leads.follow(agents.rings(since)), // (heard by the leads too: step 26)
      places,
      marks: places.marks,
      avatars,
      ownAgents: () => apps.ownAgents.every(),
      instances: homeInstances(places.instances), // (the home's own read first; I5b: another Lighthouse instance's said)
      installed: installer,
      notices,
      listed: async (group) => {
        const placed = group ? await apps.places.listed(group) : { instances: [], attached: {} };
        const got = listedApps(apps);
        return {
          apps: listedWithOnTask(apps.settings, got.apps),
          broken: got.broken,
          instances: placed.instances,
          attached: placed.attached,
        };
      },
      now: () => clock.now(),
      say: o.say ?? say,
      machines: () => machines.list(),
      launch,
    },
    changes,
  );

  // files/: a folder's files read for an app's panel, the edit guard -- a service no part imports, what it needs of
  // apps/ handed in
  const reuseRunChecks = () => !isInstance(home.folder);
  const docs = new Files({ apps, agents, now: () => clock.now(), jobs, there: front.docsThere, reuseRunChecks });
  // agents/: what apps ask of agents -- an agent's pane, the public agents.* calls, starts, ag's settings
  const filed = () => void changes.ring(null, "list");
  const initialFiling = new InitialFiling(home, filed, o.say ?? say, () => filingClient(home));
  const agentsPart = new Agents({
    agents,
    initialFiling: (session, folder) => initialFiling.queue(session, folder),
    filingStatus: (session) => initialFiling.status(session),
    avatar: (group, channel) => avatars.forActor(group, channel),
    notifications: (channels, names) => pendingNotifications(agentTools.timers, grants, channels, names),
    home: theHome,
    coordinator: (node, cwd, harness) => places.startCoordinator(node, cwd, harness),
    attached: (instance) => places.instances.agentsOf(instance.id),
    instance: (bound) => full(apps, bound),
    apps,
    uploads: path.join(home.folder, UPLOADS),
    now: () => clock.now(),
    say: o.say ?? say,
    ...places.readerMarks(), // every actor saved (put_away.ts); the reader's touch of an agent (step 26)
    launchAgentThere: (body) => launch.ask("agents.create", body),
    stageImagesThere: (body) => launch.ask("agents.stageImages", body),
    executorElsewhere: (id) => !!lighthouses.elsewhere(id),
    keepsOwnTools: (channel) => agentTools.native.get(channel), // (33.6: its MCP server's requests say so)
    agentPeer: async (session) => {
      await lighthouses.waitReady();
      if (!lighthouses.several()) return null;
      const records = await agents.call("home_records", { group: session.gatherer, agents: [session.session_id] });
      const owner = (records as { instance?: { name: string; home: string } }[])[0]?.instance;
      if (!owner) return null;
      const peer = lighthouses.list.find(
        ({ id, name, home }) => id !== lighthouses.own && name === owner.name && home === owner.home,
      );
      if (!peer) throw new AppError("The Lighthouse that runs this agent is unavailable.", 503);
      return PEER_PREFIX + peer.id;
    },
    ...executorParts(places, installer, machines), // (step 25: its own executor as it starts; 32.3d1: a client's run)
    // (an agent's files as its Chat shows them, read through its executor: agent_files.ts)
    executorFor: (row) => places.executorFor(row),
    callTool: async (inst, tool, args) => {
      const caller = { channel: null, gatherer: inst.gatherer };
      if (lighthouses.elsewhere(inst.id)) return apps.tools.call(inst.app, inst, tool, args, caller);
      return (await apps.backend(inst.app, inst)).call(inst, tool, args, caller);
    },
  });
  launch.serve("agents.create", (body) => startAgent(agentsPart.parts, body));
  launch.serve("agents.stageImages", (body, from) =>
    Promise.resolve(storeDraftImages(agentsPart.parts.uploads, body, from)),
  );
  agentsPart.putAway.shown = () => theHome.shown(); // (an actor a page shows is never put away)
  places.agentClosed = (agent) => {
    docs.needs.runs.forget(agent); // (its run's token retired as it closed: refused at once, not after PROVEN_MS)
    return stopCommandsOf(agentsPart.parts, agent); // (the platform closed it: its commands)
  };

  places.register(gate, front, agents);
  theHome.register(gate, front);
  // agents/' tools: what an agent is given and told of the apps, and its calls of them -- handed what they ask of the
  // others -- and AgentAPI's calls an agent may make, as tools asked of the agent service as that agent;
  // connections/mcp/: agents' way to them (an agent's MCP server, `lighthouse apps`, the agent service's calls back)
  const sessionRows = async () => (await agents.call("sessions", {})) as Record<string, unknown>[];
  const agentTools = new AgentTools({
    forAgents: () => apps.forAgents(),
    executors: () => apps.executors(),
    isExecutorTool: (name) => apps.isExecutorTool(name),
    ...places.toolParts(), // relationships/': access, serving, tasks, platform_ls; each row marked (a lead: step 26)
    elsewhere: (id) => !!lighthouses.elsewhere(id), // (an executor another Lighthouse instance runs: not this machine's)
    call: (app, instance, tool, args, caller, reachesAll, signal) =>
      apps.call(app, instance, tool, args, caller, false, reachesAll, undefined, signal),
    agentCalls: () => AGENT_CALLS,
    ask: (op, args, signal) => agents.call(op, args, signal ? { signal } : {}),
    jobs, // (a lighthouse_exec program runs as one: agents/exec.ts)
    sessions: sessionRows, // (each call a program makes decided by its agent's row as it is then)
    timerChanged: (channel) => theHome.hub.ring(null, channel, "notifications"),
    // a program's records, in its agent's channel (step 33.2); and (2026-12-09) where those that answered and run on
    // are kept for the restart sweep: this platform's, by its home
    ...programRecords(apps, () => clock.now(), home.folder),
  });
  const grants = new Grants(store, undefined, (channel) => theHome.hub.ring(null, channel, "notifications"));
  const touched = (channel: string) => places.marks.touchedMarks.items().has(channel);
  gate.answer(FOR_APPS, forApps(agentTools, places.actors, grants, touched, places.instances));
  const mcp = new AgentRoutes({
    tools: agentTools,
    sessions: sessionRows,
    now: () => clock.now(),
    runs: docs.needs.runs, // whose run a call's token is (step 32.2b): asked of the agent service, kept a while
  });
  mcp.register(front, agents, (url, at) => agents.tell("listed", { url, at }, { key: url }));
  docs.register(gate, front);
  agentsPart.register(gate, front);
  installer.routes(front);
  listed.connected.listen = (name) => void front.listenConnected(name); // (C4b: a connected app's panel's port)
  installer.follow(() => {
    void front.listenApps(installer.found().apps.keys()); // (an app installed: its port)
    apps.find(); // (its backend stopped where it is gone or changed)
  });
  addAppRoutes(front, apps, panels, agents, clock);
  if (o.testControl) addControlRoutes(front, apps, home); // (on a test home alone: test_control.ts)
  return {
    home,
    at,
    clock,
    changes,
    store,
    installer,
    gate,
    agents,
    log,
    apps,
    panels,
    front,
    avatars,
    places,
    homeView: theHome,
    mcp,
    agentTools,
    docs,
    agentsPart,
    initialFiling,
    machines,
    machinesService,
    jobs,
    lighthouses,
  };
}

/** (a window: step 27.2) (32.4c) The shared files' reads of an instance on its machine, made by the window there: git
 * a job of its own supervisor's (main.ts alone imports files/). */
const windowDocs = (own = supervisorFrom(process.env)) => docsHere(jobsOf(own && new Supervisor(own)));

export async function main(argv = process.argv.slice(2)): Promise<number> {
  if (argv[0] === "--window") return windowMain(argv.slice(1), (at) => new Supervisor(at), undefined, windowDocs());

  const a = startArgs(argv);
  const live = a["live-updates"] !== false;
  const refused = agentsRefused(a.agents);
  if (refused) {
    say(refused.line);
    return refused.code;
  }
  const folder = homeFolder(a.home);
  const unserved = whyNotServed(folder); // (step 42: a server's folder, or an instance's data.json it can't read)
  if (unserved) {
    say(`lighthouse: ${unserved}`);
    return 1;
  }
  process.env.LIGHTHOUSE_HOME = folder; // (and in all it starts)
  const behind = Number(a["clock-behind"]) || 0;
  if (behind) process.env[CLOCK_ENV] = String(behind);
  const parts = await build({
    home: folder,
    host: a.host as string,
    port: Number(a.port),
    clockBehind: behind,
    liveUpdates: live,
    testControl: !!a["test-control"],
  });
  if (a.routes) {
    parts.front.router.list().forEach(([m, p, owner]) => console.log(`${m.padEnd(6)}  ${p.padEnd(40)}  ${owner}`));
    return 0;
  }
  if (a.build) await ensureBuilt(parts.at.root, parts.jobs, say);
  if (a.out)
    return await writeOut(parts.at, a.out, { link: parts.agents, snapshot: () => parts.homeView.snapshot(), say });
  if (a.agents === "supervised") lifeline(say);
  try {
    await parts.agents.open(); // the agent service waited for, as the Python platform waits before it binds
  } catch (err) {
    say(`lighthouse: ${(err as Error).message}`);
    return 1;
  }
  await parts.lighthouses.start(() => parts.places.instances.follow?.()).waitReady(); // (I5b: whose each app is, first)
  // lighthouse.db brought to the version the parts declared (the tree as one table of nodes: relationships/tree/nodes.ts)
  // before anything reads it -- not for `--out`, which writes nothing there
  const unchecked = parts.store.upgrade();
  if (unchecked) say(`platform: ${unchecked}`);
  parts.lighthouses.apps?.publish(); // (2026-12-15: the apps this instance hosts, kept on the server: apps_there.ts)
  parts.homeView.start(); // the agent layer's changes followed: what wakes the home's streams
  parts.agentsPart.putAway.start(); // agents' processes put away when left unused (put_away.ts)
  parts.places.atStart(say); // the untie where it is to be done (S2 of step 35), then every coordinator agent's scope
  //                            set, every lead's folder looked at again (step 26)
  let url: string;
  try {
    url = await parts.front.start();
  } catch (err) {
    say(`lighthouse: cannot listen on ${a.host}:${a.port}: ${(err as Error).message}`);
    parts.agents.close();
    return 1;
  }
  parts.mcp.origin = `http://127.0.0.1:${parts.front.port}`; // (the url each agent is given its tools at)
  const connected = parts.apps.o.installed.connected; // (step 28: what an app it starts connects to)
  if (connected) connected.url = url;
  const stopLive = startFollowing(parts, say, live ? () => startLiveApps(parts, say) : undefined);
  parts.initialFiling.start();
  parts.machines.start(); // (the machines service followed: each machine's state as it changes)
  let addressFile: string | null = null;
  if (live) {
    await parts.agents.serveAt(url).catch((err: Error) => say(`platform: serve_at: ${err.message}`));
    addressFile = parts.home.writeAddress(url, a.host as string);
  }
  const stop = stopper(
    parts,
    () => {
      if (addressFile) parts.home.forgetAddress(addressFile, url);
      parts.initialFiling.stop();
      stopLive();
    },
    say,
  );
  for (const sig of ["SIGTERM", "SIGHUP", "SIGINT"] as const) process.on(sig, () => void stop());
  if (a["watch-stdin"]) {
    process.stdin.on("end", () => void stop());
    process.stdin.on("error", () => void stop());
    process.stdin.resume();
  }
  const updates = await parts.agents.call("listening").catch(() => "?");
  say(`platform: ${url}/  (home ${folder}; live from ${String(updates)}; Ctrl-C to stop)`);
  if (a["ready-file"]) {
    const file = a["ready-file"] as string;
    fs.writeFileSync(`${file}.tmp`, `${url}\n`);
    fs.renameSync(`${file}.tmp`, file);
  }
  if (a["first-run"]) parts.installer.startFirstRun(); // (the index's defaults, in the background)
  if (a.open) say(`lighthouse: open ${url}/ yourself (the TypeScript platform opens no browser)`);
  return -1; // serving: the process goes on until stopped
}

// (on the thread that keeps the reader's touches, which runs this same file: its writes, in sessions of the database
// service -- relationships/marks/touch_writer.ts)
serveWrites((file) => serviceOpener(file, {}));

// (run as the program)
// (not on the thread that keeps the reader's touches)
if (!isWriter() && process.argv[1] && fs.realpathSync(process.argv[1]) === fs.realpathSync(import.meta.filename)) {
  main().then(
    (code) => {
      if (code >= 0) process.exit(code);
    },
    (err: Error) => {
      say(`lighthouse: ${err.stack || err.message}`);
      process.exit(1);
    },
  );
}
