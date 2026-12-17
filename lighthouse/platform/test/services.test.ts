// connections/services/: the agent service's client with the Python platform's rules
// (lighthouse/agents/service/client.py's SocketAgentAPI) -- the step's risk (DESIGN.md, step 15, section 7: the client's
// calls back and reconnection) -- first against a fake agent service of the test's own (utils/rpc's frames, on a Unix
// socket: its hello, `attach`, what it asks back, a connection it drops, a restart), then, where the Python test
// (tests/test_platform_ts.py) gives a scratch home and a Python (PLATFORM_TEST_HOME, LIGHTHOUSE_TEST_PYTHON), against the
// real agent and log services: what is called back answered, and the agent service killed and started again under a
// feed of its changes.
import assert from "node:assert/strict";
import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { after, describe, it } from "node:test";
import { AgentService, READS, SERVICES, type Ring } from "../src/connections/services/agent_service.ts";
import { LogService, WRITE_WAIT_MS } from "../src/connections/services/log_service.ts";
import { Home } from "../src/shared/home_folder.ts";

type Header = Record<string, unknown>;

/** A fake agent service: utils/rpc's frames on a Unix socket, answering `hello`, `attach` and the ops it is given;
 * `ask(op, args)` asks the connected client back; `drop()` ends every connection; `stop()` and `start()` it again. */
class Fake {
  readonly path: string;
  server: net.Server | null = null;
  conns = new Set<net.Socket>();
  hellos: Header[] = [];
  asked: string[] = [];
  version = 7;
  ops: Record<string, (args: Header, sock: net.Socket, id: unknown) => unknown> = {};
  private nextId = 1;
  private waiting = new Map<number, (h: Header & { value?: unknown }) => void>();

  constructor(file: string) {
    this.path = file;
  }

  start(): Promise<void> {
    try {
      fs.unlinkSync(this.path);
    } catch {
      // (none)
    }
    this.server = net.createServer((sock) => this.serve(sock));
    return new Promise((ok) => this.server!.listen(this.path, () => ok()));
  }

  stop(): Promise<void> {
    this.drop();
    return new Promise((ok) => (this.server ? this.server.close(() => ok()) : ok()));
  }

  drop(): void {
    for (const s of this.conns) s.destroy();
    this.conns.clear();
  }

  send(sock: net.Socket, header: Header, value?: unknown): void {
    const body = value === undefined || value === null ? Buffer.alloc(0) : Buffer.from(JSON.stringify(value));
    sock.write(`${JSON.stringify(body.length ? { ...header, bytes: body.length } : header)}\n`);
    if (body.length) sock.write(body);
  }

  /** `op` asked of the connected client: its answer's header, its value as `value`. */
  ask(op: string, args: Header): Promise<Header & { value?: unknown }> {
    const sock = [...this.conns][0];
    const id = this.nextId++;
    return new Promise((ok) => {
      this.waiting.set(id, ok);
      this.send(sock, { id, op }, args);
    });
  }

  private serve(sock: net.Socket): void {
    this.conns.add(sock);
    sock.on("close", () => this.conns.delete(sock));
    sock.on("error", () => {});
    let buf = Buffer.alloc(0);
    let header: Header | null = null;
    sock.on("data", (chunk: Buffer) => {
      buf = Buffer.concat([buf, chunk]);
      for (;;) {
        if (!header) {
          const nl = buf.indexOf(10);
          if (nl < 0) return;
          header = JSON.parse(buf.subarray(0, nl).toString()) as Header;
          buf = buf.subarray(nl + 1);
        }
        const size = Number(header.bytes || 0);
        if (buf.length < size) return;
        const body = buf.subarray(0, size);
        buf = buf.subarray(size);
        const h = header;
        header = null;
        this.take(sock, h, size ? JSON.parse(body.toString()) : null);
      }
    });
  }

