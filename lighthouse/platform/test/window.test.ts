// A window onto a main (connections/http/window.ts, window_origins.ts; machines/windows.ts; DESIGN.md, "Step 27", 2),
// the main played here: its page and an app each on a port of their own, reached only through a fake machine link
// (each `connect` a connection to that port, as a supervisor's is). The page through the window, the main's origins made
// the window's on the way out and back on the way in -- in headers, text bodies, server-sent events and WebSocket text
// frames -- never in a body that is not text, never a port that is no app's; an app installed on the main since given a
// port as a text names it; the desktop app's link passed on with the main's token, read there; the main out of reach,
// 502 saying so. Then machines.connect: refused without a supervisor, a reachable machine, a home started there and
// running; the window started under the supervisor (its own token, which may connect; restarted if it dies), one
// running answered as it is, one told otherwise started again; machines.disconnect.
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { WebSocket, WebSocketServer } from "ws";
import { Window } from "../src/connections/http/window.ts";
import { appsIn, Lines, rewritable, WindowOrigins } from "../src/connections/http/window_origins.ts";
import type { SupervisorCalls } from "../src/interfaces/services.ts";
import { connect, disconnect, jobOf, windowsOpen, type WindowsParts } from "../src/machines/windows.ts";
import { Home } from "../src/shared/home_folder.ts";

const tmp = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), "gx-window-"));
after(() => fs.rmSync(tmp, { recursive: true, force: true }));

describe("a window's origins", () => {
  it("makes the main's ports the window's and back, and no other port", () => {
    const o = new WindowOrigins();
    o.set("", 4200, 53725);
    o.set("notes", 4211, 53863);
    const said =
      'origin "http://127.0.0.1:4211", page http://localhost:4200/x, ws://127.0.0.1:4200/_lighthouse/ws, dev :8000 127.0.0.1:8000 127.0.0.1:42000';
    const out = o.out(said);
    assert.equal(
      out,
      'origin "http://127.0.0.1:53863", page http://localhost:53725/x, ws://127.0.0.1:53725/_lighthouse/ws, dev :8000 127.0.0.1:8000 127.0.0.1:42000',
    );
    assert.equal(o.in(out), said);
    assert.deepEqual(o.unknownIn(said).sort(), [42000, 8000]);
    // an app's main port changed (the main started again): the window's port kept, the old main port forgotten
    o.set("notes", 4999, 53863);
    assert.equal(o.mainOf(53863), 4999);
    assert.equal(o.windowOf(4211), null);
  });

  it("rewrites text alone, finds the apps an answer names, and splits a stream into whole lines", () => {
    for (const t of ["text/html; charset=utf-8", "application/json", "text/event-stream", "application/manifest+json"])
      assert.ok(rewritable(t), t);
    for (const t of ["image/png", "application/pdf", "application/octet-stream", undefined])
      assert.ok(!rewritable(t), t);
    assert.deepEqual(
      appsIn({
        apps: [
          { name: "notes", origin: "http://127.0.0.1:4211", folder: "/h/apps/notes" },
          { name: "x", origin: "https://e.com" },
          { name: "memo", origin: "http://127.0.0.1:4213", folder: null }, // (step 28: a connected app's)
        ],
        n: { name: "files", origin: "http://localhost:4212/" },
      }),
      [
        { name: "notes", port: 4211, connected: false },
        { name: "memo", port: 4213, connected: true },
        { name: "files", port: 4212, connected: false },
      ],
    );
    const lines = new Lines();
    assert.equal(lines.push("data: 127.0.0.1:42"), "");
    assert.equal(lines.push("00\ndata: a"), "data: 127.0.0.1:4200\n");
    assert.equal(lines.end(), "data: a");
  });
});

/** The main, played: its page's port and an app's (notes), each HTTP and WebSockets. */
interface Main {
  page: number;
  notes: number;
  seen: { host?: string; origin?: string; body?: string }[];
  desktop: string[];
  installs(name: string): Promise<number>;
  /** (step 28) an app connected to it: listed with no folder, as a connected app is */
  connects(name: string): Promise<number>;
  /** every connection to it closed (a window's kept-alive ones too) */
  drop(): void;
  close(): Promise<void>;
}

const MAIN_TOKEN = "the-main-token";

