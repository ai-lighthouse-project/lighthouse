// apps/: what the host keeps and checks -- its writes in order, held for a group with no log yet (apps/writes.ts); an
// app's events checked (apps/events.ts); notices (apps/notices.ts), contributions, settings, schedules, a file served.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { parseManifest as parsed, Streamed as PeerStreamed, type Manifest } from "@lighthouse/protocol";
import { parse as parseToml } from "smol-toml";
import { callbacks } from "../src/apps/calls.ts";
import { Contributions } from "../src/apps/contributions.ts";
import { checkedInsert } from "../src/apps/events.ts";
import { made, settled, stillOpen } from "../src/apps/notices.ts";
import { Schedules } from "../src/apps/schedules.ts";
import { servedFile } from "../src/apps/backends/served_files.ts";
import { allowed, chooseOnTask, Settings } from "../src/apps/settings.ts";
import { Writer, type Write } from "../src/apps/event_writes.ts";
import { peerAnswer } from "../src/apps/backends/streamed.ts";
import type { Instance } from "../src/interfaces/apps.ts";
import { AppError, Streamed } from "../src/interfaces/dispatch.ts";
import { STATUS } from "../src/apps/backends/process.ts";
import { PANEL_HEADER } from "../src/apps/routes.ts";
import { kindOfError } from "../src/apps/words.ts";
import type { Apps } from "../src/apps/apps.ts";

const TMP = fs.realpathSync(process.env.TMPDIR || os.tmpdir());
/** A manifest from its TOML's text. */
const parseManifest = (text: string): Manifest => parsed(parseToml(text));
const inst = (id = "0123456789abcdef", app = "fake"): Instance => ({
  id,
  app,
  gatherer: "g",
  folder: null,
  title: "",
  data: {},
  name: "",
});

const MANIFEST = `
name = "fake"
label = "Fake"
version = "1"
description = "a fake"
instances = "many"
[backend]
command = ["node", "fake.mjs"]
[panel]
entry = "panel/index.html"
[[tools]]
name = "picked"
description = "what its panel has picked"
handled_by = "panel"
[[events]]
name = "fake.kept"
properties = ["by"]
[capabilities]
notify = true
context = true
`;

describe("the host's writes", () => {
  it("in order, a run of one group's in one insert; held for a group with no log yet, tried again once it has one", async () => {
    const db = path.join(fs.mkdtempSync(path.join(TMP, "gx-writes-")), "log.db");
    const inserts: { events: unknown[]; given: unknown }[] = [];
    const told: string[] = [];
    const w = new Writer(
      {
        db,
        log: async (op, args) => {
          if (op === "insert") inserts.push({ events: args.events as unknown[], given: args.given });
          return { rows: [] };
        },
        runsUnder: async (g) => g,
        say: () => {},
      },
      (g) => told.push(g),
    );
    const write = (n: number): Write => ({
      group: "g",
      properties: { app: "a", instance: `i${n}` },
      events: [{ type: "t", payload: { n } }],
      types: [],
    });
    w.put(write(1));
    await w.flush();
    assert.equal(inserts.length, 0, "no log yet: held");
    assert.equal(w.held.get("g")?.length, 1);
    fs.writeFileSync(db, "");
    w.put(write(2));
    w.put(write(3));
    await w.flush();
    for (let n = 0; n < 50 && w.held.size; n++) await new Promise((r) => setTimeout(r, 100));
    const all = inserts.flatMap((x) => x.events as { payload: { n: number } }[]).map((e) => e.payload.n);
    assert.deepEqual(all, [1, 2, 3]);
    assert.deepEqual(told, ["g", "g", "g"]);
    await w.close();
    fs.rmSync(path.dirname(db), { recursive: true, force: true });
  });

  it("an app's events checked: its own declared types, the host's properties none of its own, a context event's stream named", async () => {
    const m = parseManifest(MANIFEST);
    const i = { ...inst(), name: "work" };
    const [out, types] = await checkedInsert(
      m,
      i,
      [{ type: "fake.kept", payload: {}, properties: { by: "user" }, id: "x" }],
      null,
      async () => true,
      () => 5,
    );
    assert.deepEqual(out, [
      { type: "fake.kept", payload: {}, properties: { by: "user", app: "fake", instance: i.id }, id: `fake:${i.id}:x` },
    ]);
    assert.deepEqual(
      types.map((t) => t.name),
      ["fake.kept"],
    );
    const [said] = await checkedInsert(
      m,
      i,
      [{ type: "context_stream", payload: { stream: "Fake", author: "it", text: "hi" } }],
      null,
      async () => true,
      () => 5,
    );
    assert.equal((said[0].payload as Record<string, unknown>).stream, `Fake · work (${i.id})`);
    assert.equal((said[0].payload as Record<string, unknown>).group, "g");
    assert.equal((said[0].payload as Record<string, unknown>).timestamp, 5);
    await assert.rejects(
      checkedInsert(
        m,
        i,
        [{ type: "other.x", payload: {} }],
        null,
        async () => true,
        () => 5,
      ),
      /not an event type fake may insert/,
    );
    await assert.rejects(
      checkedInsert(
        m,
        i,
        [{ type: "fake.kept", payload: {}, properties: { app: "x" } }],
        null,
        async () => true,
        () => 5,
      ),
      /without the host's/,
    );
    await assert.rejects(
      checkedInsert(
        m,
        i,
        [{ type: "fake.kept", payload: {}, properties: { nope: 1 } }],
        null,
        async () => true,
        () => 5,
      ),
      /declares no property nope/,
    );
  });
});

