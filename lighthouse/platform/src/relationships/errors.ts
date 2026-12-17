// What relationships/ refuses (application_layer/server/folders/errors.py, tasks.py's TaskError), each a ValueError's
// in the Python server -- a route's 400 {error} -- and the agent layer's refusals as they reach it.

/** A folder that cannot be made, named, moved or found as asked: its text says why (a call's "refused", 403). */
export class FolderError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ValueError";
  }
}

/** A change of groups the agent layer made whose folders the list could not then file (its records not taken): the
 * agents moved, the folders not -- said as a refusal is, the scopes set and the list rung all the same. */
export class PartlyDone extends FolderError {}

/** A task that cannot be made, changed or found as asked: its text says why (a call's "invalid", 400). */
export class TaskError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ValueError";
  }
}

/** A caller's mistake (a ValueError's in the Python server): a route's 400, a call's "invalid". */
export class Mistake extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ValueError";
  }
}

/** A refusal of the agent layer's kind (AgentAPI's Refused), made here: what a call back answers as "refused". */
export class Refused extends Error {
  readonly kind = "refused";
  readonly details: Record<string, unknown> = {};

  constructor(message: string) {
    super(message);
    this.name = "Refused";
  }
}

/** An error of the agent service's (connections/services/'s RpcError: AgentAPIError's kind, its words, its details), or
 * null. */
export function agentError(err: unknown): { kind: string; message: string; details: Record<string, unknown> } | null {
  const e = err as { name?: string; kind?: unknown; message?: string; details?: unknown };
  if (!e || (e.name !== "RpcError" && e.name !== "Refused") || typeof e.kind !== "string") return null;
  return {
    kind: e.kind,
    message: String(e.message ?? ""),
    details: (e.details && typeof e.details === "object" ? e.details : {}) as Record<string, unknown>,
  };
}

/** Whether `err` is a caller's mistake (a ValueError's in the Python server): a route answers it 400. */
export function mistaken(err: unknown): boolean {
  return (err as Error)?.name === "ValueError";
}

/** What the marks refuse (marks/): a caller's mistake, said as the Python server's ValueError was (a route's 400, a
 * call's
 * "invalid"). */
export class MarkError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ValueError";
  }
}
