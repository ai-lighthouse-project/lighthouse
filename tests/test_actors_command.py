"""`lighthouse actors` (lighthouse/cli/actors.py): (37.3c) every op asked of the lighthouse app's tool actors_<op> through the
platform (POST /api/apps/agent/call) -- none of the agent service itself. From an agent's shell its run token carried
as the bearer header; from a plain shell none -- and with no actor given, refused as before, before anything is asked.
What each prints is what it printed; a wait's words after its answer (cut short as Lighthouse restarted) printed after
it; a wait's call given its time and a minute more."""
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.cli import actors  # noqa: E402
from lighthouse.utils import run_token as tokens  # noqa: E402

TARGET = {"id": "t1", "channel": "t1", "status": "running", "you": False, "gatherer_agent": False}


class Answer:
    def __init__(self, body):
        self.body = json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.body


def run(argv, env, answers):
    """`lighthouse actors argv` in `env`: (code, out, err, [(url, body, headers, timeout)] asked of the platform)."""
    asked = []

    def urlopen(req, timeout=None):
        body = json.loads(req.data)
        asked.append((req.full_url, body, dict(req.header_items()), timeout))
        got = answers[body["tool"]]
        return Answer({"content": [{"type": "text", "text": got if isinstance(got, str) else json.dumps(got)}],
                       "isError": False})
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(actors.urllib.request, "urlopen", urlopen), \
            redirect_stdout(out), redirect_stderr(err):
        code = actors.main(argv)
    return code, out.getvalue(), err.getvalue(), asked


AGENT_SHELL = {"LIGHTHOUSE_AGENT": "c1", "LIGHTHOUSE_RUN_TOKEN": "rt1", "LIGHTHOUSE_PLATFORM": "http://127.0.0.1:9"}
PLAIN_SHELL = {"LIGHTHOUSE_PLATFORM": "http://127.0.0.1:9"}
WAITED = {"actors": [{"id": "t1", "status": "running", "done": False}], "cut": "its agent service stopped"}
ANSWERS = {"actors_when": {"watch": 12, "target": TARGET, "note": "then merge"},
           "actors_send": {"sent": True, "to": TARGET, "queued": False},
           "actors_wait": json.dumps(WAITED) + "\n(Cut short: Lighthouse restarted while actors_wait waited. Lighthouse "
                          "takes a few seconds to come back: wait a few seconds, not calling at once, then call "
                          "actors_wait again to wait on those not done.)",
           "actors_watches": {"watches": [{"watch": 12, "note": "then merge", "created": 1.0, "target": TARGET}]},
           "actors_unwatch": {"dropped": 12}}


class RoutingTest(unittest.TestCase):
    def test_the_watches_are_asked_of_the_app_with_the_run_s_token_and_print_as_before(self):
        code, out, err, asked = run(["when", "t1", "--note", "then merge"], AGENT_SHELL, ANSWERS)
        self.assertEqual((code, err), (0, ""))
        url, body, headers, _ = asked[0]
        self.assertEqual((url, body), ("http://127.0.0.1:9/api/apps/agent/call",
                                       {"actor": "c1", "tool": "actors_when", "args": {"ref": "t1", "note": "then merge"}}))
        self.assertEqual(headers.get(tokens.HEADER.capitalize()), tokens.bearer("rt1"))
        self.assertEqual(out, "Watch 12: an update comes in your conversation once agent t1 is done (it is running now).\n")
        code, out, _, asked = run(["watches"], AGENT_SHELL, ANSWERS)
        self.assertEqual((asked[0][1]["tool"], asked[0][1]["args"]), ("actors_watches", {}))
        self.assertEqual(out, "- watch 12: agent t1's turn over -- then merge\n")
        code, out, _, asked = run(["unwatch", "12"], AGENT_SHELL, ANSWERS)
        self.assertEqual((asked[0][1]["args"], out), ({"watch": 12}, "Watch 12 dropped.\n"))

    def test_from_a_plain_shell_no_token_is_carried_and_with_no_actor_nothing_is_asked(self):
        code, out, err, asked = run(["--as", "c1", "when", "t1"], PLAIN_SHELL, ANSWERS)
        self.assertEqual(code, 0)
        self.assertEqual(asked[0][1]["actor"], "c1")
        self.assertNotIn(tokens.HEADER.capitalize(), asked[0][2])      # (the platform's run check: as the agent service's)
        code, out, err, asked = run(["when", "t1"], PLAIN_SHELL, ANSWERS)
        self.assertEqual((code, asked), (1, []))
        self.assertIn("which agent asks?", err)

    def test_every_op_is_the_app_s_and_a_wait_s_words_after_its_answer_are_printed_after_it(self):
        """(37.3c) send, and every other op, the app's tool: none asks the agent service (no socket opened)."""
        with mock.patch("socket.socket", side_effect=AssertionError("no op asks the agent service")):
            code, out, _, asked = run(["send", "t1", "hi"], AGENT_SHELL, ANSWERS)
        self.assertEqual((code, asked[0][1]["tool"], asked[0][1]["args"]),
                         (0, "actors_send", {"ref": "t1", "text": "hi", "with_actors": []}))
        code, out, _, asked = run(["wait", "t1", "--timeout", "30"], AGENT_SHELL, ANSWERS)
        self.assertEqual((asked[0][1]["args"], asked[0][3]), ({"refs": ["t1"], "seconds": 30.0}, 90.0))
        self.assertTrue(out.rstrip().endswith("call actors_wait again to wait on those not done.)"), out)
        self.assertIn("Agent t1 is not done yet (running)", out)
        for op in ("list", "coordinators", "show", "who", "send", "new", "apps", "wait", "close"):
            self.assertIn(op, actors.PLATFORM_OPS)

    def test_a_send_s_answer_says_what_it_waits_for_as_on_main(self):
        """(10.36, in 11.0) SentTo's `waits`, as the app's actors_send answers it: --json prints it; the words are main's."""
        waits = "taken, not given yet: it goes to the agent once its turn ends"
        sent = {"sent": True, "to": TARGET, "session": {"status": "running", "terminal": False, "waits": waits}}
        code, out, err, _ = run(["--json", "send", "t1", "hi"], AGENT_SHELL, {**ANSWERS, "actors_send": sent})
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["session"], {"status": "running", "terminal": False, "waits": waits})
        code, out, _, _ = run(["send", "t1", "hi"], AGENT_SHELL, {**ANSWERS, "actors_send": sent})
        self.assertEqual(out, "Sent to agent t1: it gets your message now, as a new turn or during the one it is "
                              "running.\n")


if __name__ == "__main__":
    unittest.main()


class NamesTest(unittest.TestCase):
    """(DESIGN.md, "Agent, not actor") `lighthouse agents` is the command, `lighthouse actors` its name before: the same
    command, asked the same way of the same tool, as the same agent with the same token."""

    def test_lighthouse_agents_and_lighthouse_actors_are_one_command(self):
        from lighthouse.cli import main as cli
        got = {}
        for name in ("agents", "actors"):
            seen = []
            with mock.patch.object(actors, "main", lambda argv: seen.append(list(argv)) or 0), \
                    mock.patch.dict(os.environ, PLAIN_SHELL, clear=True):
                self.assertEqual(cli.main([name, "send", "t1", "hi"]), 0)
            got[name] = seen
        self.assertEqual(got["agents"], [["send", "t1", "hi"]])
        self.assertEqual(got["agents"], got["actors"])
        asked = [run(["send", "t1", "hi"], AGENT_SHELL, ANSWERS)[3] for _ in range(2)]
        self.assertEqual(asked[0], asked[1])
