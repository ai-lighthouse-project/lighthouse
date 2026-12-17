"""Context sources (protocol 1.5; DESIGN.md "Steps 16-21", 3.6): the SDK's process and its wire, the agent layer's asks
before a call -- in time, late, failing; marks; texts and resets -- and its host under a supervisor: the process
started, taken back, handed what it watches, its inserts checked, turned off after three crashes in a minute, and
stopped as a host starts again once its app is gone or refused (step 40.1), on the home and on a client."""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "lighthouse", "sdk"))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.interface import Event, EventType  # noqa: E402
from lighthouse.agents.context.manager import Manager  # noqa: E402
from lighthouse.agents.context.store import operations as store  # noqa: E402
from lighthouse.agents.context.store import connection, paths  # noqa: E402
from lighthouse.agents.context.interface import Property  # noqa: E402
from lighthouse.agents.context.interface.policy import Context, Policy  # noqa: E402
from lighthouse.agents.context.sources import asking, found, marks  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402

SOURCE = '''
import json, os, time
from lighthouse_app.context_source import ContextSource

class Echo(ContextSource):
    """Answers each ask with one `told` event saying what it was told; sleeps or fails where told to."""

    def __init__(self):
        self.watched_events = []

    def before_call(self, call):
        how = open(os.path.join(os.path.dirname(__file__), "how")).read().strip() if os.path.exists(
            os.path.join(os.path.dirname(__file__), "how")) else ""
        if how.startswith("sleep"):
            time.sleep(float(how.split()[1]))
        if how == "fail":
            raise RuntimeError("no")
        n = len(call.texts or [])
        return [{"type": "told", "id": f"told:{call.asked}", "payload": {"since": call.since, "reset": call.reset,
                 "texts": call.texts, "agent": call.agent, "folder": call.folder}, "text": f"told {n}"}]

    def started(self):
        if os.path.exists(os.path.join(os.path.dirname(__file__), "crash")):
            raise SystemExit(3)

    def watched(self, events):
        with open(os.path.join(self.lighthouse.data, "watched.log"), "a") as fh:
            for e in events:
                fh.write(json.dumps({"row": e.get("row"), "type": e.get("type"), "agent": e.get("agent")}) + "\\n")
        for e in events:
            self.lighthouse.events.insert([{"type": "told", "id": f"seen:{e['row']}", "payload": {"row": e["row"]},
                                         "properties": {"channel": e["agent"]}}], group=e["group"])
            self.lighthouse.events.insert([{"type": "secret", "id": f"no:{e['row']}", "payload": {}}], group=e["group"])
'''

MANIFEST = '''
name = "echo"
version = "1"
lighthouse = "1.5"

[capabilities]
context = true
transcript = true
reads = ["note"]

[context_source]
entry = "echo_source:Echo"
outputs = ["told"]
texts = true
watches = ["note"]
default = "on"
'''


class Plain(Policy):
    name = "plain"
    event_types = [EventType("note", (Property("channel", identifies=True),)), EventType("told", (Property("channel", identifies=True),))]

    def read(self, conn, read):
        rows = store.rows(conn, match=read.properties)
        return Context([r.payload for r in rows], [store.Ref(r.row_id, None) for r in rows], None)


def _app(folder: str, name: str = "echo") -> str:
    app = os.path.join(folder, name)
    os.makedirs(app)
    with open(os.path.join(app, "app.toml"), "w") as fh:
        fh.write(MANIFEST.replace('name = "echo"', f'name = "{name}"'))
    with open(os.path.join(app, "echo_source.py"), "w") as fh:
        fh.write(SOURCE)
    return app


def _env(data: str, token: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("LIGHTHOUSE_APP",)}
    env["PYTHONPATH"] = os.pathsep.join([ROOT, os.path.join(ROOT, "lighthouse", "sdk")])
    env.update(LIGHTHOUSE_SOURCE_TOKEN=token, LIGHTHOUSE_SOURCE_DATA=data, LIGHTHOUSE_SOURCE_NAME="echo")
    return env


