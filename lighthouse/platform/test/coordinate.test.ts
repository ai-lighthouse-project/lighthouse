// (37.3a) What `coordinate` adds for the lighthouse app's coordination (agents/coordinate.ts): an agent call as the agent
// whose call it answers -- one of an allowlist alone, only while that call is answered; the grants to act once the call
// is over -- minted in the asking call, presented by their app alone, for their act, target and asker alone, used once;
// a watch told only when the agent layer's own look finds it due, its grant given back where the watcher's box is busy;
// the handover minting once per old watch; a subagent the user touched never closed, its grant revoked.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { CALL_AS, Coordinate } from "../src/agents/coordinate.ts";
import { CLOSE_ANSWERED, Grants, TELL_END } from "../src/agents/grants.ts";
import { DbDownError } from "../src/connections/services/db_client.ts";
import type { ToolResult } from "../src/interfaces/apps.ts";
import { AppError, type CallContext } from "../src/interfaces/dispatch.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";

type Dict = Record<string, unknown>;
const ctx = (name = "lighthouse") =>
  ({ who: { name }, instance: null, seat: "", panel: null, signal: new AbortController().signal }) as CallContext;
const ok = (v: unknown): ToolResult => ({ content: [{ type: "text", text: JSON.stringify(v) }], isError: false });

/** A Coordinate on a store of its own: the call "k1" in flight for agent c1 (of the lighthouse app), agent calls and the
 * agent service answered as `service` says, each kept. */
function setUp(service: (op: string, args: Dict) => unknown = () => ({})) {
  const store = new Store(path.join(fs.mkdtempSync(path.join(os.tmpdir(), "coord-")), "lighthouse.db"), open);
  const grants = new Grants(store);
  const asked: [string, Dict][] = [];
  const touched = new Set<string>();
  const began: [string, string, string][] = [];
  const co = new Coordinate({
    forCall: (call, app) => {
      if (call !== "k1" || app !== "lighthouse") throw new AppError(`${call || "(no call)"}: no call`, 403);
      return { session_id: "c1", gatherer: "g" };
    },
    asAgent: async (row, op, args) => {
      asked.push([op, { ...args, as: row.session_id }]);
      return ok(service(op, args));
    },
    askService: async (op, args) => {
      asked.push([op, args]);
      return service(op, args);
    },
    grants,
    touched: (ch) => touched.has(ch),
    began: (call, app, what) => began.push([call, app, what.passed ? "passed" : "effect"]),
  });
  const a = co.answers();
  const call = async (name: string, args: Dict, who = "lighthouse") => (await a[name](ctx(who), args)) as Dict;
  return { co, call, grants, asked, touched, began };
}

const refused = (why: RegExp) => (e: Error & { status?: number }) => why.test(e.message);

