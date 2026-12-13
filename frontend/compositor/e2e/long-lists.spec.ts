// The long lists (application_layer/server/DESIGN.md, A5: react-virtuoso): a conversation of thousands of turns and a history of
// thousands of rows, only part of each on the page -- what is in sight and a few screens around it -- and all of it
// there to reach: the end followed as turns come, earlier turns pulled in with the reader's place kept, a turn far
// back picked and brought into view, the message box typed in as smoothly as beside a short one; History's rows all
// listed, selected across the list by a click and a shift-click, opened, Esc clearing them.
import type { Page } from "@playwright/test";
import {
  chat,
  chatAs,
  chatCard,
  chatDocument,
  expect,
  fixmeIn,
  galaxiaAs,
  galaxiaRouted,
  heldStill,
  homeAs,
  oneProcess,
  test,
} from "./test";
import { AT, CLAUDE, NOW, openActor } from "./home";
import { addNotepad } from "./task-home";
import { side } from "./sidebar";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

const TURNS = 3000;
const ROWS = 4000;
const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";

/** A turn of the long conversation: its message, and the agent's answer. */
const turn = (n: number) => ({
  n,
  row_id: 100_000 + n,
  at: AT + n,
  end: AT + n + 5,
  text: `Question ${n}: what comes after ${n}?`,
  kind: "user",
  replies: [{ kind: "text", text: `${n + 1} comes after ${n}.` }],
  calls: 0,
});
const turns = (count: number) => Array.from({ length: count }, (_, n) => turn(n));

/** The page's streams as the server sends them, the Claude Code actor's conversation `count()` turns long, the actor
 * writable from here (its session the platform's, idle); `again()` sends the conversation again, as long as it is now. */
async function longChat(page: Page, count: () => number) {
  const history = () => ({ turns: turns(count()), turns_from: 0, turns_count: count() });
  const long = (v: Record<string, unknown>) => ({
    ...v,
    ...history(),
    opening: null,
    waiting: [],
    current: { state: "done", turn: count() - 1 },
  });
  const sent = await chatAs(page, (v, of) => (of.channel === CLAUDE_CHANNEL ? long(v) : v));
  await homeAs(page, (home) => {
    for (const g of home.gatherers as { agents: Record<string, unknown>[] }[])
      for (const a of g.agents)
        if (a.channel === CLAUDE_CHANNEL)
          Object.assign(a, {
            session: { ...((a.session as object) || {}), session_id: CLAUDE_CHANNEL, status: "idle" },
            chattable: true,
          });
    return home;
  });
  // its files feed's turns the same: the conversation as the page has it before the stream's view comes
  const r = await galaxiaRouted(page);
  r.replies.push((call, args, value) =>
    call === "agents.files" && args.channel === CLAUDE_CHANNEL
      ? {
          ...(value as object),
          ...history(),
          turn: args.turn === undefined || args.turn === null ? count() - 1 : Number(args.turn),
        }
      : value,
  );
  return { again: () => sent.again() };
}

const talk = (page: Page) => chat(page).locator("#main .fl-talk");
const earlier = (n: number) => `${n.toLocaleString("en-US")} earlier turns · scroll up for more`;
const onPage = (page: Page) => talk(page).locator(".fl-item > .fl-turn").count();
const fromEnd = (page: Page) => talk(page).evaluate((n) => n.scrollHeight - n.scrollTop - n.clientHeight);

/** Layouts the page did in `ms`, as Chrome counts them; null in another engine (the one check skipped there: it
 * counts the page's layouts with Chrome's DevTools Protocol (Performance.getMetrics), which only Chromium has). */
async function layoutsIn(page: Page, ms: number): Promise<number | null> {
  if (test.info().project.name !== "chromium") return null;
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Performance.enable");
  const count = async () =>
    (await cdp.send("Performance.getMetrics")).metrics.find((m) => m.name === "LayoutCount")?.value ?? 0;
  const before = await count();
  await page.waitForTimeout(ms);
  return (await count()) - before;
}

/** A pull up at the conversation's top: a wheel up there, and another once the page's clock has moved on. */
async function pull(page: Page) {
  await talk(page).evaluate((n) => (n.scrollTop = 0));
  await talk(page).hover();
  await page.mouse.wheel(0, -200);
  await page.waitForTimeout(100);
  const now = await page.evaluate(() => Date.now());
  await page.clock.setFixedTime(new Date(now + 1000));
  await page.mouse.wheel(0, -200);
}

