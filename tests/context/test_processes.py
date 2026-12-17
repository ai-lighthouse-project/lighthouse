"""What differs by OS, run for real on this one: a process and what it started ended (lighthouse/utils/processes/); and a
policy's background job started as a process of its own (lighthouse/agents/context/jobs.py)."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.utils.processes import end_group, running  # noqa: E402

CHILD = "import time; time.sleep(60)"
PARENT = ("import subprocess, sys, time; child = subprocess.Popen([sys.executable, '-c', sys.argv[1]]); "
          "print(child.pid, flush=True); time.sleep(60)")


class EndGroupTest(unittest.TestCase):
    def gone(self, pid):
        until = time.time() + 10
        while time.time() < until and running(pid):
            time.sleep(0.1)
        return not running(pid)

    def test_a_process_and_what_it_started_are_ended(self):
        for force in (False, True):
            parent = subprocess.Popen([sys.executable, "-c", PARENT, CHILD], stdout=subprocess.PIPE, text=True,
                                      start_new_session=True)
            self.addCleanup(parent.stdout.close)
            child = int(parent.stdout.readline())
            end_group(parent.pid, force)
            parent.wait(timeout=10)
            self.assertTrue(self.gone(child), f"force={force}: what it started still runs")

    def test_none_there_is_said(self):
        parent = subprocess.Popen([sys.executable, "-c", ""], start_new_session=True)
        parent.wait(timeout=30)
        with self.assertRaises(ProcessLookupError):
            end_group(parent.pid)


#: A policy's factory, as a job imports it (jobs.py): its job `probe` writes where the job's lighthouse came from,
#: the folder it runs in, and which of lighthouse/agents/'s folders it could import as top-level names.
FACTORY = """
import json, os


class Policy:
    gatherers = ()

    def probe(self, group, properties, job_id):
        import lighthouse
        names = {}
        for name in ("model", "runtime", "view", "agents", "core"):
            try:
                __import__(name)
                names[name] = True
            except ImportError:
                names[name] = False
        with open(properties["out"] + ".tmp", "w") as fh:
            json.dump({"lighthouse": lighthouse.__file__, "cwd": os.getcwd(), "top_level": names}, fh)
        os.replace(properties["out"] + ".tmp", properties["out"])


def make():
    return Policy()
"""
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class JobsTest(unittest.TestCase):
    """A policy's background job (lighthouse/agents/context/jobs.py) runs this checkout's lighthouse from its root, with
    `-P`, whatever its caller's PYTHONPATH and folder -- none of lighthouse/agents/'s folders importable as names of their
    own. Started by a process the supervisor did not start with a token (this test's), a process of its own, its output
    in the home's logs/jobs/."""

    def test_a_job_started_with_no_pythonpath_runs_this_checkout_from_its_root(self):
        from lighthouse.agents.context import jobs
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with open(os.path.join(tmp.name, "factory_probe.py"), "w") as fh:
            fh.write(FACTORY)
        out = os.path.join(tmp.name, "probe.json")
        log = jobs.log_of("probe", tmp.name)
        self.assertIn("-P", jobs.command("g", None, "probe", 1, factory="factory_probe:make"))
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "LIGHTHOUSE_SUPERVISOR",
                                                                "LIGHTHOUSE_SUPERVISOR_TOKEN")}
        with unittest.mock.patch.dict(os.environ, env, clear=True):
            jobs.start("g", {"out": out}, "probe", 1, factory="factory_probe:make", paths=[tmp.name], home=tmp.name)
        until = time.time() + 60
        while time.time() < until and not os.path.exists(out):
            time.sleep(0.1)
        with open(log, encoding="utf-8") as fh:
            said = fh.read()
        self.assertTrue(os.path.exists(out), f"the job wrote nothing; its log:\n{said}")
        with open(out, encoding="utf-8") as fh:
            got = json.load(fh)
        self.assertEqual(os.path.realpath(got["lighthouse"]), os.path.realpath(os.path.join(ROOT, "lighthouse", "__init__.py")))
        self.assertEqual(os.path.realpath(got["cwd"]), os.path.realpath(ROOT))
        self.assertEqual(got["top_level"], {"model": False, "runtime": False, "view": False, "agents": False,
                                            "core": False})


if __name__ == "__main__":
    unittest.main()
