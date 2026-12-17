// A panel's native page in the desktop app (an app asking native_view: Scribe, a test app, keeps one over its sheet):
// where its panel asks it kept told the desktop app -- played here by Lighthouse's helper (desktopApp) -- in the page's
// coordinates, with its app and instance; covered while something of the page is over it; then its still picture,
// as the desktop app sends one, drawn by the panel (lighthouse.ui.nativeStills), and the desktop app told it is drawn
// (lighthouse.ui.nativeDrawn), on which it would hide the page.
import { desktopApp, expect, openApp, test } from "./test";
import { CLAUDE, GATHERER, openActor } from "./home";
import { appPanel, project } from "./app-home";

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";

test("a panel's native page is placed over it, covered while the page is over it, its still picture drawn", async ({
  page,
}) => {
  const desktop = await desktopApp(page);
  const { repo } = project();
  const opened = await openApp(page, {
    data: { app: "scribe", gatherer: GATHERER, folder: repo, channel: CLAUDE_CHANNEL },
  });
  const id = ((await opened.json()) as { id: string }).id;
  await openActor(page, CLAUDE);
  await page.mouse.move(0, 0);
  const sheet = appPanel(page, "scribe").locator("#sheet");
  await expect(sheet).toBeVisible();
  const target = `sheet-${id}`;
  await expect.poll(async () => (await desktop.stages()).find((s) => s.target === target)?.covered).toBe(false);
  const stage = (await desktop.stages()).find((s) => s.target === target)!;
  expect([stage.app, stage.key]).toEqual(["scribe", id]);
  const at = (await sheet.boundingBox())!;
  expect([stage.x, stage.y, stage.w, stage.h].map(Math.round)).toEqual(
    [at.x, at.y, at.width, at.height].map(Math.round),
  );
  // something of the page's over it: covered, and the still picture the desktop app sends drawn in the panel
  await page.evaluate(() => {
    const d = document.createElement("div");
    d.id = "over";
    d.style.cssText = "position:fixed;inset:0;z-index:99999";
    document.body.append(d);
  });
  await expect.poll(async () => (await desktop.stages()).find((s) => s.target === target)?.covered).toBe(true);
  const url = await page.evaluate(() => {
    const c = document.createElement("canvas");
    [c.width, c.height] = [4, 4];
    return c.toDataURL("image/png");
  });
  await desktop.still(target, url);
  await expect(sheet.locator("img")).toHaveAttribute("src", url);
  await expect(sheet.locator("img")).toBeVisible();
  await expect.poll(() => desktop.drawn()).toEqual([target]);
  // uncovered: placed bare again, its picture put away once the desktop app says there is none
  await page.evaluate(() => document.getElementById("over")!.remove());
  await expect.poll(async () => (await desktop.stages()).find((s) => s.target === target)?.covered).toBe(false);
  await desktop.still(target, null);
  await expect(sheet.locator("img")).toBeHidden();
  await page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: id } });
});
