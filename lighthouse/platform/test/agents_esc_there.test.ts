// (2026-12-15) Esc right after a send to an agent another Lighthouse instance runs (calls.ts's `atWork`): the runtime
// here holds no process of it and lists none of its sends, so this platform's own last send to it, taken by the agent
// layer (pane.ts's `sentLast`), opens its turn for OPENING_SECONDS -- as Chat's own Esc counts it. An agent with no send
// and not running is still refused; one the runtime here holds counts its own sends alone.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { Calls, OPENING_SECONDS } from "../src/agents/calls.ts";
import { Pane } from "../src/agents/pane/pane.ts";
import { ctx, parts, type Row } from "./agents_parts.ts";

describe("Esc right after a send to another instance's agent", () => {
  it("is typed there while its turn opens, by this platform's own send; refused with none, or long since", async () => {
    // another instance runs it: its terminal open there, nothing of it held here (no process, no sends)
    let row: Row = { session_id: "r", gatherer: "g", terminal: true, status: "terminal", sent: [] };
    const typed: unknown[] = [];
    let now = 1000;
    const { p } = parts({
      calls: {
        session: () => row,
        state: () => ({ code: "idle" }),
        send: () => ({ queued: false }),
        type: (a) => void typed.push(a.data),
      },
    });
    p.now = () => now;
    const pane = new Pane(p);
    const esc = () => Promise.resolve(new Calls(p, pane).answers()["agents.interrupt"](ctx(), { channel: "r" }));
    await assert.rejects(esc(), /not at work/); // no send, not running: refused, as before
    await pane.send(ctx(), { channel: "r", text: "hi" });
    now += 5;
    assert.equal(await esc(), null); // sent 5 s ago: Esc typed there
    now += OPENING_SECONDS;
    await assert.rejects(esc(), /not at work/); // long since, still not running
    row = { ...row, pid: 42 }; // one the runtime here holds lists its own sends: this platform's counts not
    await pane.send(ctx(), { channel: "r", text: "again" });
    await assert.rejects(esc(), /not at work/);
    assert.deepEqual(typed, ["Gw=="]);
  });
});
