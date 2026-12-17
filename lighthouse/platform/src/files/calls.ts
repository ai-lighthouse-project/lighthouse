// The files' calls (apps/calls.py's docs.*, app_docs.py's HostDocs): what an app reads of a folder's files for its
// panel, what the actors changed of them, and the edit guard's answer. Only an app whose manifest asks `docs` is given
// the docs.* (the gate's check; here again, as Python's `_docs` did). Every refusal an AppError: a file's (a
// FileRefused), an OS error's and the agent service's 400 in their own words; an actor's changes, Chat's backend's
// (what makes an agent's turns), 502 where it could not be asked.
//
// A file's live document -- each panel an editor of it, the file on disk one more, an actor's change merged in or
// proposed -- is the editor app's own (lighthouse-fileedit's, in its backend), no longer the platform's: docs.open, edit,
// aware, hold, state, save, clear_zone, settle, view and put stay in the contract (protocol 1.x keeps every call) and
// are refused here, 410, saying so. Removed at 2.0.
//
//   docs.listing {dir, root, since?}    the folder's entries (listing.ts)
//   docs.about {path, root}             what the file is (file_kinds.ts's `about`)
//   docs.create {path, root, folder?}   a new empty file, or folder
//   docs.files {dir, root}              Go to file's list (git's, a job of the home's supervisor: needs.jobs)
//   docs.changes {channel, path, since, cwd?}   what the actor changed of the file since then: Chat's backend's
//   docs.writers {dirs, since}          who changed each entry of the folders (AgentAPI's `writers`)
//   docs.branches, docs.approve, docs.decide   agent branches were removed (they stay in protocol 1.x): none, refused
//   edits.check {path, caller}          (1.6) whether `caller`, an agent of the instance's group, may change `path` now:
//                                       why not, or null -- the edit guard its own edit tools are held to
//                                       (/api/apps/guard's rule: an app it is attached to that asks `edit_guard`),
//                                       asked by an app before it writes for an agent (an executor: step 23)
import { AppError, type Answer, type CallContext } from "../interfaces/dispatch.ts";
import type { AgentCalls } from "../interfaces/services.ts";
import { callerAgent } from "../interfaces/apps.ts";
import { withAgent } from "../shared/agent_named.ts";
import type { DocsNeeds } from "../interfaces/files.ts";
import type { DocsOp } from "../interfaces/http.ts";
import { about } from "./file_kinds.ts";
import { listing, withWriters, type Entries } from "./listing.ts";
import { thereOf } from "./there.ts";
import { FileError, FileRefused } from "./paths.ts";
import { create, fileList, MAX_BYTES } from "./reads.ts";

type Row = Record<string, unknown>;

/** The app whose backend makes an agent's turns (chat_turns.py's CHAT). */
export const CHAT = "chat";

/** Python's `str(v)` of a query's value: a number as Python writes it, a whole one without ".0" as JSON had it. */
const str = (v: unknown): string => (typeof v === "string" ? v : JSON.stringify(v));

