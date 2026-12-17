// A supervisor's client (lighthouse/core/supervisor/supervisor.py, its protocol 2, as its docstring says it; the Python
// client is lighthouse/core/clients/supervisor.py): the home's supervisor -- where the platform runs as one of its
// processes, LIGHTHOUSE_SUPERVISOR its socket and LIGHTHOUSE_SUPERVISOR_TOKEN its own token (its spec's `client: true`) --
// or another machine's, at run/machines/<name>/supervisor.sock on the home, reached through that machine's link with
// the same token (the link's near end checks it). What it starts is its own, and it reaches only that.
//
//     Supervisor(where)            one connection, said hello to on first use: each request a line of JSON with its id,
//                                  its answer the line with the same id -- {"ok": true, ...} or {"error"} -- and
//                                  `"bytes": n` raw bytes after it where it says so; the connection lost, every request
//                                  waiting fails (SupervisorError "gone") and the next makes a new one
//     call(op, args)               a request -> its answer (its bytes as `_bytes`)
//     start, list, stop, restart, label, wait, collect   the ops by name
//     stream(name)                 a connection of its own, said hello to, then `stream {name}`: once answered, the
//                                  process's stdin and stdout, raw (a net.Socket) -> [it, the process's pid]
//     connect({port} | {path})     the same for `connect`: a raw stream to that port or socket on its machine
//
// SupervisorError: "refused" (what the supervisor said), "gone" (no supervisor there, or it went).
import net from "node:net";

export const PROTOCOL = 2;
/** seconds a request's answer is waited for */
export const CALL_WAIT = 30;
/** seconds a connection is tried for, the socket not there yet */
export const DIAL_WAIT = 2;

/** Where a supervisor is and who asks: its socket, the token said in the hello, and (the owner's token) the client it
 * acts as. */
export interface SupervisorAt {
  socket: string;
  token: string;
  as?: string | null;
  connect?: boolean;
}

/** A process as `list` says it. */
export interface Supervised {
  name: string;
  pid: number;
  owner: string;
  state: string;
  code: number | null;
  started: number;
  labels: Record<string, unknown>;
  restarts: number;
  restart: string;
  output: string;
  stream: boolean;
}

export class SupervisorError extends Error {
  readonly kind: "refused" | "gone";
  constructor(kind: "refused" | "gone", message: string) {
    super(message);
    this.name = "SupervisorError";
    this.kind = kind;
  }
}

/** The home's supervisor, as the environment the platform was started in says it (its spec's `client: true`): null
 * where it says none -- a platform started on its own (a test's). */
export function supervisorFrom(env: NodeJS.ProcessEnv = process.env): SupervisorAt | null {
  const socket = env.LIGHTHOUSE_SUPERVISOR,
    token = env.LIGHTHOUSE_SUPERVISOR_TOKEN;
  return socket && token ? { socket, token } : null;
}

type Waiting = { resolve: (v: Record<string, unknown>) => void; reject: (e: Error) => void; timer: NodeJS.Timeout };

/** Lines of JSON, each followed by the raw bytes its `bytes` says: read as they come. */
class Reader {
  private buf: Buffer = Buffer.alloc(0);
  private head: Record<string, unknown> | null = null;

  push(chunk: Buffer, take: (m: Record<string, unknown>) => void): void {
    this.buf = this.buf.length ? Buffer.concat([this.buf, chunk]) : chunk;
    for (;;) {
      if (this.head !== null) {
        const n = Number(this.head.bytes) || 0;
        if (this.buf.length < n) return;
        const m = { ...this.head, _bytes: this.buf.subarray(0, n) };
        this.buf = this.buf.subarray(n);
        this.head = null;
        take(m);
        continue;
      }
      const nl = this.buf.indexOf(0x0a);
      if (nl < 0) return;
      const line = this.buf.subarray(0, nl).toString("utf8");
      this.buf = this.buf.subarray(nl + 1);
      const m = JSON.parse(line) as Record<string, unknown>;
      if (Number(m.bytes) > 0) this.head = m;
      else take(m);
    }
  }
}

