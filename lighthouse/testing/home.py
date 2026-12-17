"""A home of a test's own: a Lighthouse home -- the platform's paths pointed at a folder that is removed after, and ag's at
its own, as the platform lays its home out (lighthouse/platform/src/shared/home_folder.ts) -- with a group holding two
actors -- a Claude Code one and a Codex one, each the longest conversation of a recorded session of its harness
(fixtures/harnesses/), stored through the calls ag's hooks make, at a fixed clock -- so a test of an app has agents to
attach, message and read, as the platform's own tests have. Never the user's own: LIGHTHOUSE_HOME is the test's while it
runs.

    build(home, group, actors, cwd, split=False)
                                      that home, made at `home` (a folder that does not exist yet) -> home;
                                      `split`: a split home (DESIGN.md, step 42) -- its data in a server's folder beside
                                      it, <home>-server (make_split), made too: every database built there, none in
                                      the home
    make_split(home)                  home `home` (made, empty) made a split one: its server's folder made beside it
                                      (core/home.py's server_folder), marked a server's (role.json), the home's
                                      data.json naming it -> that folder
    add_group(group, actors, cwd)     another group in the home built (pointed at), its actors stored as build stores
                                      its own
    HomeBase                          unittest.TestCase: setUp makes one in a temporary folder (group "g", actors "c1",
                                      "c2"; `self.home` Lighthouse's home, `self.ag_home` ag's in it, `self.data` the
                                      folder its data is in; SPLIT: a split home), tearDown stops what serves on it --
                                      a Platform's `within`, anything (`before_home_goes`) -- before removing it, and
                                      keeps the process to the home before it again, as it was
    SPLIT_ENV, split_by_default()     LIGHTHOUSE_TESTS_SPLIT=1: every HomeBase test's home split unless its class says
                                      (SPLIT), and serve.py's -- the suites run on split homes; unset, whole, as before
    TESTING_ENV                       GX_TESTING=1, set while a HomeBase test runs (and by serve.py): under it the
                                      user's own home is refused wherever a command or service picks one
                                      (lighthouse/core/home.py's UNDER TESTS)
    conn(group)                       the context side's database, the log attached, open (sqlite3): what a test reads

What builds it is ag's own code (its hooks' server calls), the same a platform reads; the clock held at AT while it
does, so every run stores the same times."""

import contextlib
import datetime
import io
import itertools
import json
import os
import random
import sqlite3
import tempfile
import threading
import unittest
import unittest.mock
from typing import Optional, Sequence, Tuple

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "harnesses")
AT = 1790874000                 # 2026-10-01 17:00 UTC: when the sessions were stored
NOW = AT + 3600                 # an hour after: when the browser tests run, as their page's clock and the platform's say
GATHERER = "demo"               # the browser tests' group
CWD = "/w/demo"
#: The executable the home's model runs ([context.model] claude_command, codex_command): none on any PATH, so the
#: Gatherer's calls (History's task builds, records) fail at once, as on a machine with neither CLI -- never the
#: user's own `claude` or `codex`, which would spend their subscription and answer when the network does.
NO_MODEL_CLI = "lighthouse-tests-run-no-model"
#: An actor: (channel, harness, the fixture's version, its name or None, its recap or None).
Actor = Tuple[str, str, str, Optional[str], Optional[str]]
#: The browser tests' actors (serve.py; frontend/compositor/e2e's home.ts names them by what the list shows).
ACTORS: Tuple[Actor, ...] = (
    ("5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60", "claude", "2.1.314",
     "Parser fixes", "Fixed the CSV parser's quoting and added tests; a plan for streaming input waits for approval."),
    ("019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b", "codex", "0.164.0", None, None),
)
#: A Python test's actors (HomeBase): c1 on Codex, c2 on Claude Code.
TEST_ACTORS: Tuple[Actor, ...] = (("c1", "codex", "0.164.0", None, None), ("c2", "claude", "2.1.314", None, None))
#: (step 42) "1": the test homes split by default (HomeBase's SPLIT, serve.py's) -- a run of the suites on split homes.
SPLIT_ENV = "LIGHTHOUSE_TESTS_SPLIT"
#: "1": under tests -- the user's own home refused wherever a command or a service picks one (core/home.py's).
TESTING_ENV = "GX_TESTING"


