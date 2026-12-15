// (DESIGN.md, step 28) A connected app's way to Lighthouse, as galaxia_app's dial.py is a Python one's: where Lighthouse is,
// what the app says it is, and a WebSocket to `/apps/connect` carrying the protocol's messages (a text message each, its
// bytes the next one, binary) -- a PipeLike the Session runs over as over a pipe.
//
//   address(url)          `url`, else GALAXIA_URL, else `url` in $GALAXIA_HOME/run/address.json (GALAXIA_HOME set: that
//                         home's alone), else in ~/.galaxia/run/address.json; null: none found
//   manifestData(given)   its app.toml's data: `given` (the data, an app.toml or its folder), else GALAXIA_MANIFEST's,
//                         else ./app.toml
//   manifestFolder(given) the folder that app.toml is in (`given` the data: the current one)
//   panelFile(folder, data, path)  (C4b) the answer to `panel_file`: the file of its panel `path` names (`/` its
//                         entry), under its panel's folder alone -- {status, headers, body}
//   openSocket(address)   the socket, open -> a SocketPipe; rejected: Lighthouse not reached, or it refused
//   closedPipe(why)       a pipe of no connection: the session's before it first connects
import { failure, pack, unpack, type Message } from "@galaxia/protocol";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { parse } from "smol-toml";
import { GalaxiaError } from "./errors.ts";
import type { PipeLike } from "./pipe.ts";

export const PATH = "/apps/connect";
export const URL_ENV = "GALAXIA_URL";
export const HOME_ENV = "GALAXIA_HOME";
export const MANIFEST_ENV = "GALAXIA_MANIFEST";
export const GROUP_ENV = "GALAXIA_GROUP";
export const PLACE_ENV = "GALAXIA_PLACE";
/** what a process an app runs inherits: the app's name -- a child of an app's is no app of its own */
export const CHILD_ENV = "GALAXIA_APP_PARENT";
/** ms before connecting again, its connection lost: the first, the most */
export const AGAIN = [1000, 30_000];

/** A setting by its name (GALAXIA_<X>), else by its name since the rename to Lighthouse (LIGHTHOUSE_<X>): Lighthouse
 * starts an app with the GALAXIA_ names; the new ones are for an app run by hand. */
export const setting = (name: string): string | undefined =>
  process.env[name] || process.env["LIGHTHOUSE_" + name.slice("GALAXIA_".length)] || undefined;

/** Lighthouse's home: GALAXIA_HOME (LIGHTHOUSE_HOME), else ~/.galaxia where that is a folder of its own -- the user's
 * from before the rename -- else ~/.lighthouse (as Lighthouse's core takes it). */
export function homeOf(): string {
  const named = setting(HOME_ENV);
  if (named) return named;
  const old = path.join(os.homedir(), ".galaxia");
  try {
    if (fs.lstatSync(old).isDirectory()) return old;
  } catch {
    // none there: its name now
  }
  return path.join(os.homedir(), ".lighthouse");
}

/** Where Lighthouse is (module doc). */
export function address(url?: string | null): string | null {
  if (url) return url.replace(/\/+$/, "");
  const named = setting(URL_ENV);
  if (named) return named.replace(/\/+$/, "");
  try {
    const said = JSON.parse(fs.readFileSync(path.join(homeOf(), "run", "address.json"), "utf8")) as { url?: unknown };
    return typeof said.url === "string" && said.url ? said.url.replace(/\/+$/, "") : null;
  } catch {
    return null;
  }
}

