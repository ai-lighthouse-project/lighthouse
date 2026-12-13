// The Chat view's turns (page.html's filesTalk; apps/chat's chat/ since A5): an earlier turn's replies folded and shown, its
// replies before each notice that woke the agent again shown whole (its earlier messages behind a +: chat-artifacts.spec),
// the latest reply folded, the earlier turns pulled in as the reader scrolls up past the
// top, a turn's notes and its latest call, and the folds kept across views and started over for another actor.
import type { Locator, Page } from "@playwright/test";
import { chat, chatAs, expect, galaxiaAs, galaxiaDropped, galaxiaHeld, homeAs, oneProcess, PASS, test } from "./test";
import { CLAUDE, CODEX, masks, openActor } from "./home";
import { side, sideCard } from "./sidebar";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

const talk = (page: Page) => chat(page).locator("#main .fl-talk");
const turn = (page: Page, n: number) => chat(page).locator(`#main #fl-turn-${n}`);
/** A turn's files button pressed (shown while the pointer is on its message): its files at the left, a folded turn
 * opened with them. */
const filesOf = async (t: Locator) => {
  await t.locator(".fl-head").hover();
  await t.locator(".fl-head .fl-files-btn").click();
};
/** Two frames drawn in `n`'s frame: what follows a change of size (follow.ts, as the frame is drawn) done. */
const frames = (n: Locator) =>
  n.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
/** A folded turn opened: by its files button, the files closed again by the panel's own. */
const openTurn = async (page: Page, t: Locator) => {
  await filesOf(t);
  await chat(page).locator("#main .fl-side .fl-h .fold").click();
};
/** The turns drawn, by their numbers: each in its item box of the list (react-virtuoso's). */
const drawn = (page: Page) =>
  talk(page)
    .locator(".fl-item > .fl-turn")
    .evaluateAll((ns) => ns.map((n) => Number(n.id.replace("fl-turn-", ""))));
const range = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, i) => from + i);

/** The page's clock moved on by a second: a pull counts only a while after the conversation reached its top. */
async function later(page: Page) {
  const now = await page.evaluate(() => Date.now());
  await page.clock.setFixedTime(new Date(now + 1000));
}

/** A pull up at the conversation's top: a wheel up there, and another once the page's clock has moved on. */
async function pull(page: Page) {
  await talk(page).evaluate((n) => (n.scrollTop = 0));
  await talk(page).hover();
  await page.mouse.wheel(0, -200);
  await page.waitForTimeout(100); // the wheel heard before the clock moves
  await later(page);
  await page.mouse.wheel(0, -200);
}

/** The latest reply's summary: its dot, at its left (the message itself lies over the rest of it while open) -- the
 * pointer taken off the list first: the hover card of the row it rests on (openActor's pick) lies over that dot, and
 * keeps itself while the pointer goes onto it (an agent's card is live, step 25.3). */
async function mainDot(page: Page, n: number) {
  await page.mouse.move(1000, 450);
  await expect(sideCard(page)).toBeHidden();
  await turn(page, n)
    .locator("details.fl-reply.main > summary")
    .click({ position: { x: 4, y: 8 } });
}

test("says how many earlier turns are not drawn, and draws them as the reader scrolls up past the top", async ({
  page,
}) => {
  await openActor(page, CLAUDE);
  const earlier = chat(page).locator("#main .fl-earlier");
  await expect(earlier).toHaveText("11 earlier turns · scroll up for more");
  expect(await drawn(page)).toEqual(range(11, 15));
  await pull(page);
  await expect(earlier).toHaveText("6 earlier turns · scroll up for more");
  expect(await drawn(page)).toEqual(range(6, 15));
  await pull(page);
  await expect(earlier).toHaveText("1 earlier turn · scroll up for more");
  expect(await drawn(page)).toEqual(range(1, 15));
  await pull(page);
  await expect(earlier).toHaveCount(0);
  expect(await drawn(page)).toEqual(range(0, 15));
});

