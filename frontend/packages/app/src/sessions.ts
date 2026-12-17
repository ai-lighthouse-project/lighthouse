// Each `lighthouse` object's Session, kept apart from the object (which shows only the definition's calls): what the
// system tier binds its calls with (system.ts).
import { Invalid } from "./errors.ts";
import type { Session } from "./session.ts";

const SESSIONS = new WeakMap<object, Session>();

export function remember(lighthouse: object, session: Session): void {
  SESSIONS.set(lighthouse, session);
}

export function sessionOf(lighthouse: object): Session {
  const s = SESSIONS.get(lighthouse);
  if (!s) throw new Invalid("not a lighthouse object of @lighthouse/app's");
  return s;
}
