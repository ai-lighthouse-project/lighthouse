// A NEW TAB's page in sight whole (the Launcher's: apps/launcher, the new_tab slot): its frame fills the tab's box --
// not an iframe's own 300px, centred in it -- and what it draws lies inside that frame: its message box and line, the
// apps under them, the hint, each drop-down and Where's box (the machine, the folder there and its picks), at the window
// sizes where they were cut off (the
// tests' own, the desktop app's first window, a short one, the list widened to leave the work area narrow). What is
// taller than the frame scrolls: the page, a long drop-down. At a phone's width, where the work area is not placed and
// no new tab's page is drawn, none is left drawn from a wider window either, cut short under what is shown.
import type { Page } from "@playwright/test";
import { expect, oneProcess, test } from "./test";
import { CLAUDE, GATHERER, open } from "./home";
import { launcher, launcherAs, newTabBox } from "./launcher";
import { side } from "./sidebar";

oneProcess(); // (the wheel turned over the Launcher's frame: in a process of its own, Chrome may not hand it there)

type Agent = { channel: string; cwd?: string; last?: number; [k: string]: unknown };
type Group = { name: string; agents: Agent[]; [k: string]: unknown };
type Home = Record<string, unknown> & { gatherers: Group[] };

/** The home the Launcher follows, made longer: `groups` more groups (each a line of the In drop-down), and demo's
 * actors in five directories (Where's box's five picks); `apps` apps to open under the box. Claude Code and Codex
 * running, whatever the machine has (CI: neither), so the On drop-down is there with two lines; another Lighthouse of
 * the server, so Where's box has its Machine drop-down too. */
async function longHome(page: Page, opts: { groups?: number; apps?: number } = {}) {
  await launcherAs(page, {
    home: (h) => {
      const home = h as Home;
      home.harnesses = ["claude", "codex"];
      const info = home.harness_info as Record<string, Record<string, unknown>>;
      for (const name of home.harnesses as string[]) info[name] = { ...info[name], runs: true };
      const demo = home.gatherers.find((g) => g.name === GATHERER)!;
      // Launch options can arrive before the workspace has supplied any recent agents.
      demo.agents = Array.from({ length: 6 }, (_, i) => ({
        channel: `recent-actor-${i}`,
        cwd: `/work/a-longer-name/project-${i}`,
        last: i + 1,
      }));
      for (let i = 1; i <= (opts.groups || 0); i++)
        home.gatherers.push({ ...demo, name: `group-${String(i).padStart(2, "0")}`, agents: [] });
      home.launch_instances = [{ id: "peer", name: "A second Lighthouse", machine: "a-build-machine", up: true }];
      return home;
    },
    answers:
      opts.apps === undefined
        ? {}
        : {
            "apps.list": () => ({
              apps: Array.from({ length: opts.apps! }, (_, i) => ({
                name: `app${i}`,
                label: `App number ${i + 1}`,
                mark: false,
              })),
            }),
          },
  });
}

/** A new tab opened, its page drawn in the window at `size`. */
async function newTab(page: Page, size: { width: number; height: number }) {
  await page.setViewportSize(size);
  await open(page);
  await page.locator(".lay-tab-add").click();
  await expect(launcher(page).locator(".nt-chip").first()).toBeVisible();
  await expect(launcher(page).locator(".nt-app.manage")).toBeVisible();
}

/** The Launcher's frame fills the box of the tab showing nothing (inside its 1px border). */
async function frameFills(page: Page) {
  const box = (await page.locator(".work > .lay-empty").boundingBox())!;
  const frame = (await newTabBox(page).locator("iframe.app-frame").boundingBox())!;
  expect(frame.x - box.x).toBeLessThanOrEqual(1);
  expect(frame.y - box.y).toBeLessThanOrEqual(1);
  expect(box.x + box.width - (frame.x + frame.width)).toBeLessThanOrEqual(1);
  expect(box.y + box.height - (frame.y + frame.height)).toBeLessThanOrEqual(1);
}

