// SLOTS (protocol 1.4; the interface's README, "Slots and dragging"): the screen's own places, each a first party app's
// alone, one app a slot -- its manifest's `[panel] slot`, as the host lists it (any other app's: "panel") -- where the
// page draws that app's panel instead of in a task:
//
//   side       a column at the screen's left, beside the list (the Sidebar's, once the list is an app)
//   overlay    over the whole screen below the top bar, while it is open -- any number of apps, one shown at a time
//              (Monitor, Groups): opened from the command palette ("Open <app>"), or by the page (`openOverlay`);
//              closed by Esc, or its own ui.close
//   corner     the bottom right corner, as tall as it asks (ui.compact_height; 0: out of sight, still laid out, so its
//              panel can measure what it would draw), drawing its own: no box of the page's around it (Notifications'
//              pop-ups, each a card of its own, over everything but a dialog)
//   new_tab    a new tab's page (the Launcher's: new-tab.ts asks `newTabSlot`)
//
// Each app one instance, the home's own (in no group: the server's app_host.py HOME, which a home with no group has too),
// opened as the page starts (or the apps found change) -- those out of sight once the panels in sight have started (THE
// PLACES OUT OF SIGHT, LATER, below), each one's origin's process started at once (THE PROCESSES OF THE PLACES OUT OF
// SIGHT: so that, coming later, it takes no keyboard from the reader) -- its panel's frame made once in its place by
// the frame host (core/ui/FrameHost.tsx) and kept there: never moved, as no panel's frame is -- the new tab's made in
// the work area's box for a tab showing nothing as it is placed (loaded and connected before the first new tab, as a
// rule), and kept there: hidden while another tab is shown, or Settings' page.
import { firstLine } from "@lighthouse/ui/format";
import { lighthouse } from "../../core/features";
import { frameHooks } from "./app-hooks";
import { snap } from "./common";
import { launcherStarted, placeNewTab } from "./new-tab";
import { HIDE_CORNER, listShape, setListShape } from "./side";
import type { AppFrame, AppManifest, Instance } from "./types";
import * as appHost from "../apps/host";
import { newPanel } from "./common";
import { snapshotPanel } from "../apps/snapshot-side";
import { SNAPSHOT } from "../../core/page/state";
import { hold, madeNode, PAGE, type Held } from "../../core/ui/FrameHost";
import { createElement } from "react";

export const SLOTS = ["side", "overlay", "corner", "new_tab"] as const;
export type Slot = (typeof SLOTS)[number];
/** The most a corner's app may be (ui.compact_height). */
export const CORNER = { most: 480 } as const;

interface Placed {
  slot: Slot;
  app: AppManifest;
  pane: AppFrame;
  box: HTMLElement;
}
/** What is placed, by app: one app in each slot, but the overlay's (any number, one shown at a time). */
const placed = new Map<string, Placed>();
let placing: Promise<void> | null = null;

const slotOf = (a: AppManifest): string => (a as AppManifest & { slot?: string }).slot || "panel";

// THE SIDE SLOT'S SIDEBAR (step 11): the list of actors is the Sidebar's -- the side slot's app, its frame in the list's
// column (`.side`: its width, folded to the rail, hidden and sliding out, as the page's own list was). Its shape, the
// list or the rail, is its panel's mode: "compact" the rail (ui.set_mode asks it, ui.mode tells it).
/** Whether the list is the Sidebar's (in its frame), not the page's own: always, but in a snapshot that does not carry
 * the Sidebar's panel (placeSnapshotSide). */
export const sideFramed = (): boolean => (snap() ? !!(SNAPSHOT as { side?: unknown } | null)?.side : true);
/** The list's shape changed (folded to the rail, or not): the Sidebar's panel told its mode. */
export function sideShaped(folded: boolean): void {
  for (const p of inSlot("side")) p.pane.minimized(folded, true);
}
const inSlot = (slot: Slot): Placed[] => [...placed.values()].filter((p) => p.slot === slot);

