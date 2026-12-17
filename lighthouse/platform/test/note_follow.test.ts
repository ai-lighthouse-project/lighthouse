// An executor's note to an agent at work, followed to its turn's end (apps/note_follow.ts; apps.ts's `woken`): carried
// by a model call after it, else sent at last as the message that starts its next turn -- with the note's `cid`, which
// the policies read to leave the note out -- or let go of with its agent; on fake agent layers.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import { parseManifest, WAKES_NEED } from "@lighthouse/protocol";
import { parse as parseToml } from "smol-toml";
import { Apps, waking } from "../src/apps/apps.ts";
import { carried, followNote, type Followed } from "../src/apps/note_follow.ts";
import { Messenger } from "../src/apps/own_agents.ts";
import type { AppPlaces } from "../src/interfaces/apps.ts";
import type { AgentCalls } from "../src/interfaces/services.ts";
import { Clock } from "../src/shared/clock.ts";
import { Home } from "../src/shared/home_folder.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..");
const TMP = os.tmpdir();
const NOTE =
  '(From the executor: background command) Background command "nope" failed (exit code 127, after 0 s; ' +
  "executor command executor-1): read its output to see what it printed.";
const SAID = { kind: "command_ended", fields: { command: "nope", how: "Failed", code: 127, result: "exit 127" } };

/** An agent layer whose agent is in each of `codes` in turn (the last kept), whose log holds `events` (each {row,
 * type, payload}: app_events' answer, those after `after`), and whose terminal refuses `refusals` sends first. */
function layer(o: { codes: string[]; events?: Record<string, unknown>[]; refusals?: number }) {
  const asked: [string, Record<string, unknown>][] = [];
  let look = 0;
  let refusals = o.refusals ?? 0;
  const agents: AgentCalls = {
    call: async (op: string, args: Record<string, unknown> = {}) => {
      asked.push([op, args]);
      if (op === "session") return { session_id: args.agent };
      if (op === "agent_now") return { code: o.codes[Math.min(look++, o.codes.length - 1)], as_of: 40 };
      if (op === "app_events")
        return (o.events ?? []).filter(
          (e) => Number(e.row) > Number(args.after) && (args.types as string[]).includes(String(e.type)),
        );
      if (op === "send") {
        if (refusals-- > 0) throw Object.assign(new Error("its box holds text"), { details: { box: "holds" } });
        return { queued: false };
      }
      return null;
    },
    feed: async () => ({}) as never,
  };
  return { agents, asked, messenger: new Messenger(agents, {} as never, () => ({}) as never) };
}

const followed: Followed = {
  gatherer: "g",
  channel: "c1",
  text: NOTE,
  sender: "executor",
  said: SAID,
  cid: "note-1",
  asOf: 40,
};
const note = (row: number, cid = "note-1") => ({ row, type: "context_stream", payload: { text: NOTE, cid } });
const call = (row: number) => ({ row, type: "model_call", payload: {} });

