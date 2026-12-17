// A task's members and a task by its id, found from what the tree and a group's actors are now -- made once for them,
// and made again as either changes.
import { describe, expect, it } from "vitest";
import { listFrom } from "./list";
import { appShown, appTitle, soleActor, taskById, taskLead, taskMembers, taskOf } from "./tasks";
import { actorOf, gathererOf, sessionOf } from "./testing";
import type { AppItem, Ctx, Home } from "./types";

const ctxOf = (home: Partial<Home>): Ctx =>
  ({ home: { gatherers: [], ...home }, now: () => 2000, apps: () => [] }) as unknown as Ctx;
const channels = (as: { channel: string }[]) => as.map((a) => a.channel);

describe("a task's members", () => {
  const a1 = actorOf("a1", { last: 10 }),
    a2 = actorOf("a2", { last: 30 }),
    a3 = actorOf("a3", { last: 20, session: sessionOf({ started_as: "was" }) }),
    a4 = actorOf("a4");
  const g = gathererOf("g", [a1, a2, a3, a4]);
  const tasks = {
    tasks: [
      { id: 1, name: "Pair" },
      { id: 2, name: null },
    ],
    tasked: { a1: 1, a2: 1, was: 2 },
  };

  it("are the group's agents in it, one in it as the channel it was started under too", () => {
    const ctx = ctxOf({ gatherers: [g], ...listFrom({ tasks }) });
    expect(channels(taskMembers(ctx, g, 1))).toEqual(["a1", "a2"]);
    expect(channels(taskMembers(ctx, g, 2))).toEqual(["a3"]);
    expect(taskMembers(ctx, g, 3)).toEqual([]);
    expect(taskOf(ctx, a4)).toBeNull();
    expect(taskById(ctx, 2)?.id).toBe(2);
    expect(taskById(ctx, 9)).toBeNull();
    expect(taskById(ctx, null)).toBeNull();
    expect(soleActor(ctx, g, 2)).toBe(a3);
    expect(soleActor(ctx, g, 1)).toBeNull();
  });

  it("are a copy each time: a caller sorting them leaves the next caller's as the group lists them", () => {
    const ctx = ctxOf({ gatherers: [g], ...listFrom({ tasks }) });
    expect(taskLead(ctx, g, 1)).toBe(a2); // (sorts them, the latest first)
    taskMembers(ctx, g, 1).reverse();
    expect(channels(taskMembers(ctx, g, 1))).toEqual(["a1", "a2"]);
  });

  it("follow the tree and the group as they change: a new tree, or a group's new agents", () => {
    const ctx = ctxOf({ gatherers: [g], ...listFrom({ tasks }) });
    expect(channels(taskMembers(ctx, g, 1))).toEqual(["a1", "a2"]);
    // the tree changed (a home's change, or the page's own edit): a4 put in task 1
    Object.assign(ctx.home, listFrom({ tasks: { ...tasks, tasked: { ...tasks.tasked, a4: 1 } } }));
    expect(channels(taskMembers(ctx, g, 1))).toEqual(["a1", "a2", "a4"]);
    // the group's actors changed: a new one in task 1
    const a5 = actorOf("a5"),
      g2 = gathererOf("g", [a1, a2, a3, a4, a5]);
    Object.assign(ctx.home, listFrom({ tasks: { ...tasks, tasked: { ...tasks.tasked, a4: 1, a5: 1 } } }));
    expect(channels(taskMembers(ctx, g2, 1))).toEqual(["a1", "a2", "a4", "a5"]);
    expect(channels(taskMembers(ctx, g, 1))).toEqual(["a1", "a2", "a4"]); // (g's actors, as they were)
  });
});

describe("an app's name", () => {
  const browser = (over: Partial<AppItem>): AppItem => ({
    app: { name: "browser", label: "Browser" } as AppItem["app"],
    id: "i1",
    title: "",
    name: "",
    folder: null,
    ...over,
  });
  it("is its kind when it works only in its agents' own folder, which it titled itself by", () => {
    const o = browser({ title: "agent", folder: "/home/u/.lighthouse/apps/browser/agent" });
    expect(appShown(o)).toBe("Browser");
    expect(appTitle(o)).toBe("Browser");
  });
  it("is its folder's where the user gave it one, even one called agent, and the user's name over either", () => {
    expect(appShown(browser({ title: "agent", folder: "/home/u/work/agent" }))).toBe("agent");
    expect(appShown(browser({ title: "papers", folder: "/home/u/papers" }))).toBe("papers");
    expect(
      appShown(browser({ title: "agent", folder: "/home/u/.lighthouse/apps/browser/agent", name: "Flights" })),
    ).toBe("Flights");
  });
});
