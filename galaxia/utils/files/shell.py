"""What a call says it did to files, read from the call alone: the files a shell command reads
(by a command that only prints part of a file: `sed -n`, `cat`, `head`, `tail`, `nl`, `grep -n`)
and which of its output lines are each one's; the files it changes, and how, when the command
says (`cat > F <<EOF`, `tee`, `sed -i`, a Python script that replaces constant strings in a file
and writes it back); whether a command only reads (`read_only`: one that changes nothing on disk, whatever
files it names); and the files a codex patch adds, changes or deletes. A codex code-mode call
(`exec`: a JavaScript script that calls the other tools, `tools.exec_command({cmd: ...})`) is read as
the calls its script makes, where it writes their arguments out (`opened_script`).

Read, not run: what a command reads or writes is told from its words, the way a reader of it
would. Words the command fills in itself are filled in (`S=/tmp/x; cat $S/a`), as is `cd`; a
path that still holds a variable is not a path known, and is left out. The agent layer's view reads calls this way
for its readers (galaxia/agents/knowledge/history/calls.py: a call's `files`, and a shell call's `writes`), and an app
may too: a library of no layer (galaxia/utils/), standard library only. Chat's backend
reads a command's simple commands itself, for the kind of work a call does (frontend/packages/turns/src/shell.ts:
`simple_commands` and Python's shlex, ported)."""
import ast
import fnmatch
import functools
import json
import os
import re
import shlex
import warnings
from typing import Any, Dict, List, Optional, Tuple

READ_LINE = re.compile(r"^\s*(\d+)(?:\t|→)(.*)$")              # a Read result's line: "12\ttext"
GREP_LINE = re.compile(r"^(\d+)[:-](.*)$")                       # grep -n on one file: "12:text"
GREP_PATH_LINE = re.compile(r"^([^\s:][^:]*):(\d+)[:-](.*)$")    # grep -n on several: "a/b.py:12:text"
SED_RANGE = re.compile(r"^(\d+)(?:,(\d+|\$))?p$")
GLOB = re.compile(r"[*?[]")


# ------------------------------------------------------------------ shell commands that read files

def _segments(command: str):
    """A shell command's simple commands, in order, each its words and the operator after it
    ("&&", ";", "|", ...); None when it is not plain enough to read (substitutions, heredocs)."""
    if any(s in command for s in ("$(", "`", "<<", "<(")):
        return None
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=";&|")
        lex.whitespace_split = True
        lex.commenters = ""
        words = list(lex)
    except ValueError:
        return None
    segs, cur = [], []
    for w in words:
        if w and set(w) <= set(";&|"):
            segs.append((cur, w))
            cur = []
        else:
            cur.append(w)
    segs.append((cur, ""))
    return [(w, op) for w, op in segs if w]


def resolve_path(path: str, cwd: str) -> str:
    path = os.path.expanduser(path)
    return os.path.normpath(path if os.path.isabs(path) or not cwd else os.path.join(cwd, path))


VARIABLE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=.*", re.S)


def _expand(word: str, env: Dict[str, str]) -> str:
    """`word` with the variables the command set itself (`env`) filled in; any other left as it is."""
    return VARIABLE.sub(lambda m: env.get(m.group(1) or m.group(2), m.group(0)), word)


def _path(word: str, cwd: Optional[str]) -> Optional[str]:
    """`word` as an absolute path, from `cwd` (None: not known, "": none given -- left relative); None
    when it is not known: it still holds a variable, or it is relative to a directory not known.
    Asked before it is resolved, which would make `$S/../x` plain `x`."""
    if "$" in word or (cwd is None and not os.path.isabs(os.path.expanduser(word))):
        return None
    return resolve_path(word, cwd or "")


def _among(path: str, named: List[str]) -> bool:
    """Whether `path` is one of the paths a search was given, inside one (a folder), or matches one
    (a pattern the shell expanded: `src/*.py`)."""
    return any(path == p or path.startswith(p.rstrip("/") + "/") or (GLOB.search(p) and fnmatch.fnmatchcase(path, p))
               for p in named)


def _read_command(words: List[str]):
    """What a simple command reads: {"kind": "range", path, start, count (None: to its end)},
    {"kind": "numbered", path} (output lines carry their numbers), {"kind": "tail", path, count},
    {"kind": "grep", paths, numbered, single}, or None."""
    cmd, args = words[0], words[1:]
    opts = [a for a in args if a.startswith("-") and a != "-"]
    files = [a for a in args if not a.startswith("-")]
    if cmd == "sed" and "-n" in args:
        rest = [a for a in args if a != "-n"]
        if len(rest) == 2 and not rest[1].startswith("-"):
            m = SED_RANGE.match(rest[0])
            if m:
                a = int(m.group(1))
                b = m.group(2)
                count = 1 if b is None else None if b == "$" else int(b) - a + 1
                return {"kind": "range", "path": rest[1], "start": a, "count": count if count is None or count > 0 else 0}
    if cmd == "cat" and len(files) == 1:
        if not opts:
            return {"kind": "range", "path": files[0], "start": 1, "count": None}
        if opts in (["-n"],):
            return {"kind": "numbered", "path": files[0]}
    if cmd == "nl" and len(files) == 1 and all(o in ("-ba", "-b", "a") for o in opts + files[:-1]):
        return {"kind": "numbered", "path": files[-1]}
    if cmd in ("head", "tail"):
        n, rest, i = 10, [], 0
        while i < len(args):
            a = args[i]
            if a == "-n" and i + 1 < len(args) and args[i + 1].lstrip("+").isdigit():
                n = int(args[i + 1].lstrip("+")); i += 2; continue
            if re.fullmatch(r"-n?\d+", a):
                n = int(re.sub(r"\D", "", a)); i += 1; continue
            if a.startswith("-"):
                return None
            rest.append(a); i += 1
        if len(rest) == 1:
            if cmd == "head":
                return {"kind": "range", "path": rest[0], "start": 1, "count": n}
            return {"kind": "tail", "path": rest[0], "count": n}
    if cmd in ("grep", "rg", "egrep"):
        numbered = cmd == "rg" or any("n" in o[1:] for o in opts if not o.startswith("--")) or "--line-number" in opts
        pattern_given = any(o in ("-e", "-f") for o in opts)
        paths = files if pattern_given else files[1:]
        recursive = cmd == "rg" or "--recursive" in opts or any(c in o[1:] for o in opts if not o.startswith("--") for c in "rR")
        single = len(paths) == 1 and not recursive and not GLOB.search(paths[0])
        return {"kind": "grep", "paths": paths, "numbered": numbered, "single": single}
    return None


def _head_count(words: List[str]) -> Optional[int]:
    """`head -N`, `head -n N`, `head`: how many lines it keeps; None when it is not a plain head."""
    if words[0] != "head":
        return None
    args = words[1:]
    if not args:
        return 10
    if len(args) == 1 and re.fullmatch(r"-n?\d+", args[0]):
        return int(re.sub(r"\D", "", args[0]))
    if len(args) == 2 and args[0] == "-n" and args[1].isdigit():
        return int(args[1])
    return None


def _units(segs, cwd: str):
    """A command's pipelines, in order, each what its output is: {"read": what it reads (_read_command,
    its paths resolved -- None: not known), "size": its lines when known, "form": a pattern its every
    line has (a numbered grep's, cat -n's), "cap": at most this many, "cwd": the directory it ran in};
    and whether any did more than read. Searches of one file each, one after another, are one part:
    their lines have the same form, and which are whose cannot be told from it (`group`)."""
    units, other, i, env = [], False, 0, {}
    while i < len(segs):
        pipe = [segs[i][0]]
        while segs[i][1] == "|" and i + 1 < len(segs):
            i += 1
            pipe.append(segs[i][0])
        i += 1
        words = pipe[0]
        if words[0] == "export":
            words = words[1:] or ["export"]
        if len(pipe) == 1 and all(ASSIGNMENT.fullmatch(w) for w in words):   # S=/tmp/x: the command's own
            for w in words:
                k, v = w.split("=", 1)
                env[k] = _expand(v, env)
            continue
        words = [_expand(w, env) for w in words]
        if words[0] == "cd" and len(words) == 2 and len(pipe) == 1:
            cwd = _path(words[1], cwd)
            continue
        heads = [_head_count(w) for w in pipe[1:]]
        cap = heads[0] if len(heads) == 1 and heads[0] is not None else None
        plain = len(pipe) == 1 or cap is not None
        r = _read_command(words)
        u = {"read": None, "size": None, "form": None, "cap": cap, "cwd": cwd}
        if r and r["kind"] == "grep":
            r = dict(r, paths=[_path(x, cwd) for x in r["paths"]] or [cwd])
        elif r:
            r = dict(r, path=_path(r["path"], cwd))
        if words[0] == "echo" and len(pipe) == 1 and not any(w.startswith("-") for w in words[1:2]):
            u["size"] = 1
        elif r is None or not plain or r["kind"] == "grep":
            other = True
            if r and r["kind"] == "grep" and r["numbered"]:          # filtered on: its lines still have their form
                u["form"], u["read"] = "grep", r
        else:
            u["read"] = r
            if r["kind"] == "numbered":
                u["form"] = "numbered"
            elif r["kind"] == "range" and r["count"] is not None:
                u["size"] = r["count"] if cap is None else min(r["count"], cap)
            elif r["kind"] == "range" and cap is not None:            # cat F | head -N
                u["read"]["count"] = u["size"] = cap
            elif r["kind"] == "tail":
                u["size"] = r["count"]
        last = units[-1] if units else None
        if last and _one_file_search(last) and _one_file_search(u):
            last["read"] = dict(last["read"], paths=last["read"]["paths"] + u["read"]["paths"], group=True)
            last["cap"] = None
            continue
        units.append(u)
    return units, other


