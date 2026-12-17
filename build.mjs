// THE PAGE'S BUILD (DESIGN.md, step 15, section 3: the build, a Node script at the workspace's root; until then
// application_layer/server/page_build.py): the platform's page, built from frontend/compositor/ (Vite) into
// lighthouse/platform/static/, and the panel kit it serves every app's panel at /_lighthouse/, from
// frontend/packages/kit/ into lighthouse/platform/panel_kit/ -- and the panels and TypeScript backends of the apps
// Lighthouse ships: each apps/<name>/panel/ (a package of the workspace: Vite) into its dist/, the page its manifest's
// [panel] entry names (Chat's: every agent's pane; Settings'; the Monitor's), and each apps/<name>/backend/ (laid out as
// tests/apps/memo is) into its dist/backend.mjs, the one file its manifest's command runs on Node; and the platform in
// TypeScript, lighthouse/platform/ (DESIGN.md, "Step 15"), into its dist/platform.mjs, which the home's web service runs
// once it is switched to (step 15.11; until then nothing but a test runs it) -- in a checkout of
// the repository only, as Lighthouse from a wheel comes with them built. Run by the platform as it starts, when the page, a
// panel or a backend is missing or older than its source (the first start, a pull: page_build.py's `ensure`), so only
// those who use the platform need Node; by a wheel built from a checkout (setup.py, before it copies apps/ into the
// package: the wheel carries each built); and by hand:
//
//   node build.mjs               built: the workspace's packages installed, then built (STEPS)
//   node build.mjs --if-needed   built only if it is missing or older than its source
//   node build.mjs --check       what is wrong with the build, one line on stdout (nothing: nothing)
//   node build.mjs --ensure      as the platform starts: what is wrong said, then built (the first time with its steps
//                                shown, after a pull quietly), a failure said -- each said on a line of stdout, the
//                                steps' own output on stderr; exits 0 whatever happened
//   --quiet                      the steps' output kept back, and told only if one fails
//
// Exits 1 where the build failed, 2 where there are no tools to build it with (Node too old, no pnpm): its why on
// stderr, "error: ..." -- setup.py's wheel goes on without the page then, as a wheel built where no Node is.
//
// The shipped apps' panels and backends are built here, with the page, rather than by the installer or kept built in
// the repository: a first party app is versioned and tested with Lighthouse itself, so its build is the front end's -- the
// same workspace, lockfile and Node -- done where the page's is, at the two moments a checkout or a wheel needs it.
//
// The front end is one pnpm workspace at the repository's root (pnpm-workspace.yaml): its packages installed there, as
// its one lockfile has them, then the page built (STEPS). Node's own modules alone: it runs before anything is
// installed.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

/** The repository's root, in a checkout: the front end's workspace. */
export const ROOT = import.meta.dirname;
/** What a person runs to build it, at the repository's root. */
export const COMMAND = "node build.mjs";
/** The apps Lighthouse ships, under the root (the installer's SHIPPED). */
export const APPS = "apps";
/** The platform in TypeScript, under the root: its package, built into its dist/platform.mjs. */
export const PLATFORM = "lighthouse/platform";
/** What the build is made from, under the root: the page's own files, the packages it, the panel kit and the backends
 * are built of, the shipped apps (their backends' sources), the TypeScript platform's package, the workspace's
 * manifest and lockfile. */
export const SOURCES = [
  "frontend/compositor/src",
  "frontend/compositor/index.html",
  "frontend/compositor/package.json",
  "frontend/compositor/vite.config.ts",
  "frontend/packages",
  APPS,
  PLATFORM,
  "package.json",
  "pnpm-lock.yaml",
  "pnpm-workspace.yaml",
];
/** What a package installs, and what it is built into. */
export const NOT_SOURCES = ["node_modules", "dist"];
/** Vite's: ^20.19 || >=22.12. */
export const NODE = [
  [20, 19],
  [22, 12],
];
export const NODE_SAID = "Node.js 22.12 or newer";
/** The lines of a failed step's output told. */
export const TAIL = 30;
/** The build's steps, run at the workspace's root: its packages installed as its lockfile has them -- no package's
 * own install script run, so not the desktop app's, which fetches Electron -- then the panel kit's `build` (into
 * panel_kit/), the page's (into static/), each shipped app's package's (apps/: its backend's dist/backend.mjs, its
 * panel's dist/) and the TypeScript platform's (its dist/platform.mjs). */
