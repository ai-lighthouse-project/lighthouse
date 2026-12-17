// What `lighthouse groups` asks of the platform (application_layer/server/folders/manage.py; POST /api/groups/manage,
// lighthouse/cli/groups.py): the home's groups read, and changed by name, as the page's Manage groups and "Group…" change
// them (groups.ts, tree/calls.ts). Since S2 of step 35's untie a group is no place in the list: who shares context with
// whom, the agent layer's. Its actors and app windows are filed wherever the user put them, and none of these changes
// moves anything in the list. A folder's GROUP SETTING says only what starts in it gets. Each change is said first,
// in words -- who starts and stops sharing context with whom -- then done, unless `dry_run`: then only said.
//
//     {op: "list"}                             every group, with how many actors (and app windows) it has; then the
//                                              actors on their own
//     {op: "show", group}                      one group: its actors and app windows, each with the folder it is filed
//                                              in, and the folders whose group setting names it
//     {op: "folder", path, to: own}            the folder `path` given a group of its own: a new group named after it,
//                                              its group setting, and everything in it put there, each where it is
//                                              (tree.set_group's `move`). `to: parent` is refused: a folder is part of
//                                              no group
//     {op: "actor", actor, to: alone|folder}   the actor on its own (groups.ts's `alone`), or put in the group of the
//                                              folder it is filed in (that folder's group setting, as what starts there
//                                              gets: tree.regroup), staying where it is filed
//     {op: "merge", group, into}               every actor and app window of the group put in `into`, the group gone
//                                              (groups.ts's `merge`); nothing moves in the list (`folder`, `keep`:
//                                              refused)
//     {op: "rename", group, title}             the group's title (the platform's: titles.ts): no one's context changes
//     {op: "actor", actor, to: <group>}        the actor put in that group (by its name or title), staying where it is
//                                              filed (tree.regroup)
//     {op: "app", app, to: <group>}            an app window -- its instance's id, four characters at least -- the same
//     {op: "group", path, group?, move?}       the folder's GROUP SETTING: the group what starts in it gets -- a group,
//                                              "alone", or none (unset: the folder it is in gives it) -- and, `move`,
//                                              everything in it now put in the group it gives then, each where it is
//                                              (tree.set_group)
//
// A PATH names a folder by its names from the list's top, joined by "/" (`making_ag/Work/Figures`: what was a group's
// box before the untie is a folder named after the group). An ACTOR is named by its id (or its first characters, four
// at least) or its name. -> {said: [lines], done, ...}; FolderError (said as the error) for a name not found, or a
// change the rules refuse.
//
// The groups and their agents are read through AgentAPI (`home_agents`), and changed through it (groups.ts, and the
// tree's calls); the groups' titles are the platform's own (titles.ts). A change done sets the coordinator agents'
// scopes after it (coordinators.ts's `follow`), and rings every open page's list.
import { cut, linesOf, quoted, textOf } from "../../shared/text.ts";
import { sortedBy, sortedStrings } from "../../shared/order.ts";
import { truthy } from "../../shared/arguments.ts";
import type { Agents, Row } from "../agent_calls.ts";
import { FolderError } from "../errors.ts";
import type { Tasks } from "../tasks.ts";
import type { Titles } from "../titles.ts";
import type { Whole } from "../calls.ts";
import type { Coordinators } from "../coordinators.ts";
import { type Groups, isAlone } from "../groups.ts";
import { type Filing, filedIn, folderName, pathOf, trimSlashes, within } from "../tree/filing.ts";
import { ALONE as SELF, APP_ITEM, kindOf, type Snapshot } from "../tree/nodes.ts";

const GroupError = FolderError;
const OWN = "own";
const PARENT = "parent";
const ALONE = "alone";
const FOLDER = "folder";
const COORDINATOR = "coordinator";

function actorTitle(a: Row): string {
  const named = a.name;
  const text = named && typeof named === "object" ? (named as Row).text : named;
  const said = String(a.last_user_message || "").trim();
  const first = linesOf(said);
  return String(text || (first.length ? cut(first[0], 60) : "") || "");
}

function who(a: Row): string {
  const title = actorTitle(a);
  return String(a.channel).slice(0, 8) + (title ? ` "${title}"` : "");
}

