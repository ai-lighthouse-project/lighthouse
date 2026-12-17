// The History view's records as Chat's backend keeps them (records.ts): the cases of extracts.py's tests
// (tests/test_platform_history.py's RecordTest, and a record left running by a platform that is gone), on a folder of
// the test's own, the platform's process and the clock the test's.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";
import { Invalid } from "@lighthouse/app";
import { alive, GONE, LATE, Records, TIMEOUT, type Rec } from "./records.ts";

const OWNER = 4242; // this backend's platform
const OTHER = 4343; // another platform, running
const GONE_PID = 2 ** 22 + 12345; // a platform long gone
const NOW = 1_800_000_000;

describe("records", () => {
  let folder: string, records: Records;
  beforeEach(() => {
    folder = fs.mkdtempSync(path.join(os.tmpdir(), "chat-records-"));
    records = new Records(path.join(folder, "records"), {
      owner: OWNER,
      alive: (pid) => pid === OWNER || pid === OTHER,
      now: () => NOW,
    });
  });
  afterEach(() => fs.rmSync(folder, { recursive: true, force: true }));

  /** A record written as a process before this one wrote it, as it is: no check, `server` as given. */
  const written = (rec: Rec) => {
    fs.mkdirSync(records.folder, { recursive: true });
    fs.writeFileSync(path.join(records.folder, `${rec.id}.json`), JSON.stringify(rec));
  };
  const REC: Rec = {
    id: "00000000abcd",
    gatherer: "g",
    kind: "summary",
    status: "running",
    created: NOW - 5,
    rows: [[1, 2]],
    channels: ["c1"],
    output: "",
  };

  it("writes, reads, lists and deletes a record; one running is this platform's", () => {
    const kept = records.put(REC);
    assert.equal(kept.server, OWNER); // running: this platform's job
    assert.deepEqual(records.get("00000000abcd"), kept);
    assert.deepEqual(
      records.list("g").map((r) => r.status),
      ["running"],
    );
    const done = records.put({ ...kept, status: "done", output: "## Done", server: null });
    assert.deepEqual([records.get("00000000abcd")!.output, done.server], ["## Done", null]);
    records.put({ ...REC, id: "00000000abce", server: GONE_PID, status: "done" }); // not running: as given
    written({ ...REC, id: "00000000abcf", server: GONE_PID }); // a platform long gone
    assert.deepEqual(Object.fromEntries(records.list("g").map((r) => [r.id, r.status])), {
      "00000000abcd": "done",
      "00000000abce": "done",
      "00000000abcf": "failed",
    });
    assert.deepEqual(records.delete("00000000abcd"), { id: "00000000abcd" });
    assert.equal(records.get("00000000abcd"), null);
    assert.equal(records.get("../../x"), null);
    assert.deepEqual(records.list("other"), []);
  });

  it("refuses a record that is not one, saying why", () => {
    const bad: [unknown, string][] = [
      [null, "a record is an object"],
      [[REC], "a record is an object"],
      [{ ...REC, id: "../../x" }, "no such extract"],
      [{ ...REC, gatherer: "" }, "a record names its gatherer"],
      [{ ...REC, kind: "poem" }, "a record's kind is one of summary, memory, agents, skill"],
      [{ ...REC, status: "lost" }, "a record's status is one of running, done, failed"],
    ];
    for (const [rec, why] of bad) assert.throws(() => records.put(rec), new Invalid(why), JSON.stringify(rec));
    assert.equal(records.put({ ...REC, kind: "claude", status: "done" }).kind, "claude"); // one made as a CLAUDE.md
    assert.throws(() => records.delete("../../x"), Invalid);
    assert.deepEqual(fs.readdirSync(records.folder), ["00000000abcd.json"]); // nothing else written
  });

  it("shows failed one left running by a platform that is gone, or running longer than its model may take", () => {
    written({ ...REC, id: "0123456789ab", server: GONE_PID, created: NOW - 1 });
    written({ ...REC, id: "0123456789ac", server: null, created: NOW - 2 }); // none's
    written({ ...REC, id: "0123456789ad", server: OTHER, created: NOW - 3 }); // another platform's, which runs
    written({ ...REC, id: "0123456789ae", server: OWNER, created: NOW - TIMEOUT - LATE - 1 });
    written({ ...REC, id: "0123456789af", server: OWNER, created: NOW - TIMEOUT });
    const listed = records.list("g");
    assert.deepEqual(
      listed.map((r) => [r.id, r.status]),
      [
        ["0123456789ab", "failed"],
        ["0123456789ac", "failed"],
        ["0123456789ad", "running"],
        ["0123456789af", "running"],
        ["0123456789ae", "failed"],
      ],
    ); // newest first
    assert.equal(listed[0].error, GONE);
    assert.equal(records.get("0123456789ab")!.status, "running"); // shown so, not written so: kept as it was
  });

  it("skips what is no record of a group's: another file, one not JSON, one not an object", () => {
    written({ ...REC, status: "done" });
    fs.writeFileSync(path.join(records.folder, "notes.txt"), "{}");
    fs.writeFileSync(path.join(records.folder, "0123456789ab.json"), "{not json");
    fs.writeFileSync(path.join(records.folder, "0123456789ac.json"), "[1, 2]");
    assert.deepEqual(
      records.list("g").map((r) => r.id),
      ["00000000abcd"],
    );
    assert.equal(records.get("0123456789ab"), null);
    assert.equal(records.get("0123456789ac"), null);
    assert.deepEqual(new Records(path.join(folder, "none")).list("g"), []); // no folder yet: none
  });

  it("is the platform's that started it, by default, and knows a process that runs", () => {
    assert.equal(new Records(folder).owner, process.ppid);
    assert.equal(alive(process.pid), true);
    assert.equal(alive(String(process.pid)), true);
    for (const pid of [GONE_PID, 0, -1, null, undefined, "x", {}]) assert.equal(alive(pid), false, String(pid));
  });
});
