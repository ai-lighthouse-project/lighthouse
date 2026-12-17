// The disk as the files edited live see it, on Node's own: an error of the disk's said plainly (its code, the file
// named), a path's real place as far as there is one, a file's last change in seconds, the user and their home.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

/** Plain words for the disk's errors Node names by code; any other, Node's own message. */
const WORDS: Record<string, string> = {
  ENOENT: "no such file or folder",
  EACCES: "permission denied",
  EPERM: "not permitted",
  EEXIST: "already exists",
  ENOTDIR: "not a folder",
  EISDIR: "is a folder",
  ENOTEMPTY: "folder not empty",
  ELOOP: "too many links",
  ENAMETOOLONG: "name too long",
  ENOSPC: "no space left on the disk",
  EROFS: "read-only disk",
};

/** An error of the disk's: Node's code (ENOENT, EACCES, ...) and plain words naming the file. */
/** A file refused, in its own words (not a directory, not under its root, ...): the caller's, 400. */
export class FileRefused extends Error {
  name = "FileRefused";
}

export class FileError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.code = code;
    this.name = "FileError";
  }
}

/** A Node error of a call on `file` as a FileError; any other error as it is. */
export function fileError(err: unknown, file?: string): Error {
  const e = err as NodeJS.ErrnoException;
  if (!e || typeof e.code !== "string") return err as Error;
  const words = WORDS[e.code] ?? e.message;
  const at = file ?? e.path;
  return new FileError(e.code, at !== undefined ? `${at}: ${words}` : words);
}

/** `f()`, a disk's error of it a FileError naming `file`. */
export function onDisk<T>(f: () => T, file?: string): T {
  try {
    return f();
  } catch (err) {
    throw fileError(err, file);
  }
}

/** An error's code (ENOENT, ...), "" for none. */
export const code = (err: unknown): string => String((err as NodeJS.ErrnoException)?.code ?? "");

/** The path with every link followed as far as there is one; a part that is not there kept as given. */
export function realpath(file: string): string {
  try {
    return fs.realpathSync(file);
  } catch {
    const parent = path.dirname(file);
    return parent === file ? file : path.join(realpath(parent), path.basename(file));
  }
}

/** Whether anything is at `p`, a broken link too. */
export function lexists(p: string): boolean {
  try {
    fs.lstatSync(p);
    return true;
  } catch {
    return false;
  }
}

/** When a file last changed: seconds since the epoch, to the nanosecond. */
export function mtimeOf(st: fs.BigIntStats): number {
  return Number(st.mtimeNs) / 1e9;
}

/** The user's login name. */
export function userName(): string {
  try {
    return os.userInfo().username;
  } catch {
    return process.env.USER ?? "";
  }
}

/** The user's home folder. */
export function homeFolder(): string {
  return os.homedir();
}
