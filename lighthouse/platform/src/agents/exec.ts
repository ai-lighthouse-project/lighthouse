// lighthouse_exec (DESIGN.md, "Step 33"): an agent's tool calls as a Python program -- one of the platform's own tools,
// taken by agents/tools.ts's `call` as a kind of call of its own, and part of routing: every call the program makes is
// handed back to that same `call`, as the agent whose lighthouse_exec call this is (`Caller`), so it is routed, checked
// and refused as the agent's own MCP call is.
//
// A program runs as a job of the supervisor (Jobs' `talk`: the platform starts no process itself), in a folder of its
// own, removed at its end: the watcher (exec/watch.py), outside the sandbox, which holds the limits -- its child's
// rlimits set before the sandbox starts, its memory watched on macOS -- and its one child the sandbox (sandbox.ts) with
// the library (exec/lighthouse.py) in it. The job's stdin and stdout are the program's line protocol:
//
//     the start      {"start": {code, tools}} to it: the program, the tools the agent may call as it starts
//                    (tools.ts's `programTools`)
//     a call         {"id", "tool", "args"} from it -> {"id", "result": MCP's {content, isError}} -- or {"id",
//                    "error"}: refused before it was made (past the calls a program may make, or in flight, or a
//                    program from a program)
//     what it prints {"print": text} from it (its fds 1 and 2)
//     an image       {"show": {mime, data}} from it (lighthouse.show; base64): an image part of the answer, after its
//                    text -- LIMITS.images at most, each LIMITS.image bytes at most, of IMAGE_TYPES; one past them
//                    said in what it printed instead (printed.ts's Shown)
//
// What it printed is the call's answer, cut past LIMITS.output -- with a line saying how it ended where it did not end
// well: an exit code, its time or memory passed, its call cancelled (the harness's Esc: MCP's `signal`). The job is
// killed then, its process group whole; an agent call it made still in flight cancelled with it (an app's tool
// already handed to its backend finishes, its answer dropped: apps/tools.ts takes no signal). Nothing of a program is
// kept for the next.
//
// What it did is recorded (33.2: DESIGN.md "Step 33", 7), in its agent's channel, through the `Recorder` tools.ts gives
// it -- records, never the conversation (lighthouse/agents/model/event_types.py's EXEC_RECORDS):
//
//     exec_call   {run, n, tool, kind, short, input, ok, output (cut past KEPT_OUTPUT), took}: each call it made, as
//                 it came back (n: its place among the program's calls, from 1). A machine call is made with `call`
//                 `<run>:<n>` in its arguments (CALL_ID; any the program gave overridden, its input recorded as the
//                 program gave it): the id its executor's records of it (file_touched, executor.ran) and the history's
//                 row of it (knowledge/history/programs.py) share, so each is paired with its call; and without the
//                 `description` the platform gave its tool (DESCRIBED: a command's, for the user), which its input
//                 keeps
//     exec_ended  {run, code_sha256, ok, exit, took, calls}: the run, once it ended -- written, and flushed, before its
//                 answer goes back: the history reader pairs a lighthouse_exec call with the latest run of its code
//                 before its result (knowledge/history/programs.py), so the run is there when the result is
//     task_started {task, kind "command", how "started", label, call, waited_on?}: a command its executor's `run` left
//                 running -- in the background, or past its wait (its answer `running`) -- its agent's background task
//                 from then on, as a harness's own record says one of its own (harnesses/base.py's Facts): `task` the
//                 executor's id of it, `label` its description (else its command), `call` its CALL_ID, which the
//                 executor's executor.ran of its end carries and which ends it (knowledge/state/step.py's `_ran`);
//                 `waited_on` as the program gave it (WAITED_ON), not given where it gave none. So Chat lists it
//                 among the agent's background tasks, and its status says it, until it ends
//
// The limits (the user's, 2026-12-06; constants until a setting has them): LIMITS -- each held outside the program:
// its time, calls and output here, its memory, CPU and files by the watcher, and its time by the watcher too, LIMITS.beyond
// seconds past it (TIME): so no program outlives its time where the platform is gone meanwhile (restarted) -- 6 of
// them did, for up to 21 hours, before (2026-12-08). No limit on the programs running at once, an agent's or in all
// (the user's, 2026-12-08): each ends at its time, and its agent can see and stop its own.
//
// What runs, the agent's own (the user's, 2026-12-08: a harness stops waiting for a long call -- Claude Code moves one
// past 120 s to the background -- while its program runs on): `running(agent)` lists the agent's programs running now
// (lighthouse_running: tools.ts, with its commands), `kill(agent, id)` stops one (lighthouse_kill) as Esc does -- its record
// says how it was stopped (exec_ended's `stopped`). A program that ends -- however: stopped, past its time, or
// done -- while a command of its is in flight (its executor's `run`, not left in the background) has that command
// stopped with it, found by its call's id among the executor's `running` and stopped with its `stop`; else its answer
// says why not. (A command it left running on purpose -- `background` -- is its agent's task: left running.)
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import readline from "node:readline";
import type { ListedTool } from "../interfaces/agents.ts";
import type { ToolResult } from "../interfaces/apps.ts";
import { NO_SUPERVISOR, type Jobs } from "../interfaces/services.ts";
import { rootFrom } from "../shared/build_paths.ts";
import { FLAGS, Sandboxes, type Made } from "./sandbox.ts";
import { endCommands, lastCall, resultText, type RunningProgram } from "./running.ts";
export type { RunningProgram } from "./running.ts";

