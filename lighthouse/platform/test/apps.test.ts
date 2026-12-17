// apps/: an app's backend as a process of a real supervisor's (test/supervisor.ts; apps/backends/supervised.ts,
// backend.ts) -- its hello, a call each way, a backend ending mid-call (the call fails "gone", the supervisor starts it
// again and it is asked again), one speaking another major refused and not started again; a platform under no
// supervisor starting none, saying so; a panel's connection as apps/ follows it (apps/panels.ts over
// connections/dispatch/connection.ts) -- a tool its panel answers, the panel hanging up before it answers (the call's
// error "the panel went"), what its backend tells its panels, a handler the page hands a panel gone. (What the host
// keeps and checks: apps_kept.test.ts.)
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { parseManifest as parsed, type Manifest } from "@lighthouse/protocol";
import { parse as parseToml } from "smol-toml";
import { Backend } from "../src/apps/backends/backend.ts";
import { Apps } from "../src/apps/apps.ts";
import { Panels } from "../src/apps/panels.ts";
import { refusal } from "../src/apps/backends/connection.ts";
import { commandOf, environment, Log } from "../src/apps/backends/process.ts";
import { backendProcess, SupervisedProcess } from "../src/apps/backends/supervised.ts";
import { Hosted, backendOf, type Starts } from "../src/apps/hosted.ts";
import { encode, LineReader } from "../src/apps/backends/pipe.ts";
import { Dispatch } from "../src/connections/dispatch/dispatch.ts";
import { panelConnection } from "../src/connections/dispatch/protocol_connection.ts";
import type { AppPlaces, Instance } from "../src/interfaces/apps.ts";
import { AppError, type Bound, type Principal, type Transport } from "../src/interfaces/dispatch.ts";
import { Clock } from "../src/shared/clock.ts";
import { Home } from "../src/shared/home_folder.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";
import { NO_SUPERVISOR } from "../src/interfaces/services.ts";
import { PYTHON_ENV } from "../src/shared/app_python.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";

const TMP = fs.realpathSync(process.env.TMPDIR || os.tmpdir());
/** A manifest from its TOML's text. */
const parseManifest = (text: string): Manifest => parsed(parseToml(text));

/** A backend speaking the protocol by hand, over its stdin and stdout: `tool` "echo" answers its args, "die" ends the
 * process mid-call, "home" asks the platform's data.home first and answers what it said; "panels" asks panels.count. */
const FAKE = `
import readline from "node:readline";
const rl = readline.createInterface({ input: process.stdin });
const send = (m) => process.stdout.write(JSON.stringify(m) + "\\n");
send({ hello: { protocol: process.env.FAKE_PROTOCOL || "1.5", app: "fake", library: "fake 1" } });
const waiting = new Map();
let next = 1;
const text = (t) => ({ content: [{ type: "text", text: t }], isError: false });
rl.on("line", (line) => {
  const m = JSON.parse(line);
  if (m.hello) { process.stderr.write("calls: " + m.hello.calls.length + "\\n"); return; }
  if (m.reply !== undefined) { const w = waiting.get(m.reply); waiting.delete(m.reply); return w(m); }
  if (m.call === "open") return send({ reply: m.id, value: { title: "Fake " + m.args.instance.id.slice(0, 4), data: { n: 1 } } });
  if (m.call === "tool") {
    const tool = m.args.tool;
    if (tool === "die") process.exit(3);
    if (tool === "echo") return send({ reply: m.id, value: text(JSON.stringify(m.args.args)) });
    if (tool === "home") {
      const id = next; next += 2;
      waiting.set(id, (r) => send({ reply: m.id, value: text(String(r.value ?? r.message)) }));
      return send({ id, call: "data.home", args: {} });
    }
  }
  if (m.call) send({ reply: m.id, value: null });
});
`;

/** A backend in Python, by hand: its hello, then each tool call answered with the Python it runs on (and whether its
 * own environment's started it: OWN_PYTHON). */
