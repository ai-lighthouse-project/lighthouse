// SOMETHING IN A WINDOW OF ITS OWN (DESIGN.md, step 29: features/layout/windows.ts). In the desktop app -- played here:
// e2e/desktop-windows.ts -- an actor's pane, an app's panel or a screen tab (29.2) is taken into a window of its own, from
// its menu or dragged out of the window, and closed where it was. Since 29.3 that window is a whole Lighthouse: its page has
// its list, top bar and tabs, starts with one tab holding what was taken out, keeps its layout in its own storage --
// never the main window's -- and closes once its last tab is closed; it goes where what was taken out was let go, with
// as much window around it as the one it came from has. As each is dragged, the desktop app is told what to picture and
// where it is held, and told once the drag is over, however it ends. In a browser, none of it is offered.
import type { Locator, Page } from "@playwright/test";
import { chat, expect, homeAs, oneProcess, panelMenu, paneChat, test } from "./test";
import { CLAUDE, CODEX, GATHERER, open } from "./home";
import { addNotepad } from "./task-home";
import { side } from "./sidebar";
import { menuItem } from "./sidebar-starts-kit";
import { newTabBox } from "./launcher";
import { listCalls } from "./list-calls";
import { desktopWindows, windowPage } from "./desktop-windows";

oneProcess(); // (a drag out of a frame: e2e/test.ts)

const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");
const notesShown = (page: Page) => page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
const actorRow = (page: Page) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE });
const windowMenuItem = (page: Page) =>
  page.locator(".row-menu[role=menu]").getByRole("menuitem", { name: "Open in new window" });
/** How much of the page is around its work area, on each side (its list, its bars). */
async function aroundOf(page: Page) {
  const work = (await page.locator(".work").boundingBox())!,
    v = page.viewportSize()!;
  const px = (n: number) => Math.max(0, Math.round(n));
  return { l: px(work.x), t: px(work.y), r: px(v.width - work.x - work.width), b: px(v.height - work.y - work.height) };
}
const near = (a: number, b: number, by = 8) => expect(Math.abs(a - b)).toBeLessThanOrEqual(by);
/** A whole Lighthouse's parts, shown: its top bar, its list, its tabs. */
async function whole(page: Page) {
  for (const part of [".topbar", ".side"]) await expect(page.locator(part)).toBeVisible();
  await expect(page.locator(".lay-tabs").first()).toBeVisible();
}
const closedCount = (own: Page) => own.evaluate(() => (window as unknown as { __closed: number }).__closed);
const ownChat = (own: Page): Locator => paneChat(own.locator("#pane-here")).locator("#panes .fl-grid");

test("a Dock shortcut opens a fresh app in a new window", async ({ page, request }) => {
  const app = await desktopWindows(page);
  const started = await request.post("/api/apps/open", { data: { app: "scribe", gatherer: GATHERER } });
  expect(started.ok()).toBe(true);
  const { id } = (await started.json()) as { id: string };
  await open(page);

  const scribe = side(page).getByRole("button", { name: "Open Scribe", exact: true });
  const shown = page.locator('.app-pane[data-app="scribe"]:visible iframe');
  await scribe.click();
  await expect(shown).toHaveAttribute("src", new RegExp("instance=" + id));
  await scribe.click({ button: "right" });
  await menuItem(page, "New Window").click();

  await expect.poll(async () => (await app.asked()).length).toBe(1);
  const [{ spec }] = await app.asked();
  expect(spec).toMatchObject({ kind: "item", group: GATHERER, app: "scribe" });
  expect(spec.item).not.toBe("app:" + id);
  const { page: own } = await windowPage(page, spec);
  await expect(own.locator('.app-pane[data-app="scribe"]:visible iframe')).toHaveAttribute(
    "src",
    new RegExp("instance=" + spec.item.slice("app:".length)),
  );
  await expect(shown).toHaveAttribute("src", new RegExp("instance=" + id));

  await own.close();
  for (const instance of [id, spec.item.slice("app:".length)]) {
    const closed = await request.post("/api/apps/close", { data: { gatherer: GATHERER, instance } });
    expect(closed.ok()).toBe(true);
  }
  await expect(scribe).toBeVisible();
  await expect(scribe).not.toHaveAttribute("data-open", "true");
  await scribe.click({ button: "right" });
  await menuItem(page, "New Window").click();
  await expect.poll(async () => (await app.asked()).length).toBe(2);
});

