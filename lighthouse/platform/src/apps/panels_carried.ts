// (Step 43, I5b-2) Another Lighthouse instance's app instance in this instance's page: its panel and its app's routes
// carried to the instance that owns it, through the server's router (lighthouses.ts's `ask`) -- no port listened on, none
// reached but an instance the server lists; its access checked there, as if the page were its own. Its panel's files are
// this platform's (the app installed here: an app not found here is not listed here).
//
//   new PanelsThere(g, local)       local: a panel's connection as this platform makes it (main.ts's), for one this
//                                   instance owns, asked by another (`serve`)
//     panel(app, instance, t, origin, here)   a connection for the page's panel socket of another's instance -- the bridge
//                                   to its owner -- or null: this instance's own (made here as before)
//     appApi(here)                  a route of an app's origin (/api/...) of another's instance asked of its owner; this
//                                   instance's own answered by `here`
//
// THE BRIDGE: the page's panel connects here, as to any panel; this platform asks the owner to open one of its own
// connections for it ("panel.open"), carries what the panel says ("panel.frames") and what the owner's connection says
// back ("panel.to"), each side's frames in order -- one ask at a time a connection, those that came meanwhile together --
// and either end closes the other ("panel.close", "panel.closed"). A message's bytes travel beside it (@lighthouse/protocol's
// pack). The owner not running, or gone: the panel's socket closed (1013, try again later); the panel kit connects again,
// and is answered once the owner runs again.
//
// A ROUTE (GET /api/... on the app's origin, its gatherer and instance named) is asked of the owner whole ("app.api") and
// its answer carried back: its body, a file's bytes (FILE_MOST at most), a stream's pieces pulled ("app.pull"; dropped
// with "app.drop").
import crypto from "node:crypto";
import fs from "node:fs";
import { pack, unpack } from "@lighthouse/protocol";
import type { Bound, Connection, Transport } from "../interfaces/dispatch.ts";
import type { AppApiRequest, Res } from "../interfaces/http.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { Lighthouses, type Lighthouse } from "./lighthouses.ts";
import { IN_PATH } from "./routes.ts";

export const FILE_MOST = 64 * 1024 * 1024; // the most of a file carried from the owner, bytes
export const PULL_WAIT = 20; // seconds a pull of a stream's pieces waits for one
export const TRY_AGAIN = 1013; // a panel's socket closed while its owner is not reachable

type Message = Record<string, unknown>;
type Wired = { v: unknown; b?: string };
/** A panel's connection as this platform makes one (main.ts's). */
export type LocalPanel = (app: string, instance: Bound, t: Transport, origin: string, here?: boolean) => Connection | null;

const wire = (m: Message): Wired => {
  const [v, b] = pack(m as never);
  return b && b.length ? { v, b: Buffer.from(b).toString("base64") } : { v };
};
const unwire = (w: Wired): Message =>
  unpack(w.v as never, w.b ? new Uint8Array(Buffer.from(w.b, "base64")) : new Uint8Array(0)) as Message;

/** What one side of a carried connection sends, in order: one ask at a time, those that came meanwhile together. */
class Pipe {
  private queue: Message[] = [];
  private busy = false;
  private readonly send: (frames: Wired[]) => Promise<unknown>;
  private readonly failed: (err: unknown) => void;

  constructor(send: (frames: Wired[]) => Promise<unknown>, failed: (err: unknown) => void) {
    this.send = send;
    this.failed = failed;
  }

  push(m: Message): void {
    this.queue.push(m);
    void this.flush();
  }

  /** what came before it was let go: sent now */
  async flush(): Promise<void> {
    if (this.busy || !this.queue.length) return;
    this.busy = true;
    const frames = this.queue.splice(0).map(wire);
    try {
      await this.send(frames);
    } catch (err) {
      this.queue = [];
      this.failed(err);
      return;
    } finally {
      this.busy = false;
    }
    if (this.queue.length) void this.flush();
  }
}

/** The page's side: its panel's socket, carried to the owner's connection. */
class Bridge implements Connection {
  readonly conn = crypto.randomBytes(8).toString("hex");
  private open = false;
  private ended = false;
  private early: Message[] = [];
  private readonly pipe: Pipe;
  private readonly g: Lighthouses;
  private readonly there: Lighthouse;
  private readonly t: Transport;
  private readonly bridges: Map<string, Bridge>;

