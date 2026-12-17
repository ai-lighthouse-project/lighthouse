"""An agent's terminal (the runtime's terminal driver): its harness's own interactive UI -- `ag --quiet --gatherer G
claude ...`, as a terminal outside would run it -- in a pseudo-terminal of its own (the runtime's ptys), which the page
draws (xterm.js). What it printed is kept, the last TERM_KEEP bytes, so a page that comes back redraws it (`output`);
what the page types reaches it as typed (`type`), and its size (`resize`). A full screen draws only what changed, so once
what is kept no longer holds the last time it was drawn whole, a page replaying it would miss whatever has not changed
since -- Claude Code's input box, its status line: its process is made to draw it all again (`redraw`).

Its SCREEN, as what it printed draws it (harness_kit's Screen), is read for what a message typed now would go into
(`box`: its message box, empty or holding something, or away -- a dialog, a menu, a question has the keys), and for a
permission dialog or a menu it shows (`dialog`, watched as it draws: `watch_shown`). A message from a view is typed only
into its message box, empty (`at_box`), pasted as one block then entered (`paste`); an answer's keys one at a time, as
if picked there (`type_keys`); a key that stops a turn, typed while the platform's own keys go in, after them (`type`).

    Terminal         one session's terminal: the process, what it printed, its screen, and what was typed in it
    drafted(n, keys) the characters typed into its input box and not sent, after `keys`

Its runner (runner.py) starts it, reads it on a thread of its own (`follow`) and records its end; `row` and `on_change`
are the runner's: the session's row as its table has it now, and what tells the page it changed.
"""

import re
import sqlite3
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, TextIO, Tuple

from lighthouse.agents.execution import harnesses
from lighthouse.agents.execution.harnesses.base import AT_DENY, AT_OPTION, Box
from lighthouse.utils.terminal.screen import Screen
from lighthouse.agents.model.agent import Agent, Answered, GroupId, HarnessName

from lighthouse.agents.execution.runtime import actions, sessions
from lighthouse.agents.execution.runtime.errors import NotAtBox, SessionError
from lighthouse.utils.terminal import ptys
from lighthouse.agents import db as store

TERM_KEEP = 512 * 1024             # how much of a terminal's output is kept, for a page that comes back
PASTE_ENTER = 0.15                 # after a message is pasted into a terminal, how long before its Enter
CLEAR_GAP = 0.2                    # after Claude Code's input box is emptied (Ctrl+C), how long before a message is pasted
STOP_KEYS = ("\x1b", "\x03")       # keys that stop a turn: Esc, Ctrl+C
ESC = STOP_KEYS[0]
KEYS_GAP = 0.1                     # around the platform's own keys (a paste, an answer): a stop key typed is kept this far off
HOLD_MAX = 10.0                    # a stop key held while the platform's own keys go in, at most this long
ANSWER_GAP = 0.1                   # between the keys of an answer typed into a dialog: several at once are one input to it
#                                    (Claude Code 2.1.346's question dialog, 2026-12-13: four questions answered right with
#                                    its keys 0.05 s apart, not at all with none between them; 0.3 until then, 1.6 s for them)
CLOSE_SECONDS = 3.0                # a permission's keys typed in: how long its terminal is watched for its dialog to close
DENY_SECONDS = 1.5                 # a permission's No: how long its dialog is watched for the cursor to reach it (AT_DENY)
READY_SECONDS = 1.0                # a terminal's message box with the keys this long: its harness has started, its menus
#                                    (an update, a folder to trust) behind it -- a menu after that is the reader's own
#                                    (`watch_shown`); Codex draws its composer for a moment between two of them
CLEARED = b"\x1b[2J"               # a full screen clearing it, to draw it all again (Claude Code's, at its start and each resize)
REDRAW_WAIT = 1.0                  # a full screen made a row shorter (`redraw`): how long it is given to draw, before it is put back
BOX_SETTLE = 0.5                   # a terminal's message box not shown empty: how long its screen is watched for it to be (a
                                   # program hides its cursor while it draws, clears its screen first, or draws in a
                                   # synchronized update), before a message for it is refused (`at_box`)
SYNC_MOST = 1.0                    # a synchronized update (its screen's `drawing`) open this long: shown, as terminals time one out
REDRAWN_WAIT = 3.0                 # a terminal taken back after the agent service restarted (`redraw_whole`): how long what
                                   # the platform types waits for its screen to be drawn whole again, before it is refused
QUIET = 0.15                       # ... its harness drawn: no more output this long after it began to
#: What a page's terminal sends that no one typed: focus in and out, the terminal's answers to the program's
#: questions (device attributes, cursor position, OSC replies), mouse reports. Not typing: a dialog is as it was.
REPORTS = re.compile(r"\x1b\[[IO]|\x1b\[[?>]?[\d;]*[cRn]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1bP[^\x1b]*\x1b\\|\x1b\[<[\d;]*[Mm]")
# A key that is no character in the input box: an escape sequence (an arrow, a function key, a paste's brackets) whole.
NOT_TYPED = re.compile(r"\x1b(?:\[[\d;?]*[ -/]*[@-~]|O.|.)?")


