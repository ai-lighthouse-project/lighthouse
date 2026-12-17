"""The token counter: tiktoken's o200k_base.

Its encoding is a file tiktoken downloads the first time it is asked for and keeps in a folder of the system's
temporary files, which the system empties. So a machine with no network -- or one whose network does not answer --
could wait on that download for as long as the connection hangs, inside whatever asked for a count (a record being
saved to this machine's history). Here the file is kept in a folder that stays (`cache_folder`; tiktoken fills it,
given first the one file it had already: `_reuse`), and loaded on a
thread of its own: a count waits LOAD_WAIT seconds at most for it, once a process, and until it is there counts as
without tiktoken. A load that failed is tried again RETRY seconds later, by a count that does not wait for it."""

import hashlib
import os
import stat
import tempfile
import threading
import time
from typing import Any, Dict, Optional

from lighthouse.agents.context.interface import Tokenizer

LOAD_WAIT = 6.0                     # seconds the first counts of a process wait for the encoder (~0.7 s from its file)
RETRY = 300.0                       # seconds after a load failed before another is started
CACHE_ENV = ("TIKTOKEN_CACHE_DIR", "DATA_GYM_CACHE_DIR")     # tiktoken's own: either set, its folder is left alone


def cache_folder() -> str:
    """Where the encoding's file is kept: the user's cache folder, shared by every Lighthouse home of theirs."""
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "lighthouse", "tiktoken")


# The encodings whose file may be reused from tiktoken's own folder among the temporary files: its name there (the
# SHA-1 of the address tiktoken reads it from) and its size at most. Nothing else of that folder is read. tiktoken
# checks the file's SHA-256 itself before using it, and downloads it again where it does not match.
_SOURCES = {"o200k_base": "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken"}
_MOST = 16 * 1024 * 1024


def _reuse(encoding: str, folder: str) -> None:
    """The one file of `encoding` copied from tiktoken's temporary folder into `folder`, where it is not there yet:
    a regular file of the user's own, never a link followed. Not there, or not such a file: left to tiktoken."""
    source = _SOURCES.get(encoding)
    if source is None:
        return
    name = hashlib.sha1(source.encode()).hexdigest()
    kept = os.path.join(folder, name)
    if os.path.lexists(kept):
        return
    try:
        fd = os.open(os.path.join(tempfile.gettempdir(), "data-gym-cache", name), os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or not 0 < info.st_size <= _MOST:
            return
        data = os.read(fd, _MOST + 1)
        while len(data) < info.st_size:
            more = os.read(fd, _MOST + 1 - len(data))
            if not more:
                break
            data += more
    finally:
        os.close(fd)
    if len(data) != info.st_size:
        return
    part = f"{kept}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as fh:
            fh.write(data)
        os.replace(part, kept)
    except OSError:
        try:
            os.unlink(part)
        except OSError:
            pass


def _keep_cache(encoding: str) -> None:
    """tiktoken told to keep its files in `cache_folder` (the user's own, 0700), given first the encoding's file it
    already had among the temporary files (`_reuse`: nothing downloaded again). Left as it is where the user chose a
    folder, and where this one cannot be made (tiktoken's own then, as before)."""
    if any(name in os.environ for name in CACHE_ENV):
        return
    folder = cache_folder()
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        if os.path.islink(folder) or os.stat(folder).st_uid != os.getuid():
            return
        _reuse(encoding, folder)
    except OSError:
        return
    os.environ[CACHE_ENV[0]] = folder


class _Load:
    """One encoding being loaded, on its own thread."""

    def __init__(self, encoding: str, wait: float):
        self.encoder: Any = None
        self.done = threading.Event()
        self.until = time.monotonic() + wait        # counts wait for it until then, and not after
        self.ended = 0.0
        threading.Thread(target=self._run, args=(encoding,), daemon=True, name="tokenizer-load").start()

    def _run(self, encoding: str) -> None:
        try:
            _keep_cache(encoding)
            import tiktoken
            self.encoder = tiktoken.get_encoding(encoding)
        except Exception:  # noqa: BLE001 - no tiktoken, or no encoding file
            self.encoder = None
        finally:
            self.ended = time.monotonic()
            self.done.set()


_loads: Dict[str, _Load] = {}
_lock = threading.Lock()


def _encoder(encoding: str) -> Optional[Any]:
    with _lock:
        load = _loads.get(encoding)
        if load is None:
            load = _loads[encoding] = _Load(encoding, LOAD_WAIT)
        elif load.done.is_set() and load.encoder is None and time.monotonic() - load.ended >= RETRY:
            load = _loads[encoding] = _Load(encoding, 0.0)
    if not load.done.is_set():
        left = load.until - time.monotonic()
        if left <= 0 or not load.done.wait(left):
            return None
    return load.encoder


class Tiktoken(Tokenizer):
    """Counts with tiktoken. Never raises, and never waits long (module doc): without tiktoken, while its encoding
    is not loaded, or on an encode failure, characters / 4. The encoder costs ~0.7 s to load, so it is loaded on the
    first count, not at construction."""

    def __init__(self, encoding: str = "o200k_base"):
        self.encoding = encoding

    def _load(self) -> Optional[Any]:
        return _encoder(self.encoding)

    def count(self, text: str) -> int:
        if not text:
            return 0
        encoder = self._load()
        if encoder is not None:
            try:
                return len(encoder.encode(text, disallowed_special=()))
            except Exception:  # noqa: BLE001
                pass
        return max(1, len(text) // 4)
