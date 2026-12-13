// RELATIONSHIPS (DESIGN.md, step 15b): where things are -- the list's tree, one table of nodes and one of items
// (tree/nodes.ts): the folders, the groups, the tasks, the actors and app windows in them; groups' titles and hidden
// marks; the coordinator agents over its nodes; where subagents go and how long (leads.ts, step 26) -- what attachment
// follows from tasks (task_links.ts), who may use what (access.ts), which window serves an agent's call (serving.ts) --
// the only part that writes galaxia.db's `nodes`, `items`, `node_numbers`, `tasks_grouped`, `coordinator_over`,
// `lead_folders` and `lead_subagents`, and the one that tells the store what the agent layer's changes of groups do
// to every part's rows (application.ts). What the reader does through the page's own calls and routes -- a folder
// renamed or moved, actors moved or put in a folder -- is marked touched as it is done (marks/touched.ts). Its answers:
//
//     tree.make, rename, move, task, remove, close, reopen,        the list's tree, by node ("folder:<n>",
//          hide, set_group, regroup                                "task:<n>"; tree/calls.ts)
//     POST /api/tasks                                              a group's tasks, by a body {gatherer, do, ...}
//     actors.answer, treeText                                      `galaxia actors`' folders, platform_ls (actors.ts):
//                                                                  the galaxia app's, asked for an agent (step 37.2)
//     POST /api/groups/manage                                      `galaxia groups` (manage.ts)
//     application.*                                                the agent layer's asking (application.ts)
//
// A call's mistake (a ValueError's) is "invalid" (400); the list's refusal (FolderError) "refused" (403); the agent
// layer's refusal its kind. A route's: 400 {error} for either, with the agent layer's details; any other failure 500.
import type { Calls, CallContext } from "../interfaces/dispatch.ts";
import { AppError } from "../interfaces/dispatch.ts";
import type { Req, Routes } from "../interfaces/http.ts";
import type { InstalledApps } from "../interfaces/installer.ts";
import type { AgentCalls, Callbacks } from "../interfaces/services.ts";
import type { AppsHost, Relationships as Offered, SavedMarks } from "../interfaces/relationships.ts";
import type { Changes } from "../shared/changes.ts";
import { answer, HttpError, jsonBody } from "../shared/http_answers.ts";
import { asText, textOf } from "../shared/text.ts";
import type { Store } from "../shared/store.ts";
import { Access, channelsOf } from "./access/access.ts";
import { Agents, type Row } from "./agent_calls.ts";
import { AppPolicy } from "./access/placing.ts";
import { Application } from "./callbacks.ts";
import { agentError, FolderError, Mistake, mistaken } from "./errors.ts";
import { ActorCalls } from "./commands/actors.ts";
import { Changing, Whole } from "./calls.ts";
import { Coordinators } from "./coordinators.ts";
import { Groups } from "./groups.ts";
import { join } from "./tree/in_home.ts";
import { TreeCalls } from "./tree/calls.ts";
import { listOf, type ListTree } from "./tree/list_tree.ts";
import { Filing } from "./tree/filing.ts";
import { Kept } from "./tree/storage.ts";
import { Manage } from "./commands/groups.ts";
import { untieAtStart, untieInputs } from "./tree/untie_inputs.ts";
import type { OwnAgents } from "./apps_seen.ts";
import type { AppInstances, Instance } from "../interfaces/apps.ts";
import { type AgentToolsParts, COORDINATOR, LEAD } from "../interfaces/agents.ts";
import { LOCAL, type MachinesOffered } from "../interfaces/machines.ts";
import type { InstanceHooks } from "../interfaces/relationships.ts";
import { Lock } from "./lock.ts";
import { LeadRecords, Leads } from "./leads.ts";
import { Tree } from "./tree/walk.ts";
import { Marks } from "./marks/marks.ts";
import { heldExecutor, Serving, type OwnWhere } from "./access/serving.ts";
import { Answers as InstanceAnswers } from "./access/windows.ts";
import { TaskLinks } from "./access/task_links.ts";
import { appItem, appOf, Tasks } from "./tasks.ts";
import { CoordinatorOver, Titles } from "./titles.ts";
import { groupDeps } from "./tree/group_deps.ts";

export const PART = "relationships";

