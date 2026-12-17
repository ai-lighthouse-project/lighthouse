"""What an answer says that differs from run to run, made a placeholder -- the same value the same placeholder within
a part's run, so what is equal stays equal and what differs stays different -- and numbers made comparable by value
(Python writes an integral float 1.0 where JavaScript writes 1).

    Norm(paths)        paths: {real path: its placeholder} (the home, the test's folder, the repository)
    norm.value(v)      v, normalised (a copy)
    same(a, b)         -> None if a and b are the same as data, else where they first differ, and how

Made placeholders: times (seconds or milliseconds since the epoch between 2001 and 2100, and ISO-8601 stamps) ->
"<time>"; an app instance's id (16 hexadecimal digits) -> "<id:N>"; a UUID -> "<uuid:N>"; another hexadecimal id
(12 to 40 digits: a staging's, a notice's) -> "<hex:N>"; the harness's folder of installed apps -> "<apps>"; token
counts (the agent layer's estimates) -> "<tokens>"; a port of this machine's
(127.0.0.1:N, localhost:N) -> "<port:N>"; the values of keys that name a process, a token, a time or a duration
(VOLATILE) -> "<pid>", "<token>", "<time>"; a path under one of `paths` -> its placeholder and the rest; a folder's
size in a listing (an entry {dir: true, size}: what the file system gives a folder, 64 a name on macOS's, 4096 on
Linux's) -> "<a folder's size>"; the machine's user, as a `user` -> "<user>"; what the home calls its own machine where
its home says nothing (step 27: "This Mac" on a Mac, else the host's name), as a `label` -> "<this machine>"; an `id`
of 12 to 40 hexadecimal digits
that happen to be digits alone (a notice's, made at random) -> "<hex:N>", as one with a letter among them, and the
same placeholder where text says such an id once taken (a refusal's message: "<hex:N>: no request waiting") -- but one
of 16, an app instance's id that happens to have no letter (about 1 in 1,850 of them), "<id:N>" as in text, whatever
key holds it."""

import getpass
import re
import socket
import sys
from typing import Any, Dict, Optional

ISO = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$")
HEX16 = re.compile(r"\b[0-9a-f]{16}\b")
HEX = re.compile(r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*[0-9])[0-9a-f]{12,40}\b")     # a staging's, a notice's, a commit's
APPS_DIR = re.compile(r"/[^\s\"']*/lighthouse-apps-[A-Za-z0-9_]+")                # the harness's folder of the apps installed
UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
PORT = re.compile(r"\b(127\.0\.0\.1|localhost):(\d{2,5})\b")
DIGITS = re.compile(r"\b[0-9]{12,40}\b")      # an id of hexadecimal digits that are digits alone, said in text
#: Keys whose values are a process's, a secret, a time or a duration -- however they are written.
VOLATILE = {
    "pid": "<pid>", "server": "<pid>", "token": "<token>", "desktop_token": "<token>", "conn": "<conn>",
    "took": "<duration>", "took_ms": "<duration>", "elapsed": "<duration>", "ms": "<duration>",
    "mtime": "<time>", "inserted_at": "<time>", "created_at": "<time>", "now": "<time>", "at": "<time>",
    "since": "<time>", "last": "<time>", "when": "<time>", "time": "<time>", "started": "<time>",
    "said_at": "<time>", "saved_at": "<time>", "seen_at": "<time>", "updated": "<time>", "modified": "<time>",
    "version": "<version>", "v": "<version>",
    "tokens": "<tokens>", "est_tokens": "<tokens>", "recorded_tokens": "<tokens>", "real_tokens": "<tokens>",
    "prompt_tokens": "<tokens>",
}
_USER = getpass.getuser()                     # the machine's user (docs/ says it in a listing)
#: what the platform calls the home's own machine where its home names it nothing (machines/' ownLabel)
_MACHINE = "This Mac" if sys.platform == "darwin" else socket.gethostname()
LOW, HIGH = 978307200, 4102444800            # 2001-01-01 and 2100-01-01: what a number taken for a time falls between


