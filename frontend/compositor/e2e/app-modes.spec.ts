// An app's panel MINIMIZED, and its POPUPS (protocol 1.3; features/layout/mins.ts, features/apps/host.ts, popups.ts):
// minimized by the rules an actor's pane is -- its button, the bar above or below it dragged past its least, panels
// side by side together -- to its own small form as tall as it asks (Notepad's: `[panel] compact`), clamped, or to the
// page's one-line bar (Scribe's: its mark, its name), its frame kept as it is, so whole again at once; and a popup of
// Notepad's (`[panel] popups`) -- its own page in a second frame over the page, placed below or above its anchor where
// there is room, closed by Esc, a press away or the pointer off it, talking to its panel over their own port; in the
// desktop app (played: desktopApp), shown only once the native page under it is out of sight.
import type { FrameLocator, Locator, Page } from "@playwright/test";
import { appFrame, chat, desktopApp, expect, oneProcess, openApp, test } from "./test";
import { CLAUDE, GATHERER, openActor } from "./home";
import { appPane, appPanel, project } from "./app-home";
import { side } from "./sidebar";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
const box = async (l: Locator) => (await l.boundingBox())!;
const here = (page: Page) => page.locator("#pane-here");
type Notes = { notes: { ui: Record<string, (...a: unknown[]) => Promise<unknown>> } };
type Lighthouse = { events: { read(types: string[]): Promise<unknown> } };

/** Apps `apps` opened in Claude's task (attached to it), above its pane, and Claude's task shown: their ids. */
async function withApps(page: Page, ...apps: string[]): Promise<string[]> {
  const { repo } = project();
  const ids: string[] = [];
  for (const app of apps) {
    const r = await openApp(page, {
      data: { app, gatherer: GATHERER, folder: repo, channel: CLAUDE_CHANNEL },
    });
    expect(r.ok()).toBe(true);
    ids.push(((await r.json()) as { id: string }).id);
  }
  await openActor(page, CLAUDE);
  await page.mouse.move(0, 0);
  for (const app of apps) await expect(appPanel(page, app).locator("body[data-ready='1']")).toHaveCount(1);
  return ids;
}
/** A call of Notepad's panel's kit, in its frame (`window.notes`: its lighthouse object). */
const notepad = (page: Page, call: string, ...args: unknown[]) =>
  appFrame(page, "notepad")!.evaluate(
    ([call, args]) => (window as unknown as Notes).notes.ui[call as string](...(args as unknown[])),
    [call, args] as const,
  );
async function addNotes(panel: FrameLocator, ...notes: string[]) {
  for (const n of notes) {
    // what the host has still to write first written -- the panel's opening's records, the note before and what the
    // panel told the agents of it -- each run of them an `ag home insert` of its own, a second or more on a busy
    // machine: a note is drawn once its own write is done, which waits behind them. The panel's events.read waits for
    // every write queued before it (the host's flush).
    await panel
      .locator("body")
      .evaluate(() => (window as unknown as { notes: Lighthouse }).notes.events.read(["notepad.added"]));
    await panel.locator("#text").fill(n);
    await panel.locator("#add button").click();
    await expect(panel.locator("#notes li", { hasText: n })).toHaveCount(1);
  }
}
/** Notepad minimized, as tall as its small form asked (placed again once it said so: what is in it moved meanwhile). */
async function settledSmall(page: Page) {
  const panel = appPanel(page, "notepad");
  await expect(panel.locator("#mode")).toHaveText("compact");
  await expect(panel.locator("#compact[data-given]")).toHaveCount(1);
  const given = Number(await panel.locator("#compact").getAttribute("data-given"));
  await expect.poll(async () => Math.round((await box(appPane(page, "notepad").locator("iframe"))).height)).toBe(given);
}
/** The popup open (not the frame kept ready), and its page. */
const popupBox = (page: Page) => page.locator(".app-popup:not(.waiting)");
const popupPage = (page: Page) => popupBox(page).frameLocator("iframe");
/** Where the page placed it (its box at rest: not as it grows in). */
const placed = (l: Locator) =>
  l.evaluate((n) => {
    const s = (n as HTMLElement).style;
    return { x: parseFloat(s.left), y: parseFloat(s.top), width: parseFloat(s.width), height: parseFloat(s.height) };
  });

