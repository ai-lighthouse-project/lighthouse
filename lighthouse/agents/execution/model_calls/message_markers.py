"""The marker of an agent message's type (lighthouse/agents/model/message_types.py: `[type=persistent_message]`,
`[type=progress_update]`) kept out of its harness's sight -- its terminal, its own record -- and in Lighthouse's.

    Stripper     one answer's stream (the Messages API's server-sent events) as the relay passes it to the harness:
                 each text block's start held until it is known to begin with a marker or not -- a marker split
                 across deltas held until it is whole -- the marker and the blank lines after it taken off, anything
                 else passed on unchanged, byte for byte; `kept` told, as each block ends, the words the harness got
                 and the marker taken off them
    Markers      the markers taken off, by the words left (their hash): `restore` puts each back on the harness's next
                 request, where it carries those words as an assistant's text, so what goes on to the model -- and
                 Lighthouse's events of it -- is what it would have been had the harness seen the marker. Kept in memory
                 and a line each in a file of the home's (run/message_markers.jsonl), read as the relay starts: a
                 restart (an update) restores the markers of the messages before it too. Words it does not know (a
                 compaction's summary, a rewind, a message from before) pass as they are.

Only the very start of a text block counts, and only a whole marker of the two types; a text that only begins like
one (`[type=` and then something else) is passed on as it came. Standard library only."""

import hashlib
import json
import os
import re
from collections import OrderedDict
from typing import Any, Callable, Dict, List, Optional, Tuple

#: The message types (message_types.py's TYPES).
NAMES = ("persistent_message", "progress_update")
#: A whole marker at a text's start (message_types.py's MARKER, but the blank lines after it).
WHOLE = re.compile(r"\A\s*\[\s*type\s*=\s*(persistent_message|progress_update)\s*\]")
#: The most of a text's start held while it might still be a marker (characters).
LONGEST = 64
#: How many markers are kept (the latest), in memory and in their file.
MOST = 4096
FILE = os.path.join("run", "message_markers.jsonl")


def could_be(text: str) -> bool:
    """Whether `text`, a text's start, may yet become a whole marker as more of it comes."""
    if len(text) >= LONGEST:
        return False
    n = len(text)

    def skip(i: int) -> int:
        while i < n and text[i].isspace():
            i += 1
        return i
    i = skip(0)
    if i == n:
        return True
    if text[i] != "[":
        return False
    i = skip(i + 1)
    word = text[i:i + 4]
    if not "type".startswith(word):
        return False
    if len(word) < 4:
        return True                                   # ("[ty": the word still coming)
    i = skip(i + 4)
    if i == n:
        return True
    if text[i] != "=":
        return False
    i = skip(i + 1)
    rest = text[i:]
    for name in NAMES:
        if name.startswith(rest):
            return True                               # the name still coming
        if rest.startswith(name) and not rest[len(name):].strip():
            return True                               # the "]" still coming
    return False


def _after(text: str, phase: str) -> Tuple[str, str, str]:
    """What follows a marker, as it comes: (what of `text` goes with the marker, the rest, the phase now) -- spaces and
    tabs on its line, then its line breaks (message_types.py's `[ \\t]*(?:\\r?\\n)*`); "done" once anything else came."""
    i = 0
    while i < len(text) and phase != "done":
        c = text[i]
        if phase == "spaces" and c in " \t":
            i += 1
        elif c in "\r\n":
            phase, i = "lines", i + 1
        else:
            phase = "done"
    return text[:i], text[i:], phase


def _key(words: str) -> str:
    return hashlib.sha256(words.encode("utf-8")).hexdigest()


class Markers:
    """The markers taken off answers, by the words the harness got (module doc): `add` as an answer's text block ends,
    `restore` on each request; kept in `path` too (None: in memory alone)."""

    def __init__(self, path: Optional[str] = None, most: int = MOST):
        self.path, self.most = path, most
        self.kept: "OrderedDict[Tuple[str, str], str]" = OrderedDict()
        if path:
            self._read()

    @classmethod
    def of_home(cls, home: Optional[str]) -> "Markers":
        return cls(os.path.join(home, FILE) if home else None)

    def _read(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as fh:
                lines = fh.readlines()
        except OSError:
            return
        for line in lines[-self.most:]:
            try:
                k = json.loads(line)
                self.kept[(str(k["who"]), str(k["key"]))] = str(k["marker"])
            except (ValueError, KeyError, TypeError):
                continue
        if len(lines) > 4 * self.most:                # (read once as it starts: the file kept to its latest)
            try:
                with open(self.path + ".new", "w", encoding="utf-8") as fh:
                    fh.writelines(lines[-self.most:])
                os.replace(self.path + ".new", self.path)
            except OSError:
                pass

    def add(self, who: str, words: str, marker: str) -> None:
        key = (who, _key(words))
        self.kept[key] = marker
        self.kept.move_to_end(key)
        while len(self.kept) > self.most:
            self.kept.popitem(last=False)
        if self.path:
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"who": who, "key": key[1], "marker": marker}) + "\n")
            except OSError:
                pass                                  # (kept in memory: lost at a restart alone)

    def restore(self, who: str, body: Any) -> bool:
        """Each assistant text of a Messages API request's `body` that is words a marker was taken off: the marker put
        back on, in place. -> whether any was."""
        if not self.kept or not isinstance(body, dict) or not isinstance(body.get("messages"), list):
            return False
        changed = False
        for m in body["messages"]:
            if not isinstance(m, dict) or m.get("role") != "assistant":
                continue
            content = m.get("content")
            if isinstance(content, str):
                marker = self.kept.get((who, _key(content)))
                if marker is not None:
                    m["content"], changed = marker + content, True
                continue
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
                    marker = self.kept.get((who, _key(b["text"])))
                    if marker is not None:
                        b["text"], changed = marker + b["text"], True
        return changed


