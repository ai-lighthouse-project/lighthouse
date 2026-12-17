// THE MONITOR'S PANEL at work: every actor of the groups not hidden, a column for each group of the list that has any,
// Saved and Closed folded to a strip until opened (each column's fold kept in this browser) -- and in each, a card for
// each actor (Monitor.tsx, from model.ts's model). It reaches the platform through its `lighthouse` alone: the home
// followed (home.ts: home.watch), each card's turn read of its backend (`cards`) -- for the cards in sight, again when the
// actor changes (sigOf), at most every GAP ms -- what the page shows (layout.watch: the cards open marked), the look
// (ui.theme: its colours, and how an actor at work is drawn). A card pressed: the overlay closed (ui.close) and its
// actor shown as a click on its row shows it (layout.show, the keys held), what could not be done said (notify.say).
// Drawn as the home changes, in sight or not, so opening it shows it as it is at once; only a card in sight is read.
import { flushSync } from "react-dom";
import { createRoot, type Root } from "react-dom/client";
import type { MouseEvent } from "react";
import type { LighthouseFirstParty } from "@lighthouse/kit/lighthouse-system";
import { followHome } from "./home";
import { Monitor, type MonitorHost } from "./Monitor";
import { buildMonitor, type MonShown } from "./model";
import { key, seenOf, statusOf, type MonCtx } from "./rules";
import type { Actor, Gatherer, Home, MonData } from "./types";

/** How often each card's turn is read at most, and how many at a time. */
export const GAP = 1000,
  BATCH = 24;
const FOLD_KEY = "ag-platform-monitor-folded";
/** A Mac: a card's beside is ⌘+click, and Ctrl+click (a right click) too. */
const MAC = /mac|iphone|ipad/i.test(navigator.platform || "");

/** The keys held as a card was pressed, as layout.show takes them. */
const keysOf = (ev: { altKey: boolean; shiftKey: boolean; ctrlKey: boolean; metaKey: boolean }) => ({
  alt: ev.altKey,
  shift: ev.shiftKey,
  ctrl: ev.ctrlKey,
  meta: ev.metaKey,
});

function foldsKept(): Set<string> {
  try {
    const v = JSON.parse(localStorage.getItem(FOLD_KEY) || "null") as unknown;
    if (Array.isArray(v)) return new Set(v.map(String));
  } catch {
    // (none kept, or this browser keeps nothing here: the default)
  }
  return new Set(["Saved", "Closed"]);
}

export class MonitorApp {
  private home: Home | null = null;
  private seen: { home: Home | null; at: Record<string, number> } = { home: null, at: {} };
  private shown: MonShown = { focused: null, open: [] };
  private avatar = "simple";
  private readonly folded = foldsKept();
  private readonly got = new Map<string, { sig: string; data: MonData | null }>();
  private readonly inSight = new Set<string>();
  private timer: ReturnType<typeof setTimeout> | undefined;
  private busy = false;
  private last = -Infinity;
  private readonly root: Root;
  private readonly sight: IntersectionObserver | null;
  private readonly stops: (() => void)[] = [];
  /** What the rules read: the home followed, what the reader has seen of it. */
  readonly ctx: MonCtx;
  private readonly host: MonitorHost;

  constructor(
    private readonly lighthouse: LighthouseFirstParty,
    box: HTMLElement,
  ) {
    this.root = createRoot(box);
    this.ctx = Object.defineProperties({ now: () => Date.now() / 1000 } as MonCtx, {
      home: { get: () => this.home! },
      seenAt: { get: () => this.seenAt() },
    });
    this.sight =
      "IntersectionObserver" in window
        ? new IntersectionObserver(
            (entries) => {
              for (const e of entries) {
                const k = (e.target as HTMLElement).dataset.key!;
                if (e.isIntersecting) this.inSight.add(k);
                else this.inSight.delete(k);
              }
              this.fetchSoon();
            },
            { rootMargin: "200px 0px" }, // (each column scrolls on its own)
          )
        : null;
    this.host = {
      ctx: this.ctx,
      besideKey: MAC ? "⌘" : "Ctrl",
      observe: (n) => this.sight?.observe(n),
      unobserve: (n, k) => {
        this.sight?.unobserve(n);
        this.inSight.delete(k);
      },
      foldSection: (name) => this.fold(name),
      show: (g, a, ev) => void this.show(g, a, keysOf(ev)),
      // a Mac's Ctrl+click (a right click, no click after it): beside the one shown, as the list's rows open it
      showBeside: (g: Gatherer, a: Actor, ev: MouseEvent) => {
        if (!MAC || !ev.ctrlKey) return;
        ev.preventDefault();
        void this.show(g, a, { ctrl: true });
      },
      avatarMode: () => this.avatar,
    };
  }

