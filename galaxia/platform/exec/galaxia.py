"""Your tools, from a galaxia_exec program (DESIGN.md, "Step 33"): `lighthouse`, or `galaxia` -- the same object, by its
name since the rename to Lighthouse and before (and the tool lighthouse_exec, or galaxia_exec where that is the one
listed).

    galaxia.app("<app>").<tool>(**args)   an app's tool, by its short name (read) or its full one (notes_read)
                                          (`instance=`, where you may use several of its instances)
    galaxia.machine.<tool>(**args)        your machine's, through your executor: run, read, write, replace, edit,
                                          grep, ... -- and sh(command, description), a command whose output is
                                          printed for you, with its exit code where it failed
    galaxia.agents.<call>(**args)         the other agents: list, send, new, wait, ... (galaxia.actors: the same)
    galaxia.say(text, type)               chat_say: a message to the user, shown in Chat when the program ends
    galaxia.answer_now()                  your call answered now with what it printed so far; the program runs on as
                                          your background task, its end told you (galaxia_output reads it meanwhile)
    galaxia.notify(text)                  once it answered: `text` told you while it runs on, waking you (once a
                                          minute at most; before it answered: a line of its answer)
    galaxia.show(image)                   an image (a path on your machine, its bytes, a galaxia.Image) shown to you:
                                          it comes back with what the program printed
    galaxia.call("<name>", {...})         any of them by its MCP name
    galaxia.tools()                       the names of every one you may call

`galaxia` is already loaded in a program (import galaxia works too). help(galaxia.app("notes")) lists an app's tools,
help(galaxia.machine) your machine's. Every call is recorded, and Chat shows them, and a galaxia.say's message, beside
the program once it ends.

A result is the tool's text, its JSON parsed where it is JSON, an image a galaxia.Image; several parts, a list of them.
A call refused or failed raises galaxia.ToolError, in the platform's words. help(galaxia.machine.run) says what a tool
takes.

The program runs in a sandbox that exists only for this run: it reaches no file, network or command itself, and nothing
it makes is kept. To keep something for a later run, write it to your machine (galaxia.machine.write). Only what it
prints comes back. None of your files is in it: a path it does not hold raises, in NOT_HERE's words -- open() and
os.listdir their own OSError, os.scandir (os.walk, pathlib's glob and rglob, glob.glob) galaxia.NotHere, which those
don't take for an empty folder.

How it runs (the platform's agents/exec.ts starts it, a job of the supervisor; agents/sandbox.ts makes its sandbox):
this file is Python's main module, isolated (-I -S -B: the standard library alone), its stdin and stdout the platform's
line protocol, under the watcher (watch.py) that holds its limits from outside. The start comes first on its stdin --
the program, the tools the agent may call -- and, on Linux, the run puts on the filter that refuses starting a process
(the kernel's to hold, once on) before the program's first line. Its stdout carries {"id", "tool", "args"}, a call -- answered on its stdin by {"id", "result": {content,
isError}} (or {"id", "error"}): the platform calls it as the agent whose galaxia_exec call this is, as that agent's own
-- and {"print": text}, what the program printed (its fds 1 and 2 a pipe of the run's; all printed before a call sent
before it), and {"show": {mime, data}}, an
image galaxia.show gives (base64: the platform holds its limits and puts it in the answer). Standard library only,
Python 3.9 on (sandbox.ts's OLDEST).
"""

import base64
import errno
import inspect
import itertools
import json
import keyword
import linecache
import os
import sys
import threading
import traceback
import types
from typing import Any, Callable, Dict, List, Optional, Tuple

__all__ = ["ToolError", "NotHere", "Image", "app", "machine", "agents", "actors", "say", "show", "call", "tools", "answer_now", "notify"]

#: Where the platform's answers come (stdin), and where the run's messages go: its stdout as it started (the run's
#: `_main` puts the program's own fds 1 and 2 on a pipe of its own).
ANSWERS = 0
_out: List[int] = [1]
#: Calls in flight at once (the platform refuses more: exec.ts's MOST_IN_FLIGHT).
MOST_IN_FLIGHT = 8
#: The kinds of tool the start lists (tools.ts's `programTools`).
APP, MACHINE, AGENT, PLATFORM = "app", "machine", "agent", "platform"
#: chat_say's name, and the prefix of the agent calls' names.
#: the other agents' tools are agents_*; those listed as actors_* (before the rename: DESIGN.md, "Agent, not actor")
#: are taken as well
SAY, AGENTS, ACTORS = "chat_say", "agents_", "actors_"


