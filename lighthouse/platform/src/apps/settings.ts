// What the reader chose for each app on the Apps page, each choice a key of the app's
// (application_layer/server/app_settings.py, its rules):
//
//   "agent"     for an app that can have an agent of its own (its manifest's [agent] offered), whether opening it
//               starts it with one (a new actor attached to it) or on its own
//   "on_task"   what "+" on an actor or a task does with it (relationships/' app policy): its manifest's `on_task`, unless
//               chosen
//   "settings"  the app's own settings, as its manifest declares them ([[settings]]: protocol 1.2): {name: value},
//               each set by the reader on the Apps page, the app reading them (settings.get) and told of a change (its
//               settings_changed handler)
//   "links"     (step 29.4) where a link to something in it opens, clicked in the page: "window", a new window of the
//               desktop app's; "tab", a screen tab -- its task's, else one of its own; "here", above what the tab
//               shown shows. Unless chosen: "window" for an app every agent of the group uses (access "group": no
//               agent is ever attached to one), else "here"
//   "background"  for an app that has work of its own to do ([[schedules]]), whether that work goes on while none of its
//               instances is open: true, kept running; else (the default) it runs only while one is open.
//               "background_stopped": the reader stopped it (the Dock's menu) -- nothing run until the app is next
//               opened, or it is started again
//
// (A line's "every_agent", step 23's setting of a Local executor for every agent, is no choice since step 25 -- every
// agent is started with its own -- and is read by no one.)
//
//   opensWithAgent(m)   True when it opens with an agent of its own -- the reader's choice, else yes (an app that offers
//                       one is mostly used with it); False for an app that offers none
//   linksOpen(m)        where a link to something in it opens: the reader's choice, else its default (`links` above)
//   opens(m)            {agent: opensWithAgent(m), links: linksOpen(m)}
//   chooseLinks(m, v)   that choice kept (its default kept as none, so a later version's is followed) -> linksOpen(m)
//   chosen(key)         {app: its value} of every app that has a choice `key`
//   keep(name, k, v)    app `name`'s choice `k` kept as `v` (null: none kept, the app's own followed)
//   valuesOf(m, config) {name: value} of manifest `m`'s settings: each the reader's, else -- never set, and its
//                       `from_config` naming a key of the home's config.toml that has a value it takes -- that value
//                       (kept from then on as the reader's: config.toml no longer read for it), else its default.
//                       `config`: AgentAPI's, the home's config.toml as the agent layer reads it
//   setValues(m, values, config)   those of `values` kept, each checked against its declared type (an Error: a name it
//                       does not declare, a value it does not take) -> valuesOf(m, config) now
//
// Kept in <home>/app_settings.json, {name: {"agent": bool, "on_task": str, "settings": {...}, "links": str}}: a file
// of the platform's own, not events or config.toml -- the choice is an app's, in no one gatherer, the agent layer never reads
// it, and every page reads the same. This module alone reads and writes it. An app uninstalled keeps its line, for
// when it is installed again.
import fs from "node:fs";
import path from "node:path";
import { NO_TASK, ON_TASK, settingOf, settingValue, type Manifest } from "@lighthouse/protocol";
import { parse as parseToml } from "smol-toml";
import { fileJson } from "../shared/home_folder.ts";

export const SETTINGS = "settings";

/** (step 29.4) Where a link to something in an app opens, clicked in the page: a new window, a screen tab, here. */
export const LINKS_OPEN = ["window", "tab", "here"] as const;
export type LinksOpen = (typeof LINKS_OPEN)[number];
export const LINKS_KEY = "links";
const isLinksOpen = (v: unknown): v is LinksOpen => LINKS_OPEN.includes(v as LinksOpen);
/** Where an app's links open unless the reader chose: a new window for an app every agent of the group uses (no agent
 * is ever attached to one), else here. */
export const linksDefault = (m: Manifest): LinksOpen => (m.access === "group" ? "window" : "here");

/** (An app that has [[schedules]]) its work while none of its instances is open: not kept ("off": run only while one
 * is open), kept and running, or kept and stopped by the reader until the app is next opened. */
export const BACKGROUND_KEY = "background";
export const STOPPED_KEY = "background_stopped";
export type Background = "off" | "running" | "stopped";

/** The home's config.toml as the agent layer has it (AgentAPI's `config`): {text}. */
export type Config = () => Promise<Record<string, unknown>>;

export class Settings {
  readonly file: string;

  constructor(file: string) {
    this.file = file;
  }

