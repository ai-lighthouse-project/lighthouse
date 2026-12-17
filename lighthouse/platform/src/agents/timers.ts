// (2026-12-10) An agent's status timers (lighthouse_timer): told how its background work is going -- every `every`
// minutes, or once in `in` minutes -- as a note of the lighthouse app's (`timer`) that wakes it where its turn is over,
// else one its next model call carries, as a program's lighthouse.notify does (running.ts's `tellAnswered`). What a note
// says is the platform's own knowledge of what the agent runs (`Running`, tools.ts's `runningFor`): its programs
// (exec.ts's `running`), the commands its executor runs for it (the executor's `running`, asked as the agent) with what
// each printed since the last note, and its calls of apps' tools still being answered (flights.ts) -- among them one
// its harness stopped waiting for (Claude Code moves a call to the background past 120 s, or for a message sent while
// it ran).
//
// Kept in a file of this platform's (<home>/run/timers.json, beside its answered programs) and armed again as it
// starts: a timer outlives the platform's restart, and one due while it was down is told once, as it starts. Run by
// the platform of the Lighthouse instance the agent's calls come to -- never another's. Ended: after its last note (`in`,
// or MOST_MINUTES after it was set), its agent closed (told no one), every one of its `about` ended (each one's own
// end is told the agent already), nothing of the agent's running any more (no `about`: told so, once), or `cancel`.
import fs from "node:fs";
import path from "node:path";
import type { ListedTool } from "../interfaces/agents.ts";
import type { ToolResult } from "../interfaces/apps.ts";

export const TIMER = "lighthouse_timer";
/** The lighthouse app's message a timer's note is (apps/lighthouse/app.toml's [[messages]] `timer`). */
export const TIMER_SAID = "timer";
export const FROM_TIMER = (id: string) => `(From lighthouse_timer: timer ${id}) `;
/** Minutes: the least `every` and `in`, the most `every`, the most `in`, and the longest a timer lasts. */
export const LEAST_MINUTES = 1;
export const MOST_EVERY = 240;
export const MOST_IN = 1440;
export const MOST_MINUTES = 1440;
/** The most timers an agent keeps at once. */
export const MOST_TIMERS = 5;
/** What a note shows of what a command or program printed since the last: its last lines, so many characters at most. */
export const SHOWN_LINES = 12;
export const SHOWN_CHARS = 1500;
/** How long a note waits to be tried again where it could not be told (the agent service not up yet), ms. */
const RETRY = 30_000;
/** Reads of a command's output a note makes at most, catching up on what it printed (each 30,000 characters). */
const READS = 5;

/** A timer as it is kept (`file`). Times in ms since the epoch. */
export interface Timer {
  id: string;
  agent: string;
  group: string;
  channel: string;
  every: number | null;
  at: number;
  until: number;
  about: string[];
  note: string;
  set: number;
  /** what of each program's or command's output it was told already: the `next` its last read answered */
  read: Record<string, number>;
}

/** What one agent runs now, as a note tells it. */
export interface Running {
  programs: Record<string, unknown>[];
  commands: Record<string, unknown>[];
  /** its calls of apps' tools still being answered: the tool, the app, what it was for, how long (s) */
  calls: { tool: string; app: string; label: string; seconds: number }[];
  /** why its commands could not be read, where they could not */
  unread?: string;
}

export interface TimerParts {
  /** where the timers are kept (none: nowhere -- a test's) */
  file: string | null;
  /** what the agent of `t` runs now; null: it is no longer an agent here (its timers end) */
  running(t: Timer): Promise<Running | null>;
  /** what its program or command `id` printed from `after` on -> {output, next}; null: not known */
  output(t: Timer, id: string, after: number): Promise<{ output: string; next: number } | null>;
  /** a note told the agent of `t`, waking it where its turn is over -> false: told no one (it was closed). Throws
   * where it could not be told now (tried again) */
  tell(t: Timer, text: string, said: Record<string, unknown>): Promise<boolean>;
  changed?(timer: Timer): void;
  now?(): number;
}

const answer = (text: string, isError = false): ToolResult => ({ content: [{ type: "text", text }], isError });
const minutes = (ms: number) => {
  const m = Math.max(0, Math.round(ms / 60_000));
  return m >= 120 ? `${Math.round(m / 60)} h` : `${m} min`;
};
const ran = (seconds: unknown) => minutes(Number(seconds || 0) * 1000);
const str = (v: unknown) => (typeof v === "string" ? v : "");
const oneLine = (s: string, most = 120) => s.split(/\s+/).filter(Boolean).join(" ").slice(0, most);

