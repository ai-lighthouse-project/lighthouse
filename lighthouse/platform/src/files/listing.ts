// A folder's listing as an editor app shows it (livedocs.py's `listing`, its file part): its entries -- folders first,
// then files, by name -- each with its size and time, and the actors that changed it lately (AgentAPI's `writers`).
// The fields a file's live document gave -- the pages editing it, its unsaved changes, its conflicts, the actors'
// proposals waiting in it and whose changes wait -- are the editor app's own since its live documents are
// (lighthouse-fileedit's): here none, kept in the answer for the apps' protocol 1.x, which only adds to an answer.
import fs from "node:fs";
import path from "node:path";
import type { AgentCalls } from "../interfaces/services.ts";
import { compareKeys } from "../shared/order.ts";
import { withAgent } from "../shared/agent_named.ts";
import { FileRefused, fileError, homeFolder, mtimeOf, userName } from "./paths.ts";
import { MAX_ENTRIES, resolve, SKIPPED, TEMP } from "./reads.ts";

export const RECENT = 1800.0; // seconds an actor's change to a file counts in a listing's `writers`

/** An agent that changed a file lately (AgentAPI's Writer). */
export interface Writer {
  gatherer: string;
  channel: string;
  at: number;
  how: string;
}

/** Writers, each actor's latest kept, the latest first. */
function latest(found: Writer[]): Writer[] {
  const kept = new Map<string, Writer>();
  for (const w of found) {
    const key = JSON.stringify([w.gatherer, w.channel]);
    const had = kept.get(key);
    if (!had || w.at > had.at) kept.set(key, w);
  }
  return [...kept.values()]
    .map((w, i) => ({ w, i }))
    .sort((p, q) => q.w.at - p.w.at || p.i - q.i)
    .map((p) => p.w);
}

/** A directory's entries on this machine's disk, without their writers (32.4c: read on the instance's machine, its
 * writers added where the agent service is): its real path, its entries, whether there are more, whose they are. */
export interface Entries {
  real: string;
  entries: Record<string, unknown>[];
  more: boolean;
  user: string;
  home: string;
}

/** The directory's entries (module doc), the actors that changed each since `since` (none without agents; no
 * `since`: in the last RECENT seconds) -- a folder's, of the files in it, all the way down. */
export async function listing(
  directory: string,
  root: string,
  since: number | null,
  agents: AgentCalls | null,
  now: () => number,
): Promise<Record<string, unknown>> {
  return withWriters(directory, entriesOf(directory, root), since, agents, now);
}

/** Directory `directory`'s entries on this machine's disk, held under `root` (module doc), without writers. */
export function entriesOf(directory: string, root: string): Entries {
  const real = resolve(directory, root);
  const entries: Record<string, unknown>[] = [];
  let more = false;
  let found: fs.Dirent[];
  try {
    found = fs.readdirSync(real, { withFileTypes: true });
  } catch (err) {
    const code = (err as NodeJS.ErrnoException).code;
    if (code === "ENOENT" || code === "ENOTDIR") throw new FileRefused(`${directory} is not a directory`);
    if (code === "EACCES" || code === "EPERM") throw new FileRefused(`no permission to read ${directory}`);
    throw fileError(err, real);
  }
  for (const entry of found) {
    if (SKIPPED.has(entry.name) || entry.name.endsWith(TEMP)) continue;
    if (entries.length >= MAX_ENTRIES) {
      more = true;
      break;
    }
    const p = real === "/" ? `/${entry.name}` : `${real}/${entry.name}`;
    let st: fs.BigIntStats;
    try {
      st = fs.statSync(p, { bigint: true });
    } catch {
      continue; // a link to nothing
    }
    entries.push({
      name: entry.name,
      dir: st.isDirectory(),
      size: Number(st.size),
      mtime: mtimeOf(st),
      pages: 0, // (the editor app's: its live documents)
      dirty: false,
      conflicts: 0,
      proposed: 0,
      pending: 0,
    });
  }
  return { real, entries, more, user: userName(), home: homeFolder() };
}

/** `got`'s entries (entriesOf's: here, or on the instance's machine), each with the actors that changed it since
 * `since`, from the agent service by their paths -- nothing of it sent where they were read -- and sorted: the
 * listing (module doc). */
export async function withWriters(
  directory: string,
  got: Entries,
  since: number | null,
  agents: AgentCalls | null,
  now: () => number,
): Promise<Record<string, unknown>> {
  const { real, entries, more } = got;
  const byEntry = new Map<string, Writer[]>(); // by entry: its own writers, or those of what is in it
  const changed: Record<string, Writer[]> = agents
    ? ((await agents.call("writers", {
        directories: [real, path.resolve(directory)],
        since: since === null ? now() - RECENT : since,
      })) as Record<string, Writer[]>)
    : {};
  for (const [rel, ws] of Object.entries(changed)) {
    const top = rel.split("/")[0];
    const list = byEntry.get(top) ?? [];
    list.push(...ws);
    byEntry.set(top, list);
  }
  for (const e of entries) {
    e.writers = latest(byEntry.get(e.name as string) ?? []).map((w) => withAgent({ ...w }));
    e.waiting = []; // (the editor app's: whose changes wait in its live documents)
  }
  const sorted = entries
    .map((e) => ({ e, k: [!e.dir, (e.name as string).toLowerCase()] }))
    .sort((p, q) => compareKeys(p.k, q.k))
    .map((p) => p.e);
  return { dir: directory, entries: sorted, more, now: now(), user: got.user, home: got.home };
}
