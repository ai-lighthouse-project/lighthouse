"""The agent layer's own settings in config.toml, typed (the model's settings.py: AgentSettings, StartSettings,
HarnessSection), and the file whole as AgentAPI's `config` shows it and its writes change it (DESIGN.md, "Step 20c":
settings read in one place; 3.11). Read from the file by files.py alone; standard library and the model only.

Each reader reads the file anew at each call, as it always has, so a change applies without a restart: an agent's
start (`agents`: its folder trusted; what a message opens), the harnesses a start offers (`listed`) and the one it
starts on by default (`start_harness`), a launch's harness (`harness_sections`), `ag`'s own run (`cli`), AgentAPI's
`config`.

Named as step 21's home move will name the sections, read from today's keys here (KEYS).

    agents(home)                 [platform]: AgentSettings -- its defaults where the file cannot be read or is not TOML
    harness_sections(home)       [harnesses], {name: HarnessSection} -- None where there is no file or no [cli]
                                 (every built-in harness, its defaults); ConfigError where it cannot be read, is not
                                 TOML, or is not a table of tables
    listed(home, names)          of `names`, the harnesses whose section there is, {name: HarnessSection} -- every one,
                                 its section empty, where there is no file or no [cli]; None where it cannot be read or
                                 is not TOML (none runs)
    start_harness(home)          [start] harness as written (step 25): the harness a new agent starts on where its start
                                 names none -- "" where none is set, or the file cannot be read or is not TOML
    start_group(home)            [start] group as written (step 35): the group a terminal's agent starts in and what
                                 starts at the list's top gets -- DEFAULT_GROUP where none is set, or the file cannot be
                                 read or is not TOML; "." as written (one group per terminal session)
    cli(path)                    `ag`'s: [cli] and its harnesses, (StartSettings, {name: HarnessSection}) -- none where
                                 there is no file; ConfigError where it is not TOML, or not shaped as they must be (a
                                 detach_key not one of DETACH_KEYS among them)
    cli_written(path)            whether the file has a [cli] (`ag` adds one where it has none)
    view(path, env)              the file as AgentAPI's `config` answers it: its text, `version`, why it does not parse,
                                 what it says
    set_defaults(path, version, policy, pollers, group, harness), save(path, text, version)   AgentAPI's writes
"""

import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple, cast

from lighthouse.agents.model.settings import DEFAULT_GROUP, DETACH_KEYS, AgentSettings, HarnessSection, StartSettings

from . import files
from .errors import BadSetting, ConfigError
from .text import set_key

#: Today's keys of the agent layer's settings, by the names step 21's home move gives them (3.11): the one place they
#: are mapped.
KEYS = {
    "agents": "platform",                       # [agents]               <- [platform]
    "agents.trust_folders": "platform.trust_folders",
    "agents.chat": "platform.chat",
    "start": "cli",                             # [start]                <- [cli]
    "start.group": "cli.gatherer",              # its `group`            <- [start] group
    "harnesses": "cli.harnesses",               # [harnesses.<name>]     <- [harnesses.<name>]
}
#: The group names the agent layer takes ("." one per session).
GROUP_NAME = re.compile(r"[A-Za-z0-9._-]+")


def agents(home: str) -> AgentSettings:
    try:
        cfg = files.load(files.config_file(home))
    except (OSError, ValueError):
        return AgentSettings()
    return AgentSettings.of(cfg.get("agents"))


def _tables(value: Any) -> bool:
    return isinstance(value, dict) and all(isinstance(e, dict) for e in cast(Dict[str, Any], value).values())


def harness_sections(home: str) -> Optional[Dict[str, HarnessSection]]:
    path = files.config_file(home)
    try:
        cfg = files.load(path)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    if "harnesses" not in cfg and "start" not in cfg:
        return None
    harnesses: Any = cfg.get("harnesses") or {}
    if not _tables(harnesses):
        raise ConfigError(f"{path}: [harnesses] is not a table of tables")
    return {name: HarnessSection(name, dict(entry)) for name, entry in cast(Dict[str, Dict[str, Any]], harnesses).items()}


