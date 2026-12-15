"""rename_b.py: stage B of renaming Galaxia to Lighthouse (RENAME.md): the GitHub addresses and the name people see. Run
from the root of a checkout, on the main of the moment; rerunnable (a second run changes nothing). Then it runs every
generator (their output must be what they write) and Prettier on the front end's changed files.

1. Addresses, in every text file: github.com/galaxia-hq/Galaxia (and the older szeighami/Galaxia) ->
   github.com/ai-lighthouse-project/lighthouse, galaxia-hq/galaxia-<app> -> ai-lighthouse-project/lighthouse-<app>,
   galaxia-hq.github.io -> ai-lighthouse-project.github.io, any other galaxia-hq -> ai-lighthouse-project.
2. The word "Galaxia" -> "Lighthouse", only in prose: whole Markdown/text/HTML/CSS/config
   files, and in code only comments and string/template/JSX text (Python by its tokenizer, TypeScript/JavaScript by the
   TypeScript parser: scripts/ts_replace.cjs). Never a code name: window.Galaxia, Galaxia.connect, type Galaxia -- those
   are stage C's, with aliases (rules.cjs).
3. A repository's name galaxia-<app> -> lighthouse-<app>, in Markdown and in code comments; not in code strings (there
   it is a skill's or a header's name: stage C).
Left to stage C: the generators themselves (their templates are code), code names, X-Galaxia-* headers.

    python3 tools/rename/rename_b.py [--dry-run]     # Python 3.12 or newer, from the checkout's root, after pnpm install

To bring a branch made before the rename up to date: merge or rebase it onto main, take main's side of any conflict
these files' lines are in, and run the script on the result (a second run changes nothing).
"""

import io
import os
import re
import subprocess
import sys
import tokenize

HERE = os.path.dirname(os.path.abspath(__file__))
TYPESCRIPT = os.environ.get("TYPESCRIPT", os.path.join(os.getcwd(), "node_modules", "typescript"))  # the workspace's

# the same rules as rules.cjs
WORD = re.compile(r"(?<![.\w$`-])(?<!case [\"'])Galaxia(?![\w$`-])(?!\.[A-Za-z_$]|!|\?\.|\[|\(|<)")
WHOLE = re.compile(r"^([\"'])Galaxia\1$")
VISIBLE_WHOLE = {"apps/chat/panel/src/chat/Bubble.tsx", "apps/chat/panel/src/details/Details.test.tsx",
                 "frontend/compositor/e2e/details-agent.spec.ts", "frontend/compositor/src/app/Update.tsx",
                 "frontend/packages/ui/src/ExecutorPicker.tsx", "galaxia/platform/test/app_tools_waits.test.ts",
                 "tests/test_galaxia_agent_tools.py"}
REPO = re.compile(r"(?<![-:/.\w])galaxia-(browser|mail|slack|paper-news|terminal|docwriter|notes|latex|files|fileedit|"
                  r"calendar|file-activity)(?![\w-])")
ADDRESSES = [
    (re.compile(r"(?:galaxia-hq|szeighami)/Galaxia(?![\w-])"), "ai-lighthouse-project/lighthouse"),
    (re.compile(r"(?:galaxia-hq|szeighami)/galaxia-([a-z][a-z-]*)"), r"ai-lighthouse-project/lighthouse-\1"),
    (re.compile(r"galaxia-hq\.github\.io"), "ai-lighthouse-project.github.io"),
    (re.compile(r"galaxia--hq\.github\.io"), "ai--lighthouse--project.github.io"),  # a shields.io badge ('-' is '--')
    (re.compile(r"(?<![\w-])galaxia-hq(?![\w-])"), "ai-lighthouse-project"),
]
# a test's expected text, the page's words run together ("This Lighthouse" + "now"), which WORD's end can't see
RUN_TOGETHER = [("This Galaxianow", "This Lighthousenow"), ("This Galaxiashown", "This Lighthouseshown")]
# the generators: their templates are code, so stage C changes them; their output is written again after the pass
GENERATORS = {"frontend/packages/kit/scripts/gen-kit.mjs", "frontend/packages/app/scripts/gen-app.mjs",
              "frontend/packages/protocol/scripts/gen-interface.mjs", "galaxia/utils/rpc/generate.py",
              "galaxia/sdk/galaxia_app/generate.py"}

