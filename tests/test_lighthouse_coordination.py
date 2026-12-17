"""(37.3b) The lighthouse app's coordination (apps/lighthouse/agent_tools/coordination.py, keeper.py), on fakes of the
platform's coordinate calls: send, new, close, wait and the reads made as the calling agent, answered as the tool always
answered; when, watches and unwatch the app's own, in today's words; its look -- a watch told once, a busy box given back
and told later, a refused grant ending the watch; what it keeps read back after the app was down, a due watch told
once then; the handover taken once, numbers going on after the highest; a subagent closed once it has answered, one
the user touched not."""
import json
import os
import stat
import sys
import tempfile
import unittest
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "apps", "lighthouse"))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse_app import Refused  # noqa: E402

from agent_tools import coordination  # noqa: E402
from agent_tools.keeper import Keeper  # noqa: E402
from agent_tools.store import Store  # noqa: E402

CALLER = SimpleNamespace(channel="c1", gatherer="g", call="k1")
TARGET = {"id": "t1", "channel": "t1", "name": "Docs", "status": "running", "group": "g", "last": 5.0,
          "harness": "claude", "you": False, "gatherer_agent": False}


class Platform:
    """The coordinate calls, faked: what each was asked kept; watches and subagents due as the test sets them."""

    def __init__(self):
        self.asked, self.due, self.busy, self.answered, self.refused = [], {}, set(), set(), set()
        self.telling = set()
        self.tells, self.closed, self.down = [], [], False      # watches.tell's next answers; grants closed
        self.handing = {"watches": [], "subagents": [], "next": 1}
        me = self

        class Part:
            def __init__(self, part):
                self.part = part

            def __getattr__(self, call):
                def made(*args):
                    me.asked.append((f"{self.part}.{call}",) + args)
                    return me.answer(f"{self.part}.{call}", *args)
                return made
        self.actors, self.grants, self.watches, self.subagents = (Part("actors"), Part("grants"), Part("watches"),
                                                                  Part("subagents"))

    def answer(self, call, *args):
        if call == "actors.call_as":
            _, op, given = args
            if op == "new" and given.get("subagent"):
                return {"content": [{"type": "text", "text": '{"started":true}'}], "isError": False,
                        "grant": "g1_sub", "subagent": "s1"}
            if op == "list":
                return {"content": [{"type": "text", "text": json.dumps({"actors": [TARGET]})}], "isError": False}
            return {"content": [{"type": "text", "text": f"{op} done"}], "isError": False}
        if call == "grants.mint":
            if args[1] == "me":
                raise Refused("that is you: your turn is over when you end it")
            return {"grant": f"g1_{args[1]}", "target": TARGET, "group": "g", "status": "running"}
        if call == "actors.shown":
            return {"shown": [TARGET if r == "t1" else {"id": r} for r in args[1]]}
        if call == "grants.revoke":
            return {"revoked": args[1] not in self.telling}
        if call == "grants.handover":
            got, self.handing = self.handing, {"watches": [], "subagents": [], "next": self.handing["next"]}
            return got
        if call == "grants.handed":
            return {"handed": args[0]}
        if call == "watches.look":
            if self.down:
                raise RuntimeError("the database service does not answer at /test/db.sock")
            looked = [{"id": w["id"], "group": w["group"], "seen_running": True, **self.due.get(w["id"], {})}
                      for w in args[0] if w["id"] not in self.refused and not w.get("ended")]
            self.closed += [w["id"] for w in args[0] if w.get("ended")]
            return {"looked": looked, "refused": [{"id": n, "why": "revoked (discarded)"} for n in self.refused
                                                  if any(w["id"] == n for w in args[0])] +
                    [{"id": w["id"], "why": "ended by its app"} for w in args[0] if w.get("ended")]}
        if call == "watches.tell":
            w = args[0]
            if self.tells:
                got = self.tells.pop(0)
                if isinstance(got, Exception):
                    raise got
                return got
            if w["id"] in self.busy:
                return {"told": False, "busy": "a dialog", "due": True, "look": {"tell": "idle"}}
            return {"told": True, "due": True, "look": self.due.get(w["id"], {})}
        if call == "subagents.look":
            return {"looked": [{"id": s["id"], "group": "g", "answered": s["id"] in self.answered}
                               for s in args[0] if s["id"] not in self.refused],
                    "refused": [{"id": s["id"], "why": "revoked (touched by the user)"} for s in args[0]
                                if s["id"] in self.refused]}
        if call == "subagents.close":
            return {"closed": True}
        raise AssertionError(call)

    def told(self):
        return [a for a in self.asked if a[0] == "watches.tell"]