class ToolError(Exception):
    """A call refused or failed: the platform's words, or the tool's."""


class Image:
    """An image a tool gave: its type (`mime`) and its bytes (`data`)."""

    def __init__(self, mime: str, data: bytes) -> None:
        self.mime, self.data = mime, data

    def save(self, path: str) -> Any:
        """Write it to your machine at `path` (through your executor: this program's own folder is gone at its end)."""
        return call(machine_tool("write"), {"path": path, "content": base64.b64encode(self.data).decode(),
                                            "encoding": "base64"})

    def __repr__(self) -> str:
        return "<galaxia.Image {}, {} bytes>".format(self.mime, len(self.data))


# ------------------------------------------------------------------ the calls

_listed: Dict[str, Dict[str, Any]] = {}       # each tool the agent may call, by its MCP name, as the start lists it
_waiting: Dict[int, List[Any]] = {}            # a call's id -> [its Event, its answer]
_lock = threading.Lock()
_slots = threading.BoundedSemaphore(MOST_IN_FLIGHT)
_ids = itertools.count(1)
_closed: List[str] = []                        # why the platform stopped answering, once it has
#: What the program prints, sent on in the order it was printed among its calls: its pipe's read end (`_main`'s, -1
#: before), read and sent under `_printing` alone -- by the relay (`_prints`) as it comes, and by a call before it is sent
#: (`_printed`) -- so no chunk is ever read and not yet sent while a call goes out (2026-12-09: a line printed just
#: before a call reached the platform after it, dropped once its Esc or galaxia_kill had come).
_printing = threading.Lock()
_pipe: List[Any] = [-1, None]                  # the read end, its decoder


def _send(message: Dict[str, Any]) -> None:
    data = memoryview((json.dumps(message) + "\n").encode("utf-8"))
    with _lock:
        while data:
            data = data[os.write(_out[0], data):]


def _answers(pipe: Any) -> None:
    """Each answer to the call waiting on it; at the pipe's end, every call still waiting woken empty."""
    for line in pipe:
        try:
            got = json.loads(line)
        except ValueError:
            continue
        waiting = _waiting.pop(got.get("id"), None) if isinstance(got, dict) else None
        if waiting is not None:
            waiting[1] = got
            waiting[0].set()
    _closed.append("the platform stopped answering this program's calls")
    for waiting in list(_waiting.values()):
        waiting[0].set()


def call(name: str, args: Optional[Dict[str, Any]] = None, **more: Any) -> Any:
    """Call the tool `name` (its MCP name: notes_read, executor_run, agents_list, ...) with `args` (and `more`), as
    you: what it answers (module doc), or ToolError."""
    given = dict(args or {})
    given.update(more)
    with _slots:
        if _closed:
            raise ToolError("{}: {}".format(name, _closed[0]))
        n = next(_ids)
        waiting: List[Any] = [threading.Event(), None]
        _waiting[n] = waiting
        for stream in (sys.stdout, sys.stderr):      # (Python's buffers into the pipe: not under `_printing`, which
            try:                                      # the relay takes to read it -- a full pipe waits on the relay)
                stream.flush()
            except (OSError, ValueError):
                pass
        with _printing:
            _printed()                                # (what it printed before the call, sent before it)
            _send({"id": n, "tool": name, "args": given})
        waiting[0].wait()
    got = waiting[1]
    if got is None:
        raise ToolError("{}: {}".format(name, _closed[0] if _closed else "no answer"))
    if "error" in got:
        raise ToolError(str(got["error"]))
    return _result(name, got.get("result") or {})


def _part(p: Dict[str, Any]) -> Any:
    if p.get("type") == "text":
        text = p.get("text") or ""
        if text[:1] in "{[":
            try:
                return json.loads(text)
            except ValueError:
                pass
        return text
    if p.get("type") == "image":
        return Image(p.get("mimeType") or "image/png", base64.b64decode(p.get("data") or ""))
    return p


def _result(name: str, result: Dict[str, Any]) -> Any:
    content = [p for p in result.get("content") or [] if isinstance(p, dict)]
    if result.get("isError"):
        said = "\n".join(p.get("text") or "" for p in content if p.get("type") == "text").strip()
        raise ToolError(said or "{}: failed".format(name))
    parts = [_part(p) for p in content]
    return parts[0] if len(parts) == 1 else (parts or None)


# ------------------------------------------------------------------ the tools, as functions

