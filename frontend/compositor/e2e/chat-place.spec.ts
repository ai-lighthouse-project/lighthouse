// CHAT KEEPS THE READER'S PLACE (apps/chat's chat/follow.ts): the conversation is where the reader left it -- at its end,
// or a turn at a place on the screen -- whatever its pane went through meanwhile: its screen tab left and shown again
// (the page's own pane showing the other tab's actor meanwhile: its conversation taken from the page and put back),
// another actor shown in its pane by ⌥ and this one again, the pane minimized and shown whole, new turns come while it
// was away, its window made narrower. Read to its end: at its end, the new turns too. Further up: the same turn where
// it was -- by the turn, not by the pixels: what is drawn around it may have changed -- its earlier turns pulled in still
// drawn. A pane beside the page's own the same: its screen tab left and shown again, the pane held out of sight
// meanwhile, its frame as it is. (Its pane out of sight and shown again: chat-place-shown.spec.ts.)
import type { FrameLocator, Page } from "@playwright/test";
import { chat, chatAs, expect, oneProcess, paneChat, test } from "./test";
import { AT, CLAUDE, CODEX, openActor } from "./home";
import { addNotepad } from "./task-home";
import { side } from "./sidebar";

oneProcess(); // (wheels and pulls across frames: e2e/test.ts)

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
/** A pane's Chat: the page's own pane's (`chat`), or another's. */
type At = (page: Page) => FrameLocator;
const talk = (page: Page, at: At = chat) => at(page).locator("#main .fl-talk");
/** The Chat of the pane beside the page's own. */
const beside: At = (page) => paneChat(page.locator("#panes > .pane:not(#pane-here):not(.lay-held)").first());
const BESIDE = process.platform === "darwin" ? "Meta" : "Control";
const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");
const row = (page: Page, text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });

interface Place {
  fromEnd: number;
  turn: string;
  y: number;
  drawn: string;
}
/** Where the reader is: how far from its end, the first turn whose bottom is in sight and how far below the box's top
 * its top is, and the turns drawn. */
const placeOf = (page: Page, at: At = chat): Promise<Place> =>
  talk(page, at).evaluate((n) => {
    const top = n.getBoundingClientRect().top;
    const turns = [...n.querySelectorAll<HTMLElement>(".fl-item > .fl-turn")];
    const at = turns.find((t) => t.getBoundingClientRect().bottom > top + 1);
    return {
      fromEnd: Math.round(n.scrollHeight - n.scrollTop - n.clientHeight),
      turn: at?.id ?? "",
      y: at ? Math.round(at.getBoundingClientRect().top - top) : 0,
      drawn: turns.map((t) => t.id.slice(8)).join(" "),
    };
  });
/** The place once it holds still (a wheel's scroll run out). */
async function settled(page: Page, at: At = chat): Promise<Place> {
  let was = "";
  for (;;) {
    await page.waitForTimeout(150);
    const p = await placeOf(page, at);
    if (JSON.stringify(p) === was) return p;
    was = JSON.stringify(p);
  }
}
/** The conversation where the reader left it, `was` -- and there still a moment later (nothing moves it after). */
async function backAt(page: Page, was: Place, at: At = chat) {
  const same = (p: Place) =>
    was.fromEnd <= 1 ? { end: p.fromEnd <= 1 } : { end: p.fromEnd <= 1, turn: p.turn, y: p.y, drawn: p.drawn };
  await expect.poll(async () => same(await placeOf(page, at))).toEqual(same(was));
  await page.waitForTimeout(600);
  expect(same(await placeOf(page, at))).toEqual(same(was));
}

/** The page's clock moved on by a second: a pull counts only a while after the conversation reached its top. */
async function later(page: Page) {
  const now = await page.evaluate(() => Date.now());
  await page.clock.setFixedTime(new Date(now + 1000));
}
/** Claude's conversation, its box shorter than it: read to its end. */
async function atItsEnd(page: Page): Promise<Place> {
  await page.setViewportSize({ width: 1300, height: 440 });
  await openActor(page, CLAUDE);
  return toItsEnd(page);
}
/** Claude's conversation (in pane `at`), its box shorter than it, read to its end. */
async function toItsEnd(page: Page, at: At = chat): Promise<Place> {
  await expect(at(page).locator("#main .fl-earlier")).toHaveText("11 earlier turns · scroll up for more");
  await talk(page, at).hover();
  await page.mouse.wheel(0, 2000);
  const p = await settled(page, at);
  expect(p.fromEnd).toBeLessThanOrEqual(1);
  expect(await talk(page, at).evaluate((n) => n.scrollTop)).toBeGreaterThan(0); // longer than its box
  return p;
}
/** Claude's conversation (in pane `at`) with its earlier turns pulled in, read halfway down: a turn at the top, not its
 * end. */