test("keeps what the reader looks at in place as earlier turns come in above it", async ({ page }) => {
  await openActor(page, CLAUDE);
  // its turns drawn: the actor shown before it, made smaller too, is kept at its end as well
  await expect(chat(page).locator("#main .fl-earlier")).toHaveText("11 earlier turns · scroll up for more");
  await page.setViewportSize({ width: 1300, height: 440 }); // the conversation longer than its box
  await expect.poll(() => talk(page).evaluate((n) => n.scrollTop)).toBeGreaterThan(0); // kept at its end, smaller
  // at the top now, its scroll heard -- and it kept there: its frame resized just now, the end it follows may be put
  // back once more after it (WebKit's, a moment later)
  await expect
    .poll(async () => {
      await talk(page).evaluate((n) => (n.scrollTop = 0));
      await page.waitForTimeout(100);
      return talk(page).evaluate((n) => n.scrollTop);
    })
    .toBe(0);
  const before = (await turn(page, 11).boundingBox())!.y;
  // wheels the page makes: they pull, without scrolling as a real one goes on to
  await turn(page, 11).dispatchEvent("wheel", { deltaY: -200 });
  await later(page);
  await turn(page, 11).dispatchEvent("wheel", { deltaY: -200 });
  await expect(chat(page).locator("#main .fl-earlier")).toHaveText("6 earlier turns · scroll up for more");
  expect((await turn(page, 11).boundingBox())!.y).toBe(before);
  expect(await talk(page).evaluate((n) => n.scrollTop)).toBeGreaterThan(0);
});

test("pulls earlier turns in by a key too, the focus in the conversation", async ({ page }) => {
  await openActor(page, CLAUDE);
  await turn(page, 11).locator(".fl-files-btn").focus(); // (a message's words take no focus: its files button does)
  await page.keyboard.press("Home");
  await later(page);
  await page.keyboard.press("Home");
  await expect(chat(page).locator("#main .fl-earlier")).toHaveText("6 earlier turns · scroll up for more");
});

test("shows an earlier turn's replies by a click on its message, and its files at the left by its files button; again, the files alone close", async ({
  page,
}) => {
  await openActor(page, CLAUDE);
  const t = turn(page, 13),
    button = t.locator(".fl-head .fl-files-btn"),
    side = chat(page).locator("#main .fl-grid > .fl-side");
  await expect(t).toHaveClass("fl-turn folded");
  await expect(t.locator(".fl-reply")).toHaveCount(0);
  // its message a box taking clicks: a click shows the turn whole, again folds it to its message
  const message = t.locator(".fl-head > .fl-user");
  await expect(message).toHaveAttribute("role", "button");
  await message.click();
  await expect(t).toHaveClass("fl-turn shown");
  await expect(t.locator("details.fl-reply.main > .md")).toHaveText("ok");
  await message.click();
  await expect(t).toHaveClass("fl-turn folded");
  await expect(t.locator(".fl-reply")).toHaveCount(0);
  await filesOf(t);
  await expect(t).toHaveClass("fl-turn shown");
  await expect(button).toHaveAttribute("aria-pressed", "true");
  await expect(side).toBeVisible();
  await expect(t.locator("details.fl-reply.main > .md")).toHaveText("ok");
  await filesOf(t); // the files alone closed
  await expect(side).toHaveCount(0);
  await expect(t).toHaveClass("fl-turn shown");
});

