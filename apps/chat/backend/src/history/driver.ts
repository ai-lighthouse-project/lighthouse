// The History view's layout made in Node for a Python process (tests/chat_history.py drives it): Chat's backend's
// outline, search, export and model run (history.ts), the system tier's calls they make answered by the other side --
// as the platform answers them -- so that what they make is checked against the agent layer's own reads of a database.
// One JSON message a line each way, over stdin and stdout:
//
//   in:   {id, op: "outline", group, channel?, after}       history.ts's outline
//         {id, op: "search", group, channel?, q}            its search
//         {id, op: "export", group, rows, format, now?}     its export (`now`: the time its file is named by, ms)
//         {id, op: "complete", group, rows, instruction, request, purpose}   its model run: the job, as the other
//                                                           side answers history.complete (which it is given the
//                                                           prompt in)
//   out:  {ask, call, args}          a system call ("agents.group_events", ..., "history.complete"), its arguments by
//                                    name: answered {answer, value} or {answer, error: {kind, message}}
//         {id, value} | {id, error: {kind, message}}   a request's answer
import { createInterface } from "node:readline";
import { errorOf } from "@lighthouse/app";
import type { JSONObject } from "@lighthouse/app/system";
import { complete, exported, outline, search, type Agents, type Jobs } from "./history.ts";

type Obj = Record<string, unknown>;
const waiting = new Map<number, { ok: (v: unknown) => void; fail: (e: Error) => void }>();
let asks = 0;
const send = (msg: unknown) => process.stdout.write(JSON.stringify(msg) + "\n");

function ask(call: string, args: Obj): Promise<JSONObject> {
  const k = ++asks;
  return new Promise((ok, fail) => {
    waiting.set(k, { ok: ok as (v: unknown) => void, fail });
    send({ ask: k, call, args });
  });
}

/** The system tier's calls, each asked of the other side by its definition name, its arguments by name. */
const agents: Agents = {
  groupEvents: (o = {}) => ask("agents.group_events", o),
  tasks: (o = {}) => ask("agents.tasks", o),
  find: (q, o = {}) => ask("agents.find", { q, ...o }),
  pickedEvents: (rows, o = {}) => ask("agents.picked_events", { rows, ...o }),
  storedEvents: (rows, o = {}) => ask("agents.stored_events", { rows, ...o }),
};
const jobs: Jobs = {
  complete: (prompt, instruction, o = {}) => ask("history.complete", { prompt, instruction, ...o }),
};

async function handle(m: Obj): Promise<unknown> {
  const group = String(m.group);
  const channel = m.channel === undefined || m.channel === null ? null : String(m.channel);
  if (m.op === "outline") return outline(agents, group, channel, Number(m.after || 0));
  if (m.op === "search") return search(agents, group, channel, String(m.q ?? ""));
  if (m.op === "export")
    return exported(
      agents,
      group,
      m.rows as unknown[],
      String(m.format || "md"),
      new Date(Number(m.now ?? Date.now())),
    );
  if (m.op === "complete")
    return complete(
      agents,
      jobs,
      group,
      m.rows as unknown[],
      String(m.instruction ?? ""),
      String(m.request || ""),
      String(m.purpose || "complete"),
    );
  throw new Error(`no op ${String(m.op)}`);
}

const lines = createInterface({ input: process.stdin });
lines.on("line", (line) => {
  const m = JSON.parse(line) as Obj;
  if (typeof m.answer === "number") {
    const w = waiting.get(m.answer);
    waiting.delete(m.answer);
    const e = m.error as { kind?: string; message?: string } | undefined;
    if (e) w?.fail(errorOf(e.kind, e.message));
    else w?.ok(m.value);
    return;
  }
  handle(m).then(
    (value) => send({ id: m.id, value }),
    (e: Error & { kind?: string }) => send({ id: m.id, error: { kind: e.kind || "error", message: e.message } }),
  );
});
