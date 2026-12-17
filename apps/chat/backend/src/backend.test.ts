// Chat's backend's own tests: its setup(lighthouse) given @lighthouse/app's fake Lighthouse's object, as its program gives it
// connect()'s -- its panel's routes for History's records (tests/test_platform_history.py's RecordRoutesTest, the
// server's routes these replace) and the reader's own views (the page's /api/views, /views/<name>).
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";
import { FakeLighthouse } from "@lighthouse/app/testing";
import { setup } from "./backend.ts";

const FOLDER = path.resolve(import.meta.dirname, "..", ".."); // apps/chat: its app.toml
const OWNER = 4242;
const REC = { id: "0123456789ab", gatherer: "g", kind: "summary", status: "done", output: "## Done", created: 1 };

/** A file written, its folders made. */
const write = (file: string, text: string) => {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
};

describe("Chat's backend", () => {
  let tmp: string, home: string, data: string;
  const started: FakeLighthouse[] = [];
  /** Its backend connected to a fake platform on the test's home and data folder. */
  const start = async () => {
    const fake = await FakeLighthouse.start((g) => setup(g, { owner: OWNER, alive: (pid) => pid === OWNER }), {
      folder: FOLDER,
      home,
      data,
    });
    started.push(fake);
    return fake;
  };
  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), "chat-backend-"));
    home = path.join(tmp, "home");
    data = path.join(home, "lighthouse", "apps", "chat", "data");
    fs.mkdirSync(home);
  });
  afterEach(async () => {
    for (const fake of started.splice(0)) await fake.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  });

  it("keeps History's records: written, read, listed and deleted", async () => {
    const fake = await start();
    const inst = await fake.open({ gatherer: "g" });
    assert.deepEqual(await fake.json(inst, "POST", "records", { record: REC }), [200, REC]);
    assert.deepEqual(await fake.json(inst, "GET", `records/${REC.id}`), [200, REC]);
    assert.deepEqual(await fake.json(inst, "GET", "records", undefined, { query: { group: "g" } }), [200, [REC]]);
    assert.deepEqual(await fake.json(inst, "GET", "records", undefined, { query: { group: "h" } }), [200, []]);
    assert.deepEqual(await fake.json(inst, "DELETE", `records/${REC.id}`), [200, { id: REC.id }]);
    assert.deepEqual(await fake.json(inst, "GET", `records/${REC.id}`), [200, null]);
    assert.deepEqual(await fake.json(inst, "GET", "records", undefined, { query: { group: "g" } }), [200, []]);
    assert.deepEqual(fs.readdirSync(path.join(data, "records")), []); // in its data folder
    assert.deepEqual(await fake.json(null, "GET", "records", undefined, { query: { group: "g" } }), [200, []]); // no instance named
  });

  it("marks one running its platform's, and refuses what is not a record", async () => {
    const fake = await start();
    const [, kept] = await fake.json(null, "POST", "records", { record: { ...REC, status: "running" } });
    assert.equal((kept as { server: number }).server, OWNER);
    for (const [body, why] of [
      [{}, "a record is an object"],
      [{ record: { ...REC, kind: "poem" } }, "a record's kind is one of summary, memory, agents, skill"],
      [{ record: { ...REC, id: "../../x" } }, "no such extract"],
    ] as const) {
      const [status, got] = await fake.json(null, "POST", "records", body);
      assert.deepEqual([status, got], [400, { error: "invalid", message: why }]);
    }
    assert.deepEqual((await fake.json(null, "GET", "records"))[0], 400); // whose?
    assert.deepEqual((await fake.json(null, "DELETE", "records/..%2F..%2Fx"))[0], 400);
    assert.deepEqual(await fake.json(null, "GET", "records/..%2F..%2Fx"), [200, null]);
    assert.deepEqual((await fake.json(null, "PUT", "records"))[0], 405);
  });

  it("serves the reader's own chat views: their names, and each one's script", async () => {
    write(path.join(data, "views", "b.js"), "window.b = 1;");
    write(path.join(data, "views", "a.view.js"), "window.a = 1;");
    write(path.join(data, "views", "notes.txt"), "not a view");
    write(path.join(data, "views", ".hidden.js"), "not a view");
    write(path.join(data, "views", "folder.js", "x"), "a folder is no view");
    write(path.join(tmp, "elsewhere.js"), "window.linked = 1;");
    fs.symlinkSync(path.join(tmp, "elsewhere.js"), path.join(data, "views", "linked.js"));
    const fake = await start();
    const inst = await fake.open({ gatherer: "g" });
    assert.deepEqual(await fake.json(inst, "GET", "views"), [200, ["a.view.js", "b.js", "linked.js"]]);
    const got = await fake.request(inst, "GET", "views/b.js");
    assert.deepEqual(
      [got.status, got.text(), got.headers["Content-Type"]],
      [200, "window.b = 1;", "text/javascript; charset=utf-8"],
    );
    assert.equal((await fake.request(inst, "GET", "views/linked.js")).text(), "window.linked = 1;");
    for (const name of ["notes.txt", ".hidden.js", "folder.js", "..%2F..%2Felsewhere.js", "none.js"])
      assert.equal((await fake.request(inst, "GET", `views/${name}`)).status, 404, name);
  });

  it("has no views while it has none", async () => {
    const fake = await start();
    assert.deepEqual(await fake.json(null, "GET", "views"), [200, []]);
  });
});
