// A minimized pane's HISTORY (apps/chat's chat/mini/): right of its message box, the user's last message and what
// the actor said last; hovered, the whole conversation in a card over what is above the pane -- each turn's message, its
// commands with its messages among them in the order they came (files.py's reply `after`), its reply; an earlier turn
// folded to its count of commands, fetched when opened. A pane beside the page's own has its card drawn over the page,
// not in the pane, only as tall as its strip. A message in the card clicked: the chat shown again at that turn. Its turn over, the actor's
// avatar on its line, and under the card's last turn, is Chat's done avatar: a green check at its corner.
import type { Locator, Page } from "@playwright/test";
import { chat, chatAs, chatCard, chatDocument, expect, oneProcess, paneChat, test } from "./test";
import { CODEX, NOW, open } from "./home";
import { addNotepad, taskHome, taskRow } from "./task-home";
import { side } from "./sidebar";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

const box = async (l: Locator) => (await l.boundingBox())!;
const notes = (page: Page) => page.locator("#top-row > .app-pane[data-app=notepad]");
const other = (page: Page) => page.locator("#panes > .pane").nth(1);
const here = (page: Page) => page.locator("#pane-here");
const minimize = (pane: Locator) => paneChat(pane).locator("button[aria-label='Collapse chat']:visible").first(); // (in Chat's panel: its frame)
// what the card shows after the user's last message, each child as "<its class> <its first words>"
const afterLast = (card: Locator) =>
  card.locator(".mh-body").evaluate((b) => {
    const kids = [...b.children];
    const from = kids.map((k) => k.classList.contains("mh-you")).lastIndexOf(true);
    return kids.slice(from + 1).map((k) => `${k.classList[0]} ${(k.textContent || "").trim().slice(0, 14)}`);
  });

test("a minimized pane shows its last message and reply; hovered, the whole conversation; a message clicked, the chat there", async ({
  page,
}) => {
  await open(page);
  const codex = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX });
  await codex.click();
  await addNotepad(page, codex);
  await expect(notes(page)).toHaveCount(1);
  await minimize(here(page)).click();
  const strip = chat(page).locator("#main > .chat.mini");
  const lines = strip.locator(".mini-hist .mh-row");
  await expect(lines).toHaveCount(2);
  await expect(lines.nth(0)).toContainText("Spawn one subagent"); // the user's last message
  await expect(lines.nth(1)).toContainText("done"); // the first line of the agent's last
  await expect(lines.nth(1).locator(".ic.me.at-rest > img + .mk.ok > svg")).toHaveCount(1); // its turn over: done, a check
  await expect(lines.nth(1).locator(".mk:not(.ok)")).toHaveCount(0);
  await page.mouse.move(700, 300);
  await lines.nth(1).hover();
  const card = chatCard(page); // (a popup of Chat's: its page over the page)
  await expect(card).toBeVisible();
  await expect(card.locator(".mh-sep")).toHaveCount(9); // every turn (its two answers to its questions each one)
  await expect(card.locator(".mh-head")).toContainText("Done");
  // the latest turn as it went: what it said first, its three calls, the subagent's report, its reply
  // (polled: a command known by its kind alone is drawn "…" till its line, fetched as the card opens, has come)
  await expect
    .poll(() => afterLast(card))
    .toEqual([
      "mh-said ●I’ll delegate",
      "mh-cmd Script text(AL",
      "mh-cmd Agent echo_hi",
      "mh-cmd wait_agent",
      "mh-said ●Subagent's re",
      "mh-reply done",
      "mh-now ", // the actor done under it, as in Chat
    ]);
  await expect(card.locator(".mh-body > .mh-now.rested > .mh-me.me.at-rest > .mk.ok")).toHaveCount(1);
  const body = card.locator(".mh-body");
  await expect.poll(() => body.evaluate((b) => b.scrollHeight - b.scrollTop - b.clientHeight)).toBeLessThan(8); // at its end
  // held at its height -- as tall as the most it asked, its conversation taller -- not shorter by its frame's edge each
  // time the page sizes it to its page
  const popup = page.locator(".app-popup:not(.waiting)");
  const tall = await popup.evaluate((n: HTMLElement) => n.offsetHeight);
  await body.evaluate(async () => {
    for (let i = 0; i < 10; i++) await new Promise((r) => requestAnimationFrame(r)); // (ten frames)
  });
  expect(await popup.evaluate((n: HTMLElement) => n.offsetHeight)).toBe(tall);
  const c = await box(card),
    s = await box(strip);
  expect(c.y + c.height).toBeLessThanOrEqual(s.y); // over what is above the pane
  await lines.nth(1).focus(); // from the keyboard: a line focused shows it too, Esc closes it
  await expect(card).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(card).toHaveCount(0);
  await expect(lines.nth(1)).toBeFocused();
  // a message clicked: the chat shown again, that turn picked
  await page.mouse.move(700, 300);
  await lines.nth(0).hover();
  await expect(card).toBeVisible();
  // (an earlier one, above the user's last message, where the card is kept as it is sized till the reader scrolls it:
  // the click's own scroll to it is the reader's, as any scroll the card did not make)
  await card.locator(".mh-you", { hasText: "Implement the plan." }).click();
  await expect(strip).toHaveCount(0);
  await expect(card).toHaveCount(0);
  await expect(chat(page).locator("#main .fl-turn.on")).toContainText("Implement the plan.");
});

