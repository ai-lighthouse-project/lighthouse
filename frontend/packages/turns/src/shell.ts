// A shell command read into its simple commands, as lighthouse/utils/files/shell.py's `simple_commands` reads one (ported
// for the kind of work a call does: work.ts's `doing`) -- each its words and its redirections, a heredoc's body standing
// as its text -- by Python's shlex (posix, its punctuation `;&|<>`, split at whitespace, no comments), ported here
// (`shlex`). Read, not run. Python's classes of characters as its `re` has them (Unicode 15.1, Python 3.13): `\w` a letter,
// a digit or `_` (Node's newer letters count too); `\s` Python's whitespace; `isdigit` Python's.

/** Python's `\w`, `\s` and `str.isdigit`'s characters (module doc). */
export const WORD = "\\p{L}\\p{N}_";
export const SPACE = "\\t\\n\\v\\f\\r \\x1c-\\x1f\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
const DIGITS = new RegExp(
  "^[\\p{Nd}\\u{b2}-\\u{b3}\\u{b9}\\u{1369}-\\u{1371}\\u{19da}\\u{2070}\\u{2074}-\\u{2079}\\u{2080}-\\u{2089}" +
    "\\u{2460}-\\u{2468}\\u{2474}-\\u{247c}\\u{2488}-\\u{2490}\\u{24ea}\\u{24f5}-\\u{24fd}\\u{24ff}\\u{2776}-\\u{277e}" +
    "\\u{2780}-\\u{2788}\\u{278a}-\\u{2792}\\u{10a40}-\\u{10a43}\\u{10e60}-\\u{10e68}\\u{11052}-\\u{1105a}" +
    "\\u{1f100}-\\u{1f10a}]+$",
  "u",
);
/** Python's `str.isdigit`. */
export const isDigits = (s: string): boolean => DIGITS.test(s);

const SHLEX_SPACE = new Set([" ", "\t", "\r", "\n"]);
const QUOTES = new Set(["'", '"']);

/** `list(shlex.shlex(s, posix=True, punctuation_chars=punct))` with `whitespace_split` and no commenters: its tokens,
 * or null where Python's raises ValueError (a quote not closed, a backslash at the end). */
export function shlex(s: string, punct: string): string[] | null {
  const chars = Array.from(s); // (Python reads a code point at a time)
  const back: string[] = []; // its pushed-back characters (at most one)
  let at = 0;
  let state: string | null = " ";
  const out: string[] = [];
  for (;;) {
    let quoted = false;
    let escaped = " ";
    let token = "";
    for (;;) {
      const c = back.length ? back.pop()! : at < chars.length ? chars[at++] : "";
      if (state === null) {
        token = "";
        break;
      } else if (state === " ") {
        if (!c) {
          state = null;
          break;
        } else if (SHLEX_SPACE.has(c)) {
          if (token || quoted) break;
        } else if (c === "\\") {
          escaped = "a";
          state = c;
        } else if (punct.includes(c)) {
          token = c;
          state = "c";
        } else if (QUOTES.has(c)) state = c;
        else {
          token = c;
          state = "a";
        }
      } else if (QUOTES.has(state)) {
        quoted = true;
        if (!c) return null; // "No closing quotation"
        if (c === state) state = "a";
        else if (c === "\\" && state === '"') {
          escaped = state;
          state = c;
        } else token += c;
      } else if (state === "\\") {
        if (!c) return null; // "No escaped character"
        if (QUOTES.has(escaped) && c !== state && c !== escaped) token += state;
        token += c;
        state = escaped;
      } else {
        // a word ("a"), or punctuation ("c")
        if (!c) {
          state = null;
          break;
        } else if (SHLEX_SPACE.has(c)) {
          state = " ";
          if (token || quoted) break;
        } else if (state === "c") {
          if (punct.includes(c)) token += c;
          else {
            if (!SHLEX_SPACE.has(c)) back.push(c);
            state = " ";
            break;
          }
        } else if (QUOTES.has(c)) state = c;
        else if (c === "\\") {
          escaped = "a";
          state = c;
        } else if (!punct.includes(c)) token += c;
        else {
          back.push(c);
          state = " ";
          if (token || quoted) break;
        }
      }
    }
    if (!quoted && token === "") return out; // (Python's None: the end)
    out.push(token);
  }
}

