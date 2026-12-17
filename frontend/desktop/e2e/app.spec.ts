// The app end to end: its window shows this home's platform (a running one, or one it starts and leaves running), and
// says so when the port is someone else's; links leave for the user's browser unless they are the platform's own.
// Playwright drives Electron through a debugging port: in tests only, never in the app (frontend/desktop/DESIGN.md, "Rules").
import { _electron as electron, expect, test, type ElectronApplication } from "@playwright/test";
import { spawn, execFileSync, type ChildProcess } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import net from "node:net";
import type { AddressInfo } from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { appsEnv } from "./apps.ts";
import { platformShown, sidebar } from "./page.ts";
import { portsOf } from "./ports.ts";

const DESKTOP = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const REPO = path.resolve(DESKTOP, "..", ".."); // the repository: this folder is its frontend/desktop/
const PYTHON = process.env.LIGHTHOUSE_PYTHON || "";
test.skip(!PYTHON, "LIGHTHOUSE_PYTHON (a Python with ag's platform packages) is needed to run real platforms");

// A short home path: ag's notification socket in it must fit macOS's ~104-byte limit.
let scratch = "";
let bin = "";
test.beforeAll(() => {
  scratch = mkdtempSync("/tmp/agd-");
  bin = path.join(scratch, "bin");
  mkdirSync(bin);
  // `lighthouse`, as this checkout's (the server's main), and `ag`, as installed beside it, on this Python
  for (const [name, module] of [["lighthouse", "lighthouse.cli.platform"], ["ag", "lighthouse.cli"]]) {
    writeFileSync(path.join(bin, name), `#!/bin/sh\nPYTHONPATH="${REPO}" exec "${PYTHON}" -m ${module} "$@"\n`);
    chmodSync(path.join(bin, name), 0o755);
  }
});
test.afterAll(() => rmSync(scratch, { recursive: true, force: true }));

const ports = portsOf("app");

/** A new home, its apps' panels on the spec's ports. */
function newHome(): string {
  const home = mkdtempSync(path.join(scratch, "h"));
  ports.keepApps(home);
  return home;
}

/** The environment the app and its platforms run in: this checkout's `lighthouse` first on the PATH, no outer ag session's. */
function env(): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(process.env)) if (v !== undefined) out[k] = v;
  for (const k of ["LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_STUB_HARNESS", "ANTHROPIC_BASE_URL"]) delete out[k];
  out.LIGHTHOUSE_DAEMON_STOPS_WITH_PLATFORM = "1"; // its agent daemon stopped with the test's platform
  Object.assign(out, appsEnv()); // no index of apps (e2e/apps.ts)
  out.PATH = `${bin}${path.delimiter}${out.PATH}`;
  return out;
}

const answers = (port: number) =>
  new Promise<string | null>((resolve) => {
    http
      .get(`http://127.0.0.1:${port}/api/home`, (res) => {
        let body = "";
        res.on("data", (c) => (body += c));
        res.on("end", () => resolve((JSON.parse(body) as { home?: string }).home ?? null));
      })
      .on("error", () => resolve(null));
  });

async function until(check: () => Promise<boolean>, ms = 90_000): Promise<void> {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await check()) return;
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error("timed out");
}

/** Whether something listens on `port`. */
const listening = (port: number) =>
  new Promise<boolean>((resolve) => {
    const c = net.connect(port, "127.0.0.1");
    c.once("connect", () => (c.destroy(), resolve(true)));
    c.once("error", () => resolve(false));
  });

/** The platform listening on `port` stopped, and gone (its apps' ports free again for the next test's). */
async function stopListener(port: number): Promise<void> {
  const pids = execFileSync("lsof", ["-t", `-iTCP:${port}`, "-sTCP:LISTEN"], { encoding: "utf8" }).split(/\s+/);
  for (const pid of pids.filter(Boolean)) process.kill(Number(pid));
  await until(async () => !(await listening(port)), 30_000);
}

async function launch(home: string, port: number): Promise<ElectronApplication> {
  return electron.launch({ args: [DESKTOP, "--home", home, "--port", String(port)], env: env() });
}

/** The app's window shown again as its note's "Try again" shows it (main.ts's `show`: its note, "Starting the
 * platform…", then the platform's page once it is found) -> each page it went to, and the one it shows once its loads
 * have settled. */
