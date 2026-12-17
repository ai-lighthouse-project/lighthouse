// FOLDERS (the list's tree, list.ts's `tree`), kept by the server so every platform on this home shows the same: the
// list as one tree from its top (step 35's untie) -- what each box lists, and in which order, is tree.ts's and model.ts's.
// A folder is folded till opened (kept in this browser); folded, its actors open in a pane stay in view under it.
// Folders only organise the list: who shares whose context is each actor's group, whatever folder it is in -- a folder's
// own group setting only what its "+" starts in (set in Manage groups, apps/groups). A folder CLOSED (its ×, closeFolder) is listed in its
// parent's closed line, with its actors (shownClosed); deleted (its bin), what was in it moves up a level; HIDDEN, it is
// out of the list, in its line of hidden folders (list.ts's setHidden).
import { plural } from "@lighthouse/ui/format";
import { listViews, nodeOf, withTree, type ListTree, type TreeFolder } from "@lighthouse/ui/home/list";
import * as prefs from "../page/prefs";
import { as, given, sys } from "./calls";
import * as FE from "./folder-edits";
import { L, S, snap } from "./link";
import { CTX, renderAgents } from "./list";
import { folderKey } from "./model";
import { homeSince, homesTaken, takeTree } from "./seen";
import { savedAs } from "./status";
import * as LT from "./tree";
import type { Member } from "./tree";
import type { Actor, Gatherer } from "./types";
import type { PageHome } from "./link";

export const FOLDER_CHARS = FE.FOLDER_CHARS;
export const byName = LT.byName;
export const treeOf = (): ListTree => LT.treeOf(CTX);
export const folderById = (id: number | null | undefined): TreeFolder | null => LT.folderById(CTX, id);
export const parentOf = (f: TreeFolder): number | null => LT.parentOf(CTX, f);
export const kidFolders = (id: number | null): TreeFolder[] => LT.kidFolders(CTX, id);
export const filedAs = (a: Actor): string | null => LT.filedAs(CTX, a);
export const folderOf = (a: Actor): number | null => LT.folderOf(CTX, a);
export const within = (id: number | null, inside: number | null): boolean => LT.within(CTX, id, inside);
export const actorsWithin = (id: number | null): Member<Gatherer>[] => LT.actorsWithin(CTX, id);
export const shownClosed = (f: TreeFolder | null): boolean => LT.shownClosed(CTX, f);
// Each folder open or not (by its id), kept in this browser; a folder made, or one an actor is put in, opened
export const FOLDERS_OPEN_KEY = "ag-platform-folders-open";
export const foldersOpen = new Set((prefs.list(FOLDERS_OPEN_KEY) as string[] | null) || []);
export const isOpenFolder = (id: number): boolean => foldersOpen.has(folderKey(id));
export function showFolder(id: number | null, open: boolean): void {
  if (id === null) return;
  const k = folderKey(id);
  if (open) foldersOpen.add(k);
  else foldersOpen.delete(k);
  prefs.keep(FOLDERS_OPEN_KEY, [...foldersOpen]);
}
export function toggleFolder(id: number): void {
  showFolder(id, !isOpenFolder(id));
  renderAgents();
}
// A name for a new folder in `parent` none beside it has: `base`, else `base 2`, ...
export const freeName = (parent: number | null, base: string): string => FE.freeName(kidFolders(parent), base);
/** A folder change's answer: the list's tree as kept (`nodes`, `items`, when it was read), and what it made, closed or
 * left open. */
