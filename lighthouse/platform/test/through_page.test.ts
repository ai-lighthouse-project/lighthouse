// connections/http/through_page.ts over real HTTP (github issue 2: a platform on another machine, only its page's port
// forwarded where the browser is): the page's port answers each app's panel named by its host name,
// p<its port>.localhost, as the app's own port does -- its files framed by the page on the port the browser named
// (where it is forwarded to another), whose it is read by that page, its backend's writes and its panel's socket taken
// from that name's origin alone -- and refuses such a name that is no app's port, or from a peer elsewhere (a page's
// port listened on beyond this machine), never answering it as the page; the page's own routes as before.
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { WebSocket } from "ws";
import type { Manifest } from "@lighthouse/protocol";
import { Http } from "../src/connections/http/http.ts";
import { throughPage } from "../src/connections/http/through_page.ts";
import { Dispatch } from "../src/connections/dispatch/dispatch.ts";
import { pageConnection } from "../src/connections/dispatch/protocol_connection.ts";
import type { Found, InstalledApps } from "../src/interfaces/installer.ts";
import { Home } from "../src/shared/home_folder.ts";

const tmp = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), "gxt-"));
const write = (rel: string, text: string) => {
  fs.mkdirSync(path.dirname(path.join(tmp, rel)), { recursive: true });
  fs.writeFileSync(path.join(tmp, rel), text);
};
write("static/index.html", "<!doctype html><html><head><!--VENDOR--></head></html>");
write("kit/lighthouse.js", "/* The panel kit */");
write("apps/pane/panel/index.html", "<!doctype html><p>pane</p>");

/** An app whose panels are agent panes (a socket of its panel's names no instance), first party. */
const pane = {
  name: "pane",
  label: "pane",
  folder: path.join(tmp, "apps", "pane"),
  slot: "agent",
  panel: "panel/index.html",
} as unknown as Manifest;
const installed: InstalledApps = {
  found: (): Found => ({ apps: new Map([["pane", pane]]), broken: new Map() }),
  firstParty: () => true,
  origin: () => "lighthouse",
};

const gate = new Dispatch();
const options = (home: Home, host = "127.0.0.1") => ({
  host,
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
    page: (t: Parameters<typeof pageConnection>[1]) => pageConnection(gate, t),
    panel: (_app: string, _i: unknown, _t: unknown, origin: string) => {
      panelOrigins.push(origin);
      return { receive: () => undefined, closed: () => undefined };
    },
  },
  instances: gate.instances,
});
/** the platform's origin each panel's socket was told (lighthouse.origin), in order */
const panelOrigins: string[] = [];

let front: Http;
let appPort = 0;
before(async () => {
  const home = new Home(path.join(tmp, "home"));
  fs.mkdirSync(path.dirname(home.portsFile), { recursive: true });
  front = new Http(options(home));
  await front.start();
  appPort = Number(new URL(front.origin("pane") as string).port);
});
after(async () => {
  await front.close();
  fs.rmSync(tmp, { recursive: true, force: true });
});

/** A request on the page's port (`at`: another port of the test's) with these headers -> its answer. */
function ask(method: string, urlPath: string, headers: Record<string, string>, at = front.port, body?: string) {
  return new Promise<{ status: number; headers: http.IncomingHttpHeaders; body: string }>((resolve, reject) => {
    const r = http.request({ host: "127.0.0.1", port: at, path: urlPath, method, headers }, (res) => {
      let text = "";
      res.on("data", (c) => (text += c));
      res.on("end", () => resolve({ status: res.statusCode as number, headers: res.headers, body: text }));
    });
    r.on("error", reject);
    r.end(body);
  });
}

/** A WebSocket opened on the page's port with this Host and Origin -> "open", or the status it was refused with. */
function socketAt(host: string, origin: string): Promise<string> {
  return new Promise((resolve) => {
    const ws = new WebSocket(`ws://127.0.0.1:${front.port}/_lighthouse/ws`, { origin, headers: { host } });
    ws.once("open", () => (ws.close(), resolve("open")));
    ws.once("unexpected-response", (_req, res) => resolve(String(res.statusCode)));
    ws.once("error", (e) => resolve(`error ${e.message}`));
  });
}

