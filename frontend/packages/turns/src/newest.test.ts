// (step 36's 2b) A first read's records, of each type its readers take the newest of alone, those alone (newest.ts's
// NEWEST, the agent layer's `newest`): every reader of the store reads the same of them as of them all -- each capped
// type here past its cap -- and the store fails a reader of more than was read.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { meanwhile, view } from "./chat.ts";
import { interrupts, recordOf, stops, withdrawnReads } from "./esc.ts";
import { NEWEST, WHOLE } from "./newest.ts";
import { contextOf } from "./pass-input.ts";
import { fromWhom } from "./senders.ts";
import { linksOf, sends } from "./sends.ts";
import { FACT_TYPES, Store, type Fact } from "./store.ts";

/** A record of `type`, its `i`-th, at row `row`: payloads each reader reads (their words, ids, times). */
function fact(type: string, i: number, row: number): Fact {
  const at = 1000 + row;
  const payloads: Record<string, Record<string, unknown>> = {
    message_queued: { queued: `q${i}`, at, text: `held ${i}`, words: `held ${i}`, joins_after: i % 3 ? null : row - 1 },
    message_sent: { queued: `q${i}`, how: i % 2 ? "prompt" : "next", joins: true, at, text: `m ${i}`, words: `m ${i}` },
    message_withdrawn: { queued: `q${i + 1}` },
    turn_stopped: { how: i % 2 ? "interrupted" : "error", at, error: `stopped ${i}`, status: 500 },
    delivered: {
      cid: `c${i}`,
      text: `from ${i}`,
      sender: { from: "actor", id: `a${i}`, name: `n${i}`, text: `from ${i}` },
    },
    chat_sent: { cid: `s${i}`, text: `sent ${i}`, at },
    chat_sending: i % 4 === 3 ? { cid: `g${i - 1}`, failed: true } : { cid: `g${i}`, text: `sending ${i}`, at },
    session_file: { path: `f${i}` },
    ask_settled: { id: `k${i}`, at },
    task_started: { path: `p${i}`, at },
    task_ended: { path: `p${i}`, report: `report ${i}`, at },
    call_failed: { status: 499, reached: "model", at },
    asked: { id: `k${i}`, questions: [{ question: `q ${i}?` }], at },
    actor_message: { kind: "message", to: `a${i}`, to_name: `n${i}`, text: `to ${i}`, at },
    chat_stored: { cid: `s${i}`, row: row - 1 },
  };
  return { row, type, at, payload: payloads[type] ?? {}, read: type === "call_failed" ? i : null };
}

/** Every record type a first read reads, each capped one past its cap: all of them, and as `newest` reads them. */
function stores(): { all: Store; read: Store } {
  const all = new Store();
  let row = 1;
  for (let i = 0; i < 1100; i++)
    for (const t of FACT_TYPES) if (i < (NEWEST[t] ?? 60) + 40) all.addFact(fact(t, i, row++));
  for (let i = 0; i < 100; i++) all.addReads([{ id: i, at: 1000 + i * 50, row: i * 50 }]);
  const read = new Store();
  for (const [t, list] of all.facts) for (const f of NEWEST[t] ? list.slice(-NEWEST[t]) : list) read.addFact(f);
  [read.readIds, read.readAts, read.readRows] = [all.readIds, all.readAts, all.readRows];
  read.capped = NEWEST;
  return { all, read };
}

const same = (f: (s: Store) => unknown) => {
  const { all, read } = stores();
  const json = (x: unknown) => JSON.stringify(x, (_, v) => (v instanceof Map ? [...v] : v));
  assert.equal(json(f(read)), json(f(all)));
};

describe("a first read's records, the newest of each its readers take alone", () => {
  it("are as many as the most any reader takes; those read whole, all", () => {
    assert.deepEqual(NEWEST, {
      message_queued: 400,
      message_sent: 400,
      message_withdrawn: 400,
      session_file: 400,
      ask_settled: 400,
      turn_stopped: 1000,
      task_started: 400,
      task_ended: 400,
      delivered: 200,
      chat_sent: 200,
      chat_sending: 20,
    });
  });

  it("read the same as all of them, every reader", () => {
    const now = null;
    same((s) => view(s, [], { now, at: 1e9 }));
    same((s) => meanwhile(s));
    same((s) => stops(s));
    same((s) => recordOf(s).facts);
    same((s) => recordOf(s).reports());
    same((s) => interrupts(recordOf(s)));
    same((s) => withdrawnReads(s, interrupts(recordOf(s))));
    same((s) => contextOf(s));
    same((s) => fromWhom(s, now));
    same((s) => sends(s, now));
    same((s) => linksOf(s));
  });

  it("fail a reader of more than was read, or of all of one", () => {
    const { read } = stores();
    assert.throws(() => read.of("message_sent"), /only the newest 400 message_sent/);
    assert.throws(() => read.newest(["chat_sent"], 201), /only the newest 200 chat_sent were read, not 201/);
    assert.equal(read.newest(["chat_sent"], 200).length, 200);
    for (const t of WHOLE) assert.ok(read.of(t).length > 0);
  });
});
