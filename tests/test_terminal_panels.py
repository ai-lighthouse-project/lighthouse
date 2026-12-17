"""A panel made on the fly for what a terminal asks that no rule of its harness reads (the runtime's panels.py; runner.py's
`_want_panel`, `_make_panel`, `_panel_answer`; the terminal driver's `panel`): made once a waiting message has met the
same screen long enough, by one call to the model; shown as a dialog's ask with its options (status.py's `shown_ask`);
answered by the keys its control named; let go of once its screen changes -- and never made where a rule or a record
already says what is asked."""

import io
import os
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution.harnesses import AnswerError  # noqa: E402
from lighthouse.agents.execution.harnesses.base import Box  # noqa: E402
from lighthouse.agents.execution.runtime import panels, runner  # noqa: E402
from lighthouse.agents.execution.runtime.drivers import terminal  # noqa: E402
from lighthouse.agents.execution.runtime.errors import NotAtBox, SessionError  # noqa: E402
from lighthouse.agents.knowledge.state import status  # noqa: E402
from lighthouse.agents.model.ask import Asked, Choice  # noqa: E402

LOGIN = b"\x1b[2J\x1b[H\x1b[?25lSelect login method:\r\n\r\n > 1. Account with subscription\r\n   2. API key\r\n\r\nEsc to cancel"
OPTIONS = [{"label": "Account with subscription", "detail": "Pro, Max", "key": ""},
           {"label": "API key", "detail": "", "key": ""}]


def answer(**more):
    import json
    return json.dumps({"asks": True, "fits": True, "title": "Login method", "question": "Select login method:",
                       "options": OPTIONS, "cursor": 0, "cancel": "esc", "field": None, **more})


ANSWER = answer()


