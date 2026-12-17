"""lighthouse/utils/processes/ (step 20): the one copy of whether a pid runs (`running`) and of whether a process is still
the one recorded (recorded.py), each copy's answers kept -- the options that told them apart -- run for real on this
OS, and against a /proc of the test's own where the answer depends on what /proc holds; on macOS against what `ps`
says of the same process (darwin.py, 2026-12-09)."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.utils import processes  # noqa: E402
from lighthouse.utils.processes import recorded  # noqa: E402

#: Where a process's start can be told: Linux (/proc), macOS (its kernel).
TOLD = sys.platform.startswith("linux") or sys.platform == "darwin"


def _reaped_pid() -> int:
    """A pid that ran a moment ago and runs no more (its process ended and was reaped)."""
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    return child.pid


class RunningTest(unittest.TestCase):
    def test_this_process_runs_and_one_that_ended_does_not(self):
        self.assertTrue(processes.running(os.getpid()))
        self.assertTrue(processes.running(str(os.getpid())))                 # its digits: a pid all the same
        self.assertFalse(processes.running(_reaped_pid()))

    def test_no_number_is_no_process(self):
        for pid in (None, "", "x", object(), [1]):
            self.assertFalse(processes.running(pid), pid)

    def test_no_pid_above_none_is_a_group_s(self):
        """0 or less names no one process: os.kill would take it for a process group (0: the caller's own, which
        always runs; the platform's copy, lighthouse_home.alive, said False, and so do all now). Nothing is sent."""
        for pid in (0, -1, -os.getpid()):
            self.assertFalse(processes.running(pid), pid)

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "pid 1 is another user's on POSIX, for a user not root")
    def test_another_user_s_process_runs_unless_the_user_s_own_are_asked_for(self):
        self.assertTrue(processes.running(1))                               # init / launchd: root's
        self.assertFalse(processes.running(1, another_user=False))          # ag's home merge: what of the home's runs
        self.assertTrue(processes.running(os.getpid(), another_user=False))


