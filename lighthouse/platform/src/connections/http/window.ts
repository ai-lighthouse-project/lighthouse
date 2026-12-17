// THE WINDOW (DESIGN.md, "Step 27", 2): the platform run onto a main on another machine -- `platform.mjs --window
// <folder>`, a process of this home's supervisor (machines/' machines.connect starts it). It holds none of Lighthouse's
// data: it serves the page and each app's origin on ports of its own (their ports kept in <folder>/app_ports.json, the
// page's as the app "", so each origin -- and what the browser keeps for it -- is the same next time; each kept under the
// main's own key for it, a connected app's `connected:<name>` (http.ts's CONNECTED_PORT), so it never gets the port, and
// the browser's storage, an app of its name installed and uninstalled had), and passes every
// request and socket to the main's port of the same app on its machine and back: each connection a supervisor
// `connect` there, through the machine's link (its supervisor's socket on this home, run/machines/<name>/, said in
// <folder>/window.json; the window's own supervisor token, which may connect). The main's origins are made the
// window's on the way to the page and back (window_origins.ts), so neither knows of the other.
//
// THE DESKTOP APP'S LINK: the desktop app connects to the window's /api/desktop with the window's token
// (<folder>/run/desktop-token, as a home's); the window connects to the main's with the main's -- read there once, made
// there if the main has none yet -- and passes each message both ways, so a Browser of the main draws its pages in this
// machine's desktop app.
//
// Its address: <folder>/run/address.json ({url, pid}), once it listens; gone as it stops. The main out of reach: each
// request answered 502, "<machine> is not reachable now".
//
//     windowMain(argv, supervisorOf)   `--window <folder>`: served until stopped -> -1 (or an exit code)
//     Window                           the window itself: start() -> its address; close()
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import type { Duplex } from "node:stream";
import { WebSocket, WebSocketServer, type RawData } from "ws";
import type { DocsHere } from "../../interfaces/http.ts";
import type { SupervisorCalls } from "../../interfaces/services.ts";
import { writeJson } from "../../shared/home_folder.ts";
import { Ports } from "./app_ports.ts";
import { appToken, desktopLink, type NativeLink } from "./desktop_link.ts";
import { CONNECTED_PORT } from "./http.ts";
import { namedHere } from "./own_page.ts";
import { FilesHere } from "./files_there.ts";
import { appsIn, Lines, rewritable, WindowOrigins } from "./window_origins.ts";

/** What a window is told (<folder>/window.json): the main's machine, its page's port there, and that machine's
 * supervisor's socket on this home; (32.4b) `as`, a full client's window: this client's name on its server, where a
 * file of a backend here is served (files_there.ts). */
export interface WindowSpec {
  machine: string;
  port: number;
  socket: string;
  as?: string;
}

export const SPEC = "window.json";

/** What a window is made of: its folder, its spec, its supervisor (the main's machine's, through the link), its lines
 * said -- and (32.4c) the shared files' reads of an instance here (files/there.ts's `docsHere`, from main.ts). */
export interface WindowOptions {
  folder: string;
  spec: WindowSpec;
  sup: SupervisorCalls;
  say: (line: string) => void;
  docs?: DocsHere | null;
}
/** seconds between two reads of the main's apps (an app installed there gets its port here) */
export const APPS_AGAIN = 15;
/** seconds a port a main's text names that is no app's is not looked for again */
export const NOT_AN_APP = 30;
/** the largest request or answer body a window rewrites (larger: passed as it is) */
export const MAX_REWRITTEN = 50_000_000;
/** the largest WebSocket message */
const MAX_MESSAGE = 100_000_000;
/** what reads the main's desktop token there, made if it has none: its home ($1) */
const TOKEN = `f="$1/run/desktop-token"
if [ ! -s "$f" ]; then
  umask 077; mkdir -p "$1/run"; t="$f.$$"
  python3 -c 'import secrets, sys; sys.stdout.write(secrets.token_urlsafe(32))' >"$t" && mv -n "$t" "$f"; rm -f "$t"
fi
cat "$f"`;
const DROPPED = ["connection", "keep-alive", "proxy-connection", "transfer-encoding", "upgrade", "accept-encoding"];
const HANDSHAKE = ["sec-websocket-key", "sec-websocket-version", "sec-websocket-extensions", "sec-websocket-protocol"];