test("shows whole each reply the agent gave before a notice woke it again in its turn, none behind a +", async ({
  page,
}) => {
  await openActor(page, CLAUDE);
  await pull(page);
  await expect(chat(page).locator("#main .fl-earlier")).toHaveText("6 earlier turns · scroll up for more");
  const t = turn(page, 7);
  // opened by its files button: held by its message alone (step 36), read, and drawn under its message where it was --
  // not the conversation's end followed as it grows (it fitted its box), the message moved up from under the pointer
  const y = (await t.boundingBox())!.y;
  await filesOf(t);
  const said = t.locator("details.fl-reply.main > .md");
  await expect(said).toHaveCount(5);
  await frames(t);
  expect((await t.boundingBox())!.y).toBeCloseTo(y, 0);
  await chat(page).locator("#main .fl-side .fl-h .fold").click(); // the files closed
  // its reply as it watched, then one after each line the Monitor told it of (Claude Code's notice, a row of the turn:
  // its answer ended, @galaxia/turns' ends_turn), then its last: each drawn whole where it came
  await expect(said.first()).toHaveText("watching");
  await expect(said.nth(1)).toContainText("line 1");
  await expect(said.nth(3)).toContainText("line 3");
  await expect(said.last()).toContainText("The monitor has ended.");
  await expect(t.locator("button.fl-more")).toHaveCount(0);
});

test("pins a turn's message over the conversation's top while the reader is in the turn, its own scrolled out", async ({
  page,
}) => {
  await openActor(page, CLAUDE);
  await pull(page);
  const t = turn(page, 7);
  await t.locator(".fl-head > .fl-user").click(); // shown whole: its replies under its message
  await expect(t.locator("details.fl-reply.main > .md")).toHaveCount(5);
  const pin = chat(page).locator("#main .fl-pin");
  await expect(pin).toHaveCount(0); // its message in sight: nothing pinned
  const size = page.viewportSize()!;
  await page.setViewportSize({ width: size.width, height: 360 });
  await expect.poll(async () => (await talk(page).boundingBox())!.height).toBeLessThan(340); // the pane laid out so
  // scrolled until its message is just out above the top: pinned there, two lines of it, the turn's own
  const said = await t.locator(".fl-head > .fl-user .tx").innerText();
  await talk(page).evaluate((n) => {
    const head = n.querySelector("#fl-turn-7 > .fl-head")!;
    n.scrollTop += head.getBoundingClientRect().bottom - n.getBoundingClientRect().top + 6;
  });
  await expect(pin).toHaveAttribute("data-turn", "7");
  await expect(pin.locator(".fl-user .tx")).toHaveText(said);
  const top = (await talk(page).boundingBox())!.y;
  expect((await pin.boundingBox())!.y).toBeCloseTo(top, 0); // at the conversation's top, over it
  // a click on it: the turn's start brought back, its own message in sight, nothing pinned
  await pin.locator(".fl-user").click();
  await expect(pin).toHaveCount(0);
  await expect(t.locator(".fl-head > .fl-user")).toBeInViewport();
});

test("leaves a turn due to fold whole while the reader has it in sight, and folds it once it is out", async ({
  page,
}) => {
  // the latest at work: the two answered before it whole; it ends, and the older of them is due to fold
  let working = true;
  const sent = await chatAs(page, (v) =>
    working ? { ...v, current: { ...(v.current as object), state: "working" } } : v,
  );
  await openActor(page, CLAUDE);
  await expect(talk(page).locator(".fl-working:not(.fl-finished) .now")).toHaveText("Working…");
  const last = await talk(page).evaluate((n) =>
    Math.max(...[...n.querySelectorAll("[id^='fl-turn-']")].map((t) => +t.id.slice(8))),
  );
  const due = turn(page, last - 2);
  await expect(due).not.toHaveClass(/folded/);
  await expect(due).toBeInViewport();
  working = false;
  sent.again();
  await expect(talk(page).locator(".fl-foot > .fl-done")).toHaveCount(1);
  await page.waitForTimeout(300);
  await expect(due).not.toHaveClass(/folded/); // in sight: left as the reader has it
  // out above the conversation's top: folded, the turn after it where it was
  const size = page.viewportSize()!;
  await page.setViewportSize({ width: size.width, height: 300 });
  await talk(page).evaluate((n) => (n.scrollTop = n.scrollHeight));
  await expect(due).toHaveClass(/folded/);
  await page.setViewportSize(size);
  await expect(due).toHaveClass(/folded/); // and stays so, in sight again
});

