"""The executor (apps/executor/; DESIGN.md, "Step 23", 4): the machine tools as an app's tools. Its files -- atomic
writes, sha256 preconditions, {size, mtime, sha256} -- its search, its folders (a relative path from its own, any
other reached, its own never removed) and its records
(file_touched, executor.ran), on the fake Lighthouse; its commands against a real supervisor on a
scratch home, the backend its client: run in the foreground and the background, their output read back (after the
backend restarts too: the command runs on in the supervisor), input, stop. And that no home finds it before phase
23.4 wires it in."""

import hashlib
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "apps", "executor"))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_app first (lighthouse/sdk)
from lighthouse_app import LighthouseError, Invalid, NotFound, Refused  # noqa: E402
from lighthouse_app.testing import FakeLighthouse  # noqa: E402
from lighthouse_interface.manifest import Manifest, parse  # noqa: E402

from lighthouse.core.clients import supervisor as sv  # noqa: E402
from executor import backend, commands, files, places, records, search, shells  # noqa: E402

FOLDER = os.path.join(ROOT, "apps", "executor")
MANIFEST = "app.toml"
WAIT = 20.0


def manifest() -> Manifest:
    with open(os.path.join(FOLDER, MANIFEST), "rb") as fh:
        return parse(tomllib.load(fh), FOLDER, MANIFEST)


def no_supervisor():
    raise Refused("no supervisor here")


