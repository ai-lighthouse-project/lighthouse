"""Pi's files (DESIGN.md, "Step 20c": its plugin's `files` part): its tools that edit files, its own folders, the edit
guard's paths. Moved from its facts.py."""

from ..base import FilesBase


class PiFiles(FilesBase):
    """Pi's files part (its harness class's members of it)."""

    edit_tools = {"edit": "path", "write": "path"}
