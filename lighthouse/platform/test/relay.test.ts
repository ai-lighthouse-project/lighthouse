// connections/http/relay_tunnel.ts over real HTTP (github issue 1: a platform on another machine, only its page's port
// forwarded where the browser is -- the relay there, lighthouse/cli/relay.py, passing each app's port through it): the
// page's port lists the apps' ports and passes a tunnel's bytes to an app's port or its own and back, refuses one
// anywhere else, from a page, to a name rebound to it -- and its routes and tunnels to a peer elsewhere, whatever its
// Host and Origin say (a page's port listened on beyond this machine); whose each origin is, read across origins by
// the platform's own page alone; the relay itself served; an app moved once when asked twice at once, and moved
// where its port is taken where the relay is -- kept, its old port closed, the apps listed again; its panels' sockets
// there ended with it (one through a relay's tunnel too), no other app's or the page's; and the front closing while a
// bind and a move are under way: let end, then closed with the rest, nothing left listening, none begun after.
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { WebSocket } from "ws";
import type { Manifest } from "@lighthouse/protocol";
import { Http, type HttpOptions } from "../src/connections/http/http.ts";
import { fromHere, NOT_HERE } from "../src/connections/http/relay_tunnel.ts";
import { Dispatch } from "../src/connections/dispatch/dispatch.ts";
import { pageConnection } from "../src/connections/dispatch/protocol_connection.ts";
import type { Found, InstalledApps } from "../src/interfaces/installer.ts";
import { Home } from "../src/shared/home_folder.ts";

const tmp = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), "gxr-"));
const write = (rel: string, text: string) => {
  fs.mkdirSync(path.dirname(path.join(tmp, rel)), { recursive: true });
  fs.writeFileSync(path.join(tmp, rel), text);
};
write("static/index.html", "<!doctype html><html><head><!--VENDOR--></head></html>");
write("kit/lighthouse.js", "/* The panel kit */");
write("apps/pane/panel/index.html", "<!doctype html><p>pane</p>");
write("apps/other/panel/index.html", "<!doctype html><p>other</p>");

/** An app whose panels are agent panes (a socket of its panel's names no instance), first party. */
const app = (name: string) =>
  ({
    name,
    label: name,
    folder: path.join(tmp, "apps", name),
    slot: "agent",
    panel: "panel/index.html",
  }) as unknown as Manifest;
const installed: InstalledApps = {
  found: (): Found => ({
    apps: new Map([
      ["pane", app("pane")],
      ["other", app("other")],
    ]),
    broken: new Map(),
  }),
  firstParty: () => true,
  origin: () => "lighthouse",
};

let front: Http;
let options: HttpOptions;
const frontOf = () => new Http(options);
let base = "";
before(async () => {
  const gate = new Dispatch();
  const home = new Home(path.join(tmp, "home"));
  fs.mkdirSync(path.dirname(home.portsFile), { recursive: true });
  options = {
    host: "127.0.0.1",
    port: 0,
    home,
    built: {
      root: tmp,
      static: path.join(tmp, "static"),
      index: path.join(tmp, "static", "index.html"),
      kit: path.join(tmp, "kit"),
      shipped: path.join(tmp, "apps"),
    },
    installed,
    sockets: {
      page: (t) => pageConnection(gate, t),
      panel: () => ({ receive: () => undefined, closed: () => undefined }),
    },
    instances: gate.instances,
  };
  front = frontOf();
  base = await front.start();
});
after(async () => {
  await front.close();
  fs.rmSync(tmp, { recursive: true, force: true });
});

/** A WebSocket open at `url` from `origin` (over `over`, a socket of the test's, where given). */
function opened(url: string, origin: string, over?: net.Socket): Promise<WebSocket> {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(url, { origin, ...(over ? { createConnection: () => over } : {}) });
    ws.once("open", () => resolve(ws));
    ws.once("unexpected-response", (_req, res) => reject(new Error(`refused ${res.statusCode}`)));
    ws.once("error", reject);
  });
}