class Case(unittest.TestCase):
    supervisor = staticmethod(no_supervisor)
    environment = None

    def backend(self):
        """A backend's setup function, its commands let go of at the test's end."""
        def setup(g):
            self.addCleanup(backend.setup(g, supervisor=self.supervisor, environment=self.environment).close)
        return setup

    def make(self, folder=None, args=None):
        fake = FakeLighthouse(self.backend(), manifest=manifest())
        self.addCleanup(fake.close)
        inst = fake.open(folder=folder or self.folder, args=args)
        fake.attach(inst, "c1")
        return fake, inst

    def setUp(self):
        self.folder = os.path.realpath(tempfile.mkdtemp(prefix="gx-ex-folder-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-ex-tmp-"))      # the temporary folder, as it sees it:
        self.addCleanup(shutil.rmtree, self.tmp, True)                         # one of its own folders
        patches = [mock.patch.object(places, "TEMPORARY", (self.tmp,))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def call(self, tool, args=None, caller="c1", inst=None, fake=None):
        """The tool's answer (JSON), as agent `caller` calls it; its refusal raised."""
        import json
        got = (fake or self.fake).tool(inst or self.inst, tool, args or {}, caller)
        self.assertFalse(got["isError"], got)
        return json.loads(got["content"][0]["text"])

    def touched(self, fake=None):
        rows = [r for r in (fake or self.fake).rows if r["type"] == "file_touched"]
        return [(r["payload"]["how"], r["payload"]["path"], r["payload"]["detail"], r["payload"]["call"]) for r in rows]

    def ran(self, fake=None):
        return [r["payload"] for r in (fake or self.fake).rows if r["type"] == "executor.ran"]


class FilesTest(Case):
    def setUp(self):
        super().setUp()
        self.fake, self.inst = self.make()

    def test_a_call_made_for_the_executor_at_another_folder_is_refused_before_it_runs(self):
        path = os.path.join(self.folder, "a.txt")
        self.call("write", {"path": path, "content": "x", "at": self.folder})      # (made for this one)
        elsewhere = self.folder + "-other"
        for tool, args in (("write", {"path": path, "content": "y"}), ("run", {"command": "touch b.txt"}),
                           ("read", {"path": path}), ("stat", {"path": "."})):
            with self.assertRaises(Refused) as said:
                self.call(tool, {**args, "at": elsewhere})
            self.assertTrue(str(said.exception).startswith(f"{places.ELSEWHERE} {elsewhere}: this executor's "
                                                           f"folder is {self.folder}"), str(said.exception))
        self.assertEqual(sorted(os.listdir(self.folder)), ["a.txt"])            # nothing run, nothing written
        with open(path) as fh:
            self.assertEqual(fh.read(), "x")

    def test_write_read_replace_atomically_and_on_their_preconditions(self):
        path = os.path.join(self.folder, "a.txt")
        got = self.call("write", {"path": path, "content": "one\ntwo\n", "if_sha256": "", "call": "t1"})
        sha = hashlib.sha256(b"one\ntwo\n").hexdigest()
        self.assertEqual((got["path"], got["size"], got["sha256"], got["created"]), (path, 8, sha, True))
        self.assertEqual(got["mtime"], os.stat(path).st_mtime)
        with self.assertRaises(Refused):                           # "": only where no file is
            self.call("write", {"path": path, "content": "x", "if_sha256": ""})
        os.chmod(path, 0o640)
        read = self.call("read", {"path": path, "call": "t2"})
        self.assertEqual((read["content"], read["encoding"], read["sha256"], read["size"]), ("one\ntwo\n", "utf-8",
                                                                                              sha, 8))
        with open(path, "a") as fh:                               # changed by someone else since it was read
            fh.write("three\n")
        with self.assertRaises(Refused) as ctx:
            self.call("replace", {"path": path, "old": "two", "new": "2", "if_sha256": sha})
        self.assertIn("changed since", str(ctx.exception))
        now = hashlib.sha256(b"one\ntwo\nthree\n").hexdigest()
        got = self.call("replace", {"path": path, "old": "two", "new": "2", "if_sha256": now, "call": "t3"})
        self.assertEqual(got["replaced"], 1)
        with open(path) as fh:
            self.assertEqual(fh.read(), "one\n2\nthree\n")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o640)   # its mode kept through the rename
        self.assertEqual(os.listdir(self.folder), ["a.txt"])            # no temporary file left
        with self.assertRaises(Refused):
            self.call("write", {"path": path, "content": "x", "if_sha256": sha})
        self.call("write", {"path": path, "content": "a a a"})
        with self.assertRaises(Invalid):                           # there three times: which?
            self.call("replace", {"path": path, "old": "a", "new": "b"})
        self.assertEqual(self.call("replace", {"path": path, "old": "a", "new": "b", "all": True})["replaced"], 3)
        with self.assertRaises(Invalid):
            self.call("replace", {"path": path, "old": "zzz", "new": "y"})
        made = self.call("write", {"path": os.path.join(self.folder, "new", "deep", "b.txt"), "content": "b"})
        self.assertTrue(made["created"])                           # its folders made

    def test_read_by_lines_numbers_them_and_says_how_many_the_file_has(self):
        path = os.path.join(self.folder, "a.txt")
        long = "x" * 2500
        with open(path, "wb") as fh:
            fh.write(f"one\ntwo\r\nthree\n{long}\nfive".encode())
        got = self.call("read", {"path": path, "line": 2, "count": 3, "call": "l1"})
        self.assertEqual((got["line"], got["count"], got["total"], got["lines_cut"]), (2, 3, 5, 1))
        self.assertEqual(got["content"], f"2\ttwo\n3\tthree\n4\t{'x' * 2000} ... [500 characters cut]\n")
        self.assertEqual(got["sha256"], hashlib.sha256(f"one\ntwo\r\nthree\n{long}\nfive".encode()).hexdigest())
        self.assertNotIn("offset", got)
        # by default from line 1, 2000 lines; the last line, with no newline after it, a line all the same
        got = self.call("read", {"path": path, "count": 9})
        self.assertEqual((got["count"], got["total"]), (5, 5))
        self.assertTrue(got["content"].endswith("5\tfive\n"))
        self.assertEqual(self.call("read", {"path": path, "line": 1})["count"], 5)
        # past its end: none, and how many it has
        got = self.call("read", {"path": path, "line": 9})
        self.assertEqual((got["content"], got["count"], got["total"]), ("", 0, 5))
        # numbered false: the lines as they are, each with its newline but a last one without
        self.assertEqual(self.call("read", {"path": path, "line": 2, "count": 2, "numbered": False})["content"],
                         "two\r\nthree\n")
        self.assertEqual(self.call("read", {"path": path, "line": 5, "numbered": False})["content"], "five")
        # recorded as the lines it showed, from their first
        self.assertEqual(self.touched()[0], ("read", path, {"lines": [[2, ["two\r", "three", long[:400]]]]}, "l1"))
        # an empty file: no lines
        empty = os.path.join(self.folder, "empty.txt")
        open(empty, "w").close()
        self.assertEqual(self.call("read", {"path": empty, "line": 1})["total"], 0)
        # what it takes
        for args, said in (({"line": 0}, "line: a whole number"), ({"count": -1}, "count: a whole number"),
                           ({"line": 1.5}, "line: a whole number"), ({"line": True}, "line: a whole number"),
                           ({"line": 1, "offset": 3}, "not both")):
            with self.assertRaises(Invalid) as ctx:
                self.call("read", {"path": path, **args})
            self.assertIn(said, str(ctx.exception))
        with open(os.path.join(self.folder, "bin"), "wb") as fh:
            fh.write(b"\xff\xfe\n")
        with self.assertRaises(Invalid) as ctx:
            self.call("read", {"path": os.path.join(self.folder, "bin"), "line": 1})
        self.assertIn("not UTF-8 text: read it by bytes", str(ctx.exception))
        # by bytes as before
        self.assertEqual(self.call("read", {"path": path, "offset": 4, "length": 3})["content"], "two")

    def test_edit_makes_several_replacements_in_order_all_or_none(self):
        path = os.path.join(self.folder, "a.txt")
        self.call("write", {"path": path, "content": "one\ntwo\nthree\n"})
        got = self.call("edit", {"path": path, "edits": [["one", "1"], {"old": "two", "new": "2"}], "call": "e1"})
        self.assertEqual((got["path"], got["replaced"]), (path, [1, 1]))
        self.assertEqual(got["sha256"], hashlib.sha256(b"1\n2\nthree\n").hexdigest())
        # each on the text the ones before it left
        self.assertEqual(self.call("edit", {"path": path, "edits": [["1", "x"], ["x\n2", "y"]]})["replaced"], [1, 1])
        with open(path) as fh:
            self.assertEqual(fh.read(), "y\nthree\n")
        before = os.stat(path)
        # one that cannot be made: refused, saying which, and none written -- not the one before it either
        for edits, said in (([["three", "3"], ["nope", "z"]], "`old` is not in it (edit 2 of 2, after the ones before it; "
                                                              "nothing written)"),
                            ([["y", "Y"], ["e", "E"]], "`old` is in it 2 times: give more of the text around it, or "
                                                       "all: true (edit 2 of 2, after the ones before it; nothing "
                                                       "written)"),
                            ([["zzz", "z"], ["y", "Y"]], "`old` is not in it (edit 1 of 2; nothing written)")):
            with self.assertRaises(Invalid) as ctx:
                self.call("edit", {"path": path, "edits": edits})
            self.assertEqual(str(ctx.exception), f"{path}: {said}")
        with open(path) as fh:
            self.assertEqual(fh.read(), "y\nthree\n")
        self.assertEqual(os.stat(path).st_mtime_ns, before.st_mtime_ns)
        self.assertEqual(os.listdir(self.folder), ["a.txt"])            # no temporary file left
        # `all`: everywhere it is
        self.call("write", {"path": path, "content": "a a b"})
        got = self.call("edit", {"path": path, "edits": [["b", "c"], {"old": "a", "new": "d", "all": True}]})
        self.assertEqual(got["replaced"], [1, 2])
        with open(path) as fh:
            self.assertEqual(fh.read(), "d d c")
        # if_sha256: on the file as it was read
        sha = got["sha256"]
        with open(path, "a") as fh:
            fh.write("!")
        with self.assertRaises(Refused) as ctx:
            self.call("edit", {"path": path, "edits": [["c", "e"]], "if_sha256": sha})
        self.assertIn("changed since", str(ctx.exception))
        now = hashlib.sha256(b"d d c!").hexdigest()
        self.assertEqual(self.call("edit", {"path": path, "edits": [["c", "e"]], "if_sha256": now})["replaced"], [1])
        # what it takes
        for edits, said in (([], "edits: the replacements"), ("a", "edits: the replacements"),
                            ([["a"]], "edits: edit 1: [old, new]"), ([["e", "e"]], "edit 1: old and new are the same"),
                            ([["e", "f"], ["", "x"]], "edits: edit 2: old, the text to replace"),
                            ([["e", "f"], {"old": "d", "new": 3}], "edits: edit 2: new, the text"),
                            ([{"old": "d", "new": "D", "all": "yes"}], "edits: edit 1: all, true or false")):
            with self.assertRaises(Invalid) as ctx:
                self.call("edit", {"path": path, "edits": edits})
            self.assertIn(said, str(ctx.exception))
        with self.assertRaises(NotFound):
            self.call("edit", {"path": os.path.join(self.folder, "none.txt"), "edits": [["a", "b"]]})
        with open(os.path.join(self.folder, "bin"), "wb") as fh:
            fh.write(b"\xff\xfe a")
        with self.assertRaises(Invalid) as ctx:
            self.call("edit", {"path": os.path.join(self.folder, "bin"), "edits": [["a", "b"]]})
        self.assertIn("not UTF-8 text", str(ctx.exception))

    def test_a_loose_match_where_old_is_not_as_written_once_never_indentation(self):
        path = os.path.join(self.folder, "a.py")
        def put(text):
            with open(path, "wb") as fh:
                fh.write(text.encode())
        def now():
            with open(path, "rb") as fh:
                return fh.read().decode()
        # typographic quotes and dashes in the file, plain ones in `old` -- and the other way round
        put("say(\u2018hi\u2019)  # one \u2013 two\n")
        got = self.call("replace", {"path": path, "old": "say('hi')  # one - two", "new": "say('yo')"})
        self.assertEqual(got["replaced"], 1)
        self.assertIn("typographic", got["loose"])
        self.assertEqual(now(), "say('yo')\n")
        put("x = 'a'\n")
        got = self.call("edit", {"path": path, "edits": [["x", "y"], ["= \u2018a\u2019", "= 'b'"]]})
        self.assertEqual((got["replaced"], [e["edit"] for e in got["loose"]]), ([1, 1], [2]))
        self.assertEqual(now(), "y = 'b'\n")
        # spaces at a line's end and line endings: "\r\n" kept where it matched
        put("def f():  \r\n    return 1\r\nend\r\n")
        got = self.call("replace", {"path": path, "old": "def f():\n    return 1", "new": "def g():\n    return 2"})
        self.assertEqual(got["loose"], "line endings and spaces at a line's end")
        self.assertEqual(now(), "def g():\r\n    return 2\r\nend\r\n")
        # as written first: no loose match where `old` is there as given
        put("q = 'a'\nq = \u2018a\u2019\n")
        got = self.call("replace", {"path": path, "old": "q = 'a'", "new": "q = 'c'"})
        self.assertNotIn("loose", got)
        self.assertEqual(now(), "q = 'c'\nq = \u2018a\u2019\n")
        # a loose match that would hit two places: refused, nothing written; `all` takes both
        put("f(\u2018a\u2019)\nf(\u2019a\u2018)\n")
        with self.assertRaises(Invalid) as ctx:
            self.call("replace", {"path": path, "old": "f('a')", "new": "g()"})
        self.assertIn("is not as written, but leaving aside line endings, spaces at a line's end, and typographic "
                      "quotes, dashes and spaces, it is in it 2 times", str(ctx.exception))
        self.assertEqual(now(), "f(\u2018a\u2019)\nf(\u2019a\u2018)\n")
        put("f(\u2018a\u2019)\nf(\u2019a\u2018)\nz\n")
        with self.assertRaises(Invalid) as ctx:
            self.call("edit", {"path": path, "edits": [["z", "zz"], ["f('a')", "g()"]]})
        self.assertIn("leaving aside", str(ctx.exception))
        self.assertIn("in it 2 times", str(ctx.exception))
        self.assertIn("(edit 2 of 2, after the ones before it; nothing written)", str(ctx.exception))
        self.assertEqual(now(), "f(\u2018a\u2019)\nf(\u2019a\u2018)\nz\n")
        put("f(\u2018a\u2019)\nf(\u2019a\u2018)\n")
        got = self.call("replace", {"path": path, "old": "f('a')", "new": "g()", "all": True})
        self.assertEqual(got["replaced"], 2)
        self.assertEqual(now(), "g()\ng()\n")
        # indentation is never left aside: tabs for spaces, or one level for another, is no match
        put("if a:\n\treturn 1\n")
        for old in ("if a:\n    return 1", "if a:\n\t\treturn 1", "if a:\nreturn 1"):
            with self.assertRaises(Invalid) as ctx:
                self.call("replace", {"path": path, "old": old, "new": "pass"})
            self.assertIn("`old` is not in it", str(ctx.exception))
        self.assertEqual(now(), "if a:\n\treturn 1\n")

    def test_loosened_says_where_each_character_came_from(self):
        text = "a \u2019b\u2019  \r\n\tc\u2026"
        got, starts, ends = files.loosened(text, True)
        self.assertEqual(got, "a 'b'\n\tc...")
        self.assertEqual([text[s:e] for s, e in zip(starts, ends)],
                         ["a", " ", "\u2019", "b", "\u2019", "\n", "\t", "c", "\u2026", "\u2026", "\u2026"])
        self.assertEqual(files.loosened(text, False)[0], "a \u2019b\u2019\n\tc\u2026")

    def test_an_edit_is_one_change_recorded(self):
        path = os.path.join(self.folder, "a.txt")
        self.call("write", {"path": path, "content": "one\ntwo\nthree\n", "call": "w1"})
        self.call("edit", {"path": path, "edits": [["one", "ONE"], ["three", "THREE"]], "call": "e1"})
        got = self.touched()
        self.assertEqual(len(got), 2)
        how, where, detail, call = got[1]
        self.assertEqual((how, where, call), ("modified", path, "e1"))
        self.assertEqual([(h["at"], h["old"], h["new"]) for h in detail["hunks"]],   # one change, each its hunk
                         [(1, ["one"], ["ONE"]), (3, ["three"], ["THREE"])])

    def test_its_records_are_file_touched_s(self):
        path = os.path.join(self.folder, "a.txt")
        self.call("write", {"path": path, "content": "one\ntwo\nthree\n", "call": "w1"})
        self.call("read", {"path": path, "call": "r1"})
        self.call("replace", {"path": path, "old": "two", "new": "TWO", "call": "e1"})
        self.call("read", {"path": path, "offset": 4, "length": 9, "call": "r2"})
        got = self.touched()
        self.assertEqual(got[0], ("created", path, {"lines": ["one", "two", "three", ""]}, "w1"))
        self.assertEqual(got[1], ("read", path, {"lines": [[1, ["one", "two", "three", ""]]]}, "r1"))
        how, where, detail, call = got[2]
        self.assertEqual((how, where, call), ("modified", path, "e1"))
        self.assertEqual(detail["hunks"], [{"at": 2, "old": ["two"], "new": ["TWO"], "above": [[1, "one"]],
                                            "below": [[3, "three"], [4, ""]]}])
        self.assertEqual(got[3], ("read", path, {"lines": [[2, ["TWO", "three"]]]}, "r2"))   # from its line
        row = next(r for r in self.fake.rows if r["type"] == "file_touched")
        self.assertEqual(row["id"], f"file_touched:w1:created:{path}")
        self.assertEqual(row["properties"]["call_id"], "w1")
        self.assertEqual(row["properties"]["channel"], "c1")          # the calling agent's
        self.assertEqual((row["payload"]["checked"], row["payload"]["named"]), (True, True))

    def test_a_slice_and_bytes(self):
        path = os.path.join(self.folder, "b.bin")
        with open(path, "wb") as fh:
            fh.write(b"\x00\xff\x01abc")
        got = self.call("read", {"path": path})
        self.assertEqual((got["encoding"], got["content"]), ("base64", "AP8BYWJj"))
        got = self.call("read", {"path": path, "offset": 3, "length": 2})
        self.assertEqual((got["content"], got["offset"], got["length"], got["size"]), ("ab", 3, 2, 6))
        self.assertEqual(got["sha256"], hashlib.sha256(b"\x00\xff\x01abc").hexdigest())   # the whole file's
        self.call("write", {"path": path, "content": "AAEC", "encoding": "base64"})
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), b"\x00\x01\x02")
        with self.assertRaises(NotFound):
            self.call("read", {"path": os.path.join(self.folder, "none")})
        with self.assertRaises(Invalid):
            self.call("read", {"path": self.folder})

    def test_stat_of_many_paths_at_once(self):
        """`paths`: each answered in their order, as one `stat` of it would be -- one outside its folders too; one
        refused (in its folder, once that is gone) said refused in its place, the rest answered all the same."""
        self.call("write", {"path": "f.txt", "content": "f"})
        got = self.call("stat", {"paths": ["f.txt", "nothing", "/no-such-root/.git"]})["stats"]
        self.assertEqual(got[0], self.call("stat", {"path": "f.txt"}))
        self.assertEqual(got[1], {"path": os.path.join(self.folder, "nothing"), "exists": False})
        self.assertEqual(got[2], {"path": "/no-such-root/.git", "exists": False})
        gone = os.path.realpath(tempfile.mkdtemp(prefix="gx-ex-gone-"))
        fake, inst = self.make(folder=gone)
        os.rmdir(gone)
        got = self.call("stat", {"paths": ["a", self.folder]}, inst=inst, fake=fake)["stats"]
        self.assertIn("is not there", got[0]["refused"])
        self.assertEqual(got[1]["type"], "folder")
        with self.assertRaises(Invalid):
            self.call("stat", {"paths": ["a"] * 65})                     # 64 at most
        with self.assertRaises(Invalid):
            self.call("stat", {"paths": "f.txt"})
        with self.assertRaises(Invalid):
            self.call("stat", {})                                        # a path, or paths

    def test_list_stat_mkdir_move_remove(self):
        self.assertEqual(self.call("mkdir", {"path": "sub/inner"}), {"path": os.path.join(self.folder, "sub", "inner"),
                                                                     "created": True})    # relative: from its folder
        self.call("write", {"path": "sub/x.txt", "content": "x"})
        os.symlink("x.txt", os.path.join(self.folder, "sub", "l"))
        listed = self.call("list", {"path": "sub"})
        self.assertEqual([(e["name"], e["type"]) for e in listed["entries"]],
                         [("inner", "folder"), ("l", "link"), ("x.txt", "file")])
        s = self.call("stat", {"path": "sub/l"})
        self.assertEqual((s["type"], s["target"], s["points_to"], s["size"]), ("link", "x.txt", "file", 1))
        self.assertEqual(self.call("stat", {"path": "nothing"}), {"path": os.path.join(self.folder, "nothing"),
                                                                  "exists": False})
        self.call("move", {"path": "sub/x.txt", "to": "y.txt", "call": "m1"})
        self.assertTrue(os.path.isfile(os.path.join(self.folder, "y.txt")))
        self.call("write", {"path": "z.txt", "content": "z"})
        with self.assertRaises(Refused):                           # onto something: only if asked
            self.call("move", {"path": "y.txt", "to": "z.txt"})
        self.call("move", {"path": "y.txt", "to": "z.txt", "overwrite": True})
        with self.assertRaises(Invalid):                           # a folder with things in it
            self.call("remove", {"path": "sub"})
        self.call("remove", {"path": "sub", "recursive": True})
        self.call("remove", {"path": "z.txt", "call": "d1"})
        self.assertEqual(sorted(os.listdir(self.folder)), [])
        with self.assertRaises(Refused):                           # its own folder: never
            self.call("remove", {"path": self.folder, "recursive": True})
        hows = [(h, os.path.basename(p), c) for h, p, _, c in self.touched() if c in ("m1", "d1")]
        self.assertEqual(hows, [("deleted", "x.txt", "m1"), ("created", "y.txt", "m1"), ("deleted", "z.txt", "d1")])

    def test_a_path_outside_its_folders_is_reached_its_own_never_removed(self):
        """What an agent may reach is its harness's to check, not the executor's (DESIGN.md, "Step 23", 4): a path
        anywhere -- outside its folder, through a link out of it, above it -- is read, written, listed, searched and
        moved to, each recorded as any other; its own folders (its folder, those it was opened with, the temporary
        folder) are never removed or moved."""
        elsewhere = os.path.realpath(tempfile.mkdtemp(prefix="gx-ex-outside-"))
        self.addCleanup(shutil.rmtree, elsewhere, True)
        with open(os.path.join(elsewhere, "secret"), "w") as fh:
            fh.write("yes")
        os.symlink(elsewhere, os.path.join(self.folder, "out"))    # a link out
        self.assertEqual(self.call("read", {"path": os.path.join(elsewhere, "secret")})["content"], "yes")
        self.assertEqual(self.call("read", {"path": "out/secret"})["content"], "yes")
        up = os.path.relpath(os.path.join(elsewhere, "secret"), self.folder)               # ../gx-ex-outside-.../secret
        self.assertEqual(self.call("read", {"path": up})["content"], "yes")
        self.call("write", {"path": os.path.join(elsewhere, "x"), "content": "x", "call": "w1"})
        self.assertEqual([e["name"] for e in self.call("list", {"path": elsewhere})["entries"]], ["secret", "x"])
        self.assertEqual(self.call("grep", {"pattern": "yes", "path": elsewhere})["matches"][0]["text"], "yes")
        self.call("write", {"path": "a", "content": "a"})
        self.call("move", {"path": "a", "to": os.path.join(elsewhere, "a")})
        self.assertEqual(sorted(os.listdir(elsewhere)), ["a", "secret", "x"])
        self.assertIn(("created", os.path.join(elsewhere, "x"), "w1"), [(h, p, c) for h, p, _, c in self.touched()])
        for own in (self.folder, self.tmp):
            with self.assertRaises(Refused, msg=own):
                self.call("remove", {"path": own, "recursive": True})
            with self.assertRaises(Refused, msg=own):
                self.call("move", {"path": own, "to": own + "-moved"})
        fake, inst = self.make(args={"folders": [elsewhere]})     # a folder it was opened with: one of its own
        with self.assertRaises(Refused):
            self.call("remove", {"path": elsewhere, "recursive": True}, inst=inst, fake=fake)
        self.assertTrue(os.path.isdir(elsewhere))

    def test_its_folder_from_its_user_s_home_and_made_as_it_is_opened(self):
        home = os.path.realpath(tempfile.mkdtemp(prefix="gx-ex-home-"))
        self.addCleanup(shutil.rmtree, home, True)
        work = os.path.join(home, "work")
        with mock.patch.dict(os.environ, {"HOME": home}):
            fake, inst = self.make(folder="~/work")                # (another machine's folder, as the user gave it)
            self.assertEqual(inst.folder, "~/work")
            self.assertTrue(os.path.isdir(work))                   # made as it was opened
            self.assertEqual(self.call("stat", {"path": "."}, inst=inst, fake=fake)["path"], work)
            self.assertEqual(self.call("write", {"path": "a.txt", "content": "a"}, inst=inst, fake=fake)["path"],
                             os.path.join(work, "a.txt"))
            self.assertEqual([e["name"] for e in self.call("list", {}, inst=inst, fake=fake)["entries"]], ["a.txt"])
            shutil.rmtree(work)                                    # gone since: a path in it refused, saying so
            with self.assertRaisesRegex(Refused, "its own, .*work, is not there"):
                self.call("read", {"path": "a.txt"}, inst=inst, fake=fake)

    def test_the_edit_guard_is_asked_before_a_write(self):
        path = os.path.join(self.folder, "held.txt")
        with mock.patch.object(records, "guard", lambda here, p, caller: f"{p}: open in a live document"):
            with self.assertRaises(Refused) as ctx:
                self.call("write", {"path": path, "content": "x"})
        self.assertIn("live document", str(ctx.exception))
        self.assertFalse(os.path.exists(path))
        self.assertIsNone(records.guard(None, path, None))         # (no platform, no caller: none refused)

    def test_the_platform_s_edit_guard_refuses_a_write_saying_why(self):
        self.fake, self.inst = self.make()
        path = os.path.join(self.folder, "paper.tex")
        self.fake.guarded[path] = "LaTeX has paper.tex open: edit it there"
        with self.assertRaises(Refused) as ctx:
            self.call("write", {"path": path, "content": "x"})
        self.assertIn("LaTeX has paper.tex open", str(ctx.exception))
        self.assertFalse(os.path.exists(path))
        self.assertIn("edits.check", [c for c, _ in self.fake.calls])
        self.call("write", {"path": os.path.join(self.folder, "free.tex"), "content": "x"})   # (another: let be)

    def test_the_edit_guard_holds_a_write_outside_its_folders_too(self):
        """The edit guard is asked wherever the path leads (Review, Hands off: a file open in an editor app) -- a write,
        a replacement, a removal or a move outside the executor's folders held as one in them is."""
        elsewhere = os.path.realpath(tempfile.mkdtemp(prefix="gx-ex-held-"))
        self.addCleanup(shutil.rmtree, elsewhere, True)
        held = os.path.join(elsewhere, "paper.tex")
        with open(held, "w") as fh:
            fh.write("v1")
        self.fake, self.inst = self.make()
        self.fake.guarded[held] = "LaTeX has paper.tex open in Hands off: leave it to the user"
        for tool, args in (("write", {"path": held, "content": "x"}),
                           ("replace", {"path": held, "old": "v1", "new": "v2"}),
                           ("remove", {"path": held}),
                           ("move", {"path": held, "to": os.path.join(elsewhere, "moved.tex")})):
            with self.assertRaises(Refused, msg=tool) as ctx:
                self.call(tool, args)
            self.assertIn("Hands off", str(ctx.exception))
        with open(held) as fh:
            self.assertEqual(fh.read(), "v1")
        self.assertEqual(sorted(os.listdir(elsewhere)), ["paper.tex"])
        self.call("write", {"path": os.path.join(elsewhere, "free.tex"), "content": "x"})   # (another: let be)

    def test_port_is_not_yet_and_a_command_needs_its_supervisor(self):
        with self.assertRaises(Refused) as ctx:
            self.call("port", {"port": 8000})
        self.assertIn("not yet", str(ctx.exception))
        with self.assertRaises(Refused):
            self.call("run", {"command": "true"})


