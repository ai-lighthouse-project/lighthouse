// apps/ (step 28): the apps that connected -- an app's hello read and refused or kept (apps/connected.ts), the installed
// apps with these beside them, a connected app's backend its connection (apps/backends/dialed.ts), and a connection
// over a socket's whole messages (apps/backends/connection.ts's MessageEnds): the hellos, its instance opened, a call
// both ways, the app gone and a newer connection taking over.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { PROTOCOL, type Manifest } from "@lighthouse/protocol";
import { Connected, type AppsHost } from "../src/apps/connected.ts";
import type { AppPlaces, Instance } from "../src/interfaces/apps.ts";
import type { Transport } from "../src/interfaces/dispatch.ts";
import type { Found, InstalledApps } from "../src/interfaces/installer.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";

const TMP = fs.realpathSync(process.env.TMPDIR || os.tmpdir());

/** A connected app's app.toml, as its hello carries it. */
const MEMO = {
  name: "memo",
  label: "Memo",
  version: "1",
  description: "notes an agent keeps",
  instances: "one",
  lighthouse: "1.2",
  backend: { command: ["python", "-m", "memo"] },
  panel: { entry: "panel/index.html" },
  tools: [{ name: "add", description: "a line added", input_schema: { type: "object" } }],
};
const hello = (manifest: unknown = MEMO, more: Record<string, unknown> = {}) => ({
  hello: { protocol: "1.7", app: "memo", library: "test", manifest, ...more },
});

/** A socket as the gate's Sockets hand it: what is sent kept, waited for; closed with. */
class Fake implements Transport {
  sent: Record<string, unknown>[] = [];
  closedWith: number | null = null;
  private waiters: (() => void)[] = [];
  send(m: Record<string, unknown>): Promise<void> {
    this.sent.push(m);
    for (const w of this.waiters.splice(0)) w();
    return Promise.resolve();
  }
  close(code: number): void {
    this.closedWith = code;
  }
  async next(test: (m: Record<string, unknown>) => boolean): Promise<Record<string, unknown>> {
    for (;;) {
      const got = this.sent.find(test);
      if (got) return got;
      await new Promise<void>((ok) => this.waiters.push(ok));
    }
  }
}

/** The installer's apps: `names` installed, none first party. */
const installedOf = (names: string[]): InstalledApps => {
  const apps = new Map<string, Manifest>();
  for (const n of names) apps.set(n, { name: n, label: n, folder: `/apps/${n}` } as unknown as Manifest);
  const found = { apps, broken: new Map() } as unknown as Found;
  return { found: () => found, firstParty: () => true, origin: () => "home" };
};

let dir = "";
before(() => {
  dir = fs.mkdtempSync(path.join(TMP, "gx-connected-"));
});
after(() => fs.rmSync(dir, { recursive: true, force: true }));

const made = (name: string) => {
  const folder = path.join(dir, name);
  fs.mkdirSync(path.join(folder, "apps"), { recursive: true });
  const store = new Store(path.join(folder, "lighthouse.db"), open);
  return { store, apps: path.join(folder, "apps") };
};

