// What the list in React (AgentList.tsx) calls of the page around it (list-host.ts's LIST_HOST): what a press, a key or a
// drag on a row does, the words the page says things in, and the parts of a row the page still builds -- its start
// buttons' menus, a harness's mark, the form for a new actor -- which the list puts in its own elements as they are.
import type { MouseEvent, KeyboardEvent, DragEvent } from "react";
import type { BadgeShown, Offered } from "../frame/contributions";
import type { AgentPicked, AgentPicks } from "./card-wire";
import type { TreeFolder } from "@lighthouse/ui/home/list";
import type { DockApp } from "./app-pins";
import type { TaskRow } from "./rows";
import type { Actor, AppItem, AppManifest, Folder, Gatherer } from "./types";

/** An event of the list's (React's) or the page's own: what the page's handlers read of it. */
export type AnyEvent = MouseEvent | KeyboardEvent | Event;
export type AnyDrag = DragEvent | globalThis.DragEvent;

/** The button starting a coordinator agent over a node that has none, on its row or in its menu (crewButton). One the
 * node has is no button: its row is at the node's top, listed whenever the node is open. */
export interface CrewInfo {
  busy: boolean;
  disabled: boolean;
  title: string;
  label: string;
}

/** An item of a menu of the page's: its mark (else an icon of ICONS), what it is, a note under it; a separator; set in
 * by `depth`. `run`, given the button the menu hangs from: what choosing it does -- a box or a drop-down of its own
 * opened from that button, for some; a new agent's line (`picks`: its harness and machine drop-downs), given what they
 * said. */
export interface MenuItem {
  sep?: boolean;
  mark?: Node | null;
  icon?: string;
  text: string;
  note?: string | null;
  depth?: number;
  /** a small line under the item before it: the same, another way */
  small?: boolean;
  picks?: AgentPicks;
  /** small buttons at the item's right end (an open instance's: rename, minimize, close), each its own press */
  acts?: MenuAct[];
  run: (button: HTMLElement, picked?: AgentPicked) => void;
}
/** A small button at a menu item's right end: its icon, what it says, what it does. */
export interface MenuAct {
  icon: string;
  label: string;
  run: (button: HTMLElement) => void;
}
/** A menu of the page's: its heading (a second line under it, muted: `sub`) and its items. */
export interface MenuInfo {
  head: string;
  title?: string | null;
  sub?: string | null;
  items: MenuItem[];
}
/** A folder's "+", or the list head's: its menu, and its button -- its key (data-pop: what it opens a second step from), what
 * it says, starting (busy), something starting anywhere (off). No items: none can start there (`title` says why). */
export type StartSection = "Apps" | "Agents";

export interface StartMenu extends MenuInfo {
  key: string;
  busy: boolean;
  off: boolean;
  label: string;
}

/** The list's own buttons, as its shape is now: folded to the rail or not, over the whole page, hidden; in a pane's
 * frame (no list to hide). */
export interface ListButtonsInfo {
  mode: "list" | "folded";
  hidden: boolean;
  pane: boolean;
}
/** What every view of the list -- the list, the rail, the monitor, a card -- draws as the page draws it. */
export interface PageParts {
  /** a snapshot of the page: no server, nothing to press */
  snapshot: boolean;
  /** where the pointer hovers, a row's card says who it is: no title */
  hovers(): boolean;
  /** "⌘" on a Mac, else "Ctrl" */
  besideKey: string;
  harnessName(h: string | null | undefined): string;
  ago(t: number | null | undefined): string;
  /** where an actor's face is: its avatar in its frame (a coordinator agent's in a hexagon: @lighthouse/ui's stage/model.ts
   * `avatarSrc`), or a snapshot's own copy; null, none */
  avatarSrc(a: Actor | null | undefined): string | null;
  /** a harness's mark, for an actor with no avatar */
  harnessLogo(h: string | null | undefined): Node;
  /** an app's face, and its mark */
  appFace(o: AppItem): Node;
  appMark(o: AppItem): Node;
  /** an icon: a stroke ICONS names; a bookmark (filled: saved); the coordinator agent hidden; a ×; a check */
  icon(name: string, size: number): Node;
  saveIcon(on: boolean): Node;
  hideIcon(): Node;
  closeIcon(): Node;
}

export interface ListHost extends PageParts {
  // -- words
  /** who named an actor, and how it went ("" for none) */
  nameNote(g: Gatherer, a: Actor): string;
  /** what runs in the background, by its kind */
  taskKind(kind: string | null | undefined): string;

  // -- the list's head (Head.tsx): a new folder at the top, what starts at the top, the list's buttons
  newFolder(): void;
  /** its "+", as a folder's (startMenu): its menu (none: no such "+" here) */
  aloneMenu(section: StartSection): StartMenu | null;
  /** that "+" pressed: any drop-down or box of the page's open, closed */
  aloneOpening(): void;
  listButtons(): ListButtonsInfo;
  setListMode(mode: ListButtonsInfo["mode"]): void;
  setListHidden(on: boolean): void;
  /** a stroke icon's path (ICONS) */
  iconPath(name: string): string;

