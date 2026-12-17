// THE RAIL'S VIEW-MODEL (the list folded to a rail of tiles), from the same derivations and view as the list's (model.ts):
// (DESIGN.md 44.8) the apps open first, then one tree from the list's top (step 35) of the agents, the coordinator agents
// over its folders at their tops: its saved and closed lines first, then its folders (open in place, or folded to their
// names and counts), its actors. Only what
// the reader checks at the rail's foot (RailView's `show`): unchecked, only the folders with an actor not closed in them
// (a busy folder open unless the reader folded it there), and no saved or closed lines. Drilled into a folder (RailView's
// `at`): only the tree from there. The view draws it as it is (Rail.tsx); nothing here touches the page.
import { firstLine, plural } from "@lighthouse/ui/format";
import { key } from "@lighthouse/ui/home/keys";
import { askedOf } from "@lighthouse/ui/envelope";
import type { TreeFolder } from "@lighthouse/ui/home/list";
import { startsIn } from "./folder-groups";
import { crewAt } from "./groups";
import { boxKey, closedListed, folderKey, type ListView } from "./rows";
import { closeHow, crewShut, groupOf, isCoordinator, savedAs, statusOf } from "./status";
import { agentTasksByFolder, appTaskLeads, standaloneGroups } from "./apps-part";
import { taskApps, taskById, taskItems, taskLead, taskMembers, taskName } from "./tasks";
import {
  actorsWithin,
  closedKids,
  closedSays,
  crewFolder,
  folderById,
  folderOf,
  folderTally,
  kidFolders,
  membersOf,
  parentOf,
  shownClosed,
  within,
  type Member,
  type Tally,
} from "./tree";
import type { Actor, Gatherer, ListCtx, Task } from "./types";
import type { BoxView, RActor, RailModel, RailView, RFolder, RHere, RNode, RTask, RTile } from "./rail-rows";

export * from "./rail-rows";

const isAt = (sel: readonly [string, string] | null | undefined, g: string, c: string): boolean =>
  !!sel && sel[0] === g && sel[1] === c;

/** The rail, from the home, the list's view, and the rail's own. */
export function buildRail(ctx: ListCtx, view: ListView, rv: RailView): RailModel {
  return new RailBuilder(ctx, view, rv).rail();
}

class RailBuilder {
  private busy = { busy: new Set<number>(), kept: new Set<number>() };
  /** The agent tasks by the folder each is in: their tiles there, as the list has them (apps-part.ts) */
  private tasksAt: Map<number | null, { g: Gatherer; task: number }[]>;
  private appLeads: ReadonlySet<Actor>;
  constructor(
    private ctx: ListCtx,
    private view: ListView,
    private rv: RailView,
  ) {
    this.tasksAt = agentTasksByFolder(ctx);
    this.appLeads = appTaskLeads(ctx, this.tasksAt);
  }
  private tasksIn(id: number | null): RTask[] {
    return (this.tasksAt.get(id) ?? []).map(({ g, task }) => this.task(g, taskById(this.ctx, task)!));
  }
  /** The tiles of the agent tasks in folder `id` or a folder in it, open or shown: what a folded folder keeps in view. */
  private tasksShownWithin(id: number): RTask[] {
    const out: RTask[] = [];
    for (const at of this.tasksAt.keys())
      if (at !== null && within(this.ctx, at, id)) out.push(...this.tasksIn(at).filter((t) => t.current || t.open));
    return out;
  }

  rail(): RailModel {
    const { ctx, rv } = this;
    this.busy = this.busyFolders();
    const forget = [...rv.busyFolded].filter((k) => !this.busy.busy.has(Number(k)));
    // drilled in: there, or, it gone (or hidden), the list's top
    const here = rv.at ? folderById(ctx, rv.at.f) : null;
    const nodes: RNode[] = [];
    if (here && here.hidden !== "hidden") nodes.push(this.here(here));
    else nodes.push(...this.box(null, this.viewOf()));
    const tasks = here && here.hidden !== "hidden" ? [] : this.tasksIn(null); // (in a folder: there, `box`)
    const any = ctx.home.gatherers.some((g) => g.agents.length) || nodes.length > 0;
    if (!nodes.length) nodes.push({ kind: "none", key: "none", text: any ? "Nothing open here" : "No agents yet" });
    return { tasks, nodes, foot: any || tasks.length > 0, forget, show: rv.show };
  }

