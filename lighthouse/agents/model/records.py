"""What an agent's records say beside the reducer (DESIGN.md, "Step 20c": the domain), as the store reads them
(lighthouse/agents/knowledge/agents/agent_records.py) and the view and the runtime take them. Standard library only.

    Reply       a part of what the model answered that no call has carried back yet (`replies`)
    HungUp      a call hung up on (Esc) whose events ag withdrew, and what became of the message it carried
                (`withdrawn_reads`)
    TakenBack   the message Claude Code put back in its input box, stopped before any of its answer came (`taken_back`)
    NewestRead  one of a channel's newest reads, and how its call failed (`newest_reads`)
    Typed       what the user wrote to it as it worked, or sent between turns (`typed`)

The answers the platform gave what an agent asked are the model's Answered (agent.py's).
"""

from dataclasses import dataclass
from typing import Any, Dict, Optional

from .plain import Base


@dataclass(frozen=True)
class Reply:
    answer: Optional[str]          # its answer's id
    received_at: Optional[str]     # when it came, as ag stored it
    type: Optional[str]            # its part's type
    payload_json: str              # its part's payload, as JSON
    text: Optional[str]
    stop: Optional[str]            # why its answer stopped ("streaming": not yet)


@dataclass
class HungUp:
    said: Optional[str] = None     # the user's words of the newest user message among its events that opened a turn
    said_row: Optional[int] = None
    reached: Optional[str] = None  # what of the answer had reached the harness: "text", "tool", "nothing" (None: not said)
    kept: bool = False             # its harness kept the message (its text had come, a message queued, its record's
                                   # interrupt)
    queued: bool = False
    again: bool = False            # its harness sent the message again, as a newer row
    failed: bool = False           # the hook has stored how the call failed


@dataclass(frozen=True)
class TakenBack(Base):
    text: str                      # the user's words
    at: float                      # when ag kept the hang-up
    since: Optional[float]         # when ag read the call before


@dataclass
class NewestRead:
    read_id: int
    read_at: Optional[str]
    row_id: Optional[int]
    real_tokens: Optional[int]
    error_status: Optional[int] = None
    error: Optional[str] = None


@dataclass
class Typed:
    text: str
    at: Optional[float]            # when it was written (queued), or sent between turns
    sent: Optional[float] = None   # when it was sent (None: not yet)
    joins: bool = False            # sent as part of the turn it was written in, not as the next one's first
    chat: bool = False             # sent from Chat, its harness not had it yet

    def said(self) -> Dict[str, Any]:
        """As the view hands it out: {text, at, sent, joins}, and `chat` where it is Chat's."""
        out: Dict[str, Any] = {"text": self.text, "at": self.at, "sent": self.sent, "joins": self.joins}
        if self.chat:
            out["chat"] = True
        return out
