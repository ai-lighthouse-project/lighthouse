// An app's backend as a supervisor's process (apps/backends/supervised.ts, step 23), against a real supervisor
// (lighthouse/core/supervisor/supervisor.py, run on a home of its own: test/supervisor.ts) and its client (connections/services/
// supervisor.ts): started behind its gate, its hello read over the supervisor's `stream`, calls answered; started again
// by the supervisor when it dies, and attached again; let go of by one platform and attached by the next -- reattached
// where its library takes it, else restarted.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { Log } from "../src/apps/backends/process.ts";
import { SupervisedProcess } from "../src/apps/backends/supervised.ts";
import { Supervisor, type SupervisorAt } from "../src/connections/services/supervisor.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";

/** A backend speaking the protocol by hand: "echo" answers its args with its pid, "die" ends it; a reattach
 * (`FAKE_REATTACH`) said in its hello and answered with its hello again. */
const FAKE = `
import readline from "node:readline";
const rl = readline.createInterface({ input: process.stdin });
const send = (m) => process.stdout.write(JSON.stringify(m) + "\\n");
const hello = { hello: { protocol: "1.10", app: "fake", library: "fake 1", ...(process.env.FAKE_REATTACH ? { reattach: true } : {}) } };
send(hello);
const text = (t) => ({ content: [{ type: "text", text: t }], isError: false });
let lighthouse = 0;
const cancelled = [];
rl.on("line", (line) => {
  const m = JSON.parse(line);
  if (m.hello) { lighthouse += 1; if (lighthouse > 1 && m.hello.reattach) send(hello); return; }
  if (m.cancel !== undefined) return void cancelled.push(m.cancel);
  if (m.call === "tool") {
    if (m.args.tool === "die") process.exit(3);
    if (m.args.tool === "hold") return; // (answered never: what a wait no one stops does)
    if (m.args.tool === "cancelled") return send({ reply: m.id, value: text(JSON.stringify(cancelled)) });
    return send({ reply: m.id, value: text(process.pid + " " + JSON.stringify(m.args.args) + " " + lighthouse) });
  }
  if (m.call) send({ reply: m.id, value: null });
});
`;

let home = "";
let sup: TestSupervisor;
let at: SupervisorAt = { socket: "", token: "" };

before(async () => {
  sup = await startSupervisor("gx-supervised-");
  home = sup.home;
  at = sup.at;
  fs.writeFileSync(path.join(home, "fake.mjs"), FAKE);
});
after(() => sup.stop());

function backend(client: Supervisor, env: NodeJS.ProcessEnv = {}): SupervisedProcess {
  return new SupervisedProcess({
    name: "fake",
    folder: home,
    command: [process.execPath, path.join(home, "fake.mjs")],
    serve: async () => null,
    calls: [],
    log: new Log(path.join(home, "apps", "fake", "log"), Infinity),
    env: { PATH: process.env.PATH, ...env },
    supervisor: client,
  });
}

async function echo(p: SupervisedProcess, args: Record<string, unknown> = {}): Promise<string[]> {
  const got = (await p.request("tool", { tool: "echo", args }, 10)) as { value: { content: { text: string }[] } };
  return got.value.content[0].text.split(" ");
}

