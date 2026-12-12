// The comparison's Node side (tests/chat_backend.py drives it): Chat's backend's view made from pages a Python process
// reads from a database at each moment of a run, to be checked against chat_view.py's view of the same moment. One
// JSON message a line each way, over stdin and stdout:
//
//   in:   {id, op: "view", agent, at, now (AgentNow), from?, to?, mode}   the view, made by `mode`:
//           "follow"    the agent's view kept from the moment before, read on from its cursor (nothing kept: a first
//                       read), its latest turn and its earlier turns read whole
//           "first"     a first read of what Chat draws alone (agent.ts's `drawn`, nothing kept: step 36's (B)): its
//                       latest turn's far events outlined, its earlier turns by their messages ("drawn" the same)
//           "whole"     as "first", then its outlined events read whole and its earlier turns read
//           "fresh"     the whole session read forward from its start (agent.ts's `readAll`): what the others are held to
//           "restart"   as "follow", what was kept written out and read back first (as Chat's data folder keeps it)
//           "back"      as "restart", nothing read whole: the view a restart shows first
//           "asked"     a first read, the turns from `from` on read as Chat's backend reads one asked for (step 36)
//         {id, op: "forget", agent}                                       nothing kept of it any more
//         {id, op: "turns", agent}                                        its kept carry's state: {carried, conv, bare}
//         {id, op: "steps", tail, step}                                   what is kept moved on by these (heads.ts)
//         {id, op: "save" | "load", agent, path}                          what is kept written to a file, or read back
//         {id, op: "memory"}                                              the process's memory (process.memoryUsage)
//         {id, op: "changes", agent, path, since, cwd}                    its changes to a file since (keep.ts's)
//         {id, op: "files", agent, turn?, cwd, path?}                     a turn's files (keep.ts's `files`), its
//                                                                         view read on first: {turn, files, commands, home}
//                                                                         -- `path`: that file whole too (`file`)
//   out:  {ask, call: "events" | "body" | "turn_files" | "turn_file" | "turn_counts", args}   a page, a body, a turn's files or one file
//                                                of them (the agent layer's turn reads), which the other side answers
//                                                {answer, value | error}
//         {id, value} | {id, error}              a request's answer -- a view's with `_took` (ms): {ready (read in),
//                                                shown (its first view made), all (its earlier turns read too, and
//                                                its view made again), pages (of all, waiting on the pages and
//                                                bodies), asked (how many)}
import fs from "node:fs";
import { createInterface } from "node:readline";
import { AgentView } from "./agent.ts";
import { pass, steps, type Ev } from "./heads.ts";
import { isRecord } from "./kinds.ts";
import { lean } from "./lean.ts";
import { fromOutline } from "./outline.ts";
import { fileChanges, spanOf, type TurnSpan } from "./turn-files.ts";
import { WINDOW, windowed } from "./chat.ts";
import { contextOf, keptBy, pendingOf, sentOf } from "./pass-input.ts";
import { commandsFirst } from "./work.ts";
import { restored } from "./spans.ts";
import os from "node:os";
import type { AgentNow, Obj, Page, PageAsk, Source } from "./types.ts";

const views = new Map<string, AgentView>();
const waiting = new Map<number, { ok: (v: unknown) => void; fail: (e: Error) => void }>();
let asks = 0;
/** The time spent waiting on the other side's pages and bodies since the request began, and how many. */
const spent = { ms: 0, asked: 0 };

const send = (msg: unknown) => process.stdout.write(JSON.stringify(msg) + "\n");

function ask(call: string, args: unknown): Promise<unknown> {
  const k = ++asks;
  const t = performance.now();
  spent.asked++;
  return new Promise((ok, fail) => {
    waiting.set(k, {
      ok: (v) => {
        spent.ms += performance.now() - t;
        ok(v);
      },
      fail,
    });
    send({ ask: k, call, args });
  });
}

const ask_ = (call: string, args: unknown) => ask(call, args);
const source: Source = commandsFirst({
  events: async (a: PageAsk) => restored((await ask("events", { ...a, spans: true })) as Page), // (as keep.ts's)
  body: (row, path) => ask("body", { row, path }),
});

