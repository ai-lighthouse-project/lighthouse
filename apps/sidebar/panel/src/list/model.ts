// THE LIST'S VIEW-MODEL: what aside#agents draws, as plain data, from the home and what the page knows of it (ListCtx)
// and from the reader's choices and what is shown (ListView) -- (DESIGN.md 44.8) its Apps part, every app open, over
// one tree from the list's top of its agents (step 35's untie: a folder holds every group's actors, a group has no place
// in it; an app's own agents filed as any, in the App agents folder as the app makes them): its folders, its actors as rows,
// each row's status and words, its folds
// (closed, saved), the hidden folders. The view draws it as it is, in its order; nothing here touches the page.
import { firstLine, plural } from "@lighthouse/ui/format";
import { key, taskId } from "@lighthouse/ui/home/keys";
import { askedOf } from "@lighthouse/ui/envelope";
import type { TreeFolder } from "@lighthouse/ui/home/list";
import { LOCAL } from "@lighthouse/ui/home/executors";
import { instanceName } from "@lighthouse/ui/home/instances";
import { startsIn } from "./folder-groups";
import { peerOf } from "./peer";
import { crewAt, crewNode, crewPlace, totals } from "./groups";
import { closeHow, crewShut, groupOf, isCoordinator, savedAs, statusOf } from "./status";
import { agentTasksByFolder, appTaskLeads, standaloneGroups } from "./apps-part";
import {
  actorTitle,
  taskItems,
  taskActors,
  taskApps,
  taskById,
  taskLead,
  taskMembers,
  taskName,
  taskOf,
} from "./tasks";
import {
  actorsWithin,
  closedKids,
  closedSays,
  crewFolder,
  folderOf,
  folderTally,
  hiddenFolders,
  kidFolders,
  membersOf,
  OPEN,
  shownClosed,
  within,
  type Member,
} from "./tree";
import type { Actor, Gatherer, ListCtx, Task } from "./types";
import {
  TASKS_GROUP,
  boxKey,
  closedListed,
  CREW_GROUP,
  folderKey,
  type ActorRow,
  type FoldNode,
  type FolderNode,
  type ListModel,
  type ListView,
  type Node,
  type Row,
  type TaskRow,
} from "./rows";

export * from "./rows";

const isAt = (sel: readonly [string, string] | null | undefined, g: string, c: string | null): boolean =>
  !!sel && sel[0] === g && sel[1] === c;

/** (step 34c) Where a row's agent runs, or its app instance is placed, said where it is not this Lighthouse: {onInstance}
 * (the instance's name), else nothing. */
const onInstanceOf = (machine: string | null | undefined): { onInstance?: string } =>
  machine && machine !== LOCAL ? { onInstance: instanceName(machine) } : {};
/** The list, from the home and what is shown. */
export function buildList(ctx: ListCtx, view: ListView): ListModel {
  return new Builder(ctx, view).list();
}

/** (step 35) What the list says once it has waited past the platform start's minute to be made plain folders (the
 * home's `list_update`, the platform's `waits`): why it can't be yet -- the group Lighthouse could not read -- where the
 * log says so, and that only moving and filing wait (agents start, work and open apps as ever). None: not waiting. */
export function waitSays(w: { state: string; why?: string; log?: string } | null | undefined): string | null {
  if (!w || w.state !== "waiting") return null;
  return (
    `Your list can't be made plain folders yet: ${w.why || "Lighthouse could not read every group"}. ` +
    "Until it can, moving and filing wait; agents start, work and open apps as ever. " +
    `Lighthouse tries again when it next starts${w.log ? `; its log says more: ${w.log}` : ""}.`
  );
}

/** Keep the agents with visible panes reachable while their section is folded. */
function shownAgents(nodes: Node[]): (ActorRow | TaskRow)[] {
  return nodes.flatMap((node) => {
    if (node.kind === "actor" || node.kind === "task") return node.current || node.open ? [node] : [];
    return "kids" in node && node.kids ? shownAgents(node.kids) : [];
  });
}

