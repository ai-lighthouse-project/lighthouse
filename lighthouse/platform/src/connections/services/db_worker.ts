/**
 * The database service's client's worker (db_client.ts; DESIGN.md, step 38): the thread that holds the platform's
 * connection to the service while the platform's own thread waits for each answer. Its code is this function's text --
 * run as a worker of `eval` (db_client.ts's Bridge), so the platform's one bundled file carries it -- and so it reaches
 * nothing of its module: Node's own modules by process.getBuiltinModule, no import or require for a bundler to move.
 */
/** The worker's code: plain JavaScript, made from this function's text (so the platform's one bundle carries it). It
 * holds one connection to the service -- utils/rpc's frames: a header line of JSON, then `bytes` raw bytes; a `hello`
 * first -- and answers each {id, op, args, timeoutMs, file} posted to it on `port`, then counts `signal[0]` up and
 * wakes the caller.
 *
 * STUCK. A request not answered in its `timeoutMs` has the service taken as stuck: `signal[1]` set (the caller's calls
 * then fail at once, waiting on nothing); the connection dropped (the service closes its sessions -- their transactions
 * rolled back, the write lock let go -- and an answer come late is never taken for another's); and, off the caller's
 * thread, the service asked again every `probeEveryMs` on a connection of its own: a read-only session of the file the
 * request was for, a statement run in it (`stats` where it named none), within `probeWaitMs` each. The first answer --
 * an error is one too -- clears `signal[1]`, and that connection is the next request's.
 */
export function workerMain(): void {
  // (Node's own modules by process.getBuiltinModule: no import or require for a bundler to move out of this text)
  const { parentPort, workerData } = process.getBuiltinModule("node:worker_threads");
  const net = process.getBuiltinModule("node:net");
  const { signal, port, socket, interfaceName, version, helloMs, probeEveryMs, probeWaitMs } = workerData;
  const STUCK = 1;
  interface Waiter {
    ok: (v: unknown) => void;
    fail: (e: unknown) => void;
  }
  interface Conn {
    sock: import("node:net").Socket;
    ready: Promise<void>;
    waiting: Map<number, Waiter>;
    buf: Buffer<ArrayBufferLike>;
    ended: boolean;
  }
  let conn: Conn | null = null;
  let next = 1;
  let probing = false;

  /** `c` ended: its requests failed as lost, the next request's a new connection. */
  function drop(c: Conn, why: string): void {
    if (conn === c) conn = null;
    if (!c.ended) {
      c.ended = true;
      c.sock.destroy();
    }
    for (const w of c.waiting.values()) w.fail({ lost: why });
    c.waiting.clear();
  }

  function read(c: Conn): void {
    for (;;) {
      const nl = c.buf.indexOf(10);
      if (nl < 0) return;
      const header = JSON.parse(c.buf.subarray(0, nl).toString("utf8"));
      const size = typeof header.bytes === "number" ? header.bytes : 0;
      if (c.buf.length < nl + 1 + size) return;
      const body = c.buf.subarray(nl + 1, nl + 1 + size);
      c.buf = c.buf.subarray(nl + 1 + size);
      const w = c.waiting.get(header.id);
      if (!w) continue;
      c.waiting.delete(header.id);
      if (header.error !== undefined)
        w.fail({ error: header.error, message: header.message, details: header.details || {} });
      else w.ok(size ? JSON.parse(body.toString("utf8")) : null);
    }
  }

  function ask(c: Conn, op: string, args: unknown): Promise<unknown> {
    if (c.ended) return Promise.reject({ lost: "the connection ended" });
    const id = next++;
    const body = Buffer.from(JSON.stringify(args ?? {}), "utf8");
    return new Promise((ok, fail) => {
      c.waiting.set(id, { ok, fail });
      c.sock.write(`${JSON.stringify({ id, op, bytes: body.length })}\n`);
      c.sock.write(body);
    });
  }

  /** `p`, or a failure {late: true} once `ms` have passed. */
  function within<T>(p: Promise<T>, ms: number): Promise<T> {
    let timer: NodeJS.Timeout | undefined;
    const late = new Promise<T>((_, fail) => {
      timer = setTimeout(() => fail({ late: true }), ms);
    });
    return Promise.race([p, late]).finally(() => clearTimeout(timer));
  }

  /** The connection, made and said hello to where there is none: its `ready` fails {down} where nothing listens, or
   * its hello is not answered in `helloMs`. */
  function connect(): Conn {
    if (conn) return conn;
    const sock = net.createConnection(socket);
    const c: Conn = { sock, waiting: new Map(), buf: Buffer.alloc(0), ended: false, ready: Promise.resolve() };
    conn = c;
    c.ready = new Promise<void>((ok, fail) => {
      sock.on("connect", () => {
        within(ask(c, "hello", { protocol: 1, interface: interfaceName, version }), helloMs).then(
          () => ok(),
          (e) => {
            drop(c, "its hello");
            fail({
              down: e?.late ? `no answer to its hello in ${helloMs} ms` : e?.message || e?.lost || "its hello refused",
            });
          },
        );
      });
      sock.on("data", (d: Buffer) => {
        c.buf = c.buf.length ? Buffer.concat([c.buf, d]) : d;
        read(c);
      });
      sock.on("error", (e: Error) => {
        fail({ down: e.message }); // (once said hello, nothing: its requests are failed as it closes)
        drop(c, e.message);
      });
      sock.on("close", () => drop(c, "the connection ended"));
    });
    return c;
  }

  /** The service taken as stuck (the function's doc): said, `c` dropped, asked again until it answers. */
  function stuck(c: Conn, file: string | undefined): void {
    Atomics.store(signal, STUCK, 1);
    drop(c, "the service taken as stuck");
    if (probing) return;
    probing = true;
    setTimeout(() => void probe(file), probeEveryMs);
  }

  async function probe(file: string | undefined): Promise<void> {
    const c = connect();
    let answered: boolean;
    try {
      await c.ready;
      if (file) {
        const name = "the platform's client, asking whether the service answers again";
        const s = (await within(ask(c, "open", { db: file, write: false, timeout: 1, name }), probeWaitMs)) as {
          session: number;
        };
        const run = { session: s.session, sql: "SELECT count(*) FROM sqlite_master", params: [], txid: null, page: 1 };
        await within(ask(c, "run", run), probeWaitMs);
        ask(c, "close", { session: s.session }).catch(() => undefined);
      } else await within(ask(c, "stats", {}), probeWaitMs);
      answered = true;
    } catch (e) {
      answered = !!e && typeof e === "object" && "error" in e; // (refused: it answers)
    }
    if (answered) {
      probing = false;
      Atomics.store(signal, STUCK, 0);
      return;
    }
    drop(c, "not answered");
    setTimeout(() => void probe(file), probeEveryMs);
  }

  parentPort?.on(
    "message",
    async (msg: { id: number; op: string; args: unknown; timeoutMs: number; file?: string }) => {
      let out: Record<string, unknown>;
      let c: Conn | null = null;
      try {
        c = connect();
        await c.ready;
        out = { id: msg.id, value: await within(ask(c, msg.op, msg.args), msg.timeoutMs) };
      } catch (e) {
        const err = e && typeof e === "object" ? (e as Record<string, unknown>) : { lost: String(e) };
        if (err.late && c) {
          stuck(c, msg.file);
          out = { id: msg.id, lost: `no answer in ${msg.timeoutMs} ms`, stuck: true };
        } else out = { id: msg.id, ...err };
      }
      port.postMessage(out);
      Atomics.add(signal, 0, 1);
      Atomics.notify(signal, 0);
    },
  );
}
