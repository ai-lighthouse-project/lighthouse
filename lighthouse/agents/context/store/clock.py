"""The store's clock: when a row it writes was written (UTC, ISO) -- one function every write of the store reads it by
(`clock.now()`, looked up as it is called), so a test holds the store's time in one place."""

from datetime import datetime, timezone


def now() -> str:
    return datetime.now(timezone.utc).isoformat()
