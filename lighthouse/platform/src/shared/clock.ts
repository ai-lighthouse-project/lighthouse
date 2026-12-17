// The one "now" of the platform (DESIGN.md, step 15, section 2's shared modules): the computer's clock, or -- a test's
// fixed clock, --clock-behind SECONDS -- held that far behind it; its apps' processes are told the same (LIGHTHOUSE_CLOCK_BEHIND: lighthouse_app's held clock).
export const CLOCK_ENV = "LIGHTHOUSE_CLOCK_BEHIND";

export class Clock {
  /** seconds it is held behind the computer's */
  readonly behind: number;

  constructor(behind = 0) {
    this.behind = behind;
  }

  /** Seconds since the epoch, a float. */
  now(): number {
    return Date.now() / 1000 - this.behind;
  }
}

// ---- times as text

/** Seconds since the epoch as lighthouse.db's rows and the platform's answers have always written a time:
 * `2026-12-03T10:00:00.123456+00:00` (UTC, to the microsecond; no fraction when it is whole). */
export function isoUtc(seconds: number): string {
  const micros = Math.round(seconds * 1e6);
  return isoMicros(micros);
}

/** Microseconds since the epoch, as isoUtc writes them. */
export function isoMicros(micros: number): string {
  const ms = Math.floor(micros / 1000);
  const extra = micros - ms * 1000;
  const d = new Date(ms);
  const pad = (n: number, w = 2) => String(n).padStart(w, "0");
  const frac = d.getUTCMilliseconds() * 1000 + extra;
  return (
    `${pad(d.getUTCFullYear(), 4)}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}` +
    `T${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}` +
    (frac ? `.${pad(frac, 6)}` : "") +
    "+00:00"
  );
}

let lastMicros = 0;

/** Now, by the computer's clock (not the held one), as isoUtc writes a time: each later than the one before. */
export function isoNow(): string {
  return isoMicros(nowMicros());
}

/** The computer's clock in microseconds, each read later than the one before. */
export function nowMicros(): number {
  const now = Math.round(performance.timeOrigin * 1000 + performance.now() * 1000);
  lastMicros = now > lastMicros ? now : lastMicros + 1;
  return lastMicros;
}
