// One agent's view, kept (DESIGN.md "Step 11b: the plan", phase 2): what Chat's backend keeps of the agent's events,
// read in from the system tier's pages from a cursor, and the view made of them (chat.ts) -- in memory and on disk, in
// Chat's data folder (views.ts), so that a restart reads on from its cursor.
//
// The first read of an agent (nothing kept, `drawn`: step 36, "Chat reads what it shows"): the latest turn as the agent
// layer reads it for Chat to draw -- its start, its newest events and what else of it Chat draws whole, the rest
// outlined -- each turn's start and the user messages before it, the answer's pieces after its newest event, and its
// records (those whose message is stored with their words' digest). The turns before the latest are held by their
// messages alone (a `bare` carry), what each did counted (`counts`), until one is asked for (`extend`) or all are
// read (`fill`); the latest's outlined events read whole once one is to be drawn (`readWhole`). Then each page from the
// cursor on (`apply`). Where what is kept no longer holds (a message the harness held matched with an earlier turn's,
// an earlier event withdrawn), the session's events are read again (`refill`). A comparison's own reading of the whole
// session forward from its start: `readAll`.
import { boundary, carried, heldKey, pass, Stale, turnStarts, type Carry, type Ev, type Head } from "./heads.ts";
import { unstored, view, type ViewAsk } from "./chat.ts";
import { FACT_TYPES, Store, type Fact, type UserMessage } from "./store.ts";
import { NEWEST } from "./newest.ts";
import { strip } from "./text.ts";
import { relabelFired } from "./senders.ts";
import { doings } from "./work.ts";
import { lean } from "./lean.ts";
import { bareTo, countedHeads, countsWanted, usersOf } from "./bare.ts";
import { contextOf, heldEarlier, keptBy, pendingOf, sentOf } from "./pass-input.ts";
import type { FilesPlan } from "./turn-files.ts";
import type { Event, Obj, Page, Source } from "./types.ts";
import { keptOf, restore } from "./disk.ts";
import { fromOutline } from "./outline.ts";
import { isRecord, REPLIES, SKIP_FOLLOW, TOLD, type Reply } from "./kinds.ts";

import { refreshProgramRows } from "./program-rows.ts";
import { refreshCounts } from "./turn-counts.ts";
import { historyBefore, historyChanged, indexedHead, newRevision } from "./indexed.ts";
import {
  eventsBetween,
  isProgramEvent,
  LIMIT,
  MOST,
  NeedsRefill,
  orderedEvents,
  sameSource,
  sendsBetween,
  UNCUT,
} from "./history-range.ts";
export { LIMIT, MOST, NeedsRefill, UNCUT } from "./history-range.ts";
export { isRecord, RECORDS, SKIP_FIRST, SKIP_FOLLOW, TOLD } from "./kinds.ts";

/** How many of the latest turn's newest conversation events a first read holds whole (`drawn`: the agent layer's
 * drawn.py TAIL) -- with what else of it Chat draws, the rest outlined. */
export const TAIL = 60;
/** What is kept on disk changes in a way nothing else would tell (3: a message's sender, step 22.4b -- what was kept
 * before is read again, so that every message another agent sent says who it is from; 4: a message written while a turn
 * ran a turn of its own, step 30 -- the turns kept before had it stacked on the turn's message; 5: an app's
 * note given as the agent worked a reply where it came, step 30's part 2; 6: another agent's message or a notice written
 * while a turn ran a row of that turn, not a turn of its own; 7: an agent's message with the type it gave it,
 * persistent_message or progress_update, its marker taken off; 8: one not the user's that started the agent working
 * again a row of the latest turn too, the session's first message alone starting a turn whoever wrote it; 9: a message
 * the agent sent another actor a row of its turn where it sent it, not a list of the turn's; 10: a lighthouse_exec
 * program's calls each counted, a page's preview never cutting their list -- its messages placed among them where they
 * came, not too early with the rest after its reply; 11: a first read's turns before its latest answered two held by their
 * messages alone, with what each did counted, read once asked for -- step 36's step 2; 12: a first read of what Chat
 * draws, the latest turn's far events outlined and those before it held by their messages, the user's messages but
 * the turns' starts and those of the latest turn kept as the agent layer gives them -- step 36's (B): one kept before
 * set aside, disk.ts's `setAside`); 13: an agent's message its answer ended with marked `ends_turn` (ends.ts's
 * `answerGoesOn`), which Chat keeps open; 14: a lighthouse_exec program's lighthouse.say calls counted among its calls, each a
 * command in its place, its messages after them all; 15: Codex program records visible as they arrive; 16: local log cursors; 17: native program associations. */
