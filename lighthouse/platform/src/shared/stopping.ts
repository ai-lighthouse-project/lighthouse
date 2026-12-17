// How the platform stops (main.ts's `main`, on a signal or its standard input closing, once): its address forgotten,
// what it started with live updates stopped, (37.3a) its agents' calls drained -- one not yet begun at the agent service
// refused, those in flight answered (agents/drain.ts) -- its listening closed, its apps' backends stopped and their
// writes written, its services' connections ended, and the process exited. Each wait bounded: the front's close 2 s
// (http.ts's own grace 1.5 s), the apps' 20 s, the drain its DRAIN_WAIT -- within the 30 s a supervisor or `lighthouse
// restart` gives it.

import type { Changes } from "./changes.ts";

/** Follow log commits with or without live updates. With live work enabled, stop the apps' schedules and close the
 * peer connections after unfollowing the log. */
export function startFollowing(
  parts: {
    log: { commits(told: (group: string | null) => void, say: (line: string) => void): () => void };
    changes: Changes;
    lighthouses: { close(): void };
  },
  say: (line: string) => void,
  startApps?: () => () => void,
): () => void {
  const unfollow = parts.log.commits((group) => parts.changes.ring(group, "log"), say);
  if (!startApps) return unfollow;
  const stopApps = startApps();
  return () => {
    unfollow();
    stopApps();
    parts.lighthouses.close();
  };
}

/** What stopping closes, of the platform's parts (main.ts's `build`). */
export interface Stoppable {
  agents: { leave(): void; close(): void };
  agentTools: { drain(): Promise<void> };
  front: { close(): Promise<void> };
  homeView: { close(): void };
  agentsPart: { putAway: { close(): void } };
  apps: { close(): Promise<unknown> };
  log: { close(): void };
  machines: { close(): void };
  machinesService: { close(): void };
}

const within = (work: Promise<unknown>, ms: number) => Promise.race([work, new Promise((ok) => setTimeout(ok, ms))]);

/** The platform's stop, run once however often it is asked; `before` first (its address forgotten, live updates
 * stopped), `say` its log line. */
export function stopper(parts: Stoppable, before: () => void, say: (line: string) => void): () => Promise<void> {
  let stopping = false;
  return async () => {
    if (stopping) return;
    stopping = true;
    before();
    parts.agents.leave(); // (37.3a) a call not yet begun at the agent service refused now, not waited on
    const t0 = Date.now();
    await parts.agentTools.drain(); // (37.3a) agents' calls in flight answered first: no new one, a wait cut short
    const t1 = Date.now();
    await within(parts.front.close(), 2000);
    say(
      `platform: stopping: its agents' calls drained in ${t1 - t0} ms, its listening closed in ${Date.now() - t1} ms`,
    );
    parts.homeView.close();
    parts.agentsPart.putAway.close();
    await within(parts.apps.close(), 20_000); // its backends stopped, its writes written
    parts.agents.close();
    parts.log.close();
    parts.machines.close();
    parts.machinesService.close();
    process.exit(0);
  };
}