describe("(github issue 2) an app's panel through the page's port", () => {
  it("reads a request's Host: an app's name on this machine, a refusal, or none", () => {
    const isApp = (p: number) => p === 40439;
    assert.deepEqual(throughPage("p40439.localhost:4331", "127.0.0.1", isApp), {
      port: 40439,
      origin: "http://p40439.localhost:4331",
      pagePort: 4331,
    });
    assert.deepEqual(throughPage("P40439.LOCALHOST:5555", "::ffff:127.0.0.1", isApp), {
      port: 40439,
      origin: "http://p40439.localhost:5555",
      pagePort: 5555,
    });
    assert.deepEqual(throughPage("p40439.localhost", "::1", isApp), {
      port: 40439,
      origin: "http://p40439.localhost",
      pagePort: 80,
    });
    assert.equal(throughPage("p40439.localhost:4331", "192.0.2.10", isApp), "refused"); // (a peer elsewhere)
    assert.equal(throughPage("p40440.localhost:4331", "127.0.0.1", isApp), "refused"); // (no app's port)
    assert.equal(
      throughPage("p99999.localhost:4331", "127.0.0.1", () => true),
      "refused",
    ); // (no port at all)
    for (const host of [
      "127.0.0.1:4331",
      "localhost:4331",
      "p40439.localhost.evil.com",
      "x40439.localhost",
      "p0.localhost",
      undefined,
    ])
      assert.equal(throughPage(host, "127.0.0.1", isApp), null, String(host));
  });

  it("answers the app's panel there as its own port does, framed by the page on the port the browser named", async () => {
    for (const named of [front.port, 5555]) {
      const host = `p${appPort}.localhost:${named}`;
      const page = await ask("GET", "/", { host });
      assert.equal(page.status, 200);
      assert.equal(page.body, "<!doctype html><p>pane</p>"); // (the app's panel, not the platform's page)
      const csp = page.headers["content-security-policy"] as string;
      assert.match(csp, new RegExp(`frame-ancestors 'self' http://127\\.0\\.0\\.1:${front.port} `));
      assert.ok(csp.includes(`http://127.0.0.1:${named} http://localhost:${named}`), csp);
      assert.equal(page.headers["origin-agent-cluster"], "?1");
      const kit = await ask("GET", "/_lighthouse/lighthouse.js", { host });
      assert.deepEqual([kit.status, kit.body], [200, "/* The panel kit */"]);
      // whose it is: read by the page on that port, as the page there asks it
      const whose = await ask("GET", "/_lighthouse/whose", { host, origin: `http://127.0.0.1:${named}` });
      assert.equal(JSON.parse(whose.body).lighthouse, front.lighthouse);
      assert.equal(whose.headers["access-control-allow-origin"], `http://127.0.0.1:${named}`);
      const elsewhere = await ask("GET", "/_lighthouse/whose", { host, origin: "http://evil.example" });
      assert.equal(elsewhere.headers["access-control-allow-origin"], undefined);
    }
  });

  it("takes its backend's writes and its panel's socket from that name's origin alone", async () => {
    const host = `p${appPort}.localhost:${front.port}`;
    const own = `http://p${appPort}.localhost:${front.port}`;
    const json = { host, "content-type": "application/json" };
    const fromPage = await ask(
      "POST",
      "/api/x",
      { ...json, origin: `http://127.0.0.1:${front.port}` },
      front.port,
      "{}",
    );
    assert.equal(fromPage.status, 403); // (the platform's page is not the app's panel)
    const fromOwn = await ask("POST", "/api/x", { ...json, origin: own }, front.port, "{}");
    assert.notEqual(fromOwn.status, 403); // (its own: past the origin check -- no backend here to answer it)
    panelOrigins.length = 0;
    assert.equal(await socketAt(host, own), "open");
    assert.deepEqual(panelOrigins, [`http://127.0.0.1:${front.port}`]); // (the platform as the browser names it)
    assert.equal(await socketAt(host, `http://127.0.0.1:${appPort}`), "403"); // (its own port's origin: not this one)
    assert.equal(await socketAt(host, `http://127.0.0.1:${front.port}`), "403");
  });

  it("refuses such a name that is no app's port, never answering it as the page", async () => {
    const free = await new Promise<number>((resolve) => {
      const s = net.createServer().listen(0, "127.0.0.1", () => {
        const p = (s.address() as net.AddressInfo).port;
        s.close(() => resolve(p));
      });
    });
    for (const p of [free, front.port]) {
      const got = await ask("GET", "/", { host: `p${p}.localhost:${front.port}` });
      assert.equal(got.status, 403, String(p));
      assert.ok(!got.body.includes("VENDOR"), "the page's own index");
      assert.equal(await socketAt(`p${p}.localhost:${front.port}`, `http://p${p}.localhost:${front.port}`), "403");
    }
    // the page's own routes, named as before
    const own = await ask("GET", "/_lighthouse/whose", { host: `127.0.0.1:${front.port}` });
    assert.equal(JSON.parse(own.body).lighthouse, front.lighthouse);
  });

  it("refuses it to a peer elsewhere: a page's port listened on beyond this machine passes no network on", async () => {
    const home = new Home(path.join(tmp, "home-wide"));
    fs.mkdirSync(path.dirname(home.portsFile), { recursive: true });
    const wide = new Http(options(home, "0.0.0.0"));
    await wide.start();
    try {
      for (const s of (wide as unknown as { servers: http.Server[] }).servers)
        s.prependListener("connection", (c: net.Socket) =>
          Object.defineProperty(c, "remoteAddress", { value: "192.0.2.10" }),
        );
      const port = Number(new URL(wide.origin("pane") as string).port);
      const host = `p${port}.localhost:${wide.port}`;
      const got = await ask("GET", "/", { host }, wide.port);
      assert.equal(got.status, 403);
      assert.equal(
        await new Promise<string>((resolve) => {
          const ws = new WebSocket(`ws://127.0.0.1:${wide.port}/_lighthouse/ws`, {
            origin: `http://p${port}.localhost:${wide.port}`,
            headers: { host },
          });
          ws.once("open", () => (ws.close(), resolve("open")));
          ws.once("unexpected-response", (_req, res) => resolve(String(res.statusCode)));
          ws.once("error", (e) => resolve(`error ${e.message}`));
        }),
        "403",
      );
    } finally {
      await wide.close();
    }
  });
});
