// What the panel kit's tests share (lighthouse.test.ts, lighthouse-own.test.ts, lighthouse-modes.test.ts): the kit (lighthouse.js,
// built as the server serves it: build.mjs) loaded as a panel loads it, in a frame whose page and whose own connection
// to the platform the test plays.
import { CALLS, PROTOCOL } from "@lighthouse/protocol";
import { expect } from "vitest";
import { lighthouseJs } from "../build.mjs";

export const KIT = await lighthouseJs();
export const HOST = "http://127.0.0.1:4200";
export const OWN = "http://127.0.0.1:51234";
export const camel = (s: string) => s.replace(/_([a-z])/g, (_, c: string) => c.toUpperCase());
export const STREAMED = new Set([
  ...Object.entries(CALLS)
    .filter(([, c]) => c.stream)
    .map(([n]) => n),
  "requests.stream", // (the panel's connection's own: its backend's frames, lighthouse.stream)
]);

export type Fn = (...a: unknown[]) => unknown;
export type Obj = Record<string, Record<string, Fn>> & { protocol: string; instance: Record<string, unknown> };
export type Posted = { ag: number; id?: number; op: string; args: Record<string, unknown> };
export type Sent = Record<string, unknown> & { id?: number; call?: string; args?: Record<string, unknown> };
export interface Frame {
  posted: Posted[];
  /** What the panel sent over its own connection: each message, its bytes in place. */
  sent: Sent[];
  url: string;
  /** The page's answers, by call (a function of its args), else null; one that throws refuses, a promise is given
   * once it settles. */
  answers: Record<string, (a: Record<string, unknown>) => unknown>;
  /** The connection's, by call: a value, or {error, message}; none, null. */
  served: Record<string, (a: Record<string, unknown>) => unknown>;
  push: (m: Record<string, unknown>, ports?: MessagePort[]) => void;
  /** A message from the platform over the panel's connection (`blob`: its bytes, in the frame after it). */
  tell: (m: Record<string, unknown>, blob?: Uint8Array) => void;
  /** The connection gone, as when the platform restarts. */
  drop: () => void;
  /** An event on the frame's window (a pointer moved, pressed, out of it), as the browser fires it. */
  fire: (kind: string, ev: Record<string, unknown>) => void;
  /** The calls its connection's hello says it serves. */
  socketCalls: string[];
  /** Each connection the panel opened, in order: its URL, and whether the panel closed it. */
  sockets: { url: string; closed: boolean }[];
  Lighthouse: { connect(): Promise<Obj> };
  /** What else the kit put on the page's window, by name (the old kit's AgApp: nothing). */
  globals: string[];
}

/** A message's bytes put back in place: each {"$bytes": [offset, length]} the bytes it stands for. */
function unpack(v: unknown, blob: Uint8Array): Sent {
  const walk = (x: unknown): unknown => {
    if (Array.isArray(x)) return x.map(walk);
    if (!x || typeof x !== "object") return x;
    const at = (x as { $bytes?: [number, number] }).$bytes;
    if (at) return blob.slice(at[0], at[0] + at[1]);
    return Object.fromEntries(Object.entries(x).map(([k, y]) => [k, walk(y)]));
  };
  return walk(v) as Sent;
}

/** An answer of the page's that hands the panel a port with it (a popup's, 1.3). */
export class Ported {
  constructor(
    readonly value: Record<string, unknown>,
    readonly port: MessagePort,
  ) {}
}

/** The kit in a frame of the platform's page, with its own connection: each call answered as `answers` / `served`.
 * `popup`: a frame of a popup's page, kept ready (1.3: `?popup=1`, bound to no instance till it is opened). */
