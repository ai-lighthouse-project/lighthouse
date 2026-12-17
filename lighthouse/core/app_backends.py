"""The shipped apps' backends a home's supervisor runs: what code each runs, and those to restart or stop as Lighthouse's
code changes under them -- `lighthouse update` for this home (lighthouse/cli/update.py), and the machines service for a
home it started on another machine (lighthouse/core/machines/servers.py), so the two do alike. Standard library, git and
core's supervisor client.

WHAT A BACKEND RUNS (`code_of`): a shipped app's (apps/<folder>/app.toml with a [backend] command) code, as one hash of
the files it runs -- a Node backend's package and the workspace packages it depends on (bundled into what it runs), a
Python one's parts and those they depend on, by the map of parts (restarts.py's Parts; none: its folder and lighthouse/)
-- at a commit (Tree), or as the files of a folder are now (WorkTree: what a copy of it carries).

WHICH RESTART (`decide`): each running shipped backend whose code differs from the new code -- what it runs read off
<home>/run/app_backends.json ({app: {pid, code}}, as the last update left it) where its pid is the same, else as the
caller says (`runs`: the code it started on, or None: unknown, it restarts as "stale"); stopped, each running backend
whose app is no longer shipped or installed. `apply` restarts them by the supervisor (the platform's stream attaches
to the new process) and stops those, and keeps what each now runs.

    Tree(repo, rev) / WorkTree(folder, files)   files -> blobs; texts(paths)
    shipped(tree)                    {name: {name, label, folder, command}}
    code_of(tree, app, parts)        its hash; code_files(...) the files
    running_backends(home)           {app: {process, pid, started}}
    known(home) / keep_known(home, k)   <home>/run/app_backends.json
    installed_names(home)            the apps installed (and LIGHTHOUSE_APPS_PATH's)
    decide(running, known, at_target, code, runs, there)   -> (restarts, stops, known after)
    apply(home, restarts, stops, known, say)   -> what failed (labels); BackendsUnreachable: no supervisor answered
    shipped_codes(tree, parts)       each shipped app with its backend's code -- what a copy of `tree` runs
    after_copy(home, plan)           on a home whose code is a copy (servers.py): its backends restarted as the new copy
                                     needs, the copy's time kept"""

import hashlib
import json
import os
import subprocess
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from lighthouse.core.restarts import Parts, _git as git

try:
    import tomllib
except ModuleNotFoundError:                                          # (Python 3.10)
    tomllib = None  # type: ignore[assignment]

#: what restarting a shipped app's backend closes, and why it restarts; what stopping one whose app is gone closes
BACKEND_CLOSES = "Its open windows reconnect; a call to it at that moment fails."
BACKEND_WHY = {"changes": "its code changes", "stale": "it still runs the code of before an earlier update"}
GONE_CLOSES = "Its app is no longer shipped or installed."
#: a package's files that are not what its backend runs
NOT_RUN_FOLDERS = ("test", "tests", "e2e", "__tests__", "examples")
NOT_RUN_ENDS = (".md", ".test.ts", ".test.tsx", ".test.mjs", ".spec.ts")
#: seconds a restarted backend has to run again, and a stopped one to end
BACKEND_BACK = 30


class BackendsUnreachable(Exception):
    """The home's supervisor did not answer: no backend restarted or stopped."""


class Tree:
    """A commit's files, as git has them: {path: blob}, and their text."""

    def __init__(self, repo: str, rev: str):
        self.repo, self.rev = repo, rev
        self.blobs: Dict[str, str] = {}
        for line in git(repo, "ls-tree", "-r", "--full-tree", rev).splitlines():
            meta, _, path = line.partition("\t")
            kind = meta.split()
            if len(kind) == 3 and kind[1] == "blob":
                self.blobs[path] = kind[2]

    def texts(self, paths: List[str]) -> Dict[str, str]:
        """The text of each of `paths` at the commit (git cat-file, once)."""
        paths = [p for p in paths if p in self.blobs]
        if not paths:
            return {}
        done = subprocess.run(["git", "-C", self.repo, "cat-file", "--batch"], capture_output=True,
                              input="".join(f"{self.blobs[p]}\n" for p in paths).encode())
        out, data, at = {}, done.stdout, 0
        for p in paths:
            head_end = data.index(b"\n", at)
            size = int(data[at:head_end].split()[2])
            out[p] = data[head_end + 1:head_end + 1 + size].decode("utf-8", "replace")
            at = head_end + 1 + size + 1
        return out


