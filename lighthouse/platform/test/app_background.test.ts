// An app kept running in the background (apps/background.ts; settings.ts's `background`; schedules.ts): the reader's
// choice kept, its schedules run with none of its instances open, stopped and started again from the Dock.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { parseManifest as parsed, type Manifest } from "@lighthouse/protocol";
import { parse as parseToml } from "smol-toml";
import type { Apps } from "../src/apps/apps.ts";
import { backgroundOf, lastClosed, reopened, setBackground } from "../src/apps/background.ts";
import { Hosted } from "../src/apps/hosted.ts";
import { Schedules } from "../src/apps/schedules.ts";
import { Settings } from "../src/apps/settings.ts";
import type { Instance } from "../src/interfaces/apps.ts";
import { AppError } from "../src/interfaces/dispatch.ts";

const TMP = fs.realpathSync(process.env.TMPDIR || os.tmpdir());
const parseManifest = (text: string): Manifest => parsed(parseToml(text));
const KEPT = `name = "p"\nlabel = "P"\n[backend]\ncommand = ["x"]\n[[schedules]]\nname = "tick"\nevery = "1m"\n`;

/** As much of the apps' host as background.ts reads: app "p" found, the instances open, what it was told. */
function hostOf(home: string, connected = false) {
  const h = new Hosted(parseManifest(KEPT));
  const said = { listed: 0, apps: 0, stopped: 0, closed: [] as string[] };
  const open: { app: string; id: string }[] = [];
  const up = () => ({ stop: async () => void said.stopped++ }) as unknown as Hosted["app"];
  const host = {
    o: { installed: { connected: connected ? { holds: () => true } : undefined } },
    settings: new Settings(path.join(home, "app_settings.json")),
    hostedApps: new Map([["p", h]]),
    need: () => h,
    places: { all: () => open },
    lighthouses: null,
    appsChanged: () => void said.apps++,
    background: {
      listed: () => void said.listed++,
      closeAll: async (name: string) => {
        said.closed.push(name);
        open.length = 0;
      },
    },
  } as unknown as Apps;
  return { host, h, said, open, up };
}

describe("an app kept running in the background", () => {
  it("an app kept running in the background runs its schedules with none of its instances open", async () => {
    const home = fs.mkdtempSync(path.join(TMP, "gx-sched-"));
    const m = parseManifest(
      `name = "p"\nlabel = "P"\n[backend]\ncommand = ["x"]\n[[schedules]]\nname = "daily"\nat = ["09:00", "10:00"]\ntimezone = "UTC"\n`,
    );
    const settings = new Settings(path.join(home, "app_settings.json"));
    assert.equal(settings.background(m), "off");
    assert.equal(settings.background(parseManifest(`name = "q"\nlabel = "Q"\n`)), null, "no work of its own");
    const ran: number[] = [];
    const s = new Schedules({
      host: {
        apps: () => new Map([["p", m]]),
        openApps: () => new Set(),
        backgroundApps: () => new Set(settings.background(m) === "running" ? ["p"] : []),
        scheduled: async (_a, _s, due) => (ran.push(due), null),
        load: async () => {},
      },
      file: path.join(home, "s.json"),
      clock: () => 0,
      wait: true,
    });
    const day = Date.UTC(2026, 0, 5) / 1000;
    assert.deepEqual(await s.tick(day + 8 * 3600), []);
    assert.deepEqual(await s.tick(day + 9 * 3600 + 10), [], "not kept: waits for an instance");
    assert.equal(settings.chooseBackground(m, true), "running");
    assert.deepEqual(await s.tick(day + 9 * 3600 + 20), ["p/daily"]);
    assert.equal(settings.stopBackground(m, true), "stopped");
    assert.deepEqual(await s.tick(day + 10 * 3600 + 10), [], "stopped by the reader");
    assert.equal(settings.stopBackground(m, false), "running");
    assert.deepEqual(await s.tick(day + 10 * 3600 + 20), ["p/daily"]);
    assert.deepEqual(ran, [day + 9 * 3600, day + 10 * 3600]);
    settings.stopBackground(m, true);
    assert.equal(settings.chooseBackground(m, false), "off");
    assert.equal(settings.stopBackground(m, true), "off", "nothing to stop");
    assert.equal(settings.chooseBackground(m, true), "running", "chosen again: not left stopped");
    fs.rmSync(home, { recursive: true, force: true });
  });

  it("stopped from the Dock: every instance of its closed, its backend's process ended; opened again, it runs", async () => {
    const home = fs.mkdtempSync(path.join(TMP, "gx-bg-"));
    const { host, h, said, open, up } = hostOf(home);
    assert.equal(backgroundOf(host, h.manifest), "off");
    await assert.rejects(setBackground(host, "p", false), (e: AppError) => e.status === 409);
    host.settings.chooseBackground(h.manifest, true);

    h.app = up();
    open.push({ app: "p", id: "i1" }); // (in the background: its instance open, no panel shown)
    assert.deepEqual(await setBackground(host, "p", false), { background: "stopped" });
    assert.deepEqual(said.closed, ["p"]);
    assert.equal(open.length, 0);
    assert.equal(h.app, null);
    assert.equal(said.stopped, 1);
    assert.equal(h.stopping, null, "ended: the next need starts it afresh");
    assert.deepEqual(await setBackground(host, "p", false), { background: "stopped" });
    assert.equal(said.listed, 1, "stopped already: nothing told");

    reopened(host, "p");
    assert.equal(backgroundOf(host, h.manifest), "running");
    assert.equal(said.listed, 2);
    reopened(host, "p");
    assert.equal(said.listed, 2, "running already: nothing told");
    assert.deepEqual(await setBackground(host, "p", true), { background: "running" });
    fs.rmSync(home, { recursive: true, force: true });
  });

  it("an app that stops when closed: its process ended once its last instance has closed, not before", async () => {
    const home = fs.mkdtempSync(path.join(TMP, "gx-bg-"));
    const { host, h, said, open, up } = hostOf(home);
    const inst = (id: string) => ({ app: "p", id }) as unknown as Instance;
    const after = (t: NodeJS.Timeout | null) => new Promise<void>((ok) => (t ? setTimeout(ok, 30) : ok()));
    h.app = up();
    open.push({ app: "p", id: "i1" }, { app: "p", id: "i2" });
    assert.equal(lastClosed(host, inst("i1"), 0), null, "another still open");
    open.shift();
    open.length = 0; // (i2 closing: the last)
    open.push({ app: "p", id: "i3" });
    await after(lastClosed(host, inst("i2"), 0));
    assert.equal(said.stopped, 0, "one opened meanwhile: kept");
    open.length = 0;
    await after(lastClosed(host, inst("i3"), 0));
    assert.equal(said.stopped, 1);
    assert.equal(h.app, null);

    h.app = up();
    host.settings.chooseBackground(h.manifest, true);
    assert.equal(lastClosed(host, inst("i3"), 0), null, "kept running: never stopped by a close");
    fs.rmSync(home, { recursive: true, force: true });
  });

  it("an app that connected keeps its own time: nothing of it to keep", () => {
    const home = fs.mkdtempSync(path.join(TMP, "gx-bg-"));
    const { host, h } = hostOf(home, true);
    assert.equal(backgroundOf(host, h.manifest), null);
    fs.rmSync(home, { recursive: true, force: true });
  });
});