  // -- what is busy: an actor not closed, saved or not
  private railBusy(g: Gatherer, a: Actor): boolean {
    return !["Saved", "Closed"].includes(groupOf(this.ctx, g, a));
  }
  /** The ids of the folders with an actor active in them, at any depth (`busy`); and of those with one in them or one
   * open in a pane (`kept`: the folder of a closed one shown stays in view). */
  private busyFolders(): { busy: Set<number>; kept: Set<number> } {
    const { ctx } = this,
      busy = new Set<number>(),
      kept = new Set<number>();
    const up = (a: Actor, ids: Set<number>) => {
      for (let f = folderById(ctx, folderOf(ctx, a)); f && !ids.has(f.id); f = folderById(ctx, f.parent)) ids.add(f.id);
    };
    for (const { g, a } of membersOf(ctx)) {
      if (isCoordinator(a)) continue;
      if (this.railBusy(g, a)) {
        up(a, busy);
        up(a, kept);
      } else if (this.inPane(g, a)) up(a, kept);
    }
    return { busy, kept };
  }
  private viewOf(): BoxView {
    const { rv } = this;
    return {
      ...this.busy,
      only: !rv.show.folders && !rv.dragging,
      saved: rv.show.saved,
      closed: rv.show.closed,
    };
  }
  isOpenFolder(id: number): boolean {
    return this.view.foldersOpen.has(folderKey(id));
  }
  /** A busy folder is open unless the reader folded it in the rail; any other as the list has it. */
  private railOpen(f: TreeFolder, busy: ReadonlySet<number>): boolean {
    return busy.has(f.id) ? !this.rv.busyFolded.has(folderKey(f.id)) : this.isOpenFolder(f.id);
  }
  private inPane(g: Gatherer, a: Actor): boolean {
    return this.view.open.some((sel) => isAt(sel, g.name, a.channel));
  }
  private openIn(id: number): Member<Gatherer>[] {
    return actorsWithin(this.ctx, id).filter(({ g, a }) => this.inPane(g, a));
  }

