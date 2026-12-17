// SETTINGS' UPDATE, in the logo's menu (its top right, beside the ×): Lighthouse's own update -- what it would do, as the
// platform plans it (update.plan: the commits, what restarts and what that closes, the agents a full restart ends, the
// apps with a newer version; then, slower, the tests the go-live check runs first), started as the reader picks it
// (update.start: with the tests or without, the apps ticked), and followed (update.progress, each second) until it
// ends -- across the platform's own restart, the page's connection coming back to the new platform -- the page loaded
// again once Lighthouse runs on the new code. The App draws it (app/Update.tsx).
import { create } from "zustand";
import { lighthouse } from "../../core/features/lighthouse";

export interface Commit {
  commit: string;
  short: string;
  subject: string;
  date?: string;
}
export interface Restart {
  name: string;
  label: string;
  closes: string;
  why: string;
}
export interface Check {
  tests: number;
  of: number;
  suites: Record<string, [number, number]>;
  minutes: number;
  everything: string;
}
export interface Step {
  name: string;
  label: string;
  state: "waiting" | "running" | "done" | "failed" | "skipped";
  said: string;
  /** when it last changed, in seconds */
  at?: number | null;
}
export interface Progress {
  state: "running" | "done" | "failed";
  said: string;
  log: string;
  from: Commit | null;
  to: Commit | null;
  full: boolean;
  apps: string[];
  steps: Step[];
  step: string | null;
  started: number;
}
export interface Backend {
  name: string;
  label: string;
  closes: string;
  why?: string;
}
export interface PlanAgent {
  agent: string;
  name: string | null;
  group: string;
  status: string;
}
export interface PlanApp {
  name: string;
  label: string;
  commit: string;
  open: number;
}
/** (32.2c) a client on this machine an update restarts (lighthouse/core/machines/client.py's `stale`) */
export interface PlanClient {
  server: string;
  /** its processes restarted, in order: "machines", "endpoints-<server>", "window-<server>" */
  restarts: string[];
  /** its supervisor started again too: why ("": not) */
  full: string;
  why: string;
  closes: string;
}
/** (step 43, I6) another Lighthouse instance of this home's server on this machine (lighthouse/cli/update.py's
 * `instances_plan`): one running from this checkout (`same`) is restarted as this one is -- stopped and started again
 * too in a full restart, its agents ending; one from another checkout is named, never restarted (its own update's) */
export interface PlanInstance {
  id: string;
  name: string;
  home: string;
  running: boolean;
  checkout: string | null;
  same: boolean;
}
/** (step 32.3a) a run still on the old rule -- answered as it says with no run token -- or not started again with one
 * (AgentAPI's `old_rule`, named by the platform) */
export interface OldRuleRun {
  agent: string;
  name: string | null;
  group: string;
  /** waiting: started again with a token once its turn is over; kept: started outside the agent service, until it
   * ends; failed: its terminal didn't start again; starting: started again, not ready yet; asking: started again, at
   * a menu or a dialog in its terminal (waiting on the user) */
  state: string;
  why: string;
  since: string;
}
/** update.plan's answer (lighthouse/cli/update.py's `plan`, the platform's additions) */
export interface Plan {
  can: boolean;
  why_not: string | null;
  up_to_date: boolean;
  live: Commit | null;
  target: Commit | null;
  changes: Commit[];
  more: number;
  files: number;
  restarts: Restart[];
  full: { why: string; closes: string } | null;
  server_update?:
    | { state: "blocked"; why: string }
    | { state: "current" | "update" | "reconnect"; machine: string; commit: string; restarts: string[]; full: boolean };
  /** the desktop app built again, where it is used here and the commits change what it runs: it relaunches (none: an
   * older platform's plan, which says nothing of it) */
  desktop?: { label: string; closes: string; why: string } | null;
  /** each running shipped app's backend restarted (its code changes, or is of before an earlier update) */
  backends: Backend[];
  /** each running backend stopped: its app is no longer shipped or installed */
  stops: Backend[];
  /** (32.2c) each client on this machine whose own processes run older code: restarted after the hook servers (none:
   * an older platform's plan) */
  clients?: PlanClient[];
  /** (step 43, I6) the other instances of this home's server here (none: a whole home, or an older platform's plan) */
  instances?: PlanInstance[];
  /** no home on this machine: its clients alone restart (a plan read through a client's window is its server's) */
  homeless?: boolean;
  /** (step 32.3a) the runs still on the old rule, or not started again with a run token (none: an older platform's) */
  old_rule?: OldRuleRun[];
  install: { python: boolean; packages: boolean };
  running: Progress | null;
  agents: PlanAgent[];
  apps: PlanApp[];
}

/** an agent's statuses in which it is in a turn (a reply streaming may be cut) */
export const RUNNING = new Set(["starting", "running", "background", "asking"]);
/** how often an update under way is read again, in ms */
export const EVERY = 1000;
/** how long "Updated" is said before the page is loaded again, in ms */
export const RELOAD_AFTER = 1500;

export interface UpdateState {
  /** the card shown */
  open: boolean;
  /** the plan, once asked */
  plan: Plan | null;
  /** the plan being asked */
  asking: boolean;
  /** the go-live check's plan: being asked, what it runs, or none to tell */
  check: Check | "asking" | null;
  /** what failed, said */
  error: string;
  /** each app with a newer version: ticked to update with Lighthouse */
  ticked: Record<string, boolean>;
  /** the update under way, or the last one this page followed */
  progress: Progress | null;
  /** an update this page started or saw running: the page loaded again once it is done */
  following: boolean;
  /** an update being started */
  starting: boolean;
  /** this page runs a script older than the one its platform now serves (stale.ts): it keeps nothing of its layout, and
   * the card asks to reload it */
  stale: boolean;
}

