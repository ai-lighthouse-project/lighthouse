// (step 28, C4) A connected app's own clock (clock.ts), and a file answer sent as its bytes (session.ts's fileBytes).
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { Response } from "./answers.ts";
import { Clock, GRACE, RETRY_MIN, RETRY_ON_ERROR, schedulesOf } from "./clock.ts";
import { fileBytes } from "./session.ts";

const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-clock-"));

describe("a connected app's clock", () => {
  it("runs a schedule from its next time, once each time it is due, and keeps what it ran", async () => {
    const file = path.join(tmp(), "s.json");
    const ran: [string, number][] = [];
    const clock = new Clock(
      schedulesOf({ schedules: [{ name: "t", every: "1m" }] }),
      (n, d) => {
        ran.push([n, d]);
      },
      file,
    );
    assert.deepEqual(clock.tick(1000).started, []); // first seen: from its next time
    let look = clock.tick(1130);
    await Promise.all(look.runs);
    assert.deepEqual(look.started, ["t"]);
    assert.deepEqual(ran, [["t", 1080]]);
    assert.deepEqual(clock.tick(1135).started, []); // ran already
    look = clock.tick(1140);
    await Promise.all(look.runs);
    assert.deepEqual(ran, [
      ["t", 1080],
      ["t", 1140],
    ]);
    const kept = new Clock(clock.schedules, () => {}, file);
    assert.equal(kept.state.t.ran, 1140); // kept across a start
  });

  it("tries a run again as its handler asks, and later when it fails", async () => {
    let answer: unknown = 5;
    let now = 0;
    const clock = new Clock(
      schedulesOf({ schedules: [{ name: "t", every: "1h" }] }),
      () => {
        if (answer instanceof Error) throw answer;
        return answer;
      },
      path.join(tmp(), "s.json"),
      () => now,
    );
    clock.tick(0);
    now = 3600;
    await Promise.all(clock.tick(now).runs);
    assert.equal(clock.state.t.retry_at, 3600 + RETRY_MIN); // (5 s asked: RETRY_MIN at least)
    assert.deepEqual(clock.tick(3610).started, []); // not yet
    answer = new Error("offline");
    now = 3600 + RETRY_MIN;
    await Promise.all(clock.tick(now).runs);
    assert.match(String((clock.state.t.last as { error: string }).error), /offline/);
    assert.equal(clock.state.t.retry_at, now + RETRY_ON_ERROR);
    assert.deepEqual(clock.tick(now + RETRY_ON_ERROR - 1).started, []);
    answer = null;
    now += RETRY_ON_ERROR;
    await Promise.all(clock.tick(now).runs);
    assert.equal(clock.state.t.ran, 3600); // done: the run that was due
    assert.equal(clock.state.t.pending, null);
  });

  it("skips a run more than GRACE late of a schedule that doesn't catch up", async () => {
    const ran: number[] = [];
    const clock = new Clock(
      schedulesOf({ schedules: [{ name: "t", every: "1h", catch_up: false }] }),
      (_n, d) => {
        ran.push(d);
      },
      path.join(tmp(), "s.json"),
    );
    clock.tick(0);
    const look = clock.tick(3600 + GRACE + 1);
    await Promise.all(look.runs);
    assert.deepEqual(ran, []);
    assert.equal(clock.state.t.ran, 3600);
  });
});

describe("a connected app's file answer", () => {
  it("is its bytes, its type and download name in the headers", async () => {
    const f = path.join(tmp(), "notes.txt");
    fs.writeFileSync(f, "hello file");
    const r = fileBytes(Response.fileAt(f, { download: true, filename: "n.txt" }));
    assert.equal(r.file, null);
    assert.equal(r.headers["Content-Type"], "text/plain");
    assert.equal(r.headers["Content-Length"], "10");
    assert.equal(r.headers["Content-Disposition"], 'attachment; filename="n.txt"');
    const parts: Uint8Array[] = [];
    for await (const p of r.items as AsyncIterable<Uint8Array>) parts.push(p);
    assert.equal(Buffer.concat(parts).toString(), "hello file");
    assert.equal(fileBytes(Response.fileAt(path.join(tmp(), "none"))).status, 404);
  });
});