def _one_file_search(u: dict) -> bool:
    return u["form"] == "grep" and u["read"]["single"]


NUMBERED_LINE = re.compile(r"^\s*\d+\t")


def _fits(u: dict, line: str) -> bool:
    if u["form"] == "numbered":
        return bool(NUMBERED_LINE.match(line))
    if u["form"] == "grep":
        return bool(GREP_PATH_LINE.match(line) or (GREP_LINE.match(line) and u["read"]["single"]))
    return False


def shell_reads(command: str, output: str, cwd: str):
    """What a shell command read, from its output: [(path, "lines", start, lines)] for its parts that
    print a file (start None: where in it is not known), [(path, "hit", n, text)] for numbered search
    matches, [(path, "maybe", n, text)] for a match of one of several files searched one after
    another (its line is in the output once for each of them: whose it is, is not known),
    [(path, "unsplit", None, [])] for a read whose lines cannot be told apart from the rest; and
    whether the command did anything but read. A path may be a pattern (`*.md`): what the shell
    made of it is not known here.
    Its output is shared out among its parts from the front while each one's size is known (sed -n
    A,Bp prints B-A+1 lines, echo one) or its lines have a form of their own (grep -n's "12:", cat -n's),
    then the same from the back; a part of unknown size between the two cannot be told apart. A
    search's match is kept only for a path the search was given (or inside one): a line of another
    command's output may have the same form ("Sat Oct 24 18:12:34")."""
    segs = _segments(command)
    if segs is None:
        return [], True
    units, other = _units(segs, cwd)
    out = output.split("\n") if output else []
    while out and out[-1] == "":
        out.pop()
    spans: Dict[int, tuple] = {}

    def take(u, lines, frm, back):
        """How many lines `u` takes at `frm` (forward) or ending at `frm` (backward); None: unknown."""
        if u["size"] is not None:
            return u["size"]
        if u["form"]:
            n = 0
            while n < (u["cap"] or 10 ** 9):
                k = frm + n if not back else frm - 1 - n
                if k < 0 or k >= len(lines) or not _fits(u, lines[k]):
                    break
                n += 1
            return n
        return None

    pos, front = 0, 0
    for idx, u in enumerate(units):
        n = take(u, out, pos, False)
        if n is None:
            break
        if idx == len(units) - 1 and u["size"] is not None:     # the last: what is left, at most its size
            n = min(n, len(out) - pos)
        spans[idx] = (pos, pos + n)
        pos += n
        front = idx + 1
    if front < len(units):
        end = len(out)
        for idx in range(len(units) - 1, front - 1, -1):
            u = units[idx]
            n = take(u, out, end, True)
            if n is None:
                if idx == front:                                  # the only one left: all between
                    spans[idx] = (pos, end)
                break
            spans[idx] = (max(pos, end - n), end)
            end -= n
    found = []
    for idx, u in enumerate(units):
        r = u["read"]
        if not r:
            continue
        if r["kind"] == "grep":
            named = r["paths"]
            if idx not in spans or None in named:                 # a path not known: whose its matches are isn't
                continue
            for t in out[spans[idx][0]:spans[idx][1]]:
                m = GREP_LINE.match(t)
                if m and r["single"]:
                    for p in named:
                        found.append((p, "maybe" if r.get("group") else "hit", int(m.group(1)), m.group(2)))
                    continue
                m = GREP_PATH_LINE.match(t)
                if m and u["cwd"] is not None:
                    p = resolve_path(m.group(1), u["cwd"])
                    if _among(p, named):
                        found.append((p, "hit", int(m.group(2)), m.group(3)))
            continue
        if r["path"] is None:
            continue
        if idx not in spans:
            found.append((r["path"], "unsplit", None, []))
            continue
        lines = out[spans[idx][0]:spans[idx][1]]
        if r["kind"] == "numbered":
            for t in lines:
                m = re.match(r"^\s*(\d+)\t(.*)$", t)
                if m:
                    found.append((r["path"], "lines", int(m.group(1)), [m.group(2)]))
        elif r["kind"] == "tail":
            found.append((r["path"], "lines", None, lines))
        else:
            found.append((r["path"], "lines", r["start"], lines[:r["count"]] if r.get("count") else lines))
    return found, other


# ------------------------------------------------------------------ shell commands that change files

HEREDOC = re.compile(r"<<(-?)\s*(['\"]?)([A-Za-z_][\w.-]*)\2")
REDIRECT_TO = {">", ">>", ">|", "&>", "&>>"}
NOT_A_FILE = {"/dev/null", "/dev/stdout", "/dev/stderr"}


def _heredocs(command: str):
    """The command with each heredoc's body taken out and its `<<EOF` made `<< \\x00N`, and the bodies."""
    lines, bodies, out, waiting = command.split("\n"), [], [], []
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        found = list(HEREDOC.finditer(line))
        for m in reversed(found):
            line = line[:m.start()] + f"<< \x00{len(bodies) + found.index(m)}" + line[m.end():]
        out.append(line)
        for m in found:
            body = []
            while i < len(lines) and (lines[i].lstrip("\t") if m.group(1) else lines[i]) != m.group(3):
                body.append(lines[i])
                i += 1
            i += 1                                       # the delimiter
            bodies.append("\n".join(body))
    return out, bodies


def _heredoc_body(word: str, bodies: List[str]) -> str:
    """The body of the heredoc a word stands for (`\\x00N`, as `_heredocs` put it in), or the word itself when it stands
    for none: a quoted marker with a digit after it (`<<'EOF'1`) makes `\\x00N1`, past the bodies, or `\\x00N²`, no
    number at all. As Chat's port reads it (frontend/packages/turns/src/shell.ts): a number of ASCII digits alone, within
    the bodies."""
    n = word[1:]
    if not (word.startswith("\x00") and n.isascii() and n.isdigit()):
        return word
    try:
        i = int(n)
    except ValueError:                                   # past int's digits
        return word
    return bodies[i] if i < len(bodies) else word


PARSED_KEPT = 4096        # the commands whose reading is kept (`_parsed`): a few MB at most


def simple_commands(command: str) -> Optional[List[Tuple[List[str], List[Tuple[str, str]]]]]:
    """A shell command's simple commands, in order: (words, redirections [(op, target)]), heredoc
    bodies standing as their text; None when it cannot be read. Fresh lists each time, the caller's to change."""
    got = _parsed(command)
    return None if got is None else [(list(words), list(redirs)) for words, redirs in got]


@functools.lru_cache(maxsize=PARSED_KEPT)
def _parsed(command: str):
    """`simple_commands`, as tuples, kept: a command's reading never changes, and a view of an actor reads every
    command it ran again each time it is made (shlex, the most of that time on a long one)."""
    cmds = _read_commands(command)
    return None if cmds is None else tuple((tuple(words), tuple(redirs)) for words, redirs in cmds)


