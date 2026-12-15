"""A client (DESIGN.md, "Step 32", 32.1): a Lighthouse folder with no home in it, for one server. Its processes:
- its supervisor;
- its machines service, with one machine listed -- its server's, reached by the user's own login -- and lent to the
  home there from the start (servers.py's JOINED and LENDING);
- the window onto that home's page (27.2).
Its folder is laid out as a home's (run/, logs/, machines.json, servers.json, windows/<server>/), with nothing else of
a home started: no log, agent or context service, no platform, no databases. Clients live in ~/.galaxia-clients/
<server>/ (GALAXIA_CLIENTS, else there), each marked by its client.json: {server, as, started, endpoints, commit} --
`commit` the one of its checkout its processes started from. `lighthouse client` (galaxia/cli/client.py) starts, stops
and restarts one; the desktop app finds them here. Standard library and galaxia.core alone.

    root()                        where clients live
    folder_of(server, root)       a client's folder
    mark(folder) / put_mark(...)  its client.json read (None: not a client), written; mark_commit(...): its commit
    clients(root)                 each client here: {server, as, folder, started, running, page}
    page_of(folder, server)       its window's address -- the client's page -- or None
    there_of(as_name)             its Lighthouse folder on its server's machine, where none is said: one of its own
                                  (~/.galaxia-node-<as>), not a home's machines' (~/.galaxia-node), which a home on this
                                  machine reaching the same server may use
    WINDOW_JOB / window(...)      the window onto the server's page, started by the client's supervisor as the
                                  platform's machines/windows.ts starts one from a home: the same window.json, the
                                  same job (window-<server>), the same spec
    ENDPOINTS_JOB / endpoints(...)
                                  (32.2a) the server's services at endpoints here (galaxia/core/machines/endpoints.py),
                                  a process of the client's supervisor that may connect -- on unless the user said
                                  off (`--no-endpoints`, kept in its mark: `carries`), the link trusted (32.3c2)
    held(folder) / a_home(folder) (step 34) what Lighthouse folder `folder` is already, in words -- a home (whole, or split:
                                  step 42), a home's data folder (its server's), a client, a node -- or None: none;
                                  a_home: a home's folders alone
    checkout_of(folder)           (32.2c) the checkout its supervisor runs from (its pid file's script), or None
    stale(folder, repo, target, parts)
                                  (32.2c) what an update of checkout `repo` to `target` restarts in it, by the same map
                                  of parts as a home's services (core/restarts.py): the machines service and the
                                  endpoints where their code changed, the window whatever changed (as the platform),
                                  the whole client where the supervisor's own code did -- or its commit is not known.
                                  `lighthouse client restart` does it; `lighthouse update` runs that after the home's restart
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from galaxia.core import home as homes

ENV = "GALAXIA_CLIENTS"
MARK = "client.json"
WINDOWS = "windows"             # as a home keeps its windows (platform/src/machines/windows.ts's WINDOWS)
WINDOW_WAIT = 30.0              # seconds a window has to say its address once started (windows.ts's START_WAIT)
#: the platform's bundle, which a window runs (`--window <folder>`)
PLATFORM = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "platform",
                        "dist", "platform.mjs")


#: The client's own command, a script of each name beside its PYTHON_SCRIPT (`write_python`): Lighthouse's, and its name
#: before the rename, which agents started before it were told.
COMMANDS = ("lighthouse", "galaxia")


def root() -> str:
    """(under tests, the user's own refused: home.py's `refused`)"""
    return homes.refused(os.path.abspath(os.path.expanduser(os.environ.get(ENV)
                                                            or homes.own_folder(".galaxia-clients"))))


def folder_of(server: str, under: Optional[str] = None) -> str:
    return os.path.join(under or root(), server)


def a_home(folder: str) -> Optional[str]:
    """(step 34; 42) Which of a Lighthouse home's folders `folder` is, in words: a home -- its databases in it, or, split, its
    data.json naming its server's folder -- or a home's data folder (its server's: role.json, the databases in it);
    None: neither."""
    if homes.is_server(folder):
        return "a Lighthouse home's data folder (its server's)"
    if homes.is_instance(folder) or os.path.isfile(os.path.join(folder, "galaxia.db")) \
            or os.path.isfile(os.path.join(folder, "log.db")):
        return "a Lighthouse home"
    return None


def held(folder: str) -> Optional[str]:
    """(step 34) What Lighthouse folder `folder` holds already, in words (a home or its data folder, a client, a node);
    None: none."""
    what = a_home(folder)
    if what:
        return what
    marked = mark(folder)
    if marked is not None:
        return f"the client of {marked.get('server')}"
    if os.path.isdir(os.path.join(folder, "bundle")) or os.path.exists(os.path.join(folder, "run", "supervisor.sock")):
        return "a Lighthouse node (a backend-only client of a server)"
    return None


def placed(server: str, folder: str, under: Optional[str] = None) -> str:
    """(step 34) The client of `server` in folder `folder` (`lighthouse client connect --folder`): that folder made, and
    linked as its folder under the clients' root (root()/<server>), where every `lighthouse client` command finds it ->
    that link. ValueError, saying why: the folder holds another Lighthouse (a home, another server's client, a node), or a
    client of `server` is here already elsewhere."""
    real = os.path.abspath(os.path.expanduser(folder))
    link = folder_of(server, under)
    if os.path.lexists(link):
        if os.path.realpath(link) == os.path.realpath(real):
            return link
        raise ValueError(f"a client of {server} is here already, in {os.path.realpath(link)}: "
                         f"`lighthouse client stop {server}` first, or connect it there")
    what = held(real)
    if what and (mark(real) or {}).get("server") != server:
        raise ValueError(f"{real} holds {what} already: name an empty folder, or a new one")
    os.makedirs(real, mode=0o700, exist_ok=True)
    if os.path.realpath(link) != os.path.realpath(real):
        os.makedirs(os.path.dirname(link), exist_ok=True)
        os.symlink(real, link)
    return link


def there_of(as_name: str) -> str:
    return f"~/.galaxia-node-{as_name}"


def mark(folder: str) -> Optional[Dict[str, Any]]:
    try:
        with open(os.path.join(folder, MARK), encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) and got.get("server") else None


def put_mark(folder: str, server: str, as_name: str, endpoints: bool = True,
             commit: Optional[str] = None, endpoints_said: bool = False) -> Dict[str, Any]:
    """Its client.json written: {server, as, started, endpoints, endpoints_said, commit} -- `commit` the one its
    processes started from (left out: not known, as a client's from before it was kept); `endpoints_said`: whether
    the user chose `endpoints` (--endpoints, --no-endpoints), kept from then on, rather than taking the default."""
    made = {"server": server, "as": as_name, "started": time.time(), "endpoints": bool(endpoints),
            **({"endpoints_said": True} if endpoints_said else {}), **({"commit": commit} if commit else {})}
    return _write_mark(folder, made)


def _write_mark(folder: str, made: Dict[str, Any]) -> Dict[str, Any]:
    path = os.path.join(folder, MARK)
    with open(path + ".new", "w", encoding="utf-8") as fh:
        json.dump(made, fh, indent=1)
    os.replace(path + ".new", path)
    return made


def mark_commit(folder: str, commit: Optional[str]) -> None:
    """Its mark's `commit` set (None: left out -- not known), the rest kept."""
    got = mark(folder)
    if got is None:
        return
    got.pop("commit", None)
    if commit:
        got["commit"] = commit
    _write_mark(folder, got)


def window_folder(folder: str, server: str) -> str:
    return os.path.join(folder, WINDOWS, server)


def node_folder(folder: str, server: str) -> str:
    """(32.1) Where its server places things on this client (core/machines/servers.py's `lend`): its node folder."""
    return os.path.join(window_folder(folder, server), "node")


#: (32.3c2) The script, in a client's node folder, that runs this client's own Python with its own checkout first on
#: its path: what its server starts an agent's run there by (an agent's launch and its relay need the whole agent
#: layer, which the SDK copied beside a placed app's backend is not)
PYTHON_SCRIPT = os.path.join("run", "bin", "galaxia-python")
#: what of the agent layer a run there imports that the standard library has not (pyproject.toml's dependencies a run's
#: launch and relay use)
AGENT_NEEDS = ("aiohttp", "tiktoken")
#: what of the user's environment at connect the script gives what it runs: a run there finds its harness on the user's
#: PATH, its login in the user's HOME (the supervisor that runs it there gives a process its environment whole, and its
#: server does not know this machine's)
USER_ENV = ("HOME", "PATH", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR")


def write_python(folder: str, server: str, python: Optional[str] = None, checkout: Optional[str] = None,
                 env: Optional[Dict[str, str]] = None) -> str:
    """(32.3c2) <node>/run/bin/galaxia-python written (0700), anew at each connect: this client's Python (`python`,
    this process's) with its checkout (`checkout`, this one) first on its path, nothing of the caller's PYTHONPATH, and
    the user's USER_ENV as `env` (this process's) has it -> its path. Beside it, `lighthouse` and `galaxia` (COMMANDS,
    0755): this client's own command, which a run here finds first on its PATH (its `lighthouse agents`, on its node
    folder: the carried agent service)."""
    path = os.path.join(node_folder(folder, server), PYTHON_SCRIPT)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    given = os.environ if env is None else env
    exported = "".join(f"export {k}={shlex.quote(given[k])}\n" for k in USER_ENV if given.get(k))
    text = ("#!/bin/sh\n# Written by `lighthouse client connect` (DESIGN.md, 32.3c2): this client's own Lighthouse, for what its "
            "server runs here.\n" + exported +
            f"PYTHONPATH={shlex.quote(checkout or CHECKOUT)} exec {shlex.quote(python or sys.executable)} \"$@\"\n")
    command = ("#!/bin/sh\n# Written by `lighthouse client connect` (DESIGN.md, 32.3c2): `{name}` for the agents its server runs "
               "here, first on their PATH.\n"
               f"PYTHONPATH={shlex.quote(checkout or CHECKOUT)} exec {shlex.quote(python or sys.executable)} -P -m galaxia.cli "
               "\"$@\"\n")
    commands = tuple((os.path.join(os.path.dirname(path), name), command.replace("{name}", name), 0o755)
                     for name in COMMANDS)
    for at, said, mode in ((path, text, 0o700), *commands):
        with open(at + ".new", "w", encoding="utf-8") as fh:
            fh.write(said)
        os.chmod(at + ".new", mode)
        os.replace(at + ".new", at)
    return path


def agent_layer_missing(python: Optional[str] = None) -> Optional[str]:
    """(32.3c2) Why an agent's run can't run on this client -- what of the agent layer its Python (`python`, this
    process's) can't import -- or None: it can."""
    probe = ("import importlib.util, sys; "
             "sys.stdout.write(' '.join(m for m in sys.argv[1:] if not importlib.util.find_spec(m)))")
    try:
        got = subprocess.run([python or sys.executable, "-c", probe, *AGENT_NEEDS], capture_output=True, text=True,
                             timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"its Python ({python or sys.executable}) does not run: {exc}"
    missing = got.stdout.split()
    if got.returncode != 0 or missing:
        return (f"its Python ({python or sys.executable}) lacks {', '.join(missing) or 'what the agent layer needs'}: "
                f"install Lighthouse's dependencies in this checkout ({CHECKOUT}: `pip install -e .`)")
    return None


def page_of(folder: str, server: str) -> Optional[str]:
    """Its window's address, as the window said it (its folder's run/address.json), if its process runs."""
    try:
        with open(os.path.join(window_folder(folder, server), "run", "address.json"), encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return None
    url = got.get("url") if isinstance(got, dict) else None
    return url if isinstance(url, str) and url.startswith("http") else None


def clients(under: Optional[str] = None) -> List[Dict[str, Any]]:
    """Each client here, by its server's name: its mark, its folder, whether its supervisor runs, and its page."""
    from galaxia.core.clients import supervisor as sv
    base = under or root()
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return []
    out = []
    for name in names:
        folder = os.path.join(base, name)
        got = mark(folder)
        if got is None:
            continue
        running = sv.running(folder) is not None
        out.append({"server": got["server"], "as": got.get("as"), "folder": folder, "started": got.get("started"),
                    "running": running, "page": page_of(folder, got["server"]) if running else None})
    return out


# -- its window onto the server's page

WINDOW_JOB = "window-{}"


def node() -> Optional[str]:
    return shutil.which("node")


def window(folder: str, server: str, port: int, command: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """The supervisor spec of the window onto `server`'s page at `port` there, its folder made and told what it is
    (window.json: {machine, port, socket, as}, the socket its link's on this client: windows.ts's Spec; `as`, this
    client's name on its server, from its mark: where a file of a backend here is served by this window, 32.4b).
    `command`: what runs the platform (node and its bundle, by default)."""
    at = window_folder(folder, server)
    os.makedirs(os.path.join(at, "run"), mode=0o700, exist_ok=True)
    named = str((mark(folder) or {}).get("as") or "")
    spec = {"machine": server, "port": int(port), "socket": homes.machine_socket(folder, server),
            **({"as": named} if named else {})}
    with open(os.path.join(at, "window.json"), "w", encoding="utf-8") as fh:
        json.dump(spec, fh)
    try:
        os.remove(os.path.join(at, "run", "address.json"))
    except FileNotFoundError:
        pass
    argv = list(command or [node() or "node", "--disable-warning=ExperimentalWarning", PLATFORM])
    return {"name": WINDOW_JOB.format(server), "argv": [*argv, "--window", at],
            "env": {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": os.path.expanduser("~")},
            "cwd": at, "output": "log", "log": os.path.join(at, "window.log"), "restart": "always",
            "client": True, "connect": True, "labels": {"kind": "window", "machine": server}}


ENDPOINTS_JOB = "endpoints-{}"
#: the checkout this Lighthouse runs from: what the endpoints process imports
CHECKOUT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def carries(had: Optional[Dict[str, Any]], asked: Optional[bool]) -> Tuple[bool, bool]:
    """(32.3c2) Whether a client serves its server's services at endpoints -> (it does, the user chose it): `asked`
    where given (--endpoints, --no-endpoints), kept as chosen; else what its mark kept where the user chose it once;
    else on -- the default since the user had the link trusted (DESIGN.md, 32.3c2). A mark from before says off only
    because that was the default then, so it is on now unless the user said off."""
    if asked is not None:
        return bool(asked), True
    if had and had.get("endpoints_said"):
        return bool(had.get("endpoints")), True
    return True, False


def endpoints(folder: str, server: str) -> Dict[str, Any]:
    """(32.2a) The supervisor spec of the process serving `server`'s services at endpoints on this client
    (galaxia/core/machines/endpoints.py): a client of the client's supervisor that may connect, as the window is."""
    return {"name": ENDPOINTS_JOB.format(server),
            "argv": [sys.executable, "-m", "galaxia.core.machines.endpoints", folder, server,
                     homes.machine_socket(folder, server)],
            "env": {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": os.path.expanduser("~"),
                    "PYTHONPATH": CHECKOUT,
                    **({"TMPDIR": os.environ["TMPDIR"]} if os.environ.get("TMPDIR") else {})},
            "cwd": folder, "output": "log", "log": os.path.join(homes.logs(folder), "endpoints.log"),
            "restart": "always", "client": True, "connect": True, "labels": {"kind": "endpoints", "machine": server}}


def wait_page(folder: str, server: str, wait: float = WINDOW_WAIT) -> Optional[str]:
    end = time.time() + wait
    while time.time() < end:
        got = page_of(folder, server)
        if got:
            return got
        time.sleep(0.1)
    return page_of(folder, server)


# -- what an update restarts in it (DESIGN.md "Step 32", 32.2c)

#: where a supervisor's script is in its checkout: its pid file names the script it runs
SUPERVISOR_SCRIPT = os.path.join("galaxia", "core", "supervisor", "supervisor.py")


def checkout_of(folder: str) -> Optional[str]:
    """The checkout the client's supervisor runs from -- its pid file names its script, <checkout>/galaxia/core/
    supervisor/supervisor.py -- or None: no supervisor runs there."""
    from galaxia.core.clients import supervisor as sv
    if sv.running(folder) is None:
        return None
    try:
        with open(homes.supervisor_pid(folder), encoding="utf-8") as fh:
            script = json.load(fh).get("script")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(script, str) or not script.endswith(SUPERVISOR_SCRIPT):
        return None
    return os.path.realpath(script[:-len(SUPERVISOR_SCRIPT)])


#: (32.3c2) in a copy of Lighthouse that is no git checkout -- one `lighthouse machines serve` made on a server
#: (core/machines/servers.py, copying.py's `extra`) -- the commit it was copied from
COMMIT_FILE = ".galaxia-commit"


def order_of(repo: str, ours: str, theirs: str) -> Optional[str]:
    """(step 34) How commit `ours` stands to `theirs` in checkout `repo`'s history: "newer" (theirs comes before it),
    "older" (it comes before theirs), "apart" (neither before the other); None: not known there -- a commit the
    checkout hasn't got (not fetched yet), or no git."""
    def before(a: str, b: str) -> Optional[bool]:
        try:
            done = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", a, b], capture_output=True,
                                  text=True, stdin=subprocess.DEVNULL, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return True if done.returncode == 0 else False if done.returncode == 1 else None
    theirs_first = before(theirs, ours)
    if theirs_first:
        return "newer"
    ours_first = before(ours, theirs)
    if ours_first:
        return "older"
    return "apart" if theirs_first is False and ours_first is False else None


def commit_of(repo: str) -> Optional[str]:
    """The commit checkout `repo` is at -- or, a copy of one (no git there), the commit it was copied from (its
    COMMIT_FILE); None: neither known."""
    try:
        done = subprocess.run(["git", "-C", repo, "rev-parse", "-q", "--verify", "HEAD^{commit}"],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        done = None
    if done is not None and done.returncode == 0 and done.stdout.strip():
        return done.stdout.strip()
    try:
        with open(os.path.join(repo, COMMIT_FILE), encoding="utf-8") as fh:
            said = fh.read().strip()
    except OSError:
        return None
    return said if re.fullmatch(r"[0-9a-f]{7,64}", said) else None


def _changed(repo: str, frm: str, to: str) -> Optional[List[str]]:
    """The files that differ between commits `frm` and `to` of `repo`; None: `frm` is no commit there."""
    done = subprocess.run(["git", "-C", repo, "diff", "--name-only", "-z", "--no-renames", frm, to, "--"],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return sorted(f for f in done.stdout.split("\0") if f) if done.returncode == 0 else None


def runs_as(name: str) -> Optional[str]:
    """What process `name` of a client's supervisor runs, for what an update restarts: the home's service whose parts
    its code is (core/restarts.py's SERVICES) -- the machines service's, and the endpoints process's, which is in its
    part -- or "web": the window runs the platform's bundle, which an update builds again whatever changes. None: a
    process of none of these (a log service `lighthouse restart` started there), left alone."""
    if name == "machines" or name.startswith(ENDPOINTS_JOB.format("")):
        return "machines"
    if name.startswith(WINDOW_JOB.format("")):
        return "web"
    return None


def _order(name: str) -> int:
    """The order a client's processes start again in: the machines service first -- its link, which the others
    connect through -- then the endpoints, then the window."""
    return 0 if name == "machines" else 1 if name.startswith(ENDPOINTS_JOB.format("")) else 2


def in_order(names: List[str]) -> List[str]:
    """`names`, a client's processes, in the order they start again (`_order`)."""
    return sorted(names, key=lambda n: (_order(n), n))


def stale(folder: str, repo: str, target: str, parts: Any) -> Optional[Dict[str, Any]]:
    """What checkout `repo` at commit `target` restarts in the client in `folder` (`parts`: the map of parts at
    `target`, core/restarts.py's Parts, or None) -- None where nothing: no supervisor runs there, it runs from another
    checkout, its processes run `target` already, or what changed is in none of them -- else {server, as, folder,
    restarts [its processes, in the order they start again], full (a file of the supervisor's own code that changed,
    or why its commit is not known: its supervisor started again too, and every process with it; "": not), why (a file
    that makes it), closes (what that closes, in plain words)}. A client whose commit is not kept (connected before
    it was) is started again whole. Never left, nor taken back: its server lists this machine throughout."""
    from galaxia.core import restarts as R
    from galaxia.core.clients import supervisor as sv
    got = mark(folder)
    if got is None or checkout_of(folder) != os.path.realpath(repo):
        return None
    commit = got.get("commit")
    if commit == target:
        return None
    files = _changed(repo, commit, target) if commit else None
    owner = sv.connect(folder)
    try:
        names = in_order([p["name"] for p in owner.list() if runs_as(p["name"])])
    finally:
        owner.close()
    if files is None:
        full = (f"the commit it runs ({commit[:8]}) is not in {repo}" if commit else
                "the commit it runs is not known: it was connected before that was kept")
        why, restarting = full, names
    elif not files:
        return None
    else:
        r = R.restarts(files, parts)
        full = r["full"]
        restarting = [n for n in names if full or runs_as(n) == "web" or runs_as(n) in r["services"]]
        why = full or r["why"].get("machines") or files[0]
    if not restarting:
        return None
    server = str(got["server"])
    return {"server": server, "as": got.get("as"), "folder": folder, "restarts": restarting, "full": full,
            "why": why, "closes": closes(server, restarting, bool(full))}


def closes(server: str, restarting: List[str], full: bool) -> str:
    """What restarting a client's processes closes, in plain words."""
    said = []
    if full:
        said.append("its supervisor starts again")
    if any(runs_as(n) == "web" for n in restarting):
        said.append(f"its window onto {server}'s page reloads")
    if full or "machines" in restarting:
        said.append(f"its link to {server} reconnects in a few seconds")
    text = ", ".join(said[:-1]) + (" and " if len(said) > 1 else "") + said[-1] if said else "nothing"
    return (text[0].upper() + text[1:] + f". {server} keeps listing this machine, and what it runs here keeps "
            "running.")


__all__ = ["root", "folder_of", "there_of", "mark", "put_mark", "mark_commit", "clients", "page_of", "window",
           "wait_page", "window_folder", "WINDOW_JOB", "MARK", "ENV", "endpoints", "ENDPOINTS_JOB", "checkout_of",
           "commit_of", "COMMIT_FILE", "runs_as", "in_order", "stale", "closes"]
