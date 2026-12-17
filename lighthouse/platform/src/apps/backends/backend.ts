// What an app's backend is, as the host holds it (application_layer/server/app_backend.py's App, apps/process.py's
// ProcessApp): each handler of the definition asked over its process's connection (process.ts) -- open and close
// instances, put one to sleep, fold a group's into another's, answer tool calls and its panel's own requests, hear of
// agents attached, do its scheduled work, take over an instance of an app it replaces, run a command, guard an edit;
// told of its panels and its settings; the desktop app's link, a stream both ways.
//
// A backend in the platform's own process (`[backend] python = "module:Class"`) is no longer served: refused at load,
// with why (DESIGN.md, step 15, choice 10) -- no app uses one.
//
// A handler's failure is an AppError of the status its kind says (process.ts's STATUS), its kind not carried (as
// process.py's `_app_error`). A request's answer that is a stream -- server-sent events, a chunked body, or a stream of
// frames (its head's Content-Type the definition's FRAMES, each item {head, data}) -- is relayed as it comes; one that
// names a file on disk is served by the platform itself, ranges and all, once its path is checked (served.ts).
import { frameBytes, type LighthouseError } from "@lighthouse/protocol";
import { AppError } from "../../interfaces/dispatch.ts";
import { withoutOurs, type BackendResponse, type FileThere } from "../../interfaces/http.ts";
import { callerDict, instanceDict, type Caller, type Instance, type ToolResult } from "../../interfaces/apps.ts";
import type { Connection } from "./connection.ts";
import { CALL_WAIT, SCHEDULED_WAIT, START_WAIT, STATUS, type BackendProcess } from "./process.ts";

/** The definition's media type of a stream of frames. */
export const FRAMES = "application/vnd.lighthouse.frames";
/** The panel a request came from, as the platform puts it in its query (api/apps.py). */
export const PANEL_QUERY = "_panel";

/** A LighthouseError as the AppError an app in the platform's process raised (process.py's `_app_error`). */
export function appError(err: unknown): AppError {
  if (err instanceof AppError) return err;
  const e = err as LighthouseError;
  if (e && typeof e.kind === "string") return new AppError(e.message, STATUS[e.kind] ?? 500);
  throw err;
}

/** A file the backend answered with, checked (`served`: capabilities.served_file) -> its real path, its media type,
 * the name it is shown by -- (32.4b) or, a backend on another machine's, `there`: checked and served on that machine. */
export type Served = (
  instance: Instance | null,
  named: unknown,
) => { path: string; mediaType: string; name: string; there?: FileThere };

/** An app in its own process, as the host holds a backend (module doc). */
export class Backend {
  readonly name: string;
  readonly process: BackendProcess;
  private served: Served;

  constructor(name: string, process: BackendProcess, served: Served) {
    this.name = name;
    this.process = process;
    this.served = served;
  }

  /** Needed now: started, its hello waited for. AppError: it did not come up. */
  async start(): Promise<void> {
    try {
      await this.process.connection();
    } catch (err) {
      throw appError(err);
    }
  }

  stop(): Promise<void> {
    return this.process.stop();
  }

  /** Let go of, the platform ending (its process's `detach`: a supervisor's runs on). */
  detach(): Promise<void> {
    return this.process.detach();
  }

  private async ask(
    handler: string,
    args: Record<string, unknown>,
    timeout: number | null = CALL_WAIT,
    signal?: AbortSignal,
  ) {
    try {
      const got = await this.process.request(handler, args, timeout, signal);
      return "value" in got ? got.value : got;
    } catch (err) {
      throw appError(err);
    }
  }

  private async value(
    handler: string,
    args: Record<string, unknown>,
    timeout: number | null = CALL_WAIT,
    signal?: AbortSignal,
  ) {
    const got = await this.ask(handler, args, timeout, signal);
    if (got && typeof got === "object" && "stream" in (got as object) && "id" in (got as object)) {
      ((got as { stream: { close(): void } }).stream as { close(): void }).close();
      return null;
    }
    return got;
  }

