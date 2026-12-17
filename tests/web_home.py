"""A home for the platform's browser tests (frontend/compositor/e2e/): lighthouse/testing/home.py's -- its group `demo` holds
a Claude Code actor and a Codex actor, each the longest conversation of a recorded session of its harness, stored at a
fixed clock (AT) -- served by lighthouse/testing/serve.py, as an app's own browser tests are, with the platform's
clock an hour after (NOW), as the tests hold the page's, so every run draws the same page. The test apps (tests/apps/)
are installed in it, and no other but Lighthouse's own (apps/: Settings, the Launcher, ...); its index is read as none
(serve.py).

    python tests/web_home.py HOME            build it at HOME (a folder that does not exist yet)
    python tests/web_home.py --serve PORT    build one in a temporary folder and run the platform on it, at PORT,
                                             until stopped (frontend/compositor/playwright.config.ts starts it so)
    python tests/web_home.py --snapshot FILE build one, and write the page with its data inside it to FILE (the
                                             platform's `--out`, asking the home's agent service: a test platform
                                             runs on the home meanwhile)
    python tests/web_home.py --serve 0 --ready-file FILE --watch-stdin
                                             at any free port, its address written to FILE once its page answers,
                                             stopped once this process's standard input closes: a Playwright worker's
                                             own platform (frontend/compositor/e2e/platforms.ts)

`--serve` starts the home's agent daemon itself, its clock held as the platform's, and stops it before the folder is
removed (serve.py).
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lighthouse.testing import home as homes  # noqa: E402
from lighthouse.testing import serve as served  # noqa: E402

AT, NOW, GATHERER, CWD, ACTORS = homes.AT, homes.NOW, homes.GATHERER, homes.CWD, homes.ACTORS
#: The test apps (tests/apps/: Notepad, Scribe, Shelf; Memo, its backend in TypeScript, built first: node_apps.py),
#: installed in every home it serves.
TEST_APPS = sorted(os.path.join(ROOT, "tests", "apps", n) for n in os.listdir(os.path.join(ROOT, "tests", "apps"))
                   if os.path.isfile(os.path.join(ROOT, "tests", "apps", n, "app.toml")))


def build(home: str) -> str:
    """The home, made at `home` (lighthouse/testing/home.py's: the harness apps' tests are served on too)."""
    return homes.build(home)


def serve_at(port: int, ready_file: Optional[str] = None, watch_stdin: bool = False) -> None:
    """A home built in a temporary folder, and the platform on it at `port` until stopped; the folder removed then:
    lighthouse/testing/serve.py's, with the test apps installed (tests/apps/). `ready_file`, `watch_stdin`:
    serve.py's."""
    # the agents it starts: the stub in every harness's place (lighthouse/agents/execution/harnesses/stub/), nothing real run
    os.environ.setdefault("LIGHTHOUSE_STUB_HARNESS", "1")
    from node_apps import CHAT_BACKEND, MEMO, MONITOR_BACKEND, built
    built(MEMO)                                     # (its backend one built file, as a TypeScript app's is)
    built(CHAT_BACKEND)                             # and Chat's, Lighthouse's own (apps/chat), for a platform that has it
    built(MONITOR_BACKEND)                          # and the Monitor's (apps/monitor: its cards)
    served.serve(port, TEST_APPS, ready_file=ready_file, watch_stdin=watch_stdin)


def snapshot_to(out: str) -> None:
    """The page with a home's data inside it (`lighthouse --out`: the platform's, run on Node), written to `out`, as at
    NOW -- the home's agent service, which `--out` asks, run meanwhile by a test platform on the home (the harness's
    Platform, on the same clock)."""
    from lighthouse.testing.platform import Platform
    from lighthouse.cli import supervised
    os.environ.setdefault("LIGHTHOUSE_STUB_HARNESS", "1")
    tmp = tempfile.mkdtemp(prefix="ag-web-home-")
    home = os.path.join(tmp, "home")
    try:
        build(home)
        behind = repr(time.time() - NOW)
        with Platform(home=home, clock_behind=float(behind)):
            env = {**os.environ, "LIGHTHOUSE_HOME": home, supervised.PYTHON_ENV: sys.executable}
            subprocess.run([*supervised.ts_command(), "--home", home, "--out", out, "--no-build", "--clock-behind",
                            behind], env=env, check=True, stdout=subprocess.DEVNULL)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("home", nargs="?")
    ap.add_argument("--serve", type=int, metavar="PORT")
    ap.add_argument("--snapshot", metavar="FILE", help="write the page with a home's data inside it to FILE")
    ap.add_argument("--ready-file", metavar="FILE", help="with --serve: the platform's address written there once its "
                    "page answers")
    ap.add_argument("--watch-stdin", action="store_true", help="with --serve: stopped once standard input closes")
    a = ap.parse_args()
    if (a.ready_file or a.watch_stdin) and a.serve is None:
        ap.error("--ready-file and --watch-stdin go with --serve PORT")
    if a.serve is not None:
        serve_at(a.serve, os.path.abspath(a.ready_file) if a.ready_file else None, a.watch_stdin)
    elif a.snapshot:
        snapshot_to(a.snapshot)
    elif a.home:
        print(build(os.path.abspath(a.home)))
    else:
        ap.error("HOME, --serve PORT or --snapshot FILE")
