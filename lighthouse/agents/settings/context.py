"""The context's settings, typed (DESIGN.md, "Step 20c": settings read in one place; 3.11): config.toml's [policies] and
[pollers] -- a new group's policy and pollers, the policies and pollers there are, the context model -- and each group's
gatherer.toml -- its policy (fixed once read: ag's home refuses another once the group's reads were made by one), its
pollers, its policy's options, its context sources. Read from the files by files.py alone; standard library only.

Named as step 21's home move will name them, read from today's keys here (KEYS):

    PolicyEntry      a policy the catalog names ([context.policies.<name>]): its class, by "module:Class" or `file`
                     (in plugins/) or `module` with "Class", and its options (ag's PolicySpec)
    PollerEntry      a poller the catalog names ([pollers.available.<name>]): a name alone since step 20 (ag's
                     PollerSpec)
    ModelSettings    the context model ([context.model], step 21's [context.model]): the model, where its calls go, the
                     variable that holds its key, an LLM class of the user's own, whether prompts are logged, and the
                     keys offered to the LLM's constructor
    GroupSettings    a group's gatherer.toml (step 21's groups/<g>.toml): its policy, pollers, options and context
                     sources (ag's GroupConfig)

    section(cfg, kind), available(cfg, kind)        a section of config.toml / its catalog, ConfigError where not a table
    policies(cfg), pollers(cfg), default_policy(cfg), default_pollers(cfg), model(cfg), class_of(entry, what),
    workers(cfg)
    group(path, name, default_policy)   a group's settings read: ConfigError where not TOML
    group_read(folder)                  a group's settings as the context sources read them: None for none yet; empty
                                        where it cannot be read
    group_policy_named(folder)          the policy it names, None for none (or none to read): the view's
    group_made(folder)                  when it was written (made, for a group no agent ran in yet): the view's
    group_exists(folder), group_is_file(folder)   whether it has one (which groups exist: the store's answer)
    group_toml(cfg), write_group(cfg), make_group_from(folder, made_folder, name, made)   writing one
    make_config(path, template), config_cached(path), set_llm_keys(path, values)   ag's home's config.toml
"""

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple, cast

from . import files
from .errors import ConfigError
from .text import set_keys, toml_value

#: Today's keys of the context's settings, by the names step 21's home move gives them (3.11): the one place they are
#: mapped.
KEYS = {
    "context": "context",                   # [context]
    "context.policy": "context.policy",     # its `policy`: a new group's policy
    "context.model": "context.model",       # [context.model]: the context model
    "context.policies": "context.policies",     # the policy catalog: the user's own ([context.policies.<name>])
    "groups.context_sources": "groups.context_sources",   # a new group's context sources
}
#: The policies that come with Lighthouse, by name: no class path in the settings names them (3.11).
BUILT_IN = {"proactive_context_manager": ("lighthouse.agents.context.policies.proactive_context_manager",
                                          "ProactiveContextManager")}
#: The policy a group gets where [policies] names no default.
DEFAULT_POLICY = "proactive_context_manager"
#: Models of a coding agent's CLI, run on its login: CLIClient's (lighthouse/agents/context/llm/cli_client.py).
CLI_MODELS = ("claude-code", "codex")
#: [context.model]'s own keys; any other is offered to the LLM's constructor.
LLM_KEYS = ("model", "api_base", "key_env", "url", "class", "file", "module", "log_prompts")


@dataclass
class PolicyEntry:
    name: str
    file: Optional[str] = None
    module: Optional[str] = None
    cls: Optional[str] = None
    options: Dict[str, Any] = field(default_factory=lambda: cast(Dict[str, Any], {}))

    @property
    def origin(self) -> str:
        return f"{self.file or self.module}:{self.cls}"


@dataclass
class PollerEntry:
    name: str
    file: Optional[str] = None
    module: Optional[str] = None
    cls: Optional[str] = None
    args: Dict[str, Any] = field(default_factory=lambda: cast(Dict[str, Any], {}))

    @property
    def origin(self) -> str:
        return f"{self.file or self.module}:{self.cls}"


