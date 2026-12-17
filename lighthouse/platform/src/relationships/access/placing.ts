// What adding an app to an actor or a task does (application_layer/server/app_policy.py; the manifest's ON_TASK):
// "join", "folder" or "no" -- as the app's manifest says (`on_task`), unless the user chose otherwise for it on the
// Apps page, app by app. A choice an app can't take (a group app's "join", a value not one of ON_TASK) is not used: the
// manifest's then.
//
//     of(m)                       what adding app `m` (its manifest) to an actor or a task does
//     chosen()                    {app: what the user chose}
//     ofItem(host, gatherer, item)   for an item "app:<id>" of a gatherer, its app's (null: not an app's, or not known)
//
// Kept as the app's "on_task" beside its other choices on the Apps page, in <home>/app_settings.json (apps/' file:
// read here, written by apps/, which keeps the user's choices -- `choose` is apps/', step 15.5).
import fs from "node:fs";
import { NO_TASK } from "@lighthouse/protocol";
import type { AppSeen, Host } from "../apps_seen.ts";
import { appOf } from "../tasks.ts";

export const KEY = "on_task"; // its key among an app's choices
export const ON_TASK = ["join", "folder", "no"];

function allowed(access: string | null | undefined, value: unknown): boolean {
  return typeof value === "string" && ON_TASK.includes(value) && !(value === "join" && NO_TASK.includes(access ?? ""));
}

export class AppPolicy {
  private settingsFile: string;
  constructor(settingsFile: string) {
    this.settingsFile = settingsFile;
  }

  /** The user's choices, {app: value} (none: no file, or one that doesn't parse). */
  chosen(): Record<string, string> {
    let got: unknown;
    try {
      got = JSON.parse(fs.readFileSync(this.settingsFile, "utf8"));
    } catch {
      return {};
    }
    const out: Record<string, string> = {};
    if (!got || typeof got !== "object" || Array.isArray(got)) return out;
    for (const [name, v] of Object.entries(got as Record<string, unknown>))
      if (v && typeof v === "object" && !Array.isArray(v) && KEY in v) {
        const value = (v as Record<string, unknown>)[KEY];
        if (typeof value === "string") out[name] = value;
      }
    return out;
  }

  /** Whether app `m` may be given `value`: one of ON_TASK, and not "join" for an app in no task (a group app). */
  allowed(m: Pick<AppSeen, "access">, value: unknown): boolean {
    return allowed(m.access, value);
  }

  /** What adding app `m` to an actor or a task does: the user's choice, if it may take it, else its manifest's. */
  of(m: AppSeen, choices?: Record<string, string>): string {
    const got = (choices ?? this.chosen())[m.name];
    return allowed(m.access, got) ? got : m.on_task;
  }

  /** For an item "app:<id>" of `gatherer`, what adding its app to an actor or a task does; null: not an app's
   * instance, or one (or an app) the host doesn't know. */
  ofItem(host: Host | null, gatherer: string, item: string): string | null {
    const iid = appOf(item);
    if (iid === null || host === null) return null;
    const inst = host.held(iid);
    const hosted = inst && inst.gatherer === gatherer ? host.app(inst.app) : null;
    return hosted ? this.of(hosted) : null;
  }
}
