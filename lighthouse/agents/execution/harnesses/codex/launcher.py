"""Codex's launcher (DESIGN.md, "Step 20c": its plugin's `launcher` part): how it is started: its arguments, its
environment, its models, its settings. Moved at step 20c from its facts and launch modules and its class's settings.

How codex is started (its class's `launch`, for the runtime's agents and `ag codex ...` alike): codex, its model
provider pointed at a hook server that runs its hook (hook.py), for this run only. ag finds the provider codex would use
and where it points, and overrides the one setting codex takes that provider's base_url from:

    "http://127.0.0.1:<port>[/h/<gatherer>][/r/<run>][/a/<channel>][/l/<limit>]<path>"

<run> is the run's process id: ag runs codex in its own process (exec), so every call this codex
makes -- its thread's turns and its own side calls, a title for the thread or a recap, each in a
thread of its own that names no other -- says which run it came from (the hook's `request.run`). Not in
a dry run, whose process codex is not.

The hook server relays to the provider's own origin, so <path> -- and everything else about the
provider (its key, headers, wire API), the model, the codex home, its hooks and auth -- stays as it
was. Nothing else is written to the codex home than its MCP servers' file, below.

Its MCP servers (the platform's tool servers, `mcp_args`; any `-c mcp_servers.<...>` of its arguments) are given in a
file, not as `-c` overrides, where codex takes one (`servers_file`): `lighthouse-<pid>.config.toml` in the run's codex home,
selected with `-p lighthouse-<pid>` -- a layer of its config under the `-c` overrides. Its title and /recap threads turn
every MCP server off by sending thread/start a whole `mcp_servers` table of `{enabled = false}`, which replaces the one
the `-c` overrides built (codex 0.169.1 and 0.174.0: app-server's config_manager.rs folds a request's overrides in after
the command line's, and a one-part path is inserted whole): a server given by `-c` alone is then left with no url,
"invalid transport", and the thread is never started -- no title, no recap reaches the hook. One in a file keeps its
url, merged under the `{enabled = false}`. Kept as `-c`: in a dry run, for `app-server` (which takes no `-p`, and has no
such threads), where the arguments name a profile of their own (codex takes one), a value carrying a run's token, or
one TOML cannot say back as it was. The file holds no secret: codex reads the MCP servers' token from its environment
(`bearer_token_env_var`). Its pid is the process codex runs as -- drivers/later.py execs the launch, so codex's own,
or its npm launcher's (node), which lives until codex ends -- on the machine it runs on (launch_there.py makes a
client's run's launch there). A `lighthouse-<pid>.config.toml` whose process has ended is removed at the next launch of
codex and as the agent service starts (`prune`, `sweep`), if it still holds what was written (`HASH_MARK`'s line: the
hash of its content as parsed), codex's own counters aside (BOOKKEEPING: 0.174.0 counts its new-model notice in it on
every run, which kept every file). With `-p`, codex saves what its reader changes in its terminal (/model's default, its
theme, a folder's trust, ...) to that file, not config.toml: one codex saved to is kept, and each launch's notes say
where those settings are.

The provider, as codex resolves it: with `--oss`, `--local-provider`, then `oss_provider` (`-c`, the
profile's, codex's config.toml's); otherwise `-c model_provider=...` in the arguments, then ag's
[harnesses.codex] provider, then the profile's, then codex's `model_provider`, else "openai". Codex's
config.toml is $CODEX_HOME/config.toml (CODEX_HOME from the harness's `env`, the environment, or
~/.codex); a project's .codex/config.toml is not read. Its profile (`-p`/`--profile <name>`, codex
0.169.1 and 0.174.0) is a file, $CODEX_HOME/<name>.config.toml, laid over config.toml as codex lays it
(`profile_layer`, `_merged`); the profile's settings below are that file's. A legacy profile -- `profile
= "<name>"` in config.toml or a `-c`, which codex refuses to start with, or a `[profiles.<name>]` table
of the name `-p` gives -- is refused in codex's own words.

Where it points, and the setting overridden, depends on the provider:

    a provider of your own   -c model_providers.<p>.base_url   the arguments' (taken out of them), else
                                                               [model_providers.<p>] base_url in config.toml
    openai (built in)        -c openai_base_url                 the arguments' (taken out), else config.toml's,
                                                               else codex's default for the login in auth.json:
                                                               ChatGPT's for a ChatGPT login, else the API's
    ollama, lmstudio         $CODEX_OSS_BASE_URL                the environment's, else localhost on
             (built in)                                        $CODEX_OSS_PORT or the provider's own port

ag refuses a provider it cannot relay at all -- amazon-bedrock, whose requests are signed over their
host and body -- or one with no base_url.

Codex's own automatic compaction is switched off for the run (`-c model_auto_compact_token_limit=<NO_COMPACTION>`):
condensing the history is the context manager's job, and each codex compaction re-sends the user
messages it keeps under new ids, which the context manager stores again. A limit set in the
arguments, the profile or config.toml stays, with a note. A manual /compact still works.

Codex compacts anyway once a context passes 90% of its model's window, whatever the limit
says (codex caps the limit there), so the run states that as its own limit (`/l/<limit>`),
for the context manager to keep under: 90% of the window `model_context_window` sets (`-c`,
the profile's, config.toml's), else of the model's in codex's catalog (`codex debug
models`), else of the window codex gives a model it does not know (FALLBACK_WINDOW); a
limit set in the arguments, the profile or config.toml, when lower. A window that is set is
capped as codex caps it: at the catalog's max_context_window for the model -- at FALLBACK_WINDOW
for a model the catalog does not have, whatever the setting says, until a `model_catalog_json`
file gives codex an entry for it (that file is the catalog `codex debug models` then lists). The
model is `-m`/`--model`, else `-c model=`, the profile's, config.toml's.

Codex is run without its shared background server (`--no-daemon`, where its version has it): ag's
`-c` overrides need it to run embedded anyway, and with the server running, codex otherwise starts
every session with a warning that it does not use it. Not added when the arguments have it.

A run whose machine side goes to an executor (`run.machine`) has CODEX_EXEC_SERVER_URL at the relay's exec-server for
its agent (machine.py).

A run that resumes a thread by its id -- `resume <id>`, interactive or `exec ... resume <id>` -- has it
known to ag (`Launch.session`), which claims it, so no other process -- a terminal, the platform's
chat -- runs it at once. A new thread's id is codex's to choose, and is not known until its first call:
a run given a channel for it (`ag --channel <id>`, as the platform starts its actors) has that channel
claimed, the thread kept there; any other new thread is not claimed. `resume --last` and the picker do
not say which thread they open: neither is claimed.
"""

