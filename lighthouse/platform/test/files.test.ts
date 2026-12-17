// files/: Go to file's list -- git's a job of a real supervisor (test/supervisor.ts), the walk's where git can't be run
// -- and what a file is shown as (tests/test_platform_editor_open.py's FileListTest and
// test_platform_editor_view.py's AboutTest, ported), a new file or folder, a folder's listing and who changed what is
// in it, and the files' calls as the gate hands them (calls.ts): a refusal in its words, what an actor changed asked
// of Chat's backend, a file's live document's calls refused (its editor app's own: lighthouse-fileedit's).
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { after, afterEach, before, beforeEach, describe, it } from "node:test";
import { execFileSync } from "node:child_process";
import { answers, LIVE_CALLS } from "../src/files/calls.ts";
import { about } from "../src/files/file_kinds.ts";
import { listing, RECENT } from "../src/files/listing.ts";
import { FileRefused } from "../src/files/paths.ts";
import { create, fileList, TEMP } from "../src/files/reads.ts";
import { AppError, type CallContext } from "../src/interfaces/dispatch.ts";
import type { AgentCalls } from "../src/interfaces/services.ts";
import { NO_JOBS } from "../src/connections/services/jobs.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";

const TMP = fs.realpathSync(process.env.TMPDIR || (await import("node:os")).tmpdir());

/** `f()`'s FileRefused, its words matching `said`. */
function refuses(f: () => unknown, said: RegExp | string): void {
  assert.throws(f, (err: Error) => {
    assert.ok(err instanceof FileRefused, `${err.name}: ${err.message}`);
    assert.match(err.message, typeof said === "string" ? new RegExp(said) : said);
    return true;
  });
}

let tmp = "";
let root = "";

describe("Go to file's list (git's a job of a real supervisor's)", () => {
  let proj = "";
  let sup: TestSupervisor;
  before(async () => {
    sup = await startSupervisor("gx-files-sup-");
  });
  after(() => sup.stop());
  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(TMP, "gx-files-"));
    proj = path.join(tmp, "proj");
    for (const p of [
      "a.py",
      "src/b.py",
      "src/deep/c.py",
      "node_modules/pkg/index.js",
      ".git_not/x.txt",
      "build/out.txt",
      "src/d.py.9" + TEMP,
    ]) {
      fs.mkdirSync(path.dirname(path.join(proj, p)), { recursive: true });
      fs.writeFileSync(path.join(proj, p), "x");
    }
  });
  afterEach(() => fs.rmSync(tmp, { recursive: true, force: true }));

  it("walks the nearest first", async () => {
    const got = await fileList(proj, proj, sup.jobs);
    assert.ok(!got.git && !got.more);
    assert.deepEqual(got.files, ["a.py", ".git_not/x.txt", "build/out.txt", "src/b.py", "src/deep/c.py"]);
    assert.deepEqual((await fileList(path.join(proj, "src"), proj, sup.jobs)).files, ["b.py", "deep/c.py"]);
  });

  it("stops a walk at its most", async () => {
    const got = await fileList(proj, proj, sup.jobs, 2);
    assert.equal((got.files as string[]).length, 2);
    assert.equal(got.more, true);
  });

  it("does not follow a link to a folder", async () => {
    fs.symlinkSync(proj, path.join(proj, "src", "loop"));
    assert.ok(!((await fileList(proj, proj, sup.jobs)).files as string[]).includes("src/loop/a.py"));
  });

  it("is git's in a git project", async () => {
    const git = (...a: string[]) => execFileSync("git", ["-C", proj, ...a], { stdio: "ignore" });
    git("init", "-q");
    fs.writeFileSync(path.join(proj, ".gitignore"), "build/\n");
    git("add", "a.py", "src/b.py");
    fs.rmSync(path.join(proj, "src", "b.py")); // deleted since it was added: not listed
    const got = await fileList(proj, proj, sup.jobs);
    assert.equal(got.git, true);
    // tracked, and new ones git does not ignore; not build/ (ignored) nor node_modules (left out of listings)
    assert.deepEqual(got.files, [".gitignore", "a.py", ".git_not/x.txt", "src/deep/c.py"]);
    assert.deepEqual((await fileList(path.join(proj, "src"), proj, sup.jobs)).files, ["deep/c.py"]);
    // a platform under no supervisor runs no git: the walk's list
    const walked = await fileList(proj, proj, NO_JOBS);
    assert.equal(walked.git, false);
    assert.ok((walked.files as string[]).includes("build/out.txt"));
  });

  it("refuses what is not a folder under its root", async () => {
    await assert.rejects(fileList(path.join(proj, "a.py"), proj, sup.jobs), /not a directory/);
    await assert.rejects(fileList("/etc", proj, sup.jobs), /not under/);
  });
});