test("an app's panel above a pane: minimized by its button to its own small form, as tall as it asks (clamped); whole again at once, as it was", async ({
  page,
}) => {
  await withApps(page, "notepad");
  const pane = appPane(page, "notepad"),
    panel = appPanel(page, "notepad");
  await addNotes(panel, "buy milk", "call the bank");
  await panel.locator("#text").fill("a draft, never added");
  await appFrame(page, "notepad")!.evaluate(() => ((window as unknown as { kept: number }).kept = 7));
  const whole = await box(here(page));
  const min = pane.locator("button.app-min");
  await expect(min).toBeVisible(); // something below it whole to take the room: offered
  await expect(min).toHaveAttribute("aria-label", "Collapse Notepad");
  await min.click();
  await expect(pane).toHaveClass(/\bmini\b/);
  await expect(pane).toHaveClass(/\bcompact\b/);
  await expect(panel.locator("#mode")).toHaveText("compact"); // (told: ui.mode)
  await expect(panel.locator("#compact-latest")).toContainText("call the bank");
  await expect(panel.locator("#compact-count")).toHaveText("2 notes");
  // as tall as its small form says it is: the height it asked, given
  await settledSmall(page);
  const given = Number(await panel.locator("#compact").getAttribute("data-given"));
  expect(given).toBeGreaterThan(30);
  await expect.poll(async () => (await box(here(page))).height).toBeGreaterThan(whole.height + 100); // the pane took the room
  // its ask clamped: the most, the least
  expect(await notepad(page, "compactHeight", 1000)).toBe(240);
  await expect.poll(async () => Math.round((await box(pane.locator("iframe"))).height)).toBe(240);
  expect(await notepad(page, "compactHeight", 4)).toBe(28);
  await expect.poll(async () => Math.round((await box(pane.locator("iframe"))).height)).toBe(28);
  expect(await notepad(page, "compactHeight", given)).toBe(given);
  // its own ask (the small form pressed): whole again, the same frame, as it was
  await panel.locator("#compact-latest").click();
  await expect(pane).not.toHaveClass(/\bmini\b/);
  await expect(panel.locator("#mode")).toHaveText("whole");
  await expect(panel.locator("#text")).toHaveValue("a draft, never added");
  expect(await appFrame(page, "notepad")!.evaluate(() => (window as unknown as { kept: number }).kept)).toBe(7);
  await expect.poll(async () => Math.round((await box(here(page))).height)).toBe(Math.round(whole.height));
  // kept in its task's arrangement: minimized again by its own ask, still so after a reload
  expect(await notepad(page, "setMode", "compact")).toBe("compact");
  await expect(pane).toHaveClass(/\bmini\b/);
  await page.reload();
  await expect(appPane(page, "notepad")).toHaveClass(/\bmini\b/);
  await expect(appPanel(page, "notepad").locator("#mode")).toHaveText("compact");
});

