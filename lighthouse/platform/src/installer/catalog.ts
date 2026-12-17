// The Apps page's side of the installer (application_layer/server/app_catalog.py, its rules; installing.ts does the
// work on disk): what the page lists -- every app installed, what each gives agents and costs them, what it may do,
// where it came from, its windows open and its data; the folders that couldn't load; the apps to install (Lighthouse's
// index), each being installed by the home's first run said so, or why it failed (first_run.ts) -- and the installs,
// updates and uninstalls, after each of which the apps are found again (finding.ts's `refind`).
//
// An app installed is on in every group (there is no turning one off in a group): its panel opens anywhere, and an
// agent gets its tools when its terminal next starts.
//
//   catalog()             {installed, broken, available, found}: the folders read again first (`found`: the names
//                         added, gone and changed since -- an app put in <home>/apps by hand, or edited)
//   stage(source)         a folder or git URL staged and checked -> what it is (as `catalog` lists an app), its staging
//                         `id`, and -- an app installed of that name -- what changes (`changes`)
//   install(id, update)   the staged app installed (or, `update`, in place of the one there) -> {name}
//   staged(id)            a staged app, as `stage` described it: what an agent's request to install it shows the user
//   retry(name)           an app of the index installed again as the first run installs it -> its state
//   uninstall(name, data) -> {name, how} ("home": its folder removed; "connected", step 28: an app that connected,
//                         forgotten -- refused while it runs; an installed app of its name is that one)
//   updates()             {name: newest commit} of the apps installed from git that have a newer one
//
// What the catalog shows that other parts keep -- an app's backend failed, how it opens and its settings (apps/), what
// adding it to a task does and its windows open (relationships/) -- is asked of them (`CatalogParts`).
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  added,
  capabilitiesAsked,
  ON_TASK,
  SYSTEM_SLOTS,
  told,
  toolMcp,
  toolName,
  type Manifest,
  type Schedule,
} from "@lighthouse/protocol";
import type { CatalogParts, FoundChanges, InstalledApps } from "../interfaces/installer.ts";
import { dumps } from "../shared/http_answers.ts";
import type { FirstRun } from "./first_run.ts";
import { InstallError, type Installing } from "./installing.ts";

/** Strings in Python's order: by code point. */
export function cpCompare(a: string, b: string): number {
  const x = [...a];
  const y = [...b];
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = (x[i].codePointAt(0) as number) - (y[i].codePointAt(0) as number);
    if (d) return d;
  }
  return x.length - y.length;
}

export const CHARS_PER_TOKEN = 3.6; // a tool's definition, as the model reads it: about this many characters a token
export const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** About how many tokens an agent given the app's tools carries for them: their definitions and its instructions. */
export function cost(m: Manifest): number {
  const tools = m.tools.map((t) => toolMcp(t, m.name, m.label));
  return Math.round((dumps(tools).length + [...told(m)].length) / CHARS_PER_TOKEN);
}

/** A schedule in words: "every 30 min", "at 00:15, Mon–Fri". */
export function saidSchedule(s: Schedule): string {
  let when: string;
  if (s.every) {
    const n = s.every;
    when =
      n % 3600 === 0
        ? `every ${Math.floor(n / 3600)} h`
        : n % 60 === 0
          ? `every ${Math.floor(n / 60)} min`
          : `every ${n} s`;
  } else when = "at " + s.at.join(", ");
  const days = [...s.days].sort((a, b) => a - b);
  const run = days.every((d, i) => d === days[0] + i);
  if (days.length && run && days.length > 2) when += `, ${DAYS[days[0]]}–${DAYS[days[days.length - 1]]}`;
  else if (days.length) when += ", " + days.map((d) => DAYS[d]).join(", ");
  return when;
}

/** What an update changes that the user should see: tools added and gone, what it may do that it couldn't. */
export function changes(old: Manifest, now: Manifest): Record<string, unknown> {
  const was = new Set(old.tools.map((t) => t.name));
  const is = new Set(now.tools.map((t) => t.name));
  const oldCan = capabilitiesAsked(old.capabilities);
  return {
    version: [old.version, now.version],
    tools_added: [...is]
      .filter((t) => !was.has(t))
      .sort(cpCompare)
      .map((t) => toolName(now.name, t)),
    tools_gone: [...was]
      .filter((t) => !is.has(t))
      .sort(cpCompare)
      .map((t) => toolName(now.name, t)),
    can_added: capabilitiesAsked(now.capabilities).filter((c) => !oldCan.includes(c)),
    own_process: now.backend.command.length > 0 && !(old.backend.command.length > 0),
  };
}

