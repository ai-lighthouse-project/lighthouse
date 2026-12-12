// An app's views of the agents it shows, kept (DESIGN.md "Step 11b: the plan", phase 2; @galaxia/turns since step 15:
// Chat's backend's, the Monitor's): for each agent asked for, its
// AgentView (agent.ts) read in through the system tier -- agents.events, agents.event_body -- and kept fresh from its
// cursor by agents.watch_events, with what is its own now from agents.now (the home's record: its status, its
// runtime's queue and sends, its terminal); on disk in the app's data folder (<data>/chats/<group>/<agent>.json), so
// that a restart reads on from the cursor kept. Every change to an agent's kept view is made in turn (one lock each):
// a page taken in, the first read, a view made; the earlier turns a first read knows by their messages alone are read
// once a view of the latest was made (`fill`), apart, and taken in in turn -- a view read back from disk's (`warm`),
// only once one of them is asked for.
//
//   view(agent, group, from?, to?)   its view now: of its turns `from` to `to` (none: the latest WINDOW)
//   watch(agent, group)              its view at once and each time it changes -- its events, its own now, or the time
//                                    alone (an opening the harness has not had UNSEEN_SECONDS, a take-back's wait)
//
// An agent no one has watched or asked for for IDLE_MS has its streams closed (its view kept, in memory while among
// the KEPT latest, on disk); asked for again, it is read on from its cursor.
import fs from "node:fs";
import path from "node:path";
import os from "node:os";

import { AgentView, FORMAT, SKIP_FOLLOW, UNCUT } from "./agent.ts";
import { foldTurns, WINDOW, windowed } from "./chat.ts";
import type { Head } from "./heads.ts";
import { countRange, readCounts } from "./turn-counts.ts";
import { summarized } from "./window.ts";
import { commandsFirst } from "./work.ts";
import { restored } from "./spans.ts";
import { fileChanges, spanOf, type FilesPlan, type TurnSpan } from "./turn-files.ts";
import type { AgentNow, Agents, FilesAsk, Obj, Page, Source } from "./types.ts";
import { dropSetAside, keptFormat, SET_ASIDE, setAside, trimKept } from "./disk.ts";
import { Entry, FOLLOW_AGAIN, letGo } from "./entry.ts";

export type { Agents, Followed } from "./types.ts";
export { keptFormat } from "./disk.ts";
export { AHEAD_MS, FOLLOW_AGAIN } from "./entry.ts";

export const FOLDER = "chats";
export const IDLE_MS = 120_000;
/** What a stream ended with that following it again will not mend: given up on (@galaxia/app's Follower's). */
const FOLLOWED_IN_VAIN = new Set(["refused", "invalid"]);
export const SAVE_MS = 1000;
export const KEPT = 32;
export const ON_DISK = 64;
/** How many of the views kept on disk, the latest written first, are read back and followed as the backend starts
 * (`warm`): the panes a restart shows again find theirs read -- their latest turns; the earlier ones read once asked
 * for (`fill`). One kept of another FORMAT is not: it would be a first read, read once a pane asks for it. */
export const WARM = 8;
/** How many turns an earlier turn asked for is read back by at a time (`#extended`): each step kept and shown as it
 * comes, the read's progress said between them. */
export const STEP_TURNS = 8;

export interface ChatsOptions {
  /** Seconds since the epoch, now. */
  now?: () => number;
  idleMs?: number;
  saveMs?: number;
  /** When a first read's earlier turns, known by their messages alone, are read whole (`#fill`): "asked" (the
   * default since step 36's step 2: it read a long session's whole history after each first view) once one is asked for
   * (`view`'s `from`, `changes`), read forward from it (`#extended`); "soon" once a view of the latest was made. One read
   * back from disk (`partial`) has them read once asked for either way. */
  earlier?: "soon" | "asked";
}

