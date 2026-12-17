"""echo 1.2's clients and types: GENERATED from tests/rpc_echo/echo.json by `python -m
lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is stale).

    Handlers         what a server of it implements (a Protocol): each op a method, its arguments by name
    Client           its ops over client.py's Client (`connect(path, **options)`); AsyncClient over aio.py's
                     (`aconnect(path, **options)`, connected on its first call)
    ERRORS           its own errors' classes, by kind (rpc's own are rpc's)
"""

from typing import Any, Dict, Iterator, List, Literal, Optional, Protocol, Tuple, Type, Union, cast

try:
    from typing_extensions import NotRequired, TypedDict
except ImportError:                                  # (the standard library's, where it is not there)
    from typing import NotRequired, TypedDict

from lighthouse.utils import rpc
from lighthouse.utils.rpc import aio

INTERFACE = "echo"
VERSION = "1.2"

#: A JSON number as it came, whole or not (json.dumps writes each as it is: 0 is not 0.0)
Number = Union[int, float]


#: a name
Name = str


#: a colour
Color = Literal["red", "green"]


class Circle(TypedDict):
    """a circle"""
    r: Number
    """its radius"""
    color: NotRequired[Optional[Color]]
    """its colour, if it has one"""
    tag: Literal["circle"]


class Square(TypedDict):
    """a square"""
    side: Number
    tag: Literal["square"]


class Seen(TypedDict):
    """a request as its server saw it"""
    pid: int
    """the process that answered it"""
    worker: Optional[int]
    """its pool's worker, if it is one"""
    key: Optional[str]
    lane: Optional[str]
    n: int
    """the asker's number of it"""
    started: Number
    """when it began (time.time())"""
    ended: Number
    """when it ended"""


class Stopped(TypedDict):
    """how a wait ended"""
    stopped: bool
    """whether its client hung up on it, or cancelled it"""
    why: str
    pid: int
    worker: Optional[int]


#: a circle or a square
Shape = Union[Circle, Square]


class Busy(rpc.Error):
    """an error of the interface's own"""
    kind = "busy"


ERRORS: Dict[str, Type[rpc.Error]] = {"busy": Busy}


class Handlers(Protocol):
    """What a server of echo implements: each op, its arguments by name."""

    def add(self, a: int, b: int = 0) -> int:
        """a + b"""
        ...

    def echo(self, data: Any, key: Optional[str] = None, lane: Optional[str] = None) -> Any:
        """what it is given, back"""
        ...

    def record(self, key: str, n: int, lane: Optional[str] = None, hold: float = 0) -> Seen:
        """the request recorded in the order it ran, after `hold` seconds"""
        ...

    def seen(self) -> List[Seen]:
        """what `record` recorded, in the order each ran"""
        ...

    def count(self, n: int, every: float = 0) -> Iterator[int]:
        """0 .. n-1, one every `every` seconds"""
        ...

    def wait(self, seconds: float, key: Optional[str] = None) -> Stopped:
        """until its client hangs up on it or cancels it, or `seconds` have passed"""
        ...

    def waits(self) -> List[Stopped]:
        """how each wait ended, in the order each did"""
        ...

    def note(self, text: str) -> None:
        """a note kept, answered by nothing"""
        ...

    def notes(self) -> List[str]:
        """the notes kept"""
        ...

    def fail(self, kind: str) -> None:
        """raises: its own error (busy), or another"""
        ...

    def shape(self, shape: Shape, name: Name = "it") -> Tuple[Name, Shape]:
        """the shape, back, its colour named"""
        ...

    def secret(self) -> str:
        """the test's alone"""
        ...

    def whoami(self, key: Optional[str] = None) -> Seen:
        """which process answers this key"""
        ...

    def ask_back(self, x: int) -> int:
        """the client asked back: its `double` of x"""
        ...


class Client:
    """echo's ops, typed, over rpc.Client."""

    def __init__(self, link: rpc.Client) -> None:
        self.rpc = link

    def add(self, a: int, b: int = 0, *, timeout: Optional[float] = None) -> int:
        """a + b"""
        return cast(int, self.rpc.call("add", {"a": a, "b": b}, timeout=timeout))

    def echo(self, data: Any, key: Optional[str] = None, lane: Optional[str] = None, *, timeout: Optional[float] = None
             ) -> Any:
        """what it is given, back"""
        return self.rpc.call("echo", {"data": data, "key": key, "lane": lane}, key=key, lane=lane, timeout=timeout)

    def record(self, key: str, n: int, lane: Optional[str] = None, hold: float = 0, *, timeout: Optional[float] = None
               ) -> Seen:
        """the request recorded in the order it ran, after `hold` seconds"""
        return cast(Seen, self.rpc.call("record", {"key": key, "n": n, "lane": lane, "hold": hold}, key=key, lane=lane,
                                                  timeout=timeout))

    def seen(self, *, timeout: Optional[float] = None) -> List[Seen]:
        """what `record` recorded, in the order each ran"""
        return cast(List[Seen], self.rpc.call("seen", {}, timeout=timeout))

    def count(self, n: int, every: float = 0, *, timeout: Optional[float] = None) -> rpc.Feed[int]:
        """0 .. n-1, one every `every` seconds"""
        return self.rpc.feed("count", {"n": n, "every": every}, timeout=timeout)

    def wait(self, seconds: float, key: Optional[str] = None, *, timeout: Optional[float] = None) -> Stopped:
        """until its client hangs up on it or cancels it, or `seconds` have passed"""
        return cast(Stopped, self.rpc.call("wait", {"seconds": seconds, "key": key}, key=key, timeout=timeout))

    def waits(self, *, timeout: Optional[float] = None) -> List[Stopped]:
        """how each wait ended, in the order each did"""
        return cast(List[Stopped], self.rpc.call("waits", {}, timeout=timeout))

    def note(self, text: str) -> None:
        """a note kept, answered by nothing"""
        self.rpc.tell("note", {"text": text})

    def notes(self, *, timeout: Optional[float] = None) -> List[str]:
        """the notes kept"""
        return cast(List[str], self.rpc.call("notes", {}, timeout=timeout))

    def fail(self, kind: str, *, timeout: Optional[float] = None) -> None:
        """raises: its own error (busy), or another"""
        self.rpc.call("fail", {"kind": kind}, timeout=timeout)

    def shape(self, shape: Shape, name: Name = "it", *, timeout: Optional[float] = None) -> Tuple[Name, Shape]:
        """the shape, back, its colour named"""
        return cast(Tuple[Name, Shape], self.rpc.call("shape", {"shape": shape, "name": name}, timeout=timeout))

    def secret(self, *, timeout: Optional[float] = None) -> str:
        """the test's alone"""
        return cast(str, self.rpc.call("secret", {}, timeout=timeout))

    def whoami(self, key: Optional[str] = None, *, timeout: Optional[float] = None) -> Seen:
        """which process answers this key"""
        return cast(Seen, self.rpc.call("whoami", {"key": key}, key=key, timeout=timeout))

    def ask_back(self, x: int, *, timeout: Optional[float] = None) -> int:
        """the client asked back: its `double` of x"""
        return cast(int, self.rpc.call("ask_back", {"x": x}, timeout=timeout))


