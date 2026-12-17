// SETTINGS' DIALOG: Settings (apps/settings, the first party app), the home's own -- its instance in no group (the
// server's app_host.py HOME), so a home with no group has it -- shown over the page in a dialog of its own (a tester's
// feedback: in a tab of its own it took the whole window, its × at the far right): a box in the middle of the window,
// the page dimmed around it and left as it was, whatever tab it shows. The browser's own modal dialog (a <dialog>
// shown with showModal): the page under it inert -- out of the pointer's and the keyboard's reach, Tab kept among the
// dialog's own controls and Settings' frame -- and drawn over everything else. Its × (the pane's), Esc -- on the page
// (the dialog's `cancel`), or in Settings' frame, whose kit hands the page an Esc it leaves alone -- or a press outside
// the box closes it, the focus given back to what had it. Its panel's frame is made in that box as Settings is first
// opened (the frame host's), and kept there -- hidden while the dialog is closed, never moved: moving a frame loads it
// anew (showModal moves no element). A link to a place in it (`ag://settings/<where>`) is handed to its panel as any app
// link is.
//
// Ahead of a first open, as the logo's menu opens (`settingsAhead`, features/apps/settings-app.ts): its instance opened
// -- no frame made -- so the open itself asks the server nothing.
import { frameHooks } from "./app-hooks";
import { newPanel, snap } from "./common";
import type { AppFrame, Instance } from "./types";
import * as appHost from "../apps/host";
import * as appLinks from "../apps/links";

export const SETTINGS = "settings";
let pane: AppFrame | null = null;
let ahead: Promise<Instance | null> | null = null;
let making: Promise<AppFrame> | null = null;

/** Settings' instance, the home's own: opened once (the server keeps it, as it keeps any). */
export function settingsAhead(): Promise<Instance | null> {
  if (!ahead && !snap() && appHost.named(SETTINGS))
    ahead = appHost.open(SETTINGS, "", null).catch(() => {
      ahead = null; // (asked again at the next open)
      return null;
    });
  return ahead || Promise.resolve(null);
}

/** The dialog -- the browser's, the whole window, a backdrop and its box in it -- made once in the page's root, closed. */
let dialog: { root: HTMLDialogElement; box: HTMLElement } | null = null;
function dialogMade(): { root: HTMLDialogElement; box: HTMLElement } {
  if (dialog) return dialog;
  const root = document.createElement("dialog");
  root.className = "settings-dialog";
  root.setAttribute("aria-label", "Settings");
  const backdrop = document.createElement("div");
  backdrop.className = "settings-backdrop";
  backdrop.addEventListener("pointerdown", (ev) => {
    ev.preventDefault(); // (no press, nor the focus, given anything)
    void closeSettings();
  });
  const box = document.createElement("div");
  box.className = "settings-box";
  root.append(backdrop, box);
  // Esc with the focus on the page: closed as any other way (the browser's own close kept to that one)
  root.addEventListener("cancel", (ev) => {
    ev.preventDefault();
    void closeSettings();
  });
  root.addEventListener("close", closed); // (however it closes: what goes with it)
  document.body.append(root);
  dialog = { root, box };
  return dialog;
}

/** Its panel's frame, made once, in the dialog's box. */
function frame(): Promise<AppFrame> {
  if (pane) return Promise.resolve(pane);
  making ||= (async () => {
    const app = appHost.named(SETTINGS);
    if (!app || app.failed)
      throw new Error(`Settings ${app ? "failed to start" : "isn't loaded yet"}: reload the page.`);
    const inst = await settingsAhead();
    if (!inst) throw new Error("Settings couldn't be opened: reload the page.");
    // made in the dialog's box, hidden -- its frame loading at once -- and kept there (the frame host's)
    const p = newPanel(app, inst, { ...frameHooks(), close: () => void closeSettings() }, dialogMade().box, {
      className: "settings-pane",
      hidden: true,
    });
    pane = p;
    return p;
  })().finally(() => (making = null));
  return making;
}

/** Whether the dialog shows now. */
export const settingsShown = (): boolean => !!dialog && dialog.root.open;

/** What had the focus as the dialog opened: given it back as it closes, if it is still on the page. */
let before: HTMLElement | null = null;

/** Esc handed the page by Settings' frame (its kit's: a key event of the page's own, which no dialog's `cancel` follows)
 * while the dialog shows: it closed, nothing else of the page's told (its menus, its panes). */
function onKey(ev: KeyboardEvent): void {
  if (ev.key !== "Escape" || ev.defaultPrevented || !settingsShown()) return;
  ev.preventDefault();
  ev.stopImmediatePropagation();
  void closeSettings();
}

/** Settings shown -- the dialog opened, if it was closed -- and handed `href` (a link to a place in it). */
export async function showSettings(href: string): Promise<void> {
  if (snap()) return;
  const p = await frame();
  const d = dialogMade();
  if (!d.root.open) {
    before = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    d.root.showModal();
    window.addEventListener("keydown", onKey, true);
  }
  if (p.node.hidden) {
    p.node.hidden = false;
    p.shownAgain(); // (a theme picked while it was out of sight)
  }
  const app = appHost.named(SETTINGS)!;
  const h = appLinks.parseHref(href),
    m = h && appLinks.matchPath(app.links, h.path);
  if (h && m) p.intent("link", { href: h.href, path: h.path, part: h.part, values: m.values, form: m.form });
  p.frame.focus();
}

/** The dialog closed (its ×, Esc, a press outside it). */
export async function closeSettings(): Promise<void> {
  if (dialog?.root.open) dialog.root.close(); // (`closed`, on its close event)
}

/** As the dialog closes, however it does: its frame kept, hidden, for the next open; the focus given back to what had
 * it before, where it is still on the page. */
function closed(): void {
  if (pane) pane.node.hidden = true;
  window.removeEventListener("keydown", onKey, true);
  const was = before;
  before = null;
  if (was && was.isConnected) was.focus();
}
