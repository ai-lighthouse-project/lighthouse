// A session's turns, from its events (galaxia/agents/view/files.py's turn-building, ported for Chat's view: `_turn_starts`
// and `_pass` for no turn's files). A turn is what follows one of the user's messages, up to the next -- each message of
// the user's its own turn, one written while a turn ran too; a message not the user's (another agent's, an app's notice,
// a watch's news) is a row of the latest turn (kind "received", `sender` who it is from: givenAsRow), where it came,
// whether it came as the turn ran or started the agent working again -- the session's first message alone, with no
// turn before it, starting one. A message the agent sent another actor is a row of its turn too (kind "sent"), where
// it sent it.
// Each turn's head: {n, row_id, at, text, kind, replies, now, more, last, end, stopped, calls, ran?, output?,
// artifacts?, work} -- what the user asked, what the agent said back and thought and messaged other actors (each reply
// with `after`, how many of the turn's calls came before it), what it is doing (`now`), its newest call while nothing
// readable came after it (`last`), how it stopped short, how many calls it made, what it made for the user to look at
// (artifacts.ts: a card among its replies for a page it published), and what its calls are doing (work.ts).
//
// A long session's earlier turns are kept as one pass left them (`Carry`, as files.py's `_Carry`): a pass reads the
// events from the carry's row on, on top of it -- the same as a pass from the start, but where what came later changed
// what was kept (a held message matched with an earlier turn's, an earlier event withdrawn: `Stale`).
import { pySlice, strip } from "./text.ts";
import { dropEcho, repeated } from "./echo.ts";
import { Kind, Shape, type Obj, type Part, type Sender } from "./types.ts";
import { ok, summary, type Act } from "./work.ts";
import { ARTIFACT, keep } from "./artifacts.ts";
import { Ending } from "./ends.ts";
import { appNoteSender, callView, COMMAND_OUTPUT, note, view } from "./parts.ts";

export const HELD_SECONDS = 30;
/** How many of a session's latest turns each pass reads again; how many more before what is kept moves on (files.py's
 * TAIL_TURNS, STEP_TURNS). */
export let TAIL_TURNS = 4;
export let STEP_TURNS = 8;

/** The steps what is kept moves on by, changed (a test's: a short run's carry moved on every turn). */
export function steps(tail: number, step: number): void {
  TAIL_TURNS = tail;
  STEP_TURNS = step;
}

/** A conversation's event as a pass reads it (files.py's `_events`' tuples): its row (null: an answer not stored yet,
 * data.py's `replies`), type, time, parts, and the user's (kind, words) as stored. `cuts`: the sizes of the strings a
 * preview cut, by part and path ("<part>/input/..."), for `_call_view`'s clip; `failed`: a result whose whole output
 * says tests failed. */
export interface Ev {
  row: number | null;
  sourceRow?: number;
  type: string;
  at: number | null;
  parts: Part[];
  stored: [string, string] | null;
  cuts?: Record<string, number>;
  failed?: Record<number, boolean>;
  /** Read as an outline (outline.ts: its texts digests): what a turn holds of it not to be drawn (step 36's (B)). */
  outline?: boolean;
}

/** A message the harness held (data.py's `meanwhile`). */
export interface Held {
  text: string;
  words: string;
  sent: number | null;
  written?: unknown;
  joins_after?: number | null;
}

export type Head = Obj & {
  n: number;
  row_id: number | null;
  at: number | null;
  text: string;
  replies: Obj[];
  now: Obj | null;
  more: Obj[];
  last: Obj | null;
  end: number | null;
  stopped: Obj | null;
  calls: number;
};

export interface Stop {
  kind: string;
  at: number;
  text: string | null;
  status: number | null;
  reason: string | null;
}

