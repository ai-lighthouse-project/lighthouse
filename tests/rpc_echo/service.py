"""The echo interface's server (echo.json): served in a test's own process (tests/test_rpc.py), and run as a service or
a pool's worker under a supervisor (tests/test_services.py: `python -P -m rpc_echo.service --home H --socket S`, the
tests' folder on PYTHONPATH)."""

import os
import sys
import threading
import time
from typing import Any, Iterator, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lighthouse.utils import rpc  # noqa: E402
from rpc_echo.echo_client import Busy, Handlers, Name, Seen, Shape, Stopped  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
INTERFACE = rpc.Interface.load(os.path.join(HERE, "echo.json"))


class Echo:
    """echo's handlers (echo_client.Handlers)."""

    def __init__(self, worker: Optional[int] = None):
        self.worker = worker
        self.lock = threading.Lock()
        self.log: List[Seen] = []
        self.kept: List[str] = []
        self.waited: List[Stopped] = []

    def _seen(self, key: Optional[str], lane: Optional[str], n: int, started: float) -> Seen:
        return {"pid": os.getpid(), "worker": self.worker, "key": key, "lane": lane, "n": n, "started": started,
                "ended": time.time()}

    def add(self, a: int, b: int = 0) -> int:
        return a + b

    def echo(self, data: Any, key: Optional[str] = None, lane: Optional[str] = None) -> Any:
        return data

    def record(self, key: str, n: int, lane: Optional[str] = None, hold: float = 0) -> Seen:
        started = time.time()
        if hold:
            time.sleep(hold)
        seen = self._seen(key, lane, n, started)
        with self.lock:
            self.log.append(seen)
        return seen

    def seen(self) -> List[Seen]:
        with self.lock:
            return list(self.log)

    def count(self, n: int, every: float = 0) -> Iterator[int]:
        for i in range(n):
            if every:
                time.sleep(every)
            yield i

    def wait(self, seconds: float, key: Optional[str] = None) -> Stopped:
        request = rpc.current()
        assert request is not None
        end = time.time() + seconds
        while time.time() < end and not request.stopped():
            time.sleep(0.01)
        got: Stopped = {"stopped": request.stopped(), "why": request.why, "pid": os.getpid(), "worker": self.worker}
        with self.lock:
            self.waited.append(got)
        return got

    def waits(self) -> List[Stopped]:
        with self.lock:
            return list(self.waited)

    def note(self, text: str) -> None:
        with self.lock:
            self.kept.append(text)

    def notes(self) -> List[str]:
        with self.lock:
            return list(self.kept)

    def fail(self, kind: str) -> None:
        if kind == "busy":
            raise Busy("busy now", {"retry": 1})
        if kind == "not_found":
            raise rpc.NotFound("nothing there")
        raise RuntimeError("it broke")

    def shape(self, shape: Shape, name: Name = "it") -> Any:
        return [name, shape]

    def secret(self) -> str:
        return "the test's"

    def whoami(self, key: Optional[str] = None) -> Seen:
        return self._seen(key, None, 0, time.time())

    def ask_back(self, x: int) -> int:
        request = rpc.current()
        assert request is not None
        return int(request.ask("double", {"x": x}))


_: Handlers = Echo()          # (its methods are the interface's: pyright checks)


def main(argv: Optional[List[str]] = None) -> int:
    from lighthouse.core.services import process
    return process.main(INTERFACE, lambda started: Echo(started.worker), argv, name="echo")


if __name__ == "__main__":
    sys.exit(main())
