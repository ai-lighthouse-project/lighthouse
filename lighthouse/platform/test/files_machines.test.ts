// (1.23) Files shows which machine its instance shows and moves it to another: the machines it can show
// (shared/files_machines.ts), the move itself (apps/instance_moves.ts through instances.ts's toMachine) -- opened
// there before anything changes, so a refusal leaves the instance as it was; moves and closes of one instance in turn,
// and a move that finds its instance closed or moved meanwhile letting go of what it opened -- a move read back from
// the group's records and, for an instance of the home's own, from lighthouse.db after a restart; the gate's answers
// (Files alone, its own instance alone, a stale view refused), and a view of another placement refused
// (remote_files.ts).
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import type { Calls, CallContext } from "../src/interfaces/dispatch.ts";
import type { Instance } from "../src/interfaces/relationships.ts";
import type { MachineSeen, MachinesOffered } from "../src/interfaces/machines.ts";
import { filesMachines } from "../src/shared/files_machines.ts";
import { RemoteFilesRouting } from "../src/apps/remote_files.ts";
import { manifest, platform, type Row } from "./relationships_home.ts";

const seen = (name: string, more: Partial<MachineSeen> = {}): MachineSeen => ({
  name,
  label: name === "local" ? "This Mac" : name.toUpperCase(),
  reach: [],
  home: "/h",
  state: "reachable",
  since: null,
  why: null,
  there: "/h",
  ...more,
});

function offered(list: MachineSeen[], down: Record<string, string> = {}): MachinesOffered {
  return {
    list: () => list,
    unreachable: (name) => down[name] ?? null,
    supervisor: () => null,
    onChange: () => undefined,
  };
}

const FILES = manifest("files", {
  instances: "many",
  access: "group",
  panel: { entry: "panel/index.html" },
  capabilities: { docs: true },
} as never);

/** A promise and its resolve and reject, to hold a step of a move until the test lets it go. */
function held<T>() {
  let resolve!: (v: T) => void, reject!: (e: unknown) => void;
  const promise = new Promise<T>((a, b) => ((resolve = a), (reject = b)));
  return { promise, resolve, reject };
}
const tick = () => new Promise((r) => setTimeout(r, 5));

/** relationships/ over a fake apps/ with Files, its machines `vm` (backend-only) and `box` (a full client), each
 * folder's resolution, each backend's open and close and each instance's close kept -- `fail` refusing the one named,
 * `hold` holding a step until the test lets it go. */
function bed(
  o: { fail?: { folder?: string; open?: string }; hold?: Map<string, Promise<unknown>>; home?: string } = {},
) {
  const p = platform({ apps: [FILES, manifest("pad", { instances: "per-folder" })], home: o.home });
  const machines = offered([seen("local"), seen("vm"), seen("box", { client: true })]);
  const asked: Row[] = [];
  const host = p.apps.host;
  host.dataThere = {
    folder: async (machine, folder) => {
      asked.push({ folder: [machine, folder] });
      await o.hold?.get(`folder ${machine}`);
      if (o.fail?.folder === machine) throw new Error(`no folder ${folder} on ${machine}`);
      return { folder: `/home/on-${machine}`, made: false };
    },
  };
  const opened = host.opened;
  host.opened = async (i: Instance, args) => {
    asked.push({ open: [i.machine ?? "local", i.folder] });
    await o.hold?.get(`open ${i.machine ?? "local"}`);
    if (o.fail?.open === (i.machine ?? "local")) throw new Error(`Files can't open on ${i.machine}`);
    return opened(i, args);
  };
  host.movedFrom = async (i: Instance) => void asked.push({ closed: [i.machine ?? "local", i.folder] });
  host.closed = async (i: Instance) => void asked.push({ closedInstance: [i.machine ?? "local", i.folder] });
  host.filesMachines = (current: string, view: string) => filesMachines(machines, current, view);
  const ins = p.places.instances;
  (ins as unknown as { firstPartyOf: () => boolean }).firstPartyOf = () => true; // (an instance of the home's own)
  return { ...p, asked, ins };
}
const work = () => fs.mkdtempSync(path.join(os.tmpdir(), "gx-move-"));
const moves = (recorded: [string, string, Row, string | null][]) =>
  recorded
    .filter(([, k]) => k === "app_machine" || k === "app_closed")
    .map(([, k, p]) => [k, p.was ?? null, p.machine ?? null, p.moves ?? null]);