describe("what a file is shown as", () => {
  const PNG = Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0x0d]),
    Buffer.from("IHDR"),
    Buffer.from([...Array(200).keys()]),
  ]);
  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(TMP, "gx-about-"));
    root = tmp;
  });
  afterEach(() => fs.rmSync(tmp, { recursive: true, force: true }));
  const put = (name: string, body: Buffer | string) => {
    const p = path.join(root, name);
    fs.mkdirSync(path.dirname(p), { recursive: true });
    fs.writeFileSync(p, body);
    return p;
  };
  const of = (name: string, body: Buffer | string, max?: number) => about(put(name, body), root, max);

  it("is by its name", () => {
    for (const [name, kind, kindType] of [
      ["a.png", "image", "image/png"],
      ["a.JPG", "image", "image/jpeg"],
      ["a.pdf", "pdf", "application/pdf"],
      ["a.wav", "audio", "audio/wav"],
      ["a.mov", "video", "video/quicktime"],
      ["a.webm", "video", "video/webm"],
    ]) {
      const got = of(name, Buffer.from("\0\x01\x02\x03binary", "latin1"));
      assert.deepEqual([got.kind, got.type, got.text], [kind, kindType, false], name);
    }
  });

  it("is by its first bytes, with no name that says", () => {
    assert.equal(of("figure", PNG).kind, "image");
    const got = of("build/out", Buffer.from("%PDF-1.7\n%\xe2\xe3\xcf\xd3\n", "latin1"));
    assert.deepEqual([got.kind, got.type], ["pdf", "application/pdf"]);
    assert.equal(of("pic.dat", Buffer.from("RIFF\0\0\0\0WEBPVP8 ", "latin1")).type, "image/webp");
  });

  it("is text, served as plain text", () => {
    for (const name of ["a.html", "a.py", "a.ts", "README", "empty.txt"]) {
      // .ts: TypeScript, not a video
      const got = of(name, name === "empty.txt" ? "" : "<script>alert(1)</script>\n");
      assert.deepEqual([got.kind, got.type, got.text], ["text", "text/plain; charset=utf-8", true], name);
    }
  });

  it("is an image for an SVG, its text editable", () => {
    const got = of("d.svg", '<svg xmlns="http://www.w3.org/2000/svg"/>');
    assert.deepEqual([got.kind, got.type, got.text], ["image", "image/svg+xml", true]);
  });

  it("is text named as an image but text", () => {
    const got = of("plot.png", "version https://git-lfs.github.com/spec/v1\noid sha256:4d7a\nsize 12345\n");
    assert.deepEqual([got.kind, got.text], ["text", true]); // a Git LFS pointer
  });

  it("is a file, anything else", () => {
    assert.equal(of("a.zip", Buffer.from("PK\x03\x04\0\0rest", "latin1")).kind, "file");
    assert.equal(of("latin.txt", Buffer.from("café\n", "latin1")).kind, "file");
    const got = of("bytes.bin", Buffer.from([...Array(256).keys()]));
    assert.deepEqual([got.kind, got.type, got.text], ["file", "application/octet-stream", false]);
  });

  it("says text too large to edit", () => {
    const got = of("big.log", "a line\n".repeat(50), 100);
    assert.deepEqual([got.kind, got.text, got.max, got.size], ["text", false, 100, 350]);
  });

  it("is still text with a character cut at the end of what is looked at", () => {
    const body = Buffer.concat([Buffer.from("a".repeat(8192 - 1)), Buffer.from("é"), Buffer.from("more\n")]);
    assert.equal(of("cut.txt", body).kind, "text");
  });

  it("has its size, time and real path", () => {
    const p = put("real.png", PNG);
    const link = path.join(root, "link.png");
    fs.symlinkSync(p, link);
    const got = about(link, root);
    assert.deepEqual([got.path, got.real, got.name, got.size], [link, p, "link.png", PNG.length]);
    assert.ok(Math.abs((got.mtime as number) - fs.statSync(p).mtimeMs / 1000) < 0.001);
  });

  it("refuses what is not there, not a file, or not under its root", () => {
    refuses(() => about(path.join(root, "none.png"), root), "does not exist");
    refuses(() => about(root, root), "is not a file");
    refuses(() => about("/etc/hosts", root), "is not under");
  });
});

