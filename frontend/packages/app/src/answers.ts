// What a backend's handlers are given and answer, as lighthouse_app's app.py has them: an Instance, a tool's Caller and its
// ToolResult, a panel's Request and the Response to it (JSON, text, bytes, a stream of server-sent events, chunks or
// frames, or a file the platform serves itself), and the desktop app's Link.
import { Buffer } from "node:buffer";
import { FRAMES } from "./calls.gen.ts";
import { Gone, Invalid, STATUS } from "./errors.ts";

const encoder = new TextEncoder();
const decoder = new TextDecoder();
type Items<T> = Iterable<T> | AsyncIterable<T>;

/** One opened copy of the app: `id` the platform's, `gatherer` its group, `folder` what it works on (an app with one
 * per folder); `title` and `data` the app's own (what instances.onOpen sets); `name` what the user called it. */
export interface Instance {
  readonly id: string;
  readonly app: string;
  readonly gatherer: string;
  readonly folder: string | null;
  readonly title: string;
  readonly data: Record<string, unknown>;
  readonly name: string;
}

/** An instance as the protocol carries one (Invalid: none). */
export function instanceOf(d: unknown): Instance {
  const o = d && typeof d === "object" ? (d as Record<string, unknown>) : null;
  if (!o || typeof o.id !== "string") throw new Invalid(`not an instance: ${JSON.stringify(d)?.slice(0, 120)}`);
  return Object.freeze({
    id: o.id,
    app: String(o.app || ""),
    gatherer: String(o.gatherer || ""),
    folder: typeof o.folder === "string" ? o.folder : null,
    title: String(o.title || ""),
    data: { ...((o.data as Record<string, unknown>) || {}) },
    name: String(o.name || ""),
  });
}

/** Who made a tool call: an agent, `agent` (its group, harness, the folder it works in); or the user, from the app's
 * panel (`agent` null) -- `panel` that panel's id, where it says. `channel`: the agent too, as it was named before
 * (DESIGN.md, "Agent, not actor"), and as the wire names it. */
export interface Caller {
  readonly agent: string | null;
  readonly channel: string | null;
  readonly gatherer: string | null;
  readonly harness: string | null;
  readonly folder: string | null;
  readonly panel: string | null;
}

export function callerOf(d: unknown): Caller {
  const o = (d && typeof d === "object" ? d : {}) as Record<string, unknown>;
  const s = (k: string) => (typeof o[k] === "string" ? (o[k] as string) : null);
  const agent = s("agent") ?? s("channel"); // (1.25: the platform's `agent`; before it, `channel` alone)
  return Object.freeze({
    agent,
    channel: agent,
    gatherer: s("gatherer"),
    harness: s("harness"),
    folder: s("folder"),
    panel: s("panel"),
  });
}

/** One part of a tool's result, as MCP has it. */
export type Content = { type: "text"; text: string } | { type: "image"; data: string; mimeType: string };

/** A tool call's answer, as MCP's `tools/call` gives one: content items, and whether the agent reads it as an error. */
export class ToolResult {
  readonly content: Content[];
  readonly isError: boolean;
  constructor(content: Content[], isError = false) {
    this.content = content;
    this.isError = isError;
  }
  static text(text: string): ToolResult {
    return new ToolResult([{ type: "text", text }]);
  }
  static error(text: string): ToolResult {
    return new ToolResult([{ type: "text", text }], true);
  }
  static json(value: unknown): ToolResult {
    return ToolResult.text(JSON.stringify(value, null, 1));
  }
  static image(data: Uint8Array, mimeType = "image/png"): ToolResult {
    return new ToolResult([{ type: "image", data: Buffer.from(data).toString("base64"), mimeType }]);
  }
  /** What a tool handler returned, as a result: a ToolResult; MCP's {content, isError}; text; nothing ("done");
   * anything else JSON. */
  static of(got: unknown): ToolResult {
    if (got instanceof ToolResult) return got;
    const o = got as { content?: unknown; isError?: unknown } | null;
    if (o && typeof o === "object" && Array.isArray(o.content))
      return new ToolResult(o.content as Content[], !!o.isError);
    if (typeof got === "string") return ToolResult.text(got);
    if (got === null || got === undefined) return ToolResult.text("done");
    return ToolResult.json(got);
  }
  toJSON(): { content: Content[]; isError: boolean } {
    return { content: this.content, isError: this.isError };
  }
}

