"""Antigravity's CLI (`agy`, the harness "antigravity"): its class, everything of it Lighthouse knows.

    its plugin's parts (DESIGN.md, "Step 20c": harnesses/contract.py), a module each, moved at step 20c from its old
    facts and launch modules: info.py, files.py, transcript.py (its calls, items, tools), record.py (its record of a session),
    terminal.py (its screen), launcher.py (one run of it), calls.py (its adaptor, adaptor.py, and its hook, hook.py, by
    name)

Its quirks, each in its place: it compacts by itself once its count reaches 256,000 tokens, whatever its model's window
and with nothing to turn it off -- its class's OWN_LIMIT, stated in the hook's URL (launcher.py) for the context manager
to keep under, as Claude Code's and codex's are; it picks its conversation's id at its first call (`picks_session_id`,
the hook's /a/<channel>/); in a folder it does not trust yet it has no workspace, and names no directory in its calls
-- which once made a second actor of the run's first call -- so its launch keeps the run's directory for its hook
(launcher.py's `keep`, hook.py's `Told`); Esc writes the step under way as CANCELED in its record (record.py's
STATUS_CANCELED: the turn ends there); it has no option for added instructions, so its launch takes
`--append-system-prompt` out and its hook adds them to each call."""


from ..base import Harness
from .calls import AgyCalls
from .files import AgyFiles
from .info import AgyInfo
from .launcher import AgyLauncher
from .record import AgyRecord
from .terminal import AgyTerminal
from .transcript import AgyTranscript


class Agy(AgyLauncher, AgyTerminal, AgyRecord, AgyTranscript, AgyFiles, AgyCalls, AgyInfo, Harness):
    """Its parts together, each of its own module (DESIGN.md, "Step 20c": the harness one plugin)."""


Antigravity = Agy      # its rules' class's name before step 20c (facts.py's)
