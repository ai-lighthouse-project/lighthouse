// machines/' clients (DESIGN.md, "Step 32", 32.1) on a fake machines service: a machine the service says is a client
// that dialed in (its 1.5 `dialed`: reached back over its own link) listed so -- `dialed` on it alone, so a home with
// none reads as it did.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { PortForwards } from "../src/connections/forwards/forwards.ts";
import { LOCAL } from "../src/interfaces/machines.ts";
import type { Feed, MachinesCalls } from "../src/interfaces/services.ts";
import { Machines } from "../src/machines/machines.ts";

const until = async (ok: () => boolean) => {
  for (let i = 0; i < 200 && !ok(); i++) await new Promise((r) => setTimeout(r, 10));
};

describe("machines/: clients", () => {
  it("lists a client that dialed in as one, the machines this home reaches as before", async () => {
    const calls: string[] = [];
    const s: MachinesCalls = {
      call: async (op) => {
        calls.push(op);
        if (op === "list")
          return [
            { name: "vm", reach: ["ssh", "vm", "python3"], home: "~/.lighthouse-node", dialed: false },
            {
              name: "mac1",
              reach: ["/g/.venv/bin/python", "-m", "lighthouse.core.link.back", "/s", "python3"],
              home: "/c/windows/srv/node",
              dialed: true,
            },
          ];
        throw new Error(op);
      },
      feed: async () => {
        let over = false;
        let wake: (() => void) | null = null;
        const feed: Feed = {
          cancel: () => {
            over = true;
            wake?.();
          },
          async *[Symbol.asyncIterator]() {
            const told: unknown[] = []; // (no state is told in this test)
            while (!over) {
              if (told.length) yield told.shift();
              else await new Promise<void>((ok) => (wake = ok));
            }
          },
        };
        return feed;
      },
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
    await until(() => m.list().length === 3);
    const listed = m.list();
    assert.deepEqual(
      listed.map((x) => [x.name, x.dialed ?? null]),
      [
        [LOCAL, null],
        ["mac1", true],
        ["vm", null],
      ],
    ); // (the home first, then by name)
    assert.ok(!("dialed" in listed[2]), "absent where it is not one");
    m.close();
  });
});