const FAKE_PY = `
import json, os, sys
def send(m):
    sys.stdout.write(json.dumps(m) + "\\n")
    sys.stdout.flush()
send({"hello": {"protocol": "1.5", "app": "pyfake", "library": "fake 1"}})
for line in sys.stdin:
    m = json.loads(line)
    if "call" not in m:
        continue
    said = json.dumps({"python": os.path.realpath(sys.executable), "own": os.environ.get("OWN_PYTHON")})
    send({"reply": m["id"], "value": {"content": [{"type": "text", "text": said}], "isError": False} if m["call"] == "tool" else None})
`;

/** A program's path, found on the test's PATH. */
function onPath(name: string): string {
  for (const d of (process.env.PATH || "").split(path.delimiter)) {
    const p = path.join(d, name);
    if (d && fs.existsSync(p)) return p;
  }
  throw new Error(`no ${name} on PATH`);
}

let dir = "";
let sup: TestSupervisor;
before(async () => {
  dir = fs.mkdtempSync(path.join(TMP, "gx-apps-"));
  fs.writeFileSync(path.join(dir, "fake.mjs"), FAKE);
  sup = await startSupervisor("gx-apps-sup-");
});
after(() => {
  sup.stop();
  fs.rmSync(dir, { recursive: true, force: true });
});

const inst = (id = "0123456789abcdef", app = "fake"): Instance => ({
  id,
  app,
  gatherer: "g",
  folder: null,
  title: "",
  data: {},
  name: "",
});

function fakeProcess(env: NodeJS.ProcessEnv = {}, serve?: SupervisedProcess["serve"]): SupervisedProcess {
  return new SupervisedProcess({
    name: "fake",
    folder: dir,
    command: [process.execPath, path.join(dir, "fake.mjs")],
    serve: serve ?? (async (call) => (call === "data.home" ? "/the/home" : null)),
    calls: ["data.home", "panels.count"],
    log: new Log(path.join(dir, "log"), Infinity),
    env: { PATH: process.env.PATH, ...env },
    supervisor: sup.client,
  });
}

/** The fake's log, as the platform and the supervisor wrote it. */
const logged = () => fs.readFileSync(path.join(dir, "log"), "utf8");

describe("the wire", () => {
  it("carries a message's bytes after its line, read back cut anywhere", () => {
    const raw = encode({ id: 2, call: "x", args: { data: new Uint8Array([1, 2, 3]), more: "é" } });
    const r = new LineReader();
    const got = [...raw].flatMap((b) => r.push(new Uint8Array([b])));
    assert.equal(got.length, 1);
    assert.deepEqual([...(got[0].args as { data: Uint8Array }).data], [1, 2, 3]);
    assert.equal((got[0].args as { more: string }).more, "é");
  });
  it("refuses what is not a message of the protocol", () => {
    assert.throws(() => new LineReader().push(new TextEncoder().encode("[1]\n")), /not a message/);
    assert.throws(() => new LineReader().push(new TextEncoder().encode("nope\n")), /not JSON/);
  });
});