/** What a tool handler may answer: a ToolResult, text, JSON, or nothing ("done"). */
export type ToolAnswer = ToolResult | string | number | boolean | Record<string, unknown> | unknown[] | null | void;

/** A request its panel made of the backend (/api/<path> on the app's origin): `query` holds the platform's own `_here`
 * -- "1" when the page asking is on the platform's machine; `panel`, the panel that asked (null: a request that names
 * none -- a URL in an <img>, a link). */
export class Request {
  readonly method: string;
  readonly path: string;
  readonly query: Readonly<Record<string, string>>;
  readonly body: Uint8Array;
  readonly panel: string | null;
  constructor(
    method: string,
    path: string,
    query: Record<string, string> = {},
    body: Uint8Array = new Uint8Array(0),
    panel: string | null = null,
  ) {
    this.method = method;
    this.path = path;
    this.query = query;
    this.body = body;
    this.panel = panel;
  }
  json(): unknown {
    return JSON.parse(this.text() || "null");
  }
  text(): string {
    return decoder.decode(this.body);
  }
}

/** A file the platform serves for a request (Response.fileAt). */
export interface FileAt {
  path: string;
  type: string;
  name: string;
  download: boolean;
  root?: string;
}

/** A frame of Response.stream: [head, data], {head, data}, or a head alone. */
export type FrameItem =
  | [Record<string, unknown>, Uint8Array | null]
  | { head: Record<string, unknown>; data?: Uint8Array | null }
  | Record<string, unknown>;
/** A server-sent event of Response.events: [name, value], or {event, data}. */
export type EventItem = [string, unknown] | { event?: string; data?: unknown };

/** The answer to a panel's request: a status, a body, headers -- or a stream (`events`: server-sent events; `chunks`:
 * a body sent piece by piece; `stream`: frames, each {head, data}), relayed to the panel as it comes -- or a file on disk
 * (`fileAt`), which the platform serves itself, in the ranges asked for. */
