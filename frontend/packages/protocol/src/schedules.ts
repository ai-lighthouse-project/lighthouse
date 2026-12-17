// An app's SCHEDULES: work its backend does on its own, at times its manifest names (DESIGN.md, "5c. Schedules") --
// lighthouse_interface's schedules.py, in TypeScript, rule by rule; the interface's vectors (schedules.json) pin both
// (schedules.test.ts).
//
//     [[schedules]]
//     name = "listing"                       # its own name: what the backend is called with
//     at = ["00:15"]                         # times of day, 24-hour HH:MM -- or `every`, below
//     days = ["mon", "tue", "wed", "thu", "fri"]   # the days it runs (none: every day)
//     timezone = "America/New_York"          # where those times are (none: this computer's)
//     catch_up = true                        # a run missed -- the platform not running, the computer asleep -- run
//                                            # once as soon as it can (the default); false: skipped
//
// or `every = "30m"` ("Ns", "Nm", "Nh"; at least 1 minute) for a run that often, counted from midnight of each day it
// runs, so "6h" is 00:00, 06:00, 12:00 and 18:00.
//
// The host calls the backend's `scheduled(name, due)` with the time the run was due, one run of a schedule at a time.
// What it returns is when to try again: a number of seconds when the work couldn't be done yet (what it reads isn't out
// yet, the network is down), nothing when it is done. A newer due time takes the place of one still being tried, so a
// run that never succeeds stops at the next one.
//
//   Schedule                  one [[schedules]] table, read and checked (`parseSchedule`)
//   lastDue(s, now)           the latest time it was due, at or before `now` (epoch seconds), else null
//   nextDue(s, now)           the first time it is due after `now`
//   describeSchedule(s)       what it says, for the user: "at 00:15 Mon-Fri (America/New_York)"
//   scheduleToDict(s)         as the manifest's JSON has it
//
// Times in a zone are the platform's own (Intl's: Node's and a browser's alike), as Python's zoneinfo has them.
import { MANIFEST_SCHEMA } from "./interface.gen.ts";
import { cpCompare, pyInt, pyRe, pyRepr, type Numbers } from "./py.ts";

export const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
/** The least `every` may be, in seconds. */
export const EVERY_MIN = 60;
/** Days looked back for the latest due time: a week, and one more. */
export const LOOK_BACK = 8;
const AT = pyRe("^([01]\\d|2[0-3]):([0-5]\\d)$");
const EVERY = pyRe("^(\\d+)\\s*([smh])$");
const NAME = pyRe("^[a-z][a-z0-9_]*$");
const UNIT: Readonly<Record<string, number>> = { s: 1, m: 60, h: 3600 };
/** The keys a [[schedules]] table takes: the manifest's schema's (data/manifest.schema.json). */
const KEYS: readonly string[] = Object.keys(MANIFEST_SCHEMA.$defs.schedule.properties);

/** One of an app's schedules: `at` times of day ("HH:MM"), or a run `every` so many seconds from each midnight; on
 * `days` (0 Monday .. 6 Sunday; none: every day), in `timezone` (an IANA name; "": this computer's). */
export interface Schedule {
  readonly name: string;
  readonly at: readonly string[];
  readonly every: number;
  readonly days: readonly number[];
  readonly timezone: string;
  readonly catch_up: boolean;
}

// ---------------------------------------------------------------- days and times

/** A day of the calendar, by its number since 1970-01-01 (proleptic Gregorian, as Python's `date`). */
type Day = number;
const DAY_MS = 86_400_000;
/** date.weekday(): 0 Monday .. 6 Sunday. */
const weekday = (day: Day): number => (new Date(day * DAY_MS).getUTCDay() + 6) % 7;