  // -- the page's own drawing, put in the list's elements as it builds it, afresh at each draw
  /** the form for a new actor, under a folder's line or the list's head; what it shows, in a word (made again when that
   * changes) */
  newForm(): Node;
  formAt(): string;

  // -- a folder's buttons (Menus.tsx): "+" (in `g` to begin with) and "⋯", and its own
  startMenu(g: Gatherer, f: Folder | null): StartMenu;
  /** "+" pressed: what it starts is filed there; any drop-down of the page's open, closed */
  startOpening(f: Folder | null): void;
  closePops(): void;
  folderMore(f: Folder, crew: boolean): MenuInfo;
  deleteFolder(id: number): void;
  reopenFolder(id: number): void;
  /** a folder's ×: closed, or asked first */
  pressClose(f: TreeFolder): void;

  // -- a button starting a coordinator agent
  crew(g: Gatherer | null, node: string): CrewInfo | null;
  openCoordinator(g: Gatherer | null, node: string): void;
  /** (1.4) What apps offer in an actor's menu ("⋯": the contribution point actor.row), for it as it is now (`status`,
   * the list's word for what it does), and the badges they set on it. */
  contributed(g: Gatherer, a: Actor, status: string): Offered[];
  /** (1.4) What apps offer in a task's menu ("⋯": the contribution point task), for it as it is now. */
  taskContributed(g: Gatherer, r: TaskRow): Offered[];
  badges(g: Gatherer, a: Actor): BadgeShown[];
  contributionIcon(name: string, size: number): Element | null;

  // -- what a press does
  /** a folder opened, if it is folded (something held over it) */
  openFolder(id: number): void;
  toggleFolder(id: number): void;
  toggleFold(name: string, key: string): void;
  toggleAgents(): void;
  dockApps(): (DockApp & { card?: string; editing: boolean })[];
  dockMenu(entry: DockApp): MenuInfo;
  openDockApp(entry: DockApp, ev: MouseEvent<HTMLButtonElement>): void;
  launcherMark(app: AppManifest): Node;
  /** a closed line's Show more: its next CLOSED_PAGE actors listed (`key`: its box's) */
  foldMore(key: string): void;
  pick(gname: string, c: string, ev: AnyEvent): void;
  pickBeside(gname: string, c: string, ev: AnyEvent): void;
  togglePick(g: Gatherer, a: Actor): void;
  cardHide(ev?: AnyEvent): void;
  openTask(gname: string, id: number, ev: AnyEvent): void;
  selectApp(gname: string, o: AppItem, ev: AnyEvent): void;
  appPanelMenu(gname: string, o: AppItem, ev: AnyEvent): void;
  setSaved(gname: string, a: Actor, save: boolean): void;
  closeActor(g: Gatherer, a: Actor, how: "close" | "discard"): void;
  saveTask(gname: string, id: number, save: boolean): void;
  closeTask(gname: string, id: number): void;
  closeApp(gname: string, o: AppItem): void;
  minimize(gname: string, item: string): void;
  /** folder `id` hidden, or shown again */
  setHidden(id: number, hide: boolean): void;
  startFolderEdit(id: number | null, parent?: number | null): void;

  // -- naming, in a box in its row
  startRename(g: Gatherer, a: Actor): void;
  startItemRename(g: Gatherer, k: string): void;
  /** the box an actor, a task or an app is named in, and the folder's: what is typed, and how it ends */
  renaming(): { value: string; placeholder: string; label: string } | null;
  nameRef(el: HTMLInputElement | null): void;
  nameTyped(value: string): void;
  nameBlur(): void;
  endRename(keep: boolean): void;
  folderEditing(): { value: string; label: string } | null;
  folderRef(el: HTMLInputElement | null): void;
  folderTyped(value: string): void;
  folderBlur(): void;
  endFolderEdit(keep: boolean): void;

  // -- a folder's × asking first
  closeAsk(f: TreeFolder): { said: string; where: string };
  closeFolderGo(f: TreeFolder): void;
  closeAskCancel(): void;
  askFocus(which: string): void;

  // -- dragging rows, and dropping on them: into a folder (`id`; null, the list's top) or into an item's task
  dragActor(ev: AnyDrag, g: Gatherer, a: Actor): void;
  dragItems(ev: AnyDrag, g: Gatherer, items: string[]): void;
  dragFolder(ev: AnyDrag, f: TreeFolder): void;
  dragEnd(): void;
  dropEnter(ev: AnyDrag, id: number | null, open: () => void): void;
  dropOver(ev: AnyDrag, id: number | null): void;
  dropLeave(ev: AnyDrag): void;
  drop(ev: AnyDrag, id: number | null): void;
}