  private take(sock: net.Socket, h: Header, value: unknown): void {
    if (!("op" in h)) {
      const w = this.waiting.get(h.id as number);
      this.waiting.delete(h.id as number);
      w?.({ ...h, value });
      return;
    }
    const op = String(h.op);
    this.asked.push(op);
    if (op === "hello") {
      this.hellos.push(value as Header);
      return this.send(sock, { id: h.id }, { protocol: 1, interface: "agent_api", version: "10.0", pid: 4242 });
    }
    if (op === "attach") return this.send(sock, { id: h.id }, { version: this.version, supervised: true });
    const fn = this.ops[op];
    if (!fn)
      return this.send(sock, {
        id: h.id,
        error: "invalid",
        message: `no op '${op}'`,
      });
    const got = fn((value as Header) ?? {}, sock, h.id);
    if (got !== undefined) this.send(sock, { id: h.id }, got);
  }
}

const sleep = (ms: number) => new Promise((ok) => setTimeout(ok, ms));
async function until(test: () => boolean, ms = 10_000, what = "it"): Promise<void> {
  const end = Date.now() + ms;
  while (!test()) {
    if (Date.now() > end) throw new Error(`${what}: not in ${ms} ms`);
    await sleep(10);
  }
}

function scratchHome(): Home {
  const dir = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), "gxl-"));
  fs.mkdirSync(path.join(dir, "run"));
  return new Home(dir);
}

