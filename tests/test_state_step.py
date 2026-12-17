"""The reducer (lighthouse/agents/knowledge/state/step.py): each rule of the home's statuses (data.py's module doc, before
step 19b), as a sequence of ag's events of one agent's channel and the clock's ticks -- what the hook records, what the
harness's record says, the platform's actions and the runtime's facts -- and the status it comes to. Made-up sessions
throughout."""

import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.model.event import Event  # noqa: E402
from lighthouse.agents.model.state import AskKind, StatusCode, says  # noqa: E402
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents.execution.harnesses import registry  # noqa: E402 - each harness's info, handed to the reducer as the follower does
from lighthouse.agents.knowledge.state import step as reducer  # noqa: E402
from session_rows import listed  # noqa: E402

START = 1_800_000_000.0


def event(type, row=None, at=None, agent=None, payload=None, text=None, read_id=None, answer_id=None,
          hand_back=False) -> Event:
    """An event as the reducer takes it (the model's Event, as tail.py reads one): `read_id`, `answer_id` and
    `hand_back` its properties."""
    return Event(row=row, type=type, at=at, agent=agent, payload=payload, text=text,
                 properties={"read_id": read_id, "answer_id": answer_id, "hand_back": hand_back})


class Channel:
    """One agent's events, stepped on as they are made: each a second after the one before (`after`: how long)."""

    def __init__(self, agent="a1", harness="claude"):
        self.agent, self.harness = agent, harness
        self.row, self.at, self.reads = 0, START, 0
        self.state = None

    def add(self, kind, payload=None, after=1.0, **extra):
        self.row += 1
        self.at += after
        self.state = reducer.step(self.state, event(kind, self.row, self.at, self.agent, payload, **extra),
                                  registry.info)
        return self.state

    def tick(self, after):
        self.at += after
        self.state = reducer.step(self.state, reducer.tick(self.at), registry.info)
        return self.state

    # the conversation, as ag stores it
    def user(self, text="count the rows", **extra):
        return self.add("user_message", text=text, **extra)

    def stored(self, kind):
        return self.add(kind)

    # what the hook records
    def call(self, kind="turn"):
        self.reads += 1
        return self.add("model_call", {"kind": kind, "harness": self.harness}, read_id=self.reads)

    def part(self, answer, kind="agent_message"):
        return self.add("reply_part", {"type": kind}, answer_id=answer)

    def end(self, answer, stop):
        return self.add("reply_end", {"stop": stop}, answer_id=answer, read_id=self.reads)

    def failed(self, status=429, error="rate_limit_error: slow down", read=None, **more):
        return self.add("call_failed", {"status": status, "error": error, **more}, read_id=read or self.reads)

    # what the harness's record says
    def fact(self, fact_type, after=1.0, **payload):
        return self.add(fact_type, {"at": self.at + after, **payload}, after=after)

    # the runtime's facts and the platform's actions
    def session(self, kind="session_state", **payload):
        return self.add(kind, {"at": self.at + 1.0, **payload})

    def turn(self, words="count the rows"):
        """A turn begun: its message stored, its call made, its answer streaming."""
        self.user(words)
        self.call()
        return self.part(f"msg_{self.row}")

    def answered(self, words="There are 42 rows."):
        """Its answer whole, ending the turn."""
        answer = f"msg_{self.row}"
        self.part(answer)
        return self.end(answer, "end_turn")


class BrowserNotificationTest(unittest.TestCase):
    def test_a_watch_leaves_actor_idle_and_disappears_on_end_or_expiry(self):
        c = Channel()
        pending = {"key": "instance:w1", "kind": "watch", "label": "Wait for sign-in",
                   "started": c.at, "expires": c.at + 10, "pending": True}
        c.add("browser.pending_notification", pending)
        state, why = reducer.as_read(c.state, c.agent, c.at)
        self.assertEqual(state.status, StatusCode.IDLE)
        self.assertEqual([(t["kind"], t["label"]) for _, t in why.tasks],
                         [("notification-browser-watch", "Wait for sign-in")])
        self.assertEqual(state.due, pending["expires"])
        expired, why = reducer.as_read(c.state, c.agent, pending["expires"])
        self.assertEqual(expired.status, StatusCode.IDLE)
        self.assertEqual(why.tasks, [])
        c.add("browser.pending_notification", dict(pending, pending=False))
        _, why = reducer.as_read(c.state, c.agent, c.at)
        self.assertEqual(why.tasks, [])

    def test_a_pending_watch_does_not_change_question_or_error_dismissal(self):
        asking = NoticeDismissalTest().asking()
        errored = Channel(harness="codex")
        errored.turn()
        errored.fact("turn_stopped", how="error", error="stopped")
        for channel, status, dismiss in (
            (asking, StatusCode.ASKING, {"call": "toolu_q", "ask_at": asking.at, "interrupt": True}),
            (errored, StatusCode.ERROR, {"source": "stop", "error_at": errored.at}),
        ):
            with self.subTest(status=status):
                channel.add("browser.pending_notification", {
                    "key": "instance:w1", "kind": "watch", "label": "Wait for sign-in",
                    "started": channel.at, "expires": channel.at + 10, "pending": True,
                })
                self.assertEqual(channel.state.status, status)
                channel.add("notice_dismissed", dismiss)
                state, why = reducer.as_read(channel.state, channel.agent, channel.at)
                self.assertEqual((state.status, state.asking, state.failing), (StatusCode.IDLE, None, None))
                self.assertEqual([task["kind"] for _, task in why.tasks], ["notification-browser-watch"])


class TurnTest(unittest.TestCase):
    def test_a_turn_runs_until_its_answer_ends_it(self):
        ch = Channel()
        self.assertEqual(ch.user().status, StatusCode.RUNNING)           # its message stored: the model is answering
        self.assertEqual(ch.call().status, StatusCode.RUNNING)
        ch.part("msg_1")
        ch.part("msg_1", "tool_call")
        self.assertEqual(ch.end("msg_1", "tool_use").status, StatusCode.RUNNING)   # waits on a tool
        ch.stored("agent_message")                                        # the next call carries it back
        ch.stored("tool_call")
        self.assertEqual(ch.stored("tool_output").status, StatusCode.RUNNING)
        ch.call()
        state = ch.answered()
        self.assertEqual(state.status, StatusCode.IDLE)                  # its answer ended the turn
        turn = state.memory.turn                                       # (the reducer's own: not what its state says)
        self.assertEqual((turn["n"], turn["calls"]), (1, 2))
        self.assertIsNotNone(turn["ended"])
        self.assertEqual(ch.stored("agent_message").status, StatusCode.IDLE)   # stored whole by the next call

    def test_a_turn_stored_whole_is_over_by_its_last_message(self):
        ch = Channel(harness="codex")
        ch.user()
        self.assertEqual(ch.stored("agent_message").status, StatusCode.IDLE)
        self.assertEqual(ch.stored("tool_call").status, StatusCode.RUNNING)

    def test_what_it_is_told_after_its_answer_leaves_the_turn_over(self):
        ch = Channel()
        ch.turn()
        ch.answered()
        self.assertEqual(ch.add("context_stream").status, StatusCode.IDLE)
        self.assertEqual(ch.add("app_call").status, StatusCode.IDLE)     # an app's record: not its conversation

    def test_an_answer_that_broke_off_is_dropped_at_the_next_call(self):
        ch = Channel()
        ch.turn()
        ch.answered()
        ch.user("and the columns?")
        ch.call()
        ch.part("msg_x")                                                 # streams, then breaks off: no end
        self.assertEqual(ch.state.status, StatusCode.RUNNING)
        ch.call()                                                         # a turn's call since: it is gone
        self.assertEqual(ch.state.status, StatusCode.RUNNING)            # the user's message is the newest

    def test_a_turn_left_unfinished_counts_as_over_after_STALE_SECONDS(self):
        ch = Channel()
        state = ch.turn()
        self.assertEqual(state.due, ch.at + reducer.STALE_SECONDS + reducer.LATER)   # when the clock alone changes it
        self.assertEqual(ch.tick(reducer.STALE_SECONDS - 1).status, StatusCode.RUNNING)
        state = ch.tick(2)
        self.assertEqual(state.status, StatusCode.IDLE)
        self.assertIsNone(state.due)

    def test_a_background_agents_report_is_no_message_of_the_user(self):
        ch = Channel()
        ch.turn()
        ch.answered()
        said = ch.state.memory.said_at
        ch.user("[Subagent hand-back] done", hand_back=True)
        self.assertEqual(ch.state.memory.said_at, said)