export const STEPS = [
  ["install", "--frozen-lockfile", "--ignore-scripts"],
  [
    "--filter",
    "@lighthouse/kit",
    "--filter",
    "@lighthouse/compositor",
    "--filter",
    `./${APPS}/**`,
    "--filter",
    "@lighthouse/platform",
    "run",
    "build",
  ],
];

/** The build could not be made: why, said for a person. */
export class BuildError extends Error {}
/** No Node new enough to build it with, or no way to run pnpm. */
export class NoTools extends BuildError {}

/** Where a build of the repository at `root` is made, and what it is made from. */
export function places(root = ROOT) {
  const platform = path.join(root, "lighthouse", "platform");
  const STATIC = path.join(platform, "static"); // the page's build (its vite.config.ts's outDir), which the package ships
  const KIT = path.join(platform, "panel_kit"); // the panel kit's build (frontend/packages/kit/build.mjs's OUT), too
  return {
    root,
    static: STATIC,
    index: path.join(STATIC, "index.html"),
    kit: KIT,
    kitIndex: path.join(KIT, "lighthouse.js"),
  };
}

/** Whether `root` is a checkout of the repository, with the front end's workspace around the package. */
export function checkout(root = ROOT) {
  return isFile(path.join(root, "pnpm-workspace.yaml"));
}

function isFile(p) {
  try {
    return fs.statSync(p).isFile();
  } catch {
    return false;
  }
}

function isDir(p) {
  try {
    return fs.statSync(p).isDirectory();
  } catch {
    return false;
  }
}

/** Seconds since the epoch the file at `p` was last changed (as Python's os.path.getmtime). */
const mtime = (p) => fs.statSync(p).mtimeMs / 1000;

/** The names in a folder, sorted as Python's `sorted` sorts them (by code point). */
function sortedNames(dir) {
  return fs.readdirSync(dir).sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
}

/** The built pages of the shipped apps' panels, in a checkout: apps/<name>/panel/dist/index.html for each
 * apps/<name>/panel/ that is a package (its package.json: Chat's, every agent's pane; the Monitor's) -- and, one its
 * `build` builds for a snapshot too (`--mode snapshot`: the Sidebar's), dist/snapshot/snapshot.html, the panel a
 * snapshot carries (server.py's side_snapshot); [] outside a checkout. */
export function panels(root = ROOT) {
  const apps = path.join(root, APPS);
  if (!checkout(root) || !isDir(apps)) return [];
  const out = [];
  for (const name of sortedNames(apps)) {
    const panel = path.join(apps, name, "panel");
    if (!isFile(path.join(panel, "package.json"))) continue;
    out.push(path.join(panel, "dist", "index.html"));
    if (buildsSnapshot(panel)) out.push(path.join(panel, "dist", "snapshot", "snapshot.html"));
  }
  return out;
}

/** Whether a panel's package builds it for a snapshot too (its `build`: `vite build --mode snapshot`). */
function buildsSnapshot(panel) {
  try {
    const build = (JSON.parse(fs.readFileSync(path.join(panel, "package.json"), "utf8")).scripts || {}).build || "";
    return String(build).includes("--mode snapshot");
  } catch {
    return false;
  }
}

/** The panel a built page is of (apps/<name>/panel/), for a person. */
function panelOf(out, root) {
  while (path.basename(out) !== "panel" && path.dirname(out) !== out) out = path.dirname(out);
  return path.relative(root, out);
}

/** The built files of the shipped apps' TypeScript backends, in a checkout: apps/<name>/backend/dist/backend.mjs for
 * each apps/<name>/backend/ that is a package (its package.json); [] outside a checkout. */
export function backends(root = ROOT) {
  const apps = path.join(root, APPS);
  if (!checkout(root) || !isDir(apps)) return [];
  return fs
    .readdirSync(apps)
    .filter((name) => isFile(path.join(apps, name, "backend", "package.json")))
    .map((name) => path.join(apps, name, "backend", "dist", "backend.mjs"))
    .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
}

/** The TypeScript platform's bundle, in a checkout where its package is: [lighthouse/platform/dist/platform.mjs]; []
 * outside a checkout (a wheel comes with it built). */
export function platform(root = ROOT) {
  if (!checkout(root) || !isFile(path.join(root, PLATFORM, "package.json"))) return [];
  return [path.join(root, PLATFORM, "dist", "platform.mjs")];
}

/** When the page's source last changed (its packages' node_modules aside: what the lockfile installs; and what they
 * are built into). */
