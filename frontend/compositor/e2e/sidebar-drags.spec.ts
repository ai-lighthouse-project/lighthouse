// Dragging with the Sidebar (step 11: the list the Sidebar's where the page asks, `?sidebar`): its drags the pointer's
// own (the browser's drag and drop is not carried out of a frame) -- a row onto a folder's line in it, as before; a row
// out onto the work area, the page's as a row of its own list is -- and the page's onto it: an actor's pane by its
// head, a screen tab, onto a folder's name, filed there.
import type { Locator, Page } from "@playwright/test";
import { CLAUDE, CODEX, settledBox } from "./home";
import { newFolder, noFolders } from "./folder-tree";
import { drag, openSidebar, side, sideRows } from "./sidebar";
import { atEnd, expect, fixmeIn, oneProcess, paneChat, test } from "./test";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

const beside = process.platform === "darwin" ? "Meta" : "Control";
type Box = { x: number; y: number; width: number; height: number };
const box = async (l: Locator): Promise<Box> => (await l.boundingBox())!;
const middle = (b: Box) => ({ x: b.x + b.width / 2, y: b.y + b.height / 2 });
/** A box of the Sidebar's frame, in the page's coordinates (as Playwright gives a frame's), once it stays put. */
const inSide = (_page: Page, l: Locator): Promise<Box> => settledBox(l);
const folderLine = (page: Page, name: string) => side(page).locator("#agents .folder-line", { hasText: name });
/** A row in folder `name`'s box (the test home's own actors are in its group's folder already: step 35). */
const inFolder = (page: Page, text: string, name = "Paper revisions") =>
  side(page).locator(`#agents .folder-line:has-text("${name}") + .f-kids .agent`, { hasText: text });

/** A folder made at the list's top (the server's), and the tree as the test home had it again as the test ends. */
async function folderMade(page: Page, name: string) {
  atEnd(noFolders);
  await newFolder(page, name);
}

test("a row dragged onto a folder's line in the Sidebar goes in it, by the pointer's own drag", async ({ page }) => {
  await folderMade(page, "Paper revisions");
  await openSidebar(page);
  const row = sideRows(page).filter({ hasText: CLAUDE });
  await drag(page, middle(await inSide(page, row)), middle(await inSide(page, folderLine(page, "Paper revisions"))));
  await expect(inFolder(page, CLAUDE)).toBeVisible();
  await expect(page.locator(".drag-label")).toHaveCount(0); // the page's label under the pointer, gone with the drag
});

test("a row dragged out of the Sidebar onto the top of the work area: opened there, over the one shown", async ({
  page,
}) => {
  await openSidebar(page);
  await sideRows(page).filter({ hasText: CLAUDE }).locator(".a-main").click();
  const here = page.locator("#pane-here");
  await expect(sideRows(page).filter({ hasText: CLAUDE })).toHaveAttribute("data-current", "true");
  const h = await box(here);
  const from = middle(await inSide(page, sideRows(page).filter({ hasText: CODEX })));
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + 10, from.y + 10, { steps: 3 });
  await page.mouse.move(h.x + h.width / 2, h.y + h.height * 0.1, { steps: 8 });
  await expect(page.locator(".drag-label")).toContainText(CODEX); // its label, the page's, under the pointer
  await expect(page.locator(".lay-cover")).toHaveCount(1); // the work area offering its place
  await page.mouse.up();
  const codex = page.locator("#panes > .pane").nth(1);
  await expect(codex).toHaveCount(1);
  await expect
    .poll(async () => {
      const [a, o] = [await box(here), await box(codex)];
      return o.y + o.height <= a.y + 1 && Math.abs(a.x - o.x) < 1; // above, as wide
    })
    .toBe(true);
  await expect(page.locator(".lay-cover")).toHaveCount(0);
});

test("an agent's pane dragged by its head onto a folder's name in the Sidebar is filed there", async ({ page }) => {
  await folderMade(page, "Paper revisions");
  await openSidebar(page);
  await sideRows(page).filter({ hasText: CLAUDE }).locator(".a-main").click();
  await sideRows(page)
    .filter({ hasText: CODEX })
    .locator(".a-main")
    .click({ modifiers: [beside] });
  const other = page.locator("#panes > .pane").nth(1);
  await expect(other).toHaveCount(1);
  const who = paneChat(other).locator(".pane-who");
  await expect(who).toBeVisible();
  const head = await box(who);
  await drag(
    page,
    { x: head.x + 30, y: head.y + head.height / 2 },
    middle(await inSide(page, folderLine(page, "Paper revisions"))),
  );
  await expect(inFolder(page, CODEX)).toBeVisible();
  await expect(page.locator("#panes > .pane")).toHaveCount(2); // (not moved: the pane where it was)
});

test("a screen tab dragged onto a folder's name in the Sidebar: its agents filed there, the tab left as it was", async ({
  page,
}) => {
  // (WebKit's drag of the tab -- the browser's own -- ends as it leaves the bar, a dragend with no event over the side
  // column: the Sidebar's frame let through as for a list row's onto a panel, which WebKit carries)
  fixmeIn(["webkit"], "WebKit ends a tab's drag as it leaves the tabs' bar for the side column");
  await folderMade(page, "Paper revisions");
  await openSidebar(page);
  await sideRows(page).filter({ hasText: CLAUDE }).locator(".a-main").click();
  await sideRows(page).filter({ hasText: CODEX }).locator(".a-main").click();
  const tabs = page.locator(".lay-tabs:visible .lay-tab");
  await expect(tabs).toHaveCount(2);
  await drag(page, middle(await box(tabs.nth(0))), middle(await inSide(page, folderLine(page, "Paper revisions"))));
  await expect(inFolder(page, CLAUDE)).toBeVisible();
  await expect(inFolder(page, CODEX)).toHaveCount(0);
  await expect(tabs).toHaveCount(2);
});
