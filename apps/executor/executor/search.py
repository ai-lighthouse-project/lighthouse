"""The executor's search (DESIGN.md, "Step 23", 4): ripgrep where it is installed (RG), else Python's own -- the same
answers either way, but that ripgrep leaves out what .gitignore names and Python's walk does not read it (both leave
out hidden files and folders, .git among them, and binary files).

    grep {pattern, path?, glob?, type?, ignore_case?, multiline?, hidden?, files?, count?, context?, before?,
          after?, skip?, max?, call?}
        lines matching `pattern` (a regular expression) in the files under `path` (one file, or a folder; the
        instance's folder by default) whose names match `glob` -- and are of `type` (TYPES: py, ts, md, ...) --
        -> {matches: [{path, line, text, before?, after?}], cut?}: `before` and `after` the lines around each match
        (`context` both, `before`, `after` each: how many); `multiline`, a match may span lines (its `text` those
        lines); `hidden`, hidden files and folders searched too (never .git); `files`, the files alone -> {files:
        [...], cut?}; `count`, how many matching lines each file has -> {counts: [{path, count}], cut?}. In path
        order: `skip` the first so many, then at most `max` (MOST): `cut`, how many more
    glob {pattern, path?, max?, call?}
        the files under `path` whose path from it matches `pattern` (`*` within a folder's name, `**` across folders,
        `?`, `[...]`), newest first -> {files: [...], cut?}

What each found is recorded (`file_touched`, how "hit"): a file's matching lines, or its name listed."""
import fnmatch
import json
import os
import re
import shutil
import subprocess
from typing import Any, Dict, Iterator, List, Optional, Tuple

from lighthouse_app import Invalid, NotFound

from . import places, records

MOST = 1000                # the most matches (or files) one search answers
TEXT_CHARS = 2000          # the most of a matching line shown
MOST_RECORDED = 200        # the most files one search records
RG: Optional[str] = shutil.which("rg")
MOST_AROUND = 50           # the most lines before or after a match one search shows
#: grep's `type`: a kind of file by its names' patterns (ripgrep's own types' names where they have one).
TYPES = {"py": ["*.py", "*.pyi"], "js": ["*.js", "*.mjs", "*.cjs", "*.jsx"], "ts": ["*.ts", "*.tsx", "*.mts", "*.cts"],
         "json": ["*.json"], "md": ["*.md", "*.markdown"], "html": ["*.html", "*.htm"],
         "css": ["*.css", "*.scss", "*.sass", "*.less"], "sh": ["*.sh", "*.bash", "*.zsh"], "yaml": ["*.yaml", "*.yml"],
         "toml": ["*.toml"], "rust": ["*.rs"], "go": ["*.go"], "java": ["*.java"], "c": ["*.c", "*.h"],
         "cpp": ["*.cpp", "*.cc", "*.cxx", "*.hpp", "*.hh", "*.h"], "tex": ["*.tex", "*.bib", "*.sty", "*.cls"],
         "txt": ["*.txt"], "sql": ["*.sql"], "ruby": ["*.rb"], "swift": ["*.swift"], "kotlin": ["*.kt", "*.kts"]}
TYPE_NAMES = {"python": "py", "javascript": "js", "typescript": "ts", "markdown": "md", "rs": "rust", "rb": "ruby",
              "yml": "yaml", "shell": "sh", "bash": "sh", "latex": "tex", "c++": "cpp"}


def _root(here, args: dict) -> places.Place:
    p = places.place(here, args.get("path") or places.folder_of(here))
    if not os.path.exists(p.real):
        raise NotFound(f"{p.path}: nothing there")
    return p


def _most(args: dict) -> int:
    return max(1, min(int(args.get("max") or MOST), 100_000))


def _hidden(name: str) -> bool:
    return name.startswith(".")


def _walk(top: str, hidden: bool = False) -> Iterator[str]:
    """Every file under `top` (itself, if a file), hidden ones and folders left out (`hidden`: .git alone), in a
    steady order."""
    if os.path.isfile(top):
        yield top
        return
    for folder, dirs, names in os.walk(top):
        dirs[:] = sorted(d for d in dirs if d != ".git" and (hidden or not _hidden(d)))
        for n in sorted(names):
            if hidden or not _hidden(n):
                yield os.path.join(folder, n)


def _glob_matches(pattern: str, rel: str) -> bool:
    """Whether `rel` (a path from where the search began) is `glob`'s, as ripgrep's --glob takes one: a pattern with
    no "/" matches a file's name, wherever it is."""
    if "/" not in pattern.strip("/"):
        return fnmatch.fnmatchcase(os.path.basename(rel), pattern)
    return bool(translate(pattern.lstrip("/")).match(rel))


def translate(pattern: str) -> "re.Pattern":
    """A path pattern as a regular expression: `**/` any folders (none too), `**` anything, `*` and `?` within one
    name, `[...]` one of."""
    out, i = "", 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif c == "*":
            out, i = out + "[^/]*", i + 1
        elif c == "?":
            out, i = out + "[^/]", i + 1
        elif c == "[":
            j = pattern.find("]", i + 2)
            if j < 0:
                out, i = out + re.escape(c), i + 1
            else:
                body = pattern[i + 1:j]
                out, i = out + "[" + ("^" + body[1:] if body.startswith("!") else body) + "]", j + 1
        else:
            out, i = out + re.escape(c), i + 1
    return re.compile(out + r"\Z")


