// The interface's vectors of schedules (lighthouse/platform/protocols/vectors/schedules.json), run
// against the protocol's: each schedule last due, next due and said as the Python says -- clock changes among them.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { describeSchedule, lastDue, nextDue, parseSchedule, scheduleToDict } from "./index.ts";

const VECTORS = path.resolve(import.meta.dirname, "../../../../lighthouse/platform/protocols/vectors/schedules.json");
interface Case {
  about: string;
  schedule: Record<string, unknown>;
  now: number;
  last: number | null;
  next: number | null;
  said: string;
}
const vectors = JSON.parse(fs.readFileSync(VECTORS, "utf8")) as { cases: Case[] };
const fail = (key: string, why: string): never => {
  throw new Error(`${key}: ${why}`);
};

describe("the schedules' vectors", () => {
  it("is due last, next and said as any implementation says", () => {
    assert.ok(vectors.cases.length >= 9);
    for (const c of vectors.cases) {
      const s = parseSchedule(c.schedule, 0, fail);
      assert.deepEqual([lastDue(s, c.now), nextDue(s, c.now), describeSchedule(s)], [c.last, c.next, c.said], c.about);
    }
  });
});

describe("a schedule", () => {
  it("in this computer's zone runs at its times", () => {
    const s = parseSchedule({ name: "s", every: "6h" }, 0, fail);
    const now = 1_795_626_000;
    const last = lastDue(s, now)!,
      next = nextDue(s, now)!;
    assert.ok(last <= now && now < next && next - last <= 7 * 3600, `${last} ${next}`);
  });

  it("is refused saying why, at its key", () => {
    const refused = (d: Record<string, unknown>): string => {
      try {
        parseSchedule(d, 2, fail);
      } catch (e) {
        return (e as Error).message;
      }
      return "";
    };
    assert.equal(refused({ name: "s", every: 30 }), 'schedules[2].every: 30: a count and a unit, "90s", "30m" or "6h"');
    assert.equal(refused({ name: "s", every: "59s" }), "schedules[2].every: '59s': at least 1 minute");
    assert.equal(
      refused({ name: "s", at: "9:00" }),
      'schedules[2].at: times of day as "HH:MM" (24-hour), or a list of them',
    );
    assert.equal(refused({ name: "s" }), "schedules[2]: `at` (times of day) or `every`, one of them");
    assert.equal(
      refused({ name: "s", at: "09:00", timezone: "Mars/Olympus" }),
      "schedules[2].timezone: 'Mars/Olympus': no such time zone",
    );
    assert.equal(
      refused({ name: "s", at: "09:00", timezone: "+05:00" }),
      "schedules[2].timezone: '+05:00': no such time zone",
    );
    assert.equal(refused({ name: "s", at: "09:00", catch_up: "no" }), "schedules[2].catch_up: true or false, not 'no'");
    assert.equal(
      refused({ name: "s", at: "09:00", days: ["mo"] }),
      "schedules[2].days: a list of days: mon, tue, wed, thu, fri, sat, sun",
    );
    assert.equal(
      refused({ name: "s", at: "09:00", often: 1 }),
      "schedules[2].often: not a key here (these are: name, at, every, days, timezone, catch_up)",
    );
  });

  it("reads its times and days as the Python does, and says them", () => {
    const s = parseSchedule({ name: "s", at: ["17:00", "09:00", "09:00"], days: ["Sunday", "MON", "wed"] }, 0, fail);
    assert.deepEqual(scheduleToDict(s), {
      name: "s",
      at: ["09:00", "17:00"],
      every: 0,
      days: ["mon", "wed", "sun"],
      timezone: "",
      catch_up: true,
      said: "at 09:00, 17:00 Mon, Wed, Sun",
    });
    assert.equal(describeSchedule(parseSchedule({ name: "s", every: "٣٠m" }, 0, fail)), "every 30 min");
    assert.equal(
      describeSchedule(parseSchedule({ name: "s", every: "90s", days: ["mon", "tue", "wed"] }, 0, fail)),
      "every 90 s Mon-Wed",
    );
  });
});
