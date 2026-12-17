"""Naming an actor from the platform: the name kept as a `name` event by "user" (naming.py: put in by the agent layer's
log writer, with ag's own code), the
list showing it ahead of the harness's own (the view), the harness's own store given it (harness_kit's `rename`:
Claude Code's record, codex's app server -- here a fake codex), and Claude Code's /rename typed into the platform's
terminal once the session's turn is over (sessions.py's `rename`, `rename_due`)."""
import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import textwrap
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.execution.harnesses.base import follow  # noqa: E402
from lighthouse.agents.execution.harnesses.claude import ClaudeCode  # noqa: E402
from lighthouse.agents.execution.harnesses.records import fact  # noqa: E402
from lighthouse.agents.context.home.__main__ import main as home_main  # noqa: E402
from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI  # noqa: E402
from lighthouse.agents.knowledge.feed import Hub  # noqa: E402
from lighthouse.agents.organization import names as naming  # noqa: E402
from lighthouse.agents.knowledge.agents import home as view_home
from lighthouse.agents.execution.runtime import sessions  # noqa: E402
from lighthouse.agents.execution.runtime.drivers.terminal import drafted  # noqa: E402
from test_platform import HomeBase  # noqa: E402
from test_platform_sessions import SessionsBase  # noqa: E402
from session_rows import listed, listed_all  # noqa: E402

# A fake codex: `codex app-server` answers JSON-RPC on its stdin, one message a line, and logs each to $FAKE_CODEX_LOG;
# a thread named "missing" is not found.
FAKE_CODEX = textwrap.dedent("""\
    #!%s
    import json, os, sys
    assert sys.argv[1:] == ["app-server"], sys.argv
    log = open(os.environ["FAKE_CODEX_LOG"], "a")
    for line in sys.stdin:
        m = json.loads(line)
        log.write(json.dumps(m) + "\\n"); log.flush()
        if "id" not in m:
            continue
        if m["method"] == "thread/name/set" and m["params"]["threadId"] == "missing":
            out = {"id": m["id"], "error": {"code": -32600, "message": "no rollout found for thread id missing"}}
        else:
            out = {"id": m["id"], "result": {}}
        print(json.dumps({"method": "remoteControl/status/changed", "params": {}}), flush=True)   # a notice first
        print(json.dumps(out), flush=True)
""") % sys.executable


