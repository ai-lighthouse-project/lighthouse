"""The menus a harness shows in its terminal as it starts, before its message box (an update it offers, a folder to
trust, a project's MCP server): read off its screen (harness_kit's `menu_shown`), shown in Chat as an ask, picked from
the page (sessions.py's `_pick`), and the harness started again after one it ends on to update itself."""

import json
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.execution.harnesses import AnswerError  # noqa: E402
from lighthouse.agents.execution.harnesses.base import at_option, menu_of  # noqa: E402
from lighthouse.agents.execution.harnesses.claude.terminal import MENU_FOOT as CLAUDE_FOOT  # noqa: E402
from lighthouse.utils.terminal.screen import Screen  # noqa: E402
import chat_backend  # noqa: E402
from lighthouse.agents.model import status as status_words
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents.knowledge.agents import home as view_home
from lighthouse.agents.knowledge.state import status as view_status
from lighthouse.agents.execution.runtime import sessions  # noqa: E402
from lighthouse.agents.execution.runtime.drivers import terminal  # noqa: E402
from test_platform_sessions import SessionsBase  # noqa: E402
import typed_asks  # noqa: E402
from session_rows import listed, listed_all  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lighthouse", "agents", "execution", "harnesses")
UP, DOWN, ENTER = "\x1b[A", "\x1b[B", "\r"


def fixture(name):
    """A recorded startup screen's rows (<harness>/tests/menus/<name>.txt: what the harness drew, 110 x 34)."""
    harness = {"agy": "agy", "claude": "claude", "codex": "codex"}[name.split("-")[0]]
    with open(os.path.join(FIXTURES, harness, "tests", "menus", name + ".txt"), encoding="utf-8") as fh:
        return fh.read().rstrip("\n")


def screen_of(name, cursor_shown=False):
    """A recorded startup screen, as its terminal shows it: its cursor hidden, as while a menu has the keys."""
    screen = Screen(110, 34)
    screen.feed((("\x1b[?25h" if cursor_shown else "\x1b[?25l") + fixture(name).replace("\n", "\r\n")).encode())
    return screen


def played(name):
    """A recorded start (<harness>/tests/menus/<name>.json: each event ["size", t, cols, rows], ["out", t, what it
    printed, latin-1]), drawn as its terminal drew it, at each size."""
    harness = {"agy": "agy", "claude": "claude", "codex": "codex"}[name.split("-")[0]]
    with open(os.path.join(FIXTURES, harness, "tests", "menus", name + ".json"), encoding="utf-8") as fh:
        events = json.load(fh)["events"]
    screen = None
    for kind, _at, *rest in events:
        if kind == "size":
            screen = Screen(*rest) if screen is None else screen
            screen.resize(*rest)
        elif kind == "out" and screen is not None:
            screen.feed(rest[0].encode("latin-1"))
    return screen


def menu(cursor=0, **extra):
    """Codex's update offer as its screen shows it (menu_shown's), marked a menu (sessions.py's `_shown`)."""
    return {"title": "Update available · 0.164.0 → 0.169.0", "question": "",
            "lines": ["Release notes: https://github.com/openai/codex/releases/latest"],
            "options": ["Update now (runs `npm install -g @openai/codex`)", "Skip", "Skip until next version"],
            "cursor": cursor, "restarts": [0], "menu": True, **extra}


