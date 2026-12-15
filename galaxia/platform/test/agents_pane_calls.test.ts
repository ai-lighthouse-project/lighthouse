// agents/'s pane calls (moved from agents.test.ts, unchanged): the group a call names (`group_of`), a message its box
// cannot take (busy), the agent layer's refusals by their kind, a send's acknowledgment kept when the reader's mark
// fails, a detail's error said in its words, a pasted file kept.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { Calls } from "../src/agents/calls.ts";
import { refusals } from "../src/agents/errors.ts";
import { detailOf } from "../src/agents/pane/details.ts";
import { Pane } from "../src/agents/pane/pane.ts";
import { guessType, saveUpload } from "../src/agents/uploads.ts";
import { AppError } from "../src/interfaces/dispatch.ts";
import { ctx, parts, refused, type Row } from "./agents_parts.ts";

describe("the pane's calls", () => {
  it("name an agent's group: the call's, else its session's, else the instance's; else refused", async () => {
    const { p } = parts({ calls: { session: (a) => (a.agent === "mine" ? { gatherer: "g2" } : refusedThrow(a)) } });
    const pane = new Pane(p);
    assert.equal(await pane.groupOf({ instance: null }, { group: "g1", channel: "mine" }), "g1");
    assert.equal(await pane.groupOf({ instance: null }, { channel: "mine" }), "g2");
    const inst = { id: "i", app: "chat", gatherer: "g3" };
    assert.equal(await pane.groupOf({ instance: inst }, { channel: "other" }), "g3");
    await assert.rejects(pane.groupOf({ instance: null }, { channel: "other" }), {
      message: "other: no session of the platform's, and no group named",
      status: 400,
    });
  });

  it("refuse a message its box cannot take now as busy, and answer the agent layer's refusal by its kind", async () => {
    const { p } = parts({
      calls: {
        session: () => ({ session_id: "a", terminal: true }),
        send: () => {
          throw refused("refused", "its box holds typing", { box: "half a word" });
        },
      },
    });
    const answers = new Pane(p).answers();
    const send = new Calls(p, new Pane(p)).answers()["agents.send"]; // (Chat's: the pane's own)
    await assert.rejects(Promise.resolve(send(ctx(), { channel: "a", text: "hi" })), (err) => {
      assert.ok(err instanceof AppError);
      assert.equal(err.status, 409);
      assert.equal(err.kind, "busy");
      return true;
    });
    await assert.rejects(Promise.resolve(answers["agents.discard"](ctx(), { channel: "a" })), (err) => {
      assert.ok(err instanceof AppError);
      assert.equal(err.status, 404);
      return true;
    });
    const mapped = refusals(() => {
      throw refused("lost", "gone away");
    });
    await assert.rejects(Promise.resolve(mapped(ctx(), {})), (err) => (err as AppError).status === 502);
  });

  it("keeps the send acknowledgment and reports a reader mark failure separately", async () => {
    const { p, asked, said } = parts({
      calls: {
        session: () => ({ session_id: "a", gatherer: "g", terminal: true }),
        send: () => ({ queued: true }),
      },
    });
    p.touched = (channel, group) => {
      assert.deepEqual([channel, group], ["a", "g"]);
      throw new Error("reader database unavailable");
    };

    const sent = await new Pane(p).send(ctx(), { channel: "a", text: "hi" });
    assert.deepEqual(sent, { channel: "a", queued: true, terminal: true });
    assert.equal(asked.filter(([op]) => op === "send").length, 1);
    assert.match(said[0], /reader database unavailable/);
  });

  it("say a detail it could not read in its error's words", async () => {
    const { p } = parts();
    assert.deepEqual(await detailOf(p.agents, "g", "a"), { error: "NotFound: no detail here" });
  });

  it("keep a pasted picture in the uploads, its type said or guessed; another refused", async () => {
    const folder = fs.mkdtempSync(path.join(os.tmpdir(), "uploads-"));
    const { p } = parts({ uploads: folder });
    const answers = new Pane(p).answers();
    const got = (await answers["agents.upload"](ctx(), { data: new Uint8Array([1, 2]), name: "shot.PNG" })) as Row;
    assert.equal(path.dirname(got.path as string), folder);
    assert.match(got.path as string, /^.*\/[0-9a-f]{32}\.png$/);
    assert.deepEqual([...fs.readFileSync(got.path as string)], [1, 2]);
    await assert.rejects(Promise.resolve(answers["agents.upload"](ctx(), { data: new Uint8Array(1), name: "a.svg" })), {
      message: "unsupported image type: image/svg+xml",
      status: 400,
    });
    assert.equal(guessType("x.jpeg"), "image/jpeg");
    assert.throws(() => saveUpload(folder, "", new Uint8Array(0)), { message: "unsupported image type: unknown" });
    fs.rmSync(folder, { recursive: true });
  });
});

function refusedThrow(a: Row): never {
  throw refused("not_found", `no session ${String(a.agent)}`);
}