PROSE = {".md", ".txt", ".rst", ".html", ".htm", ".css", ".toml", ".yml", ".yaml", ".json", ".cfg", ".ini", ".sh",
         ".zsh", ".bash", ".svg", ".xml", ".plist", ".tex", ".webmanifest", ".in", ".env", ".example"}
PROSE_NAMES = {"README", "LICENSE", "Makefile", "Dockerfile", ".gitignore", ".prettierignore", ".eslintignore",
               ".npmignore", ".dockerignore", ".gitattributes"}
PYTHON = {".py", ".pyi"}
SCRIPT = {".ts", ".tsx", ".js", ".mjs", ".cjs", ".jsx", ".mts", ".cts"}
SKIP = re.compile(r"(^|/)(node_modules|dist|build|\.venv|vendor|third_party)/|pnpm-lock\.yaml$|\.min\.(js|css)$|"
                  r"-snapshots/|\.lock$|^tools/rename/")  # (the rename's own scripts: their patterns name the old name)


def word(s):
    return WORD.sub("Lighthouse", s)


def repo(s):
    return REPO.sub(r"lighthouse-\1", s)


#: DESIGN.md's section on the rename itself, whose words name the old name on purpose: left as it is (`kept_apart`)
OWN_SECTION = re.compile(r"^## Lighthouse, not Galaxia\n.*?(?=^## )", re.M | re.S)


def kept_apart(text, rule):
    """`rule` applied to `text` but OWN_SECTION, kept as it is."""
    m = OWN_SECTION.search(text)
    return rule(text) if m is None else rule(text[:m.start()]) + m.group(0) + rule(text[m.end():])


def addresses(s):
    for pat, rep in ADDRESSES:
        s = pat.sub(rep, s)
    for was, now in RUN_TOGETHER:
        s = s.replace(was, now)
    return s


def python_prose(text, path=""):
    """`text` (Python) with rules 2 and 3 applied in its comments and strings only (by its tokenizer's positions)."""
    lines = text.splitlines(keepends=True)
    starts = [0]
    for ln in lines:
        starts.append(starts[-1] + len(ln))
    spans = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            kind = tokenize.tok_name[tok.type]
            if kind in ("COMMENT", "STRING", "FSTRING_MIDDLE"):
                a = starts[tok.start[0] - 1] + tok.start[1]
                b = starts[tok.end[0] - 1] + tok.end[1]
                spans.append((a, b, kind == "COMMENT"))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return None  # not Python we can read: left for a look by hand
    out, last = [], 0
    for a, b, comment in sorted(spans):
        if a < last:
            continue
        out.append(text[last:a])
        if not comment and WHOLE.match(text[a:b]) and path not in VISIBLE_WHOLE:
            out.append(text[a:b])
            last = b
            continue
        piece = word(text[a:b])
        out.append(repo(piece) if comment else piece)
        last = b
    out.append(text[last:])
    return "".join(out)


