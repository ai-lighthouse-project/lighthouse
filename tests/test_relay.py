"""lighthouse/cli/relay.py (`lighthouse relay`, github issue 1) against a page's port of the test's own, as a Lighthouse on
another machine answers it (lighthouse/platform/src/connections/http/relay_tunnel.ts; its own tests: the platform's
http.test.ts): each app's port listened on here and every connection passed through the page's port to it; an app
whose port is taken here moved there to another, or (--no-move) said and left; a port this very Lighthouse has here
left alone; an app installed there listened on, one gone closed; the page's own port there listened on here too where
this machine reaches the page at another; a page's port that does not answer, said."""

import asyncio
import json
import socket
import threading
import unittest
import urllib.error
import urllib.request
from typing import Dict, List, Optional

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.cli import relay


#: the far Lighthouse's word (its WHOSE)
WORD = "0123456789abcdef01234567"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def _head(reader: asyncio.StreamReader) -> tuple:
    head = (await reader.readuntil(b"\r\n\r\n")).decode()
    line, *rest = head.split("\r\n")
    headers = dict((k.strip().lower(), v.strip()) for k, v in (h.split(":", 1) for h in rest if ":" in h))
    return line.split(" "), headers


def _answer(status: str, body: bytes, kind: str = "application/json", more: str = "") -> bytes:
    return (f"HTTP/1.1 {status}\r\ncontent-type: {kind}\r\ncontent-length: {len(body)}\r\nconnection: close\r\n"
            f"{more}\r\n").encode() + body


