"""Diagnostics. To stderr, which a background worker sends to its log file."""

import sys


def warn(message: str) -> None:
    print(f"[lighthouse.agents.context] {message}", file=sys.stderr)
