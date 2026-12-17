"""The home's one database (`ag home merge`'s): once `<home>/context.db` exists, every gatherer's database is that one
(ag's paths.merged), and a gatherer is a group of its channels -- those whose latest `group` record names it. The
platform lists each gatherer's actors as those of its group. (A gatherer's apps -- its instances and their notices --
are the platform's: its own tests.)"""
import os
import subprocess
import sys
import json
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from joined import joined  # noqa: E402
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lighthouse.agents.context.manager import Manager  # noqa: E402
from lighthouse.agents.context.store import connection, paths  # noqa: E402
from lighthouse.agents.context.policies.proactive_context_manager import ProactiveContextManager  # noqa: E402
from lighthouse.agents.knowledge.agents import home as view_home
from lighthouse.agents.knowledge.history import files, group as group_view, tasks as view_tasks  # noqa: E402
from lighthouse.core import home as platform_home  # noqa: E402
from lighthouse.agents.model import sender as model_sender  # noqa: E402
import codex_items  # noqa: E402
from channels import ch  # noqa: E402
from replies import insert  # noqa: E402
from scripted import PREAMBLE, ScriptedLLM, conversation  # noqa: E402
import scripted  # noqa: E402


class PathsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = paths.TRACE_DIR
        paths.TRACE_DIR = os.path.join(self.tmp.name, "groups")

    def tearDown(self):
        paths.TRACE_DIR = self.saved
        self.tmp.cleanup()

    def test_every_group_s_events_are_in_the_home_s_one_log(self):
        """Since step 21: one log, log.db, every group's; the context side's database beside it, agents/context.db."""
        self.assertTrue(paths.merged())
        self.assertEqual(paths.home_db(), os.path.join(self.tmp.name, "log.db"))
        self.assertEqual(paths.db_path("a"), os.path.join(self.tmp.name, "agents", "context.db"))
        self.assertEqual(paths.db_path("a"), paths.db_path("b"))


