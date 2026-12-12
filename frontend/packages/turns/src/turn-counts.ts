import type { AgentView } from "./agent.ts";
import { bareTo, countsWanted, usersOf } from "./bare.ts";
import { contextOf } from "./pass-input.ts";
import { turnStarts } from "./heads.ts";
import type { Agents, Obj, Page, Source } from "./types.ts";

export async function readCounts(agents: Agents, v: AgentView, group: string, want: { starts: number[]; end: number }) {
  const ask = { group, end: want.end, left_out: [...contextOf(v.store).leftOut].sort((a, b) => a - b) };
  const got = (await agents.turnCounts(v.agent, want.starts, ask)) as Obj;
  return (got?.counts as { row: number; calls: number; replied: boolean }[]) || [];
}

export async function countRange(agents: Agents, v: AgentView, group: string, from: number, to: number) {
  if (!v.carry?.bare) return;
  const want = countsWanted(v.carry, Math.max(0, from), Math.max(0, to), v.counts);
  if (want) v.takeCounts(await readCounts(agents, v, group, want));
}

/** New tail rows lie outside every counted interval. Revisit earlier counts for a withdrawal,
 * replayed row, or program record that could supply an earlier result. A late delivery can
 * also relabel an earlier opening, moving the end of the preceding interval. */
export async function refreshCounts(v: AgentView, source: Source, page: Page, cursor: number) {
  const carry = v.carry;
  if (!carry?.bare) {
    v.counts.clear();
    return;
  }
  const leftOut = page.withdrawn.length
    ? [...contextOf(v.store).leftOut].filter((r) => r <= carry.row).sort((a, b) => a - b)
    : [];
  const filterChanged = leftOut.length !== carry.leftOut.length || leftOut.some((r, i) => r !== carry.leftOut[i]);
  const replayed = page.events.some((e) => e.row <= cursor);
  if (filterChanged || replayed || page.events.some((e) => e.type.startsWith("exec_") || e.properties?.program_rows))
    v.counts.clear();
  carry.leftOut = leftOut;
  if (!filterChanged && !replayed && !page.events.some((e) => e.type === "delivered")) return;

  const users = usersOf(v.store);
  const starts = turnStarts(users, [], false).starts.filter((s) => s.row !== null && s.row <= carry.row);
  if (v.store.userAt.has(carry.row) && starts.at(-1)?.row !== carry.row) {
    // The first turn held in full joined an earlier one. Materialize the newly joined interval.
    v.counts.clear();
    const previous = starts.at(-1)?.row;
    if (previous != null) v.takeExtended(await v.extend(source, previous));
    else await v.refill(source);
    return;
  }
  const prefix = starts.filter((s) => s.row !== carry.row);
  if (prefix.length === carry.heads.length && prefix.every((s, k) => s.row === carry.heads[k].row_id)) return;
  v.counts.clear();
  v.carry = bareTo(v.store, v.conv, carry.row, false, users).carry;
}
