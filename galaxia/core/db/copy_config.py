"""The data server's copy roster and the scope declared for each copy."""

import json
import os
from typing import Any, Dict, List, Optional, Set, cast

COPIES_FILE = "copies.json"


def copies(folder: str) -> Dict[str, Dict[str, Any]]:
    """The copies listed in the server's copies.json: {id: {name, machine, scope}} ({} where there is none)."""
    try:
        with open(os.path.join(folder, COPIES_FILE), encoding="utf-8") as f:
            data: Any = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ValueError(f"{os.path.join(folder, COPIES_FILE)} can't be read: {exc}") from None
    listed: Any = cast(Dict[str, Any], data).get("copies") if isinstance(data, dict) else None
    if not isinstance(listed, dict):
        return {}
    return {str(k): dict(cast(Dict[str, Any], v)) for k, v in cast(Dict[str, Any], listed).items()
            if isinstance(v, dict)}


def scope_of(listed: Dict[str, Any]) -> Optional[Set[str]]:
    """A copies.json entry's scope: None for "whole"; its groups (a set, perhaps empty) for {"groups": [...]} -- and
    for an entry that says neither: by group, no group (nothing of anyone's), never the whole by default."""
    scope: Any = listed.get("scope")
    if scope == "whole":
        return None
    groups: Any = cast(Dict[str, Any], scope).get("groups") if isinstance(scope, dict) else None
    return {str(g) for g in cast(List[Any], groups)} if isinstance(groups, list) else set()
