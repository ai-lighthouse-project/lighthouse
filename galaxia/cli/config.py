"""`lighthouse config`: the home's settings -- the command's own ([start], [harnesses]: how each harness is launched) and
the context side's ([context], [groups], each group's groups/<g>.toml), shown and changed in this process.

    [start]                 the group a harness's agent starts in, the terminal's detach key, the harness a new agent
                            starts on (Settings -> General, the page's "+ Agent")
    [harnesses.<name>]      each harness Lighthouse can run: its settings, over its class's defaults (a built-in harness's
                            class found by its name, galaxia/agents/execution/harnesses/<harness>/; a harness of your own named
                            by `class`: galaxia/agents/execution/harnesses/launching.py)

    lighthouse config path                 the home (made, with its config.toml, if new)
    lighthouse config list                 every policy, the context sources a new group gets, and any problem
    lighthouse config groups               every group: its policy and context sources; then what the home's log holds
    lighthouse config show <group>         a group's settings, as they resolve
    lighthouse config new <group> [--policy P] [--poller X ... | --no-pollers] [--force]
                                        a group's settings made ahead of use
    lighthouse config model [NAME] [--api-base URL] [--key-env VAR]
                                        the context model: shown, or set in config.toml ([context.model])

The rest of the file -- [context], [groups] -- is the context side's (galaxia/agents/context/building.py), which
ignores [start] and [harnesses]. When the file is new, the context side makes it (`Home.ensure`); when it has no
[start], the command adds one with every default written out -- and the harnesses Lighthouse has, each with its class's
defaults. A missing key (or a missing file, when the home cannot be written) is the default. The file is read, parsed
and written by the agent layer's settings alone (galaxia/agents/settings/).
"""

import argparse
import os
import sqlite3
import sys
from typing import Any, Dict, List, Optional

from galaxia.agents.settings import agents as agent_settings
from galaxia.agents.settings import files as settings_files
from galaxia.agents.model.settings import DEFAULT_DETACH_KEY

HEADER = '''
# ================================================================ start and harnesses
# How Lighthouse starts each harness: added with the defaults written out; edit freely.

# The group `lighthouse <harness>` starts an agent in ("." for one of its own); `lighthouse <harness> --group NAME`
# (or `--group .`) overrides it for one start. The key that detaches your terminal from the agent it is attached to
# (`lighthouse <harness>`, `lighthouse attach`; the agent goes on): "ctrl-\\\\" (Ctrl-\\, the default), or "none" (every key
# goes to the agent; closing the terminal detaches). The harness a new agent starts on where its start names none --
# the page's "+ Agent" (Settings -> General sets it): one of [harnesses] below by its name; none set, Lighthouse's
# default harness where it runs, else the first that runs.
[start]
group = "default"
# detach_key = "ctrl-\\\\"
# harness = "<one of [harnesses] below>"
'''

#: The group a run files into when neither --gatherer nor [cli] group names one
#: ("" names none: a config.toml written before there was a default says so).
DEFAULT_GROUP = "default"
#: ag's own defaults; a harness's settings default to its class's `defaults`.
DEFAULTS: Dict[str, Any] = {"gatherer": DEFAULT_GROUP, "detach_key": DEFAULT_DETACH_KEY}
#: What [harnesses] says above the harnesses, as ag writes them.
HARNESSES_HEADER = """
# The harnesses Lighthouse can run: each section a harness's settings, over its class's
# defaults (a built-in harness's class is found by its name). A harness of your
# own is a section naming its class, `class = "file.py:Class"` (a Harness
# subclass, the file relative to this folder), and its settings. Before a run Lighthouse
# checks that the event types the harness's adaptor outputs are all among the
# group's policy's, and refuses to run otherwise.
"""