test("folds the latest reply to its first line, and keeps it so across views; another agent's pick starts over", async ({
  page,
}) => {
  await openActor(page, CLAUDE);
  const reply = turn(page, 15).locator("details.fl-reply.main");
  await expect(reply).toHaveAttribute("open", "");
  await mainDot(page, 15);
  await expect(reply).not.toHaveAttribute("open");
  await expect(reply.locator("summary .first")).toHaveText("Ahoy, Bob!");
  await expect(reply.locator("summary .first")).toBeVisible();
  // another view and back: still folded
  await chat(page).locator("#controls").getByRole("button", { name: "Terminal" }).click();
  await expect(chat(page).locator("#main .fl-talk")).toHaveCount(0);
  await chat(page).locator("#controls").getByRole("button", { name: "Chat" }).click();
  await expect(reply).not.toHaveAttribute("open");
  // opened again by a click
  await mainDot(page, 15);
  await expect(reply).toHaveAttribute("open", "");
  await mainDot(page, 15);
  // another actor, then this one again: as at first
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX }).click();
  await expect(turn(page, 8)).toContainText("Spawn one subagent");
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE }).click();
  await expect(turn(page, 15)).toContainText("probe-greet");
  await expect(reply).toHaveAttribute("open", "");
});

test("shows a subagent's report among a turn's messages, folded to its line; thinking with nothing to read is not drawn", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1700, height: 800 }); // (the head's switches on one line: room for them)
  await openActor(page, CODEX);
  // a subagent's report, among other agents' messages: left out at first, so "Other agents" ticked (the head's bar)
  await expect(turn(page, 8).locator("details.fl-reply.noted.report")).toHaveCount(0);
  await chat(page).getByRole("checkbox", { name: "Other agents" }).check();
  const report = turn(page, 8).locator("details.fl-reply.noted.report");
  await expect(report.locator("summary .lbl")).toHaveText("Subagent's report:");
  await expect(report.locator("summary .first")).toHaveText("echo_hi");
  await expect(report).not.toHaveAttribute("open");
  await report.locator("summary").click();
  await expect(report).toHaveAttribute("open", "");
  await expect(report.locator(".md")).toHaveText("echo hi output: hi");
  // the Codex session's thinking is all encrypted: none of it shown, not even its "Thought:"
  await expect(talk(page).locator(".fl-reply.thought")).toHaveCount(0);
  await expect(talk(page)).not.toContainText("Thought:");
  // an earlier turn's report, named by its task
  await openActor(page, CLAUDE);
  await pull(page);
  await openTurn(page, turn(page, 6));
  const named = turn(page, 6).locator("details.fl-reply.noted.report");
  await expect(named.locator("summary .first")).toHaveText("sleepy helper");
  await named.locator("summary").click();
  await expect(named.locator(".md")).toHaveText("done");
});

test("shows an interrupted turn's latest call and how it stopped; the call opens to what it ran and printed", async ({
  page,
}) => {
  await openActor(page, CODEX);
  const t = turn(page, 7),
    call = t.locator("details.fl-reply.call");
  await expect(call.locator("summary")).toHaveText("●Ran:sleep 40");
  await expect(t.locator(".fl-stopped")).toHaveText("■Conversation interrupted");
  await call.locator("summary").click();
  await expect(call.locator(".cv pre.out")).toHaveText("aborted by user after 0.6s");
  await expect(chat(page).locator("#main")).toHaveScreenshot("turns-call.png", { mask: masks(page) });
  // a call its harness rejected, in an earlier turn: failed, and the turn interrupted
  await openActor(page, CLAUDE);
  const earlier = chat(page).locator("#main .fl-earlier");
  for (const left of ["6 earlier turns · scroll up for more", "1 earlier turn · scroll up for more"]) {
    await pull(page);
    await expect(earlier).toHaveText(left); // (drawn before the next pull: one pulled too soon is not heard)
  }
  await pull(page);
  await expect(earlier).toHaveCount(0);
  const asked = turn(page, 2);
  await openTurn(page, asked);
  await expect(asked.locator("details.fl-reply.call > summary")).toHaveText("●Failed:Ask: Tea or coffee?");
  await expect(asked.locator(".fl-stopped")).toHaveText("⎿Interrupted · What should Claude do instead?");
});