export class Relationships implements Offered {
  readonly agents: Agents;
  readonly kept: Kept;
  readonly titlesKept: Titles;
  readonly over: CoordinatorOver;
  readonly tasksKept: Tasks;
  /** the list's folders and what is filed in them (tree/filing.ts) */
  readonly filing: Filing;
  readonly coordinators: Coordinators;
  readonly groups: Groups;
  readonly whole: Whole;
  /** one change of the list at a time, the scopes followed, every page rung (calls.ts) */
  readonly changing: Changing;
  /** the home's start group, the list's top's ([start] group): the agent layer's `start_options` */
  readonly startGroup: () => Promise<string>;
  /** the list's tree as the system tier's calls: tree.* (tree/calls.ts) */
  readonly treeCalls: TreeCalls;
  readonly actors: ActorCalls;
  readonly manage: Manage;
  readonly access: Access;
  readonly policy: AppPolicy;
  readonly links: TaskLinks;
  readonly application: Application;
  readonly own: OwnAgents;
  /** the apps' instances and the agents attached to them (instances.ts) */
  readonly instances: AppInstances;
  readonly instanceAnswers: InstanceAnswers;
  /** the user's marks on the list: saved, seen, hidden, touched (marks/) */
  readonly marks: Marks;
  /** (step 26) where subagents go, and how long: the leads' folders (leads.ts) */
  readonly leads: Leads;
  /** which window serves an agent's tool call, and which apps' tools it is given (access/serving.ts) */
  readonly serving: Serving;
  /** told each agent closed, every close alike -- the agent layer's call back (callbacks.ts's `agent_closed`, 10.23)
   * -- (main.ts's: agents/closed_commands.ts, the commands its executor runs for it stopped); none: nothing more */
  agentClosed: ((agent: string) => Promise<unknown>) | null = null;
  private changesBus: Changes;
  private now: () => number;