test("a window Dock shortcut opens a fresh app in a tab on the web", async ({ page, request }) => {
  const started = await request.post("/api/apps/open", { data: { app: "scribe", gatherer: GATHERER } });
  expect(started.ok()).toBe(true);
  const { id } = (await started.json()) as { id: string };
  await open(page);

  const scribe = side(page).getByRole("button", { name: "Open Scribe", exact: true });
  const shown = page.locator('.app-pane[data-app="scribe"]:visible iframe');
  await scribe.click();
  await expect(shown).toHaveAttribute("src", new RegExp("instance=" + id));
  const before = await tabs(page).count();

  await scribe.click({ button: "right" });
  await menuItem(page, "New Window").click();

  await expect(tabs(page)).toHaveCount(before + 1);
  await expect(shown).toHaveAttribute("src", /[?&]instance=[^&]+/);
  await expect(shown).not.toHaveAttribute("src", new RegExp("instance=" + id));
});

test("an agent's pane opened in a window of its own from its menu: asked of the desktop app, closed here", async ({
  page,
}) => {
  const app = await desktopWindows(page);
  await open(page);
  await actorRow(page).click();
  await expect(chat(page).locator("#panes .fl-grid")).toBeVisible();
  await chat(page).locator("#pane-here > .pane-top").click({ button: "right" });
  await windowMenuItem(page).click();
  await expect.poll(async () => (await app.asked()).length).toBe(1);
  const [{ spec, at }] = await app.asked();
  expect(spec).toMatchObject({ kind: "item", group: GATHERER, name: CLAUDE });
  expect(spec.task).toContain(spec.item); // (an actor alone: its task is its own)
  // (29.7) nowhere said: the desktop app opens it as a browser's new window, as big as this one, down and right
  expect(at).toBeNull();
  await expect(page.locator("#pane-here")).toBeHidden(); // closed here, as its × closes it
});

test("a window's page is a whole Lighthouse -- its list, top bar and tabs -- its layout its own; its last tab closed, it closes", async ({
  page,
}) => {
  const app = await desktopWindows(page);
  await open(page);
  await actorRow(page).click();
  await chat(page).locator("#pane-here > .pane-top").click({ button: "right" });
  await windowMenuItem(page).click();
  await expect.poll(async () => (await app.asked()).length).toBe(1);
  const kept = await page.evaluate(() => localStorage.getItem("ag-platform-layout"));
  const [{ spec }] = await app.asked();
  const own = await page.context().newPage();
  const ownApp = await desktopWindows(own);
  // The recorded actor has no live process. Give it a closable session in the detached window.
  let stopped = false;
  await homeAs(own, (home) => {
    if (!stopped)
      for (const group of home.gatherers as { agents: Record<string, unknown>[] }[])
        for (const actor of group.agents)
          if (actor.channel === spec.item)
            Object.assign(actor, {
              session: { ...(actor.session as object), session_id: spec.item, status: "idle", pid: 42 },
              chattable: true,
            });
    return home;
  });
  const closes = await listCalls(
    own,
    () => {
      stopped = true;
      return {};
    },
    /^agents\.close$/,
  );
  await own.goto(`/?${new URLSearchParams({ window: JSON.stringify(spec) })}`);
  await expect(ownChat(own)).toBeVisible();
  await whole(own);
  await expect(tabs(own)).toHaveCount(1);
  const ownWindow = await own.evaluate(() => sessionStorage.getItem("ag-platform-layout"));
  expect(ownWindow).toContain(spec.item); // its layout its own,
  expect(await own.evaluate(() => localStorage.getItem("ag-platform-layout"))).toBe(kept); // the main window's untouched
  const actorTab = tabs(own).filter({ hasText: CLAUDE });
  // a new tab in it, as in the main window; closed again
  await ownApp.key("newTab");
  await expect(tabs(own)).toHaveCount(2);
  await expect(newTabBox(own)).toBeVisible();
  await ownApp.key("closeTab");
  await expect(tabs(own)).toHaveCount(1);
  expect(await closedCount(own)).toBe(0);
  // Removing this pane takes its tab with it. Keep another Chat in the window.
  await side(own).locator("#agents .agent:not([data-of-app])", { hasText: CODEX }).click();
  const remaining = tabs(own).filter({ hasText: CODEX });
  await expect(remaining).toHaveAttribute("aria-selected", "true");
  await expect(tabs(own)).toHaveCount(2);
  await actorTab.click();
  await expect(actorTab).toHaveAttribute("aria-selected", "true");
  await paneChat(own.locator("#pane-here")).getByRole("button", { name: "Close session", exact: true }).click();
  await expect.poll(() => closes.map((call) => call.channel)).toEqual([spec.item]);
  await expect(actorTab).toHaveCount(0);
  await expect(tabs(own)).toHaveCount(1);
  await expect(remaining).toHaveAttribute("aria-selected", "true");
  await expect(ownChat(own)).toBeVisible();
  expect(await closedCount(own)).toBe(0);
  // its last tab closed (Close Tab): the window closes, as a browser's does
  await ownApp.key("closeTab");
  await expect.poll(() => closedCount(own)).toBe(1);
});

