"""`lighthouse <harness> ...` and `lighthouse attach <agent>`: your terminal attached to an agent Lighthouse runs (DESIGN.md, "Steps
16-21", 3.5, "Start from a terminal"). It connects to AgentAPI (the home's agent service, run/lighthouse.sock), starts the
agent -- in the group `--group` names, else [start] group's -- and attaches: what you type goes to the agent service
(`type`: never straight to the supervisor, so held stop keys and the paste-then-Enter order apply), what the agent's
terminal prints comes back (`output_after`), your terminal's size is its (`resize`) -- the agent's terminal opened first
(`open_terminal`: started where it has none, as the page's terminal view opens it). The agent runs in the supervisor's
terminal, not this one, so detaching leaves it running -- in the Sidebar, in Chat, and for `lighthouse attach <agent>`
again. It detaches when:

  - you press Ctrl-\\ (DETACH_KEY; as dtach and abduco, which attach and detach alone, as this does; neither Claude Code
    nor Codex binds it). Your terminal is in raw mode while attached, so the key reaches this process as input, never as
    SIGQUIT (before, it went on to the agent as any key did). Each form a terminal sends it in is known (Keys): the byte
    0x1c, the kitty keyboard protocol's CSI 92;5u, xterm's modifyOtherKeys CSI 27;5;92~ -- an agent's own screen may
    switch your terminal into either --, split across reads or not, but never inside a bracketed paste. What you typed
    before it in the same read still goes to the agent, nothing after it. config.toml's [start] detach_key = "none"
    turns it off: every key goes to the agent;
  - your terminal closes (a hang-up), this process ends, or the agent's terminal does.

    attach(agent, detach)         this terminal attached to the agent -> 0 when detached
    start(harness, args, group)   the agent started through AgentAPI -> its id
    detach_key()                  [start] detach_key, as the settings give it: "ctrl-\\" (the default) or "none"
    main(argv)                    `lighthouse attach <agent>`; `lighthouse attach --link [--home DIR]` is another thing: a
                                  link's far end on this machine, on its standard input and output (lighthouse/core/link/
                                  attach.py: what another machine's home reaches this one by)
"""

import os
import re
import select
import selectors
import signal
import sys
import termios
import threading
import tty
from typing import List, Optional, Tuple

#: The key that detaches while the terminal stays open: Ctrl-\ (the user's choice 4, 2026-12-01: DESIGN.md, "Steps
#: 16-21", 7), its byte; Keys knows the other forms a terminal sends it in.
DETACH_KEY = b"\x1c"
POLL = 0.5                              # how long one `output_after` waits for output
HOLD = 0.05                             # how long the start of an escape sequence is held for its rest, at most
#: Ctrl-\ in the kitty keyboard protocol (CSI u; xterm's formatOtherKeys=1 too): ESC [ 92 ; <modifiers>[:<event>] u,
#: the key's alternates (92:...) and its text (;...) allowed; and in xterm's modifyOtherKeys: ESC [ 27 ; <modifiers> ; 92 ~
CSI_U = re.compile(rb"\x1b\[92(?::[0-9]*)*;([0-9]+)(?::([0-9]+))?(?:;[0-9:]*)?u")
OTHER_KEYS = re.compile(rb"\x1b\[27;([0-9]+);92~")
PASTE_START, PASTE_END = b"\x1b[200~", b"\x1b[201~"     # bracketed paste: what is pasted comes between them
UNFINISHED = re.compile(rb"\x1b(?:\[[0-9;:]*)?\Z")        # an escape sequence's start, its final byte yet to come


def _ctrl(modifiers: bytes) -> bool:
    """Whether a key's modifiers (1 + their bits) are Ctrl alone, the locks (Caps, Num) aside."""
    return ((int(modifiers) - 1) & ~0xC0) == 4


class Keys:
    """What the user types, read for the detach key as it comes (module doc). `feed(data)` -> (what goes on to the agent,
    whether the key was pressed): the bytes before the key go, nothing after it. The start of an escape sequence that
    ends a read is held (`held`) for its rest to come with the next; `flush()` gives it up, for the agent (HOLD passed
    with nothing more: it was Esc alone, or a sequence cut short). Off (`on` False): everything goes on, as it came."""

    def __init__(self, on: bool = True):
        self.on = on
        self.held = b""
        self.pasting = False                # between PASTE_START and PASTE_END

    def feed(self, data: bytes) -> Tuple[bytes, bool]:
        if not self.on:
            return data, False
        buf, self.held = self.held + data, b""
        i = 0
        while True:
            if self.pasting:
                end = buf.find(PASTE_END, i)
                if end < 0:                                # the paste goes on; its end marker may come split
                    e = buf.rfind(b"\x1b", i)
                    if e >= 0 and PASTE_END.startswith(buf[e:]):
                        buf, self.held = buf[:e], buf[e:]
                    return buf, False
                self.pasting, i = False, end + len(PASTE_END)
                continue
            k = min((j for j in (buf.find(DETACH_KEY, i), buf.find(b"\x1b", i)) if j >= 0), default=-1)
            if k < 0:
                return buf, False
            if buf[k:k + 1] == DETACH_KEY:
                return buf[:k], True
            if buf.startswith(PASTE_START, k):
                self.pasting, i = True, k + len(PASTE_START)
                continue
            m = CSI_U.match(buf, k)
            if m and _ctrl(m.group(1)) and m.group(2) in (None, b"1", b"2"):     # pressed or repeated, not let go
                return buf[:k], True
            m = OTHER_KEYS.match(buf, k)
            if m and _ctrl(m.group(1)):
                return buf[:k], True
            if len(buf) - k <= 32 and UNFINISHED.match(buf, k):
                buf, self.held = buf[:k], buf[k:]
                return buf, False
            i = k + 1

    def flush(self) -> bytes:
        held, self.held = self.held, b""
        return held


