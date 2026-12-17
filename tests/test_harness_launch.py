"""The runtime starts each agent through its harness's class -- the one launch path, `ag <harness>`'s too
(lighthouse/agents/execution/harnesses/launching.py) -- with no `ag` process before it: its process made first, in its terminal or
with its pipes, waiting for its launch (lighthouse/agents/execution/runtime/drivers/later.py), then exec'd as the harness, so the
launch knows the process the harness runs as and the terminal is there before the launch is done. And the stub in
every harness's place where LIGHTHOUSE_STUB_HARNESS is set: nothing real started there, no hook server, no session
claimed -- a copied home's safety."""
import json
import os
import shutil
import sys
import tempfile
import textwrap
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.execution.harnesses import launching, stub  # noqa: E402
from lighthouse.agents.execution.model_calls.relays import HookServers  # noqa: E402
from lighthouse.agents.execution.runtime import sessions  # noqa: E402
from lighthouse.agents.execution.runtime.drivers.later import Later  # noqa: E402
from lighthouse.core import home as platform_home
from lighthouse.utils.terminal import ptys  # noqa: E402

# A stand-in Claude Code, on the PATH as `claude`: says what it was run as -- its pid, arguments, the API it was
# pointed at -- on $FAKE_CLAUDE_LOG, then waits on its terminal; `-p /context` (a launch's probe of its limit) fails.
FAKE_CLAUDE = textwrap.dedent("""\
    #!%s
    import json, os, sys
    if "-p" in sys.argv:
        sys.exit(1)
    with open(os.environ["FAKE_CLAUDE_LOG"], "a") as fh:
        fh.write(json.dumps({"pid": os.getpid(), "argv": sys.argv[1:], "base_url": os.environ.get("ANTHROPIC_BASE_URL"),
                             "pythonpath": os.environ.get("PYTHONPATH", ""),
                             "no_color": os.environ.get("NO_COLOR")}) + "\\n")
    os.write(1, b"fake claude ready\\r\\n")
    while os.read(0, 1024) not in (b"", b"\\x04"):
        pass
""") % sys.executable


def until(check, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        got = check()
        if got:
            return got
        time.sleep(0.02)
    raise AssertionError("timed out")


def read_all(fd: int) -> bytes:
    out = b""
    while True:
        try:
            got = os.read(fd, 4096)
        except OSError:
            return out
        if not got:
            return out
        out += got


@unittest.skipUnless(ptys.AVAILABLE, "a terminal needs a Unix pseudo-terminal")
class LaterTest(unittest.TestCase):
    """drivers/later.py: a process that waits for its launch, then becomes what it is given."""

    def spawn(self):
        later = Later()
        pid, fd = ptys.spawn(later.argv, later.env(), tempfile.gettempdir(), 80, 24, keep_fd=later.fd)
        later.started()
        self.addCleanup(os.close, fd)
        return later, pid, fd

    def test_its_terminal_is_there_first_and_the_harness_runs_as_its_process(self):
        later, pid, fd = self.spawn()
        os.write(fd, b"typed before\n")                     # what is typed meanwhile waits in its terminal
        later.go(["sh", "-c", 'echo "pid=$$"; read line; echo "got=$line"'], {"PATH": os.environ["PATH"]})
        out = read_all(fd).decode()
        self.assertIn(f"pid={pid}", out)                     # the same process: its id, the run's
        self.assertIn("got=typed before", out)
        self.assertEqual(os.waitpid(pid, 0)[1], 0)

    def test_a_launch_that_fails_says_why_in_its_terminal(self):
        later, pid, fd = self.spawn()
        later.fail("no key for its API")
        self.assertIn("ag: no key for its API", read_all(fd).decode())
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 1)

    def test_closed_before_its_launch_it_runs_nothing(self):
        later, pid, fd = self.spawn()
        later.drop()
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 0)