describe("a new file or folder", () => {
  let file = "";
  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(TMP, "gx-new-"));
    root = tmp;
    file = path.join(root, "notes.py");
    fs.writeFileSync(file, "x = 1\n");
  });
  afterEach(() => fs.rmSync(tmp, { recursive: true, force: true }));

  it("makes a new file or folder, and the folders above it", async () => {
    let got = create(path.join(root, "new.py"), root);
    assert.deepEqual(got, { path: path.join(root, "new.py"), dir: false });
    assert.equal(fs.statSync(got.path as string).size, 0);
    got = create(path.join(root, "pkg", "sub"), root, true);
    assert.ok(fs.statSync(got.path as string).isDirectory() && got.dir);
    got = create(path.join(root, "lib", "deep", "m.py"), root); // "lib/deep/m.py": both made
    assert.ok(fs.statSync(got.path as string).isFile());
    assert.ok(fs.statSync(path.join(root, "lib", "deep")).isDirectory());
  });

  it("refuses a new file where one is, or outside the root", async () => {
    for (const [p, as] of [
      [file, "already exists"],
      [path.join(root, "pkg") + "/", "a name"],
      [path.join(root, "notes.py", "x.py"), "a file is in the way"],
      ["/etc/new.txt", "not under"],
      [`${root}/..`, "a name"], // (os.path.join's, not normalised)
      [`${root}/../out.txt`, "not under"],
      ["new.txt", "absolute"],
    ]) {
      let said = as;
      if (p.endsWith("pkg/")) {
        fs.mkdirSync(p, { recursive: true });
        said = "already exists";
      }
      assert.throws(
        () => create(p, root),
        (err: Error) => err instanceof FileRefused && new RegExp(said).test(err.message),
      );
    }
    assert.equal(fs.readFileSync(file, "utf8"), "x = 1\n"); // what was there: left as it was
  });
});

describe("a folder's listing", () => {
  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(TMP, "gx-list-"));
    root = tmp;
  });
  afterEach(() => fs.rmSync(tmp, { recursive: true, force: true }));

  it("lists a folder's entries, folders first, leaving out what editors leave out", async () => {
    fs.mkdirSync(path.join(root, "src"));
    fs.mkdirSync(path.join(root, ".git"));
    fs.mkdirSync(path.join(root, "node_modules"));
    fs.writeFileSync(path.join(root, "a.txt"), "a");
    fs.writeFileSync(path.join(root, "notes.py"), "x = 1\n");
    fs.writeFileSync(path.join(root, ".x.py.123" + TEMP), "half written");
    const got = await listing(root, root, null, null, () => 0);
    const entries = got.entries as Record<string, unknown>[];
    assert.deepEqual(
      entries.map((e) => [e.name, e.dir]),
      [
        ["src", true],
        ["a.txt", false],
        ["notes.py", false],
      ],
    );
    await assert.rejects(
      listing("/etc", root, null, null, () => 0),
      /not under/,
    );
  });
});

/** The agent service's `writers` over records of what agents' calls did to files (ag's hook's `file_touched`), as
 * lighthouse/utils/files/who.py answers it: each file's agents, each one's latest change, the latest first, by the
 * file's path from the directory asked. */
type Writer = { gatherer: string; channel: string; at: number; how: string };

function writersOf(records: { at: number; channel: string; path: string | null; how: string | null }[]): AgentCalls {
  return {
    call: async (op, args) => {
      assert.equal(op, "writers");
      const dirs = (args?.directories as string[]).map((d) => d.replace(/\/+$/, "") + "/");
      const since = args?.since as number;
      const out: Record<string, { gatherer: string; channel: string; at: number; how: string }[]> = {};
      for (const r of [...records].sort((p, q) => q.at - p.at)) {
        if (r.at < since || !r.path || !["created", "modified", "deleted"].includes(r.how ?? "")) continue;
        const dir = dirs.find((d) => r.path!.startsWith(d));
        if (!dir) continue;
        const rel = r.path.slice(dir.length);
        const list = (out[rel] ??= []);
        if (!list.some((w) => w.channel === r.channel))
          list.push({ gatherer: "g", channel: r.channel, at: r.at, how: r.how! });
      }
      return out;
    },
    feed: async () => {
      throw new Error("no feed");
    },
  };
}