#: The environment variables ag and every harness read: (name, "", default, what it does). A
#: harness's own are its launcher's `environment`. The docs' tables are made from both. Each is read by its name since
#: the rename to Lighthouse too, LIGHTHOUSE_<X> for GALAXIA_<X> (galaxia/__init__.py), GALAXIA_<X> kept where both are.
ENVIRONMENT = (
    ("GALAXIA_HOME", "", "~/.lighthouse", "The home directory: settings, groups, logs. (By default ~/.galaxia where "
                                          "that is a folder from before the rename to Lighthouse.)"),
    ("GALAXIA_PYTHON", "", "python3", "The Python that runs the context code's commands. The Claude Code and Codex "
                                 "proxies default to the Python they run in."),
    ("GALAXIA_LLM_MODEL", "", "[context.model] model", "The context model: the LLM the policies call."),
    ("GALAXIA_LLM_URL", "", "[context.model] api_base", "Where the context model's LiteLLM calls go."),
    ("GALAXIA_LLM_KEY", "", "the variable key_env names", "The API key for those calls."),
    ("GALAXIA_GROUP", "", "", "The group, for the Pi extension and the OpenCode plugin when run without "
                            "`galaxia`. Ignored under `galaxia`: use `--group`."),
    ("GALAXIA_ADAPTOR", "", "set by Lighthouse", "The adaptor the Pi extension or OpenCode plugin loads, as "
                                    "`\"path.ts:Export\"`."),
    ("GALAXIA_JOB", "", "set by the worker", "The job a worker runs (gatherer, job, id, properties), as JSON: each "
                                        "of its model calls' logs names it, for a platform to show."),
    ("GALAXIA_BANG_URL", "", "set by Lighthouse", "Where a Claude Code agent with an executor sends a command its user types "
                                          "with ! (the relay's /x/<agent>/shell), read by the CLAUDE_CODE_SHELL_PREFIX "
                                          "Lighthouse gives it."),
    ("GALAXIA_BANG_PYTHON", "", "set by Lighthouse", "The Python that sends such a command there."),
    ("GALAXIA_BANG_NEXT", "", "set by Lighthouse", "The user's own CLAUDE_CODE_SHELL_PREFIX, for what Lighthouse's does not "
                                           "send (hooks)."),
    ("GALAXIA_AGENT", "", "set by the platform", "The agent `lighthouse agents`, `lighthouse apps` and agapps ask as. Where it "
                                             "is unset (a harness the platform did not start), its harness's session "
                                             "(CLAUDE_CODE_SESSION_ID, CODEX_THREAD_ID)."),
    ("GALAXIA_PLATFORM", "", "set by the platform", "The platform `lighthouse agents`, `lighthouse apps`, `lighthouse ls` and `lighthouse groups` "
                                                "ask: the one that runs the agent, else the one serving the home "
                                                "(<home>/run/address.json)."),
    ("GALAXIA_AGENT_API", "", "socket", "How Python reaching the agent layer through its client does: socket (the "
                                        "agent service's), in-process or loopback (the agent layer's tests)."),
    ("GALAXIA_APPS_PATH", "", "", "Folders of apps (os.pathsep apart) found besides those installed: an app being "
                                  "written."),
    ("GALAXIA_FIRST_PARTY_APPS", "", "", "A folder whose apps count as first party (tests)."),
    ("GALAXIA_LOG_SOCKET", "", "set by the supervisor", "The home's log service, which writes the log."),
    ("GALAXIA_DB_SOCKET", "", "", "The home's database service (step 38), which the home's databases are read and "
                                  "written through: by default the home's run/db.sock."),
    ("GALAXIA_SUPERVISOR_TOKEN", "", "set by the supervisor", "The token a process the supervisor started as a client "
                                                          "of its own (the platform, a window onto a home on another "
                                                          "machine) asks it with."),
    ("GALAXIA_CONTEXT_SOCKET", "", "set by the agent service", "The home's context service."),
    ("GALAXIA_RUN_TOKEN", "", "set by the agent service", "The token of the agent run a process belongs to: its "
                                                   "calls made as that agent carry it, and are refused without it."),
    ("GALAXIA_CLIENTS", "", "~/.lighthouse-clients", "Where this machine's clients of Lighthouse servers live, a "
                                                     "folder each (lighthouse client; DESIGN.md, Step 32). (By default "
                                                     "~/.galaxia-clients where that is a folder from before.)"),
    ("GALAXIA_MOVE_PROGRESS", "", "set by the platform", "1: mark home-move progress lines for the platform to report."),
    ("GALAXIA_HOME_INDEX_CHECK", "", "", "1: every answer of the home's index compared with the database's (tests)."),
    ("GALAXIA_STUB_HARNESS", "", "", "Set: the stub stands in for every harness (tests, test homes); nothing real "
                                     "runs."),
    ("GALAXIA_STUB_LOG", "", "", "Where the stub harness writes what it was given (GALAXIA_STUB_HARNESS: tests)."),
    ("GALAXIA_STUB_DELAY", "", "0", "Seconds the stub harness waits as it ends a turn."),
    ("GALAXIA_STUB_TOOLS", "", "", "How the stub harness asks its tool servers for their tools (tests: a run "
                                   "whose tools are late or missing): none, delay:<seconds> or only:<name>,..."),
    ("GALAXIA_UNTIE_PAUSE", "", "0", "Milliseconds the platform holds the list's untie (step 35) inside its "
                                     "transaction: its rehearsal's, to stop it there; never set otherwise."),
    ("GALAXIA_UNTIE_UNREADABLE", "", "", "Groups (comma-separated) the platform's untie (step 35) reads as the agent "
                                         "service could not read them: its rehearsal's, to make it wait; never set "
                                         "otherwise."),
    ("GALAXIA_PLATFORM_PYTHON", "", "set by `lighthouse start`", "Lighthouse's Python, told the platform: an app's "
                                                            "backend and environment run on it."),
    ("GALAXIA_TEST_PYTHON", "", "", "The Python the TypeScript platform's own tests run Lighthouse's services with "
                                    "(tests)."),
)