class WorkTree(Tree):
    """A folder's `files` (relative paths) as they are now -- what a copy of it carries --, each by the blob git would
    make of it (`git hash-object`: a file unchanged since a commit has that commit's blob), its text read off disk."""

    def __init__(self, folder: str, files: Iterable[str]):
        self.repo, self.rev = folder, ""
        paths = [f for f in files if os.path.isfile(os.path.join(folder, f))]
        done = subprocess.run(["git", "hash-object", "--no-filters", "--stdin-paths"], cwd=folder,
                              input="".join(f"{p}\n" for p in paths), capture_output=True, text=True, check=True)
        self.blobs = dict(zip(paths, done.stdout.split()))

    def texts(self, paths: List[str]) -> Dict[str, str]:
        out = {}
        for p in paths:
            if p in self.blobs:
                with open(os.path.join(self.repo, p), encoding="utf-8", errors="replace") as fh:
                    out[p] = fh.read()
        return out


def shipped(tree: Tree) -> Dict[str, Dict[str, Any]]:
    """The apps Lighthouse ships at the tree's commit (apps/<folder>/app.toml): {name: {name, label, folder, command}} --
    `command` its backend's, [] for one with none."""
    manifests = [p for p in tree.blobs if p.startswith("apps/") and p.count("/") == 2 and p.endswith("/app.toml")]
    out: Dict[str, Dict[str, Any]] = {}
    for path, text in tree.texts(manifests).items():
        try:
            m = tomllib.loads(text) if tomllib else {}
        except ValueError:
            continue
        folder = os.path.dirname(path)
        name = str(m.get("name") or os.path.basename(folder))
        command = [str(c) for c in ((m.get("backend") or {}).get("command") or [])]
        out[name] = {"name": name, "label": str(m.get("label") or name), "folder": folder, "command": command}
    return out


def runs_node(app: Dict[str, Any]) -> bool:
    return bool(app["command"]) and os.path.basename(app["command"][0]) == "node"


def not_run(path: str) -> bool:
    """A file of a package that is not what its backend runs: a test, an example, a document."""
    return any(f"/{d}/" in f"/{path}" for d in NOT_RUN_FOLDERS) or path.endswith(NOT_RUN_ENDS)


def node_folders(tree: Tree, app: Dict[str, Any]) -> List[str]:
    """A Node backend's code: its package (the folder of the package.json nearest the file it runs) and the workspace
    packages that one depends on, at any depth -- each bundled into what it runs."""
    run = app["command"][1] if len(app["command"]) > 1 else ""
    here = os.path.normpath(os.path.join(app["folder"], os.path.dirname(run)))
    while here.startswith(app["folder"]) and f"{here}/package.json" not in tree.blobs:
        here = os.path.dirname(here)
    if not here.startswith(app["folder"]):
        return [app["folder"] + "/"]
    packages = {}
    for path, text in tree.texts([p for p in tree.blobs if p.endswith("/package.json")]).items():
        try:
            packages[path[:-len("/package.json")]] = json.loads(text)
        except ValueError:
            continue
    by_name = {str(d.get("name")): folder for folder, d in packages.items() if d.get("name")}
    seen, todo = set(), [here]
    while todo:
        folder = todo.pop()
        if folder in seen:
            continue
        seen.add(folder)
        for dep, version in ((packages.get(folder) or {}).get("dependencies") or {}).items():
            if str(version).startswith("workspace:") and dep in by_name:
                todo.append(by_name[dep])
    return sorted(f + "/" for f in seen)


def code_files(tree: Tree, app: Dict[str, Any], parts: Optional[Parts]) -> List[str]:
    """What a shipped app's backend runs, as files of the tree: a Node backend's packages (`node_folders`); a Python
    one's parts and every part they depend on, as the map of parts declares (no map: its folder and lighthouse/)."""
    if runs_node(app):
        folders = tuple(node_folders(tree, app))
        return sorted(f for f in tree.blobs if f.startswith(folders) and not not_run(f))
    if parts is None:
        return sorted(f for f in tree.blobs if f.endswith(".py") and f.startswith((app["folder"] + "/", "lighthouse/"))
                      and not not_run(f))
    own = {n for n in parts.names if n == f"app.{app['name']}" or n.startswith(f"app.{app['name']}.")}
    closure = {n for n in parts.closure(own) if not n.endswith(".panel")}
    return sorted(f for f in tree.blobs if f.endswith(".py") and not not_run(f) and parts.part_of(f) in closure)


def code_of(tree: Tree, app: Dict[str, Any], parts: Optional[Parts]) -> str:
    """What a shipped app's backend runs at the tree's commit, as one hash: its files' (code_files) paths and blobs."""
    h = hashlib.sha256()
    for f in code_files(tree, app, parts):
        h.update(f"{tree.blobs[f]} {f}\n".encode())
    return h.hexdigest()[:16]


def backends_file(home: str) -> str:
    from lighthouse.core import home as homes
    return os.path.join(homes.run(home, make=True), "app_backends.json")


