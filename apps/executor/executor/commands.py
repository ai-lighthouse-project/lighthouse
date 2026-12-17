"""The executor's commands (DESIGN.md, "Step 23", 4): each a process of the supervisor's, started by the backend as
the supervisor's client of its own (`client: true` in the backend's spec: LIGHTHOUSE_SUPERVISOR and
LIGHTHOUSE_SUPERVISOR_TOKEN in its environment) -- so a command runs on while the backend restarts or its link drops,
its output kept in its ring until read, its exit until collected; the backend keeps nothing of them that the
supervisor does not (each command's labels say what it was started as).

    run {command, cwd?, env?, timeout?, background?, stdin?, tty?, cols?, rows?, shown?, followed?, call?}
        `bash -lc <command>` -- its login profile read once, not each time (shells.py) -- in `cwd` (the instance's
        folder by default; a relative one from it), its environment the
        backend's own (less the supervisor's word to it) with `env` over it (a null: unset), its own process group,
        its output (stdout and stderr) a ring; its stdin a pipe `input` writes to (`stdin`; by default a background
        command's), else none -- or, `tty`, a terminal of its own (the supervisor's: `cols` x `rows`, COLS x ROWS by
        default) for a program that wants one: its output what it draws there (escape codes and all), `input` its
        keys (its end of input Ctrl-D, "\u0004": a terminal's input is not closed); `shown`, the command as the agent gave it where `command` wraps it (a translation's
        own lines around it), what its labels, records and the note of its end say. Waited for up to `timeout` s (TIMEOUT; MOST_TIMEOUT at most) -> {id, output, code,
        seconds, cut?} once it ended within it; {id, output, next, running: true, cut?} if it runs on -- or,
        `background`, at once: {id, output: "", next: 0, running: true}. `followed`: its caller reads it to its end
        itself (`output`: Codex's exec-server follows each of its processes), so its agent is told nothing of its end
    output {id, after?, wait?}
        what it printed after byte `after` (0: from its start), waiting up to `wait` s (MOST_WAIT at most) for some
        -> {id, output, next, running, code?, cut?}: `next`, where to read on from; `code` once it ended and all it
        printed is read; `cut`, bytes lost before what is shown (the ring keeps its last KEEP bytes)
    input {id, text, end?}  `text` to its stdin; `end`: its stdin closed after -> {id}
    stop {id}               its process group told to stop (TERM; KILL after STOP_WAIT s) -> {id, code}
                            -- `input` and `stop` asked by an agent: only a command its own channel started, another
                            agent's refused as no command is (`_own`, 2026-12-08); the user's and the platform's (no
                            agent asking: a panel, Monitor, closed_commands.ts) any of the instance's
    stop_agent {agents}     every command of the instance that agent (its ids) started and that still runs, stopped,
                            its end recorded and told no one -- the platform's, as that agent is closed; never
                            another agent's -> {stopped: [{id, code}]}
    running {agents?}       every command of the instance the agent asking started and that still runs -- asked by
                            no agent (the platform), those of the agents `agents` names; never another agent's ->
                            {commands: [{id, command, cwd, started, seconds, background, call}]}, the oldest first
                            (the platform's lighthouse_running and lighthouse_kill, and a program's end: its commands found
                            by their `call`)

A `run` given the agent's `call` (its tool call's id) is ASKED AGAIN safely: the same call of the same agent, of the same
command, answers the command it started -- waited for again while it runs, its answer as it was once it ended (kept KEPT_ANSWERED s)
-- and starts no other. So a translation whose call was cut off with its machine's link (the command running on
there) asks again once the machine is back, and gets the command's output.

`output` is at most OUTPUT_MOST bytes of text; a `run` waited for shows the last OUTPUT_MOST of all it printed (`cut`
the bytes left out before them). A command ended and read through is recorded (`executor.ran`) once (its label
`recorded`); a foreground one's process forgotten (collected) once answered, a background one's an hour after it is
recorded. An id names a command of the instance asking only.

A command LEFT RUNNING -- started in the background, or still running when `run` stopped waiting -- is watched
(`_watch`: the supervisor's `wait`, on a thread of its own): its end recorded as it comes, and the agent that ran it
told in its conversation (records.ran's note), as a harness tells its model of its own background command's end --
but one its caller follows itself (`followed`), whose end it reads."""
import hashlib
import os
import secrets
import shutil
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from lighthouse_app import LighthouseError, Gone, Invalid, NotFound, Refused

from lighthouse.core.clients import supervisor as sv

