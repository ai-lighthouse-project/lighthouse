"""The saved return route used by the write fence and the machine link."""

import json
import os
from typing import Any, Dict, Optional

RETURN_ROUTE = "server-return.json"


def return_route(home: str) -> Optional[Dict[str, Any]]:
    try:
        with open(os.path.join(home, RETURN_ROUTE), encoding="utf-8") as file:
            value = json.load(file)
    except FileNotFoundError:
        return None
    if not isinstance(value, dict) or any(not isinstance(value.get(key), str) or not value[key]
                                          for key in ("copy", "source", "destination", "link", "move", "prior")):
        raise ValueError("invalid return route")
    return value