  constructor(o: {
    store: Store;
    changes: Changes;
    agents: AgentCalls;
    installed: InstalledApps;
    settingsFile: string;
    /** the platform's log, <home>/logs/platform.log: where the untie waiting says to look (nodes.ts's `waits`); none:
     * beside galaxia.db, a whole home's */
    platformLog?: string;
    now: () => number;
    /** apps/' Host: what runs for an instance, its records, its own agents */
    apps: AppsHost;
    /** apps/instances.ts's instances, made with the hooks relationships/ answers and its agent calls */
    instances: (hooks: InstanceHooks, agents: Agents) => AppInstances;
    own?: OwnAgents;
    openThere?(body: Row): Promise<Row | null>;
  }) {
    this.changesBus = o.changes;
    this.now = o.now;
    const ring = () => this.ring();
    this.agents = new Agents(o.agents);
    this.marks = new Marks({ store: o.store, changes: o.changes });
    this.tasksKept = new Tasks(o.store, o.now);
    this.titlesKept = new Titles(o.store, o.now);
    this.over = new CoordinatorOver(o.store);
    this.kept = new Kept(o.store, o.now);
    if (o.platformLog) this.kept.nodes.log = o.platformLog;
    this.filing = new Filing(this.kept);
    const deps = groupDeps(this, o.agents); // (step 35)
    this.startGroup = deps.startGroup;
    this.coordinators = new Coordinators(
      this.agents,
      () => this.kept.read(),
      this.titlesKept,
      this.over,
      deps.startGroup,
      () => this.kept.nodes.became(),
    );
    this.groups = new Groups(this.agents);
    this.whole = new Whole(new Lock());
    this.changing = new Changing({ whole: this.whole, coordinators: this.coordinators, ring });
    this.agents.marked = (row) => this.marked(row); // (every row it reads: a lead, the actor it was -- step 26)
    this.leads = new Leads({
      records: new LeadRecords(o.store),
      agents: this.agents,
      filing: this.filing,
      over: this.over,
      coordinators: this.coordinators,
      touched: this.marks.touchedMarks,
      whole: this.whole,
      ring,
    });
    this.policy = new AppPolicy(o.settingsFile);
    this.instances = o.instances(
      {
        loaded: (g) => this.links.onLoad(g),
        told: (g) => this.changesBus.ring(g, "list"),
        attachable: (g, c) => this.links.attachable(g, c),
      },
      this.agents,
    );
    this.instances.firstPartyOf = (name) => {
      const m = o.installed.found().apps.get(name);
      return !!m && o.installed.firstParty(m);
    };
    const own = () => this.instances.apps.ownAgents;
    this.own = o.own ?? {
      every: () => own().every(),
      of: (a) => own().of(a),
      ofInstance: (i) => own().ofInstance(i),
      put: (a, app, i) => own().put(a, app, i),
      forget: (a) => own().forget(a),
    };
    const hostNow = () => this.instances;
    this.access = new Access(hostNow, this.tasksKept, this.agents, (row, known) => heldExecutor(hostNow(), row, known));
    this.links = new TaskLinks(hostNow, this.tasksKept, this.access, this.policy, this.agents, ring, (instance) =>
      this.own.ofInstance(instance),
    );
    this.treeCalls = new TreeCalls({
      changing: this.changing,
      filing: this.filing,
      groups: this.groups,
      taskChange: (body) => this.taskChange(body),
      title: (body) => this.title(body),
      hide: (body) => this.marks.hide(body),
      nodes: () => this.kept.read(),
      tree: async () => ({ ...this.listTree(), now: this.now() }),
      touch: (group, items) => this.marks.touch(group, items),
      groupNames: () => this.agents.groupNames(),
      close: async (node) =>
        this.filing.close(
          node,
          o.agents,
          await this.agents.homeAgents(),
          this.marks,
          this.over.overs(),
          this.leads.leads(),
        ),
      ...deps,
    });
    this.actors = new ActorCalls({
      agents: this.agents,
      filing: this.filing,
      startGroup: deps.startGroup,
      tree: this.treeCalls,
      groups: this.groups,
      coordinators: this.coordinators,
      tasks: this.tasksKept,
      over: this.over,
      marks: this.marks,
      whole: this.whole,
      ring,
      appInstances: (g) => this.application.heldInstances(g),
      paneLink: (i) => this.application.paneLink(i),
      leads: this.leads,
    });
    this.manage = new Manage({
      agents: this.agents,
      filing: this.filing,
      startGroup: deps.startGroup,
      groups: this.groups,
      coordinators: this.coordinators,
      tasks: this.tasksKept,
      titles: this.titlesKept,
      whole: this.whole,
      ring,
      ownAgentOf: (agent) => this.own.of(agent),
      ...{ tree: this.treeCalls, appGroups: () => this.instances.groups() }, // (step 35)
    });
    this.application = new Application({
      store: o.store,
      titles: this.titlesKept,
      tasks: this.tasksKept,
      read: () => this.kept.read(),
      actors: this.actors,
      access: this.access,
      links: this.links,
      host: hostNow,
      own: this.own,
      installed: o.installed,
      subagentExecutor: (asker, agent) => this.subagentExecutor(asker, agent),
      closed: async (agent) => this.agentClosed?.(agent),
    });
    this.instanceAnswers = new InstanceAnswers({
      instances: this.instances,
      links: this.links,
      access: this.access,
      tasks: this.tasksKept,
      policy: this.policy,
      now: o.now,
      own: this.own,
      openThere: o.openThere,
    });
    this.serving = new Serving({
      usable: (row, app = null) => this.access.usable(row, app),
      shown: (instance) => this.access.shown(instance),
      instancesOf: (gatherer, app) => this.instances.instancesOf(gatherer, app),
      open: (app, gatherer, folder, args, by, agent = null, machine = null) =>
        this.instanceAnswers.appPlaces().open(app, gatherer, folder, args, by, agent, machine),
      reusable: (gatherer, app, folder) => this.instanceAnswers.reusable(gatherer, app, folder),
      onTask: (m) => this.policy.of(m),
      host: () => this.instances,
      tasksOf: (g) => this.tasksKept.of(g),
      link: (gatherer, instance, channel) => this.links.link(gatherer, instance, channel),
    });
  }

  /** (step 25) A new agent's own executor, opened in its task on `where.machine` (none: this one) at `where.folder`
   * (none: its folder) -- serving.ts's `openOwn` -- for a start whose harness has a machine part: the session row ->
   * it; null: none could be. */
  ownExecutor(row: Row, where: OwnWhere = {}): Promise<unknown> {
    return this.serving.openOwn(row, where);
  }

