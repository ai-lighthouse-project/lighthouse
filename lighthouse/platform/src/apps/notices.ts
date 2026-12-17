// NOTIFICATIONS an app sends the user (lighthouse_interface's NOTICE_TYPES; application_layer/server/app_notices.py, its
// rules): what one may say (`made`), and which are open from an instance's records (`stillOpen`) -- as an agent's
// `asked` is open until its `ask_settled` -- kept between reads of the home from what was written since (`Kept`), with
// where each instance sits: the platform's own record of it.
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import {
  NOTICE_KEY_CHARS,
  NOTICE_TEXT_CHARS,
  NOTICE_TITLE_CHARS,
  NOTICE_TYPES,
  NOTICE_WHERE_BYTES,
  SHOWS,
} from "@lighthouse/protocol";
import { AppError } from "../interfaces/dispatch.ts";
import { dumps } from "../shared/http_answers.ts";

/** `v` as JSON; TypeError: not JSON (a function, a cycle). */
function jsonText(v: unknown): string {
  JSON.stringify(v);
  return dumps(v);
}

/** What Python's str.isspace() takes for whitespace. */
const SPACE = new Set([
  ..."\t\n\v\f\r \u0085\u00a0\u1680\u2028\u2029\u202f\u205f\u3000",
  ...[0x1c, 0x1d, 0x1e, 0x1f, ...Array.from({ length: 11 }, (_, n) => 0x2000 + n)].map((c) => String.fromCharCode(c)),
]);
/** Python's str.split() then " ".join: runs of whitespace (str.isspace's) one space, none at either end. */
const words = (s: string): string => {
  const out: string[] = [];
  let word = "";
  for (const c of s) {
    if (SPACE.has(c)) {
      if (word) out.push(word);
      word = "";
    } else word += c;
  }
  if (word) out.push(word);
  return out.join(" ");
};
/** Characters, counted as Python counts them (code points). */
const chars = (s: string): string[] => Array.from(s);

function line(text: unknown, most: number, what: string, need = false): string {
  if (text === null || text === undefined) text = "";
  if (typeof text !== "string") throw new AppError(`notify: ${what} is text`);
  const said = words(text);
  if (need && !said) throw new AppError(`notify: a ${what}, please`);
  const cs = chars(said);
  return cs.length <= most
    ? said
    : cs
        .slice(0, most - 1)
        .join("")
        .trimEnd() + "…";
}

/** An `app_notified` record's payload, after the host's checks: {id, key, title, text, show, where}. Its title and
 * text one line each (cut to fit), `show` some of SHOWS -- where it pops up; none: only listed, as every one is --
 * `where` JSON of at most NOTICE_WHERE_BYTES. */
export function made(
  title: unknown,
  text: unknown = "",
  key: unknown = null,
  show: unknown = ["ag"],
  where: unknown = null,
): Record<string, unknown> {
  const shows = typeof show === "string" ? [show] : Array.isArray(show) ? [...show] : show ? [] : [];
  if (show && typeof show === "object" && !Array.isArray(show)) shows.push(...Object.keys(show));
  if (!shows.every((x) => typeof x === "string" && (SHOWS as readonly string[]).includes(x)))
    throw new AppError(`notify: show is some of ${SHOWS.join(", ")}`);
  if (
    key !== null &&
    key !== undefined &&
    (typeof key !== "string" || !key.trim() || chars(key).length > NOTICE_KEY_CHARS)
  )
    throw new AppError(`notify: a key is text of at most ${NOTICE_KEY_CHARS} characters`);
  let size: number;
  try {
    size = jsonText(where === undefined ? null : where).length;
  } catch {
    throw new AppError("notify: where is JSON");
  }
  if (size > NOTICE_WHERE_BYTES) throw new AppError(`notify: where is at most ${NOTICE_WHERE_BYTES} bytes of JSON`);
  return {
    id: randomBytes(6).toString("hex"),
    key: typeof key === "string" && key ? key.trim() : null,
    title: line(title, NOTICE_TITLE_CHARS, "title", true),
    text: line(text, NOTICE_TEXT_CHARS, "text"),
    show: SHOWS.filter((x) => shows.includes(x)),
    where: where === undefined ? null : where,
  };
}

