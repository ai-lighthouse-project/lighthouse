"""Making a group's manager (lighthouse/agents/context/manager.py): its policy, as the group's settings name it, built
with the context model the policies call and the token counter -- from the home's settings (LIGHTHOUSE_HOME, else
~/.lighthouse), read and written by the settings alone (lighthouse/agents/settings/).

    home(root)               the home's Home, one per process; `manager(group)` its manager for a group: the context
                             service's factory, and its jobs' (`PolicyJobs`)
    Home.manager(group)      a new manager: the group's policy (`build_policy`), with its options -- refused if the
                             group was read with another policy (`locked_policy`)
    Home.llm(), model(), api_base(), llm_problem()   the context model: its client, as [context.model] names it
                             (models/: LiteLLMClient, CLIClient, or a class of one's own), and what it runs on
    Home.tokenizer()         the token counter (models/' Tiktoken)
    Home.group(group)        a group's settings, its file made from the defaults the first time it is seen
    contract(h, group, ...)  what a run takes: the policy, its event types, the model (a harness's launch checks it)

    <home>/config.toml              the home's settings: [context] (the policy a new group gets, the context model the
                                    policies call, the user's own policies), [groups] (a new group's context sources),
                                    and the agent layer's own ([start], [harnesses], [agents])
    <home>/plugins/                 your Python files, with your policies
    <home>/groups/<name>.toml       a group's settings: its policy, that policy's options, its context sources
    <home>/log.db, agents/context.db  the log (every group's events) and the context side's own tables
    <home>/agents/logs/             the context side's logs: groups/<name>/server.log (what each request came to),
                                    the hook servers', llm/ (the context model's calls); the context service's own,
                                    its workers' and its jobs' are in <home>/logs/ (context.log, context-<n>.log,
                                    jobs/context-<job>.log)

The POLICIES: the built-in ones by name (proactive_context_manager), and the user's own the settings name:

    [context]
    policy = "proactive_context_manager"   the policy a new group gets
    [context.model]                     the LLM the policies call: model ("provider/model" through LiteLLM, or
                                        claude-code/<model>, codex/<model> on that CLI's login), api_base, key_env,
                                        class; log_prompts (keep each call's system text and prompt)
    [context.policies.mine]             your own: a class (or factory) in plugins/, built with whichever of
    file = "mine.py"                    format=, llm=, options=, tokenizer=, jobs= it takes -- or any importable
    class = "MyPolicy"                  "module:Class"; the same class with other options is a variant
    [groups]
    context_sources = []                the context sources a new group has on (an app's, by its name)

A GROUP's file is made the first time the group is seen, from `[context] policy` and `[groups] context_sources`, and
read from then on:

    policy = "proactive_context_manager"
    context_sources = []
    [options]                           this group's overrides of the policy's options

Its context sources may be changed at any time (the file is re-read when it changes). Its policy may not change, once
the group has been read with another: a different policy is a different contract and different tables, so that is
refused -- start a new group.
"""
import contextlib
import importlib
import importlib.util
import inspect
import json
import os
import shutil
import sys
import threading
from typing import Any, Dict, Iterator, List, Optional, Tuple, cast

from lighthouse.agents import settings
from lighthouse.agents.settings import context as group_settings
from lighthouse.agents.settings import files as settings_files
from lighthouse.utils import imports

from .store import paths

