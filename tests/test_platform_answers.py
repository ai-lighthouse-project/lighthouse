"""Answering from the page what Claude Code asks in its terminal: the keys a choice is typed as (answers.py),
the plan a call to ExitPlanMode asks about (the view's `asking_of`, from Claude Code's plan file), whether
Claude Code recorded what was picked, and the platform typing the keys into its terminal (sessions.py's
`answer`; the system tier's agents.answer)."""
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
import unittest.mock
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from followed import Followed  # noqa: E402
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.execution.harnesses.claude.terminal import PLAN_APPROVED  # noqa: E402
from lighthouse.agents.knowledge.feed import Hub  # noqa: E402
from lighthouse.agents.model.errors import Refused  # noqa: E402
from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI  # noqa: E402
from lighthouse.agents.model import status as status_words
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents.knowledge.agents import home as view_home
from lighthouse.agents.knowledge.state import status as view_status
from lighthouse.agents.execution.runtime import answers, sessions  # noqa: E402
from lighthouse.core import home as platform_home  # noqa: E402
from lighthouse.agents.model.agent import Agent, Answered, Listed, Running  # noqa: E402
from test_platform_sessions import SessionsBase  # noqa: E402
import typed_asks  # noqa: E402


def question(text, labels, multi=False, header=None):
    return {"header": header, "question": text, "multiSelect": multi,
            "options": [{"label": x, "description": None} for x in labels]}


COLOR = question("Which color?", ["Red", "Blue", "Green"])
SIZE = question("Which size?", ["Small", "Large"])
PETS = question("Which pets?", ["Cat", "Dog", "Fish"], multi=True)


def ask(*questions):
    return {"kind": "question", "call": "toolu_1", "at": time.time() - 5, "questions": list(questions)}


PLAN = {"kind": "plan", "call": "toolu_2", "at": time.time() - 5, "plan": "1. Do it"}


class KeysTest(unittest.TestCase):
    """The keys, as typed live into Claude Code 2.1.310's dialog -- and what it then told its model."""

    def test_a_question_answered_by_its_option_s_number(self):
        self.assertEqual(typed_asks.keys(ask(COLOR), {"answers": [{"options": [1]}]}), ["2"])
        self.assertEqual(typed_asks.expected(ask(COLOR), {"answers": [{"options": [1]}]}), ['"Which color?"="Blue"'])

    def test_one_s_own_words_follow_the_options(self):
        choice = {"answers": [{"text": " Teal please "}]}
        self.assertEqual(typed_asks.keys(ask(COLOR), choice), ["4", "Teal please", "\r"])     # "4. Type something."
        self.assertEqual(typed_asks.expected(ask(COLOR), choice), ['"Which color?"="Teal please"'])

    def test_a_multiselect_question_is_ticked_then_left_then_submitted(self):
        choice = {"answers": [{"options": [2, 1]}]}
        self.assertEqual(typed_asks.keys(ask(PETS), choice), ["2", "3", "\t", "1"])          # on to the review, submitted
        self.assertEqual(typed_asks.expected(ask(PETS), choice), ['"Which pets?"="Dog, Fish"'])

    def test_several_questions_end_on_the_review_s_submit(self):
        choice = {"answers": [{"text": "Teal please"}, {"options": [1]}, {"options": [0, 2]}]}
        self.assertEqual(typed_asks.keys(ask(COLOR, SIZE, PETS), choice), ["4", "Teal please", "\r", "2", "1", "3", "\t", "1"])
        self.assertEqual(typed_asks.expected(ask(COLOR, SIZE, PETS), choice),
                         ['"Which color?"="Teal please"', '"Which size?"="Large"', '"Which pets?"="Cat, Fish"'])
        self.assertEqual(typed_asks.summary(ask(COLOR, SIZE, PETS), choice),
                         "Which color? → Teal please · Which size? → Large · Which pets? → Cat, Fish")
        self.assertEqual(typed_asks.keys(ask(PETS, SIZE), {"answers": [{"options": [0]}, {"options": [0]}]}), ["1", "\t", "1", "1"])

    def test_a_plan_approved_or_sent_back(self):
        self.assertEqual(typed_asks.keys(PLAN, {"plan": "auto"}), ["1"])
        self.assertEqual(typed_asks.keys(PLAN, {"plan": "manual"}), ["2"])
        self.assertEqual(typed_asks.keys(PLAN, {"plan": "change", "text": "Say bye"}), ["3", "Say bye", "\r"])
        self.assertEqual(typed_asks.expected(PLAN, {"plan": "manual"}), [PLAN_APPROVED])
        self.assertEqual(typed_asks.expected(PLAN, {"plan": "change", "text": "Say bye"}), ["Say bye"])

    def test_a_choice_that_does_not_answer_is_refused(self):
        for a, choice in ((ask(COLOR, SIZE), {"answers": [{"options": [0]}]}),          # one answer for two
                          (ask(COLOR), {"answers": [{"options": [3]}]}),                 # no such option
                          (ask(COLOR), {"answers": [{"options": [0, 1]}]}),              # two for a single choice
                          (ask(COLOR), {"answers": [{"options": []}]}),                  # nothing
                          (ask(COLOR), {"answers": [{"text": "two\nlines"}]}),
                          (ask(PETS), {"answers": [{"text": "a parrot"}]}),             # own words: single choice only
                          (ask(COLOR), {"answers": [{"options": [0], "text": "and"}]}),
                          (PLAN, {"plan": "yes"}), (PLAN, {"plan": "change", "text": " "})):
            with self.assertRaises(answers.AnswerError, msg=choice):
                typed_asks.keys(a, choice)

    def test_recorded_when_the_result_holds_every_answer(self):
        expect = ['"Which color?"="Blue"', '"Which pets?"="Cat, Fish"']
        self.assertIsNone(answers.recorded(None, expect))
        self.assertTrue(answers.recorded('Your questions have been answered: "Which color?"="Blue", "Which pets?"="Cat, Fish". '
                                         "You can now continue with these answers in mind.", expect))
        self.assertFalse(answers.recorded('Your questions have been answered: "Which color?"="Blue", "Which pets?"="Cat". ', expect))