async function halfway(page: Page, at: At = chat): Promise<Place> {
  for (const left of ["6 earlier turns · scroll up for more", "1 earlier turn · scroll up for more", null]) {
    await talk(page, at).evaluate((n) => (n.scrollTop = 0));
    await talk(page, at).hover();
    await page.mouse.wheel(0, -200);
    await page.waitForTimeout(100);
    await later(page);
    await page.mouse.wheel(0, -200);
    if (left) await expect(at(page).locator("#main .fl-earlier")).toHaveText(left);
    else await expect(at(page).locator("#main .fl-earlier")).toHaveCount(0);
  }
  await talk(page, at).evaluate((n) => (n.scrollTop = 0));
  await settled(page, at);
  const span = await talk(page, at).evaluate((n) => n.scrollHeight - n.clientHeight);
  expect(span).toBeGreaterThan(300); // (room to be halfway, far from either end)
  await page.mouse.wheel(0, Math.round(span / 2)); // the reader's own scroll down, halfway
  const p = await settled(page, at);
  expect(p.fromEnd).toBeGreaterThan(100);
  expect(p.drawn).toBe(Array.from({ length: 16 }, (_, n) => n).join(" "));
  return p;
}
const upIt = async (page: Page): Promise<Place> => (await atItsEnd(page), halfway(page));

/** Codex's task shown in a tab of its own (the page's own pane showing it), then Claude's tab again. */
async function otherTabAndBack(page: Page) {
  await row(page, CODEX).click();
  await expect(tabs(page)).toHaveCount(2);
  await expect(chat(page).locator("#main #fl-turn-8")).toContainText("Spawn one subagent");
  await tabs(page).nth(0).click();
  await expect(chat(page).locator("#main #fl-turn-15")).toContainText("probe-greet");
}

for (const [where, readTo] of [
  ["at its end", atItsEnd],
  ["further up", upIt],
] as const) {
  test(`${where}: its screen tab left and shown again, the conversation is where the reader left it`, async ({
    page,
  }) => {
    const was = await readTo(page);
    await otherTabAndBack(page);
    await backAt(page, was);
    await otherTabAndBack(page); // and again
    await backAt(page, was);
  });

  test(`${where}: another agent shown in its pane (⌥) and this one again, the conversation is where the reader left it`, async ({
    page,
  }) => {
    const was = await readTo(page);
    await row(page, CODEX).click({ modifiers: ["Alt"] });
    await expect(chat(page).locator("#main #fl-turn-8")).toContainText("Spawn one subagent");
    await expect(tabs(page)).toHaveCount(1);
    await row(page, CLAUDE).click({ modifiers: ["Alt"] });
    await expect(chat(page).locator("#main #fl-turn-15")).toContainText("probe-greet");
    await backAt(page, was);
  });

  test(`${where}: new turns come while its tab is left, the conversation is where the reader left it`, async ({
    page,
  }) => {
    let more = 0;
    // Claude's conversation with `more` turns after its own, the latest over
    const sent = await chatAs(page, (v, of) => {
      if (of.channel !== CLAUDE_CHANNEL || !more) return v;
      const turns = v.turns as { n: number }[];
      const count = Number(v.turns_count ?? turns.length);
      const added = Array.from({ length: more }, (_, i) => {
        const n = count + i;
        return {
          n,
          row_id: 900_000 + n,
          at: AT + n,
          end: AT + n + 5,
          text: `And then ${n}?`,
          kind: "user",
          replies: [{ kind: "text", text: `Then ${n + 1}, and a line\n\nunder it, and another.` }],
          calls: 0,
        };
      });
      return {
        ...v,
        turns: [...turns, ...added],
        turns_count: count + more,
        current: { state: "done", turn: count + more - 1 },
      };
    });
    const was = await readTo(page);
    await row(page, CODEX).click();
    await expect(tabs(page)).toHaveCount(2);
    more = 2;
    sent.again();
    await tabs(page).nth(0).click();
    await expect(chat(page).locator("#main #fl-turn-17")).toContainText("And then 17?");
    if (was.fromEnd <= 1) await backAt(page, was);
    else await backAt(page, { ...was, drawn: `${was.drawn} 16 17` });
  });
}

