// An app instance's JSON and where it is (apps/instances.ts's): its dict as listed and read back -- its machine
// (step 23) only where it is not the home's, its agent (step 25) only where it is one agent's own -- and its folder as
// kept, and what instance of an app with one per folder, checkout or repository a folder is.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { Instance } from "../interfaces/relationships.ts";
import { has, type Store } from "../shared/store.ts";

/** The home's own machine (interfaces/machines.ts's LOCAL): an instance's where it says none. */
export const LOCAL = "local";

/** An instance as listed (Instance.to_dict). */
export function instanceDict(i: Instance): Record<string, unknown> {
  const on = i.machine && i.machine !== LOCAL ? { machine: i.machine } : {}; // (step 23: the home's, said by none)
  return {
    id: i.id,
    app: i.app,
    gatherer: i.gatherer,
    folder: i.folder,
    title: i.title,
    data: i.data,
    name: i.name,
    ...on,
    ...(i.agent ? { agent: i.agent } : {}), // (step 25: one agent's own)
  };
}

/** An instance read back from its JSON (Instance.from_dict); TypeError: no id, app or gatherer. */
export function instanceOf(d: Record<string, unknown>): Instance {
  for (const k of ["id", "app", "gatherer"]) if (!(k in d)) throw new TypeError(`an instance's ${k}`);
  return {
    id: String(d.id),
    app: String(d.app),
    gatherer: String(d.gatherer),
    folder: (d.folder as string | null | undefined) ?? null,
    title: (d.title as string) || "",
    data: d.data && typeof d.data === "object" ? { ...(d.data as Record<string, unknown>) } : {},
    name: (d.name as string) || "",
    ...(typeof d.machine === "string" && d.machine && d.machine !== LOCAL ? { machine: d.machine } : {}),
    ...(typeof d.agent === "string" && d.agent ? { agent: d.agent } : {}),
  };
}

/** Instance `i` as an `app_machine` record `p` leaves it (step 23; 1.23: Files's move): run on `p.machine` from now on
 * (`local`: the home's, said by none), and -- a move that names them -- at folder `p.folder` there, its title and data
 * as its backend there opened it. */
export function movedTo(i: Instance, p: Record<string, unknown>): Instance {
  const d: Record<string, unknown> = { ...instanceDict(i) };
  delete d.machine;
  if (typeof p.machine === "string" && p.machine && p.machine !== LOCAL) d.machine = p.machine;
  if (typeof p.folder === "string" && p.folder) d.folder = p.folder;
  if (typeof p.title === "string") d.title = p.title;
  if (p.data && typeof p.data === "object" && !Array.isArray(p.data))
    d.data = { ...(p.data as Record<string, unknown>) };
  return instanceOf(d);
}

/** An instance's folder as given -- a path shown with ~, or relative -- made absolute, its links followed; none
 * given, null. */
export function folderOf(folder: string | null | undefined): string | null {
  if (!folder) return null;
  const expanded = folder === "~" || folder.startsWith("~/") ? path.join(os.homedir(), folder.slice(1)) : folder;
  return realpath(path.resolve(expanded));
}

/** os.path.realpath: the path with every link followed (one not there: as far as there is). */
function realpath(p: string): string {
  try {
    return fs.realpathSync(p);
  } catch {
    const parent = path.dirname(p);
    return parent === p ? p : path.join(realpath(parent), path.basename(p));
  }
}

/** git's answer for a folder as `git rev-parse` gives it, read from the checkout's own files (a part starts no
 * process: DESIGN.md, step 15, section 2, rule 3): its top (`--show-toplevel`), or its repository's
 * (`--git-common-dir`:
 * a worktree's, its main checkout's) -- "" for a folder in no checkout. */
export function gitDir(folder: string, ask: "toplevel" | "common"): string {
  let at = folder;
  for (;;) {
    const dot = path.join(at, ".git");
    const stat = fs.statSync(dot, { throwIfNoEntry: false }) ?? null;
    if (stat) {
      if (ask === "toplevel") return at;
      if (stat.isDirectory()) return dot;
      const said = /^gitdir:\s*(.*)$/m.exec(fs.readFileSync(dot, "utf8"));
      if (!said) return "";
      const gitdir = path.resolve(at, said[1].trim());
      try {
        return path.resolve(gitdir, fs.readFileSync(path.join(gitdir, "commondir"), "utf8").trim());
      } catch {
        return gitdir;
      }
    }
    const up = path.dirname(at);
    if (up === at) return "";
    at = up;
  }
}

/** What an instance of an app with `instances` ("one", "per-folder", "per-checkout", "per-repository") at `folder` is
 * one of: none, the folder, its checkout's top, or its repository's (a worktree's: as its other worktrees'). */
export function instanceKey(instances: string, folder: string | null): string | null {
  if (instances === "one" || !folder) return null;
  const real = realpath(folder);
  let kind = instances;
  if (kind === "per-repository") {
    const got = gitDir(real, "common");
    if (got) return realpath(path.basename(got) === ".git" ? path.dirname(got) : got);
    kind = "per-checkout";
  }
  if (kind === "per-checkout") {
    const got = gitDir(real, "toplevel");
    if (got) return realpath(got);
  }
  return real;
}

/** Every instance of the home's own kept (instances.ts's `home_instances`), as listed, in the order they were opened. */
export function homeStored(store: Store): Record<string, unknown>[] {
  return store.reading((db) => {
    if (!db || !has(db, "home_instances")) return [];
    const out: Record<string, unknown>[] = [];
    for (const r of db.prepare("SELECT instance FROM home_instances ORDER BY at, id").all() as {
      instance: string;
    }[]) {
      try {
        const got = JSON.parse(r.instance);
        if (got && typeof got === "object" && !Array.isArray(got)) out.push(got);
      } catch {
        continue;
      }
    }
    return out;
  });
}
