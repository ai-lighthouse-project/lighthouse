"""Apps' schedules (lighthouse_interface's schedules.py; DESIGN.md, "Apps: the platform"): when a schedule is due, and how a
manifest says one. (The platform running them -- once per due time, caught up after the computer slept, tried again when
the backend says so, only for an app someone has open -- is the platform's: its own tests, and the harness's
`Platform.schedules`; the Python server's in-process tests of it went with that server, step 15.12a.)"""
import os
import sys
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse_interface.manifest import ManifestError, parse  # noqa: E402
from lighthouse_interface import schedules  # noqa: E402

NY = ZoneInfo("America/New_York")

#: A test app's manifest, its schedules added to it (ManifestTest).
NOTES = """
name = "notes"
label = "Notes"
version = "1"
instances = "per-folder"
access = "group"

[backend]
python = "backend:NotesApp"

[panel]
entry = "panel/index.html"

[[tools]]
name = "add"
description = "Add a note."
input_schema = { type = "object", properties = { text = { type = "string" } }, required = ["text"] }

[[events]]
name = "notes.added"
properties = ["by"]
"""


def ny(*args) -> float:
    return datetime(*args, tzinfo=NY).timestamp()


def sched(**d) -> schedules.Schedule:
    def fail(key, why):
        raise ManifestError(f"{key}: {why}")
    return schedules.parse({"name": "s", **d}, 0, fail)


class WhenTest(unittest.TestCase):
    def test_times_of_day_on_weekdays_in_a_time_zone(self):
        s = sched(at="00:15", days=["mon", "tue", "wed", "thu", "fri"], timezone="America/New_York")
        tue = ny(2026, 11, 10, 1, 0)
        self.assertEqual(s.last(tue), ny(2026, 11, 10, 0, 15))
        self.assertEqual(s.next(tue), ny(2026, 11, 11, 0, 15))
        sat = ny(2026, 11, 14, 12, 0)                                 # the weekend: Friday's, then Monday's
        self.assertEqual(s.last(sat), ny(2026, 11, 13, 0, 15))
        self.assertEqual(s.next(sat), ny(2026, 11, 16, 0, 15))
        self.assertEqual(s.last(ny(2026, 11, 10, 0, 15)), ny(2026, 11, 10, 0, 15))   # at its time: due

    def test_several_times_a_day(self):
        s = sched(at=["18:00", "06:00"], timezone="America/New_York")
        self.assertEqual(s.at, ("06:00", "18:00"))
        self.assertEqual(s.last(ny(2026, 11, 10, 12, 0)), ny(2026, 11, 10, 6, 0))
        self.assertEqual(s.next(ny(2026, 11, 10, 12, 0)), ny(2026, 11, 10, 18, 0))
        self.assertEqual(s.last(ny(2026, 11, 10, 5, 0)), ny(2026, 11, 9, 18, 0))

    def test_every_counts_from_each_midnight(self):
        s = sched(every="6h", timezone="America/New_York")
        self.assertEqual(s.every, 6 * 3600)
        self.assertEqual(s.last(ny(2026, 11, 10, 13, 30)), ny(2026, 11, 10, 12, 0))
        self.assertEqual(s.next(ny(2026, 11, 10, 13, 30)), ny(2026, 11, 10, 18, 0))
        self.assertEqual(s.next(ny(2026, 11, 10, 23, 0)), ny(2026, 11, 11, 0, 0))

    def test_a_clock_change_keeps_the_time_of_day(self):
        s = sched(at="00:15", timezone="America/New_York")             # DST ended 2026-11-01 02:00
        self.assertEqual(s.next(ny(2026, 10, 31, 12, 0)), ny(2026, 11, 1, 0, 15))
        self.assertEqual(s.next(ny(2026, 11, 1, 12, 0)), ny(2026, 11, 2, 0, 15))
        self.assertEqual(s.next(ny(2026, 11, 1, 12, 0)) - s.next(ny(2026, 10, 31, 12, 0)), 25 * 3600)

    def test_the_computers_own_time_zone_by_default(self):
        s = sched(at="09:30")
        now = datetime(2026, 11, 10, 12, 0).timestamp()                # naive: this computer's
        self.assertEqual(s.last(now), datetime(2026, 11, 10, 9, 30).timestamp())

    def test_said_for_the_user(self):
        self.assertEqual(schedules.describe(sched(at="00:15", days=["mon", "tue", "wed", "thu", "fri"],
                                                  timezone="America/New_York")),
                         "at 00:15 Mon-Fri (America/New_York)")
        self.assertEqual(schedules.describe(sched(every="30m")), "every 30 min")
        self.assertEqual(schedules.describe(sched(every="2h", days=["sat", "sun"])), "every 2 h Sat, Sun")


class ManifestTest(unittest.TestCase):
    TOML = NOTES + '\n[[schedules]]\nname = "daily"\nat = "07:00"\n'

    def parse(self, toml):
        import tomllib
        return parse(tomllib.loads(toml))

    def test_a_manifest_says_its_schedules(self):
        m = self.parse(self.TOML)
        self.assertEqual([(s.name, s.at, s.catch_up) for s in m.schedules], [("daily", ("07:00",), True)])
        self.assertEqual(m.to_dict()["schedules"][0]["said"], "at 07:00")

    def test_what_a_schedule_cant_say(self):
        bad = {
            'at = "7am"': "HH:MM",
            'at = "07:00"\nevery = "1h"': "one of them",
            'every = "30s"': "at least 1 minute",
            'every = "often"': "a count and a unit",
            'at = "07:00"\ntimezone = "Mars/Olympus"': "no such time zone",
            'at = "07:00"\ndays = ["someday"]': "a list of days",
            'at = "07:00"\nwhen = "now"': "not a key here",
        }
        for body, said in bad.items():
            with self.subTest(body=body):
                with self.assertRaises(ManifestError) as got:
                    self.parse(NOTES + f'\n[[schedules]]\nname = "daily"\n{body}\n')
                self.assertIn(said, str(got.exception))
        with self.assertRaises(ManifestError) as got:
            self.parse(self.TOML + '\n[[schedules]]\nname = "daily"\nat = "08:00"\n')
        self.assertIn("named twice", str(got.exception))
        no_backend = self.TOML.replace('[backend]\npython = "backend:NotesApp"\n', "").replace(
            '[[tools]]\nname = "add"', '[[tools]]\nhandled_by = "panel"\nname = "add"')
        with self.assertRaises(ManifestError) as got:
            self.parse(no_backend)
        self.assertIn("no [backend]", str(got.exception))


if __name__ == "__main__":
    unittest.main()
