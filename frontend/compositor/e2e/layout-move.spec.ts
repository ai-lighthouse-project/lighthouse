// A task's panels moved (features/layout/): a pane dragged by its head (a pane's head put in its Chat bar: its grip)
// onto a side of another panel of its task -- the two then side by side, or one over the other -- or onto its middle,
// the two swapped; or moved from its head's menu (an app's panel, which has no head: by the handle over its corner). Each task's arrangement kept in this browser: as it was when
// the task is opened again, or the page loaded again. Each task shown a block of its own, its panels together.
import type { Locator, Page } from "@playwright/test";
import { listViews } from "@lighthouse/ui/home/list";
import { chat, expect, lighthouseHeld, lighthouseRouted, oneProcess, paneChat, panelMenu, test } from "./test";
import { CLAUDE, CODEX, open } from "./home";
import { addNotepad, taskHome } from "./task-home";
import { side } from "./sidebar";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

const beside = process.platform === "darwin" ? "Meta" : "Control";
const box = async (l: Locator) => (await l.boundingBox())!;
// a drag from `from` (a point of it) to a point of `to` -- its left quarter, its middle -- moved in steps, so the page
// sees the drag go over it
async function drag(page: Page, from: { x: number; y: number }, to: { x: number; y: number }) {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + 10, from.y + 10, { steps: 3 });
  await page.mouse.move(to.x, to.y, { steps: 8 });
  await page.mouse.up();
}
const middle = (b: { x: number; y: number; width: number; height: number }) => ({
  x: b.x + b.width / 2,
  y: b.y + b.height / 2,
});
const leftOf = (b: { x: number; y: number; width: number; height: number }) => ({
  x: b.x + b.width * 0.1,
  y: b.y + b.height / 2,
});

// Claude and a Notepad, one task: Notepad above Claude's pane -- its head put in its Chat bar (the page's stream live, its
// turns shown), the grip there
async function claudeAndNotepad(page: Page) {
  await open(page);
  const claude = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE });
  await claude.click();
  await addNotepad(page, claude);
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  await expect(notes).toHaveCount(1);
  return { claude, notes, here: page.locator("#pane-here") };
}

test("a pane dragged by its grip onto the left of its task's app: the two side by side, kept so", async ({ page }) => {
  const { claude, notes, here } = await claudeAndNotepad(page);
  const n = await box(notes);
  expect((await box(here)).y).toBeGreaterThan(n.y + n.height - 1); // at first: under it
  await drag(page, middle(await box(paneChat(here).locator(".fl-grip"))), leftOf(n));
  const sideBySide = async () => {
    const [h, a] = [await box(here), await box(notes)];
    return h.x + h.width <= a.x + 1 && Math.abs(h.y - a.y) < 1 && Math.abs(h.height - a.height) < 1;
  };
  await expect.poll(sideBySide).toBe(true);
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX }).click(); // another task, then back: as it was left
  await expect(notes).toHaveCount(0);
  await claude.click();
  await expect(notes).toHaveCount(1);
  await expect.poll(sideBySide).toBe(true);
  await page.reload(); // kept in this browser
  await claude.click();
  await expect(notes).toHaveCount(1);
  await expect.poll(sideBySide).toBe(true);
});

test("an app's panel dragged by its handle onto the chat's middle: the two swapped", async ({ page }) => {
  const { notes, here } = await claudeAndNotepad(page);
  await drag(page, middle(await box(notes.locator(".app-grip"))), middle(await box(here))); // Notepad's handle
  await expect.poll(async () => (await box(here)).y < (await box(notes)).y).toBe(true); // the chat above, Notepad under it
});

test("a panel dropped on another's middle takes its place, and the other its own", async ({ page }) => {
  const { notes, here } = await claudeAndNotepad(page);
  await drag(page, middle(await box(paneChat(here).locator(".fl-grip"))), middle(await box(notes))); // the chat's grip
  await expect.poll(async () => (await box(here)).y < (await box(notes)).y).toBe(true); // the chat above, Notepad under it
});

test("a panel moved from its menu: along a side of its task, or in another's place", async ({ page }) => {
  const { notes, here } = await claudeAndNotepad(page);
  await expect(notes.locator(".app-top, .app-head")).toHaveCount(0); // no head of its own: its row's menu
  const appMenu = await panelMenu(page, notes);
  await expect(appMenu).toHaveAttribute("aria-label", "Move Notepad");
  await expect(appMenu.getByRole("menuitem")).toHaveText([
    /To the left/,
    /To the right/,
    /To the top/,
    /To the bottom/,
    /^⇄Swap with Parser fixes/,
    /To a new tab of this task/,
    /Close panel/,
  ]);
  await appMenu.getByRole("menuitem", { name: "To the right" }).click();
  await expect(appMenu).toHaveCount(0);
  await page.mouse.move(0, 0);
  const menu = page.locator(".row-menu[role=menu][aria-label='Move this panel']");
  await expect.poll(async () => (await box(notes)).x > (await box(here)).x).toBe(true);
  expect(Math.abs((await box(notes)).y - (await box(here)).y)).toBeLessThan(1);
  await chat(page).locator(".fl-grip").click({ button: "right" }); // the chat's grip: the same menu
  await menu.getByRole("menuitem", { name: /Swap with Notepad/ }).click();
  await expect.poll(async () => (await box(notes)).x < (await box(here)).x).toBe(true);
});