def keeper(p, store=None, clock=None):
    store = store or Store(os.path.join(tempfile.mkdtemp(prefix="lighthouse-app-"), "coordination.db"))
    k = Keeper(p, store, now=clock or (lambda: 1000.0))
    k.handed_at = 1000.0                       # (no handover asked at its looks unless a test does)
    return k, store


def text(r):
    return r.content[0]["text"]


class ToolsTest(unittest.TestCase):
    def test_send_new_close_wait_and_the_reads_are_made_as_the_calling_agent(self):
        p = Platform()
        k, _ = keeper(p)
        h = coordination.handlers(k)
        for op in coordination.PASSED:
            got = h[f"agents_{op}"](p, {"ref": "t1"}, CALLER)
            self.assertFalse(got.is_error)
        self.assertEqual([a[:3] for a in p.asked], [("actors.call_as", "k1", op) for op in coordination.PASSED])
        h["agents_new"](p, {"text": "Port it.", "subagent": True}, CALLER)       # its grant kept: closed once answered
        self.assertEqual(k.subagents["s1"], {"id": "s1", "by": "c1", "grant": "g1_sub", "done": False})

    def test_send_s_with_agents_is_the_agent_layer_s_with_actors(self):
        """(DESIGN.md, "Agent, not actor") agents_send's `with_agents` is asked as the agent layer's `with_actors`, the
        same as one given `with_actors` as before -- one call, the same scope."""
        p = Platform()
        k, _ = keeper(p)
        h = coordination.handlers(k)
        h["agents_send"](p, {"ref": "coordinator", "text": "conflict", "with_agents": ["t2"]}, CALLER)
        h["agents_send"](p, {"ref": "coordinator", "text": "conflict", "with_actors": ["t2"]}, CALLER)
        self.assertEqual(p.asked[-1], p.asked[-2])
        self.assertEqual(p.asked[-1][3], {"ref": "coordinator", "text": "conflict", "with_actors": ["t2"]})
        h["agents_send"](p, {"ref": "coordinator", "text": "conflict", "with_agents": ["t2"], "with_actors": ["t9"]},
                         CALLER)                                  # both spellings given: with_agents taken
        self.assertEqual(p.asked[-1], p.asked[-2])

    def test_an_agent_call_s_answer_is_given_whole_a_send_s_waits_among_it(self):
        """(10.36 in 11.0) actors_send's SentTo `waits`, as the platform's call_as gave it: the tool's text unchanged."""
        sent = json.dumps({"sent": True, "to": TARGET, "session": {"status": "running", "terminal": False,
                                                                  "waits": "taken, not given yet: it goes to the agent "
                                                                           "once its turn ends"}})
        p = Platform()
        p.answer = lambda call, *args: {"content": [{"type": "text", "text": sent}], "isError": False}
        k, _ = keeper(p)
        got = coordination.handlers(k)["agents_send"](p, {"ref": "t1", "text": "hi"}, CALLER)
        self.assertEqual((got.is_error, text(got)), (False, sent))

    def test_when_watches_and_unwatch_answer_in_today_s_words(self):
        p = Platform()
        p.handing["next"] = 8
        k, _ = keeper(p)
        k.handover()
        h = coordination.handlers(k)
        got = json.loads(text(h["agents_when"](p, {"ref": "t1", "note": "  then merge  "}, CALLER)))
        self.assertEqual(got, {"watch": 8, "target": TARGET, "note": "then merge"})         # numbers on after 7
        self.assertEqual(k.watches[8]["seen_running"], True)                                # running as it was asked
        listed = json.loads(text(h["agents_watches"](p, {}, CALLER)))["watches"]
        self.assertEqual(listed, [{"watch": 8, "note": "then merge", "created": 1000.0, "target": TARGET}])
        self.assertIn(("actors.shown", "k1", ["t1"]), p.asked)
        self.assertEqual(text(h["agents_unwatch"](p, {"watch": "x"}, CALLER)),
                         "which watch? Its number, as `lighthouse agents watches` lists it")
        other = SimpleNamespace(channel="c2", gatherer="g", call="k2")
        self.assertEqual(text(h["agents_unwatch"](p, {"watch": 8}, other)), "you have no watch 8 waiting")
        self.assertEqual(json.loads(text(h["agents_unwatch"](p, {"watch": 8}, CALLER))), {"dropped": 8})
        self.assertIn(("grants.revoke", "k1", "g1_t1"), p.asked)
        self.assertEqual(json.loads(text(h["agents_watches"](p, {}, CALLER))), {"watches": []})
        refused = h["agents_when"](p, {"ref": "me"}, CALLER)
        self.assertEqual((refused.is_error, text(refused)), (True, "that is you: your turn is over when you end it"))


