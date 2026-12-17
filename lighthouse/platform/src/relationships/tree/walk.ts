// The list's tree, and the part of it each COORDINATOR AGENT is over (application_layer/server/folders/tree.py, the
// design "Coordinator agents over folders"; since S2 of step 35's untie, folders apart from groups): the platform's
// own. The agent layer knows none of it: it is given each coordinator agent's SCOPE (`scope`), made of the part it is
// over, and orders those by inclusion alone.
//
// The list is one tree: everything (ALL) -> folders, at any depth -> tasks, and the actors and app windows filed in
// them, whatever their group (filing.ts). A group is no place in it: who shares context with whom (the agent layer's).
// A coordinator agent is over one NODE:
//
//     "all"              the list root, including every actor
//     "group:<name>"     a legacy coordinator scope awaiting migration
//     "folder:<id>"      a folder, and the folders in it: the actors filed there, whatever their group ("groups:<id>",
//                        a folder of groups' before the untie, is read as the folder it is now)
//
// TASKS are nodes too (step 15b), "task:<id>" (tasks.ts's id): a leaf holding items -- actors, by their channel, and
// app windows, "app:<instance id>" -- each attached to the others (task_links.ts). A task is one group's (its node's
// `grp`), and sits where it is filed; an item is in one task at most.
//
// A coordinator agent's node is the platform's record of it (titles.ts's CoordinatorOver); none, its group's. There is
// none until the user starts one (coordinators.ts's `start`), and a node has one at most. An actor on its own (a group
// of one, `self:<channel>`) is in no group a coordinator agent is over, but a folder's covers it where it is filed.
//
// A node's SCOPE (`scope`): everything -- `all`; a group -- it; a folder -- the actors filed in it and in the folders
// in it. Each lists, besides, the coordinator agents over the nodes under it that none of its groups holds, and its
// own coordinator agent where none of them holds it: so a scope includes the scopes of the nodes under it. Its label is
// the node's. A scope lists agents only: an app window filed in a folder (`app:<id>`) is no agent.
//
// A coordinator agent over a group, or over a folder, is a member of a group, private as before (the agent layer's
// role record): it is shown that group's work. One over everything is in a group of its own, `self:<channel>`, like
// an actor on its own, and reads every group: the policy shows it their work, and none of them its.
import { compare, sortedStrings } from "../../shared/order.ts";
import { folderNode, kindOf, numberOf, type Snapshot, taskNode } from "./nodes.ts";
import { filedIn, pathOf, within } from "./filing.ts";

export const ALL = "all";
export const GROUPS = "groups:";
export const GROUP = "group:";
export const FOLDER = "folder:";
export const ALONE = "self:";
export const TASK = "task:";
export const WINDOW = "app:"; // an app window, as an item: "app:<instance id>"

export type Scope = { all: boolean; groups: string[]; agents: string[]; label: string };

export function scopeOf(s: Partial<Scope> = {}): Scope {
  return { all: !!s.all, groups: [...(s.groups ?? [])], agents: [...(s.agents ?? [])], label: s.label ?? "" };
}

export function sameScope(a: Scope | undefined, b: Scope): boolean {
  return a !== undefined && JSON.stringify(scopeOf(a)) === JSON.stringify(scopeOf(b));
}

export function groupNode(name: string): string {
  return GROUP + name;
}

/** "all", "group", "folder" (a folder of groups' "groups:<n>" too: the folder it is since the untie) or "task"; null
 * for no node. */
export function kind(node: string | null | undefined): string | null {
  const n = String(node || "");
  if (n === ALL) return ALL;
  if (n.startsWith(GROUPS) && n.length > GROUPS.length) return "folder";
  for (const prefix of [GROUP, FOLDER, TASK])
    if (n.startsWith(prefix) && n.length > prefix.length) return prefix.slice(0, -1);
  return null;
}

/** Whether a coordinator agent over `node` is over several groups: everything. */
export function aboveGroups(node: string | null | undefined): boolean {
  return kind(node) === ALL;
}

/** The node of a coordinator agent's session (a row of AgentAPI's `sessions`): the platform's record of it (`overs`),
 * else its group's. */