class Home(unittest.TestCase):
    """A home of the test's own, a stand-in `claude` first on the PATH."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        saved = platform_home.point_at(self.tmp.name)
        self.addCleanup(platform_home.point_at, saved)
        os.makedirs(platform_home.HOME, exist_ok=True)
        self.work = os.path.join(self.tmp.name, "work")
        self.bin = os.path.join(self.tmp.name, "bin")
        os.makedirs(self.work)
        os.makedirs(self.bin)
        with open(os.path.join(self.bin, "claude"), "w") as fh:
            fh.write(FAKE_CLAUDE)
        os.chmod(os.path.join(self.bin, "claude"), 0o755)
        self.claude_log = os.path.join(self.tmp.name, "claude.log")
        env = unittest.mock.patch.dict(os.environ, {
            "PATH": self.bin + os.pathsep + os.environ.get("PATH", ""), "FAKE_CLAUDE_LOG": self.claude_log,
            "CLAUDE_CONFIG_DIR": os.path.join(self.tmp.name, "claude-config")})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(stub.VARIABLE, None)
        from lighthouse.agents.context.building import TEMPLATE
        with open(os.path.join(platform_home.HOME, "config.toml"), "w") as fh:
            fh.write(TEMPLATE + '\n[agents]\nchat = "terminal"\n')
        self.s = sessions.Sessions()
        self.addCleanup(self.s.close)

    def ran(self):
        try:
            with open(self.claude_log) as fh:
                return [json.loads(line) for line in fh]
        except OSError:
            return []

    def screen(self, sid):
        got = self.s.output(sid, -1)
        return got[0].decode("utf-8", "replace") if got else ""


@unittest.skipUnless(ptys.AVAILABLE, "a terminal needs a Unix pseudo-terminal")
class RuntimeLaunchTest(Home):
    def test_a_terminal_runs_its_harness_as_its_class_launches_it(self):
        """No ag before it: the terminal's process is the harness, pointed at its hook server for this very process
        (/r/<pid>/), with the agent's own Python modules on its PYTHONPATH; the launch's notes in its log."""
        started = []

        def serving(servers, hook, upstream, port, dry_run, looped, *a, **k):
            started.append((hook, upstream, port))
            return "http://127.0.0.1:9", True
        with unittest.mock.patch.object(HookServers, "serving", serving), unittest.mock.patch.dict(
            os.environ, {"NO_COLOR": "1"}
        ):
            sid = self.s.create("g", self.work, harness="claude").id
            self.s.terminal(sid, 100, 30)
            until(lambda: "fake claude ready" in self.screen(sid))
        run = self.ran()[0]
        pid = self.s.runners[sid].terminal.pid
        self.assertEqual(run["pid"], pid)                                  # the terminal's own process
        self.assertIn(f"/h/g/r/{pid}/", run["base_url"])                    # the run's id: that process
        self.assertIn(f"--session-id {sid}", " ".join(run["argv"]))
        self.assertTrue(run["pythonpath"].endswith(launching.PYLIB), run["pythonpath"])
        self.assertIsNone(run["no_color"])
        self.assertEqual(started, [(harnesses.get("claude").hook, "https://api.anthropic.com", 4113)])
        with open(sessions.log_path(sid)) as fh:
            log = fh.read()
        self.assertIn("launched ", log)
        self.assertIn("--- ANTHROPIC_BASE_URL=http://127.0.0.1:9/h/g/r/", log)

    def test_a_launch_it_cannot_do_is_said_in_its_terminal(self):
        with open(os.path.join(platform_home.HOME, "config.toml"), "a") as fh:
            fh.write('\n[harnesses.claude]\nlauncher = "lighthouse.agents.context.calls.harnesses.claude.setup.launch:ClaudeLauncher"\n')
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid, 100, 30)
        try:
            until(lambda: "which does not exist" in self.screen(sid))
        except AssertionError:
            with open(sessions.log_path(sid)) as fh:
                raise AssertionError(repr(self.screen(sid))[-2000:] + fh.read()[-3000:])
        self.assertIn("[harnesses.claude] launcher = 'lighthouse.agents.context.calls.harnesses.claude.setup.launch:ClaudeLauncher'",
                      self.screen(sid))
        self.assertEqual(self.ran(), [])
        with open(sessions.log_path(sid)) as fh:
            self.assertIn("ag: ", fh.read())


@unittest.skipUnless(ptys.AVAILABLE, "a terminal needs a Unix pseudo-terminal")
class StubTest(Home):
    """LIGHTHOUSE_STUB_HARNESS: the stub in every harness's place (stub/): a copy of a real home can never start or resume
    a real session -- the harness itself never runs, no hook server is started, no probe of it, no session claimed."""

    def setUp(self):
        super().setUp()
        self.stub_log = os.path.join(self.tmp.name, "stub.log")
        env = unittest.mock.patch.dict(os.environ, {stub.VARIABLE: "1", "LIGHTHOUSE_STUB_LOG": self.stub_log})
        env.start()
        self.addCleanup(env.stop)

    def stood_in(self):
        try:
            with open(self.stub_log) as fh:
                return [json.loads(line) for line in fh]
        except OSError:
            return []

    def test_a_terminal_runs_the_stand_in_and_nothing_real(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid, 100, 30)
        until(lambda: "the stub, standing in for claude" in self.screen(sid))
        said = self.stood_in()[0]
        self.assertEqual(said["argv"][:3], ["--group", "g", "claude"])
        self.assertIn(f"--session-id {sid}", " ".join(said["argv"]))
        self.assertEqual(said["cwd"], os.path.realpath(self.work))
        self.s.type(sid, "hi")
        until(lambda: any(x.get("typed") == "hi" for x in self.stood_in()))
        self.assertEqual(self.ran(), [])                                  # the real one never ran, not even probed
        self.assertFalse(os.path.exists(os.path.join(platform_home.HOME, "hook_server")))   # no hook server
        self.assertTrue(harnesses.get("claude").box(self.s.runners[sid].terminal.screen))   # read as Claude Code's

    def test_headless_too(self):
        sessions_conf = os.path.join(platform_home.HOME, "config.toml")
        with open(sessions_conf) as fh:
            text = fh.read()
        with open(sessions_conf, "w") as fh:
            fh.write(text.replace('chat = "terminal"', 'chat = "headless"'))
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hello")
        until(lambda: any(x.get("message") == "hello" for x in self.stood_in()))
        until(lambda: self.s.list()[0].agent.turns == 1)
        self.assertEqual(self.ran(), [])

    def test_ag_in_a_terminal_too(self):
        """ag's `claude` in a terminal (the command's `run_here`) takes the one launch path: under the stub, the
        stand-in is what it would exec."""
        from lighthouse.cli import main
        import contextlib
        import io
        out, err = io.StringIO(), io.StringIO()
        with unittest.mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": platform_home.HOME}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            self.assertEqual(main.run_here(["--dry-run", "claude", "-p", "hi"]), 0, err.getvalue())
        self.assertIn(f"{stub.STAND_IN} --group default claude -p hi", out.getvalue())
        self.assertEqual(self.ran(), [])


if __name__ == "__main__":
    unittest.main()
