// (The user's) A GALAXIA'S FRAME in Settings -> Galaxias (galaxias.ts's cards): which Lighthouse it is said by the frame
// alone; in it the server by its alias, machine and home path, then its clients by theirs -- this window's own client
// by the alias and machine its server lists it by (the home read's `this_instance`), never "This Lighthouse".
import { describe, expect, it } from "vitest";
import { cards } from "./galaxias";
import { machinesOf } from "./model";
import type { Found, Listed } from "./types";

const LISTED = [
  { name: "local", reach: [], home: "/h", state: "reachable", since: null, why: null, there: "/Users/u/.galaxia" },
] as Listed[];
const found = (more: Record<string, unknown> = {}): Found[] => [
  {
    machine: "local",
    folders: ["~/.galaxia"],
    host: null,
    user: "u",
    found: [{ kind: "server", path: "/Users/u/.galaxia", running: true, id: "me", this: true, ...more }],
    said: [],
    error: null,
  },
];

describe("a Lighthouse's frame", () => {
  it("a client's window: its server by alias, machine and home path; its own row by its alias and machine", () => {
    const moved = found({ replica_machine: "vm", replica_of: "/vm/data" });
    const [mine] = cards(machinesOf(LISTED, []), moved, {}, { name: "mac-full", machine: "laptop-1" });
    expect([mine.mine, mine.head.name, mine.head.where]).toEqual([true, "vm", "on vm · home path: /vm/data"]);
    expect(mine.here).toBe("local-replica");
    expect(mine.clients.map((r) => [r.key, r.name, r.kind, r.where])).toEqual([
      ["local-replica", "mac-full", "Local replica", "on laptop-1 · home path: /Users/u/.galaxia · running"],
    ]);
  });

  it("a whole home's window: it is the server's own, said by its machine where no client names it", () => {
    const [mine] = cards(machinesOf(LISTED, []), found(), {});
    expect([mine.here, mine.head.name]).toEqual(["local", "This Mac"]);
    expect(mine.head.where).toBe("on this Mac · home path: /Users/u/.galaxia · running");
  });
});
