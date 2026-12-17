"""A terminal's first message never typed into a menu, a dialog, or a screen that does not say (runner.py's
`_first_message`, the terminal driver's `at_box` and `watch_ready`) -- nor a message sent before its harness has started,
held then (`_hold_message`) -- on harnesses' starts as recorded live: Codex 0.169.1
offering its update, its screen cleared to draw the menu again when its terminal's size changed (codex 2026-12-07: the
message's Enter, typed then, picked "Update now" and updated the user's Codex), and the empty composer it draws for a
moment between two of its screens; Claude Code 2.1.337's folder-trust question, drawn again at each size; Codex
0.174.0's composer, drawn between two gray rules where its terminal does not say its background's colour (2026-12-07:
read as a dialog, its first message never typed), and filled where it does."""

import io
import json
import os
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution.harnesses.base import Box  # noqa: E402
from lighthouse.agents.execution.runtime import runner, sessions  # noqa: E402
from lighthouse.agents.execution.runtime.drivers import terminal  # noqa: E402
from lighthouse.agents.execution.runtime.errors import NotAtBox  # noqa: E402
from lighthouse.agents.model.ports import Contributions, ToolServer  # noqa: E402
from lighthouse.utils.terminal.screen import Screen  # noqa: E402
from test_platform_sessions import FakeContributions, SessionsBase  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lighthouse", "agents", "execution",
                        "harnesses")
TOOLS = [ToolServer("ag-apps", "http://127.0.0.1:9/mcp/0123456789abcdef")]


def recorded(name):
    """A harness's start as recorded live (<harness>/tests/menus/<name>.json: each event ["size", t, cols, rows],
    ["out", t, what it printed, latin-1] or ["keys", t, what was typed])."""
    with open(os.path.join(FIXTURES, name.split("-")[0], "tests", "menus", name + ".json"), encoding="utf-8") as fh:
        return json.load(fh)["events"]


def term(harness, cols=120, rows=32):
    t = terminal.Terminal(0, -1, io.StringIO(), cols=cols, rows=rows)
    t.harness, t.group, t.session_id = harness, "g", "s1"
    return t


def play(t, events, gap=0.0):
    """`events` as its reader takes them (`take`): each piece printed, the screen made each size -- `gap` seconds
    between two pieces, as a reader across a link gets them. -> each piece's screen, as `box` read it."""
    seen = []
    for kind, _at, *rest in events:
        if kind == "size":
            t.sized(*rest)
        elif kind == "out":
            t.take(rest[0].encode("latin-1"))
            seen.append(t.box())
            time.sleep(gap)
    return seen


def first(events, harness, shows, start=0):
    """Where in `events`, from `start`, a screen they draw first shows `shows`: True for a box blank ("cleared"), else
    a Box -- read on a terminal of its own, from the first event on."""
    for i in range(start, len(events)):
        if events[i][0] != "out":
            continue
        t = term(harness)
        play(t, events[:i + 1])
        with t.screen_lock:
            blank = not any(line.strip() for line in t.screen.lines())
        if (blank if shows is True else t.box() == shows):
            return i
    raise AssertionError(f"no {shows} in them")


def at_box(t, harness):
    """`at_box` looked at once (BOX_SETTLE 0): False/True/None, or the NotAtBox it raises."""
    with mock.patch.object(terminal, "BOX_SETTLE", 0):
        try:
            return t.at_box(SimpleNamespace(harness=harness, group="g", id="s1"))
        except NotAtBox as exc:
            return exc