/** The app's app.toml's data (module doc). GalaxiaError "invalid": none, or not TOML. */
export function manifestData(given?: string | Record<string, unknown> | null): Record<string, unknown> {
  if (given && typeof given === "object") return { ...given };
  const where = String(given || process.env[MANIFEST_ENV] || process.cwd());
  let file = where;
  try {
    if (fs.statSync(where).isDirectory()) file = path.join(where, "app.toml");
  } catch {
    // (a file's path that isn't there: said below)
  }
  let text: string;
  try {
    text = fs.readFileSync(file, "utf8");
  } catch {
    throw new GalaxiaError(
      `no app.toml to say who this app is (${file}): run it in its folder, or give connect() its manifest (or ${MANIFEST_ENV})`,
      "invalid",
    );
  }
  try {
    return parse(text) as Record<string, unknown>;
  } catch (e) {
    throw new GalaxiaError(`${file}: ${(e as Error).message}`, "invalid");
  }
}

/** The folder the app.toml manifestData reads is in: the current one where `given` is the data itself. */
export function manifestFolder(given?: string | Record<string, unknown> | null): string {
  if (given && typeof given === "object") return process.cwd();
  const where = String(given || process.env[MANIFEST_ENV] || process.cwd());
  try {
    if (fs.statSync(where).isDirectory()) return path.resolve(where);
  } catch {
    // (a file's path that isn't there: its folder)
  }
  return path.resolve(path.dirname(where));
}

/** (step 28, C4b) the largest file of its panel sent: one message, and the platform's socket takes no larger */
export const PANEL_FILE_MAX = 32 * 1024 * 1024;
/** a panel's files' media types, by extension (one not here: application/octet-stream) */
const PANEL_MEDIA: Readonly<Record<string, string>> = {
  ".html": "text/html",
  ".htm": "text/html",
  ".js": "text/javascript",
  ".mjs": "text/javascript",
  ".css": "text/css",
  ".json": "application/json",
  ".map": "application/json",
  ".txt": "text/plain",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".gif": "image/gif",
  ".webp": "image/webp",
  ".ico": "image/vnd.microsoft.icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".ttf": "font/ttf",
  ".wasm": "application/wasm",
};

/** (step 28, C4b) The answer to the platform's `panel_file` (galaxia_app's dial.panel_file): the file `urlPath` names
 * (`/`: its [panel] entry) under its panel's folder -- the entry's, in `folder` -- {status, headers, body}. Nothing
 * outside that folder: no `..`, no absolute path, no link out (each resolved first, then held to the folder); else, or
 * none, 404. */
export function panelFile(
  folder: string,
  data: Record<string, unknown>,
  urlPath: string,
): { status: number; headers: Record<string, string>; body: Uint8Array } {
  const answer = (status: number, body: Uint8Array | string, kind = "text/plain; charset=utf-8") => ({
    status,
    headers: { "Content-Type": kind },
    body: typeof body === "string" ? new TextEncoder().encode(body) : body,
  });
  const panel = data.panel;
  const entry = panel && typeof panel === "object" ? (panel as Record<string, unknown>).entry : null;
  if (typeof entry !== "string" || !entry) return answer(404, "no panel");
  try {
    const root = fs.realpathSync(path.join(folder, path.dirname(entry)));
    const rel = String(urlPath || "").replace(/^[/\\]+/, "") || path.basename(entry);
    const full = fs.realpathSync(path.join(root, rel));
    const inside = full === root || full.startsWith(root.replace(/[/\\]+$/, "") + path.sep);
    const st = inside ? fs.statSync(full) : null;
    if (!st || !st.isFile()) return answer(404, "not found");
    if (st.size > PANEL_FILE_MAX) return answer(413, "too large a file for a panel");
    const kind = PANEL_MEDIA[path.extname(full).toLowerCase()] ?? "application/octet-stream";
    return answer(200, fs.readFileSync(full), kind.startsWith("text/") ? `${kind}; charset=utf-8` : kind);
  } catch {
    return answer(404, "not found");
  }
}

/** The protocol over a WebSocket's whole messages (module doc). */
export class SocketPipe implements PipeLike {
  readonly what: string;
  readonly closed: Promise<string>;
  #ws: WebSocket;
  #open = true;
  #why = "";
  #lost: (why: string) => void = () => {};
  #held: Message[] = [];
  #take: ((m: Message) => void) | null = null;
  #first: ((m: Message | null) => void) | null = null;
  #waiting: Record<string, unknown> | null = null;

