// A turn's files and commands (Chat's backend's, `chat/<agent>/files`: view/files.ts): fetched on demand and
// kept by the actor and the turn (TanStack Query, a client of Chat's own), as the conversation's turns come on Chat's
// stream (data.ts). The latest turn's are fetched again only once the stream's view says the turns moved on since they
// were (`stampOf`): not at every message of the stream -- the home's, every few seconds while anything runs anywhere, the
// actor's calls -- as they were. An earlier turn's, once: it is over. Kept a while after its actor is shown no more, so
// one shown again is drawn at once.
import { QueryClient } from "@tanstack/react-query";
import { lighthouse } from "../core/features";
import * as prefs from "../core/prefs";
import { key } from "../core/model/keys";
import { stampOf, viewOf } from "./data";
import { whole } from "./earlier";
import type { Source } from "./side/FileView";
import type { Command, FilesData, TurnFile } from "./types";

/** How long files no view reads are kept: an actor shown again a while later is drawn at once from them. */
export const KEPT_MS = 30 * 60_000;

/** Chat's own cache of the files: fresh until Chat says otherwise (from what its stream says), kept KEPT_MS unread. */
export const filesClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: Infinity,
      gcTime: KEPT_MS,
      retry: false, // Chat says a failed load, and the stream's next change loads it again
      refetchOnWindowFocus: false,
      refetchOnReconnect: false,
    },
  },
});

/** Which files: the actor's, its turn's (null: the latest), with paths read from its directory; an earlier turn's by
 * its row too, so the same index of other turns (one taken back since) is not taken for it. */
export interface FilesOf {
  gatherer: string;
  channel: string;
  turn: number | null;
  row?: number | null;
  cwd: string;
}

export const filesKey = (f: FilesOf) =>
  ["files", f.gatherer, f.channel, f.cwd, f.turn ?? "latest", f.turn === null ? null : (f.row ?? null)] as const;

const idOf = (f: FilesOf) => filesKey(f).join("\u0000");

/** A gatherer with no database yet (none before its first call): no turns. */
const NONE: FilesData = { turns: [], turn: null, files: [], commands: [], home: "" };

/** A part of turn `f`'s files and commands (Chat's backend's `chat/<agent>/files?part=`, the agent layer's turn_files):
 * "head" -- the turns (`turns` 0: how many alone), and its commands: the latest 2 by their lines, those before by their
 * kind alone; "lines" -- commands
 * `first` to `last` by their lines; "one" -- command `index` whole; "files" -- its files. */
async function filesPart<T>(f: FilesOf, part: string, more: Record<string, number> = {}): Promise<T | null> {
  const got = await lighthouse.request<T | { error: string }>(
    `chat/${encodeURIComponent(f.channel)}/files`,
    undefined,
    {
      query: { group: f.gatherer, ...(f.turn === null ? {} : { turn: f.turn }), cwd: f.cwd, part, ...more },
    },
  );
  if (!(got && typeof got === "object" && "error" in got)) return got as T;
  if (got.error.startsWith("no database")) return null;
  throw new Error(got.error);
}

/** How much of a command the list holds (the agent layer's `have`): its kind alone, its folded row, or all of it. */
const RANK = { kind: 0, line: 1 } as const;
const rank = (c: Command) => (c.have ? RANK[c.have] : 2);

/** A command as the list sent it, made a Command: what it was not sent left empty, its kind its call's shape. */
function command(c: Record<string, unknown>): Command {
  const out = { text: "", call: null, running: false, error: false, output: "", files: [], ...c } as Command;
  if (c.have === "kind") out.call = { view: { shape: c.shape } };
  return out;
}

function sameProgramCommand(a: Command, b: Command): boolean {
  return a.id === b.id && a.program?.id === b.program?.id && a.program?.n === b.program?.n;
}

/** Keep the child command's details while taking the program's status and count from the latest head. */
function withProgramState(details: Command, head: Command): Command {
  const program = head.program;
  if (!program || !details.program) return details;
  const { of, text, error, running } = program;
  return { ...details, program: { ...details.program, of, text, error, running } };
}

/** Keep more detailed rows for completed commands. A live program can change after one of its children finishes. */
function kept(before: readonly Command[] | null, now: Command[]): Command[] {
  return now.map((c, i) => {
    const o = before?.[i];
    if (!o || rank(o) <= rank(c) || o.running || !sameProgramCommand(o, c)) return c;
    // The first child's whole record contains the program's output, which is only final once the program ends.
    if (!o.have && o.program?.n === 0 && o.program.running && !c.program?.running)
      return withProgramState({ ...o, have: "line" }, c);
    return withProgramState(o, c);
  });
}

