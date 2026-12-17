// Installing and uninstalling apps (DESIGN.md, "Apps from outside"; step 15, 15.9 -- application_layer/installer/
// installing.py, its rules): what the platform's Apps page, a new home's first run and `lighthouse apps install` (an
// agent's too) do on the disk. An app found is installed and on in every group (finding.ts); these change what is
// found. A home's apps are in its <home>/apps/.
//
//   stage(source)             a folder or a git URL -- or the name of an app of Lighthouse's index, its source -- copied
//                             aside, into <home>/apps/.incoming/<id>, and its app.toml read with every check the
//                             manifest's reading makes -> Staged; a bad one is removed again: InstallError
//   staged(id)                a staged app, read again
//   install(id, update)       a staged app moved to <home>/apps/<name>/ (beside the data/ it may have there from
//                             before), with where it came from (SOURCE), and -- one with dependencies -- its own Python
//                             environment made there (the Python SDK's command: environment.ts) -> its Manifest;
//                             `update`: in place of the one there, its data/ kept, and its backend's log (LOG)
//   discard(id)               a staged app removed, not installed
//   uninstall(name, folder, data)   an app found in `folder` uninstalled: one installed in the home, its folder
//                             removed but its data/ (`data`: that too); one of LIGHTHOUSE_APPS_PATH's or Lighthouse's own:
//                             InstallError, saying where
//   dataPath(name)            an app's data folder, <home>/apps/<name>/data (`dataFolder`: made)
//   source(folder)            where an installed app came from: {kind: "git"|"folder", source, commit, code, at}
//   installedCode(folder)     the code installed there (SOURCE's `code`: its commit, or -- one from a folder -- its
//                             files' hash, filesCode), or null: an app's backend restarted only when this changes
//                             (apps/hosted.ts), so installing the same code again keeps it running
//   latest(url)               a git source's newest commit (its HEAD), or null
//   index()                   Lighthouse's index of apps to install (index.toml, shipped with the package;
//                             LIGHTHOUSE_APPS_INDEX names another, "" none): [{name, label, description, source, default,
//                             needs}]
//
// An app whose manifest asks a newer protocol than this Lighthouse speaks is refused as it is staged, saying which; so is
// one asking a system capability, which only an app that comes with Lighthouse may (`chat`), saying so. git runs as a job
// of the home's supervisor (`jobs`, handed in: connections/services/jobs.ts -- never a password prompt nobody sees),
// as the SDK's command does (environment.ts); a platform under no supervisor stages nothing from git, saying so.
import { createHash, randomUUID } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  checkedOf,
  installRefusal,
  ManifestError,
  TooNewError,
  MANIFEST_FILE as FILE,
  pyRepr,
  tooNew,
  type Manifest,
} from "@lighthouse/protocol";
import { truthy } from "../shared/arguments.ts";
import { firstParty, loadManifest, realpath } from "@lighthouse/protocol/node";
import { parse as parseToml } from "smol-toml";
import type { Jobs, Ran } from "../interfaces/services.ts";
import type { Clock } from "../shared/clock.ts";
import { dumps } from "../shared/http_answers.ts";

export const INCOMING = ".incoming"; // <home>/apps/.incoming/<id>: staged apps, waiting to be installed
export const SOURCE = ".ag-installed.json"; // in an installed app's folder: where it came from, and when
export const KEEP = "data"; // an app's own files, in its folder: kept when it is uninstalled or updated
/** Its backend's log, in its folder (apps/hosted.ts's; the supervisor appends to it, and the platform its own lines):
 * kept when it is updated -- one file of its lines before, during and after, an update stopping its backend. (Cleared
 * with the rest, it was removed at every update, and the backend stopped wrote on to the file removed: 2026-12-09.) */
export const LOG = "log";
export const VENV = ".venv"; // an app's own Python environment, in its folder (the Python SDK's)
/** What a folder installed from is copied without, at every depth (shutil.ignore_patterns): its data (the app's own,
 * kept), what git and Python keep, and its node_modules -- a TypeScript app's backend runs as one built file. */
