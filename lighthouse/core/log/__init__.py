"""The log (DESIGN.md, "Steps 16-21", 3.2 and 3.4): the events every layer stores, and the one process that writes them.

    schema.py    the read schema, declared and versioned: the tables' columns, the p_<name> rule, identity, kept, what
                 can change; the events side's tables made and upgraded
    store.py     the events side's writes (types and properties declared, events inserted and revived, withdrawn,
                 counted): the log service's, and a writer's with none (ag on its own)
    service.py   the log service: one per home, the only writer of events, group commit, `follow`
    query.py     the query library: direct read-only reads against the read schema

Its client is lighthouse/core/clients/log.py. Standard library only; core knows nothing of what an event means."""