describe("coordinate.ts: the lighthouse app's coordination, its grants checked here", () => {
  it("makes an agent call as the call's agent: an allowed one alone, only while that call is answered", async () => {
    const { call, asked } = setUp(() => ({ sent: true }));
    for (const op of CALL_AS) await call("actors.call_as", { call: "k1", op, args: {} });
    assert.deepEqual(
      asked.map(([op, a]) => [op, a.as]),
      CALL_AS.map((op) => [`actors_${op}`, "c1"]),
    );
    for (const op of ["when", "unwatch", "reach", "find", "set_scope", "stop", ""])
      await assert.rejects(call("actors.call_as", { call: "k1", op }), refused(/not an agent call an app makes/));
    await assert.rejects(call("actors.call_as", { op: "send" }), refused(/no call/));
    await assert.rejects(call("actors.call_as", { call: "k1", op: "send" }, "notes"), refused(/no call/));
  });

  it("gives the app an agent call's answer whole: actors_send's SentTo, its `waits` (10.36) among it", async () => {
    const waits =
      "taken, not typed yet: it goes into its terminal once its harness has started and the messages before it have gone in";
    const sent = {
      sent: true,
      to: { id: "t1", channel: "t1" },
      session: { status: "starting", terminal: true, waits },
    };
    const { call } = setUp(() => sent);
    const got = (await call("actors.call_as", {
      call: "k1",
      op: "send",
      args: { ref: "t1", text: "hi" },
    })) as unknown as ToolResult;
    assert.deepEqual(JSON.parse(String((got.content[0] as { text: string }).text)), sent);
    assert.equal((got as unknown as Dict).grant, undefined);
  });

  it("gives a new subagent not started to stay its close-once-answered grant -- and a follow-up once it was used", async () => {
    const { call, grants } = setUp((op) =>
      op === "actors_new" ? { started: true, actor: { channel: "s1" } } : { sent: true, to: { channel: "s1" } },
    );
    const stays = await call("actors.call_as", {
      call: "k1",
      op: "new",
      args: { text: "t", subagent: true, stay: true },
    });
    assert.equal(stays.grant, undefined);
    const got = await call("actors.call_as", { call: "k1", op: "new", args: { text: "t", subagent: true } });
    assert.equal(got.subagent, "s1");
    const g = grants.find(String(got.grant));
    assert.deepEqual([g?.act, g?.asker, g?.target], [CLOSE_ANSWERED, "c1", "s1"]);
    assert.equal(
      (await call("actors.call_as", { call: "k1", op: "send", args: { ref: "s1", text: "more" } })).grant,
      undefined,
    );
    grants.done(grants.claim("lighthouse", String(got.grant), CLOSE_ANSWERED, "s1")); // (closed once it answered)
    const again = await call("actors.call_as", { call: "k1", op: "send", args: { ref: "s1", text: "more" } });
    assert.equal(grants.find(String(again.grant))?.used_at, null); // (its follow-up: closed again once answered)
  });

  it("mints a watch's grant in the asking call, for the target as it reaches it -- never itself, never without a call", async () => {
    const asked: Dict[] = [];
    const { call, grants } = setUp((op, a) => {
      if (op !== "actors_find") return {};
      asked.push(a);
      const id = a.ref === "me" ? "c1" : a.ref === "gone" ? "" : "t1";
      return { id, channel: id, name: "T", group: "g", status: "running", shown: { id, channel: id, name: "T" } };
    });
    const got = await call("grants.mint", { call: "k1", ref: "T" });
    assert.deepEqual(got.target, { id: "t1", channel: "t1", name: "T" }); // (as `lighthouse actors when` shows it)
    assert.deepEqual([got.group, got.status, asked[0].shown, asked[0].actor], ["g", "running", true, "c1"]);
    const g = grants.find(String(got.grant));
    assert.deepEqual([g?.act, g?.asker, g?.target, g?.app], [TELL_END, "c1", "t1", "lighthouse"]);
    await assert.rejects(call("grants.mint", { call: "k1", ref: "me" }), refused(/that is you/));
    await assert.rejects(call("grants.mint", { ref: "T" }), refused(/no call/));
  });

  it("(37.3b) shows each watched agent as `lighthouse actors watches` shows it to the call's agent, {id} for one not reached", async () => {
    const { call } = setUp((_op, a) => {
      if (a.ref === "t2") throw Object.assign(new Error("t2: no such agent"), { name: "AgentAPIError" });
      return { id: a.ref, shown: { id: a.ref, name: "T" } };
    });
    assert.deepEqual(await call("actors.shown", { call: "k1", refs: ["t1", "t2"] }), {
      shown: [{ id: "t1", name: "T" }, { id: "t2" }],
    });
    await assert.rejects(call("actors.shown", { refs: ["t1"] }), refused(/no call/));
  });

  it("refuses a grant from another app, or for another act, target or asker", async () => {
    const { call, grants } = setUp(() => ({ looked: [] }));
    const tell = grants.mint("lighthouse", TELL_END, "c1", "t1");
    const close = grants.mint("lighthouse", CLOSE_ANSWERED, "c1", "s1");
    const w = { id: 3, group: "g", watcher: "c1", target: "t1", note: "", created: 1, seen_running: false };
    await assert.rejects(call("watches.tell", { watch: { ...w, grant: tell } }, "notes"), refused(/another app's/));
    await assert.rejects(call("watches.tell", { watch: { ...w, grant: close } }), refused(/for close_answered/));
    await assert.rejects(
      call("watches.tell", { watch: { ...w, target: "t2", grant: tell } }),
      refused(/another agent/),
    );
    await assert.rejects(
      call("watches.tell", { watch: { ...w, watcher: "c9", grant: tell } }),
      refused(/another agent's/),
    );
    const looked = await call("watches.look", {
      watches: [
        { ...w, grant: close },
        { ...w, id: 4, grant: tell },
      ],
    });
    assert.deepEqual(
      (looked.refused as Dict[]).map((r) => r.id),
      [3],
    );
    assert.equal(grants.find(tell)?.claimed_at, null); // (a refusal claims nothing)
  });

  it("retries a watch when its grant cannot be checked or acknowledged during a database outage", async (t) => {
    const look = { id: 3, group: "g", seen_running: true };
    const { call, grants } = setUp(() => ({ looked: [look] }));
    const grant = grants.mint("lighthouse", TELL_END, "c1", "t1");
    const w = { ...look, watcher: "c1", target: "t1", grant };
    for (const method of ["check", "sawWatch"] as const) {
      const outage = t.mock.method(grants, method, () => {
        throw new DbDownError("the database service has not answered");
      });
      await assert.rejects(call("watches.look", { watches: [w] }), DbDownError);
      outage.mock.restore();
      assert.equal(grants.find(grant)?.used_at, null);
    }
    assert.deepEqual(await call("watches.look", { watches: [w] }), { looked: [look], refused: [] });
    assert.equal(grants.find(grant)?.acked, true);
  });

  it("asks again a telling a database outage stopped before anything was told, and tells it once", async (t) => {
    let lookDown = false;
    const { call, grants, asked } = setUp((op) => {
      if (op === "watch_look") {
        if (lookDown) throw new DbDownError("the database service has not answered");
        return { looked: [{ id: 3, group: "g", seen_running: true, tell: "idle" }] };
      }
      return op === "watch_tell" ? { told: true } : {};
    });
    const grant = grants.mint("lighthouse", TELL_END, "c1", "t1");
    const w = { id: 3, group: "g", watcher: "c1", target: "t1", grant };
    const tells = () => asked.filter(([op]) => op === "watch_tell").length;
    const outage = t.mock.method(grants, "claim", () => {
      throw new DbDownError("the database service has not answered");
    });
    assert.match(String((await call("watches.tell", { watch: w })).retry), /has not answered/); // (not claimed)
    outage.mock.restore();
    lookDown = true;
    assert.match(String((await call("watches.tell", { watch: w })).retry), /has not answered/); // (not looked at)
    assert.equal(grants.find(grant)?.claimed_at, null); // (given back)
    lookDown = false;
    grants.claim("lighthouse", grant, TELL_END, "t1"); // (an earlier claim written though its answer was lost)
    assert.match(String((await call("watches.tell", { watch: w })).retry), /under way/);
    assert.equal(tells(), 0);
    grants.release(grants.find(grant)!);
    assert.deepEqual(await call("watches.tell", { watch: w }), {
      told: true,
      due: true,
      look: { id: 3, group: "g", seen_running: true, tell: "idle" },
    });
    assert.equal(tells(), 1);
    await assert.rejects(call("watches.tell", { watch: w }), refused(/already used/)); // (for good: said, not retried)
  });

  it("never asks a telling twice once it may have reached the watcher; its grant closed when the app says it ended", async (t) => {
    let fail = true;
    const { call, grants, asked } = setUp((op) => {
      if (op === "watch_look") return { looked: [{ id: 3, group: "g", seen_running: true, tell: "idle" }] };
      if (op === "watch_tell") {
        if (fail) throw new Error("the agent service closed the connection");
        return { told: true };
      }
      return {};
    });
    const lost = grants.mint("lighthouse", TELL_END, "c1", "t1");
    const w = { id: 3, group: "g", watcher: "c1", target: "t1", grant: lost };
    await assert.rejects(call("watches.tell", { watch: w }), /closed the connection/);
    assert.notEqual(grants.find(lost)?.used_at, null); // (not known told: used, not tried again)
    assert.deepEqual(grants.watchesOf("c1"), []);
    fail = false;
    const unacked = grants.mint("lighthouse", TELL_END, "c1", "t1");
    const w2 = { ...w, id: 4, grant: unacked };
    await call("watches.look", { watches: [w2] });
    const outage = t.mock.method(grants, "done", () => {
      throw new DbDownError("the database service has not answered");
    });
    const told = await call("watches.tell", { watch: w2 });
    assert.deepEqual([told.told, told.unsettled], [true, true]); // (told: said, its grant still open)
    outage.mock.restore();
    assert.equal(grants.watchesOf("c1").length, 1);
    const other = grants.mint("notes", TELL_END, "c1", "t1");
    const ended = await call("watches.look", {
      watches: [
        { ...w2, ended: true },
        { ...w, ended: true },
        { ...w, id: 5, grant: other, ended: true },
        { ...w, id: 6, grant: "g1_none", ended: true },
      ],
    });
    assert.deepEqual(ended, { looked: [], refused: [4, 3, 5, 6].map((id) => ({ id, why: "ended by its app" })) });
    assert.deepEqual(grants.watchesOf("c1"), []); // (no longer shown waiting)
    assert.equal(grants.find(unacked)?.why, "ended by its app");
    assert.equal(grants.find(lost)?.revoked_at, null); // (used already: left as it is)
    assert.equal(grants.find(other)?.revoked_at, null); // (another app's: never closed here)
    assert.equal(asked.filter(([op]) => op === "watch_tell").length, 2);
  });

  it("tells a watch only when the agent layer's look finds it due; used once told, given back when its box is busy", async () => {
    let due = false;
    let busy = true;
    const { call, grants, asked } = setUp((op) => {
      if (op === "watch_look")
        return { looked: [{ id: 3, group: "g", seen_running: true, ...(due ? { tell: "idle" } : {}) }] };
      if (op === "watch_tell") return busy ? { told: false, busy: "a dialog" } : { told: true };
      return {};
    });
    const grant = grants.mint("lighthouse", TELL_END, "c1", "t1");
    const w = { id: 3, group: "g", watcher: "c1", target: "t1", note: "n", created: 1, seen_running: false, grant };
    assert.equal((await call("watches.tell", { watch: w })).due, false); // (not due: nothing told, the grant kept)
    due = true;
    assert.equal((await call("watches.tell", { watch: w })).busy, "a dialog");
    assert.equal(grants.find(grant)?.used_at, null); // (given back: told at a later look)
    busy = false;
    assert.equal((await call("watches.tell", { watch: w })).told, true);
    await assert.rejects(call("watches.tell", { watch: w }), refused(/already used/));
    const revoked = grants.mint("lighthouse", TELL_END, "c1", "t1");
    grants.revoke("lighthouse", revoked, "withdrawn");
    const settled = await call("watches.look", { watches: [w, { ...w, id: 4, grant: revoked }] });
    assert.deepEqual(settled, {
      looked: [],
      refused: [
        { id: 3, why: "grant refused: already used" },
        { id: 4, why: "grant refused: revoked (withdrawn)" },
      ],
    });
    const told = asked.filter(([op]) => op === "watch_tell").map(([, a]) => a);
    assert.equal(told.length, 2);
    assert.equal((told[0].watch as Dict).grant, undefined); // (the token never reaches the agent layer)
  });

  it("hands each old watch and open subagent over once, each grant from its own asker and target", async () => {
    const watches = [
      { id: 7, group: "g", watcher: "c1", target: "t1", note: "word for word", created: 1, seen_running: false },
    ];
    const subagents = [{ id: "s1", by: "c1", group: "g" }];
    const { call, grants, asked, touched } = setUp((op) =>
      op === "watches_handover" ? { watches, next: 9 } : op === "subagents_handover" ? { subagents } : { handed: [7] },
    );
    touched.add("s9");
    const got = await call("grants.handover", {});
    const [s] = got.subagents as Dict[];
    assert.deepEqual(
      [s.id, grants.find(String(s.grant))?.act, grants.find(String(s.grant))?.asker],
      ["s1", CLOSE_ANSWERED, "c1"],
    );
    assert.equal(got.next, 9);
    const [w] = got.watches as Dict[];
    assert.equal(w.note, "word for word");
    const g = grants.find(String(w.grant));
    assert.deepEqual([g?.source, g?.asker, g?.target, g?.handed], ["handover", "c1", "t1", 7]);
    await call("grants.handed", { ids: [7], subagents: ["s1"] });
    assert.deepEqual(asked.at(-1), ["watches_handed", { ids: [7] }]);
    const again = await call("grants.handover", {});
    assert.deepEqual([again.watches, again.subagents], [[], []]); // (a second handover mints nothing)
    assert.equal(grants.all().length, 2);
  });

  it("closes a subagent once the agent layer finds it answered -- never one the user touched, its grant revoked", async () => {
    let answered = false;
    const { call, grants, touched, asked } = setUp((op) =>
      op === "subagents_look" ? { looked: [{ id: "s1", group: "g", answered }] } : {},
    );
    const grant = grants.mint("lighthouse", CLOSE_ANSWERED, "c1", "s1");
    assert.deepEqual(await call("subagents.close", { id: "s1", by: "c1", grant }), { closed: false });
    answered = true;
    assert.deepEqual(await call("subagents.close", { id: "s1", by: "c1", grant }), { closed: true });
    assert.deepEqual(asked.at(-1), ["stop", { agent: "s1" }]);
    const other = grants.mint("lighthouse", CLOSE_ANSWERED, "c1", "s2");
    touched.add("s2");
    const looked = await call("subagents.look", { subagents: [{ id: "s2", by: "c1", grant: other }] });
    assert.match(String((looked.refused as Dict[])[0].why), /touched by the user/);
    assert.equal(grants.find(other)?.why, "touched by the user");
    await assert.rejects(call("subagents.close", { id: "s2", by: "c1", grant: other }), refused(/revoked/));
  });

  it("withdraws a watch's grant for its asker alone", async () => {
    const { call, grants } = setUp();
    const mine = grants.mint("lighthouse", TELL_END, "c1", "t1");
    const theirs = grants.mint("lighthouse", TELL_END, "c2", "t1");
    assert.deepEqual(await call("grants.revoke", { call: "k1", grant: mine }), { revoked: true });
    await assert.rejects(call("grants.revoke", { call: "k1", grant: theirs }), refused(/another agent's/));
    assert.equal(grants.find(theirs)?.revoked_at, null);
  });
});
