// What floats over the page and closes on a press elsewhere -- Settings, a row's drop-down -- closes on a press in a frame
// too, which the page itself never hears (features/layout/panes.js's pressedAway): in an app's panel (told by the panel kit, also a
// press the panel's own code stops); and on a press in another actor's pane, a part of the page.
import type { Page } from "@playwright/test";
import { appFrame, expect, paneChat, test } from "./test";
import { CLAUDE, CODEX, open, GATHERER } from "./home";
import { addNotepad } from "./task-home";
import { popupPage, side, folderLine } from "./sidebar";

const beside = process.platform === "darwin" ? "Meta" : "Control";

// Claude, with a Notepad in its task: the Notepad's panel, up
async function withNotepad(page: Page) {
  await open(page);
  const claude = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE });
  await claude.click();
  await addNotepad(page, claude);
  const pane = page.locator("#top-row > .app-pane[data-app=notepad]");
  await expect(pane).toHaveCount(1);
  const panel = pane.frameLocator("iframe");
  await expect(panel.locator("body[data-ready='1']")).toHaveCount(1);
  return panel;
}
const notepadFrame = (page: Page) => appFrame(page, "notepad")!;

test("Settings closes on a press in an app's panel", async ({ page }) => {
  const panel = await withNotepad(page);
  await page.locator("#about-btn").click();
  await expect(page.locator("#about")).toBeVisible();
  await panel.locator("dl").click();
  await expect(page.locator("#about")).toBeHidden();
  await expect(page.locator("#about-btn")).toHaveAttribute("aria-expanded", "false");
});

test("Settings closes on a press the panel's own code stops, the focus staying on the page", async ({ page }) => {
  const panel = await withNotepad(page);
  await notepadFrame(page).evaluate(() => {
    for (const t of ["mousedown", "click"])
      document.addEventListener(
        t,
        (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
        },
        true,
      );
  });
  await page.locator("#about-btn").click();
  await expect(page.locator("#about")).toBeVisible();
  await panel.locator("dl").click();
  await expect(page.locator("#about")).toBeHidden();
});

test("a row's drop-down closes on a press in an app's panel", async ({ page }) => {
  const panel = await withNotepad(page);
  const row = folderLine(page, GATHERER);
  await row.hover();
  await row.locator("button.new-more").click();
  const menu = popupPage(page).locator(".row-menu[role=menu]");
  await expect(menu).toBeVisible();
  await panel.locator("dl").click();
  await expect(menu).toHaveCount(0);
});

test("Settings closes on a press in another agent's pane", async ({ page }) => {
  await open(page);
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE }).click();
  await side(page)
    .locator("#agents .agent:not([data-of-app])", { hasText: CODEX })
    .click({ modifiers: [beside] });
  const codex = page.locator("#panes > .pane").nth(1);
  await expect(codex).toHaveCount(1);
  const codexChat = paneChat(codex).locator("main"); // (Chat's panel, its frame: the page told of the press)
  await expect(codexChat).toBeVisible();
  await page.locator("#about-btn").click();
  await expect(page.locator("#about")).toBeVisible();
  await codexChat.click();
  await expect(page.locator("#about")).toBeHidden();
});