def split_by_default() -> bool:
    return os.environ.get(SPLIT_ENV) == "1"


def _adaptor(harness: str):
    if harness == "claude":
        from lighthouse.agents.execution.harnesses.claude.adaptor import ClaudeAdaptor
        return ClaudeAdaptor()
    from lighthouse.agents.execution.harnesses.codex.adaptor import CodexAdaptor
    return CodexAdaptor()


def _answered(history: list) -> list:
    """The history up to the probe's failing call (its last step: a request the model never answered), so each actor's
    latest turn is over and the page shows it done, not at work."""
    at = next((i for i, item in enumerate(history) if "PROBE-API-ERROR" in json.dumps(item)), len(history))
    return history[:at]


def point_at(home: str) -> None:
    """The agent layer's paths and the application's at Lighthouse's home `home` (made if new): what every read and write
    of a home in this process uses."""
    from lighthouse.agents.context import building as ag_home
    from lighthouse.agents.context.store import paths
    from lighthouse.agents.service import where
    where.point_at(home)
    os.makedirs(where.ag_home(), exist_ok=True)
    paths.HOME = where.ag_home()
    paths.TRACE_DIR = os.path.join(paths.HOME, "groups")
    ag_home._HOMES.clear()


def build(home: str, group: str = GATHERER, actors: Sequence[Actor] = ACTORS, cwd: str = CWD,
          split: bool = False, *, with_harnesses: bool = True) -> str:
    """The home (module doc), made at `home`, the platform's and the agent layer's paths pointed at it. `split`: its
    data in a server's folder of its own, <home>-server, made beside it (a folder that does not exist yet either) and
    marked so, the home's data.json naming it -- before anything is built, so every database is made there.
    Conformance tests can leave the harness settings out to exercise the settings UI before they are written."""
    from lighthouse.agents.context.store import paths

    os.makedirs(home)
    if split:
        make_split(home)
    point_at(home)
    _store(group, actors, cwd)
    # A model set, as `ag model` sets it (else the page opens its settings by itself, to ask for one) -- its CLIs never
    # found (NO_MODEL_CLI), so no test reaches a real model; written by the agent layer's settings, through ag's home.
    from lighthouse.agents.context import building as ag_home
    config = ag_home.Home(paths.HOME).config_path
    ag_home.set_table_keys(config, "context.model", {
        "model": "claude-code/sonnet", "claude_command": NO_MODEL_CLI, "codex_command": NO_MODEL_CLI})
    if with_harnesses:
        set_harnesses(config)
    _avatars()
    return home


def set_harnesses(config: str) -> None:
    """Make Claude Code and Codex discoverable in a test home. The stub handles launches. Each configured command
    satisfies the executable check and fails immediately if called directly."""
    from lighthouse.agents.context import building as ag_home

    for name in ("claude", "codex"):
        ag_home.set_table_keys(config, f"harnesses.{name}", {"command": "/usr/bin/false"})


def make_split(home: str) -> str:
    """Home `home` -- made, nothing built in it yet -- made a split one (DESIGN.md, step 42): its server's folder made
    beside it, <home>-server (a folder that does not exist yet), marked a server's, the home's data.json naming it ->
    that folder: where every database of the home is made from now on."""
    from lighthouse.core import home as homes
    server = homes.server_folder(home)
    os.makedirs(server)
    homes.mark_server(server)
    homes.point_data(home, server)
    return server


def add_group(group: str, actors: Sequence[Actor], cwd: str) -> None:
    """Group `group` added to the home built and pointed at (`build`'s), its actors stored as build stores its own, at
    the same clock, each given its avatar."""
    _store(group, actors, cwd)
    _avatars()


