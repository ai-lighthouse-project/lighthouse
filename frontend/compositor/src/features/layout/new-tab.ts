// A NEW TAB (work.ts's `blank` hook): what a tab showing nothing shows -- one made by "+" on the tabs' bar or the new-tab
// key, or the last tab closed -- is the Launcher's page (apps/launcher, the screen's new_tab slot: slots.ts places its
// panel): a message box for a new actor, where it starts, the apps to open in the tab instead. The page puts the
// Launcher's frame in the tab's box -- once, never taken out: Settings' page hides it -- and tells it which tab it
// draws for and what is typed there, the tab's DRAFT (layout.new_tab, layout.set_draft: tabs.ts keeps it with the tab), the
// keyboard given it as the tab comes in sight or the new-tab key is pressed on it (`focus`), the actor the list has
// selected, whose keys these are, and this browser's START PICK. What the Launcher opens goes in this tab
// (shell-calls.ts: layout.show from the new_tab slot is the tab's page `filling` it).
// The start pick: where this browser starts things next -- the place last picked on a new tab or started in from any of
// the page's start boxes (the Launcher's, the list's "+", the rail's), and the harness last started on -- kept by the
// page, in its own storage, for all of them (an app's frame has its own origin's storage: the Launcher sets it with
// layout.set_start, and is given it in layout.new_tab's `start`, as kept: it works out from the home whether it is
// still there, @lighthouse/ui/start-rules). For the page's own starts, where things go: the place kept, else the list's top
// in the group of the actor last shown.
// KEYS for the screen tabs: the new-tab key opens a new tab (its box in focus), the close key closes the tab shown
// (tabs.ts's closeShown). In the ag app, ⌘T and ⌘W (its menu: frontend/desktop/src/menu.ts); in a browser, which keeps
// those for its own tabs, ⌃T and ⌃W -- on a Mac only, where they are no one else's. Not in a terminal: there ⌃W deletes
// a word, and ⌃T is a harness's own key. A Browser panel's page keeps the app's ⌘T and ⌘W for its own tabs, as in
// Chrome. From the Launcher's frame they come as the panel kit hands a frame's keys to the page (its `_key`).
import * as prefs from "../../core/prefs";
import { useLayout } from "../../core/store/layout";
import { snap, state } from "./common";
import { SETTINGS, settingsShown } from "./settings-page";
import { newTabNow, newTabSlot } from "./slots";
import { workPlacer } from "./work-area";

const START_PLACE_KEY = "ag-platform-start-place";
const START_HARNESS_KEY = "ag-platform-start-harness";
/** A place things start in (@lighthouse/ui/start-rules' Place, step 35): a folder of the list (null: its top), and the
 * group picked where it is not the one that folder gives. One kept before step 35 ({g, folder}, {alone}) is handed on as
 * it was kept: the Launcher reads it so. */
export type Place = { folder: number | null; group?: string };

const keptValue = (k: string): unknown => prefs.json(k);
const keepValue = (k: string, v: unknown) => {
  prefs.keep(k, v);
};
/** The start pick as kept (a place, a harness's name; null: none), whether still there or not: the Launcher's to weigh
 * against the home (layout.new_tab's `start`). */
export function startPick(): { place: Place | null; harness: string | null } {
  const p = keptValue(START_PLACE_KEY),
    h = keptValue(START_HARNESS_KEY);
  return { place: p && typeof p === "object" ? (p as Place) : null, harness: typeof h === "string" && h ? h : null };
}
/** The start pick set (layout.set_start: the Launcher's, a place picked on its page or started in, a harness started
 * on); either left out, kept as it was. */
export function setStart(pick: { place?: { folder?: number | null; group?: string }; harness?: string }): void {
  const p = pick.place;
  if (p) keepValue(START_PLACE_KEY, { folder: p.folder ?? null, ...(p.group ? { group: p.group } : {}) });
  if (pick.harness) keepValue(START_HARNESS_KEY, pick.harness);
  tell();
}

// ---------------------------------------------------------------- the new tab, as the Launcher draws it

/** The new tab the Launcher's frame draws for (layout.new_tab's item): the tab's id (null: none in sight), its draft, the
 * keyboard given it, the actor selected, whose keys, the start pick. */
export interface NewTabShown {
  tab: string | null;
  draft: string;
  focus: number;
  selected: { group: string; channel: string } | null;
  desktop: boolean;
  start: { place: Place | null; harness: string | null };
}
let box: HTMLElement | null = null, // the work area's box for a tab showing nothing, as drawNewTab was last given it
  drawnFor = "", // the tab whose new-tab page it shows ("": none, or the Apps page)
  focus = 0;

const LAUNCH_COVER_MS = 1500;
let launchCover: { actor: string; page: NewTabShown; end: () => void } | null = null;

