// Chat's view of an agent's conversation (lighthouse/agents/log/chat_view.py's `view`, ported): made from what the backend
// keeps of its events (store.ts), its turns (heads.ts) and what is its own now (agents.now: AgentNow) -- the agent's
// status is the one the home lists, not a reducer of Chat's own; Chat adds its own: a send shown before it is stored,
// a turn Esc took back.
//
//   {turns, turns_from, turns_count, opening, current, waiting, taken_back, unsent, version}: as chat_view.py's module doc says;
//   and `artifacts`, what the agent made for the user to look at in all its turns (artifacts.ts's sessionArtifacts).
import { HarnessRecord, interrupts, onEsc, recordOf, sentAgain, stopOn, takenBack, HUNG_UP, ESC_FACTS } from "./esc.ts";
import { RECEIVED, type Head, type Held } from "./heads.ts";
import { FACTS_READ, type Store } from "./store.ts";
import { linked, linksOf, RECORD_READ, sends, type Send } from "./sends.ts";
import { strip } from "./text.ts";
import { sameSaid } from "./outline.ts";
import { sessionArtifacts } from "./artifacts.ts";
import { fromWhom, ownSender, whose } from "./senders.ts";
import type { AgentNow, Obj } from "./types.ts";

import { foldTurns, windowed } from "./window.ts";
export { foldTurns, windowed, WINDOW } from "./window.ts";

export const OPENING = "opening",
  WORKING = "working",
  ASKING = "asking",
  DONE = "done",
  STOPPED = "stopped",
  IDLE = "idle";
export const UNSEEN_SECONDS = 15.0;
export const SENT_BEFORE = 1.0;
export const MESSAGES_READ = 200;
/** The harness's record of the user's messages: held, sent, withdrawn. */
export const MESSAGE_RECORDS = ["message_queued", "message_sent", "message_withdrawn"];
const num = (x: unknown): x is number => typeof x === "number";

interface Back {
  read: number;
  row: number | null;
  reached: unknown;
  withdrawn: unknown;
  at: number;
  until: number;
  kept?: boolean;
  words: string | null;
  took: boolean;
}

type Message = [number | null, string, number | null];

/** What the harness's record says of the user's messages: [prompts, held] (chat_view's `_record`). */
function record(s: Store): [{ text: string; sent: number }[], { text: string; queued: unknown }[]] {
  const prompts: { text: string; sent: number }[] = [];
  const pending = new Map<unknown, { text: string; queued: unknown }>();
  for (const f of s.newest(MESSAGE_RECORDS, RECORD_READ)) {
    const p = f.payload;
    const q = p.queued ?? null;
    if (f.type === "message_queued" && q)
      pending.set(q, { text: (p.words as string) || (p.text as string) || "", queued: p.at ?? null });
    else if (f.type === "message_sent" || f.type === "message_withdrawn") {
      pending.delete(q);
      if (f.type === "message_sent" && p.how === "prompt" && num(p.at))
        prompts.push({ text: (p.words as string) || (p.text as string) || "", sent: p.at });
    }
  }
  return [prompts, [...pending.values()]];
}

/** The messages written while a turn ran that the harness held (data.py's `meanwhile`). */
export function meanwhile(s: Store): Held[] {
  const out: Held[] = [];
  const pending = new Map<unknown, Held>();
  for (const f of s.newest(MESSAGE_RECORDS, MESSAGES_READ)) {
    const p = f.payload;
    const q = p.queued ?? null;
    if (f.type === "message_queued" && q)
      pending.set(q, {
        text: (p.text as string) || (p.words as string) || "",
        words: (p.words as string) || (p.text as string) || "",
        sent: null,
        joins_after: (p.joins_after as number) ?? null,
      });
    else if (f.type === "message_sent" || f.type === "message_withdrawn") {
      pending.delete(q);
      if (f.type === "message_sent" && p.how === "next" && p.joins && p.at !== null && p.at !== undefined)
        out.push({
          text: (p.text as string) || "",
          words: (p.words as string) || (p.text as string) || "",
          sent: p.at as number,
          written: p.written ?? null,
        });
    }
  }
  return [...out, ...[...pending.values()].filter((q) => num(q.joins_after))];
}