  read(): Record<string, Record<string, unknown>> {
    let got: unknown;
    try {
      got = JSON.parse(fs.readFileSync(this.file, "utf8"));
    } catch {
      return {};
    }
    if (!got || typeof got !== "object" || Array.isArray(got)) return {};
    return Object.fromEntries(
      Object.entries(got as Record<string, unknown>).filter(([, v]) => v && typeof v === "object" && !Array.isArray(v)),
    ) as Record<string, Record<string, unknown>>;
  }

  /** Whether app manifest `m`, opened from a menu, starts with an agent of its own. */
  opensWithAgent(m: Manifest): boolean {
    if (!m.agent.offered) return false;
    const agent = (this.read()[m.name] ?? {}).agent;
    return typeof agent === "boolean" ? agent : true;
  }

  /** App `name` opened with an agent of its own (`agent`), or on its own, from now on -> {agent}. */
  choose(name: string, agent: boolean): { agent: boolean } {
    this.keep(name, "agent", !!agent);
    return { agent: !!agent };
  }

  /** Where a link to something in app manifest `m` opens, clicked in the page (step 29.4: module doc's `links`). */
  linksOpen(m: Manifest): LinksOpen {
    const v = (this.read()[m.name] ?? {})[LINKS_KEY];
    return isLinksOpen(v) ? v : linksDefault(m);
  }

  /** How app manifest `m` opens, as the reader chose: with an agent of its own, and where a link to something in it
   * opens. */
  opens(m: Manifest): { agent: boolean; links: LinksOpen } {
    return { agent: this.opensWithAgent(m), links: this.linksOpen(m) };
  }

  /** That choice for `m` kept as `value` -> where its links open now. */
  chooseLinks(m: Manifest, value: unknown): LinksOpen {
    if (!isLinksOpen(value)) throw new Error(`links: one of ${LINKS_OPEN.join(", ")}`);
    this.keep(m.name, LINKS_KEY, value === linksDefault(m) ? null : value);
    return this.linksOpen(m);
  }

  /** What app manifest `m`'s background work is (module doc's `background`); null: it has none to keep. */
  background(m: Manifest): Background | null {
    if (!m.schedules.length) return null;
    const mine = this.read()[m.name] ?? {};
    if (mine[BACKGROUND_KEY] !== true) return "off";
    return mine[STOPPED_KEY] === true ? "stopped" : "running";
  }

  /** Whether `m`'s work goes on with none of its instances open, kept as `keep` (started again, if it was stopped)
   * -> what it is now. */
  chooseBackground(m: Manifest, keep: unknown): Background {
    if (typeof keep !== "boolean") throw new Error("background: true or false");
    if (!m.schedules.length) throw new Error(`${m.label} has no work of its own to keep running`);
    this.keep(m.name, BACKGROUND_KEY, keep ? true : null);
    this.keep(m.name, STOPPED_KEY, null);
    return this.background(m)!;
  }

  /** `m`'s background work stopped until the app is next opened (`stopped`), or started again -> what it is now. */
  stopBackground(m: Manifest, stopped: boolean): Background | null {
    const now = this.background(m);
    if (now === null || now === "off" || (now === "stopped") === stopped) return now;
    this.keep(m.name, STOPPED_KEY, stopped ? true : null);
    return this.background(m);
  }

  chosen(key: string): Record<string, unknown> {
    const out: Record<string, unknown> = {};
    for (const [name, v] of Object.entries(this.read())) if (key in v) out[name] = v[key];
    return out;
  }

  keep(name: string, key: string, value: unknown): void {
    const got = this.read();
    const mine = (got[name] ??= {});
    if (value === null || value === undefined) delete mine[key];
    else mine[key] = value;
    if (!Object.keys(mine).length) delete got[name];
    fs.mkdirSync(path.dirname(this.file), { recursive: true });
    const tmp = `${this.file}.tmp`;
    fs.writeFileSync(tmp, fileJson(got, true));
    fs.renameSync(tmp, this.file);
  }

  async valuesOf(m: Manifest, config: Config): Promise<Record<string, unknown>> {
    const keptRaw = (this.read()[m.name] ?? {})[SETTINGS];
    const kept =
      keptRaw && typeof keptRaw === "object" && !Array.isArray(keptRaw) ? (keptRaw as Record<string, unknown>) : {};
    const out: Record<string, unknown> = {};
    const carried: Record<string, unknown> = {};
    for (const x of m.settings) {
      if (x.name in kept) {
        try {
          out[x.name] = settingValue(x, kept[x.name]);
          continue;
        } catch {
          // (a value its newer version no longer takes: its default)
        }
      } else if (x.from_config) {
        try {
          const got = await fromConfig(x.from_config, config);
          if (got !== null && got !== undefined) {
            out[x.name] = carried[x.name] = settingValue(x, got);
            continue;
          }
        } catch {
          // (one it does not take: its default)
        }
      }
      out[x.name] = x.default;
    }
    if (Object.keys(carried).length) this.keep(m.name, SETTINGS, { ...kept, ...carried });
    return out;
  }

