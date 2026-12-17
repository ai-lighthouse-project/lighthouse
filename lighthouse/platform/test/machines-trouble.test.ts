// machines/' trouble (DESIGN.md, Step 25, 1, "Trouble") on a fake machines service: a machine's link's trouble as the
// service's `watch` told it -- what its reach wrote, its cause in plain words, when it is tried next, its tries --
// merged into machines.details (the system tier's, Settings'), never into machines.list, which the home read carries
// and each try would change; none merged before the service told a state; machines.retry passed on to the service.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { PortForwards } from "../src/connections/forwards/forwards.ts";
import type { CallContext } from "../src/interfaces/dispatch.ts";
import { LOCAL } from "../src/interfaces/machines.ts";
import type { Feed, MachinesCalls } from "../src/interfaces/services.ts";
import { Machines } from "../src/machines/machines.ts";

const DOWN = {
  name: "vm",
  state: "unreachable",
  since: 1,
  why: "its far end did not start: its pipe closed (its reach ended: 1)",
  tries: 7,
  said: "ERROR: (gcloud.compute.ssh) ... Reauthentication failed.",
  hint: "gcloud's login on this Mac has expired.",
  next: 1_700_000_060,
};

const until = async (ok: () => boolean) => {
  for (let i = 0; i < 200 && !ok(); i++) await new Promise((r) => setTimeout(r, 10));
};

describe("machines/: a machine's trouble", () => {
  it("merges what the service told of its link into machines.details, not machines.list; retry passed on", async () => {
    const calls: string[] = [];
    const pushed: Record<string, unknown>[] = [];
    let wake: (() => void) | null = null;
    const s: MachinesCalls = {
      call: async (op, args = {}) => {
        calls.push(`${op} ${JSON.stringify(args)}`);
        if (op === "list") return [{ name: "vm", reach: ["ssh", "vm", "python3"], home: "~/.lighthouse-node" }];
        if (op === "details") return [{ name: "vm", listed: true, made: true, kind: "gcloud" }];
        if (op === "retry") return { ...DOWN, next: null };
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
      supervisorAt: () => {
        throw new Error("no supervisor in this test");
      },
      forwards: new PortForwards(),
      folder: "/h",
      machineOf: () => LOCAL,
      changed: () => undefined,
      say: () => undefined,
    });
    m.start();
    await until(() => calls.includes("list {}"));
    const answers = m.answers();
    const c = {} as CallContext;
    // none told yet: the service's details as they are
    assert.deepEqual(await answers["machines.details"](c, {}), [
      { name: "vm", listed: true, made: true, kind: "gcloud" },
    ]);
    push(DOWN);
    await until(() => m.unreachable("vm") !== null && m.trouble("vm").tries === 7);
    assert.deepEqual(await answers["machines.details"](c, {}), [
      {
        name: "vm",
        listed: true,
        made: true,
        kind: "gcloud",
        said: DOWN.said,
        hint: DOWN.hint,
        next: DOWN.next,
        tries: 7,
      },
    ]);
    const vm = m.list().find((x) => x.name === "vm") as unknown as Record<string, unknown>;
    assert.equal(vm.why, DOWN.why);
    for (const k of ["said", "hint", "next", "tries"]) assert.ok(!(k in vm), k); // (the home read's: unchanged by a try)
    assert.deepEqual(await answers["machines.retry"](c, { name: "vm" }), { ...DOWN, next: null });
    assert.ok(calls.includes('retry {"name":"vm"}'), calls.join("\n"));
    m.close();
  });
});