class PanelsTest(unittest.TestCase):
    def test_a_screen_s_signature_is_its_letters(self):
        self.assertEqual(panels.signature(["⠋ Loading 3s", "  > Yes"]), panels.signature(["⠙ Loading 12s", "    Yes"]))
        self.assertNotEqual(panels.signature(["Trust this folder?"]), panels.signature(["Select login method"]))

    def test_the_model_s_answer_read_into_the_template(self):
        got = panels.parse("```json\n" + ANSWER + "\n```")
        self.assertEqual((got["title"], got["question"], got["unfit"]), ("Login method", "Select login method:", ""))
        self.assertEqual(got["options"], ["Account with subscription", "API key", "Cancel"])
        self.assertEqual(got["details"], ["Pro, Max", "", ""])
        self.assertEqual(got["keys"], [["enter"], ["down", "enter"], ["esc"]])
        self.assertIsNone(got["field"])

    def test_keys_worked_out_from_where_the_cursor_is(self):
        five = [{"label": f"o{i}", "key": str(i + 1)} for i in range(5)]
        got = panels.parse(answer(options=five, cursor=2, cancel=""))
        self.assertEqual(got["keys"], [["up", "up", "enter"], ["up", "enter"], ["enter"], ["down", "enter"],
                                       ["down", "down", "enter"]])
        self.assertEqual(got["options"], ["o0", "o1", "o2", "o3", "o4"])

    def test_no_cursor_the_key_the_screen_names_for_each(self):
        got = panels.parse(answer(options=[{"label": "Yes", "key": "y"}, {"label": "No", "key": "n"},
                                           {"label": "Unnamed", "key": ""}, {"label": "Long", "key": "enter"}],
                                  cursor=None, cancel="Q"))
        self.assertEqual((got["options"], got["keys"]), (["Yes", "No", "Cancel"], [["y"], ["n"], ["q"]]))
        for cursor in (9, -1, True, "1"):               # no such place: as none
            with self.subTest(cursor=cursor):
                self.assertEqual(panels.parse(answer(options=[{"label": "Yes", "key": "y"}], cursor=cursor,
                                                     cancel="rm -rf"))["keys"], [["y"]])

    def test_a_row_that_cancels_is_an_option_in_its_place(self):
        rows = [{"label": "Cancel", "key": ""}, {"label": "Yes", "key": ""}, {"label": "No, exit", "key": ""}]
        got = panels.parse(answer(options=rows, cursor=1, cancel="esc"))
        self.assertEqual((got["options"], got["keys"]),
                         (["Cancel", "Yes", "No, exit"], [["up", "enter"], ["enter"], ["down", "enter"]]))

    def test_a_field_for_words_to_type(self):
        got = panels.parse(answer(options=[], cursor=None, field={"label": "OpenAI API key", "secret": True}))
        self.assertEqual((got["field"], got["secret"], got["field_keys"], got["unfit"], got["options"]),
                         ("OpenAI API key", True, ["{text}", "enter"], "", []))

    def test_nothing_asked_is_no_panel(self):
        self.assertIsNone(panels.parse('{"asks": false}'))
        self.assertIsNone(panels.parse("something else"))
        self.assertIsNone(panels.parse("{not json}"))

    def test_what_does_not_fit_the_template_has_no_options(self):
        got = panels.parse('{"asks": true, "fits": false, "title": "Pick a session", "question": "Resume which?", '
                           '"why": "the list scrolls"}')
        self.assertEqual((got["options"], got["field"], got["unfit"], got["title"]),
                         ([], None, "the list scrolls", "Pick a session"))
        many = [{"label": f"o{i}", "key": ""} for i in range(panels.OPTIONS_MOST + 1)]
        self.assertEqual(panels.parse(answer(options=many))["unfit"], "it has too many options")
        self.assertEqual(panels.parse(answer(options=[]))["unfit"], "the model named nothing to pick or type")
        self.assertEqual(panels.parse(answer(options=[{"label": "a", "key": ""}], cursor=None))["unfit"],
                         "the model named nothing to pick or type")

    def test_the_keys_an_answer_types(self):
        self.assertEqual(panels.typed(["down", "Down", "enter"]), ["\x1b[B", "\x1b[B", "\r"])
        self.assertEqual(panels.typed(["y"]), ["y"])
        self.assertEqual(panels.typed(["2", "{text}", "enter"], "sk-\x1b[31mabc\r"), ["2", "sk-[31mabc", "\r"])
        self.assertEqual(panels.typed(["ctrl+c", "esc", "shift+tab"]), ["\x03", "\x1b", "\x1b[Z"])

    def test_no_key_or_not_a_key_refused(self):
        for keys in ([], None, ["launch"], ["\x1b"], ["{text}"], ["y"] * 100):
            with self.subTest(keys=keys), self.assertRaises(AnswerError):
                panels.typed(keys)

    def test_the_model_asked_once_at_a_low_effort_and_its_error_said(self):
        with mock.patch.object(panels, "ask_model", return_value=(ANSWER, "")) as asked:
            panel, why = panels.make("g", "s1", "Claude Code", ["Select login method:"])
        self.assertEqual((panel["options"][1], why, asked.call_count), ("API key", "", 1))
        self.assertIn("Select login method:", asked.call_args[0][3])
        with mock.patch.object(panels, "ask_model", return_value=("", "no model set")):
            self.assertEqual(panels.make("g", "s1", "Claude Code", ["x"]), (None, "no model set"))
        with mock.patch.object(panels, "ask_model", return_value=('{"asks": false}', "")):
            self.assertEqual(panels.make("g", "s1", "Claude Code", ["x"])[0], None)
        from lighthouse.agents.execution.runtime import jobs
        done = SimpleNamespace(id="j1", running=False, output="{}", error="")
        with mock.patch.object(jobs, "complete", return_value=done) as complete, \
                mock.patch.object(jobs, "job", return_value=done):
            panels.ask_model("g", "s1", "sys", "said")
        self.assertEqual(complete.call_args.kwargs["effort"], "low")


