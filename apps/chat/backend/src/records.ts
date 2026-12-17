// The History view's records (application_layer/server/extracts.py's, moved here: DESIGN.md "Apps: plan" G.2): what a
// group's model made of the history picked -- a summary, memories, an AGENTS.md, a skill -- each a file of its own,
// <folder>/<id>.json, in Chat's data folder (backend.ts). The view makes and finishes a record itself (its model run,
// its memories checked, and saved where a harness reads it, through the system tier: history.complete, job, stop,
// save) and keeps it here, through its host's `records` (features/history/host.ts): list, get, delete, save (`put`).
//
//   list(gatherer)    the group's records, newest first; one left running by a platform that is gone, or running
//                     longer than its model may take, shown failed: no one will finish it
//   get(id)           one, as kept; null: none (deleted, never made, not an id of ours)
//   put(rec)          one written whole, as the view made or finished it -- checked; one running marked this
//                     platform's (`server`: its process), so that `list` shows it failed once that platform is gone
//                     (its model's job went with it) -> it, as kept
//   delete(id)        one removed (its job the view's to stop: history.stop) -> {id}
//
// What it keeps of a record is what it was given, `server` aside: the view's to say.
import fs from "node:fs";
import path from "node:path";
import { Invalid, platformPid } from "@lighthouse/app";

/** What a group's model was asked for (the view's features/history/kinds.ts), and "claude": an AGENTS.md made as a
 * CLAUDE.md, before AGENTS.md was. */
export const KINDS = ["summary", "memory", "agents", "skill", "claude"] as const;
export const STATUSES = ["running", "done", "failed"] as const;
/** Seconds the model has to answer (its job's limit, the agent layer's): a record running longer, and a little more
 * (LATE), is shown failed. */
export const TIMEOUT = 900;
export const LATE = 120;
/** What a record left running by a platform that is gone says, shown failed. */
export const GONE = "the platform stopped before the model answered";
const ID = /^[0-9a-f]{12}$/;

/** A record, as the view writes it (its Extract): {id, gatherer, kind, status, created, finished, rows, channels, ask,
 * messages, turns, dirs, tokens, prompt_tokens, model, output, error, memories?, saved?} -- and `server`, the process of
 * the platform whose job makes one running. */
export type Rec = Record<string, unknown> & { id: string; gatherer: string; kind: string; status: string };

export interface RecordsOptions {
  /** The process of the platform this backend runs under -- whose jobs the records it is given running are -- as the
   * platform says it (@lighthouse/app's `platformPid`: its hello, the one of each reattach, else its environment): under a
   * supervisor, the backend's parent is the supervisor, not the platform. */
  owner?: number;
  /** Whether a process runs (`alive`, below). */
  alive?: (pid: unknown) => boolean;
  /** Seconds since the epoch, now. */
  now?: () => number;
}

/** Whether process `pid` runs now: signal 0 asks, sending nothing (one of another user's runs too). On Windows, where
 * no signal asks, it is taken to run. */
export function alive(pid: unknown): boolean {
  const n = typeof pid === "number" || typeof pid === "string" ? Math.trunc(Number(pid)) : NaN;
  if (!Number.isFinite(n) || n <= 0) return false;
  if (process.platform === "win32") return true;
  try {
    process.kill(n, 0);
    return true;
  } catch (e) {
    return (e as NodeJS.ErrnoException).code === "EPERM";
  }
}

export class Records {
  readonly folder: string;
  readonly #owner: () => number;
  readonly #alive: (pid: unknown) => boolean;
  readonly #now: () => number;

  constructor(folder: string, o: RecordsOptions = {}) {
    this.folder = folder;
    const given = o.owner;
    this.#owner = given !== undefined ? () => given : platformPid; // (asked each time: a platform started again)
    this.#alive = o.alive || alive;
    this.#now = o.now || (() => Date.now() / 1000);
  }

  /** The platform's process now: the one its running records name. */
  get owner(): number {
    return this.#owner();
  }

  /** Record `id`'s file; Invalid: not an id of ours (nothing outside the folder is ever named). */
  #path(id: unknown): string {
    if (typeof id !== "string" || !ID.test(id)) throw new Invalid("no such extract");
    return path.join(this.folder, `${id}.json`);
  }

  #read(file: string): Rec | null {
    try {
      const rec = JSON.parse(fs.readFileSync(file, "utf8")) as unknown;
      return rec && typeof rec === "object" && !Array.isArray(rec) ? (rec as Rec) : null;
    } catch {
      return null;
    }
  }

  #write(rec: Rec): void {
    fs.mkdirSync(this.folder, { recursive: true });
    const file = this.#path(rec.id);
    const part = `${file}.${process.pid}.tmp`;
    fs.writeFileSync(part, JSON.stringify(rec));
    fs.renameSync(part, file);
  }

  list(gatherer: string): Rec[] {
    let names: string[];
    try {
      names = fs.readdirSync(this.folder);
    } catch {
      return [];
    }
    const now = this.#now();
    const out: Rec[] = [];
    for (const name of names) {
      if (!name.endsWith(".json")) continue;
      const rec = this.#read(path.join(this.folder, name));
      if (!rec || rec.gatherer !== gatherer) continue;
      const gone = rec.server !== this.owner && !this.#alive(rec.server);
      if (rec.status === "running" && (gone || now - (Number(rec.created) || 0) > TIMEOUT + LATE))
        Object.assign(rec, { status: "failed", error: GONE });
      out.push(rec);
    }
    return out.sort((a, b) => (Number(b.created) || 0) - (Number(a.created) || 0));
  }

  get(id: unknown): Rec | null {
    try {
      return this.#read(this.#path(id));
    } catch {
      return null;
    }
  }

  put(given: unknown): Rec {
    if (!given || typeof given !== "object" || Array.isArray(given)) throw new Invalid("a record is an object");
    const rec = { ...(given as Rec) };
    this.#path(rec.id); // an id of ours, or refused
    if (typeof rec.gatherer !== "string" || !rec.gatherer) throw new Invalid("a record names its gatherer");
    if (!(KINDS as readonly unknown[]).includes(rec.kind))
      throw new Invalid(`a record's kind is one of ${KINDS.slice(0, -1).join(", ")}`);
    if (!(STATUSES as readonly unknown[]).includes(rec.status))
      throw new Invalid(`a record's status is one of ${STATUSES.join(", ")}`);
    if (rec.status === "running") rec.server = this.owner;
    this.#write(rec);
    return rec;
  }

  delete(id: unknown): { id: string } {
    fs.rmSync(this.#path(id), { force: true });
    return { id: id as string };
  }
}
