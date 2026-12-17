// chat_speed.py's driver: the platform's page in Chrome, its agent pane drawn by the page itself (a checkout before step
// 4c) or by Chat's panel in a frame of its own (after: every agent pane, #pane-here's) -- found as the page is loaded;
// its list of actors the Sidebar's frame since the list is an app (the page's own #agents before). Each measure
// taken where the pane draws -- the page, or Chat's frame -- on a clock both share (performance.timeOrigin + now: the
// same moment in either document): an init script, run in every frame, wraps WebSocket (a frame of the page's stream,
// /api/ws, its own connection and the panel's, /_lighthouse/ws, timed as it goes out or comes in) and notes each moment the
// pane's conversation is drawn for an actor (its #chat-list's data-sig, its latest turn there, nothing loading); what
// the stand-in harness read and the group's log kept, as they say it. Run from a checkout's frontend/compositor (its
// Playwright).
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const { chromium } = createRequire(path.join(process.cwd(), "package.json"))(
  "@playwright/test",
);
const {
  DASH,
  SID,
  SID2,
  ACTORS,
  OUT,
  WHICH,
  AGENTS,
  PROBE_GOT,
  PYTHON,
  ASK,
  LIGHTHOUSE_HOME,
} = process.env;
const { DatabaseSync } = await import("node:sqlite");
const [A, B] = ACTORS.split(",");
const ROUNDS = Number(process.env.ROUNDS || 7);
const key = (c) => `g\u0000${c}`;

const browser = await chromium.launch({ channel: "chrome" });
const context = await browser.newContext({
  viewport: { width: 1400, height: 900 },
});
await context.addInitScript(() => {
  const now = () => performance.timeOrigin + performance.now();
  window.__now = now;
  const frames = (window.__frames = []);
  const Orig = window.WebSocket;
  window.WebSocket = class extends Orig {
    constructor(...args) {
      super(...args);
      this.addEventListener("message", (e) => {
        if (typeof e.data === "string")
          frames.push({ at: now(), dir: "in", data: e.data });
      });
    }
    send(d) {
      if (typeof d === "string")
        frames.push({ at: now(), dir: "out", data: d });
      return super.send(d);
    }
  };
  // each moment the pane's conversation is drawn for another actor (or for the first time)
  const drawn = (window.__drawn = []);
  let was = null;
  const look = () => {
    const main = document.querySelector("#main");
    const f = main && main.querySelector("#chat-list.files");
    const k =
      f &&
      f.querySelector(".fl-turn.on, .fl-hello") &&
      !main.textContent.includes("Loading…")
        ? decodeURIComponent(f.dataset.sig || "")
        : null;
    if (k !== was) {
      was = k;
      if (k) drawn.push({ key: k, at: now() });
    }
    requestAnimationFrame(look);
  };
  requestAnimationFrame(look);
});
const page = await context.newPage();

/** The Sidebar's frame: the list of actors, since it is an app (lighthouse/testing/e2e/sidebar.ts's SIDEBAR). */
const SIDEBAR = "#slot-side > .app-pane[data-app=sidebar] > iframe";
/** Where the list is: the Sidebar's frame, else the page (a checkout before the list was an app). */
const list = async () => {
  await page
    .locator(`${SIDEBAR}, #agents`)
    .first()
    .waitFor({ state: "attached" });
  return (await page.locator(SIDEBAR).count())
    ? page.frameLocator(SIDEBAR)
    : page;
};
/** Where the pane draws: Chat's frame (its panel's, in the page's own pane), else the page (a checkout before 4c). */
async function where() {
  const frame = page.locator("#pane-here iframe.app-frame").first();
  const chat = (await frame.count())
    ? await (await frame.elementHandle()).contentFrame()
    : null;
  return chat || page.mainFrame();
}
/** When the pane was drawn for actor `k` (any, null) after `t0`, waited for: its moment, or null. */
async function drawnAfter(k, t0) {
  const end = Date.now() + 20000;
  for (;;) {
    const ctx = await where().catch(() => null);
    const got = ctx
      ? await ctx
          .evaluate(
            ([k, t0]) =>
              window.__drawn.find(
                (d) => d.at >= t0 && (k === null || d.key === k),
              ),
            [k, t0],
          )
          .catch(() => null)
      : null;
    if (got) return got.at;
    if (Date.now() > end) return null;
    await new Promise((r) => setTimeout(r, 5));
  }
}

