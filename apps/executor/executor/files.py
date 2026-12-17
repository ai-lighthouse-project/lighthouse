"""The executor's files (DESIGN.md, "Step 23", 4): each path where it leads, a relative one from the instance's folder
(places.py), each call recorded as what it read or changed (records.py), each change asked of the edit guard first.

    read {path, offset?, length?, call?}
        -> {path, size, mtime, sha256, offset, length, encoding, content, cut?}: bytes `offset` to `offset + length`
        (the whole file by default; READ_MOST at most: `cut`, the bytes past what is shown) -- `content` text where
        they are UTF-8 (`encoding` "utf-8"), else base64 ("base64"); `size`, `mtime` and `sha256` the whole file's
    read {path, line?, count?, numbered?, call?}
        by lines instead (`line` or `count` given): `count` lines (LINES by default) from line `line` (from 1) ->
        {path, size, mtime, sha256, line, count, total, encoding, content, lines_cut?}: `content` each line numbered
        "N<tab>text" -- a line past LINE_MOST characters cut, `lines_cut` how many were -- or, `numbered` false, the
        lines as they are; `count` how many it shows, `total` the file's lines (a UTF-8 text file's alone)
    write {path, content, encoding?, if_sha256?, call?}
        `content` (text, or base64 with `encoding` "base64") written atomically -- a temporary file in the same
        folder, then renamed over it (its mode kept; its folders made) -- and refused (Refused) if the file is not
        as `if_sha256` says: that sha256 now, or ("") no file there -> {path, size, mtime, sha256, created}
    replace {path, old, new, all?, if_sha256?, call?}
        `old` replaced by `new` in the file's text where it is (refused unless it is there once, or `all`) -- one
        round trip, written as `write` writes -> {path, replaced, size, mtime, sha256, loose?}: where `old` is not in
        it as written, a loose match (LOOSE: line endings, spaces at a line's end, then typographic punctuation --
        never indentation) finds it, once, and `loose` says what it left aside
    edit {path, edits, if_sha256?, call?}
        several replacements at once, in order: each of `edits` ([old, new], or {old, new, all?}) made as `replace`
        makes one, on the text the ones before it left; all or none -- one that cannot be made refused, saying which,
        and nothing written -> {path, replaced: [each one's count], size, mtime, sha256, loose?: [{edit, ignoring}]}:
        each matched as `replace` matches, loosely too
    list {path}               -> {path, entries: [{name, type, size, mtime}]}  (type: file, folder, link, other)
    stat {path}               -> {path, exists, type, size, mtime, mode, target?}  (a link: what it points to)
    remove {path, recursive?, call?}       a file or link, an empty folder, or (`recursive`) a folder and all in it
    move {path, to, overwrite?, call?}     -> {path, to}: refused onto something unless `overwrite`
    mkdir {path}              -> {path, created}: its parents too

`mtime` is in seconds since the epoch. A file changed by two calls of the executor at once is changed by one after the
other (a lock a path), so a precondition holds through its write."""
import base64
import hashlib
import os
import shutil
import stat as stats
import tempfile
import threading
from typing import Dict, List, Optional, Tuple

from lighthouse_app import Invalid, NotFound, Refused

from . import places, records

READ_MOST = 8 << 20        # the most bytes one read shows
LINES = 2000               # a read by lines: how many it shows, by default
LINE_MOST = 2000           # and the most characters of a numbered line it shows
CHUNK = 1 << 20
MOST_DELETED = 200         # a folder removed: the most of its files recorded

_UMASK = os.umask(0)
os.umask(_UMASK)
_locks: Dict[str, threading.Lock] = {}
_locks_lock = threading.Lock()


def _lock(real: str) -> threading.Lock:
    with _locks_lock:
        return _locks.setdefault(real, threading.Lock())


