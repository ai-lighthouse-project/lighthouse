// (app protocol 1.25) What the platform hands an app names an agent `agent`, as the SDKs do, and `channel` as before:
// the same id under both (DESIGN.md, "Agent, not actor").

/** `row` with `agent` beside its `channel` (null where it names none). */
export function withAgent<T extends Record<string, unknown>>(row: T): T & { agent: unknown } {
  return { ...row, agent: row.channel ?? null };
}
