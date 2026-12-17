// terminal_speed.py's driver: the platform's page in Chrome, the same terminal measured over the old routes and over
// the page's lighthouse. Run from frontend/compositor (its Playwright).
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

// Playwright as the page's tests have it (the compositor's node_modules: this runs from there)
const { chromium } = createRequire(path.join(process.cwd(), "package.json"))("@playwright/test");

const { DASH, SID, OUT } = process.env;
const browser = await chromium.launch({ channel: "chrome" });
const page = await browser.newPage();
await page.goto(DASH);
await page.waitForFunction(() => window.agPage && window.agPage.lighthouse && window.agPage.lighthouse.system);

const results = await page.evaluate(
  async ({ sid }) => {
    const enc = new TextEncoder(),
      dec = new TextDecoder();
    const median = (a) => [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)];
    const p95 = (a) => [...a].sort((x, y) => x - y)[Math.floor(a.length * 0.95)];
    /** A terminal followed one way: `send(text)` types, `wait(token)` -> when it shows (ms), `bytes` received. */
    function follower(kind) {
      let text = "",
        bytes = 0,
        waiters = [],
        resets = 0,
        first = null;
      const ready = new Promise((r) => (first = r));
      const took = (chunk) => {
        first();
        bytes += chunk.length;
        text = (text + dec.decode(chunk)).slice(-200000);
        for (const w of [...waiters])
          if (text.includes(w.token)) {
            waiters = waiters.filter((x) => x !== w);
            w.done(performance.now());
          }
      };
      let close, send;
      if (kind === "before") {
        const s = window.agPage.stream(`/api/terminal?session_id=${encodeURIComponent(sid)}`);
        s.addEventListener("out", (ev) => {
          const got = JSON.parse(ev.data);
          if (got.reset) resets++;
          took(Uint8Array.from(atob(got.data), (c) => c.charCodeAt(0)));
        });
        close = () => s.close();
        send = (t) =>
          fetch("/api/terminal/input", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_id: sid, data: t }),
          });
      } else {
        const g = window.agPage.lighthouse;
        const s = g.system.agents.terminal(sid, 0, 0, (item) => {
          if (item.reset) resets++;
          if (item.data) took(item.data);
        });
        close = () => s.close();
        send = (t) => g.system.agents.type(sid, enc.encode(t));
      }
      return {
        send,
        close,
        get bytes() {
          return bytes;
        },
        get resets() {
          return resets;
        },
        wait: (token) =>
          new Promise((done, fail) => {
            if (text.includes(token)) return done(performance.now());
            waiters.push({ token, done });
            setTimeout(() => fail(new Error(`${kind}: no ${token} in ${JSON.stringify(text.slice(-300))} (${bytes} bytes)`)), 30000);
          }),
        clear: () => {
          text = "";
        },
        ready,
      };
    }
    const out = {};
    for (const round of [1, 2, 3, 4, 5])
      for (const kind of ["after"]) { // ("before": the page's own routes, gone in step 15.0)
        const f = follower(kind);
        await f.ready; // what is kept, first
        await new Promise((r) => setTimeout(r, 300));
        f.clear();
        // keystroke to echo: one at a time, each its own token
        const echo = [];
        for (let i = 0; i < 60; i++) {
          const token = `${kind[0]}${round}k${i}`;
          const t0 = performance.now();
          void f.send(token);
          const t1 = await f.wait(`[got ${token}]`);
          if (i >= 10) echo.push(t1 - t0); // (the first ten: warming up)
        }
        // throughput: 8 MB printed, from the key that asks it to the last byte shown
        const n = 8 * 1024 * 1024;
        f.clear();
        const before = f.bytes;
        const t0 = performance.now();
        void f.send(`F${n}`);
        const t1 = await f.wait(`[done ${n}]`);
        const got = f.bytes - before;
        f.close();
        out[`${kind} ${round}`] = {
          echo_median_ms: +median(echo).toFixed(2),
          echo_p95_ms: +p95(echo).toFixed(2),
          throughput_MBps: +(got / 1048576 / ((t1 - t0) / 1000)).toFixed(1),
          bulk_ms: +(t1 - t0).toFixed(0),
          bulk_bytes: got,
          started_over: f.resets - 1, // (its first: what is kept)
        };
        await new Promise((r) => setTimeout(r, 500));
      }
    return out;
  },
  { sid: SID },
);
console.log(JSON.stringify(results, null, 1));
fs.writeFileSync(OUT, JSON.stringify(results, null, 1));
await browser.close();
