"""Watches across the Lighthouse instances of one server (DESIGN.md, step 43, I5a): a watch is kept by the lighthouse app of
the watcher's own instance (its keeper's store, in that instance's app folder), so only that instance looks at it and
tells it -- once. A watched agent whose instance the router says is down is listed not running (I3); its watcher is
told so plainly -- its instance stopped, its turn cut off -- never that its turn is over. Its records as the home gives
them (listing.py's `as_home_agents`: `stopped_with`)."""

import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

from lighthouse.agents.model import status as status_words  # noqa: E402
from lighthouse.agents.model.home_agent import HomeAgent, LatestTurn  # noqa: E402
from lighthouse.agents.service import watches as watching  # noqa: E402
from lighthouse.agents.service.listing import as_home_agents  # noqa: E402


class _Records:
    def __init__(self, agents):
        self.agents = agents

    def of(self, group, channels, started):
        return [a for a in self.agents if a.id in channels]

    def group(self, group, rows):
        return list(self.agents)

    def latest(self, group, target, cwd):
        return LatestTurn(turns=1, asked="Build it", said="Building")


class _Started:
    def list(self):
        return []


class _Reacher:
    def __init__(self, agents):
        self.records, self.started = _Records(agents), _Started()


def told(target):
    sent = []
    w = watching.Watches(_Reacher([target, HomeAgent(id="watcher", status=status_words.IDLE)]),
                         lambda g, who, text, sender: sent.append((who.id, text)))
    w._tell(watching.watch_of({"id": 3, "group": "g", "watcher": "watcher", "target": target.id}), target,
            status_words.IDLE)
    return sent


class TellTest(unittest.TestCase):
    def test_a_watched_agent_whose_instance_stopped_is_said_so_not_its_turn_over(self):
        (who, text), = told(HomeAgent(id="t1", status=status_words.IDLE, name="Builder", stopped_with="b"))
        self.assertEqual(who, "watcher")
        self.assertIn("its Lighthouse instance b stopped, so it is not running: its turn was cut off, not over", text)
        self.assertNotIn("its turn is over", text)
        self.assertIn("It was asked: Build it", text)

    def test_one_of_an_instance_up_or_this_one_as_before(self):
        (_, text), = told(HomeAgent(id="t1", status=status_words.IDLE, name="Builder"))
        self.assertIn("its turn is over", text)
        self.assertNotIn("Lighthouse instance", text)


class RecordsTest(unittest.TestCase):
    def test_stopped_with_only_where_the_router_says_its_instance_is_down(self):
        rec = lambda inst: {"channel": "c", "status": "idle", **({"instance": inst} if inst is not None else {})}
        got = as_home_agents([rec(None), rec({"name": "b", "home": "/h/b", "up": True}),
                              rec({"name": "b", "home": "/h/b", "up": None}),
                              rec({"name": "b", "home": "/h/b", "up": False})], [])
        self.assertEqual([a.stopped_with for a in got], [None, None, None, "b"])


class KeptByItsInstanceTest(unittest.TestCase):
    def test_the_keepers_store_is_in_its_own_instances_app_folder(self):
        path = os.path.join(ROOT, "apps", "lighthouse", "agent_tools", "store.py")
        src = open(path, encoding="utf-8").read()
        self.assertIn("<home>/apps/lighthouse/data/coordination.db", src)   # (the instance's own folder: its watches)
        self.assertNotIn("log.db", src)                                   # (never the shared log)
