// machines/ (step 23), the part machines.test.ts has no room for: an app on another machine -- its backend refused on a machine that can't be reached, saying so; an app placed on a machine (installer/on_machine.ts); an instance's machine in its JSON.
import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import type { Manifest } from "@lighthouse/protocol";
import { instanceDict, instanceOf } from "../src/apps/instance_keys.ts";
import { backendOf, Hosted, type Starts } from "../src/apps/hosted.ts";
import { placedThere } from "../src/apps/backends/on_machine.ts";
import { Supervisor, type SupervisorAt } from "../src/connections/services/supervisor.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";
import { placeOn, sdkFiles, sdkFolders, sdkProtocols, tarOf } from "../src/installer/on_machine.ts";
import { appFolderOn, LOCAL } from "../src/interfaces/machines.ts";

const ROOT = path.resolve(import.meta.dirname, "../../..");

let home = "";
let sup: TestSupervisor;
let at: SupervisorAt = { socket: "", token: "" };

before(async () => {
  sup = await startSupervisor("gx-machines-");
  home = sup.home;
  at = sup.at;
});
after(() => sup.stop());

describe("an app on another machine", () => {
  it("is refused while its machine can't be reached, saying so", async () => {
    const h = new Hosted({ name: "notes", label: "Notes", backend: { command: ["python"] } } as unknown as Manifest);
    const starts = {
      machines: {
        list: () => [],
        unreachable: (n: string) => `machine ${n} is unreachable since then: its link ended`,
        supervisor: () => null,
        onChange: () => undefined,
      },
    } as unknown as Starts;
    await assert.rejects(backendOf(h, starts, { machine: "vm" }), /Notes: machine vm is unreachable since then/);
  });

  it("is refused where it is not placed, saying it must be placed first; started once it is", async () => {
    const there = path.join(home, "there-placed");
    const client = new Supervisor(at);
    const h = new Hosted({ name: "notes", label: "Notes", backend: { command: ["python"] } } as unknown as Manifest);
    const starts = {
      machines: {
        list: () => [{ name: "vm", there }],
        unreachable: () => null,
        supervisor: () => client,
        onChange: () => undefined,
      },
    } as unknown as Starts;
    await assert.rejects(
      backendOf(h, starts, { machine: "vm" }),
      /Notes is not on machine vm yet: place it there first \(apps\.place/,
    );
    assert.equal(h.on.size, 0); // (nothing started there)
    assert.equal(await placedThere(client, there, "notes"), false);
    fs.mkdirSync(appFolderOn(there, "notes"), { recursive: true });
    fs.writeFileSync(path.join(appFolderOn(there, "notes"), "app.toml"), 'name = "notes"\n');
    assert.equal(await placedThere(client, there, "notes"), true);
    assert.ok(!(await client.list()).some((p) => p.name.startsWith("placed-"))); // (its looks collected)
    client.close();
  });

  /** (step 27.3) An app's Starts for machine vm, its folder there `there`, and the host's `place` given. */
  const placing = (there: string, client: Supervisor, place: Starts["place"]) =>
    ({
      serve: () => async () => null,
      calls: () => [],
      served: () => async () => null,
      appsFolder: path.join(home, "apps-here"),
      sdk: null,
      supervisor: null,
      machines: {
        list: () => [{ name: "vm", there }],
        unreachable: () => null,
        supervisor: () => client,
        onChange: () => undefined,
      },
      place,
    }) as unknown as Starts;
  const sleeper = () =>
    new Hosted({
      name: "notes",
      label: "Notes",
      backend: { command: ["/bin/sh", "-c", "sleep 30"] },
      capabilities: {},
    } as unknown as Manifest);
  const placedBy =
    (there: string, calls: string[], wait = 0) =>
    async (name: string, machine: string) => {
      calls.push(`${name}@${machine}`);
      await new Promise((r) => setTimeout(r, wait));
      fs.mkdirSync(appFolderOn(there, name), { recursive: true });
      fs.writeFileSync(path.join(appFolderOn(there, name), "app.toml"), `name = "${name}"\n`);
      return { app: name, machine };
    };
  const startedThere = async (h: Hosted) => {
    for (let i = 0; i < 200 && !h.on.has("vm"); i++) await new Promise((r) => setTimeout(r, 25));
    return h.on.has("vm");
  };

  it("(step 27.3) is placed there first where it is not, by the host's place, then started", async () => {
    const there = path.join(home, "there-placing");
    const client = new Supervisor(at);
    const calls: string[] = [];
    const h = sleeper();
    const going = backendOf(h, placing(there, client, placedBy(there, calls)), { machine: "vm" }).catch((e) => e);
    assert.ok(await startedThere(h)); // (past placing: its backend there started)
    assert.deepEqual(calls, ["notes@vm"]);
    assert.equal(await placedThere(client, there, "notes"), true);
    await h.on.get("vm")?.stop();
    await going;
    client.close();
  });

  it("(step 27.3) is refused where placing it fails, saying so and why, nothing started", async () => {
    const there = path.join(home, "there-unplaceable");
    const client = new Supervisor(at);
    const h = sleeper();
    const place = async () => {
      throw new Error("vm: the copy failed: No space left on device");
    };
    await assert.rejects(
      backendOf(h, placing(there, client, place), { machine: "vm" }),
      /Notes could not be placed on machine vm: vm: the copy failed: No space left on device/,
    );
    assert.equal(h.on.size, 0);
    assert.equal(h.placing.size, 0); // (the next open tries again: no placing kept)
    client.close();
  });

  it("(step 27.3) opened there twice at once, is placed once", async () => {
    const there = path.join(home, "there-twice");
    const client = new Supervisor(at);
    const calls: string[] = [];
    const h = sleeper();
    const starts = placing(there, client, placedBy(there, calls, 300));
    const both = [backendOf(h, starts, { machine: "vm" }), backendOf(h, starts, { machine: "vm" })].map((p) =>
      p.catch((e) => e),
    );
    assert.ok(await startedThere(h));
    assert.deepEqual(calls, ["notes@vm"]);
    await h.on.get("vm")?.stop();
    await Promise.all(both);
    client.close();
  });

  it("is placed there: its folder copied whole but its data, the SDK beside it", { timeout: 60_000 }, async () => {
    const app = path.join(home, "src-app");
    fs.mkdirSync(path.join(app, "pkg"), { recursive: true });
    fs.mkdirSync(path.join(app, ".venv"), { recursive: true });
    fs.mkdirSync(path.join(app, "data"), { recursive: true }); // (step 27.3: this machine's data, not copied)
    fs.writeFileSync(path.join(app, "data", "profile.db"), "this machine's\n");
    fs.mkdirSync(path.join(app, "pkg", "data"), { recursive: true }); // (a folder of its code named so: copied)
    fs.writeFileSync(path.join(app, "pkg", "data", "table.json"), "[]");
    fs.writeFileSync(path.join(app, "app.toml"), 'name = "probe"\n');
    fs.writeFileSync(path.join(app, "pkg", "x.py"), "print(1)\n");
    const sdk = path.join(home, "src-sdk", "lighthouse_app");
    fs.mkdirSync(sdk, { recursive: true });
    fs.writeFileSync(path.join(sdk, "__init__.py"), "");
    const protocols = path.join(home, "src-protocols"); // (the contract as data, lighthouse_interface's data/ there)
    fs.mkdirSync(path.join(protocols, "vectors"), { recursive: true });
    fs.writeFileSync(path.join(protocols, "definition.json"), "{}");
    fs.writeFileSync(path.join(protocols, "vectors", "wire.json"), "[]");
    const there = path.join(home, "there");
    const client = new Supervisor(at);
    const got = await placeOn({
      app: "probe",
      folder: app,
      sdk: [sdk],
      protocols,
      machine: "vm",
      there,
      sup: client,
      jobs: sup.jobs,
    });
    assert.equal(got.folder, appFolderOn(there, "probe"));
    assert.equal(fs.readFileSync(path.join(got.folder, "pkg", "x.py"), "utf8"), "print(1)\n");
    assert.ok(!fs.existsSync(path.join(got.folder, ".venv"))); // (its environment stays here)
    assert.ok(!fs.existsSync(path.join(got.folder, "data"))); // (its data too)
    assert.equal(fs.readFileSync(path.join(got.folder, "pkg", "data", "table.json"), "utf8"), "[]");
    assert.ok(fs.existsSync(path.join(got.folder, ".lighthouse", "sdk", "lighthouse_app", "__init__.py")));
    const data = path.join(got.folder, ".lighthouse", "sdk", "lighthouse_interface", "data");
    assert.equal(fs.readFileSync(path.join(data, "definition.json"), "utf8"), "{}");
    assert.equal(fs.readFileSync(path.join(data, "vectors", "wire.json"), "utf8"), "[]");
    fs.writeFileSync(path.join(app, "pkg", "x.py"), "print(2)\n");
    fs.writeFileSync(path.join(got.folder, "log"), "its backend said\n"); // (its backend's log there)
    fs.mkdirSync(path.join(got.folder, "data"), { recursive: true }); // (what it keeps there, as it runs)
    fs.writeFileSync(path.join(got.folder, "data", "profile.db"), "that machine's\n");
    await placeOn({ app: "probe", folder: app, sdk: [sdk], machine: "vm", there, sup: client, jobs: sup.jobs }); // (again)
    assert.equal(fs.readFileSync(path.join(got.folder, "pkg", "x.py"), "utf8"), "print(2)\n");
    assert.equal(fs.readFileSync(path.join(got.folder, "log"), "utf8"), "its backend said\n"); // (kept)
    assert.equal(fs.readFileSync(path.join(got.folder, "data", "profile.db"), "utf8"), "that machine's\n"); // (kept)
    client.close();
  });

  it(
    "is placed whole: the executor, as apps.place sends it, imports there with nothing else of Lighthouse's",
    {
      timeout: 60_000,
    },
    async () => {
      const app = path.join(home, "src-executor");
      fs.cpSync(path.join(ROOT, "apps", "executor"), app, { recursive: true });
      if (process.platform === "darwin")
        execFileSync("xattr", ["-w", "org.lighthouse.test", "1", path.join(app, "app.toml")]);
      const sdk = path.join(ROOT, "lighthouse", "sdk");
      const client = new Supervisor(at);
      const got = await placeOn({
        app: "executor",
        folder: app,
        sdk: sdkFolders(sdk),
        files: sdkFiles(sdk),
        protocols: sdkProtocols(sdk),
        machine: "vm",
        there: path.join(home, "there-executor"),
        sup: client,
        jobs: sup.jobs,
      });
      client.close();
      // no AppleDouble entry of a Mac's extended attributes in what is sent (a Mac's tar merges them back as it unpacks:
      // so the tar itself is read)
      assert.ok(!(await tarOf(sup.jobs, ["-C", app, "."])).includes("._app.toml"));
      // its backend's imports on a Python given the SDK there and its own folder alone (-S: no site-packages, so no
      // Lighthouse installed here is found)
      const ran = spawnSync(
        "python3",
        [
          "-S",
          "-c",
          "import sys; sys.path[:0] = sys.argv[1:3]; import executor.commands, executor.backend; print('ok')",
          path.join(got.folder, ".lighthouse", "sdk"),
          got.folder,
        ],
        { cwd: home, encoding: "utf8", env: { PATH: process.env.PATH ?? "" } },
      );
      assert.equal(ran.stdout.trim(), "ok", ran.stderr);
    },
  );

  it("says its machine in its JSON, the home's said by none", () => {
    const i = { id: "0123456789abcdef", app: "a", gatherer: "g", folder: null, title: "", data: {}, name: "" };
    assert.equal("machine" in instanceDict(i), false);
    assert.equal(instanceDict({ ...i, machine: "vm" }).machine, "vm");
    assert.equal(instanceOf({ ...i, machine: "vm" }).machine, "vm");
    assert.equal("machine" in instanceOf({ ...i, machine: LOCAL }), false);
  });
});