  /** (step 25.3) The agent of `row` (its session's row) given its own executor on `where.machine` (none: this one) at
   * `where.folder`: opened there for it alone, in its task (`openOwn`) -- the open one, where it is there already --
   * then every other executor window that is its own closed and out of its task, so the executor rule finds the new
   * one -> it. AppError: none could be opened (the machine's refusal: unreachable, or the executor not placed there --
   * 409, the caller's to place -- or no Local executor found); its own before kept then. */
  async moveOwn(row: Row, where: OwnWhere): Promise<Instance> {
    const group = textOf(row.gatherer);
    const window = await this.serving.openOwn(row, where);
    if (window === null)
      throw new AppError(`${textOf(row.session_id) || "the agent"}: no executor to open for it here`, 404);
    const channels = channelsOf(row);
    const isExecutor = (app: string) => !!this.instances.app(app)?.executor;
    for (const i of await this.instances.instancesOf(group, null))
      if (i.id !== window.id && !!i.agent && channels.includes(i.agent) && isExecutor(i.app))
        await this.instanceAnswers.close({ gatherer: group, instance: i.id });
    return window;
  }

  /** The window that runs the machine tools of the agent of `row` (its session's row) now, by the executor rule
   * (serving.ts's `heldExecutor`, its Local one at its folder too), its group's windows read first; null: none open --
   * what agents/' agent_files.ts reads the agent's files through. */
  async executorFor(row: Row): Promise<Instance | null> {
    const group = textOf(row.gatherer);
    if (!group) return null;
    await this.instances.instancesOf(group, null);
    return heldExecutor(this.instances, row, this.tasksKept.of(group));
  }

  /** (step 25.3) Every agent's own executor on machine `machine` closed and out of its task -- the machine listed no
   * more (Settings -> Machines' Remove): each such agent's machine tools fall back to this machine, the executor rule's
   * Local one at its folder. Every group's records read first -> the instances closed. */
  async closeOwnOn(machine: string): Promise<Instance[]> {
    for (const g of await this.agents.groupNames())
      try {
        await this.instances.instancesOf(g);
      } catch {
        continue; // (one group's records unreadable: the rest are still looked at)
      }
    const gone = this.instances.all().filter((i) => i.machine === machine && !!i.agent && !!i.gatherer);
    for (const i of gone) await this.instanceAnswers.close({ gatherer: i.gatherer, instance: i.id });
    return gone;
  }

  /** (step 25.3) The machines followed (machines/' as main.ts hands it): one listed no more, its agents' own executors
   * closed there (`closeOwnOn`), what failed of it said. */
  followMachines(machines: Pick<MachinesOffered, "onChange" | "list">, say: (line: string) => void): void {
    machines.onChange((name) => {
      if (name === LOCAL || machines.list().some((m) => m.name === name)) return;
      void this.closeOwnOn(name).catch((err: Error) => say(`platform: executors on ${name}: ${err.message}`));
    });
  }

  /** What agents/ is handed of the reader's marks: every actor saved (put_away.ts), and the reader's touch of an agent
   * -- Chat's message, its answer, a rename (step 26: marks/touched.ts). */
  readerMarks(): { saved: () => SavedMarks; touched: (channel: string, group?: string | null) => void } {
    return {
      saved: () => this.marks.saved(),
      touched: (channel, group) => this.marks.touch(group ?? "", [channel]),
    };
  }

  /** (step 26) A session row as relationships/ keeps its agent where app access turns on it: a lead's (leads.ts)
   * marked `lead` (interfaces/agents.ts's LEAD), so `coordinatesGroup` takes it for the ordinary actor it was -- its
   * task's instances, the group's apps, as any actor -- while a coordinator agent the user started reaches them all.
   * Every row app access is decided by goes through it: relationships/' own reads (agent_calls.ts), and agents/'
   * tools' (`toolParts`). Only a coordinator agent's row is looked up; any other, as it is. */
  marked(row: Row): Row {
    if (row.role !== COORDINATOR || row[LEAD] === true) return row;
    const leads = this.leads.leads();
    return channelsOf(row).some((c) => leads.has(c)) ? { ...row, [LEAD]: true } : row;
  }

