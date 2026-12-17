"""`lighthouse update`: Lighthouse onto the newer commits of its own repository, with the agents kept running wherever they
can be -- what Settings' Update does (the platform's update.* calls run this command as jobs), and what a terminal can
do the same way.

    lighthouse update [--yes] [--force] [--apps a,b] [--to COMMIT]
                        what would change said, and asked (--yes: not); then the update started on its own and followed
                        here until it ends
    lighthouse update --plan [--json] [--tests] [--to COMMIT]
                        what an update would do; nothing changes but a `git fetch` (--tests: also the go-live check's
                        plan, the tests the change selects -- slower: it readies the check's worktree)
    lighthouse update --start --to COMMIT [--force] [--apps a,b] [--json]
                        the update started in a session of its own; answers at once
    lighthouse update --progress [--json]
                        the last update's progress, as <home>/run/update.json keeps it

WHAT IT UPDATES: the git checkout Lighthouse runs from (the folder above this package), fast-forwarded to its branch's
upstream -- refused where that checkout is no git checkout, is on no branch following a remote's, has changes of its
own to files git tracks, or can't fast-forward, or where Node is older than the platform needs.

WHAT RESTARTS, from what the commits change (`restarts`): the parts each changed file is in, as the target's own map
of parts says (tests/selection/parts.toml and its model, read out of git at the target), against the parts each of the
home's services runs and every part those depend on (SERVICES): the log service, the machines service, the agent
service, the context service, the hook servers. A change of a contract (AgentAPI's, the machines service's) is a part
those depend on, so both of its sides restart. The platform restarts whenever anything changes. A change to the
supervisor's own code is a full restart: every agent ends, and comes back when it is next messaged. A change to
Lighthouse's dependencies (INSTALLED) restarts every Python service. Where the target has no map of parts, every Python
service restarts on any change of a Python file of lighthouse/.

THE APPS' BACKENDS (`backends_plan`): a shipped app's backend the supervisor runs is restarted where the code it runs
differs from the target's -- its code, as a hash of the files it runs at a commit (`code_of`): a Node backend's
package and the workspace packages it depends on (bundled into what it runs), a Python one's parts and those they
depend on, by the map. What a running backend runs: as the last update left it (<home>/run/app_backends.json, by its
pid), else the live commit's if it started after its files last changed (the file a Node backend runs, its build's),
else none -- it runs the code of before an earlier update, and restarts. The supervisor restarts it; the platform's
stream to it ends, and it attaches to the new process. A backend running for an app no longer shipped or installed
(<home>/apps, LIGHTHOUSE_APPS_PATH) is stopped. An installed app's backend is `lighthouse apps update`'s. A full restart
starts every backend again.

A HOME SPLIT (DESIGN.md, step 42): on an instance, the log service and db-watch (ON_SERVER) are its server's -- the
plan's restart of each names the server's folder (`server`), and `lighthouse restart` makes it on the server's supervisor
(supervised.py) -- the rest the instance's; so the router (step 43), and (step 45, R1) the server's machines service,
`server-machines`, where the server lists a Lighthouse instance on another machine (else it runs none, and the plan names
none). A full restart stops the server's supervisor too, after the instance's
(`lighthouse server stop`): it runs the same supervisor code, and holds no agent; `lighthouse start` starts it again first.

THE SERVER'S INSTANCES ON OTHER MACHINES (`remote_plan`; DESIGN.md, step 45, R4: lighthouse/core/machines/remote.py): on
an instance, each instance of its server made on another machine (`lighthouse server add --on`) whose code is not the
target's: its code there brought to it -- copied, installed and built there once this checkout is built, before
anything restarts (`_remote_code`) -- then, right after the restart of the server's services and this instance's own,
before the other instances here, what changed restarted there (`_remote`), as this checkout's map of parts says for
the files changed since the commit kept for it, less the server's alone; its agents go on. Each named in the plan; one
whose link is down is said and not updated, one whose supervisor's code changed too (a full restart there, every agent
of it ending) is said and left for `lighthouse server update <name> --full` -- the update going on for the rest either way.
A step there that fails is said in its step; the update goes on.

A MOVED DATA SERVER (`server_rollout`): a standby promoted to be this replica's writer is updated over its
configured machine connection. The server job survives a restart. The replica waits for the server to finish and
for its link to reconnect before changing this machine.

THIS MACHINE'S CLIENTS (`clients_plan`; DESIGN.md, "Step 32", 32.2c): each client here running from this checkout whose
own processes run code of before (lighthouse/core/machines/client.py's `stale`, by the same map of parts): its machines
service and endpoints where their code changed, its window whatever changed, the whole client where its supervisor's
code did -- restarted by `lighthouse client restart --changed`, never left nor taken back. NO HOME here (`homeless`: none
at the home's place -- a machine of clients alone): nothing of a home restarts, nothing is made there (`--plan`
included), the update keeps its own files in the clients' folder (`own_folder`), and apps are refused (a home's).

HOW IT RUNS (`work`, in a session of its own, so that it outlives every restart it makes -- the supervisor's, in a full
restart, too): the go-live check first (the target's tests/selection `golive`: the tests the range can affect, run on
the target in the worktree <checkout>-worktrees/golive, never in the checkout; --force skips it); in a full restart,
everything stopped (`lighthouse stop --all`, on the code of before); the checkout fast-forwarded, Lighthouse installed again
where its dependencies changed, pnpm's packages where the lockfile did, the page and the platform built (`node
build.mjs`); the services restarted (`lighthouse restart --log --machines --agents --context --web`, those that need
it, in that order: core/restarts.py's ORDER) -- in a full restart, `lighthouse start`, where the platform listened
before -- then the apps' backends restarted and stopped, so the page the platform's restart reloaded meets the new ones
at once; then the hook servers' restart (`lighthouse restart --hooks`, where they need it) started and not waited for:
each lets the replies streaming through it finish before it stops (up to its stop wait), and neither the update's end
nor the page's reload (once it ends) waits for that -- its step said once they are back, after the end where it runs
on (`_hooks`); then this machine's clients' restart, started the same way and not waited for (`_clients`: each
waits for its link to come back); then the desktop app built again where the commits change what it runs and it is
used on this machine (DESKTOP: it relaunches itself once its build has changed), then the apps asked for updated
(`lighthouse apps update`). Lighthouse up to date: the backends, the clients and the apps alone. A failure before anything
restarted puts the checkout back as it was, and
builds it again (and, in a full restart, starts Lighthouse again on it). Each step is kept in <home>/run/update.json as it
goes, what each command says in <home>/logs/update-<time>.log; one update at a time (<home>/run/update.lock).
"""

import argparse
import datetime
import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

# what a change restarts (WHAT RESTARTS above): core's, the machines service's too (lighthouse/core/restarts.py)
from lighthouse.core.restarts import (  # noqa: F401 - SERVICES, WEB, FULL, INSTALLED: this module's, as before
    FULL, INSTALLED, ON_SERVER, SERVICES, SUPERVISOR_PARTS, SUPERVISOR_PATHS, WEB, Parts, PartsError, in_order,
    restarts,
)
# the apps' backends (THE APPS' BACKENDS above): core's, the machines service's too (lighthouse/core/app_backends.py)
from lighthouse.core.app_backends import (  # noqa: F401 - this module's names, as before
    BACKEND_BACK, BACKEND_CLOSES, BACKEND_WHY, GONE_CLOSES, NOT_RUN_ENDS, NOT_RUN_FOLDERS, BackendsUnreachable, Tree,
    apply as apply_backends, backend_of, backends_file, code_files, code_of, decide, installed_names,
    keep_known as _keep_known, known as _known, new_pid as _new_pid, node_folders as _node_folders,
    not_run as _not_run, running_backends, runs_node as _runs_node, shipped, started_after as _started_after,
)

