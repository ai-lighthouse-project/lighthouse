"""Opencode's calls (DESIGN.md, "Step 20c": its plugin's `calls` part, which it has none of -- its context manager
runs inside it, no hook server): its TypeScript adaptor by name, which a launch checks the group's policy against."""

from ..base import CallsBase


class OpencodeCalls(CallsBase):
    """Opencode's calls part."""

    adaptor = "lighthouse/agents/execution/harnesses/opencode/adaptor.ts:OpencodeAdaptor"
