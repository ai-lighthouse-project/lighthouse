"""rename_c1.py: stage C1 of renaming Galaxia to Lighthouse (RENAME.md): text that names the command says `lighthouse`.
Run from the root of a checkout after stage B (rename_b.py); rerunnable (a second run changes nothing). Then it runs
every generator and Prettier on the changed front-end files, as rename_b.py does.

`galaxia <subcommand>` -> `lighthouse <subcommand>` (`galaxia start`, `galaxia agents send`, `galaxia --home DIR`,
`galaxia [start]`, `galaxia <harness>`...),
wherever it is prose: Python's comments and strings (by its tokenizer), TypeScript/JavaScript's comments, strings and
JSX text (by the TypeScript parser: ts_replace.cjs with rules_c1.cjs), and whole Markdown, text, JSON and TOML files.
`galaxia` stays a command (the same entry point), so a command the code runs keeps working either way.

Left as they are: `galaxia actors` (the command's name before the agent rename), a text matching the messages stored
before the rename (a line with "you asked with" or "answer it with": readers of those match both names, by hand), the
package (galaxia/, galaxia.cli, galaxia_app), the bare word `galaxia`, shell scripts and CI workflows (they run it).

    python3 tools/rename/rename_c1.py [--dry-run] [--docs-only]   # Python 3.12 or newer, from the checkout's root,
                                                                    # after pnpm install

--docs-only, for an app's repository (run there, from its root, with this script's path): the command renamed in its
docs alone (Markdown, text) -- what its agents read keeps `galaxia <command>`, which every platform has, since an app
is installed on platforms from before stage C1 too. rename_b.py runs in one as it is (it skips the generators it does
not find).
"""

import io
import os
import re
import subprocess
import sys
import tokenize

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rename_b  # noqa: E402  (its file lists, its generators and Prettier)

# the same rule as rules_c1.cjs
SUBS = ("start|stop|restart|status|home|agents|apps|ls|tasks|groups|config|attach|machines|client|update|server|help|"
        "claude|codex|agy|opencode|pi|--home|--help")
CMD = re.compile(rf"(?<![\w./$@:-])galaxia(?= (?:(?:{SUBS})(?![\w-])|\[|<[a-z]))")   # (also `galaxia [start]`, `galaxia <harness>`)
STORED = re.compile(r"you asked with|answer it with")
WHOLE_FILES = {".md", ".txt", ".rst", ".json", ".toml"}


def cmd(s):
    return s if STORED.search(s) else CMD.sub("lighthouse", s)


def python_prose(text):
    """`text` (Python) with CMD applied in its comments and strings only (by its tokenizer's positions), a line of a
    string at a time (STORED is a line's)."""
    lines = text.splitlines(keepends=True)
    starts = [0]
    for ln in lines:
        starts.append(starts[-1] + len(ln))
    spans = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tokenize.tok_name[tok.type] in ("COMMENT", "STRING", "FSTRING_MIDDLE"):
                spans.append((starts[tok.start[0] - 1] + tok.start[1], starts[tok.end[0] - 1] + tok.end[1]))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return None
    out, last = [], 0
    for a, b in sorted(spans):
        if a < last:
            continue
        out.append(text[last:a])
        out.append("".join(cmd(line) for line in text[a:b].splitlines(keepends=True)))
        last = b
    out.append(text[last:])
    return "".join(out)


def main():
    if sys.version_info < (3, 12):
        sys.exit("run with Python 3.12 or newer (e.g. ~/workspace/galaxia/.venv/bin/python)")
    dry = "--dry-run" in sys.argv
    # (an app's repository: its docs alone -- what its agents read keeps `galaxia <command>`, which every platform has,
    # where `lighthouse` came with stage C1: an app is installed on platforms of either side)
    docs_only = "--docs-only" in sys.argv
    files = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout.decode().split("\0")
    scripts, changed, unread = [], 0, []
    for path in filter(None, files):
        if rename_b.SKIP.search(path) or path in rename_b.GENERATORS or not os.path.isfile(path) or os.path.islink(path):
            continue
        ext = os.path.splitext(path)[1].lower()
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except (UnicodeDecodeError, OSError):
            continue
        if not CMD.search(text) or docs_only and ext not in (".md", ".rst", ".txt"):
            continue
        new = text
        if ext in rename_b.PYTHON:
            got = python_prose(text)
            if got is None:
                unread.append(path)
            else:
                new = got
        elif ext in rename_b.SCRIPT:
            scripts.append(path)
        elif ext in WHOLE_FILES or os.path.basename(path) == "README":
            new = rename_b.kept_apart(text, lambda t: "".join(cmd(line) for line in t.splitlines(keepends=True)))
        if new != text:
            changed += 1
            if not dry:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(new)
    if scripts and not dry:
        got = subprocess.run(["node", os.path.join(HERE, "ts_replace.cjs")], input="\n".join(scripts), text=True,
                             capture_output=True, env={**os.environ, "TYPESCRIPT": rename_b.TYPESCRIPT,
                                                       "RULES": os.path.join(HERE, "rules_c1.cjs")})
        if got.returncode:
            sys.exit(got.stderr)
        changed += len(got.stdout.splitlines())
    print(f"{'would change' if dry else 'changed'} {changed} files ({len(scripts)} TypeScript/JavaScript files read)")
    for path in unread:
        print(f"not read as Python (left as it was): {path}")
    if not dry:
        rename_b.regenerate()
        rename_b.prettier()


if __name__ == "__main__":
    main()
