"""A run's launch on a client, made there (DESIGN.md, "Step 32", 32.3c2): run by the client's own Lighthouse -- its node
folder's run/bin/lighthouse-python, its own checkout and Python -- as a process its server's agent service starts through
that machine's supervisor, given what it needs on its standard input as JSON, answering one line of JSON.

    lighthouse-python -P -m lighthouse.agents.execution.runtime.launch_there probe
        stdin {commit, cwd, machine, make?}  ->  {"ok": true, "cwd": <its folder here>, "platform": <the window's address>}
                                  (`make`: the folder made where it is not -- a new agent's, 32.3d1)
                                          or {"refused": why, in plain words}
    lighthouse-python -P -m lighthouse.agents.execution.runtime.launch_there launch
        stdin the run: {harness, args, extra, group, cwd, channel, pid, machine, entry, name, platform, commit}
        -> the launch made here (launching.launch: the harness's probes, its settings and login read, its folder
           trusted, its instruction files, its relay -- declared on this machine's supervisor, its home the node
           folder), handed to drivers/later.py's socket (its `name`'s); {"notes", "warnings"} or {"refused": why}
    lighthouse-python -P -m lighthouse.agents.execution.runtime.launch_there tell
        stdin {name, error}  ->  the run's later.py told why it was not launched, so its terminal says it and ends

WHAT IS THE HOME'S, MADE THE CLIENT'S. LIGHTHOUSE_HOME: the node folder (this process's own: never the client's own
~/.lighthouse). LIGHTHOUSE_CONTEXT_SOCKET: the server's context service carried to the node folder (core/home.py's
`carried_socket`). LIGHTHOUSE_PLATFORM and every address of the server's platform in the run's arguments and environment
(its MCP servers' URLs): the client's window, which passes each request on to the server's platform (/mcp/<actor>,
/api/apps/*) as it is, its token included. The rest of the environment: the user's, as the script gives it (core/
machines/client.py's USER_ENV), with what the run's launch added (`extra`: what differs from the server's own).

REFUSED (`probe`), each said plainly: a client on another commit than its server's (update it: `lighthouse update` there,
or `lighthouse client restart`), or where either's is not known (a copy `serve` made says its own: client.py's
COMMIT_FILE); one whose Python lacks the agent layer's packages; one with no window (its tools reach
the server through it), or no endpoints (its context does); its folder not there.

WHAT IT WRITES HERE: only what launching.launch writes for a run on the home, here -- the harness's folder trust for
the run's own folder, made here where the home's config trusts folders ahead (its `trust`: Claude Code's ~/.claude.json
`projects[<folder>]`; Codex's is a `-c` of its command line, nothing saved) -- the server makes none for a run on a
client, whose settings files are this machine's --, the run's instruction files where the harness takes them as
files, the relay's record and logs in the node folder. Never an auth file (Codex's auth.json is read, never written),
never the client's own ~/.lighthouse.
"""

import json
import os
import sys
from typing import Any, Dict, List

from lighthouse.core import home as homes
from lighthouse.core.machines import client as C


#: what of the server's additions to a run's environment is the server's machine's alone, never a run here's: paths
#: there (a run here finds this client's own Python, checkout and `lighthouse`: the node folder's run/bin first on PATH)
SERVER_ONLY = ("PYTHONPATH", "VIRTUAL_ENV", "PYTHONHOME", "LIGHTHOUSE_PYTHON")


def node() -> str:
    """The node folder: this process's LIGHTHOUSE_HOME, as its server's agent service started it."""
    return os.path.abspath(os.environ["LIGHTHOUSE_HOME"])


def client_folder(at: str) -> str:
    """The client's own folder: <client folder>/windows/<server>/node -> <client folder>."""
    return os.path.dirname(os.path.dirname(os.path.dirname(at)))


def server_of(at: str) -> str:
    return os.path.basename(os.path.dirname(at))


def commit_here(at: str) -> str:
    """The commit this client's processes started from (its mark's, 32.2c), else its checkout's (a copy's: the one
    it was copied from, core/machines/client.py's commit_of)."""
    mark = C.mark(client_folder(at)) or {}
    if mark.get("commit"):
        return str(mark["commit"])
    return C.commit_of(C.CHECKOUT) or ""


