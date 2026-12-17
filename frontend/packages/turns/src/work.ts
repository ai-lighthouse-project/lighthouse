// What an agent at work is doing, for its avatar to act out: the kind of call it is making (`doing`: the agent layer's
// lighthouse/agents/knowledge/history/work.py until step 22.4c, ported) and how its calls ended (`summary`, `ok`).
//
// A call's kind is read from what its harness's rules say it does (the part's `action`, and its view's `shape`), or for
// a shell command from the programs it runs (shell.ts reads them):
//
//     read     reading files, listing them, looking at git's history, querying a database
//     search   grep, find, glob, the web
//     edit     an edit tool; a shell command that only writes files (sed -i, cat > f, mv, a Python script that
//              replaces strings in a file: the files a command says it changes are the agent layer's reading of it, a
//              part's `writes`); git's commands that change the working tree
//     test     a test runner (unittest, pytest, jest, go test, ...)
//     run      any other program: a script, a server, an install
//     ship     a commit, a push, a pull request opened or merged, a page published
//     wait     sleep, a loop that polls, a background task watched
//     team     a subagent, a workflow
//
// A shell command that runs several is the first of these it does: test, ship, run, edit, wait, search, read
// (`grep x f | head` searches; `sed -i ... && python -m unittest` tests).
import { simpleCommands, SPACE, WORD } from "./shell.ts";
import type { Event, Part, Source } from "./types.ts";