test("draws what was written mid-turn as a message of its own, where it came, stacked on none", async ({ page }) => {
  await openActor(page, CODEX);
  await expect(turn(page, 6).locator(".fl-head .fl-user > .tx")).toHaveText("Number you like → Two"); // (an answer to its question)
  await expect(talk(page).locator(".fl-user.joined")).toHaveCount(0);
  await openActor(page, CLAUDE);
  await pull(page);
  await expect(turn(page, 9).locator(".fl-head .fl-user > .tx")).toHaveText("Also tell me what 6 times 7 is.");
  await expect(talk(page).locator(".fl-user.joined")).toHaveCount(0);
});

test("shows the latest turn over: the agent done under it", async ({ page }) => {
  await openActor(page, CLAUDE);
  await expect(talk(page).locator(".fl-foot > .fl-done .done img")).toHaveCount(1);
  // beside it, how long the turn took and when it ended, as its harness's terminal ends a turn
  await expect(talk(page).locator(".fl-foot > .fl-done .fl-times")).toBeVisible();
  await expect(talk(page).locator(".fl-foot > .fl-done .fl-times")).toHaveText(/^Worked for \d.* · .*\d+:\d\d/);
  await expect(talk(page).locator(".fl-turn.on .fl-finished .now")).toHaveText("Done");
  await expect(talk(page).locator(".fl-turn.on .fl-stopped")).toHaveCount(0);
});

test("sending and recording a message keeps the turn and avatar steady", async ({ page }) => {
  const homes = await homeAs(page, (home) => {
    for (const group of home.gatherers as { agents: Record<string, unknown>[] }[])
      for (const agent of group.agents)
        Object.assign(agent, {
          session: { ...((agent.session as object) || {}), session_id: agent.channel, status: "idle" },
          chattable: true,
        });
    return home;
  });
  const lines = Array.from({ length: 8 }, (_, i) => `Keep line ${i + 1} in place`);
  const text = lines.join("\n");
  const began = Date.now() / 1000;
  const rpc = await galaxiaAs(page, { "agents.send": () => ({}) });
  let cid = "";
  let phase: "opening" | "stored" | null = null;
  const feed = await chatAs(page, (v) => {
    if (!phase) return v;
    const turns = v.turns as Record<string, unknown>[];
    return phase === "opening"
      ? {
          ...v,
          opening: { text, cid, began, seen: true, unseen: false },
          current: { state: "opening", turn: "opening" },
        }
      : {
          ...v,
          turns: [...turns, { n: 16, row_id: 100_000, text, cid, began, at: began, replies: [], more: [], calls: 0 }],
          turns_count: 17,
          opening: null,
          current: { state: "working", turn: 16 },
        };
  });
  await page.setViewportSize({ width: 1300, height: 540 });
  await openActor(page, CLAUDE);
  await expect.poll(() => homes.sent()).toBe(true);
  homes.again();
  const box = chat(page).locator("#composer-text");
  await expect(box).toBeEnabled();
  await expect(turn(page, 15)).toContainText("probe-greet");
  await box.focus(); // Firefox needs explicit focus for keyboard input inside the Chat frame.
  for (const [i, line] of lines.entries()) {
    if (i) await page.keyboard.press("Shift+Enter");
    await page.keyboard.type(line);
  }
  await expect(box).toHaveValue(text);
  await page.keyboard.press("Enter");
  await expect(box).toHaveValue("");
  const opening = talk(page).locator(".fl-turn.opened");
  await expect(opening.locator(".tx")).toHaveText(text);
  await expect.poll(() => rpc.made("agents.send").length).toBe(1);
  cid = String(rpc.made("agents.send")[0].cid);
  const conversation = talk(page);
  await frames(opening);
  const before = await conversation.evaluate((n) => {
    const item = n.querySelector(".fl-turn.opened")?.closest(".fl-item");
    const stage = n.querySelector(".fl-status");
    Object.assign(window, { sendItem: item, sendStage: stage });
    return { height: n.scrollHeight, y: item?.getBoundingClientRect().top };
  });
  expect(before.y).toBeDefined();
  phase = "opening";
  feed.again();
  await frames(opening);

  phase = "stored";
  feed.again();
  await expect(turn(page, 16).locator(".fl-working")).toContainText("Working…");
  await expect(turn(page, 16).locator(".fl-head .tx")).toHaveText(text);
  await expect(opening).toHaveCount(0);
  await frames(turn(page, 16));
  const after = await conversation.evaluate((n) => {
    const item = n.querySelector("#fl-turn-16")?.closest(".fl-item");
    const w = window as unknown as { sendItem: Element; sendStage: Element };
    return {
      sameItem: item === w.sendItem,
      sameStage: n.querySelector(".fl-status") === w.sendStage,
      height: n.scrollHeight,
      y: item?.getBoundingClientRect().top,
    };
  });
  expect(after).toEqual({ ...before, sameItem: true, sameStage: true });
});

