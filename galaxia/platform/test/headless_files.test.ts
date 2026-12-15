import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { after, before, it } from "node:test";
import { HeadlessFilesPanel } from "../src/files/headless_panel.ts";
import type { Instance } from "../src/interfaces/apps.ts";
import type { MachineSeen, MachinesOffered } from "../src/interfaces/machines.ts";
import { HeadlessDisk } from "../src/shared/remote_files_disk.ts";
import { WORKER } from "../src/shared/remote_files_worker.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";

let supervisor: TestSupervisor;
let folder: string;
let state: MachineSeen;
let registered = true;
let disk: HeadlessDisk;
let panel: HeadlessFilesPanel;
let instance: Instance & { machine: string };

before(async () => {
  supervisor = await startSupervisor("gx-headless-files-");
  folder = fs.mkdtempSync(path.join(supervisor.home, "files "));
  state = {
    name: "vm",
    label: "VM",
    reach: [],
    home: supervisor.home,
    state: "reachable",
    since: null,
    why: null,
    there: supervisor.home,
  };
  const machines: MachinesOffered = {
    list: () => (registered ? [state] : []),
    unreachable: () => state.why,
    supervisor: (name) => (name === state.name ? supervisor.client : null),
    onChange: () => undefined,
  };
  disk = new HeadlessDisk(() => machines);
  panel = new HeadlessFilesPanel(machines, () => 123);
  instance = { id: "test", app: "files", gatherer: "group", folder, machine: "vm", name: "", title: "", data: {} };
});

after(() => supervisor?.stop());

it("lists, opens and saves text through a backend-only supervisor", async () => {
  const file = path.join(folder, "space name.txt");
  fs.writeFileSync(file, "before", { mode: 0o600 });
  const mode = fs.statSync(file).mode & 0o777;
  const api = async (route: string, query: Record<string, string>, edit?: object) => {
    const response = await panel.request(
      instance,
      edit ? "POST" : "GET",
      "edit/" + route,
      query,
      Buffer.from(JSON.stringify(edit ?? {})),
    );
    assert(response);
    return JSON.parse(response.body.toString());
  };
  const listed = await api("list", { dir: folder, root: folder });
  assert(listed.entries.some((entry: { name: string }) => entry.name === "space name.txt"));
  const got = await api("text", { path: file, root: folder });
  assert.equal(got.text, "before");
  const put = { path: file, root: folder, base: got.version, text: "after" };
  await api("put", {}, put);
  await assert.rejects(api("put", {}, { ...put, text: "stale" }), { status: 409 });
  assert.equal(fs.readFileSync(file, "utf8"), "after");
  assert.equal(fs.statSync(file).mode & 0o777, mode);
  let shown: [string, number] | undefined;
  await panel.open(instance, { path: file, line: 2 }, (at, line) => {
    shown = [at, line];
  });
  assert.deepEqual(shown, [file, 2]);
});

it("streams the requested bytes and refuses a symlink outside the root", async () => {
  const file = path.join(folder, "preview.pdf");
  const bytes = Buffer.concat([Buffer.from("%PDF-1.7\n"), Buffer.alloc(500_000, 0xdc)]);
  fs.writeFileSync(file, bytes);
  const preview = await panel.request(instance, "GET", "edit/raw/" + file.slice(1), { root: folder }, Buffer.alloc(0));
  const remote = preview?.file?.there?.supervisorFile;
  assert(remote);
  assert.equal(preview?.file?.mediaType, "application/pdf");
  const chunks: Buffer[] = [];
  for await (const chunk of disk.stream("vm", "raw", {
    path: file,
    root: folder,
    version: remote.version,
    start: 2,
    end: 320_000,
  })) {
    chunks.push(chunk);
  }
  assert.deepEqual(Buffer.concat(chunks), bytes.subarray(2, 320_000));

  const outside = path.join(supervisor.home, "out.txt");
  const link = path.join(folder, "escape.txt");
  fs.writeFileSync(outside, "unreachable from this root");
  fs.symlinkSync(outside, link);
  await assert.rejects(panel.request(instance, "GET", "edit/text", { path: link, root: folder }, Buffer.alloc(0)), {
    message: /outside/,
  });
});

it("refuses offline machines even when the path exists locally, and reads one not used as a client", async () => {
  state.why = "machine offline";
  await assert.rejects(disk.answer("vm", "folder", { path: folder, root: "/" }), { status: 503 });
  state.why = null;
  state.used = false;
  assert.ok(await disk.answer("vm", "folder", { path: folder, root: "/" }), "a connected machine not used as a client");
  delete state.used;

  registered = false;
  try {
    await assert.rejects(
      panel.request(
        instance,
        "GET",
        "edit/text",
        { path: path.join(folder, "space name.txt"), root: folder },
        Buffer.alloc(0),
      ),
      { status: 503 },
    );
    await assert.rejects(
      panel.request(
        instance,
        "POST",
        "edit/put",
        {},
        Buffer.from(
          JSON.stringify({
            path: path.join(folder, "space name.txt"),
            root: folder,
            text: "must not reach disk",
            force: true,
          }),
        ),
      ),
      { status: 503 },
    );
  } finally {
    registered = true;
  }
  assert.equal(fs.readFileSync(path.join(folder, "space name.txt"), "utf8"), "after");
});

it("saves with the remote umask and refuses to discard access restrictions", () => {
  const file = path.join(folder, "private.txt");
  const created = path.join(folder, "created.txt");
  const run = (op: string, name: string, args: Record<string, unknown> = {}) => {
    const worker = spawnSync("/bin/sh", ["-c", 'umask 077; exec "$@"', "files-test", "python3", "-c", WORKER], {
      input: JSON.stringify({ op, path: name, root: folder, ...args }) + "\n",
      encoding: "utf8",
    });
    assert.equal(worker.status, 0, worker.stderr);
    return JSON.parse(worker.stdout) as { value?: { version: string }; status?: number };
  };
  const mode = (name: string) => fs.statSync(name).mode & 0o777;
  assert(run("create", created).value);
  const saved = run("put", file, { text: "private" });
  assert(saved.value);
  assert.equal(mode(file), 0o600);
  assert.equal(mode(file), mode(created));

  const updated = run("put", file, { text: "updated", base: saved.value.version });
  assert(updated.value);
  assert.equal(mode(file), 0o600);
  fs.chmodSync(file, 0o400);
  assert.equal(run("put", file, { text: "replace", force: true }).status, 403);
  assert.equal(fs.readFileSync(file, "utf8"), "updated");
  assert.equal(mode(file), 0o400);

  fs.chmodSync(file, 0o600);
  const mac = process.platform === "darwin";
  const acl = mac
    ? spawnSync("chmod", ["+a", "everyone deny read", file])
    : spawnSync("python3", ["-c", 'import os, sys; os.setxattr(sys.argv[1], "user.files_test", b"preserve")', file]);
  assert.equal(acl.status, 0, acl.stderr.toString());
  const inode = fs.statSync(file).ino;
  assert.equal(run("put", file, { text: "replace", force: true }).status, 403);
  assert.equal(fs.statSync(file).ino, inode);
  if (mac) {
    assert.throws(() => fs.readFileSync(file), { code: "EACCES" });
    assert.equal(spawnSync("chmod", ["-N", file]).status, 0);
  }
  assert.equal(fs.readFileSync(file, "utf8"), "updated");
});
