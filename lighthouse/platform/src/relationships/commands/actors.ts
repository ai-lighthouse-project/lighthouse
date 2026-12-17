// What an actor's `lighthouse actors` asks of the list's folders (lighthouse/cli/actors.py; since step 37.2 the lighthouse app's
// actors_<op> tools, which ask it for the agent whose call they answer: agents/for_apps.ts's actors.list_op), answered
// by the platform: the folders are its own. Whom the asker can name,
// and the agent a name names for it, are the agent layer's (AgentAPI's `actors_reach`, `actors_find`, asked as the
// platform for the asker); the rest of `lighthouse actors` is the agent layer's, each its own call, which `lighthouse
// actors` makes of the agent service itself -- the agent layer asking the platform, as its application, what it keeps
// of the agents it shows (application.ts: `marks`, `app_agents`) and where a new one goes (`place`, `placed`: here
// `placeNew`, `fileNew`).
//
// Since S2 of step 35's untie the list is one tree of folders, whatever the groups of what is filed in them: a group is
// no place in it (who shares context with whom: the agent layer's). The asker names a folder by its PATH from its
// ROOT: a coordinator agent over a folder, from its folder down; everyone else -- an actor, a coordinator agent over a
// group or over everything -- from the list's top. There is no group in a path.
//
//     folders   the folders under the asker's root as one tree, each with the actors in it the asker reaches (open
//               or saved, the latest first; the closed counted; each saying its group) and the folders in it, and
//               those at the root's top
//     folder    a folder made (`new`), renamed (`rename`), put in another (`move`; `group`: then everything in it put
//               in that group, tree.set_group's `move`), given a group of its own (`split`: a new group named after
//               it, its setting, everything in it put there) or deleted (`delete`: what was in it moved up) -- each
//               named by its path (`Harnesses/Codex`)
//     move      actors, of any groups, put in a folder (made if new), or at the root's top; `group`: also put in that
//               group (groups.ts's `move`, from each one's), each staying where it is filed
//     save      an actor saved for later, as the bookmark in the list saves one (marks/, per group) -- and put in a
//               folder, if one is named (made if new), or at the root's top (`unfiled`); `unsave`, no longer saved
//     alone     an actor taken out of every group (groups.ts's `alone`): on its own, staying where it is filed
//     placeNew, fileNew   where a new actor an agent starts goes (`lighthouse actors new`, the agent layer's): in the
//               folder at the path `folder` if given (made if new); else where the asker is -- a folder's coordinator
//               agent's folder; anyone else's (an actor, a coordinator agent over a group or over everything) the
//               folder it is filed in, the top where it is in none -- in the asker's group (`startGroupFor`);
//               then, started, filed there
//     placeSubagent, fileSubagent   the same for a subagent (`--subagent`, step 26: leads.ts): a coordinator agent's
//               where any of its actors goes; any other asker made the lead of a folder of its own first, then as a
//               coordinator agent over that folder -- its subagents there, or in the folder at the path `folder` in it
//
// A coordinator agent moves and files only the actors its scope reaches, and only under its root. Each change is made
// whole (`whole`), the coordinator agents' scopes set after it (coordinators.ts's `follow`), and every open page's
// list rung (`ring`); a folder's group setting with what is in it moved (`folder split`, `folder move --group`) is
// tree.set_group's, after the change, outside it (the tree's calls take the hold themselves). A refusal is a
// FolderError, in the words the command prints.
//
//     answer(actor, op, body)    the answer to one `lighthouse actors <op>` of the list's folders' (the rest is the
//                                agent layer's: the command asks the agent service itself)
//     treeText(actor, where)     platform_ls (the gateway's tool), `lighthouse ls`: one place of the list
import type { Marks, SavedMarks } from "../../interfaces/relationships.ts";
import { asText, quoted, textOf } from "../../shared/text.ts";
import { truthy } from "../../shared/arguments.ts";
import { folders, treeText } from "./ls.ts";
import type { Agents, Row } from "../agent_calls.ts";
import { FolderError } from "../errors.ts";
import type { Tasks } from "../tasks.ts";
import type { CoordinatorOver } from "../titles.ts";
import type { Whole } from "../calls.ts";
import type { Coordinators } from "../coordinators.ts";
import { type Groups, isAlone } from "../groups.ts";
import type { Leads } from "../leads.ts";
import { type Filing, filedIn, folderName, isTop, lookUp, pathNames, pathOf } from "../tree/filing.ts";
import { ALONE, folderNode, numberOf, type Snapshot } from "../tree/nodes.ts";
import { kind, nodeOf, type Tree } from "../tree/walk.ts";