  async open(instance: Instance, args: Record<string, unknown>): Promise<Instance> {
    const got = await this.value("open", { instance: instanceDict(instance), args: { ...args } });
    if (!got || typeof got !== "object" || Array.isArray(got))
      throw new AppError(`${this.name}: its open answered no instance`, 502);
    const d = got as Record<string, unknown>;
    return {
      ...instance,
      title: d.title ? String(d.title) : "",
      data: d.data && typeof d.data === "object" ? { ...(d.data as object) } : {},
    };
  }

  async close(instance: Instance): Promise<void> {
    await this.value("close", { instance: instanceDict(instance) });
  }

  async sleep(instance: Instance): Promise<void> {
    await this.value("sleep", { instance: instanceDict(instance) });
  }

  async folded(instance: Instance, was: string, title: string): Promise<void> {
    await this.value("folded", { instance: instanceDict(instance), was, title });
  }

  /** (1.25) the agent as `agent` and `channel`, its name before, alike (DESIGN.md, "Agent, not actor") */
  async attached(instance: Instance, channel: string): Promise<void> {
    await this.value("attached", { instance: instanceDict(instance), channel, agent: channel });
  }

  async detached(instance: Instance, channel: string): Promise<void> {
    await this.value("detached", { instance: instanceDict(instance), channel, agent: channel });
  }

  async call(
    instance: Instance,
    tool: string,
    args: Record<string, unknown>,
    caller: Caller,
    wait: number = CALL_WAIT, // (1.15: a tool that waits, longer)
    signal?: AbortSignal, // (2026-12-10: its caller's call cancelled -- the app told, its handler's caller.cancelled)
  ): Promise<ToolResult> {
    const got = await this.value(
      "tool",
      { instance: instanceDict(instance), tool, args: { ...args }, caller: callerDict(caller) },
      wait,
      signal,
    );
    const d = got as Record<string, unknown> | null;
    if (!d || typeof d !== "object" || !Array.isArray(d.content))
      throw new AppError(`${tool}: ${this.name} answered no tool result`, 502);
    return { content: [...d.content], isError: !!(d.isError ?? d.is_error ?? false) };
  }

  async guard(instance: Instance, path: string, caller: Caller): Promise<string | null> {
    const got = await this.value("guard", { instance: instanceDict(instance), path, caller: callerDict(caller) });
    return got ? String(got) : null;
  }

  async scheduled(schedule: string, due: number): Promise<number | null> {
    const got = await this.value("scheduled", { schedule, due }, SCHEDULED_WAIT);
    return typeof got === "number" ? got : null;
  }

  async takesOver(instance: Instance): Promise<number> {
    const got = await this.value("takes_over", { instance: instanceDict(instance) });
    const n = typeof got === "boolean" ? Number(got) : Number(got || 0);
    if (!Number.isFinite(n)) throw new AppError(`${this.name}: takes_over answered no number`, 502);
    return Math.trunc(n);
  }

  async command(name: string, target: Record<string, unknown>): Promise<unknown> {
    return this.value("command", { name, target: { ...target } });
  }

  /** A handler the app may not have (one older than it): asked only while its process is up, and its answer -- or its
   * failure, not_found from an app that knows no such handler -- let be. */
  private tellIfUp(handler: string, args: Record<string, unknown>): void {
    const conn = this.process.conn;
    if (conn === null || conn.closed) return;
    conn.request(handler, args, CALL_WAIT).then(
      (got) => {
        if ("stream" in got) got.stream.close();
      },
      () => {},
    );
  }

  panelOpened(instance: Instance, panel: string): void {
    this.tellIfUp("panel_opened", { instance: instanceDict(instance), panel });
  }

  panelClosed(instance: Instance, panel: string): void {
    this.tellIfUp("panel_closed", { instance: instanceDict(instance), panel });
  }

  settingsChanged(settings: Record<string, unknown>): void {
    this.tellIfUp("settings_changed", { settings: { ...settings } });
  }

