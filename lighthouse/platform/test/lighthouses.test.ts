// (Step 43, I5b) An app instance's Lighthouse instance (apps/lighthouses.ts, instances_there.ts, tools_there.ts): every app
// instance belongs to the Lighthouse instance that opened it -- recorded with it where the home is a server's instance,
// none for a whole home (its records as before), the first instance's for one of before -- and only the owner runs it:
// another instance follows its records, asks it a tool call or a close whole, refused plainly while it is down; starts
// no backend for it, and runs no schedule for it; a home's own instances are each instance's own.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import type { Manifest } from "@lighthouse/protocol";
import { Lighthouses, type Lighthouse } from "../src/apps/lighthouses.ts";
import { Instances } from "../src/apps/instances.ts";
import { Tools } from "../src/apps/tools.ts";
import { serveTools } from "../src/apps/tools_there.ts";
import { backendOf, Hosted } from "../src/apps/hosted.ts";
import { scheduleHostOf } from "../src/apps/schedules.ts";
import type { Apps } from "../src/apps/apps.ts";
import type { AppPlaces, Instance, ToolResult } from "../src/interfaces/apps.ts";
import type { Live } from "../src/apps/live.ts";
import { AppError } from "../src/interfaces/dispatch.ts";
import { Relationships } from "../src/relationships/relationships.ts";
import { Changes } from "../src/shared/changes.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";
import { agentService, appsHost, manifest, type Row } from "./relationships_home.ts";

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "gxg-")));
let n = 0;
const A: Lighthouse = { id: "ia", name: "a", home: "/h/a", machine: "m1", up: true };
const B: Lighthouse = { id: "ib", name: "b", home: "/h/b", machine: "m1", up: true };
const split = (own: string, list: Lighthouse[]) => ({ own, first: list[0].id, split: true, instances: list });

/** Lighthouses over an agent service answering `lighthouse_instances` with `said` (a function: what it returns now) and
 * `route` with `routed` (its asks kept). */
async function lighthousesOf(said: unknown, routed: (a: Row) => unknown = () => null) {
  const asked: Row[] = [];
  const g = new Lighthouses(
    {
      call: async (op: string, args: Row = {}) => {
        if (op === "lighthouse_instances") return typeof said === "function" ? (said as () => unknown)() : said;
        if (op === "route") return (asked.push(args), routed(args));
        return null;
      },
      feed: async () => {
        throw new Error("no feed");
      },
    },
    () => undefined,
  );
  await g.read();
  return { g, asked };
}

/** relationships/ and its instances (apps/instances.ts) on a store of their own, the apps' host given `g` -- the host's
 * records kept by group (`events`), as the agent service keeps them; `app_events` after a row: those after it; the
 * sessions the agent service knows: `rows` (as they are when asked). */
function placesWith(g: Lighthouses, events: Record<string, Row[]> = {}, rows: Row[] = []) {
  const home = path.join(tmp, `home${++n}`);
  fs.mkdirSync(home, { recursive: true });
  const store = new Store(path.join(home, "lighthouse.db"), open);
  const agents = agentService({
    rows,
    answer: (op, args) => {
      if (op !== "app_events") return undefined;
      const all = Object.values(events).flat();
      return all.filter((e) => (e.row as number) > Number(args.after ?? 0));
    },
  });
  const apps = appsHost([manifest("pad", { instances: "per-folder" }), manifest("board", { access: "group" })]);
  (apps.host as { lighthouses?: Lighthouses }).lighthouses = g;
  const places = new Relationships({
    store,
    changes: new Changes(),
    agents,
    installed: { found: () => ({ apps: new Map(), broken: new Map() }), firstParty: () => true, origin: () => "home" },
    settingsFile: path.join(home, "app_settings.json"),
    now: () => 1000,
    apps: apps.host,
    instances: (hooks, calls) => new Instances(store, calls, apps.host, hooks),
  });
  return { places, apps, agents, store, ins: places.instances as Instances };
}

const opened = (row: number, id: string, lighthouse: string | null, group = "g", name = "") => ({
  row,
  type: "app_opened",
  properties: { app: "pad", instance: id },
  payload: {
    instance: { id, app: "pad", gatherer: group, folder: "/w", title: "w", data: {}, name },
    by: "user",
    ...(lighthouse ? { lighthouse } : {}),
  },
});
const rec = (row: number, type: string, id: string, payload: Row = {}) => ({
  row,
  type,
  properties: { app: "pad", instance: id },
  payload,
});