import json
import os
import re
import subprocess
from typing import Dict, List, Optional, Tuple
from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   Shape, ToolCall, ToolResult, ask_arg, menu_of, one_line, other_view, output_of, picked, seconds,
                   typed_in)
from ..base import AppSkillLayout, LauncherBase, MCP_TOOL_SECONDS
from .record import codex_home  # noqa: F401
import json
import os
import re
import subprocess
import tempfile
import tomllib
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit
from lighthouse.agents.execution.model_calls.relays import HookServers, config_part
from ..launching import Launch, LaunchError, Run


#: What it may do unasked, by Claude Code's names for it: auto is --approve-for-me (its reviewer approves), bypass
#: its bypass; any other, nothing (it asks).
PERMISSIONS = {"auto": ["--approve-for-me"], "bypassPermissions": ["--dangerously-bypass-approvals-and-sandbox"]}


OSS_URL = "CODEX_OSS_BASE_URL"
COMPACT_LIMIT = "model_auto_compact_token_limit"        # the context size at which codex compacts by itself
NO_COMPACTION = 10 ** 15                                # a limit no context reaches: codex never compacts by itself
FALLBACK_WINDOW = 272_000                               # the window codex gives a model it does not know
NO_DAEMON = "--no-daemon"                               # codex without its shared background server
#: Its features run headless, on where it runs off: its question tool (request_user_input) outside Plan mode, which a
#: client cannot switch a thread to -- under development in 0.169 and 0.174.0 (its warning each run, a `warning`
#: notification the driver passes over); without it a headless codex asks no clarifying question. Its terminal is left
#: as it is.
HEADLESS_FEATURES = ("--enable", "default_mode_request_user_input")
WINDOW_SHARE = 0.9                                      # codex compacts past this share of the window, whatever the limit
#: Its spawn_agent family off (`own_subagents_off`, DESIGN.md "Step 26", 4), as 0.169 has two: the feature `multi_agent`
#: (deprecated, on by default: the deferred namespace multi_agent_v1, found through tool_search), and a model whose
#: catalog entry says `multi_agent_version = "v2"` (gpt-6-luna) gets the namespace `collaboration` -- spawn_agent,
#: followup_task, send_message, wait_agent, ... -- whatever the features say, unless its native tools are off.
SUBAGENTS_OFF = ("features.multi_agent=false", "features.multi_agent_v2.disable_native_tools=true")
#: Its own update check off for the run (its config's `check_for_update_on_startup`, in 0.169.1's and 0.174.0's
#: binaries): no "Update available" menu as it starts -- which held its first message, and every message after it, until
#: someone picked Skip in its terminal or Chat, and whose "Update now" updates the machine's Codex -- and no look for a
#: newer version written to its home's version.json. The user's config.toml is left as it is: updating Codex stays the
#: user's. (terminal.py still reads the menu, should one show.)
NO_UPDATE_CHECK = ("-c", "check_for_update_on_startup=false")


def _chatgpt_login(codex_home: str) -> bool:
    """Whether codex is logged in with ChatGPT (not an API key), as its auth.json says."""
    try:
        with open(os.path.join(codex_home, "auth.json"), encoding="utf-8") as fh:
            auth = json.load(fh)
    except (OSError, ValueError):
        return False
    mode = str(auth.get("auth_mode") or "").lower()
    if mode:
        return mode.startswith("chatgpt")
    return bool(auth.get("tokens")) and not auth.get("OPENAI_API_KEY")


def _oss_default(port: int) -> Callable[[str, Dict[str, str]], str]:
    def default(codex_home: str, env: Dict[str, str]) -> str:
        return f"http://localhost:{(env.get('CODEX_OSS_PORT') or '').strip() or port}/v1"
    return default


@dataclass(frozen=True)
class Builtin:
    """One of codex's built-in providers: the setting its base_url comes
    from -- a config key, or `$VAR` for an environment variable -- and its
    base_url when that is unset (given the codex home and the environment)."""
    setting: str
    default: Callable[[str, Dict[str, str]], str]


BUILTINS = {
    "openai": Builtin("openai_base_url", lambda home, env: "https://chatgpt.com/backend-api/codex"
                      if _chatgpt_login(home) else "https://api.openai.com/v1"),
    "ollama": Builtin("$" + OSS_URL, _oss_default(11434)),
    "lmstudio": Builtin("$" + OSS_URL, _oss_default(1234)),
}
UNRELAYABLE = {
    "amazon-bedrock": "signs each request (AWS SigV4) over its host and body, which a relay and a rewritten "
                      "context both break",
}


