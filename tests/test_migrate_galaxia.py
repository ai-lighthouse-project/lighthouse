"""`lighthouse migrate-galaxia` (lighthouse/cli/migrate_galaxia.py), on folders made in a test's own folder as
Lighthouse made them before the rename, their databases of the schemas the code declares (the platform's tables as its
TypeScript declares them, instance_apps by its column of before; agents.db's and a copy's queue's as the agent layer
does): a standalone home (Lighthouse's own app's agent among its sessions), a split home (its server's folder, its records
of another machine's), a copy on a client (its queue, its own context history, its registration); its fields said as
now and nothing else -- history, unsent words, names people gave as they were; a copy's registration verified as the
agent layer verifies it; what the server's change log sends a copy after it; every clash refused before anything moves;
a run stopped at any of its changes finished by a run again; a second run changing nothing; --dry-run nothing."""

import fcntl
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents import db as agents_db  # noqa: E402
from lighthouse.agents.execution.runtime import agents as runtime_agents, instances as runtime_instances  # noqa: E402,F401
from lighthouse.agents.execution.runtime import session_sync, shared_settings  # noqa: E402,F401
from lighthouse.agents.knowledge.agents import home_index  # noqa: E402,F401
from lighthouse.agents.organization import kept_scopes  # noqa: E402
from lighthouse.cli import migrate_galaxia as M  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.db import changes as db_changes, copy as db_copy  # noqa: E402

MODULE = os.path.join(ROOT, "lighthouse", "cli", "migrate_galaxia.py")
PLATFORM = os.path.join(ROOT, "lighthouse", "platform", "src")
# the platform's tables a migration changes, or that hold names people gave, as its TypeScript declares them
PLATFORM_TABLES = {"grants": "agents/grants.ts", "home_instances": "apps/instances.ts", "own_agents": "apps/own_agents.ts",
                   "instance_apps": "apps/apps_there.ts", "connected_apps": "apps/connected.ts",
                   "connected_launches": "apps/connected.ts", "items": "relationships/tree/nodes.ts",
                   "nodes": "relationships/tree/nodes.ts", "avatars": "agents/avatars.ts"}


def platform_schema(name):
    """The CREATE TABLE of the platform's table `name`, as its TypeScript source declares it (its ${CONST}s filled)."""
    with open(os.path.join(PLATFORM, PLATFORM_TABLES[name]), encoding="utf-8") as fh:
        source = fh.read()
    consts = dict(re.findall(r'const (\w+) = "(\w+)";', source))
    for sql in re.findall(r"`(CREATE TABLE IF NOT EXISTS [^`]+)`", source):
        sql = re.sub(r"\$\{(\w+)\}", lambda m: consts[m.group(1)], sql)
        if re.match(rf"CREATE TABLE IF NOT EXISTS {name} \(", sql):
            return sql
    raise AssertionError(f"no CREATE TABLE {name} in {PLATFORM_TABLES[name]}")


def platform_schema_before(name):
    """As the code before the rename made it: instance_apps's first column was named galaxia."""
    sql = platform_schema(name)
    if name == "instance_apps":
        sql = re.sub(r"^(\s+)lighthouse(\s+TEXT)", r"\1galaxia\2", sql, flags=re.M).replace(
            "PRIMARY KEY (lighthouse, app)", "PRIMARY KEY (galaxia, app)")
        assert "galaxia" in sql, sql
    return sql


AGENTS_TABLES = ("sessions", "instances", "home_index", "home_index_channels", "shared_settings")


def agents_statements(name):
    if name == "sessions":
        return [runtime_agents.SCHEMA]
    t = agents_db.TABLES[name]
    return list(t.statements)