describe("an app's backend, a supervisor's process", () => {
  it("says hello, answers a tool, and calls the platform back meanwhile", async () => {
    const p = fakeProcess();
    const b = new Backend("fake", p, () => {
      throw new Error("no file");
    });
    try {
      await b.start();
      assert.ok(p.pid);
      assert.deepEqual(await b.call(inst(), "echo", { a: 1 }, { channel: null, gatherer: "g" }), {
        content: [{ type: "text", text: '{"a":1}' }],
        isError: false,
      });
      const home = await b.call(inst(), "home", {}, { channel: null, gatherer: "g" });
      assert.deepEqual(home.content, [{ type: "text", text: "/the/home" }]);
      const opened = await b.open(inst(), {});
      assert.equal(opened.title, "Fake 0123");
      assert.deepEqual(opened.data, { n: 1 });
      const log = logged();
      assert.match(log, /started by the supervisor: .*fake\.mjs \(pid \d+\)/);
      assert.match(log, /connected: fake 1, protocol 1\.5 \(pid \d+\)/);
      assert.match(log, /calls: 2/); // (its stderr, its log: the supervisor's to append to)
    } finally {
      await b.stop();
      await sup.client.collect("app-fake").catch(() => null);
    }
  });

  it("ending mid-call: the call fails, gone (502); started again by the supervisor, it answers again", async () => {
    fs.rmSync(path.join(dir, "log"), { force: true });
    const p = fakeProcess();
    const b = new Backend("fake", p, () => {
      throw new Error("no file");
    });
    try {
      await b.start();
      const first = p.pid;
      await assert.rejects(
        b.call(inst(), "die", {}, { channel: null, gatherer: "g" }),
        (err: AppError) =>
          err instanceof AppError && err.status === 502 && /fake: the other side ended/.test(err.message),
      );
      const again = await b.call(inst(), "echo", { b: 2 }, { channel: null, gatherer: "g" });
      assert.deepEqual(again.content, [{ type: "text", text: '{"b":2}' }]);
      assert.notEqual(p.pid, first);
      assert.equal(p.starts, 1); // (started once by the platform, again by the supervisor)
      assert.equal(logged().match(/connected: fake 1/g)?.length, 2);
    } finally {
      await b.stop();
      await sup.client.collect("app-fake").catch(() => null);
    }
  });

  it("another major refused, said in its log, and not started again", async () => {
    const p = fakeProcess({ FAKE_PROTOCOL: "2.0" });
    const b = new Backend("fake", p, () => {
      throw new Error("no file");
    });
    try {
      await assert.rejects(
        b.start(),
        (err: AppError) => err.status === 403 && /a different major version/.test(err.message),
      );
      await assert.rejects(b.start(), (err: AppError) => err.status === 403);
      assert.equal(p.starts, 1);
      assert.match(logged(), /not connected: .*a different major version/);
      assert.equal(
        refusal("1.5", "2.0", "fake (its lighthouse_app)", "this Lighthouse"),
        "fake (its lighthouse_app) speaks Lighthouse's app protocol 2.0 and this Lighthouse speaks 1.5: a different major version, so they refuse each other. Update whichever is older (the platform, or the app's lighthouse_app).",
      );
      assert.equal(refusal("1.5", "1.9", "a", "b"), null);
    } finally {
      await b.stop();
      await sup.client.collect("app-fake").catch(() => null);
    }
  });

  it("is not started where the platform runs under no supervisor, saying so", async () => {
    const h = new Hosted(parseManifest(`name = "fake"\nlabel = "Fake"\n[backend]\ncommand = ["node", "fake.mjs"]\n`));
    const starts = { supervisor: null, machines: null } as unknown as Starts;
    await assert.rejects(backendOf(h, starts), (err: AppError) => {
      assert.equal(err.status, 503);
      assert.equal(err.message, `fake's backend can't be started: ${NO_SUPERVISOR}`);
      return true;
    });
    assert.equal(h.app, null);
  });

  it("runs a `python` command on Lighthouse's Python, or its own environment's, whatever its PATH holds", async () => {
    // (macOS has no `python`: a `python -m ...` backend run as its manifest says it, the PATH's to find, exited 127)
    const python = onPath("python3");
    // (the Python it is, as it says so itself: macOS's /usr/bin/python3 a shim no realpath sees through)
    const itself = execFileSync(python, ["-c", "import os, sys; print(os.path.realpath(sys.executable))"], {
      encoding: "utf8",
    }).trim();
    const nothing = fs.mkdtempSync(path.join(dir, "nopython-")); // (its PATH: a folder with no Python in it)
    const was = process.env[PYTHON_ENV];
    process.env[PYTHON_ENV] = python; // (the platform's word of Lighthouse's Python, as the web service's declaration says it)
    const ran = async (name: string, folder: string) => {
      fs.writeFileSync(path.join(folder, "fake.py"), FAKE_PY);
      const p = backendProcess(
        {
          name,
          folder,
          command: ["python", "fake.py"],
          serve: async () => null,
          calls: [],
          env: environment(name, folder, null, { PATH: nothing }),
          log: path.join(folder, "log"),
          client: false,
        },
        sup.client,
      );
      const b = new Backend(name, p, () => {
        throw new Error("no file");
      });
      try {
        await b.start();
        const got = (await b.call(inst("0123456789abcdef", name), "which", {}, { channel: null, gatherer: "g" })) as {
          content: { text: string }[];
        };
        return JSON.parse(got.content[0].text) as { python: string; own: string | null };
      } finally {
        await b.stop();
        await sup.client.collect(`app-${name}`).catch(() => null);
      }
    };
    try {
      const lighthouses = fs.mkdtempSync(path.join(dir, "pyapp-"));
      assert.deepEqual(await ran("pylighthouse", lighthouses), { python: itself, own: null });
      const own = fs.mkdtempSync(path.join(dir, "pyown-"));
      fs.mkdirSync(path.join(own, ".venv", "bin"), { recursive: true });
      const its = path.join(own, ".venv", "bin", "python"); // (its own environment's: says so, then Python)
      fs.writeFileSync(its, `#!/bin/sh\nOWN_PYTHON=1 exec "${python}" "$@"\n`, { mode: 0o755 });
      assert.deepEqual(await ran("pyown", own), { python: itself, own: "1" });
    } finally {
      if (was === undefined) delete process.env[PYTHON_ENV];
      else process.env[PYTHON_ENV] = was;
    }
  });

  it("is started on Lighthouse's Python with this Lighthouse's lighthouse_app first on its path, or its own environment", () => {
    const env = environment("notepad", dir, "/sdk", { PYTHONPATH: "/x", PATH: "/bin" });
    assert.equal(env.LIGHTHOUSE_APP, "notepad");
    assert.equal(env.PYTHONUNBUFFERED, "1");
    assert.equal(env.PYTHONPATH, `/sdk${path.delimiter}/x`);
    const own = path.join(dir, "own");
    fs.mkdirSync(path.join(own, ".venv", "bin"), { recursive: true });
    fs.writeFileSync(path.join(own, ".venv", "bin", "python"), "");
    const venv = environment("notepad", own, "/sdk", { PYTHONPATH: "/x", PATH: "/bin" });
    assert.equal(venv.PYTHONPATH, undefined);
    assert.equal(venv.VIRTUAL_ENV, path.join(own, ".venv"));
    assert.equal(venv.PATH, `${path.join(own, ".venv", "bin")}${path.delimiter}/bin`);
    // its command: a `python` (or `python3`) its own environment's, else Lighthouse's (the platform's word); others as is
    const platform = { [PYTHON_ENV]: "/lighthouse/python" };
    assert.deepEqual(commandOf(["python", "-m", "x"], dir, platform), ["/lighthouse/python", "-m", "x"]);
    assert.deepEqual(commandOf(["python3", "-m", "x"], dir, platform), ["/lighthouse/python", "-m", "x"]);
    assert.deepEqual(commandOf(["python", "-m", "x"], own, platform), [
      path.join(own, ".venv", "bin", "python"),
      "-m",
      "x",
    ]);
    assert.deepEqual(commandOf(["node", "python"], dir, platform), ["node", "python"]);
  });
});

