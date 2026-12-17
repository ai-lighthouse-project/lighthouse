"""What each agent is doing now (knowledge's state/, DESIGN.md "The agent layer"; "Step 20b": the reducer alone).

    step     the reducer: step(state, event) -> state, over an agent's events of the log and the clock's ticks; and an
             agent's state as a read finds it (`as_read`), with its runtime's row and what is seen outside the log
    follow   the reducer run over the home: each database's new events after the last row read, a snapshot of every
             agent's state and of that row kept (agents.db's agent_states: a cache), the changes by version
    tail     the log's events in row order after a row, as `step` takes them: what `follow` reads
    status   each agent's state now as AgentAPI says it, the feed of its changes, what it asks the user

The reducer, its follower and the tail import of Lighthouse only the model, the shared db.py and log.py, the records
beside the reducer (agents/agent_records.py) and core (tests/test_layers.py). The home's statuses read whole against a
replay: tests/probe/replay.py, a developer's tool.
"""