class UserTurnTest(unittest.TestCase):
    """What Finished is measured by (`user_turn_last`): the latest activity of the newest turn with a message of the
    user's own in it -- none another agent, a coordinator agent, a watch's news or an app delivered (its `delivered`
    record, before or after the message, or the `chat_stored` row of its send), but an app's sending the user's words."""

    ACTOR = {"from": "actor", "id": "a2", "name": "Tests", "text": "done"}

    def delivered(self, ch, text, cid="chat:1", sender=None):
        """The runtime's record of a delivery, as tail.py reads it: its words and send's id, its sender's from/by_user."""
        sender = sender or self.ACTOR
        return ch.add("delivered", {"text": text, "cid": cid, "from": sender.get("from"),
                                    "by_user": sender.get("by_user")})

    def users_then(self, ch):
        """A turn the user opened and its answer: its latest activity."""
        ch.turn("count the rows")
        ch.answered()
        return reducer.last(ch.state.memory)

    def test_the_users_turn_is_its_latest_activity(self):
        ch = Channel()
        m = ch.user("count the rows").memory
        self.assertEqual(reducer.user_turn_last(m), reducer.last(m))  # (no call yet: its newest event, as `last`)
        ch.call()
        ch.answered()
        self.assertEqual(reducer.user_turn_last(ch.state.memory), reducer.last(ch.state.memory))

    def test_a_turn_another_agent_opened_is_not_the_users(self):
        ch = Channel()
        theirs = self.users_then(ch)
        envelope = "Message from actor a2, \"Tests\" (answer it with: lighthouse actors send a2 \"...\"): done"
        self.delivered(ch, envelope)
        ch.turn(envelope)
        ch.answered()
        m = ch.state.memory
        self.assertGreater(reducer.last(m), theirs)
        self.assertEqual(reducer.user_turn_last(m), theirs)          # the answer to the actor: not the user's to read
        ch.turn("and the columns?")                                   # the user again
        self.assertEqual(reducer.user_turn_last(ch.state.memory), reducer.last(ch.state.memory))

    def test_a_record_stored_after_its_message_tells_it_the_same(self):
        ch = Channel()
        theirs = self.users_then(ch)
        ch.user("From the coordinator agent: go ahead")
        self.delivered(ch, "From the coordinator agent: go ahead", sender={"from": "coordinator", "id": "c"})
        ch.call()
        ch.answered()
        self.assertEqual(reducer.user_turn_last(ch.state.memory), theirs)

    def test_a_send_stored_in_other_words_is_known_by_its_row(self):
        """A message stored wrapped -- its words not the delivery's -- known by the `chat_stored` row of its send."""
        ch = Channel()
        theirs = self.users_then(ch)
        self.delivered(ch, "Update: actor a2 is done", cid="chat:9", sender={"from": "update", "id": "a2"})
        ch.user("The user sent a new message while you were working: Update: actor a2 is done")
        ch.add("chat_stored", {"cid": "chat:9", "row": ch.row})
        ch.call()
        ch.answered()
        self.assertEqual(reducer.user_turn_last(ch.state.memory), theirs)
        ch.add("chat_stored", {"cid": "chat:other", "row": ch.row})   # a send of the user's: no delivery's
        self.assertEqual(reducer.user_turn_last(ch.state.memory), theirs)

    def test_the_user_saying_something_in_another_agents_turn_makes_it_theirs(self):
        ch = Channel()
        self.users_then(ch)
        self.delivered(ch, "Message from actor a2: done")
        ch.turn("Message from actor a2: done")
        ch.user("and tell me when it is merged")                      # joins the turn, at work
        ch.call()
        ch.answered()
        self.assertEqual(reducer.user_turn_last(ch.state.memory), reducer.last(ch.state.memory))

    def test_an_app_sending_the_users_words_is_theirs_and_no_other_is(self):
        ch = Channel()
        theirs = self.users_then(ch)
        self.delivered(ch, "rename the column", cid="chat:n", sender={"from": "app", "id": "notes", "by_user": True})
        ch.turn("rename the column")
        ch.answered()
        mine = reducer.last(ch.state.memory)
        self.assertEqual(reducer.user_turn_last(ch.state.memory), mine)
        self.assertGreater(mine, theirs)
        self.delivered(ch, "(From the executor) npm test ended", cid="chat:e", sender={"from": "app", "id": "executor"})
        ch.turn("(From the executor) npm test ended")                 # an app's own notice
        ch.answered()
        self.assertEqual(reducer.user_turn_last(ch.state.memory), mine)
        said = "Message from actor a2: rename it"                    # by_user means nothing from an agent
        self.delivered(ch, said, cid="chat:a", sender={"from": "actor", "id": "a2", "by_user": True})
        ch.turn(said)
        ch.answered()
        self.assertEqual(reducer.user_turn_last(ch.state.memory), mine)

    def test_the_call_bringing_the_next_message_is_none_of_the_turn_before(self):
        """Claude Code's call is recorded before what it stores: the answer's last message, what the agent is told (a
        reminder, tools gone) and the next message -- neither the call nor the reminder the user's turn's."""
        ch = Channel()
        theirs = self.users_then(ch)
        envelope = "Message from the coordinator agent: go ahead"
        self.delivered(ch, envelope, sender={"from": "coordinator", "id": "c"})
        ch.call()                                                     # the next call, recorded first
        ch.stored("agent_message")                                    # the answer before, stored by it
        ch.add("context", text="<system-reminder>tools removed</system-reminder>")
        ch.user(envelope)
        ch.part("msg_n")
        ch.end("msg_n", "end_turn")
        m = ch.state.memory
        self.assertEqual(m.turn["n"], 2)                              # a turn of its own
        self.assertEqual(reducer.user_turn_last(m), theirs)

    def test_a_subagent_its_starter_alone_messaged_never_had_a_turn_of_the_users(self):
        ch = Channel()
        self.delivered(ch, "Count to 100", sender={"from": "actor", "id": "p"})
        ch.turn("Count to 100")
        ch.answered()
        self.assertIsNone(reducer.user_turn_last(ch.state.memory))

    def test_a_background_agents_report_leaves_the_turn_as_it_was(self):
        ch = Channel()
        self.delivered(ch, "Message from actor a2: done")
        ch.turn("Message from actor a2: done")
        ch.answered()
        ch.user("[Subagent hand-back] done", hand_back=True)
        ch.call()
        ch.answered()
        self.assertIsNone(reducer.user_turn_last(ch.state.memory))

    def test_with_no_call_recorded_the_turn_is_as_of_its_answer_as_last_is(self):
        """Its calls left behind (`ag home merge` copies a group's events alone): the user's turn is active as of its
        answer, as `last` has it -- not as of the answer's words, stored after it, nor a note stored later still. Else
        a look taken as of `last` never reaches it, and it is Finished for good."""
        ch = Channel()
        ch.user("count the rows")
        ch.part("m1")
        ch.end("m1", "end_turn")
        ch.add("agent_message", text="There are 42 rows.", after=0.2)
        ch.add("tool_output", after=180.0)
        m = ch.state.memory
        self.assertEqual(reducer.user_turn_last(m), reducer.last(m))
        ch.user("and the columns?")                           # a turn with no answer yet: none of `last`'s
        self.assertLessEqual(reducer.user_turn_last(ch.state.memory), reducer.last(ch.state.memory))
        fresh = Channel()                                     # neither a call nor an answer: its newest event
        m = fresh.user("count the rows").memory
        self.assertEqual(reducer.user_turn_last(m), reducer.last(m))


