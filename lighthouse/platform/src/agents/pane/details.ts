// What an agent's pane reads and does -- Chat, and its other views: Terminal, History, Messages, Transcript, Details --
// where the page's route did more than make one AgentAPI call: each one function here, which the Chat app's call
// (pane.ts, behind the capability `chat`) uses (the Python server's application_layer/server/agent_pane.py, rule by
// rule). Where a call is one AgentAPI call, pane.ts makes that same call.
//
//     detailOf(agents, group, channel)   what ag recorded of its calls (AgentAPI's `detail`), or {error}: agents.view's
//                                        `detail`
//     signature(value)                   what a stream compares to send only a change: the value, less its `now`
//     terminalOutput(printed, terminal, wait)   what a terminal prints, from all that is kept, until its process ends:
//                                        agents.terminal's items
//
// Each takes AgentAPI (`agents`) as the caller has it; none keeps anything. (The History view's layout of a group's
// history, its export and what its model is given are Chat's backend's: apps/chat/backend/src/history/.)
import type { AgentCalls } from "../../interfaces/services.ts";
import { errorName, messageOf } from "../errors.ts";

type Row = Record<string, unknown>;

/** the longest one look at a terminal's output waits for something (seconds) */
export const WAIT = 1.0;

/** What ag recorded of the agent's calls and reads (AgentAPI's `detail`: the Details view's), or {error}. */
export async function detailOf(agents: AgentCalls, group: string, channel: string): Promise<Row> {
  try {
    return (await agents.call("detail", { agent: channel, group })) as Row;
  } catch (err) {
    // the pane shows it; its stream stays up
    return { error: `${errorName(err)}: ${messageOf(err)}` };
  }
}

/** What a stream compares to send only a change: the value, less the time it was read at -- its JSON with its keys
 * sorted at every depth (json.dumps(..., sort_keys=True)). */
export function signature(value: unknown): string {
  if (value && typeof value === "object" && !Array.isArray(value))
    value = Object.fromEntries(Object.entries(value as Row).filter(([k]) => k !== "now"));
  return sorted(value);
}

function sorted(v: unknown): string {
  if (v === null || v === undefined) return "null";
  if (Array.isArray(v)) return `[${v.map(sorted).join(",")}]`;
  if (v instanceof Uint8Array) return JSON.stringify(Buffer.from(v).toString("base64"));
  if (typeof v === "object") {
    const o = v as Row;
    return `{${Object.keys(o)
      .filter((k) => o[k] !== undefined)
      .sort()
      .map((k) => `${JSON.stringify(k)}:${sorted(o[k])}`)
      .join(",")}}`;
  }
  return JSON.stringify(v);
}

/** One look at a terminal's output (AgentAPI's `output_after`): [its bytes, where they end, whether they start over
 * from all that is kept, its exit code or null], or null when it has no terminal. */
export type Printed = (
  terminal: string,
  since: number,
  wait: number,
) => Promise<[Buffer, number, boolean, number | null] | null>;

/** A look through AgentAPI: its bytes, base64 on the wire, made bytes again. */
export function printedBy(agents: AgentCalls): Printed {
  return async (terminal, since, wait) => {
    const got = (await agents.call("output_after", { terminal, since, wait })) as
      [string, number, boolean, number | null] | null;
    if (got === null || got === undefined) return null;
    const [out, end, reset, code] = got;
    return [Buffer.from(out ?? "", "base64"), end, !!reset, code ?? null];
  };
}

export type Printing =
  ["out", { data: Buffer; at: number; reset: boolean }] | ["exit" | "none", { code: number | null }];

/** What `terminal` prints (`printed`, looked at `wait` seconds at most each time), from all that is kept -- a full
 * screen then drawn all again (AgentAPI's `output_after`) -- as it comes: ["out", {data: its bytes, at: where they
 * end, reset: they start over}]; then ["exit", {code}] once its process ends, or ["none", {code: null}] when it had no
 * terminal to begin with, and nothing more. null after each look that brought nothing: a keep-alive's moment. */
export async function* terminalOutput(
  printed: Printed,
  terminal: string,
  wait: number = WAIT,
): AsyncGenerator<Printing | null> {
  let at = -1; // nothing yet: all that is kept
  for (;;) {
    const got = await printed(terminal, at, wait);
    if (got === null) {
      yield [at < 0 ? "none" : "exit", { code: null }];
      return;
    }
    const [out, end, reset, code] = got;
    if (out.length || reset) {
      yield ["out", { data: out, at: end, reset }];
      at = end;
    } else if (code === null) yield null;
    if (code !== null) {
      yield ["exit", { code }];
      return;
    }
  }
}