class _Block:
    """A text block of the answer, as it streams: deciding (its start held), after (its marker taken, the blank lines
    after it being taken too), passing."""

    def __init__(self) -> None:
        self.state = "deciding"
        self.said = ""                                # its start, held
        self.marker = ""                              # what was taken off it
        self.phase = "spaces"
        self.shown: List[str] = []                    # what the harness was given of it
        self.template: Optional[Dict[str, Any]] = None


class Stripper:
    """One answer's server-sent events, the markers taken off its text blocks' starts (module doc). `feed` each chunk
    as it comes, write what it gives back; `end` once the answer is over, for anything still held."""

    def __init__(self, kept: Callable[[str, str], None]):
        self.kept = kept
        self.pending = b""
        self.blocks: Dict[Any, _Block] = {}
        self.held: List[bytes] = []                   # events held behind a deciding block's start, in order
        self.deciding: Optional[Any] = None

    def feed(self, chunk: bytes) -> bytes:
        self.pending += chunk
        out: List[bytes] = []
        while True:
            ends = [k for k in (self.pending.find(b"\n\n"), self.pending.find(b"\r\n\r\n")) if k >= 0]
            if not ends:
                break
            k = min(ends)
            size = 4 if self.pending[k:k + 4] == b"\r\n\r\n" else 2
            raw, self.pending = self.pending[:k + size], self.pending[k + size:]
            out.append(self._event(raw))
        return b"".join(out)

    def end(self) -> bytes:
        out = b"".join(self.held) + self.pending
        self.held, self.pending, self.deciding = [], b"", None
        return out

    # -- an event

    def _event(self, raw: bytes) -> bytes:
        data = _data(raw)
        kind = data.get("type") if isinstance(data, dict) else None
        index = data.get("index") if isinstance(data, dict) else None
        if kind == "content_block_start":
            block = data.get("content_block") or {}
            if isinstance(block, dict) and block.get("type") == "text" and not block.get("text"):
                self.blocks[index] = _Block()
            return self._pass(raw)
        if kind == "content_block_delta" and index in self.blocks:
            delta = data.get("delta") or {}
            if isinstance(delta, dict) and delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                return self._text(index, raw, data, delta["text"])
            return self._pass(raw)
        if kind == "content_block_stop" and index in self.blocks:
            block = self.blocks.pop(index)
            out = b""
            if block.state == "deciding":             # its start never told: as it came
                out = self._release()
                block.shown.append(block.said)
            if block.marker and "".join(block.shown):
                self.kept("".join(block.shown), block.marker)
            return out + raw
        return self._pass(raw)

    def _pass(self, raw: bytes) -> bytes:
        if self.deciding is not None:
            self.held.append(raw)                     # (behind the start held: the order kept)
            return b""
        return raw

    def _release(self) -> bytes:
        out = b"".join(self.held)
        self.held, self.deciding = [], None
        return out

    def _text(self, index: Any, raw: bytes, data: Dict[str, Any], text: str) -> bytes:
        block = self.blocks[index]
        if block.state == "passing":
            block.shown.append(text)
            return self._pass(raw)
        if block.state == "after":
            taken, rest, block.phase = _after(text, block.phase)
            block.marker += taken
            if block.phase == "done":
                block.state = "passing"
            if not rest:
                return b""
            block.shown.append(rest)
            return _delta(data, rest)
        # deciding: its start held
        if block.template is None:
            block.template = data
        block.said += text
        self.deciding = index
        self.held.append(raw)
        whole = WHOLE.match(block.said)
        if whole:
            taken, rest, block.phase = _after(block.said[whole.end():], "spaces")
            block.marker = block.said[:whole.end()] + taken
            block.state = "passing" if block.phase == "done" else "after"
            others = [e for e in self.held if not _is_text_of(e, index)]
            self.held, self.deciding = [], None
            if rest:
                block.shown.append(rest)
                return _delta(block.template, rest) + b"".join(others)
            return b"".join(others)
        if could_be(block.said):
            return b""
        block.state = "passing"                       # no marker: its start as it came, byte for byte
        block.shown.append(block.said)
        return self._release()


def _data(raw: bytes) -> Any:
    lines = [ln[5:].lstrip() for ln in raw.decode("utf-8", "replace").splitlines() if ln.startswith("data:")]
    if not lines:
        return None
    try:
        return json.loads("\n".join(lines))
    except ValueError:
        return None


def _is_text_of(raw: bytes, index: Any) -> bool:
    data = _data(raw)
    return (isinstance(data, dict) and data.get("type") == "content_block_delta" and data.get("index") == index
            and isinstance(data.get("delta"), dict) and data["delta"].get("type") == "text_delta")


def _delta(template: Dict[str, Any], text: str) -> bytes:
    """A text delta like `template` (its index, its fields) carrying `text`."""
    d = dict(template)
    d["delta"] = {**(template.get("delta") or {}), "text": text}
    return b"event: content_block_delta\ndata: " + json.dumps(d, ensure_ascii=False).encode("utf-8") + b"\n\n"