export const FORMAT = 17;

/** One agent's kept events and view. */
export class AgentView {
  readonly agent: string;
  store = new Store();
  /** The conversation's events from the carry's row on (all of them, nothing carried). */
  conv: Ev[] = [];
  carry: Carry | null = null;
  /** The rows of the conversation's events read that are not the agent's own (AGENTS_OWN) nor the user's messages:
   * what a row withdrawn is told by -- one of these, or a user's message, left out; any other row, the agent's own, kept,
   * or a record. */
  others: number[] = [];
  /** The answer's pieces, their ends and the model calls after the conversation's newest event (data.py's `replies`). */
  replies: Reply[] = [];
  lastConv = 0;
  /** The cursor: every event up to `next` read; the reads up to `readsNext`; the newest row of the database seen. */
  next = 0;
  readsNext = 0;
  newest = 0;
  opened = false;
  sourceId: string | null = null;
  /** The calls that run tests, by id: a result of one is read whole for what it says failed. */
  tests = new Set<string>();
  /** Why what was kept was last found not to hold (`refill`), for a reader of the backend's own state. */
  stale = "";
  #turns: Head[] | null = null;
  /** What each turn held by its message alone did (the agent layer's turn_counts), by its message's row: drawn with it
   * (`turns`) -- how many commands its calls made, whether the agent said or thought anything in it. */
  counts = new Map<number, { calls: number; replied: boolean }>();
  /** Completed turns read by their two opening rows, cached separately from the live tail. */
  historyRevision = crypto.randomUUID();
  indexed = new Map<number, { before: number; head: Head }>();
  /** Counted as what is kept changes: written to disk as it does (views.ts). */
  changed = 0;
  /** Its records read with the words of those whose message is stored digests (`drawn`: drawn.py's `stored_words`) --
   * its messages to other actors before its latest turn among them, read whole again as the turns there are
   * (`sendsBetween`). */
  digested = false;

  constructor(agent: string) {
    this.agent = agent;
  }

  get bare(): boolean {
    return !!this.carry?.bare;
  }

  /** Read back in its lighter form: its turns before `carry.bareBefore` hold their messages alone (`toJSON`). */
  get partial(): boolean {
    return !!this.carry?.bareBefore;
  }

  // ---------------------------------------------------------------- pages read in

  /** A page's events taken in -- a body a preview cut read whole where the view needs it so (`source`); `conv` false:
   * its records and user's messages alone (the first read's of the whole session). */
  async apply(page: Page, source: Source, conv = true): Promise<void> {
    if (page.remade) {
      this.reset();
      return;
    }
    const was = this.opened && historyBefore(page, this.next, this.store); // (the closed turns as read: indexed.ts)
    for (const e of page.events) await this.#take(e, source, conv);
    this.store.withdrawn = page.withdrawn || [];
    if (page.reads?.length) this.store.addReads(page.reads);
    if (historyChanged(page, was, this.store)) newRevision(this);
    this.newest = Math.max(this.newest, page.newest || 0);
    this.#turns = null;
    this.changed++;
  }

  reset(): void {
    this.store = new Store();
    this.conv = [];
    this.carry = null;
    this.others = [];
    this.replies = [];
    this.lastConv = this.next = this.readsNext = this.newest = 0;
    this.opened = false;
    this.sourceId = null;
    this.digested = false;
    this.tests.clear();
    this.counts.clear();
    this.indexed.clear();
    this.historyRevision = crypto.randomUUID();
    this.#turns = null;
    this.changed++;
  }

