// The host with no app installed -- none of the test apps, and Lighthouse comes with its own alone (Chat, every agent's
// pane; Settings: a platform started by lighthouse/testing/serve.py with no --app: playwright.config.ts's
// second, the projects "<engine>-bare") -- and its own flows: the list and an actor's Chat, a menu with no app in it,
// Settings' Apps with none installed but Lighthouse's own, a new tab, tabs and panes, and links to apps or to web pages,
// which no app is there to take.
import type { Page } from "@playwright/test";
import { chat, expect, oneProcess, test } from "./test";
import { CLAUDE, CODEX, GATHERER, open, openActor } from "./home";
import { newTabBox } from "./launcher";
import { openSettings, settings } from "./settings-app";
import { popupPage, side, folderLine } from "./sidebar";

oneProcess(); // (Esc in a popup of the Sidebar's, which closes it: e2e/test.ts)

const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");

/** A message's words in the actor's pane, drawn as Chat draws them (@lighthouse/ui's md.ts): its link. */
async function says(page: Page, id: string, md: string) {
  await chat(page) // (Chat's panel: its frame)
    .locator("#pane-here")
    .evaluate(
      (here, [id, text]) => {
        const ag = (window as unknown as { agChat: { ui: { markdown: (t: string) => HTMLElement } } }).agChat;
        const box = ag.ui.markdown(text);
        box.id = id;
        Object.assign(box.style, { position: "absolute", left: "40px", top: "60px", zIndex: "50" });
        here.append(box);
      },
      [id, md],
    );
  return chat(page).locator(`#${id} a`);
}

test("no app here but Lighthouse's own: the server says so, and the page lists its agents and opens one's Chat", async ({
  page,
  request,
}) => {
  const apps = await (await request.get(`/api/apps?gatherer=${GATHERER}`)).json();
  type Listed = { name: string; slot: string; first_party: boolean };
  const listed = apps.apps as Listed[];
  const opened = listed.filter((a) => a.slot === "panel" && !a.first_party); // the apps a reader opens: none
  expect([opened, apps.instances, apps.broken]).toEqual([[], [], []]); // (Lighthouse's own instances: the home's, in no group)
  expect(listed.map((a) => [a.name, a.slot]).sort()).toEqual([
    ["chat", "agent"],
    ["executor", "panel"], // (no panel: agents' commands and file tools, run where it runs; its slot the default)
    ["groups", "overlay"],
    ["launcher", "new_tab"],
    ["lighthouse", "panel"], // (no panel: the tools for the apps and the list every agent has; its slot the default)
    ["monitor", "overlay"],
    ["notifications", "corner"],
    ["settings", "panel"],
    ["sidebar", "side"],
  ]); // Lighthouse's own alone (Settings: opened by the page's own controls)
  await openActor(page, CLAUDE);
  await expect(side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX })).toHaveCount(1);
  await expect(page.locator("#pane-here")).toBeVisible();
  await expect(chat(page).locator("#pane-here .chat-frame")).toHaveCount(1); // Chat, in its panel
  await expect(page.locator("#top-row > .app-pane")).toHaveCount(0);
  await expect(side(page).locator("#agents .app-row")).toHaveCount(0);
});

test("the group's menu offers no app, and Settings' Apps shows none installed but Lighthouse's own", async ({
  page,
}) => {
  await open(page);
  const row = folderLine(page, GATHERER);
  await row.hover();
  await row.locator("button.new-more").click();
  const menu = popupPage(page).locator(".row-menu[role=menu]");
  await expect(menu).toHaveCount(1);
  await expect(menu.locator('.app-mark, img[src^="/apps/mark/"]')).toHaveCount(0); // no app's entry (Settings' not)
  await page.keyboard.press("Escape");
  await openSettings(page, "manage-apps");
  const apps = settings(page).locator("#part-apps");
  const rows = apps.locator(".ap-row");
  await expect(rows.first()).toBeVisible();
  for (const badge of await rows.locator(".ap-badge:first-child").allTextContents())
    expect(badge).toBe("Comes with Lighthouse"); // Lighthouse's own alone, itself among them: never uninstalled
  const own = apps.locator('.ap-row[data-app="settings"]');
  await own.locator(".ap-more").click();
  await expect(settings(page).getByRole("menuitem")).toHaveText(["Details"]);
  await expect(page.locator(".lay-tabs:visible .lay-tab[aria-selected=true] .lay-name")).toHaveText("Settings");
});

test("a new tab and the agents' panes, with no app", async ({ page }) => {
  await openActor(page, CLAUDE);
  const before = await tabs(page).count();
  await page.locator(".lay-tab-add").click();
  await expect(tabs(page)).toHaveCount(before + 1);
  await expect(newTabBox(page)).toBeVisible(); // (the Launcher's, Lighthouse's own)
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX }).click();
  await expect(page.locator("#panes > .pane")).toHaveCount(1);
  await expect(page.locator("#top-row > .app-pane")).toHaveCount(0);
});

test("a link to an app says there is none; a web link is left to the browser", async ({ page }) => {
  await openActor(page, CLAUDE);
  await (await says(page, "said-1", "[a page](ag://notes/page/k3p9x2wq)")).click();
  await expect(page.locator(".pane-note")).toHaveText("No app called notes here, to open ag://notes/page/k3p9x2wq");
  const web = await says(page, "said-2", "[the docs](https://example.com/docs)");
  await page
    .context()
    .route("https://example.com/**", (route) => route.fulfill({ contentType: "text/html", body: "" }));
  // no app to open it: the browser's own tab -- the page opens it for Chat's frame, which hands its links to the page
  const tab = page.context().waitForEvent("page");
  await web.click();
  const opened = await tab;
  await expect.poll(() => opened.url()).toBe("https://example.com/docs");
  await expect(page.locator("#top-row > .app-pane")).toHaveCount(0);
});
