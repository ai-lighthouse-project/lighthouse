"""rename_c2.py: stage C2 of renaming Galaxia to Lighthouse (DESIGN.md, "Lighthouse, not Galaxia"): the names that face
inward. Run from the root of a checkout after stages B and C1 (rename_b.py, rename_c1.py); rerunnable (a second run
changes nothing). Then it writes the lockfile and every generated file again, and runs Prettier on the changed files.

1. Paths: every tracked file or folder named galaxia, Galaxia or GALAXIA, whole or in part, moved to the same name
   with lighthouse, Lighthouse or LIGHTHOUSE (galaxia/ -> lighthouse/, galaxia/sdk/galaxia_app -> lighthouse/sdk/
   lighthouse_app, apps/galaxia -> apps/lighthouse, tests/galaxia_schema -> tests/lighthouse_schema, the page's
   icons, ...). A folder is moved whole, with what git ignores in it (node_modules, a build's output).
2. Text, in every tracked text file: galaxia -> lighthouse, Galaxia -> Lighthouse, GALAXIA -> LIGHTHOUSE, whatever it
   is -- the packages and their imports (lighthouse, lighthouse_app, lighthouse_interface), the npm scope
   (@lighthouse/*), the app id (lighthouse), the settings (LIGHTHOUSE_*), the headers (X-Lighthouse-*), the page's
   routes (/_lighthouse/...), the sockets, the folders' names (.lighthouse, .lighthouse-server, ...), identifiers
   (FakeLighthouse, LighthouseError, ...), comments and docs.
   Left as they are (KEPT): the historical public addresses that keep the old name on purpose (the blog post
   posts/galaxia/, the docs page developing-galaxia/), the old organization's name galaxia-hq (its redirects), DESIGN.md's
   own section on the rename, the rename's own scripts (tools/rename/: their patterns name the old name) and the files
   that read what the old names left behind (KEEP_FILES: the one-time migration of a home and its tests).

What a pass does not do by itself -- done by hand once, in the commit after it: the stage C1 aliases (each a second
name of the same thing) left as duplicates, the migration of homes from before (lighthouse/cli/migrate_galaxia.py).

    python3 tools/rename/rename_c2.py [--dry-run] [--no-generate]   # from the checkout's root

Each moved file is staged at its name now (`git add -f`: a file tracked in spite of .gitignore stays tracked); then
`git add -A` stages the rest.

To bring a branch made before stage C2 up to date: take it onto main of before C2, then for each of its commits check
its tree out, run this script, and commit the result on the previous one (rename is a function of the tree: no commit
conflicts with the next).
"""

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

NAMES = {"galaxia": "lighthouse", "Galaxia": "Lighthouse", "GALAXIA": "LIGHTHOUSE"}
WORD = re.compile("galaxia|Galaxia|GALAXIA")

#: what keeps the old name on purpose, wherever it is: the public addresses of before (the blog post and the docs page
#: published under the old name, still served there), the old GitHub organization (galaxia-hq: its redirects; a
#: shields.io badge's galaxia--hq), the title of DESIGN.md's section on the rename, and the migration's name (the
#: command `lighthouse migrate-galaxia`, its module), each naming the old name on purpose; a line marked "(stored
#: before the rename)", whole: a reader of what was stored before it (a message's or a transcript's words); and, run in
#: an app's repository, the GitHub secret its CI checks Lighthouse out with (GALAXIA_DEPLOY_KEY: a name in each
#: repository's settings, not renamed)
KEPT = re.compile(r"(?m)^.*\(stored before the rename\).*$"
                  r"|ai-lighthouse-project\.github\.io/(?:posts/galaxia|docs/developers/developing-galaxia)"
                  r"|galaxia-?-hq|Lighthouse, not Galaxia|migrate[-_]galaxia|GALAXIA_DEPLOY_KEY")

