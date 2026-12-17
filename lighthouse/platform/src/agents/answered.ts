// (2026-12-09) A lighthouse_exec program that answered early (DESIGN.md, "Step 33", 5: "Answering early"; agents/exec.ts's
// module doc): lighthouse.answer_now answered its call, and it runs on, its agent's background task. Beside exec.ts, which
// runs it: what it prints kept for lighthouse_output (`Stream`), its notes held and told (lighthouse.notify: `notify`,
// `wake`), its end told and recorded (`over`), and the registry of those running on, which a restart's sweep ends
// (`sweep`: a previous run of this platform's alone).
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import type { ToolResult } from "../interfaces/apps.ts";
import {
  EXEC_ENDED,
  FROM_PROGRAMS,
  KILL,
  LABEL_CHARS,
  OUTPUT,
  PROGRAM_ENDED,
  PROGRAM_SAID,
  RUNNING,
  TASK_ENDED,
  TASK_STARTED,
} from "./exec_names.ts";
import { resultText } from "./running.ts";

/** How a program was stopped, its exec_ended's `stopped`: Esc (its call cancelled), lighthouse_kill, past its time, past
 * its memory. */
export type Stopped = "cancelled" | "killed" | "time" | "memory";

/** Where a run's records go (tools.ts's: its agent's channel and group), and the wait for them to be written. */
export interface Recorder {
  /** Publish live program rows for this agent's Chat. */
  chat?: boolean;
  record(kind: string, payload: Record<string, unknown>): void;
  flush(): Promise<void>;
}

/** What an answered program's limits are (exec.ts's LIMITS). */
export interface AnsweredLimits {
  answered: number;
  output: number;
  kept: number;
  notes: number;
  note: number;
  wakeEvery: number;
}

/** A program as answering early knows it (exec.ts's Live has all of it). */
export interface Answering {
  agent: string;
  description: string | null;
  /** lighthouse.answer_now came: its call answered, and it runs on, its agent's task (module doc) */
  answered: boolean;
  /** what it printed, all of it (its last LIMITS.stream characters): lighthouse_output's */
  stream: Stream;
  /** how it ended, once it has: the line its answer ends with, and how it was stopped (none: it ended itself) */
  end: { line: string; why: Stopped | null; code: number | null; seconds: number; printed: string } | null;
  /** its notes (lighthouse.notify) held for its next wake, when its last one woke its agent (ms), and the wake due */
  held: string[];
  lastWake: number;
  heldTimer: ReturnType<typeof setTimeout> | null;
}

/** Where an answered program's agent is, and how its end is told it (tools.ts's: its group and channel; `told`, the
 * note -- false where it was told no one: the agent closed). */
export interface AfterAnswer {
  group: string;
  channel: string;
  told: (text: string, said: Record<string, unknown>, wake: boolean) => Promise<boolean>;
}

/** The longest lighthouse_output waits for something printed (s). */
export const OUTPUT_WAIT = 60;

/** What a program printed, its last `most` characters kept, each numbered from its start (`end`): what lighthouse_output
 * reads from a point -- waiting, up to a while, for more while it runs. */
export class Stream {
  text = "";
  dropped = 0;
  closed = false;
  private readonly most: number;
  private readonly waiting = new Set<() => void>();
  constructor(most: number) {
    this.most = most;
  }

  get end(): number {
    return this.dropped + this.text.length;
  }

  add(text: string): void {
    this.text += text;
    if (this.text.length > this.most) {
      const over = this.text.length - this.most;
      this.dropped += over;
      this.text = this.text.slice(over);
    }
    this.wake();
  }

  close(): void {
    this.closed = true;
    this.wake();
  }

  private wake(): void {
    for (const w of [...this.waiting]) w();
    this.waiting.clear();
  }

