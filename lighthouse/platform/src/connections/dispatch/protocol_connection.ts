// A connection speaking the apps' protocol (application_layer/server/api/panel_socket.py's ProtocolSocket, PanelSocket;
// api/page_socket.py's PageSocket): the page's own, at /_lighthouse/ws on the platform's origin, or a panel's, on its
// app's -- connections/http/ accepts the WebSocket and hands it here as a Transport; the gate holds the protocol: its
// hellos, its calls -- each served side by side by the gate's one `serve`, side "panel" -- their replies, streams and
// cancels.
//
//   from the other side
//     {"hello": {"protocol", "library"}}            first
//     {"id", "call", "args"}                        a call (where "both"), ui.on_message (a stream), requests.stream
//     {"reply": id, "value"}, {"reply": id, "error": kind, "message"}   its answer to a handler's call
//     {"cancel": id}                                a stream it no longer wants
//   to it
//     {"hello": {"protocol", "calls", "conn", ...}} or {"hello": {"protocol", "refused"}}, and closed (1002): another
//                                                   major version
//     {"reply": id, "value"}, {"reply": id, "error": kind, "message"}
//     {"reply": id, "stream": true}, then {"stream": id, "item"}..., {"stream": id, "end": true} or its "error"
//     {"id", "call": handler, "args"}               a handler's call (ids the platform's own: even)
//
// A call whose `where` is not "both" is no call a panel makes ("the page's (postMessage)" for ui.*): not_found. An
// answer's failure is its reply: an AppError's kind and words, any other "error" and `<call> failed: <its type>`.
import { randomBytes } from "node:crypto";
import { TYPED } from "@lighthouse/protocol";
import {
  AppError,
  Streamed,
  type Bound,
  type Connection,
  type PanelLink,
  type PanelSide,
  type Principal,
  type Transport,
} from "../../interfaces/dispatch.ts";
import { unavailable } from "../../shared/http_answers.ts";
import { COMPOSITOR, Dispatch, kindOf, panelCalls, SERVED, VERSION } from "./dispatch.ts";

type Message = Record<string, unknown>;

/** A connection's hooks (ProtocolSocket's): what its hello lists and says besides, what a call is served with, the
 * calls it answers itself. */
export interface Hooks {
  /** as its refusal names it: "page", "panel" */
  what: string;
  who: Principal;
  seat: string;
  calls(): string[];
  helloMore?(): Message;
  bound?(args: Message): Message;
  /** a call it answers itself: whether `call` was one */
  answerHere?(c: ProtocolConnection, rid: unknown, call: string, args: Message): Promise<boolean>;
  /** its hellos exchanged, before its own is sent */
  begin?(c: ProtocolConnection): void;
  /** it is over */
  end?(c: ProtocolConnection): void;
  /** a panel's connection's id is handed to the calls it serves (`panel`); the page's none */
  panel?: boolean;
}

export class ProtocolConnection implements Connection {
  readonly id = randomBytes(8).toString("hex");
  readonly gate: Dispatch;
  readonly transport: Transport;
  readonly hooks: Hooks;
  private nextId = 2;
  private helloed = false;
  private asked = new Map<number, (m: Message) => void>();
  /** each stream it answers: what cancels it */
  readonly streams = new Map<unknown, (() => void) | null>();
  over = false;

  constructor(gate: Dispatch, transport: Transport, hooks: Hooks) {
    this.gate = gate;
    this.transport = transport;
    this.hooks = hooks;
  }

  send(message: Message): Promise<void> {
    if (this.over) return Promise.resolve();
    return this.transport.send(message).catch(() => {});
  }

  /** A handler's call to the other side -> its reply ({value} or {error, message}; the connection gone: "gone"). */
  ask(call: string, args: Message): Promise<Message> {
    const rid = this.nextId;
    this.nextId += 2;
    return new Promise((resolve) => {
      this.asked.set(rid, resolve);
      void this.send({ id: rid, call, args });
    });
  }

  receive(m: Message): void {
    if (this.over) return;
    if (!this.helloed) {
      this.helloed = true;
      void this.hello(m);
      return;
    }
    if ("call" in m && "id" in m) void this.answer(m.id, String(m.call), (m.args as Message) || {});
    else if ("reply" in m) {
      const waiting = this.asked.get(m.reply as number);
      this.asked.delete(m.reply as number);
      waiting?.(m);
    } else if ("cancel" in m) this.cancel(m.cancel);
  }

  private async hello(m: Message): Promise<void> {
    const theirs = String(((m.hello as Message) || {}).protocol || "");
    if (theirs.split(".")[0] !== VERSION.split(".")[0]) {
      const what = this.hooks.what;
      await this.send({
        hello: {
          protocol: VERSION,
          refused: `the platform speaks protocol ${VERSION}, the ${what} ${theirs || "none"}: reload the ${what}`,
        },
      });
      this.transport.close(1002);
      this.closed();
      return;
    }
    this.hooks.begin?.(this);
    await this.send({
      hello: {
        protocol: VERSION,
        calls: this.hooks.calls(),
        conn: this.id,
        ...(this.hooks.helloMore?.() ?? {}),
      },
    });
  }

  closed(): void {
    if (this.over) return;
    this.over = true;
    this.hooks.end?.(this);
    for (const rid of [...this.streams.keys()]) this.cancel(rid);
    for (const waiting of this.asked.values()) waiting({ error: "gone", message: `the ${this.hooks.what} went` });
    this.asked.clear();
  }