/** A connection to the socket, tried for `wait` seconds while it is not there. */
function dial(socket: string, wait = DIAL_WAIT): Promise<net.Socket> {
  const end = Date.now() + wait * 1000;
  return new Promise((resolve, reject) => {
    const attempt = () => {
      const s = net.createConnection(socket);
      s.once("connect", () => {
        s.removeAllListeners("error");
        resolve(s);
      });
      s.once("error", (err) => {
        s.destroy();
        if (Date.now() >= end) reject(new SupervisorError("gone", `no supervisor at ${socket}: ${err.message}`));
        else setTimeout(attempt, 50);
      });
    };
    attempt();
  });
}

function helloArgs(at: SupervisorAt): Record<string, unknown> {
  return { token: at.token, ...(at.as ? { as: at.as, connect: !!at.connect } : {}) };
}

export class Supervisor {
  readonly at: SupervisorAt;
  private sock: net.Socket | null = null;
  private opening: Promise<net.Socket> | null = null;
  private ids = 0;
  private waiting = new Map<number, Waiting>();

  constructor(at: SupervisorAt) {
    this.at = at;
  }

  /** `op` asked with `args` -> its answer (its bytes, where it has some, as `_bytes`). SupervisorError else. */
  async call(op: string, args: Record<string, unknown> = {}, wait = CALL_WAIT): Promise<Record<string, unknown>> {
    const sock = await this.connection();
    return this.ask(sock, op, args, wait);
  }

  private ask(sock: net.Socket, op: string, args: Record<string, unknown>, wait: number) {
    const id = ++this.ids;
    return new Promise<Record<string, unknown>>((resolve, reject) => {
      const timer = setTimeout(() => {
        this.waiting.delete(id);
        reject(new SupervisorError("gone", `${op}: no answer in ${wait} s`));
      }, wait * 1000);
      this.waiting.set(id, { resolve, reject, timer });
      sock.write(JSON.stringify({ ...args, id, op }) + "\n");
    });
  }

  private connection(): Promise<net.Socket> {
    if (this.sock !== null) return Promise.resolve(this.sock);
    if (this.opening === null)
      this.opening = (async () => {
        const sock = await dial(this.at.socket);
        const reader = new Reader();
        sock.on("data", (chunk: Buffer) => {
          try {
            reader.push(chunk, (m) => this.answered(m));
          } catch (err) {
            sock.destroy(err as Error);
          }
        });
        sock.on("close", () => this.lost(sock, "the supervisor closed the connection"));
        sock.on("error", () => undefined); // (its close says it)
        try {
          await this.ask(sock, "hello", helloArgs(this.at), CALL_WAIT);
        } catch (err) {
          sock.destroy();
          throw err;
        }
        this.sock = sock;
        return sock;
      })().finally(() => {
        this.opening = null;
      });
    return this.opening;
  }

  private answered(m: Record<string, unknown>): void {
    const w = this.waiting.get(Number(m.id));
    if (w === undefined) return;
    this.waiting.delete(Number(m.id));
    clearTimeout(w.timer);
    if (typeof m.error === "string") w.reject(new SupervisorError("refused", m.error));
    else w.resolve(m);
  }

  private lost(sock: net.Socket, why: string): void {
    if (this.sock === sock) this.sock = null;
    for (const [id, w] of [...this.waiting]) {
      this.waiting.delete(id);
      clearTimeout(w.timer);
      w.reject(new SupervisorError("gone", why));
    }
  }

  /** Its connection closed (a request after makes a new one). */
  close(): void {
    this.sock?.destroy();
    this.sock = null;
  }

  // -- the ops

  async start(spec: Record<string, unknown>): Promise<{ pid: number; name: string }> {
    const got = await this.call("start", { spec });
    return { pid: Number(got.pid), name: String(got.name) };
  }