class EscTest(unittest.TestCase):
    def test_esc_before_the_answer_began(self):
        ch = Channel()
        ch.user()
        ch.call()
        state = ch.failed(agent_records.HUNG_UP, "client closed request", reached="nothing", withdrawn=True)
        self.assertEqual((state.status, state.stopped), (StatusCode.STOPPED, "esc"))   # the home's idle, stopped
        self.assertIsNone(state.failing)                                 # hung up on: no failure

    def test_esc_after_the_answer_began(self):
        ch = Channel()
        ch.turn()
        ch.part(f"msg_{ch.row - 1}", "tool_call")
        state = ch.failed(agent_records.HUNG_UP, "client closed request", reached="text")
        self.assertEqual((state.status, state.stopped), (StatusCode.STOPPED, "esc"))
        self.assertEqual(ch.turn("go on").status, StatusCode.RUNNING)    # the next message: a new turn
        self.assertEqual(ch.state.memory.turn["n"], 2)

    def test_the_record_says_it_was_interrupted(self):
        ch = Channel()
        ch.turn()
        state = ch.fact("turn_stopped", how="interrupted")
        self.assertEqual((state.status, state.stopped), (StatusCode.STOPPED, "esc"))

    def test_a_stop_from_the_turn_before_is_not_this_ones(self):
        ch = Channel()
        ch.turn()
        ch.fact("turn_stopped", how="interrupted")
        ch.add("user_message", text="go on", after=5.0)
        self.assertEqual(ch.state.status, StatusCode.RUNNING)

    def test_codex_completion_wins_over_a_disconnect_from_its_turn(self):
        for completion_first in (True, False):
            with self.subTest(completion_first=completion_first):
                ch = Channel(harness="codex")
                ch.user()
                ch.call()
                ch.stored("tool_output")
                if completion_first:
                    ch.fact("turn_stopped", how="over")
                ch.failed(agent_records.HUNG_UP, "client closed request", reached="text")
                if not completion_first:
                    ch.fact("turn_stopped", how="over")
                state, why = reducer.as_read(ch.state, ch.agent, ch.at, info=registry.info)
                self.assertEqual((state.status, state.stopped, why.cut), (StatusCode.IDLE, None, None))

    def test_codex_completion_does_not_hide_a_disconnect_from_the_next_call(self):
        ch = Channel(harness="codex")
        ch.turn()
        ch.fact("turn_stopped", how="over")
        ch.user("go on")
        ch.call()
        state = ch.failed(agent_records.HUNG_UP, "client closed request", reached="text")
        self.assertEqual((state.status, state.stopped), (StatusCode.STOPPED, "esc"))

    def test_a_record_that_ends_turns_ends_them(self):
        ch = Channel(harness="codex")
        ch.turn()
        self.assertEqual(ch.fact("turn_stopped", how="over").status, StatusCode.IDLE)
        claude = Channel()
        claude.turn()
        self.assertEqual(claude.fact("turn_stopped", how="over").status, StatusCode.RUNNING)   # its calls say so


class AskTest(unittest.TestCase):
    QUESTION = {"call": "toolu_q", "kind": "question",
                "questions": [{"question": "Which file?", "options": [{"label": "a.py"}, {"label": "b.py"}]}]}

    def asking(self, harness="claude"):
        ch = Channel(harness=harness)
        ch.turn()
        answer = f"msg_{ch.row - 1}"
        ch.part(answer, "tool_call")
        ch.end(answer, "tool_use")
        state = ch.fact("asked", **self.QUESTION)
        self.assertEqual(state.status, StatusCode.ASKING)
        self.assertEqual((state.asking.id, state.asking.kind, state.asking.text), ("toolu_q", AskKind.QUESTION, "Which file?"))
        self.assertEqual([o.label for o in state.asking.options], ["a.py", "b.py"])
        return ch

    def test_a_question_answered_there(self):
        ch = self.asking()
        state = ch.fact("ask_settled", call="toolu_q", how="answered", result="a.py")
        self.assertEqual((state.status, state.asking), (StatusCode.RUNNING, None))   # the turn goes on

    def test_a_question_answered_here(self):
        ch = self.asking()
        ch.session("session_made")
        ch.session(status="terminal")
        ch.add("answer_given", {"at": ch.at, "call": "toolu_q", "summary": "a.py", "expect": ["a.py"]})
        self.assertEqual(ch.state.status, StatusCode.ASKING)             # typed: not recorded yet
        state = ch.fact("ask_settled", call="toolu_q", how="answered", by="platform")
        self.assertEqual(state.status, StatusCode.RUNNING)

    def test_a_question_dismissed(self):
        ch = self.asking()
        ch.fact("ask_settled", call="toolu_q", how="dismissed")
        state = ch.fact("turn_stopped", how="interrupted")               # Esc: no call comes
        self.assertEqual((state.status, state.asking), (StatusCode.STOPPED, None))

    def test_an_ask_settled_before_its_own_fact_is_settled(self):
        ch = Channel()
        ch.turn()
        ch.fact("ask_settled", call="toolu_q", how="dismissed")
        self.assertEqual(ch.fact("asked", **self.QUESTION).status, StatusCode.RUNNING)

    def test_a_turn_opened_since_it_asked_no_longer_waits(self):
        ch = self.asking()
        ch.fact("message_sent", how="prompt", words="never mind", after=2.0)
        self.assertEqual(ch.state.status, StatusCode.RUNNING)

    def test_a_question_asked_as_the_turn_goes_on(self):
        ch = Channel(harness="codex")
        ch.turn()
        state = ch.fact("asked", **dict(self.QUESTION, call="q_async"), **{"async": True})
        self.assertEqual((state.status, state.asking.id), (StatusCode.RUNNING, "q_async"))

    def test_a_plan_offered_asks_where_its_terminal_is_the_runtimes(self):
        ch = Channel(harness="codex")
        ch.session("session_made")
        ch.session(status="terminal")
        ch.turn("plan the migration")
        ch.answered()
        state = ch.fact("asked", call="plan:1", kind="plan", plan="1. copy 2. switch")
        self.assertEqual((state.status, state.asking.kind), (StatusCode.ASKING, AskKind.PLAN))
        self.assertEqual(ch.add("terminal_input", {"at": ch.at + 1}).status, StatusCode.IDLE)   # typed there since

    def test_a_plan_offered_elsewhere_is_not_asked_here(self):
        ch = Channel(harness="codex")
        ch.turn("plan the migration")
        ch.answered()
        self.assertEqual(ch.fact("asked", call="plan:1", kind="plan", plan="1. copy").status, StatusCode.IDLE)

    def test_a_permission_settled(self):
        ch = Channel()
        ch.turn()
        answer = f"msg_{ch.row - 1}"
        ch.part(answer, "tool_call")
        ch.end(answer, "tool_use")
        state = ch.fact("asked", call="perm:1", kind="permission", tool="Bash", said="Run the tests")
        self.assertEqual((state.status, state.asking.kind, state.asking.text),
                         (StatusCode.ASKING, AskKind.PERMISSION, "Run the tests"))
        state = ch.fact("ask_settled", call="perm:1", how="answered", by="platform")   # answered here, dialog closed
        self.assertEqual(state.status, StatusCode.RUNNING)


