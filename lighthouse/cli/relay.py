"""`lighthouse relay [PAGE]`: a Lighthouse that runs on another machine, opened in this machine's browser with only
its page's port forwarded here (VS Code's port forwarding, `ssh -L 4200:127.0.0.1:4200 host`): github issue 1.

Each app's panel is on an origin of its own there, http://127.0.0.1:<its port> -- ports this machine does not have,
so every pane stays blank. The relay listens here on each of those ports and passes every connection it takes through
the page's port to that port there (lighthouse/platform/src/connections/http/relay_tunnel.ts): each app's origin the
one it has there, its panel, its backend's routes and its connection working as they do there.

    lighthouse relay [PAGE] [--every SECONDS] [--no-move]
        PAGE      where this machine reaches the page (http://localhost:4200 by default)
        --every   how often the apps are read again: an app installed there gets its port here (5 seconds)
        --no-move a port taken here is said, not moved: by default the app is moved there to another port -- its
                  panel's origin another from then on, what the browser kept for it with it -- one free there and here

Run here, where the browser is. Without Lighthouse installed here, the copy Lighthouse serves does the same:

    curl -s http://localhost:4200/relay.py | python3 - [PAGE] [options]

Nothing but Python 3.9's standard library: this file is that copy too. Stops with Ctrl-C.
"""

import argparse
import asyncio
import errno
import http.client
import json
import socket
import sys
import urllib.error
import urllib.request
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urlsplit

TUNNEL = "/_lighthouse/relay"
PORTS = "/_lighthouse/relay/ports"
MOVE = "/_lighthouse/relay/move"
#: whose an origin is (the platform's app_origins.ts): {lighthouse: its word}, on its page's origin and each app's
WHOSE = "/_lighthouse/whose"
UPGRADE = "lighthouse-relay"
HERE = "127.0.0.1"
#: how many times a taken port's app is moved before it is left unrelayed
MOVES = 5
#: the largest answer head a tunnel's request is answered with
HEAD_MOST = 16384


def say(line: str) -> None:
    print(f"lighthouse relay: {line}", file=sys.stderr, flush=True)


class Unreachable(Exception):
    """The page's port does not answer as a Lighthouse's."""