def _read_commands(command: str):
    lines, bodies = _heredocs(command)
    words, buf = [], ""
    for line in lines:                                   # a line is a command, unless a quote runs on
        buf = buf + "\n" + line if buf else line
        try:
            lex = shlex.shlex(buf, posix=True, punctuation_chars=";&|<>")
            lex.whitespace_split = True
            lex.commenters = ""
            got = list(lex)
        except ValueError:
            continue
        words += got + [";"]
        buf = ""
    if buf:
        return None
    cmds, cur, redirs, k = [], [], [], 0
    while k < len(words):
        w = words[k]
        if w and set(w) <= set(";&|"):
            if cur or redirs:
                cmds.append((cur, redirs))
            cur, redirs = [], []
        elif w and set(w) <= set("<>&|") and k + 1 < len(words):
            fd = None
            if cur and cur[-1].isdigit() and re.search(rf"(?<![\w-]){cur[-1]}{re.escape(w)}", command):
                fd = cur.pop()                           # 2>file: the fd is not an argument
            t = _heredoc_body(words[k + 1], bodies)
            if fd not in ("2",):                        # stderr: a log, not what the command wrote
                redirs.append((w, t))
            k += 1
        else:
            cur.append(w)
        k += 1
    if cur or redirs:
        cmds.append((cur, redirs))
    return cmds


# ------------------------------------------------------------------ shell commands that only read

#: Commands that only read (and print): nothing on disk changes for them, whatever files they name. Those that write
#: with some options or arguments are checked apart (_reads_only); one not known here may write.
READS_ONLY = frozenset({
    "ls", "cat", "head", "tail", "grep", "egrep", "fgrep", "rg", "wc", "stat", "file", "du", "df", "echo", "printf",
    "pwd", "date", "which", "whereis", "type", "true", "false", "test", "[", "[[", "cut", "tr", "nl", "diff", "cmp",
    "comm", "md5", "md5sum", "shasum", "sha1sum", "sha256sum", "basename", "dirname", "realpath", "readlink", "sleep",
    "jq", "column", "fold", "paste", "rev", "tac", "join", "expand", "tree", "id", "whoami", "hostname", "uname",
    "printenv", "seq", "lsof", "ps", "pgrep", "mdls", "sw_vers", "xxd", "od", "hexdump", "strings", "cd", "pushd",
    "popd", "export", "unset", "set", "shift", "read", "getconf", "locale"})
SHELL_LEADS = frozenset({"do", "then", "else", "elif", "if", "while", "until", "!", "{", "time"})   # before a command
SHELL_ENDS = frozenset({"done", "fi", "esac", "}"})
WRAPPERS = frozenset({"env", "nohup", "nice", "exec", "builtin", "command"})   # run the command after them
GIT_READS = frozenset({"log", "show", "diff", "status", "rev-parse", "rev-list", "ls-files", "ls-tree", "blame",
                       "cat-file", "describe", "shortlog", "grep", "merge-base", "name-rev", "for-each-ref"})
FIND_WRITES = frozenset({"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"})
CURL_WRITES = frozenset({"-o", "-O", "--output", "--remote-name", "--remote-name-all", "-D", "--dump-header", "-c",
                         "--cookie-jar", "-T", "--upload-file", "-d", "--data", "--data-raw", "--data-binary",
                         "--data-urlencode", "-F", "--form", "--json", "--output-dir"})
#: A `python -c` script that imports only these, and calls nothing that writes, only reads.
PY_READ_MODULES = frozenset({"json", "sys", "time", "re", "math", "datetime", "collections", "itertools", "functools",
                             "string", "textwrap", "pprint", "statistics", "os", "os.path", "pathlib", "base64",
                             "hashlib", "difflib", "glob", "fnmatch", "shlex", "struct", "operator", "decimal",
                             "fractions", "random", "uuid", "zlib", "html", "unicodedata", "urllib", "urllib.parse",
                             "typing", "dataclasses", "enum", "copy", "bisect", "heapq", "calendar", "locale"})
PY_WRITES = frozenset({"write", "writelines", "write_text", "write_bytes", "remove", "unlink", "rmdir", "removedirs",
                       "rename", "renames", "replace", "mkdir", "makedirs", "touch", "chmod", "chown", "symlink",
                       "symlink_to", "link", "hardlink_to", "truncate", "system", "popen", "spawnl", "spawnv",
                       "execv", "execvp", "dump", "save", "savefig", "to_csv", "to_json", "mkfifo", "mknod",
                       "utime", "putenv", "chdir", "fork", "kill"})
PY_RUNS = frozenset({"exec", "eval", "compile", "__import__", "breakpoint", "input"})
PY_READ_FLAGS = re.compile(r"^-[IuBEsSOqb]+$")


def read_only(command: str) -> bool:
    """Whether a shell command only reads: each of its commands -- those it runs in `$(...)` and backticks too -- one
    that changes nothing on disk (READS_ONLY; `git log`, `curl` with no output file and no request body, `find` with no
    -delete or -exec, `sed` with no -i, `sqlite3 -readonly`, `python -c` with a script that imports and calls nothing
    that writes, ...), and no output sent to a file but /dev/null. A command not read, or not known, may write: False.
    A file that changed while it ran was changed by something else."""
    got = _substituted(command)
    if got is None or "<(" in command or ">(" in command:
        return False
    outer, inner = got
    if not all(read_only(c) for c in inner):
        return False
    cmds = simple_commands(outer)
    if cmds is None:
        return False
    for words, redirs in cmds:
        if any(">" in op and target not in ("/dev/null", "1", "2", "&1", "&2") for op, target in redirs):
            return False
        if not _reads_only(list(words)):
            return False
    return True


