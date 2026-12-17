"""A Lighthouse home on a machine listed (DESIGN.md, "Step 27", 1): a main of its own there, which a window on this
machine connects to (27.2). Each start and stop a job, as adding a machine is (jobs.py's Job: steps, what it asks).
Standard library, lighthouse.core and lighthouse.utils alone.

    Servers(jobs, home)
      serve(name, home, port, to)   Lighthouse started on machine `name` -> its job: Node and Python checked there, this
                         machine's Lighthouse checkout copied in (git's files, to `to`, else <its home folder>/lighthouse;
                         something there already: the job asks, as an add's copy does -- into it is an update),
                         installed there (a venv, `pip install -e .`), its page built (`node build.mjs`), and its home
                         `home` started (`lighthouse --home <home> start --port <port>`); its address read, and kept
      unserve(name)      -> its job: Lighthouse stopped there (`lighthouse --home <home> stop --all`), its record dropped;
                         its folders stay
      servers()          each kept, with whether its home answers now (`state`: running | stopped | unreachable), and
                         the name this machine is lent to it by (`lent`), if it is
      record(name)       one kept, or None
      lend(name, named)  (27.3) -> its job: this machine lent to the home on `name` (LENDING)
      unlend(name)       (27.3) -> its job: taken back -- what the way back runs here for it ended at once
      join(name, home, code)
                         (step 32.1) -> its job: the home already running on `name` -- not started from here -- kept
                         as JOINED, for this machine to be a client of it (lighthouse client connect)

AN UPDATE (serve again, its home running there -- its supervisor runs): what restarts there is what `lighthouse update`
would restart for the same change (lighthouse/core/restarts.py): the files of this checkout changed since the commit kept
for it, against this checkout's map of parts -- the services whose code they are in, then the platform, by `lighthouse
restart --<service> ... --web`, the agents going on. The supervisor's own code changed: refused before anything is
copied (that is a full restart, which ends every agent there: Stop, then start it again). No commit kept for that home
(or one this checkout no longer has): every service restarted. A home not running there: started. Then its apps'
backends, as `lighthouse update` does them (lighthouse/core/app_backends.py): each app's backend code is read here off what is
copied and kept in the record (`backends`); there, the new copy's after_copy restarts each running backend whose code
it doesn't run (what one runs: as app_backends.json keeps it, else the code kept for the copy before if it started after
that copy, else unknown -- it restarts), and stops one whose app is gone.

LENDING (27.3: the user's choice, per home, off until asked). The home there cannot reach this machine (a Mac behind a
router); this machine's link to it can carry connections the other way (lighthouse/core/link/back.py: its far end's
run/back.sock, answered by the machines service here only while lent -- service.py). Lending lists this machine there
(`lighthouse machines add <as> --home <its folder here> -- <python> -m lighthouse.core.link.back <that socket> python3`), so
the home there reaches it as any machine (step 23): its supervisor started here in <home>/windows/<machine>/node, the
apps placed on it copied there and run. What that grants: anything of that home -- its agents too -- may run commands
here as this machine's user. Taking it back ends at once what the way back runs here, refuses it again, removes the
machine there (if lending listed it), and stops that folder's supervisor here, with what it ran.

JOINED (step 32.1: a client, DESIGN.md "Step 32"). A home this machine did not start -- one already running there --
is joined: its address read from its run/address.json, its code folder from what its own `lighthouse` runs (its
agents/bin/lighthouse: the Python of <code>/.venv), else `code` as said, else ~/lighthouse -- and kept as `joined`, so that
lending works as for a home started from here. A joined home is never stopped from here (`unserve` refuses it): this
machine only leaves it (unlend).

KEPT in <home>/servers.json (0600): {"servers": {machine: {code, home, port, address, started, commit, backends,
lent?, joined?, there?, sockets?}}} -- `address` the platform's there (http://127.0.0.1:<port>, as its run/address.json
says it), (a joined one's) `there` its folder's path there and `sockets` its services' sockets there (32.2a),
`commit` the checkout's here when it was copied, `backends` {app: its backend's code} as copied, `lent` {as, node,
since} while this machine is lent to it, `joined` true for one joined, not started. Only what it started it stops."""
import json
import os
import posixpath
import re
import shlex
import signal
import socket
import subprocess
import threading
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from lighthouse.core import app_backends as A, home as homes, restarts as R
from lighthouse.utils import rpc

from . import client, copying, kinds as K, runner as run

FILE = "servers.json"
#: Lighthouse's home there, where none is said: the standard one, as a main's
DEFAULT_HOME = "~/.lighthouse"
#: the platform's port there, where none is said: the standard one
DEFAULT_PORT = 4200
#: the oldest Node the platform runs on, and the oldest Python Lighthouse's own code does
NODE = (22, 13)
PYTHON = (3, 11)
#: seconds installing may take (a venv and its packages), and building the page (its workspace installed first)
INSTALL_WAIT = 1800
BUILD_WAIT = 1800
#: seconds starting Lighthouse there may take (its supervisor, its services, the platform answering)
START_WAIT = 300
#: seconds the look whether a home answers may take, and how long its answer is kept
STATE_WAIT = 60
STATE_KEPT = 20
#: (27.3) seconds a lending waits for the home there to reach this machine, and between its looks; and those stopping
#: what it ran here waits for its supervisor to end before killing it
LEND_WAIT = 120
LENT_TICK = 3.0
NODE_STOP_WAIT = 15.0

