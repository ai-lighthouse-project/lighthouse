// (32.4b, DESIGN.md "Step 32") A file a backend on a full client answered with, served where it is: by that client's
// window (FilesHere) -- its own route only with its files token, a file the server's answer names on its machine --
// or fetched by the server (FilesThere) through that machine's supervisor for a page elsewhere; never read on the
// server's disk. A real supervisor stands in for the client's (the server's `connect` to its window's port), and this
// machine's disk for the client's.
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";
import { after, afterEach, before, describe, it } from "node:test";
import type { Manifest } from "@lighthouse/protocol";
import { servedThere } from "../src/apps/backends/served_files.ts";
import { encode, FilesHere, FilesThere, TOKEN_FILE, type Told } from "../src/connections/http/files_there.ts";
import { Supervisor } from "../src/connections/services/supervisor.ts";
import type { Instance } from "../src/interfaces/apps.ts";
import { FILE_ROUTE, OURS, withoutOurs, type Res } from "../src/interfaces/http.ts";
import type { MachinesOffered } from "../src/interfaces/machines.ts";
import { writeJson } from "../src/shared/home_folder.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";

let sup: TestSupervisor;
let node = ""; // the client's node folder ("there"), its window's folder its parent
let data = ""; // the app's data folder there
const PIC = Buffer.from("PNG-bytes-of-a-picture");

before(async () => {
  sup = await startSupervisor("gx-files-");
  node = path.join(sup.home, "client", "windows", "srv", "node");
  data = path.join(node, "apps", "notes", "data");
  fs.mkdirSync(data, { recursive: true });
  fs.writeFileSync(path.join(data, "pic.png"), PIC);
  fs.writeFileSync(path.join(node, "apps", "notes", "app.toml"), 'name = "notes"\n');
});
after(() => sup.stop());
const opened: (() => unknown)[] = []; // (closed after each, whatever it asserted)
afterEach(async () => {
  for (const close of opened.splice(0)) await close();
});

const windowFolder = () => path.dirname(node);
const told = (p: string, more: Partial<Told> = {}): Told => ({
  machine: "mac",
  path: p,
  folders: [data],
  refused: "not a file Notes may serve",
  type: "image/png",
  name: "pic.png",
  disposition: "inline",
  ...more,
});

/** A server on a port of its own, `handle` its requests: its port, and its close. */
async function serving(handle: http.RequestListener): Promise<{ port: number; close: () => Promise<void> }> {
  const s = http.createServer(handle);
  await new Promise<void>((r) => s.listen(0, "127.0.0.1", () => r()));
  const close = () => new Promise<void>((r) => s.close(() => r()));
  opened.push(() => (s.closeAllConnections(), close()));
  return { port: (s.address() as AddressInfo).port, close };
}

/** GET (or `method`) of `at` on 127.0.0.1:`port` -> {status, headers, body}. */
function get(port: number, at: string, headers: Record<string, string> = {}, method = "GET") {
  return new Promise<{ status: number; headers: http.IncomingHttpHeaders; body: Buffer }>((resolve, reject) => {
    const r = http.request({ host: "127.0.0.1", port, path: at, method, headers, agent: false }, (res) => {
      const chunks: Buffer[] = [];
      res.on("data", (c: Buffer) => chunks.push(c));
      res.on("end", () => resolve({ status: res.statusCode ?? 0, headers: res.headers, body: Buffer.concat(chunks) }));
    });
    r.on("error", reject);
    r.end();
  });
}

/** A window's route, served: `files`' route, else 404. */
const windowAt = (files: FilesHere) =>
  serving((req, res) => {
    void files.route(req, res).then((was) => {
      if (!was) res.writeHead(404).end();
    });
  });

