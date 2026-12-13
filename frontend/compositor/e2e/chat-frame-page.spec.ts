// What the page did for its own agent pane, done for Chat's panel in the pane's frame (apps/chat's frame/): the page's
// own keys pressed in the message box are the page's (frame/keys.ts) -- the command palette's key opens the palette, the
// box as it was; ⌃T (a Mac's) opens a new tab, the two letters before the cursor not swapped as a text box swaps them --;
// the list shows an actor running once its harness has a turn ag has not stored yet, as Chat's view of it says
// (frame/opened.ts: ui.set_opened); the pane laid out for a phone's width when the page is that narrow (ui.pane's
// `narrow`); and a press in a pane marks it in focus at once, in its frame and on the page.
import type { Page } from "@playwright/test";
import { chat, chatAs, expect, homeAs, paneChat, test } from "./test";
import { CLAUDE, CODEX, openActor } from "./home";
import { side } from "./sidebar";

const MAC = process.platform === "darwin";
const BESIDE = MAC ? "Meta" : "Control";
const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";

/** Claude shown, its session one that can be messaged here: its message box, "ab" typed in it. */
async function messageBox(page: Page) {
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
  homes.again();
  const box = chat(page).locator("#composer-text");
  await expect(box).toBeEnabled();
  await box.focus(); // (Firefox, driven, gives a frame's box no focus on a click: as chat-esc.spec.ts does)
  await page.keyboard.type("ab");
  await expect(box).toHaveValue("ab");
  return box;
}

test("the palette's key in an actor's message box opens the page's palette, the box as it was", async ({ page }) => {
  const box = await messageBox(page);
  await box.press(MAC ? "Meta+Shift+Space" : "Control+Shift+Space");
  await expect(page.getByRole("dialog", { name: "Commands" })).toBeVisible();
  await expect(box).toHaveValue("ab");
});

test("⌃T in an actor's message box opens a new tab, its letters as they were typed (a Mac's key)", async ({ page }) => {
  test.skip(!MAC, "⌃T is the page's on a Mac alone");
  const box = await messageBox(page);
  const tabs = page.locator(".lay-tabs:visible .lay-tab");
  await expect(tabs).toHaveCount(1);
  await box.press("Control+t");
  await expect(box).toHaveValue("ab"); // not "ba": the page's key, not the box's
  await expect(tabs).toHaveCount(2);
});

test("an actor whose harness has a turn ag has not stored yet is running in the list, as Chat's view says", async ({
  page,
}) => {
  let opening = false;
  const views = await chatAs(page, (v, args) =>
    opening && args.channel === CLAUDE_CHANNEL
      ? { ...v, opening: { text: "hi", cid: null, began: Date.now() / 1000, seen: true, unseen: false } }
      : v,
  );
  await openActor(page, CLAUDE);
  await expect(chat(page).locator("#main")).toContainText("Ahoy, Bob!");
  const dot = side(page)
    .locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE })
    .locator(":scope > .a-main > .dot");
  await expect(dot).not.toHaveAttribute("aria-label", "Running");
  opening = true; // the harness has the message
  views.again();
  await expect(dot).toHaveAttribute("aria-label", "Running");
  opening = false; // stored, or gone: the list as ag has it again
  views.again();
  await expect(dot).not.toHaveAttribute("aria-label", "Running");
});

test("at a phone's width the pane is laid out for it, as the page is, and back when it widens", async ({ page }) => {
  await openActor(page, CLAUDE);
  const minimize = chat(page).getByRole("button", { name: "Minimize pane", exact: true });
  await expect(minimize).toBeVisible();
  await page.setViewportSize({ width: 700, height: 900 });
  await expect(chat(page).locator("html")).toHaveClass(/(^| )page-narrow( |$)/);
  await expect(minimize).toBeVisible();
  await page.setViewportSize({ width: 1300, height: 900 });
  await expect(chat(page).locator("html")).not.toHaveClass(/(^| )page-narrow( |$)/);
  await expect(minimize).toBeVisible();
  await page.setViewportSize({ width: 700, height: 900 });
  await minimize.click();
  await expect(page.locator("#pane-here")).toBeHidden();
  await page.setViewportSize({ width: 1300, height: 900 });
  await side(page).locator("#agents .agent", { hasText: CLAUDE }).click();
  await expect(page.locator("#pane-here")).toBeVisible();
});