/** The slot's box: where its apps' panels go -- the side's the list's own column, and the new tab's the work area's box
 * for a tab showing nothing (both the page's build drew); the others' made once, by the frame host, at the page's own
 * level (the overlay's out of sight, the corner's empty, till their apps say otherwise). */
function boxOf(slot: Slot): HTMLElement {
  const id = `slot-${slot.replace("_", "-")}`;
  const had = document.getElementById(id);
  if (had) return had;
  const side = slot === "side" && sideFramed() ? document.querySelector<HTMLElement>(".layout > .side") : null;
  if (side) {
    // the list's own column, the Sidebar's frame in it in place of the page's list
    side.id = id; // (not the side slot's own box's classes: the column keeps its place in the page's grid)
    side.dataset.slot = slot;
    document.documentElement.toggleAttribute("data-side-framed", true);
    return side;
  }
  const blank = slot === "new_tab" ? document.querySelector<HTMLElement>(".work > .lay-empty") : null;
  if (blank) return blank;
  const got: { box?: HTMLElement } = {};
  hold(
    PAGE,
    createElement("div", {
      ref: (e: HTMLElement | null) => void (e && (got.box = e)),
      id,
      className: `slot ${id}`,
      "data-slot": slot,
      // (out of sight: the overlay's laid out while warm, slots.css -- never focused; a new tab's with no work area's box)
      hidden: slot === "overlay" || slot === "new_tab",
      inert: slot === "overlay",
      "data-empty": slot === "corner" ? "" : undefined,
    }),
  ); // (kept: a slot's box lives as long as the page)
  return madeNode(got.box, `the ${slot} slot's box`);
}

/** Each slot's app placed, as the apps found now say: one there opened, one gone taken away. */
export function placeSlots(): Promise<void> {
  if (snap()) return Promise.resolve();
  const run = async () => {
    const found = appHost
      .slotted()
      .filter((a) => (SLOTS as readonly string[]).includes(slotOf(a)))
      .filter((a) => slotOf(a) !== "side" || a.name !== "sidebar" || sideFramed());
    for (const [name, p] of [...placed]) {
      const now = found.find((a) => a.name === name);
      if (now && slotOf(now) === p.slot) continue;
      p.pane.destroy(); // (its element out of the page)
      placed.delete(name);
      unreserve(name);
      if (p.slot !== "overlay" || !inSlot("overlay").length) {
        if (p.slot === "overlay") p.box.hidden = p.box.inert = true;
        if (p.slot === "corner") p.box.toggleAttribute("data-empty", true);
        document.documentElement.toggleAttribute(`data-slot-${p.slot}`, false);
      }
    }
    for (const name of [...waiting.keys()])
      if (!found.some((a) => a.name === name)) {
        waiting.delete(name);
        unreserve(name);
      }
    const wanted = found.filter((app) => {
      const slot = slotOf(app) as Slot;
      return !placed.has(app.name) && (slot === "overlay" || !inSlot(slot).length); // (one app a slot)
    });
    // the side's column made at once, its frame to come: the page moves once, now, not as its instance opens
    for (const app of wanted)
      if (slotOf(app) === "side" && !sideFramed()) document.documentElement.toggleAttribute("data-slot-side", true);
    for (const app of wanted) {
      const slot = slotOf(app) as Slot;
      if (inSightNow(slot)) await place(slot, app);
      else {
        waiting.set(app.name, { slot, app });
        reserve(app); // (its origin's process started now: below)
      }
    }
    if (waiting.size) placeLater();
  };
  placing = (placing || Promise.resolve()).then(run, run);
  return placing;
}

