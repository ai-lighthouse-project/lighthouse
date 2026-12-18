// A bar between panels DRAGGED ends however its drag ends (core/page/press-drag.ts), not only on its own release: a drag
// left going keeps the resize cursor over the whole work area and the panels' frames letting the pointer by -- nothing in
// them can be clicked -- until the page is loaded again (in the desktop app, its native pages hidden under their still
// pictures too). Ended by the window losing the keys, by the pointer's capture lost, and by a move with no button held
// (its release gone elsewhere: let go over a native page of the desktop app, frontend/desktop/e2e/drag.spec.ts); each
// time the sizes it reached kept, and the pointer's moves after it nothing to the panels.
// And A DRAG OF A PANEL'S OWN -- in its frame, a window of its own: an actor's pane picked up by its grip (Chat's
// ui.move), a row out of the Sidebar (its ui.drag) -- the same, its press followed by the panel kit (lighthouse.ui
// .followPress): ended by the desktop app's word that the button went up over a native page (agApp.onReleased, told to
// every panel), a move with no button held in its frame, its frame's window losing the keys -- given up each time,
// nothing moved or opened.
import type { Locator, Page } from "@playwright/test";
import { desktopApp, expect, oneProcess, paneChat, test } from "./test";
import { CLAUDE, CODEX, open } from "./home";
import { addNotepad } from "./task-home";
import { side } from "./sidebar";

oneProcess(); // (drags across frames: e2e/test.ts)

const box = async (l: Locator) => (await l.boundingBox())!;
const notes = (page: Page) => page.locator("#top-row > .app-pane[data-app=notepad]");

/** Claude's pane under a Notepad, its bar pressed and dragged 60 px up (the pane taller): the pane's height then, and
 * where the pointer is. The pointer's id kept on the page (`__pointer`), for the test to take its capture away. */
async function dragging(page: Page) {
  await open(page);
  const claude = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE });
  await claude.click();
  await addNotepad(page, claude);
  await expect(notes(page)).toHaveCount(1);
  const pane = page.locator("#pane-here"),
    bar = page.locator(".lay-bar.thick");
  await expect(bar).toHaveCount(1);
  await page.evaluate(() =>
    addEventListener(
      "pointerdown",
      (ev) => ((window as unknown as { __pointer: number }).__pointer = ev.pointerId),
      true,
    ),
  );
  const b = await box(bar),
    x = b.x + b.width / 2,
    y = b.y + b.height / 2;
  const before = (await box(pane)).height;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x, y - 60, { steps: 6 });
  await expect(page.locator(".work[data-resizing]")).toHaveCount(1);
  await expect(bar).toHaveClass(/\bon\b/);
  await expect.poll(async () => (await box(pane)).height).toBeGreaterThan(before + 40);
  return { pane, bar, x, y: y - 60, height: Math.round((await box(pane)).height) };
}

/** The drag over: no resize cursor, the frames taking the pointer again, the bar not marked -- and the pointer moved on
 * (its button still held, as Playwright has it) changes nothing; let go after, nothing either. */
async function ended(page: Page, d: Awaited<ReturnType<typeof dragging>>) {
  await expect(page.locator(".work[data-resizing]")).toHaveCount(0);
  await expect(d.bar).not.toHaveClass(/\bon\b/);
  expect(
    await notes(page)
      .locator("iframe")
      .evaluate((f) => getComputedStyle(f).pointerEvents),
  ).toBe("auto");
  expect(await page.locator(".work").evaluate((w) => getComputedStyle(w).cursor)).not.toMatch(/resize/);
  await page.mouse.move(d.x, d.y - 80, { steps: 4 });
  await page.mouse.up();
  expect(Math.round((await box(d.pane)).height)).toBe(d.height);
}

test("a bar's drag ends as the window loses the keys (another app in front, a native page of the desktop app)", async ({
  page,
}) => {
  const d = await dragging(page);
  await page.evaluate(() => {
    // (the keys in no frame of the page's: a frame that has them, blurred, keeps them in Firefox and WebKit -- the
    // page's own window focused takes them back)
    (document.activeElement as HTMLElement | null)?.blur?.();
    window.focus();
    window.dispatchEvent(new FocusEvent("blur"));
  });
  await ended(page, d);
});

test("a bar's drag ends as the pointer's capture is lost", async ({ page }) => {
  const d = await dragging(page);
  await d.bar.evaluate((el) => el.releasePointerCapture((window as unknown as { __pointer: number }).__pointer));
  // (told at once in Chromium; in Firefox and WebKit before the pointer's next event, which it then never moves)
  await page.mouse.move(d.x, d.y - 10);
  await ended(page, d);
});

test("a bar's drag ends at a move with no button held: its release went where the page never heard it", async ({
  page,
}) => {
  const d = await dragging(page);
  await page.evaluate(
    ([x, y]) =>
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
    [d.x, d.y - 20],
  );
  await ended(page, d);
});

