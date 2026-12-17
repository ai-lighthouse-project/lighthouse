// The platform's page in the app's window as these tests reach it: the list of actors is the Sidebar's (Lighthouse's own app
// in the screen's side slot: its rows in its frame, its hover card and menus popups of their own -- Lighthouse's shipped
// helpers, lighthouse/testing/e2e/sidebar.ts), an actor's pane Chat's panel in its frame.
import { expect, type ElectronApplication, type FrameLocator, type Locator, type Page } from "@playwright/test";
import { sidebar } from "../../../lighthouse/testing/e2e/sidebar.ts";

export {
  sidebar,
  sidebarCard,
  sidebarPopup,
  sidebarPopupPage,
  sidebarRows,
} from "../../../lighthouse/testing/e2e/sidebar.ts";
export { settledBox } from "../../../lighthouse/testing/e2e/home.ts";

/** What the app is launched with where a test's pointer crosses from the page into a panel's frame and out (a hover card
 * of the Sidebar's rows, its popup's own frame): the apps' frames in the page's process, as Lighthouse's own browser tests
 * run such files (lighthouse/testing/e2e/test.ts's oneProcess). The pointer Playwright gives Chromium, sent to
 * the frame under it, crosses into and out of a frame of another process without the events a hand's pointer brings:
 * the Sidebar never hears it leave a row, so it neither shows the row's card again nor puts it away. (Electron keeps
 * each origin's frames apart whatever OriginIsolationHeader says, the switch those tests use: site isolation off here,
 * so the native pages share processes too -- not for a test of where a page's keys go.) */
export const ONE_PROCESS = "--disable-site-isolation-trials";

/** Chat's panel in an actor's pane (its frame); none given, the pane picked's (#pane-here). */
export const chat = (page: Page, pane?: Locator): FrameLocator =>
  (pane ?? page.locator("#pane-here")).frameLocator("iframe.app-frame");

/** Where on an actor's pane's head (`pane`'s; none given, the pane picked's) a press picks the pane up: a point with
 * nothing there to press but the head -- no button, box or link, as Chat's frame/move.ts has it -- the middle of the
 * widest such stretch along the head's middle, in the page's pixels. Found by what is there, not where: what the head
 * holds moves as Chat changes. */
export async function headFree(page: Page, pane?: Locator): Promise<{ x: number; y: number }> {
  const head = chat(page, pane).locator("#pane-here > .pane-top");
  await expect(head).toBeVisible();
  const box = (await head.boundingBox())!;
  const at = await head.evaluate((h) => {
    const r = h.getBoundingClientRect(),
      y = r.top + r.height / 2;
    const free = (x: number) => {
      const e = document.elementFromPoint(x, y);
      return !!e && h.contains(e) && !e.closest("button, input, textarea, select, a, [contenteditable]");
    };
    let best = [0, 0],
      run: number | null = null;
    for (let x = Math.ceil(r.left) + 2; x <= r.right - 2; x += 2) {
      if (!free(x)) run = null;
      else {
        run ??= x;
        if (x - run > best[1] - best[0]) best = [run, x];
      }
    }
    return best[1] - best[0] >= 8 ? { x: (best[0] + best[1]) / 2 - r.left, y: y - r.top } : null;
  });
  if (!at) throw new Error("no part of the pane's head free to pick it up by");
  return { x: box.x + at.x, y: box.y + at.y };
}

/** The app's window, as Playwright has it: its own page -- the app's note, or the platform's at `port` -- not one of the
 * Browsers' native pages, each a page of Playwright's too, which may come first (a Browser's tabs reopened as the app
 * starts: `firstWindow()` then one of them). */
export async function appWindow(app: ElectronApplication, port: number): Promise<Page> {
  await app.firstWindow();
  // (a drag out of a window is followed by the system's pointer -- the user's, wherever it is while these tests run:
  // played instead, over the window, unless a test plays it elsewhere: drag-out.ts's `app.agPointer`)
  await app.evaluate(({ app: a }) => {
    const played = a as { agPointer?: () => Electron.Point | null };
    played.agPointer ??= () => null;
  });
  const ours = (p: Page) => p.url().startsWith("data:") || p.url().startsWith(`http://127.0.0.1:${port}/`);
  const end = Date.now() + 60_000;
  for (;;) {
    const page = app.windows().find(ours);
    if (page) return page;
    if (Date.now() > end) throw new Error(`no window of the app's own: ${app.windows().map((p) => p.url()).join(", ")}`);
    await new Promise((r) => setTimeout(r, 100));
  }
}

/** The window showing the platform at `port`: its page loaded, its list drawn in the Sidebar's frame. */
export async function platformShown(page: Page, port: number, timeout = 60_000): Promise<void> {
  await page.waitForURL(`http://127.0.0.1:${port}/`, { timeout });
  await expect(sidebar(page).locator("#agents")).toBeVisible({ timeout: 30_000 });
}

/** An actor's row in the list (not a group's coordinator's): the first, or the one of channel `c`. */
export const actorRow = (page: Page, c?: string): Locator =>
  c
    ? sidebar(page).locator(`#agents .agent[data-key$="${c}"]`)
    : sidebar(page).locator("#agents .agent:not(.coordinator)").first();
