// A new actor started from the Sidebar's "+" -- really started, in a directory that is there -- is shown with its message
// box ready to write in at once: the box waits on the actor as the home lists it (agents.view's `actor`), never on the
// first read of its conversation (agents.view's `chat`), which on a big home is the slow one (a new channel's newest
// event of the conversation was looked for back through every channel's rows). Here that read is held back on Chat's
// own connection, every item of its stream after it with it, as a slow read holds them: the box comes all the same,
// within START_MS of the click, while the conversation still says "Loading…"; then the conversation comes.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { Page } from "@playwright/test";
import { GATHERER } from "./home";
import { openSidebar, popupPage, side, sideMenu, sidebarAs, folderLine } from "./sidebar";
import { chat, expect, lighthouseRouted, test } from "./test";

type Home = Record<string, unknown>;
type Args = Record<string, unknown>;
type Item = Record<string, unknown>;
type Group = { name: string; agents: Record<string, unknown>[] };

/** The longest from the click to the new actor's message box, ready: under HELD_MS, so a box that waited for its
 * conversation's read -- the regression this guards -- can never pass; with room for a loaded machine's slower page
 * (3 s was missed at 3.9 s at load ~50, the box not waiting). */
const START_MS = 6000;
/** How long the first read of its conversation is held: longer than START_MS. */
const HELD_MS = 9000;

/** Chat's own connection: once `hold.on`, each agents.view stream's first {chat} held back HELD_MS, and every item of
 * that stream after it with it, in order -- as a read of the conversation that takes that long holds them. */
async function slowConversation(page: Page) {
  const hold = { on: false, held: 0 };
  const r = await lighthouseRouted(page);
  const waiting = new Map<Args, Item[]>(); // a stream held (by its args): what came, in order
  const done = new Set<Args>();
  r.changes.push((call, args, item, later) => {
    if (call !== "agents.view" || !hold.on || done.has(args)) return item;
    const queue = waiting.get(args);
    if (queue) {
      queue.push(item);
      return null;
    }
    if (!("chat" in item)) return item;
    hold.held += 1;
    const held: Item[] = [item];
    waiting.set(args, held);
    setTimeout(() => {
      waiting.delete(args);
      done.add(args); // (its first {chat} alone)
      for (const x of held) later(x);
    }, HELD_MS);
    return null;
  });
  return hold;
}

test("a new agent started from the Sidebar's + is shown with its message box ready at once, not after the first read of its conversation", async ({
  page,
}) => {
  const cwd = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "start-usable-")));
  // the Sidebar's home with Claude Code running here and the group's actors in `cwd`: its "+" starts there
  await sidebarAs(page, {
    home: (home: Home) => {
      for (const g of home.gatherers as Group[]) if (g.name === GATHERER) for (const a of g.agents) a.cwd = cwd;
      home.harnesses = ["claude"];
      const info = home.harness_info as Record<string, Record<string, unknown>>;
      info.claude = { ...info.claude, runs: true };
      return home;
    },
  });
  const hold = await slowConversation(page);
  try {
    await openSidebar(page);
    const row = folderLine(page, GATHERER); // (the test group's folder: step 35, what its box became)
    await row.hover();
    await row.locator("button.new-actor").click();
    const item = sideMenu(page)
      .getByRole("menuitem")
      .filter({ has: popupPage(page).locator(".nm", { hasText: /^Agent$/ }) });
    await expect(item).toHaveCount(1);
    hold.on = true;
    const clicked = Date.now();
    await item.click();
    // its pane, its box ready to write in -- while its conversation is still being read
    const box = chat(page).locator("#composer-text");
    const tab = page.locator(".lay-tabs:visible .lay-tab[aria-selected=true] .lay-name");
    await expect(tab).toHaveText("No message yet", { timeout: START_MS });
    await expect(box).toBeEnabled({ timeout: START_MS });
    const took = Date.now() - clicked;
    expect(
      took,
      `the box ready ${took} ms after the click (at most ${START_MS}; load ${os.loadavg()[0].toFixed(1)})`,
    ).toBeLessThan(START_MS);
    await expect(chat(page).getByText("Loading…")).toBeVisible();
    await expect.poll(() => hold.held).toBe(1); // (its conversation come by now, or soon: held)
    await box.fill("typed while it loads");
    // then its conversation: none yet
    await expect(chat(page).locator(".fl-hello")).toBeVisible({ timeout: HELD_MS + 5000 });
    await expect(box).toHaveValue("typed while it loads");
    // started with its own executor (step 25), in a task of the two: an app with no panel, so none opened above it
    await expect(page.locator(".app-pane[data-app=executor]")).toHaveCount(0);
    // -- and none shown (25.3): the agent alone in the list, its own row, no task's, and no row of its executor's; one
    // box in its tab's map; its own tile in the rail
    type Open = { app: string; agent?: string; id: string };
    const now = (await (await page.request.get("/api/home")).json()) as {
      gatherers: { agents: { channel: string; session?: { cwd: string } }[] }[];
      instances: Record<string, Open>;
    };
    const channel = now.gatherers.flatMap((g) => g.agents).find((a) => a.session?.cwd === cwd)?.channel ?? "";
    const own = Object.values(now.instances).find((i) => i.app === "executor" && i.agent === channel);
    expect(own).toBeTruthy(); // (its own executor, in its task)
    const cards = (where: string, end: string) =>
      side(page)
        .locator(`${where} [data-card]`)
        .evaluateAll(
          (els, e) =>
            els.filter((x) => (x as HTMLElement).dataset.card?.endsWith(`\u0000${e}`)).map((x) => x.className),
          end,
        );
    await expect.poll(() => cards("#agents", channel)).toEqual([expect.not.stringMatching(/\btask\b/)]);
    expect(await cards("#agents", `app:${own!.id}`)).toEqual([]);
    const map = page.locator(".lay-tabs:visible .lay-tab[aria-selected=true] .lay-mcell");
    await expect(map).toHaveCount(1);
    await expect(page.locator(".lay-tabs:visible .lay-tab[aria-selected=true] .lay-mcell.app")).toHaveCount(0);
    await side(page).locator("#agents .lb-fold").click();
    await expect.poll(() => cards("#rail", channel)).toEqual([expect.not.stringMatching(/\br-task\b/)]);
    expect(await cards("#rail", `app:${own!.id}`)).toEqual([]);
  } finally {
    // the actor started forgotten, never having had a message: the home as it was for the tests after
    type Listed = { session?: { session_id: string; cwd: string } };
    const home = (await (await page.request.get("/api/home")).json()) as { gatherers: { agents: Listed[] }[] };
    const sessions = home.gatherers.flatMap((g) => g.agents.flatMap((a) => (a.session ? [a.session] : [])));
    for (const s of sessions.filter((x) => x.cwd === cwd))
      await page.request.post("/api/discard", { data: { session_id: s.session_id } });
    fs.rmSync(cwd, { recursive: true, force: true });
  }
});
