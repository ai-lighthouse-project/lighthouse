// An app connected: its connection (the protocol's Peer over a Pipe), its handlers, and what serves the platform's
// calls of them (the definition's handlers) -- as lighthouse_app's Session is.
//
// A reattach (the interface's README, "The wire"; DESIGN.md, step 23, 6): the platform, attached to the app's process
// again by a new stream, says `{"hello": {..., "reattach": true}}` mid-session. The attachment before is over: its Peer
// gone -- each call waiting fails ("gone"), each stream it was answered with ends so, each it was answering is
// cancelled -- and what it was still to send dropped (its Peer's `open` false from then on: a late answer goes
// nowhere). A new Peer serves the new attachment, its ids counted afresh, and the app's hello again is the first thing
// sent on it. Its handlers, followers and state are the Session's: kept, the process the same.
import fs from "node:fs";
import path from "node:path";
import {
  definitionName,
  Peer,
  Streamed,
  type LighthouseStream,
  type Incoming,
  type Message,
} from "@lighthouse/protocol";
import { callerOf, frameOf, instanceOf, Link, Request, Response, ToolResult, type Instance } from "./answers.ts";
import { asLighthouseError, LighthouseError, Invalid, NotFound, Refused } from "./errors.ts";
import { Each, Follower, Route } from "./parts.ts";
import { panelFile } from "./dial.ts";
import type { PipeLike } from "./pipe.ts";
import type { Clock } from "./clock.ts";
import { platformSaid } from "./platform.ts";
import type { Lighthouse, Here } from "./types.ts";

type Fn = (...a: never[]) => unknown;
/** What the platform puts in a request's query itself, left out of what a GET route is given. */
export const HOST_QUERY = ["_here", "_panel", "gatherer", "instance"];
const decoder = new TextDecoder();
const encoder = new TextEncoder();

/** The handlers registered: each of the definition's that is one function, by its name; a tool's and a schedule's by
 * theirs. */
export interface Handlers {
  tool: Map<string, Fn>;
  scheduled: Map<string, Fn>;
  command: Map<string, Fn>;
  [handler: string]: Fn | Map<string, Fn> | undefined;
}

