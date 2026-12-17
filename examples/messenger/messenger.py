"""Messenger: a simple messaging app with a UI of its own, outside Lighthouse.

    python messenger.py [--port 4719] [--group NAME] [--data FOLDER]

It serves its own page at http://127.0.0.1:<port>/ (ui/): channels (#general, and those you make) and a direct
conversation with each agent. Its messages are kept in a SQLite file of its own (data/messages.db beside it, or
--data). And it connects to the Lighthouse it finds (lighthouse_app's connect(): LIGHTHOUSE_URL, else ~/.lighthouse's address) as
an app Lighthouse did not start -- its manifest app.toml beside it, its instance in --group (else LIGHTHOUSE_GROUP, else
Lighthouse's default group):

- agents of that group get its tools: messenger_channels, messenger_read, messenger_send (posting as the agent);
- what you write in an agent's direct conversation, or in a channel naming it (@its name), is sent to that agent;
- its list of agents is the group's, with what each is doing.

With no Lighthouse running it is a plain messaging app: agents are listed as unavailable, and it connects once Lighthouse
starts (the library connects again by itself). Standard library only, besides lighthouse_app."""

import argparse
import json
import os
import re
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, "ui")
PORT = 4719
DM = "dm:"                        # a direct conversation's key, before the agent's channel
AGENTS_EVERY = 3.0                # seconds between reads of the group's agents
FIRST_EVERY = 0.5                 # ... and until the first read since it connected (its group, shown at once)
CHANNEL_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}


# -- its messages, kept

