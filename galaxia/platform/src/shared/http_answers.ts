// Answers as the page reads them, for every part's routes (application_layer/server/api/common.py's `send`, `answer`,
// `failure`, `not_found`, `_body`; its `Errors`: a route's failure as the page reads it -- HttpError):
// a body, its type as given (no charset added), not kept by the browser unless said; JSON as JSON.stringify writes it.

import type { Res } from "../interfaces/http.ts";
import { DB_DOWN, DB_TRANSACTION_LOST } from "./store.ts";

export type { Res };

export const REFUSED = "only the platform's own page may do that";

/** A response as http.server's handler sent it: its type as given, not kept by the browser (`cache`). */
export function send(
  status: number,
  body: Buffer | string,
  kind: string,
  cache = "no-store",
  headers: Record<string, string> = {},
): Res {
  return {
    status,
    headers: { "content-type": kind, "cache-control": cache, ...headers },
    body: typeof body === "string" ? Buffer.from(body, "utf8") : body,
  };
}

/** JSON as json.dumps writes it. */
export function answer(value: unknown, status = 200): Res {
  return send(status, dumps(value), "application/json");
}

export function failure(status: number, message: string, more: Record<string, unknown> = {}): Res {
  return answer({ error: message, ...more }, status);
}

export function notFound(body = "not found"): Res {
  return send(404, body, "text/plain");
}

/** `value` as JSON (a number that is not finite: null). */
export function dumps(value: unknown): string {
  return JSON.stringify(value === undefined ? null : value, (_k, v) =>
    typeof v === "number" && !Number.isFinite(v) ? null : v,
  );
}

/** A route's refusal: its status and its words, answered {"error": message, ...more} (common.py's Errors: a POST's
 * ValueError 400; any other failure 500 "<its type>: <its words>"). */
export class HttpError extends Error {
  readonly status: number;
  readonly more: Record<string, unknown>;

  constructor(status: number, message: string, more: Record<string, unknown> = {}) {
    super(message);
    this.name = "HttpError";
    this.status = status;
    this.more = more;
  }
}

/** A POST's body: a JSON object (common.py's `_body`), else an HttpError 400 -- an empty one too: "a JSON object,
 * please"; one not JSON, the JSON reader's own words. */
export function jsonBody(body: Buffer): Record<string, unknown> {
  if (!body.length) throw new HttpError(400, "a JSON object, please");
  let value: unknown;
  try {
    value = JSON.parse(body.toString("utf8"));
  } catch (err) {
    throw new HttpError(400, (err as Error).message);
  }
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new HttpError(400, "a JSON object, please");
  return value as Record<string, unknown>;
}

/** `err`'s plain words where it is a service the platform needs not answering -- the database service, met by its
 * client here (db_client.ts's DbDownError: code DB_DOWN; a transaction it lost meanwhile, DB_TRANSACTION_LOST) or by
 * the agent service, which refuses saying so (details
 * {unavailable: "database"}: client.py's DbDown, step 38.3); or the agent service's own "unavailable" (Lighthouse
 * restarting: 37.3a) -- else null. What a request or a page's call is answered with then (503; the kind
 * "unavailable"), never a stack's name; the next one works once the service is back. */
export function unavailable(err: unknown): string | null {
  const e = err as { code?: unknown; kind?: unknown; message?: unknown; details?: unknown } | null;
  if (!e) return null;
  const said = (e.details as { unavailable?: unknown } | null | undefined)?.unavailable;
  if (e.code === DB_DOWN || e.code === DB_TRANSACTION_LOST || e.kind === "unavailable" || said === "database")
    return String(e.message ?? "");
  return null;
}
