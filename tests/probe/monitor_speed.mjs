// monitor_speed.py's driver: the Monitor on two platforms in Chrome, a round of each in turn -- drawn by the page
// itself (its #monitor) or by the Monitor app's panel in the overlay slot's frame, whichever the page has. Each measure
// taken where the Monitor draws, on a clock every frame shares (performance.timeOrigin + now: the same moment in either
// document): the press noted where it is made, the first frame showing its answer where that is drawn. Run from a
// checkout's frontend/compositor (its Playwright).
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const { chromium } = createRequire(path.join(process.cwd(), "package.json"))(
  "@playwright/test",
);

const { BEFORE, AFTER, OUT } = process.env;
const ROUNDS = Number(process.env.ROUNDS || 7);
const GROUP = "demo";
// the browser tests' actors: as the list names them, and their channels
const CLAUDE = "Parser fixes";
const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
const ACTORS = 2;

const browser = await chromium.launch({ channel: "chrome" });

/** In every document, the page's and each frame's: the shared clock, a press's moment, and a look each frame for
 * `test` to hold (its first moment kept). */
const INIT = () => {
  window.__now = () => performance.timeOrigin + performance.now();
  window.__arm = () => {
    window.__t0 = null;
    addEventListener("pointerdown", () => (window.__t0 ??= window.__now()), {
      capture: true,
      once: true,
    });
  };
  window.__look = (src) => {
    const test = new Function(`return (${src})()`);
    window.__t1 = null;
    const look = () => {
      let holds = false;
      try {
        holds = test();
      } catch {
        holds = false;
      }
      if (holds) window.__t1 = window.__now();
      else requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  };
};

/** The Sidebar's frame: the list of actors, since it is an app (lighthouse/testing/e2e/sidebar.ts's SIDEBAR). */
const SIDEBAR = "#slot-side > .app-pane[data-app=sidebar] > iframe";

/** The document the Monitor draws in: the page's own (#monitor), or the overlay's frame of the Monitor app's panel. */
async function monitorDoc(page) {
  if (await page.locator("#monitor").count()) return page.mainFrame();
  const h = await page
    .locator("#slot-overlay .app-pane[data-app=monitor] iframe")
    .elementHandle({ timeout: 30000 });
  return h.contentFrame();
}

/** From a press (`press`, noted in `pressIn`) or a moment (`from`, a function run in the page giving it) to the first
 * frame of `doc` where `shown` holds: ms. */
async function timed(doc, shown, { press, pressIn, from }) {
  await doc.evaluate((src) => window.__look(src), shown.toString());
  let t0;
  if (press) {
    await pressIn.evaluate(() => window.__arm());
    await press();
  } else t0 = await from();
  try {
    await doc.waitForFunction(() => window.__t1 !== null, null, {
      timeout: 30000,
    });
  } catch (err) {
    throw new Error(`not shown: ${shown.toString()}`, { cause: err });
  }
  if (press) t0 = await pressIn.evaluate(() => window.__t0);
  return (await doc.evaluate(() => window.__t1)) - t0;
}

/** The group hidden from the list ("hidden") or as its activity has it (""): its time sent, by the page's clock. */
const hiding = (page, choice) =>
  page.evaluate(
    async ([g, c]) => {
      const t0 = window.__now();
      await window.agPage.lighthouse.system.groups.hide(g, c); // (POST /api/hiding until step 15.0)
      return t0;
    },
    [GROUP, choice],
  );

async function round(url) {
  const context = await browser.newContext({
    viewport: { width: 1300, height: 900 },
  });
  await context.addInitScript(INIT);
  const page = await context.newPage();
  await page.goto(url);
  await page.frameLocator(SIDEBAR).locator("#agents .agent", { hasText: CLAUDE }).waitFor(); // (the list: the Sidebar's)
  await page.waitForTimeout(1500); // (the page settled: its first draws over, the overlay's app placed)
  const doc = await monitorDoc(page);
  const full = () => page.locator("#top-full .lb-full").click();
  // its cards, in sight (a frame out of sight lays out none)
  const cards = (n) =>
    new Function(
      `return () => [...document.querySelectorAll(".m-card")].filter((c) => c.getBoundingClientRect().width > 0).length === ${n}`,
    )();
  const got = {};
  // opened: its cards drawn; and each one's turn read and drawn (no "…" left), from the same press
  await doc.evaluate(
    ([src, n]) => {
      window.__drawnAt = null;
      const test = new Function(`return (${src})()`);
      const look = () => {
        if (test() && !document.querySelector(".m-card .c-wait"))
          window.__drawnAt = window.__now();
        else requestAnimationFrame(look);
      };
      requestAnimationFrame(look);
    },
    [cards(ACTORS).toString(), ACTORS],
  );
  got.open = await timed(doc, cards(ACTORS), { press: full, pressIn: page });
  await doc.waitForFunction(() => window.__drawnAt !== null, null, {
    timeout: 30000,
  });
  got.drawn =
    (await doc.evaluate(() => window.__drawnAt)) -
    (await page.evaluate(() => window.__t0));
  // an update arriving: the group hidden, its cards gone; shown again, back
  got.hidden = await timed(doc, cards(0), {
    from: () => hiding(page, "hidden"),
  });
  got.shownAgain = await timed(doc, cards(ACTORS), {
    from: () => hiding(page, ""),
  });
  await page.waitForTimeout(300);
  // an action's answer: a card pressed, the Monitor gone and its actor the one shown (its row the list's current)
  const card = doc.locator(".m-card", { hasText: CLAUDE });
  got.pick = await timed(
    page,
    new Function(
      `return () => !document.querySelector("#monitor")?.offsetParent && !document.querySelector("#slot-overlay:not([hidden])") && (document.querySelector("#agents") ? !!document.querySelector('#agents .agent[data-current="true"][data-key$="${CLAUDE_CHANNEL}"]') : document.querySelector("#top-full .lb-full")?.getAttribute("aria-pressed") === "false")`,
    )(),
    { press: () => card.click(), pressIn: doc },
  );
  // and opened again: drawn at once, as it was
  got.openAgain = await timed(doc, cards(ACTORS), {
    press: full,
    pressIn: page,
  });
  await context.close();
  return got;
}

const urls = { before: BEFORE, after: AFTER };
const runs = { before: [], after: [] };
await round(BEFORE); // (each warmed once: the first page load of a platform builds what it keeps)
await round(AFTER);
for (let i = 0; i < ROUNDS; i++)
  for (const side of i % 2 ? ["after", "before"] : ["before", "after"])
    runs[side].push(await round(urls[side]));
await browser.close();
const quantile = (a, q) =>
  [...a].sort((x, y) => x - y)[
    Math.min(a.length - 1, Math.floor(a.length * q))
  ];
const summary = {};
for (const side of ["before", "after"])
  for (const k of Object.keys(runs[side][0]))
    (summary[k] ||= {})[side] = {
      median: +quantile(
        runs[side].map((r) => r[k]),
        0.5,
      ).toFixed(1),
      p90: +quantile(
        runs[side].map((r) => r[k]),
        0.9,
      ).toFixed(1),
    };
fs.writeFileSync(OUT, JSON.stringify({ summary, runs }, null, 1));
console.log(JSON.stringify(summary, null, 1));