function newest(root) {
  let most = 0;
  // the page's and the panel kit's builds, and a wheel's copy of the apps, beside the platform's source in
  // lighthouse/platform/ (since step 15.12b): what is built, not its source
  const at = places(root);
  const built = new Set([at.static, at.kit, path.join(root, PLATFORM, "apps")]);
  const walk = (dir) => {
    let entries;
    try {
      entries = fs.readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }
    for (const e of entries) {
      const p = path.join(dir, e.name);
      if (e.isDirectory()) {
        if (!NOT_SOURCES.includes(e.name) && !built.has(p)) walk(p);
      } else {
        try {
          most = Math.max(most, mtime(p));
        } catch {
          // (gone meanwhile, or a link to nothing: no time to count)
        }
      }
    }
  };
  for (const name of SOURCES) {
    const p = path.join(root, name);
    if (isDir(p)) walk(p);
    else if (fs.existsSync(p)) most = Math.max(most, mtime(p));
  }
  return most;
}

/** What is wrong with the build -- the page's, the panel kit's, a shipped app's panel's or backend's, or the TypeScript
 * platform's: null, nothing
 * (or, outside a checkout, nothing to compare it with). */
export function wrong(root = ROOT) {
  const at = places(root);
  if (!fs.existsSync(at.index)) return "the platform's page is not built";
  if (!fs.existsSync(at.kitIndex)) return "the platform's panel kit is not built";
  for (const out of panels(root))
    if (!fs.existsSync(out)) return `a shipped app's panel, ${panelOf(out, root)}/, is not built`;
  const built = [...panels(root), ...backends(root), ...platform(root)];
  for (const out of backends(root))
    if (!fs.existsSync(out))
      return `a shipped app's backend, ${path.relative(root, path.dirname(path.dirname(out)))}/, is not built`;
  for (const out of platform(root)) if (!fs.existsSync(out)) return `the TypeScript platform, ${PLATFORM}/, is not built`;
  if (checkout(root) && newest(root) > Math.min(...[at.index, at.kitIndex, ...built].map(mtime)))
    return "the platform's page is older than its source in frontend/ or apps/";
  return null;
}

/** Whether a Node's version (`v22.12.0`) is one Vite builds with. */
export function nodeOk(text) {
  const m = /^v?(\d+)\.(\d+)/.exec(String(text).trim());
  if (!m) return false;
  const have = [Number(m[1]), Number(m[2])];
  const atLeast = (a, b) => a[0] > b[0] || (a[0] === b[0] && a[1] >= b[1]);
  return NODE.some((want) => have[0] === want[0] && atLeast(have, want)) || have[0] > NODE[NODE.length - 1][0];
}

/** The full path of the program `name` on the PATH of `env` (a .cmd's on Windows), or null: as Python's shutil.which. */
export function which(name, env = process.env) {
  const exts = process.platform === "win32" ? (env.PATHEXT || ".COM;.EXE;.BAT;.CMD").split(";") : [""];
  for (const dir of String(env.PATH || "").split(path.delimiter)) {
    if (!dir) continue;
    for (const ext of exts) {
      const p = path.join(dir, name + ext);
      try {
        if (fs.statSync(p).isFile()) {
          fs.accessSync(p, fs.constants.X_OK);
          return p;
        }
      } catch {
        // (not here)
      }
    }
  }
  return null;
}

/** How pnpm is run here: Node's corepack (the version the workspace's package.json names), a pnpm of one's own, else
 * npx fetching that version -- this Node one Vite builds with (`version`: its version, this one's by default). */
export function pnpm({ root = ROOT, env = process.env, version = process.version } = {}) {
  if (!nodeOk(version))
    throw new NoTools(`building the platform's page needs ${NODE_SAID}; this one is ${version.trim() || "unknown"}`);
  // Each by its full path: on Windows these are .cmd files, which a process can't be started by by a bare name
  const corepack = which("corepack", env);
  if (corepack) return [corepack, "pnpm"];
  const own = which("pnpm", env);
  if (own) return [own];
  const npx = which("npx", env);
  if (npx) {
    const named = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8")).packageManager || "pnpm";
    return [npx, "--yes", named.split("+")[0]];
  }
  throw new NoTools("building the platform's page needs pnpm: Node's corepack, pnpm or npx, and none is on PATH");
}

/** Builds it: the workspace's packages installed, then built (STEPS). `quiet`: what the steps print kept back, and
 * told only if one fails (else their output goes to `out`: this process's stderr, or its stdout). One build at a time,
 * for every process. */
