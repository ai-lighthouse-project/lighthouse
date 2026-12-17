// The page's modules: its styles first, every one in the order they cascade (styles.ts: as page.html and its one
// script had them), then its modules in the order that script had them. The page's state (core/page/state.ts) is the
// one module that runs as it loads. App.tsx imports this module first, and main.tsx imports
// App first, so they load in this order still. Then, once the App is drawn (startPage, from its effect): the page's
// `lighthouse` filled (core/features/lighthouse.ts); then each module started (its start(): its listeners, what it sets up
// and draws at once) in the order the script ran, once every module is there to be called. (The list of actors is the
// Sidebar's, apps/sidebar: the side slot's app, in its frame.)
import "../styles"; // (first: every style of the page, in the order they cascade)
import "../features/apps/host";
import "../features/layout/work";
import { pageConnection, pageLighthouse } from "../core/lighthouse/lighthouse";
import { lighthouse, provide } from "../core/features";
import { markdown } from "@lighthouse/ui/md";
import "../core/page/state";
import { start as startLostPress } from "../core/page/lost-press";
import { start as startPageData } from "../features/layout/page-data";
import { start as startLayoutSeen } from "../features/layout/seen";
import { start as startLayoutManage } from "../features/layout/manage";
import { start as startLayoutSide } from "../features/layout/side";
import { start as startLayoutPanes } from "../features/layout/panes";
import { start as startLayoutNewTab } from "../features/layout/new-tab";
import { start as startAppsSettings } from "../features/apps/settings-app";
import { start as startNotifyNotify } from "../features/notify/page";
import { start as startPageStart } from "../features/layout/page-start";
import { connectionGone } from "../features/layout/page-stream";
import { connectionWent } from "../features/update/stale";
import { start as startContributions } from "../features/contributions/contributions";
import { startWindows } from "../features/layout/windows";
import { showItem } from "../features/layout/items";

/** What the page's tests, and a reader at the console, reach: its `lighthouse` and its markdown (app-links, notes-links,
 * latex). */
const agPage = Object.freeze({
  /** The page's `lighthouse` (core/api/lighthouse.ts): the calls its features make of Lighthouse's interface, over its own
   * connection. */
  lighthouse,
  ui: Object.freeze({ markdown }),
});
declare global {
  interface Window {
    agPage: typeof agPage;
  }
}

let started = false;

/** The page's `lighthouse` filled, what a feature ported to the interface talks to Lighthouse through (core/features/
 * lighthouse.ts). (What each feature does for the others it exports: its provide.ts's part, imported where called.) */
export function provideParts(): void {
  // the connection gone: said, and -- once the platform answers again -- the script it now serves compared with this page's
  provide(lighthouse, {
    ...pageLighthouse(
      pageConnection({
        gone: () => {
          connectionGone();
          void connectionWent();
        },
      }),
    ),
  });
}

/** The page started, once: its features' parts filled and their links handed down, then each started in the order its
 * script ran them. */
export function startPage(): void {
  if (started) return;
  started = true;
  window.agPage = agPage;
  startWindows((g, item) => showItem(g, item, {}, null)); // (29.3: the app's windows -- another's click shown here, as its row's)
  provideParts();
  startLostPress(); // (first: its pointerdown, made for a press Safari lost after a drag, before anything hears the press)
  startPageData();
  startLayoutSeen();
  startLayoutManage();
  startLayoutSide(); // (the list's column: its shape before the Sidebar's frame is made in it, startLayoutPanes)
  startLayoutPanes();
  startLayoutNewTab();
  startAppsSettings();
  startNotifyNotify(); // (pop-ups in the window in front alone: layout.watch's quiet, features/layout/windows.ts)
  startPageStart();
  startContributions(); // (1.4: the apps' contributions followed; the top bar's status, the command palette)
}