export const OWN = ["folders", "folder", "move", "save", "unsave", "alone"];
export const CLOSED = "closed";

/** An app's instance as the agent layer reads it (application.ts's `appInstances`). */
export type AppInstance = {
  id: string;
  app: string;
  title: string;
  directory: string | null;
  shown: string;
  used_by: string;
  one_per_group: boolean;
  own_agents: string[];
};

/** The channel the actor `a` is kept as, of {channel: ...} (saved, or filed): its own, else the one it was started
 * under (a codex session's from before `ag --channel`, renamed to its thread since), as the page's `savedAs` finds it;
 * null: not kept there. */
export function keptAs(a: Row, keys: Record<string, unknown>): string | null {
  const started = a.started_as as string | undefined;
  const channel = String(a.channel);
  return channel in keys ? channel : started && started in keys ? started : null;
}

/** The item the actor `a` is filed as in `s` (its channel, else the one it was started under); null: filed nowhere
 * (at the list's top). */
export function itemOf(s: Snapshot, a: Row): string | null {
  const channel = String(a.channel);
  const started = a.started_as ? String(a.started_as) : null;
  return s.items.has(channel) ? channel : started && s.items.has(started) ? started : null;
}

export type Deps = {
  agents: Agents;
  filing: Filing;
  /** the home's start group, the list's top's ([start] group) */
  startGroup: () => Promise<string>;
  groups: Groups;
  coordinators: Coordinators;
  tasks: Tasks;
  over: CoordinatorOver;
  marks: Marks;
  whole: Whole;
  ring: () => void;
  appInstances: (group: string) => AppInstance[];
  /** the link to an instance's pane (ag://<app>?instance=<id>), an app with a panel's; else null (none given: none) */
  paneLink?: (i: AppInstance) => string | null;
  /** where subagents go, and how long (leads.ts) */
  leads: Leads;
  /** tree.set_group (tree/calls.ts): a folder's group setting, `move`: everything in it put in that group */
  tree: { setGroup(a: Row): Promise<Row>; regroup(a: Row): Promise<Row> };
};

/** Who asks, and what it can name (the agent layer's `reach`), with the list's tree: its group `g`, itself `me`, the
 * agents it can name `agents` (it first; each with its group, `started_as`, `coordinator`), and -- a coordinator
 * agent's -- the node it is over (`node`; null for an actor). */
export class Asker {
  g = "";
  agents: Row[] = [];
  me: Row = {};
  node: string | null = null;
  tree!: Tree;

  private d: Deps;

  constructor(d: Deps) {
    this.d = d;
  }

  static async of(d: Deps, actor: string): Promise<Asker> {
    const sc = new Asker(d);
    const got = await d.agents.actorsReach(actor || null);
    sc.g = String(got.gatherer);
    sc.agents = (got.agents ?? []) as Row[];
    const me = sc.agents.find((a) => a.channel === got.you);
    if (!me) throw new Error("StopIteration");
    sc.me = me;
    if (got.coordinator) sc.node = nodeOf({ session_id: got.you, gatherer: sc.g }, d.over.overs());
    sc.tree = await d.coordinators.tree();
    return sc;
  }

  /** The list's tree now. */
  read(): Snapshot {
    return this.d.filing.read();
  }

  // ---- folders, as the asker names them: from its root down

  /** The folder the asker names folders from (module doc): a folder's coordinator agent's, its folder; anyone else's,
   * the list's top (null). FolderError for a folder no longer there. */
  root(): string | null {
    const f = kind(this.node) === "folder" ? this.tree.folderOf(this.node) : null;
    if (f === null) return null;
    if (this.read().nodes.get(f)?.kind !== "folder") throw new FolderError("your folder is no longer there");
    return f;
  }

  /** The folder at the path `where` from the root (TOP: the root itself) -> its node, null for the top; FolderError for
   * none. */
  find(where: string): string | null {
    return this.d.filing.find(String(where || ""), this.root());
  }

