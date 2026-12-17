// (Step 32.1) A machine that is a Lighthouse client alone -- no home folder, a client's folder in LIGHTHOUSE_CLIENTS -- and
// the app: it opens the client's window onto its server (its page, from the address in its windows/<server>/ folder)
// and starts no home, makes no home folder, and keeps its own files in the clients' folder. The server's page here a
// stand-in: the app only loads it, as it loads a window's onto a server.
// Playwright drives Electron through a debugging port: in tests only, never in the app (frontend/desktop/DESIGN.md, "Rules").
import { _electron as electron, expect, test } from "@playwright/test";
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import net from "node:net";
import type { AddressInfo } from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { appsEnv } from "./apps.ts";

const DESKTOP = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

let scratch = "";
let server: http.Server;
let origin = "";
test.beforeAll(async () => {
  scratch = mkdtempSync("/tmp/agc-");
  server = http.createServer((req, res) => {
    if (req.url === "/" || req.url?.startsWith("/?"))
      return void res.writeHead(200, { "content-type": "text/html" }).end("<title>srv</title><p>the server's page</p>");
    res.writeHead(404).end();
  });
  await new Promise<void>((ok) => server.listen(0, "127.0.0.1", ok));
  origin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
test.afterAll(() => {
  server.close();
  rmSync(scratch, { recursive: true, force: true });
});

/** Whether something listens on `port`. */
const listening = (port: number) =>
  new Promise<boolean>((resolve) => {
    const c = net.connect(port, "127.0.0.1");
    c.once("connect", () => (c.destroy(), resolve(true)));
    c.once("error", () => resolve(false));
  });

test("a client's alone: the app opens its window onto its server and starts no home", async () => {
  const clients = path.join(scratch, "clients");
  const window = path.join(clients, "srv", "windows", "srv");
  mkdirSync(path.join(window, "run"), { recursive: true });
  writeFileSync(path.join(clients, "srv", "client.json"), JSON.stringify({ server: "srv", as: "mac1" }));
  writeFileSync(path.join(window, "run", "address.json"), JSON.stringify({ url: origin, pid: process.pid }));
  const home = path.join(scratch, "no-home");
  const port = 47391;
  const env: Record<string, string> = {};
  for (const [k, v] of Object.entries(process.env)) if (v !== undefined) env[k] = v;
  for (const k of ["LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_STUB_HARNESS", "ANTHROPIC_BASE_URL"]) delete env[k];
  Object.assign(env, appsEnv(), { LIGHTHOUSE_CLIENTS: clients });
  const app = await electron.launch({ args: [DESKTOP, "--home", home, "--port", String(port)], env });
  try {
    await expect
      .poll(() => app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().map((w) => w.getTitle())), {
        timeout: 30_000,
      })
      .toEqual(["Lighthouse · srv"]);
    const url = await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].webContents.getURL());
    expect(url).toBe(`${origin}/`);
    expect(existsSync(home)).toBe(false); // (no home folder made)
    expect(await listening(port)).toBe(false); // (no home's platform started)
    expect(existsSync(path.join(clients, "desktop"))).toBe(true); // (the app's own files in the clients' folder)
  } finally {
    await app.close();
  }
});
