// THE FRONT (DESIGN.md, step 15, section 2): the only part that speaks HTTP and WebSockets -- a listener on the page's
// port and on each app's (ports.ts), the own-page rules (ownpage.ts), files (files.ts: the page, the kit, panels'
// files, marks, avatars), the sockets' transport (sockets.ts: each socket handed to the gate as a connection), the
// desktop link (desktop.ts). The routes a part registers on the platform's own origin (`routes.add`), each its own;
// what no part answers yet that the Python server answered, "not here yet" (routes.ts). One handler for every port: a
// request is the page's origin's, or the app's whose port it came in on (origins.ts). (Step 28, C4b) An app that
// connected has an origin as an installed app has, its port opened as it connects: its kit and blank page the
// platform's, its panel's own files asked of its process (`connected`'s panelFile) -- an installed app's name always the
// installed app's. Its port is kept under a key of its own (CONNECTED_PORT and its name), so it never gets a port an
// installed app had, nor that origin's browser storage; and each origin answers only its own kind of app.
//
//   new Http(o); await front.start() -> its address; front.listenApps(names); front.listenConnected(name);
//   front.close()
import { randomBytes } from "node:crypto";
import { once } from "node:events";
import http from "node:http";
import nodePath from "node:path";
import type { Duplex } from "node:stream";
import type { Manifest } from "@lighthouse/protocol";
import { WebSocketServer, type WebSocket } from "ws";
import type { Bound, Instances, Sockets } from "../../interfaces/dispatch.ts";
import type { AppApiRequest, DocsOp, Req, Res, Routes } from "../../interfaces/http.ts";
import type { InstalledApps } from "../../interfaces/installer.ts";
import type { MachinesOffered } from "../../interfaces/machines.ts";
import type { Built } from "../../shared/build_paths.ts";
import type { Home } from "../../shared/home_folder.ts";
import { answer, dumps, failure, HttpError, send, unavailable } from "../../shared/http_answers.ts";
import { desktopLink, NO_NATIVE_LINK, type NativeLink } from "./desktop_link.ts";
import { addPageFiles } from "./page_files.ts";
import { APP_MAX_BODY, framed, panelFiles, plain, typeOf, whose, WHOSE } from "./app_origins.ts";
import { MAX_BODY, namedHere, ownPageSocket, refusal } from "./own_page.ts";
import { HOST, listenOn, Ports } from "./app_ports.ts";
import { firstValues, Router } from "./router.ts";
import { HeadlessDisk } from "../../shared/remote_files_disk.ts";
import { serveFile, serveRanges } from "./file_ranges.ts";
import { FilesThere } from "./files_there.ts";
import { follow, SocketTransport } from "./socket_frames.ts";
import { addRelay, asksTunnel, fromHere, tunnel } from "./relay_tunnel.ts";
import { Underway, Upgraded } from "./lifecycle.ts";
import { appOf, THROUGH_REFUSED, type Through } from "./through_page.ts";

/** (37.3a) ms an answer being written as the front closes is given to finish, before its connection is closed */
export const CLOSE_GRACE = 1500;

export const PATH = "/_lighthouse/ws";
/** (step 28, C4b) a connected app's port's key in app_ports.json, before its name: no installed app's name (an app's
 * name has no colon), so a connected app never gets a port an installed app ever had -- an uninstalled app's line is
 * kept, its origin's browser storage with it -- and keeps its own as it connects again */
export const CONNECTED_PORT = "connected:";
/** (step 28) where an app Lighthouse did not start connects, on the page's port */
export const APPS_CONNECT = "/apps/connect";
/** a page on the host's own machine (the addresses a loopback request comes from) */
export const LOOPBACK = new Set(["127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1"]);
/** how long a connection is kept open with nothing asked: a terminal's keys reuse it */
export const IDLE_SECONDS = 120;
/** the largest request line and headers taken (a long query) */
export const MAX_HEAD = 1 << 20;

