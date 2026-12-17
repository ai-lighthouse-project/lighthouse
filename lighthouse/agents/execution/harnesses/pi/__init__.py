"""Pi (`pi`, pi.dev): its class. Pi runs the context manager inside itself, its TypeScript plugin here -- setup.ts (the
extension it loads; this repository's root package.json names it), context_manager.ts (its hook), adaptor.ts,
to_events.ts and to_messages.ts -- so it has no hook server; known to the rest by its name and look alone (info.py).

    launcher.py one run of it: the extension loaded by `-e` (unless pi's settings install it), its group a flag"""


from ..base import Named
from .calls import PiCalls
from .files import PiFiles
from .info import PiInfo
from .launcher import PiLauncher


class Pi(PiLauncher, PiFiles, PiCalls, PiInfo, Named):
    """Its parts together, each of its own module (DESIGN.md, "Step 20c": the harness one plugin)."""