// THE PLACES OUT OF SIGHT, LATER: the overlay's apps (the Monitor, Groups), the corner's (Notifications) and the new
// tab's (the Launcher, while no tab showing nothing is in sight) placed once the panels in sight have started -- each
// one's frame loaded and its connection open (the list's, Chat's panes, any app's panel in a task) -- and the page is
// idle after, or LATER.most on whatever: not as the page starts, where each one's script, its connection and its first
// asks would go before those of the panels the reader sees, on the main thread and the server they share. One asked for
// meanwhile -- opened (openOverlay, warmOverlay), a tab showing nothing in sight (newTabNow) -- is placed at once.
const LATER = { most: 2000, idle: 500 } as const;
const waiting = new Map<string, { slot: Slot; app: AppManifest }>();
let later: Promise<void> | null = null;

/** Whether `slot`'s app is in sight as it is placed: the side's; the new tab's while a tab showing nothing is shown. */
function inSightNow(slot: Slot): boolean {
  if (slot === "side") return true;
  if (slot !== "new_tab") return false;
  const blank = document.querySelector<HTMLElement>(".work > .lay-empty");
  return !!blank && !blank.hidden && blank.getClientRects().length > 0;
}
const nextFrame = () => new Promise<void>((r) => requestAnimationFrame(() => r()));
const idle = () =>
  new Promise<void>((r) =>
    typeof requestIdleCallback === "function"
      ? requestIdleCallback(() => r(), { timeout: LATER.idle })
      : setTimeout(r, 50),
  );
/** What waits placed once the panels in sight have started (above): those made by the next frame -- the actor's pane
 * the layout shows once the apps found are read -- waited on too. */
function placeLater(): void {
  later ??= Promise.race([
    nextFrame()
      .then(() => Promise.all(appHost.startedInSight()))
      .then(idle),
    new Promise<void>((r) => setTimeout(r, LATER.most)),
  ]).then(() => {
    later = null;
    return placeWaiting();
  });
}
/** What waits placed now: `name`'s, or every one's. */
function placeWaiting(name?: string): Promise<void> {
  const run = async () => {
    for (const [n, w] of [...waiting]) {
      if (name !== undefined && n !== name) continue;
      waiting.delete(n);
      if (!placed.has(n)) await place(w.slot, w.app);
    }
  };
  placing = (placing || Promise.resolve()).then(run, run);
  return placing;
}
// THE PROCESSES OF THE PLACES OUT OF SIGHT, started as the page starts. In Chromium (Chrome, the desktop app) each
// app's origin is a process of its own (the platform's Origin-Agent-Cluster), and the first frame of an origin to load
// in the page starts that process's part of the page -- told, as the frame comes, that the page has the keyboard (the
// browser's RenderFrameHostManager::CommitPending), it gives the keyboard to the frame it knows to have it, and
// knowing none, the page's own (Blink's FocusController::FocusHasChanged); the browser does so. It is told which frame
// has it if one does as the frame comes (crbug.com/802156's fix) -- but not when the reader puts it in a frame a
// moment after, as that process starts: a row pressed in the list, its box opened, in the page's first second or two,
// as the places out of sight load (above). Then the keyboard goes back to the page itself as the process gets to it,
// and what had it in the list loses it (its focused element cleared: a box or a menu there closes). So each app placed
// later has a page of no script on its origin -- the platform's blank one, /_lighthouse/blank.html (application_layer/
// server/api/apps.py's BLANK_PATH) -- loaded at once in a frame of its own out of sight, before the reader can press
// anything there: its process started then, idle, so it takes the keyboard's word at once; the app's panel, when it
// comes, loads in a process that knows where the keyboard is, and takes nothing. The blank frame is taken away once
// the panel has started (its process kept by the panel's frame). (One process for every frame, as Firefox and WebKit
// have them: nothing taken, the blank frame harmless.)
/** Each app waiting to be placed's blank frame on its origin, by its name, till its panel has started. */
const reserved = new Map<string, Held>();
const BLANK_PATH = "/_lighthouse/blank.html";
function reserve(app: AppManifest): void {
  if (reserved.has(app.name) || !app.origin) return;
  reserved.set(
    app.name,
    hold(
      PAGE,
      createElement("iframe", {
        className: "app-reserve",
        "data-app": app.name,
        src: `${app.origin}${BLANK_PATH}`,
        title: "",
        hidden: true,
        inert: true,
        tabIndex: -1,
        "aria-hidden": true,
        style: { display: "none" },
      }),
    ),
  );
}
function unreserve(name: string): void {
  reserved.get(name)?.release();
  reserved.delete(name);
}