/** An agent whose every connection is a supervisor `connect` on the main's machine. */
class Through extends http.Agent {
  private readonly up: (port: number) => Promise<Duplex>;

  constructor(up: (port: number) => Promise<Duplex>, keepAlive: boolean) {
    super({ keepAlive, maxSockets: 64 });
    this.up = up;
  }

  override createConnection(
    options: http.ClientRequestArgs,
    made?: (err: Error | null, socket: Duplex) => void,
  ): Duplex | undefined {
    this.up(Number(options.port)).then(
      (s) => made?.(null, s.resume()), // (the supervisor's raw stream comes paused: nothing comes before a request)
      (err: Error) => made?.(err, undefined as unknown as Duplex),
    );
    return undefined;
  }
}

const text = (data: RawData): string =>
  (Array.isArray(data) ? Buffer.concat(data) : Buffer.from(data as ArrayBuffer)).toString("utf8");
const closable = (code: number): number =>
  code >= 1000 && code < 5000 && ![1004, 1005, 1006, 1015].includes(code) ? code : 1000;

function read(stream: NodeJS.ReadableStream): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    stream.on("data", (c: Buffer) => chunks.push(c));
    stream.on("end", () => resolve(Buffer.concat(chunks)));
    stream.on("error", reject);
  });
}

export class Window {
  readonly origins = new WindowOrigins();
  readonly ports: Ports;
  readonly files: FilesHere;
  private readonly http: Through;
  private readonly upgrades: Through;
  private servers: http.Server[] = [];
  private notApps = new Map<number, number>(); // a port that is no app's -> when it was last looked for
  private reading: Promise<void> | null = null;
  private timer: NodeJS.Timeout | null = null;
  private token: Promise<string> | null = null;
  readonly o: WindowOptions;
  url = "";

  constructor(o: WindowOptions) {
    this.o = o;
    this.ports = new Ports(path.join(o.folder, "app_ports.json"));
    this.files = new FilesHere(o.folder, o.spec.as, o.docs ?? null);
    const up = async (port: number) => {
      try {
        return await o.sup.connect({ port });
      } catch (err) {
        throw new Error(`${o.spec.machine} is not reachable now (${(err as Error).message})`, { cause: err });
      }
    };
    this.http = new Through(up, true);
    this.upgrades = new Through(up, false);
  }

  get tokenFile(): string {
    return path.join(this.o.folder, "run", "desktop-token");
  }

  get addressFile(): string {
    return path.join(this.o.folder, "run", "address.json");
  }

  /** Listening on its page's port and each app's of the main: its address. */
  async start(): Promise<string> {
    this.files.start(); // (32.4b: its files token, anew)
    await this.ports.listen([""], () => this.server());
    const page = this.ports.ports.get("") as number;
    this.origins.set("", this.o.spec.port, page);
    this.url = `http://127.0.0.1:${page}`;
    await this.readApps().catch((err: Error) => this.o.say(`window: the main's apps not read yet (${err.message})`));
    this.timer = setInterval(() => void this.readApps().catch(() => undefined), APPS_AGAIN * 1000);
    this.timer.unref();
    fs.mkdirSync(path.dirname(this.addressFile), { recursive: true, mode: 0o700 });
    appToken(this.tokenFile); // (its desktop token made now: the desktop app reads it as it opens the window)
    writeJson(this.addressFile, { url: this.url, pid: process.pid, machine: this.o.spec.machine });
    return this.url;
  }

  async close(): Promise<void> {
    if (this.timer) clearInterval(this.timer);
    try {
      const kept = JSON.parse(fs.readFileSync(this.addressFile, "utf8")) as { pid?: number };
      if (kept.pid === process.pid) fs.rmSync(this.addressFile, { force: true });
    } catch {
      // (none)
    }
    this.http.destroy();
    this.upgrades.destroy();
    await Promise.all(
      this.servers.map(
        (s) =>
          new Promise<void>((resolve) => {
            s.close(() => resolve());
            s.closeAllConnections();
          }),
      ),
    );
  }

  /** The main's apps read (GET /api/apps there), each given its port here: one read at a time. */
  readApps(): Promise<void> {
    this.reading ??= this.getJson("/api/apps")
      .then((got) => this.learnApps(got))
      .finally(() => (this.reading = null));
    return this.reading;
  }