def _close(s: str, i: int) -> Optional[int]:
    """Where the parenthesis open before `i` closes (quotes and escapes skipped); None, never."""
    depth, quote = 1, None
    while i < len(s):
        c = s[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if quote:
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def _substituted(command: str) -> Optional[Tuple[str, List[str]]]:
    """The command with each `$(...)` and backtick run in it as a word, and those runs' commands; an arithmetic
    `$((...))` a word too, the runs in it taken. None: not read (a parenthesis or backtick never closed)."""
    out, inner, i, quote = [], [], 0, None
    while i < len(command):
        c = command[i]
        if c == "\\" and quote != "'":
            out.append(command[i:i + 2])
            i += 2
            continue
        if quote == "'":
            if c == "'":
                quote = None
            out.append(c)
            i += 1
            continue
        if c == "'" and quote is None:
            quote = "'"
        elif c == '"':
            quote = None if quote == '"' else '"'
        if command.startswith("$(", i):
            end = _close(command, i + 2)
            if end is None:
                return None
            body = command[i + 2:end]
            if body.startswith("(") and body.endswith(")"):          # $((...)): arithmetic, and the runs in it
                got = _substituted(body[1:-1])
                if got is None:
                    return None
                inner += got[1]
                out.append("0")
            else:
                inner.append(body)
                out.append("X")
            i = end + 1
            continue
        if c == "`":
            end = command.find("`", i + 1)
            if end < 0:
                return None
            inner.append(command[i + 1:end])
            out.append("X")
            i = end + 1
            continue
        out.append(c)
        i += 1
    return "".join(out), inner


def _reads_only(words: List[str]) -> bool:
    """Whether a simple command (its words) only reads -- after the words a shell puts before a command (`do`, `if`,
    `!`), its assignments, and the commands that run the one after them (`env -u X`, `nohup`, `command`)."""
    while words and (words[0] in SHELL_LEADS or ASSIGNMENT.fullmatch(words[0])):
        words.pop(0)
    if not words or words[0] in SHELL_ENDS or words[0] in ("for", "select", "case", "in", ";;"):
        return True                                           # a loop's head, an end: words only
    while words and words[0] in WRAPPERS:
        w = words.pop(0)
        if w == "command" and words and words[0] in ("-v", "-V"):
            return True
        while words and (words[0].startswith("-") or (w == "env" and ASSIGNMENT.fullmatch(words[0]))):
            opt = words.pop(0)
            if opt in ("-u", "--unset", "-C", "--chdir", "-n", "-S") and words:   # an option's value
                words.pop(0)
    if not words:
        return True
    cmd, args = os.path.basename(words[0]), words[1:]
    if cmd in READS_ONLY:
        return True
    if cmd == "sed":
        scripts = [a for a in args if not a.startswith("-")][:1] + [args[k + 1] for k, a in enumerate(args[:-1]) if a == "-e"]
        return not any(a.startswith("-i") or a.startswith("--in-place") for a in args) \
            and not any(re.search(r"[wW]\s+\S", t) for t in scripts)
    if cmd == "awk":
        progs = [a for a in args if not a.startswith("-")][:1]
        return "-f" not in args and bool(progs) and not re.search(r"[>|]|system\s*\(", progs[0])
    if cmd == "find":
        return not FIND_WRITES & set(args)
    if cmd == "sort":
        return not any(a == "-o" or a.startswith("--output") for a in args)
    if cmd == "uniq":
        return len([a for a in args if not a.startswith("-")]) <= 1
    if cmd == "xattr":
        return not any(a.startswith("-") and set(a[1:]) & set("wdc") for a in args)
    if cmd == "sqlite3":
        return "-readonly" in args
    if cmd == "curl":
        for k, a in enumerate(args):
            if a in CURL_WRITES or (a.startswith("-") and not a.startswith("--") and set(a[1:]) & set("oODcTdF")):
                return False
            if a in ("-X", "--request") and (args[k + 1:k + 2] or [""])[0].upper() not in ("GET", "HEAD"):
                return False
        return True
    if cmd == "git":
        while args and args[0].startswith("-"):              # git -C dir, -c k=v, --no-pager
            opt = args.pop(0)
            if opt in ("-C", "-c") and args:
                args.pop(0)
        sub, rest = (args[0], args[1:]) if args else ("", [])
        if sub in GIT_READS:
            return True
        if sub == "remote":
            return all(a in ("-v", "--verbose", "show", "get-url") or not a.startswith("-") for a in rest) \
                and not set(rest) & {"add", "remove", "rm", "rename", "set-url", "prune", "update", "set-head"}
        if sub == "branch":
            return all(a in ("-a", "-r", "-v", "-vv", "--all", "--remotes", "--list", "--show-current", "--verbose")
                       for a in rest)
        if sub == "config":
            return bool(set(rest) & {"--get", "--get-all", "--get-regexp", "--list", "-l"})
        if sub in ("stash", "worktree", "tag"):
            return (rest[:1] or [""])[0] in ("list", "show", "-l", "--list")
        return False
    if re.fullmatch(r"python(3(\.\d+)?)?", cmd):
        while args and PY_READ_FLAGS.match(args[0]):
            args.pop(0)
        return len(args) >= 2 and args[0] == "-c" and _python_reads_only(args[1])
    return False


def _python_reads_only(code: str) -> bool:
    """Whether a `python -c` script only reads: it imports nothing but PY_READ_MODULES, opens files only to read them,
    and calls nothing that writes, removes or runs (PY_WRITES, PY_RUNS)."""
    try:
        with warnings.catch_warnings():                       # a script's odd escapes: not the hook log's to say
            warnings.simplefilter("ignore")
            tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(a.name not in PY_READ_MODULES for a in node.names):
            return False
        if isinstance(node, ast.ImportFrom) and (node.level or node.module not in PY_READ_MODULES):
            return False
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
        if name in PY_RUNS or (isinstance(f, ast.Attribute) and name in PY_WRITES):
            return False
        if name == "open":                                        # open(path, mode), Path(...).open(mode)
            given = [k.value for k in node.keywords if k.arg == "mode"]
            spots = node.args[1:2] if isinstance(f, ast.Name) else node.args[:1]
            mode = given[0] if given else spots[0] if spots else None
            if mode is not None and not (isinstance(mode, ast.Constant) and isinstance(mode.value, str)
                                         and not set(mode.value) & set("wax+")):
                return False
    return True


def in_place(command: str, cwd: str) -> set:
    """The files a command edits where they are (`sed -i`): there before it ran -- a new file in their place (sed writes
    one and renames it over the old) is the same file changed, not one made."""
    return {p for p, how, what in shell_changes(command, cwd)[0] if how == "changed" and str(what).startswith("sed -i")}


def shell_changes(command: str, cwd: str):
    """What a shell command changed: [(path, how, what)] -- "write" (what: the whole new text),
    "append" (what: the text added at its end), "pairs" (what: [(old, new)], from a Python script's
    replacements), "changed" (what: how it was changed, not which lines: `sed -i`, a file `cp` or `mv`
    wrote), "deleted" (what: the command: `rm`, and a file `mv` moved away) -- and whether that is all it
    did: a script, or a command that also ran something else, is a command as well. A path may be a
    pattern (`sed -i ... *.py`): what the shell made of it is not known here; one that is not known
    at all (a variable the command did not set) is left out."""
    cmds = simple_commands(command)
    if cmds is None:
        return [], False
    out, pure, env = [], True, {}

    for words, redirs in cmds:
        if words and all(ASSIGNMENT.fullmatch(w) for w in words):   # S=/tmp/x
            for w in words:
                k, v = w.split("=", 1)
                env[k] = _expand(v, env)
            continue
        words = [_expand(w, env) for w in words]
        redirs = [(op, t if op in ("<<", "<<-") else _expand(t, env)) for op, t in redirs]
        stdin = next((t for op, t in redirs if op in ("<<", "<<-")), None)
        to = [(op, _path(t, cwd)) for op, t in redirs if op in REDIRECT_TO and t not in NOT_A_FILE
              and not t.startswith("&") and not t.isdigit()]
        cmd = os.path.basename(words[0]) if words else ""
        if cmd == "cd" and len(words) == 2:
            cwd = _path(words[1], cwd)
            continue
        if cmd in ("echo", "printf", "true", ":") and not to:   # prints a line: nothing else
            continue
        if cmd in ("cat", "tee") or (cmd in ("echo", "printf") and to):
            args = [w for w in words[1:] if not w.startswith("-")]
            append = "-a" in words[1:] or any(op.endswith(">>") for op, _ in to)
            if cmd == "tee":
                to += [(">", _path(a, cwd)) for a in args]
                text = stdin
            elif cmd == "cat":
                text = stdin if not args else None
            else:
                text = " ".join(args) if cmd == "echo" else None
            if not to:
                pure = False
            for _, path in to:
                out.append((path, "changed", " ".join(words)) if text is None else (path, "append" if append else "write", text))
            continue
        if cmd == "sed" and any(w == "--in-place" or re.fullmatch(r"-[a-zA-Z]*i\S*", w) for w in words[1:]):
            rest, script, k = words[1:], None, 0
            files_ = []
            while k < len(rest):
                w = rest[k]
                if w == "":                                  # BSD sed's `-i ''`: no backup's suffix
                    k += 1
                    continue
                if w in ("-e", "--expression", "-f"):
                    script = rest[k + 1] if k + 1 < len(rest) else None
                    k += 2
                    continue
                if w.startswith("-"):
                    k += 1
                    continue
                if script is None:
                    script = w
                else:
                    files_.append(w)
                k += 1
            for f in files_:
                out.append((_path(f, cwd), "changed", f"sed -i {script or ''}".strip()))
            continue
        if cmd in ("rm", "unlink", "mv", "cp"):           # (a folder's files: what the shell made of it not known)
            args = [w for w in words[1:] if not w.startswith("-")]
            if cmd in ("rm", "unlink"):
                out += [(_path(a, cwd), "deleted", cmd) for a in args]
            elif len(args) >= 2:
                into = len(args) > 2 or args[-1].endswith("/")       # (`mv a b c/`: into a folder)
                for a in args[:-1]:
                    dest = _path(os.path.join(args[-1], os.path.basename(a.rstrip("/"))) if into else args[-1], cwd)
                    if cmd == "mv":
                        out.append((_path(a, cwd), "deleted", f"mv to {dest}"))
                    out.append((dest, "changed", f"{cmd} from {_path(a, cwd)}"))
            out += [(path, "changed", " ".join(words)[:200]) for _, path in to]
            continue
        pure = False
        if re.fullmatch(r"python[\d.]*", cmd):
            code = stdin if stdin is not None and (len(words) == 1 or words[-1] == "-") else None
            if "-c" in words[:-1]:
                code = words[words.index("-c") + 1]
            if code is not None:
                for path, pairs in python_changes(code, cwd):
                    out.append((path, "pairs", pairs) if pairs else (path, "changed", "a Python script"))
        for _, path in to:                               # git diff > x.patch, ... > log
            out.append((path, "changed", " ".join(words)[:200]))
    out = [c for c in out if c[0] is not None]       # a path not known: left out
    return out, pure and bool(out)


# git's commands that change a checkout's files (`git worktree list`, `git stash list` among them: changing nothing, no harm)
GIT_CHANGES = frozenset({"pull", "merge", "checkout", "switch", "reset", "rebase", "stash", "cherry-pick", "revert",
                         "restore", "clone", "am", "apply", "worktree", "rm", "mv", "clean", "submodule"})
GIT_TAKES = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"})   # its options with a value


def runs_git(command: str) -> bool:
    """Whether a shell command runs git so as to change a checkout's files: a pull, a merge, a checkout ... (GIT_CHANGES),
    `gh pr checkout` too -- the files git writes then are the repository's, not the command's own work."""
    for words, _ in simple_commands(command) or []:
        words = [w.strip("()") for w in words]           # (cd x && git pull)
        while words and (ASSIGNMENT.fullmatch(words[0]) or words[0] in ("env", "command", "time", "nohup")):
            words = words[1:]                            # GIT_EDITOR=true git merge ...
        cmd = os.path.basename(words[0]) if words else ""
        if cmd == "gh" and words[1:3] in (["pr", "checkout"], ["repo", "clone"]):
            return True
        if cmd != "git":
            continue
        k = 1
        while k < len(words) and words[k].startswith("-"):
            k += 2 if words[k] in GIT_TAKES else 1      # git -C <path> pull
        if k < len(words) and words[k] in GIT_CHANGES:
            return True
    return False


WORKTREE_TAKES = frozenset({"-b", "-B", "--reason"})   # `git worktree add`'s options with a value


def worktrees_added(command: str, cwd: str) -> List[str]:
    """The work trees a shell command makes with `git worktree add <path>`: their paths, from where it runs (its `cd`s
    and git's -C followed, the variables it sets filled in) -- the files git checks out there are the repository's,
    not the command's own work. One not known (a variable it didn't set) is left out."""
    out, env = [], {}
    for words, _ in simple_commands(command) or []:
        words = [w.strip("()") for w in words]           # (cd x && git worktree add ...)
        if words and all(ASSIGNMENT.fullmatch(w) for w in words):   # WT=../x
            for w in words:
                k, v = w.split("=", 1)
                env[k] = _expand(v, env)
            continue
        while words and (ASSIGNMENT.fullmatch(words[0]) or words[0] in ("env", "command", "time", "nohup")):
            words = words[1:]
        words = [_expand(w, env) for w in words]
        cmd = os.path.basename(words[0]) if words else ""
        if cmd == "cd" and len(words) == 2:
            cwd = _path(words[1], cwd)
            continue
        if cmd != "git":
            continue
        k, here = 1, cwd
        while k < len(words) and words[k].startswith("-"):
            if words[k] == "-C" and k + 1 < len(words):
                here = _path(words[k + 1], here)
            k += 2 if words[k] in GIT_TAKES else 1
        if words[k:k + 2] != ["worktree", "add"]:
            continue
        k += 2
        while k < len(words) and words[k].startswith("-"):
            k += 2 if words[k] in WORKTREE_TAKES else 1
        path = _path(words[k], here) if k < len(words) else None
        if path:
            out.append(path)
    return out


def _fold(node, env):
    """A Python expression's value when it is made of string constants: a str, or a list/tuple of them
    (nested); None otherwise."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return env.get(node.id)
    if isinstance(node, ast.BinOp):
        a, b = _fold(node.left, env), _fold(node.right, env)
        if isinstance(a, str) and isinstance(b, str):
            return a + b if isinstance(node.op, ast.Add) else os.path.join(a, b) if isinstance(node.op, ast.Div) else None
        return None
    if isinstance(node, (ast.List, ast.Tuple)):
        items = [_fold(e, env) for e in node.elts]
        return None if any(i is None for i in items) else tuple(items)
    if isinstance(node, ast.Call):
        f = ast.unparse(node.func)
        args = [_fold(a, env) for a in node.args]
        if args and all(isinstance(a, str) for a in args):
            if f in ("Path", "pathlib.Path", "PurePath", "os.path.join"):
                return os.path.join(*args)
            if f == "os.path.expanduser":
                return os.path.expanduser(args[0])
        if isinstance(node.func, ast.Attribute) and node.func.attr in ("expanduser", "resolve") and not node.args:
            return _fold(node.func.value, env)
    return None


WRITE_MODE = re.compile(r"[wax]")


class _Script:
    """A Python script read without running it: the files it writes, and the replacements (made of
    string constants) it made in the text it wrote to each."""

    def __init__(self, cwd: str):
        self.cwd, self.env, self.helpers = cwd, {}, {}
        self.pending: List[tuple] = []
        self.out: Dict[str, List[tuple]] = {}

    def target(self, path) -> None:
        if not isinstance(path, str):
            return
        path = _path(path, self.cwd)
        if path is None:
            return
        self.out.setdefault(path, []).extend(self.pending)
        self.pending = []

    def body(self, stmts) -> None:
        for st in stmts:
            self.stmt(st)

    def stmt(self, st) -> None:
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.helper(st)
            return
        if isinstance(st, ast.ClassDef):
            return
        if isinstance(st, ast.For):
            self.calls(st.iter)
            pairs = _fold(st.iter, self.env)
            names = [e.id for e in st.target.elts] if isinstance(st.target, ast.Tuple) and all(
                isinstance(e, ast.Name) for e in st.target.elts) else [st.target.id] if isinstance(st.target, ast.Name) else []
            if isinstance(pairs, tuple) and names:
                for item in pairs:                          # for old, new in reps: each pair, in turn
                    item = item if len(names) > 1 else (item,)
                    if isinstance(item, tuple) and len(item) == len(names):
                        self.env.update(zip(names, item))
                        self.body(st.body)
            else:
                for n in names:
                    self.env.pop(n, None)
                self.body(st.body)
            self.body(st.orelse)
            return
        if isinstance(st, (ast.With, ast.AsyncWith)):
            for item in st.items:
                self.calls(item.context_expr)
                if isinstance(item.optional_vars, ast.Name):
                    self.env.pop(item.optional_vars.id, None)
            self.body(st.body)
            return
        if isinstance(st, (ast.If, ast.While, ast.Try)):
            self.calls(getattr(st, "test", None))
            for part in ("body", "orelse", "finalbody"):
                self.body(getattr(st, part, []))
            for h in getattr(st, "handlers", []):
                self.body(h.body)
            return
        self.calls(st)
        if isinstance(st, ast.Assign):
            value = _fold(st.value, self.env)
            for t in st.targets:
                if isinstance(t, ast.Name):
                    self.env[t.id] = value
                elif isinstance(t, ast.Tuple) and isinstance(value, tuple) and len(value) == len(t.elts):
                    for e, v in zip(t.elts, value):
                        if isinstance(e, ast.Name):
                            self.env[e.id] = v
            for t in st.targets:
                for n in ast.walk(t):
                    if isinstance(n, ast.Name) and self.env.get(n.id) is None:
                        self.env.pop(n.id, None)

    def calls(self, node) -> None:
        """The calls in `node`, innermost first: what they replace, and what they write."""
        if node is None or isinstance(node, (ast.Lambda, ast.FunctionDef)):
            return
        for child in ast.iter_child_nodes(node):
            self.calls(child)
        if not isinstance(node, ast.Call):
            return
        f, args = node.func, node.args
        if isinstance(f, ast.Attribute) and f.attr == "replace" and len(args) >= 2:
            a, b = _fold(args[0], self.env), _fold(args[1], self.env)
            if isinstance(a, str) and isinstance(b, str) and a != b:
                self.pending.append((a, b))
        elif isinstance(f, ast.Name) and f.id == "open" and args:
            mode = args[1] if len(args) > 1 else next((k.value for k in node.keywords if k.arg == "mode"), None)
            mode = _fold(mode, self.env) if mode is not None else "r"
            if isinstance(mode, str) and WRITE_MODE.search(mode):
                self.target(_fold(args[0], self.env))
        elif isinstance(f, ast.Attribute) and f.attr in ("write_text", "write_bytes"):
            self.target(_fold(f.value, self.env))
        elif ast.unparse(f) in ("shutil.copy", "shutil.copyfile", "shutil.copy2", "shutil.move", "os.rename", "os.replace") \
                and len(args) == 2:
            self.target(_fold(args[1], self.env))
        elif isinstance(f, ast.Name) and f.id in self.helpers:
            h, given = self.helpers[f.id], {}
            for i, a in enumerate(args):
                if i < len(h["params"]):
                    given[h["params"][i]] = _fold(a, self.env)
            for k in node.keywords:
                given[k.arg] = _fold(k.value, self.env)
            for old, new in h["replaces"]:
                a, b = given.get(old, self.env.get(old)), given.get(new, self.env.get(new))
                if isinstance(a, str) and isinstance(b, str) and a != b:
                    self.pending.append((a, b))
            for w in h["writes"]:
                self.target(given[w] if w in given else self.env.get(w))

    def helper(self, fn) -> None:
        """A function the script defines: which of its names it replaces with which, and writes to."""
        h = {"params": [a.arg for a in fn.args.args], "replaces": [], "writes": []}
        for n in ast.walk(fn):
            if not isinstance(n, ast.Call):
                continue
            f, args = n.func, n.args
            if isinstance(f, ast.Attribute) and f.attr == "replace" and len(args) >= 2 \
                    and all(isinstance(a, ast.Name) for a in args[:2]):
                h["replaces"].append((args[0].id, args[1].id))
            elif isinstance(f, ast.Name) and f.id == "open" and len(args) > 1 and isinstance(args[0], ast.Name) \
                    and isinstance(args[1], ast.Constant) and WRITE_MODE.search(str(args[1].value)):
                h["writes"].append(args[0].id)
        self.helpers[fn.name] = h


def python_changes(code: str, cwd: str) -> List[tuple]:
    """The files a Python script writes, each with the replacements it made in it: [(path, [(old, new)])].
    Read, not run: a replacement counts when its two strings are constants (or names, lists and helper
    functions made of them), and goes to the next file the script writes -- or, when it writes one
    file only, to that one."""
    try:
        with warnings.catch_warnings():                       # a script's odd escapes ('\$'): not the log's to say
            warnings.simplefilter("ignore")
            tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return []
    s = _Script(cwd)
    s.body(tree.body)
    if s.pending and len(s.out) == 1:
        next(iter(s.out.values())).extend(s.pending)
    return list(s.out.items())


def _patch_files(text: str):
    """A codex apply_patch's files: [(path, "add"/"update"/"delete", hunks)], each hunk (old, new) lines."""
    out, cur, hunk = [], None, None
    for line in text.split("\n"):
        m = re.match(r"^\*\*\* (Add|Update|Delete) File: (.+)$", line)
        if m:
            cur = [m.group(2).strip(), m.group(1).lower(), []]
            out.append(cur)
            hunk = None
            continue
        if cur is None or line.startswith("*** "):
            continue
        if line.startswith("@@"):
            hunk = ([], [])
            cur[2].append(hunk)
            continue
        if hunk is None:
            hunk = ([], [])
            cur[2].append(hunk)
        if line.startswith("+"):
            hunk[1].append(line[1:])
        elif line.startswith("-"):
            hunk[0].append(line[1:])
        elif line.startswith(" ") or line == "":
            hunk[0].append(line[1:]); hunk[1].append(line[1:])
    return out


# ------------------------------------------------------------------ codex's code mode: the calls a script makes

CODE_MODE = "exec"          # codex's code-mode tool: a JavaScript script, which calls the others as `tools.<name>(...)`
TOOL_AT = re.compile(r"tools\s*\.\s*([A-Za-z_$][\w$]*)\s*\(")
PRINT_AT = re.compile(r"text\s*\(")
EXEC_COMMAND = "exec_command"   # codex's command tool, as a script calls it
#: The fields of what exec_command gives a script back, its result: what `text(r)` prints of it, as JSON (codex's
#: `text` prints a value that is not a string by JSON.stringify).
EXEC_RESULT = frozenset(("chunk_id", "wall_time_seconds", "exit_code", "session_id", "original_token_count", "output"))
#: codex's helpers but `text` that put something in a script's output -- or read a value another script stored (a
#: command's result, it may be): a script that calls one is not read for whose output it printed.
OTHER_OUTPUT = re.compile(r"(?<![\w$.])(?:notify|image|audio|generatedImage|yield_control|load)\s*\(")
BINDS = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*await\s+$")      # before `tools.<name>(`
GOVERNED = re.compile(r"\b(?:if|while|for|switch|catch|with)\s*$")     # before a `(...)`: a branch's or a loop's head
NAME = r"[A-Za-z_$][\w$]*"
RAW_TEMPLATE = re.compile(r"String\s*\.\s*raw\s*`")
TEMPLATE_VALUE = re.compile(rf"\s*(?:(?P<plain>{NAME})|JSON\s*\.\s*stringify\s*\(\s*(?P<quoted>{NAME})\s*\))\s*\}}")
DECLARATION = re.compile(rf"const\s+({NAME})\s*=\s*")
TRUNCATED = "Warning: truncated output"         # codex's head on a script's output cut to its token budget
KEY = re.compile(r"[A-Za-z_$][\w$]*|\d+")
NUMBER = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
WORDS = {"true": True, "false": False, "null": None, "undefined": None}
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}
SCRIPT_HEAD = re.compile(r"^Script (completed|failed|terminated|error|running)[^\n]*\n(?:Wall time[^\n]*\n)?"
                         r"(?:Output:\n\n?)?")


