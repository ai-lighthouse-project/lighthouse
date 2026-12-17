// The folders the reader keeps actors and app windows in (application_layer/server/folders/in_groups.py's, since S2 of
// step 35's untie one tree for the whole home): the platform's own, kept in its database (nodes.ts), so every
// platform on this home shows the same ones. Folders only organise the list: what an actor shares of others' context
// is its group's, whatever folder it is in -- and whom a coordinator agent coordinates is its scope, which the
// platform sets after the folders (coordinators.ts). A folder is named by its node ("folder:<n>"), or by its PATH, its
// names from a root down joined by "/" (`Harnesses/Codex`), as `lighthouse actors` names one.
//
// An item -- an actor, by the channel it was filed as (its own, or the id the platform started it under), or an app
// window, "app:<instance id>" -- is filed in one folder, or in a task there, or at the list's top (no row).
//
// A folder CLOSED (`close`): every actor in it, at any depth, whatever its group -- and the coordinator agent over it
// or a folder in it -- closed as the list's x closes one (AgentAPI's `stop`; one that never started, `discard`ed), its
// bookmark taken off -- then it, and every folder in it, marked closed. Reopened (`mark(node, false)`), it and the
// folders in it are open again, its actors as they are. Putting something in a closed folder, or making one there,
// reopens it and the closed folders it is in.
import type { AgentCalls } from "../../interfaces/services.ts";
import type { Marks } from "../../interfaces/relationships.ts";
import { quoted, textOf } from "../../shared/text.ts";
import { agentError, FolderError } from "../errors.ts";
import { sortedBy } from "../../shared/order.ts";
import { folderNode, kindOf, numberOf, type Snapshot, type Writer } from "./nodes.ts";
import { claimPlacement } from "./placements.ts";
import type { Kept } from "./storage.ts";
import { markTouched } from "../marks/touched.ts";
import { FOLDER_CHARS, Folders, folderName, opened } from "./folders.ts";

export const TOP = ["", "/", "top"]; // what names a root itself, where a folder is asked for by path
export const APP = "app:"; // an app window, as an item
const CLOSED = "closed"; // an agent closed (AgentAPI's StatusCode)
const COORDINATOR = "coordinator";

export { FOLDER_CHARS, folderName };

type Row = Record<string, unknown>;

function folderId(given: unknown): string {
  const text = textOf(given).trim();
  return /^\d+$/.test(text) ? folderNode(Number(text)) : text;
}

/** A folder's node as a caller gives it -- "folder:<n>", or its number -- checked against `s`; FolderError for none. */
export function folderAt(s: Snapshot, given: unknown): string {
  const node = folderId(given);
  if (s.nodes.get(node)?.kind !== "folder") throw new FolderError(`no folder ${quoted(given)}`);
  return node;
}

/** The folder item `key` is filed in -- a task's item where its task is -- as a node; null: the top. */
export function filedIn(s: Snapshot, key: string | null | undefined): string | null {
  const r = key ? s.items.get(key) : undefined;
  if (!r) return null;
  const at = kindOf(r.node) === "task" ? (s.nodes.get(r.node)?.parent ?? null) : r.node;
  return at !== null && s.nodes.get(at)?.kind === "folder" ? at : null;
}

/** Whether node `node` is `root` or under it (`root` null: the top, every node). */
export function within(s: Snapshot, node: string | null, root: string | null): boolean {
  if (root === null) return true;
  const seen = new Set<string>();
  for (let at = node; at !== null && !seen.has(at); at = s.nodes.get(at)?.parent ?? null) {
    seen.add(at);
    if (at === root) return true;
  }
  return false;
}

/** Folder `node`'s path from `root` down (`Harnesses/Codex`), `root` itself not in it; "" for `root` (or the top),
 * null for a node not under `root`. */
export function pathOf(s: Snapshot, node: string | null, root: string | null = null): string | null {
  const names: string[] = [];
  const seen = new Set<string>();
  let at = node;
  while (at !== null && at !== root && !seen.has(at)) {
    seen.add(at);
    const r = s.nodes.get(at);
    if (!r || r.kind !== "folder") return null;
    names.push(r.name);
    at = r.parent;
  }
  return at === root ? names.reverse().join("/") : null;
}

/** `text.strip("/")`. */
export function trimSlashes(text: string): string {
  return text.replace(/^\/+|\/+$/g, "");
}

export function pathNames(text: string): string[] {
  return trimSlashes(String(text || "").trim())
    .split("/")
    .map(folderName);
}

export const isTop = (where: string | null | undefined): boolean =>
  TOP.includes(
    String(where || "")
      .trim()
      .toLowerCase(),
  );

/** The folder of `s` at the path `where` from `root` down (its names, whatever their case): `root` for TOP; null:
 * none there. */
export function lookUp(s: Snapshot, where: string, root: string | null = null): string | null | undefined {
  if (isTop(where)) return root;
  let at = root;
  for (const part of pathNames(where)) {
    const hit = s.inside(at).find((n) => n.kind === "folder" && n.name.toLowerCase() === part.toLowerCase());
    if (!hit) return undefined;
    at = hit.id;
  }
  return at;
}

export class Filing {
  private kept: Kept;
  readonly folders: Folders;
  constructor(kept: Kept) {
    this.kept = kept;
    this.folders = new Folders(kept);
  }

  /** The tree now, untied, read-only. */
  read(): Snapshot {
    return this.kept.read();
  }

  /** Whether filing and folder changes wait now: the list to be made plain folders, and it can't be yet (nodes.ts's
   * `refuses`) -- an actor an agent starts is then filed nowhere, started all the same (commands/actors.ts). */
  paused(): boolean {
    return this.kept.nodes.refuses();
  }