@dataclass
class GroupSettings:
    """A group's gatherer.toml (module doc). `context_sources`: the names it lists, None where it lists none (or not as
    a list); `ran_pollers`: it lists pollers (it ran ag's file poller, which the context sources on by default took
    the place of)."""
    name: str
    policy: str
    pollers: List[Any]
    options: Dict[str, Any]
    path: str
    context_sources: Optional[List[Any]] = None
    ran_pollers: bool = False


@dataclass(frozen=True)
class ModelSettings:
    """The context model, [context.model] (module doc): `table` as written; its settings read of it as ag's home reads
    them."""
    table: Dict[str, Any]

    @property
    def model(self) -> str:
        """The model named; "" for none."""
        return str(self.table.get("model") or "")

    @property
    def api_base(self) -> Any:
        """Where its calls go, as written: `api_base`, else `url` (its other name); falsy for the provider's own."""
        return self.table.get("api_base") or self.table.get("url")

    @property
    def key_env(self) -> str:
        """The variable that holds its key: `key_env`, else LITELLM_KEY where a `url` is given; "" for the provider's
        own."""
        return str(self.table.get("key_env") or ("LITELLM_KEY" if self.table.get("url") else ""))

    @property
    def own_class(self) -> bool:
        """Whether it names an LLM class of the user's own (`class`)."""
        return bool(self.table.get("class"))

    @property
    def log_prompts(self) -> bool:
        return bool(self.table.get("log_prompts"))

    @property
    def offered(self) -> Dict[str, Any]:
        """Its keys that are not its own (LLM_KEYS): offered to the LLM's constructor (e.g. claude_command)."""
        return {k: v for k, v in self.table.items() if k not in LLM_KEYS}


# ---------------------------------------------------------------- config.toml's sections


def section(cfg: Dict[str, Any], kind: str) -> Dict[str, Any]:
    got: Any = cfg.get(kind) or {}
    if not isinstance(got, dict):
        raise ConfigError(f"[{kind}] is not a table")
    return cast(Dict[str, Any], got)


def available(cfg: Dict[str, Any], kind: str) -> Dict[str, Any]:
    """[context.policies]: the catalog of the user's own policies (`kind` "policies"); none of pollers (step 21)."""
    if kind != "policies":
        return {}
    got: Any = section(cfg, "context").get("policies") or {}
    if not isinstance(got, dict):
        raise ConfigError("[context.policies] is not a table")
    return cast(Dict[str, Any], got)


