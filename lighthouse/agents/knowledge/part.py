"""knowledge/ as the agent service holds it (DESIGN.md, "As built (22.4a)"): protocols/knowledge.py's Knowledge -- each
of its calls the function of knowledge's module its table names (CALLS), looked up as it is made: called just as that
function is (a test that patches one patches it here too). tests/test_agent_parts.py holds the table to the
Protocol, each function's parameters to the call's.

    KNOWN    the one the agent service is handed (service/handlers/parts.py's AgentParts' `knowledge`)
"""

from types import ModuleType
from typing import Any, Dict, Tuple, cast

from lighthouse.agents.knowledge.agents import agents as who, home
from lighthouse.agents.knowledge.history import events, files, group, parts, senders, tasks, turn_files
from lighthouse.agents.knowledge.state import status
from lighthouse.agents.protocols.knowledge import Knowledge


class Known:
    """protocols/knowledge.py's Knowledge (module doc)."""

    CALLS: Dict[str, Tuple[ModuleType, str]] = {
        "sessions": (who, "sessions"), "session": (who, "session"), "session_of": (who, "session_of"),
        "has_conversation": (who, "has_conversation"),
        "agents": (home, "agents"), "home_records": (home, "home_records"), "agent_now": (home, "agent_now"),
        "group_agents": (home, "group_agents"), "actors": (home, "actors"), "snapshot": (home, "snapshot"),
        "events": (events, "events"), "event_body": (events, "event_body"), "app_events": (events, "app_events"),
        "agent_history": (events, "agent_history"), "transcript": (events, "transcript"), "detail": (events, "detail"),
        "read": (events, "read"), "read_by_kind": (events, "read_by_kind"), "stored_events": (events, "stored_events"),
        "openings": (events, "openings"), "page": (events, "page"),
        "turn_files": (turn_files, "turn_files"), "turn_file": (turn_files, "turn_file"),
        "turn_counts": (turn_files, "turn_counts"),
        "group_events": (group, "events"), "find": (group, "find"), "picked": (group, "picked"),
        "event_parts": (parts, "event_parts"), "image": (files, "image"), "writers": (files, "writers"),
        "tasks": (tasks, "tasks"),
        "state": (status, "state"), "changes": (status, "changes"), "asking_of": (status, "asking_of"),
        "shown_ask": (status, "shown_ask"), "senders": (senders, "senders_of"),
    }

    def __getattr__(self, name: str) -> Any:
        try:
            module, function = self.CALLS[name]
        except KeyError:
            raise AttributeError(f"knowledge has no call {name!r}") from None
        return getattr(module, function)


KNOWN = cast(Knowledge, Known())
