// What Chat's backend keeps of an agent on disk, made lighter (agent.ts's `toJSON`, `fromJSON`: `keptOf`, `restore`);
// the FORMAT it was written in; views of another set aside, and let go of.
import fs from "node:fs";
import path from "node:path";
import type { AgentView } from "./agent.ts";
import { WINDOW } from "./chat.ts";
import type { Carry, Ev, Head } from "./heads.ts";
import type { Reply } from "./kinds.ts";
import type { Fact, UserMessage } from "./store.ts";
import type { Obj, Page } from "./types.ts";
import { carriesNothing } from "./bare.ts";

/** What of an agent's view is kept on disk (its FORMAT beside it: agent.ts's `toJSON`): its cursor, its records, user's
 * messages and reads, its conversation's events from its carry on, the carry made lighter (`lighter`), and the rest of
 * what it read. */
export function keptOf(v: AgentView): Obj {
  const s = v.store;
  return {
    agent: v.agent,
    sourceId: v.sourceId,
    next: v.next,
    readsNext: v.readsNext,
    newest: v.newest,
    lastConv: v.lastConv,
    opened: v.opened,
    facts: Object.fromEntries(s.facts),
    users: s.users,
    reads: [s.readIds, s.readAts, s.readRows],
    withdrawn: s.withdrawn,
    capped: s.capped,
    conv: v.conv,
    carry: lighter(v.carry),
    others: v.others,
    replies: v.replies,
    tests: [...v.tests],
    revisionCounts: [...v.counts],
    indexed: [...v.indexed],
    digested: v.digested,
  };
}

/** What `keptOf` wrote, read back into `v` (agent.ts's `fromJSON`, of its FORMAT). */
export function restore(v: AgentView, o: Obj): void {
  v.sourceId = typeof o.sourceId === "string" ? o.sourceId : null;
  v.next = o.next as number;
  v.readsNext = o.readsNext as number;
  v.newest = o.newest as number;
  v.lastConv = o.lastConv as number;
  v.opened = !!o.opened;
  for (const [k, list] of Object.entries((o.facts as Obj) || {})) v.store.facts.set(k, list as Fact[]);
  for (const u of (o.users as UserMessage[]) || []) v.store.addUser(u);
  const [ids, ats, rows] = (o.reads as [number[], (number | null)[], (number | null)[]]) || [[], [], []];
  v.store.readIds = ids;
  v.store.readAts = ats;
  v.store.readRows = rows;
  v.store.withdrawn = (o.withdrawn as Page["withdrawn"]) || [];
  v.store.capped = (o.capped as Record<string, number> | null) ?? null;
  v.conv = (o.conv as Ev[]) || [];
  v.carry = (o.carry as Carry) || null;
  if (carriesNothing(v.carry, v.conv, v.store.users)) v.carry = null;
  v.others = (o.others as number[]) || [];
  v.replies = (o.replies as Reply[]) || [];
  for (const id of (o.tests as string[]) || []) v.tests.add(id);
  for (const [row, c] of (o.revisionCounts as [number, { calls: number; replied: boolean }][]) || [])
    v.counts.set(row, c);
  v.indexed = new Map((o.indexed as [number, { before: number; head: Head }][]) || []);
  v.digested = !!o.digested;
}

/** What of a head its lighter form on disk keeps (`toJSON`): its message, what came with it, and when it ended. */
const BARE_HEAD = ["n", "row_id", "at", "text", "kind", "more", "end", "stopped", "sender"];

/** What is kept is lighter on disk (`toJSON`): of the earlier turns carried, all but the latest WINDOW hold their
 * messages alone (BARE_HEAD), as a first read's bare carry does -- most of a long session's kept bytes are its earlier
 * turns' replies -- and are read again from the events once the view is made (keep.ts's `fill`). */