def listed(home: str, names: Sequence[str]) -> Optional[Dict[str, HarnessSection]]:
    try:
        cfg: Any = files.load(files.config_file(home))
    except FileNotFoundError:
        cfg = None
    except (OSError, ValueError):
        return None
    entries: Any = {name: cast(Dict[str, Any], {}) for name in names} \
        if not isinstance(cfg, dict) or not ("harnesses" in cfg or "start" in cfg) \
        else cast(Dict[str, Any], cfg).get("harnesses")
    out: Dict[str, HarnessSection] = {}
    for name in names:
        entry = cast(Dict[str, Any], entries).get(name) if isinstance(entries, dict) else None
        if isinstance(entry, dict):
            out[name] = HarnessSection(name, cast(Dict[str, Any], entry))
    return out


def start_harness(home: str) -> str:
    try:
        cfg = files.load(files.config_file(home))
    except (OSError, ValueError):
        return ""
    value: Any = _table(cfg, "start").get("harness")
    return value.strip() if isinstance(value, str) else ""


def start_group(home: str) -> str:
    try:
        cfg = files.load(files.config_file(home))
    except (OSError, ValueError):
        return DEFAULT_GROUP
    value: Any = _table(cfg, "start").get("group")
    return value.strip() if isinstance(value, str) and value.strip() else DEFAULT_GROUP


def _read(path: str) -> Dict[str, Any]:
    """The file parsed; {} where there is none; ConfigError where it is not TOML."""
    if not files.exists(path):
        return {}
    try:
        return files.load(path)
    except files.NotToml as exc:
        raise ConfigError(f"{path}: {exc}") from exc


def platform_server(home: str) -> Optional[str]:
    """config.toml's `[platform] server` -- which platform `lighthouse start` runs as the home's web service, "python" or
    "ts" (DESIGN.md, "Step 15", choice 12; lighthouse/cli/supervised.py checks it) -- as written: None where it says none,
    or the file is not there or not TOML. (The command's, not the agent layer's: [platform] is no longer the agent
    layer's since step 21 moved it to [agents].)"""
    try:
        cfg = files.load(files.config_file(home))
    except (OSError, ValueError):
        return None
    section: Any = cfg.get("platform")
    value: Any = cast(Dict[str, Any], section).get("server") if isinstance(section, dict) else None
    return value if isinstance(value, str) else None


def cli_written(path: str) -> bool:
    got = _read(path)
    return "start" in got or "harnesses" in got


def cli(path: str) -> Tuple[StartSettings, Dict[str, HarnessSection]]:
    cfg = _read(path)
    start_: Any = cfg.get("start") or {}
    if not isinstance(start_, dict):
        raise ConfigError(f"{path}: [start] is not a table")
    table = cast(Dict[str, Any], start_)
    harnesses: Any = cfg.get("harnesses") or {}
    if not _tables(harnesses):
        raise ConfigError(f"{path}: [harnesses] is not a table of tables")
    key: Any = table.get("detach_key", DETACH_KEYS[0])
    if key not in DETACH_KEYS:
        raise ConfigError(f"{path}: [start] detach_key = {json.dumps(key, default=str)}: one of "
                          + " or ".join(json.dumps(k) for k in DETACH_KEYS))
    harness: Any = table.get("harness", "")
    if not isinstance(harness, str):
        raise ConfigError(f"{path}: [start] harness = {json.dumps(harness, default=str)}: a harness's name")
    start = StartSettings(table["group"], key, harness.strip()) if "group" in table \
        else StartSettings(detach_key=key, harness=harness.strip())
    return start, {name: HarnessSection(name, dict(entry)) for name, entry in cast(Dict[str, Dict[str, Any]], harnesses).items()}


# ---------------------------------------------------------------- the file whole: AgentAPI's config, set_defaults, save_config


def version(source: str) -> str:
    """A text's version: what a write is checked against (the file not changed since it was read)."""
    return hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]


def _table(cfg: Any, key: str) -> Dict[str, Any]:
    t = cast(Dict[str, Any], cfg).get(key) if isinstance(cfg, dict) else None
    return cast(Dict[str, Any], t) if isinstance(t, dict) else {}