function plural(n: number, one: string): string {
  return `${n} ${one}` + (n === 1 ? "" : "s");
}

export type Deps = {
  agents: Agents;
  filing: Filing;
  groups: Groups;
  coordinators: Coordinators;
  tasks: Tasks;
  titles: Titles;
  whole: Whole;
  ring: () => void;
  /** an agent's own app's [app, instance] (apps/' `own_agents`), else null */
  ownAgentOf: (agent: string) => [string, string] | null;
  /** tree.regroup and tree.set_group (tree/calls.ts): what "Group…" does on the page */
  tree?: { regroup(a: Row): Promise<Row>; setGroup(a: Row): Promise<Row> };
  /** each app window's instance id, and its group */
  appGroups?: () => Map<string, string>;
  /** the home's start group, the list's top's ([start] group): what starts where no folder's setting says */
  startGroup: () => Promise<string>;
};

/** What a regroup's plans (tree.regroup's, tree.set_group's with `move`) say: who moves from which group to which,
 * and when their context changes. */
function movesSaid(h: Home, plans: Row[], to: string, whom: string | null = null): string {
  const n = plans.reduce((k, p) => k + ((p.actors ?? []) as unknown[]).length, 0);
  if (!n)
    return whom ? `${whom} is ${to === SELF ? "on its own" : `in ${h.title(to)}`} already.` : "Nothing in it moves.";
  const from = sortedStrings(new Set(plans.map((p) => h.title(String(p.from))))).join(", ");
  const joins = to === SELF ? "works on its own: it shares context with no other agent" : `joins ${h.title(to)}`;
  return (
    `${whom ?? (n === 1 ? "Its agent" : `Its ${n} agents and app windows`)} ${n === 1 || whom ? "leaves" : "leave"} ` +
    `${from} and ${joins}, staying where ${n === 1 || whom ? "it is" : "they are"} filed. ` +
    `${n === 1 || whom ? "It rebuilds its" : "They rebuild their"} context at the next call.`
  );
}

/** The home as `lighthouse groups` reads it: its groups (by name) and their agents -- read through AgentAPI -- the list's
 * tree, and the groups' titles (read at each ask: a change made since shows). */
class Home {
  groups = new Map<string, Row>();
  s!: Snapshot;

  private d: Deps;

  constructor(d: Deps) {
    this.d = d;
  }

  static async of(d: Deps): Promise<Home> {
    const h = new Home(d);
    const got = await d.agents.homeAgents(); // its agents as the home lists them
    for (const g of (got.gatherers ?? []) as Row[]) h.groups.set(String(g.name), g);
    for (const g of await d.agents.groupNames()) if (!h.groups.has(g)) h.groups.set(g, { name: g, agents: [] }); // (none in it yet)
    h.s = d.filing.read();
    return h;
  }

  title(name: string): string {
    return isAlone(name) ? "on its own" : this.d.titles.stored()[name] || name;
  }

  actors(group: string): Row[] {
    return ((this.groups.get(group)?.agents ?? []) as Row[]).filter((a) => a.role !== COORDINATOR);
  }

  /** {instance id: its group} of every app window. */
  apps(): Map<string, string> {
    return this.d.appGroups?.() ?? new Map<string, string>();
  }

  /** The group `ref` names, by its name or title (not an actor's on its own). */
  group(ref: string): string {
    const r = String(ref || "").trim();
    const names = [...this.groups.keys()].filter((n) => !isAlone(n));
    let found = names.filter((n) => n === r);
    if (!found.length) found = names.filter((n) => n.toLowerCase() === r.toLowerCase());
    if (!found.length) found = names.filter((n) => this.title(n).toLowerCase() === r.toLowerCase());
    if (!found.length) throw new GroupError(`no group ${quoted(r)}: \`lighthouse groups\` lists them`);
    if (found.length > 1) throw new GroupError(`${quoted(r)} names several groups: ${found.join(", ")}`);
    return found[0];
  }

  /** The folder at the path `ref` from the list's top -> its node. GroupError for none, or the top. */
  folder(ref: string): string {
    const p = trimSlashes(String(ref || "").trim());
    if (!p)
      throw new GroupError("which folder? Its path from the list's top, its names joined by / (`making_ag/Work`)");
    const node = this.d.filing.find(p, null);
    if (node === null) throw new GroupError("which folder? Its path from the list's top (`making_ag/Work`)");
    return node;
  }

