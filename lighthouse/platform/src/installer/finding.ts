// Where apps are, read only (DESIGN.md, step 15, 15.2: the installer's finding; application_layer/installer/
// finding.py, its rules): each a folder holding an app.toml, in these, in order -- an app found in a later one wins its
// name:
//
//     LIGHTHOUSE_APPS_PATH     folders named in it (an app being written: the folder that holds its folder)
//     <home>/apps/          the home's own: what `lighthouse apps install`, the Apps page and a new home's first run put
//                           there (the installer's writing, step 15.9)
//     SHIPPED               Lighthouse's own, first party: last, so none is taken over by an app of the same name
//
// An app found is INSTALLED, and on in every group. An app whose manifest asks a newer protocol than this Lighthouse
// speaks is found broken, saying why; so is a second first party app asking a slot of the screen's own another has
// (one app a slot, the first found keeping it -- but the overlay, which shows one of its apps at a time). One not
// first party asking one is found, its panel a task's (installing refuses it). First party: read from a folder of its
// own directly in SHIPPED -- or in one LIGHTHOUSE_FIRST_PARTY_APPS names (tests).
//
// Found once, then again (`refind`) as the Python server's app host's `find` found them: after an install, an update,
// an uninstall, a first run's app, and at each read of the catalog -- what changed since said (the names added, gone,
// changed: an app whose manifest is no longer the same, or whose installed code -- installing.ts's `installedCode`, each
// app's in `codes` -- is another), and, where anything did (an app, or a folder that can't load),
// the version one more and those that follow the apps told (apps/: a backend stopped; connections/http/: a port
// listened on).
import fs from "node:fs";
import path from "node:path";
import { isDeepStrictEqual } from "node:util";
import { MANIFEST_FILE as FILE, tooNew, toolName, type Manifest } from "@lighthouse/protocol";
import { firstParty, loadManifest } from "@lighthouse/protocol/node";
import type { Found, FoundChanges, InstalledApps } from "../interfaces/installer.ts";
import { installedCode } from "./installing.ts";

export const PATH_ENV = "LIGHTHOUSE_APPS_PATH";

function real(p: string): string {
  try {
    return fs.realpathSync(p);
  } catch {
    return path.resolve(p);
  }
}

function isDir(p: string): boolean {
  try {
    return fs.statSync(p).isDirectory();
  } catch {
    return false;
  }
}

/** (1.14) The apps found whose tools are named as written (`exact_tool_names`) and may not be, each with why: one not
 * first party (installing refuses it too), and one a name of whose is one of the platform's own tools (`core`:
 * lighthouse_exec, the agent calls), another app's tool's as agents see it, or starts with another app's name and _ (which
 * agents' calls of that app's tools would reach). [name, why]. */
export function exactNamesRefused(
  apps: ReadonlyMap<string, Manifest>,
  firstParty: (m: Manifest) => boolean,
  core: readonly string[],
): [string, string][] {
  const out: [string, string][] = [];
  const named = new Map<string, string>(); // a tool's name as agents see it -> its app's label
  for (const m of apps.values())
    if (!m.exact_tool_names) for (const t of m.tools) named.set(toolName(m.name, t.name), m.label);
  const exact = [...apps.values()].filter((m) => m.exact_tool_names);
  for (const m of exact) {
    if (!firstParty(m)) {
      out.push([
        m.name,
        `${m.label} names its tools as written (exact_tool_names), which only an app that comes with Lighthouse may`,
      ]);
      continue;
    }
    const clash = m.tools
      .map((t) => {
        if (core.includes(t.name)) return `${t.name} is one of the platform's own tools`;
        if (named.has(t.name)) return `${t.name} is ${named.get(t.name)}'s tool`;
        const other = exact.find((x) => x !== m && x.tools.some((y) => y.name === t.name));
        if (other !== undefined) return `${t.name} is ${other.label}'s tool too`;
        const prefix = [...apps.keys()].find((a) => a !== m.name && t.name.startsWith(`${a}_`));
        if (prefix !== undefined) return `${t.name} starts with the app ${prefix}'s name, whose tools agents call so`;
        return null;
      })
      .find((why) => why !== null);
    if (clash) out.push([m.name, `${m.label} names its tools as written, and ${clash}`]);
  }
  return out;
}

export class Finding implements InstalledApps {
  readonly home: string;
  readonly shipped: string;
  private env: NodeJS.ProcessEnv;
  private last: Found | null = null;
  private changes = 0;
  private foundOnce = false;
  private followers = new Set<(changed: FoundChanges) => void>();

  /** (1.14) the platform's own tools' names (lighthouse_exec, the agent calls): no app's tool named as written has one */
  private coreTools: () => readonly string[];

  constructor(
    home: string,
    shipped: string,
    env: NodeJS.ProcessEnv = process.env,
    coreTools: () => readonly string[] = () => [],
  ) {
    this.home = home;
    this.shipped = shipped;
    this.env = env;
    this.coreTools = coreTools;
  }

  appsDir(): string {
    return path.join(this.home, "apps");
  }

