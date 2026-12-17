// The desktop app's link handed to the apps (application_layer/server/app_host.py's `native_link`, desktop.py; the
// desktop app's DESIGN.md, "The app link"): once the desktop app is connected (connections/http/'s /api/desktop, its
// token checked), the link is handed to each app that asks `native_view` -- its backend started for it, a stream both
// ways (backend.ts's `native`), over which the app drives its native pages with the Chrome DevTools Protocol, the
// desktop app playing the browser -- each message the app sends tagged with its name ("app"), so the desktop app keeps
// each app's pages apart; each message from the desktop app given to the app it names (naming none, as a desktop app
// from before apps did: the only such app). An app that fails to take it goes without its native pages.
//
// Handed again to each backend of such an app that comes up while the link is open (`hand`) -- one in place of one
// stopped (the app updated: apps.ts's `find`), or its process started again (backend.ts's `native`) -- not only as the
// link opens: else a backend that comes up later never has it, and its pages stay blank until the desktop app connects
// again. Each time, the pages the app had in the desktop app are closed first (`closePages`), as the desktop app closes
// every page when the link drops: a page the backend before made is one the new one doesn't know (its tabs opened again
// from what it kept), left open and unseen otherwise. The platform asks the desktop app that itself, over the link, as
// the app: its own ids strings ("lighthouse:<n>"), never an app's (numbers), its answers taken here, never passed on. The
// first time an app is handed a link it has no pages there (the desktop app closed them all as the link before dropped):
// handed it at once, nothing of the desktop app's waited on (`beforeHanding`).
import type { Manifest } from "@lighthouse/protocol";
import type { Backend } from "./backend.ts";

/** Seconds the platform waits on the desktop app's answer to a call of its own (`closePages`) before going on. */
export const ASK_WAIT = 5;
const OWN = "lighthouse:"; // the platform's own calls' ids: never an app's (an app's are numbers)

export interface NativeHost {
  /** the apps found, by name */
  manifests(): [string, Manifest][];
  hasBackend(name: string): boolean;
  backend(name: string): Promise<Backend>;
}

/** An app's hold of the link: the backend it was handed to, and what takes the desktop app's messages for it (null
 * until the backend has taken it: what comes meanwhile is `held`). */
interface Hold {
  backend: Backend;
  take: ((text: string | null) => void) | null;
  held: string[];
  ready: Promise<void>;
}

/** The desktop app's link, as the apps are handed it (module doc). `take` each message from the desktop app (null: the
 * link gone); `start` hands it to the apps; `hand` to a backend come up since. */
export class DesktopLink {
  private holds = new Map<string, Hold>();
  /** the apps a backend of theirs was asked to take this link: those that may have pages in the desktop app */
  private handed = new Set<string>();
  private asked = new Map<string, (answer: Record<string, unknown> | null) => void>();
  private serial = 0;
  private gone = false;
  private host: NativeHost;
  private send: (text: string) => void;

  constructor(host: NativeHost, send: (text: string) => void) {
    this.host = host;
    this.send = send;
  }