/** What a test run's output says when some failed: unittest's, pytest's, jest's, go's, cargo's (work.py's). */
export const TESTS_FAILED =
  /^FAILED\b|\bFAILED \(|\b[1-9]\d* (?:failed|errors?)\b|^FAIL\b|^--- FAIL|^not ok\b|test result: FAILED/m;

/** The kinds of a shell command's programs, most first: what a command of several is. */
const KINDS = ["test", "ship", "run", "edit", "wait", "search", "read"];
/** A tool call's kind by what it does (its `action`, harness_kit's Action); a shell command's, by what it runs. */
const ACTIONS = new Map([
  ["read", "read"],
  ["skill", "read"],
  ["search", "search"],
  ["web", "search"],
  ["edit", "edit"],
  ["ask", "wait"],
  ["task", "wait"],
  ["delegate", "team"],
  ["publish", "ship"],
]);
const START = `(?<![${WORD}])`; // Python's \b before a word, and after one
const END = `(?![${WORD}])`;
const TEST = new RegExp(
  `${START}(?:unittest|pytest|py\\.test|nosetests|tox|jest|vitest|mocha|karma|rspec|phpunit|ctest)${END}` +
    `|${START}(?:go|cargo|npm|yarn|pnpm|bun|deno|mix|dotnet|swift|make)[${SPACE}]+(?:run[${SPACE}]+)?test${END}`,
  "u",
);
const GH_SHIPS = new RegExp(`${START}(?:pr (?:create|merge)|release create)${END}`, "u");
const words = (s: string) => new Set(s.split(" "));
const READS = words(
  "cat sed head tail less more nl wc ls tree stat file diff cmp du df jq yq sqlite3 psql mysql ps lsof pgrep pwd which " +
    "whereis type realpath readlink basename dirname date env printenv uname hexdump xxd od strings md5 shasum sort " +
    "uniq cut tr awk column echo printf id whoami",
);
const SEARCHES = words("grep egrep fgrep rg ag ack find fd locate mdfind curl wget http");
const EDIT_PROGRAMS = words("mv cp rm mkdir rmdir touch ln chmod chown tee patch truncate install rsync unzip");
const WAITS = words("sleep wait");
const NOTHING = words(
  "cd export set unset source . true false : [ [[ test local shift trap pushd popd alias break continue exit return read",
);
const PREFIXES = words("sudo env time nohup exec command builtin xargs nice");
const KEYWORDS = words("do then else elif { ( ! if while until for case done fi esac } ) in");
const GIT_READS = words(
  "log diff show status blame branch remote rev-parse ls-files describe shortlog reflog config rev-list cat-file " +
    "ls-tree merge-base name-rev",
);
const GIT_SHIPS = words("commit push tag");
const ASSIGNMENT = new RegExp(`^[A-Za-z_][${WORD}]*=[\\s\\S]*$`, "u");
const PYTHON = /^python[\p{Nd}.]*\n?$/u; // (Python's `$`: the end, or a newline at the end)
const WRITES_TO = new Set([">", ">>", ">|", "&>", "&>>"]);
const NOT_A_FILE = new Set(["/dev/null", "/dev/stdout", "/dev/stderr"]);

const basename = (p: string): string => p.slice(p.lastIndexOf("/") + 1);

/** A simple command's words from its program on: its variables set before it, a `sudo` or `env` before it, and a
 * shell keyword (`do`, `then`) left out. */
function program(given: string[]): string[] {
  let w = given;
  if (w.length && w[0].startsWith("#")) return []; // a comment
  while (w.length && (ASSIGNMENT.test(w[0]) || PREFIXES.has(w[0]) || KEYWORDS.has(w[0]) || w[0].startsWith("-"))) {
    if (w[0] === "for" || w[0] === "case") return []; // `for f in a b`: its words name no program
    w = w.slice(1);
  }
  return w;
}

/** The kind of one simple command: null for one that does nothing of its own (cd, export). */
function one(given: string[], redirs: [string, string][]): string | null {
  const w = program(given);
  if (!w.length) return redirs.some(([op]) => WRITES_TO.has(op)) ? "edit" : null;
  const prog = basename(w[0]);
  if (prog === "git") {
    let rest = w.slice(1);
    while (rest.length && rest[0].startsWith("-")) rest = rest.slice(rest[0] === "-C" || rest[0] === "-c" ? 2 : 1);
    const sub = rest.length ? rest[0] : "";
    return GIT_READS.has(sub) ? "read" : sub === "grep" ? "search" : GIT_SHIPS.has(sub) ? "ship" : "edit";
  }
  if (prog === "gh") return GH_SHIPS.test(w.slice(1, 3).join(" ")) ? "ship" : "read";
  if (WAITS.has(prog)) return "wait";
  if ((prog === "sed" || prog === "perl") && w.slice(1).some((x) => x.startsWith("-i") || x.startsWith("-pi")))
    return "edit";
  const writes = redirs.some(([op, t]) => WRITES_TO.has(op) && !NOT_A_FILE.has(t));
  if (SEARCHES.has(prog)) return "search";
  if (READS.has(prog)) return writes && (prog === "cat" || prog === "echo" || prog === "printf") ? "edit" : "read";
  if (EDIT_PROGRAMS.has(prog)) return "edit";
  if (NOTHING.has(prog)) return null;
  return "run";
}

/** A call's kind (module doc), from what it does (`action`) and how it is shown (`view`: its `shape`, a shell
 * command's `command`) -- and for a shell command whether it says it changes files (`writes`: the agent layer's reading
 * of it, a part's `writes`). "run" when nothing tells: an MCP server's tool, or one its harness's rules do not know. */
export function doing(action: unknown, view: Record<string, unknown> | null | undefined, writes: boolean): string {
  const v = view && typeof view === "object" ? view : {};
  if (v.shape === "todo") return "edit"; // its plan, kept up to date
  if (v.shape !== "shell") return (typeof action === "string" && ACTIONS.get(action)) || "run";
  const command = typeof v.command === "string" ? v.command : v.command ? String(v.command) : "";
  if (TEST.test(command)) return "test";
  const cmds = simpleCommands(command);
  if (cmds === null) return "run";
  const kinds = new Set<string>();
  const runs = new Set<string>();
  for (const [w, r] of cmds) {
    const k = one(w, r);
    if (k) kinds.add(k);
    if (k === "run") runs.add(basename(program(w)[0]));
  }
  if (
    [...kinds].every((k) => k === "run" || k === "edit" || k === "read" || k === "search") &&
    runs.size > 0 &&
    [...runs].every((p) => PYTHON.test(p)) &&
    writes
  )
    return "edit"; // a Python script that writes files (its replacements)
  return KINDS.find((k) => kinds.has(k)) ?? "run";
}

/** A call part's kind (`doing`) -- its shell command `command`, where a page's preview cut the part's and it was read
 * whole. */
export const doingOf = (p: Part, command?: unknown): string =>
  doing(p.action, command === undefined ? p.view : { ...p.view, command }, !!p.writes?.length);

/** Where a call's shell command was cut by the page's preview: its part's index in the event, of each such. */
const cutCommands = (e: Event): number[] =>
  (e.cut || [])
    .filter((c) => c.path.length === 4 && c.path[0] === "parts" && c.path[2] === "view" && c.path[3] === "command")
    .map((c) => c.path[1] as number)
    .filter((i) => e.parts[i]?.kind === "call" && e.parts[i].doing === undefined);

const COMMAND = (i: number) => ["parts", i, "view", "command"];

/** Each call's kind of work (`doing`) put in its part, of `parts` (the event `e`'s): its shell command read whole where
 * the page's preview cut it (`source`). A part of an agent service before step 22.4c carries its own. */
export async function doings(e: Event, parts: Part[], source: Source): Promise<void> {
  const cut = new Set(cutCommands(e));
  for (let i = 0; i < parts.length; i++) {
    const x = parts[i];
    if (x.kind !== "call" || x.doing !== undefined) continue;
    x.doing = doingOf(x, cut.has(i) ? await source.body(e.row, COMMAND(i)) : undefined);
  }
}

/** How many shell commands read ahead are kept for the events to come (`commandsFirst`). */
const KEPT_COMMANDS = 1024;

/** `source`, reading with each page of events the shell commands its preview cut, side by side -- each one round trip
 * among them, where `doings` would ask them one after another as the events are taken in; any other body read as
 * `source` reads it. */
export function commandsFirst(source: Source): Source {
  const ahead = new Map<string, Promise<unknown>>();
  return {
    events: async (ask) => {
      const page = await source.events(ask);
      for (const e of page.events)
        for (const i of cutCommands(e)) {
          const key = `${e.row}/${i}`;
          if (ahead.has(key)) continue;
          const got = source.body(e.row, COMMAND(i));
          got.catch(() => undefined); // (one never asked for fails unseen; the asker sees its failure)
          ahead.set(key, got);
        }
      while (ahead.size > KEPT_COMMANDS) ahead.delete(ahead.keys().next().value!);
      return page;
    },
    body: (row, path) => {
      const key = `${row}/${path[1]}`;
      const command = path.length === 4 && path[2] === "view" && path[3] === "command";
      return command && ahead.has(key) ? ahead.get(key)! : source.body(row, path);
    },
  };
}

export interface Act {
  id: string | null;
  kind: string;
  ended: number | null;
  ok: boolean;
  seq?: number;
}

/** Whether a call of `kind` that ended so went well: not an error, and for tests none failed (`failed`: its whole
 * output says some did). */
export const ok = (kind: string, error: boolean, failed: boolean): boolean => !error && !(kind === "test" && failed);

export function summary(calls: Act[]): {
  doing: string | null;
  last: string | null;
  helpers: number;
  ended: { id: string | null; kind: string; ok: boolean; at: number } | null;
  failed: number;
} {
  const running = calls.filter((c) => c.ended === null);
  const done = calls.filter((c) => c.ended !== null);
  const later = (a: Act, b: Act) => (a.ended! - b.ended! || (a.seq || 0) - (b.seq || 0)) > 0;
  let last: Act | null = null;
  for (const c of done) if (last === null || later(c, last)) last = c; // max: the first of the greatest
  const byCame = [...done].sort((a, b) => b.ended! - a.ended! || (b.seq || 0) - (a.seq || 0));
  let failed = 0;
  for (const c of byCame) {
    if (c.ok) break;
    failed++;
  }
  return {
    doing: running.length ? running[running.length - 1].kind : null,
    last: calls.length ? calls[calls.length - 1].kind : null,
    helpers: running.filter((c) => c.kind === "team").length,
    ended: last ? { id: last.id, kind: last.kind, ok: last.ok, at: last.ended! } : null,
    failed,
  };
}