import {
  ANSWER_NOW,
  CALL_ID,
  DESCRIBED,
  EXEC,
  EXEC_CALL,
  EXEC_ENDED,
  EXEC_STARTED,
  KILL,
  LABEL_CHARS,
  NOTIFY,
  TASK_STARTED,
} from "./exec_names.ts";
import { Answered, Stream, type AfterAnswer, type Answering, type Recorder, type Stopped } from "./answered.ts";
import { IMAGE_TYPES, Printed, Shown, kept, sized } from "./printed.ts";
export * from "./exec_names.ts";
export { IMAGE_TYPES };
export { programRecords } from "./exec_records.ts";
export { Answered, OUTPUT_WAIT, Stream, programEnded, programSaid } from "./answered.ts";
export type { AfterAnswer, Recorder, Stopped } from "./answered.ts";

/** What the watcher says on stderr when it killed its program for its memory (exec/watch.py's MEMORY). */
export const MEMORY = "lighthouse_exec: stopped: memory";
/** What the watcher says on stderr when it killed its program past its time (exec/watch.py's TIME): `beyond` seconds
 * after the platform's own stop should have -- the platform gone meanwhile, or late. */
export const TIME = "lighthouse_exec: stopped: time";

/** A program's limits: its time (`wall` seconds by default, `most` at most; the watcher's own stop `beyond` seconds
 * after it), memory and a file's size (bytes), what it prints (characters), its calls (all told, and at once), and the
 * images it shows (lighthouse.show: how many, and each one's bytes). None on how many run at once (module doc). */
export const LIMITS = {
  wall: 120,
  most: 600,
  beyond: 10,
  memory: 1024 * 1024 * 1024,
  file: 1024 * 1024 * 1024,
  output: 30_000,
  calls: 1000,
  inFlight: 8,
  images: 5,
  image: 5 * 1024 * 1024,
  /** an agent's programs that answered (lighthouse.answer_now) and run on, at once */
  answered: 4,
  /** what lighthouse_output keeps of a program's printout (characters: its last), and how long after its end (ms) */
  stream: 1_000_000,
  kept: 10 * 60 * 1000,
  /** an answered program's notes (lighthouse.notify): how many, and each one's characters; the least time between
   * two that wake its agent (ms: NOTIFY) */
  notes: 20,
  note: 2000,
  wakeEvery: 60 * 1000,
};
export type Limits = typeof LIMITS;

/** A tool a program may call, as the start lists it: its kind, and for an app's or the executor's, whose it is. */
export interface ProgramTool extends ListedTool {
  kind: "app" | "machine" | "agent" | "platform";
  app?: string;
  tool?: string;
  /** The executor's `run`, its arguments DESCRIBED and WAITED_ON the platform's own (OWN_ARGS), never the tool's:
   * taken off before the call is made (`machineArgs`). */
  described?: boolean;
}

const DESCRIBED_ARG = {
  type: "string",
  description:
    "What the command does, in a few words for the user, in the active voice ('Run the tests'): Chat shows it as " +
    "the command's line. Never sent to the executor.",
};