export function lighter(carry: Carry | null): Carry | null {
  if (!carry || carry.bare) return carry;
  const k = Math.max(carry.bareBefore ?? 0, carry.heads.length - WINDOW);
  if (k <= 0) return carry;
  const heads = carry.heads.map((h, n) => {
    if (n >= k) return h;
    const out: Record<string, unknown> = {
      replies: [],
      now: null,
      last: null,
      calls: h.calls,
      bare: true,
      replied: !!(h.replied || h.replies.length),
    };
    for (const key of BARE_HEAD) if (key in h) out[key] = (h as Record<string, unknown>)[key];
    if (!("more" in out)) out.more = [];
    return out as Head;
  });
  return { ...carry, heads, bareBefore: k };
}

/** Load a cached view and set it aside when it cannot be restored. */
export function readKept<T>(file: string, restoreView: (saved: Obj) => T | null): T | null {
  try {
    const view = restoreView(JSON.parse(fs.readFileSync(file, "utf8")));
    if (view) return view;
    setAside(file);
  } catch {
    // Only a cache. A missing or unreadable file is rebuilt.
  }
  return null;
}

/** Write the cached view atomically. True if it added a new file, for trimming. */
export function writeKept(file: string, view: Obj): boolean {
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    const part = `${file}.${process.pid}.tmp`;
    const fresh = !fs.existsSync(file);
    fs.writeFileSync(part, JSON.stringify(view));
    fs.renameSync(part, file);
    return fresh;
  } catch {
    return false;
  }
}

/** The FORMAT a view kept on disk was written in (its first key, as `toJSON` writes it): null, none readable. */
export function keptFormat(file: string): number | null {
  try {
    const fd = fs.openSync(file, "r");
    try {
      const head = Buffer.alloc(32);
      const n = fs.readSync(fd, head, 0, head.length, 0);
      const m = /^\{"format":(\d+)[,}]/.exec(head.toString("utf8", 0, n));
      return m ? Number(m[1]) : null;
    } finally {
      fs.closeSync(fd);
    }
  } catch {
    return null;
  }
}

/** A view kept on disk in another FORMAT (one written before it changed) set aside beside it, not let go of: as
 * <agent>.v<its FORMAT>.json -- what a version that reads it again (a rollback) puts back, and none trims (`trimKept`);
 * removed by a later start (`dropSetAside`). */
export function setAside(file: string): void {
  const format = keptFormat(file);
  if (format === null || !file.endsWith(".json")) return;
  try {
    fs.renameSync(file, `${file.slice(0, -".json".length)}.v${format}.json`);
  } catch {
    // (none there, or the folder not writable: it is written over in its place, as before)
  }
}

/** A view set aside (`setAside`): <agent>.v<FORMAT>.json. */
export const SET_ASIDE = /\.v\d+\.json$/;

/** The views set aside under `root` (<group>/<agent>.v<FORMAT>.json: `setAside`) of a FORMAT before `format` removed --
 * caches, rebuilt as asked (step 36's D: kept until then for a rollback to read): how many. */
export function dropSetAside(root: string, format: number): number {
  let n = 0;
  try {
    for (const g of fs.readdirSync(root, { withFileTypes: true }))
      if (g.isDirectory())
        for (const f of fs.readdirSync(`${root}/${g.name}`)) {
          const was = /\.v(\d+)\.json$/.exec(f);
          if (was && Number(was[1]) < format) {
            fs.rmSync(`${root}/${g.name}/${f}`, { force: true });
            n++;
          }
        }
  } catch {
    // (none kept yet)
  }
  return n;
}

/** Of the views kept on disk under `root` (<group>/<agent>.json), all but the `most` latest written let go of -- none
 * set aside (`setAside`). */
export function trimKept(root: string, most: number): void {
  const files: [string, number][] = [];
  for (const g of fs.readdirSync(root, { withFileTypes: true }))
    if (g.isDirectory())
      for (const f of fs.readdirSync(`${root}/${g.name}`))
        if (f.endsWith(".json") && !SET_ASIDE.test(f)) {
          const p = `${root}/${g.name}/${f}`;
          files.push([p, fs.statSync(p).mtimeMs]);
        }
  files.sort((a, b) => a[1] - b[1]);
  for (const [p] of files.slice(0, Math.max(0, files.length - most))) fs.rmSync(p, { force: true });
}