describe("the machines Files can show", () => {
  it("lists this Lighthouse's own first, then each machine connected, with its state, and the one shown even where gone", () => {
    const machines = offered([seen("local"), seen("vm"), seen("idle", { used: false }), seen("far")], {
      far: "far is unreachable since 10:00",
    });
    assert.deepEqual(
      filesMachines(machines, "vm", "vm@2").map((x) => [x.name, x.label, x.state, x.current, x.view]),
      [
        ["local", "This Mac", "reachable", false, undefined],
        ["vm", "VM", "reachable", true, "vm@2"],
        ["idle", "IDLE", "reachable", false, undefined], // (not used as a client of this home: its files read all the same)
        ["far", "FAR", "unreachable", false, undefined],
      ],
    );
    assert.equal(filesMachines(machines, "local")[0].current, true);
    assert.deepEqual(filesMachines(machines, "old").at(-1), {
      name: "old",
      label: "old",
      state: "unreachable",
      why: "old is not one of this Lighthouse's machines now",
      current: true,
    });
    assert.equal(filesMachines(machines, "idle").find((x) => x.name === "idle")?.current, true, "unused, and shown");
    assert.deepEqual(
      filesMachines(null, "local").map((x) => x.name),
      ["local"],
    );
  });
});

describe("a Files instance moved to another machine", () => {
  it("opens it there at that machine's home first, then records it, tells it closed where it was, and reads it back", async () => {
    const { ins, apps, asked } = bed();
    const here = work();
    const a = await ins.open("files", "g", here);
    asked.length = 0;
    const moved = await ins.toMachine("g", a.id, "vm");
    assert.deepEqual([moved.machine, moved.folder, moved.title], ["vm", "/home/on-vm", "on-vm"]);
    assert.deepEqual(asked, [
      { folder: ["vm", "~"] },
      { open: ["vm", "/home/on-vm"] },
      { closed: ["local", fs.realpathSync(here)] },
    ]);
    assert.equal(ins.get(a.id)?.machine, "vm");
    assert.equal(ins.moves.get(a.id), 1);
    const [, kind, payload] = apps.recorded.at(-1) ?? [];
    assert.equal(kind, "app_machine");
    assert.deepEqual(
      { ...payload },
      { machine: "vm", was: "local", by: "user", folder: "/home/on-vm", title: "on-vm", data: { n: 1 }, moves: 1 },
    );
    const back = await ins.toMachine("g", a.id, "local");
    assert.equal(back.machine, undefined);
    assert.equal(back.folder, fs.realpathSync(os.homedir()));
    assert.equal(ins.moves.get(a.id), 2);
    assert.equal(await ins.toMachine("g", a.id, "local"), back, "the same machine again: nothing done");
    assert.equal(ins.moves.get(a.id), 2);
  });

  it("refuses a move whose folder or open fails there, the instance as it was and nothing recorded or closed", async () => {
    for (const fail of [{ folder: "vm" }, { open: "vm" }]) {
      const { ins, apps, asked } = bed({ fail });
      const a = await ins.open("files", "g", work());
      const records = apps.recorded.length;
      asked.length = 0;
      await assert.rejects(ins.toMachine("g", a.id, "vm"), /no folder ~ on vm|can't open on vm/);
      assert.deepEqual(ins.get(a.id), a, "as it was");
      assert.equal(ins.moves.get(a.id) ?? 0, 0);
      assert.equal(apps.recorded.length, records, "nothing recorded");
      assert.equal(
        asked.some((x) => "closed" in x),
        false,
        "its backend here never told it closed",
      );
    }
    const { ins } = bed();
    const a = await ins.open("files", "g", work());
    await ins.toMachine("g", a.id, "vm");
    const there = ins.get(a.id);
    await assert.rejects(
      ins.toMachine("g", a.id, "local", "user", "/no/such/folder/here"),
      /no folder .* on this machine/,
    );
    assert.deepEqual(ins.get(a.id), there, "still on vm, as it was");
  });

  it("runs overlapping moves and a close in turn, each from where the one before left it", async () => {
    const hold = new Map<string, Promise<unknown>>();
    const first = held<void>();
    hold.set("open vm", first.promise);
    const { ins, apps, asked } = bed({ hold });
    const a = await ins.open("files", "g", work());
    asked.length = 0;
    const toVm = ins.toMachine("g", a.id, "vm");
    const toBox = ins.toMachine("g", a.id, "box");
    const closed = ins.closeInstance("g", a.id);
    await tick();
    assert.deepEqual(
      asked,
      [{ folder: ["vm", "~"] }, { open: ["vm", "/home/on-vm"] }],
      "the second move and the close wait",
    );
    first.resolve();
    assert.equal((await toVm).machine, "vm");
    assert.equal((await toBox).machine, "box");
    await closed;
    assert.deepEqual(asked.slice(2), [
      { closed: ["local", fs.realpathSync(a.folder as string)] },
      { folder: ["box", "~"] },
      { open: ["box", "/home/on-box"] },
      { closed: ["vm", "/home/on-vm"] },
      { closedInstance: ["box", "/home/on-box"] },
    ]);
    assert.equal(ins.get(a.id), null, "closed, and not put back by a move");
    assert.deepEqual(moves(apps.recorded), [
      ["app_machine", "local", "vm", 1],
      ["app_machine", "vm", "box", 2],
      ["app_closed", null, null, null],
    ]);
  });

  it("closes after a move whose target is still opening, never putting the closed instance back", async () => {
    const hold = new Map<string, Promise<unknown>>();
    const opening = held<void>();
    hold.set("open vm", opening.promise);
    const { ins, apps, asked } = bed({ hold });
    const a = await ins.open("files", "g", work());
    asked.length = 0;
    const move = ins.toMachine("g", a.id, "vm");
    const close = ins.closeInstance("g", a.id);
    await tick();
    assert.equal(ins.get(a.id)?.machine, undefined, "nothing changed while it opens");
    opening.resolve();
    await move;
    await close;
    assert.equal(ins.get(a.id), null);
    assert.deepEqual(asked.at(-1), { closedInstance: ["vm", "/home/on-vm"] }, "the backend it moved to closed");
    assert.deepEqual(moves(apps.recorded), [
      ["app_machine", "local", "vm", 1],
      ["app_closed", null, null, null],
    ]);
  });

  it("lets go of the target it opened when the instance closed or moved meanwhile by another way, committing nothing", async () => {
    for (const meanwhile of ["closed", "moved"] as const) {
      const hold = new Map<string, Promise<unknown>>();
      const opening = held<void>();
      hold.set("open vm", opening.promise);
      const { ins, apps, asked } = bed({ hold });
      const a = await ins.open("files", "g", work());
      const records = apps.recorded.length;
      asked.length = 0;
      const move = ins.toMachine("g", a.id, "vm");
      await tick();
      // (a record another Lighthouse instance wrote, applied as instances_there.ts applies one)
      const kept = ins as unknown as { closedIds: Set<string>; byId: Map<string, Instance> };
      if (meanwhile === "closed") {
        kept.closedIds.add(a.id);
        kept.byId.delete(a.id);
      } else kept.byId.set(a.id, { ...a, machine: "box" });
      opening.resolve();
      await assert.rejects(move, /closed or moved while it was being moved to vm: nothing changed/);
      assert.deepEqual(asked.at(-1), { closed: ["vm", "/home/on-vm"] }, `${meanwhile}: what it opened there let go of`);
      assert.equal(asked.filter((x) => "closed" in x).length, 1, "the instance's own backend left alone");
      assert.equal(apps.recorded.length, records, "nothing recorded");
      assert.equal(ins.moves.get(a.id) ?? 0, 0);
      assert.deepEqual(ins.get(a.id), meanwhile === "closed" ? null : { ...a, machine: "box" });
    }
  });

  it("reads a move back from the group's records: its machine, folder, title, data and moves", async () => {
    const id = "e".repeat(16);
    const at = (type: string, payload: Row) => ({ type, payload, properties: { app: "files", instance: id } });
    const opened = { id, app: "files", gatherer: "g", folder: "/Users/me", title: "me", data: {}, name: "" };
    const p = platform({
      apps: [FILES],
      events: {
        g: [
          at("app_opened", { instance: opened }),
          at("app_machine", {
            machine: "vm",
            was: "local",
            folder: "/home/me",
            title: "me@vm",
            data: { k: 1 },
            moves: 1,
          }),
          at("app_machine", { machine: "local", was: "vm", folder: "/Users/me", title: "me", data: {} }),
        ],
      },
    });
    const [got] = await p.places.instances.instancesOf("g");
    assert.deepEqual([got.machine, got.folder, got.title], [undefined, "/Users/me", "me"]);
    assert.equal(p.places.instances.moves.get(id), 2, "back where it began, moved twice");
  });

  it("keeps a move of the home's own Files in lighthouse.db: a fresh store reads it back, its moves too", async () => {
    const first = bed();
    const a = await first.ins.open("files", "", work());
    await first.ins.toMachine("", a.id, "vm");
    const again = bed({ home: first.home }); // (a platform started again on the same home: its store read afresh)
    await again.ins.load("");
    const got = again.ins.get(a.id);
    assert.deepEqual([got?.machine, got?.folder, got?.title], ["vm", "/home/on-vm", "on-vm"]);
    assert.equal(again.ins.moves.get(a.id), 1);
    const routing = files(again.ins.moves);
    assert.match(
      routing.stale("files", got, "POST", {}) ?? "",
      /opened before it moved/,
      "a write naming no view, refused",
    );
    assert.equal(routing.stale("files", got, "POST", { files_view: "vm@1" }), null);
    await again.ins.closeInstance("", a.id);
    const third = bed({ home: first.home });
    await third.ins.load("");
    assert.equal(third.ins.get(a.id), null, "closed: forgotten");
  });
});

describe("the gate's instances.machines and instances.move", () => {
  function gate() {
    const b = bed();
    let answers: Record<string, (c: CallContext, a?: unknown) => unknown> = {};
    const calls = { answer: (_part: string, given: typeof answers) => void (answers = { ...answers, ...given }) };
    b.places.instanceAnswers.register(calls as unknown as Calls, { add: () => undefined } as never);
    const ctx = (app: string, i: Instance) =>
      ({
        who: { name: app },
        instance: { id: i.id, gatherer: i.gatherer, app: i.app },
        seat: "",
        panel: null,
      }) as never;
    return { ...b, answers, ctx };
  }
  const ask = (f: () => unknown) => Promise.resolve().then(f);

  it("answers Files's own instance alone, moves only to a machine offered and reachable, from the view it shows", async () => {
    const { ins, answers, ctx } = gate();
    const f = await ins.open("files", "g", work());
    const pad = await ins.open("pad", "g", work());
    const listed = answers["instances.machines"](ctx("files", f)) as { name: string; view?: string }[];
    assert.deepEqual(
      listed.map((x) => [x.name, x.view]),
      [
        ["local", "local@0"],
        ["vm", undefined],
        ["box", undefined],
      ],
    );
    assert.throws(() => answers["instances.machines"](ctx("pad", pad)), /only Files shows its instance/);
    await assert.rejects(
      ask(() => answers["instances.move"](ctx("pad", pad), { machine: "vm" })),
      /only Files/,
    );
    await assert.rejects(
      ask(() => answers["instances.move"](ctx("files", f), { machine: "nowhere" })),
      /not a machine Files/,
    );
    await assert.rejects(
      ask(() => answers["instances.move"](ctx("files", f), {})),
      /name the machine/,
    );
    await assert.rejects(
      ask(() => answers["instances.move"](ctx("files", f), { machine: "vm", view: "vm@3" })),
      /moved since this view opened: it shows local now/,
    );
    const moved = (await answers["instances.move"](ctx("files", f), { machine: "vm", view: "local@0" })) as Row;
    assert.deepEqual([moved.id, moved.machine, moved.folder], [f.id, "vm", "/home/on-vm"]);
    await ins.toMachine("g", f.id, "local");
    await assert.rejects(
      ask(() => answers["instances.move"](ctx("files", f), { machine: "box", view: "local@0" })),
      /moved since this view opened/,
      "a view of local from before local -> vm -> local",
    );
  });
});

/** remote_files.ts's routing over instances moved `moves` times each. */
function files(moved: ReadonlyMap<string, number>) {
  const host = {
    o: {},
    hostedApps: new Map(),
    backend: async () => ({ request: async () => ({ status: 200, headers: {}, body: Buffer.from("ok") }) }),
    live: {},
    lighthouses: null,
    places: { moves: (id: string) => moved.get(id) ?? 0 },
  };
  return new RemoteFilesRouting(host as never);
}

describe("a Files view of another placement", () => {
  const on = (machine?: string) =>
    ({
      id: "i",
      app: "files",
      gatherer: "g",
      folder: "/x",
      title: "",
      data: {},
      name: "",
      ...(machine ? { machine } : {}),
    }) as Instance;

  it("is refused by the placement its panel says, else its connection's, and a write naming neither once it moved", async () => {
    const r = files(new Map([["i", 2]]));
    assert.match(
      r.stale("files", on("vm"), "POST", { files_view: "local@1" }) ?? "",
      /it shows vm, not local\. Nothing was read or written/,
    );
    assert.match(r.stale("files", on("vm"), "GET", { files_view: "local@1" }) ?? "", /Nothing was read or written/);
    assert.equal(r.stale("files", on("vm"), "POST", { files_view: "vm@2" }), null);
    assert.match(
      r.stale("files", on(), "POST", { files_view: "local@0" }) ?? "",
      /it shows local again, at another folder/,
      "a view of local from before local -> vm -> local",
    );
    assert.equal(r.stale("files", on(), "POST", { files_view: "local@2" }), null);
    assert.match(
      r.stale("files", on("vm"), "POST", { _shown: "local@1" }) ?? "",
      /not local/,
      "an older panel: its connection's",
    );
    assert.equal(r.stale("files", on("vm"), "POST", { _shown: "vm@2" }), null);
    assert.equal(
      r.stale("files", on("vm"), "POST", { files_view: "vm@2", _shown: "local@1" }),
      null,
      "the panel's own word first (its connection opened again since)",
    );
    assert.match(r.stale("files", on("vm"), "POST", {}) ?? "", /opened before it moved/);
    assert.equal(r.stale("files", on("vm"), "GET", {}), null, "a read naming none: as before 1.23");
    assert.equal(files(new Map()).stale("files", on("vm"), "POST", {}), null, "never moved: as before 1.23");
    assert.equal(r.stale("notes", on("vm"), "POST", { files_view: "local@0" }), null);
    await assert.rejects(r.request("files", on("vm"), "POST", "edit/put", { files_view: "local@1" }, Buffer.alloc(0)), {
      status: 412,
    });
    const ok = await files(new Map()).request(
      "files",
      on(),
      "GET",
      "edit/home",
      { files_view: "local@0" },
      Buffer.alloc(0),
    );
    assert.equal(ok.body.toString(), "ok");
  });
});