/** Once `ws` closes (5 s at most: else a failure). */
const closes = (ws: WebSocket): Promise<void> =>
  new Promise((resolve, reject) => {
    if (ws.readyState === WebSocket.CLOSED) return resolve();
    const late = setTimeout(() => reject(new Error("still open")), 5000);
    ws.once("close", () => (clearTimeout(late), resolve()));
  });

/** Whether something listens at 127.0.0.1:`port`. */
const answersAt = (port: number): Promise<boolean> =>
  new Promise((resolve) => {
    const c = net.connect(port, "127.0.0.1");
    c.once("connect", () => (c.destroy(), resolve(true)));
    c.once("error", () => resolve(false));
  });

/** `work`, or a failure saying `what` is still under way after `ms`. */
const within = <T>(ms: number, work: Promise<T>, what: string): Promise<T> =>
  Promise.race([
    work,
    new Promise<never>((_, reject) =>
      setTimeout(() => reject(new Error(`${what}: still under way after ${ms} ms`)), ms).unref(),
    ),
  ]);

/** The front's servers, each until it has closed. */
const serversOf = (f: Http): http.Server[] => (f as unknown as { servers: http.Server[] }).servers;

function ask(method: string, url: string, body?: string, headers: Record<string, string> = {}, port?: number) {
  const u = new URL(url, base);
  return new Promise<{ status: number; headers: http.IncomingHttpHeaders; body: string }>((resolve, reject) => {
    const r = http.request(
      {
        host: "127.0.0.1",
        port: port ?? Number(u.port),
        path: u.pathname + u.search,
        method,
        headers: { host: `127.0.0.1:${port ?? u.port}`, ...headers },
      },
      (res) => {
        let text = "";
        res.on("data", (c) => (text += c));
        res.on("end", () => resolve({ status: res.statusCode as number, headers: res.headers, body: text }));
      },
    );
    r.on("error", reject);
    r.end(body);
  });
}

/** A relay's tunnel asked for on port `at` (relay_tunnel.ts) -> its answer's head, and the socket, open where it is
 * 101. */
function tunnelTo(
  port: number,
  headers: Record<string, string> = {},
  at = front.port,
): Promise<{ head: string; sock: net.Socket }> {
  return new Promise((resolve, reject) => {
    const sock = net.createConnection(at, "127.0.0.1");
    const more = Object.entries({ host: `127.0.0.1:${at}`, ...headers })
      .map(([k, v]) => `${k}: ${v}\r\n`)
      .join("");
    sock.write(
      `GET /_lighthouse/relay?port=${port} HTTP/1.1\r\n${more}connection: upgrade\r\nupgrade: lighthouse-relay\r\n\r\n`,
    );
    let got = "";
    const seen = (c: Buffer) => {
      got += c.toString("latin1");
      const end = got.indexOf("\r\n\r\n");
      if (end < 0) return;
      sock.off("data", seen);
      resolve({ head: got.slice(0, end), sock });
    };
    sock.on("data", seen);
    sock.on("error", reject);
    sock.on("close", () => resolve({ head: got, sock }));
  });
}

/** `request` sent through an open tunnel -> all that comes back till it closes. */
function through(sock: net.Socket, request: string): Promise<string> {
  return new Promise((resolve) => {
    let got = "";
    sock.on("data", (c) => (got += c.toString("utf8")));
    sock.on("close", () => resolve(got));
    sock.write(request);
  });
}

