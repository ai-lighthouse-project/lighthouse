"""A runner per agent (DESIGN.md, "The agent layer"; "Decisions": runners use threads with queues): one session's
process -- held by its driver, its terminal (drivers/terminal.py) or its agent run headless (drivers/headless.py) --
what the runtime keeps for it (the last answer typed from the page, a rename held for its turn's end, its latest
messages from Chat), and its COMMANDS: send, stop, answer, type, resize, rename, open its terminal, put it away, adopt,
discard -- each handed to it by the registry (registry.py) and run in order on the runner's own thread (`call`), the
caller waiting for its answer. One agent's slow step -- typing into a terminal that waits for its message box, starting
its process, waiting for the one before it to end -- holds up its own commands only. A key that stops a turn (Esc) is
no command: the registry gives it to the terminal at once (`type`), which holds it while the platform's own keys --
the commands that type, handed here and not done (`keys_ahead`) -- go in.

LOCKING. `lock` (re-entrant) guards the session's state: which drivers it has (`terminal`, `agent`), their flags and
the messages waiting for a turn (`agent.queue`), what is held for it (`answered`, `rename_held`). Its commands take it
around each change; the threads that read its process take it to record what they read -- a turn's end, the next
message sent, the process's end -- as sessions.py's one lock was taken before. What a command waits for (its terminal's
message box, the agent it ends to open a terminal, a terminal's end) it waits for without it, so its readers go on
meanwhile. What the page reads of it (the registry's `list`) is read without it, each field as it is then.
`_waiting` guards the queue of commands alone, never held while one runs.

Its thread starts with its first command and ends after IDLE_SECONDS with none; the next starts another. Closed (the
platform's end: `begin_close`, `finish_close`), it refuses what comes after, and what was waiting.
"""

import collections
import dataclasses
import contextlib
import hashlib
import math
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import threading
import uuid
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, TextIO, Tuple, TypeVar, cast

from lighthouse.agents.execution import harnesses
from lighthouse.agents.execution import handoff
from lighthouse.agents.execution.harnesses import driver as drive
from lighthouse.agents.model import harness_history
from lighthouse.agents.model.agent import Agent, Answered, GroupId, HarnessName, Listed, RunPhase, SentMessage, \
    UnsentMessage
from lighthouse.agents.model.ask import QUESTION, Asked, Choice
from lighthouse.agents.model.ports import Contributions, ToolServer
from lighthouse.agents.execution.runtime import actions, answers, claims, facts, launch, on_machine, panels, pending, run_tokens, \
    sessions
from lighthouse.core import home
from lighthouse.agents.execution.runtime.drivers import held
from lighthouse.agents.execution.runtime.drivers.headless import HeadlessAgent
from lighthouse.agents.execution.runtime.drivers.later import Later
from lighthouse.agents.execution.runtime.drivers.terminal import STOP_KEYS, Terminal
from lighthouse.agents.execution.harnesses.base import Box
from lighthouse.agents.execution.runtime.errors import NotAtBox, SessionError
from lighthouse.utils.terminal import ptys
from lighthouse.agents.execution.runtime import agents
from lighthouse.agents import db as store
from lighthouse.agents.log import SavedAfterWait

IDLE_SECONDS = 30.0                # a runner's thread with no command this long ends; the next command starts another
CLOSING = "the platform is closing"   # what a command refused at the platform's end says
TOOLS_WAIT = 10.0                  # how long a message waits for its run's MCP servers to list their tools before its log
#                                    (and Chat's waiting message) says what it waits for
TOOLS_GIVE_UP = 60.0               # ...and how long before it, and what is held behind it, is told not sent: never typed
#                                    into a run that does not have the tools it was launched with
                                   # long after its message box has the keys, its harness started (`_first_message`), then
                                   # goes without them
TOOLS_TAKEN = 0.2                  # once they have: how long the harness is given to take the list in
BOX_POLL = 0.25                    # how often a first message looks again for its terminal's message box, while a dialog has it
UNSEEN_NOTE = 15.0                 # a message waiting on a screen with neither a menu nor a box its harness's rules know,
                                   # its harness not started: noted in its log once after this long (`_at_started_box`)
SHOWN_ROWS, SHOWN_WIDTH = 4, 120   # what that note says of its screen: its last rows that are not blank, each cut to this
PANEL_SETTLE = 1.0                 # a screen no rule knows, met by a waiting message: unchanged this long before a panel is
#                                    made for it (panels.py) -- its harness started; PANEL_SETTLE_STARTING as it starts,
PANEL_SETTLE_STARTING = 5.0        # where a screen stands a while between two it draws
OPENED_THERE = "the reader opened it themselves (keys or a command typed into its terminal)"   # no panel: `_no_panel`
UNREAD = "its terminal shows something Lighthouse can't read: answer it in the terminal, then send again"   # why a message
#                                    held for a panel is not sent, where none could be made (`_no_panel_made`)
PANEL_MOST = 8                     # the screens of one terminal the model is asked about, at most
UNSENT_KEPT = 10                   # the messages it never gave its harness that Chat says (`unsent`), the newest kept
#: What came of a message the agent service before took and never said it gave, that service having ended without
#: letting go of its process (`_lost_since`): Chat's words. Whether it was typed just before is not known, so a resend
#: is no surprise duplicate.
LOST = "the agent service stopped while it was being sent; it may not have reached the agent"
LOST_BEFORE = 60.0                 # a send taken this long before its process started is one it may have been for
LOST_READ = 200                    # the newest sends' records read for it


def _rules(harness: Optional[HarnessName]) -> harnesses.Harness:
    """The harness `harness` names: SessionError where none here is."""
    h = harnesses.get(harness)
    if h is None:
        raise SessionError(f"no harness {harness} here")
    return h


def _ask_key(ask: "drive.Ask") -> str:
    """The key the platform records what a headless agent asks under (its `asked`, its answer's call): its driver's id
    for the request."""
    return f"headless:{ask.id}"


def _records(kept: Dict[str, Any], key: str) -> List[Dict[str, Any]]:
    """The objects of a kept file's list `key` (pending.py's): none where it holds none."""
    got = kept.get(key)
    items = cast(List[Any], got) if isinstance(got, list) else []
    return [cast(Dict[str, Any], e) for e in items if isinstance(e, dict)]