TEMPLATE = '''# This home's settings, by who reads them (Lighthouse's agent layer, lighthouse/agents/settings/):
#   [context]               the context manager: the policy a new group gets, the context model the
#                           policies call, the user's own policies
#   [groups]                what a new group gets besides its policy: its context sources
#   [start], [harnesses]    how Lighthouse starts each harness (added the first time `lighthouse` runs)
#   [agents]                how the agent layer runs agents: folders trusted, what a message opens
#
# What a group runs is its own groups/<name>.toml, made when the group is first seen: its policy
# (`lighthouse <harness> --group NAME --policy P`, else [context] policy -- fixed once the group has been
# read with it) and its context sources (else [groups] context_sources -- edit its file to change them).
# The built-in policies are named, never a class path: proactive_context_manager.
# `lighthouse config list` shows the policies as they resolve; `lighthouse config show NAME` a group.

# ================================================================ context

[context]
policy = "proactive_context_manager"    # the policy a new group gets when none is named

# The model the policies call. `model` is a coding agent on its own login,
# claude-code/<model> or codex/<model>, or any other "provider/model" through LiteLLM,
# e.g. "gemini/gemini-3.8-flash". `api_base` and `key_env` are for LiteLLM only; without
# `key_env`, the key is the provider's own variable, e.g. GEMINI_API_KEY.
[context.model]
model = ""                              # required: no default (LIGHTHOUSE_LLM_MODEL)
# api_base = "http://127.0.0.1:4011/v1" # a LiteLLM proxy, or any OpenAI-compatible endpoint (LIGHTHOUSE_LLM_URL)
# key_env = "LITELLM_KEY"               # the variable holding the key (LIGHTHOUSE_LLM_KEY)

# ---------------------------------------------------------------- your own policies
# Earlier history as sections, built in the background; file-change notices; the user's
# requests to the other channels, shown during a task: proactive_context_manager, built in.
#
# A variant: the built-in policy with other options. Its budgets must add up to less than its
# max_context_tokens; the rest is headroom before the next build.
# [context.policies.pcm_small]
# class = "lighthouse.agents.context.policies.proactive_context_manager:ProactiveContextManager"
# [context.policies.pcm_small.options]
# max_context_tokens = 100000
#
# Your own: a Policy subclass (or a factory) in plugins/mine.py, built with whichever of
# format=, llm=, options=, tokenizer=, jobs= it takes -- or any importable "module:Class".
# [context.policies.mine]
# file = "mine.py"
# class = "MyPolicy"
# options = {}

# ================================================================ groups

[groups]
context_sources = []                     # the context sources a new group has on (an app's, by its name)
'''


#: The settings' error (lighthouse/agents/settings/errors.py: one for the context side, the command and the agent
#: layer): a policy or a context source that cannot be resolved or built, or a group's settings that ask for something
#: not allowed.
ConfigError = settings.ConfigError
#: A policy and a group's settings as the settings read them (lighthouse/agents/settings/context.py).
PolicySpec = settings.PolicyEntry
GroupConfig = settings.GroupSettings
#: Writing TOML (the little we need), and a group's file: the settings' (text.py, context.py).
group_toml = group_settings.group_toml
set_keys = settings.set_keys
set_table_keys = group_settings.set_table_keys
group_file = settings.group_file
write_whole = settings_files.write_whole

# ---------------------------------------------------------------- the home

#: Models of a coding agent's CLI, run on its login: CLIClient's (lighthouse/agents/context/models/cli_client.py).
CLI_MODELS = settings.CLI_MODELS
#: [context.model]'s own keys; any other is offered to the LLM's constructor.
LLM_KEYS = settings.LLM_KEYS
#: [context.model]'s settings, as the docs list them: (key, for which models, default, what it
#: does, the environment variable that overrides it).
LLM_SETTINGS = (
    ("model", "all", "none", "The model: claude-code/<model> or codex/<model> for a coding agent on its "
                             "own login, any other \"provider/model\" through LiteLLM. Without one, Lighthouse "
                             "warns at launch and every call of the context model fails.", "LIGHTHOUSE_LLM_MODEL"),
    ("api_base", "LiteLLM", "the provider's", "Send every call to this server instead.", "LIGHTHOUSE_LLM_URL"),
    ("key_env", "LiteLLM", "the provider's variable", "The environment variable that holds the API key.",
     "LIGHTHOUSE_LLM_KEY (the key itself)"),
    ("claude_command", "claude-code", "\"claude\"", "The Claude Code executable, found on `PATH`.", ""),
    ("codex_command", "codex", "\"codex\"", "The Codex executable, found on `PATH`.", ""),
    ("log_prompts", "all", "false", "Keep each call's system text and prompt, whole, in `~/.lighthouse/agents/logs/llm/`. "
                                    "Usage, timing and the answer are always logged.", ""),
    ("class", "your own", "none", "An LLM implementation of your own, named like a policy's `class` (with "
                                  "`file` or `module` if needed), instead of the two above.", ""),
)


