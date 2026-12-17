// What the History view fetches -- through the page's `lighthouse` alone (Chat's backend's history/* routes, the system
// tier's history.* and agents.*), kept by TanStack Query (core/api/query.ts): an actor's outline (its backend's
// history/outline: its events, light, a page at a time -- all at first, then each time only those after the last
// kept), what the Gatherer's model made of a gatherer's history (its records: the view's host keeps them, host.ts), a
// search's hits (history/search), an opened message's whole text (agents.history; a tool call's input,
// agents.event_parts). Opening the view on an actor asks ag to build its
// history into tasks (an ordinary build, which the actor takes up at its next user message: history.build) once it has
// BUILD_MESSAGES user messages since its last; while a build runs, the outline is looked at again every few seconds,
// its tasks coming in when it is done. A record being made is waited for (history.job, a minute at a time) until its
// model has answered, then its answer is put in it and kept -- by whichever page shows it, if not the one that asked.
import { failed, type Event, type Failed, type History, type Outline as Got, type Search } from "../core/api/types";
import { queryClient } from "../core/api/query";
import { lighthouse } from "../core/features";
import { full } from "@lighthouse/ui/format";
import { str, wordless } from "../core/model/items";
import { key, parse } from "../core/model/keys";
import { create } from "zustand";
import { histHost, type Rec } from "./host";
import { memories } from "./kinds";
import type { Outline, OutlineEvent } from "./tree";

export type { Rec };

/** the pages of its backend's OUTLINE_ITEMS loaded at once */
const PAGES = 10;
/** ag builds an actor's tasks once it has this many user messages since its last build */
export const BUILD_MESSAGES = 10;

/** the seconds one history.job waits for a record's job to end (its most), before it is asked again */
const JOB_WAIT = 60;
/** after the connection goes, a record's job asked again so long after (ms) */
const AGAIN_MS = 2000;

/** What a call failed with: its message, said. */
const why = (err: unknown) => (err as Error).message;

/** The actor the view last asked a build for, since it was opened (null: none yet); what the last ask answered. */
export const useAsked = create<{
  /** the actors whose histories were asked to be built since their view was opened */
  asked: ReadonlySet<string>;
  /** how each actor's last ask went */
  built: Readonly<Record<string, { started?: boolean; running?: boolean; failed?: string }>>;
}>()(() => ({ asked: new Set<string>(), built: {} }));
export const outlineKey = (actor: string) => ["outline", actor] as const;
export const outlineOf = (actor: string | null): Outline | null =>
  actor ? (queryClient.getQueryData<Outline>(outlineKey(actor)) ?? null) : null;
const setOutline = (h: Outline) => queryClient.setQueryData(outlineKey(h.key), h);

let loading: Promise<void> = Promise.resolve();

/** `actor`'s outline loaded: what came since the last row kept (all of it, at first). One load at a time. */
export function loadOutline(actor: string | null): Promise<void> {
  const load = () => loadNow(actor);
  loading = loading.then(load, load);
  return loading;
}

async function loadNow(actor: string | null): Promise<void> {
  if (!actor || window.AG_SNAPSHOT) return;
  const { group: g, id: c } = parse(actor);
  let h: Outline = outlineOf(actor) ?? {
    key: actor,
    gatherer: g,
    channel: c,
    events: [],
    tasks: [],
    builds: {},
    last: 0,
    more: false,
    error: "",
    loaded: false,
  };
  for (let page = 0; page < PAGES; page++) {
    let got: Got | Failed;
    try {
      got = (await lighthouse.request("history/outline", undefined, {
        query: { group: g, channel: c, after: h.last },
      })) as Got | Failed;
    } catch (err) {
      got = { error: `Not loaded: ${why(err)}` };
    }
    if (failed(got)) {
      h = { ...h, error: got.error };
      break;
    }
    const fresh = got.events.filter((e) => e.row_id > h.last);
    h = {
      ...h,
      error: "",
      tasks: got.tasks,
      builds: got.builds || {},
      more: got.more,
      events: fresh.length ? [...h.events, ...fresh] : h.events,
      last: fresh.length ? fresh[fresh.length - 1].row_id : h.last,
    };
    if (!got.more) break;
  }
  setOutline({ ...h, loaded: true }); // what the actor had when opened is in: tasks after it came in later
  await loadExtracts(g, false); // another page's, too
  if (histHost().shown() && !useAsked.getState().asked.has(actor)) {
    useAsked.setState({ asked: new Set([...useAsked.getState().asked, actor]) });
    void askBuild(actor); // not waited on: it loads the outline again itself, after this load
  }
  if (outlineOf(actor)?.builds[c]?.status === "running") pollBuild(actor);
}

