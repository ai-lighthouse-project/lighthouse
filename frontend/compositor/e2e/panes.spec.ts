// Panes (page.html: "panes"): actors side by side, a ⌘/Ctrl+click on one in the list opening it beside.
import { expect, paneChat, test } from "./test";
import { CLAUDE, CODEX, masks, openActor } from "./home";
import { pointerOffList, side, popupPage } from "./sidebar";

const beside = process.platform === "darwin" ? "Meta" : "Control";

test("opens a second agent beside the first, and minimizes its pane", async ({ page }) => {
  await openActor(page, CODEX);
  await side(page)
    .locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE })
    .click({ modifiers: [beside] });
  const panes = page.locator("#panes > .pane");
  await expect(panes).toHaveCount(2);
  // the pointer off the actor clicked: its hover card not drawn over the panes
  await pointerOffList(page);
  await expect(popupPage(page).locator("#actor-card")).toBeHidden();
  await expect(page).toHaveScreenshot("panes-two.png", { mask: masks(page) });
  await paneChat(panes.nth(1)).getByRole("button", { name: "Minimize pane", exact: true }).click();
  await expect(panes).toHaveCount(1);
  await expect(page).toHaveScreenshot("panes-one.png", { mask: masks(page) });
});