#: The settings' one error (galaxia/agents/settings/errors.py).
ConfigError = agent_settings.ConfigError


def template() -> str:
    """The [cli] section as ag writes it: its own, then each harness Lighthouse has, its class's defaults written out."""
    from galaxia.agents.execution import harnesses
    from galaxia.agents.execution.harnesses.launching import template_section
    return HEADER + HARNESSES_HEADER + "".join("\n" + template_section(h) for h in harnesses.HARNESSES.values())


def home() -> str:
    """The context manager's home: GALAXIA_HOME, or core/home.py's `own_folder` (under tests, the user's own refused:
    its `refused`)."""
    from galaxia.core import home as homes
    return homes.refused(os.path.abspath(os.path.expanduser(os.environ.get("GALAXIA_HOME")
                                                            or homes.own_folder(".galaxia"))))


def platform_file() -> str:
    """Where the platform serving the home names itself: <home>/run/address.json (galaxia/core/home.py's
    `address_file`), for `lighthouse agents`, `apps`, `ls` and `groups` outside an agent."""
    return os.path.join(home(), "run", "address.json")


def path() -> str:
    return settings_files.config_file(home())


def ensure() -> str:
    """config.toml, made by the context side if there is none (`Home.ensure`), with a [start] section added if it has
    none; its path."""
    p = path()
    if not settings_files.exists(p):
        try:
            context_home().ensure()
        except (OSError, ConfigError):
            pass
    if not agent_settings.cli_written(p):
        try:
            settings_files.append(p, template())
        except OSError:
            pass
    return p


#: The command's own words: no harness may be named one. `gatherers`, `show`, `new` and `model` are `lighthouse config`'s,
#: given at the top for short by the command of before (`run_here`).
HOME_SHORTCUTS = ("gatherers", "show", "new", "model")
RESERVED = ("help", "home", "config", "status", "stop", "agents", "actors", "apps", "ls", "tasks", "groups") + HOME_SHORTCUTS


