// SETTINGS' DIALOG: Settings (apps/settings, the first party app), the home's own -- its instance in no group (the
// server's app_host.py HOME), so a home with no group has it -- shown over the page in a dialog of its own (a tester's
// feedback: in a tab of its own it took the whole window, its × at the far right): a box in the middle of the window,
// the page dimmed around it and left as it was, whatever tab it shows. Its × (the pane's), Esc -- on the page, or in Settings'
// frame, whose kit hands the page an Esc it leaves alone -- or a press outside the box closes it. Its panel's frame is
// made in that box as Settings is first opened (the frame host's), and kept there -- hidden while the dialog is closed,
// never moved: moving a frame loads it anew. A link to a place in it (`ag://settings/<where>`) is handed to its panel as
// any app link is.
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

/** The dialog -- a backdrop and its box, in the page's root -- made once, closed. */
let dialog: { root: HTMLElement; box: HTMLElement } | null = null;
function dialogMade(): { root: HTMLElement; box: HTMLElement } {
  if (dialog) return dialog;
  const root = document.createElement("div");
  root.className = "settings-dialog";
  root.hidden = true;
  const backdrop = document.createElement("div");
  backdrop.className = "settings-backdrop";
  backdrop.addEventListener("pointerdown", (ev) => {
    ev.preventDefault(); // (the page under it given no press, nor the focus)
    void closeSettings();
  });
  const box = document.createElement("div");
  box.className = "settings-box";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-modal", "true");
  box.setAttribute("aria-label", "Settings");
  root.append(backdrop, box);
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
export const settingsShown = (): boolean => !!dialog && !dialog.root.hidden;

/** What had the focus as the dialog opened: given it back as it closes, if it is still on the page. */
let before: HTMLElement | null = null;

/** Esc while the dialog shows: it closed, nothing else of the page's told (its menus, its panes). */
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
  if (d.root.hidden) {
    before = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    d.root.hidden = false;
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

/** The dialog closed (its ×, Esc, a press outside it): its frame stays, hidden, for the next open; the focus given back
 * to what had it before. */
export async function closeSettings(): Promise<void> {
  if (!dialog || dialog.root.hidden) return;
  dialog.root.hidden = true;
  if (pane) pane.node.hidden = true;
  window.removeEventListener("keydown", onKey, true);
  const was = before;
  before = null;
  if (was && was.isConnected) was.focus();
}