  private async learnApps(got: unknown): Promise<void> {
    for (const { name, port, connected } of appsIn(got)) {
      if (!name) continue;
      const key = connected ? CONNECTED_PORT + name : name; // (the main's key for its port: http.ts's)
      await this.ports.listen([key], () => this.server());
      const mine = this.ports.ports.get(key);
      if (mine && this.origins.windowOf(port) !== mine) this.origins.set(key, port, mine);
    }
  }

  /** Before a main's text is rewritten: each port it names that is not known looked for among its apps (an app
   * installed since), at most once in NOT_AN_APP s each. */
  private async learn(said: string): Promise<void> {
    const now = Date.now();
    const unknown = this.origins.unknownIn(said).filter((p) => now - (this.notApps.get(p) ?? 0) > NOT_AN_APP * 1000);
    if (!unknown.length) return;
    await this.readApps().catch(() => undefined);
    for (const p of unknown) if (this.origins.windowOf(p) === null) this.notApps.set(p, now);
  }

  private getJson(at: string): Promise<unknown> {
    const port = this.o.spec.port;
    return new Promise((resolve, reject) => {
      const req = http.get(
        { agent: this.http, host: "127.0.0.1", port, path: at, headers: { host: `127.0.0.1:${port}` } },
        (r) => {
          read(r).then((b) => {
            if ((r.statusCode ?? 500) >= 300) return reject(new Error(`${at}: ${r.statusCode}`));
            try {
              resolve(JSON.parse(b.toString("utf8")));
            } catch (err) {
              reject(err as Error);
            }
          }, reject);
        },
      );
      req.on("error", reject);
    });
  }

  private server(): http.Server {
    const s = http.createServer((req, res) => void this.request(req, res));
    s.keepAliveTimeout = 120_000;
    s.headersTimeout = 0;
    s.requestTimeout = 0;
    s.on("upgrade", (req: http.IncomingMessage, socket: Duplex, head: Buffer) => this.upgrade(req, socket, head));
    s.on("clientError", (_err, socket) => socket.destroy());
    this.servers.push(s);
    return s;
  }

  /** The page's headers as the main takes them: to its own port, each of the window's origins the main's. */
  private headersIn(h: http.IncomingHttpHeaders, port: number): Record<string, string | string[]> {
    const out: Record<string, string | string[]> = {};
    for (const [k, v] of Object.entries(h)) {
      if (v === undefined || DROPPED.includes(k)) continue;
      out[k] = Array.isArray(v) ? v.map((x) => this.origins.in(x)) : this.origins.in(v);
    }
    out.host = `127.0.0.1:${port}`;
    this.files.passed(out); // (32.4b: none of the page's own of OURS; this client's name)
    return out;
  }

  /** The main's headers as the page takes them: each of its origins the window's. */
  private headersOut(h: http.IncomingHttpHeaders): Record<string, string | string[]> {
    const out: Record<string, string | string[]> = {};
    for (const [k, v] of Object.entries(h)) {
      if (v === undefined || DROPPED.includes(k)) continue;
      out[k] = Array.isArray(v) ? v.map((x) => this.origins.out(x)) : this.origins.out(v);
    }
    return out;
  }

  // -- HTTP

  private async request(req: http.IncomingMessage, res: http.ServerResponse): Promise<void> {
    const port = this.origins.mainOf(req.socket.localPort ?? 0);
    if (port === null) return void res.writeHead(404, { "content-type": "text/plain" }).end("no such app here");
    if (!namedHere(req.headers.host, "127.0.0.1"))
      return void res.writeHead(403, { "content-type": "text/plain" }).end("only the platform's own page may do that");
    if (req.socket.localPort === this.ports.ports.get("") && (await this.files.route(req, res))) return; // (32.4b)
    const headers = this.headersIn(req.headers, port);
    const length = Number(req.headers["content-length"] || 0);
    let body: Buffer | null = null;
    if (rewritable(req.headers["content-type"]) && length > 0 && length <= MAX_REWRITTEN) {
      body = Buffer.from(this.origins.in((await read(req)).toString("utf8")), "utf8");
      headers["content-length"] = String(body.length);
    }
    const up = http.request({ agent: this.http, host: "127.0.0.1", port, method: req.method, path: req.url, headers });
    up.on("response", (r) => void this.answer(r, res, req).catch(() => res.destroy()));
    up.on("error", (err) => {
      if (res.headersSent) return void res.destroy();
      res.writeHead(502, { "content-type": "text/plain; charset=utf-8" }).end(err.message);
    });
    res.on("close", () => {
      if (!res.writableFinished) up.destroy();
    });
    if (body) up.end(body);
    else req.pipe(up);
  }