async function load() {
  await page.goto(DASH);
  const at = await drawnAfter(null, 0);
  const origin = await page.evaluate(() => performance.timeOrigin);
  return at === null ? null : at - origin;
}

const results = {
  firstOpen: [],
  switchNew: [],
  switchKept: [],
  sentShown: [],
  sentInView: [],
  sentHad: [],
  sentKept: [],
  esc: [],
  escRefused: [],
  answered: [],
  answerHad: [],
  answerKept: [],
  answerRefused: [],
  typing: [],
  shortcut: [],
  focusPress: [],
  focusShown: [],
};

/** When (epoch ms) the home's log stored the platform's own event of `type` whose payload holds `word` -- ag's time of
 * it, `inserted_at` -- waited for 10 s at most; null then. (The home's log.db since step 21; a checkout before: the
 * context.db of the home, or of its group.) */
async function keptAt(type, word) {
  const file = [
    "log.db",
    "context.db",
    path.join("gatherers", "g", "context.db"),
  ]
    .map((f) => path.join(LIGHTHOUSE_HOME, f))
    .find((f) => fs.existsSync(f));
  if (!file) return null;
  const end = Date.now() + 10000;
  while (Date.now() < end) {
    const db = new DatabaseSync(file, { readOnly: true });
    try {
      const row = db
        .prepare(
          "SELECT e.inserted_at AS at FROM events e JOIN event_types t ON t.event_type_id = " +
            "e.event_type_id WHERE t.name = ? AND e.payload_json LIKE ? ORDER BY e.row_id LIMIT 1",
        )
        .get(type, `%${word}%`);
      if (row) return Date.parse(row.at);
    } catch {
      // (written meanwhile: looked at again)
    } finally {
      db.close();
    }
    await new Promise((r) => setTimeout(r, 10));
  }
  return null;
}

/** When (epoch ms) the stand-in harness first read what `holds` takes, at or after `since` (epoch ms): its
 * terminal_speed_ag.py writes each read to PROBE_GOT. Waited for 10 s at most; null then. */
async function hadAt(since, holds) {
  const end = Date.now() + 10000;
  while (Date.now() < end) {
    const lines = fs.existsSync(PROBE_GOT)
      ? fs.readFileSync(PROBE_GOT, "utf8").split("\n").filter(Boolean)
      : [];
    for (const line of lines) {
      const got = JSON.parse(line);
      if (got.at * 1000 >= since && holds(got.got)) return got.at * 1000;
    }
    await new Promise((r) => setTimeout(r, 20));
  }
  return null;
}
const ask = (how, call) =>
  execFileSync(PYTHON, [ASK, how, "g", SID, call], {
    env: process.env,
    stdio: "inherit",
  });
/** Actor `c`'s row in the list (its data-key: its group and channel). */
const rowOf = async (c) =>
  (await list()).locator(`#agents [data-key="g/${c}"]`).first();
/** A click on actor `c`'s row, at a moment noted (in the list's document: the clock is the same) -> that moment. */
async function pick(c) {
  return (await rowOf(c)).evaluate((n) => {
    const t0 = window.__now();
    (n.querySelector(".a-main") || n).click();
    return t0;
  });
}

