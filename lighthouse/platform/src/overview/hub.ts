// The home's hub: what the page's streams (stream.ts) and home.watch (calls.ts) wait on, rung by the platform's own
// changes -- the reader's choices, the list's folders and tasks, an app's notifications, an agent's asking to install:
// the bus's (shared/changes.ts) -- and by the agent layer's, which come as its `rings` feed brings them (AgentAPI's
// transitional `rings`: AgentChanges). Nothing of the agent layer's own hub crosses to here: each of its changes comes
// as a plain value, what group or agent changed with the version it changed at (the Python server's
// application_layer/server/hub.py, rule by rule).
//
//     Watch          one open stream: what it shows -- the home, the actor picked, the page's other actors -- and what
//                    of it changed since it last looked
//     Hub            the open streams; `ring` marks those a change concerns and wakes them, and counts it (`version`:
//                    the home one read serves every stream until the next)
//     AgentChanges   the agent layer's changes, rung on a Hub as they come, until the feed ends (the agent layer shut
//                    down, the platform stopping)
//
// The Python hub's listeners (the apps' host, its subscriptions read again) and its LogChanges (the log service's
// `follow`, each commit's group told to them) are apps/': on the bus, the log's changes ("log"), which the hub leaves
// alone -- they told the Python hub's listeners alone, never its streams. With the log followed, the agent layer's
// changes told those listeners nothing (`tell=not follows_log`): here they ring the hub alone, never the bus.
import type { HomeWatch } from "../interfaces/overview.ts";
import type { Change, Changes } from "../shared/changes.ts";

const UNSAFE = /[^A-Za-z0-9._-]/g;

/** The gatherer's directory name, as the agent layer names it (a change names the gatherer as it was given): unsafe
 * characters `_`, none "unknown" (lighthouse/core/home.py's `group_key`). */
export function gathererKey(gatherer: string | null | undefined): string {
  const key = (gatherer || "").trim().replace(UNSAFE, "_");
  return key === "" || key === "." || key === ".." ? "unknown" : key;
}

/** One open stream: what it shows -- the home, the actor picked (`gatherer`, `channel`), and the page's other actors
 * (`also`: [gatherer, channel] each, its other panes) -- and what has changed since it last looked. */
export class Watch implements HomeWatch {
  readonly gatherer: string | null;
  readonly channel: string | null;
  readonly also: [string, string][];
  home = true; // a new stream sends them all at once
  agent = true;
  others: Set<number>;
  private woken = true;
  private waiting: (() => void)[] = [];

  constructor(gatherer: string | null, channel: string | null, also: readonly (readonly [string, string])[] = []) {
    this.gatherer = gatherer ? gathererKey(gatherer) : null;
    this.channel = channel;
    this.also = also.map(([g, c]) => [gathererKey(g), c]);
    this.others = new Set(this.also.map((_, i) => i));
  }

  wake(): void {
    this.woken = true;
    for (const go of this.waiting.splice(0)) go();
  }

  /** Woken (true: at once, if it was since it last looked), or `ms` passed with none (false) -- threading.Event's
   * `wait(timeout)`. */
  wait(ms: number): Promise<boolean> {
    if (this.woken) return Promise.resolve(true);
    return new Promise((resolve) => {
      const go = () => {
        clearTimeout(timer);
        resolve(true);
      };
      const timer = setTimeout(() => {
        const at = this.waiting.indexOf(go);
        if (at >= 0) this.waiting.splice(at, 1);
        resolve(this.woken);
      }, ms);
      this.waiting.push(go);
    });
  }

  /** [home changed, agent changed, which of `also` changed: their indexes] since the last take, cleared. */
  take(): [boolean, boolean, Set<number>] {
    this.woken = false;
    const got: [boolean, boolean, Set<number>] = [this.home, this.agent, this.others];
    this.home = false;
    this.agent = false;
    this.others = new Set();
    return got;
  }
}

export class Hub {
  readonly watches = new Set<Watch>();
  /** the home's changes rung: one more each */
  version = 0;

