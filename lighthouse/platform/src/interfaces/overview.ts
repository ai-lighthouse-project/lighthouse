// What overview/ offers the other parts (DESIGN.md, step 15, section 2: overview/ knows what the home is now -- derived
// only, the agent layer's home with the parts' records folded in, one read shared by the streams a change woke, patches
// by topic): the home as the page gets it, read once for every stream a change woke, and a watch on its changes -- what
// agents/' panes (step 15.6: an agent as the home lists it, its stream woken as the page's is) read and wait on, as the
// Python server's apps/pane.py read its host's `home_view` and waited on its `hub`. And what overview/ asks of the
// parts whose records it folds in (`HomeParts`: main.ts hands each in).
import type { MachineSeen } from "./machines.ts";
import type { InstallRequest } from "./installer.ts";
import type { AgentCalls } from "./services.ts";
import type { Relationships } from "./relationships.ts";
import type { AvatarsOffered } from "./agents.ts";
import type { Marks } from "./relationships.ts";

type Row = Record<string, unknown>;

/** One read of the home as the streams send it (versions.ts's Version): the hub's version it was read at, the home as
 * JSON has it, and the changes to it from a read sent before (made once for every stream at that base). */
export interface HomeRead {
  readonly v: number;
  readonly home: Row;
  /** this read among all (two reads can have one `v`: the time alone changed the home) */
  readonly serial: number;
  since(base: HomeRead): unknown[];
}

/** One open stream's watch on the home's changes (hub.ts's Watch): what it shows -- the home, the actor picked, the
 * page's other actors -- and what of it changed since it last looked. */
export interface HomeWatch {
  /** woken (true) -- at once, if it was since it last looked -- or `ms` passed with no change (false) */
  wait(ms: number): Promise<boolean>;
  /** [home changed, its actor changed, which of its other actors changed: their indexes] since the last take, cleared
   * */
  take(): [boolean, boolean, Set<number>];
  /** woken now: its wait ends (a stream let go) */
  wake(): void;
}

export interface HomeView {
  /** the home as the page gets it: one read for every stream woken by the same change (`woken`), read again only once
   * another is rung, and not older than the shared read's age at most */
  read(woken?: boolean): Promise<Row>;
  /** the same read, as the streams send it */
  versioned(woken?: boolean): Promise<HomeRead>;
  /** a stream's watch: of the home, the actor `channel` of `group`, and the page's other actors `also` */
  watch(group: string | null, channel: string | null, also?: readonly (readonly [string, string])[]): HomeWatch;
  /** the watch let go: the hub rings it no more */
  drop(watch: HomeWatch): void;
  /** the actors the open streams show: [group, channel] each once (agents/' put_away.ts leaves them alone) */
  shown(): [string, string][];
  /** the times a stream waits, in seconds: the most it stays silent (`keepalive`: the server's KEEPALIVE), and after a
   * wake, for the rest of a burst (`coalesce`: COALESCE) */
  readonly timing: { readonly keepalive: number; readonly coalesce: number };
}

/** The apps' open notifications, kept between reads of the home and brought up to date from what was written since
 * (apps/' -- the Python server's app_notices.py's Kept). */
export interface Notices {
  /** what was written since the last read, read: of the agent layer's home `agentHome` (AgentAPI's `home_agents`) */
  read(agentHome: Row): Promise<void>;
  /** the groups of the agent layer's home whose log it read (app_notices.py's `logs_read`): the groups the page lists
   * apps for */
  logsRead(agentHome: Row): string[];
  /** the group's apps' open notifications: {instance: {app, notices, last}} */
  of(group: string): Record<string, unknown>;
}

/** What overview/ folds in, of the parts that keep it. */
export interface HomeParts {
  /** the agent service: `home_agents`, `start_options`, `group_names`, `detail` */
  agents: AgentCalls;
  /** the agent layer's changes as they come, from version `since` (connections/services/'s `rings`) */
  rings(since: number | null): AsyncIterable<Row>;
  /** relationships/: the list's tree folded in, the changes of groups and folders counted; the tree alone */
  places: Pick<Relationships, "join" | "changes" | "changesTold" | "listTree" | "titles">;
  /** relationships/' marks: saved, seen, hidden */
  marks: Pick<Marks, "saved" | "seen">;
  /** agents/' avatars: each actor's */
  avatars: AvatarsOffered;
  /** each app's own agents, {agent: [app, instance]} (lighthouse.db's `own_agents`: apps/') */
  ownAgents(): Map<string, [string, string]>;
  /** relationships/: the apps' instances open -- the group each is in, of the groups read so far; every one with its
   * agents
   * attached, the home's own read first; each group's read */
  instances: {
    groups(): Map<string, string>;
    open(): Promise<Record<string, Row>>;
    loadGroups(groups: readonly string[]): Promise<void>;
  };
  /** the installer: the apps found's version (one more each time they change), the agents' requests waiting */
  installed: { version(): number; requests(): InstallRequest[] };
  /** apps/: the apps' open notifications */
  notices: Notices;
  /** apps/: GET /api/apps' answer -- every app found (each with its on_task as the user chose it), the broken ones,
   * and of `group` its open instances and the agents attached to each (null: none) */
  listed(group: string | null): Promise<Row>;
  /** (step 23) machines/: every machine the home reaches, the home first, each reachable or not (none: no machines/) */
  machines?(): MachineSeen[];
  /** shared/peer_launch.ts: the other clients of this instance's server a launch may be sent to (`choices`), and this
   * instance as its server lists it -- its alias and its machine (`own`; null: a whole home's, none listed) */
  launch?: {
    choices(): readonly { id: string; name: string; machine: string; up: boolean | null }[];
    own(): { id: string; name: string; machine: string } | null;
  };
  /** the one "now", seconds */
  now(): number;
  /** a line on stderr */
  say(line: string): void;
}