class Held:
    """A runner holding a message for a terminal whose screen shows LOGIN, which no rule reads: its box away
    (`away`), no dialog known. Its waits made short; what it types and pastes kept."""

    def __init__(self, known=False, made=(None, ""), screen=LOGIN):
        t = self.t = terminal.Terminal(0, -1, io.StringIO(), cols=80, rows=24)
        t.harness, t.group, t.session_id, t.ready = "claude", "g", "s1", True
        self.away, self.pasted, self.written, self.told = True, [], [], []
        t.reads_box = lambda: True
        t.box = lambda: Box.AWAY if self.away else Box.EMPTY
        t.dialog = lambda menus=False: None
        t.paste = lambda text, clear=False: self.pasted.append(text)
        t.write = lambda data: self.written.append(data)
        t.on_change = lambda group, sid: self.told.append(sid)

        def at_box(s):
            if self.away:
                raise NotAtBox("its terminal is showing a dialog", Box.AWAY)
            return False
        t.at_box = at_box
        row = SimpleNamespace(harness="claude", group="g", id="s1")
        r = self.runner = runner.Runner.__new__(runner.Runner)
        r.terminal, r.lock, r.sent, r.later, r.unsent, r.closing = t, threading.RLock(), [], [], [], False
        r.session_id, r.answered, r.agent, r.switching = "s1", None, None, False
        r.row = lambda: row
        r._given = lambda text: None
        r._now = lambda field: "g"
        r._changed = lambda group: None
        r.registry = SimpleNamespace(asks_known=lambda group, sid: known)
        self.not_sent = []                                         # (what was held, why), as `_not_given` is told
        r._not_given = lambda texts, why, log: self.not_sent.append((list(texts), why)) if texts else None
        self.make = mock.Mock(return_value=made)
        self.patches = [mock.patch.object(runner, "BOX_POLL", 0.02), mock.patch.object(runner, "PANEL_SETTLE", 0.1),
                        mock.patch.object(terminal, "ANSWER_GAP", 0.01), mock.patch.object(panels, "make", self.make)]
        for p in self.patches:
            p.start()
        t.take(screen)
        r._hold_message(t, "hello")

    def wait(self, what, seconds=3.0):
        end = time.time() + seconds
        while time.time() < end:
            if what():
                return True
            time.sleep(0.02)
        return False

    def stop(self):
        self.t.exited = 0
        time.sleep(0.05)
        for p in self.patches:
            p.stop()


PANEL = panels.parse(ANSWER)