describe("note_follow.ts: an executor's note followed to its agent's turn's end", () => {
  it("says a note is carried by a model call stored after it, not one before; not yet stored, null", async () => {
    assert.equal(await carried(layer({ codes: [], events: [call(41), note(42), call(43)] }).agents, followed), true);
    assert.equal(await carried(layer({ codes: [], events: [call(41), note(42)] }).agents, followed), false);
    assert.equal(
      await carried(layer({ codes: [], events: [note(42, "note-other"), call(43)] }).agents, followed),
      null,
    );
    const { agents, asked } = layer({ codes: [], events: [] });
    await carried(agents, followed);
    assert.deepEqual(asked[0], [
      "app_events",
      { group: "g", types: ["context_stream", "model_call"], after: 40, agent: "c1", limit: 500 },
    ]);
  });

  it("sends it, its cid with it, where the turn it came in ended with no call after it -- the race", async () => {
    const { agents, asked, messenger } = layer({ codes: ["running", "running", "idle"], events: [call(41), note(42)] });
    assert.equal(await followNote(agents, messenger, followed, { every: 1 }), "sent");
    const sent = asked.filter(([op]) => op === "send").map(([, a]) => a);
    assert.deepEqual(sent, [
      { agent: "c1", text: NOTE, sender: "executor", said: SAID, group: null, fullscreen: null, cid: "note-1" },
    ]);
  });

  it("sends nothing where a call after it carried it, whether its turn runs on or is over", async () => {
    for (const codes of [["idle"], ["running"]]) {
      const { agents, asked, messenger } = layer({ codes, events: [note(42), call(43)] });
      assert.equal(await followNote(agents, messenger, followed, { every: 1, most: 2000 }), "carried");
      assert.ok(!asked.some(([op]) => op === "send"), codes.join());
    }
  });

  it("tries a refused wake again, lets go of an agent closed or failed, and stops with the platform", async () => {
    const busy = layer({ codes: ["idle"], events: [note(42)], refusals: 2 });
    assert.equal(await followNote(busy.agents, busy.messenger, followed, { every: 1 }), "sent");
    assert.equal(busy.asked.filter(([op]) => op === "send").length, 3);
    for (const code of ["closed", "failed"]) {
      const gone = layer({ codes: ["running", code], events: [note(42)] });
      assert.equal(await followNote(gone.agents, gone.messenger, followed, { every: 1 }), "gone");
      assert.ok(!gone.asked.some(([op]) => op === "send"));
    }
    const stop = new AbortController();
    const runs = layer({ codes: ["running"], events: [note(42)] });
    const ended = followNote(runs.agents, runs.messenger, followed, { every: 5, signal: stop.signal });
    stop.abort();
    assert.equal(await ended, "left");
    const late = layer({ codes: ["idle"], events: [] }); // (its note never stored: left, not sent)
    assert.equal(await followNote(late.agents, late.messenger, followed, { every: 1 }), "left");
  });

  it("is what the host does with a note to an agent at work: kept with a cid, and sent with it once the turn ends", async () => {
    const MANIFEST = parseManifest(
      parseToml(fs.readFileSync(path.join(ROOT, "apps", "executor", "app.toml"), "utf8")) as Record<string, unknown>,
    );
    const i = { id: "e1e1e1e1e1e1e1e1", app: "executor", gatherer: "g", folder: "/w", title: "", data: {}, name: "" };
    const written: Record<string, unknown>[] = [];
    const events: Record<string, unknown>[] = [call(41)];
    const { agents, asked } = layer({ codes: ["running", "running", "running", "idle"], events });
    const host = new Apps({
      home: new Home(fs.mkdtempSync(path.join(TMP, "gx-follow-"))),
      clock: new Clock(),
      installed: {
        found: () => ({ apps: new Map([["executor", MANIFEST]]), broken: new Map() }),
        firstParty: () => true,
        origin: () => "path",
      },
      agents,
      log: { call: async () => ({ rows: [] }), feed: async () => ({}) as never },
      store: new Store(path.join(fs.mkdtempSync(path.join(TMP, "gx-follow-db-")), "lighthouse.db"), open),
      serve: async () => null,
      callsServed: () => [],
      origin: () => null,
    });
    host.places = { get: () => i, agentsOf: () => ["c1"] } as unknown as AppPlaces;
    host.notes.every = 1;
    host.write = (_g, _props, got) => {
      written.push(...got); // (the log: stored after the call that was running)
      for (const e of got) events.push({ row: 42, type: e.type, payload: e.payload });
    };
    const outcome = new Promise((done) => (host.notes.followed = done));
    const payload = { stream: "Executor", author: "executor", text: NOTE, said: SAID };
    await host.insert("executor", i, [{ type: "context_stream", payload }], "c1");
    assert.equal(await outcome, "sent");
    const cid = (written[0].payload as Record<string, unknown>).cid;
    assert.ok(typeof cid === "string" && cid.startsWith("note-"));
    const sent = asked.filter(([op]) => op === "send").map(([, a]) => a);
    assert.deepEqual(sent, [
      { agent: "c1", text: NOTE, sender: "executor", said: SAID, group: null, fullscreen: null, cid },
    ]);
    await host.close();
  });
});

/** (1.12) An app, not an executor, whose notes of kind "watch_met" wake its agent and whose "did" notes don't. */
const WATCHER = `name = "watcher"
label = "Watcher"
version = "1"
lighthouse = "1.12"
[[messages]]
kind = "watch_met"
shape = "notice"
wakes = true
[[messages]]
kind = "did"
shape = "notice"
[capabilities]
context = true
message_agents = true
`;
const MET = "(From the Browser: watch met) w1, you tick I agree, is met.";
const MET_SAID = { kind: "watch_met", fields: { says: "you tick I agree" }, by_user: false };

/** The host with the app of `toml` installed, its instance attached to c1, over `layer`'s agent layer: what it writes
 * kept, and put in the agent layer's log as rows `row()` says. */
function hosted(toml: string, l: ReturnType<typeof layer>, events: Record<string, unknown>[], row: () => number) {
  const manifest = parseManifest(parseToml(toml) as Record<string, unknown>);
  const i = { id: "a1a1a1a1a1a1a1a1", app: manifest.name, gatherer: "g", folder: "/w", title: "", data: {}, name: "" };
  const written: Record<string, unknown>[] = [];
  const host = new Apps({
    home: new Home(fs.mkdtempSync(path.join(TMP, "gx-wakes-"))),
    clock: new Clock(),
    installed: {
      found: () => ({ apps: new Map([[manifest.name, manifest]]), broken: new Map() }),
      firstParty: () => false,
      origin: () => "path",
    },
    agents: l.agents,
    log: { call: async () => ({ rows: [] }), feed: async () => ({}) as never },
    store: new Store(path.join(fs.mkdtempSync(path.join(TMP, "gx-wakes-db-")), "lighthouse.db"), open),
    serve: async () => null,
    callsServed: () => [],
    origin: () => null,
  });
  host.places = { get: () => i, agentsOf: () => ["c1"] } as unknown as AppPlaces;
  host.notes.every = 1;
  host.write = (_g, _props, got) => {
    written.push(...got);
    for (const e of got) events.push({ row: row(), type: e.type, payload: e.payload });
  };
  const note = (text: string, said: Record<string, unknown>) => ({
    type: "context_stream",
    payload: { stream: "Watcher", author: "the user", text, said },
  });
  return { host, i, written, note, sent: () => l.asked.filter(([op]) => op === "send").map(([, a]) => a) };
}