test("a conversation of thousands of turns: part of it on the page, the end followed, earlier turns pulled in, a turn far back brought into view", async ({
  page,
}, info) => {
  fixmeIn(
    ["firefox"],
    "Firefox: earlier turns pulled in land short of the top (y 324, not 124), in about half the runs",
  );
  let count = TURNS;
  const sent = await longChat(page, () => count);
  const started = Date.now();
  await openActor(page, CLAUDE);
  const latest = chat(page).locator(`#main #fl-turn-${TURNS - 1}`);
  await expect(latest).toBeInViewport();
  const opened = Date.now() - started;
  await expect(chat(page).locator("#main .fl-earlier")).toHaveText(earlier(TURNS - 5));
  expect(await onPage(page)).toBe(5);
  await expect.poll(() => fromEnd(page)).toBeLessThan(1);
  await page.waitForTimeout(1500); // what the click started settles
  const idle = await layoutsIn(page, 3000);
  if (idle !== null) expect(idle).toBeLessThanOrEqual(1);

  // a turn comes, and an answer grows: followed at the end
  count = TURNS + 1;
  sent.again();
  await expect(chat(page).locator(`#main #fl-turn-${TURNS}`)).toBeInViewport();
  await expect.poll(() => fromEnd(page)).toBeLessThan(1);

  // earlier turns pulled in: what the reader looks at kept in place (the conversation longer than its box)
  await page.setViewportSize({ width: 1300, height: 440 });
  await expect.poll(() => talk(page).evaluate((n) => n.scrollTop)).toBeGreaterThan(0);
  await heldStill(talk(page)); // (laid out at its new size: a scroll made before is put back at the end)
  await talk(page).evaluate((n) => (n.scrollTop = 0));
  await heldStill(talk(page));
  const kept = chat(page).locator(`#main #fl-turn-${TURNS - 5}`); // the first drawn
  const y = (await kept.boundingBox())!.y;
  await pull(page);
  await expect(chat(page).locator("#main .fl-earlier")).toHaveText(earlier(TURNS - 10));
  expect(await onPage(page)).toBe(11);
  expect((await kept.boundingBox())!.y).toBe(y);
  await page.setViewportSize({ width: 1300, height: 900 });

  // the first turn picked, from the minimized pane's card: every turn from it on in the list, only part on the page
  const row = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE });
  await addNotepad(page, row);
  const notepad = side(page).locator('.dock-entry[data-dock-app="notepad"]');
  await expect(notepad).toHaveAttribute("data-instance", /\S+/);
  const notepadInstance = (await notepad.getAttribute("data-instance"))!;
  await chat(page).locator("button[aria-label='Collapse chat']:visible").first().click();
  const line = chat(page).locator("#main > .chat.mini .mini-hist .mh-row").first();
  await page.mouse.move(700, 300);
  await line.hover();
  const card = chatCard(page); // (a popup of Chat's)
  await expect(card).toBeVisible();
  await card.locator(".mh-you").first().click();
  const first = chat(page).locator("#main #fl-turn-0");
  await expect(first).toHaveClass(/\bon\b/);
  await expect(first).toBeInViewport();
  const top = await talk(page).evaluate((n) => {
    const t = document.getElementById("fl-turn-0")!;
    return t.getBoundingClientRect().top - n.getBoundingClientRect().top;
  });
  expect(Math.abs(top)).toBeLessThan(1); // at the top
  await expect(chat(page).locator("#main .fl-earlier")).toHaveCount(0);
  const drawn = await onPage(page);
  expect(drawn).toBeGreaterThan(20);
  expect(drawn).toBeLessThan(400);

  // Remove Notepad's pane from the tab while keeping the same app instance open.
  const notepadPane = page.locator('.app-pane[data-app="notepad"]:visible');
  await notepadPane.getByRole("button", { name: "Minimize Notepad", exact: true }).click();
  await expect(notepadPane).toHaveCount(0);
  await expect(notepad).toHaveAttribute("data-instance", notepadInstance);
  // Its "Latest" brings the turn at the end into view again, though it was not on the page.
  await chat(page).locator("#controls").getByRole("button", { name: "Latest" }).click();
  await expect(chat(page).locator(`#main #fl-turn-${TURNS}`)).toBeInViewport();
  await expect.poll(() => fromEnd(page)).toBeLessThan(1);
  expect(await onPage(page)).toBeLessThan(400);
  await expect(first).toHaveCount(0);

  // typing in the message box: each key handled within a frame or two, the conversation laid out only where it shows
  const box = chat(page).locator("#composer-text");
  await box.click();
  await page.evaluate(() => {
    const w = window as unknown as { agKeys: number[] };
    w.agKeys = [];
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) if (e.name === "keydown") w.agKeys.push(e.duration);
    }).observe({ type: "event", durationThreshold: 16, buffered: false } as PerformanceObserverInit);
  });
  const typing = Date.now();
  await page.keyboard.type("A long message, typed in the box beside a conversation of thousands of turns. ".repeat(3));
  const typed = Date.now() - typing;
  await page.waitForTimeout(300);
  const slow = await page.evaluate(() => (window as unknown as { agKeys: number[] }).agKeys);
  expect(Math.max(0, ...slow)).toBeLessThan(100);
  await info.attach("measured", {
    body: JSON.stringify({ opened, idle, drawnAtFirstTurn: drawn, typedMs: typed, slowKeys: slow }),
    contentType: "application/json",
  });
  console.log(`long conversation: ${JSON.stringify({ opened, idle, drawn, typed, slow })}`);
});

