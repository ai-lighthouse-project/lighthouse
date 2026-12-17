// (2026-12-15) An app only another Lighthouse instance of the server hosts (apps/apps_there.ts; DESIGN.md I5b, "Apps
// installed on another instance only"): each instance keeps the apps it hosts on the server -- lighthouse.db's
// `instance_apps`, written by it alone, where they changed -- and another reads them there; an agent here is offered
// one's tools where an instance of it is open in its group, under its launch's names, and a call naming none uses the
// group's one, refused for several (each said where it runs) or none (said where it is installed) -- never one opened
// here; one asking a newer protocol is not offered, said so; apps_list and apps_mine say where each runs.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import type { Manifest } from "@lighthouse/protocol";
import { AppsThere, FRESH, RETRY } from "../src/apps/apps_there.ts";
import { Lighthouses, type Lighthouse } from "../src/apps/lighthouses.ts";
import { AgentTools } from "../src/agents/tools.ts";
import { toldWhere, usableWhere } from "../src/agents/for_apps.ts";
import { AgentRoutes } from "../src/connections/mcp/agent_routes.ts";
import type { Req } from "../src/interfaces/http.ts";
import type { Instance } from "../src/interfaces/apps.ts";
import type { Row } from "../src/interfaces/agents.ts";
import { GROUP_WHY } from "../src/relationships/access/access.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";
import { app, inst, OPEN_RUNS, parts, req, ROWS, text } from "./agent_tools_parts.ts";

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "gxat-")));
let n = 0;
const A: Lighthouse = { id: "ia", name: "a", home: "/h/a", machine: "m1", up: true };
const B: Lighthouse = { id: "ib", name: "b", home: "/h/b", machine: "m2", up: true };

/** The instances as instance `own` reads them: `list`, split (a whole home: `split` false). */
async function lighthousesAs(own: string, list: Lighthouse[], split = true): Promise<Lighthouses> {
  const g = new Lighthouses(
    {
      call: async (op: string) =>
        op === "lighthouse_instances" ? { own: split ? own : null, first: list[0].id, split, instances: list } : null,
      feed: async () => {
        throw new Error("no feed");
      },
    },
    () => undefined,
  );
  await g.read();
  return g;
}

const tool = {
  name: "go",
  description: "Go.",
  input_schema: { type: "object", properties: {} },
  handled_by: "backend",
};
const m = (name: string, more: Record<string, unknown> = {}) =>
  ({
    name,
    label: name.toUpperCase(),
    access: "task",
    instances: "many",
    lighthouse: "1.3",
    tools: [tool],
    ...more,
  }) as unknown as Manifest;

/** A store of the test's own (the server's lighthouse.db, as both instances see it), and its rows. */
function server() {
  const folder = path.join(tmp, `srv${++n}`);
  fs.mkdirSync(folder, { recursive: true });
  const store = new Store(path.join(folder, "lighthouse.db"), open);
  const rows = () =>
    store.reading((db) =>
      db ? db.prepare("SELECT lighthouse, app, at FROM instance_apps ORDER BY lighthouse, app").all() : [],
    );
  return { store, rows };
}

/** An instance's AppsThere over `store`, hosting `apps` (as they are when read: change the array to change them). */
const there = (store: Store, g: Lighthouses, apps: Manifest[], now?: () => number) =>
  new AppsThere(
    store,
    g,
    () => new Map(apps.map((x) => [x.name, { manifest: x }])),
    () => undefined,
    now,
  );