LOCKFILE = "pnpm-lock.yaml"
#: the hook servers' service (core's SERVICES): restarted last, its replies' wait not the update's (`_hooks`)
HOOKS = "hooks"
#: (32.2c) the clients on this machine restarted, as the hook servers are: not waited for (`_clients`)
CLIENTS = "clients"
#: (step 43, I6) the other instances of the home's server on this machine, restarted after this one (`_instances`)
INSTANCES = "instances"
#: (step 45, R4) its instances on other machines: their code brought up before the restart, restarted after it
REMOTE, REMOTE_CODE = "remote", "remote-code"
SERVER_UPDATE = "server_update"
#: an update's own folder where this machine has no home: in the clients' folder (`own_folder`)
CLIENTS_OWN = ".update"
NODE_LEAST = (22, 13)
#: the go-live check's rough length, in minutes, with every test selected (Dec 2026, on the user's Mac)
CHECK_MINUTES = 30
CHANGES_SHOWN = 300
#: what an update's commands never inherit: what ties a shell to an agent, or to a session of the supervisor's
CLEAN_ENV = ("AG_ACTOR", "AG_PLATFORM", "AG_HOME", "AG_COMMAND", "LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM",
             "LIGHTHOUSE_PLATFORM_PID", "PYTHONPATH", "ANTHROPIC_BASE_URL", "LIGHTHOUSE_SUPERVISOR",
             "LIGHTHOUSE_SUPERVISOR_PID", "LIGHTHOUSE_SUPERVISOR_TOKEN", "LIGHTHOUSE_CONTEXT_SOCKET", "LIGHTHOUSE_LOG_SOCKET", "LIGHTHOUSE_DB_SOCKET",
             "CLAUDE_CODE_SHELL_PREFIX", "VIRTUAL_ENV")


#: THE DESKTOP APP (frontend/desktop, DESIGN.md's Step 29): not a service the update restarts -- it is the app on this
#: machine, run from this checkout's build (its dist/) -- but its build, made again after the restart where the commits
#: change what it runs (DESKTOP_RUNS) and the app is used on this machine (its build there: a home on a server has
#: none). The app watches its build, and once it has changed relaunches itself, its windows opened again
#: (frontend/desktop/src/relaunch.ts). A build of it that fails leaves it on its code of before, and the update goes on.
DESKTOP = "frontend/desktop"
DESKTOP_RUNS = ("frontend/desktop/src/", "frontend/desktop/package.json", "frontend/desktop/tsconfig.json",
                "frontend/desktop/tsconfig.build.json")
DESKTOP_LABEL = "the desktop app"
DESKTOP_CLOSES = ("It relaunches on its own once it is built: its windows close and open again in a few seconds, and "
                  "its Browsers' pages load again. Agents keep running.")


class UpdateError(Exception):
    pass


def desktop_change(files: Iterable[str]) -> str:
    """The first of the changed `files` the desktop app runs ("": none)."""
    return next((f for f in sorted(files) if f.startswith(DESKTOP_RUNS)), "")


def desktop_used(repo: str) -> bool:
    """Whether the desktop app is used on this machine, from checkout `repo`: its build is there."""
    return os.path.isdir(os.path.join(repo, DESKTOP, "dist"))


# ---------------------------------------------------------------------------------------------------- where


def checkout() -> str:
    """The folder Lighthouse runs from: the repository above this package (a checkout installed with `pip -e`), found from
    this file's own place (lighthouse/cli/update.py) -- the command imports nothing of Lighthouse but core's."""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def homeless(home: str) -> bool:
    """Whether this machine has no home at `home` -- none made: a machine of clients alone (DESIGN.md, "Step 32"), or
    none yet. Its update then restarts its clients alone, and keeps its own files in the clients' folder (`own_folder`):
    nothing is made at `home`."""
    return not os.path.isdir(home)


def homes_copied(home: str) -> bool:
    """(step 45, R3) Whether the home's data is a copy of a server on another machine (core/home.py's `copied`)."""
    from lighthouse.core import home as homes
    try:
        return homes.copied(home)
    except RuntimeError:
        return False


def server_of(home: str) -> str:
    """(A HOME SPLIT, module doc) The folder of the home's server, where the home is an instance -- where its log
    service and db-watch restart -- else "". UpdateError: its data.json can't be read."""
    from lighthouse.core import home as homes
    try:
        return homes.data(home) if homes.split_here(home) else ""
    except RuntimeError as exc:
        raise UpdateError(str(exc)) from None


def own_folder(home: str) -> str:
    """Where an update keeps its own files -- its progress, its lock, its log: the home, else (`homeless`) the clients'
    folder's .update/ (no server's name begins with a dot)."""
    if not homeless(home):
        return home
    from lighthouse.core.machines import client as clients
    return os.path.join(clients.root(), CLIENTS_OWN)


def progress_file(home: str, make: bool = True) -> str:
    from lighthouse.core import home as homes
    return os.path.join(homes.run(own_folder(home), make=make), "update.json")


def lock_file(home: str, make: bool = True) -> str:
    from lighthouse.core import home as homes
    return os.path.join(homes.run(own_folder(home), make=make), "update.lock")


