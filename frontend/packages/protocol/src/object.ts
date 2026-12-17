// The `lighthouse` object made of the definition's calls (definition.ts): each call a member, `lighthouse.<part>.<what>`, its
// arguments bound as the definition orders them -- what the panel kit (lighthouse.js), the page's own client (the
// compositor's core/lighthouse/lighthouse.ts) and the fake Lighthouse (the kit's testing.ts) each build theirs with, over their own
// way of answering it. And what the kit adds of its own over those calls, written once for each of them:
// `agents.tell` and `events.on`.
import { bindArgs, pickAgent } from "./args.ts";
import { camel, type CallDef } from "./definition.ts";
import { raiseApart, type LighthouseStream } from "./stream.ts";

/** A call as an object's member: `js` its name as its caller names it ("lighthouse.agents.send"); its required
 * parameters its arguments, in order, then its optional ones in one object (bindArgs) -- a stream's last argument, a
 * function, each of its items'. Answered by `ask` (its answer), or, answered by a stream, by `stream`. */
export function bindCall(
  js: string,
  def: CallDef,
  ask: (args: Record<string, unknown>) => Promise<unknown>,
  stream: (args: Record<string, unknown>) => LighthouseStream<unknown>,
): (...got: unknown[]) => unknown {
  return function (...got: unknown[]) {
    const each = def.stream && typeof got[got.length - 1] === "function" ? (got.pop() as (v: unknown) => void) : null;
    let args: Record<string, unknown>;
    try {
      args = bindArgs(js, def.params, got);
    } catch (e) {
      if (def.stream) throw e;
      return Promise.reject(e);
    }
    if (!def.stream) return ask(args);
    const s = stream(args);
    return each ? s.on(each) : s;
  };
}

/** Each of `calls` made a member of `into` by `make` -- "agents.send" its `agents.send`, "ui.native_place" its
 * `ui.nativePlace` -- each part made if it is not there: `into`. */
export function bindParts(
  into: Record<string, unknown>,
  calls: Readonly<Record<string, CallDef>>,
  make: (name: string, def: CallDef) => unknown,
): Record<string, unknown> {
  for (const [name, def] of Object.entries(calls)) {
    const [part, what] = name.split(".");
    if (!into[part]) into[part] = {};
    (into[part] as Record<string, unknown>)[camel(what)] = make(name, def);
  }
  return into;
}

/** What `events.on` needs of the connection its calls go over: whether it is open, and a word once it opens again. */
export interface Reopening {
  readonly isOpen: boolean;
  /** `fn` called once when it next opens: what stops that. */
  whenOpen(fn: () => void): () => void;
}

interface Subscribing {
  events: {
    subscribe(
      types: unknown[],
      options: Record<string, unknown>,
      each: (ev: unknown) => void,
    ): LighthouseStream<unknown>;
  };
}

/** `lighthouse.events.on`: fn(event) for each event of `types` as it is stored, those after `after` first -- its place
 * kept, subscribed again once `link` opens again (the platform restarted) or a second after its stream ends; a
 * refusal (it never will) said on the console, and not tried again. */

export function follow(
  o: Subscribing,
  types: unknown[],
  fn: (event: Record<string, unknown>) => void,
  opts: { agent?: string; channel?: string; after?: number } | null | undefined,
  link: Reopening,
): { close(): void; readonly position: number } {
  if (typeof fn !== "function") throw new TypeError("lighthouse.events.on: a function, please");
  const p = opts || {};
  const one = pickAgent("lighthouse.events.on", p); // (before anything is subscribed: an `agent` given must be one)
  let position = Number(p.after) || 0,
    closed = false,
    s: LighthouseStream<unknown> | null = null,
    waiting: (() => void) | null = null;
  function start() {
    if (closed) return;
    s = o.events.subscribe(types, { after: position, channel: one || undefined }, (item) => {
      const ev = item as Record<string, unknown> | null;
      if (closed || !ev) return;
      if (typeof ev.row_id === "number") {
        if (ev.row_id <= position) return;
        position = ev.row_id;
      }
      try {
        fn(ev);
      } catch (e) {
        raiseApart(e);
      }
    });
    void s.done.then((error) => {
      if (closed) return;
      const kind = error && (error as { kind?: string }).kind;
      if (kind && kind !== "gone") {
        console.error(error); // refused: it never will
        return;
      }
      if (link.isOpen) setTimeout(start, 1000);
      else
        waiting = link.whenOpen(() => {
          waiting = null;
          start();
        });
    });
  }
  start();
  return {
    close() {
      closed = true;
      if (waiting) waiting();
      waiting = null;
      if (s) s.close();
    },
    get position() {
      return position;
    },
  };
}

interface Telling {
  agents: { attached(): Promise<unknown[]> };
  events: { insert(events: unknown[], options: Record<string, unknown>): Promise<unknown> };
}

/** `lighthouse.agents.tell`: `text` in the context of the agent `agent`, or of each attached one -- a context_stream
 * from `source` (else `label`, the app's), at `timestamp` (else now), stored once by its `id`. */
export async function tell(
  o: Telling,
  text: string,
  opts:
    | { agent?: string; channel?: string; source?: string; author?: string; timestamp?: number; id?: string }
    | null
    | undefined,
  label: string,
): Promise<void> {
  const p = opts || {};
  const stream = String(p.source || label || "app");
  const payload: Record<string, unknown> = { stream, author: String(p.author || stream), text: String(text) };
  if (typeof p.timestamp === "number") payload.timestamp = p.timestamp; // (its own time: placed there)
  const event = { type: "context_stream", payload, ...(p.id ? { id: String(p.id) } : {}) }; // (an id: stored once)
  const one = pickAgent("lighthouse.agents.tell", p); // (an `agent` given: its id; `channel` alone: as before)
  const channels = one ? [String(one)] : await o.agents.attached();
  for (const channel of channels) await o.events.insert([event], { channel });
}
