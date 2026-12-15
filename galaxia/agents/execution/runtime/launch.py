"""How an agent is launched (DESIGN.md, "The agent layer": the runtime): what its harness's class is given to start it
-- its arguments, the environment it runs in, its group and channel -- and what the application contributes to it
(galaxia/agents/model/ports.py), as its harness takes each; the launch itself is the harness class's, through the
one launch path (galaxia/agents/execution/harnesses/launching.py) that `ag <harness>` takes too. Each session a row of the
runtime's table (sessions.py).

    agent_env(environ), actor_env(s, env, token), entry_env(harness)
                                         the environment an agent runs in, who it is there (and its run's token: step
                                         32.2b, minted by the runner, run_tokens.py), config.toml's for a harness
    launch_group(s), channel_of(s), picks_id(harness)
                                         the group a session runs under, and the channel it is kept in
    instructions(s), taken_tools(given, s), contributed_args(given, s, own, token), machine_of(given, s, token)
                                         what it is told besides its harness's own, what it is given at launch -- each
                                         MCP server sent its run's token (`mcp_args`) -- and where its machine tools go
                                         (its executor's, where it is given one: its commands given the token too)
    own_machine_tools(given, s), told_of_machine(given, s)
                                         whether its harness's own machine tools are served, or it reaches its machine
                                         through galaxia_exec alone (`[agents] machine_tools`), and what it is told then
    own_subagents(s)                     its harness's own subagent tool left out, where agents start subagents as
                                         actors (`[agents] subagents`)
    trusts_folders()                     whether a terminal starts with its folder trusted
    headless_command(s, resume, own, extra), terminal_command(s, resume, fullscreen, prompt, typed_later, own, extra)
                                         its harness's arguments headless, or in a terminal (with its environment)
    launched(s, args, env, pid, machine) the harness's class's launch of them, for the process it will run as: the
                                         command and environment it is exec'd with (drivers/later.py)
    own_ag(), ag_folder()                this Python's own ag, where its installation has one, and the folder of it
                                         alone that an agent finds first on its PATH (`galaxia actors`, until step 21)
    home_command()                       the context code's own command line, for what is not run in this process
                                         until the context server has a socket of its own (step 18): a build, the
                                         context model asked, its model set
    unsaid(argv, told)                   a command line as its log has it: no role's instructions, no run's token
"""

import contextlib
import dataclasses
import hashlib
import inspect
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit

import galaxia
from galaxia.agents.execution import harnesses
from galaxia.agents.execution.harnesses import executor, launching, stub
from galaxia.agents.execution.harnesses.executor import Machine
from galaxia.agents.model.ports import EDIT
from galaxia.agents.model.agent import Agent, HarnessName
from galaxia.agents.model.plain import as_object
from galaxia.agents.model.agent import ACTOR_VAR, COORDINATOR, PLATFORM_VAR, RUN_TOKEN_VAR
from galaxia.agents.model import message_types
from galaxia.agents.model.ports import Contributions, ToolServer
from galaxia.agents.model.settings import MACHINE_GALAXIA_EXEC, MACHINE_MCP, SUBAGENTS_ACTORS
from galaxia.agents.protocols import declared
from galaxia.agents.execution.runtime import edit_guard
from galaxia.agents.execution.runtime.errors import SessionError
from galaxia.agents.organization import members as store_groups
from galaxia.core import home
from galaxia.agents.settings import agents as home_settings   # the settings, read anew at each call
from galaxia.utils import run_token
from galaxia.utils.terminal import ptys
from galaxia.core.home import agent_bin_folder as bin_folder
from galaxia.agents.execution.harnesses import registry