  /** The folders apps are found in, in order. */
  searchPath(): string[] {
    const given = (this.env[PATH_ENV] || "").split(path.delimiter).filter(Boolean);
    return [...given, this.appsDir(), this.shipped];
  }

  /** Where an app's folder is: "home", "lighthouse" or "path". */
  origin(folder: string): string {
    const parent = path.dirname(real(folder));
    if (parent === real(this.appsDir())) return "home";
    return parent === real(this.shipped) ? "lighthouse" : "path";
  }

  /** Whether app `m` is first party (module doc): the interface's rule (lighthouse_interface's capabilities.first_party),
   * given SHIPPED. */
  firstParty(m: Manifest): boolean {
    return firstParty(m, [this.shipped]);
  }

  /** The apps as found now: found once, and again after `forget()`. The first find is a change too, from none (the
   * Python host's `find` as it started: its version one once it found any app, or a broken one). */
  found(): Found {
    if (!this.last) {
      this.last = this.find();
      if (!this.foundOnce && (this.last.apps.size || this.last.broken.size)) this.changes += 1;
      this.foundOnce = true;
    }
    return this.last;
  }

  /** What was found forgotten: found again on the next look (an app installed or gone). */
  forget(): void {
    this.last = null;
  }

  /** The apps found again now (module doc) -> the names added, gone and changed since they were last found. */
  refind(): FoundChanges {
    const was = this.found();
    const now = this.find();
    const same = (n: string) =>
      was.apps.has(n) && isDeepStrictEqual(was.apps.get(n), now.apps.get(n)) && was.codes?.get(n) === now.codes?.get(n);
    const gone = [...was.apps.keys()].filter((n) => !now.apps.has(n)).sort();
    const changed = [...was.apps.keys()].filter((n) => now.apps.has(n) && !same(n)).sort();
    const added = [...now.apps.keys()].filter((n) => !was.apps.has(n)).sort();
    const brokenAlike = was.broken.size === now.broken.size && [...now.broken.keys()].every((f) => was.broken.has(f));
    this.last = now;
    const out = { added, gone, changed };
    if (added.length || gone.length || changed.length || !brokenAlike) {
      this.changes += 1;
      for (const fn of [...this.followers]) {
        try {
          fn(out);
        } catch {
          // (a follower's own failure is its own: the apps are found)
        }
      }
    }
    return out;
  }

  /** `fn` told each time the apps found change -> what stops it. */
  follow(fn: (changed: FoundChanges) => void): () => void {
    this.followers.add(fn);
    return () => this.followers.delete(fn);
  }

  /** What the home lists of an app found changed with no change of the apps themselves (the reader's choice of one,
   * read with the list: its background work): those that read the list by its version read it again. */
  listedChanged(): void {
    this.changes += 1;
  }

  /** One more each time the apps found change. */
  version(): number {
    return this.changes;
  }

  /** Every app in the search path (module doc). */
  find(): Found {
    const apps = new Map<string, Manifest>();
    const broken = new Map<string, string>();
    for (const root of this.searchPath()) {
      if (!isDir(root)) continue;
      for (const entry of fs.readdirSync(root).sort()) {
        const folder = path.join(root, entry);
        try {
          if (!fs.statSync(path.join(folder, FILE)).isFile()) continue;
        } catch {
          continue;
        }
        let m: Manifest;
        try {
          m = loadManifest(folder);
        } catch (err) {
          broken.set(folder, (err as Error).message);
          continue;
        }
        const newer = tooNew(m);
        if (newer) {
          broken.set(folder, newer);
          continue;
        }
        apps.set(m.name, m);
      }
    }
    const held = new Map<string, string>(); // a slot of the screen's own -> the first party app that has it
    for (const [name, m] of [...apps]) {
      if (m.slot === "panel" || m.slot === "overlay" || !this.firstParty(m)) continue;
      const had = held.get(m.slot);
      if (had !== undefined && had !== name) {
        broken.set(
          m.folder as string,
          `${m.label} asks for the screen's ${m.slot} slot, which ${had} has: one app a slot`,
        );
        apps.delete(name);
        continue;
      }
      held.set(m.slot, name);
    }
    for (const [name, why] of exactNamesRefused(apps, (m) => this.firstParty(m), this.coreTools())) {
      broken.set((apps.get(name) as Manifest).folder as string, why);
      apps.delete(name);
    }
    const codes = new Map<string, string>();
    for (const [name, m] of apps) {
      const code = installedCode(m.folder as string);
      if (code !== null) codes.set(name, code);
    }
    return { apps, broken, codes };
  }

  /** The names of the apps Lighthouse ships, sorted. */
  shippedNames(): string[] {
    const names: string[] = [];
    if (!isDir(this.shipped)) return names;
    for (const entry of fs.readdirSync(this.shipped).sort()) {
      const folder = path.join(this.shipped, entry);
      if (!fs.existsSync(path.join(folder, FILE))) continue;
      try {
        names.push(loadManifest(folder).name);
      } catch {
        continue;
      }
    }
    return names.sort();
  }
}
