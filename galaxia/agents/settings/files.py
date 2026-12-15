"""The home's settings files, opened here alone (DESIGN.md, "Step 20c": settings read in one place): config.toml and each
group's gatherer.toml, read, parsed and written -- every other module asks this package (tests/test_settings_files.py
holds it so). Standard library only.

    CONFIG, GROUP           the files' names: <home>/config.toml, groups/<group>.toml (since step 21's home move)
    HARNESSES               harnesses.toml, no longer a file (step 17: the harnesses' shipped defaults are each class's,
                            its launcher's `defaults`): named so that the rule names it
    config_file(home), group_file(folder)   their paths
    load(path)              a file parsed as TOML: what reading it raises, as `open` and tomllib raise it
                            (FileNotFoundError, another OSError, TOMLDecodeError -- a ValueError --, UnicodeDecodeError)
    text(path)              its text (UTF-8); None where there is no file
    lines(path)             its lines (what `text` reads: an OSError where it cannot be read)
    parse(text), problem(text)   TOML text parsed; why it does not parse ("" for none); NotToml, what it raises
    raw(path), parse_raw    `load` in two: the file's bytes, then their parse (to parse only when they changed)
    exists, isfile, mtime   asked of the path
    copy(path, to)          (step 43, I4) the file copied, its bytes and times (a file kept beside: shared_settings.py's)
    write(path, text)       the file written in place; write_whole: through a temporary file beside it, so a reader finds
                            the old file or the new, never part of it; write_beside: the same, its temporary file named
                            by the writer (runtime/config.py's ".platform"); append: text added at its end
    Cached(path)            a file's parse, read again only when its mtime changes (ag's home: `config`)

The writers are the only ones of these files; the home move's one-time script, outside the repository, is the other
(DESIGN.md, 3.11).
"""

import os
import threading
import tomllib
from typing import Any, Dict, List, Optional, Tuple

from .errors import ConfigError

#: What tomllib raises for text that is not TOML (a ValueError).
NotToml = tomllib.TOMLDecodeError

CONFIG = "config.toml"
GROUP = ".toml"                 # a group's file: its folder's path (groups/<name>) with this after it
HARNESSES = "harnesses.toml"


def config_file(home: str) -> str:
    """<home>/config.toml (`home`: Lighthouse's)."""
    return os.path.join(home, CONFIG)


def group_file(folder: str) -> str:
    """A group's settings file, groups/<name>.toml: `folder` (the store's `group_dir`, groups/<name>) with GROUP after it."""
    return folder + GROUP


def load(path: str) -> Dict[str, Any]:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def text(path: str) -> Optional[str]:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except FileNotFoundError:
        return None


def lines(path: str) -> List[str]:
    with open(path, encoding="utf-8") as fh:
        return fh.read().splitlines()


def parse(source: str) -> Dict[str, Any]:
    return tomllib.loads(source)


def problem(source: str) -> str:
    try:
        tomllib.loads(source)
    except tomllib.TOMLDecodeError as exc:
        return str(exc)
    return ""


def exists(path: str) -> bool:
    return os.path.exists(path)


def isfile(path: str) -> bool:
    return os.path.isfile(path)


def mtime(path: str) -> float:
    return os.path.getmtime(path)


def raw(path: str) -> bytes:
    """The file's bytes, as `load` reads them (what opening it raises)."""
    with open(path, "rb") as fh:
        return fh.read()


def parse_raw(source: bytes) -> Dict[str, Any]:
    """Bytes `raw` read, parsed as `load` parses them (UnicodeDecodeError, TOMLDecodeError: ValueErrors)."""
    return tomllib.loads(source.decode())


def copy(path: str, to: str) -> None:
    import shutil
    shutil.copy2(path, to)


def write(path: str, source: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(source)


def write_whole(path: str, source: str) -> None:
    """Write `path` so that a reader finds the old file or the new one, never part of it: another thread (the server's
    lanes) or process may be reading it as it is made."""
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(source)
    os.replace(tmp, path)


def write_beside(path: str, source: str, suffix: str) -> None:
    """`path` written whole through `path + suffix`, its folder made first."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + suffix
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(source)
    os.replace(tmp, path)


def append(path: str, source: str) -> None:
    """`source` added at the end of `path`, its folder made first."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(source)


class Cached:
    """A settings file's parse, read again only when its mtime changes: ConfigError ("<path>: <why>") where it is not
    TOML; what `os.path.getmtime` raises where it is not there."""

    def __init__(self, path: str):
        self.path = path
        self._loaded: Tuple[float, Dict[str, Any]] = (-1.0, {})

    def read(self) -> Dict[str, Any]:
        at = os.path.getmtime(self.path)
        if at != self._loaded[0]:
            with open(self.path, "rb") as fh:
                try:
                    self._loaded = (at, tomllib.load(fh))
                except tomllib.TOMLDecodeError as exc:
                    raise ConfigError(f"{self.path}: {exc}") from exc
        return self._loaded[1]

    def forget(self) -> None:
        self._loaded = (-1.0, {})
