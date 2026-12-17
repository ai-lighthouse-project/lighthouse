// Each app's own origin, http://127.0.0.1:<its port> (ports.ts), which a page of the platform frames
// (application_layer/server/api/apps.py's Origins, `_framed`, `_panel_file`, KIT_FILES): GET its panel's files (`/`
// its entry); the panel's library, part of the apps' contract and versioned with its protocol (KIT_FILES: the panel
// kit, agKit and the theme's colours, each with its TypeScript declarations: the panel kit's build); a blank page of the
// platform's own (BLANK: what the page loads first on the origin of an app it places later, to start that origin's
// process -- the compositor's features/layout/slots.ts, "THE PROCESSES OF THE PLACES OUT OF SIGHT"); and
// /api/<path>?gatherer&instance (any method; or /api/w/<gatherer>/<instance>/<path>) its backend's -- apps/'s
// (step 15.5) -- a write there only from that origin; and its panel's own connection, a WebSocket at /_lighthouse/ws
// (server.ts). No route of the platform's answers there. Only as this host is named (a page elsewhere whose name was
// rebound to this address reads nothing), as the platform's own port answers.
import fs from "node:fs";
import path from "node:path";
import { panelPath, type Manifest } from "@lighthouse/protocol";
import type { Res } from "../../interfaces/http.ts";
import { send } from "../../shared/http_answers.ts";

/** the largest request body an app's panel sends its backend (a file handed a page, as base64 in JSON) */
export const APP_MAX_BODY = 40_000_000;
export const KIT_NAMES = ["lighthouse.js", "lighthouse.d.ts", "kit.js", "kit.css", "kit.d.ts"];
const KIT_TYPES: Record<string, string> = {
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".ts": "text/plain; charset=utf-8",
};
/** A file's type as Python's mimetypes guesses it (the panels' files'), each text/* with its charset as Starlette
 * adds it. */
const TYPES: Record<string, string> = {
  ".html": "text/html",
  ".htm": "text/html",
  ".js": "text/javascript",
  ".mjs": "text/javascript",
  ".css": "text/css",
  ".json": "application/json",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".gif": "image/gif",
  ".webp": "image/webp",
  ".ico": "image/vnd.microsoft.icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".ttf": "font/ttf",
  ".otf": "font/otf",
  ".txt": "text/plain",
  ".md": "text/markdown",
  ".xml": "text/xml",
  ".wasm": "application/wasm",
  ".pdf": "application/pdf",
  ".mp3": "audio/mpeg",
  ".wav": "audio/x-wav",
  ".mp4": "video/mp4",
  ".webm": "video/webm",
  ".ts": "video/mp2t",
  ".csv": "text/csv",
};

export function typeOf(file: string): string {
  const kind = TYPES[path.extname(file).toLowerCase()] ?? "application/octet-stream";
  return kind.startsWith("text/") ? `${kind}; charset=utf-8` : kind;
}

/** The blank page on every app's origin (above): no script, framed as the app's own pages are -- its origin's agent
 * cluster its own (`origin-agent-cluster`), as the first page of the origin a browser loads decides for every later one. */
export const BLANK = {
  path: "/_lighthouse/blank.html",
  body: "<!doctype html><meta charset=utf-8><title></title>\n",
} as const;

/** (github issue 1) Whose an origin is: on the page's origin and on each app's, {lighthouse: this platform's own word,
 * made as it starts} -- so the page knows an app's origin that answers it as this platform's, not another program that
 * has its port where the browser is (features/apps/reach.tsx), and the relay knows a port taken where it runs as this
 * very platform's (lighthouse/cli/relay.py). On an app's origin it is read across origins by the platform's own page
 * alone (CORS: its Origin given back where it is one of the page's, else nothing), never kept. */
export const WHOSE = "/_lighthouse/whose";

/** The platform's page's origins on its port, and -- an app's panel reached through the page's port (through_page.ts)
 * at another port where the browser is -- on that one too. */
export function pageOrigins(platformPort: number, alsoAt?: number): string[] {
  const ports = alsoAt && alsoAt !== platformPort ? [platformPort, alsoAt] : [platformPort];
  return ports.flatMap((p) => [`http://127.0.0.1:${p}`, `http://localhost:${p}`]);
}

/** An app's origin's answer to WHOSE (above): `lighthouse`, readable by the page's origins on `platformPort` (and
 * `alsoAt`: pageOrigins). */
export function whose(lighthouse: string, origin: string | undefined, platformPort: number, alsoAt?: number): Res {
  const page = pageOrigins(platformPort, alsoAt);
  const allowed: Record<string, string> =
    origin && page.includes(origin) ? { "access-control-allow-origin": origin } : {};
  return send(200, JSON.stringify({ lighthouse }), "application/json", "no-store", {
    vary: "origin",
    "x-content-type-options": "nosniff",
    ...allowed,
  });
}

/** An app's answers framed by the platform's own page (on `platformPort`, and `alsoAt`: pageOrigins), or by its own,
 * and read as what they say they are; each an agent cluster of its origin's own (`_framed`). */
export function framed(platformPort: number, alsoAt?: number): Record<string, string> {
  return {
    "content-security-policy": `frame-ancestors 'self' ${pageOrigins(platformPort, alsoAt).join(" ")}`,
    "x-content-type-options": "nosniff",
    "cache-control": "no-store",
    "origin-agent-cluster": "?1",
  };
}

/** The file of the app's panel a path names: `/` its entry; anything outside its panel's folder, none. */
export function panelFile(m: Manifest, urlPath: string): string | null {
  const entry = panelPath(m);
  if (!entry) return null;
  let root: string, full: string;
  try {
    root = fs.realpathSync(path.dirname(entry));
    const rel = urlPath.replace(/^\/+/, "") || path.basename(entry);
    full = fs.realpathSync(path.join(root, rel));
  } catch {
    return null;
  }
  if (full !== root && !full.startsWith(root + path.sep)) return null;
  try {
    return fs.statSync(full).isFile() ? full : null;
  } catch {
    return null;
  }
}

export function plain(status: number, text: string): Res {
  return {
    status,
    headers: { "content-type": "text/plain; charset=utf-8" },
    body: Buffer.from(text, "utf8"),
  };
}

/** A GET of the app's panel's files, the kit or the blank page (module doc): its file, framed; else 404, a write 405. */
export function panelFiles(
  m: Manifest,
  method: string,
  urlPath: string,
  kit: string,
  platformPort: number,
  alsoAt?: number,
): Res {
  if (method !== "GET") return plain(405, "its panel's files are read only");
  if (urlPath === BLANK.path)
    return send(200, BLANK.body, "text/html; charset=utf-8", "no-store", framed(platformPort, alsoAt));
  const kitName = urlPath.startsWith("/_lighthouse/") ? urlPath.slice("/_lighthouse/".length) : null;
  const found = kitName !== null && KIT_NAMES.includes(kitName) ? path.join(kit, kitName) : panelFile(m, urlPath);
  if (!found) return plain(404, "not found");
  let raw: Buffer;
  try {
    raw = fs.readFileSync(found);
  } catch {
    return plain(404, "not found");
  }
  const kind =
    kitName !== null && KIT_NAMES.includes(kitName) ? (KIT_TYPES[path.extname(found)] ?? typeOf(found)) : typeOf(found);
  return send(200, raw, kind, "no-store", framed(platformPort, alsoAt));
}