/** The last SHOWN_LINES lines of `text`, SHOWN_CHARS at most, each indented under its item. */
function tail(text: string): string {
  const lines = text.replace(/\s+$/, "").split("\n");
  let shown = lines.slice(-SHOWN_LINES).join("\n");
  if (shown.length > SHOWN_CHARS) shown = shown.slice(-SHOWN_CHARS);
  const cut = lines.length > SHOWN_LINES || shown.length < text.trim().length ? "    ...\n" : "";
  return (
    cut +
    shown
      .split("\n")
      .map((l) => `    ${l}`)
      .join("\n")
  );
}

export class Timers {
  private readonly p: TimerParts;
  private timers: Timer[] = [];
  private armed: ReturnType<typeof setTimeout> | null = null;
  private firing = false;

  constructor(parts: TimerParts) {
    this.p = parts;
    this.timers = this.load();
    this.arm();
  }

  private now(): number {
    return this.p.now ? this.p.now() : Date.now();
  }

  /** The timers of agent `agent` (its actor's id). */
  of(agent: string): Timer[] {
    return this.timers.filter((t) => t.agent === agent);
  }

  /** Timers displayed in the pane of the actor that scheduled them. */
  forChannels(channels: readonly string[]): Timer[] {
    return this.timers.filter((t) => channels.includes(t.agent) || channels.includes(t.channel));
  }

  /** lighthouse_timer, for the agent `who`: one set, one cancelled, or its timers listed (module doc). `running` what it
   * runs now (an `about` must name one of it). */
  async tool(
    who: { agent: string; group: string; channel: string },
    args: Record<string, unknown>,
    running: () => Promise<Running | null>,
  ): Promise<ToolResult> {
    const mine = this.of(who.agent);
    const now = this.now();
    if (args.cancel !== undefined && args.cancel !== null && args.cancel !== "") {
      const id = String(args.cancel).trim();
      const timer = mine.find((t) => t.id === id);
      if (!timer)
        return answer(
          `${TIMER}: no timer ${id} of yours${mine.length ? ` (yours: ${mine.map((t) => t.id).join(", ")})` : ""}`,
          true,
        );
      this.drop(timer);
      return answer(`Timer ${id} cancelled.`);
    }
    const every = args.every,
      once = args.in;
    if ((every === undefined || every === null) && (once === undefined || once === null)) {
      if (!mine.length) return answer("You have no timers.");
      return answer(
        "Your timers:\n" +
          mine
            .map(
              (t) =>
                `- ${t.id}: ${t.every !== null ? `every ${t.every} min` : "once"}, next in ${minutes(t.at - now)}` +
                (t.about.length ? `, about ${t.about.join(", ")}` : "") +
                (t.note ? ` -- ${t.note}` : ""),
            )
            .join("\n"),
      );
    }
    if (every !== undefined && every !== null && once !== undefined && once !== null)
      return answer(`${TIMER}: \`every\` or \`in\`, not both`, true);
    const n = Number(every ?? once);
    const most = every !== undefined && every !== null ? MOST_EVERY : MOST_IN;
    if (!Number.isFinite(n) || n < LEAST_MINUTES || n > most)
      return answer(
        `${TIMER}: \`${every !== undefined && every !== null ? "every" : "in"}\` is minutes, ${LEAST_MINUTES} to ${most}`,
        true,
      );
    if (mine.length >= MOST_TIMERS)
      return answer(
        `${TIMER}: you have ${MOST_TIMERS} timers already -- cancel one first (${mine.map((t) => t.id).join(", ")})`,
        true,
      );
    const about = (Array.isArray(args.about) ? args.about : args.about ? [args.about] : [])
      .map((a) => String(a).trim())
      .filter(Boolean);
    if (about.length) {
      const now_ = await running();
      const ids = new Set([...(now_?.programs ?? []), ...(now_?.commands ?? [])].map((x) => String(x.id)));
      const not = about.filter((a) => !ids.has(a));
      if (not.length)
        return answer(
          `${TIMER}: ${not.join(", ")}: no program or command of yours runs with that id -- lighthouse_running lists them`,
          true,
        );
    }
    const id = this.nextId(who.agent);
    const t: Timer = {
      id,
      agent: who.agent,
      group: who.group,
      channel: who.channel,
      every: every !== undefined && every !== null ? n : null,
      at: now + n * 60_000,
      until: now + MOST_MINUTES * 60_000,
      about,
      note: oneLine(str(args.note), 300),
      set: now,
      read: {},
    };
    this.timers.push(t);
    this.save();
    this.p.changed?.(t);
    this.arm();
    return answer(
      `Timer ${id} set: ${t.every !== null ? `every ${n} min` : `once, in ${n} min`}` +
        (about.length ? `, about ${about.join(", ")} (it ends once they have)` : "") +
        (t.every !== null ? `, until nothing of yours runs in the background, ${MOST_MINUTES / 60} h at most` : "") +
        ". Each update is a message that wakes you if your turn is over: end your turn or go on with other work -- " +
        "don't wait or poll for it.",
    );
  }