test("two agents in a split tab keep their header controls on one line", async ({ page }) => {
  await openActor(page, CODEX);
  await side(page)
    .locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE })
    .click({ modifiers: [BESIDE] });
  const panes = page.locator("#panes > .pane");
  await expect(panes).toHaveCount(2);

  for (const width of [1300, 850]) {
    await page.setViewportSize({ width, height: 900 });
    for (const pane of await panes.all()) {
      const header = paneChat(pane).locator("#pane-head");
      await expect(header.locator(".pane-who .tx")).toBeVisible();
      await expect(header.getByRole("button", { name: "Show", exact: true })).toBeVisible();
      await expect(header.getByRole("button", { name: "Details", exact: true })).toBeVisible();
      await expect
        .poll(() =>
          header.evaluate((head) => {
            const { left, right } = head.getBoundingClientRect();
            const boxes = [...head.querySelectorAll(".pane-who > .logo, button")]
              .map((el) => el.getBoundingClientRect())
              .filter((box) => box.width && box.height);
            const centers = boxes.map((box) => box.top + box.height / 2);
            return {
              oneLine: Math.max(...centers) - Math.min(...centers) <= 1,
              fits: boxes.every((box) => box.left >= left && box.right <= right),
              noOverlap: boxes.every((box, i) => i === 0 || boxes[i - 1].right <= box.left),
            };
          }),
        )
        .toEqual({ oneLine: true, fits: true, noOverlap: true });
    }
  }

  const header = paneChat(panes.last()).locator("#pane-head");
  await header.getByRole("button", { name: "Show", exact: true }).click();
  const menu = header.locator(".fl-shown-pop");
  await expect(menu.getByRole("checkbox", { name: "Commands", exact: true })).toBeVisible();
  await expect(menu.getByRole("button", { name: "Collapse all" })).toBeVisible();
  await expect(menu.getByRole("button", { name: "Expand all" })).toBeVisible();
  expect(
    await menu.evaluate((el) => {
      const { left, right } = el.getBoundingClientRect();
      return left >= 0 && right <= document.documentElement.clientWidth;
    }),
  ).toBe(true);
  // a width that is a fraction of a pixel, as another system's fonts give it (Linux's: 190.4px, which offsetWidth
  // rounds down): placed again, still inside the frame
  expect(
    await menu.evaluate((el) => {
      (el as HTMLElement).style.width = "190.4px";
      window.dispatchEvent(new Event("resize"));
      const { left, right } = el.getBoundingClientRect();
      return left >= 0 && right <= document.documentElement.clientWidth;
    }),
  ).toBe(true);
});

test("a press in a pane marks it in focus as it comes, in its frame and on the page", async ({ page, browserName }) => {
  await openActor(page, CODEX);
  await side(page)
    .locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE })
    .click({ modifiers: [BESIDE] });
  const panes = page.locator("#panes > .pane");
  await expect(panes).toHaveCount(2);
  const first = panes.first();
  await expect(first).not.toHaveClass(/(^| )focused( |$)/); // (the one opened beside it is)
  // (WebKit tells the page nothing as the focus goes from one frame to another -- from the Sidebar's, its rows pressed
  // -- till the frame's own word comes: there the press comes from the page's focus, as it did with the list the page's)
  if (browserName === "webkit") await page.locator("#about-btn").focus();
  // what each side has of the focus as the press reaches the frame's own parts, before any word of it has crossed
  await page.evaluate(() => {
    const w = window as unknown as { agMarked: boolean[] };
    w.agMarked = [];
    addEventListener(
      "message",
      (e) => {
        const d = e.data as { op?: string } | null;
        if (d && d.op === "_pressed")
          w.agMarked.push(!!document.querySelector("#panes > .pane")?.classList.contains("focused"));
      },
      true,
    );
  });
  const frame = paneChat(first);
  await frame.locator("body").evaluate(() => {
    const w = window as unknown as { agMarked: boolean[] };
    w.agMarked = [];
    document.addEventListener("pointerdown", () =>
      w.agMarked.push(!!document.getElementById("pane-here")?.classList.contains("focused")),
    );
  });
  await frame.locator("#main").click({ position: { x: 40, y: 40 } });
  await expect(first).toHaveClass(/(^| )focused( |$)/);
  expect(await frame.locator("body").evaluate(() => (window as unknown as { agMarked: boolean[] }).agMarked)).toEqual([
    true,
  ]);
  // the page's (what it routes keys by): as its frame takes the focus -- Firefox, driven, gives a frame none on a press
  // (the press's word, a moment after, does it there)
  if (browserName !== "firefox")
    expect(await page.evaluate(() => (window as unknown as { agMarked: boolean[] }).agMarked)).toEqual([true]);
});
