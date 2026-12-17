"""(37.3b) Where the lighthouse app keeps what it keeps of coordination (keeper.py): a SQLite file in its own folder
(<home>/apps/lighthouse/data/coordination.db, the platform's data.folder), each watch and subagent as it is now -- its
latest record -- by its number or id, read back at the app's start. Never in the log: no context build, history, Chat
view or coordinator's context reads an app's own folder, and a record holds its grant's token (the app's alone to
present). The file is made readable by its owner alone."""
import json
import os
import sqlite3
import threading
from typing import Any, Dict, List, Tuple

FILE = "coordination.db"
KINDS = ("watch", "subagent")


class Store:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.Lock()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        os.close(fd)
        os.chmod(path, 0o600)
        conn = self._conn()
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS records (kind TEXT NOT NULL, key TEXT NOT NULL, "
                         "payload TEXT NOT NULL, PRIMARY KEY (kind, key))")
        finally:
            conn.close()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def put(self, kind: str, key: Any, record: Dict[str, Any]) -> None:
        if kind not in KINDS:
            raise ValueError(kind)
        with self.lock:
            conn = self._conn()
            try:
                with conn:
                    conn.execute("INSERT INTO records (kind, key, payload) VALUES (?, ?, ?) ON CONFLICT (kind, key) "
                                 "DO UPDATE SET payload = excluded.payload", (kind, str(key), json.dumps(record)))
            finally:
                conn.close()

    def load(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """(its watches, its subagents), as each is now."""
        with self.lock:
            conn = self._conn()
            try:
                rows = conn.execute("SELECT kind, payload FROM records ORDER BY rowid").fetchall()
            finally:
                conn.close()
        out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in KINDS}
        for kind, payload in rows:
            out[kind].append(json.loads(payload))
        return out["watch"], out["subagent"]