/** Its history built into tasks, if due; asked once each time the view is opened on it. */
async function askBuild(actor: string) {
  const h = outlineOf(actor),
    b = h?.builds[h.channel];
  if (!h || !b || b.status === "running" || b.since < BUILD_MESSAGES) return;
  setOutline({ ...h, builds: { ...h.builds, [h.channel]: { ...b, status: "running" } } }); // not asked again before the
  let got: { started?: boolean; running?: boolean; failed?: string }; //                          outline says how it went
  try {
    got = (await lighthouse.system.history.build(h.channel, { group: h.gatherer })) as typeof got;
  } catch (err) {
    got = { failed: why(err) };
  }
  useAsked.setState({ built: { ...useAsked.getState().built, [key(h.gatherer, h.channel)]: got } });
  if (got.started || got.running) {
    await loadOutline(actor);
    pollBuild(actor);
  }
}

let buildTimer: ReturnType<typeof setTimeout> | undefined;
function pollBuild(actor: string) {
  clearTimeout(buildTimer);
  buildTimer = setTimeout(() => {
    if (!histHost().shown() || histHost().paused()) return;
    void loadOutline(actor);
  }, 3000);
}

export const extractsKey = (gatherer: string) => ["extracts", gatherer] as const;

/** The gatherer's records loaded, newest first (its host's) -- unless kept from the last 10 s (`fresh` false); each
 * still being made waited for (finish). */
export async function loadExtracts(gatherer: string, fresh = true): Promise<void> {
  try {
    await queryClient.fetchQuery({
      queryKey: extractsKey(gatherer),
      queryFn: () => histHost().records.list(gatherer),
      staleTime: fresh ? 0 : 10_000,
    });
  } catch {
    /* kept as it was */
  }
  for (const r of recsOf(gatherer)) if (r.status === "running") void finish(r);
}

/** The gatherer's records as kept here. */
export const recsOf = (gatherer: string): Rec[] => queryClient.getQueryData<Rec[]>(extractsKey(gatherer)) || [];

/** The records kept for `gatherer` changed here (one made, finished or deleted), before its host says so. */
export const setExtracts = (gatherer: string, change: (list: Rec[]) => Rec[]) =>
  queryClient.setQueryData<Rec[]>(extractsKey(gatherer), (list) => change(list || []));

/** A record's job as history.job tells it. */
interface Job {
  running: boolean;
  model?: string;
  output?: string;
  error?: string;
}

const finishing = new Set<string>();

/** Record `rec`, being made: its job waited for (history.job, JOB_WAIT seconds at a time; asked again AGAIN_MS after the
 * connection goes) until it is over, then the model's answer put in it -- memories checked -- and kept, unless it was
 * deleted meanwhile (here, or by its host). A job no longer known (the platform restarted, or it was let go long ago)
 * fails it, saying so. Once at a time for a record, in this page. */