/** The calls hung up on (Esc), oldest first (chat_view's `_hang_ups`). */
function hangUps(s: Store): Omit<Back, "words" | "took">[] {
  const out: Omit<Back, "words" | "took">[] = [];
  for (const f of s.of("call_failed")) {
    if (f.read === null) continue;
    const k = s.readIndex(f.read);
    if (k < 0) continue; // (its read not logged: the join finds none)
    if (f.payload.status !== HUNG_UP) continue;
    const next = s.readAfter(f.read);
    out.push({
      read: f.read,
      row: s.readRows[k],
      reached: f.payload.reached ?? null,
      withdrawn: f.payload.withdrawn ?? null,
      at: f.at || 0.0,
      until: (next < s.readIds.length ? s.readAts[next] : null) || Infinity,
    });
  }
  return out;
}

/** When ag read the call after `read` that carried the message of row `row` again, null if none has. */
function readAfter(s: Store, read: number, row: number | null): number | null {
  for (let k = s.readAfter(read); k < s.readIds.length; k++) if (s.readRows[k] === row) return s.readAts[k];
  return null;
}

const wordsOf = (s: Store, row: number | null): string | null => {
  if (row === null) return null;
  const u = s.userAt.get(row);
  return u ? (u.words ?? "") : null;
};

export function took(
  b: Omit<Back, "took">,
  words: string | null,
  shown: Message[],
  prompts: { text: string; sent: number }[],
  takesBack: boolean,
): boolean {
  if (words === null || b.kept) return false;
  if (b.withdrawn !== null && b.withdrawn !== undefined) return b.reached === "nothing" && !!b.withdrawn;
  if (!shown.some((m) => m[0] === b.row)) return b.reached === "nothing";
  if (!takesBack || !(b.reached === "nothing" || b.reached === null || b.reached === undefined)) return false;
  const again = prompts.some((p) => sameSaid(p.text, words) && p.sent > b.at);
  const newer = shown.some(([row, text]) => row !== null && b.row !== null && row > b.row && sameSaid(text, words));
  return again && !newer;
}

/** The messages stored in `turns`: each turn's own, those stacked on it (`more`), and those not the user's given in it
 * (a "received" row, heads.ts's givenAsRow: as it ran, or starting the agent working again) -- each [row, words, when], which the sends shown pending are matched to. */
function messages(turns: Head[]): Message[] {
  const out: Message[] = [];
  for (const t of turns) {
    out.push([t.row_id ?? null, (t.text as string) || "", (t.at as number | null) ?? null]);
    for (const m of (t.more as Obj[]) || [])
      out.push([(m.row_id as number | null) ?? null, (m.text as string) || "", (m.at as number | null) ?? null]);
    for (const r of (t.replies as Obj[]) || [])
      if (r.kind === RECEIVED && typeof r.row_id === "number")
        out.push([r.row_id, (r.message as string) || "", (r.at as number | null) ?? null]);
  }
  return out;
}

const stored = (q: { text: string; queued: unknown }, shown: Message[]): boolean =>
  q.queued !== null &&
  q.queued !== undefined &&
  shown.some(([, text, at]) => sameSaid(text, q.text) && at !== null && at >= (q.queued as number) - SENT_BEFORE);

/** Which send each message shown came of, and which sends Esc took back: by the links the calls that stored them put
 * in (`links`); a message none names (stored before links were) by its words and when. */
function sortedOut(
  sendList: Send[],
  shown: Message[],
  backs: Back[],
  links0: Map<number, string[]>,
): [Map<number | null, Send>, Map<string, Back>] {
  const used = new Set<string>();
  const tookBy = new Map<string, Back>();
  const sendOf = new Map(sendList.map((x) => [x.cid, x]));
  for (const b of backs) {
    if (!b.took) continue;
    let got = b.row !== null ? linked(links0.get(b.row), sendOf, used, b.at) : undefined;
    for (let k = sendList.length - 1; k >= 0 && !got; k--) {
      const x = sendList[k];
      if (!used.has(x.cid) && x.at <= b.at && sameSaid(x.text, b.words)) {
        got = x;
        break;
      }
    }
    if (got) {
      used.add(got.cid);
      tookBy.set(got.cid, b);
    }
  }
  const lastBack = new Map<number | null, number>();
  for (const b of backs) if (b.took) lastBack.set(b.row, b.at);
  const links = new Map<number | null, Send>();
  for (const [row] of shown) {
    const got = row !== null ? linked(links0.get(row), sendOf, used) : undefined;
    if (got) {
      used.add(got.cid);
      links.set(row, got);
    }
  }
  const order = [...shown].sort(
    (a, b) => (lastBack.get(a[0]) ?? (a[2] || 0.0)) - (lastBack.get(b[0]) ?? (b[2] || 0.0)),
  );
  for (const [row, text, at] of order) {
    if (links.has(row)) continue;
    const same = sendList.filter((x) => !used.has(x.cid) && sameSaid(x.text, text));
    let got: Send | undefined;
    if (lastBack.has(row)) got = same.find((x) => x.at >= lastBack.get(row)!);
    else
      for (let k = same.length - 1; k >= 0; k--)
        if (at === null || same[k].at <= at + SENT_BEFORE) {
          got = same[k];
          break;
        }
    if (got) {
      used.add(got.cid);
      links.set(row, got);
    }
  }
  return [links, tookBy];
}