export interface FolderAnswer {
  nodes?: PageHome["nodes"];
  items?: PageHome["items"];
  now?: number;
  made?: number;
  saved?: Record<string, Record<string, string>>;
  left?: { why: string }[];
}
// A folder change as the server makes it (`body`: what folderPost's callers say -- {do, ...}): the system tier's tree.*,
// each naming the tree's nodes ("folder:<n>"; "all", the list's top). Its `made` the folder's number, as the list keeps
// folders. Items filed are of one group (`group`, theirs: as tree.move names them).
async function folderCall(body: Record<string, unknown>): Promise<unknown> {
  const T = sys().tree;
  const num = (v: unknown) => (v === null || v === undefined || v === "" ? null : Number(v));
  const id = `folder:${Number(body.id)}`;
  switch (body.do) {
    case "new": {
      const got = as<Record<string, unknown>>(
        await T.make(String(body.name ?? ""), given({ parent: nodeOf(num(body.parent)) })),
      );
      return { ...got, made: typeof got.made === "string" ? Number(got.made.split(":")[1]) : got.made };
    }
    case "rename":
      return T.rename(id, String(body.to ?? ""));
    case "move":
      return T.move(nodeOf(num(body.parent)), { nodes: [id] });
    case "delete":
      return T.remove(id);
    case "file":
      return T.move(nodeOf(num(body.folder)), {
        items: (body.items as unknown[]).map(String),
        ...(body.group ? { group: String(body.group) } : {}),
      });
    case "task":
      return T.move(nodeOf(num(body.folder)), { nodes: [`task:${Number(body.id)}`] });
    case "close":
      return T.close(id);
    case "reopen":
      return T.reopen(id);
  }
  throw new Error(`no folder change ${String(body.do)}`);
}
// The page's own copy changed as the server will change it (`change(the tree)`), so the list shows it at once; the
// server's answer, or the next home, has the last word (whichever is newer: seen.ts's takeHome). -> the answer, or null.
export async function folderPost(
  body: Record<string, unknown>,
  change: ((tree: ListTree) => void) | null = null,
): Promise<FolderAnswer | null> {
  const home = S().home!;
  const before = { nodes: home.nodes, items: home.items };
  if (change) Object.assign(home, withTree(home, change)); // the list's tree, as it will be
  renderAgents();
  if (snap()) return null; // a snapshot has no server: this page only
  const asked = homesTaken;
  try {
    const got = as<FolderAnswer>(await folderCall(body));
    if (!homeSince(asked)) takeTree(got);
    return got;
  } catch (err) {
    if (!homeSince(asked)) Object.assign(S().home!, before);
    L.data.setLive(`Not done: ${(err as Error).message}`);
    return null;
  } finally {
    L.data.redrawList();
  }
}
export const openUp = FE.openUp;
// Items of group `gname` put in folder `id` (null: the list's top) -- actors by the channels they are filed as (or will
// be), apps by their item: it opened
export function fileItems(gname: string, items: string[], id: number | null): Promise<FolderAnswer | null> | null {
  const g = S().home!.gatherers.find((x) => x.name === gname);
  if (!g) return null;
  const channels = items
    .map((c) => (c.startsWith("app:") ? c : ((a) => (a ? filedAs(a) || a.channel : null))(LT_actorOf(g, c))))
    .filter((c): c is string => !!c);
  if (!channels.length) return null;
  showFolder(id, true);
  return folderPost({ do: "file", items: channels, group: gname, folder: id }, (tree) => {
    FE.fileInto(tree, channels, id);
    FE.openUp(tree, id);
  });
}
const LT_actorOf = (g: Gatherer, c: string): Actor | null => g.agents.find((x) => x.channel === c) || null;
// Actors of group `gname` put in folder `id` (null: the list's top)
export const fileActors = (gname: string, actors: Actor[], id: number | null): Promise<FolderAnswer | null> | null =>
  fileItems(
    gname,
    actors.map((a) => a.channel),
    id,
  );
// A folder made in `parent` (null: the list's top), opened -- drawn once the server has made it (its id is the server's)
// -> the answer ({made: its id}), or null
export async function makeFolder(name: string, parent: number | null): Promise<FolderAnswer | null> {
  showFolder(parent, true);
  const got = await folderPost({ do: "new", name, parent });
  if (got && got.made !== undefined) {
    showFolder(got.made, true);
    renderAgents();
  }
  return got;
}
const renameFolder = (id: number, to: string) =>
  folderPost({ do: "rename", id, to }, (tree) => FE.renameIn(tree, id, to));
export function moveFolder(id: number, parent: number | null): Promise<FolderAnswer | null> {
  showFolder(parent, true);
  return folderPost({ do: "move", id, parent }, (tree) => FE.moveIn(tree, id, parent));
}
// A folder deleted: what was in it -- its items, its folders -- moved up into the one it was in
export const deleteFolder = (id: number): Promise<FolderAnswer | null> =>
  folderPost({ do: "delete", id }, (tree) => FE.deleteFrom(tree, id));
