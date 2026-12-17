// The fake Lighthouse (testing.ts): a panel's `lighthouse` in memory -- each call checked as the platform checks it, answered
// by what the test gives or by defaults, recorded; its streams pushed into by the test; its handlers driven; and the
// connection dropped and opened again, as a platform restarting does.
import { failure } from "@lighthouse/protocol";
import { describe, expect, it } from "vitest";
import { FakeLighthouse } from "./testing";

const tick = () => new Promise((r) => setTimeout(r, 0));
const NOTES = { name: "notes", label: "Notes", capabilities: { notify: true }, events: [{ name: "notes.added" }] };

describe("the fake's calls", () => {
  it("answers each by default, by a value or by a function, and records it", async () => {
    const fake = new FakeLighthouse({ manifest: NOTES, attached: ["c1"] });
    const g = fake.lighthouse;
    expect(await g.agents.attached()).toEqual(["c1"]);
    expect(await g.agents.transcript("c1").catch((e) => e.kind)).toBe("refused"); // no `transcript` asked
    fake.answers["agents.list"] = [{ channel: "c1" }];
    expect(await g.agents.list()).toEqual([{ channel: "c1" }]);
    fake.answers["agents.state"] = (a: { channel: string }) => ({ status: "running", name: a.channel });
    expect(await g.agents.state("c1")).toEqual({ status: "running", name: "c1" });
    expect(await g.notices.send("Saved", { text: "a note" })).toBe("n1");
    expect(await g.instances.close()).toBeNull(); // (answers nothing: null)
    expect(fake.made("notices.send")).toEqual([{ title: "Saved", text: "a note" }]);
    expect(fake.calls.map((c) => c.call)).toEqual([
      "agents.attached",
      "agents.transcript",
      "agents.list",
      "agents.state",
      "notices.send",
      "instances.close",
    ]);
    expect(g.instance).toMatchObject({ app: "notes", label: "Notes", group: "g", id: "i1" });
    expect(g.url("api/x", { a: 1 })).toBe("/api/x?a=1&gatherer=g&instance=i1");
  });

  it("refuses what the platform refuses, by the same check", async () => {
    const fake = new FakeLighthouse({ manifest: NOTES, attached: ["c1"] });
    const g = fake.lighthouse;
    const kind = (p: Promise<unknown>) =>
      p.then(
        () => "allowed",
        (e: { kind: string }) => e.kind,
      );
    expect(await kind(g.agents.send("c1", "hi"))).toBe("refused"); // no message_agents
    expect(await kind(g.events.insert([{ type: "notes.removed", payload: {} }]))).toBe("refused"); // not declared
    expect(await kind(g.events.insert([{ type: "notes.added", payload: { text: "x" } }]))).toBe("allowed");
    expect(await kind(g.system.agents.detail("c9"))).toBe("not_found"); // the system tier: not served to it
    expect(await kind(g.agents.state(3 as unknown as string))).toBe("invalid");
    expect(fake.refused.map((r) => [r.call, r.kind])).toEqual([
      ["agents.send", "refused"],
      ["events.insert", "refused"],
      ["agents.detail", "not_found"],
      ["agents.state", "invalid"],
    ]);
  });

  it("serves the system tier to Lighthouse's own app, and only the calls it is told to serve", async () => {
    const own = new FakeLighthouse(); // first party, asking every system capability
    expect(own.lighthouse.has("system.agents.terminal")).toBe(true);
    await own.lighthouse.system.agents.type("c9", new Uint8Array([104, 105]));
    expect(own.made("agents.type")).toEqual([{ channel: "c9", data: new Uint8Array([104, 105]) }]);
    const notFirst = new FakeLighthouse({ manifest: { name: "copy", capabilities: { chat: true } } });
    expect(notFirst.lighthouse.has("system.agents.terminal")).toBe(false);
    const page = new FakeLighthouse({ instance: null, calls: ["agents.harnesses", "agents.terminal"] });
    expect(page.lighthouse.instance).toBeNull();
    expect(page.lighthouse.has("agents.harnesses") && !page.lighthouse.has("agents.list")).toBe(true);
    expect(await page.lighthouse.agents.list().catch((e) => e.kind)).toBe("not_found");
  });
});

