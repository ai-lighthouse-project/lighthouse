// A file served from disk, checked where the disk is (32.4b, DESIGN.md "Step 32"): the real path -- its links followed
// as far as they go, `..` resolved -- of a file named by its absolute path, if it is a regular file under one of the
// folders it may be served from. The manifest's part of the rule (which folders: apps/backends/served_files.ts's
// `servedFolders`) is decided by the platform that hosts the app; this part runs on the machine whose disk the file
// is on -- the home's platform for a backend of its own, a full client's window for one there
// (connections/http/files_there.ts). "refused" (403): under none of them; "not_found" (404): nothing there, or not a
// file.
import fs from "node:fs";
import path from "node:path";
import { AppError } from "../interfaces/dispatch.ts";

/** os.path.realpath: its links followed as far as they go, a missing tail kept as it is. */
export const realOf = (p: string): string => {
  let at = path.resolve(p);
  const rest: string[] = [];
  for (;;) {
    try {
      return path.join(fs.realpathSync(at), ...rest.reverse());
    } catch {
      const up = path.dirname(at);
      if (up === at) return path.resolve(p);
      rest.push(path.basename(at));
      at = up;
    }
  }
};

/** Whether real path `p` is `folder` or under it (`folder`'s own links followed). */
export function under(p: string, folder: string): boolean {
  const top = realOf(folder);
  return p === top || p.startsWith(top.endsWith(path.sep) ? top : top + path.sep);
}

/** The real path of the file at absolute path `p`, if it is a regular file under one of `allowed` (module doc);
 * `refused`: what the 403 says of where it may be. */
export function fileUnder(p: string, allowed: readonly string[], refused: string): string {
  if (!path.isAbsolute(p) || p.includes("\0")) throw new AppError(`${p}: not an absolute path`, 403);
  const real = realOf(p);
  if (!allowed.some((f) => path.isAbsolute(f) && under(real, f))) throw new AppError(`${p}: ${refused}`, 403);
  let isFile: boolean;
  try {
    isFile = fs.statSync(real).isFile();
  } catch {
    isFile = false;
  }
  if (!isFile) throw new AppError(`${p}: no such file`, 404);
  return real;
}