def drafted(n: int, keys: str) -> int:
    """How many characters the reader has typed into the terminal's input box and not sent, after `keys`, of `n`
    before: Enter sends them, Ctrl+C empties the box (Claude Code's, of any it holds), a Backspace takes one back,
    any other character adds one. A count, never sure -- a dialog's keys count too -- so a rename waits on it
    (`box_is_free`) rather than add to what the reader wrote."""
    for ch in NOT_TYPED.sub("", keys):
        if ch in "\r\x03":
            n = 0
        elif ch in "\x7f\b":
            n = max(0, n - 1)
        elif ch >= " ":
            n += 1
    return n


def clamped(cols: int, rows: int):
    """A size the page asks for, made one a terminal can be: 20 to 500 columns, 5 to 200 rows."""
    return max(20, min(int(cols), 500)), max(5, min(int(rows), 200))


class Terminal(ptys.Pty):
    """One session's terminal: the process in its pseudo-terminal, what it printed, and its screen (module doc)."""

    def __init__(self, pid: int, fd: int, log: TextIO, fullscreen: bool = False, cols: int = 0, rows: int = 0):
        super().__init__(pid, fd)
        self.log, self.fullscreen = log, fullscreen
        self.since = time.time()        # when it started
        self.typed = 0.0                # when anything was last typed into it (epoch seconds): keys, a message
        self.keyed = 0.0                # when the reader last typed into it themselves: keys from the page (`_typed`), or a
        #                                 command of its harness's sent from a view ("/model": runner.py's `_take`)
        self.messaged = 0.0             # when a message for its model was last pasted into it (`paste`)
        self.freed = 0.0                # when its message box was last seen empty, with the keys (`at_box`)
        self.stop_asked = 0.0           # when a key that stops a turn last came from the page (`type`), typed yet or not
        self.stopped = 0.0              # when the last thing typed was a key that stops a turn alone (STOP_KEYS); 0: it was not
        self.input_lock = threading.Lock()  # direct keys and a question cancellation, one at a time
        self.answering = False          # an answer's keys being typed into it (`type_keys`)
        self.keying = 0.0               # until when a message the platform pastes goes into it (`paste`)
        self.pasted = 0.0               # when it last pasted one: a stop key waits until the harness has taken it (`type`)
        self.prompted = 0.0             # when it was started with its first message on its command line: a stop key
        #                                 waits until the harness has begun that turn (`unsent`)
        self.session_id = ""            # the session it runs, its harness and group, as it was started
        self.harness: Optional[HarnessName] = None
        self.group: Optional[GroupId] = None
        self.row: Callable[[], Optional[Agent]] = lambda: None   # the session's agent now, while this is its terminal
        self.ahead: Callable[[], bool] = lambda: False   # whether the platform's own keys are handed to its runner and
        #                                 not typed yet -- a message, an answer, keys: a stop key waits for them (`type`)
        self.on_change: Callable[[str, str], None] = lambda group, session_id: None   # (group, session id): what
        #                                 the page shows of it changed
        self.boxed: Optional[str] = None     # its message box as last seen after a stop key (`follow`)
        self.shown: Optional[Dict[str, Any]] = None    # the permission dialog its screen shows (`watch_shown`), and `since` --
        #                                      or, as it starts, a menu of its harness's (`menu`)
        self.panel: Optional[Dict[str, Any]] = None    # a panel made on the fly for a screen no rule knows (panels.py;
        #                                 runner.py's `_want_panel`): as `shown`, with `panel`, its options' `keys` and its screen's `sig`
        self.paneling = False           # the model is being asked for one
        self.paneled: Dict[str, Optional[Dict[str, Any]]] = {}   # what each screen asked about came to, by its signature
        self.panel_seen: Tuple[str, float] = ("", 0.0)   # the screen a waiting message last met, and since when
        self.ready = False              # its message box seen with the keys READY_SECONDS on end: started (`watch_ready`)
        self.ready_lock = threading.Lock()
        self.box_seen = 0.0             # since when its message box has had the keys, until then; 0: it has not now
        self.prompt: Optional[str] = None    # the message it was started with
        self.first: Optional[str] = None     # its first message, while it waits to be typed (runner.py's
        #                                 `_first_message`): None once typed, or taken back (`take_pending`)
        self.held: List[str] = []       # messages from a view that wait -- for its harness to start, or behind the one
        #                                 before them -- to be typed in order (runner.py's `_hold_message`)
        self.held_lock = threading.Lock()
        self.draining = False           # a thread of its runner's types its first message or what is held (`_type_held`)
        # Whether this run has the tools it was launched with (runner.py's `_tools_state`): while it is not known to,
        # nothing the platform holds for it is typed.
        self.gate: Optional[List[Any]] = None    # the tool servers it was launched with that have not all listed yet
        self.tools = "none"             # "none": launched with no tool server; "local": started without its server,
        #                                 given none (its harness's own alone, for the whole run); "waiting": `gate`
        #                                 not all listed yet; "listed": all have; "unknown": not established (taken
        #                                 back from an agent service that kept no word of it)
        self.run = ""                   # this run's own id, made as it was launched and kept by the supervisor that
        #                                 holds it (its labels): what is kept of its tools is told apart by it
        self.gate_ids: Optional[List[str]] = None    # taken back: each of `gate`'s address's id, as kept (no address is)
        self.gate_wait: Optional[float] = None   # since when a message has waited for them, its composer ready
        self.waiting: Optional[str] = None       # what Chat says a message waits for, once it has waited a while
        self.restart = False            # started again once it ends, as its harness ends to update itself (a pick's)
        self.drafted = 0                # characters the reader typed into its input box and has not sent (`drafted`)
        self.kept = False               # put away: its end is kept
        self.drawn = -1                 # where in what it printed it last cleared its screen (CLEARED), to draw it all
        self.sizing = threading.Lock()  # its size set by one at a time: the page's (`resize`), or `redraw`'s
        self.redrawing = False          # `redraw` at it
        self.screen = Screen(cols, rows) if cols and rows else None   # its screen as what it printed draws it (`box`):
        self.screen_lock = threading.Lock()                           # a harness's terminal's, fed by its reader
        self.reader: Optional[threading.Thread] = None
        self.redrawn = threading.Event()     # its screen as drawn whole since this process has held it: set at once for
        self.redrawn.set()                   # one it started; one taken back after a restart, once drawn (`redraw_whole`)

    def tell(self) -> None:
        """The page told: what it shows of this terminal changed."""
        self.on_change(self.group or "", self.session_id)

    def take_held(self) -> List[str]:
        """What is held (`held`), taken: none held after."""
        with self.held_lock:
            got, self.held = self.held, []
        return got

    def take_first(self) -> Optional[str]:
        """Its first message (`first`), taken as it is typed: None where it was taken back meanwhile."""
        with self.held_lock:
            got, self.first = self.first, None
        return got

    def take_pending(self) -> List[str]:
        """Every message the platform has yet to type into it, taken: its first (`first`), then what is held."""
        with self.held_lock:
            got = ([self.first] if self.first is not None else []) + self.held
            self.first, self.held = None, []
        return got

    def note(self, line: str) -> None:
        """A line of the platform's own in its log (sessions.py's `log_path`), as its start and end are written; none
        once its reader has closed the log, at its end."""
        try:
            self.log.write(f"--- {sessions.timestamp()} {line}\n")
        except (OSError, ValueError):
            pass

    # -- what it prints

    def keep(self, chunk: bytes, limit: int) -> None:
        """`chunk` kept (Pty's), and where it cleared its screen to draw it all again (`drawn`): one split across two
        reads found too."""
        with self.changed:
            back = bytes(self.out[-(len(CLEARED) - 1):])
            at = (back + chunk).rfind(CLEARED)
            if at >= 0:
                self.drawn = self.end - len(back) + at
            super().keep(chunk, limit)

    def follow(self) -> int:
        """What it prints, until it exits: kept, its screen drawn, the pages watching it woken -- and, a stop key typed
        lately, Chat's view told what its box now shows (agents.now's terminal). Then its end: -> its exit code. Its reader's."""
        while True:
            chunk = self.read()
            if not chunk:
                break
            self.take(chunk)
        return self.finish()

    def take(self, chunk: bytes) -> None:
        """What it printed next, read: kept, its screen drawn, what it shows watched (`follow`)."""
        self.keep(chunk, TERM_KEEP)
        with self.screen_lock:                           # its screen kept as it draws it (`box`)
            if self.screen is not None:
                try:
                    self.screen.feed(chunk)
                except Exception as exc:  # noqa: BLE001 - a screen that cannot be read is not looked at again
                    self.screen = None
                    self.note(f"its screen could not be read ({exc!r}): no message is typed into it from now on "
                              f"(`at_box`), only what is typed in its terminal")
        self.watch_shown()
        if self.stopped and time.time() - self.stopped < HOLD_MAX:
            box = self.box()
            if box != self.boxed:
                self.boxed = box
                self.tell()

    def output(self, since: int, wait: float = 0.0) -> ptys.Printed:
        """What it printed after byte `since`, waiting up to `wait` seconds for something (Pty's `after`)."""
        return self.after(since, wait)

    def redraw(self) -> None:
        """Its full screen drawn all again by its process, where what is kept of what it printed (`output`) no longer
        holds the last time it was: a full screen draws only what changed, so a page starting over from what is kept
        would miss what has not changed since. Its height is made a row less and, once it has drawn at that (or after
        REDRAW_WAIT), put back: each a SIGWINCH it draws all of it at -- the same size twice would be no change to it.
        What the page is sent after what is kept. Not for one in the classic screen, printed into the page's own
        scrollback."""
        if not self.fullscreen:
            return
        with self.changed:
            start = self.end - len(self.out)
            if self.exited is not None or self.redrawing or not start or self.drawn >= start:
                return
            self.redrawing = True
        threading.Thread(target=self._redraw, daemon=True).start()

    def _redraw(self) -> None:
        try:
            with self.sizing:
                cols, rows = self.size()
                short = rows - 1 if rows > 5 else rows + 1
                drawn = self.drawn
                self.set_size(cols, short)
                self.sized(cols, short)
            with self.changed:
                self.changed.wait_for(lambda: self.drawn > drawn or self.exited is not None, REDRAW_WAIT)
            with self.sizing:                            # unless the page has sized it meanwhile
                if self.size() == (cols, short):
                    self.set_size(cols, rows)
                    self.sized(cols, rows)
        except OSError:                                  # its terminal gone meanwhile
            pass
        finally:
            self.redrawing = False

    def redraw_whole(self) -> None:
        """Its screen drawn whole again by its process, before the platform types into it: what a terminal taken back
        after the agent service restarted (the supervisor held it meanwhile: drivers/held.py) needs, its screen read
        from what was kept, which may not hold it all. Its height made a row less, then put back, each a SIGWINCH it
        draws all of it at, as `redraw` does, whatever its screen; `redrawn` set once it has drawn after that and gone
        quiet (QUIET) -- or, drawing nothing, after REDRAW_WAIT twice -- and the page told. Until then its box is not
        known (`box`), and what the platform types waits for it (`at_box`, `paste`)."""
        self.redrawn.clear()

        def drawn_after(seen: int, wait: float) -> bool:
            with self.changed:
                return self.changed.wait_for(lambda: self.end > seen or self.exited is not None, wait) \
                    and self.exited is None

        def run() -> None:
            try:
                for _ in range(2):
                    with self.sizing:
                        cols, rows = self.size()
                        short = rows - 1 if rows > 5 else rows + 1
                        seen = self.end
                        self.set_size(cols, short)
                        self.sized(cols, short)
                    drawn_after(seen, REDRAW_WAIT)
                    with self.sizing:
                        if self.size() == (cols, short):
                            self.set_size(cols, rows)
                            self.sized(cols, rows)
                        seen = self.end
                    if drawn_after(seen, REDRAW_WAIT):
                        while drawn_after(self.end, QUIET):      # the rest of its draw
                            pass
                        break
            except OSError:                              # its terminal gone meanwhile
                pass
            finally:
                self.redrawn.set()
                self.tell()
        threading.Thread(target=run, name="ag-redraw-whole", daemon=True).start()

    def resize(self, cols: int, rows: int) -> None:
        """It is `cols` x `rows` now (`clamped`): its process is told (SIGWINCH). Nothing, once it is gone."""
        cols, rows = clamped(cols, rows)
        try:
            with self.sizing:
                self.set_size(cols, rows)
                self.sized(cols, rows)
        except OSError:
            pass

    def sized(self, cols: int, rows: int) -> None:
        """Its screen (`box`) made `cols` x `rows`, as its terminal is: what it prints from now on is drawn at that size."""
        with self.screen_lock:
            if self.screen is not None:
                self.screen.resize(cols, rows)

    def gone(self) -> None:
        """Once it is hung up, its end recorded by its reader: killed if it is still there after 5 s."""
        if self.reader is None:
            return
        self.reader.join(timeout=5)
        if self.reader.is_alive():
            self.kill()
            self.reader.join(timeout=5)

    # -- its screen

    def box(self) -> Optional[str]:
        """What a message typed into it now would go into, as its screen shows (harness_kit's `box`): a Box; None where
        that is not known -- a harness with no rule for it, a screen not drawn yet, or one not read."""
        h = harnesses.get(self.harness)
        if not self.redrawn.is_set():                    # its screen read from what was kept: not known yet
            return None
        with self.screen_lock:
            if h is None or self.screen is None or not any(line.strip() for line in self.screen.lines()):
                return None
            try:
                return h.box(self.screen)
            except Exception:  # noqa: BLE001 - a rule that fails on a screen says nothing of it
                return None

    def dialog(self, menus: bool = False) -> Optional[Dict[str, Any]]:
        """The permission dialog its screen shows now (harness_kit's `permission_shown`) -- or, with `menus`, a menu its
        harness shows as it starts (`menu_shown`, marked `menu`); None: none, or not known."""
        h = harnesses.get(self.harness)
        if not self.redrawn.is_set():
            return None
        with self.screen_lock:
            if h is None or self.screen is None:
                return None
            try:
                got = h.permission_shown(self.screen)
                if got is None and menus:
                    got = h.menu_shown(self.screen)
                    got = dict(got, menu=True) if got is not None else None
                return got
            except Exception:  # noqa: BLE001 - a rule that fails on a screen says nothing of it
                return None

    def screen_lines(self) -> List[str]:
        """Its screen's rows now, as drawn; none where it has no screen."""
        with self.screen_lock:
            return list(self.screen.lines()) if self.screen is not None else []

    def asks(self) -> Optional[Dict[str, Any]]:
        """What its screen shows asking: the dialog or menu its harness's rules read (`shown`), else the panel made for
        a screen they do not know (`panel`, without its screen's signature and its options' keys: the driver's own)."""
        panel = self.panel
        return self.shown or ({k: v for k, v in panel.items() if k not in ("sig", "keys", "field_keys")}
                              if panel is not None else None)

    def reader_opened(self) -> bool:
        """Whether what has the keys in place of its message box is likely the reader's own doing: they typed into it
        themselves (`keyed`: keys from the page, a command of its harness's sent from a view) after the last message
        for its model went in and after its box was last seen free. A menu they opened ("/model", "/mcp") is theirs
        to finish in the terminal: no question of its harness's, so no ask and no panel. Nothing typed by them since
        (as it starts; a turn at work on their message): what shows is its harness's own."""
        return self.keyed > max(self.messaged, self.freed, self.prompted)

    def watch_panel(self) -> None:
        """Its panel (`panel`) let go of once its screen is no longer the one it was made for: something was typed in
        the terminal since, a rule of its harness reads the screen now, its message box has the keys, or the screen
        says something else (panels.py's `signature`). The page told."""
        panel = self.panel
        if panel is None:
            return
        from lighthouse.agents.execution.runtime import panels
        gone = self.typed > panel["since"] or self.shown is not None or self.box() in (Box.EMPTY, Box.HOLDS) \
            or (not self.drawing() and panels.signature(self.screen_lines()) != panel["sig"])
        if gone and self.panel is panel:
            self.panel = None
            self.tell()

    def watch_shown(self) -> None:
        """After it drew: whether a permission dialog came or went on its screen (`shown`, with `since`) -- or, as it
        starts, a menu of its harness's (`watch_ready`) -- read only while something else than its message box has the
        keys (the cursor hidden), or one was shown. A change wakes the page; one still shown SHOWN_SECONDS on, once more
        (status.py's `shown_ask`)."""
        if not self.ready:
            self.watch_ready()
        self.watch_panel()
        with self.screen_lock:
            look = self.screen is not None and (self.shown is not None or not self.screen.cursor_shown)
        if not look:
            return
        got = self.dialog(menus=not self.ready)
        sig: Callable[[Optional[Dict[str, Any]]], Optional[Tuple[Any, ...]]] = \
            lambda d: (d["title"], d["question"], tuple(d["options"])) if d else None    # noqa: E731
        if sig(got) == sig(self.shown):
            return
        self.shown = {**got, "since": time.time()} if got else None
        self.tell()
        if got:
            mark = self.shown

            def again() -> None:
                if self.shown is mark:
                    self.tell()
            timer = threading.Timer(sessions.SHOWN_SECONDS + 0.1, again)
            timer.daemon = True
            timer.start()

    def watch_ready(self) -> None:
        """Whether its harness has started (`ready`): its message box seen with the keys READY_SECONDS on end, as what
        it drew since shows -- its menus as it starts (an update it offers, a folder to trust) behind it, and what it
        draws for a moment between two of them (Codex's empty composer) not counted. Read after each piece it prints
        (`watch_shown`), and by what waits on it (runner.py's `_first_message`); a frame half drawn (`drawing`) not
        read. One at a time, its screen read before `ready` is said."""
        with self.ready_lock:
            if self.ready or self.drawing():
                return
            now = time.time()
            box = self.box()
            self.box_seen = (self.box_seen or now) if box in (Box.EMPTY, Box.HOLDS) else 0.0
            self.ready = bool(self.box_seen) and now - self.box_seen >= READY_SECONDS

    def at_box(self, s: Agent) -> Optional[bool]:
        """Whether a message typed into it now goes into its message box, as `paste` types it in -- so not into a dialog,
        a menu, a question or a permission the harness asks, where its Enter would pick and the message be lost, nor
        onto what the reader typed in the box and has not sent. `s`: the session's row. The box may hold a message Claude
        Code put back there (sessions.py's `took_back`): True, the box to be emptied first (`paste`'s `clear`); False,
        it is empty; None, its harness has no rule for its box (`reads_box`), so its screen cannot say. Raises NotAtBox
        where it does not -- and where its screen shows nothing yet, or cannot be read (`undrawn`): never typed blind.
        The platform's own keys going in (a message, an answer) are waited for first, while it runs; a screen caught
        mid-draw -- its cursor hidden as a program draws, its screen cleared to draw it all again (Codex, each time its
        size changes), a synchronized update not ended (`drawing`) -- is watched for up to BOX_SETTLE."""
        if not self.redrawn.wait(REDRAWN_WAIT):
            raise NotAtBox("The terminal is being drawn again after the agent service restarted. Try again in a "
                           "moment.", Box.AWAY)
        end = time.time() + HOLD_MAX
        while (self.answering or self.keying > time.time()) and self.exited is None and time.time() < end:
            time.sleep(0.05)
        if not self.reads_box():
            return None
        end = time.time() + BOX_SETTLE
        while True:
            drawing = self.drawing()
            box = None if drawing else self.box()
            if box == Box.EMPTY:
                self.freed = time.time()
                return False
            if box == Box.HOLDS and sessions.takes_back(s.harness) \
                    and sessions.took_back(s.group, s.id, self.stopped):
                return True
            if time.time() >= end:
                break
            time.sleep(0.05)
        h = harnesses.get(s.harness)
        name = h.label if h is not None and h.label else s.harness
        if box is None and not drawing:
            with self.screen_lock:
                unread = self.screen is None
            if unread:
                raise NotAtBox(f"{name}'s screen could not be read, so the platform cannot tell what a message would "
                               f"go into. Type it in its terminal.", Box.AWAY)
            raise NotAtBox(f"{name}'s terminal has not drawn its message box yet. Try again in a moment.", Box.AWAY)
        if box is None:
            raise NotAtBox(f"{name}'s terminal is being drawn. Try again in a moment.", Box.AWAY)
        if box == Box.HOLDS:
            raise NotAtBox(f"{name}'s message box in the terminal has unsent text. "
                           f"Send or clear it there, then try again.", box)
        raise NotAtBox(f"{name}'s terminal is showing a dialog, menu or question. "
                       f"Finish it or press Esc there, then try again.", box)

    def box_is_free(self, s: Optional[Agent]) -> bool:
        """Whether its input box is the harness's alone now, for a command the platform holds for it (a rename): no
        answer being typed, nothing the reader typed and has not sent (`drafted`), no message Claude Code put back there
        (sessions.py's `took_back`), and its screen shows the box empty, with the keys (`box`). `s`: the session's agent
        (None: none)."""
        if not self.redrawn.is_set() or self.answering or self.drafted or (
                s is not None and s.group and sessions.took_back(s.group, self.session_id, self.stopped)):
            return False
        box = self.box()
        if box is None and self.undrawn():
            return False                         # its harness not drawn yet -- still being launched: not its box yet
        return box in (None, Box.EMPTY)

    def reads_box(self) -> bool:
        """Whether its harness reads its message box from its screen (its class's `box`): if not, nothing says what a
        message typed into it would go into (`at_box`'s None)."""
        h = harnesses.get(self.harness)
        return h is not None and type(h).box is not harnesses.Harness.box

    def undrawn(self) -> bool:
        """Whether its harness reads its message box from its screen (`reads_box`) and its screen has nothing on it
        yet, or cannot be read: its process not launched, or not drawn -- what is typed then may be lost as it takes its
        terminal, or go into a menu it draws next."""
        if not self.reads_box():
            return False
        with self.screen_lock:
            return self.screen is None or not any(line.strip() for line in self.screen.lines())

    def drawing(self) -> bool:
        """Whether its screen is in a synchronized update (Screen's `drawing`, SYNC_MOST at most): a frame half drawn,
        what a message would go into not known until it is whole."""
        with self.screen_lock:
            return self.screen is not None and self.screen.drawing(SYNC_MOST)

    # -- what is typed into it

    def write(self, data: bytes) -> None:
        """`data` written to it (Pty's); SessionError once it is gone."""
        try:
            super().write(data)
        except OSError as exc:
            raise SessionError(f"the terminal is gone: {exc}") from exc

    def write_quietly(self, data: bytes) -> None:
        try:
            self.write(data)
        except SessionError:
            pass

    def type(self, data: str) -> None:
        """What was typed in the page, as typed. A key that stops a turn, typed while the platform's own keys go in --
        a message it pastes (`paste`), an answer (`type_keys`), or one still handed to its runner, waiting there (on its
        message box: `ahead`) -- after them: in the middle, it would cut the message off from its Enter or dismiss the
        question half answered, and before, the message would go on unstopped; and while the message it pasted is in
        the harness's message box still (`unsent`), after the harness has taken it: before, the harness has no turn to
        stop and lets the key go by, and the message goes on to be answered. Such a key comes here at once (the
        registry's `type`), not behind its runner's commands: held here, it is answered at once."""
        if data in STOP_KEYS:
            self.stop_asked = time.time()
        if data in STOP_KEYS and (self.answering or self.keying > time.time() or self.ahead() or self.unsent()):
            threading.Thread(target=self._type_after, args=(data,), name="ag-stop-key", daemon=True).start()
            return
        if self.at_start(data):
            return
        self.type_now(data)

    def at_start(self, data: str) -> bool:
        """Whether `data`, about to be typed, is Esc while its harness has not started -- its box never with the keys
        READY_SECONDS (`ready`), no turn begun since its terminal started (`began`) -- so at a screen it shows as it
        starts, where Esc answers it: Claude Code's folder trust quits on it, Codex's update menu skips. Not typed then,
        noted: that screen is answered from its Chat card (or other keys); the platform's own Esc (Chat's) means "stop",
        and once its harness has started it goes in as before. Whether it has is read again now (`watch_ready`): a
        harness quiet at its message box since it drew it -- as it is, idle -- prints nothing that would read it."""
        if data != ESC or not self.reads_box():
            return False
        if not self.ready:
            self.watch_ready()
        if self.ready or self.began(self.since):
            return False
        self.note("Esc typed from the page before its harness started: not typed -- at a screen it shows as it starts "
                  "(a menu, a question), Esc may answer it, even quit it; that is answered from its Chat card")
        return True

    def unsent(self) -> bool:
        """Whether the harness has yet to start on the message the platform gave it, up to HOLD_MAX after: one it pasted,
        in the harness's message box still -- its Enter typed, the harness not on it yet -- as the screen shows (`box`:
        it holds something); one it started the terminal with, on its command line, while the harness starts up and
        before the turn's first call (`began`)."""
        now = time.time()
        if self.prompted and now - self.prompted < HOLD_MAX and not self.began():
            return True
        return bool(self.pasted) and now - self.pasted < HOLD_MAX and self.box() == Box.HOLDS

    def began(self, since: Optional[float] = None) -> bool:
        """Whether the harness has begun the turn of the message it was started with, so a stop key stops it: the turn's
        first call has come in -- the hook's `model_call` of a turn in the session's channel since it started (`since`:
        since then instead; `at_start` asks since its terminal started), recorded
        as the call comes in, before ag reads for it (seconds, on a busy group). True where that is not known (no
        session for it now)."""
        s = self.row()
        if s is None:
            return True
        from lighthouse.agents import log as agent_log
        conn = store.group_db(s.group)
        if conn is None:
            return False
        after = datetime.fromtimestamp(self.prompted if since is None else since, timezone.utc).isoformat()
        try:
            got = conn.execute(
                f"SELECT 1 FROM events e JOIN event_types y ON y.event_type_id = e.event_type_id WHERE y.name = 'model_call' "
                f"AND ifnull(e.{agent_log.CHANNEL}, '') = ? AND e.inserted_at >= ? "
                f"AND json_extract(e.payload_json, '$.kind') = 'turn' LIMIT 1", (self.session_id, after)).fetchone()
        except sqlite3.Error:
            return False
        finally:
            conn.close()
        return got is not None

    def _type_after(self, data: str) -> None:
        end = time.time() + HOLD_MAX
        while (self.answering or self.keying > time.time() or self.ahead() or self.unsent()) and time.time() < end:
            time.sleep(0.05)
        time.sleep(KEYS_GAP)
        if self.at_start(data):
            return
        try:
            self.type_now(data)
        except SessionError:
            pass

    def type_now(self, data: str) -> None:
        """`data` typed in at once, and kept as typed: when, whether it was a key that stops a turn, what it adds to the
        input box (`drafted`) -- and, in the session's gatherer, that keys were typed (actions.py's `terminal_input`)."""
        with self.input_lock:
            self._typed(data, time.time())
            self.write(data.encode("utf-8"))

    def _typed(self, data: str, at: float) -> None:
        keys = REPORTS.sub("", data)
        if keys:
            self.typed = self.keyed = at
            self.stopped = at if data in STOP_KEYS else 0.0
            self.drafted = drafted(self.drafted, keys)
            s = self.row()
            actions.terminal_input(s.group if s is not None else None, self.session_id, at)

    def cancel_question(self, asked_at: float, still_asking: Callable[[], bool]) -> None:
        """Send Esc for a waiting question once, without scheduling it or dropping any held messages."""
        if not self.input_lock.acquire(blocking=False):
            raise SessionError("the terminal is busy receiving input. Try again.")
        try:
            if self.exited is not None or self.kept:
                raise SessionError("the terminal that asked the question is gone")
            if self.answering or self.keying > time.time() or self.ahead() or self.unsent() or self.draining:
                raise SessionError("the terminal is busy receiving input. Try again.")
            if self.at_start(ESC):
                raise SessionError("the terminal has not started. Try again once the question is shown.")
            if self.typed >= asked_at:
                raise SessionError("something was typed since the question appeared. Dismiss it in the terminal.")
            screen_at = self.end
            if (not self.redrawn.is_set() or self.drawing() or self.dialog(menus=True) is not None
                    or (self.reads_box() and self.box() != Box.AWAY)):
                raise SessionError("the terminal no longer shows this question. Check the terminal.")
            if not still_asking() or self.end != screen_at:
                raise SessionError("the question or the terminal changed. Try again.")
            at = time.time()
            self.write(ESC.encode("utf-8"))
            self._typed(ESC, at)
        finally:
            self.input_lock.release()

    def paste(self, text: str, clear: bool = False) -> None:
        """A message from a view's message box, typed in: pasted as one block (so its new lines stay in it), then Enter
        once the paste has landed. With `clear`, Claude Code's input box emptied first (Ctrl+C), of the message it put
        back there (sessions.py's `took_back`), so the two do not go as one. An Esc typed just before is given KEYS_GAP
        first, so it is not read as one key with the paste's opening (Alt+...); one typed while it goes in waits for its
        Enter (`keying`, `type`)."""
        now = time.time()
        wait = max(0.0, KEYS_GAP - (now - self.stopped)) if self.stopped else 0.0
        drawn = self.redrawn.is_set()                # (a terminal taken back: once drawn whole, `redraw_whole`)
        self.typed, self.stopped, self.drafted, self.pasted = now, 0.0, 0, now
        if not text.lstrip().startswith("/"):
            self.messaged = now
        self.keying = now + wait + (CLEAR_GAP if clear else 0.0) + PASTE_ENTER + KEYS_GAP + (0 if drawn else REDRAWN_WAIT)
        paste = b"\x1b[200~" + text.replace("\x1b", "").encode("utf-8") + b"\x1b[201~"
        if not clear and not wait and drawn:
            self.write(paste)
            threading.Timer(PASTE_ENTER, lambda: self.write_quietly(b"\r")).start()
            return
        if clear and not wait and drawn:
            self.write(b"\x03")                  # at once: a terminal gone says so to the sender

        def then() -> None:
            if not drawn:
                self.redrawn.wait(REDRAWN_WAIT)
                if clear and not wait:
                    self.write_quietly(b"\x03")
            if wait:
                time.sleep(wait)
                if clear:
                    self.write_quietly(b"\x03")
            if clear:
                time.sleep(CLEAR_GAP)
            self.write_quietly(paste)
            time.sleep(PASTE_ENTER)
            self.write_quietly(b"\r")
        threading.Thread(target=then, name="ag-paste", daemon=True).start()

    # -- an answer's keys

    def type_keys(self, keys: List[str], after: Optional[Callable[[], None]] = None) -> None:
        """An answer's keys (answers.py's, harness_kit's `pick_keys`), typed one at a time, ANSWER_GAP apart, as if
        picked there -- each place a dialog's cursor must be on first (AT_DENY, AT_OPTION) seen there, or nothing more
        typed. `answering` until they are in; then `after`, once all of them are."""
        typed = False
        try:
            for k in keys:
                if k == AT_DENY:                     # not a key: the dialog's cursor on its No before going on
                    self.at_deny()
                    continue
                if k.startswith(AT_OPTION):          # nor this: its cursor on the option picked
                    self.at_option(int(k[len(AT_OPTION):]))
                    continue
                self.write(k.encode("utf-8"))
                time.sleep(ANSWER_GAP)
            typed = True
        except SessionError as exc:
            self.log.write(f"--- {sessions.timestamp()} answer not typed in full: {exc}\n")
        finally:
            self.answering = False
        if typed and after is not None:
            after()

    def at_deny(self) -> None:
        """Waits, up to DENY_SECONDS, for the permission dialog's cursor to be on its option that denies, as its screen
        shows; raises SessionError where it isn't -- the keys that would pick there not typed."""
        end = time.time() + DENY_SECONDS
        while True:
            got = self.dialog()
            if got is not None and got["cursor"] == got["deny"]:
                return
            if time.time() >= end:
                raise SessionError(f"its dialog's cursor is not on No ({got and got['options'][got['cursor']]!r})")
            time.sleep(0.1)

    def at_option(self, place: int) -> None:
        """Waits, up to DENY_SECONDS, for the cursor of the dialog or menu its screen shows to be on option `place`;
        raises SessionError where it isn't -- the Enter that would pick there not typed."""
        end = time.time() + DENY_SECONDS
        while True:
            got = self.dialog(menus=True)
            if got is not None and got["cursor"] == place:
                return
            if time.time() >= end:
                raise SessionError(f"its cursor is not on the option picked ({got and got['options'][got['cursor']]!r})")
            time.sleep(0.1)

    def watch_closing(self, group: Optional[GroupId], sent: Answered, shown: Optional[Dict[str, Any]] = None) -> None:
        """Once a permission's keys are in: its dialog (`shown`) gone from its screen within CLOSE_SECONDS settles it --
        recorded in `gatherer` (actions.py's `ask_settled`), `sent` (the answer) marked `closed`, the page told. The tool
        it allowed may run long before its harness calls its model again, which settles it too. Its dialog still shown
        (the keys not taken) leaves it to that."""
        same: Callable[[Optional[Dict[str, Any]]], bool] = lambda d: d is not None and shown is not None and (d["title"], d["question"]) == (shown["title"], shown["question"]) \
            and d["options"][:d["deny"]] == shown["options"][:shown["deny"]]      # noqa: E731 - its No may hold the words
        end = time.time() + CLOSE_SECONDS
        while time.time() < end:
            with self.screen_lock:
                drawn = self.screen is not None
            if not drawn:
                return
            if not same(self.dialog()):
                sent.closed = time.time()
                actions.ask_settled(group, self.session_id, sent.call, sent.summary)
                self.on_change(group or "", self.session_id)
                return
            time.sleep(0.2)