describe("(github issue 1) the relay's side here", () => {
  it("ends a moved app's panels' sockets there, one through a relay's tunnel too -- no other app's, nor the page's", async () => {
    const at = Number(new URL(front.origin("pane") as string).port);
    const ws = (origin: string) => `${origin.replace("http", "ws")}/_lighthouse/ws`;
    const pane = front.origin("pane") as string;
    const direct = await opened(ws(pane), pane);
    const tunnelled = await tunnelTo(at);
    assert.match(tunnelled.head, /^HTTP\/1.1 101 /);
    const through = await opened(ws(pane), pane, tunnelled.sock);
    const other = await opened(ws(front.origin("other") as string), front.origin("other") as string);
    const page = await opened(ws(base), base);
    const json = { "content-type": "application/json" };
    const moved = await ask("POST", "/_lighthouse/relay/move", JSON.stringify({ port: at }), json);
    assert.equal(moved.status, 200);
    await Promise.all([closes(direct), closes(through)]);
    assert.ok(tunnelled.sock.destroyed || (await new Promise((ok) => tunnelled.sock.once("close", ok))));
    assert.deepEqual([other.readyState, page.readyState], [WebSocket.OPEN, WebSocket.OPEN]);
    const now = (JSON.parse(moved.body) as { port: number }).port;
    const again = await opened(ws(front.origin("pane") as string), `http://127.0.0.1:${now}`); // (on its new origin)
    await new Promise((ok) => setTimeout(ok, 50));
    const ports = serversOf(front).map((s) => (s.address() as net.AddressInfo | null)?.port);
    assert.ok(!ports.includes(at)); // (the retired listener closed whole, and let go of)
    assert.equal(await answersAt(at), false);
    for (const w of [other, page, again]) w.close();
  });

  it("closes, as a bind and a move are under way, once they end: what they listen with closed, none begun after", async () => {
    const home = new Home(path.join(tmp, "home-closing"));
    fs.mkdirSync(path.dirname(home.portsFile), { recursive: true });
    const f = new Http({ ...options, home });
    await f.start();
    const at = Number(new URL(f.origin("pane") as string).port);
    const binding = f.listenApps(["late"]); // (its listener made, its bind not yet done)
    const moving = f.move(at);
    const closing = f.close();
    const [bound, moved] = await within(10_000, Promise.all([binding, moving, closing]), "the close, a bind, a move");
    assert.deepEqual(bound, ["late"]);
    const late = f.ports.ports.get("late") as number;
    for (const port of [f.port, at, late, moved as number]) assert.equal(await answersAt(port), false, String(port));
    assert.deepEqual(serversOf(f), []); // (each let go of as it closed: none left out of the close)
    assert.deepEqual(await f.listenApps(["later"]), []);
    await assert.rejects(f.move(late), /closing/);
    assert.equal(f.close(), f.close()); // (asked again: the same close)
  });

  it("lists the page's port and each app's, to this host as named alone", async () => {
    const listed = await ask("GET", "/_lighthouse/relay/ports");
    assert.equal(listed.status, 200);
    const got = JSON.parse(listed.body) as {
      page: number;
      lighthouse: string;
      apps: { app: string; port: number }[];
    };
    assert.equal(got.page, front.port);
    assert.equal(got.lighthouse, front.lighthouse);
    assert.ok(got.apps.some((a) => a.app === "pane" && `http://127.0.0.1:${a.port}` === front.origin("pane")));
    assert.equal((await ask("GET", "/_lighthouse/relay/ports", undefined, { host: "rebound.example" })).status, 403);
  });

  it("says whose it is on the page's origin and each app's, read across origins by its own page alone", async () => {
    const port = Number(new URL(front.origin("pane") as string).port);
    const mine = await ask("GET", "/_lighthouse/whose");
    assert.deepEqual([mine.status, JSON.parse(mine.body)], [200, { lighthouse: front.lighthouse }]);
    assert.match(front.lighthouse, /^[0-9a-f]{24}$/);
    for (const page of [`http://127.0.0.1:${front.port}`, `http://localhost:${front.port}`]) {
      const got = await ask("GET", "/_lighthouse/whose", undefined, { origin: page }, port);
      assert.equal(got.headers["access-control-allow-origin"], page);
      assert.deepEqual(JSON.parse(got.body), { lighthouse: front.lighthouse });
      assert.equal(got.headers["cache-control"], "no-store");
    }
    for (const other of ["https://evil.example", `http://localhost:${front.port + 1}`, "null"]) {
      const got = await ask("GET", "/_lighthouse/whose", undefined, { origin: other }, port);
      assert.equal(got.headers["access-control-allow-origin"], undefined, other);
    }
    assert.equal((await ask("GET", "/_lighthouse/whose", undefined, { host: "rebound.example" }, port)).status, 403);
    assert.equal(frontOf().lighthouse === front.lighthouse, false); // (each platform's its own)
  });

  it("answers its routes and tunnels to this machine alone, whatever a peer elsewhere's Host and Origin say", async () => {
    for (const here of ["127.0.0.1", "127.8.9.10", "::1", "::ffff:127.0.0.1"]) assert.ok(fromHere(here), here);
    for (const there of ["192.0.2.10", "::ffff:192.0.2.10", "10.127.0.1", "fe80::1", "", undefined])
      assert.ok(!fromHere(there), String(there));
    // a platform whose page's port is listened on beyond this machine (its --host), each connection to it from a peer
    // elsewhere (192.0.2.10: an address for documentation) -- as its own connections are told, so no network is needed
    const home = new Home(path.join(tmp, "home-wide"));
    fs.mkdirSync(path.dirname(home.portsFile), { recursive: true });
    const wide = new Http({ ...front.o, host: "0.0.0.0", port: 0, home });
    await wide.start();
    try {
      for (const s of (wide as unknown as { servers: http.Server[] }).servers)
        s.prependListener("connection", (c: net.Socket) =>
          Object.defineProperty(c, "remoteAddress", { value: "192.0.2.10" }),
        );
      const port = Number(new URL(wide.origin("pane") as string).port);
      const json = { "content-type": "application/json", host: `localhost:${wide.port}` };
      const listed = await ask(
        "GET",
        "/_lighthouse/relay/ports",
        undefined,
        { host: `localhost:${wide.port}` },
        wide.port,
      );
      assert.deepEqual([listed.status, JSON.parse(listed.body)], [403, { error: NOT_HERE }]);
      const moved = await ask("POST", "/_lighthouse/relay/move", JSON.stringify({ port }), json, wide.port);
      assert.deepEqual([moved.status, JSON.parse(moved.body)], [403, { error: NOT_HERE }]);
      assert.equal(wide.origin("pane"), `http://127.0.0.1:${port}`); // (not moved)
      for (const to of [port, wide.port])
        assert.match((await tunnelTo(to, { host: `localhost:${wide.port}` }, wide.port)).head, / 403 /);
      const other = await ask("GET", "/_lighthouse/whose", undefined, { host: `localhost:${wide.port}` }, wide.port);
      assert.equal(other.status, 200); // (the page's other routes are its own-page rules' alone, as before)
    } finally {
      await wide.close();
    }
  });

  it("passes a tunnel's bytes to an app's port, or the page's, and back", async () => {
    const port = Number(new URL(front.origin("pane") as string).port);
    const { head, sock } = await tunnelTo(port);
    assert.match(head, /^HTTP\/1.1 101 /);
    assert.match(head, /upgrade: lighthouse-relay/i);
    const blank = await through(
      sock,
      `GET /_lighthouse/blank.html HTTP/1.1\r\nhost: 127.0.0.1:${port}\r\nconnection: close\r\n\r\n`,
    );
    assert.match(blank, /^HTTP\/1.1 200 /);
    assert.match(blank, /origin-agent-cluster: \?1/i);
    assert.match(blank, /<!doctype html>/);
    const page = await tunnelTo(front.port);
    assert.match(page.head, /^HTTP\/1.1 101 /);
    const ports = await through(
      page.sock,
      `GET /_lighthouse/relay/ports HTTP/1.1\r\nhost: localhost:${front.port}\r\nconnection: close\r\n\r\n`,
    );
    assert.match(ports, /^HTTP\/1.1 200 /);
    assert.match(ports, /"app":"pane"/);
  });

  it("refuses a tunnel to any other port, from a page, to a name rebound here, or asked on an app's port", async () => {
    const port = Number(new URL(front.origin("pane") as string).port);
    const other = net.createServer().listen(0, "127.0.0.1"); // (a port of this machine's, no app's)
    await new Promise((ok) => other.once("listening", ok));
    try {
      const refused = async (p: number, headers: Record<string, string> = {}, at?: number) =>
        (await tunnelTo(p, headers, at)).head.split("\r\n")[0];
      assert.match(await refused((other.address() as net.AddressInfo).port), / 403 /);
      assert.match(await refused(port, { origin: `http://localhost:${front.port}` }), / 403 /);
      assert.match(await refused(port, { origin: "null" }), / 403 /);
      assert.match(await refused(port, { host: "rebound.example" }), / 403 /);
      assert.match(await refused(front.port, {}, port), / 403 /);
    } finally {
      other.close();
    }
  });

  it("serves the relay itself, for a machine with no Lighthouse", async () => {
    write("lighthouse/cli/relay.py", "print('the relay')\n");
    const got = await ask("GET", "/relay.py");
    assert.equal(got.status, 200);
    assert.equal(got.headers["content-type"], "text/x-python; charset=utf-8");
    assert.equal(got.body, "print('the relay')\n");
  });

  it("moves an app once when asked twice at once: the second, made after the first, finds no app at that port", async () => {
    const old = Number(new URL(front.origin("pane") as string).port);
    const json = { "content-type": "application/json" };
    const body = JSON.stringify({ port: old });
    const both = await Promise.all([1, 2].map(() => ask("POST", "/_lighthouse/relay/move", body, json)));
    assert.deepEqual(both.map((b) => b.status).sort(), [200, 404]);
    const now = (JSON.parse((both.find((b) => b.status === 200) as { body: string }).body) as { port: number }).port;
    assert.equal(front.origin("pane"), `http://127.0.0.1:${now}`);
    const listening = (front as unknown as { servers: http.Server[] }).servers.filter((s) => s.listening);
    const ports = listening.map((s) => (s.address() as net.AddressInfo).port);
    assert.equal(ports.filter((p) => p === now).length, 1);
    assert.ok(!ports.includes(old));
    assert.deepEqual(ports.sort(), [front.port, ...front.ports.names.keys()].sort()); // (none listening for no app)
  });

  it("moves an app whose port is taken where the relay is: none avoided, kept, its old port closed, the apps listed again", async () => {
    const old = Number(new URL(front.origin("pane") as string).port);
    let rung = 0;
    (front.o as { moved?: () => void }).moved = () => void rung++;
    const json = { "content-type": "application/json" };
    assert.equal((await ask("POST", "/_lighthouse/relay/move", JSON.stringify({ port: 1 }), json)).status, 404);
    assert.equal((await ask("POST", "/_lighthouse/relay/move", JSON.stringify({ port: "x" }), json)).status, 400);
    const page = { ...json, origin: "https://evil.example" };
    assert.equal((await ask("POST", "/_lighthouse/relay/move", JSON.stringify({ port: old }), page)).status, 403);
    assert.equal(rung, 0);
    const moved = await ask("POST", "/_lighthouse/relay/move", JSON.stringify({ port: old, avoid: [old + 1] }), json);
    assert.equal(moved.status, 200);
    const now = (JSON.parse(moved.body) as { port: number }).port;
    assert.ok(now !== old && now !== old + 1);
    assert.equal(front.origin("pane"), `http://127.0.0.1:${now}`);
    assert.equal(rung, 1);
    assert.ok(fs.readFileSync(front.o.home.portsFile, "utf8").includes(`"pane": ${now}`));
    assert.equal((await ask("GET", "/_lighthouse/blank.html", undefined, {}, now)).status, 200);
    await assert.rejects(ask("GET", "/_lighthouse/blank.html", undefined, {}, old));
    assert.match((await tunnelTo(old)).head, / 403 /); // (no app's now)
  });
});