def _store(group: str, actors: Sequence[Actor], cwd: str) -> None:
    """Group `group` made in the home pointed at, and its actors stored through the calls ag's hooks make, the clock
    held at AT."""
    from lighthouse.agents.context import service
    from lighthouse.agents.context.store import paths
    from lighthouse.agents.execution.harnesses import records
    from lighthouse.core.services.process import Started

    from lighthouse.agents.context import building as ag_home
    os.makedirs(paths.TRACE_DIR, exist_ok=True)
    ag_home.write_whole(ag_home.group_file(os.path.join(paths.TRACE_DIR, group)), 'policy = "proactive_context_manager"\n')
    ops = service.make(Started(paths.HOME, "", None), own=False)     # the context service's ops, in this process

    def ask(request):
        args = dict(request)
        op, args["group"] = args.pop("op"), args.pop("gatherer")
        got = getattr(ops, op)(**args)
        if "error" in got:
            raise RuntimeError(f"{op}: {got}")
        return got

    clock = itertools.count()

    def now() -> float:                                 # a quarter second on for each time asked, from AT
        return AT + next(clock) * 0.25

    def stamp() -> str:                                 # the store's own clock (store/clock.py's `now`)
        return datetime.datetime.fromtimestamp(now(), datetime.timezone.utc).isoformat()

    def store() -> None:
        with unittest.mock.patch("time.time", now), \
                unittest.mock.patch("lighthouse.agents.context.store.clock.now", stamp):
            for channel, harness, version, name, recap in actors:
                with open(os.path.join(FIXTURES, harness, version, "conversation.json"), encoding="utf-8") as fh:
                    history = _answered(json.load(fh)["history"])
                props = {"channel": channel}
                got = ask({"op": "rewrite", "gatherer": group, "properties": props, "cwd": cwd,
                           "events": _adaptor(harness).to_events(history)})
                said = [records.model_call("turn", harness, version, got.get("read_id"))]
                if recap:
                    said.append(records.recap(recap))
                if name:
                    said.append(records.name(name, "user"))
                ask({"op": "insert", "gatherer": group, "properties": props, "events": said})
    with _database_service():
        _on_a_thread_of_its_own(store)


@contextlib.contextmanager
def _database_service():
    """The home's database service while the home is built: the context side's sessions are its (step 38.4). The one
    named (LIGHTHOUSE_DB_SOCKET: a test suite's) or answering at the home's socket, else one in this process for the
    while -- a home built before Lighthouse runs on it (the browser tests' server: lighthouse/testing/serve.py) -- serving
    the home's data folder (a split home's: its server's), as its log service's would."""
    import socket

    from lighthouse.core import home as homes
    from lighthouse.core.db import client as db_client
    from lighthouse.core.db import server as db_server
    path = homes.db_socket(homes.lighthouse())
    if os.environ.get(db_client.ENV):
        yield
        return
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        probe.connect(path)
        answers = True
    except OSError:
        answers = False
    finally:
        probe.close()
    if answers:
        yield
        return
    running = db_server.start(homes.data(homes.lighthouse()), path=path)
    try:
        yield
    finally:
        running.stop()


def _on_a_thread_of_its_own(fn) -> None:
    """`fn()` on a thread of its own, its connections to the home's database closed as it ends (the context side keeps
    one per thread until the thread ends: on the test's own thread, which never does, each home built would hold
    its files open for the rest of the run) -> what it raised, raised here."""
    from lighthouse.agents.context.store import connection
    failed = []

    def run():
        try:
            fn()
        except BaseException as exc:  # noqa: BLE001 - raised on the caller's thread
            failed.append(exc)
        finally:
            connection.release()
    t = threading.Thread(target=run, name="test-home-store")
    t.start()
    t.join()
    if failed:
        raise failed[0]