async function main(): Promise<Main> {
  const servers: http.Server[] = [];
  const apps: Record<string, number> = {};
  const connected = new Set<string>();
  const seen: Main["seen"] = [];
  const desktop: string[] = [];
  let page = 0;
  const listen = async (
    handler: http.RequestListener,
    sockets?: (ws: WebSocket, req: http.IncomingMessage) => void,
  ) => {
    const s = http.createServer(handler);
    if (sockets) {
      const wss = new WebSocketServer({ noServer: true });
      s.on("upgrade", (req, socket, head) => wss.handleUpgrade(req, socket, head, (ws) => sockets(ws, req)));
    }
    await new Promise<void>((ok) => s.listen(0, "127.0.0.1", ok));
    servers.push(s);
    return (s.address() as net.AddressInfo).port;
  };
  const origin = (p: number) => `http://127.0.0.1:${p}`;
  page = await listen(
    (req, res) => {
      const chunks: Buffer[] = [];
      req.on("data", (c: Buffer) => chunks.push(c));
      req.on("end", () => {
        seen.push({ host: req.headers.host, origin: req.headers.origin, body: Buffer.concat(chunks).toString() });
        if (req.url === "/api/apps") {
          const body = JSON.stringify({
            apps: Object.entries(apps).map(([name, p]) =>
              connected.has(name) ? { name, origin: origin(p), folder: null } : { name, origin: origin(p) },
            ),
          });
          return void res.writeHead(200, { "content-type": "application/json" }).end(body);
        }
        if (req.url === "/api/home")
          return void res.writeHead(200, { "content-type": "application/json" }).end('{"home":"/home/u/.lighthouse"}');
        if (req.url === "/events") {
          res.writeHead(200, { "content-type": "text/event-stream" });
          res.write(`data: ${origin(apps.notes)}\n\n`);
          setTimeout(() => res.end(`data: ${origin(page)}/x\n\n`), 20);
          return;
        }
        if (req.url === "/picture") {
          const raw = Buffer.from(`\x89PNG ${origin(page)}`, "latin1");
          return void res.writeHead(200, { "content-type": "image/png", "content-length": raw.length }).end(raw);
        }
        if (req.url === "/new") {
          return void res
            .writeHead(200, { "content-type": "text/plain" })
            .end(`an app since: ${origin(apps.late ?? 1)}`);
        }
        const body = Buffer.from(
          `<a href="${origin(apps.notes)}/">notes</a> <a href="${origin(page)}/">page</a> 127.0.0.1:8000`,
        );
        res.writeHead(200, {
          "content-type": "text/html",
          "content-length": body.length,
          location: `${origin(page)}/there`,
        });
        res.end(body);
      });
    },
    (ws, req) => {
      if (req.url === "/api/desktop") {
        let first = true;
        ws.on("message", (d) => {
          const t = String(d);
          if (first) {
            first = false;
            if (t !== MAIN_TOKEN) ws.close(1008);
            return;
          }
          desktop.push(t);
          ws.send(`echo ${t}`);
        });
        return;
      }
      seen.push({ host: req.headers.host, origin: req.headers.origin });
      ws.send(`hello from ${origin(page)}`);
      ws.on("message", (d) => ws.send(`you said ${String(d)}`));
    },
  );
  apps.notes = await listen((req, res) => {
    seen.push({ host: req.headers.host, origin: req.headers.origin });
    res.writeHead(200, { "content-type": "text/html" }).end(`<p>notes, its page ${origin(page)}</p>`);
  });
  return {
    page,
    notes: apps.notes,
    seen,
    desktop,
    installs: async (name) => (apps[name] = await listen((_q, r) => r.end(name))),
    connects: async (name) => {
      connected.add(name);
      return (apps[name] = await listen((_q, r) => r.end(`${name}, connected`)));
    },
    drop: () => servers.forEach((s) => s.closeAllConnections()),
    close: () =>
      Promise.all(servers.map((s) => new Promise<void>((ok) => (s.closeAllConnections(), s.close(() => ok()))))).then(
        () => undefined,
      ),
  };
}

/** The main's machine's supervisor, played: `connect` a connection to that port here (paused, as a supervisor's raw
 * stream comes); a token read by a ring job. `down`: unreachable. */