test("a minimized pane's card scrolled by other than a wheel, a press, a key or a touch -- its scrollbar, the browser's find -- stays there as it is sized", async ({
  page,
}) => {
  await open(page);
  const codex = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX });
  await codex.click();
  await addNotepad(page, codex);
  await expect(notes(page)).toHaveCount(1);
  await minimize(here(page)).click();
  const line = chat(page).locator("#main > .chat.mini .mini-hist .mh-row").nth(0);
  await expect(line).toContainText("Spawn one subagent"); // the user's last message
  await page.mouse.move(700, 300);
  await line.hover();
  const card = chatCard(page); // (a popup of Chat's: its page over the page)
  await expect(card).toBeVisible();
  const body = card.locator(".mh-body");
  const top = () => body.evaluate((b) => b.scrollTop);
  await expect.poll(top).toBeGreaterThan(0); // at the user's last message, earlier turns above it
  // scrolled to its top by none of those (as its scrollbar dragged, or the browser's find, scrolls it)
  await body.evaluate((b) => (b.scrollTop = 0));
  // and sized again, as the page sizes it: its frame shorter (the lines where they were, the pointer on them)
  const tall = await body.evaluate((b) => b.clientHeight);
  await page
    .locator(".app-popup:not(.waiting)")
    .evaluate((n: HTMLElement) => (n.style.height = `${n.offsetHeight - 100}px`));
  await expect.poll(() => body.evaluate((b) => b.clientHeight)).toBeLessThan(tall - 50);
  await body.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))); // (its sizing seen)
  expect(await top()).toBe(0); // where it was scrolled, not back at the user's last message
});

test("a minimized pane's card, opened again for the same line, keeps its place: the pointer back on the line from the card", async ({
  page,
}) => {
  await open(page);
  const codex = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX });
  await codex.click();
  await addNotepad(page, codex);
  await expect(notes(page)).toHaveCount(1);
  await minimize(here(page)).click();
  const line = chat(page).locator("#main > .chat.mini .mini-hist .mh-row").nth(1);
  await expect(line).toContainText("done");
  await page.mouse.move(700, 300);
  await line.hover();
  const card = chatCard(page); // (a popup of Chat's: its page over the page)
  await expect(card).toBeVisible();
  const body = card.locator(".mh-body");
  const left = () => body.evaluate((b) => b.scrollHeight - b.scrollTop - b.clientHeight);
  await expect.poll(left).toBeLessThan(8); // opened at its end
  const c = await box(card);
  await page.mouse.move(c.x + c.width / 2, c.y + c.height / 2, { steps: 4 }); // into the card...
  await line.hover(); // ...and back onto its line: the card opened again for it
  await page.waitForTimeout(400);
  await expect(card).toBeVisible();
  expect(await left()).toBeLessThan(8); // still at its end, not at its top
});