/** What was kept of a session's earlier turns (files.py's `_Carry`, but what the view needs alone). */
export interface Carry {
  row: number; // the first row of the turns after
  heads: Head[];
  wentOn: (number | null)[];
  ats: number[];
  inOrder: boolean;
  agents: Record<string, string>; // a subagent's id: what it was started for
  spawned: Record<string, { n: number | null; given: boolean }>; // a subagent whose report comes later: its turn
  skills: Record<string, unknown>; // a Skill call's input, by its id (a skill's note names its call)
  used: string[]; // the held messages matched with the earlier turns' (by heldKey)
  asked: [number | null, string][]; // the earlier turns' first messages: (at, the text sent, stripped)
  leftOut: number[]; // the earlier rows left out, withdrawn
  /** Made of the earlier turns' messages alone (a first read of a session's latest turns): its heads hold their
   * messages, not what they did; filled once the earlier events are read. */
  bare?: boolean;
  /** Read back from disk in its lighter form (agent.ts's `toJSON`): its heads before this one hold their messages
   * alone, as a bare carry's; filled once the earlier events are read. */
  bareBefore?: number;
}

export class Stale extends Error {}

export const heldKey = (q: Held): string =>
  JSON.stringify([q.text, q.sent ?? null, q.joins_after ?? null, q.written ?? null]);

const userTexts = (parts: Part[]): string[] =>
  parts.filter((p) => p.kind === "text" && p.role === "user").map((p) => p.text || "");
/** Who a user's message is from, where another agent sent it or a watch's news told it (the agent layer's `sender`, on
 * its first part of the user's words): {sender} to spread into what shows it, {} for the user's own. */
const senderOf = (parts: Part[]): { sender?: Sender } => {
  const sender = parts.find((p) => p.sender)?.sender;
  return sender ? { sender } : {};
};

export interface Start {
  i: number;
  row: number | null;
  at: number | null;
  text: string;
  kind: string;
  sender?: Sender;
}

/** The kind of a row another's message given as a turn ran makes among the turn's replies (`givenAsRow`). */
export const RECEIVED = "received";
/** The kind of a row a message the agent sent another actor makes among its turn's replies, where it sent it: `sent`
 * the message ({kind, to, to_name, text, at}: pass-input.ts's `sentOf`). */
export const SENT = "sent";

/** A message not the user's given as a row of the latest turn (`givenAsRow`): who it is from, and whether it started the
 * agent working again -- it came while the agent was not at work (not Kind.MID_TURN), the turn going on with it. */
export interface Row {
  sender: Sender;
  anew: boolean;
}

/** Whether a message is the user's own: none says who it is from (`sender`), or an app carried the user's words (1.11,
 * `by_user`). Another actor's or a coordinator agent's, an app's notice, a watch's news: not. */
const theUsers = (sender: Sender | undefined): boolean => !sender || (sender.from === "app" && sender.by_user === true);

/** Whether a call is of the platform's galaxia_exec, by its name after any MCP prefix (knowledge's programs.py). */
const isProgram = (name: unknown): boolean =>
  String(name ?? "")
    .split(/__|[./]/)
    .pop() === "galaxia_exec";

/** Whether a message is given to the agent as a row of the latest turn, not a turn of its own: one not the user's
 * (another actor's or a coordinator agent's, an app's notice, a watch's news), once a turn is there (`opened`) --
 * whether written while that turn ran (Kind.MID_TURN) or starting the agent working again after it. A session's first
 * message, with no turn before it, starts one whoever wrote it. */
export const givenAsRow = (sender: Sender | undefined, opened: boolean): sender is Sender =>
  opened && !theUsers(sender);

/** Where the turns start, of the events `evs` (files.py's `_turn_starts`): ([start], more, rows). Every message of the
 * user's starts a turn of its own, drawn as any other where it came -- one written while a turn ran too (Kind.MID_TURN,
 * an answer typed to a question, one the harness held for the turn's end): no longer stacked on the turn's own message,
 * so `more` is always empty (kept for the view's shape). A message not the user's starts none once a turn is there
 * (givenAsRow; `opened`: one before these events, a kept turn): `rows`, by its event's place, who it is from and
 * whether it started the agent working again (`anew`: not written as a turn ran) -- a row of the latest turn. `held` is
 * taken from as matched, as before. */