const shownAgain = (app: ElectronApplication) =>
  app.evaluate(async ({ BrowserWindow }) => {
    const wc = BrowserWindow.getAllWindows()[0].webContents;
    const went: string[] = [];
    let last = Date.now();
    const navigated = (_e: unknown, url: string) => {
      const text = (u: string) =>
        decodeURIComponent(u.slice(u.indexOf(",") + 1)).replace(/<(style|title)>[\s\S]*?<\/\1>|<[^>]*>/g, " ");
      went.push(url.startsWith("data:") ? text(url).replace(/\s+/g, " ").trim() : url); // (a note: its words)
      last = Date.now();
    };
    wc.on("did-navigate", navigated);
    wc.emit("will-navigate", { preventDefault() {} }, "ag-retry:"); // (as the note's link, clicked)
    const end = Date.now() + 20_000;
    while (Date.now() < end && (!went.length || wc.isLoading() || Date.now() - last < 700))
      await new Promise((r) => setTimeout(r, 50));
    wc.off("did-navigate", navigated);
    return { went, now: wc.getURL() };
  });

// The home's platform running: found at once, as the app's own "Starting the platform…" note still loads. Electron takes
// a load cut off by another for the other's failing too, or its finishing for the other's: the platform's page, loaded
// over the note before it was done, showed the note's cut-off load as its own error ("(-3) loading 'data:…'", "Try
// again") in its place -- or left the note there, its own load said done. So the note loads first (src/shown.ts; its
// test/shown.test.ts plays the race itself). The window opened on it, then shown again as "Try again" shows it, the
// platform found at once each time: the note, then its page.
test("shows the home's running platform, found at once: at the start, and each time it is shown again", async () => {
  const home = newHome();
  const port = await ports.platform(0);
  const url = `http://127.0.0.1:${port}/`;
  const server: ChildProcess = spawn(PYTHON, ["-m", "lighthouse.testing.serve", "--home", home, "--as-is", "--port", String(port)], {
    cwd: REPO,
    env: env(),
    stdio: "ignore",
  });
  try {
    await until(async () => (await answers(port)) === home);
    const app = await launch(home, port);
    try {
      const page = await app.firstWindow();
      await platformShown(page, port);
      for (let i = 0; i < 6; i++) {
        const again = await shownAgain(app);
        expect(again.now, `shown again (${i + 1}): ${JSON.stringify(again.went)}`).toBe(url);
        expect(again.went).toEqual(["Starting the platform…", url]);
      }
      await platformShown(page, port);
    } finally {
      await app.close();
    }
    expect(await answers(port)).toBe(home); // the platform the app found isn't the app's to stop
  } finally {
    const gone = new Promise((r) => server.once("exit", r));
    server.kill();
    await gone;
  }
});

test("starts the platform when none runs, and leaves it running when the app quits", async () => {
  const home = newHome();
  const port = await ports.platform(1);
  const app = await launch(home, port);
  try {
    const page = await app.firstWindow();
    await platformShown(page, port, 120_000);
    await expect(sidebar(page).getByRole("button", { name: "New folder" })).toBeVisible();
    await app.close();
    expect(await answers(port)).toBe(home);
  } finally {
    await stopListener(port);
  }
});

test("says so when the port is another home's platform's", async () => {
  const other = http.createServer((_q, s) => s.end(JSON.stringify({ home: "/somewhere/else" })));
  await new Promise<void>((r) => other.listen(ports.site || 0, "127.0.0.1", r));
  const port = (other.address() as AddressInfo).port;
  const app = await launch(newHome(), port);
  try {
    const page = await app.firstWindow();
    await expect(page.getByText(`Port ${port} is taken by the platform of another home (/somewhere/else)`)).toBeVisible();
    await expect(page.getByText("Try again")).toBeVisible();
  } finally {
    await app.close();
    other.close();
  }
});

// (29.6: a web page is handed to the page, for its Browser -- none installed here: sent back, for the user's browser)
test("links: the platform's own open in the app, others in the user's browser", async () => {
  const home = newHome();
  const port = await ports.platform(3);
  const app = await launch(home, port);
  try {
    const page = await app.firstWindow();
    await platformShown(page, port, 120_000);
    await app.evaluate(({ shell }) => {
      const opened: string[] = [];
      (globalThis as { opened?: string[] }).opened = opened;
      shell.openExternal = async (url: string) => void opened.push(url);
    });
    await page.evaluate(() => window.open("https://example.com/elsewhere"));
    await expect.poll(() => app.evaluate(() => (globalThis as { opened?: string[] }).opened)).toEqual([
      "https://example.com/elsewhere",
    ]);
    const second = app.waitForEvent("window");
    await page.evaluate((url) => window.open(url), `http://127.0.0.1:${port}/api/home`);
    expect((await second).url()).toBe(`http://127.0.0.1:${port}/api/home`);
  } finally {
    await app.close();
    await stopListener(port);
  }
});