/** The argument a program gives a command it leaves running (WAITED_ON_ARG: the stand-in Bash's `waited_on`, the
 * user's two kinds, 2026-12-07): whether its agent waits on its result -- tests, a build -- or leaves it running once its
 * work is done -- a server, a watcher (Chat's "left running once its work was done"). The platform's, as DESCRIBED is:
 * recorded with its task (task_started) and the exec_call's input, never sent to the executor. Not required. */
export const WAITED_ON = "waited_on";
const WAITED_ON_ARG = {
  type: "boolean",
  description:
    "With background=True: True if you need its result (tests, a build, a script whose output you need), even if " +
    "you end your turn while it runs; False only if it is meant to keep running after your work is done (a server, " +
    "a preview, a watcher you start for the user). Chat lists it as one or the other while it runs; you are told in " +
    "your conversation when it ends. Never sent to the executor.",
};
/** The executor's `run`'s arguments the platform's own, as a program is given it (`described`), in their order. */
const OWN_ARGS: readonly [string, object][] = [
  [DESCRIBED, DESCRIBED_ARG],
  [WAITED_ON, WAITED_ON_ARG],
];

/** `schema` with OWN_ARGS among its properties, last (a program's positions of the rest unchanged). */
export function described(schema: unknown): ListedTool["inputSchema"] {
  const s = (schema && typeof schema === "object" ? schema : { type: "object" }) as Record<string, unknown>;
  const properties = (s.properties && typeof s.properties === "object" ? s.properties : {}) as Record<string, unknown>;
  const out = { type: "object", ...s, properties: { ...properties, ...Object.fromEntries(OWN_ARGS) } };
  return out as unknown as ListedTool["inputSchema"];
}

/** The arguments a machine call is made with: the program's, OWN_ARGS taken off where the platform gave the tool them
 * (`described`: never the executor's -- with them or without, the same arguments), and `call` its CALL_ID. */
function machineArgs(given: Record<string, unknown>, tool: ProgramTool, id: string): Record<string, unknown> {
  const out = { ...given };
  if (tool.described) for (const [name] of OWN_ARGS) delete out[name];
  out.call = id;
  return out;
}

/** The executor's id of the command a `run` answered still running (its answer `{id, running: true, ...}`: in the
 * background, or past its wait); null for one that ended, or an answer not the executor's. */
export function leftRunning(answer: string): string | null {
  try {
    const got = JSON.parse(answer) as { id?: unknown; running?: unknown };
    return got && got.running === true && typeof got.id === "string" && got.id ? got.id : null;
  } catch {
    return null;
  }
}

/** A command's background task as a program left it running (module doc: task_started), `call` its CALL_ID. */
export function commandTask(task: string, given: Record<string, unknown>, call: string): Record<string, unknown> {
  const said = [given[DESCRIBED], given.command].find((t) => typeof t === "string" && t.trim()) as string | undefined;
  const waited = given[WAITED_ON];
  return {
    task,
    kind: "command",
    how: "started",
    label: (said ?? "").split(/\s+/).filter(Boolean).join(" ").slice(0, LABEL_CHARS),
    call,
    ...(typeof waited === "boolean" ? { waited_on: waited } : {}),
  };
}

/** A program running now (`Programs.live`): whose, what `running` says of it, and how to stop it -- and, answering
 * early, what answered.ts keeps of it (`Answering`). */
interface Live extends Answering {
  chat: boolean;
  began: number;
  timeout: number;
  calls: number;
  last: string | null;
  inFlight: number;
  kill: () => void;
  /** lighthouse_kill came before its job had started (`kill` not yet the job's): stopped as soon as it has */
  killed: boolean;
  done: Promise<void>;
  /** its lighthouse_exec call answered now, with this (`run` waits on it as on its end) */
  answer: (result: ToolResult) => void;
}

/** How long lighthouse_kill waits for a program it stopped to end (ms): its commands stopped with it (`run`'s end). */
export const KILL_WAIT = 15_000;

/** A call a program makes, made as its agent's (tools.ts's `call`). */
export type Caller = (name: string, args: Record<string, unknown>, signal: AbortSignal) => Promise<ToolResult>;

const answer = (text: string, isError = false): ToolResult => ({ content: [{ type: "text", text }], isError });