describe("an app's hello", () => {
  it("is refused with no manifest, one that does not parse, a system capability, an installed app's name, another major", () => {
    const { store, apps } = made("check");
    const c = new Connected(store, apps, async () => ({}));
    const installed = (n: string) => n === "notes";
    assert.match(c.check({ protocol: "1.7", app: "x" }, installed) as string, /no manifest/);
    assert.match(c.check(hello({ ...MEMO, instances: "sometimes" }).hello, installed) as string, /instances/);
    assert.match(
      c.check(hello({ ...MEMO, capabilities: { chat: true } }).hello, installed) as string,
      /only an app that comes with Lighthouse/,
    );
    assert.match(c.check(hello({ ...MEMO, name: "notes" }).hello, installed) as string, /is installed here/);
    assert.match(c.check({ ...hello().hello, protocol: "2.0" }, installed) as string, /different major/);
  });

  it("is read: its name, its manifest held with its panel (C4b: its files its own) and no folder", () => {
    const { store, apps } = made("read");
    const c = new Connected(store, apps, async () => ({}));
    const said = c.check(hello().hello, () => false);
    assert.equal(typeof said, "object");
    if (typeof said === "string") return;
    assert.equal(said.name, "memo");
    assert.equal(said.manifest.panel, "panel/index.html");
    assert.equal(said.manifest.folder, null);
    assert.equal(said.manifest.tools[0].name, "add");
  });

  it("(C4b) kept with a panel: its port opened; a file of its panel asked while it isn't running: 503, saying so", async () => {
    const { store, apps } = made("panel");
    const c = new Connected(store, apps, async () => ({}));
    const opened: string[] = [];
    c.listen = (name) => void opened.push(name);
    const said = c.check(hello().hello, () => false);
    if (typeof said === "string") return assert.fail(said);
    c.keep(said.name, said.data, 1);
    assert.deepEqual(opened, ["memo"]);
    const got = await c.panelFile("memo", "/");
    assert.equal(got.status, 503);
    assert.match(got.body.toString(), /isn't running: its panel shows here once it connects/);
  });
});

describe("the apps that connected", () => {
  it("are kept, read again by the next platform, found beside the installed ones -- an installed app's name its own -- and never first party", () => {
    const { store, apps } = made("kept");
    const c = new Connected(store, apps, async () => ({}));
    c.keep("memo", MEMO, 1);
    c.keep("notes", { ...MEMO, name: "notes", label: "Notes, as it connected" }, 1);
    const again = new Connected(store, apps, async () => ({}));
    assert.deepEqual([...again.manifests().keys()].sort(), ["memo", "notes"]);
    const listed = again.over(installedOf(["notes"]));
    const found = listed.found().apps;
    assert.deepEqual([...found.keys()].sort(), ["memo", "notes"]);
    assert.equal(found.get("notes")?.folder, "/apps/notes"); // (the installed one)
    assert.equal(listed.firstParty(found.get("memo") as Manifest), false);
    assert.equal(again.holds("memo"), true);
    assert.equal(again.holds("notes"), false);
    assert.equal(again.dialed("notes"), null);
  });
});

describe("forgetting a connected app", () => {
  it("lists them with whether each runs; forgets one not running -- its windows closed, its row, log and (asked) data gone, its tools with it -- and refuses one running or an installed app's", async () => {
    const { store, apps } = made("forget");
    const c = new Connected(store, apps, async () => ({}));
    c.keep("memo", MEMO, 1);
    c.keep("notes", { ...MEMO, name: "notes" }, 1);
    c.over(installedOf(["notes"])); // (an installed app named notes: its name the installed one's)
    const closed: unknown[][] = [];
    let finds = 0;
    const open = [
      { id: "i1", app: "memo", gatherer: "g", folder: null, title: "", data: {}, name: "" },
      { id: "i2", app: "other", gatherer: "g", folder: null, title: "", data: {}, name: "" },
    ] as Instance[];
    c.attach({
      o: {
        serve: () => Promise.resolve(null),
        callsServed: () => [],
        clock: { now: () => 1 } as never,
        home: { folder: apps },
      },
      places: {
        all: () => open,
        close: (g: string, id: string, by: string) => {
          closed.push([g, id, by]);
          return Promise.resolve();
        },
      } as unknown as AppPlaces,
      find: () => void finds++,
      say: () => {},
    });
    fs.mkdirSync(path.join(apps, "memo", "data"), { recursive: true });
    fs.writeFileSync(path.join(apps, "memo", "log"), "connected\n");
    fs.writeFileSync(path.join(apps, "memo", "data", "kept"), "x");

    assert.deepEqual(
      c.listing().map((x) => [x.manifest.name, x.running]),
      [["memo", false]],
    );
    await assert.rejects(c.forget("notes", false), /isn't an app that connected here/);

    const t = new Fake(); // running: refused, else it would connect again at once
    c.socket(t).receive(hello());
    await t.next((m) => "hello" in m);
    await assert.rejects(c.forget("memo", false), /Memo is running: stop it first/);
    (c.dialed("memo") as { stop(): Promise<void> }).stop();

    assert.equal(await c.forget("memo", false), "connected");
    assert.deepEqual(closed, [["g", "i1", "user"]]);
    assert.ok(finds >= 1);
    assert.equal(c.holds("memo"), false);
    assert.deepEqual(c.listing(), []);
    assert.equal(fs.existsSync(path.join(apps, "memo", "log")), false);
    assert.equal(fs.readFileSync(path.join(apps, "memo", "data", "kept"), "utf8"), "x"); // (its data kept)
    assert.equal(new Connected(store, apps, async () => ({})).has("memo"), false); // (and the next platform's)

    c.keep("memo", MEMO, 2); // connected again, then forgotten with its data
    assert.equal(await c.forget("memo", true), "connected");
    assert.equal(fs.existsSync(path.join(apps, "memo")), false);
  });
});

describe("showing a connected app (C3b)", () => {
  it("refuses an instance of an app that didn't connect; one not running with no launch is said so, not shown", async () => {
    const { store, apps } = made("show");
    const c = new Connected(store, apps, async () => ({}));
    c.keep("memo", MEMO, 1);
    c.over(installedOf([]));
    const memo = { id: "i1", app: "memo", gatherer: "g", folder: null, title: "", data: {}, name: "" } as Instance;
    const other = { ...memo, id: "i2", app: "notes" } as Instance;
    c.attach({
      o: {
        serve: () => Promise.resolve(null),
        callsServed: () => [],
        clock: { now: () => 1 } as never,
        home: { folder: apps },
      },
      places: { find: (_g: string, id: string) => Promise.resolve(id === "i1" ? memo : other) } as unknown as AppPlaces,
      find: () => {},
      say: () => {},
    });
    await assert.rejects(c.show("g", "i2", null), /notes is no app that connected here/);
    assert.equal(c.launchOf("memo"), null);
    const got = await c.show("g", "i1", null);
    assert.deepEqual(got, {
      shown: false,
      started: false,
      window: null,
      why: "Memo isn't running, and Lighthouse has no way to start it",
    });
  });
});

describe("a connected app's connection", () => {
  it("says the hellos, opens its instance, carries calls both ways; gone, its calls say it isn't running; a newer one takes over", async () => {
    const { store, apps } = made("connection");
    const c = new Connected(store, apps, async () => ({ cli: { gatherer: "main" } }));
    c.over(installedOf([]));
    const opened: unknown[][] = [];
    const served: unknown[][] = [];
    let finds = 0;
    const places = {
      open: (app: string, group: string, folder: string | null, _args: unknown, by: string) => {
        opened.push([app, group, folder, by]);
        return Promise.resolve({ id: "i1", app, gatherer: group, folder, title: "", data: {}, name: "" } as Instance);
      },
      find: () => Promise.reject(new Error("not open")),
      load: () => Promise.resolve(),
      all: () => [],
    } as unknown as AppPlaces;
    const host: AppsHost = {
      o: {
        serve: (app, call, args) => {
          served.push([app, call, args]);
          return Promise.resolve({ answered: call });
        },
        callsServed: (app) => (app === "memo" ? ["agents.send", "data.folder"] : []),
        clock: { now: () => 100 } as never,
        home: { folder: apps },
      },
      places,
      find: () => void finds++,
      say: () => {},
    };
    c.attach(host);

    // the hellos: Lighthouse's lists the calls it serves the app; its instance opened in [start] group
    const t = new Fake();
    const side = c.socket(t);
    side.receive(hello());
    const ours = (await t.next((m) => "hello" in m)).hello as Record<string, unknown>;
    assert.equal(ours.protocol, PROTOCOL);
    assert.deepEqual(ours.calls, ["agents.send", "data.folder"]);
    assert.equal(ours.refused, undefined);
    assert.equal(finds, 1);
    for (let n = 0; n < 50 && !opened.length; n++) await new Promise((ok) => setTimeout(ok, 5));
    assert.deepEqual(opened, [["memo", "main", null, "user"]]);
    const p = c.dialed("memo");
    assert.ok(p && p.connected);

    // a call of the app's, served as the app's; a handler asked of it, answered
    side.receive({ id: 1, call: "data.folder", args: {} });
    const reply = await t.next((m) => m.reply === 1);
    assert.deepEqual(reply.value, { answered: "data.folder" });
    assert.deepEqual(served[0].slice(0, 2), ["memo", "data.folder"]);
    const asked = p.request("tool", { tool: "add", args: { text: "hi" } }, 5);
    const request = await t.next((m) => m.call === "tool");
    side.receive({ reply: request.id, value: { content: [{ type: "text", text: "added" }] } });
    assert.deepEqual(((await asked) as { value: unknown }).value, { content: [{ type: "text", text: "added" }] });

    // a newer connection takes over: the one before closed
    const t2 = new Fake();
    const side2 = c.socket(t2);
    side2.receive(hello());
    await t2.next((m) => "hello" in m);
    for (let n = 0; n < 50 && t.closedWith === null; n++) await new Promise((ok) => setTimeout(ok, 5));
    assert.equal(t.closedWith, 1000);
    side.closed(); // (the older socket's end: the newer is still the app's)
    assert.ok(p.connected);

    // gone: its calls answer that it isn't running
    side2.closed();
    assert.equal(p.connected, false);
    await assert.rejects(p.connection(), /Memo isn't running/);
  });

  it("is refused, its socket closed, when its hello carries no manifest", async () => {
    const { store, apps } = made("refused");
    const c = new Connected(store, apps, async () => ({}));
    c.over(installedOf([]));
    c.attach({
      o: {
        serve: () => Promise.resolve(null),
        callsServed: () => [],
        clock: { now: () => 1 } as never,
        home: { folder: apps },
      },
      places: {} as AppPlaces,
      find: () => {},
      say: () => {},
    });
    const t = new Fake();
    c.socket(t).receive({ hello: { protocol: "1.7", app: "x", library: "test" } });
    const ours = (await t.next((m) => "hello" in m)).hello as Record<string, unknown>;
    assert.match(String(ours.refused), /no manifest/);
    assert.equal(t.closedWith, 1000);
    assert.equal(c.manifests().size, 0);
  });
});