class Relay:
    """Each app's port listened on here, each connection passed through the page's port to the same port there."""

    def __init__(self, page: str, move: bool = True) -> None:
        u = urlsplit(page if "://" in page else f"http://{page}")
        if u.scheme != "http" or not u.hostname:
            raise ValueError(f"{page}: the page's address, as http://localhost:4200")
        self.page = f"http://{u.netloc}"
        self.host = u.hostname
        self.port = u.port or 80
        self.netloc = u.netloc
        self.move = move
        self.listening: Dict[int, asyncio.AbstractServer] = {}
        self.names: Dict[int, str] = {}
        self.unrelayed: Set[int] = set()  # (ports said once: taken here, not moved)
        self.there_page = 0  # the page's port there
        self.word = ""  # its platform's word there (WHOSE): a port here saying it is that very Lighthouse's
        self.started = False  # (the first read's apps summed up, not each said)
        self.passing: Set["asyncio.Task[None]"] = set()  # (each connection's: held, see _listen)

    # -- the page's routes

    def _read(self, path: str, body: Optional[dict] = None) -> dict:
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.page + path, data=data, method="GET" if data is None else "POST")
        if data is not None:
            req.add_header("content-type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and path == PORTS:
                raise Unreachable(f"{self.page} answers, but no relay there: is its Lighthouse an older one?") from exc
            try:
                said = json.loads(exc.read().decode()).get("error")
            except Exception:  # noqa: BLE001 - its own words, where it said any
                said = None
            raise Unreachable(f"{self.page}{path}: {exc.code} {said or exc.reason}") from exc
        except (OSError, ValueError) as exc:
            raise Unreachable(f"{self.page} does not answer ({exc}): is its port forwarded here?") from exc

    async def ports(self) -> Tuple[int, List[Tuple[str, int]]]:
        got = await asyncio.to_thread(self._read, PORTS)
        self.word = str(got.get("lighthouse") or "")
        return int(got["page"]), [(str(a["app"]), int(a["port"])) for a in got["apps"]]

    # -- a connection here, passed there

    async def _pass(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, port: int) -> None:
        try:
            far_r, far_w = await asyncio.open_connection(self.host, self.port)
        except OSError:
            writer.close()
            return
        try:
            far_w.write(f"GET {TUNNEL}?port={port} HTTP/1.1\r\nhost: {self.netloc}\r\nconnection: upgrade\r\n"
                        f"upgrade: {UPGRADE}\r\n\r\n".encode())
            head = await far_r.readuntil(b"\r\n\r\n")
            if len(head) > HEAD_MOST or not head.startswith(b"HTTP/1.1 101"):
                raise ConnectionError(head.split(b"\r\n", 1)[0].decode(errors="replace"))
        except (OSError, ConnectionError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as exc:
            say(f"port {port}: not passed there ({exc})")
            for w in (far_w, writer):
                w.close()
            return
        await asyncio.gather(_pipe(reader, far_w), _pipe(far_r, writer))

    async def _listen(self, port: int, there: int) -> None:
        """Port `port` listened on here, each connection passed to port `there` there -- its task held here till it
        ends: before Python 3.12 a server's connection's task is held by nothing but itself and its reader, so a
        collection of garbage mid-tunnel took it (and the connection hung)."""
        def take(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
            task = asyncio.ensure_future(self._pass(r, w, there))
            self.passing.add(task)
            task.add_done_callback(self.passing.discard)
        self.listening[port] = await asyncio.start_server(take, HERE, port)

    # -- the apps' ports

    async def sync(self) -> List[str]:
        """The apps' ports read again: each new one listened on here (its app moved there where it is taken here),
        each gone closed -> what changed, said."""
        page, apps = await self.ports()
        said: List[str] = []
        if page != self.there_page:
            self.there_page = page
            if page != self.port and page not in self.listening:
                # the page opened at the port it has there: the only page whose frames its apps' answers allow
                try:
                    await self._listen(page, page)
                    said.append(f"the page also at http://localhost:{page} (its port there): open it there")
                except OSError as exc:
                    said.append(f"port {page} is taken here ({exc.strerror}): the apps' panels load only in a page "
                                f"on port {page}, forward the page to that port here")
        now = dict((port, app) for app, port in apps)
        for port in [p for p in self.listening if p not in now and p != self.there_page]:
            self.listening.pop(port).close()
            said.append(f"{self.names.pop(port, port)}: port {port} closed")
        for port, app in sorted(now.items(), key=lambda pa: pa[1]):
            if port in self.listening or port in self.unrelayed:
                continue
            said.extend(await self._take(app, port))
        return said

    async def _take(self, app: str, port: int) -> List[str]:
        """App `app`'s port listened on here -- where something here has it (listening on it, on this address or on
        every one), its app moved there to another, free there and here, unless --no-move."""
        avoid: Set[int] = set()
        for _ in range(MOVES + 1):
            if not await asyncio.to_thread(_answers_here, port):
                try:
                    await self._listen(port, port)
                    self.names[port] = app
                    if avoid:
                        return [f"{app}: port {avoid_said(avoid)} taken here, so moved there to port {port}"]
                    return [f"{app}: port {port}"] if self.started else []
                except OSError as exc:
                    if exc.errno != errno.EADDRINUSE:
                        self.unrelayed.add(port)
                        return [f"{app}: port {port} not listened on here ({exc.strerror}): its panel won't load"]
            if self.word and await asyncio.to_thread(_says_here, port, self.word):
                self.unrelayed.add(port)
                return [f"{app}: port {port} is already this Lighthouse's here: nothing to relay"]
            if not self.move:
                self.unrelayed.add(port)
                return [f"{app}: port {port} is taken here: its panel won't load (--no-move)"]
            avoid.add(port)
            try:
                port = int((await asyncio.to_thread(self._read, MOVE, {"port": port, "avoid": sorted(avoid)}))["port"])
            except Unreachable as exc:
                self.unrelayed.add(port)
                return [f"{app}: port {port} is taken here and was not moved there ({exc})"]
        self.unrelayed.add(port)
        return [f"{app}: every port tried was taken here: its panel won't load"]

    def close(self) -> None:
        for server in self.listening.values():
            server.close()
        self.listening.clear()


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (OSError, asyncio.CancelledError):
        pass
    finally:
        try:
            writer.close()
        except OSError:
            pass


def avoid_said(ports: Set[int]) -> str:
    return ", ".join(str(p) for p in sorted(ports))


def _answers_here(port: int) -> bool:
    """Whether something here takes a connection on `port` (listening on 127.0.0.1, or on every address)."""
    try:
        with socket.create_connection((HERE, port), timeout=1):
            return True
    except OSError:
        return False


def _says_here(port: int, word: str) -> bool:
    """Whether `port` here says it is the Lighthouse whose word is `word` (its WHOSE): this machine is the one it runs
    on (its apps already reachable), not another program's port -- nor another Lighthouse's here, whose word is its
    own."""
    try:
        c = http.client.HTTPConnection(HERE, port, timeout=2)
        c.request("GET", WHOSE, headers={"host": f"{HERE}:{port}"})
        r = c.getresponse()
        said = r.read()
        c.close()
        return r.status == 200 and json.loads(said.decode()).get("lighthouse") == word
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        return False


async def run(relay: Relay, every: float) -> int:
    try:
        said = await relay.sync()
    except Unreachable as exc:
        say(str(exc))
        return 1
    relay.started = True
    for line in said:
        say(line)
    if not relay.listening:
        say("nothing relayed")
        return 1
    at = relay.there_page if relay.there_page in relay.listening else relay.port
    say(f"relaying {len(relay.names)} apps through {relay.page}: open http://localhost:{at} (Ctrl-C to stop)")
    down = False
    while True:
        await asyncio.sleep(every)
        try:
            for line in await relay.sync():
                say(line)
            if down:
                say(f"{relay.page} answers again")
            down = False
        except Unreachable as exc:
            if not down:
                say(f"{exc}; trying again every {every:g}s")
            down = True


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="lighthouse relay", description="A Lighthouse on another machine, opened here "
                                 "with only its page's port forwarded: each app's port listened on here and passed "
                                 "through the page's.")
    ap.add_argument("page", nargs="?", default="http://localhost:4200",
                    help="where this machine reaches the page (http://localhost:4200)")
    ap.add_argument("--every", type=float, default=5.0, help="seconds between reads of the apps (5)")
    ap.add_argument("--no-move", dest="move", action="store_false",
                    help="a port taken here said, its app not moved there to another")
    args = ap.parse_args(argv)
    try:
        relay = Relay(args.page, move=args.move)
    except ValueError as exc:
        say(str(exc))
        return 2
    try:
        return asyncio.run(run(relay, max(args.every, 0.5)))
    except KeyboardInterrupt:
        return 0
    finally:
        relay.close()


if __name__ == "__main__":
    sys.exit(main())