  /** Folder `node`'s path from the list's top. */
  path(node: string): string {
    return pathOf(this.s, node) ?? "";
  }

  /** Where the item filed as one of `keys` is, in words: "in <its folder's path>", or "at the list's top". */
  where(keys: unknown[]): string {
    const key = keys.map((k) => (k ? String(k) : "")).find((k) => k && this.s.items.has(k));
    const at = key ? filedIn(this.s, key) : null;
    return at === null ? "at the list's top" : `in ${this.path(at)}`;
  }

  /** The keys actor `a` may be filed as: its channel, and the one it was started under. */
  static keys(a: Row): unknown[] {
    return [a.channel, a.started_as, ((a.session ?? {}) as Row).started_as];
  }

  /** The folder actor `a` is filed in; null: the list's top. */
  filedAt(a: Row): string | null {
    const key = Home.keys(a)
      .map((k) => (k ? String(k) : ""))
      .find((k) => k && this.s.items.has(k));
    return key ? filedIn(this.s, key) : null;
  }

  /** [its group, the actor] that `ref` names: its id, its first characters, or its name. */
  actor(ref: string): [string, Row] {
    const r = String(ref || "").trim();
    const every: [string, Row][] = [];
    for (const [g, x] of this.groups) for (const a of (x.agents ?? []) as Row[]) every.push([g, a]);
    let found = every.filter(([, a]) => a.channel === r);
    if (!found.length && r.length >= 4) found = every.filter(([, a]) => String(a.channel).startsWith(r));
    if (!found.length) found = every.filter(([, a]) => r && actorTitle(a).toLowerCase() === r.toLowerCase());
    if (!found.length)
      throw new GroupError(`no agent ${quoted(r)}: give its id (four characters at least) or its name`);
    if (found.length > 1)
      throw new GroupError(
        `${quoted(r)} names several agents: ` +
          found
            .slice(0, 6)
            .map(([, a]) => who(a))
            .join(", "),
      );
    return found[0];
  }

  /** The group each item filed under folder `node` (at any depth, a task's where its task is) is in now: [actors'
   * channels, app windows' items] by group. */
  under(node: string): Map<string, { actors: string[]; apps: string[] }> {
    const groupOf = new Map<string, string>();
    for (const [g, x] of this.groups)
      for (const a of (x.agents ?? []) as Row[]) for (const k of Home.keys(a)) if (k) groupOf.set(String(k), g);
    for (const [id, g] of this.apps()) groupOf.set(APP_ITEM + id, g);
    const out = new Map<string, { actors: string[]; apps: string[] }>();
    for (const i of this.s.items.values()) {
      const at = kindOf(i.node) === "task" ? (this.s.nodes.get(i.node)?.parent ?? null) : i.node;
      const g = groupOf.get(i.item);
      if (at === null || g === undefined || !within(this.s, at, node)) continue;
      const of = out.get(g) ?? { actors: [], apps: [] };
      (i.item.startsWith(APP_ITEM) ? of.apps : of.actors).push(i.item);
      out.set(g, of);
    }
    return out;
  }
}

function listing(h: Home): Row {
  const lines = [
    "Groups: each shares context within itself only. A group is no place in the list: its agents are filed " +
      "wherever the user put them (`lighthouse groups show <group>` says where).",
  ];
  const apps = new Map<string, number>();
  for (const g of h.apps().values()) apps.set(g, (apps.get(g) ?? 0) + 1);
  const rows: Row[] = [];
  for (const g of sortedBy(
    [...h.groups.keys()].filter((x) => !isAlone(x)),
    (x) => [h.title(x).toLowerCase()],
  )) {
    const n = h.actors(g).length;
    const k = apps.get(g) ?? 0;
    lines.push(
      `- ${h.title(g)}` +
        (h.title(g) !== g ? ` (${g})` : "") +
        `: ${plural(n, "agent")}` +
        (k ? `, ${plural(k, "app window")}` : ""),
    );
    rows.push({ name: g, title: h.title(g), actors: n, apps: k });
  }
  const lone = [...h.groups.keys()].filter(isAlone).flatMap((g) => h.actors(g));
  if (lone.length) {
    lines.push("On their own, sharing context with no one:");
    for (const a of lone) lines.push(`- ${who(a)}, ${h.where(Home.keys(a))}`);
  }
  return { said: lines, done: false, groups: rows };
}