  /** Each timer due now told (`fire`), then the next armed. A test's clock calls it itself. */
  async tick(): Promise<void> {
    if (this.firing) return;
    this.firing = true;
    try {
      const due = this.timers.filter((t) => t.at <= this.now());
      for (const t of due) await this.fire(t);
    } finally {
      this.firing = false;
      this.arm();
    }
  }

  /** Timer `t` told: what its agent runs now (module doc), then armed again, or ended. */
  private async fire(t: Timer): Promise<void> {
    const now = this.now();
    let r: Running | null;
    try {
      r = await this.p.running(t);
    } catch (err) {
      r = { programs: [], commands: [], calls: [], unread: String((err as Error)?.message ?? err) };
    }
    if (r === null) return this.drop(t);
    const watched = (x: Record<string, unknown>) => !t.about.length || t.about.includes(String(x.id));
    const programs = r.programs.filter(watched);
    const commands = r.commands.filter(watched);
    const calls = t.about.length ? [] : r.calls;
    if (t.about.length && !programs.length && !commands.length) return this.drop(t); // (each told its end)
    const nothing = !programs.length && !commands.length && !calls.length;
    const last = t.every === null || nothing || now + t.every * 60_000 > t.until;
    const items: string[] = [];
    for (const p of programs) {
      const said = await this.since(t, String(p.id));
      const waiting = p.waiting
        ? `, now waiting on ${str(p.latest) || "a call"}`
        : p.latest
          ? `, latest call ${str(p.latest)}`
          : "";
      items.push(
        `- program ${p.id}${p.description ? ` "${oneLine(str(p.description))}"` : ""}: running ${ran(p.seconds)}` +
          (p.timeout ? ` (its time limit ${ran(p.timeout)})` : "") +
          `, ${Number(p.calls || 0)} calls${waiting}.` +
          said,
      );
    }
    for (const c of commands) {
      const said = await this.since(t, String(c.id));
      items.push(`- command ${c.id} \`${oneLine(str(c.command), 160)}\`: running ${ran(c.seconds)}.` + said);
    }
    for (const c of calls)
      items.push(
        `- ${c.tool} (${c.app})${c.label ? `: ${oneLine(c.label)}` : ""}: being answered for ${ran(c.seconds)}.`,
      );
    const head = `${FROM_TIMER(t.id)}${t.note ? `You asked: ${t.note}\n` : ""}`;
    const body = nothing
      ? "Nothing of yours runs in the background now."
      : `What runs in the background for you, ${minutes(now - t.set)} after you set this timer:\n${items.join("\n")}` +
        (r.unread ? `\n(Your commands could not be read: ${r.unread}.)` : "");
    const next = last
      ? `\nThis was timer ${t.id}'s last update${nothing && t.every !== null ? ": nothing of yours runs any more" : ""}.`
      : `\nNext update in ${t.every} min (lighthouse_timer with cancel "${t.id}" stops it).`;
    const summary = nothing
      ? "nothing runs in the background"
      : [
          programs.length ? `${programs.length} program${programs.length > 1 ? "s" : ""}` : "",
          commands.length ? `${commands.length} command${commands.length > 1 ? "s" : ""}` : "",
          calls.length ? `${calls.length} call${calls.length > 1 ? "s" : ""}` : "",
        ]
          .filter(Boolean)
          .join(", ") + " running";
    let told: boolean;
    if (!this.timers.includes(t)) return;
    try {
      told = await this.p.tell(t, head + body + next, { kind: TIMER_SAID, fields: { id: t.id, summary } });
    } catch {
      if (!this.timers.includes(t)) return;
      t.at = now + RETRY; // (the agent service not up yet: tried again)
      this.save();
      this.p.changed?.(t);
      return;
    }
    if (!told || last) return this.drop(t);
    if (!this.timers.includes(t)) return; // cancellation during delivery
    t.at = now + (t.every as number) * 60_000;
    this.save();
    this.p.changed?.(t);
  }