class UnwatchRaceTest(unittest.TestCase):
    def test_a_watch_being_told_is_not_dropped_too_and_one_dropped_is_not_told(self):
        p = Platform()
        k, _ = keeper(p)
        h = coordination.handlers(k)
        h["agents_when"](p, {"ref": "t1"}, CALLER)
        p.telling.add("g1_t1")                                              # (the look's claim under way at the core)
        got = h["agents_unwatch"](p, {"watch": 1}, CALLER)
        self.assertEqual((got.is_error, text(got)), (True, "you have no watch 1 waiting"))
        self.assertEqual(k.watches[1]["done"], False)                       # (its telling ends it: told)
        h["agents_when"](p, {"ref": "t9"}, CALLER)                          # (another grant: none under way)
        self.assertEqual(json.loads(text(h["agents_unwatch"](p, {"watch": 2}, CALLER))), {"dropped": 2})
        k.end_watch(k.watches[2], "not told: grant refused")              # (a look that raced it: dropped kept)
        self.assertEqual(k.watches[2]["outcome"], "dropped")


class LookTest(unittest.TestCase):
    def watched(self, p, k):
        return coordination.handlers(k)["agents_when"](p, {"ref": "t1"}, CALLER)

    def test_a_due_watch_is_told_once(self):
        p = Platform()
        k, _ = keeper(p)
        self.watched(p, k)
        k.look()
        self.assertEqual(p.told(), [])                                    # not due yet
        p.due[1] = {"tell": "idle"}
        k.look()
        k.look()
        self.assertEqual(len(p.told()), 1)
        self.assertEqual((k.watches[1]["done"], k.watches[1]["outcome"]), (True, "told"))

    def test_a_busy_box_is_given_back_and_the_watch_told_at_a_later_look(self):
        p = Platform()
        k, _ = keeper(p)
        self.watched(p, k)
        p.due[1] = {"tell": "idle"}
        p.busy.add(1)
        k.look()
        self.assertEqual((k.watches[1]["done"], k.watches[1]["outcome"]), (False, "due idle: a dialog"))
        p.busy.clear()
        k.look()
        self.assertEqual(p.told()[-1][1]["outcome"], "due idle: a dialog")     # (the end it missed: told as then)
        self.assertEqual(k.watches[1]["done"], True)

    def test_a_refused_grant_ends_the_watch_untold(self):
        p = Platform()
        k, _ = keeper(p)
        self.watched(p, k)
        p.refused.add(1)
        k.look()
        self.assertEqual((k.watches[1]["done"], p.told()), (True, []))
        self.assertIn("grant refused", k.watches[1]["outcome"])

    def test_a_telling_that_asked_nothing_is_asked_again_and_the_watch_told_once(self):
        p = Platform()
        k, store = keeper(p)
        self.watched(p, k)
        p.due[1] = {"tell": "idle"}
        p.tells = [{"told": False, "due": False, "look": None, "retry": "the database service does not answer"}] * 2
        k.look()
        k.look()
        self.assertEqual((k.watches[1]["done"], k.watches[1]["outcome"]), (False, None))
        k.look()
        k.look()
        self.assertEqual((len(p.told()), k.watches[1]["outcome"], p.closed), (3, "told", []))

    def test_a_telling_that_may_have_reached_its_watcher_is_not_asked_again_and_its_grant_is_closed(self):
        p = Platform()
        k, store = keeper(p)
        for _ in range(3):
            self.watched(p, k)
            p.due[k.next - 1] = {"tell": "idle"}
        p.tells = [RuntimeError("the database service does not answer at /test/db.sock"),
                   {"told": True, "due": True, "look": {"tell": "idle"}, "unsettled": True},
                   {"told": False, "failed": "no actor to tell", "due": True, "look": {"tell": "idle"},
                    "unsettled": True}]
        p.down = False
        k.look()                                                           # (each told once, ended, to be settled)
        self.assertEqual([(w["done"], w.get("settle")) for w in k.watches.values()], [(True, True)] * 3)
        self.assertEqual([w["outcome"] for w in k.watches.values()],
                         ["not told: the database service does not answer at /test/db.sock", "told",
                          "not told: no actor to tell"])
        p.down = True
        with self.assertRaises(RuntimeError):
            k.look()                                                       # (not closed yet: asked again)
        p.down = False
        again, _ = keeper(p, store)                                        # (and after the app was down)
        again.read()
        again.look()
        again.look()
        self.assertEqual((len(p.told()), p.closed), (3, [1, 2, 3]))        # (told once each, closed once each)
        self.assertEqual([w.get("settle") for w in store.load()[0]], [False] * 3)

    def test_watches_an_outage_ended_untold_before_have_their_grants_closed_and_are_not_told(self):
        p = Platform()
        k, store = keeper(p)
        outcomes = ("not told: the database service at /test/db.sock has not answered for 15 s",
                    "not told: the server's database service is not reached from this machine",
                    "not told: no actor to tell", "told")
        for n, outcome in enumerate(outcomes, start=1):
            self.watched(p, k)
            store.put("watch", n, {**k.watches[n], "outcome": outcome, "done": True})
            p.due[n] = {"tell": "idle"}
        again, _ = keeper(p, store)
        again.read()
        again.look()
        again.look()
        self.assertEqual((p.told(), p.closed), ([], [1, 2]))
        self.assertEqual([w["outcome"] for w in store.load()[0]], list(outcomes))

    def test_what_it_keeps_is_read_back_after_the_app_was_down_and_a_due_watch_told_once_then(self):
        p = Platform()
        k, store = keeper(p)
        self.watched(p, k)
        p.due[1] = {"tell": "idle"}                                        # its target ended while the app was down
        again, _ = keeper(p, store)
        again.read()
        again.look()
        again.look()
        self.assertEqual(len(p.told()), 1)
        self.assertEqual(again.next, 2)                                     # (its numbers go on)

    def test_restart_recovers_only_watches_falsely_refused_during_a_database_outage(self):
        p = Platform()
        k, store = keeper(p)
        outcomes = ("grant refused: the database service at /test/db.sock has not answered for 2 s",
                    "grant refused: the database service does not answer at /test/db.sock",
                    "grant refused: revoked (discarded)",
                    "not told: the database service does not answer at /test/db.sock")
        for n, outcome in enumerate(outcomes, start=1):
            self.watched(p, k)
            k.end_watch(k.watches[n], outcome)
            p.due[n] = {"tell": "idle"}
        again, _ = keeper(p, store)
        again.read()
        again.look()
        again.look()
        self.assertEqual([a[1]["id"] for a in p.told()], [1, 2])
        self.assertEqual([w["outcome"] for w in store.load()[0]], ["told", "told", *outcomes[2:]])

    def test_recovered_watches_with_used_or_revoked_grants_settle_without_delivery(self):
        p = Platform()
        k, store = keeper(p)
        for n in (1, 2):
            self.watched(p, k)
            k.end_watch(k.watches[n], "grant refused: the database service does not answer at /test/db.sock")
        answer = p.answer

        def with_refusals(call, *args):
            if call == "watches.look":
                return {"refused": [{"id": 1, "why": "already used"}, {"id": 2, "why": "revoked (discarded)"}]}
            return answer(call, *args)

        p.answer = with_refusals
        again, _ = keeper(p, store)
        again.read()
        again.look()
        again.look()
        self.assertEqual(p.told(), [])
        self.assertEqual([w["outcome"] for w in store.load()[0]],
                         ["grant refused: already used", "grant refused: revoked (discarded)"])

    def test_the_handover_is_taken_once_and_numbers_go_on_after_the_highest(self):
        p = Platform()
        w = {"id": 7, "group": "g", "watcher": "c1", "target": "t1", "note": "word for word", "created": 1.0,
             "seen_running": False, "outcome": None, "grant": "g1_h7"}
        p.handing = {"watches": [w], "subagents": [{"id": "s9", "by": "c1", "group": "g", "grant": "g1_s9"}],
                     "next": 8}
        k, _ = keeper(p)
        self.assertEqual(k.handover(), {"watches": 1, "subagents": 1})
        self.assertEqual(k.handover(), {"watches": 0, "subagents": 0})      # (the second takes nothing)
        self.assertEqual([a for a in p.asked if a[0] == "grants.handed"], [("grants.handed", [7], ["s9"])])
        self.assertEqual((k.watches[7]["note"], k.next), ("word for word", 8))

    def test_a_subagent_is_closed_once_it_has_answered_and_one_the_user_touched_never(self):
        p = Platform()
        k, _ = keeper(p)
        k.add_subagent("s1", "c1", "g1_s1")
        k.add_subagent("s2", "c1", "g1_s2")
        p.refused.add("s2")
        k.look()
        self.assertEqual([a for a in p.asked if a[0] == "subagents.close"], [])
        p.answered.add("s1")
        k.look()
        k.look()
        self.assertEqual([a for a in p.asked if a[0] == "subagents.close"], [("subagents.close", "s1", "c1", "g1_s1")])
        self.assertEqual((k.subagents["s1"]["done"], k.subagents["s2"]["done"]), (True, True))


