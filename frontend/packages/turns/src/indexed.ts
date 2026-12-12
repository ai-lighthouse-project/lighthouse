import { type Ev, type Head, pass } from "./heads.ts";
import { orderedEvents } from "./history-range.ts";
import { contextOf, keptBy, sentOf } from "./pass-input.ts";
import type { Page } from "./types.ts";
import type { Store } from "./store.ts";

/** Plain text and thinking appended to the live tail cannot change a closed turn. A read,
 * withdrawal, or other event may supply information used to project an earlier turn. */
export function changesHistory(page: Page, cursor: number, withdrawn: Page["withdrawn"]): boolean {
  return (
    page.reads.length > 0 ||
    JSON.stringify(page.withdrawn) !== JSON.stringify(withdrawn) ||
    page.events.some((e) => {
      if (e.row <= cursor) return true;
      switch (e.type) {
        case "model_call":
        case "reply_end":
          return false;
        case "agent_message":
        case "agent_reasoning":
        case "reply_part":
          return e.parts.some((p) => p.kind !== "text" && p.kind !== "thinking");
        default:
          return true;
      }
    })
  );
}

/** Reduce a completed turn with both boundaries known. Cross-turn references require the replay pass. */
export function indexedHead(
  store: Store,
  turns: Head[],
  n: number,
  row: number,
  before: number,
  events: Ev[],
): Head | null {
  const ctx = contextOf(store);
  const kept = keptBy(ctx.leftOut);
  const evs = events.filter((e) => kept(e.row, e.type));
  if (
    evs.some((e) =>
      e.parts.some(
        (p) =>
          p.spawned ||
          p.waited?.length ||
          p.loaded_by ||
          p.said?.kind === "agent_report" ||
          p.said?.kind === "peer_message",
      ),
    )
  )
    return null;
  const sent = sentOf(store, row).filter(([r]) => r < before);
  const stops = ctx.stops.filter((s) => turns.findLast((t) => (t.at ?? 0) <= s.at)?.row_id === row);
  const projected = pass({ ...ctx, sent, stops }, orderedEvents(evs), null, true, n > 0).turns;
  if (projected.length !== 1 || projected[0].row_id !== row) return null;
  projected[0].n = n;
  return projected[0];
}
