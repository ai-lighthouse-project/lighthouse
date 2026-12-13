import { useAppStartGroup } from "./app-home";
// What an app adds to the shared screen without a panel (protocol 1.4; the interface's README, "Contributions"), drawn
// by the page at its own points -- the command palette, the top bar's status, a tab's menu, a panel frame's menu -- and
// the Sidebar's: an actor row's menu and badges in the list, a task's menu; each command run in the app's own process,
// given what it was picked on alone. The test app is Beacon (tests/platform_apps/beacon/), on the platform's own
// platform (playwright.config.ts's "platform" projects).
import type { FrameLocator, Locator, Page } from "@playwright/test";
import { CLAUDE, open, GATHERER } from "./home";
import { openSettings, settings } from "./settings-app";
import { chat, expect, openApp, test } from "./test";
import { cardOf, withAgents } from "./task-home";
import { popupPage, side, openAppsMenu } from "./sidebar";

const MAC = process.platform === "darwin";
const paletteKey = MAC ? "Meta+Shift+Space" : "Control+Shift+Space";
const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";

/** Beacon's panel opened from the gatherer's menu. */
async function openBeacon(page: Page): Promise<{ pane: Locator; panel: FrameLocator }> {
  await openAppsMenu(page);
  await popupPage(page)
    .getByRole("menuitem")
    .filter({ has: popupPage(page).locator(".nm", { hasText: /^Beacon$/ }) })
    .click();
  const pane = page.locator("#top-row > .app-pane[data-app=beacon]").last();
  await expect(pane).toHaveCount(1);
  const panel = pane.frameLocator("iframe");
  await expect(panel.locator("body[data-ready='1']")).toHaveCount(1);
  return { pane, panel };
}
const actorRow = (page: Page, name: string) =>
  side(page).locator("#agents .agent:not([data-of-app])").filter({ hasText: name }).first();

test.beforeEach(async ({ page }) => {
  await useAppStartGroup(page);
});

test("the command palette lists every command an app puts there, and runs the one picked; its status item too", async ({
  page,
}) => {
  await open(page);
  await expect(page.locator("#top-status .top-palette")).toBeVisible(); // (an app lists a command there)
  const item = page.locator("#top-status .top-item[data-app=beacon]");
  // (none set, none shown; Beacon's count is its backend's, kept across this platform's tests)
  await side(page)
    .locator("#agents")
    .click({ position: { x: 4, y: 4 } }); // (the keys the page's)
  await page.keyboard.press(paletteKey);
  const palette = page.getByRole("dialog", { name: "Commands" });
  await expect(palette).toBeVisible();
  const titles = palette.locator(".palette-title");
  await expect(titles).toContainText(["Tidy the beacon"]);
  await expect(titles.filter({ hasText: "Note this actor" })).toHaveCount(0); // a menu's alone
  await palette.getByRole("combobox").fill("tidy bea");
  await expect(titles).toHaveText(["Tidy the beacon"]);
  await page.keyboard.press("Enter");
  await expect(palette).toHaveCount(0);
  await expect(item).toHaveText(/^tidied \d+$/);
  await expect(item).toHaveAttribute("title", "Beacon · Beacon's count\nlast on palette");
  const n = Number(((await item.textContent()) || "").split(" ")[1]);
  await item.click(); // its command: run on it
  await expect(item).toHaveText(`tidied ${n + 1}`);
  await expect(item).toHaveAttribute("title", /last on status/);
  // Esc closes it, and the top bar's button opens it
  await page.locator("#top-status .top-palette").click();
  await expect(palette).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(palette).toHaveCount(0);
});