#: what the check runs there: Node's and Python's versions, and the user's home folder
CHECK = r"""v=$(node --version 2>/dev/null || true)
p=$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>/dev/null || true)
printf '%s\n%s\n%s\n' "${v#v}" "$p" "$HOME"
"""
#: what installing runs there, in the copy ($1): its venv made (once), Lighthouse installed into it
INSTALL = r"""set -e
cd "$1"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q --disable-pip-version-check -e . 2>&1 | tail -n 20
"""
#: what building runs there: the workspace installed and the platform and its page built
BUILD = r"""set -e
cd "$1"
node build.mjs 2>&1 | tail -n 20
"""
#: what Lighthouse is started through there: Python that execs its arguments in the user's login shell's environment, as
#: a terminal there has it -- the command's over the machine's link is a bare one (no ~/.local/bin, no
#: ~/.npm-global/bin), so its agent service found no harness to start an agent on, and none of the API keys the user's
#: shell sets (the desktop app's loginEnv, frontend/desktop/src/platform.ts, does the same on this machine). What this
#: start sets (LIGHTHOUSE_HOME) kept over the shell's; the shell failing, or saying nothing readable: the environment as is
MOVE_PROGRESS_ENV = "LIGHTHOUSE_MOVE_PROGRESS"
MOVE_PROGRESS_PREFIX = "lighthouse move step: "