export interface HttpOptions {
  host: string;
  port: number;
  /** (32.4b) the machines: a file a backend on a full client answered, served by that client's window (files_there.ts) */
  machines?: MachinesOffered | null;
  home: Home;
  built: Built;
  installed: InstalledApps;
  sockets: Sockets;
  /** an instance a panel's socket names, found (relationships/'s, step 15.3) */
  instances: Instances;
  /** the control routes are a test's (--test-control) */
  testControl?: boolean;
  native?: NativeLink;
  /** an app's backend's routes, on its own origin (apps/'s): none, "not here yet" */
  appApi?: (r: AppApiRequest) => Promise<Res>;
  /** (step 28, C4b) the apps that connected (apps/connected.ts): each one's manifest, and a file of its panel asked of
   * its process */
  connected?: {
    manifests(): Map<string, Manifest>;
    panelFile(name: string, path: string): Promise<{ status: number; headers: Record<string, string>; body: Buffer }>;
  };
  /** (relay_tunnel.ts) an app moved to another port, its origin another: the apps listed again */
  moved?: () => void;
}

export class Http implements Routes {
  readonly o: HttpOptions;
  private readonly filesThere: FilesThere;
  private readonly headlessDisk: HeadlessDisk;
  readonly router = new Router();
  readonly ports: Ports;
  readonly wss = new WebSocketServer({
    noServer: true,
    perMessageDeflate: false,
    maxPayload: APP_MAX_BODY * 2,
  });
  /** every server it listens with, each until it has closed (`server`): what the front closing closes */
  private readonly servers: http.Server[] = [];
  /** (relay_tunnel.ts) the relays' tunnels open now: ended as the front closes */
  private readonly tunnels = new Set<Duplex>();
  /** (lifecycle.ts) each app's port's upgraded sockets, ended as a move retires that port */
  private readonly upgraded = new Upgraded();
  /** (lifecycle.ts) its start, the apps' ports' binds and the moves under way, the front closing once they end */
  private readonly underway = new Underway();
  /** (app_origins.ts's WHOSE) this platform's own word, made as it starts: its page's and its apps' origins say it */
  readonly lighthouse = randomBytes(12).toString("hex");
  /** the address it listens on, as a request's Host may name it */
  listening = "";
  port = 0;
  url = "";

  constructor(o: HttpOptions) {
    this.o = o;
    this.ports = new Ports(o.home.portsFile);
    this.filesThere = new FilesThere(() => o.machines);
    this.headlessDisk = new HeadlessDisk(() => o.machines);
    addPageFiles(this.router, o.built, o.installed);
    addRelay(this.router, {
      port: () => this.port,
      apps: () => [...this.ports.names].map(([port, key]): [string, number] => [key, port]),
      move: (port, avoid) => this.move(port, avoid),
      script: nodePath.join(o.built.root, "lighthouse", "cli", "relay.py"),
      lighthouse: this.lighthouse,
    });
    this.router.add("GET", WHOSE, () => answer({ lighthouse: this.lighthouse }), "front");
  }

  /** (relay_tunnel.ts) The app at `port` moved to another port, none of `avoid` -> its new one (null: no app's): its
   * old port's listener closed, its HTTP connections (app_ports.ts) and its upgraded sockets with it (lifecycle.ts)
   * -- its panels' connections there, no other's -- and the apps listed again, its panels on their new origin. None
   * once the front is closing. */
  move(port: number, avoid: number[] = []): Promise<number | null> {
    if (this.underway.closing) return Promise.reject(new Error("the front is closing: no move"));
    const moved = this.ports
      .move(port, () => this.server(), avoid)
      .then((now) => {
        if (now === null) return null;
        this.upgraded.end(port);
        this.o.moved?.();
        return now;
      });
    return this.underway.track(moved);
  }

  /** (32.4c) An op of the shared files of an instance on machine `machine`, asked of its window (files_there.ts). */
  readonly docsThere = (machine: string, op: DocsOp, args: Record<string, unknown>, top: string): Promise<unknown> =>
    this.filesThere.docs(machine, op, args, top);

  /** A part's route on the platform's own origin (module doc). */
  add(
    methods: string | readonly string[],
    path: string,
    handler: (req: Req) => Res | Promise<Res>,
    owner: string,
  ): void {
    this.router.add(methods, path, handler, owner);
  }

  /** Listening on its own port, and each found app's: its address (http://host:port). The routes no part registered
   * that the Python server answers, "not here yet", after every part's own. */
  start(): Promise<string> {
    return this.underway.track(this.startNow());
  }

  private async startNow(): Promise<string> {
    this.port = await listenOn(this.server(), this.o.port, this.o.host);
    const host = this.o.host;
    this.listening = host;
    const shown = ["", "0.0.0.0", "::"].includes(host) ? "127.0.0.1" : host;
    this.url = shown.includes(":") ? `http://[${shown}]:${this.port}` : `http://${shown}:${this.port}`;
    const installed = this.o.installed.found().apps;
    const panelled = [...(this.o.connected?.manifests() ?? [])].filter(([n, m]) => m.panel && !installed.has(n));
    await this.listenApps([...installed.keys(), ...panelled.map(([n]) => CONNECTED_PORT + n)]);
    return this.url;
  }

