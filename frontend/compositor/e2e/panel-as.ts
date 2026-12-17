// An app's panel's own connection to Lighthouse (its WebSocket, /_lighthouse/ws on the app's own origin) routed through a
// browser test, once for a page and an app (`panelRouted`), each helper adding to it: the home it follows (home.watch)
// changed on its way as a test's `homes` make it, calls answered or taken here (each kept), answers changed on their
// way back; the rest passed on. The Launcher's (launcher.ts) and the Sidebar's (sidebar.ts: the list of actors, whose
// calls list-calls.ts takes, whose home a test's homeAs changes). The home followed is kept here as the server sends it,
// its changes made into it as every follower makes them (applyHomePatch): those of another base, or that don't fit it,
// passed on as they came and the home let go of -- the panel's own follower asks for the whole home again where they
// don't fit its own, as for any follower.
import type { Page, WebSocketRoute } from "@playwright/test";
import { applyHomePatch, PatchError } from "@lighthouse/protocol";
import type { HomeChange } from "../src/core/model/types";
import { appOrigin, PASS, Refusal, type CallGo } from "./test";

type Args = Record<string, unknown>;
type Home = Record<string, unknown>;
/** A stream's home as the server sent it, and its version. */
type Held = { home: Home; v: unknown };

export interface PanelRouted {
  /** each call answered here (by `answers`), in order */
  calls: { call: string; args: Args }[];
  /** the latest home the platform sent sent again, as the homes make it now */
  again(): void;
  /** each home handed the panel, as the homes made it, latest last */
  homes: Home[];
  /** the home held still, once the panel has one: the platform's changes not handed it (as the page's stream
   * held back) -- till let go: `anew()` */
  still: boolean;
  /** the home followed anew: let go of if held still, each home.watch ended on its way, as the platform ends one --
   * the panel's follower asks for it again (a second on), whole, as the platform has it now */
  anew(): void;
}
/** The route of one app's panel's connection, for a page: what each helper added to it. */
interface Routed extends PanelRouted {
  /** what the home followed is passed through, in turn */
  change: ((home: Home) => Home)[];
  /** calls answered here: fn(args) -> the value (PASS: passed on after all, kept still); thrown, refused */
  answers: Record<string, (args: Args) => unknown>;
  /** calls taken here: fn(call, args, go) -> true if it took it (and then passes, answers or refuses it, or never) */
  takers: ((call: string, args: Args, go: CallGo) => boolean)[];
  /** the platform's answers changed on their way back: fn(call, args, value) -> the value */
  replies: ((call: string, args: Args, value: unknown) => unknown)[];
  socket: WebSocketRoute | null;
  watches: Map<number, Held | null>;
  hand(id: number, held: Held): void;
}
const routes = new WeakMap<Page, Map<string, Promise<Routed>>>();

/** App `app`'s panel's connection routed for this page (set before the page opens): once, each helper adding to it. */
export function panelRouted(page: Page, app: string): Promise<Routed> {
  let mine = routes.get(page);
  if (!mine) routes.set(page, (mine = new Map()));
  const had = mine.get(app);
  if (had) return had;
  const made = route(page, app);
  mine.set(app, made);
  return made;
}

