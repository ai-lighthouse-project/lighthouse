// (2026-12-15) The apps each Lighthouse instance of a server hosts, kept on the server (DESIGN.md I5b, "Apps installed
// on another instance only"): lighthouse.db's `instance_apps`, one row per instance and app it hosts -- the app's manifest
// as that instance found it, and the protocol it speaks -- written by that instance alone (`publish`), again each time
// the apps it finds change. Another instance reads them there, as it reads the rest of the server's data, never asking
// the instance itself: an app it does not host is known to it by the manifest its host keeps, so an instance of it
// another instance owns is held here, offered to agents of its group, and its calls asked of its owner
// (tools_there.ts) -- nothing of it opened, run or kept here. Rows of an instance no longer listed (removed from the
// server) are not read; one that is down keeps its rows, so its apps are listed, their calls refused plainly. A
// manifest asking a protocol newer than this platform speaks is not offered (`newer`). Reads are kept FRESH seconds.
//
//   new AppsThere(store, lighthouses, hosted, say)   lighthouses.apps: what lighthousesFor (tools_there.ts) makes; `hosted`:
//                        the apps this instance hosts, by name
//     publish()            this instance's rows: the apps it hosts, written where they differ from those kept
//     manifest(app)        `app`'s manifest as an instance that hosts it keeps it, where this one does not; null: none
//     need(app, here)      `here` (the app hosted here), else as another keeps it, else null: what a tool call reads
//     hostedBy(app)        the other instances that host it, in the list's order
//     apps()               every app another instance hosts and this one does not, by name
//     forAgents(here)      `here` (the apps agents are told of, for_agents.ts) and those: but one for every agent
//     newer()              those not offered: asking a newer protocol, each with where and why
import { ALL, PROTOCOL, tooNew, type Manifest } from "@lighthouse/protocol";
import { has, type Store } from "../shared/store.ts";
import { sortedStrings } from "../shared/order.ts";
import { forAgents } from "./for_agents.ts";
import type { Lighthouse, Lighthouses } from "./lighthouses.ts";

const OWNER = "apps";
const TABLE = "instance_apps";
const SCHEMA = `CREATE TABLE IF NOT EXISTS ${TABLE} (
    lighthouse  TEXT NOT NULL,
    app      TEXT NOT NULL,
    manifest TEXT NOT NULL,
    protocol TEXT NOT NULL,
    at       TEXT NOT NULL,
    PRIMARY KEY (lighthouse, app)
)`;
/** seconds what was read of the others' apps is kept before it is read again */
export const FRESH = 5;
/** Seconds after which this instance's rows are written again where they could not be (its server not reached, as
 * a copy starts with its server away): until they are. */
export const RETRY = 30;

/** `fn` run after `ms`, keeping no process alive for it. */
const unrefLater = (fn: () => void, ms: number): void => void setTimeout(fn, ms).unref();

/** An app another instance hosts that is not offered here: where, and why. */
export interface Newer {
  app: string;
  label: string;
  on: Lighthouse;
  why: string;
}

interface Known {
  at: number;
  /** app -> each instance that hosts it (its id) and its manifest there, in the list's order */
  apps: Map<string, [string, Manifest][]>;
  newer: Newer[];
}

/** The apps an instance hosts, as apps.ts keeps them. */
export type Hosted = () => ReadonlyMap<string, { manifest: Manifest }>;

export class AppsThere {
  private known: Known | null = null;
  private readonly store: Store;
  private readonly g: Lighthouses;
  private readonly hosted: Hosted;
  private readonly say: (line: string) => void;
  private readonly now: () => number;
  private readonly later: (fn: () => void, ms: number) => void;
  /** a write again is due (RETRY) */
  private due = false;

  constructor(
    store: Store,
    g: Lighthouses,
    hosted: Hosted,
    say: (line: string) => void,
    now: () => number = Date.now,
    later: (fn: () => void, ms: number) => void = unrefLater,
  ) {
    this.store = store;
    this.g = g;
    this.hosted = hosted;
    this.say = say;
    this.now = now;
    this.later = later;
    store.declare({ name: TABLE, owner: OWNER, statements: [SCHEMA] }); // (in no group: an instance's own)
  }

  private hostedHere(name: string): boolean {
    return this.hosted().has(name);
  }

  /** The Lighthouse instances, where this home is one of a server's (none: a whole home, whose apps are all here). */
  private split(): Lighthouses | null {
    return this.g.split && this.g.own ? this.g : null;
  }

  /** This instance's rows: the apps it hosts -- written where they differ from those kept (an app installed, updated
   * or removed), else nothing written; one not written now said, and written again RETRY seconds later, until it is
   * (a copy started with its server away: its apps changed meanwhile kept once the server is back). A whole home
   * writes none. */
  publish(): void {
    try {
      this.write([...this.hosted().values()].map((h) => h.manifest));
    } catch (err) {
      this.say(`platform: the apps this instance hosts not kept on the server now (${(err as Error).message})`);
      if (this.due) return;
      this.due = true;
      this.later(() => {
        this.due = false;
        this.publish();
      }, RETRY * 1000);
    }
  }

