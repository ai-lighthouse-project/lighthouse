// The History view's layout of a group's history (DESIGN.md "Step 19b", phase 3b: the agent layer's history.py, moved
// here -- the agent layer gives general facts of a group's events, laid out by no one there): each answered to Chat's
// panel (backend.ts's routes), made of the system tier's general reads (agents.group_events, tasks, find,
// picked_events, stored_events) -- and what the group's model is given (history.complete: the prompt made here).
//
//   outline(group, channel, after)      the events after row `after` (the agent's alone, with one), light, at most
//                                       OUTLINE_ITEMS (`more`: there are others), with every task ag made of them and
//                                       each agent's latest build: {events, tasks, builds, more}, or {error}
//   search(group, channel, q)           the events whose words hold `q`, any case, oldest first, at most SEARCH_HITS:
//                                       {hits: [{row_id, snippet}], more} -- each hit's words around its match, a
//                                       call's JSON escapes as spaces, its spaces one
//   exported(group, rows, format, now)  the picked rows as a file to save: {name, text} -- the transcript whole ("md")
//                                       or the events as stored ("json")
//   complete(group, rows, instruction, request, purpose)
//                                       the group's model asked, in the background, for what `instruction` says of the
//                                       picked rows, `request` before them: the job as it is given, with what its model
//                                       is given ({id, gatherer, purpose, rows, messages, turns, channels, dirs, tokens,
//                                       prompt_tokens, running, model, output, error, finished}). Refused when the
//                                       transcript is too long for one call, even clipped tightly (TIGHT)
import { Invalid, Refused } from "@lighthouse/app";
import type { JSONObject, SystemAgents, SystemHistory } from "@lighthouse/app/system";
import { dumps, length, thousands, words as pyWords } from "./py.ts";
import { CLIP, render, TIGHT, type Picked, type Task } from "./render.ts";

export const PREVIEW = 300; // the characters of an event's words the outline carries
export const OUTLINE_ITEMS = 5000; // the most events `outline` returns at once
export const SEARCH_HITS = 2000; // the most events `search` returns
export const SNIPPET = 90; // the characters `search` keeps on either side of a match
/** The longest transcript one call is given (about 125K tokens): a longer pick is refused. */
export const PROMPT_CHARS = 500_000;

/** The system tier's reads and calls this makes (system.of(lighthouse)'s; a test's own). */
export type Agents = Pick<SystemAgents, "groupEvents" | "tasks" | "find" | "pickedEvents" | "storedEvents">;
export type Jobs = Pick<SystemHistory, "complete">;

const failedWith = (got: JSONObject) => typeof got.error === "string";

export async function outline(
  agents: Agents,
  group: string,
  channel: string | null,
  after: number,
): Promise<JSONObject> {
  const which = { group, ...(channel !== null ? { channel } : {}) };
  const [events, made] = await Promise.all([
    agents.groupEvents({ ...which, after, limit: OUTLINE_ITEMS, preview: PREVIEW }),
    agents.tasks(which),
  ]);
  if (failedWith(events)) return events;
  return { events: events.events, tasks: made.tasks, builds: made.builds, more: events.more };
}

/** A hit's words as the list shows them: a call's JSON escapes as spaces, its runs of spaces one, "…" where its words
 * go on. */
function snippet(hit: { text: string; before: boolean; after: boolean }): string {
  const near = hit.text.split("\\n").join(" ").split("\\t").join(" ");
  return (hit.before ? "…" : "") + pyWords(near) + (hit.after ? "…" : "");
}
export async function search(agents: Agents, group: string, channel: string | null, q: string): Promise<JSONObject> {
  const got = await agents.find(q, {
    group,
    ...(channel !== null ? { channel } : {}),
    around: SNIPPET,
    limit: SEARCH_HITS,
  });
  if (failedWith(got)) return got;
  const hits = got.hits as unknown as { row_id: number; text: string; before: boolean; after: boolean }[];
  return { hits: hits.map((h) => ({ row_id: h.row_id, snippet: snippet(h) })), more: got.more };
}

/** The picked rows' transcript, as `clip` cuts it: the view's reads of them, and each of their agents' tasks. */
async function transcript(agents: Agents, group: string, rows: unknown[]) {
  const picked = (await agents.pickedEvents(rows, { group })) as unknown as Picked;
  const channels = [...new Set(picked.events.map((e) => e.channel))];
  const tasks: Record<string, Task[]> = {};
  await Promise.all(
    channels.map(async (ch) => {
      tasks[ch] = ((await agents.tasks({ group, channel: ch })).tasks || []) as unknown as Task[];
    }),
  );
  return { picked, made: (clip: typeof CLIP | null) => render(picked, tasks, clip) };
}

const pad = (n: number) => String(n).padStart(2, "0");
/** "%Y%m%d-%H%M" of a time, here (the platform's own clock and zone). */
const stamp = (t: Date) =>
  `${t.getFullYear()}${pad(t.getMonth() + 1)}${pad(t.getDate())}-${pad(t.getHours())}${pad(t.getMinutes())}`;

export async function exported(
  agents: Agents,
  group: string,
  rows: unknown[],
  format: string,
  now: Date = new Date(),
): Promise<{ name: string; text: string }> {
  if (format === "json") {
    const events = (await agents.storedEvents(rows, { group })).events;
    return { name: `history-${group}-${stamp(now)}.json`, text: dumps({ gatherer: group, events }) };
  }
  if (format !== "md") throw new Invalid("a format of md or json");
  const { made } = await transcript(agents, group, rows);
  return { name: `history-${group}-${stamp(now)}.md`, text: made(null).text };
}

export async function complete(
  agents: Agents,
  jobs: Jobs,
  group: string,
  rows: unknown[],
  instruction: string,
  request: string,
  purpose: string,
): Promise<JSONObject> {
  const { picked, made } = await transcript(agents, group, rows);
  let { text, about } = made(CLIP);
  if (length(text) > PROMPT_CHARS) ({ text, about } = made(TIGHT));
  if (length(text) > PROMPT_CHARS)
    throw new Refused(
      `too much history for one call: about ${thousands(Math.floor(length(text) / 4))} tokens with tool output ` +
        `shortened, over the ${thousands(PROMPT_CHARS / 4)} limit. Pick less.`,
    );
  const prompt = (request ? `${request}\n\n` : "") + `# The history\n\n${text}`;
  const job = await jobs.complete(prompt, instruction, {
    purpose,
    group,
    ...(about.channels.length === 1 ? { channel: about.channels[0] } : {}),
  });
  return {
    id: job.id,
    gatherer: group,
    purpose,
    rows: picked.rows,
    ...about,
    prompt_tokens: job.prompt_tokens,
    running: job.running,
    model: job.model,
    output: job.output,
    error: job.error,
    finished: job.finished,
  } as unknown as JSONObject;
}