from . import places, records, shells

TIMEOUT = 120.0            # a command waited for this long, by default
MOST_TIMEOUT = 600.0       # and at most this long
MOST_WAIT = 60.0           # an `output` waits at most this long for something
KEEP = 1 << 20             # the bytes of a command's output its ring keeps
OUTPUT_MOST = 256 * 1024   # the most bytes of output one answer shows
STOP_WAIT = 3.0            # a command told to stop: how long before it is killed
WATCH_WAIT = 600.0         # a command left running: each `wait` for its end, again until it ends
KEPT_EXITED = 3600.0       # a background command recorded: how long it is kept before it is collected
KEPT_ANSWERED = 300.0      # a `run`'s answer, kept for its call asked again (module doc)
LABEL = "executor"         # its labels' mark: {"executor": "command", ...}
COLS, ROWS = 120, 40       # a command's terminal (`tty`), by default

_CUT_LEAD = {2: 0xC0, 3: 0xE0, 4: 0xF0}


def text_of(data: bytes, final: bool) -> Tuple[str, int]:
    """`data` as text; while more may follow (not `final`), a UTF-8 character cut at its end held back for the next
    read -> (text, the bytes it used)."""
    used = len(data)
    if not final:
        for back in range(1, min(4, len(data)) + 1):
            b = data[-back]
            if b & 0xC0 == 0x80:                   # a continuation byte: its lead is further back
                continue
            need = 1 if b < 0x80 else 2 if b & 0xE0 == 0xC0 else 3 if b & 0xF0 == 0xE0 else 4 if b & 0xF8 == 0xF0 \
                else 1
            if need > back:
                used = len(data) - back
            break
    return data[:used].decode("utf-8", "replace"), used


def from_environment() -> Callable[[], "sv.Client"]:
    """What connects to the supervisor that started this process, as its client (its environment's LIGHTHOUSE_SUPERVISOR
    and LIGHTHOUSE_SUPERVISOR_TOKEN, taken out of it: nothing it starts is told them)."""
    found = sv.supervised()
    for k in sv.OWN:
        os.environ.pop(k, None)

    def connect() -> "sv.Client":
        if found is None:
            raise Refused("this executor was not started by a supervisor (its client: LIGHTHOUSE_SUPERVISOR, "
                          "LIGHTHOUSE_SUPERVISOR_TOKEN), so it runs no command -- the platform starts it so from phase "
                          "23.4")
        return sv.Client(*found)
    return connect


def line_mark(args: dict) -> str:
    """A `run`'s command line, marked (its sha256's first 16 hex digits): what tells a call asked again from another."""
    return hashlib.sha256(str(args.get("command") or "").encode("utf-8", "surrogatepass")).hexdigest()[:16]


def shown_of(args: dict) -> str:
    """A `run`'s command as its agent gave it: its `shown`, else the command line itself."""
    shown = args.get("shown")
    return shown if isinstance(shown, str) and shown.strip() else str(args.get("command") or "")


def user_environment() -> Dict[str, str]:
    """The user this backend runs as, as its login would say it: HOME, USER, LOGNAME, SHELL (none: no entry)."""
    try:
        import pwd
        me = pwd.getpwuid(os.getuid())
    except (ImportError, KeyError):
        return {}
    got = {"HOME": me.pw_dir, "USER": me.pw_name, "LOGNAME": me.pw_name, "SHELL": me.pw_shell}
    return {k: v for k, v in got.items() if v}