class FoundTest(Case):
    def test_it_is_found_as_an_executor_of_protocol_1_10(self):
        m = manifest()
        self.assertTrue(m.executor)
        self.assertEqual(m.lighthouse, "1.10")                         # (1.6's [executor]; 1.10's [[messages]])
        self.assertTrue(m.capabilities.processes and m.capabilities.context)
        self.assertTrue(m.may_insert("file_touched"))
        self.assertFalse(os.path.exists(os.path.join(FOLDER, "app.pending.toml")))
        shipped = os.path.join(ROOT, "apps")                     # among the apps Lighthouse ships: found on every home
        self.assertIn("executor", [n for n in os.listdir(shipped)
                                   if os.path.isfile(os.path.join(shipped, n, "app.toml"))])


class SearchTest(Case):
    def setUp(self):
        super().setUp()
        self.fake, self.inst = self.make()
        for rel, text in (("a.py", "def alpha():\n    return 1\n"), ("src/b.py", "ALPHA = 2\nbeta = 3\n"),
                          ("src/c.txt", "alpha in text\n"), (".hidden/d.py", "alpha hidden\n"),
                          ("src/bin.dat", "alpha\x00binary")):
            path = os.path.join(self.folder, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                fh.write(text)
        os.utime(os.path.join(self.folder, "a.py"), (1, 1))        # the oldest

    def check_search(self):
        f = self.folder
        got = self.call("grep", {"pattern": "alpha", "call": "g1"})
        self.assertEqual(sorted((os.path.relpath(m["path"], f), m["line"], m["text"]) for m in got["matches"]),
                         [("a.py", 1, "def alpha():"), ("src/c.txt", 1, "alpha in text")])
        got = self.call("grep", {"pattern": "alpha", "ignore_case": True, "glob": "*.py"})
        self.assertEqual(sorted(os.path.relpath(m["path"], f) for m in got["matches"]), ["a.py", "src/b.py"])
        got = self.call("grep", {"pattern": "a", "files": True, "max": 2})
        self.assertEqual((len(got["files"]), got["cut"]), (2, 1))
        hits = [(h, os.path.relpath(p, f), d) for h, p, d, c in self.touched() if c == "g1"]
        self.assertEqual(sorted(hits), [("hit", "a.py", {"hits": [[1, "def alpha():"]]}),
                                        ("hit", "src/c.txt", {"hits": [[1, "alpha in text"]]})])
        got = self.call("glob", {"pattern": "**/*.py"})
        self.assertEqual([os.path.relpath(p, f) for p in got["files"]], ["src/b.py", "a.py"])   # newest first
        got = self.call("glob", {"pattern": "src/*"})
        self.assertEqual(sorted(os.path.relpath(p, f) for p in got["files"]),
                         ["src/b.py", "src/bin.dat", "src/c.txt"])
        with self.assertRaises(Invalid):
            self.call("grep", {"pattern": ""})
        self.check_search_options()

    def check_search_options(self):
        f = self.folder
        rel = lambda got: [(os.path.relpath(m["path"], f), m["line"], m["text"], m.get("before"), m.get("after"))
                           for m in got["matches"]]
        with open(os.path.join(f, "src", "e.py"), "w") as fh:
            fh.write("one\ntwo alpha\nthree\nfour\nfive alpha\nsix\n")
        # lines around each match: `context` both, `before` and `after` each
        got = self.call("grep", {"pattern": "alpha", "path": "src/e.py", "context": 1})
        self.assertEqual(rel(got), [("src/e.py", 2, "two alpha", ["one"], ["three"]),
                                    ("src/e.py", 5, "five alpha", ["four"], ["six"])])
        got = self.call("grep", {"pattern": "alpha", "path": "src/e.py", "before": 2, "after": 0})
        self.assertEqual(rel(got)[0], ("src/e.py", 2, "two alpha", ["one"], None))
        self.assertEqual(rel(got)[1][3], ["three", "four"])
        # how many matching lines each file has, in path order
        got = self.call("grep", {"pattern": "alpha", "count": True, "ignore_case": True})
        self.assertEqual([(os.path.relpath(c["path"], f), c["count"]) for c in got["counts"]],
                         [("a.py", 1), ("src/b.py", 1), ("src/c.txt", 1), ("src/e.py", 2)])
        # a kind of file; hidden files searched too (never .git)
        os.makedirs(os.path.join(f, ".git"), exist_ok=True)
        with open(os.path.join(f, ".git", "x.py"), "w") as fh:
            fh.write("alpha in git\n")
        got = self.call("grep", {"pattern": "alpha", "type": "python", "files": True})
        self.assertEqual([os.path.relpath(p, f) for p in got["files"]], ["a.py", "src/e.py"])
        got = self.call("grep", {"pattern": "alpha", "type": "py", "hidden": True, "files": True})
        self.assertEqual([os.path.relpath(p, f) for p in got["files"]], [".hidden/d.py", "a.py", "src/e.py"])
        got = self.call("grep", {"pattern": "alpha", "type": "py", "glob": "src/**", "files": True})
        self.assertEqual([os.path.relpath(p, f) for p in got["files"]], ["src/e.py"])
        # paging: skip the first, then at most max
        got = self.call("grep", {"pattern": "alpha", "path": "src", "skip": 1, "max": 1})
        self.assertEqual((rel(got), got["cut"]), ([("src/e.py", 2, "two alpha", None, None)], 1))
        # a match across lines
        got = self.call("grep", {"pattern": "two alpha\nthree", "path": "src/e.py", "multiline": True, "after": 1})
        self.assertEqual(rel(got), [("src/e.py", 2, "two alpha\nthree", None, ["four"])])
        for args, said in (({"files": True, "count": True}, "not both"), ({"type": "cobol"}, "type: one of"),
                           ({"pattern": "a\nb"}, "give multiline: true"), ({"pattern": "a\\nb"}, "give multiline"),
                           ({"context": -1}, "context: how many lines"), ({"skip": "a"}, "skip:")):
            with self.assertRaises(Invalid) as ctx:
                self.call("grep", {"pattern": "a", **args})
            self.assertIn(said, str(ctx.exception))

    def test_python_s(self):
        with mock.patch.object(search, "RG", None):
            self.check_search()
            with self.assertRaises(Invalid):
                self.call("grep", {"pattern": "("})

    @unittest.skipUnless(shutil.which("rg"), "no ripgrep here")
    def test_ripgrep_s_the_same(self):
        with mock.patch.object(search, "RG", shutil.which("rg")):
            self.check_search()

    def test_a_pattern_s_parts(self):
        t = search.translate
        self.assertTrue(t("**/*.py").match("a.py") and t("**/*.py").match("x/y/a.py"))
        self.assertFalse(t("*.py").match("x/a.py"))
        self.assertTrue(t("src/[ab].p?").match("src/a.py") and not t("src/[!ab].py").match("src/a.py"))


class ShellsTest(unittest.TestCase):
    """A command's login shell taken once (executor/shells.py): what a command gets is what `bash -lc` gives it."""

    PROFILE = "\n".join([
        'export FROM_PROFILE="a b"', "PLAIN_VAR='not exported'", 'export PATH="/opt/from-profile:$PATH"', "unset GONE",
        'greet() { echo "hi $1"; }', "export -f greet", "shopt -s expand_aliases", "alias ll='echo listed'",
        "set -o noclobber", "umask 027", "trap 'true' USR1", "MULTI=$'line one\\nline two'", "export WHERE=$PWD", ""])
    PROBES = ["env | LC_ALL=C sort", "alias -p", "declare -f", "declare -F", 'echo "$PATH"', "pwd", 'echo "$PLAIN_VAR"',
              "ll", "greet you", "bash -c 'greet child'", "umask", "shopt -p", "set +o", "trap -p", 'echo "$MULTI"',
              'echo "${GONE-unset}"', "cd / && pwd", 'bash -c \'echo "child BASH_ENV: ${BASH_ENV-unset}"\'',
              'echo "BASH_ENV: ${BASH_ENV-unset}"', "shopt -q login_shell && echo login", "echo $-", "nosuch_command",
              "ulimit -a", "echo $SHLVL", "exit 3"]

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-shells-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.cwd = os.path.join(self.tmp, "work")
        os.makedirs(self.home)
        os.makedirs(self.cwd)
        self.env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": self.home, "LANG": "C",
                    "USER": os.environ.get("USER", "u"), "GONE": "x", "KEPT": "y"}
        self.said = []
        self.shells = shells.Snapshots(shutil.which("bash") or "/bin/bash", say=self.said.append)
        self.addCleanup(self.shells.close)
        self.profile(self.PROFILE)

    def profile(self, text):
        path = os.path.join(self.home, ".bash_profile")
        with open(path, "w") as fh:
            fh.write(text)
        later = time.time() + len(self.said) + self.shells.taken + 10    # (its time a new one, whatever the clock says)
        os.utime(path, (later, later))

    def both(self, command, cwd=None):
        """`command` run as today (`bash -lc`) and as a snapshot runs it -> ((stdout, stderr, code), the same)."""
        cwd = cwd or self.cwd
        argv, env = self.shells.argv(command, self.env, cwd)
        today = subprocess.run([self.shells.bash, "-lc", command], env=self.env, cwd=cwd, capture_output=True)
        now = subprocess.run(argv, env=env, cwd=cwd, capture_output=True)
        return argv, (today.stdout, today.stderr, today.returncode), (now.stdout, now.stderr, now.returncode)

    def test_a_command_gets_exactly_what_bash_lc_gives_it(self):
        for command in self.PROBES:
            argv, today, now = self.both(command)
            self.assertEqual(argv[1], "--noprofile", self.said)               # (the snapshot used)
            self.assertEqual(now, today, command)
        self.assertEqual(self.shells.taken, 1)
        self.assertEqual(self.said, [])
        # in another folder: a snapshot of its own (its profile may read it), the same as bash -lc's there
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        argv, today, now = self.both("echo $WHERE; pwd", cwd=other)
        self.assertEqual(now, today)
        self.assertEqual(today[0].decode().split("\n")[0], other)
        self.assertEqual(self.shells.taken, 2)

    def test_taken_again_once_its_profile_changes(self):
        self.both("true")
        self.profile(self.PROFILE + "export LATER=new\n")
        argv, today, now = self.both('echo "$LATER"')
        self.assertEqual((now, now[0]), (today, b"new\n"))
        self.assertEqual(self.shells.taken, 2)
        self.both("true")
        self.assertEqual(self.shells.taken, 2)                               # (unchanged since: kept)
        with mock.patch.object(shells, "FRESH", 0.0):                         # (and taken again once stale)
            self.both("true")
        self.assertEqual(self.shells.taken, 3)

    def test_bash_lc_where_a_snapshot_cannot_be_the_same_said_once(self):
        for profile, why in (("echo hello from the profile\n", "prints something"),
                             ("echo oops >&2\n", "writes to stderr"),
                             ("cd /\n", "moves to another folder"),
                             ("ulimit -S -n 256\n", "has another limits than its login shell")):
            self.said.clear()
            self.profile(self.PROFILE + profile)
            for _ in range(2):
                argv, today, now = self.both("echo $FROM_PROFILE; pwd")
                self.assertEqual(argv[:2], [self.shells.bash, "-lc"], profile)
                self.assertEqual(now, today)
            self.assertEqual(len(self.said), 1, self.said)
            self.assertIn(why, self.said[0])
            self.assertTrue(self.said[0].startswith("commands run with bash -lc, not a snapshot of it: "))

    def test_commands_at_once_take_it_once(self):
        got = []
        threads = [threading.Thread(target=lambda: got.append(self.shells.snapshot(self.env, self.cwd)))
                   for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(set(got)), 1)
        self.assertIsNotNone(got[0])
        self.assertEqual(self.shells.taken, 1)
        self.shells.close()
        self.assertFalse(os.path.exists(self.shells.folder))