def view(path: str, env: Dict[str, str], sources: Sequence[str] = ()) -> Dict[str, Any]:
    """The settings as the page shows them: the file's text and `version`, and what it says, read -- `error` when it
    does not parse; `env`, the variables that override the model's settings in the file; `sources`, the context sources
    there are (AgentAPI's wire names them as it named the pollers: `pollers` available). `exists` is False before ag
    first ran here."""
    source = files.text(path)
    out: Dict[str, Any] = {"path": path, "exists": source is not None, "text": source or "",
                           "version": version(source or ""), "error": "", "env": env}
    try:
        cfg = files.parse(source or "")
    except files.NotToml as exc:
        cfg, out["error"] = {}, str(exc)
    ctx, groups = _table(cfg, "context"), _table(cfg, "groups")
    llm = _table(ctx, "model")
    out["llm"] = {"model": str(llm.get("model") or ""),
                  "api_base": str(llm.get("api_base") or llm.get("url") or ""),
                  "key_env": str(llm.get("key_env") or "")}
    from .context import BUILT_IN
    out["policies"] = {"default": str(ctx.get("policy") or ""),
                       "available": sorted(set(BUILT_IN) | set(_table(ctx, "policies")))}
    on: Any = groups.get("context_sources")
    out["pollers"] = {"default": [str(p) for p in cast(List[Any], on)] if isinstance(on, list) else [],
                      "available": sorted(sources)}
    start_ = _table(cfg, "start")
    harness: Any = start_.get("harness")
    out["cli"] = {"gatherer": str(start_.get("group") or ""),
                  "harness": harness.strip() if isinstance(harness, str) else "",
                  "harnesses": {name: {k: v for k, v in cast(Dict[str, Any], entry).items()
                                       if isinstance(v, (str, int, float, bool, list))}
                                for name, entry in _table(cfg, "harnesses").items() if isinstance(entry, dict)}}
    return out


def _write(path: str, source: str, at: str) -> None:
    """config.toml written as `source`, when it still is what the page read (`at`, its version) and `source` parses."""
    if version(files.text(path) or "") != at:
        raise ConfigError("config.toml changed since it was loaded. Reload and try again.")
    problem = files.problem(source)
    if problem:
        raise BadSetting(f"not saved because the file doesn't parse: {problem}")
    files.write_beside(path, source, ".platform")


def set_defaults(path: str, at: str, policy: Optional[str] = None, pollers: Optional[List[str]] = None,
                 group: Optional[str] = None, sources: Optional[Sequence[str]] = None, harness: Optional[str] = None,
                 harnesses: Optional[Sequence[str]] = None) -> None:
    """[context] policy, [groups] context_sources, [start] group and harness: each given set, the rest of the file
    kept. A context source not among `sources` (those there are; None: not checked) is refused, as an unknown poller
    was -- but for one the file names already (its app gone since: kept as the file has it, so a page that sends the
    file's list back is not refused); a harness not among `harnesses` (those Lighthouse has; None: not checked) too -- ""
    sets none."""
    source = files.text(path)
    if source is None:
        raise ConfigError("there is no config.toml yet. Set the model first, or start Lighthouse once.")
    now = view(path, {})
    source = now["text"]
    if policy is not None:
        if policy not in now["policies"]["available"]:
            raise BadSetting(f"no policy {policy!r}: the built-in ones, or [context.policies]")
        source = set_key(source, "context", "policy", policy)
    if pollers is not None:                              # (AgentAPI's `pollers`: a new group's context sources)
        named = set(now["pollers"]["default"])         # (the file's own: kept, found or not)
        unknown = [p for p in pollers if sources is not None and p not in sources and p not in named]
        if unknown:
            raise BadSetting(f"no context source {', '.join(unknown)}: the ones there are, "
                             f"{', '.join(sorted(sources or ())) or 'none'}")
        source = set_key(source, "groups", "context_sources", list(pollers))
    if group is not None:
        group = group.strip()
        if group != "." and not GROUP_NAME.fullmatch(group):
            raise BadSetting("a gatherer name can only contain letters, digits, '.', '_' and '-' (or \".\" for one per session)")
        source = set_key(source, "start", "group", group)
    if harness is not None:
        harness = harness.strip()
        if harness and harnesses is not None and harness not in harnesses:
            raise BadSetting(f"no harness {harness!r}: one of {', '.join(harnesses) or 'none'}")
        source = set_key(source, "start", "harness", harness)
    _write(path, source, at)


def save(path: str, source: str, at: str) -> None:
    """config.toml replaced by `source`, as the reader edited it."""
    _write(path, source if source.endswith("\n") else source + "\n", at)
