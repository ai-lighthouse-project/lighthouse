"""What a change of Lighthouse's code restarts in a home that runs it: which of its services run code the changed files
are in, or depend on, and whether the change is the supervisor's own -- a full restart. `lighthouse update` plans an
update of this home with it (lighthouse/cli/update.py), and the machines service an update of a home started on another
machine (lighthouse/core/machines/servers.py: `lighthouse machines serve` again), so the two restart alike. Standard library
and git alone.

    Parts(repo, rev)          the map of parts at `rev` -- tests/selection's own model and parts.toml, read out of git
    parts_at(repo, rev)       -> it, or None where `rev` has none, or one this can't read (then by folder)
    restarts(files, parts)    -> {services: [name, ...] in SERVICES' order, why: {name: a file}, full: a file or ""}
    in_order(names)           -> `names` in the order `lighthouse restart` takes them (ORDER: the platform before the hook
                                 servers)
    ON_SERVER                 what a split home's server runs: on an instance, restarted by the server's supervisor
    changed_since(repo, rev)  -> the files of the folder `repo` that differ from `rev`'s, as a copy of its files carries
                                 them (tracked, changed or not yet committed, and untracked but not ignored); None:
                                 `rev` unknown there

WHAT RESTARTS (`restarts`): the parts each changed file is in, as the map says, against the parts each of the home's
services runs and every part those depend on (SERVICES): the log service, the database service's watch, the machines
service, the agent service, the context service, the hook servers. A change of a contract (AgentAPI's, the machines service's) is a part those
depend on, so both of its sides restart. The platform restarts whenever anything changes (WEB). A change to the
supervisor's own code is a full restart (FULL): every agent ends, and comes back when it is next messaged. A change to
Lighthouse's dependencies (INSTALLED) restarts every Python service. With no map of parts, every Python service restarts
on any change of a Python file of lighthouse/.

A HOME SPLIT (DESIGN.md, step 42): an instance's log service and db-watch (ON_SERVER) are its server's, run by the
server's own supervisor -- `lighthouse restart --log` (or --db-watch) on the instance restarts them there
(lighthouse/cli/supervised.py), the rest on the instance's. A change to the supervisor's code restarts both supervisors:
the instance's as a whole home's (every agent ends), then the server's, which holds no agent (lighthouse/cli/update.py)."""

import importlib.util
import os
import shutil
import subprocess
import tempfile
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

try:
    import tomllib
except ModuleNotFoundError:                                          # (Python 3.10)
    tomllib = None  # type: ignore[assignment]

#: The services a change may restart, in the order `lighthouse restart` takes them (but the platform: ORDER): (its name,
#: what it is, the parts whose code it runs -- a name ending in "*", every part named so -- and what restarting it
#: closes, in plain words).
SERVICES: Tuple[Tuple[str, str, Tuple[str, ...], str], ...] = (
    ("log", "the log service", ("core.log", "core.db"),
     "Events wait while it restarts, and so do the database service's statements (step 38: in its process); a model "
     "call in that moment goes out without context management."),
    ("db-watch", "the database service's watch", ("core.db",),
     "Nothing waits for it: it only asks whether the database service answers."),
    ("router", "the server's router", ("core.router",),
     "Requests between Lighthouse instances wait a moment while it restarts: each instance joins it again by itself."),
    ("server-machines", "the server's machines service", ("core.machines",),
     "The links to the Lighthouse instances on your other machines reconnect: what they ask of the server waits a "
     "moment."),
    ("machines", "the machines service", ("core.machines",),
     "Links to your other machines reconnect; what runs on them keeps running."),
    ("agents", "the agent service", ("agents.service",),
     "Agents keep running; Chat and the Sidebar catch up as it starts again."),
    ("context", "the context service", ("agents.context*",),
     "A model call under way goes out without context management (logged as a gap)."),
    ("hooks", "the hook servers", ("agents.model_calls", "agents.harness*"),
     "A reply streaming at that moment is cut."),
)
WEB = ("web", "the platform", "The page and every panel reload; the platform doesn't answer for a few seconds. "
       "Agents keep running.")
FULL = ("Every agent ends and every terminal closes; each agent comes back when you message it. App backends start "
        "again.")
#: The order `lighthouse restart` takes what it is given (lighthouse/cli/platform.py), and an update lists it in: SERVICES',
#: the platform before the hook servers. A hook server's stop waits for the replies streaming through it (up to its
#: STOP_WAIT, 10 s), and the page -- reloading as the platform starts again -- need not wait with it (2026-12-05: an
#: update's page came back 7 s late, behind two replies still streaming). The new platform works beside the hook
#: servers of before for those seconds: it registers nothing with them, nor they with it, and neither checks the
#: other's version -- an agent's executor routes in a hook server read the agent's registration at each call and
#: reach the platform at its port, whichever platform answers there.
ORDER = ("log", "db-watch", "router", "server-machines", "machines", "agents", "context", "web", "hooks")
#: (step 42) the services a split home's server runs, by a supervisor of its own (lighthouse/cli/server.py): on an
#: instance, restarting one is that supervisor's -- every other service, and each of a whole home's, the home's own
#: (step 43: the router, a split home's server's alone; step 45, R1: its machines service, `server-machines`, while it
#: lists a Lighthouse instance on another machine -- the same code as an instance's `machines`, restarted apart)
ON_SERVER = ("log", "db-watch", "router", "server-machines")