#: files left as they are, by their paths after the pass: they read or name what the old names left behind on purpose
KEEP_FILES = {
    "lighthouse/cli/migrate_galaxia.py",          # the one-time migration of a home from before (its old names)
    "tests/test_migrate_galaxia.py",              # its tests, on homes made as before
    "tests/test_lighthouse_names.py",             # the check that this pass changes nothing, with what it keeps
}

#: never read: the rename's own scripts (their patterns name the old name), what is built or installed, the lockfile
#: (written again by pnpm), pictures of the page (their names are the tests')
SKIP = re.compile(r"^tools/rename/|(^|/)(node_modules|dist|\.venv)/|pnpm-lock\.yaml$")

#: DESIGN.md's section on the rename itself, whose words name the old name on purpose
OWN_SECTION = re.compile(r"^## Lighthouse, not Galaxia\n.*?(?=^## )", re.M | re.S)


def renamed(text: str) -> str:
    """`text` with each galaxia, Galaxia, GALAXIA renamed but what KEPT matches."""
    out, last = [], 0
    for m in KEPT.finditer(text):
        out.append(WORD.sub(lambda w: NAMES[w.group(0)], text[last:m.start()]))
        out.append(m.group(0))
        last = m.end()
    out.append(WORD.sub(lambda w: NAMES[w.group(0)], text[last:]))
    return "".join(out)


def renamed_file(path: str, text: str) -> str:
    if path == "DESIGN.md":
        m = OWN_SECTION.search(text)
        if m:
            return renamed(text[:m.start()]) + m.group(0) + renamed(text[m.end():])
    return renamed(text)


def moved_to(path: str) -> str:
    """Where the tracked file `path` is after step 1: its folders renamed, and its own name (but a file of KEEP_FILES,
    named for what it reads)."""
    head, name = os.path.split(path)
    now_head = renamed(head) if head else head
    was = os.path.join(now_head, name) if head else name
    return was if was in KEEP_FILES else (os.path.join(now_head, renamed(name)) if head else renamed(name))


def tracked() -> list:
    out = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout.decode()
    return [p for p in out.split("\0") if p]


def move_paths(files: list, dry: bool) -> int:
    """Step 1: the folders named galaxia moved whole (top first), then the files; -> how many moved."""
    folders = sorted({os.path.dirname(p) for p in files} - {""})
    every_folder = set()
    for f in folders:
        while f:
            every_folder.add(f)
            f = os.path.dirname(f)
    moved = 0
    # a folder at a time, shallowest first, by its own name (its parents already moved)
    for folder in sorted(every_folder, key=lambda f: f.count("/")):
        if SKIP.search(folder + "/"):
            continue
        head, name = os.path.split(folder)
        if not WORD.search(name):
            continue
        now_head = renamed(head) if head else head
        src, dst = os.path.join(now_head, name), os.path.join(now_head, renamed(name))
        if not os.path.isdir(src):
            continue
        if os.path.exists(dst):
            sys.exit(f"cannot move {src} to {dst}: it is there already")
        moved += 1
        if not dry:
            os.rename(src, dst)
    for path in files:
        if SKIP.search(path):
            continue
        head, name = os.path.split(path)
        now = moved_to(path)
        was = os.path.join(renamed(head), name) if head else name
        if now == was:
            continue
        if os.path.exists(now):
            sys.exit(f"cannot move {was} to {now}: it is there already")
        moved += 1
        if not dry:
            os.rename(was, now)
    return moved


def rename_texts(files: list, dry: bool) -> list:
    """Step 2, in each file (by its path after step 1) -> the paths changed."""
    changed = []
    for path in files:
        now = moved_to(path)
        if SKIP.search(now) or now in KEEP_FILES:
            continue
        p = now if not dry else path
        if not os.path.isfile(p) or os.path.islink(p):
            continue
        try:
            with open(p, encoding="utf-8", newline="") as fh:
                text = fh.read()
        except (UnicodeDecodeError, OSError):
            continue                                   # a picture, a binary
        new = renamed_file(now, text)
        if new != text:
            changed.append(now)
            if not dry:
                with open(p, "w", encoding="utf-8", newline="") as fh:
                    fh.write(new)
    return changed