async function handle(m: Obj): Promise<unknown> {
  const agent = String(m.agent || "");
  if (m.op === "forget") {
    views.delete(agent);
    return null;
  }
  if (m.op === "steps") {
    steps(Number(m.tail), Number(m.step));
    return null;
  }
  if (m.op === "outline") {
    // the latest turn as a tail page has it (the agent layer's `tail`: drawn.py's), passed over as the view passes its
    // events, beside the same turn read whole -- the view kept by a "fresh" view before: {whole, tail}, the latest head of
    // each (step 36, "Chat reads what it shows": the parity of what is drawn)
    const v = views.get(agent);
    if (!v) return null;
    const page = m.page as Obj;
    const first = Number(page.first);
    if (v.carry && v.carry.row > first) return { skipped: "what is kept is past the turn's start" };
    const seen = { others: [...v.others], tests: new Set(v.tests) };
    const tail: Ev[] = [];
    for (const e of fromOutline(page)) if (!isRecord(e.type)) tail.push(await lean(e, source, seen));
    const ctx = contextOf(v.store),
      kept = keptBy(ctx.leftOut),
      pending = pendingOf(v.replies);
    const latest = (evs: Ev[]): Obj | null => {
      const pc = { ...ctx, held: [...ctx.held], sent: sentOf(v.store, v.carry ? v.carry.row : 0) };
      const got = pass(pc, [...evs.filter((e) => kept(e.row, e.type)), ...pending], v.carry, true).turns;
      return (got[got.length - 1] as unknown as Obj) ?? null;
    };
    return { whole: latest(v.conv), tail: latest([...v.conv.filter((e) => e.row! < first), ...tail]) };
  }
  if (m.op === "turns") {
    const v = views.get(agent);
    return v ? { carried: v.carry ? v.carry.heads.length : 0, conv: v.conv.length, bare: v.bare } : null;
  }
  if (m.op === "save") {
    const v = views.get(agent);
    const t = performance.now();
    const text = JSON.stringify(v ? v.toJSON() : null);
    fs.writeFileSync(String(m.path), text);
    return { bytes: text.length, ms: performance.now() - t };
  }
  if (m.op === "load") {
    const t = performance.now();
    const v = AgentView.fromJSON(JSON.parse(fs.readFileSync(String(m.path), "utf8")) as Obj);
    if (v) views.set(agent, v);
    return { loaded: !!v, ms: performance.now() - t };
  }
  if (m.op === "memory") return process.memoryUsage();
  if (m.op === "changes") {
    // what the agent did to a file since a time (keep.ts's `changes`), its earlier turns read first
    let v = views.get(agent);
    if (!v) views.set(agent, (v = new AgentView(agent)));
    await v.ready(source);
    if (v.outlined) v.takeWhole(await v.readWhole(source));
    if (v.bare || v.partial) await v.fill(source);
    const all = await v.filesPlanOf(source, null);
    const fileOf = async (span: TurnSpan, name: string) =>
      (await ask_("turn_file", { ...span, cwd: String(m.cwd ?? ""), path: name })) as { sources?: Obj[] };
    const got = await fileChanges(fileOf, all, String(m.path), Number(m.since));
    return { path: m.path, changes: got, home: os.homedir() };
  }
  if (m.op === "files") {
    // a turn's files (keep.ts's `files`), of the agent's view kept -- read on to the newest first
    let v = views.get(agent);
    if (!v) views.set(agent, (v = new AgentView(agent)));
    await v.ready(source);
    if (v.outlined) v.takeWhole(await v.readWhole(source));
    if (v.bare || v.partial) await v.fill(source);
    const turn = m.turn === null || m.turn === undefined ? null : Number(m.turn);
    const got = await v.filesPlanOf(source, turn);
    const turns = m.turns ? windowed({ turns: got.turns }) : {};
    if (!got.plan) return { ...turns, turn: null, files: [], commands: [], home: os.homedir() };
    const span = spanOf(got.plan);
    const cwd = String(m.cwd ?? "");
    const made = (span ? await ask_("turn_files", { ...span, cwd }) : { files: [], commands: [] }) as Obj;
    if (m.path !== undefined && span) {
      // one file whole (keep.ts's `fileLines`)
      const one = (await ask_("turn_file", { ...span, cwd, path: String(m.path) })) as Obj;
      return {
        ...turns,
        turn: got.plan.pick,
        files: made.files,
        commands: made.commands,
        file: one,
        home: os.homedir(),
      };
    }
    return { ...turns, turn: got.plan.pick, files: made.files, commands: made.commands, home: os.homedir() };
  }
  const mode = String(m.mode || "follow");
  let v = ["first", "fresh", "asked", "drawn", "whole"].includes(mode) ? undefined : views.get(agent);
  if (v && (mode === "restart" || mode === "back"))
    v = AgentView.fromJSON(JSON.parse(JSON.stringify(v.toJSON())) as Obj) || undefined;
  if (!v) v = new AgentView(agent);
  views.set(agent, v);
  const ask = { now: (m.now as AgentNow) || null, at: Number(m.at), from: m.from as number, to: m.to as number };
  spent.ms = spent.asked = 0;
  const t = performance.now();
  const drawnOnly = mode === "first" || mode === "drawn";
  if (mode === "fresh") await v.readAll(source);
  else if (drawnOnly || mode === "whole" || mode === "asked")
    await v.drawn(source, typeof m.tail === "number" ? m.tail : undefined);
  else await v.ready(source);
  const ready = performance.now() - t;
  // what each turn held by its message alone did, counted by the agent layer (keep.ts's #count)
  const want = v.countsWanted(WINDOW);
  if (want) {
    const leftOut = [...contextOf(v.store).leftOut].sort((a, b) => a - b);
    const got = (await ask_("turn_counts", { ...want, left_out: leftOut })) as Obj;
    v.takeCounts((got.counts as { row: number; calls: number; replied: boolean }[]) || []);
  }
  if (mode === "asked" && ask.from !== undefined && ask.from !== null && v.bare) {
    // the turns from `from` on read as Chat's backend reads them asked for (keep.ts's #extended): forward to the first
    // read whole, those before still by their messages
    const head = v.carry!.heads[Math.max(0, Math.trunc(ask.from))];
    if (head && head.row_id !== null) v.takeExtended(await v.extend(source, head.row_id));
  }
  if (mode === "indexed" && ask.from != null) {
    const indexed = await v.readIndexed(source, ask.from);
    const view = await v.viewOf(source, ask);
    return { ...view, _took: { ready, indexed, expansion: performance.now() - t - ready, asked: spent.asked } };
  }
  let view = await v.viewOf(source, ask);
  const shown = performance.now() - t;
  if (!drawnOnly && mode !== "back" && v.outlined) {
    v.takeWhole(await v.readWhole(source)); // the latest turn's outlined events read whole (keep.ts, once drawn)
    view = await v.viewOf(source, ask);
  }
  if (!drawnOnly && mode !== "back" && (v.bare || v.partial)) {
    await v.fill(source); // the earlier turns read (keep.ts: after the first view), the view of them all
    view = await v.viewOf(source, ask);
  }
  return { ...view, _took: { ready, shown, all: performance.now() - t, pages: spent.ms, asked: spent.asked } };
}

const lines = createInterface({ input: process.stdin });
lines.on("line", (line) => {
  if (!line.trim()) return;
  const m = JSON.parse(line) as Obj;
  if ("answer" in m) {
    const w = waiting.get(m.answer as number);
    waiting.delete(m.answer as number);
    if (w) {
      if ("error" in m) w.fail(new Error(String(m.error)));
      else w.ok(m.value);
    }
    return;
  }
  handle(m).then(
    (value) => send({ id: m.id, value }),
    (e: Error) => send({ id: m.id, error: `${e.message}\n${e.stack || ""}` }),
  );
});
lines.on("close", () => process.exit(0));