class Waiting:
    """A runner's `_first_message` on the terminal `t` (its tools listed since its start), on a thread of its own: what it
    pastes kept in `pasted`. Its waits made short: READY_SECONDS 0.3, TOOLS_WAIT 0.3, BOX_POLL 0.02."""

    def __init__(self, t, harness, tools=TOOLS):
        self.t, self.pasted = t, []
        t.paste = lambda text, clear=False: self.pasted.append((text, clear))
        row = SimpleNamespace(harness=harness, group="g", id="s1", session=lambda: "s1")
        self.runner = runner.Runner.__new__(runner.Runner)          # its runner's methods, the rest stood in for
        self.runner.terminal, self.runner.lock, self.runner.sent = t, threading.RLock(), []
        self.runner.later, self.runner.unsent, self.runner.closing = [], [], False
        self.runner.row = lambda: row
        # (its tools listed as it started: what these tests look at is its message box, not its tools)
        self.runner.registry = SimpleNamespace(contributions=SimpleNamespace(listed=lambda s, x: t.since))
        t.draining, t.first = True, "hello"                        # (as `open_terminal` starts it)
        t.tools, t.gate = ("waiting", list(tools)) if tools else ("none", None)
        self.patches = [mock.patch.object(terminal, "READY_SECONDS", 0.3), mock.patch.object(runner, "TOOLS_WAIT", 0.3),
                        mock.patch.object(runner, "BOX_POLL", 0.02), mock.patch.object(terminal, "BOX_SETTLE", 0.05)]
        for p in self.patches:
            p.start()
        self.thread = threading.Thread(target=runner.Runner._first_message, args=(self.runner, t, "hello"),
                                       daemon=True)
        self.thread.start()

    def stop(self):
        self.t.exited = 0
        self.thread.join(timeout=5)
        for p in self.patches:
            p.stop()


class ScreenTest(unittest.TestCase):
    """A synchronized update (mode 2026) as the screen keeps it: a frame half drawn until it ends."""

    def test_drawing_until_it_ends(self):
        s = Screen(20, 5)
        self.assertFalse(s.drawing())
        s.feed(b"\x1b[?2026h\x1b[1;1H\x1b[J")
        self.assertTrue(s.drawing())
        s.feed(b"\x1b[?2026h")                                   # again: from the first
        self.assertTrue(s.drawing())
        s.feed(b"hi\x1b[?2026l")
        self.assertFalse(s.drawing())

    def test_one_left_open_is_shown(self):
        s = Screen(20, 5)
        s.feed(b"\x1b[?2026h")
        self.assertFalse(s.drawing(most=0))