test("shows the agent at work once the stream says so, while its conversation's load is held up", async ({ page }) => {
  // the page's loads held up (a browser's connections all taken by streams: here, never answered); the stream, open
  // already, says the actor works -- in the view it sends (chat_view.py's), which needs no load to be drawn
  let held = false;
  await galaxiaHeld(page, (call) => held && call === "agents.files");
  const sent = await chatAs(page, (v) =>
    held ? { ...v, current: { ...(v.current as object), state: "working" } } : v,
  );
  await openActor(page, CLAUDE);
  await expect(talk(page).locator(".fl-turn.on .fl-finished .now")).toHaveText("Done");
  await page.waitForTimeout(300); // the actor's own loads over: their draw is not what shows it at work
  held = true;
  sent.again();
  await expect(talk(page).locator(".fl-working:not(.fl-finished) .now")).toHaveText("Working…", { timeout: 10_000 });
  await expect(talk(page).locator(".fl-foot > .fl-done")).toHaveCount(0);
  // its time so far counts on where it is, every second, with nothing else drawn (the panel's clocks)
  const sofar = talk(page).locator(".fl-working:not(.fl-finished) [data-lasting]");
  const was = await sofar.textContent();
  await page.clock.setFixedTime(new Date((await page.evaluate(() => Date.now())) + 3000)); // (open() fixes the clock)
  await expect(sofar).not.toHaveText(was!, { timeout: 5_000 });
});

