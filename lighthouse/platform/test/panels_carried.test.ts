// (Step 43, I5b-2) Another Lighthouse instance's panel and routes carried to its owner (apps/panels_carried.ts): two
// instances' platforms wired back to back -- what one asks through the router answered by the other's `routed` -- a
// page's panel socket on b of a's instance bridged to a connection a opens for it, each side's frames in order and its
// bytes beside them, either end closing the other; the owner down, the socket closed to be tried again; a route of a's
// instance answered by a -- its body, a file's bytes, a stream's pieces pulled in order.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { Lighthouses, type Lighthouse } from "../src/apps/lighthouses.ts";
import { PanelsThere, TRY_AGAIN } from "../src/apps/panels_carried.ts";
import type { Bound, Connection, Transport } from "../src/interfaces/dispatch.ts";
import type { AppApiRequest, Res } from "../src/interfaces/http.ts";

const A: Lighthouse = { id: "ia", name: "a", home: "/h/a", machine: "m1", up: true };
const B: Lighthouse = { id: "ib", name: "b", home: "/h/b", machine: "m1", up: true };
const inst: Bound = { id: "0123456789abcdef", gatherer: "g" } as Bound;
const tick = () => new Promise((ok) => setTimeout(ok, 5));
async function until(test: () => boolean, ms = 2000) {
  const end = Date.now() + ms;
  while (!test() && Date.now() < end) await tick();
  return test();
}

/** Two instances' Lighthouses, back to back: `down` cuts a off (its asks and b's of it refused, as the router would). */
async function pair() {
  const by: Record<string, Lighthouses> = {};
  const state = { down: false };
  const make = (me: Lighthouse) =>
    new Lighthouses(
      {
        call: async (op: string, args: Record<string, unknown> = {}) => {
          if (op === "lighthouse_instances") return { own: me.id, first: "ia", split: true, instances: [A, B] };
          if (op !== "route") return null;
          if (state.down && (me.id === "ia" || args.to === "ia"))
            throw Object.assign(new Error("the Lighthouse instance a is not connected"), { kind: "refused" });
          return by[String(args.to)].routed(me.id, String(args.op), (args.args ?? {}) as Record<string, unknown>);
        },
        feed: async () => {
          throw new Error("none");
        },
      },
      () => undefined,
    );
  by.ia = make(A);
  by.ib = make(B);
  await by.ia.read();
  await by.ib.read();
  by.ib.owned(inst.id, "ia");
  by.ia.owned(inst.id, "ia");
  return { a: by.ia, b: by.ib, state };
}

/** A transport that keeps what it was sent, and its close. */
const kept = () => {
  const sent: Record<string, unknown>[] = [];
  const t: Transport & { sent: typeof sent; code: number | null } = {
    sent,
    code: null,
    send: async (m) => void sent.push(m),
    close: (code) => void (t.code = code),
  };
  return t;
};

