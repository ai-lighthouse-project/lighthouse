// The reattach hello (DESIGN.md, step 23, 6; the interface's README, "The wire"): the platform attaching an app's
// process again mid-session -- what the app waited for fails ("gone"), its streams end both ways, nothing it was still
// to send for the attachment before goes out after its hello again, and its handlers and state serve on.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { PassThrough } from "node:stream";
import type { Message } from "@lighthouse/protocol";
import { connectOver } from "./app.ts";
import { PROTOCOL } from "./calls.gen.ts";
import type { Lighthouse, LighthouseEvent } from "./index.ts";
import { FakeLighthouse, manifestOf } from "./testing.ts";
import { encode, LineReader } from "./wire.ts";

const MANIFEST = manifestOf({
  name: "probe",
  label: "Probe",
  events: [{ name: "probe.kept" }],
  tools: [{ name: "keep" }],
});
const until = async (test: () => boolean, ms = 5000) => {
  const end = Date.now() + ms;
  while (!test()) {
    if (Date.now() > end) throw new Error("not within the time");
    await new Promise((r) => setTimeout(r, 10));
  }
};
const kindOf = (e: unknown) => (e as { kind?: string }).kind;

/** The platform played by hand over a pair of pipes: each message written, each the app sends read back -- or none
 * within a time (what a test of what the app must not send needs). */
class RawPlatform {
  readonly toApp = new PassThrough();
  readonly fromApp = new PassThrough();
  readonly #got: Message[] = [];
  readonly #reader = new LineReader();
  constructor() {
    this.fromApp.on("data", (chunk: Uint8Array) => this.#got.push(...this.#reader.push(chunk)));
  }
  send(m: Message): void {
    this.toApp.write(encode(m));
  }
  async next(ms = 5000): Promise<Message | null> {
    const end = Date.now() + ms;
    while (!this.#got.length && Date.now() < end) await new Promise((r) => setTimeout(r, 5));
    return this.#got.shift() ?? null;
  }
}

describe("a reattach, on the wire", () => {
  it("says it takes one, then says hello again before anything else, a late answer of the attachment before dropped", async () => {
    const p = new RawPlatform();
    let release: () => void = () => {};
    const held = new Promise<void>((r) => (release = r));
    let began = false;
    const connecting = connectOver(p.toApp, p.fromApp, "t");
    const first = await p.next();
    assert.deepEqual(first, {
      hello: { protocol: PROTOCOL, app: "t", library: (first!.hello as Message).library, reattach: true },
    });
    p.send({ hello: { protocol: PROTOCOL, calls: ["a"] } });
    const session = await connecting;
    const g: Lighthouse = session.lighthouse;
    g.tools.handle("slow", async () => {
      began = true;
      await held;
      return "late";
    });
    g.tools.handle("fast", () => "fast");
    void g.run();
    const instance = { id: "i1", gatherer: "g" };
    p.send({ id: 2, call: "tool", args: { tool: "slow", instance, args: {} } });
    await until(() => began);
    p.send({ hello: { protocol: PROTOCOL, calls: ["a", "b"], reattach: true } });
    assert.deepEqual(await p.next(), { hello: (first as { hello: Message }).hello });
    release(); // its answer now: for an attachment gone
    p.send({ id: 2, call: "tool", args: { tool: "fast", instance, args: {} } }); // (a new stream's ids: from 2 again)
    const reply = (await p.next()) as { reply: number; value: { content: { text: string }[] } };
    assert.equal(reply.reply, 2);
    assert.equal(reply.value.content[0].text, "fast");
    assert.equal(await p.next(300), null); // "late" never sent
    assert.ok(g.has("b")); // what the new hello serves
    assert.equal(session.attachments, 2);
    p.toApp.end();
  });

  it("refuses another major on a reattach, and ends", async () => {
    const p = new RawPlatform();
    const connecting = connectOver(p.toApp, p.fromApp, "t");
    await p.next();
    p.send({ hello: { protocol: PROTOCOL, calls: [] } });
    const session = await connecting;
    void session.lighthouse.run();
    p.send({ hello: { protocol: "99.0", calls: [], reattach: true } });
    const again = (await p.next()) as { hello: { refused?: string } };
    assert.match(String(again.hello.refused), /99\.0/);
    await session.pipe.closed;
  });
});

describe("a reattach, on the fake Lighthouse", () => {
  function setup(lighthouse: Lighthouse, seen: { kept: string[]; links: string[] }) {
    lighthouse.tools.handle("keep", async (here, args) => {
      await here.events.insert([{ type: "probe.kept", payload: { text: args.text } }]);
      return `kept: ${String(args.text)}`;
    });
    lighthouse.native.onLink((link) => (text) => {
      if (text === null) seen.links.push("ended");
      else link.send(`echo: ${text}`);
    });
  }

  it("fails a call waiting, and its handlers answer on with what the new hello serves", async () => {
    const seen = { kept: [] as string[], links: [] as string[] };
    const fake = await FakeLighthouse.start((g) => setup(g, seen), { manifest: MANIFEST });
    const inst = await fake.open();
    const platform = fake.platform as unknown as Record<string, unknown>;
    const real = platform._events_read;
    let asked = false;
    platform._events_read = () => {
      asked = true;
      return new Promise(() => {}); // the platform never answering it, on that attachment
    };
    const here = fake.lighthouse.at(inst);
    const waiting = here.events.read(["probe.kept"]);
    await until(() => asked);
    const again = await fake.reattach(["events.read", "events.insert", "instances.list"]);
    assert.equal(again.reattach, true);
    await assert.rejects(waiting, (e) => kindOf(e) === "gone");
    platform._events_read = real;
    assert.equal(await fake.text(inst, "keep", { text: "milk" }, "c1"), "kept: milk");
    assert.ok(fake.lighthouse.has("events.read") && !fake.lighthouse.has("agents.interrupt"));
    await fake.close();
  });

  it("ends its streams both ways, and a follower subscribes again from where it was", async () => {
    const seen = { kept: [] as string[], links: [] as string[] };
    const fake = await FakeLighthouse.start((g) => setup(g, seen), { manifest: MANIFEST });
    const inst = await fake.open();
    const here = fake.lighthouse.at(inst);
    here.events.on(["probe.kept"], (_h, e: LighthouseEvent) => void seen.kept.push(String(e.payload.text)));
    const sub = here.events.subscribe(["probe.kept"]);
    const subItems = sub[Symbol.asyncIterator]();
    await fake.text(inst, "keep", { text: "a" });
    assert.equal(((await subItems.next()).value as LighthouseEvent).payload.text, "a");
    await until(() => seen.kept.length === 1);
    const link = await fake.native(); // a stream the app answers, both ways
    const back: unknown[] = [];
    link.items.on((t) => back.push(t));
    link.send("ping");
    await until(() => back.length === 1);
    await fake.reattach();
    await assert.rejects(subItems.next(), (e) => kindOf(e) === "gone"); // the one it was answered with
    await until(() => seen.links.includes("ended")); // the one it was answering
    await fake.text(inst, "keep", { text: "b" });
    await until(() => seen.kept.join() === "a,b"); // the follower, subscribed again
    await fake.close();
  });
});
