// The SDK, driven as the platform drives an app: an app's setup given the object of one connected to the fake Lighthouse
// over the protocol itself -- its handlers called, its calls answered and checked, its errors by kind.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import {
  Busy,
  LighthouseError,
  Invalid,
  NotFound,
  Refused,
  Response,
  ToolResult,
  type Lighthouse,
  type LighthouseEvent,
} from "./index.ts";
import { system } from "./system.ts";
import { callerOf } from "./answers.ts";
import { FakeLighthouse, manifestOf } from "./testing.ts";

const MANIFEST = manifestOf({
  name: "probe",
  label: "Probe",
  capabilities: { notify: true, context: true },
  events: [{ name: "probe.kept" }],
  tools: [{ name: "keep" }, { name: "fail" }, { name: "picked", handled_by: "panel" }],
  settings: [
    { name: "after", type: "choice", choices: ["5", "30"], default: "5" },
    { name: "loud", type: "boolean" },
  ],
  commands: [
    { name: "tidy", title: "Tidy" },
    { name: "sum", title: "Sum it up", palette: false },
  ],
  menus: [{ command: "sum", on: "actor.row" }],
  badges: [{ name: "notes", title: "Notes" }],
  status: [{ name: "kept", title: "Kept", command: "tidy" }],
});
const until = async (test: () => boolean, ms = 3000) => {
  const end = Date.now() + ms;
  while (!test()) {
    if (Date.now() > end) throw new Error("not within the time");
    await new Promise((r) => setTimeout(r, 10));
  }
};

