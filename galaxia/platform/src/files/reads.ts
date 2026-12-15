// What an app may read of a folder's files, for its panel (livedocs.py's `resolve`, `create`, `file_list`, `about`):
// only under the root it names, its links followed -- a new file or folder, Go to file's list (git's, in a git project,
// git a job of the home's supervisor: `jobs`, connections/services/jobs.ts; and, file_kinds.ts, what an editor shows a
// file as when not its text). Each refusal a FileRefused; an OS error's words as the OS says them. (The files' live
// documents are the editor apps' own: lighthouse-fileedit's.)
import fs from "node:fs";
import { compareKeys } from "../shared/order.ts";
import path from "node:path";
import type { Jobs } from "../interfaces/services.ts";
import { code, FileError, fileError, FileRefused, lexists, realpath } from "./paths.ts";

export { FileError, fileError, FileRefused, homeFolder, mtimeOf, realpath, userName } from "./paths.ts";
export { about } from "./file_kinds.ts";

export const MAX_ENTRIES = 2000; // the most entries listed of one directory
export const SKIPPED = new Set([
  ".git",
  "node_modules",
  "__pycache__",
  ".venv",
  "venv",
  ".mypy_cache",
  ".pytest_cache",
  ".ruff_cache",
  ".tox",
  ".DS_Store",
]);
export const FILES_MAX = 20000; // the most files Go to file is given of one folder
export const FILES_S = 2.0; // seconds a folder's walk for them may take
export const GIT_FILES_WAIT = 10; // seconds git's list of them may take
export const MAX_BYTES = 2_000_000; // the largest file opened
export const TEMP = ".ag-edit"; // what a file being saved is written as first, beside it: not listed

// -------------------------------------------------------------------------------- a file of text

/** `path`, with its links followed, if it is under `root` (likewise): what the page may list, open or save. */
export function resolve(file: string, root: string): string {
  if (!file || !root || !path.isAbsolute(file) || !path.isAbsolute(root))
    throw new FileRefused("an absolute path and the directory it is under, please");
  const real = realpath(file);
  const top = realpath(root);
  if (!(top === "/" || real === top || real.startsWith(top + "/")))
    throw new FileRefused(`${file} is not under ${root}`);
  return real;
}

/** os.path.isdir. */
function isDirAt(p: string): boolean {
  try {
    return fs.statSync(p).isDirectory();
  } catch {
    return false;
  }
}

/** The folder `name` made, with every folder above it; one already there is no error. */
function makedirs(name: string): void {
  try {
    fs.mkdirSync(name, { recursive: true });
  } catch (err) {
    if (!isDirAt(name)) throw fileError(err, name);
  }
}

/** A new file, empty -- or a folder -- at `path` under `root`, the folders above it made too (the Editor's New file,
 * New folder; a name such as "src/a.py" makes `src` as well): refused where anything is already. */
export function create(file: string, root: string, folder = false): Record<string, unknown> {
  if (!file || !root || !path.isAbsolute(file) || !path.isAbsolute(root))
    throw new FileRefused("an absolute path and the directory it is under, please");
  const trimmed = file.replace(/\/+$/, "");
  const name = path.basename(trimmed);
  if (!name || name === "." || name === ".." || file.includes("\0")) throw new FileRefused("give it a name");
  const real = resolve(trimmed, root);
  if (lexists(real)) throw new FileRefused(`${name} already exists`);
  try {
    makedirs(path.dirname(real));
    try {
      if (folder) fs.mkdirSync(real);
      else fs.closeSync(fs.openSync(real, "wx"));
    } catch (err) {
      throw fileError(err, real);
    }
  } catch (err) {
    const c = (err as FileError).code;
    if (c === "EEXIST") throw new FileRefused(`${name} already exists, or a file is in the way`);
    if (c === "ENOTDIR") throw new FileRefused(`a file is in the way of ${name}`);
    if (c === "EACCES" || c === "EPERM") throw new FileRefused(`no permission to write in ${path.dirname(real)}`);
    throw err;
  }
  return { path: real, dir: folder };
}

/** The files under `directory`, as paths from it, for the Editor's Go to file: in a git project, git's list of them
 * (those it tracks, and new ones it does not ignore; git a job of `jobs`); else -- not one, or git not run (not there,
 * a platform under no supervisor) -- a walk, the nearest first, of the folders but those listings leave out (SKIPPED),
 * links to folders not followed. At most FILES_MAX of them, the walk at most FILES_S seconds: `more`, there were
 * more. */
export async function fileList(
  directory: string,
  root: string,
  jobs: Jobs,
  max = FILES_MAX,
): Promise<Record<string, unknown>> {
  const real = resolve(directory, root);
  if (!isDirAt(real)) throw new FileRefused(`${directory} is not a directory`);
  const got = await gitFiles(real, jobs);
  if (got !== null) {
    const listed = got.filter((f) => !f.endsWith(TEMP) && !f.split("/").some((part) => SKIPPED.has(part)));
    const sorted = listed
      .map((f) => ({ f, k: [f.split("/").length - 1, f.toLowerCase()] }))
      .sort((p, q) => compareKeys(p.k, q.k))
      .map((p) => p.f);
    const kept = sorted.slice(0, max).filter((f) => {
      try {
        return fs.statSync(path.join(real, f)).isFile(); // not one deleted since, nor a submodule
      } catch {
        return false;
      }
    });
    return { dir: directory, files: kept, more: sorted.length > max, git: true };
  }
  const found: string[] = [];
  let more = false;
  const until = performance.now() + FILES_S * 1000;
  const todo: string[] = [""];
  while (todo.length && !more) {
    const rel = todo.shift() as string;
    let entries: fs.Dirent[];
    try {
      entries = fs.readdirSync(path.join(real, rel), { withFileTypes: true });
    } catch {
      continue; // unreadable: left out
    }
    const named = entries
      .map((e) => ({ e, k: [e.name.toLowerCase()] }))
      .sort((p, q) => compareKeys(p.k, q.k))
      .map((p) => p.e);
    for (const entry of named) {
      if (SKIPPED.has(entry.name) || entry.name.endsWith(TEMP)) continue;
      const p = rel ? `${rel}/${entry.name}` : entry.name;
      try {
        if (entry.isDirectory()) todo.push(p);
        else if (entry.isFile() || (entry.isSymbolicLink() && isFileAt(path.join(real, p)))) found.push(p);
      } catch {
        continue;
      }
      if (found.length >= max || performance.now() > until) {
        more = true;
        break;
      }
    }
  }
  return { dir: directory, files: found, more: more || (todo.length > 0 && found.length >= max), git: false };
}

function isFileAt(p: string): boolean {
  try {
    return fs.statSync(p).isFile();
  } catch (err) {
    if (code(err) === "ENOENT") return false;
    throw err;
  }
}

/** git's list of the files under `real`, as paths from it -- those it tracks and the new ones it does not ignore --
 * if `real` is in a git work tree (git a job of `jobs`); else, or git not run or not in time, null. */
async function gitFiles(real: string, jobs: Jobs): Promise<string[] | null> {
  let got;
  try {
    got = await jobs.run(["git", "-C", real, "ls-files", "-z", "--cached", "--others", "--exclude-standard"], {
      wait: GIT_FILES_WAIT,
    });
  } catch {
    return null; // (git not there, or no supervisor to run it)
  }
  if (got.code !== 0 || got.timedOut) return null;
  const seen = new Set<string>();
  for (const f of got.stdout.split("\0")) if (f) seen.add(f);
  return [...seen];
}