@dataclass
class Plan:
    provider: str
    upstream: str                   # the provider's origin: where the hook server relays
    path: str                       # the provider's base_url path, e.g. /v1
    args: List[str]                 # codex's arguments, the provider's base_url override taken out
    codex_home: str
    notes: List[str] = field(default_factory=list)
    compaction_off: bool = True     # add the limit that switches codex's own automatic compaction off
    model: Optional[str] = None     # the model, as the arguments or the config name it (None: codex's default)
    window: Optional[int] = None    # model_context_window, when set
    own_limit: Optional[int] = None  # model_auto_compact_token_limit, when set
    limit: Optional[int] = None     # where codex compacts by itself (`harness_limit`), stated in the base URL
    session: Optional[str] = None   # the thread the run resumes (`resume <id>`), claimed by ag; None: a new one
    run: Optional[str] = None       # the run's id (its process's), stated in the base URL; None: not stated
    actor: Optional[str] = None     # the channel its own thread is kept in (`ag --channel`), stated in the base URL
    daemonless: bool = False        # run without codex's shared background server (`--no-daemon`)
    home_set: bool = False          # CODEX_HOME set for the run: stated in the base URL, where the hook finds rollouts
    profile: Optional[str] = None   # its MCP servers' file's profile (`-p`, servers_file); None: as `-c`, in its args

    @property
    def setting(self) -> str:
        """The setting codex takes the provider's base_url from: a config key, or `$VAR`."""
        builtin = BUILTINS.get(self.provider)
        return builtin.setting if builtin else f"model_providers.{self.provider}.base_url"

    def base_url(self, server_url: str, group: Optional[str]) -> str:
        return (server_url + (f"/h/{group}" if group else "") + (f"/r/{self.run}" if self.run else "")
                + (f"/a/{self.actor}" if self.actor else "")
                + (config_part(self.codex_home) if self.home_set else "") + (f"/l/{self.limit}" if self.limit else "")
                + self.path)

    def argv(self, command: List[str], server_url: str, group: Optional[str]) -> List[str]:
        added = [NO_DAEMON] if self.daemonless and NO_DAEMON not in self.args else []   # before any subcommand
        added += ["-p", self.profile] if self.profile else []
        added += ["-c", f"{COMPACT_LIMIT}={NO_COMPACTION}"] if self.compaction_off else []
        if not self.setting.startswith("$"):
            added += ["-c", f'{self.setting}="{self.base_url(server_url, group)}"']
        return [*command, *added, *self.args]

    def env(self, env: Dict[str, str], server_url: str, group: Optional[str]) -> Dict[str, str]:
        if not self.setting.startswith("$"):
            return env
        return {**env, self.setting[1:]: self.base_url(server_url, group)}


def _value(raw: str) -> Any:
    """A `-c key=value` value as codex reads it: TOML, else the string itself."""
    try:
        return tomllib.loads(f"v = {raw}")["v"]
    except tomllib.TOMLDecodeError:
        return raw


THREAD_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


@dataclass
class Scan:
    overrides: Dict[str, Tuple[int, Any]]   # each `-c` key -> (index of its value, value)
    profile: Optional[str] = None
    oss: bool = False
    local_provider: Optional[str] = None
    model: Optional[str] = None
    session: Optional[str] = None           # the thread `resume <id>` opens (interactive or exec's)


def scan(args: List[str]) -> Scan:
    """The `-c` overrides in codex's arguments, the profile, whether --oss is
    given, the --local-provider and the thread a `resume <id>` opens."""
    found = Scan({})
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            break
        raw, at = None, None
        if a in ("-c", "--config") and i + 1 < len(args):
            raw, at = args[i + 1], i + 1
            i += 1
        elif a.startswith("--config="):
            raw, at = a[len("--config="):], i
        elif a in ("-p", "--profile") and i + 1 < len(args):
            found.profile = args[i + 1]
            i += 1
        elif a.startswith("--profile="):
            found.profile = a[len("--profile="):]
        elif a == "--local-provider" and i + 1 < len(args):
            found.local_provider = args[i + 1]
            i += 1
        elif a.startswith("--local-provider="):
            found.local_provider = a[len("--local-provider="):]
        elif a in ("-m", "--model") and i + 1 < len(args):
            found.model = args[i + 1]
            i += 1
        elif a.startswith("--model="):
            found.model = a[len("--model="):]
        elif a == "--oss":
            found.oss = True
        elif a == "resume" and i + 1 < len(args) and THREAD_ID.fullmatch(args[i + 1]):
            found.session = args[i + 1]
            i += 1
        if raw is not None and "=" in raw:
            key, _, value = raw.partition("=")
            found.overrides[key.strip()] = (at, _value(value.strip()))
        i += 1
    return found


def _drop(args: List[str], at: int) -> List[str]:
    """The arguments without the override whose value is at `at`."""
    if args[at].startswith("--config="):
        return args[:at] + args[at + 1:]
    return args[:at - 1] + args[at + 1:]


