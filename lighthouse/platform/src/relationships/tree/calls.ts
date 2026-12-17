// The list's tree as one set of calls (DESIGN.md, step 15b, 2c; S2 of step 35's untie): `tree.*`, the system tier's,
// for the Sidebar, Groups, the Launcher and the page. Each names NODES as the tree has them ("folder:<n>", "task:<n>";
// none, "" or "all": the list's top -- a group is no node of it since the untie, only "group:<name>" naming a group
// for its title) and ITEMS as tasks do (an actor's channel, "app:<instance id>"); each change is made whole
// (calls.ts's `Changing`), so the coordinator agents' scopes follow and every open page's list is rung. Each answers
// what the change did (`made`, `set`, `regrouped`, `merged`, ...) with the list's tree after it, as the home gives it
// -- {nodes, items, now} (list_tree.ts's `listOf`) -- but a plan, which answers the plan alone. Filing never changes a
// group; a group changes only by tree.regroup (or tree.set_group's `move`).
//
//     tree.make {name, parent?, kind?}        a folder under `parent` (a folder; none: the top) -> made: its node;
//                                             kind "group": a new group, no node of the list -> made: "group:<name>"
//     tree.rename {node, name}                a folder's or task's name; "group:<name>": a group's title ("": its own)
//     tree.move {to, items?, group?, nodes?}  items of group `group` put under node `to` -- a folder, a task of their
//                                             group (joining it), the top -- each keeping its group (a task's every
//                                             item: the task with them; some of them: out of it); or one node, a
//                                             folder or a task, put under a folder or the top. `plan` and `keep` are
//                                             taken and change nothing: there is never anything to ask
//     tree.task {group, items, name?}         a new task of the items, where the first of them is
//     tree.remove {node}                      a folder gone, what was in it moved up
//     tree.close, tree.reopen {node}          a folder's actors closed, whatever their group, and it marked closed;
//                                             open again
//     tree.hide {node, choice}                a folder, a task or the top kept "hidden" or "shown" ("": as it is)
//     tree.set_group {node, group, move?, plan?}
//                                             (step 35) a folder's GROUP SETTING: the group what starts in it from now
//                                             on gets -- a group's name, "self:" (on its own), or none (unset: its
//                                             parent's; the top's, the home's start group) -> set. `move`: everything
//                                             under it now, whatever its group, put in the group it gives now (the
//                                             user's "put everything in it in X"), each kept where it is filed
//                                             (`plan`: what that would move, nothing set)
//     tree.regroup {items, to, plan?}         (step 35) actors and app windows put in group `to` ("self:": each actor
//                                             on its own) -- the agent layer's move -- each kept where it is filed ->
//                                             regrouped; `plan`: what it would move, to ask first. Or {from_group,
//                                             to}: a whole group into `to` (the merge: it gone; nothing in the list
//                                             moves)
//
// Each is the reader's own (the page's, the Sidebar's, the Launcher's, Groups': never an agent's), so what it does to
// an actor or a folder is marked touched as it is done (marks/touched.ts, step 26): a folder renamed or moved, actors
// moved and the folder they go in -- as a new actor put in the folder it was started in ("+") is.
import { quoted, textOf } from "../../shared/text.ts";
import { FolderError, Mistake } from "../errors.ts";
import type { Changing } from "../calls.ts";
import type { Groups } from "../groups.ts";
import { ALL, ALONE, APP_ITEM, folderNode, groupNamed, groupNode, kindOf, numberOf, type Snapshot } from "./nodes.ts";
import { type Filing, within } from "./filing.ts";
import { folderItem } from "../marks/touched.ts";

type Row = Record<string, unknown>;

