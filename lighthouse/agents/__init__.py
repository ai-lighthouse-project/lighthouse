"""The agent layer (DESIGN.md, "The agent layer"; "Step 19b: the agent layer restructured"): it runs agents and builds
what each model sees; everything outside learns about agents from one place in it, its view.

    model         its typed records: Agent, the types AgentAPI takes and answers, errors -- imported by every part
    store         its own tables, one owner each, typed in and out; where the home's files are
    harnesses     one class per harness (step 17)
    runtime       starting, messaging, stopping and answering agents; their terminals and headless processes
    state         what each agent is doing now: one reducer over the log, and a feed of its changes
    coordination  agents reaching one another (`lighthouse actors`), groups, watches
    context       what each model sees: the context service, its operations and its clients; the home's settings,
                  read in one place (context/settings/: config.toml and each group's gatherer.toml)
    protocols     every contract between the parts: context.json (the context service's), with its generated clients
    log           the log's reads still to move into the view and the store (step 19b's phases 3 and 5)
    api           AgentAPI: the one interface the application layer uses
    service/process.py    the agent service: the agent layer in its own process

The application layer imports AgentAPI (api) alone; tests/test_layers.py checks it.
"""