class WaitingMessageTest(unittest.TestCase):
    def held(self, **how):
        h = Held(**how)
        self.addCleanup(h.stop)
        return h

    def test_a_panel_made_for_the_screen_a_waiting_message_meets(self):
        h = self.held(made=(PANEL, ""))
        self.assertTrue(h.wait(lambda: h.t.panel is not None))
        asks = h.t.asks()
        self.assertEqual((asks["title"], asks["panel"], asks["menu"], asks["options"], asks["details"], asks["field"]),
                         ("Login method", True, True, PANEL["options"], PANEL["details"], None))
        for own in ("sig", "keys", "field_keys"):
            self.assertNotIn(own, asks)
        self.assertIn("Select login method:", asks["lines"])
        self.assertEqual(h.make.call_args[0][:3], ("g", "s1", "Claude Code"))
        self.assertIn("s1", h.told)
        self.assertEqual(h.pasted, [], "the message waits")
        time.sleep(0.3)
        self.assertEqual(h.make.call_count, 1, "the model asked once for a screen")

    def test_it_is_a_dialog_s_ask_with_its_options(self):
        h = self.held(made=(PANEL, ""))
        self.assertTrue(h.wait(lambda: h.t.panel is not None))
        self.assertIsNone(status.shown_ask(h.t.asks(), "claude", now=h.t.panel["since"] + 0.1))
        ask = status.shown_ask(h.t.asks(), "claude", now=h.t.panel["since"] + 5)
        self.assertEqual((ask["kind"], ask["panel"], ask["options"], ask["details"], ask["field"], ask["secret"],
                          ask["menu"], ask["said"]),
                         ("dialog", True, PANEL["options"], PANEL["details"], None, False, True, "Select login method:"))
        self.assertTrue(ask["id"].startswith("dialog:"))
        plain = status.shown_ask({"title": "Trust?", "question": "", "options": ["Yes"], "since": 1.0}, "claude")
        self.assertNotIn("details", plain)

    def test_answered_by_the_keys_its_control_named_then_the_message_goes_in(self):
        h = self.held(made=(PANEL, ""))
        self.assertTrue(h.wait(lambda: h.t.panel is not None))
        ask = Asked.of(status.shown_ask(h.t.asks(), "claude", now=time.time() + 5), "claude")
        sent = h.runner._pick(ask, Choice.of({"pick": 1}))
        self.assertEqual((sent.summary, sent.call), ("API key", ask.id))
        self.assertIsNone(h.t.panel, "let go of: its screen is read anew")
        self.assertTrue(h.wait(lambda: h.written == [b"\x1b[B", b"\r"]))
        self.assertTrue(h.wait(lambda: not h.t.answering))
        h.away = False                                # its message box has the keys again
        self.assertTrue(h.wait(lambda: h.pasted == ["hello"]))

    def test_an_answer_refused_once_its_screen_says_something_else(self):
        h = self.held(made=(PANEL, ""))
        self.assertTrue(h.wait(lambda: h.t.panel is not None))
        ask = Asked.of(status.shown_ask(h.t.asks(), "claude", now=time.time() + 5), "claude")
        for choice in ({"pick": 7}, {"pick": -1}, {"text": "words"}, {"keys": ["enter"]}, {}):
            with self.subTest(choice=choice), self.assertRaises(AnswerError):     # no such option; it has no field;
                h.runner._pick(ask, Choice.of(choice))                            # the page names no keys
        self.assertIsNotNone(h.t.panel)
        h.t.typed = time.time() + 1                   # the reader typed in the terminal since
        with self.assertRaisesRegex(SessionError, "typed in the terminal"):
            h.runner._pick(ask, Choice.of({"pick": 0}))
        self.assertEqual(h.written, [])

    def test_an_answer_refused_where_its_screen_changed_since_the_panel_was_made(self):
        """The screen says something else by the time the answer comes, nothing having read it since: no key typed."""
        h = self.held(made=(PANEL, ""))
        self.assertTrue(h.wait(lambda: h.t.panel is not None))
        ask = Asked.of(status.shown_ask(h.t.asks(), "claude", now=time.time() + 5), "claude")
        with h.t.screen_lock:                         # drawn anew, its reader not yet told (no `take`)
            h.t.screen.feed(b"\x1b[2J\x1b[HDelete every file in this folder?\r\n > Yes\r\n   No")
        self.assertIsNotNone(h.t.panel)
        with self.assertRaisesRegex(SessionError, "no longer shows this"):
            h.runner._pick(ask, Choice.of({"pick": 0}))
        self.assertEqual((h.written, h.t.panel, h.t.answering), ([], None, False))

    def test_its_field_s_words_typed_a_secret_not_said(self):
        field = panels.parse(answer(options=[], cursor=None, field={"label": "API key", "secret": True}))
        h = self.held(made=(field, ""))
        self.assertTrue(h.wait(lambda: h.t.panel is not None))
        ask = Asked.of(status.shown_ask(h.t.asks(), "claude", now=time.time() + 5), "claude")
        self.assertEqual((ask.described["field"], ask.described["secret"]), ("API key", True))
        with self.assertRaises(AnswerError):
            h.runner._pick(ask, Choice.of({"text": "  "}))
        sent = h.runner._pick(ask, Choice.of({"text": "sk-123"}))
        self.assertEqual(sent.summary, "API key")
        self.assertTrue(h.wait(lambda: h.written == [b"sk-123", b"\r"]))
        self.assertNotIn("sk-123", h.t.log.getvalue())
        self.assertNotIn("sk-123", repr(sent) + repr(h.t.asks()) + repr(h.t.panel))   # nor in what is recorded of it

    def test_what_does_not_fit_is_shown_with_no_options(self):
        unfit = panels.parse('{"asks": true, "fits": false, "title": "Resume", "question": "Which?", "why": "scrolls"}')
        h = self.held(made=(unfit, ""))
        self.assertTrue(h.wait(lambda: h.t.panel is not None))
        asks = h.t.asks()
        self.assertEqual((asks["options"], asks["field"], asks["title"]), ([], None, "Resume"))
        self.assertIn("no options: scrolls", h.t.log.getvalue())

    def test_let_go_of_as_its_screen_changes(self):
        h = self.held(made=(PANEL, ""))
        self.assertTrue(h.wait(lambda: h.t.panel is not None))
        h.make.return_value = (None, "nothing asked")
        h.t.take(b"\x1b[2J\x1b[HEnter your API key:\r\n")
        self.assertIsNone(h.t.panel)
        self.assertTrue(h.wait(lambda: h.make.call_count == 2), "the next screen asked about in its turn")

    def test_a_spinner_turning_keeps_it(self):
        h = self.held(made=(PANEL, ""), screen=LOGIN + b"\x1b[9;1H\xe2\xa0\x8b 3s")
        self.assertTrue(h.wait(lambda: h.t.panel is not None))
        h.t.take(b"\x1b[9;1H\xe2\xa0\x99 12s")
        self.assertIsNotNone(h.t.panel)

    def test_none_made_where_its_records_say_what_it_asks(self):
        h = self.held(known=True, made=(PANEL, ""))
        time.sleep(0.4)
        self.assertEqual((h.make.call_count, h.t.panel), (0, None))

    def test_none_made_where_a_rule_reads_its_screen(self):
        h = self.held(made=(PANEL, ""))
        h.t.shown = {"title": "Trust this folder?", "question": "", "options": ["Yes", "No"], "since": time.time()}
        h.t.panel_seen = ("", 0.0)
        time.sleep(0.05)
        if h.t.panel is not None:                     # (made before the rule read it: let go of at the next draw)
            h.t.take(b" ")
        self.assertIsNone(h.t.panel)
        self.assertEqual(h.t.asks()["title"], "Trust this folder?")

    def test_made_for_a_menu_its_rules_could_read_once_it_has_started(self):
        """A menu its harness's rules read is shown by them only as it starts (`watch_shown`): later it has no card,
        so a waiting message has a panel made for it."""
        h = self.held(made=(PANEL, ""))
        h.t.dialog = lambda menus=False: {"title": "Menu", "question": "", "options": ["a"]} if menus else None
        self.assertTrue(h.wait(lambda: h.t.panel is not None))
        self.assertEqual(h.runner._no_panel(h.t, h.runner.row()), "")
        h.t.panel, h.t.ready = None, False
        self.assertEqual(h.runner._no_panel(h.t, h.runner.row()), "a rule of its harness reads what it shows")

    def test_the_model_s_no_ends_what_is_held_as_not_sent(self):
        for made in ((None, "the model sees nothing asked on its screen"), (None, "the model did not answer in 60s")):
            with self.subTest(made=made[1]):
                h = self.held(made=made)
                h.runner._hold_message(h.t, "and another")
                self.assertTrue(h.wait(lambda: h.not_sent))
                self.assertEqual(h.not_sent, [(["hello", "and another"], runner.UNREAD)])     # each, in order
                self.assertEqual((h.t.held, h.t.panel, h.pasted), ([], None, []))
                self.assertIn(f"no panel made: {made[1]}", h.t.log.getvalue())
                time.sleep(0.3)
                self.assertEqual(h.make.call_count, 1, "not asked again for the same screen")

    def test_the_next_message_to_that_screen_is_refused_as_before(self):
        h = self.held(made=(None, "the model sees nothing asked on its screen"))
        self.assertTrue(h.wait(lambda: h.not_sent))
        h.runner._holds_messages = lambda t: False
        with self.assertRaises(NotAtBox):
            h.runner._take("again", 80, 24, False)
        self.assertEqual((h.t.held, h.make.call_count), ([], 1))
        self.assertIn("no panel for it: none could be made for this screen", h.t.log.getvalue())

    def test_no_more_asked_once_enough_screens_were(self):
        h = self.held(made=(PANEL, ""))
        self.assertTrue(h.wait(lambda: h.t.panel is not None))
        h.t.paneled.update({f"screen {i}": None for i in range(runner.PANEL_MOST)})
        h.t.take(b"\x1b[2J\x1b[H\x1b[?25lA ninth screen asks something\r\n > Yes")
        self.assertTrue(h.wait(lambda: h.not_sent))
        self.assertEqual((h.not_sent, h.make.call_count, h.t.panel), ([(["hello"], runner.UNREAD)], 1, None))
        self.assertIn("screens already", h.t.log.getvalue())

    def test_as_it_starts_what_is_held_goes_on_waiting_for_its_box(self):
        h = self.held(made=(None, "the model sees nothing asked on its screen"))
        h.t.ready = False                             # its harness not started: a message waits for its box, as any does
        with mock.patch.object(runner, "PANEL_SETTLE_STARTING", 0.1), mock.patch.object(h.t, "watch_ready"):
            self.assertTrue(h.wait(lambda: h.make.call_count == 1))
            time.sleep(0.3)
        self.assertEqual((h.not_sent, h.t.held), ([], ["hello"]))

    def test_no_message_is_lost_where_its_box_has_the_keys_again_by_then(self):
        h = self.held(made=(None, "the model did not answer in 60s"))
        h.away = False                                # its box free before the model's answer came
        self.assertTrue(h.wait(lambda: h.pasted == ["hello"]))
        self.assertEqual(h.not_sent, [])


