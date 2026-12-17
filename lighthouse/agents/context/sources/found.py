"""Which context sources there are, and which a group has on (DESIGN.md "Steps 16-21", 3.6): the apps whose manifest
(app.toml) has a [context_source] table, read by the agent layer itself -- it imports nothing of the platform -- from
where the platform finds apps, in its order (a later folder's app wins its name):

    LIGHTHOUSE_APPS_PATH       folders named in it, os.pathsep apart (an app being written)
    <home>/apps/       the home's own: what the platform installs
    SHIPPED            Lighthouse's own, first party: the repository's apps/ (in a wheel, the installer's copy of it)

    Source             one: its app's name and folder, and its [context_source] table
    find(home)         {name: Source} of every app that has one, first party or not
    runnable(home)     those the agent layer runs: first party ones (shipped, or in a folder LIGHTHOUSE_FIRST_PARTY_APPS
                       names: tests), whose manifest asks the capabilities they use -- `context` for any output,
                       `transcript` for `texts`, `reads` naming each type it `watches`. Another app's waits for the
                       platform to grant it (step 21's Apps page), so none is run yet
    on_in(config, sources) the names of those on in a group: its gatherer.toml's `context_sources` where it says, else
                       every one whose `default` is "on" where it ran pollers (its `pollers`, or no gatherer.toml yet)

Standard library only, and the settings (a group's, read by lighthouse/agents/settings/ alone)."""

import os
import tomllib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple, Union

from lighthouse.agents.settings import context as group_settings
from lighthouse.agents.settings.context import GroupSettings
from lighthouse.agents.model.plain import as_list, as_object, new_dict

PATH_ENV = "LIGHTHOUSE_APPS_PATH"
FIRST_PARTY_ENV = "LIGHTHOUSE_FIRST_PARTY_APPS"
FILE = "app.toml"
TABLE = "context_source"
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
_BUILT = os.path.join(_ROOT, "lighthouse", "platform", "apps")
SHIPPED = os.path.join(_ROOT, "apps") if os.path.isdir(os.path.join(_ROOT, "apps")) else _BUILT


@dataclass(frozen=True)
class Source:
    """One app's context source: what its [context_source] table says."""
    name: str
    folder: str
    entry: str
    outputs: Tuple[str, ...] = ()
    before_call: bool = True
    texts: bool = False
    watches: Tuple[str, ...] = ()
    default: bool = False
    first_party: bool = False
    capabilities: Dict[str, object] = field(default_factory=new_dict)

    def refusal(self) -> Optional[str]:
        """Why the agent layer does not run it now, or None."""
        if not self.first_party:
            return "not first party: another app's source waits for the platform to grant what it asks"
        caps = self.capabilities
        if self.outputs and not caps.get("context"):
            return "it outputs events but does not ask the `context` capability"
        if self.texts and not caps.get("transcript"):
            return "it asks `texts` but not the `transcript` capability"
        listed: Any = caps.get("reads")
        reads: List[Any] = as_list(listed) or []
        missing = [t for t in self.watches if t not in reads]
        if missing:
            return f"it watches {', '.join(missing)}, which its `reads` capability does not name"
        if not self.entry or ":" not in self.entry:
            return f"its entry {self.entry!r} is not module:Class"
        return None


def search_path(home: str) -> List[str]:
    given = [p for p in os.environ.get(PATH_ENV, "").split(os.pathsep) if p]
    return [*given, os.path.join(home, "apps"), SHIPPED]


def _first_party(folder: str) -> bool:
    parent = os.path.dirname(os.path.realpath(folder))
    roots = [SHIPPED, *[p for p in os.environ.get(FIRST_PARTY_ENV, "").split(os.pathsep) if p]]
    return any(parent == os.path.realpath(r) for r in roots if r)


def _strings(value: Any) -> Tuple[str, ...]:
    listed = as_list(value)
    return tuple(str(v) for v in listed) if listed is not None else ()


def read(folder: str) -> Optional[Source]:
    """The context source of the app in `folder`, or None: it has none (or its app.toml can't be read)."""
    try:
        with open(os.path.join(folder, FILE), "rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError):
        return None
    table = as_object(data.get(TABLE))
    if table is None or not isinstance(data.get("name"), str):
        return None
    caps: Dict[str, object] = as_object(data.get("capabilities")) or {}
    first = _first_party(folder)
    return Source(name=data["name"], folder=os.path.abspath(folder), entry=str(table.get("entry") or ""),
                  outputs=_strings(table.get("outputs")), before_call=bool(table.get("before_call", True)),
                  texts=bool(table.get("texts", False)), watches=_strings(table.get("watches")),
                  default=first and table.get("default") == "on", first_party=first, capabilities=dict(caps))


def find(home: str) -> Dict[str, Source]:
    found: Dict[str, Source] = {}
    for root in search_path(home):
        if not os.path.isdir(root):
            continue
        for entry in sorted(os.listdir(root)):
            folder = os.path.join(root, entry)
            if not os.path.isfile(os.path.join(folder, FILE)):
                continue
            got = read(folder)
            if got is not None:
                found[got.name] = got
            else:
                found.pop(_name_of(folder) or "", None)          # a later app of that name without one: none
    return found


def _name_of(folder: str) -> Optional[str]:
    try:
        with open(os.path.join(folder, FILE), "rb") as fh:
            name = tomllib.load(fh).get("name")
        return name if isinstance(name, str) else None
    except (OSError, tomllib.TOMLDecodeError):
        return None


def runnable(home: str) -> Dict[str, Source]:
    return {n: s for n, s in find(home).items() if s.refusal() is None}


def group_config(group: str) -> Optional[GroupSettings]:
    """The group's settings (its gatherer.toml, where ag's home keeps it) as the settings read them for the context
    sources (lighthouse/agents/settings/context.py's `group_read`): None when it has none yet; one that says nothing
    where it can't be read."""
    from lighthouse.agents.context.store.paths import group_dir
    return group_settings.group_read(group_dir(group))


def on_in(config: Union[None, GroupSettings, Dict[str, Any]], sources: Dict[str, Source]) -> List[str]:
    """The names of `sources` on in a group whose settings are `config` (None: it has none yet; a dict: its file's
    table as written), in their names' order: those it lists as `context_sources`, where it does; else the first party
    ones on by `default` -- where it lists pollers (it ran ag's file poller, which they take the place of) or has no
    gatherer.toml yet (a new group gets [groups] context_sources's); none where its gatherer.toml lists no poller or says
    nothing of them (it had none)."""
    if isinstance(config, dict):
        config = group_settings.group_of(config)
    if config is None:
        chosen, ran = None, True
    else:
        chosen, ran = config.context_sources, config.ran_pollers
    if chosen is not None:
        return [n for n in sorted(sources) if n in chosen]
    if not ran:
        return []
    return [n for n in sorted(sources) if sources[n].default]
