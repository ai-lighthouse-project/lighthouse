// The panel kit (frontend/packages/kit/src/lighthouse.js, served to each panel at /_lighthouse/lighthouse.js), loaded as a panel
// loads it, in a frame whose page and whose own connection to the platform this test plays: its `lighthouse` object has
// the definition's calls and handlers (@lighthouse/protocol's, from lighthouse_interface's definition) -- each call for both
// sides over the panel's own connection, in lighthouse_interface's protocol, the page's (`ui`) by postMessage -- and
// nothing else: the old kit (AgApp.connect()) is gone.
import { CALLS, HANDLERS, PROTOCOL, SYSTEM } from "@lighthouse/protocol";
import { beforeEach, describe, expect, it } from "vitest";
import { calls, camel, frame, sent, tick, type Fn, type Frame, type Obj, type Posted } from "./in-frame";

describe("the panel's lighthouse object", () => {
  let f: Frame;
  let g: Obj;
  beforeEach(async () => {
    f = frame();
    g = await f.Lighthouse.connect();
  });

  it("is bound to the instance, over its own connection, whose id the page is told", () => {
    expect(calls(f, "_hello")[0].args).toEqual({ protocol: PROTOCOL });
    expect(f.url).toBe("ws://127.0.0.1:51234/_lighthouse/ws?gatherer=g&instance=i1");
    expect(calls(f, "_ready")[0].args).toEqual({ conn: "k1" });
    expect(g.protocol).toBe(PROTOCOL);
    expect(g.instance).toMatchObject({ app: "notes", group: "g", id: "i1" });
    expect((g as unknown as { origin: string }).origin).toBe("http://127.0.0.1:4200"); // (its connection's hello's)
  });

  it("has every call the definition gives a panel, by its name, and every handler it registers -- nothing more", () => {
    const want: Record<string, string[]> = {};
    for (const name of Object.keys(CALLS)) {
      const [part, what] = name.split(".");
      (want[part] ||= []).push(camel(what));
    }
    for (const h of Object.values(HANDLERS)) {
      const [part, what] = h.as.split(".");
      (want[part] ||= []).push(camel(what));
    }
    (want.agents ||= []).push("tell"); // the kit's own (lighthouse.js's "THE KIT'S OWN")
    (want.events ||= []).push("on");
    (want.ui ||= []).push("followPress");
    const own = ["protocol", "instance", "origin", "request", "stream", "has", "url", "popup", "system"]; // system: the tier apart, below
    const parts = Object.keys(g).filter((k) => !own.includes(k));
    expect(parts.sort()).toEqual(Object.keys(want).sort());
    for (const k of ["request", "stream", "has", "url"])
      expect(typeof (g as unknown as Record<string, unknown>)[k]).toBe("function");
    expect((g as unknown as Record<string, unknown>).popup).toBeNull(); // (a panel: none; a popup's page, its own)
    for (const [part, members] of Object.entries(want)) {
      expect(Object.keys(g[part]).sort(), part).toEqual(members.sort());
      for (const m of members) expect(typeof g[part][m], `${part}.${m}`).toBe("function");
    }
    expect(CALLS["panels.tell"]).toBeUndefined(); // the backend's own calls are not the panel's
    // window.Lighthouse alone: the old kit (window.AgApp) gone
    expect(f.globals).toEqual([]);
  });

  it("keeps the system tier's calls apart, under lighthouse.system, and says them only where its hello lists them", () => {
    const system = SYSTEM;
    expect(Object.keys(system)).toContain("agents.view");
    const sys = (g as unknown as { system: Record<string, Record<string, unknown>> }).system;
    for (const name of Object.keys(system)) {
      const [part, what] = name.split(".");
      expect(typeof sys[part][camel(what)], name).toBe("function");
    }
    expect(Object.isFrozen(sys)).toBe(true);
    const has = (g as unknown as { has: (name: string) => boolean }).has;
    expect(has("system.agents.view")).toBe(false); // (no hello of the panel's connection lists it here)
  });

  it("sends each call for both sides over its connection, by its name, its parameters in order, its options by name", async () => {
    f.served["agents.send"] = (a) => ({ channel: a.channel });
    expect(await g.agents.send("c1", "hi")).toEqual({ channel: "c1" });
    const [one] = sent(f, "agents.send");
    expect(one).toMatchObject({ call: "agents.send", args: { channel: "c1", text: "hi" } });
    expect(Number(one.id) % 2).toBe(1); // the panel's ids: odd
    await g.events.read(["notes.changed"], { after: 40, limit: undefined });
    expect(sent(f, "events.read")[0]).toMatchObject({
      id: Number(one.id) + 2,
      args: { types: ["notes.changed"], after: 40 },
    });
    await g.docs.clearZone("/w/a.tex", "/w");
    expect(sent(f, "docs.clear_zone")[0].args).toEqual({ path: "/w/a.tex", root: "/w" });
    expect(calls(f, "agents.send")).toHaveLength(0); // none of them to the page
  });

  it("asks the page what acts on the page", async () => {
    await g.ui.nativeRelease();
    await g.ui.focus("c1");
    expect(calls(f, "ui.native_release")).toHaveLength(1);
    expect(calls(f, "ui.focus")[0].args).toEqual({ channel: "c1" });
    expect(sent(f, "ui.focus")).toHaveLength(0);
  });

  it("asks the page the system tier's calls of the page's (layout's, notify's), its streams the page's", async () => {
    const sys = (g as unknown as { system: Record<string, Record<string, Fn>> }).system;
    await sys.layout.show("g", "c1", { keys: { alt: true } });
    expect(calls(f, "layout.show")[0].args).toEqual({ group: "g", item: "c1", keys: { alt: true } });
    expect(sent(f, "layout.show")).toHaveLength(0); // (none over the panel's connection)
    const got: unknown[] = [];
    const s = sys.layout.watch((v: unknown) => got.push(v)) as unknown as { close(): void };
    await tick();
    const [asked] = calls(f, "layout.watch") as (Posted & { stream?: boolean })[];
    expect(asked.stream).toBe(true);
    f.push({ re: asked.id, item: { tabs: [], shown: [], front: true } });
    expect(got).toEqual([{ tabs: [], shown: [], front: true }]);
    s.close();
    expect(calls(f, "_close")[0].args).toEqual({ id: asked.id });
    expect(sent(f, "layout.watch")).toHaveLength(0);
    const has = (g as unknown as { has: (name: string) => boolean }).has;
    expect(has("system.layout.show")).toBe(false); // (the page's hello lists none of them here)
  });

  it("says the page's system calls where the page's hello lists them", async () => {
    const h = frame();
    const hello = h.answers._hello;
    h.answers._hello = (a) => ({ ...(hello(a) as Record<string, unknown>), calls: ["ui.focus", "layout.show"] });
    const own = (await h.Lighthouse.connect()) as unknown as { has: (name: string) => boolean };
    expect(own.has("system.layout.show")).toBe(true);
    expect(own.has("system.layout.watch")).toBe(false);
    expect(own.has("system.home.watch")).toBe(false); // (the connection's: its hello lists none here)
  });

  it("carries bytes in a frame of their own after the message, and gives them back as bytes", async () => {
    await g.docs.edit("/w/a", "/w", new Uint8Array([1, 2, 3]));
    expect(sent(f, "docs.edit")[0].args).toEqual({ path: "/w/a", root: "/w", update: new Uint8Array([1, 2, 3]) });
    const items: unknown[] = [];
    g.docs.open("/w/a", "/w", 7, (it: unknown) => items.push(it));
    await tick();
    const asked = sent(f, "docs.open")[0];
    f.tell(
      { stream: asked.id, item: { event: "update", data: { update: { $bytes: [0, 2] } } } },
      new Uint8Array([9, 8]),
    );
    expect(items).toEqual([{ event: "update", data: { update: new Uint8Array([9, 8]) } }]);
  });

  it("refuses a call given too little, too much, or an option it doesn't take, without asking anyone", async () => {
    const n = f.sent.length;
    await expect(g.agents.send("c1")).rejects.toThrow("lighthouse.agents.send: text required");
    await expect(g.agents.attach("c1", {}, 3)).rejects.toThrow(/arguments/);
    await expect(g.agents.start("go", { harnes: "codex" })).rejects.toThrow("no option harnes");
    expect(f.sent.length).toBe(n);
  });

  it("rejects with the platform's refusal, its kind kept", async () => {
    f.served["agents.interrupt"] = () => ({ error: "refused", message: "Notes may not message its agents" });
    await expect(g.agents.interrupt("c1")).rejects.toMatchObject({
      kind: "refused",
      message: "Notes may not message its agents",
    });
  });

  it("gives a stream's items as they come, to `for await` and to a function, and cancels it", async () => {
    const got: unknown[] = [];
    const s = g.events.subscribe(["x"], { after: 3 }, (row: unknown) => got.push(row)) as unknown as {
      close(): void;
      done: Promise<unknown>;
    } & AsyncIterable<unknown>;
    await tick();
    const asked = sent(f, "events.subscribe")[0];
    expect(asked.args).toEqual({ types: ["x"], after: 3 });
    const it = s[Symbol.asyncIterator]();
    f.tell({ stream: asked.id, item: { row_id: 4 } });
    expect(await it.next()).toEqual({ value: { row_id: 4 }, done: false });
    expect(got).toEqual([{ row_id: 4 }]);
    s.close();
    expect(f.sent.at(-1)).toEqual({ cancel: asked.id });
    expect(await s.done).toBeNull();
    f.tell({ stream: asked.id, item: { row_id: 5 } }); // after its end: none
    expect(got).toHaveLength(1);
  });

  it("ends a stream the platform ends, with why", async () => {
    const s = g.events.subscribe(["x"]) as unknown as { done: Promise<Error | null> };
    await tick();
    f.tell({ stream: sent(f, "events.subscribe")[0].id, error: "refused", message: "not types it may read" });
    expect((await s.done)?.message).toBe("not types it may read");
  });

  it("gives the theme and the agent in focus as they are, then as they change; its backend's word as it comes", async () => {
    const themes: unknown[] = [];
    g.ui.theme((t: unknown) => themes.push(t));
    await tick();
    f.push({ push: "theme", value: { mode: "light", vars: { "--bg": "#fff" } } });
    expect(themes).toEqual([
      { mode: "dark", vars: { "--bg": "#000" } },
      { mode: "light", vars: { "--bg": "#fff" } },
    ]);
    expect(document.documentElement.style.getPropertyValue("--bg")).toBe("#fff");
    const messages: unknown[] = [];
    g.ui.onMessage((m: unknown) => messages.push(m));
    await tick();
    f.tell({ stream: sent(f, "ui.on_message")[0].id, item: { hi: 1 } }); // over its connection
    expect(messages).toEqual([{ hi: 1 }]);
  });

  it("gives a native page's still pictures as the page pushes them, none before, and tells the page one drawn", async () => {
    const stills: unknown[] = [];
    g.ui.nativeStills((s: unknown) => stills.push(s));
    await tick();
    expect(stills).toEqual([]); // (no picture is now's: each comes as the desktop app sends it)
    f.push({ push: "still", value: { target: "T1", url: "data:image/png;base64,AA" } });
    f.push({ push: "still", value: { target: "T1", url: null } });
    expect(stills).toEqual([
      { target: "T1", url: "data:image/png;base64,AA" },
      { target: "T1", url: null },
    ]);
    expect(calls(f, "ui.native_stills")).toHaveLength(0); // the kit's own, from what the page pushes
    await g.ui.nativeDrawn("T1");
    expect(calls(f, "ui.native_drawn")[0].args).toEqual({ target: "T1" });
    expect(sent(f, "ui.native_drawn")).toHaveLength(0);
  });

  it("gives its group's actors as the page lists them, then as they change; to an app asking `actors` alone", async () => {
    const seen: unknown[] = [];
    g.ui.actors((a: unknown) => seen.push(a));
    await tick();
    const actor = { channel: "c1", name: { text: "Parser" }, status: ["idle", "Idle"] };
    f.push({
      push: "actors",
      value: {
        gatherers: [
          { name: "g", start_cwd: "/w/g", agents: [actor] },
          { name: "other", agents: [{ channel: "c9" }] },
        ],
        harnesses: [{ name: "claude", label: "Claude Code" }],
        home_dir: "/h",
        cwd: "/w",
      },
    });
    expect(seen).toEqual([
      { agents: [], harnesses: [], start_cwd: null, home_dir: "/h", cwd: "/w" },
      {
        agents: [actor],
        harnesses: [{ name: "claude", label: "Claude Code" }],
        start_cwd: "/w/g",
        home_dir: "/h",
        cwd: "/w",
      },
    ]);
    expect(calls(f, "ui.actors")).toEqual([]); // the kit's own: nothing asked of the page
    const other = frame();
    const hello = other.answers._hello;
    other.answers._hello = (a) => ({ ...(hello(a) as object), actors: null }); // an app not asking `actors`
    const g2 = await other.Lighthouse.connect();
    const s = g2.ui.actors() as unknown as { done: Promise<Error | null> };
    expect((await s.done)?.message).toMatch(/may not see the group's actors/);
  });

  it("answers its handlers' calls over its connection, holding one's until it is registered", async () => {
    f.tell({ id: 2, call: "link", args: { form: "page/<id>", values: { id: "k" }, part: "b" } });
    const links: unknown[] = [];
    g.links.onOpen((...a: unknown[]) => links.push(a));
    await tick();
    expect(links).toEqual([["page/<id>", { id: "k" }, "b"]]);
    expect(f.sent.find((m) => m.reply === 2)).toEqual({ reply: 2, value: null });
    const opened: unknown[] = [];
    g.intents.on("open-file", (d: unknown) => opened.push(d));
    f.tell({ id: 4, call: "intent", args: { kind: "open-file", data: { path: "/a" } } });
    f.tell({ id: 6, call: "intent", args: { kind: "open-url", data: {} } }); // none registered: held
    await tick();
    expect(opened).toEqual([{ path: "/a" }]);
    expect(f.sent.find((m) => m.reply === 6)).toBeUndefined();
  });

  it("says the page its page is drawn once it has connected -- once, after its hello (29.5: the page shows its frame then)", async () => {
    await new Promise((r) => setTimeout(r, 300));
    expect(calls(f, "_drawn")).toHaveLength(1);
    const ops = f.posted.map((m) => m.op);
    expect(ops.indexOf("_drawn")).toBeGreaterThan(ops.indexOf("_hello"));
    await f.Lighthouse.connect(); // (connected again: not said again)
    await new Promise((r) => setTimeout(r, 300));
    expect(calls(f, "_drawn")).toHaveLength(1);
  });

  it("does not say it is drawn before it has connected", async () => {
    const h = frame();
    h.answers._hello = () => new Promise(() => {}); // (the page's hello never answered)
    void h.Lighthouse.connect().catch(() => {});
    await new Promise((r) => setTimeout(r, 300));
    expect(calls(h, "_drawn")).toHaveLength(0);
  });

  it("opens its connection as it says hello to the page, and is connected once both have answered", async () => {
    const h = frame();
    let answer: () => void = () => {};
    const hello = h.answers._hello!;
    h.answers._hello = (a) => new Promise((r) => (answer = () => r(hello(a)))); // (the page's answer held)
    h.answers._ready = () => new Promise(() => {}); // (never answered: not waited for)
    let connected = false;
    const g2 = h.Lighthouse.connect().then((x) => ((connected = true), x));
    await tick();
    expect(h.sockets.map((s) => s.url)).toEqual(["ws://127.0.0.1:51234/_lighthouse/ws?gatherer=g&instance=i1"]);
    expect(calls(h, "_ready")[0].args).toEqual({ conn: "k1" }); // (its hellos exchanged: the page told, after its own)
    expect(h.posted.map((m) => m.op)).toEqual(["_hello", "_ready"]);
    expect(connected).toBe(false); // (the page's hello not answered yet)
    answer();
    expect((await g2).instance).toMatchObject({ app: "notes", id: "i1" });
    expect(h.sockets.filter((s) => s.closed)).toEqual([]);
  });

  it("closes its connection when the page refuses its hello, and opens one anew on a later connect", async () => {
    const h = frame();
    const hello = h.answers._hello!;
    h.answers._hello = () => {
      throw new Error("not this panel");
    };
    await expect(h.Lighthouse.connect()).rejects.toThrow("not this panel");
    await tick();
    expect(h.sockets).toEqual([{ url: expect.stringContaining("/_lighthouse/ws?"), closed: true }]);
    h.answers._hello = (a) => ({ ...(hello(a) as object), protocol: "0.1" }); // (a page of another major)
    await expect(h.Lighthouse.connect()).rejects.toThrow(/speaks protocol 0.1/);
    await tick();
    expect(h.sockets.map((s) => s.closed)).toEqual([true, true]);
    h.answers._hello = hello;
    const g2 = await h.Lighthouse.connect();
    expect(h.sockets.map((s) => s.closed)).toEqual([true, true, false]);
    h.served["agents.attached"] = () => ["c1"];
    expect(await g2.agents.attached()).toEqual(["c1"]); // (over the one opened now)
    expect(calls(h, "_ready").at(-1)!.args).toEqual({ conn: "k3" });
  });

  it("opens its connection again once it has gone, failing what it carried, the page told its new id", async () => {
    const said: unknown[] = [];
    g.ui.onMessage((m: unknown) => said.push(m));
    const waiting = g.agents.attached();
    f.drop();
    await expect(waiting).rejects.toMatchObject({ kind: "gone" }); // what it carried, failed
    await expect(g.agents.attached()).rejects.toMatchObject({ kind: "gone" }); // and what comes till it is back
    await new Promise((r) => setTimeout(r, 1100));
    expect(calls(f, "_ready").map((m) => m.args.conn)).toEqual(["k1", "k2"]);
    f.tell({ stream: sent(f, "ui.on_message").at(-1)!.id, item: { back: true } }); // its messages followed again
    expect(said).toEqual([{ back: true }]);
  });

  it("answers a tool its panel handles, and fails one it doesn't", async () => {
    g.tools.handle(
      "add",
      (args: unknown, caller: unknown) => `added ${JSON.stringify(args)} for ${JSON.stringify(caller)}`,
    );
    f.tell({ id: 8, call: "panel_tool", args: { tool: "add", args: { x: 1 }, caller: {} } });
    f.tell({ id: 10, call: "panel_tool", args: { tool: "nope", args: {}, caller: {} } });
    await tick();
    expect(f.sent.find((m) => m.reply === 8)).toEqual({
      reply: 8,
      value: { content: [{ type: "text", text: 'added {"x":1} for {}' }] },
    });
    expect(f.sent.find((m) => m.reply === 10)).toMatchObject({ value: { isError: true } });
  });
});
