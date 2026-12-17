"""ag's command line; see the package's docstring (`ag --help`)."""

import os
import re
import shlex
import shutil
import subprocess
import sys
from typing import Dict, List, Optional

from lighthouse.agents.execution.harnesses import launching, registry
from lighthouse.core import home as homes
from lighthouse.agents.execution.harnesses.launching import LaunchError, Run

from . import __doc__ as USAGE
from . import config, usage

GROUP_NAME = re.compile(r"^[A-Za-z0-9._-]+$")
#: `--gatherer .` (or `[start] group = "."`): no shared group, one per harness session, named as the harness names it.
PER_SESSION = "."


class AgError(Exception):
    pass


def say(msg: str) -> None:
    print(f"lighthouse: {msg}", file=sys.stderr)


def parse(argv: List[str]):
    """ag's own options, then the command and everything after it."""
    opts = {"gatherer": None, "policy": None, "pollers": [], "no_pollers": False, "dry_run": False, "quiet": False,
            "channel": None}
    i = 0
    while i < len(argv):
        a = argv[i]
        name, eq, value = a.partition("=")
        if name in ("--group", "--policy", "--poller", "--channel"):
            if not eq:
                if i + 1 >= len(argv):
                    raise AgError(f"{name} takes a value")
                value, i = argv[i + 1], i + 1
            if name == "--poller":
                opts["pollers"].append(value)
            else:
                opts["gatherer" if name == "--group" else name[2:]] = value     # --group: a group is a group
        elif a == "--no-pollers":
            opts["no_pollers"] = True
        elif a == "--dry-run":
            opts["dry_run"] = True
        elif a == "--quiet":
            opts["quiet"] = True
        elif a in ("-h", "--help"):
            return opts, "help", []
        elif a.startswith("-"):
            raise AgError(f"unknown option {a} (lighthouse's options come before the harness; `lighthouse --help`)")
        else:
            return opts, a, argv[i + 1:]
        i += 1
    return opts, "help", []


def prepare_group(group: str, policy: Optional[str], pollers: List[str], none: bool = False,
                  quiet: bool = False) -> None:
    """Make the named group with this policy and context sources (`pollers`; `none`: none), or check the one there is
    (`quiet`: without saying it was made)."""
    with config.context_at() as h:
        try:
            cfg = h.group(group, create=False)
        except config.ConfigError:
            try:
                made = h.new_group(group, policy, pollers, False, none)
            except config.ConfigError as exc:
                raise AgError(str(exc).strip()) from None
            if not quiet:
                say(f"made group {group}: {made}")
            return
    has, config_path, has_pollers = cfg.policy, cfg.path, [str(p) for p in cfg.pollers]
    if policy and policy != has:
        raise AgError(f"group {group} exists with policy {has}; name a new group for {policy}")
    if (pollers or none) and sorted([] if none else pollers) != sorted(has_pollers):
        raise AgError(f"group {group} exists with context sources {', '.join(has_pollers) or '-'}; "
                      f"edit {config_path} to change them")


def launch(harness: str, args: List[str], opts, settings) -> int:
    """Run the harness through the one launch path (lighthouse/agents/execution/harnesses/launching.py) -- its class, its settings,
    the policy known to take what its adaptor and pollers output, its own launch, its session claimed for this process
    -- then exec it: this process becomes the harness."""
    group = opts["gatherer"] or settings["defaults"].get("gatherer") or config.DEFAULT_GROUP
    group = None if group == PER_SESSION else group
    if group and not GROUP_NAME.match(group):
        raise AgError(f"a group's name may hold letters, digits, '.', '_' and '-' only: {group}")
    if opts["no_pollers"] and opts["pollers"]:
        raise AgError("--no-pollers and --poller: one or the other")
    if (opts["policy"] or opts["pollers"] or opts["no_pollers"]) and not group:
        raise AgError("--policy, --poller and --no-pollers make a named group, not one per session (--group .)")
    dry = opts["dry_run"]
    if group and (opts["policy"] or opts["pollers"] or opts["no_pollers"]) and not dry:
        prepare_group(group, opts["policy"], opts["pollers"], opts["no_pollers"], opts["quiet"])
    run = Run(args, [], dict(os.environ), group, os.getcwd(), dry, channel=opts["channel"],
              pid=None if dry else os.getpid())                  # the harness, once exec'd, runs as this process
    try:
        out = launching.launch(harness, run, config.home(), settings["harnesses"][harness], policy=opts["policy"],
                               pollers=opts["pollers"], no_pollers=opts["no_pollers"], token=True)
    except LaunchError as exc:
        raise AgError(str(exc)) from exc
    for warning in out.warnings:             # its warnings and problems print either way
        say(warning)
    if not opts["quiet"]:                    # what was set up
        for note in out.notes:
            say(note)
        if group:
            say(f"group {group}")
    if dry:
        changed = {k: v for k, v in out.env.items() if os.environ.get(k) != v}
        print(" ".join([*(f"{k}={shlex.quote(v)}" for k, v in sorted(changed.items())), *map(shlex.quote, out.argv)]))
        return 0
    program = shutil.which(out.argv[0], path=out.env.get("PATH"))
    if not program:
        raise AgError(f"no {out.argv[0]} to run; install {harness} or set [harnesses.{harness}] command "
                      f"in {config.path()}")
    if os.name == "nt":
        return run_child([program, *out.argv[1:]], out.env)
    os.execvpe(out.argv[0], out.argv, out.env)
    return 127  # not reached