test("a minimized pane's line drawn anew before its card opens: the card over the pane, at its end", async ({
  page,
}) => {
  // the actor's view as the server sends it, its latest turn's end moved on at each sending (as a message an app writes to
  // it moves it): its line drawn anew each time
  let end = 0;
  const sent = await chatAs(page, (v) => {
    const turns = (v as { turns?: { end?: number }[] }).turns;
    if (end && turns && turns.length) turns[turns.length - 1].end = end;
    return v;
  });
  await open(page);
  const codex = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX });
  await codex.click();
  await addNotepad(page, codex);
  await minimize(here(page)).click();
  const lines = chat(page).locator("#main > .chat.mini .mini-hist .mh-row");
  await expect(lines).toHaveCount(2);
  await page.mouse.move(700, 300);
  // the pointer come onto the line -- and the line drawn anew before its card opens, the browser's own mouseenter on the
  // new one not come yet. (The pointer on it: the card's anchor, which a hover card stays open on -- its popup's page
  // closes it a moment after the pointer is on neither.)
  const was = await lines.nth(1).elementHandle();
  await lines.nth(1).hover();
  end = NOW - 60;
  sent.again();
  await expect.poll(() => was!.evaluate((n) => !n.isConnected)).toBe(true);
  const card = chatCard(page); // (a popup of Chat's: its page over the page)
  await expect(card).toBeVisible();
  const c = await box(card),
    s = await box(chat(page).locator("#main > .chat.mini"));
  expect(c.y + c.height).toBeLessThanOrEqual(s.y); // placed over the pane, from the line drawn now
  end = NOW - 30;
  sent.again(); // drawn again, the card open
  await expect(card.locator(".mh-head")).toContainText("30s ago");
  const body = card.locator(".mh-body");
  await expect.poll(() => body.evaluate((b) => b.scrollHeight - b.scrollTop - b.clientHeight)).toBeLessThan(8); // at its end
});

test("a pane beside the page's own, minimized: its card over the page; an earlier turn opened, its commands fetched", async ({
  page,
}) => {
  await taskHome(page, true); // Codex and Claude, one task, side by side
  await open(page);
  await taskRow(page).click();
  await expect(other(page)).toHaveCount(1);
  await addNotepad(page, taskRow(page));
  await expect(notes(page)).toHaveCount(1);
  const frame = other(page);
  await minimize(frame).click(); // Claude's
  const lines = paneChat(frame).locator("main > .chat.mini .mini-hist .mh-row");
  await expect(lines).toHaveCount(2);
  await expect(lines.nth(0)).toContainText("/probe-greet Bob");
  await expect(lines.nth(1)).toContainText("Ahoy, Bob!");
  await page.mouse.move(700, 300);
  await lines.nth(1).hover();
  const card = chatCard(page); // (a popup of Chat's: its page over the page)
  await expect(card).toBeVisible();
  await expect(paneChat(frame).locator(".mh-card")).toHaveCount(0); // not in its pane, no taller than its strip
  await expect(card.locator(".mh-sep")).toHaveCount(16); // (the message sent mid-turn a turn of its own)
  expect(await afterLast(card)).toEqual(["mh-cmd Load skill pro", "mh-reply Ahoy, Bob!", "mh-now "]);
  await expect(lines.nth(1).locator(".ic.at-rest > .mk.ok")).toHaveCount(1);
  const c = await box(card),
    f = await box(other(page));
  expect(c.y + c.height).toBeLessThanOrEqual(f.y + 1); // above the pane, over the Notepad
  // an earlier turn: folded to its commands' count; opened, its six commands fetched
  const plan = card.locator('.mh-sum[data-turn="3"]');
  await expect(plan).toHaveText(/6 commands/);
  await plan.click();
  await expect(card.locator(".mh-cmd")).toHaveCount(7);
  // a command opened: the call and its output, as the commands list shows it
  await card.locator(".mh-cmd .line").first().click();
  await expect(card.locator(".mh-cmd.open .cv")).toHaveCount(1);
  await page.mouse.move(5, 5); // off the line and the card: closed
  await expect(card).toHaveCount(0);
});