class Home:
    """The policies the home knows, its groups' settings, and what a group's manager is built of, under one home."""

    def __init__(self, root: Optional[str] = None):
        self.root = os.path.abspath(os.path.expanduser(root or paths.HOME))
        self.config_path = settings.config_file(self.root)
        self.plugins = os.path.join(self.root, "plugins")
        self._loaded = group_settings.config_cached(self.config_path)   # its parse, read again when it changes
        self._model: Optional[Tuple[dict, settings.ModelSettings]] = None   # [context.model] typed, of that parse
        self._modules: Dict[str, Any] = {}
        self._lock = threading.RLock()                    # the server's lanes share the home: its loads

    # ---- the registry

    def ensure(self) -> None:
        """The home, its plugins directory, and a config.toml (TEMPLATE), if there is none."""
        os.makedirs(self.plugins, exist_ok=True)
        group_settings.make_config(self.config_path, TEMPLATE)

    def config(self) -> dict:
        """config.toml, parsed (by the settings: lighthouse/agents/settings/); re-read when it changes."""
        self.ensure()
        return self._loaded.read()

    # ---- the file's sections: the settings' reads of them (context.py), typed

    def model_settings(self) -> settings.ModelSettings:
        """[context.model]: the context model's settings -- made again when config.toml was read again (`config`'s parse
        a new one), else the ones made of it already: an LLM's build asks them a few times."""
        cfg = self.config()
        made = self._model
        if made is not None and made[0] is cfg:
            return made[1]
        got = group_settings.model(cfg)
        self._model = (cfg, got)
        return got

    def _llm_config(self) -> dict:
        return self.model_settings().table

    _where = staticmethod(group_settings.class_of)

    def policies(self) -> Dict[str, PolicySpec]:
        """Every policy the catalog names ([context.policies]): nothing else
        is known -- the harness knows no policy of its own."""
        return group_settings.policies(self.config())

    def pollers(self) -> Dict[str, Any]:
        """The settings' catalog of pollers: none since step 21 -- the context sources took their place (a group's
        `context_sources`, `default_pollers`)."""
        return group_settings.pollers(self.config())

    def default_pollers(self) -> List[str]:
        """[groups] context_sources: the context sources a new group gets, whatever its policy."""
        return group_settings.default_pollers(self.config())

    def default_policy(self) -> str:
        return group_settings.default_policy(self.config())

    def workers(self) -> int:
        """[context] workers: the context service's pool (lighthouse/agents/context/service.py)."""
        return group_settings.workers(self.config())

    # ---- loading classes

    def _load(self, file: Optional[str], module: Optional[str], cls: Optional[str], what: str):
        if not cls:
            raise ConfigError(f"{what}: no `class`")
        imports.on_path([self.plugins])                      # plugins may import each other
        if file:
            path = file if os.path.isabs(file) else os.path.join(self.plugins, file)
            path = os.path.expanduser(path)
            if not os.path.exists(path):
                raise ConfigError(f"{what}: {path} does not exist")
            key = f"lighthouse_plugins.{os.path.splitext(os.path.basename(path))[0]}"
            with self._lock:                                 # loaded once, whole, before any lane uses it
                mod = self._modules.get(path)
                if mod is None:
                    try:                                     # run as lighthouse_plugins.<its stem>, in sys.modules first
                        mod = imports.module(path, name=key, keep=True, file=True)
                    except Exception as exc:  # noqa: BLE001
                        raise ConfigError(f"{what}: {path} failed to load: {exc!r}") from exc
                    self._modules[path] = mod
        elif module:
            try:
                mod = importlib.import_module(module)
            except Exception as exc:  # noqa: BLE001
                raise ConfigError(f"{what}: cannot import {module}: {exc!r}") from exc
        else:
            raise ConfigError(f"{what}: needs `file` (in plugins/) or `module`")
        try:
            return getattr(mod, cls)
        except AttributeError as exc:
            raise ConfigError(f"{what}: no {cls} in {file or module}") from exc

    def policy_class(self, spec: PolicySpec):
        return self._load(spec.file, spec.module, spec.cls, f"policy {spec.name}")

    # ---- building

    def llm_class(self):
        """The LLM implementation [context.model] names (`class`, as a policy's:
        "module:Class", or `file`/`module` with "Class"); without one,
        CLIClient for a coding agent's CLI (claude-code/..., codex/...), else
        LiteLLMClient."""
        from lighthouse.agents.context.models import CLIClient, LiteLLMClient
        cfg = self.model_settings()
        if cfg.own_class:
            return self._load(*self._where(cfg.table, "[context.model]"), "[context.model]")
        return CLIClient if self.model().partition("/")[0] in CLI_MODELS else LiteLLMClient

    def llm(self):
        """The LLM the policies call: llm_class(), built with whichever of these
        its constructor takes -- api_base, api_key, log_dir, log_prompts, home,
        and [context.model]'s other keys (e.g. claude_command) -- and the model
        a policy's calls default to set on it.

        Raises:
            ConfigError: the class cannot be loaded or built.
        """
        cfg = self.model_settings()
        base = self.api_base()
        key_env = cfg.key_env                                # url: api_base's other name (LITELLM_KEY)
        key = os.environ.get("LIGHTHOUSE_LLM_KEY") or (os.environ.get(key_env) if key_env else None)
        if base and not key:
            key = "sk-local"                                 # a server of our own may want some key
        offered = cfg.offered
        offered.update(api_base=base, api_key=key, log_dir=os.path.join(self.root, "agents", "logs", "llm"),
                       log_prompts=cfg.log_prompts,
                       home=self.root)
        cls = self.llm_class()
        try:
            params = inspect.signature(cls).parameters
            takes_all = any(p.kind is p.VAR_KEYWORD for p in params.values())
            client = cls(**{k: v for k, v in offered.items() if takes_all or k in params})
        except Exception as exc:  # noqa: BLE001
            raise ConfigError(f"[context.model]: {getattr(cls, '__name__', cls)} could not be built: {exc!r}") from exc
        client.model = self.model()                          # the model a policy's calls default to
        return client

    def api_base(self) -> Optional[str]:
        """The server every call goes to, or None for the provider's own API. A
        `url` (a Responses API endpoint, ".../v1/responses") is taken as its
        base."""
        return self.api_base_of(os.environ.get("LIGHTHOUSE_LLM_URL") or self.model_settings().api_base)

    def model(self) -> str:
        """The model the policies call: LIGHTHOUSE_LLM_MODEL, else [context.model] model; "" when
        neither is set -- there is no default, and every call then fails (logged)."""
        return os.environ.get("LIGHTHOUSE_LLM_MODEL") or self.model_settings().model

    def llm_problem(self) -> str:
        """Why the context model's LLM cannot run in this Python, or "": a codex/ model
        needs OpenAI's Codex SDK (openai_codex) importable here."""
        model = self.model()
        if self.model_settings().own_class or model.partition("/")[0] != "codex":
            return ""
        if importlib.util.find_spec("openai_codex") is None:
            return (f"the context model {model} runs through OpenAI's Codex SDK, which is not installed "
                    f"for {sys.executable}: pip install openai-codex")
        return ""

    def set_llm(self, model: Optional[str] = None, api_base: Optional[str] = None,
                key_env: Optional[str] = None) -> dict:
        """Write [context.model] in config.toml: each of `model`, `api_base`,
        `key_env` that is given (None: left as it is; "": removed). Only those
        lines change -- the rest of the file, comments included, stays. An
        older config's `url` becomes `api_base` (unless one is given) and goes.
        Every group reads it on its next call. Returns the section as written.

        Raises:
            ConfigError: the file would not parse after the change.
        """
        self.ensure()
        old = self._llm_config()
        if old.get("url") and api_base is None and not old.get("api_base"):
            api_base = str(self.api_base_of(old["url"]) or "")
        values = {"model": model, "api_base": api_base, "key_env": key_env}
        if old.get("url"):
            values["url"] = ""
        group_settings.set_llm_keys(self.config_path, values)     # ConfigError where it would not parse: not written
        self._loaded.forget()
        return dict(self._llm_config())

    def model_said(self) -> List[str]:
        """[context.model] as `lighthouse config model` shows it, line by line: the model, where it runs (a CLI's
        executable and login, or LiteLLM's server and key), its class, the file -- and what overrides it from the
        environment, and a model that names no provider."""
        cfg = self._llm_config()
        base = self.api_base_of(cfg.get("api_base") or cfg.get("url"))
        key_env = str(cfg.get("key_env") or ("LITELLM_KEY" if cfg.get("url") else ""))
        out = [f"model:     {cfg.get('model') or '(none set: every call fails until one is)'}"]
        cli = str(cfg.get("model") or "").partition("/")[0]
        if cli in CLI_MODELS and not cfg.get("class"):
            command = str(cfg.get(f"{cli.replace('-code', '')}_command") or ("claude" if cli == "claude-code" else "codex"))
            found = shutil.which(command)
            if cli == "codex":
                sdk = importlib.util.find_spec("openai_codex") is not None
                out.append(f"runs:      {command} ({found or 'NOT FOUND on PATH'}), kept running, through the Codex SDK "
                           f"({'installed' if sdk else 'NOT INSTALLED: pip install openai-codex'})")
            else:
                out.append(f"runs:      {command} ({found or 'NOT FOUND on PATH'}), headless, once per call")
            out.append(f"login:     {command}'s own -- a subscription's calls count against its limits")
            if base or key_env:
                out.append("note:      api_base and key_env are not used by this model")
        else:
            out.append("api_base:  " + (base or "(the provider's own API)"))
            out.append("key:       " + (f"${key_env} ({'set' if os.environ.get(key_env) else 'NOT SET'})" if key_env
                                        else "the provider's own variable (e.g. GEMINI_API_KEY)"))
        if cfg.get("class"):
            out.append(f"class:     {cfg['class']}")
        out.append(f"config:    {self.config_path}")
        for var, what in (("LIGHTHOUSE_LLM_MODEL", "model"), ("LIGHTHOUSE_LLM_URL", "api_base"), ("LIGHTHOUSE_LLM_KEY", "key")):
            if os.environ.get(var):
                out.append(f"note:      {var} is set and overrides the {what} here")
        model = cfg.get("model") or ""
        if model and "/" not in model and not base:
            out.append(f"note:      {model!r} names no provider; expected provider/model, e.g. gemini/{model} "
                       f"(LiteLLM), or claude-code/{model} or codex/{model} (a CLI, on its login)")
        return out

    def complete(self, prompt: str, system: str = "", purpose: str = "ask", effort: str = "",
                 timeout: float = 900) -> Dict[str, str]:
        """The context model, [context.model]'s, asked once with `prompt`, as a policy asks it (the context service's
        `complete` job's), the call logged with the policies' own (and put to the job LIGHTHOUSE_JOB names): {"text",
        "model", "error"} -- "" for none. A client never
        raises: a failed call answers "", and its error is read back from the call's own record in the log."""
        model, error, text = self.model(), "", ""
        if not prompt.strip():
            error = "no prompt"
        else:
            error = self.llm_problem()
        if not error:
            text = self.llm().complete(prompt, system=system or None, model=model, effort=effort, timeout=timeout,
                                       purpose=purpose)
            if not text.strip():
                error = logged_error(self.root, purpose) or "the model answered nothing"
        return {"text": text, "model": model, "error": error}

    @staticmethod
    def api_base_of(url) -> Optional[str]:
        """A base URL as LiteLLM takes it: without a trailing / or /responses."""
        base = str(url or "").rstrip("/")
        return base[:-len("/responses")] if base.endswith("/responses") else (base or None)

    def tokenizer(self):
        from lighthouse.agents.context.models import Tiktoken
        return Tiktoken()

    def build_policy(self, spec: PolicySpec, options: Dict[str, Any]):
        """The policy, given whichever of these its constructor takes: the
        format of the context manager's own messages, the LLM (its default
        model on it), its options (the catalog's, then the group's), the
        tokenizer, and Jobs, to start background work (a worker that gets the
        same policy from this home). It imports nothing of the harness."""
        from lighthouse.agents.context.interface import FORMAT as format
        from lighthouse.agents.context.jobs import PolicyJobs
        options = {**spec.options, **options}
        cls = self.policy_class(spec)
        offered = {"format": format, "llm": self.llm(), "options": options, "tokenizer": self.tokenizer(),
                   "jobs": PolicyJobs(FACTORY, [self.plugins])}
        try:
            params = inspect.signature(cls).parameters
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"policy {spec.name}: {spec.origin} is not a class that can be built: {exc}") from exc
        takes_all = any(p.kind is p.VAR_KEYWORD for p in params.values())
        try:
            return cls(**{k: v for k, v in offered.items() if takes_all or k in params})
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"policy {spec.name}: bad options {sorted(options)}: {exc}") from exc
        except Exception as exc:  # noqa: BLE001
            raise ConfigError(f"policy {spec.name}: could not be built: {exc!r}") from exc

    # ---- groups

    def group_path(self, group: str) -> str:
        return settings.group_file(paths.group_dir(group))

    def group(self, group: str, create: bool = True) -> GroupConfig:
        """The group's settings: groups/<group>.toml, made from the defaults the first time."""
        path = self.group_path(group)
        if not settings_files.exists(path):
            if not create:
                raise ConfigError(f"group {group}: no {path}")
            policy = self.default_policy()
            spec = self.policies().get(policy)
            if spec is None:
                raise ConfigError(f"[context] policy = {policy!r} is not a known policy")
            self.write_group(GroupConfig(group, policy, [], {}, path, self.default_pollers()))
        return group_settings.group(path, group, self.default_policy)

    def write_group(self, cfg: GroupConfig) -> None:
        group_settings.write_group(cfg)

    def new_group(self, group: str, policy: Optional[str] = None, pollers: Optional[List[str]] = None,
                     force: bool = False, none: bool = False) -> str:
        """A group's settings made ahead of use (`lighthouse config new`): with `policy`, else the default, and `pollers`
        (its context sources), else [groups] context_sources (`none`: none) -> its path. ConfigError: it exists (unless
        `force`), or names a policy the home does not know."""
        path = self.group_path(group)
        if settings_files.exists(path) and not force:
            raise ConfigError(f"{path} exists (--force to replace it)")
        policy = policy or self.default_policy()
        if self.policies().get(policy) is None:
            raise ConfigError(f"no policy {policy!r}; `list` shows them")
        chosen = [] if none else (list(pollers) if pollers else self.default_pollers())   # its context sources
        self.write_group(GroupConfig(group, policy, [], {}, path, chosen))
        return path

    def locked_policy(self, group: str) -> Optional[str]:
        """The policy the group's reads were made by, if any: the group's own, whatever another group's are -- a home's
        groups share one database -- kept as its first read was logged (the store's `group_policy`; a file from before
        that, its own latest read then: the store's `create` fills it, once). A group is the one its requests name,
        whose settings make its manager: an actor on its own, or one moved whose process has not started again, still
        reads under the group it ran in. A gap in the read log (store's `record_gap`: a call whose read was cut off) was
        made by no policy, so it is passed over: else one gap would refuse every later request."""
        import sqlite3
        from lighthouse.core.db import client as db_client
        from .store import connection, reads
        from lighthouse.core import home as homes
        from .store import owner
        from contextlib import closing
        if homes.copied(paths.home()):
            with closing(owner.readonly(owner.seed(paths.home()) / "context.db")) as local:
                try:
                    return reads.group_policy(local, group)
                except sqlite3.OperationalError as exc:
                    if "no such table" not in str(exc):
                        raise
                    return None
        db = paths.db_path(group)
        if not os.path.exists(db):
            return None
        try:                                            # (a session of the database service: step 38.4 --
            conn = cast(sqlite3.Connection, db_client.connect(db, read_only=True, name="context.db policy",
                                                              down_wait=connection.DOWN_WAIT))
        except db_client.DbDown:                           # the service down said as it is, not taken for no policy)
            raise
        except sqlite3.Error:
            return None
        try:
            try:
                return reads.group_policy(conn, group)
            except sqlite3.OperationalError as exc:
                if "no such table" not in str(exc):
                    raise
            made = connection.connect(group)            # a file from before groups kept their policies: made now
            try:
                return reads.group_policy(made, group)
            finally:
                made.close()
        except db_client.DbDown:
            raise
        except sqlite3.Error:
            return None
        finally:
            conn.close()

    def manager(self, group: str):
        """A new manager for the group: its policy, with its options.
        Refused if the group was read with another policy."""
        from .manager import Manager
        cfg = self.group(group)
        spec = self.policies().get(cfg.policy)
        if spec is None:
            raise ConfigError(f"group {group}: policy {cfg.policy!r} is not known ({cfg.path})")
        policy = self.build_policy(spec, cfg.options)
        locked = self.locked_policy(group)
        if locked and locked != policy.name:
            raise ConfigError(f"group {group} was read with policy {locked!r}; {cfg.path} asks for "
                              f"{cfg.policy!r} ({policy.name}). A group keeps its policy: start a new one.")
        return Manager(policy)

    def problems(self) -> List[str]:
        """What in the home's settings cannot be resolved, or does not fit."""
        out = []
        try:
            policies = self.policies()
        except ConfigError as exc:
            return [str(exc)]
        for spec in policies.values():
            try:
                self.policy_class(spec)
            except ConfigError as exc:
                out.append(str(exc))
        try:
            self.default_pollers()
        except ConfigError as exc:
            out.append(str(exc))
        if self.default_policy() not in policies:
            out.append(f"[context] policy = {self.default_policy()!r} is not a known policy")
        return out