test("an agent's menu in the list offers an app's command for it, run on that agent alone; its badge drawn", async ({
  page,
}) => {
  await open(page);
  const { panel } = await openBeacon(page); // (its instance in the group: where the badge is set)
  const row = actorRow(page, CLAUDE);
  await row.hover();
  await row.locator(".row-more").click();
  const menu = popupPage(page).getByRole("menu", { name: /Apps' commands/ });
  await menu.getByRole("menuitem", { name: /Note this actor/ }).click();
  await expect(row.locator(".c-badge[data-app=beacon]")).toHaveText("noted");
  await expect(row.locator(".c-badge[data-app=beacon]")).toHaveAttribute(
    "title",
    "Beacon · Noted by Beacon\nBeacon noted it",
  );
  await expect(panel.locator("#log li").last()).toHaveText(
    `note_actor on actor.row: {"point":"actor.row","channel":"${CLAUDE_CHANNEL}","group":"demo"}`,
  );
});

test("a task's menu in the list offers an app's command for it, run on that task alone", async ({ page }) => {
  await open(page);
  const home = await (await page.request.get("/api/home")).json();
  const agents: { channel: string; harness?: string }[] = home.gatherers.find(
    (x: { name: string }) => x.name === "demo",
  )!.agents;
  const [a, b] = agents.filter((x) => x.harness === "claude" || x.harness === "codex").map((x) => x.channel);
  await withAgents(page, [a, b], "Beacon work", "beacon"); // (a Beacon with both: a task -- an app's own agents, DESIGN.md step 44)
  const { panel } = await openBeacon(page); // (its instance in the group: told what the command was picked on)
  const task = side(page).locator("#agents .agent.task").filter({ hasText: "Beacon work" });
  await task.hover();
  await task.locator(".row-more").click();
  const menu = popupPage(page).getByRole("menu", { name: /Apps' commands for Beacon work/ });
  await menu.getByRole("menuitem", { name: /Note this task/ }).click();
  const line = panel.locator("#log li").filter({ hasText: "note_task on task" }).last();
  await expect(line).toContainText(`note_task on task: {"point":"task","group":"demo","task":"t`);
  const said = JSON.parse(((await line.textContent()) || "").replace(/^note_task on task: /, ""));
  expect([...said.actors].sort()).toEqual([a, b].sort()); // the task's actors, by their channels
});

test("an agent's pane offers an app's command in its menu (Chat's: the point actor.pane) where its `when` holds -- the agent in a task with the app -- run on that agent alone", async ({
  page,
}) => {
  await open(page);
  const row = actorRow(page, CLAUDE);
  await row.click();
  await expect(chat(page).locator("#pane-head")).toBeVisible();
  await expect(chat(page).locator(".pane-more")).toHaveCount(0); // not in a task with Beacon: none offered
  const opened = await openApp(page, { data: { app: "beacon", gatherer: GATHERER, channel: CLAUDE_CHANNEL } });
  expect(opened.ok(), await opened.text()).toBe(true); // Beacon with Claude: its task (as an app's own agent)
  const task = side(page).locator("#agents .agent.task").filter({ hasText: CLAUDE });
  await expect(task).toHaveCount(1);
  await (await cardOf(page, task)).locator(".c-app-row", { hasText: "Beacon" }).locator(".c-row").click(); // shown
  const pane = page.locator("#top-row > .app-pane[data-app=beacon]").last();
  await expect(pane).toHaveCount(1);
  const panel = pane.frameLocator("iframe");
  await expect(panel.locator("body[data-ready='1']")).toHaveCount(1);
  const more = chat(page).locator(".pane-more:visible");
  await expect(more).toHaveCount(1); // (in its head, or its files bar with Beacon above)
  await more.click();
  const menu = chat(page).getByRole("menu", { name: /Apps' commands/ });
  await menu.getByRole("menuitem", { name: /Note this actor/ }).click();
  await expect(panel.locator("#log li").last()).toHaveText(
    `note_actor on actor.pane: {"point":"actor.pane","channel":"${CLAUDE_CHANNEL}","group":"demo"}`,
  );
});

test("a panel's frame and a tab offer an app's commands in their menus, each given what it was picked on", async ({
  page,
}) => {
  await open(page);
  const { pane, panel } = await openBeacon(page);
  const more = pane.locator(".app-more");
  await expect(more).toBeVisible(); // its own panel: `when = "own"`
  await more.click();
  await page.getByRole("menuitem", { name: /Which panel is this/ }).click();
  const instance = new URL((await pane.locator("iframe").getAttribute("src")) || "").searchParams.get("instance");
  await expect(panel.locator("#log li").last()).toHaveText(
    `panel_info on panel: {"point":"panel","app":"beacon","instance":"${instance}","group":"demo"}`,
  );
  await page.locator(".lay-tabs:visible .lay-tab[aria-selected=true]").click({ button: "right" });
  await page.getByRole("menuitem", { name: /Count this tab/ }).click();
  await expect(page.locator("#top-status .top-item[data-app=beacon]")).toHaveText("tab: 0 actors, 1 panels");
  await expect(panel.locator("#log li").last()).toContainText(`count_tab on tab: {"point":"tab","tab":"`);
});

test("Settings' app manager says what an app adds to the screen", async ({ page }) => {
  await open(page);
  await openSettings(page, "manage-apps");
  const apps = settings(page).locator("#part-apps");
  await apps.locator(".ap-row").filter({ hasText: "Beacon" }).first().click();
  const adds = apps.locator(".ap-adds li");
  await expect(adds).toContainText([
    "The command “Tidy the beacon”, in the command palette and its item in the top bar",
    "The command “Note this actor”, in an agent's menu in the list",
    "The badge “Noted by Beacon” on agents' rows",
    "“Beacon's count” in the top bar",
  ]);
});