async function route(page: Page, app: string): Promise<Routed> {
  const r: Routed = {
    calls: [],
    homes: [],
    still: false,
    change: [],
    answers: {},
    takers: [],
    replies: [],
    socket: null,
    watches: new Map(),
    hand: (id, held) => {
      // (each home a copy to the changes: a test's change changes what it is given, which the server's must not be)
      // (a change that cannot change this home -- it throws -- leaves it as it came)
      const home = r.change.reduce((h, f) => {
        try {
          return f(structuredClone(h));
        } catch {
          return h;
        }
      }, structuredClone(held.home));
      r.homes.push(home);
      r.socket?.send(JSON.stringify({ stream: id, item: { home, v: held.v } }));
    },
    again: () => {
      for (const [id, held] of r.watches) if (held) r.hand(id, held);
    },
    anew: () => {
      r.still = false;
      for (const id of [...r.watches.keys()]) {
        r.watches.delete(id);
        r.socket?.send(JSON.stringify({ stream: id }));
      }
    },
  };
  const host = new URL(appOrigin(app)).host; // (its origin http://, its connection ws://)
  await page.routeWebSocket(
    (url) => url.host === host && url.pathname === "/_lighthouse/ws",
    (ws) => {
      const server = ws.connectToServer();
      const asked = new Map<number, { call: string; args: Args }>(); // this connection's calls, by id
      r.socket = ws;
      r.watches.clear();
      ws.onMessage((m) => {
        const c = typeof m === "string" ? (JSON.parse(m) as { id?: number; call?: string; args?: Args }) : null;
        if (!c || c.id === undefined || !c.call) return server.send(m);
        const id = c.id,
          call = c.call,
          args = c.args || {};
        asked.set(id, { call, args });
        const go: CallGo = {
          pass: (own) => server.send(own ? JSON.stringify({ ...c, args: own }) : m),
          answer: (value) => ws.send(JSON.stringify({ reply: id, value: value ?? null })),
          refuse: (kind, message) => ws.send(JSON.stringify({ reply: id, error: kind, message })),
          stream: (item) => {
            ws.send(JSON.stringify({ reply: id, stream: true }));
            ws.send(JSON.stringify({ stream: id, item }));
          },
        };
        const answer = r.answers[call];
        if (answer) {
          r.calls.push({ call, args });
          try {
            const value = answer(args);
            if (value !== PASS) return go.answer(value);
          } catch (e) {
            return go.refuse(e instanceof Refusal ? e.kind : "refused", String((e as Error).message || e));
          }
        }
        if (r.takers.some((take) => take(call, args, go))) return;
        if (call === "home.watch") r.watches.set(id, null);
        go.pass();
      });
      server.onMessage((m) => {
        const got =
          typeof m === "string"
            ? (JSON.parse(m) as { stream?: unknown; reply?: number; value?: unknown; item?: Record<string, unknown> })
            : null;
        if (got && got.reply !== undefined && "value" in got && r.replies.length) {
          const c = asked.get(got.reply);
          if (c) {
            const value = r.replies.reduce((v, change) => change(c.call, c.args, v), got.value);
            return ws.send(JSON.stringify({ ...got, value }));
          }
        }
        const id = typeof got?.stream === "number" ? got.stream : null;
        if (id !== null && r.still && r.watches.get(id) && got?.item) return; // (held still: not handed it)
        if (id !== null && r.watches.has(id) && got?.item && r.change.length) {
          const it = got.item as { home?: Home; changes?: HomeChange[]; v?: unknown; base?: unknown };
          const had = r.watches.get(id);
          let home = it.home ?? null;
          if (!home && had && Array.isArray(it.changes) && it.base === had.v)
            try {
              home = applyHomePatch(had.home, it.changes);
            } catch (e) {
              if (!(e instanceof PatchError)) throw e;
            }
          if (!home) {
            // not of the home held: passed on as it came, the home let go of (module doc)
            r.watches.set(id, null);
            ws.send(m);
            return;
          }
          const held = { home, v: it.v };
          r.watches.set(id, held);
          r.hand(id, held);
          return;
        }
        ws.send(m);
      });
    },
  );
  return r;
}

/** App `app`'s panel's connection routed (set before the page opens): the home it follows passed through `home`, the
 * calls named in `answers` answered by them -- fn(args) -> the value (PASS: passed on after all, kept still); thrown (a
 * Refusal: by its kind), refused. */
export async function panelAs(
  page: Page,
  app: string,
  opts: { home?: (home: Home) => Home; answers?: Record<string, (args: Args) => unknown> },
): Promise<PanelRouted> {
  const r = await panelRouted(page, app);
  if (opts.home) r.change.push(opts.home);
  Object.assign(r.answers, opts.answers || {});
  return r;
}