test("an app's panel dragged past its least is minimized; dragged back, whole -- never with nothing whole left below", async ({
  page,
}) => {
  await withApps(page, "notepad");
  const pane = appPane(page, "notepad"),
    bar = page.locator(".lay-bar.thick");
  await expect(bar).toHaveCount(1);
  const top = (await box(pane)).y,
    b = await box(bar),
    x = b.x + b.width / 2;
  await page.mouse.move(x, b.y + b.height / 2);
  await page.mouse.down();
  await page.mouse.move(x, top + 120, { steps: 4 }); // past its least (135), not past the fold: held at its least
  await expect.poll(async () => Math.round((await box(pane)).height)).toBeGreaterThanOrEqual(134);
  await expect(pane).not.toHaveClass(/\bmini\b/);
  await page.mouse.move(x, top + 40, { steps: 4 }); // past the fold: minimized, the pane taking the room
  await page.mouse.up();
  await expect(pane).toHaveClass(/\bmini\b/);
  await expect(bar).toHaveAttribute("title", "Drag to expand");
  await expect(chat(page).locator("button[aria-label='Collapse chat']:visible")).toHaveCount(0); // nothing whole left above
  const b2 = await box(bar);
  await page.mouse.move(x, b2.y + b2.height / 2);
  await page.mouse.down();
  await page.mouse.move(x, top + 300, { steps: 5 }); // back down: whole, as tall as the pointer says
  await page.mouse.up();
  await expect(pane).not.toHaveClass(/\bmini\b/);
  await expect.poll(async () => (await box(pane)).height).toBeGreaterThan(250);
});

test("two apps side by side above a pane: minimized together by either's button -- the one with no small form as the page's bar, its frame kept -- whole together", async ({
  page,
}) => {
  await withApps(page, "notepad", "scribe");
  const notes = appPane(page, "notepad"),
    scribe = appPane(page, "scribe");
  await appFrame(page, "scribe")!.evaluate(() => ((window as unknown as { kept: number }).kept = 9));
  await scribe.locator("button.app-min").click();
  await expect(scribe).toHaveClass(/\bmini\b/);
  await expect(notes).toHaveClass(/\bmini\b/); // beside it: together, no blank above either
  await expect(notes).toHaveClass(/\bcompact\b/);
  await expect(scribe).not.toHaveClass(/\bcompact\b/);
  // Scribe's: the page's bar -- its mark, its name -- its frame not drawn, kept
  const say = scribe.locator(".app-mini .app-mini-say");
  await expect(say.locator("img.app-mini-mark")).toHaveAttribute("src", "/apps/mark/scribe.svg");
  await expect(say.locator(".app-mini-name")).toHaveText(/^Scribe/);
  await expect(scribe.locator("iframe")).toBeHidden();
  expect(Math.round((await box(scribe)).height)).toBe(48); // (as tall as an actor's pane minimized)
  await expect(appPanel(page, "scribe").locator("body")).toHaveCount(1); // (still loaded)
  await say.click(); // whole again, both
  await expect(scribe).not.toHaveClass(/\bmini\b/);
  await expect(notes).not.toHaveClass(/\bmini\b/);
  await expect(scribe.locator("iframe")).toBeVisible();
  expect(await appFrame(page, "scribe")!.evaluate(() => (window as unknown as { kept: number }).kept)).toBe(9);
  await notes.locator("button.app-min").click(); // Notepad's own button: both again
  await expect(scribe).toHaveClass(/\bmini\b/);
  await notes.locator(".app-mini-back").click();
  await expect(scribe).not.toHaveClass(/\bmini\b/);
});