  /** A port listened on for each app of `names` that has none yet (ports.ts). */
  listenApps(names: Iterable<string>): Promise<string[]> {
    if (this.underway.closing) return Promise.resolve([]); // (none once the front is closing)
    return this.underway.track(this.ports.listen(names, () => this.server()));
  }

  /** (C4b) The port of connected app `name`, under its own key (CONNECTED_PORT), listened on if it has none yet. */
  listenConnected(name: string): Promise<string[]> {
    return this.listenApps([CONNECTED_PORT + name]);
  }

  /** The app's panel's origin (null: none yet): an installed app's, else a connected app's (its own key's). */
  origin(app: string): string | null {
    const connected = !this.o.installed.found().apps.has(app) && !!this.o.connected?.manifests().has(app);
    return this.ports.origin(connected ? CONNECTED_PORT + app : app);
  }

  /** The app a port's key names, as found now: an installed app's (its name), or a connected app's (CONNECTED_PORT and
   * its name, while no app of that name is installed) -- m null: none, so that origin answers nothing. */
  private appAt(key: string): { app: string; m: Manifest | null; connected: boolean } {
    const installed = this.o.installed.found().apps;
    if (!key.startsWith(CONNECTED_PORT)) return { app: key, m: installed.get(key) ?? null, connected: false };
    const app = key.slice(CONNECTED_PORT.length);
    return { app, m: installed.has(app) ? null : (this.o.connected?.manifests().get(app) ?? null), connected: true };
  }

  /** Stopped listening: its start, binds and moves under way let end first (so what they listen with is closed too),
   * then (37.3a) an answer still being made or written given `graceMs` to finish, every connection closed the moment
   * none is (at once where none is: no wait for nothing), or once `graceMs` is out. Asked again: the same close. */
  /** (37.3a) answers being made or written now (`request`); told as each is (`madeOne`) once the front closes */
  private making = 0;
  private madeOne: () => void = () => undefined;

  close(graceMs = CLOSE_GRACE): Promise<void> {
    return this.underway.close(() => this.closeNow(graceMs));
  }

  private closeNow(graceMs: number): Promise<void> {
    for (const ws of this.wss.clients) ws.terminate();
    for (const t of this.tunnels) t.destroy();
    this.upgraded.endAll(); // (those not yet a WebSocket too)
    const servers = [...this.servers];
    const closed = Promise.all(servers.map((s) => new Promise<void>((resolve) => s.close(() => resolve())))).then(
      () => undefined,
    );
    const all = () => {
      for (const s of servers) s.closeAllConnections();
    };
    if (this.making === 0) all();
    else {
      const timer = setTimeout(all, graceMs);
      timer.unref();
      this.madeOne = () => {
        if (this.making === 0) {
          clearTimeout(timer);
          all();
        }
      };
    }
    return closed;
  }

  private server(): http.Server {
    const s = http.createServer({ maxHeaderSize: MAX_HEAD, keepAliveTimeout: IDLE_SECONDS * 1000 }, (req, res) => {
      void this.request(req, res);
    });
    s.keepAliveTimeout = IDLE_SECONDS * 1000;
    s.headersTimeout = 0;
    s.requestTimeout = 0;
    s.on("upgrade", (req, socket, head) => this.upgrade(req, socket, head));
    s.on("clientError", (_err, socket) => socket.destroy());
    this.servers.push(s);
    // (held till it has closed, then let go of: a move's retired listener, those it passed over or could not keep, a
    // kept port found taken -- never one still binding)
    s.once("close", () => {
      const at = this.servers.indexOf(s);
      if (at >= 0) this.servers.splice(at, 1);
    });
    return s;
  }

  // -- HTTP