def _merged(base: Dict[str, Any], over: Dict[str, Any]) -> Dict[str, Any]:
    """`over` laid over `base` as codex lays one config layer over another: a table into a table, key by key; anything
    else in its place."""
    out = dict(base)
    for key, value in over.items():
        out[key] = _merged(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


def profile_layer(codex_home: str, name: str, cfg: Dict[str, Any], cfg_path: str) -> Dict[str, Any]:
    """The profile `-p <name>` selects (codex 0.169.1, 0.174.0: "Layer $CODEX_HOME/<name>.config.toml on top of the
    base user config"): that file's settings, {} where there is none. LaunchError, in codex's own words, where codex
    refuses it: a name not plain, or config.toml selecting or defining a legacy profile of that name."""
    if not name or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise LaunchError(f"codex: invalid --profile value `{name}`; pass a plain name such as `work`")
    path = os.path.join(codex_home, f"{name}.config.toml")
    if cfg.get("profile") == name or name in (cfg.get("profiles") or {}):
        raise LaunchError(f"codex: --profile `{name}` cannot be used while {cfg_path} contains legacy `profile = "
                          f"\"{name}\"` or `[profiles.{name}]` config; move those settings into {path} and remove "
                          f"the legacy profile selector/table")
    if not os.path.exists(path):
        return {}
    with open(path, "rb") as fh:
        try:
            return tomllib.load(fh)
        except tomllib.TOMLDecodeError as exc:
            raise LaunchError(f"{path}: {exc}") from exc


def plan(args: List[str], settings: Dict[str, Any], env: Dict[str, str], command: Sequence[str] = ()) -> Plan:
    """Where codex's provider points, and codex's arguments for ag. `command`: the options of the command that runs it
    ([harnesses.codex] command's, after codex itself), where a profile of the user's own may be given too."""
    codex_home = os.path.abspath(os.path.expanduser(env.get("CODEX_HOME") or "~/.codex"))
    cfg: Dict[str, Any] = {}
    cfg_path = os.path.join(codex_home, "config.toml")
    if os.path.exists(cfg_path):
        with open(cfg_path, "rb") as fh:
            try:
                cfg = tomllib.load(fh)
            except tomllib.TOMLDecodeError as exc:
                raise LaunchError(f"{cfg_path}: {exc}") from exc
    found = scan(args)
    overrides = found.overrides

    def given(key: str) -> Any:
        return (overrides.get(key) or (None, None))[1]

    legacy = given("profile") or cfg.get("profile")
    if legacy:                                             # (codex's own words: it refuses to start)
        raise LaunchError(f"codex: legacy `profile = \"{legacy}\"` config is no longer supported; use "
                          f"`--profile {legacy}` with `{legacy}.config.toml` instead")
    profile = found.profile or scan(list(command)).profile
    if profile:                                            # its profile: a file over config.toml, as codex layers it
        cfg = _merged(cfg, profile_layer(codex_home, profile, cfg, cfg_path))   # (no [profiles.<name>] read)

    if found.oss:
        provider = found.local_provider or given("oss_provider") or cfg.get("oss_provider")
        if not provider:
            raise LaunchError("--oss names no provider: pass --local-provider=ollama (or lmstudio), "
                              f"or set oss_provider in {cfg_path}")
    else:
        provider = given("model_provider") or settings.get("provider") or cfg.get("model_provider") or "openai"
    provider = str(provider)
    if provider in UNRELAYABLE:
        raise LaunchError(f"codex's provider {provider!r} {UNRELAYABLE[provider]}: ag cannot put the context "
                          f"manager in its way")

    builtin = BUILTINS.get(provider)
    table: Dict[str, Any] = {}
    if builtin and builtin.setting.startswith("$"):
        base_url = env.get(builtin.setting[1:], "").strip()
        at = None
    elif builtin:
        base_url, at = cfg.get(builtin.setting), overrides.get(builtin.setting)
    else:
        table = dict((cfg.get("model_providers") or {}).get(provider) or {})
        whole = overrides.get(f"model_providers.{provider}")
        if whole and isinstance(whole[1], dict):
            table.update(whole[1])
        base_url, at = table.get("base_url"), overrides.get(f"model_providers.{provider}.base_url")
    if at:
        base_url = at[1]
        args = _drop(args, at[0])
    if builtin and not base_url:
        base_url = builtin.default(codex_home, env)

    if not base_url:
        if not table:
            raise LaunchError(f"codex's provider {provider!r} is not defined in {cfg_path} "
                             f"(or in the arguments); set [harnesses.codex] provider in config.toml if codex is started "
                             f"by a wrapper that names it")
        raise LaunchError(f"codex's provider {provider!r} has no base_url in {cfg_path}")

    parts = urlsplit(str(base_url))
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise LaunchError(f"codex's provider {provider!r} has a base_url ag cannot relay to: {base_url}")
    notes = []
    if table.get("wire_api", "responses") != "responses":
        notes.append(f"provider {provider!r} speaks wire_api={table['wire_api']!r}; only Responses API calls "
                     f"(/responses) get the context manager, the rest pass through unchanged")
    if parts.query:
        notes.append(f"the query string of {base_url} is dropped")
    limit = given(COMPACT_LIMIT) or cfg.get(COMPACT_LIMIT)
    if limit:
        notes.append(f"codex's own compaction stays on ({COMPACT_LIMIT}={limit} is set): it works against "
                     f"the context manager's")
    model = found.model or given("model") or cfg.get("model")
    window = given("model_context_window") or cfg.get("model_context_window")
    return Plan(provider, f"{parts.scheme}://{parts.netloc}", parts.path.rstrip("/"), args, codex_home, notes,
                compaction_off=not limit, model=str(model) if model else None,
                window=window if isinstance(window, int) and window > 0 else None,
                own_limit=limit if isinstance(limit, int) and limit > 0 else None, session=found.session)


#: Its MCP servers' file (module doc): `lighthouse-<pid>.config.toml` in the run's codex home, and the line in it that says
#: what was written -- the hash of its content as parsed (`_hash_of`), so the prune knows one codex has saved to.
SERVERS_FILE = re.compile(r"^lighthouse-(\d+)\.config\.toml$")
HASH_MARK = "# lighthouse: "
#: What codex writes in a run's profile of its own accord, no setting of its reader's (0.174.0: how often it has shown
#: its new-model notice, `[tui] model_availability_nux`): left out of what `_as_written` compares.
BOOKKEEPING = (("tui", "model_availability_nux"),)
SERVERS = "mcp_servers"
RUN_TOKEN_QUERY = "run_token="                          # (run_token.py's QUERY: a token in a url keeps it a `-c`)


def _hash_of(table: Dict[str, Any]) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(table, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _toml_value(value: Any) -> Optional[str]:
    """`value` as a TOML value, or None where TOML cannot say it back as it was (a datetime, a non-finite number)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value) if value == value and value not in (float("inf"), float("-inf")) else None
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)        # (a JSON string's escapes are a TOML basic string's)
    if isinstance(value, list):
        items = [_toml_value(v) for v in value]
        return None if any(i is None for i in items) else "[" + ", ".join(items) + "]"   # type: ignore[arg-type]
    if isinstance(value, dict):
        items = [(json.dumps(str(k)), _toml_value(v)) for k, v in value.items()]
        return None if any(v is None for _, v in items) else "{" + ", ".join(f"{k} = {v}" for k, v in items) + "}"
    return None


def _toml_of(table: Dict[str, Any]) -> Optional[str]:
    """`table` as TOML, one quoted dotted key a value, read back to check it (None where it does not read the same)."""
    rows: List[str] = []

    def walk(at: List[str], node: Any) -> bool:
        if isinstance(node, dict) and node:
            return all(walk([*at, str(k)], v) for k, v in node.items())
        said = _toml_value(node)
        if said is None:
            return False
        rows.append(".".join(json.dumps(k, ensure_ascii=False) for k in at) + " = " + said)
        return True
    if not walk([], table):
        return None
    text = "".join(row + "\n" for row in rows)
    try:
        return text if tomllib.loads(text) == table else None
    except tomllib.TOMLDecodeError:
        return None


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:                                        # (another user's: alive)
        return True
    return True


def _as_written(path: str) -> bool:
    """Whether the servers' file `path` still holds exactly what was written: its content, as parsed, hashed as its
    HASH_MARK line says. False where it has none (codex wrote it again) or cannot be read."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        table = tomllib.loads(text)
    except (OSError, ValueError):
        return False
    for table_name, key in BOOKKEEPING:                    # (codex's own counters: none of its reader's settings)
        sub = table.get(table_name)
        if isinstance(sub, dict):
            sub.pop(key, None)
            if not sub:
                del table[table_name]
    marks = [line[len(HASH_MARK):].strip() for line in text.splitlines() if line.startswith(HASH_MARK)]
    return len(marks) == 1 and marks[0] == _hash_of(table)


def prune(codex_home: str, keep: Optional[int] = None) -> List[str]:
    """The servers' files of `codex_home` whose process has ended removed -- each still as written (`_as_written`); one
    codex has saved settings to kept, and said -> what to note of those kept. `keep`: a pid whose file is left alone
    (the one being launched)."""
    said: List[str] = []
    try:
        names = os.listdir(codex_home)
    except OSError:
        return said
    for name in sorted(names):
        m = SERVERS_FILE.match(name)
        if m is None or int(m.group(1)) == keep or _alive(int(m.group(1))):
            continue
        path = os.path.join(codex_home, name)
        if _as_written(path):
            try:
                os.remove(path)
            except OSError:
                pass
        else:
            said.append(f"codex saved settings to {path} in an earlier run (its process {m.group(1)} has ended): "
                        f"they are in that file, not in {os.path.join(codex_home, 'config.toml')} -- move any you "
                        f"want there, then delete the file")
    return said


def sweep(env: Optional[Dict[str, str]] = None) -> Tuple[int, List[str]]:
    """(the agent service's start) `prune` of the codex home its launches use (CODEX_HOME, else ~/.codex) -> how many
    files were removed, and what to note of those kept (codex saved settings to them). A run still going keeps its
    file; nothing else of the codex home is touched."""
    env = os.environ if env is None else env
    codex_home = os.path.abspath(os.path.expanduser(env.get("CODEX_HOME") or "~/.codex"))
    try:
        before = {n for n in os.listdir(codex_home) if SERVERS_FILE.match(n)}
    except OSError:
        return 0, []
    said = prune(codex_home)
    try:
        after = {n for n in os.listdir(codex_home) if SERVERS_FILE.match(n)}
    except OSError:
        after = before
    return len(before - after), said


def servers_given(args: List[str]) -> List[Tuple[int, int, str]]:
    """Each `-c mcp_servers.<...>=<value>` (or `--config`, `--config=`) of codex's arguments, in order, up to a `--`:
    (where it starts, how many arguments it is, its `key=value`)."""
    found: List[Tuple[int, int, str]] = []
    i = 0
    while i < len(args) and args[i] != "--":
        a = args[i]
        if a in ("-c", "--config") and i + 1 < len(args):
            raw, width = args[i + 1], 2
        elif a.startswith("--config="):
            raw, width = a[len("--config="):], 1
        else:
            i += 1
            continue
        key = raw.partition("=")[0].strip()
        if "=" in raw and (key == SERVERS or key.startswith(SERVERS + ".")):
            found.append((i, width, raw))
        i += width
    return found


def servers_file(args: List[str], codex_home: str, pid: Optional[int], dry_run: bool = False,
                 command: Sequence[str] = ()) -> Tuple[List[str], Optional[str], List[str]]:
    """Its MCP servers (`servers_given`, in order, a later one winning as with `-c`) moved to `lighthouse-<pid>.config.toml`
    in `codex_home`, written whole (0600, replaced at once), and given as a profile (module doc) -> (its arguments
    without them, the profile's name, notes); `args` as they were and no profile where they stay `-c`. First, the files
    of runs that have ended pruned (`prune`). `command`: its command's own options, a profile there one of its own."""
    notes: List[str] = [] if dry_run else prune(codex_home, keep=pid)
    given = servers_given(args)
    own_profile = scan(args).profile or scan(list(command)).profile    # (codex takes one -p: a second refuses it)
    if not given or dry_run or not pid or own_profile or "app-server" in args or not os.path.isdir(codex_home):
        return args, None, notes
    if any(RUN_TOKEN_QUERY in raw for _, _, raw in given):
        return args, None, [*notes, "its MCP servers given as -c: one carries a run's token in its url"]
    table: Dict[str, Any] = {}
    for _, _, raw in given:                                # each set as codex sets a `-c`: a part not a table made one
        key, _, value = raw.partition("=")
        node = table
        parts = key.strip().split(".")
        for part in parts[:-1]:
            if not isinstance(node.get(part), dict):
                node[part] = {}
            node = node[part]
        node[parts[-1]] = _value(value.strip())
    text = _toml_of(table)
    if text is None:
        return args, None, [*notes, "its MCP servers given as -c: TOML cannot say one of them back as it was"]
    name = f"lighthouse-{pid}"
    path = os.path.join(codex_home, name + ".config.toml")
    if os.path.exists(path) and not _as_written(path):    # (its pid an earlier run's, codex's saves in it: kept)
        return args, None, [*notes, f"its MCP servers given as -c: {path} holds settings codex saved, kept"]
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(f"{HASH_MARK}{_hash_of(table)}\n"
                     f"# Lighthouse's: this run's MCP servers (codex's -p {name}); removed once the run has ended, at "
                     f"codex's next launch\n{text}")
        os.replace(tmp, path)
    except OSError as exc:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return args, None, [*notes, f"its MCP servers given as -c: {path} could not be written ({exc})"]
    drop = {i + k for i, width, _ in given for k in range(width)}
    servers = sorted((table.get(SERVERS) or {}).keys())
    return ([a for i, a in enumerate(args) if i not in drop], name,
            [*notes, f"its MCP servers ({', '.join(servers)}) in {path}, its config's profile (-p {name}): codex's "
                     f"title and recap threads keep them"])


def takes(command: List[str], env: Dict[str, str], option: str) -> bool:
    """Whether codex has `option` (its `--help` names it): False when it can't be asked. Asked with a codex
    home of its own, thrown away after: codex writes to its home even for `--help`."""
    try:
        with tempfile.TemporaryDirectory() as home:
            done = subprocess.run([*command, "--help"], env={**env, "CODEX_HOME": home}, capture_output=True, text=True,
                                  timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0 and re.search(rf"(?<![\w-]){re.escape(option)}(?![\w-])", done.stdout) is not None


def without_profile(command: List[str]) -> List[str]:
    """`command` without a `-p`/`--profile` of its own: `codex debug models` takes none (with one, codex reads the
    rest as a prompt for its terminal: "stdin is not a terminal")."""
    out: List[str] = []
    skip = False
    for a in command:
        if skip:
            skip = False
        elif a in ("-p", "--profile"):
            skip = True
        elif not a.startswith("--profile="):
            out.append(a)
    return out


def catalog(command: List[str], env: Dict[str, str]) -> Dict[str, dict]:
    """Codex's model catalog by slug (`codex debug models`: its refreshed catalog, else the
    one it ships); {} when codex gives none."""
    for extra in ([], ["--bundled"]):
        try:
            done = subprocess.run([*command, "debug", "models", *extra], env=env, capture_output=True, text=True,
                                  timeout=30, stdin=subprocess.DEVNULL)
            models = json.loads(done.stdout).get("models") if done.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
            models = None
        if isinstance(models, list):
            return {m["slug"]: m for m in models if isinstance(m, dict) and m.get("slug")}
    return {}


def harness_limit(p: Plan, models: Callable[[], Dict[str, dict]]) -> Tuple[int, str]:
    """(where codex compacts by itself in this run, how that was found): WINDOW_SHARE of
    the model's window -- model_context_window, capped at the catalog's max_context_window
    (at FALLBACK_WINDOW for a model the catalog does not have), else the catalog's
    context_window, else FALLBACK_WINDOW -- or the run's own limit when lower. `models` is
    asked only when the run names a model; when it lists nothing (codex could not be asked),
    a window that is set is taken as it is."""
    known = models() if p.model else {}
    entry = known.get(p.model or "", {})
    if p.window:
        top = entry.get("max_context_window") if entry else FALLBACK_WINDOW if known else None
        window = min(p.window, top) if isinstance(top, int) and top > 0 else p.window
        source = "model_context_window"
        if window < p.window:
            source = (f"model_context_window {p.window}, capped at {p.model}'s largest in codex's catalog" if entry else
                      f"model_context_window {p.window}, capped at codex's window for a model it does not know; "
                      f"a model_catalog_json entry for {p.model} gives it its own")
    elif isinstance(entry.get("context_window"), int) and entry["context_window"] > 0:
        window, source = entry["context_window"], f"{p.model}'s window in codex's catalog"
    else:
        window = FALLBACK_WINDOW
        source = f"codex's window for {'a model it does not know' if p.model else 'its default model'}"
    limit = int(window * WINDOW_SHARE)
    if p.own_limit and p.own_limit < limit:
        return p.own_limit, f"{COMPACT_LIMIT}={p.own_limit}"
    return limit, f"{int(WINDOW_SHARE * 100)}% of {window} ({source})"


def launch(h, run: Run, settings: Dict[str, Any], home: str) -> Launch:
    """codex, its provider pointed at the hook server -- started if none with its upstream is running (not in a dry
    run)."""
    p = plan(run.args, settings, run.env, run.command[1:])
    p.limit, how = harness_limit(p, lambda: catalog(without_profile(list(run.command)),
                                                    {**os.environ, **run.env, "CODEX_HOME": p.codex_home}))
    log_dir = os.path.expanduser(str(settings.get("log_dir") or ""))
    port = int(settings["port"])
    options = {"adaptor": run.adaptor} if run.adaptor else {}                  # the hook builds it
    notes = list(p.notes)
    p.run = None if run.dry_run or not run.pid else str(run.pid)               # the process codex runs as
    p.actor = run.channel                                                      # its thread's channel, chosen
    p.daemonless = takes(list(run.command), {**os.environ, **run.env}, NO_DAEMON)
    p.args, p.profile, said = servers_file(p.args, p.codex_home, run.pid, run.dry_run, run.command[1:])
    notes += said
    p.home_set = bool(run.env.get("CODEX_HOME") or os.environ.get("CODEX_HOME"))
    server_url, runs = HookServers(home).serving(
        h.hook, p.upstream, port, run.dry_run, f"codex's provider {p.provider!r} already points at a hook server ag "
        f"started ({p.upstream}); run codex through ag with its own provider", log_dir, options)
    if run.dry_run:
        notes.append(f"hook server: {server_url}{'' if runs else ' (not started: dry run)'} -> {p.upstream}")
    notes.append(f"codex provider {p.provider}: {p.base_url(server_url, run.group)} -> {p.upstream}{p.path}")
    if p.compaction_off:
        notes.append(f"codex's own automatic compaction: off for the run ({COMPACT_LIMIT}={NO_COMPACTION})")
    notes.append(f"codex's own limit: {p.limit} tokens, {how}; the context manager keeps under it")
    env = p.env(run.env, server_url, run.group)
    if run.machine is not None:                         # its machine side an executor's: the relay's exec-server
        given, set_env, said = h.machine_launch(run, server_url)
        p.args = [*given, *p.args]
        env.update(set_env)
        notes += said
    return Launch(p.argv(run.command, server_url, run.group), env, notes, p.session)


def describe(settings: Dict[str, Any], env: Dict[str, str]) -> List[str]:
    try:
        p = plan([], settings, env, [str(c) for c in (settings.get("command") or [])[1:]])
    except LaunchError as exc:
        return [f"provider: {exc}"]
    return [f"provider: {p.provider} ({p.codex_home}) -> {p.upstream}{p.path}"]


class CodexLauncher(LauncherBase):
    """Codex's launcher part (its harness class's members of it)."""

    # What it sets for each command it runs (checked in 0.169.1's and 0.174.0's binaries): its thread and call, and, under its sandbox,
    # the sandbox's kind and that the network is off -- none of it to reach another session, or a shell an app opens
    session_env = ("CODEX_THREAD_ID", "CODEX_TOOL_CALL_ID", "CODEX_SANDBOX", "CODEX_SANDBOX_NETWORK_DISABLED")

    def at_service_start(self) -> List[str]:
        """Its per-run profiles of runs that have ended (`sweep`), removed as the agent service starts."""
        gone, kept = sweep()
        if not gone and not kept:
            return []
        return [f"codex's per-run profiles: {gone} of ended runs removed; {len(kept)} kept, holding settings codex "
                "saved"]

    def app_skill_layout(self, headless: bool) -> Optional[AppSkillLayout]:
        # The app-server driver registers the directory with skills/extraRoots/set.
        return AppSkillLayout("skills", "skills") if headless else None

    def command(self, session: str, resume: bool = False, model: Optional[str] = None,
                permission_mode: Optional[str] = None, fullscreen: bool = True,
                instructions: Optional[str] = None, cwd: Optional[str] = None) -> List[str]:
        """Its update check off (NO_UPDATE_CHECK), its own options (PERMISSIONS), its instructions, its classic inline
        screen where not `fullscreen`, and `resume <thread>`."""
        return [*NO_UPDATE_CHECK, *(["-m", model] if model else []), *PERMISSIONS.get(permission_mode or "", []),
                *(self.instruction_args(instructions) if instructions else []),
                *([] if fullscreen else ["--no-alt-screen"]), *(["resume", session] if resume else [])]

    def trust(self, cwd: str, env: Optional[Dict[str, str]] = None) -> List[str]:
        """`-c projects={"<cwd>"={trust_level="trusted"}}`: the folder trusted for this run, as its config.toml keeps one
        the user trusted. Nothing is saved, and the folders trusted there stay trusted. (It asks only in a git
        repository. The dotted form, `-c projects."<cwd>".trust_level=...`, does not count: it asks all the same.)"""
        return ["-c", "projects={%s={trust_level=\"trusted\"}}" % json.dumps(os.path.realpath(cwd), ensure_ascii=False)]

    def instruction_args(self, text: str) -> List[str]:
        """Its config's `developer_instructions`, set for the run (`-c`, whose value is TOML: a JSON string is one): a
        developer message it sends after its own, on every call -- `codex` and `codex exec` alike, before `resume`."""
        return ["-c", "developer_instructions=" + json.dumps(text)]

    def headless_args(self, session: str, resume: bool = False, model: Optional[str] = None,
                      permission_mode: Optional[str] = None, instructions: Optional[str] = None,
                      extra: Tuple[str, ...] = ()) -> List[str]:
        """Its app server, driven (driver.py's AppServerDriver): the starter's options, the instructions, the features
        it runs with headless (HEADLESS_FEATURES), and `app-server` -- its thread, model and permissions are given over
        its protocol (`thread/start`, `thread/resume`)."""
        return [*extra, *(self.instruction_args(instructions) if instructions else []), *HEADLESS_FEATURES, "app-server"]

    def models(self, env: Optional[Dict[str, str]] = None) -> dict:
        """Its catalog (`codex debug models`, the ones it lists), and the model its config.toml names."""
        found = []
        try:
            done = subprocess.run(["codex", "debug", "models"], env=env, capture_output=True, text=True, timeout=30,
                                  stdin=subprocess.DEVNULL)
            listed = json.loads(done.stdout).get("models") if done.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
            listed = None
        for m in listed if isinstance(listed, list) else []:
            if isinstance(m, dict) and m.get("slug") and m.get("visibility", "list") == "list":
                found.append({"slug": m["slug"], "name": m.get("display_name") or m["slug"], "description": m.get("description") or ""})
        default = None
        try:
            import tomllib
            with open(os.path.join(codex_home((env or {}).get("CODEX_HOME")), "config.toml"), "rb") as fh:
                default = tomllib.load(fh).get("model")
        except (OSError, ValueError, ImportError):
            pass
        return {"models": found, "default": default}

    def mcp_args(self, name: str, url: str, token_env: Optional[str] = None) -> Optional[List[str]]:
        """Its config's `mcp_servers.<name>.url`, set for the run (`-c`), and its `tool_timeout_sec`, MCP_TOOL_SECONDS:
        Codex otherwise gives up on a call of one of its tools after 60 s, and the platform's actors_wait answers in up
        to 600 s. `token_env`: its `bearer_token_env_var`, each call carrying as a bearer header the run's token, which
        Codex reads from that variable of its environment (0.169), so the token itself is on no command line."""
        return ["-c", f'mcp_servers.{name}.url="{url}"',
                "-c", f"mcp_servers.{name}.tool_timeout_sec={MCP_TOOL_SECONDS}",
                *(["-c", f'mcp_servers.{name}.bearer_token_env_var="{token_env}"'] if token_env else [])]

    def unasked_args(self, server: str, tools: Sequence[str]) -> List[str]:
        """Each tool's `approval_mode = "approve"` in its config's `mcp_servers.<server>.tools`, set for the run (`-c`):
        called without asking for approval (its values, 0.169: auto, prompt, writes, approve)."""
        return [x for t in tools for x in ("-c", f'mcp_servers.{server}.tools.{t}.approval_mode="approve"')]

    def model_tool_name(self, server: str, tool: str) -> Optional[str]:
        """In its code mode (0.169, gpt-6-luna) its model is shown an MCP server only as a namespace of its `exec` tool,
        `mcp__<server>` -- each character of the name not a letter, digit or underscore an underscore -- and not each
        tool with its description (asked, it named none of ag-apps' tools; it found one only by searching ALL_TOOLS in a
        script): a script calls the tool as `tools.mcp__<server>__<tool>`."""
        return "tools." + re.sub(r"[^A-Za-z0-9_]", "_", f"mcp__{server}__{tool}")

    def own_subagents_off(self) -> List[str]:
        """Both of its spawn_agent families off for the run (`-c` each of SUBAGENTS_OFF): neither is then among its
        model's tools, a v1 model's or a v2 one's (checked in 0.169's requests, gpt-5.5's and gpt-6-luna's)."""
        return [x for setting in SUBAGENTS_OFF for x in ("-c", setting)]

    hooked_env = ("CODEX_OSS_BASE_URL",)      # (an OSS provider's: the others' base_url is a `-c` of its command line)
    on_clients = True                         # (contract 9) a run of it can be placed on a client (step 32.3c2)
    defaults = {"command": ["codex"], "provider": "", "port": 4013, "log_dir": "", "env": {}}
    setting_notes = {
        "command": "the command that runs the harness",
        "provider": "the model provider to hook (\"\": the one codex would use)",
        "port": "the first port a hook server tries",
        "log_dir": "if set, each request the hook changed, before and after",
        "env": "extra environment for this harness only",
    }
    environment = (("LIGHTHOUSE_CODEX_ROLE", "developer", "`user`: send the Gatherer's messages to Codex as user "
                                                     "messages instead of developer messages."),)

    def launch(self, run, settings: Dict[str, Any], home: str):
        return launch(self, run, settings, home)

    def describe(self, settings: Dict[str, Any], env: Dict[str, str]) -> List[str]:
        return describe(settings, env)