/** urllib.parse.quote(text, safe=""). */
function quote(text: string): string {
  return encodeURIComponent(text).replace(/[!'()*]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`);
}

/** An answer's errors as HostDocs's `_call` says them: a file refused, an OS error, the agent service's -- 400 in their own
 * words. */
function refused(err: unknown): unknown {
  if (err instanceof AppError) return err;
  const e = err as Error & { kind?: unknown };
  if (err instanceof FileRefused || err instanceof FileError) return new AppError(e.message, 400);
  if (e && (e.name === "RpcError" || e.name === "Refused") && typeof e.kind === "string")
    return new AppError(e.message, 400);
  return err;
}

/** GET Chat's backend's `path` with `query` (null values left out): its JSON answer, or {error: why} (chat_turns.py's
 * `ask`). */
export async function askChat(needs: DocsNeeds, path: string, query: Record<string, unknown>): Promise<unknown> {
  let r;
  try {
    const q: Record<string, string> = {};
    for (const [k, v] of Object.entries(query)) if (v !== null && v !== undefined) q[k] = str(v);
    r = await needs.request(CHAT, "GET", path, q);
  } catch (err) {
    return { error: `${CHAT}: ${(err as Error)?.message ?? String(err)}` }; // an app's failure is said, not raised
  }
  let got: unknown;
  try {
    got = JSON.parse(r.body.toString("utf8") || "null");
  } catch {
    got = null;
  }
  if (r.status >= 400) {
    const why =
      got && typeof got === "object" && !Array.isArray(got)
        ? (got as Record<string, unknown>).message || (got as Record<string, unknown>).error
        : r.body.toString("utf8");
    return { error: `${CHAT}: ${why || r.status}` };
  }
  return got && typeof got === "object" && !Array.isArray(got) ? got : { error: `${CHAT}: not an answer` };
}

/** What the actor changed of the file since `since` (Chat's backend's chat/<C>/changes: chat_turns.py's `changes`). */
export function changesOf(
  needs: DocsNeeds,
  group: string,
  channel: string,
  file: string,
  since: unknown,
  cwd: unknown,
): Promise<unknown> {
  return askChat(needs, `chat/${quote(channel)}/changes`, { group, path: file, since, cwd: cwd || "" });
}

/** docs.approve, docs.decide: agent branches were removed, and stay in protocol 1.x (definition.py). */
const noBranch: Answer = () => {
  throw new AppError("no agent works on a branch of its own: agent branches were removed", 404);
};

/** A file's live document's calls: the editor app's own now (module doc), in protocol 1.x until 2.0. */
export const LIVE_CALLS = [
  "docs.open",
  "docs.edit",
  "docs.aware",
  "docs.hold",
  "docs.state",
  "docs.save",
  "docs.clear_zone",
  "docs.settle",
  "docs.view",
  "docs.put",
] as const;

const notHere: Answer = () => {
  throw new AppError(
    "a file's live document is its editor app's own (lighthouse-fileedit 0.2): the platform keeps none -- update the app",
    410,
  );
};

const onlyError = (got: unknown): got is { error: unknown } =>
  !!got && typeof got === "object" && !Array.isArray(got) && Object.keys(got).length === 1 && "error" in got;

/** The gate's answers of docs.* (module doc). */
export function answers(needs: DocsNeeds, agents: AgentCalls | null, now: () => number): Record<string, Answer> {
  /** The app may use the files' calls: its manifest asks them (checked already: a host's own check too). */
  const use = (c: CallContext): void => {
    if (!c.who.manifest.capabilities?.docs)
      throw new AppError(`${c.who.name} does not ask for the host's shared files (capabilities.docs)`, 403);
  };
  const wrap =
    (f: (c: CallContext, a: Record<string, unknown>) => unknown): Answer =>
    async (c, a) => {
      try {
        return await f(c, a);
      } catch (err) {
        throw refused(err);
      }
    };
  const s = (v: unknown): string => v as string;
  /** (32.4c) Op `op` of an instance on another machine, asked there (files/there.ts) -- never read here. */
  const ask = (there: { machine: string; top: string }, op: DocsOp, a: Record<string, unknown>): Promise<unknown> => {
    if (!needs.there) throw new AppError(`this platform reaches no other machine's files (${there.machine})`, 503);
    return needs.there(there.machine, op, a, there.top);
  };
  /** The same, for the call's instance where it is on another machine; null: the home's, read here. */
  const at = (c: CallContext, op: DocsOp, a: Record<string, unknown>): Promise<unknown> | null => {
    const there = thereOf(c.instance);
    return there ? ask(there, op, a) : null;
  };
  return {
    "docs.listing": wrap(async (c, a) => {
      use(c);
      const since = (a.since as number | undefined) ?? null;
      const there = thereOf(c.instance);
      if (!there) return listing(s(a.dir), s(a.root), since, agents, now);
      const got = (await ask(there, "listing", a)) as Entries; // (its entries there; their writers added here)
      if (!got || !Array.isArray(got.entries))
        throw new AppError(`docs.listing: ${there.machine} answered no entries`, 502);
      return withWriters(s(a.dir), got, since, agents, now);
    }),
    "docs.about": wrap((c, a) => (use(c), at(c, "about", a) ?? about(s(a.path), s(a.root), MAX_BYTES))),
    "docs.create": wrap((c, a) => (use(c), at(c, "create", a) ?? create(s(a.path), s(a.root), !!a.folder))),
    "docs.files": wrap((c, a) => (use(c), at(c, "files", a) ?? fileList(s(a.dir), s(a.root), needs.jobs))),
    ...Object.fromEntries(LIVE_CALLS.map((name) => [name, notHere])),
    "docs.branches": () => [], // agent branches were removed: none (definition.py)
    "docs.approve": noBranch,
    "docs.decide": noBranch,
    "docs.changes": wrap(async (c, a) => {
      use(c);
      const got = await changesOf(
        needs,
        (c.instance as { gatherer: string }).gatherer,
        s(a.channel),
        s(a.path),
        a.since,
        a.cwd,
      );
      if (onlyError(got)) throw new AppError(String(got.error), 502);
      return got;
    }),
    "docs.writers": wrap(async (c, a) => {
      use(c);
      if (!agents) throw new AppError("this platform reaches no agents", 404);
      const got = (await agents.call("writers", { directories: a.dirs, since: a.since })) as Record<string, unknown>;
      const each = (ws: unknown) => (Array.isArray(ws) ? (ws as Row[]).map(withAgent) : ws);
      return got && typeof got === "object"
        ? Object.fromEntries(Object.entries(got).map(([rel, ws]) => [rel, each(ws)]))
        : got;
    }),
    "edits.check": wrap(async (c, a) => {
      const caller = a.caller && typeof a.caller === "object" && !Array.isArray(a.caller) ? (a.caller as Row) : {};
      const group = c.instance ? c.instance.gatherer : "";
      let channel: string;
      try {
        channel = callerAgent(caller) ?? ""; // (1.25: `agent`, or `channel` as before)
      } catch (err) {
        throw new AppError(`edits.check: ${(err as Error).message}`, 400, "invalid");
      }
      if (!channel || !group) return null; // (the user's own change, from a panel: no agent's guard holds it)
      if (typeof caller.gatherer === "string" && caller.gatherer && caller.gatherer !== group)
        throw new AppError(`${channel}: an agent of ${caller.gatherer}, not of this instance's group`, 403);
      try {
        return (await needs.guard(group, channel, s(a.path))) ?? null;
      } catch {
        return null; // (as /api/apps/guard: a guard that fails to say lets the change be)
      }
    }),
  };
}