def run(cmd, **kw):
    got = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if got.returncode:
        sys.exit(f"{' '.join(cmd)} failed:\n{got.stdout[-3000:]}{got.stderr[-3000:]}")
    return got.stdout


def regenerate():
    """The lockfile (pnpm, the scope's new name), then every generated file written again by its generator, so it is
    what the generator makes from the pass's sources."""
    if not os.path.exists("frontend/packages/kit/scripts/gen-kit.mjs"):
        print("generated again: none (no generators here: not Lighthouse's own repository)")
        return
    run(["corepack", "pnpm", "install", "--no-frozen-lockfile", "--prefer-offline"])
    py = sys.executable
    env = {**os.environ, "PYTHONPATH": os.getcwd() + os.pathsep + os.path.join(os.getcwd(), "lighthouse", "sdk")}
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
                    with open(p) as fh:
                        data = json.load(fh)
                except Exception:
                    continue
                if isinstance(data, dict) and {"interface", "ops", "generated"} <= set(data):
                    interfaces.append(p)
    run([py, "-m", "lighthouse.utils.rpc.generate", *sorted(interfaces)], env=env)
    run([py, "-m", "lighthouse.agents.model.event_types", "--ts"], env=env)
    run([py, "-m", "lighthouse_app.generate"], env=env)
    print(f"generated again: the lockfile, 3 front-end scripts, {len(interfaces)} interfaces, the event types, the "
          f"Python SDK's calls")


def prettier():
    """Prettier where the repository runs it -- in each package whose package.json has a format:check, with that
    package's own settings -- on its changed files alone (a longer name can push a line past the width)."""
    roots = []
    for root, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if d not in ("node_modules", ".git", ".venv", "dist", "build")]
        if "package.json" in files:
            try:
                with open(os.path.join(root, "package.json")) as fh:
                    scripts = json.load(fh).get("scripts", {})
            except Exception:
                continue
            if "format:check" in scripts:
                roots.append(os.path.normpath(root))
    got = subprocess.run(["git", "status", "--porcelain", "-z", "--untracked-files=all"], capture_output=True,
                         text=True).stdout.split("\0")
    changed = [entry[3:] for entry in got if len(entry) > 3]
    by_root = {}
    for p in changed:
        owner = max((r for r in roots if p.startswith(r + os.sep)), key=len, default=None)
        if owner and os.path.isfile(p):
            by_root.setdefault(owner, []).append(os.path.relpath(p, owner))
    n = 0
    for root, files in sorted(by_root.items()):
        subprocess.run(["corepack", "pnpm", "exec", "prettier", "--write", "--log-level", "warn", "--ignore-unknown",
                        *files], cwd=root, capture_output=True, text=True)
        n += len(files)
    print(f"prettier: {n} changed files in {len(by_root)} packages")


def main():
    dry = "--dry-run" in sys.argv
    files = tracked()
    count = move_paths(files, dry)
    if count and not dry:
        # each moved file staged at its name now, ignored or not: a file tracked in spite of .gitignore (a folder named
        # build/) is otherwise left out by `git add -A`, and so out of the commit
        moved = [moved_to(f) for f in files if not SKIP.search(f) and moved_to(f) != f and os.path.isfile(moved_to(f))]
        for i in range(0, len(moved), 500):
            run(["git", "add", "-f", "--", *moved[i:i + 500]])
    changed = rename_texts(files, dry)
    print(f"{'would move' if dry else 'moved'} {count} paths; {'would change' if dry else 'changed'} the text of "
          f"{len(changed)} files")
    if not dry and "--no-generate" not in sys.argv and (count or changed):
        regenerate()
        prettier()


if __name__ == "__main__":
    main()