describe("notices, contributions, settings, schedules, a file served", () => {
  it("a notice made, settled, still open until then", () => {
    const n = made("  Remind\nme ", "milk", "k1");
    assert.equal(n.title, "Remind me");
    assert.deepEqual(n.show, ["ag"]);
    assert.throws(() => made(""), /a title, please/);
    assert.throws(() => made("t", "", null, ["nope"]), /show is some of ag, system/);
    assert.deepEqual(settled("k1", "dismissed"), { key: "k1", how: "dismissed" });
    assert.deepEqual(settled("abcdef012345", "cleared"), { id: "abcdef012345", how: "cleared" });
    const open = stillOpen([
      ["app_notified", "i1", { ...n, at: 1 }],
      ["app_notified", "i1", { ...made("Two", "", "k2"), at: 2 }],
      ["app_notice_settled", "i1", { key: "k1", how: "dismissed" }],
    ]);
    assert.deepEqual(
      open.i1.map((x) => x.title),
      ["Two"],
    );
    assert.deepEqual(
      stillOpen([
        ["app_notified", "i1", { ...n, at: 1 }],
        ["app_closed", "i1", {}],
      ]),
      {},
    );
  });

  it("contributions: a badge set and taken off as its instance closes; watched as they change", async () => {
    const m = parseManifest(MANIFEST + `\n[[badges]]\nname = "b"\ntitle = "B"\n`);
    const c = new Contributions(() => new Map([["fake", m]]));
    const control = new AbortController();
    const seen: unknown[] = [];
    const watching = (async () => {
      for await (const now of c.watch(control.signal)) seen.push(now.badges.length);
    })();
    // (each change waited for as the watch sees it, not a fixed 20 ms: a slow loop merged changes it had not seen yet)
    const saw = async (n: number) => {
      const end = Date.now() + 30_000;
      while (seen.length < n && Date.now() < end) await new Promise((r) => setTimeout(r, 5));
      assert.equal(seen.length, n, `the watch saw ${JSON.stringify(seen)}`);
    };
    await saw(1);
    c.setBadge("fake", inst(), "b", "c1", "3", "three");
    await saw(2);
    c.closed(inst().id);
    await saw(3);
    control.abort();
    await watching;
    assert.deepEqual(seen, [0, 1, 0]);
  });

  it("settings: the reader's, else the default; a value it does not take refused; on_task as the user chose", async () => {
    const home = fs.mkdtempSync(path.join(TMP, "gx-settings-"));
    const m = parseManifest(
      `name = "n"\nlabel = "N"\naccess = "group"\n[[settings]]\nname = "after"\nlabel = "After"\ntype = "choice"\nchoices = ["5", "30"]\ndefault = "5"\nfrom_config = "x.after"\n`,
    );
    const s = new Settings(path.join(home, "app_settings.json"));
    const config = async () => ({ text: '[x]\nafter = "30"\n' });
    assert.deepEqual(await s.valuesOf(m, config), { after: "30" });
    assert.deepEqual(JSON.parse(fs.readFileSync(path.join(home, "app_settings.json"), "utf8")), {
      n: { settings: { after: "30" } },
    });
    await assert.rejects(s.setValues(m, { after: "10" }, config), /after: one of 5, 30, not '10'/);
    assert.deepEqual(await s.setValues(m, { after: "5" }, config), { after: "5" });
    assert.equal(allowed(m, "join"), false);
    assert.equal(chooseOnTask(s, m, "folder"), "folder");
    fs.rmSync(home, { recursive: true, force: true });
  });

  it("links (29.4): a group's app's open in a new window, a task's here, unless chosen; its default kept as none", () => {
    const home = fs.mkdtempSync(path.join(TMP, "gx-links-"));
    const file = path.join(home, "app_settings.json");
    const group = parseManifest(`name = "g"\nlabel = "G"\naccess = "group"\n`);
    const task = parseManifest(`name = "t"\nlabel = "T"\n`);
    const s = new Settings(file);
    assert.equal(s.linksOpen(group), "window");
    assert.equal(s.linksOpen(task), "here");
    assert.equal(s.chooseLinks(group, "tab"), "tab");
    assert.equal(s.chooseLinks(task, "window"), "window");
    assert.deepEqual(JSON.parse(fs.readFileSync(file, "utf8")), { g: { links: "tab" }, t: { links: "window" } });
    assert.equal(s.chooseLinks(group, "window"), "window"); // its default: none kept
    assert.deepEqual(JSON.parse(fs.readFileSync(file, "utf8")), { t: { links: "window" } });
    assert.throws(() => s.chooseLinks(task, "beside"), /links: one of window, tab, here/);
    fs.writeFileSync(file, JSON.stringify({ t: { links: "nowhere" } }));
    assert.equal(s.linksOpen(task), "here"); // a value no longer taken: its default
    fs.rmSync(home, { recursive: true, force: true });
  });

  it("schedules: first seen, run at its next time; due, run once its app is open; its retry kept", async () => {
    const home = fs.mkdtempSync(path.join(TMP, "gx-sched-"));
    const m = parseManifest(
      `name = "p"\nlabel = "P"\n[backend]\ncommand = ["x"]\n[[schedules]]\nname = "daily"\nat = ["09:00"]\ntimezone = "UTC"\n`,
    );
    const ran: number[] = [];
    let open = false;
    const s = new Schedules({
      host: {
        apps: () => new Map([["p", m]]),
        openApps: () => new Set(open ? ["p"] : []),
        backgroundApps: () => new Set(),
        scheduled: async (_a, _s, due) => (ran.push(due), ran.length === 1 ? 60 : null),
        load: async () => {},
      },
      file: path.join(home, "s.json"),
      clock: () => 0,
      wait: true,
    });
    const day = Date.UTC(2026, 0, 5) / 1000;
    assert.deepEqual(await s.tick(day + 8 * 3600), []);
    assert.deepEqual(await s.tick(day + 9 * 3600 + 10), [], "its app open nowhere: waits");
    open = true;
    assert.deepEqual(await s.tick(day + 9 * 3600 + 20), ["p/daily"]);
    assert.deepEqual(ran, [day + 9 * 3600]);
    assert.equal(s.state["p/daily"].retry_at, 0 + 60);
    fs.rmSync(home, { recursive: true, force: true });
  });

  it("a file served: under the folders it may serve, by its absolute path; else refused or not found", () => {
    const home = fs.mkdtempSync(path.join(TMP, "gx-served-"));
    fs.writeFileSync(path.join(home, "f.txt"), "x");
    const m = parseManifest(`name = "s"\nlabel = "S"\n`);
    assert.equal(servedFile(m, { path: path.join(home, "f.txt") }, [home]), path.join(home, "f.txt"));
    assert.throws(
      () => servedFile(m, { path: "rel.txt" }, [home]),
      (e: AppError) => e.status === 403,
    );
    assert.throws(
      () => servedFile(m, { path: "/etc/hosts" }, [home]),
      (e: AppError) => e.status === 403,
    );
    assert.throws(
      () => servedFile(m, { path: path.join(home, "none") }, [home]),
      (e: AppError) => e.status === 404,
    );
    fs.rmSync(home, { recursive: true, force: true });
  });
});