test("a popup opens below its anchor, or above where below has no room; talks to its panel over their port", async ({
  page,
}) => {
  await withApps(page, "notepad");
  const pane = appPane(page, "notepad"),
    panel = appPanel(page, "notepad");
  await expect(page.locator(".app-popup.waiting[data-app=notepad]")).toHaveCount(1); // its page kept ready
  await addNotes(panel, "buy milk", "call the bank");
  await panel.locator("#peek").click();
  const pop = popupBox(page);
  await expect(pop).toBeVisible();
  await expect(pop).toHaveClass(/\bfloats\b/);
  await expect(panel.locator("#popup-said")).toHaveText(/^below 320x\d+$/); // (placed as tall as its page)
  await expect(page.locator(".app-popup.waiting[data-app=notepad]")).toHaveCount(1); // the next one, ready
  const peek = await box(panel.locator("#peek"));
  const at = await placed(pop);
  expect(at.y).toBeGreaterThan(peek.y + peek.height); // below it
  expect(at.width).toBe(320); // the most it asked
  await expect(pop).toHaveAttribute("data-side", "below");
  await expect(panel.locator("#popup-said")).toHaveText(/^below 320x\d+$/);
  // its notes, told it by the panel; one picked there, picked in the panel
  await expect(popupPage(page).locator("body[data-popup=notes]")).toHaveCount(1);
  await expect(popupPage(page).locator("#popup-notes li")).toHaveText(["buy milk", "call the bank"]);
  await popupPage(page).locator("#popup-notes li", { hasText: "call the bank" }).click();
  await expect(panel.locator("#notes li.picked")).toHaveText(/^call the bank/);
  await expect(popupPage(page).locator("#popup-notes li.picked")).toHaveText("call the bank"); // (told back)
  await appFrame(page, "notepad")!.evaluate(() =>
    (window as unknown as { notes: { events: { insert: (e: object[]) => Promise<unknown> } } }).notes.events.insert([
      { type: "notepad.added", payload: { text: "water the plants" }, properties: { by: "user" } },
    ]),
  ); // a note added meanwhile (no press in the panel: that would be a press away): told it too
  await expect(popupPage(page).locator("#popup-notes li")).toHaveCount(3);
  // as tall as its page: grown with it
  await expect.poll(async () => (await placed(pop)).height).toBeGreaterThan(at.height);
  // anchored at its panel's bottom, the panel as tall as the page: no room below -- above it
  await chat(page).locator("button[aria-label='Collapse chat']:visible").first().click();
  await expect(chat(page).locator("#main > .chat.mini")).toHaveCount(1);
  await expect(pop).toHaveCount(0); // (a press away)
  await expect.poll(async () => (await box(pane.locator("iframe"))).height).toBeGreaterThan(600);
  const frameH = Math.round((await box(pane.locator("iframe"))).height);
  await appFrame(page, "notepad")!.evaluate(
    (y) =>
      (window as unknown as { openNotes: (o: object) => Promise<unknown> }).openNotes({
        anchor: { x: 20, y, w: 80, h: 24 },
        height: [120, 400],
      }),
    frameH - 40,
  );
  await expect(pop).toBeVisible();
  await expect(panel.locator("#popup-said")).toHaveText(/^above \d+x\d+$/);
  await expect(pop).toHaveAttribute("data-side", "above");
  const anchorTop = (await box(pane.locator("iframe"))).y + frameH - 40;
  const above = await placed(pop);
  expect(above.y + above.height).toBeLessThanOrEqual(anchorTop);
  expect(above.height).toBeGreaterThanOrEqual(120); // (its least)
});

test("a popup closes on Esc, on a press away from it and its anchor, and -- a hover one -- once the pointer is off both", async ({
  page,
}) => {
  await withApps(page, "notepad");
  const pane = appPane(page, "notepad"),
    panel = appPanel(page, "notepad"),
    pop = popupBox(page);
  await addNotes(panel, "buy milk");
  // Esc, in the popup's own page
  await panel.locator("#peek").click();
  await expect(pop).toBeVisible();
  await popupPage(page).locator("#popup-notes li").first().click();
  await popupPage(page).locator("body").press("Escape");
  await expect(pop).toHaveCount(0);
  await expect(panel.locator("#popup-said")).toHaveText("closed: esc");
  // Esc on the page
  await panel.locator("#peek").click();
  await expect(pop).toBeVisible();
  await side(page)
    .locator("#agents")
    .click({ position: { x: 5, y: 5 } }); // a press away, on the page
  await expect(pop).toHaveCount(0);
  await expect(panel.locator("#popup-said")).toHaveText("closed: away");
  // a press in its panel away from its anchor; one on its anchor leaves it open
  await panel.locator("#peek").click();
  await expect(pop).toBeVisible();
  const on = await panel.locator("#peek").evaluate((n) => {
    const r = n.getBoundingClientRect();
    return { clientX: r.left + 3, clientY: r.top + 3 };
  });
  await panel.locator("#peek").dispatchEvent("pointerdown", on); // (on its anchor: kept)
  await page.waitForTimeout(100);
  await expect(pop).toBeVisible();
  await panel.locator("#notes").click({ position: { x: 5, y: 5 } });
  await expect(pop).toHaveCount(0);
  await expect(panel.locator("#popup-said")).toHaveText("closed: away");
  await panel.locator("#peek").click();
  await expect(pop).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(pop).toHaveCount(0);
  await expect(panel.locator("#popup-said")).toHaveText("closed: esc");
  // a hover one: its small form's count hovered, kept while the pointer is on it or on the popup, closed once off both
  await pane.locator("button.app-min").click();
  await expect(panel.locator("#mode")).toHaveText("compact");
  await page.mouse.move(0, 0);
  await settledSmall(page);
  await panel.locator("#compact-count").hover();
  await expect(pop).toBeVisible();
  await expect(panel.locator("#popup-said")).toHaveText(/^below \d+x\d+$/); // (placed as tall as its page)
  const p = await placed(pop);
  await page.mouse.move(p.x + p.width / 2, p.y + p.height / 2, { steps: 6 }); // onto the popup
  await page.waitForTimeout(500);
  await expect(pop).toBeVisible();
  await page.mouse.move(p.x + p.width / 2, p.y + p.height + 200, { steps: 4 }); // off both
  await expect(pop).toHaveCount(0);
  await expect(panel.locator("#popup-said")).toHaveText("closed: hover");
  // minimized while one is open: gone
});