/** The folder of what a program runs: exec/ beside the platform's source (lighthouse.py, the library; watch.py). */
export function execFolder(root: string = rootFrom(import.meta.dirname)): string {
  return path.join(root, "lighthouse", "platform", "exec");
}

export class Programs {
  private readonly jobs: Jobs | null;
  private readonly sandboxes: Sandboxes;
  private readonly folder: string;
  private readonly limits: Limits;
  private readonly tmp: string;
  /** the programs running now, by their runs' ids */
  private readonly live = new Map<string, Live>();
  /** (2026-12-09) the programs that answered early (answered.ts): their notes, their ends, and the registry of those
   * running on that a restart's sweep ends -- this platform's (`platform`), this run of it (`runId`) */
  readonly answering: Answered;

  /** `jobs`: the supervisor's (none: no program runs, every call refused saying so); `folder`: exec/'s; `registry`
   * and `platform`: the answered programs' file and this platform's name (none: answered programs are kept nowhere,
   * and `sweep` ends none -- a test's). */
  constructor(
    o: {
      jobs?: Jobs | null;
      sandboxes?: Sandboxes;
      folder?: string;
      limits?: Partial<Limits>;
      tmp?: string;
      registry?: string | null;
      platform?: string;
    } = {},
  ) {
    this.jobs = o.jobs ?? null;
    this.sandboxes = o.sandboxes ?? new Sandboxes({ jobs: this.jobs });
    this.folder = o.folder ?? execFolder();
    this.limits = { ...LIMITS, ...o.limits };
    this.tmp = o.tmp ?? os.tmpdir();
    this.answering = new Answered({ registry: o.registry ?? null, platform: o.platform ?? "", limits: this.limits });
  }

  get runId(): string {
    return this.answering.runId;
  }

  /** The programs of `agent` running now (lighthouse_running), the oldest first. */
  running(agent: string): RunningProgram[] {
    const now = Date.now();
    return [...this.live.entries()]
      .filter(([, l]) => l.agent === agent)
      .map(([id, l]) => ({
        id,
        description: l.description,
        seconds: seconds(now - l.began),
        timeout: l.timeout,
        calls: l.calls,
        last: l.last,
        waiting: l.inFlight > 0,
        ...(l.answered ? { answered: true } : {}),
      }));
  }

  /** How many of `agent`'s programs answered and run on now (LIMITS.answered at most). */
  private answeredOf(agent: string): number {
    return [...this.live.values()].filter((l) => l.agent === agent && l.answered).length;
  }

  /** (lighthouse_output) What program `id` of `agent` printed from `after` (answered.ts's `output`). */
  output(agent: string, id: string, after = 0, wait = 0): Promise<Record<string, unknown> | null> {
    return this.answering.output(agent, id, this.live.get(id), after, wait);
  }

  /** (the restart's sweep: answered.ts's `sweep`) */
  sweep(...args: Parameters<Answered["sweep"]>): Promise<number> {
    return this.answering.sweep(...args);
  }

  /** The program `id` of `agent` stopped, as Esc stops one (lighthouse_kill) -> whether it ended within `wait` ms (its
   * commands in flight stopped with it: `start`'s end); null: no program of `agent`'s runs with that id -- another
   * agent's the same as none. */
  async kill(agent: string, id: string, wait = KILL_WAIT): Promise<boolean | null> {
    const l = this.live.get(id);
    if (l === undefined || l.agent !== agent) return null;
    l.kill();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const late = new Promise<boolean>((r) => (timer = setTimeout(() => r(false), wait)));
    const ended = await Promise.race([l.done.then(() => true), late]);
    clearTimeout(timer);
    return ended;
  }

  /** Whether this platform can run the program bridge used by tool skills. */
  async available(): Promise<boolean> {
    return (
      this.jobs?.talk !== undefined &&
      ["lighthouse.py", "watch.py"].every((file) => fs.existsSync(path.join(this.folder, file))) &&
      !("why" in (await this.sandboxes.made()))
    );
  }

