// A turn's files and commands, and what an agent did to a file since a time, as the agent layer reads them (AgentAPI's
// turn_files and turn_file: lighthouse/agents/knowledge/history/turn_files.py, DESIGN.md "Step 36") -- by a filter of what
// ag's hook recorded, next to the data, not of every event of the turn read here -- of the turn Chat's view says (agent.ts's
// `filesPlan`: by its rows). Chat's backend's files panel (keep.ts's `files`, `fileLines`, `changes`) and the tests'
// driver (driver.ts) ask through it.
//
//   spanOf(plan, pick)       the turn `pick` (the plan's own: its turn picked) by its rows, as the agent layer takes it
//   fileChanges(ask, all, file, since, cwd)   what the agent did to the file since a time, of its turns' files
import fs from "node:fs";
import path from "node:path";
import type { Obj } from "./types.ts";

/** How many turns after a turn its calls' results are looked for, where they came after its end. */
export const LATE_TURNS = 2;

/** What turn's files are asked for (agent.ts's `filesPlan`): the turn picked, where each turn begins (its message's
 * row), the rows the context leaves out (events the harness took back). */
export interface FilesPlan {
  pick: number;
  starts: (number | null)[];
  leftOut: Set<number>;
}

/** A turn as the agent layer takes it (turn_files.py's Span): its message's row, and the options beside it. */
export interface TurnSpan {
  start: number;
  next?: number;
  floor?: number;
  late?: number;
  left_out?: number[];
}

/** The turn `pick` by its rows (module doc); null: it has none. */
export function spanOf(plan: FilesPlan, pick: number = plan.pick): TurnSpan | null {
  const at = (k: number): number | null => (k >= 0 && k < plan.starts.length ? plan.starts[k] : null);
  const start = at(pick);
  if (start === null) return null;
  const next = at(pick + 1),
    floor = at(pick - 1),
    late = at(pick + 1 + LATE_TURNS);
  return {
    start,
    ...(next !== null ? { next } : {}),
    ...(floor !== null ? { floor } : {}),
    ...(late !== null ? { late } : {}),
    ...(plan.leftOut.size ? { left_out: [...plan.leftOut].sort((a, b) => a - b) } : {}),
  };
}

/** A turn's span without its start, which is a separate argument to the agent layer. */
export function turnFileOptions(span: TurnSpan, group: string, cwd: string) {
  const options: Partial<TurnSpan> = { ...span };
  delete options.start;
  return { ...options, cwd, group };
}

/** A path followed through its links, as Python's os.path.realpath: the part that exists resolved, the rest as given. */
function real(p: string): string {
  const abs = path.resolve(p);
  for (let at = abs, rest = ""; ;) {
    try {
      return path.join(fs.realpathSync(at), rest);
    } catch {
      const up = path.dirname(at);
      if (up === at) return abs;
      rest = path.join(path.basename(at), rest);
      at = up;
    }
  }
}
const CHANGED = new Set(["edit", "write", "delete"]);

/** One file of a turn's files, by its path as given or followed through links: {path, sources} -- null, none. */
export type FileOfTurn = (span: TurnSpan, file: string) => Promise<{ sources?: Obj[] | null } | null>;

/** What the agent did to the file `file` since `since` (seconds; files.py's `changes`), of its turns (`all`: the plan
 * of its latest and the turns): the calls that wrote, edited or deleted it since then, the oldest first, each a source
 * of a turn's files with its turn's `turn` (n) and `asked` (what the user asked in it). The file is the same by its
 * path as given or followed through links (/tmp, /private/tmp). */
export async function fileChanges(
  fileOf: FileOfTurn,
  all: { plan: FilesPlan | null; turns: Obj[] },
  file: string,
  since: number,
): Promise<Obj[]> {
  const out: Obj[] = [];
  if (!all.plan) return out;
  const names = [...new Set([path.resolve(file), real(file)])];
  for (const [n, t] of all.turns.entries()) {
    if (((t.end as number) || (t.at as number) || 0) < since) continue; // over before then
    const span = spanOf(all.plan, n);
    if (!span) continue;
    for (const name of names) {
      const got = await fileOf(span, name);
      if (!got?.sources) continue;
      for (const src of got.sources)
        if ((src.kinds as string[]).some((k) => CHANGED.has(k)) && ((src.at as number) || 0) >= since)
          out.push({ ...src, turn: t.n, asked: t.text });
      break; // (by one of its names: the same calls)
    }
  }
  return out;
}