describe("apps/lighthouses.ts: whose an app instance is", () => {
  it("a whole home owns every instance and records none: its records as before", async () => {
    const { g } = await lighthousesOf({ own: "ia", first: "ia", split: false, instances: [A] });
    assert.equal(g.recorded(), null);
    g.owned("x", "ib");
    assert.equal(g.elsewhere("x"), null); // (whatever a record said: a whole home holds every one)
    const { ins, apps } = placesWith(g);
    const i = await ins.open("pad", "g", "/w");
    const made = apps.recorded.find(([id, kind]) => id === i.id && kind === "app_opened");
    assert.ok(made && !("lighthouse" in made[2]), "a whole home's app_opened as before");
  });

  it("a server's instance records its own; one recorded before is the first instance's", async () => {
    const { g } = await lighthousesOf(split("ib", [A, B]));
    assert.equal(g.recorded(), "ib");
    const { ins, apps } = placesWith(g, { g: [opened(1, "old", null)] });
    const mine = await ins.open("pad", "g", "/elsewhere");
    assert.equal(apps.recorded.find(([id, k]) => id === mine.id && k === "app_opened")?.[2].lighthouse, "ib");
    await ins.load("g");
    assert.deepEqual(ins.elsewhere("old"), A); // (no lighthouse said: the first's)
    assert.equal(ins.elsewhere(mine.id), null);
  });

  it("only another instance's at a folder of this machine is the group's open one here", async () => {
    const { g } = await lighthousesOf(split("ib", [A, B, { ...A, id: "ic", name: "c", machine: "m2" }]));
    const { ins } = placesWith(g, { g: [opened(1, "a1", "ia"), opened(2, "c1", "ic", "g")] });
    await ins.load("g");
    assert.equal((await ins.open("pad", "g", "/w")).id, "a1"); // (a's, on this machine: the folder's open one)
    const { ins: ins2 } = placesWith(g, { g: [opened(1, "c1", "ic")] });
    await ins2.load("g");
    assert.notEqual((await ins2.open("pad", "g", "/w")).id, "c1"); // (c's /w is another machine's folder)
  });

  it("follows the other instances' records, in order, only while there are several", async () => {
    const { g } = await lighthousesOf(split("ib", [A, B]));
    const events: Record<string, Row[]> = { g: [] };
    const { ins } = placesWith(g, events);
    await ins.load("g");
    events.g.push(opened(5, "a1", "ia"), opened(6, "b1", "ib"));
    await ins.follow();
    assert.ok(ins.get("a1"), "a's new one held");
    assert.equal(ins.get("b1"), null, "this instance's own, read back, not held again");
    events.g.push(
      rec(7, "app_named", "a1", { name: "Mine", by: "user" }),
      rec(8, "app_named", "a1", { name: "Theirs" }),
    );
    await ins.follow();
    assert.equal(ins.get("a1")?.name, "Theirs"); // (the last written)
    events.g.push(rec(9, "app_closed", "a1", { by: "user" }));
    await ins.follow();
    assert.equal(ins.get("a1"), null);
    const resurrected = opened(10, "a1", "ia");
    events.g.push({ ...resurrected, payload: { ...resurrected.payload, by: "adopted" } });
    await ins.follow();
    assert.equal(ins.get("a1"), null, "a stale client's startup adoption cannot undo a close");
    const { g: one } = await lighthousesOf(split("ib", [B]));
    const lone = placesWith(one, { g: [] });
    await lone.ins.load("g");
    const before = lone.agents.asked.length;
    await lone.ins.follow();
    assert.equal(lone.agents.asked.length, before, "one instance: nothing read");
  });

  it("asks the owner to close one; refused plainly, in the user's words, while it is not running", async () => {
    let down = false;
    const { g, asked } = await lighthousesOf(split("ib", [A, B]), (a) => {
      if (down)
        throw Object.assign(new Error("the Lighthouse instance a is not connected to the server"), { kind: "refused" });
      return { asked: a.op };
    });
    const { ins } = placesWith(g, { g: [opened(1, "a1", "ia")] });
    await ins.load("g");
    down = true;
    await assert.rejects(ins.closeInstance("g", "a1"), (e: AppError) => {
      assert.equal(e.status, 503);
      assert.match(e.message, /PAD runs on the Lighthouse instance a \(\/h\/a\), which is not running now/);
      return true;
    });
    assert.ok(ins.get("a1"), "still held: its owner never closed it");
    down = false;
    await ins.closeInstance("g", "a1");
    assert.deepEqual(asked.at(-1), { to: "ia", op: "app.close", args: { group: "g", id: "a1", by: "user" }, wait: 60 });
    assert.equal(ins.get("a1"), null);
  });

  it("(step 45) closes one whose owner was removed from the server here, as a record; merely down: refused", async () => {
    let said: unknown = split("ib", [A, B]);
    const { g, asked } = await lighthousesOf(
      () => said,
      () => {
        throw Object.assign(new Error("the Lighthouse instance a is not connected to the server"), { kind: "refused" });
      },
    );
    const { ins, apps } = placesWith(g, { g: [opened(1, "a1", "ia")] });
    await ins.load("g");
    assert.equal(g.removed("ia"), false);
    await assert.rejects(ins.closeInstance("g", "a1"), (e: AppError) => e.status === 503); // (down: its row kept)
    assert.ok(ins.get("a1"));
    said = split("ib", [B]); // (lighthouse server remove: its row gone, read again as the router tells its going)
    await g.read();
    assert.equal(g.removed("ia"), true);
    assert.equal(g.removed("ib"), false);
    const before = asked.length;
    await ins.closeInstance("g", "a1");
    assert.equal(asked.length, before, "nothing asked of a removed owner");
    assert.equal(ins.get("a1"), null);
    assert.ok(apps.recorded.some(([id, k]) => id === "a1" && k === "app_closed"));
  });

  it("answers another instance's close of its own, and refuses one it does not own", async () => {
    const { g } = await lighthousesOf(split("ib", [A, B]));
    const { ins, apps } = placesWith(g, { g: [opened(1, "a1", "ia")] });
    const mine = await ins.open("pad", "g", "/mine");
    await g.routed("ia", "app.close", { group: "g", id: mine.id, by: "user" });
    assert.equal(ins.get(mine.id), null);
    assert.ok(apps.recorded.some(([id, k]) => id === mine.id && k === "app_closed"));
    await assert.rejects(g.routed("ia", "app.close", { group: "g", id: "a1" }), /not this Lighthouse instance's/);
    await assert.rejects(g.routed("ia", "nothing", {}), (e: AppError) => e.kind === "not_found");
  });

  it("holds only its own of the home's own instances", async () => {
    const { g } = await lighthousesOf(split("ib", [A, B]));
    const { ins, store, apps } = placesWith(g);
    ins.firstPartyOf = () => true; // (only an app that comes with Lighthouse has one of the home's own)
    const own = await ins.open("pad", "", null);
    const row = (id: string, lighthouse?: string) => ({
      id,
      app: "pad",
      gatherer: "",
      folder: null,
      title: "",
      data: {},
      name: "",
      ...(lighthouse ? { lighthouse } : {}),
    });
    store.transaction("apps", ["home_instances"], (db) => {
      for (const d of [row("s1", "ia"), row("s0")])
        db.prepare("INSERT INTO home_instances (id, app, instance, at) VALUES (?, ?, ?, ?)").run(
          d.id,
          "pad",
          JSON.stringify(d),
          "t",
        );
    });
    const hooks = { told: () => undefined, loaded: async () => undefined, attachable: async () => true } as never;
    const fresh = new Instances(store, { calls: agentService() }, apps.host, hooks);
    await fresh.load("");
    assert.deepEqual(
      fresh.all().map((i) => i.id),
      [own.id],
    ); // (not a's, nor the first's from before: b's own alone)
  });
});

describe("apps/tools_there.ts: another instance's app run by it alone", () => {
  const pad = { name: "pad", label: "Pad", tools: [{ name: "add", handled_by: "backend" }] } as unknown as Manifest;
  const inst = { id: "a1", app: "pad", gatherer: "g" } as unknown as Instance;

  it("asks its owner a tool call whole, never its backend here; says plainly it is down", async () => {
    let down = false;
    const { g, asked } = await lighthousesOf(split("ib", [A, B]), () => {
      if (down) throw Object.assign(new Error("not connected"), { kind: "refused" });
      return { content: [{ type: "text", text: "from a" }], isError: false };
    });
    g.owned("a1", "ia");
    let backends = 0;
    const tools = new Tools(
      {
        need: () => ({ manifest: pad }),
        backend: async () => (backends++, {}) as never,
        mayUse: async () => false, // (access is the owner's to check)
        record: () => undefined,
        lighthouses: () => g,
      },
      {} as Live,
    );
    const caller = { channel: "c1", gatherer: "g" };
    const got: ToolResult = await tools.call("pad", inst, "add", { text: "x" }, caller);
    assert.deepEqual(got, { content: [{ type: "text", text: "from a" }], isError: false });
    assert.equal(backends, 0);
    assert.equal(asked[0].op, "app.tool");
    assert.equal((asked[0].args as Row).instance, "a1");
    assert.equal(((asked[0].args as Row).caller as Row).channel, "c1");
    down = true;
    const refused = await tools.call("pad", inst, "add", {}, caller);
    assert.equal(refused.isError, true);
    assert.match(
      String((refused.content[0] as { text?: unknown }).text),
      /Pad runs on the Lighthouse instance a \(\/h\/a\), which is not running/,
    );
  });

  it("(1.32) refuses an app's call of another's instance, never carrying it: its owner can't check the app", async () => {
    const { g, asked } = await lighthousesOf(split("ib", [A, B]), () => ({ content: [], isError: false }));
    g.owned("a1", "ia");
    let backends = 0;
    const tools = new Tools(
      {
        need: () => ({ manifest: pad }),
        backend: async () => (backends++, {}) as never,
        mayUse: async () => true,
        record: () => undefined,
        lighthouses: () => g,
      },
      {} as Live,
    );
    const app = { channel: null, gatherer: "g", app: "twit", app_instance: "t1" };
    const got = await tools.call("pad", inst, "add", {}, app);
    assert.equal(got.isError, true);
    assert.equal(
      String((got.content[0] as { text?: unknown }).text),
      "Pad runs on the Lighthouse instance a: an app uses only the instances its own Lighthouse instance runs",
    );
    assert.equal(asked.length, 0, "never asked of its owner");
    assert.equal(backends, 0);
    await tools.call("pad", inst, "add", {}, { channel: "c1", gatherer: "g" }); // (an agent's: carried, as before)
    assert.equal(asked.length, 1);
  });

  it("starts no backend for another's instance, and runs no schedule for it", async () => {
    const { g } = await lighthousesOf(split("ib", [A, B]));
    g.owned("a1", "ia");
    const h = new Hosted({ ...pad, backend: { command: ["x"], python: null } } as unknown as Manifest);
    await assert.rejects(
      backendOf(h, { elsewhere: (id: string) => g.elsewhere(id) } as never, inst),
      /Pad runs on the Lighthouse instance a, which opened it: only that instance runs it/,
    );
    const mine = { id: "b1", app: "board", gatherer: "g" } as Instance;
    g.owned("b1", "ib");
    const host = scheduleHostOf({
      hostedApps: new Map(),
      o: { installed: {} },
      places: { all: () => [inst, mine] },
      lighthouses: g,
    } as unknown as Apps);
    assert.deepEqual([...host.openApps()], ["board"]);
  });
});

describe("apps/tools_there.ts: a carried call's access decided by the owner's own records", () => {
  const pad = { name: "pad", label: "Pad", tools: [{ name: "add", handled_by: "backend" }] } as unknown as Manifest;
  const session = (id: string, group: string, more: Row = {}) => ({ session_id: id, gatherer: group, ...more });

  /** b, owning a Pad instance of group g, its sessions `rows`; `ask`: a's carried call of it, as a's platform sends
   * it (its caller's group and `reachesAll` as a said them). */
  async function owner(rows: Row[], knownWait = 0.3) {
    const { g } = await lighthousesOf(split("ib", [A, B]));
    const { places, ins } = placesWith(g, { g: [], h: [] }, rows);
    const mine = await ins.open("pad", "g", "/mine");
    const seen: Row[] = [];
    const appPlaces = places.instanceAnswers.appPlaces() as unknown as AppPlaces;
    const tools = new Tools(
      {
        need: () => ({ manifest: pad }),
        backend: async () =>
          ({
            call: async (_i: Instance, _t: string, _a: Row, caller: Row) => (
              seen.push(caller),
              { content: [{ type: "text", text: "added" }], isError: false }
            ),
          }) as never,
        mayUse: async (i, c) => !!(await appPlaces.mayUse(i, c)),
        record: () => undefined,
        lighthouses: () => g,
      },
      {} as Live,
    );
    serveTools(g, tools, () => appPlaces, knownWait);
    const ask = (agent: string, group: string, reachesAll: boolean) =>
      g.routed("ia", "app.tool", {
        app: "pad",
        group: "g",
        instance: mine.id,
        tool: "add",
        args: {},
        caller: { agent, channel: agent, gatherer: group },
        fromPanel: false,
        reachesAll,
      }) as Promise<ToolResult>;
    return { ask, seen, g, mine };
  }
  const text = (r: ToolResult) => String((r.content[0] as { text?: unknown }).text);

  it("refuses an ordinary agent of another group though the asker says it reaches all", async () => {
    const { ask, seen } = await owner([session("other", "h")]);
    const got = await ask("other", "g", true); // (a's word: of g, and its coordinator)
    assert.equal(got.isError, true);
    assert.equal(text(got), "you may not use this Pad");
    assert.equal(seen.length, 0, "never reached the backend");
  });

  it("lets a coordinator of the instance's group in, as its record here says, whatever the asker says", async () => {
    const { ask, seen } = await owner([session("lead", "g", { role: "coordinator" })]);
    for (const said of [true, false]) assert.equal((await ask("lead", "g", said)).isError, false);
    assert.equal(seen.length, 2);
  });

  it("refuses a coordinator of another group, as a call made here would be (its scope reaches agents, not apps)", async () => {
    const { ask } = await owner([session("far", "h", { role: "coordinator" })]);
    assert.equal(text(await ask("far", "g", true)), "you may not use this Pad");
  });

  it("lets an ordinary agent of the instance's group in, its group the owner's record of it", async () => {
    const { ask, seen } = await owner([session("worker", "g")]);
    assert.equal((await ask("worker", "h", false)).isError, false); // (a said h: g, as recorded here)
    assert.equal(seen[0].gatherer, "g");
  });

  it("(1.32) refuses a carried call naming an app, from a peer of any protocol: an app's call is never carried", async () => {
    const { seen, g, mine } = await owner([session("worker", "g")]);
    const carried = (caller: Row) =>
      g.routed("ia", "app.tool", {
        app: "pad",
        group: "g",
        instance: mine.id,
        tool: "add",
        args: {},
        caller,
      }) as Promise<ToolResult>;
    for (const caller of [
      { agent: null, channel: null, gatherer: "g", app: "twit", app_instance: "t1" },
      { channel: null, gatherer: "g", app_instance: "t1" }, // (its instance alone said: refused all the same)
    ]) {
      const got = await carried(caller);
      assert.equal(got.isError, true);
      assert.match(text(got), /^Pad runs on the Lighthouse instance b: an app uses only the instances its own/);
    }
    assert.equal(seen.length, 0, "never reached the backend");
    // (an older peer's carried call says no app: an agent's or the panel's, answered as before)
    assert.equal((await carried({ channel: "worker", gatherer: "g" })).isError, false);
    assert.equal((await carried({ channel: null, gatherer: "g", panel: "p1" })).isError, false);
    assert.equal(seen.length, 2);
  });

  it("refuses a caller not known here yet, saying so; one whose record arrives while waited for is let in", async () => {
    const rows: Row[] = [];
    const { ask } = await owner(rows, 0.3);
    const t0 = Date.now();
    const got = await ask("fresh", "g", true);
    assert.ok(Date.now() - t0 >= 250, "waited for its record first");
    assert.equal(got.isError, true);
    assert.match(
      text(got),
      /^you may not use this Pad yet: it runs on the Lighthouse instance b, which does not know your agent \(fresh\) yet/,
    );
    setTimeout(() => rows.push(session("fresh", "g")), 100);
    assert.equal((await ask("fresh", "g", false)).isError, false);
  });
});