export function turnStarts(
  evs: Ev[],
  held: Held[],
  opened = false,
): { starts: Start[]; more: Map<number, Obj[]>; rows: Map<number, Row> } {
  const starts: Start[] = [];
  const more = new Map<number, Obj[]>();
  const rows = new Map<number, Row>();
  for (let i = 0; i < evs.length; i++) {
    const e = evs[i];
    if (e.type !== "user_message") continue;
    const said = userTexts(e.parts);
    if (!said.length) continue;
    const [kind, text] = e.stored || ["user", said[0]]; // (the events carry what its harness's rules read, if not stored)
    const { sender } = senderOf(e.parts);
    if (kind !== Kind.MID_TURN && kind !== Kind.ASK_REPLY && e.at !== null) {
      const first = strip(said[0]);
      const k = held.findIndex(
        (q) =>
          strip(q.text) === first &&
          (q.sent !== null && q.sent !== undefined
            ? Math.abs(e.at! - q.sent) <= HELD_SECONDS
            : e.at! >= (q.joins_after as number)),
      );
      if (k >= 0) held.splice(k, 1); // (the message its harness held: stored now, no longer held)
    }
    if (givenAsRow(sender, opened || starts.length > 0)) {
      rows.set(i, { sender, anew: kind !== Kind.MID_TURN });
      continue;
    }
    starts.push({ i, row: e.row, at: e.at, text, kind, ...(sender ? { sender } : {}) });
  }
  return { starts, more, rows };
}

class Turn {
  head: Head;
  acts = new Map<string, Act>();
  skill: [string, boolean] | null = null;
  wentOn: number | null = null;
  marks: [number, number][] = [];
  constructor(n: number, row: number | null, at: number | null, text: string) {
    this.head = {
      n,
      row_id: row,
      at,
      text,
      replies: [],
      now: null,
      more: [],
      last: null,
      end: null,
      stopped: null,
      calls: 0,
    };
  }
}

export interface PassContext {
  stops: Stop[];
  held: Held[];
  reports: Record<string, string>;
  sent: [number, Obj][]; // what it messaged other actors: (row, {kind, to, to_name, text, at}), each a row of its turn
}

export interface Left {
  heads: Turn[];
  owned: Map<number, Head>;
  agents: Record<string, string>;
  spawned: Record<string, { n: number | null; given: boolean }>;
  skills: Record<string, unknown>;
  used: Set<string>;
  asked: [number | null, string][];
}

/** One pass over a session's events `evs`, on top of `carry` (files.py's `_pass`, no turn kept in full): (the turns,
 * what the pass left). `final`: the events to the session's end -- the record's stops and its subagents' reports put
 * in then. `opened`: a turn before `evs` though none is carried (a first read's window: agent.ts's #bare). */
