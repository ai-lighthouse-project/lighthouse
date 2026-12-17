"""An agent as the home lists it, as coordination reads it (DESIGN.md, "Step 20c": a read model) -- its id, its row
where the agent layer started it, its harness and folder, its status in the home's words, its name, what it was last
asked, its recap and latest activity, the agent that started it -- and what coordination finds of it as it answers `lighthouse actors`: the group it
was found in, a coordinator agent's scope's label, whether it is the one asking. The view makes them of the home's
records (service/listing.py's Records); coordination reads them, and says them as `lighthouse actors` shows them. And of an
agent's latest turn, what it was asked, said and is doing (LatestTurn); and who holds a session open (HolderRead).
Standard library only."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .agent import Agent, AgentId, COORDINATOR, GroupId, HarnessName
from .plain import new_list


@dataclass(slots=True)
class HolderRead:
    """The process that holds a session open (execution's claims, runtime/claims.py; else the process its newest call
    named): its pid, what opened it -- and, the view's to mark, whether it is the platform's own (its terminal, or a
    process under it)."""
    pid: int
    by: Optional[str]
    platform: bool = False

    def wire(self) -> Dict[str, Any]:
        return {"pid": self.pid, "by": self.by, "platform": True} if self.platform else {"pid": self.pid, "by": self.by}


@dataclass
class HomeAgent:
    id: AgentId                        # its channel
    agent: Optional[Agent] = None      # its row, where the agent layer started it (None: one seen in the log alone)
    harness: Optional[HarnessName] = None   # as its log records it (None: nothing recorded one)
    cwd: Optional[str] = None
    status: Optional[str] = None       # the home's word for it (model/status.py)
    name: Optional[str] = None         # its name's words: the reader's, else its harness's
    asked: Optional[str] = None        # what it was last asked (its newest message of the user's)
    asked_by: Optional[Dict[str, Any]] = None   # who that message is from, another agent's (model/sender.py's Sender)
    recap: Optional[str] = None        # its newest recap's words
    last: Optional[float] = None       # its latest activity
    role: Optional[str] = None         # its role, as its row says it (AgentAPI's)
    group: Optional[GroupId] = None        # the group it was found in
    over: Optional[str] = None         # a coordinator agent's: its scope's label
    you: bool = False                  # the one asking
    started_by: Optional[AgentId] = None   # the agent that started it, where one did (`lighthouse actors new`)
    #: (step 43, I5a) the Lighthouse instance of the server it runs on, where the router says that instance is down: it is
    #: not running (listed idle), its turn cut off -- not over. None: it runs here, or its instance is up
    stopped_with: Optional[str] = None

    @property
    def coordinator(self) -> bool:
        """A coordinator agent: its row's role, as AgentAPI says it (an app's attachment takes its place)."""
        return self.agent is not None and self.agent.role == COORDINATOR

    @property
    def started_as(self) -> Optional[str]:
        """The id it was started under, where its harness keeps it under another (its row's)."""
        return self.agent.started_as if self.agent is not None else None

    def ids(self) -> List[str]:
        """The ids it goes by: its own, and the one it was started under."""
        return [self.id, self.started_as] if self.started_as else [self.id]


@dataclass
class LatestTurn:
    """Of an agent's latest turn, read from its events: how many of its messages opened one (`turns`; 0, none yet),
    that message's words (`asked`) and who it is from, another agent's (`asked_by`: model/sender.py's Sender), the
    last it said since (`said`), what it is doing (`now`: {kind: "call", id, text} for its latest call with no result
    yet, {kind: "thinking"}; None: neither) and the files its calls since changed (`changed`)."""
    turns: int = 0
    asked: Optional[str] = None
    asked_by: Optional[Dict[str, Any]] = None
    said: Optional[str] = None
    now: Optional[Dict[str, Any]] = None
    changed: List[str] = field(default_factory=new_list)
