"""An agent's terminal: open_terminal, type, resize (DESIGN.md, "AgentAPI"), done with today's code until stage 3 moves
it into the agent layer: the terminals the platform's sessions run (sessions.py's `terminal`, `type`, `resize`). A
terminal's id is its agent's, the id of its session. A plain shell is no agent's: the Terminal app's.

Transitional calls (DESIGN.md's table), what today's routes read until the stage that removes them:

    output_after(terminal, since, wait)       what a terminal printed after a byte, as GET /api/terminal streams it to
                                              the page: by where it ends, starting over from what is kept (stage 6)

A SessionError (no terminal open, no pseudo-terminals here, another process holds the session, ...) is Refused, as
today_errors makes it.
"""

from typing import Optional

from lighthouse.agents.model.errors import Invalid
from lighthouse.agents.protocols.agent_api import AgentId
from lighthouse.utils.terminal.ptys import Printed      # output_after's: the bytes, their end, a start over, an exit code
from lighthouse.agents.service import terminal as view_terminal
from lighthouse.agents.model.agent import GroupId

from lighthouse.agents.service.handlers.parts import AgentParts
from lighthouse.agents.service.handlers.today import today_errors


class TerminalCalls:
    parts: AgentParts

    def open_terminal(self, agent: AgentId, cols: int, rows: int, *, fullscreen: bool = False,
                      group: Optional[GroupId] = None) -> str:
        """The agent's terminal, its harness's own screen, started unless it runs already -- in its classic screen, or
        with `fullscreen` the screen its settings choose -- `cols` x `rows` (sessions.py's `terminal`): its id, the
        agent's. An agent of `group` not started here is taken into the platform's table first (`adopt`), as `send`
        takes it."""
        started = self.parts.execution
        with today_errors():
            if group and agent:                          # one not started here: in the table, to be opened
                agent = started.adopt(group, agent).id
            started.terminal(agent, cols, rows, fullscreen)
        return agent

    def type(self, terminal: str, data: bytes) -> None:
        """What was typed, as typed (sessions.py's `type`: a key that stops a turn held while the platform's own keys
        go in). `data` is UTF-8, the page's keys as it sends them."""
        try:
            text = data.decode("utf-8", "surrogatepass")
        except UnicodeDecodeError as exc:
            raise Invalid(f"what was typed isn't UTF-8: {exc}") from exc
        with today_errors():
            self.parts.execution.type(terminal, text)

    def resize(self, terminal: str, cols: int, rows: int) -> None:
        """Its process told its new size (sessions.py's `resize`)."""
        with today_errors():
            self.parts.execution.resize(terminal, cols, rows)

    # -- transitional (module doc) -------------------------------------------------------------------------------------

    def output_after(self, terminal: str, since: int, wait: float = 0.0) -> Optional[Printed]:
        """What the terminal printed after byte `since` (the view's terminal.output_after)."""
        return view_terminal.output_after(self.parts.execution, terminal, since, wait)