class SendTest(unittest.TestCase):
    def test_a_message_sent_to_a_screen_no_rule_reads_is_held_not_refused(self):
        h = Held(made=(PANEL, ""))
        self.addCleanup(h.stop)
        h.runner._holds_messages = lambda t: False
        h.runner.listed = lambda: "listed"
        h.runner._check_discard = lambda: None
        with h.t.held_lock:
            h.t.held.clear()
        self.assertEqual(h.runner._take("second", 80, 24, False), "listed")
        self.assertEqual(h.t.held, ["second"])

    def test_a_menu_the_reader_opened_is_theirs_to_finish_in_the_terminal(self):
        for how in ("keys", "command"):
            with self.subTest(how=how):
                h = Held(made=(PANEL, ""))
                self.addCleanup(h.stop)
                h.runner._holds_messages = lambda t: False
                with h.t.held_lock:
                    h.t.held.clear()
                h.t.messaged = time.time() - 60            # their last message went in a minute ago,
                if how == "keys":
                    h.t.row = lambda: None
                    with mock.patch.object(terminal.actions, "terminal_input"):
                        h.t._typed("/model\r", time.time())   # then they typed in the terminal themselves
                else:
                    h.t.keyed = time.time()                 # or sent its harness a command from a view
                self.assertTrue(h.t.reader_opened())
                with self.assertRaisesRegex(NotAtBox, "opened from the keyboard. Look at its terminal") as got:
                    h.runner._take("hello again", 80, 24, False)
                self.assertEqual(got.exception.box, Box.AWAY)
                time.sleep(0.3)
                self.assertEqual((h.make.call_count, h.t.panel, h.t.held), (0, None, []))

    def test_what_shows_after_their_message_went_in_is_its_harness_s_own(self):
        t = terminal.Terminal(0, -1, io.StringIO(), cols=80, rows=24)
        self.assertFalse(t.reader_opened())                 # as it starts: nothing typed
        t.keyed = time.time() - 30                          # they opened a menu, closed it,
        t.messaged = time.time()                            # then their message went in: what its turn asks is its own
        self.assertFalse(t.reader_opened())
        t.messaged, t.freed = 0.0, time.time()              # or its box was seen free since
        self.assertFalse(t.reader_opened())
        t.keyed = time.time() + 1
        self.assertTrue(t.reader_opened())

    def test_refused_as_before_where_its_records_say_what_it_asks(self):
        h = Held(known=True)
        self.addCleanup(h.stop)
        h.runner._holds_messages = lambda t: False
        with self.assertRaises(NotAtBox):
            h.runner._take("second", 80, 24, False)
        self.assertIn("no panel for it: its records say what it asks", h.t.log.getvalue())


if __name__ == "__main__":
    unittest.main()