describe("who changed each listed file", () => {
  let work = "";
  let agents: AgentCalls;
  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(TMP, "gx-writers-"));
    work = path.join(tmp, "work");
    fs.mkdirSync(path.join(work, "src"), { recursive: true });
    for (const name of ["a.py", "b.py", "c.py"]) fs.writeFileSync(path.join(work, "src", name), "x = 1\n");
    const now = Date.now() / 1000;
    const src = path.join(work, "src");
    agents = writersOf([
      { at: now - (RECENT + 600), channel: "c3", path: `${src}/c.py`, how: "modified" }, // too long ago
      { at: now - 300, channel: "c1", path: `${src}/a.py`, how: "modified" },
      { at: now - 60, channel: "c1", path: `${src}/a.py`, how: "modified" }, // c1's latest
      { at: now - 30, channel: "c2", path: `${src}/a.py`, how: "modified" }, // a second actor on it
      { at: now - 20, channel: "c1", path: `${src}/b.py`, how: "read" }, // a read changes nothing
      { at: now - 10, channel: "c1", path: null, how: null }, // a call that touched no file
    ]);
  });
  afterEach(() => fs.rmSync(tmp, { recursive: true, force: true }));

  const writers = async (dir: string, since: number | null = null) =>
    Object.fromEntries(
      ((await listing(dir, "/", since, agents, () => Date.now() / 1000)).entries as Record<string, unknown>[]).map(
        (e) => [e.name as string, e.writers as Writer[]] as const,
      ),
    );

  it("lists both agents that changed a file, the latest first", async () => {
    const got = await writers(path.join(work, "src"));
    assert.deepEqual(
      got["a.py"].map((w) => w.channel),
      ["c2", "c1"],
    );
    assert.ok(got["a.py"].every((w) => w.gatherer === "g" && w.how === "modified"));
    assert.ok((got["a.py"][0].at as number) > (got["a.py"][1].at as number));
    assert.deepEqual([got["b.py"], got["c.py"]], [[], []]);
  });

  it("(1.25) names each writer's agent `agent` beside its `channel`, listed and in docs.writers", async () => {
    const src = path.join(work, "src");
    const got = await writers(src);
    assert.deepEqual(
      got["a.py"].map((w) => [w.channel, (w as Writer & { agent?: string }).agent]),
      [
        ["c2", "c2"],
        ["c1", "c1"],
      ],
    );
    const c = {
      who: { name: "shelf", manifest: { name: "shelf", label: "Shelf", capabilities: { docs: true } } },
      instance: { id: "0123456789abcdef", app: "shelf", gatherer: "g", folder: work },
      seat: "panel:shelf:1",
      panel: null,
      signal: new AbortController().signal,
    } as unknown as CallContext;
    const needs = {
      guard: async () => null,
      request: async () => ({ status: 200, body: Buffer.alloc(0) }),
      jobs: NO_JOBS,
      runs: { check: async () => undefined, forget: () => undefined },
    };
    const by = (await answers(needs, agents, () => Date.now() / 1000)["docs.writers"](c, {
      dirs: [src],
      since: 0,
    })) as Record<string, Record<string, unknown>[]>;
    assert.deepEqual(
      by["a.py"].map((w) => [w.channel, w.agent]),
      [
        ["c2", "c2"],
        ["c1", "c1"],
      ],
    );
  });

  it("lists the writers of the window asked", async () => {
    const got = await writers(path.join(work, "src"), Date.now() / 1000 - 45);
    assert.deepEqual(
      got["a.py"].map((w) => w.channel),
      ["c2"],
    );
  });

  it("lists who changed what is in a folder", async () => {
    const got = await writers(work);
    assert.deepEqual(
      got.src.map((w) => w.channel),
      ["c2", "c1"],
    );
  });
});