  /** What agents/' tools read of relationships/ (main.ts hands it on whole): who may use what (access.ts), which
   * window serves a call and an agent's executor (serving.ts), a group's tasks, platform_ls -- and every row they
   * decide by `marked` first. */
  toolParts(): Pick<
    AgentToolsParts,
    | "usable"
    | "shown"
    | "tasks"
    | "treeText"
    | "offered"
    | "resolve"
    | "executorApp"
    | "executorWindow"
    | "machine"
    | "marked"
  > {
    return {
      usable: (row, app = null) => this.access.usable(row, app),
      shown: (instance) => this.access.shown(instance),
      tasks: (gatherer) => this.tasksKept.of(gatherer),
      treeText: (actor, where) => this.treeText(actor, where),
      offered: (on, gatherer, channels, head) => this.serving.offered(on, gatherer, channels, head),
      resolve: (on, row, name, given) => this.serving.resolve(on, row, name, given),
      executorApp: (executors, row) => this.serving.executorApp(executors, row),
      executorWindow: (executors, row) => this.serving.executorWindow(executors, row),
      machine: (executors, row, name, given, assignedOnly) =>
        this.serving.machine(executors, row, name, given, assignedOnly),
      marked: (row) => this.marked(row),
    };
  }

  /** (step 26) The subagent `agent` of `asker` given its own executor where its starter's is (serving.ts's
   * `openAsStarter`): on its starter's executor's machine, at its folder; none where its starter has none. */
  async subagentExecutor(asker: string, agent: string): Promise<unknown> {
    const rows = await this.agents.sessions();
    const of = (id: string) => rows.find((r) => channelsOf(r).includes(id));
    const starter = of(asker);
    const mine = of(agent);
    if (!starter || !mine) return null;
    return this.serving.openAsStarter(mine, starter);
  }

  /** What it does as the platform starts, in the background: every coordinator agent's scope set (the folders have it
   * now: coordinators.ts's `followAtStart`), and every lead's folder looked at again (step 26: what closed while it was
   * down, leads.ts's `atStart`). */
  atStart(say: (line: string) => void = (l) => process.stderr.write(`${l}\n`)): void {
    void this.untieAtStart(say).finally(() => {
      this.coordinators.followAtStart();
      this.leads.atStart();
    });
  }

  /** (S2 of step 35) The untie where it is still to be done (tree/untie_inputs.ts's `untieAtStart`). */
  untieAtStart(say: (line: string) => void, tries = 60, wait = 1000): Promise<boolean> {
    const r = { kept: this.kept, agents: this.agents, startGroup: this.startGroup, instances: this.instances };
    return untieAtStart({ ...r, marks: this.marks, ring: () => this.ring(), now: this.now }, say, tries, wait);
  }

  /** (step 28) App window `id` of `group` filed in its folder at the path `where`, made if new: a connected app's
   * instance where its hello asks (`place`), as it first opens. */
  fileWindow(group: string, id: string, where: string): void {
    void group; // (its group is its instance's: S2 of step 35's untie, a folder is no group's)
    this.filing.file([appItem(id)], this.filing.findOrMake(where, null));
    this.ring();
  }

  /** Every open page's list told to read the home again (the Python server's lists_changed). */
  ring(): void {
    this.changesBus.ring(null, "list");
  }

  // -- what it offers the other parts

  /** The list's tree as the home gives it: {nodes, items} (tree/nodes.ts's `listOf`). */
  listTree(): ListTree {
    const left = this.tasksKept.left(); // (DESIGN.md step 44: none once no task was taken apart -- then not said)
    return { ...listOf(this.kept.nodes.read()), ...(Object.keys(left).length ? { left } : {}) };
  }

  join(home: Row): Row {
    const nodes = this.kept.nodes;
    if (!nodes.known() && nodes.tied()) {
      // (the untie not done yet, its members not read yet: this home's, so the list is read untied as it will be)
      const { members, quiet } = untieInputs(home, {
        raw: nodes.kept(),
        saved: this.marks.saved() as Record<string, Record<string, unknown>>,
        apps: this.instances.groups(),
        now: this.now(),
      });
      nodes.know(members, String(home.start_group || "default"), quiet);
    }
    const joined = join(home, {
      kept: this.kept,
      titles: () => this.titlesKept.stored(),
      over: this.over,
      leads: () => this.leads.leads(),
      touched: () => this.marks.touched(),
    });
    const left = this.tasksKept.left(); // (DESIGN.md step 44: the page's screen tabs read it from the home too)
    return Object.keys(left).length ? { ...joined, left } : joined;
  }

  changes(): number {
    return this.whole.count;
  }

  changesTold(): number {
    return this.application.changesTold;
  }

  tasks() {
    return this.tasksKept.stored();
  }

  titles(): Record<string, string> {
    return this.titlesKept.stored();
  }

