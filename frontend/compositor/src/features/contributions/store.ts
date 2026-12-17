// What the apps contribute, as the page follows it (protocol 1.4; the interface's README, "Contributions"): the system
// tier's contributions.watch over the page's own connection -- its commands, menus, badges with their values and status
// items with their text, anew each time any changes -- followed from the page's start, again a second after the
// platform ends it (a restart), never in a snapshot. Who draws a point reads it here (points.ts), told of each change.
import { lighthouse } from "../../core/features";
import { SNAPSHOT } from "../../core/page/state";

export interface CommandC {
  app: string;
  label: string;
  name: string;
  title: string;
  icon: string;
  palette: boolean;
}
export interface MenuC {
  app: string;
  command: string;
  on: string;
  when: string;
}
export interface BadgeC {
  app: string;
  label: string;
  badge: string;
  title: string;
  icon: string;
  group: string;
  channel: string;
  value: string;
  tip: string;
}
export interface StatusC {
  app: string;
  label: string;
  item: string;
  title: string;
  icon: string;
  command: string;
  text: string;
  tip: string;
}
export interface Contributed {
  commands: CommandC[];
  menus: MenuC[];
  badges: BadgeC[];
  status: StatusC[];
}

export const NONE: Contributed = Object.freeze({ commands: [], menus: [], badges: [], status: [] });
let now: Contributed = NONE;
const told = new Set<() => void>();
let following = false;

/** What is contributed now. */
export const contributed = (): Contributed => now;

/** fn told each change; -> its stop. */
export function onChange(fn: () => void): () => void {
  told.add(fn);
  return () => told.delete(fn);
}

/** What is contributed set (as contributions.watch says it; a test's own), each listener told. */
export function setContributed(c: Partial<Contributed> | null): void {
  now = c ? { ...NONE, ...c } : NONE;
  for (const fn of [...told]) {
    try {
      fn();
    } catch (e) {
      console.error(e);
    }
  }
}

/** Followed from now on, once: again a second after it ends. */
export function follow(): void {
  if (following || SNAPSHOT) return;
  following = true;
  const open = () => {
    let s;
    try {
      s = lighthouse.system.contributions.watch();
    } catch {
      setTimeout(open, 1000);
      return;
    }
    s.on((item) => setContributed(item as unknown as Contributed));
    void s.done.then(() => setTimeout(open, 1000));
  };
  open();
}