  /** What it printed from `at` on, waiting up to `wait` ms for some while it runs -> {output, next, cut?}: `next`, where
   * to read on from; `cut`, characters past `at` no longer kept. */
  async after(at: number, wait: number, most = Infinity): Promise<{ output: string; next: number; cut?: number }> {
    if (this.end <= at && !this.closed && wait > 0)
      await new Promise<void>((r) => {
        const t = setTimeout(() => {
          this.waiting.delete(woke);
          r();
        }, wait);
        const woke = () => {
          clearTimeout(t);
          r();
        };
        this.waiting.add(woke);
      });
    const from = Math.max(at, this.dropped);
    const output = this.text.slice(Math.max(0, from - this.dropped)).slice(0, most); // (`most` a read: on from `next`)
    return { output, next: from + output.length, ...(from > at ? { cut: from - at } : {}) };
  }
}

/** A program's entry in the platform's list of answered programs running on (`Programs`' `registry`): whose, where,
 * and which platform -- and which run of it -- started it (the restart sweep's). */
interface Registered {
  run: string;
  platform: string;
  platform_run: string;
  group: string;
  channel: string;
  agent: string;
  description: string | null;
  started: number;
}

/** An answered program's limits held, its notes told, its end told, and those running on kept for a restart's sweep:
 * one platform's, `registry` the file it keeps them in (none: kept nowhere, and `sweep` ends none -- a test's),
 * `platform` its name, `runId` this run of it. */
export class Answered {
  readonly runId = crypto.randomUUID();
  readonly platform: string;
  private readonly registry: string | null;
  private readonly limits: AnsweredLimits;
  /** answered programs ended a while ago (LIMITS.kept), by their runs' ids: what lighthouse_output still reads */
  private readonly gone = new Map<string, { agent: string; stream: Stream; at: number; line: string }>();

  constructor(o: { registry: string | null; platform: string; limits: AnsweredLimits }) {
    this.registry = o.registry;
    this.platform = o.platform;
    this.limits = o.limits;
  }

  /** Why `answer_now` is refused where `running` of its agent's run on already (LIMITS.answered); null: it is not. */
  refused(running: number): string | null {
    const most = this.limits.answered;
    return running >= most
      ? `lighthouse.answer_now: ${most} of your programs already run on after answering -- wait for one to end, or ` +
          `stop one with ${KILL}; ${RUNNING} lists them`
      : null;
  }

  /** Its call's answer as it answers early: what it printed so far, and that it runs on. */
  text(run: string, so: string): string {
    return (
      so +
      (so && !so.endsWith("\n") ? "\n" : "") +
      `(program ${run} runs on as your background task, to its time limit: you are told when it ends, with what it ` +
      `prints from now on; ${OUTPUT}("${run}") reads what it prints meanwhile, ${KILL}("${run}") stops it)`
    );
  }

  /** It answered: written before its answer goes back -- its exec_ended, which the history pairs the answer with
   * (with its code's sha256), and its task (task_started: this platform's, and its run) -- and kept in the registry. */
  async began(
    run: string,
    live: Answering,
    o: {
      codeSha: string;
      calls: number;
      took: number;
      began: number;
      chatOutput?: string;
      recorder?: Recorder;
      after?: AfterAnswer;
    },
  ): Promise<void> {
    if (o.recorder !== undefined) {
      o.recorder.record(EXEC_ENDED, {
        run,
        code_sha256: o.codeSha,
        ok: true,
        exit: null,
        took: o.took,
        calls: o.calls,
        answered: true,
        ...(o.chatOutput === undefined ? {} : { output: o.chatOutput, chat: true }),
      });
      o.recorder.record(TASK_STARTED, {
        task: run,
        kind: "program",
        how: "started",
        label: (live.description ?? "a program").slice(0, LABEL_CHARS),
        platform: this.platform,
        platform_run: this.runId,
      });
      await o.recorder.flush().catch(() => {});
    }
    if (o.after !== undefined)
      this.register({
        run,
        platform: this.platform,
        platform_run: this.runId,
        group: o.after.group,
        channel: o.after.channel,
        agent: live.agent,
        description: live.description,
        started: o.began,
      });
  }

