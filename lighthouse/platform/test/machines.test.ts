// machines/ (step 23) on a fake machines service, and a real supervisor (lighthouse/core/supervisor/supervisor.py, run here
// on a home of its own) standing in for another machine's: the machines listed, each reachable or not as `watch` says;
// machines.list, add, remove; a port of a machine reached from the home through a forward (connections/forwards/); an
// app's backend refused on a machine that can't be reached, saying so; an app placed on a machine
// (installer/on_machine.ts); an instance's machine in its JSON.
import assert from "node:assert/strict";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { PortForwards } from "../src/connections/forwards/forwards.ts";
import { Supervisor, type SupervisorAt } from "../src/connections/services/supervisor.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";
import { Machines, ownLabel, THIS_MAC } from "../src/machines/machines.ts";
import type { CallContext } from "../src/interfaces/dispatch.ts";
import { LOCAL } from "../src/interfaces/machines.ts";
import type { Feed, MachinesCalls } from "../src/interfaces/services.ts";

/** A machines service: `vm` listed, its states as the test pushes them. */
function service() {
  const listed = [{ name: "vm", reach: ["ssh", "vm", "python3"], home: "~/.lighthouse-node" }];
  const pushed: Record<string, unknown>[] = [];
  let wake: (() => void) | null = null;
  const calls: string[] = [];
  const s: MachinesCalls = {
    call: async (op, args = {}) => {
      calls.push(`${op} ${JSON.stringify(args)}`);
      if (op === "list") return listed;
      if (op === "add") {
        listed.push({ name: String(args.name), reach: args.reach as string[], home: "~/.lighthouse-node" });
        return listed[listed.length - 1];
      }
      if (op === "remove")
        return (
          listed.splice(
            listed.findIndex((m) => m.name === args.name),
            1,
          ).length > 0
        );
      // the system tier's, by kind: a job each, its own work (lighthouse/core/machines/jobs.py)
      if (op === "delete" && args.name === "theirs")
        throw Object.assign(new Error("Lighthouse did not set theirs up"), { kind: "refused" });
      if (op === "create" && args.kind === "vm")
        throw Object.assign(new Error("a machine's kind"), { kind: "invalid" });
      if (op === "create" || op === "delete" || op === "answer") return { id: "j1", what: op, state: "running" };
      if (op === "jobs") return [{ id: "j1", what: "add", state: "running" }];
      if (op === "details") return [{ name: "vm", listed: true, made: true, kind: "gcloud", hostname: "instance-1" }];
      throw new Error(op);
    },
    feed: async () => {
      let over = false;
      const feed: Feed = {
        cancel: () => {
          over = true;
          wake?.();
        },
        async *[Symbol.asyncIterator]() {
          while (!over) {
            if (pushed.length) yield pushed.shift();
            else await new Promise<void>((ok) => (wake = ok));
          }
        },
      };
      return feed;
    },
  };
  const push = (state: Record<string, unknown>) => {
    pushed.push(state);
    wake?.();
  };
  return { s, push, calls };
}

/** `name` added to the machines `m` lists. */
const answers0 = (m: Machines, name: string) =>
  m.answers()["machines.add"]({} as CallContext, { name, reach: ["ssh", name, "python3"] });

const until = async (ok: () => boolean) => {
  for (let i = 0; i < 200 && !ok(); i++) await new Promise((r) => setTimeout(r, 10));
};

let home = "";
let sup: TestSupervisor;
let at: SupervisorAt = { socket: "", token: "" };

before(async () => {
  sup = await startSupervisor("gx-machines-");
  home = sup.home;
  at = sup.at;
});
after(() => sup.stop());

