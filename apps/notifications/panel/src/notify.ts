// WHAT COMES TO WANT THE READER, said as it happens: an app's NOTIFICATION (the server's app_notices.py: sent by its
// backend's notices.send or its panel's; the home's `apps` of a group, each instance's open ones), and an actor that
// comes to wait for them (a question, a plan to approve) or stops on an error -- each the same way, from what the homes
// bring (want.ts works out what wants the reader): a POP-UP (Pops.tsx, longer while the pointer is on it; a click
// opening what it is about, its × putting it away; an app's notification's actions, what apps offer at the
// contribution point `notice`) and, the page not in front of the reader, the computer's own notification too, each
// once. An app's only where the app asked: "ag" in its `show` for the pop-up, "system" for the computer's -- neither,
// it is only listed (a quiet one); an actor's only while the reader keeps actors' pop-ups (the choice `actors`). Nothing
// for what the reader has in front of them -- its pane or panel shown, the page in front -- nor for what was there as
// the first home came; nor anything from a page that is QUIET (29.3: one of the desktop app's windows, another of them
// in front -- or none, and this not the main window: what wants the reader is said once, by the one whose part it is).
//
// It reads the home (home.watch: home.ts), the apps found (apps.list: their names and marks) and what the apps offer
// (contributions.watch), through `lighthouse` alone, and asks the rest of whoever hosts it (NotifyHost): what the page
// shows, the reader's choices, an app's notification opened (its panel shown, handed where it said), an actor shown,
// the computer's notification, a word said, and where the pop-ups draw.
import { holds } from "@lighthouse/protocol";
import { followHome, type Watching } from "./home";
import { mountPops, POP_MOST, popUp, type PopAction } from "./Pops";
import { TOPICS, type AppFound, type Home, type Shown } from "./types";
import { freshOf, saidWhere, wanting, type Want } from "./want";
import { Words } from "./words";

type Item = Record<string, unknown>;
interface Streamed {
  close(): void;
  readonly done: Promise<unknown>;
}
/** The calls of the system tier it makes, as the page's `lighthouse` and a first party panel's have them. */
export interface NotifyLighthouse extends Watching {
  system: Watching["system"] & {
    apps: { list(options?: { group?: string }): Promise<unknown> };
    contributions: { watch(each: (item: Item) => void): Streamed };
    commands: { run(app: string, command: string, target: Item): Promise<unknown> };
  };
}

/** The reader's choices: actors' pop-ups too, or apps' alone; the computer's notifications too, or the page's alone. */
export interface Heed {
  actors: boolean;
  system: boolean;
}

export interface NotifyHost {
  lighthouse: NotifyLighthouse;
  /** where an avatar and an app's mark are served from ("": the page's own origin) */
  origin: string;
  /** what the page shows, followed: fn told it now, then as it changes -> what stops it */
  followShown(fn: (shown: Shown) => void): () => void;
  heed(): Heed;
  /** app instance `id`'s notification `which` opened: its panel shown, handed where it said */
  openNotice(group: string, id: string, which: string): Promise<void>;
  /** an actor shown, as a plain click on its row shows it */
  showActor(group: string, channel: string): Promise<void>;
  /** a notification on the computer, `clicked` told as the reader clicks it (the page raised) */
  sayOnComputer(title: string, body: string, tag: string, clicked: () => void): void;
  /** a short word to the reader (what was not done, and why) */
  say(text: string): void;
  /** where the pop-ups draw: a box, how it is drawn into, and what is told its height */
  pops: { box: HTMLElement; render: Parameters<typeof mountPops>[1]; sized?: (px: number) => void };
  /** told once, as the first home is taken: from then on, what comes is said */
  ready?(): void;
}

interface Offered {
  commands: { app: string; label?: string; name: string; title: string }[];
  menus: { app: string; command: string; on: string; when?: string }[];
}