test("at its end: scrolled up a little, the conversation stays where the reader put it as a reply streams in below", async ({
  page,
}) => {
  let lines = 0;
  // Claude's latest turn, its reply streaming in: `lines` lines of it so far
  const sent = await chatAs(page, (v, of) => {
    if (of.channel !== CLAUDE_CHANNEL || !lines) return v;
    const turns = v.turns as { replies?: unknown[] }[];
    const last = turns[turns.length - 1];
    const text = Array.from({ length: lines }, (_, i) => `Streamed line ${i}.`).join("\n\n");
    return {
      ...v,
      turns: [...turns.slice(0, -1), { ...last, replies: [...(last.replies || []), { kind: "text", text }] }],
    };
  });
  const streams = async (to: number) => {
    lines = to;
    sent.again();
    await expect(chat(page).locator("#main .fl-turn", { hasText: `Streamed line ${to - 1}.` })).toHaveCount(1);
  };
  await atItsEnd(page);
  await talk(page).hover();
  await page.mouse.wheel(0, -15); // up a little: still within END_PX of the end
  const was = await settled(page);
  expect(was.fromEnd).toBeGreaterThan(5);
  expect(was.fromEnd).toBeLessThan(40);
  for (const to of [1, 2, 3, 4]) await streams(to); // each line not putting the reader back at the end
  await backAt(page, was);
  expect((await placeOf(page)).fromEnd).toBeGreaterThan(was.fromEnd + 40);
  await page.mouse.wheel(0, 2000); // down to the end again: followed there
  expect((await settled(page)).fromEnd).toBeLessThanOrEqual(1);
  for (const to of [5, 6]) await streams(to);
  await expect.poll(async () => (await placeOf(page)).fromEnd).toBeLessThanOrEqual(1);
});

/** Where turn `n`'s top was in each frame painted while `change` came and what it brought eased in (Eased.tsx): read by a
 * ResizeObserver made now -- after the page's own, so after the conversation's end kept and the rows' margin put on --
 * the last read of each frame kept. */
