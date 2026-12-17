// views_speed.py's driver: the pane's views on one platform in Chrome, drawn by the page itself ("page", a checkout
// before step 4c) or by Chat's panel in a frame of its own ("frame": every pane since, the default), a round of each in
// turn, from a fresh page load; the list the Sidebar's frame (the page's own #agents before the list was an app). Each timed from
// the press (its pointerdown, in whichever document it landed: the page's list, or the frame's controls) to the first
// frame that shows it, where the pane draws -- on a clock both documents share (performance.timeOrigin + now). Run
// from frontend/compositor (its Playwright).
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const { chromium } = createRequire(path.join(process.cwd(), "package.json"))(
  "@playwright/test",
);

const { DASH, OUT } = process.env;
const ROUNDS = Number(process.env.ROUNDS || 7);
const MODES = (process.env.MODES || "frame").split(",");
/** The Sidebar's frame: the list of actors, since it is an app (lighthouse/testing/e2e/sidebar.ts's SIDEBAR). */
const SIDEBAR = "#slot-side > .app-pane[data-app=sidebar] > iframe";
// the browser tests' actors: as the list names them, and their channels
const CLAUDE = "Parser fixes",
  CODEX = "Spawn one subagent";
const CHANNELS = {
  [CLAUDE]: "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60",
  [CODEX]: "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b",
};
const browser = await chromium.launch({ channel: "chrome" });

/** Each actor's latest user message, as Chat shows it (its first words): what says its pane is drawn -- views_speed.py's
 * (ASKS: {channel: words}), by the list's names. */
function latestAsks() {
  const byChannel = JSON.parse(process.env.ASKS || "{}");
  return Object.fromEntries(
    Object.entries(byChannel).map(([c, w]) => [
      Object.keys(CHANNELS).find((n) => CHANNELS[n] === c) || c,
      w,
    ]),
  );
}

async function round(mode, asks) {
  const context = await browser.newContext({
    viewport: { width: 1300, height: 900 },
  });
  await context.addInitScript(() => {
    window.__now = () => performance.timeOrigin + performance.now();
    addEventListener(
      "pointerdown",
      () => (window.__t0 ??= window.__now()),
      true,
    );
  });
  const page = await context.newPage();
  await page.goto(DASH + (mode === "frame" ? "?chat-frame" : ""));
  await page
    .locator(`${SIDEBAR}, #agents`)
    .first()
    .waitFor({ state: "attached" });
  const sided = (await page.locator(SIDEBAR).count()) > 0;
  const list = sided ? page.frameLocator(SIDEBAR) : page;
  await list.locator("#agents .agent", { hasText: CLAUDE }).waitFor();
  await page.waitForTimeout(800); // (the page settled: its first draws over)
  const sideFrame = sided
    ? await (await page.locator(SIDEBAR).elementHandle()).contentFrame()
    : null;
  let chat = null; // Chat's frame, in the page's own pane: found once its first pane is open
  const drawer = () => {
    if (mode === "page") return page.mainFrame();
    if (chat && !chat.isDetached()) return chat;
    return null;
  };
  const findChat = async () => {
    const at = page.locator("#pane-here iframe.app-frame").first();
    if (mode !== "page" && (await at.count()))
      chat = await (await at.elementHandle()).contentFrame();
  };
  const pane = () =>
    mode === "page"
      ? page.locator("body")
      : page.frameLocator("#pane-here iframe.app-frame").locator("body");
  /** From a press on what `press` finds to the first frame where `shown()` (run where the pane draws) holds: ms. */
  await findChat(); // (the page opens on an actor's pane: Chat's frame is there before the first press)
  async function timed(press, shown) {
    const ctxs = [page.mainFrame(), sideFrame, drawer()].filter(Boolean);
    for (const c of ctxs) await c.evaluate(() => (window.__t0 = null));
    const d = drawer();
    await d.evaluate((src) => {
      const test = new Function(`return (${src})()`);
      window.__t1 = null;
      const look = () => {
        if (test()) window.__t1 = window.__now();
        else requestAnimationFrame(look);
      };
      requestAnimationFrame(look);
    }, shown.toString());
    await press();
    await d.waitForFunction(() => window.__t1 !== null, null, {
      timeout: 30000,
    });
    const t0s = (
      await Promise.all(ctxs.map((c) => c.evaluate(() => window.__t0)))
    ).filter((x) => x !== null);
    const t1 = await d.evaluate(() => window.__t1);
    return t1 - Math.min(...t0s);
  }
  const has = (text) =>
    `() => (document.querySelector("#main")?.innerText || "").includes(${JSON.stringify(text)})`;
  const fn = (src) => new Function(`return ${src}`)();
  const row = (name) => () =>
    list.locator("#agents .agent", { hasText: name }).click();
  const button = (name) => () =>
    pane()
      .locator("#controls")
      .getByRole("button", { name, exact: true })
      .click();
  const details = () => pane().locator("#controls .details-btn").last().click();
  const more = (name) => () =>
    pane().locator(".drawer .more-views button", { hasText: name }).click();
  const got = {};
  got.open = await timed(row(CLAUDE), fn(has(asks[CLAUDE])));
  got.switch = await timed(row(CODEX), fn(has(asks[CODEX])));
  got.switchBack = await timed(row(CLAUDE), fn(has(asks[CLAUDE])));
  got.details = await timed(
    details,
    () => !!document.querySelector(".drawer #details-actor"),
  );
  await details(); // closed
  got.history = await timed(
    button("History"),
    () => !!document.querySelector("#main .hist .h-row"),
  );
  // each actor keeps the view it was left on: the other's History shown too, then switched to with History on both
  await row(CODEX)();
  await pane().locator("#main .chat-frame").first().waitFor();
  await button("History")();
  await pane().locator("#main .hist .h-row").first().waitFor();
  await row(CLAUDE)();
  await pane()
    .locator(`#main .hist [data-keep$="${CHANNELS[CLAUDE]}"] .h-row`)
    .first()
    .waitFor();
  got.historySwitch = await timed(
    row(CODEX),
    fn(
      // its list (kept by the actor's key, which ends in its channel) with rows in it
      `() => !!document.querySelector('#main .hist [data-keep^="hist-list:"][data-keep$="${CHANNELS[CODEX]}"] .h-row')`,
    ),
  );
  await details();
  got.transcript = await timed(
    more("Transcript"),
    () => !!document.querySelector("#main .chat-frame.term .body"),
  );
  await details();
  got.messages = await timed(
    more("Messages"),
    () => !!document.querySelector("#main .chat-frame.ctx details.item"),
  );
  await context.close();
  return got;
}

const asks = latestAsks();
const runs = Object.fromEntries(MODES.map((m) => [m, []]));
for (const m of MODES) await round(m, asks); // (each warmed once)
for (let i = 0; i < ROUNDS; i++)
  for (const m of i % 2 ? [...MODES].reverse() : MODES)
    runs[m].push(await round(m, asks));
await browser.close();
const median = (a) => [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)];
const summary = {};
for (const m of MODES)
  for (const k of Object.keys(runs[m][0]))
    (summary[k] ||= {})[m] = +median(runs[m].map((r) => r[k])).toFixed(1);
fs.writeFileSync(OUT, JSON.stringify({ asks, summary, runs }, null, 1));
console.log(JSON.stringify(summary, null, 1));
