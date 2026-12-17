// An app on its own (step 31, provisional: DESIGN.md): opened outside every group, in a group of one of its own
// (`self:app:<its id>`), never in a group of the home's nor in another's open one; one with an agent of its own, both on
// their own -- the agent an actor on its own, the instance in its group of one; the home read listing each app's group
// of one as a group with no agents.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import type { Manifest } from "@lighthouse/protocol";
import type { AppPlaces, Instance } from "../src/interfaces/apps.ts";
import type { AgentCalls } from "../src/interfaces/services.ts";
import { checkedInsert } from "../src/apps/events.ts";
import { startWithAgent } from "../src/apps/own_agents.ts";
import { withAppsAlone } from "../src/overview/assemble.ts";
import { manifest, platform, type Row } from "./relationships_home.ts";

describe("an app with no agent of its own, opened on its own", () => {
  it("is in a group of one of its own -- a new one each time, never a group's, nor another's open one", async () => {
    const { places, apps, home } = platform();
    const ins = places.instances;
    const work = path.join(home, "work");
    fs.mkdirSync(work);
    const theirs = await ins.open("pad", "g", work); // (one per folder: the group's open one)
    const a = await ins.openAlone("pad", work);
    assert.equal(a.gatherer, `self:app:${a.id}`);
    assert.notEqual(a.id, theirs.id, "not the group's open one at the same folder");
    // apps.open's `alone`: the group it names unread
    const b = (await places.instanceAnswers.open({ app: "pad", gatherer: "g", folder: work, alone: true })) as Row;
    assert.equal(b.gatherer, `self:app:${b.id}`);
    assert.notEqual(b.id, a.id, "a new one each time");
    assert.deepEqual(
      (await ins.instancesOf("g")).map((i) => i.id),
      [theirs.id],
      "the group holds its own alone",
    );
    assert.deepEqual(
      (await ins.instancesOf(a.gatherer)).map((i) => i.id),
      [a.id],
    );
    assert.equal((await ins.open("pad", "g", work)).id, theirs.id, "the group's open one: never one on its own");
    assert.deepEqual(places.tasksKept.of("g").tasked, {}, "nothing put in a task of the group");
    assert.deepEqual(
      apps.recorded
        .filter(([, kind]) => kind === "app_opened")
        .map(([, , payload]) => (payload.instance as Row).gatherer),
      ["g", a.gatherer, b.gatherer],
    );
  });

  it("read back with a group's records -- the home's one database has every group's -- stays in its own", async () => {
    const id = "e".repeat(16);
    const alone = { id, app: "pad", gatherer: `self:app:${id}`, folder: null, title: "t", data: {}, name: "" };
    const theirs = { ...alone, id: "f".repeat(16), gatherer: "g" };
    const opened = (i: Row) => ({
      type: "app_opened",
      payload: { instance: i },
      properties: { app: "pad", instance: i.id },
    });
    const { places } = platform({ events: { g: [opened(alone), opened(theirs)] } });
    assert.deepEqual(
      (await places.instances.instancesOf("g")).map((i) => i.id),
      [theirs.id],
    );
    assert.deepEqual(
      (await places.instances.instancesOf(`self:app:${id}`)).map((i) => i.id),
      [id],
    );
  });
});

describe("what an app on its own puts in, as the group its records are written under reads it", () => {
  it("a message with no channel names its own group of one -- the policy shows it to that group's agents alone: none", async () => {
    const id = "e".repeat(16);
    const alone: Instance = { id, app: "pad", gatherer: `self:app:${id}`, folder: null, title: "", data: {}, name: "" };
    const message = {
      type: "context_stream",
      payload: { stream: "#pad", author: "pad", text: "a line" },
      text: "a line",
    };
    const [events] = await checkedInsert(
      manifest("pad"),
      alone,
      [message],
      null,
      async () => true,
      () => 1000,
    );
    assert.equal((events[0].payload as Row).group, `self:app:${id}`, "not the home's first group it is written under");
  });
});

