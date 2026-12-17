"""The client for asyncio's callers (a hook server's, under aiohttp): client.py's Client, its calls awaited. It answers
no calls back (client.py's does). Standard library only.

    AsyncClient(path, ...)           connected on its first call (or `await connect()`), again once its connection has
                                     ended
    await client.call(op, args, key=, lane=, timeout=)   its answer's value, or an AsyncFeed; raises as client.py's
    client.feed(op, args, ...)       an AsyncFeed: `async for item in feed`; `await feed.close()` cancels it
    await client.tell(op, args, ...) / await client.ping() / await client.close()
"""

import asyncio
import itertools
from typing import Any, AsyncIterator, Dict, Mapping, Optional, Type, Union, cast

from . import frames
from .client import CALL_WAIT, CONNECT_WAIT, hello_of
from .errors import KINDS, Error, Invalid, Lost, TimedOut, raised
from .frames import Header
from .interface import Interface



class AsyncFeed:
    """A feed's items as they come (module doc)."""

    def __init__(self, client: "AsyncClient", number: int, messages: "asyncio.Queue[tuple[Header, bytes]]",
                 first: Optional["asyncio.Future[Any]"] = None):
        self._client, self._number, self._messages, self._first = client, number, messages, first
        self.done = False

    def __aiter__(self) -> "AsyncFeed":
        return self

    async def __anext__(self) -> Any:
        if self.done:
            raise StopAsyncIteration
        header, body = await self._messages.get()
        if header.get("item"):
            return frames.loads(body)
        self.done = True
        self._client.forget(self._number)
        if "error" in header:
            raise self._client.raised(header)
        raise StopAsyncIteration

    async def close(self) -> None:
        if not self.done:
            self.done = True
            await self._client.cancel(self._number)