class Store:
    """The channels and messages, in SQLite: each message its channel, who wrote it (the user, or an agent by its
    channel and name), when, its text, and a note (whether it reached the agent it was for)."""

    def __init__(self, path: str):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock, self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS channels (name TEXT PRIMARY KEY, made REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, channel TEXT NOT NULL, author TEXT NOT NULL,
                    kind TEXT NOT NULL, agent TEXT, text TEXT NOT NULL, at REAL NOT NULL, note TEXT);
                CREATE INDEX IF NOT EXISTS by_channel ON messages (channel, id);""")
            self.db.execute("INSERT OR IGNORE INTO channels VALUES ('general', ?)", (time.time(),))

    def channels(self) -> List[str]:
        with self.lock:
            return [r[0] for r in self.db.execute("SELECT name FROM channels ORDER BY made")]

    def make(self, name: str) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO channels VALUES (?, ?)", (name, time.time()))

    def post(self, channel: str, author: str, kind: str, text: str, agent: Optional[str] = None,
             note: Optional[str] = None) -> Dict[str, Any]:
        with self.lock, self.db:
            cur = self.db.execute("INSERT INTO messages (channel, author, kind, agent, text, at, note) "
                                  "VALUES (?, ?, ?, ?, ?, ?, ?)", (channel, author, kind, agent, text, time.time(), note))
            return self._one(cur.lastrowid)

    def noted(self, mid: int, note: str) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE messages SET note = ? WHERE id = ?", (note, mid))

    def messages(self, channel: str, after: int = 0, limit: int = 200) -> List[Dict[str, Any]]:
        with self.lock:
            rows = self.db.execute("SELECT * FROM (SELECT id, channel, author, kind, agent, text, at, note FROM messages "
                                   "WHERE channel = ? AND id > ? ORDER BY id DESC LIMIT ?) ORDER BY id",
                                   (channel, after, limit)).fetchall()
        return [self._dict(r) for r in rows]

    def latest(self) -> Dict[str, Dict[str, Any]]:
        """Each channel's (and conversation's) latest message."""
        with self.lock:
            rows = self.db.execute("SELECT id, channel, author, kind, agent, text, at, note FROM messages WHERE id IN "
                                   "(SELECT MAX(id) FROM messages GROUP BY channel)").fetchall()
        return {r[1]: self._dict(r) for r in rows}

    def changed(self, after: int) -> List[str]:
        """The channels with a message after `after`; and the newest id is `top()`."""
        with self.lock:
            return [r[0] for r in self.db.execute("SELECT DISTINCT channel FROM messages WHERE id > ?", (after,))]

    def author_in(self, channel: str) -> Optional[str]:
        """The name the agent of a direct conversation last wrote under (None: it hasn't written)."""
        with self.lock:
            got = self.db.execute("SELECT author FROM messages WHERE channel = ? AND kind = 'agent' ORDER BY id DESC "
                                  "LIMIT 1", (channel,)).fetchone()
        return got[0] if got else None

    def top(self) -> int:
        with self.lock:
            return int(self.db.execute("SELECT COALESCE(MAX(id), 0) FROM messages").fetchone()[0])

    def _one(self, mid: int) -> Dict[str, Any]:
        return self._dict(self.db.execute("SELECT id, channel, author, kind, agent, text, at, note FROM messages "
                                          "WHERE id = ?", (mid,)).fetchone())

    @staticmethod
    def _dict(r: Any) -> Dict[str, Any]:
        return dict(zip(("id", "channel", "author", "kind", "agent", "text", "at", "note"), r))


# -- Lighthouse

class Link:
    """Its connection to Lighthouse, as an app Lighthouse did not start: its tools, its group's agents (read every few
    seconds), and a message sent to one of them. Not connected: none of its agents can be reached, said so."""

    def __init__(self, store: Store, group: Optional[str], port: int):
        from lighthouse_app import connect
        self.store = store
        self.agents: List[Dict[str, Any]] = []
        self.group = ""
        self.g = connect(manifest=HERE, group=group, window={"url": f"http://127.0.0.1:{port}/"})
        self._tools()
        threading.Thread(target=self.g.run, daemon=True, name="lighthouse").start()
        threading.Thread(target=self._follow, daemon=True, name="agents").start()

    @property
    def connected(self) -> bool:
        return bool(self.g.connected)

    def here(self) -> Any:
        """Its instance's object (the calls of its group): None while it has none."""
        got = self.g.instances.list()
        return self.g.at(got[0]) if got else None

    def _follow(self) -> None:
        while True:
            try:
                here = self.here() if self.connected else None
                if here is not None:
                    self.group = str(here.instance.gatherer or "")
                    self.agents = [{"channel": a.get("channel"), "name": a.get("name") or "an agent",
                                    "status": a.get("status")} for a in here.agents.list(all=True)]
                else:
                    self.agents = []
            except Exception as exc:        # (Lighthouse gone meanwhile: read again next time)
                print(f"messenger: the group's agents not read: {exc}", file=sys.stderr, flush=True)
            time.sleep(AGENTS_EVERY if self.group else FIRST_EVERY)

    def named(self, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Each agent's message under the name its agent has now (Lighthouse names an agent after its first message);
        one whose agent is gone, under the name it wrote with."""
        names = {a["channel"]: a["name"] for a in self.agents}
        return [{**m, "author": names.get(m["agent"], m["author"])} if m["kind"] == "agent" else m for m in messages]

    def name_of(self, channel: Optional[str]) -> str:
        for a in self.agents:
            if a["channel"] == channel:
                return a["name"]
        return "an agent"

    def tell(self, channel: str, text: str) -> Optional[str]:
        """`text` sent to the agent of `channel`, as the user -> why it wasn't (None: sent)."""
        if not self.connected:
            return "not sent: Lighthouse isn't running"
        try:
            here = self.here()
            if here is None:
                return "not sent: no Messenger in Lighthouse yet"
            here.agents.send(channel, text)
            return None
        except Exception as exc:
            return f"not sent: {exc}"

    def _tools(self) -> None:
        from lighthouse_app import Invalid
        store, g = self.store, self.g

        def channel_of(args: Dict[str, Any], caller: Any) -> str:
            name = str(args.get("channel") or "").strip().lstrip("#").lower()
            if not name or name in ("direct", "dm", "me"):
                if not caller.agent:
                    raise Invalid("no channel named, and no agent calling: name a channel")
                return DM + caller.agent
            if name not in store.channels():
                raise Invalid(f"#{name}: no such channel (these are: {', '.join('#' + c for c in store.channels())})")
            return name

        def shown(channel: str, caller: Any) -> str:
            return "your direct conversation with the user" if channel.startswith(DM) else f"#{channel}"

        @g.tools.handle("channels")
        def channels(here: Any, args: Dict[str, Any], caller: Any) -> str:
            latest = store.latest()
            lines = []
            for c in store.channels() + ([DM + caller.agent] if caller.agent else []):
                m = latest.get(c)
                last = f"{m['author']}: {m['text'][:80]}" if m else "(no messages yet)"
                lines.append(f"{shown(c, caller)} -- {last}")
            return "\n".join(lines)

        @g.tools.handle("read")
        def read(here: Any, args: Dict[str, Any], caller: Any) -> str:
            channel = channel_of(args, caller)
            limit = max(1, min(int(args.get("limit") or 30), 200))
            got = self.named(store.messages(channel, limit=limit))
            if not got:
                return f"{shown(channel, caller)}: no messages yet"
            stamp = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))  # noqa: E731
            return "\n".join(f"[{stamp(m['at'])}] {m['author']}: {m['text']}" for m in got)

        @g.tools.handle("send")
        def send(here: Any, args: Dict[str, Any], caller: Any) -> str:
            text = str(args.get("text") or "").strip()
            if not text:
                raise Invalid("no text")
            channel = channel_of(args, caller)
            if not any(a["channel"] == caller.agent for a in self.agents) and here is not None:
                self.agents = [{"channel": a.get("channel"), "name": a.get("name") or "an agent",
                                "status": a.get("status")} for a in here.agents.list(all=True)]
            store.post(channel, self.name_of(caller.agent), "agent", text, agent=caller.agent)
            return f"Posted in {shown(channel, caller)}."


