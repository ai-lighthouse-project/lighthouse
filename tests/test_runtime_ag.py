"""Which ag the agent layer runs (galaxia/agents/execution/runtime/launch.py's `home_command`, `own_ag`, `ag_folder`, `agent_env`):
this Python's own -- the one its installation has, Lighthouse's own (its ag/) -- whatever `ag` comes first on the PATH, and
whatever ag's checkout the working directory or PYTHONPATH hold (the user's ~/.local/bin/ag, actor-gatherer's checkout:
another ag): the context code it still runs as a command, and an agent's `ag`, the same one, first on its PATH, no
other ag on its PYTHONPATH. An agent itself runs no ag: its harness's class launches it (galaxia/agents/execution/harnesses/).
The daemon's own: test_daemon.py's OwnAgTest."""

import contextlib
import importlib.metadata
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import galaxia  # noqa: E402
from galaxia.agents.execution.runtime import launch, sessions  # noqa: E402
from galaxia.agents.model.agent import Agent  # noqa: E402
from galaxia.core import home  # noqa: E402
from galaxia.core import home as own  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Another ag's `ag`, as the user's ~/.local/bin/ag is actor-gatherer's: it says it ran, in the file DECOY_LOG names.
DECOY = """#!/bin/sh
echo "decoy $0" >> "$DECOY_LOG"
exit 7
"""
# Another ag's command module, in a checkout of it (actor-gatherer's): the same.
DECOY_MAIN = """import os, sys
with open(os.environ["DECOY_LOG"], "a") as fh:
    fh.write("decoy checkout " + __file__ + "\\n")
sys.exit(7)
"""


def decoys(top: str) -> dict:
    """Another ag in every place one may be found: an `ag` on the PATH (bin/), a checkout of one (checkout/: its `ag`
    and `harness_kit` packages, `galaxia.cli` saying it ran), and the modules it gives an agent's Python
    (checkout/galaxia/cli/pylib: agapps)."""
    bin_dir, checkout = os.path.join(top, "bin"), os.path.join(top, "checkout")
    pylib = os.path.join(checkout, "galaxia", "cli", "pylib")
    for folder in (bin_dir, pylib, os.path.join(checkout, "harness_kit")):
        os.makedirs(folder)
    with open(os.path.join(bin_dir, launch.COMMAND), "w") as fh:          # another `galaxia` on the PATH
        fh.write(DECOY)
    os.chmod(os.path.join(bin_dir, launch.COMMAND), 0o755)
    for path, text in (("ag/__init__.py", ""), ("galaxia/cli/__init__.py", ""), ("galaxia/cli/__main__.py", DECOY_MAIN),
                       ("galaxia/cli/main.py", DECOY_MAIN), ("harness_kit/__init__.py", ""), ("galaxia/cli/pylib/agapps.py", "")):
        os.makedirs(os.path.dirname(os.path.join(checkout, path)), exist_ok=True)
        with open(os.path.join(checkout, path), "w") as fh:
            fh.write(text)
    return {"bin": bin_dir, "checkout": checkout, "pylib": pylib, "log": os.path.join(top, "decoy.log")}


