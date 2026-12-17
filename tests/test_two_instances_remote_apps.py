"""(2026-12-15) An app only one Lighthouse instance of a server hosts (DESIGN.md I5b, "Apps installed on another
instance only"; tests/two_instances.py's Bed): each instance keeps the apps it hosts on the server (lighthouse.db's
`instance_apps`), and the other reads them there. In order, on one bed, an app of the test's own installed on a alone
(Solo: its tool `where` says which Lighthouse's backend answers): a's apps kept on the server, b's without it; an
instance opened on a offered to b's agent of the group, under each launch's names, apps_list saying where it runs; b's
agent's call answered by a's backend, b starting none; b's agent of another group neither offered it nor let use it;
none open in the group: refused, saying where it is installed, none opened on b; a stopped: still listed, the call
refused plainly. Every folder the test's own, never the user's home."""

import json
import os
import shutil
import sqlite3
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

from lighthouse.agents.execution.runtime import run_tokens  # noqa: E402
from lighthouse.testing.apps import installed, write_app  # noqa: E402
from two_instances import Bed  # noqa: E402

SOLO = """name = "solo"
label = "Solo"
version = "1"
instances = "per-folder"
access = "group"
lighthouse = "1.3"

[backend]
command = ["python", "backend.py"]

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
    return json.dumps({"pid": os.getpid(), "home": g.data.home(), "group": caller.gatherer})

g.run()
"""
#: (2026-12-15) an app of one instance a group, installed on both: as Notes is
SHARED = SOLO.replace('name = "solo"', 'name = "shared"').replace('label = "Solo"', 'label = "Shared"').replace(
    'instances = "per-folder"', 'instances = "one"')
GROUP = "g"


def until(test, wait=20.0, every=0.25):
    end = time.monotonic() + wait
    while time.monotonic() < end:
        got = test()
        if got:
            return got
        time.sleep(every)
    return test()


class AppOnOneInstanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="gx-2r-")
        src = write_app(os.path.join(cls.tmp, "apps-src"), "solo", SOLO, BACKEND)
        shared = write_app(os.path.join(cls.tmp, "apps-src"), "shared", SHARED, BACKEND)
        cls.bed = Bed(cls.tmp).make()
        cls.bed.envs["a"] = {"LIGHTHOUSE_APPS_PATH": installed([src, shared], os.path.join(cls.tmp, "apps-a"))}
        cls.bed.envs["b"] = {"LIGHTHOUSE_APPS_PATH": installed([shared], os.path.join(cls.tmp, "apps-b"))}
        try:
            cls.bed.start("a")
            for group in (GROUP, "h"):
                made = cls.bed.call("a", "tree.make", {"kind": "group", "name": group})
                assert "value" in made, made
            # a as on a machine of its own (its row in the bed's own server, before b reads the instances): what a
            # client on another computer is -- its folders not b's, so an instance of a's is not one b may take as here
            with sqlite3.connect(os.path.join(cls.bed.server, "agents", "agents.db"), timeout=10) as db:
                db.execute("UPDATE instances SET machine = 'another-machine' WHERE home = ?", (cls.bed.homes["a"],))
            cls.bed.start("b")
            cls.agent = {}
            for name, group in (("b", GROUP), ("other", "h")):
                st, got = cls.bed.post("b", "/api/sessions", {"gatherer": group, "harness": "claude",
                                                              "cwd": os.path.join(cls.bed.homes["b"], "work")})
                assert st == 200, got
                cls.agent[name] = got.get("session_id") or got.get("agent") or got.get("id")
                assert cls.agent[name], got
            # (a token for each, as a test standing in for its run: run_tokens.mint, in the bed's own server)
            cls.token = {name: run_tokens.mint(actor, cls.bed.homes["b"]) for name, actor in cls.agent.items()}
        except Exception:
            cls.bed.close()
            shutil.rmtree(cls.tmp, ignore_errors=True)
            raise
        cls.solo = ""

    @classmethod
    def tearDownClass(cls):
        cls.bed.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def post(self, path, body, actor):
        """POST `body` to b's `path` as agent `actor`'s run (its token) -> (status, its JSON)."""
        req = urllib.request.Request(self.bed.url("b") + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json",
                                              "Authorization": f"Bearer {self.token[self._name(actor)]}"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode()[:2000]

    def _name(self, actor):
        return next(n for n, a in self.agent.items() if a == actor)

    def listed(self, actor, names=None):
        """The names of the tools b's MCP server lists agent `actor`, launched with `names` (none: before the rename)."""
        query = f"?tool_names={names}" if names else ""
        st, got = self.post(f"/mcp/{actor}{query}", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, actor)
        self.assertEqual(st, 200, got)
        return [t["name"] for t in got["result"]["tools"]]

    def call(self, actor, tool, args=None):
        """Agent `actor`'s call of `tool` on b, as `lighthouse apps call` makes it -> (its text, whether an error)."""
        st, got = self.post("/api/apps/agent/call", {"actor": actor, "tool": tool, "args": args or {}}, actor)
        self.assertEqual(st, 200, got)
        return got["content"][0]["text"], bool(got.get("isError"))

    def test_1_each_keeps_its_apps_on_the_server(self):
        ids = {p["name"]: p["id"] for p in self.bed.get("b", "/api/home")["launch_instances"]}
        kept = lambda: {(g, a) for g, a in self.bed.db("lighthouse").execute("SELECT lighthouse, app FROM instance_apps")}
        self.assertTrue(until(lambda: (ids["a"], "solo") in kept(), 15), kept())
        self.assertEqual({g for g, app in kept() if app == "solo"}, {ids["a"]}, "b's rows without it")
        self.assertEqual(len({g for g, _ in kept()}), 2, "each instance's own rows")

    def test_2_opened_on_a_offered_to_bs_agent_under_each_launchs_names(self):
        work = os.path.join(self.bed.homes["a"], "work")
        type(self).solo = self.bed.call("a", "apps.open", {"app": "solo", "group": GROUP, "folder": work})["value"]["id"]
        self.assertTrue(until(lambda: "solo_where" in self.listed(self.agent["b"]), 20), self.listed(self.agent["b"]))
        for names in ("agents", "lighthouse"):
            self.assertIn("solo_where", self.listed(self.agent["b"], names))
        text, error = self.call(self.agent["b"], "apps_list")
        self.assertFalse(error, text)
        self.assertIn("- Solo (solo): Solo. Used by every agent of the group. Installed on a", text)

    def test_3_bs_agents_call_answered_by_as_backend_b_starting_none(self):
        text, error = self.call(self.agent["b"], "solo_where")
        self.assertFalse(error, text)
        said = json.loads(text)
        self.assertEqual((said["home"], said["group"]), (self.bed.homes["a"], GROUP))
        self.assertFalse(os.path.exists(os.path.join(self.bed.homes["b"], "apps", "solo")), "b ran it")

    def test_4_an_agent_of_another_group_neither_offered_it_nor_let_use_it(self):
        self.assertNotIn("solo_where", self.listed(self.agent["other"]))
        text, error = self.call(self.agent["other"], "solo_where", {"instance": self.solo})
        self.assertTrue(error, text)

    def test_5_none_open_refused_saying_where_installed_none_opened_on_b(self):
        self.assertNotIn("error", self.bed.call("a", "apps.close", {"group": GROUP, "id": self.solo}))
        refused = lambda: self.call(self.agent["b"], "solo_where")
        self.assertTrue(until(lambda: refused()[1] and "is installed on a" in refused()[0], 15), refused())
        text, _ = refused()
        self.assertTrue(text.startswith("Solo is installed on a"), text)
        self.assertIn("not on this one, and none of it is open in your group: open one there", text)
        self.assertFalse(os.path.exists(os.path.join(self.bed.homes["b"], "apps", "solo")), "b opened one")

    def test_5b_an_app_of_one_instance_a_group_installed_on_both_uses_the_groups_on_a(self):
        """(2026-12-15) As Notes: open on a alone, b's agent's call naming none answered by a's -- not one opened at
        b's agent's folder on b."""
        work = os.path.join(self.bed.homes["a"], "work")
        opened = self.bed.call("a", "apps.open", {"app": "shared", "group": GROUP, "folder": work})["value"]["id"]
        held = lambda: (self.bed.call("b", "home.read", {"topics": ["instances"]}).get("value") or {}).get("instances")
        self.assertTrue(until(lambda: opened in (held() or {}), 15), "b never held a's")    # (b follows a every 2 s)
        answered = lambda: self.call(self.agent["b"], "shared_where")
        self.assertTrue(until(lambda: not answered()[1] and json.loads(answered()[0])["home"] == self.bed.homes["a"],
                              20), answered())
        self.assertFalse(os.path.exists(os.path.join(self.bed.homes["b"], "apps", "shared", "data")), "b opened one")

    def test_6_a_stopped_still_listed_its_call_refused_plainly(self):
        work = os.path.join(self.bed.homes["a"], "work")
        type(self).solo = self.bed.call("a", "apps.open", {"app": "solo", "group": GROUP, "folder": work})["value"]["id"]
        self.assertTrue(until(lambda: not self.call(self.agent["b"], "solo_where")[1], 20))
        code, out = self.bed.stop("a")
        self.assertEqual(code, 0, out)
        down = lambda: self.call(self.agent["b"], "solo_where")
        self.assertTrue(until(lambda: "not running" in down()[0], 30), down())
        self.assertTrue(down()[1])
        self.assertIn("solo_where", self.listed(self.agent["b"]))


if __name__ == "__main__":
    unittest.main()