# ---------------------------------------------------------------- what the context service and its jobs call

_HOMES: Dict[str, Home] = {}
_HOMES_LOCK = threading.Lock()


def home(root: Optional[str] = None) -> Home:
    """The Home at `root` (default: the home's, paths.HOME), one per process."""
    root = os.path.abspath(os.path.expanduser(root or paths.HOME))
    with _HOMES_LOCK:
        if root not in _HOMES:
            _HOMES[root] = Home(root)
        return _HOMES[root]


def manager(group: str):
    """A new manager for `group`, as its settings say: the context service's factory, and its jobs' (FACTORY)."""
    return home().manager(group)


@contextlib.contextmanager
def at(root: str) -> Iterator[Home]:
    """The Home at `root`, and the context side's paths at it while the block runs (store/paths.py's `at`): what a
    command run in a process of another home's -- `lighthouse config`, a test's -- works on."""
    with paths.at(root):
        yield home(root)


#: How a policy's job gets the same policy the context service runs (jobs.py's PolicyJobs: "module:attr").
FACTORY = "lighthouse.agents.context.building:manager"


def logged_error(root: str, purpose: str) -> str:
    """The error this process's last call for `purpose` logged (CallLog names each record after the process and the
    purpose, in the home's agents/logs/llm/), or "" when it logged none."""
    folder = os.path.join(root, "agents", "logs", "llm")
    mine = sorted(n for n in os.listdir(folder) if f"-{os.getpid()}-" in n and n.endswith(f"-{purpose}.json")) \
        if os.path.isdir(folder) else []
    if not mine:
        return ""
    try:
        with open(os.path.join(folder, mine[-1]), encoding="utf-8") as fh:
            return str(json.load(fh).get("error") or "")
    except (OSError, ValueError):
        return ""