export class Response {
  readonly status: number;
  readonly body: Uint8Array;
  readonly headers: Record<string, string>;
  /** A streamed one's items (events, chunks or frames, by its Content-Type); else null. */
  items: Items<unknown> | null;
  readonly file: FileAt | null;
  constructor(
    status = 200,
    body: Uint8Array | string = new Uint8Array(0),
    headers: Record<string, string> = {},
    items: Items<unknown> | null = null,
    file: FileAt | null = null,
  ) {
    this.status = status;
    this.body = typeof body === "string" ? encoder.encode(body) : body;
    this.headers = { ...headers };
    this.items = items;
    this.file = file;
  }
  /** `value` as JSON. */
  static json(value: unknown, status = 200): Response {
    return new Response(status, JSON.stringify(value ?? null), { "Content-Type": "application/json" });
  }
  static text(text: string, status = 200, mediaType = "text/plain; charset=utf-8"): Response {
    return new Response(status, text, { "Content-Type": mediaType });
  }
  /** A refusal as a route answers one: {error: kind, message}, its status by kind (else 500). */
  static error(kind: string, message: string, status?: number): Response {
    return Response.json({ error: kind, message }, status || STATUS[kind] || 500);
  }
  /** Server-sent events, each item [name, value] or {event, data}, until the items end. */
  static events(items: Items<EventItem>, headers: Record<string, string> = {}): Response {
    return new Response(200, "", { "Content-Type": "text/event-stream", ...headers }, items);
  }
  /** A body sent piece by piece, each item bytes, until the items end. */
  static chunks(
    items: Items<Uint8Array>,
    mediaType = "application/octet-stream",
    status = 200,
    headers: Record<string, string> = {},
  ): Response {
    return new Response(status, "", { "Content-Type": mediaType, ...headers }, items);
  }
  /** Frames to the panel (its `lighthouse.stream(path)`), until the items end: each [head, data] -- a JSON object, and
   * bytes or null -- {head, data}, or a head alone. The platform frames them; the panel reads each {head, data}. */
  static stream(
    items: Items<FrameItem>,
    options: { status?: number; headers?: Record<string, string> } = {},
  ): Response {
    return new Response(options.status ?? 200, "", { "Content-Type": FRAMES, ...(options.headers || {}) }, items);
  }
  /** The file at `path` (absolute), served by the platform from disk, in the ranges the page asks for -- as
   * `mediaType` (guessed from its name when not given), inline, or (`download`) to be saved as `filename`. Only a
   * regular file under the folders the app may serve (its data folder, the instance's folder, its own folder; or, an
   * app asking `docs`, one under `root`); any other is refused (403), none there 404. */
  static fileAt(
    path: string,
    options: {
      mediaType?: string;
      filename?: string;
      download?: boolean;
      headers?: Record<string, string>;
      root?: string;
    } = {},
  ): Response {
    const file: FileAt = {
      path: String(path),
      type: options.mediaType || "",
      name: options.filename || "",
      download: !!options.download,
    };
    if (options.root) file.root = String(options.root);
    return new Response(200, "", { ...(options.headers || {}) }, null, file);
  }
  /** What a handler returned, as a response: a Response; text; bytes; nothing (404); anything else JSON. */
  static of(got: unknown): Response {
    if (got instanceof Response) return got;
    if (got === null || got === undefined) return new Response(404, "not found");
    if (typeof got === "string") return Response.text(got);
    if (got instanceof Uint8Array) return new Response(200, got, { "Content-Type": "application/octet-stream" });
    if (got instanceof ArrayBuffer)
      return new Response(200, new Uint8Array(got), { "Content-Type": "application/octet-stream" });
    return Response.json(got);
  }
  #kind(): string {
    const k = Object.keys(this.headers).find((h) => h.toLowerCase() === "content-type");
    return k ? this.headers[k].split(";")[0].trim() : "";
  }
  isEvents(): boolean {
    return this.#kind() === "text/event-stream";
  }
  isFrames(): boolean {
    return this.#kind() === FRAMES;
  }
  /** Its body read as JSON (as a test reads one). */
  json(): unknown {
    return JSON.parse(decoder.decode(this.body) || "null");
  }
  text(): string {
    return decoder.decode(this.body);
  }
}

/** A frame's head and data, from what Response.stream's items may be. TypeError: none. */
export function frameOf(x: unknown): [Record<string, unknown>, Uint8Array | null] {
  let head: unknown, data: unknown;
  if (Array.isArray(x) && x.length === 2) [head, data] = x;
  else if (x && typeof x === "object" && "head" in x && Object.keys(x).every((k) => k === "head" || k === "data"))
    [head, data] = [(x as { head: unknown }).head, (x as { data?: unknown }).data];
  else [head, data] = [x, null];
  if (!head || typeof head !== "object" || Array.isArray(head)) throw new TypeError("a frame's head is a JSON object");
  if (data !== null && data !== undefined && !(data instanceof Uint8Array))
    throw new TypeError("a frame's data is bytes or null");
  return [head as Record<string, unknown>, (data as Uint8Array | undefined) ?? null];
}

/** The desktop app's link, given to native.onLink's handler: `send(text)` a message to it (CDP, JSON text); `close()`
 * the link ended from the app's side. */
export class Link {
  #out: (string | null)[] = [];
  #wake: (() => void) | null = null;
  #closed = false;
  get closed(): boolean {
    return this.#closed;
  }
  send(text: string): void {
    if (this.#closed) throw new Gone("the desktop app's link is closed");
    this.#out.push(String(text));
    this.#wake?.();
  }
  close(): void {
    if (this.#closed) return;
    this.#closed = true;
    this.#out.push(null);
    this.#wake?.();
  }
  async *items(): AsyncGenerator<string> {
    for (;;) {
      if (!this.#out.length)
        await new Promise<void>((r) => {
          this.#wake = r;
        });
      this.#wake = null;
      while (this.#out.length) {
        const got = this.#out.shift();
        if (got === null || got === undefined) return;
        yield got;
      }
    }
  }
}