function machine(state: { down: boolean; ran: string[] }): SupervisorCalls {
  return {
    connect: async (to) => {
      if (state.down) throw new Error("machine vm is unreachable");
      const s = net.connect((to as { port: number }).port, "127.0.0.1");
      await new Promise<void>((ok, fail) => s.once("connect", ok).once("error", fail));
      s.pause();
      return s;
    },
    start: async (spec) => {
      state.ran.push(String((spec.argv as string[]).slice(-1)[0]));
      return { pid: 1, name: String(spec.name) };
    },
    wait: async () => 0,
    output: async () => Buffer.from(`${MAIN_TOKEN}\n`),
    collect: async () => 0,
    list: async () => [],
    stop: async () => undefined,
    restart: async () => 0,
    label: async () => undefined,
    stream: async () => {
      throw new Error("no");
    },
  };
}

function get(
  port: number,
  at: string,
  headers: Record<string, string> = {},
): Promise<{ status: number; headers: http.IncomingHttpHeaders; body: string }> {
  return new Promise((resolve, reject) => {
    http
      .get(
        { host: "127.0.0.1", port, path: at, headers: { host: `127.0.0.1:${port}`, ...headers }, agent: false },
        (r) => {
          const chunks: Buffer[] = [];
          r.on("data", (c: Buffer) => chunks.push(c));
          r.on("end", () =>
            resolve({ status: r.statusCode ?? 0, headers: r.headers, body: Buffer.concat(chunks).toString("latin1") }),
          );
        },
      )
      .on("error", reject);
  });
}

