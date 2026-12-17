"""A model job (DESIGN.md, "Step 20c": the domain; the glossary's): the group's context model asked of a prompt, in the
background (AgentAPI's `complete`, `job`, `stop_job`; lighthouse/agents/execution/runtime/jobs.py runs it) -- what it was given, and
once it is over, its answer. AgentAPI's `job` answers it as JSON (`to_dict`), its fields by these names. Standard
library only."""

from dataclasses import dataclass
from typing import Optional

from .agent import GroupId
from .plain import Base


@dataclass
class Job(Base):
    id: str
    group: GroupId
    purpose: str                    # what the call is logged as
    agent: Optional[str]            # the agent it is put to too, where one is named
    prompt_tokens: int              # its prompt's characters / 4
    running: bool = True
    model: str = ""                 # the model that answered
    output: str = ""                # its answer
    error: str = ""                 # why there is none ("stopped": its process stopped)
    finished: Optional[float] = None