class ReadTest(unittest.TestCase):
    """Each harness's startup menus, as recorded live (Claude Code 2.1.326, Codex 0.164.0, Antigravity 1.5.8)."""

    def shown(self, harness, name):
        return harnesses.get(harness).menu_shown(screen_of(name))

    def test_codex_s_update_offer_and_folder_trust(self):
        self.assertEqual(self.shown("codex", "codex-update"), {k: v for k, v in menu().items() if k != "menu"})
        got = self.shown("codex", "codex-trust")
        self.assertEqual((got["title"], got["options"], got["cursor"], got["restarts"]),
                         ("Folder access", ["Trust and continue", "Quit"], 0, []))
        self.assertEqual(got["lines"][0], "/tmp/w/cx")
        self.assertTrue(got["lines"][1].startswith("Trust this folder? Codex can read") and
                        got["lines"][1].endswith("Your trust decision will be saved."))    # its wrapped rows joined

    def test_codex_0174_s_folder_trust_its_keys_in_three_parts(self):
        got = harnesses.get("codex").menu_shown(played("codex-0174-trust"))    # "enter continue · esc back · ⌃c quit"
        self.assertEqual((got["title"], got["options"], got["cursor"], got["restarts"]),
                         ("Folder access", ["Trust and continue", "Back to Agent Command Center"], 0, []))
        self.assertTrue(got["lines"][0].startswith("/tmp/recorded/gitwork-"))

    def test_codex_0174_s_update_offer(self):
        got = harnesses.get("codex").menu_shown(played("codex-0174-update-resize"))
        self.assertEqual((got["title"], got["options"], got["restarts"]),
                         ("Update available · 0.174.0 → 0.175.0",
                          ["Update now (runs `npm install -g @openai/codex`)", "Skip", "Skip until next version"], [0]))

    def test_claude_code_s_folder_trust_and_mcp_server(self):
        got = self.shown("claude", "claude-trust")
        self.assertEqual((got["title"], got["options"], got["cursor"], got["question"]),
                         ("Accessing workspace:", ["No, exit", "Yes, I trust this folder"], 0, ""))
        self.assertEqual(got["lines"][-2:], ["Claude Code'll be able to read, edit, and execute files here.", "Security guide"])
        got = self.shown("claude", "claude-mcp")
        self.assertEqual((got["title"], got["cursor"], len(got["options"])), ("New MCP server found in this project: demo", 2, 3))
        self.assertEqual(got["options"][2], "Continue without using this MCP server")
        got = self.shown("claude", "claude-trust-347")           # 2.1.347: its keys in lower case
        self.assertEqual((got["title"], got["options"], got["cursor"]),
                         ("Accessing workspace:", ["No, exit", "Yes, I trust this folder"], 0))
        self.assertIsNone(harnesses.get("claude").permission_shown(screen_of("claude-trust-347")))

    def test_antigravity_s_folder_trust_and_sign_in(self):
        got = self.shown("antigravity", "agy-trust")
        self.assertEqual((got["title"], got["question"], got["options"]),
                         ("Accessing workspace:", "Do you trust the contents of this project?", ["Yes, I trust this folder", "No, exit"]))
        got = self.shown("antigravity", "agy-login")              # its logo, no letter in it, left out
        self.assertEqual((got["title"], got["lines"], got["options"]),
                         ("Welcome to the Antigravity CLI. You are currently not signed in.", ["Select login method:"],
                          ["Google OAuth", "Use a Google Cloud project"]))

    def test_not_a_menu(self):
        self.assertIsNone(harnesses.get("codex").menu_shown(screen_of("codex-update", cursor_shown=True)))  # its box has the keys
        self.assertIsNone(harnesses.get("claude").menu_shown(screen_of("codex-update")))   # another harness's
        foot = harnesses.get("claude")
        permission = Screen(100, 20)                             # its permission dialog: "Esc to cancel" alone, numbered
        permission.feed("\x1b[?25l".encode() + "\r\n".join(["─" * 60, " Bash command", " Do you want to proceed?",
                                                               " ❯ 1. Yes", "   2. No", "", " Esc to cancel"]).encode())
        self.assertIsNone(foot.menu_shown(permission))
        self.assertIsNotNone(foot.permission_shown(permission))
        rows = ["─" * 40, " Pick one", " ❯ A", "   B", "Some line", "", " Enter to confirm · Esc to cancel"]
        self.assertIsNone(menu_of(rows, "❯", CLAUDE_FOOT))   # a row not an option among them
        rows = ["─" * 40, " Pick one", " ❯ A", "   B", "", " Enter to confirm · Esc to cancel"]
        self.assertEqual(menu_of(rows, "❯", CLAUDE_FOOT)["options"], ["A", "B"])

    def test_the_keys_that_pick_an_option(self):
        h = harnesses.get("codex")
        self.assertEqual(h.pick_keys(menu(), 1), [DOWN, at_option(1), ENTER])
        self.assertEqual(h.pick_keys(menu(cursor=2), 0), [UP, UP, at_option(0), ENTER])
        self.assertEqual(h.pick_keys(menu(cursor=1), 1), [at_option(1), ENTER])
        for bad in (3, -1, None, "1", True):
            with self.assertRaises(AnswerError):
                h.pick_keys(menu(), bad)


