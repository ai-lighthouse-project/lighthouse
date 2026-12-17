import { useAppStartGroup } from "./app-home";
// Sidebar close actions for tasks, apps and agents, including the compact rail and the task card.
import type { Page } from "@playwright/test";
import { listViews } from "@lighthouse/ui/home/list";
import { expect, oneProcess, test } from "./test";
import { GATHERER, open } from "./home";
import { listCalls, PASS } from "./list-calls";
import { addNotepad, cardOf, taskHome, taskRow } from "./task-home";
import { popupPage, side, openAppsMenu } from "./sidebar";

oneProcess(); // (a card hovered after a press in another frame: e2e/test.ts)

const notepad = (page: Page) => page.locator("#top-row > .app-pane[data-app=notepad]");
// the apps open in the test gatherer, as the server has them (the Monitor's, the home's own, in none)
const instances = async (page: Page) =>
  ((await (await page.request.get(`/api/apps?gatherer=${GATHERER}`)).json()).instances as unknown[]).length;

// the calls closing a task makes: each actor's process closed (agents.close), answered here; each app put to sleep
// (apps.sleep), passed on
async function closings(page: Page) {
  const asked: string[] = [];
  await listCalls(
    page,
    (c) => {
      if (c.call === "apps.sleep") {
        asked.push("sleep");
        return PASS;
      }
      asked.push(`stop ${String(c.channel)}`);
      return null;
    },
    /^agents\.close$|^apps\.sleep$/,
  );
  return asked;
}

test.beforeEach(async ({ page }) => {
  await useAppStartGroup(page);
});

test("a task without an app panel can be unsaved and its agents closed", async ({ page }) => {
  await taskHome(page, true, true);
  const asked = await closings(page);
  await open(page);
  const row = taskRow(page);
  await row.locator(".a-main").click();
  const home = await (await page.request.get("/api/home")).json();
  const channels = Object.keys(listViews(home).tasks.tasked).filter((item) => !item.startsWith("app:"));
  expect(channels).toHaveLength(2);
  try {
    await row.hover();
    const save = row.locator(".a-acts .save-btn");
    await expect(save).toHaveCount(0);
    for (const channel of channels)
      await page.request.post("/api/saved", { data: { gatherer: GATHERER, channel, saved: true } });
    await expect(save).toHaveClass(/\bon\b/);
    await save.click();
    await expect(save).toHaveCount(0);
    await expect
      .poll(async () => Object.keys((await (await page.request.get("/api/home")).json()).saved?.[GATHERER] || {}))
      .toEqual([]);
    await row.getByRole("button", { name: "Close the task", exact: true }).click();
    await expect.poll(() => [...asked].sort()).toEqual(channels.map((c) => `stop ${c}`).sort());
    expect(await instances(page)).toBe(1); // the Pair app has no panel and stays in the task
  } finally {
    for (const channel of channels)
      await page.request.post("/api/saved", { data: { gatherer: GATHERER, channel, saved: false } });
  }
});

test("in a task's card each agent has its own close, no bookmark, and nothing to take it out", async ({ page }) => {
  await taskHome(page, true, true);
  const asked = await closings(page);
  await open(page);
  const card = await cardOf(page, taskRow(page));
  const actors = card.locator(".c-task-row:not(.c-app-row)");
  await expect(actors).toHaveCount(2);
  for (const r of await actors.all()) {
    await expect(r.locator(".save-btn")).toHaveCount(0); // (it goes with its app)
    await expect(r.locator(".close-btn")).toHaveCount(1);
    await expect(r.locator(".take-out")).toHaveCount(0); // (nothing taken out of a task: DESIGN.md step 44)
  }
  const first = actors.first(),
    channel = await first.locator(".nm").textContent();
  await first.locator(".close-btn").click(); // that actor alone closed
  await expect.poll(() => asked.length).toBe(1);
  expect(asked[0]).toMatch(/^stop /);
  expect(channel).toBeTruthy();
});

test("the folded dock can close an app linked to a task", async ({ page }) => {
  await taskHome(page, true, true);
  const asked = await closings(page);
  await open(page);
  await addNotepad(page, taskRow(page));
  await expect(notepad(page)).toHaveCount(1);
  await side(page).locator("#agents .lb-fold").click();
  const tile = side(page).locator("#rail .r-task");
  await expect(tile).toHaveCount(1);
  await expect(tile.locator(".app-face")).toHaveCount(0);
  await side(page).locator('#rail [data-dock-app="notepad"] .dock-app').click({ button: "right" });
  await popupPage(page)
    .getByRole("menuitem", { name: /^Close (?!All)/ })
    .click();
  await expect(notepad(page)).toHaveCount(0);
  await expect.poll(() => instances(page)).toBe(1); // the Pair app stays open
  expect(asked).toEqual([]);
});

test("in a task's card an app has its own close: the app closed for good, gone from the task and its card", async ({
  page,
}) => {
  await taskHome(page, true);
  await open(page);
  const row = taskRow(page);
  await addNotepad(page, row);
  await expect(notepad(page)).toHaveCount(1);
  const card = await cardOf(page, row);
  const app = card.locator(".c-app-row", { hasText: "Notepad" });
  await expect(app.locator(".close-btn")).toHaveCount(1);
  await expect(app.locator(".take-out")).toHaveCount(0); // (nothing taken out of a task: DESIGN.md step 44)
  await app.locator(".close-btn").click();
  await expect(notepad(page)).toHaveCount(0);
  await expect.poll(() => instances(page)).toBe(1); // (the Pair the task is, left: no panel of its own)
  await expect(card.locator(".c-app-row")).toHaveCount(0);
  await expect(side(page).locator("#agents .agent.app-row")).toHaveCount(0); // closed: not a row of its own either
  await expect(row.locator(".app-face")).toHaveCount(0); // (no app shown: its actors' faces)
});

test("an app on its own is closed from its card or the dock menu in the folded rail", async ({ page }) => {
  await taskHome(page, false);
  await open(page);
  const notepadAlone = async () => {
    await openAppsMenu(page);
    await popupPage(page).locator(".row-menu[role=menu]").getByText("Notepad", { exact: true }).click();
    await expect(notepad(page)).toHaveCount(1);
  };
  await notepadAlone();
  const row = side(page).getByRole("button", { name: "Open Notepad", exact: true });
  await expect(row).toHaveCount(1);
  await (await cardOf(page, row)).locator(".c-acts .act.close").click();
  await expect(row).not.toHaveAttribute("data-open", "true");
  await expect(notepad(page)).toHaveCount(0);
  await expect.poll(() => instances(page)).toBe(0);

  await notepadAlone();
  await page.mouse.move(0, 0);
  await side(page).locator("#agents .lb-fold").click();
  await expect(row).toHaveAttribute("data-open", "true");
  await row.click({ button: "right" });
  await popupPage(page)
    .getByRole("menuitem", { name: /^Close (?!All)/ })
    .click();
  await expect(row).not.toHaveAttribute("data-open", "true");
  await expect(notepad(page)).toHaveCount(0);
  await expect.poll(() => instances(page)).toBe(0);
});