  private async request(req: http.IncomingMessage, res: http.ServerResponse): Promise<void> {
    this.making += 1; // (37.3a) an answer being made, till it is written (a stream's: till it starts)
    let counted = true;
    const made = () => {
      if (!counted) return;
      counted = false;
      this.making -= 1;
      this.madeOne();
    };
    res.once("close", made);
    let answered: Res & { close?: boolean };
    try {
      const at = appOf(req, this.port, (p) => this.ports.nameAt(p)); // (its key, C4b; or named through the page's port)
      if (at === "refused") answered = (req.resume(), plain(403, THROUGH_REFUSED));
      else answered = at.key ? await this.appRequest(at.key, req, at.via) : await this.pageRequest(req);
    } catch (err) {
      answered = failedWith(err);
    }
    if (answered.stream) {
      made(); // (a stream: never "being made" -- the front closing ends it)
      return this.streamed(res, answered);
    }
    if (answered.file) {
      try {
        if (answered.file.there?.supervisorFile) await this.serveHeadlessFile(req, res, answered);
        else if (answered.file.there)
          await this.filesThere.serve(req, res, answered); // (32.4b: served on its machine)
        else await serveFile(req, res, answered);
      } catch (err) {
        if (!res.headersSent) {
          for (const name of ["content-length", "content-range", "content-disposition"]) res.removeHeader(name);
          const failed = failedWith(err);
          res.statusCode = failed.status;
          for (const [k, v] of Object.entries(failed.headers)) res.setHeader(k, v);
          res.end(failed.body);
        } else res.destroy();
      }
      return;
    }
    res.statusCode = answered.status;
    for (const [k, v] of Object.entries(answered.headers)) res.setHeader(k, v);
    res.setHeader("content-length", answered.body.length);
    if (answered.close) res.setHeader("connection", "close");
    res.end(answered.body);
    if (answered.close) res.once("finish", () => req.socket.destroy());
  }

  private async serveHeadlessFile(req: http.IncomingMessage, res: http.ServerResponse, answer: Res): Promise<void> {
    const file = answer.file?.there;
    if (!file?.supervisorFile) return;
    const {
      machine,
      path,
      folders,
      supervisorFile: { size, mtime, version },
    } = file;
    const client = new AbortController();
    const closed = () => client.abort();
    res.once("close", closed);
    if (res.destroyed) closed();
    try {
      await serveRanges(req, res, answer, size, mtime, async (start, end) => {
        if (end <= start || client.signal.aborted) return;
        for await (const bytes of this.headlessDisk.stream(
          machine,
          "raw",
          { path, root: folders[0], version, start, end },
          client.signal,
        )) {
          if (!res.write(bytes)) await once(res, "drain", { signal: client.signal });
        }
      });
    } catch (error) {
      if (!client.signal.aborted) throw error;
    } finally {
      res.off("close", closed);
    }
  }

  /** An answer sent piece by piece as each comes, until its pieces end or the other side goes; its `close()` once it is
   * over however. */
  private async streamed(res: http.ServerResponse, answered: Res): Promise<void> {
    const s = answered.stream as NonNullable<Res["stream"]>;
    res.statusCode = answered.status;
    for (const [k, v] of Object.entries(answered.headers)) res.setHeader(k, v);
    res.flushHeaders();
    const it = s.pieces[Symbol.asyncIterator]();
    let gone = false;
    res.on("close", () => {
      gone = true;
      void it.return?.();
    });
    try {
      for (;;) {
        const got = await it.next();
        if (got.done || gone) break;
        if (!res.write(got.value))
          await new Promise<void>((ok) => (res.writableNeedDrain ? res.once("drain", ok).once("close", ok) : ok()));
      }
    } catch {
      // (its producer's failure: the body cut off where it was)
    } finally {
      try {
        s.close?.();
      } catch {
        // (its own)
      }
      if (!gone) res.end();
    }
  }

  private parts(req: http.IncomingMessage): {
    path: string;
    query: Record<string, string>;
    headers: Record<string, string>;
  } {
    const raw = req.url || "/";
    const q = raw.indexOf("?");
    let p = q < 0 ? raw : raw.slice(0, q);
    try {
      p = decodeURIComponent(p);
    } catch {
      // (left as it came)
    }
    if (p.startsWith("//")) p = "/" + p.replace(/^\/+/, "");
    const headers: Record<string, string> = {};
    for (const [k, v] of Object.entries(req.headers)) if (v !== undefined) headers[k] = Array.isArray(v) ? v[0] : v;
    return {
      path: p,
      query: firstValues(q < 0 ? "" : raw.slice(q + 1)),
      headers,
    };
  }

