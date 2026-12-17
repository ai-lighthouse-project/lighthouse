// What starts where (start-rules.ts): a new actor's directory, the folders a box offers, what a start button names, the
// apps that open with an agent of their own, the harnesses that start one here; the places things start in.
import { listFrom, listViews } from "./home/list";
import { describe, expect, it } from "vitest";
import {
  byLabel,
  canAlone,
  cwdOf,
  defaultHarness,
  folderClosed,
  folderPicks,
  foldersOf,
  groupOfPlace,
  groupSaid,
  lastPart,
  latestStart,
  opensWithAgent,
  placeCwd,
  placeGroupName,
  placeName,
  placeNow,
  placesOf,
  shortDir,
  startable,
  startCwd,
  startKind,
  startPlace,
  tooledOf,
  withAgentChosen,
  type StartActor,
  type StartApp,
  type StartHome,
} from "./start-rules";
import { harnessInfoOf, sessionOf } from "./home/testing";

const actor = (channel: string, cwd: string | null, last: number, session: string | null = null): StartActor => ({
  channel,
  cwd,
  last,
  ...(session ? { session: sessionOf({ cwd: session }) } : {}),
});

describe("directories", () => {
  it("an agent's: its own, else its session's", () => {
    expect(cwdOf(actor("a", "/w/a", 1))).toBe("/w/a");
    expect(cwdOf(actor("a", null, 1, "/w/s"))).toBe("/w/s");
    expect(cwdOf(actor("a", null, 1))).toBe("");
  });
  it("a new agent's: the latest active agent's that has one", () => {
    const g = { agents: [actor("a", "/w/a", 5), actor("b", null, 9), actor("c", "/w/c", 7)] };
    expect(startCwd(g)).toBe("/w/c");
    expect(startCwd({ agents: [] })).toBe("");
  });
  it("(32.3d1) never an agent's on a client: its directory is a path there", () => {
    const there = { ...actor("m", "/Users/u/work", 9), session: sessionOf({ cwd: "/Users/u/work", machine: "mac1" }) };
    const g = { agents: [actor("a", "/h/a", 5), there] };
    expect(startCwd(g)).toBe("/h/a");
    expect(foldersOf(g, "/h")).toEqual(["~/a"]);
    expect(startCwd({ agents: [there] })).toBe(""); // (none here: the form asks)
  });
  it("never an agent's another Lighthouse instance runs: its directory is a path on that instance's machine", () => {
    const peer = { ...actor("p", "/Users/u/work", 9), instance: { name: "laptop", home: "/Users/u/.lighthouse" } };
    const g = { agents: [actor("a", "/h/a", 5), peer] };
    expect(startCwd(g)).toBe("/h/a");
    expect(foldersOf(g, "/h")).toEqual(["~/a"]);
    expect(startCwd({ agents: [peer] })).toBe(""); // (none here: the form asks)
  });
  it("the folders its agents work in, newest first, each once, from the home folder; up to five a click away", () => {
    const g = { agents: [actor("a", "/h/x", 1), actor("b", "/h/y", 3), actor("c", "/h/x", 2)] };
    expect(foldersOf(g, "/h")).toEqual(["~/y", "~/x"]);
    expect(folderPicks(["~/x"], "~/x")).toEqual([]);
    expect(folderPicks(["~/x"], "~/y")).toEqual(["~/x"]);
    expect(folderPicks(["1", "2", "3", "4", "5", "6"], "1")).toEqual(["1", "2", "3", "4", "5"]);
    expect(lastPart("~/work/repo/")).toBe("repo");
  });
  it("a long directory by its last two folders", () => {
    expect(shortDir("/Users/someone/workspace/projects/deep/repo")).toBe("…/deep/repo");
    expect(shortDir("~/w/repo")).toBe("~/w/repo");
    expect(shortDir(null)).toBe("");
  });
});

describe("start buttons", () => {
  it("say an app with its agent on a harness, or an agent on a harness", () => {
    expect(startKind("app:docwriter:h1")).toEqual({ kind: "app", app: "docwriter", harness: "h1" });
    expect(startKind("app:docwriter:h:2")).toEqual({ kind: "app", app: "docwriter", harness: "h:2" });
    expect(startKind("h1")).toEqual({ kind: "actor", harness: "h1" });
  });
  it("open an app with its agent as the reader chose, where a harness can give it its tools", () => {
    // opened with its agent unless the reader said not (app_settings.py), where it offers one
    const app = (over: Partial<StartApp>): StartApp => ({ name: "x", label: "X", opens_with_agent: true, ...over });
    const offered = { offered: true, name: "{app}" };
    expect(withAgentChosen(app({ agent: offered }))).toBe(true);
    expect(withAgentChosen(app({ agent: offered, opens_with_agent: false }))).toBe(false);
    expect(withAgentChosen(app({}))).toBe(false);
    expect(opensWithAgent(app({ agent: offered }), [])).toBe(false);
    expect(opensWithAgent(app({ agent: offered }), ["h1"])).toBe(true);
    expect([app({ label: "b" }), app({ label: "a" })].sort(byLabel).map((a) => a.label)).toEqual(["a", "b"]);
  });
});