class _NotLiteral(Exception):
    """An argument a script does not write out: a variable, an expression, a template with ${...}."""


def _skip(s: str, i: int) -> int:
    """Where the string at s[i] (', " or `) ends -- a template's ${...} skipped whole -- read loosely:
    for finding the code around it, not its value."""
    q, i = s[i], i + 1
    while i < len(s):
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == q or (c == "\n" and q != "`"):
            return i + 1
        if q == "`" and s.startswith("${", i):
            depth, i = 1, i + 2
            while i < len(s) and depth:
                if s[i] in "'\"`":
                    i = _skip(s, i)
                    continue
                depth += {"{": 1, "}": -1}.get(s[i], 0)
                i += 1
            continue
        i += 1
    return i


def _code(s: str):
    """Each position of a script that is code, not in a string or a comment, in order."""
    i = 0
    while i < len(s):
        if s[i] in "'\"`":
            i = _skip(s, i)
        elif s.startswith("//", i):
            j = s.find("\n", i)
            i = len(s) if j < 0 else j
        elif s.startswith("/*", i):
            j = s.find("*/", i + 2)
            i = len(s) if j < 0 else j + 2
        else:
            yield i
            i += 1


def _space(s: str, i: int) -> int:
    """Past the spaces and comments at s[i]."""
    while i < len(s):
        if s[i].isspace():
            i += 1
        elif s.startswith("//", i):
            j = s.find("\n", i)
            i = len(s) if j < 0 else j
        elif s.startswith("/*", i):
            j = s.find("*/", i + 2)
            i = len(s) if j < 0 else j + 2
        else:
            break
    return i