describe("the fake's streams", () => {
  it("are the test's to push into, each recorded, closed from either side", async () => {
    const fake = new FakeLighthouse();
    const got: unknown[] = [];
    const s = fake.lighthouse.system.agents.terminal("c1", 80, 24, { open: true }, (item) => got.push(item));
    await tick();
    expect(fake.stream("agents.terminal").args).toEqual({ channel: "c1", cols: 80, rows: 24, open: true });
    fake.push("agents.terminal", { data: new Uint8Array([65]), at: 1, reset: true });
    fake.stream("agents.terminal").push({ exit: 0 });
    expect(got).toEqual([{ data: new Uint8Array([65]), at: 1, reset: true }, { exit: 0 }]);
    s.close();
    expect(fake.streams("agents.terminal")[0].closed).toBe(true);
    const again = fake.lighthouse.system.agents.terminal("c1", 80, 24);
    await tick();
    fake.stream("agents.terminal").end(failure("not_found", "no such terminal"));
    expect(((await again.done) as unknown as { kind: string }).kind).toBe("not_found");
  });

  it("gives what is now first, where the page does, and an answer's first item", async () => {
    const fake = new FakeLighthouse({ answers: { "agents.view": { chat: { version: "v1" } } } });
    const theme: unknown[] = [],
      view: unknown[] = [];
    fake.lighthouse.ui.theme((t) => theme.push(t));
    fake.lighthouse.system.agents.view("c1", (v) => view.push(v));
    await tick();
    expect(theme).toEqual([{ mode: "light", vars: {} }]);
    expect(view).toEqual([{ chat: { version: "v1" } }]);
  });

  it("answers the shell's system calls: the page's by default, the home as the test pushes it", async () => {
    const fake = new FakeLighthouse(); // first party, asking every system capability
    const g = fake.lighthouse;
    const shown: unknown[] = [],
      homes: unknown[] = [];
    g.system.layout.watch((s) => shown.push(s));
    g.system.home.watch({ topics: ["gatherers"] }, (h) => homes.push(h));
    await tick();
    expect(shown).toEqual([{ tabs: [], shown: [], front: true }]);
    fake.push("home.watch", { home: { gatherers: [], now: 1 }, v: 1 });
    expect(homes).toEqual([{ home: { gatherers: [], now: 1 }, v: 1 }]);
    expect(await g.system.config.look({ theme: "dark" })).toEqual({ theme: "dark", avatars: "acting" });
    expect(await g.system.notify.leave()).toBe("default");
    await g.system.layout.show("g", "c1", { keys: { alt: true } });
    expect(fake.made("layout.show")).toEqual([{ group: "g", item: "c1", keys: { alt: true } }]);
    const chatOnly = new FakeLighthouse({ manifest: { name: "chat", capabilities: { chat: true } }, firstParty: true });
    expect(await chatOnly.lighthouse.system.home.read().catch((e) => e.kind)).toBe("not_found"); // not served to it
  });
});

describe("the fake's events and connection", () => {
  it("keeps what is inserted for events.read and .subscribe, and events.on follows across a drop", async () => {
    const fake = new FakeLighthouse({ manifest: NOTES, attached: ["c1"] });
    const g = fake.lighthouse;
    const seen: unknown[] = [];
    const f = g.events.on(["notes.added"], (e) => seen.push(e.payload));
    await g.events.insert([{ type: "notes.added", payload: { n: 1 } }]);
    await tick();
    expect(seen).toEqual([{ n: 1 }]);
    expect(fake.rows).toHaveLength(1);
    fake.drop(); // the platform restarted: the stream gone, every call failing so
    expect(await g.agents.attached().catch((e) => e.kind)).toBe("gone");
    fake.reopen();
    await tick();
    await g.events.insert([{ type: "notes.added", payload: { n: 2 } }]);
    await tick();
    expect(seen).toEqual([{ n: 1 }, { n: 2 }]); // subscribed again from its place: none twice
    expect(f.position).toBe(2);
    f.close();
    await g.agents.tell("look", { channel: "c1" }).catch(() => {}); // a context type: `context` not asked
    expect(fake.refused.at(-1)).toMatchObject({ call: "events.insert", kind: "refused" });
  });

  it("drives the panel's handlers as Lighthouse calls them", async () => {
    const fake = new FakeLighthouse({ manifest: NOTES });
    const g = fake.lighthouse;
    g.tools.handle("add", (args) => `added ${String(args.text)}`);
    const opened: unknown[] = [];
    g.intents.on("open-file", (data) => opened.push(data));
    g.settings.onChange((s) => opened.push(s));
    expect(await fake.tool("add", { text: "milk" })).toEqual({ content: [{ type: "text", text: "added milk" }] });
    expect((await fake.tool("nope")).isError).toBe(true);
    await fake.intent("open-file", { path: "/a" });
    await fake.setSettings({ sort: "new" });
    expect(opened).toEqual([{ path: "/a" }, { sort: "new" }]);
    expect(await g.settings.get()).toEqual({ sort: "new" });
  });

  it("drives a drop on the panel, and records a drag's and the contributions' calls (1.4)", async () => {
    const fake = new FakeLighthouse({ manifest: NOTES, answers: { "ui.drag": { dropped: true, on: "page" } } });
    const g = fake.lighthouse;
    g.ui.onDrop((item) => (item as { kind: string }).kind === "actor");
    expect(await fake.dropOn({ kind: "actor", channel: "c1" }, 3, 4)).toBe(true);
    expect(await fake.dropOn({ kind: "text", text: "x" })).toBe(false);
    expect(await g.ui.drag({ kind: "text", text: "milk" }, 1, 2)).toEqual({ dropped: true, on: "page" });
    expect(fake.made("ui.drag")).toEqual([{ item: { kind: "text", text: "milk" }, x: 1, y: 2 }]);
  });

  it("follows a press as the kit does, ended by the page's word that it was let go elsewhere (1.4)", () => {
    const g = new FakeLighthouse({ manifest: NOTES }).lighthouse;
    const fake = new FakeLighthouse({ manifest: NOTES });
    const el = document.body.appendChild(document.createElement("div"));
    const pointer = (type: string, x: number, buttons = 1) =>
      window.dispatchEvent(Object.assign(new Event(type), { pointerId: 1, clientX: x, clientY: 0, buttons }));
    const moved: number[] = [];
    const ended: unknown[] = [];
    const follow = (gx: typeof g) =>
      gx.ui.followPress(el, { pointerId: 1 } as PointerEvent, {
        move: (ev) => moved.push(ev.clientX),
        end: (up) => ended.push(up && up.clientX),
      });
    follow(g);
    pointer("pointermove", 5);
    pointer("pointerup", 7, 0);
    follow(fake.lighthouse);
    pointer("pointermove", 9);
    fake.released();
    pointer("pointermove", 11);
    expect(moved).toEqual([5, 9]);
    expect(ended).toEqual([7, null]);
  });
});