def run_child(argv: List[str], env: Dict[str, str]) -> int:
    """Windows has no exec: os.execvpe there starts the harness as a new process and ends this one, so the shell takes
    its prompt back and the harness runs with no console. Instead ag runs it as a child, by the path `shutil.which`
    found (a harness npm installed is a .cmd, which a bare name cannot start), and waits: ag's pid, which `claim`
    recorded, runs exactly as long as the harness. Ctrl-C reaches the harness itself, which shares the console; ag
    keeps waiting for it to end."""
    child = subprocess.Popen(argv, env=env)
    while True:
        try:
            return child.wait()
        except KeyboardInterrupt:
            continue


def show_config(settings) -> int:
    print(f"home:       {config.home()}")
    print(f"config:     {config.path()}  ([start], [harnesses]: the command's; [context], [groups]: `lighthouse config list`)")
    group = settings["defaults"].get("gatherer") or config.DEFAULT_GROUP
    print(f"group:      {'(one per harness session)' if group == PER_SESSION else group}")
    for harness, entry in settings["harnesses"].items():
        print(f"\n[harnesses.{harness}]")
        for line in launching.describe(harness, config.home(), entry):
            print(f"  {line}")
    return 0


def each_harness(settings):
    """(name, its class, its settings) of each harness config.toml has; a problem said and that one left out."""
    for name, entry in settings["harnesses"].items():
        try:
            h = registry.instance(name, entry, config.home())
            yield name, h, launching.settings(h, entry, name, config.path())
        except LaunchError as exc:
            say(f"{name}: {exc}")


def status(settings) -> int:
    """What each harness's launch keeps running (its hook servers)."""
    lines = [f"{name}: {line}" for name, h, section in each_harness(settings)
             for line in h.status(section, config.home())]
    print("\n".join(lines) or "nothing Lighthouse started is running")
    return 0


def stop(settings, args: List[str]) -> int:
    """`ag stop [--force]`: the hook servers each harness's launch started, stopped. A session that calls its model
    through one has its calls refused until a harness is started again (which starts the server again), so the server
    the shell this runs in calls through -- an agent's own -- is not stopped without --force: it would cut that
    session off mid-turn, with nothing to tell ag its turn ended."""
    if any(a != "--force" for a in args):
        raise AgError(f"stop takes only --force, not {' '.join(a for a in args if a != '--force')}")
    found = list(each_harness(settings))
    if "--force" not in args:
        own = calling_through([url for _, h, section in found for url in h.serving(section, config.home())])
        if own:
            raise AgError(f"not stopped: this shell runs in a session that calls its model through {', '.join(own)}, "
                          "which stop would stop, cutting that session off mid-turn (its calls refused until a "
                          "harness is started again). Stop from a terminal outside it, or with --force.")
    lines = [f"{name}: {line}" for name, h, section in found for line in h.stop(section, config.home())]
    print("\n".join(lines) or "nothing Lighthouse started is running")
    return 0