export function nodeOf(row: Record<string, unknown>, overs: Record<string, string>): string {
  return String(overs[String(row.session_id || "")] || "") || groupNode(String(row.gatherer || ""));
}

/** The number after a node's "kind:" (Python's int(): leading spaces and a sign let be); null for none. */
function idOf(node: string): number | null {
  const s = node.slice(node.indexOf(":") + 1).trim();
  return /^[+-]?\d+(_\d+)*$/.test(s) ? Number(s.replace(/_/g, "")) : null;
}

/** A node as the page or the API names it, checked: a ValueError (Error named so) for none. */
export function parse(text: string): string {
  const t = String(text || "").trim();
  const k = kind(t);
  const err = new Error(`which folder? '${t}' names none`);
  err.name = "ValueError";
  if (k === null) throw err;
  if (k === "folder" && idOf(t) === null) throw err;
  return t;
}

/** The list's tree, read once (nodes.ts's Snapshot, untied): what a question about places asks of it. `groups`: the
 * home's groups (AgentAPI's `group_names`). `titles`: the user's titles for groups. `tasks`: whether its tasks are in
 * it (a coordinator's question has none). */
export class Tree {
  readonly groups: string[];
  readonly titles: Record<string, string>;
  readonly s: Snapshot;
  private withTasks: boolean;

  constructor(s: Snapshot, groups: readonly string[], titles: Record<string, string> = {}, tasks = true) {
    this.s = s;
    this.groups = groups.filter((g) => !String(g).startsWith(ALONE));
    this.titles = { ...titles };
    this.withTasks = tasks;
  }

  /** The tree's node a node of this walk names ("groups:<n>": its folder's); null for none of a folder or task. */
  private nodeAt(node: string): string | null {
    const k = kind(node);
    const n = idOf(node);
    if (n === null) return null;
    return k === "task" ? taskNode(n) : k === "folder" ? folderNode(n) : null;
  }

  /** The folders from the top down to folder `id`, it last; null for one not there. */
  private chain(id: string): string[] | null {
    const out: string[] = [];
    const seen = new Set<string>();
    for (let at: string | null = id; at !== null; at = this.s.nodes.get(at)?.parent ?? null) {
      if (seen.has(at) || this.s.nodes.get(at)?.kind !== "folder") return null;
      seen.add(at);
      out.push(at);
    }
    return out.reverse();
  }

  /** The path from everything down to `node`, itself last; null for a node that is not there (a folder deleted). */
  path(node: string | null | undefined): string[] | null {
    const k = kind(node);
    const n = String(node);
    if (k === ALL) return [ALL];
    if (k === "group") return this.groups.includes(n.slice(GROUP.length)) ? [ALL, n] : null;
    const id = this.nodeAt(n);
    if (id === null) return null;
    if (k === "folder") {
      const c = this.chain(id);
      return c === null ? null : [ALL, ...c];
    }
    if (k === "task") {
      if (this.groupOf(n) === null) return null;
      const parent = this.s.nodes.get(id)?.parent ?? null;
      const at = parent === null ? [ALL] : this.path(parent);
      return at === null ? null : [...at, taskNode(numberOf(id) as number)];
    }
    return null;
  }

  /** The group of a node: a group's itself, a task's its own; a folder is no group's: null. */
  groupOf(node: string): string | null {
    const k = kind(node);
    if (k === "group") {
      const g = node.slice(GROUP.length);
      return this.groups.includes(g) ? g : null;
    }
    if (k === "task") {
      const tid = idOf(node);
      return tid === null ? null : this.groupOfTask(tid);
    }
    return null;
  }

  // ---- tasks: leaves holding actors and app windows

  /** The group the task `tid` is of; null: no task has it (or this tree is read without them). */
  groupOfTask(tid: number): string | null {
    if (!this.withTasks) return null;
    const r = this.s.nodes.get(taskNode(tid));
    return r?.kind === "task" && r.grp && this.groups.includes(r.grp) ? r.grp : null;
  }

