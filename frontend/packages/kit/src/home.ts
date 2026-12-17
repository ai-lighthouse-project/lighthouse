// THE HOME FOLLOWED, as a first party panel follows it (`@lighthouse/kit/home`): the system tier's home.watch of the fields
// it reads (`topics`) -- the home whole first, then each change ({v, base, changes}) made into the home it has
// (@lighthouse/protocol's applyHomePatch: the server's own cases pin it), each actor given its key (`${group}\0${channel}`,
// as everything of the home is keyed: @lighthouse/ui/home/keys), and the home told whole each time. Changes that don't fit
// the home it has (made from another, or not to be made): the stream closed and opened again at once, the home whole
// first; ended by the platform (gone, restarting), opened again a second later (AGAIN_MS). `again()` asks for the home
// whole anew (after a change of the panel's own, say, as the page reads its home again after one).
//
// `adopt`: a home.watch of the same fields asked before the follower is made -- a panel's head asks it as its own script
// still loads, so the home is on its way meanwhile (the Sidebar's) -- followed as the first stream, its items so far
// first; once it ends or is closed, the follower's own are asked as above.
//
// Groups, the Monitor, Notifications and the Sidebar follow the home so.
import { applyHomePatch, PatchError, type HomeChange } from "@lighthouse/protocol";

/** How long after the platform ended its stream the home is followed again. */
export const AGAIN_MS = 1000;

/** What of a panel's `lighthouse` following the home takes: home.watch, as a first party panel's (and the page's) have it. */
export interface Watching {
  system: {
    home: {
      watch(
        options: { topics?: unknown[] },
        each: (item: Record<string, unknown>) => void,
      ): { close(): void; readonly done: Promise<unknown> };
    };
  };
}

/** A home, as far as following it reads it: its groups' actors, to key. */
export interface Followed {
  gatherers?: { name: string; agents?: { channel: string; key?: string }[] }[];
}

/** A home.watch asked before the follower was made (`adopt`): its stream, and what hands its items on -- those that came
 * so far first, then each as it comes. */
export interface EarlyWatch {
  readonly stream: { close(): void; readonly done: Promise<unknown> };
  follow(each: (item: Record<string, unknown>) => void): void;
}

/** The home followed: what stops it, asks for it whole again, and the latest one (none yet: null). */
export interface HomeFollow<H> {
  readonly home: H | null;
  stop(): void;
  again(): void;
}

/** Each actor of a home given its key (one no change reached keeps the one it had). */
function keyed<H extends Followed>(home: H): H {
  for (const g of home.gatherers || []) for (const a of g.agents || []) a.key ??= `${g.name}\u0000${a.channel}`;
  return home;
}

/** The home's fields `topics` followed from now (none: all of them), `fn` told each home as it comes; `adopt`: a
 * home.watch of those fields asked already, followed first (module doc). */
export function followHome<H extends Followed>(
  g: Watching,
  topics: string[] | null,
  fn: (home: H) => void,
  options: { adopt?: EarlyWatch | null } = {},
): HomeFollow<H> {
  let adopted = options.adopt || null;
  let stopped = false,
    home: H | null = null,
    v: unknown = null,
    run = 0,
    stream: { close(): void } | null = null,
    later: ReturnType<typeof setTimeout> | undefined;
  const openIn = (ms: number) => {
    clearTimeout(later);
    later = setTimeout(open, ms);
  };
  const open = () => {
    if (stopped) return;
    const mine = ++run;
    stream?.close();
    const take = (item: Record<string, unknown>) => {
      if (stopped || mine !== run) return;
      if (item.home && typeof item.home === "object") {
        home = keyed(item.home as H);
        v = item.v;
        return fn(home);
      }
      if (home && item.base === v && Array.isArray(item.changes))
        try {
          home = keyed(applyHomePatch(home, item.changes as HomeChange[]));
          v = item.v;
          return fn(home);
        } catch (e) {
          if (!(e instanceof PatchError)) throw e;
        }
      run++; // changes that don't fit: the home whole again, at once
      s.close();
      openIn(0);
    };
    const early = adopted;
    adopted = null;
    const s = early ? early.stream : g.system.home.watch(topics ? { topics } : {}, take);
    stream = s;
    early?.follow(take); // (its items so far: told now)
    void s.done.then(() => {
      if (!stopped && mine === run) openIn(AGAIN_MS);
    });
  };
  open();
  return {
    get home() {
      return home;
    },
    stop() {
      stopped = true;
      run++;
      clearTimeout(later);
      stream?.close();
      stream = null;
    },
    again() {
      if (stopped) return;
      clearTimeout(later);
      open();
    },
  };
}