class ClaudeRecordTest(unittest.TestCase):
    """Claude Code's record of a session given a name: a custom-title line, as its own /rename writes it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.record = os.path.join(self.tmp.name, "s1.jsonl")
        self.claude = harnesses.get("claude")

    def lines(self):
        with open(self.record, encoding="utf-8") as fh:
            return fh.read().split("\n")

    def test_a_name_is_a_custom_title_line_as_claude_code_writes_and_finds_it(self):
        with open(self.record, "w") as fh:
            fh.write('{"type":"user"}\n')
        self.assertEqual(self.claude.rename("s1", "  Fix the\nlist  ", self.record), "named in its record")
        self.assertEqual(self.lines(), ['{"type":"user"}', '{"type":"custom-title","customTitle":"Fix the list","sessionId":"s1"}', ""])
        self.claude.rename("s1", "Ünïcode", self.record)          # as typed, not escaped: Claude Code's own search reads it
        self.assertIn('"customTitle":"Ünïcode"', self.lines()[2])

    def test_a_last_line_left_open_is_not_joined(self):
        with open(self.record, "w") as fh:
            fh.write('{"type":"user"}\n{"type":"assistant"')
        self.claude.rename("s1", "x", self.record)
        self.assertEqual(self.lines()[1:], ['{"type":"assistant"', '{"type":"custom-title","customTitle":"x","sessionId":"s1"}', ""])

    def test_no_record_no_name(self):
        for record in (None, os.path.join(self.tmp.name, "none.jsonl")):
            with self.assertRaises(harnesses.RenameError):
                self.claude.rename("s1", "x", record)

    def test_its_command_is_its_own_rename_on_one_line(self):
        self.assertEqual(self.claude.rename_command(" Fix\n the  list "), "/rename Fix the list")
        self.assertIsNone(self.claude.rename_command("  "))
        self.assertEqual(harnesses.get("codex").rename_command("Vivaldi's\n poem"), "/rename Vivaldi's poem")
        self.assertIsNone(harnesses.get("codex").rename_command(""))      # without a name, codex's asks in a dialog


class CodexAppServerTest(unittest.TestCase):
    """Codex's thread named through its app server, as its own /rename names it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        bin_dir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bin_dir)
        fake = os.path.join(bin_dir, "codex")
        with open(fake, "w") as fh:
            fh.write(FAKE_CODEX)
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IXUSR)
        self.log = os.path.join(self.tmp.name, "codex.log")
        self.env = {**os.environ, "PATH": bin_dir + os.pathsep + os.environ.get("PATH", ""), "FAKE_CODEX_LOG": self.log}
        self.codex = harnesses.get("codex")

    def sent(self):
        with open(self.log) as fh:
            return [json.loads(line) for line in fh]

    def test_initialized_then_the_name_set(self):
        self.assertEqual(self.codex.rename("t1", " Greeting\n thread ", env=self.env), "named in its state")
        self.assertEqual([m["method"] for m in self.sent()], ["initialize", "initialized", "thread/name/set"])
        self.assertEqual(self.sent()[2]["params"], {"threadId": "t1", "name": "Greeting thread"})

    def test_what_it_refuses_and_an_empty_name(self):
        with self.assertRaisesRegex(harnesses.RenameError, "no rollout found"):
            self.codex.rename("missing", "x", env=self.env)
        with self.assertRaisesRegex(harnesses.RenameError, "no empty name"):
            self.codex.rename("t1", "  ", env=self.env)
        with self.assertRaisesRegex(harnesses.RenameError, "could not be run"):
            self.codex.rename("t1", "x", env={**self.env, "PATH": os.path.join(self.tmp.name, "nowhere")})


