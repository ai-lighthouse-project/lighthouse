// build.mjs: when the platform's page -- and a shipped app's panel or backend (apps/<name>/panel, apps/<name>/backend)
// -- counts as built, how pnpm is found, the build's two steps and what a failed one tells, and what --ensure, --check
// and --if-needed say. A checkout of the test's own, in a temporary folder; corepack, pnpm and npx stand-ins on a PATH
// of the test's own (each a script run by this Node). `node --test build.test.mjs` (the workspace's `test:build`).
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, test } from "node:test";
import { BuildError, NoTools, STEPS, backends, build, checkout, ensure, main, panels, platform, pnpm, wrong } from "./build.mjs";

let tmp, root, bin, env, log;
const now = Date.now() / 1000;

function write(p, text = "") {
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, text);
}
const touch = (p, when) => fs.utimesSync(p, when, when);
const at = (...parts) => path.join(root, ...parts);
const INDEX = () => at("lighthouse", "platform", "static", "index.html");
const KIT_INDEX = () => at("lighthouse", "platform", "panel_kit", "lighthouse.js");

/** A stand-in for a program on the test's PATH: `body` JavaScript, `args` its arguments. */
function tool(name, body = "") {
  const script = path.join(tmp, "fakes", `${name}.mjs`);
  write(script, `const args = process.argv.slice(2);\nimport fs from "node:fs";\n${body}\n`);
  if (process.platform === "win32") {
    write(path.join(bin, `${name}.cmd`), `@"${process.execPath}" "${script}" %*\n`);
    return;
  }
  const p = path.join(bin, name);
  write(p, `#!/bin/sh\nexec "${process.execPath}" "${script}" "$@"\n`);
  fs.chmodSync(p, 0o755);
}

function builtAt(when, kit = true) {
  write(INDEX(), "<!doctype html>");
  touch(INDEX(), when);
  if (kit) {
    write(KIT_INDEX(), "(function () {})();");
    touch(KIT_INDEX(), when);
  }
}

beforeEach(() => {
  tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "build-test-")));
  root = path.join(tmp, "repo"); // the repository: the front end's workspace at its root
  bin = path.join(tmp, "bin");
  fs.mkdirSync(bin, { recursive: true });
  write(at("package.json"), JSON.stringify({ packageManager: "pnpm@12.16.1+sha512.ab" }));
  write(at("pnpm-workspace.yaml"), "packages:\n  - frontend/compositor\n");
  write(at("frontend", "compositor", "src", "main.ts"));
  env = { PATH: bin };
  log = path.join(tmp, "log");
});
afterEach(() => fs.rmSync(tmp, { recursive: true, force: true }));

