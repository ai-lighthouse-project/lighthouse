// panel_start_speed.py's driver: each side's page loaded, a round of each in turn, in a browser that loaded it before
// (its localStorage kept). Every document -- the page's and each panel's frame -- is given a watcher before its own
// script (an init script, which runs in every frame): one clock for all (performance.timeOrigin + now), the first
// frame where each of its marks holds, its Lighthouse.connect resolved, and each press's own time (its event's timeStamp,
// the browser's: a press waiting behind a busy main thread counts its wait). Run from a checkout's frontend/compositor.
//
//   tab        the page's own: its tab bar's first tab drawn                         (from the navigation)
//   pageRows   the page's own list's rows drawn (a load without ?sidebar; a checkout before step 11's switch)
//   sidebarPlain the Sidebar's rows drawn in its frame (a load without ?sidebar: the list everywhere since that switch)
//   sidebar    the Sidebar's rows drawn in its frame (a load with ?sidebar)
//   chat       Chat's pane: the shown actor's latest message drawn in its frame
//   made.<app> each panel's frame made (its document's navigation started)
//   conn.<app> each panel's Lighthouse.connect resolved, in its frame
//   launcher   "+" pressed (LAUNCH_AT ms from the navigation, or `drawn`: once the list and Chat are) to the new tab's
//              box in focus, its "In" chip drawn                                     (from the press)
//   monitor    the top bar's full-screen button to the Monitor's cards drawn
//   settings   the logo menu's Open Settings to Settings' model box filled
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const pw = createRequire(path.join(process.cwd(), "package.json"))(
  "@playwright/test",
);
const SIDES = JSON.parse(process.env.SIDES);
const { OUT } = process.env;
const ROUNDS = Number(process.env.ROUNDS || 9);
const LAUNCH_AT = process.env.LAUNCH_AT || "1500";
const ENGINE = process.env.ENGINE || "chromium";
const browser = await pw[ENGINE].launch(
  ENGINE === "chromium" ? { channel: "chrome" } : {},
);

/** Each actor's latest user message, as Chat shows it (its first words): what says its pane is drawn. */
async function latestAsks(url) {
  const home = await (await fetch(url + "api/home")).json();
  const out = [];
  for (const g of home.gatherers)
    for (const a of g.agents) {
      const o = await (
        await fetch(
          `${url}api/history?gatherer=${encodeURIComponent(g.name)}&channel=${encodeURIComponent(a.channel)}&from=1`,
        )
      ).json();
      const asks = (o.items || []).filter(
        (e) => e.name === "user_message" && e.text && e.text.trim(),
      );
      if (asks.length)
        out.push(asks[asks.length - 1].text.trim().split("\n")[0].slice(0, 30));
    }
  return out;
}

const WATCH = (asks) => {
  const now = () => performance.timeOrigin + performance.now();
  const T = (window.__T = { presses: [], made: performance.timeOrigin });
  const mark = (k) => (T[k] ??= now());
  addEventListener(
    "pointerdown",
    (ev) => T.presses.push(performance.timeOrigin + ev.timeStamp),
    true,
  );
  // its kit's connect, resolved
  let G;
  Object.defineProperty(window, "Lighthouse", {
    configurable: true,
    get: () => G,
    set: (v) => {
      G = Object.freeze({
        ...v,
        connect: () => {
          const p = v.connect();
          p.then(
            () => mark("connected"),
            () => {},
          );
          return p;
        },
      });
    },
  });
  const top = window === window.top;
  const seen = (el) => !!el && el.getClientRects().length > 0;
  const looks = {
    tab: () =>
      top &&
      [...document.querySelectorAll(".lay-tab")].some(
        (t) => seen(t) && t.textContent.trim(),
      ),
    rows: () => document.querySelectorAll("#agents .agent").length >= 2,
    chat: () => {
      if (top) return false;
      const m = document.querySelector("#main");
      const text = m ? m.textContent : "";
      return asks.some((a) => text.includes(a));
    },
  };
  // what an opening shows: kept as times, each time it comes to hold
  const shows = {
    launcher: () => {
      const box = document.querySelector("textarea.nt-text");
      return (
        seen(box) &&
        document.activeElement === box &&
        !!document.querySelector('.nt-chip[data-pop="nt:in"] .val')?.textContent
      );
    },
    monitor: () => [...document.querySelectorAll(".m-card")].some(seen),
    settings: () => !!document.getElementById("cfg-model-name")?.value,
  };
  const was = {};
  const look = () => {
    for (const [k, test] of Object.entries(looks))
      if (!(k in T) && test()) mark(k);
    for (const [k, test] of Object.entries(shows)) {
      const on = test();
      if (on && !was[k]) (T[k + "At"] ||= []).push(now());
      was[k] = on;
    }
    requestAnimationFrame(look);
  };
  requestAnimationFrame(look);
};

/** Every document's marks, by what draws there: "page", or the app whose panel the frame is ("chat", "sidebar", ...). */
async function marks(page) {
  const out = {};
  for (const f of page.frames()) {
    let name = "page";
    if (f !== page.mainFrame()) {
      const el = await f.frameElement().catch(() => null);
      name = el
        ? await el
            .evaluate((e) => {
              const p = e.closest(".app-pane");
              return (p && p.dataset.app) || "?";
            })
            .catch(() => "?")
        : "?";
      if (/[?&]popup=/.test(f.url())) name += ".popup";
    }
    const T = await f.evaluate(() => window.__T).catch(() => null);
    if (T) out[name] = T;
  }
  return out;
}
const t0Of = (page) => page.evaluate(() => performance.timeOrigin);
async function until(page, holds, ms = 15000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (holds(await marks(page))) return;
    await page.waitForTimeout(20);
  }
  throw new Error("timed out");
}
/** The latest press anywhere, and the first time after it that `app`'s `what` showed. */
async function opened(page, app, what) {
  for (let i = 0; i < 750; i++) {
    const m = await marks(page);
    const presses = Object.values(m).flatMap((T) => T.presses || []);
    const pressed = Math.max(...presses);
    const at = ((m[app] || {})[what + "At"] || []).find((t) => t > pressed);
    if (at) return at - pressed;
    await page.waitForTimeout(20);
  }
  throw new Error(`${app}: ${what} never shown`);
}