/** The new tab's app placed now, if it waits to be: a tab showing nothing came in sight first (new-tab.ts's
 * drawNewTab, which draws it once it is: placeNewTab). */
export function newTabNow(): void {
  const w = [...waiting.values()].find((x) => x.slot === "new_tab");
  if (w) void placeWaiting(w.app.name);
}
const waitingOverlay = (name?: string) =>
  [...waiting.values()].find((w) => w.slot === "overlay" && (!name || w.app.name === name)) || null;

async function place(slot: Slot, app: AppManifest): Promise<void> {
  let instance;
  try {
    // the home's own, through the page's lighthouse (the system tier's apps.open): the compositor's, not the reader's route,
    // so what the page opens for its own places is not among the opens a test or an app follows
    instance = (await lighthouse.system.apps.open(app.name, "")) as unknown as Instance;
  } catch (e) {
    console.warn(`${app.label}: its ${slot} slot not opened: ${firstLine(String((e as Error).message || e), 200)}`);
    document.documentElement.toggleAttribute(`data-slot-${slot}`, inSlot(slot).length > 0);
    unreserve(app.name);
    return;
  }
  put(slot, app, instance);
}

/** App `app`'s panel put in its slot's place, bound to `instance`; `vouched`: its calls of the page answered only once
 * that says so (the Sidebar's made as the page starts: placeSideAtStart). */
function put(slot: Slot, app: AppManifest, instance: Instance, vouched?: Promise<boolean>): Placed {
  const box = boxOf(slot);
  const framed = slot === "side" && sideFramed();
  // in its slot's box (the side's, the list's column: after its own parts) -- a new tab's page in the work area's box
  // for a tab showing nothing from now on, its frame loaded and connected before the first new tab, hidden till one is
  // in sight (new-tab.ts's drawNewTab shows it); the overlay's hidden and inert till it is opened
  const pane = newPanel(
    app,
    instance,
    {
      ...frameHooks(),
      close: () => (slot === "overlay" ? closeOverlay() : undefined), // (the others are always there)
      slotHeight: (px) => cornerHeight(px),
      // the Sidebar's shape: "compact", the rail; its corner, the hide button's alone (its ×, minimize, menu: none)
      ...(framed
        ? { setMin: (on: boolean) => setListShape(on ? "folded" : "list") === "folded", corner: HIDE_CORNER }
        : {}),
      ...(vouched ? { vouched } : {}),
    },
    box,
    { className: "slot-pane", slot, hidden: slot === "overlay" || slot === "new_tab", inert: slot === "overlay" },
  );
  const p = { slot, app, pane, box };
  placed.set(app.name, p);
  void pane.started.then(() => unreserve(app.name)); // (its process the panel's frame's now)
  if (!framed) document.documentElement.toggleAttribute(`data-slot-${slot}`, true);
  if (framed) pane.minimized(listShape() === "folded", true);
  if (framed && !vouched) keepSide(app, instance);
  if (slot === "new_tab") {
    placeNewTab();
    // drawn again once started, if a tab showing nothing is in sight -- one made as it came in sight (newTabNow): its
    // frame given the keyboard it asked for meanwhile, unless the reader has put it elsewhere since (new-tab.ts's
    // ntFocus), and its box told so
    void pane.started.then(() => launcherStarted(pane.frame));
  }
  return p;
}
/** What is placed of app `p` taken away (its frame gone). */
function unplace(p: Placed): void {
  p.pane.destroy();
  if (placed.get(p.app.name) === p) placed.delete(p.app.name);
}

