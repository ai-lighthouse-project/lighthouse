"""Context sources (DESIGN.md "Steps 16-21", 3.6; app protocol 1.5): apps' parts the agent layer runs and asks before
each model call of a group they are on, and hands what agents do as it is stored.

    found.py     which apps have one, and which a group has on
    marks.py     one mark a source and conversation, in the context side's `_polls`
    asking.py    a context server's worker's asks before a read with a conversation (200 ms together, adaptive)
    hosting.py   the agent service's: each source's process (the supervisor's), its connection, its watches, its crashes
"""