export function pass(
  ctx: PassContext,
  evs: Ev[],
  carry: Carry | null,
  final: boolean,
  opened = false,
): { turns: Head[]; left: Left } {
  const base = carry ? carry.heads : [];
  const first = base.length;
  const owned = new Map<number, Head>();
  const earlier = (n: number): Head => {
    let h = owned.get(n);
    if (!h) {
      h = { ...base[n], replies: [...base[n].replies] };
      owned.set(n, h);
    }
    return h;
  };
  const used0 = new Set(carry ? carry.used : []);
  const held = ctx.held.filter((q) => !used0.has(heldKey(q)));
  const was = new Set(held.map(heldKey));
  const { starts, more, rows } = turnStarts(evs, held, first > 0 || opened);
  const left = new Set(held.map(heldKey));
  const used = new Set([...was].filter((k) => !left.has(k)));
  if (carry && (!starts.length || starts[0].row !== carry.row)) throw new Stale("the first turn after those kept");
  const heads = starts.map((s, n) => new Turn(first + n, s.row, s.at, s.text));
  heads.forEach((h, n) => {
    h.head.kind = starts[n].kind;
    if (starts[n].sender) h.head.sender = starts[n].sender;
  });
  for (const [n, got] of more) heads[n].head.more = got;
  const joined = new Set<unknown>();
  for (const got of more.values()) for (const m of got) joined.add(m.row_id);
  const replyOf = (n: number | null): Obj[] =>
    n === null ? [] : n >= first ? heads[n - first].head.replies : earlier(n).replies;
  const begins = new Map<number, Turn>();
  starts.forEach((s, n) => begins.set(s.i, heads[n]));
  let cur: Turn | null = null;
  const order: [Turn | null, Obj][] = []; // (turn, call part or skill note), in the order called
  const agents: Record<string, string> = { ...(carry?.agents || {}) };
  const spawned: Record<string, { n: number | null; given: boolean }> = {};
  for (const [k, v] of Object.entries(carry?.spawned || {})) spawned[k] = { ...v };
  const skills: Record<string, unknown> = { ...(carry?.skills || {}) };
  const programsWithCommands = new Set(
    evs.flatMap((e) =>
      e.type === "exec_call" ? e.parts.filter((p) => p.kind === "call" && p.id).map((p) => p.id!.split(":")[0]) : [],
    ),
  );
  const results = new Set<string>(); // the calls whose results came: how many, each one's `seq`
  const runningPrograms = new Map<string, { now: Obj; last: Obj }>();
  // what it messaged other actors, by row: each a row of the turn it was sent in, after the calls before it (none
  // before the pass's first turn: an earlier one's, kept)
  const sends = [...ctx.sent].sort((a, b) => a[0] - b[0]);
  let sk = 0;
  const ending = new Ending(); // (its messages its answers ended with, marked `ends_turn`: ends.ts)
  const sentUpTo = (row: number) => {
    for (; sk < sends.length && sends[sk][0] < row; sk++)
      if (cur) (cur.head.replies as Obj[]).push({ kind: SENT, sent: sends[sk][1], _o: order.length });
  };
  for (let i = 0; i < evs.length; i++) {
    const e = evs[i];
    sentUpTo(e.row ?? e.sourceRow ?? -Infinity);
    const start = begins.get(i);
    if (start) {
      cur = start;
      ending.drop();
      runningPrograms.clear();
    } // (a turn's last message: drawn whole as its last, whether read on or fresh)
    const given = rows.get(i);
    if ((joined.has(e.row) || given) && cur) {
      cur.head.stopped = null; // it went on, with a message written as it ran or one not the user's after it
      cur.wentOn = e.at;
    }
    const head: Obj = cur ? cur.head : { replies: [], now: null, last: null };
    if (e.type === "exec_started" || e.type === "exec_call" || e.type === "exec_ended") head.program_at = e.row;
    const acts = cur ? cur.acts : new Map<string, Act>();
    if (e.at && ((head.end as number) || 0) < e.at) head.end = e.at;
    // a message not the user's (givenAsRow): a row of the turn, where it came, who it is from -- and, one that started
    // the agent working again, so (`anew`: the view's `began` from it, chat.ts); and the stored message's row, time and
    // words (`message`), which the view links its send by (chat.ts's `messages`)
    if (given)
      (head.replies as Obj[]).push({
        kind: RECEIVED,
        sender: given.sender,
        ...(given.anew ? { anew: true } : {}),
        row_id: e.row,
        at: e.at,
        message: e.stored ? e.stored[1] : userTexts(e.parts)[0] || "",
        _o: order.length,
      });
    e.parts.forEach((p, k) => {
      ending.next(p);
      if (p.kind === "call") {
        if (e.type !== "exec_started" || !programsWithCommands.has(p.id || ""))
          order.push([cur, { part: p, at: e.at }]);
        if (e.type === "exec_call") return;
        if (p.id && view(p).shape === Shape.SKILL) skills[p.id] = p.input ?? null;
        const label = p.label || "";
        head.now = { kind: "call", id: p.id ?? null, text: label };
        head.last = {
          id: p.id ?? null,
          text: label,
          call: callView(p, e.cuts, k),
          running: true,
          error: false,
          output: "",
        };
        if (e.type === "exec_started" && p.id)
          runningPrograms.set(p.id, { now: head.now as Obj, last: head.last as Obj });
        acts.set(p.id || `#${acts.size}`, { id: p.id ?? null, kind: p.doing || "run", ended: null, ok: true });
      } else if (p.kind === "result" && p.id) {
        if (e.type === "exec_call") return;
        results.add(p.id);
        const a = acts.get(p.id);
        if (a && a.ended === null)
          Object.assign(a, { ended: e.at || 0, seq: results.size, ok: ok(a.kind, !!p.error, !!e.failed?.[k]) });
        if (e.type === "exec_ended") runningPrograms.delete(p.id);
        if ((head.now as Obj | null)?.id === p.id) head.now = null;
        const last = head.last as Obj | null;
        if (last && last.id === p.id)
          Object.assign(last, {
            running: false,
            error: !!p.error,
            output: pySlice(String(p.shown ?? p.text ?? "") || "", COMMAND_OUTPUT),
            exit: p.exit ?? null,
            took: p.took ?? null,
          });
        if (e.type === "exec_ended" && !head.now && runningPrograms.size) {
          const active = Array.from(runningPrograms.values()).at(-1)!;
          head.now = active.now;
          head.last = active.last;
        }
        const made = p.spawned;
        if (made && made.id) {
          agents[made.id] = made.name || "";
          if (made.later) spawned[made.id] = { n: (head.n as number) ?? null, given: false };
          // an actor started as its subagent (actors_new): a card among the turn's replies, its reply put under it
          if (made.actor)
            (head.replies as Obj[]).push({ kind: "subagent", id: made.id, name: made.name || "", _o: order.length });
        }
        for (const w of p.waited || []) {
          // a wait's reply (actors_wait): under the card of the subagent it is -- the latest said -- else, a subagent
          // whose card is not drawn (none started here), as its report once
          const start = spawned[w.id];
          if (!start) continue;
          const said = replyOf(start.n);
          const k = said.findIndex((r) => r.kind === "subagent" && r.id === w.id);
          if (k >= 0) said[k] = { ...said[k], text: w.text };
          else if (!start.given) said.push({ kind: "report", name: agents[w.id] ?? "", text: w.text });
          start.given = true;
        }
        // what it made for the user to look at (a page it published): the turn's, and a card where its call came back
        if (p.artifacts?.length) keep(head, p.artifacts, order.length, e.at, e.row);
      } else if (p.kind === "text" && p.role === "assistant" && strip(p.text || "")) {
        // its words, and the type it gave them (persistent_message, progress_update: knowledge's parts.py)
        const typed = p.message_type ? { message_type: p.message_type } : {};
        if (p.message_type) dropEcho(head.replies as Obj[], p.text || "");
        // (a typed message said by no call of its own -- a script's, a program's -- and then by the agent's own
        // chat_say: shown once, the first)
        if (!(p.message_type && p.id && repeated(head.replies as Obj[], p.text || "")))
          (head.replies as Obj[]).push(
            ending.said(e.type, p, { kind: "text", text: p.text, ...typed, _o: order.length, _byCall: !!p.id }),
          );
        if (e.type !== "exec_call") head.now = head.last = null;
        // a visualization it drew live in this reply: the turn's (shown where it is, no card of its own)
        if (p.artifacts?.length) keep(head, p.artifacts, order.length, e.at, e.row);
      } else if (p.kind === "thinking") {
        const said = head.replies as Obj[];
        if (!said.length || said[said.length - 1].kind !== "thinking")
          said.push({ kind: "thinking", texts: [], _o: order.length });
        if (strip(p.text || "")) {
          (said[said.length - 1].texts as string[]).push(p.text || "");
          head.last = null;
        }
        head.now = { kind: "thinking" };
      } else if (p.kind === "note" && p.name === "context_stream") {
        // (step 30) an app's message given to the agent as a note as it worked: where it came, who it is from
        const sender = appNoteSender(p.text);
        if (sender) (head.replies as Obj[]).push({ kind: "app_note", sender, _o: order.length });
      } else if (p.kind === "note") {
        const by = p.loaded_by;
        const n = note(p, by ? ({ input: skills[by] } as Obj) : null);
        if (n === null) {
          if (p.said?.kind === Kind.INTERRUPT)
            head.stopped = { kind: "interrupted", at: null, text: null, status: null, reason: null };
        } else if (n.kind === "report") {
          const from = n.from as string;
          delete n.from;
          n._o = order.length;
          n.name = agents[from] ?? "";
          const start = spawned[from];
          // (a turn held by its message alone may have started it, step 36: said so, under the turn it came in)
          if (start === undefined && carry?.bare) n.earlier = true;
          if (start === undefined) (head.replies as Obj[]).push(n);
          else if (!start.given) {
            start.given = true;
            replyOf(start.n).push(n);
          }
        } else if (n.kind === "peer" && n.text) {
          (head.replies as Obj[]).push({ ...n, name: agents[n.name as string] ?? n.name, _o: order.length });
        } else if (n.kind === "skill") {
          order.push([cur, { skill: n }]);
          const last = head.last as Obj | null;
          if (((last?.call as Obj | undefined)?.name ?? null) === "Skill")
            last!.output = pySlice(n.text as string, COMMAND_OUTPUT);
        } else if (n.kind === "command") ((head.ran ||= []) as string[]).push(n.name as string);
        else head.output = n.text;
      }
    });
  }
  sentUpTo(Infinity);
  if (final && Object.values(spawned).some((x) => !x.given))
    for (const [path, x] of Object.entries(spawned)) {
      const said = !x.given ? ctx.reports[path] : undefined;
      if (said) replyOf(x.n).push({ kind: "report", name: agents[path] ?? "", text: said });
    }
  order.forEach(([t, o], i) => {
    if (o.skill) {
      const n = o.skill as Obj;
      if (t) {
        const asked = t.skill && !t.skill[1] ? t.skill[0] : "";
        if (asked && (asked === n.name || asked.endsWith(`:${n.name as string}`))) t.skill![1] = true;
        else {
          t.head.calls++;
          t.skill = [n.name as string, true];
        }
      }
    } else {
      const p = o.part as Part;
      // a script's calls, each a command: a codex script's (its text its input), a galaxia_exec program's (the
      // platform's records of them, put on its call by knowledge's events.py)
      const inner =
        p.calls && p.calls.length && p.id && (typeof p.input === "string" || isProgram(p.name))
          ? p.calls.map((c) => view(c as unknown as Obj))
          : [view(p)];
      for (const v of inner)
        if (t && v.shape !== Shape.TODO) {
          t.head.calls++;
          t.skill = v.shape === Shape.SKILL ? [String((v.name as string) || ""), false] : null;
        }
    }
    if (t) t.marks.push([i, t.head.calls]);
  });
  for (const h of heads) {
    const places = h.marks.map((m) => m[0]);
    for (const r of h.head.replies) {
      const o = r._o as number | undefined;
      delete r._o;
      delete r._byCall;
      const k = o !== undefined ? bisectLeft(places, o) : places.length;
      r.after = k ? h.marks[k - 1][1] : 0;
    }
    // what it made for the user to look at: after its messages, under the last (never folded away with the earlier)
    if (h.head.replies.some((r) => r.kind === ARTIFACT))
      h.head.replies = [
        ...h.head.replies.filter((r) => r.kind !== ARTIFACT),
        ...h.head.replies.filter((r) => r.kind === ARTIFACT),
      ];
  }
  if (final)
    for (const s of ctx.stops) {
      let h: Turn | undefined;
      for (let k = heads.length - 1; k >= 0; k--)
        if (((heads[k].head.at as number) || 0) <= s.at) {
          h = heads[k];
          break;
        }
      if (h) {
        if (h.head.stopped === null && !(h.wentOn && s.at < h.wentOn)) h.head.stopped = { ...s };
        continue;
      }
      const n = carry ? turnAt(carry, s.at) : null;
      if (n !== null && (owned.get(n) || base[n]).stopped === null && !(carry!.wentOn[n] && s.at < carry!.wentOn[n]!))
        earlier(n).stopped = { ...s };
    }
  for (const h of heads) {
    const w: Obj = summary([...h.acts.values()]);
    if (!h.head.last) w.last = null;
    h.head.work = w;
  }
  const turns = [...base.map((b, n) => owned.get(n) || b), ...heads.map((h) => h.head)];
  return {
    turns,
    left: {
      heads,
      owned,
      agents,
      spawned,
      skills,
      used,
      asked: starts.map((s) => [s.at, userTexts(evs[s.i].parts)[0] ?? ""]),
    },
  };
}