  watch(gatherer: string | null, channel: string | null, also: readonly (readonly [string, string])[] = []): Watch {
    const w = new Watch(gatherer, channel, also);
    this.watches.add(w);
    return w;
  }

  drop(w: HomeWatch): void {
    this.watches.delete(w as Watch);
  }

  /** The actors the open streams show: [gatherer, channel] each once, the gatherer as the agent layer names its
   * directory. */
  shown(): [string, string][] {
    const out = new Map<string, [string, string]>();
    const add = (g: string, c: string) => out.set(JSON.stringify([g, c]), [g, c]);
    for (const w of this.watches) if (w.gatherer && w.channel) add(w.gatherer, w.channel);
    for (const w of this.watches) for (const [g, c] of w.also) add(g, c);
    return [...out.values()];
  }

  /** Something of `gatherer` changed (null: unknown, every gatherer), for `channel` (null: unknown, every channel):
   * every stream's home, and the streams watching it. `what` "list": a change no actor need be read again for -- what
   * the home shows besides its actors' data (sessions started here, what the reader hid or saved), or actors the agent
   * layer read already; "llm": the call log, which the home does not show (not counted); "file", what the agent layer
   * wrote ("events", ...) or "": a change of the group's records. */
  ring(gatherer: string | null, channel: string | null = null, what = ""): void {
    const g = gatherer ? gathererKey(gatherer) : null;
    const concerns = (wg: string, wc: string | null) =>
      (g === null || g === wg) && (channel === null || channel === wc);
    if (what !== "llm") this.version += 1;
    for (const w of [...this.watches]) {
      w.home = true;
      if (w.gatherer !== null && concerns(w.gatherer, w.channel)) w.agent = true;
      w.also.forEach(([wg, wc], i) => {
        if (concerns(wg, wc)) w.others.add(i);
      });
      w.wake();
    }
  }

  /** The bus followed (shared/changes.ts): each change the parts ring rung here -- but the log's ("log": the apps'
   * subscriptions', not the streams') -> what stops it. */
  follow(changes: Changes): () => void {
    return changes.listen((c: Change) => {
      if (c.what !== "log") this.ring(c.group, null, c.what);
    });
  }
}

/** One change of the agent layer's, as its `rings` feed gives it (agent_api.py's Ring). */
type Ring = Record<string, unknown>;

/** The agent layer's changes (AgentAPI's `rings`, from version `since`: 0, all it rang), each rung on `hub` as it
 * comes, until the feed ends -- the agent layer shut down -- or fails (said on stderr: the page then learns of the
 * agents'
 * changes at its keep-alive only). `seen`: the version of the last one rung. */
export class AgentChanges {
  seen: number;
  private hub: Hub;
  private rings: (since: number | null) => AsyncIterable<Ring>;
  private say: (line: string) => void;
  private stopped = false;
  private feed: AsyncIterator<Ring> | null = null;

  constructor(hub: Hub, rings: (since: number | null) => AsyncIterable<Ring>, say: (line: string) => void, since = 0) {
    this.hub = hub;
    this.rings = rings;
    this.say = say;
    this.seen = since;
  }

  /** Followed from now on, until `stop()` or the feed ends. */
  start(): this {
    void this.run();
    return this;
  }

  private async run(): Promise<void> {
    try {
      const feed = this.rings(this.seen)[Symbol.asyncIterator]();
      this.feed = feed;
      while (!this.stopped) {
        const got = await feed.next();
        if (got.done) break;
        const ring = got.value;
        this.hub.ring(
          typeof ring.group === "string" ? ring.group : null,
          typeof ring.agent === "string" ? ring.agent : null,
          typeof ring.what === "string" ? ring.what : "",
        );
        this.seen = Number(ring.v) || 0;
      }
    } catch (err) {
      if (!this.stopped)
        this.say(`platform: the agent layer's changes no longer followed: ${(err as Error)?.message ?? err}`);
    }
  }

  stop(): void {
    this.stopped = true;
    void this.feed?.return?.();
  }
}
