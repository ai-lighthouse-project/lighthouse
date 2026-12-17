"""Pi's info (DESIGN.md, "Step 20c": its plugin's `info` part): what it is and can do. Moved from its facts.py."""

from ..base import InfoBase


class PiInfo(InfoBase):
    """Pi's info part (its harness class's members of it)."""

    name = "pi"
    label = "Pi"