  /** A request its panel made of it (`path` what follows /api/), as process.py's `request` relays it. */
  async request(
    instance: Instance | null,
    method: string,
    path: string,
    query: Record<string, string>,
    body: Buffer,
  ): Promise<BackendResponse> {
    const q = { ...query };
    const panel = q[PANEL_QUERY];
    delete q[PANEL_QUERY];
    const got = await this.ask("request", {
      ...(instance ? { instance: instanceDict(instance) } : {}),
      method,
      path,
      query: q,
      body: new Uint8Array(body.buffer, body.byteOffset, body.length),
      ...(panel ? { panel } : {}),
    });
    if (!(got && typeof got === "object" && "stream" in got && "id" in got)) {
      if (!got || typeof got !== "object" || Array.isArray(got))
        throw new AppError(`${this.name}: its request answered no response`, 502);
      const d = got as Record<string, unknown>;
      const headers = withoutOurs(stringHeaders(d.headers)); // (32.4b: never a backend's say of where a file is)
      if (d.file !== undefined && d.file !== null) {
        const f = this.served(instance, d.file);
        const named = d.file as Record<string, unknown>;
        return {
          status: 200,
          headers,
          body: Buffer.alloc(0),
          file: {
            path: f.path,
            mediaType: f.mediaType,
            filename: f.name,
            download: !!named.download,
            ...(f.there ? { there: f.there } : {}),
          },
        };
      }
      const raw = d.body;
      const bytes =
        raw instanceof Uint8Array
          ? Buffer.from(raw.buffer, raw.byteOffset, raw.length)
          : Buffer.from(raw ? String(raw) : "", "utf8");
      return { status: Number(d.status) || 200, headers, body: bytes };
    }
    const stream = (got as { stream: AsyncIterable<unknown> & { close(): void } }).stream;
    const it = stream[Symbol.asyncIterator]();
    let head: unknown;
    try {
      head = await firstWithin(it, START_WAIT * 1000);
    } catch (err) {
      stream.close();
      throw appError(err);
    }
    if (!head || typeof head !== "object" || Array.isArray(head)) {
      stream.close();
      throw new AppError(`${this.name}: its streamed answer had no status first`, 502);
    }
    const h = head as Record<string, unknown>;
    const headers = withoutOurs(stringHeaders(h.headers));
    const ctype = Object.entries(headers).find(([k]) => k.toLowerCase() === "content-type");
    const kind = ctype ? ctype[1].split(";")[0].trim() : "";
    const rest: AsyncIterable<unknown> = {
      [Symbol.asyncIterator]: () => ({
        next: () => it.next().catch(() => ({ value: undefined, done: true })),
        return: () => {
          stream.close();
          return Promise.resolve({ value: undefined, done: true });
        },
      }),
    };
    if (kind === "text/event-stream")
      return {
        status: 200,
        headers,
        body: Buffer.alloc(0),
        stream: { kind: "events", items: mapped(rest, eventOf), close: () => stream.close() },
      };
    if (kind === FRAMES)
      return {
        status: Number(h.status) || 200,
        headers: { ...headers, "Cache-Control": "no-store" },
        body: Buffer.alloc(0),
        stream: { kind: "frames", items: mapped(rest, frameOf), close: () => stream.close() },
      };
    return {
      status: Number(h.status) || 200,
      headers,
      body: Buffer.alloc(0),
      stream: { kind: "chunks", items: mapped(rest, chunkOf), close: () => stream.close() },
    };
  }

