// The agent layer's refusals as agents/ answers them (the Python server's apps/calls.py's `serve`: AgentAPIError's
// kind its status -- not_found 404, refused 403, gone 410, invalid 400, any other 502; api/common.py's Errors: a
// route's 400 {error, ...its details}), and Python's names of the errors it says in its messageOf.
import { AppError, type Answer } from "../interfaces/dispatch.ts";
import { DB_DOWN, DB_TRANSACTION_LOST } from "../shared/store.ts";

/** An error of the agent service's (connections/services/'s RpcError, or a Refused of the platform's own made as
 * AgentAPI's): its
 * kind, its messageOf, its details; null for any other. */
export function agentError(err: unknown): { kind: string; message: string; details: Record<string, unknown> } | null {
  const e = err as { name?: string; kind?: unknown; message?: string; details?: unknown };
  if (!e || typeof e !== "object" || (e.name !== "RpcError" && e.name !== "Refused") || typeof e.kind !== "string")
    return null;
  return {
    kind: e.kind,
    message: String(e.message ?? ""),
    details: (e.details && typeof e.details === "object" ? e.details : {}) as Record<string, unknown>,
  };
}

/** Whether `err` is the agent layer's NotFound. */
export function notFound(err: unknown): boolean {
  return agentError(err)?.kind === "not_found";
}

/** What a call answers the agent layer's refusal with (calls.py's `serve`). */
export const AGENT_STATUS: Readonly<Record<string, number>> = { not_found: 404, refused: 403, gone: 410, invalid: 400 };

/** The call's answer, the agent layer's refusal made an AppError of its kind's status (calls.py's `serve`). */
export function refusals(fn: Answer): Answer {
  return async (c, a) => {
    try {
      return await fn(c, a);
    } catch (err) {
      const e = err instanceof AppError ? null : agentError(err);
      if (e) throw new AppError(e.message, AGENT_STATUS[e.kind] ?? 502);
      throw err;
    }
  };
}

/** An error's name, as an answer says it before its words: the agent layer's by its kind (NotFound, Refused, Gone,
 * Invalid), the database's (DatabaseError), or its own. */
export function errorName(err: unknown): string {
  if (err && typeof err === "object") {
    if ((err as { code?: unknown }).code === "ERR_SQLITE_ERROR") return "DatabaseError";
    const e = agentError(err);
    if (e)
      return { not_found: "NotFound", refused: "Refused", gone: "Gone", invalid: "Invalid" }[e.kind] ?? "AgentAPIError";
    return (err as Error).name || "Exception";
  }
  return "Exception";
}

/** The error's messageOf, as Python's str(exc) says them. */
export function messageOf(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

/** Whether the home could not be read now (calls.py's `_page_home`: AgentAPIError or sqlite3's OperationalError). */
export function notReadNow(err: unknown): boolean {
  const code = (err as { code?: unknown })?.code;
  return (
    agentError(err) !== null || code === "ERR_SQLITE_ERROR" || code === DB_DOWN || code === DB_TRANSACTION_LOST // (step 38.3)
  );
}