LOGIN_ENV = r"""import os, subprocess, sys
mark = "__lighthouse_env__"
env = dict(os.environ)
try:
    got = subprocess.run([os.environ.get("SHELL") or "/bin/sh", "-ilc", "printf %s; env -0; printf %s" % (mark, mark)],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
    parts = got.stdout.decode("utf-8", "replace").split(mark)
    if got.returncode == 0 and len(parts) >= 3:
        env = dict(line.split("=", 1) for line in parts[1].split("\0") if line.find("=") > 0)
        env.update({k: os.environ[k] for k in ("LIGHTHOUSE_HOME", "LIGHTHOUSE_MOVE_PROGRESS") if k in os.environ})
        env["PWD"] = os.getcwd()
except (OSError, subprocess.SubprocessError):
    pass
os.execve(sys.argv[1], sys.argv[1:], env)
"""
#: Python run there: whether a home's supervisor runs -- the process its run/supervisor.pid names ($1) -> "running", or
#: "stopped" (no such file, none such process)
SUPERVISED = r"""import json, os, sys
try:
    os.kill(int(json.load(open(sys.argv[1]))["pid"]), 0)
    print("running")
except PermissionError:
    print("running")
except Exception:
    print("stopped")
"""
#: whether the home there runs (its supervisor does): "running" or "stopped" -- an update's restart, or a start
RUNNING = r"""h=$(eval echo "$1")
python3 -c """ + shlex.quote(SUPERVISED) + r""" "$h/run/supervisor.pid"
"""
#: what starting runs there: the name the machine is listed by here ($4) kept as what the home calls its own machine
#: (<home>/machine.json: the platform's machines/ ownLabel, so a window onto it names it so, not "This Mac"), then the
#: home started -- or, its supervisor running already (an update), what the change restarts ($5: `lighthouse restart`'s
#: --<service> ... --web, the module doc's AN UPDATE) started again on the new code --, in the login shell's environment
#: (LOGIN_ENV), its output to a log of its own (so nothing of it holds the connection this runs over), what it said
#: shown, then the address it serves at
START = r"""cd "$1" || exit 1
h=$(eval echo "$2")
mkdir -p "$h/logs"
python3 -c 'import json, sys; open(sys.argv[1], "w").write(json.dumps({"name": sys.argv[2]}) + "\n")' \
  "$h/machine.json" "$4" || exit 1
what=$5
[ "$(python3 -c """ + shlex.quote(SUPERVISED) + r""" "$h/run/supervisor.pid")" = running ] || what=
LIGHTHOUSE_HOME="$h" .venv/bin/python -c """ + shlex.quote(LOGIN_ENV) + r""" .venv/bin/lighthouse --home "$h" restart \
  $what --port "$3" --no-open </dev/null >"$h/logs/server-start.log" 2>&1
code=$?
tail -n 20 "$h/logs/server-start.log"
[ $code -eq 0 ] || exit $code
python3 -c 'import json, sys; print(json.dumps(json.load(open(sys.argv[1]))))' "$h/run/address.json"
"""
#: what runs there after the start, in the new copy: its apps' backends restarted as its code needs (core's
#: app_backends.after_copy, by the copy's own Python; $3 its plan, JSON) -> its answer, a JSON line
BACKENDS = r"""cd "$1" || exit 1
h=$(eval echo "$2")
.venv/bin/python -c 'import json, sys
from lighthouse.core import app_backends as B
print(json.dumps(B.after_copy(sys.argv[1], json.loads(sys.argv[2]))))' "$h" "$3"
"""
#: what stopping runs there: everything of that home stopped
STOP = r"""cd "$1" || exit 1
h=$(eval echo "$2")
LIGHTHOUSE_HOME="$h" .venv/bin/lighthouse --home "$h" stop --all </dev/null 2>&1 | tail -n 20
"""
#: whether the home there answers: its address file, and its platform asked
STATE = r"""h="$1"
case "$h" in "~") h="$HOME";; "~/"*) h="$HOME/${h#??}";; esac
[ -f "$h/run/address.json" ] || { echo stopped; exit 0; }
node -e '
const a = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"));
const u = (a.url || a.address || "").replace(/\/$/, "");
fetch(u + "/api/home", {signal: AbortSignal.timeout(10000)}).then(
  (r) => console.log(r.ok ? "running " + u : "stopped"), () => console.log("stopped"));
' "$h/run/address.json"
"""
#: (27.3) what the home there lists by a name (`lighthouse machines list --json` on stdin): "ours" (a machine reached the
#: way back, back.py), "taken" (another), or "free"; with --state, that machine's link's state ("reachable", or what
#: it is and why)
LISTED = r"""import json, sys
name = sys.argv[1]
state = sys.argv[2:] == ["--state"]
node = sys.argv[2] if len(sys.argv) > 2 and not state else None
for e in json.load(sys.stdin):
    if e.get("name") == name:
        if state:
            s = e.get("link") or {}
            print(s.get("state") or "connecting", s.get("why") or "")
        else:
            ours = "lighthouse.core.link.back" in (e.get("reach") or []) and (node is None or e.get("home") == node)
            print("ours" if ours else "taken")
        break
else:
    print("free")
"""
#: (27.3) lending this machine to the home there: listed there as $3, its Lighthouse folder here $4, reached the way back
#: through its link's far end's socket $5 -- one listed so before replaced, another machine of that name refused (3);
#: $6 "client" (32.3d1): listed as a client of that home (`machines add --client`), as a client's join lends it
LEND = r"""cd "$1" || exit 1
h="$2"
case "$h" in "~") h="$HOME";; "~/"*) h="$HOME/${h#??}";; esac
was=$(.venv/bin/lighthouse --home "$h" machines list --json | python3 -c """ + shlex.quote(LISTED) + r""" "$3" "$4") || exit 1
[ "$was" = taken ] && { echo "the home there lists another machine named $3"; exit 3; }
[ "$was" = ours ] && .venv/bin/lighthouse --home "$h" machines remove "$3" >/dev/null 2>&1
nowin=""                                         # (1.8: $7, no window here -- said where its lighthouse knows how)
[ -n "$7" ] && .venv/bin/lighthouse machines add --help 2>&1 | grep -q -- --no-window && nowin=--no-window
.venv/bin/lighthouse --home "$h" machines add "$3" --home "$4" ${6:+--client} $nowin -- "$1/.venv/bin/python" \
  -m lighthouse.core.link.back "$5" python3 2>&1 | tail -n 5
if [ -n "$nowin" ]; then echo "listed with no window"; fi
"""
#: (27.3) the state there of the machine listed as $3 (LISTED --state)
LENT = r"""cd "$1" || exit 1
h="$2"
case "$h" in "~") h="$HOME";; "~/"*) h="$HOME/${h#??}";; esac
.venv/bin/lighthouse --home "$h" machines list --json | python3 -c """ + shlex.quote(LISTED) + r""" "$3" --state
"""
#: (27.3) this machine no longer lent: the machine listed there as $3 removed, if it is the one lending made -> on
#: stdout, what it was there (LISTED's word); what removing it said, on stderr
UNLEND = r"""cd "$1" || exit 1
h="$2"
case "$h" in "~") h="$HOME";; "~/"*) h="$HOME/${h#??}";; esac
was=$(.venv/bin/lighthouse --home "$h" machines list --json | python3 -c """ + shlex.quote(LISTED) + r""" "$3" "$4") || exit 1
if [ "$was" = ours ]; then .venv/bin/lighthouse --home "$h" machines remove "$3" >&2 || exit 1; fi
echo "$was"
"""


#: (step 32.1) a home running there, joined: its code folder ($2 as said, else what its agents/bin/lighthouse runs: the
#: Python of <code>/.venv, else ~/lighthouse) said as `code <folder>`, its folder's path there as `home <path>`, (32.2a)
#: its services' sockets as its own Lighthouse places them (a temporary file where its run/ path is too long) as
#: `sockets {name: path}` -- none from a Lighthouse too old to say -- then its run/address.json on one line
JOIN = r"""h="$1"
case "$h" in "~") h="$HOME";; "~/"*) h="$HOME/${h#??}";; esac
[ -f "$h/run/address.json" ] || { echo "no Lighthouse home runs at $h there (no run/address.json)"; exit 3; }
code="$2"
if [ -z "$code" ] && [ -f "$h/agents/bin/lighthouse" ]; then
  py=$(sed -n 's/^exec \([^ ]*\) .*/\1/p' "$h/agents/bin/lighthouse" | head -n 1)
  [ -n "$py" ] && code=$(dirname "$(dirname "$(dirname "$py")")")
fi
[ -n "$code" ] || code="$HOME/lighthouse"
case "$code" in "~") code="$HOME";; "~/"*) code="$HOME/${code#??}";; esac
[ -x "$code/.venv/bin/lighthouse" ] || {
  echo "no Lighthouse at $code there (no .venv/bin/lighthouse): say where with --code"; exit 4; }
echo "code $code"
echo "home $h"
"$code/.venv/bin/python" -c 'import json, sys
from lighthouse.core import home as g
h = sys.argv[1]
print("id " + g.home_id(h))
print("sockets " + json.dumps({"context": g.context_socket(h), "agents": g.agents_socket(h), "log": g.log_socket(h)}))
' "$h" 2>/dev/null || true
python3 -c 'import json, sys; print(json.dumps(json.load(open(sys.argv[1]))))' "$h/run/address.json"
"""