#: The actors' pictures, as the page's build puts them beside the page (build.mjs's `places`: static/avatars/), each
#: "<kind>/<name>.svg" naming its hue at its root; the roles' kind left out (the platform's agents/avatars.ts).
AVATARS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "platform", "static", "avatars")
_AVATAR_ROLES = "roles"
_AVATAR_STYLES = 4
_AVATAR_SCHEMA = """CREATE TABLE IF NOT EXISTS avatars (
    group_name TEXT NOT NULL,
    channel    TEXT NOT NULL,
    avatar     TEXT NOT NULL,
    at         TEXT NOT NULL,
    said       INTEGER,
    PRIMARY KEY (group_name, channel)
)"""


def _pictures() -> dict:
    """{"<kind>/<name>": its hue}: every picture of AVATARS but the roles'."""
    import re
    found = {}
    for kind in sorted(os.listdir(AVATARS)) if os.path.isdir(AVATARS) else []:
        folder = os.path.join(AVATARS, kind)
        if not os.path.isdir(folder) or kind == _AVATAR_ROLES:
            continue
        for entry in sorted(os.scandir(folder), key=lambda e: e.name):
            name = f"{kind}/{entry.name[:-4]}"
            if not entry.name.endswith(".svg") or not re.match(r"^[a-z0-9_-]+/[a-z0-9_-]+$", name):
                continue
            with open(entry.path, "rb") as fh:
                hue = re.search(rb'data-hue="([^"]+)"', fh.read(4096))
            found[name] = hue.group(1).decode() if hue else name
    return found


def _avatars() -> None:
    """Each actor of the home pointed at given its avatar now, and the line it says, as the platform gives them (its
    agents/avatars.ts's `assign`, written to lighthouse.db's `avatars`, in the home's data folder) -- the line by a fixed
    seed, so every run's home draws the same; the platform keeps what it finds there, choosing nothing anew. No
    pictures built: none given (the platform draws each actor's harness's mark)."""
    import hashlib
    from lighthouse.agents.service import handlers as local, where
    from lighthouse.core import home as homes
    pool = _pictures()
    if not pool:
        return
    random.seed(0)
    home = local.alone().home_agents()
    actors = sorted(((g, a) for g in home["gatherers"] for a in g["agents"] if not a.get("role")),
                    key=lambda ga: ga[1].get("created") or ga[1].get("last") or 0, reverse=True)
    conn = sqlite3.connect(os.path.join(homes.data(where.home()), "lighthouse.db"), isolation_level=None)
    try:
        if conn.execute("PRAGMA user_version").fetchone()[0] < 1:
            conn.execute("PRAGMA user_version = 1")          # the platform's SCHEMA_VERSION (shared/store.ts)
        conn.execute(_AVATAR_SCHEMA)
        conn.execute("BEGIN IMMEDIATE")
        has = {(g, c): a for g, c, a in conn.execute("SELECT group_name, channel, avatar FROM avatars")}
        told = [s for (s,) in conn.execute("SELECT said FROM avatars WHERE said IS NOT NULL ORDER BY at")]
        last = dict(conn.execute("SELECT avatar, max(at) FROM avatars GROUP BY avatar"))
        own = lambda g, a: has.get((g["name"], a["channel"])) if has.get((g["name"], a["channel"])) in pool else None
        held = {own(g, a) for g, a in actors} - {None}
        now, given = datetime.datetime.now(datetime.timezone.utc), []
        for g, a in actors:
            if own(g, a):
                continue
            at = (now + datetime.timedelta(microseconds=len(given))).isoformat()
            taken = {pool[own(g, b)] for b in g["agents"] if b is not a and b.get("status") != "closed" and own(g, b)}
            pick = min(pool, key=lambda n: (pool[n] in taken, n in held, last.get(n, ""),
                                            hashlib.sha1(n.encode()).hexdigest()))
            done = told[len(told) - len(told) % _AVATAR_STYLES:]
            line = random.choice([x for x in range(_AVATAR_STYLES)
                                  if x not in done and (done or not told or x != told[-1])])
            has[(g["name"], a["channel"])], last[pick] = pick, at
            held.add(pick)
            told.append(line)
            given.append((g["name"], a["channel"], pick, at, line))
        conn.executemany("INSERT INTO avatars (group_name, channel, avatar, at, said) VALUES (?, ?, ?, ?, ?) "
                         "ON CONFLICT (group_name, channel) DO UPDATE SET avatar = excluded.avatar, at = excluded.at, "
                         "said = excluded.said", given)
        conn.execute("COMMIT")
    finally:
        conn.close()