  private write(manifests: readonly Manifest[]): void {
    const g = this.split();
    if (!g) return;
    const own = g.own as string;
    const want = new Map(manifests.map((m) => [m.name, JSON.stringify(m)]));
    const kept = this.store.reading((db) => {
      const got = new Map<string, string>();
      if (db && has(db, TABLE))
        for (const r of db.prepare(`SELECT app, manifest, protocol FROM ${TABLE} WHERE lighthouse = ?`).all(own))
          got.set(String(r.app), r.protocol === PROTOCOL ? String(r.manifest) : "");
      return got;
    });
    if (kept.size === want.size && [...want].every(([n, j]) => kept.get(n) === j)) return;
    const at = new Date(this.now()).toISOString();
    this.store.transaction(OWNER, [TABLE], (db) => {
      db.prepare(`DELETE FROM ${TABLE} WHERE lighthouse = ?`).run(own);
      const put = db.prepare(`INSERT INTO ${TABLE} (lighthouse, app, manifest, protocol, at) VALUES (?, ?, ?, ?, ?)`);
      for (const [n, j] of want) put.run(own, n, j, PROTOCOL, at);
    });
    this.known = null;
  }

  /** What the other instances listed host, as kept on the server (read again past FRESH seconds). */
  private read(): Known {
    const g = this.split();
    if (!g || !g.several()) return { at: this.now(), apps: new Map(), newer: [] };
    if (this.known && this.now() - this.known.at < FRESH * 1000) return this.known;
    const order = new Map(g.list.map((x, n) => [x.id, n]));
    const rows = this.store.reading((db) =>
      db && has(db, TABLE)
        ? (db.prepare(`SELECT lighthouse, app, manifest FROM ${TABLE} WHERE lighthouse != ?`).all(g.own) as {
            lighthouse: string;
            app: string;
            manifest: string;
          }[])
        : [],
    );
    rows.sort((a, b) => (order.get(a.lighthouse) ?? 0) - (order.get(b.lighthouse) ?? 0) || (a.app < b.app ? -1 : 1));
    const apps = new Map<string, [string, Manifest][]>();
    const newer: Newer[] = [];
    for (const r of rows) {
      if (!order.has(r.lighthouse)) continue; // (an instance removed from the server: its rows not read)
      let m: unknown;
      try {
        m = JSON.parse(r.manifest);
      } catch {
        continue;
      }
      if (!isManifest(m) || m.name !== r.app) continue;
      const why = tooNew(m);
      if (why) newer.push({ app: m.name, label: m.label, on: g.lighthouse(r.lighthouse), why });
      else apps.set(m.name, [...(apps.get(m.name) ?? []), [r.lighthouse, m]]);
    }
    this.known = { at: this.now(), apps, newer };
    return this.known;
  }

  /** The other instances that host `app`, in the list's order; none where this one hosts it. */
  hostedBy(app: string): Lighthouse[] {
    if (this.hostedHere(app)) return [];
    return (this.read().apps.get(app) ?? []).map(([id]) => this.g.lighthouse(id));
  }

  /** `app`'s manifest as the first instance that hosts it keeps it, where this one does not; null: none does. */
  manifest(app: string): Manifest | null {
    if (this.hostedHere(app)) return null;
    return this.read().apps.get(app)?.[0]?.[1] ?? null;
  }

  /** `here`, app `app` as this instance hosts it, else as another that hosts it keeps it: what a tool call of it reads
   * (tools.ts's `need`; its calls asked of its instance's owner); null: neither. */
  need(app: string, here: { manifest: Manifest } | null): { manifest: Manifest } | null {
    if (here) return here;
    const m = this.manifest(app);
    return m ? { manifest: m } : null;
  }

  /** `here`, the apps agents are told of (for_agents.ts), and each app another instance hosts and this one does not,
   * by name -- but one for every agent (its one instance the home's own, each instance's), the page's own and an
   * executor (forAgents' rules) -- its tools offered where an instance of it is open in an agent's group (serving.ts). */
  forAgents(here: Manifest[]): Manifest[] {
    const others = this.apps();
    if (!others.length) return here;
    const there = forAgents(new Map(others.map((m) => [m.name, m])), () => true).filter((m) => m.access !== ALL);
    return [...here, ...there].sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  }

  /** Every app another instance hosts and this one does not, by name. */
  apps(): Manifest[] {
    const known = this.read().apps;
    return sortedStrings([...known.keys()].filter((n) => !this.hostedHere(n))).map(
      (n) => (known.get(n) as [string, Manifest][])[0][1],
    );
  }

  /** Those another instance hosts, not this one, not offered: asking a protocol newer than this platform speaks. */
  newer(): Newer[] {
    return this.read().newer.filter((x) => !this.hostedHere(x.app) && !this.read().apps.has(x.app));
  }
}

/** Whether `m` reads as a manifest whose tools can be offered: a name, a label and its tools. */
function isManifest(m: unknown): m is Manifest {
  if (!m || typeof m !== "object") return false;
  const x = m as Record<string, unknown>;
  return typeof x.name === "string" && !!x.name && typeof x.label === "string" && Array.isArray(x.tools);
}