def facts(real: str, digest: Optional[str] = None) -> dict:
    """{size, mtime, sha256} of the file at `real`."""
    st = os.stat(real)
    if digest is None:
        h = hashlib.sha256()
        with open(real, "rb") as fh:
            for chunk in iter(lambda: fh.read(CHUNK), b""):
                h.update(chunk)
        digest = h.hexdigest()
    return {"size": st.st_size, "mtime": st.st_mtime, "sha256": digest}


def _a_file(p: places.Place) -> os.stat_result:
    try:
        st = os.stat(p.real)
    except FileNotFoundError:
        raise NotFound(f"{p.path}: no such file") from None
    if stats.S_ISDIR(st.st_mode):
        raise Invalid(f"{p.path}: a folder (list it)")
    if not stats.S_ISREG(st.st_mode):
        raise Invalid(f"{p.path}: not a file")
    return st


def _now(p: places.Place, whole: bool = False) -> Tuple[Optional[str], Optional[bytes]]:
    """The file as it is now: its sha256 (None: no file there), and its bytes -- where small enough that its lines are
    told (records.MAX_BYTES), or `whole`."""
    try:
        size = os.stat(p.real).st_size
        if os.path.isdir(p.real):
            raise Invalid(f"{p.path}: a folder")
        if whole or size <= records.MAX_BYTES:
            with open(p.real, "rb") as fh:
                data = fh.read()
            return hashlib.sha256(data).hexdigest(), data
        return facts(p.real)["sha256"], None
    except FileNotFoundError:
        return None, None


def _precondition(p: places.Place, sha: Optional[str], if_sha256) -> None:
    if if_sha256 is None:
        return
    if not isinstance(if_sha256, str):
        raise Invalid("if_sha256: the file's sha256 as it was read, or \"\" for no file there")
    if if_sha256 == "":
        if sha is not None:
            raise Refused(f"{p.path}: there is a file there already (if_sha256 \"\": none)")
        return
    if sha is None:
        raise Refused(f"{p.path}: no file there any more")
    if sha != if_sha256.lower():
        raise Refused(f"{p.path}: changed since it was read (its sha256 is now {sha})")


def _write_atomic(real: str, data: bytes) -> None:
    """`data` written to `real` as one change: a temporary file beside it, synced, its mode the file's (a new one's
    the usual), renamed over it."""
    folder = os.path.dirname(real)
    os.makedirs(folder, exist_ok=True)
    try:
        mode = stats.S_IMODE(os.stat(real).st_mode)
    except FileNotFoundError:
        mode = 0o666 & ~_UMASK
    fd, tmp = tempfile.mkstemp(prefix=f".{os.path.basename(real)}.", suffix=".executor", dir=folder)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, real)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _decode(content, encoding) -> bytes:
    if encoding in (None, "", "utf-8", "text"):
        if not isinstance(content, str):
            raise Invalid("content: the file's text (or base64, with encoding \"base64\")")
        return content.encode("utf-8")
    if encoding == "base64":
        try:
            return base64.b64decode(str(content), validate=True)
        except ValueError:
            raise Invalid("content: not base64") from None
    raise Invalid(f"encoding: \"utf-8\" or \"base64\", not {encoding!r}")


def _changed(here, caller, call: str, p: places.Place, was: Optional[str], old: Optional[bytes], new: bytes) -> None:
    if was is None:
        records.insert(here, caller, [records.touched(call, p.path, "created", records.created_detail(new))])
    else:
        records.insert(here, caller, [records.touched(call, p.path, "modified", records.changed_detail(old, new))])


# ---------------------------------------------------------------- the tools


