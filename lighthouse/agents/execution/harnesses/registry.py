"""The harnesses, one plugin each, per process (DESIGN.md, "Step 20c": the harness one plugin): built from settings in
every process that reads harnesses -- the agent service, a hook server, the context worker, the edit guard -- the
built-in ones by name (lighthouse/agents/execution/harnesses/<folder>/: each one's class, its parts together), the user's own by its
settings' `class` ([harnesses.<name>] class = "module:Class", or "file.py:Class" relative to the home, or
`file` = "file.py" and `class` = "Class": launching.py's `class_spec`). There is no
`register()`: a harness of the user's own is named in its settings, so every process that reads them finds it.

    load(home)                 {name: the harness's class's instance}: the built-ins, and the user's own of `home`'s
                               settings (the agent layer's home, core's HOME, by default), once a process and home
    harness(name, home)        one of them; None for none
    get(name, home)            its plugin: `info` and its parts (contract.py's HarnessPlugin); None for none
    instance(name, entry, home, stand_in)   the class that starts harness `name` with the settings section `entry`
                               (launching's, `lighthouse <harness>`'s): the user's own class where `entry` names one, else
                               the built-in -- the stub's launcher in its place where LIGHTHOUSE_STUB_HARNESS is set and
                               `stand_in` (stub/: nothing real runs). LaunchError for a name neither is
    info(name, home)           its info (the model's HarnessInfo); None for none: what the reducer is handed
                               (lighthouse/agents/knowledge/state/step.py's `Lookup`)
    info_of(h), plugin_of(h)   a harness as its info (the model's HarnessInfo) and as its plugin
"""

import threading
from typing import Any, Dict, Optional

from lighthouse.agents.model.agent import HarnessName
from lighthouse.agents.model.harness import HarnessInfo

from .base import Harness
from .contract import HarnessPlugin

_loaded: Dict[str, Dict[str, Harness]] = {}
_plugins: Dict[tuple, HarnessPlugin] = {}
_lock = threading.Lock()


def _home(home: Optional[str]) -> str:
    if home:
        return home
    from lighthouse.core import home as paths
    return paths.HOME


def load(home: Optional[str] = None) -> Dict[str, Harness]:
    """Every harness of this process (module doc): the built-ins, then those `home`'s settings name by their `class`."""
    from . import HARNESSES
    where = _home(home)
    with _lock:
        got = _loaded.get(where)
    if got is not None:
        return got
    out = dict(HARNESSES)
    try:
        from .launching import entries
        sections = entries(where) or {}
    except Exception:  # noqa: BLE001 - settings that cannot be read: the built-ins alone (a launch says why)
        sections = {}
    for name, entry in sections.items():
        if entry.get("class"):
            try:
                out[name] = instance(name, entry, where, stand_in=False)
            except Exception:  # noqa: BLE001 - one that cannot be loaded: left out (its launch says why)
                continue
    with _lock:
        _loaded[where] = out
    return out


def harness(name: Optional[str], home: Optional[str] = None) -> Optional[Harness]:
    """The harness `name` names, of this process's (`load`); None for none."""
    from . import HARNESSES
    h = HARNESSES.get(name or "")
    if h is not None:
        return h
    return load(home).get(name or "")


def info_of(h: Harness) -> HarnessInfo:
    """`h` as data (the model's HarnessInfo)."""
    return HarnessInfo(name=h.name, label=h.label or h.name, mark=h.mark(), terminal=h.runs_in_terminal,
                       headless=h.headless, fullscreen=h.fullscreen, mcp=h.mcp_args("x", "http://x") is not None,
                       picks_session_id=h.picks_session_id, esc_takes_back=h.esc_takes_back,
                       queue_ends_with_process=h.queue_ends_with_process, record_ends_turns=h.record_ends_turns,
                       switch_targets=h.switch_targets,
                       asks_shown_again=h.asks_shown_again, messages_answer_asks=h.messages_answer_asks,
                       asks_recorded=h.asks_recorded, stopped_says=dict(h.stopped_says), ask_says=dict(h.ask_says),
                       reply_block=h.reply_block, memory_folder=h.memory_folder, saves=dict(h.saves))


def plugin_of(h: Harness) -> HarnessPlugin:
    """`h` as its plugin: its info, and each part it has -- its class's members of it (contract.py)."""
    return HarnessPlugin(info=info_of(h), launcher=h, terminal=h if h.runs_in_terminal else None, transcript=h,
                         record=h, calls=h if h.hook else None, files=h,
                         machine=h if h.machine_route else None)


def get(name: HarnessName, home: Optional[str] = None) -> Optional[HarnessPlugin]:
    """The plugin of the harness `name` names (module doc); None for none. One a process."""
    h = harness(name, home)
    if h is None:
        return None
    key = (_home(home), h.name or name, id(h))
    with _lock:
        got = _plugins.get(key)
    if got is None:
        got = plugin_of(h)
        with _lock:
            _plugins[key] = got
    return got


def info(name: HarnessName, home: Optional[str] = None) -> Optional[HarnessInfo]:
    """The info of the harness `name` names (module doc); None for none."""
    got = get(name, home)
    return got.info if got is not None else None


def instance(name: str, entry: Optional[Dict[str, Any]] = None, home: str = "", stand_in: bool = True) -> Harness:
    """The class that starts harness `name` (module doc; launching's `harness_of` before step 20c)."""
    from . import HARNESSES, stub
    from .launching import LaunchError, _load_class, class_spec
    entry = entry or {}
    h = HARNESSES.get(name)
    spec = class_spec(entry)
    if spec:
        cls = _load_class(spec, home)
        if not (isinstance(cls, type) and issubclass(cls, Harness)):
            raise LaunchError(f"[harnesses.{name}] class {spec!r} is not a Harness")
        h = cls()
        h.name = h.name or name
    if h is None:
        raise LaunchError(f"no harness {name!r}: a built-in one ({', '.join(HARNESSES)}), or one of your own named by "
                          f"[harnesses.{name}] class")
    return stub.standing_in(h) if stand_in and stub.on() else h
