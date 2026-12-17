// A file an app's backend answered its panel's request with (lighthouse_app's Response.file_at), checked before the
// platform serves it from disk, ranges and all (lighthouse_interface's capabilities.py's `served_file`;
// application_layer/server/apps/capabilities.py's and apps/process.py's `served`): the real path (its links followed)
// of the file a request's answer names ({path, root?}), if the app may serve it -- a regular file under one of the
// folders it is given: its data folder, the instance's folder, its own folder -- or, `root` named and the app asking
// `docs`, under `root`, as the shared files reach a file. "refused" (403): none of those, or not an absolute path;
// "not_found" (404): nothing there, or not a file. Its media type the app's, else guessed from its name.
import path from "node:path";
import { CAPABILITIES_DATA, strRepr, type Manifest } from "@lighthouse/protocol";
import { AppError } from "../../interfaces/dispatch.ts";
import { mediaTypeOf } from "../../shared/media_types.ts";
import { fileUnder } from "../../shared/served_file.ts";
import type { Instance } from "../../interfaces/apps.ts";
import type { FileThere } from "../../interfaces/http.ts";
import { appFolderOn, type MachinesOffered } from "../../interfaces/machines.ts";
import { dataFolderOn } from "./on_machine.ts";

/** The folders app `m` may serve the file `named` from, of `folders` (its data folder, the instance's, its own) --
 * or, `root` named and the app asking `docs`, `root` alone -- and the path it names: the manifest's part of the rule
 * (module doc), decided where the app is hosted; the disk's part, `fileUnder`, where the file is (32.4b). AppError 403:
 * no absolute path, or a root it may not name. */
export function servedFolders(
  m: Manifest,
  named: unknown,
  folders: readonly (string | null | undefined)[],
): { path: string; allowed: string[]; refused: string } {
  if (!named || typeof named !== "object" || Array.isArray(named))
    throw new AppError(`${m.name}: its answer named no file`, 502);
  const d = named as Record<string, unknown>;
  const p = d.path,
    root = d.root;
  if (typeof p !== "string" || !path.isAbsolute(p) || p.includes("\0"))
    throw new AppError(
      `${m.label}: a file is served by its absolute path, not ${strRepr(String(p ?? "None").slice(0, 200))}`,
      403,
    );
  let allowed = folders.filter((f): f is string => !!f);
  if (root) {
    if (typeof root !== "string" || !path.isAbsolute(root))
      throw new AppError(
        `${m.label}: a file's root is an absolute path, not ${strRepr(String(root).slice(0, 200))}`,
        403,
      );
    if (!m.capabilities.docs)
      throw new AppError(
        `${p}: served under a root of the shared files, and ${m.label} does not ask for ${CAPABILITIES_DATA.capabilities.docs.says} (capabilities.docs)`,
        403,
      );
    allowed = [root];
  }
  const refused = `not a file ${m.label} may serve (its data folder, the instance's folder, its own folder${root ? ", or under the root it names" : ""})`;
  return { path: p, allowed, refused };
}

/** The real path of the file `named` app `m` answered with, if it may serve it from `folders` (module doc), on this
 * machine's disk. */
export function servedFile(m: Manifest, named: unknown, folders: readonly (string | null | undefined)[]): string {
  const f = servedFolders(m, named, folders);
  return fileUnder(f.path, f.allowed, f.refused);
}

/** A served file's media type and name (process.py's `served`): the app's own, else guessed from its name. */
export function servedAs(real: string, named: Record<string, unknown>): { mediaType: string; name: string } {
  const name = String(named.name || "") || path.basename(real);
  return { name, mediaType: String(named.type || "") || mediaTypeOf(name) || "application/octet-stream" };
}

/** (32.4b, DESIGN.md "Step 32") A file a backend on another machine answered with, for `instance` there: the
 * manifest's rule decided here (`servedFolders`), over the app's folders there -- its data folder, the instance's, its
 * own, as the installer placed it --; its disk's part left to that machine (shared/served_file.ts's `fileUnder`, by its
 * window: connections/http/files_there.ts) -- nothing of this machine's disk read. */
export function servedThere(
  m: Manifest,
  instance: Instance,
  named: unknown,
  machines: MachinesOffered | null | undefined,
): { path: string; mediaType: string; name: string; there: FileThere } {
  const machine = instance.machine as string;
  const there = machines?.list().find((x) => x.name === machine)?.there;
  if (!there) throw new AppError(`${m.label}: machine ${machine} has said no folder yet`, 503, "gone");
  const f = servedFolders(m, named, [dataFolderOn(there, m.name), instance.folder, appFolderOn(there, m.name)]);
  const as = servedAs(f.path, named as Record<string, unknown>);
  return { path: f.path, ...as, there: { machine, path: f.path, folders: f.allowed, refused: f.refused } };
}