export class Session {
  readonly name: string;
  label: string;
  /** its connection now: a connected app's (step 28) another each time it connects again (`rejoin`) */
  pipe: PipeLike;
  /** (step 28) an app Lighthouse did not start: its connection made again once lost -- its followers wait for it */
  redials = false;
  /** (step 28) the instance it last heard of, named as it connects again */
  lastInstance = "";
  /** (step 28) a connected app's own clock (clock.ts) */
  clock: Clock | null = null;
  /** (step 28, C4b) a connected app's app.toml's folder and data: its panel's files, asked of it (`panel_file`) */
  panel: [string, Record<string, unknown>] | null = null;
  /** (step 28) settled once a connected app is closed (`stop`): its run() then returns */
  readonly stopped: Promise<void>;
  #stop: () => void = () => {};
  #refusal: (theirs: Record<string, unknown>) => string | null;
  calls: ReadonlySet<string>;
  protocol: string;
  /** How many times it was attached: 1, and one more each reattach. */
  attachments = 1;
  #peer: Peer;
  readonly #hello: Message;
  readonly handlers: Handlers = { tool: new Map(), scheduled: new Map(), command: new Map() };
  readonly routes: Route[] = [];
  readonly followers = new Set<Follower>();
  readonly each = new Set<Each>();
  lighthouse!: Lighthouse;
  /** Made by the object (object.ts): the object bound to an instance. */
  makeHere!: (instance: Instance) => Here;
  #start: () => void = () => {};
  readonly #started = new Promise<void>((resolve) => {
    this.#start = resolve;
  });

  /** `mine`: the app's hello, said again on a reattach; `refusal(theirs)`: why it refuses a hello of Lighthouse's, or
   * null. */
  constructor(
    name: string,
    pipe: PipeLike,
    hello: Record<string, unknown>,
    mine: Message = {},
    refusal: (theirs: Record<string, unknown>) => string | null = () => null,
  ) {
    this.name = name;
    this.pipe = pipe;
    this.label = String(hello.label || "") || name;
    this.protocol = String(hello.protocol || "");
    this.calls = new Set((Array.isArray(hello.calls) ? hello.calls : []).map(String));
    platformSaid(hello); // (the platform's process: platform.ts)
    this.#hello = mine;
    this.#refusal = refusal;
    this.stopped = new Promise((resolve) => {
      this.#stop = resolve;
    });
    this.#peer = this.#attached(1);
    this.#wire(pipe);
  }

  /** Its connection's messages served, its end told: each call waiting fails, and its followers stop -- but a connected
   * app's, which wait for its connection made again. */
  #wire(pipe: PipeLike): void {
    pipe.each((m: Message) => {
      if (m.hello !== undefined) this.#reattached(m.hello, this.#refusal);
      else this.#peer.take(m);
    });
    void pipe.closed.then((why) => {
      if (this.pipe !== pipe) return; // (one before: the session's is another now)
      this.#peer.gone(`${this.name}: ${why}`);
      if (!this.redials) for (const f of [...this.each, ...this.followers]) f.close();
    });
  }

  /** (step 28) A connected app's connection made again: `pipe`, its hellos said (Lighthouse's `hello`), its own from now
   * on -- a new attachment, as a reattach is, its handlers, followers and state kept. */
  rejoin(pipe: PipeLike, hello: Record<string, unknown>): void {
    const before = this.#peer;
    this.pipe = pipe;
    this.attachments += 1;
    this.#peer = this.#attached(this.attachments);
    before.gone(`${this.name}: connected again`);
    this.label = String(hello.label || "") || this.label;
    this.protocol = String(hello.protocol || "");
    this.calls = new Set((Array.isArray(hello.calls) ? hello.calls : []).map(String));
    platformSaid(hello);
    this.#wire(pipe);
  }

  /** (step 28) A connected app closed: its connection let go of and not made again; its run() returns. */
  stop(): void {
    this.clock?.close();
    this.#stop();
    this.pipe.close("closed by the app");
  }

  /** The Peer of the attachment now: the platform's calls answered, the app's made. */
  get peer(): Peer {
    return this.#peer;
  }

  /** A Peer for attachment `n`: open while the pipe is and `n` is the attachment now. */
  #attached(n: number): Peer {
    const pipe = this.pipe;
    return new Peer({
      send: (m) => pipe.send(m),
      open: () => pipe.isOpen && this.attachments === n,
      first: 1,
      what: `${this.name}'s connection to Lighthouse`,
      serve: (call, args, inc) => this.#serving(call, args, inc),
      ready: () => pipe.ready(),
    });
  }

  /** A hello mid-session: the platform attached again (the module's doc) -- the app's hello said again at once, before
   * anything of the new attachment's; another major refused so, and the connection ended. */
  #reattached(theirs: unknown, refusal: (theirs: Record<string, unknown>) => string | null): void {
    const hello = theirs as Record<string, unknown> | null;
    if (!hello || typeof hello !== "object" || hello.reattach !== true || this.#hello.reattach !== true) {
      console.error(
        `${this.name}: a hello mid-session that is no reattach (or one it did not say it takes): passed over`,
      );
      return;
    }
    const before = this.#peer;
    this.attachments += 1;
    this.#peer = this.#attached(this.attachments);
    before.gone(`${this.name}: Lighthouse attached again`); // (its `open` false already: nothing of it sent)
    const said = refusal(hello);
    try {
      this.pipe.send({ hello: { ...this.#hello, ...(said ? { refused: said } : {}) } });
    } catch {
      return; // (gone meanwhile)
    }
    if (said) return this.pipe.close(said);
    this.label = String(hello.label || "") || this.label;
    this.protocol = String(hello.protocol || "");
    this.calls = new Set((Array.isArray(hello.calls) ? hello.calls : []).map(String));
    platformSaid(hello); // (a platform started again: the new one's process)
  }

  /** Its handlers served from now on (lighthouse.run()). */
  start(): void {
    this.#start();
  }
  up(): boolean {
    return this.pipe.isOpen;
  }

  /** A call to the platform: its answer; its failure a LighthouseError of its kind. */
  async call(name: string, args: Record<string, unknown>): Promise<unknown> {
    try {
      return await this.peer.ask(name, args).promise;
    } catch (e) {
      throw asLighthouseError(e);
    }
  }

  /** A call answered by a stream: its items; its failure a LighthouseError of its kind. */
  stream(name: string, args: Record<string, unknown>): LighthouseStream<unknown> {
    return this.peer.stream(name, args);
  }

  has(call: string): boolean {
    const n = definitionName(call);
    return this.calls.has(n.startsWith("system.") ? n.slice(7) : n);
  }

  register(handler: string, fn: unknown, key?: string): void {
    if (typeof fn !== "function") throw new Invalid(`${handler}: a function, please`);
    if (key === undefined) this.handlers[handler] = fn as Fn;
    else (this.handlers[handler] as Map<string, Fn>).set(key, fn as Fn);
  }

  route(method: string, path: string, fn: unknown, raw = false): void {
    if (typeof fn !== "function") throw new Invalid(`requests.route: a function, please`);
    const r = new Route(method, path, fn as Fn, raw);
    if (this.routes.some((x) => x.method === r.method && x.path === r.path))
      throw new Invalid(`${r.method} ${r.path}: a route of its already (one function a method and path)`);
    this.routes.push(r);
  }

  /** The object bound to `d` (the instance a handler's call names), which each lighthouse.events.on then follows. */
  at(d: unknown): Here {
    const here = this.makeHere(instanceOf(d));
    this.lastInstance = here.instance.id;
    for (const e of this.each) e.seen(here.instance);
    return here;
  }

  #gone(id: string): void {
    for (const f of this.followers) if (f.instance.id === id) f.close();
    for (const e of this.each) e.gone(id);
  }

  async #serving(call: string, args: Record<string, unknown>, inc: Incoming): Promise<unknown> {
    await this.#started;
    try {
      return await this.serve(call, args, inc);
    } catch (e) {
      if (!(e instanceof LighthouseError)) console.error(e); // a handler's bug: its call's failure, its trace in the log
      throw e;
    }
  }

  /** A handler of the definition's, called by the platform. */
  async serve(call: string, args: Record<string, unknown>, inc: Incoming): Promise<unknown> {
    const h = this.handlers;
    const fn = h[call] as Fn | undefined;
    const run = fn as unknown as (...a: unknown[]) => unknown;
    switch (call) {
      case "tool": {
        const tool = h.tool.get(String(args.tool ?? "")) as ((...a: unknown[]) => unknown) | undefined;
        if (!tool) throw new NotFound(`${String(args.tool)}: not a tool of ${this.name}'s backend`);
        const got = await tool(this.at(args.instance), { ...((args.args as object) || {}) }, callerOf(args.caller));
        return ToolResult.of(got).toJSON();
      }
      case "open": {
        let inst = instanceOf(args.instance);
        const got = fn ? await run(this.makeHere(inst), { ...((args.args as object) || {}) }) : null;
        if (got && typeof got === "object" && !Array.isArray(got)) {
          const g = got as { title?: unknown; data?: unknown };
          inst = instanceOf({
            ...inst,
            ...(g.title !== undefined ? { title: g.title } : {}),
            ...(g.data !== undefined ? { data: g.data } : {}),
          });
        } else if (got !== null && got !== undefined)
          throw new Invalid(`open: answered ${typeof got}; an instance's {title, data}, or nothing`);
        if (this.each.size) setTimeout(() => this.each.forEach((e) => e.seen(inst)), 200).unref?.(); // once kept
        return { ...inst };
      }
      case "close":
      case "sleep": {
        const id = String(((args.instance as { id?: unknown }) || {}).id || "");
        try {
          if (fn) await run(this.makeHere(instanceOf(args.instance)));
        } finally {
          if (call === "close") this.#gone(id);
        }
        return null;
      }
      case "folded":
        if (fn) await run(this.at(args.instance), String(args.was || ""), String(args.title || ""));
        return null;
      case "show":
        if (fn) await run(this.at(args.instance), String(args.link || ""));
        return null;
      case "attached":
      case "detached":
        if (fn) await run(this.at(args.instance), String(args.agent || args.channel || "")); // (1.25: `agent`)
        return null;
      case "panel_opened":
      case "panel_closed": {
        const here = this.at(args.instance);
        if (fn) await run(here, String(args.panel || ""));
        return null;
      }
      case "settings_changed":
        if (fn) await run({ ...((args.settings as object) || {}) });
        return null;
      case "guard": {
        const got = fn ? await run(this.at(args.instance), String(args.path || ""), callerOf(args.caller)) : null;
        return got ? String(got) : null;
      }
      case "scheduled": {
        const s = h.scheduled.get(String(args.schedule || "")) as ((due: number) => unknown) | undefined;
        if (!s) return null;
        const got = await s(Number(args.due) || 0);
        return typeof got === "number" ? got : null;
      }
      case "command": {
        const c = h.command.get(String(args.name || "")) as ((target: Record<string, unknown>) => unknown) | undefined;
        if (!c) throw new NotFound(`${String(args.name)}: not a command ${this.name}'s backend runs`);
        const target = args.target && typeof args.target === "object" ? { ...(args.target as object) } : {};
        const got = await c(target as Record<string, unknown>);
        return got === undefined ? null : got;
      }
      case "takes_over":
        return fn ? Math.trunc(Number(await run(instanceOf(args.instance))) || 0) : 1;
      case "request":
        return this.#request(args);
      case "panel_file": // (step 28, C4b) a connected app's panel's file
        if (this.panel) return panelFile(this.panel[0], this.panel[1], String(args.path || ""));
        break;
      case "native":
        return this.#native(inc);
    }
    throw new NotFound(`${call}: not a handler of ${this.name}'s`);
  }

  async #request(args: Record<string, unknown>): Promise<unknown> {
    const here = args.instance ? this.at(args.instance) : null;
    const body = args.body instanceof Uint8Array ? args.body : encoder.encode(String(args.body ?? ""));
    const query = Object.fromEntries(Object.entries((args.query as object) || {}).map(([k, v]) => [k, String(v)]));
    const req = new Request(
      String(args.method || "GET"),
      String(args.path || ""),
      query,
      body,
      typeof args.panel === "string" && args.panel ? args.panel : null,
    );
    let r = await this.#routed(here, req);
    if (!r) {
      const fn = this.handlers.request as ((...a: unknown[]) => unknown) | undefined;
      r = fn ? Response.of(await fn(here, req)) : new Response(404, "not found");
    }
    if (r.file && this.redials) r = fileBytes(r); // (step 28: a connected app may share no disk with the platform)
    if (r.file) return { status: r.status, headers: r.headers, file: { ...r.file } };
    if (!r.items) return { status: r.status, headers: r.headers, body: r.body };
    const items = r.items,
      events = r.isEvents(),
      framed = r.isFrames(),
      head = { status: r.status, headers: r.headers };
    async function* streamed() {
      yield head;
      for await (const item of items) {
        if (framed) {
          const [h, data] = frameOf(item);
          yield { head: h, data };
        } else if (!events) yield item instanceof Uint8Array ? item : encoder.encode(String(item));
        else if (Array.isArray(item)) yield { event: String(item[0]), data: item[1] };
        else
          yield {
            event: String((item as { event?: unknown }).event || "message"),
            data: (item as { data?: unknown }).data,
          };
      }
    }
    const it = (items as { return?: () => unknown }).return;
    return new Streamed(streamed(), it ? () => void it.call(items) : null);
  }

  /** The request answered by the route its path and method are, if one is; null: none is. */
  async #routed(here: Here | null, req: Request): Promise<Response | null> {
    const found = this.routes.map((r) => [r, r.match(req.path)] as const).filter(([, v]) => v !== null);
    if (!found.length) return null;
    const hit = found.find(([r]) => r.method === req.method.toUpperCase());
    if (!hit) {
      if (this.handlers.request) return null; // (its other methods are the handler's)
      const allowed = [...new Set(found.map(([r]) => r.method))].sort().join(", ");
      return Response.error("invalid", `${req.method} ${req.path}: not a method it takes (${allowed})`, 405);
    }
    const [route, values] = hit;
    let data: unknown;
    if (["GET", "HEAD"].includes(req.method.toUpperCase()))
      data = Object.fromEntries(Object.entries(req.query).filter(([k]) => !HOST_QUERY.includes(k)));
    else if (route.raw) data = req.body;
    else {
      const text = decoder.decode(req.body);
      try {
        data = text.trim() ? JSON.parse(text) : {};
      } catch {
        return Response.error("invalid", `${req.path}: its body is not JSON`);
      }
    }
    try {
      const got = await (route.fn as (...a: unknown[]) => unknown)(here, data, values, req);
      return got instanceof Response ? got : Response.json(got);
    } catch (e) {
      if (e instanceof LighthouseError) return Response.error(e.kind, e.message);
      console.error(e); // a route's bug: its request's 500, its trace in the log
      return Response.error(
        "error",
        `${req.path}: ${(e as Error)?.name || "Error"}: ${(e as Error)?.message ?? e}`,
        500,
      );
    }
  }

  async #native(inc: Incoming): Promise<unknown> {
    const fn = this.handlers.native as ((link: Link) => unknown) | undefined;
    if (!fn) throw new NotFound(`${this.name} takes no native link`);
    const link = new Link();
    const take = (await fn(link)) as ((text: string | null) => unknown) | null | undefined;
    if (!take) throw new Refused(`${this.name} declined the native link`);
    void (async () => {
      try {
        for await (const text of inc.upstream()) await take(String(text));
      } catch (e) {
        console.error(e);
      } finally {
        try {
          await take(null);
        } catch (e) {
          console.error(e);
        }
        link.close();
      }
    })();
    return new Streamed(link.items(), () => link.close());
  }
}