export class Chats {
  readonly #agents: Agents;
  readonly #folder: Promise<string>;
  readonly #entries = new Map<string, Entry>();
  readonly #now: () => number;
  readonly #idle: number;
  readonly #save: number;
  readonly #earlier: "soon" | "asked";
  #sweep: ReturnType<typeof setInterval> | null = null;
  /** The panes' asks being read now (`#asked`): the views warmed as the backend starts wait for none (`warm`). */
  #asking = 0;
  #quiet: (() => void)[] = [];

  /** `agents`: the system tier's (system.of(galaxia).agents: bound to no instance, as Chat's panels are); `folder`,
   * where what is kept is written (an app's data folder: <folder>/chats/). */
  constructor(agents: Agents, folder: Promise<string>, o: ChatsOptions = {}) {
    this.#agents = agents;
    this.#folder = folder;
    this.#now = o.now || (() => Date.now() / 1000);
    this.#idle = o.idleMs ?? IDLE_MS;
    this.#save = o.saveMs ?? SAVE_MS;
    this.#earlier = o.earlier ?? "asked";
  }

  source(agent: string, group: string): Source {
    const agents = this.#agents;
    return commandsFirst({
      // each text sent once, put back as the page comes in (spans.ts: one that cannot be fails the read)
      events: async (ask) => restored((await agents.events(agent, { group, ...ask, spans: true })) as unknown as Page),
      body: async (row, at) => ((await agents.eventBody(agent, row, at, { group })) as { value?: unknown }).value,
    });
  }

  async #file(e: Entry): Promise<string> {
    const name = (s: string) => encodeURIComponent(s).slice(0, 200) || "_";
    return path.join(await this.#folder, FOLDER, name(e.group), `${name(e.agent)}.json`);
  }

