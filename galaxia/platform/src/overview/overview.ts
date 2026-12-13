// HOME (DESIGN.md, step 15, section 2): what the home is now -- derived only, as the agent layer's knowledge: the agent
// layer's home with the parts' records folded in (view.ts), one read shared by the streams a change woke, patches by
// topic (records.ts, patch.ts, topics.ts, versions.ts), the hub the streams wait on (hub.ts). It writes no table and
// keeps nothing but caches: the read shared, each read's changes from those before. Its answers (the Python server's
// server.py's `home_view` and `read_home`, api/home.py's /api/home, api/stream.py's /api/stream, apps/home.py's calls):
//
//     GET /api/home       the home now: a page's first (its stream's after it, shared)
//     GET /api/stream     the page's one stream of the home and the actors it shows (stream.ts)
//     home.read           the home now, its fields `topics` alone (calls.ts)
//     home.watch          the home as it changes: whole, then each read's changes from the one sent before
//     apps.list           GET /api/apps: the apps found, and a group's open instances and tasks
//
// (home.seen, POST /api/seen, is the marks': what the reader looked at.)
import os from "node:os";
import type { Calls } from "../interfaces/dispatch.ts";
import type { HomeParts, HomeRead, HomeView, HomeWatch } from "../interfaces/overview.ts";
import type { Routes } from "../interfaces/http.ts";
import type { Changes } from "../shared/changes.ts";
import { answer, failure, unavailable } from "../shared/http_answers.ts";
import { DB_DOWN, DB_TRANSACTION_LOST } from "../shared/store.ts";
import { answers } from "./calls.ts";
import { AgentChanges, Hub } from "./hub.ts";
import { streamRoute } from "./stream.ts";
import { Version } from "./versions.ts";
import { home, snapshot, withAppsAlone } from "./assemble.ts";

export const PART = "overview";

/** a home read for one stream given to another woken by the same change: at most this old (seconds) */
export const SHARED_SECONDS = 2.0;
/** the most times a home is read again for a change of groups made across its read */
export const READ_TRIES = 3;
/** the most a stream stays silent (seconds) */
export const KEEPALIVE = 15.0;
/** after a wake, how long to wait for the rest of a burst (a call stores many events; seconds) */
export const COALESCE = 0.03;
/** the most other actors one stream follows (the page shows at most 4 panes) */
export const MAX_ALSO = 8;

type Row = Record<string, unknown>;

/** The times a stream waits, in seconds (a test's own, shorter). */
export interface Timing {
  keepalive: number;
  coalesce: number;
  shared: number;
}

export class Overview implements HomeView {
  readonly hub = new Hub();
  readonly parts: HomeParts;
  readonly timing: Timing = { keepalive: KEEPALIVE, coalesce: COALESCE, shared: SHARED_SECONDS };
  private agentChanges: AgentChanges | null = null;
  private stopFollowing: (() => void) | null = null;
  private shared: { version: number | null; at: number; value: Row | null; sent: Version | null } = {
    version: null,
    at: 0,
    value: null,
    sent: null,
  };
  private sharing: Promise<unknown> = Promise.resolve();

  constructor(parts: HomeParts, changes: Changes) {
    this.parts = parts;
    this.stopFollowing = this.hub.follow(changes); // the parts' changes: what the reader chose, the list, the apps
  }

  /** The agent layer's changes followed from now on (AgentAPI's `rings`, from 0: all it rang, one change of everything
   * at the version it was attached at), until `close()`. */
  start(): void {
    this.agentChanges ??= new AgentChanges(this.hub, (since) => this.parts.rings(since), this.parts.say, 0).start();
  }

  close(): void {
    this.agentChanges?.stop();
    this.stopFollowing?.();
    this.stopFollowing = null;
  }

  // -- what it offers the other parts (interfaces/home.ts)

  /** Presentation metadata from the last completed workspace read. */
  cached(): Row | null {
    return this.shared.value;
  }