class AtBoxTest(unittest.TestCase):
    """What a message typed now would go into, on each piece of a recorded start."""

    def test_codex_s_update_menu_drawn_again_at_a_new_size(self):
        t = term("codex")
        events = recorded("codex-update-resize")
        cut = next(i for i, e in enumerate(events) if e[0] == "size" and e[1] > 0)
        boxes = play(t, events[:cut])
        self.assertIn(Box.EMPTY, boxes)                          # its composer a moment, as it starts
        self.assertEqual(boxes[-1], Box.AWAY)                    # then its update menu
        self.assertEqual(t.shown["title"], "Update available · 0.169.1 → 0.174.0")
        steps = []
        for e in events[cut:]:                                   # made 140x40: its screen cleared, the menu drawn again
            play(t, [e])
            if e[0] == "out":
                with t.screen_lock:
                    blank = not any(line.strip() for line in t.screen.lines())
                steps.append((blank, t.drawing(), at_box(t, "codex")))
        self.assertIn((True, True), [(blank, drawing) for blank, drawing, _ in steps])   # the moment that typed it in
        for _blank, _drawing, got in steps:
            self.assertIsInstance(got, NotAtBox)                 # never its box: blank, half drawn, or the menu
        self.assertIn("dialog, menu or question", str(steps[-1][2]))

    def test_a_blank_screen_is_not_its_box(self):
        t = term("codex")
        got = at_box(t, "codex")
        self.assertIsInstance(got, NotAtBox)
        self.assertIn("has not drawn its message box yet", str(got))

    def test_a_screen_that_cannot_be_read_is_refused(self):
        t = term("codex")
        t.screen = None
        got = at_box(t, "codex")
        self.assertIsInstance(got, NotAtBox)
        self.assertIn("could not be read", str(got))

    def test_a_harness_with_no_rule_for_its_box_does_not_say(self):
        self.assertIsNone(at_box(term("pi"), "pi"))

    def test_claude_code_s_trust_question_drawn_again_at_each_size(self):
        t = term("claude")
        seen = []
        for e in recorded("claude-trust-resize"):
            play(t, [e])
            if e[0] == "out":
                seen.append(at_box(t, "claude"))
        for got in seen:
            self.assertIsInstance(got, NotAtBox)
        self.assertEqual(t.shown["options"], ["No, exit", "Yes, I trust this folder"])


    def test_codex_0174_s_composer_between_its_rules(self):
        t = term("codex")
        events = recorded("codex-0174-idle-resize")
        cut = next(i for i, e in enumerate(events) if e[0] == "size" and e[1] > 0)
        play(t, events[:cut])
        with t.screen_lock:
            rows = [line for line in t.screen.lines() if line.strip()]
        at = next(i for i, line in enumerate(rows) if line.startswith("› Ask Codex"))
        self.assertTrue(rows[at - 1].startswith("────") and rows[at + 1].startswith("────"))   # a rule over and under it
        self.assertEqual(t.box(), Box.EMPTY)
        self.assertIs(at_box(t, "codex"), False)                 # nothing typed in it to clear
        play(t, events[cut:])                                    # made 140x40: cleared, drawn again
        self.assertEqual(t.box(), Box.EMPTY)

    def test_codex_0174_s_composer_with_words_typed_in_it(self):
        t = term("codex")
        play(t, recorded("codex-0174-typed"))                    # two rows of words, its rule under them
        self.assertEqual(t.box(), Box.HOLDS)
        got = at_box(t, "codex")
        self.assertIsInstance(got, NotAtBox)
        self.assertIn("unsent text", str(got))

    def test_codex_0174_s_composer_filled_where_its_terminal_says_its_colours(self):
        t = term("codex")
        events = recorded("codex-0174-background")
        keys = next(e[1] for e in events if e[0] == "keys")
        boxes = play(t, [e for e in events if e[1] < keys])
        with t.screen_lock:
            self.assertFalse(any(line.strip().startswith("────") for line in t.screen.lines()))   # no rules: a blank row
        self.assertEqual(boxes[-1], Box.EMPTY)                   #   under it, as 0.169.1's
        play(t, [e for e in events if e[1] >= keys])
        self.assertEqual(t.box(), Box.HOLDS)

    def test_codex_0174_s_update_menu_drawn_again_at_a_new_size(self):
        t = term("codex")
        events = recorded("codex-0174-update-resize")
        seen = []
        for e in events:
            play(t, [e])
            if e[0] == "out" and t.shown is not None:
                seen.append(at_box(t, "codex"))
        self.assertEqual(t.shown["title"], "Update available · 0.174.0 → 0.175.0")
        self.assertEqual(t.shown["restarts"], [0])
        self.assertTrue(seen)
        for got in seen:
            self.assertIsInstance(got, NotAtBox)


class ReadyTest(unittest.TestCase):
    """`watch_ready`: its box counted from when it was seen, read before it is said."""

    def test_a_menu_after_a_composer_seen_long_ago(self):
        t = term("codex")
        events = recorded("codex-update-resize")
        cleared = first(events, "codex", True, first(events, "codex", Box.EMPTY))
        play(t, events[:cleared])                                # its composer, as long as it shows
        t.watch_ready()
        t.box_seen -= 10                                         # seen long ago, nothing read since
        play(t, [e for e in events[cleared:] if e[1] < 1])       # then its update menu
        t.watch_ready()
        self.assertFalse(t.ready)
        self.assertEqual(t.box_seen, 0.0)


