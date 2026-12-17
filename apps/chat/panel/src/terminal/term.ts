// A session's terminal in the page: its interactive process, run by the platform in a pseudo-terminal (sessions.py's
// `terminal`), drawn by xterm.js (vendored: index.html's <!--VENDOR-->, `window.Terminal`) -- one for each session a pane
// shows (each pane its own), its node kept across the page's draws (moved, never made again), so what it shows, its
// scroll and its focus stay; let go of once no pane shows its session (termsKept). What the process prints comes on a
// stream of its own; what is typed goes to it in order.
//
// Through the page's `lighthouse` alone (core/features/lighthouse.ts: DESIGN.md, "The end", step 3), as a first party panel
// reaches an agent's terminal -- the system tier's agents.terminal (opened, and what it prints: from all that is kept,
// then as it comes), agents.type (bytes, as typed) and agents.resize -- not the page's own routes: moved into Chat's
// frame (step 4), it is the same code over the panel's connection.
import { terminalFont, terminalFontSize } from "@lighthouse/tokens";
import type { LighthouseStream } from "@lighthouse/protocol";
import type { Actor, Home, Session } from "../core/api/types";
import { lighthouse, shell } from "../core/features";
import { linkOpened } from "../frame/links";
import { harnessOf } from "../core/model/harness";
import { state } from "../core/page/state";

interface XTerm {
  cols: number;
  rows: number;
  options: { theme: unknown };
  open(el: HTMLElement): void;
  focus(): void;
  reset(): void;
  write(data: Uint8Array | string): void;
  dispose(): void;
  loadAddon(addon: unknown): void;
  onData(f: (d: string) => void): void;
  onResize(f: (size: { cols: number; rows: number }) => void): void;
}
interface Fit {
  fit(): void;
  proposeDimensions(): { cols: number; rows: number } | undefined;
}
declare global {
  interface Window {
    Terminal?: new (options: object) => XTerm;
    FitAddon?: { FitAddon: new () => Fit };
    WebglAddon?: { WebglAddon: new () => { onContextLoss(f: () => void): void; dispose(): void } };
  }
}

/** The actor whose terminal it is, as far as it is read here. */
export type TermActor = Pick<Actor, "channel"> &
  Partial<Pick<Actor, "harness">> & { session?: Partial<Pick<Session, "session_id" | "terminal" | "harness">> | null };

/** What a terminal asks of the page: the actor of session `sid` as a pane shows it, its group, the page's data loaded
 * again, a link clicked in it; and the session the page's own pane shows (`term`, below). Through
 * the page's shell's and the panes' parts of the page's core (core/features/). */
const host = {
  info: (sid: string): TermActor | null => shell.paneInfo(shell.paneWith(sid)),
  gatherer: (sid: string): string | null => shell.paneWith(sid)?.g || null,
  home: (): Home | null => state.home as Home | null,
  refresh: () => shell.render(true),
  linkClicked: (uri: string, ev: MouseEvent): boolean => linkOpened(uri, ev, false),
  here: (): string | null => (state.selected ? state.selected[1] : null),
};

// The terminal's colors: the page's terminal colors, and a 16-color palette for each theme made from them.
const ANSI = {
  dark: {
    black: "#3a3935",
    red: "#ff6b80",
    green: "#4eba65",
    yellow: "#e8b600",
    blue: "#7cb7ff",
    magenta: "#e58fb6",
    cyan: "#4fc1c9",
    white: "#c3c2b7",
    brightBlack: "#8f8c84",
    brightRed: "#ff8fa0",
    brightGreen: "#7fd492",
    brightYellow: "#f2cc3a",
    brightBlue: "#a6cdff",
    brightMagenta: "#f0a8c8",
    brightCyan: "#7fd8de",
    brightWhite: "#ecebe7",
    selectionBackground: "rgba(124,183,255,.28)",
  },
  light: {
    black: "#2b2a27",
    red: "#cf3a50",
    green: "#2f9a4c",
    yellow: "#a87700",
    blue: "#2468c8",
    magenta: "#b8437a",
    cyan: "#13858d",
    white: "#a09d95",
    brightBlack: "#6f6c65",
    brightRed: "#a5293d",
    brightGreen: "#1b6b34",
    brightYellow: "#8a6200",
    brightBlue: "#1a4f9c",
    brightMagenta: "#8f2f5d",
    brightCyan: "#0e6870",
    brightWhite: "#55544f",
    selectionBackground: "rgba(36,104,200,.20)",
  },
};