class StoreTest(unittest.TestCase):
    def test_each_is_kept_as_it_is_now_in_a_file_its_owner_alone_reads(self):
        p = Platform()
        k, store = keeper(p)
        coordination.handlers(k)["agents_when"](p, {"ref": "t1", "note": "n"}, CALLER)
        k.add_subagent("s1", "c1", "g1_s1")
        k.end_watch(k.watches[1], "told")
        watches, subagents = store.load()
        self.assertEqual([(w["id"], w["done"], w["outcome"], w["grant"]) for w in watches], [(1, True, "told", "g1_t1")])
        self.assertEqual(subagents, [{"id": "s1", "by": "c1", "grant": "g1_s1", "done": False}])
        self.assertEqual(stat.S_IMODE(os.stat(store.path).st_mode), 0o600)

    def test_a_told_watch_is_kept_told_before_it_is_forgotten(self):
        """One told and then the app gone: read back told, never told again."""
        p = Platform()
        k, store = keeper(p)
        coordination.handlers(k)["agents_when"](p, {"ref": "t1"}, CALLER)
        p.due[1] = {"tell": "idle"}
        k.look()
        again, _ = keeper(p, store)
        again.read()
        again.look()
        self.assertEqual(len(p.told()), 1)


if __name__ == "__main__":
    unittest.main()