// Where the next actor started from the list goes: the folder whose "+" was pressed last, or the list's top (null) -- set
// by each start button as it is pressed (startMenu's; cardStartPress in the rail's cards; the list head's "+"). Once
// started, the actor is filed there (fileStarted), as the server answers with its id -- whatever group it is in.
export let startIn: { folder: number | null } = { folder: null };
export const aimStart = (id: number | null): void => {
  startIn = { folder: id };
};
/** What was started (`ids`: an actor, an app window; an app and its own agent together, their task whole -- filed
 * alone, an item leaves its task) filed where its "+" was. */
export async function fileStarted(gname: string, ...ids: string[]): Promise<void> {
  const fid = startIn.folder;
  if (fid === null || !ids.length || ids.some((id) => !id) || !folderById(fid)) return;
  showFolder(fid, true);
  await folderPost({ do: "file", items: ids, group: gname, folder: fid }, (tree) => {
    for (const id of ids) tree.filed[id] = fid;
    FE.openUp(tree, fid);
  });
}

/** What was started as `at` of group `gname` filed where its "+" was with every item of its task -- an app's own agent
 * with its app and its executor -- read from the home as it is now: filed alone, an item leaves its task. */
export async function fileStartedTask(gname: string, at: string): Promise<void> {
  const fid = startIn.folder;
  if (fid === null || !folderById(fid)) return;
  await L.data.loadHome();
  // its task moved as one node (by the tree's own keys: the actor just started may not be among its group's agents yet)
  const t = listViews(S().home!).tasks.tasked[at];
  if (t === undefined) return fileStarted(gname, at);
  showFolder(fid, true);
  await folderPost({ do: "task", id: t, folder: fid });
}

// CLOSING a folder (its ×, on its line or its card): at once, if all in it is closed already and none saved; else first
// the question under it (`folderClosing`: {id, from: "list" | "card"}) -- what closing it would close, end, take off --
// with "Close folder" and Cancel (Esc). Its buttons keep their focus through the list's redraws (askRefocus).
export let folderClosing: { id: number; from: "list" | "card"; focus: string } | null = null;
export const setFolderClosing = (v: typeof folderClosing): void => {
  folderClosing = v;
};
// The question let go of where it was asked (`from`): its card hidden (card.ts's cardHide).
export const dropFolderClosing = (from: "list" | "card"): void => {
  if (folderClosing && folderClosing.from === from) folderClosing = null;
};
export function pressClose(f: TreeFolder, from: "list" | "card", redraw: () => void): void {
  const w = FE.closeWhat(CTX, f.id);
  if (!w.open && !w.marks) {
    void closeFolder(f);
    return;
  }
  folderClosing = { id: f.id, from, focus: "cancel" };
  redraw();
  askRefocus(true);
}
// what the question says: what closing it does, and where it goes ({said, where}) -- drawn by Parts.tsx's AskClose,
// under the folder's line or in its card
export function closeAskSays(f: TreeFolder): { said: string; where: string } {
  const up = parentOf(f),
    where = up === null ? "the list's top" : folderById(up)!.name;
  return { where, said: FE.closeSays(FE.closeWhat(CTX, f.id)) };
}
// the question's button that had the focus, given it again once drawn anew (`now`: the question just asked -- Cancel)
export function askRefocus(now = false): void {
  if (!folderClosing) return;
  const lost = !document.activeElement || document.activeElement === document.body;
  if (!now && !lost) return;
  const b = document.querySelector<HTMLElement>(`.f-ask [data-ask="${folderClosing.focus}"]`);
  if (b) b.focus({ preventScroll: true });
}
// Closed (folders.py's `close`, by the server): every actor in it closed, its bookmark off, then it and the folders in it
// marked closed -- shown so at once, the server's answer (and the next home) having the last word. Those it could not
// close said (`left`).
export async function closeFolder(f: TreeFolder): Promise<void> {
  const home = S().home!;
  folderClosing = null;
  const tree = treeOf(),
    ids = new Set(tree.folders.filter((x) => within(x.id, f.id)).map((x) => x.id));
  const was = { saved: home.saved };
  const saved = Object.fromEntries(Object.entries(home.saved || {}).map(([g, kept]) => [g, { ...kept }]));
  for (const { g, a } of FE.actorsToClose(CTX, f.id)) {
    const k = savedAs(CTX, g.name, a);
    if (k && saved[g.name]) delete saved[g.name][k];
  }
  for (const [c, at] of Object.entries(tree.filed))
    if (ids.has(at)) for (const kept of Object.values(saved)) delete kept[c];
  home.saved = saved;
  const asked = homesTaken,
    at = new Date().toISOString();
  const got = await folderPost({ do: "close", id: f.id }, (t) => FE.closeIn(t, ids, at));
  if (!got) {
    if (!snap() && !homeSince(asked)) {
      Object.assign(S().home!, was); // (folderPost took its folders back)
      L.data.redrawList();
    }
    return;
  }
  if (got.saved && !homeSince(asked)) {
    S().home!.saved = got.saved;
    L.data.redrawList();
  }
  const left = got.left || [];
  if (left.length)
    L.data.setLive(
      `${f.name} closed, but ${plural(left.length, "agent")} in it ${left.length === 1 ? "stays" : "stay"} open: ${left[0].why}`,
    );
}
// Reopened: it and the folders in it with the open ones again, its actors as they are
export function reopenFolder(id: number): Promise<FolderAnswer | null> {
  const ids = new Set(
    treeOf()
      .folders.filter((x) => within(x.id, id))
      .map((x) => x.id),
  );
  showFolder(id, true);
  return folderPost({ do: "reopen", id }, (t) => FE.closeIn(t, ids, null));
}