  constructor(ws: WebSocket, what: string) {
    this.what = what;
    this.#ws = ws;
    this.closed = new Promise((resolve) => {
      this.#lost = resolve;
    });
    ws.binaryType = "arraybuffer";
    ws.addEventListener("message", (ev: MessageEvent) => this.#got(ev.data));
    ws.addEventListener("close", () => this.close("the other side ended"));
    ws.addEventListener("error", () => this.close("the connection failed"));
  }

  get isOpen(): boolean {
    return this.#open;
  }
  get why(): string {
    return this.#why;
  }

  #got(data: unknown): void {
    if (!this.#open) return;
    if (this.#waiting) {
      const m = this.#waiting;
      this.#waiting = null;
      if (data instanceof ArrayBuffer) return this.#deliver(unpack(m as never, new Uint8Array(data)) as Message);
      return this.close("the other side broke the protocol: bytes expected");
    }
    if (typeof data !== "string") return this.close("the other side broke the protocol: bytes with no message");
    let m: Record<string, unknown>;
    try {
      m = JSON.parse(data) as Record<string, unknown>;
    } catch {
      return this.close("the other side broke the protocol: not JSON");
    }
    const n = m.bytes;
    delete m.bytes;
    if (typeof n === "number" && n > 0) this.#waiting = m;
    else this.#deliver((data.includes('"$bytes"') ? unpack(m as never, new Uint8Array(0)) : m) as Message);
  }

  #deliver(m: Message): void {
    if (this.#first) {
      const f = this.#first;
      this.#first = null;
      return f(m);
    }
    if (this.#take) this.#take(m);
    else this.#held.push(m);
  }

  send(m: Message): void {
    if (!this.#open) throw failure("gone", `${this.what} is closed (${this.#why})`);
    const [value, blob] = pack(m as never) as [Record<string, unknown>, Uint8Array | null];
    if (blob && blob.length) value.bytes = blob.length;
    this.#ws.send(JSON.stringify(value));
    if (blob && blob.length) this.#ws.send(blob);
  }

  ready(): Promise<void> | null {
    return null; // (a socket's: its messages queued in order)
  }

  first(): Promise<Message | null> {
    if (this.#held.length) return Promise.resolve(this.#held.shift() as Message);
    if (!this.#open) return Promise.resolve(null);
    return new Promise((resolve) => {
      this.#first = resolve;
      void this.closed.then(() => {
        if (this.#first === resolve) {
          this.#first = null;
          resolve(null);
        }
      });
    });
  }

  each(fn: (m: Message) => void): void {
    this.#take = fn;
    for (const m of this.#held.splice(0)) fn(m);
  }

  close(why = "closed"): void {
    if (!this.#open) return;
    this.#open = false;
    this.#why = why;
    try {
      this.#ws.close(1000);
    } catch {
      // (closed already)
    }
    this.#lost(why);
  }
}

/** The socket to Lighthouse at `where`, open (module doc). */
export function openSocket(where: string, what: string): Promise<SocketPipe> {
  const url = where.replace(/^http/, "ws") + PATH;
  return new Promise((resolve, reject) => {
    let ws: WebSocket;
    try {
      ws = new WebSocket(url);
    } catch (e) {
      return reject(e as Error);
    }
    const pipe = new SocketPipe(ws, what);
    ws.addEventListener("open", () => resolve(pipe), { once: true });
    void pipe.closed.then((why) => reject(new Error(why)));
  });
}

/** A pipe of no connection (module doc): calls over it fail "gone", saying `why`. */
export function closedPipe(why: string, what: string): PipeLike {
  return {
    what,
    closed: Promise.resolve(why),
    isOpen: false,
    why,
    send: () => {
      throw failure("gone", `${what}: ${why}`);
    },
    ready: () => null,
    first: () => Promise.resolve(null),
    each: () => {},
    close: () => {},
  };
}