  /** What program or command `id` printed since timer `t` last told of it, as a note shows it ("" if nothing). */
  private async since(t: Timer, id: string): Promise<string> {
    let after = t.read[id] ?? 0;
    let printed = "";
    for (let i = 0; i < READS; i++) {
      const got = await this.p.output(t, id, after).catch(() => null);
      if (got === null || got.next <= after) break;
      printed = (printed + got.output).slice(-SHOWN_CHARS * 4);
      after = got.next;
      if (got.output.length < 30_000) break;
    }
    t.read[id] = after;
    return printed.trim()
      ? ` Printed since the last update:\n${tail(printed)}`
      : " Nothing printed since the last update.";
  }

  private nextId(agent: string): string {
    const taken = new Set(this.of(agent).map((t) => t.id));
    let n = 1;
    while (taken.has(`t${n}`)) n++;
    return `t${n}`;
  }

  private drop(timer: Timer): void {
    if (!this.timers.includes(timer)) return;
    this.timers = this.timers.filter((t) => t !== timer);
    this.save();
    this.p.changed?.(timer);
    this.arm();
  }

  /** The next due armed (a timer kept nowhere, unref'd: it never holds the platform up). */
  private arm(): void {
    if (this.armed !== null) clearTimeout(this.armed);
    this.armed = null;
    if (!this.timers.length || this.p.now) return; // (a test's clock: its own ticks)
    const wait = Math.max(0, Math.min(...this.timers.map((t) => t.at)) - this.now());
    this.armed = setTimeout(() => void this.tick(), Math.min(wait, 2 ** 31 - 1));
    this.armed.unref?.();
  }

  /** Stopped: no timer armed (the platform's stop; what is kept stays kept). */
  stop(): void {
    if (this.armed !== null) clearTimeout(this.armed);
    this.armed = null;
  }

  private load(): Timer[] {
    if (this.p.file === null) return [];
    try {
      const got = JSON.parse(fs.readFileSync(this.p.file, "utf8")) as { timers?: unknown };
      return Array.isArray(got.timers) ? (got.timers as Timer[]).filter((t) => t && typeof t.id === "string") : [];
    } catch {
      return [];
    }
  }

  private save(): void {
    if (this.p.file === null) return;
    fs.mkdirSync(path.dirname(this.p.file), { recursive: true });
    const tmp = `${this.p.file}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify({ timers: this.timers }, null, 1));
    fs.renameSync(tmp, this.p.file);
  }
}

/** Where a platform keeps its timers: beside its answered programs (exec.ts's `programsAt`); none, nowhere. */
export const timersFile = (programsAt?: { registry: string }): string | null =>
  programsAt ? path.join(path.dirname(programsAt.registry), "timers.json") : null;

/** lighthouse_timer as agents are given it (told.ts's AG_TOOLS). */
export const TIMER_TOOL: ListedTool = {
  name: TIMER,
  inputSchema: {
    type: "object",
    properties: {
      every: { type: "number", description: `Minutes between updates (${LEAST_MINUTES} to ${MOST_EVERY}).` },
      in: { type: "number", description: `Instead: one update, in so many minutes (${LEAST_MINUTES} to ${MOST_IN}).` },
      about: {
        type: "array",
        items: { type: "string" },
        description:
          "Programs' or commands' ids (as lighthouse_running lists them) to tell of alone; it ends once they have.",
      },
      note: { type: "string", description: "Your own words it repeats with each update: what to check then." },
      cancel: { type: "string", description: "A timer's id: stopped." },
    },
  },
  description:
    "Be told how your background work is going while you do other things or end your turn: every `every` minutes (or " +
    "once, `in` minutes from now), a message lists what runs for you -- your programs, the commands your executor " +
    "runs, what each printed since the last update, and your calls of apps' tools still being answered (one your " +
    "harness moved to the background among them) -- and wakes you if your turn is over. It ends once nothing of " +
    `yours runs (or what \`about\` names has ended), after one \`in\`, or after ${MOST_MINUTES / 60} h. \`cancel\`: a ` +
    "timer's id. No arguments: your timers. Don't sleep or poll instead.",
};
