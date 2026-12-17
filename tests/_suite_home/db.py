"""The suite's database service (DESIGN.md, step 38): every database the tests open goes through a database service, as
every process of a home does -- and the suite's homes are throwaway folders of the temporary folder with no log
service of their own. So, as the suite starts, one service is started for this process and every process it starts,
serving every database under the temporary folder (lighthouse/core/db/server.py's `main`), and LIGHTHOUSE_DB_SOCKET names
it -- unless one already does: a suite's, inherited from the test process that started this one. One that names
anything else (the user's own home's, from the shell) is replaced, as LIGHTHOUSE_HOME is: the suite never reaches the
user's own service. It ends with this process (`--parent`), and its folder is removed then.

A test that starts a home's own services (a supervisor, an agent service) has them use that home's: the agent and
context services set LIGHTHOUSE_DB_SOCKET to their home's for themselves and what they start.

Standard library only: imported by the guard (tests/_suite_home), before anything reads a home."""

import atexit
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ENV = "LIGHTHOUSE_DB_SOCKET"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WAIT = 15.0                         # how long its start is waited for


def _answers(path: str) -> bool:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(0.5)
        s.connect(path)
        return True
    except OSError:
        return False
    finally:
        s.close()


def _ours(path: str) -> bool:
    """A suite's service: its socket in a folder this module made, in the temporary folder or /tmp."""
    return os.path.basename(os.path.dirname(path)).startswith("lighthouse-tests-db-") and _answers(path)


def start() -> str:
    named = (os.environ.get(ENV) or "").strip()
    if named and _ours(named):
        return named
    folder = tempfile.mkdtemp(prefix="lighthouse-tests-db-")
    path = os.path.join(folder, "db.sock")
    if len(path.encode()) > 100:                    # (a Unix socket's path: 104 bytes at most on macOS)
        shutil.rmtree(folder, True)
        folder = tempfile.mkdtemp(prefix="lighthouse-tests-db-", dir="/tmp")
        path = os.path.join(folder, "db.sock")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", ENV)}
    env["PYTHONPATH"] = ROOT
    proc = subprocess.Popen([sys.executable, "-P", "-m", "lighthouse.core.db.server", "--root", tempfile.gettempdir(),
                             "--socket", path, "--parent", str(os.getpid())], cwd=ROOT, env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def end() -> None:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
        shutil.rmtree(folder, True)
    atexit.register(end)
    end_at = time.monotonic() + WAIT
    while not _answers(path):
        if proc.poll() is not None or time.monotonic() > end_at:
            raise RuntimeError(f"tests: the suite's database service did not start ({path})")
        time.sleep(0.02)
    os.environ[ENV] = path
    return path
