"""The apps whose backends are written in TypeScript, on @lighthouse/app (frontend/packages/app): the test app Memo
(tests/apps/memo), and Chat's and the Monitor's, which Lighthouse ships (apps/chat/backend, apps/monitor/backend: the
package of each one's backend, in the app's folder; both on @lighthouse/turns).
Each is laid out as a TypeScript app's repository is -- its source in src/, built by its own build.mjs into one file
with the SDK in it, dist/backend.mjs, which its manifest's command runs on Node -- so a test builds it before a
platform runs it (`built`), unless what is built is newer than its source and the SDK's. (Chat's is built with the
page too, build.mjs: `lighthouse` in a checkout, a wheel's build; a test builds it all the same, as it runs with
--no-build.) The build needs the front end's workspace installed (`corepack pnpm install` at the repository's root,
which build.mjs runs too): its bundler is a dev dependency of the app's."""

import os
import shutil
import subprocess
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEMO = os.path.join(ROOT, "tests", "apps", "memo")
CHAT = os.path.join(ROOT, "apps", "chat")                  # the app's folder: its app.toml
CHAT_BACKEND = os.path.join(CHAT, "backend")               # its backend's package: what `built` builds
MONITOR = os.path.join(ROOT, "apps", "monitor")
MONITOR_BACKEND = os.path.join(MONITOR, "backend")
#: What a test app's build is made of, besides its own src/ and build.mjs: the SDK, the protocol's core, and the turns
#: Chat's and the Monitor's are made with.
SOURCES = (os.path.join(ROOT, "frontend", "packages", "app", "src"), os.path.join(ROOT, "frontend", "packages", "protocol", "src"),
           os.path.join(ROOT, "frontend", "packages", "turns", "src"))
_BUILT: set = set()
_LOCK = threading.Lock()


def _newest(paths) -> float:
    newest = 0.0
    for p in paths:
        if os.path.isfile(p):
            newest = max(newest, os.path.getmtime(p))
        for d, _, files in os.walk(p):
            newest = max([newest, *(os.path.getmtime(os.path.join(d, f)) for f in files)])
    return newest


def fresh(folder: str = MEMO) -> bool:
    """Whether its dist/backend.mjs is there, newer than everything it is built of."""
    out = os.path.join(folder, "dist", "backend.mjs")
    return os.path.isfile(out) and os.path.getmtime(out) > _newest(
        [os.path.join(folder, "src"), os.path.join(folder, "build.mjs"), *SOURCES])


class NotBuilt(RuntimeError):
    """A TypeScript test app could not be built: why, and what to do."""


def built(folder: str = MEMO) -> str:
    """The app in `folder` built (its build.mjs: dist/backend.mjs), once in this process, and only if what is built is
    stale -> its folder."""
    with _LOCK:
        if folder in _BUILT or fresh(folder):
            return folder
        node = shutil.which("node")
        if not node:
            raise NotBuilt(f"{folder}: building its backend needs Node on PATH")
        if not os.path.isdir(os.path.join(folder, "node_modules")):
            raise NotBuilt(f"{folder}: its packages are not installed: run `corepack pnpm install` in {ROOT}")
        done = subprocess.run([node, "build.mjs"], cwd=folder, capture_output=True, text=True, timeout=300)
        if done.returncode:
            raise NotBuilt(f"{folder}: its build failed: {(done.stderr or done.stdout).strip()[-2000:]}")
        _BUILT.add(folder)
        return folder
