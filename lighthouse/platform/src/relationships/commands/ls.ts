// platform_ls (application_layer/server/folders/actors.py's `tree_text`): what is in one place of the list, as text an
// agent reads -- the gateway's tool (step 15.8), `lighthouse ls` -- and `lighthouse actors folders`. (DESIGN.md step 44) A
// task -- now only the record of an app and its own agents -- is shown as that: the app, with its agents. Since S2 of step 35's
// untie the list is one tree, whatever the groups of what is in it: each is walked from the asker's root (a folder's
// coordinator agent's folder; anyone else's, the list's top), with what the asker reaches of every group.
import { folderHref } from "@lighthouse/protocol";
import { dumps } from "../../shared/http_answers.ts";
import { quoted } from "../../shared/text.ts";
import { sortedBy } from "../../shared/order.ts";
import { FolderError } from "../errors.ts";
import { type AppInstance, Asker, CLOSED, type Deps, itemOf, keptAs } from "./actors.ts";
import { filedIn, pathOf, trimSlashes } from "../tree/filing.ts";
import { folderOrder } from "../tree/list_tree.ts";
import { APP_ITEM, kindOf, numberOf, type Snapshot, taskNode } from "../tree/nodes.ts";
import { kind } from "../tree/walk.ts";

type Row = Record<string, unknown>;

/** A value as JSON, as platform_ls shows it. */
function json(value: unknown): string {
  return typeof value === "string" ? JSON.stringify(value) : dumps(value);
}

/** The folders in node `at` (null: the list's top), in the list's order (nodes.ts's `folderOrder`). */
function foldersIn(s: Snapshot, at: string | null) {
  return s
    .inside(at)
    .filter((n) => n.kind === "folder")
    .sort(folderOrder);
}

/** The items the asker reaches: its agents (by their channels, and those they were started under) and the app windows
 * of their groups ("app:<id>"). */
function reachedItems(d: Deps, sc: Asker): Set<string> {
  const out = new Set<string>();
  const groups = new Set<string>([sc.g]);
  for (const a of sc.agents) {
    for (const k of [a.channel, a.started_as]) if (k) out.add(String(k));
    groups.add(String(a.group || sc.g));
  }
  for (const g of groups) if (!g.startsWith("self:")) for (const i of d.appInstances(g)) out.add(APP_ITEM + i.id);
  return out;
}

/** The folders the asker is shown (null: every one): over everything, or over a folder (from it down), all; anyone
 * else, those holding something it reaches (`reached`), at any depth, and those holding nothing at all (no one's) --
 * not other groups' folders. */
function shownFolders(s: Snapshot, sc: Asker, reached: Set<string>): Set<string> | null {
  if (kind(sc.node) === "all" || kind(sc.node) === "folder") return null;
  const out = new Set<string>();
  const held = new Set<string>();
  const up = (from: string | null, into: Set<string>) => {
    const seen = new Set<string>();
    for (let at = from; at !== null && !seen.has(at); at = s.nodes.get(at)?.parent ?? null) {
      seen.add(at);
      if (s.nodes.get(at)?.kind === "folder") into.add(at);
    }
  };
  for (const i of s.items.values()) {
    const at = filedIn(s, i.item);
    up(at, held);
    if (reached.has(i.item)) up(at, out);
  }
  for (const n of s.nodes.values()) if (n.kind === "folder" && !held.has(n.id)) out.add(n.id);
  return out;
}

/** Two rows as active as each other, in a fixed order: by when each was made, then its harness, name and folder (the
 * agent layer's own order, where they are equal still). */
function tie(a: Row, b: Row): number {
  for (const k of ["created_at", "harness", "name", "cwd"]) {
    const x = String(a[k] ?? "");
    const y = String(b[k] ?? "");
    if (x !== y) return x < y ? -1 : 1;
  }
  return 0;
}

/** Rows `rows` the latest first (`last`), in a fixed order where equal (`tie`). */
function latestFirst(rows: Row[]): Row[] {
  return rows
    .map((a, i) => ({ a, i }))
    .sort((p, q) => -Number(p.a.last || 0) - -Number(q.a.last || 0) || tie(p.a, q.a) || p.i - q.i)
    .map((x) => x.a);
}

/** The folders under the asker's root as one tree: {gatherer, node?, folders: [{name, path, link, actors, closed,
 * folders, shut}], actors, closed} -- at each level the folders in it (by name) the asker is shown (`shownFolders`), the actors
 * in it the asker reaches that are open or saved (the latest first, each saying its group), and how many such are
 * closed; `shut`, whether the folder was closed; `link`, the link to it (ag://platform/folder/<its path from the list's
 * top>), for the asker to point the user to it. `node`, a folder's coordinator agent's: its folder's path from the
 * list's top; anyone else's root is the list's top. */