describe("the link to a fake agent service", () => {
  it("says hello as the platform, naming the services it answers; attaches; answers what is called back", async () => {
    const home = scratchHome();
    const fake = new Fake(home.agentSocket);
    await fake.start();
    const link = new AgentService({ home, say: () => {} });
    try {
      link.answer("application", {
        marks: (a) => ({ c1: { folder: `/w/${String(a.group)}` } }),
        runs_apps: () => false,
      });
      await link.open();
      assert.deepEqual(fake.hellos[0].services, ["application"]);
      assert.equal(fake.hellos[0].caller, "platform");
      assert.equal(fake.hellos[0].side, "application");
      assert.equal(fake.hellos[0].interface, "agent_api");
      assert.deepEqual(link.attachedNow(), { version: 7, supervised: true });
      assert.deepEqual((await fake.ask("application.marks", { group: "g" })).value, { c1: { folder: "/w/g" } });
      assert.equal((await fake.ask("application.runs_apps", {})).value, false);
      const later = await fake.ask("application.place", { asker: "c1" }); // (a call of a service it answers, none registered)
      assert.equal(later.error, "error");
      assert.match(String(later.message), /application.place: nothing answers it here/);
      assert.equal((await fake.ask("contributions.launch", { session: {} })).error, "invalid"); // (a service it does not answer)
      assert.ok(SERVICES.application.includes("marks") && SERVICES.contributions.includes("launch"));
    } finally {
      link.close();
      await fake.stop();
    }
  });

  it("connects again when the agent service goes: a read asked again, a change not; serve_at told again", async () => {
    const home = scratchHome();
    const fake = new Fake(home.agentSocket);
    await fake.start();
    const said: string[] = [];
    const link = new AgentService({ home, say: (l) => said.push(l), retry: 20 });
    try {
      let held = 0;
      fake.ops.sessions = () => (held++ === 0 ? undefined : [{ id: "c1" }]); // the first never answered
      fake.ops.send = () => undefined; // never answered
      fake.ops.serve_at = (a) => (said.push(`served at ${String(a.url)}`), null);
      await link.open();
      await link.serveAt("http://127.0.0.1:9");
      assert.ok(READS.has("sessions") && !READS.has("send"));
      const read = link.call("sessions");
      const change = link.call("send", {
        group: "g",
        channel: "c1",
        text: "hi",
      });
      await until(() => fake.asked.includes("sessions") && fake.asked.includes("send"));
      fake.drop(); // the agent service gone under both
      await assert.rejects(change, (e: Error & { kind?: string }) => e.kind === "lost");
      assert.deepEqual(await read, [{ id: "c1" }]); // asked again on the next connection
      assert.equal(link.connections, 2);
      assert.equal(said.filter((l) => l === "served at http://127.0.0.1:9").length, 2); // (told again as it attached)
      assert.ok(said.some((l) => /went away .*: connecting again/.test(l)));
      assert.ok(said.some((l) => /connected to the agent layer's agent service again \(pid 4242\)/.test(l)));
      // a call while it is away waits for it to be back
      await fake.stop();
      const waiting = link.call("sessions");
      await sleep(100);
      await fake.start();
      assert.deepEqual(await waiting, [{ id: "c1" }]);
    } finally {
      link.close();
      await fake.stop();
    }
  });

  it("tells a tool server's listing again, its latest, to each agent service it attaches to: one told while away too", async () => {
    const home = scratchHome();
    const fake = new Fake(home.agentSocket);
    await fake.start();
    const listed: string[] = [];
    fake.ops.listed = (a) => void listed.push(`${String(a.url)} ${String(a.at)}`); // (a tell: answered by nothing)
    const link = new AgentService({ home, say: () => undefined, retry: 20 });
    try {
      await link.open();
      link.tell("listed", { url: "u1", at: 1 }, { key: "u1" });
      link.tell("listed", { url: "u2", at: 2 }, { key: "u2" });
      link.tell("listed", { url: "u1", at: 3 }, { key: "u1" }); // (u1 listed again: its latest kept)
      await until(() => listed.length === 3);
      await fake.stop(); // the agent service started again (an update's restart --agents): it knows of none
      fake.drop();
      link.tell("listed", { url: "u3", at: 4 }, { key: "u3" }); // (one listed while it was away)
      listed.length = 0;
      await fake.start();
      await until(() => link.connections === 2 && listed.length === 3);
      assert.deepEqual(listed.sort(), ["u1 3", "u2 2", "u3 4"]);
    } finally {
      link.close();
      await fake.stop();
    }
  });

  it("asks a call refused as unavailable (its agent service stopping: never begun) of the next one, a change too", async () => {
    const home = scratchHome();
    const fake = new Fake(home.agentSocket);
    await fake.start();
    const link = new AgentService({ home, say: () => {}, retry: 20 });
    try {
      let n = 0;
      fake.ops.send = (_a, sock, id) => {
        if (n++ > 0) return { sent: true };
        fake.send(sock, { id, error: "unavailable", message: "the server at lighthouse.sock is stopping" });
        setTimeout(() => fake.drop(), 50); // (37.3a: the agent service's graceful stop, then its connections closed)
        return undefined;
      };
      await link.open();
      const sent = await link.call("send", { group: "g", channel: "c1", text: "hi" });
      assert.deepEqual(sent, { sent: true }); // asked again of the next one: never begun on the first
      assert.equal(fake.asked.filter((op) => op === "send").length, 2);
      assert.equal(link.connections, 2);
    } finally {
      link.close();
      await fake.stop();
    }
  });

  it("refuses, as the platform stops, a call not yet begun: never waited on past its end (37.3a)", async () => {
    const home = scratchHome();
    const fake = new Fake(home.agentSocket);
    await fake.start();
    const said: string[] = [];
    const link = new AgentService({ home, say: (t: string) => void said.push(t), retry: 20 });
    try {
      fake.ops.send = (_a, sock, id) => {
        fake.send(sock, { id, error: "unavailable", message: "the server at lighthouse.sock is stopping" });
        return undefined; // (its connection kept open: the platform would wait for it to end)
      };
      await link.open();
      const sent = link.call("send", { group: "g", channel: "c1", text: "hi" });
      await until(() => fake.asked.includes("send"));
      const t0 = Date.now();
      link.leave();
      await assert.rejects(
        sent,
        (e: Error & { kind?: string }) => e.kind === "unavailable" && /not done/.test(e.message),
      );
      assert.ok(Date.now() - t0 < 1_000, "refused at once, not waited on");
      assert.equal(fake.asked.filter((op) => op === "send").length, 1); // (never asked again)
      await fake.stop(); // the agent service gone: a call made now is refused, not waited on
      // (its connection seen ended: waited for as the link says it, not a fixed 300 ms)
      for (let end = Date.now() + 30_000; !said.some((t) => /went away/.test(t)) && Date.now() < end;) await sleep(20);
      assert.ok(
        said.some((t) => /went away/.test(t)),
        `the link said: ${JSON.stringify(said)}`,
      );
      await assert.rejects(
        link.call("send", { group: "g", channel: "c1", text: "again" }),
        (e: Error & { kind?: string }) => /not done/.test(e.message),
      );
    } finally {
      link.close();
      await fake.stop();
    }
  });

  it("ends `rings` as the platform stops: never spinning on a connection it may no longer wait for (37.3a)", async () => {
    const home = scratchHome();
    const fake = new Fake(home.agentSocket);
    await fake.start();
    fake.ops.rings = (_a, sock, id) => {
      fake.send(sock, { id, feed: true });
      return undefined;
    };
    const link = new AgentService({ home, say: () => {}, retry: 20 });
    let ended = false;
    try {
      await link.open();
      void (async () => {
        let n = 0;
        for await (const r of link.rings(null)) n += r ? 1 : 0; // (followed as the platform follows them: liveStart's)
        assert.ok(n >= 0);
        ended = true;
      })();
      await until(() => fake.asked.includes("rings"));
      link.leave(); // the platform stopping
      fake.drop(); // and its connection ended under it: `connected` refuses at once from now on
      let ticked = false;
      setTimeout(() => (ticked = true), 50); // (a timer still fires: nothing spins)
      await until(() => ended && ticked, 3_000, "rings ended and the event loop free");
    } finally {
      link.close();
      await fake.stop();
    }
  });

  it("goes on with `rings` across connections: one change of everything at the version attached, then the new one's", async () => {
    const home = scratchHome();
    const fake = new Fake(home.agentSocket);
    await fake.start();
    const feeds: net.Socket[] = [];
    fake.ops.rings = (a, sock, id) => {
      assert.equal(a.since, fake.version);
      fake.send(sock, { id, feed: true });
      feeds.push(sock);
      setTimeout(() => fake.send(sock, { id, item: true }, { v: fake.version + 1 }), 20);
      return undefined;
    };
    const link = new AgentService({ home, say: () => {}, retry: 20 });
    const heard: Ring[] = [];
    try {
      await link.open();
      void (async () => {
        for await (const r of link.rings(7)) heard.push(r);
      })();
      await until(() => heard.length === 1);
      assert.deepEqual(heard, [{ v: 8 }]); // (at 7 already, as attached: nothing before the service's own)
      fake.version = 20; // another agent service: its own version
      fake.drop();
      await until(() => heard.length === 3, 10_000, "the next connection's rings");
      assert.deepEqual(heard, [{ v: 8 }, { v: 20 }, { v: 21 }]);
    } finally {
      link.close();
      await fake.stop();
    }
  });
});

const HOME = process.env.PLATFORM_TEST_HOME;
const PYTHON = process.env.LIGHTHOUSE_TEST_PYTHON;
const ROOT = path.resolve(import.meta.dirname, "../../..");

describe(
  "the link to the real agent and log services",
  {
    skip: !HOME || !PYTHON ? "no scratch home (tests/test_platform_ts.py gives one)" : false,
  },
  () => {
    const started: ChildProcess[] = [];
    const env = { ...process.env, LIGHTHOUSE_HOME: HOME, PYTHONPATH: ROOT };
    for (const k of [
      "LIGHTHOUSE_AGENT",
      "LIGHTHOUSE_PLATFORM",
      "LIGHTHOUSE_LOG_SOCKET",
      "LIGHTHOUSE_CONTEXT_SOCKET",
      "LIGHTHOUSE_SUPERVISOR",
      "LIGHTHOUSE_SUPERVISOR_TOKEN",
    ])
      delete (env as Record<string, string | undefined>)[k];
    const run = (module: string, args: string[]): ChildProcess => {
      const p = spawn(PYTHON as string, ["-P", "-m", module, "--home", HOME as string, ...args], {
        env,
        cwd: ROOT,
        stdio: ["ignore", "ignore", "inherit"],
      });
      started.push(p);
      return p;
    };
    const ended = (p: ChildProcess) =>
      new Promise<void>((ok) => (p.exitCode !== null || p.signalCode !== null ? ok() : p.once("exit", () => ok())));
    after(async () => {
      for (const p of started) if (p.exitCode === null && p.signalCode === null) p.kill("SIGTERM");
      await Promise.all(started.map(ended));
    });

    it("answers what the agent service calls back; goes on with its changes when it is killed and started again", async () => {
      const home = new Home(HOME as string);
      const logService = run("lighthouse.core.log.service", []);
      let agents = run("lighthouse.agents.service", ["--no-live-updates"]);
      await until(() => fs.existsSync(home.agentSocket) && fs.existsSync(home.logSocket), 60_000, "the services");
      const link = new AgentService({ home, say: () => {}, retry: 50 });
      const marked: string[] = [];
      link.answer("application", {
        marks: (a) => (marked.push(String(a.group)), { c1: { folder: "/somewhere/c1" } }),
        app_agents: () => ({}),
        group_titles: () => ({}),
        saved: () => ({}),
        tasks: () => ({ tasks: [], tasked: {} }),
        runs_apps: () => false,
        apps: () => ({}),
        app_instances: () => [],
      });
      try {
        await link.open();
        const listed = (await link.call("actors_list", { actor: "c1" })) as {
          actors: { id: string; folder?: unknown }[];
        };
        assert.deepEqual(marked, ["g"]);
        assert.equal(listed.actors.find((a) => a.id === "c1")?.folder, "/somewhere/c1");
        const heard: Ring[] = [];
        void (async () => {
          for await (const r of link.rings(null)) heard.push(r);
        })();
        await sleep(300);
        const before = heard.length;
        agents.kill("SIGTERM"); // the agent service killed under the feed
        await ended(agents);
        const away = link.call("sessions"); // a read while it is away: waited for
        agents = run("lighthouse.agents.service", ["--no-live-updates"]);
        await until(() => heard.length > before, 60_000, "a change of everything from the new agent service");
        assert.equal(typeof heard[before].v, "number");
        assert.ok(Array.isArray(await away));
        assert.equal(link.connections, 2);
        assert.deepEqual(marked, ["g"]);
        await link.call("actors_list", { actor: "c1" }); // calls back on the new connection too
        assert.deepEqual(marked, ["g", "g"]);
        const log = new LogService(home);
        try {
          const stats = (await log.call("stats")) as Record<string, unknown>;
          assert.equal(typeof stats, "object");
          const follow = await log.feed("follow");
          follow.cancel();
        } finally {
          log.close();
        }
      } finally {
        link.close();
        void logService;
      }
    });
  },
);

describe("the log service's link", () => {
  it("waits for a write past an index's build on a log from before it, for any other call as before (step 39)", async () => {
    const log = new LogService(new Home(fs.mkdtempSync(path.join(os.tmpdir(), "gx-logwait-"))));
    const asked: [string, unknown][] = [];
    (log.client.rpc as unknown as { call: unknown }).call = async (op: string, _a: unknown, options: unknown) => {
      asked.push([op, options]);
      return {};
    };
    for (const op of ["insert", "declare", "withdraw", "counts", "open", "query", "stats"]) await log.call(op);
    assert.deepEqual(asked, [
      ["insert", { timeoutMs: WRITE_WAIT_MS }],
      ["declare", { timeoutMs: WRITE_WAIT_MS }],
      ["withdraw", { timeoutMs: WRITE_WAIT_MS }],
      ["counts", { timeoutMs: WRITE_WAIT_MS }],
      ["open", { timeoutMs: WRITE_WAIT_MS }],
      ["query", {}],
      ["stats", {}],
    ]);
    assert.ok(WRITE_WAIT_MS >= 3 * 30_000);
    log.close();
  });
});