class MergedHomeTest(unittest.TestCase):
    """Gatherers `a` and `b` in the home's one database: c1 and c3 in group a, c2 in group b."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = paths.TRACE_DIR, paths.HOME
        paths.HOME = self.tmp.name
        paths.TRACE_DIR = os.path.join(paths.HOME, "groups")
        self.saved_home = platform_home.point_at(paths.HOME)
        for g in ("a", "b"):
            os.makedirs(paths.TRACE_DIR, exist_ok=True)
            with open(os.path.join(paths.TRACE_DIR, g + ".toml"), "w") as fh:
                fh.write('policy = "proactive_context_manager"\n')
        open(paths.home_db(), "w").close()                       # the home's one database
        self.m = Manager(ProactiveContextManager(codex_items.FORMAT, ScriptedLLM(), options={"min_context_tokens": 0}))
        items = codex_items.CodexItems(self.m)
        for gatherer, channel in (("a", "c1"), ("b", "c2"), ("a", "c3")):
            self.m.init(gatherer)
            insert(self.m, gatherer, ch(channel), [{"type": "group", "id": f"group:{channel}:1",
                                                    "payload": {"group": gatherer}}])
            for item in PREAMBLE + conversation(2, prefix=f"{channel} "):
                items.insert(gatherer, item, channel_id=channel)

    def tearDown(self):
        connection.release()                            # this thread's connections to the home: its files closed
        paths.TRACE_DIR, paths.HOME = self.saved
        platform_home.point_at(self.saved_home)
        self.tmp.cleanup()

    def listed(self, h):
        return {g["name"]: sorted(a["channel"] for a in g["agents"]) for g in h["gatherers"]}

    def test_every_gatherer_s_work_is_in_the_one_database(self):
        self.assertFalse(os.path.exists(os.path.join(paths.TRACE_DIR, "a", "context.db")))
        self.assertFalse(os.path.exists(os.path.join(paths.TRACE_DIR, "b", "context.db")))

    def told(self, channel, n, text, sender):
        """A message delivered to `channel` from `sender` -- its delivery's record, then the message as it was stored."""
        insert(self.m, "a", ch(channel), [
            {"type": "delivered", "id": f"delivered:{n}", "payload": {"text": text, "sender": sender}},
            {"type": "user_message", "id": f"user_message:{n}", "payload": {"role": "user", "content": text},
             "text": text, "properties": {"kind": "user", "words": text}}])

    def test_the_home_says_who_an_agent_s_last_message_is_from(self):
        """Step 30 (AgentAPI 10.15): the home's record of an agent says what it was last ASKED and who that is from
        (`last_user_message`, `last_user_by`: its delivery's Sender; None, the user's own), so the list's line of it reads
        the record, not the words. A notice that woke it -- an app's own message (the executor's note of a command's
        end) -- asks it nothing: the ask before it stays. An app carrying the user's words (a Notes line) and a
        coordinator agent's message are asks. The same read through the home's index as without it."""
        def last(kept=None):
            h = view_home.home([], kept) if kept is not None else view_home.home([])
            return next(a for g in h["gatherers"] for a in g["agents"] if a["channel"] == "c1")
        kept = view_home.Kept()

        def both(key):
            kept.changed("a", "c1")
            return last()[key], last(kept)[key]
        self.assertEqual(both("last_user_by"), (None, None))   # the user's own
        asked = last()["last_user_message"]
        said_at = last()["said_at"]
        note = "(From the executor: background command) Background command \"make\" completed (exit code 0)."
        self.told("c1", 9, note, model_sender.app("executor", "command_ended", {"command": "make", "code": 0}, note))
        self.assertEqual(both("last_user_message"), (asked, asked))       # the note asks nothing
        self.assertEqual(both("last_user_by"), (None, None))
        self.assertGreaterEqual(last()["said_at"], said_at)              # (yet a message came: said_at its)
        line = "(From my Notes, page \"Todo\", block ab12) water the plants"
        given = model_sender.app("notes", "line", {}, line, by_user=True)
        self.told("c1", 10, line, given)
        self.assertEqual(both("last_user_by"), (given, given))           # the user's words an app carries: an ask
        self.told("c1", 11, note + " ", model_sender.app("executor", "command_ended", {}, note + " "))
        self.assertEqual(both("last_user_by"), (given, given))
        ask = "Message from the coordinator agent: review the change."
        boss = model_sender.coordinator("k1", "everything", ask)
        self.told("c1", 12, ask, boss)
        self.assertEqual(both("last_user_by"), (boss, boss))             # a coordinator agent's: an ask

    def test_an_actor_told_only_watch_news_still_has_a_title(self):
        """A coordinator agent woken by watches alone: every message it has is news, which asks nothing -- its
        newest stays what it was last told, so it is listed by something all the same."""
        insert(self.m, "a", ch("c9"), [{"type": "group", "id": "group:c9:1", "payload": {"group": "a"}}])
        items = codex_items.CodexItems(self.m)
        for item in PREAMBLE:
            items.insert("a", item, channel_id="c9")
        first = "Update: actor c1 is done: its turn is over"
        second = "Update: actor c3 is done: its turn is over"
        self.told("c9", 20, first, model_sender.news(1, "c1", None, "its turn is over", first))
        news = model_sender.news(2, "c3", None, "its turn is over", second)
        self.told("c9", 21, second, news)
        kept = view_home.Kept()
        kept.changed("a", "c9")
        for got in (view_home.home([]), view_home.home([], kept)):
            a = next(a for g in got["gatherers"] for a in g["agents"] if a["channel"] == "c9")
            self.assertEqual((a["last_user_message"], a["last_user_by"]), (second, news))

    def test_each_gatherer_lists_the_actors_of_its_group(self):
        h = view_home.home([])
        self.assertEqual(self.listed(h), {"a": ["c1", "c3"], "b": ["c2"]})
        self.assertTrue(h["merged"])                              # the page lets actors move between groups

    def test_so_does_a_home_kept_between_reads(self):
        kept = view_home.Kept()
        self.assertEqual(self.listed(view_home.home([], kept)), {"a": ["c1", "c3"], "b": ["c2"]})
        kept.changed("a", "c2")                                  # told of another group's channel: not listed under a
        self.assertEqual(self.listed(view_home.home([], kept)), {"a": ["c1", "c3"], "b": ["c2"]})

    def move(self, kept, channel, was, to, told):
        """`channel` moved from group `was` to `to` as groups.py does it: its record, ag's word of it naming `told`."""
        self.moves = getattr(self, "moves", 1) + 1
        insert(self.m, told, ch(channel), [{"type": "group", "id": f"group:{channel}:{self.moves}",
                                            "payload": {"group": to, "was": was}}])
        kept.changed(told, channel)

    def test_an_actor_moved_leaves_its_old_group_in_a_home_kept_between_reads(self):
        kept = view_home.Kept()
        view_home.home([], kept)
        self.move(kept, "c3", "a", "b", told="b")                 # groups.move: ag told under the group it goes to
        self.assertEqual(self.listed(view_home.home([], kept)), {"a": ["c1"], "b": ["c2", "c3"]})
        self.move(kept, "c3", "b", "a", told="b")                 # ...or under another: its new group finds it all the same
        self.assertEqual(self.listed(view_home.home([], kept)), {"a": ["c1", "c3"], "b": ["c2"]})

    def test_an_actor_on_its_own_leaves_its_group_in_a_home_kept_between_reads(self):
        kept = view_home.Kept()
        view_home.home([], kept)
        self.move(kept, "c3", "a", "self:c3", told="a")           # groups.alone: ag told under the group it leaves
        self.assertEqual(self.listed(view_home.home([], kept)), {"a": ["c1"], "b": ["c2"], "self:c3": ["c3"]})
        self.assertEqual(self.listed(view_home.home([], kept)), {"a": ["c1"], "b": ["c2"], "self:c3": ["c3"]})

    def test_an_actor_on_its_own_again_is_listed_as_it_is_now(self):
        kept = view_home.Kept()
        view_home.home([], kept)
        self.move(kept, "c3", "a", "self:c3", told="a")
        view_home.home([], kept)
        self.move(kept, "c3", "self:c3", "a", told="a")
        view_home.home([], kept)
        items = codex_items.CodexItems(self.m)
        for item in conversation(1, prefix="c3 later "):         # asked while back in its group
            items.insert("a", item, channel_id="c3")
        kept.changed("a", "c3")
        view_home.home([], kept)
        self.move(kept, "c3", "a", "self:c3", told="a")
        [g] = [g for g in view_home.home([], kept)["gatherers"] if g["name"] == "self:c3"]
        self.assertIn("c3 later", g["agents"][0]["last_user_message"])

    def test_one_gatherer_read_alone(self):
        self.assertEqual(sorted(a["channel"] for a in view_home.group_agents("b", [])), ["c2"])

    def test_an_actor_whose_group_changed_is_listed_under_its_new_one(self):
        insert(self.m, "a", ch("c3"), [{"type": "group", "id": "group:c3:2", "payload": {"group": "b", "was": "a"}}])
        self.assertEqual(self.listed(view_home.home([])), {"a": ["c1"], "b": ["c2", "c3"]})


    def test_history_shows_a_gatherer_its_group_s_events_alone(self):
        self.assertEqual({e["channel"] for e in group_view.events("a")["events"]}, {"c1", "c3"})
        self.assertEqual({e["channel"] for e in group_view.events("b")["events"]}, {"c2"})
        self.assertEqual(set(view_tasks.tasks("a")["builds"]), {"c1", "c3"})

    def test_history_search_keeps_to_the_group(self):
        self.assertEqual(group_view.find("a", "c2 question")["hits"], [])
        self.assertTrue(group_view.find("b", "c2 question")["hits"])
        self.assertTrue(group_view.find("a", "c3 question")["hits"])


    def ran(self, gatherer, channel, *calls):
        """Calls of `channel`'s, Claude Code's (`name`, `input`), each with its result; a record after one -- (None,
        record) -- as the executor puts it in (or File activity did, before step 40)."""
        insert(self.m, gatherer, ch(channel), [{"type": "model_call", "id": f"model_call:{channel}",
                                                "payload": {"kind": "turn", "harness": "claude"}}])
        for k, (name, given) in enumerate(calls):
            n = f"{channel}-{len(self.calls)}"
            self.calls.append(n)
            if name is None:
                insert(self.m, gatherer, ch(channel), [{"type": "file_touched", "id": f"file_touched:{n}", "payload": given}])
                continue
            insert(self.m, gatherer, ch(channel), [
                {"type": "tool_call", "id": f"tool_call:{n}", "payload": {"role": "assistant", "content": [
                    {"type": "tool_use", "id": given.pop("_id", n), "name": name, "input": given}]}},
                {"type": "tool_output", "id": f"tool_output:{n}", "payload": {"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": n, "content": "ok"}]}}])

    calls: list = []

    def test_a_file_s_writers_are_read_once_each_under_its_own_gatherer(self):
        self.calls = []
        files.forget()
        self.ran("a", "c1", ("Bash", {"command": "echo hi > /w/one.txt"}))
        self.ran("b", "c2", ("Edit", {"file_path": "/w/two.txt", "old_string": "a", "new_string": "b"}))
        found = files.writers(["/w"], 0)
        self.assertEqual({rel: [(w["gatherer"], w["channel"], w["how"]) for w in ws] for rel, ws in found.items()},
                         {"one.txt": [("a", "c1", "created")], "two.txt": [("b", "c2", "modified")]})

    def test_who_changed_a_file_is_what_its_calls_say_not_in_a_temporary_folder(self):
        """Step 39b2: `lighthouse actors who`, the Files app's "changed lately" and LaTeX's who-changed (files.py's
        `writers`) list what each call said it changed -- a command's own writes (`cat >`, `sed -i`, a redirect, `rm`),
        a write's or an edit's file -- and, for the executor's file tools, its records; not a file in a temporary
        folder, nor one a call changed without saying so (File activity's watcher's records are not read)."""
        self.calls = []
        files.forget()
        self.ran("a", "c1",
                 ("Bash", {"command": "cat > /w/a.py <<'EOF'\nx = 1\nEOF"}),
                 ("Bash", {"command": "sed -i 's/x/y/' /w/b.py && python3 -m unittest > /w/out.log"}),
                 ("Bash", {"command": "rm /w/old.txt"}),
                 ("Bash", {"command": "echo note > /tmp/scratch.txt"}),                    # a temporary folder's
                 ("Bash", {"command": "npm run build"}),                                   # says it writes nothing
                 (None, {"call": "c1-5", "path": "/w/dist/app.js", "how": "created", "named": False}),  # its watcher's
                 ("mcp__ag-apps__executor_write", {"path": "/w/c.py", "content": "z = 3\n", "_id": "x1"}),
                 (None, {"call": "x1", "path": "/w/c.py", "how": "created", "named": True, "checked": True}))
        self.ran("b", "c2", ("mcp__ag-apps__executor_replace", {"path": "/w/c.py", "old": "z", "new": "w", "_id": "x2"}),
                 (None, {"call": "x2", "path": "/w/c.py", "how": "modified", "named": True, "checked": True}))
        got = {rel: [(w["channel"], w["how"]) for w in ws] for rel, ws in files.writers(["/w", "/tmp"], 0).items()}
        self.assertEqual(got, {"a.py": [("c1", "created")], "b.py": [("c1", "modified")], "out.log": [("c1", "modified")],
                               "old.txt": [("c1", "deleted")], "c.py": [("c2", "modified"), ("c1", "created")]})
        self.ran("a", "c3", ("Bash", {"command": "echo more >> /w/out.log"}))           # read on from what was read
        self.assertEqual([w["channel"] for w in files.writers(["/w"], 0)["out.log"]], ["c3", "c1"])

    def test_the_library_s_rule_for_a_change_no_call_names(self):
        """who.py's rule, for a reader with changes no call names (none of Lighthouse's since step 39b2): one is left out
        when another actor's call that names the file made it."""
        from lighthouse.utils.files import who
        hunk = lambda old, new: who.touched_lines({"hunks": [{"old": [old], "new": [new]}]})  # noqa: E731
        found = {"/w/x.py": [{"gatherer": "a", "channel": "c1", "at": 10.0, "how": "modified", "named": True,
                              "lines": hunk("a = 1", "a = 2")},
                             {"gatherer": "a", "channel": "c3", "at": 11.0, "how": "modified", "named": False,
                              "lines": hunk("a = 1", "a = 2")}],
                 "/w/out.txt": [{"gatherer": "b", "channel": "c2", "at": 12.0, "how": "created", "named": False,
                                 "lines": (frozenset(), frozenset())}]}
        got = {rel: [w["channel"] for w in ws] for rel, ws in who.writers(found, ["/w/"], 0).items()}
        self.assertEqual(got, {"x.py": ["c1"], "out.txt": ["c2"]})

    def test_the_writers_of_folders_one_inside_another_come_in_one_order_in_every_process(self):
        """A file under several of the folders asked is listed by its path from each: by path, whatever order a
        process's string hashing would give the folders -- the same answer, byte for byte, under two hash seeds."""
        self.calls = []
        for gatherer, channel, path in (("a", "c1", "/w/sub/deep/a.py"), ("b", "c2", "/w/sub/b.py"), ("a", "c3", "/w/c.py")):
            self.ran(gatherer, channel, ("Bash", {"command": f"echo x > {path}"}))
        folders = ["/w/sub/deep", "/w", "/w/sub", "/w/"]
        script = ("import json, sys\nfrom lighthouse.agents.knowledge.history import files\n"
                  "sys.stdout.write(json.dumps(files.writers(json.loads(sys.argv[1]), 0)))\n")
        env = {k: v for k, v in os.environ.items() if not k.startswith("LIGHTHOUSE_")}
        env.update(LIGHTHOUSE_HOME=self.tmp.name, PYTHONPATH=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        answers = [subprocess.run([sys.executable, "-c", script, json.dumps(folders)], env={**env, "PYTHONHASHSEED": seed},
                                  capture_output=True, check=True).stdout for seed in ("1", "2")]
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(list(json.loads(answers[0])), ["a.py", "b.py", "c.py", "deep/a.py", "sub/b.py",
                                                        "sub/deep/a.py"])

class FirstGroupTest(scripted.ServerHome):
    """In the home's one database ag's server puts a `group` record -- the gatherer the conversation was started under --
    before a conversation's first event, so that every conversation there is in a group; never over one it has."""

    def setUp(self):
        super().setUp()
        os.makedirs(paths.TRACE_DIR)
        open(paths.home_db(), "w").close()

    def stored(self):
        conn = joined(paths.home_db())
        try:
            return [(r, c, t, json.loads(p).get("group") if t == "group" else None) for r, c, t, p in conn.execute(
                "SELECT e.row_id, e.p_channel, t.name, e.payload_json FROM events e JOIN event_types t "
                "ON t.event_type_id = e.event_type_id ORDER BY e.row_id")]
        finally:
            conn.close()

    def groups(self):
        return [(c, g) for _, c, t, g in self.stored() if t == "group"]

    def put(self, gatherer, channel, *items):
        return self.ask({"op": "insert", "gatherer": gatherer, "properties": {"channel": channel},
                         "events": scripted.events(*items)})

    def test_a_conversation_starts_in_the_group_of_its_gatherer(self):
        self.put("a", "c1", scripted.DEV, scripted.user("q", 1))
        self.put("b", "c2", scripted.DEV, scripted.user("q", 1))
        self.put("a", "c1", scripted.user("more", 2))
        self.assertEqual(self.groups(), [("c1", "a"), ("c2", "b")])
        conn = joined(paths.home_db())
        self.addCleanup(conn.close)
        ids = [e for (e,) in conn.execute(
            "SELECT e.event_id FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id WHERE t.name = 'group'")]
        self.assertEqual(len(set(ids)), 2)              # one id each: a read returns an id once, whatever its channel
        self.assertEqual(next(t for _, c, t, _ in self.stored() if c == "c1"), "group")     # before its first event

    def test_never_over_a_record_it_has(self):
        self.put("a", "c1", scripted.DEV)
        self.ask({"op": "insert", "gatherer": "a", "properties": {"channel": "c1"},
                  "events": [{"type": "group", "id": "group:moved", "payload": {"group": "x", "was": "a"}}]})
        self.put("a", "c1", scripted.user("q", 1))                     # a new process: nothing known of c1
        self.assertEqual(self.groups(), [("c1", "a"), ("c1", "x")])

    def test_none_over_the_record_of_an_actor_started_on_its_own(self):
        """The platform puts its record in before its first call (groups.py's `start_alone`), through ag as the group it
        runs under: that record is the conversation's first, and ag adds none at its first call."""
        self.ask({"op": "insert", "gatherer": "a", "properties": {"channel": "c1"},
                  "events": [{"type": "group", "id": "group:c1:alone", "payload": {"group": "self:c1", "under": "a"}}]})
        self.put("a", "c1", scripted.DEV, scripted.user("q", 1))
        self.assertEqual(self.groups(), [("c1", "self:c1")])             # never in `a`, not even before it


if __name__ == "__main__":
    unittest.main()