export function build({ root = ROOT, quiet = false, env = process.env, version, out = "stderr" } = {}) {
  if (!checkout(root))
    throw new BuildError(
      `there is no front end around ${path.join(root, "lighthouse", "platform")} to build the page from ` +
        "(frontend/, pnpm-workspace.yaml)",
    );
  const run = pnpm({ root, env, version });
  const stepEnv = { ...env, COREPACK_ENABLE_DOWNLOAD_PROMPT: "0" };
  oneAtATime(root, () => {
    for (const step of STEPS) {
      const args = [...run.slice(1), ...step];
      const got = spawnSync(run[0], args, {
        cwd: root,
        env: stepEnv,
        stdio: quiet ? ["ignore", "pipe", "pipe"] : ["ignore", out === "stdout" ? 1 : 2, out === "stdout" ? 1 : 2],
        encoding: "utf8",
        maxBuffer: 1 << 30,
        shell: process.platform === "win32", // (a .cmd is run by its shell)
      });
      if (got.error) throw new BuildError(`\`${[...run, ...step].join(" ")}\` in ${root} failed: ${got.error.message}`);
      if (got.status) {
        const both = quiet ? `${got.stdout || ""}${got.stderr || ""}` : "";
        const said = both.trimEnd().split("\n").slice(-TAIL).join("\n");
        throw new BuildError(
          `\`${[...run, ...step].join(" ")}\` in ${root} failed (exit ${got.status})` + (said ? `:\n${said}` : ""),
        );
      }
    }
  });
}

/** `fn` run holding a lock on this checkout's build, so two platforms starting at once don't build into static/
 * together: a folder made in the system's temporary folder (made by one process at a time), taken from one that
 * ended without letting it go. */
function oneAtATime(root, fn) {
  const name = `ag-page-build-${fs.realpathSync(root).replace(/[^\w]/g, "_").slice(-120)}.dir`;
  const lock = path.join(os.tmpdir(), name);
  const owner = path.join(lock, "pid");
  for (;;) {
    try {
      fs.mkdirSync(lock);
      fs.writeFileSync(owner, String(process.pid));
      break;
    } catch (e) {
      if (e.code !== "EEXIST") throw e;
      let pid = 0;
      try {
        pid = Number(fs.readFileSync(owner, "utf8")) || 0;
      } catch {
        // (being made, or let go of: asked again)
      }
      if (pid && !alive(pid)) fs.rmSync(lock, { recursive: true, force: true });
      else Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 200);
    }
  }
  try {
    return fn();
  } finally {
    fs.rmSync(lock, { recursive: true, force: true });
  }
}

function alive(pid) {
  try {
    process.kill(pid, 0);
    return true;
  } catch (e) {
    return e.code === "EPERM";
  }
}

/** In a checkout, the page built if it is missing or older than frontend/ (after a pull), saying so with `say`; a build
 * that fails said too, and left for what serves the page to tell (server.py's `built`). The first build shows its
 * steps, as installing frontend/'s packages can take a minute; a build again after a pull is quiet. */
export function ensure(say, o = {}) {
  const root = o.root || ROOT;
  const why = wrong(root);
  if (!why || !checkout(root)) return;
  const first = !fs.existsSync(places(root).index);
  say(`${why}: building it` + (first ? " (the first time: the front end's packages are installed first)" : ""));
  try {
    build({ ...o, root, quiet: !first });
  } catch (e) {
    if (!(e instanceof BuildError)) throw e;
    say(e.message);
  }
}

/** `node build.mjs [--if-needed | --check | --ensure] [--quiet]`: the module's head. */
export function main(argv = process.argv.slice(2), o = {}) {
  const root = o.root || ROOT;
  const print = o.print || ((line) => process.stdout.write(`${line}\n`));
  const error = o.error || ((line) => process.stderr.write(`${line}\n`));
  if (argv.includes("--check")) {
    const why = wrong(root);
    if (why) print(why);
    return 0;
  }
  if (argv.includes("--ensure")) {
    ensure(print, { ...o, root });
    return 0;
  }
  if (argv.includes("--if-needed") && !wrong(root)) {
    print("the platform's page is built and up to date");
    return 0;
  }
  try {
    build({ ...o, root, quiet: argv.includes("--quiet") });
  } catch (e) {
    if (!(e instanceof BuildError)) throw e;
    error(`error: ${e.message}`);
    return e instanceof NoTools ? 2 : 1;
  }
  const at = places(root);
  print(
    `built the platform's page into ${at.static}, its panel kit into ${at.kit}` +
      [...panels(root), ...backends(root), ...platform(root)].map((out) => `, ${path.relative(root, out)}`).join(""),
  );
  return 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(fs.realpathSync(process.argv[1])).href)
  process.exitCode = main();
