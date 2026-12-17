"""ORGANIZATION (DESIGN.md, "Step 22: the agent layer by its parts"): who belongs where -- the only part that changes
groups, scopes and names. It writes organization's records as events (`group`, `name`, and a coordinator agent's
`role` through the agent service) and agents.db's scopes, and imports of the other parts nothing (tests/test_layers.py,
but the one exception named there): what it needs of execution it is handed through its interface (protocols/
execution.py's Started and Runtime), what it reads of knowledge too (protocols/organization.py's Records).

    groups      agents moved from one group to another, groups made, split and merged, an agent on its own
    members     a group's members: the log's `group` records read (each channel's group), the home's groups, the group a
                write runs under, a change of groups waited out (`settled`), the records put in (`insert`)
    merged      the groups merged into another (agents.db's `merged_groups`)
    scopes      whom each coordinator agent coordinates (its scope), who is over whom, its name after its scope, and the
                words its instructions are filled with (`told`; the text the agent service's guide.py)
    kept_scopes the scopes kept (agents.db's `scopes`)
    roles       a coordinator agent's role record: what it should say, what its channel holds
    names       the user's name for an agent, kept in its group (`name` records)
    reach       who an agent reaches: the asker found, its group's agents, the coordinator agents over and under it
    errors      what organization refuses (CoordinationError)
    part        the part as the agent service holds it (ORGANIZED)
"""