  /** Launch settings can be read while the workspace is being assembled. */
  async launchOptions(recentDirectories = false): Promise<Row> {
    const { agents, places } = this.parts;
    const [names, options] = (await Promise.all([
      agents.call("group_names", {}),
      agents.call("start_options", {}),
    ])) as [string[], Row];
    const cached = this.cached()?.gatherers as Row[] | undefined;
    const listed = new Map((cached ?? []).map((group) => [group.name, group]));
    const titles = places.titles();
    const tree = places.listTree();
    let latest: { group: string; actor: Row; at: number } | undefined;
    const gatherers = names.map((name) => {
      const group = listed.get(name);
      const recent = new Map<string, Row>();
      for (const actor of (group?.agents as Row[] | undefined) ?? []) {
        const session = actor.session as Row | undefined;
        const at = Date.parse(String(session?.created_at ?? ""));
        if (!actor.role && !session?.role && at > (latest?.at ?? 0)) {
          latest = {
            group: name,
            at,
            actor: { channel: actor.channel, session: { created_at: session?.created_at, harness: session?.harness } },
          };
        }
        if (session?.machine) continue;
        const cwd = String(actor.cwd || session?.cwd || "");
        const last = Number(actor.last) || 0;
        if (cwd && last >= Number(recent.get(cwd)?.last ?? 0)) recent.set(cwd, { channel: actor.channel, cwd, last });
      }
      return {
        name,
        title: titles[name],
        last: Number(group?.last) || 0,
        agents: [...recent.values()]
          .sort((a, b) => Number(b.last) - Number(a.last))
          .slice(0, recentDirectories ? 6 : 1),
      };
    });
    const launchItem = latest?.actor.channel ? String(latest.actor.channel) : "";
    if (latest) {
      const group = gatherers.find((group) => group.name === latest!.group);
      const recent = group?.agents.find((a) => a.channel === launchItem);
      if (recent) Object.assign(recent, latest.actor);
      else group?.agents.push(latest.actor);
    }
    return {
      ...options,
      nodes: tree.nodes.filter((node) => node.kind === "folder" || node.id === tree.items[launchItem]),
      items: launchItem && launchItem in tree.items ? { [launchItem]: tree.items[launchItem] } : {},
      gatherers,
      cwd: process.cwd(),
      home_dir: os.homedir(),
      machines: this.parts.machines?.() ?? [],
      launch_instances: this.parts.launch?.choices() ?? [],
      ...(this.parts.launch?.own() ? { this_instance: this.parts.launch.own() } : {}),
    };
  }

  /** The home as the page gets it (`readHome`). One read serves every stream woken by the same change (`woken`): read
   * again only once another is rung (the hub's `version`), so a read begun after the ring that woke a stream has what
   * it rang for -- not once for each stream open, which a change woke all of at once, each reading the whole home over
   * the others'. Not one older than SHARED_SECONDS (a page opened long after the last change: what time changed since,
   * the sessions' state). One at a time: a stream woken during a read waits for it, then has it, or reads again for a
   * ring that came during it. */
  read(woken = false): Promise<Row> {
    return this.view(woken, false) as Promise<Row>;
  }

  /** The same, as the streams send it (versions.ts's `Version`: the hub's version it was read at, the home as JSON has
   * it, its changes from the reads before made once for every stream), made once for the read. */
  versioned(woken = false): Promise<Version> {
    return this.view(woken, true) as Promise<Version>;
  }

  watch(group: string | null, channel: string | null, also: readonly (readonly [string, string])[] = []): HomeWatch {
    return this.hub.watch(group, channel, also);
  }

  drop(watch: HomeWatch): void {
    this.hub.drop(watch);
  }

  shown(): [string, string][] {
    return this.hub.shown();
  }

  /** The home and every agent over time, for a page written with its data inside it (view.ts's `snapshot`). */
  snapshot(): Promise<Row> {
    return snapshot(this.parts);
  }

  private view(woken: boolean, versioned: boolean): Promise<Row | Version> {
    const turn = this.sharing.then(async () => {
      const s = this.shared;
      if (!(
        woken &&
        s.value !== null &&
        s.version === this.hub.version &&
        this.parts.now() - s.at < this.timing.shared
      )) {
        const version = this.hub.version;
        const at = this.parts.now();
        const value = await this.readHome();
        Object.assign(s, { version, at, value, sent: null });
      }
      if (!versioned) return s.value as Row;
      s.sent ??= new Version(s.version as number, s.value);
      return s.sent;
    });
    this.sharing = turn.catch(() => undefined);
    return turn;
  }