class Running:
    """A source's process, run as its host runs it, and its record in a home's run/."""

    def __init__(self, home: str, app: str, token: str = "t0k"):
        self.sock = homes.source_socket(home, "echo")
        self.data = os.path.join(home, "apps", "echo", "data")
        os.makedirs(self.data, exist_ok=True)
        self.proc = subprocess.Popen([sys.executable, "-P", "-m", "lighthouse_app.context_source", "--folder", app,
                                      "--entry", "echo_source:Echo", "--socket", self.sock, "--name", "echo"],
                                     env=_env(self.data, token), cwd=app, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        end = time.time() + 10
        while not os.path.exists(self.sock) and time.time() < end:
            time.sleep(0.02)
        homes.run(home, make=True)
        with open(homes.source_record(home, "echo"), "w") as fh:
            json.dump({"name": "echo", "socket": self.sock, "token": token, "off": None}, fh)

    def stop(self):
        self.proc.terminate()
        self.proc.wait(5)
        self.proc.stderr.close()


class Hosted(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home")
        os.makedirs(os.path.join(self.home, "ag"))
        apps = os.path.join(self.tmp.name, "apps")
        os.makedirs(apps)
        self.app = _app(apps)
        self.saved = (paths.TRACE_DIR, os.environ.get(found.FIRST_PARTY_ENV), os.environ.get(found.PATH_ENV))
        paths.TRACE_DIR = os.path.join(self.home, "groups")
        os.environ[found.FIRST_PARTY_ENV] = apps
        os.environ[found.PATH_ENV] = apps
        shipped, found.SHIPPED = found.SHIPPED, apps                  # the test's apps alone, none of Lighthouse's
        self.addCleanup(setattr, found, "SHIPPED", shipped)
        self.src = Running(self.home, self.app)
        self.lines = []
        self.asker = asking.Asker(self.home, lambda g, line: self.lines.append(line))
        self.m = Manager(Plain())
        self.m.init("g")
        self.m.sources, self.m.cwd = self.asker, self.tmp.name

    def tearDown(self):
        self.src.stop()
        self.asker.close()                              # its late answers' thread, and that thread's connections
        connection.release()                            # this thread's connections to the home: its files closed
        paths.TRACE_DIR = self.saved[0]
        for k, v in ((found.FIRST_PARTY_ENV, self.saved[1]), (found.PATH_ENV, self.saved[2])):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def note(self, n, text, channel="c"):
        return self.m.insert("g", Event(1, {"n": n}, id=f"n{n}", text=text, properties={"channel": channel}))

    def told(self):
        conn = self.m._conn("g")
        tid = {t.name: t.id for t in store.event_types(conn)}["told"]
        return [r.payload for r in store.rows(conn) if r.type.id == tid]

    def how(self, what):
        with open(os.path.join(self.app, "how"), "w") as fh:
            fh.write(what)


class AskingTest(Hosted):
    def test_found_and_on_by_default(self):
        got = found.runnable(self.home)
        self.assertEqual(list(got), ["echo"])
        self.assertEqual(got["echo"].watches, ("note",))
        self.assertEqual(found.on_in(None, got), ["echo"])                       # a new group: [pollers] default's
        self.assertEqual(found.on_in({"pollers": ["file_changes"]}, got), ["echo"])   # it ran the file poller
        self.assertEqual(found.on_in({"context_sources": []}, got), [])
        self.assertEqual(found.on_in({"context_sources": ["echo"], "pollers": []}, got), ["echo"])
        self.assertEqual(found.on_in({"pollers": []}, got), [])                  # a group made with no pollers
        self.assertEqual(found.on_in({"policy": "p"}, got), [])                  # nor any said: it had none

    def test_asked_before_a_read_with_a_conversation_with_what_is_new(self):
        r1 = self.note(1, "first")
        self.m.read("g", r1, properties={"channel": "c"})
        told = self.told()
        self.assertEqual(len(told), 1)
        self.assertEqual((told[0]["since"], told[0]["reset"], told[0]["texts"]), (None, True, ["first"]))
        self.assertEqual(told[0]["agent"], "c")
        r2 = self.note(2, "second")
        self.m.read("g", r2, properties={"channel": "c"})
        told = self.told()
        self.assertEqual(told[-1]["reset"], False)
        self.assertIn("second", told[-1]["texts"])
        self.assertNotIn("first", told[-1]["texts"])                            # what is new alone
        self.assertIsNotNone(told[-1]["since"])
        mark = marks.get(self.m._conn("g"), marks.name("echo", {"channel": "c"}))
        self.assertIsNotNone(mark)

    def test_a_worker_s_ops_start_no_thread_until_an_answer_is_late(self):
        """The context service's handlers made (service.make, as a worker and lighthouse/testing's home builder make
        them): an Asker, and no thread of its; its close ends the late answers' thread where one was started."""
        from lighthouse.agents.context import service
        from lighthouse.core.services.process import Started
        late = lambda: [t for t in threading.enumerate() if t.name == "source-late"]
        before = late()
        with unittest.mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": self.home}):
            ops = service.make(Started(self.home, "", None), own=False)
        self.assertIsInstance(ops.sources, asking.Asker)
        self.assertEqual(late(), before)
        self.how("sleep 0.6")
        self.m.read("g", self.note(1, "first"), properties={"channel": "c"})
        end = time.time() + 5
        while not self.told() and time.time() < end:
            time.sleep(0.05)
        storer = self.asker.storer
        self.assertEqual([t for t in late() if t not in before], [storer])
        self.asker.close()
        self.assertFalse(storer.is_alive())

    def test_a_read_of_no_conversation_asks_none(self):
        r1 = self.note(1, "first", channel=None)
        self.m.read("g", r1, properties={})
        self.assertEqual(self.told(), [])

    def test_a_late_answer_is_stored_for_the_next_call_and_the_source_is_not_waited_for(self):
        self.assertIsNone(self.asker.storer)                                    # no late answer yet: no thread
        self.how("sleep 0.6")
        r1 = self.note(1, "first")
        t0 = time.time()
        self.m.read("g", r1, properties={"channel": "c"})
        self.assertLess(time.time() - t0, 0.5)                                  # waited 200 ms at most
        self.assertEqual(self.told(), [])
        end = time.time() + 5
        while not self.told() and time.time() < end:
            time.sleep(0.05)
        self.assertEqual(len(self.told()), 1)                                   # stored once it came
        self.assertTrue(any("late" in line for line in self.lines))
        self.assertEqual(self.asker.storer.name, "source-late")                 # by the thread the late one started
        self.how("")
        t0 = time.time()
        r2 = self.note(2, "second")
        self.m.read("g", r2, properties={"channel": "c"})                     # asked without waiting
        self.assertLess(time.time() - t0, 0.15)
        end = time.time() + 3
        while len(self.told()) < 2 and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(len(self.told()), 2)
        r3 = self.note(3, "third")
        self.m.read("g", r3, properties={"channel": "c"})                     # in time again: waited for
        self.assertEqual(len(self.told()), 3)

    def test_an_error_is_skipped_and_the_mark_stays(self):
        self.how("fail")
        r1 = self.note(1, "first")
        self.assertEqual(self.m.read("g", r1, properties={"channel": "c"}), [{"n": 1}])
        self.assertEqual(self.told(), [])
        self.assertIsNone(marks.get(self.m._conn("g"), marks.name("echo", {"channel": "c"})))
        self.how("")
        r2 = self.note(2, "second")
        self.m.read("g", r2, properties={"channel": "c"})
        self.assertEqual(self.told()[-1]["texts"], ["first", "second"])          # covers what the failed one would

    def test_a_source_not_running_costs_little_and_fails_nothing(self):
        self.src.stop()
        os.unlink(self.src.sock) if os.path.exists(self.src.sock) else None
        r1 = self.note(1, "first")
        t0 = time.time()
        self.assertEqual(self.m.read("g", r1, properties={"channel": "c"}), [{"n": 1}])
        self.assertLess(time.time() - t0, 0.2)
        self.src = Running(self.home, self.app)

    def test_a_raw_part_rebuilt_is_told_whole_again(self):
        conn = self.m._conn("g")
        r1 = self.note(1, "first")
        self.m.read("g", r1, properties={"channel": "c"})
        r2 = self.note(2, "second")
        self.m.read("g", r2, properties={"channel": "c"})
        # a policy's own rebuild: the newest read sent row 2 alone (the part starts elsewhere)
        store.record_read(conn, {"channel": "c"}, [store.Ref(r2, None)], manager="plain", row_id=r2)
        r3 = self.note(3, "third")
        self.m.read("g", r3, properties={"channel": "c"})
        last = self.told()[-1]
        self.assertTrue(last["reset"])

    def test_the_poller_s_mark_is_where_its_first_ask_starts(self):
        conn = self.m._conn("g")
        with conn:                                                     # a poller's mark, as the pollers left them
            conn.execute("INSERT INTO _polls (name, polled_at) VALUES (?, ?)", ('file_changes:/w {"channel": "c"}', 1234.5))
        r1 = self.note(1, "first")
        self.m.read("g", r1, properties={"channel": "c"})
        self.assertEqual(self.told()[0]["since"], 1234.5)


def _json(path):
    with open(path) as fh:
        return json.load(fh)


def _lines(path):
    with open(path) as fh:
        return [json.loads(x) for x in fh]


class FakeFeed:
    """The view's feed, as the host reads it: rows of a list, appended to as they are "stored"."""

    def __init__(self, db):
        self.db, self.rows, self.lock = db, [], threading.Lock()

    def dbs(self):
        return [(self.db, "g")]

    def high(self, db):
        with self.lock:
            return self.rows[-1]["row"] if self.rows else 0

    def row_since(self, db, seconds):
        return self.high(db)

    def read(self, db, group, after, types, limit):
        with self.lock:
            got = [r for r in self.rows if r["row"] > after and r["type"] in types][:limit]
            return got, (got[-1]["row"] if len(got) >= limit else (self.rows[-1]["row"] if self.rows else after))

    def belongs(self, group, channel):
        return channel == "c"

    def add(self, typ, agent="c"):
        with self.lock:
            row = (self.rows[-1]["row"] if self.rows else 100) + 1
            self.rows.append({"db": self.db, "row": row, "type": typ, "agent": agent, "group": "g", "parts": []})
            return row


class HostingTest(unittest.TestCase):
    def setUp(self):
        from lighthouse.core.clients import supervisor as sv
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "h")
        os.makedirs(os.path.join(self.home, "ag"))
        apps = os.path.join(self.tmp.name, "apps")
        os.makedirs(apps)
        self.app = _app(apps)
        self.saved = (paths.TRACE_DIR, os.environ.get(found.FIRST_PARTY_ENV), os.environ.get(found.PATH_ENV))
        paths.TRACE_DIR = os.path.join(self.home, "groups")
        os.environ[found.FIRST_PARTY_ENV] = apps
        os.environ[found.PATH_ENV] = apps
        shipped, found.SHIPPED = found.SHIPPED, apps
        self.addCleanup(setattr, found, "SHIPPED", shipped)
        self.sup = sv.start(self.home, watch_stdin=True)
        self.client = sv.connect(self.home)
        self.addCleanup(self.client.close)
        sv.use(self.client)
        self.inserted = []
        self.said = []

    def tearDown(self):
        from lighthouse.core.clients import supervisor as sv
        for h in getattr(self, "hostings", []):
            h.close()
        try:
            self.client.shutdown()
        except Exception:  # noqa: BLE001
            pass
        sv.use(None)
        self.sup.stdin.close()
        self.sup.wait(10)
        paths.TRACE_DIR = self.saved[0]
        for k, v in ((found.FIRST_PARTY_ENV, self.saved[1]), (found.PATH_ENV, self.saved[2])):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def hosting(self, feed):
        from lighthouse.agents.context.sources.hosting import Hosting
        h = Hosting(self.home, feed, say=self.said.append)
        h.writes = lambda: self
        self.hostings = getattr(self, "hostings", []) + [h]
        h.start()
        return h

    def insert(self, group, events, tag=None):              # the log's writes, as the host is given them
        self.inserted.append((group, events))
        return [1] * len(events)

    def wait(self, what, seconds=10.0):
        end = time.time() + seconds
        while time.time() < end:
            got = what()
            if got:
                return got
            time.sleep(0.05)
        self.fail(f"not in {seconds} s: {self.said}")

    def test_started_through_the_supervisor_handed_its_watches_its_inserts_checked(self):
        feed = FakeFeed(os.path.join(self.home, "x.db"))
        feed.add("note")                                      # before it ran: not handed (the fake rows have no time: from now)
        self.hosting(feed)
        listed = self.wait(lambda: [p for p in self.client.list() if p["name"] == "source-echo"])
        self.assertEqual(listed[0]["labels"].get("kind"), "context_source")
        record = self.wait(lambda: os.path.exists(homes.source_record(self.home, "echo"))
                           and _json(homes.source_record(self.home, "echo")))
        self.assertTrue(record["token"])
        self.assertEqual(oct(os.stat(homes.source_record(self.home, "echo")).st_mode & 0o777), "0o600")
        self.wait(lambda: os.path.exists(homes.source_socket(self.home, "echo")))
        time.sleep(0.5)
        row = feed.add("note")
        feed.add("other")
        log = os.path.join(self.home, "apps", "echo", "data", "watched.log")
        got = self.wait(lambda: os.path.exists(log) and _lines(log))
        self.assertEqual([g["row"] for g in got], [row])
        told = self.wait(lambda: [e for g, evs in self.inserted for e in evs if e["type"] == "told"])
        self.assertEqual(told[0]["properties"], {"channel": "c"})
        self.assertFalse([e for g, evs in self.inserted for e in evs if e["type"] == "secret"])   # not its type

    def test_taken_back_by_a_host_started_again(self):
        feed = FakeFeed(os.path.join(self.home, "x.db"))
        h = self.hosting(feed)
        first = self.wait(lambda: [p for p in self.client.list() if p["name"] == "source-echo" and p["pid"]])[0]["pid"]
        self.wait(lambda: os.path.exists(homes.source_socket(self.home, "echo")))
        h.close()
        self.hosting(feed)
        self.wait(lambda: any("taken back" in x for x in self.said))
        again = [p for p in self.client.list() if p["name"] == "source-echo"][0]
        self.assertEqual(again["pid"], first)                  # the same process

    def test_three_crashes_in_a_minute_turn_it_off(self):
        open(os.path.join(self.app, "crash"), "w").close()
        self.hosting(FakeFeed(os.path.join(self.home, "x.db")))
        record = self.wait(lambda: os.path.exists(homes.source_record(self.home, "echo")) and
                           _json(homes.source_record(self.home, "echo")).get("off"), seconds=30)
        self.assertIn("turned off", record)
        self.assertEqual(asking.Asker(self.home).on_in("g"), [])

    # -- (step 40.1) a source left running from before that no host runs

    def listed(self, process):
        return [p for p in self.client.list() if p["name"] == process]

    def pids(self, process):
        return [p["pid"] for p in self.listed(process) if p["state"] == "running" and p["pid"]]

    def backend(self):
        """An app's backend on the same supervisor, as the platform runs one (app-echo): never a source's to stop."""
        self.client.start({"name": "app-echo", "argv": [sys.executable, "-c", "import time; time.sleep(300)"],
                           "restart": "always", "labels": {"kind": "app", "app": "echo"}})
        return self.wait(lambda: self.pids("app-echo"))[0]

    def running_then_closed(self, feed):
        """The sources run by a host, which then closes (the agent service stopping): their processes left running."""
        h = self.hosting(feed)
        pid = self.wait(lambda: self.pids("source-echo"))[0]
        self.wait(lambda: os.path.exists(homes.source_socket(self.home, "echo")) and
                  os.path.exists(homes.source_record(self.home, "echo")))
        h.close()
        return pid

    def stopped(self):
        """source-echo stopped and collected, its record and socket gone -- and not started again."""
        self.wait(lambda: not self.listed("source-echo"), seconds=20)
        self.assertFalse(os.path.exists(homes.source_record(self.home, "echo")))
        self.assertFalse(os.path.exists(homes.source_socket(self.home, "echo")))
        time.sleep(1.5)
        self.assertEqual(self.listed("source-echo"), [])
        return [x for x in self.said if x.startswith(("context source echo: stopped", "context source echo: left"))]

    def test_a_source_whose_app_is_gone_is_stopped_as_a_host_starts_again(self):
        """An update takes a source's app out, and starts the agent service again (the supervisor going on): the
        process left running is stopped, then its record and socket removed, said in one line; an app's backend and a
        source still found go on, the same processes."""
        _app(os.path.dirname(self.app), "keep")
        backend = self.backend()
        feed = FakeFeed(os.path.join(self.home, "x.db"))
        echo = self.running_then_closed(feed)
        keep = self.wait(lambda: self.pids("source-keep"))[0]
        self.wait(lambda: os.path.exists(homes.source_record(self.home, "keep")))
        shutil.rmtree(self.app)                                   # (the update's pull: the app's folder gone)
        self.hosting(feed)
        said = self.stopped()
        self.assertEqual(said, [f"context source echo: stopped (pid {echo}), left from before: its app is found no more"])
        self.assertEqual(self.pids("source-keep"), [keep])
        self.assertTrue(os.path.exists(homes.source_record(self.home, "keep")))
        self.assertEqual(self.pids("app-echo"), [backend])

    def test_one_restarted_from_a_folder_that_is_gone_is_stopped(self):
        """The same, the process having died since: the supervisor restarts it from the folder that is gone, failing,
        every while without end (its backoff) -- until a host starts and stops it."""
        feed = FakeFeed(os.path.join(self.home, "x.db"))
        echo = self.running_then_closed(feed)
        shutil.rmtree(self.app)
        os.kill(echo, signal.SIGKILL)
        self.wait(lambda: [p for p in self.listed("source-echo") if (p.get("restarts") or 0) >= 2], seconds=20)
        self.hosting(feed)
        said = self.stopped()
        self.assertEqual(len(said), 1, said)
        self.assertRegex(said[0], r"^context source echo: stopped \((pid \d+|not running, restarted \d+x)\), "   # (pid:
                                  r"left from before: its app is found no more$")                  # a restart's moment)

    def test_a_source_refused_now_is_stopped_as_a_host_starts_again(self):
        """Its app still found, but no more first party (an app installed from its own repository): not run, and the
        process left running from when it was, stopped."""
        feed = FakeFeed(os.path.join(self.home, "x.db"))
        echo = self.running_then_closed(feed)
        elsewhere = os.path.join(self.tmp.name, "elsewhere")
        os.environ[found.FIRST_PARTY_ENV] = found.SHIPPED = elsewhere
        self.hosting(feed)
        said = self.stopped()
        self.assertEqual(said[-1], f"context source echo: stopped (pid {echo}), left from before: not run here "
                                   f"(not first party: another app's source waits for the platform to grant what it asks)")


class FakeClients:
    """(32.3d2) What the agent service tells the hosting of its clients (sources/clients.py's Clients): one client,
    "mac", its supervisor a second one here (its node folder), reached only while `reachable`."""

    def __init__(self, node):
        from lighthouse.core.clients import supervisor as sv
        self.node, self.agents, self.reachable = node, {}, True
        self.sup = sv.start(node, watch_stdin=True)
        self.client = sv.connect(node)
        self.machines = {"mac"}

    def placed(self):
        return dict(self.agents)

    def listed(self):
        return set(self.machines)

    def supervisor(self, machine):
        if not self.reachable:
            raise RuntimeError(f"{machine} is not reachable now (its link is down)")
        return self.client

    def source_spec(self, machine, name, token):
        from lighthouse.agents.context.sources import there
        self.supervisor(machine)
        with unittest.mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": self.node}):
            got = there.source({"name": name, "token": token})
        if got.get("refused"):
            raise RuntimeError(got["refused"])
        return got

    def close(self):
        try:
            self.client.shutdown()
        except Exception:  # noqa: BLE001
            pass
        self.sup.stdin.close()
        self.sup.wait(10)


class ClientCopiesTest(HostingTest):
    """(32.3d2) A copy of each source on each client with a live run: started on that client's supervisor from the spec
    worked out there, handed only that client's agents' events (the home's copy, the rest), asked through a splice
    here (0600 in a 0700 folder) for those agents; off and said once while the client is not reached, back and said
    once; stopped, its record and splice removed, once no run of the client's is live."""

    def setUp(self):
        from lighthouse.agents.context.sources import clients, hosting
        super().setUp()
        self.node = os.path.join(self.tmp.name, "node")
        os.makedirs(self.node)
        self.clients = FakeClients(self.node)
        self.addCleanup(self.clients.client.close)
        for module, name, value in ((hosting, "PLACED_READ", 0.0), (clients, "FOLLOW", 0.2), (clients, "RETRY", 0.3)):
            patcher = unittest.mock.patch.object(module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        for h in getattr(self, "hostings", []):
            h.close()
        self.clients.close()
        super().tearDown()

    def hosting(self, feed):
        from lighthouse.agents.context.sources.hosting import Hosting
        h = Hosting(self.home, feed, say=self.said.append, clients=self.clients)
        h.writes = lambda: self
        self.hostings = getattr(self, "hostings", []) + [h]
        h.start()
        return h

    def there(self):
        return [p for p in self.clients.client.list() if p["name"] == "source-echo" and p["state"] != "exited"]

    def test_a_client_s_agents_go_to_its_copy_there_and_the_rest_to_the_home_s(self):
        self.clients.agents = {"m1": ("mac", True), "m0": ("mac", False)}
        feed = FeedOf(os.path.join(self.home, "x.db"))
        self.hosting(feed)
        listed = self.wait(self.there)
        self.assertEqual(listed[0]["labels"].get("kind"), "context_source")
        path = homes.source_record(self.home, "echo", "mac")
        record = self.wait(lambda: os.path.exists(path) and _json(path).get("pid") and _json(path))
        self.assertEqual((record["machine"], record["agents"], record["off"]), ("mac", ["m0", "m1"], None))
        self.assertEqual(record["socket"], homes.source_socket(self.home, "echo", "mac"))
        self.assertEqual(oct(os.stat(path).st_mode & 0o777), "0o600")
        self.wait(lambda: os.path.exists(record["socket"]))
        self.assertEqual(oct(os.stat(record["socket"]).st_mode & 0o777), "0o600")
        self.assertEqual(oct(os.stat(os.path.dirname(record["socket"])).st_mode & 0o777), "0o700")
        self.wait(lambda: os.path.exists(homes.source_socket(self.home, "echo")))
        time.sleep(0.5)
        feed.add("note", agent="c")
        feed.add("note", agent="m1")
        home_log = os.path.join(self.home, "apps", "echo", "data", "watched.log")
        there_log = os.path.join(self.node, "apps", "echo", "data", "watched.log")   # (the client's node folder)
        self.assertEqual([g["agent"] for g in self.wait(lambda: os.path.exists(home_log) and _lines(home_log))], ["c"])
        self.assertEqual([g["agent"] for g in self.wait(lambda: os.path.exists(there_log) and _lines(there_log))],
                         ["m1"])
        answered = threading.Event()
        got = {}

        def done(msg, took):
            got.update(msg)
            answered.set()
        call = {"group": "g", "agent": "m1", "conversation": {"channel": "m1"}, "cwd": "/on/the/mac", "since": None,
                "mark": "echo:m1", "asked": time.time()}
        link = asking.Link(record["socket"], record["token"])          # (a worker's ask, through the splice)
        try:
            link.ask("before_call", {"call": call}, done)
            self.assertTrue(answered.wait(10), "no answer through the splice")
        finally:
            if link.sock is not None:
                link.sock.close()
        self.assertEqual(got["events"][0]["payload"]["agent"], "m1")
        self.assertEqual(got["events"][0]["payload"]["folder"], "/on/the/mac")
        asker = asking.Asker(self.home)
        asker._look()
        home_record = asker.records["echo"]
        self.assertEqual(asker._for("echo", "m1", home_record)["machine"], "mac")
        self.assertIs(asker._for("echo", "c", home_record), home_record)

    def test_a_client_not_reached_is_off_said_once_skipped_and_back_said_once(self):
        self.clients.agents = {"m1": ("mac", True)}
        self.clients.reachable = False
        self.hosting(FeedOf(os.path.join(self.home, "x.db")))
        path = homes.source_record(self.home, "echo", "mac")
        record = self.wait(lambda: os.path.exists(path) and _json(path).get("off") and _json(path))
        self.assertIn("not reachable now", record["off"])
        time.sleep(1.2)                                                  # (several tries: RETRY 0.3 s)
        offs = [x for x in self.said if "echo on mac: off" in x]
        self.assertEqual(len(offs), 1, self.said)
        asker = asking.Asker(self.home)
        asker._look()
        self.assertIsNone(asker._for("echo", "m1", {"name": "echo", "socket": "home"}))   # skipped, not the home's
        self.clients.reachable = True
        self.wait(lambda: [x for x in self.said if "echo on mac: back" in x])
        self.wait(lambda: _json(path).get("off") is None and _json(path).get("pid"))
        self.assertEqual(len([x for x in self.said if "echo on mac: off" in x]), 1)

    def test_stopped_and_cleared_once_no_run_of_the_client_s_is_live(self):
        stale = homes.source_record(self.home, "echo", "gone")          # (a copy's record from before: no host)
        homes.run(self.home, make=True)
        with open(stale, "w") as fh:
            json.dump({"name": "echo", "machine": "gone", "socket": "x", "agents": ["z"]}, fh)
        self.clients.agents = {"m1": ("mac", True)}
        self.hosting(FeedOf(os.path.join(self.home, "x.db")))
        self.wait(self.there)
        path = homes.source_record(self.home, "echo", "mac")
        splice = homes.source_socket(self.home, "echo", "mac")
        self.wait(lambda: os.path.exists(splice))
        self.wait(lambda: not os.path.exists(stale))
        self.clients.agents = {"m1": ("mac", False)}                    # its run ended
        self.wait(lambda: not os.path.exists(path) and not os.path.exists(splice))
        self.wait(lambda: not self.there())
        self.assertTrue([x for x in self.said if "echo on mac: stopped (no run of its there now)" in x])
        self.clients.agents = {"m1": ("mac", True)}                     # a run again: a copy again
        self.wait(self.there)
        self.clients.machines = set()                                   # the home lists it no more
        self.wait(lambda: not os.path.exists(path))
        self.assertTrue([x for x in self.said if "the home lists that machine no more" in x])

    def test_a_copy_that_crashes_three_times_in_a_minute_there_is_turned_off(self):
        open(os.path.join(self.app, "crash"), "w").close()
        self.clients.agents = {"m1": ("mac", True)}
        self.hosting(FeedOf(os.path.join(self.home, "x.db")))
        path = homes.source_record(self.home, "echo", "mac")
        record = self.wait(lambda: os.path.exists(path) and "turned off" in str(_json(path).get("off") or "")
                           and _json(path), seconds=30)
        self.assertEqual(record["machine"], "mac")
        asker = asking.Asker(self.home)
        asker._look()
        self.assertIsNone(asker._for("echo", "m1", {"name": "echo", "socket": "home"}))

    def test_a_copy_whose_app_is_gone_is_stopped_there_kept_while_its_client_is_not_reached(self):
        """(step 40.1) A copy left on a client from before whose source no host runs now (its app gone): stopped there,
        then its record and splice removed -- while the client is not reached, kept and tried again, said once."""
        self.clients.agents = {"m1": ("mac", True)}
        feed = FeedOf(os.path.join(self.home, "x.db"))
        h = self.hosting(feed)
        self.wait(self.there)
        path, splice = homes.source_record(self.home, "echo", "mac"), homes.source_socket(self.home, "echo", "mac")
        self.wait(lambda: os.path.exists(splice) and os.path.exists(path))
        self.wait(lambda: os.path.exists(homes.source_socket(self.node, "echo")))   # (the copy serving there: loaded)
        h.close()
        shutil.rmtree(self.app)
        self.clients.reachable = False
        self.hosting(feed)
        self.wait(lambda: [x for x in self.said if x.startswith("context source echo on mac: left running from before")])
        time.sleep(1.0)                                                  # (several looks: FOLLOW 0.2 s, RETRY 0.3 s)
        self.assertTrue(self.there())
        self.assertTrue(os.path.exists(path))
        self.assertEqual(len([x for x in self.said if "echo on mac: left running" in x]), 1, self.said)
        self.clients.reachable = True
        self.wait(lambda: not self.there())
        self.wait(lambda: not os.path.exists(path) and not os.path.exists(splice))
        stopped = [x for x in self.said if x.startswith("context source echo on mac: stopped")]
        self.assertEqual(len(stopped), 1, self.said)
        self.assertRegex(stopped[0], r"^context source echo on mac: stopped \(pid \d+\), left from before: its source "
                                     r"is run here no more$")

    def test_a_copy_left_from_before_with_no_run_live_there_now_is_stopped_there(self):
        """(step 40.1) Its source still run here, but the client's run ended while no agent service ran: no host takes
        the copy back, so it is stopped there (before, its record alone was removed, its process left running)."""
        self.clients.agents = {"m1": ("mac", True)}
        feed = FeedOf(os.path.join(self.home, "x.db"))
        h = self.hosting(feed)
        self.wait(self.there)
        self.wait(lambda: os.path.exists(homes.source_socket(self.home, "echo", "mac")))
        self.wait(lambda: os.path.exists(homes.source_socket(self.node, "echo")))
        h.close()
        self.clients.agents = {"m1": ("mac", False)}
        self.hosting(feed)
        self.wait(lambda: not self.there())
        self.wait(lambda: not os.path.exists(homes.source_record(self.home, "echo", "mac")))
        self.assertTrue([x for x in self.said if x.startswith("context source echo on mac: stopped")
                         and x.endswith("no run of its there now")], self.said)
        self.assertTrue(self.pids("source-echo"))                      # (the home's copy: run, as before)

    def test_a_source_not_in_the_client_s_lighthouse_is_refused_plainly(self):
        from lighthouse.agents.context.sources import there
        with unittest.mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": self.node}):
            got = there.source({"name": "nothing", "token": "t"})
        self.assertEqual(got, {"refused": "no context source nothing in this client's Lighthouse"})


class FeedOf(FakeFeed):
    """FakeFeed, its agents those of the client's as well as the home's."""

    def belongs(self, group, channel):
        return True


if __name__ == "__main__":
    unittest.main()
