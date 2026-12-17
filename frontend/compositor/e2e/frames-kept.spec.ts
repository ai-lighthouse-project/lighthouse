// EVERY PANEL'S FRAME KEPT WHERE IT IS (DESIGN.md, "The end": the compositor's frame host -- a panel's frame never moves
// in the DOM, as a browser loads a moved frame anew, its page's state lost). The page's frames watched through the
// reader's ways around the screen -- screen tabs and tasks switched, a panel beside, a bar dragged, a panel moved by its
// menu, a chat minimized and back, a new tab, Settings, the Monitor over the screen -- and none loaded twice, none taken
// out of the page and put back. A frame made anew where the page closed one (a pane closed, a task left) is a frame of
// its own: loaded once.
import type { Page } from "@playwright/test";
import { chat, expect, oneProcess, panelMenu, paneChat, test } from "./test";
import { CLAUDE, CODEX, open } from "./home";
import { addNotepad, taskHome, taskRow } from "./task-home";
import { side } from "./sidebar";
import { openSettings, settingsPane } from "./settings-app";

oneProcess(); // (a bar dragged across frames: e2e/test.ts)

/** What the page's frames did: each frame the page made, by what it showed -- its loads, and its moves (taken out of the
 * page and put back in it). Installed before the page's own script, in the page alone (not in its frames). */
function watchFrames() {
  if (window !== window.top) return;
  type Seen = { name: string; loads: number; moves: number; out: boolean };
  const seen = new WeakMap<Element, Seen>();
  const all: Seen[] = [];
  const of = (f: Element): Seen => {
    let s = seen.get(f);
    if (!s) {
      s = { name: "", loads: 0, moves: 0, out: false };
      seen.set(f, s);
      all.push(s);
    }
    const pane = f.closest("[data-app]");
    s.name = `${pane?.getAttribute("data-app") || "?"} ${pane?.getAttribute("aria-label") || ""}`.trim();
    return s;
  };
  const frames = (n: Node): Element[] =>
    n.nodeType !== 1
      ? []
      : [
          ...((n as Element).localName === "iframe" ? [n as Element] : []),
          ...(n as Element).querySelectorAll("iframe"),
        ];
  // a frame's load is no event that bubbles: heard as it is captured, on its way down to the frame
  document.addEventListener(
    "load",
    (ev) => {
      const t = ev.target as Element | null;
      if (t && t.localName === "iframe") of(t).loads++;
    },
    true,
  );
  new MutationObserver((records) => {
    for (const r of records) {
      for (const n of r.removedNodes) for (const f of frames(n)) of(f).out = true;
      for (const n of r.addedNodes)
        for (const f of frames(n)) {
          const s = of(f);
          if (s.out) s.moves++;
          s.out = false;
        }
    }
  }).observe(document, { childList: true, subtree: true });
  (window as unknown as { framesSeen: () => Seen[] }).framesSeen = () => all.map((s) => ({ ...s }));
}

const seen = (page: Page) =>
  page.evaluate(() =>
    (window as unknown as { framesSeen: () => { name: string; loads: number; moves: number }[] }).framesSeen(),
  );

/** No frame loaded twice, none moved: those that did, named (an empty list, the page kept every one in its place). */
async function moved(page: Page): Promise<string[]> {
  return (await seen(page))
    .filter((s) => s.loads > 1 || s.moves > 0)
    .map((s) => `${s.name}: ${s.loads} loads, ${s.moves} moves`);
}

