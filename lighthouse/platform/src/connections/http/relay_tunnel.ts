// THE RELAY'S SIDE HERE (github issue 1): the platform on another machine than the browser, only its page's port
// forwarded there (VS Code's port forwarding, `ssh -L`) -- each app's panel, on an origin of its own (app_ports.ts),
// out of the browser's reach. The relay, run where the browser is (lighthouse/cli/relay.py: `lighthouse relay`, or this
// platform's copy of it run by a python3 there), listens there on each app's port and passes every connection it takes
// to the page's port, which passes it on to that port here: each app's origin the one it has on this machine, so its
// panel, its backend's routes and its connection work as they do here, what the browser keeps for it too. Its routes,
// on the page's port alone:
//
//   GET  /_lighthouse/relay/ports     {page: the page's port, lighthouse: this platform's (app_origins.ts's WHOSE), apps:
//                                  [{app, port}]}, each app listened on (a read: the own-page rules, as any)
//   POST /_lighthouse/relay/move      {port, avoid}: the app at `port`, whose port is taken where the relay is, moved to
//                                  one the system chooses, none of `avoid` -> {port}: its new one (a write: the
//                                  own-page rules -- JSON, from no other origin)
//   GET  /_lighthouse/relay?port=N    Upgrade: lighthouse-relay -> 101, then the connection's bytes passed to port N here
//                                  and back: N an app's port or the page's, nothing else; from no page (no Origin: a
//                                  browser always says its page's), to this host as named
//   GET  /relay.py                 the relay, as a python3 there runs it with nothing of Lighthouse's installed (at
//                                  the page's root: the name a reader types, beside the page's own)
//
// The first three answer a connection from this machine alone (`fromHere`: its peer a loopback address), whatever its
// Host and Origin say -- those keep a browser's page out, not a program elsewhere, which says what it likes. The apps'
// ports are listened on at 127.0.0.1 alone, so no other machine reaches them; a page's port listened on beyond it (the
// platform's --host) must not pass its network on to them. A forwarded port still reaches them: ssh's, VS Code's,
// end here as a connection from this machine. So nothing here is open to more than this machine already was: each
// tunnel goes only where a program on this machine could connect anyway, and arrives there as any request does -- held
// to that port's own rules.
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import type { Duplex } from "node:stream";
import type { Req, Res } from "../../interfaces/http.ts";
import { answer, failure, HttpError, jsonBody, send } from "../../shared/http_answers.ts";
import type { Router } from "./router.ts";

export const RELAY = {
  tunnel: "/_lighthouse/relay",
  ports: "/_lighthouse/relay/ports",
  move: "/_lighthouse/relay/move",
  script: "/relay.py",
  /** the Upgrade a tunnel asks for */
  upgrade: "lighthouse-relay",
} as const;

/** What the relay's routes are told of the front. */
export interface RelayFront {
  /** the page's port */
  port(): number;
  /** each app listened on: its key (an installed app's name; a connected app's, CONNECTED_PORT and its name), its
   * port */
  apps(): [string, number][];
  /** the app at `port` moved to another, none of `avoid` -> its new port; null: `port` is no app's */
  move(port: number, avoid: number[]): Promise<number | null>;
  /** the relay's own file (lighthouse/cli/relay.py), where this Lighthouse is */
  script: string;
  /** this platform's (app_origins.ts's WHOSE): what the relay knows its apps' ports by, where they answer it here */
  lighthouse: string;
}

/** The relay's routes' answer to a connection from elsewhere (`fromHere`). */
export const NOT_HERE = "the relay's routes answer this machine alone: forward the page's port here (ssh -L, VS Code)";

/** Whether `address`, a connection's peer, is this machine's: a loopback address (127.0.0.0/8, ::1, either as IPv6
 * maps it). */
export function fromHere(address: string | undefined): boolean {
  const a = (address || "").toLowerCase().replace(/^::ffff:/, "");
  return a === "::1" || /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(a);
}

/** The relay's routes on the page's port (module doc). */
export function addRelay(router: Router, front: RelayFront): void {
  router.add(
    "GET",
    RELAY.ports,
    (req: Req) =>
      !fromHere(req.client)
        ? failure(403, NOT_HERE)
        : answer({
            page: front.port(),
            lighthouse: front.lighthouse,
            apps: front
              .apps()
              .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
              .map(([app, port]) => ({ app, port })),
          }),
    "relay",
  );
  router.add(
    "POST",
    RELAY.move,
    async (req: Req): Promise<Res> => {
      if (!fromHere(req.client)) return failure(403, NOT_HERE);
      const body = jsonBody(req.body);
      const port = body.port;
      const avoid = Array.isArray(body.avoid) ? body.avoid.filter(isPort) : [];
      if (!isPort(port)) throw new HttpError(400, "port: a port, please");
      const now = await front.move(port, avoid);
      return now === null ? failure(404, `no app at port ${port}`) : answer({ port: now });
    },
    "relay",
  );
  router.add(
    "GET",
    RELAY.script,
    () => {
      try {
        return send(200, fs.readFileSync(front.script), "text/x-python; charset=utf-8");
      } catch {
        return failure(404, `the relay is not where this Lighthouse is (${path.basename(front.script)})`);
      }
    },
    "relay",
  );
}

const isPort = (p: unknown): p is number => Number.isInteger(p) && (p as number) > 0 && (p as number) < 65536;

/** Whether an upgrade on the page's port asks for a tunnel: its path, its Upgrade. */
export function asksTunnel(path: string, headers: Record<string, string>): boolean {
  return path === RELAY.tunnel && (headers.upgrade || "").toLowerCase() === RELAY.upgrade;
}

/** The tunnel a relay asked for (module doc), its checks already made by the front: `socket`'s bytes (and `head`, what
 * came after its request) passed to `host`:`port` and back -- 101 once that connection is open, 502 if it is not;
 * each tunnel in `open` while it is, so the front closing ends it. */
export function tunnel(socket: Duplex, head: Buffer, host: string, port: number, open: Set<Duplex>): void {
  const out = net.connect({ host, port });
  open.add(socket);
  let ended = false,
    connected = false;
  const end = () => {
    if (ended) return;
    ended = true;
    open.delete(socket);
    out.destroy();
    socket.destroy();
  };
  out.once("connect", () => {
    connected = true;
    socket.write(`HTTP/1.1 101 Switching Protocols\r\nconnection: upgrade\r\nupgrade: ${RELAY.upgrade}\r\n\r\n`);
    if (head.length) out.write(head);
    socket.pipe(out);
    out.pipe(socket);
  });
  out.once("error", () => {
    if (connected || ended) return end();
    ended = true; // (never opened: said so, the connection closed once that is written)
    open.delete(socket);
    out.destroy();
    socket.once("finish", () => socket.destroy());
    socket.end("HTTP/1.1 502 Bad Gateway\r\nconnection: close\r\ncontent-length: 0\r\n\r\n");
  });
  out.once("close", end);
  socket.once("error", end);
  socket.once("close", end);
}
