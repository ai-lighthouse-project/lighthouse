// WHAT THE PAGE SHOWS, as the system tier's layout.watch tells an app of Lighthouse's own (the Sidebar's marks of what is
// open, Notifications' "in front of the reader"): the screen's tabs, each with the tasks laid out in it and the one
// shown `here`; the actors' panes and the apps' panels in sight, the one in focus; and whether the page is in sight and
// in focus, and (29.3) whether it leaves what wants the reader to another window of the desktop app's (`quiet`: another
// in front, or none and this not the main window). And what the Sidebar's rows say besides: this page's own pane's actor (`own`) and whether it is out of
// sight (`away`), the task of what is selected (`task`), a task of apps only shown (`apps_only`), the actors whose
// turn a pane's Chat saw opened before ag stored it (`opened`), and the folders a change of groups made elsewhere said
// to show open (`open_folders`: layout.follow's `open`). Read from the layout's store (core/store/layout.ts) and the panes as
// they are; followed by the store's changes, what the page tells of its panes (shownChanged) and the page's own focus
// and sight, told once a go, and only where what it says changed.
import { key, parse as parseKey } from "../../core/model/keys";
import { state } from "../../core/page/state";
import { quietHere } from "../../core/page/window";
import { frames } from "../../core/page/frames";
import { openedKeys } from "./chat-frames";
import * as M from "../../core/model/layout";
import { appsOnlyKey, focusedActor, isAway, openActors, selectedTask } from "./open";
import * as store from "../../core/store/layout";
import { snap } from "./common";

/** An item of the home as the page keys it: its group, and the actor's channel, "app:<id>" or a task's "t<n>". */
export interface Item {
  group: string;
  item: string;
}
export interface Shown {
  tabs: { id: string; title: string; here: boolean; items: Item[] }[];
  shown: (Item & { focus: boolean })[];
  front: boolean;
  quiet: boolean;
  own: Item | null;
  away: boolean;
  task: Item | null;
  apps_only: Item | null;
  opened: Item[];
  open_folders: OpenFolders | null;
}
/** The folders of `group` to show open in the list, with those they are in, and the group itself -- the last change of
 * groups followed that said so (layout.follow's `open`), `n` counting them: each shown open once, as it comes. */
export interface OpenFolders {
  group: string;
  folders: number[];
  n: number;
}
let openFolders: OpenFolders | null = null;
/** A change of groups followed (items.ts's follow): its folders of `group` to show open, told whoever follows. */
export function foldersToOpen(group: string, folders: number[]): void {
  openFolders = { group, folders: [...folders], n: (openFolders?.n ?? 0) + 1 };
  shownChanged();
}

const itemOf = (k: string): Item => {
  const { group, id } = parseKey(k);
  return { group, item: id };
};

/** What the page shows now. */
export function shown(): Shown {
  const l = store.now();
  // (a snapshot keeps no layout of tasks: the actor it shows is the one in focus)
  const actor = focusedActor() ? key(...(focusedActor() as [string, string])) : null;
  const focused = snap() ? actor : (l.focus ?? actor);
  const inSight: (Item & { focus: boolean })[] = [];
  const seen = new Set<string>();
  const add = (k: string) => {
    if (seen.has(k)) return;
    seen.add(k);
    inSight.push({ ...itemOf(k), focus: k === focused });
  };
  for (const [g, c] of openActors()) add(key(g, c));
  for (const p of frames.apps) if (!p.node.hidden) add(key(p.instance.gatherer || p.g, `app:${p.instance.id}`));
  return {
    tabs: l.tabs.map((t: M.Tab) => ({
      id: t.id,
      title: t.name || "",
      here: t.id === l.current,
      items: t.tasks.map(itemOf),
    })),
    shown: inSight,
    front: document.visibilityState === "visible" && document.hasFocus(),
    quiet: quietHere(),
    own: state.selected ? { group: state.selected[0], item: state.selected[1] } : null,
    away: isAway(),
    task: maybe(selectedTask()),
    apps_only: maybe(appsOnlyKey()),
    opened: openedKeys().map(itemOf),
    open_folders: openFolders,
  };
}
const maybe = (k: string | null): Item | null => (k ? itemOf(k) : null);

/** What the page shows told again to whoever follows it (as it may have changed: the list drawn, a pane's Chat saw a
 * turn open), each told only where what it says changed. */
const told = new Set<() => void>();
export function shownChanged(): void {
  for (const fn of [...told]) fn();
}

/** fn() each time what the page shows may have changed: the layout changed, the page came in sight or into focus, or
 * left -> what stops it. */
export function onShown(fn: () => void): () => void {
  const stop = store.followLayout(fn);
  told.add(fn);
  const events = ["focus", "blur"] as const;
  // (the focus gone from the page into one of its frames: the page has it still -- in front -- which it says only once
  // the focus has got there, a moment after its blur)
  const settled = () => setTimeout(fn, 0);
  for (const e of events) window.addEventListener(e, fn);
  window.addEventListener("blur", settled);
  document.addEventListener("visibilitychange", fn);
  return () => {
    stop();
    told.delete(fn);
    for (const e of events) window.removeEventListener(e, fn);
    window.removeEventListener("blur", settled);
    document.removeEventListener("visibilitychange", fn);
  };
}