test("an app's panel opened in a window of its own from its row's menu, and shown there alone", async ({ page }) => {
  const app = await desktopWindows(page);
  await open(page);
  await actorRow(page).click();
  await addNotepad(page, actorRow(page));
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  await expect(notes).toHaveCount(1);
  await (await panelMenu(page, notes)).getByRole("menuitem", { name: "Open in new window" }).click();
  await expect.poll(async () => (await app.asked()).length).toBe(1);
  const [{ spec }] = await app.asked();
  expect(spec).toMatchObject({ kind: "item", group: GATHERER, app: "notepad" });
  expect(spec.item).toMatch(/^app:/);
  await expect(notes).toHaveCount(0); // closed here
  const { page: own } = await windowPage(page, spec);
  await expect(own.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])")).toHaveCount(1);
  await expect(own.locator("#pane-here")).toBeHidden(); // its task's actor not shown with it
  await whole(own);
});

test("a window of its own narrowed is as the main window narrowed: a phone's page", async ({ page }) => {
  const app = await desktopWindows(page);
  await open(page);
  await actorRow(page).click();
  await chat(page).locator("#pane-here > .pane-top").click({ button: "right" });
  await windowMenuItem(page).click();
  await expect.poll(async () => (await app.asked()).length).toBe(1);
  const [{ spec }] = await app.asked();
  const { page: own } = await windowPage(page, spec);
  await expect(ownChat(own)).toBeVisible();
  const flow = (p: Page) => p.evaluate(() => getComputedStyle(document.querySelector(".layout")!).display);
  const wide = await flow(own);
  await own.setViewportSize({ width: 480, height: 600 });
  await page.setViewportSize({ width: 480, height: 600 });
  await expect.poll(() => flow(own)).toBe("block");
  expect(await flow(page)).toBe("block");
  expect(wide).not.toBe("block");
});

/** A point on the pane's head with nothing on it to press but the head: past the switches of what the conversation
 * shows (folded into one "Show" button at this width) and Collapse all and Expand all beside them. */
async function headFree(page: Page): Promise<{ x: number; y: number }> {
  await expect(chat(page).locator("#controls .fl-shown-btn")).toBeVisible();
  const head = (await chat(page).locator("#pane-here > .pane-top").boundingBox())!;
  const alls = (await chat(page).locator("#controls .fl-alls").boundingBox())!;
  return { x: alls.x + alls.width + 40, y: head.y + head.height / 2 };
}

type Point = { x: number; y: number };

/** Headless Firefox stops sending pointer events at the viewport edge. Start the captured drag with the real
 * mouse, then deliver its missing outside pointerup to the frame that received the press. */
async function pointerDragOutside(page: Page, from: Point, to: Point, source: Locator, browserName: string) {
  const firefox = browserName === "firefox";
  if (firefox) {
    await source.evaluate((element) => {
      window.addEventListener(
        "pointerdown",
        (event) => element.setAttribute("data-test-pointer", String(event.pointerId)),
        {
          capture: true,
          once: true,
        },
      );
    });
  }
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + 10, from.y + 10, { steps: 3 });
  if (firefox) {
    const viewport = page.viewportSize()!;
    await page.mouse.move(Math.min(to.x, viewport.width - 2), Math.min(to.y, viewport.height - 2), { steps: 6 });
    const box = await source.boundingBox();
    expect(box).not.toBeNull();
    await source.evaluate(
      (element, { x, y }) => {
        const rect = element.getBoundingClientRect();
        const pointer = element.getAttribute("data-test-pointer");
        if (pointer === null) throw new Error("The source frame did not receive pointerdown");
        element.removeAttribute("data-test-pointer");
        window.dispatchEvent(
          new PointerEvent("pointerup", {
            pointerId: Number(pointer),
            pointerType: "mouse",
            isPrimary: true,
            clientX: x + rect.left,
            clientY: y + rect.top,
          }),
        );
      },
      { x: to.x - box!.x, y: to.y - box!.y },
    );
  } else {
    await page.mouse.move(to.x, to.y, { steps: 8 });
  }
  await page.mouse.up();
}

