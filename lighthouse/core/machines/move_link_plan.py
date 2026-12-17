"""Read and verify the saved identity and routes for a client move link."""

import json
import os
from pathlib import Path
from typing import Any

from lighthouse.core import home as homes

PREFIX = "server-client-link-"


def identifier(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 32 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("invalid client move link identity")
    return value


def _read(folder: str, filename: str) -> dict[str, Any]:
    try:
        return json.loads(Path(folder, filename).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def pair_file(pair: dict[str, Any]) -> str:
    return PREFIX + identifier(pair["id"]) + ".json"


def _side(pair: dict[str, Any], folder: str) -> tuple[dict[str, Any], dict[str, Any]]:
    peers = pair["anchor"], pair["peer"]
    for side, other in (peers, peers[::-1]):
        if side["folder"] == folder and os.path.realpath(homes.data(side["home"])) == folder:
            if (_read(side["home"], homes.ID_FILE).get("id") == side["copy"]
                    and side["copy"] != other["copy"]):
                return side, other
    raise ValueError("the move link belongs to different client identities")


def route_for(plan: dict[str, Any]) -> dict[str, Any]:
    return {"move": plan["move"], "prior": plan["prior"], "source": plan["former_copy"],
            "target": plan["destination_copy"]}


def _route_name(pair: dict[str, Any], move: str) -> str:
    return PREFIX + identifier(pair["id"]) + "-" + identifier(move) + ".json"


def check_plan(folder: str, pair: dict[str, Any], plan: dict[str, Any]) -> None:
    _side(pair, folder)
    if (_read(folder, pair_file(pair)) != pair
            or _read(folder, _route_name(pair, plan["move"])) != route_for(plan)):
        raise ValueError("the configured link did not acknowledge this move")
