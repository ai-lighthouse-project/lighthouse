// (32.4c, DESIGN.md "Step 32") The shared files' reads of an instance on a full client, made there: its folder made there
// as an agent's is (the user's "same as an agent"), its listing, about, create and Go-to-file's list answered by that
// client's window with files/' own code, every path held under the instance's folder there, its writers added on the
// server -- never this machine's disk, never the agent service's data sent there. A real supervisor stands in for the
// client's, this machine's disk for its.
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import os from "node:os";
import path from "node:path";
import { after, afterEach, before, describe, it } from "node:test";
import { FilesHere, FilesThere, TOKEN_FILE } from "../src/connections/http/files_there.ts";
import { jobsOf } from "../src/connections/services/jobs.ts";
import { Supervisor } from "../src/connections/services/supervisor.ts";
import { answers } from "../src/files/calls.ts";
import { docsHere } from "../src/files/there.ts";
import { AppError, type CallContext } from "../src/interfaces/dispatch.ts";
import { DOCS_ROUTE, OURS } from "../src/interfaces/http.ts";
import type { MachinesOffered } from "../src/interfaces/machines.ts";
import { NO_JOBS } from "../src/connections/services/jobs.ts";
import { folderThere, lastPartOn } from "../src/shared/folders_there.ts";
import { writeJson } from "../src/shared/home_folder.ts";
import { manifest, platform } from "./relationships_home.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";

let sup: TestSupervisor;
let top = ""; // the instance's folder "there"
let root = ""; // the root its panel names, under it
const opened: (() => unknown)[] = [];
before(async () => {
  sup = await startSupervisor("gx-docs-");
  top = fs.realpathSync(fs.mkdtempSync(path.join(sup.home, "top-")));
  root = path.join(top, "proj");
  fs.mkdirSync(root);
  fs.writeFileSync(path.join(root, "a.txt"), "one\ntwo\n");
});
after(() => sup.stop());
afterEach(async () => {
  for (const close of opened.splice(0)) await close();
});

const machinesOf = (client: Supervisor, there = path.join(sup.home, "client", "windows", "srv", "node"), ok = true) =>
  ({
    list: () => [{ name: "mac", there }],
    unreachable: () => (ok ? null : "machine mac is unreachable since then: its link ended"),
    supervisor: () => client,
    onChange: () => undefined,
  }) as unknown as MachinesOffered;
const clientOf = () => {
  const c = new Supervisor(sup.at);
  opened.push(() => c.close());
  return c;
};

describe("a folder on a full client, as an agent's", () => {
  it("is named by its last part under the home there", () => {
    assert.equal(lastPartOn("/work/demo/"), "~/demo");
    assert.equal(lastPartOn("/"), "~");
  });

  it("is made there by a job of its supervisor, said made or had; a relative one, or the machine gone, refused", async () => {
    const client = clientOf();
    const ms = machinesOf(client);
    const want = path.join(top, "made", "here");
    assert.deepEqual(await folderThere(ms, "mac", want), { folder: want, made: true });
    assert.deepEqual(await folderThere(ms, "mac", want), { folder: want, made: false });
    assert.deepEqual(await folderThere(ms, "mac", "~"), { folder: fs.realpathSync(os.homedir()), made: false });
    await assert.rejects(
      folderThere(ms, "mac", "relative"),
      (e: AppError) => e.status === 409 && /not a full path/.test(e.message),
    );
    await assert.rejects(folderThere(machinesOf(client, undefined, false), "mac", want), /unreachable since then/);
    assert.ok(!(await client.list()).some((p) => p.name.startsWith("folder-"))); // (its jobs collected)
  });
});

describe("the shared files' reads, made on the instance's machine", () => {
  it("answers the four ops alone, their arguments by type, every path under the instance's folder there", async () => {
    const here = docsHere(jobsOf(clientOf()));
    const got = (await here("listing", { dir: root, root }, top)) as { entries: { name: string }[]; real: string };
    assert.deepEqual(
      got.entries.map((e) => e.name),
      ["a.txt"],
    );
    assert.equal(
      ((await here("about", { path: path.join(root, "a.txt"), root }, top)) as { text: boolean }).text,
      true,
    );
    await here("create", { path: path.join(root, "b.txt"), root }, top);
    assert.ok(fs.existsSync(path.join(root, "b.txt")));
    assert.ok(((await here("files", { dir: root, root }, top)) as { files: string[] }).files.includes("a.txt"));
    // refused: another op, an argument of the wrong type, a root outside the instance's folder, a path out of the
    // root -- `..`, a link out of it -- for reads as for a create
    await assert.rejects(here("delete" as never, { path: root, root }, top), (e: AppError) => e.status === 400);
    await assert.rejects(here("listing", { dir: 3, root }, top), (e: AppError) => /dir is a path/.test(e.message));
    await assert.rejects(here("listing", { dir: "/etc", root: "/etc" }, top), /not under/);
    await assert.rejects(here("listing", { dir: path.join(root, ".."), root }, top), /not under/);
    fs.symlinkSync("/etc/hosts", path.join(root, "out.txt"));
    await assert.rejects(here("about", { path: path.join(root, "out.txt"), root }, top), /not under/);
    await assert.rejects(here("create", { path: path.join(top, "c.txt"), root }, top), /not under/);
  });
});