/** Till LAUNCH_AT ms from the navigation (`drawn`: now) -- when the first opening is pressed. */
async function waitTill(page, t0) {
  if (LAUNCH_AT === "drawn") return;
  const wait = Number(LAUNCH_AT) - (Date.now() - t0);
  if (wait > 0) await page.waitForTimeout(wait);
}

const kept = {};
async function load(url, query, asks) {
  const context = await browser.newContext({
    viewport: { width: 1300, height: 900 },
    ...(kept[url] ? { storageState: kept[url] } : {}),
  });
  await context.addInitScript(WATCH, asks);
  const page = await context.newPage();
  await page.goto(url + query);
  return { context, page };
}

async function round(url, asks) {
  const got = {};
  // the page as it loads (its own list, a checkout before step 11's switch; the Sidebar's frame, since): its first draws
  {
    const { context, page } = await load(url, "", asks);
    try {
      await until(
        page,
        (m) => (m.page?.rows || m.sidebar?.rows) && m.chat?.chat,
      );
      const t0 = await t0Of(page);
      await page.waitForTimeout(600);
      const m = await marks(page);
      got.tab = m.page.tab - t0;
      if (m.page.rows) got.pageRows = m.page.rows - t0;
      if (m.sidebar?.rows) got.sidebarPlain = m.sidebar.rows - t0;
      got.chatPlain = m.chat.chat - t0;
      kept[url] ??= await context.storageState();
    } finally {
      await context.close();
    }
  }
  // the page with the Sidebar's list: the first draws, then each panel's first opening
  const { context, page } = await load(url, "?sidebar", asks);
  try {
    await until(page, (m) => m.sidebar?.rows && m.chat?.chat);
    const t0 = await t0Of(page);
    await waitTill(page, t0);
    await page.locator(".lay-tab-add").click();
    got.launcher = await opened(page, "launcher", "launcher");
    await page.waitForTimeout(800); // (every panel connected by now: their moments read below)
    const m = await marks(page);
    got.tabSide = m.page.tab - t0;
    got.sidebar = m.sidebar.rows - t0;
    got.chat = m.chat.chat - t0;
    for (const [app, T] of Object.entries(m)) {
      if (app === "page" || app.endsWith(".popup")) continue;
      got[`made.${app}`] = T.made - t0;
      if (T.connected) got[`conn.${app}`] = T.connected - t0;
    }
    await page.locator(".lay-tabs:visible .lay-tab").first().click(); // (the tab of the actor shown again)
    await page.waitForTimeout(300);
    await page.locator("#top-full .lb-full").click();
    got.monitor = await opened(page, "monitor", "monitor");
    await page.keyboard.press("Escape");
    await page.waitForTimeout(300);
    await page.locator("#about-btn").click();
    await page.locator("#open-settings").click();
    got.settings = await opened(page, "settings", "settings");
  } finally {
    await context.close();
  }
  return got;
}

const names = Object.keys(SIDES);
const asks = await latestAsks(SIDES[names[0]]);
const runs = Object.fromEntries(names.map((n) => [n, []]));
for (const n of names)
  await round(SIDES[n], asks).catch((e) =>
    console.error(`${n} warm-up: ${e.message}`),
  ); // (warmed)
for (let i = 0; i < ROUNDS; i++) {
  const order = i % 2 ? [...names].reverse() : names;
  for (const n of order) {
    try {
      runs[n].push(await round(SIDES[n], asks));
    } catch (e) {
      console.error(
        `${n} round ${i}: ${e.message.split("\n").slice(0, 3).join(" | ")}`,
      );
    }
  }
  process.stderr.write(`round ${i + 1}/${ROUNDS}\n`);
}
await browser.close();
const quantile = (a, q) =>
  [...a].sort((x, y) => x - y)[
    Math.min(a.length - 1, Math.floor(a.length * q))
  ];
const summary = {};
for (const n of names)
  for (const k of [...new Set(runs[n].flatMap((r) => Object.keys(r)))]) {
    const xs = runs[n]
      .map((r) => r[k])
      .filter((x) => typeof x === "number" && !Number.isNaN(x));
    (summary[k] ||= {})[n] = {
      median: +quantile(xs, 0.5).toFixed(1),
      p90: +quantile(xs, 0.9).toFixed(1),
      n: xs.length,
    };
  }
fs.writeFileSync(
  OUT,
  JSON.stringify(
    { engine: ENGINE, launchAt: LAUNCH_AT, summary, runs },
    null,
    1,
  ),
);
const w = Math.max(...Object.keys(summary).map((k) => k.length));
console.log(`${"".padEnd(w)}  ${names.map((n) => n.padStart(16)).join("")}`);
for (const [k, v] of Object.entries(summary))
  console.log(
    `${k.padEnd(w)}  ${names.map((n) => (v[n] ? `${v[n].median} (${v[n].p90})` : "-").padStart(16)).join("")}`,
  );
