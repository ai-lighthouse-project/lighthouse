"""Validation for a server move ID used in reservations and route filenames."""

import re

_MOVE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")


def valid(value: str) -> bool:
    return _MOVE_ID.fullmatch(value) is not None