class InsertTest(HomeBase):
    """`ag home insert`: a reader's events put into a gatherer, as the server's `insert` takes a harness's."""

    def insert(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = home_main(["insert", *args])
        return code, json.loads(out.getvalue().strip().splitlines()[-1])

    def name_event(self, text, channel="c1"):
        return self.insert("g", "--properties", json.dumps({"channel": channel}),
                           "--events", json.dumps([{"type": "name", "payload": {"text": text, "by": "user"}}]))

    def names(self):
        return {a["channel"]: a["name"] for g in view_home.home([])["gatherers"] for a in g["agents"]}

    def test_a_name_is_an_event_of_the_channel_and_the_list_shows_it(self):
        code, got = self.name_event("Lighthouse")
        self.assertEqual(code, 0)
        self.assertEqual(len(got["rows"]), 1)
        self.assertEqual(self.names()["c1"], {"text": "Lighthouse", "by": "user"})
        self.assertIsNone(self.names()["c2"])

    def test_what_it_refuses(self):
        self.assertEqual(self.insert("nosuch", "--events", "[]")[0], 1)                  # no gatherer made for a typo
        self.assertFalse(os.path.exists(os.path.join(self.ag_home, "groups", "nosuch.toml")))
        self.assertEqual(self.insert("g", "--events", '[{"payload": 1}]'), (1, {"error": "not an event: {'payload': 1}"}))
        self.assertEqual(self.insert("g", "--events", "{}")[0], 1)

    def test_the_reader_s_name_wins_and_taken_back_the_harness_s_shows(self):
        self.insert("g", "--properties", json.dumps({"channel": "c1"}),
                    "--events", json.dumps([{"type": "name", "payload": {"text": "codex's title", "by": "codex"}}]))
        self.assertEqual(self.names()["c1"]["by"], "codex")
        self.name_event("Mine")
        time.sleep(0.01)
        self.insert("g", "--properties", json.dumps({"channel": "c1"}),       # a later title of codex's: the reader's still wins
                    "--events", json.dumps([{"type": "name", "payload": {"text": "codex's new title", "by": "codex"}}]))
        self.assertEqual(self.names()["c1"], {"text": "Mine", "by": "user"})
        self.name_event("")
        self.assertEqual(self.names()["c1"], {"text": "codex's new title", "by": "codex"})

    def test_claude_code_s_own_name_from_its_record_shows_and_the_reader_s_wins(self):
        path = os.path.join(self.tmp.name, "claude", "projects", "-work", "c1.jsonl")
        os.makedirs(os.path.dirname(path))
        title = {"type": "ai-title", "aiTitle": "Lighthouse keeper story", "sessionId": "c1"}
        with open(path, "w") as fh:
            fh.write("".join(json.dumps(line) + "\n" for line in (title, title)))
        facts, _ = follow(path, ClaudeCode().follower(path))                          # as ag's hook records them:
        self.insert("g", "--properties", json.dumps({"channel": "c1"}),               # through the server's insert
                    "--events", json.dumps([fact(f, path) for f in facts]))
        self.assertEqual(self.names()["c1"], {"text": "Lighthouse keeper story", "by": "claude"})
        time.sleep(0.01)
        self.name_event("Mine")
        self.assertEqual(self.names()["c1"], {"text": "Mine", "by": "user"})
        self.name_event("")
        self.assertEqual(self.names()["c1"]["by"], "claude")

    def test_types_declared_first_keep_their_flags(self):
        """An app's event types (its manifest's, as ag EventTypes) declared before its events: their properties
        required or identifying as declared, where a type first seen on an insert has every property optional."""
        import sqlite3
        types = [{"name": "notes.added", "properties": [{"name": "app", "required": True}, {"name": "channel"},
                                                        {"name": "note", "identifies": True}]}]
        code, got = self.insert("g", "--properties", json.dumps({"channel": "c1", "app": "notes"}),
                                "--types", json.dumps(types),
                                "--events", json.dumps([{"type": "notes.added", "id": "n1", "payload": {"t": "x"},
                                                         "properties": {"note": "a"}}]))
        self.assertEqual((code, len(got["rows"])), (0, 1))
        conn = sqlite3.connect(os.path.join(self.ag_home, "log.db"))
        flags = dict(((n, (r, i)) for n, r, i in conn.execute(
            "SELECT p.name, p.required, p.identifies FROM event_type_properties p JOIN event_types t "
            "USING (event_type_id) WHERE t.name = 'notes.added'")))
        conn.close()
        self.assertEqual(flags["app"], (1, 0))
        self.assertEqual(flags["note"], (0, 1))
        self.assertEqual(self.insert("g", "--types", '[{"properties": []}]', "--events", "[]")[0], 1)
        self.assertEqual(self.insert("g", "--types", "{}", "--events", "[]")[0], 1)

    def test_a_session_started_here_with_no_message_yet_shows_its_name(self):
        self.name_event("Before it began", channel="fresh")
        started = [{"session_id": "fresh", "gatherer": "g", "cwd": "/tmp", "harness": "claude", "status": "stopped",
                    "created_at": "2026-10-26T00:00:00+00:00"}]
        agent = next(a for g in view_home.home(listed_all(started))["gatherers"] for a in g["agents"] if a["channel"] == "fresh")
        self.assertEqual((agent["events"], agent["name"]), (0, {"text": "Before it began", "by": "user"}))


class DraftedTest(unittest.TestCase):
    def test_what_the_reader_left_unsent_in_the_input_box(self):
        self.assertEqual(drafted(0, "abc"), 3)
        self.assertEqual(drafted(3, "\x7f"), 2)
        self.assertEqual(drafted(3, "\r"), 0)                    # sent
        self.assertEqual(drafted(3, "\x03"), 0)                  # Ctrl+C empties Claude Code's box
        self.assertEqual(drafted(0, "\x1b[A\x1b[B\x1bOP"), 0)    # arrows, a function key: no characters
        self.assertEqual(drafted(0, "\x1b[200~hi\x1b[201~"), 2)  # a paste: its characters
        self.assertEqual(drafted(0, "hi\rthere"), 5)


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class TerminalRenameTest(SessionsBase):
    """Claude Code's /rename, held for the session's terminal and typed there once its turn is over."""

    def typed(self):
        return "".join(x["typed"] for x in self.logged() if "typed" in x)

    def open_terminal(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid, 100, 30)
        self.until(lambda: b"fake terminal" in (self.s.output(sid, -1) or (b"",))[0])
        return sid

    def test_held_while_its_turn_runs_then_typed_once(self):
        sid = self.open_terminal()
        self.assertTrue(self.s.rename(sid, "/rename First"))
        self.assertTrue(self.s.rename(sid, "/rename Night watch"))           # in place of the one held
        self.assertEqual(self.s.rename_due([]), [])                           # mid-turn: not idle
        time.sleep(0.3)
        self.assertNotIn("/rename", self.typed())
        self.assertEqual(self.s.rename_due([sid]), [sid])
        self.until(lambda: "/rename Night watch\x1b[201~\r" in self.typed())  # pasted, then Enter
        self.assertNotIn("First", self.typed())
        self.assertEqual(self.s.rename_due([sid]), [])                        # typed once

    def test_not_over_what_the_reader_is_typing_nor_an_answer(self):
        sid = self.open_terminal()
        self.s.type(sid, "half a messa")
        self.s.rename(sid, "/rename X")
        self.assertEqual(self.s.rename_due([sid]), [])                        # their words would go with it
        self.s.type(sid, "ge\r")                                              # sent: the box is empty
        self.assertEqual(self.s.rename_due([sid]), [sid])
        self.s.rename(sid, "/rename Y")
        self.term(sid).answering = True
        self.assertEqual(self.s.rename_due([sid]), [])

    def test_nothing_held_without_its_terminal(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.assertFalse(self.s.rename(sid, "/rename X"))
        self.assertEqual(self.s.renames, {})


class RenameCallTest(SessionsBase):
    """AgentAPI's rename (what the system tier's agents.rename asks): the event, the harness's store, the terminal."""

    def setUp(self):
        super().setUp()
        self.keeps_log("g")                           # where the name's event is put in
        self.api = LocalAgentAPI(AgentParts(sessions=self.s, hub=Hub()))

    def rename(self, channel, name, **given):
        got = self.api.rename(channel, name, **given)
        return {"name": got.name, "store": got.store, "error": got.error, "terminal": got.terminal}

    def test_the_event_put_in_and_the_record_named(self):
        record = os.path.join(self.tmp.name, "s1.jsonl")
        with open(record, "w") as fh:
            fh.write('{"type":"user"}\n')
        with unittest.mock.patch.object(ClaudeCode, "record_path", lambda self, session, cwd=None, config=None: record):
            got = self.rename("s1", " Night\n watch ", group="g", harness="claude", cwd=self.work)
        self.assertEqual(got, {"name": "Night watch", "store": "named in its record", "error": None, "terminal": False})
        self.assertEqual(self.stored("name"), [("s1", {"text": "Night watch", "by": "user"})])   # in its channel
        self.assertFalse([h for h in self.held() if h[:1] == ["insert"]])                       # no `ag home insert` run
        with open(record) as fh:
            self.assertIn('"customTitle":"Night watch"', fh.read())

    def test_a_harness_store_that_fails_still_keeps_the_name_here(self):
        with unittest.mock.patch.object(ClaudeCode, "record_path", lambda self, session, cwd=None, config=None: None):
            got = self.rename("s1", "x", group="g", harness="claude")
        self.assertEqual((got["store"], got["error"]), (None, "Claude Code's record of the session was not found"))
        got = self.rename("s1", "x", group="g", harness="pi")
        self.assertEqual(got["error"], "Pi keeps no name ag can set")                         # its rules are its adaptor's

    @unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
    def test_a_session_in_the_platform_s_terminal_is_told_once_idle(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid, 100, 30)
        with unittest.mock.patch.object(ClaudeCode, "record_path", lambda self, session, cwd=None, config=None: None):
            got = self.rename(sid, "Keeper", group="g", harness="claude")
        self.assertTrue(got["terminal"])
        def typed():                       # the home, read again as a page's stream asks it: once its terminal is up,
            self.api.home_agents()         # the session is idle, and the name typed
            if not os.path.exists(self.log):                    # (the fake harness not started yet: no log of it)
                return False
            return "/rename Keeper" in "".join(x.get("typed", "") for x in self.logged())
        self.until(typed)


if __name__ == "__main__":
    unittest.main()
