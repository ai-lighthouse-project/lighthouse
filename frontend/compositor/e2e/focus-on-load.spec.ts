// The keyboard stays where the reader put it as the places out of sight load (features/layout/slots.ts, THE PROCESSES
// OF THE PLACES OUT OF SIGHT): the overlay's, the corner's and the new tab's apps -- Manage groups, the Monitor,
// Notifications, the Launcher -- placed once the panels in sight have started, a moment after the list is drawn. In
// Chromium each app's origin is a process of its own, and a process that starts as the reader presses something in
// the list -- its frame come before the browser knows the press gave the list the keyboard -- gave the keyboard back
// to the page itself once it got to it: the row pressed lost it, a box or a menu just opened there closed. The page
// starts those processes as it starts, on a blank page of the platform's, before anything can be pressed. And a new
// tab's Launcher, starting after its tab came, takes no keyboard the reader has put in the list meanwhile.
//
// Each test opens the page with those apps held (their `apps.open`, which places them) till the list is drawn, each of
// their pages slow to start (its process busy for a second as it comes, as on a busy machine), lets them go, and
// presses in the list as the first comes: in Chromium by DevTools' Input domain at once (Playwright's mouse waits on
// the frames coming), elsewhere by Playwright's mouse (one process: nothing to take). Once they have all started, the
// keyboard is still where the press put it, the box or menu still open.
import type { Locator, Page } from "@playwright/test";
import { appOrigin, engine, expect, lighthouseHeld, test } from "./test";
import { LATER_SLOTS, open, settled, GATHERER } from "./home";
import { launcher, newTabBox } from "./launcher";
import { popupPage, side, folderLine } from "./sidebar";

/** How long each later app's page keeps its process busy as it comes. */
const BUSY_MS = 1000;

interface Listed {
  name: string;
  first_party: boolean;
  slot: string;
  panel: string | null;
  origin: string;
}

/** The page opened, the apps it places out of sight held till `go()`, each one's page slow to start; `coming`: once
 * the first of their panels' pages has come (its frame navigated). */
async function openHeld(page: Page): Promise<{ go: () => void; coming: Promise<void> }> {
  let later: Listed[] = [];
  await expect // (each of them, once the platform has found it: a platform just started may not have yet)
    .poll(async () => {
      const listed = ((await (await page.request.get("/api/apps")).json()) as { apps: Listed[] }).apps;
      later = listed.filter((a) => a.first_party && a.panel && LATER_SLOTS.includes(a.slot));
      return later.map((a) => a.name).sort();
    })
    .toEqual(["groups", "launcher", "monitor", "notifications"]);
  await page.addInitScript(
    ([origins, ms]: [string[], number]) => {
      if (!origins.includes(location.origin) || location.pathname !== "/") return; // (a panel's page alone)
      // its process busy right after the page comes, before the browser's next word (a task of the highest priority)
      const busy = () => {
        const t = performance.now();
        while (performance.now() - t < ms);
      };
      const s = (globalThis as { scheduler?: { postTask?: (f: () => void, o: object) => unknown } }).scheduler;
      if (s?.postTask) void s.postTask(busy, { priority: "user-blocking" });
      else setTimeout(busy, 0);
    },
    [later.map((a) => a.origin), BUSY_MS] as [string[], number],
  );
  let go = () => {};
  const held = new Promise<void>((r) => (go = r));
  const names = later.map((a) => a.name);
  await lighthouseHeld(page, (call, args) => (call === "apps.open" && names.includes(String(args.app)) ? held : false));
  const coming = new Promise<void>((done) =>
    page.on("framenavigated", (f) => {
      if (later.some((a) => f.url().startsWith(`${a.origin}/?`))) done();
    }),
  );
  await open(page);
  return { go, coming };
}

/** Where `l` is pressed: read before, as the press is to come at once. */
async function placeOf(l: Locator): Promise<{ x: number; y: number }> {
  const b = (await l.boundingBox())!;
  return { x: b.x + Math.min(20, b.width / 2), y: b.y + b.height / 2 };
}
/** `at` pressed at once: in Chromium by DevTools' Input domain (Playwright's mouse waits on the frames coming), else
 * by Playwright's mouse. */
async function press(page: Page, at: { x: number; y: number }): Promise<void> {
  if (engine() !== "chromium") return page.mouse.click(at.x, at.y);
  const cdp = await page.context().newCDPSession(page);
  const ev = { x: at.x, y: at.y, button: "left" as const, clickCount: 1 };
  await cdp.send("Input.dispatchMouseEvent", { type: "mousePressed", ...ev });
  await cdp.send("Input.dispatchMouseEvent", { type: "mouseReleased", ...ev });
  await cdp.detach();
}
/** The app whose frame has the page's keyboard (null: the page itself). */
const focused = (page: Page) =>
  page.evaluate(
    () => (document.activeElement?.closest(".app-pane, .app-popup") as HTMLElement | null)?.dataset.app ?? null,
  );