class AskTest(unittest.TestCase):
    def test_the_ask_a_menu_becomes(self):
        shown = {**menu(), "since": 100.0}
        self.assertIsNone(view_status.shown_ask(shown, "codex", now=100.5))
        got = view_status.shown_ask(shown, "codex", now=101.5)
        self.assertEqual({k: got[k] for k in ("kind", "title", "said", "options", "cursor", "menu", "restarts", "at")},
                         {"kind": "dialog", "title": menu()["title"], "said": "", "options": menu()["options"], "cursor": 0,
                          "menu": True, "restarts": [0], "at": 100.0})

    @mock.patch.object(agent_records, 'answer_given', lambda *a: None)          # no gatherer's database read
    def test_the_list_waits_on_it_before_anything_was_recorded(self):
        def status(shown, status="terminal"):
            g = [{"name": "g", "agents": [], "last": None}]
            view_home.with_started(g, [listed({"session_id": "c", "gatherer": "g", "cwd": "/", "harness": "codex", "pid": 1,
                                           "created_at": "2026-11-17T00:00:00+00:00", "status": status, "kept": 0,
                                           "shown": shown})])
            a = g[0]["agents"][0]                     # (the read's Entry: records.py's)
            return a.status, (a.asking or {}).get("title")
        self.assertEqual(status({**menu(), "since": time.time() - 5}), (status_words.ASKING, menu()["title"]))
        self.assertEqual(status(None), (status_words.IDLE, None))
        self.assertEqual(status({**menu(), "since": time.time()}), (status_words.IDLE, None))     # not a moment yet
        self.assertEqual(status({**menu(menu=False), "since": time.time() - 5})[0], status_words.IDLE)   # a permission no hook
        #                                                                                 reported: only while it runs

    @mock.patch.object(agent_records, 'answer_given', lambda *a: None)
    def test_a_message_its_harness_has_not_taken_yet_is_at_work(self):
        """As Chat shows it ("Working…"): no Idle between the menu answered and its harness taking the message."""
        now = time.time()

        def status(**session):
            g = [{"name": "g", "agents": [], "last": None}]
            view_home.with_started(g, [listed({"session_id": "c", "gatherer": "g", "cwd": "/", "harness": "codex", "pid": 1,
                                           "created_at": "2026-11-17T00:00:00+00:00", "status": "terminal", "kept": 0,
                                           "terminal": True, **session})], now=now)
            return g[0]["agents"][0].status           # (the read's Entry: records.py's)
        sent = [{"cid": "c1", "text": "hi", "at": now - 3}]
        late = [{"cid": "c1", "text": "hi", "at": now - 20}]
        self.assertEqual(status(sent=sent), status_words.RUNNING)
        self.assertEqual(status(sent=sent, terminal=False), status_words.IDLE)              # no terminal of the platform's
        self.assertEqual(status(sent=late), status_words.IDLE)                              # not seen this long: not at work
        self.assertEqual(status(sent=late, answer={"call": "dialog:x", "at": now - 2}), status_words.RUNNING)  # held behind a
        #                                                                             menu answered a moment ago
        self.assertEqual(status(sent=sent, shown={**menu(), "since": now - 2}), status_words.ASKING)
        self.assertEqual(status(), status_words.IDLE)

    def test_chat_waits_on_it_with_the_message_it_holds_back(self):
        session = {"shown": {**menu(), "since": time.time() - 5}, "harness": "codex",
                   "sent": [{"cid": "c1", "text": "hi", "at": time.time() - 6}]}
        got = chat_backend.view(None, "c", session)                                  # (Chat's backend's view)
        self.assertEqual((got["current"]["state"], got["current"]["turn"], got["current"]["asking"]["title"], got["opening"]["text"]),
                         ("asking", "opening", menu()["title"], "hi"))
        got = chat_backend.view(None, "c", dict(session, shown=None))
        self.assertEqual(got["current"]["state"], "opening")


class WatchTest(SessionsBase):
    """Menus read off a terminal's screen as it starts, until its message box has had the keys READY_SECONDS."""

    def term(self, harness, screen):
        t = terminal.Terminal(0, -1, open(os.devnull, "w"))
        self.addCleanup(t.log.close)
        t.harness, t.gatherer, t.screen = harness, "g", screen
        return t

    def test_read_until_its_box_has_had_the_keys(self):
        t = self.term("codex", screen_of("codex-update"))
        t.watch_shown()
        self.assertEqual((t.shown["title"], t.shown["menu"], t.ready), (menu()["title"], True, False))
        box = "\x1b[2J\x1b[H\x1b[?25h› \r\n\r\n  status\x1b[2A\x1b[3G"       # its composer, empty, with the keys
        t.screen.feed(box.encode())
        with mock.patch.object(terminal, "READY_SECONDS", 0.1):
            t.watch_shown()
            self.assertIsNone(t.shown)
            self.assertFalse(t.ready)                            # a moment's composer: not started yet
            time.sleep(0.15)
            t.watch_shown()
        self.assertTrue(t.ready)
        t.screen.feed(("\x1b[2J\x1b[H\x1b[?25l" + fixture("codex-trust").replace("\n", "\r\n")).encode())
        t.watch_shown()
        self.assertIsNone(t.shown)                               # a menu once started: the reader's own

    def test_a_moment_s_composer_between_two_menus(self):
        t = self.term("codex", screen_of("codex-update"))
        t.watch_shown()
        t.screen.feed("\x1b[2J\x1b[H\x1b[?25h› \r\n\r\n  status\x1b[2A\x1b[3G".encode())
        t.watch_shown()
        t.screen.feed(("\x1b[2J\x1b[H\x1b[?25l" + fixture("codex-trust").replace("\n", "\r\n")).encode())
        t.watch_shown()
        self.assertEqual((t.shown["title"], t.ready), ("Folder access", False))


