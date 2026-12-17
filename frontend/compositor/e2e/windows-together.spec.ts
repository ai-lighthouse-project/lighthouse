// THE APP'S WINDOWS TOGETHER (DESIGN.md, step 29.3: features/layout/windows.ts). In the desktop app -- played here:
// e2e/desktop-windows.ts, the test carrying what one window says to another, as the app does -- each window of a
// platform's tells what it holds (the tasks in its tabs, the items it shows), and a click on something another window
// holds goes there: that window shown it, nothing here. Another's click comes here as a click on its row would. What
// wants the reader pops up only from the window in front (`quiet` in the others). A tab of another window dropped on
// this one's tabs' bar is put there, shown, and closed where it came from; the only tab of a window of its own taken so,
// that window closes.
import type { Page } from "@playwright/test";
import { closePanel, expect, lighthouseHeld, oneProcess, test } from "./test";
import { CLAUDE, CODEX, GATHERER, open } from "./home";
import { addNotepad } from "./task-home";
import { side } from "./sidebar";
import { desktopWindows, windowPage } from "./desktop-windows";

oneProcess();

const CODEX_CHANNEL = "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b";
const SEP = "\u0000";
const codexTask = `${GATHERER}${SEP}${CODEX_CHANNEL}`;
const codexSpec = { kind: "item", group: GATHERER, item: CODEX_CHANNEL, task: codexTask, name: CODEX };
const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");
const row = (page: Page, name: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: name });
const selected = (page: Page) =>
  side(page).locator("#agents .agent:not([data-of-app]):has(> .a-main[aria-current=true])");
const corner = (page: Page) => page.frameLocator("#slot-corner iframe");

test("what a window holds told; a click on what another holds goes there, nothing here; another's click shown here", async ({
  page,
}) => {
  const app = await desktopWindows(page);
  await open(page);
  await row(page, CLAUDE).click();
  await expect(selected(page)).toContainText(CLAUDE);
  await expect.poll(async () => (await app.holds())?.items.length ?? 0).toBe(1);
  const mine = (await app.holds())!;
  expect(mine.tasks).toHaveLength(1);
  expect(mine.items[0].startsWith(`${GATHERER}${SEP}`)).toBe(true);
  // another window, showing Codex: what it holds, carried here
  const { page: other, app: otherApp } = await windowPage(page, codexSpec);
  await expect.poll(async () => (await otherApp.holds())?.items ?? []).toEqual([codexTask]);
  await app.elsewhere((await otherApp.holds())!);
  // Claude's row clicked, held here only: shown here as ever, no window asked; then Codex's: that window asked to show
  // it, nothing opened here. (A row's click reaches the page a moment after it is made, over the Sidebar's frame's
  // connection -- the clicks in order: Claude's handled by the time Codex's has asked, not left to land after the
  // other window's click below and show Claude again.)
  await row(page, CLAUDE).click();
  await row(page, CODEX).click();
  await expect.poll(() => app.said()).toContain(`go ${codexTask} ${GATHERER} ${CODEX_CHANNEL}`);
  await page.waitForTimeout(300);
  await expect(selected(page)).toContainText(CLAUDE);
  await expect(tabs(page)).toHaveCount(1);
  expect((await app.said()).filter((s) => s.startsWith("go "))).toHaveLength(1);
  // the other window asked to show Codex here (its click): shown here, whatever the others hold
  await app.go(GATHERER, CODEX_CHANNEL);
  await expect(selected(page)).toContainText(CODEX);
  expect((await app.said()).filter((s) => s.startsWith("go "))).toHaveLength(1);
  await other.close();
});

/** How late the page's own home comes in the test below: longer than any wait of its (each expect's 4 s). */
const HOME_LATE_MS = 9000;

test("a row clicked before the page's home came, a tab dropped while the click read it: the tab shown with its task, the click going nowhere", async ({
  page,
}) => {
  // (the page's own home late, as a loaded machine has it -- the list's, the Sidebar's own, come first -- and the
  // click's own read of it (home.read: the actor not known to the page yet) a second late: the drop comes meanwhile)
  const app = await desktopWindows(page);
  await lighthouseHeld(page, (call) => (call === "home.watch" ? HOME_LATE_MS : call === "home.read" && 1000));
  await open(page);
  await row(page, CLAUDE).click();
  await dropTab(page, { id: "tx", tasks: [codexTask] });
  // the dropped tab's task entered once the click's read brought its group -- not only when the page's home comes --
  // and the click, done after the reader went to that tab, not shown in it
  await expect(selected(page)).toContainText(CODEX, { timeout: 4000 });
  await expect(tabs(page).last()).toHaveAttribute("aria-selected", "true");
  await expect.poll(() => app.said(), { timeout: 4000 }).toContain("in tx");
  await page.waitForTimeout(HOME_LATE_MS); // (the page's own home come by now: still so)
  await expect(selected(page)).toContainText(CODEX);
});