/** What an ask asks, as its harness's record has it -- the `asked` fact, whole -- or the dialog its terminal shows
 * (chat_view's `_asked`, of the home's record: its `asking`, ask_view's, by the call and time it names). */
function asked(s: Store, asking: Obj | null): Obj | null {
  if (!asking) return null;
  if (asking.kind === "dialog") return asking;
  const facts = s.of("asked");
  for (let k = facts.length - 1; k >= 0; k--) {
    const p = facts[k].payload;
    if ((p.call ?? null) === (asking.id ?? null) && (p.at ?? null) === (asking.at ?? null)) return p;
  }
  return { call: asking.id ?? null, kind: asking.kind ?? null, at: asking.at ?? null };
}

/** Whether the agent's own now (`now`) is of fewer of its events than the view has: the view holds a conversation event
 * (`conv`: the row of its newest) its state has not stepped yet (`as_of`, the row of the newest it has; 0, an agent
 * service of before it said: never). The status then says what came before that event -- a turn over, say, where a
 * message stored since opened the next -- and the turn's state is not read from it until it has caught up. */
export const behindOf = (now: AgentNow | null, conv: number | null | undefined): boolean =>
  !!now && (now.as_of ?? 0) > 0 && (conv ?? 0) > (now.as_of ?? 0);

/** What its terminal asks that a message sent waits on (the runtime holds it until that is answered): a menu its harness
 * shows as it starts (an update, a folder to trust), or a panel made on the fly for a screen no rule of its harness
 * reads -- one made only for a waiting message (the runtime's `_want_panel`). Null for none. */
function holding(now: AgentNow | null): AgentNow["asking"] {
  const asking = now?.asking || null;
  return asking && asking.kind === "dialog" && (asking.menu || asking.panel) ? asking : null;
}

/** Whether the session has not had a message sent at `sent` for long (`unseen`: its terminal may ask something first),
 * at `at`: never while what its terminal asks holds it (`holding`: Chat's card says so); else UNSEEN_SECONDS on from
 * when it was sent, or from when its terminal was last typed into or answered from the page since -- the message
 * typed in once its harness had started, or an answer that let it go in (step.py's `_sent_pending`, from the answer)
 * -- not from the send, so the time the user took to answer does not count. With when that will be (`wakeAt`), null
 * for never by the time alone. */
export function unseenOf(sent: number, now: AgentNow | null, at: number): { unseen: boolean; wakeAt: number | null } {
  if (holding(now)) return { unseen: false, wakeAt: null };
  const t = now?.terminal;
  const from = Math.max(sent, t?.typed ?? 0, t?.answered ?? 0) + UNSEEN_SECONDS;
  return at > from ? { unseen: true, wakeAt: null } : { unseen: false, wakeAt: from };
}

/** The latest turn's state (chat_view's `_state`), from the agent's own now (`now`: the home's). `behind`: the view has
 * conversation events its state has not stepped (`behindOf`) -- a stored message, a call, an answer: the agent at
 * work until its state says otherwise of them (no Done between a message stored and its status catching up). */
