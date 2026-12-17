"""A connected app's own clock and file answers (DESIGN.md, "Step 28", C4; lighthouse_app's clock.py, app.py's
`_file_bytes`): its schedules run by its library on the platform's rules -- a schedule seen first runs from its next
time; a run due runs once, one at a time; a handler's seconds try it again (RETRY_MIN at least), a failure later still;
a newer due time takes the place of one still tried; one that doesn't catch up skips a run more than GRACE late; what it
keeps, kept -- and a file answer sent as its bytes, its type and name said."""

import os
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_app first (lighthouse/sdk)
from lighthouse_app import Response  # noqa: E402
from lighthouse_app import clock as c  # noqa: E402
from lighthouse_app.app import _file_bytes  # noqa: E402

DAY = 86400.0
T0 = 1_800_000_000.0 - (1_800_000_000.0 % DAY)       # a UTC midnight


def schedules(*tables):
    return c.schedules_of({"schedules": list(tables)})


class ClockTest(unittest.TestCase):
    def setUp(self):
        self.file = os.path.join(tempfile.mkdtemp(), "data", c.FILE)
        self.ran = []
        self.answer = None

    def clock(self, *tables, now=T0):
        def run(name, due):
            self.ran.append((name, due))
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer
        return c.Clock(schedules(*tables), run, self.file, now=lambda: self.now)

    def test_runs_each_due_once_from_its_next_time(self):
        self.now = T0 + 10
        k = self.clock({"name": "tidy", "every": "1h", "timezone": "UTC"})
        self.assertEqual(k.tick(wait=True), [])                          # first seen: from its next time on
        self.now = T0 + 3600 + 5
        self.assertEqual(k.tick(wait=True), ["tidy"])
        self.assertEqual(self.ran, [("tidy", T0 + 3600)])
        self.assertEqual(k.tick(wait=True), [])                          # done: not again until the next
        self.now = T0 + 7200 + 1
        k.tick(wait=True)
        self.assertEqual(self.ran[-1], ("tidy", T0 + 7200))
        again = c.Clock(schedules({"name": "tidy", "every": "1h", "timezone": "UTC"}), lambda n, d: None, self.file,
                        now=lambda: self.now)
        self.assertEqual(again.state["tidy"]["ran"], T0 + 7200)          # kept in its file

    def test_retried_as_its_handler_says_and_later_on_failure(self):
        self.now = T0 + 10
        k = self.clock({"name": "fetch", "every": "1h", "timezone": "UTC"})
        k.tick(wait=True)
        self.answer = 5                                                   # not out yet: again in 5 s, so RETRY_MIN
        self.now = T0 + 3600 + 1
        k.tick(wait=True)
        self.assertEqual(k.state["fetch"]["retry_at"], self.now + c.RETRY_MIN)
        self.assertEqual(k.tick(wait=True), [])                          # not before then
        self.answer = RuntimeError("the network is down")
        self.now += c.RETRY_MIN
        k.tick(wait=True)
        st = k.state["fetch"]
        self.assertEqual((st["retry_at"], st["last"]["ok"]), (self.now + c.RETRY_ON_ERROR, False))
        self.assertIn("RuntimeError: the network is down", st["last"]["error"])
        self.answer = None
        self.now += c.RETRY_ON_ERROR
        k.tick(wait=True)
        self.assertEqual((k.state["fetch"]["ran"], k.state["fetch"]["pending"]), (T0 + 3600, None))

    def test_a_newer_due_time_takes_the_place_of_one_still_tried(self):
        self.now = T0 + 10
        k = self.clock({"name": "fetch", "every": "1h", "timezone": "UTC"})
        k.tick(wait=True)
        self.answer = 60
        self.now = T0 + 3600 + 1
        k.tick(wait=True)
        self.answer = None
        self.now = T0 + 7200 + 1                                          # the next due before its retry
        k.tick(wait=True)
        self.assertEqual(self.ran[-1], ("fetch", T0 + 7200))
        self.assertEqual(k.state["fetch"]["ran"], T0 + 7200)

    def test_one_that_does_not_catch_up_skips_a_run_too_late(self):
        self.now = T0 + 10
        k = self.clock({"name": "ping", "every": "1h", "timezone": "UTC", "catch_up": False})
        k.tick(wait=True)
        self.now = T0 + 3600 + c.GRACE + 60                               # the computer asleep past its grace
        self.assertEqual(k.tick(wait=True), [])
        self.assertEqual(self.ran, [])
        self.assertTrue(k.state["ping"]["last"]["skipped"])

    def test_one_run_of_a_schedule_at_a_time(self):
        gate = threading.Event()
        runs = []
        self.now = T0 + 10
        k = c.Clock(schedules({"name": "slow", "every": "1h", "timezone": "UTC"}),
                    lambda n, d: (runs.append(d), gate.wait(5), None)[-1], self.file, now=lambda: self.now)
        k.tick()
        self.now = T0 + 3600 + 1
        self.assertEqual(k.tick(), ["slow"])
        self.assertEqual(k.tick(), [])                                    # still running: not started again
        gate.set()


class FileBytesTest(unittest.TestCase):
    def test_a_file_answer_sent_as_its_bytes(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "notes.txt")
        with open(path, "wb") as fh:
            fh.write(b"x" * 300_000)
        r = _file_bytes(Response.file_at(path, download=True, filename="mine.txt"))
        self.assertEqual(r.headers["Content-Type"], "text/plain")
        self.assertEqual(r.headers["Content-Length"], "300000")
        self.assertEqual(r.headers["Content-Disposition"], 'attachment; filename="mine.txt"')
        self.assertEqual(b"".join(r.stream), b"x" * 300_000)
        self.assertEqual(_file_bytes(Response.file_at(os.path.join(folder, "none"))).status, 404)


if __name__ == "__main__":
    unittest.main()