class PickTest(SessionsBase):
    """An option picked from the page, typed into the platform's terminal for the session (the fake ag echoes each
    read); the menu its screen shows, stood in for (`_shown`)."""

    def typed(self):
        return [x["typed"] for x in self.logged() if "typed" in x]

    def started(self, prompt=None):
        sid = self.s.create("g", self.work, harness="codex").id
        self.s.terminal(sid, 100, 30, prompt=prompt)
        self.until(lambda: "fake terminal" in self.s.output(sid, -1)[0].decode("utf-8", "replace"))
        return sid

    def ask(self, **extra):
        return {**view_status.shown_ask({**menu(), "since": time.time() - 2}, "codex"), **extra}

    def screens(self, *shown):
        seen = list(shown)
        return mock.patch.object(terminal.Terminal, "dialog", lambda *a, **k: seen.pop(0) if len(seen) > 1 else seen[0])

    def test_its_cursor_moved_seen_there_then_enter(self):
        sid = self.started()
        with self.screens(menu(), menu(cursor=1)):
            sent = typed_asks.answer(self.s, sid, self.ask(), {"pick": 1})
            self.assertEqual((sent.call, sent.summary), (self.ask()["id"], "Skip"))
            self.until(lambda: "".join(self.typed()) == DOWN + ENTER)
        self.assertFalse(self.term(sid).restart)

    def test_no_enter_where_its_cursor_is_not_on_it(self):
        sid = self.started()
        term = self.term(sid)
        with (
            self.screens(menu(), menu(cursor=0)),
            mock.patch.object(terminal, "DENY_SECONDS", 0.3),
            mock.patch.object(term, "write", wraps=term.write) as write,
        ):
            typed_asks.answer(self.s, sid, self.ask(), {"pick": 2})
            self.until(lambda: not term.answering)
            self.assertEqual(write.call_args_list, [mock.call(DOWN.encode()), mock.call(DOWN.encode())])
        self.until(lambda: "".join(self.typed()) == DOWN + DOWN)

    def test_refused(self):
        sid = self.started()
        with self.screens(None):
            with self.assertRaisesRegex(sessions.SessionError, "no longer shows"):
                typed_asks.answer(self.s, sid, self.ask(), {"pick": 1})
        with self.screens(dict(menu(), title="Folder access")):
            with self.assertRaisesRegex(sessions.SessionError, "no longer shows"):
                typed_asks.answer(self.s, sid, self.ask(), {"pick": 1})
        with self.screens(menu()):
            with self.assertRaises(AnswerError):
                typed_asks.answer(self.s, sid, self.ask(), {"pick": 7})
            self.term(sid).typed = time.time()
            with self.assertRaisesRegex(sessions.SessionError, "typed in the terminal"):
                typed_asks.answer(self.s, sid, self.ask(), {"pick": 1})
        with self.assertRaisesRegex(sessions.SessionError, "doesn't run"):
            typed_asks.answer(self.s, "nope", self.ask(), {"pick": 1})
        self.assertEqual(self.typed(), [])

    def test_an_update_that_ends_it_has_it_started_again_with_its_message(self):
        sid = self.started(prompt="fix the tests")
        first = [x["argv"] for x in self.logged() if "argv" in x]
        self.assertEqual(first[0][-2:], ["--", "fix the tests"])
        with self.screens(menu(), menu()):
            typed_asks.answer(self.s, sid, self.ask(at=time.time()), {"pick": 0})
            self.until(lambda: self.typed() == [ENTER])
        t = self.term(sid)
        self.assertTrue(t.restart)
        t.write(b"\x04")                                # it ends, as codex does once its update ran
        self.until(lambda: len([x for x in self.logged() if "argv" in x]) == 2)
        again = [x["argv"] for x in self.logged() if "argv" in x][1]
        self.assertEqual(again, first[0])                         # as it was started, its message with it
        self.until(lambda: self.term(sid) is not None and self.term(sid) is not t)
        self.assertEqual(self.term(sid).prompt, "fix the tests")

    def test_not_started_again_after_another_end(self):
        sid = self.started(prompt="hi")
        self.term(sid).write(b"\x04")
        self.until(lambda: self.term(sid) is None)
        time.sleep(0.5)
        self.assertEqual(len([x for x in self.logged() if "argv" in x]), 1)


if __name__ == "__main__":
    unittest.main()
