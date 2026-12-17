// (step 28) A connected app's backend as the host holds it: a process Lighthouse did not start, which connected to it
// (`/apps/connect`: connections/http/'s socket handed to apps/' `connect`) -- the BackendProcess backend.ts asks, over
// whichever connection the app has now.
//
//   new DialedProcess(name, log)   no connection yet: offline
//   .take(conn)                    a connection whose hellos are said, the app's now: one it had before closed (a
//                                  newer connection takes over), the backend's `up` told
//   .connection()                  the one it has; none: "gone", "<label> isn't running" -- Lighthouse starts no
//                                  process of a connected app, so nothing waits for one
//   .stop()                        its connection closed (the app's library connects again, as after any loss)
//   .detach()                      the platform ending: let be (the socket ends with the platform's process)
//
// What the app's connection says of its end, its log says (<home>/apps/<name>/log, as a hosted app's).
//
//   overSocket(transport)          a socket's transport (connections/http/'s, as the gate's Sockets hand it) as a
//                                  Connection's MessageEnds, and the side the socket hands its messages and its end
import type { Message } from "@lighthouse/protocol";
import type { Connection as SocketSide, Transport } from "../../interfaces/dispatch.ts";
import { failed, type Connection, type MessageEnds } from "./connection.ts";
import type { BackendProcess, Log } from "./process.ts";

/** A socket's transport as a connection's ends (module doc): what comes before the connection holds them kept for it. */
export function overSocket(t: Transport): { ends: MessageEnds; side: SocketSide } {
  let take: ((m: Message) => void) | null = null;
  let ended: ((why: string) => void) | null = null;
  const early: Message[] = [];
  let gone: string | null = null;
  const ends: MessageEnds = {
    send: (m) => {
      t.send(m).catch(() => {}); // (a socket closed meanwhile: its end is told by its close)
    },
    hold: (tk, en) => {
      take = tk;
      ended = en;
      for (const m of early.splice(0)) tk(m);
      if (gone !== null) en(gone);
    },
    close: () => t.close(1000),
  };
  const side: SocketSide = {
    receive: (m) => (take ? take(m as Message) : void early.push(m as Message)),
    closed: () => {
      gone = "the other side ended";
      if (ended) ended(gone);
    },
  };
  return { ends, side };
}

export class DialedProcess implements BackendProcess {
  readonly name: string;
  readonly log: Log;
  label: string;
  conn: Connection | null = null;
  readonly up: (() => void)[] = [];
  pid: number | null = null;

  constructor(name: string, log: Log, label = name) {
    this.name = name;
    this.log = log;
    this.label = label;
  }

  /** Whether the app is connected now. */
  get connected(): boolean {
    return this.conn !== null && !this.conn.closed;
  }

  /** `conn`, its hellos said, the app's connection from now on (module doc); `pid`, the process its hello says. */
  take(conn: Connection, pid: number | null = null): void {
    const was = this.conn;
    this.conn = conn;
    this.pid = pid;
    if (was && was !== conn && !was.closed) {
      this.log.say("a newer connection took over: the one before closed");
      was.close();
    }
    this.log.say(`connected${pid ? ` (pid ${pid})` : ""}`);
    conn.onEnd((why) => {
      if (this.conn !== conn) return; // (one taken over: the newer is the app's)
      this.conn = null;
      this.pid = null;
      this.log.say(`disconnected: ${why}`);
    });
    for (const up of [...this.up]) setImmediate(() => up());
  }

  connection(): Promise<Connection> {
    if (this.conn && !this.conn.closed) return Promise.resolve(this.conn);
    return Promise.reject(
      failed("gone", `${this.label} isn't running: it is an app Lighthouse does not start, which connects when it starts`),
    );
  }

  async request(
    handler: string,
    args: Record<string, unknown>,
    timeout: number | null = null,
    signal?: AbortSignal,
  ): Promise<{ value: unknown } | { id: number; stream: AsyncIterable<unknown> & { close(): void } }> {
    const conn = await this.connection();
    return conn.request(handler, args, timeout, signal);
  }

  async stop(): Promise<void> {
    const conn = this.conn;
    this.conn = null;
    if (conn && !conn.closed) conn.close();
  }

  async detach(): Promise<void> {
    // (the platform ending: its socket ends with it, and the app connects again to the next)
  }
}
