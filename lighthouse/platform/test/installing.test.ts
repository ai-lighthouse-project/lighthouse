// installer/'s writing (application_layer/installer/installing.py, first_run.py, app_catalog.py, app_requests.py --
// their rules; the in-process tests of test_app_installing.py and test_platform_app_catalog.py the cases): an app
// staged from a folder (what is not copied left out), installed, updated in place keeping its data, uninstalled; staged
// from a local git repository at its newest commit with no history, `latest` naming a newer one, a clone that fails
// said in git's words; the refusals; Lighthouse's index; a home's first run in the background, its mark, a retry; the
// agents' requests answered once; the catalog's words of an app (what it costs, its schedules, what an update changes);
// an app's own Python made by the Python SDK's command only for an app with dependencies (LIGHTHOUSE_TEST_PYTHON: the
// command run; tests/test_platform_ts.py gives one). git and the SDK's command run as jobs of a real supervisor
// (test/supervisor.ts); under none, an install from git is refused, saying so.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { parseManifest, PROTOCOL } from "@lighthouse/protocol";
import { cost, changes, saidSchedule } from "../src/installer/catalog.ts";
import { makeEnvironment, needsOne, ownPython } from "../src/installer/environment.ts";
import { Finding } from "../src/installer/finding.ts";
import { FirstRun, sortedJson } from "../src/installer/first_run.ts";
import {
  filesCode,
  gitFailed,
  gitUrl,
  InstallError,
  installedCode,
  Installing,
  LOG,
  SOURCE,
} from "../src/installer/installing.ts";
import { Requests } from "../src/installer/requests.ts";
import { AppError } from "../src/interfaces/dispatch.ts";
import { built, rootFrom } from "../src/shared/build_paths.ts";
import { Clock } from "../src/shared/clock.ts";
import { NO_JOBS } from "../src/connections/services/jobs.ts";
import { NO_SUPERVISOR, type Jobs } from "../src/interfaces/services.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "gxw-")));
let sup: TestSupervisor;
before(async () => {
  sup = await startSupervisor("gxw-sup-");
});
after(() => sup.stop());
const GIT_ENV = {
  ...process.env,
  GIT_AUTHOR_NAME: "t",
  GIT_AUTHOR_EMAIL: "t@t",
  GIT_COMMITTER_NAME: "t",
  GIT_COMMITTER_EMAIL: "t@t",
  GIT_CONFIG_NOSYSTEM: "1",
  GIT_CONFIG_GLOBAL: os.devNull,
};

function app(folder: string, name: string, more = ""): string {
  fs.mkdirSync(folder, { recursive: true });
  fs.writeFileSync(path.join(folder, "app.toml"), `name = "${name}"\nlabel = "${name}"\nversion = "1"\n${more}`);
  return folder;
}

function git(folder: string, ...args: string[]): string {
  const got = spawnSync("git", ["-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main", ...args], {
    cwd: folder,
    env: GIT_ENV,
    encoding: "utf8",
  });
  assert.equal(got.status, 0, got.stderr);
  return got.stdout.trim();
}

function repository(folder: string): string {
  git(folder, "init", "-q");
  git(folder, "add", ".");
  git(folder, "commit", "-qm", "first");
  return "file://" + folder;
}

function installer(home: string, o: { index?: string; environment?: (f: string) => Promise<void>; jobs?: Jobs } = {}) {
  const env = { ...process.env, LIGHTHOUSE_APPS_INDEX: o.index ?? "", LIGHTHOUSE_APPS_PATH: "" };
  const shipped = path.join(tmp, "shipped");
  fs.mkdirSync(shipped, { recursive: true });
  const installing = new Installing({
    home,
    shipped,
    clock: new Clock(),
    index: "",
    environment: o.environment ?? (async () => undefined),
    jobs: o.jobs ?? sup.jobs,
    env,
  });
  return { installing, finding: new Finding(home, shipped, env) };
}

