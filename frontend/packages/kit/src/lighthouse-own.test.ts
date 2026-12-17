// The panel kit's own calls, over the definition's (lighthouse.js's "THE KIT'S OWN"): its backend asked for its own
// instance (lighthouse.request), a stream of frames read (lighthouse.stream), the URL of a route for what the page loads by
// itself (lighthouse.url), what this platform serves here (lighthouse.has), an agent told (lighthouse.agents.tell), events
// followed through its connection's reopening (lighthouse.events.on).
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { frame, sent, tick, type Fn, type Frame, type Obj } from "./in-frame";

describe("the kit's own: requests, frames, url, has, tell, events.on", () => {
  let f: Frame;
  let g: Obj & { request: Fn; stream: Fn; has: (n: string) => boolean; url: (p: string, q?: object) => string };
  let fetched: { url: string; init: RequestInit }[];
  const answer = (r: (url: string, init: RequestInit) => Response) => {
    fetched = [];
    globalThis.fetch = (async (url: string, init: RequestInit) => {
      fetched.push({ url, init });
      return r(url, init);
    }) as typeof fetch;
  };
  const realFetch = globalThis.fetch;
  afterEach(() => {
    globalThis.fetch = realFetch;
  });
  beforeEach(async () => {
    f = frame();
    f.socketCalls = ["agents.send", "events.subscribe", "ui.on_message"];
    g = (await f.Lighthouse.connect()) as typeof g;
  });

  it("asks its backend for its own instance, its panel named, JSON in and out", async () => {
    answer(() => new Response(JSON.stringify({ n: "3" }), { headers: { "Content-Type": "application/json" } }));
    expect(await g.request("notes/3", { text: "milk" }, { query: { x: 1, none: null } })).toEqual({ n: "3" });
    const [{ url, init }] = fetched;
    expect(url).toBe("/api/notes/3?x=1&gatherer=g&instance=i1");
    expect(init.method).toBe("POST");
    expect(init.body).toBe('{"text":"milk"}');
    expect(init.headers).toMatchObject({ "X-Lighthouse-Panel": "k1", "Content-Type": "application/json" });
    await g.request("count?all=1");
    expect(fetched[1].url).toBe("/api/count?all=1&gatherer=g&instance=i1");
    expect(fetched[1].init.method).toBe("GET");
  });

  it("sends bytes as they are, a Blob's type theirs: what a raw route takes", async () => {
    answer(() => new Response(JSON.stringify({ file: "a.png" }), { headers: { "Content-Type": "application/json" } }));
    const picture = new Blob([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], { type: "image/png" });
    expect(await g.request("image", picture)).toEqual({ file: "a.png" });
    expect(fetched[0].init.method).toBe("POST");
    expect(fetched[0].init.body).toBe(picture);
    expect(fetched[0].init.headers).toMatchObject({ "Content-Type": "image/png", "X-Lighthouse-Panel": "k1" });
    const raw = new Uint8Array([1, 2, 3]);
    await g.request("upload", raw, { query: { name: "x.bin" }, keepalive: true });
    expect(fetched[1].url).toBe("/api/upload?name=x.bin&gatherer=g&instance=i1");
    expect(fetched[1].init.body).toBe(raw);
    expect(fetched[1].init.headers).toMatchObject({ "Content-Type": "application/octet-stream" });
    expect(fetched[1].init.keepalive).toBe(true);
    await g.request("upload", new Blob(["text"]), { headers: { "content-type": "text/plain" } });
    expect(fetched[2].init.headers).toEqual({ "X-Lighthouse-Panel": "k1", "content-type": "text/plain" });
  });

  it("rejects with the backend's kind and message, and a status's kind where it names none", async () => {
    answer(
      () =>
        new Response(JSON.stringify({ error: "busy", message: "later" }), {
          status: 409,
          headers: { "Content-Type": "application/json" },
        }),
    );
    await expect(g.request("x")).rejects.toMatchObject({ kind: "busy", message: "later", status: 409 });
    answer(
      () =>
        new Response(JSON.stringify({ error: "no such file" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        }),
    );
    await expect(g.request("x")).rejects.toMatchObject({ kind: "not_found", message: "no such file" });
  });

  it("reads a stream of frames as they come, a frame split across pieces", async () => {
    const frame1 = (head: object, data: number[] | null) => {
      const h = new TextEncoder().encode(JSON.stringify(head));
      const out = new Uint8Array(8 + h.length + (data ? data.length : 0));
      const v = new DataView(out.buffer);
      v.setUint32(0, h.length);
      v.setUint32(4, data ? data.length : 0xffffffff);
      out.set(h, 8);
      if (data) out.set(data, 8 + h.length);
      return out;
    };
    const all = new Uint8Array([...frame1({ n: 0 }, [1, 2]), ...frame1({ done: true }, null)]);
    answer(
      () =>
        new Response(
          new ReadableStream({
            start(c) {
              c.enqueue(all.slice(0, 5));
              c.enqueue(all.slice(5, 13));
              c.enqueue(all.slice(13));
              c.close();
            },
          }),
        ),
    );
    const got: unknown[] = [];
    for await (const item of g.stream("frames", { n: 2 }) as AsyncIterable<unknown>) got.push(item);
    expect(got).toEqual([
      { head: { n: 0 }, data: new Uint8Array([1, 2]) },
      { head: { done: true }, data: null },
    ]);
    expect(fetched[0].url).toBe("/api/frames?n=2&gatherer=g&instance=i1");
    expect(fetched[0].init.headers).toMatchObject({ "X-Lighthouse-Panel": "k1" });
  });

  it("reads them over its own connection where that carries them (requests.stream): no request of its own", async () => {
    const h = frame();
    h.socketCalls = ["requests.stream", "ui.on_message"];
    const own = (await h.Lighthouse.connect()) as typeof g;
    answer(() => new Response("", { status: 500 }));
    const got: unknown[] = [];
    const s = own.stream("/frames", { n: 2, none: null }) as unknown as AsyncIterable<unknown>;
    const it = s[Symbol.asyncIterator]();
    await tick();
    const [asked] = sent(h, "requests.stream");
    expect(asked.args).toEqual({ path: "frames", query: { n: 2 } });
    h.tell({ stream: asked.id, item: { head: { n: 0 }, data: { $bytes: [0, 2] } } }, new Uint8Array([1, 2]));
    h.tell({ stream: asked.id, item: { head: { done: true }, data: null } });
    h.tell({ stream: asked.id, end: true });
    for (let next = await it.next(); !next.done; next = await it.next()) got.push(next.value);
    expect(got).toEqual([
      { head: { n: 0 }, data: new Uint8Array([1, 2]) },
      { head: { done: true }, data: null },
    ]);
    expect(fetched).toEqual([]);
  });

  it("gives the URL of a route for its own instance, as a request asks it: what an <img> or a link loads", async () => {
    expect(g.url("file/a b.png")).toBe("/api/file/a b.png?gatherer=g&instance=i1");
    expect(g.url("file", { id: "F 1", v: "thumb", dl: undefined, none: null })).toBe(
      "/api/file?id=F+1&v=thumb&gatherer=g&instance=i1",
    );
    expect(g.url("/api/export?dl=1")).toBe("/api/export?dl=1&gatherer=g&instance=i1"); // (its own query kept)
    answer(() => new Response("null", { headers: { "Content-Type": "application/json" } }));
    await g.request("file", undefined, { query: { id: "F 1", v: "thumb" } });
    expect(fetched[0].url).toBe(g.url("file", { id: "F 1", v: "thumb" })); // the same form as lighthouse.request's
  });

  it("says which calls this platform serves here: its connection's, and the page's ui", async () => {
    expect(g.has("agents.send")).toBe(true);
    expect(g.has("agents.interrupt")).toBe(false); // (not in this connection's hello)
    expect(g.has("ui.theme")).toBe(true); // a page from before it said: each ui call but the desktop app's
    expect(g.has("ui.native_place")).toBe(false);
    expect(g.has("ui.spelling_check")).toBe(true);
    const h = frame();
    const hello = h.answers._hello;
    h.answers._hello = (a) => ({ ...(hello(a) as object), calls: ["ui.theme", "ui.native_place"] });
    const k = (await h.Lighthouse.connect()) as typeof g;
    expect([k.has("ui.native_place"), k.has("ui.spelling_check"), k.has("ui.focus")]).toEqual([true, false, false]);
    // by the object's camelCase names too
    expect([k.has("ui.nativePlace"), k.has("ui.spellingCheck"), k.has("ui.onMessage")]).toEqual([true, false, false]);
    expect([g.has("ui.spellingCheck"), g.has("ui.onMessage"), g.has("agents.send")]).toEqual([true, true, true]);
  });

  it("tells an agent (`agent`, or `channel` as it was named before), or each attached one, from the app's own stream", async () => {
    f.served["agents.attached"] = () => ["c1", "c2"];
    await (g.agents.tell as Fn)("added a note", { author: "the user" });
    await (g.agents.tell as Fn)("only you", { agent: "c2", source: "Notes · todo" });
    expect(sent(f, "events.insert").map((m) => m.args)).toEqual([
      {
        events: [{ type: "context_stream", payload: { stream: "Notes", author: "the user", text: "added a note" } }],
        channel: "c1",
      },
      {
        events: [{ type: "context_stream", payload: { stream: "Notes", author: "the user", text: "added a note" } }],
        channel: "c2",
      },
      {
        events: [
          { type: "context_stream", payload: { stream: "Notes · todo", author: "Notes · todo", text: "only you" } },
        ],
        channel: "c2",
      },
    ]);
    await (g.agents.tell as Fn)("at its time", { channel: "c1", timestamp: 1700000000.5, id: "notes:7:c1" });
    expect(sent(f, "events.insert").at(-1)!.args).toEqual({
      events: [
        {
          type: "context_stream",
          payload: { stream: "Notes", author: "Notes", text: "at its time", timestamp: 1700000000.5 },
          id: "notes:7:c1",
        },
      ],
      channel: "c1",
    });
    // refused before anything is sent: two agents, or an `agent` that is no agent's id (never "each attached one")
    const told = sent(f, "events.insert").length;
    await expect((g.agents.tell as Fn)("whose?", { agent: "c1", channel: "c2" })).rejects.toThrow(
      "agent and channel name different agents",
    );
    await expect((g.agents.tell as Fn)("nobody", { agent: "" })).rejects.toThrow("agent: an agent's id");
    await expect((g.agents.tell as Fn)("nobody", { agent: "", channel: "c1" })).rejects.toThrow("agent: an agent's id");
    expect(sent(f, "events.insert").length).toBe(told);
    await (g.agents.tell as Fn)("as before", { channel: "" }); // (`channel` alone, empty: each attached one, as before)
    expect(
      sent(f, "events.insert")
        .slice(told)
        .map((m) => m.args?.channel),
    ).toEqual(["c1", "c2"]);
  });

  it("follows one agent's events by `agent`, or `channel`; refuses before subscribing an agent that is none", async () => {
    for (const o of [{ agent: "" }, { agent: "c1", channel: "c2" }, { agent: 7 }])
      expect(() => (g.events.on as Fn)(["notes.x"], () => {}, o)).toThrow(/agent/);
    await tick();
    expect(sent(f, "events.subscribe")).toEqual([]);
    for (const o of [{ agent: "c1" }, { channel: "c1" }, { agent: "c1", channel: "c1" }])
      ((g.events.on as Fn)(["notes.x"], () => {}, o) as { close(): void }).close();
    await tick();
    expect(sent(f, "events.subscribe").map((m) => m.args)).toEqual(
      Array(3).fill({ types: ["notes.x"], after: 0, channel: "c1" }),
    );
  });

  it("follows events, its place kept, subscribed again once its connection opens again", async () => {
    const got: number[] = [];
    const on = (g.events.on as Fn)(["notes.x"], (e: { row_id: number }) => got.push(e.row_id), { after: 2 }) as {
      position: number;
      close(): void;
    };
    await tick();
    const first = sent(f, "events.subscribe")[0];
    expect(first.args).toEqual({ types: ["notes.x"], after: 2 });
    f.tell({ stream: first.id, item: { row_id: 3 } });
    f.tell({ stream: first.id, item: { row_id: 3 } }); // twice: once
    f.tell({ stream: first.id, item: { row_id: 5 } });
    expect(got).toEqual([3, 5]);
    expect(on.position).toBe(5);
    f.drop(); // the platform restarted: its connection opened again a second later
    await new Promise((r) => setTimeout(r, 1300));
    const again = sent(f, "events.subscribe").at(-1)!;
    expect(again.args).toEqual({ types: ["notes.x"], after: 5 });
    f.tell({ stream: again.id, item: { row_id: 6 } });
    expect(got).toEqual([3, 5, 6]);
    on.close();
    expect(f.sent.at(-1)).toEqual({ cancel: again.id });
  });
});