describe("a window and its server, for the shared files' reads", () => {
  /** A window (FilesHere, its docs `docsHere` on this disk) on a port of its own, its address said in its folder. */
  async function window(folder: string) {
    const files = new FilesHere(folder, "mac", docsHere(jobsOf(clientOf())));
    files.start();
    const s = http.createServer(
      (req, res) => void files.route(req, res).then((was) => was || res.writeHead(404).end()),
    );
    await new Promise<void>((r) => s.listen(0, "127.0.0.1", () => r()));
    opened.push(() => new Promise<void>((r) => (s.closeAllConnections(), s.close(() => r()))));
    const port = (s.address() as AddressInfo).port;
    fs.mkdirSync(path.join(folder, "run"), { recursive: true });
    writeJson(path.join(folder, "run", "address.json"), { url: `http://127.0.0.1:${port}`, pid: process.pid });
    return { files, port };
  }
  const post = (port: number, body: unknown, more: Record<string, string> = {}, method = "POST") =>
    new Promise<{ status: number; body: string }>((resolve, reject) => {
      const r = http.request(
        { host: "127.0.0.1", port, path: DOCS_ROUTE, method, headers: more, agent: false },
        (res) => {
          let b = "";
          res.on("data", (c: Buffer) => (b += c.toString()));
          res.on("end", () => resolve({ status: res.statusCode ?? 0, body: b }));
        },
      );
      r.on("error", reject);
      r.end(JSON.stringify(body));
    });

  it("answers its own route only with its token, a known op alone, by POST", async () => {
    const folder = path.join(sup.home, "w1");
    const { files, port } = await window(folder);
    const token = fs.readFileSync(files.tokenFile, "utf8");
    const op = { op: "listing", args: { dir: root, root }, top };
    assert.equal((await post(port, op)).status, 403);
    assert.equal((await post(port, op, { [OURS.token]: "x".repeat(token.length) })).status, 403);
    assert.equal((await post(port, op, { [OURS.token]: token }, "GET")).status, 405);
    assert.equal((await post(port, { ...op, op: "delete" }, { [OURS.token]: token })).status, 400);
    const got = await post(port, op, { [OURS.token]: token });
    assert.equal(got.status, 200);
    assert.ok(JSON.parse(got.body).value.entries.some((e: { name: string }) => e.name === "a.txt"));
    const out = await post(port, { ...op, args: { dir: "/etc", root: "/etc" } }, { [OURS.token]: token });
    assert.equal(out.status, 400);
    assert.match(JSON.parse(out.body).message, /not under/);
  });

  it("is asked by the server through the client's supervisor; its token read again once refused; gone, said so", async () => {
    const node = path.join(sup.home, "w2", "node");
    const { files } = await window(path.dirname(node));
    const client = clientOf();
    const there = new FilesThere(() => machinesOf(client, node));
    const got = (await there.docs("mac", "listing", { dir: root, root }, top)) as { entries: { name: string }[] };
    assert.ok(got.entries.some((e) => e.name === "a.txt"));
    await assert.rejects(
      there.docs("mac", "about", { path: "/etc/hosts", root }, top),
      (e: AppError) => e.status === 400,
    );
    files.start(); // (its window started again: a new token)
    assert.ok(((await there.docs("mac", "files", { dir: root, root }, top)) as { files: string[] }).files.length > 0);
    // (a window that hangs: given up after its wait, said plainly)
    const quiet = http.createServer(() => undefined);
    await new Promise<void>((r) => quiet.listen(0, "127.0.0.1", () => r()));
    opened.push(() => new Promise<void>((r) => (quiet.closeAllConnections(), quiet.close(() => r()))));
    const hung = path.join(sup.home, "w3", "node");
    fs.mkdirSync(path.join(path.dirname(hung), "run"), { recursive: true });
    fs.writeFileSync(path.join(path.dirname(hung), "run", TOKEN_FILE), "t");
    const qport = (quiet.address() as AddressInfo).port;
    writeJson(path.join(path.dirname(hung), "run", "address.json"), { url: `http://127.0.0.1:${qport}`, pid: 1 });
    await assert.rejects(
      new FilesThere(() => machinesOf(client, hung), 0.5).docs("mac", "listing", { dir: root, root }, top),
      (e: AppError) => e.status === 502 && /gave no answer in 0.5 s/.test(e.message),
    );
    fs.rmSync(path.join(path.dirname(node), "run", "address.json"));
    const gone = new FilesThere(() => machinesOf(client, node));
    await assert.rejects(
      gone.docs("mac", "listing", { dir: root, root }, top),
      (e: AppError) => e.status === 502 && /mac's window can't be reached now to read its files/.test(e.message),
    );
  });
});

