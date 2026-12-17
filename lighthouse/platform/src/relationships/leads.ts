// LEADS (DESIGN.md, "Step 26: subagents are actors", sections 1, 3, 9): where an actor's subagents go, and how long
// that lasts -- the platform's side of AgentAPI's `actors_new` with `subagent` (callbacks.ts's `place` and `placed`,
// commands/actors.ts's `placeSubagent` and `fileSubagent`).
//
// WHERE. A coordinator agent's subagent goes where any actor it starts goes (actors.ts's `ownPlace`): over a folder,
// its folder; over a group or above groups, the folder it is filed in (none: the list's top) -- above groups, in the
// group it names, else the one that folder's setting gives (refused, saying to name one, where neither does). Any other actor P that starts one LEADS a folder (`make`): the one made for it before, if it is still there,
// else a new one, made where P is filed -- in P's folder if it is in one, else at the list's top -- named for P (its name; else
// "Subagents of <its id's start>"). P is made that folder's coordinator agent: its node kept first (CoordinatorOver,
// so no scope is worked out for it over its group meanwhile) and its record (below: so a row of its saying
// "coordinator" is always marked a lead's, relationships.ts's `marked`, never taken for its group's coordinator agent),
// then AgentAPI's `set_role`, then its scope set (coordinators.ts's `follow`). The answer's `lead` says so, which the agent layer tells P. P stays filed where it was:
// the home says `lead` of it (in_home.ts), and the page draws it at its folder's top as any coordinator agent (the
// user's, 2026-12-05: DESIGN.md, step 26, section 11) -- where it is filed again once it is ordinary.
//
// THE RECORDS, the platform's own, in lighthouse.db (so a restart keeps them):
//
//     lead_folders     folder (its number: the home's, never used again), lead (the agent), at
//     lead_subagents   agent, lead (who started it as its subagent), at -- what P closed closes
//
// HOW LONG (`settle`, one at a time, each lead folder looked at):
//
//   - P closed (or gone): each of its subagents in its folder that is open and the reader has not touched
//     (marks/touched.ts) closed, as the list's x closes one (AgentAPI's `stop`) -- then the rule below;
//   - no actor in the folder open (at any depth), and neither the folder, a folder in it nor an actor in it touched:
//     the folder goes as deleting one does (what is in it moved up), and P is ordinary again -- `set_role(P, null)`
//     first (so `follow` never takes it for a coordinator agent over nothing, which it closes), its node and its
//     records dropped, the scopes followed, the list rung. Otherwise the folder stays, and P its coordinator agent
//     (the user's choice 2), closed or not;
//   - the folder gone already (the reader deleted it): P ordinary again.
//
// A folder a placement waits on (`hold`: between `place` and `placed`, PENDING_SECONDS at most) is left as it is: a new
// lead's folder is empty until its first subagent is filed. A look is asked (`soon`) by every change the agent layer
// rings (`follow`, as the home's streams hear them: a close among them, the platform's own or the agent layer's, an
// agent's `actors_close`) while any lead is kept -- once things have been quiet for SETTLE_WAIT seconds, SETTLE_MOST at
// most after the first asked -- and as the platform starts (`atStart`), so nothing is left from before a restart. Each
// look reads it all again: a repeat changes nothing.
import type { SqlDb } from "../shared/store.ts";
import { isoNow } from "../shared/clock.ts";
import { has, type Store } from "../shared/store.ts";
import { channelsOf } from "../interfaces/agents.ts";
import type { Agents, Row } from "./agent_calls.ts";
import type { Whole } from "./calls.ts";
import type { Coordinators } from "./coordinators.ts";
import { agentError } from "./errors.ts";
import { Lock } from "./lock.ts";
import { folderItem, type Touched } from "./marks/touched.ts";
import type { CoordinatorOver } from "./titles.ts";
import { FOLDER_CHARS } from "./tree/folders.ts";
import { type Filing, filedIn, pathOf, within as under } from "./tree/filing.ts";
import { folderNode, numberOf, type Snapshot } from "./tree/nodes.ts";