  async setValues(m: Manifest, values: unknown, config: Config): Promise<Record<string, unknown>> {
    if (!values || typeof values !== "object" || Array.isArray(values)) throw new Error("settings: {name: value}");
    const checked: Record<string, unknown> = {};
    for (const [name, value] of Object.entries(values as Record<string, unknown>)) {
      const x = settingOf(m, name);
      if (!x) throw new Error(`${name}: not a setting of ${m.label}`);
      checked[name] = settingValue(x, value);
    }
    await this.valuesOf(m, config); // (config.toml's taken first, where it is the first time)
    const keptRaw = (this.read()[m.name] ?? {})[SETTINGS];
    const kept =
      keptRaw && typeof keptRaw === "object" && !Array.isArray(keptRaw) ? (keptRaw as Record<string, unknown>) : {};
    this.keep(m.name, SETTINGS, { ...kept, ...checked });
    return this.valuesOf(m, config);
  }
}

/** The home's config.toml's value at `key` ("<section>.<key>"), as `config` has its text; null: none there. */
async function fromConfig(key: string, config: Config): Promise<unknown> {
  const at = key.indexOf(".");
  const section = at < 0 ? key : key.slice(0, at);
  const name = at < 0 ? "" : key.slice(at + 1);
  let got: unknown;
  try {
    got = (parseToml(String((await config()).text || "")) as Record<string, unknown>)[section];
  } catch {
    return null;
  }
  return got && typeof got === "object" && !Array.isArray(got)
    ? ((got as Record<string, unknown>)[name] ?? null)
    : null;
}

// What adding an app to an actor or a task does (application_layer/server/app_policy.py, the reader's choice of it):
// "join", "folder" or "no" -- as the app's manifest says (`on_task`), unless the user chose otherwise for it on the
// Apps page, app by app. A choice an app can't take (a group app's "join", a value not one of ON_TASK) is not used: the
// manifest's then. Kept as the app's "on_task" beside its other choices.
/** Manifest `m`'s [[settings]] as the Apps page shows them: each as declared, with its value now (`values`: its
 * valuesOf, every one the reader set; else its default). */
export function shownSettings(m: Manifest, values: Record<string, unknown>): Record<string, unknown>[] {
  return m.settings.map((x) => ({
    name: x.name,
    label: x.label,
    type: x.type,
    default: x.default,
    description: x.description,
    choices: [...x.choices],
    value: x.name in values ? values[x.name] : x.default,
  }));
}

export const ON_TASK_KEY = "on_task";

const allowedFor = (access: unknown, value: unknown): boolean =>
  (ON_TASK as readonly unknown[]).includes(value) && !(value === "join" && NO_TASK.includes(String(access)));

/** Whether app `m` may be given `value`: one of ON_TASK, and not "join" for an app in no task (a group app, or one for
 * every agent). */
export const allowed = (m: Manifest, value: unknown): boolean => allowedFor(m.access, value);

/** The user's choices, {app: value}. */
export function chosenOnTask(settings: Settings): Record<string, string> {
  return Object.fromEntries(
    Object.entries(settings.chosen(ON_TASK_KEY)).filter(([, v]) => typeof v === "string"),
  ) as Record<string, string>;
}

/** What adding app `m` to an actor or a task does: the user's choice, if it may take it, else its manifest's. */
export function onTaskOf(settings: Settings, m: Manifest, choices: Record<string, string> | null = null): string {
  const got = (choices ?? chosenOnTask(settings))[m.name];
  return allowedFor(m.access, got) ? got : m.on_task;
}

/** Apps as the host lists them (each its manifest's dict): `on_task` what adding each does now. */
export function listedWithOnTask(settings: Settings, apps: Record<string, unknown>[]): Record<string, unknown>[] {
  const choices = chosenOnTask(settings);
  return apps.map((a) =>
    allowedFor(a.access, choices[a.name as string]) ? { ...a, on_task: choices[a.name as string] } : a,
  );
}

/** The user's choice for app `m` kept -> what adding it does now. Its manifest's own value: no choice kept, so a later
 * version of the app is followed. */
export function chooseOnTask(settings: Settings, m: Manifest, value: string): string {
  if (!allowed(m, value))
    throw new Error(
      `${JSON.stringify(value)}: one of ${ON_TASK.filter((v) => allowed(m, v)).join(", ")} for ${m.label}`,
    );
  settings.keep(m.name, ON_TASK_KEY, value === m.on_task ? null : value);
  return onTaskOf(settings, m);
}
