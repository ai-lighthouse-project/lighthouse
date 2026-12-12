// A CLOSE PUT BACK (features/layout/close-back.ts): an agent's pane (Close session) and a screen tab (Close tab) go at
// once, the session's stop answered later. What is refused comes back where it was -- in its tab if that is still shown,
// else not shown, the reader's moves since kept -- and nothing that closed, nor anything opened again meanwhile. A
// window's last tab or pane waits instead: the window closes with it. Every stop here is held by the test, then answered.
import type { Page } from "@playwright/test";
import { chat, expect, homeAs, oneProcess, paneChat, test } from "./test";
import { CLAUDE, CODEX, open } from "./home";
import { CLAUDE_CHANNEL } from "./sidebar-starts-kit";
import { addNotepad } from "./task-home";
import { side } from "./sidebar";
import { listCalls, PASS, Refused, type Asked } from "./list-calls";
import { desktopWindows } from "./desktop-windows";

oneProcess(); // (menus and hovers across frames: e2e/test.ts)

const CODEX_CHANNEL = "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b";
const row = (page: Page, text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
const notes = (page: Page) => page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
const here = (page: Page) => page.locator("#pane-here");
const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");
const refusal = (page: Page) => page.getByRole("status").filter({ hasText: "Test close refused" });
const closeSession = (page: Page) => chat(page).getByRole("button", { name: "Close session", exact: true });
async function closeTab(page: Page, text: string | null) {
  const tab = text === null ? tabs(page).first() : tabs(page).filter({ hasText: text });
  await tab.hover();
  await tab.getByRole("button", { name: "Close tab" }).click();
}

/** Claude and Codex closable here; each agents.close held till `release`, then refused if `refused` says so (an app's
 * close passed on to the platform). `asked`: the sessions asked to close so far. */
async function heldCloses(page: Page, refused: (channel: unknown) => boolean = () => true) {
  let release = () => {};
  const answer = new Promise<void>((resolve) => (release = resolve));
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
  const calls = await listCalls(
    page,
    async (call: Asked) => {
      if (call.call !== "agents.close") return PASS;
      await answer;
      if (refused(call.channel)) throw new Refused("refused", "Test close refused");
      return {};
    },
    /^(agents|apps)\.close$/,
  );
  const asked = () =>
    calls
      .filter((c) => c.call === "agents.close")
      .map((c) => String(c.channel))
      .sort();
  return { release, asked };
}

test("Close session: the pane goes before the session stops, and stays gone once it has", async ({ page }) => {
  const { release, asked } = await heldCloses(page, () => false);
  await open(page);
  await row(page, CODEX).click();
  await closeSession(page).click();
  await expect.poll(asked).toEqual([CODEX_CHANNEL]);
  await expect(here(page)).toBeHidden();
  release();
  await page.waitForTimeout(300);
  await expect(here(page)).toBeHidden();
  await expect(refusal(page)).toHaveCount(0);
});

test("Close session refused: its pane back in the tab it was closed from", async ({ page }) => {
  const { release, asked } = await heldCloses(page);
  await open(page);
  await row(page, CODEX).click();
  await closeSession(page).click();
  await expect.poll(asked).toEqual([CODEX_CHANNEL]);
  await expect(here(page)).toBeHidden();
  release();
  await expect(refusal(page)).toBeVisible();
  await expect(here(page)).toBeVisible();
  await expect(tabs(page)).toHaveCount(1);
  await expect(tabs(page).first()).toContainText(CODEX);
});

test("Close session refused after the reader moved on: no jump back, its tab put back unshown", async ({ page }) => {
  const { release, asked } = await heldCloses(page);
  await open(page);
  await row(page, CLAUDE).click();
  await row(page, CODEX).click(); // a tab of its own, shown
  await expect(tabs(page)).toHaveCount(2);
  await closeSession(page).click(); // Codex's tab goes; Claude's shown
  await expect.poll(asked).toEqual([CODEX_CHANNEL]);
  await expect(tabs(page)).toHaveCount(1);
  await page.locator(".lay-tab-add").click(); // the reader goes on: a new tab
  await expect(tabs(page)).toHaveCount(2);
  release();
  await expect(refusal(page)).toBeVisible();
  await expect(tabs(page)).toHaveCount(3);
  await expect(tabs(page).nth(2)).toHaveAttribute("aria-selected", "true"); // the reader's new tab, still shown
  const codex = tabs(page).nth(1); // back at its place
  await expect(codex).toContainText(CODEX);
  await expect(codex).toHaveAttribute("aria-selected", "false");
  await codex.click();
  await expect(here(page)).toBeVisible();
});

test("Close session refused for one of two in a tab the reader has left: back beside the other there", async ({
  page,
}) => {
  const { release, asked } = await heldCloses(page);
  await open(page);
  await row(page, CODEX).click();
  await row(page, CLAUDE).click({ modifiers: ["ControlOrMeta"] }); // beside, in the same tab
  await expect(tabs(page).first()).toContainText(CLAUDE);
  const claude = page.locator("#panes > .pane:visible").filter({ has: page.locator("iframe") });
  await expect(claude).toHaveCount(2);
  await paneChat(claude.last()).getByRole("button", { name: "Close session", exact: true }).click();
  await expect.poll(asked).toHaveLength(1);
  await expect(claude).toHaveCount(1);
  await expect(tabs(page).first()).not.toContainText(CLAUDE);
  await page.locator(".lay-tab-add").click(); // the reader goes on: a new tab
  release();
  await expect(refusal(page)).toBeVisible();
  await expect(tabs(page)).toHaveCount(2);
  await expect(tabs(page).nth(1)).toHaveAttribute("aria-selected", "true");
  await expect(tabs(page).first()).toContainText(CLAUDE);
  await tabs(page).first().click();
  await expect(claude).toHaveCount(2);
});

test("Close session refused after the reader opened it again: not opened twice", async ({ page }) => {
  const { release, asked } = await heldCloses(page);
  await open(page);
  await row(page, CODEX).click();
  await closeSession(page).click();
  await expect.poll(asked).toEqual([CODEX_CHANNEL]);
  await expect(here(page)).toBeHidden();
  await row(page, CODEX).click(); // opened again
  await expect(here(page)).toBeVisible();
  release();
  await expect(refusal(page)).toBeVisible();
  await page.waitForTimeout(300);
  await expect(tabs(page)).toHaveCount(1);
  await expect(page.locator("#panes > .pane:not(#pane-here):visible")).toHaveCount(0);
});

test("Close tab refused for its agent: the tab back with it, its app closed for good", async ({ page }) => {
  const { release, asked } = await heldCloses(page);
  await open(page);
  await row(page, CLAUDE).click();
  await addNotepad(page, row(page, CLAUDE));
  await expect(notes(page)).toHaveCount(1);
  await page.mouse.move(700, 700);
  await closeTab(page, CLAUDE);
  await expect.poll(asked).toEqual([CLAUDE_CHANNEL]);
  await expect(here(page)).toBeHidden();
  await expect(notes(page)).toHaveCount(0);
  release();
  await expect(refusal(page)).toBeVisible();
  await expect(here(page)).toBeVisible();
  await expect(tabs(page)).toHaveCount(1);
  await page.waitForTimeout(300);
  await expect(notes(page)).toHaveCount(0);
});

test("Close tab, one session closed and one refused: only the refused one comes back", async ({ page }) => {
  const { release, asked } = await heldCloses(page, (channel) => channel === CLAUDE_CHANNEL);
  await open(page);
  await row(page, CODEX).click();
  await row(page, CLAUDE).click({ modifiers: ["ControlOrMeta"] }); // beside, in the same tab
  await expect(tabs(page)).toHaveCount(1);
  await expect(tabs(page).first()).toContainText(CLAUDE);
  await closeTab(page, null);
  await expect.poll(asked).toEqual([CLAUDE_CHANNEL, CODEX_CHANNEL].sort());
  await expect(here(page)).toBeHidden();
  release();
  await expect(refusal(page)).toBeVisible();
  await expect(here(page)).toBeVisible();
  await expect(tabs(page)).toHaveCount(1);
  await expect(tabs(page).first()).toContainText(CLAUDE);
  await expect(tabs(page).first()).not.toContainText(CODEX);
});

test("Close tab refused while the reader opened a new tab: put back beside it, the new tab kept shown", async ({
  page,
}) => {
  const { release, asked } = await heldCloses(page);
  await open(page);
  await row(page, CODEX).click();
  await row(page, CLAUDE).click(); // a tab of its own
  await expect(tabs(page)).toHaveCount(2);
  await closeTab(page, CLAUDE);
  await expect.poll(asked).toEqual([CLAUDE_CHANNEL]);
  await expect(tabs(page)).toHaveCount(1);
  await page.locator(".lay-tab-add").click();
  await expect(tabs(page)).toHaveCount(2);
  release();
  await expect(refusal(page)).toBeVisible();
  await expect(tabs(page)).toHaveCount(3);
  await expect(tabs(page).nth(2)).toHaveAttribute("aria-selected", "true"); // the reader's new tab
  await expect(tabs(page).filter({ hasText: CLAUDE })).toHaveAttribute("aria-selected", "false");
});

/** Claude's pane taken into a window of its own (29.3), that window's page opened with its closes held. */
async function ownWindow(page: Page, refused: boolean) {
  const app = await desktopWindows(page);
  await open(page);
  await row(page, CLAUDE).click();
  await chat(page).locator("#pane-here > .pane-top").click({ button: "right" });
  await page.locator(".row-menu[role=menu]").getByRole("menuitem", { name: "Open in new window" }).click();
  await expect.poll(async () => (await app.asked()).length).toBe(1);
  const [{ spec }] = await app.asked();
  const own = await page.context().newPage();
  const ownApp = await desktopWindows(own);
  const held = await heldCloses(own, () => refused);
  await own.goto(`/?${new URLSearchParams({ window: JSON.stringify(spec) })}`);
  await expect(paneChat(own.locator("#pane-here")).locator("#panes .fl-grid")).toBeVisible();
  return { own, ownApp, ...held };
}

for (const refused of [true, false])
  test(`a window's last tab closed: the window waits for its session (${refused ? "refused: it stays" : "closed: it goes"})`, async ({
    page,
  }) => {
    const { own, ownApp, release, asked } = await ownWindow(page, refused);
    await closeTab(own, null);
    await expect.poll(asked).toEqual([CLAUDE_CHANNEL]);
    await own.waitForTimeout(300);
    expect(await ownApp.closed()).toBe(0);
    await expect(here(own)).toBeVisible();
    release();
    if (refused) {
      await expect(refusal(own)).toBeVisible();
      expect(await ownApp.closed()).toBe(0);
      await expect(tabs(own)).toHaveCount(1);
      await expect(here(own)).toBeVisible();
    } else await expect.poll(() => ownApp.closed()).toBe(1);
  });

test("a window's last pane: Close session waits for its session; refused, the pane and the window stay", async ({
  page,
}) => {
  const { own, ownApp, release, asked } = await ownWindow(page, true);
  await closeSession(own).click();
  await expect.poll(asked).toEqual([CLAUDE_CHANNEL]);
  await own.waitForTimeout(300);
  await expect(here(own)).toBeVisible();
  release();
  await expect(refusal(own)).toBeVisible();
  expect(await ownApp.closed()).toBe(0);
  await expect(here(own)).toBeVisible();
});

// A tab of two tasks side by side -- arranged (its `screen`) and mapped on the bar -- left for a new tab, then closed.
type Kept = {
  id: string;
  name: string;
  tasks: string[];
  screen: unknown;
  map?: { item: string }[];
  focus: string | null;
};
const stored = (page: Page, id: string) =>
  page.evaluate(
    (id) =>
      (JSON.parse(localStorage.getItem("ag-platform-layout") || '{"tabs":[]}').tabs as Kept[]).find(
        (t) => t.id === id,
      ) ?? null,
    id,
  );
const panes = (page: Page) => page.locator("#panes > .pane:visible").filter({ has: page.locator("iframe") });
async function boxes(page: Page) {
  const out: { x: number; y: number; width: number; height: number }[] = [];
  for (let i = 0; i < (await panes(page).count()); i++) out.push((await panes(page).nth(i).boundingBox())!);
  return out.sort((a, b) => a.x - b.x);
}
/** The tab shown made a split -- `first`'s row clicked, then `second`'s beside it -- its panes' boxes taken; a new tab then
 * shown, the split's tab left as stored: its id and its stored record. */
async function splitLeft(page: Page, first: string, second: string, before?: () => Promise<void>) {
  await open(page);
  await row(page, first).click();
  await before?.();
  await row(page, second).click({ modifiers: ["ControlOrMeta"] });
  await expect(tabs(page)).toHaveCount(1);
  await expect(panes(page)).toHaveCount(2);
  await page.mouse.move(700, 700);
  await page.waitForTimeout(300); // (placed: its map taken)
  const placed = await boxes(page),
    id = (await tabs(page).first().getAttribute("data-id"))!;
  await page.locator(".lay-tab-add").click();
  await expect(tabs(page)).toHaveCount(2);
  await expect.poll(async () => (await stored(page, id))?.map?.length ?? 0).toBeGreaterThanOrEqual(2);
  const kept = (await stored(page, id))!;
  expect(kept.screen).not.toBeNull();
  return { id, kept, placed };
}

test("a split tab closed and refused whole comes back as it was: stored arrangement, map and geometry", async ({
  page,
}) => {
  const { release, asked } = await heldCloses(page);
  const { id, kept, placed } = await splitLeft(page, CODEX, CLAUDE);
  await closeTab(page, CLAUDE);
  await expect.poll(asked).toEqual([CLAUDE_CHANNEL, CODEX_CHANNEL].sort());
  await expect(tabs(page)).toHaveCount(1);
  release();
  await expect(refusal(page)).toBeVisible();
  await expect(tabs(page)).toHaveCount(2);
  await expect(tabs(page).nth(1)).toHaveAttribute("aria-selected", "true"); // the new tab, still shown
  await expect.poll(() => stored(page, id)).toEqual(kept);
  await tabs(page).first().click();
  await expect(panes(page)).toHaveCount(2);
  await expect
    .poll(async () =>
      (await boxes(page)).map((b, i) => Math.round(Math.abs(b.x - placed[i].x) + Math.abs(b.width - placed[i].width))),
    )
    .toEqual([0, 0]);
});

test("a split tab with one session closed and one refused: its arrangement and map not kept, the refused one back alone", async ({
  page,
}) => {
  const { release, asked } = await heldCloses(page, (channel) => channel === CLAUDE_CHANNEL);
  const { id, kept } = await splitLeft(page, CODEX, CLAUDE);
  expect(kept.tasks).toHaveLength(2);
  await closeTab(page, CLAUDE);
  await expect.poll(asked).toEqual([CLAUDE_CHANNEL, CODEX_CHANNEL].sort());
  release();
  await expect(refusal(page)).toBeVisible();
  await expect.poll(async () => (await stored(page, id))?.tasks.length).toBe(1);
  const back = (await stored(page, id))!;
  expect(back.tasks[0]).toContain(CLAUDE_CHANNEL);
  expect(back.screen).toBeNull();
  expect(back.map).toBeUndefined();
  await expect(tabs(page).first()).not.toContainText(CODEX);
  await tabs(page).first().click();
  await expect(panes(page)).toHaveCount(1);
  await expect(here(page)).toBeVisible();
  await expect.poll(async () => (await stored(page, id))?.map?.map((c) => c.item)).toEqual([CLAUDE_CHANNEL]);
});

test("a split tab whose app closes (its task gone, its agent rekeyed) and whose sessions are refused: back unarranged", async ({
  page,
}) => {
  const { release, asked } = await heldCloses(page);
  const { id, kept } = await splitLeft(page, CLAUDE, CODEX, async () => {
    await addNotepad(page, row(page, CLAUDE));
    await expect(notes(page)).toHaveCount(1);
    await page.mouse.move(700, 700);
  });
  expect(kept.tasks.some((k) => k.includes(CLAUDE_CHANNEL))).toBe(false); // (Claude in the Notepad's task)
  await closeTab(page, CODEX);
  await expect.poll(asked).toEqual([CLAUDE_CHANNEL, CODEX_CHANNEL].sort());
  release();
  await expect(refusal(page)).toBeVisible();
  await expect.poll(async () => (await stored(page, id))?.tasks.some((k) => k.includes(CLAUDE_CHANNEL))).toBe(true);
  const back = (await stored(page, id))!;
  expect(back.tasks).toHaveLength(2);
  expect(back.screen).toBeNull();
  expect(back.map).toBeUndefined();
  await tabs(page).first().click();
  await expect(panes(page)).toHaveCount(2);
  await expect(notes(page)).toHaveCount(0);
});