export const OWNER = "relationships";
/** a coordinator agent's role (AgentAPI's COORDINATOR) */
export const COORDINATOR = "coordinator";
/** an agent closed, as the home says it */
export const CLOSED = "closed";
/** seconds of quiet after a change before the look it asks */
export const SETTLE_WAIT = 1.5;
/** the most seconds between the first change asking a look and the look */
export const SETTLE_MOST = 10;
/** the most seconds a placement holds a lead's folder, waiting on its `placed` (a start that failed: none comes) */
export const PENDING_SECONDS = 120;
/** at the platform's start: looks tried while the agent side comes up, and seconds between them */
export const START_TRIES = 60;
export const START_WAIT = 1.0;
/** the most seconds a change rung goes by whether any lead was kept as last read (another platform's on this home) */
export const ANY_SECONDS = 5;
/** the most seconds the lead records are taken as last read (what another platform on this home wrote since) */
export const RECORDS_SECONDS = 1;

const LEAD_FOLDERS = `CREATE TABLE IF NOT EXISTS lead_folders (
    folder INTEGER PRIMARY KEY,
    lead   TEXT NOT NULL,
    at     TEXT NOT NULL
)`;
const LEAD_SUBAGENTS = `CREATE TABLE IF NOT EXISTS lead_subagents (
    agent TEXT PRIMARY KEY,
    lead  TEXT NOT NULL,
    at    TEXT NOT NULL
)`;

/** The records (module doc): which folder each lead leads, and whose subagent each subagent is. */
export class LeadRecords {
  private store: Store;
  /** the folders as last read, and when (ms): read again RECORDS_SECONDS on, or once this platform wrote them */
  private cache: { at: number; folders: Map<number, string> } | null = null;

  constructor(store: Store) {
    this.store = store;
    store.declare({ name: "lead_folders", owner: OWNER, statements: [LEAD_FOLDERS] }); // (no group's: ids the home's)
    store.declare({
      name: "lead_subagents",
      owner: OWNER,
      statements: [LEAD_SUBAGENTS],
      onDiscard: (db, _group, actor) => void db.prepare("DELETE FROM lead_subagents WHERE agent = ?").run(actor),
    });
  }

  private read<T>(table: string, fn: (db: SqlDb) => T, none: T): T {
    return this.store.reading((db) => (db && has(db, table) ? fn(db) : none));
  }

  /** {folder: its lead}, the oldest first. */
  folders(): Map<number, string> {
    const now = Date.now();
    if (this.cache === null || now - this.cache.at > RECORDS_SECONDS * 1000)
      this.cache = { at: now, folders: this.readFolders() };
    return new Map(this.cache.folders);
  }

  private readFolders(): Map<number, string> {
    return this.read(
      "lead_folders",
      (db) =>
        new Map(
          (
            db.prepare("SELECT folder, lead FROM lead_folders ORDER BY at, folder").all() as {
              folder: number;
              lead: string;
            }[]
          ).map((r) => [Number(r.folder), String(r.lead)]),
        ),
      new Map(),
    );
  }

  /** Every agent that leads a folder now. */
  leads(): Set<string> {
    return new Set(this.folders().values());
  }

  /** The folder `lead` leads; null: none. */
  folderOf(lead: string): number | null {
    for (const [f, l] of this.folders()) if (l === lead) return f;
    return null;
  }

  /** `lead` the lead of `folder` from now on -- of it alone: any other it led forgotten. */
  put(folder: number, lead: string): void {
    this.cache = null;
    this.store.transaction(OWNER, ["lead_folders"], (db) => {
      db.prepare("DELETE FROM lead_folders WHERE lead = ? AND folder != ?").run(lead, folder);
      db.prepare("INSERT OR REPLACE INTO lead_folders (folder, lead, at) VALUES (?, ?, ?)").run(folder, lead, isoNow());
    });
  }

  /** The folder no lead's: its lead's subagents forgotten with it. */
  drop(folder: number): void {
    this.cache = null;
    this.store.transaction(OWNER, ["lead_folders", "lead_subagents"], (db) => {
      const row = db.prepare("SELECT lead FROM lead_folders WHERE folder = ?").get(folder) as
        { lead: string } | undefined;
      db.prepare("DELETE FROM lead_folders WHERE folder = ?").run(folder);
      if (row) db.prepare("DELETE FROM lead_subagents WHERE lead = ?").run(row.lead);
    });
  }

  /** The subagents `lead` started (those it started as such while it led a folder). */
  subagents(lead: string): Set<string> {
    return this.read(
      "lead_subagents",
      (db) =>
        new Set(
          (db.prepare("SELECT agent FROM lead_subagents WHERE lead = ?").all(lead) as { agent: string }[]).map(
            (r) => r.agent,
          ),
        ),
      new Set<string>(),
    );
  }