class TextTest(unittest.TestCase):
    def test_a_command_s_environment_is_the_backend_s_less_its_own(self):
        import lighthouse_app
        sdk = os.path.dirname(os.path.dirname(os.path.abspath(lighthouse_app.__file__)))
        env = commands.base_environment({"PATH": "/bin", "LIGHTHOUSE_SUPERVISOR": "s", "LIGHTHOUSE_SUPERVISOR_TOKEN": "t",
                                         "LIGHTHOUSE_SUPERVISOR_PID": "1", "PYTHONUNBUFFERED": "1",
                                         "PYTHONPATH": os.pathsep.join([sdk, "/mine"]), "HOME": "/h", "USER": "u",
                                         "LOGNAME": "u", "SHELL": "/bin/sh"})
        self.assertEqual(env, {"PATH": "/bin", "PYTHONPATH": "/mine", "HOME": "/h", "USER": "u", "LOGNAME": "u",
                               "SHELL": "/bin/sh"})

    def test_who_runs_it_where_the_backend_s_environment_has_none(self):
        import pwd
        me = pwd.getpwuid(os.getuid())                              # (a backend on another machine: no HOME given)
        env = commands.base_environment({"PATH": "/bin", "LIGHTHOUSE_APP": "executor"})
        self.assertEqual(env, {"PATH": "/bin", "HOME": me.pw_dir, "USER": me.pw_name, "LOGNAME": me.pw_name,
                               "SHELL": me.pw_shell})

    def test_a_character_cut_at_the_end_is_held_for_the_next_read(self):
        data = "é€".encode()                                        # 2 bytes, then 3
        self.assertEqual(commands.text_of(data[:4], False), ("é", 2))
        self.assertEqual(commands.text_of(data, False), ("é€", 5))
        self.assertEqual(commands.text_of(data[:4], True)[1], 4)   # its end: as it is