test("mini-history loads one earlier page at a time and discards a late old revision", async ({ page }) => {
  let revision = "";
  const sent = await chatAs(page, (v) => {
    if (!revision) return v;
    const turns = (v.turns as Record<string, unknown>[]).slice(-5);
    return {
      ...v,
      history_revision: revision,
      turns_from: 45,
      turns_count: 50,
      turns: turns.map((t, i) => ({ ...t, n: 45 + i, text: "Recent " + revision + " turn " + (45 + i) })),
    };
  });
  const pages: { revision: string; from: number; to: number }[] = [];
  let release!: () => void;
  let oldReturned = false;
  let readingPopup = false;
  let readingFurther = false;
  const held = new Promise<void>((done) => (release = done));
  await page.route(/\/api\/chat\/[^/?]+\?/, async (route) => {
    const q = new URL(route.request().url()).searchParams;
    if (!revision || !q.has("summaries")) return route.fallback();
    const r = revision,
      from = Number(q.get("from")),
      to = Number(q.get("to"));
    // Full Chat can also probe history as the pane minimizes. Supply only the popup ranges during this test.
    const popupRange = (from === 25 && to === 45) || (readingFurther && from === 5 && to === 25);
    if (!readingPopup || !popupRange) {
      return route.fulfill({ json: { history_revision: r, turns: [], turns_from: from, turns_count: 50 } });
    }
    pages.push({ revision: r, from, to });
    if (r === "old") await held;
    const turns = Array.from({ length: to - from }, (_, i) => ({
      n: from + i,
      row_id: 1000 + from + i,
      at: NOW,
      text: r + " turn " + (from + i),
      calls: 0,
      bare: true,
      replies: [],
    }));
    await route.fulfill({ json: { history_revision: r, turns, turns_from: from, turns_count: 50 } });
    if (r === "old") oldReturned = true;
  });
  try {
    await open(page);
    const codex = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX });
    await codex.click();
    await addNotepad(page, codex);
    await minimize(here(page)).click();
    const lines = chat(page).locator("#main > .chat.mini .mh-row");
    await expect(lines).toHaveCount(2);
    await page.mouse.move(700, 300);
    await expect(chatCard(page)).toHaveCount(0);
    revision = "old";
    sent.again();
    await expect(lines.first()).toContainText("Recent old turn 49");
    readingPopup = true;
    await lines.nth(1).hover();
    const card = chatCard(page);
    await expect(card.locator(".mh-sep")).toHaveCount(5);
    await expect(card.getByRole("button", { name: "Loading earlier turns…" })).toBeDisabled();
    await expect.poll(() => pages).toEqual([{ revision: "old", from: 25, to: 45 }]);

    revision = "current";
    sent.again();
    await expect(lines.first()).toContainText("Recent current turn 49");
    await expect.poll(() => pages).toContainEqual({ revision: "current", from: 25, to: 45 });
    await expect(card.locator(".mh-sep")).toHaveCount(25);
    await expect(card.getByText("current turn 25", { exact: true })).toBeAttached();
    release();
    await expect.poll(() => oldReturned).toBe(true);
    readingFurther = true;
    const more = card.getByRole("button", { name: "Show earlier turns" });
    await more.click();
    await expect(card.locator(".mh-sep")).toHaveCount(45);
    await expect(card.getByText("current turn 5", { exact: true })).toBeAttached();
    await expect(card.getByText(/^old turn /)).toHaveCount(0);
    expect(pages).toEqual([
      { revision: "old", from: 25, to: 45 },
      { revision: "current", from: 25, to: 45 },
      { revision: "current", from: 5, to: 25 },
    ]);
  } finally {
    release();
  }
});