class Far:
    """A Lighthouse's page port as the relay meets it: its relay routes, and its tunnels -- each listed app answered by
    a server of the test's own at another port ("there"), its listed port one this machine has free."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self.listed: Dict[str, int] = {}  # each app's port as listed there
        self.there: Dict[int, int] = {}  # a listed port -> the port its answers come from here
        self.page_said: Optional[int] = None  # (the page's port there, where not its own)
        self.moves: List[dict] = []
        self.servers: List[asyncio.AbstractServer] = []

    async def start(self) -> None:
        s = await asyncio.start_server(held(self._page), "127.0.0.1", 0)
        self.servers.append(s)
        self.port = s.sockets[0].getsockname()[1]

    async def app(self, name: str, port: Optional[int] = None) -> int:
        """App `name` listed at `port` (a free one by default), its answers (its name) from a server of its own."""
        async def answer(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
            await _head(r)
            w.write(_answer("200 OK", name.encode(), "text/plain"))
            await w.drain()
            w.close()
        s = await asyncio.start_server(held(answer), "127.0.0.1", 0)
        self.servers.append(s)
        port = port or free_port()
        self.listed[name] = port
        self.there[port] = s.sockets[0].getsockname()[1]
        return port

    async def _page(self, r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        (method, target, _), headers = await _head(r)
        if target == relay.PORTS:
            apps = [{"app": a, "port": p} for a, p in sorted(self.listed.items())]
            listed = {"page": self.page_said or self.port, "lighthouse": WORD, "apps": apps}
            w.write(_answer("200 OK", json.dumps(listed).encode()))
        elif target == relay.MOVE and method == "POST":
            asked = json.loads(await r.readexactly(int(headers["content-length"])))
            self.moves.append(asked)
            name = next((a for a, p in self.listed.items() if p == asked["port"]), None)
            if name is None:
                w.write(_answer("404 Not Found", b'{"error": "no app"}'))
            else:
                now = free_port()
                self.there[now] = self.there.pop(asked["port"])
                self.listed[name] = now
                w.write(_answer("200 OK", json.dumps({"port": now}).encode()))
        elif target.startswith(relay.TUNNEL + "?port=") and headers.get("upgrade") == relay.UPGRADE:
            port = int(target.split("=", 1)[1])
            to = self.port if port == self.page_said else self.there.get(port)
            if to is None:
                w.write(_answer("403 Forbidden", b""))
            else:
                far_r, far_w = await asyncio.open_connection("127.0.0.1", to)
                w.write(f"HTTP/1.1 101 Switching Protocols\r\nupgrade: {relay.UPGRADE}\r\n\r\n".encode())
                await asyncio.gather(relay._pipe(r, far_w), relay._pipe(far_r, w))
                return
        else:
            w.write(_answer("404 Not Found", b""))
        await w.drain()
        w.close()


_HELD: set = set()


def held(handle):
    """A server's connection handler whose task is held till it ends (as relay.py's are: before Python 3.12 nothing
    else holds it)."""
    def take(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        task = asyncio.ensure_future(handle(r, w))
        _HELD.add(task)
        task.add_done_callback(_HELD.discard)
    return take


def get(port: int, path: str = "/") -> str:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as r:
        return r.read().decode()


class RelayTest(unittest.TestCase):
    def setUp(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.far = Far(self.loop)
        self.on(self.far.start())
        self.relays: List[relay.Relay] = []
        self.held: List[socket.socket] = []

    def tearDown(self) -> None:
        for r in self.relays:
            self.loop.call_soon_threadsafe(r.close)
        for s in self.far.servers:
            self.loop.call_soon_threadsafe(s.close)
        for h in self.held:
            h.close()

        async def drained() -> None:  # (each tunnel still open ended, not left pending as the loop closes)
            tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        self.on(drained())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)
        self.loop.close()

    def on(self, coro):  # (run on the loop's thread, its value here)
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(30)

    def relay(self, move: bool = True) -> relay.Relay:
        r = relay.Relay(f"http://localhost:{self.far.port}", move=move)
        self.relays.append(r)
        return r

    def hold(self, port: Optional[int] = None) -> int:
        """A port of this machine's taken (listened on, never answering)."""
        s = socket.socket()
        s.bind(("127.0.0.1", port or 0))
        s.listen(8)
        self.held.append(s)
        return s.getsockname()[1]

    def test_each_apps_port_passed_through_the_pages(self) -> None:
        one, two = self.on(self.far.app("one")), self.on(self.far.app("two"))
        r = self.relay()
        self.assertEqual(self.on(r.sync()), [])  # (the first read's apps summed up by run(), not each said)
        self.assertEqual(get(one), "one")
        self.assertEqual(get(two), "two")
        self.assertEqual(get(one), "one")  # (each connection its own tunnel)

    def test_a_port_taken_here_moved_there(self) -> None:
        taken = self.hold()
        self.on(self.far.app("three", taken))
        said = self.on(self.relay().sync())
        now = self.far.listed["three"]
        self.assertNotEqual(now, taken)
        self.assertEqual(self.far.moves, [{"port": taken, "avoid": [taken]}])
        self.assertEqual(said, [f"three: port {taken} taken here, so moved there to port {now}"])
        self.assertEqual(get(now), "three")

    def test_no_move_says_so_and_leaves_it(self) -> None:
        taken = self.hold()
        self.on(self.far.app("three", taken))
        said = self.on(self.relay(move=False).sync())
        self.assertEqual(said, [f"three: port {taken} is taken here: its panel won't load (--no-move)"])
        self.assertEqual((self.far.listed["three"], self.far.moves), (taken, []))

    def says(self, word: str) -> int:
        """A port here that answers WHOSE with `word`, as a Lighthouse's app origin does."""
        async def whose(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
            (_, target, _), _ = await _head(r)
            body = json.dumps({"lighthouse": word}).encode() if target == relay.WHOSE else b"{}"
            w.write(_answer("200 OK", body))
            await w.drain()
            w.close()
        here = self.on(asyncio.start_server(held(whose), "127.0.0.1", 0))
        self.far.servers.append(here)
        return here.sockets[0].getsockname()[1]

    def test_this_very_lighthouses_port_left_alone(self) -> None:
        port = self.says(WORD)
        self.on(self.far.app("pane", port))
        said = self.on(self.relay().sync())
        self.assertEqual(said, [f"pane: port {port} is already this Lighthouse's here: nothing to relay"])
        self.assertEqual(self.far.moves, [])

    def test_another_lighthouses_port_here_moved_from(self) -> None:
        port = self.says("another Lighthouse's word")
        self.on(self.far.app("pane", port))
        said = self.on(self.relay().sync())
        now = self.far.listed["pane"]
        self.assertEqual(said, [f"pane: port {port} taken here, so moved there to port {now}"])
        self.assertEqual(get(now), "pane")

    def test_an_app_installed_there_listened_on_one_gone_closed(self) -> None:
        one = self.on(self.far.app("one"))
        r = self.relay()
        self.on(r.sync())
        r.started = True
        four = self.on(self.far.app("four"))
        self.assertEqual(self.on(r.sync()), [f"four: port {four}"])
        self.assertEqual(get(four), "four")
        del self.far.listed["one"]
        self.assertEqual(self.on(r.sync()), [f"one: port {one} closed"])
        with self.assertRaises(urllib.error.URLError):
            get(one)

    def test_the_pages_port_there_listened_on_where_this_machine_reaches_it_at_another(self) -> None:
        self.on(self.far.app("one"))
        self.far.page_said = free_port()
        said = self.on(self.relay().sync())
        self.assertEqual(said, [f"the page also at http://localhost:{self.far.page_said} (its port there): open it "
                                "there"])
        self.assertIn('"app": "one"', get(self.far.page_said, relay.PORTS))

    def test_a_page_port_not_answering_said(self) -> None:
        r = relay.Relay(f"http://localhost:{free_port()}")
        with self.assertRaisesRegex(relay.Unreachable, "does not answer .*: is its port forwarded here"):
            self.on(r.sync())

    def test_its_page_address_checked(self) -> None:
        with self.assertRaises(ValueError):
            relay.Relay("https://localhost:4700")
        self.assertEqual(relay.Relay("localhost:4701").page, "http://localhost:4701")


if __name__ == "__main__":
    unittest.main()