/** Keep the Launcher's current picture in place while the new actor's Chat draws behind it. */
export function coverLaunch(tab: string, task: string, actor: string): Promise<void> | undefined {
  const node = box,
    launcher = newTabSlot();
  if (!node || !launcher || !ntShown() || drawnFor !== tab) return;
  launchCover?.end();
  const page = newTabShown();
  node.style.setProperty("--launch-top", node.style.top);
  node.classList.add("launch-cover");
  launcher.inert = true;
  return new Promise((resolve) => {
    const end = () => {
      clearTimeout(timer);
      stop();
      launchCover = null;
      node.classList.remove("launch-cover");
      node.style.removeProperty("--launch-top");
      launcher.inert = false;
      tell();
      resolve();
    };
    const timer = setTimeout(end, LAUNCH_COVER_MS);
    const stop = useLayout.subscribe(({ layout }) => {
      const active = layout.tabs.find((t) => t.id === layout.current);
      if (active?.id !== tab || active.focus !== task) end();
    });
    launchCover = { actor, page, end };
  });
}

export function coveringLaunch(actor: string): boolean {
  return launchCover?.actor === actor;
}

export function revealLaunch(actor: string): void {
  if (launchCover?.actor === actor) launchCover.end();
}

const told = new Set<() => void>();
const tell = () => {
  for (const fn of told) fn();
};
/** Whether the desktop app runs this page (its keys ⌘T and ⌘W). */
function inApp(): boolean {
  try {
    return !!(window.top as { agApp?: unknown } | null)?.agApp;
  } catch {
    return false; // (not ours)
  }
}
/** Whether a new tab's page is in sight: the box for a tab showing nothing, the Launcher's frame in it. */
export const ntShown = (): boolean =>
  !!box && !box.hidden && box.isConnected && !!drawnFor && newTabSlot()?.parentElement === box;
/** The new tab as the Launcher is told it. */
export function newTabShown(): NewTabShown {
  if (launchCover) return launchCover.page;
  const tab = ntShown() && workPlacer ? workPlacer.tabs.shownTab() : null;
  const sel = state.selected;
  return {
    tab: tab && tab.id === drawnFor ? tab.id : null,
    draft: tab && tab.id === drawnFor ? tab.draft : "",
    focus,
    selected: sel ? { group: sel[0], channel: sel[1] } : null,
    desktop: inApp(),
    start: startPick(),
  };
}
/** fn() each time the new tab as the Launcher is told it may have changed -> what stops it. */
export function onNewTab(fn: () => void): () => void {
  told.add(fn);
  return () => told.delete(fn);
}
/** What is typed on the new tab's page, kept with the tab it shows (its draft), while it still shows it. */
export function setNewTabDraft(text: string): void {
  if (workPlacer && ntShown()) workPlacer.tabs.setDraft(text, drawnFor);
}

/** Update the originating draft after an attachment finishes, including while another tab is shown. */
export function replaceNewTabDraft(tab: string, previous: string, draft: string, pending: boolean): boolean {
  const target = useLayout.getState().layout.tabs.find((entry) => entry.id === tab);
  if (!workPlacer || !target || target.page || target.tasks.length || (target.draft ?? "") !== previous) return false;
  if (!previous && !pending && !target.draftPending) return false;
  workPlacer.tabs.setDraft(draft, tab, pending);
  return true;
}
/** The Launcher's frame whose page has started (slots.ts says: launcherStarted); what had the keyboard when the new
 * tab asked for it before then (undefined: it has not). */
let startedFrame: HTMLIFrameElement | null = null;
let askedFrom: Element | null | undefined;
/** The keyboard given the new tab's page: the Launcher's frame focused, and told to focus its box (told the tab
 * shown, whatever is in sight) -- once its page has started: a frame given the keyboard before its page has come has a
 * claim on it that its page makes as it comes (Chromium), after the reader may have put it elsewhere -- a box opened in
 * the list -- so till then it is asked for, and given as the page starts if still nothing else has it
 * (launcherStarted). */
export function ntFocus(): void {
  const node = newTabSlot();
  if (node && ntShown() && !settingsShown()) {
    // (Settings' dialog over the page: the keyboard its, never taken by the new tab under it)
    focus++;
    const frame = node.querySelector<HTMLIFrameElement>("iframe");
    if (frame && frame === startedFrame) frame.focus({ preventScroll: true });
    else askedFrom = document.activeElement;
  }
  tell();
}
/** The Launcher's page started in `frame` (slots.ts): the new tab drawn again, if one is in sight, and given the
 * keyboard it asked for meanwhile -- where the keyboard is as it was then, or nowhere (the page's own body); where
 * the reader has put it since, theirs to keep. */