class BackgroundTest(unittest.TestCase):
    def idle_with_a_task(self, ch):
        ch.turn()
        ch.fact("task_started", task="b1", kind="command", label="npm test")
        ch.answered()
        return ch.state

    def test_its_background_tasks_keep_it_BACKGROUND(self):
        ch = Channel()
        state = self.idle_with_a_task(ch)
        self.assertEqual((state.status, [t.text for t in state.background]), (StatusCode.BACKGROUND, ["npm test"]))
        ch.fact("task_activity", task="b1", after=reducer.STALE_SECONDS - 10)   # its output grew
        self.assertEqual(ch.tick(20).status, StatusCode.BACKGROUND)
        self.assertEqual(ch.fact("task_ended", task="b1", status="completed").status, StatusCode.IDLE)

    def test_a_stand_in_s_background_command_ends_with_the_executor_s_record_of_its_call(self):
        """A command a stand-in started in the background (step 23): Claude Code's own notice of its end never comes;
        the executor's `executor.ran` naming the call that started it ends it -- another call's does not."""
        ch = Channel()
        ch.turn()
        ch.fact("task_started", task="b1", kind="command", label="npm test", call="toolu_bg")
        ch.answered()
        self.assertEqual(ch.fact("executor.ran", call="toolu_other").status, StatusCode.BACKGROUND)
        self.assertEqual(ch.fact("executor.ran", call="toolu_bg").status, StatusCode.IDLE)

    def test_one_left_running_once_its_work_is_done_leaves_it_IDLE_and_listed(self):
        """A command its call said it leaves running (the stand-in Bash's `waited_on` False: a server) is no work the
        agent waits on: idle, the task listed all the same."""
        ch = Channel()
        ch.turn()
        ch.fact("task_started", task="b1", kind="command", label="Serve the docs preview", call="toolu_s", waited_on=False)
        state = ch.answered()
        self.assertEqual((state.status, [t.text for t in state.background]), (StatusCode.IDLE, ["Serve the docs preview"]))
        self.assertEqual(ch.tick(reducer.STALE_SECONDS - 10).status, StatusCode.IDLE)

    def test_one_it_waits_on_beside_one_left_running_keeps_it_BACKGROUND_until_it_ends(self):
        ch = Channel()
        ch.turn()
        ch.fact("task_started", task="b1", kind="command", label="Serve", call="toolu_s", waited_on=False)
        ch.fact("task_started", task="b2", kind="command", label="Run the tests", call="toolu_t", waited_on=True)
        self.assertEqual(ch.answered().status, StatusCode.BACKGROUND)
        state = ch.fact("executor.ran", call="toolu_t")             # the tests ended; the server runs on
        self.assertEqual((state.status, [t.text for t in state.background]), (StatusCode.IDLE, ["Serve"]))

    def test_one_whose_call_did_not_say_is_waited_on(self):
        ch = Channel()
        ch.turn()
        ch.fact("task_started", task="b1", kind="command", label="npm test", call="toolu_bg", waited_on="no")
        self.assertEqual(ch.answered().status, StatusCode.BACKGROUND)  # (not a boolean: not said)

    def test_one_whose_end_is_stored_before_its_start_never_runs(self):
        ch = Channel()
        ch.turn()
        ch.fact("executor.ran", call="toolu_bg")                    # a quick one: ended before its start was read
        ch.fact("task_started", task="b1", kind="command", label="true", call="toolu_bg")
        self.assertEqual(ch.answered().status, StatusCode.IDLE)

    def test_a_call_moved_to_the_background_as_it_ended_never_runs_though_its_end_is_stored_first(self):
        """A call Claude Code moved to the background as it ended (its own time limit reached as the delay before it is
        moved ran out): the task's end stored before its start, stamped a second before it -- never listed."""
        ch = Channel()
        ch.turn()
        ch.fact("task_ended", task="call-a", status="failed")
        ch.fact("task_started", task="call-a", kind="call", how="started", label="A slow lookup", call="toolu_a")
        state = ch.answered()
        self.assertEqual((state.status, state.background), (StatusCode.IDLE, []))

    def test_a_call_moved_to_the_background_ends_with_its_end_though_stamped_before_its_start(self):
        ch = Channel()
        ch.turn()
        ch.fact("task_started", task="call-b", kind="call", how="started", label="A long build", call="toolu_b")
        started = ch.at
        self.assertEqual(ch.answered().status, StatusCode.BACKGROUND)
        state = ch.fact("task_ended", task="call-b", status="failed", at=started - 0.004)
        self.assertEqual((state.status, state.background), (StatusCode.IDLE, []))

    def test_an_end_from_before_a_command_started_again_is_not_this_run_s(self):
        """A resumed agent's command started again: an end from before (its record read again from its start by a
        follower, stored late) leaves it running; its own end ends it."""
        ch = Channel()
        ch.turn()
        ch.fact("task_started", task="cmd-a", kind="command", label="Build the docs")
        started = ch.at
        ch.answered()
        state = ch.fact("task_ended", task="cmd-a", status="killed", at=started - 30)
        self.assertEqual((state.status, [t.text for t in state.background]), (StatusCode.BACKGROUND, ["Build the docs"]))
        self.assertEqual(ch.fact("task_ended", task="cmd-a", status="completed").status, StatusCode.IDLE)

    def test_a_command_s_start_stored_after_its_end_starts_nothing_but_one_started_again_runs(self):
        ch = Channel()
        ch.turn()
        ch.fact("task_ended", task="cmd-b", status="completed", at=ch.at + 3)    # stored first, stamped after its start
        ch.fact("task_started", task="cmd-b", kind="command", label="Run the tests")    # (stamped before its end)
        self.assertEqual((ch.answered().status, ch.state.background), (StatusCode.IDLE, []))
        state = ch.fact("task_started", task="cmd-b", kind="command", label="Run the tests")    # started again, after
        self.assertEqual((state.status, [t.text for t in state.background]), (StatusCode.BACKGROUND, ["Run the tests"]))

    def test_a_command_s_latest_end_holds_through_older_and_undated_ends_read_again(self):
        """Its run listed while it runs, then its end. An older end of it read again (its record read again from its
        start by a follower) and one with no time keep the latest end known: its start stored late, stamped after the
        older end, lists nothing. Started again after its end, it runs until its own end."""
        ch = Channel()
        ch.turn()
        ch.fact("task_started", task="cmd-c", kind="command", label="Serve the preview")
        started = ch.at
        state = ch.answered()
        self.assertEqual((state.status, [t.text for t in state.background]), (StatusCode.BACKGROUND, ["Serve the preview"]))
        self.assertEqual(ch.fact("task_ended", task="cmd-c", status="completed").background, [])   # its end, later
        ch.fact("task_ended", task="cmd-c", status="killed", at=started + 0.5)    # an older one, read again
        late = ch.fact("task_started", task="cmd-c", kind="command", label="Serve the preview", at=started + 1)
        self.assertEqual((late.status, late.background), (StatusCode.IDLE, []))
        ch.fact("task_ended", task="cmd-c", status="completed", at=None)          # one with no time
        late = ch.fact("task_started", task="cmd-c", kind="command", label="Serve the preview", at=started + 1)
        self.assertEqual((late.status, late.background), (StatusCode.IDLE, []))
        again = ch.fact("task_started", task="cmd-c", kind="command", label="Serve the preview")    # started again
        self.assertEqual((again.status, [t.text for t in again.background]), (StatusCode.BACKGROUND, ["Serve the preview"]))
        self.assertEqual(ch.fact("task_ended", task="cmd-c", status="completed").background, [])

    def test_the_ends_remembered_are_the_newest_ENDED_KEPT(self):
        ch = Channel()
        ch.turn()
        for k in range(reducer.ENDED_KEPT + 5):
            ch.fact("task_ended", task=f"t{k}", status="completed", after=0.01)
        ended = ch.state.memory.ended
        self.assertEqual(len(ended), reducer.ENDED_KEPT)
        self.assertEqual(list(ended)[-1], f"t{reducer.ENDED_KEPT + 4}")
        self.assertNotIn("t0", ended)

    def test_one_with_no_sign_of_life_counts_as_over_where_no_process_is_known(self):
        ch = Channel()
        self.idle_with_a_task(ch)
        self.assertEqual(ch.tick(reducer.STALE_SECONDS + 5).status, StatusCode.IDLE)

    def test_one_the_runtimes_process_runs_lasts_while_it_does(self):
        ch = Channel()
        ch.session("session_made")
        ch.session(status="terminal")
        self.idle_with_a_task(ch)
        self.assertEqual(ch.tick(reducer.STALE_SECONDS * 3).status, StatusCode.BACKGROUND)
        ended = ch.at + 1
        state = ch.session(status="stopped", ended=ended, kept=0)        # its process gone, and they with it
        self.assertEqual((state.status, state.background), (StatusCode.CLOSED, []))

    def test_a_task_of_an_earlier_process_is_not_this_ones(self):
        ch = Channel()
        self.idle_with_a_task(ch)
        ch.session("session_made")
        self.assertEqual(ch.session(status="terminal").status, StatusCode.IDLE)