export const NOT_COPIED = ["data", ".git", "__pycache__", ".DS_Store", VENV, "node_modules"];
export const GIT_WAIT = 120; // seconds a clone may take
export const LS_WAIT = 20; // and `git ls-remote`
export const STALE = 24 * 3600; // a staged app older than this is removed when another is staged
const GIT_URL = /^(?:https?|ssh|git|file):\/\/|^[\p{L}\p{N}_.-]+@[\p{L}\p{N}_.-]+:|\.git\/?$/u;
const HOST_PATH = /^(?:github\.com|gitlab\.com|bitbucket\.org|codeberg\.org)\//;
export const INDEX_ENV = "LIGHTHOUSE_APPS_INDEX"; // set: the index read from this file instead ("" none)
/** what git says when it can't reach the host, and when the repository is private (or gone) -- so the user is told */
const NO_NETWORK =
  /could not resolve host|couldn't connect|failed to connect|connection timed out|network is unreachable|unable to access/i;
const NO_ACCESS =
  /repository not found|could not read username|authentication failed|permission denied|terminal prompts disabled|access denied|not authorized/i;

/** Why an app can't be staged, installed or uninstalled, in words the user reads. */
export class InstallError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "InstallError";
  }
}

export interface Staged {
  id: string;
  folder: string;
  manifest: Manifest;
  source: Record<string, unknown>;
}

/** An app of Lighthouse's index. */
export interface IndexEntry {
  name: string;
  label: string;
  description: string;
  source: string;
  default: boolean;
  needs: string;
}

/** os.path.expanduser, for "~" and "~/..." */
function expanduser(p: string): string {
  return p === "~" || p.startsWith("~/") ? os.homedir() + p.slice(1) : p;
}

function isDir(p: string): boolean {
  try {
    return fs.statSync(p).isDirectory();
  } catch {
    return false;
  }
}

function isFile(p: string): boolean {
  try {
    return fs.statSync(p).isFile();
  } catch {
    return false;
  }
}

function removeTree(p: string): void {
  try {
    fs.rmSync(p, { recursive: true, force: true });
  } catch {
    // (shutil.rmtree's ignore_errors)
  }
}

function lastLine(text: string): string {
  const lines = (text || "")
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l);
  return lines.length ? lines[lines.length - 1] : "";
}

/** A source that is a git repository's URL, as git takes it (a bare github.com/... gets https://); null: not one. */
export function gitUrl(source: string): string | null {
  const s = source.trim();
  if (HOST_PATH.test(s)) return "https://" + s;
  return GIT_URL.test(s) && !isDir(expanduser(s)) ? s : null;
}

/** Why git couldn't clone `url`, for the user: no network, no access (a private repository, or none there), else
 * git's own last words. */
export function gitFailed(url: string, said: string): string {
  const last = lastLine(said) || "it failed";
  if (NO_NETWORK.test(said || "")) return `couldn't reach ${url}: no network? (${last})`;
  if (NO_ACCESS.test(said || ""))
    return (
      `no access to ${url}: the repository is private or gone -- sign git in to its host (a credential ` +
      `helper, or \`gh auth login\`), then try again (${last})`
    );
  return `git couldn't clone ${url}: ${last}`;
}

/** The folder `from` copied to `to` as shutil.copytree(symlinks=True, ignore=NOT_COPIED) copies it: a link as a link,
 * what NOT_COPIED names left out at every depth, each file's mode and times kept. */
export function copyTree(from: string, to: string): void {
  fs.cpSync(from, to, {
    recursive: true,
    verbatimSymlinks: true,
    preserveTimestamps: true,
    errorOnExist: true,
    force: false,
    filter: (src) => src === from || !NOT_COPIED.includes(path.basename(src)),
  });
}

/** The code of the app copied into `folder` (its files, but SOURCE and what NOT_COPIED names: a link as its target), as
 * one hash: what SOURCE's `code` says for an app installed from a folder. */