// a home: groups demo (the reader's "Demo") and side (the reader's "Side work"), an actor on its own; the list's
// folders "fixes" (new things in it start in demo), "Deep" in that, and "old", closed, nothing used in it since, and
// "away", hidden; the harnesses claude (runs, gives tools) and pi (not run here)
function home(over: Partial<StartHome> = {}): StartHome {
  return {
    gatherers: [
      { name: "demo", title: "Demo", last: 5, agents: [actor("a", "/h/demo", 5), actor("b", "/h/demo/sub", 2)] },
      { name: "side", title: "Side work", last: 9, agents: [actor("c", "/h/side", 9)] },
      { name: "self:d", alone: true, last: 1, agents: [actor("d", "/h/d", 1)] },
    ],
    ...listFrom({
      tree: {
        folders: [
          { id: 7, parent: null, name: "fixes", group: "demo" },
          { id: 8, parent: 7, name: "Deep" },
          { id: 9, parent: null, name: "old", closed: "2026-01-01T00:00:00Z" },
          { id: 10, parent: null, name: "away", hidden: "hidden" },
        ],
        filed: { b: 7 },
      },
    }),
    start_group: "side",
    merged: true,
    cwd: "/h",
    home_dir: "/h",
    harnesses: ["claude", "pi"],
    harness_info: {
      claude: harnessInfoOf({ runs: true, mcp: true, label: "Claude Code" }),
      pi: harnessInfoOf({ runs: false, label: "Pi" }),
    },
    ...over,
  };
}

describe("harnesses", () => {
  it("those that run here start an agent; those that give tools, an app's", () => {
    expect(startable(home())).toEqual(["claude"]);
    expect(tooledOf(home(), ["claude", "pi"])).toEqual(["claude"]);
    expect(startable(null)).toEqual([]);
  });
  it("the default first: the home's start harness where it runs, else its default harness, else the first that runs", () => {
    const info = {
      claude: harnessInfoOf({ runs: true, label: "Claude Code" }),
      codex: harnessInfoOf({ runs: true, label: "Codex" }),
      pi: harnessInfoOf({ runs: false, label: "Pi" }),
    };
    const h = (over: Partial<StartHome>) =>
      home({ harnesses: ["claude", "codex", "pi"], harness_info: info, harness_default: "claude", ...over });
    expect([defaultHarness(h({ start_harness: "codex" })), startable(h({ start_harness: "codex" }))]).toEqual([
      "codex",
      ["codex", "claude"],
    ]);
    expect(startable(h({}))).toEqual(["claude", "codex"]);
    expect(defaultHarness(h({ start_harness: "pi" }))).toBe("claude"); // (one not run here: never)
    expect(defaultHarness(h({ harnesses: ["pi", "codex"] }))).toBe("codex");
    expect(defaultHarness(h({ harnesses: ["pi"] }))).toBeNull();
  });
});