class TodosTest(unittest.TestCase):
    """(step 30) Its own list of what it plans to do, as its task tools change it: set whole, an item added, one
    changed by its id or deleted -- said by the state with when it last changed."""

    def test_its_list_as_its_task_tools_leave_it(self):
        ch = Channel()
        ch.turn()
        item = lambda i, text, status="pending": {"id": i, "text": text, "active_form": None, "status": status}
        s = ch.fact("todos", op="set", items=[item("1", "Read"), item("2", "Write")])
        self.assertEqual([(i["id"], i["status"]) for i in s.todos], [("1", "pending"), ("2", "pending")])
        changed = s.todos_at
        self.assertIsNotNone(changed)
        s = ch.fact("todos", op="update", id="1", status="completed")
        s = ch.fact("todos", op="add", item=item("3", "Test"))
        s = ch.fact("todos", op="update", id="2", status="in_progress", active_form="Writing it")
        self.assertEqual([(i["id"], i["status"], i["active_form"]) for i in s.todos],
                         [("1", "completed", None), ("2", "in_progress", "Writing it"), ("3", "pending", None)])
        s = ch.fact("todos", op="update", id="3", status="deleted")
        self.assertEqual([i["id"] for i in s.todos], ["1", "2"])
        self.assertGreater(s.todos_at, changed)
        before = s.todos_at
        s = ch.fact("todos", op="update", id="9", status="completed")      # (none of its: the list as it was)
        self.assertEqual([i["id"] for i in s.todos], ["1", "2"])
        self.assertEqual(reducer.step(None, reducer.tick(START)).todos, [])
        self.assertEqual(says(s)["todos"], s.todos)                       # what the state says, as its versions tell it
        self.assertGreaterEqual(s.todos_at, before)

    def test_an_item_after_its_harness_cleared_a_done_list_starts_a_new_one(self):
        """Claude Code clears a list all completed itself, `done_cleared_after` seconds on, with no call to say so: an
        item added after that starts a new list; one added sooner, while an item is not done, or by a harness that does
        not clear its list (no `done_cleared_after`), joins the list."""
        item = lambda i, status="pending": {"id": i, "text": f"Step {i}", "active_form": None, "status": status}
        add = lambda ch, i, after=1.0, **more: ch.fact("todos", after=after, op="add", item=item(i), **more)
        done = lambda ch, i, after=1.0: ch.fact("todos", after=after, op="update", id=i, status="completed")
        ids = lambda s: [i["id"] for i in s.todos]

        def finished(**more):
            ch = Channel()
            ch.turn()
            for i in ("1", "2"):
                add(ch, i, **more)
            for i in ("1", "2"):
                done(ch, i)
            return ch

        ch = finished(done_cleared_after=5.0)                       # a later turn, long after: the old list is gone
        self.assertEqual(ids(add(ch, "3", after=60.0, done_cleared_after=5.0)), ["3"])
        self.assertEqual(ids(add(ch, "4", after=60.0, done_cleared_after=5.0)), ["3", "4"])   # "3" not done: kept
        ch = finished(done_cleared_after=5.0)                       # added with the last done (one batch): kept
        self.assertEqual(ids(add(ch, "3", after=0.0, done_cleared_after=5.0)), ["1", "2", "3"])
        ch = finished(done_cleared_after=5.0)                       # sooner than it clears: kept
        self.assertEqual(ids(add(ch, "3", after=4.0, done_cleared_after=5.0)), ["1", "2", "3"])
        ch = finished(done_cleared_after=5.0)                       # exactly then: gone
        self.assertEqual(ids(add(ch, "3", after=5.0, done_cleared_after=5.0)), ["3"])
        ch = finished()                                             # a harness that never clears it: kept
        self.assertEqual(ids(add(ch, "3", after=60.0)), ["1", "2", "3"])
        ch = Channel()                                              # an item still to do: kept, however long
        ch.turn()
        add(ch, "1", done_cleared_after=5.0)
        add(ch, "2", done_cleared_after=5.0)
        done(ch, "1")
        self.assertEqual(ids(add(ch, "3", after=60.0, done_cleared_after=5.0)), ["1", "2", "3"])


class NoticeDismissalTest(unittest.TestCase):
    QUESTION = AskTest.QUESTION
    asking = AskTest.asking

    def dismiss(self, ch, source, at):
        return ch.add("notice_dismissed", {"source": source, "error_at": at})

    def test_giving_up_on_a_model_call_then_dismissing_goes_idle(self):
        ch = Channel()
        ch.turn()
        ch.failed()
        failed_at = ch.at
        self.assertEqual(ch.tick(reducer.GIVE_UP_SECONDS + 1).status, StatusCode.ERROR)
        state = self.dismiss(ch, "failure", failed_at)
        self.assertEqual((state.status, state.stopped, state.failing), (StatusCode.IDLE, None, None))
        self.assertEqual(ch.turn("try another way").status, StatusCode.RUNNING)

    def test_dismissing_during_a_retry_leaves_it_running(self):
        ch = Channel()
        ch.user()
        ch.call()
        ch.failed()
        failed_at = ch.at
        ch.call()
        state = self.dismiss(ch, "failure", failed_at)
        self.assertEqual((state.status, state.failing), (StatusCode.RUNNING, None))
        self.assertEqual(ch.tick(reducer.GIVE_UP_SECONDS + 1).status, StatusCode.RUNNING)
        ch.failed(500, "new error")
        self.assertEqual(ch.state.failing.error, "new error")

    def test_dismissing_a_recorded_error_keeps_waited_on_background_work(self):
        ch = Channel(harness="codex")
        ch.turn()
        ch.fact("task_started", task="cmd1", kind="command", label="Build")
        state = ch.fact("turn_stopped", how="error", error="stopped")
        self.assertEqual(state.status, StatusCode.ERROR)
        state = self.dismiss(ch, "stop", ch.at)
        self.assertEqual((state.status, state.stopped, state.failing), (StatusCode.BACKGROUND, None, None))
        self.assertEqual([t.id for t in state.background], ["cmd1"])
        self.assertEqual(ch.fact("task_ended", task="cmd1").status, StatusCode.IDLE)

    def test_a_delayed_dismissal_neither_hides_nor_restores_a_newer_error(self):
        ch = Channel(harness="codex")
        ch.turn()
        ch.fact("turn_stopped", how="error", error="old")
        old = ch.at
        ch.turn("try again")
        ch.fact("turn_stopped", how="error", error="new")
        new = ch.at
        state = self.dismiss(ch, "stop", old)
        self.assertEqual((state.status, state.failing.error), (StatusCode.ERROR, "new"))
        self.assertEqual(self.dismiss(ch, "stop", new).status, StatusCode.IDLE)
        self.assertEqual(self.dismiss(ch, "stop", old).status, StatusCode.IDLE)

    def test_dismissing_a_waiting_question_goes_idle_in_either_record_order(self):
        for harness_wrote_first in (False, True):
            with self.subTest(harness_wrote_first=harness_wrote_first):
                ch = self.asking()
                asked_at = ch.at
                if harness_wrote_first:
                    ch.fact("ask_settled", call="toolu_q", how="dismissed")
                    ch.fact("turn_stopped", how="interrupted")
                state = ch.add("notice_dismissed", {"call": "toolu_q", "ask_at": asked_at, "interrupt": True})
                self.assertEqual((state.status, state.asking, state.stopped), (StatusCode.IDLE, None, None))
                if not harness_wrote_first:
                    state = ch.fact("turn_stopped", how="interrupted")
                    self.assertEqual((state.status, state.stopped), (StatusCode.IDLE, None))
                self.assertEqual(ch.turn("new question").status, StatusCode.RUNNING)

    def test_a_delayed_question_dismissal_preserves_a_newer_question(self):
        ch = self.asking()
        asked_at = ch.at
        ch.fact("ask_settled", call="toolu_q", how="answered")
        ch.call()
        ch.fact("asked", **dict(self.QUESTION, call="new"))
        state = ch.add("notice_dismissed", {"call": "toolu_q", "ask_at": asked_at, "interrupt": True})
        self.assertEqual((state.status, state.asking.id), (StatusCode.ASKING, "new"))

    def test_dismissing_an_async_question_leaves_the_turn_running(self):
        ch = Channel(harness="codex")
        ch.turn()
        ch.fact("asked", **dict(self.QUESTION, call="q_async"), **{"async": True})
        state = ch.add("notice_dismissed", {"call": "q_async", "ask_at": ch.at, "interrupt": False})
        self.assertEqual((state.status, state.asking), (StatusCode.RUNNING, None))