class FirstMessageTest(unittest.TestCase):
    """Its first message, typed only once its harness has started and its box has the keys."""

    def waiting(self, harness):
        t = term(harness)
        w = Waiting(t, harness)
        self.addCleanup(w.stop)
        return t, w

    def test_not_into_codex_s_update_menu_drawn_again(self):
        t, w = self.waiting("codex")
        events = recorded("codex-update-resize")
        cut = next(i for i, e in enumerate(events) if e[0] == "size" and e[1] > 0)
        play(t, events[:cut])
        time.sleep(0.8)                                          # past TOOLS_WAIT and READY_SECONDS at its menu
        play(t, events[cut:], gap=0.15)                          # made another size: cleared, the menu again, as a link
        time.sleep(0.5)                                          #   brings it, a piece at a time
        self.assertEqual(w.pasted, [])

    def test_not_into_the_screen_after_codex_s_composer_of_a_moment(self):
        t, w = self.waiting("codex")
        events = recorded("codex-skip-next")
        keys = next(i for i, e in enumerate(events) if e[0] == "keys")
        play(t, events[:keys])                                   # its update menu
        time.sleep(0.8)
        composer = first(events, "codex", Box.EMPTY, keys)
        play(t, events[keys:composer + 1])                       # "Skip": its composer, empty, with the keys
        time.sleep(0.1)                                          #   a moment (3 ms when recorded)
        play(t, events[composer + 1:])                           # then its next screen (signing in)
        time.sleep(0.8)
        self.assertEqual(w.pasted, [])

    def test_typed_once_its_composer_stays(self):
        t, w = self.waiting("codex")
        events = recorded("codex-skip-next")
        keys = next(i for i, e in enumerate(events) if e[0] == "keys")
        play(t, events[:keys])
        time.sleep(0.5)
        composer = first(events, "codex", Box.EMPTY, keys)
        play(t, events[keys:composer + 1])                       # its composer, staying
        deadline = time.time() + 5
        while not w.pasted and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(w.pasted, [("hello", False)])
        self.assertTrue(t.ready)

    def test_not_into_claude_code_s_trust_question(self):
        t, w = self.waiting("claude")
        events = recorded("claude-trust-resize")
        play(t, events[:3])
        time.sleep(0.8)
        play(t, events[3:], gap=0.1)
        time.sleep(0.5)
        self.assertEqual(w.pasted, [])

    def test_typed_once_codex_0174_s_composer_stays(self):
        t, w = self.waiting("codex")
        events = recorded("codex-0174-idle-resize")
        play(t, [e for e in events if e[1] < 3])                 # its composer between its rules, staying
        deadline = time.time() + 5
        while not w.pasted and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(w.pasted, [("hello", False)])
        self.assertTrue(t.ready)

    def test_not_into_codex_0174_s_update_menu_drawn_again(self):
        t, w = self.waiting("codex")
        events = recorded("codex-0174-update-resize")
        cut = next(i for i, e in enumerate(events) if e[0] == "size" and e[1] > 0)
        play(t, events[:cut])
        time.sleep(0.8)
        play(t, events[cut:], gap=0.15)
        time.sleep(0.5)
        self.assertEqual(w.pasted, [])

    def noted(self, t):
        return [line for line in t.log.getvalue().splitlines() if "no message box its harness's rules know" in line]

    def test_a_screen_with_neither_a_box_nor_a_menu_it_knows_noted_once(self):
        with mock.patch.object(runner, "UNSEEN_NOTE", 0.4):
            t, w = self.waiting("codex")
            play(t, recorded("codex-skip-next"))                 # to its sign-in screen, which is no menu of its rules
            time.sleep(1.2)
        self.assertEqual(w.pasted, [])
        noted = self.noted(t)
        self.assertEqual(len(noted), 1)
        self.assertIn("its first message waits", noted[0])
        self.assertIn("Use an API key or another provider | Press enter to continue", noted[0])   # its last rows

    def test_a_screen_still_blank_noted_so(self):
        with mock.patch.object(runner, "UNSEEN_NOTE", 0.3):
            t, w = self.waiting("codex")
            time.sleep(0.8)
        self.assertEqual(w.pasted, [])
        noted = self.noted(t)
        self.assertEqual(len(noted), 1)
        self.assertIn("its screen is blank", noted[0])

    def test_a_menu_noted_as_before_not_as_unknown(self):
        with mock.patch.object(runner, "UNSEEN_NOTE", 0.3):
            t, w = self.waiting("codex")
            play(t, recorded("codex-0174-update-resize"))
            time.sleep(0.8)
        self.assertEqual(w.pasted, [])
        self.assertEqual(self.noted(t), [])
        self.assertIn("its first message waits: its terminal shows 'Update available · 0.174.0 → 0.175.0'",
                      t.log.getvalue())

    def test_a_harness_with_no_rule_for_its_box_as_before(self):
        t, w = self.waiting("pi")                                # its screen says nothing: typed once its tools are
        deadline = time.time() + 5                               # there, or TOOLS_WAIT on
        while not w.pasted and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(w.pasted, [("hello", False)])


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class HeldTest(SessionsBase):
    """A message sent to an open terminal before its harness has started -- its box not yet with the keys a moment,
    being drawn, at a menu it shows as it starts -- or while one before it waits to be typed: held, typed in order once
    it has started (runner.py's `_hold_message`); taken back by a key that stops a turn -- the first message too, while
    it waits -- and Esc then not typed while its harness has not started (at Claude Code's folder trust it quits); not
    sent if its terminal ends first, unless its harness ended to update itself. The fake draws Claude Code's box, empty."""

    AT = "http://127.0.0.1:9/mcp/0123456789abcdef"

    def setUp(self):
        super().setUp()
        self.chat(None)

    def typed(self):
        return "".join(x.get("typed", "") for x in self.logged()) if os.path.exists(self.log) else ""

    def opened(self):
        """A session with its terminal open, its box drawn, its harness not started yet (`ready`)."""
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid, 100, 30)
        self.until(lambda: self.term(sid) is not None and self.term(sid).box() == Box.EMPTY)
        self.assertFalse(self.term(sid).ready)
        return sid

    def shows(self, sid, data):
        t = self.term(sid)
        with t.screen_lock:
            t.screen.feed(data)

    def noted(self, sid, words):
        def got():
            with open(sessions.log_path(sid)) as fh:
                return words in fh.read()
        self.until(got)

    def sent(self, sid):
        """What Chat's view has as sent and not yet had (the runner's `sent`)."""
        return [m.text for m in self.s.runners[sid].sent]

    def test_held_then_typed_once_it_has_started(self):
        sid = self.opened()
        self.s.send(sid, "early")                            # not refused, not typed yet
        self.assertNotIn("early", self.typed())
        self.assertEqual(self.term(sid).held, ["early"])
        self.assertIn("early", self.sent(sid))
        self.until(lambda: "\x1b[200~early\x1b[201~\r" in self.typed())
        self.assertTrue(self.term(sid).ready)
        self.noted(sid, "a held message sent")

    def test_held_at_a_menu_as_it_starts_refused_at_one_once_started(self):
        sid = self.opened()
        self.shows(sid, b"\x1b[?25l")                       # a menu it shows as it starts has the keys
        self.s.send(sid, "early")
        time.sleep(1.5)
        self.assertNotIn("early", self.typed())
        self.shows(sid, b"\x1b[?25h")                       # answered: its box
        self.until(lambda: "\x1b[200~early\x1b[201~\r" in self.typed())
        self.until(lambda: not self.term(sid).draining)
        self.shows(sid, b"\x1b[?25l")                       # a dialog, once started: another's message refused, as
        with self.assertRaises(sessions.NotAtBox):          # before
            self.s.send(sid, "later", sender={"kind": "actor", "id": "a2"})
        self.assertEqual(self.term(sid).held, [])
        self.s.send(sid, "mine")                            # the user's own held, where no rule reads what has the keys
        self.assertEqual(self.term(sid).held, ["mine"])     # (a panel made for it: test_terminal_panels.py)
        self.shows(sid, b"\x1b[?25h")
        self.until(lambda: "\x1b[200~mine\x1b[201~\r" in self.typed())

    def test_in_order_after_its_first_message(self):
        given = FakeContributions(Contributions(tools=[ToolServer("fake-tools", self.AT)]))
        self.s.contributions = given
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "first")                            # opens its terminal: typed once its tools are listed
        self.until(lambda: self.term(sid) is not None and self.term(sid).box() == Box.EMPTY)
        self.s.send(sid, "second")
        self.ready(sid)
        time.sleep(0.3)
        self.assertEqual(self.typed(), "")                   # neither, its tools not listed
        given.list_tools(self.AT)
        self.until(lambda: self.typed() == "\x1b[200~first\x1b[201~\r\x1b[200~second\x1b[201~\r")

    def test_esc_before_it_has_started_takes_back_what_is_held_and_is_not_typed(self):
        sid = self.opened()
        self.shows(sid, b"\x1b[?25l")                       # a screen it shows as it starts has the keys
        self.s.send(sid, "early")
        self.s.type(sid, "\x1b")
        self.noted(sid, "1 waiting message not sent: a key that stops a turn was typed from the page")
        self.noted(sid, "Esc typed from the page before its harness started: not typed")
        self.assertEqual((self.term(sid).held, self.sent(sid)), ([], []))
        self.shows(sid, b"\x1b[?25h")                       # answered from its card: its box
        self.ready(sid)
        time.sleep(0.5)
        self.assertEqual(self.typed(), "")                   # neither the message nor the Esc
        self.s.type(sid, "\x1b")                             # once started: typed, as before
        self.until(lambda: self.typed() == "\x1b")

    def test_esc_typed_once_it_has_started_quiet_at_its_box_since(self):
        """Its box drawn READY_SECONDS ago, nothing printed since -- as a harness idle at its box -- so nothing it
        printed has read it started: the Esc reads it again (`at_start`), and goes in."""
        sid = self.opened()
        time.sleep(terminal.READY_SECONDS + 0.2)
        self.assertFalse(self.term(sid).ready)               # (not read since it drew its box)
        self.s.type(sid, "\x1b")
        self.until(lambda: self.typed() == "\x1b")

    def test_esc_takes_back_its_first_message_while_it_waits(self):
        given = FakeContributions(Contributions(tools=[ToolServer("fake-tools", self.AT)]))
        self.s.contributions = given
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "first")                            # typed once its tools are listed
        self.until(lambda: self.term(sid) is not None and self.term(sid).box() == Box.EMPTY)
        self.s.send(sid, "second")                           # held behind it
        self.ready(sid)
        self.s.type(sid, "\x1b")                             # started: the Esc goes in, both taken back
        self.noted(sid, "2 waiting messages not sent: a key that stops a turn was typed from the page")
        self.assertEqual((self.term(sid).first, self.term(sid).held, self.sent(sid)), (None, [], []))
        given.list_tools(self.AT)
        self.until(lambda: not self.term(sid).draining)
        time.sleep(0.5)
        self.assertEqual(self.typed(), "\x1b")

    def test_esc_before_it_has_started_takes_back_its_first_message(self):
        given = FakeContributions(Contributions(tools=[ToolServer("fake-tools", self.AT)]))
        self.s.contributions = given
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "first")
        self.until(lambda: self.term(sid) is not None and self.term(sid).box() == Box.EMPTY)
        self.assertFalse(self.term(sid).ready)
        self.s.type(sid, "\x1b")
        self.noted(sid, "1 waiting message not sent: a key that stops a turn was typed from the page")
        given.list_tools(self.AT)
        self.ready(sid)
        self.until(lambda: not self.term(sid).draining)
        time.sleep(0.5)
        self.assertEqual(self.typed(), "")                   # neither the message nor the Esc

    def test_esc_after_a_message_on_its_command_line_never_typed_at_a_screen_it_starts_on(self):
        """No tools to wait for: its message on its command line, an Esc held until its turn has begun (`unsent`) --
        which, at a screen it shows as it starts past the hold, never comes: the Esc not typed then either."""
        with mock.patch.object(terminal, "HOLD_MAX", 0.6):
            sid = self.s.create("g", self.work, harness="claude").id
            self.s.send(sid, "hello")
            self.until(lambda: self.term(sid) is not None and self.term(sid).box() == Box.EMPTY)
            self.shows(sid, b"\x1b[?25l")                   # its folder-trust question, say
            self.s.type(sid, "\x1b")
            self.noted(sid, "Esc typed from the page before its harness started: not typed")
            time.sleep(0.3)
            self.assertNotIn("\x1b", self.typed())

    def test_its_terminal_ending_first(self):
        sid = self.opened()
        self.s.send(sid, "early")
        self.term(sid).write(b"\x04")                       # it ends
        self.until(lambda: self.term(sid) is None)
        self.noted(sid, "1 waiting message not sent: its terminal ended")
        self.assertNotIn("early", self.sent(sid))

    def test_carried_to_the_terminal_its_update_starts_again(self):
        sid = self.opened()
        t = self.term(sid)
        t.restart = True                                     # (a pick of "Update now": `_pick`)
        self.s.send(sid, "early")
        t.write(b"\x04")                                    # it ends, as codex does once its update ran
        self.until(lambda: self.term(sid) is not None and self.term(sid) is not t)
        self.until(lambda: "\x1b[200~early\x1b[201~\r" in self.typed())
        self.noted(sid, "a held message sent")


if __name__ == "__main__":
    unittest.main()