# -- its page

class Page(BaseHTTPRequestHandler):
    """Its own page and its API, on 127.0.0.1 alone: GET /api/state; POST /api/send, /api/channels -- a write only
    from its own page (its Origin), so no other site can post, or reach your agents through it."""

    app: "App"

    def log_message(self, *args: Any) -> None:
        pass

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, value: Any, status: int = 200) -> None:
        self._send(status, json.dumps(value).encode(), "application/json")

    def _ours(self) -> bool:
        return (self.headers.get("Host") or "") in self.app.hosts

    def do_GET(self) -> None:
        if not self._ours():
            return self._send(403, b"not this host", "text/plain")
        url = urlsplit(self.path)
        if url.path == "/api/state":
            q = parse_qs(url.query)
            return self._json(self.app.state(q.get("channel", ["general"])[0], int(q.get("after", ["0"])[0] or 0)))
        name = "index.html" if url.path in ("", "/") else url.path.lstrip("/")
        path = os.path.realpath(os.path.join(UI, name))
        if not path.startswith(os.path.realpath(UI) + os.sep) or not os.path.isfile(path):
            return self._send(404, b"not found", "text/plain")
        with open(path, "rb") as fh:
            self._send(200, fh.read(), TYPES.get(os.path.splitext(path)[1], "application/octet-stream"))

    def do_POST(self) -> None:
        origin = self.headers.get("Origin")
        if not self._ours() or (origin is not None and origin not in self.app.origins):
            return self._send(403, b"only Messenger's own page may do that", "text/plain")
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return self._json({"error": "not JSON"}, 400)
        try:
            if self.path == "/api/send":
                return self._json(self.app.send(str(body.get("channel") or ""), str(body.get("text") or "")))
            if self.path == "/api/channels":
                return self._json(self.app.make(str(body.get("name") or "")))
        except ValueError as exc:
            return self._json({"error": str(exc)}, 400)
        self._send(404, b"not found", "text/plain")