class OwnAgBase(unittest.TestCase):
    """A home of the test's own; another ag on the PATH, in a checkout, and its modules for an agent's Python."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="galaxia-own-ag-")
        self.addCleanup(self.tmp.cleanup)
        saved = home.point_at(os.path.join(self.tmp.name, "home"))
        self.addCleanup(home.point_at, saved)
        self.decoy = decoys(self.tmp.name)
        self.mine = os.path.join(self.tmp.name, "mine")             # a folder of the user's own on PYTHONPATH: kept
        os.makedirs(self.mine)
        env = unittest.mock.patch.dict(os.environ, {
            "PATH": self.decoy["bin"] + os.pathsep + os.environ.get("PATH", ""), "DECOY_LOG": self.decoy["log"],
            "PYTHONPATH": os.pathsep.join([ROOT, self.decoy["checkout"], self.decoy["pylib"], self.mine])})
        env.start()
        self.addCleanup(env.stop)
        quiet = contextlib.redirect_stderr(io.StringIO())       # which ag runs, as the log says it: not in the suite's
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def decoy_ran(self) -> str:
        try:
            with open(self.decoy["log"]) as fh:
                return fh.read()
        except OSError:
            return ""

    def usage(self) -> str:
        """What the ag this process runs says for `ag --help` (launch.RUNNING's checkout: this Python's own, Lighthouse
        installed editable from it, or a worktree's on the main checkout's venv -- as an agent's is: kept on its
        PYTHONPATH), nothing of the decoys. (Not this Python's installation's alone: a worktree's tests then compared
        the main checkout's help, failing whenever the two differ -- 2026-12-09.)"""
        env = {**os.environ, "PYTHONPATH": os.path.dirname(launch.RUNNING)}
        done = subprocess.run([sys.executable, "-P", "-m", "galaxia.cli", "--help"], capture_output=True, text=True,
                              timeout=60, cwd=self.tmp.name, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout


class OwnAgTest(OwnAgBase):
    def test_it_is_this_python_s_own_whatever_its_path_holds(self):
        """`own_ag`: ag as this Python's installation has it -- its folder, the distribution that installed it
        (Lighthouse's, since ag is one of its packages) and its version -- not the checkout PYTHONPATH names first."""
        found = launch.own_ag()
        self.assertIsNotNone(found)
        self.assertTrue(os.path.isfile(os.path.join(found["package"], "cli", "main.py")))
        self.assertNotEqual(os.path.realpath(found["package"]),
                            os.path.realpath(os.path.join(self.decoy["checkout"], "galaxia")))
        self.assertIn(found["distribution"], importlib.metadata.packages_distributions()["galaxia"])
        self.assertEqual(found["version"], importlib.metadata.version(found["distribution"]))

    def test_the_daemon_runs_the_context_code_on_this_python_not_the_path_s(self):
        """`home_command`: the context code's command line (what still runs as a process of its own until step 18: a
        build, the Gatherer's model) on this Python, with no working directory on its path -- run in a checkout of
        another ag (an agent's folder may be actor-gatherer's), that one is not imported -- and no `ag` at all: the
        decoy first on the PATH never runs. An agent's own process is its harness, launched by its class: no ag
        before it either."""
        command = launch.home_command()
        self.assertEqual(command, [sys.executable, "-P", "-m", "galaxia.agents.context.home"])
        done = subprocess.run([*command, "model"], capture_output=True, text=True, timeout=60,
                              cwd=self.decoy["checkout"], env=launch.agent_env())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"config:    {os.path.join(home.HOME, 'config.toml')}", done.stdout.splitlines())
        self.assertEqual(self.decoy_ran(), "")
        s = {"session_id": "s1", "harness": "claude", "gatherer": "g", "permission_mode": "auto", "cwd": self.tmp.name}
        with unittest.mock.patch.object(launch, "launch_group", return_value="g"):
            args = launch.headless_command(Agent.from_session(s), False, lambda s: "s1", lambda s: [])
        self.assertEqual(args[0], "-p")                                    # Claude Code's own: what its class is given

    def test_an_agent_s_ag_is_this_one(self):
        """`agent_env`: first on its PATH a folder of `ag` alone (no python or pip of Lighthouse's to take for its
        project's), which runs this Python's own; no other ag on its PYTHONPATH -- the checkout, its modules for an
        agent's Python -- the rest of it kept, in order. This checkout holds ag too (since step 16): kept, as the code
        this process runs (launch.py's RUNNING) -- whether or not it is this Python's own ag's (Lighthouse installed
        editable from it, or apart: a worktree's tests on the main checkout's venv)."""
        env = sessions.agent_env()
        folder = env["PATH"].split(os.pathsep)[0]
        self.assertEqual(folder, own.agent_bin_folder())
        self.assertEqual(sorted(os.listdir(folder)), ["galaxia", "lighthouse"])   # Lighthouse's one command, both names
        self.assertEqual(shutil.which(launch.COMMAND, path=env["PATH"]), os.path.join(folder, launch.COMMAND))
        self.assertEqual(env["PATH"].split(os.pathsep)[1:], os.environ["PATH"].split(os.pathsep))
        self.assertEqual(launch.RUNNING, os.path.realpath(os.path.join(ROOT, "galaxia")))   # (the code it runs)
        self.assertEqual(env["PYTHONPATH"], os.pathsep.join([ROOT, self.mine]))
        done = subprocess.run(["sh", "-c", f"{launch.COMMAND} --help"], capture_output=True, text=True, timeout=60,
                              cwd=self.decoy["checkout"], env=env)
        self.assertEqual((done.returncode, done.stdout), (0, self.usage()), done.stderr)
        self.assertEqual(self.decoy_ran(), "")
        again = sessions.agent_env(env)                       # an agent's own, made again: the folder once
        self.assertEqual(again["PATH"], env["PATH"])
        actor = sessions.actor_env(Agent.from_session({"session_id": "a1", "harness": "claude"}), env)
        self.assertEqual(actor["PATH"], env["PATH"])

    def test_the_folder_of_this_ag_itself_is_no_other(self):
        """`_another_ag`: the folder holding this Python's own ag -- Lighthouse's checkout, installed editable, which the
        daemon puts first on its PYTHONPATH -- is not another ag's; a checkout holding another ag is."""
        package = launch.own_ag()["package"]
        self.assertFalse(launch._another_ag(os.path.dirname(package), package))
        self.assertTrue(launch._another_ag(self.decoy["checkout"], package))
        self.assertTrue(launch._another_ag(self.decoy["pylib"], package))

    def test_the_folder_of_the_galaxia_this_process_runs_is_no_other_whoever_s_own_this_python_has(self):
        """`_another_ag`: a checkout's code run on a Python whose own ag is another checkout's (a worktree's tests on the
        main checkout's venv): the folder holding the galaxia this process runs is kept -- its agents and `ag model` run
        what it runs (test_local_api_settings' `ag model` once wrote the main checkout's template) -- and a checkout
        holding another ag still is another's."""
        running = os.path.dirname(os.path.dirname(os.path.realpath(galaxia.__file__)))
        elsewhere = os.path.join(self.decoy["checkout"], "galaxia")        # this Python's own ag, as if it were that
        self.assertFalse(launch._another_ag(running, elsewhere))
        self.assertTrue(launch._another_ag(self.decoy["checkout"], launch.own_ag()["package"]))

    def test_its_script_is_written_again_where_it_is_not_this_python_s(self):
        """Under both its names, `lighthouse` and the one before the rename, `galaxia`: each written again."""
        for name in (launch.COMMAND, launch.OLD_COMMAND):
            path = os.path.join(launch.ag_folder(), name)
            with open(path, "w") as fh:
                fh.write("#!/bin/sh\nexec /another/python -m galaxia.cli \"$@\"\n")
            launch.agent_env()
            with open(path) as fh:
                self.assertIn(f"exec {sys.executable} -P -m galaxia.cli", fh.read())
            self.assertTrue(os.access(path, os.X_OK))
        self.assertEqual((launch.COMMAND, launch.OLD_COMMAND), ("lighthouse", "galaxia"))

    def test_with_no_ag_of_its_own_an_agent_s_is_the_path_s(self):
        """A Python with no ag installed (ag on its PATH alone): an agent's `ag` the PATH's, as before -- nothing of
        its PYTHONPATH taken out, no folder put first."""
        with unittest.mock.patch.object(launch, "own_ag", return_value=None):
            env = launch.agent_env()
        self.assertEqual((env["PATH"], env["PYTHONPATH"]), (os.environ["PATH"], os.environ["PYTHONPATH"]))
        self.assertFalse(os.path.exists(own.agent_bin_folder()))


if __name__ == "__main__":
    unittest.main()