  private async pageRequest(req: http.IncomingMessage): Promise<Res & { close?: boolean }> {
    const { path, query, headers } = this.parts(req);
    const method = req.method || "GET";
    const refused = refusal(method, headers, this.listening);
    if (refused) {
      req.resume();
      const res =
        refused.json !== undefined
          ? failure(refused.status, refused.json)
          : send(refused.status, refused.text ?? "", "text/plain");
      return { ...res, close: refused.close };
    }
    const body = method === "GET" ? Buffer.alloc(0) : await readBody(req, MAX_BODY);
    const hungUp = new AbortController(); // (its connection closed before it is answered: Req's `gone`)
    const close = () => hungUp.abort("hung up");
    req.socket.once("close", close);
    const r: Req = {
      method,
      path,
      query,
      headers,
      params: {},
      body,
      port: this.port,
      client: req.socket.remoteAddress || "",
      gone: hungUp.signal,
    };
    try {
      return await this.router.handle(r);
    } catch (err) {
      if (err instanceof HttpError) return failure(err.status, err.message, err.more);
      return failedWith(err);
    } finally {
      req.socket.removeListener("close", close);
    }
  }

  private async appRequest(key: string, req: http.IncomingMessage, via: Through | null = null): Promise<Res> {
    const { path, headers } = this.parts(req);
    const method = req.method || "GET";
    if (!via && !namedHere(headers.host, this.listening)) return plain(403, "only the platform's own page may do that");
    const { app, m, connected } = this.appAt(key); // (an installed app's name: always the installed app's)
    if (!m) return plain(404, "no such app");
    const origin = via ? via.origin : this.ports.origin(key);
    if (path === "/api" || path.startsWith("/api/")) {
      if (method !== "GET" && headers.origin !== origin) return plain(403, "only the app's own panel may do that");
      let body: Buffer;
      try {
        body = await readBody(req, APP_MAX_BODY);
      } catch {
        return plain(413, "too large a request");
      }
      if (!this.o.appApi) return failure(501, `${app}'s backend: none here`);
      const raw = req.url || "/";
      return this.o.appApi({
        app,
        method,
        path: path === "/api" ? "" : path.slice("/api/".length),
        query: raw.includes("?") ? raw.slice(raw.indexOf("?") + 1) : "",
        headers,
        body,
        client: req.socket.remoteAddress || "",
        port: this.port,
      });
    }
    req.resume();
    if (path === WHOSE && method === "GET") return whose(this.lighthouse, headers.origin, this.port, via?.pagePort);
    if (connected && method === "GET" && !path.startsWith("/_lighthouse/"))
      return this.connectedPanel(app, path, via?.pagePort);
    return panelFiles(m, method, path, this.o.built.kit, this.port, via?.pagePort);
  }

  /** (C4b) A file of a connected app's panel: its process's answer, framed as an installed app's panel's files are. */
  private async connectedPanel(app: string, path: string, alsoAt?: number): Promise<Res> {
    const got = await (this.o.connected as NonNullable<HttpOptions["connected"]>).panelFile(app, path);
    const kind = Object.entries(got.headers).find(([k]) => k.toLowerCase() === "content-type")?.[1] ?? typeOf(path);
    return send(got.status, got.body, kind, "no-store", framed(this.port, alsoAt));
  }

  // -- WebSockets

