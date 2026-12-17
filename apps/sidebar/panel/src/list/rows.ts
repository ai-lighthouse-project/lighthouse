// THE LIST'S VIEW-MODEL, its shape (model.ts builds it): what aside#agents draws -- its nodes (folders, folds) and its
// rows (actors, tasks, apps), each with what its row says -- one tree from the list's top, whatever group each row is
// in (step 35's untie) -- and what it is built from besides the home: the reader's choices, and what is shown
// (ListView).
import type { TreeFolder } from "@lighthouse/ui/home/list";
import type { Actor, AppItem, Gatherer, Status, Task } from "./types";
import type { Totals } from "./groups";
import type { Tally } from "./tree";
import type { Peer } from "./peer";
/** The group a coordinator agent's row is listed under (its row's data-group). */
export const CREW_GROUP = "Coordinator agent";
/** The folds of a box, each open or not by the box's key (foldKey): kept in this browser. */
export type FoldName = "Closed" | "Saved";
/** How many of its closed actors a box's closed line lists, open: its newest so many, and so many more for each press
 * of its Show more. A line of hundreds drawn whole made every draw of the list -- each press on it, each change of the
 * home -- take a quarter of a second, on the thread the page and every panel share. */
export const CLOSED_PAGE = 20;
/** A closed line's actors as it lists them open (`list`, the latest active first): its first CLOSED_PAGE, and as many
 * more for each of Show more's presses (`pages`), then any further down open in a pane (`inPane`), so one in view stays
 * listed -> [those listed, how many it leaves out]. */
export function closedListed<T>(list: readonly T[], pages: number, inPane: (m: T) => boolean): [T[], number] {
  const n = CLOSED_PAGE * (1 + Math.max(0, pages));
  if (list.length <= n) return [[...list], 0];
  const rest = list.slice(n),
    kept = rest.filter(inPane);
  return [[...list.slice(0, n), ...kept], rest.length - kept.length];
}
/** A box's key, for its folds: the list's top's "top", a folder's "f<id>". */
export const boxKey = (id: number | null): string => (id === null ? "top" : `f${id}`);
/** A folder's key, for whether it is open: its id. */
export const folderKey = (id: number): string => String(id);

/** Where a task is open in the screen tabs: its tab's number, and whether it is this one. */
export interface TabAt {
  n: number;
  here: boolean;
}
/** The reader's choices, and what is shown, as the list draws them. */
export interface ListView {
  /** each fold opened, by its box's key */
  foldOpen: Readonly<Record<FoldName, ReadonlySet<string>>>;
  /** each closed line's Show more pressed, so many times since it was opened, by its box's key (closedListed) */
  closedPages: ReadonlyMap<string, number>;
  /** the folders opened, by folderKey */
  foldersOpen: ReadonlySet<string>;
  /** the actors selected (Shift+click), of one gatherer */
  picks: { g: string | null; cs: ReadonlySet<string> };
  /** an actor's or an item's name being typed */
  renaming: { g: string; c: string | null } | null;
  /** a folder's name being typed (id null: a new one, in `parent`; null, the top) */
  folderEdit: { id: number | null; parent: number | null } | null;
  /** a folder's × asking first, in the list ("list") or a card */
  folderClosing: { id: number; from: string } | null;
  /** the form for a new actor, open under the line of the folder it starts in (null: the list's top) */
  adding: { folder: number | null } | null;
  /** the actors open in panes, this page's own first */
  open: readonly (readonly [string, string])[];
  /** the actor in focus */
  focused: readonly [string, string] | null;
  /** this page's own pane's actor */
  selected: readonly [string, string] | null;
  /** this page's own pane out of sight */
  away: boolean;
  /** the app whose panel is selected (its instance's id) */
  appSelected: string | null;
  /** the task of apps only shown */
  appsOnly: string | null;
  /** the task of what is selected */
  selectedTask: string | null;
  /** the apps whose panels are shown (not held out of sight), by instance */
  appPanels: ReadonlySet<string>;
  /** where a task is open in the screen tabs */
  tab(k: string | null): TabAt | null;
  /** (DESIGN.md 44.8) the Apps part folded to its line */
  agentsFolded: boolean;
  /** (44.8) the apps whose windows are listed under their line, by its openKey */
}