/** Started: the home followed, what wants the reader said as it comes -> what stops it. */
export function startNotify(host: NotifyHost): () => void {
  const g = host.lighthouse;
  let shown: Shown = { shown: [], front: false },
    apps: AppFound[] = [],
    appsVersion: unknown,
    offered: Offered = { commands: [], menus: [] },
    was: Set<string> | null = null; // what wanted the reader in the last home taken (null: none taken)
  mountPops(host.pops.box, host.pops.render, host.pops.sized);

  const readApps = () =>
    g.system.apps.list().then(
      (got) => void (apps = ((got as { apps?: AppFound[] }).apps || []) as AppFound[]),
      () => {},
    );
  void readApps();

  /** Whether the reader has it in front of them: its pane (an actor's) or its panel (an app's) shown, the page in
   * front. */
  const inFront = (w: Want) => {
    const item = w.a ? w.a.channel : `app:${w.id}`;
    return shown.front && shown.shown.some((s) => s.group === w.g.name && s.item === item);
  };
  /** Opened: an actor shown, as a click on its row shows it; an app's panel, where the notification says. */
  const open = (w: Want) =>
    void (w.n ? host.openNotice(w.g.name, w.id as string, w.n.id) : host.showActor(w.g.name, w.a!.channel)).catch(
      (e: unknown) => host.say(String((e as Error).message || e)),
    );
  /** What the apps offer on an app's notification (`notice`): those whose `when` holds of it. */
  const actionsOf = (w: Want): PopAction[] => {
    if (!w.n) return [];
    const out: PopAction[] = [];
    for (const m of offered.menus) {
      const cmd = m.on === "notice" && offered.commands.find((c) => c.app === m.app && c.name === m.command);
      if (!cmd || (m.when && !holds(m.when, { app: w.app || "", own: m.app === w.app }))) continue;
      const target = { point: "notice", app: w.app || "", instance: w.id as string, notice: w.n.id };
      out.push({
        title: cmd.title,
        run: () =>
          void g.system.commands
            .run(cmd.app, cmd.name, target)
            .catch((e: unknown) => host.say(`${cmd.label || cmd.app}: ${String((e as Error).message || e)}`)),
      });
    }
    return out;
  };

  const take = (home: Home) => {
    const v = home.apps_version;
    if (appsVersion !== undefined && v !== appsVersion) void readApps(); // an app installed or gone: read again
    appsVersion = v;
    const now = wanting(home);
    const before = was;
    if (before === null) host.ready?.();
    was = new Set(now.keys());
    if (shown.quiet) return; // (another window's to say: what came here meanwhile is not new there either)
    const heed = host.heed();
    const fresh = freshOf(now, before, heed.actors, inFront);
    if (!fresh.length) return;
    const words = new Words(home, apps, host.origin);
    for (const [k, w] of fresh.filter(([, w]) => saidWhere(w, "ag")).slice(-POP_MOST)) {
      const [title, line, where] = words.said(w);
      popUp({
        want: k,
        cls: w.n ? "notified" : (w.why as string),
        title,
        line,
        where,
        tip: w.n ? "Open in app" : "Show this agent",
        face: words.face(w),
        open: () => open(w),
        actions: actionsOf(w),
      });
    }
    if (heed.system && !shown.front)
      for (const [k, w] of fresh)
        if (saidWhere(w, "system")) {
          const [title, line, where] = words.said(w);
          host.sayOnComputer(title, [line, where].filter(Boolean).join("\n"), k, () => open(w));
        }
  };

  const stops = [host.followShown((s) => void (shown = s)), followHome(g, TOPICS, take)];
  let watching: Streamed | null = null;
  const watchOffered = () => {
    watching = g.system.contributions.watch((item) => void (offered = { ...offered, ...(item as object) }));
    void watching.done.then(() => watching && setTimeout(watchOffered, 1000));
  };
  watchOffered();
  return () => {
    for (const s of stops) s();
    const w = watching;
    watching = null;
    w?.close();
  };
}
