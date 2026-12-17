// WHAT A PANE SAYS BEFORE ITS DATA HAS COME: after a reload, till the home has come, the pane is not known to be empty --
// it says "Loading…", never "No actors yet" (features/layout/main-view.ts's renderPane); and Chat drawn before both its
// files and the server's view of the conversation have come (a reload, an actor shown for the first time) says
// "Loading…", not that its view failed (apps/chat's chat/view.ts's turnsOf: no turns yet). A pane minimized says "Loading…"
// till its last two lines have come (apps/chat's chat/files-view.ts's linesDue), not its strip drawn without them, which
// grows as they come and moves the line above it -- unless its files can't be loaded: its strip then, with none.
import type { Page } from "@playwright/test";
import { chat, chatDocument, expect, lighthouseHeld, lighthouseRouted, test } from "./test";
import { CLAUDE, open } from "./home";
import { addNotepad } from "./task-home";
import { side } from "./sidebar";

const row = (page: Page, text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });

/** Every text the work area showed from now on, each change of it seen as it is drawn (kept in the page as `__said`). */
const WATCH = () => {
  const said: string[] = ((window as unknown as { __said: string[] }).__said = []);
  const look = () => {
    const at = document.getElementById("panes");
    if (at) said.push(at.innerText);
  };
  const start = () => {
    look();
    // (a document with no body by then -- a frame's, in Firefox -- watched whole, or not at all)
    const root = document.body || document.documentElement;
    if (root) new MutationObserver(look).observe(root, { subtree: true, childList: true, characterData: true });
  };
  if (document.body) start();
  else document.addEventListener("DOMContentLoaded", start);
};
/** What every document of the page kept of `__said`: the page's own and its frames' (Chat's panel among them). */
async function allFrames<T>(page: Page, read: () => T[]): Promise<T[]> {
  const each = await Promise.all(page.frames().map((f) => f.evaluate(read).catch(() => [] as T[])));
  return each.flat();
}
const said = async (page: Page) =>
  (await allFrames(page, () => (window as unknown as { __said?: string[] }).__said ?? [])).join("\n---\n");
const held = (ms: number) => new Promise((done) => setTimeout(done, ms));

test("a reload says Loading… till the home has come, then the agent it showed -- never that there are no agents", async ({
  page,
}) => {
  const failed: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" && /turns/.test(m.text())) failed.push(m.text());
  });
  await open(page);
  await row(page, CLAUDE).click();
  await expect(chat(page).locator("#panes .fl-grid")).toBeVisible();
  await lighthouseHeld(page, (call) => call === "home.watch" && 1500); // the home slow to come, as a big one is
  await page.addInitScript(WATCH);
  await page.reload();
  await expect(chat(page).locator("#main .empty")).toHaveText("Loading…");
  await expect(chat(page).locator("#panes .fl-grid")).toBeVisible({ timeout: 10_000 }); // the actor shown again
  const all = await said(page);
  expect(all).not.toContain("No agents yet");
  expect(all).not.toContain("view failed");
  expect(failed).toEqual([]);
});

test("an agent shown for the first time is drawn as its view comes, its files still to come -- never that its view failed", async ({
  page,
}) => {
  let slow = false; // (the page's connection routed as it opens: before the page is)
  await lighthouseHeld(page, (call) => slow && call === "agents.files" && 30_000); // (its files held past the test)
  await open(page); // a fresh page shows Codex by itself: its files loaded
  await expect(chat(page).locator("#panes .fl-grid")).toBeVisible();
  slow = true;
  await (await chatDocument(page)).evaluate(WATCH); // (its frame aimed at the actor clicked: the same frame)
  await row(page, CLAUDE).click(); // not shown on this page before
  // its conversation drawn from its view, its files not come (step 36: not waited for, 1-1.7 s more on an open)
  await expect(chat(page).locator("#panes .fl-grid")).toBeVisible();
  await expect(chat(page).locator("#panes .chat-frame.files")).toContainText("Reply with just: ok");
  await expect(chat(page).locator("#panes .chat-frame.files")).not.toContainText("Loading…");
  expect(await said(page)).not.toContain("view failed");
});

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
const strip = (page: Page) => chat(page).locator("#main > .chat.mini");
const lines = (page: Page) => strip(page).locator(".mini-hist .mh-row");

/** Claude's pane under a Notepad, minimized by its button, its two lines shown; what Claude's pane draws from -- its
 * files, the view of it (Chat's agents.view, its actor in it: Chat's panel's connection) -- then held while `hold.on`
 * (each let go by `free`), or, with `never`, its files refused and its views dropped for good. */
async function minimizedClaude(page: Page, never = false) {
  const hold = { on: false, held: [] as (() => void)[] };
  const r = await lighthouseRouted(page);
  r.calls.push((call, args, go) => {
    if (!hold.on || call !== "agents.files" || args.channel !== CLAUDE_CHANNEL) return false;
    if (never) go.refuse("refused", "held");
    else hold.held.push(() => go.pass());
    return true;
  });
  r.changes.push((call, args, item, later) => {
    if (!hold.on || call !== "agents.view" || args.channel !== CLAUDE_CHANNEL || !("chat" in item)) return item;
    if (!never) hold.held.push(() => later(item));
    return null;
  });
  await open(page);
  const claude = row(page, CLAUDE);
  await claude.click();
  await addNotepad(page, claude);
  await chat(page).locator("button[aria-label='Collapse chat']:visible").first().click();
  await expect(lines(page)).toHaveCount(2);
  return {
    hold,
    free: () => {
      hold.on = false;
      for (const f of hold.held.splice(0)) f();
    },
  };
}
/** Each moment the page's own pane was a minimized strip from now on, with how many of its lines (as `__strips`). */
const WATCH_STRIP = () => {
  const seen: number[] = ((window as unknown as { __strips: number[] }).__strips = []);
  const look = () => {
    const s = document.querySelector("#main > .chat.mini");
    if (s) seen.push(s.querySelectorAll(".mini-hist .mh-row").length);
  };
  const start = () => new MutationObserver(look).observe(document.body, { subtree: true, childList: true });
  if (document.body) start();
  else document.addEventListener("DOMContentLoaded", start);
};
const strips = (page: Page) => allFrames(page, () => (window as unknown as { __strips?: number[] }).__strips ?? []);

test("a pane minimized says Loading… after a reload till its last lines have come, then its strip, with them", async ({
  page,
}) => {
  const { hold, free } = await minimizedClaude(page);
  await page.addInitScript(WATCH_STRIP);
  hold.on = true;
  await page.reload();
  await expect(chat(page).locator("#main .empty")).toHaveText("Loading…");
  await held(1500); // its files, its actor and its views slow to come
  expect(await strips(page)).toEqual([]); // no strip drawn meanwhile
  free();
  await expect(lines(page)).toHaveCount(2);
  expect(new Set(await strips(page))).toEqual(new Set([2])); // its strip drawn with its lines, never without
});

test("a pane minimized whose files can't be loaded shows its strip after a reload all the same, with no lines", async ({
  page,
}) => {
  const { hold } = await minimizedClaude(page, true);
  hold.on = true;
  await page.reload();
  await expect(strip(page)).toHaveCount(1); // its files' load failed: not left saying Loading…
  await expect(lines(page)).toHaveCount(0);
  await expect(strip(page).locator(".mini-me")).toBeVisible(); // its avatar alone, the way back to its chat
});