// -- a host of the test's: one app (its manifest parsed here), relationships/ a map of instances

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

class Transported implements Transport {
  sent: Record<string, unknown>[] = [];
  private waiters: (() => void)[] = [];
  send(m: Record<string, unknown>): Promise<void> {
    this.sent.push(m);
    for (const w of this.waiters.splice(0)) w();
    return Promise.resolve();
  }
  close(): void {}
  async next(test: (m: Record<string, unknown>) => boolean): Promise<Record<string, unknown>> {
    for (;;) {
      const got = this.sent.find(test);
      if (got) return got;
      await new Promise<void>((ok) => this.waiters.push(ok));
    }
  }
}

function hostOf(home: string): { host: Apps; panels: Panels; m: Manifest; instances: Map<string, Instance> } {
  const folder = path.join(home, "fake-app");
  fs.mkdirSync(folder, { recursive: true });
  fs.writeFileSync(path.join(folder, "fake.mjs"), FAKE);
  const m = { ...parseManifest(MANIFEST), folder } as Manifest;
  const instances = new Map<string, Instance>();
  const host = new Apps({
    home: new Home(home),
    clock: new Clock(),
    installed: {
      found: () => ({ apps: new Map([["fake", m]]), broken: new Map() }),
      firstParty: () => false,
      origin: () => "path",
    },
    agents: {
      call: async () => [],
      feed: async () => ({ cancel() {}, [Symbol.asyncIterator]: async function* () {} }) as never,
    },
    log: { call: async () => ({ rows: [] }), feed: async () => ({}) as never },
    store: new Store(path.join(home, "lighthouse.db"), open),
    serve: async () => null,
    callsServed: () => [],
    origin: () => null,
    supervisor: sup.client,
  });
  const places: Partial<AppPlaces> = {
    get: (id) => instances.get(id) ?? null,
    find: async (g, id) => {
      const i = instances.get(id);
      if (!i || i.gatherer !== g) throw new AppError(`${id}: no such instance in ${g}`, 404);
      return i;
    },
    all: () => [...instances.values()],
    agentsOf: () => [],
    mayUse: () => false,
  };
  host.places = places as AppPlaces;
  return { host, panels: new Panels(host), m, instances };
}