test("a pane's head dragged: the pane moved over the page", async ({ page }) => {
  await taskHome(page, true); // the two actors one task: side by side
  await open(page);
  await side(page).locator("#agents .agent.task").click();
  const panes = page.locator("#panes > .pane");
  await expect(panes).toHaveCount(2);
  const other = panes.nth(1);
  const who = paneChat(other).locator(".pane-who"); // its head, in its frame (Chat's panel): whose, once told it is beside
  await expect(who).toBeVisible();
  const head = await box(who);
  const here = await box(page.locator("#pane-here"));
  await drag(page, { x: head.x + 30, y: head.y + head.height / 2 }, { x: here.x + here.width / 2, y: here.y + 40 }); // its top
  await expect
    .poll(async () => {
      const [a, b] = [await box(page.locator("#pane-here")), await box(other)];
      return b.y + b.height <= a.y + 1 && Math.abs(a.x - b.x) < 1; // the pane beside now above, as wide
    })
    .toBe(true);
});

test("a task opened beside another is a block of its own: its panels together, none of its dropped into the other's", async ({
  page,
}) => {
  const { notes, here } = await claudeAndNotepad(page);
  await side(page)
    .locator("#agents .agent:not([data-of-app])", { hasText: CODEX })
    .click({ modifiers: [beside] });
  const other = page.locator("#panes > .pane").nth(1);
  await expect(other).toHaveCount(1);
  const [n, h, o] = [await box(notes), await box(here), await box(other)];
  expect(o.x).toBeGreaterThanOrEqual(Math.max(n.x + n.width, h.x + h.width) - 1); // right of Claude's whole task
  const top = (await box(page.locator(".lay-strip"))).y; // Claude's task's top: its strip, over its panels
  expect(o.y).toBe(top); // the whole height
  expect(o.height).toBeCloseTo(h.y + h.height - top, 0);
  // Codex's grip right-clicked (its head in its Chat bar, an app shown): no other panel of its task shown, nowhere to go
  const grip = await box(paneChat(other).locator(".fl-grip"));
  await page.mouse.click(grip.x + grip.width / 2, grip.y + grip.height / 2, { button: "right" });
  await expect(page.locator(".row-menu[aria-label='Move this panel']")).toHaveCount(0);
});

test("a task's arrangement, the first time it shows, is made from the widths an older page kept for it", async ({
  page,
}) => {
  await taskHome(page, true);
  const home = await (await page.request.get("/api/home")).json();
  const t = listViews(home).tasks;
  const [a, b] = Object.keys(t.tasked).filter((k) => !k.startsWith("app:")); // (its actors: its Pair has no panel)
  const id = t.tasked[a];
  await page.addInitScript(
    ([key, a, b]) => {
      if (localStorage.getItem("ag-platform-task-trees")) return;
      const old = {
        actors: [a, b],
        focus: a,
        apps: [],
        views: {},
        sizes: { [a]: 0.5, [b]: 1.5 },
        min: false,
        topH: null,
        at: 1,
      };
      localStorage.setItem("ag-platform-task-layouts-2", JSON.stringify({ [key]: old }));
    },
    [`demo\u0000t${id}`, a, b],
  );
  await open(page);
  await side(page).locator("#agents .agent.task").click();
  const panes = page.locator("#panes > .pane");
  await expect(panes).toHaveCount(2);
  const ratio = async () => {
    const [x, y] = [(await box(panes.nth(0))).width, (await box(panes.nth(1))).width];
    return Math.round(Math.max(x, y) / Math.min(x, y)); // one three times as wide as the other
  };
  await expect.poll(ratio).toBe(3);
});

test("the apps' panels kept in this browser all come back, the page loaded again before its home has come", async ({
  page,
}) => {
  await taskHome(page, false);
  const routed = await lighthouseRouted(page); // (the page's own connection: the Notepad's word followed on it)
  await open(page);
  const claude = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE });
  await claude.click();
  await addNotepad(page, claude);
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  await expect(notes).toHaveCount(1);
  // its instance's word followed before the reload (apps.watch, on the page's connection)
  await expect.poll(() => [...routed.open.values()].some((s) => s.call === "apps.watch")).toBe(true);
  // the home held back: the apps known first, their panels opened again before any task is
  await lighthouseHeld(page, (call) => call === "home.watch" && 1500); // (on the page's connection: its follow's)
  await page.reload();
  await expect(notes).toHaveCount(1);
  await expect(side(page).locator("#agents")).toContainText(CLAUDE);
  await expect(notes.frameLocator("iframe").locator("body[data-ready='1']")).toHaveCount(1);
});

test("the apps' panels kept in this browser all come back, the page loaded again with its home before the apps", async ({
  page,
}) => {
  const { notes } = await claudeAndNotepad(page);
  // the apps found held back till the home has come and its tab is shown: the group's apps asked of the list then, read
  // once the apps found are -- not taken for none
  let release: () => void = () => {};
  const held = new Promise<void>((done) => (release = done));
  await lighthouseHeld(page, (call, args) => call === "apps.list" && !args.group && held); // (the page's, on its connection)
  await page.reload();
  await expect(page.locator("#pane-here")).toBeVisible(); // (the list an app too, the Sidebar's: drawn once the apps found are read)
  release();
  await expect(side(page).locator("#agents")).toContainText(CLAUDE);
  await expect(notes).toHaveCount(1);
  await expect(notes.frameLocator("iframe").locator("body[data-ready='1']")).toHaveCount(1);
});