def known(home: str) -> Dict[str, Dict[str, Any]]:
    """What each shipped app's backend runs, as the last update left it: {app: {pid, code}}."""
    try:
        with open(backends_file(home), encoding="utf-8") as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def keep_known(home: str, kept: Dict[str, Dict[str, Any]]) -> None:
    path = backends_file(home)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(kept, fh, indent=1)
    os.replace(path + ".tmp", path)


def running_backends(home: str) -> Dict[str, Dict[str, Any]]:
    """The apps' backends the home's supervisor runs: {app: {process, pid, started}} ({} where none runs)."""
    try:
        from lighthouse.core.clients import supervisor as sv
        if sv.running(home) is None:
            return {}
        client = sv.connect(home)
        try:
            listed = client.list()
        finally:
            client.close()
    except Exception:  # noqa: BLE001 - no supervisor to ask: none runs
        return {}
    out = {}
    for p in listed:
        labels = p.get("labels") or {}
        if labels.get("kind") == "app" and labels.get("app") and p.get("state") in ("running", "waiting", "stopping"):
            out[str(labels["app"])] = {"process": p["name"], "pid": p.get("pid"), "started": p.get("started") or 0}
    return out


def installed_names(home: str) -> Set[str]:
    """The apps installed in the home, and in LIGHTHOUSE_APPS_PATH's folders: each a folder holding an app.toml (the
    platform's finding)."""
    names: Set[str] = set()
    folders = [os.path.join(home, "apps")] + [f for f in os.environ.get("LIGHTHOUSE_APPS_PATH", "").split(os.pathsep) if f]
    for folder in folders:
        try:
            entries = sorted(os.listdir(folder))
        except OSError:
            continue
        for entry in entries:
            manifest = os.path.join(folder, entry, "app.toml")
            if not os.path.isfile(manifest):
                continue
            try:
                with open(manifest, "rb") as fh:
                    names.add(str((tomllib.load(fh) if tomllib else {}).get("name") or entry))
            except (OSError, ValueError):
                names.add(entry)
    return names


def started_after(repo: str, tree: Tree, app: Dict[str, Any], parts: Optional[Parts], started: float) -> bool:
    """Whether a backend started at `started` runs the files on disk: started after each last changed -- the file a
    Node backend runs (its build's), a Python one's own files."""
    if runs_node(app):
        files = [os.path.join(app["folder"], app["command"][1])] if len(app["command"]) > 1 else []
    else:
        files = code_files(tree, app, parts)
    newest = 0.0
    for f in files:
        try:
            newest = max(newest, os.stat(os.path.join(repo, f)).st_mtime)
        except OSError:
            continue
    return started >= newest


