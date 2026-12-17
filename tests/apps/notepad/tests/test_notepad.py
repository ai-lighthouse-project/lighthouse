"""Notepad's own tests: its backend's setup(lighthouse) given lighthouse_app's fake Lighthouse's object, as its program gives it
connect()'s -- imported by its package's name (notepad.backend), as from this folder (`python -m unittest discover -s
tests`) or anywhere after `pip install -e .`, with no sys.path of its own."""

import os
import time
import unittest

from lighthouse_app.testing import FakeLighthouse

from notepad.backend import setup

FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # its app.toml: what it may call


class NotepadTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeLighthouse(setup, folder=FOLDER)
        self.addCleanup(self.fake.close)
        self.inst = self.fake.open(folder=FOLDER)

    def test_a_note_its_tool_adds_is_kept_and_told_its_panels(self):
        self.assertEqual(self.fake.text(self.inst, "add", {"text": "milk"}, "c1"), "kept: milk")
        self.assertEqual(self.fake.events("notepad.added"), [{"text": "milk"}])
        self.assertEqual(self.fake.told[-1], (self.inst.id, {"said": "kept: milk"}))
        self.assertTrue(self.fake.tool(self.inst, "add", {"text": " "})["isError"])

    def test_an_agent_attached_is_told_what_it_holds(self):
        self.fake.text(self.inst, "add", {"text": "milk"})
        self.fake.attach(self.inst, "c1")
        told = [r for r in self.fake.rows if r["type"] == "context_stream"]
        self.assertEqual([(r["properties"]["channel"], r["payload"]["text"]) for r in told],
                         [("c1", "The notepad holds: milk")])
        self.assertEqual(told[0]["payload"]["stream"], "Notepad")
        self.assertEqual(self.fake.told[-1], (self.inst.id, {"agents": ["c1"]}))

    def test_its_routes(self):
        self.fake.text(self.inst, "add", {"text": "milk"})
        panel = self.fake.panel_open(self.inst)
        self.assertEqual(self.fake.json(self.inst, "GET", "count"), (200, {"notes": 1, "panels": 1}))
        self.fake.panel_close(self.inst, panel)
        self.assertEqual(self.fake.json(self.inst, "GET", "count"), (200, {"notes": 1, "panels": 0}))
        self.assertEqual(self.fake.json(self.inst, "POST", "remind", {"after": 0, "text": "water"}), (200, {"in": 0}))
        until = time.time() + 5
        while not self.fake.notices and time.time() < until:
            time.sleep(0.02)
        self.assertEqual(self.fake.notices[0]["where"], {"note": "water"})
        status, got = self.fake.json(self.inst, "POST", "remind", {"after": "soon"})
        self.assertEqual((status, got["error"]), (400, "invalid"))
        r = self.fake.request(self.inst, "GET", "frames", {"n": "2"})
        self.assertEqual(list(r.stream), [({"n": 0}, b"\x00"), ({"n": 1}, b"\x00\x01"), ({"done": True}, None)])
        r = self.fake.request(self.inst, "GET", "export", {"dl": "1"})
        with open(r.file["path"]) as fh:
            self.assertEqual(fh.read(), "- milk\n")
        self.assertEqual(self.fake.request(self.inst, "GET", "count").json(), {"notes": 1, "panels": 0})

    def test_a_reminder_waits_as_the_user_set_it(self):
        self.assertEqual(self.fake.lighthouse.settings.get(), {"remind_after": "5", "tell_agents": True})
        self.assertEqual(self.fake.json(self.inst, "POST", "remind", {"text": "x"}), (200, {"in": 5.0}))
        self.fake.set_settings(remind_after="30")
        self.assertEqual(self.fake.json(self.inst, "POST", "remind", {"text": "x"}), (200, {"in": 30.0}))


if __name__ == "__main__":
    unittest.main()