def git(repo: str, *args: str, check: bool = True) -> str:
    # (never a prompt for a password: a fetch with no way in fails, and says so, rather than waits)
    done = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if check and done.returncode != 0:
        raise UpdateError(f"git {' '.join(args)}: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


def _is_ancestor(repo: str, a: str, b: str) -> bool:
    return subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", a, b]).returncode == 0


def clean_env(home: str, environ: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """The environment every command of an update runs in: this one's (`environ`), less CLEAN_ENV, the home named."""
    env = dict(os.environ if environ is None else environ)
    for name in CLEAN_ENV:
        env.pop(name, None)
    env["LIGHTHOUSE_HOME"] = home
    return env


# ---------------------------------------------------------------------------------------------------- app backends


def backends_plan(home: str, repo: str, live: str, target: str,
                  parts: Optional["Parts"]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """The running apps' backends an update restarts, those it stops, and what each shipped one runs after it
    (module doc; core's app_backends.decide) -> (restarts [{name, label, closes, why, process, pid}], stops [{name,
    label, closes, process, pid}], known {app: {pid, code}})."""
    running = running_backends(home)
    if not running:
        return [], [], {}
    t_live = Tree(repo, live)
    t_target = t_live if target == live else Tree(repo, target)
    at_live, at_target = shipped(t_live), shipped(t_target)

    def runs(name: str, proc: Dict[str, Any]) -> Optional[str]:
        """What a backend runs that the last update didn't keep: the live commit's code if it started after its files
        last changed, else none known (started before: it restarts)."""
        if name in at_live and _started_after(repo, t_live, at_live[name], parts, proc["started"]):
            return code_of(t_live, at_live[name], parts)
        return None

    return decide(running, _known(home), at_target, lambda name, app: code_of(t_target, app, parts), runs,
                  set(at_target) | installed_names(home))


# ---------------------------------------------------------------------------------------------------- the plan


def _commit(repo: str, rev: str) -> Dict[str, str]:
    sha, subject, date = git(repo, "log", "-1", "--format=%H%x00%s%x00%cI", rev).split("\x00")
    return {"commit": sha, "short": sha[:8], "subject": subject, "date": date}


def node_version() -> Tuple[Optional[str], bool]:
    """Node's version on the PATH, and whether the platform runs on it."""
    try:
        v = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None, False
    try:
        nums = tuple(int(x) for x in v.lstrip("v").split(".")[:2])
    except ValueError:
        return v or None, False
    return v, nums >= NODE_LEAST


def running(home: str) -> Optional[dict]:
    """The update under way -- its progress -- where its lock is held; else None. Makes nothing."""
    path = lock_file(home, make=False)
    if not os.path.exists(path):
        return None
    try:
        fh = open(path, "a+")
    except OSError:
        return None
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        return progress(home) or {"state": "running", "steps": []}
    fcntl.flock(fh, fcntl.LOCK_UN)
    fh.close()
    return None


def plan(home: str, repo: Optional[str] = None, to: Optional[str] = None, fetch: bool = True,
         tests: bool = False) -> Dict[str, Any]:
    """What an update would do (module doc), as Settings' card shows it -- {checkout, home, can, why_not, up_to_date,
    live and target ({commit, short, subject, date}), upstream, changes [{commit, short, subject}] (CHANGES_SHOWN at
    most, `more` not shown), files (how many change), restarts [{name, label, closes, why}] (the platform's last; on
    an instance, a restart of its server's log service or db-watch also says the server's folder: `server`),
    full {why, closes} or null, desktop {label, closes, why} or null (the desktop app built again: it relaunches),
    backends [{name, label, closes, why, process, pid}] (a running shipped app's backend
    whose code changes, or that runs the code of before an earlier update: restarted), stops [{name, label, closes,
    process, pid}] (a running backend whose app is no more: stopped), install {python, packages}, node, check
    (--tests: check_plan's) and running (an update under way: its progress)."""
    repo = repo or checkout()
    out: Dict[str, Any] = {"checkout": repo, "home": home, "homeless": homeless(home), "can": False, "why_not": None,
                           "up_to_date": False, "live": None, "target": None, "upstream": None, "changes": [],
                           "more": 0, "files": 0, "restarts": [], "full": None, "desktop": None, "backends": [],
                           "stops": [], "clients": [], REMOTE: [],
                           "install": {"python": False, "packages": False},
                           "node": None, "check": None, "running": running(home)}
    try:
        if git(repo, "rev-parse", "--is-inside-work-tree", check=False) != "true":
            raise UpdateError(f"Lighthouse runs from {repo}, which isn't a git checkout: update it the way it was "
                              "installed")
        out["live"] = _commit(repo, "HEAD")
        branch = git(repo, "branch", "--show-current", check=False)
        if not branch:
            raise UpdateError(f"{repo} is on no branch (a commit checked out on its own): check its branch out to "
                              "update")
        upstream = git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", check=False)
        if "/" not in upstream:
            raise UpdateError(f"{repo}'s branch {branch} follows no remote's branch")
        out["upstream"] = upstream
        if fetch:
            git(repo, "fetch", "-q", upstream.split("/", 1)[0])
        target = to or upstream
        if not git(repo, "rev-parse", "-q", "--verify", f"{target}^{{commit}}", check=False):
            raise UpdateError(f"no such commit: {target}")
        out["target"] = _commit(repo, target)
        sha = out["target"]["commit"]
        if not _is_ancestor(repo, sha, upstream):
            raise UpdateError(f"{sha[:8]} is not on {upstream}")
        if out["live"]["commit"] == sha:
            out["up_to_date"] = True
            parts = _parts(repo, sha)
            if not out["homeless"]:
                _backends_into(out, home, repo, sha, sha, parts)
                out[REMOTE] = remote_plan(home, repo, sha, parts)
            out["clients"] = clients_plan(repo, sha, parts)
            _server_plan(out, home, repo, sha, parts)
            return out
        if not _is_ancestor(repo, "HEAD", sha):
            raise UpdateError(f"{repo} has commits of its own that {upstream} hasn't: it can't fast-forward")
        listed = git(repo, "log", "--first-parent", "--format=%H%x00%s", f"HEAD..{sha}").splitlines()
        out["changes"] = [{"commit": c, "short": c[:8], "subject": s}
                          for c, s in (line.split("\x00", 1) for line in listed[:CHANGES_SHOWN])]
        out["more"] = max(0, len(listed) - CHANGES_SHOWN)
        files = sorted(set(git(repo, "diff", "--name-only", "--no-renames", "HEAD", sha).splitlines()))
        out["files"] = len(files)
        parts = _parts(repo, sha)
        r = restarts(files, parts)
        labels = {name: (label, closes) for name, label, _, closes in SERVICES}
        listed = {n: {"name": n, "label": labels[n][0], "closes": labels[n][1], "why": r["why"][n]}
                  for n in r["services"]}
        listed[WEB[0]] = {"name": WEB[0], "label": WEB[1], "closes": WEB[2], "why": ""}
        if not out["homeless"]:                          # (no home here: nothing of one restarts)
            from lighthouse.core.machines import store
            server = server_of(home)
            if not server:                               # (step 43: a whole home runs no router)
                listed.pop("router", None)
            if homes_copied(home):                       # (step 45, R3: no db-watch beside a copy service)
                listed.pop("db-watch", None)
            if not server or not store.instances(server):     # (step 45: its machines service runs only for those)
                listed.pop("server-machines", None)
            out["restarts"] = [listed[n] for n in in_order(listed)]  # (as `lighthouse restart` takes them: ORDER)
            for item in out["restarts"]:                 # (an instance's: its server's, there)
                if server and item["name"] in ON_SERVER:
                    item["server"] = server
            if r["full"]:
                out["full"] = {"why": r["full"], "closes": FULL}
        desktop = desktop_change(files)
        if desktop and desktop_used(repo):
            out["desktop"] = {"label": DESKTOP_LABEL, "closes": DESKTOP_CLOSES, "why": desktop}
        if not r["full"] and not out["homeless"]:        # (a full restart: every backend starts again)
            _backends_into(out, home, repo, out["live"]["commit"], sha, parts)
        out["clients"] = clients_plan(repo, sha, parts)
        if not out["homeless"]:
            out[INSTANCES] = instances_plan(home, repo)
            out[REMOTE] = remote_plan(home, repo, sha, parts)
            ending = [i["name"] for i in out[INSTANCES] if i["same"] and i["running"]]
            if out.get("full") and ending:               # (every agent of those ends too: said before it starts)
                out["full"] = {**out["full"], "instances": ending,
                               "closes": f"{out['full']['closes']} -- and on {', '.join(ending)} too, the other "
                                         "Lighthouse instance" + ("s" if len(ending) > 1 else "") + " of this server here, "
                                         "which run from this checkout"}
        out["install"] = {"python": any(f in INSTALLED for f in files),
                          "packages": LOCKFILE in files or not os.path.isdir(os.path.join(repo, "node_modules"))}
        node, new_enough = node_version()
        out["node"] = node
        if not new_enough:
            raise UpdateError(f"the platform runs on Node {'.'.join(map(str, NODE_LEAST))} or newer: "
                              f"{node or 'no node'} on the PATH")
        if git(repo, "status", "--porcelain", "--untracked-files=no"):
            raise UpdateError(f"{repo} has changes of its own to files git tracks: commit them or put them aside "
                              "first")
        _server_plan(out, home, repo, sha, parts)
        out["can"] = True
        if tests:
            out["check"] = check_plan(repo, out["live"]["commit"], sha)
    except UpdateError as exc:
        out["why_not"] = str(exc)
    return out


def clients_plan(repo: str, target: str, parts: Optional[Parts]) -> List[Dict[str, Any]]:
    """(32.2c) The clients on this machine running from checkout `repo` that an update to `target` restarts, and what
    in each (core's machines/client.py `stale`): [{server, as, folder, restarts, full, why, closes}]. One whose
    supervisor doesn't answer is left out."""
    from lighthouse.core.machines import client as clients
    out = []
    for c in clients.clients():
        if not c["running"]:
            continue
        try:
            got = clients.stale(c["folder"], repo, target, parts)
        except Exception:  # noqa: BLE001 - its supervisor didn't answer: nothing to restart there now
            continue
        if got:
            out.append(got)
    return out


def instances_plan(home: str, repo: str) -> List[Dict[str, Any]]:
    """(step 43, I6) The other Lighthouse instances of the home's server on this machine (its agents.db's `instances`, this
    host's), each {id, name, home, running, checkout, same}: `same`, running from checkout `repo` -- whose code the
    update changes, so they restart as this one does; one running from another checkout is named, never restarted (its
    own update's); one not running has nothing to restart. [] for a whole home, or none other here."""
    if not server_of(home):
        return []
    import socket
    from lighthouse.core.machines.client import checkout_of
    me, here, code = os.path.realpath(home), socket.gethostname(), os.path.realpath(repo)
    try:
        rows = kept_instances(home)
    except Exception:  # noqa: BLE001 - the server's database not read now: none listed (each restarts by itself)
        return []
    out: List[Dict[str, Any]] = []
    for r in rows:
        there = os.path.realpath(str(r.get("home") or ""))
        if not there or there == me or str(r.get("machine") or "") != here or not os.path.isdir(there):
            continue
        checkout = checkout_of(there)
        out.append({"id": str(r["id"]), "name": str(r.get("name") or os.path.basename(there)), "home": there,
                    "running": checkout is not None, "checkout": checkout, "same": checkout == code})
    return out


def _server_plan(out: dict, home: str, repo: str, target: str, parts: Optional[Parts]) -> None:
    from . import server_rollout

    item, destination = server_rollout.plan(home, repo, target, parts)
    if item is None:
        return
    if item["state"] == "current" and out.get("up_to_date"):
        previous = progress(home) or {}
        if ((previous.get("to") or {}).get("commit") == target and previous.get("state") == "failed"
                and any(s["name"] == SERVER_UPDATE and s["state"] == "failed" for s in previous.get("steps", []))):
            item["state"] = "reconnect"
    out[SERVER_UPDATE] = item
    out["_server_destination"] = destination
    if item["state"] == "blocked":
        raise UpdateError(item["why"])


def server_due(p: dict) -> bool:
    return (p.get(SERVER_UPDATE) or {}).get("state") in ("update", "reconnect")


def _update_server(run: "Run", p: dict) -> bool:
    from . import server_rollout
    from .server import ServerError
    from lighthouse.utils import rpc

    if not p.get("_server_destination"):
        return True
    target = p["target"]["commit"]
    try:
        server_rollout.apply(p["_server_destination"], run.repo, target, p[SERVER_UPDATE],
                             lambda detail: run.prog.step(SERVER_UPDATE, "running", detail))
    except (OSError, subprocess.SubprocessError, rpc.Error, ServerError, server_rollout.RolloutError) as exc:
        run.prog.step(SERVER_UPDATE, "failed", str(exc))
        run.prog.end("failed", f"The data server update stopped: {exc}. Retry from Update.")
        return False
    run.prog.step(SERVER_UPDATE, "done", f"The data server is ready at {target[:8]}")
    return True


def remote_plan(home: str, repo: str, target: str, parts: Optional[Parts]) -> List[Dict[str, Any]]:
    """(step 45, R4) The instances of the home's server on other machines, and what an update to `target` does to each
    (core/machines/remote.py's Remote.plan): [{name, machine, link, home, code, commit, state, restarts, why}] --
    state "update", "current", "full" (not updated) or "unreachable" (not updated). [] for a whole home, or none kept;
    the server's list of them unreadable: one item saying so."""
    try:
        server = server_of(home)
    except UpdateError:
        return []
    if not server:
        return []
    from lighthouse.core.machines import remote
    try:
        if not remote.kept(server):
            return []
        return remote.Remote(server, source=repo).plan(repo, target, parts)
    except remote.RemoteError as exc:
        return [{"name": "(the server's instances on other machines)", "machine": "?", "state": "unreachable",
                 "why": str(exc), "restarts": []}]


def remote_due(p: Dict[str, Any]) -> List[Dict[str, Any]]:
    """(R4) The plan's instances on other machines an update brings up: those it reaches whose code is not the
    target's, their supervisor's code unchanged."""
    return [i for i in p.get(REMOTE) or [] if i.get("state") == "update"]


def kept_instances(home: str) -> List[Dict[str, Any]]:
    """The instances `home`'s server keeps (its agents.db's `instances`, step 43's I1), read through its database
    service: [{id, name, home, machine}]; [] before there is one."""
    from lighthouse.core import home as homes
    from lighthouse.core.db import client as dbc
    path = homes.agents_db(home)
    if not os.path.exists(path):
        return []
    conn = dbc.connect(path, read_only=True, home=home, name="agents.db")
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'instances'").fetchone():
            return []
        return [{"id": r[0], "name": r[1], "home": r[2], "machine": r[3]}
                for r in conn.execute("SELECT id, name, home, machine FROM instances ORDER BY first_seen, id")]
    finally:
        conn.close()


def _instances_here(p: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The plan's other instances the update restarts: running, from this checkout."""
    return [i for i in p.get(INSTANCES) or [] if i.get("same") and i.get("running")]


def instance_restarts(p: Dict[str, Any]) -> List[str]:
    """What restarts in each other instance: this one's restarts, less the server's (restarted once, by this one)."""
    return [r["name"] for r in p.get("restarts") or [] if r.get("name") not in ON_SERVER]


def _parts(repo: str, rev: str) -> Optional[Parts]:
    """The map of parts at `rev`; None where it has none, or one this can't read (then by folder)."""
    try:
        return Parts(repo, rev)
    except Exception:  # noqa: BLE001 - a target with no map of parts, or one this can't read: by folder
        return None


def _backends_into(out: Dict[str, Any], home: str, repo: str, live: str, target: str,
                   parts: Optional[Parts]) -> None:
    """The plan's backends and stops (backends_plan), and -- not shown: `_known` -- what each runs after."""
    try:
        out["backends"], out["stops"], out["_known"] = backends_plan(home, repo, live, target, parts)
    except (UpdateError, PartsError):                    # (git couldn't read a commit's tree: core's Tree says so)
        pass


def _golive(repo: str, base: str, head: str, extra: List[str], out: Any, env: Optional[Dict[str, str]] = None) -> int:
    """The target's own go-live check (tests/selection's golive, read out of git into a scratch folder and run with this
    checkout named as the repository whose worktree it readies, <repo>-worktrees/golive): 0 passed, 1 failed, 2 not
    run. What it says goes to `out` (a file)."""
    tmp = tempfile.mkdtemp(prefix="lighthouse-golive")
    try:
        archive = subprocess.run(["git", "-C", repo, "archive", head, "tests/selection"], capture_output=True)
        if archive.returncode != 0:
            return 2
        subprocess.run(["tar", "-x", "-C", tmp], input=archive.stdout, check=False)
        if not os.path.exists(os.path.join(tmp, "tests", "selection", "golive.py")):
            return 2
        run_env = dict(os.environ if env is None else env)
        for name in ("PYTHONPATH", "LIGHTHOUSE_HOME", "LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM"):
            run_env.pop(name, None)
        run_env["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run([sys.executable, "-B", "-m", "tests.selection", "golive", "--repo", repo, "--base", base,
                               "--head", head, *extra], cwd=tmp, env=run_env, stdin=subprocess.DEVNULL, stdout=out,
                              stderr=subprocess.STDOUT).returncode
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_plan(repo: str, base: str, head: str) -> Optional[Dict[str, Any]]:
    """The go-live check's plan (golive --plan-only's summary): {tests, of, suites {suite: [selected, of]}, minutes
    (rough: CHECK_MINUTES for every test), everything (why every test runs, if it does)}; None where it can't tell."""
    with tempfile.TemporaryFile("w+", encoding="utf-8") as fh:
        rc = _golive(repo, base, head, ["--plan-only"], fh)
        fh.seek(0)
        text = fh.read()
    if rc != 0:
        return None
    return check_said(text)


def check_said(text: str) -> Dict[str, Any]:
    """A plan's summary (tests.selection plan's), read: each suite's line "<suite> <n> of <m>"."""
    suites: Dict[str, List[int]] = {}
    everything = ""
    for line in text.splitlines():
        words = line.split()
        if len(words) == 4 and words[2] == "of" and words[1].isdigit() and words[3].isdigit():
            suites[words[0]] = [int(words[1]), int(words[3])]
        elif line.strip().startswith("every test:"):
            everything = line.strip()[len("every test:"):].strip().split(";")[0].strip()
    n, of = sum(v[0] for v in suites.values()), sum(v[1] for v in suites.values())
    minutes = max(1, round(CHECK_MINUTES * n / of)) if n and of else 0
    return {"tests": n, "of": of, "suites": suites, "minutes": minutes, "everything": everything}


# ---------------------------------------------------------------------------------------------------- progress


def progress(home: str) -> Optional[dict]:
    try:
        with open(progress_file(home, make=False), encoding="utf-8") as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) else None
    except (OSError, ValueError):
        return None


class Progress:
    """An update's progress (<home>/run/update.json), kept as it goes -- written whole, then moved in place, so a
    reader never finds half of it: {state (running, done, failed), said, started, ended, pid, log, from, to, full,
    force, apps, steps [{name, label, state (waiting, running, done, failed, skipped), said, at}], step}."""

    def __init__(self, home: str, data: dict):
        self.home, self.data = home, data
        self.save()

    def save(self) -> None:
        path = progress_file(self.home)
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, indent=1)
        os.replace(path + ".tmp", path)

    def step(self, name: str, state: str, said: str = "") -> None:
        for s in self.data["steps"]:
            if s["name"] == name:
                s.update(state=state, at=time.time())
                if said:
                    s["said"] = said
        if state == "running":
            self.data["step"] = name
        self.save()

    def end(self, state: str, said: str = "", going: Iterable[str] = ()) -> None:
        """The update ended (`state`, `said`): its steps running done with it (or failed), its waiting ones skipped
        where it failed -- but those `going` on after it (the hook servers' restart: `_hooks`), said as they end."""
        self.data.update(state=state, said=said, ended=time.time(), step=None)
        going = set(going)
        for s in self.data["steps"]:
            if s["name"] in going:
                continue
            if s["state"] == "running":
                s["state"] = "failed" if state == "failed" else "done"
            elif s["state"] == "waiting" and state == "failed":
                s["state"] = "skipped"
        self.save()


# ---------------------------------------------------------------------------------------------------- the run


def steps_of(p: Dict[str, Any], force: bool, apps: List[str]) -> List[Dict[str, Any]]:
    """An update's steps, as its progress lists them (Lighthouse up to date: the backends' and the apps' alone)."""
    full = bool(p.get("full"))
    remote = ", ".join(f"{i['name']} ({i['machine']})" for i in remote_due(p))
    out = []
    if not p.get("up_to_date") and not force:
        out.append(("check", "Running the tests these changes can affect"))
    if p.get("_server_destination") and (server_due(p) or not p.get("up_to_date")):
        action = "Updating" if p[SERVER_UPDATE]["state"] == "update" else "Checking"
        out.append((SERVER_UPDATE, f"{action} the data server on {p[SERVER_UPDATE]['machine']}"))
    if not p.get("up_to_date"):
        if full:
            out.append(("stop", "Stopping everything: every agent ends" + (
                f" (on {', '.join(i['name'] for i in _instances_here(p))} too)" if _instances_here(p) else "")))
        out.append(("code", f"Updating the code to {p['target']['short']}"))
        out.append(("build", "Building the page and the platform"))
        if remote and not full:
            out.append((REMOTE_CODE, f"Copying, installing and building Lighthouse on {remote}"))
        if full:
            out.append(("start", "Starting Lighthouse again"))
        elif not p.get("homeless"):
            out.append(("restart", "Restarting " + ", ".join(r["label"] for r in restarted_first(p))))
        if remote and full:
            out.append((REMOTE_CODE, f"Copying, installing and building Lighthouse on {remote}"))
        if remote:
            out.append((REMOTE, f"Restarting what changed on {remote}"))
    elif remote:
        out.append((REMOTE_CODE, f"Copying, installing and building Lighthouse on {remote}"))
        out.append((REMOTE, f"Restarting what changed on {remote}"))
    if p.get("backends") or p.get("stops"):
        out.append(("backends", backends_said(p)))
    hooks = hooks_of(p)
    if hooks:
        out.append(("hooks", f"Restarting {hooks['label']}: the replies streaming through them finish first"))
    if p.get("clients"):
        out.append((CLIENTS, clients_said(p)))
    others = [i["name"] for i in _instances_here(p)]
    if not p.get("up_to_date") and not full and others and instance_restarts(p):
        out.append((INSTANCES, f"Restarting the same in the other instance{'s' if len(others) > 1 else ''} here: "
                               + ", ".join(others)))
    if not p.get("up_to_date") and p.get("desktop"):
        out.append(("desktop", "Building the desktop app (it relaunches)"))
    if apps:
        out.append(("apps", "Updating " + ", ".join(apps)))
    return [{"name": n, "label": label, "state": "waiting", "said": "", "at": None} for n, label in out]


def clients_said(p: Dict[str, Any]) -> str:
    """The clients step, said: "Restarting the clients here of gcpt, srv32"."""
    servers = [c["server"] for c in p.get("clients") or []]
    return f"Restarting the client{'s' if len(servers) != 1 else ''} here of {', '.join(servers)}"


def hooks_of(p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The hook servers' restart, where the plan has one: restarted last, after the apps' backends -- each lets the
    replies streaming through it finish before it stops (up to its stop wait), and neither the update's end nor the
    page's reload waits for that (`_hooks`). None in a full restart or an update of the backends alone."""
    if p.get("up_to_date") or p.get("full"):
        return None
    return next((r for r in p.get("restarts") or [] if r.get("name") == HOOKS), None)


def restarted_first(p: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The plan's restarts the restart step makes -- `lighthouse restart`'s, in its ORDER -- the hook servers' apart."""
    return [r for r in p.get("restarts") or [] if r.get("name") != HOOKS]


def backends_said(p: Dict[str, Any], done: bool = False) -> str:
    """The backends step, said: "Restarting Chat's backend, Monitor's backend; stopping Sandboxes' backend" (`done`:
    "Restarted ...; stopped ...")."""
    said_ = []
    for key, doing in (("backends", ("Restarting", "Restarted")), ("stops", ("Stopping", "Stopped"))):
        if p.get(key):
            word = doing[1] if done else doing[0]
            said_.append((word if not said_ else word.lower()) + " "
                         + ", ".join(backend_of(b["label"]) for b in p[key]))
    return "; ".join(said_)


def start(home: str, to: str, force: bool = False, apps: Optional[List[str]] = None,
          repo: Optional[str] = None) -> Dict[str, Any]:
    """The update to `to` started in a session of its own (`work`, which outlives the restarts it makes): {started:
    true, log, pid} once its progress says it runs, or {started: false, why}."""
    repo = repo or checkout()
    under = running(home)
    if under:
        return {"started": False, "why": "an update is running already", "progress": under}
    from lighthouse.core import home as homes
    logs = homes.logs(own_folder(home))
    os.makedirs(logs, exist_ok=True)
    log = os.path.join(logs, f"update-{datetime.datetime.now():%Y%m%d-%H%M%S}.log")
    argv = [sys.executable, "-m", "lighthouse.cli.update", "--work", "--home", home, "--repo", repo, "--to", to,
            "--log", log]
    if force:
        argv.append("--force")
    if apps:
        argv += ["--apps", ",".join(apps)]
    with open(log, "ab") as out:
        proc = subprocess.Popen(argv, env=clean_env(home), cwd=repo, stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, start_new_session=True)
    end = time.time() + 20                   # (its progress is the first thing it writes: this run's, then)
    while time.time() < end:
        got = progress(home)
        if got and got.get("log") == log:
            return {"started": got.get("state") == "running", "log": log, "pid": proc.pid,
                    **({} if got.get("state") == "running" else {"why": got.get("said") or "it ended at once"})}
        if proc.poll() is not None:
            return {"started": False, "why": f"it ended at once (its log: {log})", "log": log}
        time.sleep(0.1)
    return {"started": True, "log": log, "pid": proc.pid}


class Run:
    """One update, as `work` runs it: each command's output to the log (this process's stdout), each step to its
    progress."""

    def __init__(self, home: str, repo: str, prog: Progress, cwd: str):
        self.home, self.repo, self.prog, self.cwd = home, repo, prog, cwd
        self.env = clean_env(home)
        here = os.path.join(os.path.dirname(sys.executable), "lighthouse")
        self.lighthouse = [here] if os.path.exists(here) else [sys.executable, "-m", "lighthouse.cli"]

    @staticmethod
    def say(text: str) -> None:
        print(f"==> {text}", flush=True)

    def cmd(self, argv: List[str], cwd: Optional[str] = None) -> int:
        print("$ " + " ".join(argv), flush=True)
        return subprocess.run(argv, cwd=cwd or self.repo, env=self.env, stdin=subprocess.DEVNULL, stdout=sys.stdout,
                              stderr=subprocess.STDOUT).returncode

    def gx(self, *args: str) -> int:
        """`lighthouse` -- the command of the code on disk now -- on this home, from the platform's own folder."""
        return self.cmd([*self.lighthouse, "--home", self.home, *args], cwd=self.cwd)


def web_labels(home: str) -> Dict[str, Any]:
    """The web server's labels as the supervisor keeps them (where it listens, its options, its folder): {} where none
    runs."""
    try:
        from lighthouse.core.clients import supervisor as sv
        if sv.running(home) is None:
            return {}
        client = sv.connect(home)
        try:
            web = next((p for p in client.list() if p["name"] == "web"), None)
        finally:
            client.close()
        return dict((web or {}).get("labels") or {})
    except Exception:  # noqa: BLE001 - none to read: started as `lighthouse start` starts it
        return {}


def start_options(labels: Dict[str, Any]) -> List[str]:
    """`lighthouse start`'s options for the platform as it ran: where it listened, and the options it was given."""
    opts = ["--no-open"]
    if labels.get("host"):
        opts += ["--host", str(labels["host"])]
    if labels.get("port"):
        opts += ["--port", str(labels["port"])]
    return opts + [str(x) for x in labels.get("passed") or [] if str(x) not in ("--no-open", "--open")]


def work(home: str, repo: str, to: str, log: str, force: bool, apps: List[str]) -> int:
    """The update itself (module doc), in a session of its own; what it says to `log` (its stdout)."""
    lock = open(lock_file(home), "a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("an update is running already", flush=True)
        return 2
    try:
        known = bool(git(repo, "rev-parse", "-q", "--verify", f"{to}^{{commit}}", check=False))
        p = plan(home, repo, to=to, fetch=not known)       # (the plan shown fetched it: fetched again where it didn't)
        ready = not p.get("why_not") and (p.get("can") or p.get("up_to_date"))
        data = {"state": "running", "said": "", "started": time.time(), "ended": None, "pid": os.getpid(),
                "log": log, "from": p.get("live"), "to": p.get("target"), "full": bool(p.get("full")),
                "force": force, "apps": apps, "steps": steps_of(p, force, apps) if ready else [], "step": None}
        prog = Progress(home, data)
        if ready and p.get("up_to_date") and not apps and not p.get("backends") and not p.get("stops") \
                and not p.get("clients") and not remote_due(p) and not server_due(p):
            prog.end("done", "Lighthouse is up to date")
            return 0
        if not ready:
            prog.end("failed", p.get("why_not") or "nothing to update")
            return 1
        labels = web_labels(home)
        cwd = str(labels.get("cwd") or "")
        run = Run(home, repo, prog, cwd if os.path.isdir(cwd) else repo)
        try:
            return _work(run, p, labels, force, apps)
        except Exception as exc:  # noqa: BLE001 - said in the progress, whatever it was
            prog.end("failed", f"the update stopped on an error: {exc!r} (its log: {log})")
            raise
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def _work(run: Run, p: Dict[str, Any], labels: Dict[str, Any], force: bool, apps: List[str]) -> int:
    prog = run.prog
    sha = p["target"]["commit"]
    if not p.get("up_to_date"):
        rc = _lighthouse(run, p, labels, force)
        if rc != 0:
            return rc
    else:
        if server_due(p) and not _update_server(run, p):
            return 1
        if remote_due(p):                # (R4: this machine up to date, an instance on another behind it)
            _remote_code(run, p)
            _remote(run, p)
    if p.get("backends") or p.get("stops"):
        rc = _backends(run, p)
        if rc != 0:
            return rc
    hooks = _hooks(run, p)               # (its replies' wait the update's own: neither its end nor the page waits)
    clients = _clients(run, p)           # (the same: their links' reconnecting the update's own)
    others = _instances(run, p) if not p.get("up_to_date") and not p.get("full") else None   # (I6: the same)
    going = [name for name, proc in ((HOOKS, hooks), (CLIENTS, clients), (INSTANCES, others)) if proc is not None]
    try:
        if not p.get("up_to_date") and p.get("desktop"):
            _desktop(run)                # (after the backends: the page the restart reloaded waits for none of it)
        if apps:
            prog.step("apps", "running")
            failed = [a for a in apps if run.gx("apps", "update", a, "--yes") != 0]
            if failed:
                prog.step("apps", "failed", "not updated: " + ", ".join(failed))
                prog.end("failed", ("Lighthouse is updated, but not every app: " if not p.get("up_to_date") else
                                    "not updated: ") + ", ".join(failed), going=going)
                return 1
            prog.step("apps", "done")
        prog.end("done", f"Lighthouse is updated to {sha[:8]}" if not p.get("up_to_date") else
                 f"Updated {', '.join(apps)}" if apps else backends_said(p, done=True) or (
                     "Brought " + ", ".join(i["name"] for i in remote_due(p)) + " up to " + sha[:8]
                     if remote_due(p) else "") or (f"The data server is updated to {sha[:8]}"
                                                     if server_due(p) else clients_said(p)),
                 going=going)
        run.say("Done")
        return 0
    finally:
        if hooks is not None:
            _hooks_ended(run, hooks)
        if clients is not None:
            _clients_ended(run, clients)
        if others is not None:
            _instances_ended(run, others)


def _instances(run: Run, p: Dict[str, Any]) -> Optional[List[subprocess.Popen]]:
    """(step 43, I6) The other instances of the server here, running from this checkout, restarted as this one was --
    its restarts less the server's (`instance_restarts`), `lighthouse --home <it> restart`, on the code now on disk --
    started and not waited for, as the clients' restart is; its step said once they end. None: none to restart."""
    names, others = instance_restarts(p), _instances_here(p)
    if not names or not others:
        return None
    run.prog.step(INSTANCES, "running")
    procs = []
    for i in others:
        argv = [*run.lighthouse, "--home", i["home"], "restart", *[f"--{n}" for n in names]]
        print("$ " + " ".join(argv), flush=True)
        procs.append(subprocess.Popen(argv, cwd=run.repo, env=clean_env(i["home"]), stdin=subprocess.DEVNULL,
                                      stdout=sys.stdout, stderr=subprocess.STDOUT))
    return procs


def _instances_ended(run: Run, procs: List[subprocess.Popen]) -> None:
    """The other instances' restarts waited for -- after the update's end, where they ran on -- and their step said."""
    failed = [p for p in procs if p.wait() != 0]
    if failed:
        run.prog.step(INSTANCES, "failed", "an instance didn't restart: the log says which (`lighthouse --home <it> "
                      "restart` tries again)")
    else:
        run.prog.step(INSTANCES, "done")


def _start_others(run: Run, others: List[Dict[str, Any]]) -> List[str]:
    """(I6) In a full restart, each other instance here started again, where it listened -> those that did not."""
    return [i["name"] for i in others
            if run.cmd([*run.lighthouse, "--home", i["home"], "start", *start_options(i.get("labels") or {})],
                       cwd=run.repo) != 0]


def _hooks(run: Run, p: Dict[str, Any]) -> Optional[subprocess.Popen]:
    """The hook servers restarted (`hooks_of`), not waited for: `lighthouse restart --hooks` started, its output the log's;
    its step said once it ends (`_hooks_ended`). None where the plan restarts none."""
    if hooks_of(p) is None:
        return None
    run.prog.step("hooks", "running")
    argv = [*run.lighthouse, "--home", run.home, "restart", f"--{HOOKS}"]
    print("$ " + " ".join(argv), flush=True)
    return subprocess.Popen(argv, cwd=run.cwd, env=run.env, stdin=subprocess.DEVNULL, stdout=sys.stdout,
                            stderr=subprocess.STDOUT)


def _hooks_ended(run: Run, proc: subprocess.Popen) -> None:
    """The hook servers' restart waited for -- after the update's end, where it ran on -- and its step said."""
    if proc.wait() == 0:
        run.prog.step("hooks", "done")
    else:
        run.prog.step("hooks", "failed", "a hook server didn't restart: the log says which (`lighthouse restart --hooks` "
                      "starts it again)")


def _clients(run: Run, p: Dict[str, Any]) -> Optional[subprocess.Popen]:
    """(32.2c) The clients on this machine restarted where the plan has them (`clients_plan`) -- `lighthouse client
    restart --changed`, on the code now on disk -- started and not waited for, as the hook servers' restart is (each
    waits for its link to its server to be back); its step said once it ends (`_clients_ended`). None: none."""
    if not p.get("clients"):
        return None
    run.prog.step(CLIENTS, "running")
    argv = [*run.lighthouse, "client", "restart", "--changed", *[c["server"] for c in p["clients"]]]
    print("$ " + " ".join(argv), flush=True)
    return subprocess.Popen(argv, cwd=run.repo, env=run.env, stdin=subprocess.DEVNULL, stdout=sys.stdout,
                            stderr=subprocess.STDOUT)


def _clients_ended(run: Run, proc: subprocess.Popen) -> None:
    """The clients' restart waited for -- after the update's end, where it ran on -- and its step said."""
    if proc.wait() == 0:
        run.prog.step(CLIENTS, "done")
    else:
        run.prog.step(CLIENTS, "failed", "a client didn't restart, or its link isn't back: the log says which "
                      "(`lighthouse client restart --changed` tries again)")


#: seconds a backend restarted has to come back as a new process
def _backends(run: Run, p: Dict[str, Any]) -> int:
    """The plan's backends restarted and its stops stopped (core's app_backends.apply); what each shipped backend now
    runs kept (<home>/run/app_backends.json)."""
    prog = run.prog
    prog.step("backends", "running")
    try:
        failed = apply_backends(run.home, p.get("backends") or [], p.get("stops") or [], dict(p.get("_known") or {}),
                                run.say)
    except BackendsUnreachable as exc:
        prog.step("backends", "failed", f"the supervisor didn't answer: {exc}")
        prog.end("failed", "Lighthouse is updated, but its apps' backends weren't restarted")
        return 1
    if failed:
        prog.step("backends", "failed", "not done: " + ", ".join(failed))
        prog.end("failed", "Lighthouse is updated, but not every backend: " + ", ".join(failed))
        return 1
    prog.step("backends", "done")
    return 0


def _lighthouse(run: Run, p: Dict[str, Any], labels: Dict[str, Any], force: bool) -> int:
    """Lighthouse's own part of the update (module doc): 0 once it runs on the target."""
    prog = run.prog
    frm, sha = p["live"]["commit"], p["target"]["commit"]
    full = bool(p.get("full"))
    run.say(f"Lighthouse {frm[:8]} -> {sha[:8]}" + (" (a full restart: every agent ends)" if full else ""))
    if not force:
        prog.step("check", "running")
        rc = _golive(run.repo, frm, sha, [], sys.stdout, run.env)
        if rc != 0:
            why = ("the go-live check didn't run (another one is running, or the target has none)" if rc == 2
                   else "the go-live check failed")
            prog.step("check", "failed", why)
            prog.end("failed", f"{why}: nothing changed")
            return 1
        prog.step("check", "done", "passed")
    if not _update_server(run, p):
        return 1
    others = [{**i, "labels": web_labels(i["home"])} for i in _instances_here(p)] if full else []
    if full:
        prog.step("stop", "running")                 # (an instance's server after it: A HOME SPLIT, module doc)
        stopped = [i for i in others                 # (I6: the other instances here first -- they run this code too)
                   if run.cmd([*run.lighthouse, "--home", i["home"], "stop", "--all"], cwd=run.repo) == 0]
        if len(stopped) != len(others):
            _start_others(run, stopped)
            prog.step("stop", "failed", "another instance here didn't stop")
            prog.end("failed", "Lighthouse didn't stop: nothing changed")
            return 1
        # (the server stopped even while an instance of another checkout uses it: the plan named that one -- it is
        # not restarted, its server away while this one's restarts)
        if run.gx("stop", "--all") != 0 or (server_of(run.home) and run.gx("server", "stop", "--force") != 0):
            _start_others(run, others)
            prog.step("stop", "failed")
            prog.end("failed", "Lighthouse didn't stop: nothing changed")
            return 1
        prog.step("stop", "done")
    prog.step("code", "running")
    if run.cmd(["git", "-C", run.repo, "merge", "-q", "--ff-only", sha]) != 0:
        return _failed_before_restart(run, frm, full, labels, "code", "the fast-forward failed", others)
    changed = set(git(run.repo, "diff", "--name-only", frm, sha).splitlines())
    if changed & set(INSTALLED):
        if run.cmd([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "-e", run.repo],
                   cwd=os.path.expanduser("~")) != 0:
            return _failed_before_restart(run, frm, full, labels, "code", "installing Lighthouse again failed", others)
    if LOCKFILE in changed or not os.path.isdir(os.path.join(run.repo, "node_modules")):
        if run.cmd(["corepack", "pnpm", "install", "--frozen-lockfile"]) != 0:
            return _failed_before_restart(run, frm, full, labels, "code", "pnpm install failed", others)
    prog.step("code", "done")
    prog.step("build", "running")
    if run.cmd(["node", "build.mjs"]) != 0:
        return _failed_before_restart(run, frm, full, labels, "build", "the build failed", others)
    prog.step("build", "done")
    if p.get("homeless"):
        return 0                                         # (no home here: its clients alone restart, after)
    if not full:                                         # (R4: built there too, before anything restarts -- in a
        _remote_code(run, p)                             # full restart once Lighthouse runs here again, not while it's down)
    if full:
        prog.step("start", "running")
        if run.gx("start", *start_options(labels)) != 0:
            prog.step("start", "failed")
            prog.end("failed", f"Lighthouse's code is at {sha[:8]}, but it didn't start again: `lighthouse start` in a "
                     "terminal says why")
            return 1
        not_started = _start_others(run, others)     # (I6: then the other instances here, each where it listened)
        if not_started:
            prog.step("start", "failed", "not started again: " + ", ".join(not_started))
            prog.end("failed", f"Lighthouse's code is at {sha[:8]}, but {', '.join(not_started)} didn't start again: "
                     "`lighthouse --home <it> start` in a terminal says why")
            return 1
        prog.step("start", "done")
    else:
        prog.step("restart", "running")
        if run.gx("restart", *[f"--{r['name']}" for r in restarted_first(p)]) != 0:
            prog.step("restart", "failed")
            prog.end("failed", f"Lighthouse's code is at {sha[:8]}, but a restart failed (its log says which)")
            return 1
        prog.step("restart", "done")
    if full:
        _remote_code(run, p)
    _remote(run, p)                                      # (R4: after the server's, before the other instances here)
    return 0


def _remote_of(run: "Run") -> Any:
    from lighthouse.core.machines import remote
    return remote.Remote(server_of(run.home), said=remote.Said(lambda text: print(text, flush=True)), source=run.repo)


def _remote_code(run: "Run", p: Dict[str, Any]) -> None:
    """(R4) Each instance on another machine the plan brings up (`remote_due`): its code copied, installed and built
    there (core/machines/remote.py's `prepare`) -- one that fails said in the step, left as it runs; never the
    update's failure."""
    due = remote_due(p)
    if not due:
        return
    run.prog.step(REMOTE_CODE, "running")
    try:
        r = _remote_of(run)
        failed = [f"{i['name']}: {i.get('failed')}" for i in due if not r.prepare(i)]
    except Exception as exc:  # noqa: BLE001 - said in its step: the update goes on
        failed = [f"{type(exc).__name__}: {exc}"]
        for i in due:
            i.setdefault("prepared", False)
    run.prog.step(REMOTE_CODE, "failed" if failed else "done", "not done: " + "; ".join(failed) if failed else "")


def _remote(run: "Run", p: Dict[str, Any]) -> None:
    """(R4) What changed restarted on each instance on another machine whose code was brought up (`_remote_code`):
    core/machines/remote.py's `restart` -- one that fails said in the step; never the update's failure."""
    due = remote_due(p)
    if not due:
        return
    ready = [i for i in due if i.get("prepared")]
    if not ready:
        run.prog.step(REMOTE, "failed", "none of them was brought up: nothing restarted there")
        return
    run.prog.step(REMOTE, "running")
    try:
        r = _remote_of(run)
        failed = [f"{i['name']}: {i.get('failed')}" for i in ready if not r.restart(i)]
    except Exception as exc:  # noqa: BLE001 - said in its step: the update goes on
        failed = [f"{type(exc).__name__}: {exc}"]
    failed += [f"{i['name']}: not brought up" for i in due if not i.get("prepared")]
    run.prog.step(REMOTE, "failed" if failed else "done", "not done: " + "; ".join(failed) if failed else "")


def _desktop(run: "Run") -> None:
    """The desktop app built again (DESKTOP), once Lighthouse runs on the target: it relaunches itself as it sees its build
    changed. A failed build leaves it on its code of before; the update goes on, its step saying so."""
    run.prog.step("desktop", "running")
    if run.cmd(["corepack", "pnpm", "--dir", os.path.join(run.repo, DESKTOP), "build"]) != 0:
        run.prog.step("desktop", "failed", "its build failed: it keeps running its code of before (the log says why)")
    else:
        run.prog.step("desktop", "done", "built: it relaunches")


def _failed_before_restart(run: Run, frm: str, full: bool, labels: Dict[str, Any], step: str, why: str,
                           others: Optional[List[Dict[str, Any]]] = None) -> int:
    """A failure before anything restarted: the code put back at `frm` and built again -- and, in a full restart, where
    everything stopped, Lighthouse started again on it."""
    run.prog.step(step, "failed", why)
    run.say(f"Putting the code back at {frm[:8]}")
    back = ""
    if run.cmd(["git", "-C", run.repo, "reset", "-q", "--keep", frm]) != 0:
        back = f"the code could not be put back at {frm[:8]}"
    elif run.cmd(["node", "build.mjs"]) != 0:
        back = f"the code is back at {frm[:8]}, but its build failed"
    if full:
        run.gx("start", *start_options(labels))
        _start_others(run, others or [])
    run.prog.end("failed", f"{why}: " + (back or f"the code is back at {frm[:8]}"
                                         + (", and Lighthouse started again on it" if full else "; nothing restarted")))
    return 1


# ---------------------------------------------------------------------------------------------------- the command


def said(p: Dict[str, Any]) -> str:
    """A plan, for a terminal."""
    if p.get("up_to_date"):
        return "\n".join([f"Lighthouse is up to date ({p['live']['short']})."] + _backends_lines(p) + _clients_lines(p)
                         + _server_lines(p) + _remote_lines(p))
    if p.get("why_not") and not p.get("target"):
        return f"Can't update: {p['why_not']}"
    n = len(p["changes"]) + p["more"]
    out = [f"Lighthouse {p['live']['short']} -> {p['target']['short']}: {n} change{'s' if n != 1 else ''}, "
           f"{p['files']} file{'s' if p['files'] != 1 else ''}"]
    out += [f"  {c['short']} {c['subject'][:100]}" for c in p["changes"][:12]]
    if len(p["changes"]) + p["more"] > 12:
        out.append(f"  ... and {len(p['changes']) + p['more'] - 12} more")
    if p.get("homeless"):
        out.append(f"No home here ({p['home']}): nothing of one restarts")
    elif p.get("full"):
        out.append(f"A FULL RESTART ({p['full']['why']} is the supervisor's code): {p['full']['closes']}")
    else:
        out.append("Restarts:")
        out += [f"  {r['label']}" + (f" (the server's, at {r['server']})" if r.get("server") else "")
                + f": {r['closes']}" for r in restarted_first(p)]
    out += _server_lines(p)
    out += _backends_lines(p)
    hooks = hooks_of(p)
    if hooks:
        out.append(f"  {hooks['label']}, last: {hooks['closes']}")
    out += _clients_lines(p)
    out += _remote_lines(p)
    out += _instances_lines(p)
    if p.get("desktop"):
        out.append(f"  {p['desktop']['label']} is built again ({p['desktop']['why']}): {p['desktop']['closes']}")
    if p["install"]["python"]:
        out.append("Lighthouse is installed again (pip): its dependencies changed")
    if p["install"]["packages"]:
        out.append("pnpm install: the lockfile changed")
    c = p.get("check")
    if c:
        out.append(f"The go-live check first: {c['tests']} of {c['of']} tests, about {c['minutes']} min")
    if p.get("running"):
        out.append(f"An update is running ({p['running'].get('step') or p['running'].get('state')})")
    if p.get("why_not"):
        out.append(f"Can't update: {p['why_not']}")
    return "\n".join(out)


def _server_lines(p: Dict[str, Any]) -> List[str]:
    item = p.get(SERVER_UPDATE)
    if not item:
        return []
    if item["state"] == "blocked":
        return [f"  The data server update is blocked: {item['why']}"]
    if item["state"] == "current":
        return [f"  The data server on {item['machine']} is already current"]
    if item["state"] == "reconnect":
        return [f"  Check this replica's connection to the data server on {item['machine']}"]
    return [f"  The data server on {item['machine']} updates first; this replica waits for it to reconnect"]


def _backends_lines(p: Dict[str, Any]) -> List[str]:
    return ([f"  {backend_of(b['label'])} restarts ({b['why']}): {b['closes']}" for b in p.get("backends") or []]
            + [f"  {backend_of(b['label'])} stops: {b['closes']}" for b in p.get("stops") or []])


def _instances_lines(p: Dict[str, Any]) -> List[str]:
    """(I6) The other instances of the server here, for a terminal."""
    out = []
    for i in p.get(INSTANCES) or []:
        if not i.get("running"):
            out.append(f"  the instance {i['name']} here ({i['home']}): not running, nothing to restart")
        elif not i.get("same"):
            out.append(f"  the instance {i['name']} here runs from {i['checkout']}: not restarted (its own update's)"
                       + ("; its server stops and starts again with this restart" if p.get("full") else ""))
        elif p.get("full"):
            out.append(f"  the instance {i['name']} here: stopped and started again too -- every agent of it ends")
        elif instance_restarts(p):
            out.append(f"  the instance {i['name']} here: restarted the same, after this one")
    return out


def _remote_lines(p: Dict[str, Any]) -> List[str]:
    """(R4) The server's instances on other machines, for a terminal."""
    from lighthouse.core.machines import remote
    out = []
    for i in p.get(REMOTE) or []:
        where = f"the instance {i['name']} on {i['machine']}"
        if i.get("state") == "update":
            out.append(f"  {where}: {remote.words(i.get('restarts') or [])} restart there, after the server -- its "
                       "agents keep running")
        elif i.get("state") == "full":
            out.append(f"  {where}: not updated -- Lighthouse's supervisor changed ({i.get('why')}), which ends every "
                       f"agent of it there: `lighthouse server update {i['name']} --full` does it")
        elif i.get("state") == "unreachable":
            out.append(f"  {where}: not reached ({i.get('why')}) -- not updated; `lighthouse server update {i['name']}` "
                       "brings it up once it is")
    return out


def _clients_lines(p: Dict[str, Any]) -> List[str]:
    return [f"  the client here of {c['server']}" + (f" (whole: {c['full']})" if c.get("full") else "")
            + f": {c['closes']}" for c in p.get("clients") or []]


def public(p: Dict[str, Any]) -> Dict[str, Any]:
    """A plan as it is answered: what is the run's alone (`_known`) left out."""
    return {k: v for k, v in p.items() if not k.startswith("_")}


def progress_said(g: Optional[dict]) -> str:
    if not g:
        return "No update has run on this home."
    lines = [f"Update {(g.get('from') or {}).get('short', '?')} -> {(g.get('to') or {}).get('short', '?')}: "
             f"{g.get('state')}" + (f": {g['said']}" if g.get("said") else "")]
    lines += [f"  [{s['state']}] {s['label']}" + (f": {s['said']}" if s.get("said") else "")
              for s in g.get("steps") or []]
    lines.append(f"  log: {g.get('log')}")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    """The command (`_main`), a home refused under tests or a data.json that can't be read said in one line, its
    words alone -- not a traceback: the platform's update.plan passes on what it said (updates.ts)."""
    from lighthouse.core import home as homes
    try:
        return _main(argv)
    except (homes.UsersHome, homes.DataUnreadable) as exc:
        print(f"lighthouse update: {exc}", file=sys.stderr)
        return 2


def _main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="lighthouse update", description="Lighthouse onto the newer commits of its "
                                 "repository: what changes, what restarts and what that closes, said first.")
    ap.add_argument("--home", help="Lighthouse's home (default: LIGHTHOUSE_HOME, or ~/.lighthouse)")
    ap.add_argument("--plan", action="store_true", help="say what an update would do; change nothing")
    ap.add_argument("--tests", action="store_true", help="with --plan: also the go-live check's plan (slower)")
    ap.add_argument("--start", action="store_true", help="start the update on its own, and answer at once")
    ap.add_argument("--progress", action="store_true", help="the last update's progress")
    ap.add_argument("--json", action="store_true", help="answer in JSON")
    ap.add_argument("--to", help="the commit to update to (default: the newest of the branch's upstream)")
    ap.add_argument("--force", action="store_true", help="update without the go-live check")
    ap.add_argument("--apps", default="", help="installed apps to update after, their names separated by commas")
    ap.add_argument("--yes", "-y", action="store_true", help="don't ask")
    ap.add_argument("--no-fetch", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--work", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--repo", help=argparse.SUPPRESS)
    ap.add_argument("--log", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    from lighthouse.core import home as homes
    home = os.path.abspath(os.path.expanduser(a.home)) if a.home else homes.lighthouse_home()
    repo = os.path.abspath(a.repo) if a.repo else checkout()
    apps = [x for x in a.apps.split(",") if x]
    show: Callable[[Any, Callable[[Any], str]], None] = \
        lambda x, text: print(json.dumps(x, indent=1) if a.json else text(x))
    if a.work:
        return work(home, repo, a.to, a.log, a.force, apps)
    if a.progress:
        show(progress(home), progress_said)
        return 0
    if a.start:
        if not a.to:
            print("lighthouse update --start: --to names the commit, as the plan said it", file=sys.stderr)
            return 2
        got = start(home, a.to, a.force, apps, repo)
        show(got, lambda g: f"The update runs; its log: {g['log']}" if g.get("started") else f"Not started: {g['why']}")
        return 0 if got.get("started") else 1
    p = plan(home, repo, to=a.to, fetch=not a.no_fetch, tests=a.tests or not a.plan and not a.force)
    if a.plan:
        show(public(p), said)
        return 0 if not p.get("why_not") else 1
    print(said(p))
    if p.get("up_to_date") and not server_due(p) and not p.get("why_not"):
        return 0
    if p.get("why_not") or not (p.get("can") or p.get("up_to_date")) or p.get("running"):
        return 1
    if apps and p.get("homeless"):
        print(f"No home here ({home}): apps are a home's to update", file=sys.stderr)
        return 1
    if not a.yes:
        try:
            if input("Update? [y/N] ").strip().lower() not in ("y", "yes"):
                print("Not updated.")
                return 1
        except EOFError:
            return 1
    got = start(home, p["target"]["commit"], a.force, apps, repo)
    if not got.get("started"):
        print(f"Not started: {got['why']}", file=sys.stderr)
        return 1
    print(f"The update runs on its own; its log: {got['log']}" + ("" if not p.get("full") else
                                                                    " (a full restart may end this terminal's agent)"))
    last = ""
    while True:
        g = progress(home) or {}
        now = progress_said(g)
        if now != last:
            print(now, flush=True)
            last = now
        if g.get("state") in ("done", "failed") and not _going_on(g):
            if not homeless(home):                   # (32.3a) the runs left on the old rule, for the user to act on
                from .platform import old_rule_lines
                for line in old_rule_lines(home):
                    print(line, flush=True)
            return 0 if g["state"] == "done" else 1
        time.sleep(2)


def _going_on(g: Dict[str, Any]) -> bool:
    """Whether a step of an ended update goes on after it (the hook servers', the clients': `going`), its run alive."""
    if not any(s.get("state") == "running" for s in g.get("steps") or []):
        return False
    try:
        os.kill(int(g.get("pid") or 0), 0)
    except (OSError, ValueError):
        return False
    return bool(g.get("pid"))


if __name__ == "__main__":
    sys.exit(main())