// THE SIDEBAR AT ONCE: its frame made as the page starts -- not once the apps found are read, the other slots' apps
// placed and its instance opened (~120 ms in) -- from what the last page load placed, kept in this browser (its
// manifest as the apps found had it, and its instance, the home's own). Its calls of the page are answered only once the
// apps found say it is the app kept, its manifest the same (vouched: till then, a frame of whatever has that origin
// now -- another home's app -- is told nothing); its instance, opened again, the one it was bound to, else it is put
// anew bound to that one. Not the app kept (another, or none): taken away, and placed as the apps found say.
const KEPT_SIDE = "ag-platform-side-app";
function keepSide(app: AppManifest, instance: Instance): void {
  try {
    localStorage.setItem(KEPT_SIDE, JSON.stringify({ app, instance }));
  } catch {
    /* not kept: placed once the apps are read, next time too */
  }
}
function keptSide(): { app: AppManifest; instance: Instance } | null {
  try {
    const k = JSON.parse(localStorage.getItem(KEPT_SIDE) || "null") as {
      app?: AppManifest;
      instance?: Instance;
    } | null;
    return k && k.app && k.app.name && slotOf(k.app) === "side" && k.app.origin && k.instance && k.instance.id
      ? { app: k.app, instance: k.instance }
      : null;
  } catch {
    return null;
  }
}
/** The Sidebar's frame made now, as the page starts, if this browser kept what the last load placed (above); in a
 * snapshot, of the Sidebar's panel it carries (placeSnapshotSide). */
export function placeSideAtStart(): void {
  if (snap()) return placeSnapshotSide();
  if (!sideFramed() || placed.size) return;
  const kept = keptSide();
  if (!kept) return;
  let vouch: (ok: boolean) => void = () => {};
  const early = put("side", kept.app, kept.instance, new Promise<boolean>((resolve) => (vouch = resolve)));
  const check = async () => {
    try {
      await appHost.loaded();
      const now = appHost.slotted().find((a) => a.name === kept.app.name);
      const same = !!now && placed.get(now.name) === early && JSON.stringify(now) === JSON.stringify(kept.app);
      vouch(same);
      if (!same || !now) return unplace(early);
      const instance = (await lighthouse.system.apps.open(now.name, "")) as unknown as Instance;
      if (instance.id === kept.instance.id) return keepSide(now, instance);
      unplace(early);
      put("side", now, instance);
    } catch (e) {
      vouch(false);
      unplace(early);
      console.warn(`${kept.app.label}: its side slot not opened: ${firstLine(String((e as Error).message || e), 200)}`);
    }
  };
  placing = (placing || Promise.resolve()).then(check, check); // (placeSlots after it: what it found placed, checked)
}

// THE SIDEBAR IN A SNAPSHOT (a page that stands alone: no server, no app's origin): its frame made of the Sidebar's
// snapshot build the snapshot carries (features/apps/snapshot-side.ts), in the list's column as a live page's is, its
// shape the list's (ui.set_mode: folded to the rail, ui.mode told it).
function placeSnapshotSide(): void {
  if (!sideFramed() || placed.size) return;
  const box = boxOf("side");
  const pane = snapshotPanel(
    {
      setMin: (on) => setListShape(on ? "folded" : "list") === "folded",
      corner: HIDE_CORNER,
    },
    box,
  );
  if (!pane) return;
  const app = { name: "sidebar", label: "Sidebar", slot: "side" } as unknown as AppManifest;
  placed.set(app.name, { slot: "side", app, pane: pane as unknown as AppFrame, box });
  pane.minimized(listShape() === "folded");
}

/** The corner's app's height, as it asks (0: none, out of sight) -> the height it is given. */
function cornerHeight(px: number): number {
  const p = inSlot("corner")[0];
  const h = Math.round(Math.min(CORNER.most, Math.max(0, Number(px) || 0)));
  if (p) {
    p.box.style.setProperty("--slot-h", `${h}px`);
    p.box.toggleAttribute("data-empty", h === 0);
  }
  return h;
}