class FailingTest(unittest.TestCase):
    def test_a_failing_call_tried_again_then_given_up(self):
        ch = Channel()
        ch.user()
        ch.call()
        state = ch.failed()
        self.assertEqual((state.status, state.failing.error), (StatusCode.RUNNING, "rate_limit_error: slow down"))
        self.assertEqual(state.due, ch.at + reducer.GIVE_UP_SECONDS + reducer.LATER)   # from when it failed
        ch.call()                                                         # tried again: under way
        state = ch.tick(reducer.GIVE_UP_SECONDS * 2)
        self.assertEqual((state.status, state.failing.error), (StatusCode.RUNNING, "rate_limit_error: slow down"))
        ch.failed()                                                       # failed again: no try since
        self.assertEqual(ch.tick(reducer.GIVE_UP_SECONDS - 5).status, StatusCode.RUNNING)
        state = ch.tick(10)
        self.assertEqual((state.status, state.failing.error), (StatusCode.ERROR, "rate_limit_error: slow down"))
        self.assertEqual(ch.turn("try again").status, StatusCode.RUNNING)  # a new turn

    def test_a_failure_is_of_the_call_its_read_was(self):
        ch = Channel()
        ch.user()
        ch.add("model_call", {"kind": "turn", "harness": "claude"})      # calls named by no read, as the hook records
        ch.add("model_call", {"kind": "turn", "harness": "claude"})      # them: the first still waits on its answer
        state = ch.failed(agent_records.HUNG_UP, "client closed request", read=41)   # the first's read: ag reads in order
        self.assertEqual(state.status, StatusCode.RUNNING)               # the newest still under way
        state = ch.failed(agent_records.HUNG_UP, "client closed request", read=42)
        self.assertEqual((state.status, state.stopped), (StatusCode.STOPPED, "esc"))

    def test_a_call_a_later_one_carried_back_takes_no_other_calls_read(self):
        ch = Channel()
        ch.user()
        ch.add("model_call", {"kind": "turn", "harness": "claude"})      # its answer never named: no word of it comes
        ch.add("model_call", {"kind": "turn", "harness": "claude"})
        ch.stored("agent_message")                                        # carried back by the newest
        ch.stored("tool_call")
        ch.stored("tool_output")
        state = ch.failed(agent_records.HUNG_UP, "client closed request", read=57)
        self.assertEqual((state.status, state.stopped), (StatusCode.STOPPED, "esc"))   # the newest's: not the first's

    def test_with_its_record_followed_an_answered_error_waits_longer(self):
        ch = Channel()
        ch.add("session_file", {"harness": "claude", "path": "/made/up.jsonl"})
        ch.user()
        ch.call()
        ch.failed(529, "overloaded")
        self.assertEqual(ch.tick(reducer.GIVE_UP_SECONDS + 5).status, StatusCode.RUNNING)
        self.assertEqual(ch.tick(reducer.GIVE_UP_LONG).status, StatusCode.ERROR)

    def test_an_answer_ends_the_run(self):
        ch = Channel()
        ch.user()
        ch.call()
        ch.failed()
        ch.call()
        state = ch.answered()
        self.assertEqual((state.status, state.failing), (StatusCode.IDLE, None))

    def test_ERROR_from_the_record(self):
        ch = Channel()
        ch.turn()
        state = ch.fact("turn_stopped", how="error", error="API Error: 500", status=500)
        self.assertEqual((state.status, state.stopped, state.failing.error), (StatusCode.ERROR, "error", "API Error: 500"))
        self.assertEqual(ch.turn("go on").status, StatusCode.RUNNING)


class SessionTest(unittest.TestCase):
    def test_a_session_made_but_never_started(self):
        ch = Channel()
        state = ch.session("session_made", harness="claude", cwd="/w")
        self.assertEqual(state.status, StatusCode.IDLE)
        self.assertTrue(reducer.listed(state))
        self.assertFalse(reducer.listed(ch.session("session_discarded")))

    def test_starting_then_running_its_terminal(self):
        ch = Channel()
        ch.session("session_made")
        self.assertEqual(ch.session(status="starting").status, StatusCode.STARTING)
        self.assertEqual(ch.session(status="terminal").status, StatusCode.IDLE)
        self.assertEqual(ch.turn().status, StatusCode.RUNNING)

    def test_a_process_that_ended_is_CLOSED(self):
        ch = Channel()
        ch.session("session_made")
        ch.session(status="terminal")
        ch.turn()
        ch.answered()
        state = ch.session(status="stopped", ended=ch.at + 1, kept=0)
        self.assertEqual(state.status, StatusCode.CLOSED)
        self.assertEqual(ch.add("context_stream", after=5).status, StatusCode.CLOSED)   # told: no activity of its own
        ch.call()
        self.assertEqual(ch.answered().status, StatusCode.IDLE)          # used since (another process)

    def test_kept_is_IDLE_not_CLOSED(self):
        ch = Channel()
        ch.session("session_made")
        ch.session(status="terminal")
        ch.turn()
        ch.answered()
        state = ch.session(status="stopped", ended=ch.at + 1, kept=ch.at + 1)   # put away, to be resumed
        self.assertEqual(state.status, StatusCode.IDLE)

    def test_a_message_sent_from_chat_its_harness_has_not_taken(self):
        ch = Channel()
        ch.session("session_made")
        ch.session(status="terminal")
        ch.turn()
        ch.answered()
        state = ch.add("chat_sent", {"at": ch.at + 1, "text": "and the columns?", "cid": "c1"})
        self.assertEqual(state.status, StatusCode.RUNNING)
        self.assertEqual(ch.add("chat_sent", {"at": ch.at + 1, "text": "/compact"}).status, StatusCode.RUNNING)
        self.assertEqual(ch.tick(reducer.UNSEEN_SECONDS).status, StatusCode.IDLE)   # not seen: no longer shown at work

    def test_a_turn_cut_off_by_its_process_ending(self):
        ch = Channel()
        ch.session("session_made")
        ch.session(status="terminal")
        ch.turn()
        ch.session(status="stopped", ended=ch.at + 1, kept=0)
        state = ch.session(status="terminal")                            # run again: nothing since
        self.assertEqual((state.status, state.stopped), (StatusCode.STOPPED, "closed"))

    def test_a_session_that_could_not_start(self):
        ch = Channel()
        ch.session("session_made")
        state = ch.session(status="failed", last_error="could not run ag")
        self.assertEqual(state.status, StatusCode.FAILED)

    def test_an_adopted_one_is_as_its_events_say(self):
        ch = Channel()
        ch.turn()
        ch.answered()
        state = ch.session("session_made", adopted=True)
        self.assertEqual(state.status, StatusCode.IDLE)
        self.assertTrue(state.memory.session["adopted"])
        ch.session(status="terminal")
        self.assertEqual(ch.turn("next").status, StatusCode.RUNNING)


class HeldTest(unittest.TestCase):
    """A message its harness holds for its turn's end (`message_queued`, neither sent nor taken out): the turn goes on
    with it -- unless it was stored since, or went with the process that held it."""

    def held(self, ch, after=1.0):
        ch.turn()
        ch.fact("message_queued", queued="q1", words="and the columns?", after=after)
        return ch.answered()

    def test_an_answer_that_ends_the_turn_goes_on_with_it(self):
        ch = Channel()
        state = self.held(ch)
        self.assertEqual((state.status, state.queued), (StatusCode.RUNNING, ["and the columns?"]))
        state = ch.fact("message_sent", queued="q1", how="next", joins=True, words="and the columns?")
        self.assertEqual((state.status, state.queued), (StatusCode.IDLE, []))

    def test_one_stored_since_is_sent_whatever_its_record_says(self):
        ch = Channel()
        self.held(ch)
        state = ch.user("and  the columns?")                              # its sending's fact lost; stored all the same
        self.assertEqual((state.status, state.queued), (StatusCode.RUNNING, []))
        self.assertEqual(ch.answered().status, StatusCode.IDLE)
        ch = Channel()
        ch.turn()
        ch.user("and the columns?")                                      # stored before its fact came
        ch.fact("message_queued", queued="q1", words="and the columns?", after=0.0)
        self.assertEqual(ch.answered().queued, [])

    def test_one_queued_before_its_process_ended_went_with_it(self):
        ch = Channel()
        ch.session("session_made")
        ch.session(status="terminal")
        self.held(ch)
        state = ch.session(status="stopped", ended=ch.at + 1, kept=ch.at + 1)   # Claude Code's queue in its process
        self.assertEqual((state.status, state.queued), (StatusCode.IDLE, []))