class Builder {
  /** The agent tasks by the folder each is in: drawn there (apps-part.ts) */
  private tasksAt: Map<number | null, { g: Gatherer; task: number }[]>;
  private appLeads: ReadonlySet<Actor>;
  constructor(
    private ctx: ListCtx,
    private view: ListView,
  ) {
    this.tasksAt = agentTasksByFolder(ctx);
    this.appLeads = appTaskLeads(ctx, this.tasksAt);
  }
  /** The rows of the agent tasks in folder `id` (null: the list's top). */
  private tasksIn(id: number | null): TaskRow[] {
    return (this.tasksAt.get(id) ?? []).map(({ g, task }) => this.taskRow(g, taskById(this.ctx, task)!, TASKS_GROUP));
  }
  /** The rows of the agent tasks in folder `id` or a folder in it, open or shown: what a folded folder keeps in view. */
  private tasksShownWithin(id: number): TaskRow[] {
    const out: TaskRow[] = [];
    for (const at of this.tasksAt.keys())
      if (at !== null && within(this.ctx, at, id)) out.push(...this.tasksIn(at).filter((t) => t.current || t.open));
    return out;
  }

  list(): ListModel {
    const { ctx, view } = this;
    const all = ctx.home.gatherers;
    const tasks = this.tasksIn(null); // (those in a folder: there, boxRows)
    const top = this.boxRows(null);
    const hidden = hiddenFolders(ctx).map((f) => ({ f, title: f.name }));
    return {
      home: ctx.home.home,
      merged: !!ctx.home.merged,
      empty:
        top.length || tasks.length || view.folderEdit || hidden.length
          ? null
          : !all.length
            ? "No agents yet."
            : "Nothing here yet.",
      wait: waitSays(ctx.home.list_update),
      tasks: view.agentsFolded ? tasks.filter((task) => task.current || task.open) : tasks,
      top: view.agentsFolded ? shownAgents(top) : top,
      agentsFolded: view.agentsFolded,
      adding: !!view.adding && view.adding.folder === null,
      hidden,
      visible: all,
      totals: totals(ctx),
    };
  }

  isOpenFolder(id: number): boolean {
    return this.view.foldersOpen.has(folderKey(id));
  }
  private inPane(g: Gatherer, c: string): boolean {
    return this.view.open.some((sel) => isAt(sel, g.name, c));
  }
  private openIn(id: number): Member<Gatherer>[] {
    return actorsWithin(this.ctx, id).filter(({ g, a }) => this.inPane(g, a.channel));
  }
  private editingNew(parent: number | null): boolean {
    const e = this.view.folderEdit;
    return !!e && e.id === null && e.parent === parent;
  }

