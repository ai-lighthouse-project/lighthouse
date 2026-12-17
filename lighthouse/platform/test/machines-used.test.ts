// machines/ in step 34 (DESIGN.md "Step 34"; machines 1.7) on a fake machines service: a machine added and not used by
// this home as a client says so (`used: false`, the home read's MachineSeen) and nothing is placed on it -- refused
// saying to start a client there first -- while one used, and one listed before 1.7 (no `used`), is placed as before;
// and the system tier's instances, use, unuse, folders and create's folders passed through to the service.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { PortForwards } from "../src/connections/forwards/forwards.ts";
import type { CallContext } from "../src/interfaces/dispatch.ts";
import { LOCAL } from "../src/interfaces/machines.ts";
import type { Feed, MachinesCalls } from "../src/interfaces/services.ts";
import { Machines } from "../src/machines/machines.ts";

const until = async (ok: () => boolean) => {
  for (let i = 0; i < 200 && !ok(); i++) await new Promise((r) => setTimeout(r, 10));
};

const FOUND = [{ machine: "local", folders: ["~/.lighthouse"], found: [], said: [], error: null }];

function setUp() {
  const calls: string[] = [];
  let boxUsed = false;
  const pushed: Record<string, unknown>[] = [];
  let wake: (() => void) | null = null;
  const s: MachinesCalls = {
    call: async (op, args = {}) => {
      calls.push(`${op} ${JSON.stringify(args)}`);
      if (op === "list")
        return [
          { name: "old", reach: ["ssh", "old", "python3"], home: "~/.lighthouse-node" }, // (listed before 1.7)
          {
            name: "box",
            reach: ["ssh", "box", "python3"],
            home: "~/.lighthouse-node",
            used: boxUsed,
            folders: ["~/g"],
          },
          { name: "vm", reach: ["ssh", "vm", "python3"], home: "~/.lighthouse-node", used: true },
        ];
      if (op === "instances") return FOUND;
      if (op === "use" || op === "unuse") {
        boxUsed = op === "use";
        return { name: args.name, used: boxUsed };
      }
      if (op === "folders") return (args.folders as string[] | undefined) ?? ["~/.lighthouse"];
      if (op === "create") return { id: "j1", what: "add", state: "running" };
      if (op === "starting")
        return { what: args.what, machine: args.machine, folder: args.folder, command: "lighthouse" };
      if (op === "start") return { id: "j2", what: "start", state: "running" };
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
  const m = new Machines({
    service: s,
    home: null,
    supervisorAt: () => ({}) as never,
    forwards: new PortForwards(),
    folder: "/h",
    machineOf: () => LOCAL,
    changed: () => undefined,
    say: () => undefined,
  });
  return { m, calls, push };
}

describe("machines/: clients of this home (step 34)", () => {
  it("says one added and not used, and places nothing on it; one used, or listed before 1.7, as before", async () => {
    const { m, calls, push } = setUp();
    m.start();
    await until(() => calls.includes("list {}"));
    for (const name of ["old", "box", "vm"]) push({ name, state: "reachable", since: 1, there: `/n/${name}` });
    await until(() => m.unreachable("old") === null && m.unreachable("box") === null && m.unreachable("vm") === null);
    assert.deepEqual(
      m.list().map((x) => [x.name, x.used]),
      [
        [LOCAL, undefined],
        ["box", false],
        ["old", undefined],
        ["vm", undefined],
      ],
    );
    assert.deepEqual(m.list().find((x) => x.name === "box")?.folders, ["~/g"]);
    const refused = m.placeAt("box") as { why: string };
    assert.match(refused.why, /^box is no client of this Lighthouse: start a client there first/);
    for (const name of ["old", "vm"]) assert.ok(!("why" in m.placeAt(name)), name);
    // started a client there: the list read again before it is answered, and placed on from then on
    await m.answers()["machines.use"]({} as CallContext, { name: "box" });
    assert.ok(!("why" in m.placeAt("box")), "used now");
    assert.equal(m.list().find((x) => x.name === "box")?.used, undefined);
    m.close();
  });

  it("passes instances, use, unuse, folders and create's folders on to the service", async () => {
    const { m, calls } = setUp();
    const answers = m.answers();
    const c = {} as CallContext;
    assert.deepEqual(await answers["machines.instances"](c, {}), FOUND);
    assert.deepEqual(await answers["machines.use"](c, { name: "box" }), { name: "box", used: true });
    assert.deepEqual(await answers["machines.unuse"](c, { name: "box" }), { name: "box", used: false });
    assert.deepEqual(await answers["machines.folders"](c, { name: "box", folders: ["~/g"] }), ["~/g"]);
    assert.deepEqual(await answers["machines.folders"](c, { name: LOCAL }), ["~/.lighthouse"]);
    await answers["machines.create"](c, { name: "n1", kind: "ssh", fields: { host: "n1" }, folders: ["~/x"] });
    const said = { what: "client", machine: "vm", path: "/home/u/.lighthouse", folder: "/c/vm" };
    assert.deepEqual(await answers["machines.starting"](c, said), {
      what: "client",
      machine: "vm",
      folder: "/c/vm",
      command: "lighthouse",
    });
    await answers["machines.start"](c, { what: "server", machine: LOCAL, folder: "/n", port: 4977 });
    assert.deepEqual(
      calls.filter((x) => !x.startsWith("list") && !x.startsWith("details")), // (each re-read: its list, its hosts)
      [
        "instances {}",
        'use {"name":"box"}',
        'unuse {"name":"box"}',
        'folders {"name":"box","folders":["~/g"]}',
        'folders {"name":"local"}',
        'create {"name":"n1","kind":"ssh","fields":{"host":"n1"},"folders":["~/x"]}',
        'starting {"what":"client","machine":"vm","path":"/home/u/.lighthouse","folder":"/c/vm"}',
        'start {"what":"server","machine":"local","folder":"/n","port":4977}',
      ],
    );
    m.close();
  });
});