  private upgrade(req: http.IncomingMessage, socket: Duplex, head: Buffer): void {
    const { path, headers } = this.parts(req);
    const raw = req.url || "/";
    const query = new URLSearchParams(raw.includes("?") ? raw.slice(raw.indexOf("?") + 1) : "");
    const refuse = () => {
      socket.write("HTTP/1.1 403 Forbidden\r\nconnection: close\r\ncontent-length: 0\r\n\r\n");
      socket.destroy();
    };
    const at = appOf(req, this.port, (p) => this.ports.nameAt(p)); // (its key, C4b; or named through the page's port)
    if (at === "refused") return refuse();
    const { key, via } = at;
    if (!key && asksTunnel(path, headers)) {
      // (relay_tunnel.ts) a relay's tunnel: on the page's port, from this machine (a forwarded port's end), from no
      // page, to this host as named, to an app's port or the page's -- nothing else
      const to = Number(query.get("port"));
      const page = to === this.port;
      if (req.socket.localPort !== this.port || !fromHere(req.socket.remoteAddress)) return refuse();
      if (headers.origin || !namedHere(headers.host, this.listening)) return refuse();
      if (!page && !this.ports.nameAt(to)) return refuse();
      return tunnel(socket, head, page ? this.pageHost() : HOST, to, this.tunnels);
    }
    if (key) {
      // an app's panel's own connection: on its port, to this host as named, from its own origin, naming an instance
      // of that app open in its group -- or none, an agent pane's (an app whose panels are agent panes)
      // (through the page's port: named by its host name, from this machine, its origin that name's)
      const { app, m } = this.appAt(key);
      const hostOk = via ? true : namedHere(headers.host, this.listening);
      if (!m || path !== PATH || !hostOk || headers.origin !== (via ? via.origin : this.ports.origin(key)))
        return refuse();
      const name = via ? "127.0.0.1" : hostOf(headers.host) || "127.0.0.1";
      const pagePort = via ? via.pagePort : this.port; // (the platform's origin as the browser names it)
      this.upgraded.hold(via ? via.port : (req.socket.localPort ?? 0), socket); // (ended if a move retires that port)
      const accept = (instance: Bound | null) =>
        this.wss.handleUpgrade(req, socket, head, (ws) => {
          const t = new SocketTransport(ws);
          const c = this.o.sockets.panel(
            app,
            instance,
            t,
            `http://${name}:${pagePort}`,
            LOOPBACK.has(req.socket.remoteAddress || ""),
          );
          if (!c) return ws.close(1008);
          follow(ws, c);
        });
      const named = query.get("instance");
      if (named) {
        // (its group read first where this platform has not read it yet: a page reloaded after a restart opens its
        // panels before anything else asks of their groups)
        this.o.instances.found(app, { id: named, gatherer: query.get("gatherer") || "" }).then(accept, refuse);
        return;
      }
      if (!this.agentPane(app)) return refuse();
      accept(null);
      return;
    }
    if (path === PATH) {
      if (!ownPageSocket(headers, this.listening)) return refuse();
      this.wss.handleUpgrade(req, socket, head, (ws: WebSocket) =>
        follow(ws, this.o.sockets.page(new SocketTransport(ws))),
      );
      return;
    }
    if (path === APPS_CONNECT) {
      // (step 28) an app Lighthouse did not start, connecting: no page's (a browser always says its Origin), to this
      // host as named -- its messages as a panel's socket carries them
      const sockets = this.o.sockets;
      if (!sockets.app || headers.origin || !namedHere(headers.host, this.listening)) return refuse();
      this.wss.handleUpgrade(req, socket, head, (ws) => {
        const c = sockets.app ? sockets.app(new SocketTransport(ws)) : null;
        if (!c) return ws.close(1008);
        follow(ws, c);
      });
      return;
    }
    if (path === "/api/desktop") {
      if (headers.origin || !namedHere(headers.host, this.listening)) return refuse();
      this.wss.handleUpgrade(req, socket, head, (ws) =>
        desktopLink(ws, this.o.home.tokenFile, this.o.native ?? NO_NATIVE_LINK),
      );
      return;
    }
    refuse();
  }

  /** Where this host's page is connected to here: the address it listens on (any: 127.0.0.1). */
  private pageHost(): string {
    const host = this.o.host;
    return ["", "0.0.0.0", "::"].includes(host) ? "127.0.0.1" : host;
  }

  /** Whether `app`'s panels are agent panes: its manifest's `[panel] slot` is "agent", and it is first party. */
  private agentPane(app: string): boolean {
    const m = this.o.installed.found().apps.get(app);
    return !!m && m.slot === "agent" && this.o.installed.firstParty(m);
  }
}

/** A Host header's name, its port left off (as the panel names this host). */
function hostOf(host: string | undefined): string {
  return (host || "").replace(/:[0-9]*$/, "");
}

/** A request's body, at most `limit` bytes (more: an Error). */
function readBody(req: http.IncomingMessage, limit: number): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    let size = 0;
    req.on("data", (c: Buffer) => {
      size += c.length;
      if (size > limit) {
        req.removeAllListeners("data");
        req.resume();
        reject(new Error("too large"));
        return;
      }
      chunks.push(c);
    });
    req.on("end", () => resolve(Buffer.concat(chunks)));
    req.on("error", reject);
  });
}

export { HOST, dumps };

/** A request's error answered: a service it needs not answering (the database service: step 38.3), 503 and its
 * plain words -- not a stack's name; the next request works once it is back; any other, 500 and its name and message. */
function failedWith(err: unknown): Res {
  const down = unavailable(err);
  if (down !== null) return failure(503, down, { unavailable: true });
  return failure(500, `${(err as Error)?.name || "Error"}: ${(err as Error)?.message ?? err}`);
}