class OverTest(unittest.TestCase):
    def test_an_answer_that_ended_its_turn_keeps_it_over_as_it_is_stored(self):
        ch = Channel()
        ch.turn()
        ch.answered()
        self.assertEqual(ch.stored("agent_reasoning").status, StatusCode.IDLE)   # its reasoning, stored before its words
        self.assertEqual(ch.stored("agent_message").status, StatusCode.IDLE)
        self.assertEqual(ch.user("next").status, StatusCode.RUNNING)


class ReadTest(unittest.TestCase):
    """A state as a read finds it (`as_read`): with the runtime's row of its session, and what is seen outside the log."""

    def over(self):
        ch = Channel()
        ch.turn()
        ch.answered()
        return ch

    def read(self, ch, row=None, after=1.0, **outside):
        return reducer.as_read(ch.state, ch.agent, ch.at + after, listed(row) if row is not None else None,
                               reducer.Outside(**outside), registry.info)[0]

    def test_the_runtimes_row_is_given_as_its_facts(self):
        ch = self.over()
        row = {"status": "terminal", "pid": 42, "since": ch.at, "terminal": True, "kept": 0, "ended": 0}
        self.assertEqual(self.read(ch, dict(row, status="starting")).status, StatusCode.STARTING)
        sent = [{"cid": "c1", "text": "and the columns?", "at": ch.at + 0.5}]
        self.assertEqual(self.read(ch, dict(row, sent=sent)).status, StatusCode.RUNNING)     # its harness not had it yet
        self.assertEqual(self.read(ch, dict(row, sent=sent, terminal=False)).status, StatusCode.IDLE)   # none to type in
        self.assertEqual(self.read(ch, dict(row, status="stopped", pid=None, ended=ch.at + 0.5)).status,
                         StatusCode.CLOSED)
        self.assertEqual(self.read(ch, {"status": "stopped", "kept": ch.at + 0.5}).status, StatusCode.IDLE)
        self.assertIsNone(ch.state.memory.session)                    # nothing given changed

    def test_what_is_seen_outside_the_log(self):
        ch = self.over()
        self.assertEqual(self.read(ch, alive=False).status, StatusCode.CLOSED)            # its process gone
        ch.user("and the columns?")
        self.assertEqual(self.read(ch, after=reducer.STALE_SECONDS + 5).status, StatusCode.IDLE)   # stale
        self.assertEqual(self.read(ch, after=reducer.STALE_SECONDS + 5, alive=True).status, StatusCode.RUNNING)
        dialog = {"id": "dialog:1", "kind": "dialog", "at": ch.at, "title": "Allow?", "options": ["Yes", "No"]}
        got = self.read(ch, dialog=dialog)
        self.assertEqual((got.status, got.asking.kind, got.asking.id), (StatusCode.ASKING, AskKind.PERMISSION, "dialog:1"))
        ch = self.over()
        self.assertEqual(self.read(ch, dialog=dialog).status, StatusCode.IDLE)             # a permission: as it runs
        self.assertEqual(self.read(ch, dialog=dict(dialog, menu=True)).asking.kind, AskKind.MENU)   # a menu: whatever
        self.assertEqual(self.read(ch, {"status": "terminal", "pid": 1}, queued=True).status, StatusCode.RUNNING)


class PureTest(unittest.TestCase):
    def test_a_batch_steps_as_each_does(self):
        events = [event(kind, i + 1, START + i, "a1", payload, text, read, answer)
                  for i, (kind, payload, read, answer, text) in enumerate([
                      ("user_message", None, None, None, "count the rows"),
                      ("model_call", {"kind": "turn", "harness": "claude"}, 1, None, None),
                      ("reply_part", {"type": "agent_message"}, None, "m1", None),
                      ("call_failed", {"status": 429, "error": "slow down"}, 1, None, None)])]
        one = None
        for e in events:
            one = reducer.step(one, e)
        self.assertEqual(reducer.step_all(None, events).to_dict(), one.to_dict())

    def test_a_step_changes_nothing_it_is_given(self):
        ch = Channel()
        ch.session("session_made")
        ch.session(status="terminal")
        ch.turn()
        ch.fact("task_started", task="b1", kind="command", label="npm test")
        ch.fact("asked", **AskTest.QUESTION)
        ch.failed()
        before = ch.state
        kept = copy.deepcopy(before.to_dict())
        for e in (event("ask_settled", 99, ch.at + 1, "a1", {"call": "toolu_q"}),
                  event("task_ended", 99, ch.at + 1, "a1", {"task": "b1", "at": ch.at}),
                  event("model_call", 99, ch.at + 1, "a1", {"kind": "turn"}),
                  event("session_state", 99, ch.at + 1, "a1", {"status": "stopped"}),
                  reducer.tick(ch.at + 5000)):
            reducer.step(before, e)
        self.assertEqual(before.to_dict(), kept)

    def test_the_same_events_the_same_state(self):
        one, two = Channel(), Channel()
        for ch in (one, two):
            ch.turn()
            ch.failed()
            ch.tick(30)
        self.assertEqual(one.state.to_dict(), two.state.to_dict())