export type TreeDeps = {
  changing: Changing;
  filing: Filing;
  groups: Groups;
  /** relationships.ts's taskChange: {gatherer, do, ...} */
  taskChange: (body: Row) => Promise<Row>;
  /** relationships.ts's title: {gatherer, title} */
  title: (body: Row) => Record<string, string>;
  /** marks' hide: {gatherer: the node's key, choice} */
  hide: (body: Row) => Record<string, string>;
  /** the tree now, untied */
  nodes: () => Snapshot;
  /** the list's tree as the home gives it: {nodes, items, now} */
  tree: () => Promise<Row>;
  /** the reader touched these items (marks/touched.ts): actors' channels, folders' "folder:<n>" */
  touch?: (group: string | null, items: string[]) => void;
  /** (step 35) the home's groups, by name (the agent layer's) */
  groupNames: () => Promise<string[]>;
  /** (step 35) folder `node`'s group setting kept as `group` (null: unset) */
  keepGroup: (node: string, group: string | null) => void;
  /** (step 35) the group each of `items` is in now (an actor's, the agent layer's; an app window's, its instance's);
   * one not known: none */
  groupsOf: (items: readonly string[]) => Promise<Map<string, string>>;
  /** (step 35) the home's start group, the list's top's ([start] group) */
  startGroup: () => Promise<string>;
  /** folder `node` closed (filing.ts's `close`, with the home and marks read now) -> the actors left open */
  close: (node: string) => Promise<{ channel: string; why: string }[]>;
};

/** A node named in a call: its id; null for the list's top. Mistake for what names none, or a group (no node). */
export function nodeOf(value: unknown): string | null {
  const t = textOf(value).trim();
  if (!t || t === ALL) return null;
  const k = kindOf(t);
  if (!k) throw new Mistake(`no node ${quoted(t)}: "folder:<n>" or "task:<n>"`);
  if (k === "group") throw new Mistake(`${quoted(t)}: a group is no place in the list (tree.regroup changes groups)`);
  return t;
}

/** A node a call needs: as `nodeOf`, the top refused. */
function needed(value: unknown, what = "which node? `node`"): string {
  const n = nodeOf(value);
  if (n === null) throw new Mistake(what);
  return n;
}

function listOf(value: unknown, what: string): string[] {
  if (value === null || value === undefined) return [];
  if (!Array.isArray(value)) throw new Mistake(`${what}, a list`);
  return [...new Set(value.map((v) => textOf(v).trim()))].filter((v) => v);
}

export class TreeCalls {
  private d: TreeDeps;

  constructor(d: TreeDeps) {
    this.d = d;
  }

  /** What a change answered, with the tree after it, and `extra`. */
  private async answer(got: Row, extra: Row = {}): Promise<Row> {
    return { ...got, ...extra, ...(await this.d.tree()) };
  }

  /** Folder `node` in `s`, checked: Mistake for a node not a folder's; FolderError for none there. */
  private folder(s: Snapshot, node: string): string {
    if (kindOf(node) !== "folder") throw new Mistake(`${quoted(node)} is not a folder`);
    if (s.nodes.get(node)?.kind !== "folder") throw new FolderError(`no folder ${quoted(node)}`);
    return node;
  }

  /** Task `node` in `s`: its group; Mistake for none. */
  private taskGroup(s: Snapshot, node: string): string {
    const r = s.nodes.get(node);
    if (kindOf(node) !== "task" || r?.kind !== "task" || !r.grp) throw new Mistake(`no task ${quoted(node)}`);
    return r.grp;
  }

  /** The actors of `group` among `items` put under `to` touched, and the folder they went in. */
  private touchMoved(s: Snapshot, group: string, items: readonly string[], to: string | null): void {
    const at = to === null ? null : kindOf(to) === "task" ? (s.nodes.get(to)?.parent ?? null) : to;
    const actors = items.filter((i) => !i.startsWith(APP_ITEM) && kindOf(i) === null);
    this.d.touch?.(group, actors);
    if (kindOf(at) === "folder") this.d.touch?.(null, [folderItem(numberOf(at) as number)]);
  }

  async make(a: Row): Promise<Row> {
    const kind = textOf(a.kind) || "folder";
    const parent = nodeOf(a.parent);
    if (kind === "group") {
      if (parent !== null) throw new Mistake("a group is no place in the list: make it with no `parent`");
      const made = await this.d.changing.made(() => this.d.groups.make(a.name), false);
      return this.answer({}, { made: made.group ? groupNode(String(made.group)) : null });
    }
    if (kind !== "folder") throw new Mistake(`a node of kind ${quoted(kind)}? "folder" or "group"`);
    if (kindOf(parent) === "task") throw new Mistake("a task holds no folders");
    const n = await this.d.changing.made(() => this.d.filing.folders.make(a.name, parent), false);
    return this.answer({}, { made: folderNode(n) });
  }

