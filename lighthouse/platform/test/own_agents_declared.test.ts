// (1.17, DESIGN.md step 44) An app's [[agents]]: made as its instance opens, the instance's own, named as each entry
// says, started with no message -- and closed with the instance (own_agents.ts's Messenger `declared`, `closeOwn`).
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { parseManifest } from "@lighthouse/protocol";
import { Messenger, worksInFolder } from "../src/apps/own_agents.ts";
import type { AppPlaces, OwnAgents } from "../src/interfaces/apps.ts";
import type { AgentCalls } from "../src/interfaces/services.ts";
import { inst } from "./agent_tools_parts.ts";

function made() {
  const asked: [string, Record<string, unknown>][] = [];
  let n = 0;
  const agents = {
    call: async (op: string, args: Record<string, unknown>) => {
      asked.push([op, args]);
      if (op === "start") return { agent: `a${++n}`, machine: false };
      if (op === "discard" && args.agent !== "a1") throw new Error("a turn of it has ended"); // (a1: never messaged)
      if (op === "stop" && args.agent === "a3") throw new Error("not running here");
      return null;
    },
  } as unknown as AgentCalls;
  const rows = new Map<string, [string, string]>();
  const own = {
    put: (agent: string, app: string, instance: string) => void rows.set(agent, [app, instance]),
    ofInstance: (instance: string) => [...rows].filter(([, [, i]]) => i === instance).map(([a]) => a),
  } as unknown as OwnAgents;
  const attached: string[] = [];
  const linked: unknown[][] = [];
  const places = {
    link: async (...args: unknown[]) => (linked.push(args), true),
    attach: async (_g: string, i: string, c: string, by: string) => void attached.push(`${i} ${c} ${by}`),
  } as unknown as AppPlaces;
  return { messenger: new Messenger(agents, own, () => places), asked, rows, attached, linked };
}

describe("own_agents.ts: an app's [[agents]] (1.17)", () => {
  const desk = parseManifest({
    name: "desk",
    label: "Desk",
    instances: "per-folder", // (its instances work in their folder: its agents too)
    agents: [{ name: "{app} reader · {folder}" }, {}],
  });

  it("makes each for a new instance, at its folder, named as its entry says, the instance's own", async () => {
    const { messenger, asked, rows, attached, linked } = made();
    const got = await messenger.declared(inst("d1", "desk", { folder: "/w/paper" }), desk, "/unused/agent");
    assert.deepEqual(got, ["a1", "a2"]);
    const starts = asked.filter(([op]) => op === "start").map(([, a]) => a.spec as Record<string, unknown>);
    assert.deepEqual(
      starts.map((s) => [s.group, s.cwd, s.message]),
      [
        ["g", "/w/paper", null],
        ["g", "/w/paper", null],
      ],
    ); // (no message: started once something messages it)
    const names = asked.filter(([op]) => op === "rename").map(([, a]) => [a.agent, a.name, a.group]);
    assert.deepEqual(names, [
      ["a1", "Desk reader · paper", "g"],
      ["a2", "Desk · paper", "g"],
    ]); // (named at once: a start takes no name)
    assert.deepEqual(
      [...rows],
      [
        ["a1", ["desk", "d1"]],
        ["a2", ["desk", "d1"]],
      ],
    );
    assert.deepEqual(attached, ["d1 a1 app", "d1 a2 app"]);
    // (DESIGN.md 44.8) made by the app: filed in the App agents folder (`file`)
    assert.deepEqual(
      linked.map((a) => [a[2], a[4]]),
      [
        ["a1", true],
        ["a2", true],
      ],
    );
  });

  it("creates and reuses the app workspace for instances without a local folder", async (t) => {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "declared-agents-"));
    t.after(() => fs.rmSync(home, { recursive: true, force: true }));
    const workspace = path.join(home, "apps", "desk", "agent");
    const { messenger, asked } = made();

    await messenger.declared(inst("d2", "desk", { folder: null }), desk, workspace);
    assert.ok(fs.statSync(workspace).isDirectory());
    await messenger.declared(inst("d3", "desk", { folder: "/there", machine: "vm" }), desk, workspace);
    const cwds = asked.filter(([op]) => op === "start").map(([, a]) => (a.spec as Record<string, unknown>).cwd);
    assert.deepEqual(cwds, [workspace, workspace, workspace, workspace]);
  });

  it("puts an app's agents in its workspace when its instances do not work in a folder, wherever it was opened", async (t) => {
    // (Mail, Calendar: one per group, opened at the home folder from the Dock or at an agent's project by its call)
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "declared-agents-"));
    t.after(() => fs.rmSync(home, { recursive: true, force: true }));
    const workspace = path.join(home, "apps", "inbox", "agent");
    const inbox = parseManifest({ name: "inbox", label: "Inbox", agents: [{ name: "{app}" }] });
    const { messenger, asked } = made();
    await messenger.declared(inst("m1", "inbox", { folder: os.homedir() }), inbox, workspace);
    await messenger.declared(inst("m2", "inbox", { folder: "/w/project" }), inbox, workspace);
    const cwds = asked.filter(([op]) => op === "start").map(([, a]) => (a.spec as Record<string, unknown>).cwd);
    assert.deepEqual(cwds, [workspace, workspace]);
    assert.ok(fs.statSync(workspace).isDirectory());
    const names = asked.filter(([op]) => op === "rename").map(([, a]) => a.name);
    assert.deepEqual(names, ["Inbox", "Inbox"]);
  });

  it("worksInFolder: per folder, checkout or repository, or docs -- not one per group, nor many", () => {
    const of = (o: Record<string, unknown>) => worksInFolder(parseManifest({ name: "x", ...o }));
    assert.deepEqual(
      ["one", "per-folder", "per-checkout", "per-repository", "many"].map((instances) => of({ instances })),
      [false, true, true, true, false],
    );
    assert.equal(of({ instances: "many", capabilities: { docs: true } }), true);
    assert.equal(of({}), false); // (one per group, by default)
  });

  it("forgets with its instance an own agent never messaged, closes any other, one that will not left as it is", async () => {
    const { messenger, asked } = made();
    await messenger.declared(inst("d1", "desk"), desk, "/unused/agent");
    await messenger.declared(inst("d2", "desk"), desk, "/unused/agent"); // (a3, a4)
    assert.deepEqual(await messenger.closeOwn(inst("d1", "desk")), ["a1", "a2"]);
    assert.deepEqual(await messenger.closeOwn(inst("d2", "desk")), ["a3", "a4"]);
    const asks = asked.filter(([op]) => op === "discard" || op === "stop").map(([op, a]) => `${op} ${a.agent}`);
    assert.deepEqual(asks, ["discard a1", "discard a2", "stop a2", "discard a3", "stop a3", "discard a4", "stop a4"]);
    assert.deepEqual(await messenger.closeOwn(inst("d9", "desk")), []);
  });

  it("(1.19) closes one agent as an app closes its own: forgotten if never messaged, else stopped; stop's refusal said", async () => {
    const { messenger, asked } = made();
    await messenger.declared(inst("d1", "desk"), desk, "/unused/agent"); // (a1 never messaged, a2 messaged)
    await messenger.declared(inst("d2", "desk"), desk, "/unused/agent"); // (a3: will not stop)
    await messenger.close("a1");
    await messenger.close("a2");
    await assert.rejects(messenger.close("a3"), /not running here/);
    const asks = asked.filter(([op]) => op === "discard" || op === "stop").map(([op, a]) => `${op} ${a.agent}`);
    assert.deepEqual(asks, ["discard a1", "discard a2", "stop a2", "discard a3", "stop a3"]);
  });
});