  private async answer(r: http.IncomingMessage, res: http.ServerResponse, req: http.IncomingMessage): Promise<void> {
    const status = r.statusCode ?? 502;
    const headers = this.headersOut(r.headers);
    res.on("close", () => r.destroy());
    if (await this.files.intercept(r, req, res, headers)) return; // (32.4b: a file on this machine, served here)
    if (!rewritable(r.headers["content-type"]) || r.headers["content-encoding"]) {
      res.writeHead(status, headers);
      r.pipe(res);
      return;
    }
    const length = r.headers["content-length"];
    if (length !== undefined && Number(length) <= MAX_REWRITTEN) {
      const said = (await read(r)).toString("utf8");
      await this.learn(said);
      const out = Buffer.from(this.origins.out(said), "utf8");
      res.writeHead(status, { ...headers, "content-length": String(out.length) }).end(out);
      return;
    }
    // a stream (server-sent events, chunks): rewritten a whole line at a time, as it comes
    delete headers["content-length"];
    res.writeHead(status, headers);
    res.flushHeaders();
    const lines = new Lines();
    r.setEncoding("utf8");
    for await (const chunk of r as AsyncIterable<string>) {
      const said = lines.push(chunk);
      if (!said) continue;
      await this.learn(said);
      res.write(this.origins.out(said));
    }
    const rest = lines.end();
    if (rest) await this.learn(rest);
    res.end(rest ? this.origins.out(rest) : undefined);
  }

  // -- WebSockets

  private upgrade(req: http.IncomingMessage, socket: Duplex, head: Buffer): void {
    const local = req.socket.localPort ?? 0;
    const port = this.origins.mainOf(local);
    const refuse = (status: string) => {
      socket.write(`HTTP/1.1 ${status}\r\nconnection: close\r\ncontent-length: 0\r\n\r\n`);
      socket.destroy();
    };
    if (port === null || !namedHere(req.headers.host, "127.0.0.1")) return refuse("403 Forbidden");
    const where = (req.url || "/").split("?")[0];
    if (where === "/api/desktop" && local === this.ports.ports.get("")) {
      if (req.headers.origin) return refuse("403 Forbidden");
      new WebSocketServer({ noServer: true, perMessageDeflate: false, maxPayload: MAX_MESSAGE }).handleUpgrade(
        req,
        socket,
        head,
        (ws) => desktopLink(ws, this.tokenFile, this.desktopThrough()),
      );
      return;
    }
    const headers = this.headersIn(req.headers, port);
    for (const k of HANDSHAKE) delete headers[k];
    const protocols = String(req.headers["sec-websocket-protocol"] || "")
      .split(",")
      .map((p) => p.trim())
      .filter(Boolean);
    const up = new WebSocket(`ws://127.0.0.1:${port}${req.url || "/"}`, protocols, {
      agent: this.upgrades,
      headers: headers as Record<string, string>,
      perMessageDeflate: false,
      maxPayload: MAX_MESSAGE,
    });
    let opened = false;
    up.once("open", () => {
      opened = true;
      const wss = new WebSocketServer({
        noServer: true,
        perMessageDeflate: false,
        maxPayload: MAX_MESSAGE,
        handleProtocols: () => up.protocol || false,
      });
      wss.handleUpgrade(req, socket, head, (client) => this.joined(client, up));
    });
    up.once("unexpected-response", (_q, r) => {
      opened = true;
      refuse(`${r.statusCode ?? 502} ${r.statusMessage || "Refused"}`);
      up.terminate();
    });
    up.on("error", (err) => {
      if (!opened) refuse(`502 ${err.message.replace(/[\r\n]+/g, " ").slice(0, 200)}`);
    });
    socket.on("error", () => up.terminate());
  }