describe("the calls, as the gate hands them", () => {
  let file = "";
  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(TMP, "gx-calls-"));
    root = tmp;
    file = path.join(root, "notes.py");
    fs.writeFileSync(file, "def f():\n    return 1\n\nx = f()\n");
  });
  afterEach(() => fs.rmSync(tmp, { recursive: true, force: true }));
  const ctx = (docs: boolean, seat = "panel:shelf:1"): CallContext => ({
    who: {
      name: "shelf",
      manifest: { name: "shelf", label: "Shelf", capabilities: { docs } } as never,
      firstParty: false,
      instanced: true,
      serves: null,
    },
    instance: { id: "0123456789abcdef", app: "shelf", gatherer: "g", folder: root },
    seat,
    panel: null,
    signal: new AbortController().signal,
  });
  const needs = {
    guard: async () => null,
    request: async () => ({ status: 200, body: Buffer.from('{"path": "p", "changes": [], "home": "/h"}') }),
    jobs: NO_JOBS,
    runs: { check: async () => undefined, forget: () => undefined },
  };

  it("lists a folder, says what a file is, and makes one", async () => {
    const calls = answers(needs, null, () => 7);
    const got = (await calls["docs.listing"](ctx(true), { dir: root, root })) as Record<string, unknown>;
    const entries = got.entries as Record<string, unknown>[];
    assert.deepEqual(
      entries.map((e) => [e.name, e.pages, e.dirty, e.conflicts, e.proposed, e.writers, e.waiting]),
      [["notes.py", 0, false, 0, 0, [], []]], // (a file's live document: its editor app's own)
    );
    assert.equal(got.now, 7);
    assert.equal(((await calls["docs.about"](ctx(true), { path: file, root })) as Record<string, unknown>).text, true);
    await calls["docs.create"](ctx(true), { path: path.join(root, "new.py"), root });
    assert.ok(fs.existsSync(path.join(root, "new.py")));
    await assert.rejects(
      async () => calls["docs.listing"](ctx(true), { dir: "/etc", root }),
      (err: AppError) => err.status === 400 && /not under/.test(err.message),
    );
  });

  it("refuses a file's live document's calls: its editor app's own now", async () => {
    const calls = answers(needs, null, () => 0);
    for (const name of LIVE_CALLS)
      await assert.rejects(
        async () => calls[name](ctx(true), { path: file, root, client: 1 }),
        (err: AppError) => err.status === 410 && /its editor app's own/.test(err.message),
      );
  });

  it("refuses an app that does not ask docs, in its words", async () => {
    const calls = answers(needs, null, () => 0);
    await assert.rejects(
      async () => calls["docs.listing"](ctx(false), { dir: root, root }),
      (err: AppError) => err.status === 403 && /does not ask for the host's shared files/.test(err.message),
    );
    await assert.rejects(
      async () => calls["docs.approve"](ctx(true), { session: "s", on: true }),
      (err: AppError) => err.status === 404 && /agent branches were removed/.test(err.message),
    );
    await assert.rejects(
      async () => calls["docs.writers"](ctx(true), { dirs: [root], since: 0 }),
      (err: AppError) => err.status === 404 && err.message === "this platform reaches no agents",
    );
  });

  it("asks Chat's backend what an agent changed of a file, its failure 502", async () => {
    const asked: unknown[] = [];
    const calls = answers(
      {
        guard: async () => null,
        jobs: NO_JOBS,
        runs: { check: async () => undefined, forget: () => undefined },
        request: async (app, method, p, query) => {
          asked.push([app, method, p, query]);
          return { status: 200, body: Buffer.from('{"path": "x", "changes": [], "home": "/h"}') };
        },
      },
      null,
      () => 0,
    );
    const got = await calls["docs.changes"](ctx(true), { channel: "c 1(x)", path: file, since: 12.5 });
    assert.deepEqual(got, { path: "x", changes: [], home: "/h" });
    assert.deepEqual(asked, [
      ["chat", "GET", "chat/c%201%28x%29/changes", { group: "g", path: file, since: "12.5", cwd: "" }],
    ]);
    const failing = answers(
      {
        guard: async () => null,
        jobs: NO_JOBS,
        runs: { check: async () => undefined, forget: () => undefined },
        request: async () => {
          throw new AppError("chat: no such app", 404);
        },
      },
      null,
      () => 0,
    );
    await assert.rejects(
      async () => failing["docs.changes"](ctx(true), { channel: "c1", path: file, since: 0 }),
      (err: AppError) => err.status === 502 && err.message === "chat: chat: no such app",
    );
  });
});
