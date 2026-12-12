import type { Ev } from "./heads.ts";
import { lean } from "./lean.ts";
import { isRecord, SKIP_FIRST } from "./kinds.ts";
import { FACT_TYPES, type Fact } from "./store.ts";
import type { Event, Obj, Source } from "./types.ts";

export const LIMIT = 5000;
/** The records a page sends whole (AgentAPI's events `uncut`): those the view keeps, read whole except turn_stopped,
 * whose error the reader clips itself. */
export const UNCUT = FACT_TYPES.filter((t) => t !== "turn_stopped");
export const MOST = 20000;
export function isProgramEvent(e: Event): boolean {
  return !!e.parts.length && (e.type === "exec_started" || e.type === "exec_call" || e.type === "exec_ended");
}

export function orderedEvents(evs: Ev[]): Ev[] {
  if (evs.some((e) => e.type === "exec_started")) {
    const parents = new Set(evs.flatMap((e) => e.parts.flatMap((p) => (p.parent ? [p.parent] : []))));
    evs = evs
      .map((e) => ({ ...e, parts: e.parts.filter((p) => !p.id || !parents.has(p.id)) }))
      .sort((a, b) => (a.row ?? a.sourceRow ?? 0) - (b.row ?? b.sourceRow ?? 0));
  }
  return evs;
}

/** What is kept no longer holds: the session's events are to be read again from its start (`refill`). */
export class NeedsRefill extends Error {}

export function sameSource(expected: string | null, source?: string | null): void {
  if (expected !== (source ?? null)) throw new NeedsRefill("the history source changed");
}

/** The conversation's events of the rows before `before`, as the passes read them. */
export async function eventsBetween(
  source: Source,
  seen: { others: number[]; tests: Set<string>; sourceId: string | null },
  before: number,
  from = 1,
): Promise<Ev[]> {
  const evs: Ev[] = [];
  for (let after = from - 1; ;) {
    const page = await source.events({ after, before, skip: SKIP_FIRST, limit: LIMIT });
    sameSource(seen.sourceId, page.source);
    for (const e of page.events) if (!isRecord(e.type) || isProgramEvent(e)) evs.push(await lean(e, source, seen));
    if (!page.more) break;
    after = page.next;
  }
  return evs;
}

/** Its messages to other actors from row `from` to before `before` read whole, where its records were read with
 * their words digests (`digested`): the turns read whole there draw them (pass-input.ts's `sentOf`). */
export async function sendsBetween(
  source: Source,
  view: { digested: boolean; sourceId: string | null },
  from: number,
  before: number,
): Promise<Fact[]> {
  if (!view.digested) return [];
  const out: Fact[] = [];
  for (let after = from - 1; ;) {
    const page = await source.events({ after, before, types: ["actor_message"], limit: MOST, uncut: UNCUT });
    sameSource(view.sourceId, page.source);
    for (const e of page.events) {
      const read = e.properties?.read_id;
      const payload = (e.payload && typeof e.payload === "object" ? e.payload : {}) as Obj;
      out.push({ row: e.row, type: e.type, at: e.at, payload, read: typeof read === "number" ? read : null });
    }
    if (!page.more) break;
    after = page.next;
  }
  return out;
}
