// An app's agents.start, attached (apps.ts's `startAgent`): where the agent it starts works -- the folder the app names,
// else the instance's for an app that works in its folder (own_agents.ts's `worksInFolder`), else the app's agent
// workspace (`<Lighthouse home>/apps/<app>/agent/`), wherever the instance was opened (Mail's jobs: the home folder).
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { parseManifest, type Manifest } from "@lighthouse/protocol";
import { Apps } from "../src/apps/apps.ts";
import type { Instance } from "../src/interfaces/apps.ts";
import { Clock } from "../src/shared/clock.ts";
import { Home } from "../src/shared/home_folder.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";
import { inst } from "./agent_tools_parts.ts";

function hostOf(home: string): { host: Apps; cwds: string[] } {
  const manifests = new Map<string, Manifest>(
    [
      // one per group: opened at the home folder from the Dock, or at an agent's project by its call
      { name: "inbox", label: "Inbox", capabilities: { message_agents: true } },
      // one per folder: it works there, its agents too
      { name: "desk", label: "Desk", instances: "per-folder", capabilities: { message_agents: true } },
    ].map((m) => [m.name, { ...parseManifest(m), folder: home } as Manifest]),
  );
  const host = new Apps({
    home: new Home(home),
    clock: new Clock(),
    installed: { found: () => ({ apps: manifests, broken: new Map() }), firstParty: () => false, origin: () => "path" },
    agents: {
      call: async () => [],
      feed: async () => ({ cancel() {}, [Symbol.asyncIterator]: async function* () {} }) as never,
    },
    log: { call: async () => ({ rows: [] }), feed: async () => ({}) as never },
    store: new Store(path.join(home, "lighthouse.db"), open),
    serve: async () => null,
    callsServed: () => [],
    origin: () => null,
    supervisor: null, // (no backend runs: startAgent starts none)
  });
  const cwds: string[] = [];
  host.messenger.start = async (_i: Instance, _t: string, _n: string, _h, _m, cwd: string) => {
    cwds.push(cwd);
    return `a${cwds.length}`;
  };
  return { host, cwds };
}

describe("apps.ts's startAgent: the folder an app's attached agent works in", () => {
  it("an app that works in no folder: its agent workspace, wherever its instance was opened; a folder named wins", async (t) => {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "gx-start-agent-"));
    t.after(() => fs.rmSync(home, { recursive: true, force: true }));
    const project = fs.mkdtempSync(path.join(os.tmpdir(), "gx-start-agent-project-"));
    t.after(() => fs.rmSync(project, { recursive: true, force: true }));
    const { host, cwds } = hostOf(home);
    const workspace = path.join(home, "apps", "inbox", "agent");

    await host.startAgent("inbox", inst("m1", "inbox", { folder: os.homedir() }), "sort these");
    await host.startAgent("inbox", inst("m2", "inbox", { folder: project }), "sort these");
    await host.startAgent("inbox", inst("m3", "inbox", { folder: null }), "sort these");
    await host.startAgent("inbox", inst("m1", "inbox", { folder: os.homedir() }), "here", { folder: project });
    assert.deepEqual(cwds, [workspace, workspace, workspace, project]);
    assert.ok(fs.statSync(workspace).isDirectory());
  });

  it("an app that works in its folder: the instance's folder, else its agent workspace", async (t) => {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "gx-start-agent-"));
    t.after(() => fs.rmSync(home, { recursive: true, force: true }));
    const project = fs.mkdtempSync(path.join(os.tmpdir(), "gx-start-agent-project-"));
    t.after(() => fs.rmSync(project, { recursive: true, force: true }));
    const { host, cwds } = hostOf(home);

    await host.startAgent("desk", inst("d1", "desk", { folder: project }), "read it");
    await host.startAgent("desk", inst("d2", "desk", { folder: null }), "read it");
    assert.deepEqual(cwds, [project, path.join(home, "apps", "desk", "agent")]);
  });
});
