"""Codex (`codex`): its class, everything of it Lighthouse knows.

    its plugin's parts (DESIGN.md, "Step 20c": harnesses/contract.py), a module each, moved at step 20c from its old
    facts and launch modules: info.py, files.py, transcript.py (its calls, items, tools), record.py (its record of a session),
    terminal.py (its screen), launcher.py (one run of it), calls.py (its adaptor, adaptor.py, and its hook, hook.py, by
    name), machine.py (its machine side run by an executor app: CODEX_EXEC_SERVER_URL at the relay, which speaks its
    exec-server protocol)

Its quirks, each in its place: it picks its thread's id at its first call, so a session the platform starts is kept
under the platform's id (`picks_session_id`: the hook's /a/<channel>/); it compacts anyway past 90% of its model's
window, and gives a model its catalog does not have a window of 272,000 -- capping a window that is set there too --
which its launch states in the hook's URL for the context manager to keep under (launcher.py's FALLBACK_WINDOW,
`harness_limit`); its own background server is left out (`--no-daemon`, where its version has it); its sandbox keeps
a command from reaching this machine's own addresses, so what an agent runs to reach the platform (`lighthouse actors`, the
apps) says to run with escalated permissions (lighthouse/cli/actors.py, lighthouse/cli/pylib/agapps.py, and what every agent is
told of the others: lighthouse/agents/model/actor_guide.py's ACTOR_GUIDE)."""


from ..base import Harness
from .calls import CodexCalls
from .files import CodexFiles
from .info import CodexInfo
from .launcher import CodexLauncher
from .machine import CodexMachine
from .record import CodexRecord
from .terminal import CodexTerminal
from .transcript import CodexTranscript


class Codex(CodexLauncher, CodexTerminal, CodexRecord, CodexTranscript, CodexFiles, CodexCalls, CodexMachine, CodexInfo,
            Harness):
    """Its parts together, each of its own module (DESIGN.md, "Step 20c": the harness one plugin)."""
