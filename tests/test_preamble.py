"""What a harness sends besides its messages -- its system prompt, its tool definitions -- as the platform shows it:
first, with what the provider counted beyond it all. ag's own tests of the preamble (stated with each call, kept once
per distinct text, named by the read) are ag's own suite's (tests/context/test_preamble.py)."""
import io
import json
import os
import sqlite3
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from joined import joined  # noqa: E402
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
except ImportError:
    web = None

from lighthouse.agents.context import building as ag_home  # noqa: E402
from context_lines import serve  # noqa: E402
from context_lines import server_for  # noqa: E402
from lighthouse.agents.context.store import paths  # noqa: E402
from lighthouse.agents.knowledge.history import reads as view_reads
from lighthouse.core import home as platform_home  # noqa: E402
from lighthouse.agents.execution.harnesses.codex import adaptor as codex  # noqa: E402
from lighthouse.agents.execution.model_calls.call import preamble_of  # noqa: E402

if web is not None:
    from lighthouse.agents.execution.harnesses.codex import hook as codex_ag  # noqa: E402
    from lighthouse.agents.execution.model_calls import relay as hook_server  # noqa: E402

DEV = {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": "instructions"}]}


def user(text, n):
    return {"type": "message", "role": "user", "id": f"u{n}", "content": [{"type": "input_text", "text": text}]}


class HomeBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = paths.TRACE_DIR, paths.HOME
        paths.HOME = self.tmp.name
        paths.TRACE_DIR = os.path.join(paths.HOME, "groups")
        self.saved_home = platform_home.point_at(paths.HOME)   # the platform reads the same home
        ag_home._HOMES.clear()

    def tearDown(self):
        paths.TRACE_DIR, paths.HOME = self.saved
        platform_home.point_at(self.saved_home)
        ag_home._HOMES.clear()
        self.tmp.cleanup()

    def ask(self, *requests):
        out = io.StringIO()
        serve(server_for(), [json.dumps(dict(r, id=i)) for i, r in enumerate(requests, 1)], out)
        answers = [json.loads(line) for line in out.getvalue().splitlines()]
        return sorted(answers, key=lambda a: a["id"])        # as asked: each comes out as it is ready

    def db(self, gatherer="s"):
        conn = joined(paths.db_path(gatherer))
        conn.row_factory = sqlite3.Row
        return conn


class StoredTest(HomeBase):
    def test_the_platform_shows_it_first_and_what_the_provider_counted_beyond_it(self):
        pre = [{"name": "instructions", "text": "You are codex. " * 50}]
        first, = self.ask({"op": "rewrite", "gatherer": "s", "properties": {"channel": "c1"},
                           "events": codex.to_events([DEV, user("q", 1)]), "preamble": pre})
        self.ask({"op": "measured", "gatherer": "s", "read_id": first["read_id"], "tokens": 5000})
        c = view_reads.context("s", first["read_id"])
        self.assertEqual([p["name"] for p in c["preamble"]], ["instructions"])
        self.assertEqual(c["not_counted"], 5000 - c["tokens"] - c["preamble"][0]["tokens"])
        a = view_reads.agent("s", "c1", [])
        self.assertEqual(a["reads"][0]["preamble_tokens"], c["preamble"][0]["tokens"])   # in the chart's count too
        u = a["usage"]
        self.assertIn("Harness preamble", {e["group"] for e in u["entries"]})
        self.assertEqual(u["not_counted"], c["not_counted"])


if __name__ == "__main__":
    unittest.main()