export function xtermTheme() {
  const css = getComputedStyle(document.documentElement),
    v = (n: string) => css.getPropertyValue(n).trim();
  const ink = v("--term-ink");
  return {
    ...ANSI[css.colorScheme === "dark" ? "dark" : "light"],
    background: v("--term-bg"),
    foreground: ink,
    cursor: ink,
    cursorAccent: v("--term-bg"),
  };
}

/** The screen a session's terminal runs in, as its harness says (harness_kit's `fullscreen`): its full screen, which
 * scrolls by sending each wheel tick to the harness, which redraws; or its classic one, inline, printed into xterm's own
 * scrollback and scrolled here. */
export const fullscreenFor = (home: Home | null, info: TermActor): boolean =>
  (harnessOf(home, info.harness || info.session?.harness) as { fullscreen?: boolean } | null)?.fullscreen !== false;

// A mouse report for the pointer moving with no button held (SGR: ESC [ < b;x;y M, motion bit 32, button 3): with
// any-motion tracking on, every move over the terminal is one, and each would share the one-at-a-time input with the
// wheel. The harness is given clicks, drags and the wheel, not the bare moves.
// eslint-disable-next-line no-control-regex -- a terminal's escape (ESC [ <), matched
const BARE_MOVE = /\x1b\[<(\d+);\d+;\d+M/g;
const dropBareMoves = (d: string) =>
  d.includes("\x1b[<") ? d.replace(BARE_MOVE, (m, b) => (+b & 32 && (+b & 3) === 3 ? "" : m)) : d;

/** What agents.terminal's stream gives: what the process printed (`data`, ending at byte `at`; `reset`: from all that
 * is kept, a full screen drawn again), then its end: {exit: its code}, or {exit: null, none: true} (it had none). */
export interface TermItem {
  data?: Uint8Array;
  at?: number;
  reset?: boolean;
  exit?: number | null;
  none?: boolean;
}

/** How long after its stream goes (the platform restarting) a terminal is listened to again, as a stream of the
 * page's was: a try fails at once while the page's connection is closed, and waits for it while it opens. */
export const AGAIN_MS = 1000;

/** A session's terminal: whose (`sid`), its xterm and node, its stream, how it went. */
export interface Term {
  sid: string;
  xterm: XTerm;
  fit: Fit;
  host: HTMLElement & { agFocus?: () => void };
  es: Pick<LighthouseStream<unknown>, "close"> | null;
  opened: boolean;
  exited: number | null;
  unsent: string;
  sending: boolean;
  error: string;
  tried: boolean;
}

const terms = new Map<string, Term>();

/** The terminal of `sid`, if one is kept. */
export const termOf = (sid: string): Term | null => terms.get(sid) ?? null;

/** For the list's following of a codex session renamed to its thread (features/list/seen.js): the terminal of the
 * session the page's own pane shows -- given the new id, its stream let go of, to be listened to again under it. */
export const term = {
  get sid(): string | null {
    const sid = host.here();
    return sid && terms.has(sid) ? sid : null;
  },
  set sid(to: string | null) {
    const from = host.here(),
      t = from ? terms.get(from) : undefined;
    if (!t || !to || to === from) return;
    terms.delete(from!);
    t.es?.close();
    t.es = null;
    t.sid = to;
    terms.set(to, t);
  },
  get es(): Term["es"] {
    const sid = host.here();
    return (sid && terms.get(sid)?.es) || null;
  },
  set es(es: Term["es"]) {
    const t = this.sid ? terms.get(this.sid) : undefined;
    if (t && !es) {
      t.es?.close();
      t.es = null;
    }
  },
};

// A link in the terminal clicked (one a program marks as a link): in a Browser of the actor's task, as a link in a message
// (the page's linkClicked); else as xterm would, the address asked about first.
const linksOf = (t: () => Term | undefined) => ({
  activate(ev: MouseEvent, uri: string) {
    const sid = t()?.sid;
    if (sid && host.linkClicked(uri, ev)) return;
    if (!confirm(`Do you want to navigate to ${uri}?\n\nWARNING: This link could potentially be dangerous`)) return;
    const w = window.open();
    if (w) {
      try {
        w.opener = null;
      } catch {
        /* as it is */
      }
      w.location.href = uri;
    }
  },
});

/** The terminal of `sid`: the one kept, or a new one. */
export function termFor(sid: string): Term {
  const kept = terms.get(sid);
  if (kept) return kept;
  const made: { t?: Term } = {};
  const xterm = new window.Terminal!({
    cursorBlink: true,
    fontSize: terminalFontSize,
    scrollback: 5000,
    allowProposedApi: false,
    linkHandler: linksOf(() => made.t),
    fontFamily: terminalFont,
    theme: xtermTheme(),
  });
  const fit = new window.FitAddon!.FitAddon();
  xterm.loadAddon(fit);
  const node: Term["host"] = Object.assign(document.createElement("div"), { className: "xterm-host" });
  node.dataset.refocus = "1";
  node.agFocus = () => xterm.focus();
  const me: Term = {
    sid,
    xterm,
    fit,
    host: node,
    es: null,
    opened: false,
    exited: null,
    unsent: "",
    sending: false,
    error: "",
    tried: false,
  };
  made.t = me;
  terms.set(sid, me);
  // to the session by its id now, not the one it opened under: a session renamed since is typed to under its new one
  xterm.onData((d) => {
    d = dropBareMoves(d);
    if (d && terms.get(me.sid) === me) termType(me, d);
  });
  xterm.onResize(({ cols, rows }) => {
    if (terms.get(me.sid) === me && termRunning(me.sid))
      lighthouse.system.agents.resize(me.sid, cols, rows).catch(() => {});
  });
  new ResizeObserver(() => {
    if (!node.isConnected || !node.clientWidth) return;
    try {
      fit.fit();
    } catch {
      /* not shown yet */
    }
  }).observe(node);
  return me;
}

/** The terminals of sessions `sids` kept (those the panes show), every other let go of: its stream closed, its xterm
 * gone. */
export function termsKept(sids: Iterable<string>): void {
  const keep = new Set(sids);
  for (const [sid, t] of [...terms]) {
    if (keep.has(sid)) continue;
    terms.delete(sid);
    t.es?.close();
    t.xterm.dispose();
  }
}

/** Every terminal kept: its colours, as the page's theme changes. */
export const eachTerm = (): Term[] => [...terms.values()];

/** Drawn with WebGL where the browser has it: far faster than the DOM when the whole screen is redrawn, as full screen
 * does on every scroll. Without it, or once its context is lost, the DOM draws. */
export function termWebgl(t: Term): void {
  if (!window.WebglAddon) return;
  try {
    const gl = new window.WebglAddon.WebglAddon();
    gl.onContextLoss(() => gl.dispose());
    t.xterm.loadAddon(gl);
  } catch {
    /* no WebGL here: the DOM draws */
  }
}

const termRunning = (sid: string): boolean => {
  const info = host.info(sid);
  return !!(info && info.channel === sid && info.session && info.session.terminal);
};

/** What is typed, to the process, in order: one request at a time (two at once could arrive swapped), and what is typed
 * while one is on its way goes together in the next -- fast typing is a few requests, not a queue. */
function termType(t: Term, data: string) {
  if (!termRunning(t.sid)) return;
  t.unsent += data;
  if (!t.sending) void termSend(t);
}

const UTF8 = new TextEncoder();

async function termSend(t: Term) {
  t.sending = true;
  while (t.unsent && terms.get(t.sid) === t) {
    // each batch to the session's id when it goes, as typed (UTF-8)
    const data = t.unsent,
      sid = t.sid;
    t.unsent = "";
    try {
      await lighthouse.system.agents.type(sid, UTF8.encode(data));
    } catch {
      /* the terminal is gone: its end shows */
    }
  }
  t.sending = false;
}

/** What the process prints: everything kept at first (a page that comes back sees the screen), then as it comes. Its
 * size, once its xterm is drawn: the terminal open now resized to it (one opened elsewhere: a message sent); before,
 * left as it is (0 x 0) till the view is fitted. */
export function termListen(sid: string): void {
  const t = terms.get(sid);
  if (!t || t.es || window.AG_SNAPSHOT) return;
  void termFollow(t, sid, t.opened ? t.xterm.cols : 0, t.opened ? t.xterm.rows : 0);
}

/** agents.terminal followed for `t` (opened first, `open`): each item written to its xterm -- what is kept drawn anew
 * where it starts over -- its end said; listened to again a moment after the page's connection goes (or the stream
 * ends with no end of the process's), as a page's stream was. Settled once it is open (its first item: what is kept,
 * at once) or did not open: then `t.error` says why (`open`), or its end is shown. */
function termFollow(
  t: Term,
  sid: string,
  cols: number,
  rows: number,
  open?: { fullscreen: boolean; group?: string },
): Promise<void> {
  const s = lighthouse.system.agents.terminal(
    sid,
    cols,
    rows,
    open ? { open: true, fullscreen: open.fullscreen, ...(open.group ? { group: open.group } : {}) } : {},
  );
  t.es = s;
  const mine = () => t.es === s && t.sid === sid && terms.get(sid) === t;
  let ended = false;
  return new Promise<void>((settled) => {
    s.on((got) => {
      const item = got as TermItem;
      settled();
      if (!mine() || ended) return;
      if ("exit" in item) {
        ended = true;
        s.close();
        t.es = null;
        if (!item.none) {
          t.exited = item.exit ?? -1; // (its code unknown: ended all the same)
          t.xterm.write("\r\n\x1b[2m[the session's process ended]\x1b[0m\r\n");
        } else if (t.exited === null) t.exited = -1; // gone before it was listened to: ended all the same
        host.refresh();
        return;
      }
      if (item.reset) t.xterm.reset();
      if (item.data && item.data.length) t.xterm.write(item.data);
    });
    void s.done.then((error) => {
      settled();
      if (!mine() || ended) return;
      t.es = null;
      if (!error || (error as { kind?: string }).kind === "gone") {
        // the page's connection went (the platform restarted), or the stream ended with no end of the process's:
        // listened to again, from all that is kept
        setTimeout(() => {
          if (terms.get(sid) === t && t.sid === sid && t.exited === null && !t.error) termListen(sid);
        }, AGAIN_MS);
        return;
      }
      if (open)
        t.error = error.message; // did not open: why (its caller draws it)
      else {
        if (t.exited === null) t.exited = -1; // refused: no terminal to listen to
        host.refresh();
      }
    });
  });
}

/** The session's terminal opened, at the size its node was just fitted to: agents.terminal, `open` -- one not started
 * here by its group -- and followed at once, not once the list says it runs: one that ends straight away (its harness
 * refusing to start) shows what it printed and its end, with "Open again", rather than "Opening the terminal…" for
 * good. */
export async function termOpen(info: TermActor): Promise<void> {
  const t = termFor(info.channel),
    xterm = t.xterm;
  t.tried = true;
  const dims = t.fit?.proposeDimensions() || { cols: 120, rows: 32 };
  t.error = "";
  t.exited = null;
  t.es?.close(); // (one followed still: the one opened in its place)
  t.es = null;
  const group = info.session ? undefined : host.gatherer(info.channel) || undefined;
  await termFollow(t, info.channel, dims.cols, dims.rows, { fullscreen: fullscreenFor(host.home(), info), group });
  await host.refresh();
  if (termRunning(info.channel) && (xterm.cols !== dims.cols || xterm.rows !== dims.rows))
    // fitted again meanwhile
    lighthouse.system.agents.resize(info.channel, xterm.cols, xterm.rows).catch(() => {});
  xterm.focus();
}

/** Once its node is on the page (after the page's draw): opened there the first time, then fitted to it. */
export function termPlaced(t: Term, then?: () => void): void {
  requestAnimationFrame(() => {
    if (!t.host.isConnected) return;
    if (!t.opened) {
      t.xterm.open(t.host);
      t.opened = true;
      termWebgl(t);
    }
    try {
      t.fit.fit();
    } catch {
      /* not shown */
    }
    then?.();
  });
}