class AsyncClient:
    """A connection to a server, for asyncio (module doc)."""

    def __init__(self, path: str, *, interface: Union[None, str, Interface] = None, version: Optional[str] = None,
                 caller: Optional[str] = None, hello: Optional[Mapping[str, Any]] = None,
                 timeout: Optional[float] = CALL_WAIT, connect_wait: float = CONNECT_WAIT,
                 errors: Optional[Mapping[str, Type[Error]]] = None, body_limit: int = frames.BODY_LIMIT):
        self.path, self.timeout, self.connect_wait, self.body_limit = path, timeout, connect_wait, body_limit
        self.said = hello_of(interface, version, caller, hello)
        self.kinds: Dict[str, Type[Error]] = {**KINDS, **(errors or {})}
        self.server: Dict[str, Any] = {}
        self._ids = itertools.count(1)
        self._waiting: Dict[int, "asyncio.Queue[tuple[Header, bytes]]"] = {}
        self._writer: Optional[asyncio.StreamWriter] = None
        self._reading: Optional["asyncio.Task[None]"] = None
        self._connecting: Optional["asyncio.Future[None]"] = None
        self.why = ""

    def raised(self, header: Header) -> Error:
        return raised(header, self.kinds)

    @property
    def connected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    async def connect(self) -> None:
        if self.connected:
            return
        if self._connecting is not None:
            return await asyncio.shield(self._connecting)
        loop = asyncio.get_running_loop()
        self._connecting = loop.create_future()
        try:
            await self._connect()
            self._connecting.set_result(None)
        except BaseException as exc:
            self._connecting.set_exception(exc)
            self._connecting.exception()                    # (retrieved: no warning where none waits on it)
            raise
        finally:
            self._connecting = None

    async def _connect(self) -> None:
        loop = asyncio.get_running_loop()
        end = loop.time() + self.connect_wait
        while True:
            try:
                reader, writer = await asyncio.open_unix_connection(self.path, limit=frames.BUFFER)
                break
            except OSError as exc:
                if loop.time() >= end:
                    raise Lost(f"nothing answers at {self.path}: {exc}") from None
                await asyncio.sleep(0.02)
        sock = writer.get_extra_info("socket")
        if sock is not None:
            frames.tune(sock)
        self._writer = writer
        self._reading = asyncio.ensure_future(self._read(reader, writer))
        number, messages = self._register()
        self._write(writer, {"id": number, "op": "hello"}, frames.dumps(self.said))
        try:
            header, body = await asyncio.wait_for(messages.get(), max(self.connect_wait, 5.0))
        except asyncio.TimeoutError:
            self._lost(writer, "no answer to its hello")
            raise Lost(f"no answer to the hello at {self.path}") from None
        finally:
            self.forget(number)
        if "error" in header:
            self._lost(writer, "refused")
            raise self.raised(header)
        self.server = cast(Dict[str, Any], frames.loads(body) or {})

    def _register(self) -> "tuple[int, asyncio.Queue[tuple[Header, bytes]]]":
        number = next(self._ids)
        messages: "asyncio.Queue[tuple[Header, bytes]]" = asyncio.Queue()
        self._waiting[number] = messages
        return number, messages

    def forget(self, number: int) -> None:
        self._waiting.pop(number, None)

    def _write(self, writer: asyncio.StreamWriter, header: Header, body: bytes = b"") -> None:
        if writer.is_closing():
            raise Lost(self.why or "the connection has ended")
        writer.write(frames.head(header, body))             # (two writes, no await between: one frame, whole)
        if body:
            writer.write(body)

    async def _read(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        why = "the server closed the connection"
        try:
            while True:
                try:
                    got = await frames.read_async(reader, self.body_limit)
                except frames.TooLarge as exc:
                    got = ({"id": exc.header.get("id"), "error": Invalid.kind, "message": str(exc)}, b"")
                if got is None:
                    break
                header, body = got
                if "op" in header:
                    if not header.get("tell"):
                        self._write(writer, {"id": header.get("id"), "error": "refused",
                                             "message": "this client answers no requests"})
                    continue
                messages = self._waiting.get(header.get("id"))     # type: ignore[arg-type]
                if messages is not None:
                    messages.put_nowait((header, body))
        except (OSError, EOFError, frames.FrameError, Lost) as exc:
            why = f"the connection broke: {exc}"
        except asyncio.CancelledError:
            why = "closed by its client"
        finally:
            self._lost(writer, why)

    def _lost(self, writer: asyncio.StreamWriter, why: str) -> None:
        if self._writer is writer:
            self._writer = None
            self.why = why
            waiting, self._waiting = self._waiting, {}
            for number, messages in waiting.items():
                messages.put_nowait(({"id": number, "error": Lost.kind, "message": why}, b""))
        try:
            writer.close()
        except (OSError, RuntimeError):
            pass

    async def cancel(self, number: int) -> None:
        self.forget(number)
        writer = self._writer
        if writer is not None and not writer.is_closing():
            self._write(writer, {"cancel": number})

    async def call(self, op: str, args: Optional[Mapping[str, Any]] = None, *, key: Optional[str] = None,
                   lane: Optional[str] = None, timeout: Optional[float] = None) -> Any:
        body = frames.dumps(args) if args else b""
        await self.connect()
        writer = self._writer
        if writer is None:
            raise Lost(self.why or "the connection has ended")
        number, messages = self._register()
        header: Header = {"id": number, "op": op}
        if key is not None:
            header["key"] = key
        if lane is not None:
            header["lane"] = lane
        try:
            self._write(writer, header, body)
            await writer.drain()
        except (OSError, Lost) as exc:
            self.forget(number)
            raise Lost(f"{op}: the connection broke: {exc}") from None
        wait = self.timeout if timeout is None else timeout
        try:
            answer, got = await asyncio.wait_for(messages.get(), wait)
        except asyncio.TimeoutError:
            await self.cancel(number)
            raise TimedOut(f"{op}: no answer in {wait:g} s") from None
        except asyncio.CancelledError:
            await self.cancel(number)
            raise
        if answer.get("feed"):
            return AsyncFeed(self, number, messages)
        self.forget(number)
        if "error" in answer:
            raise self.raised(answer)
        return frames.loads(got)

    async def feed(self, op: str, args: Optional[Mapping[str, Any]] = None, *, key: Optional[str] = None,
                   lane: Optional[str] = None, timeout: Optional[float] = None) -> AsyncFeed:
        got = await self.call(op, args, key=key, lane=lane, timeout=timeout)
        if not isinstance(got, AsyncFeed):
            raise Invalid(f"{op} answered no feed")
        return got

    async def tell(self, op: str, args: Optional[Mapping[str, Any]] = None, *, key: Optional[str] = None,
                   lane: Optional[str] = None) -> None:
        body = frames.dumps(args) if args else b""
        await self.connect()
        writer = self._writer
        if writer is None:
            raise Lost(self.why or "the connection has ended")
        header: Header = {"id": next(self._ids), "op": op, "tell": True}
        if key is not None:
            header["key"] = key
        if lane is not None:
            header["lane"] = lane
        self._write(writer, header, body)
        await writer.drain()

    async def ping(self, timeout: Optional[float] = None) -> Dict[str, Any]:
        return cast(Dict[str, Any], await self.call("ping", timeout=timeout))

    async def close(self) -> None:
        writer, reading = self._writer, self._reading
        if writer is not None:
            self._lost(writer, "closed by its client")
        if reading is not None and not reading.done():
            reading.cancel()
            try:
                await reading
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    async def __aenter__(self) -> "AsyncClient":
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()


async def items(feed: AsyncFeed) -> AsyncIterator[Any]:
    """A feed's items, the feed closed after."""
    try:
        async for item in feed:
            yield item
    finally:
        await feed.close()