describe("an app's backend on the fake Lighthouse", () => {
  let fake: FakeLighthouse;
  const seen: { panels: string[]; settings: unknown[]; kept: string[]; closed: string[] } = {
    panels: [],
    settings: [],
    kept: [],
    closed: [],
  };
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-app-test-"));

  function setup(lighthouse: Lighthouse) {
    lighthouse.instances.onOpen((here) => ({ title: path.basename(here.instance.folder || "") || "Probe" }));
    lighthouse.instances.onClose((here) => void seen.closed.push(here.instance.id));
    lighthouse.tools.handle("keep", async (here, args, caller) => {
      await here.events.insert([
        { type: "probe.kept", payload: { text: args.text }, properties: { by: caller.agent || "user" } },
      ]);
      await here.panels.tell({ said: `kept: ${String(args.text)}` });
      return `kept: ${String(args.text)}`;
    });
    lighthouse.tools.handle("fail", async (here, args) => {
      if (args.how === "busy") throw new Busy("its terminal is busy");
      if (args.how === "error") return ToolResult.error("no such note");
      return here.agents.send("someone", "hi"); // not attached, no message_actors: refused
    });
    lighthouse.agents.onAttached(async (here, agent) => {
      await here.agents.tell(`hello ${agent}`, { agent, author: "the probe" });
    });
    lighthouse.panels.onOpen((_, panel) => void seen.panels.push(panel));
    lighthouse.settings.onChange((s) => void seen.settings.push(s));
    lighthouse.requests.get("notes/<n>", (_here, query, { n }) => ({ n: Number(n), q: query }));
    lighthouse.requests.post("upload", (_here, body: Uint8Array) => ({ size: body.length }), { raw: true });
    lighthouse.requests.post("remind", (_here, body: { after?: number }, _v, request) => {
      if (typeof body.after !== "number" || body.after < 0) throw new Invalid("after: seconds");
      return { in: body.after, panel: request.panel };
    });
    lighthouse.requests.get("frames", () =>
      Response.stream(
        (function* () {
          yield [{ n: 0 }, new Uint8Array([0])];
          yield { head: { n: 1 }, data: new Uint8Array([0, 1]) };
          yield { done: true };
        })(),
      ),
    );
    lighthouse.requests.get("ticks", () =>
      Response.events(
        (async function* () {
          for (let i = 0; i < 3; i++) yield ["tick", { n: i }] as [string, unknown];
        })(),
      ),
    );
    lighthouse.requests.get("export", async (here) => {
      const file = path.join(await here.data.folder(), `${here.instance.id}.md`);
      fs.writeFileSync(file, "- milk\n");
      return Response.fileAt(file, { mediaType: "text/markdown", filename: "notes.md" });
    });
    lighthouse.requests.get("peek", (_here, query) => Response.fileAt(query.path));
    lighthouse.requests.handle((_here, request) => (request.path === "plain" ? "as text" : null));
    lighthouse.events.on(["probe.kept"], (_here, e: LighthouseEvent) => void seen.kept.push(String(e.payload.text)));
    lighthouse.edits.guard((_here, p) => (p.endsWith(".probe") ? "the probe holds it" : null));
    lighthouse.schedules.on("tidy", (due) => (due > 0 ? 60 : null));
    lighthouse.commands.handle("tidy", async (target) => {
      await lighthouse.status.set("kept", { text: "tidied", tip: `on ${String(target.point)}` });
      return { tidied: target.point };
    });
    lighthouse.commands.handle("sum", (target) => ({ summed: target.channel }));
    lighthouse.native.onLink((link) => (text) => {
      if (text !== null) link.send(`echo: ${text}`);
    });
  }

  before(async () => {
    fake = await FakeLighthouse.start(setup, { manifest: { ...MANIFEST, folder } });
  });
  after(async () => {
    await fake.close();
  });

  it("opens an instance, and calls its tool as an agent", async () => {
    const inst = await fake.open({ folder });
    assert.equal(inst.title, path.basename(folder));
    assert.equal(await fake.text(inst, "keep", { text: "milk" }, "c1"), "kept: milk");
    assert.deepEqual(fake.events("probe.kept"), [{ text: "milk" }]);
    assert.deepEqual(fake.told.at(-1), [inst.id, { said: "kept: milk" }]);
    await until(() => seen.kept.includes("milk")); // events.on: each instance's, as it comes
  });

  it("answers a refusal by its kind, and a tool it doesn't have as not_found", async () => {
    const inst = await fake.open();
    await assert.rejects(fake.tool(inst, "fail", { how: "busy" }), (e: { kind?: string }) => e.kind === "busy");
    assert.equal((await fake.tool(inst, "fail", { how: "error" })).isError, true);
    await assert.rejects(fake.tool(inst, "fail", {}), (e: { kind?: string }) => e.kind === "refused");
    assert.equal(fake.refused.at(-1)?.call, "agents.send");
    await assert.rejects(fake.tool(inst, "nope"), (e: { kind?: string }) => e.kind === "not_found");
  });

  it("tells an agent attached, into its context", async () => {
    const inst = await fake.open();
    await fake.attach(inst, "c1");
    const told = fake.rows.filter((r) => r.type === "context_stream");
    assert.deepEqual(told.at(-1)?.payload, { stream: "Probe", author: "the probe", text: "hello c1" });
    assert.equal(told.at(-1)?.properties.channel, "c1");
  });

  it("takes the agent as `agent` or `channel`, and refuses one that is no agent's id before anything is asked", async () => {
    // (DESIGN.md, "Agent, not actor": SDK_NAMES, pickAgent)
    const inst = await fake.open();
    await fake.attach(inst, "c1");
    await fake.attach(inst, "c2");
    const here = fake.lighthouse.at(inst);
    const told = () => fake.rows.filter((r) => r.type === "context_stream").map((r) => r.properties.channel);
    const before = told().length;
    await here.agents.tell("a", { agent: "c2" });
    await here.agents.tell("b", { channel: "c2" });
    assert.deepEqual(told().slice(before), ["c2", "c2"]);
    for (const o of [{ agent: "" }, { agent: "c1", channel: "c2" }])
      await assert.rejects(here.agents.tell("no", o as never), /agent/);
    assert.equal(told().length, before + 2); // (nothing told: never every attached one)
    for (const o of [{ agent: "" }, { agent: "c1", channel: "c2" }]) {
      assert.throws(() => here.events.on(["probe.kept"], () => {}, o as never), /agent/);
      assert.throws(() => fake.lighthouse.events.on(["probe.kept"], () => {}, o as never), /agent/);
    }
    here.events.on(["probe.kept"], () => {}, { agent: "c1" }).close();
    await assert.rejects(here.events.read(["probe.kept"], { agent: "" } as never), /agent: an agent's id/);
    assert.deepEqual(
      await here.events.read(["probe.kept"], { agent: "c1" }),
      await here.events.read(["probe.kept"], { channel: "c1" }),
    );
  });

  it("(1.18) lists which agents are the instance's own, as the platform says it", async () => {
    const inst = await fake.open();
    await fake.attach(inst, "c1");
    await fake.attach(inst, "c2", true); // (as its [[agents]] are made)
    const own = async () => {
      const rows = (await fake.lighthouse.at(inst).agents.list()) as { channel: string; own: boolean }[];
      return Object.fromEntries(rows.map((r) => [r.channel, r.own]));
    };
    assert.deepEqual(await own(), { c1: false, c2: true });
    await fake.detach(inst, "c2");
    await fake.attach(inst, "c2");
    assert.deepEqual(await own(), { c1: false, c2: false });
  });

  it("answers its panel's requests: routes, JSON in and out, refusals by status, raw bodies", async () => {
    const inst = await fake.open();
    const panel = await fake.panelOpen(inst);
    assert.deepEqual(seen.panels, [panel]);
    assert.deepEqual(await fake.json(inst, "GET", "notes/3", undefined, { query: { a: "1" } }), [
      200,
      { n: 3, q: { a: "1" } },
    ]);
    assert.deepEqual(await fake.json(inst, "POST", "remind", { after: 5 }, { panel }), [200, { in: 5, panel }]);
    const [status, got] = await fake.json(inst, "POST", "remind", { after: -1 });
    assert.deepEqual([status, (got as { error: string }).error], [400, "invalid"]);
    assert.equal((await fake.request(inst, "DELETE", "notes/3")).status, 404); // (its other methods: requests.handle's)
    const up = await fake.request(inst, "POST", "upload", { body: new Uint8Array([1, 2, 3]) });
    assert.deepEqual(up.json(), { size: 3 });
    assert.equal((await fake.request(inst, "GET", "plain")).text(), "as text");
    assert.equal((await fake.request(inst, "GET", "nothing")).status, 404);
  });

  it("streams frames and server-sent events, and serves a file only where it may", async () => {
    const inst = await fake.open({ folder });
    const frames = await fake.request(inst, "GET", "frames");
    const got: unknown[] = [];
    for await (const f of frames.items!) got.push(f);
    assert.deepEqual(got, [
      [{ n: 0 }, new Uint8Array([0])],
      [{ n: 1 }, new Uint8Array([0, 1])],
      [{ done: true }, null],
    ]);
    const ticks = await fake.request(inst, "GET", "ticks");
    const told: unknown[] = [];
    for await (const t of ticks.items!) told.push(t);
    assert.deepEqual(told, [
      ["tick", { n: 0 }],
      ["tick", { n: 1 }],
      ["tick", { n: 2 }],
    ]);
    const file = await fake.request(inst, "GET", "export");
    assert.equal(fs.readFileSync(file.file!.path, "utf8"), "- milk\n");
    await assert.rejects(
      fake.request(inst, "GET", "peek", { query: { path: "/etc/hosts" } }),
      (e: { kind?: string }) => e.kind === "refused",
    );
  });

  it("tells its settings' changes, guards its files, runs its schedules, takes a native link", async () => {
    assert.deepEqual(await fake.lighthouse.settings.get(), { after: "5", loud: false });
    await fake.setSettings({ after: "30" });
    assert.deepEqual(seen.settings.at(-1), { after: "30", loud: false });
    await assert.rejects(fake.setSettings({ after: "7" }), (e: { kind?: string }) => e.kind === "invalid");
    const inst = await fake.open();
    assert.equal(await fake.guard(inst, "/x/a.probe", "c1"), "the probe holds it");
    assert.equal(await fake.guard(inst, "/x/a.md", "c1"), null);
    assert.equal(await fake.scheduled("tidy", 100), 60);
    assert.equal(await fake.scheduled("none"), null);
    assert.equal(await fake.takesOver(inst), 1);
    const link = await fake.native();
    const back: unknown[] = [];
    link.items.on((t) => back.push(t));
    link.send("ping");
    await until(() => back.length > 0);
    assert.deepEqual(back, ["echo: ping"]);
    link.close();
  });

  it("runs its commands where its manifest offers them, and sets its badges and status (1.4)", async () => {
    assert.deepEqual(await fake.command("tidy"), { tidied: "palette" });
    assert.deepEqual(fake.status.get("kept"), { text: "tidied", tip: "on palette" });
    assert.deepEqual(await fake.command("tidy", { point: "status", item: "kept" }), { tidied: "status" });
    assert.deepEqual(await fake.command("sum", { point: "actor.row", channel: "c1", group: "g" }), { summed: "c1" });
    await assert.rejects(fake.command("sum"), (e: { kind?: string }) => e.kind === "refused"); // not in the palette
    const inst = await fake.open();
    await fake.attach(inst, "c1");
    const here = fake.lighthouse.at(inst);
    await here.badges.set("notes", "c1", { value: "3", tip: "3 notes" });
    assert.deepEqual(fake.badges.get(`${inst.id} notes c1`), { value: "3", tip: "3 notes" });
    await here.badges.set("notes", "c1");
    assert.equal(fake.badges.size, 0);
    await assert.rejects(here.badges.set("notes", "c9", { value: "1" }), Refused); // not attached, no `actors`
    await assert.rejects(here.badges.set("todo", "c1", { value: "1" }), Refused); // not declared
    await assert.rejects(here.badges.set("notes", "c1", { value: "x".repeat(17) }), Invalid);
  });

  it("is the object of the definition's calls: bound, unbound, the system tier refused to it", async () => {
    const g = fake.lighthouse;
    assert.equal(g.app, "probe");
    assert.equal(g.label, "Probe");
    assert.ok(g.has("agents.interrupt") && g.has("docs.clearZone") && !g.has("agents.view"));
    await assert.rejects((g as unknown as { agents: { send(): Promise<unknown> } }).agents.send(), Invalid);
    const inst = await fake.open();
    const here = await g.at(inst.id);
    assert.equal(here.instance.id, inst.id);
    await assert.rejects(g.at("nope"), NotFound);
    assert.deepEqual(await here.agents.attached(), []);
    await assert.rejects(here.notices.send(1 as unknown as string), Invalid); // its arguments' types, checked
    await assert.rejects(
      system
        .at(here)
        .agents.view("c1")
        .done.then((e) => Promise.reject(e)),
      Refused,
    );
    await here.instances.close();
    assert.deepEqual(fake.closed, [inst.id]);
    assert.ok(seen.closed.includes(inst.id));
  });

  it("its errors are each kind's class", () => {
    for (const [e, kind] of [
      [new Busy("x"), "busy"],
      [new Refused("x"), "refused"],
      [new NotFound("x"), "not_found"],
    ] as const) {
      assert.ok(e instanceof LighthouseError);
      assert.equal(e.kind, kind);
    }
    assert.ok(new Busy("x") instanceof Refused);
  });
});

describe("connect() in a process an app started", () => {
  it("refuses, saying how to test it: a child of an app's is no app of its own (step 28)", async () => {
    const { connect } = await import("./index.ts");
    process.env.LIGHTHOUSE_APP_PARENT = "plain";
    try {
      await assert.rejects(connect(), (e: { kind?: string }) => e.kind === "not_started");
    } finally {
      delete process.env.LIGHTHOUSE_APP_PARENT;
    }
  });
});

describe("one of Lighthouse's own apps", () => {
  it("makes the system tier's calls, which its hello lists", async () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-first-party-"));
    const folder = path.join(root, "pane");
    fs.mkdirSync(folder);
    fs.writeFileSync(path.join(folder, "app.toml"), 'name = "pane"\nlabel = "Pane"\n[capabilities]\nchat = true\n');
    process.env.LIGHTHOUSE_FIRST_PARTY_APPS = root;
    try {
      const fake = await FakeLighthouse.start(() => {}, { folder });
      assert.ok(fake.lighthouse.has("agents.view") && fake.lighthouse.has("system.agents.terminal"));
      fake.pane.setView("c1", { turns: 1 });
      const here = fake.lighthouse.at(await fake.open());
      const view = system.at(here).agents.view("c1");
      const it = view[Symbol.asyncIterator]();
      assert.deepEqual((await it.next()).value, { chat: { turns: 1 } });
      view.close();
      assert.deepEqual(await system.at(here).agents.send("c9", "hi", { cid: "s1" }), {
        channel: "c9",
        queued: false,
        terminal: false,
      });
      assert.ok(!fake.lighthouse.has("home.watch")); // (the shell's: not asked)
      await assert.rejects(system.at(here).home.read(), Refused);
      // bound to no instance (its panels bound to none: Chat's), the agent's group named
      fake.platform.answers["agents.events"] = (a: Record<string, unknown>) => ({ asked: a });
      assert.deepEqual(await system.of(fake.lighthouse).agents.events("c1", { group: "g", limit: 2 }), {
        asked: { channel: "c1", group: "g", limit: 2 },
      });
      assert.equal(fake.platform.calls.at(-1)?.args.instance, undefined);
      await fake.close();
    } finally {
      delete process.env.LIGHTHOUSE_FIRST_PARTY_APPS;
    }
  });

  it("makes the shell's: the home read and followed, a stream told what is pushed, apps listed and closed", async () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-first-party-"));
    const folder = path.join(root, "side");
    fs.mkdirSync(folder);
    const caps = ["home", "organize", "layout", "config", "manage_apps", "notifications"];
    fs.writeFileSync(
      path.join(folder, "app.toml"),
      `name = "side"\nlabel = "Side"\n[capabilities]\n${caps.map((c) => `${c} = true`).join("\n")}\n`,
    );
    process.env.LIGHTHOUSE_FIRST_PARTY_APPS = root;
    try {
      const fake = await FakeLighthouse.start(() => {}, { folder });
      assert.ok(fake.lighthouse.has("home.watch") && !fake.lighthouse.has("layout.show")); // (the page's: no backend's)
      const inst = await fake.open();
      const shell = system.at(fake.lighthouse.at(inst));
      assert.deepEqual((await shell.home.read({ topics: ["gatherers"] })) as unknown, { gatherers: [], now: 0 });
      const watch = shell.home.watch({ topics: ["gatherers"] });
      const items = watch[Symbol.asyncIterator]();
      const first = (await items.next()).value as { home: unknown; v: number };
      assert.deepEqual(first.home, { gatherers: [], now: 0 });
      fake.shell.setHome({ ...fake.shell.homeData, now: 5, gatherers: [{ name: "g", agents: [] }] });
      assert.deepEqual((await items.next()).value, {
        home: { gatherers: [{ name: "g", agents: [] }], now: 5 },
        v: first.v + 1,
      });
      watch.close();
      fake.answers["apps.watch"] = { name: "", attached: [] };
      const word = shell.apps.watch("g", "i9");
      const said = word[Symbol.asyncIterator]();
      assert.deepEqual((await said.next()).value, { name: "", attached: [] });
      fake.shell.push("apps.watch", { closed: "user" });
      assert.deepEqual((await said.next()).value, { closed: "user" });
      word.close();
      const listed = (await shell.apps.list({ group: inst.gatherer })) as { instances: { id: string }[] };
      assert.deepEqual(
        listed.instances.map((i) => i.id),
        [inst.id],
      );
      assert.equal(await shell.apps.close("g", "other"), null);
      assert.deepEqual(fake.closed, ["other"]);
      assert.deepEqual(await shell.tree.move("group:h", { items: ["c1"], group: "g", plan: true }), {});
      await fake.close();
    } finally {
      delete process.env.LIGHTHOUSE_FIRST_PARTY_APPS;
    }
  });
});

describe("(1.25) a caller handed with its agent named either way", () => {
  it("reads `agent`, else `channel` (a platform before 1.25), the same id both ways", () => {
    for (const said of [{ agent: "c1", channel: "c1" }, { agent: "c1" }, { channel: "c1" }]) {
      const c = callerOf({ ...said, gatherer: "g" });
      assert.deepEqual([c.agent, c.channel, c.gatherer], ["c1", "c1", "g"], JSON.stringify(said));
    }
    assert.equal(callerOf({ gatherer: "g" }).agent, null); // (the user's, from a panel)
  });
});
