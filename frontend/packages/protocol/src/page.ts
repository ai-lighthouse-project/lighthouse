// A panel and the page around it: the messages between a panel's frame and the platform's page, by postMessage to the
// page's origin alone -- the `ui` calls that act on the page in front of the user, and the kit's own ("_..."); the page's
// answers; and what the page tells the panel on its own. The page's side is frontend/compositor's features/apps/host.ts.
//
//   panel -> page   {ag: 1, id, op, args}          a call (`op`: a `ui` call's name, a system call of the page's, or
//                                                  the kit's own: OPS), answered;
//                   {ag: 1, id, op, args, stream: true}   a stream of the page's (the system tier's layout.watch,
//                                                  notify.system), closed by the panel with `_close` {id}
//                   {ag: 1, op, args}              told, not answered
//   page -> panel   {ag: 1, re, ok: true, value}   a call's answer (a popup's MessagePort with it, where it hands one)
//                   {ag: 1, re, ok: false, error}  its refusal
//                   {ag: 1, re, item}              a stream's item, as it comes
//                   {ag: 1, re, end: true, error?} its end (failed: `error`), from the page's side
//                   {ag: 1, push, value}           told on its own: PUSHES
import { failure } from "./errors.ts";
import { makeStream, type LighthouseStream } from "./stream.ts";

/** What marks a message as one of these (any other message on the window is not). */
export const MARK = 1;

/** The kit's own calls of the page's: the panel's hello (`_hello`, its instance and what the page serves) and its
 * connection's id told (`_ready`); its page drawn as the page's theme says, once connected (`_drawn`: the page shows
 * its frame from then on); a key or a press it leaves to the page (`_key`, `_pressed`); a popup's (1.3); a stream of
 * the page's no longer wanted (`_close` {id}); what shows of it laid out to (`_visible` {n}: the push "visible"). */
export const OPS = [
  "_hello",
  "_ready",
  "_drawn",
  "_key",
  "_pressed",
  "_popup_close",
  "_popup_hover",
  "_popup_size",
  "_close",
  "_visible",
] as const;

/** What the page tells a panel on its own: its theme, the agent in focus, the group's actors, a native page's still
 * picture, the panel's mode (1.3), the room its buttons take at its top right, a popup's place or end, a popup opened;
 * what its pane shows of its frame while a bar beside it is dragged ({value: {w, h, endX, endY} | null, n}: the kit
 * lays the panel's page out to it, and says so, `_visible` {n}). */
export const PUSHES = [
  "theme",
  "selection",
  "actors",
  "still",
  "mode",
  "corner",
  "popup",
  "opened",
  "visible",
] as const;
export type Push = (typeof PUSHES)[number];

/** A panel's message to the page. */
export interface ToPage {
  ag: typeof MARK;
  id?: number;
  op: string;
  args: Record<string, unknown>;
  /** a stream of the page's, its items to come as {re, item} */
  stream?: boolean;
}

/** The page's message to a panel. */
export interface FromPage {
  ag: typeof MARK;
  re?: number;
  ok?: boolean;
  value?: unknown;
  error?: string;
  /** an item of the panel's stream `re`; its end (with `error`, failed) */
  item?: unknown;
  end?: boolean;
  /** a refusal's kind (refused, invalid, not_found), as the page's check says it */
  kind?: string;
  push?: Push;
}

/** How long a call of the page's waits for its answer, in ms, before it fails: a page reloaded or gone between the call
 * and its answer never answers it. */
export const PAGE_WAIT = 30000;

/** The panel's side of its calls of the page's: each by its id, answered by `answered`, failed after PAGE_WAIT. */
export class PageCalls {
  readonly #post: (m: ToPage) => void;
  #seq = 0;
  readonly #waiting = new Map<number, { resolve: (v: unknown) => void; reject: (e: Error) => void }>();
  readonly #streams = new Map<number, { item: (v: unknown) => void; end: (e: Error | null) => boolean }>();

  constructor(post: (m: ToPage) => void) {
    this.#post = post;
  }

  /** A call of the page's: its answer (`port`: one the page handed with it, put in it as `port`). */
  call(op: string, args?: Record<string, unknown> | null): Promise<unknown> {
    const id = ++this.#seq;
    const promise = new Promise<unknown>((resolve, reject) => {
      const timer = setTimeout(() => {
        if (this.#waiting.delete(id)) reject(new Error(`${op}: the platform did not answer in ${PAGE_WAIT / 1000} s`));
      }, PAGE_WAIT);
      const settle =
        <T>(fn: (v: T) => void) =>
        (v: T) => {
          clearTimeout(timer);
          fn(v);
        };
      this.#waiting.set(id, { resolve: settle(resolve), reject: settle(reject) });
    });
    this.#post({ ag: MARK, id, op, args: args || {} });
    return promise;
  }

  /** A stream of the page's (a system call of the page's: layout.watch): its items as the page sends them, until it
   * ends it or the panel closes it (`_close`). A refusal ends it at once, failed by its kind. */
  stream(op: string, args?: Record<string, unknown> | null): LighthouseStream<unknown> {
    return makeStream((item, end) => {
      const id = ++this.#seq;
      this.#streams.set(id, { item, end });
      this.#post({ ag: MARK, id, op, args: args || {}, stream: true });
      return () => {
        if (this.#streams.delete(id)) this.#post({ ag: MARK, op: "_close", args: { id } });
      };
    });
  }

  /** Something told the page, not answered. */
  tell(op: string, args: Record<string, unknown>): void {
    this.#post({ ag: MARK, op, args });
  }

  /** The page's answer to one of its calls (`port`: a port it handed with it). Whether it was one waited for. */
  answered(m: FromPage, port?: unknown): boolean {
    const s = this.#streams.get(Number(m.re));
    if (s) {
      if (m.end) {
        this.#streams.delete(Number(m.re));
        s.end(m.error ? failure(m.kind || "refused", m.error) : null);
      } else if ("item" in m) s.item(m.item);
      return true;
    }
    const w = this.#waiting.get(Number(m.re));
    if (!w) return false;
    this.#waiting.delete(Number(m.re));
    if (!m.ok) w.reject(m.kind ? failure(m.kind, m.error) : new Error(m.error || "refused"));
    else w.resolve(port ? { ...(m.value as Record<string, unknown>), port } : m.value);
    return true;
  }
}