/** What of the Launcher's page lies outside its frame: none of it wider than the frame, every part of it inside the
 * frame once the page is scrolled to it, and the page scrolling (not cut off) if it is taller than the frame. */
async function outside(page: Page): Promise<string[]> {
  return launcher(page)
    .locator("html")
    .evaluate(() => {
      const out: string[] = [];
      const doc = document.scrollingElement as HTMLElement;
      if (doc.scrollWidth > doc.clientWidth + 1) out.push(`the page ${doc.scrollWidth}px wide in ${doc.clientWidth}px`);
      const hidden = (e: Element) => /hidden|clip/.test(getComputedStyle(e).overflowY);
      if (doc.scrollHeight > doc.clientHeight + 1 && (hidden(document.documentElement) || hidden(document.body)))
        out.push(`the page ${doc.scrollHeight}px tall in ${doc.clientHeight}px, and not scrolling`);
      for (const sel of [".nt-ask", ".nt-line", ".nt-chip", ".nt-apps", ".nt-app"])
        document.querySelectorAll(sel).forEach((e, i) => {
          e.scrollIntoView({ block: "nearest", inline: "nearest" });
          const r = e.getBoundingClientRect();
          // (one taller than the frame -- many apps' list in a short window, as tall as its font's lines make it --
          // can't lie in it whole: its sides checked, and each of its lines on its own)
          const tall = r.height > innerHeight + 0.5;
          if (r.left < -0.5 || r.right > innerWidth + 0.5 || (!tall && (r.top < -0.5 || r.bottom > innerHeight + 0.5)))
            out.push(
              `${sel}[${i}] at ${[r.left, r.top, r.right, r.bottom].map(Math.round)} in ${innerWidth}x${innerHeight}`,
            );
        });
      window.scrollTo(0, 0);
      return out;
    });
}

/** What of the drop-down or box open (`sel`) lies outside the frame: it, and each of its lines once scrolled to in it
 * (it scrolling, if taller than it is). */
async function menuOutside(page: Page, sel: string): Promise<string[]> {
  const menu = launcher(page).locator(sel);
  await expect(menu).toBeVisible();
  return menu.evaluate((m) => {
    const out: string[] = [];
    const inFrame = (what: string, r: DOMRect) => {
      if (r.left < -0.5 || r.top < -0.5 || r.right > innerWidth + 0.5 || r.bottom > innerHeight + 0.5)
        out.push(`${what} at ${[r.left, r.top, r.right, r.bottom].map(Math.round)} in ${innerWidth}x${innerHeight}`);
    };
    inFrame("it", m.getBoundingClientRect());
    const scroller = m.scrollHeight > m.clientHeight + 1 ? m : (m.firstElementChild as HTMLElement | null);
    if (
      scroller &&
      scroller.scrollHeight > scroller.clientHeight + 1 &&
      !/auto|scroll/.test(getComputedStyle(scroller).overflowY)
    )
      out.push(`${scroller.scrollHeight}px of it in ${scroller.clientHeight}px, not scrolling`);
    for (const line of m.querySelectorAll("button, input, select")) {
      line.scrollIntoView({ block: "nearest" });
      inFrame(
        `its "${(line as HTMLElement).innerText || (line as HTMLInputElement).value}"`,
        line.getBoundingClientRect(),
      );
    }
    return out;
  });
}

/** Each drop-down and Where's box, opened in turn: inside the frame. */
async function menusInside(page: Page) {
  for (const [chip, sel] of [
    ["in", ".nt-menu[role=menu]"],
    ["where", ".pop-box"],
    ["on", ".nt-menu[role=menu]"],
  ]) {
    await launcher(page).locator(`.nt-chip[data-pop="nt:${chip}"]`).click();
    await expect(launcher(page).locator(sel)).toBeVisible();
    if (chip === "where") {
      // (this Lighthouse's folders a click away, and the Machine drop-down: this one, and the other Lighthouse)
      await expect(launcher(page).locator(`${sel} .folders button`)).toHaveCount(5);
      await expect(launcher(page).locator(`${sel} select[aria-label="Machine"] option`)).toHaveCount(2);
    }
    expect(await menuOutside(page, sel), `the ${chip} chip's`).toEqual([]);
    await page.keyboard.press("Escape");
    await expect(launcher(page).locator(sel)).toHaveCount(0);
  }
}