  /** The coordinator agent over `node`, started if it has none (coordinators.ts) -> its session; one started now whose
   * harness has a machine part given its own executor (step 25: in no task -- a coordinator agent is in none). */
  async startCoordinator(node: string, cwd: string | null = null, harness: string | null = null): Promise<Row> {
    const started: { machine?: boolean } = {};
    const row = await this.whole.run(() => this.coordinators.start(node, cwd, harness, started));
    if (started.machine) await this.serving.openOwn(row).catch(() => null); // (its own tools, then)
    return row;
  }

  withOver(row: Row): Row {
    return this.coordinators.withOver(row);
  }

  treeText(actor: string, where = ""): Promise<string> {
    return this.actors.treeText(actor, where);
  }

  /** {app: {group: its instances open there}}, every group's records read first (the home's groups: AgentAPI's
   * `group_names`) -- the Apps page's catalog's (app_catalog.py's `_windows`). */
  async windows(): Promise<Record<string, Record<string, number>>> {
    for (const g of await this.agents.groupNames())
      try {
        await this.instances.instancesOf(g);
      } catch {
        continue; // one group's records unreadable: the rest are still counted
      }
    const out: Record<string, Record<string, number>> = {};
    for (const i of this.instances.all()) {
      const per = (out[i.app] ??= {});
      per[i.gatherer] = (per[i.gatherer] ?? 0) + 1;
    }
    return out;
  }

  // -- its answers

  /** The list as one tree, read now (tree/walk.ts): everything, the folders of groups, the groups, their folders, the
   * tasks, and the actors and app windows filed in them -- what serving.ts and the coordinators' scopes read. */
  async tree(): Promise<Tree> {
    return new Tree(this.kept.read(), await this.agents.groupNames(), this.titlesKept.stored());
  }

  /** {gatherer, title}: the reader's name for the gatherer ("": none), shown in its place -> every title. */
  title(body: Row): Record<string, string> {
    const kept = this.titlesKept.give(textOf(body.gatherer), textOf(body.title));
    this.ring();
    return kept;
  }

  /** {gatherer, do, ...}: the gatherer's tasks changed -> {tasks: every gatherer's, now, task?, attached?}. An item
   * is an actor, by its channel, or an app's instance, "app:<its id>"; attachment follows (task_links.ts): every agent
   * of a task attached to every app of it, one leaving detached from them.
   *
   * add {to, items, name?} (the items put in the task the item `to` is in -- in none, one made of them all, called
   * `name`, none: named by what is in it -- each agent among them attached to the task's apps before its agent starts,
   * so it is given their tools as it starts: `attached`, {channel: [instance ids]}), out {items} (taken out of their
   * tasks), rename {id, to} ("": named by what is in it again). `channels` is `items`, as it was called before apps
   * were items. An app among `items` is put in the task only if that is what adding it to an actor or a task does.
   * An agent's own executor (step 25) goes with it: into the task it is put in, and out of one with it -- the two a
   * task of their own then (task_links.ts's `follow`, after every change of the tasks); an agent in a task of its own
   * executor alone is as one in none (the task named `name`). A coordinator agent shares a task with apps only, never
   * with another agent (task_links.ts). */
  async taskChange(body: Row): Promise<Row> {
    const g = textOf(body.gatherer);
    const doing = textOf(body.do);
    const items = "items" in body ? body.items : body.channels;
    if ((doing === "add" || doing === "out") && !Array.isArray(items))
      throw new Mistake("which actors or apps? `items`, a list");
    let got: Row = {};
    const { links, tasksKept } = this;
    if (doing === "add" || doing === "out")
      // (DESIGN.md step 44) a task is an app's record of its own agents, which only the app forms
      throw new Mistake("an app's agents are the ones it makes: nothing is added to an app or taken from it");
    if (doing === "add") {
      const named = (items as unknown[]).map(asText);
      const to = textOf(body.to);
      const joining = tasksKept.taskOf(g, to);
      const agentsIn = [
        ...new Set([...(joining === null ? [to] : tasksKept.members(g, joining)), to, ...named]),
      ].filter((x) => !!x && appOf(x) === null);
      if (agentsIn.length > 1)
        for (const c of agentsIn)
          if (await links.coordinator(c))
            throw new Mistake("the coordinator agent shares a task with apps only, never with another agent");
      if ((await links.untaskable(g, [to, ...named])).length)
        throw new Mistake("an app every agent of the group can use isn't put in a task");
      const out = links.keptOut(g, named); // an app added to an actor or a task: only one that joins it
      if (out.length)
        throw new Mistake(`${out.join(", ")} isn't added to a task: the Apps page says what adding it does`);
      // `to` in a task of its own executor alone (step 25: an agent and its executor) is as one in none: the task
      // made of it and the items is called `name` (each agent's own executor goes with it: links' `follow`)
      const was = tasksKept.taskOf(g, to);
      const mine = await this.ownOf(g, [to]);
      const pair = was !== null && tasksKept.members(g, was).every((x) => x === to || mine.includes(x));
      const [tid, attached] = await links.change(g, () => {
        const into = tasksKept.add(g, to, named, body.name ?? null);
        if (pair && textOf(body.name).trim()) tasksKept.rename(g, into, textOf(body.name));
        return into;
      });
      got = { task: tid, attached };
    } else if (doing === "out") {
      const named = (items as unknown[]).map(asText);
      await links.change(g, () => tasksKept.takeOut(g, named)); // (each agent's own executor with it: the two a task)
    } else if (doing === "rename") {
      tasksKept.rename(g, body.id, textOf(body.to));
      this.ring();
    } else throw new Mistake("do what? One of add, out, rename");
    return { tasks: tasksKept.stored(), now: this.now(), ...got };
  }