describe("a window onto a main", () => {
  let m: Main;
  let w: Window;
  const state = { down: false, ran: [] as string[] };
  const folder = path.join(tmp, "windows", "vm");
  let page = 0;
  let notes = 0;
  before(async () => {
    m = await main();
    fs.mkdirSync(folder, { recursive: true });
    w = new Window({
      folder,
      spec: { machine: "vm", port: m.page, socket: "/nowhere" },
      sup: machine(state),
      say: () => {},
    });
    const url = await w.start();
    page = Number(new URL(url).port);
    notes = w.ports.ports.get("notes") as number;
  });
  after(async () => {
    await w.close();
    await m.close();
  });

  it("serves the main's page on its own port, the main's origins made its own", async () => {
    assert.ok(page && notes && page !== m.page && notes !== m.notes);
    assert.deepEqual(
      JSON.parse(fs.readFileSync(path.join(folder, "run", "address.json"), "utf8")).url,
      `http://127.0.0.1:${page}`,
    );
    const got = await get(page, "/");
    assert.equal(got.status, 200);
    assert.equal(
      got.body,
      `<a href="http://127.0.0.1:${notes}/">notes</a> <a href="http://127.0.0.1:${page}/">page</a> 127.0.0.1:8000`,
    );
    assert.equal(got.headers["content-length"], String(Buffer.byteLength(got.body)));
    assert.equal(got.headers.location, `http://127.0.0.1:${page}/there`);
    const apps = JSON.parse((await get(page, "/api/apps")).body) as { apps: { name: string; origin: string }[] };
    assert.deepEqual(apps.apps, [{ name: "notes", origin: `http://127.0.0.1:${notes}` }]);
  });

  it("passes the page's writes on as the main's own page would send them", async () => {
    const body = JSON.stringify({ host: `http://127.0.0.1:${page}` });
    await new Promise<void>((ok, fail) => {
      const req = http.request(
        {
          host: "127.0.0.1",
          port: page,
          path: "/api/x",
          method: "POST",
          agent: false,
          headers: {
            "content-type": "application/json",
            origin: `http://127.0.0.1:${page}`,
            "content-length": Buffer.byteLength(body),
          },
        },
        (r) => r.resume().on("end", ok),
      );
      req.on("error", fail);
      req.end(body);
    });
    const last = m.seen[m.seen.length - 1];
    assert.equal(last.host, `127.0.0.1:${m.page}`);
    assert.equal(last.origin, `http://127.0.0.1:${m.page}`);
    assert.equal(last.body, JSON.stringify({ host: `http://127.0.0.1:${m.page}` }));
  });

  it("serves each app's origin on its own port, to the main's port of that app", async () => {
    const got = await get(notes, "/", { origin: `http://127.0.0.1:${notes}` });
    assert.equal(got.body, `<p>notes, its page http://127.0.0.1:${page}</p>`);
    assert.equal(m.seen[m.seen.length - 1].origin, `http://127.0.0.1:${m.notes}`);
  });

  it("rewrites server-sent events as they come, and leaves a body that is not text as it is", async () => {
    const events = await get(page, "/events");
    assert.equal(events.body, `data: http://127.0.0.1:${notes}\n\ndata: http://127.0.0.1:${page}/x\n\n`);
    const picture = await get(page, "/picture");
    assert.equal(picture.body, `\x89PNG http://127.0.0.1:${m.page}`);
  });

  it("gives an app installed on the main since a port of its own as a text names it", async () => {
    const late = await m.installs("late");
    const got = await get(page, "/new");
    const mine = w.ports.ports.get("late");
    assert.ok(mine && mine !== late);
    assert.equal(got.body, `an app since: http://127.0.0.1:${mine}`);
    assert.equal((await get(mine, "/")).body, "late");
  });

  it("keeps a connected app's port under the main's key for it, never an uninstalled app's of its name", async () => {
    const ports = path.join(folder, "app_ports.json");
    const kept = JSON.parse(fs.readFileSync(ports, "utf8")) as Record<string, number>;
    fs.writeFileSync(ports, JSON.stringify({ ...kept, gone: 1 })); // (an app uninstalled: its line kept)
    const theirs = await m.connects("gone");
    await w.readApps();
    const mine = w.ports.ports.get("connected:gone");
    assert.ok(mine && mine !== 1 && mine !== theirs);
    assert.equal(w.ports.ports.get("gone"), undefined);
    const now = JSON.parse(fs.readFileSync(ports, "utf8")) as Record<string, number>;
    assert.equal(now.gone, 1); // (the uninstalled app's line, and so its origin's browser storage, untouched)
    assert.equal(now["connected:gone"], mine);
    assert.equal((await get(mine, "/")).body, "gone, connected");
    const apps = JSON.parse((await get(page, "/api/apps")).body) as { apps: { name: string; origin: string }[] };
    assert.equal(apps.apps.find((a) => a.name === "gone")?.origin, `http://127.0.0.1:${mine}`);
  });

  it("joins the page's WebSockets to the main's, each text frame rewritten both ways", async () => {
    const ws = new WebSocket(`ws://127.0.0.1:${page}/_lighthouse/ws`, { origin: `http://127.0.0.1:${page}` });
    const said: string[] = [];
    await new Promise<void>((ok, fail) => {
      ws.on("message", (d) => {
        said.push(String(d));
        if (said.length === 1) ws.send(`mine is http://127.0.0.1:${page}`);
        else ok();
      });
      ws.on("error", fail);
    });
    ws.close();
    assert.deepEqual(said, [`hello from http://127.0.0.1:${page}`, `you said mine is http://127.0.0.1:${page}`]);
    assert.equal(
      m.seen.find((x) => x.origin && x.host === `127.0.0.1:${m.page}` && !x.body)?.origin,
      `http://127.0.0.1:${m.page}`,
    );
  });

  it("passes the desktop app's link on with the main's token, read on the main's machine", async () => {
    const mine = fs.readFileSync(path.join(folder, "run", "desktop-token"), "utf8").trim();
    const refused = new WebSocket(`ws://127.0.0.1:${page}/api/desktop`);
    const code = await new Promise<number>((ok) => {
      refused.on("open", () => refused.send("not the token"));
      refused.on("close", (c) => ok(c));
    });
    assert.equal(code, 1008);
    const ws = new WebSocket(`ws://127.0.0.1:${page}/api/desktop`);
    const back = await new Promise<string>((ok, fail) => {
      ws.on("open", () => {
        ws.send(mine);
        ws.send('{"app":"browser","id":1}');
      });
      ws.on("message", (d) => ok(String(d)));
      ws.on("error", fail);
    });
    ws.close();
    assert.equal(back, 'echo {"app":"browser","id":1}');
    assert.deepEqual(m.desktop, ['{"app":"browser","id":1}']);
    assert.deepEqual(state.ran, ["/home/u/.lighthouse"]); // (the token read in the main's home there)
    // and from a page: refused (a page's socket always says where it is)
    const page2 = new WebSocket(`ws://127.0.0.1:${page}/api/desktop`, { origin: `http://127.0.0.1:${page}` });
    await new Promise<void>((ok) => page2.on("error", () => ok()).on("close", () => ok()));
  });

  it("answers 502 while the main's machine can't be reached, saying so", async () => {
    state.down = true;
    m.drop();
    await new Promise((ok) => setTimeout(ok, 50));
    try {
      const got = await get(page, "/somewhere");
      assert.equal(got.status, 502);
      assert.match(got.body, /vm is not reachable now/);
    } finally {
      state.down = false;
    }
  });
});