  /** The desktop app's link (App.native): null if the app declines it (or isn't up). Its messages to the desktop app
   * go to `send`; what it returns takes each message from the desktop app (null: the link gone). Opened again once a
   * restarted process is up; `before`, waited on each time its process is up, before it is handed the link (the pages
   * the process before left closed: native_pages.ts). */
  async native(
    send: (text: string) => void,
    before: (() => Promise<void>) | null = null,
  ): Promise<((text: string | null) => void) | null> {
    const link: {
      on: boolean;
      stream: (AsyncIterable<unknown> & { close(): void }) | null;
      id: number;
      conn: Connection | null;
      ended: boolean;
      opening: boolean;
    } = { on: true, stream: null, id: 0, conn: null, ended: true, opening: false };
    const opened = async (): Promise<boolean> => {
      let conn: Connection;
      try {
        conn = await this.process.connection();
      } catch {
        return false;
      }
      if (before) await before().catch(() => {});
      if (!link.on || conn.closed) return false;
      let got;
      try {
        got = await conn.request("native", {}, START_WAIT);
      } catch {
        return false;
      }
      if (!("stream" in got)) return false;
      if (!link.on) {
        got.stream.close(); // (let go of meanwhile)
        return false;
      }
      link.stream = got.stream;
      link.id = got.id;
      link.conn = conn;
      link.ended = false;
      void (async () => {
        try {
          for await (const text of got.stream) send(typeof text === "string" ? text : String(text));
        } catch {
          // its process gone: opened again once it is back up
        }
        link.ended = true;
      })();
      return true;
    };
    const openIt = async (): Promise<boolean> => {
      link.opening = true; // (one opening at a time)
      try {
        return await opened();
      } finally {
        link.opening = false;
      }
    };
    const again = () => {
      if (link.on && !link.opening && (link.stream === null || link.ended)) void openIt();
    };
    if (!(await openIt())) return null;
    this.process.up.push(again);
    return (text: string | null) => {
      const s = link.stream;
      if (text === null) {
        link.on = false;
        const at = this.process.up.indexOf(again);
        if (at >= 0) this.process.up.splice(at, 1);
        s?.close();
        return;
      }
      if (s !== null && !link.ended && link.conn && !link.conn.closed) {
        try {
          link.conn.peer.streamItem(link.id, text);
        } catch {
          // (over)
        }
      }
    };
  }
}

function stringHeaders(h: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (h && typeof h === "object") for (const [k, v] of Object.entries(h as object)) out[String(k)] = String(v);
  return out;
}

/** The first item of `it` within `ms` (undefined: none came, or it ended). Its failure thrown. */
async function firstWithin(it: AsyncIterator<unknown>, ms: number): Promise<unknown> {
  let timer: NodeJS.Timeout | undefined;
  const late = new Promise<IteratorResult<unknown>>((resolve) => {
    timer = setTimeout(() => resolve({ value: undefined, done: true }), ms);
  });
  try {
    const got = await Promise.race([it.next(), late]);
    return got.done ? undefined : got.value;
  } finally {
    clearTimeout(timer);
  }
}

function mapped(items: AsyncIterable<unknown>, fn: (x: unknown) => unknown): AsyncIterable<unknown> {
  return {
    [Symbol.asyncIterator]: () => {
      const it = items[Symbol.asyncIterator]();
      return {
        next: async () => {
          const got = await it.next();
          return got.done ? got : { value: fn(got.value), done: false };
        },
        return: () => it.return?.() ?? Promise.resolve({ value: undefined, done: true }),
      };
    },
  };
}

/** An SSE item of an app's ({event, data}) as (name, value). */
const eventOf = (i: unknown): [string, unknown] => {
  const d = (i && typeof i === "object" ? i : {}) as Record<string, unknown>;
  return [String(d.event || "message"), d.data ?? null];
};

/** An item of an app's stream of frames: {head, data}, a head alone, or [head, data] (frames.py's `item`). */
export function frameOf(x: unknown): { head: Record<string, unknown>; data: Uint8Array | null } {
  let head: unknown, data: unknown;
  if (Array.isArray(x) && x.length === 2) [head, data] = x;
  else if (x && typeof x === "object" && "head" in x && Object.keys(x).every((k) => k === "head" || k === "data"))
    ({ head, data } = x as { head: unknown; data: unknown });
  else [head, data] = [x, null];
  if (!head || typeof head !== "object" || Array.isArray(head))
    throw new TypeError(`a frame's head is a JSON object, not ${head === null ? "NoneType" : typeof head}`);
  if (data !== null && data !== undefined && !(data instanceof Uint8Array))
    throw new TypeError(`a frame's data is bytes or None, not ${typeof data}`);
  return { head: head as Record<string, unknown>, data: (data as Uint8Array | null | undefined) ?? null };
}

/** A frame's bytes, as frames.py's `encode` makes them. */
export function framed(f: { head: Record<string, unknown>; data: Uint8Array | null }): Uint8Array {
  return frameBytes(f.head, f.data);
}

const chunkOf = (i: unknown): Uint8Array => (i instanceof Uint8Array ? i : Buffer.from(String(i), "utf8"));