#: What tells a command an actor runs which actor runs it, and which platform delivers its messages (coordination's reach.py,
#: `galaxia actors`): set in every session the platform starts (`actor_env`), as each harness also says (its own session's
#: variable: Claude Code's CLAUDE_CODE_SESSION_ID, codex's CODEX_THREAD_ID). Named in the model (agent.py), for the
#: application to leave out of a process it starts from an agent's shell (galaxia/agents/service/environment.py).
PLATFORM: Optional[str] = None                # this platform's address, as its server said it (`serve_at`)
# What says the platform itself runs inside a harness's session (its class's `session_env`); its agents are sessions
# of their own.
PARENT_SESSION = tuple(sorted({v for h in registry.load().values() for v in h.session_env}))
#: What points a harness at a hook server (its class's `hooked_env`): set in the platform's own environment, pointing
#: at one, it is the session's the platform runs inside, not its agents'.
HOOKED = tuple(sorted({v for h in registry.load().values() for v in h.hooked_env}))
#: How this Python's own ag is run, after the Python (`ag_folder`): its module, with no working directory put first on
#: its path (-P) -- an agent's folder may be a checkout of another ag (actor-group's), whose `ag` `python -m` would
#: import first.
#: What tells the agent service its supervisor (galaxia/core/clients/supervisor.py's OWN): its token is its own, never an
#: agent's (nor its lifeline: an agent's `lighthouse start` is no process of the supervisor's).
SUPERVISOR_OWN = ("GALAXIA_SUPERVISOR", "GALAXIA_SUPERVISOR_TOKEN", "GALAXIA_SUPERVISOR_PID")
OWN_AG = ("-P", "-m", "galaxia.cli")
#: The command an agent runs, its script's name in the agent layer's bin/ (`ag_folder`): Lighthouse's one command.
COMMAND = "lighthouse"
#: Its name before the rename to Lighthouse, a script beside it in bin/ doing the same: what an agent started before the
#: rename was told, and a script of the user's may still run.
OLD_COMMAND = "galaxia"
#: The platform's tools an agent calls unasked, whatever its permission mode (`contributed_args`): the agent layer's
#: calls an agent makes (declared.py's AGENT_CALLS) and chat_say, a message to the user (message_types.py's SAY).
#: Never galaxia_exec, whose program may run any command on the agent's machine: its harness's own check reviews each
#: program, in its permission mode, as it would a command of its own -- Claude Code's auto-mode classifier or its
#: prompt, Codex's reviewer or its approvals (DESIGN.md, "Step 33": the user's, 2026-12-07).
UNASKED = (*declared.AGENT_TOOLS, message_types.SAY)
#: The context code's command line (`home_command`): ag's home, on this Python, with no working directory on its path.
HOME = ("-P", "-m", "galaxia.agents.context.home")
_OWN: Dict[str, Optional[Dict[str, str]]] = {}      # this Python -> its own ag (`own_ag`), asked once
_OWN_ASKED = threading.Lock()
_SAID: Set[str] = set()                                  # what was said of which ag runs (`_say_once`)
# What `own_ag` asks a Python of its own: where it finds ag's command, and the distribution that installed it (Lighthouse's
# since step 16: ag is one of its packages) with its version.
_FIND_AG = """import importlib.metadata as m, importlib.util as u, json, os
try:
    s = u.find_spec("galaxia.cli")
except ImportError:
    s = None
d = (m.packages_distributions().get("galaxia") or [""])[0]
try:
    v = m.version(d) if d else ""
except m.PackageNotFoundError:
    v = ""
print(json.dumps({"package": os.path.dirname(os.path.dirname(s.origin)), "distribution": d, "version": v}
                 if s and s.origin else None))
"""


def serve_at(url: Optional[str]) -> None:
    """Where this platform serves, from now on (PLATFORM): what every agent launched after is told (PLATFORM_VAR), so its
    `galaxia actors` reaches it -- AgentAPI's `serve_at`, as the newest application that said so serves."""
    global PLATFORM
    PLATFORM = url  # pyright: ignore[reportConstantRedefinition] - where this platform serves, set as it says


def _say_once(text: str) -> None:
    """`text` in this process's log (the agent service's: logs/agents.log), the first time it is to be said."""
    if text not in _SAID:
        _SAID.add(text)
        print(f"agent layer: {text}", file=sys.stderr, flush=True)


def own_ag() -> Optional[Dict[str, str]]:
    """This Python's own ag -- the one its installation has: Lighthouse's own, installed with it -- as this Python finds it
    with no PYTHONPATH and no working directory on its path, either of which may hold another ag: {"package": its
    folder, "distribution": the one that installed it ("galaxia"; "" for none), "version": that one's}; None where this
    Python has no ag, or could not be asked. Asked once, of a process of its own: this one's own path may have come
    from such a PYTHONPATH."""
    with _OWN_ASKED:                                   # asked once: a caller meanwhile waits for that answer
        return _own_ag()


def _own_ag() -> Optional[Dict[str, str]]:
    if sys.executable not in _OWN:
        try:
            done = subprocess.run([sys.executable, "-E", "-P", "-c", _FIND_AG], capture_output=True, text=True,
                                  timeout=60, stdin=subprocess.DEVNULL)
            found = json.loads(done.stdout.strip().splitlines()[-1]) if done.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            found = None
        own = as_object(found)
        _OWN[sys.executable] = own if own is not None and own.get("package") else None
    return _OWN[sys.executable]


def home_command() -> List[str]:
    """The context code's own command line, on this Python (HOME): what the runtime runs as a process of its own until
    step 18 gives the context server its socket -- a build of a history, with its LLM calls and the policy's code
    (`home build`), its model set (`home model`)."""
    return [sys.executable, *HOME]


def ag_folder() -> Optional[str]:
    """The folder an agent finds `ag` in first, on its PATH: one of that alone -- this Python's own ag (OWN_AG), a
    script the agent layer writes in its folder of the home (own.py's `bin_folder`), and writes
    again where it is not this Python's -- not this Python's own folder of scripts, whose python and pip an agent would
    take for its project's. The same script under both its names, COMMAND and OLD_COMMAND. None where it could not be
    written (said in the log), or on Windows (no such script)."""
    if os.name == "nt":
        return None
    folder = bin_folder()
    for name in (COMMAND, OLD_COMMAND):
        if not _write_command(folder, name):
            return None
    return folder