  /** Of `items` of group `g`, the agents' own executor windows (step 25: each opened for one agent, its `agent`, by any
   * channel its session is known by), as items, "app:<id>": a task of an agent and these alone is as none (`add`'s
   * name). */
  private async ownOf(g: string, items: readonly string[]): Promise<string[]> {
    const agents = new Set(items.filter((x) => x && appOf(x) === null));
    if (!agents.size) return [];
    const held = this.instances
      .heldOf(g)
      .map(([i]) => i)
      .filter((i) => !!i.agent);
    if (!held.length) return [];
    for (const row of await this.agents.sessions().catch(() => [] as Row[]))
      if (channelsOf(row).some((c) => agents.has(c))) for (const c of channelsOf(row)) agents.add(c);
    return held.filter((i) => agents.has(i.agent as string)).map((i) => appItem(i.id));
  }

  /** The calls it answers, registered with the gate; its routes, with connections/http/; its calls back, with
   * connections/services/. */
  register(gate: Calls, routes: Routes, callbacks: Callbacks): void {
    this.marks.register(gate, routes, callbacks);
    gate.answer(
      PART,
      Object.fromEntries(Object.entries(this.treeCalls.calls()).map(([name, fn]) => [name, call((a) => fn(a))])),
    );
    routes.add(
      "POST",
      "/api/tasks",
      route((body) => this.taskChange(body)),
      PART,
    );
    routes.add(
      "POST",
      "/api/groups/manage",
      route((body) => this.manage.answer(body)),
      PART,
    );
    this.application.register(callbacks);
    this.instanceAnswers.register(gate, routes);
  }
}

/** What the agent service refused, as a call says it (calls.py's `serve`): its kind's status. */
const AGENT_STATUS: Readonly<Record<string, number>> = { not_found: 404, refused: 403, gone: 410, invalid: 400 };

/** A call of the system tier (organize.py's `_call`): the list's refusal (FolderError) refused, 403; a caller's
 * mistake (a ValueError's) invalid, 400; the agent layer's refusal by its kind. */
function call(fn: (a: Row) => unknown) {
  return async (_c: CallContext, a: Row) => {
    try {
      return await fn(a);
    } catch (err) {
      if (err instanceof FolderError) throw new AppError(err.message, 403);
      if (mistaken(err)) throw new AppError((err as Error).message, 400);
      const e = agentError(err);
      if (e) throw new AppError(e.message, AGENT_STATUS[e.kind] ?? 502);
      throw err;
    }
  };
}

/** A route of the platform's own origin (api/common.py's Errors): its body a JSON object, its answer JSON; the agent
 * layer's refusal 400 {error, ...its details}; a caller's mistake (a ValueError's: the list's refusals among them) 400
 * {error}; any other failure 500. */
function route(fn: (body: Row, req: Req) => unknown) {
  return async (req: Req) => {
    const body = jsonBody(req.body);
    try {
      return answer(await fn(body, req));
    } catch (err) {
      const e = agentError(err);
      if (e) throw new HttpError(400, e.message, e.details);
      if (mistaken(err)) throw new HttpError(400, (err as Error).message);
      throw err;
    }
  };
}