def _string(s: str, i: int, *, raw: bool = False,
            template_strings: Optional[Dict[str, str]] = None) -> Tuple[str, int]:
    """Read a string. For direct wrapper recognition, allow templates built from known string constants.
    A String.raw template keeps its escapes."""
    q, i, out = s[i], i + 1, []
    while i < len(s):
        c = s[i]
        if c == q:
            text = "".join(out)
            if raw:
                return text.replace("\r\n", "\n").replace("\r", "\n"), i + 1
            try:                                         # a pair of \u escapes: the one character they are
                return text.encode("utf-16", "surrogatepass").decode("utf-16"), i + 1
            except UnicodeError:
                return text, i + 1
        if c == "\\" and i + 1 < len(s):
            e = s[i + 1]
            if raw:
                end = i + (3 if s.startswith("\r\n", i + 1) else 2)
                out.append(s[i:end])
                i = end
            elif e == "u" and s[i + 2:i + 3] == "{":
                end = s.index("}", i + 3)
                out.append(chr(int(s[i + 3:end], 16)))
                i = end + 1
            elif e in "ux":
                n = 4 if e == "u" else 2
                out.append(chr(int(s[i + 2:i + 2 + n], 16)))
                i += 2 + n
            elif e in "\r\n":                                  # a line continued
                i += 3 if s.startswith("\r\n", i + 1) else 2
            else:
                out.append(ESCAPES.get(e, e))
                i += 2
            continue
        if q == "`" and s.startswith("${", i):
            if template_strings is None:
                raise _NotLiteral
            value = TEMPLATE_VALUE.match(s, i + 2)
            if value is None:
                raise _NotLiteral
            quoted = value.group("quoted")
            literal = template_strings.get(quoted or value.group("plain"))
            if literal is None:
                raise _NotLiteral
            out.append(json.dumps(literal, ensure_ascii=False) if quoted else literal)
            i = value.end()
            continue
        if c == "\n" and q != "`":
            raise _NotLiteral
        out.append(c)
        i += 1
    raise _NotLiteral


def _literal(s: str, i: int, *, references: bool = False,
             template_strings: Optional[Dict[str, str]] = None) -> Tuple[Any, int]:
    """Read a literal and its end. With references, also accept bare identifiers (with unknown values)."""
    i = _space(s, i)
    c = s[i:i + 1]
    if c in ("'", '"', "`"):
        return _string(s, i, template_strings=template_strings)
    if references:
        raw = RAW_TEMPLATE.match(s, i)
        if raw:
            return _string(s, raw.end() - 1, raw=True, template_strings=template_strings)
    if c in ("{", "["):
        close, out, i = "}" if c == "{" else "]", {} if c == "{" else [], i + 1
        while True:
            i = _space(s, i)
            if s[i:i + 1] == close:
                return out, i + 1
            if c == "[":
                value, i = _literal(s, i, references=references, template_strings=template_strings)
                out.append(value)
            else:
                if s[i:i + 1] in ("'", '"'):
                    key, i = _string(s, i)
                else:
                    m = KEY.match(s, i)
                    if not m:
                        raise _NotLiteral                  # a spread, a computed key
                    key, i = m.group(0), m.end()
                i = _space(s, i)
                if s[i:i + 1] == ":":
                    out[key], i = _literal(s, i + 1, references=references, template_strings=template_strings)
                elif references and s[i:i + 1] in (",", "}") and re.fullmatch(NAME, key):
                    out[key] = None                        # shorthand
                else:
                    raise _NotLiteral
            i = _space(s, i)
            if s[i:i + 1] == ",":
                i += 1
            elif s[i:i + 1] != close:
                raise _NotLiteral                          # an expression: "a" + b
    m = NUMBER.match(s, i)
    if m:
        number = float(m.group(0))
        return int(number) if number.is_integer() and "." not in m.group(0) else number, m.end()
    m = KEY.match(s, i)
    if m and (m.group(0) in WORDS or references and re.fullmatch(NAME, m.group(0))):
        return WORDS.get(m.group(0)), m.end()
    raise _NotLiteral