for (const [what, size] of [
  ["the tests' window", { width: 1300, height: 900 }],
  ["the desktop app's first window", { width: 1440, height: 872 }],
] as const)
  test(`a new tab's page fills its box and lies inside it, in ${what}`, async ({ page }) => {
    await longHome(page);
    await newTab(page, size);
    await frameFills(page);
    expect(await outside(page)).toEqual([]);
    await menusInside(page);
  });

test("in a short window, each drop-down and Where's box stay inside the frame, a long one scrolling", async ({
  page,
}) => {
  await longHome(page, { groups: 24 });
  await newTab(page, { width: 1100, height: 440 });
  await frameFills(page);
  expect(await outside(page)).toEqual([]);
  await menusInside(page);
});

test("with the list widened, the work area narrow: the page and its drop-downs no wider than the frame", async ({
  page,
}) => {
  await longHome(page, { groups: 6 });
  await newTab(page, { width: 1300, height: 760 });
  // the list's grip dragged as far as it goes: the work area 260px (page.css's .layout)
  await page.evaluate(() => document.documentElement.style.setProperty("--side-w", "2000px"));
  await expect.poll(async () => (await newTabBox(page).boundingBox())!.width).toBeLessThan(260);
  await frameFills(page);
  expect(await outside(page)).toEqual([]);
  await menusInside(page);
});

test("the On drop-down's harnesses each by its mark, a 16px badge (WebKit drew one as wide as the menu)", async ({
  page,
}) => {
  await longHome(page);
  await newTab(page, { width: 1300, height: 900 });
  await launcher(page).locator('.nt-chip[data-pop="nt:on"]').click();
  const menu = launcher(page).locator(".nt-menu[role=menu]");
  await expect(menu.locator("button")).toHaveCount(2);
  const marks = await menu.evaluate((m) =>
    [...m.querySelectorAll("button")].map((b) => {
      const r = b.querySelector("svg")!.getBoundingClientRect();
      return [Math.round(r.width), Math.round(r.height)];
    }),
  );
  expect(marks).toEqual([
    [16, 16],
    [16, 16],
  ]);
});

test("a long draft and many apps in a short window: the page scrolls to its end", async ({ page }) => {
  await longHome(page, { apps: 40 });
  await newTab(page, { width: 1100, height: 440 });
  await launcher(page)
    .getByRole("textbox", { name: "Message a new agent" })
    .fill(Array.from({ length: 30 }, (_, i) => `line ${i + 1} of a long draft`).join("\n"));
  await expect(launcher(page).locator(".nt-app")).toHaveCount(41); // (and "Apps…")
  await frameFills(page);
  expect(await outside(page)).toEqual([]);
  // the wheel over the frame scrolls it to its end: "Apps…", last, in sight (turned again till then)
  const frame = (await newTabBox(page).boundingBox())!;
  await page.mouse.move(frame.x + frame.width / 2, frame.y + frame.height - 20);
  await expect(async () => {
    await page.mouse.wheel(0, 1000);
    expect(
      await launcher(page)
        .locator(".nt-app.manage")
        .evaluate((e) => e.getBoundingClientRect().bottom <= innerHeight && scrollY > 0),
    ).toBe(true);
  }).toPass();
});

test("narrowed to a phone's width, the new tab's frame is not left drawn under the agent shown", async ({ page }) => {
  await longHome(page);
  await newTab(page, { width: 1300, height: 800 });
  await page.setViewportSize({ width: 740, height: 800 }); // (the work area no longer placed: heads.ts's NARROW)
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE }).click();
  await expect(page.locator("#pane-here")).toBeVisible();
  await expect(page.locator(".work > .lay-empty")).toBeHidden(); // (it was: 150px of it, an iframe's own height)
});