class RecordedTest(unittest.TestCase):
    """recorded.py against a /proc laid out by the test: a boot's id, and a process's stat."""

    PID, TICKS, BOOT = 4242, "987654", "boot-1"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.proc = tmp.name
        for name, value in (("PROC", self.proc), ("SYSTEM", "linux")):     # (the /proc way, on any system)
            patch = unittest.mock.patch.object(recorded, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.boot(self.BOOT)
        self.stat(self.PID, self.TICKS)

    def boot(self, boot_id):
        os.makedirs(os.path.join(self.proc, "sys", "kernel", "random"), exist_ok=True)
        with open(os.path.join(self.proc, "sys", "kernel", "random", "boot_id"), "w") as fh:
            fh.write(boot_id + "\n")

    def stat(self, pid, ticks, fields=52):
        """/proc/<pid>/stat: its command holds spaces and ')' (as a program may name itself), its start the 22nd field."""
        os.makedirs(os.path.join(self.proc, str(pid)), exist_ok=True)
        after = ["S"] + [str(i) for i in range(1, fields - 2)]
        if len(after) > 19:
            after[19] = ticks
        with open(os.path.join(self.proc, str(pid), "stat"), "w") as fh:
            fh.write(f"{pid} (a (b) c) " + " ".join(after) + "\n")

    def test_identity_is_the_boot_and_the_start(self):
        started = f"{self.BOOT}:{self.TICKS}"
        self.assertEqual(recorded.identity(self.PID), {"pid": self.PID, "started": started})
        self.assertEqual(recorded.identity(str(self.PID)), {"pid": self.PID, "started": started})   # digits: a pid
        self.assertIsNone(recorded.identity(self.PID + 1))                   # no such process
        self.assertIsNone(recorded.identity(None))
        self.assertIsNone(recorded.identity("x"))

    def test_the_same_process_runs_a_later_one_is_not_it(self):
        self.assertTrue(recorded.alive(self.PID, f"{self.BOOT}:{self.TICKS}"))
        self.assertFalse(recorded.alive(self.PID, f"{self.BOOT}:1"))          # its pid given to a later process
        self.assertFalse(recorded.alive(self.PID, f"boot-0:{self.TICKS}"))    # a process of another boot
        self.assertFalse(recorded.alive(self.PID + 1, f"{self.BOOT}:{self.TICKS}"))   # gone
        for options in ({}, {"start_unreadable": False}):                     # both copies agreed on all of it
            self.assertTrue(recorded.alive(self.PID, f"{self.BOOT}:{self.TICKS}", **options))
            self.assertFalse(recorded.alive(self.PID + 1, f"{self.BOOT}:{self.TICKS}", **options))

    def test_nothing_recorded_cannot_be_told(self):
        for pid, started in ((None, None), (self.PID, None), (str(self.PID), f"{self.BOOT}:{self.TICKS}"),
                             (None, f"{self.BOOT}:{self.TICKS}")):
            self.assertIsNone(recorded.alive(pid, started), (pid, started))
            self.assertIsNone(recorded.alive(pid, started, start_unreadable=False), (pid, started))

    def test_no_proc_cannot_be_told(self):
        with unittest.mock.patch.object(recorded, "PROC", os.path.join(self.proc, "none")):
            self.assertIsNone(recorded.alive(self.PID, f"{self.BOOT}:{self.TICKS}"))
            self.assertIsNone(recorded.alive(self.PID, f"{self.BOOT}:{self.TICKS}", start_unreadable=False))
            self.assertIsNone(recorded.identity(self.PID))

    def test_a_start_that_cannot_be_read_is_each_copy_s_answer(self):
        """The one place the copies differed: a process with the pid whose start can't be read. The agent layer's
        (store/home.py's process_alive) said it can't be told (None, the default); ag's (its store's processes.py) and
        the hook server's (peer.py) said it is not that process (False)."""
        os.remove(os.path.join(self.proc, "sys", "kernel", "random", "boot_id"))          # no boot id
        self.assertIsNone(recorded.alive(self.PID, f"{self.BOOT}:{self.TICKS}"))
        self.assertIs(recorded.alive(self.PID, f"{self.BOOT}:{self.TICKS}", start_unreadable=False), False)
        self.assertIsNone(recorded.identity(self.PID))
        self.boot(self.BOOT)
        self.stat(self.PID, self.TICKS, fields=12)                                      # a stat too short
        self.assertIsNone(recorded.alive(self.PID, f"{self.BOOT}:{self.TICKS}"))
        self.assertIs(recorded.alive(self.PID, f"{self.BOOT}:{self.TICKS}", start_unreadable=False), False)
        self.assertIsNone(recorded.identity(self.PID))


@unittest.skipUnless(TOLD, "neither Linux nor macOS: a process's start cannot be read")
class RecordedOnThisSystemTest(unittest.TestCase):
    def test_a_child_while_it_runs_and_once_it_has_ended(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(child.kill)
        me = recorded.identity(child.pid)
        self.assertEqual(me["pid"], child.pid)
        self.assertTrue(recorded.alive(me["pid"], me["started"]))
        child.kill()
        child.wait()
        self.assertFalse(recorded.alive(me["pid"], me["started"]))
        self.assertFalse(recorded.alive(me["pid"], me["started"], start_unreadable=False))


class NoProcHereTest(unittest.TestCase):
    def test_nothing_can_be_told(self):
        """A system neither Linux nor macOS: no /proc, no kernel to ask."""
        with unittest.mock.patch.object(recorded, "SYSTEM", "sunos5"), \
                unittest.mock.patch.object(recorded, "PROC", os.path.join(tempfile.gettempdir(), "no-such-proc")):
            self.assertIsNone(recorded.identity(os.getpid()))
            self.assertIsNone(recorded.alive(os.getpid(), "boot:1"))
            self.assertIsNone(recorded.alive(os.getpid(), "boot:1", start_unreadable=False))


@unittest.skipUnless(sys.platform == "darwin", "macOS's kernel alone")
class DarwinTest(unittest.TestCase):
    """recorded.py on macOS (darwin.py): a process's start read from the kernel, checked against what `ps` says of
    the same process (so the layout read is the right one), and a later process with its pid not taken for it."""

    def child(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(child.kill)
        return child

    def test_its_start_is_the_one_ps_says(self):
        child = self.child()
        me = recorded.identity(child.pid)
        self.assertEqual(me["pid"], child.pid)
        seconds, micro = me["started"].split(".")
        self.assertEqual(len(micro), 6)
        said = subprocess.run(["ps", "-o", "lstart=", "-p", str(child.pid)], capture_output=True, text=True,
                              env={**os.environ, "LC_ALL": "C"}).stdout.strip()
        self.assertEqual(int(seconds), int(time.mktime(time.strptime(said, "%a %b %d %H:%M:%S %Y"))), said)
        self.assertLess(abs(int(seconds) - time.time()), 60)
        self.assertEqual(recorded.identity(str(child.pid)), me)              # its digits: a pid all the same
        self.assertEqual(recorded.identity(child.pid), me)                   # asked again: the same

    def test_its_parent_is_the_one_ps_says(self):
        from lighthouse.utils.processes import darwin
        child = self.child()
        self.assertEqual(darwin.parent(child.pid), os.getpid())
        self.assertEqual(darwin.parent(os.getpid()), os.getppid())
        said = subprocess.run(["ps", "-o", "ppid=", "-p", str(os.getppid())], capture_output=True, text=True).stdout
        self.assertEqual(darwin.parent(os.getppid()), int(said.strip()))
        self.assertEqual(darwin.parent(1), 0)                                 # launchd's: the kernel's
        child.kill()
        child.wait()
        self.assertIsNone(darwin.parent(child.pid))                          # ended: no such process
        self.assertIsNone(darwin.parent(0))

    def test_the_same_process_runs_one_with_another_start_is_not_it(self):
        child = self.child()
        me = recorded.identity(child.pid)
        seconds, micro = me["started"].split(".")
        for options in ({}, {"start_unreadable": False}):
            self.assertTrue(recorded.alive(child.pid, me["started"], **options))
            self.assertFalse(recorded.alive(child.pid, f"{seconds}.{int(micro) ^ 1:06d}", **options))   # its pid,
            self.assertFalse(recorded.alive(child.pid, f"{int(seconds) - 1}.{micro}", **options))       # later
            self.assertFalse(recorded.alive(child.pid, "boot-1:987654", **options))                     # (Linux's)
            self.assertIsNone(recorded.alive(None, me["started"], **options))                           # none kept
        child.kill()
        child.wait()
        self.assertFalse(recorded.alive(child.pid, me["started"]))
        self.assertIsNone(recorded.identity(child.pid))

    def test_no_process_is_none(self):
        for pid in (0, -1, None, "x", _reaped_pid()):
            self.assertIsNone(recorded.identity(pid), pid)
        self.assertFalse(recorded.alive(0, "1.000000"))

    def test_its_command_names_it(self):
        child = self.child()
        self.assertIn("time.sleep(30)", recorded.command(child.pid))
        self.assertEqual(recorded.command(_reaped_pid()), "")


if __name__ == "__main__":
    unittest.main()