const formats = new Map<string, Intl.DateTimeFormat>();
/** The wall clock in `zone` ("": this computer's) at epoch second `u`, as seconds of a clock with no zone (UTC's). */
function local(zone: string, u: number): number {
  let f = formats.get(zone);
  if (!f) {
    f = new Intl.DateTimeFormat("en-US", {
      timeZone: zone || undefined,
      hourCycle: "h23",
      era: "short",
      year: "numeric",
      month: "numeric",
      day: "numeric",
      hour: "numeric",
      minute: "numeric",
      second: "numeric",
    });
    formats.set(zone, f);
  }
  const p: Record<string, string> = {};
  for (const part of f.formatToParts(new Date(u * 1000))) p[part.type] = part.value;
  const year = p.era === "BC" || p.era === "B" ? 1 - Number(p.year) : Number(p.year);
  const at = new Date(0);
  at.setUTCFullYear(year, Number(p.month) - 1, Number(p.day));
  at.setUTCHours(Number(p.hour), Number(p.minute), Number(p.second), 0);
  return Math.floor(at.getTime() / 1000);
}

/** The epoch second the wall clock in `zone` reads `t` (seconds of a clock with no zone): a time a clock change skips
 * is the one after it, one it repeats the first -- fold 0, as zoneinfo and the computer's own mktime have it (Python's
 * datetime._mktime, its search ported). */
function stamp(zone: string, t: number): number {
  const at = (u: number): number => local(zone, u);
  const a = at(t) - t;
  const u1 = t - a;
  const t1 = at(u1);
  let b: number;
  if (t1 === t) {
    // a solution, but maybe not the first: look for an earlier one (fold 0)
    const u2 = u1 - 86400;
    b = at(u2) - u2;
    if (a === b) return u1;
  } else b = t1 - u1;
  const u2 = t - b;
  if (at(u2) === t) return u2;
  if (t1 === t) return u1;
  return Math.max(u1, u2); // in the gap: the offset before the change
}

/** The day it is in the schedule's zone at `now`. */
const today = (s: Schedule, now: number): Day => Math.floor(local(s.timezone, Math.floor(now)) / 86400);
const clock = (day: Day, h: number, m: number): number => day * 86400 + h * 3600 + m * 60;

/** Its times on day `d`, in order, as epoch seconds: none on a day it doesn't run. */
function times(s: Schedule, d: Day): number[] {
  if (s.days.length && !s.days.includes(weekday(d))) return [];
  if (s.at.length)
    return s.at
      .map((a) => {
        const c = [...a];
        return stamp(s.timezone, clock(d, pyInt(c.slice(0, 2).join("")), pyInt(c.slice(3).join(""))));
      })
      .sort((x, y) => x - y);
  const start = stamp(s.timezone, clock(d, 0, 0)),
    end = stamp(s.timezone, clock(d + 1, 0, 0));
  const out: number[] = [];
  for (let t = start; t < end; t += s.every) out.push(t);
  return out;
}

/** The latest time it was due at or before `now`, looking back LOOK_BACK days; null if none. */
export function lastDue(s: Schedule, now: number): number | null {
  const d = today(s, now);
  for (let back = 0; back <= LOOK_BACK; back++) {
    const got = times(s, d - back).filter((t) => t <= now);
    if (got.length) return got[got.length - 1];
  }
  return null;
}

/** The first time it is due after `now` (null: it never runs -- no day of the week). */
export function nextDue(s: Schedule, now: number): number | null {
  const d = today(s, now);
  for (let ahead = 0; ahead <= LOOK_BACK; ahead++) {
    const got = times(s, d + ahead).filter((t) => t > now);
    if (got.length) return got[0];
  }
  return null;
}

const title = (day: string): string => day[0].toUpperCase() + day.slice(1);

/** What the schedule says, for the user: "at 00:15 Mon-Fri (America/New_York)", "every 30 min". */
export function describeSchedule(s: Schedule): string {
  const when = s.at.length
    ? `at ${s.at.join(", ")}`
    : s.every % 3600 === 0
      ? `every ${s.every / 3600} h`
      : s.every % 60 === 0
        ? `every ${s.every / 60} min`
        : `every ${s.every} s`;
  let days = "";
  if (s.days.length && s.days.length < 7) {
    const ds = [...s.days].sort((a, b) => a - b);
    const run = ds.every((d, i) => d === ds[0] + i);
    days =
      run && ds.length > 2
        ? ` ${title(DAYS[ds[0]])}-${title(DAYS[ds[ds.length - 1]])}`
        : ` ${ds.map((d) => title(DAYS[d])).join(", ")}`;
  }
  return when + days + (s.timezone ? ` (${s.timezone})` : "");
}