export function folders(d: Deps, sc: Asker): Row {
  const s = d.filing.read();
  const root = sc.root();
  const shown = shownFolders(s, sc, reachedItems(d, sc));
  const top: Row = { folders: [], actors: [], closed: 0 };
  const rows = new Map<string, Row>();
  const walk = (at: string | null, into: Row): void => {
    for (const f of foldersIn(s, at)) {
      if (shown && !shown.has(f.id)) continue;
      const whole = pathOf(s, f.id);
      const row: Row = {
        name: f.name,
        path: sc.shownPath(s, f.id),
        ...(whole ? { link: folderHref(whole) } : {}),
        actors: [],
        closed: 0,
        folders: [],
        shut: !!f.closed,
      };
      rows.set(f.id, row);
      (into.folders as Row[]).push(row);
      walk(f.id, row);
    }
  };
  walk(root, top);
  const saved = d.marks.saved();
  for (const a of latestFirst(sc.agents)) {
    if (a.coordinator) continue;
    const at = filedIn(s, itemOf(s, a));
    const row = at === root ? top : at === null ? undefined : rows.get(at);
    if (!row) continue;
    const v = sc.view(a, s, saved);
    if (a.status === CLOSED && !v.saved) row.closed = (row.closed as number) + 1;
    else (row.actors as Row[]).push(v);
  }
  return {
    ...top,
    gatherer: sc.g,
    ...(root !== null ? { node: sc.tree.label(sc.node) } : {}),
  };
}

function nameOf(a: Row | undefined): string | null {
  const n = (a ?? {}).name;
  return (n && typeof n === "object" ? ((n as Row).text as string) : (n as string)) || null;
}

/** platform_ls (the gateway's tool), `lighthouse ls`: what is in one place of the list, as text an agent reads -- a
 * folder's folders, its apps with their own agents, and the actors and app instances in it with none; an app's own
 * agents. Each folder and each instance of an app with a panel says its link (ag://platform/folder/<its path from the
 * list's top>, ag://<app>?instance=<id>), for the asker to point the user to it. `where`: a folder's path from the asker's root, `app:<id>` (`task:<n>`, the older way, read too), `/` (the
 * root: a folder's coordinator agent's
 * folder; anyone else's, the list's top), or "" (the asker's own place: a folder's coordinator agent's folder, an
 * actor's folder). Only what `lighthouse actors` reaches (the agent layer's `reach`), of every group; app instances of
 * the groups seen. Read only. FolderError for a place not there. */