def class_of(entry: Dict[str, Any], what: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """(file, module, class) of a catalog entry: `class = "module:Class"`, or `file` (in plugins/) or `module` with
    `class = "Class"`."""
    cls, file, module = entry.get("class"), entry.get("file"), entry.get("module")
    if not isinstance(cls, str) or not cls:
        raise ConfigError(f"{what} names no `class`")
    if not file and not module:
        module, _, cls = cls.partition(":")
        if not cls:
            raise ConfigError(f"{what}: `class` is \"module:Class\" (or give `file`/`module`)")
    return file, module, cls


def policies(cfg: Dict[str, Any]) -> Dict[str, PolicyEntry]:
    """Every policy there is: the built-in ones by name (BUILT_IN), and the user's own the catalog names
    ([context.policies.<name>]: a file in plugins/ and its class, or "module:Class"), one of the same name in its
    place."""
    found: Dict[str, PolicyEntry] = {name: PolicyEntry(name, module=module, cls=cls)
                                     for name, (module, cls) in BUILT_IN.items()}
    for name, entry in available(cfg, "policies").items():
        if not isinstance(entry, dict):
            raise ConfigError(f"[context.policies.{name}] is not a table")
        table = cast(Dict[str, Any], entry)
        if "pollers" in table:
            raise ConfigError(f"[context.policies.{name}] names pollers: a policy has none; "
                              f"a group's context sources are [groups] context_sources, or its own file's")
        if "class" not in table and name in BUILT_IN:   # a built-in one's options alone
            module, cls = BUILT_IN[name]
            found[name] = PolicyEntry(name, module=module, cls=cls, options=dict(table.get("options") or {}))
            continue
        file, module, cls = class_of(table, f"[context.policies.{name}]")
        found[name] = PolicyEntry(name, file=file, module=module, cls=cls, options=dict(table.get("options") or {}))
    return found


def pollers(cfg: Dict[str, Any]) -> Dict[str, PollerEntry]:
    """No poller since step 21: context sources took their place (a group's `context_sources`)."""
    return {}


def default_pollers(cfg: Dict[str, Any]) -> List[str]:
    """[groups] context_sources: the context sources a new group has on (default: every first-party one on by its
    `default`, where the file says none)."""
    names: Any = section(cfg, "groups").get("context_sources")
    if names is None:
        return list(DEFAULT_SOURCES)
    if not isinstance(names, list) or not all(isinstance(n, str) for n in cast(List[Any], names)):
        raise ConfigError("[groups] context_sources is not a list of context sources' names")
    return list(cast(List[str], names))


#: The context sources a new group has on where [groups] says none: none (Lighthouse comes with no context source).
DEFAULT_SOURCES: Tuple[str, ...] = ()


def default_policy(cfg: Dict[str, Any]) -> str:
    """[context] policy: the policy a new group gets."""
    return str(section(cfg, "context").get("policy") or DEFAULT_POLICY)


#: How many workers the context service's pool has where [context] says none (DESIGN.md, step 22: not one per group,
#: not one for every group -- four groups' calls in one interpreter took 117-130 ms a call against 12-18 ms in their own).
DEFAULT_WORKERS = 4


def workers(cfg: Dict[str, Any]) -> int:
    """[context] workers: the context service's pool's workers (lighthouse/agents/context/service.py), at least one.
    ConfigError where it is not a whole number."""
    given: Any = section(cfg, "context").get("workers", DEFAULT_WORKERS)
    if not isinstance(given, int) or isinstance(given, bool):
        raise ConfigError(f"[context] workers is a whole number of processes, not {given!r}")
    return max(1, given)


def model(cfg: Dict[str, Any]) -> ModelSettings:
    """[context.model], the context model."""
    return ModelSettings(section(cfg, "context").get("model") or {})


# ---------------------------------------------------------------- ag's home's config.toml


def make_config(path: str, template: str) -> None:
    """config.toml made as `template` where there is none."""
    if not files.exists(path):
        files.write_whole(path, template)


def config_cached(path: str) -> files.Cached:
    """config.toml's parse, read again when it changes (ag's home's `config`)."""
    return files.Cached(path)


def set_llm_keys(path: str, values: Dict[str, Optional[str]]) -> None:
    """[context.model]'s keys set as `set_keys` takes them, the rest of the file kept: ConfigError where it would then not
    parse (and it is not written)."""
    source = "\n".join(set_keys(files.lines(path), "context.model", values)) + "\n"
    problem = files.problem(source)
    if problem:
        raise ConfigError(f"{path}: not written, it would not parse: {problem}")
    files.write(path, source)


def set_table_keys(path: str, table: str, values: Dict[str, Optional[str]]) -> None:
    """Keys of `[table]` set as `set_keys` takes them, the rest of the file kept, written as it is made."""
    files.write(path, "\n".join(set_keys(files.lines(path), table, values)) + "\n")


# ---------------------------------------------------------------- a group's gatherer.toml


def group(path: str, name: str, default_policy: Callable[[], str]) -> GroupSettings:
    """The group's settings, its file at `path` (made: ag's home makes it where it has none): ConfigError where it is
    not TOML. Its policy, where it names none, is `default_policy()`."""
    try:
        data = files.load(path)
    except files.NotToml as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    return _group(name, data, path, default_policy)


def _group(name: str, data: Dict[str, Any], path: str, default_policy: Callable[[], str],
           strict: bool = True) -> GroupSettings:
    """`strict`: as ag's home reads a group's file -- its pollers and options taken as a list and a table, raising where
    they cannot be (a TypeError or ValueError); else, as the context sources read it, anything else none. (Read at each
    model call: no `cast` calls here, each a call of its own.)"""
    sources: Any = data.get("context_sources")
    ran: Any = data.get("pollers")
    given: Any = data.get("options")
    policy = str(data.get("policy") or default_policy())
    is_list = isinstance(ran, list)
    if strict:
        listed: List[Any] = list(ran or [])
        options: Dict[str, Any] = dict(given or {})
    else:                                   # (the file's values, of any type: TOML's -- not cast, see above)
        listed = list(ran) if is_list else []                                   # pyright: ignore[reportUnknownArgumentType]
        options = dict(given) if isinstance(given, dict) else {}                # pyright: ignore[reportUnknownArgumentType]
    return GroupSettings(name, policy, listed, options, path,
                         sources if isinstance(sources, list) else None,       # pyright: ignore[reportUnknownArgumentType]
                         is_list and bool(ran))                                 # pyright: ignore[reportUnknownArgumentType]


def group_of(data: Dict[str, Any], name: str = "", path: str = "") -> GroupSettings:
    """A group's settings of its file's table as parsed (`data`), as the context sources read them: its policy ""
    where it names none."""
    return _group(name, data, path, lambda: "", strict=False)


def group_read(folder: str) -> Optional[GroupSettings]:
    """The group's settings as the context sources read them: None where it has no file yet; one that says nothing
    (no sources listed, no pollers) where it cannot be read or is not TOML."""
    path = files.group_file(folder)
    try:
        data = files.load(path)
    except FileNotFoundError:
        return None
    except (OSError, files.NotToml):
        data = {}
    return _group(folder, data, path, lambda: "", strict=False)


#: Each group file's policy as last parsed, by the file's bytes: the view asks it of every group at each home read --
#: the file read each time, its parse done again only when what it read changed.
_NAMED: Dict[str, Tuple[bytes, Optional[str]]] = {}


def group_policy_named(folder: str) -> Optional[str]:
    """The policy the group's file names, as written; None where it names none, or has no file, or it cannot be read
    as settings. The file read at each call (a change shows at once); parsed again when its bytes changed."""
    path = files.group_file(folder)
    try:
        source = files.raw(path)
    except OSError:
        return None
    kept = _NAMED.get(path)
    if kept is not None and kept[0] == source:
        return kept[1]
    try:
        named = files.parse_raw(source).get("policy")
    except ValueError:
        return None
    got = named if isinstance(named, str) else None if named is None else str(named)
    _NAMED[path] = (source, got)
    return got


def group_made(folder: str) -> Optional[float]:
    """When the group's file was written: when it was made, for a group no agent ran in yet; None for none."""
    try:
        return files.mtime(files.group_file(folder))
    except OSError:
        return None


def group_exists(folder: str) -> bool:
    return files.exists(files.group_file(folder))


def group_is_file(folder: str) -> bool:
    return files.isfile(files.group_file(folder))


def group_toml(cfg: GroupSettings) -> str:
    sources = cfg.context_sources if cfg.context_sources is not None else cfg.pollers
    lines = [f"# The group {cfg.name}: its policy (fixed once it has been read), and its",
             "# context sources (change them any time). Made from config.toml's [context] and [groups].",
             f"policy = {toml_value(cfg.policy)}", f"context_sources = {toml_value(list(sources))}", "", "[options]",
             "# this group's overrides of the policy's options"]
    lines += [f"{k} = {toml_value(v)}" for k, v in cfg.options.items()]
    return "\n".join(lines) + "\n"


def write_group(cfg: GroupSettings) -> None:
    import os
    os.makedirs(os.path.dirname(cfg.path), exist_ok=True)
    files.write_whole(cfg.path, group_toml(cfg))


def make_group_from(folder: str, made_folder: str, name: str, made: str) -> None:
    """The new group `made` (its folder `made_folder`) given the settings of `name` (in `folder`) -- its policy, pollers,
    options -- as written, its first line naming the new one. OSError where one cannot be read or written."""
    source = files.text(files.group_file(folder))
    if source is None:
        raise FileNotFoundError(files.group_file(folder))
    files.write(files.group_file(made_folder), source.replace(f"The group {name}:", f"The group {made}:", 1)
                .replace(f"The gatherer {name}:", f"The group {made}:", 1))