def write(path, value, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(value if isinstance(value, str) else json.dumps(value))
    if mode is not None:
        os.chmod(path, mode)


def read(path):
    with open(path) as fh:
        return fh.read()


def make_db(path, statements, rows=(), wal=True):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    if wal:
        conn.execute("PRAGMA journal_mode=WAL")
    for s in statements:
        conn.execute(s)
    for sql, args in rows:
        conn.execute(sql, args)
    conn.commit()
    conn.close()


def wal_only(path, statements, args=()):
    """`statements` committed to the database at `path` (WAL mode) and left in its write-ahead log alone, as a stop
    cut short leaves them: made on a copy whose connection is kept open while its file and log are copied back, so no
    checkpoint moves them into the file."""
    work = tempfile.mkdtemp(prefix="lh-wal-")
    try:
        copy = os.path.join(work, "db")
        shutil.copyfile(path, copy)
        conn = sqlite3.connect(copy, isolation_level=None)
        try:
            assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            conn.execute("PRAGMA wal_autocheckpoint = 0")
            for sql in statements:
                conn.execute(sql, args) if args and "?" in sql else conn.execute(sql)
            shutil.copyfile(copy, path)
            shutil.copyfile(copy + "-wal", path + "-wal")
        finally:
            conn.close()
        for end in ("-shm",):
            if os.path.exists(path + end):
                os.unlink(path + end)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def raw(folder):
    """Every file under `folder`, as bytes (a database's -wal and -shm too, and which there are)."""
    out = {}
    for d, _, files in os.walk(folder):
        for name in files:
            p = os.path.join(d, name)
            if not os.path.islink(p):
                with open(p, "rb") as fh:
                    out[os.path.relpath(p, folder)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def query(path, sql, args=()):
    conn = sqlite3.connect(path)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def head(path, n=16):
    with open(path, "rb") as fh:
        return fh.read(n)


def state(folder):
    """Everything under `folder`: a file's bytes' hash -- a database's schema and rows instead -- a link's target."""
    out = {}
    for d, dirs, files in os.walk(folder):
        for name in dirs + files:
            p = os.path.join(d, name)
            rel = os.path.relpath(p, folder)
            if os.path.islink(p):
                out[rel] = "-> " + os.readlink(p)
            elif name.endswith((".db-wal", ".db-shm")):
                continue
            elif name.endswith(".db") and os.path.getsize(p) and head(p) == b"SQLite format 3\x00":
                conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
                try:
                    dump = [list(r) for r in conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name")]
                    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"):
                        dump.append([t, sorted(repr(r) for r in conn.execute(f'SELECT * FROM "{t}"'))])
                finally:
                    conn.close()
                out[rel] = hashlib.sha256(json.dumps(dump).encode()).hexdigest()
            elif os.path.isfile(p):
                with open(p, "rb") as fh:
                    out[rel] = hashlib.sha256(fh.read()).hexdigest()
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.user = tempfile.mkdtemp(prefix="lh-mig-")
        self.addCleanup(shutil.rmtree, self.user, True)

    def u(self, *parts):
        return os.path.join(self.user, *parts)

    def migrate(self, dry=False):
        said = []
        run = M.Run(self.user, dry, said.append)
        code = run.run()
        return code, said, run

    # -- the homes, as Lighthouse made them before the rename

    def platform_db(self, path, *, more=()):
        """lighthouse.db of before (galaxia.db): its tables as declared, instance_apps by its column of before."""
        make_db(path, [platform_schema_before(t) for t in PLATFORM_TABLES], [
            ("INSERT INTO grants (token_hash, app, act, asker, target, source, minted_at) VALUES (?,?,?,?,?,?,?)",
             ("h1", "galaxia", "coordinate", "a1", "a1", "tool", 1.0)),
            ("INSERT INTO grants (token_hash, app, act, asker, target, source, minted_at) VALUES (?,?,?,?,?,?,?)",
             ("h2", "notes", "read", "a1", "a1", "tool", 1.0)),
            ("INSERT INTO home_instances VALUES (?,?,?,?)",
             ("i1", "galaxia", '{"id":"i1","app":"galaxia","gatherer":"","folder":null,"title":"","data":{"note":'
                               '"galaxia stays"},"name":"","galaxia":"f78b","moves":0}', "t")),
            ("INSERT INTO home_instances VALUES (?,?,?,?)",
             ("i2", "files", json.dumps({"id": "i2", "app": "files", "folder": self.u(".galaxia", "uploads", "x")}), "t")),
            ("INSERT INTO own_agents VALUES (?,?,?)", ("ag1", "galaxia", "i1")),
            ("INSERT INTO instance_apps VALUES (?,?,?,?,?)",
             ("peer1", "galaxia", '{"name":"galaxia","label":"L","galaxia":"1.22"}', "1.30", "t")),
            ("INSERT INTO instance_apps VALUES (?,?,?,?,?)",
             ("peer1", "notes", '{"name":"notes","label":"Notes","galaxia":"1.22"}', "1.30", "t")),
            ("INSERT INTO connected_apps VALUES (?,?,?)", ("pager", '{"name":"pager","galaxia":"1.20"}', 1.0)),
            ("INSERT INTO connected_launches VALUES (?,?)",
             ("pager", json.dumps({"cwd": self.u(".galaxia", "apps", "pager"), "command": ["python", "-m", "pager"]}))),
            ("INSERT INTO items VALUES (?,?,?)", ("galaxia:i1", "n1", "t")),
            ("INSERT INTO items VALUES (?,?,?)", ("ag1", "n1", "t")),
            ("INSERT INTO nodes (id, kind, name, parent, grp, at) VALUES (?,?,?,?,?,?)",
             ("n1", "folder", "galaxia", None, "galaxia", "t")),
            ("INSERT INTO avatars VALUES (?,?,?,?,?)", ("galaxia", "ag1", "hamster", "t", 0)),
            *more])

    def agents_db(self, path, home, *, cwds=(), more=()):
        """agents/agents.db of before: its tables as the agent layer declares them."""
        statements = [s for t in AGENTS_TABLES for s in agents_statements(t)] + [kept_scopes.SCHEMA]
        rows = [("INSERT INTO sessions (session_id, group_name, harness, cwd, permission_mode, created_at, status) "
                 "VALUES (?,?,?,?,?,?,?)", (f"s{i}", "galaxia", "claude", cwd, "default", "t", "idle"))
                for i, cwd in enumerate(cwds)]
        rows += [("INSERT INTO instances (id, name, home, machine, first_seen, started_at) VALUES (?,?,?,?,?,?)",
                  ("me", "galaxia", home, "mac", 1.0, 1.0)),
                 ("INSERT INTO home_index VALUES (?,?,?)", (os.path.join(home, "log.db"), "{}", 1.0)),
                 ("INSERT INTO home_index VALUES (?,?,?)", ("../.galaxia-server/log.db", "{}", 1.0)),   # (as kept)
                 ("INSERT INTO home_index_channels VALUES (?,?,?)",
                  (os.path.join(home, "log.db"), "c1", json.dumps({"asked": "use galaxia_exec in ~/.galaxia"}))),
                 ("INSERT INTO shared_settings VALUES (?,?,?,?,?)",
                  ("config", '[context]\npolicy = "galaxia.agents.context.policies.toolkit"\n# galaxia_exec, a comment\n',
                   3, 1.0, "me")),
                 *more]
        make_db(path, statements, rows)
        conn = sqlite3.connect(path)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(scopes)")]
        if "label" in cols:
            conn.execute(f"INSERT INTO scopes ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                         ["galaxia" if c == "label" else "x" for c in cols])
        conn.commit()
        conn.close()

    def standalone(self):
        """A Mac's home of before: its data in itself; Lighthouse's own app's agent among its sessions."""
        g = self.u(".galaxia")
        write(os.path.join(g, "config.toml"),
              '[context.model]\nkey_env = "GALAXIA_LLM_KEY"   # the user\'s own variable (GALAXIA_LLM_KEY)\n'
              '[agents]\nmachine_tools = "galaxia_exec"\n[agents.machine_tools]\ncodex = "galaxia_exec"\n'
              '[group.x]\nclass = "galaxia.agents.context.policies.proactive_context_manager:ProactiveContextManager"\n'
              '# class = "galaxia.agents.something"   (a comment: as it was)\n')
        write(os.path.join(g, "groups", "galaxia.toml"), 'policy = "galaxia.agents.context.policies.toolkit"\n'
                                                         'name = "galaxia"\n')
        write(os.path.join(g, "app_ports.json"), {"galaxia": 60394, "chat": 54202})
        write(os.path.join(g, "app_schedules.json"), {"galaxia/tick": {"ran": 1}, "mail/sync": {"ran": 2}})
        write(os.path.join(g, "app_settings.json"), {"files": {"root": g + "/uploads"}, "notes": {"title": "galaxia"}})
        write(os.path.join(g, "machines_made.json"), {"carried": g + "/apps/sandboxes/data/sandboxes.json"})
        write(os.path.join(g, "settings_shared.json"),
              {"config": {"body": '[context]\npolicy = "galaxia.agents.context.policies.toolkit"\n', "version": 3}})
        write(os.path.join(g, "run", "address.json"), {"url": "http://127.0.0.1:4200", "cwd": self.u("workspace", "galaxia")})
        write(os.path.join(g, "run", "supervisor.lock"), "")
        write(os.path.join(g, "run", "galaxia.sock"), "")
        write(os.path.join(g, "plugins", "mine.py"), "from galaxia.agents.context.interface import policy\n")
        write(os.path.join(g, "agents", "bin", "galaxia"), "#!/bin/sh\nexec /v/python -P -m galaxia.cli \"$@\"\n", 0o755)
        write(os.path.join(g, "agents", "bin", "lighthouse"), "#!/bin/sh\nexec /v/python -P -m galaxia.cli \"$@\"\n",
              0o755)
        write(os.path.join(g, "agents", "pending", "ag1.json"),
              {"v": 1, "agent": "ag1", "messages": ["run galaxia_exec in ~/.galaxia/x"], "unsent": True, "at": 1.0})
        write(os.path.join(g, "apps", "galaxia", "data", "kept.json"), {"galaxia": "an app's own"})
        write(os.path.join(g, "apps", "notes", "data", ".galaxia_schedules.json"), {"digest": {"ran": 1}})
        write(os.path.join(g, "apps", "galaxia", "agent", "notes.md"), "Lighthouse's own app's agent works here\n")
        write(os.path.join(g, "apps", "browser", ".ag-installed.json"),
              {"kind": "git", "source": "https://github.com/galaxia-hq/galaxia-browser", "commit": "c79454a"})
        write(os.path.join(g, "apps", "browser", "agent", "x.md"), "")
        write(os.path.join(g, "logs", "supervisor.log"), "started ~/.galaxia with GALAXIA_HOME\n")
        write(os.path.join(g, "galaxia.db.v2-backup"), "a backup")
        self.platform_db(os.path.join(g, "galaxia.db"))
        make_db(os.path.join(g, "log.db"), ["CREATE TABLE events (text TEXT, p_app TEXT, p_cwd TEXT)"],
                [("INSERT INTO events VALUES (?,?,?)", ("galaxia_exec ran", "galaxia", g + "/apps/galaxia/agent"))])
        own_agent = os.path.join(g, "apps", "galaxia", "agent")
        browser_agent = os.path.join(g, "apps", "browser", "agent")
        self.agents_db(os.path.join(g, "agents", "agents.db"), g,
                       cwds=[own_agent, browser_agent, self.u("workspace", "galaxia")])
        make_db(os.path.join(g, "agents", "context.db"),
                ["CREATE TABLE _reads (read_id INTEGER PRIMARY KEY, p_cwd TEXT, context_id INTEGER)",
                 "CREATE TABLE _contexts (context_id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE)"],
                [("INSERT INTO _reads VALUES (1, ?, 1)", (own_agent,)),
                 ("INSERT INTO _contexts VALUES (1, ?)", (json.dumps({"cwd": own_agent}),))])
        for cwd in (own_agent, browser_agent):
            write(self.u(".claude", "projects", M.claude_key(cwd), "s.jsonl"), "{}\n")
        write(self.u(".galaxia.before-step21", "galaxia.db"), "a backup of the whole home")
        write(self.u("workspace", "galaxia", "pyproject.toml"), 'name = "galaxia"\n')
        return g

    def split(self):
        """A split home: the instance (data.json naming its server's folder) and the server's folder, holding the data
        and the records of a standby on another machine (vm)."""
        g, s = self.u(".galaxia"), self.u(".galaxia-server")
        write(os.path.join(g, "data.json"), {"folder": s})
        write(os.path.join(g, "machines.json"), {"machines": [
            {"name": "vm", "reach": ["ssh", "vm", "python3"], "home": "~/.galaxia-node",
             "folders": ["~/.galaxia", "~/.galaxia-clients", "~/.galaxia-node*", "~/.galaxia-clients/vm-full"]}]})
        write(os.path.join(g, "servers.json"), {"servers": {"vm": {"home": "~/.galaxia", "code": "/home/u/galaxia",
                                                                   "backends": {"galaxia": "b1", "chat": "b2"}}}})
        write(os.path.join(g, "run", "supervisor.lock"), "")
        write(os.path.join(g, "galaxia.db"), "")                # (an instance's, left empty by the split)
        write(os.path.join(s, "role.json"), {"role": "server"})
        write(os.path.join(s, "run", "log.lock"), "")
        write(os.path.join(s, "instances.json"), {"instances": {"galaxia-standby": {
            "machine": "vm", "home": "/home/u/.galaxia-standby", "code": "/home/u/.galaxia-standby-code",
            "link": "vm-galaxia-standby", "name": "galaxia-standby", "backends": {"galaxia": "cefe"}}}})
        write(os.path.join(s, "machines.json"), {"machines": [
            {"name": "vm-galaxia-standby", "home": "/home/u/.galaxia-standby", "instance": True}]})
        write(os.path.join(s, "copies.json"), {"copies": {"c1": {"home": "/home/u/.galaxia-standby/data"}}})
        write(os.path.join(s, "server-route.json"), {"sockets": {"db": "/home/u/.galaxia-standby/data/run/db.sock"}})
        self.platform_db(os.path.join(s, "galaxia.db"))
        self.agents_db(os.path.join(s, "agents", "agents.db"), g, cwds=[os.path.join(g, "apps", "galaxia", "agent")],
                       more=[("INSERT INTO instances (id, name, home, machine, first_seen, started_at) VALUES "
                              "(?,?,?,?,?,?)", ("vmfull", "vm-full", "/home/u/.galaxia-clients/vm-full", "vm", 2.0, 2.0))])
        return g, s

    def copy(self):
        """A copy on a client: its home (data.json naming its data folder there, a copy's), the replica, the queue of
        session rows owed its server, its own context history and its registration -- each as the agent layer makes
        them (keys by core/db/copy.py's identity_key, of the folders as they were)."""
        c = self.u(".galaxia-clients", "srv")
        data = os.path.join(c, "data")
        write(os.path.join(c, "client.json"), {"server": "srv", "as": "mac1", "endpoints": {"db": c + "/run/server/db.sock"}})
        write(os.path.join(c, "data.json"), {"folder": data})
        write(os.path.join(data, "role.json"), {"role": "copy", "server": "/home/u/.galaxia-server", "copy": "cp1"})
        write(os.path.join(c, "run", "supervisor.lock"), "")
        self.agents_db(os.path.join(data, "agents", "agents.db"), c, cwds=[os.path.join(c, "apps", "galaxia", "agent")])
        key = db_copy.identity_key(c)                       # (the agent layer's, of the folders before)
        queue = Path(c, "agents", "session-sync", key, "pending.db")
        session_sync._open(queue).close()
        row = {"session_id": "q1", "cwd": os.path.join(c, "apps", "galaxia", "agent"), "harness": "claude",
               "_scope": "s"}
        make_db(str(queue), [], [("INSERT INTO revisions VALUES (?,1)", ("q1",)),
                                 ("INSERT INTO pending (id, revision, row) VALUES (?,1,?)", ("q1", json.dumps(row)))],
                wal=False)
        write(os.path.join(c, "agents", "context-owner", key, "history.json"), {"said": "kept as it was"})
        write(os.path.join(c, "agents", "instance-registration.json"),
              {"copy": key, "instance": "me", "first_seen": 1.0, "home": c, "machine": "mac"})
        write(self.u(".galaxia-node-mac1", "node.json"), {"home": "~/.galaxia-node-mac1", "server": "srv"})
        write(self.u(".galaxia-node-mac1", "run", "bin", "galaxia-python"), "#!/bin/sh\nexec python3 \"$@\"  # galaxia_app\n",
              0o700)
        code = self.u(".galaxia-standby-code")             # (a server's copy of its code there: core/machines/remote.py)
        write(os.path.join(code, "pyproject.toml"), 'name = "galaxia"  # code, never read\n')
        write(os.path.join(code, ".galaxia-instance.json"), {"server": "s1", "home": self.u(".galaxia-standby")})
        write(os.path.join(code, ".galaxia-commit"), "abc123\n")
        write(os.path.join(code, ".venv", "bin", "pip"), f"#!{code}/.venv/bin/python\n", 0o755)
        write(os.path.join(code, "galaxia", "core", "machines", "machines.json"), {"machines": [{"home": "~/.galaxia-node"}]})
        write(self.u(".galaxia-test", "kept.json"), {"home": "~/.galaxia-test"})
        return c, key


class StandaloneTest(Base):
    def test_fields_said_as_now_and_nothing_else(self):
        g = self.standalone()
        log_db, context_db = state(g)["log.db"], state(g)["agents/context.db"]
        logs = state(os.path.join(g, "logs"))
        code, said, _ = self.migrate()
        self.assertEqual(code, 0, said)
        h = self.u(".lighthouse")
        self.assertFalse(os.path.lexists(g))
        # Lighthouse's own app's folder, and its agent's session where that folder is now
        own_agent = os.path.join(h, "apps", "lighthouse", "agent")
        self.assertTrue(os.path.isfile(os.path.join(own_agent, "notes.md")))
        self.assertFalse(os.path.exists(os.path.join(h, "apps", "galaxia")))
        agents = os.path.join(h, "agents", "agents.db")
        cwds = [c for (c,) in query(agents, "SELECT cwd FROM sessions ORDER BY session_id")]
        self.assertEqual(cwds, [own_agent, os.path.join(h, "apps", "browser", "agent"), self.u("workspace", "galaxia")])
        self.assertTrue(all(os.path.isdir(c) for c in cwds[:2]), cwds)
        for cwd in cwds[:2]:                                  # (Claude Code's transcripts, where its agent works now)
            self.assertTrue(os.path.isfile(self.u(".claude", "projects", M.claude_key(cwd), "s.jsonl")), cwd)
        # the platform's database: its file, its column, the app's id where it is one, a name people gave as it was
        p = os.path.join(h, "lighthouse.db")
        self.assertFalse(os.path.exists(os.path.join(h, "galaxia.db")))
        fresh = sqlite3.connect(":memory:")
        self.addCleanup(fresh.close)
        fresh.execute(platform_schema("instance_apps"))
        self.assertEqual([r[1] for r in query(p, "PRAGMA table_info(instance_apps)")],
                         [r[1] for r in fresh.execute("PRAGMA table_info(instance_apps)")])   # (as the code declares it)
        self.assertEqual(query(p, "SELECT app FROM grants ORDER BY token_hash"), [("lighthouse",), ("notes",)])
        self.assertEqual(query(p, "SELECT app, instance FROM home_instances WHERE id = 'i1'"), [(
            "lighthouse", '{"id":"i1","app":"lighthouse","gatherer":"","folder":null,"title":"","data":{"note":'
                          '"galaxia stays"},"name":"","lighthouse":"f78b","moves":0}')])
        self.assertEqual(json.loads(query(p, "SELECT instance FROM home_instances WHERE id = 'i2'")[0][0])["folder"],
                         os.path.join(h, "uploads", "x"))
        self.assertEqual(query(p, "SELECT app FROM own_agents"), [("lighthouse",)])
        self.assertEqual(query(p, "SELECT lighthouse, app, manifest FROM instance_apps ORDER BY app"), [
            ("peer1", "lighthouse", '{"name":"lighthouse","label":"L","lighthouse":"1.22"}'),
            ("peer1", "notes", '{"name":"notes","label":"Notes","lighthouse":"1.22"}')])
        self.assertEqual(query(p, "SELECT manifest FROM connected_apps"), [('{"name":"pager","lighthouse":"1.20"}',)])
        self.assertEqual(json.loads(query(p, "SELECT launch FROM connected_launches")[0][0])["cwd"],
                         os.path.join(h, "apps", "pager"))
        self.assertEqual(sorted(query(p, "SELECT item FROM items")), [("ag1",), ("lighthouse:i1",)])
        self.assertEqual(query(p, "SELECT group_name FROM avatars"), [("galaxia",)])          # (a group's name)
        self.assertEqual(query(p, "SELECT name, grp FROM nodes"), [("galaxia", "galaxia")])   # (a folder's, a group's)
        self.assertEqual(query(p, "PRAGMA integrity_check"), [("ok",)])
        # agents.db: where its homes are now, the index by its log's path now, its words and labels as they were
        self.assertEqual(query(agents, "SELECT name, home FROM instances"), [("galaxia", h)])
        self.assertEqual(sorted(query(agents, "SELECT file FROM home_index")),
                         sorted([(os.path.join(h, "log.db"),), ("../.lighthouse-server/log.db",)]))
        self.assertEqual(query(agents, "SELECT file, kept FROM home_index_channels"),
                         [(os.path.join(h, "log.db"), json.dumps({"asked": "use galaxia_exec in ~/.galaxia"}))])
        self.assertEqual(query(agents, "SELECT body FROM shared_settings"),
                         [('[context]\npolicy = "lighthouse.agents.context.policies.toolkit"\n# galaxia_exec, a comment\n',)])
        if "label" in [r[1] for r in query(agents, "PRAGMA table_info(scopes)")]:
            self.assertEqual(query(agents, "SELECT label FROM scopes"), [("galaxia",)])
        self.assertEqual(query(agents, "SELECT group_name FROM sessions WHERE session_id = 's0'"), [("galaxia",)])
        # settings: the fields alone -- the user's own variable and the comments as they were
        self.assertEqual(read(os.path.join(h, "config.toml")),
                         '[context.model]\nkey_env = "GALAXIA_LLM_KEY"   # the user\'s own variable (GALAXIA_LLM_KEY)\n'
                         '[agents]\nmachine_tools = "lighthouse_exec"\n[agents.machine_tools]\ncodex = "lighthouse_exec"\n'
                         '[group.x]\nclass = "lighthouse.agents.context.policies.proactive_context_manager:'
                         'ProactiveContextManager"\n# class = "galaxia.agents.something"   (a comment: as it was)\n')
        self.assertEqual(read(os.path.join(h, "groups", "galaxia.toml")),
                         'policy = "lighthouse.agents.context.policies.toolkit"\nname = "galaxia"\n')
        self.assertIn("lighthouse.agents", json.loads(read(os.path.join(h, "settings_shared.json")))["config"]["body"])
        # records: keys by app id, moved paths; words in them as they were
        self.assertEqual(json.loads(read(os.path.join(h, "app_ports.json"))), {"lighthouse": 60394, "chat": 54202})
        self.assertEqual(json.loads(read(os.path.join(h, "app_schedules.json"))),
                         {"lighthouse/tick": {"ran": 1}, "mail/sync": {"ran": 2}})
        self.assertEqual(json.loads(read(os.path.join(h, "app_settings.json"))),
                         {"files": {"root": h + "/uploads"}, "notes": {"title": "galaxia"}})
        self.assertEqual(json.loads(read(os.path.join(h, "machines_made.json")))["carried"],
                         h + "/apps/sandboxes/data/sandboxes.json")
        self.assertEqual(json.loads(read(os.path.join(h, "apps", "browser", ".ag-installed.json")))["source"],
                         "https://github.com/ai-lighthouse-project/lighthouse-browser")
        # files Lighthouse wrote, by their names now; a running home's records as they were (made again at a start)
        self.assertFalse(os.path.exists(os.path.join(h, "agents", "bin", "galaxia")))
        script = os.path.join(h, "agents", "bin", "lighthouse")
        self.assertIn("-P -m lighthouse.cli", read(script))
        self.assertEqual(os.stat(script).st_mode & 0o777, 0o755)
        self.assertFalse(os.path.exists(os.path.join(h, "run", "galaxia.sock")))
        self.assertEqual(json.loads(read(os.path.join(h, "run", "address.json")))["cwd"], self.u("workspace", "galaxia"))
        # as they were: history, an unsent message, an app's own, the logs, a backup, a checkout named galaxia
        self.assertEqual(state(h)["log.db"], log_db)
        self.assertEqual(state(h)["agents/context.db"], context_db)
        self.assertEqual(json.loads(read(os.path.join(h, "agents", "pending", "ag1.json")))["messages"],
                         ["run galaxia_exec in ~/.galaxia/x"])
        self.assertEqual(json.loads(read(os.path.join(h, "apps", "lighthouse", "data", "kept.json"))),
                         {"galaxia": "an app's own"})
        self.assertEqual(json.loads(read(os.path.join(h, "apps", "notes", "data", ".lighthouse_schedules.json"))),
                         {"digest": {"ran": 1}})                                 # (lighthouse_app's clock's file)
        self.assertEqual(state(os.path.join(h, "logs")), logs)
        self.assertTrue(os.path.exists(os.path.join(h, "galaxia.db.v2-backup")))
        self.assertTrue(os.path.isdir(self.u(".galaxia.before-step21")))
        self.assertEqual(read(self.u("workspace", "galaxia", "pyproject.toml")), 'name = "galaxia"\n')
        self.assertTrue(any("plugins/mine.py: your plugin imports Lighthouse" in line for line in said), said)
        self.assertEqual(homes.own_folder(".lighthouse", self.user), h)
        # again: nothing
        everything = state(self.user)
        code, said, run = self.migrate()
        self.assertEqual((code, run.changed), (0, 0), said)
        self.assertEqual(state(self.user), everything)

    def test_a_dry_run_changes_nothing_and_says_what_a_run_does(self):
        self.standalone()
        before = state(self.user)
        code, said, run = self.migrate(dry=True)
        self.assertEqual(code, 0)
        self.assertEqual(state(self.user), before)
        self.assertTrue(any(line == "would: moved ~/.galaxia -> ~/.lighthouse" for line in said), said)
        dry = run.changed
        self.assertEqual(self.migrate()[2].changed, dry)

    def test_nothing_moved_while_something_runs(self):
        g = self.standalone()
        fd = os.open(os.path.join(g, "run", "supervisor.lock"), os.O_RDONLY)
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            before = state(self.user)
            with self.assertRaises(M.Refused) as got:
                self.migrate()
            self.assertIn("Lighthouse runs on ~/.galaxia", str(got.exception))
            self.assertEqual(state(self.user), before)
        finally:
            os.close(fd)
        self.assertEqual(self.migrate()[0], 0)

    def test_nothing_there_nothing_done(self):
        code, said, run = self.migrate()
        self.assertEqual((code, run.changed), (0, 0))
        self.assertIn("nothing to migrate", said[0])


class ClashTest(Base):
    """Each clash refused by the preflight, said, before anything moves."""

    def refused(self, says):
        before = state(self.user)
        with self.assertRaises(M.Refused) as got:
            self.migrate()
        self.assertIn("nothing moved", str(got.exception))
        self.assertIn(says, str(got.exception))
        self.assertEqual(state(self.user), before)
        with self.assertRaises(M.Refused):
            self.migrate(dry=True)
        self.assertEqual(state(self.user), before)

    def test_a_folder_and_its_name_now(self):
        self.standalone()
        write(self.u(".lighthouse", "config.toml"), "# a home started since\n")
        self.refused("~/.galaxia and ~/.lighthouse are both there")

    def test_the_database_and_the_app_folder_by_both_names(self):
        g = self.standalone()
        write(os.path.join(g, "lighthouse.db"), "made since")
        os.makedirs(os.path.join(g, "apps", "lighthouse"))
        self.refused("galaxia.db and ~/.galaxia/lighthouse.db are both there")
        self.refused("apps/galaxia and ~/.galaxia/apps/lighthouse are both there")

    def test_a_row_of_the_app_beside_one_of_its_name_now(self):
        g = self.u(".galaxia")
        self.platform_db(os.path.join(g, "galaxia.db"), more=[
            ("INSERT INTO instance_apps VALUES (?,?,?,?,?)", ("peer1", "lighthouse", "{}", "1.30", "t")),
            ("INSERT INTO connected_apps VALUES (?,?,?)", ("lighthouse", "{}", 1.0)),
            ("INSERT INTO connected_apps VALUES (?,?,?)", ("galaxia", "{}", 1.0)),
            ("INSERT INTO items VALUES (?,?,?)", ("lighthouse:i1", "n1", "t"))])
        self.refused("instance_apps has 1 row(s) of 'galaxia' beside the same of 'lighthouse'")
        self.refused("connected_apps has 1 row(s)")
        self.refused("items has 1 app instance(s)")

    def test_json_keys_by_both_names(self):
        g = self.u(".galaxia")
        self.platform_db(os.path.join(g, "galaxia.db"), more=[
            ("INSERT INTO home_instances VALUES (?,?,?,?)", ("i3", "notes", '{"galaxia":"a","lighthouse":"b"}', "t"))])
        write(os.path.join(g, "app_ports.json"), {"galaxia": 1, "lighthouse": 2})
        self.refused("home_instances.instance of row")
        self.refused("app_ports.json: both 'galaxia' and 'lighthouse'")

    def test_the_column_by_both_names(self):
        g = self.u(".galaxia")
        self.platform_db(os.path.join(g, "galaxia.db"))
        conn = sqlite3.connect(os.path.join(g, "galaxia.db"))
        conn.execute("ALTER TABLE instance_apps ADD COLUMN lighthouse TEXT")
        conn.commit()
        conn.close()
        self.refused("instance_apps has both columns galaxia and lighthouse")


class SplitTest(Base):
    def test_the_instance_finds_its_server_and_another_machine_s_folders_are_said_as_its_run_moves_them(self):
        self.split()
        code, said, _ = self.migrate()
        self.assertEqual(code, 0, said)
        h, hs = self.u(".lighthouse"), self.u(".lighthouse-server")
        self.assertEqual(json.loads(read(os.path.join(h, "data.json"))), {"folder": hs})
        self.assertEqual(homes.data(h), hs)
        self.assertTrue(homes.is_server(hs))
        self.assertEqual(query(os.path.join(hs, "lighthouse.db"), "SELECT app FROM grants ORDER BY token_hash"),
                         [("lighthouse",), ("notes",)])
        self.assertTrue(os.path.isfile(os.path.join(h, "lighthouse.db")))
        self.assertEqual(sorted(query(os.path.join(hs, "agents", "agents.db"), "SELECT name, home FROM instances")),
                         [("galaxia", h), ("vm-full", "/home/u/.lighthouse-clients/vm-full")])
        machine = json.loads(read(os.path.join(h, "machines.json")))["machines"][0]
        self.assertEqual((machine["name"], machine["home"], machine["folders"]),
                         ("vm", "~/.lighthouse-node", ["~/.lighthouse", "~/.lighthouse-clients", "~/.lighthouse-node*",
                                                       "~/.lighthouse-clients/vm-full"]))
        self.assertEqual(json.loads(read(os.path.join(h, "servers.json"))), {"servers": {"vm": {
            "home": "~/.lighthouse", "code": "/home/u/galaxia", "backends": {"lighthouse": "b1", "chat": "b2"}}}})
        standby = json.loads(read(os.path.join(hs, "instances.json")))["instances"]
        self.assertEqual(standby, {"galaxia-standby": {             # (its name, a link's name: as they were)
            "machine": "vm", "home": "/home/u/.lighthouse-standby", "code": "/home/u/.lighthouse-standby-code",
            "link": "vm-galaxia-standby", "name": "galaxia-standby", "backends": {"lighthouse": "cefe"}}})
        self.assertEqual(json.loads(read(os.path.join(hs, "machines.json")))["machines"][0]["name"], "vm-galaxia-standby")
        self.assertEqual(json.loads(read(os.path.join(hs, "copies.json")))["copies"]["c1"]["home"],
                         "/home/u/.lighthouse-standby/data")
        named = [line for line in said if line.startswith("named on vm:")]
        self.assertEqual(len(named), 1, said)
        self.assertIn("~/.galaxia-node", named[0])
        self.assertIn("/home/u/.galaxia-standby", named[0])
        everything = state(self.user)
        self.assertEqual(self.migrate()[2].changed, 0)
        self.assertEqual(state(self.user), everything)

    def test_what_the_server_sends_its_copies_after_it_names_nothing_of_before(self):
        """The server's change log (core/db/changes.py), recording for a copy before the migration: what a copy asks
        for after it -- from its position before -- is the schema moved and every changed row as it is now."""
        _, s = self.split()
        path = os.path.join(s, "galaxia.db")
        conn = sqlite3.connect(path, isolation_level=None)
        db_changes.ensure(conn)
        seq0 = conn.execute(f"SELECT max(seq) FROM {db_changes.CHANGES}").fetchone()[0] or 0
        schema0 = conn.execute("PRAGMA schema_version").fetchone()[0]
        conn.close()
        self.assertEqual(self.migrate()[0], 0)
        conn = sqlite3.connect(os.path.join(self.u(".lighthouse-server"), "lighthouse.db"), isolation_level=None)
        try:
            got = db_changes.changes(conn, {"seq": seq0, "events": 0, "schema": schema0})
        finally:
            conn.close()
        self.assertFalse(got["fresh"])
        self.assertIn("lighthouse", [c[0] for c in got["shapes"]["instance_apps"]])
        self.assertNotIn("galaxia", [c[0] for c in got["shapes"]["instance_apps"]])
        sent = got["rows"]
        for table in ("grants", "home_instances", "own_agents", "instance_apps", "items"):
            self.assertIn(table, sent)
            self.assertNotIn('"galaxia"', json.dumps(sent[table]["put"]).replace('\\"', '"'), table)

    def test_nothing_moved_while_its_server_runs(self):
        _, s = self.split()
        fd = os.open(os.path.join(s, "run", "log.lock"), os.O_RDONLY)
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            before = state(self.user)
            with self.assertRaises(M.Refused):
                self.migrate()
            self.assertEqual(state(self.user), before)
        finally:
            os.close(fd)


class CopyTest(Base):
    def test_a_copy_s_queue_history_and_registration_by_its_key_now_verified_as_the_agent_layer_does(self):
        _, key_before = self.copy()
        old_code = raw(self.u(".galaxia-standby-code"))
        code, said, _ = self.migrate()
        self.assertEqual(code, 0, said)
        c = self.u(".lighthouse-clients", "srv")
        key = db_copy.identity_key(c)                       # (the agent layer's, of the folders now)
        self.assertNotEqual(key, key_before)
        self.assertFalse(os.path.exists(os.path.join(c, "agents", "session-sync", key_before)))
        self.assertEqual(json.loads(read(os.path.join(c, "agents", "context-owner", key, "history.json"))),
                         {"said": "kept as it was"})
        queued = session_sync.rows(Path(c, "agents", "session-sync", key, "pending.db"))
        self.assertEqual(queued["q1"]["cwd"], os.path.join(c, "apps", "lighthouse", "agent"))
        # its registration, as instances.py's start checks it: its key, and the replica's row of it
        proof = json.loads(read(os.path.join(c, "agents", "instance-registration.json")))
        replica = os.path.join(homes.data(c), "agents", "agents.db")
        found = query(replica, "SELECT first_seen, home, machine FROM instances WHERE id = 'me'")[0]
        self.assertEqual(proof, dict(copy=key, instance="me", first_seen=found[0], home=found[1], machine=found[2]))
        self.assertEqual(found[1], c)
        self.assertEqual(json.loads(read(os.path.join(c, "client.json")))["endpoints"]["db"], c + "/run/server/db.sock")
        node = self.u(".lighthouse-node-mac1")
        self.assertEqual(json.loads(read(os.path.join(node, "node.json")))["home"], "~/.lighthouse-node-mac1")
        self.assertIn("lighthouse_app", read(os.path.join(node, "run", "bin", "lighthouse-python")))
        self.assertEqual(raw(self.u(".galaxia-standby-code")), old_code)   # (its code, marks, environment: to go back)
        self.assertFalse(os.path.exists(self.u(".lighthouse-standby-code")))
        self.assertIn("left ~/.galaxia-standby-code: a copy of Lighthouse's code of before, kept as it is (its marks and "
                      "environment too, to go back to); the records name ~/.lighthouse-standby-code: put the code of now "
                      "there before it starts", "\n".join(said))
        self.assertTrue(os.path.isdir(self.u(".galaxia-test")))           # (not one of Lighthouse's)
        self.assertEqual(self.migrate()[2].changed, 0)

    def test_the_key_folder_by_both_keys_is_a_clash(self):
        c, key_before = self.copy()
        new_key = M.identity_key(M.path_now(os.path.realpath(os.path.join(c, "data"))), "cp1")
        os.makedirs(os.path.join(c, "agents", "session-sync", new_key))
        before = state(self.user)
        with self.assertRaises(M.Refused) as got:
            self.migrate()
        self.assertIn("session-sync", str(got.exception))
        self.assertEqual(state(self.user), before)


class WriteAheadLogTest(Base):
    """A database whose last commits are in its write-ahead log alone (a stop cut short): the preflight and a dry run read
    them, from a copy -- nothing of the original opened, nothing made beside it -- and a run changes them."""

    def wal_home(self, *statements):
        g = self.u(".galaxia")
        self.platform_db(os.path.join(g, "galaxia.db"))
        wal_only(os.path.join(g, "galaxia.db"), statements)
        conn = sqlite3.connect(f"file:{os.path.join(g, 'galaxia.db')}?mode=ro&immutable=1", uri=True)
        try:                                                # (the fixture: the file alone does not hold them)
            self.assertEqual(conn.execute("SELECT count(*) FROM grants WHERE token_hash = 'wal'").fetchone()[0], 0)
        finally:
            conn.close()
        return g

    def test_a_clash_in_the_log_alone_is_refused_before_anything_moves(self):
        self.wal_home("INSERT INTO instance_apps VALUES ('peer1', 'lighthouse', '{}', '1.30', 't')")
        before = raw(self.user)
        for dry in (True, False):
            with self.assertRaises(M.Refused) as got:
                self.migrate(dry=dry)
            self.assertIn("instance_apps has 1 row(s) of 'galaxia' beside the same of 'lighthouse'", str(got.exception))
            self.assertEqual(raw(self.user), before)      # (galaxia.db, its -wal; no -shm made)

    def test_a_schema_change_in_the_log_alone_is_refused_before_anything_moves(self):
        self.wal_home("ALTER TABLE instance_apps ADD COLUMN lighthouse TEXT")
        before = raw(self.user)
        with self.assertRaises(M.Refused) as got:
            self.migrate()
        self.assertIn("instance_apps has both columns galaxia and lighthouse", str(got.exception))
        self.assertEqual(raw(self.user), before)

    def test_a_row_in_the_log_alone_is_counted_by_a_dry_run_and_changed_by_a_run(self):
        self.wal_home("INSERT INTO grants (token_hash, app, act, asker, target, source, minted_at) "
                      "VALUES ('wal', 'galaxia', 'coordinate', 'a1', 'a1', 'tool', 1.0)")
        before = raw(self.user)
        _, said, _ = self.migrate(dry=True)
        self.assertTrue(any("grants.app: 2" in line for line in said), said)
        self.assertEqual(raw(self.user), before)
        self.assertEqual(self.migrate()[0], 0)
        p = self.u(".lighthouse", "lighthouse.db")
        self.assertEqual(query(p, "SELECT app FROM grants WHERE token_hash = 'wal'"), [("lighthouse",)])
        self.assertFalse(os.path.exists(p + "-wal") and os.path.getsize(p + "-wal"))   # (checkpointed)


class CodeAndInventoryTest(Base):
    def test_the_code_of_now_staged_beside_the_code_of_before_is_never_touched(self):
        old, new = self.u(".galaxia-standby-code"), self.u(".lighthouse-standby-code")
        for code, mark in ((old, ".galaxia"), (new, ".lighthouse")):
            write(os.path.join(code, f"{mark}-instance.json"), {"server": "s1", "home": self.u(f"{mark}-standby")})
            write(os.path.join(code, f"{mark}-commit"), "abc\n")
            write(os.path.join(code, ".venv", "bin", "pip"), f"#!{code}/.venv/bin/python\n", 0o755)
            write(os.path.join(code, "lighthouse", "core", "machines", "machines.json"), {"machines": []})
        write(self.u(".galaxia-standby", "data", "role.json"), {"role": "copy", "copy": "cp1"})
        before = raw(old), raw(new)
        code, said, _ = self.migrate()
        self.assertEqual(code, 0, said)
        self.assertEqual((raw(old), raw(new)), before)
        self.assertIn("the records name ~/.lighthouse-standby-code: the code of now is there already", "\n".join(said))
        self.assertTrue(os.path.isdir(self.u(".lighthouse-standby", "data")))
        self.assertEqual(self.migrate()[2].changed, 0)

    def test_a_copy_of_code_inside_a_folder_that_moves_its_marks_and_stale_environment(self):
        inner = self.u(".galaxia-node", "code")
        write(os.path.join(inner, ".galaxia-instance.json"), {"home": self.u(".galaxia-node")})
        write(os.path.join(inner, ".venv", "bin", "pip"), f"#!{inner}/.venv/bin/python\n", 0o755)
        write(self.u(".galaxia-node", "node.json"), {"home": "~/.galaxia-node"})
        code, said, _ = self.migrate()
        self.assertEqual(code, 0, said)
        inner = self.u(".lighthouse-node", "code")
        self.assertEqual(sorted(os.listdir(inner)), [".lighthouse-instance.json"])        # (its venv named where it was)
        self.assertEqual(json.loads(read(os.path.join(inner, ".lighthouse-instance.json"))),
                         {"home": self.u(".lighthouse-node")})
        self.assertEqual(self.migrate()[2].changed, 0)

    def test_what_the_user_changes_by_hand_is_said_and_left(self):
        self.standalone()
        unit = self.u(".config", "systemd", "user", "lighthouse-data.service")
        write(unit, "[Service]\nExecStart=%h/galaxia/.venv/bin/galaxia server run --folder %h/.galaxia-server\n"
                    "Environment=GALAXIA_HOME=%h/.galaxia\n")
        write(self.u(".zshrc"), "export GALAXIA_HOME=~/.galaxia\nalias g='cd ~/workspace/galaxia'\n")
        write(self.u(".codex", "galaxia-123.config.toml"), "x = 1\n")
        write(self.u(".galaxia", "apps", "browser", "app.toml"), 'name = "browser"\ngalaxia = "1.22"\n')
        os.makedirs(self.u(".galaxia", "apps", "browser", ".venv"))
        outside = raw(self.u(".config")), read(self.u(".zshrc"))
        code, said, _ = self.migrate()
        self.assertEqual(code, 0, said)
        text = "\n".join(said)
        self.assertIn("left ~/.config/systemd/user/lighthouse-data.service: names Lighthouse by its names before "
                      "(%h/.galaxia, %h/.galaxia-server, %h/galaxia/.venv/bin/galaxia, GALAXIA_HOME)", text)
        self.assertIn("left ~/.zshrc: names Lighthouse by its names before (GALAXIA_HOME, ~/.galaxia)", text)
        self.assertIn("`lighthouse apps update browser` once Lighthouse runs (its Python environment made again", text)
        self.assertIn("left 1 of Lighthouse's Codex run settings", text)
        self.assertEqual((raw(self.u(".config")), read(self.u(".zshrc"))), outside)


class SharedStandbyTest(Base):
    """A client machine: its full client (~/.galaxia-clients/<name>, under a systemd unit) running on a standby's data
    (~/.galaxia-standby/data, a copy of the server's, no supervisor of its own), a node, the standby's code its server
    copied there -- and the server's records of them, on the server's machine. Both migrated: each side's records name
    what the other side has now, and the client starts as instances.start starts it, offline, on its registration
    corroborated."""

    def vm(self):
        c, s = self.u(".galaxia-clients", "vm-full"), self.u(".galaxia-standby")
        data = os.path.join(s, "data")
        write(os.path.join(c, "client.json"), {"server": "srv", "as": "vm-full",
                                               "endpoints": {"db": c + "/run/upstream/db.sock"}})
        write(os.path.join(c, "data.json"), {"folder": data})
        write(os.path.join(c, "id.json"), {"id": "me", "made": 1.0})
        write(os.path.join(c, "run", "supervisor.lock"), "")                        # (the active supervisor's, stopped)
        write(os.path.join(s, "id.json"), {"id": "standby", "made": 1.0})
        write(os.path.join(s, "data.json"), {"folder": "data"})
        write(os.path.join(data, "role.json"), {"role": "copy", "server": "/Users/m/.galaxia-server", "copy": "cp1"})
        replica = os.path.join(data, "agents", "agents.db")
        self.agents_db(replica, c, cwds=[os.path.join(c, "apps", "galaxia", "agent")])
        conn = sqlite3.connect(replica)
        conn.execute("UPDATE instances SET machine = ?", (socket.gethostname(),))
        conn.commit()
        conn.close()
        conn = sqlite3.connect(replica)
        conn.execute(f"CREATE TABLE IF NOT EXISTS {db_changes.POSITION} (seq INTEGER, events INTEGER, schema INTEGER, "
                     f"at REAL, scope TEXT, channels TEXT)")
        conn.execute(f"INSERT INTO {db_changes.POSITION} (seq, events, schema, at, scope) VALUES (7, 7, 1, 1.0, 'whole')")
        conn.commit()
        conn.close()
        key = db_copy.identity_key(c)                       # (the agent layer's, of the folders before)
        self.assertEqual(key, M.identity_key(os.path.realpath(data), "cp1"))
        queue = Path(c, "agents", "session-sync", key, "pending.db")
        session_sync._open(queue).close()
        row = {"session_id": "q1", "cwd": os.path.join(c, "apps", "galaxia", "agent"), "harness": "claude", "_scope": "s"}
        make_db(str(queue), [], [("INSERT INTO revisions VALUES (?,1)", ("q1",)),
                                 ("INSERT INTO pending (id, revision, row) VALUES (?,1,?)", ("q1", json.dumps(row)))],
                wal=False)
        write(os.path.join(c, "agents", "context-owner", key, "history.json"), {"said": "kept"})
        write(os.path.join(c, "agents", "instance-registration.json"),
              {"copy": key, "instance": "me", "first_seen": 1.0, "home": c, "machine": socket.gethostname()})
        n = self.u(".galaxia-node")
        write(os.path.join(n, "node.json"), {"home": "~/.galaxia-node", "server": "srv"})
        write(os.path.join(n, "run", "supervisor.lock"), "")
        code = self.u(".galaxia-standby-code")
        write(os.path.join(code, ".galaxia-instance.json"), {"server": "srv", "home": s})
        write(os.path.join(code, ".galaxia-commit"), "abc123\n")
        write(os.path.join(code, ".venv", "bin", "pip"), f"#!{code}/.venv/bin/python\n", 0o755)
        write(self.u(".config", "systemd", "user", "lighthouse-vm-full.service"),
              "[Service]\nExecStart=%h/.galaxia-standby-code/.venv/bin/galaxia --home %h/.galaxia-clients/vm-full "
              "start --port 4201 --no-open\n")
        return c, s, key

    def server_side(self, vm):
        """The server's folder, on its own machine: its records of the client machine's standby, copy and node, by
        that machine's paths."""
        mac = tempfile.mkdtemp(prefix="lh-mig-srv-")
        self.addCleanup(shutil.rmtree, mac, True)
        srv = os.path.join(mac, ".galaxia-server")
        write(os.path.join(srv, "role.json"), {"role": "server"})
        write(os.path.join(srv, "instances.json"), {"instances": {"galaxia-standby": {
            "machine": "vm", "home": f"{vm}/.galaxia-standby", "code": f"{vm}/.galaxia-standby-code",
            "link": "vm-galaxia-standby", "name": "galaxia-standby"}}})
        write(os.path.join(srv, "copies.json"), {"copies": {"cp1": {"home": f"{vm}/.galaxia-standby/data"}}})
        write(os.path.join(srv, "machines.json"), {"machines": [
            {"name": "vm-galaxia-standby", "home": f"{vm}/.galaxia-standby", "instance": True},
            {"name": "vm", "home": "~/.galaxia-node", "folders": ["~/.galaxia-clients/vm-full"]}]})
        return mac, srv

    def test_both_sides_migrated_name_each_other_and_the_client_starts_on_the_standby_s_data(self):
        c_before, _, key_before = self.vm()
        mac, srv = self.server_side(self.user)
        said = []
        self.assertEqual(M.Run(mac, False, said.append).run(), 0, said)
        code, vm_said, _ = self.migrate()
        self.assertEqual(code, 0, vm_said)
        c, s = self.u(".lighthouse-clients", "vm-full"), self.u(".lighthouse-standby")
        # the client machine's side: the client's data is the standby's, by its name now; the copy's keys and registration with it
        self.assertEqual(homes.data(c), os.path.join(s, "data"))
        self.assertTrue(homes.copied(c))
        key = db_copy.identity_key(c)
        self.assertNotEqual(key, key_before)
        self.assertEqual(sorted(os.listdir(os.path.join(c, "agents", "session-sync"))), [key])
        self.assertEqual(sorted(os.listdir(os.path.join(c, "agents", "context-owner"))), [key])
        self.assertEqual(session_sync.rows(Path(c, "agents", "session-sync", key, "pending.db"))["q1"]["cwd"],
                         os.path.join(c, "apps", "lighthouse", "agent"))
        self.assertFalse(os.path.exists(c_before) or os.path.exists(self.u(".galaxia-standby")))
        self.assertEqual(json.loads(read(self.u(".lighthouse-node", "node.json")))["home"], "~/.lighthouse-node")
        # the client starts as it does with its server not reached yet: offline, its registration corroborated
        proof = json.loads(read(os.path.join(c, "agents", "instance-registration.json")))
        self.assertEqual(proof["home"], c)
        with mock.patch.object(runtime_instances, "refresh", side_effect=runtime_instances.UpstreamDown("down")), \
                mock.patch.object(runtime_agents, "own"):
            self.assertEqual(runtime_instances.start(c), ("me", proof))
        # the server's side: its records name what the client machine has now
        inst = json.loads(read(os.path.join(mac, ".lighthouse-server", "instances.json")))["instances"]["galaxia-standby"]
        self.assertEqual((inst["home"], inst["code"]), (s, self.u(".lighthouse-standby-code")))
        copies = json.loads(read(os.path.join(mac, ".lighthouse-server", "copies.json")))["copies"]
        self.assertEqual(copies["cp1"]["home"], homes.data(c))
        machines = json.loads(read(os.path.join(mac, ".lighthouse-server", "machines.json")))["machines"]
        self.assertEqual([m["home"] for m in machines], [s, "~/.lighthouse-node"])
        self.assertEqual(machines[1]["folders"], ["~/.lighthouse-clients/vm-full"])
        # left for the rollout: the old code as it was, the unit naming the paths before
        text = "\n".join(vm_said)
        self.assertIn("left ~/.galaxia-standby-code: a copy of Lighthouse's code of before", text)
        self.assertIn("left ~/.config/systemd/user/lighthouse-vm-full.service: names Lighthouse by its names before "
                      "(%h/.galaxia-clients, %h/.galaxia-standby-code/.venv/bin/galaxia)", text)
        self.assertEqual(self.migrate()[2].changed, 0)
        self.assertEqual(M.Run(mac, False, said.append).run(), 0)


class StoppedHalfwayTest(Base):
    def everything(self):
        self.standalone()
        os.rename(self.u(".galaxia"), self.u(".galaxia-node-x"))      # (a second home beside the split one)
        self.split()
        self.copy()

    def test_a_run_stopped_at_any_of_its_changes_is_finished_by_running_again(self):
        self.everything()
        code, _, run = self.migrate()
        self.assertEqual(code, 0)
        done, total = state(self.user), run.changed
        self.assertGreater(total, 30)
        for stop_at in range(1, total + 1):
            with self.subTest(stop_at=stop_at):
                shutil.rmtree(self.user)
                os.makedirs(self.user)
                self.everything()
                calls = {"n": 0}
                did = M.Run.did

                def failing(run, what, _did=did):
                    if run.writing:
                        calls["n"] += 1
                        if calls["n"] == stop_at:
                            raise OSError(f"stopped at change {stop_at}: {what}")
                    _did(run, what)
                with mock.patch.object(M.Run, "did", failing):
                    with self.assertRaises(OSError):
                        self.migrate()
                self.assertEqual(self.migrate()[0], 0)
                self.assertEqual(state(self.user), done)


class CommandTest(Base):
    def test_by_the_command_and_alone_with_the_standard_library(self):
        self.standalone()
        before = state(self.user)
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        got = subprocess.run([sys.executable, "-m", "lighthouse.cli", "migrate-galaxia", "--dry-run", "--user",
                              self.user], cwd=ROOT, env={**env, "PYTHONPATH": ROOT}, capture_output=True, text=True,
                             timeout=120)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("would: moved ~/.galaxia -> ~/.lighthouse", got.stdout)
        with open(MODULE) as fh:                        # (as through a machine's reach: python3 - ... < the file)
            alone = subprocess.run([sys.executable, "-I", "-", "--dry-run", "--user", self.user], stdin=fh,
                                   cwd=self.user, capture_output=True, text=True, timeout=120)
        self.assertEqual(alone.returncode, 0, alone.stderr)
        self.assertEqual(alone.stdout, got.stdout)
        self.assertEqual(state(self.user), before)

    def test_the_user_s_own_folder_refused_under_tests(self):
        got = subprocess.run([sys.executable, "-I", MODULE, "--dry-run", "--user", M._account_home()],
                             env={**os.environ, "GX_TESTING": "1"}, capture_output=True, text=True, timeout=60)
        self.assertEqual(got.returncode, 1)
        self.assertIn("refused", got.stderr)


if __name__ == "__main__":
    unittest.main()
