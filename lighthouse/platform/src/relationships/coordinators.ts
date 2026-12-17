// The coordinator agents over the list's folders (application_layer/server/folders/coordinators.py, the design
// "Coordinator agents over folders"): which one is over which folder (titles.ts's CoordinatorOver), starting one,
// and what the agent layer is told of each: its SCOPE (tree.ts's `scope`), set through
// AgentAPI (`set_scope`) -- after every change of the folders and groups (`follow`), and all of them at the
// platform's start (`followAtStart`), so they never drift.
//
//     start(node, cwd, harness)       the coordinator over a folder ("folder:<id>") or the root ("all"),
//                                     started if it has none; old group references resolve to folders first.
//                                     A folder coordinator starts in the folder's group setting; one over the
//                                     root starts on its own, run under a group (AgentAPI's `start`, role
//                                     COORDINATOR, `alone`) -- then its node kept and its scope set
//     follow()                        every coordinator agent's scope worked out from the tree now, and those that
//                                     changed set (a repeat changes nothing; what the agent layer has asked of it
//                                     once, then kept as they are set); one whose node is gone (its folder deleted)
//                                     closed, once a platform's run -- it is over nothing now, and no message goes to it
//                                     -- but a lead (leads.ts: an actor made the coordinator agent of its subagents'
//                                     folder), which goes on with its own task, made ordinary again there
//     withOver(row)                   a session's row as the page reads it: its node beside it (`over`)
import { randomUUID } from "node:crypto";
import { compare, sortedBy } from "../shared/order.ts";
import type { Agents, Row, StartSpec } from "./agent_calls.ts";
import { agentError, Refused } from "./errors.ts";
import { Lock } from "./lock.ts";
import type { CoordinatorOver, Titles } from "./titles.ts";
import type { Snapshot } from "./tree/nodes.ts";
import { ALL, ALONE, GROUP, groupNode, kind, nodeOf, sameScope, type Scope, Tree } from "./tree/walk.ts";

export const COORDINATOR = "coordinator";
export const START_TRIES = 60; // at the platform's start: tries to set every scope, while the agent side comes up
export const START_WAIT = 1.0; // seconds between them

export class Coordinators {
  private starting = new Lock();
  /** one `follow` at a time: the tree read and the scopes set from it together, so the last tree read is the one whose
   * scopes stay (a folder change's, a start's, the start of the platform's) -- never an older read's set after a
   * newer one's (`known` keeps it) */
  private following = new Lock();
  /** the coordinator agents closed for a node gone, by this platform's run */
  private closed = new Set<string>();
  /** {coordinator: its scope as the agent layer has it}: read once (AgentAPI's `scopes`), then kept as this platform
   * sets them -- it alone sets them */
  private known: Map<string, Scope> | null = null;

  /** (step 26) the leads (leads.ts): coordinator agents made so while they ran, over their subagents' folder -- one
   * whose folder is gone is not closed here, but made ordinary again by leads.ts */
  leads: () => ReadonlySet<string> = () => new Set();

  private agents: Agents;

  private read: () => Snapshot;

  private titles: Titles;

  private over: CoordinatorOver;

  /** the home's start group (the list's top's): what a folder with no group setting starts in */
  private startGroup: () => Promise<string>;
  private migratedFolders: () => ReadonlyMap<string, string>;

  constructor(
    agents: Agents,
    read: () => Snapshot,
    titles: Titles,
    over: CoordinatorOver,
    startGroup: () => Promise<string>,
    migratedFolders: () => ReadonlyMap<string, string>,
  ) {
    this.agents = agents;
    this.read = read;
    this.titles = titles;
    this.over = over;
    this.startGroup = startGroup;
    this.migratedFolders = migratedFolders;
  }

  /** The list's tree, read now, with the groups' titles the reader gave. */
  async tree(): Promise<Tree> {
    return new Tree(this.read(), await this.agents.groupNames(), this.titles.stored(), false);
  }

  /** The coordinator agents among the sessions `rows`, the first made first. */
  static crews(rows: Row[]): Row[] {
    return sortedBy(
      rows.filter((r) => r.role === COORDINATOR),
      (r) => [String(r.created_at || "")],
    );
  }

