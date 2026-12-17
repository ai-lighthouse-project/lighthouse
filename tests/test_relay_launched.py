"""The relay as it is launched (relays.py: `python -m lighthouse.agents.execution.model_calls.relay --hook ...`): run
so, its file is `__main__`, and a hook importing the package's relay (Claude Code's hook: its Answer) would get a
second copy of the module, whose Answer the relay does not know -- its answer failing (TypeError, a 500) where the
hook answers itself. The relay runs the package's own module (relay.py's `__main__` block), so there is one copy
of everything.

    LaunchedTest   Claude Code's real hook, in a relay launched with `python -m`: its hook's report (a permission asked)
                   answered 200 at once; a call on a session another process holds refused 400, saying which

The hook's context is a stand-in taking everything, and execution's claim says the session is held elsewhere -- set in
the hook's module, as the relay loads it (HOOK below); the relay's upstream is a port nothing listens on, so a call the
relay passed on would fail. Every test runs on a home of its own, never the user's."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

from lighthouse.agents.execution.model_calls.relays import SERVER  # noqa: E402

#: The hook the relay loads (`--hook launched_hook:Hook`, its folder and the tests' on `--path`): Claude Code's own,
#: its context a stand-in, the session's claim held by process 4242, the harness's process known (peer.py reads it on
#: Linux alone).
HOOK = """
from lighthouse.agents.execution.harnesses.claude import hook as claude_ag
from lighthouse.agents.execution.runtime import claims
from lighthouse.utils.processes import peer
from context_lines import Requests, Typed


class Client(Typed):
    async def request(self, op, body=None, timeout=None):
        if op == "latest":
            return {"events": []}
        if op == "insert":
            return {"rows": []}
        return {"context": body["events"], "note": "ok"}

    async def stop(self):
        pass


claims.claim = lambda *a, **k: {"claimed": False, "holder": {"pid": 4242, "opened_at": "t"}}
claims.told = lambda *a, **k: True
peer.process_of = lambda at, me: {"pid": 1, "started": "b:1"}


class Hook(claude_ag.ClaudeHook):
    def __init__(self):
        super().__init__(context=Requests(lambda gatherer: Client()), log=lambda g, l: None)
"""

REPORT = {"session_id": "sess", "transcript_path": "/u/.claude/projects/-w/sess.jsonl", "cwd": "/w",
          "hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {"command": "ls"}}
TURN = {"model": "m", "tools": [{"name": "Bash"}],
        "messages": [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def post(url: str, body: dict, headers: dict = {}) -> tuple:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, raw.decode("utf-8", "replace")


class LaunchedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        with open(os.path.join(cls.dir.name, "launched_hook.py"), "w", encoding="utf-8") as fh:
            fh.write(HOOK)
        cls.port, dead = free_port(), free_port()
        cls.log = open(os.path.join(cls.dir.name, "relay.log"), "w+b")
        env = {**os.environ, "PYTHONPATH": ROOT}
        env.pop("LIGHTHOUSE_SUPERVISOR", None)
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", SERVER, "--hook", "launched_hook:Hook", "--path", TESTS, "--path", cls.dir.name,
             "--port", str(cls.port), "--upstream", f"http://127.0.0.1:{dead}"],
            cwd=cls.dir.name, env=env, stdin=subprocess.DEVNULL, stdout=cls.log, stderr=subprocess.STDOUT)
        cls.url = f"http://127.0.0.1:{cls.port}/h/g"
        end = time.monotonic() + 30
        while time.monotonic() < end and cls.proc.poll() is None:
            try:
                socket.create_connection(("127.0.0.1", cls.port), timeout=0.5).close()
                return
            except OSError:
                time.sleep(0.1)
        cls.tearDownClass()
        raise AssertionError("the relay did not start")

    @classmethod
    def tearDownClass(cls):
        if cls.proc.poll() is None:
            cls.proc.terminate()
            cls.proc.wait(timeout=10)
        cls.log.close()
        cls.dir.cleanup()

    def said(self) -> str:
        self.log.flush()
        self.log.seek(0)
        return self.log.read().decode("utf-8", "replace")

    def test_its_hook_s_report_is_answered_at_once(self):
        status, body = post(self.url + "/ag/hooked", REPORT)
        self.assertEqual((status, body), (200, {}), self.said())
        self.assertNotIn("is not JSON serializable", self.said())

    def test_a_call_on_a_session_another_process_holds_is_refused(self):
        status, body = post(self.url + "/v1/messages", TURN, {"X-Claude-Code-Session-Id": "sess"})
        self.assertEqual(status, 400, self.said())
        self.assertEqual(body["error"]["type"], "invalid_request_error")
        self.assertIn("4242", body["error"]["message"])


if __name__ == "__main__":
    unittest.main()