describe("wrong", () => {
  test("not built", () => assert.equal(wrong(root), "the platform's page is not built"));

  test("the panel kit not built", () => {
    builtAt(now + 60, false);
    assert.equal(wrong(root), "the platform's panel kit is not built");
  });

  test("built after its source is right", () => {
    builtAt(now + 60);
    assert.equal(wrong(root), null);
  });

  test("the builds beside the platform's source are not its source", () => {
    write(at("lighthouse", "platform", "package.json"), "{}");
    write(at("lighthouse", "platform", "src", "main.ts"));
    touch(at("lighthouse", "platform", "src", "main.ts"), now - 120);
    write(at("lighthouse", "platform", "dist", "platform.mjs"));
    touch(at("lighthouse", "platform", "dist", "platform.mjs"), now + 60);
    builtAt(now + 60);
    for (const p of [KIT_INDEX(), at("lighthouse", "platform", "apps", "notes", "app.toml")]) {
      write(p);
      touch(p, now + 120); // (the kit built again after the page; a wheel's copy of apps/)
    }
    assert.equal(wrong(root), null);
  });

  test("a source changed since the build", () => {
    builtAt(now - 60);
    assert.equal(wrong(root), "the platform's page is older than its source in frontend/ or apps/");
  });

  test("a lockfile changed since the build", () => {
    builtAt(now + 60);
    write(at("pnpm-lock.yaml"));
    touch(at("pnpm-lock.yaml"), now + 120);
    assert.match(wrong(root), /older than its source/);
  });

  test("a package it is built on changed since the build", () => {
    builtAt(now + 60);
    const source = at("frontend", "packages", "ui", "src", "format.ts");
    write(source);
    touch(source, now + 120);
    assert.match(wrong(root), /older than its source/);
  });

  test("what a package installs is not its source", () => {
    builtAt(now + 60);
    const installed = at("frontend", "packages", "ui", "node_modules", "x", "index.js");
    write(installed);
    touch(installed, now + 120);
    assert.equal(wrong(root), null);
  });

  test("a shipped app's backend built with it", () => {
    // apps/<name>/backend/, a package: its dist/backend.mjs (what its manifest's command runs) is part of the build --
    // missing, or older than its source (apps/, or the SDK it bundles: frontend/packages), it is wrong
    write(at("apps", "README.md"));
    write(at("apps", "plain", "app.toml"), 'name = "plain"\n'); // no backend of its own
    write(at("apps", "chat", "backend", "package.json"), "{}");
    write(at("apps", "chat", "backend", "src", "main.ts"));
    const out = at("apps", "chat", "backend", "dist", "backend.mjs");
    assert.deepEqual(backends(root), [out]);
    builtAt(now + 60);
    assert.equal(wrong(root), "a shipped app's backend, apps/chat/backend/, is not built");
    write(out);
    touch(out, now + 60);
    assert.equal(wrong(root), null); // its own build is not its source
    touch(out, now - 60);
    assert.match(wrong(root), /older than its source in frontend\/ or apps\//);
    touch(out, now + 60);
    const sdk = at("frontend", "packages", "app", "src", "index.ts");
    write(sdk);
    touch(sdk, now + 120);
    assert.match(wrong(root), /older than its source/);
    fs.rmSync(at("pnpm-workspace.yaml")); // outside a checkout: shipped built, none built here
    assert.deepEqual(backends(root), []);
  });

  test("the TypeScript platform built with it", () => {
    // lighthouse/platform/, a package: its dist/platform.mjs (what the web service runs, once switched to) is part of the
    // build -- missing, or older than its source (its own, or utils/rpc's client it bundles... its package's), wrong
    assert.deepEqual(platform(root), []); // (no package: nothing of it)
    write(at("lighthouse", "platform", "package.json"), "{}");
    write(at("lighthouse", "platform", "src", "main.ts"));
    const out = at("lighthouse", "platform", "dist", "platform.mjs");
    assert.deepEqual(platform(root), [out]);
    builtAt(now + 60);
    assert.equal(wrong(root), "the TypeScript platform, lighthouse/platform/, is not built");
    write(out);
    touch(out, now + 60);
    assert.equal(wrong(root), null); // its own build is not its source
    const source = at("lighthouse", "platform", "src", "main.ts");
    touch(source, now + 120);
    assert.match(wrong(root), /older than its source/);
    fs.rmSync(at("pnpm-workspace.yaml")); // outside a checkout: shipped built, none built here
    assert.deepEqual(platform(root), []);
  });

  test("a shipped app's panel built with it", () => {
    // apps/<name>/panel/, a package: its dist/index.html (the page its manifest's [panel] entry names) is part of the
    // build -- missing, or older than its source, it is wrong; built with the page (STEPS: every package of apps/)
    const panel = at("apps", "settings", "panel");
    write(path.join(panel, "package.json"), "{}");
    write(path.join(panel, "src", "main.tsx"));
    const built = path.join(panel, "dist", "index.html");
    assert.deepEqual(panels(root), [built]);
    assert.ok(STEPS[1].includes("./apps/**"));
    builtAt(now + 60);
    assert.equal(wrong(root), "a shipped app's panel, apps/settings/panel/, is not built");
    write(built, "<!doctype html>");
    touch(built, now + 60);
    assert.equal(wrong(root), null); // its own build is not its source
    touch(path.join(panel, "src", "main.tsx"), now + 120);
    assert.match(wrong(root), /older than its source in frontend\/ or apps\//);
    fs.rmSync(at("pnpm-workspace.yaml")); // outside a checkout: shipped built, none built here
    assert.deepEqual(panels(root), []);
  });

  test("a panel built for a snapshot too", () => {
    // its package's `build` builds it for a snapshot too (`--mode snapshot`, the Sidebar's): its
    // dist/snapshot/snapshot.html, the panel a snapshot carries, is part of the build -- missing, it is wrong
    const panel = at("apps", "sidebar", "panel");
    write(path.join(panel, "package.json"), '{"scripts": {"build": "vite build && vite build --mode snapshot"}}');
    write(path.join(panel, "src", "main.tsx"));
    const built = path.join(panel, "dist", "index.html");
    const snapshot = path.join(panel, "dist", "snapshot", "snapshot.html");
    assert.deepEqual(panels(root), [built, snapshot]);
    builtAt(now + 60);
    write(built, "<!doctype html>");
    touch(built, now + 60);
    assert.equal(wrong(root), "a shipped app's panel, apps/sidebar/panel/, is not built");
    write(snapshot, "<!doctype html>");
    touch(snapshot, now + 60);
    assert.equal(wrong(root), null);
  });

  test("outside a checkout a build is right", () => {
    builtAt(now - 60);
    fs.rmSync(at("pnpm-workspace.yaml"));
    assert.equal(checkout(root), false);
    assert.equal(wrong(root), null);
  });
});

describe("pnpm", () => {
  test("a node too old", () => {
    tool("corepack");
    for (const version of ["v18.20.0", "v20.18.3", "v21.7.0", "v22.11.0"]) {
      assert.throws(
        () => pnpm({ root, env, version }),
        (e) => e instanceof NoTools && e.message.includes(version) && e.message.includes("Node.js 22.12"),
      );
    }
  });

  test("corepack first", () => {
    for (const name of ["corepack", "pnpm", "npx"]) tool(name);
    assert.deepEqual(pnpm({ root, env, version: "v22.12.0" }), [path.join(bin, "corepack"), "pnpm"]);
  });

  test("a pnpm of one's own", () => {
    for (const name of ["pnpm", "npx"]) tool(name);
    assert.deepEqual(pnpm({ root, env, version: "v20.19.1" }), [path.join(bin, "pnpm")]);
  });

  test("npx fetches the version named", () => {
    tool("npx"); // Node 25 comes without corepack
    assert.deepEqual(pnpm({ root, env, version: "v25.1.0" }), [path.join(bin, "npx"), "--yes", "pnpm@12.16.1"]);
  });

  test("node alone", () => {
    assert.throws(
      () => pnpm({ root, env, version: "v22.12.0" }),
      (e) => e instanceof NoTools && e.message.includes("corepack, pnpm or npx"),
    );
  });
});

describe("build", () => {
  const version = "v22.12.0";
  /** corepack: each run logged (its folder, its arguments and the prompt's variable), then `then`. */
  const corepack = (then = "") =>
    tool(
      "corepack",
      `fs.appendFileSync(${JSON.stringify(log)}, process.cwd() + "\\t" + [...args, process.env.COREPACK_ENABLE_DOWNLOAD_PROMPT].join(" ") + "\\n");\n` +
        then,
    );
  const builds = () =>
    `if (args[args.length - 1] === "build") for (const out of ${JSON.stringify([INDEX(), KIT_INDEX()])}) {\n` +
    `  fs.mkdirSync(out.slice(0, out.lastIndexOf("/")), { recursive: true });\n  fs.writeFileSync(out, "built");\n}`;
  const lines = () => fs.readFileSync(log, "utf8").trimEnd().split("\n");

  test("installed then built", () => {
    corepack(builds());
    build({ root, quiet: true, env, version });
    assert.deepEqual(
      lines().map((l) => l.split("\t")[1]),
      [
        "pnpm install --frozen-lockfile --ignore-scripts 0",
        "pnpm --filter @lighthouse/kit --filter @lighthouse/compositor --filter ./apps/** --filter @lighthouse/platform run build 0",
      ],
    );
    assert.deepEqual(new Set(lines().map((l) => fs.realpathSync(l.split("\t")[0]))), new Set([root]));
    assert.equal(wrong(root), null);
  });

  test("a failed step told with its output", () => {
    corepack('console.log("ERR_PNPM_OUTDATED_LOCKFILE  Cannot install with frozen-lockfile");\nprocess.exit(3);');
    assert.throws(
      () => build({ root, quiet: true, env, version }),
      (e) =>
        e instanceof BuildError &&
        e.message.includes(`${path.join(bin, "corepack")} pnpm install --frozen-lockfile --ignore-scripts`) &&
        e.message.includes("exit 3") &&
        e.message.includes("ERR_PNPM_OUTDATED_LOCKFILE"),
    );
    assert.equal(lines().length, 1); // no build after a failed install
  });

  test("ensure builds what is out of date", () => {
    corepack(builds());
    const said = [];
    ensure((s) => said.push(s), { root, env, version, out: "stdout" });
    assert.deepEqual(said, [
      "the platform's page is not built: building it (the first time: the front end's packages are installed first)",
    ]);
    assert.equal(wrong(root), null);
    ensure((s) => said.push(s), { root, env, version }); // up to date: nothing done, nothing said
    assert.equal(said.length, 1);
  });

  test("ensure tells a failed build", () => {
    corepack('console.log("boom");\nprocess.exit(1);');
    builtAt(now - 60); // built again (after a pull): quiet, its output told
    const said = [];
    ensure((s) => said.push(s), { root, env, version });
    assert.equal(said[0], "the platform's page is older than its source in frontend/ or apps/: building it");
    assert.match(said[1], /boom/);
  });

  test("ensure leaves a package without its source", () => {
    fs.rmSync(at("pnpm-workspace.yaml"));
    const said = [];
    ensure((s) => said.push(s), { root, env, version });
    assert.deepEqual(said, []);
  });
});

describe("main", () => {
  const run = (argv, o = {}) => {
    const out = [],
      err = [];
    const code = main(argv, {
      root,
      env,
      print: (l) => out.push(l),
      error: (l) => err.push(l),
      ...o,
    });
    return { code, out, err };
  };

  test("by hand, if needed", () => {
    builtAt(now + 60);
    const got = run(["--if-needed"]);
    assert.equal(got.code, 0);
    assert.match(got.out.join("\n"), /up to date/);
  });

  test("--check says what is wrong, or nothing", () => {
    assert.deepEqual(run(["--check"]), {
      code: 0,
      out: ["the platform's page is not built"],
      err: [],
    });
    builtAt(now + 60);
    assert.deepEqual(run(["--check"]), { code: 0, out: [], err: [] });
  });

  test("no tools: exit 2, why on stderr", () => {
    const got = run([], { version: "v22.12.0" });
    assert.equal(got.code, 2);
    assert.match(got.err[0], /^error: building the platform's page needs pnpm/);
  });

  test("a failed build: exit 1, why on stderr", () => {
    tool("corepack", "process.exit(4);");
    const got = run(["--quiet"], { version: "v22.12.0" });
    assert.equal(got.code, 1);
    assert.match(
      got.err[0],
      /^error: `.*corepack pnpm install --frozen-lockfile --ignore-scripts` in .* failed \(exit 4\)/,
    );
  });
});