  /** A box (`id` null: the list's top): its saved and closed lines first, then an open coordinator agent over a group or
   * everything filed there, its folders, its actors open -- at the list's top its folders last, as the list has them
   * (step 35); its agents alone (44.8: the apps are over them). */
  private box(id: number | null, v: BoxView): RNode[] {
    const { ctx, view } = this;
    const lines: RNode[] = [],
      crews: RNode[] = [],
      folders: RNode[] = [],
      open: RNode[] = [];
    for (const f of kidFolders(ctx, id)) {
      if (f.hidden === "hidden" || shownClosed(ctx, f)) continue; // hidden: out of it; closed: in its closed line
      if (v.only && !v.kept.has(f.id)) continue; // all in it closed, none in a pane: left out
      const isOpen = this.railOpen(f, v.busy);
      folders.push(this.folder(f, isOpen, v.busy.has(f.id), false, isOpen ? this.folderBox(f, v) : []));
      if (!isOpen) {
        folders.push(...this.tasksShownWithin(f.id)); // folded: the tasks open or shown, the actors in a pane
        for (const { g, a } of this.openIn(f.id)) if (!this.appLeads.has(a)) folders.push(this.actor(g, a));
      }
    }
    for (const [name, items] of standaloneGroups(ctx, id, this.appLeads)) {
      if (name === "Saved" || name === "Closed") {
        const k = boxKey(id),
          unfolded = view.foldOpen[name].has(k),
          what = name.toLowerCase() as "saved" | "closed";
        const kids = name === "Closed" ? closedKids(ctx, id) : [];
        const peek = () =>
          [...kids.flatMap((f) => this.openIn(f.id)), ...items.filter(({ g, a }) => this.inPane(g, a))].map(
            ({ g, a }) => this.actor(g, a),
          );
        if (!v[what]) {
          lines.push(...peek()); // its line not shown: those open in a pane, in view
          continue;
        }
        lines.push({
          kind: "fold",
          key: `fold:${id === null ? "" : id}/${name}`,
          name,
          foldKey: k,
          shown: unfolded,
          says: name === "Closed" ? closedSays(ctx, id, items.length) : `${items.length} ${what}`,
          title: `${unfolded ? "Hide" : "Show"} the ${what} ${kids.length ? "folders and agents" : "agents"}`,
        });
        if (unfolded) {
          const [listed, more] =
            name === "Closed"
              ? closedListed(items, view.closedPages.get(k) ?? 0, ({ g, a }) => this.inPane(g, a))
              : [items, 0];
          lines.push(...kids.flatMap((f) => this.closed(f)), ...listed.flatMap(({ g, a }) => this.rowsOf(g, a)));
          if (more) lines.push({ kind: "more", key: `more:${id === null ? "" : id}/${name}`, foldKey: k, more });
        } else lines.push(...peek());
        continue;
      }
      for (const { g, a } of items) (isCoordinator(a) ? crews : open).push(...this.rowsOf(g, a));
    }
    // an open coordinator agent over a group or everything filed here: at the box's top, above its folders; at the list's
    // top, its rows above its folders
    return id === null
      ? [...lines, ...crews, ...open, ...folders]
      : [...lines, ...crews, ...folders, ...this.tasksIn(id), ...open];
  }
  /** What an open folder shows: its coordinator agent first (a lead too, step 26), then its box. */
  private folderBox(f: TreeFolder, v: BoxView): RNode[] {
    const crew = this.crewOf(f.id);
    return [...(crew ? this.rowsOf(crew[0], crew[1]) : []), ...this.box(f.id, v)];
  }
  /** The coordinator agent over folder `id`, open (closed: listed as a closed actor is). */
  private crewOf(id: number): [Gatherer, Actor] | null {
    const [cg, crew] = crewAt(this.ctx, `folder:${id}`);
    return cg && crew && !crewShut(this.ctx, cg, crew) ? [cg, crew] : null;
  }
  private folder(f: TreeFolder, open: boolean, busy: boolean, closed: boolean, kids: RNode[]): RFolder {
    return {
      kind: "folder",
      key: `f:${f.id}`,
      card: key("", `folder:${f.id}`),
      g: startsIn(this.ctx, f.id),
      f,
      open,
      closed,
      busy,
      tally: folderTally(this.ctx, f.id),
      kids,
    };
  }
  /** A closed folder in the closed line: its name, greyed; open, all it holds -- its folders, then its actors, the latest
   * first -- folded, those of its actors open in a pane. */
  private closed(f: TreeFolder): RNode[] {
    const { ctx } = this;
    if (!this.isOpenFolder(f.id))
      return [this.folder(f, false, false, true, []), ...this.openIn(f.id).map(({ g, a }) => this.actor(g, a))];
    const mine = membersOf(ctx)
      .filter(({ a }) => (crewFolder(a) !== null ? crewFolder(a) === f.id : folderOf(ctx, a) === f.id))
      .sort((x, y) => (y.a.last || 0) - (x.a.last || 0));
    const kids = [
      ...kidFolders(ctx, f.id)
        .filter((k) => k.hidden !== "hidden")
        .flatMap((k) => this.closed(k)),
      ...mine.map(({ g, a }) => this.actor(g, a)),
    ];
    return [this.folder(f, true, false, true, kids)];
  }