test("what wants the reader pops up only from the window in front: nothing from one another is in front of", async ({
  page,
}) => {
  const app = await desktopWindows(page);
  await open(page);
  await row(page, CLAUDE).click();
  await addNotepad(page, row(page, CLAUDE));
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  await expect(notes).toHaveCount(1);
  const src = (await notes.locator("iframe").getAttribute("src")) || "";
  const instance = new URL(src).searchParams.get("instance") || "";
  await closePanel(page, notes); // (its panel not in front of the reader: its notifications pop up)
  await expect(corner(page).locator("body[data-ready='1']")).toHaveCount(1);
  const notify = async (title: string) => {
    const r = await page.request.post("/api/apps/notify", {
      data: { app: "notepad", gatherer: GATHERER, instance, title, show: ["ag"] },
    });
    expect(r.status()).toBe(200);
  };
  await app.front({ here: false, other: true }); // another window of the app's in front
  await notify("Build passed");
  await page.waitForTimeout(800);
  await expect(corner(page).locator(".pop")).toHaveCount(0);
  await app.front({ here: true, other: false }); // this one in front
  await notify("Tests failed");
  await expect(corner(page).locator(".pop")).toHaveCount(1);
  await expect(corner(page).locator(".pop")).toContainText("Tests failed");
});

/** A tab of another window's -- its id, its tasks, their records -- dropped on this page's tabs' bar near its end. */
async function dropTab(page: Page, tab: { id: string; tasks: string[] }) {
  await page.evaluate((t) => {
    const layout = JSON.stringify({
      tab: { id: t.id, name: "", tasks: t.tasks, screen: null, focus: t.tasks[0] ?? null },
      tasks: {},
    });
    const carried = JSON.stringify({ origin: location.origin, spec: { kind: "tab", tab: t.id, layout } });
    const bar = document.querySelector(".lay-tabs .lay-tab-list")!;
    const r = bar.getBoundingClientRect();
    const dt = new DataTransfer();
    dt.setData("application/x-lighthouse-window-tab", carried);
    const at = {
      clientX: r.right - 2,
      clientY: r.top + r.height / 2,
      bubbles: true,
      cancelable: true,
      dataTransfer: dt,
    };
    for (const type of ["dragenter", "dragover", "drop"]) bar.dispatchEvent(new DragEvent(type, at));
  }, tab);
}

test("a tab of another window dropped on the bar: put there and shown, the window it came from told", async ({
  page,
}) => {
  const app = await desktopWindows(page);
  await open(page);
  await row(page, CLAUDE).click();
  // (the click's own effect waited for -- Claude shown here, as the page tells the app what it holds: the page's own
  // home may come after the list's, its first tab empty till then, and a tab dropped on an empty one takes its place)
  await expect.poll(async () => (await app.holds())?.items.length ?? 0).toBe(1);
  await expect(tabs(page)).toHaveCount(1);
  await dropTab(page, { id: "tx", tasks: [codexTask] });
  await expect(tabs(page)).toHaveCount(2);
  await expect(tabs(page).nth(1)).toHaveAttribute("aria-selected", "true");
  await expect(selected(page)).toContainText(CODEX);
  await expect.poll(() => app.said()).toEqual(expect.arrayContaining(["over true", "over false", "in tx"]));
  // ...not from another platform's page
  await page.evaluate(() => {
    const bar = document.querySelector(".lay-tabs .lay-tab-list")!;
    const dt = new DataTransfer();
    dt.setData("application/x-lighthouse-window-tab", JSON.stringify({ origin: "http://elsewhere:1", spec: {} }));
    for (const type of ["dragover", "drop"])
      bar.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer: dt }));
  });
  await page.waitForTimeout(300);
  await expect(tabs(page)).toHaveCount(2);
});

test("a tab taken by another window's bar: closed here -- the only one of a window of its own, that window closed", async ({
  page,
}) => {
  const app = await desktopWindows(page);
  await open(page);
  await row(page, CLAUDE).click();
  await row(page, CODEX).click();
  await expect(tabs(page)).toHaveCount(2);
  const first = (await tabs(page).nth(0).getAttribute("data-id"))!;
  await app.tabTaken(first);
  await expect(tabs(page)).toHaveCount(1);
  await expect(selected(page)).toContainText(CODEX);
  // a window of its own's only tab
  const { page: own, app: ownApp } = await windowPage(page, codexSpec);
  await expect(tabs(own)).toHaveCount(1);
  await ownApp.tabTaken((await tabs(own).nth(0).getAttribute("data-id"))!);
  await expect.poll(() => own.evaluate(() => (window as unknown as { __closed: number }).__closed)).toBe(1);
});