async function framesOf(page: Page, n: number, change: () => unknown): Promise<number[]> {
  await talk(page).evaluate((box, n) => {
    const at: number[][] = [[]];
    const read = () => at[at.length - 1].push(box.querySelector(`#fl-turn-${n}`)!.getBoundingClientRect().top);
    const frame = () => {
      at.push([]);
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
    const sizes = new ResizeObserver(read);
    const content = box.querySelector(":scope > [data-viewport-type]")!;
    for (const part of [box, ...content.children, ...box.querySelectorAll(".fl-item, .fl-eased")]) sizes.observe(part);
    Object.assign(window, { framesRead: at, framesStop: () => sizes.disconnect() });
  }, n);
  // (its first read, where the turn is before the change, taken first)
  await expect
    .poll(() => talk(page).evaluate(() => (window as unknown as { framesRead: number[][] }).framesRead.flat().length))
    .toBeGreaterThan(0);
  await change();
  const turn = chat(page).locator(`#main #fl-turn-${n}`);
  await expect.poll(() => turn.locator(".fl-eased").evaluate((e) => e.getAnimations().length)).toBe(0);
  await page.waitForTimeout(100);
  return talk(page).evaluate(() => {
    const w = window as unknown as { framesRead: number[][]; framesStop: () => void };
    w.framesStop();
    return w.framesRead.filter((f) => f.length).map((f) => Math.round(f[f.length - 1] * 10) / 10);
  });
}

test("at its end: what comes into a new turn at work, or folds in it, eases the conversation one way, never back", async ({
  page,
}) => {
  // Claude given a message (long enough that the conversation is longer than its box), its turn stored and at work --
  // made after the conversation's box, so its rows' observer (Eased.tsx) runs after the box's own (follow.ts's end
  // kept, lists.tsx's hold) -- and what it does coming in: `did`, its messages, each with a command run after it
  const asked = Array.from({ length: 12 }, (_, i) => `Next, please: part ${i}.`).join("\n");
  let did: string[] | null = null;
  const sent = await chatAs(page, (v, of) => {
    if (of.channel !== CLAUDE_CHANNEL || !did) return v;
    const at = AT + 7200,
      k = did.length;
    const view = { shape: "shell", title: "Bash", command: `echo ${k}`, description: `Step ${k}`, background: false };
    const call = { id: `c${k}`, text: `Step ${k}`, call: { name: "Bash", input: {}, view }, running: false };
    const turn = {
      ...{ n: 16, row_id: 100_000, text: asked, began: at, at, more: [], kind: "user", now: null, calls: k },
      replies: did.map((text) => ({ kind: "text", text, after: 0 })),
      last: k ? { ...call, error: false, output: `${k}`, exit: null, took: null } : null,
    };
    return {
      ...v,
      turns: [...(v.turns as unknown[]), turn],
      turns_count: 17,
      current: { ...(v.current as object), state: "working", turn: 16, doing: null },
    };
  });
  await atItsEnd(page);
  await page.setViewportSize({ width: 1700, height: 640 }); // (the lines under the turn not cut short of height)
  await page.mouse.wheel(0, 2000);
  expect((await settled(page)).fromEnd).toBeLessThanOrEqual(1);
  const turn = chat(page).locator("#main #fl-turn-16");
  did = [];
  sent.again();
  await expect(turn.locator(".fl-working .now")).toHaveText("Working…");
  await expect.poll(async () => (await placeOf(page)).fromEnd).toBeLessThanOrEqual(1);
  expect(await talk(page).evaluate((n) => n.scrollTop)).toBeGreaterThan(0);
  const long = Array.from({ length: 6 }, (_, i) => `A long message, line ${i}.`).join("\n\n");
  const twice = async (a: string[], b: string[]) => {
    did = a;
    sent.again();
    await page.waitForTimeout(60); // (the next while the first eases in: from where its margin is then)
    did = b;
    sent.again();
  };
  // rows more: the conversation glides up, never a row up and back down -- a message come, two in quick succession;
  // rows fewer, the long message folded to a line behind the next: it glides down, never down and back up
  const steps: [() => unknown, "up" | "down"][] = [
    [() => ((did = ["Looking at it."]), sent.again()), "up"],
    [() => twice(["Looking at it.", "Then this."], ["Looking at it.", "Then this.", long]), "up"],
    [() => ((did = ["Looking at it.", "Then this.", long, "Short."]), sent.again()), "down"],
  ];
  for (const [change, way] of steps) {
    const ys = await framesOf(page, 16, change);
    const moved = ys[ys.length - 1] - ys[0];
    expect(way === "up" ? moved < -10 : moved > 10, `turn 16's top, frame by frame: ${ys.join(" ")}`).toBe(true);
    const oneWay = ys.slice(1).every((y, i) => (way === "up" ? y <= ys[i] + 0.5 : y >= ys[i] - 0.5));
    expect(oneWay, `turn 16's top, frame by frame (${way}): ${ys.join(" ")}`).toBe(true);
    expect((await placeOf(page)).fromEnd).toBeLessThanOrEqual(1);
  }
  await expect(turn.getByText("A long message, line 5.")).toBeHidden(); // (folded behind the short one)
});

test("at its end: the call the agent runs said on the lines under its turn as it works, the conversation not moved at each call", async ({
  page,
}) => {
  let step = 0;
  // Claude's latest turn at work, the commands not shown: a call (odd steps), then its thinking after it (even), and so
  // on -- the call it runs said on the lines under the turn, where they say it works: no row of its own above them
  const sent = await chatAs(page, (v, of) => {
    if (of.channel !== CLAUDE_CHANNEL || !step) return v;
    const turns = v.turns as { replies?: unknown[]; calls?: number }[];
    const last = turns[turns.length - 1];
    const i = Math.ceil(step / 2),
      calling = step % 2 === 1;
    const call = {
      id: `c${i}`,
      text: `Call ${i}`,
      call: { name: "Bash", input: { command: `echo ${i}` }, view: { shape: "shell", description: `Call ${i}` } },
      running: calling,
      error: false,
      output: "",
    };
    const now = calling ? { kind: "call", id: call.id, text: call.text } : { kind: "thinking" };
    const texts = Array.from({ length: 1 + Math.floor(step / 2) }, (_, k) => `Thought ${k}.`);
    return {
      ...v,
      current: { ...(v.current as object), state: "working", doing: now },
      turns: [
        ...turns.slice(0, -1),
        {
          ...last,
          replies: [...(last.replies || []), { kind: "thinking", texts }],
          calls: (last.calls || 0) + i,
          now,
          last: calling ? call : null,
        },
      ],
    };
  });
  await atItsEnd(page);
  const turn = chat(page).locator("#main #fl-turn-15");
  const heights: number[] = [];
  for (step = 1; step <= 6; step++) {
    const i = Math.ceil(step / 2);
    sent.again();
    await expect(turn.locator(".fl-working .now")).toHaveText(step % 2 ? `Running:Call ${i}` : "Thinking…");
    await expect(turn.locator(".fl-reply.call")).toHaveCount(0);
    await expect.poll(async () => (await placeOf(page)).fromEnd).toBeLessThanOrEqual(1);
    // (what came eased in -- the first thought's row: Eased.tsx -- before the turn is measured)
    await expect.poll(() => turn.locator(".fl-eased").evaluate((n) => n.getAnimations().length)).toBe(0);
    heights.push(await talk(page).evaluate((n) => n.scrollHeight));
  }
  expect(new Set(heights).size).toBe(1); // the turn no taller or shorter at any call
});

test("further up: its pane minimized and shown whole again, the conversation is where the reader left it", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1300, height: 900 });
  await openActor(page, CLAUDE);
  await addNotepad(page, row(page, CLAUDE)); // above it: the pane can be minimized
  await expect(page.locator("#top-row > .app-pane[data-app=notepad]")).toHaveCount(1);
  await expect(chat(page).locator("#main .fl-earlier")).toHaveText("11 earlier turns · scroll up for more");
  const was = await halfway(page);
  await chat(page).locator("button[aria-label='Collapse chat']:visible").first().click();
  await expect(chat(page).locator("#main > .chat.mini")).toHaveCount(1);
  await chat(page).locator("#main > .chat.mini .mini-hist .mh-row").first().click(); // whole again
  await expect(chat(page).locator("#main > .chat.mini")).toHaveCount(0);
  await backAt(page, was);
});