  /** The task node the item (an actor's channel, or "app:<instance id>") of `group` is in; null: in none. */
  taskOf(group: string, item: string): string | null {
    const r = this.s.items.get(item);
    if (!this.withTasks || !r || kindOf(r.node) !== "task") return null;
    return this.s.nodes.get(r.node)?.grp === group ? `${TASK}${numberOf(r.node) as number}` : null;
  }

  /** The items of a task node: its actors' channels and its windows ("app:<instance id>"), as put in; [] for none. */
  itemsOf(node: string): string[] {
    const tid = kind(node) === "task" ? idOf(node) : null;
    if (tid === null || this.groupOfTask(tid) === null) return [];
    return this.s.itemsIn(taskNode(tid));
  }

  /** The app windows in a task node: their instance ids. */
  windowsOf(node: string): string[] {
    return this.itemsOf(node)
      .filter((i) => i.startsWith(WINDOW))
      .map((i) => i.slice(WINDOW.length));
  }

  /** The actors in a task node: their channels. */
  actorsOf(node: string): string[] {
    return this.itemsOf(node).filter((i) => !i.startsWith(WINDOW));
  }

  /** A folder's node ("folder:<n>") from a node of this walk; null for another. */
  folderOf(node: string | null | undefined): string | null {
    return kind(node) === "folder" ? this.nodeAt(String(node)) : null;
  }

  folderId(node: string): number | null {
    return kind(node) === "folder" ? idOf(node) : null;
  }

  /** The groups a coordinator agent over `node` reads: over everything, every group; else none (it reads its own). */
  reads(node: string | null | undefined): string[] {
    return aboveGroups(node) ? sortedStrings(this.groups) : [];
  }

  /** The actors filed in folder `id` or a folder in it -- a task's where its task is -- whatever their group, by the
   * keys they are filed as: the agents a coordinator agent over it covers (windows left out: module doc). */
  private filedUnder(id: string): string[] {
    const out: string[] = [];
    for (const i of this.s.items.values()) {
      if (i.item.startsWith(WINDOW)) continue;
      const f = filedIn(this.s, i.item);
      if (f !== null && within(this.s, f, id)) out.push(i.item);
    }
    return sortedStrings(out);
  }

  // ---- scopes

  /** The scope of the coordinator agent `mine` over `node` (module doc): `crews`, {agent: its node} of every
   * coordinator agent; `member`, {agent: its group}. A node no longer there (its folder deleted): none -- over no one.
   * */
  scope(
    node: string,
    crews: Record<string, string>,
    member: Record<string, string>,
    mine: string | null = null,
  ): Scope {
    const path = this.path(node);
    if (path === null) return scopeOf();
    const label = this.label(node);
    const k = kind(node);
    if (k === ALL)
      return scopeOf({
        all: true,
        label,
        agents: sortedStrings(Object.keys(member).filter((id) => member[id].startsWith(ALONE))),
      });
    const groups = k === "group" ? [node.slice(GROUP.length)] : [];
    const held = new Set(groups);
    const agents: string[] = [];
    if (k === "folder") agents.push(...this.filedUnder(this.nodeAt(node) as string));
    else if (k === "task") agents.push(...this.actorsOf(node));
    const at = path[path.length - 1];
    for (const [c, n] of Object.entries(crews).sort((a, b) => compare(a[0], b[0]) || compare(a[1], b[1]))) {
      // the coordinator agents over the nodes under it, and its own
      if ((c === mine || (n !== node && (this.path(n) ?? []).includes(at))) && !held.has(member[c])) agents.push(c);
    }
    return scopeOf({ groups, agents: [...new Set(agents)], label });
  }

  // ---- names

  title(group: string): string {
    return String(this.titles[group] || group);
  }

  /** A node as the agents and the page name it: "everything"; a group's name; a folder's path (`paper/Figures`); a
   * task's name; "" for a node that is not there. */
  label(node: string | null | undefined): string {
    const k = kind(node);
    const n = String(node);
    if (k === ALL) return "list root";
    if (k === "group") return n.slice(GROUP.length);
    const id = this.nodeAt(n);
    if (id === null) return "";
    if (k === "folder") return pathOf(this.s, id) ?? "";
    if (k === "task") return this.groupOf(n) === null ? "" : (this.s.nodes.get(id)?.name ?? "");
    return "";
  }
}