test("a popup over a native page, in the desktop app: floats over it, shown once that page is out of sight", async ({
  page,
}) => {
  const desktop = await desktopApp(page);
  const [, scribe] = await withApps(page, "notepad", "scribe");
  const target = `sheet-${scribe}`;
  await expect.poll(async () => (await desktop.stages()).find((s) => s.target === target)?.covered).toBe(false);
  // when it is shown, the page under it is told covered
  await page.evaluate(() => {
    const w = window as unknown as {
      shownCovered: unknown[];
      __lighthouseDesktop: { placed: { target: string; covered: boolean }[][] };
    };
    w.shownCovered = [];
    new MutationObserver(() => {
      const pop = document.querySelector(".app-popup:not(.waiting)");
      if (pop && !pop.classList.contains("placing") && !w.shownCovered.length)
        w.shownCovered.push(
          (w.__lighthouseDesktop.placed.at(-1) || []).find((s) => s.target.startsWith("sheet-"))?.covered,
        );
    }).observe(document.body, { subtree: true, attributes: true, attributeFilter: ["class"] });
  });
  const sheet = await box(appPanel(page, "scribe").locator("#sheet"));
  const notesAt = await box(appPane(page, "notepad").locator("iframe"));
  // over the middle of Scribe's sheet: anchored there, in Notepad's panel's coordinates
  await appFrame(page, "notepad")!.evaluate(
    ([x, y]) =>
      (window as unknown as { openNotes: (o: object) => Promise<unknown> }).openNotes({
        anchor: { x, y, w: 40, h: 20 },
      }),
    [Math.round(sheet.x + 10 - notesAt.x), Math.round(sheet.y + sheet.height / 3 - notesAt.y)],
  );
  const pop = popupBox(page);
  await expect(pop).toHaveClass(/\bfloats\b/);
  await expect.poll(async () => (await desktop.stages()).find((s) => s.target === target)?.covered).toBe(true);
  const url = await page.evaluate(() => {
    const c = document.createElement("canvas");
    [c.width, c.height] = [4, 4];
    return c.toDataURL("image/png");
  });
  await desktop.still(target, url);
  await expect.poll(() => desktop.drawn()).toEqual([target]);
  await expect(pop).toBeVisible();
  await expect(pop).not.toHaveClass(/\bplacing\b/);
  expect(await page.evaluate(() => (window as unknown as { shownCovered: unknown[] }).shownCovered)).toEqual([true]);
  await page.keyboard.press("Escape");
  await expect(pop).toHaveCount(0);
  await expect.poll(async () => (await desktop.stages()).find((s) => s.target === target)?.covered).toBe(false);
});