def path_of(home: str) -> str:
    return os.path.join(home, FILE)


def _home_there(home: Optional[str]) -> str:
    """Lighthouse's home on a machine as said, DEFAULT_HOME where none is -- under tests, one that is the user's own as it
    reads here refused (core/home.py's `refused`; rpc.Invalid, said): a test's machines are this one, reached as another
    is, so their ~/.lighthouse is the user's."""
    home = (home or "").strip() or DEFAULT_HOME
    try:
        homes.refused(os.path.expanduser(home))
    except homes.UsersHome as exc:
        raise rpc.Invalid(str(exc)) from None
    return home


def _version(text: str) -> Tuple[int, ...]:
    try:
        return tuple(int(x) for x in text.strip().split(".")[:3])
    except ValueError:
        return ()


def _shipped_codes(source: str) -> Optional[Dict[str, Any]]:
    """Each app this checkout ships, with its backend's code as a copy carries it (core's app_backends.shipped_codes
    over the files copied, by this checkout's map of parts); None where they can't be read (no git here)."""
    try:
        _, files = copying.files_of(source)
        return A.shipped_codes(A.WorkTree(source, files), R.parts_at(source, "HEAD"))
    except Exception:  # noqa: BLE001 - unread: its backends left as they run, and said so
        return None


def _words(names: List[str]) -> str:
    """Services by `lighthouse restart`'s names, in words: "the agent service and the platform"."""
    said = {name: what for name, what, *_ in (*R.SERVICES, R.WEB)}
    words = [said.get(n, n) for n in names]
    return ", ".join(words[:-1]) + (" and " if len(words) > 1 else "") + words[-1] if words else "nothing"


def _said(ran: Any, most: int = 600) -> str:
    """What a command said, its last lines: stdout and stderr both."""
    text = ((ran.out or b"") + (ran.err or b"")).decode("utf-8", "replace").strip()
    return text[-most:] if text else f"exit {ran.code}"


