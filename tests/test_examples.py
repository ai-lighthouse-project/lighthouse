"""The examples the docs point to, run as their readers run them (examples/; DESIGN.md, "Step 28"): Messenger, a
messaging app with its own page, started as a program of its own against a platform on a test home -- its port the
system's, its messages in a temp folder. Its instance opened in the group it names; its tools called as an agent's are,
through the platform: a message posted in a channel and in the agent's direct conversation, read back, a channel it
hasn't refused; its own page's API: what it shows (connected, its group, the agent's message), the user's message
posted -- one to an agent not in the group said not sent -- and a write from another site refused."""

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import HomeBase, Platform  # noqa: E402

LIBRARY = os.path.join(ROOT, "lighthouse", "sdk")
MESSENGER = os.path.join(ROOT, "examples", "messenger")


class MessengerTest(HomeBase):
    def setUp(self):
        super().setUp()
        self.d = Platform().within(self)
        self.data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.data, True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_"))}
        env.update({"PYTHONPATH": LIBRARY, "LIGHTHOUSE_URL": self.d.url})
        self.p = subprocess.Popen([sys.executable, "messenger.py", "--port", "0", "--group", "g", "--data", self.data],
                                  cwd=MESSENGER, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self._stop)
        lines: "queue.Queue[str]" = queue.Queue()
        threading.Thread(target=lambda: [lines.put(x) for x in self.p.stdout], daemon=True).start()
        end = time.time() + 30
        self.page = ""
        while not self.page and time.time() < end:
            try:
                line = lines.get(timeout=0.5)
            except queue.Empty:
                if self.p.poll() is not None:
                    break
                continue
            if line.startswith("Messenger: "):
                self.page = line.split(" ", 1)[1].strip().rstrip("/")
        if not self.page:
            self._stop()
            self.fail("Messenger didn't start: " + (self.p.stderr.read() if self.p.stderr else ""))

    def _stop(self):
        if self.p.poll() is None:
            self.p.kill()
        self.p.wait()
        for f in (self.p.stdout, self.p.stderr):
            if f is not None:
                f.close()

    def instance(self):
        end = time.time() + 20
        while time.time() < end:
            got = self.d.instances("g", "messenger")
            if got:
                return got[0]
            time.sleep(0.1)
        self.fail("Messenger's instance was not opened")

    def tool(self, inst, name, args):
        got = self.d.tool("messenger", inst, name, args, caller="c1")
        return got["content"][0]["text"], bool(got.get("isError"))

    def ask(self, path, body=None, origin=None):
        """Its page's API: (status, JSON or text)."""
        req = urllib.request.Request(self.page + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Origin": origin} if origin else {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def test_its_tools_and_its_page(self):
        inst = self.instance()
        said, error = self.tool(inst, "send", {"channel": "general", "text": "hello from an agent"})
        self.assertEqual((said, error), ("Posted in #general.", False))
        said, error = self.tool(inst, "send", {"text": "a word for you alone"})
        self.assertEqual((said, error), ("Posted in your direct conversation with the user.", False))
        said, error = self.tool(inst, "read", {"channel": "#general"})
        self.assertFalse(error, said)
        self.assertIn("hello from an agent", said)
        said, error = self.tool(inst, "channels", {})
        self.assertIn("#general -- ", said)
        self.assertIn("your direct conversation with the user -- ", said)
        said, error = self.tool(inst, "send", {"channel": "nope", "text": "x"})
        self.assertTrue(error)
        self.assertIn("#nope: no such channel", said)

        end = time.time() + 10                                              # (its group read as it connected)
        while True:
            status, state = self.ask("/api/state?channel=general")
            if state["lighthouse"]["group"] or time.time() > end:
                break
            time.sleep(0.2)
        self.assertEqual(status, 200)
        self.assertEqual((state["lighthouse"]["connected"], state["lighthouse"]["group"]), (True, "g"))
        self.assertEqual([(m["kind"], m["text"]) for m in state["messages"]], [("agent", "hello from an agent")])
        self.assertIn("c1", [a["channel"] for a in state["agents"]])        # (its direct conversation, listed)

        status, got = self.ask("/api/send", {"channel": "general", "text": "hi all"}, origin=self.page)
        self.assertEqual((status, got["message"]["kind"], got["message"]["note"]), (200, "user", None))
        status, got = self.ask("/api/send", {"channel": "dm:c1", "text": "are you there?"}, origin=self.page)
        self.assertEqual(status, 200)                                       # (c1 is no agent of the group: the
        self.assertTrue(got["message"]["note"].startswith("not sent"))      # platform refuses it, said)
        status, said = self.ask("/api/send", {"channel": "general", "text": "x"}, origin="https://elsewhere.example")
        self.assertEqual((status, said), (403, "only Messenger's own page may do that"))


if __name__ == "__main__":
    unittest.main()