export function filesCode(folder: string): string {
  const hash = createHash("sha256");
  const walk = (dir: string, rel: string) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => (a.name < b.name ? -1 : 1))) {
      if (NOT_COPIED.includes(entry.name) || (!rel && entry.name === SOURCE)) continue;
      const p = path.join(dir, entry.name);
      const r = rel ? `${rel}/${entry.name}` : entry.name;
      if (entry.isSymbolicLink()) hash.update(`l ${r}\0${fs.readlinkSync(p)}\0`);
      else if (entry.isDirectory()) walk(p, r);
      else if (entry.isFile()) hash.update(`f ${r}\0`).update(createHash("sha256").update(fs.readFileSync(p)).digest());
    }
  };
  walk(folder, "");
  return `sha256:${hash.digest("hex").slice(0, 32)}`;
}

/** The code installed in `folder` (module doc): SOURCE's `code` -- or, an app installed from git before it was kept,
 * its `commit`; null: none known (an app the installer didn't install, or one from a folder before). */
export function installedCode(folder: string): string | null {
  let got: unknown;
  try {
    got = JSON.parse(fs.readFileSync(path.join(folder, SOURCE), "utf8"));
  } catch {
    return null;
  }
  if (!got || typeof got !== "object") return null;
  const { code, commit } = got as Record<string, unknown>;
  if (typeof code === "string" && code) return code;
  return typeof commit === "string" && commit ? commit : null;
}

/** shutil.move: `src` renamed to `dst` -- into it, where `dst` is a folder (one there of that name: an Error). */
function move(src: string, dst: string): void {
  let to = dst;
  if (isDir(dst)) {
    to = path.join(dst, path.basename(src));
    if (fs.existsSync(to)) throw new Error(`Destination path '${to}' already exists`);
  }
  try {
    fs.renameSync(src, to);
  } catch (err) {
    if ((err as NodeJS.ErrnoException).code !== "EXDEV") throw err;
    fs.cpSync(src, to, { recursive: true, verbatimSymlinks: true, preserveTimestamps: true });
    removeTree(src);
  }
}

/** What the installer does on the disk of a home (module doc). `env`: where LIGHTHOUSE_APPS_INDEX is read; `index`:
 * Lighthouse's own index's file; `environment`: an app's own Python made (the SDK's command, environment.ts) -- its
 * failure an Error whose words the user reads; `jobs`: git run (the home's supervisor's). */
export class Installing {
  readonly home: string;
  readonly shipped: string;
  private clock: Clock;
  private env: NodeJS.ProcessEnv;
  private indexFile: string;
  private makeEnvironment: (folder: string) => Promise<void>;
  private jobs: Jobs;

  constructor(o: {
    home: string;
    shipped: string;
    clock: Clock;
    index: string;
    environment: (folder: string) => Promise<void>;
    jobs: Jobs;
    env?: NodeJS.ProcessEnv;
  }) {
    this.home = o.home;
    this.shipped = o.shipped;
    this.clock = o.clock;
    this.indexFile = o.index;
    this.makeEnvironment = o.environment;
    this.jobs = o.jobs;
    this.env = o.env ?? process.env;
  }

  appsDir(): string {
    return path.join(this.home, "apps");
  }

  private incoming(id: string): string {
    if (!/^[0-9a-f]{32}$/.test(id || "")) throw new InstallError("no such staged app");
    return path.join(this.appsDir(), INCOMING, id);
  }

