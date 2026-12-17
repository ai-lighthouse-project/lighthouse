"""Commands run from the home, as its user would run them: ssh with their own keys, gcloud and docker with their own
logins -- nothing keeps credentials. Each in a session of its own, ended whole past its time (a wrapper like gcloud
leaves its ssh holding the pipes otherwise), its output kept. Standard library and lighthouse.utils alone.

    Runner.run(argv, input=b"", timeout)  -> Ran {code, out, err}; rpc.Invalid: the command is not on this machine
    Runner.stream(argv, feed, timeout)    -> Ran: `feed(stdin)` writes its input while it runs (a tar, streamed)
    probe(runner, reach, home)            Python there tested: {python, hostname, home_dir, there, existed};
                                          rpc.Invalid: what went wrong, in words

A test gives its own runner (a fake with `run` and `stream`). PROBE and STOP_LIGHTHOUSE, the programs run there, are
Python 3.9 (what a machine needs: DESIGN.md, step 23, "As built (23.1)")."""
import json
import os
import shutil
import signal
import subprocess
import threading
from typing import Any, Callable, Dict, List, Optional, Sequence

from lighthouse.utils import rpc

#: seconds a probe waits: a VM's first ssh (keys put there by gcloud) can take most of a minute
PROBE_WAIT = 120
#: the oldest Python a machine may have
OLDEST = (3, 9)
#: ssh's notice where a terminal was asked for and its standard input is none: nothing wrong
NO_TERMINAL = "Pseudo-terminal will not be allocated because stdin is not a terminal."
#: the PATH a command is looked up on, after this process's own: where Homebrew, gcloud and Docker Desktop put theirs
MORE_PATH = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin")


class Ran:
    def __init__(self, code: Optional[int], out: bytes, err: bytes, timed_out: bool = False):
        self.code, self.out, self.err, self.timed_out = code, out, err, timed_out

    @property
    def ok(self) -> bool:
        return self.code == 0 and not self.timed_out

    def said(self, most: int = 600) -> str:
        """What it said wrong, in a few lines: its stderr's last lines (else its stdout's) -- ssh's notice that it
        allocated no terminal (gcloud's ssh asks for one) left out of its stderr first, as it says nothing wrong."""
        err = (self.err or b"").decode("utf-8", "replace")
        err = "\n".join(line for line in err.splitlines() if line.strip() != NO_TERMINAL).strip()
        text = err or (self.out or b"").decode("utf-8", "replace").strip()
        if self.timed_out:
            text = (text + "\n" if text else "") + "(it took too long)"
        return text[-most:] if text else f"exit {self.code}"


def _env() -> Dict[str, str]:
    env = dict(os.environ)
    have = [p for p in env.get("PATH", "").split(os.pathsep) if p]
    env["PATH"] = os.pathsep.join(have + [p for p in MORE_PATH if p not in have])
    env.pop("PYTHONPATH", None)               # (nothing of Lighthouse's own Python goes with it)
    return env