  async rename(a: Row): Promise<Row> {
    const raw = textOf(a.node).trim();
    const group = groupNamed(raw);
    if (group !== null) {
      this.d.title({ gatherer: group, title: textOf(a.name) });
      return this.answer({});
    }
    const node = needed(a.node);
    const s = this.d.nodes();
    if (kindOf(node) === "task") {
      const g = this.taskGroup(s, node);
      return this.answer(
        await this.d.taskChange({ gatherer: g, do: "rename", id: numberOf(node), to: textOf(a.name) }),
      );
    }
    this.folder(s, node);
    await this.d.changing.made(() => this.d.filing.folders.rename(node, a.name)); // (its label, a scope's)
    this.d.touch?.(null, [folderItem(numberOf(node) as number)]);
    return this.answer({});
  }

  async move(a: Row): Promise<Row> {
    const to = nodeOf(a.to);
    const plan = !!a.plan;
    const items = listOf(a.items, "which items? `items`");
    const nodes = listOf(a.nodes, "which nodes? `nodes`");
    if (!items.length && !nodes.length) throw new Mistake("move what? `items` or `nodes`");
    if (items.length && nodes.length) throw new Mistake("`items` or `nodes`, not both at once");
    const s = this.d.nodes();
    if (to !== null && !s.nodes.has(to)) throw new Mistake(`no node ${quoted(to)}`);
    if (plan) return {}; // no one's group changes: nothing to ask
    if (items.length) {
      const group = textOf(a.group).trim();
      return this.fileItems(s, group, items, to);
    }
    if (nodes.length > 1) throw new Mistake("one node at a time");
    const node = needed(nodes[0], "which node?");
    if (to !== null && kindOf(to) === "task") throw new Mistake("a task holds items, not folders or tasks");
    if (kindOf(node) === "task") {
      const g = this.taskGroup(s, node);
      return this.fileItems(s, g, s.itemsIn(node), to);
    }
    this.folder(s, node);
    await this.d.changing.made(() => this.d.filing.folders.move(node, to));
    this.d.touch?.(null, [folderItem(numberOf(node) as number)]);
    return this.answer({});
  }

  /** Items of `group` put under node `to` (null: the top), each keeping its group: into a task of their group,
   * joining it (refused since DESIGN.md step 44: nothing is put with an app by hand); else filed there -- an item of a
   * task moving its whole task (an app and its own agents go together), a task all of whose items move going with
   * them. */
  private async fileItems(s: Snapshot, group: string, items: string[], to: string | null): Promise<Row> {
    if (!group) throw new Mistake("whose items? `group`");
    if (items.some((i) => kindOf(i) !== null))
      throw new Mistake("a folder or task is a node: move it as one of `nodes`");
    if (to !== null && kindOf(to) === "task") {
      if (this.taskGroup(s, to) !== group)
        throw new Mistake("a task holds one group's items: regroup them first (tree.regroup)");
      const lead = s.itemsIn(to)[0] ?? null;
      if (lead === null) throw new Mistake(`no task ${quoted(to)}`);
      const got = await this.d.taskChange({ gatherer: group, do: "add", to: lead, items });
      this.touchMoved(s, group, items, to);
      return this.answer(got);
    }
    const whole = [...items];
    for (const i of items) {
      const task = s.items.get(i)?.node;
      if (task && kindOf(task) === "task" && s.nodes.get(task)?.grp === group) {
        for (const member of s.itemsIn(task)) if (!whole.includes(member)) whole.push(member);
      }
    }
    const actors = items.filter((i) => !i.startsWith(APP_ITEM) && kindOf(i) === null);
    await this.d.changing.made(() => this.d.filing.file(whole, to, { group, actors }));
    return this.answer({ filed: { group, items: whole, to } });
  }

  async task(a: Row): Promise<Row> {
    const group = textOf(a.group).trim();
    const items = listOf(a.items, "which items? `items`");
    if (items.length < 2) throw new Mistake("a task is two items or more: `items`");
    return this.answer(
      await this.d.taskChange({
        gatherer: group,
        do: "add",
        to: items[0],
        items: items.slice(1),
        name: a.name ?? null,
      }),
    );
  }

