// A visualization in the list of artifacts under the conversation, gone to by a click wherever its reply is hidden: in a
// turn before the latest few (not drawn yet), in a turn folded, in a message behind its turn's "+ other messages".
// The turn it is in shown whole, the visualization brought into view.
import { createHash } from "node:crypto";
import type { Page } from "@playwright/test";
import { chat, chatAs, expect, oneProcess, test } from "./test";
import { CLAUDE, openActor } from "./home";

oneProcess(); // (clicks across frames: e2e/test.ts)

const SOURCE = (n: number) => `<div class="viz" style="height:120px">Chart of turn ${n}</div>`;
const fence = (n: number) => "```html\n" + SOURCE(n) + "\n```";
/** Its key, as the agent layer's finder makes it: "html:" and the first 16 hex of its source's SHA-1. */
const keyOf = (n: number) => "html:" + createHash("sha1").update(SOURCE(n)).digest("hex").slice(0, 16);
const art = (n: number, title: string) => ({
  kind: "html",
  key: keyOf(n),
  title,
  action: "made",
  version: null,
  show: { index: 0 },
  at: null,
  row: null,
  n,
});

/** The Claude Code actor's turns with a visualization in three of them: turn 2 (before the latest few, not drawn), turn
 * 12 (an earlier turn, folded) and turn 14 (whole, but its visualization in its first message, behind its "+" with the
 * thoughts after it). Each as read whole: what this sends of a turn is what it did -- not one held by its message alone
 * (step 36's `bare`, which the server's first read says of its earlier turns), whose reading-whole is asked of the
 * server and answered here with the turn as it is. */
const withCharts = (turns: Record<string, unknown>[]) =>
  turns.map((held) => {
    const t = { ...held };
    delete t.bare;
    const n = t.n as number;
    if (n === 2 || n === 12) return { ...t, replies: [{ kind: "text", text: `Here it is:\n\n${fence(n)}` }] };
    if (n === 14)
      return {
        ...t,
        replies: [
          { kind: "text", text: `A first look:\n\n${fence(n)}` },
          ...["One.", "Two.", "Three."].map((x) => ({ kind: "thinking", texts: [x] })),
          { kind: "text", text: "That's all." },
        ],
      };
    return t;
  });
const ARTIFACTS = [art(14, "Turn fourteen"), art(12, "Turn twelve"), art(2, "Turn two")];

/** Its conversation so, the three listed under it -- the view sending its turns from `from` on alone (as the server's
 * does past its window: the earlier fetched as they are needed, `/api/chat/<channel>?from=&to=`, answered here once
 * `held` is let go). */
async function charted(page: Page, from = 0, held: Promise<void> = Promise.resolve()) {
  let all: Record<string, unknown>[] = [];
  let revision: unknown;
  await chatAs(page, (v) => {
    // The panel subscribes to the latest five turns. Supply the fixture's
    // earlier chart turns by their absolute indices, as its range route does.
    revision = v.history_revision;
    const prefix = Array.from({ length: Number(v.turns_from ?? 0) }, (_, n) => ({
      n,
      row_id: 100 + n,
      text: `Fixture question ${n}`,
      kind: "user",
      calls: 0,
      replies: [],
    }));
    all = withCharts([...prefix, ...(v.turns as Record<string, unknown>[])]);

    return { ...v, turns: all.slice(from), turns_from: from, turns_count: all.length, artifacts: ARTIFACTS };
  });
  const fetched: [number, number][] = [];
  await page.route(/\/api\/chat\/[^/?]+\?/, async (route) => {
    const q = new URL(route.request().url()).searchParams;
    const [a, b] = [Number(q.get("from")), Number(q.get("to"))];
    fetched.push([a, b]);
    await held;
    await route.fulfill({
      json: { history_revision: revision, turns: all.slice(a, b), turns_from: a, turns_count: all.length },
    });
  });
  return fetched;
}

const turn = (page: Page, n: number) => chat(page).locator(`#main #fl-turn-${n}`);

/** The card named `title` in the list of artifacts under the conversation, clicked (the list opened first). */
async function goTo(page: Page, title: string) {
  const head = chat(page).locator("#main .fl-below .art-sec > .fl-h");
  if ((await head.getAttribute("aria-expanded")) !== "true") await head.click();
  await chat(page).locator("#main .fl-below .art-list .art-card", { hasText: title }).click();
}

test("a visualization clicked in the list of artifacts: its turn drawn and shown whole, the visualization in view", async ({
  page,
}) => {
  await charted(page);
  await openActor(page, CLAUDE);
  await expect(chat(page).locator("#main .fl-earlier")).toHaveText("11 earlier turns · scroll up for more");
  await expect(turn(page, 12)).toHaveClass(/\bfolded\b/);
  await expect(turn(page, 14).locator(".fl-more")).toHaveText("+2 other messages");
  await expect(turn(page, 14).locator(".md-html")).toHaveCount(0);

  // behind the + of a turn shown whole: its folded messages all shown
  await goTo(page, "Turn fourteen");
  await expect(turn(page, 14).locator(".md-html")).toBeInViewport();
  await expect(turn(page, 14).locator(".fl-more")).toHaveAttribute("aria-expanded", "true");

  // in a turn folded: the turn shown whole
  await goTo(page, "Turn twelve");
  await expect(turn(page, 12)).not.toHaveClass(/\bfolded\b/);
  await expect(turn(page, 12).locator(".md-html")).toBeInViewport();

  // before the latest few: drawn, and brought into view
  await goTo(page, "Turn two");
  await expect(turn(page, 2).locator(".md-html")).toBeInViewport();
});

test("a visualization in a turn the page has not fetched yet: fetched, drawn and brought into view", async ({
  page,
}) => {
  let letGo = () => {};
  const held = new Promise<void>((r) => (letGo = r));
  const fetched = await charted(page, 10, held); // turns 10 to 15 sent alone; the earlier ones not answered yet
  await openActor(page, CLAUDE);
  await expect(turn(page, 2).locator(".md-html")).toHaveCount(0);
  await goTo(page, "Turn two");
  letGo();
  await expect(turn(page, 2).locator(".md-html")).toBeInViewport();
  expect(fetched.some(([a, b]) => a <= 2 && b > 2)).toBe(true);
});