def _after(s: str, i: int) -> bool:
    """Whether s[i] starts a name of its own: not the end of a longer one, or a property (`x.tools`)."""
    return i == 0 or not (s[i - 1].isalnum() or s[i - 1] in "_$.")


def _tools_at(s: str) -> List[Tuple[int, Any]]:
    """Where a script calls a tool (`tools.<name>(`), each with its match, in the order written."""
    out = []
    for i in _code(s):
        m = TOOL_AT.match(s, i)
        if m and _after(s, i):
            out.append((i, m))
    return out


def _literal_fields(s: str, i: int, fields: Tuple[str, ...]) -> Dict[str, Optional[str]]:
    """Read selected string fields of an object whose other values may be computed.
    Keep unknown values as None so an override cannot expose an earlier literal."""
    i = _space(s, i)
    if s[i:i + 1] != "{":
        return {}
    args = s[i:]
    out: Dict[str, Optional[str]] = {}
    start, depth = 1, 0
    for at in _code(args):
        c = args[at]
        if c == "/":
            return {}  # a regex literal may contain characters this scanner would treat as delimiters
        if depth == 1 and c in ",}":
            field = _literal_field(args[start:at])
            if field is None:
                return {}  # spread, a computed key, or other syntax that could change a known field
            name, value = field
            if name in fields:
                out[name] = value
            start = at + 1
            if c == "}":
                end = _space(args, start)
                return out if args[end:end + 1] in (")", ",") else {}
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
    return {}


def _literal_field(field: str) -> Optional[Tuple[str, Optional[str]]]:
    i = _space(field, 0)
    if i == len(field):
        return "", None
    name = ""
    try:
        if field[i:i + 1] in ("'", '"'):
            name, i = _string(field, i)
        else:
            m = KEY.match(field, i)
            if not m:
                return None
            name, i = m.group(), m.end()
        i = _space(field, i)
        if field[i:i + 1] != ":":
            return (name, None) if i == len(field) else None  # shorthand, or a method we cannot classify
        i = _space(field, i + 1)
        raw = RAW_TEMPLATE.match(field, i)
        value, end = _string(field, raw.end() - 1, raw=True) if raw else _literal(field, i)
        return name, value if isinstance(value, str) and _space(field, end) == len(field) else None
    except (_NotLiteral, ValueError, IndexError, OverflowError):
        return name, None


def script_calls(script: str) -> List[Tuple[str, Any]]:
    """The tools a codex code-mode script calls (`tools.<name>(...)`), in the order written: (name, its
    argument -- a string, or an object of literals), the argument None where the script does not write it
    out (a variable, an expression, a template with ${...}). Keep literal program fields and shell command
    previews even when other arguments are computed. A call in a loop is listed once."""
    s, out = script if isinstance(script, str) else "", []
    for _, m in _tools_at(s):
        name = m.group(1)
        try:
            arg, end = _literal(s, m.end())
            end = _space(s, end)
            if s[end:end + 1] not in (")", ","):
                raise _NotLiteral                          # "cat " + name
        except (_NotLiteral, ValueError, IndexError, OverflowError, RecursionError):
            arg = None
            if name.split("__")[-1] in ("galaxia_exec", "lighthouse_exec"):   # (its name since the rename to Lighthouse)
                fields = _literal_fields(s, m.end(), ("code", "description"))
                arg = {k: v for k, v in fields.items() if v is not None} or None
            elif name == EXEC_COMMAND:
                fields = _literal_fields(s, m.end(), ("cmd", "command", "description"))
                # The exact working directory may be unknown. Use this text for display only.
                command = fields.get("command", fields.get("cmd"))
                arg = {k: v for k, v in {"command_preview": command, "description": fields.get("description")}.items()
                       if v is not None} or None
        out.append((name, arg))
    return out


def direct_tool_calls(script: str) -> List[Tuple[str, Any]]:
    """Read the names and arguments of a script consisting entirely of direct, awaited tool calls.
    Bare references may stand in for argument values. Templates may interpolate a preceding literal string
    directly or with JSON.stringify. A single call may also bind and print its result. Return [] for any other
    JavaScript."""
    calls: List[Tuple[str, Any]] = []
    pos, binding = _space(script, 0), None
    strings: Dict[str, str] = {}
    # Read leading literal declarations, such as a command inserted into Python source.
    while declaration := DECLARATION.match(script, pos):
        name = declaration.group(1)
        if name in ("tools", "text", "String", "JSON"):
            return []
        try:
            value, end = _literal(script, declaration.end(), references=True)
        except (_NotLiteral, ValueError, IndexError, OverflowError, RecursionError):
            break
        end = _space(script, end)
        if script[end:end + 1] != ";":
            break
        if isinstance(value, str):
            strings[name] = value
        pos = _space(script, end + 1)
    for at, tool in _tools_at(script):
        start = re.fullmatch(rf"(?:(?:const|let|var)\s+({NAME})\s*=\s*)?await\s+", script[pos:at])
        if start is None:
            return []
        try:
            args, end = _literal(script, tool.end(), references=True, template_strings=strings)
        except (_NotLiteral, ValueError, IndexError, OverflowError, RecursionError):
            return []
        end = _space(script, end)
        if script[end:end + 1] != ")":
            return []
        pos = _space(script, end + 1)
        calls.append((tool.group(1), args))
        binding = start.group(1)
        if binding == "JSON":
            return []
        if binding is not None:
            strings.pop(binding, None)
        if pos == len(script):
            return calls
        if script[pos] != ";":
            return []
        pos = _space(script, pos + 1)
    if pos == len(script):
        return calls
    if len(calls) == 1 and binding and binding != "text" and re.fullmatch(
            rf"text\s*\(\s*{re.escape(binding)}(?:\s*\.\s*content)?\s*\)\s*;?\s*", script[pos:]):
        return calls
    return []


def _inside(s: str, i: int) -> str:
    """What is between the parenthesis at s[i] and the one that closes it."""
    depth, j = 0, i
    while j < len(s):
        c = s[j]
        if c in "'\"`":
            j = _skip(s, j)
            continue
        depth += {"(": 1, ")": -1}.get(c, 0)
        if depth == 0:
            return s[i + 1:j]
        j += 1
    return s[i + 1:]


def _depths(s: str) -> Dict[int, int]:
    """Each code position of a script, and how deep it is in (), [] and {} -- 0: its top level."""
    out, depth = {}, 0
    for i in _code(s):
        if s[i] in ")]}":
            depth -= 1
        out[i] = depth
        if s[i] in "([{":
            depth += 1
    return out


def _runs_once(s: str, i: int, depths: Dict[int, int]) -> bool:
    """Whether a statement of the script's top level starts at s[i], one it runs once, in its turn: at depth 0, at the
    script's start or after a `;`, a `}` or a `)` -- not an `if (...)`'s, a loop's or the like's (an `else`, a `do`, an
    arrow's `=>` before it are none of these: not once)."""
    if depths.get(i) != 0:
        return False
    j = max((k for k in depths if k < i and not s[k].isspace()), default=None)
    if j is None or s[j] in ";}":
        return True
    if s[j] != ")":
        return False
    level = 0
    for k in sorted((k for k in depths if k <= j), reverse=True):        # the `(` that `)` closes
        level += {")": 1, "(": -1}.get(s[k], 0)
        if level == 0:
            return not GOVERNED.search(s[:k])
    return False


def _bound(s: str, at: int, depths: Dict[int, int]) -> Optional[str]:
    """The name a tool's result is kept under, the call at s[at] (`const r = await tools.exec_command(...)`), a
    statement of the top level run once -- the name given no other value anywhere in the script (`r = ...`, `r += ...`,
    `r.output = ...`); else None."""
    m = BINDS.search(s, 0, at)
    if not m or m.end() != at or not _runs_once(s, m.start(), depths):
        return None
    name = m.group(1)
    sets = re.compile(rf"(?<![\w$.]){re.escape(name)}\s*(?:\.\s*output\s*)?(?:[-+*/%]?=(?!=)|\+\+|--)")
    if [k for k in (x.start() for x in sets.finditer(s)) if k in depths] != [m.start(1)]:
        return None
    return name