describe("apps/apps_there.ts: the apps each instance hosts, kept on the server", () => {
  it("each keeps its own; another reads those it does not host", async () => {
    const { store, rows } = server();
    const a = there(store, await lighthousesAs("ia", [A, B]), [m("pad"), m("both")]);
    const b = there(store, await lighthousesAs("ib", [A, B]), [m("both")]);
    a.publish();
    b.publish();
    assert.deepEqual(
      rows().map((r) => [r.lighthouse, r.app]),
      [
        ["ia", "both"],
        ["ia", "pad"],
        ["ib", "both"],
      ],
    );
    assert.deepEqual(
      b.apps().map((x) => x.name),
      ["pad"],
    );
    assert.equal(b.manifest("pad")?.label, "PAD");
    assert.equal(b.manifest("both"), null, "one it hosts itself: its own");
    assert.equal(b.need("pad", null)?.manifest.label, "PAD");
    assert.equal(b.need("none", null), null);
    assert.deepEqual(
      b.hostedBy("pad").map((x) => [x.name, x.machine]),
      [["a", "m1"]],
    );
    assert.deepEqual(a.apps(), [], "b hosts nothing a does not");
    assert.deepEqual(
      b.forAgents([m("both")]).map((x) => x.name),
      ["both", "pad"],
    );
  });

  it("writes nothing while its apps are as kept; again as one is added or gone; a whole home none", async () => {
    const { store, rows } = server();
    let now = 1_000_000;
    const hosted = [m("pad"), m("both")];
    const a = there(store, await lighthousesAs("ia", [A, B]), hosted, () => now);
    a.publish();
    const first = rows().map((r) => r.at);
    now += 60_000;
    a.publish();
    assert.deepEqual(
      rows().map((r) => r.at),
      first,
      "the same apps: not written again",
    );
    hosted.pop();
    a.publish();
    assert.deepEqual(
      rows().map((r) => r.app),
      ["pad"],
      "one removed: gone from the server",
    );
    const whole = server();
    there(whole.store, await lighthousesAs("ia", [A], false), [m("pad")]).publish();
    assert.deepEqual(whole.rows(), [], "a whole home keeps none");
  });

  it("rows it could not write (its server not reached) written again RETRY seconds later, until they are", async () => {
    const { store, rows } = server();
    const said: string[] = [];
    const due: [() => void, number][] = [];
    const a = new AppsThere(
      store,
      await lighthousesAs("ia", [A, B]),
      () => new Map([["pad", { manifest: m("pad") }]]),
      (line) => void said.push(line),
      Date.now,
      (fn, ms) => void due.push([fn, ms]),
    );
    const write = store.transaction.bind(store);
    let away = 3;
    store.transaction = ((...args: Parameters<Store["transaction"]>) => {
      if (away-- > 0) throw new Error("the server is not reached");
      return write(...args);
    }) as Store["transaction"];
    a.publish();
    a.publish(); // (an app changed meanwhile: one write again due, not two)
    assert.deepEqual(rows(), []);
    assert.equal(said.length, 2);
    assert.deepEqual(
      due.map(([, ms]) => ms),
      [RETRY * 1000],
    );
    due.shift()![0](); // still away: due again
    assert.deepEqual(rows(), []);
    assert.equal(due.length, 1);
    due.shift()![0](); // back: written, nothing more due
    assert.deepEqual(
      rows().map((r) => r.app),
      ["pad"],
    );
    assert.deepEqual(due, []);
  });

  it("reads none of an instance removed from the server; a down one's still, its calls refused there", async () => {
    const { store } = server();
    there(store, await lighthousesAs("ia", [A, B]), [m("pad")]).publish();
    const gone = await lighthousesAs("ib", [B, { ...A, id: "ic", name: "c" }]); // (a removed: not listed)
    assert.deepEqual(there(store, gone, []).apps(), []);
    const down = await lighthousesAs("ib", [{ ...A, up: false }, B]);
    assert.deepEqual(
      there(store, down, [])
        .apps()
        .map((x) => x.name),
      ["pad"],
    );
  });

  it("offers none asking a newer protocol than this one speaks: says where, and why", async () => {
    const { store } = server();
    there(store, await lighthousesAs("ia", [A, B]), [m("pad", { lighthouse: "1.999" }), m("ok")]).publish();
    const b = there(store, await lighthousesAs("ib", [A, B]), []);
    assert.deepEqual(
      b.apps().map((x) => x.name),
      ["ok"],
    );
    const [newer] = b.newer();
    assert.deepEqual([newer.app, newer.label, newer.on.name, b.newer().length], ["pad", "PAD", "a", 1]);
    assert.match(newer.why, /^PAD needs Lighthouse's app protocol 1\.999, and this Lighthouse speaks 1\.\d+/);
  });

  it("reads them again past FRESH seconds", async () => {
    const { store } = server();
    let now = 5_000_000;
    const hosted = [m("pad")];
    const a = there(store, await lighthousesAs("ia", [A, B]), hosted);
    const b = there(store, await lighthousesAs("ib", [A, B]), [], () => now);
    a.publish();
    assert.deepEqual(
      b.apps().map((x) => x.name),
      ["pad"],
    );
    hosted.push(m("more"));
    a.publish();
    assert.equal(b.apps().length, 1, "kept a while");
    now += FRESH * 1000 + 1;
    assert.deepEqual(
      b.apps().map((x) => x.name),
      ["more", "pad"],
    );
  });
});

describe("an app only another instance hosts, as agents here are given it", () => {
  const ON_A = { name: "a", machine: "m1" };
  const rows: Row[] = [...ROWS, { session_id: "h1", gatherer: "h", cwd: "/w", harness: "claude", role: "coordinator" }];

  /** The MCP route's tools/list of `actor`, launched with `names` (none: a launch of before the rename). */
  async function listed(g: AgentTools, actor: string, names?: string): Promise<string[]> {
    const gw = new AgentRoutes({ tools: g, sessions: async () => rows, now: () => 77, runs: OPEN_RUNS });
    const routes = new Map<string, (r: Req) => Promise<{ body: Buffer }>>();
    gw.register(
      {
        add: (m2, at, handler) => {
          if (!routes.has(at) || (typeof m2 === "string" ? [m2] : m2).includes("POST"))
            routes.set(at, handler as (r: Req) => Promise<{ body: Buffer }>);
        },
      },
      { answer: () => undefined },
      () => undefined,
    );
    const asked = req(
      `/mcp/${actor}`,
      { jsonrpc: "2.0", id: 1, method: "tools/list" },
      actor,
      names ? { tool_names: names } : {},
    );
    const got = JSON.parse(
      (await (routes.get("/mcp/{actor}") as (r: Req) => Promise<{ body: Buffer }>)(asked)).body.toString(),
    );
    return (got.result.tools as Row[]).map((t) => String(t.name));
  }

  it("offers its tools where one is open in the group, to a coordinator agent too, under each launch's names", async () => {
    const { p } = parts({
      apps: [app("book"), app("remote")],
      rows,
      there: { only: ["remote"], hosts: [ON_A], open: [inst("r1", "remote")] },
    });
    const g = new AgentTools(p);
    g.origin = "http://127.0.0.1:4999";
    for (const names of [undefined, "agents", "lighthouse"]) {
      const got = await listed(g, "c1", names);
      assert.ok(got.includes("remote_add"), `${names ?? "a launch of before"}: listed`);
    }
    assert.ok(!(await listed(g, "h1")).includes("remote_add"), "none open in h: not even its coordinator agent's");
    assert.ok((await listed(g, "lead")).includes("remote_add"));
  });

  it("a call naming none: the group's one; several refused, each where it runs; none refused, where installed", async () => {
    const r1 = inst("r1", "remote");
    const r2 = inst("r2", "remote");
    let usable: [typeof r1, string][] = [[r1, GROUP_WHY]];
    const { p, calls, opened } = parts({
      apps: [app("book"), app("remote")],
      rows,
      usable: () => usable,
      there: { only: ["remote"], hosts: [ON_A], owners: { r1: ON_A, r2: ON_A }, open: [r1] },
    });
    const g = new AgentTools(p);
    assert.equal(text(await g.call(rows, "c1", "remote_add", {})), "remote_add on r1");
    assert.equal(calls.at(-1)?.[1], "r1");
    usable = [
      [r1, GROUP_WHY],
      [r2, GROUP_WHY],
    ];
    assert.equal(
      text(await g.call(rows, "c1", "remote_add", {})),
      "2 of Remote you may use: say which with `instance` (Remote (id r1) in /w on a · m1; Remote (id r2) in /w on a · m1)",
    );
    usable = [];
    assert.equal(
      text(await g.call(rows, "c1", "remote_add", {})),
      "Remote is installed on a · m1, not on this one, and none of it is open in your group: open one there, then " +
        "call it again",
    );
    assert.deepEqual(opened, [], "never one opened here");
  });

  it("apps_list's words say where it runs, and those not offered; apps_mine where each instance runs", async () => {
    const r1 = inst("r1", "remote");
    const { p } = parts({
      apps: [app("book"), app("remote")],
      rows,
      usable: () => [[r1, GROUP_WHY]],
      there: { only: ["remote"], hosts: [ON_A], owners: { r1: ON_A }, open: [r1] },
    });
    const g = new AgentTools(p);
    const newer = [{ app: "chart", label: "Chart", on: ON_A, why: "Chart needs Lighthouse's app protocol 1.99." }];
    const where = {
      hostedBy: (name: string) => (name === "remote" ? [ON_A] : []),
      newerApps: () => newer,
      elsewhere: (id: string) => (id === "r1" ? { id: "ia", name: "a", home: "/h/a", up: true, machine: "m1" } : null),
    };
    const told = toldWhere(await g.told(g.rowOf(rows, "c1")), where);
    const byName = new Map((told.apps as Row[]).map((x) => [x.name, x]));
    assert.deepEqual(byName.get("remote")?.on, [ON_A]);
    assert.equal(byName.get("book")?.on, undefined, "one hosted here: as before");
    assert.deepEqual(told.newer, [
      { name: "chart", label: "Chart", on: [ON_A], why: "Chart needs Lighthouse's app protocol 1.99." },
    ]);
    const mine = usableWhere(await g.usableOf(g.rowOf(rows, "c1")), where).instances as Row[];
    assert.deepEqual(mine[0].on, ON_A);
    const before = await g.told(g.rowOf(rows, "c1"));
    assert.deepEqual(toldWhere(before, {}), before, "a whole home is told as before");
  });
});

describe("an app of one instance a group (Notes), its group's open on another machine only", () => {
  const ON_A = { name: "a", machine: "m1" };
  const ON_B = { name: "b", machine: "m2" };
  const notes = app("notes", { access: "group", instances: "one" });

  it("a call naming none uses it -- none opened here; open on two machines: refused, each where it runs", async () => {
    const n1 = inst("n1", "notes");
    const n2 = inst("n2", "notes");
    let usable: [Instance, string][] = [[n1, GROUP_WHY]];
    const { p, calls, opened } = parts({
      apps: [app("book"), notes],
      rows: ROWS,
      usable: () => usable,
      there: { only: [], owners: { n1: ON_A, n2: ON_B } },
    });
    const g = new AgentTools(p);
    assert.equal(text(await g.call(ROWS, "c1", "notes_add", {})), "notes_add on n1");
    assert.equal(calls.at(-1)?.[1], "n1");
    assert.deepEqual(opened, [], "not one opened where the agent runs");
    usable = [
      [n1, GROUP_WHY],
      [n2, GROUP_WHY],
    ];
    assert.equal(
      text(await g.call(ROWS, "c1", "notes_add", {})),
      "2 of Notes you may use: say which with `instance` (Notes (id n1) in /w on a · m1; Notes (id n2) in /w on b · m2)",
    );
    assert.deepEqual(opened, []);
  });

  it("one of it here too: the group's one here, as before", async () => {
    const n1 = inst("n1", "notes");
    const here = inst("n3", "notes");
    const { p, opened } = parts({
      apps: [app("book"), notes],
      rows: ROWS,
      usable: () => [
        [n1, GROUP_WHY],
        [here, GROUP_WHY],
      ],
      there: { only: [], owners: { n1: ON_A } },
    });
    await new AgentTools(p).call(ROWS, "c1", "notes_add", {});
    assert.deepEqual(opened, ["notes /w c1"], "asked of relationships/' open, which finds the one here");
  });
});