def calling_through(urls: List[str], env: Optional[Dict[str, str]] = None,
                    commands: Optional[List[str]] = None) -> List[str]:
    """Those of `urls` (a server's "http://127.0.0.1:<port>") that the harness session this process runs in calls its
    model through, as its launcher pointed it there: in its environment (`env`: a base URL the harness reads) or on
    the command line of this process or one it runs under (`commands`: an option the harness was started with)."""
    said = [*(os.environ if env is None else env).values(), *(running_under() if commands is None else commands)]
    return [url for url in urls if any(re.search(re.escape(url) + r"(?![0-9])", text) for text in said)]


def running_under(most: int = 64) -> List[str]:
    """The command lines of this process and of each it runs under, nearest first, as `ps` gives them ([] where there
    is no `ps`)."""
    out, pid = [], os.getpid()
    while pid > 1 and len(out) < most:
        try:
            got = subprocess.run(["ps", "-o", "ppid=", "-o", "command=", "-p", str(pid)], capture_output=True,
                                 text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            break
        parent, _, command = got.partition(" ")
        if not parent.isdigit():
            break
        out.append(command.strip())
        pid = int(parent)
    return out


def run_here(argv: Optional[List[str]] = None) -> int:
    """ag's own command before step 21, in this process: a harness run in this terminal, with the context manager set
    up in it (its launch's own `exec`), and its settings, status and stop -- what `lighthouse config` shows, and what the
    tests run a harness's launch through. `lighthouse` itself is `main`."""
    argv = sys.argv[1:] if argv is None else argv
    try:
        if not argv:                                                    # `ag` alone: what it does
            print(usage.help_text(USAGE))
            return 0
        opts, cmd, rest = parse(argv)
        if cmd == "help":
            print(usage.help_text(USAGE))
            return 0
        if cmd == "home":
            return config.main(rest)
        if cmd in config.HOME_SHORTCUTS:
            return config.main([cmd, *rest])                            # `gatherers` is `config gatherers`
        settings = config.load()
        if cmd in settings["harnesses"]:
            return launch(cmd, rest, opts, settings)
        if cmd == "config":
            return show_config(settings)
        if cmd == "status":
            return status(settings)
        if cmd == "stop":
            return stop(settings, rest)
        if cmd in ("agents", "actors"):              # (`actors`: the command's name before the rename)
            from . import actors
            return actors.main(rest)
        if cmd == "apps":
            from . import apps
            return apps.main(rest)
        if cmd in ("ls", "tasks"):
            from . import apps
            return apps.ls_main(rest)
        if cmd == "groups":
            from . import groups
            return groups.main(rest)
        raise AgError(f"no command {cmd!r}: one of {', '.join(settings['harnesses'])} (the harnesses in "
                      f"{config.path()}), or {', '.join(c for c in config.RESERVED if c != 'help')}")
    except (AgError, config.ConfigError) as exc:
        say(str(exc))
        return 1


# ---------------------------------------------------------------- `lighthouse`, the one command

PLATFORM_COMMANDS = ("start", "stop", "restart", "status", "home")
CLIENT_COMMANDS = ("agents", "actors", "apps", "ls", "tasks", "groups")


def _platform_env() -> None:
    """LIGHTHOUSE_PLATFORM: an agent's own (its platform's), else the platform serving this home as its run/address.json
    names it (lighthouse/core/home.py's `platform_running`)."""
    if os.environ.get("LIGHTHOUSE_PLATFORM"):
        return
    from lighthouse.core import home as homes
    said = homes.platform_running(config.home())
    if said:
        os.environ["LIGHTHOUSE_PLATFORM"] = said["url"]


def main(argv: Optional[List[str]] = None) -> int:
    """`lighthouse` (lighthouse/cli/__init__.py's doc): the platform's commands (platform.py), its clients' (agents, apps,
    tasks, groups), the settings (config), the other machines (machines.py), a split home's server (server.py), and a
    harness's agent started and attached to this terminal (attach.py)."""
    from . import platform
    argv = list(sys.argv[1:] if argv is None else argv)
    home, rest, wrong = platform._home_first(argv)
    if wrong:
        return platform._error(wrong)
    if rest[:1] == ["migrate-galaxia"]:                     # (before any home is read: the folders it moves)
        from . import migrate_galaxia
        return migrate_galaxia.main(rest[1:])
    if rest and rest[0] not in ("-h", "--help", "help"):     # (under tests, the user's own home refused before any
        try:                                                  # command reads or reaches it: core/home.py's `refused`)
            homes.refused(os.path.abspath(os.path.expanduser(home)) if home else homes.lighthouse_home())
        except homes.UsersHome as exc:
            print(f"lighthouse: {exc}", file=sys.stderr)
            return 1
        try:                                                  # (step 42: a split home's data.json said plainly, in
            homes.data(os.path.abspath(os.path.expanduser(home)) if home else homes.lighthouse_home())   # one line,
        except homes.DataUnreadable as exc:                   # before any command -- restart, status -- trips on it)
            print(f"lighthouse: {exc}", file=sys.stderr)
            return 1
    if home:
        # `--home DIR` decided here, once, before any command reads a home: for what this process starts and reads
        # LIGHTHOUSE_HOME as it goes, and for the agent layer, whose home core's home.py read as this module was imported
        # -- `lighthouse <harness>` and `lighthouse attach` reach DIR's agent service (where.home()), not the shell's home's
        os.environ["LIGHTHOUSE_HOME"] = os.path.abspath(os.path.expanduser(home))
        platform._point(home)
    at = _command_at(rest)
    first = rest[at] if at is not None else None
    if not rest or rest[0] in ("-h", "--help", "help"):
        print(usage.help_text(USAGE))
        return 0
    if first is None or first in PLATFORM_COMMANDS or rest[0].startswith("--") and first in ("start",):
        return platform.main(argv)
    if rest[0].startswith("-") and first not in CLIENT_COMMANDS + ("config", "attach", "machines", "client",
                                                                     "update", "server", "relay"):
        opts_end = at
        if all(a in ("--no-open", "--open", "--port") or a.isdigit() for a in rest[:opts_end]) and first not in \
                _harness_names():
            return platform.main(argv)                  # `lighthouse --no-open --port N`: start's options alone
    cmd, args = first, rest[at + 1:] if at is not None else []
    try:
        if cmd in CLIENT_COMMANDS:
            _platform_env()
            if cmd in ("agents", "actors"):          # (`actors`: the command's name before the rename)
                from . import actors
                return actors.main(args)
            if cmd == "groups":
                from . import groups
                return groups.main(args)
            from . import apps
            if cmd in ("ls", "tasks"):
                return apps.ls_main(args)
            if not args:
                args = ["list", "--all"]
            return apps.main(args)
        if cmd == "config":
            if not args:
                return run_here(["config"])
            return config.main(args)
        if cmd == "attach":
            from . import attach
            return attach.main(args)
        if cmd == "machines":
            from . import machines
            return machines.main(args)
        if cmd == "client":
            from . import client
            return client.main(args)
        if cmd == "relay":                               # (here, where the browser is: no home of its own)
            from . import relay
            return relay.main(args)
        if cmd == "update":
            from . import update
            return update.main(args)
        if cmd == "server":
            from . import server
            return server.main(args)
        if cmd in _harness_names():
            opts, _cmd, _rest = parse(rest)              # its options (--group, --channel) before the harness
            from . import attach
            settings = config.load()
            group = opts["gatherer"] or settings["defaults"].get("gatherer") or config.DEFAULT_GROUP
            agent = attach.start(cmd, args, None if group == PER_SESSION else group, os.getcwd())
            print(f"lighthouse: {cmd} started: {agent}, in group {group}", file=sys.stderr)
            return attach.attach(agent, settings["defaults"]["detach_key"])
    except (AgError, config.ConfigError, homes.UsersHome, homes.DataUnreadable) as exc:
        print(f"lighthouse: {exc}", file=sys.stderr)
        return 1
    return platform._error(f"no command {cmd!r} (lighthouse --help)")


#: The options that take a value as the next word (`--group G`), before the command: that word is no command.
VALUED = ("--group", "--policy", "--poller", "--channel", "--port")


def _command_at(rest: List[str]) -> Optional[int]:
    """Where in `rest` the first word is that is neither an option nor an option's value: the command (a harness's
    name, a platform's or a client's command); None for none."""
    skip = False
    for i, a in enumerate(rest):
        if skip:
            skip = False
            continue
        if a.startswith("-"):
            skip = a in VALUED
            continue
        return i
    return None


def _harness_names() -> List[str]:
    try:
        return list(config.load()["harnesses"])
    except Exception:  # noqa: BLE001 - no settings yet: the built-in harnesses
        from lighthouse.agents.execution import harnesses
        return list(harnesses.HARNESSES)