  /** A box's rows: a new folder's name typed, an open coordinator agent over a group or everything filed there (at the
   * box's top, above its folders, as a folder's own is), its folders (not hidden, nor closed: in its closed line), its
   * actors open, its folds -- its agents alone (DESIGN.md 44.8: the apps are the Apps part's). `id`: the folder; null, the list's top -- whose folders, the new one's name typed
   * first, come last, under its own rows, as they were under the group boxes' (step 35). */
  boxRows(id: number | null): Node[] {
    const { ctx } = this,
      out: Node[] = [],
      folders: Node[] = [];
    const naming: Node[] = this.editingNew(id)
      ? [{ kind: "folder-new", key: `folder:new:${id === null ? "" : id}` }]
      : [];
    if (id !== null) out.push(...naming);
    else folders.push(...naming);
    const groups = standaloneGroups(ctx, id, this.appLeads);
    const open = groups.find(([name]) => name === OPEN)?.[1] ?? [];
    for (const { g, a } of open) if (isCoordinator(a)) out.push(...this.rowsOf(g, a, CREW_GROUP));
    for (const f of kidFolders(ctx, id))
      if (f.hidden !== "hidden" && !shownClosed(ctx, f)) folders.push(...this.folderRows(f));
    if (id !== null) out.push(...folders, ...this.tasksIn(id));
    for (const [name, list] of groups) {
      if (name === "Saved" || name === "Closed") out.push(this.foldRow(id, name, list));
      else for (const { g, a } of list) if (!isCoordinator(a)) out.push(...this.rowsOf(g, a, name));
    }
    if (id === null) out.push(...folders);
    return out;
  }
  /** A fold of saved or closed actors: its line, and under it, open, its actors -- its closed folders first -- or,
   * folded, those open in a pane. */
  private foldRow(id: number | null, name: "Saved" | "Closed", list: Member<Gatherer>[]): FoldNode {
    const { ctx } = this;
    const k = boxKey(id),
      shown = this.view.foldOpen[name].has(k);
    const kids = name === "Closed" ? closedKids(ctx, id) : [];
    const [listed, more] =
      shown && name === "Closed"
        ? closedListed(list, this.view.closedPages.get(k) ?? 0, ({ g, a }) => this.inPane(g, a.channel))
        : [list, 0];
    return {
      kind: "fold",
      key: `${id === null ? "" : id}/${name}`,
      name,
      foldKey: k,
      shown,
      says: name === "Closed" ? closedSays(ctx, id, list.length) : `${list.length} ${name.toLowerCase()}`,
      title:
        name === "Saved"
          ? `${shown ? "Hide" : "Show"} the saved agents that are closed`
          : `${shown ? "Hide" : "Show"} the closed ${kids.length ? "folders and agents" : "agents"}`,
      kids: shown
        ? [...kids.flatMap((f) => this.folderRows(f)), ...listed.flatMap(({ g, a }) => this.rowsOf(g, a, name))]
        : [...kids.flatMap((f) => this.openIn(f.id)), ...list.filter(({ g, a }) => this.inPane(g, a.channel))].map(
            ({ g, a }) => this.actorRow(g, a, groupOf(ctx, g, a)),
          ),
      more,
    };
  }
  /** A folder's line, and under it, open, its box -- a closed one's, all it holds -- or, folded, its actors open in a
   * pane, its coordinator agent first if it is one of them. */
  folderRows(f: TreeFolder): Node[] {
    const { ctx, view } = this;
    const open = this.isOpenFolder(f.id),
      closed = shownClosed(ctx, f),
      t = folderTally(ctx, f.id);
    const e = view.folderEdit,
      fc = view.folderClosing;
    const node: FolderNode = {
      kind: "folder",
      key: `folder:${f.id}`,
      g: startsIn(ctx, f.id),
      f,
      open,
      closed,
      tally: t,
      held: t.open + t.saved + t.closed,
      editing: !!e && e.id === f.id,
      asking: !!fc && fc.from === "list" && fc.id === f.id,
      crew: !!crewAt(ctx, `folder:${f.id}`)[1],
      kids: null,
      empty: null,
      peek: [],
      adding: !!view.adding && view.adding.folder === f.id,
    };
    const crew = closed ? null : this.crewRow(`folder:${f.id}`);
    if (open) {
      node.kids = closed ? this.closedRows(f.id) : [...(crew ? [crew] : []), ...this.boxRows(f.id)];
      if (!node.kids.length)
        node.empty = ctx.snapshot || closed ? "Empty" : "Empty · drag agents here or start one with +";
    } else
      node.peek = [
        ...(crew && crew.kind === "actor" && this.inPane(crew.g, crew.a.channel) ? [crew] : []),
        ...this.tasksShownWithin(f.id),
        ...this.openIn(f.id)
          .filter(({ a }) => !this.appLeads.has(a))
          .map(({ g, a }) => this.actorRow(g, a, groupOf(ctx, g, a))),
      ];
    return [node];
  }
  /** What a closed folder holds, all closed: its folders, then its actors -- its coordinator agent among them -- the
   * latest first. */
  private closedRows(id: number): Node[] {
    const { ctx } = this;
    const mine = membersOf(ctx)
      .filter(({ a }) => (crewFolder(a) !== null ? crewFolder(a) === id : folderOf(ctx, a) === id))
      .sort((x, y) => (y.a.last || 0) - (x.a.last || 0));
    return [
      ...kidFolders(ctx, id)
        .filter((f) => f.hidden !== "hidden")
        .flatMap((f) => this.folderRows(f)),
      ...mine.flatMap(({ g, a }) => this.rowsOf(g, a, groupOf(ctx, g, a))),
    ];
  }