  /** The rail drilled into a folder: the path over it, its name, then what is in it. */
  private here(f: TreeFolder): RHere {
    const { ctx } = this;
    const v = this.viewOf(),
      up = parentOf(ctx, f);
    const open = this.railOpen(f, v.busy);
    // the folders above it: a step each, a click showing only it
    const steps: { name: string; at: { f: number } }[] = [];
    const seen = new Set<number>();
    for (let k = folderById(ctx, up); k && !seen.has(k.id); k = folderById(ctx, parentOf(ctx, k))) {
      seen.add(k.id);
      steps.unshift({ name: k.name, at: { f: k.id } });
    }
    const kids: RNode[] = [];
    let counts: Tally | null = null;
    // its coordinator agent first -- folded, only if it is open in a pane, as the rest
    const crew = this.crewOf(f.id);
    const top = crew && (open || this.inPane(crew[0], crew[1])) ? crew : null;
    if (top) kids.push(...this.rowsOf(top[0], top[1]));
    if (open) {
      const box = this.box(f.id, v);
      kids.push(...(box.length ? box : [{ kind: "none" as const, key: "none", text: "Nothing open here" }]));
    } else {
      const t = folderTally(ctx, f.id);
      counts = countsAny(t) ? t : null;
      kids.push(
        ...this.tasksShownWithin(f.id),
        ...this.openIn(f.id)
          .filter(({ a }) => !this.appLeads.has(a))
          .map(({ g, a }) => this.actor(g, a)),
      );
    }
    return {
      kind: "here",
      key: `here:${f.id}`,
      g: startsIn(ctx, f.id),
      f,
      up: `Up: ${up === null ? "the list's top" : folderById(ctx, up)!.name}`,
      upAt: up === null ? null : { f: up },
      steps,
      name: f.name,
      open,
      busy: v.busy.has(f.id),
      counts,
      kids,
    };
  }

  // -- tiles
  /** An actor's tile (DESIGN.md 44.8: an app's own agent too, its app over the agents). */
  private rowsOf(g: Gatherer, a: Actor): RTile[] {
    return [this.actor(g, a)];
  }
  actor(g: Gatherer, a: Actor): RActor {
    const { ctx, view } = this;
    const current = !view.appSelected && isAt(view.focused, g.name, a.channel); // an app selected: it is, not the actor
    const picked = view.picks.g === g.name && view.picks.cs.has(a.channel);
    return {
      kind: "actor",
      key: `a:${g.name}/${a.channel}`,
      card: key(g.name, a.channel),
      g,
      a,
      status: statusOf(ctx, a),
      current,
      open: !current && this.inPane(g, a),
      picked,
      checked: picked && view.picks.cs.size >= 2,
      name: railName(a),
      saved: !!savedAs(ctx, g.name, a),
      close: closeHow(ctx, a),
      coordinator: isCoordinator(a),
    };
  }
  private task(g: Gatherer, t: Task): RTask {
    const { ctx, view } = this;
    const all = taskMembers(ctx, g, t.id),
      apps = taskApps(ctx, g, t.id),
      lead = taskLead(ctx, g, t.id);
    const status: RTask["status"] = lead ? statusOf(ctx, lead) : ["closed", "Closed"],
      current = view.selectedTask === `${g.name}\u0000t${t.id}`;
    return {
      kind: "task",
      key: `t:${g.name}/${t.id}`,
      coordinator: all.some(isCoordinator),
      card: key(g.name, `task:${t.id}`),
      g,
      t,
      name: taskName(ctx, g, t),
      status,
      face: lead,
      n: all.length,
      dot: !!lead,
      current,
      open: !current && (all.some((a) => this.inPane(g, a)) || apps.some((o) => view.appPanels.has(o.id))),
      what: plural(all.length, "agent"),
      first: lead?.channel ?? null,
      items: taskItems(ctx, g, t.id),
      members: all.length,
      saved: all.length > 0 && all.every((a) => !!savedAs(ctx, g.name, a)),
      closable: all.some((a) => closeHow(ctx, a) === "close"),
    };
  }
}

/** Whether a folded folder has a count the rail draws: any but idle (the rail marks no idle actor). */
const countsAny = (c: Tally): boolean =>
  !!(c.asking || c.error || c.notified || c.running || c.background || c.finished);

/** What the rail writes under an actor's avatar, and its card at its top: its name, else what it was last asked (a
 * message from another actor, as the list says it), else that it has had none. */
export function railName(a: Actor): RActor["name"] {
  if (a.name && a.name.text) return { text: a.name.text, cls: "" };
  const asked = askedOf(a.last_user_message, a.last_user_by);
  if (asked) return { text: firstLine(asked, 160), cls: "unnamed" };
  return { text: isCoordinator(a) ? "Coordinator agent" : "No message yet", cls: "none" };
}
