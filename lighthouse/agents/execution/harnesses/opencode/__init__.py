"""OpenCode (`opencode`): its class. OpenCode runs the context manager inside itself, its TypeScript plugin here --
setup.ts (the plugin it loads), context_manager.ts (its hook), adaptor.ts, to_events.ts and to_messages.ts -- so it has
no hook server; known to the rest by its name and look alone (info.py).

    launcher.py one run of it: the plugin added through OPENCODE_CONFIG_CONTENT, its group the plugin's option"""


from ..base import Named
from .calls import OpencodeCalls
from .files import OpencodeFiles
from .info import OpencodeInfo
from .launcher import OpencodeLauncher


class Opencode(OpencodeLauncher, OpencodeFiles, OpencodeCalls, OpencodeInfo, Named):
    """Its parts together, each of its own module (DESIGN.md, "Step 20c": the harness one plugin)."""


OpenCode = Opencode      # its rules' class's name before step 20c (facts.py's)