  /** A page's socket and the main's, joined: each text message rewritten, in order; either's close the other's. */
  private joined(client: WebSocket, up: WebSocket): void {
    let order = Promise.resolve();
    up.on("message", (data, binary) => {
      order = order.then(async () => {
        if (binary) return client.send(data, { binary: true });
        const said = text(data);
        await this.learn(said);
        if (client.readyState === WebSocket.OPEN) client.send(this.origins.out(said));
      });
    });
    client.on("message", (data, binary) => {
      if (up.readyState !== WebSocket.OPEN) return;
      if (binary) up.send(data, { binary: true });
      else up.send(this.origins.in(text(data)));
    });
    up.on("close", (code, reason) => void order.then(() => client.close(closable(code), reason)));
    client.on("close", (code, reason) => up.close(closable(code), reason));
    up.on("error", () => client.terminate());
    client.on("error", () => up.terminate());
  }

  // -- the desktop app's link

  /** The main's desktop token, read there once (its home from its /api/home), made there if it has none. */
  private mainToken(): Promise<string> {
    this.token ??= (async () => {
      const home = String(((await this.getJson("/api/home")) as { home?: unknown }).home || "");
      if (!home.startsWith("/")) throw new Error("the main said no home");
      const sup = this.o.sup;
      if (!sup.output) throw new Error("no way to read the main's token");
      const name = `window-token-${randomBytes(4).toString("hex")}`;
      await sup.start({
        name,
        argv: ["/bin/sh", "-c", TOKEN, "lighthouse-window", home],
        env: { PATH: "/usr/local/bin:/usr/bin:/bin" },
        cwd: "/",
        output: "ring",
        restart: "never",
      });
      try {
        const code = await sup.wait(name, 30);
        const said = (await sup.output(name)).toString("utf8").trim();
        if (code !== 0 || !said) throw new Error(`the main's token not read (exit ${code})`);
        return said;
      } finally {
        await sup.collect(name).catch(() => null);
      }
    })().catch((err: Error) => {
      this.token = null;
      throw err;
    });
    return this.token;
  }

  /** The desktop app's link passed to the main's, its first message the main's token (module doc). */
  private desktopThrough(): NativeLink {
    return (send, close) => {
      const held: string[] = [];
      let up: WebSocket | null = null;
      let ended = false;
      this.mainToken().then(
        (token) => {
          if (ended) return;
          const ws = (up = new WebSocket(`ws://127.0.0.1:${this.o.spec.port}/api/desktop`, {
            agent: this.upgrades,
            perMessageDeflate: false,
            maxPayload: MAX_MESSAGE,
          }));
          ws.on("open", () => {
            ws.send(token);
            for (const m of held.splice(0)) ws.send(m);
          });
          ws.on("message", (data, binary) => {
            if (!binary) send(text(data));
          });
          ws.on("close", () => close());
          ws.on("error", () => close());
        },
        (err: Error) => {
          this.o.say(`window: the desktop app's link not passed on (${err.message})`);
          close();
        },
      );
      return (said) => {
        if (said === null) {
          ended = true;
          up?.close();
        } else if (up?.readyState === WebSocket.OPEN) up.send(said);
        else held.push(said);
      };
    };
  }
}

/** `--window <folder>` (module doc): served until stopped -> -1; 2: not run by a supervisor or no window.json. */
export async function windowMain(
  argv: string[],
  supervisorOf: (at: { socket: string; token: string }) => SupervisorCalls,
  say: (line: string) => void = (line) => process.stderr.write(`${line}\n`),
  docs: DocsHere | null = null,
): Promise<number> {
  const folder = path.resolve(argv[0] || ".");
  const token = process.env.LIGHTHOUSE_SUPERVISOR_TOKEN;
  let spec: WindowSpec;
  try {
    spec = JSON.parse(fs.readFileSync(path.join(folder, SPEC), "utf8")) as WindowSpec;
  } catch (err) {
    say(`lighthouse window: ${path.join(folder, SPEC)}: ${(err as Error).message}`);
    return 2;
  }
  if (!token) {
    say("lighthouse window: run by the home's supervisor alone (machines.connect starts it): no token");
    return 2;
  }
  const w = new Window({ folder, spec, sup: supervisorOf({ socket: spec.socket, token }), say, docs });
  const url = await w.start();
  say(`window onto ${spec.machine}'s Lighthouse (its page on port ${spec.port} there): ${url}/`);
  const stop = () => void w.close().then(() => process.exit(0));
  for (const sig of ["SIGTERM", "SIGHUP", "SIGINT"] as const) process.on(sig, stop);
  return -1;
}