class LateAnswerEndTest(unittest.TestCase):
    """An answer's end stored after the harness's next call came in: Codex and Claude Code send it once they have the
    whole answer, before its stream's end reaches the hook (2026-12-07: a Codex 0.174.0 turn read IDLE for 9.6 s of a
    model call). The end names its turn's call (`call`), and one naming an older call than the newest ends nothing --
    one naming none, as every end stored before, is read as ever."""

    def turn_call(self, c, call=None):
        """A turn's model_call as the hook records it: as it comes in, before its read (no read id)."""
        return c.add("model_call", {"kind": "turn", "harness": c.harness, **({"call": call} if call else {})})

    def end(self, c, answer, stop, read, call=None):
        return c.add("reply_end", {"stop": stop, **({"call": call} if call else {})}, answer_id=answer, read_id=read)

    def codex_turn(self, named=True, late=True):
        """Codex's turn of the benchmark (channel 24fb0d7a, rows 493-525): call b's answer (a script) streams, call c
        comes in with what it carried back, b's end comes after -- then c's answer and end. -> (the channel, the
        status after b's end)."""
        c = Channel(harness="codex")
        n = (lambda x: x) if named else (lambda x: None)
        c.user()
        self.turn_call(c, n("a"))
        c.part("resp_a", "tool_call")
        self.end(c, "resp_a", "completed", 1, n("a"))
        self.turn_call(c, n("b"))
        c.stored("tool_call")
        c.stored("tool_output")
        c.part("resp_b", "tool_call")
        if not late:
            self.end(c, "resp_b", "completed", 2, n("b"))
        self.turn_call(c, n("c"))
        c.stored("tool_call")
        c.stored("tool_output")
        at_late = self.end(c, "resp_b", "completed", 2, n("b")) if late else c.state
        return c, at_late

    def test_codex_s_older_call_s_end_after_the_next_call_ends_nothing(self):
        c, at_late = self.codex_turn()
        self.assertEqual(at_late.status, StatusCode.RUNNING)                  # its next call is under way
        self.assertFalse(reducer.over(reducer.memory_of(at_late)))
        calls = reducer.memory_of(at_late).calls
        self.assertEqual([(x["call"], x["ended"], x["id"]) for x in calls[-2:]], [("b", True, 2), ("c", False, None)])
        c.part("resp_c", "agent_message")
        done = self.end(c, "resp_c", "completed", 3, "c")
        self.assertEqual(done.status, StatusCode.IDLE)                       # its newest call's end: over
        newest = reducer.memory_of(done).calls[-1]
        self.assertEqual((newest["call"], newest["ended"], newest["id"]), ("c", True, 3))   # c's end, c's read

    def test_the_same_in_order_as_ever(self):
        _, in_order = self.codex_turn(late=False)
        self.assertEqual(in_order.status, StatusCode.RUNNING)

    def test_an_end_stored_before_calls_were_named_is_read_as_ever(self):
        _, at_late = self.codex_turn(named=False)
        self.assertEqual(at_late.status, StatusCode.IDLE)                    # (as it read before: the old misreading,
                                                                             #  kept for what was stored then)

    def test_claude_code_s_end_turn_after_a_call_a_task_s_notice_started(self):
        # (c66d4911 rows 711709-711760: its answer's end 14 s after the next call came in)
        c = Channel()
        c.user()
        self.turn_call(c, "a")
        c.part("msg_a", "agent_message")
        self.turn_call(c, "b")                                               # a background task's notice: a new call
        c.stored("agent_message")
        c.stored("context")
        late = self.end(c, "msg_a", "end_turn", 1, "a")
        self.assertEqual(late.status, StatusCode.RUNNING)
        c.part("msg_b", "agent_message")
        self.assertEqual(self.end(c, "msg_b", "end_turn", 2, "b").status, StatusCode.IDLE)

    def test_the_newest_call_s_own_end_after_a_context_between_its_parts_ends_the_turn(self):
        # (what a rule on parts known alone got wrong: a context event clears them, its end is still the turn's)
        c = Channel()
        c.user()
        self.turn_call(c, "a")
        c.part("msg_a", "agent_message")
        c.stored("context")
        self.assertEqual(self.end(c, "msg_a", "end_turn", 1, "a").status, StatusCode.IDLE)

    def test_a_side_call_s_end_between_turn_calls_changes_nothing(self):
        # (since b7cfe712 Codex's title and /recap calls reach the hook: a side call is no turn call -- its
        # model_call is not among the turn's calls, and an end naming it, which no hook writes now, ends nothing)
        def run(side):
            c = Channel(harness="codex")
            seen = [c.user()]
            seen.append(self.turn_call(c, "n"))
            seen.append(c.part("resp_n", "tool_call"))
            if side:
                seen.append(c.add("model_call", {"kind": "thread_title", "harness": "codex", "call": "t"}))
                seen.append(c.add("model_call", {"kind": "other", "harness": "codex"}))
                seen.append(self.end(c, "resp_t", "completed", None, "t"))
            seen.append(self.end(c, "resp_n", "completed", 1, "n"))
            seen.append(self.turn_call(c, "n2"))
            seen.append(c.stored("tool_output"))
            seen.append(c.part("resp_n2", "agent_message"))
            seen.append(self.end(c, "resp_n2", "completed", 2, "n2"))
            return [s.status for s in seen], c
        plain, _ = run(False)
        with_side, c = run(True)
        self.assertEqual(with_side[:3] + with_side[6:], plain)
        self.assertEqual(with_side[3:6], [plain[2]] * 3)                     # nothing it did changed a status
        self.assertNotIn("t", [x.get("call") for x in reducer.memory_of(c.state).calls])      # turns' calls alone

    def test_a_call_sent_again_after_a_hang_up_is_a_new_call_and_its_end_ends_the_turn(self):
        c = Channel()
        c.user()
        self.turn_call(c, "a")
        c.failed(agent_records.HUNG_UP, "the harness hung up before the answer was through", read=1, reached="nothing")
        self.turn_call(c, "a2")                                              # sent again: another request, another id
        c.part("msg_a2", "agent_message")
        self.assertEqual(self.end(c, "msg_a2", "end_turn", 2, "a2").status, StatusCode.IDLE)

    def test_a_failed_call_closes_and_ends_its_turn_as_before(self):
        def run(named):
            c = Channel()
            c.user()
            self.turn_call(c, "a" if named else None)
            seen = [c.failed(500, "api_error: overloaded", read=1)]
            seen += [c.tick(reducer.GIVE_UP_SECONDS + 1)]
            return [(s.status, s.failing is not None, reducer.over(reducer.memory_of(s))) for s in seen]
        self.assertEqual(run(True), run(False))


class LateHangUpTest(unittest.TestCase):
    """A hang-up stored after the harness's next call came in: Esc with a message queued -- Claude Code (2.1.341) stops
    the turn and sends what it queued at once, in a call that stores the message, while the stopped call's
    `call_failed` comes once ag's read for it is through (3ebfd38e rows 1566793-1566872: 2 s after; read as the new
    call's, the turn showed Interrupted as it went on, until its next call 14 s later). The failure names its call
    (`call`, as an answer's end does): one naming an older call than the newest fails that call alone -- one naming
    none, as every failure stored before, is read as ever."""

    def turn_call(self, c, call=None, after=1.0):
        """A turn's model_call as the hook records it: as it comes in, before its read (no read id)."""
        return c.add("model_call", {"kind": "turn", "harness": c.harness, **({"call": call} if call else {})},
                     after=after)

    def esc_with_a_message_queued(self, named=True):
        """The turn of 3ebfd38e: its call `a` under way, a message queued, Esc -- the record says the turn was
        interrupted, the queued message is sent at once in call `b`, then `a`'s hang-up is stored. -> (the channel,
        the status after the hang-up)."""
        c = Channel()
        c.user("do all harnesses end turns?")
        self.turn_call(c, "a")
        c.add("message_queued", {"at": c.at + 0.2, "queued": "q1", "text": "and any other?",
                                 "words": "and any other?"})
        c.add("terminal_input", {"at": c.at + 0.6})                        # Esc, typed from Chat
        stopped_at = c.at + 0.05                                           # the record's line, before `b` came in
        self.turn_call(c, "b", after=0.1)                                  # what it queued, sent at once
        c.user("and any other?", after=0.03)
        c.add("message_sent", {"at": stopped_at, "queued": "q1", "text": "and any other?", "words": "and any other?",
                               "how": "next", "joins": False}, after=0.25)
        c.add("turn_stopped", {"at": stopped_at, "how": "interrupted"}, after=0.0)
        late = c.add("call_failed", {"status": agent_records.HUNG_UP, "reached": "nothing", "withdrawn": True,
                                     "error": "the harness hung up before the answer was through: stopped by the user",
                                     **({"call": "a"} if named else {})}, after=1.8, read_id=1)
        return c, late

    def test_the_stopped_call_s_hang_up_after_the_next_call_stops_nothing(self):
        c, late = self.esc_with_a_message_queued()
        self.assertEqual((late.status, late.stopped), (StatusCode.RUNNING, None))   # at work on the queued message
        calls = reducer.memory_of(late).calls
        self.assertEqual([(x["call"], x["failed"]) for x in calls[-2:]], [("a", True), ("b", False)])
        self.assertIsNone(reducer.hung_up(reducer.memory_of(late)))
        c.part("msg_b", "agent_message")
        done = c.add("reply_end", {"stop": "end_turn", "call": "b"}, answer_id="msg_b", read_id=2)
        self.assertEqual((done.status, done.stopped), (StatusCode.IDLE, None))   # over as its answer says: not stopped

    def test_a_hang_up_naming_no_call_is_read_as_ever(self):
        _, late = self.esc_with_a_message_queued(named=False)
        self.assertEqual((late.status, late.stopped), (StatusCode.STOPPED, "esc"))   # (the old misreading, kept for
        #                                                                              what was stored then)

    def test_esc_on_the_newest_call_naming_it_stops_the_turn(self):
        c = Channel()
        c.user()
        self.turn_call(c, "a")
        c.part("msg_a", "thinking")
        state = c.failed(agent_records.HUNG_UP, "client closed request", read=1, reached="nothing", call="a")
        self.assertEqual((state.status, state.stopped), (StatusCode.STOPPED, "esc"))

    def test_a_hang_up_naming_a_call_no_longer_kept_changes_nothing(self):
        c = Channel()
        c.user()
        self.turn_call(c, "a")
        before = c.part("msg_a", "tool_call")
        state = c.failed(agent_records.HUNG_UP, "client closed request", read=1, reached="nothing", call="gone")
        self.assertEqual((state.status, state.stopped), (before.status, None))
        self.assertFalse(reducer.memory_of(state).calls[-1]["failed"])


if __name__ == "__main__":
    unittest.main()
