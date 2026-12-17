"""The tests' own context source (tests/context/apps/notices/: a notice of each file changed on disk under a call's
folder), run for a test's home as its host runs it: its process on a socket of the home's, its record in the home's
run/, first party (LIGHTHOUSE_FIRST_PARTY_APPS) and on in every group of the home ([groups] context_sources), so that a
context server of that home (LIGHTHOUSE_HOME) asks it before each read with a conversation."""
import json
import os
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APPS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "apps")
NAME = "notices"
ENV = ("LIGHTHOUSE_APPS_PATH", "LIGHTHOUSE_FIRST_PARTY_APPS")


class NoticeSource:
    def __init__(self, home: str):
        sys.path[:0] = [p for p in (REPO,) if p not in sys.path]
        from lighthouse.core import home as homes
        self.saved = {k: os.environ.get(k) for k in ENV}
        for k in ENV:                                       # found by the home's context side, and first party
            os.environ[k] = os.pathsep.join([APPS, *[p for p in (self.saved[k] or "").split(os.pathsep) if p]])
        os.makedirs(home, exist_ok=True)
        config = os.path.join(home, "config.toml")
        if not os.path.exists(config):                      # on in every group the home makes
            with open(config, "w") as fh:
                fh.write(f'[groups]\ncontext_sources = ["{NAME}"]\n')
        self.home, self.data = home, tempfile.mkdtemp(prefix="notices-")
        self.sock = homes.source_socket(home, NAME)
        token = "t3st"
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([REPO, os.path.join(REPO, "lighthouse", "sdk")]),
                   LIGHTHOUSE_SOURCE_TOKEN=token, LIGHTHOUSE_SOURCE_DATA=self.data, LIGHTHOUSE_SOURCE_NAME=NAME)
        env.pop("LIGHTHOUSE_APP", None)
        self.log = open(os.path.join(self.data, "log"), "w")
        self.proc = subprocess.Popen([sys.executable, "-P", "-m", "lighthouse_app.context_source", "--folder",
                                      os.path.join(APPS, NAME), "--entry", "notices:Notices", "--socket", self.sock,
                                      "--name", NAME], env=env, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=self.log)
        end = time.time() + 20
        while not os.path.exists(self.sock) and time.time() < end:
            time.sleep(0.02)
        homes.run(home, make=True)
        with open(homes.source_record(home, NAME), "w") as fh:
            json.dump({"name": NAME, "socket": self.sock, "token": token, "off": None}, fh)

    def stop(self) -> None:
        import shutil
        self.proc.terminate()
        self.proc.wait(10)
        self.log.close()
        shutil.rmtree(self.data, ignore_errors=True)
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