@unittest.skipUnless(sys.platform != "win32", "the supervisor is POSIX's")
class CommandsTest(Case):
    """Against a real supervisor on a scratch home, the executor's backend its client (a process started with
    `client: true` lends its token, as the platform's start of the backend will give it one)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="gx-ex-")
        cls.home = os.path.join(cls.tmp, "h")
        os.makedirs(cls.home)
        cls.proc = sv.start(cls.home, watch_stdin=True, env=dict(os.environ))
        cls.owner = sv.connect(cls.home)
        said = ("import os, time\nprint(os.environ['LIGHTHOUSE_SUPERVISOR'], os.environ['LIGHTHOUSE_SUPERVISOR_TOKEN'], "
                "flush=True)\ntime.sleep(3600)")
        cls.owner.start({"name": "executor-backend", "argv": [sys.executable, "-c", said], "env": {},
                         "cwd": cls.home, "client": True, "output": "ring"})
        data, end = b"", 0
        deadline = time.time() + WAIT
        while b"\n" not in data and time.time() < deadline:
            got, _, end, _, _ = cls.owner.output("executor-backend", end, wait=1.0)
            data += got
        sock, token = data.decode().split()
        cls.supervisor = staticmethod(lambda: sv.Client(sock, token))
        cls.environment = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": cls.home, "LANG": "C"}

    @classmethod
    def tearDownClass(cls):
        try:
            cls.owner.shutdown()
        except sv.Refused:
            pass
        cls.owner.close()
        cls.proc.stdin.close()
        cls.proc.wait(10)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        super().setUp()
        self.fake, self.inst = self.make()

    def mine(self):
        """The supervisor's processes the backend started (its client's), by name."""
        return {p["name"]: p for p in self.owner.list() if p["owner"] == "executor-backend"}

    def until_ended(self, cid, fake=None, inst=None, caller="c1"):
        out, at = "", 0
        deadline = time.time() + WAIT
        while time.time() < deadline:
            got = self.call("output", {"id": cid, "after": at, "wait": 1.0}, fake=fake, inst=inst, caller=caller)
            out, at = out + got["output"], got["next"]
            if "code" in got:
                return out, got["code"]
        self.fail(f"{cid} did not end")

    def test_a_command_runs_with_its_login_shell_taken_once_as_bash_lc_would(self):
        home = os.path.realpath(tempfile.mkdtemp(prefix="gx-ex-home-"))
        self.addCleanup(shutil.rmtree, home, True)
        with open(os.path.join(home, ".bash_profile"), "w") as fh:
            fh.write(ShellsTest.PROFILE)
        self.environment = {**self.environment, "HOME": home}
        fake, inst = self.make()
        command = 'echo "$FROM_PROFILE"; ll; greet you; umask; pwd'
        today = subprocess.run(["bash", "-lc", command], env=self.environment, cwd=self.folder, capture_output=True,
                               text=True)
        for _ in range(2):
            got = self.call("run", {"command": command}, fake=fake, inst=inst)
            self.assertEqual((got["output"], got["code"]), (today.stdout + today.stderr, today.returncode))

    def test_a_commands_folder_is_where_pwd_runs_when_no_cwd_is_given(self):
        """(1.28) The commands' folder picked on another machine is the executor's folder there: opened at it, a command
        given no cwd runs in exactly that folder -- distinct from the machine's home (the supervisor's) and from the
        agent's own local folder, which the executor never sees."""
        chosen = os.path.realpath(os.path.join(self.folder, "work", "proj", "build"))
        os.makedirs(chosen)
        local = os.path.realpath(tempfile.mkdtemp(prefix="gx-ex-local-"))
        self.addCleanup(shutil.rmtree, local, True)
        fake, inst = self.make(folder=chosen)
        got = self.call("run", {"command": "pwd"}, fake=fake, inst=inst)
        self.assertEqual((got["output"].strip(), got["code"]), (chosen, 0))
        self.assertNotEqual(chosen, os.path.realpath(self.home))   # the machine's home
        self.assertNotEqual(chosen, local)                         # the agent's own folder here

    def test_a_command_in_a_terminal_of_its_own(self):
        got = self.call("run", {"command": "test -t 0 && test -t 1 && echo terminal; stty size", "tty": True,
                                "cols": 100, "rows": 30})
        self.assertEqual(got["code"], 0)
        self.assertEqual(got["output"].replace("\r\n", "\n"), "terminal\n30 100\n")
        got = self.call("run", {"command": "test -t 1 && echo terminal || echo pipes"})
        self.assertEqual(got["output"], "pipes\n")                         # (without tty: pipes, as before)
        # its keys: a line typed (Enter is "\r"), then its end of input, Ctrl-D
        started = self.call("run", {"command": "read -p 'name? ' n; echo \"hi $n\"; cat", "tty": True,
                                    "background": True})
        shown, at = "", 0

        def until(text):                                   # (typed before it asks, a terminal echoes it first)
            nonlocal shown, at
            deadline = time.time() + WAIT
            while text not in shown and time.time() < deadline:
                got = self.call("output", {"id": started["id"], "after": at, "wait": 1.0})
                shown, at = shown + got["output"], got["next"]
            self.assertIn(text, shown)
        until("name? ")
        self.call("input", {"id": started["id"], "text": "bob\r"})
        until("hi bob")
        self.call("input", {"id": started["id"], "text": "more\r"})
        until("more\r\nmore")
        self.call("input", {"id": started["id"], "text": "\u0004"})            # (Ctrl-D: cat's input over)
        out, code = self.until_ended(started["id"])
        self.assertEqual(code, 0)
        self.assertTrue(out.replace("\r\n", "\n").startswith("name? bob\nhi bob\nmore\nmore\n"), repr(out))
        with self.assertRaises(Invalid) as ctx:                             # (a terminal's input is never closed)
            started = self.call("run", {"command": "cat", "tty": True, "background": True})
            self.call("input", {"id": started["id"], "end": True})
        self.assertIn("Ctrl-D", str(ctx.exception))
        self.call("stop", {"id": started["id"]})
        for args, said in (({"cols": 80}, "with tty: true"), ({"tty": True, "rows": 0}, "rows: the terminal's"),
                           ({"tty": True, "cols": "wide"}, "cols: the terminal's")):
            with self.assertRaises(Invalid) as ctx:
                self.call("run", {"command": "true", **args})
            self.assertIn(said, str(ctx.exception))

    def test_a_command_waited_for(self):
        line = "echo hi; echo err >&2; pwd; exit 3"
        got = self.call("run", {"command": line, "call": "x1"})
        self.assertEqual((got["output"], got["code"]), (f"hi\nerr\n{self.folder}\n", 3))
        self.assertNotIn(got["id"], self.mine())                   # answered whole: forgotten
        ran = self.ran()[-1]
        self.assertEqual((ran["id"], ran["code"], ran["command"], ran["background"]), (got["id"], 3, line, False))
        row = [r for r in self.fake.rows if r["type"] == "executor.ran"][-1]
        self.assertEqual((row["properties"]["channel"], row["properties"]["call"]), ("c1", "x1"))
        self.assertEqual(self.touched(), [])                       # a command's files: not recorded here
        env = self.call("run", {"command": "echo $LIGHTHOUSE_SUPERVISOR_TOKEN-$MINE-${HOME}", "env": {"MINE": "m"}})
        self.assertEqual(env["output"], f"-m-{self.home}\n")      # the supervisor's word to the backend: not passed on
        self.assertEqual(self.call("run", {"command": "pwd", "cwd": "/"})["output"], "/\n")   # anywhere: its harness's

    def test_a_call_asked_again_answers_the_command_it_started(self):
        # (a translation's call cut off with its machine's link, the command running on there: asked again)
        line = "echo once >> ran.txt; sleep 1; echo done"
        first = self.call("run", {"command": line, "timeout": 0.2, "call": "toolu_a"})
        self.assertTrue(first["running"])
        again = self.call("run", {"command": line, "timeout": 20, "call": "toolu_a"})
        self.assertEqual((again["id"], again["output"], again["code"]), (first["id"], "done\n", 0))
        third = self.call("run", {"command": line, "timeout": 20, "call": "toolu_a"})     # (its answer, kept)
        self.assertEqual(third, again)
        with open(os.path.join(self.folder, "ran.txt")) as fh:
            self.assertEqual(fh.read(), "once\n")                     # started once
        self.assertEqual(len([r for r in self.ran() if r["id"] == first["id"]]), 1)
        other = self.call("run", {"command": line, "timeout": 20, "call": "toolu_b"})    # another call: run again
        self.assertNotEqual(other["id"], first["id"])
        self.assertNotEqual(self.call("run", {"command": "true", "call": "toolu_a"})["id"], first["id"])  # another
        fake2, inst2 = self.make()                                     # another instance: its own calls
        self.assertNotEqual(self.call("run", {"command": "true", "call": "toolu_a"}, fake=fake2, inst=inst2)["id"],
                            first["id"])

    def test_one_that_runs_past_its_timeout_runs_on_and_is_stopped_with_its_group(self):
        got = self.call("run", {"command": "sleep 30 & echo $!; wait", "timeout": 0.5})
        self.assertTrue(got["running"])
        child = int(got["output"].strip())
        self.assertIn(got["id"], self.mine())
        stopped = self.call("stop", {"id": got["id"]})
        self.assertIsNotNone(stopped["code"])
        deadline = time.time() + WAIT
        while time.time() < deadline:                              # its group stopped: the child too
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            os.kill(child, signal.SIGKILL)
            self.fail("its child ran on")
        self.assertEqual(self.ran()[-1]["code"], stopped["code"])

    def test_in_the_background_its_output_read_back_and_its_input_written(self):
        got = self.call("run", {"command": "for i in 1 2 3; do echo $i; sleep 0.2; done", "background": True})
        self.assertEqual((got["output"], got["next"], got["running"]), ("", 0, True))
        self.assertEqual(self.until_ended(got["id"]), ("1\n2\n3\n", 0))
        self.assertEqual(self.call("output", {"id": got["id"], "after": 2})["output"], "2\n3\n")   # from any point
        self.assertEqual(len([r for r in self.ran() if r["id"] == got["id"]]), 1)            # recorded once
        reader = self.call("run", {"command": "read x; echo got:$x", "background": True})
        self.call("input", {"id": reader["id"], "text": "hello\n"})
        self.assertEqual(self.until_ended(reader["id"]), ("got:hello\n", 0))
        with self.assertRaises(NotFound):
            self.call("output", {"id": "executor-nope"})

    def test_a_background_command_s_end_is_told_its_agent_as_it_comes(self):
        got = self.call("run", {"command": "sleep 0.3; exit 2", "background": True, "call": "b1"})
        deadline = time.time() + WAIT
        while time.time() < deadline and not [r for r in self.fake.rows if r["type"] == "context_stream"]:
            time.sleep(0.05)                                       # (none reads its output: its watch tells)
        note = [r for r in self.fake.rows if r["type"] == "context_stream"]
        self.assertEqual(len(note), 1)
        self.assertEqual(note[0]["properties"]["channel"], "c1")
        said = note[0]["payload"]["text"]
        self.assertTrue(said.startswith(records.FROM + 'Background command "sleep 0.3; exit 2" failed (exit code 2'))
        asked = manifest().asked                                   # as Chat shows it: the executor's, its words
        self.assertIn(asked.when, said)
        shown = re.match(asked.pattern, said)
        self.assertEqual(shown.group(2), "background command")
        self.assertTrue(shown.group(1).startswith('Background command "sleep 0.3; exit 2" failed'))
        what = note[0]["payload"]["said"]                          # (1.10) what it is, as data: one of its [[messages]]
        self.assertEqual(what["kind"], "command_ended")
        self.assertIn(what["kind"], [m.kind for m in manifest().messages])
        self.assertEqual({k: what["fields"][k] for k in ("command", "how", "code", "id")},
                         {"command": "sleep 0.3; exit 2", "how": "Failed", "code": 2, "id": got["id"]})
        self.assertTrue(what["fields"]["result"].startswith("exit 2 after "))
        self.assertEqual([r["code"] for r in self.ran() if r["id"] == got["id"]], [2])     # recorded once
        self.call("run", {"command": "true"})                    # (a command waited for: told nothing)
        self.assertEqual(len([r for r in self.fake.rows if r["type"] == "context_stream"]), 1)

    def test_a_command_its_caller_follows_is_recorded_its_agent_told_nothing(self):
        got = self.call("run", {"command": "sleep 0.2; echo x", "background": True, "followed": True, "call": "p1"})
        self.assertEqual(self.until_ended(got["id"]), ("x\n", 0))         # (read to its end, as Codex's reads it)
        deadline = time.time() + 1.0
        while time.time() < deadline and not [r for r in self.ran() if r["id"] == got["id"]]:
            time.sleep(0.05)
        self.assertEqual([r["code"] for r in self.ran() if r["id"] == got["id"]], [0])     # recorded
        time.sleep(0.3)                                            # (its watch has seen it end too)
        self.assertEqual([r for r in self.fake.rows if r["type"] == "context_stream"], [])

    def test_a_closed_agent_s_commands_stopped_alone_and_it_told_nothing(self):
        """`stop_agent`, the platform's as an agent is closed: every command of that agent still running stopped, its
        end recorded and no note of it to the agent (which would wake it); another agent's, in the executor they share,
        left running -- and an agent may name only itself."""
        self.fake.attach(self.inst, "c2")
        mine = self.call("run", {"command": "sleep 30", "background": True, "call": "s1"})
        done = self.call("run", {"command": "true"})
        theirs = self.call("run", {"command": "sleep 30", "background": True, "call": "s2"}, caller="c2")
        self.addCleanup(lambda: self.fake.tool(self.inst, "stop", {"id": theirs["id"]}, "c2"))
        with self.assertRaises(Refused):
            self.call("stop_agent", {"agents": ["c2"]}, caller="c1")
        got = self.call("stop_agent", {"agents": ["c1"]}, caller=None)
        self.assertEqual([s["id"] for s in got["stopped"]], [mine["id"]])
        self.assertIsNotNone(got["stopped"][0]["code"])
        self.assertNotIn(done["id"], [s["id"] for s in got["stopped"]])
        self.assertEqual(self.mine()[theirs["id"]]["state"], "running")
        self.assertEqual([r["id"] for r in self.ran() if r["id"] == mine["id"]], [mine["id"]])   # recorded
        time.sleep(0.5)                                            # (its watch has seen it end too)
        self.assertEqual([r for r in self.fake.rows if r["type"] == "context_stream"], [])
        self.assertEqual(self.call("stop_agent", {"agents": ["c1"]}, caller=None), {"stopped": []})

    def test_an_agent_stops_and_writes_to_its_own_commands_alone(self):
        """`stop` and `input` asked by an agent: only a command its own channel started -- another agent's, in the
        executor they share, refused as no command is (its words the same), and left running; asked by no agent (the
        user's panel, the platform), any of the instance's."""
        self.fake.attach(self.inst, "c2")
        theirs = self.call("run", {"command": "cat", "background": True, "call": "t1"}, caller="c2")
        self.addCleanup(lambda: self.fake.tool(self.inst, "stop", {"id": theirs["id"]}, None))
        for tool, args in (("stop", {"id": theirs["id"]}), ("input", {"id": theirs["id"], "text": "x\n"}),
                           ("output", {"id": theirs["id"]})):   # (exec identity: its output, which may print its
            #                                                      environment -- its agent's run token -- another's not)
            with self.assertRaises(NotFound) as refused:
                self.call(tool, args, caller="c1")
            self.assertEqual(str(refused.exception), f"{theirs['id']}: no command of this executor's")
        self.assertEqual(self.mine()[theirs["id"]]["state"], "running")
        with self.assertRaises(NotFound) as none:                            # (the words of an id of none)
            self.call("stop", {"id": "executor-000000000000"}, caller="c1")
        self.assertEqual(str(none.exception).split(":")[1:], str(refused.exception).split(":")[1:])
        self.assertEqual(self.call("input", {"id": theirs["id"], "text": "hi\n", "end": True}, caller="c2"),
                         {"id": theirs["id"]})                               # its own agent's: written, its input closed
        self.assertEqual(self.until_ended(theirs["id"], caller="c2"), ("hi\n", 0))
        mine = self.call("run", {"command": "sleep 30", "background": True, "call": "s1"})
        self.assertIsNotNone(self.call("stop", {"id": mine["id"]})["code"])  # its own: stopped
        other = self.call("run", {"command": "sleep 30", "background": True, "call": "t2"}, caller="c2")
        self.assertIsNotNone(self.call("stop", {"id": other["id"]}, caller=None)["code"])   # the user's: any

    def test_running_lists_the_asking_agent_s_own_commands_alone(self):
        """`running` (the platform's lighthouse_running and lighthouse_kill, and a program's end): the commands the agent
        asking started that still run, the oldest first, each with the call that started it -- another agent's, in the
        executor they share, never listed; the platform's call names the agents, and an agent may name only itself."""
        self.fake.attach(self.inst, "c2")
        first = self.call("run", {"command": "sleep 30", "background": True, "call": "s1"})
        second = self.call("run", {"command": "exec sleep 30", "shown": "Wait", "background": True, "call": "s2"})
        theirs = self.call("run", {"command": "sleep 30", "background": True, "call": "t1"}, caller="c2")
        done = self.call("run", {"command": "true", "call": "s3"})
        for got, who in ((first, "c1"), (second, "c1"), (theirs, "c2")):
            self.addCleanup(lambda i=got["id"], w=who: self.fake.tool(self.inst, "stop", {"id": i}, w))
        listed = self.call("running", {})["commands"]
        self.assertEqual([(c["id"], c["call"], c["command"]) for c in listed],
                         [(first["id"], "s1", "sleep 30"), (second["id"], "s2", "Wait")])
        self.assertTrue(all(c["background"] and c["cwd"] == self.folder for c in listed))
        self.assertTrue(0 <= listed[0]["seconds"] < WAIT and listed[0]["started"] <= listed[1]["started"])
        self.assertNotIn(done["id"], [c["id"] for c in listed])               # (ended: not running)
        self.assertEqual([c["id"] for c in self.call("running", {}, caller="c2")["commands"]], [theirs["id"]])
        with self.assertRaises(Refused):
            self.call("running", {"agents": ["c2"]}, caller="c1")
        with self.assertRaises(Invalid):
            self.call("running", {}, caller=None)                             # (the platform names whose)
        both = self.call("running", {"agents": ["c1", "c2"]}, caller=None)["commands"]
        self.assertEqual({c["id"] for c in both}, {first["id"], second["id"], theirs["id"]})
        self.call("stop", {"id": first["id"]})
        self.assertEqual([c["id"] for c in self.call("running", {})["commands"]], [second["id"]])

    def test_its_output_after_the_backend_restarts(self):
        got = self.call("run", {"command": "echo one; sleep 1; echo two", "background": True})
        self.fake.close()                                          # the backend gone; the command runs on
        fake = FakeLighthouse(self.backend(), manifest=manifest())
        self.addCleanup(fake.close)
        inst = fake.platform.open(self.folder, None, None, instance_id=self.inst.id)   # the same instance, again
        fake.attach(inst, "c1")
        self.assertEqual(self.until_ended(got["id"], fake=fake, inst=inst), ("one\ntwo\n", 0))
        other, elsewhere = self.make()                             # another instance's: not this one's to read
        with self.assertRaises(NotFound):
            self.call("output", {"id": got["id"]}, fake=other, inst=elsewhere)


if __name__ == "__main__":
    unittest.main()
