"""rules.json read: the one list of what file tracking leaves out or marks (DESIGN.md "Steps 16-21", 3.7; the user's
choice 2, 2026-11-30).

    skipped(path)               a change left out always: under a hidden folder, `__pycache__` or `node_modules`, or
                                ~/Library
    unless_written(path, home)  in a folder whose changes are no call's unless a call says it writes the file: Lighthouse's
                                home (`home`: GALAXIA_HOME's, else the folder that holds GALAXIA_HOME, else ~/.galaxia),
                                ~/.claude, ~/.codex (and where CLAUDE_CONFIG_DIR and CODEX_HOME put them)
    temporary(path)             in a temporary folder: /tmp, /var/folders, $TMPDIR ... -- marked, not the work itself
    TEMPORARY, UNLESS_WRITTEN   the folders, each as given and as the system resolves it (/tmp is /private/tmp)

Standard library only; knows nothing of agents."""

import functools
import json
import os
import sys
import tempfile
from typing import Iterable, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "rules.json"), encoding="utf-8") as _fh:
    RULES = json.load(_fh)


def galaxia_home(env=None) -> str:
    """GALAXIA_HOME, else ~/.galaxia where that is a folder of its own (the user's from before the rename to
    Lighthouse), else ~/.lighthouse -- core's home.py's `own_folder`, which a utility may not import."""
    env = os.environ if env is None else env
    if env.get("GALAXIA_HOME"):
        return os.path.abspath(os.path.expanduser(env["GALAXIA_HOME"]))
    old = os.path.expanduser("~/.galaxia")
    if os.path.isdir(old) and not os.path.islink(old):
        return old
    return os.path.expanduser("~/.lighthouse")


def _expand(given: str, home: Optional[str] = None) -> Optional[str]:
    if given.startswith("$"):
        got = os.environ.get(given[1:])
        return os.path.abspath(os.path.expanduser(got)) if got else None
    if given == "{home}":
        return home or galaxia_home()
    return os.path.abspath(os.path.expanduser(given))


def _roots(names: Iterable[str], home: Optional[str] = None) -> Tuple[str, ...]:
    out = set()
    for n in names:
        p = _expand(n, home)
        if p:
            out |= {os.path.normpath(p), os.path.realpath(p)}
    return tuple(sorted(out))


def under(path: str, roots) -> bool:
    return any(path == r or path.startswith(r.rstrip("/") + "/") for r in roots)


SKIP_NAMES = frozenset(RULES["left_out"]["names"])
SKIP_FOLDERS = _roots(RULES["left_out"]["folders"])
TEMPORARY = _roots(RULES["marked"]["temporary"] + [tempfile.gettempdir()])


def skipped(path: str) -> bool:
    """Whether a change to `path` is left out always (module doc)."""
    if sys.platform == "darwin" and under(path, SKIP_FOLDERS):
        return True
    return any(p.startswith(".") or p in SKIP_NAMES for p in path.split(os.sep)[1:-1])


@functools.lru_cache(maxsize=16)
def unless_written_roots(home: str) -> Tuple[str, ...]:
    return _roots(RULES["unless_written"]["folders"], home)


def unless_written(path: str, home: Optional[str] = None) -> bool:
    """Whether `path` is in a folder whose changes are no call's unless a call says it writes the file (module doc)."""
    return _unless_written(path, home or galaxia_home())


@functools.lru_cache(maxsize=16384)
def _unless_written(path: str, home: str) -> bool:
    return under(path, unless_written_roots(home))


def temporary(path: str) -> bool:
    """Whether `path` is in a temporary folder: a scratchpad's, a test's -- not the work itself."""
    return under(path, TEMPORARY)