def address_of(text: str) -> Optional[str]:
    """The address a home's run/address.json says (its last JSON line, among what came before it) -> it, or None."""
    for line in reversed((text or "").strip().splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            got = json.loads(line)
        except ValueError:
            continue
        url = got.get("url") or got.get("address") if isinstance(got, dict) else None
        if isinstance(url, str) and url.startswith("http"):
            return url.rstrip("/")
    return None


def checkout() -> str:
    """This machine's Lighthouse checkout: the folder holding the lighthouse package, with build.mjs beside it. rpc.Invalid:
    Lighthouse is installed some other way (nothing to copy)."""
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    if not (os.path.isfile(os.path.join(here, "build.mjs")) and os.path.isfile(os.path.join(here, "pyproject.toml"))):
        raise rpc.Invalid("Lighthouse here is not a checkout of its repository, so there is nothing to copy there")
    return here


def commit_of(folder: str) -> Optional[str]:
    try:
        got = subprocess.run(["git", "-C", folder, "rev-parse", "HEAD"], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return got.stdout.decode().strip() or None if got.returncode == 0 else None


def own_name(home: str) -> str:
    """(27.3) The name this machine is lent by, where none is said: what its home calls it (<home>/machine.json's
    `name`, as a home on a server is told), else its host name's first part -- each as the machines list takes names."""
    try:
        with open(os.path.join(home, "machine.json"), encoding="utf-8") as fh:
            named = str(json.load(fh).get("name") or "")
    except (OSError, ValueError, AttributeError):
        named = ""
    for n in (named, socket.gethostname().split(".")[0]):
        n = re.sub(r"[^A-Za-z0-9._-]+", "-", n).strip("-._")[:63]
        if n and n != "local":
            return n
    return "mac"


def stop_node(node: str) -> str:
    """(27.3) What a home lent this machine ran here stopped: the supervisor of its Lighthouse folder here `node`, which
    ends what it runs -> what was done, in words."""
    from lighthouse.core.link import attach
    if not node:
        return "nothing known to stop"
    try:
        pid = attach.running(node)
    except OSError:
        pid = None
    if not pid:
        return f"nothing of it runs here ({node})"
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as exc:
        return f"its supervisor here (pid {pid}) could not be stopped: {exc}"
    deadline = time.monotonic() + NODE_STOP_WAIT
    while time.monotonic() < deadline:
        try:
            if attach.running(node) != pid:             # (its lock let go of: ended, a zombie or not)
                return f"its supervisor here stopped (pid {pid}), and what it ran with it; its folder stays: {node}"
        except OSError:
            pass
        time.sleep(0.2)
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
    return f"its supervisor here (pid {pid}) was killed after {NODE_STOP_WAIT:g} s; its folder stays: {node}"


class Kept:
    """<home>/servers.json, read and written whole under a lock, written atomically."""

    def __init__(self, home: str):
        self.path = path_of(home)
        self.lock = threading.RLock()

    def read(self) -> Dict[str, Dict[str, Any]]:
        with self.lock:
            try:
                with open(self.path, encoding="utf-8") as fh:
                    got = json.load(fh)
            except (OSError, ValueError):
                got = {}
            servers = got.get("servers") if isinstance(got, dict) else None
            return {str(k): dict(v) for k, v in (servers or {}).items() if isinstance(v, dict)}

    def _write(self, servers: Dict[str, Dict[str, Any]]) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = f"{self.path}.{os.getpid()}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"servers": servers}, fh, indent=1, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, self.path)

    def put(self, name: str, record: Dict[str, Any]) -> None:
        with self.lock:
            servers = self.read()
            servers[name] = dict(record)
            self._write(servers)

    def drop(self, name: str) -> None:
        with self.lock:
            servers = self.read()
            if servers.pop(name, None) is not None:
                self._write(servers)


class Servers:
    def __init__(self, jobs: Any, home: str, on_unlent: Optional[Any] = None):
        self.jobs = jobs
        self.home = home
        self.kept = Kept(home)
        self._states: Dict[Tuple[str, str, Any], Tuple[float, str]] = {}
        self.on_unlent = on_unlent          # (27.3) on_unlent(name): what the way back runs here for it, ended now

    @property
    def runner(self) -> Any:
        return self.jobs.runner

    def _there(self, transport: K.Transport, script: str, args: List[str], timeout: float) -> Any:
        return self.runner.run(K.there(transport, ["sh", "-c", script, "sh", *args]), timeout=timeout)

    def _transport(self, name: str) -> K.Transport:
        listed = self.jobs.listed()
        if name not in listed:
            raise rpc.NotFound(f"{name}: no such machine")
        return self.jobs.transport(name, listed)

    # -- starting

    def serve(self, name: str, home: Optional[str] = None, port: Optional[int] = None,
              to: Optional[str] = None) -> Dict[str, Any]:
        """Lighthouse started on machine `name` (module doc): what is said checked now (rpc.Invalid), the rest a job."""
        transport = self._transport(name)
        if not transport.words:
            raise rpc.Invalid(f"{name} is this machine: its home is the one running here")
        home = _home_there(home)
        if not (home.startswith("/") or home.startswith("~")):
            raise rpc.Invalid(f"Lighthouse's home there: a full path (or one under ~), not {home!r}")
        port = DEFAULT_PORT if port in (None, 0) else port
        if not isinstance(port, int) or not 0 < port < 65536:
            raise rpc.Invalid(f"the port there: a number from 1 to 65535, not {port!r}")
        to = (to or "").strip()
        if to and not to.startswith("/"):
            raise rpc.Invalid(f"where to copy Lighthouse: a full path there, not {to!r}")
        source = checkout()
        return self.jobs._job("serve", name, f"Starting a Lighthouse home on {name}",
                              lambda job: self._serve(job, name, transport, source, home, port, to))

    def _serve(self, job: Any, name: str, transport: K.Transport, source: str, home: str, port: int,
               to: str) -> None:
        job.step("Checking Node and Python there")
        ran = self._there(transport, CHECK, [], run.PROBE_WAIT)
        if not ran.ok:
            raise rpc.Invalid(f"{name} could not be asked: {_said(ran)}")
        lines = (ran.out or b"").decode("utf-8", "replace").splitlines() + ["", "", ""]
        node, python, home_dir = lines[0].strip(), lines[1].strip(), lines[2].strip()
        if _version(node)[:2] < NODE:
            raise rpc.Invalid(f"Node there is {node or 'not installed'}: Lighthouse's platform needs "
                              f"{'.'.join(map(str, NODE))} or newer")
        if _version(python)[:2] < PYTHON:
            raise rpc.Invalid(f"Python there is {python or 'not installed'}: Lighthouse needs "
                              f"{'.'.join(map(str, PYTHON))} or newer")
        job.said(f"Node {node}, Python {python}")
        if not home_dir.startswith("/"):
            raise rpc.Invalid(f"{name} said no home folder ({home_dir!r})")
        job.step(f"Asking whether its home {home} runs there")
        ran = self._there(transport, RUNNING, [home], run.PROBE_WAIT)
        what: List[str] = []
        if ran.ok and run.first_line(ran) == "running":
            what, full = self._restarting(name, home, source)
            if full:
                raise rpc.Invalid(f"Lighthouse's supervisor changed ({full}): updating the home there ends every agent "
                                  "it runs. Stop Lighthouse there, then start it again")
            job.said("it runs: an update, which restarts " + _words(what))
        else:
            job.said("it doesn't run: it starts")
        before = self.kept.read().get(name) or {}
        old_codes = before.get("backends") if before.get("home") == home and what else None
        codes = _shipped_codes(source)                     # (what the copy runs: its apps' backends, by their code)
        dest = self.jobs._copy_to(job, name, transport, source, to or posixpath.join(home_dir, "lighthouse"))
        if dest is None:
            raise rpc.Invalid("Lighthouse was not copied there, so there is nothing to start")
        job.step("Copying Lighthouse there")
        made = commit_of(source)                            # (32.3c2) the copy says which commit it is, for its clients
        copied = copying.copy_in(self.runner, transport, source, dest,
                                 extra={client.COMMIT_FILE: (made + "\n").encode()} if made else None)
        job.said(f"{copied['files']} files to {dest}")
        job.step("Installing it there (a few minutes)")
        ran = self._there(transport, INSTALL, [dest], INSTALL_WAIT)
        if not ran.ok:
            raise rpc.Invalid(f"installing Lighthouse there failed: {_said(ran)}")
        job.step("Building its page there (a few minutes)")
        ran = self._there(transport, BUILD, [dest], BUILD_WAIT)
        if not ran.ok:
            raise rpc.Invalid(f"building Lighthouse's page there failed: {_said(ran)}")
        job.step(f"Restarting {_words(what)} of its home {home}" if what else f"Starting its home {home}")
        flags = " ".join(f"--{n}" for n in what)
        ran = self._there(transport, START, [dest, home, str(port), name, flags], START_WAIT)
        address = address_of((ran.out or b"").decode("utf-8", "replace"))
        if not ran.ok or address is None:
            raise rpc.Invalid(f"Lighthouse did not start there: {_said(ran)}")
        record = {"code": dest, "home": home, "port": port, "address": address, "started": time.time(),
                  "commit": commit_of(source),
                  "backends": {n: a["code"] for n, a in (codes or {}).items() if a.get("code")}}
        if before.get("lent") and before.get("home") == home:   # (27.3: this machine stays lent to it)
            record["lent"] = before["lent"]
        self.kept.put(name, record)
        job.said(f"its platform answers at {address} there")
        job.result = {"machine": name, "address": address, "home": home, "code": dest}
        self._backends(job, transport, dest, home, bool(what), old_codes, codes)

    def _backends(self, job: Any, transport: K.Transport, dest: str, home: str, update: bool,
                  old: Optional[Dict[str, str]], codes: Optional[Dict[str, Any]]) -> None:
        """Its apps' backends after the copy (module doc's AN UPDATE: core's app_backends.after_copy, run there by the
        new copy): in an update, those whose code changed restarted and those whose app is gone stopped; the copy's
        time kept there either way. rpc.Invalid: not every one done (Lighthouse itself is updated, and kept so)."""
        if update:
            job.step("Restarting the apps' backends whose code changed")
        plan = {"update": update and codes is not None, "old": old, "apps": codes or {}}
        ran = self._there(transport, BACKENDS, [dest, home, json.dumps(plan)], START_WAIT)
        got: Dict[str, Any] = {}
        for line in reversed((ran.out or b"").decode("utf-8", "replace").strip().splitlines()):
            try:
                got = json.loads(line)
                break
            except ValueError:
                continue
        if not ran.ok or not isinstance(got, dict) or "failed" not in got:
            if update:
                raise rpc.Invalid(f"Lighthouse is updated there, but its apps' backends weren't looked at: {_said(ran)}")
            return
        if not update:
            return
        if codes is None:
            job.said("this checkout's apps couldn't be read here: their backends there were left as they run")
            return
        done = [f"restarted {b}" for b in got.get("restarted") or []]
        done += [f"stopped {b}" for b in got.get("stopped") or []]
        job.said("; ".join(done) if done else "none needed it")
        if got.get("failed"):
            raise rpc.Invalid("Lighthouse is updated there, but not every app backend: " + ", ".join(got["failed"]))

    def _restarting(self, name: str, home: str, source: str) -> Tuple[List[str], str]:
        """What serving Lighthouse again on `name` restarts, its home `home` running there (module doc's AN UPDATE): the
        services by `lighthouse restart`'s names, in the order it takes them (core/restarts.py's ORDER: the platform before the
        hook servers); and a file that makes it the supervisor's own change ("": none)."""
        kept = self.kept.read().get(name) or {}
        since = kept.get("commit") if kept.get("home") == home else None
        files = R.changed_since(source, str(since)) if since else None
        if files is None:                                   # (what it runs unknown: every service)
            return R.in_order([n for n, *_ in R.SERVICES] + [R.WEB[0]]), ""
        plan = R.restarts(files, R.parts_at(source, "HEAD"))
        return R.in_order([*plan["services"], R.WEB[0]]), plan["full"]

    # -- stopping

    def unserve(self, name: str) -> Dict[str, Any]:
        record = self.kept.read().get(name)
        if record is None:
            raise rpc.NotFound(f"Lighthouse started no home on {name}")
        if record.get("joined"):
            raise rpc.Invalid(f"this machine joined the Lighthouse home on {name} as a client, it did not start it: it "
                              f"stops nothing there (lighthouse client stop {name} leaves it)")
        transport = self._transport(name)
        return self.jobs._job("unserve", name, f"Stopping the Lighthouse home on {name}",
                              lambda job: self._unserve(job, name, transport, record))

    def _unserve(self, job: Any, name: str, transport: K.Transport, record: Dict[str, Any]) -> None:
        if record.get("lent"):
            self._unlend(job, name, transport, record)
        job.step(f"Stopping Lighthouse there ({record.get('home')})")
        ran = self._there(transport, STOP, [str(record.get("code")), str(record.get("home"))], START_WAIT)
        if not ran.ok:
            raise rpc.Invalid(f"Lighthouse could not be stopped there: {_said(ran)}")
        self.kept.drop(name)
        job.step(f"Its folders stay on {name}: {record.get('code')} and {record.get('home')}")

    # -- a home there joined (step 32.1)

    def join(self, name: str, home: Optional[str] = None, code: Optional[str] = None) -> Dict[str, Any]:
        """The Lighthouse home running on machine `name`, joined (module doc's JOINED) -> its job; what is said checked
        now (rpc.Invalid): another machine, full paths, and no home started from here kept there already."""
        transport = self._transport(name)
        if not transport.words:
            raise rpc.Invalid(f"{name} is this machine: a client joins a home on another")
        home = _home_there(home)
        code = (code or "").strip()
        for what, path in (("its home", home), ("its code", code)):
            if path and not (path.startswith("/") or path.startswith("~")):
                raise rpc.Invalid(f"Lighthouse's {what} there: a full path (or one under ~), not {path!r}")
        had = self.kept.read().get(name)
        if had is not None and not had.get("joined"):
            raise rpc.Invalid(f"Lighthouse here started the home on {name}: it is kept already, nothing to join")
        return self.jobs._job("join", name, f"Joining the Lighthouse home on {name}",
                              lambda job: self._join(job, name, transport, home, code, had))

    def _join(self, job: Any, name: str, transport: K.Transport, home: str, code: str,
              had: Optional[Dict[str, Any]]) -> None:
        job.step(f"Asking the Lighthouse home there ({home}) where it is")
        ran = self._there(transport, JOIN, [home, code], STATE_WAIT)
        if not ran.ok:
            raise rpc.Invalid(_said(ran))
        text = (ran.out or b"").decode("utf-8", "replace")
        found = next((ln[5:].strip() for ln in text.splitlines() if ln.startswith("code ")), "")
        where = next((ln[5:].strip() for ln in text.splitlines() if ln.startswith("home ")), "")
        identity = next((ln[3:].strip() for ln in text.splitlines() if ln.startswith("id ")), "")
        sockets: Dict[str, str] = {}
        for ln in text.splitlines():
            if ln.startswith("sockets "):
                try:
                    got = json.loads(ln[8:])
                except ValueError:
                    got = {}
                sockets = {str(k): str(v) for k, v in got.items()} if isinstance(got, dict) else {}
        address = address_of(text)
        if not found or not address:
            raise rpc.Invalid(f"the home there said no address: {_said(ran)}")
        port = urllib.parse.urlsplit(address).port or DEFAULT_PORT
        record: Dict[str, Any] = {"code": found, "home": home, "port": port, "address": address,
                                  "started": time.time(), "joined": True, "there": where or None,
                                  "sockets": sockets or None, "id": identity or None}
        if had and had.get("lent") and had.get("home") == home:     # (joined again: still lent to it)
            record["lent"] = had["lent"]
        self.kept.put(name, record)
        job.said(f"its platform at {address} there, Lighthouse in {found}")
        job.result = {"machine": name, "home": home, "code": found, "address": address}

    # -- this machine lent to the home there (27.3)

    def lent(self, name: str) -> bool:
        """Whether this machine is lent to the home on `name` now: the way back answered for it (service.py)."""
        return bool((self.kept.read().get(name) or {}).get("lent"))

    def lend(self, name: str, named: Optional[str] = None, window: Optional[bool] = None) -> Dict[str, Any]:
        """This machine lent to the home started on `name` (module doc's LENDING) -> its job; what is said checked
        now (rpc.Invalid, rpc.NotFound). (1.8) `window` False: this machine has no window onto that home's page, and
        that home lists it so (its `window`) where its lighthouse knows how."""
        record = self.kept.read().get(name)
        if record is None:
            raise rpc.NotFound(f"Lighthouse started no home on {name}")
        transport = self._transport(name)
        there = (self.jobs.listed().get(name) or {}).get("there")
        if not there:
            raise rpc.Invalid(f"{name} is not reachable now: its link's far end is where this machine is lent from")
        as_name = K.check_name(named or own_name(self.home))
        node = os.path.join(self.home, "windows", name, "node")
        record = dict(record, lent={"as": as_name, "node": node, "since": time.time(),
                                    **({"window": False} if window is False else {})})
        self.kept.put(name, record)                         # (from now on the way back is answered for it)
        return self.jobs._job("lend", name, f"Letting the Lighthouse home on {name} run apps on this machine",
                              lambda job: self._lend(job, name, transport, record, posixpath.join(there, "run",
                                                                                                    "back.sock")))

    def _lend(self, job: Any, name: str, transport: K.Transport, record: Dict[str, Any], sock: str) -> None:
        lent = record["lent"]
        job.step(f"Listing this machine there as {lent['as']}")
        ran = self._there(transport, LEND, [str(record["code"]), str(record["home"]), lent["as"], lent["node"], sock,
                                            "client" if record.get("joined") else "",
                                            "nowindow" if lent.get("window") is False else ""], run.PROBE_WAIT)
        if not ran.ok:
            self._drop_lent(name)
            raise rpc.Invalid(f"the home there did not list this machine: {_said(ran)}")
        if lent.get("window") is False and b"listed with no window" not in (ran.out or b""):
            # (1.8) a lighthouse there too old to list it so: kept as lent with a window, so that connecting again once
            # that home is updated lends it again, saying so
            with self.kept.lock:
                record = self.kept.read().get(name) or record
                record["lent"] = {k: v for k, v in (record.get("lent") or {}).items() if k != "window"}
                self.kept.put(name, record)
            job.said("the home there runs an older Lighthouse: it lists this machine with no word of its window")
        job.step(f"Waiting for the home on {name} to reach this machine")
        deadline, said = time.monotonic() + LEND_WAIT, ""
        while time.monotonic() < deadline:
            ran = self._there(transport, LENT, [str(record["code"]), str(record["home"]), lent["as"]], run.PROBE_WAIT)
            said = run.first_line(ran) if ran.ok else _said(ran)
            if said.startswith("reachable"):
                job.said(f"it reaches it; its apps can be placed on {lent['as']}, their folder here {lent['node']}")
                job.result = {"machine": name, "as": lent["as"], "node": lent["node"]}
                return
            time.sleep(LENT_TICK)
        raise rpc.Invalid(f"the home on {name} lists this machine but has not reached it in {LEND_WAIT} s: {said}")

    def unlend(self, name: str) -> Dict[str, Any]:
        """This machine no longer lent to the home on `name`: at once, what the way back runs here for it ended and
        new ways back refused; then, a job, the machine it lists removed there and what it ran here stopped."""
        record = self.kept.read().get(name)
        if record is None or not record.get("lent"):
            raise rpc.NotFound(f"this machine is not lent to a home on {name}")
        lent = self._drop_lent(name)
        transport = self._transport(name)
        return self.jobs._job("unlend", name, f"Taking this machine back from the Lighthouse home on {name}",
                              lambda job: self._unlend(job, name, transport, dict(record, lent=lent)))

    def _drop_lent(self, name: str) -> Dict[str, Any]:
        """Its lending forgotten, and what the way back runs here for it ended -> what the lending was."""
        with self.kept.lock:
            record = self.kept.read().get(name) or {}
            lent = record.pop("lent", None) or {}
            if record:
                self.kept.put(name, record)
        if self.on_unlent is not None:
            self.on_unlent(name)
        return lent

    def _unlend(self, job: Any, name: str, transport: K.Transport, record: Dict[str, Any]) -> None:
        lent = record.get("lent") or {}
        if self.kept.read().get(name, {}).get("lent"):
            self._drop_lent(name)
        job.step(f"Removing {lent.get('as')} from the home on {name}")
        try:
            ran = self._there(transport, UNLEND,
                              [str(record["code"]), str(record["home"]), str(lent.get("as")),
                               str(lent.get("node") or "")], run.PROBE_WAIT)
            word = run.first_line(ran) if ran.ok else ""
            if word not in ("ours", "free"):
                why = "the name now belongs to another machine" if word == "taken" else _said(ran)
                raise rpc.Refused(f"Could not confirm removal of the server registration: {why}")
            job.said("Server registration cleared" if word == "ours" else "No matching server registration remained")
        finally:
            job.step("Stopping what it ran on this machine")
            job.said(stop_node(str(lent.get("node") or "")))

    # -- what is there

    def record(self, name: str) -> Optional[Dict[str, Any]]:
        return self.kept.read().get(name)

    def servers(self) -> List[Dict[str, Any]]:
        listed = self.jobs.listed()
        out = []
        for name, record in sorted(self.kept.read().items()):
            m = listed.get(name)
            state = self._state(name, record, listed) if m is not None and m.get("state") == "reachable" \
                else "unreachable"
            out.append({"machine": name, "state": state, **{k: record.get(k) for k in
                                                            ("code", "home", "port", "address", "started", "commit")},
                        "lent": (record.get("lent") or {}).get("as"), "joined": bool(record.get("joined")),
                        **({"window": False} if (record.get("lent") or {}).get("window") is False else {})})
        return out

    def _state(self, name: str, record: Dict[str, Any], listed: Dict[str, Dict[str, Any]]) -> str:
        """Whether the home there answers: asked there, the answer kept STATE_KEPT s (a page asks often)."""
        key = (name, str(record.get("home")), record.get("started"))
        had = self._states.get(key)
        if had and time.time() - had[0] < STATE_KEPT:
            return had[1]
        ran = self._there(self.jobs.transport(name, listed), STATE, [str(record.get("home"))], STATE_WAIT)
        word = run.first_line(ran) if ran.ok else ""
        state = "running" if word.startswith("running") else "stopped" if word == "stopped" else "unreachable"
        self._states[key] = (time.time(), state)
        return state


__all__ = ["Servers", "Kept", "FILE", "DEFAULT_HOME", "DEFAULT_PORT", "address_of", "checkout", "path_of"]