describe("a full client's window, its files", () => {
  it("makes a files token as it starts, its own, 0600, anew each start", () => {
    const files = new FilesHere(windowFolder(), "mac");
    files.start();
    const first = fs.readFileSync(files.tokenFile, "utf8");
    assert.equal(path.basename(files.tokenFile), TOKEN_FILE);
    assert.equal(fs.statSync(files.tokenFile).mode & 0o777, 0o600);
    files.start();
    assert.notEqual(fs.readFileSync(files.tokenFile, "utf8"), first);
  });

  it("answers its own route only with its token: the file and a range; refused a path outside its folders", async () => {
    const files = new FilesHere(windowFolder(), "mac");
    files.start();
    const token = fs.readFileSync(files.tokenFile, "utf8");
    const w = await windowAt(files);
    const ask = (t: Told, more: Record<string, string> = {}, tok = token) =>
      get(w.port, FILE_ROUTE, { [OURS.token]: tok, [OURS.file]: encode(t), ...more });
    const pic = path.join(data, "pic.png");
    let got = await ask(told(pic));
    assert.equal(got.status, 200);
    assert.deepEqual(got.body, PIC);
    assert.equal(got.headers["content-type"], "image/png");
    got = await ask(told(pic), { range: "bytes=4-8" });
    assert.equal(got.status, 206);
    assert.equal(got.body.toString(), "bytes");
    got = await ask(told(pic), { range: `bytes=${PIC.length + 10}-` });
    assert.equal(got.status, 416); // (a range past its end: bounded)
    // without its token, or with another: refused, saying so, naming no file
    for (const tok of ["", "x".repeat(token.length), `${token}x`]) {
      got = await ask(told(pic), {}, tok);
      assert.equal(got.status, 403);
      assert.equal(got.headers[OURS.token], "refused");
      assert.ok(!got.body.includes(PIC));
    }
    // a path outside the folders the server named: refused, links and `..` followed
    fs.symlinkSync("/etc/hosts", path.join(data, "out.txt"));
    for (const p of ["/etc/hosts", path.join(data, "out.txt"), path.join(data, "..", "app.toml"), "rel.png"]) {
      got = await ask(told(p));
      assert.equal(got.status, 403, p);
    }
    got = await ask(told(path.join(data, "none.png")));
    assert.equal(got.status, 404);
    got = await get(w.port, FILE_ROUTE, { [OURS.token]: token }); // (no file named)
    assert.equal(got.status, 400);
    await w.close();
  });

  it("serves a file the server's answer names on its machine, the app's headers kept; another machine's refused", async () => {
    const files = new FilesHere(windowFolder(), "mac");
    files.start();
    const pic = path.join(data, "pic.png");
    let answering = told(pic);
    const main = await serving((_req, res) => {
      res.writeHead(200, { "cache-control": "max-age=5", [OURS.fileThere]: encode(answering), "content-length": "0" });
      res.end();
    });
    const front = await serving((req, res) => {
      const up = http.request({ host: "127.0.0.1", port: main.port, path: "/", agent: false }, (r) => {
        void files.intercept(r, req, res, r.headers as Record<string, string>).then((was) => {
          if (!was) r.pipe(res);
        });
      });
      up.end();
    });
    let got = await get(front.port, "/", { range: "bytes=0-2" });
    assert.equal(got.status, 206);
    assert.equal(got.body.toString(), "PNG");
    assert.equal(got.headers["cache-control"], "max-age=5");
    assert.equal(got.headers[OURS.fileThere], undefined);
    answering = told(pic, { machine: "other" });
    got = await get(front.port, "/");
    assert.equal(got.status, 502);
    assert.match(got.body.toString(), /a file on other, not on this one/);
    await front.close();
    await main.close();
  });

  it("passes a page's request on with none of its own say of ours, its client's name said", () => {
    const h: Record<string, string> = { [OURS.via]: "vm", [OURS.fileThere]: "x", [OURS.token]: "t", accept: "*/*" };
    new FilesHere(windowFolder(), "mac").passed(h);
    assert.deepEqual(h, { accept: "*/*", [OURS.via]: "mac" });
    const none: Record<string, string> = { [OURS.via]: "vm" };
    new FilesHere(windowFolder(), undefined).passed(none); // (a window of no client: says no name)
    assert.deepEqual(none, {});
  });
});