describe("the installer's writing", () => {
  it("stages a folder (what is not copied left out), installs it, updates it keeping its data, uninstalls it", async () => {
    const home = path.join(tmp, "h1");
    const { installing, finding } = installer(home);
    finding.found(); // (as the platform finds them as it starts)
    const src = app(
      path.join(tmp, "src", "pad"),
      "pad",
      '[backend]\ncommand = ["x"]\n\n[[tools]]\nname = "add"\ndescription = "Add."\n',
    );
    for (const skipped of ["data", ".git", "node_modules", ".venv", "deep/data"])
      fs.mkdirSync(path.join(src, skipped), { recursive: true });
    fs.writeFileSync(path.join(src, "deep", "kept.txt"), "k");
    fs.symlinkSync("deep/kept.txt", path.join(src, "link"));
    const st = await installing.stage(src);
    assert.match(st.id, /^[0-9a-f]{32}$/);
    assert.deepEqual(st.source, { kind: "folder", source: src, commit: "", code: filesCode(st.folder) });
    assert.match(String(st.source.code), /^sha256:[0-9a-f]{32}$/); // (its files' hash: its code, with no commit)
    assert.deepEqual(fs.readdirSync(st.folder).sort(), [SOURCE, "app.toml", "deep", "link"]);
    assert.deepEqual(fs.readdirSync(path.join(st.folder, "deep")), ["kept.txt"]); // (data/ at every depth: not)
    assert.equal(fs.readlinkSync(path.join(st.folder, "link")), "deep/kept.txt"); // (a link as a link)
    assert.equal(installing.staged(st.id).manifest.name, "pad");
    const m = await installing.install(st.id);
    assert.equal(m.folder, path.join(home, "apps", "pad"));
    assert.equal(finding.origin(m.folder as string), "home");
    assert.equal(installing.source(m.folder as string).kind, "folder");
    assert.equal(installedCode(m.folder as string), st.source.code);
    assert.equal(installedCode(path.join(tmp, "src")), null); // (none the installer installed)
    assert.deepEqual(finding.refind(), { added: ["pad"], gone: [], changed: [] });
    assert.equal(finding.version(), 1);
    fs.writeFileSync(path.join(installing.dataFolder("pad"), "notes.txt"), "mine");
    fs.writeFileSync(path.join(home, "apps", "pad", LOG), "its backend's lines\n");
    // installed twice: refused; as an update, in its place, its data kept, and its backend's log
    fs.appendFileSync(path.join(src, "app.toml"), '\n[[tools]]\nname = "ring"\ndescription = "Ring."\n');
    const again = await installing.stage(src);
    await assert.rejects(installing.install(again.id), { message: "pad is installed already: update it instead" });
    await installing.install(again.id, true);
    assert.deepEqual(finding.refind(), { added: [], gone: [], changed: ["pad"] });
    assert.equal(fs.readFileSync(path.join(home, "apps", "pad", "data", "notes.txt"), "utf8"), "mine");
    assert.equal(fs.readFileSync(path.join(home, "apps", "pad", LOG), "utf8"), "its backend's lines\n");
    assert.deepEqual(changes(st.manifest, finding.found().apps.get("pad")!), {
      version: ["1", "1"],
      tools_added: ["pad_ring"],
      tools_gone: [],
      can_added: [],
      own_process: false,
    });
    // updated with nothing new: the same code, not changed (its backend kept); its code alone changed: changed
    const code = installedCode(path.join(home, "apps", "pad"));
    assert.notEqual(code, st.source.code);
    await installing.install((await installing.stage(src)).id, true);
    assert.equal(installedCode(path.join(home, "apps", "pad")), code);
    assert.deepEqual(finding.refind(), { added: [], gone: [], changed: [] });
    fs.writeFileSync(path.join(src, "deep", "kept.txt"), "k2");
    await installing.install((await installing.stage(src)).id, true);
    assert.notEqual(installedCode(path.join(home, "apps", "pad")), code);
    assert.deepEqual(finding.refind(), { added: [], gone: [], changed: ["pad"] });
    await assert.rejects(installing.install(again.id), { message: /no such staged app \(it was installed/ });
    // uninstalled: its folder but data/ (its backend's log too); then all of it
    assert.equal(installing.uninstall("pad", path.join(home, "apps", "pad"), "home"), "home");
    assert.deepEqual(fs.readdirSync(path.join(home, "apps", "pad")), ["data"]);
    assert.deepEqual(finding.refind(), { added: [], gone: ["pad"], changed: [] });
    installing.uninstall("pad", path.join(home, "apps", "pad"), "home", true);
    assert.equal(fs.existsSync(path.join(home, "apps", "pad")), false);
  });

  it("refuses what is no app, one of Lighthouse's or LIGHTHOUSE_APPS_PATH's, a system capability, a newer protocol", async () => {
    const home = path.join(tmp, "h2");
    const { installing } = installer(home);
    await assert.rejects(installing.stage("  "), { message: "say where the app is: a folder, or a git URL" });
    await assert.rejects(installing.stage(path.join(tmp, "nowhere")), {
      message: `${path.join(tmp, "nowhere")} isn't a folder or a git URL`,
    });
    fs.mkdirSync(path.join(tmp, "empty"));
    await assert.rejects(installing.stage(path.join(tmp, "empty")), { message: /: no app.toml in it, so it isn't/ });
    const chatty = app(path.join(tmp, "src", "chatty"), "chatty", "[capabilities]\nchat = true\n");
    await assert.rejects(installing.stage(chatty), {
      message: "chatty asks for capabilities.chat, which only an app that comes with Lighthouse may have",
    });
    const later = app(path.join(tmp, "src", "later"), "later", 'lighthouse = "9.0"\n');
    await assert.rejects(installing.stage(later), { message: /protocol 9\.0/ });
    // (1.11) the next minor's, with a shape and a key only it knows: "update Lighthouse", not a reader's refusal of them
    const [major, minor] = PROTOCOL.split(".").map(Number);
    const asks = `${major}.${minor + 1}`;
    const next = app(
      path.join(tmp, "src", "next"),
      "next",
      `lighthouse = "${asks}"\n[[messages]]\nkind = "x"\nshape = "card"\nzzz = 1\n`,
    );
    await assert.rejects(installing.stage(next), {
      message: `next needs Lighthouse's app protocol ${asks}, and this Lighthouse speaks ${PROTOCOL}: update Lighthouse to run it.`,
    });
    const wrong = app(path.join(tmp, "src", "wrong"), "wrong", 'instances = "lots"\n');
    await assert.rejects(installing.stage(wrong), { message: /^app\.toml: .*instances: 'lots'/ });
    assert.deepEqual(fs.readdirSync(path.join(home, "apps", ".incoming")), []); // (nothing left staged)
    const fresh = await installing.stage(app(path.join(tmp, "src", "fresh"), "fresh"));
    await assert.rejects(installing.install(fresh.id, true), {
      message: "fresh isn't installed, so there's nothing to update",
    });
    assert.throws(() => installing.staged("nope"), { message: "no such staged app" });
    assert.throws(() => installing.uninstall("settings", "/x/apps/settings", "lighthouse"), {
      message: "settings comes with Lighthouse: it can't be uninstalled",
    });
    assert.throws(() => installing.uninstall("notes", "/x/path/notes", "path"), {
      message: "notes is in /x/path (on LIGHTHOUSE_APPS_PATH): remove it there",
    });
    assert.ok(new InstallError("x") instanceof Error);
  });

  it("stages a git repository at its newest commit with no history; a newer commit is its latest", async () => {
    const home = path.join(tmp, "h3");
    const { installing } = installer(home);
    const src = app(path.join(tmp, "src", "quill"), "quill");
    const url = repository(src);
    const head = git(src, "rev-parse", "HEAD");
    const st = await installing.stage(url);
    assert.deepEqual(st.source, { kind: "git", source: url, commit: head, code: head }); // (its code: its commit)
    assert.equal(fs.existsSync(path.join(st.folder, ".git")), false);
    assert.equal(await installing.latest(url), head);
    fs.appendFileSync(path.join(src, "app.toml"), 'description = "newer"\n');
    git(src, "commit", "-qam", "newer");
    assert.equal(await installing.latest(url), git(src, "rev-parse", "HEAD"));
    assert.equal(await installing.latest("file://" + path.join(tmp, "no-repo")), null);
    await assert.rejects(installing.stage("file://" + path.join(tmp, "no-repo")), {
      message: new RegExp(`^git couldn't clone file://${path.join(tmp, "no-repo")}: `),
    });
    installing.discard(st.id);
    assert.equal(fs.existsSync(st.folder), false);
    // a platform under no supervisor runs no git: refused, saying so; a folder is staged all the same
    const alone = installer(path.join(tmp, "h3-alone"), { jobs: NO_JOBS }).installing;
    await assert.rejects(alone.stage(url), { message: `git couldn't be run: ${NO_SUPERVISOR}` });
    assert.equal(await alone.latest(url), null);
    alone.discard((await alone.stage(src)).id);
  });

  it("says which sources are git's, and why git failed", () => {
    assert.equal(gitUrl("github.com/a/b"), "https://github.com/a/b");
    assert.equal(gitUrl("git@host.org:a/b"), "git@host.org:a/b");
    assert.equal(gitUrl("file:///x/y"), "file:///x/y");
    assert.equal(gitUrl(" /some/where.git "), "/some/where.git");
    assert.equal(gitUrl(tmp), null);
    assert.equal(gitUrl("notes"), null);
    assert.match(gitFailed("u", "fatal: Could not resolve host: h\n"), /^couldn't reach u: no network\? \(fatal/);
    assert.match(gitFailed("u", "remote: Repository not found.\nfatal: x"), /^no access to u: the repository/);
    assert.equal(gitFailed("u", ""), "git couldn't clone u: it failed");
  });

  it("reads Lighthouse's index: each app's words, its default; another named instead, or none", async () => {
    const index = path.join(tmp, "index.toml");
    fs.writeFileSync(
      index,
      '[[apps]]\nname = "notes"\nsource = "file:///n"\ndefault = true\n\n[[apps]]\nname = "x"\nlabel = 5\n' +
        'source = "s"\ndescription = "d"\nneeds = "n"\n\n[[apps]]\nlabel = "no name"\nsource = "s"\n',
    );
    const { installing } = installer(path.join(tmp, "h4"), { index });
    assert.deepEqual(installing.index(), [
      { name: "notes", label: "notes", description: "", source: "file:///n", default: true, needs: "" },
      { name: "x", label: "5", description: "d", source: "s", default: false, needs: "n" },
    ]);
    assert.deepEqual(installer(path.join(tmp, "h4"), { index: "" }).installing.index(), []);
    const src = app(path.join(tmp, "src", "notes"), "notes");
    fs.writeFileSync(index, `[[apps]]\nname = "notes"\nsource = "${repository(src)}"\n`);
    assert.equal((await installing.stage("notes")).source.kind, "git"); // (by its name: the index's source)
  });

  it("runs a home's first run in the background: failures said and retried, its mark written once", async () => {
    const home = path.join(tmp, "h5");
    const pad = repository(app(path.join(tmp, "repos", "lighthouse-fpad"), "fpad"));
    const ghost = path.join(tmp, "repos", "lighthouse-ghost");
    const index = path.join(tmp, "index5.toml");
    fs.writeFileSync(
      index,
      `[[apps]]\nname = "fpad"\nsource = "${pad}"\ndefault = true\n\n[[apps]]\nname = "ghost"\n` +
        `source = "file://${ghost}"\ndefault = true\n\n[[apps]]\nname = "extra"\nsource = "${pad}"\n`,
    );
    const { installing, finding } = installer(home, { index });
    let told = 0;
    const run = () =>
      new FirstRun({
        home,
        installing,
        clock: new Clock(),
        found: () => new Set(finding.found().apps.keys()),
        refind: () => finding.refind(),
        told: () => told++,
      });
    const first = run();
    assert.deepEqual(first.start(), ["fpad", "ghost"]);
    assert.deepEqual(first.states(), {
      fpad: { state: "waiting", error: "" },
      ghost: { state: "waiting", error: "" },
    });
    await first.settled();
    const states = first.states();
    assert.equal(states.fpad.state, "installed");
    assert.equal(states.ghost.state, "failed");
    assert.match(states.ghost.error, /^git couldn't clone file:\/\//);
    assert.ok(finding.found().apps.has("fpad"));
    assert.ok(told >= 4);
    const mark = first.readMark() as { done: number; apps: Record<string, { state: string }> };
    assert.ok(mark.done > 0);
    assert.deepEqual(Object.keys(mark.apps).sort(), ["fpad", "ghost"]);
    assert.equal(fs.readFileSync(path.join(home, "first_run.json"), "utf8"), sortedJson(mark));
    assert.throws(() => first.retry("nope"), { message: "nope isn't in Lighthouse's index" });
    // its repository there now: retried, installed; the mark says so
    repository(app(ghost, "ghost"));
    assert.deepEqual(first.retry("ghost"), { name: "ghost", state: "waiting" });
    await first.settled();
    assert.equal(first.states().ghost.state, "installed");
    assert.equal((first.readMark().apps as Record<string, { state: string }>).ghost.state, "installed");
    // started again on the home: its mark kept, nothing installed again; a failure the mark kept still said
    fs.rmSync(path.join(home, "apps", "fpad"), { recursive: true });
    const second = run();
    assert.deepEqual(second.start(), []);
    assert.deepEqual(second.states(), {});
  });

  it("keeps an agent's request until the user answers it, once", async () => {
    const did: string[] = [];
    const requests = new Requests({
      clock: new Clock(),
      settling: {
        install: async (id, update) => did.push(`install ${id} ${update}`),
        uninstall: async (name, data) => {
          throw new InstallError(`${name} ${data} comes with Lighthouse`);
        },
        discard: (id) => void did.push(`discard ${id}`),
        about: async (op, args) => ({ name: "pad", label: "Pad", op, ...args }),
        tellAgent: async (g, c, text, record) => void did.push(`told ${g} ${c} ${record.state}: ${text}`),
      },
    });
    await assert.rejects(requests.ask([], "c1", "steal", {}), { message: "steal: one of install, update, uninstall" });
    const one = await requests.ask([{ session_id: "c1", gatherer: "g" }], "c1", "install", { id: "s1" });
    const two = await requests.ask([], "c2", "uninstall", { name: "pad", data: false });
    assert.equal(one.gatherer, "g");
    assert.equal(two.gatherer, null);
    assert.deepEqual(
      requests.pending().map((r) => r.id),
      [one.id, two.id],
    );
    const done = await requests.settle(one.id, true);
    assert.equal(done.state, "approved");
    assert.equal(
      done.said,
      "The user approved: Pad is installed. Agents get its tools at their next start; apps_list lists it.",
    );
    assert.deepEqual(did.slice(0, 2), [
      "install s1 false",
      `told g c1 approved: Your request to install Pad: ${done.said}`,
    ]);
    await assert.rejects(requests.settle(one.id, true), { message: `${one.id}: no request waiting` });
    assert.equal((await requests.settle(two.id, true)).state, "failed"); // (not told: no group)
    assert.equal(requests.get(two.id).said, "Pad could not be uninstalled: pad false comes with Lighthouse");
    assert.deepEqual(requests.pending(), []);
    assert.throws(
      () => requests.get("nope"),
      (e: unknown) => e instanceof AppError && e.status === 404,
    );
  });

  it("asks nothing new of an update that only gives a capability its name now (1.24)", () => {
    // (capabilities.json's `names`: message_group_agents is message_actors, group_agents is actors)
    const before = parseManifest({ name: "pad", capabilities: { message_actors: true, actors: false } });
    const now = parseManifest({ name: "pad", capabilities: { message_group_agents: true, group_agents: false } });
    assert.deepEqual(changes(before, now).can_added, []);
    assert.deepEqual(changes(now, before).can_added, []);
    const more = parseManifest({ name: "pad", capabilities: { message_group_agents: true, group_agents: true } });
    assert.equal((changes(before, more).can_added as string[]).length, 1); // (asking more: asked, as any update)
  });

  it("says what an app costs agents and when it works on its own", () => {
    const m = parseManifest({
      name: "pad",
      label: "Pad",
      instructions: "Use it.",
      backend: { command: ["x"] },
      tools: [
        {
          name: "add",
          description: "Add \u2014 a note.",
          input_schema: { type: "object", properties: { text: { type: "string", minimum: 1.0 } } },
        },
      ],
    });
    assert.equal(cost(m), 74); // (its tools as JSON and its instructions, about 4 characters a token)
    const every = (e: number) => ({ every: e, at: [] as string[], days: [] as number[], timezone: "" });
    assert.equal(saidSchedule(every(1800) as never), "every 30 min");
    assert.equal(saidSchedule(every(7200) as never), "every 2 h");
    assert.equal(saidSchedule(every(90) as never), "every 90 s");
    assert.equal(
      saidSchedule({ every: 0, at: ["00:15"], days: [0, 1, 2, 3, 4], timezone: "" } as never),
      "at 00:15, Mon–Fri",
    );
    assert.equal(
      saidSchedule({ every: 0, at: ["09:00", "17:00"], days: [5, 6], timezone: "" } as never),
      "at 09:00, 17:00, Sat, Sun",
    );
  });

  it("makes an app's own Python only for an app with dependencies", async () => {
    const plain = app(path.join(tmp, "env", "plain"), "plain");
    assert.equal(needsOne(plain), false);
    fs.writeFileSync(path.join(plain, "requirements.txt"), "# none\n\n");
    assert.equal(needsOne(plain), false);
    fs.writeFileSync(path.join(plain, "pyproject.toml"), '[project]\nname = "p"\ndependencies = ["x"]\n');
    assert.equal(needsOne(plain), false); // (a requirements.txt says, even an empty one)
    fs.rmSync(path.join(plain, "requirements.txt"));
    assert.equal(needsOne(plain), true);
    fs.writeFileSync(path.join(plain, "pyproject.toml"), '[project]\nname = "p"\ndependencies = []\n');
    assert.equal(needsOne(plain), false);
    let ran = 0;
    await makeEnvironment({ sdk: null, python: "/no/python/at/all", jobs: NO_JOBS })(plain).then(() => ran++);
    assert.equal(ran, 1); // (none needed: no Python started)
    assert.equal(ownPython(plain), null);
  });

  const PYTHON = process.env.LIGHTHOUSE_TEST_PYTHON;
  it(
    "runs the Python SDK's command: an environment made, or the app not installed, saying why",
    { skip: PYTHON ? false : "no Python of Lighthouse's (tests/test_platform_ts.py gives one)", timeout: 600_000 },
    async () => {
      const at = built(rootFrom(import.meta.dirname));
      const home = path.join(tmp, "h6");
      const make = makeEnvironment({ sdk: at.sdk ?? null, python: PYTHON, jobs: sup.jobs });
      const { installing } = installer(home, { environment: make });
      const wheels = path.join(tmp, "wheels");
      fs.mkdirSync(wheels);
      const wheel = spawnSync(
        PYTHON as string,
        [
          "-c",
          "import sys, zipfile; p = sys.argv[1] + '/tinydep-1.0-py3-none-any.whl'; z = zipfile.ZipFile(p, 'w'); " +
            "z.writestr('tinydep/__init__.py', 'VALUE = 42\\n'); " +
            "z.writestr('tinydep-1.0.dist-info/METADATA', 'Metadata-Version: 2.1\\nName: tinydep\\nVersion: 1.0\\n'); " +
            "z.writestr('tinydep-1.0.dist-info/WHEEL', 'Wheel-Version: 1.0\\nGenerator: t\\nRoot-Is-Purelib: true\\nTag: py3-none-any\\n'); " +
            "z.writestr('tinydep-1.0.dist-info/RECORD', ''); z.close(); print(p)",
          wheels,
        ],
        { encoding: "utf8" },
      ).stdout.trim();
      const deps = app(path.join(tmp, "env", "deps"), "deps");
      fs.writeFileSync(path.join(deps, "requirements.txt"), `${wheel}\n`);
      const m = await installing.install((await installing.stage(deps)).id);
      const py = ownPython(m.folder as string);
      assert.equal(py, path.join(home, "apps", "deps", ".venv", "bin", "python"));
      const got = spawnSync(py as string, ["-c", "import tinydep, lighthouse_app; print(tinydep.VALUE)"], {
        encoding: "utf8",
        env: { PATH: process.env.PATH },
      });
      assert.equal(got.stdout.trim(), "42", got.stderr);
      const broke = app(path.join(tmp, "env", "broke"), "broke");
      fs.writeFileSync(path.join(broke, "requirements.txt"), `${path.join(tmp, "nothing-0.1-py3-none-any.whl")}\n`);
      await assert.rejects(installing.install((await installing.stage(broke)).id), {
        message: /^broke wasn't installed: its requirements\.txt couldn't be installed: /,
      });
      assert.deepEqual(fs.readdirSync(path.join(home, "apps", "broke")), []); // (nothing of it left)
    },
  );
});

process.on("exit", () => fs.rmSync(tmp, { recursive: true, force: true }));