def _sender(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Who a kept message is from (model/sender.py's Sender): None, the user's own."""
    got = record.get("sender")
    return cast(Dict[str, Any], got) if isinstance(got, dict) else None


NOT_SENT = "not sent"              # what Chat says of a message stored as not sent with no reason kept (an older record)


def stored_unsent(group: Optional[str], session_id: str) -> Optional[List[UnsentMessage]]:
    """The messages the session's own records say were taken and not sent, as Chat says them (`unsent`): read, never
    acted on -- nothing is queued, typed or recorded from it. Each is a `chat_sending` and the `chat_sending` of the
    same cid that says it failed, paired by that cid alone (two messages with the same words are two), with its own
    text, time and sender, in the order they were SENT (their first records' order, whatever order they failed in),
    and its own reason where its record kept one -- else NOT_SENT, never another message's or the session's last
    error. As while it runs: the user's next message leaves the ones before it unsaid, and one a later record says
    was sent or stored is not said. The newest UNSENT_KEPT. [] is "read, and none"; None is "could not be read now"
    (no group known, no database, a read that failed): its caller asks again later, and takes it for nothing."""
    if not group:
        return None
    from lighthouse.agents.knowledge.agents import agent_records
    try:
        conn = store.group_db(group)
        if conn is None:
            return None
        try:
            facts = agent_records.facts_of(conn, session_id, ("chat_sending", "chat_sent", "chat_stored"), LOST_READ)
        finally:
            conn.close()
    except sqlite3.Error:
        return None
    sending: Dict[str, Dict[str, Any]] = {}
    order: Dict[str, int] = {}                                  # each send's place among the sends, by its first record
    out: List[UnsentMessage] = []
    for kind, p in facts:
        cid = str(p.get("cid") or "")
        if not cid:
            continue
        if kind != "chat_sending":                              # sent, or stored by its harness: not "not sent"
            out = [u for u in out if u.cid != cid]
        elif not p.get("failed"):
            if _sender(p) is None:                              # the user's next message: those before it were had
                out = []
            sending[cid] = p
            order.setdefault(cid, len(order))
        else:
            first = sending.get(cid)
            text = str((first or {}).get("text") or "").strip()
            if first is None or not text or any(u.cid == cid for u in out):
                continue
            why = str(p.get("why") or "").strip()
            at = first.get("at")
            out.append(UnsentMessage(cid=cid, text=text, at=float(at) if isinstance(at, (int, float)) else 0.0,
                                     why=(why if why.startswith(NOT_SENT) or why == LOST else f"{NOT_SENT}: {why}")
                                     if why else NOT_SENT, sender=_sender(first)))
    out.sort(key=lambda u: order.get(u.cid or "", 0))           # (as sent, not as each was found to have failed)
    return out[-UNSENT_KEPT:]


TOOL_NAMES = {"ag-apps": "Lighthouse's tools"}     # a tool server as Chat names it, by its name among the contributions


def tools_named(servers: Sequence[ToolServer]) -> str:
    """Tool servers as Chat says them: by name, the application's own gateway as what it is."""
    return ", ".join(dict.fromkeys(TOOL_NAMES.get(server.name, server.name) for server in servers)) or "its tools"


GATE_STATES = ("none", "local", "listed", "waiting", "unknown")
#: Why a message is not typed into a terminal whose tools cannot be told (`_tools_gave_up`): what Chat says of it.
UNKNOWN_TOOLS = ("this agent's terminal was started before Lighthouse's agent service last restarted (an update "
                 "restarts it), so which tools it has cannot be checked, and nothing was typed into it. To send it: "
                 "close the agent (Close session, at the top of its pane), open it again from Closed in the list, "
                 "then send the message again. Sending again without reopening will not go through.")
WAIT_AHEAD = 5.0                   # how far past now a kept wait's start may be (two clocks' reading of one moment)


def server_id(server: ToolServer) -> str:
    """A tool server's address as an id safe to keep: nothing of the address is read back from it."""
    return hashlib.sha256(str(server.url).encode()).hexdigest()[:32]


def kept_gate(t: Terminal) -> Dict[str, Any]:
    """What is kept of the terminal `t`'s tools for the agent service that takes it back (`_keep`): this run's own
    (`run`, its id from its launch), its state, since when a message has waited, what Chat is told, and the servers
    it still waits for -- each by name and an id of its address (`server_id`): no address, no token."""
    return {"run": t.run, "tools": t.tools, "wait": t.gate_wait, "waiting": t.waiting,
            "servers": [{"name": server.name, "id": server_id(server) if server.url else (t.gate_ids or [""] * (i + 1))[i]}
                        for i, server in enumerate(t.gate or [])]}


def take_gate(t: Terminal, kept: Any) -> None:
    """The terminal `t`, taken back, given what was kept of its tools (`kept_gate`) -- only where all of it holds:
    it is this very run's (its id, as the supervisor that holds its process kept it: never its process id, which
    another run may have, nor a time near its start), its state is one known, and every part of it is what
    `kept_gate` writes -- each server named and identified, none dropped. Anything else, and none kept: not known
    ("unknown"), nothing typed on it. A wait is one that could have begun: finite, not ahead of now. The servers
    come back without their addresses (`_resolved` finds them by id)."""
    def unknown() -> None:
        t.tools, t.gate, t.gate_ids, t.gate_wait, t.waiting = "unknown", None, None, None, None
    got: Dict[str, Any] = cast(Dict[str, Any], kept) if isinstance(kept, dict) else {}
    state: Any = got.get("tools")
    wait: Any = got.get("wait")
    said: Any = got.get("waiting")
    listed: Any = got.get("servers")
    if not t.run or got.get("run") != t.run or state not in GATE_STATES or not isinstance(listed, list):
        return unknown()
    if not (wait is None or (isinstance(wait, (int, float)) and not isinstance(wait, bool) and math.isfinite(wait)
                             and 0 < wait <= time.time() + WAIT_AHEAD)):
        return unknown()                             # (not a moment a wait could have begun: it would never end)
    if not (said is None or isinstance(said, str)):
        return unknown()
    servers: List[ToolServer] = []
    ids: List[str] = []
    for x in cast(List[Any], listed):
        named: Dict[str, Any] = cast(Dict[str, Any], x) if isinstance(x, dict) else {}
        name, ident = named.get("name"), named.get("id")
        if not (isinstance(name, str) and name and isinstance(ident, str) and re.fullmatch(r"[0-9a-f]{32}", ident)):
            return unknown()                         # (one entry not understood: the whole of it is not)
        servers.append(ToolServer(name, ""))         # (no address kept: found again by its id, `_resolved`)
        ids.append(ident)
    if (state == "waiting") != bool(servers) or (state != "waiting" and (wait is not None or said)):
        return unknown()
    t.tools, t.gate, t.gate_ids = str(state), (servers if state == "waiting" else None), (ids if state == "waiting" else None)
    t.gate_wait, t.waiting = (float(wait) if wait is not None else None), said


def _write(log: Any, text: str) -> None:
    """`text` on its log, where it is still open (its reader closes it once its process ends)."""
    try:
        log.write(text)
        log.flush()
    except (OSError, ValueError):
        pass


T = TypeVar("T")
#: The terminal library's spawn (lighthouse/utils/terminal/ptys.py), which the supervisor imports too: its signature
#: left as it is there, so a change of it is none of the supervisor's (it is typed here, where the runtime calls it).
SPAWN = cast(Callable[..., Tuple[int, int]], cast(Any, ptys).spawn)


class _Command:
    """A command handed to a runner: what it does, and once done, what it returned or raised."""

    def __init__(self, do: Callable[[], Any]):
        self.do = do
        self.done = threading.Event()
        self.value: Any = None
        self.error: Optional[BaseException] = None


class Runner:
    """One session's runner (module doc). `registry`: the Sessions it is one of, whose table (`_row`, `_set`), changes
    (`_changed`), contributions and close it uses."""

    def __init__(self, registry: Any, session_id: str):
        self.registry = registry
        self.session_id = session_id
        self.lock = threading.RLock()
        self.terminal: Optional[Terminal] = None
        self.agent: Optional[HeadlessAgent] = None
        self.answered: Optional[Answered] = None   # the last answer typed from the page (`answer`)
        self.rename_held: Optional[str] = None   # the command naming it, held for its turn's end (`rename`)
        self.sent: List[SentMessage] = []        # its latest messages from Chat, kept as each came,
        #                                          before it was typed: Chat's view (agents.now's sent) knows them at once
        self.later: List[SentMessage] = []       # of those, the ones taken and not given its harness yet, in order (its
        #                                          first message typed later, one held, one waiting for its agent's turn):
        #                                          recorded as sent (chat_sent, delivered) once given (`_given`)
        self.unsent: List[UnsentMessage] = []    # those it never gave, and why (`_not_given`): Chat says them
        self.unsent_read = False                 # whether what its records say of them was put before these (`recall`)
        self.dismissals = 0                      # the user's messages taken since it began: each leaves `unsent` unsaid
        self.switching = False                  # the relay is waiting for a harness handoff
        self.closing = False                     # the platform's end: commands refused
        self.ending: Tuple[Optional[Terminal], Optional[HeadlessAgent]] = (None, None)   # what it ended (`begin_close`)
        self._commands: "collections.deque[_Command]" = collections.deque()
        self._waiting = threading.Condition()    # `_commands`, `_worker`, `_working`
        self._worker: Optional[threading.Thread] = None
        self._working = False                    # a command runs
        self._typing = 0                         # the commands that type into its terminal handed to it, not done yet:
        #                                          a message, an answer, keys, a rename (`keys_ahead`)
        self.run_retired = False
        self.launching = ""                      # the id of the run it last launched (`_labels`; its terminal's `run`)
        self.run_token: Optional[str] = None     # its run's token (`_token`), kept for the turns of a process a turn

    # -- its commands, in order on its own thread

    def call(self, do: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        """`do(*args, **kwargs)` run on this runner's thread, after the commands handed to it before: what it returns,
        or what it raises, once it has. On the runner's own thread (a command of its own), at once. SessionError
        (CLOSING) at the platform's end."""
        if threading.current_thread() is self._worker:
            return do(*args, **kwargs)
        command = _Command(lambda: do(*args, **kwargs))
        with self._counted(do):
            self._hand(command, only_if_free=False)
            return self._answer(command)

    def call_if_free(self, do: Callable[..., T], *args: Any) -> Tuple[bool, Optional[T]]:
        """`call`, only where no command runs or waits now: (True, what it returned), or (False, None) at once -- what
        is done only when nothing else is (a rename typed where a turn is over, a process put away)."""
        command = _Command(lambda: do(*args))
        with self._counted(do):
            if not self._hand(command, only_if_free=True):
                return False, None
            return True, self._answer(command)

    def keys_ahead(self) -> bool:
        """Whether a command that types into its terminal -- a message (`send`), an answer, keys (`type`), a rename -- is
        handed to it and not done: what a key that stops a turn, given to the terminal at once, waits for there."""
        return self._typing > 0

    @contextlib.contextmanager
    def _counted(self, do: Callable[..., Any]):
        """`do`'s command counted in `keys_ahead` while it is handed and not done, where it is one that types."""
        types = getattr(do, "__self__", None) is self and getattr(do, "__func__", None) in _TYPING
        if types:
            with self._waiting:
                self._typing += 1
        try:
            yield
        finally:
            if types:
                with self._waiting:
                    self._typing -= 1

    def _hand(self, command: _Command, only_if_free: bool) -> bool:
        with self._waiting:
            if self.closing or self.registry.closing:
                raise SessionError(CLOSING)
            if only_if_free and (self._working or self._commands):
                return False
            self._commands.append(command)
            if self._worker is None:
                self._worker = threading.Thread(target=self._work, name=f"ag-runner-{self.session_id[:8]}", daemon=True)
                self._worker.start()
            self._waiting.notify()
        return True

    @staticmethod
    def _answer(command: _Command) -> Any:
        command.done.wait()
        if command.error is not None:
            raise command.error
        return command.value

    def _work(self) -> None:
        """The runner's thread: each command handed to it, in order, until none comes for IDLE_SECONDS (or it closes)."""
        while True:
            with self._waiting:
                if not self._commands and not self.closing:
                    self._waiting.wait_for(lambda: self._commands or self.closing, IDLE_SECONDS)
                if not self._commands:           # none came, or it closed: the next command starts another thread
                    self._worker = None
                    return
                command = self._commands.popleft()
                self._working = True
            try:
                command.value = command.do()
            except BaseException as exc:  # noqa: BLE001 - the caller's, raised again where it waits
                command.error = exc
            finally:
                with self._waiting:
                    self._working = False
                command.done.set()

    # -- what it reads of the table

    def row(self) -> Optional[Agent]:
        """The session's agent, as the store has it now (the registry's `_row`)."""
        return self.registry._row(self.session_id)

    def _agent_now(self) -> Agent:
        """The session's agent as the store has it now: SessionError where it has none (forgotten meanwhile)."""
        s = self.row()
        if s is None:
            raise SessionError(f"no session {self.session_id} started from the platform")
        return s

    def _now(self, field: str) -> Any:
        """A field of the session's agent as the store has it now; None: it has none."""
        s = self.row()
        return getattr(s, field) if s is not None else None

    def listed(self) -> Listed:
        """The session as the registry's `list` has it: what a command answers."""
        return self.registry.listed(self.session_id)

    def run_now(self) -> Optional[Dict[str, Any]]:
        """Its live process, as old_rule.py's `due` reads it (32.3a) -- {terminal, cols, rows, fullscreen, starting,
        queued, typed, ready, asks} -- or None: none live. Read without the lock, each field as it is then (as
        `listed`). A draft typed into its terminal's box and not sent counts as typed now: starting it again would lose
        it. `ready`: its harness has started, its message box shown -- read again now (`watch_ready`): a harness quiet at
        its box since it drew it, as one idle there is, prints nothing that would read it; `asks`: what a menu or
        dialog its terminal shows says (its title, its choices), "" none."""
        t, a = self.terminal, self.agent
        starting = self._now("status") == RunPhase.STARTING
        if t is not None:
            if not t.ready:
                t.watch_ready()
            size = (t.screen.cols, t.screen.rows) if t.screen is not None else (120, 32)
            shown = t.asks() or {}
            asks = str(shown.get("title") or shown.get("question") or ("a menu" if shown else ""))
            if shown.get("options"):
                asks += f" (its choices: {', '.join(str(o) for o in shown['options'])})"
            return {"terminal": True, "cols": size[0], "rows": size[1], "fullscreen": t.fullscreen,
                    "starting": starting or not t.ready, "queued": len(t.held),
                    "typed": time.time() if t.drafted or t.answering else (t.typed or None),
                    "ready": bool(t.ready) and not shown, "asks": asks}
        if a is not None and a.running():
            return {"terminal": False, "starting": starting, "queued": len(a.queue) + (1 if a.busy else 0),
                    "typed": None}
        return None

    def _set(self, **values: Any) -> None:
        self.registry.set_fields(self.session_id, **values)

    def _changed(self, group: GroupId) -> None:
        self.registry._changed(group, self.session_id)

    def _log(self):
        """Its log (sessions.py's `log_path`), open to add to."""
        os.makedirs(os.path.dirname(sessions.log_path(self.session_id)), exist_ok=True)
        return open(sessions.log_path(self.session_id), "a", encoding="utf-8", buffering=1)

    # -- commands (each run on the runner's thread: `call`)

    def adopt(self, group: GroupId) -> Agent:
        """The registry's `adopt`: the session, not started here, taken into the table -- or as it is there already."""
        s = self.row()
        if s is not None:
            return s
        cwd = sessions.session_cwd(group, self.session_id)
        if not cwd or not os.path.isdir(cwd):
            raise SessionError(f"can't resume session {self.session_id}: its directory is missing"
                               + (f" ({cwd})" if cwd else ""))
        taken = agents.add(Agent(id=self.session_id, group=group, started_in=group,
                                 harness=sessions.session_harness(group, self.session_id), cwd=cwd,
                                 permission_mode="auto", created_at=sessions.timestamp(), turns=1,
                                 status=RunPhase.STOPPED))
        facts.made(group, self.session_id, taken, adopted=True)
        self._changed(group)
        return taken

    def _check_discard(self) -> None:
        from lighthouse.agents.log import NotSaved, check_discard
        try:
            check_discard(self.session_id)
        except NotSaved as exc:
            raise SessionError(str(exc)) from None

    def send(self, text: str, cols: int, rows: int, fullscreen: bool, sent: Optional[SentMessage] = None) -> Listed:
        """The registry's `send`, its message not empty: typed into its terminal's message box, or its terminal opened
        with it, or a turn of its agent -- now, or after the one that runs. `sent`: the send as Chat knows it (the
        registry's SentMessage; None for a command of the harness's, `/...`): taken (`later`) until it is given its
        harness, and recorded as sent then (`_given`) -- not before: a message never given is never recorded as sent
        or delivered. Refused: not taken."""
        self._check_discard()
        if self.switching:
            raise SessionError("The harness is switching. Send this message once the new harness opens.")
        if sent is not None:
            with self.lock:
                self.later.append(sent)
        try:
            return self._take(text, cols, rows, fullscreen, own=sent is None or sent.sender is None)
        except BaseException:
            if sent is not None:
                with self.lock:
                    if sent in self.later:
                        self.later.remove(sent)
            raise

    def _take(self, text: str, cols: int, rows: int, fullscreen: bool, own: bool = True) -> Listed:
        """`send`'s message given its harness, or held, or queued for its agent's turn. `own`: the user's own, from
        Chat -- held, and a panel made (`_want_panel`), where its terminal shows something no rule reads; another's
        (an agent's message, a watch's news) is refused there as before, its sender told."""
        sid = self.session_id
        began = time.time()
        t = self.terminal
        if t is not None and t.kept:                 # its terminal being put away: once it has ended, a process of its own
            t.gone()
        with self.lock:
            a = self.agent
            s = self.row()
            opens = self.terminal is None and s is not None \
                and (sessions.chat_mode() == "terminal" or not sessions.headless_of(s.harness)) \
                and not (a is not None and a.running() and (a.busy or a.queue))
        if opens:                                    # outside the lock: an idle agent's end is recorded by its reader
            return self.open_terminal(cols, rows, fullscreen, prompt=text)
        t, s = self.terminal, self.row()             # its terminal, open: typed only into its message box
        if t is not None and t.exited is None and s is not None and self._holds_messages(t):
            with self.lock:                          # its harness not started, or messages before it wait: held
                if self.terminal is t and t.exited is None:
                    self._hold_message(t, text)
                    return self.listed()
        try:
            clear = t.at_box(s) if t is not None and t.exited is None and s is not None else None   # (outside the
            #                                                                    lock: it may wait on its screen)
        except NotAtBox as exc:
            # something its harness's rules do not know has the keys: held, and a panel made for it (`_want_panel`),
            # the message typed once its box has them again -- not refused, as where a rule or a record says what asks
            # (a key that stops a turn typed from the page as it waited on its screen: stopped, so refused as before)
            if not own or t is None or s is None or exc.box != Box.AWAY or t.stop_asked >= began:
                raise
            why = self._no_panel(t, s)
            if not why and t.ready and self._panel_spent(t):
                why = "none could be made for this screen"
            if why:
                t.note(f"a message refused, something other than its message box with the keys; no panel for it: {why}")
                if why == OPENED_THERE:              # a menu the reader opened: theirs to finish, in its terminal
                    h = harnesses.get(s.harness)
                    raise NotAtBox(f"{h.label if h is not None and h.label else s.harness}'s terminal has something "
                                   f"open that was opened from the keyboard. Look at its terminal: finish it or "
                                   f"press Esc there, then send again.", Box.AWAY) from None
                raise
            with self.lock:
                if self.terminal is not t or t.exited is not None:
                    raise
                self._hold_message(t, text)
            return self.listed()
        with self.lock:
            s = self.row()
            if s is None:
                raise SessionError(f"no session {sid} started from the platform")
            if self.terminal is not None:            # its terminal has it: typed there
                t = self.terminal
                if clear is None:
                    clear = sessions.takes_back(s.harness) and sessions.took_back(s.group, sid, t.stopped)
                if text.lstrip().startswith("/"):    # a command of its harness's: what it opens is the reader's own
                    t.keyed = time.time()
                t.paste(text, clear=clear)
                self._given(text)
                return self.listed()
            a = self.agent
            if sessions.headless_of(s.harness) == "turn":     # a process per turn: this one now, or after the one running
                if a is not None and a.running():
                    a.queue.append(text)
                    self._changed(s.group)
                else:
                    held = sessions.holder(s.group, sid) if s.turns else None
                    if held is not None:
                        raise SessionError(f"the session is already open in another process: {claims.named(held.pid)}. "
                                           f"Close it there, or go on in that one.")
                    self._exec(s, text)
                return self.listed()
            if a is not None and a.kept and a.running():   # being put away: the process after it takes it
                a.queue.append(text)
                self._changed(s.group)
                return self.listed()
            if a is not None and a.taken:
                raise SessionError(self._taken_words())
            if a is None or not a.running():
                held = sessions.holder(s.group, sid)
                if held is not None:
                    raise SessionError(f"the session is already open in another process: {claims.named(held.pid)}. "
                                       f"Close it there, or go on in that one.")
                a = self._start(s)
            a.queue.append(text)
            if not a.busy or (a.driver is not None and a.driver.steers):   # a driver that steers: given at once, its
                self._next(a)                                               # harness taking it in at its next step
            else:
                self._changed(s.group)         # it waits: shown as waiting
            return self.listed()

    def switch_harness(self, target: HarnessName, idle: Callable[[], bool]) -> None:
        """Wait outside the runner's lane so an outgoing permission prompt can still be answered."""
        s, process, path, switch_id = self.call(self._arm_handoff, target)
        if s.harness == target:
            return
        ready = handoff.receipt(path, switch_id) if path is not None else None
        deadline = time.monotonic() + handoff.WAIT
        try:
            while ready is not None and not ready.exists() and not self._idle_for_handoff(process, idle):
                if self.closing or self.registry.closing or time.monotonic() >= deadline:
                    raise SessionError("The harness has not reached a model-call boundary.")
                time.sleep(0.2)
            receipt = handoff.read(ready) if ready is not None else None
            if receipt and receipt.get("error"):
                raise SessionError(receipt["error"])
            self.call(self._finish_handoff, s, target, process, bool(receipt and receipt.get("id") == switch_id))
        finally:
            if path is not None:
                path.unlink(missing_ok=True)
            if ready is not None:
                ready.unlink(missing_ok=True)
            with self.lock:
                self.switching = False

    def _idle_for_handoff(self, process: Terminal | HeadlessAgent | None, idle: Callable[[], bool]) -> bool:
        # The log may still say the last turn ended while a new prompt is reaching the harness.
        if isinstance(process, Terminal):
            if process.first or process.held or process.asks() or self.keys_ahead():
                return False
        elif isinstance(process, HeadlessAgent) and process.busy:
            return False
        return idle()

    def _arm_handoff(self, target: HarnessName) -> tuple[Agent, Terminal | HeadlessAgent | None, Path | None, str]:
        self._check_discard()
        with self.lock:
            s = self._agent_now()
            if s.harness == target:
                return s, None, None, ""
            source = harnesses.get(s.harness)
            if source is None or target not in source.switch_targets:
                raise SessionError(f"Switching from {s.harness} to {target} is unavailable.")
            if s.machine:
                raise SessionError("Harness switching requires an agent running on this machine.")
            if self.switching:
                raise SessionError("This agent is already switching harness.")
            if self.later:
                raise SessionError("Wait for queued messages to be delivered before switching harness.")
            t, a = self.terminal, self.agent
            process = t or (a if a is not None and a.running() else None)
            if t is not None and t.drafted:
                raise SessionError("Send or clear the draft in the terminal first.")
            if process is None and sessions.holder(s.group, s.id) is not None:
                raise SessionError("This agent is open in another process.")
            path = handoff.request_path(s.id, str(process.pid)) if process is not None else None
            if process is not None and path is None:
                raise SessionError("The current harness run has no usable model-call route.")
            switch_id = uuid.uuid4().hex
            if path is not None:
                handoff.write(path, {"id": switch_id, "source": s.harness, "expires": time.time() + handoff.WAIT})
            self.switching = True
            return s, process, path, switch_id

    def _finish_handoff(self, s: Agent, target: HarnessName, process: Terminal | HeadlessAgent | None,
                        continuing: bool) -> None:
        with self.lock:
            t, a = self.terminal, self.agent
            if (t is not None and t is not process) or (a is not None and a is not process):
                raise SessionError("The outgoing harness process changed during the handoff.")
            if t is not None and t.drafted:
                raise SessionError("Send or clear the draft in the terminal first.")
            self._retire()
            if t is not None:
                t.hang_up()
            if a is not None:
                a.ended = True
                a.end_input()
                a.cut_off()
        if t is not None:
            t.gone()
        if a is not None and a.reader is not None:
            a.reader.join(timeout=10)
        with self.lock:
            if self.terminal is not None or self.agent is not None:
                raise SessionError("The outgoing harness is still running.")
            native = str(uuid.uuid4()) if not launch.picks_id(target) else None
            # The preceding binding plus the target identifies a retry even if the
            # context committed the marker and the runtime failed before saving its binding.
            switch_id = "harness-switch:" + uuid.uuid5(
                uuid.NAMESPACE_URL, f"{s.id}/{s.switch_id or ''}/{s.harness}/{target}").hex
            try:
                handoff.record_boundary(s.group, s.id, switch_id, s.switch_id, s.harness, target)
            except (RuntimeError, OSError, sqlite3.Error) as exc:
                raise SessionError(f"{exc} The agent still uses {s.harness}.") from exc
            self._set(harness=target, harness_id=native, switch_id=switch_id, model=None,
                      status=RunPhase.STOPPED, last_error=None, ended=0, kept=s.kept)
            self.answered = None
            self.rename_held = None
        if continuing:
            cols, lines = (t.screen.cols, t.screen.rows) if t is not None and t.screen is not None else (120, 32)
            fullscreen = t.fullscreen if t is not None else False
            try:
                self._take(harness_history.CONTINUE, cols, lines, fullscreen)
            except SessionError as exc:
                raise SessionError(f"Harness changed to {target}, but continuation could not start: {exc}") from exc

    def stop(self, gone: bool = False) -> Listed:
        """The registry's `stop`: its terminal hung up, its end recorded before this returns; its agent's stdin closed,
        a turn of it cut off; one kept, or that ran, with no process, closed now. `gone` (step 45): its Lighthouse instance
        removed from the server -- with no process of it here, closed now whatever it was left as (a terminal's row, no
        turn counted), no other process asked: none of it runs where this server reaches."""
        sid = self.session_id
        with self.lock:
            s = self.row()
            if s is None:
                raise SessionError(f"no session {sid} started from the platform")
            t = self.terminal
            if t is not None:
                self._retire()                   # (closed as asked, its token retired first -- before its end is
                t.hang_up()                      # recorded, rung, or the platform told: never proven again meanwhile)
            a = self.agent
            if t is None and gone and (a is None or not a.running()):
                self._retire()                   # (step 45: its instance removed) closed now -- stopped, as a
                self._set(status=RunPhase.STOPPED, kept=0, ended=s.kept or time.time())   # terminal's end leaves it:
                return self.listed()             # a "terminal" row is read as one a process has, never listed closed
            if t is None and s.kept and (a is None or not a.running()):
                self._retire()
                self._set(kept=0, ended=s.kept)   # kept, with no process: closed now, as asked
                return self.listed()
            if t is None and s.turns and (a is None or not a.running()):
                # one that ran, with no process of the platform's now -- listed Idle all the same, used since it
                # ended (an app's note to it, say): closed now, as asked, unless a process outside has it open
                held = sessions.holder(s.group, sid)
                if held is not None:
                    raise SessionError(f"the session is already open in another process: {claims.named(held.pid)}. "
                                       f"Close it there, or go on in that one.")
                self._retire()
                self._set(ended=time.time())
                return self.listed()
        if t is not None:                            # its end recorded by its reader, which takes the lock
            t.gone()
            return self.listed()
        with self.lock:
            a = self.agent
            if a is None or not a.running():
                raise SessionError("the platform has no process open for this session")
            self._retire()
            a.ended = True
            dropped = list(a.queue)
            a.queue.clear()
            self._not_given(dropped, "its agent was stopped", a.log)
            a.end_input()                        # the reader records its end: stopped
            if a.busy:                           # mid-turn: it would finish the turn first
                a.cut_off()
            return self.listed()

    def discard(self, local: Any = None) -> Agent:
        """The registry's `discard`: refused while a process of it runs or a message waits, and once it has had a turn;
        else its row, and the agent layer's rows of it as an actor, deleted. -> the row it had."""
        with self.lock:
            s = self.row()
            if s is None:
                raise SessionError(f"no session {self.session_id} started from the platform")
            a = self.agent
            if self.terminal is not None or (a is not None and (a.running() or a.queue)) \
                    or s.status in (RunPhase.STARTING, RunPhase.RUNNING, RunPhase.IDLE, RunPhase.TERMINAL):
                raise SessionError("it's running. Close it first.")
            if s.turns:
                raise SessionError("it has already had a turn. Close it instead.")
            if self.switching:
                raise SessionError("The harness is switching. Try discarding once it finishes.")
            from . import session_sync
            session_sync.flush(s.id)
            if local is None:
                self._check_discard()
                with store.transaction("sessions") as conn:
                    agents.discard(conn, s)
            else:
                try:
                    receipt = local.seal_discard(s.group, s.id)
                except SavedAfterWait:
                    raise SessionError("This attempt did not send a discard request. "
                                       "Choose Discard again to resume the same pending operation.") from None
                except RuntimeError as exc:
                    raise SessionError(f"Lighthouse did not ask the server to discard this session: {exc}") from None
                try:
                    with store.transaction("sessions", agents.DISCARDS) as conn:
                        agents.discard(conn, s, receipt)
                except (OSError, sqlite3.Error, ValueError) as exc:
                    try:
                        with store.transaction("sessions", agents.DISCARDS) as conn:
                            rejected = agents.discard_rejected(conn, s, receipt)
                        if rejected:
                            local.reject_discard(receipt)
                            raise SessionError(f"The server did not discard the session. Lighthouse will restore it for "
                                               f"use. {exc}") from None
                    except (OSError, sqlite3.Error):
                        pass
                    raise SessionError(f"Lighthouse could not confirm the discard. Its record will wait for the server's "
                                       f"receipt. {exc}") from None
            self.agent, self.answered, self.rename_held, self.sent = None, None, None, []
            return s

    def put_away(self, before: float) -> bool:
        """The registry's `put_away`: its process ended, kept, if nothing was done with it since `before` -- and, a
        terminal, if it shows nothing asked now (`asks`: a dialog, a menu, a panel), read under the lock as it is ended:
        one come up since the platform read the agent's record is not ended with it."""
        with self.lock:
            t, a = self.terminal, self.agent
            if t is not None:
                if t.answering or t.since >= before or t.typed >= before or t.asks() is not None:
                    return False
                t.kept = True
                t.log.write(f"--- {sessions.timestamp()} put away\n")
                t.hang_up()
            elif a is not None and a.running() and a.since < before \
                    and not (a.busy or a.queue or a.ended or a.taken or a.kept):
                a.kept = True
                a.log.write(f"--- {sessions.timestamp()} put away\n")
                a.end_input()                        # idle: it exits, and its reader records the end
            else:
                return False
        if t is not None:                            # its end recorded by its reader, which takes the lock
            t.gone()
        return True

    def open_terminal(self, cols: int, rows: int, fullscreen: bool = False, prompt: Optional[str] = None) -> Listed:
        """The registry's `terminal`: its idle agent ended first (refused mid-turn, or where another process has the
        session open), then its terminal started -- or, open already, sized and the prompt typed in."""
        self._check_discard()
        sid = self.session_id
        a = None
        with self.lock:
            s = self.row()
            if s is None:
                raise SessionError(f"no session {sid} started from the platform")
            if self.terminal is None:
                a = self.agent
                if a is not None and a.running():
                    if a.busy or a.queue:
                        raise SessionError("a turn is running. Wait for it to end.")
                    a.queue.clear()
                    try:
                        a.proc.stdin.close()
                    except OSError:
                        pass
        if a is not None:                            # its end recorded outside the lock: the reader takes it
            try:
                a.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                a.proc.terminate()
            if a.reader is not None:
                a.reader.join(timeout=5)
        if s.machine and self.terminal is None:     # (32.3c2) its process there from before, taken back: never a second
            self._take_back_there(s.machine)
        with self.lock:
            if self.terminal is None:
                held = sessions.holder(s.group, sid)
                if held is not None:
                    raise SessionError(f"the session is already open in another process: {claims.named(held.pid)}. "
                                       f"Close it there, or go on in that one.")
                row = self._agent_now()
                given = self.registry.contributions.launch(row.session())
                given_tools = launch.taken_tools(given, row)      # (the servers this launch is given)
                tools = given_tools if prompt else []
                t = self._start_terminal(row, cols, rows, fullscreen, prompt, typed_later=bool(tools), given=given)
                if (self.run_token or "").startswith(run_tokens.LOCAL_ONLY):
                    # A run started while this machine's server is not reached is given none of the application's
                    # tool servers (the registry's `extra_args`): there is no list to wait for. Said, so its log
                    # does not read as tools that were late; and kept, for Chat's notice of it.
                    t.tools, t.gate = "local", None
                    t.note("started without Lighthouse's tools: this machine's server is not reached, and a run "
                           "started then is given none -- its harness's own alone, until it is started again "
                           "once the server is back")
                elif given_tools:                    # (whatever is typed into it waits for them: `_tools_state`)
                    t.tools, t.gate = "waiting", list(given_tools)
                if tools:                            # typed in once its tools are there, not on its command line
                    t.draining, t.first = True, prompt   # (what is sent meanwhile held, typed after it: `_hold_message`)
                    threading.Thread(target=self._first_message, args=(t, prompt), daemon=True).start()
            else:                                    # open already (opened meanwhile): the prompt held, typed once its
                self.resize(cols, rows)              # message box has the keys, after any before it (`_hold_message`)
                if prompt:
                    self._hold_message(self.terminal, prompt)
            return self.listed()

    def type(self, data: str) -> None:
        """The registry's `type`: what was typed, to its terminal (its driver's `type`)."""
        t = self.terminal
        if t is None:
            raise SessionError("the session has no terminal open")
        if data in STOP_KEYS:                        # what it has yet to type taken back -- its first message, what is
            self._unsent(t, t.take_pending(), "a key that stops a turn was typed from the page")   # held: "stop"
        t.type(data)                                 # (Esc before its harness has started: not typed, its driver's `type`)

    def cancel_question(self, ask: Asked, still_asking: Callable[[], bool]) -> None:
        """Cancel the specific waiting question when its terminal or headless driver can take it now."""
        with self.lock:
            if self.answered is not None and self.answered.call == ask.names:
                raise SessionError("an answer has already been sent")
            t, a = self.terminal, self.agent
            if t is not None:
                rules = harnesses.get(ask.harness)
                if ask.at is None or (t.since > ask.at and rules is not None and not rules.asks_shown_again):
                    raise SessionError("the terminal was reopened and no longer shows this question")
                from lighthouse.agents.knowledge.agents import agent_records
                typed = agent_records.typed_at(self._now("group") or "", self.session_id)
                if typed is not None and typed >= ask.at:
                    raise SessionError("something was typed since the question appeared. Dismiss it in the terminal.")
                t.cancel_question(ask.at, still_asking)
                return
            if a is None or not a.running() or a.driver is None or not a.driver.interrupts:
                raise SessionError("dismiss this question in the session that asked it")
            if a.driver.stopping:
                raise SessionError("the session is already being interrupted")
            mine = self._driven_ask(a, ask, exact=True)
            if mine is None or mine.kind != QUESTION or not still_asking():
                raise SessionError("that question is no longer open")
            lines = a.driver.interrupt(defer=False)
            if not lines:
                raise SessionError("the session cannot interrupt this question now")
            try:
                a.write(lines)
            except (OSError, ValueError) as exc:
                raise SessionError(f"the agent is gone: {exc}") from exc
            a.stopped_at = time.time()
            self._changed(self._now("group"))

    def resize(self, cols: int, rows: int) -> None:
        """The registry's `resize`: its terminal's new size, its process told."""
        t = self.terminal
        if t is None:
            raise SessionError("the session has no terminal open")
        t.resize(cols, rows)

    def rename(self, command: str) -> bool:
        """The registry's `rename`: the harness's command naming it held for its turn's end -- True; False, nothing held,
        where it has no terminal."""
        with self.lock:
            t = self.terminal
            if t is None or t.exited is not None:
                self.rename_held = None
                return False
            self.rename_held = command
            return True

    def type_rename(self) -> bool:
        """The command held by `rename` typed into its terminal, where its input box is the harness's alone (its
        driver's `box_is_free`): whether it was. One whose terminal is gone, dropped."""
        with self.lock:
            t, command = self.terminal, self.rename_held
            if command is None:
                return False
            if t is None or t.exited is not None:
                self.rename_held = None
                return False
            if not t.box_is_free(self.row()):
                return False
            self.rename_held = None
            t.paste(command)
            return True

    def answer(self, ask: Asked, choice: Choice) -> Answered:
        """The registry's `answer`: what its terminal asks answered by its keys, typed in on a thread of their own -- or,
        its agent run headless, by its driver (`_answer_driven`)."""
        if ask.dialog:
            return self._pick(ask, choice)
        sid = self.session_id
        permission = ask.kind == answers.PERMISSION
        with self.lock:
            t = self.terminal
            a = self.agent
            if t is None and a is not None and a.driver is not None and a.running():
                return self._answer_driven(a, ask, choice)
            if t is None:
                raise SessionError("the platform doesn't run this session's terminal. Answer it in the terminal that does.")
            if t.answering:
                raise SessionError("an answer is already being typed")
            from lighthouse.agents.knowledge.agents import agent_records
            typed = max(t.typed or 0, agent_records.typed_at(self._now("group") or "", sid) or 0)
            if typed and ask.at and typed >= ask.at:                # here, or as the group kept it (terminal_input)
                raise SessionError("something was typed in the terminal since the question appeared. Answer it there.")
            rules = harnesses.get(ask.harness)
            if (permission or rules is not None and not rules.asks_shown_again) and ask.at and t.since > ask.at:
                raise SessionError("the terminal was reopened and no longer shows this question. Answer in a message.")
            shown = t.dialog() if permission else None
            if permission and shown is None:
                raise SessionError("the terminal doesn't show the question. Answer it there.")
            keys = answers.keys(ask, choice, shown)      # AnswerError, a ValueError: a choice that does not fit
            sent = Answered(call=ask.names, summary=answers.summary(ask, choice),
                            expect=answers.expected(ask, choice), at=time.time())
            self.answered = sent
            t.answering = True
            group = self._now("group")
        actions.answer_given(group, sid, sent)        # kept in its group
        after = (lambda: t.watch_closing(group, sent, shown)) if permission else None
        threading.Thread(target=t.type_keys, args=(keys, after), daemon=True).start()
        self._changed(group)
        return sent

    def _answer_driven(self, a: HeadlessAgent, ask: Asked, choice: Choice) -> Answered:
        """What its agent run headless asks answered through its driver (the lock held): the driver's own ask the view's
        `ask` is (`_driven_ask`), answered as its protocol answers one -- or a plan its harness takes by a message
        (`answer_message`: codex's), sent as one. AnswerError: a choice that does not fit; SessionError: it no longer
        asks it."""
        group = self._now("group")
        message = _rules(self._now("harness")).answer_message(ask.described, choice.given) \
            if ask.kind == "plan" else None
        if message is not None:
            a.queue.append(message)
            if not a.busy or a.driver is None or a.driver.steers:
                self._next(a)
        else:
            mine = self._driven_ask(a, ask)
            if mine is None or a.driver is None:
                raise SessionError("it no longer asks this. Answer it in a message.")
            lines = a.driver.answer(mine, choice.given)
            try:
                a.write(lines)
            except (OSError, ValueError) as exc:
                raise SessionError(f"the agent is gone: {exc}") from exc
            a.asks.pop(mine.id, None)
            # settled once its answer is written, as a terminal's dialog seen closed settles it (`watch_closing`): by
            # the view's key where a hook or its record recorded the ask, else by the platform's -- not left to the
            # tool it allowed, which may run long before its harness says more
            actions.ask_settled(group, self.session_id, ask.names if mine.recorded else _ask_key(mine),
                                answers.summary(ask, choice))
        sent = Answered(call=ask.names, summary=answers.summary(ask, choice), expect=[], at=time.time())
        self.answered = sent
        actions.answer_given(group, self.session_id, sent)
        self._changed(group)
        return sent

    @staticmethod
    def _driven_ask(a: HeadlessAgent, ask: Asked, exact: bool = False) -> Optional["drive.Ask"]:
        """The driver's own ask the view's `ask` is: by its key, where the platform recorded it (`_ask_key`); by the
        tool call it is about; else the one of its kind it asks now, where it asks one alone."""
        mine = list(a.asks.values())
        names = {n for n in (ask.id, ask.call) if n}
        got = [x for x in mine if _ask_key(x) in names or (x.call and x.call in names)]
        if not got and not exact:
            got = [x for x in mine if x.kind == ask.kind]
        return got[0] if len(got) == 1 else None

    def _pick(self, ask: Asked, choice: Choice) -> Answered:
        """A dialog only its terminal's screen shows answered by picking one of its options (the registry's `answer`);
        a panel made for it on the fly, by the keys its control named (`_panel_answer`)."""
        if ask.described.get("panel"):
            return self._panel_answer(ask, choice)
        with self.lock:
            t = self.terminal
            if t is None:
                raise SessionError("the platform doesn't run this session's terminal. Answer it in the terminal that does.")
            if t.answering:
                raise SessionError("an answer is already being typed")
            if t.typed and ask.at and t.typed >= ask.at:
                raise SessionError("something was typed in the terminal since this appeared. Answer it there.")
            h = harnesses.get(t.harness)
            shown = t.dialog(menus=True)
            if h is None or shown is None or (shown["title"], shown["question"], shown["options"]) != (
                    ask.described.get("title"), ask.described.get("said"), ask.described.get("options")):
                raise SessionError("the terminal no longer shows this. Answer it there.")
            place = choice.pick if choice.pick is not None else -1
            keys = h.pick_keys(shown, place)         # AnswerError: no such option (none picked: -1)
            sent = Answered(call=ask.id, summary=shown["options"][place], expect=[], at=time.time())
            self.answered = sent
            t.answering = True
            t.restart = place in (shown.get("restarts") or [])
            group = self._now("group")
        t.note(f"picked {shown['options'][place]!r} in {shown['title'] or 'its menu'!r} from the page"
               f"{': started again once it ends' if t.restart else ''}")
        threading.Thread(target=t.type_keys, args=(keys, None), daemon=True).start()
        self._changed(group)
        return sent

    # -- its terminal

    def _start_terminal(self, s: Agent, cols: int, rows: int, fullscreen: bool = False,
                        prompt: Optional[str] = None, typed_later: bool = False,
                        given: Optional[Contributions] = None) -> Terminal:
        """Its terminal started (the lock held), `cols` x `rows`, with `prompt` its first message: on its command line,
        or, with `typed_later`, typed into it later (`_first_message`, once its tools are listed). Its `terminal` with
        what it was started with already on it: a reader not holding the lock (`type`'s `unsent`) never sees it
        without."""
        if self.registry.closing:
            raise SessionError(CLOSING)
        resume = sessions.resumes(s)
        token = self._token(fresh=True)
        args, env, first, told, untrusted = launch.terminal_command(
            s, resume, fullscreen, prompt, typed_later, self.registry._own,
            lambda a: self.registry.extra_args(a, token, given=given), self.registry.told(s), token, there=bool(s.machine))
        log = self._log()
        log.write(f"--- {sessions.timestamp()} terminal{' (full screen)' if fullscreen else ''} {s.harness} "
                  f"{shlex.join(launch.unsaid(args[:len(args) - len(first)], told))}"
                  f"{' -- <the message sent>' if first else ''}\n")       # the message not logged: a line of it is no line of ag's
        if untrusted:
            log.write(f"--- its folder not trusted ahead ({untrusted}): it may ask in its terminal first\n")
        if s.machine:                                # (32.3c2) a run on a client: there, through its supervisor
            return self._start_terminal_there(s, cols, rows, fullscreen, prompt, typed_later, args, env, first, told,
                                              resume, log)
        later = Later()                              # its process first, its launch after: the terminal there at once
        supervised = held.active()
        got: Dict[str, Any] = {}
        try:
            if supervised:                           # the supervisor's terminal (drivers/held.py), or this process's
                got = held.spawn(later.argv, later.env(), s.cwd, self._labels(held.TERMINAL, s, fullscreen),
                                 size=(cols, rows), keep_fd=later.fd)
                pid, fd = got["pid"], -1
            else:
                spawned: Tuple[int, int] = SPAWN(later.argv, later.env(), s.cwd, cols, rows, keep_fd=later.fd)
                pid, fd = spawned
        except OSError as exc:
            later.started()
            later.drop()
            log.close()
            self._set(status=RunPhase.FAILED, last_error=f"could not open a terminal: {exc}")
            raise SessionError(f"could not open a terminal: {exc}") from exc
        later.started()
        if supervised:
            t = held.HeldTerminal(pid, fd, log, fullscreen, cols, rows).bind(got["name"], got.get("seq") or 0)
            t.run = self.launching
        else:
            t = Terminal(pid, fd, log, fullscreen, cols, rows)
            t.run = uuid.uuid4().hex
        self._wire(t, s)
        t.prompt = prompt
        if prompt:
            t.typed = time.time()
            if not typed_later:
                t.prompted = t.typed
        self.terminal = t
        if resume and not s.turns:
            self._set(turns=1)
        self._set(status=RunPhase.TERMINAL, last_error=None, kept=0)
        t.reader = threading.Thread(target=self._follow_terminal, args=(t,), name="ag-terminal", daemon=True)
        t.reader.start()
        # its launch, once its reader is there: what its process says, launched or not, is read before it ends
        threading.Thread(target=self._launch, args=(dataclasses.replace(s), args, env, pid, later, log, told, len(first),
                                                    prompt if prompt and not typed_later else None),
                         name="ag-launch", daemon=True).start()
        return t

    def _start_terminal_there(self, s: Agent, cols: int, rows: int, fullscreen: bool, prompt: Optional[str],
                              typed_later: bool, args: List[str], env: Dict[str, str], first: List[str],
                              told: Optional[str], resume: bool, log: TextIO) -> Terminal:
        """(32.3c2) `_start_terminal` for a run on a client (`s.machine`; runtime/on_machine.py): the machine asked
        whether it can be launched there (its commit, its Lighthouse, its window and endpoints, its folder), refused in
        plain words else; drivers/later.py started there in a terminal of that machine's supervisor, waiting at a
        socket of its node folder; its launch made there (launch_there.py) on a thread of its own."""
        try:
            there = on_machine.There(str(s.machine))
            cwd, _page = there.probe(s.cwd, on_machine.commit())
            name = f"{self.session_id[:8]}-{uuid.uuid4().hex[:8]}"
            argv, later_env = there.later(name)
            got = held.spawn(argv, later_env, cwd, dict(self._labels(held.TERMINAL, s, fullscreen), machine=s.machine),
                             size=(cols, rows), machine=s.machine)
        except (SessionError, OSError) as exc:
            log.close()
            self._set(status=RunPhase.FAILED, last_error=str(exc))
            raise SessionError(str(exc)) from None
        t = held.HeldTerminal(got["pid"], -1, log, fullscreen, cols, rows).bind(got["name"], got.get("seq") or 0,
                                                                              s.machine)
        t.run = self.launching
        self._wire(t, s)
        t.prompt = prompt
        if prompt:
            t.typed = time.time()
            if not typed_later:
                t.prompted = t.typed
        self.terminal = t
        if resume and not s.turns:
            self._set(turns=1)
        self._set(status=RunPhase.TERMINAL, last_error=None, kept=0)
        t.reader = threading.Thread(target=self._follow_terminal, args=(t,), name="ag-terminal", daemon=True)
        t.reader.start()
        threading.Thread(target=self._launch_there, args=(dataclasses.replace(s), there, args, env, got["pid"], name,
                                                          log, told, len(first),
                                                          prompt if prompt and not typed_later else None),
                         name="ag-launch-there", daemon=True).start()
        return t

    def _launch_there(self, s: Agent, there: "on_machine.There", args: List[str], env: Dict[str, str], pid: int,
                      name: str, log: TextIO, told: Optional[str], first: int, given: Optional[str] = None) -> None:
        """(32.3c2) `_launch` for a run on a client: made there (launch_there.py), which hands it to the run's later.py
        itself; its notes logged here. Where it was not made there, its later.py told why, through that machine's
        supervisor, so its terminal says it and ends."""
        from lighthouse.agents.execution.harnesses import launching
        machine = self.registry.machine(s)
        run = {"harness": s.harness, "args": list(args), "extra": on_machine.extra_env(env),
               "group": launch.launch_group(s), "cwd": s.cwd, "channel": launch.channel_of(s), "pid": pid,
               "machine": machine.as_dict() if machine is not None else None,
               "entry": (launching.entries(home.HOME) or {}).get(s.harness), "name": name,
               "platform": launch.PLATFORM or env.get("LIGHTHOUSE_PLATFORM") or "", "commit": on_machine.commit(),
               "trust": launch.trusts_folders()}           # (its folder trusted there, as the home's config says)
        try:
            out = there.launch(run)
        except SessionError as exc:                  # said here first, then its terminal told (which then ends)
            _write(log, "".join(f"ag: {line}\n" for line in str(exc).splitlines()))
            print(f"agent {self.session_id[:8]} on {s.machine}: not launched: {exc}", file=sys.stderr, flush=True)
            there.tell_later(name, str(exc))
            if given:
                self._not_given([given], "its harness could not be launched", log)
            return
        _write(log, "".join(f"--- {line}\n" for line in (*out.get("warnings", []), *out.get("notes", []))) +
               f"--- {sessions.timestamp()} launched on {s.machine}, in {out.get('cwd')}"
               f"{' -- <the message sent>' if first else ''}\n")
        if given:                                    # on its command line: given as it is launched
            self._given(given)

    def _labels(self, kind: str, s: Agent, fullscreen: bool = False) -> Dict[str, Any]:
        """What the supervisor keeps of a process it holds for this session (drivers/held.py), to take it back by
        after a restart: its kind, the session, its harness and group, its screen, when it started."""
        self.launching = uuid.uuid4().hex            # (this run's own id: its terminal's `run`, `kept_gate`)
        return {"kind": kind, "session": self.session_id, "gatherer": s.group, "harness": s.harness,
                "fullscreen": bool(fullscreen), "since": time.time(), "run": self.launching,
                **({"headless": sessions.headless_of(s.harness)} if kind == held.HEADLESS else {})}

    def _wire(self, t: Terminal, s: Agent) -> None:
        """The terminal `t` of the session `s`'s told what it is and whom it tells."""
        t.session_id, t.harness, t.group = self.session_id, s.harness, s.group
        t.row = lambda: self.row() if self.terminal is t else None
        t.on_change = self.registry._changed
        t.ahead = self.keys_ahead

    def _launch(self, s: Agent, args: List[str], env: Dict[str, str], pid: int, later: Later, log: TextIO,
                told: Optional[str],
                first: int, given: Optional[str] = None) -> None:
        """The session `s` launched by its harness's class (launch.py's `launched`) for its process `pid`, which waits for
        it (`later`) -- on a thread of its own, the terminal there meanwhile -- then exec'd with what the launch gives,
        its command line and notes logged; or, where it cannot be started, its process told why, which says it in its
        terminal and ends."""
        try:
            out = launch.launched(s, args, env, pid, self.registry.machine(s))
        except SessionError as exc:
            _write(log, "".join(f"ag: {line}\n" for line in str(exc).splitlines()))
            later.fail(str(exc))
            if given:
                self._not_given([given], "its harness could not be launched", log)
            return
        except Exception as exc:  # noqa: BLE001 - a launch's own trouble: its process never left waiting
            _write(log, f"ag: could not launch {s.harness}: {exc!r}\n")
            later.fail(f"could not launch {s.harness}: {exc!r}")
            if given:
                self._not_given([given], "its harness could not be launched", log)
            return
        shown = launch.unsaid(out.argv[:len(out.argv) - first] if first else out.argv, told)
        _write(log, "".join(f"--- {line}\n" for line in (*out.warnings, *out.notes)) +
               f"--- {sessions.timestamp()} launched {shlex.join(shown)}{' -- <the message sent>' if first else ''}\n")
        later.go(out.argv, out.env)
        if given:                                    # its first message on its command line: given as it is launched
            self._given(given)

    def _first_message(self, t: Terminal, text: str) -> None:
        """`text`, the first message of the terminal `t` just started, typed into it once the harness has its tools:
        into its message box (`at_box`), once its harness has started (its terminal's `ready`: its box with the keys
        READY_SECONDS on end) -- waited for while a dialog, a menu or nothing yet has the keys (a new folder's trust
        prompt, the update Codex offers, and the empty composer Codex draws for a moment between two of them), as a
        harness keeps a message from its command line behind one, and never typed where its screen is blank or cannot
        be read (codex 2026-12-07: its screen cleared to draw its update menu again at a new size, the message's Enter
        picked "Update now") -- and once this run is known to have the tools it was launched with (`_gated`). Claude
        Code and codex start a turn without waiting for their MCP servers, and keep the tools a turn starts with to its
        end: a message on the command line goes before the application's servers have listed theirs, and its turn
        runs without them (job_apps 2026-11-03: a Browser's actor restarted for a message from Chat had none of its
        browser tools). A harness with no rule for its box (its terminal's `reads_box`): as soon as its tools are
        there. On a thread of its own, not a command: what is typed into the terminal meanwhile (a dialog answered)
        goes in; what it waits on noted in its log, once each."""
        noted: List[Optional[str]] = [None]          # the dialog or menu it was last noted waiting on
        had_tools = t.tools == "waiting"
        while True:
            s = self.row()
            if s is None or t.exited is not None or self.terminal is not t:
                return                               # closed meanwhile, or another terminal has it
            if t.first is None:                      # taken back (`type`): what is held after it, if any
                self._type_held(t)
                return
            at, clear = self._at_started_box(t, s, noted, "its first message")
            go = self._gated(t, s, at, "its first message")
            if go is None:
                return                               # (told not sent: `_tools_gave_up`)
            if at and go:
                break
            time.sleep(BOX_POLL if not at else 0.05)
        with self.lock:
            if self.terminal is not t or t.exited is not None or self.closing:
                return                               # (let go of: kept for the one that takes it back, `detach`)
            taken_back = t.take_first() is None      # (Esc from the page meanwhile: `type`; or kept, `detach`)
            if not taken_back:
                t.paste(text, clear=bool(clear))
                self._given(text)
        if taken_back:
            self._type_held(t)
            return
        t.note(f"its tools listed {time.time() - t.since:.2f}s after its start: the message sent" if had_tools else
               "the message sent, its message box with the keys")
        self._type_held(t)                           # then what was sent meanwhile, in order

    def _tools_state(self, t: Terminal, s: Agent, upto: Optional[float] = None) -> Tuple[str, List[ToolServer]]:
        """Whether the terminal `t`'s run has the tools it was launched with: ("ready", []) -- it was given none
        (`tools` "none", "local"), or every server it was given (`gate`) has listed its tools to it since it started
        (the application's `listed`; TOOLS_TAKEN ago at least, the harness given time to take the list in -- or, with
        `upto`, by then); ("waiting", those that have not); ("unknown", []) -- which servers it was launched with was
        not kept for it (taken back from an agent service that left no word of this run): nothing now tells them, and
        what an agent like it would be given today is not what this run was (one launched with two servers, one
        listed, the other since withdrawn, would pass). Only "ready" lets anything be typed. Found ready with no
        `upto`, it stays so for the rest of the run (a harness keeps the tools a run has)."""
        if t.tools in ("none", "local", "listed"):
            return "ready", []
        if t.tools != "waiting":
            return "unknown", []
        latest = time.time() - TOOLS_TAKEN if upto is None else upto
        missing: List[ToolServer] = []
        for server in self._resolved(t, s):
            try:
                at = (self.registry.contributions.listed(s.session(), server) or 0) if server.url else 0
            except Exception:  # noqa: BLE001 - the application away (an update's restart): not listed, as far as known
                at = 0
            if not t.since <= at <= latest:
                missing.append(server)
        if missing:
            return "waiting", missing
        if upto is None:
            t.tools, t.gate, t.gate_ids, t.gate_wait = "listed", None, None, None
            if t.waiting is not None:
                t.waiting = None
                self._changed(s.group)
        return "ready", []

    def _resolved(self, t: Terminal, s: Agent) -> List[ToolServer]:
        """The servers the terminal `t` waits for, each with its address: as launched; or, taken back (kept by name
        and its address's id alone: `take_gate`), the address of the server the application gives now under that name
        and with that very id -- found, it is kept for the run; not found (withdrawn, changed, the application
        away), it has no address and counts as not listed. Which servers it waits for is never read from what is
        given now."""
        gate = t.gate or []
        ids = t.gate_ids
        if ids is None or len(ids) != len(gate) or all(server.url for server in gate):
            return gate
        try:
            now = launch.taken_tools(self.registry.contributions.launch(s.session()), s)
        except Exception:  # noqa: BLE001 - the application away: none found this time
            now = []
        found: Dict[Tuple[str, str], ToolServer] = {(server.name, server_id(server)): server for server in now}
        gate = [server if server.url else found.get((server.name, ids[i])) or server for i, server in enumerate(gate)]
        t.gate = gate
        return gate

    def _gated(self, t: Terminal, s: Agent, at: bool, what: str) -> Optional[bool]:
        """One look at whether a message the platform holds for the terminal `t` (`what`) may be typed for its tools:
        True -- this run has them (`_tools_state`); False -- not yet, or not known: it waits; None -- it has waited
        TOOLS_GIVE_UP since its composer was first ready for it, and every message held for the terminal has been
        told not sent (`_tools_gave_up`). The wait counts from the composer being ready (`at`), and goes on whatever
        has the keys after: a dialog over the box does not stop its clock. What is listed after the wait ended does
        not save a message whose wait is over -- it lets the next one in. TOOLS_WAIT into the wait, its log and Chat
        say what it waits for (`waiting`)."""
        now = time.time()
        if t.gate_wait is not None and now >= t.gate_wait + TOOLS_GIVE_UP:      # (first: what came after its wait
            then, late = self._tools_state(t, s, upto=t.gate_wait + TOOLS_GIVE_UP)   # ended is not looked at for it)
            if then != "ready":                      # (not there when its wait ended, whatever has come since)
                self._tools_gave_up(t, late, then)
                return None
        state, missing = self._tools_state(t, s)
        if state == "ready":
            return True
        if state == "unknown":                       # nothing will ever tell this run's tools: no wait helps it, so
            self._tools_gave_up(t, [], state)        # what is held is told not sent now, each its own send
            return None
        if at and t.gate_wait is None:
            t.gate_wait = now                        # (its composer ready: its wait for its tools begins)
        if t.gate_wait is not None and t.waiting is None and now >= t.gate_wait + TOOLS_WAIT:
            t.waiting = f"waiting for its tools: {tools_named(missing)}"
            t.note(f"{what} waits for its tools to be listed "
                   f"({', '.join(server.url for server in missing) or 'not known which'}): typed once they are, told "
                   f"not sent after {TOOLS_GIVE_UP:g}s of waiting for them")
            self._changed(s.group)
        return False

    def _tools_gave_up(self, t: Terminal, missing: List[ToolServer], state: str) -> None:
        """Every message the platform holds for the terminal `t` -- its first, and those behind it, none typed -- told
        not sent, each its own send (`_unsent`), in order: its tools not listed after TOOLS_GIVE_UP of waiting for them
        (`state` "waiting": its run still waits for them -- one sent after waits again, and is typed if they came
        meanwhile); or which tools this run was started with not known (`state` "unknown": a terminal from before the
        agent service that has it now, with no word kept of its launch -- nothing can tell them for this process, so
        at once, and every time, until the agent is closed and opened again; its terminal is left as it is)."""
        with self.lock:
            if self.terminal is not t or t.exited is not None or self.closing:
                return                               # (let go of: kept for the one that takes it back, `detach`)
            texts = t.take_pending()
            with t.held_lock:
                t.draining = False
        n = len(texts)
        if state == "unknown":
            t.note(f"which tools this run was started with is not known (it was started before the agent service "
                   f"that has it now, and nothing of its launch was kept): {n} message{'' if n == 1 else 's'} not "
                   f"sent, and none will be typed into it until it is closed and opened again")
            self._unsent(t, texts, UNKNOWN_TOOLS)
            return
        t.note(f"its tools not listed after {TOOLS_GIVE_UP:g}s of waiting for them "
               f"({', '.join(server.url or server.name for server in missing) or 'not known which'}): {n} message"
               f"{'' if n == 1 else 's'} not sent")
        self._unsent(t, texts, (
            f"its tools ({tools_named(missing)}) were not listed after {TOOLS_GIVE_UP:g}s of waiting for them: it was "
            f"not typed into a run without them, and one sent again waits for them too -- close the agent and start "
            f"it again if they do not come"))

    def _at_started_box(self, t: Terminal, s: Agent, noted: List[Any], what: str
                        ) -> Tuple[bool, Optional[bool]]:
        """One look for a message the platform types once its harness has started (`_first_message`, `_type_held`):
        (True, `at_box`'s answer) where its harness has started (its terminal's `ready`, watched here too: its screen
        may have gone quiet once its box was drawn) and its message box has the keys; else (False, None) -- a dialog or
        a menu it shows noted in its log once each (`noted`: the last one; `what`: what waits on it), and a screen that
        shows neither a menu nor a box its harness's rules know, not started UNSEEN_NOTE on end, noted once with its
        last rows (`noted[1]`: since when; None once noted) -- a harness whose version draws its box otherwise no longer
        holds its message back unseen (codex 0.174.0, 2026-12-07). A harness with no rule for its box (`reads_box`): at
        once, `at_box` saying nothing (None)."""
        reads = t.reads_box()
        if reads and not t.ready:
            t.watch_ready()
        if not reads or t.ready:
            try:
                return True, t.at_box(s)
            except NotAtBox:
                pass
        on = (t.asks() or {}).get("title")
        self._want_panel(t, s)
        if on:
            del noted[1:]                            # (its wait unseen counted again once the menu is gone)
            if on != noted[0]:
                noted[0] = on
                t.note(f"{what} waits: its terminal shows {on!r}")
        elif not t.ready:
            if len(noted) < 2:
                noted.append(time.time())
            elif noted[1] is not None and time.time() - noted[1] >= UNSEEN_NOTE:
                noted[1] = None
                with t.screen_lock:
                    lines = t.screen.lines() if t.screen is not None else []
                rows = [line.strip()[:SHOWN_WIDTH] for line in lines if line.strip()][-SHOWN_ROWS:]
                t.note(f"{what} waits: its terminal shows no message box its harness's rules know, nor a menu, "
                       f"{UNSEEN_NOTE:g}s on -- " + (f"its last rows: {' | '.join(rows)}" if rows else
                                                     "its screen is blank"))
        return False, None

    # -- a panel for a screen no rule knows (panels.py)

    def _panel_fits(self, t: Terminal, s: Agent) -> bool:
        """Whether a panel made on the fly is the way to answer what the terminal `t` shows now (`_no_panel`: no reason
        against it)."""
        return not self._no_panel(t, s)

    def _no_panel(self, t: Terminal, s: Agent) -> str:
        """Why a panel made on the fly is not the way to answer what the terminal `t` shows now; "" where it is: its
        screen read and drawn, something other than its message box with the keys (as it starts: or no box its
        harness's rules know), not the reader's own doing (its terminal's `reader_opened`: a menu they opened is theirs to finish there), no
        dialog its rules read and Chat shows a card for (`watch_shown`: a permission; a menu
        only as it starts -- one its rules could read later has no card, so a panel is made for it), and nothing its
        group's records say it asks (a question, a plan, a permission its hook reported: Chat has a card for each)."""
        if not t.reads_box():
            return "its harness has no rule for its message box"
        if t.exited is not None:
            return "its terminal has ended"
        if t.shown is not None:
            return "a rule of its harness reads what it shows"
        if t.reader_opened():
            return OPENED_THERE
        if t.undrawn() or t.drawing():
            return "its screen is blank or being drawn"
        box = t.box()
        if box in (Box.EMPTY, Box.HOLDS):
            return "its message box has the keys"
        if box is None and t.ready:
            return "its screen says nothing of its message box"
        if t.dialog(menus=not t.ready) is not None:
            return "a rule of its harness reads what it shows"
        try:
            if self.registry.asks_known(s.group, s.id):
                return "its records say what it asks"
        except Exception:  # noqa: BLE001 - its records not read: not known to ask
            pass
        return ""

    def _want_panel(self, t: Terminal, s: Agent) -> None:
        """A message waits on the terminal `t`, whose message box does not have the keys (`_at_started_box`, each
        look): where nothing else says what it asks (`_panel_fits`) and its screen has said the same PANEL_SETTLE on
        end, the model is asked for a panel for it, once per screen (its `paneled`: one made before shown again),
        PANEL_MOST screens at most -- on a thread of its own (`_make_panel`)."""
        now = time.time()
        if t.panel is not None or t.paneling or t.answering or t.keying > now or not self._panel_fits(t, s):
            return
        lines = t.screen_lines()
        sig = panels.signature(lines)
        if not sig:
            return
        if t.panel_seen[0] != sig:
            t.panel_seen = (sig, now)
            return
        if now - t.panel_seen[1] < (PANEL_SETTLE if t.ready else PANEL_SETTLE_STARTING):
            return
        if sig in t.paneled:
            if t.paneled[sig] is not None:
                self._show_panel(t, cast(Dict[str, Any], t.paneled[sig]), sig, lines)
            else:                                    # asked about before, and none made: not asked again
                self._no_panel_made(t, "none could be made for this screen before")
            return
        if len(t.paneled) >= PANEL_MOST:
            self._no_panel_made(t, f"the model was asked about {PANEL_MOST} of its screens already")
            return
        t.paneling = True
        t.paneled[sig] = None
        threading.Thread(target=self._make_panel, args=(t, s, lines, sig), name="ag-panel", daemon=True).start()

    def _make_panel(self, t: Terminal, s: Agent, lines: List[str], sig: str) -> None:
        """The model asked for a panel for the screen `lines` (panels.py's `make`: one call), and the panel shown where
        its terminal still shows that screen."""
        h = harnesses.get(s.harness)
        t.note("its terminal shows something no rule of its harness reads, as a message waits: the model asked for a panel")
        try:
            panel, why = panels.make(s.group, s.id, h.label if h is not None and h.label else str(s.harness), lines)
        except Exception as exc:  # noqa: BLE001 - whatever it was, no panel: the terminal answers it
            panel, why = None, repr(exc)
        finally:
            t.paneling = False
        if panel is None:
            self._no_panel_made(t, why)
            return
        t.paneled[sig] = panel
        self._show_panel(t, panel, sig, lines)

    def _panel_spent(self, t: Terminal) -> bool:
        """Whether no panel will be made for what the terminal `t` shows now: the model was asked about this screen and
        made none, or about PANEL_MOST screens already -- so a message is not held for one (`_take`: refused, as before)."""
        sig = panels.signature(t.screen_lines())
        if sig in t.paneled:
            return t.paneled[sig] is None and not t.paneling
        return len(t.paneled) >= PANEL_MOST

    def _no_panel_made(self, t: Terminal, why: str) -> None:
        """No panel for what the terminal `t` shows (`why`: the model failed, saw nothing asked, or was asked enough):
        said in its log -- and, its harness started and its message box still without the keys, what is held for it
        is not sent, said so in Chat (UNREAD: `_unsent`), in order, each send its own -- as a message was refused there
        before, never left waiting on a screen nothing will answer. As it starts, what is held goes on waiting for its
        message box, as any message sent then does (`_hold_message`)."""
        t.note(f"no panel made: {why}")
        if not t.ready or t.exited is not None or self.terminal is not t or t.box() in (Box.EMPTY, Box.HOLDS):
            return
        self._unsent(t, t.take_held(), UNREAD)

    def _show_panel(self, t: Terminal, panel: Dict[str, Any], sig: str, lines: List[str]) -> None:
        """`panel` shown as what the terminal `t` asks (its `panel`: an ask of the kind a menu is, status.py's
        `shown_ask`), where its screen is still the one it was made for; the page told, and once more when it counts
        (SHOWN_SECONDS on)."""
        if t.exited is not None or self.terminal is not t or t.shown is not None \
                or panels.signature(t.screen_lines()) != sig or t.box() in (Box.EMPTY, Box.HOLDS):
            return
        rows = [line.rstrip() for line in lines if line.strip()]
        shown: Dict[str, Any] = {"title": panel.get("title") or "", "question": panel.get("question") or "", "lines": rows[-40:],
                 "options": list(panel["options"]), "details": list(panel["details"]), "cursor": None, "menu": True,
                 "panel": True, "field": panel["field"], "secret": bool(panel["secret"]), "since": time.time(),
                 "sig": sig, "keys": list(panel["keys"]), "field_keys": list(panel["field_keys"])}   # (the last three
        #                                                                         its driver's own: `asks`)
        t.panel = shown
        t.note(f"a panel shown for what its terminal asks: {shown['title'] or shown['question']!r}"
               + (f" (no options: {panel['unfit']})" if panel["unfit"] else f", {len(shown['options'])} options"))
        t.tell()

        def again() -> None:
            if t.panel is shown:
                t.tell()
        timer = threading.Timer(sessions.SHOWN_SECONDS + 0.1, again)
        timer.daemon = True
        timer.start()

    def _panel_answer(self, ask: Asked, choice: Choice) -> Answered:
        """A panel's answer (`_pick`): the keys of the option picked ({"pick": its place}), or its field's with the
        words typed ({"text": ...}) (panels.py's `typed`), typed into its terminal, where its screen is still the one
        the panel was made for and nothing was typed there since. The panel is let go of: what its screen shows next
        is read anew."""
        with self.lock:
            t = self.terminal
            if t is None:
                raise SessionError("the platform doesn't run this session's terminal. Answer it in the terminal that does.")
            if t.answering:
                raise SessionError("an answer is already being typed")
            panel = t.panel
            if panel is None or (panel["title"], panel["question"], panel["options"]) != (
                    ask.described.get("title"), ask.described.get("said"), ask.described.get("options")):
                raise SessionError("the terminal no longer shows this. Answer it there.")
            if t.typed > panel["since"]:
                raise SessionError("something was typed in the terminal since this appeared. Answer it there.")
            if panels.signature(t.screen_lines()) != panel["sig"]:
                t.panel = None
                raise SessionError("the terminal no longer shows this. Answer it there.")
            place, words = choice.pick, choice.given.get("text")
            if place is not None and 0 <= place < len(panel["keys"]):
                keys, label = panels.typed(panel["keys"][place]), panel["options"][place]
            elif place is None and panel["field"] is not None and isinstance(words, str):
                keys = panels.typed(panel["field_keys"], words)      # AnswerError: nothing typed
                label = panel["field"] if panel["secret"] else " ".join(words.split())[:80]
            else:
                raise answers.AnswerError("pick one of its options")
            sent = Answered(call=ask.id, summary=label, expect=[], at=time.time())
            self.answered = sent
            t.answering = True
            t.panel, t.panel_seen = None, ("", 0.0)
            group = self._now("group")
        t.note(f"answered {panel['title'] or 'its panel'!r} from the page: {label!r} ({len(keys)} keys typed)")
        threading.Thread(target=t.type_keys, args=(keys, None), daemon=True).start()
        self._changed(group)
        return sent

    def _holds_messages(self, t: Terminal) -> bool:
        """Whether a message sent now to the terminal `t` is held (`_hold_message`), not typed or refused: its harness has not
        started (its terminal's `ready`: its box not seen with the keys READY_SECONDS on end -- blank, being drawn, or
        at a menu it shows as it starts, its update, a folder's trust), or a message before it waits to be typed
        (its first, or one held). Once it has started, a menu or a dialog of the reader's own refuses it (`at_box`)."""
        if t.reads_box() and not t.ready:
            t.watch_ready()
        with t.held_lock:
            return (t.draining or bool(t.held) or (t.reads_box() and not t.ready)
                    or t.tools in ("waiting", "unknown"))

    def _hold_message(self, t: Terminal, text: str) -> None:
        """`text` held for the terminal `t`, typed after what waits before it once its message box has the keys
        (`_type_held`, on a thread of its own unless one types for it already): Chat's view has it as sent and not yet
        had (`sent`); a key that stops a turn, typed from the page, takes it back (`type`); its terminal ending
        first, it is not sent -- unless its harness ended to update itself, where it goes to the terminal started
        again (`_restart`)."""
        with t.held_lock:
            t.held.append(text)
            start = not t.draining
            t.draining = True
        t.note("a message held, to be typed once its harness has started and the messages before it have gone in")
        if start:
            threading.Thread(target=self._type_held, args=(t,), name="ag-held", daemon=True).start()

    def _type_held(self, t: Terminal) -> None:
        """What is held for the terminal `t` (`_hold_message`), typed one at a time, in order, each once its harness has
        started and its message box has the keys (`_at_started_box`; `at_box` waits for the one before to have gone in)
        and this run is known to have its tools (`_gated`, as its first message). Until none is held, or its terminal
        is gone -- what is held then its end's (`_follow_terminal`, `_restart`)."""
        noted: List[Optional[str]] = [None]
        while True:
            s = self.row()
            if s is None or t.exited is not None or self.terminal is not t:
                return
            with t.held_lock:
                if not t.held:
                    t.draining = False
                    return
            at, clear = self._at_started_box(t, s, noted, "a held message")
            go = self._gated(t, s, at, "a held message")
            if go is None:
                return                               # (told not sent)
            if not at or not go:
                time.sleep(BOX_POLL if not at else 0.05)
                continue
            with self.lock:
                if self.terminal is not t or t.exited is not None or self.closing:
                    return                           # (let go of: kept for the one that takes it back, `detach`)
                with t.held_lock:
                    text = t.held.pop(0) if t.held else None
                if text is not None:
                    t.paste(text, clear=bool(clear))
                    self._given(text)
            if text is not None:
                t.note("a held message sent")

    def _unsent(self, t: Terminal, texts: List[str], why: str) -> None:
        """Messages that were held for the terminal `t` and are not sent (`why`): `_not_given`, said in its log. None
        waits any more: its wait for its tools, and what Chat said it waited for, are over (the next begins its own)."""
        t.gate_wait, t.waiting = None, None
        self._not_given(texts, why, t.log)

    def _given(self, text: str) -> None:
        """`text` given its harness now -- typed into its terminal, on its command line as it was launched, or given its
        agent: the oldest send of its words it took (`later`) recorded as sent (actions.py's `chat_sent`; another's,
        `delivered` too) -- the record a send has once its harness has it, never before. Nothing for one it did not
        take as a send (a command of the harness's, `/...`; a plan's answer)."""
        said = text.strip()
        with self.lock:
            m = next((m for m in self.later if m.text == said), None)
            if m is None:
                return
            self.later.remove(m)
            group = self._now("group")
        actions.chat_sent(group, self.session_id, m.text, m.at, m.cid)
        if m.sender is not None:
            actions.delivered(group, self.session_id, m.text, m.sender, m.at, m.cid)

    def _not_given(self, texts: List[str], why: str, log: Optional[TextIO]) -> None:
        """Messages it took and never gave its harness (`why`, in Chat's words): each send of them (`later`) recorded as
        not sent (actions.py's `chat_not_sent`: never linked to one stored) and said in Chat (`unsent`, the newest
        UNSENT_KEPT: "not sent: <why>") -- out of what Chat's view has as sent and not yet had (`sent`); how many, said in its log (`log`:
        its terminal's or agent's, while open; None: its log file) -- never their words."""
        if not texts:
            return
        gone: List[SentMessage] = []
        with self.lock:
            for text in texts:
                said = text.strip()
                m = next((m for m in self.later if m.text == said), None)
                if m is not None:
                    self.later.remove(m)
                    gone.append(m)
                    self.unsent.append(UnsentMessage(cid=m.cid, text=m.text, at=m.at, why=f"not sent: {why}",
                                                     sender=m.sender))
                shown = next((x for x in reversed(self.sent) if x.text == said), None)
                if shown is not None:
                    self.sent.remove(shown)
            del self.unsent[:-UNSENT_KEPT]
            group = self._now("group")
        for m in gone:
            actions.chat_not_sent(group, self.session_id, m.cid, why)
        n = len(texts)
        self._note(log, f"{n} waiting message{'' if n == 1 else 's'} not sent: {why}")
        self._changed(group or "")

    def recall(self) -> None:
        """The messages its records say were not sent (`stored_unsent`), put among those it has now, in the order
        sent -- what an agent service before this one had said in Chat, said again. Once, counting only a read that
        was made: where its records could not be read now, it is asked again at the next reading of the session.
        None it has already (its cid). And none at all where the user sent a message between that read and here:
        what it read is from before that message, which leaves them unsaid (`dismissals`). Nothing else is done."""
        if self.unsent_read:
            return
        with self.lock:
            before = self.dismissals
        stored = stored_unsent(self._now("group"), self.session_id)
        if stored is None:
            return                                   # (not read: asked again, nothing concluded)
        with self.lock:
            if self.unsent_read:
                return
            self.unsent_read = True
            if self.dismissals != before:
                return                               # (the user has sent since: those are unsaid, as while it runs)
            have = {u.cid for u in self.unsent if u.cid} | {m.cid for m in (*self.later, *self.sent) if m.cid}
            self.unsent[:0] = [u for u in stored if u.cid not in have]
            self.unsent.sort(key=lambda u: u.at)     # (stable: by when each was sent)
            del self.unsent[:-UNSENT_KEPT]

    def _note(self, log: Optional[TextIO], line: str) -> None:
        """A line of the platform's own in its log: on `log`, while it is open; None: its log file."""
        text = f"--- {sessions.timestamp()} {line}\n"
        if log is not None:
            _write(log, text)
            return
        try:
            with open(sessions.log_path(self.session_id), "a", encoding="utf-8") as fh:
                fh.write(text)
        except OSError:
            pass

    def _follow_terminal(self, t: Terminal) -> None:
        """Its terminal's reader: what it prints, until it exits (its driver's `follow`); then its end recorded. Not
        where the supervisor holds it and this process lets go of it (held.py's Detached): it goes on there, its end
        recorded by the agent service that takes it back."""
        try:
            code = t.follow()
        except held.Detached:
            t.note("the agent service let go of its terminal: it goes on in the supervisor")
            return
        with self.lock:
            closing = self.registry.closing
            t.log.write(f"--- {sessions.timestamp()} terminal exited {code}\n")
            if not (t.restart and code == 0 and not closing):   # (an update's: carried to the next, `_restart`)
                self._unsent(t, t.take_pending(), "its terminal ended")
            t.log.close()
            if self.terminal is not t:
                return
            self.terminal = None
            s = self.row()
            self._retire()                           # (its terminal gone: its run over -- retired before its end is
            #                                          recorded and rung; one started again: a new one)
            self._set(status=RunPhase.STOPPED, ended=time.time(), kept=time.time() if closing or t.kept else 0,
                      **({"turns": max(1, s.turns)} if s and sessions.has_calls(s.group, self.session_id) else {}))
            if t.restart and code == 0 and not closing and s is not None:     # it updated itself (`_pick`)
                threading.Thread(target=self._restart, args=(t,), daemon=True).start()

    def _restart(self, t: Terminal) -> None:
        """Its terminal `t` started again as it was -- its size, its screen, the message it was started with -- once its
        harness ended it to update itself, at a pick of the reader's (`_pick`'s `restarts`): the message, not sent
        before it ended, goes this time. Through the registry, as a command."""
        size = (t.screen.cols, t.screen.rows) if t.screen is not None else (120, 32)
        held = t.take_held()                         # what was held for it, after its message
        try:
            self.registry.terminal(self.session_id, *size, fullscreen=t.fullscreen, prompt=t.prompt)
        except SessionError as exc:
            with open(sessions.log_path(self.session_id), "a", encoding="utf-8") as log:
                log.write(f"--- {sessions.timestamp()} not started again after its update: {exc}"
                          f"{f' -- {len(held)} held messages not sent' if held else ''}\n")
            self._unsent(t, held, "its terminal was not started again")
            return
        with self.lock:
            again = self.terminal
            for text in held:
                if again is not None and again is not t:
                    self._hold_message(again, text)

    # -- its agent run headless

    def _start(self, s: Agent) -> HeadlessAgent:
        """Its agent run headless, one process for the session (its harness's `headless` "session"), the lock held,
        driven by its harness's `headless_driver` (harnesses/driver.py): its opening written, each message given as the
        driver says (`_next`), and each line it prints read by it (`_follow_session`)."""
        if self.registry.closing:
            raise SessionError(CLOSING)
        a = self._started(s, fresh=True)
        a.driver = _rules(s.harness).headless_driver(self.registry._own(s), sessions.resumes(s), s.model,
                                                     s.permission_mode, s.cwd)
        a.driver.skill_root = self.registry.skill_roots.pop(s.id, None)
        try:
            a.write(a.driver.opening())
        except (OSError, ValueError):
            pass                                     # gone already: its reader records its end
        self.agent = a
        self._set(status=RunPhase.STARTING, last_error=None, kept=0)
        a.reader = threading.Thread(target=self._follow_session, args=(a,), name="ag-headless", daemon=True)
        a.reader.start()
        return a

    def _exec(self, s: Agent, text: str) -> HeadlessAgent:
        """A turn of a harness run headless a process per turn (its `headless` "turn": `codex exec`), the message on its
        stdin, the lock held."""
        if self.registry.closing:
            raise SessionError(CLOSING)
        h = _rules(s.harness)
        a = self._started(s, fresh=False)
        a.busy = True
        self.agent = a
        a.give_last(h.headless_message(text))
        self._given(text)
        self._set(status=RunPhase.RUNNING, last_error=None, kept=0)
        a.reader = threading.Thread(target=self._follow_turn, args=(a,), name="ag-headless", daemon=True)
        a.reader.start()
        return a

    def _retire(self) -> None:
        """Its run over -- closed as asked, its terminal gone -- the lock held: its token retired (run_tokens.py's
        `end`), so a command it left running acts as it no more; its next run is given a new one."""
        if self.run_retired:
            return
        from . import session_sync
        file = session_sync.path(home.HOME)
        if file is not None and agents.local_own(self.session_id):
            from lighthouse.utils import run_token
            try:
                digest = None if self.run_token is None else (
                    "" if self.run_token.startswith(run_tokens.LOCAL_ONLY) else run_token.hashed(self.run_token)
                )
                session_sync.retire(file, self.session_id, digest)
            except (OSError, sqlite3.Error) as exc:
                raise SessionError(f"Could not save the run's retirement on this machine: {exc}") from exc
        else:
            try:
                run_tokens.end(self.session_id)
            except Exception:  # noqa: BLE001 - keep the existing server path
                pass
        self.run_token = None
        self.run_retired = True

    def _token(self, fresh: bool) -> str:
        """Its run's token (step 32.2b: run_tokens.py), the lock held: a new one for a new run -- its terminal, its
        headless process for the session (`fresh`) -- or, for a harness run a process per turn (`codex exec`), the one
        its turns have had since this runner first started one, so that a command a turn left running still has a
        good one at the next. Its environment carries it, its tools' calls and its executor's commands."""
        if fresh or self.run_token is None:
            self.run_token = run_tokens.mint_for_runner(self.session_id)
            self.run_retired = False
        return self.run_token

    def _started(self, s: Agent, fresh: bool = True) -> HeadlessAgent:
        """Its agent's process, headless, launched by its harness's class (launch.py's `launched`) for that process --
        started first (drivers/later.py), so the launch knows its id -- the lock held; given its run's token (`_token`:
        a new one, `fresh`, else the one its earlier turns had). SessionError where it cannot be started, or launched
        (the launch's words, in its log too)."""
        if s.machine:                                # (32.3c2) a run on a client runs in a terminal, for now
            raise SessionError(f"an agent on {s.machine} runs in a terminal: open its terminal (its Chat's terminal "
                               f"mode), or start it here to run it headless")
        told = self.registry.told(s)
        token = self._token(fresh)
        args = launch.headless_command(s, sessions.resumes(s), self.registry._own,
                                       lambda a: self.registry.extra_args(a, token, headless=True), told)
        env = launch.actor_env(s, launch.agent_env(), token)
        log = self._log()
        log.write(f"--- {sessions.timestamp()} {s.harness} {shlex.join(launch.unsaid(args, told))}\n")
        later = Later()
        try:
            if held.active():                        # the supervisor's pipes (drivers/held.py), or this process's
                log.flush()
                got = held.spawn(later.argv, later.env(), s.cwd, self._labels(held.HEADLESS, s),
                                 log=sessions.log_path(self.session_id), keep_fd=later.fd)
                a = HeadlessAgent(held.HeldProc(got["name"], got["pid"], got.get("seq") or 0), log)
            else:
                a = HeadlessAgent.start(later.argv, s.cwd, later.env(), log, keep_fd=later.fd)
        except OSError as exc:
            later.started()
            later.drop()
            log.close()
            self._set(status=RunPhase.FAILED, last_error=f"could not start its process: {exc}")
            raise SessionError(f"could not start its process: {exc}") from exc
        later.started()
        try:
            out = launch.launched(s, args, env, a.pid, self.registry.machine(s))
        except SessionError as exc:
            log.write("".join(f"ag: {line}\n" for line in str(exc).splitlines()))
            later.fail(str(exc))
            a.finish()
            log.close()
            self._set(status=RunPhase.FAILED, last_error=str(exc).splitlines()[0] if str(exc) else "it could not be launched")
            raise
        log.write("".join(f"--- {line}\n" for line in (*out.warnings, *out.notes)) +
                  f"--- {sessions.timestamp()} launched {shlex.join(launch.unsaid(out.argv, told))}\n")
        log.flush()
        later.go(out.argv, out.env)
        return a

    def _follow_turn(self, a: HeadlessAgent) -> None:
        """A turn's output, until its process exits, as its harness reads it (`headless_event`): the harness's own id for
        the session (codex's thread: kept as its `harness_id`), its end, an error; then the next waiting message, as a
        turn of its own."""
        sid = self.session_id
        h = harnesses.get(self._now("harness"))
        error = None
        done = False
        try:
            for got in a.events(h):
                if got.get("session") and got["session"] != sid and self._now("harness_id") != got["session"]:
                    self._set(harness_id=got["session"])
                if got.get("ended"):
                    done = True
                if got.get("error"):
                    error = got["error"]
        except held.Detached:                        # let go of: it goes on in the supervisor (`_follow_terminal`)
            return
        code = a.finish()
        with self.lock:
            a.log.write(f"--- {sessions.timestamp()} exited {code}\n")
            a.log.close()
            if self.agent is a:
                self.agent = None
            s = self.row()
            if s is None:
                return
            if done or error:
                s.turns += 1 if done else 0
            ok = done and not error
            self._set(turns=s.turns, status=RunPhase.STOPPED if ok or a.ended else "failed",
                      **({"ended": time.time()} if a.ended else      # a turn's own end leaves it ready, not closed:
                         {"kept": time.time()} if ok else {}),       # Idle, though its process is gone
                      **({} if ok or a.ended else {"last_error": error or sessions.why_ended(sid) or
                                                   f"{h.label if h else 'the agent'} exited ({code}); see {sessions.log_path(sid)}"}))
            if a.queue and not a.ended and not self.registry.closing:     # what was sent meanwhile: the next turn
                b = self._exec(self._agent_now(), a.queue.pop(0))
                b.queue = a.queue
            elif a.queue:
                dropped = list(a.queue)
                a.queue.clear()
                self._not_given(dropped, "the platform closed" if self.registry.closing else "its agent ended", a.log)

    def _hold(self, a: HeadlessAgent, yields: bool) -> Optional[bool]:
        """Its agent's process gives way to another opening the session (`yields`), or stops giving way (the context
        code's `hold`, in this process: sessions.py's `hold`). Whether it still has the session; None when that could
        not be told."""
        s = self.row()
        if s is None:
            return None
        return sessions.hold(s.group, self.session_id, a.pid, yields)

    def _taken_words(self) -> str:
        """Why a message is refused once another process took the session over: that one named, and what to do."""
        s = self.row()
        held = sessions.holder(s.group, self.session_id) if s is not None else None
        who = f": {claims.named(held.pid)}" if held is not None else ""
        return f"another process took over the session{who}. Close it there, or go on in that one."

    def _next(self, a: HeadlessAgent) -> None:
        """The next waiting message to its agent, as a turn (the lock held). One that was giving way stops first; if
        another process took the session meanwhile, the message is refused."""
        if not a.queue:
            return
        if a.yielding:
            if self._hold(a, False) is False:
                a.taken = True
                dropped = list(a.queue)
                a.queue.clear()
                self._not_given(dropped, "another process took over the session", a.log)
                self._set(status=RunPhase.FAILED, last_error=self._taken_words())
                return
            a.yielding = False
        d = a.driver if a.driver is not None else drive.Driver(_rules(self._now("harness")))
        while a.queue:                              # one a turn; a driver that steers: each at once
            text = a.queue.pop(0)
            a.keys += 1
            try:
                a.write(d.message(text, a.keys))
            except (OSError, ValueError) as exc:
                a.queue.insert(0, text)
                self._set(status=RunPhase.FAILED, last_error=f"the agent is gone: {exc}")
                return
            a.given.append((a.keys, text, a.busy))  # into a turn under way: it waits until taken in
            self._given(text)
            a.busy = True
            if not d.steers:
                break
        a.busy = True
        self._set(status=RunPhase.RUNNING)

    def _follow_session(self, a: HeadlessAgent) -> None:
        """Its agent's stdout, until it exits, each line read by its driver (`_read`): what it took in, each turn's begin
        and end -- the next waiting message given then -- what it asks; then its end."""
        sid = self.session_id
        if a.driver is None:
            a.driver = drive.Driver(_rules(self._now("harness")))
        try:
            for event in a.lines():
                with self.lock:
                    facts = a.driver.read(event)
                    if facts:
                        try:
                            self._read(a, facts)
                        except Exception as exc:     # a fact it could not record: said, the reading goes on
                            a.log.write(f"--- {sessions.timestamp()} not read: {type(exc).__name__}: {exc}\n")
        except held.Detached:                        # let go of: it goes on in the supervisor (`_follow_terminal`)
            return
        code = a.finish()
        with self.lock:
            closing = self.registry.closing
            a.log.write(f"--- {sessions.timestamp()} exited {code}\n")
            a.log.close()
            if self.agent is not a:
                return
            self.agent = None
            waiting = bool(a.queue) and not a.taken
            ok = a.ended or closing or a.kept or ((code == 0 or a.yielding or a.taken) and not a.busy)   # as asked
            s = self.row()
            if a.ended and a.busy and s and not s.turns and sessions.has_calls(s.group, sid):
                self._set(turns=1)                   # cut off in its first turn, after a call: Claude Code kept it, resumed
            if a.ended:                              # (closed as asked: its run over -- not a turn's own process)
                self._retire()
            self._set(status=RunPhase.STOPPED if ok else "failed", ended=time.time(),
                      kept=time.time() if (closing or a.kept) and not a.taken else 0,
                      **({} if ok else {"last_error": sessions.why_ended(sid) or
                                        f"the agent exited ({code}); see {sessions.log_path(sid)}"}))
            if waiting:                              # messages sent while it was ending: a new process takes them
                try:
                    b = self._start(self._agent_now())
                    b.queue = a.queue
                    self._next(b)
                except SessionError as exc:
                    dropped = list(a.queue)
                    a.queue.clear()
                    self._not_given(dropped, f"its agent could not be started again ({exc})", None)
            elif a.queue:
                dropped = list(a.queue)
                a.queue.clear()
                self._not_given(dropped, "another process took over the session" if a.taken else "its agent ended", None)

    def _read(self, a: HeadlessAgent, facts: List[Dict[str, Any]]) -> None:
        """What its driver read of a line it printed (driver.py's facts), the lock held: a reply its protocol needs
        written; its own id for the session kept; a message taken in, or dropped, no longer waiting on it; a turn's begin
        (one it began by itself too) and end -- the next waiting message given, or, nothing waiting, it gives way; what
        it asks, until it is answered or no longer waits on it."""
        for f in facts:
            if drive.WRITE in f:
                try:
                    a.write([f[drive.WRITE]])
                except (OSError, ValueError):
                    pass                             # gone: its end is read below
            elif drive.SESSION in f:
                own = str(f[drive.SESSION])
                if own != self.session_id and self._now("harness_id") != own:
                    self._set(harness_id=own)
            elif drive.TOOK in f or drive.DROPPED in f:
                key = f.get(drive.TOOK, f.get(drive.DROPPED))
                gone = [text for k, text, _ in a.given if k == key]
                a.given = [g for g in a.given if g[0] != key]
                if drive.DROPPED in f and gone:
                    a.log.write(f"--- {sessions.timestamp()} dropped with its stopped turn: {gone[0][:200]!r}\n")
                self._changed(self._now("group"))
            elif drive.BEGAN in f:
                if not a.busy:
                    a.busy = True
                    self._set(status=RunPhase.RUNNING)
            elif drive.ENDED in f:
                a.busy = False
                a.asks.clear()
                s = self.row()
                self._set(turns=(s.turns if s is not None else 0) + 1, status=RunPhase.IDLE, last_error=f.get("error"))
                if a.queue:
                    self._next(a)
                elif not a.given:                    # nothing waits: idle, it gives way
                    a.yielding = self._hold(a, True) is True
            elif drive.ASK in f:
                ask: drive.Ask = f[drive.ASK]
                a.asks[ask.id] = ask
                if not ask.recorded:                 # neither its record nor a hook says it asked: the platform does
                    actions.asked(self._now("group"), self.session_id, ask.asked(_ask_key(ask)))
                self._changed(self._now("group"))
            elif drive.SETTLED in f:
                gone = a.asks.pop(str(f[drive.SETTLED]), None)
                if gone is not None and not gone.recorded:
                    actions.ask_settled(self._now("group"), self.session_id, _ask_key(gone), how="dropped")
                self._changed(self._now("group"))
            elif drive.FAILED in f:
                a.log.write(f"--- {sessions.timestamp()} {f[drive.FAILED]}\n")

    def interrupt(self) -> bool:
        """A key that stops a turn (Esc), for its agent run headless with no terminal: its turn stopped by its driver
        (`interrupt`), the process left running -- True; False where it has a terminal, or no agent running, or one whose
        driver cannot stop a turn (only ending its process could)."""
        with self.lock:
            a = self.agent
            if self.terminal is not None or a is None or not a.running() or a.driver is None \
                    or not a.driver.interrupts:
                return False
            lines = a.driver.interrupt()
            if not lines and not a.driver.stopping:
                return False                         # nothing to stop (`stopping` with none written: a turn stopped
            #                                          once it can be -- codex's, its id not known yet)
            try:
                a.write(lines)
            except (OSError, ValueError):
                return False
            a.stopped_at = time.time()
            a.log.write(f"--- {sessions.timestamp()} interrupted from the page\n")
            self._changed(self._now("group"))
            return True

    # -- taken back after a restart (the supervisor held its process meanwhile: drivers/held.py)

    def _take_back_there(self, machine: str) -> None:
        """(32.3c2) A process the client `machine` holds for this session -- one an agent service from before started
        there, not reached as this one started (registry.py's `unreached`) -- taken back (`reattach`), the newest
        running one; the others let go of. Nothing where none runs there, or the client is not reached now (its
        launch there is refused then, plainly)."""
        listings = held.held(machine).get(self.session_id) or []
        running = sorted((p for p in listings if p.state == "running"), key=lambda p: p.started)
        if not running:
            return
        *older, newest = running
        for listing in older:
            held.let_go(listing.name, machine)
        self.reattach(newest)

    def reattach(self, listing: held.Listing) -> None:
        """The process the supervisor held for this session while no agent service was there (`listing`) taken back
        (`_take_back`), then what the agent service that let go of it had taken for it and not given it, given it once
        (`_carry`)."""
        self._take_back(listing)
        self._carry(listing.since)

    def _take_back(self, listing: held.Listing) -> None:
        """The process the supervisor held for this session while no agent service was there (`listing`, held.py's
        `held`) taken back: its terminal -- what its ring keeps read now, its screen drawn from it, then drawn whole by
        its harness again (`redraw_whole`) before the platform types into it -- or its headless agent, read on from
        where the last reader left off, busy as its row says. Its readers go on as they would have; an end that came
        meanwhile is recorded as they record one."""
        s = self.row()
        log = self._log()
        log.write(f"--- {sessions.timestamp()} taken back after the agent service restarted (pid {listing.pid}, "
                  f"{listing.state}{f', on {listing.machine}' if listing.machine else ''})\n")
        with self.lock:
            if listing.kind == held.TERMINAL:
                c = held.client(listing.machine)
                try:
                    if c is None:
                        raise OSError("no supervisor")
                    cols, rows = c.size(listing.name)
                except Exception:  # noqa: BLE001 - its terminal gone: its end read below
                    cols, rows = 120, 32
                t = held.HeldTerminal(listing.pid, -1, log, listing.fullscreen, cols, rows)
                t.run = listing.run
                t.bind(listing.name, 0, listing.machine)
                self._wire(t, self._agent_now())
                t.since, t.ready = listing.since or time.time(), True
                t.redrawn.clear()
                t.catch_up()
                self.terminal = t
                t.reader = threading.Thread(target=self._follow_terminal, args=(t,), name="ag-terminal", daemon=True)
                t.reader.start()
                if t.exited is None and listing.state == "running":
                    t.redraw_whole()
                else:
                    t.redrawn.set()
                return
            a = HeadlessAgent(held.HeldProc(listing.name, listing.pid, listing.read), log)
            a.since = listing.since or time.time()
            a.busy = s is not None and s.status == RunPhase.RUNNING
            if listing.headless != "turn" and s is not None:      # its protocol read on where it was: no opening again
                a.driver = _rules(s.harness).headless_driver(self.registry._own(s), True, s.model, s.permission_mode,
                                                             s.cwd)
                a.driver.taken_back(self.registry._own(s), a.busy)
            self.agent = a
            follow = self._follow_turn if listing.headless == "turn" else self._follow_session
            a.reader = threading.Thread(target=follow, args=(a,), name="ag-headless", daemon=True)
            a.reader.start()

    def detach(self) -> None:
        """This process lets go of its agents (the agent service stopping, under a supervisor that holds them): its
        commands refused from now on, none waited for; its readers end as the supervisor's connection closes; what it
        has taken and not given its harness kept for the one that takes them back (`_keep`)."""
        with self._waiting:
            self.closing = True
            dropped = list(self._commands)
            self._commands.clear()
            self._waiting.notify_all()
        for command in dropped:
            command.error = SessionError(CLOSING)
            command.done.set()
        self._keep()

    def _keep(self) -> None:
        """(`detach`) What it has taken and not given its harness, in order -- its terminal's first message and those
        held, its agent's waiting ones -- taken from them here, the lock held, so that none of its own threads gives one
        after; each with its send as Chat knows it (`later`); and those it never gave (`unsent`): kept for the agent
        service that takes its process back (pending.py; `_carry`). Kept for every process it has, nothing waiting
        too: the one that takes it back then knows it was let go of, not left (`_lost_since`). Its terminal's tools are
        looked at once first (`_tools_state`, as `_type_held` does): a run whose servers have listed them is kept as
        having them -- what the application told of its listings dies with this service, and a run that has had nothing
        typed into it since its start has never been looked at, so the one that takes it back would wait for good."""
        t, s = self.terminal, self.row()
        if t is not None and s is not None and t.tools == "waiting":
            self._tools_state(t, s)
        with self.lock:
            self.closing = True
            t, a = self.terminal, self.agent
            if t is None and a is None and not self.unsent:
                return
            first = t.first if t is not None else None
            texts = t.take_pending() if t is not None else []
            queued = list(a.queue) if a is not None else []
            if a is not None:
                a.queue.clear()
            later = list(self.later)
            messages: List[Dict[str, Any]] = []
            for i, text in enumerate(texts + queued):
                m = next((x for x in later if x.text == text.strip()), None)
                if m is not None:
                    later.remove(m)
                messages.append({"text": text, "cid": m.cid if m else None, "at": m.at if m else None,
                                 "sender": m.sender if m else None, "first": first is not None and i == 0,
                                 "queued": i >= len(texts)})
            unsent = [dataclasses.asdict(u) for u in self.unsent]
            gate = kept_gate(t) if t is not None else None
        try:
            pending.write(self.session_id, {"messages": messages, "unsent": unsent, "at": time.time(), "gate": gate})
        except OSError as exc:
            self._note(None, f"what it has yet to give not kept for the agent service after ({exc}): that one says "
                             f"what it never gave not sent")
            return
        if messages:
            n = len(messages)
            self._note(None, f"{n} message{'' if n == 1 else 's'} it has yet to give kept for the agent service that "
                             f"takes it back")

    def _carry(self, since: Optional[float]) -> None:
        """(`reattach`) What the agent service that let go of its process kept for it (`_keep`; pending.py's `take`):
        each message once -- one whose send this runner has already (its cid) not again -- given its harness as it
        would have been: its terminal's first message once its tools are listed and its message box has the keys
        (`_first_message`), the rest after it, in order (`_type_held`); its agent's at its turn's end (`_next`); and those
        it never gave, said again. Its process gone meanwhile: not sent, said. Nothing kept: that agent service ended
        without letting go, and what it had taken since `since` is said not sent (`_lost_since`)."""
        kept = pending.take(self.session_id)
        t = self.terminal
        if t is not None:                            # (its tools as that agent service knew them; none kept, or
            take_gate(t, (kept or {}).get("gate"))   #  another run's: not known -- nothing typed on a guess)
        if kept is None:
            self._lost_since(since)
            return
        first: Optional[str] = None
        texts: List[str] = []
        gone: List[str] = []
        with self.lock:
            have = {m.cid for m in (*self.later, *self.sent) if m.cid}
            for e in _records(kept, "messages"):
                text, cid = str(e.get("text") or ""), str(e.get("cid") or "")
                if not text.strip() or (cid and cid in have):
                    continue
                if cid:
                    m = SentMessage(cid=cid, text=text.strip(), at=float(e.get("at") or time.time()), sender=_sender(e))
                    self.later.append(m)
                    self.sent.append(m)
                    have.add(cid)
                if e.get("first") and first is None and not texts:
                    first = text
                else:
                    texts.append(text)
            told = {u.cid for u in self.unsent if u.cid}
            for u in _records(kept, "unsent"):
                cid = str(u.get("cid") or "") or None
                if str(u.get("text") or "").strip() and not (cid and cid in told):
                    self.unsent.append(UnsentMessage(cid=cid, text=str(u["text"]), at=float(u.get("at") or 0),
                                                     why=str(u.get("why") or ""), sender=_sender(u)))
            del self.unsent[:-UNSENT_KEPT]
            t, a = self.terminal, self.agent
            typing = None
            if first is None and not texts:
                pass
            elif t is not None and t.exited is None:
                with t.held_lock:
                    t.held = texts + t.held
                    if first is not None:
                        t.first = first
                    start = not t.draining
                    t.draining = True
                if start:
                    typing = (self._resume_first, (t, first)) if first is not None else (self._resume_held, (t,))
            elif a is not None and a.running():
                a.queue = ([first] if first is not None else []) + texts + a.queue
                if not a.busy or (a.driver is not None and a.driver.steers):
                    self._next(a)
            else:
                gone = ([first] if first is not None else []) + texts
            group = self._now("group")
        if typing is not None:
            threading.Thread(target=typing[0], args=typing[1], name="ag-carried", daemon=True).start()
        n = (1 if first is not None else 0) + len(texts) - len(gone)
        if n > 0:
            self._note(None, f"{n} message{'' if n == 1 else 's'} the agent service before had yet to give taken on, "
                             f"to be given in order")
        if gone:
            self._not_given(gone, "its process ended before it was typed", None)
        self._changed(group or "")

    def _resume_held(self, t: Terminal) -> None:
        """(`_carry`) What was held for its terminal, carried: typed as `_type_held` types it, behind this run's own
        tools as the agent service before knew them (`take_gate`)."""
        self._type_held(t)

    def _resume_first(self, t: Terminal, text: str) -> None:
        """(`_carry`) Its terminal's first message, carried: typed as `_first_message` types one -- once this run has
        the tools it was launched with, as kept for it (`take_gate`), never as an agent like it would be given now."""
        self._first_message(t, text)

    def _lost_since(self, since: Optional[float]) -> None:
        """(`_carry`, nothing kept) What the agent service before took for it since its process started (`since`, less
        LOST_BEFORE: a first message is taken just before) and never said it gave: each send it recorded as being sent
        (chat_sending) with no record of its having been sent (chat_sent), of its failing, or of the harness having
        stored it (chat_stored) -- said not sent (`LOST`), never typed again: whether it went in before that agent
        service ended is not known."""
        s = self.row()
        if s is None or not s.group:
            return
        from lighthouse.agents.knowledge.agents import agent_records
        try:
            conn = store.group_db(s.group)
            if conn is None:
                return
            try:
                facts = agent_records.facts_of(conn, self.session_id, ("chat_sending", "chat_sent", "chat_stored"),
                                               LOST_READ)
            finally:
                conn.close()
        except sqlite3.Error:
            return
        sending: Dict[str, Dict[str, Any]] = {}
        settled: Set[str] = set()
        for kind, p in facts:
            cid = str(p.get("cid") or "")
            if not cid:
                continue
            if kind != "chat_sending" or p.get("failed"):
                settled.add(cid)
            elif isinstance(p.get("at"), (int, float)) and (since is None or p["at"] >= since - LOST_BEFORE):
                sending[cid] = p
        lost = [p for cid, p in sending.items() if cid not in settled and str(p.get("text") or "").strip()]
        if not lost:
            return
        with self.lock:
            for p in lost:
                self.unsent.append(UnsentMessage(cid=str(p["cid"]), text=str(p["text"]).strip(), at=float(p["at"]),
                                                 why=LOST, sender=_sender(p)))
            del self.unsent[:-UNSENT_KEPT]
        for p in lost:
            actions.chat_not_sent(s.group, self.session_id, str(p["cid"]), LOST)
        n = len(lost)
        self._note(None, f"{n} message{'' if n == 1 else 's'} the agent service before took and never said it gave: "
                         f"not sent, said in Chat")
        self._changed(s.group)

    # -- the platform's end

    def begin_close(self) -> None:
        """The platform's end, begun: the commands waiting refused (CLOSING), and those after; its terminal hung up; its
        agent's queue dropped and its stdin closed, so it ends after its turn. Nothing waited for yet (`finish_close`)."""
        with self._waiting:
            self.closing = True
            dropped = list(self._commands)
            self._commands.clear()
            self._waiting.notify_all()
        for command in dropped:
            command.error = SessionError(CLOSING)
            command.done.set()
        with self.lock:
            self.ending = (self.terminal, self.agent)
            t, a = self.ending
            if t is not None:
                t.hang_up()
            if a is not None:
                dropped = list(a.queue)
                a.queue.clear()          # nothing more to send: not started again
                self._not_given(dropped, "the platform closed", a.log)
        if a is not None:
            try:
                a.proc.stdin.close()
            except OSError:
                pass

    def finish_close(self) -> None:
        """Once `begin_close`: its agent given 5 s to end, then stopped; its readers waited for, so each end is recorded
        (kept: the platform's end did not close it); its terminal killed if still there after 5 s. Those `begin_close`
        ended (`ending`): a reader lets go of its terminal or agent as it ends, before it records that end."""
        t, a = self.ending
        if a is not None:
            try:
                a.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                a.proc.terminate()
            if a.reader is not None:
                a.reader.join(timeout=5)
        if t is not None and t.reader is not None:
            t.reader.join(timeout=5)
            if t.reader.is_alive():
                t.kill()
                t.reader.join(timeout=2)

    def join(self, timeout: float) -> None:
        """Its thread waited for, up to `timeout` seconds: the command it runs, ended."""
        worker = self._worker
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=max(0.0, timeout))


#: The commands that type into the terminal (`keys_ahead`).
_TYPING = (Runner.send, Runner.answer, Runner.type, Runner.type_rename)