for (let i = 0; i < ROUNDS; i++) {
  const r = results;
  r.firstOpen.push(await load());
  await page.waitForTimeout(800);
  const shownAt = await (
    await where()
  ).evaluate(() => window.__drawn.at(-1)?.key || "");
  const steps = [
    [A, shownAt === key(A) ? r.switchKept : r.switchNew],
    [B, shownAt === key(B) ? r.switchKept : r.switchNew],
    [A, r.switchKept],
    [B, r.switchKept],
  ];
  for (const [c, list] of steps) {
    const t0 = await pick(c);
    const at = await drawnAfter(key(c), t0);
    list.push(at === null ? null : at - t0);
    await page.waitForTimeout(500);
  }
  // a message sent to the session of its own (its terminal open): Enter to it drawn, and to the server's view having it
  const t0 = await pick(SID);
  await drawnAfter(key(SID), t0);
  await page.waitForTimeout(500);
  const ctx = await where();
  const word = `probe-${Date.now()}-${i}`;
  await ctx.locator("#composer-text").fill(word);
  const sent = await ctx.evaluate(async (word) => {
    const box = document.querySelector("#composer-text");
    const t0 = window.__now();
    box.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "Enter",
        bubbles: true,
        cancelable: true,
      }),
    );
    let shown = null,
      inView = null;
    for (;;) {
      const now = window.__now();
      if (
        shown === null &&
        document.querySelector("#main .fl-talk")?.textContent.includes(word)
      )
        shown = now - t0;
      if (inView === null) {
        const f = window.__frames.find(
          (x) => x.dir === "in" && x.at >= t0 && x.data.includes(word),
        );
        if (f) inView = f.at - t0;
      }
      if ((shown !== null && inView !== null) || now - t0 > 15000) break;
      await new Promise((r) => requestAnimationFrame(r));
    }
    return { shown, inView, epoch: t0 };
  }, word);
  r.sentShown.push(sent.shown);
  r.sentInView.push(sent.inView);
  const had = await hadAt(sent.epoch - 1, (got) => got.includes(word)); // in its terminal: the harness has it
  r.sentHad.push(had === null ? null : had - sent.epoch);
  const kept = await keptAt("chat_sent", word); // its chat_sent in the group's log
  r.sentKept.push(kept === null ? null : kept - sent.epoch);
  await page.waitForTimeout(300);
  // Esc, the actor at work as the page has it (a message just sent into its terminal): the key to the platform's answer
  const word2 = `esc-${Date.now()}-${i}`;
  await ctx.locator("#composer-text").fill(word2);
  const esc = await ctx.evaluate(async (word) => {
    const box = document.querySelector("#composer-text");
    box.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "Enter",
        bubbles: true,
        cancelable: true,
      }),
    );
    await new Promise((r) => setTimeout(r, 30));
    const t0 = window.__now();
    document.activeElement.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "Escape",
        bubbles: true,
        cancelable: true,
      }),
    );
    for (;;) {
      const out = window.__frames.find(
        (x) =>
          x.dir === "out" &&
          x.at >= t0 &&
          x.data.includes('"agents.interrupt"'),
      );
      if (out) {
        const id = JSON.parse(out.data).id;
        const back = window.__frames.find(
          (x) =>
            x.dir === "in" &&
            x.at >= out.at &&
            x.data.startsWith(`{"reply":${id},`),
        );
        if (back)
          return { ms: back.at - t0, refused: back.data.includes('"error"') };
      }
      if (window.__now() - t0 > 5000) return null;
      await new Promise((r) => setTimeout(r, 1));
    }
  }, word2);
  r.esc.push(esc ? esc.ms : null);
  r.escRefused.push(esc ? esc.refused : null);
  await page.waitForTimeout(1200);
  // a question its turn waits on (as Claude Code's hook records one: chat_speed_ask.py), answered as Chat answers it --
  // agents.answer, on the page's own connection -- to the platform's answer, and to the harness having the option's
  // key typed
  const call = `probe-q-${Date.now()}-${i}`;
  ask("ask", call);
  const asking = await page.evaluate(
    async ({ sid, call }) => {
      const end = performance.now() + 10000;
      while (performance.now() < end) {
        const st = await window.agPage.lighthouse.system.agents.state(sid);
        if (
          st &&
          st.asking &&
          (st.asking.id === call || st.asking.call === call)
        )
          return true;
        await new Promise((r) => setTimeout(r, 50));
      }
      return false;
    },
    { sid: SID, call },
  );
  let answer = null;
  if (asking) {
    answer = await page.evaluate(
      async ({ sid, call }) => {
        const t0 = window.__now();
        let refused = false;
        try {
          await window.agPage.lighthouse.system.agents.answer(sid, call, {
            answers: [{ options: [0] }],
          });
        } catch {
          refused = true;
        }
        return { ms: window.__now() - t0, epoch: t0, refused };
      },
      { sid: SID, call },
    );
  }
  const keyed =
    answer && !answer.refused
      ? await hadAt(answer.epoch - 1, (got) => got === "1")
      : null;
  r.answered.push(answer ? answer.ms : null);
  r.answerRefused.push(answer ? answer.refused : null);
  r.answerHad.push(keyed === null ? null : keyed - answer.epoch);
  const given =
    answer && !answer.refused ? await keptAt("answer_given", call) : null; // its answer_given kept
  r.answerKept.push(given === null ? null : given - answer.epoch);
  ask("settle", call);
  await page.waitForTimeout(1200);
  // typing in the message box, as the browser types it (real keys): each key's press to the frame that shows it
  // (its event's time to the next frame after its input event, where the box is)
  await ctx.locator("#composer-text").fill("");
  await ctx.locator("#composer-text").focus();
  await ctx.evaluate(() => {
    const box = document.querySelector("#composer-text");
    window.__typed = [];
    let t0 = null;
    box.addEventListener("keydown", (e) => (t0 = e.timeStamp), true);
    box.addEventListener("input", () => {
      const from = t0;
      requestAnimationFrame(() =>
        setTimeout(() => window.__typed.push(performance.now() - from), 0),
      );
    });
  });
  await page.keyboard.type("the quick brown fox jumps", { delay: 40 });
  await page.waitForTimeout(200);
  r.typing.push(...(await ctx.evaluate(() => window.__typed)));
  await ctx.locator("#composer-text").fill("");
  // a global shortcut typed in the message box (⌃T: a new screen tab, a Mac's): the press to the page's new tab shown
  if (process.platform === "darwin") {
    await ctx.locator("#composer-text").focus();
    const t0 = await page.evaluate(() => window.__now());
    await page.keyboard.press("Control+t");
    const t1 = await page
      .waitForFunction(
        () =>
          !!document.querySelector(
            ".nt-page:not([hidden]), .new-tab:not([hidden]), " +
              // (the Launcher's frame: a new tab's page since step 9)
              ".work > .lay-empty.slotted:not([hidden]) > .app-pane[data-app=launcher]:not([hidden])",
          ) && window.__now(),
        null,
        {
          timeout: 5000,
          polling: "raf",
        },
      )
      .then((h) => h.jsonValue())
      .catch(() => null);
    r.shortcut.push(t1 ? t1 - t0 : null);
    await page.waitForTimeout(300);
    await page.keyboard.press("Control+w"); // (that tab closed again: the next round opens as this one did)
    await page.waitForTimeout(300);
  }
}