  /** `find`, the folders of the path not there made. */
  findOrMake(where: string): string | null {
    return this.d.filing.findOrMake(String(where || ""), this.root());
  }

  /** The deepest folder of the path `where` from the root that is there now (the root for none): what a folder still
   * to be made there would start in. */
  reached(where: string): string | null {
    const s = this.read();
    let at = this.root();
    if (isTop(where)) return at;
    for (const part of pathNames(where)) {
      const hit = lookUp(s, part, at);
      if (hit === undefined || hit === null) break;
      at = hit;
    }
    return at;
  }

  /** The folder a change names by its path (`folder rename|move|split|delete`): never the root, which no change
   * names -- a folder's coordinator agent's own folder is the user's to change. */
  changed(where: string): string {
    const root = this.root();
    const node = this.find(where);
    if (node === null) throw new FolderError("which folder? Give its path, as `lighthouse actors folders` lists it");
    if (node === root) throw new FolderError("that is your own folder: only the user changes it");
    return node;
  }

  /** Where the asker itself is: a folder's coordinator agent, its folder; anyone else -- an actor, a coordinator agent
   * over a group or over everything -- the folder it is filed in (null: the top), so what it starts goes beside it. */
  ownPlace(): string | null {
    if (kind(this.node) === "folder") return this.root();
    const s = this.read();
    return filedIn(s, itemOf(s, this.me));
  }

  /** Folder `node`'s path as the asker names it: from its root down; null for the root, or the top. One not under its
   * root (a lead filed outside its folder): its path from the list's top. */
  shownPath(s: Snapshot, node: string | null): string | null {
    if (node === null) return null;
    const root = kind(this.node) === "folder" ? this.tree.folderOf(this.node) : null;
    const rel = pathOf(s, node, root);
    return (rel ?? pathOf(s, node)) || null;
  }

  // ---- groups

  /** The group `ref` names, by its name, else its title (whatever its case). FolderError for none. */
  groupNamed(ref: string): string {
    const r = String(ref || "").trim();
    const names = this.tree.groups;
    if (names.includes(r)) return r;
    const low = r.toLowerCase();
    const found = names.filter((n) => n.toLowerCase() === low || this.tree.title(n).toLowerCase() === low);
    if (found.length === 1) return found[0];
    if (found.length > 1) throw new FolderError(`${quoted(r)} names several groups: ${found.join(", ")}`);
    throw new FolderError(`no group ${quoted(r)}: \`lighthouse groups\` lists them`);
  }

  /** The group a new actor the asker starts at node `at` joins (`given`: the one it names): its own -- which the agent
   * layer holds every asker to (its `_group_for`) -- but a coordinator agent's on its own (over everything): the one
   * it names, else what starts at `at` gets (the folder's group setting, the home's start group at the top).
   * FolderError for another group named, or none to be had. */
  async startGroupFor(at: string | null, given: string | null): Promise<string> {
    const named = String(given || "").trim();
    if (this.node === null || !isAlone(this.g)) {
      if (named && named !== this.g && this.groupNamed(named) !== this.g)
        throw new FolderError(`${named} is not your group: an agent you start joins yours, ${this.g}`);
      return this.g;
    }
    let g = named ? this.groupNamed(named) : this.read().startGroup(at, "");
    if (!named && !g) g = await this.d.startGroup().catch(() => "");
    if (!g || g === ALONE || !this.tree.groups.includes(g))
      throw new FolderError(
        "which group? You are over several: give one (`--group`, or a folder whose group setting names one) -- " +
          (this.tree.groups.join(", ") || "none"),
      );
    return g;
  }

  // ---- what is shown of an actor

  /** The agent `a` as `lighthouse actors` shows it (the agent layer's view), with its group, whether it is saved (in its
   * group's marks, `saved`: read now if not given) and the path of its folder as the asker names it (`s`). */
  view(a: Row, s: Snapshot, saved?: SavedMarks): Row {
    const v: Row = {};
    for (const [k, x] of Object.entries(a)) if (k !== "started_as" && k !== "coordinator") v[k] = x;
    const g = String(a.group || this.g);
    const marks = (saved ?? this.d.marks.saved())[g] ?? {};
    const filed = filedIn(s, itemOf(s, a));
    return { saved: keptAs(a, marks) !== null, folder: this.shownPath(s, filed), ...v, group: g };
  }
}