function bisectLeft(xs: number[], x: number): number {
  let lo = 0,
    hi = xs.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (xs[mid] < x) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

function bisectRight(xs: number[], x: number): number {
  let lo = 0,
    hi = xs.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (x < xs[mid]) hi = mid;
    else lo = mid + 1;
  }
  return lo;
}

/** The latest of the earlier turns asked at or before `at` (files.py's `_turn_at`). */
function turnAt(carry: Carry, at: number): number | null {
  if (carry.inOrder) {
    const k = bisectRight(carry.ats, at);
    return k ? k - 1 : null;
  }
  for (let n = carry.ats.length - 1; n >= 0; n--) if (carry.ats[n] <= at) return n;
  return null;
}

/** What a pass over the turns before row `row` (`left`, on top of `carry`) leaves to carry on (files.py's `_carried`). */
export function carried(carry: Carry | null, left: Left, row: number, leftOut: number[]): Carry {
  const base = carry ? carry.heads : [];
  const heads = [...base.map((b, n) => left.owned.get(n) || b), ...left.heads.map((h) => h.head)];
  const ats = heads.map((h) => (h.at as number) || 0);
  return {
    row,
    heads,
    wentOn: [...(carry ? carry.wentOn : []), ...left.heads.map((h) => h.wentOn)],
    ats,
    inOrder: ats.every((a, i) => i === 0 || ats[i - 1] <= a),
    agents: { ...left.agents },
    spawned: Object.fromEntries(Object.entries(left.spawned).map(([k, v]) => [k, { ...v }])),
    skills: { ...left.skills },
    used: [...new Set([...(carry ? carry.used : []), ...left.used])],
    asked: [...(carry ? carry.asked : []), ...left.asked.map(([at, t]) => [at, strip(t)] as [number | null, string])],
    leftOut,
    ...(carry?.bareBefore ? { bareBefore: carry.bareBefore } : {}), // (its earlier turns still to be read again)
  };
}

/** Where in `evs` (from the turn `first` on, their turns `starts`) what is kept may move on to (files.py's
 * `_boundary`, for the turns alone: no call's files weighed): the first event of the latest turn but TAIL_TURNS, at
 * least STEP_TURNS turns on, no further than turn `least`, whose first event is a stored message with nothing before
 * it that comes with it (a note stored ahead of it). null: none such. */
export function boundary(evs: Ev[], starts: Start[], first: number, least: number): number | null {
  const last = starts.length - TAIL_TURNS;
  if (last < STEP_TURNS) return null;
  for (let k = last; k >= STEP_TURNS; k--) {
    if (first + k > least) continue;
    const { i, row } = starts[k];
    if (row === null || i === 0 || evs[i - 1].parts.every((p) => p.kind === "note")) continue;
    return i;
  }
  return null;
}