// ---------------------------------------------------------------- the overlay

let escape: ((ev: KeyboardEvent) => void) | null = null;
let shown: Placed | null = null;

/** The overlay's apps placed, or to be (waiting): what the palette offers to open. */
export function overlayApps(): AppManifest[] {
  return [
    ...inSlot("overlay").map((p) => p.app),
    ...[...waiting.values()].filter((w) => w.slot === "overlay").map((w) => w.app),
  ];
}
/** Whether the overlay is shown (one of its apps); which, by its name (null: none). */
export const overlayOpen = (): boolean => !!shown && !shown.box.hidden;
export const overlayShown = (): string | null => (shown && !shown.box.hidden ? shown.app.name : null);
/** What shows the overlay's state -- the top bar's Monitor button -- told it changed. */
const told = () => window.dispatchEvent(new Event("ag-overlay"));

/** Overlay app `name` shown over the screen (none named: the first), its panel focused: Esc closes it. -> whether it
 * is one placed, or one to be (waiting: placed now, shown once it is). */
export function openOverlay(name?: string): boolean {
  const p = (name ? placed.get(name) : inSlot("overlay")[0]) || null;
  if (!p || p.slot !== "overlay") {
    const w = waitingOverlay(name);
    if (!w) return false;
    void placeWaiting(w.app.name).then(() => openOverlay(w.app.name));
    return true;
  }
  for (const q of inSlot("overlay")) q.pane.node.hidden = q.pane.node.inert = q !== p;
  shown = p;
  p.box.hidden = p.box.inert = false;
  document.documentElement.setAttribute("data-overlay", p.app.name);
  p.pane.frame.focus();
  told();
  if (!escape) {
    escape = (ev) => {
      if (ev.key !== "Escape" || ev.defaultPrevented || !overlayOpen()) return;
      ev.preventDefault();
      ev.stopPropagation();
      closeOverlay();
    };
    document.addEventListener("keydown", escape, true);
  }
  return true;
}
/** Overlay app `name` shown over the screen (openOverlay), its panel handed `link` (a link to a place in it, as
 * openAppLink hands one: held by its host until its panel has connected) -> whether it is one of the overlay's. */
export async function openOverlayAt(name: string, link: Record<string, unknown> | null): Promise<boolean> {
  if (waitingOverlay(name)) await placeWaiting(name);
  if (!openOverlay(name)) return false;
  if (link) placed.get(name)?.pane.intent("link", link);
  return true;
}
/** Overlay app `name` kept laid out while out of sight (`on`: slots.css's data-warm -- invisible, let through, inert),
 * or no longer: a frame of none is throttled by the browser, its first frame drawn a frame after the page shows it, one
 * laid out drawn in the page's own first frame. For what opens it to ask as it comes in sight (Groups': the settings
 * panel open); not always, as a laid-out panel works as if shown (the Monitor's cards read as they come in sight). */
export function warmOverlay(name: string, on: boolean): void {
  if (on && waitingOverlay(name)) void placeWaiting(name).then(() => warmOverlay(name, true)); // (about to be opened)
  const p = placed.get(name);
  if (!p || p.slot !== "overlay") return;
  p.pane.node.toggleAttribute("data-warm", on);
  p.box.toggleAttribute(
    "data-warm",
    inSlot("overlay").some((q) => q.pane.node.hasAttribute("data-warm")),
  );
}
export function closeOverlay(): void {
  if (!shown) return;
  shown.box.hidden = shown.box.inert = true;
  shown = null;
  document.documentElement.removeAttribute("data-overlay");
  told();
}

/** The new tab's page, if an app has that slot: its panel's node, to put in the work area's box for a tab showing
 * nothing (new-tab.ts's drawNewTab). */
export function newTabSlot(): HTMLElement | null {
  return inSlot("new_tab")[0]?.pane.node || null;
}
