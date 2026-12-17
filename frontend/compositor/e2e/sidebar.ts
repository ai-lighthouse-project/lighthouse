// The Sidebar's frame as the browser tests reach it (the list of actors: Lighthouse's shipped helpers,
// lighthouse/testing/e2e/sidebar.ts): its frame in the side slot and its rows, its popups -- the hover card, a
// menu, a start box -- each its own page in a frame the page places -- the calls its panel makes of the page, held
// there, and its own connection routed (sidebarAs: panel-as.ts) -- and a drag of the pointer's, as the Sidebar's are.
import type { Locator, Page } from "@playwright/test";
import { NOW, settledBox } from "./home";
import { panelAs, type PanelRouted } from "./panel-as";
import { expect } from "./test";

export {
  SIDEBAR as SIDE,
  sidebar as side,
  sidebarRows as sideRows,
  sidebarPopup as sidePopup,
  sidebarPopupPage as popupPage,
  sidebarCard as sideCard,
  sidebarMenu as sideMenu,
  sidebarBox as sideBox,
  folderLine,
  openAppsMenu,
} from "../../../lighthouse/testing/e2e/sidebar";
import { SIDEBAR as SIDEBAR_FRAME, sidebarRows as sideRows } from "../../../lighthouse/testing/e2e/sidebar";

/** The Sidebar's own connection routed (set before the page opens): the home it follows passed through `home`, the
 * calls named in `answers` answered by them (PASS: passed on, kept still). */
export const sidebarAs = (
  page: Page,
  opts: {
    home?: (home: Record<string, unknown>) => Record<string, unknown>;
    answers?: Record<string, (args: Record<string, unknown>) => unknown>;
  },
): Promise<PanelRouted> => panelAs(page, "sidebar", opts);

/** The page opened, the Sidebar's rows drawn. */
export async function openSidebar(page: Page, query = "") {
  await page.clock.setFixedTime(new Date(NOW * 1000));
  await page.goto(`/${query ? `?${query}` : ""}`);
  await expect(sideRows(page).first()).toBeVisible();
}

/** The calls of `ops` the Sidebar's panel makes of the page (a `where: "panel"` call: layout.show, ui.popup, ...): each
 * one's args kept, in order (`made(op)`), and -- once `hold(true)` -- taken by the test, told to nothing, never
 * answered. */
export async function sidebarHeld(page: Page, ops: string[]) {
  await page.addInitScript((held: string[]) => {
    const w = window as unknown as { __held: { op: string; args: unknown }[]; __holding: boolean };
    w.__held = [];
    w.__holding = false;
    window.addEventListener(
      "message",
      (ev) => {
        const m = ev.data as { op?: string; args?: unknown } | null;
        if (!m || typeof m.op !== "string" || !held.includes(m.op)) return;
        const from = [...document.querySelectorAll<HTMLIFrameElement>("#slot-side iframe")].some(
          (f) => f.contentWindow === ev.source,
        );
        if (!from) return;
        w.__held.push({ op: m.op, args: m.args });
        if (w.__holding) ev.stopImmediatePropagation();
      },
      true,
    );
  }, ops);
  return {
    hold: (on: boolean) => page.evaluate((v) => ((window as unknown as { __holding: boolean }).__holding = v), on),
    made: (op: string) =>
      page.evaluate(
        (o) =>
          (window as unknown as { __held: { op: string; args: Record<string, unknown> }[] }).__held
            .filter((x) => x.op === o)
            .map((x) => x.args),
        op,
      ),
  };
}

/** The pointer taken off the list, to (x, y) on the page: first onto the Sidebar's frame below its rows, so a row hovered
 * there is no longer and its card goes. (As shipped, the Sidebar's frame in a process of its own, Chromium as driven
 * here tells that frame nothing of a pointer moved out of it in one step: a row under it stays hovered, its card shown.)
 */
export async function pointerOffList(page: Page, x = 700, y = 700): Promise<void> {
  const f = await settledBox(page.locator(SIDEBAR_FRAME));
  await page.mouse.move(f.x + f.width / 2, f.y + f.height - 4);
  await page.mouse.move(x, y);
}

type At = { x: number; y: number };
/** Where a locator is pressed or let go on (the page's coordinates, a frame's too), once it has a box: halfway down,
 * `left` px in (none: its middle); a point, itself. */
async function pointOn(l: Locator | At, left?: number): Promise<At> {
  if (!("boundingBox" in l)) return l;
  const b = await settledBox(l);
  return { x: b.x + Math.min(left ?? b.width / 2, b.width / 2), y: b.y + b.height / 2 };
}
/** A press on `from` moved onto `to` in steps and let go there (each a locator; or a point of the page's) -- the
 * Sidebar's drags are the pointer's own (apps/sidebar's list/carry.ts: a press moved 4 px picks it up, each move then
 * played over its frame), which Playwright's dragTo is too quick for. `from` pressed near its left, where a hand takes
 * a row (by its name: its buttons at its right start no drag), `to` let go of at its middle, found once the drag is
 * under way (what is dragged may show it: the folders the rail leaves out); held over it `hold` ms before. */
export async function drag(page: Page, from: Locator | At, to: Locator | At, hold = 0): Promise<void> {
  if ("boundingBox" in from) await from.scrollIntoViewIfNeeded();
  const a = await pointOn(from, 24);
  await page.mouse.move(a.x, a.y);
  await page.mouse.down();
  await page.mouse.move(a.x + 10, a.y + 10, { steps: 3 });
  const b = await pointOn(to);
  await page.mouse.move(b.x, b.y, { steps: 8 });
  if (hold) await page.waitForTimeout(hold);
  await page.mouse.up();
}