  /** `source` -- a folder, a git URL, or an app of the index by its name -- copied aside and its manifest read. */
  async stage(source: string): Promise<Staged> {
    if (!(source || "").trim()) throw new InstallError("say where the app is: a folder, or a git URL");
    const named = this.index().find((e) => e.name === source.trim());
    if (named && !isDir(expanduser(source.trim()))) source = named.source; // `lighthouse apps install notes`
    this.sweep();
    const id = randomUUID().replace(/-/g, ""); // (uuid4().hex)
    const dest = this.incoming(id);
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    const url = gitUrl(source);
    let where: Record<string, unknown>;
    let m: Manifest;
    try {
      if (url) {
        const got = await this.git(["clone", "--depth", "1", "--quiet", url, dest], GIT_WAIT);
        if (got.code !== 0) throw new InstallError(gitFailed(url, got.stderr));
        const commit = (await this.git(["-C", dest, "rev-parse", "HEAD"], 10)).stdout.trim();
        removeTree(path.join(dest, ".git"));
        where = { kind: "git", source: url, commit, code: commit };
      } else {
        const from = realpath(path.resolve(expanduser(source.trim())));
        if (!isDir(from)) throw new InstallError(`${source} isn't a folder or a git URL`);
        if (!isFile(path.join(from, FILE))) throw new InstallError(`${source}: no ${FILE} in it, so it isn't an app`);
        copyTree(from, dest);
        where = { kind: "folder", source: from, commit: "", code: filesCode(dest) };
      }
      try {
        m = loadManifest(dest);
      } catch (err) {
        if (err instanceof TooNewError) throw new InstallError(err.message); // (1.11: "update Lighthouse", as it says)
        if (err instanceof ManifestError) throw new InstallError(`${FILE}: ${err.message}`);
        throw err;
      }
      const newer = tooNew(m) || installRefusal(checkedOf(m), firstParty(m, [this.shipped])); // (never first party)
      if (newer) throw new InstallError(newer);
    } catch (err) {
      removeTree(dest);
      throw err;
    }
    fs.writeFileSync(path.join(dest, SOURCE), dumps({ ...where, at: this.clock.now() }));
    return { id, folder: dest, manifest: m, source: where };
  }

  /** A staged app, read again. */
  staged(id: string): Staged {
    const dest = this.incoming(id);
    if (!isFile(path.join(dest, FILE)))
      throw new InstallError("no such staged app (it was installed, discarded, or is a day old)");
    let m: Manifest;
    try {
      m = loadManifest(dest);
    } catch (err) {
      if (err instanceof ManifestError) throw new InstallError(`${FILE}: ${err.message}`);
      throw err;
    }
    return { id, folder: dest, manifest: m, source: this.source(dest) };
  }

  discard(id: string): void {
    removeTree(this.incoming(id));
  }

  /** The staged app moved into <home>/apps/<name>/ (module doc). Refused, unless `update`: one installed there. */
  async install(id: string, update = false): Promise<Manifest> {
    const st = this.staged(id);
    const name = st.manifest.name;
    const target = path.join(this.appsDir(), name);
    const there = isFile(path.join(target, FILE));
    if (there && !update) throw new InstallError(`${name} is installed already: update it instead`);
    if (update && !there) throw new InstallError(`${name} isn't installed, so there's nothing to update`);
    fs.mkdirSync(target, { recursive: true });
    if (there) clear(target, [KEEP, LOG]);
    for (const entry of fs.readdirSync(st.folder))
      if (entry !== KEEP) move(path.join(st.folder, entry), path.join(target, entry));
    removeTree(st.folder);
    try {
      await this.makeEnvironment(target);
    } catch (err) {
      clear(target, [KEEP, LOG]); // not installed after all: nothing it needs is there
      throw new InstallError(`${name} wasn't installed: ${(err as Error).message}`);
    }
    return loadManifest(target);
  }

  /** App `name`, found in `folder`, uninstalled (module doc) -> how: "home". */
  uninstall(name: string, folder: string, origin: string, data = false): string {
    if (origin === "lighthouse") throw new InstallError(`${name} comes with Lighthouse: it can't be uninstalled`);
    if (origin === "path")
      throw new InstallError(`${name} is in ${path.dirname(folder)} (on LIGHTHOUSE_APPS_PATH): remove it there`);
    const own = path.join(this.appsDir(), name);
    if (data) removeTree(own);
    else clear(own);
    return origin;
  }

  /** App `name`'s data folder: <home>/apps/<name>/data, whether or not it is there yet. */
  dataPath(name: string): string {
    return path.join(this.appsDir(), name, KEEP);
  }