/** An `app_notice_settled` record's payload: {id} or {key} -- an id is 12 hex characters; else a key -- and `how`. */
export function settled(which: unknown, how: string): Record<string, unknown> {
  if (typeof which !== "string" || !which.trim()) throw new AppError("which notification: its id, or its key?");
  const w = which.trim();
  const isId = w.length === 12 && /^[0-9a-f]{12}$/.test(w);
  return { [isId ? "id" : "key"]: w, how };
}

export type Notice = Record<string, unknown>;

/** {instance: its open notifications, oldest first} from its records [(kind, instance, payload)], in order (module
 * doc): each `app_notified` not settled since -- by its id, or its key -- nor taken the place of by a newer one of its
 * key, its instance not closed since. `before`: what was open before these records, from which they go on. */
export function stillOpen(
  records: Iterable<[string, string, unknown]>,
  before: Record<string, Notice[]> = {},
): Record<string, Notice[]> {
  const out: Record<string, Notice[]> = {};
  for (const [i, ns] of Object.entries(before)) out[i] = [...ns];
  for (const [kind, inst, p] of records) {
    if (!inst || !p || typeof p !== "object" || Array.isArray(p)) continue;
    const d = p as Record<string, unknown>;
    if (kind === "app_closed") delete out[inst];
    else if (kind === "app_notified" && d.id && d.title) {
      const have = (out[inst] ?? []).filter((n) => !(d.key && n.key === d.key));
      have.push(
        Object.fromEntries(["id", "key", "title", "text", "show", "where", "at"].map((k) => [k, d[k] ?? null])),
      );
      out[inst] = have;
    } else if (kind === "app_notice_settled") {
      const have = out[inst] ?? [];
      out[inst] = have.filter((n) => !((d.id && n.id === d.id) || (d.key && n.key === d.key)));
    }
  }
  return Object.fromEntries(Object.entries(out).filter(([, ns]) => ns.length));
}

/** When the newest of them came: what the reader's last look at the instance is compared with. */
export function newest(notices: readonly Notice[]): number | null {
  let most = 0;
  for (const n of notices) {
    const at = Number(n.at || 0);
    if (at > most) most = at;
  }
  return most || null;
}

/** The host's records `Kept` reads: an instance's notifications and its close, and where it is. */
export const OPENED = "app_opened";
export const REGROUPED = "app_regrouped";
export const CLOSED = "app_closed";
export const KEPT_TYPES = [...NOTICE_TYPES, CLOSED, OPENED, REGROUPED];

/** The groups of the agent layer's home `agentHome` (AgentAPI's `home_agents`) whose log it read: each not refused,
 * of a home whose log is there (its log.db). */
export function logsRead(agentHome: Record<string, unknown>, logDb: (home: string) => string): string[] {
  const home = agentHome.home;
  if (!(typeof home === "string" && fs.existsSync(logDb(home)))) return [];
  return ((agentHome.gatherers as Record<string, unknown>[] | undefined) ?? [])
    .filter((g) => !("error" in g))
    .map((g) => String(g.name));
}

/** An event of the host's records as AgentAPI's `app_events` gives it. */
export interface Recorded {
  row: number;
  type: string;
  at: unknown;
  payload: unknown;
  properties: Record<string, unknown> | null;
}

export type AppEvents = (group: string, types: string[], after: number) => Promise<Recorded[]>;

/** Each group's apps' open notifications, kept between reads of the home (app_notices.py's Kept): the host's records
 * read on from the newest row read -- of the home's one database (each group's own, before one) -- so a read costs
 * what was written since. Where each instance is comes from its records: the group it was opened in (`app_opened`),
 * the one it moved to since (`app_regrouped`); in a database of one group's own, that group. A database made again --
 * the newest record read no longer there as it was -- is read from its start; so is another home. */
