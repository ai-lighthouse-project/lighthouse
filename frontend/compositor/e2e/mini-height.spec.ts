// A minimized pane AS TALL AS ITS STRIP (apps/chat's frame/mini.ts: ui.compact_height): what grows in the strip in a
// frame as it was -- the box's lines typed, what the agent asks over the box -- told the page, so the frame grows with it
// and nothing of the strip is past its top; shrunk again, the frame as it was. What the agent asks, no taller than the
// most the page gives a small form (240px): its body scrolls.
import type { Page } from "@playwright/test";
import { chat, expect, lighthouseAs, homeAs, test } from "./test";
import { CLAUDE, openActor } from "./home";
import { addNotepad } from "./task-home";
import { side } from "./sidebar";

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
const ASK = {
  kind: "question",
  call: "call-1",
  at: 1,
  questions: [
    {
      question: "Which fruit do you prefer?",
      options: ["Apple", "Pear", "Plum", "Fig", "Kiwi", "Mango"].map((label) => ({ label, description: `A ${label}` })),
    },
  ],
};

// the frame's height on the page; the strip's in it, and how far its top is from the frame's
const sizes = async (page: Page) => {
  const frame = await page
    .locator("#pane-here iframe.app-frame")
    .evaluate((f: HTMLElement) => Math.round(f.getBoundingClientRect().height));
  const s = await chat(page)
    .locator("#main > .chat.mini")
    .evaluate((n: HTMLElement) => {
      const r = n.getBoundingClientRect();
      return { strip: Math.ceil(r.height), top: Math.round(r.top) };
    });
  return { frame, ...s };
};

test("a minimized pane grows with what grows in its strip -- lines typed, a question -- and shrinks back", async ({
  page,
}) => {
  await lighthouseAs(page, { "agents.interrupt": () => null });
  let asking = false;
  const homes = await homeAs(page, (home) => {
    for (const g of home.gatherers as { agents: Record<string, unknown>[] }[])
      for (const a of g.agents)
        if (a.channel === CLAUDE_CHANNEL)
          Object.assign(a, {
            session: { ...((a.session as object) || {}), session_id: CLAUDE_CHANNEL, terminal: true, status: "idle" },
            running: true,
            chattable: true,
            ...(asking ? { status: "asking", asking: ASK } : { status: "running", asking: null }),
          });
    return home;
  });
  await openActor(page, CLAUDE);
  await expect.poll(() => homes.sent()).toBe(true);
  homes.again();
  await addNotepad(page, side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE }));
  await chat(page).locator("button[aria-label='Collapse chat']:visible").first().click();
  await expect(chat(page).locator("#main > .chat.mini")).toHaveCount(1);
  await expect.poll(async () => (await sizes(page)).top).toBe(0);
  const at = await sizes(page);
  expect(at.frame).toBe(at.strip);

  // lines typed in its box: the frame as tall as the strip, its top in sight
  const box = chat(page).locator("#composer-text");
  await box.fill("one\ntwo\nthree\nfour\nfive");
  await expect.poll(async () => (await sizes(page)).frame).toBeGreaterThan(at.frame);
  let now = await sizes(page);
  expect(now.frame).toBe(now.strip);
  expect(now.top).toBe(0);
  await box.fill("");
  await expect.poll(async () => (await sizes(page)).frame).toBe(at.frame);

  // the agent asks: the question over the box, in sight, the strip within the most the page gives (its body scrolls)
  asking = true;
  homes.again();
  const note = chat(page).locator("#main > .chat.mini .asking-note");
  await expect(note).toContainText("Which fruit do you prefer?");
  await expect.poll(async () => (await sizes(page)).frame).toBeGreaterThan(at.frame);
  now = await sizes(page);
  expect(now.strip).toBeLessThanOrEqual(240);
  expect(now.frame).toBe(now.strip);
  expect(now.top).toBe(0);
  expect(await note.locator(".body").evaluate((b) => b.scrollHeight > b.clientHeight)).toBe(true);

  // answered: as it was
  asking = false;
  homes.again();
  await expect(note).toHaveCount(0);
  await expect.poll(async () => (await sizes(page)).frame).toBe(at.frame);
});
