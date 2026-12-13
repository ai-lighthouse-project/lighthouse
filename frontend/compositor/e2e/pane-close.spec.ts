// An actor's pane MINIMIZED by its minus, as an app's panel is (features/layout/panes.js's closeHerePane): in every view of it -- its head,
// its Chat bar (a panel above it), its minimized box -- even alone. Its actor goes on; what else is shown takes its room
// (nothing: the tab's new-tab page); a click on it in the list shows it again. Its task, left and opened again (another
// tab shown and back, the page reloaded), shows its apps alone, the actor's pane still closed.
import type { Locator, Page } from "@playwright/test";
import { chat, expect, homeAs, oneProcess, test } from "./test";
import { CLAUDE, CODEX, open } from "./home";
import { CLAUDE_CHANNEL } from "./sidebar-starts-kit";

import { addNotepad, cardOf } from "./task-home";
import { side } from "./sidebar";
import { listCalls, PASS } from "./list-calls";

const CODEX_CHANNEL = "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

const row = (page: Page, text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
const notes = (page: Page) => page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])"); // in sight (one kept for another tab: hidden)
const here = (page: Page) => page.locator("#pane-here");
const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");
const box = async (l: Locator) => (await l.boundingBox())!;

// Claude clicked in its task's card (its task's row hovered: Claude and the Notepad, one task, named as Claude)
async function actorInCard(page: Page) {
  const card = await cardOf(page, row(page, CLAUDE));
  await card.locator(".c-task-row:not(.c-app-row)", { hasText: CLAUDE }).locator(".c-row").click();
  await page.mouse.move(700, 700);
}
// Claude shown, a Notepad added to it (one task), above its Chat
async function withNotepad(page: Page) {
  await open(page);
  await row(page, CLAUDE).click();
  await addNotepad(page, row(page, CLAUDE));
  await expect(notes(page)).toHaveCount(1);
  await page.mouse.move(700, 700); // the task's card put away
}

test("the minus of an agent's Chat under an app closes its pane alone: the app takes the room; clicked, it is back", async ({
  page,
}) => {
  await withNotepad(page);
  const tall = (await box(notes(page))).height;
  const x = chat(page).locator(".fl-act.minimize"); // the pane's head put in its Chat bar, a panel above
  await expect(x).toBeVisible();
  await x.click();
  await expect(here(page)).toBeHidden();
  await expect(notes(page)).toBeVisible();
  await expect.poll(async () => (await box(notes(page))).height).toBeGreaterThan(tall + 200);
  await expect(page.locator(".work > .lay-empty:not([hidden])")).toHaveCount(0); // the Notepad shown: no new-tab page
  await row(page, CLAUDE).click(); // its task's row, the task shown: as it is
  await expect(here(page)).toBeHidden();
  await actorInCard(page); // the actor asked for: in sight again, the Notepad kept
  await expect(here(page)).toBeVisible();
  await expect(notes(page)).toHaveCount(1);
});

test("a compact Chat has its Minimize button: the pane closed, the app above left", async ({ page }) => {
  await withNotepad(page);
  await chat(page).locator("button[aria-label='Collapse chat']:visible").first().click();
  const mini = chat(page).locator("#main > .chat.mini");
  await expect(mini).toHaveCount(1);
  await mini.locator(".mini-minimize").click();
  await expect(here(page)).toBeHidden();
  await expect(notes(page)).toBeVisible();
});

test("an agent's pane alone has a Minimize button too: closed, the tab shows its new-tab page; clicked, it is back", async ({
  page,
}) => {
  await open(page);
  await row(page, CODEX).click();
  const x = chat(page).getByRole("button", { name: "Minimize pane", exact: true }); // (Chat's head, in its panel: the page closes the pane)
  await expect(x).toBeVisible(); // in its head, though no other pane is beside it
  await x.click();
  await expect(here(page)).toBeHidden();
  await expect(page.locator(".work > .lay-empty:not([hidden])")).toBeVisible();
  await row(page, CODEX).click();
  await expect(here(page)).toBeVisible();
  await expect(page.locator(".work > .lay-empty:not([hidden])")).toHaveCount(0);
});