describe("apps/panels_carried.ts: another instance's panel carried to its owner", () => {
  it("bridges a page's panel socket to a connection its owner opens, in order both ways, bytes beside", async () => {
    const { a, b } = await pair();
    let owner: { t: Transport; got: Record<string, unknown>[]; ended: boolean } | null = null;
    new PanelsThere(
      a,
      (_app, _i, t) => {
        const c = { t, got: [] as Record<string, unknown>[], ended: false };
        owner = c;
        return { receive: (m) => void c.got.push(m), closed: () => void (c.ended = true) } as Connection;
      },
      () => null,
    );
    const onB = new PanelsThere(
      b,
      () => assert.fail("b's own made for a's instance"),
      () => null,
    );
    const page = kept();
    const bridge = onB.panel("probe", inst, page, "http://127.0.0.1:1", true) as Connection;
    assert.ok(bridge, "a bridge for a's instance");
    for (let n = 0; n < 20; n++) bridge.receive({ id: n, call: "x", args: { blob: new Uint8Array([n, 255]) } });
    assert.ok(await until(() => (owner?.got.length ?? 0) === 20));
    assert.deepEqual(
      owner!.got.map((m) => m.id),
      [...Array(20).keys()],
    );
    assert.deepEqual([...((owner!.got[7].args as Record<string, unknown>).blob as Uint8Array)], [7, 255]);
    for (let n = 0; n < 20; n++) void owner!.t.send({ reply: n, value: n });
    assert.ok(await until(() => page.sent.length === 20));
    assert.deepEqual(
      page.sent.map((m) => m.reply),
      [...Array(20).keys()],
    );
    owner!.t.close(4000);
    assert.ok(await until(() => page.code === 4000), "the owner's close, the page's");
    const page2 = kept();
    const bridge2 = onB.panel("probe", inst, page2, "o", false) as Connection;
    await until(() => owner !== null && owner.got.length === 0);
    bridge2.closed();
    assert.ok(await until(() => owner!.ended), "the page's close, the owner's");
  });

  it("closes the page's socket to be tried again while the owner is down; its own made here as before", async () => {
    const { b, state } = await pair();
    const onB = new PanelsThere(
      b,
      () => null,
      () => null,
    );
    state.down = true;
    const page = kept();
    onB.panel("probe", inst, page, "o", false);
    assert.ok(await until(() => page.code === TRY_AGAIN));
    b.owned("fedcba9876543210", "ib");
    assert.equal(onB.panel("probe", { id: "fedcba9876543210", gatherer: "g" } as Bound, kept(), "o", false), null);
  });

  it("asks the owner a route of its instance: its body, a file's bytes, a stream's pieces in order", async () => {
    const { a, b, state } = await pair();
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gx-pt-"));
    fs.writeFileSync(path.join(dir, "f.txt"), "file bytes");
    let dropped = false;
    const answer = async (r: AppApiRequest): Promise<Res> => {
      if (r.path.endsWith("file"))
        return {
          status: 200,
          headers: {},
          body: Buffer.alloc(0),
          file: { path: path.join(dir, "f.txt"), mediaType: "text/plain", filename: null, disposition: "inline" },
        };
      if (r.path.endsWith("stream"))
        return {
          status: 200,
          headers: { "content-type": "text/event-stream" },
          body: Buffer.alloc(0),
          stream: {
            pieces: (async function* () {
              for (const p of ["one", "two", "three"]) yield new Uint8Array(Buffer.from(p));
            })(),
            close: () => void (dropped = true),
          },
        };
      return { status: 201, headers: { "x-from": "a" }, body: Buffer.from(`a: ${r.body.toString()}`) };
    };
    new PanelsThere(
      a,
      () => null,
      () => answer,
    );
    const onB = new PanelsThere(
      b,
      () => null,
      () => null,
    );
    const here = async (): Promise<Res> => ({ status: 200, headers: {}, body: Buffer.from("b's own") });
    const api = onB.appApi(here);
    const req = (p: string, body = ""): AppApiRequest => ({
      app: "probe",
      method: "POST",
      path: `w/g/${inst.id}/${p}`,
      query: "",
      headers: {},
      body: Buffer.from(body),
      client: "127.0.0.1",
      port: 1,
    });
    const got = await api(req("x", "hi"));
    assert.deepEqual([got.status, got.headers["x-from"], got.body.toString()], [201, "a", "a: hi"]);
    assert.equal((await api(req("file"))).body.toString(), "file bytes");
    const s = await api(req("stream"));
    const pieces: string[] = [];
    for await (const p of s.stream!.pieces) pieces.push(Buffer.from(p).toString());
    assert.deepEqual(pieces, ["one", "two", "three"]);
    s.stream!.close?.();
    b.owned("bbbbbbbbbbbbbbbb", "ib"); // (b's own: answered on b, as before)
    assert.equal((await api({ ...req("x"), path: "w/g/bbbbbbbbbbbbbbbb/x" })).body.toString(), "b's own");
    state.down = true;
    const down = await api(req("x"));
    assert.equal(down.status, 503);
    assert.match(down.body.toString(), /probe runs on the Lighthouse instance a \(\/h\/a\), which is not running now/);
    void dropped;
  });
});
