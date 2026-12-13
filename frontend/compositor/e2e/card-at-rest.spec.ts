// A ROW'S CARD UNDER A POINTER AT REST (apps/sidebar's list/hover-card.ts, `pointer`): an app joining an actor's task
// while the pointer rests on its row -- (DESIGN.md 44.8) the task's row come into the Apps part above, the list moved
// under the pointer, Chromium telling the Sidebar's frame another row is under it (pointerover, no move) -- brings up no
// card over the app's new panel, and puts away the actor's; the pointer moved onto the task's row, its card comes. (Found in the desktop app's links.spec: a Browser opened from a link of the actor's
// joined its task, the task's card came up over the Browser's panel -- its native page hidden under it -- and stayed.)
import { expect, oneProcess, openApp, test } from "./test";
import { CLAUDE, GATHERER, open } from "./home";
import { popupPage, side } from "./sidebar";

oneProcess(); // (a hover across frames: e2e/test.ts)

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";

test("an app joining the task of the agent under a resting pointer brings up no card till the pointer moves", async ({
  page,
}) => {
  await open(page);
  const row = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE }).first();
  await row.hover(); // its card, the actor's
  const card = popupPage(page).locator("#actor-card");
  await expect(card).toBeVisible();
  // a Notepad given to the actor, not by the pointer: (DESIGN.md 44.8) its task's row in the Apps part, over the
  // agents -- the list moved under the pointer, another row under it now
  const r = await openApp(page, {
    data: { app: "notepad", gatherer: GATHERER, folder: "/w/at-rest", channel: CLAUDE_CHANNEL },
  });
  expect(r.ok()).toBe(true);
  const task = side(page).getByRole("button", { name: "Open Notepad", exact: true });
  await expect(task).toHaveCount(1);
  await page.waitForTimeout(1500); // (a card would be up by now: HOVER_WAIT, and the home's follow)
  // none: not the actor's, whose row moved away, nor one of what is under the pointer now, the pointer still
  await expect(popupPage(page).locator("#actor-card")).toHaveCount(0);
  // the pointer moved onto the task's row: its card, the task's
  const at = (await task.boundingBox())!;
  await page.mouse.move(at.x + at.width / 2, at.y + at.height / 2);
  await expect(card).toBeVisible();
  await expect(card).toContainText("Notepad");
});