export async function finish(rec: Rec): Promise<void> {
  if (finishing.has(rec.id)) return;
  finishing.add(rec.id);
  const here = () => recsOf(rec.gatherer).some((r) => r.id === rec.id);
  try {
    let job: Job;
    for (;;) {
      try {
        job = (await lighthouse.system.history.job(rec.id, { wait: JOB_WAIT })) as unknown as Job;
      } catch (err) {
        if ((err as { kind?: string }).kind !== "gone") {
          job = { running: false, error: why(err) }; // the job let go before its end was read
          break;
        }
        await new Promise((r) => setTimeout(r, AGAIN_MS));
        if (!here()) return;
        continue;
      }
      if (!job.running || !here()) break;
    }
    if (!here()) return;
    let next: Rec = { ...rec, model: job.model || "", output: job.output || "", error: job.error || "" };
    if (next.kind === "memory" && !next.error)
      try {
        next = { ...next, memories: memories(next.output) };
      } catch (err) {
        next = { ...next, error: why(err) };
      }
    next = { ...next, status: next.error ? "failed" : "done", finished: Date.now() / 1000 };
    const { records } = histHost();
    if (!(await records.get(rec.id))) {
      setExtracts(rec.gatherer, (list) => list.filter((r) => r.id !== rec.id)); // deleted meanwhile, elsewhere
      return;
    }
    const kept = await records.save(next);
    setExtracts(rec.gatherer, (list) => list.map((r) => (r.id === rec.id ? kept : r)));
  } catch {
    /* not kept now: the next load of the records waits for it again */
  } finally {
    finishing.delete(rec.id);
  }
}

/** A tool call opened, as its input reads: its tool, then its command (a shell's), else its fields one by one. */
export function callInput(p: { name?: string | null; input?: unknown }): string {
  const inp = p.input;
  if (!inp || typeof inp !== "object") return [p.name, str(inp)].filter(Boolean).join("\n\n");
  const o = inp as Record<string, unknown>;
  const cmd = typeof o.command === "string" ? o.command : Array.isArray(o.command) ? o.command.join(" ") : null;
  const rest = Object.entries(o).filter(([k]) => k !== "description" && (cmd === null || k !== "command"));
  return [
    p.name,
    ...(cmd !== null ? [cmd] : []),
    ...rest.map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v, null, 1)}`),
  ].join("\n\n");
}

export const fullTextKey = (gatherer: string, e: OutlineEvent) =>
  ["event-text", gatherer, e.channel, e.row_id] as const;

/** An event's whole text, as an opened message shows it: a tool call's input, else its words (cut, and said so). */
export async function fetchFullText(gatherer: string, e: OutlineEvent): Promise<string> {
  try {
    if (e.type === "tool_call") {
      const got = (await lighthouse.system.agents.eventParts(e.row_id, { group: gatherer })) as unknown as
        Event | Failed;
      return (
        (failed(got) ? [] : got.parts)
          .filter((p) => p.kind === "call")
          .map(callInput)
          .join("\n\n") || "(no input)"
      );
    }
    const got = (await lighthouse.system.agents.history(e.channel, e.row_id, {
      last: e.row_id,
      group: gatherer,
    })) as unknown as History | Failed;
    const it = failed(got) ? undefined : got.items[0];
    return it
      ? (it.text || `(${wordless(it)})`) + (it.clipped ? `\n… ${full(it.clipped)} more characters not shown` : "")
      : "(not found)";
  } catch (err) {
    return `Not loaded: ${why(err)}`;
  }
}

/** What a search of the actor's history found: each matching row's snippet, and whether there were more. */
export interface Hits {
  hits: Map<number, string>;
  more: boolean;
}

export async function fetchHits(h: Pick<Outline, "gatherer" | "channel">, q: string): Promise<Hits> {
  let got: Search | Failed;
  try {
    got = (await lighthouse.request("history/search", undefined, {
      query: { group: h.gatherer, channel: h.channel, q },
    })) as Search | Failed;
  } catch {
    got = { hits: [], more: false };
  }
  return failed(got)
    ? { hits: new Map(), more: false }
    : { hits: new Map(got.hits.map((x) => [x.row_id, x.snippet])), more: got.more };
}
