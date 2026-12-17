// What runs, the agent's own (DESIGN.md, "Step 33": "What runs, the agent's own", 2026-12-08), beside exec.ts: what
// lighthouse_running says of a program (`RunningProgram`: exec.ts's `running`), and a program's commands in flight as it
// ended, however it ended, stopped with it (`endCommands`): each its executor's `run` (not left in the background),
// found among its executor's `running` by its call's id (exec.ts's CALL_ID, `<run>:<n>`) and stopped with its `stop`,
// both called as the program's agent -- else why not said in its answer.
import type { ToolResult } from "../interfaces/apps.ts";
import type { Caller, ProgramTool, Programs } from "./exec.ts";
import { DESCRIBED, OUTPUT, RUNNING } from "./exec_names.ts";
import type { AfterAnswer } from "./answered.ts";

/** A program running now, as lighthouse_running lists it (`Programs.running`): its run's id (lighthouse_kill's), its
 * description (lighthouse_exec's, the user's), how long it has run and may (seconds), the calls it made, its latest
 * (`last`: the tool, and what it was for), and whether a call of it is in flight now (`waiting`). */
export interface RunningProgram {
  id: string;
  description: string | null;
  seconds: number;
  timeout: number;
  calls: number;
  last: string | null;
  waiting: boolean;
  /** (2026-12-09) it answered (lighthouse.answer_now) and runs on, its agent's background task */
  answered?: boolean;
}

/** How long a program's end waits for a command of its, in flight, to show among its executor's `running` (each of
 * FIND_TRIES reads FIND_WAIT ms apart): its `run` may not have reached the executor yet. */
const FIND_TRIES = 5;
const FIND_WAIT = 300;
const answer = (text: string, isError = false): ToolResult => ({ content: [{ type: "text", text }], isError });
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** A call's result as an exec_call keeps it: its text, an image as "[image <type>]". */
export function resultText(result: ToolResult): string {
  return (result.content ?? [])
    .map((x) => {
      const p = (x && typeof x === "object" ? x : {}) as { type?: unknown; text?: unknown; mimeType?: unknown };
      return p.type === "text" ? String(p.text ?? "") : `[${String(p.type ?? "part")} ${String(p.mimeType ?? "")}]`;
    })
    .join("\n");
}

/** The commands of run `run` still in flight as it ended (`inFlight`: their calls' places -> what each runs),
 * stopped with it (module doc): each found among its executor's `running` by its call's id -- read again, FIND_TRIES
 * times, while some is not there yet and its call not over -- and stopped with its `stop`, both called as the agent
 * (`call`) -> what its answer says of each: stopped, or why not. One whose call ended meanwhile: nothing to say. */
export async function endCommands(
  run: string,
  inFlight: ReadonlyMap<number, string>,
  tools: readonly ProgramTool[],
  call: Caller,
): Promise<string[]> {
  if (inFlight.size === 0) return [];
  const said: string[] = [];
  const machine = (name: string) => tools.find((t) => t.kind === "machine" && t.tool === name);
  const [listing, stopping] = [machine("running"), machine("stop")];
  if (listing === undefined || stopping === undefined) {
    for (const what of inFlight.values()) said.push(`its command not stopped: ${what} -- its executor lists none`);
    return said;
  }
  const never = new AbortController().signal;
  const found = new Map<number, string>(); // its place -> the executor's id of its command
  let unread = "";
  for (let i = 0; i < FIND_TRIES && [...inFlight.keys()].some((n) => !found.has(n)); i++) {
    if (i) await sleep(FIND_WAIT);
    const got = await call(listing.name, {}, never).catch((err: unknown) => answer(String(err), true));
    if (got.isError) {
      unread = resultText(got);
      continue;
    }
    let listed: { id?: unknown; call?: unknown }[] = [];
    try {
      listed = ((JSON.parse(resultText(got)) as { commands?: unknown }).commands ?? []) as typeof listed;
    } catch {
      unread = "its executor's list was not JSON";
      continue;
    }
    unread = "";
    for (const c of Array.isArray(listed) ? listed : []) {
      const at =
        typeof c.call === "string" && c.call.startsWith(run + ":") ? Number(c.call.slice(run.length + 1)) : NaN;
      if (inFlight.has(at) && typeof c.id === "string") found.set(at, c.id);
    }
  }
  for (const [n, what] of inFlight) {
    const id = found.get(n);
    if (id === undefined) {
      if (inFlight.has(n)) said.push(`its command not stopped: ${what} -- ${unread || "not found running"}`);
      continue;
    }
    const got = await call(stopping.name, { id }, never).catch((err: unknown) => answer(String(err), true));
    said.push(
      got.isError ? `its command not stopped: ${what} -- ${resultText(got)}` : `its command stopped with it: ${what}`,
    );
  }
  return said;
}

