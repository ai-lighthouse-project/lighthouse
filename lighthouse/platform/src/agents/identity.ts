// (exec identity, after step 37.3b) WHO A PROGRAM'S COMMAND RUNS AS: a command a lighthouse_exec program runs through its
// executor (`run`) is given its agent's identity in its environment, as its harness's own commands are (Claude Code's
// shell, translated into the executor's run: model_calls/machines.py's `carrying`) -- so that `lighthouse actors` and
// `lighthouse apps` in it act as that agent:
//
//     LIGHTHOUSE_AGENT        the agent whose program it is
//     LIGHTHOUSE_RUN_TOKEN    the run token the agent's own lighthouse_exec call carried (checked at its route: the caller's
//                          own, never another agent's); none (unset) where that call carried none
//     LIGHTHOUSE_PLATFORM     where this platform serves
//
// Given in that one command's environment alone: the executor's `run` takes `env` over its own, and keeps it in no
// record (executor.ran: id, command, cwd, code, seconds), no output, no listing (`running`, `output`); the program's
// record of its call (exec.ts's) is of the arguments the program gave, never these. A command on another machine's
// executor is given none of it (a token stays on this machine). What a token in a background command's environment is
// worth once its agent's run has ended: nothing -- the run's end retires it (run_tokens.py's `end`), so a call made
// with it is refused (STALE), as one made with any ended run's.
import type { Instance } from "../interfaces/apps.ts";
import type { Row } from "../interfaces/agents.ts";
import { LOCAL } from "../interfaces/machines.ts";

type Resolved = [string, string, Instance, Record<string, unknown>];

/** The executor call `resolved` -- its `run` on this machine given the identity of the agent of `row` (module doc);
 * any other call, or one on another machine, as it is. */
export function identified(resolved: Resolved, row: Row, origin: string, token: string | null): Resolved {
  const [app, tool, inst, args] = resolved;
  if (tool !== "run" || (inst.machine && inst.machine !== LOCAL)) return resolved;
  const given = args.env;
  const env: Record<string, unknown> =
    given && typeof given === "object" && !Array.isArray(given) ? { ...(given as Record<string, unknown>) } : {};
  env.LIGHTHOUSE_AGENT = String(row.session_id);
  env.LIGHTHOUSE_RUN_TOKEN = token; // (its own, or none: unset -- never one the program gave)
  if (origin) env.LIGHTHOUSE_PLATFORM = origin;
  return [app, tool, inst, { ...args, env }];
}