// Naming a folder, new (`state.folderEdit.id` null, made in its `parent`) or not: a box in its line (the list's,
// Parts.tsx's FolderBox: `folderInput`, opened for `folderFor`); Enter or leaving it keeps what is typed, Esc or nothing
// typed leaves it. A name another folder beside it has (whatever its case), or one with "/", is refused, and said why.
let folderInput: HTMLInputElement | null = null,
  folderFor: unknown = null;
export const folderBox = {
  get input() {
    return folderInput;
  },
  ref(n: HTMLInputElement | null) {
    folderInput = n;
    folderFor = n ? S().folderEdit : null;
  },
  /** the box left with the folder it was opened for still named there */
  ownsEdit: () => !!S().folderEdit && S().folderEdit === folderFor,
  /** gone with its line (folded away): the naming dropped */
  dropIfGone() {
    if (S().folderEdit && !(folderInput && folderInput.isConnected)) {
      S().folderEdit = null;
      folderInput = null;
    }
  },
};
export function startFolderEdit(id: number | null = null, parent: number | null = null): void {
  const state = S();
  const f = id === null ? null : folderById(id);
  state.folderEdit = { id, parent: f ? parentOf(f) : parent, value: f ? f.name : "" };
  folderInput = null;
  showFolder(state.folderEdit.parent, true);
  renderAgents();
  if (folderInput) {
    (folderInput as HTMLInputElement).focus();
    (folderInput as HTMLInputElement).select();
  }
}
export function endFolderEdit(keep: boolean): void {
  const state = S(),
    f = state.folderEdit;
  if (!f) return;
  state.folderEdit = null;
  folderInput = null;
  if (!keep || !nameFolder(f.id, f.parent, f.value)) renderAgents();
}
// The folder `id` named `text` (`id` null: one made in `parent`), as typed in the list's box or a card's: none typed,
// or the name it has, is nothing done; a name another folder beside it has (whatever its case), or one with "/", is
// refused, and said why. -> whether something was done.
export function nameFolder(id: number | null, parent: number | null, value: string): boolean {
  const text = FE.tidyName(value, FOLDER_CHARS);
  const was = id === null ? null : folderById(id);
  if (!text || (was && text === was.name)) return false;
  const others = kidFolders(parent)
    .filter((x) => x.id !== id)
    .map((x) => x.name);
  const refused = FE.nameRefused(text, others);
  if (refused) {
    L.data.setLive(refused);
    return false;
  }
  if (was) void renameFolder(id!, text);
  else void makeFolder(text, parent);
  return true;
}
