"""organization/ as the agent service holds it (DESIGN.md, "As built (22.4a)"): protocols/organization.py's Organization
-- each of its calls the function of organization's module its table names (CALLS), looked up as it is made: called
just as that function is (a test that patches one patches it here too); the changes of groups and the reacher its
classes, made for the service (`group_changes`, `reacher`). tests/test_agent_parts.py holds the table to the Protocol.

    ORGANIZED    the one the agent service is handed (service/handlers/parts.py's AgentParts' `organization`)
"""

from types import ModuleType
from typing import Any, Dict, Tuple, cast

from lighthouse.agents.organization import groups, kept_scopes, members, names, reach, roles, scopes
from lighthouse.agents.protocols.organization import Organization


class Organized:
    """protocols/organization.py's Organization (module doc)."""

    CALLS: Dict[str, Tuple[ModuleType, str]] = {
        "group_changes": (groups, "Groups"), "reacher": (reach, "Reacher"), "start_alone": (groups, "start_alone"),
        "put_scope": (kept_scopes, "put"), "drop_scope": (kept_scopes, "drop"),
        "group_names": (members, "group_names"), "now": (members, "now"), "runs_under": (members, "runs_under"),
        "insert": (members, "insert"), "settled": (members, "settled"),
        "clean_name": (names, "clean"), "record_name": (names, "record"),
        "scope_names": (scopes, "names"), "told": (scopes, "told"),
        "role": (roles, "payload"), "role_recorded": (roles, "recorded"), "role_ordinary": (roles, "ordinary"),
    }

    def __getattr__(self, name: str) -> Any:
        try:
            module, function = self.CALLS[name]
        except KeyError:
            raise AttributeError(f"organization has no call {name!r}") from None
        return getattr(module, function)


ORGANIZED = cast(Organization, Organized())