export class ActorCalls {
  private d: Deps;
  constructor(d: Deps) {
    this.d = d;
  }

  /** The agent `ref` names for the asker, never a coordinator agent (the agent layer's `actors_find`). */
  private find(actor: string, ref: string): Promise<Row> {
    return this.d.agents.actorsFind(ref, true, actor || null);
  }

  /** The item to file the actor `a` as: the one it is filed as, else its channel. */
  private item(a: Row): string {
    return itemOf(this.d.filing.read(), a) || String(a.channel);
  }

  /** The actor `ref` saved for later -- put in `folder` too if one is named (made if new), at the asker's root's top
   * if `unfiled`, else left where it is. */
  async save(sc: Asker, actor: string, ref: string, folder: string | null = null, unfiled = false): Promise<Row> {
    const a = await this.find(actor, ref);
    const g = String(a.group || sc.g);
    const target = folder ? sc.findOrMake(folder) : unfiled ? sc.root() : undefined;
    this.d.marks.choose(g, keptAs(a, this.d.marks.saved()[g] ?? {}) || String(a.channel), true);
    if (target !== undefined) this.d.filing.file([this.item(a)], target);
    return { actor: sc.view(a, this.d.filing.read()) };
  }

  async unsave(sc: Asker, actor: string, ref: string): Promise<Row> {
    const a = await this.find(actor, ref);
    const g = String(a.group || sc.g);
    this.d.marks.choose(g, keptAs(a, this.d.marks.saved()[g] ?? {}) || String(a.channel), false);
    return { actor: sc.view(a, this.d.filing.read()) };
  }

  /** The actors `refs`, of any groups, put in the folder at the path `folder` (made if new), or at the root's top
   * (none, or TOP) -> {actors, folder (its path; null: the top)}. `group`: each then put in that group too (groups.ts's
   * `move`, from each one's own; its task with it), staying where it is filed -> {..., group}. */
  async move(
    sc: Asker,
    actor: string,
    refs: string[],
    folder: string | null,
    group: string | null = null,
  ): Promise<Row> {
    if (!refs.length) throw new FolderError("which agents? Name one or more");
    const byChannel = new Map<string, Row>();
    for (const ref of refs) {
      const a = await this.find(actor, ref);
      byChannel.set(String(a.channel), a);
    }
    const found = [...byChannel.values()];
    const to = group ? sc.groupNamed(group) : null; // (checked before anything is changed)
    const target = sc.findOrMake(folder || "");
    this.d.filing.file(
      found.map((a) => this.item(a)),
      target,
    );
    const moved = new Set<string>();
    if (to !== null) {
      const from = new Map<string, string[]>();
      for (const a of found) {
        const g = String(a.group || sc.g);
        if (g !== to) from.set(g, [...(from.get(g) ?? []), String(a.channel)]);
      }
      for (const [g, channels] of [...from.entries()].sort(([x], [y]) => (x < y ? -1 : x > y ? 1 : 0))) {
        const got = await this.d.groups.move(g, to, channels);
        for (const c of (got.actors ?? []) as unknown[]) moved.add(String(c));
      }
    }
    const s = this.d.filing.read();
    const saved = this.d.marks.saved();
    return {
      actors: found.map((a) => sc.view(moved.has(String(a.channel)) ? { ...a, group: to } : a, s, saved)),
      folder: sc.shownPath(s, target),
      ...(to !== null ? { group: to } : {}),
    };
  }

  /** The actor `ref` taken out of every group (groups.ts's `alone`): it works on its own, sharing context with no one,
   * and no one with it, staying where it is filed -> {actor, group}. */
  async alone(sc: Asker, actor: string, ref: string): Promise<Row> {
    const a = await this.find(actor, ref);
    const g = String(a.group || sc.g);
    const made = await this.d.groups.alone(g, String(a.channel));
    return { actor: sc.view({ ...a, group: made.group ?? g }, this.d.filing.read()), group: made.group };
  }

  /** The folders under the asker's root as a tree (ls.ts's `folders`). */
  folders(sc: Asker): Row {
    return folders(this.d, sc);
  }