function state(s: Store, turns: Head[], opening: Obj | null, backs: Back[], now: AgentNow | null, behind = false): Obj {
  const out: Obj = { state: IDLE, turn: null, doing: null, failing: null, asking: null, stopped: null };
  if (opening !== null && opening.stopped) return { ...out, state: STOPPED, turn: "opening", stopped: opening.stopped };
  const code = now?.code || "idle",
    asking = now?.asking || null;
  if (code === "asking" && holding(now))
    return {
      ...out,
      state: ASKING,
      asking: asked(s, asking as unknown as Obj),
      turn: opening !== null ? "opening" : turns.length ? turns[turns.length - 1].n : null,
    };
  if (opening !== null) return { ...out, state: OPENING, turn: "opening" };
  if (!turns.length) return out;
  const latest = turns[turns.length - 1];
  out.turn = latest.n;
  if (behind) return { ...out, state: WORKING, doing: latest.now ?? null, failing: null };
  const saidStop = (latest.stopped as Obj | null) || {};
  const turnOver = now ? now.turn_over : true;
  const cut = now?.cut ?? null;
  if (now?.cut_off === "closed" || (code === "closed" && !turnOver))
    return { ...out, state: STOPPED, stopped: { kind: "closed" } };
  if (now?.cut_off === "esc") {
    const hung = backs.length && cut !== null ? backs[backs.length - 1] : null;
    if (hung && hung.took && !messages(turns).some((m) => m[0] === hung.row)) return { ...out, state: DONE };
    const stop = (now.stop || {}) as Obj;
    return {
      ...out,
      state: STOPPED,
      stopped:
        saidStop.kind === "interrupted"
          ? saidStop
          : {
              kind: "interrupted",
              at: cut === null ? (stop.at ?? null) : hung ? hung.at : cut,
              text: null,
              status: null,
              reason: null,
            },
    };
  }
  if (code === "error") {
    const stop = (now?.stop || null) as Obj | null,
      trouble = (now?.failing || {}) as Obj;
    return {
      ...out,
      state: STOPPED,
      stopped:
        saidStop.kind === "error"
          ? saidStop
          : {
              kind: "error",
              at: (stop || {}).at || trouble.at || null,
              text: (stop || {}).error || trouble.error || null,
              status: stop ? (stop.status ?? null) : (trouble.status ?? null),
              reason: null,
            },
    };
  }
  if (code === "asking") return { ...out, state: ASKING, asking: asked(s, asking as unknown as Obj | null) };
  if ((code === "running" || code === "starting") && !turnOver)
    return { ...out, state: WORKING, doing: latest.now ?? null, failing: now?.failing ? { ...now.failing } : null };
  return { ...out, state: DONE };
}

export interface ViewAsk {
  /** What is the agent's own now (agents.now's); null: the home lists none. */
  now: AgentNow | null;
  /** Seconds since the epoch. */
  at: number;
  from?: number | null;
  to?: number | null;
  /** What tells the view changed (`version`): the newest row read, and the cursor's. */
  newest?: number;
  visible?: number;
  /** The row of the newest conversation event the view has (agent.ts's `lastConv`): its status is put beside the events
   * it came of (`behindOf`). None: the status read as it is. */
  conv?: number;
}