def read(here, args: dict, caller) -> dict:
    p = places.place(here, args.get("path"))
    st = _a_file(p)
    if args.get("line") is not None or args.get("count") is not None:
        return _read_lines(here, args, caller, p)
    offset = max(0, int(args.get("offset") or 0))
    length = args.get("length")
    want = max(0, st.st_size - offset) if length is None else max(0, int(length))
    show = min(want, READ_MOST)
    h, lines_before, data = hashlib.sha256(), 0, b""
    with open(p.real, "rb") as fh:
        at = 0
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            h.update(chunk)
            if at < offset:
                lines_before += chunk[:max(0, offset - at)].count(b"\n")
            lo, hi = max(offset, at), min(offset + show, at + len(chunk))
            if lo < hi:
                data += chunk[lo - at:hi - at]
            at += len(chunk)
    got = {"path": p.path, **facts(p.real, h.hexdigest()), "offset": offset, "length": len(data)}
    cut = min(want, max(0, got["size"] - offset)) - len(data)
    try:
        text: Optional[str] = data.decode("utf-8")
        got.update(encoding="utf-8", content=text)
    except UnicodeDecodeError:
        text = None
        got.update(encoding="base64", content=base64.b64encode(data).decode("ascii"))
    if cut > 0:
        got["cut"] = cut
    records.insert(here, caller, [records.touched(records.call_id(args), p.path, "read",
                                                  records.read_detail(text, lines_before + 1))])
    return got


def _whole(args: dict, name: str, default: int) -> int:
    value = args.get(name)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or value < 1:
        raise Invalid(f"{name}: a whole number, 1 or more (line: the first line, from 1; count: how many lines)")
    return int(value)