describe("machines.connect and disconnect", () => {
  function parts(o: Partial<WindowsParts> & { running?: boolean } = {}) {
    const started: Record<string, unknown>[] = [];
    const stopped: string[] = [];
    let running = o.running ?? false;
    const sup: SupervisorCalls = {
      ...machine({ down: false, ran: [] }),
      list: async () =>
        running
          ? [
              {
                name: jobOf("vm"),
                pid: 2,
                owner: "web",
                state: "running",
                code: null,
                labels: {},
                restart: "always",
                output: "log",
                stream: false,
              },
            ]
          : [],
      start: async (spec) => {
        started.push(spec);
        running = true;
        const folder = (spec.argv as string[]).slice(-1)[0];
        fs.mkdirSync(path.join(folder, "run"), { recursive: true });
        fs.writeFileSync(
          path.join(folder, "run", "address.json"),
          JSON.stringify({ url: "http://127.0.0.1:53725", pid: 3 }),
        );
        return { pid: 3, name: String(spec.name) };
      },
      stop: async (name) => {
        stopped.push(name);
        running = false;
      },
    };
    const home = fs.mkdtempSync(path.join(tmp, "home-"));
    const p: WindowsParts = {
      home: sup,
      folder: home,
      unreachable: () => null,
      servers: async () => [{ machine: "vm", state: "running", port: 4381 }],
      command: ["node", "platform.mjs"],
      tick: 5,
      ...o,
    };
    return { p, started, stopped, home };
  }

  it("is refused without a supervisor, a reachable machine, or a home running there", async () => {
    await assert.rejects(connect(parts({ home: null }).p, "vm"), /no supervisor/);
    await assert.rejects(connect(parts({ unreachable: () => "machine vm is unreachable" }).p, "vm"), /unreachable/);
    await assert.rejects(connect(parts({ servers: async () => [] }).p, "vm"), /no home on vm/);
    await assert.rejects(
      connect(parts({ servers: async () => [{ machine: "vm", state: "stopped", port: 4381 }] }).p, "vm"),
      /stopped/,
    );
  });

  it("starts the window under the supervisor, told the main's port and the machine's socket, and answers its address", async () => {
    const { p, started, home } = parts();
    const got = await connect(p, "vm");
    const folder = path.join(home, "windows", "vm");
    assert.deepEqual(got, { machine: "vm", url: "http://127.0.0.1:53725", folder });
    assert.equal(started.length, 1);
    const spec = started[0];
    assert.deepEqual(spec.argv, ["node", "platform.mjs", "--window", folder]);
    assert.equal(spec.name, "window-vm");
    assert.equal(spec.restart, "always");
    assert.equal(spec.client, true);
    assert.equal(spec.connect, true);
    assert.deepEqual(JSON.parse(fs.readFileSync(path.join(folder, "window.json"), "utf8")), {
      machine: "vm",
      port: 4381,
      socket: new Home(home).machineSocket("vm"),
    });
    assert.deepEqual(windowsOpen(home), [{ machine: "vm", url: "http://127.0.0.1:53725" }]);
    // open already: answered as it is
    await connect(p, "vm");
    assert.equal(started.length, 1);
  });

  it("starts it again where the main's port has changed, and stops it on disconnect", async () => {
    const x = parts();
    await connect(x.p, "vm");
    x.p.servers = async () => [{ machine: "vm", state: "running", port: 4400 }];
    await connect(x.p, "vm");
    assert.equal(x.started.length, 2);
    assert.deepEqual(x.stopped, ["window-vm"]);
    assert.equal(await disconnect(x.p, "vm"), true);
    assert.deepEqual(windowsOpen(x.home), []);
    assert.equal(await disconnect(x.p, "vm"), false);
  });
});