test("draws the agent's first turn once stored, where the agent waved hello", async ({ page }) => {
  // the actor's files, and what Chat shows of it (the stream's view), with no turn stored yet, until `stored`
  let stored = false;
  await galaxiaAs(page, {
    "agents.files": () => (stored ? PASS : { turns: [], turn: null, files: [], commands: [], home: "" }),
  });
  const sent = await chatAs(page, (v) =>
    stored
      ? v
      : {
          ...v,
          turns: [],
          turns_from: 0,
          turns_count: 0,
          opening: null,
          current: { state: "idle", turn: null },
          waiting: [],
        },
  );
  // what the page says of its updates, each time it says it: a draw that failed says "Not updated", until the next
  const said: string[] = [];
  await page.exposeFunction("agSaid", (text: string) => said.push(text));
  await page.addInitScript(() =>
    new MutationObserver(() => {
      const live = document.getElementById("live");
      if (live?.textContent) (window as unknown as { agSaid: (t: string) => void }).agSaid(live.textContent);
    }).observe(document, { subtree: true, childList: true, characterData: true }),
  );
  await page.addInitScript(() => localStorage.setItem("ag-platform-avatar", "acting")); // (the look: its stage)
  await openActor(page, CLAUDE);
  await expect(talk(page)).toHaveClass("fl-talk hi");
  const hello = chat(page).locator("#main .fl-hello");
  await expect(hello.locator(":scope > .stage-box > svg.stage.s-hello")).toHaveCount(1);
  await expect(hello).toHaveText("No messages yet."); // read only here: no line of its own to say
  // the page drawn again (Details opened and closed): the same actor waving, its endless animations running on -- once
  // the stream has drawn it, live
  await expect(page.locator("#about-btn")).toHaveAttribute("title", /^Settings · Live/);
  await page.waitForTimeout(500);
  const stage = hello.locator(":scope > .stage-box");
  await stage.evaluate((n) => {
    const endless = n.getAnimations({ subtree: true }).filter((a) => a.effect?.getTiming().iterations === Infinity);
    Object.assign(window, { agStage: n, agAnims: endless });
  });
  const details = chat(page).locator("#controls .details-btn").last();
  await details.click();
  await page.waitForTimeout(300);
  await details.click();
  await page.waitForTimeout(300);
  const kept = await stage.evaluate((n) => {
    const w = window as unknown as { agStage: Element; agAnims: Animation[] };
    const endless = n.getAnimations({ subtree: true }).filter((a) => a.effect?.getTiming().iterations === Infinity);
    return [n === w.agStage, w.agAnims.length > 0 && endless.every((a, i) => a === w.agAnims[i])];
  });
  expect(kept).toEqual([true, true]);
  // stored: Chat picked again loads it, and draws it in place of the hello
  stored = true;
  sent.again();
  await chat(page).locator("#controls").getByRole("button", { name: "Chat" }).click();
  await expect(chat(page).locator("#main .fl-grid .fl-talk .fl-turn.on")).toContainText("probe-greet");
  expect(await drawn(page)).toEqual(range(11, 15));
  expect(said.filter((t) => t.startsWith("Not updated"))).toEqual([]);
});

test("starts every turn over as the setting has them, once it is picked", async ({ page }) => {
  await openActor(page, CLAUDE);
  const t = turn(page, 13);
  await openTurn(page, t);
  await expect(t).toHaveClass("fl-turn shown");
  const pick = async (which: string) => {
    await page.locator("#about-btn").click();
    await page.locator(`[data-earlier-pick=${which}]`).click();
    await page.keyboard.press("Escape");
  };
  await pick("whole");
  await expect(t).toHaveClass("fl-turn");
  await expect(turn(page, 11)).toHaveClass("fl-turn");
  await pick("messages");
  await expect(t).toHaveClass("fl-turn folded");
});

test("an agent shown before is drawn at once when picked again, while its loads are held up", async ({ page }) => {
  // once each actor was shown, the loads held up: the actor's files never answered, and what Chat shows of it (the
  // stream's view) not passed on -- an actor not shown before waits on them ("Loading…"), one shown before is drawn as
  // it was last loaded
  let held = false;
  await galaxiaHeld(page, (call) => held && call === "agents.files");
  await galaxiaDropped(page, (call, item) => held && call === "agents.view" && "chat" in item);
  const latest = talk(page).locator(".fl-turn.on");
  await openActor(page, CLAUDE);
  await expect(latest.locator(".fl-finished .now")).toHaveText("Done");
  const claude = await latest.textContent();
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX }).click();
  await expect(latest).not.toHaveText(claude!);
  await expect(chat(page).locator("#main")).not.toContainText("Loading…");
  held = true;
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE }).click();
  await expect(latest).toHaveText(claude!, { timeout: 1000 });
  await expect(chat(page).locator("#main")).not.toContainText("Loading…");
});