def main():
    if sys.version_info < (3, 12):  # f-strings read as tokens of their own (their {"..."} code apart) from 3.12
        sys.exit("run with Python 3.12 or newer (e.g. ~/workspace/galaxia/.venv/bin/python)")
    dry = "--dry-run" in sys.argv
    files = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout.decode().split("\0")
    scripts, changed, unread = [], 0, []
    for path in filter(None, files):
        if SKIP.search(path) or path in GENERATORS or not os.path.isfile(path) or os.path.islink(path):
            continue
        ext = os.path.splitext(path)[1].lower()
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except (UnicodeDecodeError, OSError):
            continue  # a picture, a binary
        new = addresses(text)
        if ext in PYTHON:
            got = python_prose(new, path)
            if got is None:
                unread.append(path)
            else:
                new = got
        elif ext in SCRIPT:
            if "Galaxia" in new or REPO.search(new):
                scripts.append(path)
        elif ext in PROSE or os.path.basename(path) in PROSE_NAMES:
            new = kept_apart(new, lambda t: repo(word(t)) if ext in (".md", ".txt", ".rst") else word(t))
        if new != text:
            changed += 1
            if not dry:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(new)
    # the TypeScript/JavaScript files: their addresses are done above (written), their prose by the TypeScript parser
    if scripts and not dry:
        got = subprocess.run(["node", os.path.join(HERE, "ts_replace.cjs")], input="\n".join(scripts), text=True,
                             capture_output=True, env={**os.environ, "TYPESCRIPT": TYPESCRIPT})
        if got.returncode:
            sys.exit(got.stderr)
        changed += len(got.stdout.splitlines())
    print(f"{'would change' if dry else 'changed'} {changed} files ({len(scripts)} TypeScript/JavaScript files read)")
    for path in unread:
        print(f"not read as Python (left as it was): {path}")
    if not dry:
        regenerate()
        prettier()


def run(cmd, **kw):
    got = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if got.returncode:
        sys.exit(f"{' '.join(cmd)} failed:\n{got.stdout[-2000:]}{got.stderr[-2000:]}")


def regenerate():
    """Every generated file written again by its generator, so it is what the generator makes from the pass's sources."""
    if not os.path.exists("frontend/packages/kit/scripts/gen-kit.mjs"):
        print("generated again: none (no generators here: not Lighthouse's own repository)")
        return
    py = sys.executable
    env = {**os.environ, "PYTHONPATH": os.getcwd() + os.pathsep + os.path.join(os.getcwd(), "galaxia", "sdk")}
    for script in ("frontend/packages/kit/scripts/gen-kit.mjs", "frontend/packages/app/scripts/gen-app.mjs",
                   "frontend/packages/protocol/scripts/gen-interface.mjs"):
        run(["node", script])
    interfaces = []
    for root, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if d not in ("node_modules", ".git", ".venv", "dist")]
        for name in files:
            if name.endswith(".json"):
                p = os.path.join(root, name)
                try:
                    import json
                    data = json.load(open(p))
                except Exception:
                    continue
                if isinstance(data, dict) and {"interface", "ops", "generated"} <= set(data):
                    interfaces.append(p)
    run([py, "-m", "galaxia.utils.rpc.generate", *sorted(interfaces)], env=env)
    run([py, "-m", "galaxia.agents.model.event_types", "--ts"], env=env)
    run([py, "-m", "galaxia_app.generate"], env=env)
    print(f"generated again: 3 front-end scripts, {len(interfaces)} interfaces, the event types, the Python SDK's calls")


def prettier():
    """Prettier where the repository runs it -- in each package whose package.json has a format:check, with that
    package's own settings -- on its changed files alone (a longer name can push a line past the width)."""
    import json
    roots = []
    for root, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if d not in ("node_modules", ".git", ".venv", "dist", "build")]
        if "package.json" in files:
            try:
                scripts = json.load(open(os.path.join(root, "package.json"))).get("scripts", {})
            except Exception:
                continue
            if "format:check" in scripts:
                roots.append(os.path.normpath(root))
    changed = subprocess.run(["git", "diff", "--name-only"], capture_output=True, text=True).stdout.split()
    by_root = {}
    for p in changed:
        owner = max((r for r in roots if p.startswith(r + os.sep)), key=len, default=None)
        if owner and os.path.exists(p):
            by_root.setdefault(owner, []).append(os.path.relpath(p, owner))
    n = 0
    for root, files in sorted(by_root.items()):
        subprocess.run(["corepack", "pnpm", "exec", "prettier", "--write", "--log-level", "warn", "--ignore-unknown", *files],
                       cwd=root, capture_output=True, text=True)
        n += len(files)
    print(f"prettier: {n} changed files in {len(by_root)} packages")


if __name__ == "__main__":
    main()
