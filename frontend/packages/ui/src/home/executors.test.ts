import { describe, expect, it } from "vitest";
import {
  agentsOn,
  appsGiven,
  executorChoices,
  executorOf,
  folderNamedOn,
  folderOn,
  inSentence,
  LOCAL,
  machineLabel,
  machinesOf,
  machinesOffered,
  machineTrouble,
} from "./executors";
import { listFrom } from "./list";
import { actorOf, openInstanceOf } from "./testing";
import type { Ctx, Home } from "./types";

const isExecutor = (app: string) => app === "executor";
const ctxOf = (home: Partial<Home>): Ctx =>
  ({ home: { gatherers: [], ...home }, now: () => 2000, apps: () => [] }) as unknown as Ctx;

describe("an agent's executor, as the home says it (step 25)", () => {
  const a1 = actorOf("a1", { cwd: "/w/one" }),
    a2 = actorOf("a2", { cwd: "/w/two" }),
    a3 = actorOf("a3", { cwd: "/w/three" });
  const instances = {
    x1: openInstanceOf("x1", "executor", "g", { folder: "~/one", machine: "vm", agent: "a1" }),
    x2: openInstanceOf("x2", "executor", "g", { folder: "/w/shared" }),
    x3: openInstanceOf("x3", "executor", "h", { folder: "/w/two", agent: "a2" }), // (another group's)
    p1: openInstanceOf("p1", "notepad", "g", { folder: "/w/two", agent: "a2" }),
  };
  const tree = listFrom({ tasks: { tasks: [{ id: 1, name: null }], tasked: { a2: 1, "app:x2": 1 } } });

  it("is its own executor window, else its task's that is no agent's own, else the Local one at its folder", () => {
    const ctx = ctxOf({ instances, ...tree });
    expect(executorOf(ctx, "g", a1, isExecutor)).toEqual({ id: "x1", machine: "vm", folder: "~/one", via: "own" });
    expect(executorOf(ctx, "g", a2, isExecutor)).toEqual({
      id: "x2",
      machine: LOCAL,
      folder: "/w/shared",
      via: "task",
    });
    expect(executorOf(ctx, "g", a3, isExecutor)).toEqual({
      id: null,
      machine: LOCAL,
      folder: "/w/three",
      via: "local",
    });
    // known by the channel it was started under, too
    const started = actorOf("b1", { session: { started_as: "a1" } as never });
    expect(executorOf(ctx, "g", started, isExecutor).id).toBe("x1");
  });

  it("lists the machines This Mac first, says what is wrong with one, and offers a folder on each", () => {
    expect(machinesOf({}).map((m) => m.name)).toEqual([LOCAL]);
    const machines = [
      { name: LOCAL, reach: [], home: "/h", state: "reachable", since: null, why: null, there: "/h" },
      { name: "box", reach: ["sh"], home: "~/.g", state: "reachable", since: null, why: null, there: "/r/.g" },
      {
        name: "vm",
        reach: ["ssh"],
        home: "~/.g",
        state: "unreachable",
        since: 1000,
        why: "its link ended",
        there: null,
      },
    ];
    expect(machinesOf({ machines }).map((m) => m.name)).toEqual([LOCAL, "box", "vm"]);
    expect([machineLabel({ machines }, LOCAL), machineLabel({ machines }, "vm")]).toEqual(["This Mac", "vm"]);
    // (step 27) the home's own as the home calls it -- a home started on a machine, by the name it was listed by
    const named = [{ ...machines[0], label: "gcpvm" }, ...machines.slice(1)];
    expect([machineLabel({ machines: named }, LOCAL), machineLabel({ machines: named }, null)]).toEqual([
      "gcpvm",
      "gcpvm",
    ]);
    expect([machineLabel(null, LOCAL), machineLabel({}, "box")]).toEqual(["This Mac", "box"]);
    expect([inSentence("This Mac"), inSentence("gcpvm")]).toEqual(["this Mac", "gcpvm"]);
    const ago = (t: number | null | undefined) => `${t} s`;
    expect(["local", "box", "vm", "gone"].map((n) => machineTrouble({ machines }, n, ago))).toEqual([
      "",
      "",
      "unreachable since 1000 s",
      "not listed any more",
    ]);
    expect([folderOn(a1, LOCAL), folderOn(a1, "vm"), folderOn(actorOf("z"), "vm")]).toEqual(["/w/one", "~/one", "~"]);
    // (a new agent's, by the folder it starts in: a "+"'s machine drop-down)
    expect([folderNamedOn("/w/one/", "vm"), folderNamedOn("/w/one", LOCAL)]).toEqual(["~/one", "/w/one"]);
    expect(machinesOffered({ machines }, ago)).toEqual([
      { name: LOCAL, label: "This Mac", trouble: "" },
      { name: "box", label: "box", trouble: "" },
      { name: "vm", label: "vm", trouble: "unreachable since 1000 s" },
    ]);
    // (step 34) one added and not used by this home as a client: offered nowhere, but where something runs there now
    const unused = machines.map((m) => (m.name === "box" ? { ...m, used: false as const } : m));
    expect(machinesOffered({ machines: unused }, ago).map((m) => m.name)).toEqual([LOCAL, "vm"]);
    expect(machinesOffered({ machines: unused }, ago, "box").map((m) => m.name)).toEqual([LOCAL, "box", "vm"]);
  });

  it("finds the agents whose own executor runs on a machine", () => {
    expect(agentsOn({ instances }, "vm", isExecutor)).toEqual([{ group: "g", channel: "a1" }]);
    expect(agentsOn({ instances }, LOCAL, isExecutor)).toEqual([{ group: "h", channel: "a2" }]);
  });

  it("offers the picker the instances (34c), the folder on each, the one it is on now, under a head saying where", () => {
    const machines = [
      { name: LOCAL, reach: [], home: "/h", state: "reachable", since: null, why: null, there: "/h" },
      { name: "vm", reach: ["ssh"], home: "~/.g", state: "unreachable", since: 1000, why: null, there: null },
    ];
    const ago = (t: number | null | undefined) => `${t} s`;
    const named = actorOf("a3", { cwd: "/Users/me/three", name: { text: "Parser", by: "user" } });
    const here = executorChoices(
      { machines, home_dir: "/Users/me" },
      named,
      executorOf(ctxOf({}), "g", named, isExecutor),
      ago,
    );
    expect(here).toEqual({
      title: "Where Parser runs its commands · now This Lighthouse · ~/three",
      machines: [
        { name: LOCAL, label: "This Lighthouse", trouble: "", folder: "/Users/me/three", now: true },
        {
          name: "vm",
          label: "vm · a backend-only client",
          trouble: "unreachable since 1000 s",
          folder: "~/three",
          now: false,
        },
      ],
      machine: LOCAL,
      folder: "/Users/me/three",
    });
    // on another machine now: its folder there offered there, the head saying it as it is there
    const there = executorChoices({ machines }, a1, executorOf(ctxOf({ instances }), "g", a1, isExecutor));
    expect(there.title).toBe("Where this agent runs its commands · now vm · ~/one");
    expect(there.machines.map((m) => [m.name, m.folder, m.now])).toEqual([
      [LOCAL, "/w/one", false],
      ["vm", "~/one", true],
    ]);
  });

  it("lists the other apps given to an agent: attached, in its task, its group's; no executor that is an agent's own", () => {
    const given = {
      ...instances,
      n1: openInstanceOf("n1", "notes", "g"), // (a group app: every agent of the group's)
      b1: openInstanceOf("b1", "browser", "g", { attached: ["a1"] }),
      f1: openInstanceOf("f1", "lighthouse", "g", { attached: ["a2"] }),
      b2: openInstanceOf("b2", "browser", "h", { attached: ["a1"] }), // (another group's)
    };
    const ctx = ctxOf({ instances: given, ...tree });
    const groupApp = (app: string) => app === "notes";
    const ids = (a: typeof a1) => appsGiven(ctx, "g", a, isExecutor, groupApp).map((i) => i.id);
    expect(ids(a1)).toEqual(["n1", "b1"]); // its own executor (x1) is its executor, not one of these
    expect(ids(a2)).toEqual(["x2", "p1", "n1", "f1"]); // its task's: the executor that is no agent's, and the rest
    expect(appsGiven(ctx, "g", a3, isExecutor).map((i) => i.id)).toEqual([]);
  });
});