def printed_output(script: str, printed: str) -> Dict[int, str]:
    """Whose output a codex script printed, exactly -- {the call (its index among `script_calls`): its output} -- or
    {}: none told. Told only where nothing else can be in what it printed: the script prints once (one `text(...)`;
    none of codex's other helpers that put out something), in a statement of its top level run once, and that print is
    - `text(r.output)`, `r` the result of a command (`const r = await tools.exec_command(...)`, run once, never given
      another value): all it printed is that command's output -- whatever other tools the script calls (chat_say, a
      patch, an app's tool), which print nothing;
    - `text((await tools.exec_command(...)).output)`, the one call in the print: the same;
    - `text(JSON.stringify({ls: r.output, ...}))`, the object written out (`_keyed_output`): its value at `ls` -- and
      so for each command's output in it, each at a key of its own;
    - the script's one command's result itself, as JSON: `text(r)`, `text(JSON.stringify(r))`, `text(JSON.stringify({
      shell: r, ...}))` -- `r` named in it (or the command called in it), `.output` nowhere in it (a command's own
      output printed is never read as JSON): the one result object in what it printed (EXEC_RESULT's fields, its output
      and its time among them), its output.
    What it printed cut to its budget (codex's TRUNCATED head) is no one's whole output. Anything else, not told: an
    unknown form is never a guess."""
    s = script if isinstance(script, str) else ""
    if not isinstance(printed, str) or printed.startswith(TRUNCATED):
        return {}
    depths = _depths(s)
    code = "".join(s[i] for i in depths)
    prints = [i for i in depths if PRINT_AT.match(s, i) and _after(s, i)]
    if len(prints) != 1 or OTHER_OUTPUT.search(code) or not _runs_once(s, prints[0], depths):
        return {}
    tools = _tools_at(s)
    commands = [n for n, (_, m) in enumerate(tools) if m.group(1) == EXEC_COMMAND]
    opens = PRINT_AT.match(s, prints[0]).end() - 1
    arg = _inside(s, opens)
    within = [n for n, (i, _) in enumerate(tools) if opens < i <= opens + len(arg)]
    named: Dict[str, int] = {}                                       # a command's result's name: the command
    for n in commands:
        name = _bound(s, tools[n][0], depths)
        if name is not None:
            named[name] = n
    said = arg.strip()
    m = re.fullmatch(rf"({NAME})\s*\.\s*output", said)
    if m:
        n = named.get(m.group(1))
        return {} if n is None or within else {n: printed}
    if re.fullmatch(r"\(\s*await\s+tools\s*\.\s*exec_command\s*\([\s\S]*\)\s*\)\s*\.\s*output", said):
        return {within[0]: printed} if len(within) == 1 and within[0] in commands else {}
    keyed = _keyed_output(said, named)
    if keyed is not None:
        try:
            value = json.loads(printed)
        except ValueError:
            return {}
        got = {n: value.get(key) for n, key in keyed.items()} if isinstance(value, dict) and not within else {}
        return got if got and all(isinstance(v, str) for v in got.values()) else {}
    arg_code = "".join(s[i] for i in range(opens + 1, opens + 1 + len(arg)) if i in depths)
    if len(commands) != 1 or re.search(r"\.\s*output\b", arg_code):
        return {}
    n = commands[0]
    mentioned = n in within or any(v == n and re.search(rf"(?<![\w$.]){re.escape(k)}(?![\w$])(?!\s*\.)", arg_code)
                                   for k, v in named.items())
    if not mentioned:
        return {}
    try:
        value = json.loads(printed)
    except ValueError:
        return {}
    found: List[str] = []

    def walk(v: Any) -> None:
        if isinstance(v, dict):
            if v and set(v) <= EXEC_RESULT and isinstance(v.get("output"), str) and "wall_time_seconds" in v:
                found.append(v["output"])
                return
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(value)
    return {n: found[0]} if len(found) == 1 else {}


def _closing(s: str, i: int) -> Optional[int]:
    """Where the bracket that closes the one at s[i] (`(`, `[` or `{`) is, strings skipped; None: not closed."""
    depth, j = 0, i
    while j < len(s):
        c = s[j]
        if c in "'\"`":
            j = _skip(s, j)
            continue
        depth += 1 if c in "([{" else -1 if c in ")]}" else 0
        if depth == 0:
            return j
        j += 1
    return None


def _keyed_output(said: str, named: Dict[str, int]) -> Optional[Dict[int, str]]:
    """A print of `JSON.stringify({key: r.output, ...})` (`said`, the print's argument; `named`, the commands' results'
    names): {each command whose output is printed in it: the key it is at} -- the object written out, its keys plain
    and each once, no spread, no comment, no replacer (`, null, 2` at most), a command's output at one key at most;
    else None."""
    m = re.match(r"JSON\s*\.\s*stringify\s*\(\s*", said)
    if not m or not said.endswith(")") or "//" in said or "/*" in said or said[m.end():m.end() + 1] != "{":
        return None
    close = _closing(said, m.end())
    if close is None or not re.fullmatch(r"\s*(?:,\s*(?:null|undefined)\s*(?:,\s*\d+\s*)?)?\)", said[close + 1:]):
        return None
    body, entries, start, depth, j = said[m.end() + 1:close], [], 0, 0, 0
    while j < len(body):                                       # its entries: split at its own commas
        c = body[j]
        if c in "'\"`":
            j = _skip(body, j)
            continue
        depth += 1 if c in "([{" else -1 if c in ")]}" else 0
        if c == "," and depth == 0:
            entries.append(body[start:j])
            start = j + 1
        j += 1
    entries.append(body[start:])
    keys, found = [], []
    for entry in (e.strip() for e in entries):
        if not entry:
            continue
        e = re.fullmatch(rf"({NAME}|\"[\w$ .-]*\"|'[\w$ .-]*')\s*:\s*([\s\S]+)|({NAME})", entry)
        if not e:
            return None                                        # a spread, a computed key, a method
        key = (e.group(1) or e.group(3)).strip("\"'")
        keys.append(key)
        v = re.fullmatch(rf"({NAME})\s*\.\s*output", (e.group(2) or "").strip())
        if v and v.group(1) in named:
            found.append((named[v.group(1)], key))
    commands = [n for n, _ in found]
    if not found or len(set(keys)) != len(keys) or len(set(commands)) != len(commands):
        return None
    return dict(found)


def own_output(result: Any) -> bool:
    """Whether a script's call's result (`opened_script`'s) is its own output -- not the script's whole output, the
    call's somewhere in it."""
    return not (isinstance(result, tuple) and len(result) > 2 and result[2] is False)


def script_output(text: str) -> Tuple[str, Optional[str]]:
    """What a code-mode script printed, without codex's head before it, and how the script ended:
    "completed", "failed" (failed, terminated, an error), "running" (it yielded, still at work), or None
    when the text has no head."""
    m = SCRIPT_HEAD.match(text or "")
    if not m:
        return text or "", None
    how = m.group(1)
    return text[m.end():], "completed" if how == "completed" else "running" if how == "running" else "failed"


def opened_script(call_id: str, script: str, result: Optional[Tuple[str, bool]] = None) -> List[tuple]:
    """A code-mode call as the calls its script makes, each a call of its own: [(id, name, input, result)]
    -- one call keeps the script's id, several are each `<id>#<n>`; none found: []. `result`, the script's
    (text, failed), gives each its own, once the script completed: to the command whose output it printed, exactly
    (`printed_output`), that output; to any other command, (what the script printed, failed, False) -- not its own:
    its output is somewhere in it, or not, where is not known (`own_output`); to any other call, "". The script
    failed or still at work: "" to each, failed when it failed."""
    calls = script_calls(script)
    if not calls:
        return []
    text, how = script_output(result[0]) if result else ("", None)
    failed = bool(result and (result[1] or how == "failed"))
    told = printed_output(script, text) if how == "completed" else {}
    out = []
    for n, (name, arg) in enumerate(calls):
        got: Optional[tuple] = None
        if result is not None:
            got = (told[n], failed) if n in told else \
                (text, failed, False) if how == "completed" and text and name == EXEC_COMMAND else ("", failed)
        out.append((call_id if len(calls) == 1 else f"{call_id}#{n + 1}", name, arg, got))
    return out
