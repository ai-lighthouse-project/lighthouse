import type { AgentView } from "./agent.ts";
import { eventsBetween } from "./history-range.ts";
import type { Source, Page } from "./types.ts";

/** Re-read a previously consumed slot or program after a new record changes its association. */
export async function refreshProgramRows(v: AgentView, source: Source, page: Page, cursor: number) {
  const changed = new Set<number>();
  for (const e of page.events) {
    const rows = e.properties?.program_rows;
    if (Array.isArray(rows))
      for (const row of rows) {
        if (typeof row === "number" && row > 0 && row <= cursor) changed.add(row);
      }
  }
  if (!changed.size) return false;
  const floor = v.carry?.row ?? 1;
  if (v.carry && !v.carry.bare && [...changed].some((row) => row < floor)) {
    await v.drawn(source);
    return true;
  }
  const rows = [...changed].filter((row) => row >= floor).sort((a, b) => a - b);
  const replacements = [];
  for (let i = 0; i < rows.length; i++) {
    const first = rows[i];
    while (rows[i + 1] === rows[i] + 1) i++;
    replacements.push(...(await eventsBetween(source, v, rows[i] + 1, first)));
  }
  v.conv = [...v.conv.filter((e) => !changed.has(e.row!)), ...replacements].sort((a, b) => a.row! - b.row!);
  return false;
}
