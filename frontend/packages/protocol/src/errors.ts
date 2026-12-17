// A call's failure, by its kind -- as lighthouse_interface's errors are: refused, busy (a refusal that may pass later: an
// agent's terminal busy), not_found, gone, invalid; and those of the transport (timeout, error).

/** The kinds of a failure the definition names. */
export const KINDS = ["refused", "busy", "not_found", "gone", "invalid"] as const;

/** A call's failure: its kind, and, an HTTP request's, its status. */
export interface LighthouseError extends Error {
  kind: string;
  status?: number;
}

/** A failure of `kind` (none: "error"), saying `message` (none: its kind). */
export const failure = (kind: string | null | undefined, message?: string | null): LighthouseError =>
  Object.assign(new Error(message || kind || "error"), { kind: kind || "error" });

/** A failure's kind by an HTTP answer's status, where the answer names none (a backend's refusals: invalid 400,
 * refused 403, not_found 404, busy 409; a request's gone or timed out). */
export const KIND_OF_STATUS: Readonly<Record<number, string>> = {
  400: "invalid",
  403: "refused",
  404: "not_found",
  405: "invalid",
  409: "busy",
  410: "gone",
  502: "gone",
  504: "timeout",
};

/** A failed HTTP answer as an Error: the backend's {"error": kind, "message"} -- or an older {"error": message} -- its
 * kind by its status where it names none; `text`, its body, said where it is no such object. */
export function failed(status: number, got: unknown, text?: string): LighthouseError {
  const byStatus = KIND_OF_STATUS[status] || "error";
  const body = got && typeof got === "object" ? (got as { error?: unknown; message?: unknown }) : null;
  const named = !!body && typeof body.error === "string";
  const kind = named && body!.message !== undefined ? String(body!.error) : byStatus;
  const message = named
    ? String(body!.message !== undefined ? body!.message : body!.error)
    : String(text || "").slice(0, 300) || `${status}`;
  return Object.assign(new Error(message), { kind, status });
}
