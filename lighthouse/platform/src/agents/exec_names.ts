// The names a lighthouse_exec program's platform uses (agents/exec.ts's module doc): its tools, its records, and an answered
// program's notes (answered.ts) -- apart from exec.ts, which re-exports each, so neither of exec.ts and answered.ts
// imports the other's values.
import type { EventType } from "../interfaces/apps.ts";

export const EXEC = "lighthouse_exec";
/** The agent's programs and commands still running (tools.ts answers it: `running` and its executor's). */
export const RUNNING = "lighthouse_running";
/** One of them stopped, by its id (tools.ts answers it: `kill`, else its executor's `stop`). */
export const KILL = "lighthouse_kill";
/** What one of them printed, from a point (tools.ts answers it: `output`, else its executor's `output`). */
export const OUTPUT = "lighthouse_output";
/** (2026-12-09) A program's ask to answer its lighthouse_exec call now and run on (lighthouse.py's `answer_now`): taken here,
 * never routed -- not a tool any agent is given. */
export const ANSWER_NOW = "lighthouse_answer_now";
/** (2026-12-09) A program's word to its agent while it runs on (lighthouse.py's `notify`, Codex's notify): taken here,
 * never routed. Before it answered, in its answer; after, a note (the lighthouse app's `program_said`) that wakes its
 * agent where its turn is over -- at most once every LIMITS.wakeEvery a program: those that come within it are held,
 * and told together as one note when it has passed (or, still held at the program's end, with its end's) -- so a
 * program that notifies twenty times starts a turn a minute at most. Its turn running, its next model call carries
 * it, as any note. */
export const NOTIFY = "lighthouse_notify";
/** A program's records (module doc), and their types as the log is told them: in the agent's channel alone. */
export const EXEC_STARTED = "exec_started";
export const EXEC_CALL = "exec_call";
export const EXEC_ENDED = "exec_ended";
export const EXEC_TYPES: readonly EventType[] = [EXEC_STARTED, EXEC_CALL, EXEC_ENDED].map((name) => ({
  name,
  properties: [{ name: "channel", required: true, identifies: true }],
}));
/** A command a program left running, its agent's background task (module doc): the harnesses' own record of one
 * (lighthouse/agents/model/event_types.py's TASK_STARTED), declared as they have it. */
export const TASK_STARTED = "task_started";
/** An answered program's end, its task's (the harnesses' own record of one: event_types.py's TASK_ENDED). */
export const TASK_ENDED = "task_ended";
export const RECORD_TYPES: readonly EventType[] = [
  ...EXEC_TYPES,
  { name: TASK_STARTED, properties: [{ name: "channel", required: false, identifies: false }] },
  { name: TASK_ENDED, properties: [{ name: "channel", required: false, identifies: false }] },
];
/** An answered program's end told its agent (module doc): a note of the lighthouse app's (apps/lighthouse/app.toml's
 * [[messages]] `program_ended`, [asked]), as the executor's of a command's end is -- from the stream PROGRAMS. */
export const PROGRAMS_STREAM = "Programs";
export const PROGRAM_ENDED = "program_ended";
export const PROGRAM_SAID = "program_said";
export const FROM_PROGRAMS = "(From lighthouse_exec: a program) ";
/** The most of a command a task's label keeps (characters): a harness's own label's (claude/transcript.py's). */
export const LABEL_CHARS = 160;
/** The most of a call's output an exec_call keeps (characters), the rest said cut. */
export const KEPT_OUTPUT = 20_000;
/** A program's call's id (module doc: `exec_call`): its run's, and its place in it. */
export const CALL_ID = (run: string, n: number): string => `${run}:${n}`;
/** The argument a program gives a command for the user (DESCRIBED_ARG: Bash's `description`, the user's choice
 * 2026-12-07) -- what Chat shows as its line (knowledge/history/programs.py's `view`, calls.py's `label`); the
 * platform's, added to the executor's `run` as a program is given it (`described`), recorded in the exec_call's input
 * and never sent to the executor. */
export const DESCRIBED = "description";