  /** Handed to each app that asks `native_view`, its backend started for it -> once each has it, or failed to. */
  async start(): Promise<void> {
    for (const [name, m] of this.host.manifests().sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))) {
      if (!m.capabilities.native_view || !this.host.hasBackend(name)) continue;
      let b: Backend;
      try {
        b = await this.host.backend(name);
      } catch {
        continue;
      }
      await this.hand(name, b);
    }
  }

  /** Backend `b` of app `name` up: handed the link, unless it has it -- the backend before it let go of, the pages the
   * app had in the desktop app closed first (module doc). */
  hand(name: string, b: Backend): Promise<void> {
    const had = this.holds.get(name);
    if (this.gone || had?.backend === b) return had?.ready ?? Promise.resolve();
    had?.take?.(null);
    const hold: Hold = { backend: b, take: null, held: [], ready: Promise.resolve() };
    this.holds.set(name, hold);
    hold.ready = b
      .native(
        (text) => this.send(tagged(text, name)),
        () => this.beforeHanding(name),
      )
      .then(
        (took) => {
          if (this.holds.get(name) !== hold || this.gone) {
            took?.(null); // (another backend handed it meanwhile, or the link gone)
            return;
          }
          if (!took) {
            this.holds.delete(name); // (declined it, or not up: handed again once one comes up)
            return;
          }
          hold.take = took;
          for (const text of hold.held.splice(0)) took(text);
        },
        () => {
          if (this.holds.get(name) === hold) this.holds.delete(name);
        },
      );
    return hold.ready;
  }

  /** Backend `b` of app `name` started (hosted.ts's `backendOf`): handed the link, if the app asks `native_view`. */
  started(name: string, b: Backend): void {
    if (this.manifest(name)?.capabilities.native_view) void this.hand(name, b);
  }

  /** Apps `names` gone or changed (apps.ts's `find`), their backends being stopped (`stops`): where they had the link,
   * each one's new backend started once the one before has stopped -- as the link starts each as it opens -- and so
   * handed it (`started`); one gone, or no longer asking `native_view`, let go of (`drop`). */
  changed(names: string[], stops: Promise<void>[]): void {
    for (const name of names) {
      if (!this.holds.has(name) || this.gone) continue;
      if (!this.manifest(name)?.capabilities.native_view || !this.host.hasBackend(name)) {
        this.drop(name);
        continue;
      }
      void Promise.all(stops)
        .then(() => (this.gone || !this.manifest(name) ? null : this.host.backend(name)))
        .catch(() => {}); // (not up: handed the link once something starts it)
    }
  }

  private manifest(name: string): Manifest | null {
    return this.host.manifests().find(([n]) => n === name)?.[1] ?? null;
  }

  /** App `name` gone, or no longer asking `native_view` (`changed`): let go of, its pages closed. */
  drop(name: string): void {
    const had = this.holds.get(name);
    if (!had || this.gone) return;
    this.holds.delete(name);
    had.take?.(null);
    void this.closePages(name);
    this.handed.delete(name); // (its pages closed: none left to close if it is handed the link again)
  }

  /** Just before a backend of app `name` is asked to take the link (backend.ts's `native`, each time its process is
   * up): the pages the app had in the desktop app closed -- none the first time (module doc), so nothing waited on. */
  private beforeHanding(name: string): Promise<void> {
    if (this.handed.has(name)) return this.closePages(name);
    this.handed.add(name);
    return Promise.resolve();
  }

  /** Whether app `name` was handed the link (its backend may be gone since). */
  has(name: string): boolean {
    return this.holds.has(name);
  }

  /** A message from the desktop app (null: the link gone): the answer to a call of the platform's own taken here, any
   * other given to the app it names. */
  take(text: string | null): void {
    if (text === null) {
      this.gone = true;
      for (const h of this.holds.values()) h.take?.(null);
      this.holds.clear();
      for (const answer of [...this.asked.values()]) answer(null);
      return;
    }
    let m: Record<string, unknown>;
    try {
      m = JSON.parse(text) as Record<string, unknown>;
    } catch {
      return;
    }
    if (typeof m.id === "string" && m.id.startsWith(OWN)) {
      this.asked.get(m.id)?.(m);
      return;
    }
    let name = m.app;
    if ((name === undefined || name === null) && this.holds.size === 1) name = [...this.holds.keys()][0];
    const h = this.holds.get(name as string);
    if (!h) return;
    if (h.take) h.take(text);
    else h.held.push(text);
  }

  /** The pages app `name` has in the desktop app closed (module doc): asked as the app, each answer waited on for
   * ASK_WAIT at most. */
  async closePages(name: string): Promise<void> {
    const got = await this.ask(name, "Target.getTargets", {});
    const infos = (got?.result as { targetInfos?: unknown } | undefined)?.targetInfos;
    if (!Array.isArray(infos)) return;
    await Promise.all(
      infos
        .map((t) => (t && typeof t === "object" ? (t as Record<string, unknown>).targetId : null))
        .filter((id): id is string => typeof id === "string" && !!id)
        .map((targetId) => this.ask(name, "Target.closeTarget", { targetId })),
    );
  }

  /** A call of the platform's own to the desktop app, as app `app` -> its answer, null if none came in time. */
  private ask(app: string, method: string, params: Record<string, unknown>): Promise<Record<string, unknown> | null> {
    if (this.gone) return Promise.resolve(null);
    const id = `${OWN}${++this.serial}`;
    return new Promise((resolve) => {
      const done = (answer: Record<string, unknown> | null) => {
        clearTimeout(timer);
        this.asked.delete(id);
        resolve(answer);
      };
      const timer = setTimeout(() => done(null), ASK_WAIT * 1000);
      this.asked.set(id, done);
      try {
        this.send(JSON.stringify({ id, method, params, app }));
      } catch {
        done(null);
      }
    });
  }
}

/** The desktop app's link while it is open (apps.ts's): one at a time, a link opened in place of the one before. */
export class DesktopLinks {
  private link: DesktopLink | null = null;
  private host: NativeHost;

  constructor(host: NativeHost) {
    this.host = host;
  }

  /** The desktop app connected (`send` its messages to it): handed to the apps (`DesktopLink.start`) -> what takes
   * each message from it (null: the link gone). */
  open(send: (text: string) => void): (text: string | null) => void {
    const link = (this.link = new DesktopLink(this.host, send));
    void link.start();
    return (text) => {
      link.take(text);
      if (text === null && this.link === link) this.link = null;
    };
  }

  started(name: string, b: Backend): void {
    this.link?.started(name, b);
  }

  changed(names: string[], stops: Promise<void>[]): void {
    this.link?.changed(names, stops);
  }
}

/** A message of an app's to the desktop app, its name on it ("app"). */
export function tagged(text: string, app: string): string {
  let m: unknown;
  try {
    m = JSON.parse(text);
  } catch {
    return text;
  }
  return m && typeof m === "object" && !Array.isArray(m) ? JSON.stringify({ ...m, app }) : text;
}
