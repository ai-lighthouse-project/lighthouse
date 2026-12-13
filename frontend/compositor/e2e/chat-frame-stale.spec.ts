// A PANE SHOWN AGAIN WITH ANOTHER ACTOR (features/layout/chat-frames.ts): the page's own pane, out of sight while a new
// tab showed its page, shown again for another actor -- a task clicked into the new tab, an actor started there -- has
// its Chat frame drawn unseen a moment (opacity 0), so the conversation it drew before is never seen in it; shown again
// with the actor it drew, it is seen at once, as it is.
import type { Page } from "@playwright/test";
import { expect, test } from "./test";
import { CLAUDE, CODEX, open } from "./home";
import { side } from "./sidebar";

const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");
const row = (page: Page, text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
const frame = (page: Page) => page.locator("#pane-here iframe.app-frame");

/** From now, each opacity the page's own pane's Chat frame is given, in order ("": its own again) -> a read of them. */
async function opacities(page: Page): Promise<() => Promise<string[]>> {
  await frame(page).evaluate((f) => {
    const w = window as unknown as { given: string[] };
    w.given = [];
    let last = (f as HTMLElement).style.opacity;
    new MutationObserver(() => {
      const now = (f as HTMLElement).style.opacity;
      if (now !== last) w.given.push((last = now));
    }).observe(f, { attributes: true, attributeFilter: ["style"] });
  });
  return () => page.evaluate(() => (window as unknown as { given: string[] }).given);
}

test("a new tab's agent in the page's own pane, which drew another before: its frame unseen a moment, then seen", async ({
  page,
}) => {
  await open(page);
  await row(page, CLAUDE).click();
  await expect(frame(page)).toBeVisible();
  const given = await opacities(page);
  await page.locator(".lay-tab-add").click();
  await expect(tabs(page)).toHaveCount(2);
  await row(page, CODEX).click(); // into the tab showing nothing: the page's own pane shows Codex now
  await expect(tabs(page)).toHaveCount(2);
  await expect(row(page, CODEX).locator(".a-main")).toHaveAttribute("aria-current", "true");
  await expect.poll(given).toEqual(["0", ""]); // (Claude's conversation, its last picture, never seen)
  await expect(frame(page)).toHaveCSS("opacity", "1");
});

test("the page's own pane shown again with the agent it drew: seen at once, as it is", async ({ page }) => {
  await open(page);
  await row(page, CLAUDE).click();
  await expect(frame(page)).toBeVisible();
  const given = await opacities(page);
  await page.locator(".lay-tab-add").click();
  await expect(tabs(page)).toHaveCount(2);
  await tabs(page).nth(0).click(); // back to Claude's tab
  await expect(row(page, CLAUDE).locator(".a-main")).toHaveAttribute("aria-current", "true");
  await expect(frame(page)).toBeVisible();
  await page.waitForTimeout(400); // (longer than a hold: none came)
  expect(await given()).toEqual([]);
});
