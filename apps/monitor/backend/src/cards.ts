// THE MONITOR'S CARDS (the platform's monitor.py and home.monitor until step 15: DESIGN.md, step 15, section 3): what
// each actor is doing, for the Monitor's full-screen view of them all -- of its latest turn, what it was asked, what it
// is doing now, its newest calls, what it said last, and how many files it worked on of each kind: a turn's files and
// commands as @lighthouse/turns makes them (keep.ts's `files`), made small. The files in a temporary folder, and a
// search's hits, are not counted, as the Chat view leaves them out of its tree until asked. Each card is what
// monitor.py made of the same turn, key for key: its text counted and cut in code points, its whitespace Python's.
//
//   card(got)              one actor's card, of its turn's files and commands (Chats.files' answer)
//   cards(turns, wanted)   a card for each [group, channel, cwd] wanted, MAX_ACTORS at most, in their order: each with
//                          its gatherer and channel; one that could not be read, with its `error`
//   wanted(actors)         the actors asked for ([[group, channel, cwd?], ...]), or Invalid
import { Invalid } from "@lighthouse/app";
import { pyLen, pySlice, rstrip } from "@lighthouse/turns/text";

/** The most of a turn's newest calls given. */
export const STEPS = 4;
/** The most of what it said last, or was asked. */
export const SAID_CHARS = 600;
/** The most of one call's line. */
export const STEP_CHARS = 160;
/** The most actors one request reads. */
export const MAX_ACTORS = 120;
/** How many actors' turns are read at once. */
export const AT_ONCE = 6;
export const COUNTED = ["read", "edit", "write", "delete"] as const;

type Obj = Record<string, unknown>;

/** Where an actor's turn's files and commands are read: @lighthouse/turns' Chats (its `files`). */
export interface Turns {
  files(agent: string, group: string, turn: number | null, cwd: string): Promise<Obj>;
}

/** Python's truth of a JSON value: no false, 0, "", [], {} or null. */
function truthy(v: unknown): boolean {
  if (Array.isArray(v)) return v.length > 0;
  if (v && typeof v === "object") return Object.keys(v).length > 0;
  return Boolean(v);
}

/** monitor.py's `_clip`: at most `chars` code points, cut where its last word's spaces end, "…" after. */
function clip(text: unknown, chars: number): unknown {
  if (text === null || text === undefined) return null;
  const s = String(text);
  return pyLen(s) <= chars ? s : rstrip(pySlice(s, chars)) + "…";
}

/** The actor's latest turn (`got`: its files and commands, Chats.files' answer): {turns (how many), at, asked (its
 * message), more (how many the user wrote while it ran), said (the last it said; null: nothing yet), now ({kind:
 * "thinking"} or {kind: "call", text}: what it is doing; null: neither), work (work.ts's summary), steps ([{text,
 * running, error}]: its newest calls, oldest first), calls (how many it made), files ({kind: how many})} -- {turns: 0}
 * before the user's first message. */
export function card(got: Obj): Obj {
  if ("error" in got) return { error: got.error };
  const turns = truthy(got.turns) ? (got.turns as Obj[]) : [];
  if (!turns.length) return { turns: 0 };
  const t = turns[turns.length - 1];
  const count = "turns_count" in got ? got.turns_count : turns.length; // (its latest turns alone: files.ts's WINDOW)
  const replies = t.replies as Obj[];
  let said: unknown = null;
  for (let i = replies.length - 1; i >= 0; i--)
    if (replies[i].kind === "text") {
      said = replies[i].text;
      break;
    }
  const kinds = new Map<string, number>();
  for (const f of got.files as Obj[]) {
    if (truthy(f.temporary)) continue;
    for (const k of f.kinds as string[])
      if ((COUNTED as readonly string[]).includes(k)) kinds.set(k, (kinds.get(k) || 0) + 1);
  }
  const now = t.now as Obj | null | undefined;
  const commands = got.commands as Obj[];
  const files: Obj = {};
  for (const k of COUNTED) if (kinds.get(k)) files[k] = kinds.get(k);
  return {
    turns: count,
    at: t.at,
    asked: clip(t.text, SAID_CHARS),
    more: truthy(t.more) ? (t.more as unknown[]).length : 0,
    said: clip(said, SAID_CHARS),
    now: !truthy(now) ? null : { kind: now!.kind, ...(truthy(now!.text) ? { text: clip(now!.text, STEP_CHARS) } : {}) },
    work: "work" in t ? t.work : null,
    steps: commands.slice(-STEPS).map((c) => ({
      text: clip(c.text, STEP_CHARS),
      running: truthy(c.running),
      error: truthy(c.error),
    })),
    calls: commands.length,
    files,
  };
}

/** One actor's card: its latest turn read (the latest: no turn named; its paths from `cwd`) and made small. What is
 * read is taken as the platform took it from Chat's backend, JSON through and through. */
export async function actor(turns: Turns, group: string, channel: string, cwd: string): Promise<Obj> {
  const got = JSON.parse(JSON.stringify(await turns.files(channel, group, null, cwd || ""))) as Obj;
  return card(got);
}

/** A card for each of `wanted` ([group, channel, cwd]), MAX_ACTORS at most, in their order: each with its gatherer and
 * channel; one that could not be read, with its `error` -- one actor's error is its card's, not the others'. Read
 * AT_ONCE at a time. */
export async function cards(turns: Turns, wanted: [string, string, string][]): Promise<Obj[]> {
  const asked = wanted.slice(0, MAX_ACTORS);
  const out: Obj[] = new Array(asked.length);
  let next = 0;
  const one = async () => {
    for (let i = next++; i < asked.length; i = next++) {
      const [g, c, cwd] = asked[i];
      let got: Obj;
      try {
        got = await actor(turns, g, c, cwd);
      } catch (e) {
        const err = e as Error;
        got = { error: `${err?.name || "Error"}: ${err?.message ?? String(e)}` };
      }
      out[i] = { gatherer: g, channel: c, ...got };
    }
  };
  await Promise.all(Array.from({ length: Math.min(AT_ONCE, asked.length) }, one));
  return out;
}

/** The actors a request names -- [[group, channel, cwd?], ...] -- each as [group, channel, cwd] ("": none): Invalid
 * where one is not so (home.monitor's check, as it was). */
export function wanted(actors: unknown): [string, string, string][] {
  if (!Array.isArray(actors)) throw new Invalid("actors: [[group, channel, cwd?], ...]");
  return actors.map((p) => {
    if (!(
      Array.isArray(p) &&
      (p.length === 2 || p.length === 3) &&
      typeof p[0] === "string" &&
      typeof p[1] === "string" &&
      p[0] &&
      (p.length === 2 || p[2] === null || typeof p[2] === "string")
    ))
      throw new Invalid("actors: [[group, channel, cwd?], ...]");
    return [p[0], p[1], (p.length === 3 ? (p[2] as string | null) : null) || ""];
  });
}