describe("places (step 35: a folder of the list, and the group picked where it is not the folder's)", () => {
  it("a place as it is now: its folder still in the list (else the top); a group picked still there, unless the folder's", () => {
    const h = home();
    expect(placeNow(h, { folder: 7 }, null)).toEqual({ folder: 7 });
    expect(placeNow(h, { folder: 9 }, null)).toEqual({ folder: null }); // closed: the top
    expect(placeNow(h, { folder: 10 }, null)).toEqual({ folder: null }); // hidden: the top
    expect(placeNow(h, { folder: 8, group: "side" }, null)).toEqual({ folder: 8, group: "side" });
    expect(placeNow(h, { folder: 8, group: "demo" }, null)).toEqual({ folder: 8 }); // (the folder's own)
    expect(placeNow(h, { folder: null, group: "gone" }, null)).toBeNull(); // its group gone
    expect(placeNow(h, { folder: null, group: "self:" }, null)).toEqual({ folder: null, group: "self:" });
    expect(placeNow(home({ merged: false }), { folder: null, group: "self:" }, null)).toBeNull();
    expect(canAlone(home({ harnesses: [] }), null)).toBe(false);
  });
  it("reads a place kept before step 35: a group's folder, or on its own", () => {
    const h = home();
    expect(placeNow(h, { g: "demo", folder: 8 }, null)).toEqual({ folder: 8 });
    expect(placeNow(h, { g: "demo", folder: null }, null)).toEqual({ folder: null, group: "demo" });
    expect(placeNow(h, { alone: true }, null)).toEqual({ folder: null, group: "self:" });
  });
  it("where things start: the place kept, else the top -- in the selected agent's group", () => {
    const h = home();
    expect(startPlace(h, { folder: 7 }, "side")).toEqual({ folder: 7 });
    expect(startPlace(h, null, "demo")).toEqual({ folder: null, group: "demo" });
    expect(startPlace(h, null, null)).toEqual({ folder: null });
    expect(startPlace(h, { folder: 7, group: "gone" }, "demo")).toEqual({ folder: null, group: "demo" });
    // (an actor selected in a group this home offers no start in -- one another Lighthouse keeps: the list's top)
    expect(startPlace(h, null, "elsewhere")).toEqual({ folder: null });
  });
  it("its group: the one picked, else the folder's setting, else the start group; said by its title", () => {
    const h = home();
    expect([{ folder: 8 }, { folder: 9 }, { folder: 8, group: "side" }].map((p) => placeGroupName(h, p))).toEqual([
      "demo",
      "side",
      "side",
    ]);
    expect(groupOfPlace(h, { folder: 8 }, null)?.name).toBe("demo");
    expect(groupOfPlace(h, { folder: null, group: "self:" }, h.gatherers[1])?.name).toBe("side"); // (run under)
    expect([groupSaid(h, "demo"), groupSaid(h, "self:"), groupSaid(h, "gone")]).toEqual(["Demo", "On its own", "gone"]);
  });
  it("named by its folder's path, or the list's top", () => {
    const h = home();
    expect(placeName(h, { folder: 8 })).toBe("fixes › Deep");
    expect(placeName(h, { folder: null })).toBe("Top of the list");
    expect(placeName(h, null)).toBe("Top of the list");
  });
  it("a menu's: the top, then the folders in the list under it by name, each at its depth", () => {
    expect(placesOf(home()).map((p) => [p.name, p.depth])).toEqual([
      ["Top of the list", 0],
      ["fixes", 1],
      ["Deep", 2],
    ]);
  });
  it("a closed folder is shown closed until an agent in it is used after it was closed", () => {
    const h = home();
    const old = listViews(h).tree.folders.find((f) => f.id === 9)!;
    expect(folderClosed(h, old)).toBe(true);
    h.items = { ...h.items, a: "folder:9" }; // a, last active before it was closed
    expect(folderClosed(h, old)).toBe(true);
    h.gatherers[0].agents[0].last = Date.parse("2026-02-01T00:00:00Z") / 1000;
    expect(folderClosed(h, old)).toBe(false);
  });
  it("its directory: its group's latest active agent's, from the home folder; on its own, any agent's", () => {
    const h = home();
    expect(placeCwd(h, { folder: 7 }, null)).toBe("~/demo");
    expect(placeCwd(h, { folder: null }, null)).toBe("~/side");
    expect(placeCwd(h, { folder: null, group: "self:" }, h.gatherers[1])).toBe("~/side");
    expect(placeCwd(h, null, null)).toBe("~");
  });
  it("the latest start: the session made last, not a coordinator's -- its folder, its group where not the folder's", () => {
    const h = home();
    expect(latestStart(h)).toBeNull();
    const started = (channel: string, at: string, more: Partial<StartActor> = {}): StartActor => ({
      ...actor(channel, "/h/demo", 1),
      session: sessionOf({ cwd: "/h/demo", harness: "claude", created_at: at }),
      ...more,
    });
    h.gatherers[0].agents.push(started("e", "2026-03-01T00:00:00Z"));
    h.gatherers[1].agents.push(started("f", "2026-03-02T00:00:00Z", { role: "coordinator" }));
    h.items = { ...h.items, e: "folder:7" };
    expect(latestStart(h)).toEqual({ place: { folder: 7 }, harness: "claude", channel: "e" });
    h.gatherers[2].agents.push(started("g", "2026-03-03T00:00:00Z"));
    expect(latestStart(h)).toEqual({ place: { folder: null, group: "self:" }, harness: "claude", channel: "g" });
  });
});
