// How an app's manifest is read (manifest-parse.ts, manifest-tables.ts): the Python's _Reader -- each key taken as
// its type, else refused saying where (`<file>: <key>: <why>`, as manifest.py words it) -- and what reading one needs
// besides: a key's place in a table, a value as the manifest keeps it, a path in the app's folder and a file's text
// there, read through `Files` (the disk's: @lighthouse/protocol/node).
import { ManifestError, type Backend } from "./manifest.ts";
import { commonpath, isAbs, join, pyRepr, pyType, strRepr, type Numbers } from "./py.ts";

/** How the files a manifest names are read from its folder, where the Python reads the disk: @lighthouse/protocol/node's
 * NODE_FILES, or a test's own. */
export interface Files {
  /** os.path.realpath(path): absolute, each symbolic link in it resolved, as far as the path is there */
  realpath(path: string): string;
  /** os.path.isfile(path): a regular file is there (or a link to one) */
  isFile(path: string): boolean;
  /** The file's text, decoded as UTF-8 (a BOM kept). Throws an Error with a `strerror` (an OSError's words: "No such
   * file or directory") when it can't be read; anything else wrong (not UTF-8), any other Error. */
  readText(path: string): string;
}

export type Dict = Record<string, unknown>;
/** The folder a manifest is read from, and how its files are read. */
export type Disk = { folder: string; files: Files } | null;

export const isDict = (v: unknown): v is Dict =>
  !!v && typeof v === "object" && !Array.isArray(v) && !(v instanceof Date);
export const has = (d: Dict, key: string): boolean => Object.hasOwn(d, key);
/** d.get(key, default) */
export const get = (d: Dict, key: string, otherwise?: unknown): unknown => (has(d, key) ? d[key] : otherwise);
/** Whether its names are each its own. */
export const unique = (names: readonly unknown[]): boolean => new Set(names).size === names.length;
/** A value as the manifest keeps it: JSON's (an integer TOML gave a bigint, a number). */
export function plain(v: unknown): unknown {
  if (typeof v === "bigint") return Number(v);
  if (Array.isArray(v)) return v.map(plain);
  if (isDict(v)) return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, plain(x)]));
  return v;
}
/** `needle in haystack`, as Python's `in` reads a value: a dict's keys, a list's items, a str's text. */
export function pyIn(needle: string, haystack: unknown): boolean {
  if (typeof haystack === "string") return haystack.includes(needle);
  if (Array.isArray(haystack)) return haystack.includes(needle);
  if (isDict(haystack)) return has(haystack, needle);
  throw new TypeError(`argument of type '${pyType(haystack)}' is not iterable`);
}
/** JSON, its integers bigints where the manifest's numbers are (as Python's json tells an int from a float, by how it
 * is written, where the engine says). */
export function parseJson(text: string, numbers: Numbers): unknown {
  if (numbers !== "bigint") return JSON.parse(text);
  return JSON.parse(text, (_key: string, value: unknown, context?: { source?: string }) => {
    if (typeof value !== "number") return value;
    const source = context?.source;
    const integer = source === undefined ? Number.isInteger(value) : /^-?\d+$/.test(source);
    return integer ? BigInt(source ?? value) : value;
  });
}

/** Why `pattern` is no regular expression -- re.compile's question, asked of this platform's: its Python forms
 * ((?P<name>...), (?P=name), flags at its start) read as JavaScript's -- or "". */
export function patternRefusal(pattern: string): string {
  let source = pattern.replace(/\(\?P</g, "(?<").replace(/\(\?P=(\w+)\)/g, "\\k<$1>"),
    flags = "";
  const lead = /^\(\?([aiLmsux]+)\)/.exec(source);
  if (lead) [flags, source] = [[...new Set(lead[1].replace(/[aLux]/g, ""))].join(""), source.slice(lead[0].length)];
  try {
    new RegExp(source, flags);
    return "";
  } catch (e) {
    return (e as Error).message;
  }
}

export class Reader {
  readonly where: string;
  readonly numbers: Numbers;
  constructor(where: string, numbers: Numbers) {
    this.where = where;
    this.numbers = numbers;
  }
  fail(key: string, why: string): never {
    throw new ManifestError(`${this.where}: ${key}: ${why}`);
  }
  repr(v: unknown): string {
    return pyRepr(v, this.numbers);
  }
  string(d: Dict, key: string, otherwise: string | null = null, at = ""): string {
    const v = get(d, key, otherwise);
    if (v === null || v === undefined) this.fail(at + key, "required");
    if (typeof v !== "string") this.fail(at + key, `a string, not ${pyType(v, this.numbers)}`);
    return v;
  }
  flag(d: Dict, key: string, at = ""): boolean {
    return this.flagDefault(d, key, false, at);
  }
  flagDefault(d: Dict, key: string, otherwise: boolean, at = ""): boolean {
    const v = get(d, key, otherwise);
    if (typeof v !== "boolean") this.fail(at + key, `true or false, not ${this.repr(v)}`);
    return v;
  }
  strings(d: Dict, key: string, at = ""): string[] {
    const v = get(d, key, []);
    if (!Array.isArray(v) || !v.every((x) => typeof x === "string")) this.fail(at + key, "a list of strings");
    return [...(v as string[])];
  }
  tables(d: Dict, key: string): Dict[] {
    const v = get(d, key, []);
    if (!Array.isArray(v) || !v.every(isDict)) this.fail(key, `a list of tables ([[${key}]])`);
    return v as Dict[];
  }
}

export function known(r: Reader, d: unknown, at: string, keys: readonly string[]): asserts d is Dict {
  if (!isDict(d)) r.fail(at.replace(/\.+$/, "") || "the file", "a table");
  for (const k of Object.keys(d))
    if (!keys.includes(k)) r.fail(at + k, `not a key here (these are: ${keys.join(", ")})`);
}

/** The file's text, as Python's text mode reads it (each "\r\n" and "\r" a "\n"); refused saying why it can't be. */
export function readText(r: Reader, disk: NonNullable<Disk>, rel: string, key: string): string {
  const path = inside(r, disk, rel, key);
  let text: string;
  try {
    text = disk.files.readText(path);
  } catch (e) {
    const strerror = (e as { strerror?: unknown }).strerror;
    if (strerror === undefined) throw e;
    return r.fail(key, `${rel}: ${String(strerror || (e as Error).message)}`);
  }
  return text.replace(/\r\n?/g, "\n");
}

/** `rel` as a path in the app's folder; a path that leaves it is refused. */
export function inside(r: Reader, disk: NonNullable<Disk>, rel: string, key: string): string {
  if (isAbs(rel)) r.fail(key, `${strRepr(rel)}: a path in the app's folder, not an absolute one`);
  const path = disk.files.realpath(join(disk.folder, rel)),
    root = disk.files.realpath(disk.folder);
  if (commonpath([path, root]) !== root) r.fail(key, `${strRepr(rel)} is outside the app's folder`);
  return path;
}

export const hasBackend = (b: Backend): boolean => !!(b.python || b.command.length);