// The line between a minimized pane's message box and its last lines, dragged: the box's share of the room the two take,
// kept in this browser for every minimized pane -- the pane beside too -- and double-clicked, as it was.
test("a minimized pane's line between its box and its last lines, dragged: the room shared so, kept; double-clicked, as it was", async ({
  page,
}) => {
  await taskHome(page, true); // Codex and Claude, one task, side by side
  await open(page);
  await taskRow(page).click();
  await expect(other(page)).toHaveCount(1);
  await addNotepad(page, taskRow(page));
  await expect(notes(page)).toHaveCount(1);
  const frame = other(page);
  await minimize(here(page)).click(); // this page's own pane (Codex), and the one beside it (Claude) with it
  const strip = chat(page).locator("#main > .chat.mini"),
    fstrip = paneChat(frame).locator("main > .chat.mini");
  // (its box: the message box, or the line saying it can't be messaged from here -- as mini.ts's grip takes either;
  // loaded again below, WebKit has drawn one, then the other, as the actor's listing came: NaN while neither is shown)
  const widths = async (s: Locator) => [
    (await s.locator(":scope > :is(.composer, .readonly)").boundingBox())?.width ?? NaN,
    (await s.locator(":scope > .mini-hist").boundingBox())?.width ?? NaN,
  ];
  await expect(strip.locator(":scope > .mini-hist")).toBeVisible();
  await expect(fstrip.locator(":scope > .mini-hist")).toBeVisible();
  const [b0, h0] = await widths(strip);
  expect(b0 / (b0 + h0)).toBeCloseTo(0.4, 1); // two parts in five at first
  const [fb0, fh0] = await widths(fstrip);
  const grip = strip.locator(":scope > .mini-grip");
  const g = await box(grip);
  expect(Math.abs(g.x + g.width / 2 - (await box(strip.locator(":scope > .mini-hist"))).x)).toBeLessThan(2); // on the line
  await page.mouse.move(g.x + g.width / 2, g.y + g.height / 2);
  await page.mouse.down();
  await page.mouse.move(g.x + g.width / 2 + 60, g.y + g.height / 2, { steps: 4 });
  await expect(chatCard(page)).toHaveCount(0); // over the lines while dragging: no card
  await page.mouse.move(g.x + g.width / 2 + 100, g.y + 4, { steps: 4 });
  await page.mouse.up();
  const [b1, h1] = await widths(strip);
  expect(Math.abs(b1 - (b0 + 100))).toBeLessThan(2); // the box 100px wider, the lines as much narrower
  expect(Math.abs(b1 + h1 - (b0 + h0))).toBeLessThan(2);
  const chatDoc = await chatDocument(page); // (kept by Chat, in its origin's storage: every pane's frame shares it)
  const kept = Number(await chatDoc.evaluate(() => localStorage.getItem("ag-platform-mini-split")));
  expect(kept).toBeCloseTo(b1 / (b1 + h1), 2);
  // the pane beside: the same share
  await expect
    .poll(async () => {
      const [b, h] = await widths(fstrip);
      return Math.round((b / (b + h)) * 100);
    })
    .toBe(Math.round(kept * 100));
  expect(Math.abs((await widths(fstrip)).reduce((a, b) => a + b) - (fb0 + fh0))).toBeLessThan(2);
  // a share too small for a pane (made in a wider one, another page of the platform's: its change heard as a storage
  // event): its box held at 150px, the lines the rest -- the room still filled
  await chatDoc.evaluate(() => {
    localStorage.setItem("ag-platform-mini-split", "0.2");
    dispatchEvent(new StorageEvent("storage", { key: "ag-platform-mini-split" }));
  });
  await expect.poll(async () => Math.round((await widths(fstrip))[0])).toBe(150);
  expect(Math.abs((await widths(fstrip)).reduce((a, b) => a + b) - (fb0 + fh0))).toBeLessThan(2);
  // as far left as it goes: the box 150px at the least, the lines the rest -- the two still the whole room
  const g0 = await box(grip);
  await page.mouse.move(g0.x + g0.width / 2, g0.y + g0.height / 2);
  await page.mouse.down();
  await page.mouse.move(g0.x - 2000, g0.y + g0.height / 2, { steps: 4 });
  await page.mouse.up();
  const [bl, hl] = await widths(strip);
  expect(Math.abs(bl - 150)).toBeLessThan(2);
  expect(Math.abs(bl + hl - (b0 + h0))).toBeLessThan(2);
  // as far right as it goes: the lines 140px at the least
  const g1 = await box(grip);
  await page.mouse.move(g1.x + g1.width / 2, g1.y + g1.height / 2);
  await page.mouse.down();
  await page.mouse.move(g1.x + 2000, g1.y + g1.height / 2, { steps: 4 });
  await page.mouse.up();
  expect(Math.abs((await widths(strip))[1] - 140)).toBeLessThan(2);
  // kept: the page loaded again, the pane minimized again
  await page.reload();
  await expect(strip.locator(":scope > .mini-hist")).toBeVisible();
  await expect.poll(async () => Math.abs((await widths(strip))[1] - 140) < 2).toBe(true);
  // double-clicked: as it was, here and in the pane beside
  await strip.locator(":scope > .mini-grip").dblclick();
  await expect
    .poll(async () => {
      const [b2, h2] = await widths(strip);
      return Math.round((b2 / (b2 + h2)) * 10) / 10;
    })
    .toBe(0.4);
  expect(await (await chatDocument(page)).evaluate(() => localStorage.getItem("ag-platform-mini-split"))).toBeNull();
  await expect
    .poll(async () => {
      const [b, h] = await widths(fstrip);
      return Math.round((b / (b + h)) * 100);
    })
    .toBe(Math.round((fb0 / (fb0 + fh0)) * 100));
  // dragged in the pane beside, out of it and up over the Notepad's frame, let go there: the drag over, kept -- the
  // pointer its frame's while pressed (its grip's: the drag goes on over the page, the cursor its)
  const fg = await box(paneChat(frame).locator("main > .chat.mini > .mini-grip")),
    fp = await box(other(page));
  const besideDoc = await (await frame.locator("iframe.app-frame").elementHandle())!.contentFrame();
  await besideDoc!.evaluate(() =>
    document.addEventListener(
      "gotpointercapture",
      (e) => ((window as unknown as { held: string }).held = (e.target as Element).className),
      true,
    ),
  );
  await page.mouse.move(fg.x + fg.width / 2, fg.y + fg.height / 2);
  await page.mouse.down();
  await page.mouse.move(fg.x + fg.width / 2 + 40, fg.y + fg.height / 2, { steps: 3 });
  await expect(paneChat(frame).locator("#pane-here")).toHaveAttribute("data-mini-drag", "here");
  await expect(paneChat(frame).locator("html")).toHaveAttribute("data-mini-drag");
  expect(await besideDoc!.evaluate(() => (window as unknown as { held?: string }).held)).toBe("mini-grip");
  const after = (l: Locator) => l.evaluate((n) => getComputedStyle(n, "::after").width);
  expect(await after(paneChat(frame).locator("main > .chat.mini > .mini-grip"))).toBe("3px"); // its line drawn as dragged...
  expect(await after(strip.locator(":scope > .mini-grip"))).toBe("1px"); // ...not the page's own
  await page.mouse.move(fp.x - 150, fg.y + fg.height / 2, { steps: 4 });
  await page.mouse.move(fp.x - 200, fg.y - 120, { steps: 4 }); // over the Notepad
  await page.mouse.up();
  await expect(paneChat(frame).locator("#pane-here")).not.toHaveAttribute("data-mini-drag");
  await expect(paneChat(frame).locator("html")).not.toHaveAttribute("data-mini-drag");
  await expect(fstrip.locator(":scope > .composer")).toHaveJSProperty("offsetWidth", 150); // as far left as it goes
  const chatNow = await chatDocument(page); // (the page loaded again since: its frame anew)
  await expect.poll(() => chatNow.evaluate(() => localStorage.getItem("ag-platform-mini-split"))).not.toBeNull();
  await expect.poll(async () => Math.round((await widths(strip))[0])).toBeLessThan(Math.round(b0) - 10); // the page's own told
});