describe("apps.ts, note_follow.ts (1.12): an app's note of a kind that `wakes`, as an executor's", () => {
  const DID = { kind: "did", fields: { what: "the user clicked a link" }, by_user: false };

  it("wakes an agent whose turn is over with it, the app its sender; its other notes are only notes", async () => {
    const events: Record<string, unknown>[] = [];
    const l = layer({ codes: ["idle"], events });
    const { host, i, written, note, sent } = hosted(WATCHER, l, events, () => 50);
    await host.insert("watcher", i, [note("the user clicked a link", DID), note(MET, MET_SAID)], "c1");
    assert.deepEqual(sent(), [
      { agent: "c1", text: MET, sender: "watcher", said: MET_SAID, group: null, fullscreen: null },
    ]);
    assert.deepEqual(
      written.map((e) => (e.payload as Record<string, unknown>).said),
      [DID],
      "the woken note not kept as a note too; the other one kept",
    );
    await host.insert("watcher", i, [note("the user typed into a field", DID)], "c1");
    assert.equal(sent().length, 1, "a note of a kind that doesn't wake never sent");
    await host.close();
  });

  it("is carried by the next call of an agent at work, and never sent", async () => {
    const events: Record<string, unknown>[] = [];
    const l = layer({ codes: ["running", "running", "idle"], events });
    let next = 50;
    const { host, i, written, note, sent } = hosted(WATCHER, l, events, () => next++);
    const outcome = new Promise((done) => (host.notes.followed = done));
    await host.insert("watcher", i, [note(MET, MET_SAID)], "c1");
    events.push(call(60)); // its next model call, after the note: carries it
    assert.equal(await outcome, "carried");
    assert.deepEqual(sent(), []);
    assert.ok(String((written[0].payload as Record<string, unknown>).cid).startsWith("note-"));
    await host.close();
  });

  it("stored as the last call of an agent at work ran, is sent once that turn is over -- once, with its cid", async () => {
    const events: Record<string, unknown>[] = [call(41)];
    const l = layer({ codes: ["running", "running", "running", "idle", "idle", "idle"], events });
    const { host, i, written, note, sent } = hosted(WATCHER, l, events, () => 42);
    const outcome = new Promise((done) => (host.notes.followed = done));
    await host.insert("watcher", i, [note(MET, MET_SAID)], "c1");
    assert.equal(await outcome, "sent");
    await new Promise((r) => setTimeout(r, 30)); // (no look after it is sent: never sent twice)
    const cid = (written[0].payload as Record<string, unknown>).cid;
    assert.deepEqual(sent(), [
      { agent: "c1", text: MET, sender: "watcher", said: MET_SAID, group: null, fullscreen: null, cid },
    ]);
    await host.close();
  });

  it("never wakes, nor opens again, an agent the user closed: a note it reads only if it is opened again", async () => {
    const events: Record<string, unknown>[] = [];
    const l = layer({ codes: ["closed"], events });
    const { host, i, written, note, sent } = hosted(WATCHER, l, events, () => 50);
    let followed = false;
    host.notes.followed = () => (followed = true);
    await host.insert("watcher", i, [note(MET, MET_SAID)], "c1");
    await new Promise((r) => setTimeout(r, 30));
    assert.deepEqual(sent(), [], "nothing typed into it: its terminal never opened");
    assert.equal(followed, false, "not followed either");
    assert.deepEqual(
      written.map((e) => (e.payload as Record<string, unknown>).said),
      [MET_SAID],
    );
    assert.equal((written[0].payload as Record<string, unknown>).cid, undefined);
    await host.close();
  });

  it("starts no turn over a question or permission the agent waits on: carried by the call after its answer", async () => {
    const events: Record<string, unknown>[] = [];
    const l = layer({ codes: ["asking", "asking", "asking", "running", "running", "idle"], events });
    let next = 50;
    const { host, i, note, sent } = hosted(WATCHER, l, events, () => next++);
    const outcome = new Promise((done) => (host.notes.followed = done));
    await host.insert("watcher", i, [note(MET, MET_SAID)], "c1");
    assert.deepEqual(sent(), [], "asking: not typed over its question");
    events.push(call(60)); // answered, its turn goes on: its next call carries the note
    assert.equal(await outcome, "carried");
    assert.deepEqual(sent(), []);
    await host.close();
  });

  it("is refused in a manifest of an app that may not message its agents, in either reader", () => {
    const without = WATCHER.replace("message_agents = true\n", "");
    assert.throws(
      () => parseManifest(parseToml(without) as Record<string, unknown>),
      (err: Error) => err.message === `app.toml: messages[0].wakes: ${WAKES_NEED}`,
    );
    assert.equal(waking(parseManifest(parseToml(WATCHER) as Record<string, unknown>), { type: "model_call" }), false);
  });
});