def load() -> Dict[str, Any]:
    """The settings: {"defaults": [start]'s own (its group as "gatherer", its detach_key), "harnesses": {name: its
    entry}} -- where the file names no harness, the built-in ones with their defaults, as `template` writes them (a
    config.toml whose [start] was written without its [harnesses], as a client's home split from the shared settings
    has: `ensure` adds the template only to a file with neither, and every `lighthouse <harness>` was "no command").

    Raises:
        ConfigError: the file is malformed, names a harness after one of
            ag's own commands (RESERVED), or names a harness's launcher or
            adaptor (launching.py's `check_entry`: its class's, since step 17).
    """
    p = ensure()
    start, harnesses = agent_settings.cli(p)     # ConfigError: not TOML, [cli] not a table, its harnesses not tables
    taken = sorted(set(harnesses) & set(RESERVED))
    if taken:
        raise ConfigError(f"{p}: [harnesses.{taken[0]}]: {', '.join(taken)} is a galaxia command "
                          f"({', '.join(RESERVED)}); name the harness otherwise")
    from galaxia.agents.execution.harnesses.launching import LaunchError, check_entry
    for name, section in harnesses.items():
        try:
            check_entry(name, section.as_dict(), p)  # a launcher or adaptor named, as before step 17: refused here
        except LaunchError as exc:
            raise ConfigError(str(exc)) from None
    entries = {name: section.as_dict() for name, section in harnesses.items()}
    if not entries:                              # (none written: the built-ins, as the agent layer launches them)
        from galaxia.agents.execution import harnesses as built
        entries = {h.name: dict(h.defaults) for h in built.HARNESSES.values()}
    return {"defaults": {**DEFAULTS, "gatherer": start.group, "detach_key": start.detach_key}, "harnesses": entries}


# ---------------------------------------------------------------- the context side's settings: `lighthouse config ...`


def context_home() -> Any:
    """The context side's Home of this home (galaxia/agents/context/building.py)."""
    from galaxia.agents.context.building import home as made
    return made(home())


def context_at() -> Any:
    """The context side's Home of this home, its paths at it while the block runs (building.py's `at`)."""
    from galaxia.agents.context.building import at
    return at(home())


def cmd_list(h: Any) -> int:
    policies, pollers = h.policies(), h.pollers()
    default = h.default_policy()
    print(f"home: {h.root}")
    print("\npolicies:")
    for spec in policies.values():
        mark = "  (default)" if spec.name == default else ""
        print(f"  {spec.name:18s} {spec.origin:34s}{mark}")
        if spec.options:
            print(f"  {'':18s} options: {spec.options}")
    print(f"\ncontext sources:  (a new group's, [groups] context_sources: {', '.join(h.default_pollers()) or '-'})")
    for spec in pollers.values():
        print(f"  {spec.name}")
    problems = h.problems()
    print("\nproblems:" if problems else "\nno problems")
    for line in problems:
        print(f"  {line}")
    return 1 if problems else 0


def log_stats(root: str) -> Dict[str, Any]:
    """What the home's log holds, read without writing to it: its events, when the last was stored, and how many
    distinct values each property has (e.g. its channels); {} with no log yet."""
    from galaxia.core import home as homes
    from galaxia.core.log import schema as log_schema
    db = homes.log_db(root)
    if not os.path.exists(db):
        return {}
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=8)
    try:
        events, last = conn.execute("SELECT count(*), max(inserted_at) FROM events").fetchone()
        values = {name: conn.execute(f"SELECT count(DISTINCT {log_schema.column(name)}) FROM events").fetchone()[0]
                  for name in log_schema.property_names(conn)}
        return {"events": events, "last": last, "properties": values}
    except sqlite3.Error as exc:
        return {"error": str(exc)}
    finally:
        conn.close()