def _read_lines(here, args: dict, caller, p: places.Place) -> dict:
    """read by lines (the module doc's second form)."""
    if args.get("offset") is not None or args.get("length") is not None:
        raise Invalid("read by lines (line, count) or by bytes (offset, length), not both")
    first, count = _whole(args, "line", 1), _whole(args, "count", LINES)
    numbered = args.get("numbered") is not False
    h, total, kept, rest = hashlib.sha256(), 0, [], b""
    with open(p.real, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            h.update(chunk)
            parts = (rest + chunk).split(b"\n")
            rest = parts.pop()
            for raw in parts:
                total += 1
                if first <= total < first + count:
                    kept.append(raw)
    if rest:                                              # (its last line, with no newline after it)
        total += 1
        if first <= total < first + count:
            kept.append(rest)
    try:
        lines = [raw.decode("utf-8") for raw in kept]
    except UnicodeDecodeError:
        raise Invalid(f"{p.path}: not UTF-8 text: read it by bytes (offset, length)") from None
    cut = 0
    if numbered:
        shown = []
        for n, line in enumerate(lines, start=first):
            line = line[:-1] if line.endswith("\r") else line
            if len(line) > LINE_MOST:
                cut += 1
                line = f"{line[:LINE_MOST]} ... [{len(line) - LINE_MOST} characters cut]"
            shown.append(f"{n}\t{line}\n")
        content = "".join(shown)
    else:
        ends = first + len(lines) - 1 < total or not rest   # (each line its newline, but a last one without)
        content = "\n".join(lines) + ("\n" if lines and ends else "")
    got = {"path": p.path, **facts(p.real, h.hexdigest()), "line": first, "count": len(lines), "total": total,
           "encoding": "utf-8", "content": content, **({"lines_cut": cut} if cut else {})}
    records.insert(here, caller, [records.touched(records.call_id(args), p.path, "read",
                                                  records.read_detail("\n".join(lines), first))])
    return got


def write(here, args: dict, caller) -> dict:
    p = places.place(here, args.get("path"))
    data = _decode(args.get("content"), args.get("encoding"))
    records.guarded(here, p.path, caller)
    with _lock(p.real):
        was, old = _now(p)
        _precondition(p, was, args.get("if_sha256"))
        _write_atomic(p.real, data)
        got = {"path": p.path, **facts(p.real, hashlib.sha256(data).hexdigest()), "created": was is None}
    _changed(here, caller, records.call_id(args), p, was, old, data)
    return got


def replace(here, args: dict, caller) -> dict:
    old_text, new_text = args.get("old"), args.get("new")
    if not isinstance(old_text, str) or not old_text:
        raise Invalid("old: the text to replace, please")
    if not isinstance(new_text, str):
        raise Invalid("new: the text to put in its place")
    if old_text == new_text:
        raise Invalid("old and new are the same: nothing to change")
    got = _text_changed(here, args, caller, [(old_text, new_text, bool(args.get("all")))])
    loose = got.pop("loose", None)
    return {**got, "replaced": got["replaced"][0], **({"loose": loose[0]["ignoring"]} if loose else {})}


def edit(here, args: dict, caller) -> dict:
    return _text_changed(here, args, caller, _edits(args.get("edits")))


def _edits(given) -> List[Tuple[str, str, bool]]:
    """edit's `edits`: [(old, new, all)], each [old, new] or {old, new, all?}."""
    if not isinstance(given, list) or not given:
        raise Invalid("edits: the replacements, in order -- each [old, new], or {old, new, all} -- at least one")
    out = []
    for n, one in enumerate(given, start=1):
        if isinstance(one, dict):
            old_text, new_text, every = one.get("old"), one.get("new"), one.get("all")
        elif isinstance(one, list) and len(one) == 2:
            (old_text, new_text), every = one, False
        else:
            raise Invalid(f"edits: edit {n}: [old, new], or {{old, new, all}}")
        if not isinstance(old_text, str) or not old_text:
            raise Invalid(f"edits: edit {n}: old, the text to replace, please")
        if not isinstance(new_text, str):
            raise Invalid(f"edits: edit {n}: new, the text to put in its place")
        if old_text == new_text:
            raise Invalid(f"edits: edit {n}: old and new are the same: nothing to change")
        if every is not None and not isinstance(every, bool):
            raise Invalid(f"edits: edit {n}: all, true or false")
        out.append((old_text, new_text, bool(every)))
    return out


#: What a loose match leaves aside, in turn, where `old` is not in the text as written (LOOSE): first line endings and
#: the spaces and tabs at a line's end; then typographic punctuation too, read as its plain form. A line's indentation
#: is never left aside: in Python or YAML it is what the code means.
LOOSE = ((False, "line endings and spaces at a line's end"),
         (True, "line endings, spaces at a line's end, and typographic quotes, dashes and spaces"))
PLAIN = {"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'",
         "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"', "\u2033": '"',
         "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-", "\u2212": "-",
         "\u00a0": " ", "\u2007": " ", "\u2009": " ", "\u200a": " ", "\u202f": " ", "\u2026": "..."}


def loosened(text: str, punctuation: bool) -> Tuple[str, List[int], List[int]]:
    """`text` as a loose match reads it (LOOSE) -> (that text, and for each of its characters where in `text` it came
    from: text[starts[i]:ends[i]]). Spaces, tabs and carriage returns just before a newline dropped; with
    `punctuation`, each of PLAIN's characters its plain form."""
    out: List[str] = []
    starts: List[int] = []
    ends: List[int] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r":
            j = i
            while j < n and text[j] in " \t\r":
                j += 1
            if j < n and text[j] == "\n":                # at a line's end: left aside
                i = j
                continue
            for k in range(i, j):
                out.append(text[k])
                starts.append(k)
                ends.append(k + 1)
            i = j
            continue
        for ch in (PLAIN.get(c, c) if punctuation else c):
            out.append(ch)
            starts.append(i)
            ends.append(i + 1)
        i += 1
    return "".join(out), starts, ends


def _places(text: str, old_text: str) -> List[Tuple[int, int]]:
    """Where `old_text` is in `text`, as str.replace would take them (left to right, none overlapping)."""
    found, at = [], text.find(old_text)
    while at >= 0:
        found.append((at, at + len(old_text)))
        at = text.find(old_text, at + len(old_text))
    return found


def _matched(text: str, old_text: str) -> Tuple[List[Tuple[int, int]], Optional[str]]:
    """Where `old_text` is in `text`: as written, else as a loose match finds it (LOOSE: the first that finds it) ->
    (its places in `text`, what the match left aside -- None, as written)."""
    exact = _places(text, old_text)
    if exact:
        return exact, None
    for punctuation, aside in LOOSE:
        loose_text, starts, ends = loosened(text, punctuation)
        loose_old = loosened(old_text, punctuation)[0]
        found = _places(loose_text, loose_old) if loose_old else []
        if found:
            return [(starts[a], ends[b - 1]) for a, b in found], aside
    return [], None


def _text_changed(here, args: dict, caller, edits: List[Tuple[str, str, bool]]) -> dict:
    """The file's text with each of `edits` (old, new, all) made in turn -- each `old` where it is once, or everywhere
    with `all`; where it is not as written, where a loose match (LOOSE) finds it, once -- written as `write` writes; one
    that cannot be made refused, and none of them written: its number said where there are several -> {path,
    replaced: [how many places each changed], size, mtime, sha256, loose?: [{edit, ignoring}]: those matched loosely}.
    A loose match's place keeps its line endings: `new` given "\n" where it had "\r\n" is given "\r\n"."""
    p = places.place(here, args.get("path"))
    _a_file(p)
    records.guarded(here, p.path, caller)
    with _lock(p.real):
        was, old = _now(p, whole=True)
        _precondition(p, was, args.get("if_sha256"))
        if was is None or old is None:
            raise NotFound(f"{p.path}: no such file")
        try:
            text = old.decode("utf-8")
        except UnicodeDecodeError:
            raise Invalid(f"{p.path}: not UTF-8 text: write it whole") from None
        counts: List[int] = []
        loose: List[dict] = []
        for n, (old_text, new_text, every) in enumerate(edits, start=1):
            which = "" if len(edits) == 1 else (
                f" (edit {n} of {len(edits)}{', after the ones before it' if n > 1 else ''}; nothing written)")
            found, aside = _matched(text, old_text)
            if not found:
                raise Invalid(f"{p.path}: `old` is not in it{which}")
            if len(found) > 1 and not every:
                said = "" if aside is None else f" not as written, but leaving aside {aside}, it is"
                raise Invalid(f"{p.path}: `old` is{said} in it {len(found)} times: give more of the text around it, "
                              f"or all: true{which}")
            for a, b in reversed(found):
                put = new_text
                if aside is not None and "\r\n" in text[a:b] and "\r" not in put:
                    put = put.replace("\n", "\r\n")
                text = text[:a] + put + text[b:]
            counts.append(len(found))
            if aside is not None:
                loose.append({"edit": n, "ignoring": aside})
        data = text.encode("utf-8")
        _write_atomic(p.real, data)
        got = {"path": p.path, "replaced": counts, **facts(p.real, hashlib.sha256(data).hexdigest()),
               **({"loose": loose} if loose else {})}
    _changed(here, caller, records.call_id(args), p, was, old, data)
    return got


def _kind(st: os.stat_result) -> str:
    if stats.S_ISLNK(st.st_mode):
        return "link"
    if stats.S_ISDIR(st.st_mode):
        return "folder"
    return "file" if stats.S_ISREG(st.st_mode) else "other"


def listing(here, args: dict, caller) -> dict:
    p = places.place(here, args.get("path") or places.folder_of(here))
    if not os.path.isdir(p.real):
        raise (NotFound(f"{p.path}: no such folder") if not os.path.exists(p.real) else
               Invalid(f"{p.path}: not a folder"))
    entries = []
    with os.scandir(p.real) as it:
        for e in it:
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            entries.append({"name": e.name, "type": _kind(st), "size": st.st_size, "mtime": st.st_mtime})
    entries.sort(key=lambda e: e["name"])
    return {"path": p.path, "entries": entries}


#: The most paths one `stat` answers (`paths`).
MOST_STATS = 64


def stat(here, args: dict, caller) -> dict:
    """What is at `path` -- or at each of `paths`, in one answer ({stats: [...]}, in their order; a path refused, as
    one in this executor's folder once that folder is gone, {path, refused: why}): a caller that asks of many at once,
    as Codex's search of each folder above for its `.git`, asks once."""
    paths = args.get("paths")
    if paths is None:
        return _stat(here, args.get("path"))
    if not isinstance(paths, list) or not all(isinstance(x, str) for x in paths):
        raise Invalid("paths: a list of paths")
    if len(paths) > MOST_STATS:
        raise Invalid(f"paths: {MOST_STATS} at most")
    out = []
    for given in paths:
        try:
            out.append(_stat(here, given))
        except Refused as exc:
            out.append({"path": given, "refused": str(exc)})
    return {"stats": out}


def _stat(here, path: object) -> dict:
    p = places.place(here, path)
    try:
        st = os.lstat(p.path)
    except FileNotFoundError:
        return {"path": p.path, "exists": False}
    out = {"path": p.path, "exists": True, "type": _kind(st), "size": st.st_size, "mtime": st.st_mtime,
           "mode": oct(stats.S_IMODE(st.st_mode))}
    if stats.S_ISLNK(st.st_mode):
        out["target"] = os.readlink(p.path)
        try:
            to = os.stat(p.real)
            out.update(size=to.st_size, mtime=to.st_mtime, points_to=_kind(to))
        except OSError:
            out["points_to"] = None
    return out


def _files_under(real: str, shown: str) -> List[str]:
    out: List[str] = []
    for folder, dirs, names in os.walk(real):
        for n in names:
            out.append(os.path.join(shown, os.path.relpath(os.path.join(folder, n), real)))
            if len(out) >= MOST_DELETED:
                return out
    return out


def remove(here, args: dict, caller) -> dict:
    p = places.place(here, args.get("path"))
    if p.real in places.roots(here):
        raise Refused(f"{p.path}: one of this executor's own folders")
    records.guarded(here, p.path, caller)
    call = records.call_id(args)
    if os.path.islink(p.path) or os.path.isfile(p.path):
        os.unlink(p.path)
        gone = [p.path]
    elif os.path.isdir(p.path):
        gone = _files_under(p.path, p.path)
        if args.get("recursive"):
            shutil.rmtree(p.path)
        else:
            try:
                os.rmdir(p.path)
            except OSError:
                raise Invalid(f"{p.path}: a folder with things in it (recursive: true to remove them too)") from None
    elif not os.path.lexists(p.path):
        raise NotFound(f"{p.path}: nothing there")
    else:
        os.unlink(p.path)
        gone = [p.path]
    records.insert(here, caller, [records.touched(call, g, "deleted") for g in gone])
    return {"path": p.path, "removed": True}


def move(here, args: dict, caller) -> dict:
    src = places.place(here, args.get("path"))
    dst = places.place(here, args.get("to"), what="to")
    if not os.path.lexists(src.path):
        raise NotFound(f"{src.path}: nothing there")
    if src.real in places.roots(here):
        raise Refused(f"{src.path}: one of this executor's own folders")
    if os.path.isdir(dst.path) and not os.path.islink(dst.path):
        raise Refused(f"{dst.path}: a folder there already (name the new path itself)")
    if os.path.lexists(dst.path) and not args.get("overwrite"):
        raise Refused(f"{dst.path}: there is something there already (overwrite: true to replace it)")
    for q in (src, dst):
        records.guarded(here, q.path, caller)
    data = _now(src)[1] if os.path.isfile(src.path) and not os.path.islink(src.path) else None
    os.makedirs(os.path.dirname(dst.path), exist_ok=True)
    shutil.move(src.path, dst.path)
    if os.path.isfile(dst.path):
        call = records.call_id(args)
        records.insert(here, caller, [records.touched(call, src.path, "deleted"),
                                      records.touched(call, dst.path, "created",
                                                      records.created_detail(data) if data is not None else {})])
    return {"path": src.path, "to": dst.path}


def mkdir(here, args: dict, caller) -> dict:
    p = places.place(here, args.get("path"))
    if os.path.isdir(p.real):
        return {"path": p.path, "created": False}
    if os.path.lexists(p.path):
        raise Invalid(f"{p.path}: something that is not a folder is there")
    os.makedirs(p.path, exist_ok=True)
    return {"path": p.path, "created": True}