class Runner:
    def which(self, name: str) -> Optional[str]:
        return shutil.which(name, path=_env()["PATH"])

    def _start(self, argv: Sequence[str]) -> subprocess.Popen:
        if not argv:
            raise rpc.Invalid("nothing to run")
        if self.which(argv[0]) is None and not os.path.isfile(argv[0]):
            raise rpc.Invalid(f"{argv[0]} is not on this machine")
        return subprocess.Popen(list(argv), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=_env(), start_new_session=True)

    @staticmethod
    def _end(proc: subprocess.Popen) -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def run(self, argv: Sequence[str], input: bytes = b"", timeout: float = 60) -> Ran:
        proc = self._start(argv)
        try:
            out, err = proc.communicate(input, timeout=timeout)
            return Ran(proc.returncode, out, err)
        except subprocess.TimeoutExpired:
            self._end(proc)
            out, err = proc.communicate()
            return Ran(proc.returncode, out, err, timed_out=True)

    def stream(self, argv: Sequence[str], feed: Callable[[Any], None], timeout: float = 600) -> Ran:
        """`argv` run, `feed(stdin)` writing its input meanwhile; its stdin closed after."""
        proc = self._start(argv)
        outs: Dict[str, bytes] = {}

        def drain(name: str, pipe: Any) -> None:
            with pipe:
                outs[name] = pipe.read()
        readers = [threading.Thread(target=drain, args=(n, p), daemon=True)
                   for n, p in (("out", proc.stdout), ("err", proc.stderr))]
        for t in readers:
            t.start()
        failed: Optional[BaseException] = None
        try:
            feed(proc.stdin)
        except (BrokenPipeError, OSError) as exc:
            failed = exc                            # (its own error says why, below)
        finally:
            try:
                if proc.stdin is not None:            # (piped above: always; said so for the type checker)
                    proc.stdin.close()
            except OSError:
                pass
        try:
            proc.wait(timeout=timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            self._end(proc)
            proc.wait()
            timed_out = True
        for t in readers:
            t.join(5)
        ran = Ran(proc.returncode, outs.get("out", b""), outs.get("err", b""), timed_out)
        if failed is not None and ran.ok:
            ran.code = 1
            ran.err = (ran.err or b"") + str(failed).encode()
        return ran


#: what a probe runs there: its Python's version, the machine's name, the user's home folder, and whether the Lighthouse
#: folder it is to have is there already (so removing it later takes away only what adding it made)
PROBE = """import json, os, socket, sys
h = os.path.expanduser({home!r})
print(json.dumps({{"python": list(sys.version_info[:3]), "hostname": socket.gethostname(),
                  "home_dir": os.path.expanduser("~"), "there": h, "existed": os.path.exists(h)}}))
"""

#: what removing a machine runs there, where adding it made Lighthouse's folder there: its supervisor stopped, the folder
#: deleted
STOP_LIGHTHOUSE = """import json, os, shutil, signal, time
h = os.path.expanduser({home!r})
try:
    with open(os.path.join(h, "run", "supervisor.pid")) as fh:
        pid = int(json.load(fh)["pid"])
    os.kill(pid, signal.SIGTERM)
    for _ in range(100):
        os.kill(pid, 0)
        time.sleep(0.1)
except Exception:
    pass
shutil.rmtree(h, ignore_errors=True)
print(json.dumps({{"removed": not os.path.exists(h)}}))
"""


def probe(runner: Any, reach: Sequence[str], home: str, timeout: float = PROBE_WAIT) -> Dict[str, Any]:
    """Python on the machine of `reach` run with a tiny program (`reach -`, it on stdin) -> what it says
    {python: "3.11.2", hostname, home_dir, there, existed}. rpc.Invalid: it could not be run, or its Python is too
    old."""
    ran = runner.run(list(reach) + ["-"], PROBE.format(home=home).encode(), timeout)
    said: Optional[Dict[str, Any]] = None
    for line in reversed((ran.out or b"").decode("utf-8", "replace").splitlines()):
        if line.startswith("{"):
            try:
                said = json.loads(line)
                break
            except ValueError:
                continue
    if not ran.ok or said is None:
        raise rpc.Invalid(f"Python could not be run there: {ran.said()}")
    version = tuple(int(x) for x in said.get("python") or [0, 0])
    if version[:2] < OLDEST:
        raise rpc.Invalid(f"Python there is {'.'.join(map(str, version))}: Lighthouse needs "
                          f"{'.'.join(map(str, OLDEST))} or newer")
    return {**said, "python": ".".join(str(x) for x in version)}


def first_line(ran: Ran) -> str:
    lines = (ran.out or b"").decode("utf-8", "replace").strip().splitlines()
    return lines[0].strip() if lines else ""


__all__: List[str] = ["Ran", "Runner", "probe", "first_line", "PROBE", "STOP_LIGHTHOUSE", "PROBE_WAIT", "OLDEST"]
