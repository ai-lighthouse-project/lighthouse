// A folder closed (the platform's tree.close; apps/sidebar/panel/src/list/list.ts "CLOSING a folder"): its × asks first
// while something in it is open or saved, then it goes into its parent's closed line, with its actors, till reopened;
// its bin deletes it, what was in it moved up. In the list, and in the rail and a folder's card there.
import type { Page } from "@playwright/test";
import { expect, homeRouted, homeStill, oneProcess, test } from "./test";
import { CODEX, GATHERER, open } from "./home";
import { channelOf, fileIn, groupFolder, homeOf, newFolder, noFolders, treeOf, filedOf } from "./folder-tree";
import { popupPage, side } from "./sidebar";

oneProcess(); // (Esc in a popup of the Sidebar's, which closes it: e2e/test.ts)

/** The test home with folder Paper in the test group's folder (what starts in it, the test group's), the Codex actor in
 * it (saved, if `save`), the page opened on it -- each actor's status the page sees `statuses()`'s for it (by harness;
 * else idle), the streams held back, so the server's own home (whose actors read closed or idle, by the system it runs
 * on) does not replace it. */
async function withPaper(page: Page, save: boolean, statuses: () => Record<string, string> = () => ({})) {
  const paper = await newFolder(page, "Paper", await groupFolder(page));
  const codex = await channelOf(page, "codex");
  await fileIn(page, GATHERER, [codex], paper);
  if (save) await page.request.post("/api/saved", { data: { gatherer: GATHERER, channel: codex, saved: true } });
  await homeRouted(page, (home) => {
    for (const a of home.gatherers.find((x: { name: string }) => x.name === GATHERER).agents)
      a.status = statuses()[a.harness] || "idle";
    return home;
  });
  await homeStill(page);
  await open(page);
  return codex;
}
/** Whether each folder but the test group's own is closed. */
const closedMarks = async (page: Page) => {
  const own = await groupFolder(page);
  return (await treeOf(page)).folders.filter((f) => f.id !== own).map((f) => !!f.closed);
};

