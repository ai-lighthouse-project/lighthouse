// A SCREEN TAB AS THE PAGE READS IT AGAIN: one of a task the home lacks is never emptied (features/layout/facts.ts's
// taskKeysNow) -- a page reading a home it can't read right takes its tasks for gone (step 35's untie: a page of before,
// meeting the converted list, emptied every task's tab it had shown, and they went) -- and once the home has the task
// again, the tab shows it, its face too; a page whose platform restarted on another page script keeps nothing of its
// layout from then on, and asks to be reloaded (features/update/stale.ts); and a tab's box of an app has its mark after a
// reload, its group's apps taken from the page's home (work-area.ts's appsFor: not waiting on a read), whatever the tab
// shown. An app the home says is closed is no box of a tab's (remember.ts's keysNow, group-apps.ts's appClosed): one
// closed while no page showed it, or one the platform took out of a task closed (the list's `left`, step 44) -- kept, it
// drew as an empty box named "An app", and its tab's map as one box for each key.
import type { Page, WebSocketRoute } from "@playwright/test";
import { expect, lighthouseHeld, homeAs, isPageOwn, test } from "./test";
import { CLAUDE, CODEX, GATHERER, open } from "./home";
import { addNotepad } from "./task-home";
import { side } from "./sidebar";

const row = (page: Page, text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");
const notes = (page: Page) => page.locator("#top-row > .app-pane[data-app=notepad]");
/** Each tab's tasks, as the page keeps them in this browser. */
const kept = (page: Page): Promise<string[][]> =>
  page.evaluate(() =>
    (JSON.parse(localStorage.getItem("ag-platform-layout") || '{"tabs":[]}').tabs as { tasks: string[] }[]).map(
      (t) => t.tasks,
    ),
  );
type Loose = Record<string, unknown>;
/** The home without its tasks: no task's node, none of its items filed in one -- read as the newest tree the page has
 * (`now` ahead: the trees the apps' reads bring with them, core/model/home-read.ts's newerTree, older). */
function withoutTasks(home: Loose): Loose {
  const nodes = (home.nodes as { id: string; kind?: string }[] | undefined) || [];
  const items = (home.items as Record<string, string> | undefined) || {};
  return {
    ...home,
    now: Number(home.now || 0) + 3600,
    nodes: nodes.filter((n) => n.kind !== "task" && !String(n.id).startsWith("task:")),
    items: Object.fromEntries(Object.entries(items).filter(([, at]) => !String(at).startsWith("task:"))),
  };
}

test("a tab of a task the home lacks is kept, not emptied; the task back, it shows it, its face too", async ({
  page,
}) => {
  let lacks = false;
  const homes = await homeAs(page, (home) => (lacks ? withoutTasks(home) : home));
  await open(page);
  await row(page, CLAUDE).click();
  await addNotepad(page, row(page, CLAUDE)); // Claude and a Notepad: a task, in tab 1
  await expect(notes(page)).toHaveCount(1);
  await row(page, CODEX).click(); // tab 2: tab 1 left, what its task held noted
  await expect(tabs(page)).toHaveCount(2);
  await expect.poll(async () => /^t\d+$/.test(((await kept(page))[0]?.[0] || "").split("\u0000")[1] || "")).toBe(true);
  const task = (await kept(page))[0][0];
  lacks = true; // the home read as one without its tasks
  homes.again();
  await expect(tabs(page).nth(0)).toHaveAttribute("title", /^A task/); // (the page's own read: its task unknown)
  await page.locator(".lay-tab-add").click(); // a third tab: the layout kept as the page reads it now
  await expect(tabs(page)).toHaveCount(3);
  await expect.poll(async () => (await kept(page)).length).toBe(3);
  expect((await kept(page))[0]).toEqual([task]); // tab 1 still its task's: not emptied
  lacks = false; // the home as it is: the page loaded again
  await page.reload();
  await expect(tabs(page)).toHaveCount(3);
  expect((await kept(page))[0]).toEqual([task]);
  await expect(tabs(page).nth(0).locator(".lay-mcell img")).toHaveCount(1); // Claude's face, its task's lead
});

test("a page whose platform restarted on another page script keeps nothing of its layout, and asks to reload", async ({
  page,
}) => {
  const sockets: WebSocketRoute[] = [];
  await page.routeWebSocket(isPageOwn, (ws) => {
    sockets.push(ws);
    ws.connectToServer(); // (passed through as it is)
  });
  await open(page);
  await row(page, CLAUDE).click();
  await row(page, CODEX).click(); // two tabs, kept
  await expect(tabs(page)).toHaveCount(2);
  await expect.poll(async () => (await kept(page)).length).toBe(2);
  const before = await page.evaluate(() => localStorage.getItem("ag-platform-layout"));
  // the platform restarted on new code: its page loads another script, and the page's connection goes, then comes back
  const base = new URL(page.url());
  await page.route(
    (u) => u.origin === base.origin && u.pathname === "/",
    async (route) => {
      const was = await route.fetch();
      const body = (await was.text()).replace(
        /(<script[^>]*type="module"[^>]*src=")[^"]+"/,
        '$1/assets/index-newer.js"',
      );
      await route.fulfill({ response: was, body });
    },
  );
  for (const ws of sockets.splice(0)) await ws.close();
  const card = page.locator("#update-stale");
  await expect(card).toBeVisible(); // the logo's menu, open on the update card
  await expect(card).toContainText("Lighthouse was updated");
  await expect(card.getByRole("button", { name: "Reload" })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.locator(".lay-tab-add").click(); // a change of the tabs: shown, not kept
  await expect(tabs(page)).toHaveCount(3);
  await page.waitForTimeout(500);
  expect(await page.evaluate(() => localStorage.getItem("ag-platform-layout"))).toBe(before);
  await page.unroute((u) => u.origin === base.origin && u.pathname === "/");
});

test("a tab of an app has its mark after a reload, its group's apps not read yet (another tab shown)", async ({
  page,
  request,
}) => {
  const r = await request.post("/api/apps/open", { data: { app: "scribe", gatherer: GATHERER, folder: "/w/marked" } });
  expect(r.ok()).toBe(true);
  await open(page);
  await side(page).getByRole("button", { name: "Open Scribe", exact: true }).click(); // a tab of the app alone
  await expect(page.locator("#top-row > .app-pane[data-app=scribe]")).toBeVisible();
  const mark = tabs(page).nth(0).locator(".lay-mcell.app img");
  await expect(mark).toHaveAttribute("src", "/apps/mark/scribe.svg");
  await page.locator(".lay-tab-add").click(); // a new tab, shown: nothing of the app's group in sight
  await expect(tabs(page)).toHaveCount(2);
  // the page's reads of the group's apps held back from here (each answered only after 30 s): its mark comes all the
  // same, from the page's home (its open instances)
  await lighthouseHeld(page, (call, args) => (call === "apps.list" && args.group === GATHERER ? 30_000 : false));
  await page.reload();
  await expect(tabs(page)).toHaveCount(2);
  await expect(tabs(page).nth(1)).toHaveAttribute("aria-selected", "true");
  await expect(mark).toHaveAttribute("src", "/apps/mark/scribe.svg");
});

/** The task of tab 1 -- Claude and a Notepad -- left for a tab 2 (Codex), so its map is kept: its key. */
async function taskInTab(page: Page): Promise<string> {
  await open(page);
  await row(page, CLAUDE).click();
  await addNotepad(page, row(page, CLAUDE));
  await expect(notes(page)).toHaveCount(1);
  await row(page, CODEX).click();
  await expect(tabs(page)).toHaveCount(2);
  await expect.poll(async () => /^t\d+$/.test(((await kept(page))[0]?.[0] || "").split("\u0000")[1] || "")).toBe(true);
  return (await kept(page))[0][0];
}
/** The layout kept again (a third tab added: the store's keys written as the page reads them) -> tab 1's tasks. */
async function tabOneKept(page: Page): Promise<string[]> {
  await page.locator(".lay-tab-add").click();
  await expect(tabs(page)).toHaveCount(3);
  await expect.poll(async () => (await kept(page)).length).toBe(3);
  return (await kept(page))[0];
}
const CLOSED = "app:feedfacefeedface"; // an instance the home does not have open: closed
/** Tab 1's map drawn -- Claude's pane and the Notepad's panel, as kept -- with no box of an app it does not know ("An
 * app", empty: the closed one's). */
async function expectNoEmptyBox(page: Page): Promise<void> {
  const cells = tabs(page).nth(0).locator(".lay-mcell");
  await expect(cells).toHaveCount(2);
  await expect(cells.locator("img")).toHaveCount(1); // (Claude's face)
  await expect(tabs(page).nth(0).locator('.lay-mcell[title^="An app"]')).toHaveCount(0);
}

test("a tab's box of an app closed while no page showed it goes; the tab keeps its task", async ({ page }) => {
  const task = await taskInTab(page);
  // tab 1 kept with the closed app's key too, as a page that showed it before it closed left it
  await page.evaluate(
    ([key]) => {
      const l = JSON.parse(localStorage.getItem("ag-platform-layout") || "{}");
      l.tabs[0].tasks.push(key);
      localStorage.setItem("ag-platform-layout", JSON.stringify(l));
    },
    [`${GATHERER}\u0000${CLOSED}`],
  );
  await page.reload();
  await expect(tabs(page)).toHaveCount(2);
  await expectNoEmptyBox(page);
  expect(await tabOneKept(page)).toEqual([task]);
});

test("an app the platform took out of a task closed is no box of the task's tab", async ({ page }) => {
  let n = "";
  await homeAs(page, (home) => (n ? { ...home, left: { [n]: [CLOSED] } } : home));
  const task = await taskInTab(page);
  n = task.split("\u0000")[1].slice(1); // (the home read from now on: tasks_left with the closed app)
  await page.reload();
  await expect(tabs(page)).toHaveCount(2);
  await expectNoEmptyBox(page);
  expect(await tabOneKept(page)).toEqual([task]);
});