  /** `agent` a subagent of `lead`'s. */
  addSubagent(agent: string, lead: string): void {
    this.store.transaction(OWNER, ["lead_subagents"], (db) => {
      db.prepare("INSERT OR REPLACE INTO lead_subagents (agent, lead, at) VALUES (?, ?, ?)").run(agent, lead, isoNow());
    });
  }
}

/** Seconds the leads wait (a test's, shorter). */
export type LeadTiming = { settle: number; most: number; pending: number; startWait: number };

export type LeadDeps = {
  records: LeadRecords;
  agents: Agents;
  filing: Filing;
  over: CoordinatorOver;
  coordinators: Coordinators;
  touched: Touched;
  whole: Whole;
  ring: () => void;
  say?: (line: string) => void;
  timing?: Partial<LeadTiming>;
};

/** One change of the agent layer's, as its `rings` feed gives it (AgentAPI's Ring). */
type Ring = Record<string, unknown>;

/** Folder `node` and every folder in it, at any depth, of `s`: their nodes. */
export function within(s: Snapshot, node: string): Set<string> {
  return new Set([...s.nodes.values()].filter((n) => n.kind === "folder" && under(s, n.id, node)).map((n) => n.id));
}

/** A name for the folder of P's subagents (module doc): its name, else "Subagents of <its id's start>" -- one no
 * folder beside it has, whatever its case (" 2", " 3", ... after it). */
