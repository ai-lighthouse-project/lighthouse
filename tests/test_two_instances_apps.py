"""An app instance with two Lighthouse instances of one server (DESIGN.md, step 43, I5b; tests/two_instances.py's Bed):
every app instance belongs to the Lighthouse instance that opened it, which alone runs its backend, its schedules and keeps
its data; the other lists it, "on" its owner, within seconds, asks its owner its tool calls and its close, and is
refused plainly while the owner is down. In order, on one bed, an app of the test's own (Probe: its tool `where` says
which Lighthouse's backend answers): opened on a, listed on b; b's tool call answered by a's backend, b starting none; a
name given on b, a's; a home's own instance (Settings) opened on a, never held by b; the router restarted, b's calls
answered meanwhile; a stopped, b lists it not running and its calls and close refused plainly; a back, b's close
closed by a. Every folder the test's own, never the user's home."""

import contextlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

from lighthouse.testing.apps import installed, write_app  # noqa: E402
from two_instances import Bed  # noqa: E402

PROBE = """name = "probe"
label = "Probe"
version = "1"
instances = "per-folder"
access = "group"
lighthouse = "1.3"

[backend]
command = ["python", "backend.py"]

[panel]
entry = "panel/index.html"

[agent]
offered = true
name = "Probe agent"

[[tools]]
name = "where"
description = "Which Lighthouse's backend answers."
input_schema = { type = "object", properties = {} }
"""
BACKEND = """import json, os
from lighthouse_app import connect
g = connect()

@g.tools.handle("where")
def where(here, args, caller):
    return json.dumps({"pid": os.getpid(), "home": g.data.home()})

@g.requests.get("where")
def where_asked(here, query):
    return {"pid": os.getpid(), "home": g.data.home()}

g.run()
"""
GROUP = "g"


def until(test, wait=20.0, every=0.25):
    end = time.monotonic() + wait
    while time.monotonic() < end:
        got = test()
        if got:
            return got
        time.sleep(every)
    return test()


class AppsOfTwoInstancesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="gx-2a-")
        src = write_app(os.path.join(cls.tmp, "apps-src"), "probe", PROBE, BACKEND)
        cls.bed = Bed(cls.tmp).make()
        cls.bed.env["LIGHTHOUSE_APPS_PATH"] = installed([src], os.path.join(cls.tmp, "apps-path"))
        try:
            cls.bed.start("a")
            made = cls.bed.call("a", "tree.make", {"kind": "group", "name": GROUP})
            assert "value" in made, made
            cls.bed.start("b")
            for name in ("a", "b"):          # (an agent of the group on each: its records read as the home is)
                st, got = cls.bed.post(name, "/api/sessions", {"gatherer": GROUP, "harness": "claude",
                                                               "cwd": os.path.join(cls.bed.homes[name], "work")})
                assert st == 200, got
        except Exception:
            cls.bed.close()
            shutil.rmtree(cls.tmp, ignore_errors=True)
            raise
        cls.probe = ""

    @classmethod
    def tearDownClass(cls):
        cls.bed.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def listed(self, name, app="probe"):
        """{id: its record} of the app's open instances, as `name`'s home lists them to its page (`home.read` of its
        instances: every group's records read first, as the page's stream has them)."""
        ins = (self.bed.call(name, "home.read", {"topics": ["instances"]}).get("value") or {}).get("instances") or {}
        return {i["id"]: i for i in ins.values() if isinstance(i, dict) and i.get("app") == app}

    def where(self, name):
        """`name`'s call of the probe's tool `where` (as the page's POST /api/apps/call) -> (its result's text, error)."""
        st, got = self.bed.post(name, "/api/apps/call", {"app": "probe", "gatherer": GROUP, "instance": self.probe,
                                                         "tool": "where"})
        self.assertEqual(st, 200, got)
        return got["content"][0]["text"], got.get("isError", False)

    def test_1_opened_on_a_listed_on_b_on_a(self):
        work = os.path.join(self.bed.homes["a"], "work")
        type(self).probe = self.bed.call("a", "apps.open", {"app": "probe", "group": GROUP, "folder": work})["value"]["id"]
        self.assertNotIn("elsewhere", self.listed("a")[self.probe])         # (a's own: said by none, as before)
        on_b = until(lambda: self.listed("b").get(self.probe), 15)
        self.assertTrue(on_b, "b never listed a's probe")
        self.assertEqual((on_b["elsewhere"]["name"], on_b["elsewhere"]["up"]), ("a", True))

    def test_2_bs_call_answered_by_as_backend_b_starting_none(self):
        text, error = self.where("b")
        self.assertFalse(error, text)
        self.assertEqual(json.loads(text)["home"], self.bed.homes["a"])
        self.assertFalse(os.path.exists(os.path.join(self.bed.homes["b"], "apps", "probe", "data")), "b's backend ran")
        with urllib.request.urlopen(f"{self.origin('b')}/api/w/{GROUP}/{self.probe}/where", timeout=30) as r:
            self.assertEqual(json.loads(r.read())["home"], self.bed.homes["a"])     # (I5b-2: its route, carried to a)

    def test_2b_bs_page_s_panel_of_it_carried_to_a(self):
        """(I5b-2) b's page's panel of a's instance: its socket on b's app origin, carried to a connection a opens for it
        -- the hellos, a call answered by a's backend, its reply back in order."""
        with self.panel("b") as p:
            self.assertTrue(p.accepted)
            for n in range(3):
                got = p.call("tools.call", {"tool": "where", "args": {}})
                self.assertIn("value", got, got)
                self.assertEqual(json.loads(got["value"]["content"][0]["text"])["home"], self.bed.homes["a"])
        self.assertFalse(os.path.exists(os.path.join(self.bed.homes["b"], "apps", "probe", "data")), "b's backend ran")

    def origin(self, name):
        return next(x["origin"] for x in self.bed.get(name, f"/api/apps?gatherer={GROUP}")["apps"]
                    if (x.get("manifest") or {}).get("name", x.get("name")) == "probe")

    def panel(self, name):
        from types import SimpleNamespace
        from lighthouse.testing.panel import Panel
        origin = self.origin(name)
        return Panel(app="probe", instance=SimpleNamespace(id=self.probe, gatherer=GROUP),
                     port=int(origin.rsplit(":", 1)[1]), origin=origin, timeout=30)

    def test_2c_open_app_on_a_from_b(self):
        peer = until(lambda: next((p for p in self.bed.get("b", "/api/home").get("launch_instances", [])
                                   if p["name"] == "a" and p["up"]), None))
        self.assertTrue(peer)
        work = os.path.join(self.bed.homes["a"], "work")
        got = self.bed.call("b", "apps.open", {"app": "probe", "group": GROUP,
                                               "folder": work, "machine": "lighthouse:" + peer["id"]})
        self.assertIn("value", got, got)
        app = got["value"]
        self.assertEqual(app["folder"], work)
        self.assertNotIn("elsewhere", self.listed("a")[app["id"]])
        self.assertEqual(self.listed("b")[app["id"]]["elsewhere"]["name"], "a")
        listed = self.bed.call("b", "apps.list", {"group": GROUP})["value"]["instances"]
        self.assertEqual(next(i for i in listed if i["id"] == app["id"])["elsewhere"], {"name": "a", "up": True})
        with urllib.request.urlopen(f"{self.origin('b')}/api/w/{GROUP}/{app['id']}/where", timeout=30) as reply:
            self.assertEqual(json.loads(reply.read())["home"], self.bed.homes["a"])

    def test_2d_start_app_and_its_agent_on_a_from_b(self):
        peer = next(p for p in self.bed.get("b", "/api/home")["launch_instances"] if p["name"] == "a")
        work = os.path.join(self.bed.homes["a"], "work")
        got = self.bed.call("b", "apps.start", {"app": "probe", "group": GROUP, "harness": "claude",
                                                "cwd": work, "machine": "lighthouse:" + peer["id"]})
        self.assertIn("value", got, got)
        app, session = got["value"]["instance"], got["value"]["session"]
        with contextlib.closing(self.bed.db("agents")) as db:
            self.assertEqual(db.execute("SELECT instance FROM sessions WHERE session_id = ?",
                                        (session["session_id"],)).fetchone(), (peer["id"],))
        self.assertEqual(self.listed("b")[app["id"]]["elsewhere"]["name"], "a")

    def test_2e_a_folders_open_one_is_its_machines_whichever_lighthouse_asks(self):
        """(2026-12-16: an agent's `?new=1&machine=<machine>` link is apps.open on that machine) An app of one per
        folder asked for on a Lighthouse, at a folder it has one open at: that one, as its policy says, asked again the
        same; asked for at that folder by another Lighthouse of the group on the same machine (both of the bed's are):
        that same one -- an instance is its machine's (instances_there.ts's `here`), so neither makes a second."""
        peer = next(p for p in self.bed.get("b", "/api/home")["launch_instances"] if p["name"] == "a")
        work = os.path.join(self.bed.homes["a"], "work")
        on_a = {"app": "probe", "group": GROUP, "folder": work, "machine": "lighthouse:" + peer["id"]}
        first = self.bed.call("b", "apps.open", on_a)["value"]
        self.assertEqual(self.bed.call("b", "apps.open", on_a)["value"]["id"], first["id"])
        mine = self.bed.call("b", "apps.open", {"app": "probe", "group": GROUP, "folder": work})
        self.assertIn("value", mine, mine)
        self.assertEqual(mine["value"]["id"], first["id"])
        self.assertEqual(self.listed("b")[first["id"]]["elsewhere"]["name"], "a")
        self.assertEqual([i for i in self.listed("a").values() if i.get("folder") == work and i["id"] != first["id"]],
                         [])

    def test_3_a_name_given_on_b_is_as_the_last_written_on_both(self):
        self.bed.call("b", "apps.rename", {"group": GROUP, "id": self.probe, "name": "from b"})
        self.assertTrue(until(lambda: self.listed("a")[self.probe]["name"] == "from b", 15))
        done = []
        for name in ("a", "b"):
            threading.Thread(target=lambda n=name: done.append(self.bed.call(n, "apps.rename", {
                "group": GROUP, "id": self.probe, "name": f"at once {n}"})), daemon=True).start()
        self.assertTrue(until(lambda: len(done) == 2, 30))
        same = until(lambda: (self.listed("a")[self.probe]["name"] == self.listed("b")[self.probe]["name"]
                              and self.listed("a")[self.probe]["name"].startswith("at once")), 15)
        self.assertTrue(same, (self.listed("a")[self.probe]["name"], self.listed("b")[self.probe]["name"]))

    def test_4_a_homes_own_on_a_never_held_by_b(self):
        own = self.bed.call("a", "apps.open", {"app": "settings", "group": ""})["value"]["id"]
        self.assertIn(own, self.listed("a", "settings"))
        code, out = self.bed.cli("b", "restart", "--web")
        self.assertEqual(code, 0, out)
        self.assertNotIn(own, self.listed("b", "settings"))

    def test_5_the_router_restarted_bs_calls_answered_meanwhile(self):
        self.assertTrue(until(lambda: self.probe in self.listed("b"), 20))
        results, stop = [], threading.Event()

        def ask():
            while not stop.is_set():
                results.append(self.where("b"))
                time.sleep(0.2)
        t = threading.Thread(target=ask, daemon=True)
        t.start()
        code, out = self.bed.cli("a", "restart", "--router")
        self.assertEqual(code, 0, out)
        time.sleep(3)
        stop.set()
        t.join(60)
        self.assertGreater(len(results), 5)
        self.assertEqual([r for r in results if r[1]], [], "a call refused across the router's restart")

    def test_6_a_stopped_listed_not_running_refused_plainly_then_back(self):
        code, out = self.bed.stop("a")
        self.assertEqual(code, 0, out)
        down = until(lambda: (self.listed("b").get(self.probe) or {}).get("elsewhere", {}).get("up") is False, 30)
        self.assertTrue(down, self.listed("b").get(self.probe))
        peer = next(p for p in self.bed.get("b", "/api/home")["launch_instances"] if p["name"] == "a")
        got = self.bed.call("b", "apps.open", {"app": "probe", "group": GROUP, "machine": "lighthouse:" + peer["id"]})
        self.assertIn("not running", got.get("message", ""))
        text, error = self.where("b")
        self.assertTrue(error)
        self.assertIn("runs on the Lighthouse instance a", text)
        self.assertIn("which is not running now", text)
        with self.assertRaises(urllib.error.HTTPError) as got:      # (I5b-2: its route, refused plainly)
            urllib.request.urlopen(f"{self.origin('b')}/api/w/{GROUP}/{self.probe}/where", timeout=30)
        self.assertEqual(got.exception.code, 503)
        self.assertIn("not running now", got.exception.read().decode())
        answered = None
        try:                                                        # (its panel's socket: closed, try again later)
            with self.panel("b") as p:
                answered = p.call("tools.call", {"tool": "where", "args": {}})
        except Exception:  # noqa: BLE001 - its socket closed, however the client says so
            pass
        self.assertFalse(answered and "value" in answered, answered)
        got = self.bed.call("b", "apps.close", {"group": GROUP, "id": self.probe})
        self.assertIn("error", got)
        self.assertIn("not running now", json.dumps(got))
        self.assertIn(self.probe, self.listed("b"))
        self.bed.start("a")
        text, error = self.where("b")
        self.assertFalse(error, text)
        self.assertEqual(json.loads(text)["home"], self.bed.homes["a"])
        self.assertNotIn("error", self.bed.call("b", "apps.close", {"group": GROUP, "id": self.probe}))
        self.assertTrue(until(lambda: self.probe not in self.listed("a") and self.probe not in self.listed("b"), 15))


if __name__ == "__main__":
    unittest.main()