test("a pane dragged out of the window by its head and let go there: in a window of its own, under the pointer", async ({
  page,
  browserName,
}) => {
  const app = await desktopWindows(page);
  await open(page);
  await actorRow(page).click();
  await expect(chat(page).locator("#panes .fl-grid")).toBeVisible();
  const pane = (await page.locator("#pane-here").boundingBox())!;
  const around = await aroundOf(page);
  const from = await headFree(page);
  const vw = page.viewportSize()!.width;
  await pointerDragOutside(page, from, { x: vw + 200, y: from.y + 40 }, chat(page).locator("#pane-here"), browserName);
  await expect.poll(async () => (await app.asked()).length).toBe(1);
  const [{ spec, at: said }] = await app.asked();
  const at = said!; // (let go out of the window: where, said)
  expect(spec).toMatchObject({ kind: "item", group: GATHERER, name: CLAUDE });
  // the point held kept under the pointer: the pane's top left as far from it as it was (from where the press became a
  // drag, a few pixels on from where it was pressed) -- the window's list and bars around it
  near(at.x, vw + 200 - (from.x - pane.x) - around.l);
  near(at.y, from.y + 40 - (from.y - pane.y) - around.t);
  near(at.w, pane.width + around.l + around.r, 1);
  near(at.h, pane.height + around.t + around.b, 1);
  await expect(page.locator("#pane-here")).toBeHidden();
  // (29.2) the desktop app told of the drag as it began -- the pane to picture, the point held, (29.3) how much window
  // would be around it -- and of its end, after the window it opened
  const [drag] = await app.drags();
  expect(drag.spec).toEqual(spec);
  expect(drag.shot).toEqual({ x: pane.x, y: pane.y, w: pane.width, h: pane.height });
  expect(drag.around).toEqual(around);
  near(drag.hold.x + pane.x, from.x);
  near(drag.hold.y + pane.y, from.y);
  await expect.poll(() => app.said()).toEqual(["drag", "open", "end"]);
});

test("a pane's drag let go in the window, or given up by Esc: the desktop app told it is over, no window", async ({
  page,
}) => {
  const app = await desktopWindows(page);
  await open(page);
  await actorRow(page).click();
  await expect(chat(page).locator("#panes .fl-grid")).toBeVisible();
  const from = await headFree(page);
  const vw = page.viewportSize()!.width;
  // out of the window and back in, let go there
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + 10, from.y + 10, { steps: 3 });
  await page.mouse.move(vw + 150, from.y + 40, { steps: 6 });
  await page.mouse.move(from.x + 30, from.y + 60, { steps: 6 });
  await page.mouse.up();
  await expect.poll(() => app.said()).toEqual(["drag", "end"]);
  // out, then Esc, then let go out there
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + 10, from.y + 10, { steps: 3 });
  await page.mouse.move(vw + 150, from.y + 40, { steps: 6 });
  await page.keyboard.press("Escape");
  await page.mouse.up();
  await expect.poll(() => app.said()).toEqual(["drag", "end", "drag", "end"]);
  expect(await app.asked()).toEqual([]);
  await expect(page.locator("#pane-here")).toBeVisible();
});

test("an item's row dragged out of the window from the list and let go there: that item in a window of its own", async ({
  page,
  browserName,
}) => {
  const app = await desktopWindows(page);
  await open(page);
  const row = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX });
  const b = (await row.boundingBox())!;
  const from = { x: b.x + b.width / 2, y: b.y + b.height / 2 };
  const vh = page.viewportSize()!.height;
  await pointerDragOutside(page, from, { x: from.x + 10, y: vh + 150 }, row, browserName);
  await expect.poll(async () => (await app.asked()).length).toBe(1);
  const [{ spec, at: said }] = await app.asked();
  const at = said!; // (let go out of the window: where, said)
  expect(spec).toMatchObject({ kind: "item", group: GATHERER, item: "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b" });
  expect(at.y).toBeGreaterThan(vh); // where it was let go
  await expect.poll(() => app.said()).toEqual(["drag", "open", "end"]);
});