  /** A note of lighthouse.notify's once it answered (NOTIFY): held, and told -- now, where its last wake is
   * LIMITS.wakeEvery past, else together with those that come before it is -> its call's answer, or why refused
   * (`n`, how many it told before: LIMITS.notes at most). */
  async notify(run: string, live: Answering, words: string, n: number, after?: AfterAnswer) {
    if (n >= this.limits.notes)
      return { error: `lighthouse.notify: a program tells you ${this.limits.notes} times at most` };
    live.stream.add(words.endsWith("\n") ? words : words + "\n");
    live.held.push(words);
    const due = live.lastWake + this.limits.wakeEvery - Date.now();
    if (due <= 0) return { told: await this.wake(run, live, after) };
    if (live.heldTimer === null) live.heldTimer = setTimeout(() => void this.wake(run, live, after), due);
    return { told: "held", within: Math.ceil(due / 1000) };
  }

  /** (lighthouse_output) What program `id` of `agent` printed from `after` (characters from its start), waiting up to
   * `wait` seconds (OUTPUT_WAIT at most) for some while it runs, LIMITS.output a read -> {id, output, next, running,
   * cut?, ended?}; one that answered and ended is read for LIMITS.kept after; null: none of `agent`'s with that id
   * (another's the same as none). `live`: it, where it runs now. */
  async output(agent: string, id: string, live: Answering | undefined, after = 0, wait = 0) {
    const now = Date.now();
    for (const [k, g] of this.gone) if (now - g.at > this.limits.kept) this.gone.delete(k);
    const g = this.gone.get(id);
    const stream = live?.agent === agent ? live.stream : g?.agent === agent ? g.stream : null;
    if (stream === null) return null;
    const ms = Math.max(0, Math.min(Number(wait) || 0, OUTPUT_WAIT)) * 1000;
    const got = await stream.after(Math.max(0, Math.floor(Number(after) || 0)), ms, this.limits.output);
    const running = live !== undefined && !stream.closed;
    const ended = running ? null : (live?.end?.line ?? g?.line ?? null);
    return { id, ...got, running, ...(ended ? { ended } : {}) };
  }

  /** An answered program ended (module doc): its task over (task_ended), it kept a while for lighthouse_output, out of
   * the registry, its notes still held told with no wake of their own, and its end told its agent -- but one its agent
   * stopped itself (lighthouse_kill): told no one; nor one whose agent is closed (`after.told`'s). */
  async over(run: string, live: Answering, result: ToolResult, recorder?: Recorder, after?: AfterAnswer) {
    const end = live.end ?? { line: "ended", why: null, code: null, seconds: 0, printed: resultText(result) };
    this.gone.set(run, { agent: live.agent, stream: live.stream, at: Date.now(), line: end.line });
    recorder?.record(TASK_ENDED, { task: run });
    await recorder?.flush().catch(() => {});
    this.unregister(run);
    if (end.why === "killed" || after === undefined) {
      if (live.heldTimer !== null) clearTimeout(live.heldTimer);
      return;
    }
    await this.wake(run, live, after, false); // (its notes still held: a note its end's wake carries)
    const { text, said } = programEnded(run, live.description, end, end.printed);
    await after.told(text, said, true).catch(() => false);
  }

  /** An answered program's notes held (lighthouse.notify) told its agent together, as one note -- waking it where its
   * turn is over (`wake`: at most once every LIMITS.wakeEvery, NOTIFY) -> whether told (none held: false). */
  async wake(run: string, live: Answering, after?: AfterAnswer, wake = true): Promise<boolean> {
    if (live.heldTimer !== null) {
      clearTimeout(live.heldTimer);
      live.heldTimer = null;
    }
    const words = live.held.splice(0);
    if (!words.length || after === undefined) return false;
    if (wake) live.lastWake = Date.now();
    const { text, said } = programSaid(run, live.description, words.join("\n"));
    return await after.told(text, said, wake).catch(() => false);
  }