def in_order(names: Iterable[str]) -> List[str]:
    """`names` (SERVICES' and WEB's) in ORDER."""
    given = set(names)
    return [n for n in ORDER if n in given]


SUPERVISOR_PARTS = ("core.supervisor",)
#: without a map of parts: the supervisor's own code
SUPERVISOR_PATHS = ("lighthouse/core/supervisor/", "lighthouse/utils/terminal/")
#: a change to one of these: Lighthouse installed again (pip), and every Python service restarted
INSTALLED = ("pyproject.toml", "setup.py", "requirements.txt")


class PartsError(Exception):
    pass


def _git(repo: str, *args: str) -> str:
    # (never a prompt for a password)
    done = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if done.returncode != 0:
        raise PartsError(f"git {' '.join(args)}: {(done.stderr or done.stdout).strip()}")
    return done.stdout


class Parts:
    """The map of parts at `rev` -- tests/selection's own model and parts.toml, read out of git at `rev` -- each
    changed file's part, and what a part depends on at any depth (its declared deps: every import from one Python part
    into another is declared, tests/test_selection.py holds that)."""

    def __init__(self, repo: str, rev: str):
        if tomllib is None:
            raise PartsError("no tomllib here")
        model = _git(repo, "show", f"{rev}:tests/selection/model.py")
        data = tomllib.loads(_git(repo, "show", f"{rev}:tests/selection/parts.toml"))
        tmp = tempfile.mkdtemp(prefix="lighthouse-update-map")
        try:
            path = os.path.join(tmp, "model.py")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(model)
            spec = importlib.util.spec_from_file_location("lighthouse_update_parts_model", path)
            if spec is None or spec.loader is None:
                raise PartsError("the map of parts could not be read")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.map = mod.Map(root=tmp, data=data, files=[])      # (`files` given: no git asked; the map alone is read)
        self.names: Set[str] = set(self.map.parts)

    def part_of(self, path: str) -> Optional[str]:
        return self.map.part_of(path)

    def named(self, patterns: Iterable[str]) -> Set[str]:
        out: Set[str] = set()
        for p in patterns:
            out |= {n for n in self.names if n.startswith(p[:-1])} if p.endswith("*") else ({p} & self.names)
        return out

    def closure(self, roots: Iterable[str]) -> Set[str]:
        seen: Set[str] = set()
        todo = list(roots)
        while todo:
            p = todo.pop()
            if p in seen or p not in self.names:
                continue
            seen.add(p)
            todo.extend(self.map.declared(p))
        return seen


def parts_at(repo: str, rev: str) -> Optional[Parts]:
    """The map of parts at `rev`; None where it has none, or one this can't read (then by folder)."""
    try:
        return Parts(repo, rev)
    except Exception:  # noqa: BLE001 - a target with no map of parts, or one this can't read: by folder
        return None


def restarts(files: List[str], parts: Optional[Parts]) -> Dict[str, Any]:
    """What the changed `files` restart (module doc): {services: [name...] in SERVICES' order, why: {name: a file that
    makes it}, full: a file that makes it a full restart or ""}."""
    services: Dict[str, str] = {}
    full = ""
    installed = next((f for f in files if f in INSTALLED), None)
    if installed:                                       # (a dependency's version: every Python process imports them)
        for name, *_ in SERVICES:
            services[name] = installed
    if parts is not None:
        touched: Dict[str, str] = {}
        for f in files:
            part = parts.part_of(f)
            if part:
                touched.setdefault(part, f)
        for name, _, roots, _ in SERVICES:
            hit = sorted(set(touched) & parts.closure(parts.named(roots)))
            if hit and name not in services:
                services[name] = touched[hit[0]]
        sup = sorted(set(touched) & parts.closure(parts.named(SUPERVISOR_PARTS)))
        if sup:
            full = touched[sup[0]]
    else:
        python = next((f for f in files if f.startswith("lighthouse/") and f.endswith(".py")), None)
        if python:
            for name, *_ in SERVICES:
                services.setdefault(name, python)
        full = next((f for f in files if f.startswith(SUPERVISOR_PATHS)), "")
    order = [name for name, *_ in SERVICES if name in services]
    return {"services": order, "why": {n: services[n] for n in order}, "full": full}


def changed_since(repo: str, rev: str) -> Optional[List[str]]:
    """The files of the folder `repo` that differ from commit `rev`'s (module doc), sorted; None: `rev` is no commit
    there (gone, or never fetched), or `repo` no git checkout."""
    try:
        _git(repo, "cat-file", "-e", f"{rev}^{{commit}}")
        changed = _git(repo, "diff", "--name-only", "-z", rev, "--").split("\0")
        untracked = _git(repo, "ls-files", "-z", "--others", "--exclude-standard").split("\0")
    except (PartsError, OSError):
        return None
    return sorted({f for f in changed + untracked if f})
