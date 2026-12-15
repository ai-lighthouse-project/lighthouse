"""`lighthouse start desktop` (platform.py, supervised.py's `start`): the platform shown in the desktop app
(frontend/desktop, its DESIGN.md), run from this checkout on the home and port the platform runs at -- as `corepack pnpm
start` in that folder runs it, but on its own, outliving this command as the platform does.

    problem()            what keeps the app from running here, or None: no frontend/desktop (not a checkout), no
                         Corepack (pnpm, with Node)
    open_on(home, url)   Electron fetched where it is missing -- the package's own postinstall, once, said in the
                         terminal, where the app's first start would fetch it unsaid --, the app built (`pnpm build`,
                         under a second; its build unchanged is no relaunch of an open app: relaunch.ts hashes it),
                         then run on its own, what it says appended to <home>/logs/desktop-app.log. A home's app runs
                         once (its profile is the home's, desktop/): run again, it shows the open one's window and ends.
"""

import os
import shutil
import subprocess
import sys
import time
from typing import List, Optional
from urllib.parse import urlsplit

from .supervised import ROOT, _env, _log_tail, say

DESKTOP = os.path.join(ROOT, "frontend", "desktop")
#: What the app says, run by `lighthouse start desktop`: in the home's logs/, beside its platform's start (desktop.log,
#: written by the app as it starts a platform itself: frontend/desktop/src/platform.ts).
LOG = "desktop-app.log"
#: Seconds a run is watched: one that ends in them showed a window already open (exit 0) or failed.
SETTLE = 3.0


def problem() -> Optional[str]:
    """What keeps the desktop app from running from here, or None."""
    if not os.path.isfile(os.path.join(DESKTOP, "package.json")):
        return f"the desktop app runs from a checkout of Lighthouse: {DESKTOP} is not there"
    if not shutil.which("corepack"):
        return "the desktop app is built with pnpm, through Corepack, which comes with Node: no `corepack` on PATH"
    return None


def electron_here() -> bool:
    """Whether Electron's binary is installed for the app: its package's path.txt, and the file it names in dist/ (what
    the package's own `require("electron")` reads)."""
    package = os.path.join(DESKTOP, "node_modules", "electron")
    try:
        with open(os.path.join(package, "path.txt"), encoding="utf-8") as fh:
            binary = fh.read().strip()
    except OSError:
        return False
    return bool(binary) and os.path.exists(os.path.join(package, "dist", binary))


def _pnpm(args: List[str], cwd: str, quiet: bool) -> subprocess.CompletedProcess:
    """`corepack pnpm <args>` in `cwd`: its output this terminal's (`quiet`: kept, for its error)."""
    return subprocess.run(["corepack", "pnpm", *args], cwd=cwd, stdin=subprocess.DEVNULL, text=True,
                          stdout=subprocess.PIPE if quiet else sys.stderr,
                          stderr=subprocess.STDOUT if quiet else sys.stderr)


def ready() -> Optional[str]:
    """The app installed and built, or what failed: the workspace's packages installed where the app's are missing (as
    build.mjs installs them: no install scripts), Electron fetched where it is missing, then `pnpm build`."""
    if not os.path.isdir(os.path.join(DESKTOP, "node_modules", "electron")):
        say("installing the front end's packages (corepack pnpm install)")
        if _pnpm(["install", "--frozen-lockfile", "--ignore-scripts"], ROOT, quiet=False).returncode != 0:
            return "the front end's packages did not install (corepack pnpm install, at the checkout's root)"
    if not electron_here():
        say("fetching Electron for the desktop app (once: about 120 MB)")
        if _pnpm(["run", "postinstall"], DESKTOP, quiet=False).returncode != 0:
            return f"Electron did not install (corepack pnpm run postinstall, in {DESKTOP})"
    built = _pnpm(["build"], DESKTOP, quiet=True)
    if built.returncode != 0:
        return f"the desktop app did not build (corepack pnpm build, in {DESKTOP}):\n{built.stdout.strip()}"
    return None


def open_on(home: str, url: str) -> int:
    """The desktop app opened on the platform of `home` at `url` (module doc)."""
    said = problem() or ready()
    if said:
        say(said)
        return 1
    port = urlsplit(url).port or 4200
    logs = os.path.join(home, "logs")
    os.makedirs(logs, exist_ok=True)
    log = os.path.join(logs, LOG)
    env = _env(home)
    env.pop("ELECTRON_RUN_AS_NODE", None)       # (set, Electron would run as Node, with no app)
    node = shutil.which("node") or "node"
    with open(log, "a", encoding="utf-8") as out:      # appended: an open app of the home writes here too
        out.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} lighthouse start desktop, port {port}\n")
        out.flush()
        app = subprocess.Popen([node, os.path.join(DESKTOP, "scripts", "bundle.mjs"), "--home", home, "--port",
                                str(port)], cwd=DESKTOP, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                               start_new_session=True)
    try:
        code = app.wait(SETTLE)
    except subprocess.TimeoutExpired:       # left running, on its own
        print(f"desktop app: opened on {url}  (its log: {log})", file=sys.stderr, flush=True)
        return 0
    if code == 0:
        print(f"desktop app: shown (it was open on {home} already)", file=sys.stderr, flush=True)
        return 0
    say(f"the desktop app stopped (exit {code}); the end of its log, {log}:\n{_log_tail(log)}")
    return 1