test("further up: its window made narrower, the same turn where it was -- by the turn, not the pixels", async ({
  page,
}) => {
  const was = await upIt(page);
  await page.setViewportSize({ width: 800, height: 480 }); // its turns' lines wrapped: taller
  await expect.poll(() => talk(page).evaluate((n) => n.clientWidth)).toBeLessThan(600);
  await backAt(page, { ...was, fromEnd: Infinity });
});

for (const [where, up] of [
  ["at its end", false],
  ["further up", true],
] as const)
  test(`${where}: a pane beside, its screen tab left and shown again, the conversation is where the reader left it`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1500, height: 440 });
    await openActor(page, CODEX);
    await row(page, CLAUDE).click({ modifiers: [BESIDE] }); // Claude beside Codex, in Codex's tab
    await expect(page.locator("#panes > .pane:not(.lay-held)")).toHaveCount(2);
    let was = await toItsEnd(page, beside);
    if (up) was = await halfway(page, beside);
    await beside(page)
      .locator("body")
      .evaluate(() => ((window as unknown as { kept: number }).kept = 7)); // its frame's mark
    // Codex's pane in focus as the tab is left (its task the tab's first shown again: in the page's own pane, Claude's
    // beside it, as it was)
    await row(page, CODEX).click();
    await expect(page.locator("#pane-here")).toHaveClass(/\bfocused\b/);
    for (let i = 0; i < 2; i++) {
      await page.locator(".lay-tab-add").click(); // a new tab, then Codex's again
      await expect(tabs(page)).toHaveCount(2);
      await expect(page.locator("#panes > .pane:not(.lay-held)")).toHaveCount(1);
      await tabs(page).nth(0).click();
      await expect(page.locator("#panes > .pane:not(.lay-held)")).toHaveCount(2);
      await backAt(page, was, beside);
      // the same frame, held while the other tab showed: not made again
      expect(
        await beside(page)
          .locator("body")
          .evaluate(() => (window as unknown as { kept?: number }).kept),
      ).toBe(7);
      await expect(tabs(page)).toHaveCount(1); // (the new tab, left holding nothing, gone)
    }
  });