// MEMORY with four panes side by side (the two actors with a conversation, the session of its own and another), in a
// browser context of its own, the rounds' page closed: the renderers' resident memory (every renderer
// process of the browser's), and the JS heap of the page's process, after a garbage collection. And FOCUS across the
// frame: with another pane in focus, a press in the page's own pane's view to the page marking it focused (in a frame,
// the kit tells the page of the press).
await context.close();
let memory = null;
const cdpBrowser = await browser.newBrowserCDPSession();
const renderersMB = async () => {
  const procs = (await cdpBrowser.send("SystemInfo.getProcessInfo"))
    .processInfo;
  const pids = procs.filter((x) => x.type === "renderer").map((x) => x.id);
  if (!pids.length) return null;
  const kb = execFileSync("ps", ["-o", "rss=", "-p", pids.join(",")], {
    encoding: "utf8",
  })
    .trim()
    .split(/\s+/)
    .reduce((a, b) => a + Number(b), 0);
  return +(kb / 1024).toFixed(1);
};
{
  const ctx2 = await browser.newContext({
    viewport: { width: 1600, height: 900 },
  });
  await ctx2.addInitScript(() => {
    window.__now = () => performance.timeOrigin + performance.now();
  });
  const p2 = await ctx2.newPage();
  await p2.goto(DASH);
  await p2
    .locator(`${SIDEBAR}, #agents`)
    .first()
    .waitFor({ state: "attached" });
  const side = (await p2.locator(SIDEBAR).count())
    ? p2.frameLocator(SIDEBAR)
    : p2;
  await side.locator("#agents .agent").first().waitFor();
  const row = (c) => side.locator(`#agents .agent[data-key$="${c}"]`).first();
  await row(A).click();
  await p2.waitForTimeout(1500);
  const beside = process.platform === "darwin" ? "Meta" : "Control";
  for (const c of [B, SID, SID2]) {
    await row(c).click({ modifiers: [beside] });
    await p2.waitForTimeout(1500);
  }
  await p2.waitForTimeout(3000);
  const focus = [],
    focusShown = [];
  for (let k = 0; k < 6; k++) {
    const other = p2.locator("#panes > .pane:not(#pane-here)").last();
    const ob = await other.boundingBox();
    await p2.mouse.click(ob.x + ob.width / 2, ob.y + ob.height / 2);
    await p2.waitForTimeout(400);
    const hb = await p2.locator("#pane-here").boundingBox();
    // From the press itself (its event's time, in the frame it lands in) to the pane marked in focus: on the page
    // (focusPress: its #pane-here's class) and as the reader sees it, drawn by Chat's panel in the pane's frame
    // (focusShown: the frame's own #pane-here) -- each as its document changed it, not through the driver's round trip.
    const inFrame = await (
      await p2.locator("#pane-here iframe.app-frame").elementHandle()
    )?.contentFrame();
    const watch = (where, press) =>
      where.evaluate((press) => {
        const w = window;
        w.__mark = { press: null, marked: null };
        const el = document.querySelector("#pane-here");
        if (press)
          addEventListener(
            "pointerdown",
            (ev) => {
              w.__mark.press ??= performance.timeOrigin + ev.timeStamp;
            },
            { capture: true, once: true },
          );
        const mo = new MutationObserver(() => {
          if (el.classList.contains("focused") && w.__mark.marked === null) {
            w.__mark.marked = w.__now();
            mo.disconnect();
          }
        });
        mo.observe(el, { attributes: true, attributeFilter: ["class"] });
      }, press);
    const mark = (where) =>
      where
        .waitForFunction(
          () => window.__mark.marked !== null && window.__mark,
          null,
          {
            timeout: 5000,
          },
        )
        .then((h) => h.jsonValue())
        .catch(() => null);
    await watch(p2, false);
    if (inFrame) await watch(inFrame, true);
    await p2.mouse.click(hb.x + hb.width / 2, hb.y + hb.height / 2);
    const [onPage, shown] = await Promise.all([
      mark(p2),
      inFrame ? mark(inFrame) : null,
    ]);
    const press = shown?.press ?? null;
    focus.push(press && onPage ? onPage.marked - press : null);
    focusShown.push(press && shown ? shown.marked - press : null);
    await p2.waitForTimeout(300);
  }
  results.focusPress.push(...focus);
  results.focusShown.push(...focusShown);
  const s2 = await ctx2.newCDPSession(p2);
  await s2.send("Performance.enable");
  await s2.send("HeapProfiler.collectGarbage");
  await p2.waitForTimeout(1000);
  const metrics = Object.fromEntries(
    (
      (await s2.send("Performance.getMetrics").catch(() => ({ metrics: [] })))
        .metrics || []
    ).map((m) => [m.name, m.value]),
  );
  memory = {
    panes: await p2.locator("#panes > .pane").count(),
    rendererRssMB: await renderersMB(),
    jsHeapUsedMB: metrics.JSHeapUsedSize
      ? +(metrics.JSHeapUsedSize / 1048576).toFixed(1)
      : null,
    documents: metrics.Documents ?? null,
    frames: metrics.Frames ?? null,
    nodes: metrics.Nodes ?? null,
  };
  await ctx2.close();
}

const stat = (xs) => {
  const v = xs.filter((x) => typeof x === "number").sort((a, b) => a - b);
  return v.length
    ? {
        n: v.length,
        median: +v[Math.floor(v.length / 2)].toFixed(1),
        p90: +v[Math.min(v.length - 1, Math.floor(v.length * 0.9))].toFixed(1),
        max: +v[v.length - 1].toFixed(1),
      }
    : null;
};
const count = (xs) => xs.filter((x) => x === true).length; // of the refusals: how many
const summary = Object.fromEntries(
  Object.entries(results).map(([k, v]) => [
    k,
    k.endsWith("Refused") ? count(v) : stat(v),
  ]),
);
fs.writeFileSync(
  OUT,
  JSON.stringify(
    { which: WHICH, agents: AGENTS, summary, memory, results },
    null,
    1,
  ),
);
console.log(JSON.stringify({ summary, memory }, null, 1));
await browser.close();