  constructor(g: Lighthouses, there: Lighthouse, t: Transport, bridges: Map<string, Bridge>) {
    this.g = g;
    this.there = there;
    this.t = t;
    this.bridges = bridges;
    this.pipe = new Pipe(
      (frames) => this.g.ask(this.there.id, "panel.frames", { conn: this.conn, frames }),
      () => this.end(TRY_AGAIN),
    );
  }

  start(args: Record<string, unknown>): void {
    this.g.ask(this.there.id, "panel.open", { ...args, conn: this.conn }).then(
      () => {
        this.open = true;
        for (const m of this.early.splice(0)) this.pipe.push(m);
      },
      () => this.end(TRY_AGAIN),
    );
  }

  receive(message: Message): void {
    if (this.ended) return;
    if (this.open) this.pipe.push(message);
    else this.early.push(message);
  }

  closed(): void {
    if (this.ended) return;
    this.ended = true;
    this.bridges.delete(this.conn);
    void this.g.ask(this.there.id, "panel.close", { conn: this.conn }).catch(() => undefined);
  }

  /** what the owner's connection said, given the panel in order */
  async told(frames: Wired[]): Promise<void> {
    for (const f of frames) await this.t.send(unwire(f)).catch(() => undefined);
  }

  end(code: number): void {
    if (this.ended) return;
    this.ended = true;
    this.bridges.delete(this.conn);
    this.t.close(code);
  }
}

export class PanelsThere {
  private readonly bridges = new Map<string, Bridge>();
  /** the owner's side: each connection opened for another instance's page, by "<instance>:<conn>" */
  private readonly held = new Map<string, Connection>();
  private readonly streams = new Map<string, { it: AsyncIterator<Uint8Array>; close?: () => void }>();
  private readonly g: Lighthouses;

  constructor(g: Lighthouses, local: LocalPanel, api: () => ((r: AppApiRequest) => Promise<Res>) | null) {
    this.g = g;
    this.serve(local, api);
  }

  /** (module doc) The bridge for the page's panel of another's instance; null: this instance's own. */
  panel(app: string, instance: Bound | null, t: Transport, origin: string, here?: boolean): Connection | null {
    const there = instance ? this.g.elsewhere(instance.id) : null;
    if (!instance || !there) return null;
    const b = new Bridge(this.g, there, t, this.bridges);
    if (!this.g.list.some((x) => x.id === there.id)) {
      t.close(TRY_AGAIN); // (only an instance the server lists is reached)
      return b;
    }
    this.bridges.set(b.conn, b);
    b.start({ app, instance: { id: instance.id, gatherer: instance.gatherer }, origin, here: !!here });
    return b;
  }

  /** (module doc) A route of another's instance asked of its owner; this instance's own answered by `here`. */
  appApi(here: (r: AppApiRequest) => Promise<Res>): (r: AppApiRequest) => Promise<Res> {
    return async (r) => {
      const id = instanceOf(r);
      const there = id ? this.g.elsewhere(id) : null;
      if (!there) return here(r);
      let got: Record<string, unknown>;
      try {
        got = (await this.g.ask(there.id, "app.api", { ...r, body: r.body.toString("base64") }, 120)) as never;
      } catch (err) {
        const e = err as AppError;
        const text = e.kind === "unavailable" ? Lighthouses.notRunning(r.app, there) : e.message;
        return { status: e.status || 502, headers: { "content-type": "application/json" }, body: json({ error: text }) };
      }
      const res: Res = {
        status: Number(got.status),
        headers: (got.headers ?? {}) as Record<string, string>,
        body: Buffer.from(String(got.body ?? ""), "base64"),
      };
      if (typeof got.stream === "string") res.stream = this.pulled(there, got.stream);
      return res;
    };
  }

  /** A stream's pieces, pulled from the owner as they come; dropped there when the page lets it go. */
  private pulled(there: Lighthouse, sid: string): NonNullable<Res["stream"]> {
    const g = this.g;
    let over = false;
    return {
      pieces: (async function* () {
        while (!over) {
          const got = (await g.ask(there.id, "app.pull", { sid }, PULL_WAIT + 10)) as { pieces: string[]; done: boolean };
          for (const p of got.pieces) yield new Uint8Array(Buffer.from(p, "base64"));
          if (got.done) return;
        }
      })(),
      close: () => {
        over = true;
        void g.ask(there.id, "app.drop", { sid }).catch(() => undefined);
      },
    };
  }