function show(h: Home, ref: string): Row {
  const g = h.group(ref);
  const lines = [
    `${h.title(g)} (${g}): ${plural(h.actors(g).length, "agent")}, sharing context with each other only. Each is ` +
      "filed where the user put it:",
  ];
  for (const a of h.actors(g)) lines.push(`- ${who(a)} -- ${a.status || "idle"}, ${h.where(Home.keys(a))}`);
  for (const [id, x] of h.apps()) if (x === g) lines.push(`- app window ${id}, ${h.where([APP_ITEM + id])}`);
  const setting = sortedBy(
    [...h.s.nodes.values()].filter((n) => n.kind === "folder" && n.grp === g).map((n) => h.path(n.id)),
    (p) => [p.toLowerCase()],
  );
  for (const p of setting) lines.push(`- what starts in the folder ${p} joins it (the folder's group setting)`);
  return { said: lines, done: false, group: g };
}

export class Manage {
  private d: Deps;
  constructor(d: Deps) {
    this.d = d;
  }

  /** {op: "actor", actor, to: "alone"}: the actor on its own, staying where it is filed. */
  private async alone(h: Home, ref: string, dryRun: boolean): Promise<Row> {
    const [group, a] = h.actor(ref);
    const whom = who(a);
    if (isAlone(group)) throw new GroupError(`${whom} is on its own already`);
    const said = [
      `${whom} leaves ${h.title(group)} (${plural(h.actors(group).length - 1, "other")}) and works on its own, ` +
        `staying ${h.where(Home.keys(a))}: it shares context with no other agent, and none with it. It rebuilds its ` +
        "context at its next call.",
    ];
    if (dryRun) return { said, done: false };
    const got = await this.d.groups.alone(group, String(a.channel));
    return { said: [...said, `Done: ${whom} is on its own.`], done: true, alone: got };
  }

  /** {op: "merge", group, into}: every actor and app window of `group` put in `into`, `group` gone, a folder whose
   * group setting names it naming `into`; nothing moves in the list. */
  private async merge(
    h: Home,
    ref: string,
    into: string,
    at: string | null,
    keep: boolean,
    dryRun: boolean,
  ): Promise<Row> {
    if (at !== null || keep)
      throw new GroupError(
        "a merge moves nothing in the list: a group is no place in it, so there is no folder to merge into " +
          "(--folder) and no group to keep inside one (--keep). `lighthouse groups merge <group> <into>` puts its " +
          "agents in <into>, each staying where it is filed",
      );
    const g = h.group(ref);
    const to = h.group(into);
    if (g === to) throw new GroupError(`${h.title(g)} into itself? Name another group`);
    const plan = await this.d.groups.mergePlan(g, to);
    const n = Number(plan.actors) || 0;
    const apps = ((plan.apps ?? []) as unknown[]).length;
    const one = n + apps === 1;
    const joining = [...(n ? [plural(n, "agent")] : []), ...(apps ? [plural(apps, "app window")] : [])].join(" and ");
    const fromTop = (await this.d.startGroup().catch(() => "")) === g; // (the home's start group: the top's, `to`'s then)
    const settings = sortedBy(
      [...h.s.nodes.values()].filter((n) => n.kind === "folder" && n.grp === g).map((n) => h.path(n.id)),
      (p) => [p.toLowerCase()],
    );
    const said = [
      `${h.title(g)} will be removed.` +
        (joining
          ? ` Its ${joining} ${one ? "joins" : "join"} ${h.title(to)} and ${one ? "shares" : "share"} context with ` +
            `its ${plural(h.actors(to).length, "agent")} from ${one ? "its" : "their"} next call.`
          : ` It has no agents to join ${h.title(to)}.`),
      "Nothing moves in the list: each stays where it is filed.",
      ...(settings.length
        ? [
            `What starts in ${settings.length === 1 ? "the folder" : "the folders"} ${settings.join(", ")} ` +
              `joins ${h.title(to)} from now on (${settings.length === 1 ? "its" : "their"} group setting).`,
          ]
        : []),
      ...(fromTop ? [`New agents from the list's top start in ${h.title(to)} from now on.`] : []),
      "Their history stays in the log as it is.",
    ];
    if (dryRun) return { said, done: false };
    const merged = await this.d.groups.merge(g, to);
    return { said: [...said, `Done: ${h.title(g)}'s agents are in ${h.title(to)}.`], done: true, merged };
  }