  /** The lighthouse_exec call of `agent` (`args`: {code, timeout} -- and its `description`, the user's, told.ts's:
   * Chat's line for the program, and lighthouse_running's), its program given `tools` and making each call
   * through `call` -> what it printed, and how it ended (module doc); what it did recorded through `recorder` (none:
   * not recorded -- a test's). */
  async run(
    agent: string,
    args: Record<string, unknown>,
    tools: readonly ProgramTool[],
    call: Caller,
    signal?: AbortSignal,
    recorder?: Recorder,
    after?: AfterAnswer,
  ): Promise<ToolResult> {
    const limits = this.limits;
    const code = typeof args.code === "string" ? args.code : "";
    if (!code.trim()) return answer(`${EXEC}: \`code\`, the Python program to run`, true);
    const timeout = args.timeout === undefined || args.timeout === null ? limits.wall : Number(args.timeout);
    if (!(timeout > 0 && timeout <= limits.most))
      return answer(`${EXEC}: \`timeout\` is seconds, more than 0 and ${limits.most} at most`, true);
    const made = await this.sandboxes.made();
    if ("why" in made) return answer(`${EXEC}: this machine can't run a program in a sandbox: ${made.why}`, true);
    if (this.jobs?.talk === undefined) return answer(`${EXEC}: ${NO_SUPERVISOR}`, true);
    for (const file of ["lighthouse.py", "watch.py"])
      if (!fs.existsSync(path.join(this.folder, file)))
        return answer(`${EXEC}: ${file} is missing from ${this.folder}`, true);
    const folder = fs.realpathSync(fs.mkdtempSync(path.join(this.tmp, "lighthouse-exec-")));
    const run = crypto.randomUUID();
    let ended = () => {};
    let early: (result: ToolResult) => void = () => {};
    const answered = new Promise<ToolResult>((r) => (early = r));
    const said = typeof args.description === "string" ? args.description.split(/\s+/).filter(Boolean).join(" ") : "";
    const live: Live = {
      agent,
      chat: recorder?.chat === true,
      description: said || null,
      began: Date.now(),
      timeout,
      calls: 0,
      last: null,
      inFlight: 0,
      kill: () => void (live.killed = true), // (its job not started yet: `start` stops it once it has)
      killed: false,
      done: new Promise<void>((r) => (ended = r)),
      answered: false,
      stream: new Stream(this.limits.stream),
      answer: (result) => early(result),
      end: null,
      held: [],
      lastWake: 0,
      heldTimer: null,
    };
    this.live.set(run, live);
    const finished = (async (): Promise<ToolResult> => {
      try {
        if (live.chat) {
          recorder?.record(EXEC_STARTED, { run, code, description: live.description });
          await recorder?.flush().catch(() => {});
        }
        return await this.start(run, live, made, folder, code, timeout, tools, call, signal, recorder, after);
      } catch (err) {
        const output = `${EXEC}: the program could not start: ${(err as Error)?.message ?? String(err)}`;
        if (live.chat) {
          recorder?.record(EXEC_ENDED, { run, ok: false, output, calls: 0, chat: true });
          await recorder?.flush().catch(() => {});
        }
        return answer(output, true);
      } finally {
        this.live.delete(run);
        live.stream.close();
        ended();
        fs.rmSync(folder, { recursive: true, force: true });
      }
    })();
    // its end, or its answer first where it answered (lighthouse.answer_now): then it runs on, and its end is told
    const first = await Promise.race([
      finished.then((result) => ({ result, early: false })),
      answered.then((result) => ({ result, early: true })),
    ]);
    if (first.early)
      void finished.then((result) => this.answering.over(run, live, result, recorder, after)).catch(() => {});
    return first.result;
  }