def conn(group: str) -> sqlite3.Connection:
    """The context side's database of the home pointed at, the log attached (every group's), open: for a test to read
    the events (`events`, `event_types`) and the read log. This thread's, kept open until `connection.release()`:
    HomeBase's tearDown releases it; another test's own."""
    from lighthouse.agents.context.store import connection
    return connection.connection(group)


class HomeBase(unittest.TestCase):
    """A test with a home of its own (module doc): group `g`, actors c1 (Codex) and c2 (Claude Code). `self.home` its
    folder, Lighthouse's home; `self.ag_home` ag's in it; `self.data` the folder its data is in -- the home itself, or,
    SPLIT, its server's folder beside it (build's `split`); what serves on it stopped before it goes
    (`before_home_goes`)."""

    GROUP = "g"
    ACTORS: Sequence[Actor] = TEST_ACTORS
    SPLIT = split_by_default()                           # (step 42) a split home: its data in <home>-server

    def setUp(self):
        from lighthouse.agents.context.store import paths
        from lighthouse.core import home as homes
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = paths.TRACE_DIR, paths.HOME, homes.LIGHTHOUSE, homes.HOME
        home = os.path.join(self.tmp.name, "home")
        self.env = unittest.mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": home, TESTING_ENV: "1"})
        self.env.start()
        for name in ("LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM"):      # never the session's own the tests run in
            os.environ.pop(name, None)
        with contextlib.redirect_stderr(io.StringIO()):  # (ag's word on each event it stores)
            self.home = build(home, self.GROUP, self.ACTORS, cwd=self.tmp.name, split=self.SPLIT)
        self.ag_home = self.home                         # (ag's home was its ag/ until step 21: Lighthouse's since)
        self.data = homes.data(self.home)
        self.stops = []                                  # what a test serves on the home: stopped in tearDown

    def tearDown(self):
        # Before the home goes: what writes in it stopped -- a platform the test serves, its apps' backends with it.
        for stop in reversed(self.stops):
            stop()
        from lighthouse.agents.context.store import connection, paths
        connection.release()                # this thread's connections to the home (`conn`): its files closed
        from lighthouse.agents.service import where
        from lighthouse.core import home as homes
        where.close_kept()                  # what the agent layer kept open to it (where.point_at's first step)
        # The home kept to before the test's, put back as it was -- not through point_at, which under tests refuses the
        # user's own: the default read as Lighthouse was imported where LIGHTHOUSE_HOME is not set (an app's repository's
        # tests, as its CI runs them). Nothing of it is opened here, and a use of it is refused (core/home.py).
        paths.TRACE_DIR, paths.HOME, homes.LIGHTHOUSE, homes.HOME = self.saved
        self.env.stop()
        self.tmp.cleanup()

    def before_home_goes(self, fn) -> None:
        """`fn` -- what stops something that writes in the test's home -- run before the home goes (tearDown), or, the
        test failing before its tearDown, in the cleanups. Once, whichever comes first."""
        done = []

        def once():
            if not done:
                done.append(True)
                fn()
        self.stops.append(once)
        self.addCleanup(once)

    def data_folder(self, app: str) -> str:
        """Where app `app`'s data folder is in the test's home: <home>/apps/<app>/data (the platform makes it as
        the app first asks for it: Platform.data_folder)."""
        return os.path.join(self.home, "apps", app, "data")

    def conn(self, group: Optional[str] = None) -> sqlite3.Connection:
        return conn(group or self.GROUP)


__all__ = ["AT", "NOW", "GATHERER", "CWD", "NO_MODEL_CLI", "ACTORS", "TEST_ACTORS", "SPLIT_ENV", "TESTING_ENV", "build", "make_split",
           "add_group", "point_at", "conn", "HomeBase"]