describe("a panel's connection, as apps/ follows it", () => {
  it("a tool its panel answers: asked of the panel; the panel hanging up first, the call's error says it went", async () => {
    const home = fs.mkdtempSync(path.join(TMP, "gx-apps-home-"));
    const { host, panels, m, instances } = hostOf(home);
    try {
      const i = inst();
      instances.set(i.id, i);
      const t = new Transported();
      const who: Principal = {
        name: "fake",
        manifest: { name: "fake", label: "Fake", capabilities: {} },
        firstParty: false,
        instanced: true,
        serves: null,
      };
      const bound: Bound = { id: i.id, app: "fake", gatherer: "g" };
      const c = panelConnection(new Dispatch(), t, {
        app: "fake",
        who,
        instance: bound,
        origin: "http://127.0.0.1:1",
        system: [],
        side: panels,
        here: true,
      });
      c.receive({ hello: { protocol: "1.5" } });
      await t.next((x) => "hello" in x);
      assert.equal(host.panelsOf(i), 1);
      // what its backend tells its panels comes on its ui.on_message stream
      c.receive({ id: 1, call: "ui.on_message", args: {} });
      await t.next((x) => x.reply === 1 && x.stream === true);
      host.tell(i, { hi: "there" });
      assert.deepEqual((await t.next((x) => x.stream === 1)).item, { hi: "there" });
      // a tool its panel answers
      const answered = host.call("fake", i, "picked", {}, { channel: null, gatherer: "g" }, false, false, 1);
      const asked = await t.next((x) => x.call === "panel_tool");
      assert.deepEqual(asked.args, {
        tool: "picked",
        args: {},
        caller: { channel: null, agent: null, gatherer: "g", harness: null, folder: null }, // (agent: 1.25)
      });
      c.receive({ reply: asked.id, value: { content: [{ type: "text", text: "the third" }] } });
      assert.deepEqual(await answered, { content: [{ type: "text", text: "the third" }], isError: false });
      // asked again, and the panel hangs up before it answers
      const second = host.call("fake", i, "picked", {}, { channel: null, gatherer: "g" }, false, false, 1);
      await t.next((x) => x.call === "panel_tool" && x.id !== asked.id);
      c.closed();
      assert.deepEqual(await second, { content: [{ type: "text", text: "the panel went" }], isError: true });
      assert.equal(host.panelsOf(i), 0);
      assert.equal(panels.opened("fake", i.id, c.id), false);
      await assert.rejects(panels.deliver(c.id, "fake", i.id, "intent", {}), /no such panel open/);
      // no panel open now: the call says so, once its wait is over
      assert.deepEqual(await host.call("fake", i, "picked", {}, { channel: null, gatherer: "g" }, false, false, 0.2), {
        content: [
          { type: "text", text: "picked: Fake's panel answers it, and none is open: ask the user to open Fake" },
        ],
        isError: true,
      });
      assert.equal(m.name, "fake");
    } finally {
      // (its backend, started for the panel's hello -- panels.ts's panelOpened, not waited for -- had before the host
      // closes: close lets go of the backends started, and one still starting, left out, would retry its supervisor
      // forever once the test's is gone, the file's process never ending -- 2026-12-09)
      await host.backend("fake").catch(() => {});
      await host.close();
      fs.rmSync(home, { recursive: true, force: true });
    }
  });
});

