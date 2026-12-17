// The platform an app's backend runs under, as it says so: its process's id -- from Lighthouse's hello (`pid`, protocol
// 1.6), the first and each reattach's (a platform started again: the new one's) -- and, until a hello says it, the
// environment the platform started the backend with (PLATFORM_PID_ENV); else the backend's parent (a platform that
// spawned it itself, before 1.6). A backend run by a supervisor has the supervisor for its parent, never the
// platform: what keeps the platform's work (Chat's running records) asks here.
export const PLATFORM_PID_ENV = "LIGHTHOUSE_PLATFORM_PID";

let said: number | null = null;

/** Lighthouse's hello read: the platform's process, where it says it. */
export function platformSaid(hello: Record<string, unknown>): void {
  const n = Number(hello.pid);
  if (Number.isInteger(n) && n > 0) said = n;
}

/** The process of the platform this backend runs under now (module doc). */
export function platformPid(): number {
  if (said !== null) return said;
  const given = Number(process.env[PLATFORM_PID_ENV]);
  return Number.isInteger(given) && given > 0 ? given : process.ppid;
}
