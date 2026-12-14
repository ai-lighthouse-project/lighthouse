// What the screen tabs (tabs.ts) ask of the page that holds them: the tasks the work area shows, how to show others in
// their place, their names and looks, the work area's arrangement, and what a tab's close and a drag do.
import type { Node } from "../../core/model/tree";
import type { Tab } from "../../core/model/layout";
import type { CellLook } from "./tab-map";
import type { State } from "./tab-look";

export interface TabsHooks {
  /** The tasks the work area shows, in order. */
  shown: () => string[];
  /** The task in focus. */
  focus: () => string | null;
  /** Show these tasks (`focus` first, the others beside it), as they were left, in place of the tasks shown: their panes
   * opened, not waiting on what each loads to show. */
  enter: (tasks: string[], focus: string | null) => Promise<void>;
  /** A task's key as it is now (a lone item since put in a task: the task's), null if it is gone: a tab keeps keys,
   * and a key changes as its items join or leave a task. */
  canon?: (task: string) => string | null;
  /** The tab shown emptied: every task's panels closed (a new tab, "+"). */
  clear?: () => Promise<void>;
  /** These tasks, shown, about to be left: each kept as it is now (its actors, apps, views), to be opened so again. */
  remember?: (tasks: string[]) => void;
  name: (task: string) => string;
  /** What a panel's box shows in a tab's map: an actor's hue and face, an app's mark (tab-map.ts). */
  look?: (task: string, item: string) => CellLook | null;
  /** A task's lead's item (an actor's channel, its app's): its box in a tab's map when none is kept of it. */
  lead?: (task: string) => string;
  /** The states of a task's items (its actors', its apps'), its lead's first: each its mark (MARKS', or "": idle,
   * closed) and its word (as the list says it). */
  status?: (task: string) => State[];
  /** The tasks' arrangement in the work area (work.ts's): read, set, and held as it is while a tab is being shown. */
  screen: () => Node | null;
  setScreen: (screen: Node | null) => void;
  hold: (on: boolean) => void;
  /** What tab `was` shows ended -- its sessions, its apps -- whether the tab can go now: at once, what does not close put
   * back later (close-back.ts); a window's last tab, once all has closed. */
  closeItems?: (tasks: string[], shown: boolean, was: Tab) => Promise<boolean>;
  /** A tab shown, made, closed: the work area placed again (and the list marked again). */
  changed: () => void;
  /** A tab's name picked up to be dragged (its id), or let go (null): dropped on the work area, its tasks open there. */
  dragged?: (id: string | null) => void;
  /** The task of the tab shown being dragged (by its card head, or its only panel's) that can go to another tab, if one
   * is: the tab showing other tasks too. */
  carried?: () => string | null;
  /** That task let go on the bar: on another tab's name (`to`, its id), into that tab; anywhere else on it (null), into a
   * new tab at its end. */
  carry?: (task: string, to: string | null) => void;
}