test("a row pressed in the list as the places out of sight load keeps the keyboard", async ({ page }) => {
  const { go, coming } = await openHeld(page);
  const at = await placeOf(side(page).locator("#agents .agent:not([data-of-app])").first());
  go();
  await coming;
  await press(page, at);
  await expect.poll(() => focused(page)).toBe("sidebar");
  await settled(page); // (every one of them started)
  await page.waitForTimeout(200);
  expect(await focused(page)).toBe("sidebar");
});

test("the list's New folder box opened as they load stays open, with the keys", async ({ page }) => {
  const { go, coming } = await openHeld(page);
  const at = await placeOf(side(page).locator("#agents-part").getByRole("button", { name: "New folder", exact: true }));
  go();
  await coming;
  await press(page, at);
  const box = side(page).locator("#agents .folder-box");
  await expect(box).toBeFocused();
  await settled(page);
  await page.waitForTimeout(200);
  await expect(box).toBeFocused();
  expect(await focused(page)).toBe("sidebar");
  await page.keyboard.type("Later");
  await expect(box).toHaveValue("Later");
  await page.keyboard.press("Escape"); // (no folder made)
  await expect(box).toHaveCount(0);
});

// (A menu's popup asks the page for the keys again when it has none -- ui.request_focus, popups.ts -- so it kept them
// before the fix too, a moment after; checked all the same.)
test("a row's menu opened as they load stays open, with the keys", async ({ page }) => {
  const { go, coming } = await openHeld(page);
  const row = folderLine(page, GATHERER);
  await row.hover(); // its buttons shown while hovered
  const at = await placeOf(row.locator("button.new-more"));
  go();
  await coming;
  await press(page, at);
  const menu = popupPage(page).locator(".row-menu[role=menu]");
  await expect(menu).toBeVisible();
  await expect.poll(() => focused(page)).toBe("sidebar"); // (its popup's frame: the Sidebar's)
  await settled(page);
  await page.waitForTimeout(200);
  await expect(menu).toBeVisible();
  expect(await focused(page)).toBe("sidebar");
  // (left open: Esc in a popup's frame of another process, which goes as it takes the key, can leave Playwright's press
  // never done -- e2e/test.ts's oneProcess -- and nothing of the home changed)
});

// A tab showing nothing has the Launcher's page in sight, given the keyboard as it comes in sight -- once that page has
// started, if it comes later (new-tab.ts's ntFocus: a frame focused before its page has come has a claim on the
// keyboard that the page makes as it comes); then only where nothing else has had it since (launcherStarted).
/** The page opened with the Launcher's page held till `go()`: placed out of sight, then in sight as a new tab is made. */
async function newTabHeld(page: Page): Promise<() => void> {
  let go = () => {};
  const held = new Promise<void>((r) => (go = r));
  const origin = appOrigin("launcher");
  await page.route(
    (u) => u.origin === origin && u.pathname === "/",
    async (route) => {
      await held;
      await route.continue().catch(() => {});
    },
  );
  await open(page);
  await expect(page.locator(".work > .lay-empty .app-pane[data-app=launcher]")).toHaveCount(1); // placed: its page held
  await page.locator(".lay-tab-add").click(); // a tab showing nothing: the Launcher's frame in sight
  await expect(newTabBox(page)).toBeVisible();
  return go;
}

test("a new tab's Launcher, starting after the tab came, takes no keyboard the reader has put in the list since", async ({
  page,
}) => {
  const go = await newTabHeld(page);
  await side(page).locator("#agents-part").getByRole("button", { name: "New folder", exact: true }).click(); // the keyboard put in the list's box
  const box = side(page).locator("#agents .folder-box");
  await expect(box).toBeFocused();
  go(); // its page comes, and it starts
  await expect(launcher(page).locator("textarea")).toBeVisible();
  await page.waitForTimeout(300);
  await expect(box).toBeFocused();
  expect(await focused(page)).toBe("sidebar");
  await page.keyboard.press("Escape"); // (no folder made)
  await expect(box).toHaveCount(0);
});

test("a new tab's Launcher, starting after the tab came, has the keyboard as it starts where nothing else took it", async ({
  page,
}) => {
  const go = await newTabHeld(page);
  go();
  await expect(launcher(page).locator("textarea")).toBeFocused();
  expect(await focused(page)).toBe("launcher");
});