describe("machines/: the machines as the platform sees them", () => {
  it("lists the home and each machine, reachable or not as the service says, and answers machines.*", async () => {
    const { s, push, calls } = service();
    const changed: string[] = [];
    const m = new Machines({
      service: s,
      home: null,
      supervisorAt: () => new Supervisor(at),
      forwards: new PortForwards(),
      folder: "/h",
      machineOf: () => LOCAL,
      changed: (name) => changed.push(name),
      say: () => undefined,
    });
    m.start();
    await until(() => calls.includes("list {}"));
    assert.deepEqual(
      m.list().map((x) => [x.name, x.state]),
      [
        [LOCAL, "reachable"],
        ["vm", "connecting"],
      ],
    );
    assert.match(String(m.unreachable("vm")), /machine vm is unreachable/);
    assert.equal(m.unreachable(LOCAL), null);
    // a host's name -> the machine as the page names it: the home's own, one listed (as it said when added, not
    // reached yet), none that says so
    await until(() => m.named("instance-1") === "vm");
    assert.equal(m.named("mac.local", "mac.local"), m.list()[0].label);
    assert.equal(m.named("instance-1", "mac.local"), "vm");
    assert.equal(m.named("elsewhere", "mac.local"), null);
    assert.equal(m.named("", "mac.local"), null);
    // one that says its host only over its link (none kept from its add); then two machines saying one host: neither
    await answers0(m, "box");
    push({ name: "box", state: "reachable", since: 1, there: home, machine: "box-host" });
    await until(() => m.named("box-host", "mac.local") === "box");
    push({ name: "box", state: "reachable", since: 2, there: home, machine: "instance-1" });
    await until(() => m.named("box-host", "mac.local") === null);
    assert.equal(m.named("instance-1", "mac.local"), null);
    await m.answers()["machines.remove"]({} as CallContext, { name: "box" });
    await until(() => m.named("instance-1", "mac.local") === "vm");
    push({ name: "vm", state: "reachable", since: 1, there: home });
    await until(() => changed.includes("vm"));
    assert.equal(m.unreachable("vm"), null);
    assert.equal(m.list()[1].there, home);
    assert.match(String(m.unreachable("nope")), /not one this home reaches/);
    const placed = m.placeAt("vm"); // (the installer's: 32.4a's `client` with it)
    assert.ok(!("why" in placed) && placed.there === home && placed.client === false);
    assert.match(String((m.placeAt("nope") as { why: string }).why), /not one this home reaches/);
    push({ name: "vm", state: "reachable", since: 2, there: home, client: true });
    await until(() => (m.placeAt("vm") as { client?: boolean }).client === true);
    const answers = m.answers();
    const c = {} as CallContext;
    await answers["machines.add"](c, { name: "box", reach: ["ssh", "box", "python3"] });
    assert.deepEqual(
      ((await answers["machines.list"](c, {})) as { name: string }[]).map((x) => x.name),
      [LOCAL, "box", "vm"],
    );
    await answers["machines.remove"](c, { name: "box" });
    assert.ok(calls.includes('remove {"name":"box"}'));
    assert.deepEqual(await m.port(LOCAL, 8000), { machine: LOCAL, port: 8000, address: "127.0.0.1:8000" });
    m.close();
  });

  it("lists its machines all the same where the service's details can't be read: a host's name then names none", async () => {
    const { s, calls } = service();
    const call = s.call;
    s.call = async (op, args) => {
      if (op === "details") throw new Error("no details");
      return call(op, args);
    };
    const m = new Machines({
      service: s,
      home: null,
      supervisorAt: () => new Supervisor(at),
      forwards: new PortForwards(),
      folder: "/h",
      machineOf: () => LOCAL,
      changed: () => undefined,
      say: () => undefined,
    });
    m.start();
    await until(() => calls.includes("list {}") && m.list().length === 2);
    assert.deepEqual(
      m.list().map((x) => x.name),
      [LOCAL, "vm"],
    );
    assert.equal(m.named("instance-1", "mac.local"), null);
    assert.equal(m.named("mac.local", "mac.local"), m.list()[0].label);
    m.close();
  });

  it("labels the home's own machine as its home names it, else This Mac on a Mac, else its host; another its name", async () => {
    const folder = fs.mkdtempSync(path.join(os.tmpdir(), "gx-label-"));
    try {
      const file = path.join(folder, "machine.json");
      assert.equal(ownLabel(file, "darwin", "mac.local"), THIS_MAC);
      assert.equal(ownLabel(file, "linux", "instance-1"), "instance-1");
      fs.writeFileSync(file, "{not json");
      assert.equal(ownLabel(file, "linux", "instance-1"), "instance-1");
      fs.writeFileSync(file, JSON.stringify({ name: "  " }));
      assert.equal(ownLabel(file, "darwin", "mac.local"), THIS_MAC);
      fs.writeFileSync(file, JSON.stringify({ name: "gcpvm" }));
      assert.equal(ownLabel(file, "darwin", "mac.local"), "gcpvm");
      const { s, calls } = service();
      const m = new Machines({
        service: s,
        home: null,
        supervisorAt: () => new Supervisor(at),
        forwards: new PortForwards(),
        folder,
        machineOf: () => LOCAL,
        changed: () => undefined,
        say: () => undefined,
      });
      m.start();
      await until(() => calls.includes("list {}"));
      assert.deepEqual(
        m.list().map((x) => [x.name, x.label]),
        [
          [LOCAL, "gcpvm"],
          ["vm", "vm"],
        ],
      );
      m.close();
    } finally {
      fs.rmSync(folder, { recursive: true, force: true });
    }
  });

  it("passes the system tier's machines by kind through to the service, and drops one a job removed", async () => {
    const { s, push, calls } = service();
    const changed: string[] = [];
    const m = new Machines({
      service: s,
      home: null,
      supervisorAt: () => new Supervisor(at),
      forwards: new PortForwards(),
      folder: "/h",
      machineOf: () => LOCAL,
      changed: (name) => changed.push(name),
      say: () => undefined,
    });
    m.start();
    await until(() => calls.includes("list {}"));
    const answers = m.answers();
    const c = {} as CallContext;
    const job = await answers["machines.create"](c, {
      name: "box",
      kind: "ssh",
      fields: { host: "box" },
      folder: "/work/project",
      to: null,
    });
    assert.deepEqual(job, { id: "j1", what: "create", state: "running" });
    assert.ok(
      calls.includes('create {"name":"box","kind":"ssh","fields":{"host":"box"},"folder":"/work/project"}'),
      calls.join("\n"),
    ); // (what was not given left to the service's defaults)
    assert.deepEqual(await answers["machines.jobs"](c, {}), [{ id: "j1", what: "add", state: "running" }]);
    await answers["machines.answer"](c, { job: "j1", choice: "other", folder: "/srv/p" });
    assert.ok(calls.includes('answer {"job":"j1","choice":"other","folder":"/srv/p"}'));
    assert.deepEqual(await answers["machines.details"](c, {}), [
      { name: "vm", listed: true, made: true, kind: "gcloud", hostname: "instance-1" },
    ]);
    // the service's refusals as their kinds: refused, invalid
    await assert.rejects(Promise.resolve(answers["machines.delete"](c, { name: "theirs" })), (e: unknown) => {
      return (e as { status?: number }).status === 403 && /did not set theirs up/.test(String((e as Error).message));
    });
    await assert.rejects(Promise.resolve(answers["machines.create"](c, { name: "x", kind: "vm" })), (e: unknown) => {
      return (e as { status?: number }).status === 400;
    });
    // a job's remove, told by `watch` alone: the list read again, the machine gone from it
    push({ name: "vm", state: "reachable", since: 1, there: home });
    await until(() => m.unreachable("vm") === null);
    await answers["machines.delete"](c, { name: "vm" });
    await s.call("remove", { name: "vm" }); // (the job's own work, in the service)
    push({ name: "vm", state: "unreachable", since: 2, why: "removed" });
    await until(() => m.list().length === 1);
    assert.deepEqual(
      m.list().map((x) => x.name),
      [LOCAL],
    );
    assert.match(String(m.unreachable("vm")), /not one this home reaches/);
    m.close();
  });

  it("reaches a port of a machine through a forward: each connection a `connect` there", async () => {
    const { s, push } = service();
    const m = new Machines({
      service: s,
      home: null,
      supervisorAt: () => new Supervisor(at),
      forwards: new PortForwards(),
      folder: "/h",
      machineOf: () => LOCAL,
      changed: () => undefined,
      say: () => undefined,
    });
    m.start();
    push({ name: "vm", state: "reachable", since: 1, there: home });
    await until(() => m.unreachable("vm") === null);
    const echo = net.createServer((sock) => sock.pipe(sock));
    await new Promise<void>((ok) => echo.listen(0, "127.0.0.1", () => ok()));
    const port = (echo.address() as net.AddressInfo).port;
    const got = await m.port("vm", port);
    assert.notEqual(got.address, `127.0.0.1:${port}`); // (a forward of its own)
    const [host, p] = got.address.split(":");
    const said = await new Promise<string>((ok) => {
      const c = net.createConnection(Number(p), host, () => c.write("hello"));
      c.on("data", (d) => {
        ok(d.toString());
        c.destroy();
      });
    });
    assert.equal(said, "hello");
    assert.equal((await m.port("vm", port)).address, got.address); // (kept)
    m.close();
    echo.close();
  });
});