test("a task left with its agent's pane closed comes back with its app alone: another tab and back, and reloaded", async ({
  page,
}) => {
  await withNotepad(page);
  await chat(page).locator(".fl-act.minimize").click();
  await expect(here(page)).toBeHidden();
  await row(page, CODEX).click(); // Codex, open nowhere: a tab of its own
  await expect(tabs(page)).toHaveCount(2);
  await expect(here(page)).toBeVisible();
  await expect(notes(page)).toHaveCount(0);
  await tabs(page).nth(0).click(); // back: the Notepad alone
  await expect(notes(page)).toHaveCount(1);
  await expect(here(page)).toBeHidden();
  await page.reload();
  await expect(notes(page)).toHaveCount(1);
  await expect(here(page)).toBeHidden();
  await actorInCard(page); // asked for: shown beside it again
  await expect(here(page)).toBeVisible();
  await expect(notes(page)).toHaveCount(1);
});

async function closeableSessions(page: Page) {
  await homeAs(page, (home) => {
    for (const group of home.gatherers as { agents: Record<string, unknown>[] }[])
      for (const actor of group.agents)
        if (actor.channel === CLAUDE_CHANNEL || actor.channel === CODEX_CHANNEL)
          Object.assign(actor, {
            session: { ...(actor.session as object), session_id: actor.channel, status: "idle", pid: 42 },
            chattable: true,
          });
    return home;
  });
  return listCalls(page, (call) => (call.call === "apps.close" ? PASS : null), /^(agents|apps)\.close$/);
}

test("Close session in Chat stops that agent and removes its pane", async ({ page }) => {
  const calls = await closeableSessions(page);
  await open(page);
  await row(page, CODEX).click();
  await chat(page).getByRole("button", { name: "Close session", exact: true }).click();
  await expect.poll(() => calls.map((call) => call.channel)).toEqual([CODEX_CHANNEL]);
  await expect(here(page)).toBeHidden();
});

test("tab Minimize keeps its session and tab Close ends only the selected tab's session", async ({ page }) => {
  const calls = await closeableSessions(page);
  await open(page);
  await row(page, CODEX).click();
  await row(page, CLAUDE).click();
  const codex = tabs(page).filter({ hasText: CODEX });
  await expect(codex).toHaveCount(1);
  await codex.hover();
  await codex.getByRole("button", { name: "Minimize tab" }).click();
  await expect(codex).toHaveCount(0);
  expect(calls).toEqual([]);
  await row(page, CODEX).click();
  const claude = tabs(page).filter({ hasText: CLAUDE });
  await claude.hover();
  await claude.getByRole("button", { name: "Close tab" }).click();
  await expect(claude).toHaveCount(0);
  await expect(codex).toHaveAttribute("aria-selected", "true");
  await expect.poll(() => calls.map((call) => call.channel)).toEqual([CLAUDE_CHANNEL]);
});

test("Close tab ends the open app and leaves an individually minimized agent running", async ({ page }) => {
  const calls = await closeableSessions(page);
  await withNotepad(page);
  const id = await notes(page)
    .locator("iframe")
    .evaluate((frame: HTMLIFrameElement) => new URL(frame.src).searchParams.get("instance"));
  await chat(page).getByRole("button", { name: "Minimize pane", exact: true }).click();
  await expect(here(page)).toBeHidden();
  const tab = tabs(page).filter({ hasText: CLAUDE });
  await tab.hover();
  await tab.getByRole("button", { name: "Close tab" }).click();
  await expect.poll(() => calls).toEqual([{ call: "apps.close", group: "demo", id }]);
  await expect(notes(page)).toHaveCount(0);
});

test("Close tab ends both an open app and its visible agent", async ({ page }) => {
  const calls = await closeableSessions(page);
  await withNotepad(page);
  const id = await notes(page)
    .locator("iframe")
    .evaluate((frame: HTMLIFrameElement) => new URL(frame.src).searchParams.get("instance"));
  const tab = tabs(page).filter({ hasText: CLAUDE });
  await tab.hover();
  await tab.getByRole("button", { name: "Close tab" }).click();
  await expect
    .poll(() => calls)
    .toEqual([
      { call: "agents.close", channel: CLAUDE_CHANNEL },
      { call: "apps.close", group: "demo", id },
    ]);
  await expect(notes(page)).toHaveCount(0);
});
