// Memo's own tests: its backend's setup(lighthouse) given @lighthouse/app's fake Lighthouse's object, as its program gives it
// connect()'s -- as Notepad's (tests/apps/notepad/tests/test_notepad.py) test its Python one.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { FakeLighthouse } from "@lighthouse/app/testing";
import type { Instance } from "@lighthouse/app";
import { setup } from "./backend.ts";

const FOLDER = path.resolve(import.meta.dirname, ".."); // its app.toml: what it may call
const until = async (test: () => boolean, ms = 5000) => {
  for (const end = Date.now() + ms; !test(); await new Promise((r) => setTimeout(r, 20)))
    if (Date.now() > end) throw new Error("not within the time");
};

describe("Memo", () => {
  let fake: FakeLighthouse, inst: Instance;
  before(async () => {
    fake = await FakeLighthouse.start(setup, { folder: FOLDER });
    inst = await fake.open({ folder: FOLDER });
  });
  after(() => fake.close());

  it("keeps a note its tool adds, and tells its panels", async () => {
    assert.equal(inst.title, "memo");
    assert.equal(await fake.text(inst, "add", { text: "milk" }, "c1"), "kept: milk");
    assert.deepEqual(fake.events("memo.added"), [{ text: "milk" }]);
    assert.deepEqual(fake.told.at(-1), [inst.id, { said: "kept: milk" }]);
    assert.equal((await fake.tool(inst, "add", { text: " " })).isError, true);
  });

  it("tells an agent attached what it holds", async () => {
    await fake.attach(inst, "c1");
    const told = fake.rows.filter((r) => r.type === "context_stream");
    assert.deepEqual(
      told.map((r) => [r.properties.channel, (r.payload as { text: string }).text]),
      [["c1", "The memo holds: milk"]],
    );
    assert.deepEqual(fake.told.at(-1), [inst.id, { agents: ["c1"] }]);
  });

  it("answers its panel's routes", async () => {
    const panel = await fake.panelOpen(inst);
    assert.deepEqual(await fake.json(inst, "GET", "count"), [200, { notes: 1, panels: 1 }]);
    await fake.panelClose(inst, panel);
    assert.deepEqual(await fake.json(inst, "POST", "remind", { after: 0, text: "water" }), [200, { in: 0 }]);
    await until(() => fake.notices.length > 0);
    assert.deepEqual(fake.notices[0].where, { note: "water" });
    const [status, got] = await fake.json(inst, "POST", "remind", { after: "soon" });
    assert.deepEqual([status, (got as { error: string }).error], [400, "invalid"]);
    const frames = [];
    for await (const f of (await fake.request(inst, "GET", "frames", { query: { n: "2" } })).items!) frames.push(f);
    assert.deepEqual(frames, [
      [{ n: 0 }, new Uint8Array([0])],
      [{ n: 1 }, new Uint8Array([0, 1])],
      [{ done: true }, null],
    ]);
    const file = (await fake.request(inst, "GET", "export", { query: { dl: "1" } })).file!;
    assert.equal(fs.readFileSync(file.path, "utf8"), "- milk\n");
  });

  it("waits a reminder as the user set it", async () => {
    assert.deepEqual(await fake.lighthouse.settings.get(), { remind_after: "5" });
    assert.deepEqual(await fake.json(inst, "POST", "remind", { text: "x" }), [200, { in: 5 }]);
    await fake.setSettings({ remind_after: "30" });
    assert.deepEqual(await fake.json(inst, "POST", "remind", { text: "x" }), [200, { in: 30 }]);
  });
});