  /** A folder, by its path from the asker's root, made (`new`: the folders of its path not there made too), renamed
   * (`rename`: `to` its new name), put in another (`move`: `to` the other's path; none, or TOP: the root's top),
   * given a group of its own (`split`) or deleted (`delete`) -> [what was done, and -- `split`, and `move` with
   * `group` -- the group setting to give it then, everything in it put there (tree.set_group's `move`, outside this
   * change)]. */
  async folder(
    sc: Asker,
    doing: string,
    name: string,
    to = "",
    group: string | null = null,
  ): Promise<[Row, { node: string; group: string } | null]> {
    if (!["new", "rename", "move", "split", "delete"].includes(doing))
      throw new FolderError("`lighthouse actors folder` new, rename, move, split or delete?");
    if (isTop(name)) throw new FolderError("which folder? Give its path, as `lighthouse actors folders` lists it");
    const shownName = pathNames(name).join("/");
    const { filing, groups } = this.d;
    const done: Row = { done: doing, name: shownName };
    if (doing === "new") {
      sc.findOrMake(name);
      return [done, null];
    }
    const node = sc.changed(name);
    if (doing === "rename") {
      filing.folders.rename(node, to);
      done.to = folderName(to);
      return [done, null];
    }
    if (doing === "delete") {
      filing.folders.delete(node);
      return [done, null];
    }
    if (doing === "split") {
      const made = await groups.make(filing.read().nodes.get(node)?.name ?? shownName);
      const g = String(made.group);
      return [
        { ...done, group: g },
        { node, group: g },
      ];
    }
    const into = group ? sc.groupNamed(group) : null; // (checked before anything is changed)
    const dest = sc.find(to || "");
    filing.folders.move(node, dest);
    done.to = sc.shownPath(filing.read(), dest);
    return into === null
      ? [done, null]
      : [
          { ...done, group: into },
          { node, group: into },
        ];
  }

  /** Where a new actor the agent `actor` starts goes (module doc; the agent layer's `actors_new` asks it, as the
   * application's `place`): {group, folder: the number of the folder at the path `folder` (made if new), else of the
   * asker's own place; null: the top}. FolderError for a group the asker may not name. */
  async placeNew(actor: string, folder: string | null, group: string | null): Promise<Row> {
    const sc = await Asker.of(this.d, actor);
    // (the list waiting to be made plain folders: started all the same, its group as where the asker is, filed nowhere)
    if (this.d.filing.paused()) return { group: await sc.startGroupFor(sc.ownPlace(), group), folder: null };
    const path = String(folder || "").trim();
    if (!path) {
      const at = sc.ownPlace();
      return { group: await sc.startGroupFor(at, group), folder: numberOf(at) };
    }
    const g = await sc.startGroupFor(sc.reached(path), group); // (before any folder is made)
    return this.d.whole.run(() => ({ group: g, folder: numberOf(sc.findOrMake(path)) }));
  }

  /** The new actor `channel` the agent `actor` started filed in the folder `target` (`placeNew`'s), the coordinator
   * agents' scopes following, every open page told -> {saved, folder: its path as the asker names it}. */
  async fileNew(actor: string, group: string, target: number, channel: string): Promise<Row> {
    await this.d.whole.run(async () => {
      this.d.filing.file([channel], folderNode(target));
      await this.d.coordinators.follow();
    });
    this.d.ring();
    const sc = await Asker.of(this.d, actor);
    const s = this.d.filing.read();
    return {
      saved: keptAs({ channel }, this.d.marks.saved()[group] ?? {}) !== null,
      folder: sc.shownPath(s, filedIn(s, channel)),
    };
  }