describe("ported from the Python server's own unit cases", () => {
  it("contributions: what every app contributes with its values; nothing of an app gone (test_app_contributions)", () => {
    const m = parseManifest(`
name = "beacon"
label = "Beacon"
[backend]
command = ["python", "backend.py"]
[[commands]]
name = "tidy"
title = "Tidy up"
icon = "sparkle"
[[commands]]
name = "sum"
title = "Sum it"
[[menus]]
command = "sum"
on = "actor.row"
when = "status == 'idle'"
[[badges]]
name = "notes"
title = "Notes about it"
[[status]]
name = "kept"
title = "Kept"
`);
    let found = new Map([["beacon", m]]);
    const c = new Contributions(() => found);
    let now = c.now();
    assert.deepEqual(
      now.commands.map((x) => x.name),
      ["tidy", "sum"],
    );
    assert.deepEqual(now.menus[0], { app: "beacon", command: "sum", on: "actor.row", when: "status == 'idle'" });
    assert.deepEqual([now.badges, now.status], [[], []]);
    c.setBadge("beacon", { id: "i1", gatherer: "g" }, "notes", "c1", "3", "three");
    c.setStatus("beacon", "kept", "4 notes");
    now = c.now();
    assert.deepEqual(now.badges, [
      {
        app: "beacon",
        label: "Beacon",
        badge: "notes",
        title: "Notes about it",
        icon: "",
        group: "g",
        channel: "c1",
        value: "3",
        tip: "three",
      },
    ]);
    assert.equal(now.status[0].text, "4 notes");
    c.closed("i1");
    assert.deepEqual(c.now().badges, []);
    found = new Map();
    assert.deepEqual(c.now(), { commands: [], menus: [], badges: [], status: [] });
  });

  it("a refusal's kind as the protocol says it: its own (busy), else its status's (test_lighthouse_dx_platform)", () => {
    assert.equal(kindOfError(new AppError("its terminal is busy", 409, "busy")), "busy");
    assert.equal(kindOfError(new AppError("not yours", 409)), "refused");
    assert.equal(STATUS.busy, 409);
    assert.equal(PANEL_HEADER, "x-lighthouse-panel");
  });
});