describe("docs.* of an instance on a full client", () => {
  const ctx = (instance: Record<string, unknown>): CallContext => ({
    who: { name: "shelf", manifest: { capabilities: { docs: true } } } as never,
    instance: instance as never,
    seat: "s",
    panel: null,
    signal: new AbortController().signal,
  });

  it("asks its machine, its writers added here from the agent service, nothing of theirs sent there", async () => {
    const asked: unknown[][] = [];
    const writers: unknown[] = [];
    const needs = {
      guard: async () => null,
      request: async () => ({ status: 200, body: Buffer.from("{}") }),
      jobs: NO_JOBS,
      runs: { check: async () => undefined },
      there: async (...a: unknown[]) => {
        asked.push(a);
        return {
          real: "/on/mac/proj",
          entries: [{ name: "a.txt", dir: false }],
          more: false,
          user: "u",
          home: "/on/mac",
        };
      },
    };
    const agents = {
      call: async (op: string, args: unknown) => {
        writers.push([op, args]);
        return { "a.txt": [{ gatherer: "g", channel: "c1", at: 5, how: "edited" }] };
      },
    } as never;
    const calls = answers(needs as never, agents, () => 7);
    const inst = { id: "i", app: "shelf", gatherer: "g", folder: "/on/mac", machine: "mac" };
    const got = (await calls["docs.listing"](ctx(inst), { dir: "/on/mac/proj", root: "/on/mac/proj" })) as {
      entries: { name: string; writers: unknown[] }[];
      home: string;
    };
    assert.deepEqual(asked, [["mac", "listing", { dir: "/on/mac/proj", root: "/on/mac/proj" }, "/on/mac"]]);
    assert.deepEqual(got.entries[0].writers, [{ gatherer: "g", channel: "c1", agent: "c1", at: 5, how: "edited" }]); // (agent: 1.25)
    assert.equal(got.home, "/on/mac"); // (its machine's)
    assert.deepEqual((writers[0] as [string, { directories: string[] }])[1].directories[0], "/on/mac/proj");
    await calls["docs.about"](ctx(inst), { path: "/on/mac/proj/a.txt", root: "/on/mac/proj" });
    assert.equal(asked[1][1], "about");
    await assert.rejects(
      async () => calls["docs.listing"](ctx({ ...inst, folder: null }), { dir: "/x", root: "/x" }),
      (e: AppError) => e.status === 400 && /has no folder there/.test(e.message),
    );
  });
});

describe("an app's instance on a full client", () => {
  const files = manifest("files", { panel: { entry: "i.html" }, capabilities: { docs: true } } as never);
  const executor = manifest("executor", { instances: "per-folder" });

  it("works in its folder made there, said in its open; none named refused; the executor's kept as given", async () => {
    const { places, apps } = platform({ apps: [files, executor] });
    const made: string[][] = [];
    (apps.host as unknown as Record<string, unknown>).dataThere = {
      folder: async (machine: string, folder: string) => {
        made.push([machine, folder]);
        if (folder === "~/broken") throw new AppError("~/broken not made on mac: Permission denied", 409);
        return { folder: "/Users/u/demo", made: true };
      },
    };
    const ins = places.instances;
    const i = await ins.open("files", "g", "~/demo", {}, "user", "mac");
    assert.equal(i.folder, "/Users/u/demo");
    assert.deepEqual(made, [["mac", "~/demo"]]);
    const said = apps.recorded.find(([id, kind]) => id === i.id && kind === "app_opened");
    assert.equal((said?.[2] as { made?: string }).made, "/Users/u/demo");
    await assert.rejects(
      ins.open("files", "g", null, {}, "user", "mac"),
      (e: AppError) => e.status === 400 && /works in a folder: name one on mac/.test(e.message),
    );
    await assert.rejects(ins.open("files", "g", "~/broken", {}, "user", "mac"), /Permission denied/);
    const e = await ins.open("executor", "g", "~/x", {}, "user", "mac");
    assert.equal(e.folder, "~/x"); // (no panel: as given, as before)
    assert.equal(made.length, 2);
  });
});