def base_environment(environ: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """What a command's environment starts from: the backend's own, less what is the backend's alone -- the
    supervisor's word to it, the platform's marks for an app's Python (PYTHONUNBUFFERED, lighthouse_app's folder on
    PYTHONPATH). An agent's own environment, where it differs, comes as `run`'s `env` (the translations', 23.3). Who
    runs it -- HOME, USER, LOGNAME, SHELL -- from the user's own entry where the backend's has none: a backend on another
    machine is started with an environment of its own, the platform's few variables alone, and a login shell's profile
    reads $HOME."""
    env = sv.without_own(dict(os.environ if environ is None else environ))
    for k in ("LIGHTHOUSE_APP", "PYTHONUNBUFFERED", "LIGHTHOUSE_CLOCK_BEHIND"):
        env.pop(k, None)
    for k, v in user_environment().items():
        if not env.get(k):
            env[k] = v
    import lighthouse_app
    sdk = os.path.dirname(os.path.dirname(os.path.abspath(lighthouse_app.__file__)))
    kept = [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p and os.path.abspath(p) != sdk]
    if kept:
        env["PYTHONPATH"] = os.pathsep.join(kept)
    else:
        env.pop("PYTHONPATH", None)
    return env


def _terminal(args: dict) -> Optional[Dict[str, int]]:
    """`run`'s terminal, where `tty` asks for one: its size ({cols, rows}: COLS x ROWS by default) -> None: pipes."""
    if not args.get("tty"):
        for k in ("cols", "rows"):
            if args.get(k) is not None:
                raise Invalid(f"{k}: a terminal's size, with tty: true")
        return None
    size = {}
    for k, default in (("cols", COLS), ("rows", ROWS)):
        value = args.get(k)
        if value is None:
            value = default
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 1000:
            raise Invalid(f"{k}: the terminal's {'width in columns' if k == 'cols' else 'height in rows'}, 1 to 1000")
        size[k] = value
    return size


class Commands:
    """The commands of one backend: `connect()` gives a client of its supervisor (again, should the connection go);
    `environment`, what each command's environment starts from (base_environment's, by default)."""

    def __init__(self, connect: Callable[[], "sv.Client"], environment: Optional[Dict[str, str]] = None):
        self._connect = connect
        self._client: Optional[sv.Client] = None
        self._lock = threading.Lock()
        self.environment = base_environment() if environment is None else dict(environment)
        self._labels: Dict[str, Dict[str, Any]] = {}          # a command's labels, as started (or as listed)
        self._recording = threading.Lock()
        self._answered: Dict[Tuple[str, str, str, str], Tuple[float, Dict[str, Any]]] = {}   # a call's answer (module doc)
        self._finishing = threading.Lock()
        self.bash = shutil.which("bash") or "/bin/bash"
        self.shells = shells.Snapshots(self.bash)               # (its login shell, taken once: shells.py)

    # -- the supervisor

    def client(self) -> "sv.Client":
        with self._lock:
            if self._client is None or self._client.lost is not None:
                try:
                    self._client = self._connect()
                except sv.Refused as exc:
                    raise Gone(f"the supervisor: {exc}") from None
            return self._client

    def close(self) -> None:
        """Its connection to the supervisor let go (its commands run on)."""
        with self._lock:
            client, self._client = self._client, None
        if client is not None:
            client.close()
        self.shells.close()

    def _call(self, fn: Callable[["sv.Client"], Any]) -> Any:
        """`fn(client)`, its supervisor's refusal raised as one (a command's that is no longer there: NotFound)."""
        try:
            return fn(self.client())
        except sv.Gone as exc:
            with self._lock:
                self._client = None
            raise Gone(f"the supervisor: {exc}") from None
        except sv.Refused as exc:
            text = str(exc)
            if text.startswith("no process"):
                raise NotFound(f"no such command ({text})") from None
            raise Refused(f"the supervisor: {text}") from None

    def _command(self, here, args: dict) -> Tuple[str, Dict[str, Any]]:
        """The command `args` names (`id`), the instance's -> (its id, its labels). NotFound: none of its."""
        cid = args.get("id")
        if not isinstance(cid, str) or not cid:
            raise Invalid("id: a command's id, as `run` gave it")
        got = self._labels.get(cid)
        if got is None:                                       # (started before this backend: its labels, listed)
            for p in self._call(lambda c: c.list()):
                labels = p.get("labels") or {}
                if labels.get(LABEL) == "command":
                    self._labels[p["name"]] = {**labels, "id": p["name"]}
            got = self._labels.get(cid)
        if got is None or got.get("instance") != here.instance.id:
            raise NotFound(f"{cid}: no command of this executor's")
        return cid, got

    # -- the tools

    def run(self, here, args: dict, caller) -> dict:
        command = args.get("command")
        if not isinstance(command, str) or not command.strip():
            raise Invalid("command: the command line, please")
        cwd = places.place(here, args.get("cwd") or places.folder_of(here) or os.getcwd(), what="cwd").path
        if not os.path.isdir(cwd):
            raise NotFound(f"{cwd}: no such folder to run in")
        env = dict(self.environment)
        for k, v in (args.get("env") or {}).items() if isinstance(args.get("env"), dict) else ():
            if v is None:
                env.pop(str(k), None)
            else:
                env[str(k)] = str(v)
        timeout = args.get("timeout")
        timeout = TIMEOUT if timeout is None else max(0.01, min(float(timeout), MOST_TIMEOUT))
        background = bool(args.get("background"))
        stdin = bool(args.get("stdin", background))
        tty = _terminal(args)
        self._sweep(here)
        asked = self._asked(here, args, caller)
        if asked is not None:
            again = self._again(here, asked, timeout, background)
            if again is not None:
                return again
        name = f"executor-{secrets.token_hex(6)}"
        labels = {LABEL: "command", "instance": here.instance.id, "command": shown_of(args)[:2000], "cwd": cwd,
                  "background": background, "started": time.time(), "channel": getattr(caller, "channel", None),
                  "call": records.call_id(args), "line": line_mark(args), "followed": bool(args.get("followed")),
                  **({"tty": True} if tty else {})}
        argv, env = self.shells.argv(command, env, cwd)          # (`bash -lc`, its profile read once: shells.py)
        spec = {"name": name, "argv": argv, "env": env, "cwd": cwd,
                **({"terminal": tty} if tty else {"stdin": "pipe" if stdin else "null"}),
                "output": "ring", "keep": KEEP, "restart": "never", "stop_wait": STOP_WAIT, "labels": labels}
        began = time.monotonic()
        self._call(lambda c: c.start(spec))
        self._labels[name] = {**labels, "id": name}
        if background:
            self._watch(here, name)
            return {"id": name, "output": "", "next": 0, "running": True}
        code = self._call(lambda c: c.wait(name, timeout))
        if code is None:                                      # runs on: what it printed so far
            return self._running(here, name)
        return self._finish(here, name, code, time.monotonic() - began, asked)

    def _running(self, here, name: str) -> dict:
        """A command left running, watched from now: what it printed so far."""
        self._watch(here, name)
        text, end, cut = self._read(name, 0, False)
        return {"id": name, "output": text, "next": end, "running": True, **({"cut": cut} if cut else {})}

    def _finish(self, here, name: str, code: int, seconds: float, asked: Optional[Tuple[str, str, str, str]]) -> dict:
        """A command waited for, ended: all it printed, recorded once, forgotten -> its answer (kept for its call
        asked again; a second asker of the same call is given the first's)."""
        with self._finishing:
            kept = self._answered.get(asked) if asked is not None else None
            if kept is not None:
                return kept[1]
            text, end, cut = self._read(name, 0, True)
            labels = self._labels.get(name) or {"id": name}
            with self._recording:
                if not labels.get("recorded"):
                    labels["recorded"] = time.time()
                    records.ran(here, labels, code, seconds)
            self._forget(name)
            answer = {"id": name, "output": text, "code": code, "seconds": round(seconds, 3),
                      **({"cut": cut} if cut else {})}
            if asked is not None:
                self._answered[asked] = (time.time(), answer)
            return answer

    # -- a call asked again (module doc)

    @staticmethod
    def _asked(here, args: dict, caller) -> Optional[Tuple[str, str, str, str]]:
        """The call a `run` answers, where its agent gave one: (instance, channel, call, its command line's mark) -- the
        same call asking another command is another; else None."""
        call, channel = args.get("call"), getattr(caller, "channel", None)
        if isinstance(call, str) and call and isinstance(channel, str) and channel:
            return here.instance.id, channel, call, line_mark(args)
        return None

    def _again(self, here, asked: Tuple[str, str, str, str], timeout: float, background: bool) -> Optional[dict]:
        """The answer to a call asked before, or None: a new one. Its answer kept, else the command it started still
        kept (this backend's, or the supervisor's, listed with its labels) waited for again."""
        now = time.time()
        for k in [k for k, (at, _) in self._answered.items() if now - at > KEPT_ANSWERED]:
            self._answered.pop(k, None)
        kept = self._answered.get(asked)
        if kept is not None:
            return kept[1]
        name = self._started_for(asked)
        if name is None:
            return None
        if background:
            self._watch(here, name)
            return {"id": name, "output": "", "next": 0, "running": True}
        try:
            code = self._call(lambda c: c.wait(name, timeout))
        except LighthouseError:
            kept = self._answered.get(asked)               # (ended and answered under it: collected)
            if kept is not None:
                return kept[1]
            raise
        if code is None:
            return self._running(here, name)
        started = (self._labels.get(name) or {}).get("started")
        return self._finish(here, name, code, now - started if isinstance(started, (int, float)) else 0.0, asked)

    def _started_for(self, asked: Tuple[str, str, str, str]) -> Optional[str]:
        def matches(labels: Dict[str, Any]) -> bool:
            return (labels.get(LABEL) == "command" and
                    (labels.get("instance"), labels.get("channel"), labels.get("call"), labels.get("line")) == asked)
        for name, labels in list(self._labels.items()):
            if matches(labels):
                return name
        try:
            listed = self._call(lambda c: c.list())
        except LighthouseError:
            return None
        for p in listed:                                     # (started before this backend)
            labels = p.get("labels") or {}
            if matches(labels):
                self._labels.setdefault(p["name"], {**labels, "id": p["name"]})
                return p["name"]
        return None

    def output(self, here, args: dict, caller) -> dict:
        cid, labels = self._command(here, args)
        self._own(cid, labels, caller)          # (another agent's: none, as `input` and `stop` say)
        after = max(0, int(args.get("after") or 0))
        wait = max(0.0, min(float(args.get("wait") or 0), MOST_WAIT))
        data, start, end, reset, code = self._call(lambda c: c.output(cid, after, wait, OUTPUT_MOST))
        text, used = text_of(data, code is not None)
        cut = (start - after) if start > after else 0
        out = {"id": cid, "output": text, "next": start + used, "running": code is None,
               **({"cut": cut} if cut else {}), **({"code": code} if code is not None else {})}
        if code is not None:
            self._ended(here, labels, code)
        return out

    @staticmethod
    def _own(cid: str, labels: Dict[str, Any], caller) -> None:
        """`output`, `input` and `stop` asked by an agent (`caller`'s channel): the command `cid` must be one it
        started -- another agent's, in an executor they share, refused as no command is (NotFound, `_command`'s words),
        so an id says nothing of whose it is. Asked by no agent (the user's panel, the platform): any of the instance's."""
        asking = getattr(caller, "channel", None)
        if asking is not None and labels.get("channel") != asking:
            raise NotFound(f"{cid}: no command of this executor's")

    def input(self, here, args: dict, caller) -> dict:
        cid, labels = self._command(here, args)
        self._own(cid, labels, caller)
        text = args.get("text")
        if text is not None and not isinstance(text, str):
            raise Invalid("text: what to write to its input")
        if args.get("end") and labels.get("tty"):
            raise Invalid("end: a command in a terminal has no input to close -- type its end-of-input instead "
                          "(text \"\\u0004\", Ctrl-D), or stop it")
        if text:
            self._call(lambda c: c.input(cid, text.encode("utf-8")))
        if args.get("end"):
            self._call(lambda c: c.close_input(cid))
        return {"id": cid}

    def stop(self, here, args: dict, caller) -> dict:
        cid, labels = self._command(here, args)
        self._own(cid, labels, caller)
        self._call(lambda c: c.stop(cid, STOP_WAIT))
        code = self._call(lambda c: c.wait(cid, STOP_WAIT + 5))
        if code is not None:
            self._ended(here, labels, code)
        return {"id": cid, "code": code}

    def stop_agent(self, here, args: dict, caller) -> dict:
        """Every command of this instance that the agent `agents` names (its ids) started and that still runs, stopped
        (each its whole process group) -- the platform's call as that agent is closed (its agents/closed_commands.ts),
        never another agent's, in an executor it shares; an agent calling it may name itself alone. Its end recorded
        (`executor.ran`, which ends the task the agent's state has of it), and nothing told the agent: no note that
        would wake it again. -> {stopped: [{id, code}]}."""
        agents = args.get("agents")
        if not isinstance(agents, list) or not agents or not all(isinstance(a, str) and a for a in agents):
            raise Invalid("agents: the agent's ids, a list")
        asking = getattr(caller, "channel", None)
        if asking is not None and any(a != asking for a in agents):
            raise Refused("stop_agent: an agent may name only itself")
        mine = []
        for p in self._call(lambda c: c.list()):
            labels = p.get("labels") or {}
            if (labels.get(LABEL) == "command" and labels.get("instance") == here.instance.id
                    and labels.get("channel") in agents and p.get("state") in ("running", "stopping")):
                kept = self._labels.setdefault(p["name"], {**labels, "id": p["name"]})
                kept["left"] = False                   # (its watch, holding these labels, tells no one of its end)
                mine.append((p["name"], kept))
        stopped = []
        for name, labels in mine:
            try:
                self._call(lambda c: c.stop(name, STOP_WAIT))
                code = self._call(lambda c: c.wait(name, STOP_WAIT + 5))
            except NotFound:
                continue                                     # (ended meanwhile)
            if code is not None:
                self._ended(here, labels, code)
            stopped.append({"id": name, "code": code})
        return {"stopped": stopped}

    def running(self, here, args: dict, caller) -> dict:
        """The commands of this instance that the agent asking started and that still run -- asked by no agent (the
        platform), those of the agents `agents` names (their ids); an agent may name only itself, and never sees another
        agent's in an executor they share -> {commands: [{id, command, cwd, started, seconds, background, call}]}, the
        oldest first: `command` as its agent gave it (`shown`), `call` the id of the tool call that started it."""
        asking = getattr(caller, "channel", None)
        agents = args.get("agents")
        if agents is None and asking is not None:
            agents = [asking]
        if not isinstance(agents, list) or not agents or not all(isinstance(a, str) and a for a in agents):
            raise Invalid("agents: the agents' ids, a list (asked by no agent)")
        if asking is not None and any(a != asking for a in agents):
            raise Refused("running: an agent may name only itself")
        now, out = time.time(), []
        for p in self._call(lambda c: c.list()):
            labels = p.get("labels") or {}
            if (labels.get(LABEL) == "command" and labels.get("instance") == here.instance.id
                    and labels.get("channel") in agents and p.get("state") in ("running", "stopping")):
                started = labels.get("started")
                began = started if isinstance(started, (int, float)) else None
                out.append({"id": p["name"], "command": labels.get("command") or "", "cwd": labels.get("cwd"),
                            "started": began, "seconds": round(now - began, 1) if began is not None else None,
                            "background": bool(labels.get("background")), "call": labels.get("call")})
        out.sort(key=lambda c: c["started"] or 0.0)
        return {"commands": out}

    # -- what is kept

    def _read(self, name: str, after: int, ended: bool) -> Tuple[str, int, int]:
        """All a command printed after `after` that its ring holds -> (its last OUTPUT_MOST bytes as text, where it
        ends, the bytes left out before them: lost from the ring, or past OUTPUT_MOST)."""
        chunks: List[bytes] = []
        first: Optional[int] = None
        at = after
        while True:
            data, start, end, reset, code = self._call(lambda c: c.output(name, at, 1.0 if ended else 0.0))
            if first is None:
                first = start
            chunks.append(data)
            at = end
            if (code is not None) if ended else (not data):
                break
        blob = b"".join(chunks)
        skipped = (first or after) - after
        if len(blob) > OUTPUT_MOST:
            skipped += len(blob) - OUTPUT_MOST
            blob = blob[-OUTPUT_MOST:]
        text, used = text_of(blob, ended)
        return text, at - (len(blob) - used), skipped

    def _ended(self, here, labels: Dict[str, Any], code: int) -> None:
        """A command ended and read through: recorded once (`executor.ran`) -- one recording it, another asking waits
        till it is (its watch and a `stop` may both see it end)."""
        with self._recording:
            if labels.get("recorded"):
                return
            now = labels["recorded"] = time.time()
            try:
                self._call(lambda c: c.label(labels["id"], {"recorded": now}))
            except LighthouseError:
                pass
            started = labels.get("started")
            records.ran(here, labels, code, now - started if isinstance(started, (int, float)) else None)

    def _watch(self, here, name: str) -> None:
        """A command left running (module doc): its end recorded as it comes -- its agent told (`left`), unless its
        caller follows it itself (`followed`) -- on a thread of its own, waiting on the supervisor until it ends (or
        the supervisor or the command is gone)."""
        labels = self._labels.get(name)
        if labels is None:
            return
        labels["left"] = not labels.get("followed")

        def watching() -> None:
            while True:
                try:
                    code = self._call(lambda c: c.wait(name, WATCH_WAIT))
                except LighthouseError:
                    return
                if code is not None:
                    self._ended(here, labels, code)
                    return

        threading.Thread(target=watching, name=f"executor-watch-{name}", daemon=True).start()

    def _forget(self, name: str) -> None:
        try:
            self._call(lambda c: c.collect(name))
        except LighthouseError:
            pass
        self._labels.pop(name, None)

    def _sweep(self, here) -> None:
        """The instance's background commands ended: recorded, if not yet; forgotten an hour after."""
        try:
            listed = self._call(lambda c: c.list())
        except LighthouseError:
            return
        now = time.time()
        for p in listed:
            labels = p.get("labels") or {}
            if labels.get(LABEL) != "command" or labels.get("instance") != here.instance.id or p.get("state") != \
                    "exited":
                continue
            mine = self._labels.setdefault(p["name"], {**labels, "id": p["name"]})
            if not mine.get("recorded"):
                self._ended(here, mine, p.get("code"))
            elif now - float(mine["recorded"]) > KEPT_EXITED:
                self._forget(p["name"])