  /** Resolve an old group reference through the folder created for it by the untie, or its unique topmost folder
   * with that group setting. A group without a matching folder needs an explicit choice. */
  private groupFolder(t: Tree, group: string, migrated: ReadonlyMap<string, string>): string | null {
    const former = migrated.get(group);
    if (former && t.path(former) !== null) return former;
    const folders = [...t.s.nodes.values()].filter((n) => n.kind === "folder" && n.grp === group);
    const top = folders.filter((n) => !folders.some((parent) => parent !== n && t.path(n.id)?.includes(parent.id)));
    return top.length === 1 ? top[0].id : null;
  }

  private folder(t: Tree, ref: string, migrated: ReadonlyMap<string, string>): string | null {
    if (ref === ALL) return ALL;
    if (kind(ref) === "group") return this.groupFolder(t, ref.slice(GROUP.length), migrated);
    return t.folderOf(ref);
  }

  /** Resolve once for all rows. Prefer the stored folder while a legacy duplicate awaits approval. */
  private byNode(rows: Row[], t: Tree, overs: Record<string, string>): Map<string, Row[]> {
    const migrated = this.migratedFolders();
    const out = new Map<string, Row[]>();
    for (const r of Coordinators.crews(rows)) {
      const ref = nodeOf(r, overs);
      const n = this.folder(t, ref, migrated);
      if (n === null) continue;
      const same = out.get(n) ?? [];
      same.push(r);
      out.set(n, same);
    }
    return out;
  }

  /** Convert each unambiguous row once. Preserve legacy scopes pending approval wherever two rows resolve to
   * the same folder or no folder can be resolved. */
  private migrate(rows: Row[], t: Tree, overs: Record<string, string>): void {
    for (const [folder, same] of this.byNode(rows, t, overs)) {
      if (same.length !== 1) continue;
      const id = String(same[0].session_id);
      if (overs[id] === folder) continue;
      if (this.over.setOver(id, folder)) overs[id] = folder;
    }
  }

  /** A session's row with the node its coordinator agent is over (null: a legacy group coordinator or an ordinary actor). */
  withOver(row: Row, overs?: Record<string, string>): Row {
    const o = overs ?? this.over.overs();
    return { ...row, over: o[String(row.session_id || "")] ?? null };
  }

  /** The coordinator agent over `node` (module doc), started if it has none -> its session (`withOver`). Refused: an
   * actor on its own (choose a folder instead), a node not there; or the agent layer's refusal. `started`, told
   * of one started now: whether its harness has a machine part (AgentAPI's Started `machine`). */
  async start(
    node: string,
    cwd: string | null = null,
    harness: string | null = null,
    started: { machine?: boolean } = {},
  ): Promise<Row> {
    const ref = String(node || "").trim();
    if (ref.startsWith(ALONE) || ref.startsWith(GROUP + ALONE))
      throw new Refused("an agent on its own has no coordinator agent");
    return this.starting.run(async () => {
      const [t, rows, start] = await Promise.all([this.tree(), this.agents.sessions(), this.startGroup()]);
      const migrated = this.migratedFolders();
      const target = kind(ref) ? ref : groupNode(ref);
      const n = this.folder(t, target, migrated);
      if (kind(target) === "group" && n === null)
        throw new Refused(`no unique folder for ${target}; choose its folder explicitly`);
      if (n === null || t.path(n) === null)
        throw new Refused(`no folder ${ref} in this home to put a coordinator agent over`);
      const { over: overs, pending } = this.over.assignments();
      const eligible = rows.filter((row) => !pending.has(String(row.session_id)));
      const same = this.byNode(eligible, t, overs).get(n) ?? [];
      const row = same.find((r) => overs[String(r.session_id)] === n) ?? same[0];
      if (row !== undefined) {
        if (same.length === 1) await this.follow();
        return { ...row, over: n };
      }
      let spec: StartSpec;
      if (n !== ALL) {
        const g = t.s.startGroup(n, start);
        spec = g.startsWith(ALONE)
          ? { group: t.groups[0] ?? "", cwd: cwd ?? "", role: COORDINATOR, alone: true } // (a folder of on-its-own's)
          : { group: g, cwd: cwd ?? "", role: COORDINATOR };
      } else {
        const reads = t.reads(n);
        const latest = rows
          .filter((r) => reads.includes(String(r.gatherer)) && r.role !== COORDINATOR)
          .map((r, i) => ({ r, i }))
          .sort((a, b) => compare(String(b.r.created_at || ""), String(a.r.created_at || "")) || a.i - b.i)
          .map((x) => x.r); // (Python's sorted(reverse=True): equal keys kept in their order)
        const under = latest.length ? String(latest[0].gatherer) : (reads[0] ?? t.groups[0] ?? ""); // latest at work
        if (!under) throw new Refused("no group in this home to run a coordinator agent under");
        spec = { group: under, cwd: cwd ?? "", role: COORDINATOR, alone: true };
      }
      if (harness) spec.harness = harness; // (none named: the home's default)
      const reserved = this.over.reserve(n, randomUUID());
      if (!reserved.pending) {
        const held = await this.agents.session(reserved.agent);
        if (held.role !== COORDINATOR) throw new Refused("the folder's coordinator is changing; try again");
        await this.follow();
        return this.withOver(held);
      }
      // The current folder supplies the placement. The agent service reuses the session if its row already exists.
      const made = await this.agents.start({ ...spec, reserved_id: reserved.agent });
      if (made.agent !== reserved.agent) throw new Error("the agent service returned a different coordinator ID");
      started.machine = !!made.machine;
      this.over.finish(n, made.agent);
      await this.follow();
      return this.withOver(await this.agents.session(made.agent));
    });
  }