export async function treeText(d: Deps, actor: string, at = ""): Promise<string> {
  const sc = await Asker.of(d, actor);
  const s = d.filing.read();
  const root = sc.root();
  const where = (at || "").trim();
  const every = sc.agents.filter((a) => !a.coordinator);
  const byItem = new Map<string, Row>();
  for (const a of every) for (const c of [a.channel, a.started_as]) if (c) byItem.set(String(c), a);
  const groupOf = (a: Row): string => String(a.group || sc.g);
  const seen = [...new Set([sc.g, ...every.map(groupOf)])].filter((g) => !g.startsWith("self:"));
  const insts = new Map<string, AppInstance>();
  for (const g of seen) for (const i of d.appInstances(g)) insts.set(APP_ITEM + i.id, i);
  const several = new Set(every.map(groupOf)).size > 1;
  const saved = d.marks.saved();
  const mine = new Set([sc.me.channel, sc.me.started_as].filter((c) => c).map(String));
  const taskOf = (item: string): string | null => {
    const r = s.items.get(item);
    return r && kindOf(r.node) === "task" ? r.node : null;
  };
  const myTask = [...mine].map(taskOf).find((t) => t !== null) ?? null;
  const reachable = (x: string): boolean => byItem.has(x) || insts.has(x);
  const folderOf = (item: string): string | null => {
    const a = byItem.get(item);
    return filedIn(s, (a ? itemOf(s, a) : null) || item);
  };
  const taskItems = (task: string): string[] => s.itemsIn(task).filter(reachable);
  const taskName = (task: string): string => {
    const name = s.nodes.get(task)?.name ?? "";
    if (name) return name;
    const lead = taskItems(task).find((x) => byItem.has(x));
    const app = taskItems(task).find((x) => insts.has(x));
    return lead ? (nameOf(byItem.get(lead)) ?? "") : app ? (insts.get(app) as AppInstance).shown : "";
  };
  const shown = (node: string | null): string =>
    node === null ? "" : (pathOf(s, node, root) ?? pathOf(s, node) ?? "");
  const actorLine = (a: Row): string => {
    const v = sc.view(a, s, saved);
    const bits = [v.status || "?", v.harness || "?", v.cwd || "?"].map(String);
    if (several) bits.push(`group ${String(v.group)}`);
    if (v.asked) bits.push(`asked: ${json(v.asked)}`);
    const name = v.name ? ` ${json(v.name)}` : "";
    return `agent ${String(v.id)}${name}${v.you ? " (you)" : ""} -- ${bits.join(" · ")}`;
  };
  const paneOf = (i: AppInstance): string => {
    const link = d.paneLink?.(i);
    return link ? ` · link ${link}` : "";
  };
  const appLine = (i: AppInstance): string =>
    `app ${i.shown}${i.directory ? " in " + i.directory : ""} -- used by ${i.used_by}${paneOf(i)}`;

  /** an app with its own agents (a task's record): its first app's item, else its first item */
  const lead = (task: string): string => {
    const items = taskItems(task);
    return items.find((x) => insts.has(x)) ?? items[0];
  };
  const withAgents = (task: string): string => {
    const app = insts.get(lead(task));
    const n = taskItems(task).filter((y) => byItem.has(y)).length;
    return (
      (app ? `${APP_ITEM}${app.id} ${app.shown}` : json(taskName(task))) +
      ` -- an app and its agent${n === 1 ? "" : "s"}` +
      (app ? paneOf(app) : "")
    );
  };
  const rest = trimSlashes(where);
  if (rest.startsWith(APP_ITEM) || rest.startsWith("task:")) {
    const asTask = rest.startsWith("task:");
    if (asTask && !/^\s*[+-]?\d+\s*$/.test(rest.slice(5))) throw new FolderError(`${where}: app:<its id>`);
    const task = asTask ? taskNode(Number(rest.slice(5).trim())) : taskOf(rest);
    const items = task && s.nodes.get(task)?.kind === "task" ? taskItems(task) : [];
    if (!task || !items.length) throw new FolderError(`${where}: no app with agents of yours there`);
    const out = [
      `${withAgents(task)} (group ${s.nodes.get(task)?.grp ?? "?"}, in /${shown(folderOf(items[0]))})` +
        (task === myTask ? " -- you are one of its agents" : ""),
    ];
    for (const x of items) if (byItem.has(x)) out.push("  " + actorLine(byItem.get(x) as Row));
    for (const x of items) if (insts.has(x)) out.push("  " + appLine(insts.get(x) as AppInstance));
    return out.join("\n");
  }

  const here = where === "" ? sc.ownPlace() : sc.find(rest);
  const out = [`/${shown(here)}` + (root !== null ? ` (from your folder ${quoted(sc.tree.label(sc.node))})` : "")];
  const shownHere = shownFolders(s, sc, reachedItems(d, sc));
  for (const f of foldersIn(s, here)) {
    if (shownHere && !shownHere.has(f.id)) continue;
    const inside = [...byItem.keys(), ...insts.keys()].filter((x) => folderOf(x) === f.id).length;
    const whole = pathOf(s, f.id);
    out.push(
      `  ${f.name}/ -- folder` +
        (f.closed ? " · closed" : "") +
        (inside ? ` · ${inside} item(s) directly in it` : "") +
        (whole ? ` · link ${folderHref(whole)}` : ""),
    );
  }
  const tasksHere = [...s.nodes.values()].filter(
    (n) => n.kind === "task" && (n.parent ?? null) === here && taskItems(n.id).length,
  );
  for (const t of sortedBy(tasksHere, (n) => [numberOf(n.id) ?? 0]))
    out.push(
      `  ${withAgents(t.id)}` +
        (several || t.grp !== sc.g ? ` · group ${t.grp ?? "?"}` : "") +
        (t.id === myTask ? " · you are one of its agents" : ""),
    );
  const listed = new Set<string>();
  let closed = 0;
  for (const a of latestFirst(every)) {
    const c = String(a.channel);
    if (listed.has(c) || [a.channel, a.started_as].some((y) => y && taskOf(String(y)) !== null)) continue;
    listed.add(c);
    if (folderOf(c) !== here) continue;
    if (a.status === CLOSED && keptAs(a, saved[groupOf(a)] ?? {}) === null && !mine.has(c)) {
      closed += 1;
      continue;
    }
    out.push("  " + actorLine(a));
  }
  for (const [item, i] of insts) if (taskOf(item) === null && folderOf(item) === here) out.push("  " + appLine(i));
  if (closed) out.push(`  (${closed} closed actor(s) not listed)`);
  if (out.length === 1) out.push("  (nothing here)");
  out.push(
    "A folder: platform_ls <its path>. An app and its agents: platform_ls app:<id>. " +
      (root !== null ? "Your folder: platform_ls /." : "The top: platform_ls /."),
  );
  return out.join("\n");
}
