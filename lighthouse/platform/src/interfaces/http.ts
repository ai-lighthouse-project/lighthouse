// What a part's routes are made of (connections/http/ serves them: DESIGN.md, step 15, section 2's `Http`): a request
// as a route reads it, its answer, and the routes a part registers.

/** A request as a route reads it. */
export interface Req {
  method: string;
  /** its path, %-decoded as ASGI's `path` is, its leading slashes made one */
  path: string;
  /** the query as the page's routes read it: the first value of each name, a value left blank no value */
  query: Record<string, string>;
  /** its headers, lower case, one value each */
  headers: Record<string, string>;
  /** the path's named pieces */
  params: Record<string, string>;
  /** its body, read (a write's alone; GET: empty) */
  body: Buffer;
  /** the port it came in on */
  port: number;
  /** the address it came from */
  client: string;
  /** aborted once its client hangs up before it is answered (the page's own origin's routes: connections/http/) */
  gone?: AbortSignal;
}

/** (32.4b, DESIGN.md "Step 32") A file an app's backend on another machine answered with: on that machine's disk, to
 * be checked and served there (shared/served_file.ts's `fileUnder` over `folders`, by that machine's window:
 * connections/http/files_there.ts), never read on this one. */
export interface FileThere {
  machine: string;
  path: string;
  /** the folders it may be served from there (apps/backends/served_files.ts's `servedFolders`, made that machine's) */
  folders: string[];
  /** what the 403 says where it is under none of them */
  refused: string;
  supervisorFile?: { size: number; mtime: number; version: string };
}

/** A request's answer, as a backend gave it (app_backend.py's Response): a body; or a stream -- `events` (name, value)
 * pairs, `chunks` (bytes) or `frames` ({head, data}) -- as each comes, `close()` once it is over however; or a file
 * on disk, served as it is, its ranges as asked for. */
export interface BackendResponse {
  status: number;
  headers: Record<string, string>;
  body: Buffer;
  stream?: {
    kind: "events" | "chunks" | "frames";
    items: AsyncIterable<unknown>;
    close(): void;
  };
  file?: { path: string; mediaType: string; filename: string; download: boolean; there?: FileThere };
}

/** An answer to a request: its status, its headers (lower case), its body -- or, `stream`, a body sent piece by piece
 * as each comes (server-sent events, a chunked body), `close()` once it is over however (the other side gone too); or,
 * `file`, a file on disk served as it is, its ranges as asked for (Starlette's FileResponse:
 * connections/http/ranges.ts) -- `there`: on another machine's disk, served there (32.4b). */
export interface Res {
  status: number;
  headers: Record<string, string>;
  body: Buffer;
  stream?: { pieces: AsyncIterable<Uint8Array>; close?: () => void };
  file?: {
    path: string;
    mediaType: string;
    filename: string | null;
    disposition: "inline" | "attachment";
    there?: FileThere;
  };
}

/** (32.4b) The headers between a full client's window and its server's platform for a file served there
 * (connections/http/files_there.ts): never a backend's (its answer's are dropped: `withoutOurs`), never the page's (the
 * window drops them before passing a request on). */
export const OURS = {
  /** a request passed on by a full client's window: that client's name on its server */
  via: "x-lighthouse-via",
  /** the server's answer to a request its window passed: the file, there, as JSON -- served by that window */
  fileThere: "x-lighthouse-file-there",
  /** the server's fetch from a window's own route: that window's files token */
  token: "x-lighthouse-files",
  /** the server's fetch from a window's own route: the file, as JSON */
  file: "x-lighthouse-file",
} as const;

/** A window's own route, the server's way to a file on its machine for a page elsewhere (32.4b). */
export const FILE_ROUTE = "/_lighthouse/file";
/** (32.4c) A window's own route for the shared files' reads of an instance on its machine: these ops alone. */
export const DOCS_ROUTE = "/_lighthouse/docs";
export const DOCS_OPS = ["listing", "about", "create", "files"] as const;
export type DocsOp = (typeof DOCS_OPS)[number];
/** What a window answers a DOCS_ROUTE op with, on its machine's disk (files/there.ts's `docsHere`, handed to it by
 * main.ts): `top`, the instance's folder there, every path held under it. */
export type DocsHere = (op: DocsOp, args: Record<string, unknown>, top: string) => Promise<unknown>;

/** `headers` less any of OURS: a backend's answer, or a page's request, says none of them. */
export function withoutOurs<T>(headers: Record<string, T>): Record<string, T> {
  const ours = new Set<string>(Object.values(OURS));
  return Object.fromEntries(Object.entries(headers).filter(([k]) => !ours.has(k.toLowerCase())));
}

/** A request to an app's backend's routes, on its own origin (/api/<path>, any method), as connections/http/ hands it
 * to apps/:
 * its own-origin checks made (connections/http/'s), its body read. */
export interface AppApiRequest {
  app: string;
  method: string;
  /** what follows /api/ (its path %-decoded) */
  path: string;
  /** the query as it came (undecoded) */
  query: string;
  headers: Record<string, string>;
  body: Buffer;
  /** the address it came from */
  client: string;
  /** the platform's own port (its answers framed by its page) */
  port: number;
}

export type Handler = (req: Req) => Res | Promise<Res>;

/** The routes of the platform's own origin, which a part adds its own to: each its owner's. */
export interface Routes {
  add(methods: string | readonly string[], path: string, handler: Handler, owner: string): void;
}
