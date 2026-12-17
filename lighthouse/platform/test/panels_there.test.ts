// (32.4a, DESIGN.md "Step 32") An app with a panel runs only where Lighthouse's platform runs: this server, or a full client
// whose window onto it runs -- never a backend-only client, which runs panel-less apps (the executor) and agents'
// commands (shared/panels_there.ts's `panelRefusal`, asked by hosted.ts's backendOn and the installer's place).
// A real supervisor stands in for the machine's, as machines.test.ts's "an app on another machine" does.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import type { Manifest } from "@lighthouse/protocol";
import { backendOf, Hosted, type Starts } from "../src/apps/hosted.ts";
import { panelRefusal } from "../src/shared/panels_there.ts";
import { Supervisor, type SupervisorAt } from "../src/connections/services/supervisor.ts";
import { appFolderOn, LOCAL } from "../src/interfaces/machines.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";

let home = "";
let sup: TestSupervisor;
let at: SupervisorAt = { socket: "", token: "" };
before(async () => {
  sup = await startSupervisor("gx-panels-");
  home = sup.home;
  at = sup.at;
});
after(() => sup.stop());

describe("an app with a panel, on another machine", () => {
  /** Starts for machine `name` (`full`: a full client of this home), its folder there `there`, the host's `place`. */
  const placingOn = (name: string, there: string, client: Supervisor, place: Starts["place"], full: boolean) =>
    ({
      serve: () => async () => null,
      calls: () => [],
      served: () => async () => null,
      appsFolder: path.join(home, "apps-here"),
      sdk: null,
      supervisor: null,
      machines: {
        list: () => [{ name, there, ...(full ? { client: true } : {}) }],
        unreachable: () => null,
        supervisor: () => client,
        onChange: () => undefined,
      },
      place,
    }) as unknown as Starts;
  const placedBy = (there: string, calls: string[]) => async (name: string, machine: string) => {
    calls.push(`${name}@${machine}`);
    fs.mkdirSync(appFolderOn(there, name), { recursive: true });
    fs.writeFileSync(path.join(appFolderOn(there, name), "app.toml"), `name = "${name}"\n`);
    return { app: name, machine };
  };
  const startedOn = async (h: Hosted, machine: string) => {
    for (let i = 0; i < 200 && !h.on.has(machine); i++) await new Promise((r) => setTimeout(r, 25));
    return h.on.has(machine);
  };

  const withPanel = () =>
    new Hosted({
      name: "notes",
      label: "Notes",
      panel: { entry: "index.html" },
      backend: { command: ["/bin/sh", "-c", "sleep 30"] },
      capabilities: {},
    } as unknown as Manifest);

  it("with a panel, is refused on a backend-only client, saying why and what instead; nothing placed", async () => {
    const there = path.join(home, "there-backend-only");
    const client = new Supervisor(at);
    const calls: string[] = [];
    const h = withPanel();
    await assert.rejects(
      backendOf(h, placingOn("vm", there, client, placedBy(there, calls), false), { machine: "vm" }),
      (err: Error & { status?: number }) => {
        assert.match(err.message, /^Notes has a panel, and vm is a backend-only client: it runs panel-less apps and/);
        assert.match(err.message, /Instead, open Notes on this server, or on a full client with a window/);
        assert.equal(err.status, 403);
        return true;
      },
    );
    assert.deepEqual(calls, []); // (never copied there)
    assert.equal(h.on.size, 0);
    client.close();
  });

  it("with a panel, is refused on a client with no window, saying to connect it with one", async () => {
    const node = path.join(home, "client-nowin", "windows", "srv", "node");
    fs.mkdirSync(node, { recursive: true });
    const client = new Supervisor(at);
    const calls: string[] = [];
    const h = withPanel();
    await assert.rejects(
      backendOf(h, placingOn("mac", node, client, placedBy(node, calls), true), { machine: "mac" }),
      /Notes has a panel, and mac is a client with no window onto this server .*connect mac with a window/,
    );
    assert.deepEqual(calls, []);
    assert.ok(!(await client.list()).some((p) => p.name.startsWith("window-"))); // (its look collected)
    client.close();
  });

  it("with a panel, is placed and started on a client whose window runs", async () => {
    const node = path.join(home, "client-win", "windows", "srv", "node");
    fs.mkdirSync(path.join(path.dirname(node), "run"), { recursive: true });
    fs.writeFileSync(path.join(path.dirname(node), "run", "address.json"), '{"url": "http://127.0.0.1:1", "pid": 1}');
    const client = new Supervisor(at);
    const calls: string[] = [];
    const h = withPanel();
    const going = backendOf(h, placingOn("mac", node, client, placedBy(node, calls), true), { machine: "mac" }).catch(
      (e) => e,
    );
    assert.ok(await startedOn(h, "mac"));
    assert.deepEqual(calls, ["notes@mac"]);
    await h.on.get("mac")?.stop();
    await going;
    client.close();
  });

  it("the executor, with no panel, is still placed and started on a backend-only client", async () => {
    const there = path.join(home, "there-executor");
    const client = new Supervisor(at);
    const calls: string[] = [];
    const h = new Hosted({
      name: "executor",
      label: "Executor",
      backend: { command: ["/bin/sh", "-c", "sleep 30"] },
      capabilities: {},
    } as unknown as Manifest);
    const going = backendOf(h, placingOn("vm", there, client, placedBy(there, calls), false), { machine: "vm" }).catch(
      (e) => e,
    );
    assert.ok(await startedOn(h, "vm"));
    assert.deepEqual(calls, ["executor@vm"]);
    await h.on.get("vm")?.stop();
    await going;
    client.close();
  });

  it("the rule the installer's place asks too: none for the home, for no panel, or a full client's window", async () => {
    const client = new Supervisor(at);
    const there = path.join(home, "there-rule");
    const app = { label: "Notes", panel: { entry: "index.html" } };
    assert.equal(await panelRefusal(app, LOCAL, { there, sup: client }), null);
    assert.equal(await panelRefusal({ label: "Executor" }, "vm", { there, sup: client }), null);
    assert.match(String(await panelRefusal(app, "vm", { there, sup: client })), /vm is a backend-only client/);
    assert.match(String(await panelRefusal(app, "vm", { client: true, there, sup: client })), /no window/);
    client.close();
  });
});