/** Claude with a Notepad, one task, in tab 1; Codex in tab 2, shown. */
async function twoTabs(page: Page) {
  await open(page);
  await actorRow(page).click();
  await addNotepad(page, actorRow(page));
  await expect(notesShown(page)).toHaveCount(1);
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX }).click();
  await expect(tabs(page)).toHaveCount(2);
  await expect(tabs(page).nth(1)).toHaveAttribute("aria-selected", "true");
}

test("a screen tab opened in a window of its own from its menu: its tasks there as they were, the tab gone here", async ({
  page,
}) => {
  const app = await desktopWindows(page);
  await twoTabs(page);
  const id = await tabs(page).nth(0).getAttribute("data-id");
  await tabs(page).nth(0).click({ button: "right" });
  await windowMenuItem(page).click();
  await expect.poll(async () => (await app.asked()).length).toBe(1);
  const [{ spec, at }] = await app.asked();
  expect(spec).toMatchObject({ kind: "tab", tab: id });
  expect(at).toBeNull(); // (29.7) nowhere said: the desktop app opens it as a browser's new window
  await expect(tabs(page)).toHaveCount(1); // closed here, as its × closes it
  await expect(tabs(page).nth(0)).toHaveAttribute("aria-selected", "true");
  // its window's page: Claude's pane and its Notepad, side by side as they were, in its one tab of a whole Lighthouse
  const { page: own } = await windowPage(page, spec);
  await expect(ownChat(own)).toBeVisible();
  await expect(notesShown(own)).toHaveCount(1);
  await whole(own);
  await expect(tabs(own)).toHaveCount(1);
  expect(await closedCount(own)).toBe(0);
});

test("a tab dragged off the bar and let go out of the window: in a window of its own, pictured as it went", async ({
  page,
  browserName,
}) => {
  const app = await desktopWindows(page);
  await twoTabs(page);
  const tab = tabs(page).nth(1); // Codex's, shown
  const id = await tab.getAttribute("data-id");
  const chip = (await tab.boundingBox())!;
  const around = await aroundOf(page);
  const vw = page.viewportSize()!.width;
  await page.mouse.move(chip.x + chip.width / 2, chip.y + chip.height / 2);
  await page.mouse.down();
  await page.mouse.move(chip.x + chip.width / 2 + 10, chip.y + chip.height / 2 + 10, { steps: 3 });
  if (browserName === "chromium") {
    await page.mouse.move(vw + 200, chip.y + 60, { steps: 8 });
  } else {
    // Firefox drops dragend outside the viewport. WebKit reports dropEffect "all" for an unaccepted drop.
    // Deliver the desktop renderer's dragend after the real native dragstart.
    await expect.poll(() => app.said()).toEqual(["drag"]);
    await page.mouse.move(vw - 20, chip.y + 120, { steps: 4 });
    const dataTransfer = await page.evaluateHandle(() => new DataTransfer());
    await tab.dispatchEvent("dragend", { clientX: vw + 200, clientY: chip.y + 60, dataTransfer });
    await dataTransfer.dispose();
    await page.keyboard.press("Escape");
  }
  await page.mouse.up();
  await expect.poll(async () => (await app.asked()).length).toBe(1);
  const [{ spec, at }] = await app.asked();
  expect(spec).toMatchObject({ kind: "tab", tab: id });
  expect(at).not.toBeNull();
  const [drag] = await app.drags();
  near(at!.x, vw + 200 - drag.hold.x - around.l);
  near(at!.y, chip.y + 60 - drag.hold.y - around.t);
  expect(drag.spec.tab).toBe(id);
  const work = (await page.locator(".work").boundingBox())!;
  expect(drag.shot).toEqual({ x: work.x, y: work.y, w: work.width, h: work.height }); // the tab shown: pictured
  await expect.poll(() => app.said()).toEqual(["drag", "open", "end"]);
  await expect(tabs(page)).toHaveCount(1);
});

test("in a browser, no window of its own is offered", async ({ page }) => {
  await open(page);
  await actorRow(page).click();
  await chat(page).locator("#pane-here > .pane-top").click({ button: "right" });
  await expect(windowMenuItem(page)).toHaveCount(0);
});