const at_rest = (): UpdateState => ({
  open: false,
  plan: null,
  asking: false,
  check: null,
  error: "",
  ticked: {},
  progress: null,
  following: false,
  starting: false,
  stale: false,
});

export const useUpdate = create<UpdateState>()(at_rest);

/** What the page does to load itself again (a test's own). */
export const page = { reload: (): void => location.reload() };

let timer: ReturnType<typeof setTimeout> | null = null;

const said = (err: unknown): string => (err instanceof Error ? err.message : String(err));

/** The card shown or hidden; shown, the plan asked again. */
export function toggle(): void {
  const open = !useUpdate.getState().open;
  useUpdate.setState({ open });
  if (open && useUpdate.getState().progress?.state !== "running") void ask();
}

/** The plan asked of the platform (its repository fetched), then the go-live check's (slower). */
export async function ask(): Promise<void> {
  useUpdate.setState({ asking: true, error: "", check: null });
  let plan: Plan;
  try {
    plan = (await lighthouse.system.update.plan()) as unknown as Plan;
  } catch (err) {
    useUpdate.setState({ asking: false, error: `Couldn't check for updates: ${said(err)}` });
    return;
  }
  const ticked = Object.fromEntries(plan.apps.map((a) => [a.name, useUpdate.getState().ticked[a.name] ?? true]));
  useUpdate.setState({ plan, asking: false, ticked });
  if (plan.running?.state === "running") {
    follow(plan.running);
    return;
  }
  if (!plan.can || plan.up_to_date) return;
  useUpdate.setState({ check: "asking" });
  try {
    const withTests = (await lighthouse.system.update.plan({ tests: true })) as unknown as Plan & {
      check: Check | null;
    };
    if (useUpdate.getState().plan?.target?.commit === withTests.target?.commit)
      useUpdate.setState({ check: withTests.check ?? null });
  } catch {
    useUpdate.setState({ check: null });
  }
}

/** The update under way, if one is, followed (the menu opened: a cheap read of its progress). */
export async function peek(): Promise<void> {
  if (useUpdate.getState().following) return;
  try {
    const p = (await lighthouse.system.update.progress()) as unknown as Progress | null;
    if (p?.state === "running") {
      useUpdate.setState({ open: true });
      follow(p);
    }
  } catch {
    /* (the platform restarting: asked again at the next opening) */
  }
}

/** An app ticked, or not. */
export function tick(name: string, on: boolean): void {
  useUpdate.setState((s) => ({ ticked: { ...s.ticked, [name]: on } }));
}

/** The update started as the plan said it -- Lighthouse (with the tests first, or not: `force`) where it has a newer
 * commit, the apps' backends restarted or stopped, and the apps ticked -- then followed. */
export async function start(force: boolean): Promise<void> {
  const { plan, ticked } = useUpdate.getState();
  if (!plan) return;
  const lighthouseToo = plan.can && !plan.up_to_date;
  const server = serverNeedsUpdate(plan);
  const to = (lighthouseToo ? plan.target : plan.live)?.commit;
  const apps = plan.apps.filter((a) => ticked[a.name]).map((a) => a.name);
  const backends = plan.backends.length + plan.stops.length;
  if (plan.server_update?.state === "blocked" || !to || (!lighthouseToo && !server && !apps.length && !backends))
    return;
  useUpdate.setState({ starting: true, error: "" });
  try {
    const got = (await lighthouse.system.update.start(to, { force, apps })) as unknown as {
      started: boolean;
      why?: string;
    };
    if (!got.started) {
      useUpdate.setState({ starting: false, error: `Not started: ${got.why ?? "it said no more"}` });
      return;
    }
    const p = (await lighthouse.system.update.progress()) as unknown as Progress | null;
    useUpdate.setState({ starting: false });
    follow(p);
  } catch (err) {
    useUpdate.setState({ starting: false, error: `Not started: ${said(err)}` });
  }
}

export function serverNeedsUpdate(plan: Plan): boolean {
  return plan.server_update?.state === "update" || plan.server_update?.state === "reconnect";
}

/** The update followed: its progress read each second -- a read failing while the platform restarts is read again --
 * until it ends; done, the page loaded again where Lighthouse's own code changed. */
export function follow(p: Progress | null): void {
  useUpdate.setState({ following: true, progress: p ?? useUpdate.getState().progress });
  if (timer) clearTimeout(timer);
  const again = () => {
    timer = setTimeout(() => void read(), EVERY);
  };
  const read = async () => {
    timer = null;
    let now: Progress | null;
    try {
      now = (await lighthouse.system.update.progress()) as unknown as Progress | null;
    } catch {
      again(); // (the platform restarting)
      return;
    }
    if (now) useUpdate.setState({ progress: now });
    if (!now || now.state === "running") {
      again();
      return;
    }
    useUpdate.setState({ following: false });
    if (now.state === "done" && now.from?.commit !== now.to?.commit) {
      timer = setTimeout(() => page.reload(), RELOAD_AFTER);
    } else if (now.state === "done") {
      void ask(); // (the apps alone: what is newer now)
    }
  };
  again();
}

/** The card's ended update put away, the plan asked again (its Close, once an update failed). */
export function dismiss(): void {
  useUpdate.setState({ progress: null });
  void ask();
}

/** Everything as at the page's start, every timer stopped (a test's). */
export function resetUpdate(): void {
  if (timer) clearTimeout(timer);
  timer = null;
  useUpdate.setState(at_rest(), true);
}
