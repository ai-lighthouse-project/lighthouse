"""Apps installed for a test.

    installed(folders, into)      a folder holding each app folder (a link to it, under its app's name): what
                                  LIGHTHOUSE_APPS_PATH names, so a platform finds those apps as installed
    write_app(root, name, toml, backend, panel)   an app's folder written: app.toml, its backend, a panel's page
    until(test, seconds)          `test()` true within `seconds` (polled), as a test waits on another thread or process"""

import os
import tempfile
import time
import tomllib
from typing import Callable, Iterable, Optional

from lighthouse_interface.manifest import FILE, TooNew, load


def installed(folders: Iterable[str], into: Optional[str] = None) -> str:
    """A folder holding a link to each app folder in `folders`, named after its app (its manifest's name): what
    LIGHTHOUSE_APPS_PATH names, so a platform finds them installed. `into`: where (default: a new temporary folder)."""
    into = into or tempfile.mkdtemp(prefix="lighthouse-apps-")
    os.makedirs(into, exist_ok=True)
    for folder in folders:
        folder = os.path.abspath(folder)
        try:
            name = load(folder).name
        except TooNew:                                  # (one asking a newer protocol: its name as its file says it)
            with open(os.path.join(folder, FILE), "rb") as fh:
                name = tomllib.load(fh)["name"]
        at = os.path.join(into, name)
        if os.path.lexists(at):
            os.remove(at)
        os.symlink(folder, at)
    return into


def write_app(root: str, name: str, toml: str, backend: Optional[str] = None, panel: Optional[str] = None,
              backend_file: str = "backend.py") -> str:
    """App `name`'s folder under `root`: its app.toml `toml`, its backend's file (`backend`, if given) and its panel's
    page (`panel`; a bare page if none) -> the folder."""
    folder = os.path.join(root, name)
    os.makedirs(os.path.join(folder, "panel"), exist_ok=True)
    with open(os.path.join(folder, "app.toml"), "w") as fh:
        fh.write(toml)
    if backend is not None:
        with open(os.path.join(folder, backend_file), "w") as fh:
            fh.write(backend)
    with open(os.path.join(folder, "panel", "index.html"), "w") as fh:
        fh.write(panel if panel is not None else f"<!doctype html><title>{name}</title>")
    return folder


def until(test: Callable[[], object], seconds: float = 10.0, every: float = 0.05) -> bool:
    """Whether `test()` comes true within `seconds`, asked every `every`."""
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(every)
    return bool(test())


__all__ = ["installed", "write_app", "until"]