def contract(h: Home, group: Optional[str], policy: Optional[str], pollers: List[str], none: bool = False) -> dict:
    """What a run takes (a harness's launch checks it: lighthouse/agents/execution/harnesses/launching.py): the policy -- the group's,
    if it exists, else `policy` or the default -- its event types (with their properties), and the model; its pollers'
    fields, none since step 21 (a context source's events are checked against its own manifest), said empty as before.
    ConfigError: the policy is not one the home knows."""
    cfg = h.group(group, create=False) if group and os.path.exists(h.group_path(group)) else None
    policy = policy or (cfg.policy if cfg else h.default_policy())
    spec = h.policies().get(policy)
    if spec is None:
        raise ConfigError(f"no policy {policy!r}; `list` shows them")
    names: List[str] = []
    source = "given" if (none or pollers) else ("gatherer" if cfg else "default")
    return {"policy": policy,
            "event_types": [{"name": t.name, "properties": [{"name": p.name, "required": p.required,
                                                             "identifies": p.identifies}
                                                            for p in t.properties]}
                            for t in h.policy_class(spec).event_types],
            "pollers": {name: [] for name in names},
            "poller_properties": {name: [] for name in names},
            "pollers_from": source,                                   # given, the group's, or [groups] context_sources
            "model": h.model(),                                       # the LLM's; "": none set
            "llm_problem": h.llm_problem()}                           # why it cannot run here; "": none