  /** Where a subagent the agent `actor` starts goes (module doc; leads.ts): {group, folder (its number; null: the
   * top), lead?: {folder: its path} -- the asker made the lead of that folder now}. A coordinator agent's as any actor
   * it starts (`placeNew`); any other asker, the lead of a folder of its own first (leads.ts's `make`), which a lead
   * whose folder the reader deleted is again -- then as that folder's coordinator agent. The lead's folder held till
   * the subagent is filed (`fileSubagent`). FolderError: an actor on its own (it shares its work with no one, so it
   * leads no folder), or a group the asker may not name. */
  async placeSubagent(actor: string, folder: string | null, group: string | null): Promise<Row> {
    return this.d.whole.run(async () => {
      const sc = await Asker.of(this.d, actor);
      // (the list waiting to be made plain folders: started all the same, filed nowhere, no folder led)
      if (this.d.filing.paused()) return { group: await sc.startGroupFor(sc.ownPlace(), group), folder: null };
      const me = String(sc.me.channel);
      let lead: Row | null = null;
      const gone = kind(sc.node) === "folder" && sc.tree.path(sc.node) === null && this.d.leads.isLead(me);
      if (sc.node === null || gone) {
        if (isAlone(sc.g))
          throw new FolderError(
            "you are an agent on its own, in no group: a subagent shares its starter's group -- ask the user " +
              "to put you in one, or start an agent without --subagent",
          );
        const filedAs = [me, ...(sc.me.started_as ? [String(sc.me.started_as)] : [])];
        const made = await this.d.leads.make(me, sc.g, filedAs, sc.me.name);
        sc.node = `folder:${made.folder}`; // (as a coordinator agent over it now: its paths from its folder down)
        sc.tree = await this.d.coordinators.tree();
        lead = { folder: made.path };
      }
      const path = String(folder || "").trim();
      const g = await sc.startGroupFor(path ? sc.reached(path) : sc.ownPlace(), group);
      const fid = numberOf(path ? sc.findOrMake(path) : sc.ownPlace());
      const held = this.d.leads.folderOf(me);
      if (held !== null) this.d.leads.hold(held);
      return { group: g, folder: fid, ...(lead ? { lead } : {}) };
    });
  }

  /** The subagent `channel` the agent `actor` started filed in the folder `target` (`placeSubagent`'s; null: the top,
   * nothing filed) and kept as the asker's subagent where the asker leads a folder; the asker's folder held no longer
   * -> {saved, folder: its path as the asker names it}. */
  async fileSubagent(actor: string, group: string, target: number | null, channel: string): Promise<Row> {
    try {
      this.d.leads.started(actor, channel);
      if (target !== null) return await this.fileNew(actor, group, target, channel);
      return { saved: keptAs({ channel }, this.d.marks.saved()[group] ?? {}) !== null, folder: null };
    } finally {
      const held = this.d.leads.folderOf(actor);
      if (held !== null) this.d.leads.unhold(held);
    }
  }

  /** The answer to one `lighthouse actors <op>` of the list's folders' (module doc), the platform's own. The rest are the
   * agent layer's: `lighthouse actors` asks the agent service itself. */
  async answer(actor: string, op: string, body: Row): Promise<Row> {
    const text = (k: string) => textOf(body[k]);
    const given = (k: string) => text(k) || null;
    if (op === "folders") return this.folders(await Asker.of(this.d, actor));
    if (OWN.includes(op)) {
      let then: { node: string; group: string } | null = null;
      const got = await this.d.whole.run(async () => {
        const sc = await Asker.of(this.d, actor);
        let out: Row;
        if (op === "save") out = await this.save(sc, actor, text("ref"), given("folder"), truthy(body.unfiled));
        else if (op === "unsave") out = await this.unsave(sc, actor, text("ref"));
        else if (op === "folder")
          [out, then] = await this.folder(sc, text("do"), text("name"), text("to"), given("group"));
        else if (op === "move") {
          const refs = body.refs;
          out = await this.move(sc, actor, Array.isArray(refs) ? refs.map(asText) : [], text("folder"), given("group"));
        } else out = await this.alone(sc, actor, text("ref"));
        await this.d.coordinators.follow();
        return out;
      });
      this.d.ring(); // (the change over: what a page reads then is whole)
      if (then !== null) {
        const { node, group } = then as { node: string; group: string };
        const set = await this.d.tree.setGroup({ node, group, move: true }); // (its own change: scopes, pages rung)
        got.moved = set.moved ?? [];
      }
      return op === "folder" ? { ...this.folders(await Asker.of(this.d, actor)), ...got } : got;
    }
    throw new FolderError(
      `no \`lighthouse actors ${op}\` here: the platform answers its list's folders' (${OWN.join(", ")}); ` +
        "the rest the agent service does",
    );
  }

  /** platform_ls (the gateway's tool), `lighthouse ls`: one place of the list (ls.ts). */
  treeText(actor: string, at = ""): Promise<string> {
    return treeText(this.d, actor, at);
  }
}