def _api():
    """AgentAPI over the home's agent service's socket: the one running (never started here: `lighthouse start` runs it)."""
    from lighthouse.agents.service import client
    from lighthouse.agents.service import where
    return client.SocketAgentAPI(where.home(), live_updates=False, start=False)


def start(harness: str, args: List[str], group: Optional[str], cwd: str) -> str:
    """The agent started through AgentAPI, in a terminal the supervisor holds -> its id."""
    from lighthouse.agents.protocols.agent_api import StartSpec
    api = _api()
    spec = StartSpec(group=group or "", cwd=cwd, harness=harness)
    if args:
        spec.message = " ".join(args)
    return api.start(spec).agent


def detach_key() -> str:
    """[start] detach_key, as the settings give it (lighthouse/agents/settings/: ConfigError for another value)."""
    from lighthouse.agents.settings import agents as agent_settings
    from . import config
    return agent_settings.cli(config.path())[0].detach_key


def _readable(fd: int, terminal: bool, wait: float) -> bool:
    """Whether `fd` has something to read within `wait` seconds. A terminal: select.select, which takes one on every
    system (a Mac's kqueue and poll may not); anything else -- a pipe, as the tests give it -- a selector's wait, as
    select.select refuses a file numbered past 1024 (a process of many files, late in a whole test run)."""
    if terminal:
        return bool(select.select([fd], [], [], wait)[0])
    with selectors.DefaultSelector() as ready:
        ready.register(fd, selectors.EVENT_READ)
        return bool(ready.select(wait))


def attach(agent: str, detach: Optional[str] = None, api=None) -> int:
    """This terminal attached to `agent` until it detaches (module doc) -> 0. `detach`: "ctrl-\\" or "none" (None:
    [start] detach_key's); `api`: AgentAPI (None: the home's agent service's)."""
    from lighthouse.agents.model.settings import NO_DETACH_KEY
    keys = Keys(on=(detach or detach_key()) != NO_DETACH_KEY)
    api = api if api is not None else _api()
    stdin, stdout = sys.stdin.fileno(), sys.stdout.fileno()
    tty_in = os.isatty(stdin)
    saved = termios.tcgetattr(stdin) if tty_in else None
    done = threading.Event()
    try:
        cols, rows = os.get_terminal_size(stdout)
    except OSError:
        cols, rows = 80, 24
    terminal = api.open_terminal(agent, cols, rows)       # its terminal, started where it has none

    def resize(*_):
        try:
            cols, rows = os.get_terminal_size(stdout)
            api.resize(terminal, cols, rows)
        except OSError:
            pass

    def output():
        since = 0
        while not done.is_set():
            try:
                printed = api.output_after(terminal, since, wait=POLL)
            except Exception:  # noqa: BLE001 - the agent service gone: detached
                done.set()
                return
            if printed is None:                            # no terminal (a headless agent, or one ended)
                done.set()
                return
            data, since, _from_back, code = printed[0], printed[1], printed[2], printed[3]
            if data:
                os.write(stdout, data if isinstance(data, bytes) else str(data).encode())
            if code is not None:                           # its process ended
                done.set()
                return

    how = "Ctrl-\\ detaches" if keys.on else "closing this terminal detaches"
    print(f"lighthouse: attached to {agent}; {how} (the agent goes on running)", file=sys.stderr)
    for sig in (signal.SIGHUP, signal.SIGTERM):           # the terminal closed: detach, the agent goes on
        signal.signal(sig, lambda *_: done.set())
    signal.signal(signal.SIGWINCH, resize)
    try:
        if tty_in:
            tty.setraw(stdin)
        resize()
        threading.Thread(target=output, name="attach-output", daemon=True).start()
        while not done.is_set():
            if not _readable(stdin, tty_in, HOLD if keys.held else POLL):
                if keys.held:                              # Esc alone, or a sequence cut short: the agent's
                    api.type(terminal, keys.flush())
                continue
            data = os.read(stdin, 4096)
            if not data:                                   # end of input: the terminal is gone
                break
            data, pressed = keys.feed(data)
            if data:
                api.type(terminal, data)
            if pressed:
                break
    finally:
        done.set()
        if saved is not None:
            termios.tcsetattr(stdin, termios.TCSADRAIN, saved)
    try:
        print(f"\r\nlighthouse: detached from {agent}; it goes on running (lighthouse attach {agent})", file=sys.stderr)
    except OSError:                                       # (the terminal gone: no one to tell)
        pass
    return 0


def main(argv: List[str]) -> int:
    if "--link" in argv:                     # a link's far end on this machine (lighthouse/core/link/attach.py)
        from lighthouse.core.link import attach as far
        return far.main(argv)
    if len(argv) != 1 or argv[0].startswith("-"):
        print("usage: lighthouse attach <agent> | lighthouse attach --link [--home DIR]", file=sys.stderr)
        return 2
    return attach(argv[0])
