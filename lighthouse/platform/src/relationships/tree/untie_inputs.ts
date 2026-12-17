// What the untie (untie.ts) is done with, from the agent layer's home (AgentAPI's `home_agents`) and the platform's own
// records: each group's MEMBERS -- its actors, by their channel and the id they were started under, and its app
// windows, "app:<instance id>" -- and the groups the list hides now for being QUIET, as the page's week rule had them
// (@lighthouse/ui home/groups.ts's `isHidden`): no hidden mark of the reader's, nothing for a week -- no actor's work
// (`last`), no change of what it holds (`changed`) -- and no actor of it saved. Their folders are made hidden, so
// nothing the list hid shows again once it is folders.
import { type Members, type Member, said } from "./untie.ts";
import { groupNode, type Snapshot } from "./nodes.ts";
import type { Kept } from "./storage.ts";
import type { Agents } from "../agent_calls.ts";

type Row = Record<string, unknown>;

/** a week, in seconds: the page's STALE_SECONDS */
export const QUIET_SECONDS = 7 * 86400;

export function untieInputs(
  home: Row,
  o: {
    raw: Snapshot;
    saved: Record<string, Record<string, unknown>>;
    /** {instance id: its group} of the apps' instances known */
    apps: ReadonlyMap<string, string>;
    /** now, in seconds */
    now: number;
  },
): { members: Members; quiet: Set<string> } {
  const members = new Map<string, Member[]>();
  const quiet = new Set<string>();
  for (const g of (home.gatherers ?? []) as Row[]) {
    const name = String(g.name || "");
    if (!name) continue;
    const list: Member[] = [];
    let saved = false;
    const marks = o.saved[name] ?? {};
    for (const a of (g.agents ?? []) as Row[]) {
      const s = (a.session ?? {}) as Row;
      const keys = [String(a.channel), ...(s.started_as ? [String(s.started_as)] : [])].filter((k) => k);
      if (keys.length) list.push(keys);
      if (keys.some((k) => k in marks)) saved = true;
    }
    members.set(name, list);
    const node = o.raw.nodes.get(groupNode(name));
    if (node?.hidden || name.startsWith("self:")) continue;
    const last = Number(g.last || 0);
    const changed = Math.max(Number(g.changed || 0), Number(node?.changed || 0));
    if (last && o.now - Math.max(last, changed) > QUIET_SECONDS && !saved) quiet.add(name);
  }
  for (const [id, g] of o.apps) members.get(g)?.push([`app:${id}`]); // (a window of no group of the home's: none)
  return { members, quiet };
}

/** What relationships.ts hands the untie at the start. */
export type AtStart = {
  kept: Kept;
  agents: Agents;
  startGroup: () => Promise<string>;
  instances: { instancesOf(group: string): Promise<unknown>; groups(): Map<string, string> };
  marks: { saved(): unknown };
  ring(): void;
};

/** The untie (untie.ts), where the list is kept as before it: tried as the platform starts, while the agent service
 * comes up (`tries`, `wait` ms apart). Its members and start group read (`know`), then done in one transaction, the
 * file copied first (nodes.ts's `untie`). Failed: the list kept as it was -- read untied all the same, changing it
 * refused -- why said, and tried again at the next start. -> whether it is done. */
export async function untieAtStart(
  r: AtStart & { now?: () => number },
  say: (line: string) => void,
  tries = 60,
  wait = 1000,
): Promise<boolean> {
  const nodes = r.kept.nodes;
  for (let i = 0; i < tries; i++) {
    if (!nodes.tied()) return true;
    try {
      await knowNow(r);
    } catch (err) {
      if (i === tries - 1) {
        nodes.failed =
          err instanceof Unread
            ? (err as Error).message
            : `the agent service did not answer: ${(err as Error).message}`;
        say(`platform: the list not made plain folders yet (${nodes.failed}); it is tried again at the next start`);
        r.ring(); // (every page told: its list says why, the home's `list_update`)
        return false;
      }
      await new Promise((ok) => setTimeout(ok, wait));
      continue;
    }
    try {
      const u = nodes.untie();
      if (u) say(`platform: the list made plain folders, each group's box a folder: ${said(u) || "no group's"}`);
      r.ring();
      return true;
    } catch (err) {
      nodes.failed = (err as Error).message;
      say(`platform: the list not made plain folders (${nodes.failed}): kept as it was; tried again at the next start`);
      r.ring();
      return false;
    }
  }
  return !nodes.tied();
}

/** A group the agent service could not read whole: the untie waits (`knowNow`). */
class Unread extends Error {}

/** What the untie is done with, read now and handed to the tree (nodes.ts's `know`). Error: the agent service not
 * answering, or not reading every group whole (Unread) -- a group it could not read (its `error`: its log busy, say)
 * is listed with no actors and no `last`, so its members with no row would not be filed in its folder, nor a quiet one
 * hidden: the untie waits, as for an agent service not answering, rather than be done on part of the home. What was
 * read is known all the same (`complete` false), so the list reads as well as it can meanwhile. */
async function knowNow(r: AtStart & { now?: () => number }): Promise<void> {
  const home = await r.agents.homeAgents();
  const told = new Set((process.env.LIGHTHOUSE_UNTIE_UNREADABLE || "").split(",").filter((g) => g)); // (rehearsal only)
  const all = ((home.gatherers ?? []) as Row[]).map((g) =>
    told.has(String(g.name)) ? { ...g, agents: [], last: null, error: "LIGHTHOUSE_UNTIE_UNREADABLE" } : g,
  );
  const unread = all.filter((g) => g.error);
  const start = await r.startGroup();
  for (const g of all)
    try {
      await r.instances.instancesOf(String(g.name));
    } catch {
      continue; // (one group's records unreadable: its windows, where they are filed)
    }
  const { members, quiet } = untieInputs(
    { ...home, gatherers: all.filter((g) => !g.error) },
    {
      raw: r.kept.nodes.kept(),
      saved: r.marks.saved() as Record<string, Record<string, unknown>>,
      apps: r.instances.groups(),
      now: (r.now ?? (() => Date.now() / 1000))(),
    },
  );
  r.kept.nodes.know(members, start, quiet, !unread.length);
  if (unread.length)
    throw new Unread(
      `Lighthouse could not read the group${unread.length === 1 ? "" : "s"} ` +
        `${unread.map((g) => String(g.name)).join(", ")} (${String(unread[0].error)})`,
    );
}
