// The actor's other views (page.html: "the Terminal view", "the History view", "the Transcript view") and the Details
// panel beside the chat ("the selected agent", "the chat"'s context cards).
import { againItems, chat, expect, lighthouseHeld, lighthouseRouted, homeAs, paneChat, test } from "./test";
import { CLAUDE, CODEX, NOW, masks, open, openActor } from "./home";
import { side } from "./sidebar";

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
const CODEX_CHANNEL = "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b";
const beside = process.platform === "darwin" ? "Meta" : "Control";

test("the Terminal view of a session with no terminal says so", async ({ page }) => {
  await openActor(page, CLAUDE);
  await chat(page).locator("#controls").getByRole("button", { name: "Terminal" }).click();
  await expect(chat(page).locator("#main")).toHaveScreenshot("terminal.png", { mask: masks(page) });
});

test("the History view lists the agent's history", async ({ page }) => {
  // the build of its tasks it asks for as it opens held, not answered: the view as it is while ag is asked
  await lighthouseHeld(page, (call) => call === "history.build");
  await openActor(page, CLAUDE);
  await chat(page).locator("#controls").getByRole("button", { name: "History" }).click();
  await expect(chat(page).locator("#main")).toContainText("probe-greet");
  await expect(chat(page).locator("#main")).toHaveScreenshot("history.png", { mask: masks(page) });
});

test("two panes on History, side by side: each its own rows picked, its own panel", async ({ page }) => {
  await open(page);
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE }).click();
  await side(page)
    .locator("#agents .agent:not([data-of-app])", { hasText: CODEX })
    .click({ modifiers: [beside] });
  const second = page.locator("#panes > .pane").nth(1);
  await expect(second).toHaveCount(1);
  const here = chat(page),
    other = paneChat(second); // (each pane's Chat: its frame)
  await here.locator("#controls").getByRole("button", { name: "History" }).click();
  await other.locator("#controls").getByRole("button", { name: "History" }).click();
  const rowsOf = (pane: typeof here) => pane.locator(".hist .h-list .h-row");
  await expect(rowsOf(here).first()).toBeVisible();
  await expect(rowsOf(other).first()).toBeVisible();
  await rowsOf(here).first().locator(".h-main").click();
  await expect(rowsOf(here).first()).toHaveClass(/\bon\b/);
  await expect(here.locator(".h-side.open")).toHaveCount(1);
  await expect(other.locator(".hist .h-row.on")).toHaveCount(0); // not picked in the other's
  await expect(other.locator(".h-side.open")).toHaveCount(0);
  await rowsOf(other).first().locator(".h-main").click();
  await expect(other.locator(".h-side.open")).toHaveCount(1);
  await expect(rowsOf(here).first()).toHaveClass(/\bon\b/); // the first's kept
});

// History's rows picked by a drag, as text is (its press followed by the panel kit: lighthouse.ui.followPress): from the
// row pressed to the one the pointer is over -- and the drag over however it ends, its release unheard too (let go
// where the frame never hears it: a move with no button held in its frame), what it picked kept, the pointer's moves
// after it nothing to the rows.
test("History's rows picked by a drag, which ends however its release goes", async ({ page }) => {
  await openActor(page, CLAUDE);
  const here = chat(page);
  await here.locator("#controls").getByRole("button", { name: "History" }).click();
  const rows = here.locator(".hist .h-list .h-row");
  await expect(rows.nth(2)).toBeVisible();
  const at = async (i: number) => {
    const b = (await rows.nth(i).locator(".h-main").boundingBox())!;
    return { x: b.x + Math.min(40, b.width / 2), y: b.y + b.height / 2 };
  };
  const [first, third] = [await at(0), await at(2)];
  await rows
    .first()
    .evaluate(() =>
      addEventListener(
        "pointerdown",
        (ev) => ((window as unknown as { __pointer: number }).__pointer = ev.pointerId),
        true,
      ),
    );
  await page.mouse.move(first.x, first.y);
  await page.mouse.down();
  await page.mouse.move(third.x, third.y, { steps: 6 });
  await expect(here.locator(".hist .h-row.on")).toHaveCount(3);
  await rows.first().evaluate(
    (_row, [x, y]) =>
      window.dispatchEvent(
        new PointerEvent("pointermove", {
          pointerId: (window as unknown as { __pointer: number }).__pointer,
          pointerType: "mouse",
          isPrimary: true,
          buttons: 0,
          clientX: x,
          clientY: y,
          bubbles: true,
        }),
      ),
    [third.x, third.y],
  );
  await expect(here.locator(".h-side.open")).toHaveCount(1); // (over: the panel of what it picked)
  await page.mouse.move(first.x, first.y, { steps: 4 }); // (Playwright's button still held)
  await page.mouse.up();
  await expect(here.locator(".hist .h-row.on")).toHaveCount(3);
});

test("Details opens beside the chat, and closes", async ({ page }) => {
  await openActor(page, CLAUDE);
  const details = chat(page).locator("#controls .details-btn").last();
  await details.click();
  await expect(page).toHaveScreenshot("details.png", { mask: masks(page) });
  await details.click();
});