  /** Everything it follows, followed: the home, what the page shows, the look. */
  start(): void {
    this.stops.push(
      followHome(this.lighthouse, (home) => {
        this.home = home;
        this.draw();
      }),
    );
    const shown = this.lighthouse.system.layout.watch((item) => {
      const s = ((item as { shown?: { group: string; item: string; focus: boolean }[] }).shown || []).map(
        (i) => [i.group, i.item, i.focus] as const,
      );
      const f = s.find((i) => i[2]);
      this.shown = { focused: f ? ([f[0], f[1]] as const) : null, open: s.map((i) => [i[0], i[1]] as const) };
      this.draw();
    });
    const theme = this.lighthouse.ui.theme((item) => {
      const t = item as { mode?: string; avatar?: string } | null;
      if (!t) return;
      document.documentElement.dataset.theme = t.mode === "light" ? "light" : "dark";
      const avatar = t.avatar === "acting" ? "acting" : "simple";
      if (avatar === this.avatar) return;
      this.avatar = avatar;
      this.draw();
    });
    this.stops.push(
      () => shown.close(),
      () => theme.close(),
    );
  }

  stop(): void {
    for (const s of this.stops.splice(0)) s();
    clearTimeout(this.timer);
    this.sight?.disconnect();
    this.root.unmount();
  }

  private seenAt(): Record<string, number> {
    if (this.seen.home !== this.home) this.seen = { home: this.home, at: this.home ? seenOf(this.home) : {} };
    return this.seen.at;
  }

  /** What a card shows of its actor's turn is read again when this changes. */
  private sigOf = (a: Actor) => `${a.last}|${a.events}|${statusOf(this.ctx, a)[0]}`;

  /** Drawn as it is now, at once (what the browser shows next has it). */
  draw(): void {
    if (!this.home) return;
    const m = buildMonitor(this.ctx, this.shown, { folded: this.folded, got: this.got, avatarMode: this.avatar });
    flushSync(() => this.root.render(<Monitor m={m} host={this.host} />));
    this.fetchSoon();
  }

  private fold(name: string): void {
    if (this.folded.has(name)) this.folded.delete(name);
    else this.folded.add(name);
    try {
      localStorage.setItem(FOLD_KEY, JSON.stringify([...this.folded]));
    } catch {
      // (kept for this page alone)
    }
    this.draw();
  }

  /** A card's actor shown, as a click on its row shows it: the overlay closed first, then shown where the page's tab
   * rules say (the keys held). Not shown (gone since): said. */
  private async show(g: Gatherer, a: Actor, keys: Record<string, boolean>): Promise<void> {
    void this.lighthouse.ui.close();
    try {
      await this.lighthouse.system.layout.show(g.name, a.channel, { keys });
    } catch (e) {
      void this.lighthouse.system.notify.say(`Not shown: ${(e as Error).message}`).catch(() => {});
    }
  }

  // What each card in sight shows of its actor's turn, read for those changed since (BATCH at a time).
  private fetchSoon(soon = 150): void {
    if (this.timer || this.busy || !this.inSight.size) return;
    this.timer = setTimeout(() => void this.load(), Math.max(soon, GAP - (performance.now() - this.last)));
  }

  private async load(): Promise<void> {
    this.timer = undefined;
    const home = this.home;
    if (!home) return;
    const stale: { k: string; sig: string; ask: [string, string, string | null] }[] = [];
    for (const g of home.gatherers)
      for (const a of g.agents) {
        const k = key(g.name, a.channel),
          had = this.got.get(k);
        if (this.inSight.has(k) && (!had || had.sig !== this.sigOf(a)))
          stale.push({ k, sig: this.sigOf(a), ask: [g.name, a.channel, a.cwd || null] });
      }
    if (!stale.length) return;
    const batch = stale.slice(0, BATCH);
    this.busy = true;
    this.last = performance.now();
    try {
      const got = (await this.lighthouse.request("cards", { actors: batch.map((b) => b.ask) })) as {
        actors?: MonData[];
      };
      batch.forEach((b, i) => {
        const d = (got.actors || [])[i];
        this.got.set(b.k, { sig: b.sig, data: d && !d.error ? d : null });
      });
    } catch {
      // tried again once it changes
      for (const b of batch) this.got.set(b.k, { sig: b.sig, data: this.got.get(b.k)?.data || null });
    } finally {
      this.busy = false;
    }
    this.draw();
    if (stale.length > batch.length) this.fetchSoon(0);
  }
}
