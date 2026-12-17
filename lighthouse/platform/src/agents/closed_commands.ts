// AN AGENT CLOSED FOR REAL -- every close alike: the list's x, its folder closed, a lead's subagents, `lighthouse actors
// close`, a coordinator agent's actors_close, one closed once its turn is over as it asked -- and the commands it
// started that still run in its executor stopped. Each is AgentAPI's `stop`, whose end the agent layer tells the
// platform (the application's call back `agent_closed`, 10.23: relationships/callbacks.ts), and that alone calls this
// (main.ts's `agentClosed`). Never on an Esc, a turn's end, an idle agent, an agent put away (`put_away`, not `stop`)
// or a restart. None to stop -- its commands ended, or no executor open -- nothing done, nothing said. Claude Code ends its own background commands with its process;
// a stand-in's, which an executor runs, would otherwise run on with nothing showing them (an agent's state lists no
// task once it is closed).
//
// HOW: the executor that runs its tools now, by the executor rule (relationships/' executorFor: its own window, else
// its task's, else its Local one at its folder), asked `stop_agent` for the agent's ids -- which stops that agent's
// commands alone, never another agent's in an executor they share, records each end (`executor.ran`) and tells the
// agent nothing (no note that would wake it). The window is kept: an agent opened again runs on the machine and in the
// folder it ran in. A refusal, or an executor not reached, said; never thrown -- the agent is closed all the same.
import type { AgentsParts, Row } from "../interfaces/agents.ts";
import { channelsOf } from "../interfaces/agents.ts";
import type { ToolResult } from "../interfaces/apps.ts";
import { notFound } from "./errors.ts";

type Parts = Pick<AgentsParts, "agents" | "executorFor" | "callTool" | "say">;

/** The commands the agent `channel` started that still run in its executor, stopped (module doc) -> their ids; none
 * where it has no session of the platform's, or no executor open. */
export async function stopCommandsOf(parts: Parts, channel: string): Promise<string[]> {
  if (!parts.executorFor || !parts.callTool) return [];
  try {
    let session: Row;
    try {
      session = (await parts.agents.call("session", { agent: channel })) as Row;
    } catch (err) {
      if (notFound(err)) return [];
      throw err;
    }
    const window = await parts.executorFor(session);
    if (window === null) return [];
    const got = await parts.callTool(window, "stop_agent", { agents: channelsOf(session) });
    const text = textOf(got);
    if (got.isError) throw new Error(text || "stop_agent failed");
    const stopped = ((JSON.parse(text) as Row).stopped ?? []) as Row[];
    return stopped.map((s) => String(s.id));
  } catch (err) {
    parts.say(`${channel}: its commands not stopped as it closed: ${(err as Error)?.message ?? String(err)}`);
    return [];
  }
}

/** A tool result's text: its first text part (as agent_files.ts reads one). */
function textOf(got: ToolResult): string {
  for (const part of got.content)
    if (part && typeof part === "object" && (part as Row).type === "text") return String((part as Row).text ?? "");
  return "";
}
