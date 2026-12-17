// THE RAIL'S VIEW-MODEL, its shape (rail-model.ts builds it): what nav#rail draws -- its nodes (folders, their saved and
// closed lines, the rail drilled in) and its tiles (actors, tasks, apps), each with what it says -- one tree from the
// list's top, as the list's (step 35) -- and what it is built from besides the list's view (RailView).
import type { TreeFolder } from "@lighthouse/ui/home/list";
import type { Tally } from "./tree";
import type { Actor, Gatherer, Status, Task } from "./types";

/** Where the rail is drilled in: a folder. */
export interface RailAt {
  f: number;
}
/** What the rail reads besides the list's view: what its foot shows, the busy folders folded, where it is drilled in,
 * and whether items are dragged (every folder shown, to drop them in). */
export interface RailView {
  show: { folders: boolean; saved: boolean; closed: boolean };
  /** the busy folders the reader folded in the rail, by folderKey */
  busyFolded: ReadonlySet<string>;
  at: RailAt | null;
  dragging: boolean;
}
/** What a box of the rail shows: its folders busy, those kept in view (busy, or one in a pane), whether only those are
 * shown, whether its saved and closed lines are. */
export interface BoxView {
  busy: ReadonlySet<number>;
  kept: ReadonlySet<number>;
  only: boolean;
  saved: boolean;
  closed: boolean;
}

export interface RActor {
  kind: "actor";
  key: string;
  /** its data-card: its gatherer and channel */
  card: string;
  g: Gatherer;
  a: Actor;
  status: Status;
  current: boolean;
  open: boolean;
  picked: boolean;
  /** its check on its face: two or more selected */
  checked: boolean;
  /** what it says under its face: its name, else what it was last asked, else that it has had none */
  name: { text: string; cls: "" | "unnamed" | "none" };
  saved: boolean;
  close: "close" | "discard" | null;
  coordinator: boolean;
}
export interface RTask {
  kind: "task";
  key: string;
  card: string;
  /** a coordinator agent's task (it shares one with apps alone): never dragged */
  coordinator: boolean;
  g: Gatherer;
  t: Task;
  name: string;
  status: Status;
  /** its lead's face */
  face: Actor | null;
  /** how many actors it holds */
  n: number;
  /** its state's dot shown: it has a lead */
  dot: boolean;
  current: boolean;
  open: boolean;
  what: string;
  first: string | null;
  items: string[];
  members: number;
  saved: boolean;
  closable: boolean;
}
export type RTile = RActor | RTask;
/** A folder: open, its name over what is in it (`kids`); folded, its name and counts. */
export interface RFolder {
  kind: "folder";
  key: string;
  card: string;
  /** the group its "+" starts in to begin with (none: no group) */
  g: Gatherer | null;
  f: TreeFolder;
  open: boolean;
  closed: boolean;
  /** busy: folded or opened in the rail alone */
  busy: boolean;
  tally: Tally;
  kids: RNode[];
}
export interface RFold {
  kind: "fold";
  key: string;
  name: "Saved" | "Closed";
  foldKey: string;
  shown: boolean;
  says: string;
  title: string;
}
/** Under an open closed line's tiles, its Show more: the next CLOSED_PAGE of its actors (`more`: how many it leaves out). */
export interface RMore {
  kind: "more";
  key: string;
  foldKey: string;
  more: number;
}
export interface RNone {
  kind: "none";
  key: string;
  text: string;
}
/** The rail drilled into a folder: Up and Root, the path to where it is, its name, then what is in it. */
export interface RHere {
  kind: "here";
  key: string;
  g: Gatherer | null;
  f: TreeFolder;
  /** Up's title, and where it goes: the folder it is in; from the top folder, the list's top (null) */
  up: string;
  upAt: RailAt | null;
  steps: { name: string; at: RailAt }[];
  name: string;
  open: boolean;
  busy: boolean;
  counts: Tally | null;
  kids: RNode[];
}
export type RNode = RTile | RFolder | RFold | RMore | RNone | RHere;

export interface RailModel {
  tasks: RTask[];
  nodes: RNode[];
  /** its foot: none with nothing in the list */
  foot: boolean;
  /** the busy folders folded by the reader that are busy no more: forgotten */
  forget: string[];
  show: RailView["show"];
}