def event(kind, payload, text=None):
    return kind, payload, text


def call(cid, name, inp):
    return event("tool_call", {"role": "assistant", "content": [{"type": "tool_use", "id": cid, "name": name, "input": inp}]},
                 f"{name}(...)")


class GathererBase(unittest.TestCase):
    """A home of the test's own, gatherer `g` holding Claude Code's events as they reach ag, and its answer no call has
    carried back yet, as ag's hook records it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = platform_home.point_at(self.tmp.name)   # Lighthouse's home; ag's its ag/
        self.addCleanup(platform_home.point_at, self.saved)
        os.makedirs(os.path.join(platform_home.HOME, "groups"))
        open(os.path.join(platform_home.HOME, "groups", "g.toml"), "w").close()
        self.path = os.path.join(platform_home.HOME, "log.db")
        conn = sqlite3.connect(self.path)
        conn.executescript("""CREATE TABLE event_types (event_type_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
            CREATE TABLE events (row_id INTEGER PRIMARY KEY, inserted_at TEXT NOT NULL, event_id TEXT, event_type_id INTEGER NOT NULL,
              payload_json TEXT NOT NULL, tokens INTEGER NOT NULL, text TEXT, counted INTEGER, p_channel, p_answer_id,
              p_read_id);""")
        conn.commit()
        conn.close()
        self.answers = 0
        self.add([event("user_message", {"role": "user", "content": [{"type": "text", "text": "plan it"}]}, "plan it")])

    def add(self, events, channel="s1", answer=None):
        """`events` -- (type, payload, text) -- stored for `channel`; `answer`, the answer a record is of."""
        stamp = datetime.now(timezone.utc).isoformat()
        conn = sqlite3.connect(self.path)
        for typ, payload, text in events:
            conn.execute("INSERT OR IGNORE INTO event_types (name, created_at) VALUES (?, ?)", (typ, stamp))
            tid = conn.execute("SELECT event_type_id FROM event_types WHERE name = ?", (typ,)).fetchone()[0]
            conn.execute("INSERT INTO events (inserted_at, event_type_id, payload_json, tokens, text, p_channel, p_answer_id) "
                         "VALUES (?, ?, ?, 1, ?, ?, ?)", (stamp, tid, json.dumps(payload), text, channel, answer))
        conn.commit()
        conn.close()

    def pend(self, events, channel="s1", answer=None):
        """An answer that calls tools, as ag's hook records it while no call has carried it back: its parts
        (`reply_part`), its end (`reply_end`), and what it asks the user (`asked`: harness_kit's `derived`)."""
        self.answers += 1
        answer = answer or f"msg_{self.answers}"
        claude = harnesses.get("claude")
        asked = [f for f in claude.derived(claude.read(claude.items([p for _, p, _ in events])), time.time())
                 if f.type == "asked"]
        self.add([("reply_part", {"type": t, "payload": p, "text": x}, None) for t, p, x in events]
                 + [("reply_end", {"stop": "tool_use"}, None)], channel=channel, answer=answer)
        self.add([(f.type, {"at": f.at, **f.data}, None) for f in asked], channel=channel)

    def plan_file(self, name, text):
        d = os.path.join(self.tmp.name, "user", ".claude", "plans")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, name)
        with open(path, "w") as fh:
            fh.write(text)
        return path


SESSION = "0e1d2c3b-0000-4000-8000-000000000001"


class AskedTest(GathererBase):
    """What an actor waits on is what its hook recorded an answer asks (`asked`): no answer's calls looked through, no
    plan file read."""

    def test_what_it_asks_until_it_is_settled(self):
        self.add([("model_call", {"kind": "turn", "harness": "claude", "derives": True}, None)])
        self.add([("reply_part", {"type": "tool_call", "payload": call("t1", "AskUserQuestion", {"questions": [
            {"question": "Old?", "options": [{"label": "A"}]}]})[1]}, None)], answer="msg_old")
        self.assertIsNone(view_status.asking_of("g", "s1"))                     # its answer's call alone: no record of it asking
        self.add([("asked", {"at": 1.0, "call": "t2", "kind": "plan", "plan": "1. Do it", "async": False, "turn": None}, None)])
        self.assertEqual({k: view_status.asking_of("g", "s1")[k] for k in ("kind", "call", "plan")},
                         {"kind": "plan", "call": "t2", "plan": "1. Do it"})
        self.add([("ask_settled", {"at": 2.0, "call": "t2", "how": "answered", "result": "User has approved your plan"}, None)])
        self.assertIsNone(view_status.asking_of("g", "s1"))


class SettledTest(GathererBase):
    """Claude Code's own record of the session (<config>/projects/<dir>/<session>.jsonl), written as it happens and
    followed by ag's hook (played by followed.py): a question answered or dismissed there is not asked any more --
    dismissed (Esc), no call tells ag, and the turn is over."""

    def setUp(self):
        super().setUp()
        self.config = os.path.join(self.tmp.name, "claude-config")
        env = unittest.mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.config})
        env.start()
        self.addCleanup(env.stop)
        self.cwd = "/work/my repo"
        self.record = os.path.join(self.config, "projects", "-work-my-repo", f"{SESSION}.jsonl")
        os.makedirs(os.path.dirname(self.record))
        self.write({"type": "user", "message": {"role": "user", "content": "ask me"}})
        self.write({"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "toolu_q", "name": "AskUserQuestion", "input": {"questions": [SIZE]}}]}})
        self.add([event("user_message", {"role": "user", "content": [{"type": "text", "text": "ask me"}]}, "ask me")], channel=SESSION)
        self.pend([call("toolu_q", "AskUserQuestion", {"questions": [SIZE]})], channel=SESSION)

    def write(self, line, now=None):
        """A line of Claude Code's record, stamped as it stamps each (now, or `now`), followed into the gatherer."""
        stamp = datetime.fromtimestamp(now or time.time(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        with open(self.record, "a") as fh:
            fh.write(json.dumps({"timestamp": stamp, **line}) + "\n")
        self.follow(now)

    def follow(self, now=None):
        if not hasattr(self, "followed"):
            self.followed = Followed("claude", self.record)
        conn = sqlite3.connect(self.path)
        try:
            self.followed.into(conn, SESSION, now)
        finally:
            conn.close()

    def settled(self):
        conn = sqlite3.connect(self.path)
        try:
            return agent_records.record_of(conn, SESSION).settled("toolu_q")
        finally:
            conn.close()

    def result(self, text, error=False):
        self.write({"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "toolu_q", "content": text, "is_error": error}]}})

    def actor(self):
        return next(a for g in view_home.home([])["gatherers"] for a in g["agents"] if a["channel"] == SESSION)

    def test_dismissed_there_the_turn_is_over(self):
        self.assertEqual(self.actor()["status"], status_words.ASKING)
        self.assertIsNone(self.settled())
        self.result("The user doesn't want to proceed with this tool use. The tool use was rejected", error=True)
        self.write({"type": "user", "message": {"role": "user", "content": [
            {"type": "text", "text": "[Request interrupted by user for tool use]"}]}})
        self.assertEqual(self.settled(), "dismissed")
        a = self.actor()
        self.assertEqual((a["status"], a["turn_over"], a["asking"]), (status_words.IDLE, True, None))
        self.assertIsNone(view_status.asking_of("g", SESSION, self.cwd))

    def test_answered_there_it_goes_on(self):
        self.result('Your questions have been answered: "Which size?"="Large".')
        self.write({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Large it is."}]}})
        self.write({"type": "user", "message": {"role": "user", "content": [
            {"type": "text", "text": "[Request interrupted by user]"}]}}, time.time() - 3600)   # another turn's, before
        self.assertEqual(self.settled(), "answered")
        a = self.actor()
        self.assertEqual((a["status"], a["asking"]), (status_words.RUNNING, None))              # until the next call says more

    def test_answered_there_with_nothing_after_it_yet(self):
        self.result('Your questions have been answered: "Which size?"="Large".')
        self.assertIsNone(self.settled())                                       # Esc writes its note at once: not yet
        self.assertEqual(self.actor()["status"], status_words.ASKING)
        self.follow(time.time() + 5)                                            # nothing since
        self.assertEqual(self.settled(), "answered")
        self.assertEqual(self.actor()["status"], status_words.RUNNING)

    def test_no_record_no_change(self):
        self.assertIsNone(self.settled())
        self.assertEqual(self.actor()["status"], status_words.ASKING)

def listed(session):
    """A session as the registry lists it, of its row as the wire says it (`session_of`'s inverse)."""
    answer = session.get("answer")
    return Listed(Agent.from_session(session), Running(
        queued=list(session.get("queued") or []), terminal=bool(session.get("terminal")),
        answer=Answered(**answer) if answer else None, typed=session.get("typed"), pid=session.get("pid"),
        since=session.get("since"), fullscreen=bool(session.get("fullscreen"))))


class RecordedTest(GathererBase):
    """An answer typed from the page, and what Claude Code's result for the call then says."""

    def actor(self, answer):
        session = {"session_id": "s1", "gatherer": "g", "cwd": "/", "harness": "claude", "permission_mode": "auto",
                   "created_at": "2026-01-01T00:00:00+00:00", "turns": 0, "status": "terminal", "last_error": None, "kept": 0,
                   "queued": [], "terminal": True, "fullscreen": False, "pid": None, "since": None, "answer": answer, "typed": None}
        return next(a for g in view_home.home([listed(session)])["gatherers"] for a in g["agents"] if a["channel"] == "s1")

    def test_recorded_once_the_result_comes_and_only_if_it_holds_the_answer(self):
        a = ask(COLOR, PETS)
        choice = {"answers": [{"options": [1]}, {"options": [0, 2]}]}
        sent = {"call": "t1", "summary": typed_asks.summary(a, choice), "expect": typed_asks.expected(a, choice), "at": time.time()}
        self.add([call("t1", "AskUserQuestion", {"questions": a["questions"]})])
        self.assertIsNone(self.actor(sent)["answer"]["recorded"])                        # no result yet
        result = 'Your questions have been answered: "Which color?"="Blue", "Which pets?"="Cat". You can now continue.'
        self.add([event("tool_output", {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": result}]}, result)])
        got = self.actor(sent)["answer"]
        self.assertEqual((got["recorded"], got["result"], got["summary"]), (False, result, "Which color? → Blue · Which pets? → Cat, Fish"))
        sent2 = dict(sent, call="t2", expect=['"Which color?"="Blue"'])
        self.add([call("t2", "AskUserQuestion", {}),
                  event("tool_output", {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t2", "content": result}]}, result)])
        self.assertTrue(self.actor(sent2)["answer"]["recorded"])

    def test_a_kept_home_looks_for_what_an_answer_became_only_in_what_its_agent_wrote_since(self):
        """On each read of a home that keeps its agents (`Kept`: the daemon's), what an answer became is looked for again
        only once its agent has a newer row, and then among the rows since (`answer_result`'s `newest`): a permission's,
        which no tool's result carries, searched every tool's result of its session on every read."""
        kept, looked = view_home.Kept(), []
        real = agent_records.result_in

        def actor(answer):
            session = {"session_id": "s1", "gatherer": "g", "cwd": "/", "harness": "claude", "permission_mode": "auto",
                       "created_at": "2026-01-01T00:00:00+00:00", "turns": 0, "status": "terminal", "last_error": None,
                       "kept": 0, "queued": [], "terminal": True, "fullscreen": False, "pid": None, "since": None,
                       "answer": answer, "typed": None}
            return next(a for g in view_home.home([listed(session)], kept)["gatherers"] for a in g["agents"]
                        if a["channel"] == "s1")
        sent = {"call": "t9", "summary": "Which color? → Blue", "expect": ['"Which color?"="Blue"'], "at": time.time()}
        self.add([call("t9", "AskUserQuestion", {"questions": ask(COLOR)["questions"]})])
        with unittest.mock.patch.object(agent_records, 'result_in',
                                        lambda conn, ch, c, after=None: looked.append(after) or real(conn, ch, c, after)):
            for _ in range(3):
                self.assertIsNone(actor(sent)["answer"]["result"])
            self.assertEqual(looked, [None])                       # once, its every row: nothing written since
            self.add([event("agent_message", {"role": "assistant", "content": []}, "on it")])
            self.assertIsNone(actor(sent)["answer"]["result"])
            self.assertEqual(len(looked), 2)
            self.assertIsInstance(looked[1], int)                  # among its rows after the newest looked at before
            result = 'Your questions have been answered: "Which color?"="Blue". You can now continue.'
            self.add([event("tool_output", {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t9",
                                                                        "content": result}]}, result)])
            self.add([event("agent_message", {"role": "assistant", "content": []}, "elsewhere")], channel="s2")
            for _ in range(2):
                got = actor(sent)["answer"]
                self.assertEqual((got["result"], got["recorded"]), (result, True))
            self.assertEqual(len(looked), 3)                       # found once; kept as its agent wrote nothing since
            from lighthouse.agents.knowledge.agents import home_index
            with unittest.mock.patch.object(home_index, "KEEP", True):
                home_index.save_all()                              # kept with the index's snapshot: a restart's
                home_index._indexes.clear()
                view_status._RECORDED.clear()
                kept = view_home.Kept()
                self.assertEqual(actor(sent)["answer"]["result"], result)
            self.assertEqual(len(looked), 3)                       # not looked for again

    def test_the_stored_answers_are_read_for_every_session_at_once_from_the_newest_read_on(self):
        """Each read of the home reads its database's stored answers once, for every session (`answers_given`: by the
        type's index), and only those stored since the read before -- not each session's newest facts by its channel's
        index (`answer_of`), a long session's every event."""
        sent = {"call": "t1", "summary": "Which color? → Blue", "expect": ['"Which color?"="Blue"'], "at": time.time()}
        self.add([("answer_given", {"at": sent["at"], **{k: sent[k] for k in ("call", "summary", "expect")}}, None)])
        asked, read = [], []
        real = agent_records.answers_given
        with unittest.mock.patch.object(agent_records, 'answer_of', lambda *a: asked.append(a)), \
                unittest.mock.patch.object(agent_records, 'answers_given', lambda conn: read.append(1) or real(conn)):
            for _ in range(3):                                       # each read of the home
                self.assertEqual(self.actor(None)["answer"]["call"], "t1")
            self.add([("answer_given", {"at": time.time(), "call": "t2", "summary": "Yes", "expect": []}, None)])
            self.assertEqual(self.actor(None)["answer"]["call"], "t2")   # the newest, stored since
        self.assertEqual((asked, len(read)), ([], 4))
        conn = sqlite3.connect(self.path)
        self.addCleanup(conn.close)
        self.assertEqual(agent_records.answers_given(conn)["s1"].call, "t2")

    def test_the_record_s_result_is_read_once_for_each_answer(self):
        """The home asks what became of each session's answer on every read, closed sessions too: the record's result,
        once there, is the one it keeps (`Record`), so it is not read again."""
        sent = {"call": "permission:0a1b", "summary": "Allowed", "expect": [], "at": time.time()}
        self.assertIsNone(view_status.answer_result("g", "s1", "permission:0a1b"))   # not settled yet: asked again next time
        self.add([("ask_settled", {"call": "permission:0a1b", "how": "answered", "result": "Allowed"}, None)])
        self.assertEqual(self.actor(sent)["answer"]["result"], "Allowed")
        reads = []
        real = agent_records.record_of
        with unittest.mock.patch.object(agent_records, 'record_of', lambda *a: reads.append(a) or real(*a)):
            for _ in range(3):                                       # each read of the home asks it again
                self.assertEqual(view_status.answer_result("g", "s1", "permission:0a1b"), "Allowed")
        self.assertEqual(reads, [])

    def test_kept_in_the_gatherer_it_outlasts_the_platform_that_typed_it(self):
        sent = {"call": "t1", "summary": "Which color? → Blue", "expect": ['"Which color?"="Blue"'], "at": time.time()}
        self.add([("answer_given", {"at": sent["at"], **{k: sent[k] for k in ("call", "summary", "expect")}}, None)])
        result = 'Your questions have been answered: "Which color?"="Blue".'
        self.add([call("t1", "AskUserQuestion", {}),
                  event("tool_output", {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": result}]}, result)])
        got = self.actor(None)["answer"]                                       # the session has none: restarted since
        self.assertEqual((got["call"], got["summary"], got["recorded"]), ("t1", "Which color? → Blue", True))


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class TypedTest(SessionsBase):
    """The keys typed into the platform's terminal for the session (the fake ag echoes each read)."""

    def typed(self):
        return [x["typed"] for x in self.logged() if "typed" in x]

    def started(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid, 100, 30)
        self.until(lambda: "fake terminal" in self.s.output(sid, -1)[0].decode("utf-8", "replace"))
        return sid

    def test_each_key_on_its_own_and_the_answer_kept(self):
        sid = self.started()
        a = dict(ask(COLOR, PETS), at=time.time())                                       # asked in this terminal
        term = self.term(sid)
        keys = ["2", "1", "3", "\t", "1"]
        with unittest.mock.patch.object(term, "write", wraps=term.write) as write:
            sent = typed_asks.answer(self.s, sid, a, {"answers": [{"options": [1]}, {"options": [0, 2]}]})
            self.until(lambda: not term.answering)
            self.assertEqual(write.call_args_list, [unittest.mock.call(key.encode()) for key in keys])
        self.assertEqual((sent.call, sent.expect), ("toolu_1", ['"Which color?"="Blue"', '"Which pets?"="Cat, Fish"']))
        # The fake terminal can read several writes in one chunk.
        self.until(lambda: "".join(self.typed()) == "".join(keys))
        self.assertEqual(self.session(sid)["answer"], sent.said())

    def test_refused_once_something_was_typed_since_it_asked(self):
        sid = self.started()
        a = ask(COLOR)
        self.s.type(sid, "\x1b[I\x1b[O")                                                  # focus in and out: not typing
        self.s.type(sid, "\x1b[?1;2c")                                                    # the terminal's own reply
        self.assertIsNone(self.session(sid)["typed"] or None)
        self.s.type(sid, "\x1b[B")                                                        # Down, in the dialog
        self.assertGreater(self.session(sid)["typed"], a["at"])
        with self.assertRaisesRegex(sessions.SessionError, "typed in the terminal since the question appeared"):
            typed_asks.answer(self.s, sid, a, {"answers": [{"options": [0]}]})
        typed_asks.answer(self.s, sid, dict(a, at=time.time() + 1), {"answers": [{"options": [0]}]})   # asked after it: answered

    def test_refused_where_its_terminal_opened_after_it_asked(self):
        """Claude Code resumed keeps no question left unanswered: no dialog to type the keys into."""
        sid = self.started()
        with self.assertRaisesRegex(sessions.SessionError, "no longer shows this question"):
            typed_asks.answer(self.s, sid, dict(ask(COLOR), at=time.time() - 60), {"answers": [{"options": [0]}]})
        self.assertEqual(self.typed(), [])
        typed_asks.answer(self.s, sid, dict(ask(COLOR), at=time.time()), {"answers": [{"options": [0]}]})   # asked since: answered
        self.until(lambda: self.typed() == ["1"])

    def test_no_terminal_here_no_answer(self):
        sid = self.s.create("g", self.work, harness="claude").id
        with self.assertRaisesRegex(sessions.SessionError, "doesn't run this session's terminal"):
            typed_asks.answer(self.s, sid, ask(COLOR), {"answers": [{"options": [0]}]})


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class AnswerCallTest(SessionsBase):
    """AgentAPI's answer (what the system tier's agents.answer asks): what the group's records say the agent asks,
    answered with keys typed into its terminal -- else refused."""

    def setUp(self):
        super().setUp()
        self.api = LocalAgentAPI(AgentParts(sessions=self.s, hub=Hub()))

    def typed(self):
        return [x["typed"] for x in self.logged() if "typed" in x]

    def answer(self, sid, call, choice):
        """(200, the session's answer kept) or (403, {"error": why}): as the page was answered."""
        try:
            self.api.answer(sid, call, choice)
        except Refused as exc:
            return 403, {"error": str(exc)}
        return 200, self.session(sid)["answer"]

    def test_what_the_gatherer_says_it_asks_is_answered(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.assertEqual(self.answer(sid, "toolu_q", {})[0], 403)                            # asking nothing
        self.s.terminal(sid, 100, 30)
        self.until(lambda: os.path.exists(self.log) and self.logged())                      # its fake ag is up
        time.sleep(0.3)                                                                      # and reading its terminal
        os.makedirs(os.path.join(platform_home.HOME, "groups", "g"), exist_ok=True)
        db = os.path.join(platform_home.HOME, "log.db")
        conn = sqlite3.connect(db)
        conn.executescript("""CREATE TABLE event_types (event_type_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
            CREATE TABLE events (row_id INTEGER PRIMARY KEY, inserted_at TEXT NOT NULL, event_id TEXT, event_type_id INTEGER NOT NULL,
              payload_json TEXT NOT NULL, tokens INTEGER NOT NULL, text TEXT, counted INTEGER, p_channel, p_answer_id);""")
        now = datetime.now(timezone.utc).isoformat()
        for typ, payload, answer in (("reply_part", {"type": "tool_call", "payload": call("toolu_q", "AskUserQuestion",
                                                                                           {"questions": [SIZE]})[1]}, "m"),
                                     ("reply_end", {"stop": "tool_use"}, "m"),         # as ag's hook records the answer,
                                     ("asked", {"at": time.time(), "call": "toolu_q", "kind": "question",   # and what it asks
                                                "questions": [SIZE], "async": False, "turn": None}, None)):
            conn.execute("INSERT OR IGNORE INTO event_types (name, created_at) VALUES (?, ?)", (typ, now))
            conn.execute("INSERT INTO events (inserted_at, event_type_id, payload_json, tokens, p_channel, p_answer_id) "
                         "VALUES (?, (SELECT event_type_id FROM event_types WHERE name = ?), ?, 1, ?, ?)",
                         (now, typ, json.dumps(payload), sid, answer))
        conn.commit()
        conn.close()
        self.assertEqual(self.answer(sid, "toolu_old", {"answers": [{"options": [0]}]})[0], 403)
        code, got = self.answer(sid, "toolu_q", {"answers": [{"options": [5]}]})
        self.assertEqual((code, "no such option" in got["error"]), (403, True))
        code, got = self.answer(sid, "toolu_q", {"answers": [{"options": [1]}]})
        self.assertEqual((code, got["summary"]), (200, "Which size? → Large"))
        self.until(lambda: self.typed() == ["2"])


if __name__ == "__main__":
    unittest.main()
