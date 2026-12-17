"""The page's own connection (DESIGN.md, "The end", step 3): a WebSocket from the platform's page
to its own origin's /_lighthouse/ws, speaking the protocol a panel's does, its calls dispatched by the one dispatcher and
capability check as the compositor's -- Lighthouse's own, trusted as a first party app: the system
tier and the public calls that need no instance, bound to no instance unless a call names one. Checked as the page's
routes are: the page's own origin, to this host as named. And the Terminal view's calls over it, as the page makes them
(the compositor's features/terminal/term.ts): a terminal opened and followed, keys and bytes typed, resized, Esc, its
start over from all that is kept, its end."""
import os
import socket
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import Platform, HomeBase, Panel, until  # noqa: E402
from lighthouse_interface import definition  # noqa: E402


class PageSocketTest(HomeBase):
    """A platform on a test home (group g: c1 on Codex, c2 on Claude Code), the fake ag of the sessions' tests run for
    an agent's terminal, and the page's connection to it."""

    def setUp(self):
        super().setUp()
        from test_platform_sessions import FAKE_AG
        fake = os.path.join(self.tmp.name, "fake_ag.py")
        with open(fake, "w") as fh:                       # (a name's event, what Chat sent: the agent layer's own
            fh.write(FAKE_AG)                             # writes, with ag's code, no `ag home insert`)
        env = mock.patch.dict(os.environ, {
            "LIGHTHOUSE_STUB_HARNESS": f"{sys.executable} {fake}", "FAKE_AG_LOG": os.path.join(self.tmp.name, "fake.log"),
            "FAKE_AG_DELAY": "0", "CLAUDE_CONFIG_DIR": os.path.join(self.tmp.name, "claude")})
        env.start()
        self.addCleanup(env.stop)
        self.work = tempfile.mkdtemp(dir=self.tmp.name)
        self.d = Platform(live_updates=True).within(self)
        self.p = Panel.page(self.d, timeout=20)
        self.addCleanup(self.p.close)

    def value(self, call, args=None):
        got = self.p.call(call, args or {})
        self.assertNotIn("error", got, f"{call}: {got}")
        return got.get("value")

    def error(self, call, args):
        got = self.p.call(call, args)
        self.assertIn("error", got, f"{call}: {got}")
        return got

    def stream(self, call, args):
        got = self.p.call(call, args)
        self.assertIn("stream", got, f"{call}: {got}")
        return got["stream"]

    def text(self, sid, wanted, seen):
        """What the terminal stream `sid` prints, read until it holds `wanted` (`seen`: a list it is added to)."""
        import time
        end = time.time() + 20
        while time.time() < end:
            item = self.p.item(sid)
            if "data" in item:
                seen.append(item["data"])
            if wanted.encode() in b"".join(seen):
                return b"".join(seen).decode("utf-8", "replace")
        self.fail(f"no {wanted!r} in {b''.join(seen)!r}")

    def chat(self, channel):
        """What Chat shows of the agent now: Chat's backend's view (tests/chat_backend.py) of the home's log and its
        session as the platform lists it."""
        import chat_backend
        session = next((x for x in self.d.sessions() if x["session_id"] == channel), None)
        return chat_backend.of("g", channel, session)

    def started(self):
        return self.d.post("/api/sessions", {"gatherer": "g", "cwd": self.work, "harness": "claude"})["session_id"]

    def session(self, channel):
        return next(s for s in self.d.sessions() if s["session_id"] == channel)

    def test_its_hello_lists_the_compositor_s_calls(self):
        hello = self.p.hello["hello"]
        self.assertEqual(sorted(hello["calls"]), sorted({*definition.SYSTEM, "agents.harnesses"}))   # the system tier,
        #                                                                         and the public calls of no instance
        self.assertTrue(hello["conn"])
        self.assertIsInstance(self.value("agents.harnesses"), list)         # a public call of no instance
        for call, args in (("agents.list", {}), ("ui.focus", {"channel": "c1"}), ("events.read", {"types": []})):
            with self.subTest(call):
                self.assertEqual(self.error(call, args)["error"], "not_found")

    def test_only_the_platform_s_own_page_opens_it(self):
        for origin, host in ((f"http://elsewhere.example:{self.d.port}", f"127.0.0.1:{self.d.port}"),   # another page
                             (f"http://rebound.example:{self.d.port}", f"rebound.example:{self.d.port}"),   # a name
                             (None, f"127.0.0.1:{self.d.port}")):                     # no origin: no page's
            with self.subTest(origin=origin):
                self.assertFalse(self.opens(origin, host))
        self.assertTrue(self.opens(self.d.url, f"127.0.0.1:{self.d.port}"))

    def opens(self, origin, host):
        """Whether a WebSocket to the page's /_lighthouse/ws from `origin`, naming `host`, is accepted."""
        from wsproto import ConnectionType, WSConnection
        from wsproto.events import AcceptConnection, RejectConnection, Request
        sock = socket.create_connection(("127.0.0.1", self.d.port), timeout=10)
        try:
            ws = WSConnection(ConnectionType.CLIENT)
            sock.sendall(ws.send(Request(host=host, target="/_lighthouse/ws",
                                         extra_headers=[(b"origin", origin.encode())] if origin else [])))
            while True:
                data = sock.recv(65536)
                ws.receive_data(data or None)
                for ev in ws.events():
                    if isinstance(ev, AcceptConnection):
                        return True
                    if isinstance(ev, RejectConnection):
                        return False
                if not data:
                    return False
        finally:
            sock.close()

    def test_the_terminal_view_s_calls(self):
        agent = self.started()
        sid = self.stream("agents.terminal", {"channel": agent, "cols": 80, "rows": 24, "open": True,
                                              "fullscreen": False})
        seen = []
        self.assertIn("tty=True", self.text(sid, "fake terminal 80x24", seen))
        self.assertIsNone(self.value("agents.type", {"channel": agent, "data": "é".encode()}))   # as typed: UTF-8
        self.text(sid, "[got é]", seen)
        self.assertIsNone(self.value("agents.resize", {"channel": agent, "cols": 90, "rows": 20}))
        self.text(sid, "[resized 90x20]", seen)
        got = self.error("agents.interrupt", {"channel": agent})               # idle: Esc stops nothing
        self.assertEqual(got["error"], "refused")
        self.p.say({"cancel": sid})
        again = self.stream("agents.terminal", {"channel": agent, "cols": 90, "rows": 20})   # followed again
        kept = self.p.item(again)
        while "data" not in kept:
            kept = self.p.item(again)
        self.assertTrue(kept["reset"])                                         # from all that is kept: drawn again
        self.assertIn(b"[got \xc3\xa9]", kept["data"])
        self.value("agents.type", {"channel": agent, "data": b"\x04"})           # the fake ag ends on Ctrl+D
        while "exit" not in kept:
            kept = self.p.item(again)
        self.assertEqual(kept, {"exit": 0})
        self.assertTrue(until(lambda: not self.session(agent)["terminal"]))
        gone = self.stream("agents.terminal", {"channel": agent, "cols": 90, "rows": 20})
        self.assertEqual(self.p.item(gone), {"exit": None, "none": True})

    def test_esc_stops_a_turn_a_message_opened(self):
        agent = self.started()
        sid = self.stream("agents.terminal", {"channel": agent, "cols": 80, "rows": 24, "open": True})
        seen = []
        self.text(sid, "fake terminal", seen)
        self.value("agents.send", {"channel": agent, "text": "do the thing", "cid": "k-1"})
        self.assertTrue(until(lambda: self.chat(agent)["current"]["state"] == "opening"))
        self.text(sid, "do the thing", seen)            # gone in once its harness started: before, Esc takes it back
        self.assertIsNone(self.value("agents.interrupt", {"channel": agent}))
        self.text(sid, "[got ESC]", seen)

    def test_an_agent_not_started_here_is_named_by_its_group(self):
        got = self.error("agents.view", {"channel": "c2"})                     # no session, no instance: which group?
        self.assertEqual(got["error"], "invalid")
        sid = self.stream("agents.view", {"channel": "c2", "group": "g", "detail": True})
        self.assertIn("reads", self.p.item(sid)["detail"])
        self.p.say({"cancel": sid})
        state = self.value("agents.state", {"channel": "c2"})                  # found wherever the home lists it
        self.assertEqual((state["status"], state["turn_over"]), ("idle", True))


if __name__ == "__main__":
    unittest.main()
