"""Agy's calls (DESIGN.md, "Step 20c": its plugin's `calls` part): its context-management side -- its adaptor
(adaptor.py) and its hook (hook.py), by name, which its hook servers run."""

from ..base import CallsBase


class AgyCalls(CallsBase):
    """Agy's calls part."""

    adaptor = "lighthouse.agents.execution.harnesses.agy.adaptor:AntigravityAdaptor"
    hook = "lighthouse.agents.execution.harnesses.agy.hook:AntigravityHook"