/** History's outline of the Claude Code actor: `ROWS` turns, each a message and its answer (the page's connection's
 * history.build, and Chat's backend's history/outline -- test.ts's history.outline -- answered here). */
async function longOutline(page: Page) {
  await galaxiaAs(page, {
    "history.build": () => ({ started: false }),
    "history.outline": (args) => {
      const after = Number(args.after || 0);
      const events = after
        ? []
        : Array.from({ length: ROWS * 2 }, (_, i) => ({
            row_id: i + 1,
            channel: CLAUDE_CHANNEL,
            type: i % 2 ? "agent_message" : "user_message",
            text: i % 2 ? `answer ${(i - 1) / 2}` : `ask ${i / 2}`,
            tokens: 10,
            at: NOW - ROWS * 2 + i,
          }));
      return { events, tasks: [], builds: {}, more: false };
    },
  });
}

/** History's list scrolled to its end on the first frame that shows any of its rows -- a reader's End as they show (in
 * Chat's frame: a task after each frame, which looks at what it showed). */
async function endOnceShown(page: Page) {
  await (
    await chatDocument(page)
  ).evaluate(() => {
    const look = new MessageChannel();
    const next = () => requestAnimationFrame(() => look.port2.postMessage(null));
    look.port1.onmessage = () => {
      const list = document.querySelector<HTMLElement>("#main .h-list");
      if (list?.querySelector(".h-row")) list.scrollTop = list.scrollHeight;
      else next();
    };
    next();
  });
}

test("a history of thousands of rows: all listed, part on the page, selected across it, opened, cleared", async ({
  page,
}) => {
  await longOutline(page);
  await openActor(page, CLAUDE);
  await endOnceShown(page);
  await chat(page).locator("#controls").getByRole("button", { name: "History" }).click();
  const list = chat(page).locator("#main .h-list");
  const rows = list.locator(".h-row");
  // scrolled to its end on the frame that first shows its rows: at the last row, not at the end of rows drawn before
  // the list had measured itself
  const last = list.locator(".h-row.last");
  await expect(last).toContainText(`ask ${ROWS - 1}`);
  const drawn = await rows.count();
  expect(drawn).toBeGreaterThan(20);
  expect(drawn).toBeLessThan(400);
  // back at the top, the first row clicked, then -- at the end, past where 2,000 rows were drawn -- the last
  // shift-clicked: all between
  await list.evaluate((n) => (n.scrollTop = 0));
  await expect(rows.first()).toContainText("ask 0");
  await rows.first().locator(".h-main").click();
  await expect(rows.first()).toHaveClass(/\bon\b/);
  await list.evaluate((n) => (n.scrollTop = n.scrollHeight));
  await expect(last).toContainText(`ask ${ROWS - 1}`);
  await last.locator(".h-main").click({ modifiers: ["Shift"] });
  await expect(last).toHaveClass(/\bon\b/);
  await expect(chat(page).locator("#main .h-side.open .h-picked").first()).toContainText(
    `${(ROWS * 2).toLocaleString("en-US")} messages`,
  );
  expect(await rows.count()).toBeLessThan(400);
  // a row opened to its messages, by a double click
  await last.locator(".h-main").dblclick();
  await expect(list.locator(".h-row.message").last()).toContainText(`answer ${ROWS - 1}`);
  // Esc clears the selection
  await page.keyboard.press("Escape");
  await expect(list.locator(".h-row.on")).toHaveCount(0);
  // the list's timeline begins at the first row: back at the top
  await list.evaluate((n) => (n.scrollTop = 0));
  await expect(list.locator(".h-row.first")).toContainText("ask 0");
});
