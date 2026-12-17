// (2026-12-10) The status timers' side in the agents' tools (timers.ts keeps and tells them; tools.ts answers the
// call): what an agent runs now as its timer's note tells it -- its programs (exec.ts), the commands its executor runs
// for it (asked as it, its executor's own rule) and what each printed, its calls of apps' tools being answered
// (flights.ts) -- and where its notes go (running.ts's `tellAnswered`: never to an agent closed). Apart from tools.ts,
// which is long enough.
import { actorOf, type AgentToolsParts, type Row } from "../interfaces/agents.ts";
import type { ToolResult } from "../interfaces/apps.ts";
import { textOf } from "../shared/text.ts";
import type { Programs, ProgramTool } from "./exec.ts";
import type { Flights } from "./flights.ts";
import { resultText, tellAnswered } from "./running.ts";
import { TIMER, Timers, timersFile, type Running, type Timer } from "./timers.ts";

export { TIMER, type Timers };

/** What of tools.ts's AgentTools a timer uses. */
export interface TimerHost {
  readonly programs: Programs;
  readonly flights: Flights;
  commandsOf(
    rows: readonly Row[],
    actor: string,
    row: Row,
  ): Promise<{ commands: Record<string, unknown>[]; unread: string }>;
  machineTools(row: Row): Promise<ProgramTool[]>;
  call(rows: readonly Row[], actor: string, name: string, args: Record<string, unknown>): Promise<ToolResult>;
}

/** What the agent of `row` runs now, as a timer's note tells it. */
async function runningNow(host: TimerHost, rows: readonly Row[], actor: string, row: Row): Promise<Running> {
  const programs = host.programs.running(actorOf(row)) as unknown as Record<string, unknown>[];
  const { commands, unread } = await host.commandsOf(rows, actor, row);
  return { programs, commands, calls: host.flights.of(String(row.session_id)), ...(unread ? { unread } : {}) };
}

/** lighthouse_timer, called by the actor `actor` (of `row`). */
export function timerCall(
  host: TimerHost & { timers: Timers },
  rows: readonly Row[],
  actor: string,
  row: Row,
  args: Record<string, unknown>,
): Promise<ToolResult> {
  const who = { agent: actorOf(row), group: textOf(row.gatherer), channel: String(row.session_id) };
  return host.timers.tool(who, args, () => runningNow(host, rows, actor, row));
}

/** The timers of a platform's agent tools: kept beside its answered programs (`programsAt`), each told through the
 * agent's row as the agent layer has it when it is due (none: it is no agent here any more, and its timers end). */
export function timersOf(host: TimerHost, p: AgentToolsParts): Timers {
  const rowOf = async (t: Timer): Promise<[Row[], Row] | null> => {
    const rows = p.sessions ? await p.sessions() : [];
    const found = rows.find((r) => actorOf(r) === t.agent);
    return found === undefined ? null : [rows, p.marked(found)];
  };
  return new Timers({
    file: timersFile(p.programsAt),
    changed: (timer) => p.timerChanged?.(timer.channel),
    running: async (t) => {
      const got = await rowOf(t);
      return got === null ? null : await runningNow(host, got[0], actorOf(got[1]), got[1]);
    },
    output: async (t, id, after) => {
      const own = await host.programs.output(t.agent, id, after, 0);
      if (own !== null) return { output: String(own.output ?? ""), next: Number(own.next ?? after) };
      const got = await rowOf(t);
      const reader = got === null ? undefined : (await host.machineTools(got[1])).find((x) => x.tool === "output");
      if (got === null || reader === undefined) return null;
      const res = await host.call(got[0], actorOf(got[1]), reader.name, { id, after, wait: 0 });
      try {
        const j = JSON.parse(resultText(res)) as { output?: unknown; next?: unknown };
        return res.isError ? null : { output: String(j.output ?? ""), next: Number(j.next ?? after) };
      } catch {
        return null;
      }
    },
    tell: (t, words, said) => tellAnswered(p, t.group, t.channel, words, said, true),
  });
}