test("a folder's × asks first, closes it into its parent's closed line, its bookmarks off; reopened, it is back; its bin deletes it", async ({
  page,
}) => {
  const status: Record<string, string> = {};
  const codex = await withPaper(page, true, () => status);
  try {
    const line = side(page).locator("#agents .folder-line:not(.closed)", { hasText: "Paper" });
    const shut = side(page).locator("#agents .folder-line.closed", { hasText: "Paper" });
    const ask = side(page).locator("#agents .f-ask");
    const closedLine = side(page).locator("#agents .fold-line", { hasText: "closed" });
    await line.hover();
    // The folder's start, More, and close buttons.
    await expect(line.locator(".f-acts .act:not(.crew)")).toHaveClass([/new-actor/, /row-more/, /close/]);
    await line.locator(".act.row-more").click();
    await expect(popupPage(page).locator(".row-menu[role=menu] [role=menuitem] .nm")).toHaveText([
      "New folder",
      "Rename",
      "Hide",
      "Delete",
    ]);
    await expect(popupPage(page).locator(".row-menu[role=menu] [role=separator]")).toHaveCount(0);
    await page.keyboard.press("Escape");

    // the Codex actor in it idle and saved: asked first, Cancel in focus; Esc takes it back, nothing done
    await line.locator(".folder-act.close").click();
    await expect(ask.locator("p")).toHaveText(
      "Close Paper? This closes 1 agent and removes 1 bookmark. The folder moves to demo's closed line.",
    );
    await expect(ask.locator('[data-ask="cancel"]')).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(ask).toHaveCount(0);
    expect(await closedMarks(page)).toEqual([false]);

    // closed: in the closed line of the folder it is in, which counts the actor in it; its bookmark off
    await line.hover();
    await line.locator(".folder-act.close").click();
    await ask.getByRole("button", { name: "Close folder" }).click();
    await expect(line).toHaveCount(0);
    await expect(closedLine).toHaveText("▸ 1 closed");
    await expect.poll(() => closedMarks(page)).toEqual([true]);
    await expect.poll(async () => Object.keys((await homeOf(page)).saved?.[GATHERER] || {})).toEqual([]);
    expect(Object.keys((await homeOf(page)).saved?.[GATHERER] || {})).not.toContain(codex);

    // the closed line opened: the folder greyed, how many it holds; its buttons rename, delete, reopen -- no starts
    await closedLine.click();
    await expect(shut).toBeVisible();
    await expect(shut.locator(".count.closed")).toHaveText("1");
    await shut.hover();
    await expect(shut.locator(".folder-act")).toHaveClass([/rename/, /delete/, /reopen/]);
    await expect(shut.locator(".act.start")).toHaveCount(0);
    await shut.locator(".fname").click(); // opened: its actors, under no line of their own
    const shutKids = side(page).locator("#agents .folder-line.closed + .f-kids");
    await expect(shutKids.locator(".agent", { hasText: CODEX })).toBeVisible();
    await expect(shutKids.locator(".fold-line")).toHaveCount(0);

    // reopened: with the open folders again, the closed line gone
    await shut.hover();
    await shut.locator(".folder-act.reopen").click();
    await expect(line).toBeVisible();
    await expect(closedLine).toHaveCount(0);
    await expect.poll(() => closedMarks(page)).toEqual([false]);

    // all in it closed and none saved: closed at once, nothing asked
    status.codex = "closed";
    await page.reload();
    await line.hover();
    await line.locator(".folder-act.close").click();
    await expect(ask).toHaveCount(0);
    await expect(closedLine).toHaveText("▾ 1 closed"); // opened before: kept so in this browser
    await expect.poll(() => closedMarks(page)).toEqual([true]);

    // deleted from the closed line: gone, its actor up a level, in the folder it was in
    await shut.hover();
    await shut.locator(".folder-act.delete").click();
    await expect.poll(() => closedMarks(page)).toEqual([]);
    const own = await groupFolder(page);
    const claude = await channelOf(page, "claude");
    expect(await filedOf(page, [codex, claude])).toEqual({ [codex]: own, [claude]: own });
  } finally {
    await noFolders(page);
    await page.request.post("/api/saved", { data: { gatherer: GATHERER, channel: codex, saved: false } });
  }
});

test("in the rail, a folder's card asks before closing it; closed, it is in the rail's closed line, and its card reopens it", async ({
  page,
}) => {
  await withPaper(page, false);
  try {
    await side(page).locator("#agents .lb-fold").click();
    const rail = side(page).locator("#rail");
    const card = popupPage(page).locator("#actor-card");
    const name = rail.locator(":is(.r-fname, .r-fhead)", { hasText: "Paper" });
    await name.hover(); // its actor idle: shown, open
    await expect(card.locator(".c-acts .act.close")).toBeVisible();
    await card.locator(".c-acts .act.close").click();
    await expect(card.locator(".f-ask p")).toHaveText(
      "Close Paper? This closes 1 agent. The folder moves to demo's closed line.",
    );
    await expect(card.locator('[data-ask="cancel"]')).toBeFocused();
    await card.getByRole("button", { name: "Close folder" }).click();
    await expect(card).toBeHidden();
    await expect.poll(() => closedMarks(page)).toEqual([true]);

    // the closed line, once checked: the folder in it, greyed; its card's buttons rename, delete, reopen
    await rail.locator(".r-show-hd").hover();
    await rail.locator(".r-check", { hasText: "closed" }).click();
    await expect(rail.locator(".r-fold")).toHaveText(["▸ 1 closed"]);
    await rail.locator(".r-fold").click();
    const shut = rail.locator(":is(.r-ffold, .r-fopen).closed :is(.r-fname, .r-fhead)", { hasText: "Paper" });
    await expect(shut).toBeVisible();
    await shut.hover();
    await expect(card.locator(".c-acts .act")).toHaveClass([/rename/, /delete/, /reopen/]);
    await card.locator(".c-acts .act.reopen").click();
    await expect.poll(() => closedMarks(page)).toEqual([false]);
    await expect(rail.locator(".r-fold")).toHaveCount(0);
    await expect(rail.locator(".r-fhead", { hasText: "Paper" })).toBeVisible();
  } finally {
    await noFolders(page);
  }
});
