// THE SHARED FILES' READS OF AN INSTANCE ON ANOTHER MACHINE (32.4c, DESIGN.md "Step 32"): an app asking `docs`
// (Files, LaTeX) runs on a full client, its instance's folder a path there, and its reads of that folder are made there
// -- by that client's window (connections/http/files_there.ts's DOCS_ROUTE), with files/' own code, which main.ts hands
// it (only main imports parts): never on the server's disk.
//
//   docsHere(jobs)        what a window answers an op with on its machine's disk: the ops of DOCS_OPS alone, their
//                         arguments checked by type; the root an op names held under `top` -- the instance's folder
//                         there -- and every path under that root, by the same check the home's reads make
//                         (reads.ts's `resolve`: real paths, links and `..` followed), reads and a create alike;
//                         listing's entries (its writers added on the server: listing.ts's `withWriters`), about,
//                         create, Go to file's list (git, a job of that client's own supervisor: `jobs`)
//   thereOf(instance)     an instance on another machine: {machine, top}; null: the home's
import type { Bound } from "../interfaces/dispatch.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { DOCS_OPS, type DocsHere, type DocsOp } from "../interfaces/http.ts";
import { LOCAL } from "../interfaces/machines.ts";
import type { Jobs } from "../interfaces/services.ts";
import { about } from "./file_kinds.ts";
import { entriesOf } from "./listing.ts";
import { FileRefused } from "./paths.ts";
import { create, fileList, MAX_BYTES, resolve } from "./reads.ts";

/** Each op's arguments, by type: a string's name, or a boolean's or a number's that may be left out. */
const ARGS: Record<DocsOp, Record<string, "string" | "boolean?" | "number?">> = {
  listing: { dir: "string", root: "string", since: "number?" },
  about: { path: "string", root: "string" },
  create: { path: "string", root: "string", folder: "boolean?" },
  files: { dir: "string", root: "string" },
};

/** `args` as op `op` takes them, or why not (400). */
function checked(op: DocsOp, args: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [name, kind] of Object.entries(ARGS[op])) {
    const v = args[name];
    if (
      kind === "string"
        ? typeof v === "string" && v !== ""
        : v === undefined || v === null || typeof v === kind.slice(0, -1)
    )
      out[name] = v ?? null;
    else throw new AppError(`docs.${op}: ${name} is ${kind === "string" ? "a path" : `a ${kind.slice(0, -1)}`}`, 400);
  }
  return out;
}

/** What a window answers an op with (module doc). */
export function docsHere(jobs: Jobs): DocsHere {
  return async (op, args, top) => {
    if (!(DOCS_OPS as readonly string[]).includes(op))
      throw new AppError(`no such op: ${String(op).slice(0, 40)}`, 400);
    const a = checked(op, args);
    const root = a.root as string;
    resolve(root, top); // (its root under the instance's folder here: FileRefused where not)
    if (op === "listing") return entriesOf(a.dir as string, root);
    if (op === "about") return about(a.path as string, root, MAX_BYTES);
    if (op === "create") return create(a.path as string, root, !!a.folder);
    return fileList(a.dir as string, root, jobs);
  };
}

/** An instance whose backend runs on another machine: that machine and its folder there (`top`) -- AppError where it
 * has none; null: the home's. */
export function thereOf(instance: Bound | null): { machine: string; top: string } | null {
  if (!instance?.machine || instance.machine === LOCAL) return null;
  if (!instance.folder)
    throw new FileRefused(`${instance.app}'s instance on ${instance.machine} has no folder there to read`);
  return { machine: instance.machine, top: instance.folder };
}