export class Catalog {
  private installing: Installing;
  private finding: InstalledApps & { refind(): FoundChanges };
  private firstRun: FirstRun | null;
  private parts: CatalogParts;

  constructor(o: {
    installing: Installing;
    finding: InstalledApps & { refind(): FoundChanges };
    firstRun: FirstRun | null;
    parts: CatalogParts;
  }) {
    this.installing = o.installing;
    this.finding = o.finding;
    this.firstRun = o.firstRun;
    this.parts = o.parts;
  }

  /** What the page shows of an app: its manifest's words, what agents get of it and what it may do. */
  described(m: Manifest, where: string, src: Record<string, unknown> | null = null): Record<string, unknown> {
    const s = src ?? {};
    const opens = this.parts.opens(m);
    return {
      name: m.name,
      label: m.label,
      version: m.version,
      description: m.description,
      mark: !!m.mark,
      origin: where,
      kind: s.kind || "",
      source: s.source || "",
      commit: s.commit || "",
      installed_at: s.at || null,
      access: m.access,
      with_agent: m.agent.offered,
      opens_with_agent: opens.agent,
      links_open: opens.links,
      ...(opens.background ? { background: opens.background } : {}),
      instances: m.instances,
      on_task: this.parts.onTask(m),
      on_task_own: m.on_task,
      on_task_can: ON_TASK.filter((v) => this.parts.onTaskAllowed(m, v)),
      tools: m.tools.map((t) => toolName(m.name, t.name)),
      tokens: cost(m),
      can: capabilitiesAsked(m.capabilities),
      adds: added(m),
      own_process: m.backend.command.length > 0,
      panel: !!m.panel,
      schedules: m.schedules.map(saidSchedule),
    };
  }

  /** The apps the reader opens and agents use: every app found but those in a system slot (a first party app's place
   * of the screen's own), which the page shows itself -- by name. */
  offered(): [string, Manifest][] {
    return [...this.finding.found().apps.entries()]
      .filter(([, m]) => !((SYSTEM_SLOTS as readonly string[]).includes(m.slot) && this.finding.firstParty(m)))
      .sort(([a], [b]) => cpCompare(a, b));
  }

  private dataOf(name: string): Record<string, unknown> {
    const p = this.installing.dataPath(name);
    let size = 0;
    const walk = (dir: string) => {
      let entries: fs.Dirent[];
      try {
        entries = fs.readdirSync(dir, { withFileTypes: true });
      } catch {
        return;
      }
      for (const e of entries) {
        const full = path.join(dir, e.name);
        if (e.isDirectory()) walk(full);
        else if (e.isSymbolicLink() && isDir(full))
          continue; // (os.walk: a folder's link, not followed nor counted)
        else
          try {
            size += fs.lstatSync(full).size;
          } catch {
            // (gone meanwhile)
          }
      }
    };
    walk(p);
    const mine = os.homedir();
    const shown = p === mine || p.startsWith(mine + path.sep) ? "~" + p.slice(mine.length) : p;
    return { path: shown, bytes: size, there: isDir(p) };
  }