def _write_command(folder: str, name: str) -> bool:
    """The script `name` in `folder` (`ag_folder`), written where it is not this Python's ag already: whether it is."""
    path = os.path.join(folder, name)
    script = ("#!/bin/sh\n"
              f"# `{name}` as Lighthouse runs it -- its own Python's -- first on its agents' PATH\n"
              "# (galaxia/agents/execution/runtime/launch.py's `ag_folder`); written by the agent layer.\n"
              f"exec {shlex.join([sys.executable, *OWN_AG])} \"$@\"\n")
    try:
        with open(path, encoding="utf-8") as fh:
            if fh.read() == script and os.access(path, os.X_OK):
                return True
    except OSError:
        pass
    written = None
    try:
        os.makedirs(folder, exist_ok=True)
        handle, written = tempfile.mkstemp(prefix=f".{name}-", dir=folder)    # each its own: launches may run at once
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(script)
        os.chmod(written, 0o755)
        os.replace(written, path)
    except OSError as exc:
        if written:
            with contextlib.suppress(OSError):
                os.remove(written)
        _say_once(f"could not write {path} ({exc}): `{name}` in an agent's shell is the PATH's")
        return False
    return True


#: The galaxia package this process runs (a folder of PYTHONPATH holding it is this ag, never another's): where it is not
#: this Python's own -- a checkout's code run on a Python whose own ag is another checkout's (a worktree's tests on the
#: main checkout's venv, Lighthouse installed editable from there) -- what its agents and `galaxia` commands run is what
#: it runs, not the other checkout's (an `ag model` of a worktree's test writing the main checkout's config.toml).
RUNNING = os.path.dirname(os.path.realpath(galaxia.__file__ or ""))


def _another_ag(folder: str, own: str) -> bool:
    """Whether a folder of PYTHONPATH holds an ag other than this Python's own (`own`: its package's folder), which an
    agent's ag would import before it: a checkout of one (its `ag` or `harness_kit` package) -- not the one this
    Python's own ag is from (Lighthouse's checkout, installed editable, which the daemon's PYTHONPATH names), nor the one
    this process runs (RUNNING) -- or the modules an ag gives an agent's own Python (its galaxia/cli/pylib: agapps),
    which would come before those of this ag (ag puts its own last)."""
    if os.path.realpath(os.path.join(folder, "galaxia")) in (os.path.realpath(own), RUNNING):
        return False
    return any(os.path.isfile(os.path.join(folder, *part)) for part in
               (("galaxia", "cli", "__init__.py"), ("ag", "__init__.py"), ("harness_kit", "__init__.py"), ("agapps.py",)))