export function leadFolderName(s: Snapshot, parent: string | null, agent: string, name: unknown): string {
  const given = typeof name === "string" ? name.replace(/\//g, "-").replace(/\s+/g, " ").trim() : "";
  const base = (given || `Subagents of ${agent.slice(0, 8)}`).slice(0, FOLDER_CHARS - 4).trim();
  const taken = new Set(
    s
      .inside(parent)
      .filter((n) => n.kind === "folder")
      .map((n) => n.name.toLowerCase()),
  );
  let out = base;
  for (let n = 2; taken.has(out.toLowerCase()); n++) out = `${base} ${n}`;
  return out;
}

export class Leads {
  private d: LeadDeps;
  /** the seconds it waits (a test's own, shorter) */
  readonly timing: LeadTiming;
  private settling = new Lock();
  /** {folder: the deadlines of the placements holding it} */
  private holds = new Map<number, number[]>();
  private timer: ReturnType<typeof setTimeout> | null = null;
  private asked: number | null = null;
  private stopped = false;
  /** whether any lead is kept, as last read, and when (ms): what each change rung is weighed by, without a read each */
  private any = { kept: false, at: 0 };

  constructor(d: LeadDeps) {
    this.d = d;
    this.timing = {
      settle: SETTLE_WAIT,
      most: SETTLE_MOST,
      pending: PENDING_SECONDS,
      startWait: START_WAIT,
      ...d.timing,
    };
    d.coordinators.leads = () => d.records.leads(); // (a lead whose folder is gone: not closed by `follow`)
  }

  // ---- where

  /** The agent `lead` (of group `group`, filed in `tree` as `filedAs`, called `name`) made the lead of a folder, inside
   * a change of the folders (`whole`, the caller's) -> the folder's id and its path in its group. The folder made for
   * it before, if still there, else a new one where it is filed (module doc). Its node and its record kept, then its
   * role, then the scopes followed. Its role refused (the agent layer's error, thrown): nothing made, nothing kept. */
  async make(
    lead: string,
    group: string,
    filedAs: readonly string[],
    name: unknown,
  ): Promise<{ folder: number; path: string }> {
    const { filing, records, over, coordinators, agents } = this.d;
    void group; // (its folder is no group's: S2 of step 35's untie)
    const s = filing.read();
    let fid = records.folderOf(lead);
    const had = fid !== null && s.nodes.get(folderNode(fid))?.kind === "folder";
    let madeFolder = false;
    if (!had) {
      const at = filedAs.map((c) => filedIn(s, c)).find((f) => f !== null) ?? null;
      fid = filing.folders.make(leadFolderName(s, at, lead, name), at);
      madeFolder = true;
    }
    const folder = fid as number;
    const before = over.overs()[lead] ?? null;
    const was = records.folderOf(lead);
    // Claim the folder before setting the role, so it is never mistaken for a legacy group coordinator.
    if (!over.setOver(lead, folderNode(folder))) {
      if (madeFolder) filing.folders.delete(folderNode(folder));
      throw new Error("the subagent folder already has a coordinator agent");
    }
    records.put(folder, lead); // (before its role too: a row of its, "coordinator" then, is always marked a lead's)
    try {
      await agents.setRole(lead, COORDINATOR);
    } catch (err) {
      over.setOver(lead, before); // as it was: nothing made
      if (was === null) records.drop(folder);
      else if (was !== folder) records.put(was, lead);
      if (madeFolder) filing.folders.delete(folderNode(folder));
      throw err;
    }
    coordinators.forget(lead); // (its scope the agent layer's anew: none, till it is set)
    this.any = { kept: true, at: Date.now() };
    await coordinators.follow();
    return { folder, path: pathOf(filing.read(), folderNode(folder)) ?? "" };
  }

  /** Every agent that leads a folder now. */
  leads(): Set<string> {
    return this.d.records.leads();
  }

  /** Whether `agent` leads a folder now. */
  isLead(agent: string): boolean {
    return this.d.records.folderOf(agent) !== null;
  }

  /** The folder `agent` leads; null: none. */
  folderOf(agent: string): number | null {
    return this.d.records.folderOf(agent);
  }

  /** A placement into `folder` begun (`place`): the folder left as it is till it is filed (`unhold`), or
   * PENDING_SECONDS on. */
  hold(folder: number): void {
    const list = this.holds.get(folder) ?? [];
    list.push(Date.now() + this.timing.pending * 1000);
    this.holds.set(folder, list);
    const t = setTimeout(() => this.soon(), this.timing.pending * 1000 + 50);
    t.unref?.();
  }

  /** A placement into `folder` done (`placed`): one hold of it let go, and a look asked. */
  unhold(folder: number): void {
    const list = this.holds.get(folder);
    if (list?.length) list.shift();
    if (!list?.length) this.holds.delete(folder);
    this.soon();
  }

  private held(folder: number): boolean {
    const now = Date.now();
    const list = (this.holds.get(folder) ?? []).filter((t) => t > now);
    if (list.length) this.holds.set(folder, list);
    else this.holds.delete(folder);
    return list.length > 0;
  }

  /** `agent`, which `lead` started as its subagent, kept as one -- where `lead` leads a folder. */
  started(lead: string, agent: string): void {
    if (this.isLead(lead)) this.d.records.addSubagent(agent, lead);
  }

  // ---- how long

  /** The agent layer's changes as they come (AgentAPI's `rings`), each handed on as it is, a look asked (`soon`) by
   * each while any lead is kept -- but the call log's ("llm"). */
  async *follow(rings: AsyncIterable<Ring>): AsyncIterable<Ring> {
    for await (const ring of rings) {
      if (ring.what !== "llm" && this.anyKept()) this.soon();
      yield ring;
    }
  }

  /** Whether any lead is kept: read again ANY_SECONDS after the last read, or once this platform changed the
   * records. */
  private anyKept(): boolean {
    const now = Date.now();
    if (now - this.any.at > ANY_SECONDS * 1000) this.any = { kept: this.d.records.folders().size > 0, at: now };
    return this.any.kept;
  }

  /** A look asked (module doc): once things have been quiet SETTLE_WAIT seconds, SETTLE_MOST at most after the first
   * asked. */
  soon(): void {
    if (this.stopped) return;
    const now = Date.now();
    this.asked ??= now;
    if (this.timer) clearTimeout(this.timer);
    const wait = Math.max(0, Math.min(this.timing.settle * 1000, this.asked + this.timing.most * 1000 - now));
    this.timer = setTimeout(() => {
      this.timer = null;
      this.asked = null;
      this.settle().catch((err) => this.say(`platform: the leads' folders not looked at: ${(err as Error)?.message}`));
    }, wait);
    this.timer.unref?.();
  }

  /** No look asked from now on (the platform stopping). */
  stop(): void {
    this.stopped = true;
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
  }

  /** Every lead folder looked at as the platform starts, tried again while the agent side comes up; in the
   * background. */
  atStart(): void {
    void (async () => {
      let last: unknown = null;
      for (let i = 0; i < START_TRIES && !this.stopped; i++) {
        try {
          await this.settle();
          return;
        } catch (err) {
          last = err;
        }
        await new Promise((ok) => setTimeout(ok, this.timing.startWait * 1000).unref());
      }
      if (last) this.say(`platform: the leads' folders not looked at: ${(last as Error)?.message}`);
    })();
  }

  private say(line: string): void {
    (this.d.say ?? ((l: string) => process.stderr.write(`${l}\n`)))(line);
  }

  /** Each lead folder looked at (module doc), one look at a time. -> the folders that went. */
  settle(): Promise<number[]> {
    return this.settling.run(() => this.settleNow());
  }

  private async settleNow(): Promise<number[]> {
    const leads = this.d.records.folders();
    if (!leads.size) return [];
    const rows = await this.d.agents.sessions();
    const byChannel = new Map<string, Row>();
    for (const r of rows) for (const c of channelsOf(r)) byChannel.set(c, r);
    const gone: number[] = [];
    for (const [fid, lead] of leads) {
      if (this.held(fid)) continue;
      const s = this.d.filing.read();
      const node = folderNode(fid);
      if (s.nodes.get(node)?.kind !== "folder") {
        await this.release(fid, lead, false);
        gone.push(fid);
        continue;
      }
      const ids = within(s, node);
      const members = [...s.items.keys()].filter((c) => !c.startsWith("app:") && ids.has(filedIn(s, c) ?? ""));
      const leadRow = byChannel.get(lead);
      const g = String(leadRow?.gatherer ?? "");
      const status = new Map<string, string>();
      for (const c of members)
        status.set(c, await this.statusOf(c, String(byChannel.get(c)?.gatherer ?? g), byChannel));
      const leadStatus = await this.statusOf(lead, g, byChannel);
      const touched = this.d.touched.items();
      const isTouched = (c: string) => channelsOf(byChannel.get(c) ?? { session_id: c }).some((x) => touched.has(x));
      if (leadStatus === CLOSED) {
        const mine = this.d.records.subagents(lead);
        for (const c of members) {
          const ids = channelsOf(byChannel.get(c) ?? { session_id: c });
          if (!ids.some((x) => mine.has(x)) || status.get(c) === CLOSED || isTouched(c)) continue;
          try {
            await this.d.agents.stop(String(byChannel.get(c)?.session_id ?? c)); // as the list's x closes one
            status.set(c, CLOSED);
          } catch (err) {
            if (!agentError(err)) throw err;
            this.say(`platform: ${c}, a subagent of ${lead}, not closed: ${(err as Error).message}`);
          }
        }
      }
      const open = members.some((c) => status.get(c) !== CLOSED);
      const kept = [...ids].some((i) => touched.has(folderItem(numberOf(i) as number))) || members.some(isTouched);
      if (open || kept) continue;
      if (await this.release(fid, lead, true)) gone.push(fid);
    }
    return gone;
  }

  /** The status of the agent `c` of group `g`, as the home says it (AgentAPI's `agent_now`): CLOSED for one gone (the
   * home lists none). */
  private async statusOf(c: string, g: string, byChannel: Map<string, Row>): Promise<string> {
    const id = String(byChannel.get(c)?.session_id ?? c);
    try {
      return String((await this.d.agents.agentNow(id, g)).status ?? "");
    } catch (err) {
      const e = agentError(err);
      if (e?.kind === "not_found") return CLOSED;
      throw err;
    }
  }

  /** The folder `fid` gone -- unless a placement holds it now -- and its lead ordinary again (module doc); `there`
   * false: the folder gone already. -> whether it was let go. */
  private async release(fid: number, lead: string, there: boolean): Promise<boolean> {
    const { agents, over, coordinators, filing, records, touched } = this.d;
    const done = await this.d.whole.run(async () => {
      if (this.held(fid)) return false;
      try {
        await agents.setRole(lead, null); // first: `follow` never takes it for one over nothing (which it closes)
      } catch (err) {
        if (agentError(err)?.kind !== "not_found") throw err; // (none started here: nothing to drop)
      }
      if (over.overs()[lead] === `folder:${fid}`) over.setOver(lead, null);
      coordinators.forget(lead);
      if (there && filing.read().nodes.get(folderNode(fid))?.kind === "folder") filing.folders.delete(folderNode(fid));
      records.drop(fid);
      this.any.at = 0; // (read again at the next change)
      touched.forget([folderItem(fid)]);
      await coordinators.follow();
      return true;
    });
    if (done) this.d.ring();
    return done;
  }
}