def _function(listed: Dict[str, Any], short: str) -> Callable[..., Any]:
    """The tool `listed` as a function named `short`, its help its description and schema's, taking its arguments
    as an ordinary Python signature: its required ones first, then the rest, each in the schema's order, by position
    or by name (galaxia.machine.run("ls"), write(path, content), list("src"), grep("TODO", "src")); too many, or one
    given twice, a TypeError."""
    name = listed["name"]
    schema = listed.get("inputSchema") or {}
    props: Dict[str, Any] = schema.get("properties") or {}
    hidden = {"at", "call"} if listed.get("kind") == MACHINE else set()     # the executor's own bookkeeping
    named = [k for k in props if k.isidentifier() and not keyword.iskeyword(k) and k not in hidden]
    required = set(schema.get("required") or [])
    order = [k for k in named if k in required] + [k for k in named if k not in required]

    def tool(*given: Any, **args: Any) -> Any:
        if len(given) > len(order):
            raise TypeError("{}() takes {} positional argument{} ({}), {} given".format(
                tool.__name__, len(order), "" if len(order) == 1 else "s", ", ".join(order) or "none", len(given)))
        for k, v in zip(order, given):
            if k in args:
                raise TypeError("{}() got {!r} twice".format(tool.__name__, k))
            args[k] = v
        missing = sorted(k for k in required if args.get(k) is None)
        if missing:
            raise TypeError("{}() needs {}".format(tool.__name__, ", ".join(missing)))
        return call(name, {k: v for k, v in args.items() if v is not None})

    params = [inspect.Parameter(k, inspect.Parameter.POSITIONAL_OR_KEYWORD,
                                default=inspect.Parameter.empty if k in required else None) for k in order]
    lines = [listed.get("description") or name, ""]
    for k in (p.name for p in params):
        about = props.get(k) or {}
        kind = about.get("type") or "any"
        lines.append("  {} ({}{}){}".format(k, kind, ", required" if k in required else "",
                                            ": " + about["description"] if about.get("description") else ""))
    lines.append("\n(the tool {})".format(name))
    setattr(tool, "__signature__", inspect.Signature(params))
    tool.__name__ = tool.__qualname__ = short if short.isidentifier() else name
    tool.__doc__ = "\n".join(lines)
    return tool


def _space(title: str, doc: str, fns: Dict[str, Callable[..., Any]], missing: str,
           full: Optional[Dict[str, str]] = None) -> types.ModuleType:
    """A set of tools as a module (help() lists each with what it takes); a name not one of them, AttributeError
    saying which are. `full`: a tool's full name (its MCP name, notes_add) -> its short one (add), a name it answers
    as well -- the one a model knows from its tool list, and writes as often as the short one -- and the error says
    both."""
    full = {f: s for f, s in (full or {}).items() if f != s and s in fns}
    space = types.ModuleType(title, doc)
    for short, fn in fns.items():
        fn.__module__ = title
        setattr(space, short, fn)
    setattr(space, "__all__", sorted(fns))                 # (what help() lists of it)

    def unknown(attr: str) -> Any:
        if attr in full:
            return fns[full[attr]]
        names = ", ".join(sorted(fns)) or "none you may call now"
        if full:
            names += " -- or by their full names: " + ", ".join(sorted(full))
        raise AttributeError("{} has no {!r} ({}): {}".format(title, attr, missing, names))
    setattr(space, "__getattr__", unknown)
    setattr(space, "__dir__", lambda: sorted(fns))
    return space


machine: types.ModuleType = _space("galaxia.machine", "Your machine's tools, through your executor.", {}, "no start yet")
agents: types.ModuleType = _space("galaxia.agents", "The other agents.", {}, "no start yet")
actors: types.ModuleType = agents                   # (its name before the rename)
_apps: Dict[str, types.ModuleType] = {}


def machine_tool(short: str) -> str:
    """The MCP name of your executor's tool `short` (run, read, ...); ToolError: you have none such."""
    for name, listed in _listed.items():
        if listed.get("kind") == MACHINE and listed.get("tool") == short:
            return name
    raise ToolError("your machine has no tool {!r}".format(short))


def app(name: str) -> types.ModuleType:
    """The app `name`'s tools you may call now, each a function: galaxia.app("notes").read(page="To dos") -- or by its
    full name, galaxia.app("notes").notes_read(page="To dos")."""
    if name not in _apps:
        known = sorted(_apps)
        raise ToolError("no app {!r} among those whose tools you may call now: {}".format(name, ", ".join(known) or
                                                                                         "none"))
    return _apps[name]