const row = (page: Page, text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");
const box = async (page: Page, sel: string) => (await page.locator(sel).boundingBox())!;

test("the page's frames stay where they are as two panes are minimized under an app and shown whole again", async ({
  page,
}) => {
  // (first: before the tests after it open apps in the test home's group, which a task of its own then holds)
  await page.addInitScript(watchFrames);
  await taskHome(page, true); // Claude and Codex, one task, side by side
  await open(page);
  await taskRow(page).click();
  const panes = page.locator("#panes > .pane");
  await expect(panes).toHaveCount(2);
  await addNotepad(page, taskRow(page)); // Notepad above both
  await expect(page.locator("#top-row > .app-pane[data-app=notepad]")).toHaveCount(1);
  const other = paneChat(panes.nth(1));
  await chat(page).locator("button[aria-label='Collapse chat']:visible").first().click(); // both minimized
  await expect(other.locator("main > .chat.mini")).toHaveCount(1);
  await other.locator("main > .chat.mini .mini-hist .mh-row").first().click(); // both whole again
  await expect(other.locator("main > .chat.mini")).toHaveCount(0);
  await expect(chat(page).locator("#main > .chat.mini")).toHaveCount(0);
  expect(await moved(page)).toEqual([]);
});

test("the page's frames stay where they are through tabs, tasks, a panel beside, a bar dragged, a panel moved", async ({
  page,
}) => {
  await page.addInitScript(watchFrames);
  await open(page);
  await row(page, CLAUDE).click(); // tab 1: Claude
  await addNotepad(page, row(page, CLAUDE)); // its task: a Notepad above its pane
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  await expect(notes).toHaveCount(1);
  await row(page, CODEX).click(); // tab 2: Codex
  await expect(tabs(page)).toHaveCount(2);
  for (let i = 0; i < 2; i++) {
    await tabs(page).nth(0).click(); // tab 1 again: its Notepad shown as it was kept
    await expect(notes).toHaveCount(1);
    await tabs(page).nth(1).click();
    await expect(notes).toHaveCount(0);
  }
  await tabs(page).nth(0).click();
  await expect(notes).toHaveCount(1);
  // the bar between the Notepad and Claude's pane dragged down
  const n = await notes.boundingBox();
  const h = await box(page, "#pane-here");
  const y = (n!.y + n!.height + h.y) / 2;
  await page.mouse.move(h.x + h.width / 2, y);
  await page.mouse.down();
  await page.mouse.move(h.x + h.width / 2, y + 40, { steps: 6 });
  await page.mouse.up();
  // the Notepad moved from its menu to the right of the pane, then back on top
  for (const where of ["To the right", "To the top"]) {
    const menu = await panelMenu(page, notes);
    await menu.getByRole("menuitem", { name: where }).click();
    await expect(menu).toHaveCount(0);
  }
  // the Notepad moved to a new tab of its task, the task's tabs switched, and back into one tab
  const chips = page.locator(".lay-strip:visible .lay-ttab");
  await (await panelMenu(page, notes)).getByRole("menuitem", { name: "To a new tab of this task" }).click();
  await page.mouse.move(0, 0);
  await expect(chips).toHaveCount(2);
  await chips.nth(0).click();
  await expect(notes).toHaveCount(0);
  await chips.nth(1).click();
  await expect(notes).toHaveCount(1);
  await tabs(page).nth(1).click();
  await tabs(page).nth(0).click();
  await expect(notes).toHaveCount(1);
  expect(await moved(page)).toEqual([]);
});

test("what watches the frames sees one moved: taken out of the page and put back, it loads again", async ({ page }) => {
  await page.addInitScript(watchFrames);
  await open(page);
  await row(page, CLAUDE).click();
  await expect(paneChat(page.locator("#pane-here")).locator("body")).toBeVisible();
  await page.evaluate(() => {
    const pane = document.querySelector<HTMLElement>("#pane-here .app-pane")!;
    const at = pane.parentElement!;
    document.body.append(pane); // (what the page must never do)
    at.append(pane);
  });
  // (its second load a moment after it is back: Firefox's)
  await expect.poll(async () => (await moved(page)).join("; ")).toMatch(/^chat [^;]*: [2-9] loads, [1-9] moves$/);
});

test("the page's frames stay where they are as a new tab, Settings and the Monitor open and close", async ({
  page,
}) => {
  await page.addInitScript(watchFrames);
  await open(page);
  await row(page, CLAUDE).click();
  await page.locator(".lay-tab-add").click(); // a new tab: the Launcher's page
  await expect(page.locator(".lay-empty > .app-pane[data-app=launcher]:not([hidden])")).toHaveCount(1);
  await tabs(page).nth(0).click();
  await openSettings(page); // Settings in its dialog, over the page
  await expect(settingsPane(page)).toBeVisible();
  await page.mouse.click(4, 300); // a press outside its box: closed
  await expect(settingsPane(page)).toBeHidden();
  await page.locator(".lay-tab-add").click(); // a new tab again: the Launcher's frame shown where it was kept
  await expect(page.locator(".lay-empty > .app-pane[data-app=launcher]:not([hidden])")).toHaveCount(1);
  await tabs(page).nth(0).click();
  const full = page.locator("#top-full .lb-full"); // the Monitor over the screen, and closed
  await full.click();
  await expect(page.locator("#slot-overlay .app-pane[data-app=monitor]")).toBeVisible();
  await full.click();
  await expect(page.locator("#slot-overlay .app-pane[data-app=monitor]")).toBeHidden();
  expect(await moved(page)).toEqual([]);
});