/** The schedule as the manifest's JSON has it (Schedule.to_dict). */
export function scheduleToDict(s: Schedule): Record<string, unknown> {
  return {
    name: s.name,
    at: [...s.at],
    every: s.every,
    days: s.days.map((d) => DAYS[d]),
    timezone: s.timezone,
    catch_up: s.catch_up,
    said: describeSchedule(s),
  };
}

// ---------------------------------------------------------------- reading

/** Whether `tz` names a time zone: an IANA name the platform knows (no offset such as "+05:00": zoneinfo has none). */
export function isZone(tz: string): boolean {
  if (!/^[A-Za-z0-9_][A-Za-z0-9_+-]*(?:\/[A-Za-z0-9_+-]+)*$/.test(tz)) return false;
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: tz });
    return true;
  } catch {
    return false;
  }
}

const isDict = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v) && !(v instanceof Date);

/** A [[schedules]] table read and checked; `fail(key, why)` throws for what is wrong. `numbers`: how its numbers are
 * told apart, for what is said of one (py.ts). */
export function parseSchedule(
  d: unknown,
  i: number,
  fail: (key: string, why: string) => never,
  numbers: Numbers = "number",
): Schedule {
  const at = `schedules[${i}].`;
  const repr = (v: unknown): string => pyRepr(v, numbers);
  if (!isDict(d)) fail(at.replace(/\.+$/, ""), "a table");
  for (const k of Object.keys(d)) if (!KEYS.includes(k)) fail(at + k, `not a key here (these are: ${KEYS.join(", ")})`);
  const name = d.name;
  if (typeof name !== "string" || !NAME.test(name))
    fail(at + "name", "required: lowercase letters, digits and _, starting with a letter");
  let times: unknown = Object.hasOwn(d, "at") ? d.at : [];
  if (typeof times === "string") times = [times];
  if (!Array.isArray(times) || !times.every((t) => typeof t === "string" && AT.test(t)))
    fail(at + "at", 'times of day as "HH:MM" (24-hour), or a list of them');
  const every = Object.hasOwn(d, "every") ? d.every : null;
  let seconds = 0;
  if (every !== null && every !== undefined) {
    const m = typeof every === "string" ? EVERY.exec(every) : null;
    if (!m) fail(at + "every", `${repr(every)}: a count and a unit, "90s", "30m" or "6h"`);
    seconds = pyInt(m[1]) * UNIT[m[2]];
    if (seconds < EVERY_MIN) fail(at + "every", `${repr(every)}: at least 1 minute`);
  }
  if ((times as string[]).length > 0 === (every !== null && every !== undefined))
    fail(at.replace(/\.+$/, ""), "`at` (times of day) or `every`, one of them");
  const days = Object.hasOwn(d, "days") ? d.days : [];
  const day = (x: string): number => (DAYS as readonly string[]).indexOf([...x.toLowerCase()].slice(0, 3).join(""));
  if (!Array.isArray(days) || !days.every((x) => typeof x === "string" && day(x) >= 0))
    fail(at + "days", `a list of days: ${DAYS.join(", ")}`);
  const tz = Object.hasOwn(d, "timezone") ? d.timezone : "";
  if (typeof tz !== "string") fail(at + "timezone", 'an IANA time zone\'s name, such as "America/New_York"');
  if (tz && !isZone(tz)) fail(at + "timezone", `${repr(tz)}: no such time zone`);
  const catchUp = Object.hasOwn(d, "catch_up") ? d.catch_up : true;
  if (typeof catchUp !== "boolean") fail(at + "catch_up", `true or false, not ${repr(catchUp)}`);
  return {
    name,
    at: [...new Set(times as string[])].sort(cpCompare),
    every: seconds,
    days: [...new Set((days as string[]).map(day))].sort((a, b) => a - b),
    timezone: tz,
    catch_up: catchUp,
  };
}