  async remove(a: Row): Promise<Row> {
    const node = this.folder(this.d.nodes(), needed(a.node));
    await this.d.changing.made(() => this.d.filing.folders.delete(node));
    return this.answer({});
  }

  /** A folder closed, its actors with it, or open again (`doing`). */
  async shut(a: Row, doing: "close" | "reopen"): Promise<Row> {
    const node = this.folder(this.d.nodes(), needed(a.node));
    if (doing === "reopen") {
      await this.d.changing.made(() => this.d.filing.folders.mark(node, false), false);
      return this.answer({});
    }
    const left = await this.d.changing.made(() => this.d.close(node));
    return this.answer(left.length ? { left } : {});
  }

  async hide(a: Row): Promise<Row> {
    const t = textOf(a.node).trim();
    const node = t === ALL ? ALL : needed(a.node);
    if (node !== ALL && !this.d.nodes().nodes.has(node)) throw new FolderError(`no node ${quoted(node)}`);
    this.d.hide({ gatherer: node, choice: textOf(a.choice) });
    return this.answer({});
  }

  /** (step 35) {node, group}: folder `node`'s group setting -- a group's name, ALONE, or none (null or "": unset) --
   * kept, every open page's list rung -> {set: {node, group}} and the tree. `move` (module doc): everything under it
   * put in the group it gives then; `plan`: what that would move. Mistake for a node not a folder; FolderError for no
   * such folder or group. */
  async setGroup(a: Row): Promise<Row> {
    const node = needed(a.node);
    if (kindOf(node) !== "folder")
      throw new Mistake(`${quoted(node)} has no group setting: a folder has one (the top's is the home's start group)`);
    const given = a.group === null || a.group === undefined ? "" : textOf(a.group).trim();
    const group: string | null = given === "" ? null : given;
    if (group !== null && group !== ALONE && group.startsWith(ALONE))
      throw new Mistake(`${quoted(group)}: a group's name, or "${ALONE}" for on its own`);
    if (a.move) {
      const s = this.d.nodes();
      this.folder(s, node);
      const after = group ?? s.startGroup(s.nodes.get(node)?.parent ?? null, await this.d.startGroup());
      const inside = this.under(s, node);
      const groups = await this.d.groupsOf(inside);
      const moving = inside.filter(
        (i) => groups.has(i) && groups.get(i) !== after && !(after === ALONE && i.startsWith(APP_ITEM)),
      );
      if (a.plan) return moving.length ? this.regroupItems(moving, after, true) : { plans: [] };
      const got = await this.setting(node, group);
      if (moving.length) await this.regroupItems(moving, after, false);
      return this.answer({ ...got, moved: moving });
    }
    return this.answer(await this.setting(node, group));
  }

  /** The items under folder `node`, at any depth: in it, in its folders, in their tasks. */
  private under(s: Snapshot, node: string): string[] {
    return [...s.items.values()]
      .filter((i) => {
        const at = kindOf(i.node) === "task" ? (s.nodes.get(i.node)?.parent ?? null) : i.node;
        return at !== null && within(s, at, node);
      })
      .map((i) => i.item);
  }

  /** The setting kept (the names checked first), every open page's list rung -> {set}. */
  private async setting(node: string, group: string | null): Promise<Row> {
    return this.d.changing.made(async () => {
      if (!this.d.nodes().nodes.has(node)) throw new FolderError(`no folder ${quoted(node)}`);
      if (group !== null && group !== ALONE && !(await this.d.groupNames()).includes(group))
        throw new FolderError(`no group ${quoted(group)}`);
      this.d.keepGroup(node, group);
      return { set: { node, group } };
    }, false);
  }