  cancel(rid: unknown): void {
    const cancel = this.streams.get(rid);
    this.streams.delete(rid);
    if (typeof cancel === "function") {
      try {
        cancel();
      } catch {
        // (its own failure)
      }
    }
  }

  private async answer(rid: unknown, call: string, args: Message): Promise<void> {
    if (this.hooks.answerHere && (await this.hooks.answerHere(this, rid, call, args))) return;
    const c = TYPED.calls[call] ?? TYPED.system[call];
    if (!c || c.where !== "both") {
      const where = call.startsWith("ui.") ? "the page's (postMessage)" : "no call a panel makes";
      await this.send({
        reply: rid,
        error: "not_found",
        message: `${call}: ${where}`,
      });
      return;
    }
    const control = new AbortController();
    let got: unknown;
    try {
      got = await this.gate.serve(this.hooks.who, call, this.hooks.bound ? this.hooks.bound(args) : args, {
        side: "panel",
        seat: this.hooks.seat,
        panel: this.hooks.panel ? this.id : null,
        signal: control.signal,
      });
    } catch (err) {
      if (err instanceof AppError)
        await this.send({
          reply: rid,
          error: kindOf(err),
          message: err.message,
        });
      else
        await this.send({
          reply: rid,
          error: unavailable(err) === null ? "error" : "unavailable",
          message: unavailable(err) ?? `${call} failed: ${(err as Error)?.name || typeof err}`,
        });
      return;
    }
    if (!(got instanceof Streamed)) {
      await this.send({ reply: rid, value: got === undefined ? null : got });
      return;
    }
    this.streams.set(rid, () => {
      control.abort("cancelled");
      got.cancel?.();
    });
    await this.send({ reply: rid, stream: true });
    try {
      for await (const item of got.items) {
        if (!this.streams.has(rid) || this.over) return;
        await this.send({ stream: rid, item });
      }
      if (this.streams.has(rid)) await this.send({ stream: rid, end: true });
    } catch (err) {
      if (this.streams.has(rid))
        await this.send(
          err instanceof AppError
            ? { stream: rid, error: kindOf(err), message: err.message }
            : {
                stream: rid,
                error: unavailable(err) === null ? "error" : "unavailable",
                message: unavailable(err) ?? `${call} failed: ${(err as Error)?.name || typeof err}`,
              },
        );
    } finally {
      this.streams.delete(rid);
    }
  }
}

/** The page's own connection (page_socket.py's PageSocket): the compositor's calls, an editor of the shared files of
 * its own (`page:<id>`). */
export function pageConnection(gate: Dispatch, transport: Transport): ProtocolConnection {
  const hooks: Hooks = {
    what: "page",
    who: COMPOSITOR,
    seat: "",
    calls: () => [...SERVED],
  };
  const c = new ProtocolConnection(gate, transport, hooks);
  hooks.seat = `page:${c.id}`;
  return c;
}

/** One panel's connection (panel_socket.py's PanelSocket): an instance's, its app's -- or, `instance` null, an agent
 * pane's (its app's manifest's `[panel] slot = "agent"`, a first party app's), bound to no instance, its calls made as
 * the compositor's are, bound to one only where they name one. `origin`: the platform's own, as the panel names this
 * host (lighthouse.origin). `system`: the system capabilities its app may use (gate.ts's systemOf). `side`: what follows
 * it besides the gate (apps/: its `ui.on_message` and `requests.stream`, what the instance's backend tells its panels);
 * none, those two not here yet. `here`: its page on the host's own machine. */
export function panelConnection(
  gate: Dispatch,
  transport: Transport,
  o: {
    app: string;
    who: Principal;
    instance: Bound | null;
    origin: string;
    system: readonly string[];
    side?: PanelSide | null;
    here?: boolean;
  },
): ProtocolConnection {
  const side = o.side ?? null;
  let link: PanelLink | null = null;
  const hooks: Hooks = {
    what: "panel",
    who: o.who,
    seat: `panel:${o.app}`,
    panel: true,
    calls: () => panelCalls(o.system),
    helloMore: () => ({ origin: o.origin }),
    bound: (args) =>
      o.instance
        ? {
            ...args,
            instance: { id: o.instance.id, gatherer: o.instance.gatherer },
          }
        : args,
    begin: (c) => {
      link = linkOf(c, o.app, o.instance, !!o.here);
      side?.begin(link);
    },
    end: () => {
      if (link) side?.end(link);
    },
    answerHere: async (c, rid, call, args) => {
      if (side && link) return side.answerHere(link, rid, call, args);
      if (call === "requests.stream") {
        await c.send({
          reply: rid,
          error: "not_found",
          message: "requests.stream: nothing answers it here",
        });
        return true;
      }
      if (call !== "ui.on_message") return false;
      c.streams.set(rid, null);
      await c.send({ reply: rid, stream: true });
      return true;
    },
  };
  const c = new ProtocolConnection(gate, transport, hooks);
  hooks.seat = `panel:${o.app}:${c.id}`;
  return c;
}

/** The connection as the part that follows it sees it (interfaces/gate.ts's PanelLink). */
function linkOf(c: ProtocolConnection, app: string, instance: Bound | null, here: boolean): PanelLink {
  return {
    id: c.id,
    app,
    instance,
    here,
    get over() {
      return c.over;
    },
    send: (m) => c.send(m),
    ask: (call, args) => c.ask(call, args),
    stream: (rid, cancel) => void c.streams.set(rid, cancel),
    wants: (rid) => c.streams.has(rid),
    done: (rid) => void c.streams.delete(rid),
  };
}