const HEREDOC = new RegExp(`<<(-?)[${SPACE}]*(['"]?)([A-Za-z_][${WORD}.-]*)\\2`, "gu");

/** The command with each heredoc's body taken out and its `<<EOF` made `<< \x00N`, and the bodies (shell.py's). */
function heredocs(command: string): [string[], string[]] {
  const lines = command.split("\n");
  const bodies: string[] = [];
  const out: string[] = [];
  let i = 0;
  while (i < lines.length) {
    let line = lines[i];
    i++;
    const found = [...line.matchAll(HEREDOC)];
    for (let k = found.length - 1; k >= 0; k--) {
      const m = found[k];
      line = line.slice(0, m.index) + `<< \x00${bodies.length + k}` + line.slice(m.index + m[0].length);
    }
    out.push(line);
    for (const m of found) {
      const body: string[] = [];
      while (i < lines.length && (m[1] ? lines[i].replace(/^\t+/, "") : lines[i]) !== m[3]) {
        body.push(lines[i]);
        i++;
      }
      i++; // the delimiter
      bodies.push(body.join("\n"));
    }
  }
  return [out, bodies];
}

/** A simple command: its words, and its redirections [op, target]. */
export type Simple = [string[], [string, string][]];

const only = (w: string, of: string): boolean => w !== "" && [...w].every((c) => of.includes(c));
const escapeRe = (s: string): string => s.replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&");

const KEPT = 4096; // the commands whose reading is kept (shell.py's PARSED_KEPT)
const kept = new Map<string, Simple[] | null>();

/** A shell command's simple commands, in order (shell.py's `simple_commands`): [words, redirections], a heredoc's body
 * standing as its text; null when it cannot be read. Kept: a command's reading never changes (the caller's not to
 * change). */
export function simpleCommands(command: string): Simple[] | null {
  if (kept.has(command)) return kept.get(command)!;
  const got = read(command);
  if (kept.size >= KEPT) kept.delete(kept.keys().next().value!);
  kept.set(command, got);
  return got;
}

function read(command: string): Simple[] | null {
  const [lines, bodies] = heredocs(command);
  const words: string[] = [];
  let buf = "";
  for (const line of lines) {
    // a line is a command, unless a quote runs on
    buf = buf ? buf + "\n" + line : line;
    const got = shlex(buf, ";&|<>");
    if (got === null) continue;
    words.push(...got, ";");
    buf = "";
  }
  if (buf) return null;
  const cmds: Simple[] = [];
  let cur: string[] = [];
  let redirs: [string, string][] = [];
  for (let k = 0; k < words.length; k++) {
    const w = words[k];
    if (only(w, ";&|")) {
      if (cur.length || redirs.length) cmds.push([cur, redirs]);
      cur = [];
      redirs = [];
    } else if (only(w, "<>&|") && k + 1 < words.length) {
      let fd: string | null = null;
      if (
        cur.length &&
        isDigits(cur[cur.length - 1]) &&
        new RegExp(`(?<![${WORD}-])${escapeRe(cur[cur.length - 1])}${escapeRe(w)}`, "u").test(command)
      )
        fd = cur.pop()!; // 2>file: the fd is not an argument
      let t = words[k + 1];
      if (t.startsWith("\x00") && isDigits(t.slice(1))) t = bodies[Number(t.slice(1))] ?? t;
      if (fd !== "2") redirs.push([w, t]); // stderr: a log, not what the command wrote
      k++;
    } else cur.push(w);
  }
  if (cur.length || redirs.length) cmds.push([cur, redirs]);
  return cmds;
}
