// (37.3b) An app's backend going while it answers an agent's call of its tool (flights.ts): the agent never left unsure
// what came of it -- the agent call the app passed on answered as itself; a tool that waits cut short; one the app did
// something else for said not known; one it did nothing for said not done. Any other failure the call's, as before.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { ToolResult } from "../src/interfaces/apps.ts";
import { AppError } from "../src/interfaces/dispatch.ts";
import { Flights } from "../src/agents/flights.ts";

const ROW = { session_id: "c1", gatherer: "g" };
const gone = () => Promise.reject(new AppError("lighthouse's backend went", 503, "gone"));
const ok = (t: string): ToolResult => ({ content: [{ type: "text", text: t }], isError: false });
const said = (r: ToolResult) => [(r.content[0] as { text: string }).text, r.isError];

describe("flights.ts: an app's backend going mid-call", () => {
  it("answers with the agent call the app passed on, once it has its answer", async () => {
    const f = new Flights();
    const got = await f.run("k1", ROW, "lighthouse", "actors_send", false, async () => {
      f.began("k1", "lighthouse", { passed: Promise.resolve(ok('{"sent":true}')) });
      return gone();
    });
    assert.deepEqual(said(got), ['{"sent":true}', false]);
  });

  it("cuts a tool that waits short, and says one it did something else for is not known, one it did nothing for not done", async () => {
    const f = new Flights();
    const cut = await f.run("k1", ROW, "lighthouse", "actors_wait", true, gone);
    assert.match(String(said(cut)[0]), /Cut short: Lighthouse restarted while agents_wait waited/);
    const unknown = await f.run("k2", ROW, "lighthouse", "actors_when", false, async () => {
      f.began("k2", "lighthouse", { effect: true });
      return gone();
    });
    assert.deepEqual(said(unknown)[1], true);
    assert.match(String(said(unknown)[0]), /whether it was done is not known/);
    const never = await f.run("k3", ROW, "lighthouse", "actors_when", false, gone);
    assert.deepEqual(said(never), [
      "actors_when: not done -- its app restarted. Call it again in a few seconds.",
      true,
    ]);
  });

  it("acts for a call only while it is answered, for its own app, and leaves any other failure the call's", async () => {
    const f = new Flights();
    await f.run("k1", ROW, "lighthouse", "actors_send", false, async () => {
      assert.equal(f.forCall("k1", "lighthouse").session_id, "c1");
      assert.throws(() => f.forCall("k1", "notes"), /no call of a tool of notes's/);
      return ok("");
    });
    assert.throws(() => f.forCall("k1", "lighthouse"), /no call/);
    await assert.rejects(
      f.run("k4", ROW, "lighthouse", "actors_send", false, () => Promise.reject(new AppError("bad", 400))),
      /bad/,
    );
  });
});