describe("an app's backend as a supervisor's process", () => {
  it("is started behind its gate, said hello to over its stream, and answers", { timeout: 60_000 }, async () => {
    const client = new Supervisor(at);
    const p = backend(client);
    const [pid, args] = await echo(p, { a: 1 });
    assert.equal(args, '{"a":1}');
    const listed = (await client.list()).find((x) => x.name === "app-fake");
    assert.equal(listed?.pid, Number(pid));
    assert.equal(listed?.output, "stream");
    assert.equal(listed?.labels.said_hello, Number(pid)); // (what the next platform reads)
    await p.stop();
    assert.equal((await client.list()).find((x) => x.name === "app-fake")?.state ?? "exited", "exited");
    await client.collect("app-fake").catch(() => null);
    client.close();
  });

  it(
    "leaves no timer behind once said hello to and stopped: its wait for the hello cleared",
    { timeout: 60_000 },
    async () => {
      const client = new Supervisor(at);
      const timers = () => process.getActiveResourcesInfo().filter((r) => r === "Timeout").length;
      const before = timers();
      const p = backend(client);
      await echo(p);
      await p.stop();
      await client.collect("app-fake").catch(() => null);
      client.close();
      // (its hello's wait was START_WAIT, 20 s, left running: every file that started a backend lingered as long)
      const end = Date.now() + 5000;
      while (timers() > before && Date.now() < end) await new Promise((ok) => setImmediate(ok));
      assert.equal(timers(), before, `timers left: ${JSON.stringify(process.getActiveResourcesInfo())}`);
    },
  );

  it(
    "(2026-12-10) is told to cancel a tool call whose signal aborts: {cancel: id} to the app, the call failed cancelled",
    { timeout: 60_000 },
    async () => {
      const client = new Supervisor(at);
      const p = backend(client);
      await echo(p);
      const ctrl = new AbortController();
      const held = p.request("tool", { tool: "hold", args: {} }, 30, ctrl.signal);
      setTimeout(() => ctrl.abort(), 100);
      const began = Date.now();
      await assert.rejects(held, (e: Error & { kind?: string }) => e.kind === "cancelled");
      assert.ok(Date.now() - began < 5000);
      const seen = (await p.request("tool", { tool: "cancelled", args: {} }, 10)) as {
        value: { content: { text: string }[] };
      };
      assert.equal((JSON.parse(seen.value.content[0].text) as number[]).length, 1); // (the app was told, once)
      await p.stop();
      await client.collect("app-fake").catch(() => null);
      client.close();
    },
  );

  it("is started again by the supervisor when it dies, and attached again", { timeout: 60_000 }, async () => {
    const client = new Supervisor(at);
    const p = backend(client);
    const [before] = await echo(p);
    await p.request("tool", { tool: "die", args: {} }, 5).catch(() => null);
    let after = before;
    for (let i = 0; i < 100 && after === before; i++)
      after = await echo(p).then(
        ([x]) => x,
        () => before,
      );
    assert.notEqual(after, before);
    await p.stop();
    await client.collect("app-fake").catch(() => null);
    client.close();
  });

  it(
    "is let go of by one platform, and restarted by the next where its library takes no reattach",
    { timeout: 60_000 },
    async () => {
      const first = new Supervisor(at);
      const was = backend(first);
      const [before] = await echo(was);
      await was.detach();
      first.close();
      assert.equal((await new Supervisor(at).list()).find((x) => x.name === "app-fake")?.pid, Number(before)); // runs on
      const next = new Supervisor(at);
      const now = backend(next);
      const [after] = await echo(now);
      assert.notEqual(after, before); // (restarted: it said its hello to the platform before)
      await now.stop();
      await next.collect("app-fake").catch(() => null);
      next.close();
    },
  );

  it(
    "is reattached by the next platform where its library takes it: the same process, its hello again",
    { timeout: 60_000 },
    async () => {
      const first = new Supervisor(at);
      const was = backend(first, { FAKE_REATTACH: "1" });
      const [before, , hellos] = await echo(was);
      assert.equal(hellos, "1");
      await was.detach();
      first.close();
      const next = new Supervisor(at);
      const now = backend(next, { FAKE_REATTACH: "1" });
      const [after, , again] = await echo(now);
      assert.equal(after, before); // (the same process: its state kept)
      assert.equal(again, "2"); // (Lighthouse's hello again, with `reattach`)
      assert.equal((await next.list()).find((x) => x.name === "app-fake")?.labels.reattach, true);
      await now.stop();
      await next.collect("app-fake").catch(() => null);
      next.close();
    },
  );
});