  private async start(
    run: string,
    live: Live,
    made: Made,
    folder: string,
    code: string,
    timeout: number,
    tools: readonly ProgramTool[],
    call: Caller,
    signal?: AbortSignal,
    recorder?: Recorder,
    after?: AfterAnswer,
  ): Promise<ToolResult> {
    const limits = this.limits;
    const began = live.began;
    const listed = new Map(tools.map((t) => [t.name, t]));
    // each call as it came back (module doc), recorded before the program is answered, so before its next call
    const recorded = (n: number, tool: string, input: unknown, ok: boolean, output: string, since: number) =>
      recorder?.record(EXEC_CALL, {
        run,
        n,
        ...(live.chat && !live.answered ? { chat: true } : {}),
        tool,
        kind: listed.get(tool)?.kind ?? null,
        short: listed.get(tool)?.tool ?? null,
        input,
        ok,
        output: kept(output),
        took: seconds(Date.now() - since),
      });
    const sandboxed = this.sandboxes.command(made, path.join(this.folder, "lighthouse.py"), folder);
    const held = {
      cpu: Math.ceil(timeout) + 1,
      memory: limits.memory,
      file: limits.file,
      wall: timeout + limits.beyond,
    };
    const watcher = [made.python.executable, ...FLAGS, path.join(this.folder, "watch.py"), JSON.stringify(held), "--"];
    const job = await (this.jobs as Required<Jobs>).talk([...watcher, ...sandboxed.argv], {
      wait: timeout,
      env: sandboxed.env,
      cwd: folder,
    });
    let printed = new Printed(limits.output); // (its call's answer: from its start; once answered, from then on)
    const say = { add: (text: string) => (printed.add(text), live.stream.add(text)) };
    const shown = new Shown(limits.images, limits.image, say);
    const codeSha = crypto.createHash("sha256").update(code, "utf8").digest("hex");
    const calls = new AbortController(); // the calls in flight, cancelled as the program ends
    let stopped: "cancelled" | "killed" | null = null;
    let callsMade = 0;
    let inFlight = 0;
    const commands = new Map<number, string>(); // its executor `run`s in flight, not in the background: their labels
    const send = (message: unknown) => {
      if (!job.io.destroyed && job.io.writable) job.io.write(JSON.stringify(message) + "\n");
    };
    const stop = (why: "cancelled" | "killed") => {
      if (stopped !== null) return;
      stopped = why;
      void job.stop();
    };
    const cancel = () => stop("cancelled");
    live.kill = () => stop("killed");
    if (live.killed) stop("killed"); // (lighthouse_kill while its job was starting)
    signal?.addEventListener("abort", cancel, { once: true });
    if (signal?.aborted) cancel();
    // (2026-12-09) lighthouse.answer_now: its call answered now with what it printed so far -- written, as its end is,
    // before the answer goes back (exec_ended: the history pairs the answer with this run) -- and it runs on, its
    // agent's background task (task_started), kept in the registry (the restart sweep's), Esc on its call no longer
    // its stop; LIMITS.answered of an agent's at once, one past them refused
    const answerNow = async (id: unknown) => {
      if (live.answered) return send({ id, result: answer(JSON.stringify({ id: run, answered: "already" })) });
      const refused = this.answering.refused(this.answeredOf(live.agent));
      if (refused !== null) return send({ id, error: refused });
      live.answered = true;
      signal?.removeEventListener("abort", cancel);
      const text = this.answering.text(run, printed.text());
      const parts = shown.parts.splice(0);
      shown.answered = true;
      printed = new Printed(limits.output);
      const took = seconds(Date.now() - began);
      await this.answering.began(run, live, {
        codeSha,
        calls: callsMade,
        took,
        began,
        recorder,
        after,
        chatOutput: live.chat ? kept(text) : undefined,
      });
      live.answer({ content: [{ type: "text", text }, ...parts], isError: false });
      send({ id, result: answer(JSON.stringify({ id: run, answered: true })) });
    };
    // (2026-12-09) lighthouse.notify: before it answered, its words in its answer (printed); after, a note to its agent
    // (answered.ts's `notify`: NOTIFY) -- LIMITS.notes at most
    let notes = 0;
    const notify = async (id: unknown, given: Record<string, unknown>) => {
      const raw = typeof given.text === "string" ? given.text : JSON.stringify(given.text ?? "");
      const words = raw.slice(0, limits.note);
      if (!live.answered) {
        say.add(words.endsWith("\n") ? words : words + "\n");
        return send({ id, result: answer(JSON.stringify({ told: "in its answer" })) });
      }
      const got = await this.answering.notify(run, live, words, notes, after);
      if ("error" in got) return send({ id, error: got.error });
      notes += 1;
      send({ id, result: answer(JSON.stringify(got)) });
    };
    job.io.on("error", () => {}); // (written to after its end: the program is gone)
    readline.createInterface({ input: job.io, crlfDelay: Infinity }).on("line", (line) => {
      if (stopped !== null) return; // (what it prints while it is torn down -- Linux's sandbox ends a moment after -- dropped)
      let said: { id?: unknown; tool?: unknown; args?: unknown; print?: unknown; show?: unknown };
      try {
        said = JSON.parse(line) as typeof said;
      } catch {
        return say.add(line + "\n"); // (not the library's: what the program printed before it took the line)
      }
      if (typeof said.print === "string") return say.add(said.print);
      if (said.show !== undefined) return shown.take(said.show);
      const id = said.id;
      const tool = typeof said.tool === "string" ? said.tool : "";
      const given =
        said.args && typeof said.args === "object" && !Array.isArray(said.args)
          ? (said.args as Record<string, unknown>)
          : {};
      if (tool === ANSWER_NOW) return void answerNow(id);
      if (tool === NOTIFY) return void notify(id, given);
      callsMade += 1;
      const n = callsMade;
      live.calls = callsMade;
      live.last = lastCall(tool, given);
      const since = Date.now();
      const refused = (error: string) => {
        recorded(n, tool, given, false, error, since);
        send({ id, error });
      };
      if (tool === EXEC) return refused(`${EXEC}: a program can't run another program`);
      if (callsMade > limits.calls) return refused(`${tool}: a program may make ${limits.calls} calls at most`);
      if (inFlight >= limits.inFlight)
        return refused(`${tool}: a program may have ${limits.inFlight} calls in flight at most`);
      inFlight += 1;
      live.inFlight = inFlight;
      const its = listed.get(tool);
      if (its?.kind === "machine" && its.tool === "run" && given.background !== true)
        commands.set(n, lastCall("command", given).replace(/^command: /, ""));
      call(tool, its?.kind === "machine" ? machineArgs(given, its, CALL_ID(run, n)) : given, calls.signal)
        .then((result) => {
          const text = resultText(result);
          recorded(n, tool, given, !result.isError, text, since);
          const task = its?.described && !result.isError ? leftRunning(text) : null;
          if (task !== null) recorder?.record(TASK_STARTED, commandTask(task, given, CALL_ID(run, n)));
          send({ id, result });
        })
        .catch((err: unknown) => refused(`${tool}: ${(err as Error)?.message ?? String(err)}`))
        .finally(() => {
          inFlight -= 1;
          live.inFlight = inFlight;
          commands.delete(n);
        });
    });
    send({ start: { code, tools, image: limits.image } }); // (`image`: past it, lighthouse.show shrinks one first)
    const end = await job.done;
    signal?.removeEventListener("abort", cancel);
    calls.abort();
    const lines = end.stderr.split("\n");
    const memory = lines.includes(MEMORY);
    const late = end.timedOut || lines.includes(TIME);
    const stderr = (stopped !== null ? "" : end.stderr)
      .split("\n")
      .filter((l) => l !== MEMORY && l !== TIME)
      .join("\n")
      .trim();
    if (stderr) say.add(stderr + "\n");
    const why: Stopped | null = late ? "time" : memory ? "memory" : stopped;
    let text = printed.text() || "(no output)";
    const line =
      why === "time"
        ? `stopped: it ran past its ${timeout} s`
        : why === "memory"
          ? `stopped: it used more than ${sized(limits.memory)} of memory`
          : why === "cancelled"
            ? "stopped: its call was cancelled"
            : why === "killed"
              ? `stopped: ${KILL}`
              : end.code === null
                ? "killed"
                : end.code !== 0
                  ? `exit code ${end.code}`
                  : "";
    if (line) text += `\n(${line})`;
    for (const said of await endCommands(run, commands, tools, call)) text += `\n(${said})`;
    const failed = why !== null || end.code !== 0;
    live.end = {
      line: line || "exit code 0",
      why,
      code: end.code,
      seconds: seconds(Date.now() - began),
      printed: printed.text(),
    };
    if (recorder !== undefined) {
      // the run, written before its answer goes back (module doc): its result is never read before it -- an answered
      // one's end with no code_sha256: its answer was paired with the exec_ended written as it answered
      recorder.record(EXEC_ENDED, {
        run,
        ...(live.answered ? { answered: "ended" } : { code_sha256: codeSha }),
        ok: !failed,
        exit: end.code,
        took: seconds(Date.now() - began),
        calls: callsMade,
        ...(live.chat && !live.answered ? { output: kept(text), chat: true } : {}),
        ...(why !== null ? { stopped: why } : {}),
      });
      await recorder.flush().catch(() => {}); // (a write that failed is the writer's to say: the answer goes back)
    }
    return { ...answer(text, failed), content: [{ type: "text", text }, ...shown.parts] };
  }
}

const seconds = (ms: number): number => Math.round(ms) / 1000;