describe("an app's own agent, called back (application.start_app_agent)", () => {
  const SCRIBE = parseManifest(`
name = "scribe"
label = "Scribe"
version = "1"
instances = "many"
access = "task"
[agent]
offered = true
name = "Scribe · {folder}"
`);
  const NOTEPAD = parseManifest(`
name = "notepad"
label = "Notepad"
version = "1"
`);
  /** apps/' Host as start_app_agent reaches it, and the agent service, each call said. */
  function fakes() {
    const said: string[] = [];
    const own = new Map<string, [string, string]>();
    const host = {
      ownAgents: {
        put: (agent: string, app: string, id: string) => void own.set(agent, [app, id]),
        of: (agent: string) => own.get(agent) ?? null,
      },
      need: (name: string) => {
        const m = { scribe: SCRIBE, notepad: NOTEPAD }[name];
        if (!m) throw new AppError(`${name}: no such app`, 404);
        return { manifest: m };
      },
      places: {
        open: async (app: string, gatherer: string, folder: string) => {
          said.push(`open ${app} ${gatherer} ${folder}`);
          return { ...inst("1111222233334444", app), gatherer, folder };
        },
        close: async (gatherer: string, id: string) => void said.push(`close ${gatherer} ${id}`),
        link: async (_g: string, id: string, agent: string) => (said.push(`link ${id} ${agent}`), true),
        attach: async (_g: string, id: string, agent: string) => void said.push(`attach ${id} ${agent}`),
      },
    } as unknown as Apps;
    let refuse = false;
    const agents = {
      call: async (op: string, args: Record<string, unknown> = {}) => {
        said.push(`${op}${op === "start" ? ` ${JSON.stringify((args.spec as Record<string, unknown>).harness)}` : ""}`);
        if (op === "start" && refuse) throw Object.assign(new Error("no harness nope"), { kind: "invalid" });
        if (op === "start") return { agent: "a1" };
        if (op === "session") return { session_id: "a1", role: null };
        if (op === "has_calls") return true;
        return null;
      },
      feed: async () => {
        throw new Error("no feed");
      },
    };
    return { said, own, host, agents, refuse: () => (refuse = true) };
  }

  it("a new instance on the folder and its agent, the instance's own, linked and attached -> {agent, instance, directory}", async () => {
    const f = fakes();
    const start = callbacks(f.host, f.agents).start_app_agent as (a: Record<string, unknown>) => Promise<unknown>;
    const got = await start({ app: "scribe", group: "g", cwd: TMP, harness: "codex", model: null, name: "Writer" });
    assert.deepEqual(got, { agent: "a1", instance: "1111222233334444", directory: TMP });
    assert.deepEqual(f.own.get("a1"), ["scribe", "1111222233334444"]);
    assert.deepEqual(f.said.slice(0, 5), [
      `open scribe g ${TMP}`,
      'start "codex"',
      "link 1111222233334444 a1",
      "attach 1111222233334444 a1",
      "has_calls",
    ]);
  });

  it("what the app refuses, the agent layer's Refused in its words; an agent not started closes the instance", async () => {
    const f = fakes();
    const start = callbacks(f.host, f.agents).start_app_agent as (a: Record<string, unknown>) => Promise<unknown>;
    const refused = (message: string) => (err: unknown) =>
      err instanceof AppError && err.kind === "refused" && err.message === message;
    await assert.rejects(
      start({ app: "notepad", group: "g", cwd: TMP, harness: "codex" }),
      refused("Notepad has no agent of its own. Open it and put an agent in its task."),
    );
    await assert.rejects(start({ app: "nope", group: "g", cwd: TMP, harness: "codex" }), refused("nope: no such app"));
    const none = path.join(TMP, "gx-not-there-at-all");
    await assert.rejects(
      start({ app: "scribe", group: "g", cwd: none, harness: "codex" }),
      refused(`no directory ${none}`),
    );
    assert.deepEqual(f.said, []);
    f.refuse();
    await assert.rejects(start({ app: "scribe", group: "g", cwd: TMP, harness: "nope" }), refused("no harness nope"));
    assert.deepEqual(f.said, [`open scribe g ${TMP}`, 'start "nope"', "close g 1111222233334444"]);
    assert.equal(f.own.size, 0);
  });
});

describe("a stream answered to an app's backend", () => {
  it("is the protocol's stream: its items as they come, an item's failure its kind's, its cancel passed on", async () => {
    let cancelled = false;
    async function* items() {
      yield 1;
      yield 2;
      throw new AppError("no such agent", 404);
    }
    const got = peerAnswer(new Streamed(items(), () => void (cancelled = true)), (err) =>
      Object.assign(new Error((err as Error).message), { kind: kindOfError(err as AppError) }),
    );
    assert.ok(got instanceof PeerStreamed);
    const seen: unknown[] = [];
    await assert.rejects(
      (async () => {
        for await (const x of (got as PeerStreamed).items as AsyncIterable<unknown>) seen.push(x);
      })(),
      { message: "no such agent", kind: "not_found" },
    );
    assert.deepEqual(seen, [1, 2]);
    (got as PeerStreamed).cancel?.();
    assert.ok(cancelled);
    assert.deepEqual(
      peerAnswer({ a: 1 }, (e) => e),
      { a: 1 },
    );
  });
});