/** (2026-12-09) The executor's tools a program is not given (tools.ts's `machineTools`): stop_agent, the platform's;
 * replace, which edit with one pair does (one way to change a file's text); port, not built yet. Each still the
 * executor's. */
export const HIDDEN_MACHINE_TOOLS: readonly string[] = ["stop_agent", "replace", "port"];
/** The restart's sweep (`sweepAnswered`): how many tries, and how far apart (ms). */
const SWEEP_TRIES = 60;
const SWEEP_WAIT = 2000;

/** What `tellAnswered` and `sweepAnswered` use of tools.ts's parts (AgentToolsParts). */
interface Telling {
  ask(op: string, args: Record<string, unknown>): Promise<unknown>;
  note?(group: string, channel: string, text: string, said: Record<string, unknown>, wake?: boolean): Promise<void>;
  record?(group: string, channel: string, kind: string, payload: Record<string, unknown>): void;
  flushRecords?(): Promise<void>;
}

/** An answered program's end, or its notes, told its agent (exec.ts's module doc): the lighthouse app's note in its
 * channel (`note`; `wake` false: one its next model call carries) -- never to an agent closed (AgentAPI's agent_now
 * "closed"), whose end is recorded and told no one -> whether it was told. Throws where the agent service cannot say
 * (the sweep tries again). */
export async function tellAnswered(
  p: Telling,
  group: string,
  channel: string,
  text: string,
  said: Record<string, unknown>,
  wake = true,
): Promise<boolean> {
  const now = (await p.ask("agent_now", { agent: channel, group })) as Record<string, unknown> | null;
  if (String(now?.code ?? "") === "closed") return false;
  await p.note?.(group, channel, text, said, wake);
  return true;
}

/** The answered programs a previous run of this platform left running on, ended and told (answered.ts's `sweep`) --
 * tried again, SWEEP_WAIT ms apart, while the agent service is not up yet (a `tell` that throws). */
export async function sweepAnswered(
  programs: Programs,
  p: Telling,
  tell: (group: string, channel: string, text: string, said: Record<string, unknown>) => Promise<boolean>,
  tries = SWEEP_TRIES,
): Promise<void> {
  const { record, flushRecords } = p;
  if (record === undefined) return;
  for (let i = 0; i < tries; i++) {
    try {
      await programs.sweep(record, tell);
      await flushRecords?.();
      return;
    } catch {
      await sleep(SWEEP_WAIT);
    }
  }
}

/** lighthouse_output for an agent (`agent`, its actor's id): what its program `args.id` printed from `args.after`
 * (answered.ts's `output`), waiting up to `args.wait` s -- else its command's output, its executor's `output`
 * (`reading`'s tool, called as it: `call`) -> the answer's JSON; none of its: refused, saying what lighthouse_running
 * lists. */
export async function outputOf(
  programs: Programs,
  agent: string,
  args: Record<string, unknown>,
  reading: () => Promise<ProgramTool | undefined>,
  call: (name: string, args: Record<string, unknown>) => Promise<ToolResult>,
): Promise<ToolResult> {
  const id = typeof args.id === "string" ? args.id.trim() : "";
  if (!id) return answer(`${OUTPUT}: \`id\`, a program's or a command's, as ${RUNNING} lists it`, true);
  const after = typeof args.after === "number" ? args.after : 0;
  const wait = typeof args.wait === "number" ? args.wait : 0;
  const got = await programs.output(agent, id, after, wait);
  if (got !== null) return answer(JSON.stringify(got));
  const reader = await reading();
  if (reader === undefined)
    return answer(`${OUTPUT}: ${id}: no program of yours, and no executor reads commands`, true);
  return await call(reader.name, { id, after, wait });
}

/** The most of a call's label `running` shows (characters). */
const LAST_CHARS = 120;
/** A call as `running` shows it: its tool, and what it was for -- its description, else its command or path. */
export function lastCall(tool: string, given: Record<string, unknown>): string {
  const said = [given[DESCRIBED], given.command, given.path, given.page].find((t) => typeof t === "string" && t.trim());
  const line = typeof said === "string" ? said.split(/\s+/).filter(Boolean).join(" ") : "";
  return (line ? `${tool}: ${line}` : tool).slice(0, LAST_CHARS);
}

/** Where an answered program's agent is, and its notes told it (exec.ts's `run`'s `after`): `tellAnswered`. */
export const afterAnswer = (p: Telling, group: string, channel: string): AfterAnswer => ({
  group,
  channel,
  told: (text, said, wake) => tellAnswered(p, group, channel, text, said, wake),
});