test("a bar's drag kept going while the keys go into a frame of the page's", async ({ page }) => {
  const d = await dragging(page);
  await notes(page)
    .locator("iframe")
    .evaluate((f: HTMLIFrameElement) => {
      f.focus();
      window.dispatchEvent(new FocusEvent("blur"));
    });
  await page.mouse.move(d.x, d.y - 20, { steps: 3 });
  await expect(page.locator(".work[data-resizing]")).toHaveCount(1);
  await expect.poll(async () => Math.round((await box(d.pane)).height)).toBe(d.height + 20);
  await page.mouse.up();
  await expect(page.locator(".work[data-resizing]")).toHaveCount(0);
});

/** Claude's pane under a Notepad, picked up by its grip (the head put in its Chat bar: Chat's frame's own drag of it,
 * ui.move) and dragged over the Notepad: the page's cover over the work area while it goes. The press's pointer kept in
 * Chat's frame (`__pointer`). */
async function paneDragging(page: Page) {
  await open(page);
  const claude = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE });
  await claude.click();
  await addNotepad(page, claude);
  await expect(notes(page)).toHaveCount(1);
  const here = page.locator("#pane-here"),
    grip = paneChat(here).locator(".fl-grip");
  await grip.evaluate(() =>
    addEventListener(
      "pointerdown",
      (ev) => ((window as unknown as { __pointer: number }).__pointer = ev.pointerId),
      true,
    ),
  );
  const g = await box(grip),
    n = await box(notes(page));
  const at = { x: n.x + n.width * 0.1, y: n.y + n.height / 2 };
  const was = await box(here);
  await page.mouse.move(g.x + g.width / 2, g.y + g.height / 2);
  await page.mouse.down();
  await page.mouse.move(g.x + g.width / 2 + 10, g.y + g.height / 2 + 10, { steps: 3 });
  await page.mouse.move(at.x, at.y, { steps: 8 });
  await expect(page.locator(".lay-cover")).toHaveCount(1);
  return { here, grip, at, was };
}

/** The pane's drag over, given up: the page's cover gone, the pane where it was -- and the pointer moved on and let go
 * (its button still held, as Playwright has it), nothing more. */
async function paneDragOver(page: Page, d: Awaited<ReturnType<typeof paneDragging>>) {
  await expect(page.locator(".lay-cover")).toHaveCount(0);
  await page.mouse.move(d.at.x + 30, d.at.y, { steps: 3 });
  await page.mouse.up();
  await expect(page.locator(".lay-cover")).toHaveCount(0);
  expect(await box(d.here)).toEqual(d.was);
}

test("a pane's drag by its grip ends at the desktop app's word that the button went up over a native page", async ({
  page,
}) => {
  const desktop = await desktopApp(page);
  const d = await paneDragging(page);
  await desktop.released();
  await paneDragOver(page, d);
});

test("a pane's drag by its grip ends at a move with no button held in its frame: its release went elsewhere", async ({
  page,
}) => {
  const d = await paneDragging(page);
  await d.grip.evaluate(() =>
    window.dispatchEvent(
      new PointerEvent("pointermove", {
        pointerId: (window as unknown as { __pointer: number }).__pointer,
        pointerType: "mouse",
        isPrimary: true,
        buttons: 0,
        clientX: 5,
        clientY: 5,
        bubbles: true,
      }),
    ),
  );
  await paneDragOver(page, d);
});

test("a pane's drag by its grip ends as its frame's window loses the keys", async ({ page }) => {
  const d = await paneDragging(page);
  await d.grip.evaluate(() => {
    (document.activeElement as HTMLElement | null)?.blur?.(); // (the keys in no frame of its own)
    window.dispatchEvent(new FocusEvent("blur"));
  });
  await paneDragOver(page, d);
});

test("a row dragged out of the Sidebar ends at the desktop app's word that the button went up over a native page", async ({
  page,
}) => {
  const desktop = await desktopApp(page);
  await open(page);
  const rowOf = (text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
  await rowOf(CLAUDE).click();
  const here = page.locator("#pane-here"),
    h = await box(here),
    from = await box(rowOf(CODEX));
  await page.mouse.move(from.x + 24, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(from.x + 34, from.y + from.height / 2 + 10, { steps: 3 });
  await page.mouse.move(h.x + h.width / 2, h.y + h.height * 0.1, { steps: 8 });
  await expect(page.locator(".drag-label")).toContainText(CODEX); // its label, the page's, under the pointer
  await expect(page.locator(".lay-cover")).toHaveCount(1); // the work area offering its place
  await desktop.released();
  await expect(page.locator(".drag-label")).toHaveCount(0);
  await expect(page.locator(".lay-cover")).toHaveCount(0);
  await page.mouse.move(h.x + h.width / 2, h.y + h.height * 0.2, { steps: 3 });
  await page.mouse.up(); // (let go after: nothing opened)
  await expect(page.locator("#panes > .pane")).toHaveCount(1);
});