/** Where the home folder Chat's backend's paths are shown from (a `~/...`) is kept in this browser. */
const HOME_KEY = "ag-platform-chat-home";
/** The home folder of the last files fetched (their `home`: Chat's backend's machine's), kept: what a conversation drawn
 * before its own files come shows its paths from (ChatMain.tsx) -- as it will once they come, not moved then. "": none
 * fetched yet in this browser. */
export const knownHome = (): string => prefs.text(HOME_KEY) || "";

async function fetchFiles(f: FilesOf): Promise<FilesData> {
  // the turns as well only where the actor's view has not come on its stream: they are its, and drawn from it (data.ts's
  // turnsOf) -- the coordinator's 3.9 MB a second time, else (step 36's 2b); its stamp then the view's as fetched
  const k = key(f.gatherer, f.channel),
    view = viewOf(k);
  const got = await filesPart<FilesData>(f, "head", view ? { turns: 0 } : {});
  if (!got) return NONE;
  if (got.home && got.home !== knownHome()) prefs.setText(HOME_KEY, got.home);
  const was = filesClient.getQueryData<FilesData>(filesKey(f));
  const commands = kept(was && was.turn === got.turn ? was.commands : null, (got.commands || []).map(command));
  stamps.set(idOf(f), got.turns ? null : stampOf(view ? view.turns : []));
  // its latest turns alone: every one by its number, those before as fetched, else stubs (earlier.ts)
  return { ...got, commands, turns: got.turns ? whole(k, got.turns, got.turns_from) : [] };
}

/** By each latest turn's files fetched without the turns (`fetchFiles`): the stamp of the view's they were fetched as
 * of; null, with them (their own). */
const stamps = new Map<string, string | null>();

/** The kept files of `f` with `put` done to their commands, where they are still of turn `turn`. */
function putCommands(f: FilesOf, turn: number | null, put: (cmds: Command[]) => Command[]) {
  filesClient.setQueryData<FilesData>(filesKey(f), (d) =>
    d && d.turn === turn ? { ...d, commands: put(d.commands) } : d,
  );
}

const linesDue = new Map<string, { f: FilesOf; at: Set<number> }>();
const linesAsked = new Set<string>();
/** Command `i` of `f`'s commands wanted by its line (drawn, its kind alone kept): fetched with the others wanted at the
 * same moment, as one run of them. */
export function wantLine(f: FilesOf, i: number) {
  const id = idOf(f),
    one = `${id}\u0000${i}`;
  if (linesAsked.has(one)) return;
  linesAsked.add(one);
  let due = linesDue.get(id);
  if (!due) {
    linesDue.set(id, (due = { f, at: new Set() }));
    queueMicrotask(() => {
      linesDue.delete(id);
      const at = [...due!.at],
        first = Math.min(...at),
        last = Math.max(...at) + 1;
      filesPart<{ commands: Record<string, unknown>[]; first: number; turn: number | null }>(f, "lines", {
        first,
        last,
      })
        .then((got) => {
          if (!got) return;
          putCommands(f, got.turn, (cmds) =>
            cmds.map((c, k) => {
              const n = got.commands[k - got.first];
              if (!n || rank(c) >= RANK.line) return c;
              const detail = command(n);
              return sameProgramCommand(detail, c) ? withProgramState(detail, c) : c;
            }),
          );
        })
        .catch(() => undefined) // (left by their kind: asked for again as they are drawn again)
        .finally(() => at.forEach((k) => linesAsked.delete(`${id}\u0000${k}`)));
    });
  }
  due.at.add(i);
}

const wholeAsked = new Map<string, Promise<void>>();
/** Command `i` of `f`'s commands whole -- its call and its output, the files it touched -- fetched as it is opened. */
export function wantWhole(f: FilesOf, i: number): Promise<void> {
  const one = `${idOf(f)}\u0000${i}`;
  let got = wholeAsked.get(one);
  if (!got) {
    const read = async (retry: boolean): Promise<void> => {
      const r = await filesPart<{ command: Record<string, unknown> | null; index: number; turn: number | null }>(
        f,
        "one",
        { index: i },
      );
      if (!r?.command) return;
      const detail = command(r.command);
      let endedMeanwhile = false;
      putCommands(f, r.turn, (cmds) =>
        cmds.map((c, k) => {
          if (k !== r.index || !sameProgramCommand(detail, c)) return c;
          if (detail.program?.running && !c.program?.running) {
            endedMeanwhile = true;
            return c;
          }
          return withProgramState(detail, c);
        }),
      );
      if (endedMeanwhile && retry) await read(false);
    };
    got = read(true)
      .catch(() => undefined) // (its line kept: asked for again as it is opened again)
      .finally(() => wholeAsked.delete(one));
    wholeAsked.set(one, got);
  }
  return got;
}