/** Chat's view (chat_view's `view`): of the turns `turns` (heads.ts's pass, the whole session's). */
export function view(s: Store, allTurns: Head[], ask: ViewAsk): Obj {
  const now = ask.now,
    at = ask.at;
  let turns: Head[] = allTurns.map((t) => ({ ...t }));
  const sendList = sends(s, now);
  const [prompts, held0] = record(s);
  const takesBack = !!now?.esc_takes_back;
  const rec: HarnessRecord = recordOf(s);
  const stopsAt = interrupts(rec),
    facts = s.newest(ESC_FACTS, FACTS_READ);
  const withdrawnRows = new Set(s.withdrawn.map((w) => w.row));
  const backs: Back[] = [];
  let shown = messages(turns);
  for (const b0 of hangUps(s)) {
    const words = wordsOf(s, b0.row);
    const b: Omit<Back, "took"> = { ...b0, words };
    if (words !== null)
      b.kept =
        onEsc(facts, stopsAt, words, b0.at, null, b0.until).some(Boolean) &&
        !(b0.row !== null && withdrawnRows.has(b0.row) && sentAgain(s, b0.row, words));
    backs.push({ ...b, took: took(b, words, shown, prompts, takesBack) });
  }
  const [links, tookBy] = sortedOut(sendList, shown, backs, linksOf(s));
  const lastBack = new Map<number | null, Back>();
  for (const b of backs) if (b.took) lastBack.set(b.row, b);
  const unsent = new Set<Head>();
  for (const t of turns) {
    const x = links.get(t.row_id ?? null);
    const b = lastBack.get(t.row_id ?? null);
    let again: number | null;
    if (b) {
      const prompt = prompts.find((p) => sameSaid(p.text, t.text as string) && p.sent >= b.at);
      again = prompt ? prompt.sent : readAfter(s, b.read, b.row);
    } else {
      const prompt = prompts.find(
        (p) =>
          sameSaid(p.text, t.text as string) && t.at !== null && Math.abs(p.sent - (t.at as number)) <= SENT_BEFORE,
      );
      again = prompt ? prompt.sent : null;
    }
    t.cid = x ? x.cid : null;
    t.began = x ? x.at : again !== null ? again : (t.at ?? null);
    // a message not the user's that started the agent working again (heads.ts's `anew` row): the turn at work since it
    // was sent (or stored)
    const anew = ((t.replies as Obj[]) || []).filter((r) => r.kind === RECEIVED && r.anew).pop();
    if (anew) {
      const y = links.get((anew.row_id as number | null) ?? null);
      const since = y ? y.at : ((anew.at as number | null) ?? null);
      if (since !== null && (t.began === null || since > (t.began as number))) t.began = since;
    }
    t.more = ((t.more as Obj[]) || []).map((m) => ({
      ...m,
      cid: links.get((m.row_id as number | null) ?? null)?.cid ?? null,
    }));
    if (b && !x && again === null) unsent.add(t);
  }
  if (turns.length && unsent.has(turns[turns.length - 1])) turns = turns.slice(0, -1);
  shown = messages(turns);
  const lostEnded = now?.ended || 0.0;
  const lost = (when: unknown) => !!(now?.queue_ends_with_process && lostEnded) && num(when) && when < lostEnded;
  const dropped = held0.filter((q) => !stored(q, shown) && lost(q.queued));
  const held = held0.filter((q) => !stored(q, shown) && !lost(q.queued));
  const backNow = takenBack(s, rec, at);
  const lookAgain = backNow[1];
  let back = backNow[0];
  if (back !== null) {
    let x: Send | undefined;
    for (let k = sendList.length - 1; k >= 0; k--)
      if (tookBy.has(sendList[k].cid) && sameSaid(sendList[k].text, back.text as string)) {
        x = sendList[k];
        break;
      }
    back = { text: back.text, at: back.at ?? null, cid: x ? x.cid : null, since: back.since ?? null };
  }
  const done = new Set([...[...links.values()].map((x) => x.cid), ...tookBy.keys()]);
  let pending = sendList.filter((x) => !done.has(x.cid));
  const storedAt = turns.reduce((m, t) => Math.max(m, (t.began as number) || 0.0), 0.0);
  pending = pending.filter((x) => x.at > storedAt - SENT_BEFORE);
  const behind = behindOf(now, ask.conv);
  const atWork =
    turns.length > 0 && [WORKING, ASKING].includes(state(s, turns, null, backs, now, behind).state as string);
  const gone = new Set<number>();
  for (const b of backs)
    if (b.took) {
      for (let i = prompts.length - 1; i >= 0; i--)
        if (!gone.has(i) && prompts[i].sent <= b.at && sameSaid(prompts[i].text, b.words)) {
          gone.add(i);
          break;
        }
    }
  const fresh = prompts.filter(
    (p, i) =>
      !gone.has(i) &&
      p.sent > storedAt + 0.001 &&
      !turns.some((t) => sameSaid(p.text, t.text as string) && t.at !== null && (t.at as number) >= p.sent - 1),
  );
  let opening: Obj | null = null;
  const waiting: Obj[] = [];
  const from = fromWhom(s, now);
  for (const x of pending) {
    if ([...held, ...dropped].some((q) => sameSaid(q.text, x.text))) continue;
    if (opening === null && !atWork) {
      const seen = fresh.some((p) => sameSaid(p.text, x.text));
      const unseen = !seen && unseenOf(x.at, now, at).unseen;
      opening = { text: x.text, cid: x.cid, began: x.at, seen, unseen, ...whose(from, x.cid, x.text) };
    } else waiting.push({ text: x.text, cid: x.cid, how: "chat", ...whose(from, x.cid, x.text) });
  }
  if (opening === null && !atWork) {
    const p = fresh.find((p) => !sendList.some((x) => sameSaid(p.text, x.text)));
    if (p)
      opening = { text: p.text, cid: null, began: p.sent, seen: true, unseen: false, ...whose(from, null, p.text) };
  }
  const [opened, stoppedBack] = stopOn(opening, now);
  opening = opened;
  back = back || stoppedBack;
  for (const q of held) {
    const x = pending.find((x) => sameSaid(x.text, q.text));
    waiting.push({ text: q.text, cid: x ? x.cid : null, how: "queued", ...whose(from, x?.cid, q.text) });
  }
  for (const m of meanwhile(s)) {
    const w = m.words || m.text;
    if (
      m.sent !== null &&
      m.sent > storedAt - SENT_BEFORE &&
      !lost(m.written) &&
      !shown.some(([, text, when]) => sameSaid(text, w) && when !== null && when >= m.sent! - SENT_BEFORE)
    ) {
      const x = pending.find((x) => sameSaid(x.text, w));
      waiting.push({ text: w, cid: x ? x.cid : null, how: "queued", ...whose(from, x?.cid, w) });
    }
  }
  for (const text of now?.queued || []) waiting.push({ text, cid: null, how: "platform", ...whose(from, null, text) });
  const current = state(s, turns, opening, backs, now, behind);
  // when the time alone changes it: a take-back once its record has said nothing for long enough, an opening its
  // harness has not had once long enough
  const unseenAt =
    opening && !opening.seen && !opening.unseen ? unseenOf(opening.began as number, now, at).wakeAt : null;
  const wakes = [lookAgain, unseenAt].filter((w): w is number => typeof w === "number" && w >= at);
  return windowed(
    {
      // (the replies made of outlined events -- a first read's, never drawn -- folded to what the panel counts them by)
      turns: foldTurns(turns),
      artifacts: sessionArtifacts(turns),
      opening,
      current,
      waiting,
      taken_back: back,
      unsent: now?.unsent || [],
      waiting_for: now?.waiting_for || null,
      native_only: !!now?.native_only,
      version: [
        ask.newest ?? 0,
        s.withdrawn.length,
        now?.ended || null,
        (now?.queued || []).length,
        sendList.length,
        !!(opening && opening.unseen),
        (now?.unsent || []).length,
        now?.waiting_for || null,
        !!now?.native_only,
      ],
    },
    ask.from,
    ask.to,
    wakes.length ? Math.min(...wakes) : null,
    ask.visible,
  );
}