  private rename(h: Home, ref: string, title: string, dryRun: boolean): Row {
    const g = h.group(ref);
    const named = folderName(title);
    const said = [`${h.title(g)} is called ${named} from now on; no one's context changes.`];
    if (!dryRun) this.d.titles.give(g, named);
    return { said, done: !dryRun };
  }

  /** What starts in folder `node` (null: the list's top) gets, as its setting and those above it give it, else the
   * home's start group. */
  private async startsIn(h: Home, node: string | null): Promise<string> {
    return h.s.startGroup(node, "") || (await this.d.startGroup());
  }

  /** {op: "folder", path, to: "own"}: a new group named after the folder, its setting, everything in it put there. */
  private async own(h: Home, ref: string, to: string, dry: boolean): Promise<Row> {
    if (to === PARENT)
      throw new GroupError(
        "a folder is part of no group now (groups are no places in the list), so it has none to go back to. To put " +
          "one group's agents in another: `lighthouse groups merge <group> <into>`; to put everything in a folder in one " +
          "group: `lighthouse groups set <path> <group> --move`",
      );
    if (to !== OWN) throw new GroupError("to what? own: a group of its own, named after it");
    const tree = this.d.tree;
    if (!tree) throw new GroupError("this platform has no group settings");
    const node = h.folder(ref);
    const where = h.path(node);
    const name = h.s.nodes.get(node)?.name ?? where;
    const under = h.under(node);
    const actors = [...under.values()].reduce((k, x) => k + x.actors.length, 0);
    const apps = [...under.values()].reduce((k, x) => k + x.apps.length, 0);
    const from = sortedStrings(new Set([...under.keys()].map((g) => h.title(g)))).join(", ");
    const what = [...(actors ? [plural(actors, "agent")] : []), ...(apps ? [plural(apps, "app window")] : [])];
    const said = [
      `${where} gets a group of its own, named ${name}: it becomes the folder's group setting, so what starts in it ` +
        "from now on joins it.",
      what.length
        ? `Its ${what.join(" and ")} ${actors + apps === 1 ? "leaves" : "leave"} ${from} and ${actors + apps === 1 ? "joins" : "join"} it, ` +
          `staying where ${actors + apps === 1 ? "it is" : "they are"} filed, and ${actors + apps === 1 ? "shares" : "share"} context ` +
          `with each other only. ${actors + apps === 1 ? "It rebuilds its" : "They rebuild their"} context at the next call.`
        : "Nothing is in it: what starts there later shares with each other only.",
    ];
    if (dry) return { said, done: false };
    const made = await this.d.whole.run(() => this.d.groups.make(name));
    const g = String(made.group);
    const got = await tree.setGroup({ node, group: g, move: true });
    return {
      said: [...said, `Done: ${h.title(g)} is a group of its own, ${where}'s group setting.`],
      done: true,
      own: { group: g, node },
      moved: got.moved ?? [],
    };
  }