describe("the server, a file on a full client", () => {
  const machinesOf = (client: Supervisor, ok = true): MachinesOffered => ({
    list: () => [{ name: "mac", there: node } as never],
    unreachable: () => (ok ? null : "machine mac is unreachable since then: its link ended"),
    supervisor: () => client,
    onChange: () => undefined,
  });
  const answerOf = (t: Told): Res => ({
    status: 200,
    headers: { "cache-control": "max-age=5" },
    body: Buffer.alloc(0),
    file: { path: t.path, mediaType: t.type, filename: t.name, disposition: t.disposition, there: t },
  });
  const front = (there: FilesThere, t: Told) => serving((req, res) => void there.serve(req, res, answerOf(t)));
  const address = (port: number) => {
    fs.mkdirSync(path.join(windowFolder(), "run"), { recursive: true });
    // (as the window writes it: window.ts's start, over lines)
    writeJson(path.join(windowFolder(), "run", "address.json"), { url: `http://127.0.0.1:${port}`, pid: process.pid });
  };

  it("answers a request its window there passed with the file told, for that window to serve", async () => {
    const client = new Supervisor(sup.at);
    opened.push(() => client.close());
    const f = await front(new FilesThere(() => machinesOf(client)), told(path.join(data, "pic.png")));
    const got = await get(f.port, "/", { [OURS.via]: "mac" });
    assert.equal(got.status, 200);
    assert.equal(got.body.length, 0); // (no bytes: its window serves them)
    assert.equal(JSON.parse(Buffer.from(String(got.headers[OURS.fileThere]), "base64").toString()).machine, "mac");
    await f.close();
    client.close();
  });

  it("fetches it from its window for a page elsewhere, the range passed on; its token read again once refused", async () => {
    const client = new Supervisor(sup.at);
    opened.push(() => client.close());
    const files = new FilesHere(windowFolder(), "mac");
    files.start();
    const w = await windowAt(files);
    address(w.port);
    const f = await front(new FilesThere(() => machinesOf(client)), told(path.join(data, "pic.png")));
    let got = await get(f.port, "/", { range: "bytes=4-8" });
    assert.equal(got.status, 206, got.body.toString());
    assert.equal(got.body.toString(), "bytes");
    assert.equal(got.headers["cache-control"], "max-age=5"); // (the app's, as here)
    assert.equal(got.headers[OURS.token], undefined);
    files.start(); // (its window started again: a new token)
    got = await get(f.port, "/");
    assert.equal(got.status, 200);
    assert.deepEqual(got.body, PIC);
    got = await get(f.port, "/", {}, "HEAD");
    assert.equal(got.status, 200);
    assert.equal(got.headers["content-length"], String(PIC.length));
    assert.ok(!(await client.list()).some((p) => p.name.startsWith("files-window-"))); // (its reads collected)
    await f.close();
    await w.close();
    client.close();
  });

  it("says so plainly when its window can't be reached -- never reading the file on its own disk", async () => {
    const client = new Supervisor(sup.at);
    opened.push(() => client.close());
    fs.rmSync(path.join(windowFolder(), "run", "address.json"), { force: true });
    const pic = path.join(data, "pic.png"); // (on this disk too, here: still never read by the server)
    let f = await front(new FilesThere(() => machinesOf(client)), told(pic));
    let got = await get(f.port, "/");
    assert.equal(got.status, 502);
    assert.match(got.body.toString(), /pic\.png is on mac, whose window can't be reached now to serve it: mac: /);
    assert.ok(!got.body.includes(PIC));
    await f.close();
    f = await front(new FilesThere(() => machinesOf(client, false)), told(pic));
    got = await get(f.port, "/");
    assert.equal(got.status, 502);
    assert.match(got.body.toString(), /machine mac is unreachable since then/);
    await f.close();
    client.close();
  });
});

describe("a backend's file, for an instance on another machine", () => {
  it("is told with that machine's folders, nothing of this disk read; a backend never says ours", () => {
    const m = { name: "notes", label: "Notes", capabilities: {} } as unknown as Manifest;
    const machines = { list: () => [{ name: "mac", there: "/on/the/mac/node" }] } as unknown as MachinesOffered;
    const instance = { id: "i1", app: "notes", machine: "mac", folder: null } as unknown as Instance;
    const got = servedThere(m, instance, { path: "/on/the/mac/node/apps/notes/data/x.png" }, machines);
    assert.deepEqual(got.there, {
      machine: "mac",
      path: "/on/the/mac/node/apps/notes/data/x.png",
      folders: ["/on/the/mac/node/apps/notes/data", "/on/the/mac/node/apps/notes"],
      refused: "not a file Notes may serve (its data folder, the instance's folder, its own folder)",
    });
    assert.equal(got.mediaType, "image/png");
    assert.throws(() => servedThere(m, instance, { path: "x.png" }, machines), /absolute path/);
    assert.deepEqual(withoutOurs({ [OURS.fileThere]: "x", "X-Lighthouse-Via": "y", "cache-control": "no" }), {
      "cache-control": "no",
    });
  });
});