  /** Every coordinator agent's scope worked out from the tree now (tree.ts's `scope`), and set where it differs from
   * the agent layer's -> {agent: its scope}. One over a node no longer there is closed, once (module doc). One at a
   * time. */
  follow(): Promise<Record<string, Scope>> {
    return this.following.run(() => this.followNow());
  }

  private async followNow(): Promise<Record<string, Scope>> {
    const rows = await this.agents.sessions();
    const { over: overs, pending } = this.over.assignments();
    const mine = Coordinators.crews(rows).filter((row) => !pending.has(String(row.session_id)));
    if (!mine.length) return {};
    const t = await this.tree();
    this.migrate(mine, t, overs);
    const nodes: Record<string, string> = {};
    const member: Record<string, string> = {};
    for (const r of rows) member[String(r.session_id)] = String(r.gatherer || "");
    for (const r of mine) nodes[String(r.session_id)] = nodeOf(r, overs);
    const have = await this.had();
    const out: Record<string, Scope> = {};
    for (const r of mine) {
      const c = String(r.session_id);
      // Keep the old scope while a legacy coordinator is awaiting a folder choice or collision approval.
      if (kind(nodes[c]) === "group") {
        out[c] = have.get(c) ?? t.scope(nodes[c], nodes, member, c);
        continue;
      }
      const want = (out[c] = t.scope(nodes[c], nodes, member, c));
      if (!sameScope(have.get(c), want)) {
        try {
          await this.agents.setScope(c, want);
        } catch (err) {
          have.delete(c); // (not known now: asked again next time)
          throw err;
        }
        have.set(c, want);
      }
      if (t.path(nodes[c]) === null && !this.closed.has(c) && !this.leads().has(c)) {
        this.closed.add(c);
        try {
          if (r.pid || r.terminal) await this.agents.stop(c);
        } catch (err) {
          if (!agentError(err)) throw err;
        }
      }
    }
    return out;
  }

  /** The agent's scope as the agent layer has it no longer known (step 26: its role changed while it ran, its scope
   * set anew by the agent layer -- none, or dropped): asked again of it by the next `follow` that has one to set. */
  forget(agent: string): void {
    this.known?.delete(agent);
  }

  /** The scopes the agent layer has (`known`): asked of it the first time. */
  private async had(): Promise<Map<string, Scope>> {
    if (this.known === null) {
      const got = await this.agents.scopes();
      this.known = new Map(Object.entries(got ?? {}).sort((a, b) => compare(a[0], b[0])));
    }
    return this.known;
  }

  /** Every scope set as the platform starts (`follow`), tried again while the agent side comes up; in the background,
   * so the platform's start does not wait for it. */
  followAtStart(): void {
    void (async () => {
      let last: unknown = null;
      for (let i = 0; i < START_TRIES; i++) {
        try {
          await this.follow();
          return;
        } catch (err) {
          last = err; // tried again; said once it gives up
        }
        await new Promise((ok) => setTimeout(ok, START_WAIT * 1000).unref());
      }
      process.stderr.write(`platform: the coordinator agents' scopes not set: ${String((last as Error)?.message)}\n`);
    })();
  }
}