export function launcherStarted(frame: HTMLIFrameElement): void {
  startedFrame = frame;
  const now = document.activeElement;
  const free =
    askedFrom !== undefined &&
    !settingsShown() && // (Settings' dialog over the page: the keyboard its -- a first run's, opened at the model)
    (!now || now === document.body || now === document.documentElement || now === frame || now === askedFrom);
  askedFrom = undefined;
  placeNewTab(free);
}

/** `el` shown in the box of a tab showing nothing: the frames kept in it -- the new tab's page's (the Launcher's, a
 * slot's pane: slots.ts), the frame host's, made there -- hidden but `el`, never moved (moving a frame loads it anew);
 * the rest of what the box held removed, `el` put in it if it is none of them (a note of the page's). */
export function keepIn(into: HTMLElement, el: HTMLElement): void {
  const kept = (c: Element) => c.classList.contains("slot-pane");
  for (const c of [...into.children]) if (c !== el && !kept(c)) c.remove();
  if (el.parentElement !== into && !kept(el)) into.append(el);
  for (const c of [...into.children]) if (kept(c)) (c as HTMLElement).hidden = c !== el;
}

/** A tab showing nothing (`tab`, its id), drawn into the work area's box for one (`into`): the Launcher's frame, given
 * the keyboard (`keys`: not when the reader has put it elsewhere since: placeNewTab) -- put in the box once and kept
 * there (a frame moved loads its page again: `keepIn`). A tab kept from before Settings was a dialog, showing its page
 * (settings-page.ts): closed, as its × would. */
export function drawNewTab(into: HTMLElement, tab: string, keys = true): void {
  if (snap() || !workPlacer) return;
  box = into;
  if (workPlacer.tabs.shownTab().page === SETTINGS) {
    drawnFor = "";
    tell();
    void workPlacer.tabs.closePage(SETTINGS);
    return;
  }
  into.classList.remove("ap", "st");
  const slotted = newTabSlot(); // (1.4: the app in the new_tab slot, the Launcher: slots.ts)
  into.classList.toggle("slotted", !!slotted);
  drawnFor = slotted ? tab : "";
  if (slotted) keepIn(into, slotted);
  else {
    newTabNow(); // (the Launcher placed now, if it was to be once the panels in sight had started: drawn once it is)
    // (no Launcher placed: none found whole, or not yet)
    keepIn(
      into,
      into.querySelector<HTMLElement>(":scope > .nt-wait") ||
        Object.assign(document.createElement("div"), {
          className: "nt-wait",
          textContent: "Click a task in the list to open it here.",
        }),
    );
  }
  if (keys)
    ntFocus(); // (its box given the keyboard as it comes in sight: told the Launcher with the tab)
  else tell();
}
/** The new tab's page drawn again, if a tab showing nothing is in sight: the Launcher's frame placed (slots.ts, as the
 * apps found change), given the keyboard unless `keys` is false. */
export function placeNewTab(keys = true): void {
  if (box && workPlacer && !box.hidden && box.isConnected) drawNewTab(box, workPlacer.tabs.shownTab().id, keys);
  else tell();
}
/** The Launcher told the new tab again, if it changed (the list drawn again: the actor selected). */
export const refreshNewTab = (): void => tell();

/** A launch link opens the normal Launcher with a draft the reader can review and send. */
export async function openAgentDraft(prompt: string): Promise<void> {
  if (snap() || !workPlacer) return;
  await workPlacer.tabs.blank(prompt);
}

/** The keys: the page's, or the ag app's menu's. */
function tabKey(what: string): void {
  if (!workPlacer || snap()) return;
  if (what === "closeTab") {
    void workPlacer.tabs.closeShown();
    return;
  }
  if (what !== "newTab") return;
  if (ntShown())
    ntFocus(); // a new tab's page shown: its box
  else void workPlacer.tabs.blank();
}
/** Whether this runs on a Mac (the page's own keys, ⌃T and ⌃W, are a Mac's only). */
const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
/** What this module did as the page's script ran, in that order: app/start.ts runs it once every module is loaded. */
export function start(): void {
  if (!snap() && IS_MAC)
    document.addEventListener(
      "keydown",
      (ev) => {
        if (!ev.ctrlKey || ev.metaKey || ev.altKey || ev.shiftKey || ev.defaultPrevented || ev.isComposing) return;
        const k = String(ev.key).toLowerCase();
        if (k !== "t" && k !== "w") return;
        if (ev.target instanceof Element && ev.target.closest(".xterm")) return; // the terminal's own
        ev.preventDefault();
        ev.stopPropagation();
        tabKey(k === "t" ? "newTab" : "closeTab");
      },
      true,
    );
  if (!snap()) {
    try {
      const app = (window as { agApp?: { onKey?: (f: (what: string) => void) => void } }).agApp;
      if (app && app.onKey) app.onKey(tabKey);
    } catch {
      /* not the app */
    }
  }
}