def agent_env(environ: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """The environment an agent runs in: the platform's, less what says the platform runs inside a harness's session
    -- that session's own variables (PARENT_SESSION), and its API pointed at a hook server (HOOKED), which a launch
    refuses to hook again; nor what tells the agent service its supervisor (SUPERVISOR_OWN), nor a run's token
    (RUN_TOKEN_VAR: the platform's own, where it runs in an agent's shell -- a run is given its own) -- and with the
    platform's home named (GALAXIA_HOME), so that `galaxia` run in it is on the platform's home. Where Lighthouse has its own ag
    (`own_ag`) and no stub stands in for the harnesses (GALAXIA_STUB_HARNESS: as GALAXIA_COMMAND before), that ag is the
    agent's too: first on its PATH (`ag_folder`), and nothing of another ag's on its
    PYTHONPATH (`_another_ag`), which the agent's ag would import first -- the rest of it kept, the daemon's own folder
    first (client.py's `start_daemon`: what ag's process imports of Lighthouse's: the apps' pollers), which holds this ag
    itself where Lighthouse is installed editable."""
    env = {k: v for k, v in (os.environ if environ is None else environ).items()
           if k not in PARENT_SESSION and k not in SUPERVISOR_OWN and k != RUN_TOKEN_VAR}
    ports = None
    for name in HOOKED:
        url = env.get(name)
        if not url:
            continue
        parts = urlsplit(url)
        if ports is None:
            ports = {s.get("port") for s in home.hook_servers()}
        if parts.hostname in ("127.0.0.1", "localhost") and (parts.port in ports or "/h/" in parts.path):
            env.pop(name)
    env["GALAXIA_HOME"] = home.HOME
    own = None if stub.on() else own_ag()       # the stub in every harness's place: no agent runs an ag of its own
    if not own:
        return env
    held = [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    kept = [p for p in held if not _another_ag(p, own["package"])]
    if kept != held:
        if kept:
            env["PYTHONPATH"] = os.pathsep.join(kept)
        else:
            env.pop("PYTHONPATH", None)
    folder = ag_folder()
    if folder:
        rest = [p for p in env.get("PATH", "").split(os.pathsep) if p and p != folder]
        env["PATH"] = os.pathsep.join([folder, *rest])
    return env


def actor_env(s: Agent, env: Dict[str, str], token: Optional[str] = None) -> Dict[str, str]:
    """`env` for the agent `s` to run in: who it is (ACTOR_VAR: the id it was started under --
    a codex session's before its thread had one, which coordination knows it by), the platform that runs it, and its
    run's token (RUN_TOKEN_VAR, where it was given one: `token`)."""
    return {**env, ACTOR_VAR: s.started_as or s.id, **({PLATFORM_VAR: PLATFORM} if PLATFORM else {}),
            **({RUN_TOKEN_VAR: token} if token else {})}


def entry_env(harness: str) -> Dict[str, str]:
    """The environment config.toml sets for `harness` alone ([harnesses.<name>] env: agy's GEMINI_API_KEY), {}
    where it sets none (or cannot be read): what the harness lists its models with, as its launch runs it."""
    try:
        entry = (launching.entries(home.HOME) or {}).get(harness)
    except launching.LaunchError:
        return {}
    return launching.extra_env(entry) if isinstance(entry, dict) and isinstance(entry.get("env"), dict) else {}


def picks_id(harness: Optional[HarnessName]) -> bool:
    """Whether `harness` picks its session's id itself, at its first call (its class's `picks_session_id`: codex's
    thread, agy's conversation): a session started here is kept under one of ours all the same (its launch's channel),
    its harness's own id named by that call (sessions.py's `own_id`)."""
    h = harnesses.get(harness)
    return bool(h and h.picks_session_id)


def channel_of(s: Agent) -> Optional[str]:
    """The managed channel for a switched agent or a harness that picks its native id.

    An original Claude Code session already uses the channel as its native id.
    """
    return s.id if s.switch_id or picks_id(s.harness) else None


def launch_group(s: Agent) -> str:
    """The group the session's process starts under: its own, or, an actor on its own, the one it left (groups.py)."""
    return store_groups.launch_group(s.id, s.group)


def instructions(s: Agent, told: Optional[Callable[[str, str], str]]) -> Optional[str]:
    """What the agent `s` is told besides its harness's own instructions, on every run: its role's, as `told(group,
    agent)` says them (coordination's scopes.py `instructions`, which the registry is given where the agent layer is
    wired: service/process.py); None for an actor like any other, or where none says them."""
    if s.role != COORDINATOR or told is None:
        return None
    return told(s.group, s.id)


def taken_tools(given: Contributions, s: Agent) -> List[ToolServer]:
    """The tool servers the agent `s` is given (`given`) that its harness takes, as MCP servers
    (harness_kit's `mcp_args`)."""
    h = harnesses.get(s.harness)
    if h is None:
        return []
    return [server for server in given.tools if h.mcp_args(server.name, server.url) is not None]


def mcp_args(h: harnesses.Harness, name: str, url: str, token: Optional[str]) -> Optional[List[str]]:
    """Its harness's options giving it the MCP server `name` at `url` (`mcp_args`), each call of it carrying the run's
    `token` (step 32.2b): in a header its harness reads from the run's environment (`token_env`: RUN_TOKEN_VAR), where
    its MCP config can carry one (the harness contract's 6: Claude Code's and Codex's) -- so the token is on no command
    line -- else in the url's query (run_token.py's QUERY, which `unsaid` keeps out of its log). None: its harness takes
    no MCP server; no `token`: the url alone, as before."""
    if not token:
        return h.mcp_args(name, url)
    if _takes_token_env(h):
        return h.mcp_args(name, url, token_env=RUN_TOKEN_VAR)
    return h.mcp_args(name, run_token.with_token(url, token))


def _takes_token_env(h: harnesses.Harness) -> bool:
    """Whether a harness's `mcp_args` takes `token_env` (the contract's 6; one written to 5 does not): asked of the
    method as it is now, each launch -- a class's may be replaced (a plugin reloaded, a test's stand-in)."""
    try:
        return "token_env" in inspect.signature(h.mcp_args).parameters
    except (TypeError, ValueError, AttributeError):
        return False


def told_of_tools(h: harnesses.Harness, servers: List[str]) -> str:
    """What an agent is told of the platform's tools where its model is not shown them one by one, each with its
    description (its harness's `model_tool_name`, the harness contract's 7: Codex's code mode, which shows an MCP server
    only as a namespace): chat_say's rule (message_types.py's `told`), by the name its model calls it, for each of the
    MCP servers `servers` its harness takes. "" where its model is shown each tool -- the rule is chat_say's own
    description then -- and for a harness written to 6, which has no `model_tool_name`."""
    named = getattr(h, "model_tool_name", None)
    names = [n for n in (named(s, message_types.SAY) for s in servers) if n] if named is not None else []
    return "\n\n".join(message_types.told(n) for n in names)


#: What an agent is told where it reaches its machine through galaxia_exec alone (`own_machine_tools` false: DESIGN.md,
#: "Step 33", 33.5), `{exec}` the name its model calls galaxia_exec by: its harness's own tools for commands and files
#: are not given it, or are refused where its harness cannot be launched without them (Codex's exec_command and
#: apply_patch).
MACHINE_TOLD = ("Your harness's own tools for commands and files are turned off here, and any of them still in your "
                "tool list is refused: reach your machine through {exec} alone, giving each program a description "
                "too -- a few words for the user ('Find the failing test'), its line in Chat. In its program, "
                "lighthouse.machine.run(command, description=...) runs a command -- its description, a few words for "
                "the user ('Run the tests'), is its line in Chat, as a shell command's was -- .read(path), "
                ".write(path, content), "
                ".replace(path, old, new) and .grep(pattern, path) read, write, edit and search files, and "
                "lighthouse.show(path) shows you an image. Read what you need in one program, then edit and test in "
                "the next.")


#: What an agent is told where it keeps its harness's own tools for its machine (`native_machine`): galaxia.machine is
#: not in its programs, whatever a skill of the platform's says of it.
NATIVE_TOLD = ("Your own tools for commands and files act on your machine directly here: {exec} programs have no "
               "lighthouse.machine, so run commands and read, write and edit files with your own tools.")
#: The ag-apps server's query that says so to the platform, which then gives its programs no galaxia.machine.
NATIVE_QUERY = ("machine_tools", "native")
#: The ag-apps server's query of every launch since the rename to Lighthouse (RENAME.md, stage C1): its tools by their
#: names now -- agents_*, as its harness is let call them unasked (UNASKED), and lighthouse_exec ... (the platform's
#: shared/names_now.ts) -- and its skills lighthouse-<key> (its launch kit's). A run launched before is listed them by its
#: launch's names till it ends (the platform's agent_routes.ts): `tool_names=agents` (since "Agent, not actor",
#: DESIGN.md), agents_* and galaxia_exec ...; none, actors_* and galaxia_exec ...
NAMES_QUERY = ("tool_names", "lighthouse")
#: A skill's name, the platform's: its prefix now (the launch kit's), and before -- its key is what follows
SKILL_PREFIXES = ("lighthouse-", "galaxia-")


def _skill_key(name: str) -> str:
    """A platform skill's key: its name less its prefix, now's or before's (SKILL_PREFIXES)."""
    return next((name[len(p):] for p in SKILL_PREFIXES if name.startswith(p)), name)


def upkeep() -> List[str]:
    """(the agent service's start) Each harness's cleanup of what its launches left for runs that have ended (its
    `at_service_start`: codex's per-run profiles) -> what to say. None where the stub stands in for every harness: no
    run of this service's is a real one, and what a harness keeps is the user's (the tests)."""
    if stub.on():
        return []
    said: List[str] = []
    for h in harnesses.HARNESSES.values():
        try:
            said += h.at_service_start()
        except Exception as exc:  # noqa: BLE001 - said; its next launch cleans up as before
            said.append(f"{h.name}: what its ended runs left not cleaned up ({exc!r})")
    return said


def machine_tools_mode(s: Agent) -> str:
    return home_settings.agents(home.HOME).machine_tools_for(s.harness)


def native_machine(given: Contributions, s: Agent) -> bool:
    """Whether the agent `s` keeps its harness's original machine tools, run by its harness (`[agents] machine_tools =
    "native"`: DESIGN.md, "Step 33", 33.6): the settings say so for its harness, and its executor is on the machine its
    run is on (the platform's word: Executor's `same_machine`). Its launch is then one given no executor -- no
    stand-ins, no relay, nothing refused -- and its programs have no galaxia.machine (NATIVE_QUERY). An executor
    elsewhere: reached as `machine_tools_mode` says."""
    return (given.executor is not None and given.executor.same_machine
            and home_settings.agents(home.HOME).native_machine_tools_for(s.harness))


def direct_app_tools(s: Agent, mode: str) -> bool:
    harness = harnesses.HARNESSES.get(s.harness)
    return harness is not None and mode in harness.direct_app_tool_modes


def machine_mcp(given: Contributions, s: Agent, mode: str) -> bool:
    """Whether this launch reaches its assigned executor through the apps MCP endpoint."""
    return (mode == MACHINE_MCP and direct_app_tools(s, mode) and given.executor is not None
            and not native_machine(given, s)
            and given.executor.server == "ag-apps" and any(t.name == "ag-apps" for t in given.tools))


def app_tool_url(url: str, name: str, value: str) -> str:
    parts = urlsplit(url)
    return parts._replace(query=urlencode([*parse_qsl(parts.query), (name, value)])).geturl()


def own_machine_tools(given: Contributions, s: Agent, mode: Optional[str] = None) -> bool:
    """Keep native tools unless the launch gives the agent executor MCP tools or galaxia_exec."""
    mode = mode or machine_tools_mode(s)
    if machine_mcp(given, s, mode):
        return False
    if mode != MACHINE_GALAXIA_EXEC or given.executor is None or native_machine(given, s):
        return True
    h = harnesses.get(s.harness)
    server = next((t for t in given.tools if t.name == given.executor.server), None)
    return h is None or server is None or mcp_args(h, server.name, server.url, None) is None


def exec_name(given: Contributions, s: Agent) -> str:
    """The name the agent `s`'s model calls the platform's program tool by, as a launch of now names it (NAMES_QUERY:
    lighthouse_exec): its harness's `model_tool_name` where it is not shown the tool by name (Codex's code mode:
    tools.mcp__ag_apps__lighthouse_exec), else lighthouse_exec."""
    h = harnesses.get(s.harness)
    named = getattr(h, "model_tool_name", None)
    server = given.executor.server if given.executor is not None else ""
    now = message_types.EXEC_NOW
    return (named(server, now) if named is not None and server else None) or now


def told_of_machine(given: Contributions, s: Agent, mode: Optional[str] = None) -> str:
    """Point the model at the executor MCP tools or galaxia_exec when its native tools are blocked."""
    mode = mode or machine_tools_mode(s)
    if native_machine(given, s):
        # told only where its model runs programs (galaxia_exec listed, not Codex's apps' tools by name)
        return "" if direct_app_tools(s, mode) else NATIVE_TOLD.format(exec=exec_name(given, s))
    if machine_mcp(given, s, mode):
        return harnesses.HARNESSES[s.harness].machine_mcp_instructions
    if given.executor is None or own_machine_tools(given, s, mode):
        return ""
    return MACHINE_TOLD.format(exec=exec_name(given, s))


def app_skill_root(given: Contributions, s: Agent, headless: bool, mode: Optional[str] = None) -> Optional[str]:
    """Publish this launch's app skills under Lighthouse's run directory for native harness discovery."""
    if not given.skills or s.machine:
        return None
    launcher = harnesses.HARNESSES.get(s.harness)
    layout = launcher.app_skill_layout(headless) if launcher is not None else None
    if layout is None or direct_app_tools(s, mode or machine_tools_mode(s)):
        return None
    if any(len(name) > 64 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) for name in given.skills):
        return None
    # (its skills in its name: a launch since the rename to Lighthouse, its skills lighthouse-<key> and its plugin
    # renamed, never writes over the bundle of a run launched before, whose skills were galaxia-<key>)
    digest = hashlib.sha256(json.dumps(given.skills, sort_keys=True).encode()).hexdigest()
    root = Path(home.run(home.HOME)) / "app-skills" / digest
    files = {root / layout.skills_dir / name / "SKILL.md": text for name, text in given.skills.items()}
    files.update({root / path: text for path, text in layout.extra_files})
    try:
        for path, text in files.items():
            path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            if path.is_file() and path.read_text(encoding="utf-8") == text:
                continue
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as fh:
                tmp = fh.name
                try:
                    fh.write(text)
                    fh.close()
                    os.replace(tmp, path)
                finally:
                    with contextlib.suppress(FileNotFoundError):
                        os.unlink(tmp)
    except (OSError, UnicodeError):
        return None
    return str(root / layout.launch_root)


def contributed_args(given: Contributions, s: Agent, own: Optional[bool] = None,
                     token: Optional[str] = None, skill_root: Optional[str] = None, mode: Optional[str] = None) -> List[str]:
    """What the agent `s` is started with for what the application gives it (`given`), besides
    its harness's own options: each tool server as an MCP server, where its harness takes one (`mcp_args`) -- where it
    takes none, what the server says to do instead is told; each carrying the run's `token` (`mcp_args`) -- each with
    the agent layer's calls an agent makes
    (declared.py's AGENT_CALLS: the platform's tools of those names, DESIGN.md "Step 26") and the platform's chat_say
    (a message to the user: message_types.py's SAY) called unasked
    (`unasked_args`), whatever its permission mode -- never galaxia_exec, which its harness's own check reviews
    (UNASKED); as its own instructions (`instruction_args`), what it is
    told of them -- chat_say's rule among it where its model is not shown the tool one by one (`told_of_tools`) --
    unless it has instructions of its own (`own`; None: a role of the agent layer's, a coordinator's: its role's words
    alone, as its harness takes one set of them); and
    the hook it is given before its own file edits (EDIT), as its harness runs one (`edit_guard_args`): its command, or,
    given a url alone, the agent layer's guard asking that url (edit_guard.py). [] for a harness harness_kit has no
    rules for. Where its machine tools go (`executor`) is the launch's to apply (`machine_of`, `launched`): what its harness's
    machine part adds -- Claude Code's `--tools` and stand-ins, Codex's CODEX_EXEC_SERVER_URL -- points it at its relay,
    which only its launch starts."""
    h = harnesses.get(s.harness)
    if h is None:
        return []
    out: List[str] = []
    told: List[str] = []
    taken: List[str] = []
    mode = mode or machine_tools_mode(s)
    direct = direct_app_tools(s, mode)
    if direct:
        skill_root = None
    if skill_root and s.harness in harnesses.HARNESSES:
        out += h.app_skill_args(skill_root)
    for server in given.tools:
        url = server.url
        if server.name == "ag-apps" and (direct or (skill_root and given.skills)):
            if direct:
                url = app_tool_url(url, "app_tools", "machine" if machine_mcp(given, s, mode) else "direct")
            else:
                url = app_tool_url(url, "app_skills", ",".join(_skill_key(name) for name in given.skills))
        if server.name == "ag-apps" and native_machine(given, s):
            url = app_tool_url(url, *NATIVE_QUERY)
        if server.name == "ag-apps":
            url = app_tool_url(url, *NAMES_QUERY)
        served = mcp_args(h, server.name, url, token)
        if served is None:
            told.append(server.instead)
        else:
            out += [*served, *(h.unasked_args(server.name, UNASKED) or [])]
            taken.append(server.name)
    # (a launch given the apps' tools by name -- Codex's direct mode -- has no skills either: the apps' own words are its
    # apps_help's to give as it first needs them, the platform's instructions say so; told here, what has no skill)
    guidance = given.skill_instructions if (skill_root or direct) and given.skill_instructions is not None \
        else given.instructions
    chat = "Use lighthouse.say(text, type) in a program for a message before your final reply." if skill_root else \
        told_of_tools(h, taken)
    told = [t for t in (*told, guidance, chat, told_of_machine(given, s, mode)) if t]
    own = bool(s.role) if own is None else own   # a role of its own (an app's attachment is none): instructions of its own
    if told and not own:
        out += list(h.instruction_args("\n\n".join(told)) or [])
    for hook in given.hooks:
        if hook.when != EDIT:
            continue
        command = hook.command or (edit_guard.command(hook.url, h.name) if hook.url else "")
        if command:
            out += list(h.edit_guard_args(command) or [])
    return out


def own_subagents(s: Agent) -> List[str]:
    """Its harness's options that leave its own subagent tool out (`own_subagents_off`: Claude Code's Agent, Codex's
    spawn_agent family), where the home's config.toml says agents start subagents as actors (`[agents] subagents =
    "actors"`, read anew at each launch: DESIGN.md, "Step 26", 4); [] otherwise, and for a harness with none to leave
    out or no rules here."""
    h = harnesses.get(s.harness)
    if h is None or home_settings.agents(home.HOME).subagents != SUBAGENTS_ACTORS:
        return []
    return list(h.own_subagents_off() or [])


def machine_of(given: Contributions, s: Agent, token: Optional[str] = None,
               mode: Optional[str] = None) -> Optional[Machine]:
    """Where the agent `s`'s machine tools go, as what it is given says (`executor`, AgentAPI 10.1): its executor's
    tools, called through the tool server it names (its url, the tools' prefix there), from its folder, its commands
    told who runs them (ACTOR_VAR, PLATFORM_VAR, the home) and given its run's token (RUN_TOKEN_VAR: `token`, which
    the relay's calls of that tool server carry too: model_calls/machines.py) -- for the launch to give its harness
    (its machine part, where it has one: else the launch says in the agent's log that it runs its own, launching.py). None: none given, or
    the tool server it names is not among its tools (said in this process's log); or its harness's own tools kept for an
    executor on its own machine (`native_machine`)."""
    if given.executor is None or native_machine(given, s):
        return None
    server = next((t for t in given.tools if t.name == given.executor.server), None)
    if server is None:
        _say_once(f"an executor through the tool server {given.executor.server!r}, which is not among an agent's "
                  f"tools: its machine tools stay its own")
        return None
    mode = mode or machine_tools_mode(s)
    env = {ACTOR_VAR: s.started_as or s.id, "GALAXIA_HOME": home.HOME, **({PLATFORM_VAR: PLATFORM} if PLATFORM else {}),
           **({RUN_TOKEN_VAR: token} if token else {})}
    mcp_tools = machine_mcp(given, s, mode)
    url = app_tool_url(server.url, "app_tools", "machine") if mcp_tools else server.url
    return Machine(agent=s.id, url=url, prefix=given.executor.prefix, cwd=s.cwd, harness=s.harness or "",
                   env=env, own_tools=own_machine_tools(given, s, mode), exec_name=exec_name(given, s),
                   mcp_tools=mcp_tools)


def trusts_folders() -> bool:
    """Whether a session's terminal starts with its folder trusted, so its harness does not first ask there whether to
    trust it (harness_kit's `trust`): the home's config.toml's `[agents] trust_folders`, true unless it says false
    (or the file cannot be read) -- as the settings read it, anew each time."""
    return home_settings.agents(home.HOME).trust_folders


def unsaid(argv: List[str], told: Optional[str]) -> List[str]:
    """`argv` as its log line has it: a role's instructions (`told`) named, not written out; a run's token out of
    sight (run_token.py's `redacted`: in an MCP server's url, for a harness that takes no header)."""
    hidden = (told, json.dumps(told)) if told else ()                  # as given, or as codex's `-c` value has it
    return [run_token.redacted(a) if not any(h in a for h in hidden) else "<the instructions of its role>"
            for a in argv]


def headless_command(s: Agent, resume: bool, own: Callable[[Agent], str], extra: Callable[[Agent], List[str]],
                     told: Optional[str] = None) -> List[str]:
    """The arguments its harness's class launches the agent `s` headless with, as its harness says (its
    `headless_args`): resuming it (`resume`), by the harness's own id for it (`own(s)`), with what the application
    gives it (`extra(s)`) and what its role tells it (`told`: `instructions`). SessionError for a harness with no
    headless mode."""
    h = harnesses.get(s.harness)
    if h is None or not h.headless:
        raise SessionError(f"{s.harness} has no headless mode. Open it in a terminal.")
    return list(h.headless_args(own(s), resume=resume, model=s.model, permission_mode=s.permission_mode,
                                instructions=told, extra=tuple(extra(s))))


def terminal_command(s: Agent, resume: bool, fullscreen: bool, prompt: Optional[str], typed_later: bool,
                     own: Callable[[Agent], str], extra: Callable[[Agent], List[str]], told: Optional[str] = None,
                     token: Optional[str] = None, there: bool = False
                     ) -> Tuple[List[str], Dict[str, str], List[str], Optional[str], Optional[str]]:
    """What its harness's class launches the agent `s` in a terminal with, its own interactive UI: in its
    classic screen, or with `fullscreen` the screen its settings choose; resuming it (`resume`); `prompt` its first
    message on its command line, unless it is typed in later (`typed_later`); its folder trusted ahead where the config
    says (`trusts_folders`); what its role tells it (`told`: `instructions`); its run's token in its environment
    (`token`: `actor_env`). `there` (32.3c2): a run on a client, whose folder is trusted there, by the launch made
    there (launch_there.py's `launch`) -- its harness's settings file is that machine's -- never here. -> (its
    arguments, the environment, the
    part of them that is its first message, what its role tells it, why its folder could not be trusted ahead). SessionError for a harness there is no class for."""
    h = harnesses.get(s.harness)               # its own options: the harness's (its class's `command`)
    if h is None:
        raise SessionError(f"unknown harness {s.harness!r}")
    first = h.first_prompt(prompt) if prompt and not typed_later else []   # its first message, never read as an option
    screen = h.screen_env(fullscreen)            # its screen as asked, whatever the platform's own environment says
    env = {**{k: v for k, v in actor_env(s, agent_env(), token).items()
              if k not in ptys.OUTER_TERMINAL and k not in screen},
           "TERM": "xterm-256color", "COLORTERM": "truecolor", **{k: v for k, v in screen.items() if v is not None}}
    trusted, untrusted = [], None                # its folder trusted: no question first, holding back its message
    if trusts_folders() and not there:
        try:
            trusted = h.trust(s.cwd, env)
        except (harnesses.TrustError, OSError) as exc:
            untrusted = str(exc)
    args = [*trusted, *extra(s), *h.command(own(s), resume=resume, model=s.model,
                                            permission_mode=s.permission_mode, fullscreen=fullscreen,
                                            instructions=told, cwd=s.cwd), *first]
    return args, env, first, told, untrusted


def launched(s: Agent, args: List[str], env: Dict[str, str], pid: int,
             machine: Optional[Machine] = None) -> launching.Launch:
    """The session `s` (a row) launched by its harness's class, the one launch path (launching.py's `launch`): its
    arguments `args` in the environment `env`, under its group and in its channel, for the process `pid` it will run as
    (drivers/later.py, which execs what this returns) -- its hook server started where none listens, its session
    claimed for that process, its machine tools given to its executor where `machine` says (`machine_of`) -- and,
    where none does, the relay's word of an executor for it from a run before taken back (executor.py's `forget`: it
    holds that run's token). SessionError (the launch's words) where it cannot be started."""
    if machine is None:
        executor.forget(home.HOME, s.id)
    run = launching.Run(list(args), [], dict(env), launch_group(s), s.cwd, channel=channel_of(s), pid=pid,
                        machine=dataclasses.replace(machine) if machine is not None else None)
    try:
        return launching.launch(s.harness, run, home.HOME)
    except launching.LaunchError as exc:
        raise SessionError(str(exc)) from exc
