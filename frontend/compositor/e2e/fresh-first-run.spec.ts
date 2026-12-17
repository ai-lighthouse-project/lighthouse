// A first run: a home with no group, no actor and no model set (lighthouse/testing/serve.py --empty:
// playwright.config.ts's fourth platform, the projects "<engine>-fresh"). The agent service's start gives it its start
// group, "default", and nothing else (step 35: a new user works as if in one group). The page opens Settings -- the
// home's own instance, in no group (features/layout/settings-page.ts) -- at the model's box, as it opened that box
// before Settings was an app; and the logo's menu opens it again there, in no group.
import { NOW } from "./home";
import { expect, test } from "./test";
import { settings, settingsPane } from "./settings-app";

test("a fresh home, given its start group, with no model opens Settings at the model", async ({ page, request }) => {
  const home = await (await request.get("/api/home")).json();
  const only = (h: { gatherers: { name: string; agents: unknown[] }[] }) =>
    h.gatherers.map((g) => [g.name, g.agents.length]);
  expect(only(home)).toEqual([["default", 0]]); // its start group alone (step 35), no actor in it
  const cfg = await (await request.get("/api/apps?gatherer=")).json();
  expect((cfg.apps as { name: string }[]).map((a) => a.name)).toContain("settings");
  await page.clock.setFixedTime(new Date(NOW * 1000));
  await page.goto("/");
  await expect(settingsPane(page)).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".settings-dialog")).toBeVisible(); // its dialog, over the page
  await expect(page.locator(".lay-tabs:visible .lay-tab")).not.toContainText(["Settings"]);
  const model = settings(page).locator("#cfg-model-name");
  await expect(model).toBeVisible();
  await expect(model).toBeFocused(); // at the model: its box
  await expect(model).toHaveValue("");
  await expect(page.locator("#cfg-flag")).toBeVisible(); // "No model set", on the logo
  const opened = await (await request.get("/api/home")).json();
  const own = Object.values(opened.instances as Record<string, { app: string; gatherer: string }>);
  expect(own.filter((i) => i.app === "settings")).toEqual([expect.objectContaining({ gatherer: "" })]); // the home's
  expect(only(opened)).toEqual([["default", 0]]); // and Settings opened in none of it

  // closed, then opened again from the logo's menu: the same panel, General shown
  await settingsPane(page).locator(".app-x").click();
  await expect(settingsPane(page)).toBeHidden();
  await page.locator("#about-btn").click();
  await page.locator("#open-settings").click();
  await expect(settingsPane(page)).toBeVisible();
  await expect(settings(page).locator("#part-general")).toBeVisible();
  await expect(page.locator(".app-pane[data-app=settings]")).toHaveCount(1); // one frame, kept
});