export interface ActorRow {
  kind: "actor";
  /** its row's data-key: its gatherer's name and its channel */
  key: string;
  g: Gatherer;
  a: Actor;
  /** the group it is listed under (its row's data-group) */
  group: string;
  status: Status;
  /** the one in focus */
  current: boolean;
  /** open in a pane, not in focus */
  open: boolean;
  /** selected (Shift+click): tinted; `checked`, its check on its face, two or more selected */
  picked: boolean;
  checked: boolean;
  /** its name being typed, in its row */
  naming: boolean;
  coordinator: boolean;
  /** its name ("": none) */
  named: string;
  /** what it was last asked, as said (a message from another actor in a line); null: nothing yet */
  asked: string | null;
  /** its top line: its name, else what it was asked, else that it has nothing; its class */
  label: { text: string; cls: "" | "unnamed" | "none" };
  saved: boolean;
  /** what its × does */
  close: "close" | "discard" | null;
  /** its task's key (its own, in none) */
  task: string;
  tab: TabAt | null;
  /** (DESIGN.md 44.4, 44.8) an app's own agent: it goes with its app, so no bookmark (one saved before keeps its own) */
  ofApp: boolean;
  /** (step 34c) the Lighthouse instance its run is on, where it is not this one (a client's name) */
  onInstance?: string;
  /** (step 43, I3) another Lighthouse instance of this server that runs it, and whether that is down (peer.ts) */
  peer?: Peer;
}
export interface TaskRow {
  kind: "task";
  key: string;
  g: Gatherer;
  t: Task;
  group: string;
  status: Status;
  name: string;
  current: boolean;
  open: boolean;
  /** How many actors it holds, in words. */
  what: string;
  /** Its lead, where a drag can start. */
  first: string | null;
  naming: boolean;
  members: Actor[];
  apps: AppItem[];
  /** its items: its actors' channels, then its apps' items -- what dragging it takes */
  items: string[];
  /** its actors' faces (three at most: each its status, and the actor as said) and how many more */
  faces: { a: Actor; status: Status; said: string }[];
  more: number;
  /** every actor in it saved (it has any) */
  saved: boolean;
  /** one of its actors can be closed */
  closable: boolean;
  /** a coordinator agent's task (it shares one with apps alone): its mark, and never dragged */
  coordinator: boolean;
  /** its key, as the page keys a task */
  task: string;
  tab: TabAt | null;
}
export type Row = ActorRow | TaskRow;

export interface FolderNode {
  kind: "folder";
  key: string;
  /** the group what starts in it goes into by default (its "+"'s; on its own, or none there, the one it runs under);
   * none: no group at all */
  g: Gatherer | null;
  f: TreeFolder;
  open: boolean;
  /** closed (shownClosed): greyed, in its parent's closed line */
  closed: boolean;
  tally: Tally;
  /** how many actors it holds */
  held: number;
  /** its name being typed */
  editing: boolean;
  /** its × asking first, under its line */
  asking: boolean;
  /** a coordinator agent over it (none: its menu offers to start one) */
  crew: boolean;
  /** open: what is in it; folded, null */
  kids: Node[] | null;
  /** open, holding nothing: what it says */
  empty: string | null;
  /** folded: its coordinator agent if open in a pane, the tasks in it open or shown (theirs beside), its actors open
   * in a pane */
  peek: Row[];
  /** the form for a new actor open under its line */
  adding: boolean;
}
export interface FoldNode {
  kind: "fold";
  key: string;
  name: FoldName;
  /** the key it is kept open by (its box's) */
  foldKey: string;
  shown: boolean;
  /** "▸ 2 closed": its words, after its mark */
  says: string;
  title: string;
  /** what it shows: open, all in it -- a closed line, its newest (closedListed); folded, those open in a pane */
  kids: Node[];
  /** open, how many of its actors it leaves out: its Show more lists the next CLOSED_PAGE of them */
  more: number;
}
/** A new folder's name typed. */
export interface FolderNewNode {
  kind: "folder-new";
  key: string;
}
export type Node = Row | FolderNode | FoldNode | FolderNewNode;

/** A hidden folder, in the list's line of them: shown again from there. */
export interface HiddenRow {
  f: TreeFolder;
  title: string;
}
/** The group the Apps part's rows are listed under (their data-group). */
export const TASKS_GROUP = "Tasks";

export interface ListModel {
  tasks: TaskRow[];
  home: string;
  merged: boolean;
  /** what the list says with nothing to list */
  empty: string | null;
  /** (step 35) what the list says while it waits to be made plain folders (the home's `list_update`): updating; past
   * the start's minute, why it can't be yet, where the log says so, and that moving and filing wait meanwhile */
  wait: string | null;
  /** Its Apps part, over the agents. */
  agentsFolded: boolean;
  /** the list's top: its folders, its rows, its folds -- every group's (step 35) -- agents only (44.8) */
  top: Node[];
  /** the form for a new actor open at the list's top */
  adding: boolean;
  hidden: HiddenRow[];
  /** the groups (their apps read for the list), and their actors counted (the top bar's) */
  visible: Gatherer[];
  totals: Totals;
}
