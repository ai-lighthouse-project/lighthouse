// The Sidebar's frame made as the page starts (step 11: the list the Sidebar's where the page asks, `?sidebar`): from
// what the last load placed, kept in this browser (its manifest and its instance) -- not once the apps found are read
// and its instance opened. Its calls of the page are answered only once the apps found say it is the app kept; a frame
// kept that is not (another app's origin, another instance) is taken away, and the Sidebar placed as they say.
import type { Page } from "@playwright/test";
import { NOW } from "./home";
import { sideCard } from "./sidebar";
import { panelRouted } from "./panel-as";
import { appOrigin, expect, lighthouseHeld, test } from "./test";

const KEPT = "ag-platform-side-app";
const side = (page: Page) => page.locator("#slot-side > .app-pane[data-app=sidebar] > iframe");
const rows = (page: Page) =>
  page.frameLocator("#slot-side > .app-pane[data-app=sidebar] > iframe").locator("#agents .agent:not([data-of-app])");

/** The page opened with the Sidebar's list, its rows drawn: what it placed kept from now. */
async function openFramed(page: Page) {
  await page.clock.setFixedTime(new Date(NOW * 1000));
  await page.goto("/?sidebar");
  await expect(rows(page).first()).toBeVisible();
  await expect.poll(() => page.evaluate((k) => !!localStorage.getItem(k), KEPT)).toBe(true);
}
/** The apps found (the page's apps.list of none, on its own connection) held from now: what lets them go. */
async function holdApps(page: Page): Promise<() => void> {
  let go = () => {};
  const held = new Promise<void>((r) => (go = r));
  await lighthouseHeld(page, (call, args) => call === "apps.list" && !args.group && held);
  return go;
}

test("the Sidebar's frame is made as the page starts, from what the last load kept, and told nothing till the apps found say it is the Sidebar", async ({
  page,
}) => {
  await openFramed(page);
  const go = await holdApps(page);
  await page.reload();
  await expect(side(page)).toHaveCount(1); // (made before the apps found came)
  await expect(side(page)).toHaveAttribute("src", new RegExp(`^${appOrigin("sidebar")}/`));
  await page.waitForTimeout(400);
  await expect(rows(page)).toHaveCount(0); // (its hello unanswered: not connected, no home)
  go();
  await expect(rows(page).first()).toBeVisible();
  await expect(side(page)).toHaveCount(1); // (the same frame: kept)
});

test("a frame kept that is not the Sidebar's as the apps found have it is taken away unanswered, and the Sidebar placed", async ({
  page,
}) => {
  await openFramed(page);
  // what is kept names another app's origin (the Notepad's), as what another home's platform on this port kept would
  const other = appOrigin("notepad");
  await page.evaluate(
    ([k, o]) => {
      const kept = JSON.parse(localStorage.getItem(k)!);
      kept.app.origin = o;
      localStorage.setItem(k, JSON.stringify(kept));
    },
    [KEPT, other],
  );
  // what the Notepad's panel posted the page, and what the page posted it (heard in its frame: an init script runs in
  // every frame)
  const heard: string[] = [];
  await page.exposeBinding("__heard", (_source, said: string) => void heard.push(said));
  await page.addInitScript((o) => {
    const tell = (said: string) => (window as unknown as { __heard: (s: string) => void }).__heard(said);
    if (location.origin === o)
      addEventListener("message", (ev) => ev.source === parent && tell(`to it: ${JSON.stringify(ev.data)}`));
    else if (window === top)
      addEventListener("message", (ev) => ev.origin === o && tell(`from it: ${(ev.data as { op?: string })?.op}`));
  }, other);
  const go = await holdApps(page);
  await page.reload();
  await expect(side(page)).toHaveAttribute("src", new RegExp(`^${other}/`));
  await expect.poll(() => heard).toContain("from it: _hello");
  await page.waitForTimeout(400);
  go();
  await expect(side(page)).toHaveAttribute("src", new RegExp(`^${appOrigin("sidebar")}/`));
  await expect(rows(page).first()).toBeVisible();
  // the Notepad's panel was never answered: its hello, nor anything else the page has for a panel
  expect(heard.filter((h) => h.startsWith("to it"))).toEqual([]);
  await expect
    .poll(() => page.evaluate((k) => JSON.parse(localStorage.getItem(k)!).app.origin, KEPT))
    .toBe(appOrigin("sidebar"));
});

test("a home that comes before the Sidebar's script has run is drawn, as its script runs", async ({ page }) => {
  // the panel's head asks the home as its script loads (index.html): its script held till the home has come to the
  // frame, as on a loaded machine, where the home can come first -- taken before the list had what it reads, it drew
  // nothing till the home next changed
  const sidebar = await panelRouted(page, "sidebar");
  sidebar.change.push((home) => home); // (each home handed the frame kept: sidebar.homes)
  sidebar.still = true; // (and none after the first: no later change draws the list in its place)
  const script = new RegExp(`^${appOrigin("sidebar")}/assets/index-[^/]*\\.js$`);
  let held = false;
  await page.route(script, async (route) => {
    if (!held) {
      held = true;
      await expect.poll(() => sidebar.homes.length, { timeout: 15_000 }).toBeGreaterThan(0);
      await new Promise((r) => setTimeout(r, 300)); // (handed on to the frame: in its head's hands)
    }
    await route.continue().catch(() => {});
  });
  await page.clock.setFixedTime(new Date(NOW * 1000));
  await page.goto("/");
  await expect(rows(page).first()).toBeVisible();
  expect(held).toBe(true);
});

test("a frame kept bound to another instance is put anew bound to the one opened now", async ({ page }) => {
  await openFramed(page);
  const id = await page.evaluate((k) => JSON.parse(localStorage.getItem(k)!).instance.id as string, KEPT);
  await page.evaluate((k) => {
    const kept = JSON.parse(localStorage.getItem(k)!);
    kept.instance.id = "0000000000000000";
    localStorage.setItem(k, JSON.stringify(kept));
  }, KEPT);
  await page.reload();
  await expect(side(page)).toHaveAttribute("src", new RegExp(`[?&]instance=${id}(&|$)`));
  await expect(side(page)).toHaveCount(1);
  await expect(rows(page).first()).toBeVisible();
});

test("the rail and the hover card come in chunks of their own: folded as the page starts, the rail drawn; the card a popup's", async ({
  page,
}) => {
  await openFramed(page);
  const frame = page.frameLocator("#slot-side > .app-pane[data-app=sidebar] > iframe");
  await frame.locator(".lb-fold:visible").first().click();
  await expect(frame.locator("#rail .r-actor").first()).toBeVisible();
  await page.reload(); // (folded still: the rail the first draw, its chunk loaded first)
  await expect(frame.locator("#rail .r-actor").first()).toBeVisible();
  await frame.locator(".lb-fold:visible").first().click();
  await expect(rows(page).first()).toBeVisible();
  await rows(page).first().hover(); // the card: a popup's page of its own, its chunk the card's
  await expect(sideCard(page)).toBeVisible();
});