def probe(asked: Dict[str, Any]) -> Dict[str, Any]:
    """Whether a run can be launched here (module doc's REFUSED) -> {"ok", "cwd", "platform"} or {"refused"}."""
    at = node()
    machine = str(asked.get("machine") or "this client")
    theirs, ours = str(asked.get("commit") or ""), commit_here(at)
    if not (theirs and ours):                 # (never a run on another Lighthouse than its server's: never half-working)
        return {"refused": f"can't tell whether {machine} runs the same Lighthouse as its server ("
                           f"{'its server' if not theirs else machine} says no commit): update this client (`lighthouse "
                           f"update` there, or `lighthouse client restart`), or its server from a git checkout"}
    if theirs != ours:                        # (step 34: which one is behind, as this checkout's history says)
        same = "an agent runs on a client only when it runs the same Lighthouse as its server"
        order = C.order_of(C.CHECKOUT, ours, theirs)
        if order == "newer":
            return {"refused": f"{machine} runs a newer Lighthouse ({ours[:8]}) than its server ({theirs[:8]}): {same}. "
                               f"Update the server (`lighthouse update` on it), then start the agent again"}
        if order == "apart":
            return {"refused": f"{machine} runs Lighthouse {ours[:8]} and its server {theirs[:8]}, neither an update "
                               f"of the other: {same}. Put both on one version (`lighthouse update` on each), then start "
                               f"the agent again"}
        return {"refused": f"{machine} runs an older Lighthouse ({ours[:8]}) than its server ({theirs[:8]}): {same}. "
                           f"Update this client (`lighthouse update` there, or `lighthouse client restart`), then start "
                           f"the agent again"}
    missing = C.agent_layer_missing()
    if missing:
        return {"refused": f"no agent can run on {machine}: {missing}"}
    page = C.page_of(client_folder(at), server_of(at))
    if not page:
        return {"refused": f"{machine} has no window onto its server (a client started with --no-window, or its "
                           f"window stopped): an agent's tools reach the server through it. Connect it with a window "
                           f"(`lighthouse client connect {server_of(at)}` there)"}
    if not homes.carried(at):
        return {"refused": f"{machine} serves none of its server's services (connected with --no-endpoints): an "
                           f"agent's context reaches the server through them. Connect it with endpoints "
                           f"(`lighthouse client connect {server_of(at)} --endpoints` there)"}
    cwd = os.path.expanduser(str(asked.get("cwd") or "~"))
    if asked.get("make") and os.path.isabs(cwd) and not os.path.exists(cwd):
        try:                                                  # (32.3d1: a new agent's, as its executor makes its own)
            os.makedirs(cwd, exist_ok=True)
        except OSError as exc:
            return {"refused": f"no folder {cwd} on {machine}, and it could not be made ({exc.strerror or exc})"}
    if not os.path.isabs(cwd) or not os.path.isdir(cwd):
        return {"refused": f"no folder {cwd} on {machine}"}
    return {"ok": True, "cwd": os.path.realpath(cwd), "platform": page}


def made_here(value: str, server_platform: str, window: str) -> str:
    """`value` with every address of the server's platform made the window's (module doc)."""
    return value.replace(server_platform, window) if server_platform else value


