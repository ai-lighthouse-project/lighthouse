// The protocol's readers on the disk, Node's alone (`@lighthouse/protocol/node`; the rest of the package runs anywhere):
// an app's manifest loaded from its folder -- lighthouse_interface's manifest.py's `load`, its app.toml parsed as tomllib
// parses it (smol-toml, its integers told from its floats) and the files it names read and checked there -- and
// whether an app is first party (capabilities.py's `first_party`), by its folder.
//
//   loadManifest(folder)          the manifest of the app in `folder`: its app.toml read and checked, with the files it
//                                 names (its panel's entry, its instructions file, ...) found there
//   NODE_FILES                    the disk, as parseManifest reads a manifest's files (realpath as Python's)
//   realpath(path)                os.path.realpath: each link resolved, as far as the path is there
//   firstParty(manifest, shipped) whether the app was read from a folder directly in one of `shipped` (where Lighthouse
//                                 keeps the apps it ships) or one LIGHTHOUSE_FIRST_PARTY_APPS names (tests)
import fs from "node:fs";
import nodePath from "node:path";
import process from "node:process";
import { parse as parseToml, TomlError } from "smol-toml";
import { FILE, ManifestError, type Manifest } from "../src/manifest.ts";
import { parseManifest, type Files } from "../src/manifest-parse.ts";
import { dirname, isAbs, join, normpath } from "../src/py.ts";

/** Where a test's first party apps' folders are, os.pathsep apart (capabilities.py's FIRST_PARTY_ENV). */
export const FIRST_PARTY_ENV = "LIGHTHOUSE_FIRST_PARTY_APPS";

/** os.path.abspath */
export const abspath = (p: string): string => normpath(isAbs(p) ? p : join(process.cwd(), p));

/** os.path.realpath(path) (not strict; Python 3.13's walk): absolute, each symbolic link in it resolved -- a link's
 * target read as the path goes, so a ".." after a link is the target's parent -- as far as the path is there; a link
 * that loops, left as it is. */
export function realpath(filename: string): string {
  // the parts not yet resolved, the next last; a null, a link's target resolved: the link's path before it
  const rest: (string | null)[] = filename.split("/").reverse();
  let count = rest.length,
    path = filename.startsWith("/") ? "/" : process.cwd();
  const seen = new Map<string, string | null>(); // a link's path -> its target resolved (null: not yet)
  while (count) {
    const name = rest.pop();
    if (name === null) {
      seen.set(rest.pop() as string, path);
      continue;
    }
    count -= 1;
    if (!name || name === ".") continue;
    if (name === "..") {
      path = path.slice(0, path.lastIndexOf("/")) || "/";
      continue;
    }
    const next = path === "/" ? path + name : `${path}/${name}`;
    let target: string;
    try {
      if (!fs.lstatSync(next).isSymbolicLink()) {
        path = next;
        continue;
      }
      if (seen.has(next)) {
        path = seen.get(next) ?? next; // resolved before; or a loop, left
        continue;
      }
      target = fs.readlinkSync(next, "utf8");
    } catch {
      path = next;
      continue;
    }
    if (target.startsWith("/")) path = "/";
    seen.set(next, null);
    rest.push(next, null);
    const parts = target.split("/").reverse();
    rest.push(...parts);
    count += parts.length;
  }
  return path;
}

/** strerror(errno) for what Node names by its code, as Python's OSError says it. */
const STRERROR: Readonly<Record<string, string>> = {
  ENOENT: "No such file or directory",
  EISDIR: "Is a directory",
  ENOTDIR: "Not a directory",
  EACCES: "Permission denied",
  EPERM: "Operation not permitted",
  ELOOP: "Too many levels of symbolic links",
  ENAMETOOLONG: "File name too long",
  EMFILE: "Too many open files",
  EIO: "Input/output error",
};
/** A Node error with Python's `strerror`. */
function osError(e: unknown): unknown {
  const err = e as NodeJS.ErrnoException;
  if (!err || typeof err.code !== "string") return e;
  const said = /^[A-Z]+: ([^,]+)/.exec(err.message || "");
  const words = STRERROR[err.code] ?? (said ? said[1][0].toUpperCase() + said[1].slice(1) : err.code);
  return Object.assign(err, { strerror: words });
}

const UTF8 = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });

/** The disk, as parseManifest reads a manifest's files from its folder. */
export const NODE_FILES: Files = {
  realpath,
  isFile(path) {
    try {
      return fs.statSync(path).isFile();
    } catch {
      return false;
    }
  },
  readText(path) {
    let bytes: Uint8Array;
    try {
      bytes = fs.readFileSync(path);
    } catch (e) {
      throw osError(e);
    }
    return UTF8.decode(bytes);
  },
};

/** The manifest of the app in `folder`: its app.toml read and checked, with the files it names (its panel's entry, its
 * instructions file) found there. Throws a ManifestError: `<folder>/app.toml: <key>: <why>` (a TOML error, in
 * smol-toml's words, not tomllib's). */
export function loadManifest(folder: string): Manifest {
  const path = join(folder, FILE);
  let bytes: Uint8Array;
  try {
    bytes = fs.readFileSync(path);
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code === "ENOENT") throw new ManifestError(`${path}: no such file`);
    throw e;
  }
  const text = UTF8.decode(bytes);
  // (a byte order mark: no TOML to tomllib, which reads none -- smol-toml would read past it)
  if (text.startsWith("\ufeff")) throw new ManifestError(`${path}: Invalid statement (at line 1, column 1)`);
  let data: unknown;
  try {
    data = parseToml(text, { integersAsBigInt: true });
  } catch (e) {
    if (e instanceof TomlError) throw new ManifestError(`${path}: ${e.message}`);
    throw e;
  }
  return parseManifest(data, abspath(folder), { where: path, files: NODE_FILES, numbers: "bigint" });
}

/** Whether app `manifest` is first party: read from a folder of its own directly in one of `shipped` -- where Lighthouse
 * keeps the apps it ships, as the platform names it -- or in one LIGHTHOUSE_FIRST_PARTY_APPS names (tests). An app parsed
 * from no folder, or installed (in <home>/apps), or found on LIGHTHOUSE_APPS_PATH elsewhere, is not. */
export function firstParty(manifest: { readonly folder: string | null }, shipped: Iterable<string> = []): boolean {
  if (!manifest.folder) return false;
  const parent = dirname(realpath(manifest.folder));
  const roots = [...shipped, ...(process.env[FIRST_PARTY_ENV] || "").split(nodePath.delimiter).filter((p) => p)];
  return roots.some((r) => r && parent === realpath(r));
}
