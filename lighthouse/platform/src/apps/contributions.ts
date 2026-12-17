// What the apps add to the shared screen without a panel -- their contributions (protocol 1.4; the interface's README,
// "Contributions"; application_layer/server/contributions.py, its rules): each app's [[commands]], [[menus]],
// [[badges]] and [[status]], as its manifest declares them, with the values it sets -- a badge's on an actor
// (badges.set), a status item's text (status.set) -- kept here, in memory, for whoever draws a contribution point to
// read (the system tier's contributions.watch: the compositor, the Sidebar and Chat once they are apps).
//
//   setBadge(app, instance, badge, channel, value, tip)   a badge on an actor: "" takes it off
//   setStatus(app, item, text, tip)                       a status item's text: "" hides it
//   closed(instanceId)                                    an instance closed: its badges taken off
//   now() -> {commands, menus, badges, status}            what every app found contributes, as it is now
//   watch(cancelled) -> each `now()` as it changes        (the first at once)
//
// A value is kept until set again, or -- a badge -- its instance closes; an app no longer found contributes nothing,
// its values let go of. Nothing is written: an app sets them again as its backend starts (a restarted platform starts
// it anew).
import type { Manifest } from "@lighthouse/protocol";
import type { Instance } from "../interfaces/apps.ts";

/** seconds between looks at the apps found, for a change of theirs (install, update) */
export const WATCH_EVERY = 1;

type Badges = Map<string, { key: [string, string, string, string]; value: string; tip: string; instance: string }>;

const keyOf = (k: readonly string[]) => JSON.stringify(k);
/** Python's tuple order: element by element, strings by code point. */
const byKey = (a: readonly string[], b: readonly string[]): number => {
  for (let i = 0; i < Math.min(a.length, b.length); i++) if (a[i] !== b[i]) return a[i] < b[i] ? -1 : 1;
  return a.length - b.length;
};

/** The apps' contributions and the values they set (module doc). `found` gives the apps found now, by name. */
export class Contributions {
  version = 0;
  readonly badges: Badges = new Map();
  readonly status = new Map<string, { text: string; tip: string }>();
  private found: () => Map<string, Manifest>;
  private waiting: (() => void)[] = [];

  constructor(found: () => Map<string, Manifest>) {
    this.found = found;
  }

  private rung(): void {
    this.version += 1;
    for (const fn of this.waiting.splice(0)) fn();
  }

  setBadge(
    app: string,
    instance: Pick<Instance, "id" | "gatherer">,
    badge: string,
    channel: string,
    value: string,
    tip = "",
  ): void {
    const key: [string, string, string, string] = [app, badge, instance.gatherer, channel];
    const k = keyOf(key);
    if (value) {
      const was = this.badges.get(k);
      if (was && was.value === value && was.tip === tip && was.instance === instance.id) return;
      this.badges.set(k, { key, value, tip, instance: instance.id });
    } else if (!this.badges.delete(k)) return;
    this.rung();
  }

  setStatus(app: string, item: string, text: string, tip = ""): void {
    const k = keyOf([app, item]);
    if (text) {
      const was = this.status.get(k);
      if (was && was.text === text && was.tip === tip) return;
      this.status.set(k, { text, tip });
    } else if (!this.status.delete(k)) return;
    this.rung();
  }

  closed(instanceId: string): void {
    let gone = false;
    for (const [k, v] of [...this.badges])
      if (v.instance === instanceId) {
        this.badges.delete(k);
        gone = true;
      }
    if (gone) this.rung();
  }

  /** What every app found contributes, by app (in name order), its values as they are now. */
  now(): Record<string, Record<string, unknown>[]> {
    const out: Record<string, Record<string, unknown>[]> = { commands: [], menus: [], badges: [], status: [] };
    const badges = [...this.badges.values()].sort((a, b) => byKey(a.key, b.key));
    for (const [name, m] of [...this.found()].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))) {
      out.commands.push(
        ...m.commands.map((c) => ({
          app: name,
          label: m.label,
          name: c.name,
          title: c.title,
          icon: c.icon,
          palette: c.palette,
        })),
      );
      out.menus.push(...m.menus.map((x) => ({ app: name, command: x.command, on: x.on, when: x.when })));
      const declared = new Map(m.badges.map((b) => [b.name, b]));
      for (const v of badges) {
        const [app, badge, group, channel] = v.key;
        const b = declared.get(badge);
        if (app === name && b)
          out.badges.push({
            app: name,
            label: m.label,
            badge,
            title: b.title,
            icon: b.icon,
            group,
            channel,
            value: v.value,
            tip: v.tip,
          });
      }
      for (const x of m.status) {
        const v = this.status.get(keyOf([name, x.name]));
        if (v)
          out.status.push({
            app: name,
            label: m.label,
            item: x.name,
            title: x.title,
            icon: x.icon,
            command: x.command,
            text: v.text,
            tip: v.tip,
          });
      }
    }
    return out;
  }

  /** `now()`, then again each time it changes -- a value set, an app installed, updated or uninstalled -- until
   * `signal` is aborted. */
  async *watch(signal: AbortSignal): AsyncGenerator<Record<string, Record<string, unknown>[]>> {
    let last: string | null = null;
    while (!signal.aborted) {
      const got = this.now();
      const said = sortedJson(got);
      if (said !== last) {
        last = said;
        yield got;
      }
      const seen = this.version;
      await new Promise<void>((resolve) => {
        const waiting = this.waiting;
        const done = () => {
          clearTimeout(timer);
          signal.removeEventListener("abort", done);
          const at = waiting.indexOf(done);
          if (at >= 0) waiting.splice(at, 1);
          resolve();
        };
        const timer = setTimeout(done, WATCH_EVERY * 1000);
        if (this.version !== seen || signal.aborted) return done();
        waiting.push(done);
        signal.addEventListener("abort", done);
      });
    }
  }

  /** Every watcher told to look again (the apps found changed). */
  wake(): void {
    this.rung();
  }
}

/** JSON with every object's keys sorted: what tells one `now()` from another. */
function sortedJson(v: unknown): string {
  return JSON.stringify(v, (_k, x) =>
    x && typeof x === "object" && !Array.isArray(x)
      ? Object.fromEntries(Object.entries(x).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)))
      : x,
  );
}