def sh(command: str, description: Optional[str] = None, cwd: Optional[str] = None, timeout: Optional[float] = None,
       env: Optional[Dict[str, Any]] = None, **more: Any) -> str:
    """Run a shell command (your executor's run, `more` its other arguments) and print what it printed -- with its
    exit code where it failed, or its id where it runs on past `timeout` -- for you to read; its output returned too.
    `description`: what it does, in a few words for the user (Chat's line for it). A command whose answer the program
    itself uses: galaxia.machine.run."""
    given = {"command": command, "description": description, "cwd": cwd, "timeout": timeout, "env": env, **more}
    got = call(machine_tool("run"), {k: v for k, v in given.items() if v is not None})
    if not isinstance(got, dict):
        print(got)
        return "" if got is None else str(got)
    output = str(got.get("output") or "")
    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    if got.get("running"):
        print("(still running as {0}: galaxia.machine.output({0!r}, after={1}) reads on)".format(got.get("id"),
                                                                                             got.get("next") or 0))
    elif got.get("code"):
        print("(exit code {})".format(got["code"]))
    return output


_signed = inspect.signature(sh)                             # (help() says it as it says a tool's: no annotations)
setattr(sh, "__signature__", _signed.replace(
    parameters=[q.replace(annotation=inspect.Parameter.empty) for q in _signed.parameters.values()],
    return_annotation=inspect.Signature.empty))


#: (2026-12-09) The platform's own word for answer_now (exec.ts's ANSWER_NOW): taken there, never routed to a tool.
ANSWER_NOW = "galaxia_answer_now"


def answer_now() -> Any:
    """Answer your galaxia_exec call now, with what the program printed so far (and the images it showed): the program
    runs on -- to its time limit, as before -- as your background task, and you are told when it ends, with what it
    printed after. Meanwhile galaxia_output(id) reads what it prints, galaxia_kill(id) stops it. -> {id, answered}.
    Once: asked again, nothing more. Refused (galaxia.ToolError) where too many of your programs already run on so
    (the platform's LIMITS.answered); anything shown after it is not shown."""
    return call(ANSWER_NOW, {})


#: (2026-12-09) The platform's own word for notify (exec.ts's NOTIFY).
NOTIFY = "galaxia_notify"


def notify(text: Any) -> Any:
    """Tell yourself `text` while the program runs on: once it answered (answer_now), a note in your conversation --
    the message that starts your next turn where yours is over, at most once a minute (notes within a minute are held
    and come together: {told: "held", within: seconds}); your turn going on, its next model call carries it. Before it
    answered, a line of its answer. -> {told}. The platform holds how many and how long (a galaxia.ToolError past
    them)."""
    return call(NOTIFY, {"text": text if isinstance(text, str) else str(text)})


def say(text: str, type: str = "progress_update") -> Any:
    """chat_say: tell the user `text` (`type` persistent_message or progress_update), shown in Chat when the program
    ends, beside its calls (the platform's records of them: DESIGN.md "Step 33", 7)."""
    return call(SAY, {"text": text, "type": type})


#: The images galaxia.show takes (the platform's agents/exec.ts's IMAGE_TYPES), known by their first bytes.
_MAGIC = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF87a", "image/gif"),
          (b"GIF89a", "image/gif"))


def _image_type(data: bytes) -> Optional[str]:
    for magic, kind in _MAGIC:
        if data.startswith(magic):
            return kind
    return "image/webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else None


#: An image galaxia.show takes past these is shrunk on your machine first (SHRINK): its bytes (the platform's
#: LIMITS.image, which the start gives: `_image_most`) and its longer side (the models' APIs refuse one past 8000 px);
#: shrunk to fit SHRUNK_TO px.
SIDE_MOST = 8000
SHRUNK_TO = 2000
_image_most = [5 * 1024 * 1024]
#: The command that shrinks an image on your machine: macOS's sips, else ImageMagick (magick, or convert) -- the file
#: (IMAGE_IN) to fit IMAGE_SIDE px, as IMAGE_FORMAT (png or jpeg), into a folder of its own; it prints the file's path.
SHRINK = r"""d=$(mktemp -d) || exit 1
out="$d/shown.$IMAGE_FORMAT"
if command -v sips >/dev/null 2>&1; then
  sips -s format "$IMAGE_FORMAT" -Z "$IMAGE_SIDE" "$IMAGE_IN" --out "$out" >/dev/null 2>&1 || { rm -rf "$d"; echo "sips could not read it"; exit 1; }
elif command -v magick >/dev/null 2>&1; then
  magick "$IMAGE_IN[0]" -resize "${IMAGE_SIDE}x${IMAGE_SIDE}>" "$out" || { rm -rf "$d"; exit 1; }
elif command -v convert >/dev/null 2>&1; then
  convert "$IMAGE_IN[0]" -resize "${IMAGE_SIDE}x${IMAGE_SIDE}>" "$out" || { rm -rf "$d"; exit 1; }
else
  rm -rf "$d"; echo "it has neither sips nor ImageMagick"; exit 3
fi
printf '%s' "$out"
"""


