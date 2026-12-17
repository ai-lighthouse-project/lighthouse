"""What a "module:attr" string names, imported -- a class or a factory that a setting names (config.toml's, a service's
arguments) -- and a callable called with as many of the given arguments as it takes: the one loader of every layer.
Standard library only.

    split(spec, last=False)       ("module", "attr") of "module:attr", "" for a half not there -- split at its first
                                  colon, or at its last (`last`: a file's path may hold one, "C:/x/mine.py:Class")
    load(spec, paths=(), last=False)
                                  the attribute "module:attr" names: its module imported, each of `paths` first on
                                  sys.path -- ImportError and AttributeError as they come, for the caller to say in
                                  its own words
    module(target, folder, name, keep=False, file=False)
                                  a module by its dotted name, imported; or a Python file's (`target` ending .py, or
                                  any file with `file`; relative to `folder`, ~ expanded), run as a module of its own
                                  named `name` (put in sys.modules first: `keep`) -- what it raises as it runs, raised
    on_path(paths)                each of `paths` first on sys.path, the first of them first, unless there
    call(fn, *args)               `fn` called with the first of `args` it takes positionally
"""

import importlib
import importlib.util
import inspect
import os
import sys
from types import ModuleType
from typing import Any, Callable, Sequence, Tuple


def split(spec: str, last: bool = False) -> Tuple[str, str]:
    """("module", "attr") of the string "module:attr" -- "" for a half not there ("module", ":attr") -- split at its
    first colon, or at its last (`last`)."""
    module, _, attr = spec.rpartition(":") if last else spec.partition(":")
    return module, attr


def on_path(paths: Sequence[str]) -> None:
    """Each of `paths` put first on sys.path (in order: the first of them first), unless it is there."""
    for path in reversed(paths):
        if path not in sys.path:
            sys.path.insert(0, path)


def load(spec: str, paths: Sequence[str] = (), last: bool = False) -> Any:
    """The attribute `attr` of module `module` ("module:attr", split as `split` splits it), with each of `paths` put on
    sys.path first (in order). ImportError, AttributeError as they come."""
    on_path(paths)
    module, attr = split(spec, last)
    return getattr(importlib.import_module(module), attr)


def file_path(target: str, folder: str) -> str:
    """A Python file's path as `module` takes it: relative to `folder`, ~ expanded."""
    return os.path.join(folder, os.path.expanduser(target))


def module(target: str, folder: str = "", name: str = "", keep: bool = False, file: bool = False) -> ModuleType:
    """The module `target` names: by its dotted name, imported; or, a path ending .py -- or any path, with `file`: a
    setting that names a file, where Python loads what it has a loader for (a .pyc too) -- the file (`file_path`) run
    as a module of its own named `name`, put in sys.modules under that name before it runs (`keep`: what a module whose
    code looks itself up there needs, a dataclass's), else in no table. What it raises as it runs, raised; ImportError
    for a file Python has no loader for."""
    if not file and not target.endswith(".py"):
        return importlib.import_module(target)
    path = file_path(target, folder)
    found = importlib.util.spec_from_file_location(name, path)
    if found is None or found.loader is None:
        raise ImportError(f"{path} cannot be loaded as Python", path=path)
    got = importlib.util.module_from_spec(found)
    if keep:
        sys.modules[name] = got
    found.loader.exec_module(got)
    return got


def call(fn: Callable[..., Any], *args: Any) -> Any:
    """`fn` called with the first of `args` it takes positionally: all of
    them if it takes *args, none if it takes none. So a factory can take
    the group or not."""
    try:
        params = list(inspect.signature(fn).parameters.values())
    except (TypeError, ValueError):                    # a builtin without a signature: give it all
        return fn(*args)
    if any(p.kind is p.VAR_POSITIONAL for p in params):
        return fn(*args)
    positional = [p for p in params if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    return fn(*args[:len(positional)])