def launch(run: Dict[str, Any]) -> Dict[str, Any]:
    """The run launched here (module doc) and handed to its later.py's socket -> what to say of it."""
    from lighthouse.agents.execution.harnesses import launching
    from lighthouse.agents.execution.harnesses.executor import Machine
    from lighthouse.core.clients import supervisor as sv
    at = node()
    given = sv.supervised()                                   # (the relay is declared on this machine's supervisor)
    if given is not None:
        sv.use(sv.Client(given[0], given[1]))
    os.environ.update({"LIGHTHOUSE_HOME": at, homes.CONTEXT_ENV: homes.carried_socket(at, "context")})   # (the relay's)
    asked = probe({"commit": run.get("commit"), "cwd": run.get("cwd"), "machine": run.get("machine_name")})
    if not asked.get("ok"):
        return asked                                          # (its server says it, then tells the run's later.py)
    window = str(asked["platform"]).rstrip("/")
    server = str(run.get("platform") or "").rstrip("/")
    env: Dict[str, str] = {k: v for k, v in os.environ.items() if k in C.USER_ENV}
    env.update({k: made_here(str(v), server, window) for k, v in dict(run.get("extra") or {}).items()
                if k not in C.USER_ENV and k not in SERVER_ONLY})    # (this machine's own: never the server's)
    env["PATH"] = os.pathsep.join([os.path.join(at, "run", "bin"), *[p for p in [env.get("PATH")] if p]])
    env.update({"LIGHTHOUSE_HOME": at, homes.CONTEXT_ENV: homes.carried_socket(at, "context")})
    if "LIGHTHOUSE_PLATFORM" in env or server:
        env["LIGHTHOUSE_PLATFORM"] = window
    given_args: List[Any] = list(run.get("args") or [])
    args: List[str] = [made_here(str(a), server, window) for a in given_args]
    machine = None
    if run.get("machine"):
        m = dict(run["machine"])
        m["url"] = made_here(str(m.get("url") or ""), server, window)
        m["env"] = {k: made_here(str(v), server, window) for k, v in dict(m.get("env") or {}).items()}
        m["env"]["LIGHTHOUSE_HOME"] = at
        # its commands' PATH the run's here: this client's `lighthouse` first, then the user's own -- an executor on
        # another machine starts with the platform's few variables alone, so a command found no `lighthouse` (the gcloud
        # live check). Its executor is taken to be on this client, as its LIGHTHOUSE_HOME is (32.3d places them together)
        m["env"]["PATH"] = env["PATH"]
        machine = Machine.of(m)
    notes: List[str] = []
    if run.get("trust"):                                      # (its folder trusted here, in this machine's settings)
        from lighthouse.agents.execution import harnesses
        h = harnesses.get(str(run["harness"]))                # type: ignore[arg-type]
        try:
            args = [*(h.trust(str(asked["cwd"]), env) if h is not None else []), *args]
        except (harnesses.TrustError, OSError) as exc:
            notes.append(f"its folder not trusted ahead ({exc}): it may ask in its terminal first")
    r = launching.Run(args, [], env, run.get("group"), str(asked["cwd"]), channel=run.get("channel"),
                      pid=int(run["pid"]) if run.get("pid") else None, machine=machine)
    try:
        out = launching.launch(str(run["harness"]), r, at, entry=run.get("entry") or None)
    except launching.LaunchError as exc:
        return {"refused": str(exc)}                          # (its server says it, then tells the run's later.py)
    said: Dict[str, Any] = {"notes": [*notes, *out.notes], "warnings": list(out.warnings), "cwd": asked["cwd"],
                            "session": out.session}
    return _handed(run, {"argv": list(out.argv), "env": dict(out.env)}, said)


def _handed(run: Dict[str, Any], launch_: Dict[str, Any], said: Dict[str, Any]) -> Dict[str, Any]:
    """`launch_` handed to the run's later.py at its socket (drivers/later.py; core/home.py's `launch_socket`, for the
    run's `name`) -> `said`, or why it could not be."""
    import socket
    if not run.get("name"):
        return said
    path = homes.launch_socket(node(), str(run["name"]))
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(30)
            conn.connect(path)
            conn.sendall(json.dumps(launch_).encode())
    except OSError as exc:
        return {"refused": f"its process here took no launch ({exc}): it ended, or never started"}
    return said


def main(argv: List[str]) -> int:
    asked = json.loads(sys.stdin.read() or "{}")
    if argv[:1] == ["probe"]:
        out = probe(asked)
    elif argv[:1] == ["launch"]:
        out = launch(asked)
    elif argv[:1] == ["tell"]:                                # (its server could not launch it: its later.py told why)
        out = _handed(asked, {"error": str(asked.get("error") or "not launched")}, {"told": True})
    else:
        out = {"refused": f"launch_there: {' '.join(argv) or 'nothing'} asked: probe or launch"}
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()
    return 0 if not out.get("refused") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
