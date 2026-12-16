"""A start box's Browse… on a machine (DESIGN.md, step 35; the machines service's `listing`, listdir.py): the folders in a
folder, folders only, hidden ones left out, `more` past LIMIT; This Mac listed in process, another machine by a program
its supervisor runs once there (the same text, run as it is), nothing placed or kept; not listed, its link down, not a
folder -- each said as its own kind."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from galaxia.core.machines import listdir, service, store  # noqa: E402
from galaxia.utils import rpc  # noqa: E402


def _tree(root):
    for d in ("beta", "alpha", ".hidden", "gamma"):
        os.makedirs(os.path.join(root, d))
    with open(os.path.join(root, "note.txt"), "w", encoding="utf-8") as fh:
        fh.write("x")
    return root


class ListDirTest(unittest.TestCase):
    def setUp(self):
        self.root = _tree(tempfile.mkdtemp(prefix="gx-listdir-"))
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_folders_only_sorted_hidden_left_out(self):
        got = listdir.list_dir(self.root)
        self.assertEqual(got["folders"], ["alpha", "beta", "gamma"])
        self.assertFalse(got["more"])
        self.assertEqual(got["dir"], os.path.realpath(self.root))
        self.assertEqual(got["home"], os.path.expanduser("~"))

    def test_more_past_the_limit(self):
        with unittest.mock.patch.object(listdir, "LIMIT", 2):
            got = listdir.list_dir(self.root)
        self.assertEqual(got["folders"], ["alpha", "beta"])
        self.assertTrue(got["more"])

    def test_not_a_folder_is_said(self):
        with self.assertRaises(NotADirectoryError):
            listdir.list_dir(os.path.join(self.root, "note.txt"))
        with self.assertRaises(NotADirectoryError):
            listdir.list_dir(os.path.join(self.root, "nothing-here"))

    def test_run_as_a_program_the_way_a_machine_runs_it(self):
        # what a machine gets: the file's own text, run with -I -c, the request as argv[1]
        with open(listdir.__file__, encoding="utf-8") as fh:
            source = fh.read()
        out = subprocess.run([sys.executable, "-I", "-c", source, json.dumps({"dir": self.root})],
                             capture_output=True, text=True, timeout=30, check=True).stdout
        got = json.loads(out.strip().splitlines()[-1])["got"]
        self.assertEqual(got["folders"], ["alpha", "beta", "gamma"])

    def test_run_as_a_program_says_why_not(self):
        with open(listdir.__file__, encoding="utf-8") as fh:
            source = fh.read()
        out = subprocess.run([sys.executable, "-I", "-c", source, json.dumps({"dir": "/no/such/folder/here"})],
                             capture_output=True, text=True, timeout=30, check=True).stdout
        self.assertIn("error", json.loads(out.strip().splitlines()[-1]))


class ServiceListingTest(unittest.TestCase):
    def setUp(self):
        self.root = _tree(tempfile.mkdtemp(prefix="gx-listing-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.svc = service.Machines.__new__(service.Machines)   # (its listing needs no home for This Mac)
        self.svc.lock = __import__("threading").Lock()
        self.svc.machines = {}

    def test_this_mac_is_listed_in_process(self):
        got = self.svc.listing(store.LOCAL, self.root)
        self.assertEqual(got["folders"], ["alpha", "beta", "gamma"])

    def test_this_mac_not_a_folder_is_invalid(self):
        with self.assertRaises(rpc.Invalid):
            self.svc.listing(store.LOCAL, os.path.join(self.root, "note.txt"))

    def test_a_machine_not_listed_is_not_found(self):
        with self.assertRaises(rpc.NotFound):
            self.svc.listing("box", None)

    def test_a_machine_whose_link_is_down_is_unavailable(self):
        m = unittest.mock.Mock()
        m.current.return_value = {"state": "unreachable", "why": "no route"}
        self.svc.machines = {"box": m}
        with self.assertRaises(rpc.Unavailable) as cm:
            self.svc.listing("box", None)
        self.assertIn("unreachable: no route", str(cm.exception))

    def test_a_reachable_machine_is_asked_once_through_its_supervisor(self):
        m = unittest.mock.Mock()
        m.current.return_value = {"state": "reachable"}
        self.svc.machines = {"box": m}
        sup = unittest.mock.Mock()
        answer = json.dumps({"got": {"dir": "/srv", "home": "/home/u", "folders": ["a"], "more": False}})
        with unittest.mock.patch.object(self.svc, "_sup", return_value=sup), \
                unittest.mock.patch("galaxia.core.machines.found._once", return_value=answer + "\n") as once:
            got = self.svc.listing("box", "/srv")
        self.assertEqual(got["folders"], ["a"])
        argv = once.call_args.args[1]
        self.assertEqual(argv[:4], ["python3", "-I", "-c", argv[3]])
        self.assertEqual(json.loads(argv[-1]), {"dir": "/srv"})
        sup.close.assert_called_once()

    def test_a_machine_saying_it_is_not_a_folder_is_invalid(self):
        m = unittest.mock.Mock()
        m.current.return_value = {"state": "reachable"}
        self.svc.machines = {"box": m}
        with unittest.mock.patch.object(self.svc, "_sup", return_value=unittest.mock.Mock()), \
                unittest.mock.patch("galaxia.core.machines.found._once",
                                    return_value=json.dumps({"error": "/x: not a folder"}) + "\n"):
            with self.assertRaises(rpc.Invalid):
                self.svc.listing("box", "/x")


if __name__ == "__main__":
    unittest.main()