  /** An actor's rows: its own row (DESIGN.md 44.8: an app's own agent too, its app in the Apps part). */
  rowsOf(g: Gatherer, a: Actor, group: string): Row[] {
    return [this.actorRow(g, a, group)];
  }
  /** The coordinator agent's row at the top of the folder `node` it is over (never a face on the folder's line; folded,
   * it folds away with the rest): none while it has none, or it is closed (crewShut: listed as a closed actor is). A lead
   * (step 26) as any. */
  crewRow(node: string): Row | null {
    const [cg, a] = crewAt(this.ctx, node);
    return cg && a && !crewShut(this.ctx, cg, a) ? this.rowsOf(cg, a, CREW_GROUP)[0] || null : null;
  }

  private naming(gname: string, c: string): boolean {
    const r = this.view.renaming;
    return !!r && r.g === gname && r.c === c;
  }
  actorRow(g: Gatherer, a: Actor, group: string): ActorRow {
    const { ctx, view } = this;
    const away = view.away && isAt(view.selected, g.name, a.channel);
    const current = !away && !view.appSelected && !view.appsOnly && isAt(view.focused, g.name, a.channel);
    const open = !current && !away && !view.appsOnly && this.inPane(g, a.channel);
    const picked = view.picks.g === g.name && view.picks.cs.has(a.channel);
    const named = (a.name && a.name.text) || "",
      asked = askedOf(a.last_user_message, a.last_user_by);
    const coordinator = isCoordinator(a);
    const t = taskOf(ctx, a),
      task = key(g.name, t === null ? a.channel : taskId(t));
    const ofApp = t !== null && taskApps(ctx, g, t).length > 0;
    return {
      kind: "actor",
      key: `${g.name}/${a.channel}`,
      g,
      a,
      group,
      status: statusOf(ctx, a),
      current,
      open,
      picked,
      checked: picked && view.picks.cs.size >= 2,
      naming: this.naming(g.name, a.channel),
      coordinator,
      named,
      asked,
      label: {
        text:
          named ||
          (asked
            ? firstLine(asked, 200)
            : coordinator
              ? `Coordinates ${crewPlace(ctx, crewNode(g, a))}`
              : "No message yet"),
        cls: named ? "" : asked ? "unnamed" : "none",
      },
      saved: !!savedAs(ctx, g.name, a),
      close: closeHow(ctx, a),
      task,
      tab: view.tab(task),
      ofApp,
      ...onInstanceOf(a.session?.machine),
      ...peerOf(a),
    };
  }
  taskRow(g: Gatherer, t: Task, group: string): TaskRow {
    const { ctx, view } = this;
    const all = taskMembers(ctx, g, t.id),
      apps = taskApps(ctx, g, t.id),
      lead = taskLead(ctx, g, t.id),
      open = taskActors(ctx, g, t.id);
    const task = `${g.name}\u0000t${t.id}`,
      current = view.selectedTask === task;
    const items = taskItems(ctx, g, t.id);
    return {
      kind: "task",
      key: `${g.name}/task:${t.id}`,
      g,
      t,
      group,
      status: lead ? statusOf(ctx, lead) : ["closed", "Closed"],
      name: taskName(ctx, g, t),
      current,
      open: !current && (all.some((a) => this.inPane(g, a.channel)) || apps.some((o) => view.appPanels.has(o.id))),
      what: plural(all.length, "agent"),
      first: lead?.channel ?? null,
      naming: this.naming(g.name, `task:${t.id}`),
      members: all,
      apps,
      items,
      faces: (open.length || !lead || !this.appLeads.has(lead) ? open.slice(0, 3) : [lead]).map((a) => ({
        a,
        status: statusOf(ctx, a),
        said: actorTitle(a),
      })),
      more: Math.max(0, open.length - 3),
      saved: all.length > 0 && all.every((a) => !!savedAs(ctx, g.name, a)),
      closable: all.some((a) => closeHow(ctx, a) === "close"),
      coordinator: all.some(isCoordinator),
      task,
      tab: view.tab(task),
    };
  }
}