def _image_size(data: bytes, kind: Optional[str]) -> Optional[Tuple[int, int]]:
    """An image's width and height, from its first bytes; None where they don't say."""
    try:
        if kind == "image/png" and data[12:16] == b"IHDR":
            return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        if kind == "image/gif":
            return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
        if kind == "image/jpeg":
            i = 2
            while i + 9 < len(data) and data[i] == 0xFF:
                marker = data[i + 1]
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
                i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
        if kind == "image/webp":
            chunk = data[12:16]
            if chunk == b"VP8 ":
                return (int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF)
            if chunk == b"VP8L":
                bits = int.from_bytes(data[21:25], "little")
                return 1 + (bits & 0x3FFF), 1 + ((bits >> 14) & 0x3FFF)
            if chunk == b"VP8X":
                return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
    except (IndexError, ValueError):
        pass
    return None


def _shrunk(where: str, kind: str, size: Optional[Tuple[int, int]]) -> Tuple[bytes, str]:
    """The image at `where` on your machine shrunk there (SHRINK) to fit SHRUNK_TO px -- a PNG kept a PNG, unless it
    is still too big, then a JPEG, as any other is -> (its bytes, its type). ToolError where it cannot be."""
    side = min(SHRUNK_TO, max(size)) if size else SHRUNK_TO
    for form in (["png", "jpeg"] if kind == "image/png" else ["jpeg"]):
        got = call(machine_tool("run"), {"command": SHRINK, "env": {"IMAGE_IN": where, "IMAGE_SIDE": str(side),
                                                                     "IMAGE_FORMAT": form},
                                         "description": "Shrink an image to show it"})
        out = str(got.get("output") or "").strip() if isinstance(got, dict) else ""
        if not isinstance(got, dict) or got.get("code") != 0 or not out:
            raise ToolError("it could not be shrunk on your machine: {}".format(out or "the command failed"))
        try:
            read = call(machine_tool("read"), {"path": out})
        finally:
            call(machine_tool("remove"), {"path": os.path.dirname(out), "recursive": True})
        if not isinstance(read, dict) or not isinstance(read.get("content"), str):
            raise ToolError("the shrunk image did not read as a file")
        content = read["content"]
        data = base64.b64decode(content) if read.get("encoding") == "base64" else content.encode("utf-8")
        if len(data) <= _image_most[0] or form == "jpeg":
            return data, "image/" + form
    raise ToolError("it could not be shrunk on your machine")


def show(image: Any, mime: Optional[str] = None) -> None:
    """Show yourself an image (PNG, JPEG, GIF or WebP): it comes back to you with what the program printed, as an image
    you see. `image` a path on your machine -- read through galaxia.machine.read -- its bytes, or a galaxia.Image (a
    tool's). One past the bytes an image may be, or SIDE_MOST px on a side, is shrunk on your machine (SHRINK: sips,
    else ImageMagick) to fit SHRUNK_TO px first, and said; where it cannot be, the platform holds how many and how big
    (an image past them is said in what comes back instead). Not an image of those types, a ValueError; a read
    refused, a galaxia.ToolError."""
    where: Optional[str] = None
    cut = 0
    if isinstance(image, Image):
        data, kind = image.data, mime or image.mime
    elif isinstance(image, (bytes, bytearray)):
        data = bytes(image)
        kind = mime or _image_type(data)
    elif isinstance(image, (str, os.PathLike)):
        where = os.fspath(image)
        got = call(machine_tool("read"), {"path": where})
        if not isinstance(got, dict) or not isinstance(got.get("content"), str):
            raise ToolError("galaxia.show: {} did not read as a file".format(where))
        cut = int(got.get("cut") or 0)
        content = got["content"]
        data = base64.b64decode(content) if got.get("encoding") == "base64" else content.encode("utf-8")
        kind = mime or _image_type(data)
    else:
        raise TypeError("galaxia.show: a path, bytes or a galaxia.Image, not {}".format(type(image).__name__))
    if kind not in [k for _, k in _MAGIC] + ["image/webp"]:
        raise ValueError("galaxia.show: not a PNG, JPEG, GIF or WebP image")
    size = _image_size(data, kind)
    if cut or len(data) > _image_most[0] or (size is not None and max(size) > SIDE_MOST):
        before = ("{}x{} px, ".format(*size) if size else "") + "{} bytes".format(len(data) + cut)
        try:
            if where is None:                         # (its bytes, put on your machine to be shrunk there)
                made = call(machine_tool("run"), {"command": "mktemp -d",
                                                  "description": "Make a folder to shrink an image in"})
                folder = str(made.get("output") or "").strip() if isinstance(made, dict) else ""
                if not folder:
                    raise ToolError("no folder to shrink it in on your machine")
                try:
                    call(machine_tool("write"), {"path": folder + "/image", "encoding": "base64",
                                                 "content": base64.b64encode(data).decode("ascii")})
                    data, kind = _shrunk(folder + "/image", kind, size)
                finally:
                    call(machine_tool("remove"), {"path": folder, "recursive": True})
            else:
                data, kind = _shrunk(where, kind, size)
            print("(galaxia.show: shrunk to fit {} px, from {})".format(SHRUNK_TO, before))
        except ToolError as exc:
            if cut:
                raise ValueError("galaxia.show: {} is larger than one read shows ({} bytes past it), and {}".format(
                    where, cut, exc)) from None
            # (not shrunk: sent as it is, the platform's limits said in what comes back)
    _send({"show": {"mime": kind, "data": base64.b64encode(data).decode("ascii")}})