  async list(): Promise<Supervised[]> {
    return ((await this.call("list")).processes ?? []) as Supervised[];
  }

  async stop(name: string, wait: number | null = null): Promise<void> {
    await this.call("stop", { name, ...(wait !== null ? { wait } : {}) }, CALL_WAIT + (wait ?? 10));
  }

  async restart(name: string, spec: Record<string, unknown> | null = null): Promise<number> {
    return Number((await this.call("restart", { name, ...(spec ? { spec } : {}) }, CALL_WAIT * 2)).pid);
  }

  async label(name: string, labels: Record<string, unknown>): Promise<void> {
    await this.call("label", { name, labels });
  }

  /** Its exit code once it has exited, waited for up to `timeout` seconds (null: not in time). */
  async wait(name: string, timeout: number): Promise<number | null> {
    const got = await this.call("wait", { name, timeout }, CALL_WAIT + timeout);
    return typeof got.code === "number" ? got.code : null;
  }

  async collect(name: string): Promise<number | null> {
    const got = await this.call("collect", { name });
    return typeof got.code === "number" ? got.code : null;
  }

  /** What a process of output "ring" printed after byte `after` (at most `max`) -> its bytes. */
  async output(name: string, after = 0, max = 65536): Promise<Buffer> {
    const got = await this.call("output", { name, after, max });
    return Buffer.from((got._bytes as Buffer | undefined) ?? Buffer.alloc(0));
  }

  /** A connection of its own, said hello to, then `op` with `args`: once answered, a raw stream -> [it, the
   * answer], nothing of it read past the answer. */
  private async raw(
    op: string,
    args: Record<string, unknown>,
    wait = CALL_WAIT,
  ): Promise<[net.Socket, Record<string, unknown>]> {
    const sock = await dial(this.at.socket);
    const answers: Record<string, unknown>[] = [];
    let buf: Buffer = Buffer.alloc(0);
    try {
      await new Promise<void>((resolve, reject) => {
        const timer = setTimeout(() => done(new SupervisorError("gone", `${op}: no answer in ${wait} s`)), wait * 1000);
        const done = (err: Error | null) => {
          clearTimeout(timer);
          sock.off("data", data);
          sock.off("close", closed);
          sock.pause();
          if (err) reject(err);
          else resolve();
        };
        const closed = () =>
          done(new SupervisorError("gone", `the supervisor closed the connection before it answered ${op}`));
        const data = (chunk: Buffer) => {
          buf = Buffer.concat([buf, chunk]);
          for (let nl = buf.indexOf(0x0a); nl >= 0 && answers.length < 2; nl = buf.indexOf(0x0a)) {
            const m = JSON.parse(buf.subarray(0, nl).toString("utf8")) as Record<string, unknown>;
            buf = buf.subarray(nl + 1);
            answers.push(m);
            if (typeof m.error === "string") return done(new SupervisorError("refused", m.error));
          }
          if (answers.length === 2) done(null);
        };
        sock.on("data", data);
        sock.once("close", closed);
        sock.write(JSON.stringify({ ...helloArgs(this.at), id: 1, op: "hello" }) + "\n");
        sock.write(JSON.stringify({ ...args, id: 2, op }) + "\n");
      });
    } catch (err) {
      sock.destroy();
      throw err;
    }
    if (buf.length) sock.unshift(buf); // (what came after the answer: the stream's)
    return [sock, answers[1]];
  }

  /** The process's (output "stream") stdin and stdout, a connection of its own -> [it, its pid]. */
  async stream(name: string): Promise<[net.Socket, number]> {
    const [sock, got] = await this.raw("stream", { name });
    return [sock, Number(got.pid)];
  }

  /** A raw stream to `port` (127.0.0.1) or the Unix socket `path` on the supervisor's machine. */
  async connect(to: { port: number } | { path: string }): Promise<net.Socket> {
    return (await this.raw("connect", { ...to }))[0];
  }
}
