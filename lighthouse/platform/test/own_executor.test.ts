// An agent's own executor (step 25) in relationships/ whole (relationships_home.ts's fixture): opened for it alone at
// its folder -- in no task since DESIGN.md step 44: its window's `agent` says whose it is -- each agent running its
// machine tools in its own; taken out of a task it was left in, as its group is read; kept as one agent's own in its
// record; closed with an agent discarded.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import type { Manifest } from "@lighthouse/protocol";
import { heldExecutor } from "../src/relationships/access/serving.ts";
import type { Instance } from "../src/interfaces/relationships.ts";
import type { MachineSeen } from "../src/interfaces/machines.ts";
import { manifest, platform, type Row } from "./relationships_home.ts";

describe("an agent's own executor (relationships/)", () => {
  it("opens an agent's own executor for it alone, in no task, and keeps it its own (step 25, step 44)", async () => {
    const rows: Row[] = [
      { session_id: "c1", gatherer: "g", cwd: "" },
      { session_id: "c2", gatherer: "g", cwd: "" },
      { session_id: "c3", gatherer: "g", cwd: "" },
    ];
    const executor = manifest("executor", { instances: "per-folder", executor: true } as Partial<Manifest>);
    const { places, home, apps, reader } = platform({
      rows,
      apps: [executor, manifest("pad", { instances: "per-folder" })],
    });
    const work = path.join(home, "work");
    fs.mkdirSync(work);
    for (const r of rows) r.cwd = work;
    const ins = places.instances;
    const tasked = () => places.tasksKept.of("g").tasked;
    const one = (await places.serving.openOwn(rows[0])) as Instance;
    assert.deepEqual([one.agent, one.folder], ["c1", work]);
    assert.deepEqual(tasked(), {}, "in no task");
    assert.deepEqual(ins.agentsOf(one.id), []);
    const two = (await places.serving.openOwn(rows[1])) as Instance;
    assert.notEqual(two.id, one.id, "the same folder: each agent its own");
    assert.equal((await places.serving.openOwn(rows[1]))?.id, two.id, "its own again");
    const free = await ins.open("executor", "g", work); // (the user's: no one agent's)
    assert.ok(![one.id, two.id].includes(free.id), "no one agent's: another");
    const known = places.tasksKept.of("g");
    assert.deepEqual(
      rows.map((r) => heldExecutor(ins, r, known)?.id ?? null),
      [one.id, two.id, free.id], // (c3, started before: none of its own -- its Local one, at its folder)
    );
    // kept as one agent's own: its record says so
    const kept = apps.recorded.find(([id, kind]) => id === two.id && kind === "app_opened");
    assert.equal((kept?.[2].instance as Row).agent, "c2");
    // A discard waits for an executor the Launcher is still opening, then closes it.
    reader.choose("g", "c2", true);
    let opened: () => void = () => {};
    const opening = new Promise<void>((resolve) => {
      opened = resolve;
    });
    const asked: string[] = [];
    places.application.executorOpening = (agent) => {
      asked.push(agent);
      return opening;
    };
    const discarded = places.application.agentDiscarded("g", "c2");
    try {
      assert.deepEqual(asked, ["c2"]);
      assert.ok(ins.get(two.id));
      assert.deepEqual(Object.keys(reader.saved()), ["g"]);
    } finally {
      opened();
      await discarded;
    }
    assert.equal(ins.get(two.id), null);
    assert.deepEqual(reader.saved(), {});
  });

  it("moves an agent's own executor to another machine and folder, the one before closed (step 25.3)", async () => {
    const rows: Row[] = [
      { session_id: "c1", gatherer: "g", cwd: "" },
      { session_id: "c2", gatherer: "g", cwd: "" },
    ];
    const executor = manifest("executor", { instances: "per-folder", executor: true } as Partial<Manifest>);
    const { places, home } = platform({ rows, apps: [executor, manifest("pad", { instances: "per-folder" })] });
    const work = path.join(home, "work");
    fs.mkdirSync(work);
    for (const r of rows) r.cwd = work;
    const ins = places.instances;
    const tasked = () => places.tasksKept.of("g").tasked;
    const one = (await places.serving.openOwn(rows[0])) as Instance;
    const two = (await places.serving.openOwn(rows[1])) as Instance;
    // to another machine: its window there for c1 alone, in no task; the one before closed
    const far = await places.moveOwn(rows[0], { machine: "vm", folder: "~/work" });
    assert.deepEqual([far.machine, far.folder, far.agent], ["vm", "~/work", "c1"]);
    assert.equal(ins.get(one.id), null);
    assert.deepEqual(tasked(), {});
    assert.equal(heldExecutor(ins, rows[0], places.tasksKept.of("g"))?.id, far.id, "its machine tools there now");
    assert.equal(heldExecutor(ins, rows[1], places.tasksKept.of("g"))?.id, two.id, "another agent's: its own");
    // the same place again: the same window, nothing closed
    assert.equal((await places.moveOwn(rows[0], { machine: "vm", folder: "~/work" })).id, far.id);
    assert.ok(ins.get(far.id));
    // back to this machine, at another folder
    const back = await places.moveOwn(rows[0], { machine: null, folder: path.join(home, "other") });
    assert.deepEqual([back.machine ?? "local", back.folder, back.agent], ["local", path.join(home, "other"), "c1"]);
    assert.equal(ins.get(far.id), null);
    // a machine listed no more: each agent's own executor there closed -- its machine tools on this machine again
    const there = await places.moveOwn(rows[1], { machine: "vm", folder: "/srv/work" });
    const user = await ins.open("pad", "g", "/srv/pad", {}, "user", "vm"); // (no agent's own: left as it is)
    let listed = ["local", "vm"];
    const told: ((name: string) => void)[] = [];
    const said: string[] = [];
    places.followMachines(
      { onChange: (fn) => void told.push(fn), list: () => listed.map((name) => ({ name }) as MachineSeen) },
      (line) => void said.push(line),
    );
    told[0]("vm"); // (unreachable, say: still listed)
    await new Promise((ok) => setTimeout(ok, 20));
    assert.ok(ins.get(there.id));
    listed = ["local"];
    told[0]("vm"); // removed
    for (let i = 0; i < 50 && ins.get(there.id); i++) await new Promise((ok) => setTimeout(ok, 10));
    assert.equal(ins.get(there.id), null);
    assert.deepEqual(await places.closeOwnOn("vm"), [], "none left there");
    assert.deepEqual(said, []);
    assert.equal(tasked()[`app:${there.id}`], undefined);
    assert.ok(ins.get(user.id));
    assert.ok(ins.get(back.id), "another machine's: kept");
    assert.equal(heldExecutor(ins, rows[1], places.tasksKept.of("g")), null, "c2: none of its own, its Local one next");
  });

  it("takes an agent's own executor out of a task it was left in, as its group is read (step 44)", async () => {
    const rows: Row[] = [
      { session_id: "c1", gatherer: "g", cwd: "" },
      { session_id: "boss", gatherer: "g", cwd: "", role: "coordinator" },
    ];
    const executor = manifest("executor", { instances: "per-folder", executor: true } as Partial<Manifest>);
    const { places, home, store } = platform({ rows, apps: [executor] });
    const work = path.join(home, "work");
    fs.mkdirSync(work);
    for (const r of rows) r.cwd = work;
    const [one, four] = [
      (await places.serving.openOwn(rows[0])) as Instance,
      (await places.serving.openOwn(rows[1])) as Instance,
    ];
    const kept = places.tasksKept; // (as step 25 kept them: an agent and its executor a task of the two)
    kept.add("g", "c1", [`app:${one.id}`]);
    kept.add("g", "boss", [`app:${four.id}`]);
    store.transaction("relationships", ["tasks_own_only"], (db) => db.exec("DELETE FROM tasks_own_only")); // (of before)
    await places.links.onLoad("g");
    assert.deepEqual(kept.of("g").tasked, {}, "each in no task");
    const known = kept.of("g");
    assert.deepEqual(
      rows.map((r) => heldExecutor(places.instances, r, known)?.id ?? null),
      [one.id, four.id],
      "each still its agent's",
    );
    // kept as left: each agent, for a screen tab of its task -- not its executor (no tab shows one)
    assert.deepEqual(kept.left(), { "1": ["c1"], "2": ["boss"] });
  });
});