export function frame(opts: { popup?: boolean } = {}): Frame {
  const on: Record<string, (ev: unknown) => void> = {};
  const f = {
    posted: [],
    sent: [],
    answers: {},
    served: {},
    url: "",
    socketCalls: [],
    sockets: [],
  } as unknown as Frame;
  const parent = {
    postMessage(m: Posted, origin: string) {
      expect(origin).toBe(HOST); // never to another origin
      f.posted.push(m);
      if (m.id === undefined || (m as { stream?: boolean }).stream) return; // (a stream of the page's: the test's to push)
      const fn = f.answers[m.op];
      queueMicrotask(() => {
        try {
          const got = fn ? fn(m.args) : null;
          if (got instanceof Promise)
            // (an answer the test holds: given once it settles)
            void got.then(
              (v: unknown) => f.push({ re: m.id, ok: true, value: v }),
              (e: unknown) => f.push({ re: m.id, ok: false, error: (e as Error).message }),
            );
          else if (got instanceof Ported) f.push({ re: m.id, ok: true, value: got.value }, [got.port]);
          else f.push({ re: m.id, ok: true, value: got });
        } catch (e) {
          f.push({ re: m.id, ok: false, error: (e as Error).message });
        }
      });
    },
  };
  const socket: { now: FakeSocket | null } = { now: null };
  let conns = 0;
  let held: Sent | null = null;
  class FakeSocket {
    readyState = 0;
    binaryType = "blob";
    onopen: (() => void) | null = null;
    onmessage: ((ev: { data: unknown }) => void) | null = null;
    onclose: (() => void) | null = null;
    made: { url: string; closed: boolean };
    constructor(url: string) {
      f.url = url;
      socket.now = this;
      this.made = { url, closed: false };
      f.sockets.push(this.made);
      queueMicrotask(() => {
        if (this.readyState === 3) return; // (closed before it opened)
        this.readyState = 1;
        this.onopen?.();
      });
    }
    send(data: string | Uint8Array) {
      if (typeof data !== "string") {
        const m = unpack(held!, data);
        held = null;
        return this.take(m);
      }
      const m = JSON.parse(data) as Sent;
      if (!m.bytes) return this.take(m);
      delete m.bytes;
      held = m;
    }
    close() {
      // (the panel's own close: the platform sees it go, and so does the panel, a moment later)
      this.made.closed = true;
      if (this.readyState === 3) return;
      this.readyState = 3;
      queueMicrotask(() => this.onclose?.());
    }
    take(m: Sent) {
      if (m.hello) {
        const conn = `k${++conns}`;
        return queueMicrotask(() =>
          f.tell({ hello: { protocol: PROTOCOL, calls: f.socketCalls, conn, origin: "http://127.0.0.1:4200" } }),
        );
      }
      f.sent.push(m);
      if (m.id === undefined || !m.call) return;
      const call = m.call;
      if (STREAMED.has(call)) return queueMicrotask(() => f.tell({ reply: m.id, stream: true }));
      queueMicrotask(() => {
        const fn = f.served[call];
        const got = fn ? fn(m.args || {}) : null;
        const failed = !!got && typeof got === "object" && "error" in got;
        f.tell(failed ? { reply: m.id, ...(got as object) } : { reply: m.id, value: got });
      });
    }
  }
  // (each kind's listeners, in order: the kit's own, and those a drag adds and takes away while it goes)
  const listeners: Record<string, ((ev: unknown) => void)[]> = {};
  const win = {
    parent,
    addEventListener: (k: string, fn: (ev: unknown) => void) => (listeners[k] = [...(listeners[k] || []), fn]),
    removeEventListener: (k: string, fn: (ev: unknown) => void) =>
      (listeners[k] = (listeners[k] || []).filter((x) => x !== fn)),
  } as Record<string, unknown>;
  for (const k of ["message", "keydown", "pointerdown", "pointermove", "pointerup", "pointercancel", "pointerleave"])
    on[k] = (ev) => (listeners[k] || []).forEach((fn) => fn(ev));
  f.push = (m, ports) => on.message!({ source: parent, origin: HOST, data: { ag: 1, ...m }, ports: ports || [] });
  f.fire = (kind, ev) => (listeners[kind] || []).forEach((fn) => fn(ev));
  f.drop = () => {
    const s = socket.now!;
    s.readyState = 3;
    s.onclose?.();
  };
  f.tell = (m, blob) => {
    socket.now!.onmessage!({ data: JSON.stringify(blob ? { ...m, bytes: blob.length } : m) });
    if (blob) socket.now!.onmessage!({ data: blob.buffer });
  };
  f.answers._hello = () => ({
    protocol: PROTOCOL,
    instance: { app: "notes", label: "Notes", group: "g", id: "i1", title: "Notes", folder: null },
    native: false,
    spelling: true,
    selection: { gatherer: "g", channel: "c1" },
    theme: { mode: "dark", vars: { "--bg": "#000" } },
    actors: { gatherers: [], home_dir: "/h", cwd: "/w" },
  });
  const loc = {
    search: opts.popup
      ? `?popup=1&host=${encodeURIComponent(HOST)}`
      : `?gatherer=g&instance=i1&host=${encodeURIComponent(HOST)}`,
    origin: OWN,
  };
  new Function("window", "location", "WebSocket", KIT)(win, loc, FakeSocket);
  f.Lighthouse = win.Lighthouse as Frame["Lighthouse"];
  f.globals = Object.keys(win).filter(
    (k) => !["parent", "addEventListener", "removeEventListener", "Lighthouse"].includes(k),
  );
  return f;
}
export const calls = (f: Frame, op: string) => f.posted.filter((m) => m.op === op);
export const sent = (f: Frame, call: string) => f.sent.filter((m) => m.call === call);
export const tick = () => new Promise((r) => setTimeout(r, 0));
