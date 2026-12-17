// AN APP'S PANEL THROUGH THE PAGE'S PORT (github issue 2): Lighthouse on another machine, only its page's port forwarded
// where the browser is (VS Code's port forwarding, `ssh -L`, a coding agent's workspace) -- each app's own origin,
// http://127.0.0.1:<its port> (app_ports.ts), out of that browser's reach. The relay (relay_tunnel.ts) makes them
// reachable, but only once the reader runs it there. So the page's port also answers each app under a name of its own:
// http://p<its port>.localhost:<the page's port>. A browser resolves every *.localhost name to its own machine by itself
// (Chromium, Firefox, Electron: no DNS asked), so a request to it goes to the page's port there -- the one forwarded --
// and arrives here naming the app by its host name: one origin per app still (another name, another origin), each
// app's panel kept from the platform's page and from every other app's as on its own port. The page frames the apps
// there by itself where their own ports don't answer it (the compositor's features/apps/through-page.ts and reach.tsx);
// Safari resolves no *.localhost name, so there the notice and the relay stay what makes them reachable.
//
// Answered as the app's own port answers (http.ts: `appRequest`, `upgrade`), its origin the name's, its frames let in by
// the page on the port the browser named, and only for a connection from this machine (its peer a loopback address,
// as the relay's routes): the apps' ports are listened on at 127.0.0.1 alone, and a page's port listened on beyond this
// machine (--host) must not pass its network on to them. A forwarded port's connection ends here as one from this
// machine. A name of this form that is no app's port, or from elsewhere: refused, never the page's.
import type http from "node:http";
import { hostname } from "./own_page.ts";
import { fromHere } from "./relay_tunnel.ts";

/** the host name of an app's panel on the page's port: p<its port>.localhost */
const NAMED = /^p([1-9][0-9]{0,4})\.localhost$/;

/** An app's panel reached through the page's port: the app's own port, its origin there, the page's port as the
 * browser named it (where it is forwarded to another port there, that one). */
export interface Through {
  port: number;
  origin: string;
  pagePort: number;
}

/** What a request on the page's port is: not one naming an app's panel (null), one refused, or the app's (Through). */
export type ThroughRequest = null | "refused" | Through;

/** The request's Host, its peer and the apps' ports read: an app's panel named by its host name (module doc) -- from
 * this machine, the port an app's -- else refused; a Host of no such name, null (the page's own request). */
export function throughPage(
  host: string | undefined,
  peer: string | undefined,
  isApp: (port: number) => boolean,
): ThroughRequest {
  const name = hostname(host);
  const m = name === null ? null : NAMED.exec(name);
  if (!m) return null;
  const port = Number(m[1]);
  if (port > 65535 || !isApp(port) || !fromHere(peer)) return "refused";
  const named = /:([0-9]{1,5})$/.exec((host || "").trim());
  const pagePort = named ? Number(named[1]) : 80;
  return { port, origin: `http://${name}${pagePort === 80 ? "" : `:${pagePort}`}`, pagePort };
}

/** The answer to a request refused so (module doc). */
export const THROUGH_REFUSED = "only this machine reaches an app's panel through the page's port";

/** The app a request on any of the front's ports is for: the app whose port it came in on (`via` null), or whose panel
 * it names through the page's port at `pagePort` (`via`); `key` null: the page's own request; "refused": a name of an
 * app's panel that is no app's, or from elsewhere. `nameAt`: the app's key at a port (app_ports.ts). */
export function appOf(
  req: http.IncomingMessage,
  pagePort: number,
  nameAt: (port: number) => string | null,
): "refused" | { key: string | null; via: Through | null } {
  const via =
    req.socket.localPort === pagePort
      ? throughPage(req.headers.host, req.socket.remoteAddress, (p) => nameAt(p) !== null)
      : null;
  if (via === "refused") return via;
  return { key: nameAt(via ? via.port : (req.socket.localPort ?? 0)), via };
}
