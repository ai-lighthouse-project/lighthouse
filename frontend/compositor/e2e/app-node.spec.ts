import { useAppStartGroup } from "./app-home";
// An app whose backend is written in TypeScript, on @lighthouse/app (frontend/packages/app): Memo, Notepad's backend ported
// (tests/apps/memo), built into one file its manifest's command runs on Node (tests/node_apps.py builds it as the test
// home is served). Its panel, on its own origin, reaches it through the platform as any app's does: a note added and
// counted, a stream of frames read, an agent's tool answered and told to the panel.
import type { FrameLocator, Locator, Page } from "@playwright/test";
import { appOrigin, closePanel, expect, test } from "./test";
import { CLAUDE, GATHERER, openActor } from "./home";
import { popupPage, openAppsMenu } from "./sidebar";

async function openMemo(page: Page): Promise<{ pane: Locator; panel: FrameLocator; instance: string }> {
  await openAppsMenu(page);
  await popupPage(page).locator(".row-menu[role=menu]").getByText("Memo", { exact: true }).click();
  const pane = page.locator("#top-row > .app-pane[data-app=memo]");
  await expect(pane).toHaveCount(1);
  const panel = pane.frameLocator("iframe");
  await expect(panel.locator("body[data-ready='1']")).toHaveCount(1);
  const src = (await pane.locator("iframe").getAttribute("src")) || "";
  expect(src).toMatch(new RegExp(`^${appOrigin("memo")}/\\?`));
  return { pane, panel, instance: new URL(src).searchParams.get("instance") || "" };
}

test.beforeEach(async ({ page }) => {
  await useAppStartGroup(page);
});

test("its panel's requests reach its backend in Node: a note counted, frames streamed", async ({ page }) => {
  await openActor(page, CLAUDE);
  const { pane, panel } = await openMemo(page);
  await panel.locator("#text").fill("buy milk");
  await panel.locator("#add button").click();
  await expect(panel.locator("#notes li", { hasText: "buy milk" })).toContainText("you");
  const notes = await panel.locator("#notes li").count();
  await panel.locator("#count").click(); // a route: JSON in and out
  await expect(panel.locator("#asked")).toHaveText(`${notes} notes, 1 panels`);
  await panel.locator("#frames").click(); // Response.stream: frames, each a head and bytes
  await expect(panel.locator("#asked")).toHaveText("0:1 1:2 2:3 done");
  await closePanel(page, pane);
});

test("its tool, called as the page calls it, is answered by its backend, which tells the panel", async ({
  page,
  request,
}) => {
  await openActor(page, CLAUDE);
  const { pane, panel, instance } = await openMemo(page);
  const r = await request.post("/api/apps/call", {
    data: { app: "memo", gatherer: GATHERER, instance, tool: "add", args: { text: "from a tool" } },
  });
  expect(r.ok()).toBe(true);
  await expect(panel.locator("#said")).toHaveText("kept: from a tool");
  await expect(panel.locator("#notes li", { hasText: "from a tool" })).toHaveCount(1);
  await closePanel(page, pane);
});
