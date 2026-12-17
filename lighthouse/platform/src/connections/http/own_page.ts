// The own-page rules every request to the platform's own origin is held to (application_layer/server/app.py's
// OwnPage, `own_page`; api/common.py's `named_here`; api/page_socket.py's `own_page`):
//
//   a read (GET) answered only to this host as named (`namedHere`): else 403 {"error": REFUSED} -- a page elsewhere
//     whose name was rebound to this address reads nothing (its settings, its agents)
//   a write (POST, PUT, PATCH, DELETE) taken from the platform's own page only (`ownPage`: POST, JSON -- which a page
//     elsewhere can send only after a preflight this server never answers -- from no other origin, to this host as
//     named), its body no larger than MAX_BODY: else 403 -- or, a body too large from the page, 400 "a JSON object,
//     please" -- its connection not used again. PUT, PATCH and DELETE never.
//   any other method: 501 "Unsupported method: X" -- so no preflight is ever
//     answered
//   the page's socket: from its own origin (a browser always says where a page is), to this host as named
export const LOCAL = ["127.0.0.1", "localhost", "::1"];
export const WRITES = ["POST", "PUT", "PATCH", "DELETE"];
/** the largest request body taken: a message, or an image pasted into one */
export const MAX_BODY = 30_000_000;

/** A Host header's host name, as urlsplit("//" + host).hostname reads it: lower case, no port, no brackets. */
export function hostname(host: string | undefined): string | null {
  const h = (host || "").trim().toLowerCase();
  if (!h) return null;
  if (h.startsWith("[")) {
    const end = h.indexOf("]");
    return end > 0 ? h.slice(1, end) : null;
  }
  const colon = h.lastIndexOf(":");
  return colon >= 0 ? h.slice(0, colon) : h;
}

/** Whether a request's Host names this host as it is named (not a name rebound to it): localhost, or the address the
 * server listens on (`listening`). */
export function namedHere(host: string | undefined, listening: string): boolean {
  const name = hostname(host);
  return name !== null && (LOCAL.includes(name) || name === listening);
}

/** An origin's netloc (urlsplit(origin).netloc): what follows "scheme://", to its path. */
export function netloc(origin: string): string {
  const m = /^[a-zA-Z][a-zA-Z0-9+.-]*:\/\/([^/?#]*)/.exec(origin);
  return m ? m[1] : "";
}

/** Whether a write comes from the platform's own page (module doc). */
export function ownPage(headers: Record<string, string>, hostNamed: boolean, jsonOnly = true): boolean {
  const origin = headers.origin;
  const kind = (headers["content-type"] || "").split(";")[0].trim();
  return (
    (!jsonOnly || kind === "application/json") &&
    (origin === undefined || netloc(origin) === (headers.host || "")) &&
    hostNamed
  );
}

/** What OwnPage answers a request before its route does (null: the route answers it), and whether its connection
 * is not to be used again. */
export function refusal(
  method: string,
  headers: Record<string, string>,
  listening: string,
): { status: number; json?: string; text?: string; close?: boolean } | null {
  const named = namedHere(headers.host, listening);
  if (method === "GET") return named ? null : { status: 403, json: "only the platform's own page may do that" };
  if (!WRITES.includes(method)) return { status: 501, text: `Unsupported method: ${method}` };
  const said = headers["content-length"];
  const length = said === undefined || said === "" ? 0 : /^\s*[0-9]+\s*$/.test(said) ? Number(said) : -1;
  const large = !(length >= 0 && length <= MAX_BODY);
  const ok = method === "POST" && ownPage(headers, named);
  if (large)
    return ok
      ? { status: 400, json: "a JSON object, please", close: true }
      : {
          status: 403,
          json: "only the platform's own page may do that",
          close: true,
        };
  return ok ? null : { status: 403, json: "only the platform's own page may do that" };
}

/** Whether a socket is the platform's own page's (page_socket.py's `own_page`). */
export function ownPageSocket(headers: Record<string, string>, listening: string): boolean {
  const origin = headers.origin;
  return !!origin && netloc(origin) === (headers.host || "") && namedHere(headers.host, listening);
}
