// connections/http/ over real HTTP and WebSockets (connections/http/server.ts), on built files of the test's own: the
// page with its vendored scripts inside it, its files' types and caching, the own-page rules as a browser meets them (a
// body too large: its connection closed), the routes a part registers, each app's origin (its
// panel's files framed, the kit, a write from elsewhere refused, no backend said so), and the sockets' handshakes
// -- the page's from its own origin alone, an agent pane's panel's from its app's origin, the desktop link with the
// home's token alone. (Step 28, C4b) A connected app's origin: its panel's files asked of its process, the kit the
// platform's, an installed app's name always the installed app's, its port under a key of its own -- never one an
// installed app had.
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { WebSocket } from "ws";
import { appToken } from "../src/connections/http/desktop_link.ts";
import { Http } from "../src/connections/http/http.ts";
import { Dispatch } from "../src/connections/dispatch/dispatch.ts";
import { pageConnection, panelConnection } from "../src/connections/dispatch/protocol_connection.ts";
import { PROTOCOL, type Manifest } from "@lighthouse/protocol";
import type { Found, InstalledApps } from "../src/interfaces/installer.ts";
import { Home } from "../src/shared/home_folder.ts";
import { answer } from "../src/shared/http_answers.ts";

const tmp = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), "gxf-"));
const write = (rel: string, text: string) => {
  fs.mkdirSync(path.dirname(path.join(tmp, rel)), { recursive: true });
  fs.writeFileSync(path.join(tmp, rel), text);
};
write("static/index.html", "<!doctype html><html><head><!--VENDOR--></head></html>");
for (const n of ["marked.min.js", "purify.min.js", "xterm.js", "addon-fit.js", "addon-webgl.js"])
  write(`static/vendor/${n}`, `/* ${n} */ var s = "</script>";`);
write("static/vendor/xterm.css", ".x{}");
write("static/manifest.webmanifest", '{"id": "/"}');
write("static/avatars/robots/ada.svg", '<svg><circle cx="32" cy="32" r="32" fill="red"/><g/></svg>');
write("kit/lighthouse.js", "/* The panel kit */");
write("apps/pane/panel/index.html", "<!doctype html><p>pane</p>");
write("apps/pane/panel/a.css", "p{}");
write("apps/pane/secret.txt", "not the panel's");

const pane = {
  name: "pane",
  label: "Pane",
  folder: path.join(tmp, "apps", "pane"),
  slot: "agent",
  mark: null,
  capabilities: { chat: true },
  panel: "panel/index.html",
} as unknown as Manifest;
const installed: InstalledApps = {
  found: (): Found => ({ apps: new Map([["pane", pane]]), broken: new Map() }),
  firstParty: () => true,
  origin: () => "lighthouse",
};
// (step 28, C4b) the apps that connected: memo, with a panel; and one taking the installed pane's name, never served
const memo = {
  name: "memo",
  label: "Memo",
  folder: null,
  slot: "panel",
  panel: "panel/index.html",
} as unknown as Manifest;
const askedOf: [string, string][] = [];
const connected = {
  manifests: () =>
    new Map([
      ["memo", memo],
      ["pane", { ...pane, folder: null }],
      ["gone", { ...memo, name: "gone", label: "Gone" }], // (an app uninstalled earlier had its name: below)
    ]),
  panelFile: async (name: string, p: string) => {
    askedOf.push([name, p]);
    return p === "/gone"
      ? {
          status: 503,
          headers: { "Content-Type": "text/plain; charset=utf-8" },
          body: Buffer.from("Memo isn't running"),
        }
      : {
          status: 200,
          headers: { "Content-Type": "text/html; charset=utf-8" },
          body: Buffer.from(`<p>${name}${p}</p>`),
        };
  },
};

let front: Http;
let frontOf: () => Http;
let base = "";
before(async () => {
  const gate = new Dispatch();
  gate.answer("agents", { "agents.harnesses": () => [] });
  const home = new Home(path.join(tmp, "home"));
  fs.mkdirSync(path.dirname(home.portsFile), { recursive: true });
  fs.writeFileSync(home.portsFile, JSON.stringify({ gone: 1 })); // (an app uninstalled: its line kept, as ports.ts keeps it)
  frontOf = () =>
    new Http({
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
        panel: (app, instance, t, origin) =>
          panelConnection(gate, t, {
            app,
            who: {
              name: app,
              manifest: { name: app, label: "Pane", capabilities: { chat: true } },
              firstParty: true,
              instanced: false,
              serves: null,
            },
            instance,
            origin,
            system: ["chat"],
          }),
        app: (t) => ({ receive: (m) => void t.send({ echoed: m }), closed: () => {} }), // (step 28: a connected app's)
      },
      instances: gate.instances,
      connected,
    });
  front = frontOf();
  front.add("POST", "/api/echo", (req) => answer({ got: JSON.parse(req.body.toString()) }), "test");
  base = await front.start();
});
after(async () => {
  await front.close();
  fs.rmSync(tmp, { recursive: true, force: true });
});