describe("starting an app with an agent of its own", () => {
  const app = manifest("scribe", { agent: { offered: true, name: "{app} in {folder}" } } as Partial<Manifest>);
  /** startWithAgent's parts: an agent service that starts `c9` (refusing, `refuse`), places that open (failing,
   * `fail`), link and attach, each call kept. */
  function parts(o: { fail?: boolean; workspace?: string } = {}) {
    const asked: [string, Row][] = [];
    const agents: AgentCalls = {
      call: async (op: string, args: Row = {}) => {
        asked.push([op, args]);
        if (op === "start") return { agent: "c9", machine: false };
        if (op === "session") return { session_id: "c9", gatherer: "self:c9" };
        if (op === "has_calls") return true;
        return null;
      },
    } as unknown as AgentCalls;
    const placed: [string, ...unknown[]][] = [];
    const places = {
      open: async (name: string, group: string, folder: string) => {
        placed.push(["open", name, group, folder]);
        if (o.fail) throw new Error("its backend would not open");
        return { id: "1".repeat(16), app: name, gatherer: group, folder, title: "", data: {}, name: "" } as Instance;
      },
      close: async (group: string, id: string) => void placed.push(["close", group, id]),
      link: async (group: string, id: string, agent: string, move: boolean, file: boolean) => (
        placed.push(["link", group, id, agent, move, file]),
        true
      ),
      attach: async (group: string, id: string, agent: string) => void placed.push(["attach", group, id, agent]),
    } as unknown as AppPlaces;
    const kept: [string, string, string][] = [];
    const own = { put: (a: string, n: string, i: string) => void kept.push([a, n, i]), of: () => null };
    const agentWorkspace = () => {
      assert.ok(o.workspace, "this launch uses the app workspace");
      return o.workspace;
    };
    return { o: { agents, places, own: own as never, manifest: () => app, agentWorkspace }, asked, placed, kept };
  }

  it("starts the agent on its own first, run under the group named, then opens the instance in its group of one", async () => {
    const p = parts();
    const dir = fs.mkdtempSync(path.join(fs.realpathSync(process.env.TMPDIR || "/tmp"), "alone-"));
    const got = await startWithAgent(p.o, "scribe", "g", dir, "claude", null, null, { alone: true });
    const start = p.asked.find(([op]) => op === "start")![1].spec as Row;
    assert.equal(start.group, "g", "run under the group named");
    assert.equal(start.alone, true, "an agent on its own");
    assert.deepEqual(p.placed, [
      ["open", "scribe", "self:c9", dir], // after the agent: in its group of one, no group of the home's
      ["link", "self:c9", "1".repeat(16), "c9", false, true], // (their task filed in App agents: 44.8)
      ["attach", "self:c9", "1".repeat(16), "c9"],
    ]);
    assert.deepEqual(p.kept, [["c9", "scribe", "1".repeat(16)]], "the instance's own agent");
    assert.equal(got.instance.gatherer, "self:c9");
  });

  it("the instance not opening, the agent is discarded: nothing on its own is left", async () => {
    const p = parts({ fail: true });
    const dir = fs.mkdtempSync(path.join(fs.realpathSync(process.env.TMPDIR || "/tmp"), "alone-"));
    await assert.rejects(
      startWithAgent(p.o, "scribe", "g", dir, "claude", null, null, { alone: true }),
      /would not open/,
    );
    assert.deepEqual(
      p.asked.filter(([op]) => op === "discard").map(([, a]) => a),
      [{ agent: "c9" }],
    );
  });

  it("in a group, as before: the instance opened in the group first, the agent started there, not on its own", async () => {
    const p = parts();
    const dir = fs.mkdtempSync(path.join(fs.realpathSync(process.env.TMPDIR || "/tmp"), "alone-"));
    await startWithAgent(p.o, "scribe", "g", dir, "claude");
    assert.equal((p.asked.find(([op]) => op === "start")![1].spec as Row).alone, false);
    assert.deepEqual(p.placed[0], ["open", "scribe", "g", dir]);
    // (44.8) any app's agent started with it: their task filed in App agents, its folder the one given
    assert.deepEqual(p.placed[1], ["link", "g", "1".repeat(16), "c9", false, true]);
    assert.equal((p.asked.find(([op]) => op === "start")![1].spec as Row).cwd, dir);
  });

  it("files Browser under App agents and uses its workspace unless given a directory", async () => {
    const dir = fs.mkdtempSync(path.join(fs.realpathSync(process.env.TMPDIR || "/tmp"), "browser-"));
    try {
      const workspace = path.join(dir, "apps", "browser", "agent");
      const browser = parts({ workspace });
      const opened = await startWithAgent(browser.o, "browser", "g", "", "claude");
      assert.equal(opened.instance.folder, workspace);
      assert.ok(fs.statSync(workspace).isDirectory());
      assert.equal((browser.asked.find(([op]) => op === "start")![1].spec as Row).cwd, workspace);
      assert.deepEqual(browser.placed[1], ["link", "g", opened.instance.id, "c9", false, true]);

      const custom = parts();
      const alternate = await startWithAgent(custom.o, "browser", "g", dir, "codex");
      assert.equal(alternate.instance.folder, dir);
      assert.equal((custom.asked.find(([op]) => op === "start")![1].spec as Row).cwd, dir);
      assert.deepEqual(custom.placed[1], ["link", "g", alternate.instance.id, "c9", false, true]);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
});

describe("the home read", () => {
  it("lists each app on its own's group of one that holds an open instance, as a group of one with no agents, with the groups of one", () => {
    const actorAlone = { name: "self:c9", agents: [{ channel: "c9" }], alone: true },
      group = { name: "g", agents: [{ channel: "c1" }] };
    const groups = [actorAlone, group]; // (as the home lists them: the actors on their own first)
    const where = { a: "g", b: "self:c9", c: "self:app:c", d: "self:app:c", e: "self:app:0e" };
    assert.deepEqual(withAppsAlone(groups, where), [
      actorAlone,
      { name: "self:app:0e", policy: null, agents: [], last: null, created: null, alone: true },
      { name: "self:app:c", policy: null, agents: [], last: null, created: null, alone: true },
      group,
    ]);
    assert.deepEqual(
      withAppsAlone([group], { e: "self:app:0e" }).map((g) => g.name),
      ["self:app:0e", "g"],
      "before the first group",
    );
    assert.deepEqual(
      withAppsAlone([actorAlone], { e: "self:app:0e" }).map((g) => g.name),
      ["self:c9", "self:app:0e"],
      "no group: after the rest",
    );
    assert.deepEqual(withAppsAlone(groups, { a: "g" }), groups, "none on its own: the groups as they were");
    const notices = (g: string) => ({ [g.slice(-2)]: { app: "pad", notices: [], last: null } });
    assert.deepEqual(
      withAppsAlone(groups, { e: "self:app:0e" }, notices)[1],
      {
        name: "self:app:0e",
        policy: null,
        agents: [],
        apps: { "0e": { app: "pad", notices: [], last: null } },
        last: null,
        created: null,
        alone: true,
      },
      "its app's notifications on its own row",
    );
  });
});
