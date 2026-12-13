// The Sidebar's popups (step 11: the list the Sidebar's where the page asks, `?sidebar`): its hover card and its menus
// each a popup of its own -- its page again in a frame the page places outside the Sidebar's, which is only as wide as
// the list's column -- never cut off at the column's edge; what the reader does in one done by the panel.
import { withAgents } from "./task-home";
import type { Page } from "@playwright/test";
import { CLAUDE, CODEX, GATHERER } from "./home";
import { openSidebar, side, sideCard, sideMenu, sidePopup, sideRows, SIDE, folderLine, sidebarAs } from "./sidebar";
import type { Group } from "./sidebar-starts-kit";
import { expect, oneProcess, test } from "./test";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

const box = async (page: Page, sel: string) => (await page.locator(sel).boundingBox())!;

test("a row's hover card is a popup beside the list's column, level with the row, as wide as the page's, and stays its height", async ({
  page,
}) => {
  await openSidebar(page);
  const frame = await box(page, SIDE);
  const row = sideRows(page).filter({ hasText: CLAUDE });
  await row.hover();
  await expect(sideCard(page)).toBeVisible();
  await expect(sideCard(page)).toContainText(CLAUDE);
  await expect(sideCard(page)).toContainText(GATHERER);
  await expect(sidePopup(page)).not.toHaveClass(/placing/);
  const at = (await sidePopup(page).boundingBox())!,
    r = (await row.boundingBox())!;
  expect(at.x).toBeGreaterThanOrEqual(frame.x + frame.width); // beside the column, not in it
  // the card's 300 wide, and its box's edge (once it has grown in)
  await expect.poll(async () => Math.round((await sidePopup(page).boundingBox())!.width)).toBe(302);
  expect(Math.abs(at.y - r.y)).toBeLessThan(2); // level with its row's top
  // as tall as the card drawn in it, and so a moment on (its box's edge counted: it does not shrink)
  const tall = async () => (await sideCard(page).boundingBox())!.height;
  await expect.poll(async () => Math.round((await sidePopup(page).boundingBox())!.height - (await tall()))).toBe(2);
  await page.waitForTimeout(200); // (grown in)
  const h = Math.round((await sidePopup(page).boundingBox())!.height);
  await page.waitForTimeout(400);
  expect(Math.round((await sidePopup(page).boundingBox())!.height)).toBe(h);

  // onto the next row: its card at once, level with it
  const next = sideRows(page).filter({ hasText: CODEX });
  await next.hover();
  await expect(sideCard(page)).toContainText(CODEX);
  const n = (await next.boundingBox())!;
  await expect.poll(async () => Math.abs((await sidePopup(page).boundingBox())!.y - n.y) < 2).toBe(true);
  // off the list: gone
  await page.mouse.move(frame.x + frame.width + 400, frame.y + frame.height - 20);
  await expect(sidePopup(page)).toHaveCount(0);
});

test("a folder hover preview keeps an app agent's badge out of the rows below it", async ({ page }) => {
  await sidebarAs(page, {
    home: (home) => {
      const group = (home.gatherers as Group[]).find((g) => g.name === GATHERER)!;
      const actor = group.agents.find((a) => a.harness === "claude")!;
      actor.role = JSON.stringify({ app: "scribe", key: "hover-preview" });
      actor.avatar = "animal/hamster";
      return home;
    },
  });
  await openSidebar(page);
  await folderLine(page, GATHERER).locator(".fname").hover();
  const avatar = sideCard(page).locator(".c-tree .c-row .avatar.app-agent");
  await expect(avatar.locator("img").first()).toBeVisible();
  const badge = avatar.locator("img.app-badge");
  await expect(badge).toHaveCount(1);
  await expect(badge).toHaveCSS("display", "none");
});

test("a task's card is one to use: the pointer onto it keeps it, a press on an agent in it shows that agent", async ({
  page,
}) => {
  const home = await (await page.request.get("/api/home")).json();
  const agents: { harness: string; channel: string }[] = home.gatherers.find(
    (x: { name: string }) => x.name === GATHERER,
  ).agents;
  const [a, b] = agents.filter((x) => x.harness === "claude" || x.harness === "codex").map((x) => x.channel);
  await withAgents(page, [a, b], "Parser work", "pair"); // (a Pair with both: a task -- an app's own agents, DESIGN.md step 44)
  await openSidebar(page);
  const row = sideRows(page).filter({ hasText: "Parser work" });
  await row.hover();
  await expect(sideCard(page)).toHaveClass(/live/);
  await expect(sideCard(page)).toContainText("Parser work");
  // the pointer across onto the card: kept
  const at = (await sidePopup(page).boundingBox())!;
  await page.mouse.move(at.x + 40, at.y + at.height / 2, { steps: 6 });
  await page.waitForTimeout(600);
  await expect(sideCard(page)).toBeVisible();
  await sideCard(page).locator(".c-task-row .c-row", { hasText: CODEX }).click();
  await expect(sidePopup(page)).toHaveCount(0); // put away by the press
  await expect(side(page).locator("#agents .agent.task")).toHaveAttribute("data-current", "true");
});

test("a row's menu is a popup below its button, not cut off at the column's edge: an item chosen is done, Esc gives the button its keys back", async ({
  page,
}) => {
  await openSidebar(page);
  const frame = await box(page, SIDE);
  const gRow = folderLine(page, GATHERER); // (the test group's folder: step 35, what its box became)
  await gRow.hover();
  const more = gRow.locator(".act.row-more");
  await more.click();
  await expect(sideMenu(page)).toBeVisible();
  await expect(more).toHaveAttribute("aria-expanded", "true");
  const b = (await more.boundingBox())!,
    m = (await sidePopup(page).boundingBox())!;
  expect(m.x + m.width).toBeGreaterThan(frame.x + frame.width); // past the column's edge
  expect(Math.abs(m.y - (b.y + b.height + 6))).toBeLessThan(2); // below its button
  await expect(sideMenu(page).getByRole("menuitem")).toHaveText([/New folder/, /Rename/, /Hide/, /Delete/]);
  // its keys its own: the first item in focus, the arrows move it; Esc closes it, its button given the keys back
  await expect(sideMenu(page).getByRole("menuitem").first()).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(sideMenu(page).getByRole("menuitem", { name: "Rename" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(sidePopup(page)).toHaveCount(0);
  await expect(more).toHaveAttribute("aria-expanded", "false");
  await expect(more).toBeFocused();
  // again: New folder chosen, its box opened in the list
  await gRow.hover();
  await more.click();
  await sideMenu(page).getByRole("menuitem", { name: "New folder" }).click();
  await expect(sidePopup(page)).toHaveCount(0);
  await expect(side(page).locator("#agents .folder-box")).toBeVisible();
  await side(page).locator("#agents .folder-box").press("Escape");
});
