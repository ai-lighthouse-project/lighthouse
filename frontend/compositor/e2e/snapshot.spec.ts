// A snapshot (`lighthouse --out FILE`): the page with a home's data inside it, opened as a file, with no server -- its
// list the Sidebar's, its panel's snapshot build inside it too (features/apps/snapshot-side.ts), in a frame made of it,
// drawing the snapshot's home as a snapshot's: its rows, their cards, folded to the rail, a row pressed shown.
import { expect, test } from "./test";
import { execFileSync } from "node:child_process";
import os from "node:os";
import path from "node:path";
import fs from "node:fs";
import { CLAUDE, GATHERER, NOW } from "./home";
import { popupPage, sidePopup, SIDE } from "./sidebar";

const ROOT = path.resolve(import.meta.dirname, "../../..");
let dir = "",
  file = "";
test.beforeAll(() => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), "ag-snapshot-"));
  file = path.join(dir, "snapshot.html");
  execFileSync(process.env.LIGHTHOUSE_PYTHON || "python3", ["tests/web_home.py", "--snapshot", file], {
    cwd: ROOT,
    env: { ...process.env, PYTHONPATH: ROOT },
    stdio: "ignore",
  });
});
test.afterAll(() => fs.rmSync(dir, { recursive: true, force: true }));

test("draws the home from the data inside it", async ({ page }) => {
  await page.clock.setFixedTime(new Date(NOW * 1000));
  await page.goto("file://" + file);
  const list = page.frameLocator(SIDE).locator("#agents");
  await expect(list).toContainText(GATHERER);
  await expect(list).toContainText(CLAUDE);
  await expect(page.locator("#agents .agent:not([data-of-app])")).toHaveCount(0); // the page's own list: none, the Sidebar's alone
  await expect(page).toHaveScreenshot("snapshot.png", { mask: [page.locator("#home")] });
});

test("the Sidebar in a snapshot: a row's card, as a snapshot's; a row pressed shown; folded to the rail and back", async ({
  page,
}) => {
  await page.clock.setFixedTime(new Date(NOW * 1000));
  await page.goto("file://" + file);
  const side = page.frameLocator(SIDE);
  const row = side.locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE });
  await row.hover();
  const card = popupPage(page).locator(".actor-card");
  await expect(card).toContainText(CLAUDE);
  await expect(card).not.toHaveClass(/live/); // (a snapshot's: nothing in it to use)
  const frame = (await page.locator(SIDE).boundingBox())!;
  expect((await sidePopup(page).boundingBox())!.x).toBeGreaterThanOrEqual(frame.x + frame.width); // beside the column
  await page.mouse.move(frame.x + frame.width + 400, frame.y + frame.height - 20);
  await expect(sidePopup(page)).toHaveCount(0);
  await row.click();
  await expect(row.locator(".a-main")).toHaveAttribute("aria-current", "true");
  await expect(page.locator("#main")).toContainText("A snapshot keeps the list alone");
  // its fold button: the rail, the page's column folded
  await side.locator("#agents .lb-fold").click();
  await expect(page.locator("html")).toHaveClass(/list-folded/);
  await expect(side.locator("#rail .r-top :is(.r-fhead, .r-fname) .nm")).toHaveText([GATHERER]); // its group's folder
  await expect.poll(async () => (await page.locator(SIDE).boundingBox())!.width).toBeLessThan(frame.width / 2);
  await side.locator(".list-top .lb-fold").click();
  await expect(page.locator("html")).not.toHaveClass(/list-folded/);
  await expect(side.locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE })).toBeVisible();
});