def tools() -> List[str]:
    """The MCP names of every tool you may call from this program."""
    return sorted(_listed)


def _given(listed_tools: List[Dict[str, Any]]) -> None:
    """The tools the start lists, as galaxia.app(...), galaxia.machine and galaxia.agents (galaxia.actors)."""
    global machine, agents, actors
    by_app: Dict[str, Dict[str, Callable[..., Any]]] = {}
    full_names: Dict[str, Dict[str, str]] = {}              # an app's tools' full names -> their short ones
    mine: Dict[str, Callable[..., Any]] = {}
    theirs: Dict[str, Callable[..., Any]] = {}
    for listed in listed_tools:
        name = listed.get("name")
        if not isinstance(name, str):
            continue
        _listed[name] = listed
        kind = listed.get("kind")
        if kind == APP and listed.get("app"):
            short = str(listed.get("tool") or name)
            by_app.setdefault(str(listed["app"]), {})[short] = _function(listed, short)
            full_names.setdefault(str(listed["app"]), {})[name] = short
        elif kind == MACHINE and listed.get("tool"):
            mine[str(listed["tool"])] = _function(listed, str(listed["tool"]))
            if listed.get("tool") == "run":
                mine["sh"] = sh                                 # (the library's own, over run)
        prefix = next((p for p in (AGENTS, ACTORS) if name.startswith(p)), None)
        if kind in (AGENT, APP) and prefix:                    # (step 37.2: the galaxia app's agents_* too)
            theirs.setdefault(name[len(prefix):], _function(listed, name[len(prefix):]))
    for name, fns in by_app.items():
        _apps[name] = _space("galaxia.app({!r})".format(name), "The tools of the app {}.".format(name), fns,
                             "not its tool", full_names.get(name))
    machine = _space("galaxia.machine", "Your machine's tools, through your executor.", mine,
                     "not your executor's tool" if mine else "you have no executor")
    agents = _space("galaxia.agents", "The other agents (the agents_* tools).", theirs, "not an agent call")
    actors = agents


# ------------------------------------------------------------------ the run

#: The filter's syscalls, by machine: (its audit arch, the calls that start a process, clone, clone3).
_SYSCALLS = {
    "x86_64": (0xC000003E, (57, 58, 59, 322), 56, 435),        # fork, vfork, execve, execveat
    "aarch64": (0xC00000B7, (221, 281), 220, 435),             # execve, execveat (no fork, no vfork)
}