/** (step 28) A file answer (Response.fileAt) as a connected app sends it: its bytes, piece by piece, as its type and
 * name say -- the platform, which may be on another machine, reads no file of the app's. Whole: no ranges. */
export function fileBytes(r: Response): Response {
  const f = r.file as NonNullable<Response["file"]>;
  let size: number;
  try {
    const st = fs.statSync(f.path);
    if (!st.isFile()) return new Response(404, "not found");
    size = st.size;
  } catch {
    return new Response(404, "not found");
  }
  const media = f.type || MEDIA[path.extname(f.path).toLowerCase()] || "application/octet-stream";
  const headers: Record<string, string> = { ...r.headers, "Content-Type": media, "Content-Length": String(size) };
  if (f.download) headers["Content-Disposition"] = `attachment; filename="${f.name || path.basename(f.path)}"`;
  async function* pieces(): AsyncGenerator<Uint8Array> {
    for await (const chunk of fs.createReadStream(f.path, { highWaterMark: 256 * 1024 })) yield chunk as Uint8Array;
  }
  return Response.chunks(pieces(), media, r.status, headers);
}

/** The media types a file answer is sent as, by its name's extension, where it says none. */
const MEDIA: Readonly<Record<string, string>> = {
  ".txt": "text/plain",
  ".html": "text/html",
  ".json": "application/json",
  ".pdf": "application/pdf",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".svg": "image/svg+xml",
  ".mp4": "video/mp4",
};