test("Details is one panel: the agent, its context and the Gatherer's work, one under another", async ({ page }) => {
  // the Claude Code actor run by the platform, its message box open: for `/context`, below
  const homes = await homeAs(page, (home) => {
    for (const g of home.gatherers as { agents: Record<string, unknown>[] }[])
      for (const a of g.agents)
        if (a.channel === CLAUDE_CHANNEL)
          Object.assign(a, {
            session: { ...((a.session as object) || {}), session_id: CLAUDE_CHANNEL, status: "idle" },
            chattable: true,
          });
    return home;
  });
  await openActor(page, CLAUDE);
  await expect.poll(() => homes.sent()).toBe(true);
  await chat(page).locator("#controls .details-btn").last().click();
  const drawer = chat(page).locator(".drawer"); // (Chat's: in its frame)
  await expect(drawer.locator(".drawer-head button")).toHaveCount(0); // no sides to pick, no × of its own
  await expect(drawer.locator(".drawer-part > h4")).toContainText(["Agent", "Context", "Gatherer"]);
  await expect(drawer.locator(".facts")).toBeVisible();
  await chat(page).locator("#controls .details-btn").last().click(); // its button again closes it
  await expect(drawer).toHaveCount(0);
  // `/context` in the message box: the panel opened at its Context part
  await chat(page).locator("#composer-text").fill("/context");
  await chat(page).locator("#composer-text").press("Enter");
  const context = drawer.locator("#details-context");
  await expect(context).toBeInViewport();
  const top = await context.evaluate(
    (n) => n.getBoundingClientRect().top - n.closest(".drawer-body")!.getBoundingClientRect().top,
  );
  expect(Math.abs(top)).toBeLessThan(2);
});

test("an item opened in the Context panel stays open as the context grows", async ({ page }) => {
  // the actor's detail as Chat's connection brings it (agents.view's `detail`: Details' and the Messages view's, one
  // stream), sent again with an item more at the context's end: what ag stored since the latest call (`after_read`), as
  // each new message adds to it
  let more: Record<string, unknown> | null = null;
  const r = await lighthouseRouted(page);
  r.changes.push((call, _args, item) => {
    if (call !== "agents.view" || !more || !item.detail) return item;
    const d = item.detail as Record<string, unknown>;
    return { ...item, detail: { ...d, after_read: [...((d.after_read as unknown[]) || []), more] } };
  });
  await openActor(page, CLAUDE);
  await chat(page).locator("#controls .details-btn").last().click();
  const items = chat(page).locator(".drawer .ctx details.item");
  await expect(items.first()).toBeVisible();
  const before = await items.count();
  const opened = items.nth(1);
  await opened.locator("summary").click();
  await expect(opened.locator("pre")).toBeVisible();

  more = {
    position: null,
    group: "Stored since the latest call",
    name: "user_message",
    tokens: 3,
    row_id: 999999,
    made_id: null,
    at: NOW,
    clipped: 0,
    text: "a message stored after the latest call",
  };
  againItems(r, "agents.view", "detail"); // the latest detail sent again, an item more

  await expect(items).toHaveCount(before + 1);
  await expect(items.last()).toContainText("a message stored after the latest call");
  await expect(items.nth(1)).toHaveJSProperty("open", true);
  await expect(items.nth(1).locator("pre")).toBeVisible();
});

test("the agent's detail followed only while Details or Messages shows it: Details never said empty, nor another's", async ({
  page,
}) => {
  // each agents.view asking for an actor's detail (its own stream: chat/watch.ts), by the actor
  const r = await lighthouseRouted(page);
  const followed = (channel: string) =>
    (r.made["agents.view"] || []).filter((a) => a.channel === channel && a.detail).length;
  await openActor(page, CLAUDE);
  const details = chat(page).locator("#controls .details-btn").last();
  await expect(details).toBeVisible();
  expect(followed(CLAUDE_CHANNEL)).toBe(0); // Chat's view, Details closed: not followed
  // what Details says in place of the calls, each time it draws it: never that there are none, while they load
  await chat(page)
    .locator("body")
    .evaluate(() => {
      const said: string[] = [];
      (window as unknown as { said: string[] }).said = said;
      new MutationObserver(() => {
        for (const n of document.querySelectorAll(".drawer-body > .empty")) said.push(n.textContent || "");
      }).observe(document.body, { subtree: true, childList: true, characterData: true });
    });
  const said = () =>
    chat(page)
      .locator("body")
      .evaluate(() => [...new Set((window as unknown as { said: string[] }).said)]);
  const parts = chat(page).locator(".drawer .drawer-part > h4");
  await details.click();
  await expect(parts).toContainText(["Agent", "Context", "Gatherer"]);
  expect(followed(CLAUDE_CHANNEL)).toBe(1);
  await details.click(); // closed: let go of, what came with it
  await expect(chat(page).locator(".drawer")).toHaveCount(0);
  await details.click(); // opened again: followed again
  await expect(parts).toContainText(["Agent", "Context", "Gatherer"]);
  expect(followed(CLAUDE_CHANNEL)).toBe(2);
  expect((await said()).filter((t) => t !== "Loading\u2026")).toEqual([]);
  // another actor shown in the pane, Details open: its own detail followed and drawn, never the last one's
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX }).click();
  await expect(chat(page).locator(".drawer .agent-own")).toContainText("Codex");
  expect(followed(CODEX_CHANNEL)).toBe(1);
  // the Messages view, picked in Details: shown, Details closed, its rows drawn
  await chat(page).locator(".drawer .more-views button", { hasText: "Messages" }).click();
  await expect(chat(page).locator(".drawer")).toHaveCount(0);
  await expect(chat(page).locator(".chat-frame.ctx .run strong")).toHaveText("Messages");
  expect(followed(CODEX_CHANNEL)).toBeGreaterThanOrEqual(1);
});