def _binary(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            return b"\x00" in fh.read(8192)
    except OSError:
        return True


class _Asked:
    """What one grep asks (module doc): its options, checked."""

    def __init__(self, args: dict):
        pattern = args.get("pattern")
        if not isinstance(pattern, str) or not pattern:
            raise Invalid("pattern: a regular expression, please")
        self.pattern = pattern
        self.ignore_case, self.files, self.count = bool(args.get("ignore_case")), bool(args.get("files")), \
            bool(args.get("count"))
        if self.files and self.count:
            raise Invalid("files or count, not both")
        self.multiline, self.hidden = bool(args.get("multiline")), bool(args.get("hidden"))
        if not self.multiline and ("\n" in pattern or re.search(r"(?<!\\)\\n", pattern)):
            raise Invalid("pattern: a newline in it matches across lines: give multiline: true")
        self.glob: Optional[str] = args.get("glob") or None
        kind = args.get("type")
        if kind is not None:
            kind = TYPE_NAMES.get(str(kind).lower(), str(kind).lower())
            if kind not in TYPES:
                raise Invalid(f"type: one of {', '.join(sorted(TYPES))}")
        self.type_globs: Optional[List[str]] = TYPES[kind] if kind else None
        around = _lines(args, "context", 0)
        self.before, self.after = _lines(args, "before", around), _lines(args, "after", around)
        skip = args.get("skip")
        if skip is not None and (isinstance(skip, bool) or not isinstance(skip, int) or skip < 0):
            raise Invalid("skip: how many to pass over first, 0 or more")
        self.skip, self.most = int(skip or 0), _most(args)

    def kept(self, rel: str) -> bool:
        """Whether a file (its path from where the search began) is searched: its `glob`'s and its `type`'s."""
        if self.glob and not _glob_matches(self.glob, rel):
            return False
        return self.of_type(rel)

    def of_type(self, path: str) -> bool:
        return not self.type_globs or any(fnmatch.fnmatchcase(os.path.basename(path), g) for g in self.type_globs)


def _lines(args: dict, name: str, default: int) -> int:
    value = args.get(name)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise Invalid(f"{name}: how many lines, 0 or more")
    return min(value, MOST_AROUND)


def _cut(text: str) -> str:
    return text.rstrip("\r")[:TEXT_CHARS]


class _Found:
    """A search's finds, in path order: each file's matches (first line, last line), and the lines around them it
    knows (line -> text) -- kept from `skip` on, at most `most`; `more`, how many past them."""

    def __init__(self, asked: _Asked):
        self.asked = asked
        self.seen = 0
        self.more = 0
        self.out: list = []

    def full(self) -> bool:
        return len(self.out) >= self.asked.most

    def take(self, item) -> None:
        self.seen += 1
        if self.seen <= self.asked.skip:
            return
        if self.full():
            self.more += 1
        else:
            self.out.append(item)

    def file(self, path: str, spans: List[Tuple[int, int]], lines: Dict[int, str]) -> None:
        """One file's matches (each its first and last line) and the lines it knows -> its items."""
        a = self.asked
        if not spans:
            return
        if a.files:
            return self.take(path)
        if a.count:
            return self.take({"path": path, "count": len(spans)})
        for first, last in spans:
            item: Dict[str, Any] = {"path": path, "line": first,
                                    "text": _cut("\n".join(lines.get(n, "") for n in range(first, last + 1)))}
            if a.before:
                item["before"] = [_cut(lines[n]) for n in range(max(1, first - a.before), first) if n in lines]
            if a.after:
                item["after"] = [_cut(lines[n]) for n in range(last + 1, last + a.after + 1) if n in lines]
            self.take(item)


def _path_order(path: str) -> List[str]:
    return path.split(os.sep)


def _python_grep(top: str, asked: _Asked) -> _Found:
    found = _Found(asked)
    try:
        regex = re.compile(asked.pattern, (re.IGNORECASE if asked.ignore_case else 0) |
                           (re.MULTILINE if asked.multiline else 0))
    except re.error as exc:
        raise Invalid(f"pattern: {exc}") from None
    for path in sorted(_walk(top, asked.hidden), key=_path_order):
        rel = os.path.relpath(path, top) if os.path.isdir(top) else os.path.basename(path)
        if not asked.kept(rel) or _binary(path):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace", newline="") as fh:
                text = fh.read()
        except OSError:
            continue
        lines = text.split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        spans: List[Tuple[int, int]] = []
        if asked.multiline:
            for hit in regex.finditer(text):
                first = text.count("\n", 0, hit.start()) + 1
                last = min(first + text.count("\n", hit.start(), max(hit.start(), hit.end() - 1)),
                           max(first, len(lines)))
                if spans and first <= spans[-1][1]:       # (on a line the one before ends on: one match, as rg says it)
                    spans[-1] = (spans[-1][0], max(last, spans[-1][1]))
                else:
                    spans.append((first, last))
        else:
            spans = [(n, n) for n, line in enumerate(lines, 1) if regex.search(line)]
        found.file(path, spans, {n: line for n, line in enumerate(lines, 1)})
    return found


def _rg_grep(top: str, asked: _Asked) -> _Found:
    argv = [RG, "--no-config", "--color", "never", "--sort", "path", "--json"] + \
        (["-i"] if asked.ignore_case else []) + (["-U"] if asked.multiline else []) + \
        (["--hidden", "--glob", "!.git"] if asked.hidden else []) + \
        (["--glob", asked.glob] if asked.glob else []) + \
        ([a for g in asked.type_globs for a in ("--type-add", f"asked:{g}")] + ["--type", "asked"]
         if asked.type_globs and not asked.glob else []) + \
        (["-B", str(asked.before)] if asked.before and not (asked.files or asked.count) else []) + \
        (["-A", str(asked.after)] if asked.after and not (asked.files or asked.count) else []) + \
        ["-e", asked.pattern, "--", "." if os.path.isdir(top) else os.path.basename(top)]
    # (run from the search's folder, so a glob with a "/" is from there, as the Python search reads it: ripgrep
    # matches no such glob against an absolute path's)
    where = top if os.path.isdir(top) else os.path.dirname(top)
    got = subprocess.run(argv, capture_output=True, timeout=120, cwd=where)
    if got.returncode not in (0, 1):
        raise Invalid(f"grep: {got.stderr.decode('utf-8', 'replace').strip()[:500]}")
    found = _Found(asked)
    path, spans, lines = None, [], {}
    for raw in got.stdout.decode("utf-8", "replace").splitlines():
        msg = json.loads(raw)
        kind, d = msg.get("type"), msg.get("data") or {}
        if kind == "begin":
            path, spans, lines = os.path.normpath(os.path.join(where, (d.get("path") or {}).get("text", ""))), [], {}
        elif kind in ("match", "context"):
            first = d.get("line_number") or 0
            got_lines = (d.get("lines") or {}).get("text") or ""
            parts = got_lines.split("\n")
            if parts and parts[-1] == "":
                parts.pop()
            for i, line in enumerate(parts):
                lines[first + i] = line
            if kind == "match":
                spans.append((first, first + max(0, len(parts) - 1)))
        elif kind == "end" and path is not None:
            if asked.of_type(path):                       # (a glob given too: ripgrep takes a file its glob names
                found.file(path, spans, lines)            # whatever its type, so its type is checked here)
            path = None
    return found


def grep(here, args: dict, caller) -> dict:
    asked = _Asked(args)
    root = _root(here, args)
    found = _rg_grep(root.path, asked) if RG else _python_grep(root.path, asked)
    cut = {"cut": found.more} if found.more else {}
    call = records.call_id(args)
    if asked.files or asked.count:
        listed = found.out if asked.files else [c["path"] for c in found.out]
        records.insert(here, caller, [records.touched(call, f, "hit", {"listed": True})
                                      for f in listed[:MOST_RECORDED]])
        return {"files": found.out, **cut} if asked.files else {"counts": found.out, **cut}
    hits: dict = {}
    for m in found.out:
        if m["path"] in hits or len(hits) < MOST_RECORDED:
            hits.setdefault(m["path"], []).append([m["line"], m["text"][:records.LINE_CHARS]])
    records.insert(here, caller, [records.touched(call, path, "hit", {"hits": h[:records.MAX_LINES]})
                                  for path, h in hits.items()])
    return {"matches": found.out, **cut}


def _listed(top: str) -> Iterator[str]:
    """The files under `top`: ripgrep's list (what .gitignore names left out), else the walk's."""
    if RG and os.path.isdir(top):
        got = subprocess.run([RG, "--no-config", "--files", "--", top], capture_output=True, timeout=120)
        if got.returncode in (0, 1):
            yield from got.stdout.decode("utf-8", "replace").splitlines()
            return
    yield from _walk(top)


def glob(here, args: dict, caller) -> dict:
    pattern = args.get("pattern")
    if not isinstance(pattern, str) or not pattern:
        raise Invalid("pattern: a path pattern (`**/*.py`), please")
    root = _root(here, args)
    regex = translate(pattern.lstrip("/"))
    found: List[Tuple[float, str]] = []
    for path in _listed(root.path):
        rel = os.path.relpath(path, root.path)
        if regex.match(rel):
            try:
                found.append((os.stat(path).st_mtime, path))
            except OSError:
                continue
    found.sort(key=lambda f: (-f[0], f[1]))
    most = _most(args)
    shown = [p for _, p in found[:most]]
    call = records.call_id(args)
    records.insert(here, caller, [records.touched(call, f, "hit", {"listed": True}) for f in shown[:MOST_RECORDED]])
    return {"files": shown, **({"cut": len(found) - most} if len(found) > most else {})}
