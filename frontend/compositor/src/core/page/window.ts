// WHAT THIS PAGE STARTED WITH, if it is the page of a window of its own (DESIGN.md, step 29: its address says,
// `?window=<spec>`; core/model/layout-window.ts): read once, as the page loads -- the layout's store keeps its layout
// in that window's own storage, from the layout the spec makes. Since 29.3 such a window is a whole Lighthouse, as the
// app's main window is; it only keeps its own tabs, and closes once its last one does (`closeThisWindow`).
import { isAppItem, specIn, type WindowSpec } from "../model/layout-window";

export const windowSpecHere: WindowSpec | null = (() => {
  try {
    return typeof location === "undefined" ? null : specIn(location.search);
  } catch {
    return null;
  }
})();

/** Whether this is an app's window of its own (29.4: a link's, one taken out): the page opens on no actor by itself
 * (features/layout/page-data.ts, page-stream.ts) -- its task is entered as it was left (tabs.ts's start), its actor out
 * of sight; one picked by the page, its task's when it is the first, would stay in sight under the panel. */
export const appWindowHere: boolean = windowSpecHere !== null && isAppItem(windowSpecHere);

/** Which of the app's windows of this platform is in front (29.3, as the desktop app tells it: features/layout/
 * windows.ts): this one, another, or none (`here` and `other` both false: another app's). In a browser: this one,
 * always. */
let front = { here: true, other: false };
export function setFront(f: { here: boolean; other: boolean }): void {
  front = { here: !!f.here, other: !!f.other };
}
/** Whether this page leaves what wants the reader to another window of the app (layout.watch's `quiet`: no pop-ups,
 * no notification on the computer, from here): another is in front -- or none is, and this is not the main window,
 * whose part that is. */
export const quietHere = (): boolean => front.other || (!front.here && windowSpecHere !== null);

/** The type a tab's drag carries for another window of the app's (29.3: features/layout/windows.ts's tabWindows):
 * {origin, spec} -- the platform's, and the tab as a window's spec (its tasks' records with it). */
export const TAB_TYPE = "application/x-lighthouse-window-tab";

/** This window closed: by the desktop app (its preload's agApp.closeWindow), else as a page closes its own window. */
export function closeThisWindow(): void {
  try {
    const app = (window as { agApp?: { closeWindow?: () => void } }).agApp;
    if (app?.closeWindow) return app.closeWindow();
  } catch {
    /* (the desktop app's own trouble) */
  }
  window.close();
}
