// NO FRAME'S ELEMENT EVER MOVED (DESIGN.md, step 12: the frame host -- core/ui/FrameHost.tsx): each panel's frame, and the
// element it is drawn in, made once in its place and kept there while its panel lives -- never taken out of the page
// and put back, never put in another parent, never made again in a panel that lives on -- whatever the reader does on
// the screen: screen tabs and a task's tabs switched, a pane opened beside and closed, a bar dragged, a panel moved by
// its menu, a chat minimized and shown whole, a new tab, Settings, the Monitor over the screen. A MutationObserver sees
// every element taken out and put in; a browser loads a frame moved anew, its page's state lost, so none may be.
// (frames-kept.spec.ts counts the frames' loads through the same ways.)
import type { Page } from "@playwright/test";
import { chat, expect, oneProcess, panelMenu, paneChat, test } from "./test";
import { CLAUDE, CODEX, open } from "./home";
import { addNotepad } from "./task-home";
import { side } from "./sidebar";
import { openSettings, settingsPane } from "./settings-app";

oneProcess(); // (a bar dragged across frames: e2e/test.ts)

/** What the page did to its frames and their panels' elements: each frame (and each panel's element, `[data-app]`)
 * the page made, by what it is -- taken out and put back (`moves`), its parent at each add (`parents`), and, for a
 * panel's element, the frames seen in it. Installed before the page's own script, in the page alone. */
function watchElements() {
  if (window !== window.top) return;
  type Seen = {
    name: string;
    kind: "frame" | "panel";
    moves: number;
    out: boolean;
    parents: Element[];
    frames: Element[];
  };
  const seen = new Map<Element, Seen>();
  const nameOf = (e: Element): string => {
    const panel = e.closest("[data-app]");
    return `${panel?.getAttribute("data-app") || "?"} ${panel?.getAttribute("aria-label") || ""}`.trim();
  };
  const of = (e: Element, kind: Seen["kind"]): Seen => {
    let s = seen.get(e);
    if (!s) {
      s = { name: "", kind, moves: 0, out: false, parents: [], frames: [] };
      seen.set(e, s);
    }
    s.name = nameOf(e);
    return s;
  };
  // the frames and the panels' elements in what was added or taken out: itself, and what is in it
  const watched = (n: Node): [Element, Seen["kind"]][] => {
    if (n.nodeType !== 1) return [];
    const e = n as Element,
      out: [Element, Seen["kind"]][] = [];
    if (e.localName === "iframe") out.push([e, "frame"]);
    else if (e.hasAttribute("data-app") && e.querySelector("iframe")) out.push([e, "panel"]);
    for (const f of e.querySelectorAll("iframe")) out.push([f, "frame"]);
    for (const p of e.querySelectorAll("[data-app]")) if (p.querySelector("iframe")) out.push([p, "panel"]);
    return out;
  };
  // `e` put in the page, in `parent` (the element the record says it went into; what is inside what was put in, its own)
  const added = (e: Element, kind: Seen["kind"], parent: Node | null) => {
    const s = of(e, kind);
    if (s.out) s.moves++;
    s.out = false;
    if (parent && parent.nodeType === 1) s.parents.push(parent as Element);
    if (kind === "panel")
      for (const f of e.querySelectorAll(":scope > iframe")) if (!s.frames.includes(f)) s.frames.push(f);
  };
  new MutationObserver((records) => {
    for (const r of records) {
      for (const n of r.removedNodes) for (const [e, kind] of watched(n)) of(e, kind).out = true;
      for (const n of r.addedNodes)
        for (const [e, kind] of watched(n)) added(e, kind, e === n ? r.target : e.parentNode);
      // a frame put into a panel's element that was there before: what it shows made again in it
      const t = r.target as Element;
      if (t.nodeType === 1 && t.hasAttribute("data-app") && seen.has(t))
        for (const n of r.addedNodes)
          if (n.nodeType === 1 && (n as Element).localName === "iframe") added(t, "panel", t.parentNode);
    }
  }).observe(document, { childList: true, subtree: true });
  (window as unknown as { elementsSeen: () => string[] }).elementsSeen = () => {
    const wrong: string[] = [];
    for (const [e, s] of seen) {
      const parents = new Set(s.parents);
      if (s.moves) wrong.push(`${s.kind} ${s.name}: taken out and put back ${s.moves} times`);
      if (parents.size > 1) wrong.push(`${s.kind} ${s.name}: put in ${parents.size} parents`);
      if (s.kind === "panel" && e.isConnected && s.frames.length > 1)
        wrong.push(`${s.kind} ${s.name}: ${s.frames.length} frames made in it`);
    }
    return wrong;
  };
}

/** What the page did wrong to its frames' elements (none: each kept where it was made). */
const wrongs = (page: Page) =>
  page.evaluate(() => (window as unknown as { elementsSeen: () => string[] }).elementsSeen());