  /** The items (by the channels they are filed as, or would be; app windows "app:<id>") put in folder `to` (null:
   * the list's top) -- an item in a task taking its task there -- and `to` open again. FolderError for no such
   * folder. */
  file(items: Iterable<unknown>, to: string | null, touched?: { group: string; actors: string[] }): void {
    const named = [...new Set([...items].map((c) => textOf(c).trim()))].filter((c) => c);
    if (!named.length) throw new FolderError("which agents?");
    this.place(named, to, touched);
  }

  /** File a new agent once, if it has never been placed or explicitly left at the top. */
  fileInitial(actor: string, to: string, group: string): boolean {
    if (!actor || actor.startsWith(APP) || kindOf(to) !== "folder")
      throw new FolderError("Initial filing takes one agent and one folder.");
    return this.place([actor], to, { group, actors: [actor] }, actor);
  }

  private place(
    named: string[],
    to: string | null,
    touched?: { group: string; actors: string[] },
    initial?: string,
  ): boolean {
    return this.kept.change(
      (w: Writer) => {
        const into = to === null || to === "all" ? null : folderId(to);
        if (initial && (w.item(initial) || !claimPlacement(w.db, initial))) return false;
        if (into !== null && w.row(into)?.kind !== "folder") throw new FolderError(`no folder ${quoted(to)}`);
        // An explicit move to the top takes precedence even if there was no item to delete.
        if (!initial) for (const item of named) if (!item.startsWith(APP)) claimPlacement(w.db, item);
        for (const item of sortedBy(named, (x) => [x])) {
          const node = w.item(item)?.node;
          if (node && kindOf(node) === "task") {
            if (into === null || w.row(node)?.parent !== into) w.moveTask(node, into);
          } else if (into === null || node !== into) w.leave(item, into);
        }
        opened(w, into);
        if (touched) {
          for (const actor of touched.actors) markTouched(w.db, touched.group, actor, w.at);
          if (into !== null) markTouched(w.db, "", into, w.at);
        }
        return true;
      },
      touched ? ["touched"] : [],
    );
  }

  /** The folder at the path `where` from `root` down: its node, `root` for TOP. FolderError for none. */
  find(where: string, root: string | null = null): string | null {
    const got = lookUp(this.read(), where, root);
    if (got === undefined) throw new FolderError(`no folder "${trimSlashes(String(where).trim())}"`);
    return got;
  }

  /** `find`, the folders of the path that are not there made: the folder's node (`root` for TOP). */
  findOrMake(where: string, root: string | null = null): string | null {
    if (isTop(where)) return root;
    let at = root;
    for (const part of pathNames(where)) {
      const hit = lookUp(this.read(), part, at);
      at = hit === undefined ? folderNode(this.folders.make(part, at)) : hit;
    }
    return at;
  }

  /** The folder `node` CLOSED (module doc): every actor in it, at any depth -- as `home` (the agent layer's,
   * AgentAPI's `home_agents`, read now) has them, whatever their group -- closed through `agents`, its bookmark taken
   * off (`saved`, the marks'); and the coordinator agents over it or a folder in it (`overs`: {agent: its node}).
   * A lead (`leads`, step 26) also closes with the folder where it is filed. Then it and every folder in it are
   * marked closed. -> the actors left open, each {channel, why}. FolderError for no such folder. */
  async close(
    node: string,
    agents: AgentCalls,
    home: Row,
    saved: Marks,
    overs: Record<string, string>,
    leads: ReadonlySet<string> = new Set(),
  ): Promise<{ channel: string; why: string }[]> {
    const s = this.read();
    const want = folderAt(s, node);
    const inside = (at: string | null) => at !== null && within(s, at, want);
    const over = new Set(
      [...s.nodes.values()].filter((n) => n.kind === "folder" && within(s, n.id, want)).map((n) => n.id),
    );
    const left: { channel: string; why: string }[] = [];
    const marks = saved.saved();
    for (const g of (home.gatherers ?? []) as Row[]) {
      const group = String(g.name);
      const keptMarks = marks[group] ?? {};
      for (const a of (g.agents ?? []) as Row[]) {
        const sess = (a.session ?? {}) as Row;
        const channel = String(a.channel);
        const keys = [channel, ...(sess.started_as ? [String(sess.started_as)] : [])];
        const coordinator = a.role === COORDINATOR;
        const coordinatesInside = coordinator && over.has(overs[channel] ?? "");
        const filedInside = (!coordinator || leads.has(channel)) && keys.some((k) => inside(filedIn(s, k)));
        if (!coordinatesInside && !filedInside) continue;
        for (const key of new Set(keys)) if (key in keptMarks) saved.choose(group, key, false); // its bookmark off
        if (a.status === CLOSED) continue;
        const sid = sess.session_id as string | undefined;
        try {
          if (sid && (sess.terminal || sess.pid || sess.kept || sess.turns)) await agents.call("stop", { agent: sid });
          else if (sid && !truthyList(a.events) && !truthyList(a.reads)) await agents.call("discard", { agent: sid });
          else left.push({ channel: String(a.channel), why: "the platform isn't running it" });
        } catch (err) {
          const e = agentError(err);
          if (!e) throw err;
          left.push({ channel: String(a.channel), why: e.message });
        }
      }
      // saved, not in the home now: off too
      for (const key of Object.keys(keptMarks)) if (inside(filedIn(s, key))) saved.choose(group, key, false);
    }
    this.folders.mark(want, true);
    return left;
  }
}

function truthyList(v: unknown): boolean {
  return Array.isArray(v) ? v.length > 0 : !!v;
}

/** A folder's number from its node; null for another. */
export const folderNumber = (node: string | null | undefined): number | null =>
  kindOf(node) === "folder" ? numberOf(node) : null;