def decide(running: Dict[str, Dict[str, Any]], kept: Dict[str, Dict[str, Any]], at_target: Dict[str, Dict[str, Any]],
           code: Callable[[str, Dict[str, Any]], str], runs: Callable[[str, Dict[str, Any]], Optional[str]],
           there: Set[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """The running backends to restart, those to stop, and what each shipped one runs after (the module doc's WHICH
    RESTART): `running` the supervisor's (running_backends), `kept` app_backends.json's, `at_target` the apps shipped
    after (shipped), `code(name, app)` the code one runs after, `runs(name, proc)` the code one runs now where `kept`
    doesn't say (None: unknown), `there` every app shipped or installed after -> (restarts [{name, label, closes, why,
    process, pid}], stops [{name, label, closes, process, pid}], known {app: {pid, code}})."""
    restarts_, known_after = [], {}
    for name, proc in sorted(running.items()):
        app = at_target.get(name)
        if app is None or not app["command"]:
            continue                                     # (an installed app's: `lighthouse apps update` updates it)
        after = code(name, app)
        was = kept.get(name) or {}
        now = was.get("code") if was.get("pid") == proc["pid"] else runs(name, proc)
        known_after[name] = {"pid": proc["pid"], "code": after}
        if now != after:
            restarts_.append({"name": name, "label": app["label"], "closes": BACKEND_CLOSES,
                              "why": BACKEND_WHY["changes" if now else "stale"],
                              "process": proc["process"], "pid": proc["pid"]})
    stops = [{"name": n, "label": n[:1].upper() + n[1:], "closes": GONE_CLOSES, "process": p["process"],
              "pid": p["pid"]} for n, p in sorted(running.items()) if n not in there]
    return restarts_, stops, known_after


def backend_of(label: str) -> str:
    """"Chat's backend", "Sandboxes' backend"."""
    return f"{label}' backend" if label.endswith("s") else f"{label}'s backend"


def apply(home: str, restarts_: List[Dict[str, Any]], stops: List[Dict[str, Any]], kept: Dict[str, Any],
          say: Callable[[str], None]) -> List[str]:
    """`restarts_` restarted -- each by the supervisor, so the platform attaches to the new process -- and `stops`
    stopped; what each shipped backend now runs kept (`kept`, decide's known after, into app_backends.json) -> each
    not done, as "<label>'s backend". BackendsUnreachable: the supervisor didn't answer (nothing done)."""
    from lighthouse.core.clients import supervisor as sv
    kept = dict(kept)
    failed: List[str] = []
    try:
        client = sv.connect(home)
    except Exception as exc:  # noqa: BLE001 - said by the caller
        raise BackendsUnreachable(str(exc)) from exc
    try:
        listed = {x["name"]: x for x in client.list()}
        for b in restarts_:
            now = listed.get(b["process"])
            if not now or now.get("pid") != b["pid"]:              # (started again meanwhile: on the new code)
                if now and now.get("pid"):
                    kept[b["name"]] = {**kept.get(b["name"], {}), "pid": now["pid"]}
                continue
            say(f"restarting {backend_of(b['label'])} ({b['process']}, pid {b['pid']})")
            client.restart(b["process"])
            pid = new_pid(client, b["process"], b["pid"])
            if pid is None:
                failed.append(backend_of(b["label"]))
                kept.pop(b["name"], None)
            else:
                kept[b["name"]] = {**kept.get(b["name"], {}), "pid": pid}
        for b in stops:
            say(f"stopping {backend_of(b['label'])} ({b['process']}, pid {b['pid']}): its app is gone")
            try:
                client.stop(b["process"])
                client.wait(b["process"], BACKEND_BACK)
                client.collect(b["process"])
            except Exception as exc:  # noqa: BLE001 - said, and the rest done
                say(f"  not stopped: {exc}")
                failed.append(backend_of(b["label"]))
    finally:
        client.close()
    keep_known(home, kept)
    return failed


def new_pid(client: Any, process: str, old: Any) -> Optional[int]:
    """The pid of `process` once the supervisor runs it again, not as `old`; None if not in BACKEND_BACK s."""
    end = time.monotonic() + BACKEND_BACK
    while time.monotonic() < end:
        now = next((x for x in client.list() if x["name"] == process), None)
        if now and now.get("state") == "running" and now.get("pid") and now["pid"] != old:
            return int(now["pid"])
        time.sleep(0.2)
    return None


# ---------------------------------------------------------------------------------------------------- a copy's home

#: on a home whose code is a copy (servers.py: no git there), when its code was last copied in: a file touched then
COPIED = "lighthouse_copied"


def shipped_codes(tree: Tree, parts: Optional[Parts]) -> Dict[str, Dict[str, Any]]:
    """Each app shipped in `tree` -> {name: {name, label, folder, command, code}}: `code` its backend's (code_of), ""
    for one with none -- what a copy of the tree runs, said to the machine it goes to (`after_copy`)."""
    return {n: {**a, "code": code_of(tree, a, parts) if a["command"] else ""} for n, a in shipped(tree).items()}


def after_copy(home: str, plan: Dict[str, Any], say: Callable[[str], None] = lambda _: None) -> Dict[str, Any]:
    """On a machine whose home's code was just copied in anew (servers.py, run there by the new copy): with `plan`'s
    `update` (its home ran through the copy), the backends of `plan`'s `apps` (shipped_codes', after the copy) restarted
    and stopped as `decide` says -- what one runs that app_backends.json doesn't keep: `plan`'s `old` code for it (the
    copy before's shipped_codes, {name: code}) if it started after that copy (<home>/run/lighthouse_copied), else unknown;
    then, update or not, that copy's time kept (now) -> {restarted, stopped, failed: [labels], said: [lines]}."""
    from lighthouse.core import home as homes
    marker = os.path.join(homes.run(home, make=True), COPIED)
    out: Dict[str, Any] = {"restarted": [], "stopped": [], "failed": [], "said": []}
    if plan.get("update"):
        try:
            copied: Optional[float] = os.stat(marker).st_mtime
        except OSError:
            copied = None
        old = plan.get("old") or {}
        apps = plan.get("apps") or {}

        def runs(name: str, proc: Dict[str, Any]) -> Optional[str]:
            return old.get(name) if copied is not None and float(proc.get("started") or 0) >= copied else None

        running = running_backends(home)
        restarts_, stops, kept = decide(running, known(home), apps, lambda name, app: str(app.get("code") or ""),
                                        runs, set(apps) | installed_names(home))
        if running:
            def told(line: str) -> None:
                out["said"].append(line)
                say(line)
            try:
                out["failed"] = apply(home, restarts_, stops, kept, told)
            except BackendsUnreachable as exc:
                out["failed"] = [f"every backend (the supervisor didn't answer: {exc})"]
        out["restarted"] = [backend_of(b["label"]) for b in restarts_]
        out["stopped"] = [backend_of(b["label"]) for b in stops]
    with open(marker, "a", encoding="utf-8"):
        pass
    os.utime(marker)
    return out