const BESIDE = process.platform === "darwin" ? "Meta" : "Control";
const row = (page: Page, text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");
const shownPanes = (page: Page) => page.locator("#panes > .pane:not(.lay-held)");
const besidePane = (page: Page) => page.locator("#panes > .pane:not(#pane-here):not(.lay-held)").first();

test("no frame's element is moved as a pane is opened beside, held for its tab, shown again and minimized", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1500, height: 800 });
  await page.addInitScript(watchElements);
  await open(page);
  await row(page, CODEX).click(); // tab 1: Codex
  for (let i = 0; i < 2; i++) {
    await row(page, CLAUDE).click({ modifiers: [BESIDE] }); // Claude beside it
    await expect(shownPanes(page)).toHaveCount(2);
    await expect(paneChat(besidePane(page)).locator("#main")).toBeVisible();
    await expect(paneChat(besidePane(page)).locator("#pane-who")).toContainText(CLAUDE);
    await row(page, CODEX).click(); // (Codex's pane in focus as the tab is left: the tab's first shown again)
    await expect(page.locator("#pane-here")).toHaveClass(/\bfocused\b/);
    await page.locator(".lay-tab-add").click(); // a new tab: the pane beside held, the page's own laid away
    await expect(shownPanes(page)).toHaveCount(1);
    await tabs(page).nth(0).click(); // both shown again
    await expect(shownPanes(page)).toHaveCount(2);
    await expect(tabs(page)).toHaveCount(1);
    await paneChat(besidePane(page)).getByRole("button", { name: "Minimize pane", exact: true }).click();
    await expect(shownPanes(page)).toHaveCount(1);
    await expect(row(page, CLAUDE)).toBeVisible(); // the same actor can be opened again on the next pass
  }
  expect(await wrongs(page)).toEqual([]);
});

test("no frame's element is moved, put in another parent or made again while its panel lives", async ({ page }) => {
  await page.setViewportSize({ width: 1500, height: 800 });
  await page.addInitScript(watchElements);
  await open(page);
  // tab 1: Claude, a Notepad above its pane; tab 2: Codex; the tabs switched
  await row(page, CLAUDE).click();
  await addNotepad(page, row(page, CLAUDE));
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  await expect(notes).toHaveCount(1);
  await row(page, CODEX).click();
  await expect(tabs(page)).toHaveCount(2);
  for (let i = 0; i < 2; i++) {
    await tabs(page).nth(0).click();
    await expect(notes).toHaveCount(1);
    await tabs(page).nth(1).click();
    await expect(notes).toHaveCount(0);
  }
  await tabs(page).nth(0).click();
  await expect(notes).toHaveCount(1);
  // Claude's chat minimized under the Notepad, and shown whole again
  await chat(page).locator("button[aria-label='Collapse chat']:visible").first().click();
  await expect(chat(page).locator("#main > .chat.mini")).toHaveCount(1);
  await chat(page).locator("#main > .chat.mini .mini-hist .mh-row").first().click();
  await expect(chat(page).locator("#main > .chat.mini")).toHaveCount(0);
  // the bar between the Notepad and Claude's pane dragged down
  const n = (await notes.boundingBox())!;
  const h = (await page.locator("#pane-here").boundingBox())!;
  const y = (n.y + n.height + h.y) / 2;
  await page.mouse.move(h.x + h.width / 2, y);
  await page.mouse.down();
  await page.mouse.move(h.x + h.width / 2, y + 40, { steps: 6 });
  await page.mouse.up();
  // the Notepad moved by its menu: to the right of the pane, back on top, to a new tab of its task and back
  for (const where of ["To the right", "To the top"]) {
    const menu = await panelMenu(page, notes);
    await menu.getByRole("menuitem", { name: where }).click();
    await expect(menu).toHaveCount(0);
  }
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
  // a new tab, Settings, a new tab again, the Monitor over the screen
  await page.locator(".lay-tab-add").click();
  await expect(page.locator(".lay-empty > .app-pane[data-app=launcher]:not([hidden])")).toHaveCount(1);
  await tabs(page).nth(0).click();
  await openSettings(page);
  await expect(settingsPane(page)).toBeVisible();
  await page.keyboard.press("Escape"); // its dialog closed
  await expect(settingsPane(page)).toBeHidden();
  await page.locator(".lay-tab-add").click();
  await expect(page.locator(".lay-empty > .app-pane[data-app=launcher]:not([hidden])")).toHaveCount(1);
  await tabs(page).nth(0).click();
  const full = page.locator("#top-full .lb-full");
  await full.click();
  await expect(page.locator("#slot-overlay .app-pane[data-app=monitor]")).toBeVisible();
  await full.click();
  await expect(page.locator("#slot-overlay .app-pane[data-app=monitor]")).toBeHidden();
  expect(await wrongs(page)).toEqual([]);
});

test("what watches the frames' elements sees one moved, and one made again in a panel that lives on", async ({
  page,
}) => {
  await page.addInitScript(watchElements);
  await open(page);
  await row(page, CLAUDE).click();
  await expect(chat(page).locator("body")).toBeVisible();
  await page.evaluate(() => {
    const pane = document.querySelector<HTMLElement>("#pane-here .app-pane")!;
    const at = pane.parentElement!;
    document.body.append(pane); // (what the page must never do)
    at.append(pane);
  });
  // (put in the page's body, then back: taken out twice, in two parents -- the frame in its panel's element still)
  await expect
    .poll(async () => (await wrongs(page)).sort())
    .toEqual([
      expect.stringMatching(/^frame chat\b.*: taken out and put back 2 times$/),
      expect.stringMatching(/^panel chat\b.*: put in 2 parents$/),
      expect.stringMatching(/^panel chat\b.*: taken out and put back 2 times$/),
    ]);
  // a frame made again in a panel's element that lives on: seen too
  await page.evaluate(() => {
    const pane = document.querySelector<HTMLElement>("#pane-here .app-pane")!;
    const frame = pane.querySelector("iframe")!;
    const again = frame.cloneNode() as HTMLIFrameElement;
    frame.remove();
    pane.prepend(again);
  });
  await expect
    .poll(async () => (await wrongs(page)).filter((w) => w.includes("frames made")))
    .toEqual([expect.stringMatching(/^panel chat\b.*: 2 frames made in it$/)]);
});
