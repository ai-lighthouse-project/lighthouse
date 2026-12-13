// Picked history as one Markdown transcript (DESIGN.md "Step 19b", phase 3b: the agent layer's history.py's `render`,
// moved here): what the History view exports, and gives the group's model. Of the view's general reads -- the picked
// events whole, in parts, with each agent's working directory and user messages (agents.picked_events), and each
// agent's tasks (agents.tasks) -- each agent's events under its heading, and in it each task's (as ag segmented the
// history, where it has) and each turn's -- a user message and all that answered it, numbered as in the whole history
// -- each event's parts clipped as `clip` says (CLIP; null: whole).
//
//   render(picked, tasks, clip)   {text, about: {messages, turns, channels, dirs, tokens}}
//   cut(text, n)                  `text` at most n characters, its middle left out
//
// Written as Python wrote it (py.ts): the same text, character for character.
import { dumps, length, slice, str, strip, thousands, truthy } from "./py.ts";

/** What each part's kind keeps, rendered for the model: a message's words, a tool's input, its output, the agent's
 * thinking, a note (the harness's system text, ag's notices) -- each cut in the middle past it. TIGHT when the history
 * is too long for one call that way; null keeps all. */
export type Clip = { text: number; input: number; output: number; thinking: number; note: number };
export const CLIP: Clip = { text: 12000, input: 1500, output: 2000, thinking: 1000, note: 400 };
export const TIGHT: Clip = { text: 6000, input: 400, output: 400, thinking: 0, note: 150 };

export type Part = Record<string, unknown> & { kind: string };
/** An event as agents.picked_events gives it. */
export interface PickedEvent {
  row_id: number;
  channel: string;
  type: string | null;
  tokens: number | null;
  at: number | null;
  parts: Part[];
}
export interface Picked {
  rows: [number, number][];
  events: PickedEvent[];
  agents: Record<string, { cwd: string | null; user_messages: number[] }>;
}
/** A task, as agents.tasks gives it. */
export interface Task {
  channel: string;
  index: number;
  name: string;
  description: string | null;
  first_row: number;
  last_row: number;
  tokens: number | null;
}
export interface About {
  messages: number;
  turns: number;
  channels: string[];
  dirs: string[];
  tokens: number;
}

/** `text` at most `n` characters (code points), its middle left out (null: all of it). */
export function cut(text: string, n: number | null): string {
  if (n === null) return text;
  const size = length(text);
  if (size <= n) return text;
  if (n <= 0) return "";
  const head = Math.floor((n * 3) / 4);
  return `${slice(text, 0, head)}\n… [${thousands(size - n)} characters left out] …\n${slice(text, size - (n - head))}`;
}

/** `text` as a code block, its fence longer than any run of backticks in it. */
export function fenced(text: string): string {
  const run = Math.max(0, ...(text.match(/`+/g) || []).map((m) => m.length));
  const fence = "`".repeat(Math.max(3, run + 1));
  return `${fence}\n${text}\n${fence}`;
}

const isDict = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** A tool's input as words: a shell's command, a string as it is, anything else as JSON. */
function input(value: unknown, n: number | null): string {
  const words =
    isDict(value) && typeof value.command === "string"
      ? value.command
      : typeof value === "string"
        ? value
        : dumps(value);
  return cut(words, n);
}

const text = (v: unknown) => (truthy(v) ? str(v) : "");

/** One part, as the transcript has it ("" for none). */
export function part(p: Part, clip: Clip | null): string {
  const n = (k: keyof Clip) => (clip === null ? null : clip[k]);
  const kind = p.kind;
  if (kind === "text" && (p.role === "user" || p.role === "assistant"))
    return `**${p.role === "user" ? "User" : "Assistant"}:**\n\n${cut(str(p.text), n("text"))}`;
  if (kind === "call") return `**Tool call** \`${str(p.name || "tool")}\`:\n\n${fenced(input(p.input, n("input")))}`;
  if (kind === "result") {
    const out = cut(text(p.text), n("output"));
    return `**Tool output${truthy(p.error) ? " (error)" : ""}:**\n\n${strip(out) ? fenced(out) : "(none)"}`;
  }
  if (kind === "progress") {
    const out = cut(text(p.text), n("output")); // (a call still running: what it printed so far)
    return strip(out) ? `**Tool output so far:**\n\n${fenced(out)}` : "";
  }
  if (kind === "thinking") {
    const words = cut(strip(text(p.text)), n("thinking"));
    return words ? `*Thinking:* ${words}` : "";
  }
  const words = cut(strip(text(p.text)), n("note")); // a note, or the harness's system text
  return words ? `> [${str(p.name || "system")}] ` + words.split("\n").join("\n> ") : "";
}

/** How many of `sorted`'s rows are at or before `row`. */
function upTo(sorted: number[], row: number): number {
  let lo = 0,
    hi = sorted.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (sorted[mid] <= row) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/** "%Y-%m-%d %H:%M UTC" of a time in seconds. */
function utc(seconds: number): string {
  return new Date(seconds * 1000).toISOString().slice(0, 16).replace("T", " ") + " UTC";
}

/** The picked events as one Markdown transcript (module doc), with what it holds. `tasks`: each agent's. */
export function render(
  picked: Picked,
  tasks: Record<string, Task[]>,
  clip: Clip | null = CLIP,
): { text: string; about: About } {
  const order = new Map<string, number>(); // each agent where its first picked event is
  for (const r of picked.events) if (!order.has(r.channel)) order.set(r.channel, order.size);
  const events = [...picked.events].sort(
    (a, b) => order.get(a.channel)! - order.get(b.channel)! || a.row_id - b.row_id,
  );
  const cwd = (ch: string) => picked.agents[ch]?.cwd ?? null;
  const out: string[] = [];
  const turns = new Set<string>();
  let now: { ch: string | null; task: Task | null; turn: number | null } = { ch: null, task: null, turn: null };
  for (const r of events) {
    const ch = r.channel;
    if (ch !== now.ch) {
      now = { ch, task: null, turn: null };
      out.push(`# Session ${str(ch)}` + (truthy(cwd(ch)) ? ` (in ${str(cwd(ch))})` : ""));
    }
    const ts = tasks[ch] || [];
    const task = ts.find((t, i) => t.first_row <= r.row_id && (r.row_id <= t.last_row || i === ts.length - 1)) ?? null;
    if (task !== null && task !== now.task) {
      now.task = task;
      out.push(
        `## Task ${task.index + 1}: ${str(task.name)}` +
          (truthy(task.description) ? `\n\n${str(task.description)}` : ""),
      );
    }
    const n = upTo(picked.agents[ch]?.user_messages || [], r.row_id); // the turn: user messages up to here
    if (n !== now.turn) {
      now.turn = n;
      turns.add(`${ch}\u0000${n}`);
      const when = truthy(r.at) ? utc(Number(r.at)) : "";
      out.push(n ? `### Turn ${n}` + (when ? ` (${when})` : "") : "### Before the first message");
    }
    for (const p of r.parts) {
      const w = part(p, clip);
      if (w) out.push(w);
    }
  }
  const channels = [...order.keys()];
  const about: About = {
    messages: events.length,
    turns: turns.size,
    channels,
    dirs: [...new Set(channels.filter((ch) => truthy(cwd(ch))).map((ch) => cwd(ch) as string))],
    tokens: events.reduce((sum, r) => sum + (r.tokens || 0), 0),
  };
  return { text: out.join("\n\n") + "\n", about };
}