  #entry(agent: string, group: string): Entry {
    const key = JSON.stringify([group, agent]);
    let e = this.#entries.get(key);
    if (!e) {
      e = new Entry(agent, group);
      this.#entries.set(key, e);
    }
    e.used = Date.now();
    this.#sweep ||= setInterval(() => this.#idleOut(), Math.max(1000, Math.min(this.#idle, 30_000)));
    this.#sweep.unref?.();
    return e;
  }

  /** The agent's kept view read in (a first read of what Chat draws, nothing kept: agent.ts's `drawn`) and followed,
   * once. */
  #open(e: Entry): Promise<void> {
    return (e.opened ||= (async () => {
      this.#followNow(e);
      const source = this.source(e.agent, e.group);
      await e.locked(async () => {
        if (!e.view) e.view = await this.#load(e);
        // An authorized, bounded probe checks both the row namespace and its scope.
        // Once validated, watchEvents replays from the saved cursor after first paint.
        if (e.view.opened && e.view.sourceId) {
          const probe = await source.events({ after: e.view.next, types: [], limit: 1 });
          if (
            probe.remade ||
            (probe.source ?? null) !== e.view.sourceId ||
            JSON.stringify(probe.withdrawn) !== JSON.stringify(e.view.store.withdrawn)
          )
            e.view.reset();
        } else if (e.view.opened) await e.view.catchUp(source);
        if (!e.view.opened) {
          await e.view.drawn(source); // a first read: what Chat draws (step 36's (B): agent.ts's `drawn`)
          this.#saveSoon(e); // (kept as read: a restart reads on from it)
        }
      });
      this.#follow(e, source);
    })().catch((err) => {
      e.opened = null;
      this.#close(e);
      throw err;
    }));
  }

  /** A pane's ask: `fn` run, the views warmed as the backend starts waiting for it (`warm`, `#noneAsking`). */
  async #asked<T>(fn: () => Promise<T>): Promise<T> {
    this.#asking++;
    try {
      return await fn();
    } finally {
      if (--this.#asking === 0) for (const ok of this.#quiet.splice(0)) ok();
    }
  }

  #noneAsking(): Promise<void> {
    return this.#asking ? new Promise((ok) => this.#quiet.push(ok)) : Promise.resolve();
  }

  /** The agent's own now (agents.now) followed: each item the view's now (`tookNow`) -- and, its stream ended while the
   * view is open (`#again`), followed again: its first item the status as it is then. */
  #followNow(e: Entry): void {
    const stream = (e.nowStream = this.#agents.now(e.agent, { group: e.group }, (item) => {
      e.waits.now = FOLLOW_AGAIN[0];
      const got = (item as { now?: AgentNow | null }).now ?? null;
      const taken = e.tookNow(got);
      if (taken) e.changed();
    }));
    void stream.done.then((why) => {
      this.#again(
        e,
        "now",
        why,
        () => e.nowStream === stream,
        () => this.#followNow(e),
      );
    });
  }

  /** The agent's pages as they are stored, from the kept cursor, taken in in turn -- one not taken in (a body not
   * read), followed again from the cursor kept (what was taken in of it is taken in once); its stream ended while the
   * view is open (`#again`: the platform attached the backend again, say), followed again from that cursor. */
  #follow(e: Entry, source: Source): void {
    const v = e.view!;
    const events = (e.events = this.#agents.watchEvents(
      e.agent,
      { group: e.group, after: v.next, skip: SKIP_FOLLOW, reads_after: v.readsNext, uncut: UNCUT },
      (item) => {
        const page = (item as { page?: Page }).page;
        if (!page) return;
        e.waits.events = FOLLOW_AGAIN[0];
        void e.locked(async () => {
          if (e.events !== events) return; // (a stream let go of: its pages are another's to read)
          try {
            if (page.remade || v.sourceId !== (page.source ?? null)) {
              letGo(e);
              e.view = new AgentView(e.agent);
              await e.view.drawn(source); // (its database made again: read from its start, and followed from there)
              this.#follow(e, source);
            } else await v.follow(page, source);
            e.caughtUp();
          } catch {
            letGo(e);
            if (e.opened) this.#follow(e, source);
          }
          this.#saveSoon(e);
          e.changed();
        });
      },
    ));
    void events.done.then((why) =>
      this.#again(
        e,
        "events",
        why,
        () => e.events === events,
        () => void e.locked(async () => (e.events === events && e.opened ? this.#follow(e, source) : undefined)),
      ),
    );
  }

  /** A stream of the view of `e` ended (`why`: its failure, or null), its `which` (`waits`): followed again (`follow`)
   * once its wait has gone by -- while the view is open and it is still the view's (`current`), and unless it ended so
   * that following it again would not mend it (FOLLOWED_IN_VAIN); the wait then twice as long, until an item comes. */
  #again(e: Entry, which: "events" | "now", why: unknown, current: () => boolean, follow: () => void): void {
    if (!e.opened || !current() || FOLLOWED_IN_VAIN.has(String((why as { kind?: unknown } | null)?.kind))) return;
    const wait = e.waits[which];
    e.waits[which] = Math.min(wait * 2, FOLLOW_AGAIN[1]);
    const t = setTimeout(() => {
      e.again.delete(t);
      if (e.opened && current()) follow();
    }, wait);
    t.unref?.();
    e.again.add(t);
  }

  async #load(e: Entry): Promise<AgentView> {
    const file = await this.#file(e);
    try {
      const got = AgentView.fromJSON(JSON.parse(fs.readFileSync(file, "utf8")));
      if (got && got.agent === e.agent) return got;
      setAside(file);
    } catch {
      // (none kept, or not readable: read anew)
    }
    return new AgentView(e.agent);
  }

  #saveSoon(e: Entry): void {
    if (e.saveTimer) return;
    e.saveTimer = setTimeout(() => {
      e.saveTimer = null;
      void e.locked(() => this.#write(e));
    }, this.#save);
    e.saveTimer.unref?.();
  }

  async #write(e: Entry): Promise<void> {
    if (!e.view) return;
    const file = await this.#file(e);
    try {
      fs.mkdirSync(path.dirname(file), { recursive: true });
      const part = `${file}.${process.pid}.tmp`;
      const fresh = !fs.existsSync(file);
      fs.writeFileSync(part, JSON.stringify(e.view.toJSON()));
      fs.renameSync(part, file);
      if (fresh) this.#trim();
    } catch {
      // (only a cache: not kept where the folder can't be written)
    }
  }

  /** The least lately written of what is kept on disk let go of, past ON_DISK. */
  #trim(): void {
    void this.#folder.then((data) => trimKept(path.join(data, FOLDER), ON_DISK));
  }

  /** A turn's files and commands (null: the latest), its paths read from `cwd`: {turns (the latest WINDOW), turn, files,
   * commands, count, home, turns_from, turns_count} -- as files.py's `files` gave them, each file without its calls'
   * lines (the agent layer's turn_files: turn-files.ts), those asked for one file at a time (`fileLines`). `ask`: the
   * part of them Chat draws or opens (FilesAsk): "head" leaves the files out and holds each command but the latest by its
   * kind alone -- and, `turns` false, the view's turns but how many (a pane with its view's stream: step 36's 2b);
   * "lines", "one" and "files" give {turn, ...that part} alone. */
  async files(agent: string, group: string, turn: number | null, cwd: string, given: FilesAsk = {}): Promise<Obj> {
    const { turns: withTurns, ...ask } = given;
    const part = ask.part ?? "all";
    const got = await this.#plan(this.#entry(agent, group), turn);
    const home = os.homedir();
    if (!got.plan)
      return { turns: [], turn: null, files: [], commands: [], count: 0, home, turns_from: 0, turns_count: 0 };
    const span = spanOf(got.plan);
    const made = (
      span ? await this.#agents.turnFiles(agent, span.start, { ...this.#options(span, group, cwd), ...ask, part }) : {}
    ) as Obj;
    // a part of them alone (lines, one, the files): its turn and what the agent layer gave, not the turns again
    if (part !== "all" && part !== "head") return { turn: got.plan.pick, ...made };
    const out = {
      ...(part === "all" ? { files: made.files ?? [] } : {}),
      commands: made.commands ?? [],
      count: made.count ?? 0,
    };
    // the view's latest turns with them, unless the asker has them (`turns` false: its view's stream): how many alone
    const turns =
      withTurns === false ? { turns_count: got.turns.length } : windowed({ turns: foldTurns(got.turns as Head[]) });
    return { ...turns, turn: got.plan.pick, ...out, home };
  }

  /** One file of a turn's files (null: the latest's), whole: {path, turn, sources} -- each call that touched it with its
   * lines (`blocks`: the agent layer's turn_file); `sources` null: the turn touched no such file. */
  async fileLines(agent: string, group: string, turn: number | null, cwd: string, file: string): Promise<Obj> {
    const got = await this.#plan(this.#entry(agent, group), turn);
    const span = got.plan ? spanOf(got.plan) : null;
    if (!got.plan || !span) return { path: file, turn: got.plan ? got.plan.pick : null, sources: null };
    const made = (await this.#agents.turnFile(agent, span.start, file, this.#options(span, group, cwd))) as Obj;
    return { path: file, turn: got.plan.pick, sources: made.sources ?? null };
  }

  /** The turns' plan of files (agent.ts's `filesPlan`), its view read first: its turns numbered from its start. */
  async #plan(e: Entry, turn: number | null): Promise<{ plan: FilesPlan | null; turns: Obj[] }> {
    await this.#asked(() => this.#open(e));
    const source = this.source(e.agent, e.group);
    return (await e.locked(() => e.view!.filesPlanOf(source, turn))) as { plan: FilesPlan | null; turns: Obj[] };
  }

  /** A turn's span (but its start) as the agent layer's reads take it, with the group and the directory. */
  #options(span: TurnSpan, group: string, cwd: string) {
    const rest: Partial<TurnSpan> = { ...span };
    delete rest.start;
    return { ...rest, cwd, group };
  }

  /** What the agent did to the file `file` since `since` (seconds; files.py's `changes`): {path, changes, home} --
   * `changes` the calls that wrote, edited or deleted it since then, the oldest first, each a source of a turn's files
   * ({via, kinds, error, call, blocks, changed, checked, at}) with its turn's `turn` (n) and `asked` (what the user
   * asked in it). The file is the same by its path as given or followed through links (/tmp, /private/tmp). */
  async changes(agent: string, group: string, file: string, since: number, cwd: string): Promise<Obj> {
    const e = this.#entry(agent, group);
    await this.#asked(() => this.#open(e));
    if (e.view?.bare || e.view?.partial) await this.#filled(e); // (each turn's end known: its events read)
    const all = await this.#plan(e, null);
    const fileOf = async (span: TurnSpan, name: string) =>
      (await this.#agents.turnFile(agent, span.start, name, this.#options(span, group, cwd))) as { sources?: Obj[] };
    return { path: file, changes: await fileChanges(fileOf, all, file, since), home: os.homedir() };
  }

  /** The latest views kept on disk (`n`, the latest written first) read back and followed now -- as the backend
   * starts with the platform, before any pane asks: what the panes shown before a restart ask first is read already.
   * One at a time, each once no pane's ask is being read (the pane shown first); none kept of another FORMAT (its
   * first read, from the session's start, made once a pane asks for it -- not every one at once as a backend starts
   * after an update that changed what is kept). One unasked has its streams closed after IDLE_MS, as any. Settled once
   * they are read. */
  async warm(n: number = WARM): Promise<string[]> {
    let root: string;
    try {
      root = path.join(await this.#folder, FOLDER);
    } catch {
      return [];
    }
    const dropped = dropSetAside(root, FORMAT);
    if (dropped)
      console.error(`removed ${dropped} views kept in an older FORMAT: set aside by step 36 (B), now rebuilt as asked`);
    const kept: [string, string, number, string][] = [];
    try {
      for (const g of fs.readdirSync(root, { withFileTypes: true }))
        if (g.isDirectory())
          for (const f of fs.readdirSync(path.join(root, g.name)))
            if (f.endsWith(".json") && !SET_ASIDE.test(f)) {
              const file = path.join(root, g.name, f);
              kept.push([g.name, f.slice(0, -5), fs.statSync(file).mtimeMs, file]);
            }
    } catch {
      return [];
    }
    kept.sort((a, b) => b[2] - a[2]);
    const out: Entry[] = [];
    for (const [g, a, , file] of kept.slice(0, n))
      if (keptFormat(file) === FORMAT) out.push(this.#entry(decodeURIComponent(a), decodeURIComponent(g)));
    for (const e of out) {
      await this.#noneAsking();
      await this.#open(e).catch(() => {}); // (read back, followed from its cursor -- its earlier turns once asked for)
    }
    return out.map((e) => e.key);
  }

  /** The agent's view now (module doc). */
  async view(agent: string, group: string, from?: number | null, to?: number | null, summaries = false): Promise<Obj> {
    const e = this.#entry(agent, group);
    await this.#asked(() => this.#open(e));
    // its turns numbered from the session's start before any is shown (step 36's step 2: a first read's window is a
    // few turns, a short session's too -- a link to turn n, n is the session's)
    const c = e.view?.carry;
    const k = c?.bareBefore || (c?.bare ? c.heads.length : 0); // (the turns before it: their messages alone)
    if (summaries && from != null && to != null) return summarized(await this.#made(e, from, to, WINDOW, true));
    if (k && from != null && from < k) {
      const one =
        from >= 0 &&
        to === from + 1 &&
        (await e.locked(() => e.view!.readIndexed(this.source(e.agent, e.group), from)));
      if (one) {
        this.#saveSoon(e);
        e.changed();
      } else await this.#extended(e, from);
    }
    // the latest turn asked for, its far events read as outlines (a first read's): read whole first (a fold of it
    // opened, Expand all, a link into it -- the panel's readTurn)
    const n = from !== null && from !== undefined && e.view?.outlined ? e.view.outlinedTurn() : null;
    if (n !== null && from! <= n && (to === null || to === undefined || to > n)) await this.#whole(e);
    return this.#made(e, from, to);
  }

  /** The latest turn's events read as outlines (a first read's, agent.ts's `drawn`) read whole, apart, then taken in
   * in turn (agent.ts's `readWhole`, `takeWhole`): one read at a time, for all who wait on it, its watchers told. */
  async #whole(e: Entry): Promise<void> {
    const v = e.view;
    if (!v?.outlined) return;
    e.wholeRead ||= v
      .readWhole(this.source(e.agent, e.group))
      .then((got) =>
        e.locked(async () => {
          if (e.view !== v) return;
          v.takeWhole(got);
          this.#saveSoon(e);
          e.changed();
        }),
      )
      .finally(() => (e.wholeRead = null));
    await e.wholeRead;
  }

  #made(e: Entry, from?: number | null, to?: number | null, visible = WINDOW, summaries = false): Promise<Obj> {
    const got = e.locked(async () => {
      if (summaries && from != null && to != null) await countRange(this.#agents, e.view!, e.group, from, to);
      const at = this.#now();
      const got = await e.view!.viewOf(this.source(e.agent, e.group), { now: e.now, at, from, to, visible });
      got.history_revision = e.view!.historyRevision;
      if (e.reading) got.reading = { ...e.reading }; // (an earlier turn asked for: how far its read has come)
      this.#wakeAt(e, (got.wake as number | null | undefined) ?? null, at);
      this.#count(e);
      return got;
    });
    void got.then(
      () => {
        e.shown = true;
        this.#fill(e);
      },
      () => {},
    );
    return got;
  }

  /** The turns from turn `from` on read whole, asked for (a fold opened, the reader come to them): read back from the
   * first turn read whole STEP_TURNS at a time (AgentView's `extend`: forward from a turn to it), each step taken in,
   * kept and shown as it comes -- what the read is at said in the view (`reading`) -- those before it still by their
   * messages alone; a view read back in its lighter form (`partial`) has them all read (`#filled`). One read at a time,
   * for all who wait on it. */
  async #extended(e: Entry, from: number): Promise<void> {
    const v = e.view;
    if (!v?.bare) return this.#filled(e);
    while (e.filling) await e.filling;
    const want = Math.max(0, Math.trunc(from));
    const source = this.source(e.agent, e.group);
    const total = Math.max(0, (v.carry?.heads.length ?? 0) - want);
    e.filling = (async () => {
      for (;;) {
        if (e.view !== v || !v.bare || !v.carry) return;
        const held = v.carry.heads.length;
        if (want >= held) return;
        let to = Math.max(want, held - STEP_TURNS);
        while (to > want && v.carry.heads[to].row_id === null) to--; // (a turn of the record alone: no row of its own)
        const row = v.carry.heads[to].row_id;
        if (row === null) return;
        e.reading = { from: want, done: Math.max(0, total - (held - want)), total };
        e.changed();
        const got = await v.extend(source, row);
        if (!got) return;
        await e.locked(async () => {
          v.takeExtended(got);
          try {
            v.turns(); // (passed over once now: the next view finds them made)
          } catch {
            // (made again at the next view: NeedsRefill read there)
          }
          this.#saveSoon(e);
          e.changed();
        });
      }
    })()
      .catch(() => {})
      .finally(() => {
        e.filling = null;
        e.reading = null;
        e.changed();
      });
    await e.filling;
  }

  /** What each turn held by its message alone among the view's latest (WINDOW) did, counted by the agent layer
   * (turn_counts): asked for once a view is made, apart; taken in in turn, the view drawn again with it. */
  #count(e: Entry): void {
    const v = e.view;
    if (e.countingTurns || !v?.bare) return;
    let want: { starts: number[]; end: number } | null;
    try {
      want = v.countsWanted(WINDOW);
    } catch {
      return; // (made again at the next view)
    }
    if (!want) return;
    const revision = v.historyRevision;
    e.countingTurns = readCounts(this.#agents, v, e.group, want)
      .then((got) =>
        e.locked(async () => {
          if (e.view !== v || v.historyRevision !== revision) return;
          v.takeCounts(got);
          this.#saveSoon(e);
          e.changed();
        }),
      )
      .catch(() => {})
      .finally(() => {
        e.countingTurns = null;
        if (e.view !== v || v.historyRevision !== revision) e.changed();
      });
  }

  /** The earlier turns read now, asked for: `#fill`'s, waited on. */
  async #filled(e: Entry): Promise<void> {
    this.#fill(e, true);
    await e.filling;
  }

  /** The earlier turns read: once a view of the latest was made (a first read's, its earlier turns by their messages
   * alone: unless only once asked, ChatsOptions' `earlier`), or `asked` (an earlier turn asked for -- a view read back
   * in its lighter form's, only then) -- read apart, the rest going on meanwhile, then taken in in turn. One read at a
   * time, for all who wait on it. */
  #fill(e: Entry, asked = false): void {
    const v = e.view;
    if (e.filling || !(v?.bare || v?.partial)) return;
    if (!asked && (this.#earlier === "asked" || !v.bare)) return;
    e.filling = v
      .earlier(this.source(e.agent, e.group))
      .then((got) =>
        e.locked(async () => {
          if (e.view !== v) return;
          v.takeEarlier(got);
          try {
            v.turns(); // (passed over once now, what is kept moved on: the next view finds them made)
          } catch {
            // (made again at the next view: NeedsRefill read there)
          }
          this.#saveSoon(e);
          e.changed();
        }),
      )
      .catch(() => {})
      .finally(() => (e.filling = null));
  }

  /** The time alone changes the view at `wake`: its watchers told then. */
  #wakeAt(e: Entry, wake: number | null, at: number): void {
    if (e.wakeTimer) clearTimeout(e.wakeTimer);
    e.wakeTimer = null;
    if (wake === null || wake === undefined || !e.watching) return;
    e.wakeTimer = setTimeout(() => e.changed(), Math.max(0, (wake - at) * 1000) + 5);
    e.wakeTimer.unref?.();
  }

  /** The agent's view at once and each time it changes (module doc): items ["view", view]. */
  async *watch(agent: string, group: string, visible = WINDOW): AsyncGenerator<[string, unknown]> {
    const e = this.#entry(agent, group);
    let wake: () => void = () => {};
    let dirty = true;
    const ring = () => {
      dirty = true;
      wake();
    };
    e.listeners.add(ring);
    e.watching++;
    try {
      await this.#asked(() => this.#open(e));
      let sent = "";
      for (;;) {
        if (!dirty) await new Promise<void>((ok) => (wake = ok));
        dirty = false;
        e.used = Date.now();
        const v = await this.#made(e, undefined, undefined, visible);
        const sig = JSON.stringify(v);
        if (sig !== sent) {
          sent = sig;
          yield ["view", v];
        }
      }
    } finally {
      e.listeners.delete(ring);
      e.watching--;
      e.used = Date.now();
    }
  }

  #idleOut(): void {
    const now = Date.now();
    for (const e of this.#entries.values()) if (!e.watching && e.opened && now - e.used > this.#idle) this.#close(e);
    const idle = [...this.#entries.values()].filter((e) => !e.opened && !e.watching).sort((a, b) => a.used - b.used);
    for (const e of idle.slice(0, Math.max(0, this.#entries.size - KEPT))) this.#entries.delete(e.key);
  }

  #close(e: Entry): void {
    for (const t of e.again) clearTimeout(t);
    e.again.clear();
    const [events, now] = [e.events, e.nowStream];
    e.events = e.nowStream = null; // (let go of first: none followed again as it ends)
    events?.close();
    now?.close();
    e.takeAhead();
    e.opened = null;
    if (e.view) void e.locked(() => this.#write(e));
  }

  /** Every stream closed, what is kept written. */
  async close(): Promise<void> {
    if (this.#sweep) clearInterval(this.#sweep);
    for (const e of this.#entries.values()) {
      if (e.saveTimer) clearTimeout(e.saveTimer);
      if (e.wakeTimer) clearTimeout(e.wakeTimer);
      this.#close(e);
      await e.locked(async () => {});
    }
  }
}