describe("an instance on another machine", () => {
  it("is closed all the same where its machine is gone, its backend there not told (step 25.3)", async () => {
    const home = fs.mkdtempSync(path.join(TMP, "gx-apps-home-"));
    const { host } = hostOf(home);
    try {
      // (this platform reaches no machines: the instance's backend there is gone -- said, not thrown)
      const said: string[] = [];
      host.say = (line) => void said.push(line);
      await host.closed({ ...inst(), machine: "vm" }, "user");
      assert.match(said.join("\n"), /fake on vm not told 0123456789abcdef closed: .*reaches no machines/);
    } finally {
      await host.close();
      fs.rmSync(home, { recursive: true, force: true });
    }
  });
});

describe("(step 27.3) an app's data folder on another machine", () => {
  it("is its folder there for its backend there, made there once; the home's own for the home's", async () => {
    const home = fs.mkdtempSync(path.join(TMP, "gx-apps-home-"));
    const there = fs.mkdtempSync(path.join(TMP, "gx-apps-there-"));
    const { host } = hostOf(home);
    const made: string[] = [];
    const client = sup.client;
    const asMachine = new Proxy(client, {
      get: (t, k) => {
        if (k === "start")
          return (spec: Record<string, unknown>) => (
            made.push(String((spec.argv as string[])[4])),
            t.start(spec as never)
          );
        const v = (t as unknown as Record<string | symbol, unknown>)[k];
        return typeof v === "function" ? (v as (...a: unknown[]) => unknown).bind(t) : v;
      },
    });
    (host.o as { machines?: unknown }).machines = {
      list: () => [{ name: "vm", there }],
      unreachable: () => null,
      supervisor: (n: string) => (n === "vm" ? asMachine : null),
      onChange: () => undefined,
    };
    try {
      const serve = (machine?: string) =>
        (host as unknown as { starts: Starts }).starts.serve("fake", machine)(
          "data.folder",
          {},
          { whenCancelled: new Promise(() => {}) } as never,
          0,
        );
      const want = path.join(there, "apps", "fake", "data");
      assert.equal(await serve("vm"), want);
      assert.ok(fs.statSync(want).isDirectory()); // (made there)
      assert.equal(await serve("vm"), want);
      assert.deepEqual(made, [want]); // (once)
      assert.equal(await serve(), null); // (the home's backend: the gate's answer, as before -- this test's `serve`)
      (host.o as { machines?: unknown }).machines = {
        list: () => [],
        unreachable: () => "unreachable",
        supervisor: () => null,
        onChange: () => undefined,
      };
      await assert.rejects(serve("vm"), /fake: machine vm can't be reached now/);
    } finally {
      await host.close();
      fs.rmSync(home, { recursive: true, force: true });
      fs.rmSync(there, { recursive: true, force: true });
    }
  });
});
