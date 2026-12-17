"""Codex's calls (DESIGN.md, "Step 20c": its plugin's `calls` part): its context-management side -- its adaptor
(adaptor.py) and its hook (hook.py), by name, which its hook servers run."""

from ..base import CallsBase


class CodexCalls(CallsBase):
    """Codex's calls part."""

    adaptor = "lighthouse.agents.execution.harnesses.codex.adaptor:CodexAdaptor"
    hook = "lighthouse.agents.execution.harnesses.codex.hook:CodexHook"