  /** The changes the tree's calls make (tree.regroup, tree.set_group: what "Group…" does on the page), each kept where
   * it is filed -- said first, then done unless `dry_run` -- and `folder ... own`. Outside `answer`'s hold: the tree's
   * calls take it themselves. */
  private async regrouping(body: Row): Promise<Row> {
    const tree = this.d.tree;
    if (!tree) throw new GroupError("this platform has no group settings");
    const dry = truthy(body.dry_run);
    const h = await Home.of(this.d);
    const op = textOf(body.op);
    if (op === "folder") return this.own(h, textOf(body.path), textOf(body.to), dry);
    const groupOf = (raw: string) => (raw === ALONE ? SELF : h.group(raw));
    if (op === "group") {
      const node = h.folder(textOf(body.path));
      const where = h.path(node);
      const raw = textOf(body.group).trim();
      const to = raw === "" ? "" : groupOf(raw);
      const move = truthy(body.move);
      const after = to || (await this.startsIn(h, h.s.nodes.get(node)?.parent ?? null));
      const said = [
        to === ""
          ? `What starts in ${where} from now on gets what the folder it is in gives (${h.title(after)} now).`
          : `What starts in ${where} from now on ${to === SELF ? "works on its own" : `joins ${h.title(to)}`}.`,
      ];
      const plans = move ? ((await tree.setGroup({ node, group: to, move: true, plan: true })).plans as Row[]) : [];
      said.push(move ? movesSaid(h, plans ?? [], after) : "What is in it now stays in its group.");
      if (dry) return { said, done: false };
      const got = await tree.setGroup({ node, group: to, move });
      return { said: [...said, "Done."], done: true, set: got.set, moved: got.moved ?? [] };
    }
    let item: string;
    let whom: string;
    let to: string;
    if (op === "app") {
      const ref = textOf(body.app).trim();
      const ids = [...h.apps().keys()];
      let found = ids.filter((i) => i === ref);
      if (!found.length && ref.length >= 4) found = ids.filter((i) => i.startsWith(ref));
      if (found.length !== 1)
        throw new GroupError(
          found.length
            ? `${quoted(ref)} names several app windows: ${found.join(", ")}`
            : `no app window ${quoted(ref)}: give its instance's id (four characters at least)`,
        );
      item = APP_ITEM + found[0];
      whom = `The app window ${found[0]}`;
      to = groupOf(textOf(body.to).trim());
    } else {
      const [group, a] = h.actor(textOf(body.actor));
      item = String(a.channel);
      whom = who(a);
      if (textOf(body.to) === FOLDER) {
        // the group what starts where it is filed gets
        const at = h.filedAt(a);
        to = await this.startsIn(h, at);
        const there = at === null ? "the list's top" : h.path(at);
        if (to === group || (to === SELF && isAlone(group)))
          throw new GroupError(`${whom} is in the group ${there} gives already (${h.title(group)})`);
      } else to = groupOf(textOf(body.to).trim());
    }
    const plans = (await tree.regroup({ items: [item], to, plan: true })).plans as Row[];
    const said = [movesSaid(h, plans, to, whom)];
    if (dry || !plans.length) return { said, done: false };
    await tree.regroup({ items: [item], to });
    return { said: [...said, "Done."], done: true };
  }

  /** The answer to one `lighthouse groups` command that changes nothing but through groups.ts and titles (module doc). */
  async manage(body: Row): Promise<Row> {
    const op = textOf(body.op) || "list";
    const dry = truthy(body.dry_run);
    const h = await Home.of(this.d);
    if (op === "list") return listing(h);
    if (op === "show") return show(h, textOf(body.group));
    if (op === "actor") return this.alone(h, textOf(body.actor), dry);
    if (op === "merge")
      return this.merge(
        h,
        textOf(body.group),
        textOf(body.into),
        truthy(body.folder) ? textOf(body.folder) : null,
        truthy(body.keep),
        dry,
      );
    if (op === "rename") return this.rename(h, textOf(body.group), textOf(body.title), dry);
    throw new GroupError(`no command ${quoted(op)}: one of list, show, folder, group, agent, app, merge, rename`);
  }

  /** The answer to one `lighthouse groups` command (module doc), made whole: once something was done, the coordinator
   * agents' scopes set after it and every open page's list rung. A folder's group, an actor's or app window's put in
   * another group: the tree's calls' (`regrouping`), which take the hold, follow and ring themselves. */
  async answer(body: Row): Promise<Row> {
    const op = textOf(body.op);
    if (op === "group" || op === "app" || op === "folder" || (op === "actor" && textOf(body.to) !== ALONE))
      return this.regrouping(body);
    const got = await this.d.whole.run(async () => {
      const out = await this.manage(body);
      if (out.done) await this.d.coordinators.follow();
      return out;
    });
    if (got.done) this.d.ring(); // (the change over: what a page reads then is whole)
    return got;
  }
}