class AsyncClient:
    """echo's ops, typed, over aio.AsyncClient (connected on its first call)."""

    def __init__(self, link: aio.AsyncClient) -> None:
        self.rpc = link

    async def add(self, a: int, b: int = 0, *, timeout: Optional[float] = None) -> int:
        """a + b"""
        return cast(int, await self.rpc.call("add", {"a": a, "b": b}, timeout=timeout))

    async def echo(self, data: Any, key: Optional[str] = None, lane: Optional[str] = None, *,
                   timeout: Optional[float] = None) -> Any:
        """what it is given, back"""
        return await self.rpc.call("echo", {"data": data, "key": key, "lane": lane}, key=key, lane=lane, timeout=timeout
                                           )

    async def record(self, key: str, n: int, lane: Optional[str] = None, hold: float = 0, *,
                     timeout: Optional[float] = None) -> Seen:
        """the request recorded in the order it ran, after `hold` seconds"""
        return cast(Seen, await self.rpc.call("record", {"key": key, "n": n, "lane": lane, "hold": hold}, key=key,
                                                        lane=lane, timeout=timeout))

    async def seen(self, *, timeout: Optional[float] = None) -> List[Seen]:
        """what `record` recorded, in the order each ran"""
        return cast(List[Seen], await self.rpc.call("seen", {}, timeout=timeout))

    async def count(self, n: int, every: float = 0, *, timeout: Optional[float] = None) -> aio.AsyncFeed:
        """0 .. n-1, one every `every` seconds"""
        return await self.rpc.feed("count", {"n": n, "every": every}, timeout=timeout)

    async def wait(self, seconds: float, key: Optional[str] = None, *, timeout: Optional[float] = None) -> Stopped:
        """until its client hangs up on it or cancels it, or `seconds` have passed"""
        return cast(Stopped, await self.rpc.call("wait", {"seconds": seconds, "key": key}, key=key, timeout=timeout))

    async def waits(self, *, timeout: Optional[float] = None) -> List[Stopped]:
        """how each wait ended, in the order each did"""
        return cast(List[Stopped], await self.rpc.call("waits", {}, timeout=timeout))

    async def note(self, text: str) -> None:
        """a note kept, answered by nothing"""
        await self.rpc.tell("note", {"text": text})

    async def notes(self, *, timeout: Optional[float] = None) -> List[str]:
        """the notes kept"""
        return cast(List[str], await self.rpc.call("notes", {}, timeout=timeout))

    async def fail(self, kind: str, *, timeout: Optional[float] = None) -> None:
        """raises: its own error (busy), or another"""
        await self.rpc.call("fail", {"kind": kind}, timeout=timeout)

    async def shape(self, shape: Shape, name: Name = "it", *, timeout: Optional[float] = None) -> Tuple[Name, Shape]:
        """the shape, back, its colour named"""
        return cast(Tuple[Name, Shape], await self.rpc.call("shape", {"shape": shape, "name": name}, timeout=timeout))

    async def secret(self, *, timeout: Optional[float] = None) -> str:
        """the test's alone"""
        return cast(str, await self.rpc.call("secret", {}, timeout=timeout))

    async def whoami(self, key: Optional[str] = None, *, timeout: Optional[float] = None) -> Seen:
        """which process answers this key"""
        return cast(Seen, await self.rpc.call("whoami", {"key": key}, key=key, timeout=timeout))

    async def ask_back(self, x: int, *, timeout: Optional[float] = None) -> int:
        """the client asked back: its `double` of x"""
        return cast(int, await self.rpc.call("ask_back", {"x": x}, timeout=timeout))


def connect(path: str, **options: Any) -> Client:
    """A Client of the echo server at `path`, connected (client.py's options)."""
    return Client(rpc.connect(path, interface=INTERFACE, version=VERSION, errors=ERRORS, **options))


def aconnect(path: str, **options: Any) -> AsyncClient:
    """An AsyncClient of the echo server at `path`, connected on its first call (aio.py's options)."""
    return AsyncClient(aio.AsyncClient(path, interface=INTERFACE, version=VERSION, errors=ERRORS, **options))