class App:
    def __init__(self, store: Store, link: Optional[Link], port: int):
        self.store, self.link, self.port = store, link, port
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.origins = {f"http://{h}" for h in self.hosts}

    def state(self, channel: str, after: int) -> Dict[str, Any]:
        link = self.link
        agents = list(link.agents) if link else []
        latest = self.store.latest()
        return {
            "lighthouse": {"connected": bool(link and link.connected), "group": link.group if link else "",
                        "available": link is not None},
            "channels": [{"name": c, "latest": latest.get(c)} for c in self.store.channels()],
            "agents": [{**a, "latest": latest.get(DM + str(a["channel"]))} for a in agents] + [  # (and those gone)
                {"channel": c[len(DM):], "name": self.store.author_in(c) or "an agent", "status": None, "gone": True,
                 "latest": m}
                for c, m in latest.items() if c.startswith(DM) and c[len(DM):] not in {a["channel"] for a in agents}],
            "messages": link.named(self.store.messages(channel, after)) if link else self.store.messages(channel, after),
            "top": self.store.top(),
        }

    def send(self, channel: str, text: str) -> Dict[str, Any]:
        text = text.strip()
        if not text:
            raise ValueError("no text")
        if not channel.startswith(DM) and channel not in self.store.channels():
            raise ValueError(f"#{channel}: no such channel")
        m = self.store.post(channel, "You", "user", text)
        told = []
        link = self.link
        if channel.startswith(DM):
            told = [(channel[len(DM):], f"(Messenger · direct) {text}\n\n(The user wrote this to you in Messenger. "
                                         "Answer there: messenger_send with no channel.)")]
        elif link:
            low = text.lower()
            for a in sorted(link.agents, key=lambda a: -len(a["name"])):
                if f"@{a['name'].lower()}" in low:
                    told.append((a["channel"], f"(Messenger · #{channel}) {text}\n\n(The user mentioned you in "
                                               f"Messenger's #{channel}. messenger_read(channel=\"{channel}\") gives "
                                               f"its latest messages; answer there: messenger_send(channel="
                                               f"\"{channel}\").)"))
        notes = []
        for agent, said in told:
            why = link.tell(agent, said) if link else "not sent: not connected to Lighthouse"
            notes.append(why or f"sent to {link.name_of(agent) if link else 'the agent'}")
        if notes:
            self.store.noted(m["id"], " · ".join(notes))
            m["note"] = " · ".join(notes)
        return {"message": m}

    def make(self, name: str) -> Dict[str, Any]:
        name = name.strip().lstrip("#").lower().replace(" ", "-")
        if not CHANNEL_NAME.match(name):
            raise ValueError("a channel's name: lowercase letters, digits and dashes")
        self.store.make(name)
        return {"name": name}


def main() -> int:
    ap = argparse.ArgumentParser(description="Messenger: a simple messaging app, connected to Lighthouse")
    ap.add_argument("--port", type=int, default=int(os.environ.get("MESSENGER_PORT") or PORT))
    ap.add_argument("--group", default=None, help="the Lighthouse group its agents are in (else LIGHTHOUSE_GROUP, else "
                                                  "Lighthouse's default)")
    ap.add_argument("--data", default=os.environ.get("MESSENGER_DATA") or os.path.join(HERE, "data"))
    ap.add_argument("--no-lighthouse", action="store_true", help="run on its own, never connecting")
    a = ap.parse_args()
    store = Store(os.path.join(a.data, "messages.db"))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", a.port), Page)
    except OSError as exc:                  # (its port taken: another, said below)
        print(f"messenger: port {a.port} not free ({exc.strerror}): another chosen", file=sys.stderr, flush=True)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    port = server.server_address[1]
    link = None
    if not a.no_lighthouse:
        try:
            link = Link(store, a.group, port)
        except Exception as exc:            # (no app library, or its manifest refused: on its own then)
            print(f"messenger: not connecting to Lighthouse: {exc}", file=sys.stderr, flush=True)
    Page.app = App(store, link, port)
    print(f"Messenger: http://127.0.0.1:{port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if link:
            link.g.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