def _no_processes() -> None:
    """Linux: a seccomp filter refusing every new process (fork, vfork, execve, execveat, and a clone that is not a
    thread's) -- a thread still starts (clone3 refused ENOSYS, so the C library falls back to clone, which a thread's
    CLONE_THREAD lets through). Every other machine's calls killed. Not Linux: nothing here (seatbelt refuses them)."""
    if not sys.platform.startswith("linux"):
        return
    import ctypes
    import platform
    machine_name = {"amd64": "x86_64", "arm64": "aarch64"}.get(platform.machine(), platform.machine())
    if machine_name not in _SYSCALLS:
        raise OSError("no filter for starting processes on {}".format(platform.machine()))
    arch, starts, clone, clone3 = _SYSCALLS[machine_name]
    ld, jeq, jge, jset, ret = 0x20, 0x15, 0x35, 0x45, 0x06          # BPF_LD|W|ABS, JMP|JEQ|K, JMP|JGE|K, JMP|JSET|K
    allow, kill, errno_ = 0x7FFF0000, 0x80000000, 0x00050000
    eperm, enosys, clone_thread = 1, 38, 0x00010000
    code = [(ld, 0, 0, 4), (jeq, 1, 0, arch), (ret, 0, 0, kill), (ld, 0, 0, 0)]
    if machine_name == "x86_64":
        code += [(jge, 0, 1, 0x40000000), (ret, 0, 0, kill)]          # the x32 ABI's calls
    for nr in starts:
        code += [(jeq, 0, 1, nr), (ret, 0, 0, errno_ | eperm)]
    code += [(jeq, 0, 1, clone3), (ret, 0, 0, errno_ | enosys)]
    code += [(jeq, 0, 3, clone), (ld, 0, 0, 16), (jset, 1, 0, clone_thread), (ret, 0, 0, errno_ | eperm)]
    code += [(ret, 0, 0, allow)]

    class Filter(ctypes.Structure):
        _fields_ = [("code", ctypes.c_ushort), ("jt", ctypes.c_ubyte), ("jf", ctypes.c_ubyte), ("k", ctypes.c_uint)]

    class Program(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(Filter))]

    filters = (Filter * len(code))(*[Filter(*c) for c in code])
    program = Program(len(code), filters)
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
    if libc.prctl(38, 1, 0, 0, 0) != 0:                                 # PR_SET_NO_NEW_PRIVS
        raise OSError(ctypes.get_errno(), "no_new_privs")
    if libc.prctl(22, 2, ctypes.addressof(program), 0, 0) != 0:         # PR_SET_SECCOMP, SECCOMP_MODE_FILTER
        raise OSError(ctypes.get_errno(), "seccomp")


class NotHere(Exception):
    """A folder a program listed (os.scandir: os.walk, pathlib's glob and rglob, glob.glob) that its sandbox does not
    hold -- none of your files is there. Not an OSError: those take one for an empty folder and go on, so a walk of
    your folder found nothing, said nothing, and the program went on as if it were empty."""


#: What a program is told where it reaches for a path its sandbox does not hold.
NOT_HERE = ("{path}: not in this program's sandbox -- a program starts in an empty folder of its own and has none of "
            "your files; read, list and search them with galaxia.machine (read, list, grep, run)")
_probing = threading.local()
#: The errors of a path the sandbox does not hold: not there (as the sandbox shows it), or not to be read.
_NOT_THERE = (errno.ENOENT, errno.EACCES, errno.EPERM)


def _files_here() -> None:
    """An audit hook (sys.addaudithook: a program can't take it off) on Python's os.scandir, os.listdir and open,
    whatever calls them: the call made once more with the hook off, and where that fails, its OSError raised in
    NOT_HERE's words -- os.scandir's as NotHere. What the call can reach -- its own folder, Python's library, whatever
    the sandbox lets it read -- goes on untouched; a file opened to write is left to fail as it does (loudly), and a
    FIFO is opened without waiting. And a pathlib Path's glob and rglob of a folder not there: NotHere."""
    def tried(event: str, args: tuple) -> None:
        path = args[0] if args else None
        if isinstance(path, int):
            return                                    # an open file descriptor: nothing named
        if event == "os.scandir":
            os.scandir(path if path is not None else ".").close()
        elif event == "os.listdir":
            os.listdir(path if path is not None else ".")
        elif path is not None:
            mode, flags = (list(args[1:]) + [None, None])[:2]
            if isinstance(mode, str) and any(m in mode for m in "wax+"):
                return
            if isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
                return
            os.close(os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)))

    def hook(event: str, args: tuple) -> None:
        if event not in ("os.scandir", "os.listdir", "open") or getattr(_probing, "on", False):
            return
        _probing.on = True
        try:
            tried(event, args)
        except OSError as exc:
            if exc.errno not in _NOT_THERE:
                return                                # (a file listed as a folder, and the like: as it was)
            named = args[0] if args and isinstance(args[0], (str, bytes, os.PathLike)) else "."
            words = NOT_HERE.format(path=os.fsdecode(named))
            if event == "os.scandir":
                raise NotHere(words) from None
            raise type(exc)(exc.errno, words) from None
        except Exception:  # noqa: BLE001 - a call this can't try again is left as it is
            return
        finally:
            _probing.on = False
    sys.addaudithook(hook)
    import pathlib                                    # Python before 3.12: a Path's glob of a folder not there looks
    for name in ("glob", "rglob"):                    # first and lists nothing -- no os.scandir for the hook to see
        def checked(self, *args, _globbed=getattr(pathlib.Path, name), **kwargs):
            if not os.path.exists(self):
                raise NotHere(NOT_HERE.format(path=os.fspath(self)))
            return _globbed(self, *args, **kwargs)
        setattr(pathlib.Path, name, checked)