  /** (step 35) {items, to, plan?}: actors (channels) and app windows ("app:<id>") put in group `to` -- the agent
   * layer's move from the group each is in, each kept where it is filed -- or, `to` "self:", each actor on its own,
   * where it is. `plan`: what it would do, for the page to ask first -> {plans: [each group's: {from, actors, ...}]}.
   * Else -> {regrouped: {to, actors, apps}} and the tree. Mistake: no items, an item no group holds, an app to be on
   * its own. Or {from_group, to}: the merge (`mergeGroup`). */
  async regroup(a: Row): Promise<Row> {
    const to = textOf(a.to).trim();
    const from = a.from_group === undefined || a.from_group === null ? "" : textOf(a.from_group).trim();
    if (from) {
      if (a.items !== undefined && a.items !== null)
        throw new Mistake("regroup `items` or a whole group (`from_group`), not both");
      if (!to) throw new Mistake("into which group? `to`");
      return this.mergeGroup(from, to, !!a.plan);
    }
    const items = listOf(a.items, "which items? `items`");
    if (!items.length) throw new Mistake("regroup what? `items`, or a whole group: `from_group`");
    if (!to) throw new Mistake("into which group? `to`");
    return this.regroupItems(items, to, !!a.plan);
  }

  /** (step 35) {from_group, to}: every actor and app window of group `from` put in `to` -- the agent layer's merge (its
   * actors' history kept in the log as it was) -- `from` then gone; nothing in the list moves. `plan`: what it would
   * do, to ask first -> {merge: {from, to, actors, before, apps, crew?}}. Else -> {merged} and the tree. Mistake: on
   * its own on either side, the same group. */
  private async mergeGroup(from: string, to: string, plan: boolean): Promise<Row> {
    if (from.startsWith(ALONE) || to.startsWith(ALONE))
      throw new Mistake("an agent on its own is no group to merge: regroup it by its channel (`items`)");
    if (from === to) throw new Mistake("a group merges into another group, not into itself");
    if (plan) return { merge: await this.d.groups.mergePlan(from, to) };
    const merged = await this.d.changing.made(() => this.d.groups.merge(from, to));
    return this.answer({ merged });
  }

  private async regroupItems(items: readonly string[], to: string, plan: boolean): Promise<Row> {
    if (to.startsWith(ALONE) && to !== ALONE) throw new Mistake(`${quoted(to)}: a group's name, or "${ALONE}"`);
    if (to === ALONE && items.some((i) => i.startsWith(APP_ITEM)))
      throw new Mistake("an app window is not on its own: name a group for it");
    const groups = await this.d.groupsOf(items);
    const unknown = items.filter((i) => !groups.has(i));
    if (unknown.length) throw new Mistake(`in no group: ${unknown.map((u) => quoted(u)).join(", ")}`);
    const from = new Map<string, string[]>();
    for (const i of items) {
      const g = groups.get(i) as string;
      if (g === to) continue; // in it already
      from.set(g, [...(from.get(g) ?? []), i]);
    }
    const sources = [...from.entries()].sort(([x], [y]) => (x < y ? -1 : x > y ? 1 : 0));
    if (plan) {
      const plans: Row[] = [];
      for (const [g, its] of sources)
        plans.push(
          to === ALONE ? { from: g, to: ALONE, actors: its } : { from: g, ...(await this.d.groups.plan(g, to, its)) },
        );
      return { plans };
    }
    const actors: string[] = [];
    const apps: string[] = [];
    await this.d.changing.made(async () => {
      for (const [g, its] of sources) {
        if (to === ALONE) for (const c of its) await this.d.groups.alone(g, c);
        else await this.d.groups.move(g, to, its);
        for (const i of its) (i.startsWith(APP_ITEM) ? apps : actors).push(i);
      }
    });
    this.d.touch?.(to === ALONE ? null : to, actors);
    return this.answer({ regrouped: { to, actors, apps } });
  }

  /** The calls, by name, as the gate is given them. */
  calls(): Record<string, (a: Row) => Promise<Row>> {
    return {
      "tree.make": (a) => this.make(a),
      "tree.rename": (a) => this.rename(a),
      "tree.move": (a) => this.move(a),
      "tree.task": (a) => this.task(a),
      "tree.remove": (a) => this.remove(a),
      "tree.close": (a) => this.shut(a, "close"),
      "tree.reopen": (a) => this.shut(a, "reopen"),
      "tree.hide": (a) => this.hide(a),
      "tree.set_group": (a) => this.setGroup(a),
      "tree.regroup": (a) => this.regroup(a),
    };
  }
}