class Norm:
    """The placeholders of one run (module doc)."""

    def __init__(self, paths: Optional[Dict[str, str]] = None):
        self.paths = sorted((paths or {}).items(), key=lambda kv: -len(kv[0]))      # the longest first
        self.seen: Dict[str, Dict[str, str]] = {"id": {}, "uuid": {}, "port": {}, "hex": {}}

    def _named(self, kind: str, raw: str) -> str:
        table = self.seen[kind]
        if raw not in table:
            table[raw] = f"<{kind}:{len(table) + 1}>"
        return table[raw]

    def text(self, s: str) -> str:
        for real, mark in self.paths:
            if real and real in s:
                s = s.replace(real, mark)
        if ISO.match(s):
            return "<time>"
        s = APPS_DIR.sub("<apps>", s)
        s = UUID.sub(lambda m: self._named("uuid", m.group(0)), s)
        s = HEX16.sub(lambda m: self._named("id", m.group(0)), s)
        s = HEX.sub(lambda m: self._named("hex", m.group(0)), s)
        # one that happens to be digits alone, once taken as an `id` (value()): the same placeholder where text says it
        # (a refusal's message naming it) -- a number of as many digits that is no id seen (a time in a name) left be
        s = DIGITS.sub(lambda m: self.seen["hex"].get(m.group(0), m.group(0)), s)
        s = PORT.sub(lambda m: f"{m.group(1)}:{self._named('port', m.group(2))}", s)
        return s

    def value(self, v: Any, key: str = "") -> Any:
        if key in VOLATILE and v is not None and not isinstance(v, (dict, list, bool)):
            return VOLATILE[key]
        if key == "user" and isinstance(v, str) and v == _USER:
            return "<user>"
        if key == "label" and isinstance(v, str) and v == _MACHINE:
            return "<this machine>"
        if key == "id" and isinstance(v, str) and re.fullmatch(r"[0-9]{12,40}", v) and len(v) != 16:
            return self._named("hex", v)            # (16 digits: an instance's id with no letter, by chance: as text)
        if key.endswith("_tokens") and isinstance(v, (int, float)) and not isinstance(v, bool):
            return "<tokens>"
        if isinstance(v, dict):
            folder = v.get("dir") is True and "size" in v
            return {self.text(str(k)): ("<a folder's size>" if folder and k == "size" else self.value(x, str(k)))
                    for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [self.value(x) for x in v]
        if isinstance(v, bool) or v is None:
            return v
        if isinstance(v, (int, float)):
            if LOW <= v <= HIGH or LOW * 1000 <= v <= HIGH * 1000:
                return "<time>"
            return int(v) if isinstance(v, float) and v.is_integer() else v
        if isinstance(v, (bytes, bytearray, memoryview)):
            return {"$bytes": len(bytes(v))}
        if isinstance(v, str):
            return self.text(v)
        return repr(v)


def same(a: Any, b: Any, at: str = "") -> Optional[str]:
    """None where `a` and `b` are the same as data (objects by keys, lists in order), else where they first differ."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a:
                return f"{at}.{k}: not recorded, now {_short(b[k])}"
            if k not in b:
                return f"{at}.{k}: recorded {_short(a[k])}, now missing"
            got = same(a[k], b[k], f"{at}.{k}")
            if got:
                return got
        return None
    if isinstance(a, list) and isinstance(b, list):
        for i, (x, y) in enumerate(zip(a, b)):
            got = same(x, y, f"{at}[{i}]")
            if got:
                return got
        if len(a) != len(b):
            return f"{at}: recorded {len(a)} items, now {len(b)}"
        return None
    if a != b or type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return f"{at or '.'}: recorded {_short(a)}, now {_short(b)}"
    return None


def _short(v: Any) -> str:
    text = repr(v)
    return text if len(text) <= 160 else text[:157] + "..."