  /** App `name`'s data folder, made. */
  dataFolder(name: string): string {
    const p = this.dataPath(name);
    fs.mkdirSync(p, { recursive: true });
    return p;
  }

  /** Where the app installed in `folder` came from (SOURCE), {} if it doesn't say. */
  source(folder: string): Record<string, unknown> {
    try {
      const got: unknown = JSON.parse(fs.readFileSync(path.join(folder, SOURCE), "utf8"));
      return got && typeof got === "object" && !Array.isArray(got) ? (got as Record<string, unknown>) : {};
    } catch {
      return {};
    }
  }

  /** The newest commit of a git source (its HEAD), null if git can't say (offline, gone). */
  async latest(url: string): Promise<string | null> {
    let got: Ran;
    try {
      got = await this.git(["ls-remote", url, "HEAD"], LS_WAIT);
    } catch (err) {
      if (err instanceof InstallError) return null;
      throw err;
    }
    const first = (got.stdout || "").split(/\s+/).filter((w) => w);
    return got.code === 0 && first.length ? first[0] : null;
  }

  /** Lighthouse's index of apps to install (module doc): each {name, label, description, source, default, needs} --
   * `default`: installed on a home's first run. */
  index(): IndexEntry[] {
    const file = INDEX_ENV in this.env ? (this.env[INDEX_ENV] as string) : this.indexFile;
    if (!file) return [];
    let entries: unknown;
    try {
      entries = (parseToml(fs.readFileSync(file, "utf8"), { integersAsBigInt: true }) as Record<string, unknown>).apps;
    } catch {
      return [];
    }
    const out: IndexEntry[] = [];
    for (const e of Array.isArray(entries) ? entries : []) {
      if (!e || typeof e !== "object" || Array.isArray(e)) continue;
      const d = e as Record<string, unknown>;
      if (typeof d.name !== "string" || typeof d.source !== "string") continue;
      out.push({
        name: d.name,
        label: str(truthy(d.label) ? d.label : d.name),
        description: str(truthy(d.description) ? d.description : ""),
        source: d.source,
        default: d.default === true,
        needs: str(truthy(d.needs) ? d.needs : ""),
      });
    }
    return out;
  }

  /** Staged apps a day old removed (never installed or discarded: a page closed mid-install). */
  private sweep(): void {
    const root = path.join(this.appsDir(), INCOMING);
    if (!isDir(root)) return;
    const now = this.clock.now();
    for (const entry of fs.readdirSync(root)) {
      const p = path.join(root, entry);
      try {
        if (now - fs.statSync(p).mtimeMs / 1000 > STALE) removeTree(p);
      } catch {
        // (gone meanwhile)
      }
    }
  }

  /** git run with `args`, `wait` seconds at most -> what it said. InstallError: not there, not run, not in time. */
  private async git(args: string[], wait: number): Promise<Ran> {
    let got: Ran;
    try {
      got = await this.jobs.run(["git", ...args], {
        wait,
        env: { ...process.env, GIT_TERMINAL_PROMPT: "0" }, // never a password prompt nobody sees
      });
    } catch (err) {
      if ((err as NodeJS.ErrnoException).code === "ENOENT")
        throw new InstallError("git isn't installed, so an app can't be installed from a git URL");
      throw new InstallError(`git couldn't be run: ${(err as Error).message}`);
    }
    if (got.timedOut) throw new InstallError(`git timed out after ${Math.trunc(wait)} s`);
    return got;
  }
}

/** str(v), as Python says a value. */
function str(v: unknown): string {
  return typeof v === "string" ? v : pyRepr(v, "bigint");
}

/** Everything in an app's folder removed but its data/ -- and what else `keep` names. */
export function clear(folder: string, keep: readonly string[] = [KEEP]): void {
  if (!isDir(folder)) return;
  for (const entry of fs.readdirSync(folder)) {
    if (keep.includes(entry)) continue;
    const p = path.join(folder, entry);
    const st = fs.lstatSync(p);
    if (st.isDirectory()) removeTree(p);
    else fs.rmSync(p);
  }
}