function ask(method: string, url: string, body?: string, headers: Record<string, string> = {}, port?: number) {
  const u = url.startsWith("//") ? Object.assign(new URL(base), { pathname: url }) : new URL(url, base);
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

describe("the platform's own origin", () => {
  it("serves the page, its scripts inside it, and its files with their types", async () => {
    const page = await ask("GET", "/");
    assert.equal(page.status, 200);
    assert.equal(page.headers["content-type"], "text/html; charset=utf-8");
    assert.match(page.body, /<script>\/\* marked.min.js \*\/ var s = "<\\\/script>";<\/script>/);
    assert.match(page.body, /<style>.x\{\}<\/style>/);
    const manifest = await ask("GET", "/manifest.webmanifest");
    assert.deepEqual(
      [manifest.status, manifest.headers["content-type"], manifest.headers["cache-control"]],
      [200, "application/manifest+json", "max-age=3600"],
    );
    assert.equal((await ask("GET", "/vendor/xterm.js")).headers["content-type"], "text/javascript; charset=utf-8");
    assert.deepEqual(
      [(await ask("GET", "/vendor/nope.js")).status, (await ask("GET", "/vendor/nope.js")).body],
      [404, "not found"],
    );
    const avatar = await ask("GET", "/avatars/robots/ada.svg?bare=1");
    assert.equal(avatar.body, "<svg><g/></svg>");
    assert.equal(avatar.headers["content-security-policy"], "default-src 'none'; style-src 'unsafe-inline'");
    // a coordinator agent's: its circle a hexagon of the circle's hue; a frame not known, as it is
    assert.equal(
      (await ask("GET", "/avatars/robots/ada.svg?frame=hexagon")).body,
      '<svg><path d="M32 2L57.98 17V47L32 62L6.02 47V17Z" fill="red" stroke="red" stroke-width="4" ' +
        'stroke-linejoin="round"/><path d="M32 2L57.98 17V47L32 62L6.02 47V17Z" fill="none" stroke="#000" ' +
        'stroke-opacity=".16" stroke-width="2.4" stroke-linejoin="round"/><g/></svg>',
    );
    assert.equal(
      (await ask("GET", "/avatars/robots/ada.svg?frame=star")).body,
      '<svg><circle cx="32" cy="32" r="32" fill="red"/><g/></svg>',
    );
    assert.equal((await ask("GET", "/avatars/../x.svg")).status, 404);
  });

  it("holds every request to the own-page rules, a part's route answered, one no part registered not found", async () => {
    const json = { "content-type": "application/json" };
    assert.deepEqual(JSON.parse((await ask("POST", "/api/echo", '{"a": 1}', json)).body), { got: { a: 1 } });
    assert.equal((await ask("POST", "/api/echo", "{}", { ...json, origin: "https://evil.example" })).status, 403);
    assert.equal((await ask("GET", "/", undefined, { host: "rebound.example:80" })).status, 403);
    const options = await ask("OPTIONS", "/api/home");
    assert.deepEqual([options.status, options.body], [501, "Unsupported method: OPTIONS"]);
    const none = await ask("GET", "/api/home");
    assert.deepEqual([none.status, none.body], [404, "not found"]);
    assert.equal((await ask("GET", "//api/nope")).body, "not found");
  });

  it("closes a connection whose body is too large, unread", async () => {
    const sock = net.createConnection(front.port, "127.0.0.1");
    sock.write(
      `POST /api/seen HTTP/1.1\r\nHost: 127.0.0.1:${front.port}\r\nContent-Type: application/json\r\nContent-Length: 30000001\r\n\r\n`,
    );
    let got = "";
    await new Promise<void>((ok) => {
      sock.on("data", (c) => (got += c));
      sock.on("close", () => ok());
    });
    assert.match(got, /^HTTP\/1.1 400 /);
    assert.match(got, /connection: close/i);
  });
});

function socket(url: string, origin?: string): Promise<{ ws: WebSocket; first: Record<string, unknown> } | string> {
  return new Promise((resolve) => {
    const ws = new WebSocket(url, origin ? { origin } : {});
    ws.on("unexpected-response", (_req, res) => resolve(`refused ${res.statusCode}`));
    ws.on("error", () => resolve("error"));
    ws.on("open", () => {
      ws.once("message", (data) => resolve({ ws, first: JSON.parse(String(data)) }));
      ws.send(JSON.stringify({ hello: { protocol: "1.5", library: "test" } }));
    });
  });
}

describe("the sockets", () => {
  it("the page's: from its own origin alone, its hello the compositor's calls", async () => {
    const ws = base.replace("http", "ws") + "/_lighthouse/ws";
    const got = await socket(ws, base);
    assert.ok(typeof got !== "string");
    const hello = got.first.hello as { calls: string[]; protocol: string };
    assert.equal(hello.protocol, PROTOCOL);
    assert.ok(hello.calls.includes("home.read"));
    got.ws.send(JSON.stringify({ id: 1, call: "agents.harnesses", args: {} }));
    assert.deepEqual(await new Promise((ok) => got.ws.once("message", (d) => ok(JSON.parse(String(d))))), {
      reply: 1,
      value: [],
    });
    got.ws.close();
    assert.equal(await socket(ws, "https://evil.example"), "refused 403");
    assert.equal(await socket(ws), "refused 403");
  });

  it("an agent pane's panel: on its app's port, from its app's origin alone", async () => {
    const origin = front.origin("pane") as string;
    const ws = origin.replace("http", "ws") + "/_lighthouse/ws";
    const got = await socket(ws, origin);
    assert.ok(typeof got !== "string");
    assert.equal((got.first.hello as { origin: string }).origin, base);
    got.ws.close();
    assert.equal(await socket(ws, base), "refused 403");
    assert.equal(await socket(`${ws}?gatherer=g&instance=0123456789abcdef`, origin), "refused 403"); // (no instances yet)
  });

  it("the desktop link: no Origin, then the home's token -- another token closed 1008", async () => {
    const ws = base.replace("http", "ws") + "/api/desktop";
    assert.equal(await socket(ws, "http://127.0.0.1:1"), "refused 403");
    const token = appToken(front.o.home.tokenFile); // (as the desktop app reads it, made if none is yet)
    const closeOf = (given: string) =>
      new Promise<string>((ok) => {
        const s = new WebSocket(ws);
        s.on("open", () => {
          s.send(given);
          setTimeout(() => {
            ok("open");
            s.close();
          }, 300);
        });
        s.on("close", (code) => ok(`closed ${code}`));
      });
    assert.equal(await closeOf("nope"), "closed 1008");
    assert.equal(await closeOf(token), "open");
  });

  it("a connected app's (step 28): no Origin, to this host as named -- its messages handed on whole", async () => {
    const ws = base.replace("http", "ws") + "/apps/connect";
    assert.equal(await socket(ws, base), "refused 403"); // (a page's: it says its Origin)
    const got = await socket(ws);
    assert.ok(typeof got !== "string");
    assert.deepEqual(got.first, { echoed: { hello: { protocol: "1.5", library: "test" } } });
    got.ws.close();
  });
});

describe("a connected app's origin (step 28, C4b)", () => {
  it("its panel's files asked of its process, framed; the kit and blank page the platform's; an installed name not its", async () => {
    const origin = front.origin("memo") as string;
    assert.ok(origin && origin !== front.origin("pane"));
    const port = Number(new URL(origin).port);
    const entry = await ask("GET", "/", undefined, {}, port);
    assert.equal(entry.status, 200);
    assert.equal(entry.body, "<p>memo/</p>");
    assert.equal(entry.headers["content-type"], "text/html; charset=utf-8");
    assert.equal(
      entry.headers["content-security-policy"],
      `frame-ancestors 'self' http://127.0.0.1:${front.port} http://localhost:${front.port}`,
    );
    assert.equal(entry.headers["x-content-type-options"], "nosniff");
    const gone = await ask("GET", "/gone", undefined, {}, port);
    assert.equal(gone.status, 503);
    assert.equal(gone.body, "Memo isn't running");
    assert.equal((await ask("GET", "/_lighthouse/lighthouse.js", undefined, {}, port)).body, "/* The panel kit */");
    assert.equal((await ask("GET", "/_lighthouse/blank.html", undefined, {}, port)).status, 200);
    assert.equal((await ask("POST", "/x", "", {}, port)).body, "its panel's files are read only");
    assert.deepEqual(askedOf, [
      ["memo", "/"],
      ["memo", "/gone"],
    ]);
    const paneSays = await ask("GET", "/", undefined, {}, Number(new URL(front.origin("pane") as string).port));
    assert.equal(paneSays.body, "<!doctype html><p>pane</p>"); // (the installed pane's, from its folder)
    assert.equal(askedOf.length, 2);
  });

  it("its port kept under a key of its own: never the port of an app uninstalled under its name; its own again", async () => {
    const kept = JSON.parse(fs.readFileSync(front.o.home.portsFile, "utf8")) as Record<string, number>;
    assert.equal(kept.gone, 1); // (the uninstalled app's line, and so its origin's browser storage, untouched)
    const port = Number(new URL(front.origin("gone") as string).port);
    assert.notEqual(port, 1);
    assert.equal(kept["connected:gone"], port);
    assert.equal(kept["connected:memo"], Number(new URL(front.origin("memo") as string).port));
    assert.equal(kept.memo, undefined);
    assert.deepEqual(await front.listenConnected("gone"), []); // (connecting again: the same port, listened already)
    assert.equal(Number(new URL(front.origin("gone") as string).port), port);
  });
});

describe("an app's origin", () => {
  it("serves its panel's files, the kit and a blank page framed, refuses what is not its, and says when it has no backend", async () => {
    const port = Number(new URL(front.origin("pane") as string).port);
    const entry = await ask("GET", "/", undefined, {}, port);
    assert.equal(entry.status, 200);
    assert.equal(entry.headers["content-type"], "text/html; charset=utf-8");
    assert.equal(
      entry.headers["content-security-policy"],
      `frame-ancestors 'self' http://127.0.0.1:${front.port} http://localhost:${front.port}`,
    );
    assert.equal(entry.headers["x-content-type-options"], "nosniff");
    assert.equal(entry.headers["origin-agent-cluster"], "?1");
    assert.equal((await ask("GET", "/a.css", undefined, {}, port)).headers["content-type"], "text/css; charset=utf-8");
    assert.equal(
      (await ask("GET", "/_lighthouse/lighthouse.js", undefined, {}, port)).headers["content-type"],
      "text/javascript; charset=utf-8",
    );
    const blank = await ask("GET", "/_lighthouse/blank.html", undefined, {}, port); // (slots.ts's: an origin's process started)
    assert.equal(blank.status, 200);
    assert.equal(blank.headers["content-type"], "text/html; charset=utf-8");
    assert.equal(blank.headers["origin-agent-cluster"], "?1");
    assert.equal(blank.headers["content-security-policy"], entry.headers["content-security-policy"]);
    assert.doesNotMatch(blank.body, /<script/);
    assert.equal((await ask("GET", "/../secret.txt", undefined, {}, port)).status, 404);
    assert.equal((await ask("POST", "/x", "", {}, port)).body, "its panel's files are read only");
    assert.equal(
      (await ask("POST", "/api/x", "{}", { origin: "https://evil.example" }, port)).body,
      "only the app's own panel may do that",
    );
    assert.match((await ask("GET", "/api/count", undefined, {}, port)).body, /pane's backend: none here/);
    assert.equal((await ask("GET", "/", undefined, { host: "rebound.example" }, port)).status, 403);
    assert.ok(fs.readFileSync(front.o.home.portsFile, "utf8").includes(`"pane": ${port}`));
  });
});

describe("(37.3a) the front closing", () => {
  it("lets an answer already being made finish, and closes its connection then", async () => {
    const own = frontOf();
    let made = () => undefined as void;
    const making = new Promise<void>((ok) => (made = ok));
    own.add(
      "POST",
      "/api/slow",
      async () => {
        made();
        await new Promise((ok) => setTimeout(ok, 150));
        return answer({ done: true });
      },
      "test",
    );
    const at = new URL(await own.start());
    const got = ask("POST", "/api/slow", "{}", { "content-type": "application/json" }, Number(at.port));
    await Promise.race([making, got]); // (refused before its handler: no wait for it)
    const closing = own.close(); // (as the platform stops: its answer is being made)
    const { status, body } = await got;
    assert.deepEqual({ status, body }, { status: 200, body: JSON.stringify({ done: true }) });
    await closing;
  });
});