  /** What another instance asks of this one: its page's panel of an instance owned here, its routes. */
  private serve(local: LocalPanel, api: () => ((r: AppApiRequest) => Promise<Res>) | null): void {
    const g = this.g;
    const key = (from: string, a: Record<string, unknown>) => `${from}:${String(a.conn ?? "")}`;
    g.serve("panel.open", (from, a) => {
      const inst = a.instance as Bound;
      if (!inst?.id || g.elsewhere(inst.id)) throw new AppError(`${String(inst?.id)}: not this Lighthouse instance's`, 409);
      const conn = String(a.conn ?? "");
      const pipe = new Pipe(
        (frames) => g.ask(from, "panel.to", { conn, frames }),
        () => this.held.get(`${from}:${conn}`)?.closed(),
      );
      const t: Transport = {
        send: (m) => (pipe.push(m), Promise.resolve()),
        close: (code) => {
          this.held.delete(`${from}:${conn}`);
          void g.ask(from, "panel.closed", { conn, code }).catch(() => undefined);
        },
      };
      const c = local(String(a.app ?? ""), inst, t, String(a.origin ?? ""), !!a.here);
      if (!c) throw new AppError(`${String(a.app)}: no panel of it here`, 404);
      this.held.set(key(from, a), c);
      return null;
    });
    g.serve("panel.frames", (from, a) => {
      const c = this.held.get(key(from, a));
      if (!c) throw new AppError("no such panel connection here", 404);
      for (const f of (a.frames ?? []) as Wired[]) c.receive(unwire(f));
      return null;
    });
    g.serve("panel.close", (from, a) => {
      const k = key(from, a);
      const c = this.held.get(k);
      this.held.delete(k);
      c?.closed();
      return null;
    });
    g.serve("panel.to", async (_from, a) => {
      const b = this.bridges.get(String(a.conn ?? ""));
      if (!b) throw new AppError("no such panel here", 404);
      await b.told((a.frames ?? []) as Wired[]);
      return null;
    });
    g.serve("panel.closed", (_from, a) => {
      this.bridges.get(String(a.conn ?? ""))?.end(Number(a.code) || 1000);
      return null;
    });
    g.serve("app.api", async (_from, a) => {
      const answer = api();
      if (!answer) throw new AppError("no app routes here", 501);
      const r = { ...(a as unknown as AppApiRequest), body: Buffer.from(String(a.body ?? ""), "base64") };
      const res = await answer(r);
      return this.carried(res);
    });
    g.serve("app.pull", async (_from, a) => {
      const s = this.streams.get(String(a.sid ?? ""));
      if (!s) return { pieces: [], done: true };
      const next = await Promise.race([
        s.it.next(),
        new Promise<null>((ok) => setTimeout(() => ok(null), PULL_WAIT * 1000).unref?.()),
      ]);
      if (next === null) return { pieces: [], done: false };
      if (next.done) {
        this.streams.delete(String(a.sid));
        return { pieces: [], done: true };
      }
      return { pieces: [Buffer.from(next.value).toString("base64")], done: false };
    });
    g.serve("app.drop", (_from, a) => {
      const s = this.streams.get(String(a.sid ?? ""));
      this.streams.delete(String(a.sid ?? ""));
      s?.close?.();
      return null;
    });
  }

  /** A route's answer as carried: its body; a file's bytes, read here; a stream kept, its id for pulls. */
  private carried(res: Res): Record<string, unknown> {
    const out: Record<string, unknown> = { status: res.status, headers: res.headers, body: res.body.toString("base64") };
    if (res.file) {
      if (res.file.there) throw new AppError("a file on another machine: open it on the Lighthouse instance that runs it", 409);
      const size = fs.statSync(res.file.path).size;
      if (size > FILE_MOST) throw new AppError(`a file of ${size} bytes: more than is carried between instances`, 413);
      out.body = fs.readFileSync(res.file.path).toString("base64");
      out.headers = {
        ...res.headers,
        "content-type": res.file.mediaType,
        ...(res.file.filename
          ? { "content-disposition": `${res.file.disposition}; filename="${res.file.filename.replace(/"/g, "")}"` }
          : {}),
      };
    }
    if (res.stream) {
      const sid = crypto.randomBytes(8).toString("hex");
      this.streams.set(sid, { it: res.stream.pieces[Symbol.asyncIterator](), close: res.stream.close });
      out.stream = sid;
    }
    return out;
  }
}

/** The instance a route of an app's origin names: its query's `instance`, or /api/w/<gatherer>/<instance>/... */
function instanceOf(r: AppApiRequest): string | null {
  const at = IN_PATH.exec(r.path);
  if (at) return at[2];
  const q = new URLSearchParams(r.query);
  return q.get("instance");
}

const json = (v: unknown) => Buffer.from(JSON.stringify(v));