def _site_builtins() -> None:
    """help(), exit() and quit(), which `site` gives Python's builtins and -S leaves out."""
    import builtins
    import _sitebuiltins
    setattr(builtins, "help", _sitebuiltins._Helper())
    setattr(builtins, "exit", _sitebuiltins.Quitter("exit", "Ctrl-D (i.e. EOF)"))
    setattr(builtins, "quit", _sitebuiltins.Quitter("quit", "Ctrl-D (i.e. EOF)"))


def _program_trace(exc: BaseException) -> str:
    """A failure as the program's traceback: its own lines, not this run's or the library's."""
    shown = traceback.TracebackException.from_exception(exc)
    shown.stack = traceback.StackSummary.from_list([f for f in shown.stack if f.filename == "<program>"])
    return "".join(shown.format())


def _printed() -> bool:
    """What the program printed so far, its pipe read to empty, sent on as {"print"} messages -> whether the pipe is at
    its end. Under `_printing`; never writing to the pipe (a full one waits on this read)."""
    read_end, decode = _pipe
    if read_end < 0:
        return False
    while True:
        try:
            chunk = os.read(read_end, 65536)
        except BlockingIOError:                       # (nothing more printed yet)
            return False
        text = decode.decode(chunk, final=not chunk)
        if text:
            _send({"print": text})
        if not chunk:
            return True


def _prints() -> None:
    """What the program prints (its fds 1 and 2), sent on as {"print"} messages, as it comes."""
    import select
    while True:
        select.select([_pipe[0]], [], [])
        with _printing:
            if _printed():
                return


def _main() -> int:
    _out[0] = os.dup(1)                               # the platform's line, kept apart from what the program prints
    answers = open(ANSWERS, "rb", closefd=False)
    first = answers.readline()
    try:
        start = json.loads(first)["start"]
        _no_processes()
    except Exception as exc:  # noqa: BLE001 - nothing runs with a process allowed: said, and the run ends
        _send({"print": "galaxia_exec: the program was not started: {}\n".format(exc)})
        return 70
    import codecs
    read_end, write_end = os.pipe()
    os.dup2(write_end, 1)
    os.dup2(write_end, 2)
    os.close(write_end)
    os.set_blocking(read_end, False)                  # (read to empty by `_printed`, the relay waiting in select)
    _pipe[:] = [read_end, codecs.getincrementaldecoder("utf-8")("replace")]
    sys.stdout.reconfigure(line_buffering=True)       # type: ignore[attr-defined] - each line on as it is printed
    printing = threading.Thread(target=_prints, name="galaxia prints", daemon=True)
    printing.start()
    threading.Thread(target=_answers, args=(answers,), name="galaxia answers", daemon=True).start()
    _given(start.get("tools") or [])
    if isinstance(start.get("image"), int) and start["image"] > 0:
        _image_most[0] = start["image"]               # (the platform's LIMITS.image: an image past it is shrunk)
    _site_builtins()
    _files_here()
    code = _run(str(start.get("code") or ""))
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (OSError, ValueError):
            pass
    os.close(1)
    os.close(2)
    printing.join(5)                                  # (all it printed sent on, before the run ends)
    return code


def _run(source: str) -> int:
    """The program run, its exit code: 1 for its failure, printed as its own traceback."""
    linecache.cache["<program>"] = (len(source), None, source.splitlines(True), "<program>")
    # its tools' object by both its names: `lighthouse`, since the rename to Lighthouse (what an agent launched since is
    # told), and `galaxia` (what one launched before was) -- the same module, `import`ed by either too
    me = sys.modules[__name__]
    sys.modules.setdefault("lighthouse", me)
    space: Dict[str, Any] = {"__name__": "__main__", "__builtins__": __builtins__, "galaxia": me, "lighthouse": me}
    try:
        exec(compile(source, "<program>", "exec"), space)
    except SystemExit as exc:
        if isinstance(exc.code, str):
            print(exc.code)
        return exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except BaseException as exc:  # noqa: BLE001 - the program's failure, as its traceback
        print(_program_trace(exc), end="")
        return 1
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import galaxia                                    # this file again, as the module `galaxia` the program imports
    os._exit(galaxia._main())                         # (its fds 1 and 2 closed: no flush at exit to fail on them)