  async catalog(): Promise<Record<string, unknown>> {
    const found = this.finding.refind(); // a few ms: what is there now, whoever put it there
    const windows = await this.parts.open();
    const apps = this.offered();
    // Chat occupies the agent slot, but its appearance is configurable in Settings.
    const chat = this.finding.found().apps.get("chat");
    if (chat && this.finding.firstParty(chat) && !apps.some(([name]) => name === "chat")) {
      apps.push(["chat", chat]);
      apps.sort(([a], [b]) => cpCompare(a, b));
    }
    const broken = [...this.finding.found().broken.entries()].sort(([a], [b]) => cpCompare(a, b));
    const installed = [];
    for (const [name, m] of apps) {
      const where = this.finding.origin(m.folder as string);
      installed.push({
        ...this.described(m, where, where === "home" ? this.installing.source(m.folder as string) : null),
        open: windows[name] ?? {},
        data: this.dataOf(name),
        failed: this.parts.failed(name),
        settings: await this.parts.settingsOf(m),
      });
    }
    const connected = this.parts.connected?.() ?? [];
    for (const { manifest: m, running } of connected) {
      // (step 28) an app that connected: listed as installed apps are, `origin` "connected"; its uninstall forgets it
      installed.push({
        ...this.described(m, "connected"),
        running,
        open: windows[m.name] ?? {},
        data: this.dataOf(m.name),
        failed: null,
        settings: await this.parts.settingsOf(m),
      });
    }
    const names = new Set([...apps.map(([n]) => n), ...connected.map((c) => c.manifest.name)]);
    const states = this.firstRun ? this.firstRun.states() : {};
    const available = [];
    for (const e of this.installing.index()) {
      if (names.has(e.name)) continue;
      let st: { state?: string; error?: string } = states[e.name] ?? {};
      if (!["waiting", "installing", "failed"].includes(st.state ?? "")) st = {}; // (installed, then uninstalled)
      available.push({
        name: e.name,
        label: e.label,
        description: e.description,
        origin: "index",
        kind: "git",
        source: e.source,
        needs: e.needs,
        default: e.default,
        state: st.state || "",
        error: st.error || "",
        data: this.dataOf(e.name),
      });
    }
    return {
      installed,
      available,
      found,
      broken: broken.map(([f, e]) => ({
        folder: f,
        name: path.basename(f),
        error: e.split(f + path.sep).join(""),
        origin: this.finding.origin(f),
      })),
    };
  }

  async stage(source: string): Promise<Record<string, unknown>> {
    const st = await this.installing.stage(source);
    const out: Record<string, unknown> = { ...this.described(st.manifest, "staged", st.source), id: st.id };
    const there = this.finding.found().apps.get(st.manifest.name);
    if (there) {
      out.installed = this.described(there, this.finding.origin(there.folder as string));
      out.changes = changes(there, st.manifest);
    }
    return out;
  }

  async install(id: string, update = false): Promise<Record<string, unknown>> {
    const m = await this.installing.install(id, update);
    this.finding.refind();
    return { name: m.name };
  }

  /** A staged app, as `stage` described it (its id kept): what an agent's request to install it shows the user. */
  staged(id: string): Record<string, unknown> {
    const st = this.installing.staged(id);
    return { ...this.described(st.manifest, "staged", st.source), id: st.id };
  }

  discard(id: string): Record<string, unknown> {
    this.installing.discard(id);
    return {};
  }

  retry(name: string): { name: string; state: string } {
    if (!this.firstRun) throw new InstallError("this platform installs no app in the background");
    return this.firstRun.retry(name);
  }

  async uninstall(name: string, data = false): Promise<Record<string, unknown>> {
    const found = this.finding.found();
    const m = found.apps.get(name);
    const folder = m
      ? (m.folder as string)
      : ([...found.broken.keys()].find((f) => path.basename(f) === name && this.finding.origin(f) === "home") ?? null);
    if (folder === null && this.parts.forget && this.parts.connected?.().some((c) => c.manifest.name === name)) {
      try {
        return { name, how: await this.parts.forget(name, data) }; // (step 28: an app that connected, forgotten)
      } catch (err) {
        throw new InstallError((err as Error).message);
      }
    }
    if (folder === null) throw new InstallError(`${name} isn't installed`); // (one that couldn't load: <home>/apps)
    const how = this.installing.uninstall(name, folder, this.finding.origin(folder), data);
    this.finding.refind();
    return { name, how };
  }

  /** The apps installed from git with a newer commit than theirs: {name: that commit}, each source asked at once. */
  async updates(): Promise<Record<string, string>> {
    const asked: [string, string, string][] = [];
    for (const [name, m] of this.offered()) {
      const folder = m.folder as string;
      const src = this.finding.origin(folder) === "home" ? this.installing.source(folder) : {};
      if (src.kind === "git" && src.source) asked.push([name, String(src.source), String(src.commit || "")]);
    }
    const got: Record<string, string> = {};
    await Promise.all(
      asked.map(async ([name, url, commit]) => {
        const newest = await this.installing.latest(url);
        if (newest && newest !== commit) got[name] = newest;
      }),
    );
    return got;
  }
}

function isDir(p: string): boolean {
  try {
    return fs.statSync(p).isDirectory();
  } catch {
    return false;
  }
}
