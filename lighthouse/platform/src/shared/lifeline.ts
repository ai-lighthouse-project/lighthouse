// The platform's lifeline (lighthouse/core/lifeline.py): a process the supervisor started ends once the supervisor is
// gone -- what main.ts watches, where it runs as the supervisor's child.

/** The supervisor's process id, as the supervisor tells its children. */
export const LIFELINE = "LIGHTHOUSE_SUPERVISOR_PID";

/** Stopped, as a SIGTERM stops it, once its parent is no longer the supervisor that started it: where this process is
 * the supervisor's child (`say`: how it says so). */
export function lifeline(say: (line: string) => void): void {
  const parent = Number(process.env[LIFELINE] || 0);
  if (!parent || process.ppid !== parent) return;
  const timer = setInterval(() => {
    if (process.ppid === parent) return;
    clearInterval(timer);
    say(`pid ${process.pid}: its supervisor (${parent}) is gone: ending`);
    process.kill(process.pid, "SIGTERM");
    setTimeout(() => process.exit(1), 15_000).unref();
  }, 1000);
  timer.unref();
}