  /** (module doc) The answered programs a previous run of this platform left running on -- cut off with it -- ended:
   * each its exec_ended {stopped: "restarted"} and task_ended recorded in its channel, and its agent told (`tell`,
   * which tells a closed one nothing). Another platform's, and this run's, are left as they are. One at a time, each
   * out of the registry once done: a `tell` that throws (the agent service not up yet) leaves the rest for the next
   * sweep. -> how many it ended. */
  async sweep(
    record: (group: string, channel: string, kind: string, payload: Record<string, unknown>) => void,
    tell: (group: string, channel: string, text: string, said: Record<string, unknown>) => Promise<boolean>,
  ): Promise<number> {
    let n = 0;
    for (const e of this.registered()) {
      if (e.platform !== this.platform || e.platform_run === this.runId) continue;
      record(e.group, e.channel, EXEC_ENDED, {
        run: e.run,
        ok: false,
        exit: null,
        stopped: "restarted",
        answered: true,
      });
      record(e.group, e.channel, TASK_ENDED, { task: e.run });
      const end = { line: "cut off: the platform restarted", why: null, code: null, seconds: 0 };
      const { text, said } = programEnded(e.run, e.description, end, "");
      await tell(e.group, e.channel, text, said);
      this.unregister(e.run);
      n += 1;
    }
    return n;
  }

  /** The registry's entries (none where there is none). */
  private registered(): Registered[] {
    if (this.registry === null) return [];
    try {
      const got = JSON.parse(fs.readFileSync(this.registry, "utf8")) as { programs?: unknown };
      return Array.isArray(got.programs) ? (got.programs as Registered[]) : [];
    } catch {
      return [];
    }
  }

  private writeRegistry(programs: Registered[]): void {
    if (this.registry === null) return;
    fs.mkdirSync(path.dirname(this.registry), { recursive: true });
    const tmp = `${this.registry}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify({ programs }, null, 1) + "\n");
    fs.renameSync(tmp, this.registry);
  }

  private register(e: Registered): void {
    this.writeRegistry([...this.registered().filter((r) => r.run !== e.run), e]);
  }

  private unregister(run: string): void {
    const kept = this.registered();
    if (kept.some((r) => r.run === run)) this.writeRegistry(kept.filter((r) => r.run !== run));
  }
}

/** What an answered program's agent is told as it ends (module doc): the note's text -- who it is from
 * (FROM_PROGRAMS), which program, how it ended, and what it printed since it answered -- and what it is, as data: the
 * lighthouse app's message `program_ended` (apps/lighthouse/app.toml), its fields what Chat fills its line with. */
export function programEnded(
  run: string,
  description: string | null,
  end: { line: string; why: Stopped | null; code: number | null; seconds: number },
  printed: string,
): { text: string; said: Record<string, unknown> } {
  const how = end.why !== null || end.code === null ? "Stopped" : end.code === 0 ? "Finished" : "Failed";
  const took = end.seconds ? ` after ${Math.round(end.seconds)} s` : "";
  const named = description ? ` "${description}"` : "";
  const body = printed.trim()
    ? `What it printed since it answered:\n${printed}`
    : "It printed nothing since it answered.";
  return {
    text: `${FROM_PROGRAMS}Program ${run}${named} ${how.toLowerCase()} (${end.line}${took}). ${body}`,
    said: {
      kind: PROGRAM_ENDED,
      fields: { description: description ?? "a program", how, result: `${end.line}${took}`, id: run },
    },
  };
}

/** What an answered program's agent is told as it says something (lighthouse.notify): the note's text, and what it is --
 * the lighthouse app's message `program_said`. */
export function programSaid(
  run: string,
  description: string | null,
  words: string,
): { text: string; said: Record<string, unknown> } {
  const named = description ? ` "${description}"` : "";
  return {
    text: `${FROM_PROGRAMS}Program ${run}${named}, still running, says: ${words}`,
    said: { kind: PROGRAM_SAID, fields: { description: description ?? "a program", text: words, id: run } },
  };
}