  async #take(e: Event, source: Source, conv: boolean): Promise<void> {
    const t = e.type;
    if (t === "user_message") {
      const p = e.properties || {};
      const sender = e.parts.find((x) => x.sender)?.sender;
      this.store.addUser({
        row: e.row,
        at: e.at,
        said: e.parts.filter((x) => x.kind === "text" && x.role === "user").map((x) => x.text || ""),
        kind: (p.kind as string) ?? null,
        words: (p.words as string) ?? null,
        ...(sender ? { sender } : {}),
      });
    }
    const program = isProgramEvent(e);
    if (isRecord(t) && !program) {
      if ((FACT_TYPES as readonly string[]).includes(t)) {
        const f = await this.#fact(e, source);
        if (t === "delivered") relabelFired(f.payload, this.store.users, this.conv);
      } else if (conv && REPLIES.includes(t) && e.row > this.lastConv && !this.replies.some((r) => r.row === e.row))
        await this.#reply(e, source);
      return;
    }
    if (!conv) return;
    if (!program && !TOLD.has(t) && e.row > this.lastConv) {
      this.lastConv = e.row;
      this.replies = this.replies.filter((r) => r.row > e.row);
    }
    const last = this.conv.length ? this.conv[this.conv.length - 1].row! : this.carry ? this.carry.row - 1 : 0;
    if (e.row <= last) return; // (read already)
    const ev = await lean(e, source, this);
    if ((e as { outline?: boolean }).outline) ev.outline = true; // (its texts digests: drawn once read whole)
    this.conv.push(ev);
  }

  async #fact(e: Event, source: Source): Promise<Fact> {
    let payload = (e.payload && typeof e.payload === "object" ? e.payload : {}) as Obj;
    let sizes: Record<string, number> | undefined;
    if (e.cut?.length) {
      if (e.type === "turn_stopped") {
        sizes = {};
        for (const c of e.cut) if (c.path[0] === "payload") sizes["/" + c.path.slice(1).join("/")] = c.size;
      } else {
        const whole = await source.body(e.row, ["payload"]); // (its words whole: matched with the messages')
        if (whole && typeof whole === "object") payload = whole as Obj;
      }
    }
    const read = e.properties?.read_id;
    const f: Fact = { row: e.row, type: e.type, at: e.at, payload, read: typeof read === "number" ? read : null };
    if (sizes) f.sizes = sizes;
    this.store.addFact(f);
    return f;
  }

  async #reply(e: Event, source: Source): Promise<void> {
    const p = (e.payload && typeof e.payload === "object" ? e.payload : {}) as Obj;
    const r: Reply = { row: e.row, type: e.type, at: e.at, answer: e.properties?.answer_id ?? null };
    if (e.type === "reply_part") {
      await doings(e, e.parts, source);
      r.parts = e.parts;
      r.piece = typeof p.type === "string" ? p.type : "?";
      if (typeof p.preview === "string") r.preview = p.preview;
    } else if (e.type === "reply_end") r.stop = p.stop ?? null;
    else r.turn = p.kind === "turn";
    this.replies.push(r);
  }

  // ---------------------------------------------------------------- reads

  /** Read in to the newest: a first read of what Chat draws (nothing kept: `drawn`), or on from the cursor. */
  async ready(source: Source): Promise<void> {
    if (!this.opened) await this.drawn(source);
    else await this.catchUp(source);
  }

  /** Pages read on from the cursor until none is left. */
  async catchUp(source: Source, fresh = false): Promise<void> {
    for (;;) {
      const page = await source.events({
        after: this.next,
        skip: SKIP_FOLLOW,
        limit: LIMIT,
        reads_after: this.readsNext,
        uncut: UNCUT,
      });
      if (fresh) {
        this.sourceId = page.source ?? null;
        fresh = false;
      }
      if (page.remade || (page.source ?? null) !== this.sourceId) return this.drawn(source);
      await this.follow(page, source);
      if (!(page.more || page.reads_more)) return;
    }
  }

  /** A page from the cursor taken in (agents.watch_events' too), the cursor moved on. */
  async follow(page: Page, source: Source): Promise<void> {
    if (page.remade) {
      this.reset();
      return;
    }
    const { next: cursor, historyRevision: revision } = this;
    if (await refreshProgramRows(this, source, page, cursor)) return;
    await this.apply(page, source);
    this.next = Math.max(this.next, page.next);
    this.readsNext = Math.max(this.readsNext, page.reads_next);
    if (revision !== this.historyRevision) await refreshCounts(this, source, page, cursor);
  }

  /** The whole session read forward from its start (module doc): every event and record as the pages from the cursor
   * give them, none outlined, no turn held by its message -- not how Chat reads an agent (`drawn`), but what a
   * comparison holds it to (driver.ts's "fresh"). */
  async readAll(source: Source): Promise<void> {
    this.reset();
    this.opened = true;
    await this.catchUp(source, true);
  }

  /** A first read of what Chat draws (step 36's (B), "Chat reads what it shows"): the latest turn as the agent layer
   * reads it for Chat to draw (its `tail`: its start, its TAIL newest events and what else of it Chat draws, whole; the
   * rest outlined) and each turn's start (`openings`) -- the turns before the latest held by their messages alone (a
   * bare carry), what each did counted once asked (`countsWanted`) -- with the answer's pieces after its newest event,
   * and its records (`readRecords`). No turn read whole but what Chat draws: the latest's outlined events read whole once
   * one is to be drawn (`readWhole`), an earlier turn once asked for (`extend`, `fill`). */
  async drawn(source: Source, tail = TAIL): Promise<void> {
    const records = AgentView.readRecords(this.agent, source); // (alongside the turn: it depends on nothing it reads)
    void records.catch(() => {});
    this.reset();
    const page = await source.events({ tail, openings: true, uncut: UNCUT, reads_after: -1 });
    const first = page.first;
    for (const o of page.openings || [])
      if (o.row < first)
        this.store.addUser({
          row: o.row,
          at: o.at ?? null,
          said: [o.text],
          kind: o.kind || "user",
          words: o.text,
          ...(o.sender ? { sender: o.sender as UserMessage["sender"] } : {}),
        });
    // the messages before it that open none: the user's own and those withdrawn whole, the rest a digest (what is read
    // of them: their words, beside a take-back's -- esc.ts's sentAgain, withdrawnReads; the view's hang-ups)
    type Other = [number, number | null, string, string, Obj | null, number];
    for (const [row, at, kind, words, sender, said] of (page.others as Other[] | null) || [])
      this.store.addUser({
        row,
        at,
        said: said ? [words] : [], // (a note of its harness's own: none of the user's words, no turn)
        kind,
        words,
        ...(sender ? { sender: sender as unknown as UserMessage["sender"] } : {}),
      });
    for (const e of fromOutline(page as unknown as Obj)) await this.#take(e, source, true);
    this.store.withdrawn = page.withdrawn || [];
    if (page.reads?.length) this.store.addReads(page.reads);
    this.sourceId = page.source ?? null;
    this.next = page.next;
    this.readsNext = page.reads_next;
    this.newest = Math.max(this.newest, page.newest || 0);
    for (let from = this.lastConv; from < this.next;) {
      // the answer's pieces and the model calls after the conversation's newest event
      const got = await source.events({ after: from, before: this.next + 1, types: REPLIES, limit: LIMIT });
      sameSource(this.sourceId, got.source);
      await this.apply(got, source);
      if (!got.more) break;
      from = got.next;
    }
    const s = await records;
    sameSource(this.sourceId, s.sourceId);
    for (const list of s.facts.values()) for (const f of list) this.store.addFact(f);
    this.store.capped = s.capped;
    this.newest = Math.max(this.newest, s.newest);
    this.digested = true;
    this.opened = true;
    // the turns before it held by their messages alone (another's message a row of the turn it came in, its words a
    // digest: folded, as the view's outlined replies are -- chat.ts)
    const users = usersOf(this.store);
    if (users.some((u) => u.row! < first))
      ({ carry: this.carry, conv: this.conv } = bareTo(this.store, this.conv, first, false, users));
    this.#turns = null;
    this.changed++;
  }

  /** The session's records from its start (its user's messages none: a first read of what Chat draws
   * knows each turn's start from the agent layer -- `drawn`), read into a store of their own; the newest row read. */
  static async readRecords(
    agent: string,
    source: Source,
  ): Promise<Store & { newest: number; sourceId: string | null }> {
    const read = new AgentView(agent);
    read.store.capped = NEWEST;
    for (let after = 0; ;) {
      const page = await source.events({
        after,
        types: [...FACT_TYPES],
        limit: MOST,
        preview: 0,
        newest: NEWEST,
        digests: true,
      });
      if (!after) read.sourceId = page.source ?? null;
      else sameSource(read.sourceId, page.source);
      await read.apply(page, source, false);
      if (!page.more) break;
      after = page.next;
    }
    return Object.assign(read.store, { newest: read.newest, sourceId: read.sourceId });
  }

  /** Whether a turn holds events read as outlines (`drawn`): none of them drawn until it is read whole (`readWhole`). */
  get outlined(): boolean {
    return this.conv.some((e) => e.outline);
  }

  /** The number of the turn holding the events read as outlines (`drawn`): the turn a fold of which opened has it read
   * whole (keep.ts's `view`). Null: none outlined (or what is kept no longer holds: made again at the next view). */
  outlinedTurn(): number | null {
    const row = this.conv.find((e) => e.outline)?.row;
    if (row === undefined || row === null) return null;
    try {
      const turns = this.turns();
      for (let k = turns.length - 1; k >= 0; k--) if ((turns[k].row_id ?? Infinity) <= row) return k;
      return turns.length ? 0 : null;
    } catch {
      return null;
    }
  }

  /** The events read as outlines read whole (`drawn`): every conversation event from the first outlined one's turn's
   * start (the carry's row; none, the first read) up to the cursor -- not taken in yet (keep.ts reads them apart, and
   * takes them in in turn). Null: none outlined. */
  async readWhole(source: Source): Promise<{ from: number; upto: number; evs: Ev[] } | null> {
    if (!this.outlined) return null;
    const from = this.carry ? this.carry.row : this.conv[0].row!;
    const upto = this.next;
    const evs = await eventsBetween(source, this, upto + 1, from);
    return { from, upto, evs };
  }

  /** What `readWhole` read taken in -- unless what is kept moved on meanwhile (read again, or carried past it). */
  takeWhole(got: { from: number; upto: number; evs: Ev[] } | null): void {
    if (!got || !this.outlined || (this.carry ? this.carry.row : this.conv[0].row!) !== got.from) return;
    this.conv = [
      ...this.conv.filter((e) => e.row! < got.from),
      ...got.evs,
      ...this.conv.filter((e) => e.row! > got.upto),
    ];
    this.others = [...new Set(this.others)].sort((a, b) => a - b);
    this.#turns = null;
    this.changed++;
  }

  /** Materialize an independent completed turn. Cross-turn reports and loaded skills
   * need the full pass's ownership maps; leave those to the existing replay path. */
  async readIndexed(source: Source, n: number): Promise<boolean> {
    const turns = this.turns();
    const row = turns[n]?.row_id;
    const next = turns[n + 1];
    const before = next?.row_id;
    if (row == null || before == null || before <= row) return false;
    if (this.indexed.get(row)?.before === before) return true;
    const reader = { sourceId: this.sourceId, others: [], tests: new Set<string>() };
    const [events, sends] = await Promise.all([
      eventsBetween(source, reader, before, row),
      sendsBetween(source, this, row, before),
    ]);
    for (const f of sends) this.store.replaceFact(f);
    const head = indexedHead(this.store, turns, n, row, before, events);
    if (!head) return false;
    this.indexed.set(row, { before, head });
    if (this.indexed.size > 20) this.indexed.delete(this.indexed.keys().next().value!);
    this.changed++;
    return true;
  }

  /** The turns from row `row` on (a turn held by its message alone, asked for) read whole -- its events up to the first
   * turn read whole, as a pass reads forward: not taken in yet (keep.ts reads them apart, and takes them in in turn).
   * Null: none to read (none held so, or held from a row before it). */
  async extend(source: Source, row: number): Promise<{ row: number; before: number; evs: Ev[]; sends: Fact[] } | null> {
    if (!this.carry?.bare || row >= this.carry.row) return null;
    const before = this.carry.row;
    const evs = await eventsBetween(source, this, before, row);
    return { row, before, evs, sends: await sendsBetween(source, this, row, before) };
  }

  /** What `extend` read taken in: the turns from its row on whole, those before by their messages alone -- unless what
   * is kept moved on meanwhile (read again, or from another row). */
  takeExtended(got: { row: number; before: number; evs: Ev[]; sends?: Fact[] } | null): void {
    if (!got || !this.carry?.bare || this.carry.row !== got.before) return;
    for (const f of got.sends || []) this.store.replaceFact(f);
    this.conv = [...got.evs, ...this.conv.filter((e) => e.row! >= got.before)];
    this.others.sort((a, b) => a - b);
    ({ carry: this.carry, conv: this.conv } = bareTo(this.store, this.conv, got.row));
    this.#turns = null;
    this.changed++;
  }

  countsWanted(window: number): { starts: number[]; end: number } | null {
    if (!this.carry?.bare) return null;
    const total = this.turns().length;
    return countsWanted(this.carry, Math.max(0, total - window), total, this.counts);
  }

  /** What the agent layer counted of turns held by their messages alone, taken in. */
  takeCounts(got: { row: number; calls: number; replied: boolean }[]): void {
    for (const x of got) this.counts.set(x.row, { calls: x.calls, replied: x.replied });
    this.#turns = null;
    this.changed++;
  }

  /** The turns before the first read's read whole (module doc): `earlier`, then `takeEarlier`. */
  async fill(source: Source): Promise<void> {
    this.takeEarlier(await this.earlier(source));
  }

  /** The turns before the first read's read (module doc) -- their events and the read log before the first read's --
   * not taken in yet: none while the turns are not bare. What else is read meanwhile goes on (keep.ts reads them
   * apart, and takes them in in turn). */
  async earlier(source: Source): Promise<{ before: number; evs: Ev[]; sends: Fact[] } | null> {
    if (!this.carry?.bare && !this.carry?.bareBefore) return null; // (its latest turns alone)
    const before = this.carry.row;
    const known = this.store.readIds.length ? this.store.readIds[0] : Infinity;
    for (let reads = 0; ;) {
      const page = await source.events({
        after: this.next,
        before: this.next + 1,
        types: [],
        limit: MOST,
        reads_after: reads,
      });
      sameSource(this.sourceId, page.source);
      const got = page.reads.filter((r) => r.id < known);
      this.store.addReads(got);
      reads = page.reads_next;
      if (!page.reads_more || got.length < page.reads.length) break;
    }
    return {
      before,
      evs: await eventsBetween(source, this, before),
      sends: await sendsBetween(source, this, 1, before),
    };
  }

  /** What `earlier` read taken in: the turns passed over from the session's start -- unless what is kept was made
   * again meanwhile (its first read again, or read again whole). */
  takeEarlier(got: { before: number; evs: Ev[]; sends?: Fact[] } | null): void {
    if (!got || !(this.carry?.bare || this.carry?.bareBefore) || this.carry.row !== got.before) return;
    for (const f of got.sends || []) this.store.replaceFact(f);
    this.conv = [...got.evs, ...this.conv.filter((e) => e.row! >= got.before)];
    this.others.sort((a, b) => a - b);
    this.carry = null;
    this.#turns = null;
    this.changed++;
  }

  /** The session's events read again from its start (module doc): what was kept no longer held. */
  async refill(source: Source): Promise<void> {
    this.others = [];
    const evs = await eventsBetween(source, this, this.next + 1);
    for (const f of await sendsBetween(source, this, 1, this.next + 1)) this.store.replaceFact(f);
    this.others.sort((a, b) => a - b);
    this.conv = evs;
    this.carry = null;
    this.#turns = null;
    this.changed++;
  }

  // ---------------------------------------------------------------- the turns

  /** The rows before `row` of the conversation left out (files.py's `_left_out`). */
  #leftBefore(leftOut: Set<number>, row: number): number[] {
    const others = new Set(this.others);
    return [...leftOut].filter((r) => r < row && (this.store.userAt.has(r) || others.has(r))).sort((a, b) => a - b);
  }

  /** Every turn of the session (heads.ts's pass, on top of what is kept), what is kept moved on where it may.
   * NeedsRefill: what is kept no longer holds. */
  turns(): Head[] {
    if (this.#turns) return this.#turns;
    const ctx = contextOf(this.store);
    const kept = keptBy(ctx.leftOut);
    const carry = this.carry;
    try {
      if (carry && !carry.bare) {
        if (JSON.stringify(this.#leftBefore(ctx.leftOut, carry.row)) !== JSON.stringify(carry.leftOut))
          throw new Stale("an earlier event withdrawn, or no longer");
        const used = new Set(carry.used);
        if (
          heldEarlier(
            carry,
            ctx.held.filter((q) => !used.has(heldKey(q))),
          )
        )
          throw new Stale("a message of an earlier turn's held by the harness");
      }
      const evs = orderedEvents([...this.conv.filter((e) => kept(e.row, e.type)), ...pendingOf(this.replies)]);
      const pc = { ...ctx, sent: sentOf(this.store, carry ? carry.row : 0) };
      if (carry?.bare && !evs.some((e) => e.row === carry.row))
        return (this.#turns = countedHeads(carry.heads, carry, this.counts)); // (none read)
      const got = pass(pc, evs, carry, true);
      this.#turns = countedHeads(got.turns, carry, this.counts);
      this.#move(pc, evs, ctx.leftOut);
      return got.turns;
    } catch (e) {
      if (!(e instanceof Stale) || carry?.bare) throw e;
      this.stale = e.message;
      throw new NeedsRefill(e.message);
    }
  }

  /** What is kept moved on over the events (files.py's `_moved`): the turns before the latest TAIL_TURNS passed over
   * once, where they may. */
  #move(pc: Parameters<typeof pass>[0], evs: Ev[], leftOut: Set<number>): void {
    if (this.carry?.bare) return;
    const used = new Set(this.carry ? this.carry.used : []);
    const first = this.carry ? this.carry.heads.length : 0;
    const { starts } = turnStarts(
      evs,
      pc.held.filter((q) => !used.has(heldKey(q))),
      first > 0, // (a message not the user's after a kept turn: a row of the latest, givenAsRow)
    );
    const j = boundary(evs, starts, first, first + starts.length);
    if (j === null) return;
    const row = evs[j].row!;
    const { left } = pass({ ...pc, sent: pc.sent.filter(([r]) => r < row) }, evs.slice(0, j), this.carry, false);
    this.carry = carried(this.carry, left, row, this.#leftBefore(leftOut, row));
    this.conv = this.conv.filter((e) => e.row! >= row);
    this.changed++;
  }

  /** Chat's view (chat.ts) of what is kept now -- of an agent of a database with no rows yet (none made before its
   * first call: chat_view's `of`), its sends alone. NeedsRefill: what is kept no longer holds (`refill`, then again). */
  view(ask: ViewAsk): Obj {
    if (!this.opened || this.newest === 0) return unstored(ask.now, ask.at);
    const turns = this.turns();
    const projected = this.indexed.size
      ? turns.map((t, i) => {
          const match = t.row_id === null ? undefined : this.indexed.get(t.row_id);
          return match && match.before === turns[i + 1]?.row_id ? match.head : t;
        })
      : turns;
    const out = view(this.store, projected, { ...ask, newest: ask.newest ?? this.next, conv: this.lastConv });
    if (this.sourceId) out.source = this.sourceId;
    return out;
  }

  /** `view`, read again from the session's start where what is kept no longer holds. */
  async viewOf(source: Source, ask: ViewAsk): Promise<Obj> {
    try {
      return this.view(ask);
    } catch (e) {
      if (!(e instanceof NeedsRefill)) throw e;
      await this.refill(source);
      return this.view(ask);
    }
  }

  /** What turn `turn`'s files are read by (turn-files.ts's FilesPlan; null: the latest), with the turns now -- no plan for
   * an agent with no turns. NeedsRefill as `turns`. */
  filesPlan(turn: number | null): { plan: FilesPlan | null; turns: Head[] } {
    const turns = this.opened && this.newest ? this.turns() : [];
    if (!turns.length) return { plan: null, turns };
    const pick = turn === null ? turns.length - 1 : Math.max(0, Math.min(Math.trunc(turn), turns.length - 1));
    const leftOut = contextOf(this.store).leftOut;
    return { plan: { pick, starts: turns.map((h) => h.row_id), leftOut }, turns };
  }

  /** `filesPlan`, the session read again from its start where what is kept no longer holds. */
  async filesPlanOf(source: Source, turn: number | null): Promise<{ plan: FilesPlan | null; turns: Head[] }> {
    try {
      return this.filesPlan(turn);
    } catch (e) {
      if (!(e instanceof NeedsRefill)) throw e;
      await this.refill(source);
      return this.filesPlan(turn);
    }
  }

  // ---------------------------------------------------------------- on disk

  toJSON(): Obj {
    return { format: FORMAT, ...keptOf(this) };
  }

  static fromJSON(o: Obj): AgentView | null {
    if (!o || o.format !== FORMAT || typeof o.agent !== "string") return null;
    const v = new AgentView(o.agent);
    restore(v, o);
    return v;
  }
}

export { strip };
