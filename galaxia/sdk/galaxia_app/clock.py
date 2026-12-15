"""(DESIGN.md, step 28, C4) A connected app's own clock: its manifest's [[schedules]] run by its library, whether or not
it is connected to Lighthouse -- an app Lighthouse did not start keeps its own time, as the platform keeps a hosted app's
(apps/schedules.ts, whose rules these are; the platform runs no connected app's schedules).

- Looked at every TICK seconds of the clock on the wall (the first FIRST_WAIT after it starts), so a look after the
  computer wakes finds what came due meanwhile.
- A schedule seen for the first time runs at its next time, never at one before it.
- A run is due once its time has passed and it hasn't run since. One that doesn't `catch_up` skips a run more than GRACE
  late instead.
- One run of a schedule at a time, in a thread of its own: its handler's answer, seconds, tries the same run again that
  much later (RETRY_MIN at least); an exception, RETRY_ON_ERROR later. A newer due time takes the place of a run still
  being tried, so one that never succeeds stops at the next.

What it keeps, per schedule, in its file (`<home>/apps/<name>/data/.galaxia_schedules.json` by default -- the app's
data folder, as Lighthouse gives it on this machine): when it last ran (`ran`), the run waiting (`pending`), when it is
tried again (`retry_at`), and how the last try went (`last`).

    Clock(schedules, run, file, now)   `schedules` (galaxia_interface.schedules' Schedule), `run(name, due)` -> seconds
                                       until a retry, or None
    .start(), .close(), .tick(now) -> the runs started

Standard library only."""

import json
import os
import sys
import threading
import time
import traceback
from typing import Any, Callable, Dict, List, Optional

from galaxia_interface.schedules import Schedule, parse

TICK = 30.0              # seconds between looks
FIRST_WAIT = 5.0         # and before the first
GRACE = 300.0            # how late a run of a schedule that doesn't catch up may still be
RETRY_MIN = 30.0         # the soonest a run is tried again, whatever its handler says
RETRY_ON_ERROR = 600.0   # a run that raised, tried again this much later
ERROR_CHARS = 400
FILE = ".galaxia_schedules.json"


def schedules_of(manifest: Dict[str, Any]) -> List[Schedule]:
    """The [[schedules]] of a manifest's data, each read as the manifest reads it. ValueError: one that doesn't read."""
    def fail(key: str, why: str) -> None:
        raise ValueError(f"schedules: {key}: {why}")
    return [parse(d, i, fail) for i, d in enumerate(manifest.get("schedules") or [])]


def default_file(name: str) -> str:
    """Where the app's schedules are kept: its data folder on this machine, as Lighthouse gives it (module doc)."""
    home = os.environ.get("GALAXIA_HOME") or os.path.join(os.path.expanduser("~"), ".galaxia")
    return os.path.join(home, "apps", name, "data", FILE)


class Clock:
    """An app's schedules run by its library (module doc)."""

    def __init__(self, schedules: List[Schedule], run: Callable[[str, float], Optional[float]], file: str,
                 now: Callable[[], float] = time.time):
        self.schedules, self._run, self.file, self._now = list(schedules), run, file, now
        self.state: Dict[str, Dict[str, Any]] = self._read()
        self._running: set = set()
        self._lock = threading.Lock()
        self._stopped = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> "Clock":
        if self.schedules and self._thread is None:
            self._thread = threading.Thread(target=self._looking, name="galaxia-clock", daemon=True)
            self._thread.start()
        return self

    def close(self) -> None:
        self._stopped.set()

    def _looking(self) -> None:
        if self._stopped.wait(FIRST_WAIT):
            return
        while True:
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - a look that fails is tried again at the next
                traceback.print_exc(file=sys.stderr)
            if self._stopped.wait(TICK):
                return

    def tick(self, now: Optional[float] = None, wait: bool = False) -> List[str]:
        """One look at its schedules: what is due marked so, each run that can go now started (`wait`: each waited
        for, a test's) -> the runs started, by schedule."""
        at = self._now() if now is None else now
        started: List[str] = []
        threads: List[threading.Thread] = []
        changed = False
        with self._lock:
            for s in self.schedules:
                st = self.state.get(s.name)
                if st is None:
                    self.state[s.name] = {"ran": at, "pending": None, "retry_at": None, "last": None}
                    changed = True
                    continue
                due = s.last(at)
                if due is not None and due > float(st.get("ran") or 0) and due > float(st.get("pending") or 0):
                    if not s.catch_up and at - due > GRACE:
                        st.update(ran=due, pending=None, retry_at=None,
                                  last={"at": at, "due": due, "ok": False, "skipped": True})
                    else:
                        st.update(pending=due, retry_at=None)
                    changed = True
                pending = st.get("pending")
                if pending is None or s.name in self._running or float(st.get("retry_at") or 0) > at:
                    continue
                self._running.add(s.name)
                started.append(s.name)
                t = threading.Thread(target=self._one, args=(s.name, float(pending)), name=f"galaxia-run-{s.name}",
                                     daemon=True)
                threads.append(t)
            if changed:
                self._save()
        for t in threads:
            t.start()
        if wait:
            for t in threads:
                t.join()
        return started

    def _one(self, name: str, due: float) -> None:
        retry: Optional[float] = None
        error: Optional[str] = None
        try:
            got = self._run(name, due)
            if got is not None:
                retry = max(RETRY_MIN, float(got))
        except Exception as exc:  # noqa: BLE001 - a run's failure is kept, and the run tried again later
            retry = RETRY_ON_ERROR
            error = f"{type(exc).__name__}: {exc}"[:ERROR_CHARS]
        now = self._now()
        with self._lock:
            self._running.discard(name)
            st = self.state.setdefault(name, {"ran": 0, "pending": None, "retry_at": None, "last": None})
            st["last"] = {"at": now, "due": due, "ok": retry is None, "retry": retry, "error": error}
            if st.get("pending") == due:                 # not overtaken by a newer due time meanwhile
                if retry is None:
                    st.update(ran=due, pending=None, retry_at=None)
                else:
                    st["retry_at"] = now + retry
            elif retry is None:
                st["ran"] = max(float(st.get("ran") or 0), due)
            self._save()

    def _read(self) -> Dict[str, Dict[str, Any]]:
        try:
            with open(self.file, encoding="utf-8") as fh:
                got = json.load(fh)
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in got.items() if isinstance(v, dict)} if isinstance(got, dict) else {}

    def _save(self) -> None:
        if self._stopped.is_set():
            return
        try:
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            tmp = f"{self.file}.{os.getpid()}.tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.state, fh, indent=1, sort_keys=True)
            os.replace(tmp, self.file)
        except OSError:
            pass                                         # (kept in memory; written at the next change)
