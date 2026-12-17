"""A start box's Browse… of another Lighthouse instance of the same server (app protocol 1.30, router 1.4; tests/
two_instances.py's Bed): b asks machines.listing of a's `lighthouse:<id>` for a start in a group -- a's platform lists its own
folders, through the server's router, which checks it as a launch in that group (none said: refused before a lists
anything); then b's agents.create on a, in the folder picked there, starts the agent on a in that folder at once. A
stopped, the listing is refused plainly. Every folder the test's own, never the user's home."""

import contextlib
import os
import shutil
import sys
import tempfile
import time
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

from two_instances import Bed  # noqa: E402

GROUP = "g"


def until(test, wait=20.0, every=0.25):
    end = time.monotonic() + wait
    while time.monotonic() < end:
        got = test()
        if got:
            return got
        time.sleep(every)
    return test()


class BrowseAnotherInstanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="gx-2b-")
        cls.bed = Bed(cls.tmp).make()
        # a's own folders to browse: a tree no other test's, under a's home
        cls.tree = os.path.join(cls.bed.homes["a"], "work", "tree")
        for sub in ("api", "web", ".hidden"):
            os.makedirs(os.path.join(cls.tree, sub), exist_ok=True)
        with open(os.path.join(cls.tree, "README.md"), "w", encoding="utf-8") as fh:
            fh.write("a file, never listed\n")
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

    @classmethod
    def tearDownClass(cls):
        cls.bed.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def peer(self, name="b", of="a"):
        """`of` as `name` offers it to start on: {id, name, up} (its home's launch_instances)."""
        got = until(lambda: next((p for p in self.bed.get(name, "/api/home").get("launch_instances", [])
                                  if p["name"] == of and p["up"]), None))
        self.assertTrue(got, f"{name} never listed {of} as up")
        return got

    def test_1_bs_browse_lists_as_own_folders_for_a_start_in_the_group(self):
        a = self.peer()
        got = self.bed.call("b", "machines.listing", {"name": f"lighthouse:{a['id']}", "dir": self.tree, "group": GROUP})
        self.assertIn("value", got, got)
        listed = got["value"]
        self.assertEqual(os.path.realpath(listed["dir"]), os.path.realpath(self.tree))
        self.assertEqual(sorted(f for f in listed["folders"] if not f.startswith(".")), ["api", "web"])
        self.assertNotIn("README.md", listed["folders"])          # (folders only)
        home = self.bed.call("b", "machines.listing", {"name": f"lighthouse:{a['id']}", "group": GROUP})
        self.assertIn("value", home, home)                        # (none said: the home folder there)
        self.assertTrue(home["value"]["dir"])

    def test_2_a_browse_with_no_group_is_refused_by_the_router(self):
        a = self.peer()
        got = self.bed.call("b", "machines.listing", {"name": f"lighthouse:{a['id']}", "dir": self.tree})
        self.assertEqual(got.get("error"), "launch_forbidden", got)          # (the router's: checked as a launch)
        self.assertIn("group", got["message"].lower(), got)

    def test_3_bs_start_on_a_in_the_folder_picked_there_at_once(self):
        a = self.peer()
        picked = os.path.join(self.tree, "web")
        got = self.bed.call("b", "agents.create", {"group": GROUP, "harness": "claude", "cwd": picked,
                                                   "machine": f"lighthouse:{a['id']}"})
        self.assertIn("value", got, got)
        session = got["value"]["session_id"]
        with contextlib.closing(self.bed.db("agents")) as db:
            row = db.execute("SELECT instance, cwd FROM sessions WHERE session_id = ?", (session,)).fetchone()
        self.assertEqual(row[0], a["id"])                          # (a runs it)
        self.assertEqual(os.path.realpath(row[1]), os.path.realpath(picked))  # (in the folder picked there)

    def test_4_a_stopped_its_folders_refused_plainly(self):
        a = self.peer()
        code, out = self.bed.stop("a")
        self.assertEqual(code, 0, out)
        try:
            gone = until(lambda: not any(p["up"] for p in self.bed.get("b", "/api/home").get("launch_instances", [])
                                         if p["name"] == "a"), 30)
            self.assertTrue(gone, "b still lists a as up")
            got = self.bed.call("b", "machines.listing", {"name": f"lighthouse:{a['id']}", "dir": self.tree,
                                                          "group": GROUP})
            self.assertIn("error", got, got)
            self.assertIn("a is not running", got["message"], got)
        finally:
            self.bed.start("a")


if __name__ == "__main__":
    unittest.main()