  /** The home as the page gets it: the agent layer's, with the platform's own folded in (view.ts: what the reader keeps
   * of its groups and actors, the apps' notifications -- kept between reads, apps/' -- the avatars); with the sessions'
   * state, and what a new session starts from -- the harnesses it can run on here (AgentAPI's `start_options`); and the
   * user's home directory, which the page shows their directories under as ~. With the group each open app is in
   * (`app_groups`, of the groups read so far) and every open instance, its agents attached (`instances`: the home's own
   * read first; every group's, once an app follows them: calls.ts), which home.watch carries. Never in the middle of a
   * change of groups: the agent layer reads its part with none half made, and the reader's own and the apps' groups,
   * which a change brings along once it has told the platform, are read again (READ_TRIES at most) if one was told of
   * during the read (relationships/' `changesTold`) -- or a change of the list's folders was made during it
   * (`changes`). */
  async readHome(): Promise<Row> {
    const { places } = this.parts;
    let got: Row = {};
    for (let i = 0; i < READ_TRIES; i++) {
      const told = [places.changesTold(), places.changes()];
      got = await home(this.parts);
      got.app_groups = Object.fromEntries(this.parts.instances.groups()); // (before the home's own are read)
      got.gatherers = withAppsAlone(
        (got.gatherers as Row[] | undefined) ?? [],
        got.app_groups as Record<string, string>,
        (g) => this.parts.notices.of(g), // (its app's notifications: the notices place each by its instance's group)
      );
      got.instances = await this.parts.instances.open(); // (each its `machine`, one not the home's: step 23)
      const machines = this.parts.machines?.() ?? [];
      // (step 23: the home, and each other machine -- the home's alone too, which says what it is called: step 27)
      if (machines.length) got.machines = machines;
      const peers = this.parts.launch?.choices() ?? [];
      if (peers.length) got.launch_instances = peers;
      const own = this.parts.launch?.own() ?? null;
      if (own) got.this_instance = own;
      if (places.changesTold() === told[0] && places.changes() === told[1]) break;
    }
    const cwd = process.cwd();
    const options = (await this.parts.agents.call("start_options", {})) as Row;
    return {
      ...got,
      cwd,
      ...options,
      home_dir: os.homedir(),
      app_requests: this.parts.installed.requests(),
      apps_version: this.parts.installed.version(),
    };
  }

  // -- its answers

  /** The calls it answers, registered with the gate; its routes, with connections/http/. */
  register(gate: Calls, routes: Routes): void {
    gate.answer(PART, answers(this));
    routes.add("GET", "/api/home", () => this.theHome(), PART);
    routes.add("GET", "/api/stream", streamRoute(this), PART);
  }

  /** GET /api/home: the home, each actor with its avatar -- read now, a page's first (its stream's after it, shared).
   * Its failure the page's 500 {error: "<its kind>: <its words>"} -- or, the database service not answering (step
   * 38.3), 503 with its words ({error, unavailable}), read again as it is back. */
  private async theHome() {
    try {
      return answer(await this.read());
    } catch (err) {
      const down = unavailable(err);
      if (down !== null) return failure(503, down, { unavailable: true });
      return failure(500, `${errorName(err)}: ${(err as Error)?.message ?? err}`);
    }
  }
}

/** Whether a read failed for a moment, to be read again at the next wake: the platform's database locked past its wait
 * (its database error), or the agent layer's refusal (AgentAPI's Refused: its connection lost, another version
 * of it). */
export function notReadNow(err: unknown): boolean {
  if (!err || typeof err !== "object") return false;
  const code = (err as { code?: unknown }).code;
  if (code === "ERR_SQLITE_ERROR" || code === DB_DOWN || code === DB_TRANSACTION_LOST) return true; // (step 38.3)
  const kind = (err as { kind?: unknown }).kind;
  return typeof kind === "string" && REFUSED.has(kind);
}

const REFUSED = new Set(["refused", "lost", "unavailable", "mismatch"]);

/** An error's name, as an answer says it before its words: the agent layer's by its kind (NotFound, Refused, Gone,
 * Invalid), the database's (DatabaseError), or its own. */
export function errorName(err: unknown): string {
  if (err && typeof err === "object") {
    if ((err as { code?: unknown }).code === "ERR_SQLITE_ERROR") return "DatabaseError";
    const kind = (err as { kind?: unknown }).kind;
    if (typeof kind === "string" && (err as Error).name !== "AppError")
      return (
        {
          not_found: "NotFound",
          refused: "Refused",
          gone: "Gone",
          invalid: "Invalid",
          lost: "Lost",
          unavailable: "Lost",
          mismatch: "Mismatch",
        }[kind] ?? "AgentAPIError"
      );
  }
  return (err as Error)?.name || "Error";
}

export type { HomeRead };