def cmd_groups(h: Any) -> int:
    """Every group of the home, its policy and its context sources; then what the home's log holds (every group's)."""
    from galaxia.agents.settings import context as group_settings
    from galaxia.core import home as homes
    root = os.path.join(h.root, "groups")
    names = sorted(n[:-len(".toml")] for n in os.listdir(root) if n.endswith(".toml")
                   and group_settings.group_is_file(os.path.join(root, n[:-len(".toml")]))) \
        if os.path.isdir(root) else []
    if not names:
        print(f"no groups in {root}")
        return 0
    print(f"groups in {root}:")
    width = max(len(n) for n in names)
    for name in names:
        try:
            cfg = h.group(name, create=False)
            policy, sources = cfg.policy, ", ".join(cfg.pollers) or "-"
        except ConfigError as exc:
            policy, sources = "?", str(exc)
        print(f"  {name:{width}s}  {policy:14s} context sources: {sources}")
    stats, db = log_stats(h.root), homes.log_db(h.root)
    if "error" in stats:
        print(f"the log ({db}): unreadable: {stats['error']}")
    elif not stats:
        print(f"the log ({db}): none yet")
    else:
        seen = ", ".join(f"{n} {c}" for n, c in stats["properties"].items() if c) or "-"
        last = (stats["last"] or "")[:16].replace("T", " ")
        print(f"the log ({db}): {stats['events']} events, last {last or '-'} UTC; distinct {seen}")
    return 0


def cmd_show(h: Any, group: str) -> int:
    from galaxia.core import home as homes
    cfg = h.group(group, create=False)
    print(f"group:    {group}\nconfig:  {cfg.path}\ndatabase: {homes.log_db(h.root)}"
          f"{'' if os.path.exists(homes.context_db(h.root)) else '  (not yet)'}")
    locked = h.locked_policy(group)
    print(f"policy:  {cfg.policy}" + (f"  (read with {locked})" if locked else ""))
    if cfg.options:
        print(f"options: {cfg.options}")
    known = h.pollers()
    print("context sources:")
    for name in cfg.pollers:
        spec = known.get(name)
        print(f"  {name:18s} " + (f"{spec.origin}  args: {spec.args}" if spec else "NOT KNOWN"))
    return 0


def cmd_new(h: Any, group: str, policy: Optional[str], sources: List[str], force: bool, none: bool = False) -> int:
    try:
        print(h.new_group(group, policy, sources, force, none))
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def cmd_model(h: Any, model: Optional[str], api_base: Optional[str], key_env: Optional[str]) -> int:
    """[context.model]: set what is given (a flag left out stays; "" removes it), then show it, and what overrides it
    from the environment."""
    if model is not None and not model.strip():
        print("the model cannot be empty: name one, e.g. gemini/gemini-3.8-flash", file=sys.stderr)
        return 1
    if (model, api_base, key_env) != (None, None, None):
        h.set_llm(model, api_base, key_env)
    for line in h.model_said():
        print(line)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    """`lighthouse config <command>` (module doc), in this process, on the home GALAXIA_HOME names."""
    ap = argparse.ArgumentParser(prog="lighthouse config")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("path")
    sub.add_parser("list")
    sub.add_parser("groups", aliases=["gatherers"])
    show = sub.add_parser("show")
    show.add_argument("group")
    new = sub.add_parser("new")
    new.add_argument("group")
    new.add_argument("--policy")
    new.add_argument("--poller", action="append", default=[])          # (a context source's name: the word of before)
    new.add_argument("--no-pollers", action="store_true")
    new.add_argument("--force", action="store_true")
    mod = sub.add_parser("model")
    mod.add_argument("model", nargs="?")
    mod.add_argument("--api-base", help='send every call to this server ("": the provider\'s own API)')
    mod.add_argument("--key-env", help='read the key from this variable ("": the provider\'s own)')
    a = ap.parse_args(argv)
    with context_at() as h:
        try:
            if a.cmd == "path":
                h.ensure()
                print(h.root)
                return 0
            if a.cmd == "list":
                return cmd_list(h)
            if a.cmd in ("groups", "gatherers"):
                return cmd_groups(h)
            if a.cmd == "show":
                return cmd_show(h, a.group)
            if a.cmd == "model":
                return cmd_model(h, a.model, a.api_base, a.key_env)
            return cmd_new(h, a.group, a.policy, a.poller, a.force, a.no_pollers)
        except ConfigError as exc:
            print(exc, file=sys.stderr)
            return 1