/** The view of a conversation nothing of which is stored yet (chat_view's `unstored`). */
export function unstored(now: AgentNow | null, at: number): Obj {
  const sent = [...(now?.sent || [])].sort((a, b) => ((a.at as number) || 0) - ((b.at as number) || 0));
  let opening: Obj | null = null;
  if (sent.length) {
    const x = sent[0];
    opening = {
      text: x.text,
      cid: x.cid ?? null,
      began: x.at,
      seen: false,
      unseen: unseenOf(x.at as number, now, at).unseen,
      ...ownSender(x),
    };
  }
  const [opened, back] = stopOn(opening, now);
  opening = opened;
  const waiting: Obj[] = sent.slice(1).map((x) => ({ text: x.text, cid: x.cid ?? null, how: "chat", ...ownSender(x) }));
  for (const t of now?.queued || []) waiting.push({ text: t, cid: null, how: "platform" });
  const stopped = (opening?.stopped as Obj | undefined) || null;
  const menu = stopped ? null : holding(now);
  const current = {
    state: stopped ? STOPPED : menu ? ASKING : opening ? OPENING : IDLE,
    turn: opening ? "opening" : null,
    doing: null,
    failing: null,
    asking: menu,
    stopped,
  };
  const unsent = now?.unsent || [];
  const got: Obj = {
    turns: [],
    turns_from: 0,
    turns_count: 0,
    opening,
    current,
    waiting,
    taken_back: back,
    unsent,
    waiting_for: now?.waiting_for || null,
    native_only: !!now?.native_only,
    // prettier-ignore
    version: [0, 0, now?.ended || null, waiting.length, sent.length, !!(opening && opening.unseen), unsent.length,
      now?.waiting_for || null, !!now?.native_only],
  };
  const unseenAt = opening && !opening.unseen ? unseenOf(opening.began as number, now, at).wakeAt : null;
  Object.defineProperty(got, "wake", {
    value: unseenAt !== null && unseenAt >= at ? unseenAt : null,
    enumerable: false,
  });
  return got;
}

export { strip };