export class Kept {
  home: [unknown, boolean] | null = null;
  readTo = new Map<string, [number, string, unknown]>();
  where = new Map<string, string>();
  app = new Map<string, string | null>();
  open = new Map<string, Notice[]>();
  private reading: Promise<void> = Promise.resolve();

  /** What was written since the last read, read: of the agent layer's home `agentHome`, by `events` (one read at a
   * time, in order). */
  read(events: AppEvents, agentHome: Record<string, unknown>, logDb: (home: string) => string): Promise<void> {
    const next = this.reading.then(() => this.readNow(events, agentHome, logDb));
    this.reading = next.catch(() => {});
    return next;
  }

  private async readNow(events: AppEvents, agentHome: Record<string, unknown>, logDb: (home: string) => string) {
    const merged = !!agentHome.merged;
    const logs = logsRead(agentHome, logDb);
    if (!this.home || this.home[0] !== agentHome.home || this.home[1] !== merged) this.reset([agentHome.home, merged]);
    const dbs: [string, string][] = merged ? (logs.length ? [["", logs[0]]] : []) : logs.map((g) => [g, g]);
    for (const [db, group] of dbs) await this.readOne(events, db, group, merged);
  }

  private reset(home: [unknown, boolean]): void {
    this.home = home;
    this.readTo = new Map();
    this.where = new Map();
    this.app = new Map();
    this.open = new Map();
  }

  private forget(db: string, group: string, merged: boolean): void {
    if (merged) return this.reset(this.home as [unknown, boolean]);
    this.readTo.delete(db);
    for (const [inst, g] of [...this.where]) {
      if (g !== group) continue;
      this.where.delete(inst);
      this.app.delete(inst);
      this.open.delete(inst);
    }
  }

  private async readOne(events: AppEvents, db: string, group: string, merged: boolean): Promise<void> {
    const to = this.readTo.get(db);
    let got = await events(group, KEPT_TYPES, to ? to[0] - 1 : 0);
    if (to) {
      if (!got.length || got[0].row !== to[0] || got[0].type !== to[1] || got[0].at !== to[2]) {
        this.forget(db, group, merged);
        return this.readOne(events, db, group, merged);
      }
      got = got.slice(1);
    }
    const records: [string, string, unknown][] = [];
    for (const e of got) {
      const inst = (e.properties ?? {}).instance as string | undefined;
      if (!inst) continue;
      const payload =
        e.payload && typeof e.payload === "object" && !Array.isArray(e.payload)
          ? (e.payload as Record<string, unknown>)
          : {};
      if (!merged) this.where.set(inst, group);
      else if (e.type === OPENED) {
        const i = payload.instance as Record<string, unknown> | undefined;
        if (i && typeof i === "object" && i.gatherer) this.where.set(inst, String(i.gatherer));
      } else if (e.type === REGROUPED && this.where.has(inst) && payload.group)
        this.where.set(inst, String(payload.group));
      if ((NOTICE_TYPES as readonly string[]).includes(e.type) || e.type === CLOSED) {
        this.app.set(inst, ((e.properties ?? {}).app as string | undefined) ?? null);
        records.push([e.type, inst, payload]);
      }
    }
    if (records.length) {
      const changed = new Set(records.map(([, inst]) => inst));
      const before: Record<string, Notice[]> = {};
      for (const i of changed) if (this.open.has(i)) before[i] = this.open.get(i)!;
      const gotOpen = stillOpen(records, before);
      for (const i of changed) this.open.delete(i);
      for (const [i, ns] of Object.entries(gotOpen)) this.open.set(i, ns);
    }
    if (got.length) {
      const last = got[got.length - 1];
      this.readTo.set(db, [last.row, last.type, last.at]);
    }
  }

  /** The group's apps' open notifications: {instance: {app, notices, last}}. */
  of(group: string): Record<string, { app: string | null; notices: Notice[]; last: number | null }> {
    const out: Record<string, { app: string | null; notices: Notice[]; last: number | null }> = {};
    for (const [inst, ns] of this.open)
      if (this.where.get(inst) === group)
        out[inst] = { app: this.app.get(inst) ?? null, notices: [...ns], last: newest(ns) };
    return out;
  }
}