/** Turn `f`'s files, without their lines (the list leaves them out of its head): fetched once the panel or its button
 * wants them -- the latest turn's again as its head is (`seq`: filesSeq of what is kept). */
export const fileListKey = (f: FilesOf, seq: number) => [...filesKey(f), "list", f.turn === null ? seq : 0] as const;
export async function fetchFileList(f: FilesOf): Promise<TurnFile[]> {
  const got = await filesPart<{ files: TurnFile[] }>(f, "files");
  return got ? got.files : [];
}

/** By each latest turn's files: the stamp of the turns they are known to be current for -- what the files fetched had,
 * or the view's they were fetched again for. */
const current = new Map<string, string>();
const flying = new Map<string, Promise<FilesData>>(),
  queued = new Map<string, Promise<FilesData>>();

/** Fetched now: one fetch at a time for each, and at most one more after it for all that asked meanwhile -- not one
 * each, which would pile up while one is held up (the browser's connections all taken by streams). */
function fetchNow(f: FilesOf): Promise<FilesData> {
  const id = idOf(f),
    now = flying.get(id);
  if (now) {
    let next = queued.get(id);
    if (!next) {
      next = now
        .catch(() => undefined)
        .then(() => {
          queued.delete(id);
          return fetchNow(f);
        });
      queued.set(id, next);
    }
    return next;
  }
  const got = filesClient
    .fetchQuery({ queryKey: filesKey(f), queryFn: () => fetchFiles(f), staleTime: 0 })
    .then((fetched) => {
      // as kept: the object kept before, if what came is the same (the query's structural sharing)
      const d = filesClient.getQueryData<FilesData>(filesKey(f)) ?? fetched;
      if (f.turn === null) current.set(id, stamps.get(id) ?? stampOf(d.turns));
      return d;
    })
    .finally(() => flying.delete(id));
  flying.set(id, got);
  return got;
}

/**
 * The files of `f`, as kept -- fetched if none are, or if `fresh` (the page not streaming: nothing says when they
 * move on), or (the latest turn's) if the stream's view has turns (`stamp`, data.ts's stampOf) they were not fetched
 * for -- where they are being fetched as that view comes, once those have come, and only if they are not of its turns
 * (2026-12-09: each actor shown fetched them twice, the view coming while the first fetch went: e2e chat-data:24).
 */
export function loadFiles(
  f: FilesOf,
  { fresh = false, stamp }: { fresh?: boolean; stamp?: string } = {},
): Promise<FilesData> {
  const id = idOf(f),
    kept = filesClient.getQueryData<FilesData>(filesKey(f));
  const behind = f.turn === null && stamp !== undefined && current.get(id) !== stamp;
  if (kept && !fresh && !behind) return Promise.resolve(kept);
  const now = flying.get(id);
  if (behind && !fresh && now) return now.catch(() => undefined).then(() => loadFiles(f, { stamp }));
  if (behind) current.set(id, stamp);
  return fetchNow(f);
}

/** The files of `f` as kept; undefined if none are. */
export const keptFiles = (f: FilesOf): FilesData | undefined => filesClient.getQueryData<FilesData>(filesKey(f));

const seqs = new WeakMap<FilesData, number>();
let seq = 0;
/** Which files these are, as a number: the same for the same data -- fetched again unchanged, the query keeps the
 * object it had (its structural sharing) -- so the page's change checks compare it, not what the files hold. */
export function filesSeq(d: FilesData | null): number {
  if (!d) return 0;
  let n = seqs.get(d);
  if (n === undefined) seqs.set(d, (n = ++seq));
  return n;
}

/** One file of a turn's files, whole: each call that touched it with its lines (Chat's backend's `chat/<agent>/file`),
 * which the list leaves out -- fetched as the file is opened (side/FileView.tsx); null where its turn's files no longer
 * hold it. */
export async function fileLines(f: FilesOf, path: string): Promise<Source[] | null> {
  const got = await lighthouse.request<{ sources: Source[] | null } | { error: string }>(
    `chat/${encodeURIComponent(f.channel)}/file`,
    undefined,
    { query: { group: f.gatherer, ...(f.turn === null ? {} : { turn: f.turn }), cwd: f.cwd, path } },
  );
  if ("error" in got) throw new Error(got.error);
  return got.sources;
}
